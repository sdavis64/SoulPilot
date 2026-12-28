"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

From ZoomPilot by Zeph Leggett: what the driver is told of the Mazda angle EPS (sunnypilot/selfdrive/car/car_specific.py, with
the texts of selfdrived/events_zp.py) and when a press ends its steering (mads/mads.py end_suspect_steering).

SoulPilot has no event list of its own beside upstream's, so these are Alerts handed to selfdrived's alert manager, and what
refuses an engagement is one upstream event no car uses, with its wording replaced (event_rules).
"""
from openpilot.cereal import custom, log
from opendbc.car import structs
from opendbc.car.mazda.values import MazdaFlags
from openpilot.common.params import Params
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.selfdrived.events import ET, Alert, AlertSize, AlertStatus, AudibleAlert, NoEntryAlert, NormalPermanentAlert, \
  Priority, VisualAlert
from openpilot.starpilot.system.eps_flash.release import OFFERED_NAME

EventName = log.OnroadEvent.EventName
ButtonType = structs.CarState.ButtonEvent.Type
AngleEps = custom.StarPilotCarState.AngleEps
Cause, LawWarning = AngleEps.Cause, AngleEps.LawWarning

EPS_FLASH_LOCK_KEY = "EpsFlashLock"    # starpilot/system/eps_flash: a flash or restore not finished
REFUSE_EVENT = EventName.actuatorsApiUnavailable
# A warning shown while openpilot steers, Always On Lateral on its own included, where the state machine shows no ET.WARNING
STEERING_WARNING = 'angleEpsSteering'

# DRIVE ending on the sender's side (the panda refused it, the EPS never steered, its target clamp)
# retries by itself; this many times within the window is no longer a one-off. The alert holds until
# the window passes with no new one.
ANGLE_EPS_DROP_COUNT = 3
ANGLE_EPS_DROP_WINDOW_FRAMES = round(10. / DT_CTRL)
ANGLE_EPS_DROP_CAUSES = (Cause.pandaRefused, Cause.notRunning, Cause.targetClamp)
# a fault that comes and goes while the driver presses on the wheel is told once in this long
ANGLE_FAULT_PRESS_GAP_FRAMES = round(5. / DT_CTRL)
# From V6's own end of steering: longer than any healthy fall of its torque (2.0 s at most by its design), and long enough to read. What is left after it is
# angleEpsUnaskedTorque's to tell. Only then does openpilot end lateral: until then its STANDBY keeps the camera's frames off the EPS
ANGLE_EPS_ENDED_FRAMES = round(2.5 / DT_CTRL)

# the angle EPS's update hint: the current release, by its name in the flasher (eps_flash releases.json)
EPS_UPDATE_TEXT = f"Update the EPS to {OFFERED_NAME} in Developer settings"

# What ends it stands on the screen: a frightened driver brakes first. One press of either is enough while the law is suspect,
# whatever the settings (end_suspect_steering)
LAW_SUSPECT_ALERT = ("STEERING STUCK", "Hold wheel, press CANCEL or brake", AlertStatus.critical, AlertSize.full, Priority.HIGHEST, VisualAlert.steerRequired)


def permanent(text_1: str, text_2: str) -> dict:
  return {ET.PERMANENT: NormalPermanentAlert(text_1, text_2, priority=Priority.MID)}


ALERTS: dict[str, dict[str, Alert]] = {
  # DRIVE ended on the car side three times within 10 s (panda refused, the EPS never steered, its
  # target clamp): each retries on its own and raises no fault. Held until 10 s pass without one.
  'angleEpsNotSteering': {
    STEERING_WARNING: Alert(
      "Take Control",
      "EPS Is Not Accepting Steering",
      AlertStatus.userPrompt, AlertSize.mid,
      Priority.MID, VisualAlert.steerRequired, AudibleAlert.prompt, .2),
  },
  # The EPS found its own state corrupt and re-initialised (reason 13): steering resumes after the
  # re-arm. One frame per occurrence; the alert's duration keeps it up.
  'angleEpsStateFault': {
    STEERING_WARNING: Alert(
      "EPS Reset Its Steering",
      "Steering resumes on its own",
      AlertStatus.normal, AlertSize.mid,
      Priority.LOW, VisualAlert.steerRequired, AudibleAlert.prompt, 3.),
  },
  # An EPS build or calibration this openpilot does not speak: steerFaultPermanent, so upstream's
  # steerUnavailable already refuses entry and disables, but its "restart the car" does not help.
  # These say which side to update. PERMANENT and MID, over steerUnavailable's LOWER / LOW texts.
  'angleEpsBuildOld': permanent("EPS Firmware Needs Updating", EPS_UPDATE_TEXT),
  # EpsFlashLock (starpilot/system/eps_flash): a flash or restore from the developer page has not ended with the
  # expected image, or a check or backup there found firmware we do not know. steerUnavailable refuses steering,
  # this says why and where to look; true for both causes.
  'angleEpsFlashLocked': permanent("EPS Firmware Not Verified", "No openpilot steering. See EPS page in Developer"),
  'angleEpsBuildNew': permanent("openpilot Older Than EPS Firmware", "Update openpilot"),
  'angleEpsCalUnknown': permanent("Unknown EPS Calibration", EPS_UPDATE_TEXT),
  # The EPS refuses its own calibration block (reason 10 with FAULT): it never clears, a restart
  # does not help, only a reflash of the calibration.
  'angleEpsCalInvalid': permanent("EPS Rejected Its Calibration", "Reflash the EPS calibration"),
  # A feedback frame that breaks the EPS protocol (a call-gap frame with a counter or ARMED set): not
  # the EPS build this openpilot speaks.
  'angleEpsProtocol': permanent("EPS Firmware Not Recognized", EPS_UPDATE_TEXT),
  # V6 never steers by torque: its raised limit would work past its own checks (opendbc values.V6_EPS_FW)
  'angleEpsAngleModeOff': permanent("Steer by Angle Is Off", "Turn it on, or flash the stock EPS"),

  # The EPS suspects its own steering law and goes on steering (V6, 0x6B3 LAW_SUSPECT). Warnings on purpose: openpilot keeps
  # sending its target, since letting go would take the torque away in the bend. It stays while openpilot is engaged, also
  # where steering has ended by itself and does not come back (AngleSender.law_off).
  'angleEpsLawSuspect': {STEERING_WARNING: Alert(*LAW_SUSPECT_ALERT, AudibleAlert.warningImmediate, .2)},
  'angleEpsLawSuspectHeld': {STEERING_WARNING: Alert(*LAW_SUSPECT_ALERT, AudibleAlert.none, .2)},
  # the driver was already holding against it when it came: they need to know why, not a siren
  'angleEpsLawSuspectHolding': {
    STEERING_WARNING: Alert(
      "Keep Holding",
      "Steering stuck, press CANCEL or brake",
      AlertStatus.userPrompt, AlertSize.mid,
      Priority.HIGH, VisualAlert.steerRequired, AudibleAlert.prompt, .2),
  },
  # for the rest of the drive (REFUSE_EVENT refuses the entry)
  'angleEpsLawSuspectRestart': permanent("Steering Suspect", "Stop, then restart the car"),

  # The EPS ended steering itself, for the rest of the drive (V6, TRACK_FAULT; ANGLE_EPS_ENDED_FRAMES). Its check can also end
  # healthy steering in a hard S-bend, so no word of a fault. Permanent: shown in every state, and nothing in it ends cruise
  'angleEpsEnded': {
    ET.PERMANENT: Alert(
      "HOLD THE WHEEL",
      "Steering is off until you restart the car",
      AlertStatus.critical, AlertSize.full,
      Priority.HIGHEST, VisualAlert.steerRequired, AudibleAlert.warningImmediate, .2),
  },
  'angleEpsEndedRestart': permanent("Steering Is Off", "Stop, then restart the car"),

  # The EPS gives steering torque that nobody asked for. Openpilot can end nothing here, engaged or not: hold it, and stop
  'angleEpsUnaskedTorque': {
    ET.PERMANENT: Alert(
      "HOLD THE WHEEL",
      "Steering fault, stop the car",
      AlertStatus.critical, AlertSize.full,
      Priority.HIGHEST, VisualAlert.steerRequired, AudibleAlert.warningImmediate, .2),
  },
  'angleEpsUnaskedTorqueRestart': permanent("Steering Fault", "Stop, then restart the car"),
}
for _name, _types in ALERTS.items():
  for _type, _alert in _types.items():
    _alert.alert_type, _alert.event_type = f"{_name}/{_type}", _type

# the feedback's causes nothing on the car fixes: which side to update, or the calibration. An EPS build or calibration
# other than the listed pairs (opendbc angle.py FIRMWARES) says to update the EPS (eps_flash, Developer settings)
ANGLE_EPS_PERMANENT_EVENTS = {
  Cause.buildOld: 'angleEpsBuildOld',
  Cause.buildNew: 'angleEpsBuildNew',
  Cause.calUnknown: 'angleEpsCalUnknown',
  Cause.calInvalid: 'angleEpsCalInvalid',
  Cause.protocol: 'angleEpsProtocol',
  Cause.angleModeOff: 'angleEpsAngleModeOff',
}
LAW_WARNING_EVENTS = {
  LawWarning.takeControl: 'angleEpsLawSuspect',
  LawWarning.takeControlHeld: 'angleEpsLawSuspectHeld',
  LawWarning.holding: 'angleEpsLawSuspectHolding',
}


def angle_steering(CP) -> bool:
  return CP.brand == 'mazda' and CP.steerControlType == structs.CarParams.SteerControlType.angle


def silent_torque_fault(CP) -> bool:
  """A Mazda steer-to-zero EPS steering by torque: its steerFaultTemporary is the EPS refusing torque we asked for at road speed,
  and never needs more than the banner. The angle EPS's is another matter (AngleEpsEvents.sort_fault)."""
  return CP.brand == 'mazda' and bool(CP.flags & MazdaFlags.STEER_TO_ZERO_EPS) and not angle_steering(CP)


def event_rules(CP) -> dict:
  return {REFUSE_EVENT: {ET.NO_ENTRY: NoEntryAlert("Restart the Car")}} if angle_steering(CP) else {}


class AngleEpsEvents:
  def __init__(self, CP, params=None) -> None:
    self.mazda, self.angle = CP.brand == 'mazda', angle_steering(CP)
    self.names: list[str] = []
    # openpilot does not steer: read by selfdrived where it decides on lateral. Once set, for the rest of the drive
    self.lateral_off = False
    self.law_fault = False
    self.law_suspect_prev = False
    self.brake_prev = True                         # a press from before the first frame is no new press
    self.frame = 0
    self.cause_prev = Cause.none
    self.feedback_cause_prev = Cause.none
    self.drop_frames: list[int] = []               # the sender's drops within the window
    self.drop_pending: int | None = None           # last frame's drop edge, counted if lateral stayed on
    self.drop_alert = False
    self.ended_frames = 0                          # since the EPS ended steering itself for the drive (lawFault)
    self.fault_press = False                       # the driver is told of a fault that came while they were pressing on the wheel
    self.fault_press_age = ANGLE_FAULT_PRESS_GAP_FRAMES    # since they last were
    # an EPS flash or restore from the developer page that has not ended with the expected image
    # (starpilot/system/eps_flash): no Mazda steering until it is finished, read once per session
    self.flash_locked = self.mazda and (params or Params()).get_bool(EPS_FLASH_LOCK_KEY)

  def update(self, CS, angle_eps, events, *, steering: bool, samples=()) -> None:
    """Once per selfdrived step, after upstream's car events. steering: whether openpilot steered up to now.
    samples: every carState this step took in, CS last, so that a short press isn't missed."""
    self.names = []
    if not self.mazda:
      return
    if self.flash_locked:
      events.add(EventName.steerUnavailable)
      self.names.append('angleEpsFlashLocked')
    if not self.angle:
      return
    self.sort_fault(CS, angle_eps, events)
    self.update_angle_eps(angle_eps)
    refuse = angle_eps.lawSuspect or angle_eps.lawFault or angle_eps.unaskedTorqueSeen
    if refuse:
      events.add(REFUSE_EVENT)
      self.lateral_off |= not steering
    self.end_suspect_steering(samples or (CS,))

  def alerts(self, alert_types: list[str], steering: bool) -> list[Alert]:
    """This frame's alerts. alert_types: the state machine's. steering: openpilot engaged, or Always On Lateral steering."""
    shown = {ET.PERMANENT} & set(alert_types) | ({STEERING_WARNING} if steering else set())
    return [alert for name in self.names for kind, alert in ALERTS[name].items() if kind in shown]

  def sort_fault(self, CS, angle_eps, events) -> None:
    silent, loud = EventName.steerTempUnavailableSilent, EventName.steerTempUnavailable
    # Only while the car side says the fault rests on a cause the EPS clears by itself within 5 s may it go behind the silent
    # banner. Every other angle fault can last indefinitely (the reference check from a stop) and gets steerTempUnavailable,
    # even where upstream itself would have gone silent: at a standstill or near a press.
    present, wanted = (loud, silent) if angle_eps.faultSelfClearing else (silent, loud)
    if present in events.names:
      remove(events, present)
      events.add(wanted)
    elif self.fault_while_pressing(CS, events):
      events.add(silent)
    self.law_fault = bool(angle_eps.lawFault)
    if self.law_fault:
      # Over until the car is restarted, not "temporarily": angleEpsEnded says so, also with the driver's hand on the wheel,
      # where upstream says nothing. steerFaultTemporary itself still ends latActive
      remove(events, silent, loud)

  def fault_while_pressing(self, CS, events) -> bool:
    """Upstream adds no event at all for a steerFaultTemporary that rises while the driver presses on the wheel, for as long as they
    press: it takes the fault for their doing. The angle EPS's is not, and it has let go of the wheel. They get the silent banner with
    its chime, not the full alert: that one is a soft disable, which would end lateral for good while they are steering. Once they let go,
    upstream's event comes and the swap above makes the full alert of it."""
    unsaid = CS.steerFaultTemporary and EventName.steerTempUnavailable not in events.names and EventName.steerTempUnavailableSilent not in events.names
    self.fault_press_age = min(self.fault_press_age + 1, ANGLE_FAULT_PRESS_GAP_FRAMES)
    self.fault_press = unsaid and (self.fault_press or self.fault_press_age >= ANGLE_FAULT_PRESS_GAP_FRAMES)
    if self.fault_press:
      self.fault_press_age = 0
    return self.fault_press

  def update_angle_eps(self, angle_eps) -> None:
    """The Mazda angle EPS (opendbc car/mazda/angle.py). What its carstate turns into steer faults
    reaches the driver through upstream's events: steerFaultTemporary (steerTempUnavailable; the silent
    one only for a self-clearing cause, sort_fault), steerFaultPermanent (steerUnavailable).
    These say what those cannot:
    - an EPS build or calibration this side does not speak, a calibration the EPS refuses, or a
      feedback frame that breaks the protocol: steerUnavailable's "restart" will not help, the
      driver has to update or reflash one side;
    - DRIVE ending on the sender's side again and again with lateral still on (panda refused, EPS not
      steering, target clamp): each retries by itself and raises no fault either;
    - the EPS re-initialising its own state (stateFault): once per occurrence;
    - the EPS suspecting its own steering law while it goes on steering (V6): the driver has to take over. Nothing here ends
      steering; once steering is off, by whatever, openpilot does not engage again until the car is restarted.
    - the EPS ending steering itself for the rest of the drive (V6, TRACK_FAULT): one alert while its torque runs out, then the restart line.
    - the EPS giving steering torque that nobody asked for, openpilot engaged or not: the driver has to hold the wheel and stop, and
      openpilot does not engage again until the car is restarted.
    A call gap (callGap) is logged in StarPilotCarState only. All of them are keyed on causes that the
    stock LKAS gate (a stop, its 3 s re-arm, a driver override) does not produce."""
    cause, feedback_cause = angle_eps.cause.raw, angle_eps.feedbackCause.raw
    self.frame += 1

    if feedback_cause in ANGLE_EPS_PERMANENT_EVENTS:
      self.names.append(ANGLE_EPS_PERMANENT_EVENTS[feedback_cause])

    if angle_eps.lawWarning.raw in LAW_WARNING_EVENTS:
      self.names.append(LAW_WARNING_EVENTS[angle_eps.lawWarning.raw])
    if angle_eps.lawFault:
      self.ended_frames += 1
      self.names.append('angleEpsEnded' if self.ended_frames <= ANGLE_EPS_ENDED_FRAMES else 'angleEpsEndedRestart')
    elif angle_eps.lawSuspect:
      self.names.append('angleEpsLawSuspectRestart')

    if angle_eps.unaskedTorque:
      self.names.append('angleEpsUnaskedTorque')
    if angle_eps.unaskedTorqueSeen:
      self.names.append('angleEpsUnaskedTorqueRestart')

    # the sender's cause holds from a DRIVE ending until DRIVE resumes: a new one is an edge
    new_cause = cause != self.cause_prev

    # A drop cause is only set where a DRIVE ends, so the frame before every edge was DRIVE. The driver's own
    # disengage ends one too: the panda drops lateral on the press a frame or two before the host does (drive
    # 00000200, both lateral-off presses). The frame after tells them apart: lateral off clears the cause at
    # once, with lateral on the sender holds it STANDBY_HOLD_FRAMES or more until DRIVE resumes. A drop counts,
    # at its own frame, once the next frame still holds a cause.
    if self.drop_pending is not None and cause != Cause.none:
      self.drop_frames.append(self.drop_pending)
    self.drop_pending = self.frame if new_cause and cause in ANGLE_EPS_DROP_CAUSES else None
    self.drop_frames = [f for f in self.drop_frames if self.frame - f < ANGLE_EPS_DROP_WINDOW_FRAMES]
    if len(self.drop_frames) >= ANGLE_EPS_DROP_COUNT:
      self.drop_alert = True
    elif not self.drop_frames:
      self.drop_alert = False
    if self.drop_alert:
      self.names.append('angleEpsNotSteering')

    if feedback_cause == Cause.stateFault and self.feedback_cause_prev != Cause.stateFault:
      self.names.append('angleEpsStateFault')

    self.cause_prev = cause
    self.feedback_cause_prev = feedback_cause

  def end_suspect_steering(self, samples) -> None:
    """The angle EPS suspects its own steering law and goes on steering (angleEpsLawSuspectRestart: for the rest of the drive).
    One press of CANCEL or of the brake ends steering then, whatever cruise is doing and whatever the brake is set to do for
    steering: it is what a frightened driver presses. A new press of the brake: with the foot already on it when the warning
    comes, the warning would otherwise take the steering away at that moment. The panda has no part in it: it lets the angle
    EPS's STANDBY through while it still allows lateral, and the lateral request going away ends that."""
    suspect = 'angleEpsLawSuspectRestart' in self.names
    for CS in samples:
      cancel = any(be.type == ButtonType.cancel and be.pressed for be in CS.buttonEvents)
      brake = CS.brakePressed and not self.brake_prev and self.law_suspect_prev
      self.lateral_off |= suspect and (cancel or brake)
      self.brake_prev = CS.brakePressed
    self.law_suspect_prev = suspect
    # the EPS ended it itself and its torque has run out: openpilot must not look as if it steered
    self.lateral_off |= 'angleEpsEndedRestart' in self.names


def remove(events, *names) -> None:
  events.events = [event for event in events.events if event not in names]
