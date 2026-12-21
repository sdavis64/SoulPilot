"""My 2014 Mazda3 with the 2022 CX-5 EPS gets the AOL settings and alternative experience, and pandad's
native check takes its EPS-envelope param, only for that car."""
from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR
from opendbc.car.mazda.tests.test_steer_to_zero_eps import CX5_2017_EPS, CX5_2022_EPS
from openpilot.starpilot.car.mazda import aol

MAZDA = int(structs.CarParams.SafetyModel.mazda)


def _params(car, eps, experience=0):
  car_fw = [structs.CarParams.CarFw(ecu=structs.CarParams.Ecu.eps, address=0x730, fwVersion=eps, brand='mazda')]
  cp = CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False)
  cp.fingerprintSource = structs.CarParams.FingerprintSource.fixed
  cp.alternativeExperience = experience
  return cp


def test_policy_admits_my_2014_mazda3():
  policy = aol.policy_for(_params(CAR.MAZDA_3_2014, CX5_2022_EPS))
  assert policy.settings_supported and policy.runtime_supported
  assert policy.alternative_experience_addition == 32


def test_policy_leaves_out_a_2014_without_the_steer_to_zero_eps():
  policy = aol.policy_for(_params(CAR.MAZDA_3_2014, CX5_2017_EPS))
  assert not policy.settings_supported
  assert policy.alternative_experience_addition == 0


def test_native_param_matches_the_car():
  mine = _params(CAR.MAZDA_3_2014, CX5_2022_EPS, experience=32)
  assert aol.native_accepts_cp(mine, MAZDA, 2)
  assert not aol.native_accepts_cp(mine, MAZDA, 0)
  cx5 = _params(CAR.MAZDA_CX5_2022, CX5_2022_EPS, experience=32)
  cx5.fingerprintSource = structs.CarParams.FingerprintSource.fw
  assert aol.native_accepts_cp(cx5, MAZDA, 0)
  assert not aol.native_accepts_cp(cx5, MAZDA, 2)
  assert not aol.native_profile_supported(MAZDA, 3)
