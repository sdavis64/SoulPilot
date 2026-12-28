"""When the angle EPS doubts its own steering, or ended it, one press of CANCEL or the brake ends steering, and nothing brings it back
until the car is restarted. The rule is ZoomPilot's by Zeph Leggett (its mads/mads.py, after its test_mads_suspect_steering.py); what
it ends here is SoulPilot's Always On Lateral and ordinary engagement."""
from types import SimpleNamespace
from typing import cast

import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.stock_aol import qualified
from opendbc.car.mazda.values import CAR
from openpilot.cereal import log
from openpilot.selfdrive.selfdrived.events import ET, Events
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD
from openpilot.starpilot.aol.intent import AOL_TOGGLE, AolSettings
from openpilot.starpilot.aol.runtime import AxisDecision
from openpilot.starpilot.aol.wire import IntentState, PandaSlot, SafetyState
from openpilot.starpilot.car.events import event_rules
from openpilot.starpilot.car.mazda import angle_eps_events as E
from openpilot.starpilot.car.mazda.tests.angle_eps_harness import car_state_sp

NOW = 4_000_000_000
V5, V6 = b'KSD5+3210X+C+00'.ljust(24, b'\0'), b'KSD5+3210X+D+00'.ljust(24, b'\0')


def car_params(eps):
  fw = [structs.CarParams.CarFw(ecu=structs.CarParams.Ecu.eps, address=0x730, fwVersion=eps, brand='mazda')]
  cp = CarInterface.get_params(CAR.MAZDA_3_2014, gen_empty_fingerprint(), fw, False, False, False)
  cp.alternativeExperience = 32
  return cp


def car_state(brake=False, cancel=False):
  cs = structs.CarState(canValid=True, gearShifter='drive', vEgo=20., brakePressed=brake)
  cs.cruiseState.available = True
  if cancel:
    cs.buttonEvents = [structs.CarState.ButtonEvent(type='cancel', pressed=True)]
  return cs


class Drive:
  def __init__(self, eps=V6):
    self.cp = car_params(eps)
    self.eps = E.AngleEpsEvents(self.cp, SimpleNamespace(get_bool=lambda _: False))
    self.events = Events()

  def step(self, n=1, suspect=False, ended=False, unasked=False, steering=True, before=(), **state):
    for _ in range(n):
      cs, angle = car_state(**state), car_state_sp().zoompilot.angleEps
      angle.lawSuspect, angle.lawFault, angle.unaskedTorqueSeen = suspect, ended, unasked
      self.events = Events()
      self.eps.update(cs, angle, self.events, steering=steering, samples=(*before, cs))
    return self.lateral(cs)

  def lateral(self, cs):
    """What selfdrived really decides for Always On Lateral with this state."""
    config = self.cp.safetyConfigs[0]
    model, word = int(config.safetyModel.raw), int(config.safetyParam)
    slot = PandaSlot(0, 'panda', model, word, self.cp.alternativeExperience)
    intent = IntentState('card', 1, NOW, NOW, NOW + 200_000_000, True, False, False, True, True)
    native = SafetyState(1, True, NOW, NOW + 200_000_000, model, word, True, False, True, False, 'panda', 'axis', NOW, (slot,))
    sm = type('SM', (dict,), {'all_checks': lambda self, services=None: True})(
      driverMonitoringState=SimpleNamespace(alertLevel=0, lockout=False, alwaysOnLockout=False),
      extrinsicsCalibration=SimpleNamespace(calStatus=log.ExtrinsicsCalibration.Status.calibrated))
    sd = SimpleNamespace(CP=self.cp, active=False, enabled=False, initialized=True, sm=sm,
                         aol_settings=AolSettings(True, 0., AOL_TOGGLE, 0, (0, 0, 0), (0, 0, 0)),
                         aol_axis_decision=AxisDecision(lateral_active=True, native_acknowledged=True), aol_car_state_log_ns=NOW,
                         aol_session_id='axis', aol_dm_lateral_inhibit=False, nostalgia_paddle_cancel=False, events=Events(),
                         angle_eps_events=self.eps, angle_eps_lateral_off=self.eps.lateral_off)
    return SelfdriveD._decide_aol_axes(cast(SelfdriveD, sd), cs, intent, native, now_ns=NOW).lateral_active


@pytest.mark.parametrize("eps", [V5, V6])
def test_a_healthy_angle_eps_steers_and_a_press_is_as_ever(eps):
  d = Drive(eps)
  assert qualified(d.cp, marked_only=True), "Always On Lateral stays with the angle firmware"
  assert d.step(5) and d.step(cancel=True) and d.step(brake=True) and d.step(5)
  assert not d.eps.lateral_off and E.REFUSE_EVENT not in d.events.names


@pytest.mark.parametrize("press", ["cancel", "brake"])
def test_one_press_ends_it(press):
  d = Drive()
  assert d.step(50, suspect=True), "the warning alone ends nothing"
  assert not d.step(suspect=True, **{press: True}), "on the very frame"
  assert not d.step(100, suspect=True), "let go: it stays off"


@pytest.mark.parametrize("press", ["cancel", "brake"])
def test_a_press_shorter_than_a_selfdrived_step_counts(press):
  d = Drive()
  d.step(5, suspect=True)
  assert not d.step(suspect=True, before=(car_state(**{press: True}),))


def test_the_foot_already_on_the_brake():
  d = Drive()
  d.step(20, brake=True)
  assert d.step(100, suspect=True, brake=True), "the warning takes nothing away at its own moment"
  assert d.step(5, suspect=True) and not d.step(suspect=True, brake=True)
  d = Drive()
  d.step(5)
  assert d.step(20, suspect=True, brake=True), "pressed in the frame in which the warning comes"


def test_the_eps_ended_it_itself():
  d = Drive()
  d.step(5)
  # until its torque has run out openpilot's STANDBY keeps the camera off the EPS
  assert d.step(E.ANGLE_EPS_ENDED_FRAMES, ended=True)
  assert not d.step(ended=True) and not d.step(100, ended=True)


@pytest.mark.parametrize("why", ["suspect", "ended", "unasked"])
def test_nothing_engages_again(why):
  d = Drive()
  d.step(5)
  assert not d.step(steering=False, **{why: True}), "off for another reason: it doesn't come back"
  assert E.REFUSE_EVENT in d.events.names
  rule = event_rules(d.cp)[E.REFUSE_EVENT]
  assert set(rule) == {ET.NO_ENTRY} and rule[ET.NO_ENTRY].alert_text_2 == "Restart the Car"


def test_unasked_torque_alone_leaves_steering_to_openpilot():
  assert Drive().step(50, unasked=True)


@pytest.mark.parametrize("cp", [structs.CarParams(brand='toyota'), structs.CarParams(brand='mazda')])
def test_other_cars_get_nothing(cp):
  assert event_rules(cp) == {}
  events = Events()
  eps = E.AngleEpsEvents(cp, SimpleNamespace(get_bool=lambda _: False))
  angle = car_state_sp().zoompilot.angleEps
  angle.lawSuspect = angle.lawFault = angle.unaskedTorqueSeen = True
  eps.update(car_state(brake=True), angle, events, steering=False)
  assert not eps.names and not eps.lateral_off and not events.names


def test_the_cancel_button_reaches_openpilot_with_the_angle_eps():
  from opendbc.car.mazda.carstate import CarState
  cs = CarState(car_params(V6))
  parsers = CarState.get_can_parsers(cs.CP)
  cs.update(parsers)
  from opendbc.car import Bus
  parsers[Bus.pt].vl["CRZ_BTNS"]["CAN_OFF"] = 1
  assert [(b.type, b.pressed) for b in cs.update(parsers).buttonEvents if b.type == 'cancel'] == [('cancel', True)]
