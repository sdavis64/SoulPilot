"""The proportional term on the angle the wheel will stop at, behind the steer-to-zero Mazda EPS at parking speed
(ZoomPilot by Zeph Leggett, bdf440bbe / 04d119f1, MIT): opendbc's WheelStopModel and the torque controller's use of it."""
import math
from types import SimpleNamespace

import numpy as np
import pytest

from opendbc.car import DT_CTRL, gen_empty_fingerprint, rate_limit, structs
from opendbc.car.mazda.angle_mode import car_fw_for_params
from opendbc.car.mazda.fingerprints import FW_VERSIONS
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR, CarControllerParams, STEER_TO_ZERO_EPS_FW, V6_EPS_FW
from opendbc.car.mazda.wheel_stop import get_wheel_stop_model
from openpilot.selfdrive.controls.lib.latcontrol_torque import LatControlTorque
from openpilot.starpilot.lateral.controller_selection import ControllerMode
from openpilot.starpilot.lateral.mazda_wheel_stop import pid_output_with_d

Ecu = structs.CarParams.Ecu
CX5_2022_EPS = b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
CX5_2017_EPS = FW_VERSIONS[CAR.MAZDA_CX5][(Ecu.eps, 0x730, None)][0]

DT = DT_CTRL
LAT_DELAY = 0.3
LAF = 2.5
CURV_PER_DEG = 2e-4  # the toy geometry: curvature = steeringAngleDeg x CURV_PER_DEG
VM = SimpleNamespace(calc_curvature=lambda angle_rad, v_ego, roll: math.degrees(angle_rad) * CURV_PER_DEG)
LP = SimpleNamespace(angleOffsetDeg=0.0, roll=0.0)


def _cp(car=CAR.MAZDA_3_2014, eps=CX5_2022_EPS):
  car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=eps, brand='mazda')]
  car_fw = car_fw_for_params(car_fw, steer_by_angle=False)  # the angle EPS too, steering by torque
  cp = CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False)
  # the toy plant's tune, so the numbers below are the harness's
  cp.lateralTuning.torque.latAccelFactor = LAF
  cp.lateralTuning.torque.friction = 0.0
  return cp


def make_lac(wheel_stop=True, mode=ControllerMode.STANDARD):
  cp = _cp().as_reader()
  lac = LatControlTorque(cp, CarInterface(cp), DT, controller_mode=mode)
  if not wheel_stop:
    lac.wheel_stop = None
  return lac


def cs_at(v_ego, angle, rate=0.0, pressed=False):
  return SimpleNamespace(vEgo=v_ego, aEgo=0.0, steeringAngleDeg=angle, steeringRateDeg=rate, steeringPressed=pressed)


def torque(lac, v_ego, angle, rate, target, pressed=False, active=True):
  out, _, _ = lac.update_standard(active, cs_at(v_ego, angle, rate, pressed), VM, LP, False, -target * CURV_PER_DEG, False, LAT_DELAY)
  return out


def settle(lac, v_ego, angle, target, frames=150, pressed=False):
  for _ in range(frames):
    torque(lac, v_ego, angle, 0.0, target, pressed)


def pair(v_ego, angle, target, **kw):
  """The same controller with and without the model, both settled on the same held wheel."""
  lacs = make_lac(True), make_lac(False)
  for lac in lacs:
    settle(lac, v_ego, angle, target, **kw)
  return lacs


class TestWhichCars:
  @pytest.mark.parametrize("fw", sorted(STEER_TO_ZERO_EPS_FW - {V6_EPS_FW}))  # V6 never steers by torque
  def test_every_steer_to_zero_firmware_in_a_2014_mazda3(self, fw):
    model = get_wheel_stop_model(_cp(eps=fw))
    assert model is not None
    # on the delivered-torque scale, per second
    assert model.slew == pytest.approx(CarControllerParams.EPS_SLEW / DT_CTRL / CarControllerParams.EPS_DELIVERED_MAX)
    assert model.spring_min == pytest.approx(CarControllerParams.WHEEL_STOP_SPRING_MIN / CarControllerParams.EPS_DELIVERED_MAX)

  def test_the_original_eps_gets_none(self):
    assert get_wheel_stop_model(_cp(eps=CX5_2017_EPS)) is None
    assert make_lac().wheel_stop is not None

  def test_the_stock_aol_platform_gets_none(self):
    # CX-5 2022 keeps upstream's envelope here, so not the model steering the plant was fitted behind
    assert get_wheel_stop_model(_cp(CAR.MAZDA_CX5_2022)) is None

  def test_another_brand_gets_none(self):
    assert get_wheel_stop_model(structs.CarParams(brand='toyota', carFingerprint='TOYOTA_CAMRY')) is None


class TestTravel:
  MODEL = get_wheel_stop_model(_cp())
  SPRING, DAMPING = 5. / 1200, 2.5 / 1200

  def travel(self, rate, spring=None):
    return self.MODEL.travel(rate, spring or self.SPRING, self.DAMPING)

  def test_signed_and_monotonic(self):
    assert self.travel(0.) == 0.
    assert self.travel(-150.) == -self.travel(150.)
    travels = [self.travel(r) for r in (5., 20., 80., 200., 460.)]
    assert travels == sorted(travels)
    assert self.travel(300., spring=4 * self.SPRING) < self.travel(300.)

  def test_the_closed_form_integrates_the_plant(self):
    for rate in (40., 150., 460.):
      w, integrated, dt = rate, 0., 1e-4
      while w > 0.:
        integrated += w * dt
        w += -(self.MODEL.slew + self.SPRING * w) / self.DAMPING * dt
      assert self.travel(rate) - rate * self.MODEL.lag == pytest.approx(integrated, rel=5e-3)

  def test_a_slow_wheel_is_the_series(self):
    slow = 1e-3 * self.MODEL.slew / self.SPRING
    below, above = (self.travel(slow * k) - slow * k * self.MODEL.lag for k in (0.999, 1.001))
    assert below == pytest.approx(self.DAMPING * slow ** 2 / (2 * self.MODEL.slew), rel=5e-3)
    assert above == pytest.approx(below, rel=5e-3)


class TestController:
  def test_a_wheel_about_to_run_past_is_braked(self):
    # 40 deg short of straight and closing at 300 deg/s at 2 m/s: it will not stop in 40 deg
    on, off = pair(2.0, -40.0, 0.0)
    assert torque(off, 2.0, -40.0, 300.0, 0.0) > 0.3   # still driving it in
    assert torque(on, 2.0, -40.0, 300.0, 0.0) < -0.3   # already taking it off

  def test_a_wheel_far_from_its_target_keeps_full_torque(self):
    on, off = pair(2.0, -300.0, 0.0)
    assert torque(on, 2.0, -300.0, 150.0, 0.0) == pytest.approx(torque(off, 2.0, -300.0, 150.0, 0.0))

  def test_a_still_wheel_on_a_still_request_is_untouched(self):
    on, off = pair(2.0, -12.0, 0.0)
    assert torque(on, 2.0, -12.0, 0.0, 0.0) == pytest.approx(torque(off, 2.0, -12.0, 0.0, 0.0), abs=1e-4)

  def test_nothing_above_the_models_speed_range(self):
    for v_ego in (4.5, 9.0, 25.0):
      on, off = pair(v_ego, -20.0, 0.0)
      for rate in (0.0, 60.0, 300.0):
        assert torque(on, v_ego, -20.0, rate, 0.0) == torque(off, v_ego, -20.0, rate, 0.0)

  def test_the_drivers_own_turning_is_not_braked(self):
    on, off = pair(2.0, -40.0, 0.0, pressed=True)
    assert torque(on, 2.0, -40.0, 300.0, 0.0, pressed=True) == pytest.approx(torque(off, 2.0, -40.0, 300.0, 0.0, pressed=True))

  def test_a_wheel_keeping_pace_with_the_request_is_not_braked(self):
    # request and wheel both turning at 90 deg/s, the wheel 5 deg behind: where it should be
    on, _ = pair(3.0, 0.0, 0.0)
    for k in range(1, 151):
      target = 0.9 * k
      torque(on, 3.0, target - 5.0, 90.0, target)
    assert abs(on.pid.d) < 0.02 * abs(on.pid.p)

  def test_a_request_leaving_a_held_wheel_is_led(self):
    on, off = pair(3.0, 240.0, 240.0)
    out = {}
    for name, lac in (("on", on), ("off", off)):
      for k in range(1, 16):
        out[name] = torque(lac, 3.0, 240.0, 0.0, 240.0 - 1.5 * k)
    assert out["on"] < out["off"] - 0.2

  def test_the_request_rate_starts_over_after_an_inactive_frame(self):
    on, _ = pair(2.0, 0.0, 0.0)
    for k in range(1, 30):
      torque(on, 2.0, 0.0, 0.0, 3.0 * k)
    assert on.wheel_stop._target_rate.x != 0.0
    torque(on, 2.0, 0.0, 0.0, 0.0, active=False)
    torque(on, 2.0, 0.0, 0.0, 90.0)  # re-engaged on a request far from where it left off
    assert on.wheel_stop._target_rate.x == 0.0

  def test_the_pid_sum_is_the_controllers_own(self):
    lac = make_lac(False)
    for angle, rate in ((-40.0, 300.0), (-400.0, 0.0), (3.0, -20.0)):
      torque(lac, 2.0, angle, rate, 0.0)
      control = lac.pid.control
      assert pid_output_with_d(lac.pid, lac.pid.d) == control

  def test_the_speed_band_controller_gets_it_too(self):
    lac = make_lac(mode=ControllerMode.STARPILOT)
    assert lac.wheel_stop is not None


class Wheel:
  """zoompilot's fitted plant without its stiction: delivered torque = spring x angle + damping x rate + friction,
  behind an EPS that slews at the firmware's rate."""
  SPRING, DAMPING, FRICTION, LAG = 3.8, 2.5, 100.0, 0.03

  def __init__(self, angle):
    self.angle, self.rate, self.delivered = angle, 0.0, 0.0

  def step(self, command):
    target = float(np.clip(command, -0.93, 0.93)) * CarControllerParams.EPS_DELIVERED_MAX
    self.delivered = rate_limit(target, self.delivered, -CarControllerParams.EPS_SLEW, CarControllerParams.EPS_SLEW)
    net = self.delivered - self.SPRING * self.angle
    rate = (net - np.sign(net) * self.FRICTION) / self.DAMPING if abs(net) > self.FRICTION else 0.0
    self.rate += (rate - self.rate) * DT / self.LAG
    self.angle += self.rate * DT


def hand_back(wheel_stop, v_ego=1.6, angle=-420.0, seconds=5.0):
  """Released `angle` out with the plan straight: how far past straight it went, and where it ends."""
  lac = make_lac(wheel_stop)
  settle(lac, v_ego, angle, 0.0, pressed=True)
  wheel, past = Wheel(angle), 0.0
  for _ in range(int(seconds / DT)):
    wheel.step(torque(lac, v_ego, wheel.angle, wheel.rate, 0.0))
    past = max(past, wheel.angle)
  return past, wheel.angle


def test_a_hand_back_at_walking_pace_stops_on_target():
  past_off, _ = hand_back(False)
  past_on, end_on = hand_back(True)
  assert past_off > 20.0
  assert past_on < 5.0
  assert abs(end_on) < 10.0
