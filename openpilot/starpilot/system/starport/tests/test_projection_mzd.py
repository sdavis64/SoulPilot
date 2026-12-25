import copy

import pytest

from openpilot.starpilot.system.starport import projection_mzd as mzd
from openpilot.starpilot.system.starport.projection_layout import (default_layout_for_viewport, layout_metadata_for_viewport, projection_customization,
                                                                   validate_layout_for_viewport)
from openpilot.starpilot.ui.onroad_customization import default_document

VIEWPORT = (1860, 1116)


def layout(**changes):
  return {**default_layout_for_viewport(VIEWPORT), 'look': 'MZD', **changes}


def test_only_800x480_shaped_screens_have_the_look():
  assert layout_metadata_for_viewport(VIEWPORT)['looks'] == ['Classic', 'MZD']
  for viewport in ((2880, 1080), (1920, 1080), (1860, 1395)):
    metadata = layout_metadata_for_viewport(viewport)
    assert 'looks' not in metadata and not set(mzd.KEYS) & set(metadata['widgets']) | set(mzd.KEYS) & set(metadata['widgetOrder'])
    with pytest.raises(ValueError):
      validate_layout_for_viewport({**default_layout_for_viewport(viewport), 'look': 'MZD'}, viewport)


def test_updates_start_on_classic_and_keep_the_saved_layout():
  older = default_layout_for_viewport(VIEWPORT)
  older['widgets']['steering_wheel']['x'] -= 40
  order = layout_metadata_for_viewport(VIEWPORT)['widgetOrder']
  older['widgetOrder'] = [key for key in reversed(order) if key not in (*mzd.KEYS, 'car_exit')] + ['car_exit']
  for key in mzd.KEYS:
    del older['widgets'][key]
  for key in ('look', 'speedColor', 'speedAmber', 'speedRed'):
    del older[key]
  upgraded = validate_layout_for_viewport(older, VIEWPORT)
  assert (upgraded['look'], upgraded['speedColor'], upgraded['speedAmber'], upgraded['speedRed']) == ('Classic', True, 5, 15)
  assert {key: value for key, value in upgraded['widgets'].items() if key not in mzd.KEYS} == older['widgets']
  assert upgraded['widgetOrder'] == [*older['widgetOrder'][:-1], *mzd.KEYS, 'car_exit']
  assert mzd.effective_layout(upgraded) is upgraded


def test_each_look_keeps_its_own_layout():
  document = layout()
  document['widgets']['mzd_speed']['x'] += 50
  document['widgets']['nav_map']['enabled'] = True
  saved = validate_layout_for_viewport(document, VIEWPORT)
  used = mzd.effective_layout(saved)
  assert {key for key, placed in used['widgets'].items() if placed['enabled']} == {*mzd.KEYS, *mzd.SHARED.values(), 'cruise_limits'}
  assert used['widgets']['car_exit']['x'] == saved['widgets']['mzd_exit']['x']
  assert used['widgetOrder'][-1] == 'mzd_exit' and set(used['widgetOrder']) == set(mzd.KEYS)
  assert mzd.effective_layout(used) == used, 'safe to apply twice'
  assert mzd.effective_layout({**saved, 'look': 'Classic'})['widgets'] == saved['widgets']


def test_the_bottom_panel_is_locked_and_exit_is_required():
  moved = layout()
  moved['widgets']['mzd_panel']['y'] -= 5
  with pytest.raises(ValueError):
    validate_layout_for_viewport(moved, VIEWPORT)
  missing = layout()
  missing['widgets']['mzd_exit']['enabled'] = False
  with pytest.raises(ValueError):
    validate_layout_for_viewport(missing, VIEWPORT)


@pytest.mark.parametrize('fields', [{'look': 'Tesla'}, {'speedAmber': 0}, {'speedRed': 31}, {'speedAmber': 5.}, {'speedAmber': 10, 'speedRed': 9},
                                    {'speedColor': 1}])
def test_bad_look_settings_are_rejected(fields):
  with pytest.raises(ValueError):
    validate_layout_for_viewport(layout(**fields), VIEWPORT)


def test_the_screen_gets_the_look_and_speed_colors():
  document = validate_layout_for_viewport(layout(speedAmber=7, speedRed=7), VIEWPORT)
  used = projection_customization(copy.deepcopy(document), default_document())
  assert (used['look'], used['speedColor'], used['speedAmber'], used['speedRed']) == ('MZD', True, 7, 7)
  assert mzd.now_playing_enabled(document)
  document['widgets']['mzd_panel']['enabled'] = False
  assert not mzd.now_playing_enabled(document)
  assert mzd.now_playing_enabled({**document, 'look': 'Classic'}) is document['widgets']['now_playing']['enabled']


def test_every_widget_starts_inside_the_border():
  for key in mzd.KEYS:
    x, y, width, height = mzd.box(VIEWPORT, key)
    assert x >= 30 and y >= 30 and x + width <= 1830 and y + height <= 1086, key
  assert mzd.box(VIEWPORT, mzd.PANEL) == (30, 886, 1800, 200)
