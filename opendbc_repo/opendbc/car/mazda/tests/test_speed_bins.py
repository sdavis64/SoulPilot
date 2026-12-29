"""The ZoomPilot controller's (by Zeph Leggett) speed-bin seeds (delivered torque) apply only on the steer-to-zero EPS's model steering."""
import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.fingerprints import FW_VERSIONS
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.speed_bins import get_speed_dep_config, get_speed_dep_config_for_car, speed_bins_supported
from opendbc.car.mazda.values import CAR, EPS_ENVELOPE_EXCLUDED

Ecu = structs.CarParams.Ecu
CX5_2022_EPS = b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
CX5_2017_EPS = FW_VERSIONS[CAR.MAZDA_CX5][(Ecu.eps, 0x730, None)][0]


def _params(car, eps=CX5_2022_EPS):
  car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=eps, brand='mazda')]
  return CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False)


def test_tables_are_well_formed():
  for name, entry in get_speed_dep_config().items():
    centers = entry['speed_bp']
    assert len(entry['laf_bp']) == len(centers) == len(entry['friction_bp']), name
    assert all(b > a for a, b in zip(centers, centers[1:], strict=False)), name
    assert min(entry['laf_bp']) > 0 and min(entry['friction_bp']) > 0, name


@pytest.mark.parametrize('car', [c for c in CAR if c not in EPS_ENVELOPE_EXCLUDED])
def test_envelope_cars_take_the_cx5_2022_table(car):
  cfg = get_speed_dep_config_for_car(_params(car))
  assert cfg['speed_bp'] == get_speed_dep_config()['MAZDA_CX5_2022']['speed_bp']
  assert cfg['laf_bp'][0] == pytest.approx(1.56)
  assert cfg['seed_version'] == 4
  assert cfg['min_speed'] == pytest.approx(2.0)


@pytest.mark.parametrize('car,eps', [
  *((c, CX5_2017_EPS) for c in CAR),
  # the AOL platforms stay on the 800-count envelope, where the delivered-torque seeds do not apply
  *((c, CX5_2022_EPS) for c in sorted(EPS_ENVELOPE_EXCLUDED)),
])
def test_no_table_off_the_envelope(car, eps):
  assert not speed_bins_supported(_params(car, eps))


def test_mazda3_2014_starts_from_what_mine_learned():
  cx5, mazda3 = get_speed_dep_config()['MAZDA_CX5_2022'], get_speed_dep_config_for_car(_params(CAR.MAZDA_3_2014))
  learned = {16.4: (2.07, 0.116), 21.0: (2.35, 0.106), 28.0: (2.44, 0.091)}
  for i, speed in enumerate(mazda3['speed_bp']):
    assert (mazda3['laf_bp'][i], mazda3['friction_bp'][i]) == learned.get(speed, (cx5['laf_bp'][i], cx5['friction_bp'][i]))
  # over all speeds, for the Stock controller
  tune = _params(CAR.MAZDA_3_2014).lateralTuning.torque
  assert tune.latAccelFactor == pytest.approx(2.191, abs=2e-3) and tune.friction == pytest.approx(0.1089, abs=2e-4)


@pytest.mark.parametrize('car', [CAR.MAZDA_3, CAR.MAZDA_6, CAR.MAZDA_CX9])
def test_the_others_keep_the_cx5s(car):
  cx5, cfg = get_speed_dep_config()['MAZDA_CX5_2022'], get_speed_dep_config_for_car(_params(car))
  assert cfg['laf_bp'] == cx5['laf_bp'] and cfg['friction_bp'] == cx5['friction_bp']
  assert _params(car).lateralTuning.torque.latAccelFactor == pytest.approx(2.808, abs=1e-3)
