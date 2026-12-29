"""What the steer-to-zero EPS can deliver at each speed, by torque, by angle, and by angle on V6."""
import numpy as np
import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda import angle_v6, eps_model
from opendbc.car.mazda.angle import V6_IMAGES
from opendbc.car.mazda.eps_limit import delivered_torque_limit
from opendbc.car.mazda.fingerprints import FW_VERSIONS
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR, CarControllerParams

Ecu = structs.CarParams.Ecu
STOCK, V52, V6 = (b'KSD5' + v + b'\0' * 9 for v in (b'-3210X-C-00', b'+3210X+C+00', b'+3210X+D+00'))
SPEEDS = np.arange(0., 45., 0.25)


def params(fw, car=CAR.MAZDA_3_2014):
  return CarInterface.get_params(car, gen_empty_fingerprint(), [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=fw)], False, False, False)


def limit(CP):
  return np.array([delivered_torque_limit(CP, v) for v in SPEEDS])


def test_by_torque_it_is_the_controllers_own_limit():
  assert limit(params(STOCK)) == pytest.approx([CarControllerParams.eps_torque_limit(v) for v in SPEEDS])


def test_by_angle_it_is_the_firmwares_speed_limit():
  got, by_torque = limit(params(V52)), limit(params(STOCK))
  assert got == pytest.approx([eps_model.limit_units(v * 3.6) * eps_model.UNITS_TO_COUNTS / 1200 for v in SPEEDS], abs=2e-3)
  assert got[0] == pytest.approx(1244 / 1200, abs=1e-3)  # my car reached 1240 on the driveway
  assert np.all(got >= by_torque - 1e-6) and got[SPEEDS > 14.] == pytest.approx(by_torque[SPEEDS > 14.], abs=1e-6)


def test_the_stock_image_agrees_with_the_angle_firmwares_own_table():
  for raw in range(601):
    table = min(angle_v6.applied_limit("K-S0", raw, False), 1724)
    assert abs(eps_model.limit_units(raw / 2) - table) <= 2, raw


def test_v6_is_raised():
  got, stock = limit(params(V6)), limit(params(V52))
  assert np.all(got >= stock - 2e-3) and np.interp(14., SPEEDS, got) > 1.3 * np.interp(14., SPEEDS, stock)
  assert got[40] == pytest.approx(angle_v6.applied_limit(V6_IMAGES[-1], 72, True) * eps_model.UNITS_TO_COUNTS / 1200, abs=1e-3)


def test_none_without_this_eps():
  assert delivered_torque_limit(params(FW_VERSIONS[CAR.MAZDA_CX5][(Ecu.eps, 0x730, None)][0]), 20.) is None
  assert delivered_torque_limit(structs.CarParams(brand='toyota'), 20.) is None
