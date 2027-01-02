"""The MZD look for the StarPort screen: where its widgets go and what it changes in the saved layout.

It's drawn for an 800x480 screen, so every size here is in that screen's pixels, measured inside the status border.
Drawing is in ui/onroad_mzd.py.
"""

CLASSIC, MZD = LOOKS = ('Classic', 'MZD')
SCREEN = (800, 480)
BORDER = 30
SHAPE = 1860 / 1116
SHAPE_TOLERANCE = .02

PANEL, SPEED, LIMIT, COMPASS, TOP, MONITOR = 'mzd_panel', 'mzd_speed', 'mzd_limit', 'mzd_compass', 'mzd_top', 'mzd_monitor'
TRIP, IELOOP, PIP_LEFT, PIP_RIGHT, EXIT = 'mzd_trip', 'mzd_ieloop', 'mzd_pip_left', 'mzd_pip_right', 'mzd_exit'

# key: (label, note, (x, y, width, height)), back to front.
WIDGETS = {
  PIP_LEFT: ('Adj Spot Camera Left', 'Same as the Classic look: only shows for a turn signal or a car in the blind spot.', (24, 210, 144, 144)),
  PIP_RIGHT: ('Adj Spot Camera Right', 'Same as the Classic look: only shows for a turn signal or a car in the blind spot.', (632, 202, 144, 144)),
  PANEL: ('Bottom panel', 'Gear, Auto-Steer, the torque bar and Now Playing. Locked to the bottom of the screen.', (0, 389, 800, 91)),
  TRIP: ('Trip', 'Time and distance since the car was started.', (18, 362, 214, 24)),
  IELOOP: ('i-ELOOP', 'Capacitor charge, and whether it is charging or discharging. Hidden while it is empty, and on cars without it.', (612, 356, 170, 32)),
  SPEED: ('Speed and cruise', 'Current speed, with the cruise symbol and set speed next to it.', (16, 9, 180, 114)),
  LIMIT: ('Speed limit', 'A new limit waiting for your answer shows here too, larger.', (18, 125, 62, 77)),
  COMPASS: ('Compass', 'Uses GPS and the gyro, and remembers your direction when you park.', (258, 9, 284, 55)),
  TOP: ('Directions, temperature, clock',
        'Turn directions show under the clock, and as a card once the turn is close. Temperature needs an internet connection.',
        (588, 12, 200, 296)),
  MONITOR: ('Driver monitor', 'Turns amber when you look away.', (735, 5, 52, 52)),
  EXIT: ('Exit to car', "Returns to the car's own screen without disconnecting Android Auto. Always enabled and above other widgets.",
         (572, 7, 43, 43)),
}
KEYS = tuple(WIDGETS)
# These four are the Classic widgets themselves, drawn in this look's places.
SHARED = {EXIT: 'car_exit', MONITOR: 'driver_monitor', PIP_LEFT: 'pip_left', PIP_RIGHT: 'pip_right'}
MONITOR_SIZE = 116
PIP_SIZE = 320
# Where a new speed limit asks for an answer: the Classic notice, over the sign.
CONFIRMATION = {'offset': (-24, -6), 'scale': 130}

# mph over the limit at which the speed turns amber, then red. (min, max)
OVER_LIMIT_RANGE = (1, 30)


def fits(viewport) -> bool:
  """Only screens shaped like 800x480 can have this look."""
  width, height = viewport
  return abs(width / height / SHAPE - 1) <= SHAPE_TOLERANCE


def scale(viewport) -> tuple[float, float]:
  return (viewport[0] - 2 * BORDER) / SCREEN[0], (viewport[1] - 2 * BORDER) / SCREEN[1]


def box(viewport, key) -> tuple[int, int, int, int]:
  """A widget's default rect on the StarPort canvas."""
  sx, sy = scale(viewport)
  x, y, width, height = WIDGETS[key][2]
  if key in (PIP_LEFT, PIP_RIGHT):
    return round(BORDER + (x + width / 2) * sx - PIP_SIZE / 2), round(BORDER + (y + height / 2) * sy - PIP_SIZE / 2), PIP_SIZE, PIP_SIZE
  if key == MONITOR:
    return round(BORDER + (x + width / 2) * sx - MONITOR_SIZE / 2), round(BORDER + (y + height / 2) * sy - MONITOR_SIZE / 2), MONITOR_SIZE, MONITOR_SIZE
  if key == EXIT:
    return round(BORDER + x * sx), round(BORDER + y * sy), 96, 96
  left, top = round(BORDER + x * sx), round(BORDER + y * sy)
  return left, top, round(BORDER + (x + width) * sx) - left, round(BORDER + (y + height) * sy) - top


def metadata(viewport) -> dict:
  widgets = {}
  for key, (label, note, _) in WIDGETS.items():
    x, y, width, height = box(viewport, key)
    widgets[key] = {'label': label, 'kind': key, 'look': MZD, 'width': width, 'height': height, 'colors': {}, 'note': note,
                    'default': {'x': x, 'y': y, 'enabled': True}}
  widgets[PANEL]['bounds'] = {'x': widgets[PANEL]['default']['x'], 'y': widgets[PANEL]['default']['y'],
                              'width': widgets[PANEL]['width'], 'height': widgets[PANEL]['height']}
  widgets[EXIT].update(required=True)  # effective_layout keeps it in front.
  return widgets


def is_mzd(document) -> bool:
  return document is not None and document.get('look') == MZD


def effective_layout(document):
  """The layout as the car screen uses it. In the MZD look every Classic widget is off except the few it shares."""
  if not is_mzd(document):
    return document
  saved = document['widgets']
  widgets = {key: placed if key in WIDGETS else {**placed, 'enabled': False} for key, placed in saved.items()}
  for key, shared in SHARED.items():
    widgets[shared] = {**widgets[shared], **saved[key]}
  widgets['driver_monitor']['size'] = MONITOR_SIZE
  for key in ('pip_left', 'pip_right'):
    widgets[key].update(width=PIP_SIZE, height=PIP_SIZE)
  widgets['car_exit'].update(opacity=100, background=False)
  dx, dy = CONFIRMATION['offset']
  widgets['cruise_limits'] = {**widgets['cruise_limits'], 'enabled': saved[LIMIT]['enabled'], 'x': max(BORDER, saved[LIMIT]['x'] + dx),
                              'y': max(BORDER, saved[LIMIT]['y'] + dy), 'scale': CONFIRMATION['scale']}
  order = [key for key in document.get('widgetOrder', KEYS) if key in WIDGETS and key != EXIT]
  order += [key for key in KEYS if key not in order and key != EXIT]
  return {**document, 'widgets': widgets, 'widgetOrder': [*order, EXIT]}


def now_playing_enabled(document) -> bool:
  key = PANEL if is_mzd(document) else 'now_playing'
  return bool((document or {}).get('widgets', {}).get(key, {}).get('enabled'))
