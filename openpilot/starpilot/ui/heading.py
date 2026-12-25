"""Which way the car is pointing.

GPS says where north is, but only while the car is moving. The gyro follows turns in between: at a crawl, in reverse, in a
tunnel or a garage. The comma's own UI tracks the whole drive and saves the heading when the car stops, so the compass is
right on the next start before GPS connects. StarPort starts from what that UI saved, then tracks on its own.
"""
import json
import math
import os
import time

PATH = '/dev/shm/starpilot_heading.json'
SAVE_SECONDS = 1.0
GPS_SECONDS = .2
MAX_BYTES = 256

MIN_GPS_SPEED = 1.5  # m/s; below this GPS heading is noise
MIN_GPS_SPEED_GYRO = 3.0  # with the gyro there's no need to use the poor ones just above it
GPS_RATE = 3.0  # 1/s, how fast the compass slides to the GPS heading
GPS_RATE_GYRO = .5  # GPS runs late in a turn, so it only trims the gyro
FAR_OFF = 45.  # degrees; the saved heading was wrong, so go to GPS at the faster rate

MAX_STEP_NS = 500_000_000  # a longer gap in the turn rate isn't counted
GYRO_AGE_NS = 1_000_000_000
STILL_SPEED = .1  # m/s
# The turn rate is never quite zero. Mine reads .04 degrees a second at a stop, which adds up to 40 in 17 minutes, so it's
# measured whenever the car stands still.
DRIFT_SECONDS = 10.
MAX_DRIFT = .3  # degrees a second


def turn(start, end) -> float:
  """Degrees from one heading to another, the short way around."""
  return (end - start + 540) % 360 - 180


def disk_path():
  from openpilot.starpilot.storage import starpilot_storage_root
  return starpilot_storage_root() / 'heading.json'


def read_heading(path):
  """(drive start, heading, drift) as last saved, or None."""
  try:
    with open(path, 'rb') as source:
      value = json.loads(source.read(MAX_BYTES))
    start, heading, drift = value['start'], float(value['heading']), float(value['drift'])
  except (OSError, ValueError, TypeError, KeyError):
    return None
  good = type(start) is int and start > 0 and 0 <= heading <= 360 and abs(drift) <= MAX_DRIFT
  return (start, heading % 360, drift) if good else None


def save_heading(path, start, heading, drift) -> None:
  temporary = f'{path}.{os.getpid()}'
  try:
    with open(temporary, 'w') as target:
      json.dump({'start': start, 'heading': round(heading, 1), 'drift': round(drift, 4)}, target)
    os.replace(temporary, path)
  except OSError:
    pass  # nowhere to keep it: the compass waits for GPS


class HeadingTracker:
  """GPS heading, carried through turns and gaps by the gyro."""

  def __init__(self, clock=time.monotonic, clock_ns=time.monotonic_ns):
    self.clock = clock
    self.clock_ns = clock_ns
    self.location = None
    self.reset()

  def reset(self, heading=None, drift=0.) -> None:
    self.heading = heading  # degrees, 0 is north
    self.drift = drift
    self.still = False
    self._left = 0.  # what GPS still wants to add
    self._pose_stamp = self._fix_stamp = 0
    self._gps_at = self._updated_at = -math.inf

  def update(self, sm) -> float | None:
    now, now_ns = self.clock(), self.clock_ns()
    self.still = bool(sm.valid['carState']) and abs(float(sm['carState'].vEgo)) < STILL_SPEED
    self._follow_gyro(sm)
    gyro = 0 <= now_ns - self._pose_stamp <= GYRO_AGE_NS
    if now - self._gps_at >= GPS_SECONDS:
      self._gps_at = now
      self._read_gps(sm, now_ns, gyro)
    self._slide(now, gyro)
    return self.heading

  def _follow_gyro(self, sm) -> None:
    stamp = int(sm.logMonoTime['deviceMotion'])
    if stamp == self._pose_stamp or not sm.valid['deviceMotion']:
      return
    measured = sm['deviceMotion'].angularVelocityDevice
    rate = math.degrees(float(measured.z))  # clockwise from above, same as a compass
    if not measured.valid or not math.isfinite(rate):
      return
    elapsed_ns, self._pose_stamp = stamp - self._pose_stamp, stamp
    if not 0 < elapsed_ns <= MAX_STEP_NS:
      return
    elapsed = elapsed_ns / 1e9
    if self.still:
      if abs(rate) <= MAX_DRIFT:
        self.drift += (rate - self.drift) * elapsed / DRIFT_SECONDS
    elif self.heading is not None:
      self.heading = (self.heading + (rate - self.drift) * elapsed) % 360

  def _read_gps(self, sm, now_ns, gyro) -> None:
    from openpilot.starpilot.gps.source import bearing, select_source
    chosen = select_source(sm, now_ns)
    if chosen is None:
      return
    stamp, gps = chosen[1]
    self.location = gps.latitude, gps.longitude
    if stamp == self._fix_stamp:
      return
    self._fix_stamp = stamp
    heading, speed = bearing(gps), float(getattr(gps, 'speed', math.nan))
    # Backing up, GPS points out the back of the car.
    if heading is None or str(sm['carState'].gearShifter) == 'reverse':
      return
    if self.heading is None and speed > MIN_GPS_SPEED:
      self.heading = heading
    elif speed > (MIN_GPS_SPEED_GYRO if gyro else MIN_GPS_SPEED):
      self._left = turn(self.heading, heading)

  def _slide(self, now, gyro) -> None:
    elapsed, self._updated_at = now - self._updated_at, now
    if self.heading is None or not self._left:
      return
    rate = GPS_RATE_GYRO if gyro and abs(self._left) < FAR_OFF else GPS_RATE
    step = self._left * (1. if elapsed > 1 else min(1., max(0., elapsed) * rate))
    self._left -= step
    self.heading = (self.heading + step) % 360


class HeadingKeeper:
  """Runs in the comma's own UI: tracks every drive, leaves the heading for StarPort, and keeps it for the next start."""

  def __init__(self, path=PATH, saved=None, tracker=None):
    self.path = path
    self.saved = saved or disk_path()
    self.tracker = tracker or HeadingTracker()
    self.start = 0
    self._was_still = True
    self._saved_at = -math.inf

  def update(self, sm) -> None:
    device = sm['deviceState']
    start = int(device.startedMonoTime) if device.started else 0
    if start <= 0:
      if self.start:  # just parked
        self._keep()
        self.start = 0
      return
    tracker = self.tracker
    if start != self.start:
      last = read_heading(self.path)
      if last is None or last[0] != start:  # otherwise the UI restarted during a drive
        last = read_heading(self.saved)
      tracker.reset(*(last[1:] if last is not None else ()))
      self.start, self._was_still, self._saved_at = start, True, -math.inf
    tracker.update(sm)
    if tracker.heading is None:
      return
    now = tracker.clock()
    if now - self._saved_at >= SAVE_SECONDS:
      self._saved_at = now
      save_heading(self.path, start, tracker.heading, tracker.drift)
    if tracker.still and not self._was_still:  # in case the power is pulled before the drive ends
      self._keep()
    self._was_still = tracker.still

  def _keep(self) -> None:
    if self.tracker.heading is not None:
      save_heading(self.saved, self.start, self.tracker.heading, self.tracker.drift)
