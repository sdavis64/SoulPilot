"""The steer-to-zero EPS on the EPS firmware model (ported from ZoomPilot by Zeph Leggett, 2026-12-06): delivered-torque control, the
request envelope the panda enforces, and the EPS's LKAS state machine."""
from types import SimpleNamespace as NS

import numpy as np
import pytest

from opendbc.can import CANPacker
from opendbc.car import Bus, DT_CTRL, gen_empty_fingerprint, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.interfaces import CarInterfaceBase
from opendbc.car.mazda import eps_model, stock_aol
from opendbc.car.mazda.carcontroller import CarController
from opendbc.car.mazda.fingerprints import FW_VERSIONS
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.tests.eps_sim import EpsModel
from opendbc.car.mazda.values import CAR, DBC, EPS_ENVELOPE_EXCLUDED, CarControllerParams, MazdaFlags, MazdaSafetyFlags

Ecu = structs.CarParams.Ecu
CX5_2022_EPS = b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
CX5_2017_EPS = FW_VERSIONS[CAR.MAZDA_CX5][(Ecu.eps, 0x730, None)][0]
P = CarControllerParams


def _params(car, eps=CX5_2022_EPS):
  car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=eps, brand='mazda')]
  return CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False)


def test_excluded_platforms_are_the_stock_aol_platforms():
  assert EPS_ENVELOPE_EXCLUDED == stock_aol.CARS


@pytest.mark.parametrize('car', [c for c in CAR if c not in EPS_ENVELOPE_EXCLUDED])
def test_steer_to_zero_eps_gets_the_envelope(car):
  cp = _params(car)
  assert cp.flags & MazdaFlags.STEER_TO_ZERO_EPS
  assert cp.safetyConfigs[0].safetyParam == MazdaSafetyFlags.EPS_HW
  assert cp.steerActuatorDelay == pytest.approx(0.14)
  # params.toml's tune, on 800 requested counts, converted to 1200 delivered at the EPS's highway gain of 0.94
  assert P.TUNE_SCALE == pytest.approx(1200 / (800 * 0.94), rel=2e-3)
  stock = structs.CarParams().lateralTuning
  CarInterfaceBase.configure_torque_tune(car, stock)
  assert cp.lateralTuning.torque.latAccelFactor == pytest.approx(stock.torque.latAccelFactor * P.TUNE_SCALE)
  assert cp.lateralTuning.torque.friction == pytest.approx(stock.torque.friction / P.TUNE_SCALE)


@pytest.mark.parametrize('car,eps', [
  *((c, CX5_2017_EPS) for c in CAR),
  *((c, CX5_2022_EPS) for c in sorted(EPS_ENVELOPE_EXCLUDED)),  # stock AOL needs safetyParam 0 and the bare GEN1 flags
])
def test_upstream_envelope_otherwise(car, eps):
  cp = _params(car, eps)
  assert int(cp.flags) == int(MazdaFlags.GEN1)
  assert cp.safetyConfigs[0].safetyParam == 0
  assert cp.steerActuatorDelay == pytest.approx(0.1)
  params = CarControllerParams(cp)
  assert (params.STEER_MAX, params.STEER_DELTA_UP, params.STEER_DELTA_DOWN, params.STEER_DRIVER_MULTIPLIER) == (800, 10, 25, 1)


def test_aol_platform_with_steer_to_zero_eps_stays_aol_qualified():
  cp = _params(CAR.MAZDA_CX5_2022)
  cp.alternativeExperience = 32
  assert stock_aol.qualified(cp, marked_only=True)


def test_envelope_params():
  params = CarControllerParams(_params(CAR.MAZDA_3_2014))
  assert (params.STEER_MAX, params.STEER_DELTA_UP, params.STEER_DELTA_DOWN, params.STEER_DRIVER_MULTIPLIER) == (1200, 10, 10, 15)
  assert params.EPS_STEER_MAX == 1320 and params.STEER_DRIVER_ALLOWANCE == 15
  # the request reaches the map's plateau
  assert P.EPS_STEER_MAX >= round(eps_model.request_for(1e4, 0.))


@pytest.mark.parametrize('last, up, down', [(0, 10, 10), (300, 10, 10), (650, 10, 10), (660, 35, 10), (900, 35, 35),
                                            (1320, 10, 35), (-900, 35, 35)])
def test_request_deltas(last, up, down):
  assert P.request_deltas(last) == (up, down)


# Controller

def _cs(torque=0., v_ego=20 * CV.KPH_TO_MS, rejected=0, blocked=False, hold=False):
  out = structs.CarState(steeringTorque=torque, vEgoRaw=v_ego, vEgo=v_ego)
  return NS(out=out, lkas_rejected=rejected, lkas_blocked=blocked, steer_startup_hold=hold, eps_speed=v_ego,
            crz_btns_counter=0, lkas_allowed_speed=True, cam_lkas={"BIT_1": 0, "ERR_BIT_1": 1, "ERR_BIT_2": 1},
            cam_laneinfo=dict.fromkeys(("LINE_VISIBLE", "LINE_NOT_VISIBLE", "LANE_LINES", "BIT1", "BIT2", "BIT3", "NO_ERR_BIT", "S1", "S1_HBEAM"), 0))


def _cc(torque, lat_active=True, cancel=False, resume=False):
  cc = structs.CarControl(latActive=lat_active)
  cc.actuators.torque = float(torque)
  cc.cruiseControl.cancel = cancel
  cc.cruiseControl.resume = resume
  return cc


def _controller(car=CAR.MAZDA_3_2014, eps=CX5_2022_EPS, faded_in=True):
  controller = CarController(DBC[car], _params(car, eps))
  if faded_in and controller.params.eps_envelope:
    _run(_cc(0., lat_active=False), _cs(), controller, 300)
  return controller


def _run(cc, cs, controller, frames):
  out = []
  for _ in range(frames):
    actuators, sends = controller.update(cc.as_reader(), cs, 0)
    out.append((actuators.torqueOutputCan, actuators.torque, sends))
  return out


def test_upstream_controller_without_the_eps():
  controller = _controller(eps=CX5_2017_EPS)
  torques = [t for t, _, _ in _run(_cc(1.), _cs(), controller, 5)]
  assert torques == [10, 20, 30, 40, 50]


@pytest.mark.parametrize('kph, target', [(20., 0.5), (20., -0.3), (100., 0.4)])
def test_settles_on_the_request_for_the_delivered_target(kph, target):
  # the command is delivered torque: the request settles where the EPS's map gives it, and that is what is reported
  controller = _controller()
  out = _run(_cc(target), _cs(v_ego=kph * CV.KPH_TO_MS), controller, 300)
  request, reported, _ = out[-1]
  assert request == round(eps_model.request_for(target * 1200, kph))
  assert reported == pytest.approx(target, abs=1 / 1200)


def test_highway_ceiling():
  controller = _controller()
  out = _run(_cc(1.), _cs(v_ego=100 * CV.KPH_TO_MS), controller, 300)
  assert out[-1][1] * 1200 == pytest.approx(eps_model.ceiling(100.), abs=1)
  assert eps_model.ceiling(100.) == pytest.approx(622, abs=1)


def test_delivered_torque_follows_the_eps_slew():
  controller = _controller()
  reported = [r for _, r, _ in _run(_cc(0.9), _cs(), controller, 150)]
  # within the half-count rounding of the request, times the map's 1.41 gain
  assert max(np.diff(reported)) * 1200 <= P.EPS_SLEW + 0.75


def test_flat_zone_steps_are_wider():
  # crossing the map's knee at 20 km/h the request steps past 10 a frame, never past 35
  controller = _controller()
  requests = [t for t, _, _ in _run(_cc(0.9), _cs(), controller, 150)]
  steps = np.diff(requests)
  assert max(steps) <= 35
  assert max(s for s, r in zip(steps, requests[1:], strict=True) if r > 700) > 10


def test_fade_in_is_made_up_below_the_knee():
  controller = _controller()
  _run(_cc(0.2), _cs(), controller, 300)
  steady = controller.apply_torque_last
  # a block, then the EPS takes torque again: the request rises above the steady one while the EPS fades in
  _run(_cc(0.2), _cs(blocked=True), controller, 200)
  requests = [t for t, _, _ in _run(_cc(0.2), _cs(), controller, 150)]
  assert max(requests) > steady
  assert max(requests) <= round(eps_model.request_for(eps_model.linear_limit(20.) + 1, 20.))


def test_command_yields_to_an_opposing_driver():
  controller = _controller()
  _run(_cc(0.5), _cs(), controller, 300)
  # 27 counts against the command keeps nothing of it: it winds down to zero
  torques = [t for t, _, _ in _run(_cc(0.5), _cs(torque=-27.), controller, 300)]
  assert torques[-1] == 0
  assert all(b <= a for a, b in zip(torques, torques[1:], strict=False))


def test_startup_hold_sends_zero():
  controller = _controller()
  torques = [t for t, _, _ in _run(_cc(1.), _cs(hold=True), controller, 20)]
  assert torques == [0] * 20


def test_restarts_the_ramp_after_a_rejection():
  controller = _controller()
  _run(_cc(0.3), _cs(), controller, 100)
  assert controller.apply_torque_last > 100
  torque, _, _ = _run(_cc(0.3), _cs(rejected=1), controller, 1)[0]
  assert 0 < torque <= 10  # from zero


def test_camera_error_bits_are_never_copied():
  controller = _controller()
  _, _, sends = _run(_cc(0.), _cs(), controller, 1)[0]
  lkas = next(dat for addr, dat, bus in sends if addr == 0x243)
  assert not lkas[2] & 0x01 and not lkas[3] & 0x40  # ERR_BIT_1 (bit 16), ERR_BIT_2 (bit 30)


# Closed loop: the real controller against the EPS's dynamics and the compiled panda safety

class Panda:
  def __init__(self):
    from opendbc.safety.tests.libsafety import libsafety_py
    self.lib = libsafety_py
    self.safety = libsafety_py.libsafety
    self.safety.set_safety_hooks(structs.CarParams.SafetyModel.mazda, MazdaSafetyFlags.EPS_HW)
    self.safety.init_tests()
    self.safety.set_controls_allowed(True)
    self.packer = CANPacker("mazda_2017")
    self.frame = 0
    for _ in range(6):
      self.driver(0.)

  def driver(self, torque):
    self.safety.set_timer(self.frame * 10_000)
    addr, dat, bus = self.packer.make_can_msg("STEER_TORQUE", 0, {"STEER_TORQUE_SENSOR": torque})
    self.safety.safety_rx_hook(self.lib.make_CANPacket(addr, bus, dat))

  def tx(self, sends) -> bool:
    addr, dat, bus = next(s for s in sends if s[0] == 0x243)
    ok = self.safety.safety_tx_hook(self.lib.make_CANPacket(addr, bus, dat))
    self.frame += 1
    return ok


def _closed_loop(commands, kph, driver=lambda i: 0.):
  controller, panda, eps = _controller(), Panda(), EpsModel()
  for _ in range(600):  # the EPS fades in
    eps.step(0., kph, True, DT_CTRL)
  delivered, accepted = [], []
  for i, command in enumerate(commands):
    panda.driver(driver(i))
    actuators, sends = controller.update(_cc(command).as_reader(), _cs(torque=driver(i), v_ego=kph * CV.KPH_TO_MS), 0)
    accepted.append(panda.tx(sends))
    delivered.append(eps.step(actuators.torqueOutputCan, kph, True, DT_CTRL))
  return np.array(delivered), accepted


@pytest.mark.parametrize('kph', [10., 20., 45., 80.])
def test_full_torque_step_is_accepted_and_reaches_the_ceiling(kph):
  delivered, accepted = _closed_loop([1.] * 300, kph)
  assert all(accepted)
  assert delivered[-1] == pytest.approx(eps_model.ceiling(kph), rel=0.03)


def test_step_reaches_90_percent_in_under_1_3_s():
  delivered, accepted = _closed_loop([1.] * 300, 20.)
  assert all(accepted)
  assert np.argmax(delivered >= 0.9 * eps_model.ceiling(20.)) * DT_CTRL < 1.3


def test_random_commands_and_driver_are_always_accepted():
  rng = np.random.default_rng(0)
  commands = np.repeat(rng.uniform(-1., 1., 60), 25)
  drivers = np.repeat(rng.uniform(-60., 60., 100), 15)
  for kph in (15., 42., 90.):
    _, accepted = _closed_loop(commands, kph, driver=lambda i: float(drivers[i]))
    assert all(accepted), kph


# Car state

class Car:
  def __init__(self, car=CAR.MAZDA_3_2014, eps=CX5_2022_EPS, block=0, track=0):
    self.cp = _params(car, eps)
    self.interface = CarInterface(self.cp)
    self.packer = CANPacker(DBC[car][Bus.pt])
    self.t = 0
    # The parsers register a message on its first read, so the first frame of each is not decoded yet
    self.update(block=block, track=track, speed=0.)
    self.update(block=block, track=track, speed=0.)

  def update(self, *, speed=50., request=0, effective=0, block=0, track=0, fault=0, lane_lines=2, laneinfo_err=0,
             cam_err=0, rejected=None, steer_rate=True):
    self.t += 10_000_000
    rate = {'LKAS_REQUEST': request, 'LKAS_EFFECTIVE': effective, 'LKAS_BLOCK': block, 'LKAS_TRACK_STATE': track,
            'LKAS_FAULT': fault}
    frames = [self.packer.make_can_msg('ENGINE_DATA', 0, {'SPEED': speed}),
              self.packer.make_can_msg('WHEEL_SPEEDS', 0, {k: speed for k in ('FL', 'FR', 'RL', 'RR')}),
              self.packer.make_can_msg('CAM_LANEINFO', 2, {'LANE_LINES': lane_lines, 'ERR_BIT': laneinfo_err}),
              self.packer.make_can_msg('CAM_LKAS', 2, {'ERR_BIT_1': cam_err})]
    if steer_rate:
      frames.append(self.packer.make_can_msg('STEER_RATE', 0, rate))
    if rejected is not None:
      frames.append(self.packer.make_can_msg('CAM_LKAS', 192, {'LKAS_REQUEST': rejected}))
    return self.interface.update([(self.t, frames)])

  @property
  def cs(self):
    return self.interface.CS


def test_eps_fault_bit_is_the_permanent_fault():
  car = Car()
  assert not car.update().steerFaultPermanent
  assert not car.update(cam_err=1).steerFaultPermanent  # the camera's bit alone is not read
  assert car.update(fault=1).steerFaultPermanent


def test_faulted_camera_is_not_lkas_switched_off():
  car = Car()
  assert car.update(lane_lines=0).invalidLkasSetting
  assert not car.update(lane_lines=0, laneinfo_err=1).invalidLkasSetting
  assert not car.update(lane_lines=0, cam_err=1).invalidLkasSetting


def test_rejected_frames_are_counted():
  car = Car()
  car.update(rejected=0)
  assert car.cs.lkas_rejected == 0  # a refused zero carries nothing
  car.update(rejected=300)
  assert car.cs.lkas_rejected == 1
  car.update()
  assert car.cs.lkas_rejected == 0


def test_startup_hold_lasts_until_the_eps_first_lifts_its_block():
  car = Car(block=1, track=1)
  assert car.cs.steer_startup_hold
  for _ in range(300):
    car.update(speed=5., block=1, track=1)
  assert car.cs.steer_startup_hold
  car.update(speed=5.)
  assert not car.cs.steer_startup_hold
  # a later block never brings it back
  car.update(speed=5., block=1, track=1)
  assert not car.cs.steer_startup_hold


def test_startup_hold_needs_a_received_frame():
  # before any STEER_RATE arrives the parser reads LKAS_BLOCK 0, which is not the EPS lifting its block
  car = Car(block=1, track=1)
  car.update(steer_rate=False)
  car.update(steer_rate=False)
  assert car.cs.steer_startup_hold


def test_older_eps_has_no_startup_hold():
  assert not Car(eps=CX5_2017_EPS, block=1, track=1).cs.steer_startup_hold


def _refusal(car, frames, **kw):
  return [car.update(block=1, **kw).steerFaultTemporary for _ in range(frames)]


def test_refused_torque_alerts_after_one_second_at_road_speed():
  car = Car()
  states = _refusal(car, 150, request=300)
  first = states.index(True) + 1
  assert first == round(P.STEER_REFUSED_ALERT_T / DT_CTRL)
  assert all(states[first - 1:])
  assert not car.update().steerFaultTemporary  # the block lifting ends it


def test_a_panda_refusal_counts_as_ours():
  car = Car()
  car.update(block=1, rejected=300)
  assert _refusal(car, 120)[-1]


@pytest.mark.parametrize('kw', [dict(track=1, request=300),        # the EPS's standby: a stop, a launch, an override
                                dict(request=0),                   # lateral off: only zeros behind the block
                                dict(request=300, speed=15.),      # below 12 mph
                                dict(request=300, lane_lines=0)])  # the car's lane keep switched off
def test_no_refusal_alert(kw):
  car = Car()
  assert not any(_refusal(car, 300, **kw))


def test_older_eps_keeps_the_upstream_lockout_fault():
  car = Car(eps=CX5_2017_EPS)
  for _ in range(200):
    car.update(speed=60., request=400, block=0)
  assert car.update(speed=60., block=1).steerFaultTemporary
