"""i-ELOOP widget: when it shows, what it draws, and its default placement."""
import math
from dataclasses import replace
from unittest.mock import patch

import numpy as np
import pytest

from openpilot.starpilot.ui.raylib import rl
from openpilot.starpilot.ui import onroad_ieloop
# Imported before any test window exists: importing the onroad widgets inside a test can drop its context.
from openpilot.starpilot.ui.layout_preview_renderer import sample_state
from openpilot.starpilot.ui.onroad_customization import (CEM_GAUGE_WIDGET, DEFAULT_WIDGET_ORDER, GEAR_WIDGET, IELOOP_WIDGET, OPTIONAL_WIDGETS,
                                                         PROFILES, default_document, widget_size)
from openpilot.starpilot.ui.onroad_ieloop import HIDE_PERCENT, METER_BARS, SHOW_PERCENT, IeloopWidget, charged, meter_bars, shear_steps
from openpilot.starpilot.ui.onroad_state import AlertSize, OnroadAlert
from openpilot.starpilot.ui.presentation import BitmapFonts, Profile, default_font_directory


def test_shear_steps_compose_an_x_shear():
  a, sx, sy, b = shear_steps(.2)
  def rot(deg):
    r = math.radians(deg)
    return np.array([[math.cos(r), -math.sin(r)], [math.sin(r), math.cos(r)]])
  np.testing.assert_allclose(rot(a) @ np.diag([sx, sy]) @ rot(b), [[1, -.2], [0, 1]], atol=1e-9)


def _shown_over(percents, available=True):
  from types import SimpleNamespace as NS
  shown, seen = False, []
  for percent in percents:
    shown = charged(NS(ieloop_available=available, ieloop_charge_percent=percent), shown)
    seen.append(shown)
  return seen


def test_cruising_top_ups_never_show_it():
  # What my car does with no regen at all: idles at 38-40 and gets topped up as high as 48
  assert not any(_shown_over([38, 40, 42, 41, 42, 43, 41, 46, 48, 47, 42, 40, SHOW_PERCENT - 1]))


def test_a_real_charge_stays_up_until_it_drains():
  assert _shown_over([40, 49, 50, 49, 51, 48, 87, 60, 46, HIDE_PERCENT, HIDE_PERCENT - 1, 46, 49]) == [
    False, False, True, True, True, True, True, True, True, True, False, False, False]


def test_missing_data_hides_it():
  assert _shown_over([90, 90], available=False) == [False, False]


def test_meter_follows_the_cars_own_bar():
  assert [meter_bars(level) for level in range(7)] == [1, 1, 1, 1, 2, 3, 4]


def test_registered_optional_and_disabled():
  for profile in PROFILES:
    assert IELOOP_WIDGET in PROFILES[profile]['widgets'] and IELOOP_WIDGET in DEFAULT_WIDGET_ORDER[profile]
    assert default_document()['layouts'][profile][IELOOP_WIDGET]['enabled'] is False
  assert IELOOP_WIDGET in OPTIONAL_WIDGETS


def _rect(document, profile, key):
  w, h = widget_size(document, profile, key)
  position = document['layouts'][profile][key]
  return position['x'], position['y'], position['x'] + w, position['y'] + h


def _clear(a, b):
  return a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def test_large_default_sits_under_the_current_speed_clear_of_neighbours():
  document = default_document()
  ie, speed = _rect(document, 'large', IELOOP_WIDGET), _rect(document, 'large', 'current_speed')
  assert ie[0] == speed[0] and ie[1] >= speed[3]
  for other in (CEM_GAUGE_WIDGET, GEAR_WIDGET, 'rear_fog', 'current_speed'):
    assert _clear(ie, _rect(document, 'large', other)), other


def test_compact_default_shares_space_only_with_the_navigation_card():
  document = default_document()
  ie = _rect(document, 'compact', IELOOP_WIDGET)
  bounds = PROFILES['compact']['bounds']
  assert bounds['x'] <= ie[0] and ie[2] <= bounds['x'] + bounds['width'] and ie[3] <= bounds['y'] + bounds['height']
  for other in ('max_speed', 'speed_limit', 'steering_wheel', 'torque_bar', 'driver_monitor', 'nav_chip', GEAR_WIDGET):
    assert _clear(ie, _rect(document, 'compact', other)), other


@pytest.fixture
def window():
  owns_context = not rl.is_window_ready()
  if owns_context:
    rl.init_window(128, 128, 'i-ELOOP fixture')
  try:
    yield
  finally:
    if owns_context:
      rl.close_window()


def _state(**changes):
  document = default_document()
  for layout in document['layouts'].values():
    layout[IELOOP_WIDGET]['enabled'] = True
  return replace(sample_state('engaged', document), ieloop_available=True, **changes)


def _texts(fonts, state):
  calls = []
  with patch.object(fonts, 'draw', lambda *args: calls.append(args)):
    IeloopWidget().render(fonts, state)
  return [call[0] for call in calls if call[-1].a > 170]


@pytest.mark.parametrize('profile', [Profile.LARGE, Profile.COMPACT])
def test_draws_regen_and_drain(window, profile):
  with BitmapFonts(profile, default_font_directory()) as fonts:
    regen = _texts(fonts, _state(ieloop_charge_percent=78, ieloop_charge_level=4, ieloop_regen=True, ieloop_regen_level=8))
    assert {'i-ELOOP', '78%', 'Regen'} <= set(regen) and '12V' not in regen
    drain = _texts(fonts, _state(ieloop_charge_percent=60, ieloop_charge_level=3))
    assert {'i-ELOOP', '60%', '12V'} <= set(drain) and 'Regen' not in drain


@pytest.mark.parametrize('level', [3, 4, 5, 6])
def test_starport_draws_only_the_name_and_four_bars(window, level):
  texts, bars = [], []
  with BitmapFonts(Profile.LARGE, default_font_directory()) as fonts:
    with patch.object(fonts, 'draw', lambda *args: texts.append(args)), \
         patch.object(onroad_ieloop.rl, 'draw_rectangle_rounded', lambda *args: bars.append(args)), \
         patch.object(onroad_ieloop, 'draw_widget_frame'):
      IeloopWidget(meter=True).render(fonts, _state(ieloop_charge_percent=70, ieloop_charge_level=level, ieloop_regen=True))
  assert {call[0] for call in texts} == {'i-ELOOP'} and len(bars) == METER_BARS
  assert [bar[3].a == 255 for bar in bars] == [i < level - 2 for i in range(METER_BARS)]


def test_hidden_cases(window):
  with BitmapFonts(Profile.LARGE, default_font_directory()) as fonts:
    shown = _state(ieloop_charge_percent=78, ieloop_charge_level=4, ieloop_regen=True)
    disabled = replace(shown, customization=default_document())
    for state in (disabled, replace(shown, ieloop_available=False), replace(shown, ieloop_regen=False, ieloop_charge_percent=39),
                  replace(shown, alert=OnroadAlert(size=AlertSize.SMALL)), replace(shown, reverse_driver_camera=True)):
      assert _texts(fonts, state) == []
