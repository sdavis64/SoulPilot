"""Read-only estimator references for steering settings, never tuning authority."""
import json
import math
import time

import capnp
from opendbc.car import structs as car
from openpilot.cereal import log
from openpilot.common.constants import CV
from openpilot.starpilot.lateral.delay_preferences import scope
from openpilot.starpilot.schema_cache import inspect_cache

TORQUE_FIELDS = ('torque:factor:value', 'torque:friction:value')
MPH_TO_MPS = CV.MPH_TO_MS
ERRORS = (AttributeError, KeyError, OSError, TypeError, ValueError, OverflowError, capnp.KjException)


def _basis(cp):
  return (*scope(cp), float(cp.steerRatio), json.dumps(cp.lateralTuning.to_dict(), sort_keys=True), str(cp.carVin), int(cp.flags))


def _torque_version():
  # torqued raises its version whenever its caches have to go; ask it instead of keeping a copy here
  from openpilot.selfdrive.locationd.torqued import VERSION
  return VERSION


def speed_bins_active(owner):
  """The ZoomPilot controller steers this car, so torque is learned per speed range and not as one value."""
  from openpilot.starpilot.lateral.controller_selection import read_selection, speed_bins_selected
  cp = owner.vehicle_params()
  try:
    return cp is not None and speed_bins_selected(cp, read_selection(owner.params, cp))
  except ERRORS:
    return False


def speed_bin_rows(owner, metric):
  """One read-only row per ZoomPilot speed range, from the values torqued saved."""
  from openpilot.selfdrive.locationd.speed_bin_learner import read_saved_speed_bins
  from openpilot.starpilot.ui.feature_settings_state import FeatureRow
  if not speed_bins_active(owner):
    return ()
  try:
    bins = read_saved_speed_bins(owner.vehicle_params())
  except ERRORS:
    return ()
  scale, unit = (3.6, 'km/h') if metric else (1 / MPH_TO_MPS, 'mph')
  return (FeatureRow('', 'Learned by speed', ''), *(
    FeatureRow('', f'{b.low * scale:.0f}–{b.high * scale:.0f} {unit}', f'Lat Accel {b.factor:.3f} · Friction {b.friction:.3f}',
               reason=(f'Learned · started at {b.seed_factor:.3f} · {b.seed_friction:.3f}' if b.learned else
                       f'Starting values · learning {b.percent}%'), status=True) for b in bins))


def _fresh(sm, service, now, age=2_000_000_000):
  try:
    stamp = int(sm.logMonoTime[service])
    received = int(sm.recv_time[service] * 1e9)
    if (sm.seen[service] and sm.alive[service] and sm.valid[service] and
        getattr(sm, 'after_mono_ns', 0) < stamp <= now and now - stamp <= age and 0 <= now - received <= age):
      return sm[service]
  except ERRORS:
    pass
  return None


def _values(message, service, cp, speed_bins=False):
  if service == 'lateralDelay':
    value = float(message.lateralDelayEstimate)
    if (message.version == 1 and str(message.status) == 'estimated' and message.validBlocks >= 5 and
        math.isfinite(message.lateralDelayEstimateStd) and 0 <= message.lateralDelayEstimateStd <= .1 and .15 <= value <= .65):
      return {'steering_delay': f'{value:.3f} s'}
  elif service == 'lateralTorqueParameters':
    factor, friction = float(message.latAccelFactorFiltered), float(message.frictionCoefficientFiltered)
    # The speed ranges publish from their first message, whether or not the whole-car fit is ready.
    ready = message.useParams if speed_bins else message.valid and message.totalBucketPoints > 0
    if (cp.lateralTuning.which() == 'torque' and message.version == _torque_version() and ready and
        math.isfinite(factor) and math.isfinite(friction) and factor > 0 and friction >= 0):
      return {'torque:factor:value': f'{factor:.3f}', 'torque:friction:value': f'{friction:.3f}'}
  elif service == 'vehicleParameters':
    ratio = float(message.steerRatio)
    if (message.valid and message.sensorValid and message.posenetValid and message.steerRatioValid and
        .5 * cp.steerRatio <= ratio <= 2 * cp.steerRatio and abs(ratio - cp.steerRatio) > 1e-5):
      return {'torque:ratio:value': f'{ratio:.2f}'}
  return {}


def _progress(message, service, cp):
  if message is None or service not in ('lateralDelay', 'lateralTorqueParameters') or (
      message.version != (1 if service == 'lateralDelay' else _torque_version())):
    return {}
  percent = message.calPerc
  if type(percent) is not int or not 0 <= percent < 100:
    return {}
  if service == 'lateralTorqueParameters':
    if cp.lateralTuning.which() != 'torque' or not message.useParams:
      return {}
    return dict.fromkeys(TORQUE_FIELDS, percent)
  if str(message.status) not in ('unestimated', 'estimated'):
    return {}
  return {'steering_delay': percent}


def _cached(owner, key):
  raw, readable = owner._read_saved(key, 2_097_152)
  return inspect_cache(key, raw).payload if readable else None


def learned_references(owner, *, now_ns=None):
  """Prefer fresh estimates; retained caches are explicitly labeled as historical."""
  cp, result = owner.vehicle_params(), {}
  now = time.monotonic_ns() if now_ns is None else now_ns
  try:
    basis = _basis(cp)
  except ERRORS:
    return result
  try:
    sm = owner.learning_messages()
  except ERRORS:
    sm = None
  live_cp = _fresh(sm, 'carParams', now, 100_000_000_000)
  device = _fresh(sm, 'deviceState', now, 10_000_000_000)
  live, cached = False, False
  speed_bins = speed_bins_active(owner)
  try:
    live = live_cp is not None and _basis(live_cp) == basis and device is not None and device.started
    previous = _cached(owner, 'CarParamsPrevRoute')
    if previous is not None:
      with car.CarParams.from_bytes(previous) as prior:
        cached = _basis(prior) == basis
  except ERRORS:
    pass
  from openpilot.starpilot.car.mazda.angle_lag import lag_cache_key
  from openpilot.starpilot.lateral.gm_geometry_runtime import read_geometry
  geometry = read_geometry(owner.params, cp)
  manual_ratio = geometry.force_off or (geometry.profile is not None and
                 geometry.profile.ratio.mode == 'custom' and not geometry.force_auto)
  for key, service in ((lag_cache_key(cp), 'lateralDelay'), ('LiveTorqueParameters', 'lateralTorqueParameters'),
                       ('LiveParametersV2', 'vehicleParameters')):
    try:
      message = _fresh(sm, service, now) if live and not (manual_ratio and service == 'vehicleParameters') else None
      by_speed = speed_bins and service == 'lateralTorqueParameters'
      values = _values(message, service, cp, by_speed) if message is not None else {}
      if by_speed:
        # Its cache and progress describe the whole-car fit, which this controller doesn't use.
        result.update({field: 'At this speed · ' + value for field, value in values.items()} or
                      dict.fromkeys(TORQUE_FIELDS, 'Learned by speed · see below'))
        continue
      if values:
        result.update({field: 'Live learned · ' + value for field, value in values.items()})
      elif cached:
        payload = _cached(owner, key)
        if payload is not None:
          with log.Event.from_bytes(payload) as event:
            if event.valid:
              values = _values(getattr(event, service), service, cp)
              result.update({field: 'Last learned · ' + value for field, value in values.items()})
      for field, percent in _progress(message, service, cp).items():
        result[field] = result[field] + f' · {percent}%' if field in result else f'Learning · {percent}%'
    except ERRORS:
      continue
  return result
