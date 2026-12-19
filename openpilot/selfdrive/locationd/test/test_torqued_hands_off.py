"""torqued skips any window where a hand was resting on the wheel, even under the steeringPressed threshold (Mazda)."""
import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.locationd import speed_bin_learner, torqued
from openpilot.selfdrive.locationd.torqued import TorqueEstimator

CX5_2022_EPS = b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00'


def _cp():
  car_fw = [structs.CarParams.CarFw(ecu=structs.CarParams.Ecu.eps, address=0x730, fwVersion=CX5_2022_EPS, brand='mazda')]
  return CarInterface.get_params(CAR.MAZDA_3_2014, gen_empty_fingerprint(), car_fw, False, False, False)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
  monkeypatch.setattr(torqued, 'get_cache', lambda params, key: None)
  monkeypatch.setattr(torqued, 'torque_runtime_manual_override', lambda CP, params: False)
  monkeypatch.setattr(speed_bin_learner, 'SPEED_BINS_CACHE_PATH', str(tmp_path / 'torque_speed_bins.npz'))


def _feed(est, torques, start=100.0):
  for i, torque in enumerate(torques):
    est.handle_log(start + i * DT_CTRL, 'carState', structs.CarState(steeringTorque=torque))
  return start + len(torques) * DT_CTRL


@pytest.mark.parametrize('torque,learned', [(0., True), (3., True), (8., False), (12., False), (-12., False)])
def test_a_hand_resting_on_the_wheel_is_never_learned(torque, learned):
  # My hand on the wheel reads 8-15 counts, under the 15-count steeringPressed threshold
  est = TorqueEstimator(_cp(), speed_bins=True)
  end = _feed(est, [torque] * 300)
  assert est._hands_off(end - 0.5) == learned


def test_a_bump_spike_does_not_drop_the_window():
  est = TorqueEstimator(_cp(), speed_bins=True)
  end = _feed(est, [30. if i == 150 else 1. for i in range(300)])
  assert est._hands_off(end - 0.5)


def test_a_hand_anywhere_in_the_engage_window_drops_it():
  est = TorqueEstimator(_cp(), speed_bins=True)
  end = _feed(est, [1.] * 100 + [10.] * 50 + [1.] * 150)  # a hand early in the 2 s window, then hands off again
  assert not est._hands_off(end - 0.1)


def test_no_carstate_yet_learns_nothing():
  est = TorqueEstimator(_cp(), speed_bins=True)
  assert not est._hands_off(100.)


def test_brands_without_a_limit_keep_every_window():
  est = TorqueEstimator(_cp(), speed_bins=True)
  est.driver_torque_max = None  # what get_learner_driver_torque_max returns for a brand without LEARNER_DRIVER_TORQUE_MAX
  _feed(est, [12.] * 300)
  assert est._hands_off(102.5)


def test_only_mazda_sets_the_limit():
  from opendbc.car.lateral import get_learner_driver_torque_max
  assert get_learner_driver_torque_max(_cp()) == 5.
  assert get_learner_driver_torque_max(structs.CarParams(brand='toyota')) is None
