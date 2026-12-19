"""SCBS lidar on the 2014-2016 Mazda3 (0x21D CITY_SAFETY, 50 Hz on the powertrain bus, see mazda_2014.dbc).

It's extremely short range (around 12 m), so it's almost useless as a lead sensor. But it detects solid objects much
more reliably than the gen2 FSC that newer Mazdas use for SCBS, and it isn't limited to vehicles. It'll pick up a
concrete wall too. The car has it and the CAN messages are decoded, so it's worth using even with its limits.

It has three channels (left, center, right). Each one gives a 6-bit range and an 8-bit amplitude, and 63 means
nothing is there.

The scale below is a placeholder, NOT a real calibration. I fit it on 2026-12-13 against openpilot's vision lead
(radarState.leadOne.dRel, which is model x - 1.52 m) on route 00001598, segments 0 and 3-5. The binned medians from
12 to 43 counts (3.6-8.9 m, everything I saw while moving) land on 0.175 m/count + 1.4 m. A robust fit on just the
confident leads gave 0.168 m/count + 1.6 m, rms 0.30 m. Under 12 counts the car was stopped with the amplitude maxed
out, so neither fit means much there. This gets replaced once I do the wall calibration (1, 2, 3, 5 m). Distance is
measured from the front of the car, same as dRel.
"""
from typing import NamedTuple

M_PER_COUNT = 0.175  # placeholder, see above
OFFSET_M = 1.4       # placeholder, see above
NO_TARGET = 63
# Every target that matched a vision lead had amplitude >= 20 (5th percentile). Moving targets with no vision lead
# were weak (median 12), probably stuff on the side of the road.
AMPLITUDE_MIN = 16
MESSAGES = {0x21D: "CITY_SAFETY", 0x25D: "SCBS_CONTROL"}
CHANNELS = ("LEFT", "CENTER", "RIGHT")


def distance_m(count: float, amplitude: float) -> float | None:
  """A channel's distance in metres, or None for no target or a return too weak to trust."""
  count = int(count)
  if not 0 <= count < NO_TARGET or amplitude < AMPLITUDE_MIN:
    return None
  return count * M_PER_COUNT + OFFSET_M


class LidarReading(NamedTuple):
  left: float | None    # m, None: no target
  center: float | None
  right: float | None
  blocked: bool         # 0x25D SENSOR_BLOCKED; False when that frame has not been seen
  stamp_ns: int         # boot-clock time of the 0x21D frame

  @property
  def nearest(self) -> float | None:
    seen = [d for d in (self.left, self.center, self.right) if d is not None]
    return None if self.blocked or not seen else min(seen)


def reading(city_safety: dict, scbs: dict | None, stamp_ns: int) -> LidarReading:
  left, center, right = (distance_m(city_safety[f"RANGE_{c}"], city_safety[f"AMPLITUDE_{c}"]) for c in CHANNELS)
  return LidarReading(left, center, right, bool(scbs and scbs["SENSOR_BLOCKED"]), stamp_ns)
