#!/usr/bin/env python3
import os
import threading
import numpy as np
from collections import deque, defaultdict

import openpilot.cereal.messaging as messaging
from openpilot.cereal import log
from opendbc.car.lateral import get_learner_driver_torque_max
from opendbc.car.structs import car
from openpilot.common.constants import ACCELERATION_DUE_TO_GRAVITY
from openpilot.common.params import Params
from openpilot.starpilot.schema_cache import get_cache, prewarm_cache_contracts, put_cache
from openpilot.starpilot.lateral.torque_runtime import LEARNER_VERSION, manual_overrides_present as torque_runtime_manual_override
from openpilot.starpilot.lateral.controller_selection import learning_allowed, read_selection, speed_bins_selected
from openpilot.common.realtime import config_realtime_process, DT_CTRL, DT_MDL
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.locationd.helpers import PointBuckets, ParameterEstimator, PoseCalibrator, Pose
from openpilot.selfdrive.locationd.speed_bin_learner import SpeedBinLearner

HISTORY = 5  # secs
POINTS_PER_BUCKET = 1500
MIN_POINTS_TOTAL = 4000
MIN_POINTS_TOTAL_QLOG = 600
FIT_POINTS_TOTAL = 2000
FIT_POINTS_TOTAL_QLOG = 600
MIN_VEL = 15  # m/s
FRICTION_FACTOR = 1.5  # ~85% of data coverage
FACTOR_SANITY = 0.3
FACTOR_SANITY_QLOG = 0.5
FRICTION_SANITY = 0.5
FRICTION_SANITY_QLOG = 0.8
STEER_MIN_THRESHOLD = 0.02
MIN_FILTER_DECAY = 50
MAX_FILTER_DECAY = 250
LAT_ACC_THRESHOLD = 1
STEER_BUCKET_BOUNDS = [(-0.5, -0.3), (-0.3, -0.2), (-0.2, -0.1), (-0.1, 0), (0, 0.1), (0.1, 0.2), (0.2, 0.3), (0.3, 0.5)]
MIN_BUCKET_POINTS = np.array([100, 300, 500, 500, 500, 500, 300, 100])
MIN_ENGAGE_BUFFER = 2  # secs

VERSION = LEARNER_VERSION  # bump it in torque_runtime.py to invalidate old parameter caches
ALLOWED_CARS = ['toyota', 'hyundai', 'rivian', 'honda', 'volkswagen']


def slope2rot(slope):
  sin = np.sqrt(slope ** 2 / (slope ** 2 + 1))
  cos = np.sqrt(1 / (slope ** 2 + 1))
  return np.array([[cos, -sin], [sin, cos]])


class TorqueBuckets(PointBuckets):
  def add_point(self, x, y):
    for bound_min, bound_max in self.x_bounds:
      if (x >= bound_min) and (x < bound_max):
        self.buckets[(bound_min, bound_max)].append([x, 1.0, y])
        break


class TorqueEstimator(ParameterEstimator, SpeedBinLearner):
  def __init__(self, CP, decimated=False, track_all_points=False, *, allow_learning=True, speed_bins=False):
    self.CP = CP
    self.hist_len = int(HISTORY / DT_MDL)
    self.lag = 0.0
    self.track_all_points = track_all_points  # for offline analysis, without max lateral accel or max steer torque filters
    if decimated:
      self.min_bucket_points: list[float] = (MIN_BUCKET_POINTS / 10).tolist()
      self.min_points_total = MIN_POINTS_TOTAL_QLOG
      self.fit_points = FIT_POINTS_TOTAL_QLOG
      self.factor_sanity = FACTOR_SANITY_QLOG
      self.friction_sanity = FRICTION_SANITY_QLOG

    else:
      self.min_bucket_points = MIN_BUCKET_POINTS.tolist()
      self.min_points_total = MIN_POINTS_TOTAL
      self.fit_points = FIT_POINTS_TOTAL
      self.factor_sanity = FACTOR_SANITY
      self.friction_sanity = FRICTION_SANITY

    self.offline_friction = 0.0
    self.offline_latAccelFactor = 0.0
    self.resets = 0.0
    params = Params()
    # The running process supplies its startup policy. Offline fitting retains
    # its existing behavior regardless of this computer's saved preferences.
    self.learning_allowed = allow_learning
    self.use_params = self.learning_allowed and CP.brand in ALLOWED_CARS and CP.lateralTuning.which() == 'torque'

    if CP.lateralTuning.which() == 'torque':
      self.offline_friction = CP.lateralTuning.torque.friction
      self.offline_latAccelFactor = CP.lateralTuning.torque.latAccelFactor

    self.calibrator = PoseCalibrator()
    # None means every window counts, like upstream. Otherwise it's the brand's limit on |steeringTorque| smoothed over
    # ~0.2 s (carState rate) that a window can never go over: a one-sample jolt from a bump passes, a resting hand doesn't.
    self.driver_torque_max = get_learner_driver_torque_max(CP)

    self.reset()

    initial_params = {
      'latAccelFactor': self.offline_latAccelFactor,
      'latAccelOffset': 0.0,
      'frictionCoefficient': self.offline_friction,
      'points': []
    }
    self.decay = MIN_FILTER_DECAY
    self.min_lataccel_factor = (1.0 - self.factor_sanity) * self.offline_latAccelFactor
    self.max_lataccel_factor = (1.0 + self.factor_sanity) * self.offline_latAccelFactor
    self.min_friction = (1.0 - self.friction_sanity) * self.offline_friction
    self.max_friction = (1.0 + self.friction_sanity) * self.offline_friction

    # try to restore cached params
    # The opt-in selector must learn from this session, never an inherited cache.
    # Other vehicles and the ordinary runtime retain upstream cache behavior.
    fresh_session = not self.learning_allowed or torque_runtime_manual_override(CP, params)
    params_cache = None if fresh_session else cache_car_params(params, CP)
    torque_cache = None if fresh_session else get_cache(params, "LiveTorqueParameters")
    if params_cache is not None and torque_cache is not None:
      try:
        with log.Event.from_bytes(torque_cache) as log_evt:
          cache_ltp = log_evt.lateralTorqueParameters
        with car.CarParams.from_bytes(params_cache) as msg:
          cache_CP = msg
        if self.get_restore_key(cache_CP, cache_ltp.version) == self.get_restore_key(CP, VERSION):
          if cache_ltp.valid:
            initial_params = {
              'latAccelFactor': cache_ltp.latAccelFactorFiltered,
              'latAccelOffset': cache_ltp.latAccelOffsetFiltered,
              'frictionCoefficient': cache_ltp.frictionCoefficientFiltered
            }
          cached_points: list[list[float]] = [list(point) for point in cache_ltp.points]
          initial_params['points'] = cached_points
          self.decay = cache_ltp.decay
          self.filtered_points.load_points(cached_points)
          cloudlog.info("restored torque params from cache")
      except Exception:
        cloudlog.exception("failed to restore cached torque params")
        params.remove("LiveTorqueParameters")

    self.filtered_params = {}
    for param in initial_params:
      self.filtered_params[param] = FirstOrderFilter(initial_params[param], self.decay, DT_MDL)

    # The ZoomPilot controller's speed bins (by Zeph Leggett). They restore and publish even with learning off, holding
    # their learned values; only learning_allowed adds points.
    self.init_speed_bins(speed_bins)

  @staticmethod
  def get_restore_key(CP, version):
    a, b = None, None
    if CP.lateralTuning.which() == 'torque':
      a = CP.lateralTuning.torque.friction
      b = CP.lateralTuning.torque.latAccelFactor
    return (CP.carFingerprint, CP.lateralTuning.which(), a, b, version)

  def reset(self):
    self.resets += 1.0
    self.decay = MIN_FILTER_DECAY
    self.raw_points = defaultdict(lambda: deque(maxlen=self.hist_len))
    # raw_points only keeps hist_len samples, 1 s of 100 Hz carState, so the hands-on check keeps its own history to cover
    # the whole engage window (MIN_ENGAGE_BUFFER before the point, plus the lag after it)
    self.driver_torque_filter = FirstOrderFilter(0., 0.1, DT_CTRL)
    self.driver_torque_t: deque[float] = deque(maxlen=int((MIN_ENGAGE_BUFFER + 1.5) / DT_CTRL))
    self.driver_torque: deque[float] = deque(maxlen=self.driver_torque_t.maxlen)
    self.filtered_points = TorqueBuckets(x_bounds=STEER_BUCKET_BOUNDS,
                                         min_points=self.min_bucket_points,
                                         min_points_total=self.min_points_total,
                                         points_per_bucket=POINTS_PER_BUCKET,
                                         rowsize=3)
    self.all_torque_points = []

  def estimate_params(self):
    points = self.filtered_points.get_points(self.fit_points)
    # total least square solution as both x and y are noisy observations
    # this is empirically the slope of the hysteresis parallelogram as opposed to the line through the diagonals
    try:
      _, _, v = np.linalg.svd(points, full_matrices=False)
      slope, offset = -v.T[0:2, 2] / v.T[2, 2]
      _, spread = np.matmul(points[:, [0, 2]], slope2rot(slope)).T
      friction_coeff = np.std(spread) * FRICTION_FACTOR
    except np.linalg.LinAlgError as e:
      cloudlog.exception(f"Error computing lateral torque parameters: {e}")
      slope = offset = friction_coeff = np.nan
    return slope, offset, friction_coeff

  def update_params(self, params):
    self.decay = min(self.decay + DT_MDL, MAX_FILTER_DECAY)
    for param, value in params.items():
      self.filtered_params[param].update(value)
      self.filtered_params[param].update_alpha(self.decay)

  def handle_log(self, t, which, msg):
    if not self.learning_allowed:
      return
    if which == "carControl":
      self.raw_points["carControl_t"].append(t + self.lag)
      self.raw_points["lat_active"].append(msg.latActive)
    elif which == "carOutput":
      self.raw_points["carOutput_t"].append(t + self.lag)
      self.raw_points["steer_torque"].append(-msg.actuatorsOutput.torque)
    elif which == "carState":
      self.raw_points["carState_t"].append(t + self.lag)
      # TODO: check if high aEgo affects resulting lateral accel
      self.raw_points["vego"].append(msg.vEgo)
      self.raw_points["steer_override"].append(msg.steeringPressed)
      self.driver_torque_t.append(t + self.lag)
      self.driver_torque.append(self.driver_torque_filter.update(abs(msg.steeringTorque)))
    elif which == "extrinsicsCalibration":
      self.calibrator.feed_extrinsics_calibration(msg)
    elif which == "lateralDelay":
      self.lag = msg.lateralDelay
    # calculate lateral accel from past steering torque
    elif which == "deviceMotion":
      is_valid = msg.angularVelocityDevice.valid and msg.orientationNED.valid and msg.inputsOK and msg.sensorsOK and msg.posenetOK
      if len(self.raw_points['steer_torque']) == self.hist_len and is_valid:
        t = msg.timestamp * 1e-9
        device_motion = Pose.from_device_motion(msg)
        calibrated_pose = self.calibrator.build_calibrated_pose(device_motion)
        angular_velocity_calibrated = calibrated_pose.angular_velocity

        yaw_rate = angular_velocity_calibrated.yaw
        roll = device_motion.orientation.roll
        # check lat active up to now (without lag compensation)
        lat_active = np.interp(np.arange(t - MIN_ENGAGE_BUFFER, t + self.lag, DT_MDL),
                               self.raw_points['carControl_t'], self.raw_points['lat_active']).astype(bool)
        steer_override = np.interp(np.arange(t - MIN_ENGAGE_BUFFER, t + self.lag, DT_MDL),
                                   self.raw_points['carState_t'], self.raw_points['steer_override']).astype(bool)
        hands_off = self._hands_off(t)
        vego = np.interp(t, self.raw_points['carState_t'], self.raw_points['vego'])
        steer = np.interp(t, self.raw_points['carOutput_t'], self.raw_points['steer_torque']).item()
        lateral_acc = (vego * yaw_rate) - (np.sin(roll) * ACCELERATION_DUE_TO_GRAVITY).item()
        if all(lat_active) and not any(steer_override) and hands_off and (vego > MIN_VEL) and (abs(steer) > STEER_MIN_THRESHOLD):
          if abs(lateral_acc) <= LAT_ACC_THRESHOLD:
            self.filtered_points.add_point(steer, lateral_acc)

          if self.track_all_points:
            self.all_torque_points.append([steer, lateral_acc])

        # the speed bins take every speed, so their low bins learn below MIN_VEL
        if all(lat_active) and not any(steer_override) and hands_off and (abs(steer) > STEER_MIN_THRESHOLD) and \
           (abs(lateral_acc) <= LAT_ACC_THRESHOLD):
          self.add_speed_bin_point(steer, lateral_acc, vego)

  def _hands_off(self, t) -> bool:
    """False when a hand was on the wheel anywhere in the point's engage window, even under the steeringPressed
    threshold. A hand resting on the wheel still steers, so the whole window gets dropped."""
    if self.driver_torque_max is None:
      return True
    stamps = np.asarray(self.driver_torque_t)
    window = (stamps >= t - MIN_ENGAGE_BUFFER) & (stamps <= t + self.lag)
    return bool(window.any() and np.max(np.asarray(self.driver_torque)[window]) <= self.driver_torque_max)

  def get_msg(self, valid=True, with_points=False):
    msg = messaging.new_message('lateralTorqueParameters')
    msg.valid = valid
    lateralTorqueParameters = msg.lateralTorqueParameters
    lateralTorqueParameters.version = VERSION
    lateralTorqueParameters.useParams = self.use_params

    # Calculate raw estimates when possible, only update filters when enough points are gathered
    if self.learning_allowed and self.filtered_points.is_calculable():
      latAccelFactor, latAccelOffset, frictionCoeff = self.estimate_params()
      lateralTorqueParameters.latAccelFactorRaw = float(latAccelFactor)
      lateralTorqueParameters.latAccelOffsetRaw = float(latAccelOffset)
      lateralTorqueParameters.frictionCoefficientRaw = float(frictionCoeff)

      if self.filtered_points.is_valid():
        if any(val is None or np.isnan(val) for val in [latAccelFactor, latAccelOffset, frictionCoeff]):
          cloudlog.exception("Lateral torque parameters are invalid.")
          lateralTorqueParameters.valid = False
          self.reset()
        else:
          lateralTorqueParameters.valid = True
          latAccelFactor = np.clip(latAccelFactor, self.min_lataccel_factor, self.max_lataccel_factor)
          frictionCoeff = np.clip(frictionCoeff, self.min_friction, self.max_friction)
          self.update_params({'latAccelFactor': latAccelFactor, 'latAccelOffset': latAccelOffset, 'frictionCoefficient': frictionCoeff})

    if with_points:
      lateralTorqueParameters.points = self.filtered_points.get_points()[:, [0, 2]].tolist()

    lateralTorqueParameters.latAccelFactorFiltered = float(self.filtered_params['latAccelFactor'].x)
    lateralTorqueParameters.latAccelOffsetFiltered = float(self.filtered_params['latAccelOffset'].x)
    lateralTorqueParameters.frictionCoefficientFiltered = float(self.filtered_params['frictionCoefficient'].x)
    lateralTorqueParameters.totalBucketPoints = len(self.filtered_points)
    lateralTorqueParameters.calPerc = self.filtered_points.get_valid_percent()
    lateralTorqueParameters.decay = self.decay
    lateralTorqueParameters.maxResets = self.resets
    return msg


def cache_car_params(params, CP):
  """The CarParams the torque cache was written under. On a Mazda they're kept beside it (ZoomPilot by Zeph Leggett): the last
  route may have steered by angle on the same car, and that one wrote no torque cache."""
  own = get_cache(params, "LiveTorqueCarParams") if CP.brand == 'mazda' else None
  return own if own is not None else get_cache(params, "CarParamsPrevRoute")


def writes_cache(CP) -> bool:
  """A Mazda angle EPS steering by angle learns no torque, so it leaves the cache for the next torque drive."""
  return CP.brand != 'mazda' or CP.steerControlType == car.CarParams.SteerControlType.torque


def save_caches(params, estimator, msg, points, speed_bins):
  """Build and write the torque caches off the 20 Hz loop. Threads inherit torqued's SCHED_FIFO priority 5, above
  sensord's on the shared cores, and turning thousands of points into a message and writing them can hold the IMU samples
  past locationd's timing check. At normal priority sensord preempts it."""
  if hasattr(os, "sched_setscheduler"):
    try:
      os.sched_setscheduler(0, os.SCHED_OTHER, os.sched_param(0))
    except OSError:
      cloudlog.exception("torqued: failed to lower cache save priority")
  msg.lateralTorqueParameters.points = points.tolist()
  put_cache(params, "LiveTorqueParameters", msg, block=True)
  if estimator.CP.brand == 'mazda':
    put_cache(params, "LiveTorqueCarParams", estimator.CP, block=True)
  if speed_bins is not None:
    estimator.write_speed_bins_cache(speed_bins)


def main():
  prewarm_cache_contracts()
  config_realtime_process([0, 1, 2, 3], 5)

  DEBUG = bool(int(os.getenv("DEBUG", "0")))

  pm = messaging.PubMaster(['lateralTorqueParameters'])
  sm = messaging.SubMaster(['carControl', 'carOutput', 'carState', 'extrinsicsCalibration',
                            'deviceMotion', 'lateralDelay', 'controlsState'], poll='deviceMotion')

  params = Params()
  CP = messaging.log_from_bytes(params.get("CarParams", block=True), car.CarParams)
  selection = read_selection(params, CP)
  estimator = TorqueEstimator(CP, allow_learning=learning_allowed(params, CP, selection=selection),
                              speed_bins=speed_bins_selected(CP, selection))

  native_sources = ['carControl', 'carOutput', 'carState', 'extrinsicsCalibration', 'deviceMotion', 'lateralDelay']
  save_thread = None

  while True:
    sm.update()
    if sm.all_checks(native_sources):
      for which in native_sources:
        if sm.updated[which]:
          t = sm.logMonoTime[which] * 1e-9
          estimator.handle_log(t, which, sm[which])

    # 4Hz driven by deviceMotion
    if sm.frame % 5 == 0:
      estimator.update_speed_bins()
      msg = estimator.get_msg(valid=sm.all_checks(native_sources), with_points=DEBUG)
      pm.send('lateralTorqueParameters', estimator.apply_speed_bins(msg, sm['carState'].vEgo))

    # Cache points every 240 deviceMotion frames (12 s) while onroad. Only numpy snapshots are taken on this loop; the
    # message is built and both caches written in save_caches at normal priority, and a save still running skips this one.
    if sm.frame % 240 == 0 and estimator.learning_allowed and writes_cache(CP) and (save_thread is None or not save_thread.is_alive()):
      msg = estimator.get_msg(valid=sm.all_checks(native_sources))
      points = estimator.filtered_points.get_points()[:, [0, 2]]
      speed_bins = estimator.speed_bins_snapshot() if estimator.speed_binned else None
      save_thread = threading.Thread(target=save_caches, args=(params, estimator, msg, points, speed_bins), daemon=True)
      save_thread.start()


if __name__ == "__main__":
  main()
