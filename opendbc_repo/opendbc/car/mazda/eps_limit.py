"""The most torque the steer-to-zero EPS delivers at each speed, on the scale of actuators.torque, for the torque bar and the
"Take Control" warning.

By torque, the request goes through the EPS's map first, so the map's plateau is the limit below 40 km/h. By angle (ZoomPilot's
angle firmware, by Zeph Leggett) there is no map and it reaches the EPS's own speed limit: 1.04 at low speed on my car, not 0.93.
From 50 km/h both are 0.52. V6 raises that limit.
"""
from functools import cache

import numpy as np

from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.mazda import eps_model
from opendbc.car.mazda.angle import V6_IMAGES
from opendbc.car.mazda.angle_v6 import applied_limit
from opendbc.car.mazda.values import CarControllerParams, MazdaFlags


@cache
def _angle_lookup(v6: bool) -> tuple[tuple[float, ...], tuple[float, ...]]:
  """(m/s, share of full scale) every 0.5 km/h, the step the EPS reads its speed in."""
  raw = range(601)
  units = [applied_limit(V6_IMAGES[-1], v, True) if v6 else eps_model.limit_units(v / 2) for v in raw]
  return tuple(v / 2 * CV.KPH_TO_MS for v in raw), tuple(u * eps_model.UNITS_TO_COUNTS / CarControllerParams.EPS_DELIVERED_MAX for u in units)


def delivered_torque_limit(CP, v_ego: float) -> float | None:
  """None on any car without this EPS."""
  if CP.brand != 'mazda' or not CP.flags & MazdaFlags.STEER_TO_ZERO_EPS:
    return None
  if CP.flags & MazdaFlags.ANGLE_EPS:
    return float(np.interp(v_ego, *_angle_lookup(bool(CP.flags & MazdaFlags.ANGLE_EPS_V6))))
  return CarControllerParams.eps_torque_limit(v_ego)
