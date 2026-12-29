"""My Mazda3 through a shift, and MAIN going off and on, with card's own always-on lateral checks in a loop.

The events, the 10 Hz Panda reports and the one cycle old messages follow the drive on 28 Dec 2026 where AOL stayed off
after I backed up and drove off again."""
import types
from types import SimpleNamespace

import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.tests.test_steer_to_zero_eps import CX5_2022_EPS
from opendbc.car.mazda.values import CAR
from openpilot.selfdrive.car.card import Car
from openpilot.starpilot.aol.intent import AolSettings
from openpilot.starpilot.aol.runtime import decide_axes
from openpilot.starpilot.aol.tests.test_mazda_eps_recovery import set_events
from openpilot.starpilot.aol.transport_pause import TransportPauseFeedback
from openpilot.starpilot.aol.vehicle import native_latch_rejected
from openpilot.starpilot.car.mazda.stock_intent import MazdaStockCardIntent
from openpilot.starpilot.tests.test_ford_reverse_intent import NOW, PRODUCER, change, sample

MS = 1_000_000
CARS = [CAR.MAZDA_3_2014, CAR.MAZDA_CX5_2022]
# (ms, what changes): stop from Drive, shift out, back up, get out in Park, get back in, drive off
SHIFT_TO_PARK = [
  (300, {'brakePressed': True}), (500, {'gearShifter': 'unknown'}), (540, {'gearShifter': 'neutral'}),
  (740, {'gearShifter': 'unknown'}), (780, {'gearShifter': 'reverse'}), (900, {'brakePressed': False}),
  (1500, {'brakePressed': True, 'standstill': True}), (1600, {'gearShifter': 'unknown'}), (1660, {'gearShifter': 'park'}),
  (1700, {'brakePressed': False, 'seatbeltUnlatched': True}), (1800, {'doorOpen': True}),
]
BACK_TO_DRIVE = [
  (3500, {'doorOpen': False}), (3600, {'seatbeltUnlatched': False}), (3700, {'brakePressed': True}),
  (3800, {'gearShifter': 'unknown'}), (3860, {'gearShifter': 'reverse'}), (3920, {'gearShifter': 'neutral'}),
  (3940, {'gearShifter': 'unknown'}), (3960, {'gearShifter': 'drive'}), (4300, {'brakePressed': False}),
  (4500, {'standstill': False}),
]


def events_for(state, extra=()):
  gear = state.gearShifter
  events = []
  if gear != 'drive':
    events.append({'name': 'wrongGear', 'softDisable': True})
  if gear == 'reverse':
    events.append({'name': 'reverseGear', 'userDisable': True})
  if state.doorOpen:
    events.append({'name': 'doorOpen', 'softDisable': True})
  if state.seatbeltUnlatched:
    events.append({'name': 'seatbeltNotLatched', 'softDisable': True})
  if not state.cruiseState.available:
    events.append({'name': 'wrongCarMode', 'userDisable': True})
  if state.brakePressed and not state.standstill:
    events.append({'name': 'pedalPressed', 'userDisable': True})
  return [*events, *extra, {'name': 'pcmDisable', 'userDisable': True}]


class Loop:
  def __init__(self, identity, *, report_offset=0, late=False):
    fw = [structs.CarParams.CarFw(ecu=structs.CarParams.Ecu.eps, address=0x730, fwVersion=CX5_2022_EPS, brand='mazda')]
    self.cp = CarInterface.get_params(identity, gen_empty_fingerprint(), fw, False, False, False)
    self.cp.alternativeExperience = 32
    self.cp.fingerprintSource = 'fw'
    self.state = structs.CarState(canValid=True, gearShifter='drive', vEgo=3.)
    self.state.cruiseState.available = False
    settings = AolSettings(True, 0., 0, 0, (0, 0, 0), (0, 0, 0))
    self.card = SimpleNamespace(CP=self.cp, aol_card_intent=MazdaStockCardIntent(self.cp, settings), aol_settings=settings,
                                aol_transport_feedback=TransportPauseFeedback(self.cp), aol_process_fault_context=None,
                                slc_producer_session=PRODUCER, CI=SimpleNamespace(CS=SimpleNamespace(), can_parsers={}))
    for name in ('aol_disarming_fault', 'aol_cancel_source', 'aol_honda_brake_source', 'aol_gm_withdrawal_source'):
      setattr(self.card, name, types.MethodType(getattr(Car, name), self.card))
    self.offset = report_offset
    self.late = late  # card wakes up just before selfdrived's answer, so it works from the one before
    self.token = False
    self.requested = self.allowed = False
    self.report_ns = 0
    self.events = self.sent = None
    self.events_ns = 0
    self.axis = self.last_axis = (False, False, False, 'none')
    self.last_events, self.last_events_ns = None, 0
    self.t = 0
    self.steering = []
    self.armed = []

  def run(self, until, changes=(), extra=(), **sm_change):
    changes = sorted(changes, key=lambda c: c[0])
    intent, feedback = self.card.aol_card_intent, self.card.aol_transport_feedback
    while self.t < until:
      self.t += 10
      now = NOW + self.t * MS
      while changes and changes[0][0] <= self.t:
        for name, value in changes.pop(0)[1].items():
          if name == 'main':
            self.state.cruiseState.available = value
          else:
            setattr(self.state, name, value)
      state = self.state
      # Panda acts on the lever and MAIN right away, but only reports at 10 Hz. It keeps its grant while card is armed.
      if not state.cruiseState.available:
        self.token, main_was_off = False, True
      else:
        main_was_off = getattr(self, 'main_off', False)
        self.token = self.token or main_was_off
      self.main_off = not state.cruiseState.available
      if (self.t + self.offset) % 100 == 0:
        # card reads both at once, so a report never answers a request card hasn't seen
        asked = (self.last_axis if self.late else self.axis)[0]
        self.token = self.token and (intent.allowed_latch or asked or main_was_off)
        self.requested = asked
        self.allowed = bool(self.requested and self.token and state.gearShifter == 'drive' and not state.standstill)
        self.report_ns = now - MS

      # card still has the messages from its previous cycle
      stamp = now - (15 if self.late else 5) * MS
      desired, active, ack, reason = self.last_axis if self.late else self.axis
      seen, seen_ns = (self.last_events, self.last_events_ns) if self.late else (self.events, self.events_ns)
      sm, native = sample(self.cp, stamp, self.report_ns or stamp, self.t, active=active, requested=self.requested,
                          allowed=self.allowed, event_stamp=seen_ns or stamp)

      def fill(axis, desired=desired, ack=ack, reason=reason):
        axis.desiredLateral, axis.nativeAcknowledged, axis.faultReason = desired, ack, reason
      change(sm, 'aolAxisState', fill)
      if sm_change:
        change(sm, 'aolAxisState', lambda axis: [setattr(axis, k, v) for k, v in sm_change.items()])
      set_events(sm, *(seen or events_for(state)))
      updated, self.sent = seen_ns != self.sent, seen_ns
      self.card.sm = sm
      lost = feedback.observe(sm, self.cp, state, now, latched=intent.allowed_latch, intent_producer_session=PRODUCER,
                              main_arm_ns=intent.physical_arm_ns)
      fault = True if lost else None
      if updated:
        fault = lost or self.card.aol_disarming_fault(state, seen_ns, now)
      pending = not lost and feedback.mazda_restriction_native_ns == native.observedMonoTime
      rejected = not pending and native_latch_rejected(self.cp, native, state=state)
      intent.update(state.as_reader(), fault_active=fault, now_ns=now, native_rejection_ns=native.observedMonoTime if rejected else 0)

      # selfdrived answers this CarState
      self.last_axis, self.last_events, self.last_events_ns = self.axis, self.events, self.events_ns
      latch, pause_lat, pause_long = intent.output(state)
      blocked = state.gearShifter in ('unknown', 'park') or not state.cruiseState.available
      axis = decide_axes(standard_lateral=False, standard_longitudinal=False, native=native, car_state=state, initialized=True,
        intent=SimpleNamespace(allowedLatch=latch, pauseLateral=pause_lat, pauseLongitudinal=pause_long), model_ready=True,
        no_entry=blocked, immediate_disable=False, dm_lockout=False, pause_brake_mps=0.)
      self.axis = (axis.desired_lateral, axis.lateral_active, axis.native_acknowledged,
                   'availabilityPause' if state.gearShifter == 'unknown' else 'none')
      events = events_for(state, extra)
      if events != self.events or self.t % 1000 == 0:
        self.events, self.events_ns = events, now + 5 * MS
      self.armed.append(intent.allowed_latch)
      self.steering.append(axis.lateral_active)
      assert not axis.lateral_active or state.gearShifter == 'drive'
    return self

  def start(self):
    self.run(100)
    self.run(300, [(110, {'main': True})])
    assert self.armed[-1] and self.steering[-1]
    return self


@pytest.mark.parametrize('identity', CARS)
@pytest.mark.parametrize('offset', range(0, 100, 10))
@pytest.mark.parametrize('late', [False, True])
def test_stays_armed_from_drive_to_park_and_back(identity, offset, late):
  loop = Loop(identity, report_offset=offset, late=late).start()
  loop.run(3400, SHIFT_TO_PARK)
  assert loop.armed[-1] and not any(loop.steering[60:])
  loop.run(5000, BACK_TO_DRIVE)
  assert all(loop.armed[20:])
  # nothing until it moves again, then as soon as Panda answers
  assert not any(loop.steering[60:449])
  assert loop.steering[-1] and all(loop.steering[475:])


@pytest.mark.parametrize('identity', CARS)
@pytest.mark.parametrize('offset', range(0, 100, 10))
@pytest.mark.parametrize('late', [False, True])
def test_a_tap_into_neutral_while_moving_steers_again(identity, offset, late):
  loop = Loop(identity, report_offset=offset, late=late).start()
  loop.run(1200, [(500, {'gearShifter': 'neutral'}), (700, {'gearShifter': 'drive'})])
  assert all(loop.armed[20:]) and loop.steering[-1]
  assert not any(loop.steering[50:70])


@pytest.mark.parametrize('identity', CARS)
@pytest.mark.parametrize('offset', range(0, 100, 10))
@pytest.mark.parametrize('off_ms', [150, 250, 440, 1500])
@pytest.mark.parametrize('late', [False, True])
def test_every_main_press_arms(identity, offset, off_ms, late):
  loop = Loop(identity, report_offset=offset, late=late).start()
  end = 600 + off_ms
  loop.run(end + 300, [(600, {'main': False}), (end, {'main': True})])
  assert not any(loop.armed[59:end // 10 - 1])
  assert all(loop.armed[end // 10 - 1:]) and loop.steering[-1]


@pytest.mark.parametrize('identity', CARS)
@pytest.mark.parametrize('when', [510, 1200, 3000])
def test_main_off_out_of_drive_turns_it_off(identity, when):
  loop = Loop(identity).start()
  loop.run(5000, [*SHIFT_TO_PARK, *BACK_TO_DRIVE, (when, {'main': False})])
  assert not any(loop.armed[when // 10 - 1:]) and not any(loop.steering[60:])


@pytest.mark.parametrize('identity', CARS)
@pytest.mark.parametrize('fault', ['steerFaultPermanent', 'accFaulted', 'vehicleSensorsInvalid', 'canTimeout'])
def test_a_real_fault_out_of_drive_turns_it_off(identity, fault):
  loop = Loop(identity).start()
  loop.run(5000, [*SHIFT_TO_PARK, *BACK_TO_DRIVE, (2500, {fault: True}), (2600, {fault: False})])
  assert loop.armed[248] and not any(loop.armed[250:])


@pytest.mark.parametrize('event', [{'name': 'controlsMismatch', 'immediateDisable': True}, {'name': 'commIssue', 'softDisable': True},
                                   {'name': 'buttonCancel', 'userDisable': True}])
def test_other_events_out_of_drive_turn_it_off(event):
  loop = Loop(CAR.MAZDA_3_2014).start()
  loop.run(2500, SHIFT_TO_PARK)
  assert loop.armed[-1]
  loop.run(2600, extra=[event])
  loop.run(5000, BACK_TO_DRIVE)
  assert not any(loop.armed[260:]) and not any(loop.steering[60:])


@pytest.mark.parametrize('change_', [{'sessionId': 'other'}, {'intentProducerSessionId': 'other'}, {'faultReason': 'critical'},
                                     {'desiredLongitudinal': True}, {'qualified': False}])
def test_a_different_or_failed_axis_turns_it_off(change_):
  loop = Loop(CAR.MAZDA_3_2014).start()
  loop.run(2500, SHIFT_TO_PARK)
  assert loop.armed[-1]
  loop.run(2600, **change_)
  assert not loop.armed[-1]


def test_an_unreadable_gear_only_gets_a_second():
  loop = Loop(CAR.MAZDA_3_2014).start()
  loop.run(3000, [(400, {'gearShifter': 'unknown'})])
  assert loop.armed[135] and not loop.armed[145] and not any(loop.steering[45:])


def test_door_or_belt_open_in_drive_still_turns_it_off():
  for name in ('doorOpen', 'seatbeltUnlatched'):
    loop = Loop(CAR.MAZDA_3_2014).start()
    changes = [c for c in BACK_TO_DRIVE if name not in c[1]]
    loop.run(5000, [*SHIFT_TO_PARK, *changes])
    assert loop.armed[390] and not loop.armed[-1], name
