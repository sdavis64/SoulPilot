"""Values the MZD look shows that the shared onroad state doesn't carry: heading, trip, lane lines and i-ELOOP direction."""
from dataclasses import dataclass
import math
import time

from openpilot.starpilot.ui.heading import PATH as HEADING_PATH, HeadingTracker, read_heading
from openpilot.starpilot.ui.trip_meter import TripReader

HEADING_SECONDS = 1.0
LANE_PROB = .3
LANE_SECONDS = 1.0


@dataclass(frozen=True)
class DriveInfo:
  heading: float | None = None  # degrees, 0 is north
  trip_seconds: float | None = None
  trip_meters: float | None = None
  location: tuple[float, float] | None = None
  lanes_found: bool = True


# What the Galaxy editor and tests show.
SAMPLE = DriveInfo(heading=45., trip_seconds=42 * 60, trip_meters=29612.)


class DriveFeed:
  """Reads StarPort's own messages once per frame."""

  def __init__(self, trip=None, clock=time.monotonic, clock_ns=time.monotonic_ns, heading_path=HEADING_PATH):
    self.trip = trip or TripReader()
    self.clock = clock
    self.heading_path = heading_path
    self.compass = HeadingTracker(clock, clock_ns)
    self.info = DriveInfo()
    self._drive = None
    self._heading_at = -math.inf
    self._lanes_found = True
    self._lanes_since = None

  def update(self, sm) -> DriveInfo:
    now = self.clock()
    trip = self.trip.read(sm)
    if trip is None:
      self._drive = None
      self.info = DriveInfo()
      return self.info
    drive = int(sm['deviceState'].startedMonoTime)
    if drive != self._drive:
      self._drive, self._heading_at = drive, -math.inf
      self.compass.reset()
      self.compass.location = None
      self._lanes_found, self._lanes_since = True, None
    if self.compass.heading is None and now - self._heading_at >= HEADING_SECONDS:
      self._heading_at = now
      saved = read_heading(self.heading_path)  # what the comma's own UI has for this drive
      if saved is not None and saved[0] == drive:
        self.compass.reset(*saved[1:])
    self.compass.update(sm)
    self._read_lanes(sm, now)
    self.info = DriveInfo(self.compass.heading, *trip, self.compass.location, self._lanes_found)
    return self.info

  def _read_lanes(self, sm, now) -> None:
    """Whether the model sees either line of my lane. It has to hold for a second, so the tab doesn't blink."""
    probs = getattr(sm['modelV2'], 'laneLineProbs', ())
    found = len(probs) < 4 or max(probs[1], probs[2]) >= LANE_PROB
    if found == self._lanes_found:
      self._lanes_since = None
    elif self._lanes_since is None:
      self._lanes_since = now
    elif now - self._lanes_since >= LANE_SECONDS:
      self._lanes_found, self._lanes_since = found, None


# i-ELOOP is Mazda's abandonware: my car reports the charge and a regen flag, but nothing says which way the charge is
# going. So I work it out from the charge itself.
CHARGE_STEP = 4  # percent it has to move the other way before the direction flips
REGEN_HOLD = 1.5  # the regen flag drops out for a moment between pulses
WORD_HOLD = 1.0


class IeloopDirection:
  """REGEN while the car says so, CHARGE for any other rise (the alternator does most of it), DISCHARGE when it drops."""

  def __init__(self):
    self.word = ''
    self._word_at = self._regen_at = -math.inf
    self._extreme = None
    self._rising: bool | None = None

  def update(self, now: float, percent: int, regen: bool) -> str:
    if self._extreme is None:
      self._extreme = percent
    if self._rising is None:
      if abs(percent - self._extreme) >= CHARGE_STEP:
        self._rising, self._extreme = percent > self._extreme, percent
    elif self._rising:
      self._extreme = max(self._extreme, percent)
      if percent <= self._extreme - CHARGE_STEP:
        self._rising, self._extreme = False, percent
    else:
      self._extreme = min(self._extreme, percent)
      if percent >= self._extreme + CHARGE_STEP:
        self._rising, self._extreme = True, percent
    if regen:
      self._regen_at = now
    word = 'REGEN' if now - self._regen_at < REGEN_HOLD else '' if self._rising is None else 'CHARGE' if self._rising else 'DISCHARGE'
    if word and word != self.word and now - self._word_at >= WORD_HOLD:
      self.word, self._word_at = word, now
    return self.word
