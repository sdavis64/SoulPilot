from types import SimpleNamespace as NS

import numpy as np
import pytest

from openpilot.starpilot.ui import onroad_mzd
from openpilot.starpilot.ui.road_colors import edge_width
from openpilot.starpilot.ui.onroad_mzd import (AMBER, DIGIT_PITCH, RED, WHITE, MzdLook, ieloop_charged, road_name, road_style, speed_color,
                                               trip_distance, trip_time)

COLORS = {'speedColor': True, 'speedAmber': 5, 'speedRed': 15}


@pytest.mark.parametrize('speed, settings, expected', [
  (45, {}, WHITE), (49, {}, WHITE), (50, {}, AMBER), (59, {}, AMBER), (60, {}, RED), (30, {}, WHITE),
  (52, {'speedAmber': 7, 'speedRed': 7}, RED), (51, {'speedAmber': 7, 'speedRed': 7}, WHITE),
  (90, {'speedColor': False}, WHITE),
])
def test_speed_color(speed, settings, expected):
  assert speed_color(speed, 45, {**COLORS, **settings}) == expected


def test_speed_color_settings_stay_mph_on_a_metric_car():
  assert speed_color(107, 100, COLORS, metric=True) == WHITE
  assert speed_color(109, 100, COLORS, metric=True) == AMBER
  assert speed_color(125, 100, COLORS, metric=True) == RED


def test_speed_stays_white_without_a_limit():
  assert speed_color(90, None, COLORS) == WHITE
  assert speed_color(None, 45, COLORS) == WHITE


def test_cruise_moves_left_to_fill_the_gap_below_ten():
  look = MzdLook.__new__(MzdLook)
  look._cruise_shift, look._cruise_at = None, 0.

  def offset(speed, at):
    return look._cruise_offset(NS(observed_ns=int(at * 1e9)), speed)

  assert offset(10, 1.) == 0
  assert -DIGIT_PITCH < offset(9, 1.03) < 0, 'it glides'
  for step in range(20):
    last = offset(9, 1.05 + step * .05)
  assert last == -DIGIT_PITCH
  for step in range(20):
    last = offset(10, 2.05 + step * .05)
  assert last == 0


def ieloop_over(readings, available=True):
  shown, seen = False, []
  for percent, level in readings:
    shown = ieloop_charged(NS(ieloop_available=available, ieloop_charge_percent=percent, ieloop_charge_level=level), shown)
    seen.append(shown)
  return seen


def test_ieloop_goes_away_at_one_bar():
  assert ieloop_over([(39, 1), (52, 3), (97, 6), (60, 3), (46, 2), (40, 2), (39, 1)]) == [False, True, True, True, True, True, False]


def test_ieloop_stays_away_until_there_is_a_real_charge():
  # What my car does once it's empty: it wanders between one and two bars, and the alternator tops it up to 48%
  assert not any(ieloop_over([(40, 1), (41, 2), (40, 1), (41, 2), (48, 2), (49, 2)]))
  assert ieloop_over([(39, 6), (39, 1)]) == [False, False], 'the first reading after starting the car can be wrong'
  assert ieloop_over([(90, 6), (90, 6)], available=False) == [False, False]


def test_an_empty_ieloop_draws_nothing(monkeypatch):
  look = MzdLook.__new__(MzdLook)
  look._ieloop_shown, look.text = False, None  # drawing anything would fail
  monkeypatch.setattr(onroad_mzd, 'draw_art', lambda *args: pytest.fail('drawn'))
  look._ieloop(NS(ieloop_available=True, ieloop_charge_level=1))


def test_trip_text():
  assert [trip_time(seconds) for seconds in (0, 59, 60, 42 * 60, 3725)] == ['0:00', '0:00', '0:01', '0:42', '1:02']
  assert trip_distance(1609.344 * 18.4, False) == '18.4 mi'
  assert trip_distance(18400, True) == '18.4 km'


def test_road_name_drops_what_the_arrow_already_says():
  assert road_name('Turn left onto Main Street') == 'Main Street'
  assert road_name('Main Street') == 'Main Street'


def test_road_has_red_edges_only_with_cruise():
  style = {'path': '#30FF9CFF', 'laneLines': '#FFFFFFFF'}
  on, off = (road_style(NS(cruise_active=active), style) for active in (True, False))
  assert on['pathEdgeSolid'] and on['pathEdge'].startswith('#FF3B3F') and on['laneLines'] == style['laneLines']
  assert edge_width(on) < .03 and edge_width({'pathEdge': '#00FF40FF'}) == .09, 'a thin line, only in this look'
  assert 'pathEdge' not in off and int(off['path'][7:], 16) < int(on['path'][7:], 16)


def test_art_sheet_covers_every_piece():
  assert set('0123456789') <= {name[-1] for name in onroad_mzd.ART}


def test_the_art_is_only_smoothed_once(monkeypatch):
  texture, made = object(), []
  monkeypatch.setattr(onroad_mzd, '_smooth', {})
  monkeypatch.setattr(onroad_mzd, 'gui_app', NS(texture=lambda path: texture))
  monkeypatch.setattr(onroad_mzd, 'rl', NS(gen_texture_mipmaps=made.append, set_texture_filter=lambda *args: None,
                                          TextureFilter=NS(TEXTURE_FILTER_TRILINEAR=2)))
  assert all(onroad_mzd.sheet('art.png') is texture for _ in range(5))
  assert made == [texture], 'doing this every frame costs more than the rest of the look'


def test_only_empty_pixels_are_trimmed_off_the_panel():
  from PIL import Image
  alpha = np.array(Image.open(onroad_mzd.ASSETS / 'panel.png'))[..., 3]
  (width, height), (side, above), k = onroad_mzd.PANEL_SIZE, onroad_mzd.PANEL_TRIM, onroad_mzd.ART_SCALE
  for frame in range(onroad_mzd.PANEL_FRAMES):
    x, y = frame % 2 * width * k, frame // 2 * height * k
    picture = alpha[y:y + height * k, x:x + width * k]
    assert picture[:, 100 * k:].any() and not picture[:, -(side + 1) * k:].any() and not picture[:(above + 1) * k].any()
