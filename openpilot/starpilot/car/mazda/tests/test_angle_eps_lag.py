"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

From ZoomPilot by Zeph Leggett (test_lagd_firmware.py): lagd on an angle EPS starts from the delay of the firmware the EPS names, and
an estimate learnt on one firmware is never restored on another. In SoulPilot steering by angle has a cache of its own.
"""
import pytest

import openpilot.cereal.messaging as messaging
from opendbc.car.mazda import angle
from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.prefix import OpenpilotPrefix
from openpilot.selfdrive.locationd.lagd import LateralLagEstimator, VERSION, checked_lag, retrieve_initial_lag
from openpilot.starpilot.car.mazda.angle_lag import ANGLE_KEY, FIRMWARE_KEY, AngleLag, firmware_tag, lag_cache_key
from openpilot.starpilot.car.mazda.tests.angle_eps_harness import car_state_sp
from openpilot.starpilot.schema_cache import put_cache

ANGLE, TORQUE = car.CarParams.SteerControlType.angle, car.CarParams.SteerControlType.torque
CP_DELAY = 0.33
R5, FD_R5, R8N = (0x0A, 0xF272, 0.33), (0x0A, 0x5F86, 0.33), (0x0C, 0x7D80, 0.20)
UNKNOWN = (0x0C, 0x7D80, 0.0)  # IDENT not yet seen, or a firmware with no number


@pytest.fixture
def params():
  with OpenpilotPrefix(shared_download_cache=True):
    p = Params()
    put = p.put
    p.put = lambda key, val, block=False: put(key, val, block=True)  # what lagd writes in the background, here at once
    yield p


def cp(steer_type=ANGLE, delay=CP_DELAY, name="MAZDA_3_2014"):
  return car.CarParams.new_message(carFingerprint=name, brand="mazda", steerActuatorDelay=delay, steerControlType=steer_type).as_reader()


def eps(fw):
  a = car_state_sp().zoompilot.angleEps
  a.firmwareBuild, a.firmwareCalId, a.steerActuatorDelay = fw
  return a


def message(lag, blocks=28):
  msg = messaging.new_message('lateralDelay')
  msg.lateralDelay.lateralDelayEstimate, msg.lateralDelay.validBlocks, msg.lateralDelay.version = lag, blocks, VERSION
  msg.lateralDelay.status = log.LateralDelay.Status.estimated
  return msg


def drive(params, fw=None, learn=None, **kw):
  """One route as lagd runs it. Returns the starting lag once the firmware is known, whether it is a restored one, and the learner."""
  CP = cp(**kw)
  learner, lag = LateralLagEstimator(CP, 0.05), AngleLag(params, CP, checked_lag)
  for _ in range(3 if fw is not None else 0):  # reported on every carState: acted on once
    lag.update(eps(fw), learner)
  start = (round(float(learner.block_avg.values[0][0]), 4), learner.block_avg.valid_blocks > 0)
  if learn is not None:
    lag.write(message(learn))
  return start, learner


def told(learner):
  return learner.get_msg(True).lateralDelay.lateralDelay


@pytest.mark.parametrize("fw,lag", [(None, 0.53), (UNKNOWN, 0.53), (R5, 0.53), (R8N, 0.40)])
def test_it_starts_from_the_firmwares_own_delay(params, fw, lag):
  start, learner = drive(params, fw)
  assert start == (lag, False) and learner.initial_lag == pytest.approx(lag) and told(learner) == pytest.approx(lag)


def test_every_firmware_that_steers_has_its_delay(params):
  for build, cal in angle.FIRMWARES:
    assert drive(params, (build, cal, angle.STEER_ACTUATOR_DELAY), delay=angle.STEER_ACTUATOR_DELAY)[0] == (0.38, False)


def test_an_estimate_stays_with_its_firmware(params):
  drive(params, R5, learn=0.55)
  assert params.get(FIRMWARE_KEY) == firmware_tag(cp(), *R5) == "MAZDA_3_2014:0a:f272:330"
  assert drive(params, R5)[0] == (0.55, True)
  assert drive(params, R8N, learn=0.31)[0] == (0.40, False)      # flashed: not restored, and the new one replaces it
  assert drive(params, R8N)[0] == (0.31, True)
  assert drive(params, R5)[0] == (0.53, False)                   # and back
  drive(params, R5, learn=0.5)
  assert drive(params, FD_R5)[0] == (0.53, False)                # another calibration with the same delay
  assert drive(params, R5, name="MAZDA_CX5_2022")[0] == (0.53, False)


def test_another_delay_for_the_same_firmware_starts_again(params):
  old, new = (0x13, 0xFA90, 0.40), (0x13, 0xFA90, 0.18)
  drive(params, old, learn=0.62)
  assert drive(params, old)[0] == (0.62, True)
  assert drive(params, new, learn=0.4)[0] == (0.38, False) and drive(params, new)[0] == (0.4, True)


def test_a_drive_that_never_saw_the_firmware_writes_nothing(params):
  drive(params, R8N, learn=0.31)
  drive(params, None, learn=0.6)
  drive(params, UNKNOWN, learn=0.6)
  assert drive(params, R8N)[0] == (0.31, True)


def test_a_change_mid_drive(params):
  learner, lag = LateralLagEstimator(cp(), 0.05), AngleLag(params, cp(), checked_lag)
  for fw, start in ((R5, 0.53), (UNKNOWN, 0.53), (R8N, 0.40)):   # a permanent fault clears the delay: the last stands
    lag.update(eps(fw), learner)
    assert learner.initial_lag == pytest.approx(start)


def test_a_broken_cache_is_not_used(params):
  drive(params, R8N, learn=0.31)
  bad = message(0.31)
  bad.lateralDelay.version = VERSION + 1
  put_cache(params, ANGLE_KEY, bad)
  assert drive(params, R8N)[0] == (0.40, False)


def test_steering_by_torque_keeps_its_own(params):
  assert lag_cache_key(cp(TORQUE)) == "LiveDelay" and lag_cache_key(cp()) == ANGLE_KEY and lag_cache_key(None) == "LiveDelay"
  other = car.CarParams.new_message(brand="nissan", steerControlType=ANGLE).as_reader()
  assert lag_cache_key(other) == "LiveDelay"
  put_cache(params, "CarParamsPrevRoute", cp(TORQUE))
  put_cache(params, "LiveDelay", message(0.3))
  drive(params, R8N, learn=0.25)
  assert retrieve_initial_lag(params, cp(TORQUE)) == (pytest.approx(0.3), 28) and drive(params, R8N)[0] == (0.25, True)
