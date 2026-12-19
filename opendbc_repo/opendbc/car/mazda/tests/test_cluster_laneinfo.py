"""What openpilot sends the cluster in CAM_LANEINFO. On my 2014 Mazda3 the lane lines show if openpilot can steer, and the
hands-on-wheel alert is never sent."""
from types import SimpleNamespace as NS

import pytest

from opendbc.can import CANParser
from opendbc.car import Bus, gen_empty_fingerprint, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.mazda.carcontroller import CarController
from opendbc.car.mazda.fingerprints import FW_VERSIONS
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR, DBC

Ecu = structs.CarParams.Ecu
OLDER_EPS = FW_VERSIONS[CAR.MAZDA_CX5][(Ecu.eps, 0x730, None)][0]
CAM_LANEINFO = 0x440
# what the camera reports: two lines, visible
CAMERA = {"LINE_VISIBLE": 1, "LINE_NOT_VISIBLE": 0, "LANE_LINES": 2, "BIT1": 0, "BIT2": 0, "BIT3": 0, "NO_ERR_BIT": 1, "S1": 0,
          "S1_HBEAM": 0}


def laneinfo(car, lkas_blocked, steer_required=False):
  car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=OLDER_EPS, brand='mazda')]
  controller = CarController(DBC[car], CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False))
  speed = 60 * CV.KPH_TO_MS
  cs = NS(out=structs.CarState(steeringTorque=0., vEgoRaw=speed, vEgo=speed), lkas_rejected=0, lkas_blocked=lkas_blocked,
          steer_startup_hold=False, eps_speed=speed, crz_btns_counter=0, lkas_allowed_speed=True,
          cam_lkas={"BIT_1": 0, "ERR_BIT_1": 0, "ERR_BIT_2": 0}, cam_laneinfo=dict(CAMERA))
  cc = structs.CarControl(latActive=False)
  if steer_required:
    cc.hudControl.visualAlert = structs.CarControl.HUDControl.VisualAlert.steerRequired
  sends = controller.update(cc.as_reader(), cs, 0)[1]  # frame 0 sends the HUD alert
  frame = next((addr, dat, bus) for addr, dat, bus in sends if addr == CAM_LANEINFO)
  parser = CANParser(DBC[car][Bus.pt], [("CAM_LANEINFO", float('nan'))], 0)
  parser.update([(1, [frame])])
  return parser.vl["CAM_LANEINFO"]


@pytest.mark.parametrize('blocked,visible,not_visible,lines', [(False, 1, 0, 2), (True, 0, 1, 1)])
def test_2014_mazda3_lane_lines_follow_the_lkas_block(blocked, visible, not_visible, lines):
  sent = laneinfo(CAR.MAZDA_3_2014, blocked)
  assert (sent["LINE_VISIBLE"], sent["LINE_NOT_VISIBLE"], sent["LANE_LINES"]) == (visible, not_visible, lines)


@pytest.mark.parametrize('car', [CAR.MAZDA_3, CAR.MAZDA_CX5_2022])
def test_other_mazdas_forward_the_camera_lane_lines(car):
  sent = laneinfo(car, lkas_blocked=True)
  assert (sent["LINE_VISIBLE"], sent["LINE_NOT_VISIBLE"], sent["LANE_LINES"]) == (1, 0, 2)


HANDS = ("HANDS_WARN_3_BITS", "HANDS_ON_STEER_WARN", "HANDS_ON_STEER_WARN_2")


def test_2014_mazda3_never_gets_the_hands_on_alert():
  sent = laneinfo(CAR.MAZDA_3_2014, lkas_blocked=False, steer_required=True)
  assert [sent[s] for s in HANDS] == [0, 0, 0]


@pytest.mark.parametrize('car', [CAR.MAZDA_3, CAR.MAZDA_CX5_2022])
def test_other_mazdas_still_get_the_hands_on_alert(car):
  sent = laneinfo(car, lkas_blocked=False, steer_required=True)
  assert [sent[s] for s in HANDS] == [7, 1, 1]
