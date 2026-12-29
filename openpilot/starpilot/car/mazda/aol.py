from opendbc.car import structs
from opendbc.car.mazda.stock_aol import qualified, safety_param, temporary_restriction
from opendbc.car.mazda.values import MazdaSafetyFlags
from openpilot.starpilot.aol.policy import AolVehiclePolicy
from openpilot.starpilot.car.mazda.stock_intent import MazdaStockCardIntent

SHIFTING_MAX_NS = 1_000_000_000  # how long the lever can read "between gears" before it counts as a fault


def policy_for(cp):
  admitted = qualified(cp)
  return AolVehiclePolicy(intent_supported=admitted, settings_supported=admitted, runtime_supported=admitted,
                          normal_runtime_supported=admitted, ordinary_axis_ack_required=qualified(cp, marked_only=True),
                          explicit_latch=admitted, alternative_experience_addition=32 if admitted else 0)


def native_profile_supported(model, param):
  # 0 on the CX-5/CX-9, the EPS envelope alone on the 2014 Mazda3 (stock_aol.RELAY_CARS)
  return model == int(structs.CarParams.SafetyModel.mazda) and param in (
    0, int(MazdaSafetyFlags.EPS_HW), int(MazdaSafetyFlags.EPS_HW | MazdaSafetyFlags.ANGLE))


def native_accepts_cp(cp, model, param):
  return qualified(cp, marked_only=True) and native_profile_supported(model, param) and param == safety_param(cp)


def native_latch_rejected(cp, native):
  return qualified(cp, marked_only=True) and native.requestedLateral and not native.lateralAllowed


def ordinary_axis_request_allowed(cp, state):
  return qualified(cp, marked_only=True) and state.canValid and not state.canTimeout and not state.steerFaultPermanent


def retain_on_native_denial(cp, native, state):
  return temporary_restriction(cp, state)


def create_intent(cp, settings):
  return MazdaStockCardIntent(cp, settings)


def physical_cancel_lateral_allowed(cp, cs, intent, native, *, settings, previous,
                                    source_ns, now_ns, axis_session_id) -> bool:
  """Let the mapped intent owner apply Cancel while retaining a granted LAT axis."""
  from openpilot.starpilot.aol.intent import ButtonType
  from openpilot.starpilot.aol.runtime import (AXIS_MAX_AGE_NS, INTENT_MAX_AGE_NS, SAFETY_MAX_AGE_NS,
                                               native_inventory_matches_cp)
  try:
    return bool(qualified(cp, marked_only=True) and settings is not None and settings.enabled and
      previous is not None and previous.lateral_active and previous.native_acknowledged and
      intent is not None and intent.settingsQualified and intent.allowedLatch and intent.lateralArmed and
      not intent.pauseLateral and intent.producerSessionId and intent.carStateLogMonoTime == source_ns and
      0 < source_ns <= intent.observedMonoTime <= now_ns <= intent.validUntilMonoTime and
      now_ns - source_ns <= AXIS_MAX_AGE_NS and now_ns - intent.observedMonoTime <= INTENT_MAX_AGE_NS and
      intent.validUntilMonoTime - intent.observedMonoTime <= SAFETY_MAX_AGE_NS and
      cs.canValid and not cs.canTimeout and cs.cruiseState.available and not cs.steerFaultTemporary and
      not cs.steerFaultPermanent and not cs.accFaulted and not cs.doorOpen and
      any(event.type == ButtonType.cancel for event in cs.buttonEvents) and
      native is not None and native.compatible and int(native.protocolVersion) == 1 and
      axis_session_id and native.axisSessionId == axis_session_id and native.requestedLateral and native.lateralAllowed and
      native_accepts_cp(cp, native.safetyModel, native.safetyParam) and native.pandaInventory and
      native_inventory_matches_cp(native, cp) and
      0 < native.observedMonoTime <= now_ns <= native.validUntilMonoTime and
      now_ns - native.observedMonoTime <= SAFETY_MAX_AGE_NS and
      native.validUntilMonoTime - native.observedMonoTime <= SAFETY_MAX_AGE_NS)
  except (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError):
    return False


def expected_stopped_lateral_denial(cp, state, native, *, sm, axis_session_id, now_ns):
  from openpilot.starpilot.aol.transport_pause import _configured_transport_native

  return bool(qualified(cp, marked_only=True) and state.canValid and not state.canTimeout and
    state.standstill and state.gearShifter == structs.CarState.GearShifter.drive and
    state.cruiseState.available and not state.steerFaultPermanent and not state.accFaulted and
    native is not None and native.pandaInventory and native.requestedLateral and not native.lateralAllowed and
    not native.requestedLongitudinal and not native.longitudinalAllowed and
    _configured_transport_native(sm, cp, axis_session_id, now_ns, native, allow_restricted_lateral=True) == native)


def retain_shift(feedback, sm, cp, state, axis, stamp, now_ns, *, latched, producer, current, main_arm_ns):
  """Stay armed while the lever is out of Drive and MAIN is still on.

  The GEAR signal reads 0 while the lever moves, which comes through as an unknown gear, and that used to turn AOL off
  on every shift with nothing to turn it back on. This only keeps the intent. Card, selfdrived and Panda each refuse
  to steer in any gear but Drive."""
  from openpilot.cereal import log
  from openpilot.starpilot.aol.runtime import AXIS_MAX_AGE_NS, SAFETY_MAX_AGE_NS
  from openpilot.starpilot.aol.transport_pause import _configured_transport_native

  gears = structs.CarState.GearShifter
  names = log.OnroadEvent.EventName
  if not latched or not qualified(cp, marked_only=True):
    feedback.mazda_shift = (0, 0, 0)
    return False
  started_ns, last_ns, unknown_ns = feedback.mazda_shift
  shifted = state.gearShifter in (gears.park, gears.reverse, gears.neutral, gears.unknown)
  if shifted:
    unknown_ns = (unknown_ns or now_ns) if state.gearShifter == gears.unknown else 0
    started_ns, last_ns = started_ns or now_ns, now_ns
    feedback.mazda_shift = (started_ns, last_ns, unknown_ns)
  elif state.gearShifter != gears.drive or not 0 < last_ns <= now_ns <= last_ns + SAFETY_MAX_AGE_NS:
    # Back in Drive for longer than one Panda report, so the normal checks take over.
    feedback.mazda_shift = (0, 0, 0)
    return False
  if (feedback.failed or feedback.paused or feedback.pending_event or feedback.retention_started_ns or
      unknown_ns and now_ns - unknown_ns > SHIFTING_MAX_NS or
      not state.canValid or state.canTimeout or not state.cruiseState.available or state.accFaulted or
      state.steerFaultPermanent or state.vehicleSensorsInvalid or state.steeringDisengage or
      not shifted and (state.doorOpen or state.seatbeltUnlatched)):
    return False
  # A late axis can't steer here either, so out of Drive it gets as long as a Panda report does.
  if not current and not (shifted and sm.seen['aolAxisState'] and sm.valid['aolAxisState'] and sm.alive['aolAxisState'] and
                          axis.qualified and axis.faultSessionId == axis.sessionId and
                          0 < stamp == axis.observedMonoTime <= now_ns <= stamp + SAFETY_MAX_AGE_NS):
    return False
  prior = feedback.signature
  epoch = int(axis.intentIntegrityEpoch)
  if (not axis.sessionId or not producer or axis.intentProducerSessionId != producer or
      str(axis.faultReason) not in ('none', 'availabilityPause') or
      not 0 < axis.sourceCarStateMonoTime <= stamp <= axis.sourceCarStateMonoTime + AXIS_MAX_AGE_NS or
      feedback.session and (axis.sessionId != feedback.session or prior is None or prior[14:16] != (producer, epoch)) or
      axis.desiredLongitudinal or axis.longitudinalActive):
    return False
  if axis.desiredLateral or axis.lateralActive:
    if not shifted:
      # Drive was asked for again. An answer goes through the normal checks, only the wait for it stays here.
      if axis.lateralActive or not axis.nativeAcknowledged:
        return False
    elif (not axis.sourceCarStateMonoTime <= started_ns <= now_ns <= axis.sourceCarStateMonoTime + AXIS_MAX_AGE_NS or
          state.gearShifter == gears.reverse and state.gasPressed):
      # Only the last request from before the shift can still be here.
      return False
  event_ns = int(sm.logMonoTime['onroadEvents'])
  # Until Drive is back, getting out of the car is fine. The old MAIN off event can also be one cycle behind.
  soft = (names.wrongGear, names.steerTempUnavailable, *((names.doorOpen, names.seatbeltNotLatched) if shifted else ()))
  main_race = 0 < event_ns < main_arm_ns <= now_ns <= main_arm_ns + AXIS_MAX_AGE_NS
  if (not sm.seen['onroadEvents'] or not sm.valid['onroadEvents'] or not sm.alive['onroadEvents'] or
      not 0 < event_ns <= now_ns or now_ns - event_ns > 1_500_000_000 or
      any(e.immediateDisable or e.softDisable and e.name not in soft or
          e.userDisable and not (e.name in (names.pedalPressed, names.reverseGear) or
                                e.name == names.pcmDisable and not state.cruiseState.enabled or
                                e.name == names.wrongCarMode and main_race)
          for e in sm['onroadEvents'])):
    return False
  native = _configured_transport_native(sm, cp, str(axis.sessionId), now_ns, allow_restricted_lateral=True)
  if (native is None or not native.pandaInventory or native.requestedLongitudinal or native.longitudinalAllowed or
      feedback.session and feedback.healthy_inventory and (
        native.observedMonoTime < feedback.healthy_native_ns or
        (native.pandaSerial, tuple(p.hardwareSerial for p in native.pandaInventory)) != feedback.healthy_inventory)):
    return False
  feedback.mazda_shift_qualified = True
  feedback.mazda_restriction_native_ns = int(native.observedMonoTime)
  return True


def retain_pending_restriction(feedback, sm, cp, state, axis, stamp, now_ns, *, latched, producer):
  """Retain intent across a physical restriction and its pending LAT grant."""
  from openpilot.cereal import log
  from openpilot.starpilot.aol.runtime import AXIS_MAX_AGE_NS, SAFETY_MAX_AGE_NS
  from openpilot.starpilot.aol.transport_pause import _configured_transport_native

  prior = feedback.signature
  physical = state.steerFaultTemporary or state.standstill
  restricted_ns = getattr(feedback, 'mazda_restriction_ns', 0)
  recovering = 0 < restricted_ns <= now_ns <= restricted_ns + SAFETY_MAX_AGE_NS
  active_eps = bool(state.steerFaultTemporary and axis.lateralActive and
    axis.desiredLateral and axis.nativeAcknowledged and str(axis.mode) == 'lateralOnly')
  eps_on_previous_grant = bool(active_eps and prior is not None and
    prior[9] and prior[11] and prior[13] and not prior[10] and not prior[12] and
    0 < prior[8] <= prior[2] <= now_ns <= prior[4])
  # EPS can reblock on the first Card sample to receive the recovered LAT axis.
  eps_on_recovered_grant = bool(active_eps and recovering and prior is not None and
    not (prior[9] or prior[10] or prior[12]) and restricted_ns <= axis.observedMonoTime)
  if (not latched or feedback.failed or feedback.paused or feedback.pending_event or feedback.retention_started_ns or
      not qualified(cp, marked_only=True) or not state.canValid or state.canTimeout or state.steerFaultPermanent or
      state.gearShifter != structs.CarState.GearShifter.drive or not state.cruiseState.available or
      state.accFaulted or state.doorOpen or state.seatbeltUnlatched or state.vehicleSensorsInvalid or
      state.steeringDisengage or state.buttonEvents or state.regenBraking or
      not (physical or recovering) or
      prior is None or not producer or prior[14:16] != (producer, int(axis.intentIntegrityEpoch)) or axis.intentProducerSessionId != producer or
      prior[5] != 'none' or str(axis.faultReason) != 'none' or
      not feedback.session or axis.sessionId != feedback.session or not feedback.healthy_inventory or
      axis.lateralActive and not (eps_on_previous_grant or eps_on_recovered_grant) or axis.desiredLongitudinal or axis.longitudinalActive or
      not 0 < prior[8] <= axis.sourceCarStateMonoTime <= stamp <= now_ns or
      now_ns - axis.sourceCarStateMonoTime > AXIS_MAX_AGE_NS):
    return False
  event_ns = int(sm.logMonoTime['onroadEvents'])
  names = log.OnroadEvent.EventName
  # A previously accepted brake event can accompany the first released sample.
  brake_sample_ns, brake_event_ns = getattr(feedback, 'mazda_brake', (0, 0))
  brake_event = state.brakePressed or (
    0 < event_ns == brake_event_ns <= brake_sample_ns <= now_ns <= brake_sample_ns + AXIS_MAX_AGE_NS)
  if (not sm.seen['onroadEvents'] or not sm.valid['onroadEvents'] or not sm.alive['onroadEvents'] or
      not 0 < event_ns <= now_ns or now_ns - event_ns > 1_500_000_000 or
      any(e.immediateDisable or e.softDisable and e.name != names.steerTempUnavailable or
          e.userDisable and not (e.name == names.pcmDisable and not state.cruiseState.enabled or
                                e.name == names.pedalPressed and brake_event and not state.gasPressed)
          for e in sm['onroadEvents'])):
    return False
  native = _configured_transport_native(sm, cp, feedback.session, now_ns, allow_restricted_lateral=True)
  if (native is None or not native.pandaInventory or native.requestedLongitudinal or native.longitudinalAllowed or
      eps_on_previous_grant and not native.requestedLateral or
      eps_on_recovered_grant and not (native.requestedLateral and native.lateralAllowed) or
      native.observedMonoTime < feedback.healthy_native_ns or
      (native.pandaSerial, tuple(p.hardwareSerial for p in native.pandaInventory)) != feedback.healthy_inventory):
    return False
  feedback.mazda_restriction_native_ns = int(native.observedMonoTime)
  if physical:
    feedback.mazda_restriction_ns = now_ns
    if state.brakePressed and not state.gasPressed and any(e.name == names.pedalPressed and e.userDisable for e in sm['onroadEvents']):
      feedback.mazda_brake = (now_ns, event_ns)
  return True
