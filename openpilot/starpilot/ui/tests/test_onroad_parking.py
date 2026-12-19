"""Parking distance widget: when it shows, what it says, and its default placement."""
from dataclasses import replace

import pytest

# Imported before any test window exists: importing the onroad widgets inside a test can drop its context.
from openpilot.starpilot.ui.layout_preview_renderer import sample_state
from openpilot.starpilot.ui.onroad_customization import (DEFAULT_WIDGET_ORDER, GEAR_WIDGET, IELOOP_WIDGET, OPTIONAL_WIDGETS, PARKING_WIDGET,
                                                         PROFILES, default_document, widget_size)
from openpilot.starpilot.ui.onroad_parking import CAUTION_COLOR, CLOSE_COLOR, PARKING_MAX_SPEED, parking_text


def _state(**changes):
  values = {'lidar_available': True, 'lidar_distance_m': 4.0, 'lidar_blocked': False, 'speed_mps': 1.0, 'metric': True}
  values.update(changes)
  return replace(sample_state('engaged', default_document()), **values)


@pytest.mark.parametrize('changes,expected', [
  ({}, ('4.0 m', None)),
  ({'metric': False}, ('13 ft', None)),
  ({'lidar_distance_m': 2.0}, ('2.0 m', CAUTION_COLOR)),
  ({'lidar_distance_m': 1.0}, ('1.0 m', CLOSE_COLOR)),
  ({'lidar_available': False}, None),
  ({'lidar_blocked': True}, None),
  ({'lidar_distance_m': 0.}, None),  # no target
  ({'speed_mps': PARKING_MAX_SPEED + .1}, None),
  ({'speed_mps': None}, None),
])
def test_parking_text(changes, expected):
  assert parking_text(_state(**changes)) == expected


def test_registered_optional_and_disabled():
  for profile in PROFILES:
    assert PARKING_WIDGET in PROFILES[profile]['widgets'] and PARKING_WIDGET in DEFAULT_WIDGET_ORDER[profile]
    assert default_document()['layouts'][profile][PARKING_WIDGET]['enabled'] is False
  assert PARKING_WIDGET in OPTIONAL_WIDGETS


def _rect(document, profile, key):
  w, h = widget_size(document, profile, key)
  position = document['layouts'][profile][key]
  return position['x'], position['y'], position['x'] + w, position['y'] + h


def _clear(a, b):
  return a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


@pytest.mark.parametrize('profile,neighbours', [
  ('large', ('current_speed', 'steering_wheel', GEAR_WIDGET, IELOOP_WIDGET)),
  ('compact', ('max_speed', 'speed_limit', 'steering_wheel', 'torque_bar', 'driver_monitor', 'nav_chip', GEAR_WIDGET, IELOOP_WIDGET)),
])
def test_default_clears_its_neighbours(profile, neighbours):
  document = default_document()
  parking = _rect(document, profile, PARKING_WIDGET)
  bounds = PROFILES[profile]['bounds']
  assert bounds['x'] <= parking[0] and parking[2] <= bounds['x'] + bounds['width'] and parking[3] <= bounds['y'] + bounds['height']
  for other in neighbours:
    assert _clear(parking, _rect(document, profile, other)), other
