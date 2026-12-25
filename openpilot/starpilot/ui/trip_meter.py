"""Distance driven since the car was started.

The comma's own UI runs for the whole drive, so it does the counting and leaves the total in shared memory.
StarPort only reads it, so the miles stay right when Android Auto connects late or reconnects.
"""
import json
import math
import os
import time

PATH = '/dev/shm/starpilot_trip.json'
SAVE_SECONDS = 1.0
MAX_STEP_NS = 1_000_000_000  # a longer gap in the car data isn't counted at the last speed
MAX_BYTES = 256


def read_trip(path=PATH):
  """(drive start, meters) as last saved, or None."""
  try:
    with open(path, 'rb') as source:
      value = json.loads(source.read(MAX_BYTES))
    start, meters = value['start'], float(value['meters'])
  except (OSError, ValueError, TypeError, KeyError):
    return None
  return (start, meters) if type(start) is int and start > 0 and math.isfinite(meters) and meters >= 0 else None


class TripMeter:
  """Adds up the car's speed over one drive."""

  def __init__(self, path=PATH, clock=time.monotonic):
    self.path = path
    self.clock = clock
    self.start = 0
    self.meters = 0.
    self._stamp = 0
    self._saved_at = -math.inf

  def update(self, sm) -> None:
    device = sm['deviceState']
    start = int(device.startedMonoTime) if device.started else 0
    if start <= 0:
      return
    if start != self.start:
      saved = read_trip(self.path)  # the UI restarted during a drive
      self.start, self.meters = start, saved[1] if saved is not None and saved[0] == start else 0.
      self._stamp, self._saved_at = 0, -math.inf
    stamp = int(sm.logMonoTime['carState'])
    if stamp > self._stamp and stamp > start and sm.valid['carState']:
      speed = float(sm['carState'].vEgo)
      if self._stamp and stamp - self._stamp <= MAX_STEP_NS and math.isfinite(speed):
        self.meters += max(0., speed) * (stamp - self._stamp) / 1e9
      self._stamp = stamp
    now = self.clock()
    if now - self._saved_at >= SAVE_SECONDS:
      self._saved_at = now
      self._save()

  def _save(self) -> None:
    temporary = f'{self.path}.{os.getpid()}'
    try:
      with open(temporary, 'w') as target:
        json.dump({'start': self.start, 'meters': round(self.meters, 1)}, target)
      os.replace(temporary, self.path)
    except OSError:
      pass  # nowhere to keep it: StarPort just shows no distance


class TripReader:
  """What StarPort shows: (seconds, meters or None) for this drive, or None while parked."""

  def __init__(self, path=PATH, clock=time.monotonic):
    self.path = path
    self.clock = clock
    self._read_at = -math.inf
    self._trip = None

  def read(self, sm):
    device = sm['deviceState']
    start = int(device.startedMonoTime) if device.started else 0
    if start <= 0:
      return None
    now = self.clock()
    if now - self._read_at >= SAVE_SECONDS:
      self._read_at = now
      self._trip = read_trip(self.path)
    meters = self._trip[1] if self._trip is not None and self._trip[0] == start else None
    return max(0., now - start / 1e9), meters
