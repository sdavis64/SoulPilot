"""My 2014 Mazda3 never gets injected CRZ_BTNS presses. Every other Mazda still cancels and resumes like upstream."""
from types import SimpleNamespace as NS

import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.mazda.carcontroller import CarController
from opendbc.car.mazda.fingerprints import FW_VERSIONS
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR, DBC

Ecu = structs.CarParams.Ecu
OLDER_EPS = FW_VERSIONS[CAR.MAZDA_CX5][(Ecu.eps, 0x730, None)][0]
CRZ_BTNS = 0x09D


def _cs():
  speed = 20 * CV.KPH_TO_MS
  out = structs.CarState(steeringTorque=0., vEgoRaw=speed, vEgo=speed)
  return NS(out=out, lkas_rejected=0, lkas_blocked=False, steer_startup_hold=False, eps_speed=speed, crz_btns_counter=0,
            lkas_allowed_speed=True, cam_lkas={"BIT_1": 0, "ERR_BIT_1": 0, "ERR_BIT_2": 0},
            cam_laneinfo=dict.fromkeys(("LINE_VISIBLE", "LINE_NOT_VISIBLE", "LANE_LINES", "BIT1", "BIT2", "BIT3", "NO_ERR_BIT", "S1",
                                        "S1_HBEAM"), 0))


@pytest.mark.parametrize('car,sends', [(CAR.MAZDA_3_2014, False), (CAR.MAZDA_3, True), (CAR.MAZDA_CX5_2022, True)])
@pytest.mark.parametrize('cancel,resume', [(True, False), (False, True)])
def test_cruise_buttons(car, sends, cancel, resume):
  car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=OLDER_EPS, brand='mazda')]
  controller = CarController(DBC[car], CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False))
  cc = structs.CarControl(latActive=False)
  cc.cruiseControl.cancel = cancel
  cc.cruiseControl.resume = resume
  frames = [controller.update(cc.as_reader(), _cs(), 0)[1] for _ in range(20)]
  assert any(addr == CRZ_BTNS for sends_frame in frames for addr, _, _ in sends_frame) == sends
