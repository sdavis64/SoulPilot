import json
from types import SimpleNamespace as NS

import pytest

from openpilot.starpilot.ui import mzd_drive
from openpilot.starpilot.ui.mzd_drive import DriveFeed, IeloopDirection
from openpilot.starpilot.ui.trip_meter import TripMeter, TripReader, read_trip

START = 5_000_000_000


class Messages(dict):
  def __init__(self, start=START, started=True, speed=10., stamp=0, probs=(.9, .9, .9, .9)):
    super().__init__(deviceState=NS(started=started, startedMonoTime=start), carState=NS(vEgo=speed, gearShifter='drive'), modelV2=NS(laneLineProbs=probs))
    self.logMonoTime = {'carState': stamp, 'deviceMotion': 0}
    self.valid = {'carState': True, 'deviceMotion': False}


def drive(meter, first, last, speed=10., start=START):
  for step in range(first, last + 1):
    meter.update(Messages(start=start, speed=speed, stamp=start + step * 100_000_000))


def test_trip_counts_distance_and_survives_a_ui_restart(tmp_path):
  path, now = str(tmp_path / 'trip.json'), [0.]
  meter = TripMeter(path, lambda: now[0])
  drive(meter, 1, 101)
  assert meter.meters == pytest.approx(100)
  now[0] = 5.
  drive(meter, 101, 101)
  restarted = TripMeter(path, lambda: now[0])
  drive(restarted, 102, 112)
  assert restarted.meters == pytest.approx(110)
  now[0] = 10.
  drive(restarted, 112, 112)
  reader = TripReader(path, lambda: 65.)
  assert reader.read(Messages()) == (60., pytest.approx(110))
  assert reader.read(Messages(started=False)) is None
  assert reader.read(Messages(start=START + 1))[1] is None, 'the last drive does not carry over'


def test_trip_skips_gaps_and_a_new_drive_starts_at_zero(tmp_path):
  meter = TripMeter(str(tmp_path / 'trip.json'), lambda: 0.)
  drive(meter, 1, 2)
  meter.update(Messages(stamp=START + 60_000_000_000))
  assert meter.meters == pytest.approx(1)
  drive(meter, 1, 2, start=START * 2)
  assert meter.meters == pytest.approx(1)


@pytest.mark.parametrize('content', ['', '[]', '{"start": 0, "meters": 1}', '{"start": 5, "meters": -1}',
                                     '{"start": 5, "meters": NaN}', '{"start": true, "meters": 1}'])
def test_a_damaged_trip_file_is_ignored(tmp_path, content):
  path = tmp_path / 'trip.json'
  path.write_text(content)
  assert read_trip(str(path)) is None
  assert read_trip(str(tmp_path / 'missing')) is None


def test_compass_holds_when_stopped_and_slides_the_short_way(monkeypatch, tmp_path):
  now, gps = [10.], NS(latitude=1., longitude=2., speed=20., heading=350.)
  from openpilot.starpilot.gps import source
  monkeypatch.setattr(source, 'select_source', lambda sm, now_ns: ('gps', (int(now[0] * 1e9), gps)))
  monkeypatch.setattr(source, 'bearing', lambda chosen: chosen.heading)
  feed = DriveFeed(TripReader(str(tmp_path / 'none'), lambda: now[0]), lambda: now[0], lambda: int(now[0] * 1e9), str(tmp_path / 'heading'))
  assert feed.update(Messages()).heading == 350.
  gps.heading = 10.
  now[0] += .25
  assert feed.update(Messages()).heading == pytest.approx(5.), 'across north, not all the way around'
  gps.speed, gps.heading = 0., 180.
  for _ in range(40):
    now[0] += .25
    info = feed.update(Messages())
  assert min(info.heading, 360 - info.heading) == pytest.approx(10., abs=.5)
  assert info.location == (1., 2.) and info.trip_seconds == now[0] - 5.
  assert feed.update(Messages(started=False)) == mzd_drive.DriveInfo()


def test_missing_lane_lines_have_to_last_a_second(monkeypatch, tmp_path):
  from openpilot.starpilot.gps import source
  monkeypatch.setattr(source, 'select_source', lambda sm, now_ns: None)
  now = [10.]
  feed = DriveFeed(TripReader(str(tmp_path / 'none')), lambda: now[0], lambda: 0, str(tmp_path / 'heading'))
  none = Messages(probs=(.9, .1, .1, .9))
  assert feed.update(none).lanes_found
  now[0] += .5
  assert feed.update(none).lanes_found
  now[0] += .6
  assert not feed.update(none).lanes_found


def test_ieloop_words():
  gauge = IeloopDirection()
  assert gauge.update(0, 50, False) == ''
  assert gauge.update(1, 52, False) == ''
  assert gauge.update(2, 55, False) == 'CHARGE'
  assert gauge.update(3, 53, False) == 'CHARGE', 'a small dip is not a discharge'
  assert gauge.update(4, 50, False) == 'DISCHARGE'
  assert gauge.update(5.5, 50, True) == 'REGEN'
  assert gauge.update(6.5, 50, False) == 'REGEN', 'the flag drops out between pulses'
  assert gauge.update(8, 50, False) == 'DISCHARGE'


def test_saved_trip_is_plain_json(tmp_path):
  path = tmp_path / 'trip.json'
  drive(TripMeter(str(path), lambda: 0.), 1, 1)
  assert json.loads(path.read_text()) == {'start': START, 'meters': 0.}
