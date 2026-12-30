"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

From ZoomPilot by Zeph Leggett (opendbc/sunnypilot/car/mazda/angle_mode.py), with the setting passed in as a bool.
"""

from opendbc.car import structs
from opendbc.car.mazda.values import ANGLE_EPS_FW, V6_EPS_FW

# The driver's choice on an angle EPS: steer by angle (default) or by torque, as on stock firmware.
ANGLE_MODE_PARAM = "MazdaEpsAngleMode"


def angle_eps_fitted(CP) -> bool:
  """The EPS reported the angle firmware, so the driver can pick how it steers. carFw keeps what the EPS
  reported whichever way the car is set up."""
  return CP is not None and CP.brand == "mazda" and any(fw.ecu == "eps" and fw.fwVersion in ANGLE_EPS_FW for fw in CP.carFw)


def steers_by_angle(CP) -> bool:
  """This drive's car setup steers by angle: the angle firmware is on the EPS and the driver didn't pick torque."""
  return CP is not None and CP.brand == "mazda" and str(CP.steerControlType) == "angle"


def car_fw_for_params(car_fw: list[structs.CarParams.CarFw], steer_by_angle: bool) -> list[structs.CarParams.CarFw]:
  """The firmware list the car setup is built from. With angle mode off, the angle EPS is set up as the stock
  image it was built from (KSD5+3210X+C+00 is KSD5-3210X-C-00 plus the angle loop). With stock frames it
  behaves exactly like that image, so torque control, its tune and its panda limits are the stock unit's.
  CarParams.carFw keeps what the EPS reported.
  Never so for V6 (V6_EPS_FW): its raised limit table would be used by torque past all of its own checks. It stays set up as the angle
  EPS it is, whose panda mode lets no torque request through, and MazdaFlags.V6_ANGLE_MODE_OFF makes carstate withhold steering."""
  if steer_by_angle:
    return car_fw
  out = []
  for fw in car_fw:
    if fw.ecu == 'eps' and fw.fwVersion in ANGLE_EPS_FW and fw.fwVersion != V6_EPS_FW:
      # card's cached CarParams (every start after the first since boot) hands in readers, which have no copy()
      fw = fw.as_builder() if hasattr(fw, "as_builder") else fw.copy()
      fw.fwVersion = fw.fwVersion.replace(b'+', b'-')
    out.append(fw)
  return out
