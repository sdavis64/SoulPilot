import math
from types import SimpleNamespace as NS

import pytest

from openpilot.starpilot.gps import source
from openpilot.starpilot.ui.heading import MAX_DRIFT, HeadingKeeper, HeadingTracker, read_heading, save_heading, turn
from openpilot.starpilot.ui.mzd_drive import DriveFeed
from openpilot.starpilot.ui.trip_meter import TripReader

START = 5_000_000_000


class Car:
  """A car on a clock, seen through the messages the UI gets."""

  def __init__(self, monkeypatch, heading=90., drift=0., gyro=True):
    self.now, self.heading, self.drift, self.gyro = 100., heading, drift, gyro
    self.speed, self.gear, self.gps, self.started, self.start = 0., 'drive', True, True, START
    self.lag = 0.
    monkeypatch.setattr(source, 'select_source', lambda sm, now_ns: self.fix() if self.gps else None)

  def fix(self):
    heading = (self.heading + (180 if self.gear == 'reverse' else 0) - self.lag) % 360
    return 'comma', (self.ns(), NS(latitude=1., longitude=2., speed=self.speed, bearingDeg=heading, bearingAccuracyDeg=1.))

  def clock(self):
    return self.now

  def ns(self):
    return int(self.now * 1e9)

  def tracker(self):
    return HeadingTracker(self.clock, self.ns)

  def messages(self, rate):
    class Messages(dict):
      logMonoTime = {'carState': self.ns(), 'deviceMotion': self.ns()}
      valid = {'carState': True, 'deviceMotion': self.gyro}
    return Messages(carState=NS(vEgo=self.speed, gearShifter=self.gear), modelV2=NS(laneLineProbs=()),
                    deviceState=NS(started=self.started, startedMonoTime=self.start),
                    deviceMotion=NS(angularVelocityDevice=NS(z=math.radians(rate + self.drift), valid=True)))

  def run(self, seconds, *trackers, rate=0.):
    for _ in range(round(seconds * 20)):
      self.now += .05
      self.heading = (self.heading + rate * .05) % 360
      for tracker in trackers:
        tracker.update(self.messages(rate))


def off(car, heading):
  return abs(turn(car.heading, heading))


def test_the_gyro_follows_turns_without_gps(monkeypatch):
  car = Car(monkeypatch, heading=350.)
  tracker = car.tracker()
  car.speed = 10.
  car.run(2, tracker)
  car.gps = False
  car.run(3, tracker, rate=30.)
  assert car.heading == pytest.approx(80.)
  assert off(car, tracker.heading) < .5
  car.run(6, tracker, rate=-30.)
  assert off(car, tracker.heading) < .5, 'and back across north'


def test_drift_is_learned_at_a_stop_and_taken_off(monkeypatch):
  car = Car(monkeypatch, drift=-.04)
  tracker = car.tracker()
  car.speed = 10.
  car.run(2, tracker)
  car.speed, car.gps = 0., False
  stopped = tracker.heading
  car.run(40, tracker)
  assert tracker.heading == pytest.approx(stopped, abs=.1), 'a car that stands still points the same way'
  assert tracker.drift == pytest.approx(-.04, abs=.002)
  car.speed = 10.
  car.run(600, tracker)
  assert off(car, tracker.heading) < 2, 'ten minutes without GPS'


def test_a_turning_reading_at_a_stop_is_not_drift(monkeypatch):
  car = Car(monkeypatch)
  tracker = car.tracker()
  car.run(20, tracker, rate=5.)
  assert tracker.drift == 0.


def test_gps_does_not_turn_the_compass_around_in_reverse(monkeypatch):
  car = Car(monkeypatch)
  tracker = car.tracker()
  car.speed = 10.
  car.run(2, tracker)
  car.speed, car.gear = 4., 'reverse'
  car.run(3, tracker, rate=20.)
  assert off(car, tracker.heading) < 1


def test_gps_fixes_a_wrong_saved_heading_the_short_way(monkeypatch):
  car = Car(monkeypatch, heading=10.)
  tracker = car.tracker()
  tracker.reset(300.)
  car.speed = 10.
  seen = []
  for _ in range(20):
    car.run(.5, tracker)
    seen.append(tracker.heading)
  assert off(car, tracker.heading) < 2
  assert all(heading >= 300 or heading <= 10.1 for heading in seen)


def test_slow_gps_does_not_pull_the_compass_back_in_a_turn(monkeypatch):
  car = Car(monkeypatch)
  tracker = car.tracker()
  car.speed = 10.
  car.run(2, tracker)
  car.lag = 20.
  car.run(1, tracker, rate=20.)
  assert off(car, tracker.heading) < 10


def test_without_a_gyro_it_works_from_gps_alone(monkeypatch):
  car = Car(monkeypatch, gyro=False)
  tracker = car.tracker()
  assert tracker.heading is None
  car.run(1, tracker)
  assert tracker.heading is None, 'GPS has no heading while stopped'
  car.speed = 2.
  car.run(5, tracker, rate=10.)
  car.run(3, tracker)
  assert off(car, tracker.heading) < 1


def test_a_gap_in_the_turn_rate_is_not_counted(monkeypatch):
  car = Car(monkeypatch)
  tracker = car.tracker()
  car.speed = 10.
  car.run(1, tracker)
  car.gps = False
  before = tracker.heading
  car.now += 60
  tracker.update(car.messages(20.))
  assert tracker.heading == pytest.approx(before, abs=.1)


def test_the_heading_is_there_on_the_next_start(monkeypatch, tmp_path):
  car = Car(monkeypatch)
  shared, saved = str(tmp_path / 'shared'), str(tmp_path / 'saved')
  keeper = HeadingKeeper(shared, saved, car.tracker())
  car.speed = 10.
  car.run(3, keeper)
  car.gps = False
  car.run(3, keeper, rate=25.)  # into the garage
  car.speed = 0.
  car.run(.1, keeper)
  assert off(car, read_heading(saved)[1]) < 1, 'saved as soon as it stops, before the drive ends'
  car.started = False
  car.run(1, keeper)

  car.started, car.start = True, START * 2
  for path in (shared, str(tmp_path / 'gone')):  # the comma stayed on, or restarted and lost its memory
    later = HeadingKeeper(path, saved, car.tracker())
    car.run(.05, later)
    assert off(car, later.tracker.heading) < 1
    assert read_heading(path)[0] == START * 2


def test_a_ui_restart_keeps_the_current_heading(monkeypatch, tmp_path):
  car = Car(monkeypatch)
  shared, saved = str(tmp_path / 'shared'), str(tmp_path / 'saved')
  save_heading(saved, 1, 200., 0.)
  save_heading(shared, START, 90., .02)
  keeper = HeadingKeeper(shared, saved, car.tracker())
  car.run(.05, keeper)
  assert keeper.tracker.heading == 90. and keeper.tracker.drift == pytest.approx(.02, abs=.001)


def test_starport_picks_up_from_the_commas_ui(monkeypatch, tmp_path):
  car = Car(monkeypatch)
  car.gps = False
  shared = str(tmp_path / 'shared')
  feed = DriveFeed(TripReader(str(tmp_path / 'trip'), car.clock), car.clock, car.ns, shared)
  save_heading(shared, START - 1, 10., 0.)
  car.run(1, feed)
  assert feed.info.heading is None, 'that was another drive'
  save_heading(shared, START, 90., 0.)
  car.run(1.1, feed)
  assert feed.info.heading == 90.
  car.speed = 5.
  car.run(2, feed, rate=30.)
  assert off(car, feed.info.heading) < 1


@pytest.mark.parametrize('content', ['', '[]', '{"start": 5}', '{"start": 5, "heading": NaN, "drift": 0}', '{"start": 5, "heading": 400, "drift": 0}',
                                     '{"start": true, "heading": 1, "drift": 0}', f'{{"start": 5, "heading": 1, "drift": {MAX_DRIFT * 2}}}'])
def test_a_damaged_file_is_ignored(tmp_path, content):
  path = tmp_path / 'heading.json'
  path.write_text(content)
  assert read_heading(path) is None
  assert read_heading(tmp_path / 'missing') is None
  save_heading(tmp_path / 'no' / 'folder', 5, 1., 0.)
