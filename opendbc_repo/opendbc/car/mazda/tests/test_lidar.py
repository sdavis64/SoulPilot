"""The SCBS lidar on the 2014-2016 Mazda3: its placeholder scale, carstate's unmonitored read and the radar track."""
import pytest

from opendbc.can import CANPacker
from opendbc.car import Bus, gen_empty_fingerprint, structs
from opendbc.car.mazda import lidar
from opendbc.car.mazda.carstate import CarState
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.radar_interface import JUMP_M, PERSIST_FRAMES, RadarInterface, lidar_available
from opendbc.car.mazda.values import CAR

Ecu = structs.CarParams.Ecu
KSD5 = b'KSD5-3210X-C-00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
PACKER = CANPacker('mazda_2014')
STEP_NS = 20_000_000  # 0x21D at 50 Hz


def _cp(car=CAR.MAZDA_3_2014, radar=True):
  car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=KSD5, brand='mazda')]
  cp = CarInterface.get_params(car, gen_empty_fingerprint(), car_fw, False, False, False)
  cp.radarUnavailable = not radar
  return cp


def _frame(center=63, amp_c=40, left=63, right=63, amp=40):
  values = {"RANGE_LEFT": left, "RANGE_CENTER": center, "RANGE_RIGHT": right,
            "AMPLITUDE_LEFT": amp, "AMPLITUDE_CENTER": amp_c, "AMPLITUDE_RIGHT": amp}
  return PACKER.make_can_msg("CITY_SAFETY", 0, values)


def _scbs(blocked):
  return PACKER.make_can_msg("SCBS_CONTROL", 0, {"SENSOR_BLOCKED": int(blocked)})


class TestScale:
  def test_counts_to_metres(self):
    assert lidar.distance_m(12, 40) == pytest.approx(12 * lidar.M_PER_COUNT + lidar.OFFSET_M)
    # the placeholder sits on the vision lead's median distance at the counts seen while moving
    assert lidar.distance_m(13, 40) == pytest.approx(3.7, abs=0.3)
    assert lidar.distance_m(42, 40) == pytest.approx(8.9, abs=0.4)

  def test_no_target_and_weak_returns(self):
    assert lidar.distance_m(63, 200) is None
    assert lidar.distance_m(20, lidar.AMPLITUDE_MIN - 1) is None
    assert lidar.distance_m(20, lidar.AMPLITUDE_MIN) is not None

  def test_nearest_channel_unless_blocked(self):
    r = lidar.LidarReading(3.0, None, 2.0, False, 1)
    assert r.nearest == 2.0
    assert r._replace(blocked=True).nearest is None
    assert lidar.LidarReading(None, None, None, False, 1).nearest is None


class TestCarState:
  def _parse(self, frames):
    cp = _cp().as_reader()
    CarState(cp)  # builds with the lidar parser
    parsers = CarState.get_can_parsers(cp)
    for i, (addr, dat, bus) in enumerate(frames):
      parsers[Bus.pt].update([(1_000_000_000 + i * STEP_NS, [(addr, dat, bus)])])
    return parsers[Bus.pt].lidar_reading()

  def test_reads_the_channels(self):
    reading = self._parse([_frame(center=20, left=30)])
    assert reading.center == pytest.approx(lidar.distance_m(20, 40))
    assert reading.left == pytest.approx(lidar.distance_m(30, 40))
    assert reading.right is None and not reading.blocked

  def test_blocked_from_scbs(self):
    assert self._parse([_scbs(True), _frame(center=20)]).blocked

  def test_nothing_before_the_first_frame(self):
    assert self._parse([]) is None

  def test_never_part_of_can_validity(self):
    # 2 s of traffic with no lidar frames at all: the powertrain bus stays valid and there is simply no reading
    pt = CarState.get_can_parsers(_cp().as_reader())[Bus.pt]
    other = PACKER.make_can_msg("SCBS_CONTROL", 0, {"SENSOR_BLOCKED": 0})
    for i in range(100):
      pt.update([(1_000_000_000 + i * STEP_NS, [other])])
    assert pt.can_valid and pt.lidar_reading() is None


class TestRadarInterface:
  def _run(self, ri, frames, start_ns=1_000_000_000):
    out = []
    for i, f in enumerate(frames):
      rr = ri.update([(start_ns + i * STEP_NS, [f])])
      if rr is not None:
        out.append(rr)
    return out

  def test_off_by_default(self):
    cp = _cp(radar=False)
    assert not lidar_available(cp)
    rr = self._run(RadarInterface(cp), [_frame(center=20)] * 20)
    assert all(len(r.points) == 0 for r in rr)

  def test_default_carparams_report_no_radar(self):
    cp = _cp()
    car_fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x730, fwVersion=KSD5, brand='mazda')]
    assert CarInterface.get_params(CAR.MAZDA_3_2014, gen_empty_fingerprint(), car_fw, False, False, False).radarUnavailable
    assert lidar_available(cp)

  def test_other_mazdas_never(self):
    assert not lidar_available(_cp(CAR.MAZDA_CX5))

  def test_a_target_after_it_persists(self):
    ri = RadarInterface(_cp())
    rr = self._run(ri, [_frame(center=20)] * (PERSIST_FRAMES * 2 + 5))
    early = rr[:(PERSIST_FRAMES - 1) // 5]
    assert all(len(r.points) == 0 for r in early)
    pt = rr[-1].points[0]
    assert pt.dRel == pytest.approx(lidar.distance_m(20, 40)) and pt.yRel == 0.
    assert pt.vRel == pytest.approx(0., abs=1e-6)

  def test_range_rate_from_the_counts(self):
    # closing one count every 5 frames (0.1 s): -1.75 m/s on the placeholder scale
    ri = RadarInterface(_cp())
    frames = [_frame(center=40 - i // 5) for i in range(60)]
    pt = self._run(ri, frames)[-1].points[0]
    assert pt.vRel == pytest.approx(-lidar.M_PER_COUNT / 0.1, rel=0.15)

  def test_weak_blocked_or_gone_is_no_track(self):
    for tail in ([_frame(center=20, amp_c=5)] * 20, [_scbs(True)] + [_frame(center=20)] * 20, [_frame(center=63)] * 20):
      ri = RadarInterface(_cp())
      rr = self._run(ri, [_frame(center=20)] * 30 + tail)
      assert len(rr[-1].points) == 0

  def test_stale_data_is_dropped(self):
    ri = RadarInterface(_cp())
    rr = self._run(ri, [_frame(center=20)] * 30)
    assert len(rr[-1].points) == 1
    # other traffic keeps arriving, the lidar does not
    other = PACKER.make_can_msg("SCBS_CONTROL", 0, {"SENSOR_BLOCKED": 0})
    rr = self._run(ri, [other] * 20, start_ns=1_000_000_000 + 30 * STEP_NS)
    assert len(rr[-1].points) == 0

  def test_a_jump_is_a_new_track(self):
    ri = RadarInterface(_cp())
    first = self._run(ri, [_frame(center=20)] * 30)[-1].points[0].trackId
    jump = int(JUMP_M / lidar.M_PER_COUNT) + 2
    rr = self._run(ri, [_frame(center=20 + jump)] * 30, start_ns=1_000_000_000 + 30 * STEP_NS)
    assert rr[-1].points[0].trackId != first
