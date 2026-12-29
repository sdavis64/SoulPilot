"""torqued's speed-binned learner for the ZoomPilot steering controller (by Zeph Leggett)."""
import numpy as np
import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR
from openpilot.selfdrive.locationd import speed_bin_learner, torqued
from openpilot.selfdrive.locationd.torqued import TorqueEstimator

CX5_2022_EPS = b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
SEED_CENTERS = [3.5, 6.5, 9.5, 12.0, 16.4, 21.0, 28.0, 34.5, 37.0]
SEED_LAFS = [1.56, 1.58, 1.75, 1.74, 1.94, 1.99, 2.31, 2.31, 2.55]
SEED_FRICTIONS = [0.212, 0.193, 0.166, 0.154, 0.135, 0.110, 0.092, 0.083, 0.078]
BIN = 4  # 16.4 m/s


def _cp(car=CAR.MAZDA_3):  # the 2017-18 Mazda3, which starts from the CX-5 2022's table
  car_fw = [structs.CarParams.CarFw(ecu=structs.CarParams.Ecu.eps, address=0x730, fwVersion=CX5_2022_EPS, brand='mazda')]
  return CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
  # no device caches or saved preferences: each estimator starts from the CarParams seeds
  monkeypatch.setattr(torqued, 'get_cache', lambda params, key: None)
  monkeypatch.setattr(torqued, 'torque_runtime_manual_override', lambda CP, params: False)
  monkeypatch.setattr(speed_bin_learner, 'SPEED_BINS_CACHE_PATH', str(tmp_path / 'torque_speed_bins.npz'))


def _fill(est, slope, n=60):
  """Enough points across every steer bucket of one speed bin for a valid fit at the given slope."""
  rng = np.random.default_rng(0)
  for lo, hi in torqued.STEER_BUCKET_BOUNDS:
    for steer in rng.uniform(lo, hi, n):
      est.add_speed_bin_point(float(steer), float(slope * steer + rng.normal(0, 0.005)), SEED_CENTERS[BIN])


def _published(est, v_ego):
  return est.apply_speed_bins(est.get_msg(), v_ego).lateralTorqueParameters


def test_off_unless_selected():
  est = TorqueEstimator(_cp(), allow_learning=True)
  assert not est.speed_binned
  ltp = _published(est, 16.4)
  assert not ltp.useParams  # mazda is outside torqued's native brands
  assert ltp.latAccelFactorFiltered == pytest.approx(_cp().lateralTuning.torque.latAccelFactor)


def test_no_bins_off_the_envelope():
  # the stock-AOL CX-5 2022 stays on the 800-count envelope, where the seeds do not apply
  est = TorqueEstimator(_cp(CAR.MAZDA_CX5_2022), allow_learning=True, speed_bins=True)
  assert not est.speed_binned


@pytest.mark.parametrize('learning', [True, False])
def test_publishes_the_seeds_at_the_current_speed(learning):
  est = TorqueEstimator(_cp(), allow_learning=learning, speed_bins=True)
  assert est.speed_binned and est.speed_bin_centers == SEED_CENTERS
  ltp = _published(est, 16.4)
  assert ltp.useParams
  assert ltp.latAccelFactorFiltered == pytest.approx(1.94, abs=1e-5)
  assert ltp.frictionCoefficientFiltered == pytest.approx(0.135, abs=1e-5)
  ltp = _published(est, (16.4 + 21.0) / 2)
  assert ltp.latAccelFactorFiltered == pytest.approx((1.94 + 1.99) / 2, abs=1e-5)
  # held at the outer bins below and above the table
  assert _published(est, 0.0).latAccelFactorFiltered == pytest.approx(1.56, abs=1e-5)
  assert _published(est, 45.0).frictionCoefficientFiltered == pytest.approx(0.078, abs=1e-5)


def test_points_route_to_their_bin():
  est = TorqueEstimator(_cp(), speed_bins=True)
  est.add_speed_bin_point(0.15, 0.3, 16.4)
  est.add_speed_bin_point(0.15, 0.3, 1.0)  # below the 2 m/s floor
  assert [len(b) for b in est.speed_bin_points] == [0, 0, 0, 0, 1, 0, 0, 0, 0]


def test_learns_toward_the_fit_and_clips_to_the_seed_sanity():
  est = TorqueEstimator(_cp(), speed_bins=True)
  _fill(est, 2.1)
  est.update_speed_bins()
  assert est.speed_bin_valid[BIN] and not any(v for i, v in enumerate(est.speed_bin_valid) if i != BIN)
  lafs, _ = est.speed_bin_values()
  assert 1.94 < lafs[BIN] < 2.1
  assert lafs[:BIN] + lafs[BIN + 1:] == pytest.approx(SEED_LAFS[:BIN] + SEED_LAFS[BIN + 1:])

  # nothing new: no refit, no movement
  est.update_speed_bins()
  assert est.speed_bin_values()[0][BIN] == lafs[BIN]

  class Recorder:
    x = 0.0
    def update(self, value):
      self.x = float(value)
    def update_alpha(self, alpha):
      pass

  steep = TorqueEstimator(_cp(), speed_bins=True)
  steep.speed_bin_filtered[BIN] = {'latAccelFactor': Recorder(), 'frictionCoefficient': Recorder()}
  _fill(steep, 5.0)
  steep.update_speed_bins()
  assert steep.speed_bin_filtered[BIN]['latAccelFactor'].x == pytest.approx(1.94 * (1 + torqued.FACTOR_SANITY))


def test_cache_round_trip():
  est = TorqueEstimator(_cp(), speed_bins=True)
  _fill(est, 1.9)
  est.update_speed_bins()
  est.write_speed_bins_cache(est.speed_bins_snapshot())

  restored = TorqueEstimator(_cp(), speed_bins=True)
  assert restored.speed_bin_values() == pytest.approx(est.speed_bin_values())
  assert restored.speed_bin_decays == pytest.approx(est.speed_bin_decays)
  assert [len(b) for b in restored.speed_bin_points] == [len(b) for b in est.speed_bin_points]


def test_cache_from_another_seed_set_is_ignored():
  est = TorqueEstimator(_cp(), speed_bins=True)
  _fill(est, 1.9)
  est.update_speed_bins()
  snapshot = est.speed_bins_snapshot()
  snapshot['seed_version'] = np.array(est.speed_dep_seed_version - 1)
  est.write_speed_bins_cache(snapshot)
  restored = TorqueEstimator(_cp(), speed_bins=True)
  assert restored.speed_bin_values()[0] == pytest.approx(SEED_LAFS)
  assert sum(len(b) for b in restored.speed_bin_points) == 0


def test_cache_bin_outside_its_bounds_is_reseeded():
  est = TorqueEstimator(_cp(), speed_bins=True)
  snapshot = est.speed_bins_snapshot()
  snapshot['lafs'] = snapshot['lafs'] * 1.1
  snapshot['lafs'][BIN] = 10.0
  est.write_speed_bins_cache(snapshot)
  restored = TorqueEstimator(_cp(), speed_bins=True)
  lafs = restored.speed_bin_values()[0]
  assert lafs[BIN] == pytest.approx(SEED_LAFS[BIN])
  assert lafs[0] == pytest.approx(SEED_LAFS[0] * 1.1)


def test_unreadable_cache_starts_from_the_seeds():
  with open(speed_bin_learner.SPEED_BINS_CACHE_PATH, 'wb') as f:
    f.write(b'not a cache')
  restored = TorqueEstimator(_cp(), speed_bins=True)
  assert restored.speed_bin_values() == (pytest.approx(SEED_LAFS), pytest.approx(SEED_FRICTIONS))


def test_unusable_table_leaves_the_global_fit():
  assert speed_bin_learner.interpolate_bins(10.0, [1.0, 2.0], [1.0, -1.0], [0.1, 0.1]) is None
  assert speed_bin_learner.interpolate_bins(10.0, [2.0, 1.0], [1.0, 1.0], [0.1, 0.1]) is None
  assert speed_bin_learner.interpolate_bins(float('nan'), [1.0, 2.0], [1.0, 1.0], [0.1, 0.1]) is None
