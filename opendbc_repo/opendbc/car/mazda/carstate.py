from typing import NamedTuple

from opendbc.can import CANDefine, CANParser
from opendbc.car import Bus, DT_CTRL, create_button_events, structs
from opendbc.car.carlog import carlog
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.interfaces import CarStateBase
from opendbc.car.mazda import lidar
from opendbc.car.mazda.angle import MARKER, MODE_DRIVE, SELF_CLEARING_CAUSES, V6_BUILD, AngleFeedback, Cause, HandsOn
from opendbc.car.mazda.angle_v6 import LawWarning, LawWatch, LimitWatch
from opendbc.car.mazda.unasked_torque import LKAS_EFFECTIVE_MAX, LKAS_EFFECTIVE_MAX_V6, UnaskedTorque
from opendbc.car.mazda.values import CAR, DBC, LKAS_LIMITS, CarControllerParams, MazdaFlags, base_flags
from opendbc.car.mazda.stock_aol import qualified

ButtonType = structs.CarState.ButtonEvent.Type
STEER_REFUSED_ALERT_FRAMES = round(CarControllerParams.STEER_REFUSED_ALERT_T / DT_CTRL)
# The angle EPS (angle.py, ZoomPilot by Zeph Leggett)
LKAS_REARM_FRAMES = round(CarControllerParams.LKAS_REARM_T / DT_CTRL)
LKAS_REARM_FAULT_FRAMES = round(CarControllerParams.LKAS_REARM_FAULT_T / DT_CTRL)
ANGLE_UNAVAILABLE_ALERT_FRAMES = round(CarControllerParams.ANGLE_UNAVAILABLE_ALERT_T / DT_CTRL)
ANGLE_FIRST_LATCH_ALERT_FRAMES = round(CarControllerParams.ANGLE_FIRST_LATCH_ALERT_T / DT_CTRL)
ANGLE_SELF_CLEARING_FRAMES = round(CarControllerParams.ANGLE_SELF_CLEARING_T / DT_CTRL)
ANGLE_STOCK_GATE_FRAMES = round(CarControllerParams.ANGLE_STOCK_GATE_T / DT_CTRL)
ANGLE_STOCK_OVERRIDE_FRAMES = round(CarControllerParams.ANGLE_STOCK_OVERRIDE_T / DT_CTRL)
ANGLE_OWN_FRAME_FRAMES = round(CarControllerParams.ANGLE_OWN_FRAME_T / DT_CTRL)

DASHBOARD_CARS = frozenset(CAR)


# The camera sends this at 2 Hz, and at 25 Hz while it sees lanes at highway speed. Left to learn the rate, a comma
# plugged in on the highway learns 25 Hz, and then every drop back to 2 Hz makes CAN invalid and ends steering.
CAMERA_MESSAGES = [("CAM_LANEINFO", 2)]


class DashboardCameraParser(CANParser):
  def __init__(self, dbc_name):
    super().__init__(dbc_name, CAMERA_MESSAGES, 2)
    signs = "CAM_TRAFFIC_SIGNS"
    self.dashboard_parser = CANParser(dbc_name, [(signs, float('nan'))], 2, signals={signs: ("STOP_SIGN",)})

  def update(self, strings, sendcan=False):
    packets = strings
    if packets and not isinstance(packets[0], list | tuple):
      packets = [packets]
    result = super().update(packets, sendcan)
    admitted = [(stamp, [(address, data, bus) for address, data, bus in frames
                         if address == 0x35F and bus == 2 and len(data) == 8]) for stamp, frames in packets]
    self.dashboard_parser.update(admitted, sendcan)
    return result


IELOOP_MESSAGES = {0x20A: "REGEN_CONTROL", 0x4DB: "IDM_DISP_DATA2"}


class IeloopReading(NamedTuple):
  charge_percent: int
  charge_level: int
  regen: bool
  regen_level: int
  stamp_ns: int  # boot-clock time of the older of the two source frames


class IeloopParser(CANParser):
  """Powertrain bus plus the i-ELOOP display data and the SCBS lidar in unmonitored parsers, so a car without the
  capacitor or the lidar, or a dropped frame, can never make CAN invalid."""
  def __init__(self, dbc_name):
    super().__init__(dbc_name, [], 0)
    self.ieloop_parser = CANParser(dbc_name, [(name, float('nan')) for name in IELOOP_MESSAGES.values()], 0)
    self.lidar_parser = CANParser(dbc_name, [(name, float('nan')) for name in lidar.MESSAGES.values()], 0)

  def update(self, strings, sendcan=False):
    packets = strings
    if packets and not isinstance(packets[0], list | tuple):
      packets = [packets]
    result = super().update(packets, sendcan)
    admitted = [(stamp, [(address, data, bus) for address, data, bus in frames
                         if address in IELOOP_MESSAGES and bus == 0 and len(data) == 8]) for stamp, frames in packets]
    self.ieloop_parser.update(admitted, sendcan)
    admitted = [(stamp, [(address, data, bus) for address, data, bus in frames
                         if address in lidar.MESSAGES and bus == 0 and len(data) == 8]) for stamp, frames in packets]
    self.lidar_parser.update(admitted, sendcan)
    return result

  def lidar_reading(self) -> lidar.LidarReading | None:
    stamp = self.lidar_parser.ts_nanos["CITY_SAFETY"]["RANGE_CENTER"]
    if stamp <= 0:
      return None
    scbs = self.lidar_parser.vl["SCBS_CONTROL"] if self.lidar_parser.ts_nanos["SCBS_CONTROL"]["SENSOR_BLOCKED"] > 0 else None
    return lidar.reading(self.lidar_parser.vl["CITY_SAFETY"], scbs, stamp)

  def reading(self) -> IeloopReading | None:
    control, display = (self.ieloop_parser.vl[name] for name in IELOOP_MESSAGES.values())
    stamps = (self.ieloop_parser.ts_nanos["REGEN_CONTROL"]["CAP_SOC"], self.ieloop_parser.ts_nanos["IDM_DISP_DATA2"]["CAP_CHARGE_LEVEL"])
    if min(stamps) <= 0:
      return None
    return IeloopReading(int(control["CAP_SOC"]), int(display["CAP_CHARGE_LEVEL"]), control["REGEN_CTRL_STATUS"] == 2,
                         int(display["REGEN_POWER_LEVEL"]), min(stamps))


class CarState(CarStateBase):
  def __init__(self, CP):
    super().__init__(CP)

    can_define = CANDefine(DBC[CP.carFingerprint][Bus.pt])
    self.shifter_values = can_define.dv["GEAR"]["GEAR"]
    # mazda_2014 uses the KCD name for the gear field, mazda_2017 calls the same bits MORE_GEAR.
    # I've only confirmed manual mode (bit 15) on my 2014 Mazda3, so only mazda_2014 has it.
    self.dbc_2014 = DBC[CP.carFingerprint][Bus.pt] == "mazda_2014"
    self.gear_signal = "GEAR_CURRENT" if self.dbc_2014 else "MORE_GEAR"

    self.crz_btns_counter = 0
    self.acc_active_last = False
    self.lkas_allowed_speed = False

    # Our 0x243 frames the panda refused this update (returned with src 192). Refused zeros while
    # disengaged carry nothing and are not counted.
    self.lkas_rejected = 0
    self.lkas_blocked = False
    self.lkas_effective = 0
    self.lkas_track_state = False
    # The speed the EPS indexes its torque map and limit by
    self.eps_speed = 0.
    self.eps_envelope = CarControllerParams(CP).eps_envelope
    # The EPS's LKAS state machine, read from its firmware (ZoomPilot by Zeph Leggett, docs/zoompilot/mazda-lateral.md, "LKAS_BLOCK
    # and the EPS state machine"). Until it first applies torque in this session its start-up check may still be
    # watching for exactly zero requests, and a nonzero one there is a latched LKAS_FAULT.
    self.steer_startup_hold = self.eps_envelope
    # LKAS_BLOCK with LKAS_TRACK_STATE clear is the EPS engaged but refusing torque (or faulted), not its standby:
    # frames since it began, and whether we have tried to steer since it began.
    self.lkas_refused_frames = 0
    self.lkas_refused_ours = False
    self.steer_refused_alert = False
    # Last frame's invalidLkasSetting: with the car's lane keep off the EPS applies nothing by design and its
    # block is no fault
    self.lkas_setting_invalid = False

    self.distance_button = 0
    self.accel_button = 0
    self.decel_button = 0
    self.cancel_button = 0
    self.dashboard_stop_sign = None
    self.gear_number = 0
    self.manual_mode = False
    self.ieloop: IeloopReading | None = None
    self.lidar: lidar.LidarReading | None = None

    # The angle EPS (angle.py, ZoomPilot by Zeph Leggett): its 0x219 / 0x6B2 and 0x6B3 telemetry, fed raw by the interface and
    # decoded there, the DRIVE frames the panda refused, and how long the EPS has not been ready to steer.
    self.angle_eps = bool(CP.flags & MazdaFlags.ANGLE_EPS)
    self.angle_fb = AngleFeedback()
    if self.angle_eps:
      self.angle_fb.v6_part = bool(CP.flags & MazdaFlags.ANGLE_EPS_V6)
      self.angle_fb.angle_mode_off = bool(CP.flags & MazdaFlags.V6_ANGLE_MODE_OFF)
    self.angle_watch = LimitWatch()   # V6's log-only checks (angle_v6.py): nothing here reads it
    self.angle_law = LawWatch()       # V6: how the driver is told of a suspect steering law
    self.angle_law_warning = LawWarning.OFF
    self.unasked_torque = UnaskedTorque()   # the EPS steering on its own, openpilot engaged or not
    self.angle_asked = False                # a 0x243 that asks for torque reached the EPS in the latest CAN batch (interface)
    self.angle_hands_on = HandsOn()
    self.angle_drive_rejected = 0
    self.angle_unavailable_frames = 0
    self.angle_own_frames = 0        # openpilot's own 0x243 the panda returned (src 128) in the latest CAN batch (interface)
    self.angle_own_age = ANGLE_OWN_FRAME_FRAMES   # frames since the last of them
    self.angle_unpressed_frames = ANGLE_STOCK_OVERRIDE_FRAMES  # frames since a hand was on the wheel (none yet)
    self.angle_inhibit_origin_speed: float | None = None  # vEgoRaw where the stock inhibit began
    self.angle_inhibit_frames = 0    # frames since it began, or since the last hand on the wheel in it
    self.angle_inhibit_road_frames = 0  # frames in a row of it at the alert speed or above, no hand on the wheel
    self.angle_at_limit = False   # the EPS has been at its torque limit for about 0.3 s
    # The angle path's steerFaultTemporary and its class, for openpilot's alert choice: the feedback's cause while the angle
    # path raises the fault, and whether that fault may be shown silently (angle.SELF_CLEARING_CAUSES only).
    self.angle_fault_cause = Cause.NONE
    self.angle_fault_self_clearing = False
    self.lkas_arming = False         # the car's lane keep came back on and the EPS is still re-arming
    self.lkas_arming_frames = 0
    self.cam_laneinfo_seen = False
    self.sas_deg = 0.                # 0x082 STEER_ANGLE, as the panda measures it

  def update_lkas_state(self, v_ego_raw: float, lkas_request: float, steer_rate_received: bool) -> None:
    """The steer-to-zero EPS's LKAS state, from its own STEER_RATE report."""
    # The start-up check passes before the EPS can first leave standby, so a zero request until then costs nothing
    # it would have applied. Only a received frame counts: the parser reads LKAS_BLOCK 0 before the first one.
    if steer_rate_received and not self.lkas_blocked:
      self.steer_startup_hold = False

    refused = self.lkas_blocked and not self.lkas_track_state and not self.lkas_setting_invalid
    self.lkas_refused_frames = self.lkas_refused_frames + 1 if refused else 0
    # Ours only if torque was asked for during the refusal: the EPS echoing a nonzero request, or the panda refusing
    # one. Lateral turned off leaves the same block with nothing but zeros behind it.
    self.lkas_refused_ours = refused and (self.lkas_refused_ours or lkas_request != 0 or self.lkas_rejected > 0)
    # Armed at road speed, then held while the refusal lasts
    self.steer_refused_alert = refused and (self.steer_refused_alert or (
      self.lkas_refused_frames >= STEER_REFUSED_ALERT_FRAMES and self.lkas_refused_ours and
      v_ego_raw >= CarControllerParams.STEER_REFUSED_ALERT_MIN_SPEED))

  def update_lkas_arming(self, lkas_setting_invalid: bool) -> None:
    # Armed on the setting's return (self.lkas_setting_invalid is still last frame's) until the EPS lifts its re-arm block
    # LKAS_REARM_T or more from the edge, or delivers torque first
    if lkas_setting_invalid:
      self.lkas_arming = False
    elif self.lkas_setting_invalid:
      self.lkas_arming = True
      self.lkas_arming_frames = 0
    elif self.lkas_arming:
      self.lkas_arming_frames += 1
      rearmed = self.lkas_arming_frames >= LKAS_REARM_FRAMES and not self.lkas_blocked
      if rearmed or self.lkas_effective != 0:
        self.lkas_arming = False

  def update_angle_feedback(self, ret, cp, loopback, hands_on: bool) -> None:
    """The angle EPS's own state this frame (ZoomPilot by Zeph Leggett, opendbc car/mazda/carstate.py)."""
    # Angle frames carry zero torque, so lkas_rejected never counts them: count the refused DRIVE frames
    lkas = loopback.vl_all["CAM_LKAS"]
    self.angle_drive_rejected = sum(1 for marker, mode in zip(lkas["ANG_MARKER"], lkas["ANG_MODE"], strict=True)
                                    if marker == MARKER and mode == MODE_DRIVE)
    self.sas_deg = ret.steeringAngleDeg
    self.angle_fb.update(speed_kph=self.eps_speed * CV.MS_TO_KPH)
    self.angle_at_limit = self.angle_fb.at_limit
    self.unasked_torque.most = LKAS_EFFECTIVE_MAX_V6 if (self.angle_fb.build or 0) >= V6_BUILD else LKAS_EFFECTIVE_MAX
    self.unasked_torque.update(self.angle_fb.now_ns, self.angle_asked, cp.vl_all["STEER_RATE"]["LKAS_EFFECTIVE"])
    if self.unasked_torque.seen and not self.angle_fb.unasked_torque:
      carlog.error({"event": "mazdaAngleEpsUnaskedTorque", "counts": self.lkas_effective, "v_ego": ret.vEgoRaw})
    self.angle_fb.unasked_torque = self.unasked_torque.seen
    # Not once the EPS has ended steering itself (law_fault): there is nothing left to press CANCEL for
    suspect = self.angle_fb.law_suspect and not self.angle_fb.law_fault
    self.angle_law_warning = self.angle_law.update(suspect, ret.steeringTorque, ret.steeringAngleDeg)
    self.angle_fb.offset_check(self.sas_deg)
    self.angle_watch.update(self.angle_fb, ret.vEgoRaw, ret.steeringAngleDeg, ret.steeringPressed or hands_on, self.lkas_effective)

  def update_angle_fault(self, ret, hands_on: bool) -> None:
    """steerFaultTemporary from the angle EPS (ZoomPilot by Zeph Leggett): it isn't ready while openpilot's frames reach it. No or
    stale telemetry, not armed, no angle reference yet, an EPS fault, or its speed or angle not trusted. Judged on the bus
    alone, never on latActive: controlsd clears latActive on this very fault, so counting on that would switch it off.
    A STANDBY openpilot sends by choice finds the EPS ready and never counts.

    ZoomPilot hands 0x243 back to the camera while disengaged; SoulPilot sends it the whole time (mazda_angle.h), so the
    fault can also be up before openpilot engages. It is a no-entry then, and nothing is shown."""
    self.angle_own_age = 0 if self.angle_own_frames else min(self.angle_own_age + 1, ANGLE_OWN_FRAME_FRAMES)
    self.angle_unpressed_frames = 0 if hands_on else min(self.angle_unpressed_frames + 1, ANGLE_STOCK_OVERRIDE_FRAMES)
    # The stock gate as the bus shows it (LKAS_BLOCK with TRACK_STATE, and the telemetry's STOCK_INHIBIT), never a model of
    # its timing: after a stop only the EPS knows how long it waits. A block with TRACK_STATE clear is the EPS engaged but
    # refusing, not its standby.
    standby = self.lkas_blocked and (self.lkas_track_state or self.lkas_setting_invalid)
    inhibit = standby or self.angle_fb.stock_inhibit
    if not inhibit:
      self.angle_inhibit_origin_speed, self.angle_inhibit_frames = None, 0
    elif self.angle_inhibit_origin_speed is None:
      self.angle_inhibit_origin_speed, self.angle_inhibit_frames = ret.vEgoRaw, 0
    else:
      self.angle_inhibit_frames = 0 if hands_on else min(self.angle_inhibit_frames + 1, ANGLE_STOCK_GATE_FRAMES)
    # The upper bound on one from a stop: ANGLE_STOCK_GATE_T in a row at the alert speed or above without a hand on the wheel
    road = inhibit and ret.vEgoRaw >= CarControllerParams.ANGLE_UNAVAILABLE_ALERT_MIN_SPEED and not hands_on
    self.angle_inhibit_road_frames = min(self.angle_inhibit_road_frames + 1, ANGLE_STOCK_GATE_FRAMES) if road else 0
    from_stop = inhibit and self.angle_inhibit_origin_speed < CarControllerParams.ANGLE_INHIBIT_ORIGIN_SPEED
    stock_inhibit = inhibit and (self.angle_inhibit_road_frames < ANGLE_STOCK_GATE_FRAMES if from_stop else
                                 self.angle_inhibit_frames < ANGLE_STOCK_GATE_FRAMES)
    owned = self.angle_own_age < ANGLE_OWN_FRAME_FRAMES
    stock_gate_open = not stock_inhibit and self.angle_unpressed_frames >= ANGLE_STOCK_OVERRIDE_FRAMES
    # The car's own lane keep switched off, or re-arming after it came back, is the driver's setting, not a fault
    lkas_setting_off = ret.invalidLkasSetting or (self.lkas_arming and self.lkas_arming_frames < LKAS_REARM_FAULT_FRAMES)
    counting = owned and stock_gate_open and not self.angle_fb.ready and not lkas_setting_off
    self.angle_unavailable_frames = min(self.angle_unavailable_frames + 1, 10000) if counting else 0
    other_fault = ret.steerFaultTemporary
    # The EPS should be talking now (its telemetry timeout counts only then: a closing frame lost at a stop is no fault), and
    # the driver's sustained hand, which lets a run-start refusal wait
    self.angle_fb.hands_on = hands_on
    self.angle_fb.set_stream_expected(owned and stock_gate_open)
    self.angle_fb.auth_tick(owned and stock_gate_open)
    # A latched EPS fault, a refused run start or a telemetry timeout: at once and at any speed; it clears when the check does
    monitor = self.angle_fb.monitor_blocked
    # The first reference of the drive gets ANGLE_FIRST_LATCH_ALERT_T, once
    first_latch = self.angle_fb.first_latch_wait
    alert = ANGLE_FIRST_LATCH_ALERT_FRAMES if first_latch else ANGLE_UNAVAILABLE_ALERT_FRAMES
    unavailable = (self.angle_unavailable_frames >= alert and
                   ret.vEgoRaw >= CarControllerParams.ANGLE_UNAVAILABLE_ALERT_MIN_SPEED)
    if unavailable and first_latch:
      self.angle_fb.first_latch_spent = True
    angle_fault = unavailable or monitor
    ret.steerFaultTemporary |= angle_fault
    self.angle_fault_cause = self.angle_fb.cause if angle_fault else Cause.NONE
    self.angle_fault_self_clearing = (angle_fault and not other_fault and not monitor and
                                      self.angle_fault_cause in SELF_CLEARING_CAUSES and
                                      self.angle_unavailable_frames < ANGLE_SELF_CLEARING_FRAMES)

  def update(self, can_parsers) -> structs.CarState:
    cp = can_parsers[Bus.pt]
    cp_cam = can_parsers[Bus.cam]

    ret = structs.CarState()

    self.parse_wheel_speeds(ret,
      cp.vl["WHEEL_SPEEDS"]["FL"],
      cp.vl["WHEEL_SPEEDS"]["FR"],
      cp.vl["WHEEL_SPEEDS"]["RL"],
      cp.vl["WHEEL_SPEEDS"]["RR"],
    )

    # Match panda speed reading
    speed_kph = cp.vl["ENGINE_DATA"]["SPEED"]
    # The speed the EPS indexes its torque map and limit by
    self.eps_speed = speed_kph * CV.KPH_TO_MS
    ret.standstill = speed_kph <= .1

    can_gear = int(cp.vl["GEAR"]["GEAR"])
    ret.gearShifter = self.parse_gear_shifter(self.shifter_values.get(can_gear, None))
    # Just for the display: the gear you're in (0 in P/N, 1 in R) and manual mode, where GEAR still reads D
    self.gear_number = int(cp.vl["GEAR"][self.gear_signal])
    self.manual_mode = self.dbc_2014 and cp.vl["GEAR"]["MANUAL_MODE"] == 1

    ret.genericToggle = bool(cp.vl["BLINK_INFO"]["HIGH_BEAMS"])
    ret.leftBlindspot = cp.vl["BSM"]["LEFT_BS_STATUS"] != 0
    ret.rightBlindspot = cp.vl["BSM"]["RIGHT_BS_STATUS"] != 0
    ret.leftBlinker, ret.rightBlinker = self.update_blinker_from_lamp(40, cp.vl["BLINK_INFO"]["LEFT_BLINK"] == 1,
                                                                      cp.vl["BLINK_INFO"]["RIGHT_BLINK"] == 1)

    ret.steeringAngleDeg = cp.vl["STEER"]["STEER_ANGLE"]
    ret.steeringTorque = cp.vl["STEER_TORQUE"]["STEER_TORQUE_SENSOR"]
    ret.steeringPressed = abs(ret.steeringTorque) > LKAS_LIMITS.STEER_THRESHOLD
    hands_on = False
    if self.angle_eps:
      # The angle EPS: 5 frames over the threshold, as ZoomPilot has it. The sustained hand on the wheel (HandsOn) is what the
      # stock gate's timers read, never the fast steeringPressed.
      ret.steeringPressed = self.update_steering_pressed(ret.steeringPressed, 5)
      hands_on = self.angle_hands_on.update(ret.steeringTorque)

    ret.steeringTorqueEps = cp.vl["STEER_TORQUE"]["STEER_TORQUE_MOTOR"]
    ret.steeringRateDeg = cp.vl["STEER_RATE"]["STEER_ANGLE_RATE"]

    ret.brakePressed = cp.vl["PEDALS"]["BRAKE_ON"] == 1

    ret.seatbeltUnlatched = cp.vl["SEATBELT"]["DRIVER_SEATBELT"] == 0
    ret.doorOpen = any([cp.vl["DOORS"]["FL"], cp.vl["DOORS"]["FR"],
                        cp.vl["DOORS"]["BL"], cp.vl["DOORS"]["BR"]])

    # TODO: this should be from 0 - 1.
    ret.gasPressed = cp.vl["ENGINE_DATA"]["PEDAL_GAS"] > 0

    # Either due to low speed or hands off
    lkas_blocked = cp.vl["STEER_RATE"]["LKAS_BLOCK"] == 1
    self.lkas_blocked = lkas_blocked
    # LKAS_EFFECTIVE tells partial delivery from a complete block
    self.lkas_effective = cp.vl["STEER_RATE"]["LKAS_EFFECTIVE"]
    self.lkas_track_state = cp.vl["STEER_RATE"]["LKAS_TRACK_STATE"] == 1
    self.lkas_rejected = sum(1 for v in can_parsers[Bus.loopback].vl_all["CAM_LKAS"]["LKAS_REQUEST"] if v != 0)
    if self.angle_eps:
      self.update_angle_feedback(ret, cp, can_parsers[Bus.loopback], hands_on)
    if self.eps_envelope:
      self.update_lkas_state(ret.vEgoRaw, cp.vl["STEER_RATE"]["LKAS_REQUEST"], len(cp.vl_all["STEER_RATE"]["LKAS_BLOCK"]) > 0)

    if self.CP.minSteerSpeed > 0:
      # LKAS is enabled at 52kph going up and disabled at 45kph going down
      # wait for LKAS_BLOCK signal to clear when going up since it lags behind the speed sometimes
      if speed_kph > LKAS_LIMITS.ENABLE_SPEED and not lkas_blocked:
        self.lkas_allowed_speed = True
      elif speed_kph < LKAS_LIMITS.DISABLE_SPEED:
        self.lkas_allowed_speed = False
    else:
      self.lkas_allowed_speed = True

    # TODO: the signal used for available seems to be the adaptive cruise signal, instead of the main on
    #       it should be used for carState.cruiseState.nonAdaptive instead
    ret.cruiseState.available = cp.vl["CRZ_CTRL"]["CRZ_AVAILABLE"] == 1
    ret.cruiseState.enabled = cp.vl["CRZ_CTRL"]["CRZ_ACTIVE"] == 1
    ret.cruiseState.standstill = cp.vl["PEDALS"]["STANDSTILL"] == 1
    ret.cruiseState.speed = cp.vl["CRZ_EVENTS"]["CRZ_SPEED"] * CV.KPH_TO_MS

    # Stock LKAS must be on: the EPS applies no LKAS torque otherwise. A faulted camera also sends LANE_LINES 0,
    # which is a fault, not the driver switching LKAS off.
    camera_faulted = cp_cam.vl["CAM_LANEINFO"]["ERR_BIT"] == 1 or cp_cam.vl["CAM_LKAS"]["ERR_BIT_1"] == 1
    ret.invalidLkasSetting = cp_cam.vl["CAM_LANEINFO"]["LANE_LINES"] == 0 and not camera_faulted
    if self.angle_eps:
      # Before the camera's first frame LANE_LINES reads 0, which says nothing about the setting
      self.cam_laneinfo_seen |= len(cp_cam.vl_all["CAM_LANEINFO"]["LANE_LINES"]) > 0
      ret.invalidLkasSetting &= self.cam_laneinfo_seen
      self.update_lkas_arming(ret.invalidLkasSetting)
    self.lkas_setting_invalid = ret.invalidLkasSetting

    if ret.cruiseState.enabled:
      if not self.lkas_allowed_speed and self.acc_active_last:
        self.low_speed_alert = True
      else:
        self.low_speed_alert = False
    ret.lowSpeedAlert = self.low_speed_alert

    # Check if LKAS is disabled due to lack of driver torque when all other states indicate
    # it should be enabled (steer lockout). Don't warn until we actually get lkas active
    # and lose it again, i.e, after initial lkas activation
    if self.eps_envelope:
      # The EPS's standby (TRACK_STATE) is never a fault: a stop, a driver override or the 3 s re-arm
      ret.steerFaultTemporary = self.steer_refused_alert
    else:
      ret.steerFaultTemporary = self.lkas_allowed_speed and lkas_blocked
    if self.angle_eps:
      if self.lkas_arming and self.lkas_arming_frames < LKAS_REARM_FAULT_FRAMES:
        ret.steerFaultTemporary = False
      self.update_angle_fault(ret, hands_on)

    self.acc_active_last = ret.cruiseState.enabled

    self.crz_btns_counter = cp.vl["CRZ_BTNS"]["CTR"]

    # camera signals
    self.cam_lkas = cp_cam.vl["CAM_LKAS"]
    self.cam_laneinfo = cp_cam.vl["CAM_LANEINFO"]
    # The EPS's own fault. The camera latches ERR_BIT_1 about 5 s after it; its error bits are no longer
    # copied into our 0x243 (mazdacan.create_steering_control).
    ret.steerFaultPermanent = cp.vl["STEER_RATE"]["LKAS_FAULT"] == 1
    if self.angle_eps:
      # A build or layout this code does not speak, or a calibration the EPS refuses: never DRIVE
      ret.steerFaultPermanent |= self.angle_fb.permanent_fault

    # cruise control button events: distance, inc, and dec
    prev_cancel_button = self.cancel_button
    self.cancel_button = cp.vl["CRZ_BTNS"]["CAN_OFF"]
    prev_distance_button = self.distance_button
    prev_accel_button = self.accel_button
    prev_decel_button = self.decel_button
    self.distance_button = cp.vl["CRZ_BTNS"]["DISTANCE_LESS"]
    self.accel_button = cp.vl["CRZ_BTNS"]["RES"]
    self.decel_button = cp.vl["CRZ_BTNS"]["SET_M"]

    ret.buttonEvents = [
      *(create_button_events(self.cancel_button, prev_cancel_button, {1: ButtonType.cancel}) if qualified(self.CP, marked_only=True) else []),
      *create_button_events(self.distance_button, prev_distance_button, {1: ButtonType.gapAdjustCruise}),
      *create_button_events(self.accel_button, prev_accel_button, {1: ButtonType.accelCruise}),
      *create_button_events(self.decel_button, prev_decel_button, {1: ButtonType.decelCruise}),
    ]

    self.dashboard_stop_sign = None
    if isinstance(cp_cam, DashboardCameraParser):
      dashboard = cp_cam.dashboard_parser
      stamp = dashboard.ts_nanos["CAM_TRAFFIC_SIGNS"]["STOP_SIGN"]
      if stamp > 0:
        self.dashboard_stop_sign = (dashboard.vl["CAM_TRAFFIC_SIGNS"]["STOP_SIGN"] == 9, stamp)

    self.ieloop = cp.reading() if isinstance(cp, IeloopParser) else None
    self.lidar = cp.lidar_reading() if isinstance(cp, IeloopParser) else None

    return ret

  @staticmethod
  def get_can_parsers(CP):
    dbc = DBC[CP.carFingerprint][Bus.pt]
    return {
      # Only mazda_2014 describes the i-ELOOP messages
      Bus.pt: IeloopParser(dbc) if dbc == "mazda_2014" else CANParser(dbc, [], 0),
      Bus.cam: (DashboardCameraParser(DBC[CP.carFingerprint][Bus.pt])
                if CP.brand == 'mazda' and CP.carFingerprint in DASHBOARD_CARS and
                base_flags(CP.flags) == int(MazdaFlags.GEN1) and not CP.notCar
                else CANParser(DBC[CP.carFingerprint][Bus.pt], CAMERA_MESSAGES, 2)),
      # Our own 0x243 frames the panda refused, returned with src = bus + 0xC0. Sporadic by nature, so never
      # part of canValid or canTimeout.
      Bus.loopback: CANParser(dbc, [("CAM_LKAS", float("nan"))], 192),
    }
