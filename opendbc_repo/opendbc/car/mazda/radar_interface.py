"""Feeds the SCBS lidar's center channel to radard as one short-range radar track (2014-2016 Mazda3,
mazda_2014.dbc), so radard can use its distance for the lead it matches up with the vision model.

This stays off unless CarParams says there's a radar. The "Lidar Lead Distance" vehicle setting (MazdaLidarLead, off
by default) is what clears radarUnavailable on MAZDA_3_2014. Distances use the placeholder scale in lidar.py.
"""
from collections import deque

import numpy as np

from opendbc.can import CANParser
from opendbc.car import Bus, structs
from opendbc.car.interfaces import RadarInterfaceBase
from opendbc.car.mazda import lidar
from opendbc.car.mazda.values import CAR, DBC

LIDAR_CARS = frozenset({CAR.MAZDA_3_2014})
# A target has to stick around this many 0x21D frames (50 Hz) before radard gets it.
PERSIST_FRAMES = 10
# If it jumps this much between frames it's a different object, so start a new track.
JUMP_M = 1.5
# Range rate is the slope over this many frames (0.5 s), since each count is a 0.175 m step.
RATE_FRAMES = 25
# If 0x21D goes quiet this long, drop the track instead of holding an old one.
MAX_AGE_NS = 200_000_000


def lidar_available(CP) -> bool:
  return CP.carFingerprint in LIDAR_CARS and not CP.radarUnavailable


class RadarInterface(RadarInterfaceBase):
  def __init__(self, CP):
    super().__init__(CP)
    self.enabled = lidar_available(CP)
    # Unmonitored on purpose: a missing or blocked lidar just means no track, it should never fault the radar
    self.rcp = CANParser(DBC[CP.carFingerprint][Bus.pt], [(name, float('nan')) for name in lidar.MESSAGES.values()], 0) \
      if self.enabled else None
    self.last_stamp = 0
    self.persist = 0
    self.samples: deque[tuple[float, float]] = deque(maxlen=RATE_FRAMES)
    self.track_id_current = -1
    self.latest_packet_ns = 0

  def _sample(self) -> None:
    stamp = self.rcp.ts_nanos["CITY_SAFETY"]["RANGE_CENTER"]
    if stamp <= 0 or stamp == self.last_stamp:
      return
    self.last_stamp = stamp
    blocked = self.rcp.ts_nanos["SCBS_CONTROL"]["SENSOR_BLOCKED"] > 0 and bool(self.rcp.vl["SCBS_CONTROL"]["SENSOR_BLOCKED"])
    msg = self.rcp.vl["CITY_SAFETY"]
    d = None if blocked else lidar.distance_m(msg["RANGE_CENTER"], msg["AMPLITUDE_CENTER"])
    if d is None:
      self.persist = 0
      self.samples.clear()
      return
    if self.samples and abs(d - self.samples[-1][1]) > JUMP_M:
      self.persist = 0
      self.samples.clear()
    if self.persist == 0:
      self.track_id_current = self.track_id
      self.track_id += 1
    self.persist += 1
    self.samples.append((stamp * 1e-9, d))

  def _range_rate(self) -> float:
    if len(self.samples) < 5:
      return 0.0
    t, d = np.array(self.samples).T
    return float(np.polyfit(t - t[-1], d, 1)[0])

  def update(self, can_packets):
    if not self.enabled:
      return super().update(None)
    self.rcp.update(can_packets)
    if can_packets:
      self.latest_packet_ns = max(self.latest_packet_ns, max(stamp for stamp, _ in can_packets))
    self._sample()
    self.frame += 1
    if self.frame % 5:  # 20 Hz, like the base
      return None

    ret = structs.RadarData()
    fresh = bool(self.samples) and self.latest_packet_ns - self.last_stamp <= MAX_AGE_NS
    if fresh and self.persist >= PERSIST_FRAMES:
      pt = structs.RadarData.RadarPoint()
      pt.trackId = self.track_id_current
      pt.dRel = self.samples[-1][1]
      pt.yRel = 0.0  # the center channel: straight ahead
      pt.vRel = self._range_rate()
      ret.points = [pt]
    return ret
