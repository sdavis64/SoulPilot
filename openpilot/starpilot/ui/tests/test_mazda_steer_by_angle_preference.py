"""Steer by Angle: greyed out on a Mazda until its EPS answers with one of ZoomPilot's (by Zeph Leggett) angle firmwares, only while parked.
Highway Smoothing: greyed out, and never acting, on a Mazda that steers by angle."""

from dataclasses import replace
import tempfile
from types import SimpleNamespace
import unittest
from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR
from opendbc.car.mazda.tests.test_steer_to_zero_eps import CX5_2022_EPS
from opendbc.car.mazda.angle_mode import car_fw_for_params, steers_by_angle
from opendbc.car.toyota.interface import CarInterface as ToyotaInterface
from opendbc.car.toyota.values import CAR as TOYOTA
from openpilot.common.params import Params
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.controls.lib.highway_correction_gain import KEY, read_gain, turn_off_if_blocked
from openpilot.selfdrive.controls.lib.lateral_controller_factory import create_lateral_controller
from openpilot.starpilot.flm.global_runtime import GlobalRuntime
from openpilot.starpilot.galaxy.setting_descriptions import description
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

  def test_stock_eps_is_greyed_out_and_cannot_be_changed(self):
    with tempfile.TemporaryDirectory() as directory:
      owner = _owner(directory, _params(CX5_2022_EPS))
      row = _row(owner)
      self.assertFalse(row.available)
      self.assertEqual(row.value, 'Off')
      self.assertIn('angle steering firmware', description(row))
      fitted = replace(row_change(_row(_owner(directory, _params(ANGLE_V5)))), confirmation=True)
      for request in (fitted, replace(fitted, capability=None)):
        self.assertFalse(owner.apply(request))
      self.assertIsNone(Params(directory).get('MazdaEpsAngleMode'))

  def test_another_brand_has_no_such_row(self):
    with tempfile.TemporaryDirectory() as directory:
      cp = ToyotaInterface.get_non_essential_params(TOYOTA.TOYOTA_COROLLA_TSS2)
      self.assertIsNone(_row(_owner(directory, cp)))

  def test_only_v6_warns_that_off_means_no_steering(self):
    with tempfile.TemporaryDirectory() as directory:
      self.assertIn('no steering at all', _row(_owner(directory, _params(ANGLE_V6))).reason)
      self.assertIn('Off steers by torque', _row(_owner(directory, _params(ANGLE_V5))).reason)

  def test_a_request_for_another_eps_is_refused(self):
    with tempfile.TemporaryDirectory() as directory:
      request = replace(row_change(_row(_owner(directory, _params(ANGLE_V5)))), confirmation=True)
      self.assertFalse(_owner(directory, _params(ANGLE_V6)).apply(request))


def _smoothing(owner):
  rows = owner.snapshot('torque', parked=True, system_long=False, lateral_context=True, metric=False).rows
  return next(row for row in rows if row.key == KEY)


class TestHighwaySmoothingByAngle(unittest.TestCase):
  def test_greyed_out_and_refused_by_angle(self):
    for eps in (ANGLE_V5, ANGLE_V6):
      with self.subTest(eps=eps), tempfile.TemporaryDirectory() as directory:
        torque_owner = _owner(directory, _params(CX5_2022_EPS))
        request = replace(row_change(_smoothing(torque_owner)), value='50')
        owner = _owner(directory, _params(eps))
        row = _smoothing(owner)
        self.assertFalse(row.available)
        self.assertEqual(row.value, '0')
        self.assertIn('steers by angle', description(row))
        self.assertFalse(owner.apply(replace(request, capability=row.capability, vehicle_fingerprint=row.vehicle_fingerprint)))
        self.assertIsNone(Params(directory).get(KEY))
        self.assertTrue(torque_owner.apply(request))

  def test_left_on_it_turns_itself_off_at_car_start(self):
    with tempfile.TemporaryDirectory() as directory:
      params = Params(directory)
      cp = _params(ANGLE_V5)
      self.assertFalse(turn_off_if_blocked(params, cp))
      params.put(KEY, 1., block=True)
      self.assertEqual(read_gain(params, cp), 1.)
      self.assertTrue(turn_off_if_blocked(params, cp))
      self.assertEqual(params.get(KEY), 10.)
      self.assertFalse(turn_off_if_blocked(params, cp))

  def test_starting_the_car_turns_it_off_only_by_angle(self):
    for eps, saved in ((ANGLE_V5, 10.), (CX5_2022_EPS, 1.)):
      with self.subTest(eps=eps):
        params = Params()
        params.put_bool('OpenpilotEnabledToggle', True, block=True)
        params.put(KEY, 1., block=True)
        interface = CarInterface(_params(eps))
        Car(CI=interface, RI=SimpleNamespace())
        self.assertEqual(params.get(KEY), saved)

  def test_steering_by_torque_keeps_it(self):
    angle_off = CarInterface.get_params(CAR.MAZDA_3_2014, gen_empty_fingerprint(),
                                        car_fw_for_params(_params(ANGLE_V5).carFw, False), False, False, False)
    self.assertFalse(steers_by_angle(angle_off))
    for cp in (_params(CX5_2022_EPS), angle_off):
      with tempfile.TemporaryDirectory() as directory:
        params = Params(directory)
        params.put(KEY, 1., block=True)
        self.assertFalse(turn_off_if_blocked(params, cp))
        self.assertAlmostEqual(read_gain(params, cp), .1)
        self.assertTrue(_smoothing(_owner(directory, cp)).available)

  def test_the_saved_car_setup_reads_the_same(self):
    cp = _params(ANGLE_V5)
    self.assertTrue(steers_by_angle(cp))
    self.assertTrue(steers_by_angle(cp.as_reader()))

  def test_route_tuning_leaves_angle_steering_alone(self):
    cp = _params(ANGLE_V5)
    interface = CarInterface(cp)
    controller = create_lateral_controller(cp.as_reader(), interface, .01, mode='standard', turn_assist=True)
    self.assertIsNone(GlobalRuntime(cp, interface, controller).descriptor)


if __name__ == "__main__":
  unittest.main()
