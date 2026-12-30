"""My 2014 Mazda3 never gets injected CRZ_BTNS presses. Every other Mazda still cancels and resumes like upstream."""
from types import SimpleNamespace as NS

import pytest

from opendbc.can import CANPacker, CANParser
from opendbc.car import Bus, gen_empty_fingerprint, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.mazda import mazdacan
from opendbc.car.mazda.carcontroller import CarController
from opendbc.car.mazda.fingerprints import FW_VERSIONS
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.tests.test_steer_to_zero_eps import CX5_2022_EPS
from opendbc.car.mazda.values import CAR, DBC, Buttons, MazdaFlags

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


# Frames from my own steering wheel, one per button
WHEEL = {
  "idle": ("0001ffc400000000", None),
  "cancel": ("0201fbe000000000", "CAN_OFF"),
  "resume": ("0401f7c400000000", "RES"),
  "set plus": ("1001dfe400000000", "SET_P"),
}


@pytest.mark.parametrize('name', WHEEL)
def test_wheel_buttons(name):
  frame, pressed = WHEEL[name]
  parser = CANParser(DBC[CAR.MAZDA_3_2014][Bus.pt], [("CRZ_BTNS", 0)], 0)
  parser.update([(1, [(CRZ_BTNS, bytes.fromhex(frame), 0)])])
  got = parser.vl["CRZ_BTNS"]
  for button in ("CAN_OFF", "RES", "SET_P", "SET_M"):
    assert got[button] == (button == pressed), button
    assert got[button + "_INV"] == (button != pressed), button
  assert got["BIT1"] == got["BIT2"] == got["BIT3"] == 1


def test_cancel_frame_matches_the_wheel():
  """If CANCEL ever gets sent again it has to look exactly like a real press"""
  cp = NS(flags=MazdaFlags.GEN1)
  _, dat, _ = mazdacan.create_button_cmd(CANPacker(DBC[CAR.MAZDA_3_2014][Bus.pt]), cp, 7, Buttons.CANCEL)
  assert bytes(dat).hex() == WHEEL["cancel"][0]


@pytest.mark.parametrize('name,events', [("cancel", [True, False]), ("resume", []), ("set plus", [])])
def test_my_cancel_press_is_a_button_event(name, events):
  """This is what always-on lateral and the EPS warnings look at"""
  car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=CX5_2022_EPS, brand='mazda')]
  cp = CarInterface.get_params(CAR.MAZDA_3_2014, gen_empty_fingerprint(), car_fw, False, False, False)
  cp.alternativeExperience = 32
  ci = CarInterface(cp)
  got = []
  for tick, button in enumerate(("idle", name, "idle"), 1):
    state = ci.update([(tick * 10_000_000, [(CRZ_BTNS, bytes.fromhex(WHEEL[button][0]), 0)])])
    got += [bool(e.pressed) for e in state.buttonEvents if e.type == structs.CarState.ButtonEvent.Type.cancel]
  assert got == events
