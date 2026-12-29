"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

From ZoomPilot by Zeph Leggett: fill_angle_eps (sunnypilot/selfdrive/car/card_ext.py) and AngleEpsOff (angle_eps_off.py), the
card side of the Mazda angle EPS.

The Mazda angle EPS V6: "Steering is off until you restart the car" also holds when only openpilot's car process restarts.

Once that EPS has ended steering on its own checks, or gave torque that nobody asked for, opendbc sends no more angle for the
drive (AngleFeedback.steering_over). That lives in card's memory, and card starts anew with the ignition on: a changed car
setting, a big model that loads, leaving forced offroad. So it is kept in a param that the manager clears when the ignition
comes on, and given back to the new process, where it counts only once the EPS has named itself as V6.

Restarting the comma clears it as well (the manager clears these params when it starts): the car has to be switched off, not the comma.
"""
from opendbc.car.mazda.eps_limit import delivered_torque_limit
from openpilot.cereal import custom
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog

ANGLE_EPS_CAUSES = set(custom.StarPilotCarState.AngleEps.Cause.schema.enumerants)
KEY = "MazdaAngleEpsOff"


class AngleEpsOff:
  def __init__(self, params: Params, car_state) -> None:
    self.params = params
    self.fb = getattr(car_state, "angle_fb", None) if getattr(car_state, "angle_eps", False) else None
    # a param that is missing, empty or damaged reads False: the car steers
    self.kept = self.fb is not None and params.get_bool(KEY)
    if self.kept:
      self.fb.kept_off = True
      cloudlog.error("the angle EPS ended steering earlier in this drive")

  def flush(self) -> None:
    """On card's params thread, every 0.1 s: the write never holds up the control loop. Once per process: written again, a process
    on its way out could lock the next drive, after the manager's clear."""
    if self.fb is not None and not self.kept and self.fb.steering_over:
      self.kept = True
      self.params.put_bool(KEY, True, block=True)


def angle_eps_cause_name(cause) -> str:
  """opendbc's angle.Cause (an IntEnum, SNAKE_CASE) as the schema's enumerant: mapped by name, so
  a cause added on the car side before the schema names it is logged as other, never as a
  different cause that happens to share its value."""
  name = getattr(cause, "name", None)
  if name is None:
    return "none" if not cause else "other"
  head, *rest = name.lower().split("_")
  camel = head + "".join(part.title() for part in rest)
  return camel if camel in ANGLE_EPS_CAUSES else "other"


def fill_angle_eps(angle_eps, car_state, controller) -> None:
  """StarPilotCarState.angleEps from a carstate that has an angle EPS (angle_eps true); untouched otherwise.
  The sender's cause is the controller's (angle_sender.cause), the EPS's own the carstate's
  feedback. Read by attribute, as lkasArming is: nothing brand-specific is imported here."""
  if not getattr(car_state, "angle_eps", False):
    return
  sender = getattr(controller, "angle_sender", None)
  angle_eps.cause = angle_eps_cause_name(getattr(sender, "cause", None))
  fb = getattr(car_state, "angle_fb", None)
  angle_eps.feedbackCause = angle_eps_cause_name(getattr(fb, "cause", 0))
  reason = getattr(fb, "reason", None)
  angle_eps.epsReason = int(reason) if reason is not None else 0
  angle_eps.atLimit = bool(getattr(car_state, "angle_at_limit", False))
  # whether the angle path's steerFaultTemporary may go behind the silent banner (car_specific)
  angle_eps.faultSelfClearing = bool(getattr(car_state, "angle_fault_self_clearing", False))
  seeds = getattr(fb, "seeds", None)
  angle_eps.seeds = int(seeds) & 0xFF if seeds is not None else 0
  delay = getattr(fb, "steer_actuator_delay", None)
  angle_eps.steerActuatorDelay = float(delay) if delay is not None else 0.0
  firmware = getattr(fb, "firmware", None)
  angle_eps.firmwareBuild, angle_eps.firmwareCalId = (int(firmware[0]) & 0xFF, int(firmware[1]) & 0xFFFF) if firmware else (0, 0)
  # the latest 0x6B3 flags and LAW / MOTOR pages (opendbc angle.Page 1 / 3), for logs
  slow = getattr(fb, "slow", None)
  if slow:
    angle_eps.dSat, angle_eps.stockClip, angle_eps.targetClamp = bool(slow["d_sat"]), bool(slow["stock_clip"]), bool(slow["tgt_clamp"])
  pages = getattr(fb, "pages", {})
  if law := pages.get(1):
    angle_eps.authority = int(law["authority"]) & 0xFF
  if motor := pages.get(3):
    angle_eps.motor = int(motor["motor"])   # decode_slow: signed 16 bit
    angle_eps.hands = int(motor["hands"]) & 0xFF
    angle_eps.driverAssist, angle_eps.driverOppose = bool(motor["assist"]), bool(motor["drv_oppose"])
  # the THETA trim the EPS learned (page TRIM, build 0x14), for logs
  trim = getattr(fb, "trim_deg", None)
  angle_eps.thetaTrim = float(trim) if trim is not None else 0.0
  angle_eps.thetaTrimLearn = bool(getattr(fb, "trim_learn", False))
  # item M's measurement pages (build 0x15 with EN_M), raw, for logs; untouched until the first of them
  offset, conf, lag = getattr(fb, "coarse_offset", None), getattr(fb, "coarse_conf", None), getattr(fb, "meas_lag", None)
  ok_b, fine_bad = getattr(fb, "abs_ok_b", None), getattr(fb, "fine_bad_raw", None)
  if any(v is not None for v in (offset, conf, lag, ok_b, fine_bad)):
    angle_eps.hasMeasurement = True
    angle_eps.coarseOffset = int(offset) if offset is not None else 0
    angle_eps.coarseConf = int(conf) & 0xFFFF if conf is not None else 0
    angle_eps.lagSample = int(lag) if lag is not None else -128
    angle_eps.absOkB = int(ok_b) & 0xFF if ok_b is not None else 0
    angle_eps.fineBad = int(fine_bad) & 0xFF if fine_bad is not None else 0
  timer = getattr(fb, "pass_timer", None)   # MEAS_PASS: TCNT_1 counts of 0.8 us into the main tick. V6 sends it without the others
  angle_eps.passTimer = int(timer) & 0xFFFF if timer is not None else 0
  timer_max = getattr(fb, "pass_timer_max", None)
  angle_eps.passTimerMax = int(timer_max) & 0xFFFF if timer_max is not None else 0
  # V6's LIMIT page and the log-only checks (opendbc angle_v6.LimitWatch), for logs; untouched until there is something
  if limit := getattr(fb, "limit", None):
    angle_eps.hasLimit = True
    angle_eps.limitSetId = int(limit["set_id"]) & 0xFF
    angle_eps.limitEnvK = int(limit["env_k"]) & 0xFFFF
    angle_eps.limitFlags = int(limit["limit_flags"]) & 0xFF
  # V6's word that its steering law is suspect (car_specific.update_angle_eps makes the alerts of it)
  angle_eps.lawSuspect, angle_eps.lawFault = bool(getattr(fb, "law_suspect", False)), bool(getattr(fb, "law_fault", False))
  if getattr(sender, "lat_active", False):
    angle_eps.lawWarning = int(getattr(car_state, "angle_law_warning", 0))
  if unasked := getattr(car_state, "unasked_torque", None):
    angle_eps.unaskedTorque, angle_eps.unaskedTorqueSeen = unasked.on, unasked.seen
  watch = getattr(car_state, "angle_watch", None)
  if watch is None or not getattr(watch, "enabled", False):
    return
  angle_eps.limitPages, angle_eps.zonePages = int(watch.limit_pages), int(watch.zone_pages)
  angle_eps.twinPages, angle_eps.ratePages = int(watch.twin_pages), int(watch.rate_pages)
  angle_eps.flagPagesHandsOff = int(watch.flag_pages_hands_off)
  angle_eps.appliedLimit = int(watch.dlim) & 0xFFFF if watch.dlim is not None else 0
  angle_eps.appliedSlew = int(watch.slew) & 0xFFFF if watch.slew is not None else 0
  if watch.speed_diff is not None:
    angle_eps.hasSpeedCheck = True
    angle_eps.epsSpeedDiff, angle_eps.epsSpeedDiffMax = float(watch.speed_diff), float(watch.speed_diff_max)
  angle_eps.wheelRateExcursions = int(watch.rate_excursions)
  angle_eps.wheelRateExcursionsHandsOff = int(watch.rate_excursions_hands_off)
  angle_eps.wheelRateRatioMax = float(watch.rate_ratio_max)
  angle_eps.ceilingOverFrames = int(watch.ceiling_over_frames)
  angle_eps.ceilingOverMax = max(-0x8000, min(0x7FFF, int(watch.ceiling_over_max)))
  angle_eps.wheelRateStopExcursionsHandsOff = int(watch.rate_excursions_stop_hands_off)


# The share of the EPS's limit that counts as all of it: 0x241 comes in steps of 4 counts, under 1% of the limit
AT_LIMIT_SHARE = 0.97


def steer_limit(controller, angle_eps, limited: bool, CP=None, torque: float = 0., v_ego: float = 0.) -> bool:
  """While the angle EPS isn't being steered at all, "Turn Exceeds Steering Limit" isn't what is wrong: the plan's distance from the
  wheel is not the EPS's doing. The controller's timer starts over and the flag is off; the angle EPS's own alerts say why.

  While it is, delivering all the torque it can at this speed counts as the limit too, as it does steering by torque. On its
  own the 2.5 deg rule waits until my car turns about 30% less than asked at 77 mph."""
  if angle_eps.cause == 'none':
    limit = None if CP is None else delivered_torque_limit(CP, v_ego)
    controller.eps_at_limit = limit is not None and abs(torque) >= AT_LIMIT_SHARE * limit
    return limited
  controller.eps_at_limit = False
  controller.sat_time = 0.
  return False
