"""The camera's CAM_LANEINFO goes from 25 Hz to 2 Hz when it loses the lanes. That's normal and can't make CAN invalid, also
when the comma was plugged in on the highway and saw 25 Hz first."""
import pytest

from opendbc.car import Bus, gen_empty_fingerprint
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR

CAM_LKAS, CAM_LANEINFO = 0x243, 0x440


def _camera(car):
  parser = CarInterface.CarState.get_can_parsers(CarInterface.get_params(car, gen_empty_fingerprint(), [], False, False, False))[Bus.cam]
  for name in ("CAM_LKAS", "CAM_LANEINFO"):
    parser.vl[name]  # what carstate reads is what gets monitored
  return parser


def _run(parser, start, seconds, lane_ms, lkas_ms=60):
  """10 ms steps. Returns how many were invalid, leaving out the first second."""
  invalid = 0
  for ms in range(start, start + seconds * 1000, 10):
    frames = [(addr, bytes(8), 2) for addr, period in ((CAM_LKAS, lkas_ms), (CAM_LANEINFO, lane_ms)) if period and ms % period == 0]
    parser.update([((ms + 1) * 1_000_000, frames)])
    invalid += not parser.can_valid and ms >= 1000
  return invalid


@pytest.mark.parametrize('car', [CAR.MAZDA_3_2014, CAR.MAZDA_CX5_2022])
@pytest.mark.parametrize('first', [40, 500])
def test_rate_change_is_valid(car, first):
  parser = _camera(car)
  assert _run(parser, 0, 30, first) == 0
  assert _run(parser, 30_000, 30, 500) == 0
  assert _run(parser, 60_000, 30, 40) == 0


@pytest.mark.parametrize('lost', [CAM_LKAS, CAM_LANEINFO])
def test_lost_message_is_still_caught(lost):
  parser = _camera(CAR.MAZDA_3_2014)
  assert _run(parser, 0, 30, 40) == 0
  assert _run(parser, 30_000, 10, 0 if lost == CAM_LANEINFO else 40, 0 if lost == CAM_LKAS else 60) > 0
