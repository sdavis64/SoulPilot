"""Stock AOL on my 2014 Mazda3 with the 2022 CX-5 EPS. It runs with only the EPS envelope in the safety param, and
the car is picked by hand, so a fixed fingerprint has to count there. Nothing changes for the CX-5/CX-9."""
import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.stock_aol import qualified, safety_param
from opendbc.car.mazda.values import CAR, MazdaSafetyFlags
from opendbc.car.mazda.tests.test_steer_to_zero_eps import CX5_2017_EPS, CX5_2022_EPS

Ecu = structs.CarParams.Ecu
FIXED = structs.CarParams.FingerprintSource.fixed
FW = structs.CarParams.FingerprintSource.fw


def _params(car, eps, source=FIXED, experience=32):
  car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=eps, brand='mazda')]
  cp = CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False)
  cp.fingerprintSource = source
  cp.alternativeExperience = experience
  return cp


@pytest.mark.parametrize('source', [FIXED, FW])
def test_my_2014_mazda3_runs_aol_with_the_eps_envelope(source):
  cp = _params(CAR.MAZDA_3_2014, CX5_2022_EPS, source)
  assert cp.safetyConfigs[0].safetyParam == int(MazdaSafetyFlags.EPS_HW)
  assert safety_param(cp) == int(MazdaSafetyFlags.EPS_HW)
  assert qualified(cp, marked_only=True)
  assert qualified(_params(CAR.MAZDA_3_2014, CX5_2022_EPS, source, experience=0))


def test_2014_mazda3_without_the_steer_to_zero_eps_stays_out():
  cp = _params(CAR.MAZDA_3_2014, CX5_2017_EPS)
  assert safety_param(cp) is None
  assert not qualified(cp)


def test_2014_mazda3_needs_exactly_the_eps_envelope_param():
  cp = _params(CAR.MAZDA_3_2014, CX5_2022_EPS)
  for param in (0, 3, 6):
    cp.safetyConfigs[0].safetyParam = param
    assert not qualified(cp)


@pytest.mark.parametrize('car', [CAR.MAZDA_CX5, CAR.MAZDA_CX5_2022, CAR.MAZDA_CX9_2021])
def test_cx5_and_cx9_keep_param_zero_and_a_real_fingerprint(car):
  cp = _params(car, CX5_2017_EPS if car == CAR.MAZDA_CX5 else CX5_2022_EPS, FW)
  assert cp.safetyConfigs[0].safetyParam == 0
  assert qualified(cp, marked_only=True)
  cp.fingerprintSource = FIXED
  assert not qualified(cp)


@pytest.mark.parametrize('car', [CAR.MAZDA_3, CAR.MAZDA_6, CAR.MAZDA_CX9])
def test_other_platforms_stay_out_even_with_the_steer_to_zero_eps(car):
  assert not qualified(_params(car, CX5_2022_EPS, FW))
