"""Lidar Lead Distance turns on for my 2014 Mazda3 in Galaxy and on the device. It used to need the "vehicle" check,
which is Toyota Auto Hold only, so it was always greyed out."""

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


def _params(car):
  car_fw = [structs.CarParams.CarFw(ecu=structs.CarParams.Ecu.eps, address=0x730, fwVersion=CX5_2022_EPS, brand='mazda')]
  return CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False)


def _row(owner, parked=True):
  rows = owner.snapshot('vehicle', parked=parked, system_long=False, lateral_context=True, metric=False).rows
  return next((row for row in rows if row.key == 'MazdaLidarLead'), None)


class TestMazdaLidarPreference(unittest.TestCase):
  def test_my_2014_mazda3_can_turn_it_on_without_toyota_auto_hold(self):
    with tempfile.TemporaryDirectory() as directory:
      saved = Params(directory)
      cp = _params(CAR.MAZDA_3_2014)
      groups = {'vehicle': False, 'parked_preferences': True}  # what Galaxy and the device give a Mazda
      owner = FeatureSettingsOwner(saved, lambda group: groups.get(group, True),
                                   vehicle_fingerprint=lambda: cp.carFingerprint, vehicle_params=lambda: cp)
      row = _row(owner)
      self.assertIsNotNone(row)
      self.assertTrue(row.available)
      request = replace(row_change(row), confirmation=True)
      groups['parked_preferences'] = False
      self.assertFalse(owner.apply(request))
      self.assertFalse(saved.get_bool('MazdaLidarLead'))
      groups['parked_preferences'] = True
      self.assertTrue(owner.apply(request))
      self.assertTrue(saved.get_bool('MazdaLidarLead'))

  def test_driving_keeps_it_locked(self):
    with tempfile.TemporaryDirectory() as directory:
      cp = _params(CAR.MAZDA_3_2014)
      owner = FeatureSettingsOwner(Params(directory), lambda group: group != 'vehicle',
                                   vehicle_fingerprint=lambda: cp.carFingerprint, vehicle_params=lambda: cp)
      row = _row(owner, parked=False)
      self.assertIsNotNone(row)
      self.assertFalse(row.available)

  def test_mazdas_without_the_lidar_dont_get_the_row(self):
    with tempfile.TemporaryDirectory() as directory:
      cp = _params(CAR.MAZDA_CX5_2022)
      owner = FeatureSettingsOwner(Params(directory), lambda group: True,
                                   vehicle_fingerprint=lambda: cp.carFingerprint, vehicle_params=lambda: cp)
      self.assertIsNone(_row(owner))


if __name__ == "__main__":
  unittest.main()
