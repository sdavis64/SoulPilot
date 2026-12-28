"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

A parked Mazda as its raw main-bus frames show it, for epsflashd, whose page closes when the car leaves park.

From ZoomPilot by Zeph Leggett (sunnypilot/system/race_probe/car.py), without what only its radar race test needs.
"""
ENGINE_DATA, GEAR = 0x202, 0x228
GEAR_PARK = 1
LIVE_S = 0.5                            # a frame older than this is gone


class Car:
  """What the page needs of the car, from raw frames on the main bus."""

  def __init__(self, live_s: float = LIVE_S):
    self.live_s = live_s
    self.seen: dict[int, float] = {}
    self.rpm = 0.0
    self.speed = 0.0
    self.gear = 0

  def update(self, t: float, addr: int, dat: bytes) -> None:
    if len(dat) != 8:
      return
    self.seen[addr] = t
    if addr == ENGINE_DATA:
      self.rpm = ((dat[0] << 8) | dat[1]) * 0.25
      self.speed = ((dat[2] << 8) | dat[3]) * 0.01
    elif addr == GEAR:
      self.gear = dat[0] & 0x07

  def live(self, addr: int, now: float) -> bool:
    return now - self.seen.get(addr, -1e9) < self.live_s

  def driving(self, now: float) -> bool:
    """Out of park or rolling: the page closes, so the device goes onroad."""
    return (self.live(GEAR, now) and self.gear != GEAR_PARK) or (self.live(ENGINE_DATA, now) and self.speed > 0.0)
