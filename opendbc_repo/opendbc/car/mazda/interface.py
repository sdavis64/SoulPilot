#!/usr/bin/env python3
from opendbc.car import get_safety_config, structs
from opendbc.car.carlog import carlog
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.interfaces import CarInterfaceBase
from opendbc.car.mazda.angle import ANGLE_DRIVE_MODEL, ANGLE_MODEL_BODIES, FB_ADDRS, LKAS_ADDR, MARKER, MODE_DRIVE, PANDA_WHEELBASE, decode_m1
from opendbc.car.mazda.angle import MIN_STEER_SPEED as ANGLE_MIN_STEER_SPEED, STEER_ACTUATOR_DELAY as ANGLE_STEER_ACTUATOR_DELAY, \
  STEER_LIMIT_TIMER as ANGLE_STEER_LIMIT_TIMER
from opendbc.car.mazda.carcontroller import CarController
from opendbc.car.mazda.carstate import CarState
from opendbc.car.mazda.radar_interface import RadarInterface
from opendbc.car.mazda.unasked_torque import camera_asks
from opendbc.car.mazda.values import ANGLE_EPS_FW, CAR, LKAS_LIMITS, V6_EPS_FW, CarControllerParams, MazdaFlags, MazdaSafetyFlags, \
  eps_envelope, read_eps_fw, steer_to_zero_eps


class CarInterface(CarInterfaceBase):
  CarState = CarState
  CarController = CarController
  # The SCBS lidar as a short-range track on MAZDA_3_2014, only once a setting clears radarUnavailable
  RadarInterface = RadarInterface

  @staticmethod
  def configure_eps_torque_tune(candidate, tune):
    # params.toml's tunes are fitted on the 800-count scale; the measured envelope commands on 1200
    CarInterfaceBase.configure_torque_tune(candidate, tune)
    tune.torque.latAccelFactor *= CarControllerParams.TUNE_SCALE
    tune.torque.friction /= CarControllerParams.TUNE_SCALE

  @staticmethod
  def _get_params(ret: structs.CarParams, candidate, fingerprint, car_fw, alpha_long, is_release, docs) -> structs.CarParams:
    ret.brand = "mazda"
    ret.safetyConfigs = [get_safety_config(structs.CarParams.SafetyModel.mazda)]
    ret.radarUnavailable = True
    ret.deprecated.enableBsm = True

    # Older EPS firmware locks out at low speed, which is why those platforms are dashcam only. If we read a
    # steer-to-zero EPS at startup, the lockout and speed floor go away on any platform (like the 2022 CX-5 EPS in my
    # 2014 Mazda3, or in a 2017 CX-5). Older firmware keeps both, and if the EPS can't be read we go by the platform.
    steer_to_zero = steer_to_zero_eps(candidate, car_fw)
    ret.dashcamOnly = candidate not in (CAR.MAZDA_CX5, CAR.MAZDA_CX5_2022, CAR.MAZDA_CX9_2021) and not steer_to_zero

    # A modified EPS image reports '+' separators. The angle EPS steers by angle on any Mazda; any other modified image is
    # dashcam only, since we don't know how it steers (ZoomPilot by Zeph Leggett).
    eps_fw = read_eps_fw(car_fw)
    angle_eps = not eps_fw.isdisjoint(ANGLE_EPS_FW)
    if not angle_eps and any(b'+' in fw for fw in eps_fw):
      carlog.error({"event": "mazdaModifiedEps", "hint": "dashcamOnly: modified EPS firmware not supported",
                    "eps_fw": sorted(fw.decode(errors="replace") for fw in eps_fw)})
      ret.dashcamOnly = True

    ret.steerActuatorDelay = 0.1
    ret.steerLimitTimer = 0.8

    if eps_envelope(candidate, car_fw):
      # The steer-to-zero EPS's measured envelope, enforced by the panda as well
      ret.flags |= MazdaFlags.STEER_TO_ZERO_EPS.value
      ret.safetyConfigs[0].safetyParam |= MazdaSafetyFlags.EPS_HW.value
      # Command-to-torque lag measured on this EPS; lagd learns the rest
      ret.steerActuatorDelay = 0.14
      if not angle_eps:
        CarInterface.configure_eps_torque_tune(candidate, ret.lateralTuning)
    elif not angle_eps:
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    # The low-speed profile still uses the EPS LKAS_BLOCK signal in CarState.
    if not steer_to_zero:
      ret.minSteerSpeed = LKAS_LIMITS.DISABLE_SPEED * CV.KPH_TO_MS

    if angle_eps:
      CarInterface.configure_angle_eps(ret, candidate, v6=V6_EPS_FW in eps_fw)

    ret.centerToFront = ret.wheelbase * 0.41

    return ret

  @staticmethod
  def configure_angle_eps(ret: structs.CarParams, candidate, *, v6: bool) -> None:
    ret.flags |= MazdaFlags.ANGLE_EPS.value
    if v6:
      ret.flags |= MazdaFlags.ANGLE_EPS_V6.value
    ret.safetyConfigs[0].safetyParam |= MazdaSafetyFlags.ANGLE.value
    ret.dashcamOnly = False
    ret.steerControlType = structs.CarParams.SteerControlType.angle
    if str(candidate) in ANGLE_MODEL_BODIES:
      ret.wheelbase = PANDA_WHEELBASE  # the KF CX-5 body the panda's row was built for
    if str(candidate) in ANGLE_DRIVE_MODEL:
      # Steered with the fitted driving model; the limits keep the panda row's own (angle.get_safety_CP)
      ret.steerRatio, ret.tireStiffnessFactor = ANGLE_DRIVE_MODEL[str(candidate)]
    # The angle loop runs in the EPS: no torque tune, its own delay and saturation timer
    ret.steerActuatorDelay = ANGLE_STEER_ACTUATOR_DELAY
    ret.steerLimitTimer = ANGLE_STEER_LIMIT_TIMER
    ret.minSteerSpeed = ANGLE_MIN_STEER_SPEED

  def update(self, can_packets):
    """The angle EPS's own telemetry and who asked it for torque, from the raw frames (ZoomPilot by Zeph Leggett). Any other
    EPS skips all of it."""
    if self.CS.angle_eps:
      packets = can_packets
      if packets and not isinstance(packets[0], list | tuple):
        packets = [packets]
      self.observe_angle_eps(packets)
    return super().update(can_packets)

  def observe_angle_eps(self, packets) -> None:
    fb = self.CS.angle_fb
    own, asked = 0, False
    for t, frames in packets:
      fb.now_ns = max(fb.now_ns, t)  # the newest CAN batch time: the clock AngleFeedback ages the telemetry on
      for addr, dat, src in frames:
        if src == 0 and addr in FB_ADDRS:
          fb.add_frame(addr, bytes(dat), t)
        # Our own angle frames the panda sent (returned, src 128), and any camera frame that reached the EPS: src 0 while
        # the panda's relay is still closed, before it is in the car's mode
        elif src in (0, 128) and addr == LKAS_ADDR and len(dat) == 8:
          m1 = decode_m1(dat)
          if m1["marker"] == MARKER and src == 128:
            own += 1
            asked = asked or m1["mode"] == MODE_DRIVE
          else:
            asked = asked or camera_asks(dat)
    self.CS.angle_own_frames = own
    self.CS.angle_asked = asked
