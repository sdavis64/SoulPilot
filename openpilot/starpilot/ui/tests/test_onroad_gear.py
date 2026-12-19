"""Gear indicator text, drawing, and default placement."""
from dataclasses import replace
from unittest.mock import patch

import pytest

from openpilot.starpilot.ui.raylib import rl
# Imported before any test window exists: importing the onroad widgets inside a test can drop its context.
from openpilot.starpilot.ui.layout_preview_renderer import sample_state
from openpilot.starpilot.ui.onroad_large_widgets import CurrentSpeedHud
from openpilot.starpilot.ui.onroad_customization import (DEFAULT_WIDGET_ORDER, GEAR_WIDGET, OPTIONAL_WIDGETS, PROFILES, default_document,
                                                         validate_document, widget_size)
from openpilot.starpilot.ui.onroad_gear import gear_text, render_gear
from openpilot.starpilot.ui.onroad_state import AlertSize, OnroadAlert
from openpilot.starpilot.ui.presentation import BitmapFonts, FontRole, Profile, default_font_directory


@pytest.mark.parametrize('shifter,number,manual,expected', [
  ('park', 0, False, ('P', '')),
  ('reverse', 1, False, ('R', '')),  # the car reports first gear in reverse
  ('neutral', 0, False, ('N', '')),
  ('drive', 4, False, ('D', '4')),
  ('drive', 6, True, ('M', '6')),
  ('drive', 0, False, ('D', '')),  # no engaged gear published (other brands)
  ('drive', 15, False, ('D', '')),
  ('manumatic', 3, False, ('M', '3')),
  ('park', 0, True, ('P', '')),
  ('unknown', 4, False, None),
  ('', 0, False, None),
])
def test_gear_text(shifter, number, manual, expected):
  assert gear_text(shifter, number, manual) == expected


def test_gear_widget_is_optional_and_starts_disabled():
  for profile in PROFILES:
    assert GEAR_WIDGET in PROFILES[profile]['widgets']
    assert GEAR_WIDGET in DEFAULT_WIDGET_ORDER[profile]
    assert default_document()['layouts'][profile][GEAR_WIDGET]['enabled'] is False
  assert GEAR_WIDGET in OPTIONAL_WIDGETS
  # A layout saved before the widget existed gains it, disabled, at its default position.
  older = default_document()
  for layout in older['layouts'].values():
    del layout[GEAR_WIDGET]
  restored = validate_document(older)
  for profile in PROFILES:
    assert restored['layouts'][profile][GEAR_WIDGET] == PROFILES[profile]['widgets'][GEAR_WIDGET]['default']


def _box(document, profile, key):
  position = document['layouts'][profile][key]
  width, height = widget_size(document, profile, key)
  return position['x'], position['y'], position['x'] + width, position['y'] + height


def _overlaps(a, b):
  return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def test_large_default_sits_right_of_the_current_speed():
  document = default_document()
  gear, speed = _box(document, 'large', GEAR_WIDGET), _box(document, 'large', 'current_speed')
  assert gear[0] >= speed[2] and gear[1] == speed[1]
  bounds = PROFILES['large']['bounds']
  assert gear[2] <= bounds['x'] + bounds['width'] and gear[3] <= bounds['y'] + bounds['height']
  assert not _overlaps(gear, _box(document, 'large', 'steering_wheel'))


def test_compact_default_clears_the_default_widgets():
  document = default_document()
  gear = _box(document, 'compact', GEAR_WIDGET)
  bounds = PROFILES['compact']['bounds']
  assert bounds['x'] <= gear[0] and gear[2] <= bounds['x'] + bounds['width'] and gear[3] <= bounds['y'] + bounds['height']
  for key in ('max_speed', 'steering_wheel', 'torque_bar', 'speed_limit', 'driver_monitor'):
    assert not _overlaps(gear, _box(document, 'compact', key)), key


def _state(document, **changes):
  document['layouts']['large'][GEAR_WIDGET]['enabled'] = True
  document['layouts']['compact'][GEAR_WIDGET]['enabled'] = True
  return replace(sample_state('engaged', document), **changes)


@pytest.fixture
def window():
  owns_context = not rl.is_window_ready()
  if owns_context:
    rl.init_window(128, 128, 'Gear indicator fixture')
  try:
    yield
  finally:
    if owns_context:
      rl.close_window()


@pytest.mark.parametrize('profile', [Profile.LARGE, Profile.COMPACT])
def test_number_top_lines_up_with_the_letter_and_stays_in_the_card(window, profile):
  with BitmapFonts(profile, default_font_directory()) as fonts:
    document = default_document()
    position = document['layouts'][str(profile)][GEAR_WIDGET]
    width, height = widget_size(document, profile, GEAR_WIDGET)
    for shifter, number, manual in (('drive', 4, False), ('drive', 6, True), ('reverse', 1, False), ('park', 0, False)):
      calls = []
      with patch.object(fonts, 'draw', lambda *args, calls=calls: calls.append(args)):
        render_gear(fonts, _state(document, gear_shifter=shifter, gear_number=number, gear_manual=manual))
      drawn = [call for call in calls if call[-1].a == 255 and call[-1].r + call[-1].g + call[-1].b > 0]
      letter, digit = gear_text(shifter, number, manual)
      assert [call[0] for call in drawn] == [letter, *([digit] if digit else [])]
      ink = []
      for text, role, size, x, y, _ in drawn:
        assert role == FontRole.BOLD
        top, bottom = fonts.vertical_ink(text, role, size)
        left, right = fonts.horizontal_ink(text, role, size)
        ink.append((x + left, y + top, x + right, y + bottom))
        assert position['x'] <= x + left and x + right <= position['x'] + width
        assert position['y'] <= y + top and y + bottom <= position['y'] + height
      if digit:
        assert abs(ink[0][1] - ink[1][1]) <= .5  # tops line up
        assert ink[1][3] < ink[0][3]  # the number is shorter than the letter
        assert ink[0][2] < ink[1][0]  # and sits to its right
      color = drawn[0][-1]
      assert (color.r, color.g, color.b) == ((250, 199, 117) if letter == 'M' else (240, 149, 149) if letter == 'R' else (255, 255, 255))


def test_hidden_when_disabled_unknown_or_under_an_alert(window):
  with BitmapFonts(Profile.LARGE, default_font_directory()) as fonts:
    shown = _state(default_document(), gear_shifter='drive', gear_number=3)
    disabled = _state(default_document(), gear_shifter='drive', gear_number=3)
    disabled.customization['layouts']['large'][GEAR_WIDGET]['enabled'] = False
    for state in (disabled, replace(shown, gear_shifter=''), replace(shown, alert=OnroadAlert(size=AlertSize.SMALL)),
                  replace(shown, reverse_driver_camera=True)):
      calls = []
      with patch.object(fonts, 'draw', lambda *args, calls=calls: calls.append(args)):
        render_gear(fonts, state)
      assert calls == []


def test_large_default_clears_a_three_digit_speed(window):
  with BitmapFonts(Profile.LARGE, default_font_directory()) as fonts:
    document = default_document()
    gear_left = document['layouts']['large'][GEAR_WIDGET]['x']
    calls = []
    with patch.object(fonts, 'draw', lambda *args: calls.append(args)):
      CurrentSpeedHud(fonts).render(rl.Rectangle(30, 30, 1800, 1020), _state(document, speed_mps=188 / 2.2369362921, metric=False))
    text, role, size, x, _, _ = next(call for call in calls if call[0] == '188' and call[-1].a == 255)
    assert x + fonts.horizontal_ink(text, role, size)[1] < gear_left
