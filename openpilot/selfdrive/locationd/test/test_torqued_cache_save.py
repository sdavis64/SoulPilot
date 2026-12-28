"""torqued builds and writes its caches off the real-time loop, from snapshots taken on it."""
import numpy as np
import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR
from openpilot.common.params import Params
from openpilot.common.prefix import OpenpilotPrefix
from openpilot.selfdrive.locationd import speed_bin_learner, torqued
from openpilot.selfdrive.locationd.torqued import TorqueEstimator
from openpilot.starpilot.schema_cache import get_cache, put_cache

CX5_2022_EPS = b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00'


def _cp(eps=CX5_2022_EPS):
  car_fw = [structs.CarParams.CarFw(ecu=structs.CarParams.Ecu.eps, address=0x730, fwVersion=eps, brand='mazda')]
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
  monkeypatch.setattr(torqued, 'put_cache', lambda params, key, msg, block=False: written.update({key: (msg, block)}))
  monkeypatch.setattr(est, 'write_speed_bins_cache', bins_written.append)
  msg = est.get_msg()
  points = est.filtered_points.get_points()[:, [0, 2]]
  snapshot = est.speed_bins_snapshot() if est.speed_binned else None
  est.filtered_points.add_point(0.1, 0.2)  # the loop keeps learning while the save runs; the snapshot is what gets written
  torqued.save_caches(None, est, msg, points, snapshot)
  msg, block = written['LiveTorqueParameters']
  assert block and np.allclose(np.array(list(msg.lateralTorqueParameters.points)), points)
  assert written['LiveTorqueCarParams'] == (est.CP, True)
  assert len(bins_written) == (1 if speed_bins else 0)


ANGLE_EPS = [b'KSD5+3210X+C+00'.ljust(24, b'\0'), b'KSD5+3210X+D+00'.ljust(24, b'\0')]


@pytest.mark.parametrize('eps', ANGLE_EPS)
@pytest.mark.parametrize('speed_bins', [False, True])
def test_a_drive_steered_by_angle_keeps_what_torque_learned(monkeypatch, eps, speed_bins):
  """The Mazda angle EPS steers by torque again with Steer by Angle off, or with the stock firmware back on."""
  monkeypatch.setattr(torqued, 'get_cache', get_cache)
  torque_cp, angle_cp = _cp(), _cp(eps)
  assert torqued.writes_cache(torque_cp) and not torqued.writes_cache(angle_cp)
  with OpenpilotPrefix(shared_download_cache=True):
    params = Params()
    est = TorqueEstimator(torque_cp, speed_bins=speed_bins)
    for steer in np.linspace(-0.4, 0.4, 50):
      est.filtered_points.add_point(float(steer), float(steer) * 2)
      est.add_speed_bin_point(float(steer), float(steer) * 2, 25.)
    torqued.save_caches(params, est, est.get_msg(), est.filtered_points.get_points()[:, [0, 2]], est.speed_bins_snapshot() if est.speed_binned else None)
    before = params.get('LiveTorqueParameters')

    put_cache(params, 'CarParamsPrevRoute', torque_cp, block=True)
    angle = TorqueEstimator(angle_cp, speed_bins=False)
    assert len(angle.filtered_points) == 0 and not angle.use_params
    put_cache(params, 'CarParamsPrevRoute', angle_cp, block=True)

    assert params.get('LiveTorqueParameters') == before, 'reading it on the angle drive does not clear it'
    again = TorqueEstimator(torque_cp, speed_bins=speed_bins)
    assert len(again.filtered_points) == len(est.filtered_points) > 0
    if speed_bins:
      points = [sum(len(v) for k, v in e.speed_bins_snapshot().items() if k.startswith('points_')) for e in (est, again)]
      assert points[0] == points[1] > 0


def test_a_cache_from_before_the_car_params_were_kept_beside_it(monkeypatch):
  seen = []
  monkeypatch.setattr(torqued, 'get_cache', lambda params, key: seen.append(key) or (b'prev' if key == 'CarParamsPrevRoute' else None))
  assert torqued.cache_car_params(None, _cp()) == b'prev' and seen == ['LiveTorqueCarParams', 'CarParamsPrevRoute']
  del seen[:]
  assert torqued.cache_car_params(None, structs.CarParams(brand='toyota')) == b'prev' and seen == ['CarParamsPrevRoute']
  assert torqued.writes_cache(structs.CarParams(brand='tesla', steerControlType='angle')), 'other brands are as they were'
