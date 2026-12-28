"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

The car's side of the bus for the angle EPS tests, cut down from ZoomPilot's test_mazda_golden_tx.py and conftest.py to
what SoulPilot's carstate reads (no radar race, no radar teardown), and the interface the tests drive.
"""
from opendbc.can import CANPacker
from opendbc.car import DT_CTRL, gen_empty_fingerprint, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.tests.eps_sim import EpsModel

DBC_NAME = "mazda_2017"
Ecu = structs.CarParams.Ecu
P, D = 1, 4  # GEAR
IDLE_LANEINFO = bytes.fromhex("4201000000001040")  # a settled camera
LANE_KEEP_OFF_LANEINFO = bytes.fromhex("4200000000001040")  # the car's own lane keep switched off: LANE_LINES 0

PT_PERIODS = {"ENGINE_DATA": 1, "PEDALS": 1, "STEER_TORQUE": 1, "WHEEL_SPEEDS": 2, "STEER": 2, "STEER_RATE": 2,
              "CRZ_EVENTS": 2, "GEAR": 5, "BLINK_INFO": 10, "BSM": 10, "SEATBELT": 10, "DOORS": 10, "CRZ_BTNS": 10,
              "CRZ_CTRL": 2}
CAM_PERIODS = {"CAM_LKAS": 2}
CAM_LANEINFO_PERIOD = 20


def eps_fw(version: bytes) -> list[structs.CarParams.CarFw]:
  fw = structs.CarParams.CarFw()
  fw.ecu = Ecu.eps
  fw.address = 0x730
  fw.fwVersion = version
  fw.brand = 'mazda'
  return [fw]


class SimCar:
  """What carstate parses, at the car's own rates. The EPS applies the torque the panda let through as its firmware
  does (eps_sim.EpsModel)."""

  def __init__(self):
    self.packer = CANPacker(DBC_NAME)
    self.state = dict(v=0., gear=P, brake=True, gas=0, driver_torque=0, armed=False, active=False, crz_speed=0.,
                      laneinfo=IDLE_LANEINFO, lkas_block=False, lkas_track=False, lane_keep=True)
    self.frame = 0
    self.eps_request = 0
    self.eps = EpsModel()
    self.eps_effective = 0.
    self.btn_counter = 0

  def can(self):
    s, f = self.state, self.frame
    kph = s["v"] * CV.MS_TO_KPH
    signals = {
      "ENGINE_DATA": {"SPEED": kph, "PEDAL_GAS": s["gas"]},
      "PEDALS": {"ACC_OFF": s["armed"], "ACC_ACTIVE": s["active"], "BRAKE_ON": s["brake"], "STANDSTILL": kph <= 0.1},
      "STEER_TORQUE": {"STEER_TORQUE_SENSOR": s["driver_torque"]},
      "WHEEL_SPEEDS": {w: kph for w in ("FL", "FR", "RL", "RR")},
      "STEER": {"STEER_ANGLE": 0.},
      "STEER_RATE": {"LKAS_REQUEST": self.eps_request, "LKAS_EFFECTIVE": 0 if s["lkas_block"] else self.eps_effective,
                     "LKAS_BLOCK": s["lkas_block"], "LKAS_TRACK_STATE": s["lkas_track"]},
      "CRZ_EVENTS": {"CRZ_SPEED": s["crz_speed"]},
      "GEAR": {"GEAR": s["gear"]},
      "BLINK_INFO": {}, "BSM": {}, "DOORS": {},
      "SEATBELT": {"DRIVER_SEATBELT": 1},
      "CRZ_BTNS": {"CTR": self.btn_counter},
      "CRZ_CTRL": {"CRZ_AVAILABLE": s["armed"] or s["active"], "CRZ_ACTIVE": s["active"]},
      "CAM_LKAS": {"CTR": f // 2 % 16, "BIT_1": 1},
    }
    periods = [(PT_PERIODS, 0), (CAM_PERIODS, 2)]
    msgs = [self.packer.make_can_msg(name, bus, signals[name]) for table, bus in periods for name, period in table.items() if f % period == 0]
    if f % PT_PERIODS["CRZ_BTNS"] == 0:
      self.btn_counter = (self.btn_counter + 1) % 16
    if f % CAM_LANEINFO_PERIOD == 0:
      msgs.append((0x440, s["laneinfo"] if s["lane_keep"] else LANE_KEEP_OFF_LANEINFO, 2))
    return msgs

  def react(self, sends, allowed):
    self.frame += 1
    self.eps_request = 0  # a refused frame never reaches the EPS
    for (addr, dat, bus), ok in zip(sends, allowed, strict=True):
      if ok and bus == 0 and addr == 0x243:
        self.eps_request = (((dat[0] & 0x0f) << 8) | dat[1]) - 2048
    self.eps_effective = self.eps.step(self.eps_request, self.state["v"] * CV.MS_TO_KPH, not self.state["lkas_block"], DT_CTRL)


def stack_interface(candidate, car_fw=None) -> CarInterface:
  CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), car_fw or [], alpha_long=False, is_release=False, docs=False)
  CP.carFw = car_fw or []  # as get_car sets it
  return CarInterface(CP)
