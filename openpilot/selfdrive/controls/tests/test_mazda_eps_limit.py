"""The steer-to-zero EPS delivers about half of full scale at road speed. Reaching that is saturation, which is what the
"Take Control" warning waits for."""
from types import SimpleNamespace

import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.fingerprints import FW_VERSIONS
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR, CarControllerParams
from opendbc.car.vehicle_model import VehicleModel
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.controls.lib.latcontrol_torque import LatControlTorque
from openpilot.starpilot.flm.runtime_adapter_registry import baseline_values
from openpilot.starpilot.lateral.controller_selection import ControllerMode

Ecu = structs.CarParams.Ecu
CX5_2022_EPS = b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
CX5_2017_EPS = FW_VERSIONS[CAR.MAZDA_CX5][(Ecu.eps, 0x730, None)][0]
MODES = [ControllerMode.STARPILOT, ControllerMode.STANDARD]
SPEEDS = [11.5, 12.5, 13.5, 18., 28.]  # m/s: through the ceiling's fall from 0.83 at 40 km/h, and past it


class Loop:
  """A held curve through the real controller and carcontroller, with controlsd's own safety-limit check between them."""
  def __init__(self, v_ego, mode=ControllerMode.STARPILOT, eps=CX5_2022_EPS, car=CAR.MAZDA_3_2014):
    fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=eps, brand='mazda')]
    cp = CarInterface.get_params(car, gen_empty_fingerprint(), fw, False, False, False)
    self.interface = CarInterface(cp)
    self.lac = LatControlTorque(cp.as_reader(), self.interface, DT_CTRL, controller_mode=mode)
    self.vm = VehicleModel(cp)
    self.v_ego, self.limited, self.command, self.delivered = v_ego, False, 0., 0.
    self.saturated = False

  def run(self, lat_accel, seconds, driver=0., pressed=False):
    cc_out = self.interface.CC
    for i in range(int(seconds / DT_CTRL)):
      out = SimpleNamespace(vEgo=self.v_ego, vEgoRaw=self.v_ego, steeringAngleDeg=0., steeringRateDeg=0., steeringPressed=pressed,
                            steeringTorque=driver, brakePressed=False, leftBlinker=False, rightBlinker=False)
      params = SimpleNamespace(angleOffsetDeg=0., roll=0.)
      steer, _, log = self.lac.update(True, out, self.vm, params, self.limited, lat_accel / self.v_ego ** 2, False, 0.2)
      control = structs.CarControl(latActive=True)
      control.actuators.torque = float(steer)
      cs = SimpleNamespace(out=out, eps_speed=self.v_ego + 0.03, lkas_blocked=False, lkas_rejected=0, steer_startup_hold=False,
                           lkas_allowed_speed=True, crz_btns_counter=0, cam_laneinfo=MESSAGE, cam_lkas=MESSAGE)
      applied, _ = cc_out.update(control.as_reader(), cs, i * 10_000_000)
      self.command, self.delivered, self.saturated = abs(steer), abs(applied.torque), log.saturated
      self.limited = abs(steer - applied.torque) > 1e-2
    return self


class Message(dict):
  def __missing__(self, key):
    return 0


MESSAGE = Message()


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('v_ego', SPEEDS)
@pytest.mark.parametrize('side', [1, -1])
def test_a_curve_past_the_eps_limit_is_saturated(mode, v_ego, side):
  limit = CarControllerParams.eps_torque_limit(v_ego)
  loop = Loop(v_ego, mode).run(4. * side, 4.5)
  assert loop.command == pytest.approx(limit, abs=1e-6)
  assert loop.delivered == pytest.approx(limit, abs=0.01)
  assert not loop.limited and loop.saturated


@pytest.mark.parametrize('mode', MODES)
def test_a_curve_it_can_hold_is_not(mode):
  loop = Loop(28., mode).run(0.2, 4.5)
  assert 0.05 < loop.command < 0.45
  assert not loop.saturated


def test_a_hand_on_the_wheel_is_not():
  assert not Loop(28.).run(4., 4.5, pressed=True).saturated


def test_the_integrator_does_not_wind_up_at_the_limit():
  loop = Loop(28.).run(4., 4.5)
  held = loop.lac.pid.i
  assert abs(loop.run(4., 5.).lac.pid.i) <= abs(held) + 1e-6


@pytest.mark.parametrize('mode', MODES)
def test_the_fixed_limits_are_put_back(mode):
  loop = Loop(28., mode)
  before = baseline_values(loop.lac)
  assert loop.run(4., 1.).lac.steer_max == 1.
  assert baseline_values(loop.lac) == before == tuple(loop.lac.native_learning_baseline)


def test_older_eps_keeps_full_scale():
  loop = Loop(28., ControllerMode.STANDARD, CX5_2017_EPS, CAR.MAZDA_CX5_2022)
  assert loop.lac.torque_limit_at is None
  assert loop.run(9., 4.5).command == pytest.approx(1., abs=1e-3)


def test_limit_is_the_ceiling():
  assert CarControllerParams.eps_torque_limit(5.) == pytest.approx(0.931, abs=1e-3)
  assert CarControllerParams.eps_torque_limit(40.) == pytest.approx(0.518, abs=1e-3)
