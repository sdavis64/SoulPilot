"""Steer by Angle: only for a Mazda whose EPS answers with one of ZoomPilot's angle firmwares, only while parked."""

from dataclasses import replace
import tempfile
import unittest
from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR
from opendbc.car.mazda.tests.test_steer_to_zero_eps import CX5_2022_EPS
from openpilot.common.params import Params
from openpilot.starpilot.ui.feature_settings_owner import FeatureSettingsOwner
from openpilot.starpilot.ui.feature_settings_state import row_change

ANGLE_V5 = b'KSD5+3210X+C+00'.ljust(24, b'\0')
ANGLE_V6 = b'KSD5+3210X+D+00'.ljust(24, b'\0')


def _params(eps, car=CAR.MAZDA_3_2014):
  car_fw = [structs.CarParams.CarFw(ecu=structs.CarParams.Ecu.eps, address=0x730, fwVersion=eps, brand='mazda')]
  cp = CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False)
  cp.carFw = car_fw
  return cp


def _owner(directory, cp, groups=None):
  groups = groups if groups is not None else {}
  return FeatureSettingsOwner(Params(directory), lambda group: groups.get(group, True),
                              vehicle_fingerprint=lambda: cp.carFingerprint, vehicle_params=lambda: cp)


def _row(owner, parked=True):
  rows = owner.snapshot('vehicle', parked=parked, system_long=False, lateral_context=True, metric=False).rows
  return next((row for row in rows if row.key == 'MazdaEpsAngleMode'), None)


class TestSteerByAngle(unittest.TestCase):
  def test_it_is_on_until_i_turn_it_off(self):
    for eps in (ANGLE_V5, ANGLE_V6):
      with self.subTest(eps=eps), tempfile.TemporaryDirectory() as directory:
        groups = {}
        owner = _owner(directory, _params(eps), groups)
        row = _row(owner)
        self.assertIsNotNone(row)
        self.assertTrue(row.available)
        self.assertEqual(row.value, 'On')
        request = replace(row_change(row), confirmation=True)
        self.assertEqual(request.value, 'Off')
        groups['parked_preferences'] = False
        self.assertFalse(owner.apply(request))
        groups['parked_preferences'] = True
        self.assertTrue(owner.apply(request))
        self.assertEqual(Params(directory).get('MazdaEpsAngleMode'), False)
        self.assertEqual(_row(owner).value, 'Off')

  def test_locked_while_driving(self):
    with tempfile.TemporaryDirectory() as directory:
      self.assertFalse(_row(_owner(directory, _params(ANGLE_V5)), parked=False).available)

  def test_stock_eps_has_no_such_row(self):
    with tempfile.TemporaryDirectory() as directory:
      self.assertIsNone(_row(_owner(directory, _params(CX5_2022_EPS))))

  def test_a_request_for_another_eps_is_refused(self):
    with tempfile.TemporaryDirectory() as directory:
      request = replace(row_change(_row(_owner(directory, _params(ANGLE_V5)))), confirmation=True)
      self.assertFalse(_owner(directory, _params(ANGLE_V6)).apply(request))


if __name__ == "__main__":
  unittest.main()
