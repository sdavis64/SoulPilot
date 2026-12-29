"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

From ZoomPilot by Zeph Leggett (test_angle_saturation.py and test_angle_standby_saturation.py): "Turn Exceeds Steering Limit" on the
angle EPS. LatControlAngle compares the measured angle with the plan (over 2.5 deg for steerLimitTimer), since the EPS's own assist
ceiling is what holds the wheel back and carOutput never shows that. Out of DRIVE the timer starts over.
"""
import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.mazda.eps_limit import delivered_torque_limit
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR
from opendbc.car.vehicle_model import VehicleModel
from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.controls.lib.latcontrol_angle import LatControlAngle
from openpilot.starpilot.car.mazda.angle_eps import steer_limit
from openpilot.starpilot.car.mazda.tests.angle_eps_harness import car_state_sp


@pytest.fixture(params=[(CAR.MAZDA_3_2014, b'C'), (CAR.MAZDA_3_2014, b'D'), (CAR.MAZDA_CX5_2022, b'C')])
def built(request):
  model, letter = request.param
  fw = [structs.CarParams.CarFw(ecu="eps", fwVersion=b'KSD5+3210X+' + letter + b'+00' + b'\0' * 9, address=0x730)]
  CP = CarInterface.get_params(model, gen_empty_fingerprint(), fw, False, False, False)
  assert CP.steerControlType == structs.CarParams.SteerControlType.angle
  return CP, LatControlAngle(CP, None, DT_CTRL)


def run(lac, CP, measured_deg, frames=200):
  """The plan asks for straight ahead (curvature 0) at 20 m/s; the wheel is at measured_deg."""
  CS = car.CarState.new_message(vEgo=20., steeringAngleDeg=measured_deg, steeringPressed=False)
  VM, params = VehicleModel(CP), log.VehicleParameters.new_message()
  for _ in range(frames):
    lac_log = lac.update(True, CS, VM, params, False, 0., False, 0.2)[2]
  return lac_log.saturated


def test_the_measured_angle_counts_after_the_limit_timer(built):
  CP, lac = built
  assert not lac.use_steer_limited_by_safety and not run(lac, CP, 2.)
  assert not run(lac, CP, 10., frames=round(CP.steerLimitTimer / DT_CTRL) - 1)
  assert run(lac, CP, 10., frames=2)


def frames(CP, lac, cause, seconds=1.5):
  """Each frame as controlsd runs it: LaC.update with the wheel 5 deg off the plan, then the flag from the same 5 deg."""
  eps, sat, limited = car_state_sp().zoompilot.angleEps, False, False
  eps.cause = cause
  for _ in range(round(seconds / DT_CTRL)):
    sat = run(lac, CP, 5., frames=1) or sat
    limited = steer_limit(lac, eps, True)
  return sat, limited


@pytest.mark.parametrize("cause", ["noTelemetry", "callGap", "notRunning", "epsFault", "buildOld"])
def test_none_while_the_eps_is_not_steered(built, cause):
  assert frames(*built, cause) == (False, False)


def test_held_off_the_plan_in_drive(built):
  assert frames(*built, "none") == (True, True)


def test_back_in_drive_the_timer_starts_from_zero(built):
  frames(*built, "noTelemetry", seconds=3.)
  assert not frames(*built, "none", seconds=built[0].steerLimitTimer - 0.05)[0]


def at_share(CP, lac, share, *, cause="none", wheel=1., pressed=False, active=True, seconds=1.5, v_ego=28.):
  """As frames, with the wheel inside the 2.5 deg rule and the EPS delivering this share of what it can at the speed."""
  eps = car_state_sp().zoompilot.angleEps
  eps.cause = cause
  CS = car.CarState.new_message(vEgo=v_ego, steeringAngleDeg=wheel, steeringPressed=pressed)
  VM, params, sat = VehicleModel(CP), log.VehicleParameters.new_message(), False
  for _ in range(round(seconds / DT_CTRL)):
    sat = lac.update(active, CS, VM, params, False, 0., False, 0.2)[2].saturated or sat
    steer_limit(lac, eps, False, CP, share * delivered_torque_limit(CP, v_ego), v_ego)
  return sat


@pytest.mark.parametrize("v_ego", [8., 12., 14., 28., 36.])
@pytest.mark.parametrize("side", [-1, 1])
def test_delivering_all_it_can_is_the_limit(built, v_ego, side):
  assert at_share(*built, side, v_ego=v_ego)


def test_less_than_that_is_not(built):
  assert not at_share(*built, 0.95)


def test_all_it_can_needs_the_limit_timer(built):
  assert not at_share(*built, 1., seconds=built[0].steerLimitTimer - 0.02)


@pytest.mark.parametrize("kw", [{"pressed": True}, {"active": False}, {"cause": "epsFault"}])
def test_all_it_can_is_not_the_limit_with(built, kw):
  assert not at_share(*built, 1., **kw)


def test_the_limit_ends_with_the_torque(built):
  at_share(*built, 1.)
  at_share(*built, 0.3, seconds=1.)
  assert not at_share(*built, 0.3)
