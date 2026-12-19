"""torqued builds and writes its caches off the real-time loop, from snapshots taken on it."""
import numpy as np
import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR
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


@pytest.mark.parametrize('speed_bins', [False, True])
def test_save_caches_writes_the_snapshot_points(monkeypatch, speed_bins):
  est = TorqueEstimator(_cp(), speed_bins=speed_bins)
  for steer in np.linspace(-0.4, 0.4, 50):
    est.filtered_points.add_point(float(steer), float(steer) * 2)
  written, bins_written = {}, []
  monkeypatch.setattr(torqued, 'put_cache', lambda params, key, msg, block=False: written.update(key=key, msg=msg, block=block))
  monkeypatch.setattr(est, 'write_speed_bins_cache', bins_written.append)
  msg = est.get_msg()
  points = est.filtered_points.get_points()[:, [0, 2]]
  snapshot = est.speed_bins_snapshot() if est.speed_binned else None
  est.filtered_points.add_point(0.1, 0.2)  # the loop keeps learning while the save runs; the snapshot is what gets written
  torqued.save_caches(None, est, msg, points, snapshot)
  assert written['key'] == 'LiveTorqueParameters' and written['block']
  assert np.allclose(np.array(list(written['msg'].lateralTorqueParameters.points)), points)
  assert len(bins_written) == (1 if speed_bins else 0)
