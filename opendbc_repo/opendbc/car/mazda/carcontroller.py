from collections import deque
from types import SimpleNamespace

import numpy as np

from opendbc.can import CANPacker
from opendbc.car import Bus, DT_CTRL, rate_limit, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.lateral import apply_driver_steer_torque_limits
from opendbc.car.interfaces import CarControllerBase
from opendbc.car.mazda import eps_model, mazdacan
from opendbc.car.mazda.angle import AngleSender
from opendbc.car.mazda.values import CAR, CarControllerParams, Buttons, MazdaFlags

VisualAlert = structs.CarControl.HUDControl.VisualAlert

# My 2014 Mazda3 never gets injected cruise button presses. With openpilot disengaged and stock cruise on, it sent
# CANCEL at 10 Hz, and after about 2 minutes of that the VCM latched a cruise fault for the rest of the drive. RES does
# nothing on a car without stop and go, and every injected frame also takes the counter of the wheel's next real press.
# Those CANCELs used the mazda_2017 bit, which isn't my car's cancel button. mazda_2014 has the right one now, but the
# panda only allows the old one while disengaged, so this stays off until that's changed and tested in the car.
NO_BUTTON_INJECTION = frozenset({CAR.MAZDA_3_2014})

# On my 2014 Mazda3 the cluster lane lines show whether openpilot can steer, using the EPS's LKAS block, so you can
# tell at a glance when steering is available.
CLUSTER_LKAS_LINES = frozenset({CAR.MAZDA_3_2014})

# My 2014 Mazda3's cluster has no hands-on-wheel alert, it shows a dashboard warning instead. Never send it there.
NO_HANDS_ON_ALERT = frozenset({CAR.MAZDA_3_2014})

class CarController(CarControllerBase):
  def __init__(self, dbc_names, CP):
    super().__init__(dbc_names, CP)
    self.apply_torque_last = 0
    self.packer = CANPacker(dbc_names[Bus.pt])
    self.brake_counter = 0
    self.button_injection = CP.carFingerprint not in NO_BUTTON_INJECTION
    self.cluster_lkas_lines = CP.carFingerprint in CLUSTER_LKAS_LINES
    self.hands_on_alert = CP.carFingerprint not in NO_HANDS_ON_ALERT
    self.params = CarControllerParams(CP)
    # The angle EPS (angle.py): 0x243 carries angle frames only, never a torque request
    self.angle_sender = AngleSender() if CP.flags & MazdaFlags.ANGLE_EPS else None
    if self.params.eps_envelope:
      self.driver_torque_samples: deque[float] = deque(maxlen=self.params.STEER_DRIVER_SAMPLES)
      # apply_driver_steer_torque_limits' view of the params, with this frame's request steps
      self.request_limits = SimpleNamespace(STEER_DELTA_UP=self.params.STEER_DELTA_UP, STEER_DELTA_DOWN=self.params.STEER_DELTA_DOWN,
                                            STEER_DRIVER_ALLOWANCE=self.params.STEER_DRIVER_ALLOWANCE,
                                            STEER_DRIVER_FACTOR=self.params.STEER_DRIVER_FACTOR,
                                            STEER_DRIVER_MULTIPLIER=self.params.STEER_DRIVER_MULTIPLIER,
                                            STEER_MAX=self.params.EPS_STEER_MAX)
      # The torque the last request commands, settled: the slew's reference. Faded only while the request is making
      # up the fade-in, so a block's fade-out never shrinks the command itself.
      self.command_last = 0.
      self.fade = eps_model.FadeEstimate(DT_CTRL)

  def _eps_model_torque(self, CC, CS, boosting: bool, fade: float, speed_kph: float) -> int:
    """The steer-to-zero EPS (ZoomPilot by Zeph Leggett, 2026-12-06): the delivered torque wanted, inside the EPS's ceiling and at its
    slew, inverted through the EPS's map into the 0x243 request, then the panda's request-space limits."""
    P = self.params
    ceiling = eps_model.ceiling(speed_kph)
    delivered = float(np.clip(CC.actuators.torque * P.STEER_MAX, -ceiling, ceiling))

    # Give up a share of the command to a driver pushing against it
    driver_opposing = -np.sign(delivered) * CS.out.steeringTorque
    delivered *= float(np.interp(driver_opposing, P.STEER_OVERRIDE_BP, P.STEER_OVERRIDE_V))
    delivered = rate_limit(delivered, self.command_last, -P.EPS_SLEW, P.EPS_SLEW)

    # Through the fade-in after each re-arm the EPS scales its output down; the request makes that up, but never past
    # the map's knee: above it the request moves 3.6 counts per delivered count and 10 a frame could not come back
    # down as the fade rises, overshooting.
    if boosting:
      top = max(eps_model.linear_limit(speed_kph), abs(delivered))
      delivered = float(np.clip(delivered / fade, -top, top))
    new_torque = int(round(eps_model.request_for(delivered, speed_kph)))

    # The worst recent driver-torque sample plus a margin keeps inside the panda's fresher driver-torque envelope
    if new_torque >= 0:
      driver_torque = min(self.driver_torque_samples) - P.STEER_DRIVER_MARGIN
    else:
      driver_torque = max(self.driver_torque_samples) + P.STEER_DRIVER_MARGIN

    # The request's step: wider where it crosses the map's flat zone, as the panda allows
    self.request_limits.STEER_DELTA_UP, self.request_limits.STEER_DELTA_DOWN = P.request_deltas(self.apply_torque_last)
    return apply_driver_steer_torque_limits(new_torque, self.apply_torque_last, driver_torque, self.request_limits)

  def update(self, CC, CS, now_nanos):
    _projection = self.learning_projection_observer
    if _projection is not None:
      _projection.begin(CC.actuators.torque, self.frame)
    can_sends = []

    if self.params.eps_envelope:
      self.driver_torque_samples.append(CS.out.steeringTorque)

    if CS.lkas_rejected:
      # The panda returns every 0x243 it refused (src 192) and zeroes its rate-limit reference, so a ramp that
      # carries on is refused frame after frame until the EPS faults. Only a command within one step of zero
      # is accepted next, so restart the ramp there.
      self.apply_torque_last = 0

    apply_torque = 0

    if self.angle_sender is not None:
      pass  # zero torque from this side, whatever is asked: the angle frame is built below
    elif self.params.eps_envelope:
      speed_kph = CS.eps_speed * CV.MS_TO_KPH
      fade = self.fade.update(not CS.lkas_blocked)
      boosting = CC.latActive and not CS.lkas_blocked and 0. < fade < 1.
      if CC.latActive:
        # No torque projection here: the request is a nonlinear function of the EPS map, slew and fade, which the
        # projection's linear encoder cannot replay, so the observation is withheld rather than wrong.
        apply_torque = self._eps_model_torque(CC, CS, boosting, fade, speed_kph)
      # Exactly zero until the EPS first applies torque: its start-up check faults on anything else
      if CS.steer_startup_hold:
        apply_torque = 0
    elif CC.latActive:
      # calculate steer and also set limits due to driver torque
      new_torque = int(round(CC.actuators.torque * self.params.STEER_MAX))
      if _projection is not None:
        _projection.input(new_torque, self.params.STEER_MAX, self.apply_torque_last, CS.out.steeringTorque, self.params, limiter='driver')
      apply_torque = apply_driver_steer_torque_limits(new_torque, self.apply_torque_last,
                                                      CS.out.steeringTorque, self.params)

    if not self.button_injection:
      pass
    elif CC.cruiseControl.cancel:
      # If brake is pressed, let us wait >70ms before trying to disable crz to avoid
      # a race condition with the stock system, where the second cancel from openpilot
      # will disable the crz 'main on'. crz ctrl msg runs at 50hz. 70ms allows us to
      # read 3 messages and most likely sync state before we attempt cancel.
      self.brake_counter = self.brake_counter + 1
      if self.frame % 10 == 0 and not (CS.out.brakePressed and self.brake_counter < 7):
        # Cancel Stock ACC if it's enabled while OP is disengaged
        # Send at a rate of 10hz until we sync with stock ACC state
        can_sends.append(mazdacan.create_button_cmd(self.packer, self.CP, CS.crz_btns_counter, Buttons.CANCEL))
    else:
      self.brake_counter = 0
      if CC.cruiseControl.resume and self.frame % 5 == 0:
        # Mazda Stop and Go requires a RES button (or gas) press if the car stops more than 3 seconds
        # Send Resume button when planner wants car to move
        can_sends.append(mazdacan.create_button_cmd(self.packer, self.CP, CS.crz_btns_counter, Buttons.RESUME))

    self.apply_torque_last = apply_torque

    # send HUD alerts
    if self.frame % 50 == 0:
      ldw = CC.hudControl.visualAlert == VisualAlert.ldw
      steer_required = CC.hudControl.visualAlert == VisualAlert.steerRequired
      # TODO: find a way to silence audible warnings so we can add more hud alerts
      steer_required = steer_required and CS.lkas_allowed_speed and self.hands_on_alert
      lkas_blocked = CS.lkas_blocked if self.cluster_lkas_lines else None
      can_sends.append(mazdacan.create_alert_command(self.packer, CS.cam_laneinfo, ldw, steer_required, lkas_blocked))

    # send steering command
    if self.angle_sender is None:
      can_sends.append(mazdacan.create_steering_control(self.packer, self.CP,
                                                        self.frame, apply_torque, CS.cam_lkas))
    else:
      mode, angle_target = self.angle_sender.update(CC.latActive, CC.actuators.steeringAngleDeg, CS.sas_deg,
                                                    CS.eps_speed, CS.angle_fb, CS.angle_drive_rejected > 0)
      can_sends.append(mazdacan.create_angle_control(self.packer, self.frame, mode, angle_target))
    if _projection is not None:
      _projection.emit('mazda.CAM_LKAS', apply_torque, CC.latActive, can_sends[-1])

    new_actuators = CC.actuators.as_builder()
    if self.angle_sender is not None:
      # The angle EPS closes its own loop: what it delivers (0x241) while it steers, on the delivered-torque scale, so the
      # torque bar still shows the share of its ceiling in use
      new_actuators.torque = CS.lkas_effective / self.params.EPS_DELIVERED_MAX if self.angle_sender.drive else 0.
      # The angle sent: in DRIVE the target on the wire, in STANDBY the wheel
      new_actuators.steeringAngleDeg = self.angle_sender.output_deg
    elif self.params.eps_envelope:
      # What the EPS applies for this request, settled, with its fade
      settled = eps_model.steady_delivered(apply_torque, speed_kph)
      self.command_last = settled * fade if boosting else settled
      new_actuators.torque = settled * fade / self.params.STEER_MAX
    else:
      new_actuators.torque = apply_torque / self.params.STEER_MAX
    new_actuators.torqueOutputCan = apply_torque

    self.frame += 1
    if _projection is not None:
      _projection.finish(new_actuators.torque)
    return new_actuators, can_sends
