"""The steer-to-zero Mazda EPS's low-speed kp scale (ZoomPilot by Zeph Leggett): on whichever kp table runs, leaving the table itself
untouched so saved gain profiles and learning baselines still compare."""
import numpy as np
import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.fingerprints import FW_VERSIONS
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR, CarControllerParams
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.controls.lib.latcontrol_torque import INTERP_SPEEDS, KP_INTERP, LatControlTorque
from openpilot.starpilot.lateral.controller_selection import ControllerMode

Ecu = structs.CarParams.Ecu
CX5_2022_EPS = b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
CX5_2017_EPS = FW_VERSIONS[CAR.MAZDA_CX5][(Ecu.eps, 0x730, None)][0]


def _controller(eps, mode=ControllerMode.STANDARD):
  car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=eps, brand='mazda')]
  cp = CarInterface.get_params(CAR.MAZDA_3_2014, gen_empty_fingerprint(), car_fw, False, False, False).as_reader()
  return LatControlTorque(cp, CarInterface(cp), DT_CTRL, controller_mode=mode)


def _kp(controller, speed):
  controller.pid.speed = speed
  return float(controller.pid.k_p)


@pytest.mark.parametrize('speed, factor', [(1., 0.6), (2., 0.6), (3., 0.4), (5., 0.4 + 0.6 * 2 / 4.5), (7.5, 1.), (20., 1.)])
def test_scale_on_upstream_table(speed, factor):
  controller = _controller(CX5_2022_EPS)
  assert controller.pid.k_p_scale == CarControllerParams.LOW_SPEED_KP_SCALE_LOOKUP
  assert [list(r) for r in controller.pid._k_p] == [list(INTERP_SPEEDS), list(KP_INTERP)]
  assert _kp(controller, speed) == pytest.approx(np.interp(speed, INTERP_SPEEDS, KP_INTERP) * factor)


def test_scale_follows_a_replaced_table():
  controller = _controller(CX5_2022_EPS)
  controller.pid._k_p = [[0.], [1.0]]
  assert _kp(controller, 3.) == pytest.approx(0.4)


def test_no_scale_without_the_eps():
  car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=CX5_2017_EPS, brand='mazda')]
  cp = CarInterface.get_params(CAR.MAZDA_CX5_2022, gen_empty_fingerprint(), car_fw, False, False, False).as_reader()
  controller = LatControlTorque(cp, CarInterface(cp), DT_CTRL, controller_mode=ControllerMode.STANDARD)
  assert controller.pid.k_p_scale is None
