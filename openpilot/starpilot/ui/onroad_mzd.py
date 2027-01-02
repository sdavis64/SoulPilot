"""The MZD look for StarPort, based on the first generation MZD Connect menus and my 2014 Mazda3's gauge cluster.

White is normal, amber means pay attention, red is the accent and the limit, green means on.
Everything is drawn in 800x480 pixels and scaled to the canvas. Where it all goes is in system/starport/projection_mzd.py.
"""
from functools import lru_cache
import math
from pathlib import Path
import re

import numpy as np

from openpilot.starpilot.system.starport import projection_mzd as layout
from openpilot.starpilot.ui import clip
from openpilot.starpilot.ui.appearance_preferences import CameraViewChoice
from openpilot.starpilot.ui.mzd_drive import DriveInfo, IeloopDirection
from openpilot.starpilot.ui.navigation_state import distance_text
from openpilot.starpilot.ui.onroad_gear import gear_text
from openpilot.starpilot.ui.onroad_ieloop import SHOW_PERCENT
from openpilot.starpilot.ui.onroad_state import AlertSize, manual_slc_confirmation, speed_limit_bounds
from openpilot.starpilot.ui.presentation import FontRole
from openpilot.starpilot.ui.raylib import rl
from openpilot.system.ui.lib.application import GL_VERSION, gui_app

WHITE, SOFT, DIM = (255, 255, 255), (198, 204, 210), (139, 146, 153)
OFF, DARK = (185, 192, 198), (10, 12, 14)
AMBER, RED, GREEN = (255, 176, 32), (255, 59, 63), (61, 219, 128)
IELOOP_EMPTY = 1  # the lowest my car ever reports, and what its own i-ELOOP screen shows with nothing left in it
WARN, LIMIT = .6, .8  # share of the EPS limit where steering turns amber, then red

ASSETS = Path(__file__).with_name('assets') / 'mzd'
SHEETS = {name: str(ASSETS / name) for name in ('art.png', 'panel.png')}
ART_SCALE = 2
# name: (x, y, width, height, padding for its shadow) in art.png, in screen pixels
ART = {
  **{f'D{n}': (4 + 54 * n, 4, 45.779, 70, 4) for n in range(9)}, 'D9': (4, 82, 45.779, 70, 4),
  **{f'd{n}': (57 + 26 * n, 81, 19.619, 30, 3) for n in range(10)}, 'dash': (318, 82, 19.619, 30, 4),
  'mph': (348, 84, 52, 30, 6), 'km/h': (412, 84, 63, 30, 6), 'cruise': (6, 162, 36, 33, 6), 'wheel': (49, 157, 50, 50, 1),
  'note': (101, 157, 40, 40, 1), 'exit': (147, 161, 25, 25, 5), 'clock': (182, 161, 19, 19, 5), 'road': (211, 161, 20, 16, 5),
  'marker': (242, 162, 21, 13, 6), 'tick': (270, 157, 2.8, 13, 1), 'bar': (275, 157, 11, 26, 1), 'bars': (289, 158, 86, 26, 2),
  'dot': (378, 157, 9, 9, 1), 'disc': (389, 157, 52, 52, 1), 'box': (443, 157, 40, 44, 1), 'card': (1, 211, 200, 60, 1),
  'hair': (203, 211, 137, 1.3, 1), 'sign': (345, 214, 60, 74.4, 4), 'ring': (413, 214, 60, 60, 4),
}
DIGIT_PITCH = 406 * 70 / 578
PANEL_FRAMES, PANEL_SIZE, PANEL_TOP = 11, (256, 96), 386
PANEL_TRIM = 4, 2  # empty pixels left off the inner side and top, or the graphics chip blends in the next frame there

# (top, middle, bottom) of the tabs at both ends of the panel
TAB_RED = ((142, 21, 18, 255), (201, 40, 31, 255), (240, 72, 58, 255))
TAB_AMBER = ((138, 86, 0, 255), (202, 136, 18, 255), (255, 176, 32, 255))
TAB_HOT = ((255, 42, 46, 255), (255, 77, 71, 255), (255, 106, 92, 255))
TAB_OFF = ((58, 62, 67, 230), (41, 45, 49, 230), (28, 31, 34, 230))
DIRECTIONS = ('N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW')
NOW_M = 30.
SONG_WIDTH = 142
ROAD_NAME = re.compile(r'\b(?:onto|on|toward|towards)\s+(.+)$', re.IGNORECASE)
PERSON = 'icons_mici/onroad/driver_monitoring/dm_person.png'
CONE = 'icons_mici/onroad/driver_monitoring/dm_cone.png'


@lru_cache(maxsize=256)
def color(rgb, alpha: float = 1.) -> rl.Color:
  return rl.Color(*rgb, max(0, min(255, round(alpha * 255))))


def mix(a, b, amount: float):
  amount = max(0., min(1., amount))
  return tuple(round(x + (y - x) * amount) for x, y in zip(a, b, strict=True))


_smooth: dict[str, rl.Texture] = {}


def sheet(name: str) -> rl.Texture:
  """The artwork is twice the size it's drawn at, so it needs smaller copies to stay smooth. They're made once."""
  texture = gui_app.texture(SHEETS[name])
  if _smooth.get(name) is not texture:
    rl.gen_texture_mipmaps(texture)
    rl.set_texture_filter(texture, rl.TextureFilter.TEXTURE_FILTER_TRILINEAR)
    _smooth[name] = texture
  return texture


def draw_art(name: str, x: float, y: float, tint=None, width: float | None = None, height: float | None = None) -> None:
  left, top, w, h, pad = ART[name]
  sx, sy = 1. if width is None else width / w, 1. if height is None else height / h
  texture = sheet('art.png')
  k = ART_SCALE
  rl.draw_texture_pro(texture, rl.Rectangle((left - pad) * k, (top - pad) * k, (w + 2 * pad) * k, (h + 2 * pad) * k),
                      rl.Rectangle(x - pad * sx, y - pad * sy, (w + 2 * pad) * sx, (h + 2 * pad) * sy), rl.Vector2(0, 0), 0., tint or rl.WHITE)


def fill(x: float, y: float, width: float, height: float, tint) -> None:
  rl.draw_rectangle_rec(rl.Rectangle(x, y, width, height), tint)


class Text:
  """Text placed by its baseline, in screen pixels like the drawing."""
  CAP = .727  # Inter's capital height
  SHADOW = 1.2

  def __init__(self, fonts):
    self.fonts = fonts
    self._scale = {}

  def _fit(self, role):
    if role not in self._scale:
      top, bottom = self.fonts.vertical_ink('H', role, 100)
      unit = self.CAP * 100 / max(1., bottom - top)
      self._scale[role] = unit, bottom / 100 * unit
    return self._scale[role]

  def width(self, text, size, role=FontRole.BOLD) -> float:
    return self.fonts.measure(text, role, size * self._fit(role)[0]).width

  def shorten(self, text, size, role, room) -> str:
    if self.width(text, size, role) <= room:
      return text
    while text and self.width(text + '...', size, role) > room:
      text = text[:-1].rstrip()
    return text + '...'

  def draw(self, text, x, baseline, size, role=FontRole.BOLD, rgb=WHITE, align=0., alpha=1., shadow=True) -> float:
    """``align`` 0 starts at x, .5 centers on it, 1 ends at it. Returns the width."""
    unit, drop = self._fit(role)
    width = self.fonts.measure(text, role, size * unit).width
    x, y = x - width * align, baseline - drop * size
    if shadow:
      self.fonts.draw(text, role, size * unit, x + .4, y + self.SHADOW, color((0, 0, 0), .62 * alpha))
    self.fonts.draw(text, role, size * unit, x, y, color(rgb, alpha))
    return width


VERTEX = GL_VERSION + """
in vec3 vertexPosition;
in vec2 vertexTexCoord;
uniform mat4 mvp;
out vec2 position;
void main() {
  position = vertexTexCoord;
  gl_Position = mvp * vec4(vertexPosition, 1.0);
}
"""
FRAGMENT = GL_VERSION + """
in vec2 position;
out vec4 finalColor;
uniform vec4 geometry; // center, middle radius, half thickness
uniform vec4 backgroundNormals;
uniform vec4 indicatorNormals;
uniform vec4 style; // cap radius, background alpha, indicator alpha, dot radius (0 = none)
uniform vec4 inner; // rgb at the center, signed inverse reach
uniform vec4 outer; // rgb at the end, dot y

float capDistance(vec2 p, vec2 normal) {
  vec2 tangent = vec2(-normal.y, normal.x);
  float radial = abs(dot(p, normal) - geometry.z);
  return length(vec2(dot(p, tangent), max(radial - (geometry.w - style.x), 0.0))) - style.x;
}
float barDistance(vec2 p, vec4 normals, float ringDistance) {
  vec2 tangent0 = vec2(-normals.y, normals.x);
  vec2 tangent1 = vec2(-normals.w, normals.z);
  float sector = max(ringDistance, max(-dot(p, tangent0), dot(p, tangent1)));
  return min(sector, min(capDistance(p, normals.xy), capDistance(p, normals.zw)));
}
float coverage(float distance) {
  return clamp(0.5 - distance / max(fwidth(distance), 0.0001), 0.0, 1.0);
}
vec4 over(vec4 below, vec3 rgb, float alpha) {
  return vec4(rgb * alpha, alpha) + below * (1.0 - alpha);
}
void main() {
  vec2 p = position - geometry.xy;
  float ringDistance = abs(length(p) - geometry.z) - geometry.w;
  float background = barDistance(p, backgroundNormals, ringDistance);
  vec4 result = over(vec4(0.0), vec3(0.039, 0.047, 0.055), coverage(background - 2.0) * 0.62);
  result = over(result, vec3(1.0), coverage(background) * style.y);
  vec3 indicator = mix(inner.rgb, outer.rgb, clamp(p.x * inner.w, 0.0, 1.0));
  result = over(result, indicator, coverage(barDistance(p, indicatorNormals, ringDistance)) * style.z);
  if (style.w > 0.0) {
    float dot = length(vec2(p.x, position.y - outer.w)) - style.w;
    result = over(result, vec3(0.137, 0.153, 0.169), coverage(dot - 0.8));
    result = over(result, vec3(1.0), coverage(dot + 0.8));
  }
  finalColor = vec4(result.rgb / max(result.a, 0.00001), result.a);
}
"""


def bar_colors(effort: float):
  """(center, end) of the filled part. It runs from the center out: white, then amber, then red."""
  if effort < LIMIT - .04:
    return mix(WHITE, AMBER, (effort - WARN) / .12), mix(WHITE, AMBER, (effort - WARN + .06) / .08)
  return mix(AMBER, RED, (effort - LIMIT + .04) / .1), mix(AMBER, RED, (effort - LIMIT + .04) / .05)


class TorqueBar:
  """StarPilot's curved torque bar at 60% of the width. It still swells near the limit, just less."""
  UNIT = 1056 / 240 * (1800 / 1860) * 480 / 1116 * .6
  X, BASE = 400., 464.

  def __init__(self):
    self._shader = None
    self._uniforms = {}
    self._previous = {}

  @staticmethod
  def swell(effort: float) -> float:
    return max(0., min(1., (abs(effort) - .5) * 2))

  def _prepare(self) -> bool:
    if getattr(getattr(rl, 'cpu', None), 'software', False):
      return False
    if self._shader is None:
      shader = rl.load_shader_from_memory(VERTEX, FRAGMENT)
      locations = {name: rl.get_shader_location(shader, name) for name in
                   ('geometry', 'backgroundNormals', 'indicatorNormals', 'style', 'inner', 'outer')}
      if not shader.id or any(location < 0 for location in locations.values()):
        if shader.id and shader.id != rl.rl_get_shader_id_default():
          rl.unload_shader(shader)
        raise RuntimeError('MZD torque bar shader unavailable')
      self._uniforms = {name: (location, np.zeros(4, dtype=np.float32)) for name, location in locations.items()}
      self._previous.clear()
      self._shader = shader
    return True

  def draw(self, torque: float, scale=(1., 1.)) -> None:
    unit, swell = self.UNIT, self.swell(torque)
    thickness, radius, cap = (14 + 16 * swell) * unit, 1200 * unit, 7 * unit
    center = self.BASE + 22 * unit + radius - (22 + 4 * swell * (16 / 42)) * unit
    inset = min(7 * 480 / 1116 * .6, thickness / 2)
    extent = (radius + thickness - inset) * math.sin(math.radians(6.35)) + inset
    half = math.asin((extent - cap) / (radius + thickness - cap))
    middle, end = radius + thickness / 2, half * torque
    root = math.copysign(min(math.asin(cap / middle), abs(end)), torque)
    first, last = min(root, end), max(root, end)
    center_rgb, end_rgb = bar_colors(abs(torque))
    dot = 5.6 * unit if abs(torque) < .5 else 0.
    if not self._prepare():
      self._draw_plain(center, middle, thickness, half, first, last, center_rgb, dot, swell, scale)
      return

    def normals(a, b):
      return math.sin(a), -math.cos(a), math.sin(b), -math.cos(b)
    values = {
      'geometry': (self.X, center, middle, thickness / 2),
      'backgroundNormals': normals(-half, half), 'indicatorNormals': normals(first, last),
      'style': (cap, .24 + .08 * swell, 1. if abs(end) > 1e-4 else 0., dot),
      'inner': (*(channel / 255 for channel in center_rgb), math.copysign(1 / (.65 * extent), torque)),
      'outer': (*(channel / 255 for channel in end_rgb), center - middle),
    }
    left, right = self.X - extent - 5, self.X + extent + 5
    top, bottom = center - radius - thickness - 5, center - radius * math.cos(half) + cap + 5
    rl.begin_shader_mode(self._shader)
    try:
      for name, value in values.items():
        if self._previous.get(name) != value:
          location, pointer = self._uniforms[name]
          pointer[0:4] = value
          rl.set_shader_value(self._shader, location, pointer, rl.ShaderUniformDataType.SHADER_UNIFORM_VEC4)
          self._previous[name] = value
      rl.rl_set_texture(0)
      rl.rl_begin(rl.RL_QUADS)
      for x, y in ((left, top), (left, bottom), (right, bottom), (right, top)):
        rl.rl_tex_coord2f(x, y)
        rl.rl_vertex2f(x, y)
      rl.rl_end()
    finally:
      rl.end_shader_mode()

  def _draw_plain(self, center, middle, thickness, half, first, last, rgb, dot, swell, scale) -> None:
    """Without a graphics chip there are no shaders, so this fills outlines instead."""
    from openpilot.selfdrive.ui.mici.onroad.torque_bar import arc_bar_pts

    def bar(a, b, grow, tint):
      points = arc_bar_pts(middle, thickness + 2 * grow, math.degrees(a) - 90, math.degrees(b) - 90, cap_radius=min(thickness / 2, 7 * self.UNIT) + grow)
      points = np.ascontiguousarray((points + (self.X, center)) * scale + layout.BORDER, dtype=np.float32)
      rl.cpu.polygon(points, np.array([tint.r | tint.g << 8 | tint.b << 16 | tint.a << 24], dtype=np.uint32))

    rl.rl_pop_matrix()  # these outlines take canvas pixels, so step out of the panel's scale
    try:
      rl.cpu.target_raylib()
      bar(-half, half, 2, color(DARK, .62))
      bar(-half, half, 0, color(WHITE, .24 + .08 * swell))
      if last - first > 1e-4:
        bar(first, last, 0, color(rgb))
    finally:
      rl.rl_push_matrix()
      rl.rl_translatef(layout.BORDER, layout.BORDER, 0)
      rl.rl_scalef(*scale, 1)
    if dot:
      draw_art('dot', self.X - dot, center - middle - dot, None, 2 * dot, 2 * dot)

  def close(self) -> None:
    if self._shader is not None and rl.is_window_ready():
      rl.unload_shader(self._shader)
    self._shader = None
    self._uniforms.clear()
    self._previous.clear()


def road_style(state, style: dict) -> dict:
  """White path with red edges while cruise is on, and a fainter path without them for steering only."""
  cruise = state.cruise_active
  result = {**{key: value for key, value in style.items() if key != 'pathEdge'}, 'pathMode': 'color', 'path': '#FFFFFF75' if cruise else '#FFFFFF3B'}
  return {**result, 'pathEdge': '#FF3B3FFF', 'pathEdgeSolid': True} if cruise else result


def speed_color(speed: int | None, limit: int | None, customization: dict, metric: bool = False):
  """White, or amber and red once the speed is far enough over the limit."""
  if speed is None or limit is None or customization.get('speedColor') is not True:
    return WHITE
  over = (speed - limit) / 1.609344 if metric else speed - limit  # The settings are in mph.
  amber, red = customization.get('speedAmber', 5), customization.get('speedRed', 15)
  return RED if over >= red else AMBER if over >= amber else WHITE


def road_name(text: str) -> str:
  """"Turn left onto Main Street" is just "Main Street": the arrow already says the rest."""
  match = ROAD_NAME.search(text)
  return match.group(1) if match else text


def trip_time(seconds: float) -> str:
  minutes = int(seconds // 60)
  return f'{minutes // 60}:{minutes % 60:02d}'


def trip_distance(meters: float, metric: bool) -> str:
  value, unit = (meters / 1000, 'km') if metric else (meters / 1609.344, 'mi')
  return f'{value:.0f} {unit}' if value >= 1000 else f'{value:.1f} {unit}'


def ieloop_charged(state, shown: bool) -> bool:
  """It goes away as soon as the car is down to one bar. At that point the charge wanders between one and two bars,
  so it takes a real charge to bring it back, or it would keep blinking."""
  if not state.ieloop_available or state.ieloop_charge_level <= IELOOP_EMPTY:
    return False
  return shown or state.ieloop_charge_percent >= SHOW_PERCENT


class MzdLook:
  """All the MZD widgets. OnroadView submits one callback per widget, so order and visibility work like Classic's."""

  def __init__(self, fonts, viewport, navigation, now_playing=None, wall_clock=lambda: None):
    self.fonts = fonts
    self.text = Text(fonts)
    self.viewport = viewport
    self.navigation = navigation
    self.now_playing = now_playing
    self.scale = layout.scale(viewport)
    self.boxes = {key: layout.box(viewport, key) for key in layout.KEYS}
    self.torque_bar = TorqueBar()
    self.ieloop = IeloopDirection()
    self._ieloop_shown = False
    self.drive = DriveInfo()
    self.pip_showing = False
    self.wall_clock = wall_clock
    self.weather = None
    self._torque = 0.
    self._torque_at = self._steering_at = None
    self._near = 0
    self._cruise_shift: float | None = None
    self._cruise_at = 0.
    self._scroll = {}

  def settle(self) -> None:
    """A still picture shows the end of every movement."""
    self._torque_at = self._steering_at = self._cruise_shift = None
    self._near = 0
    self.ieloop = IeloopDirection()
    self._ieloop_shown = False

  # ---- one frame

  def submit(self, state, callbacks: dict, monitor=None, content=None) -> None:
    """Add everything that shows right now to ``callbacks``, and give the shared cameras this look's names."""
    for key in (layout.PIP_LEFT, layout.PIP_RIGHT):
      if draw := callbacks.pop(layout.SHARED[key], None):
        callbacks[key] = draw
    self._update(state)
    callbacks.update(self._widgets(state))
    if monitor is not None and self._place(state, layout.MONITOR)['enabled']:
      callbacks[layout.MONITOR] = lambda: monitor(content, state)
    callbacks[layout.EXIT] = lambda: self.exit(state)

  def _widgets(self, state) -> dict:
    """Alerts look the same as in Classic, so the bottom of the screen clears for them."""
    if state.appearance.camera_view == CameraViewChoice.DRIVER or state.reverse_driver_camera or state.alert.size == AlertSize.FULL:
      return {}
    shown = {layout.SPEED: self._speed, layout.LIMIT: self._limit, layout.COMPASS: self._compass, layout.TOP: self._top}
    if state.alert.size == AlertSize.NONE:
      shown.update({layout.PANEL: self._panel, layout.TRIP: self._trip, layout.IELOOP: self._ieloop})
    return {key: self._placed(state, key, draw) for key, draw in shown.items() if self._place(state, key)['enabled']}

  @staticmethod
  def _place(state, key):
    return state.customization['layouts']['large'][key]

  def _placed(self, state, key, draw):
    place, (x, y, _, _) = self._place(state, key), self.boxes[key]

    def render():
      rl.rl_push_matrix()
      try:
        rl.rl_translatef(layout.BORDER + place['x'] - x, layout.BORDER + place['y'] - y, 0)
        rl.rl_scalef(*self.scale, 1)
        draw(state)
      finally:
        rl.rl_pop_matrix()
    return render

  def _update(self, state) -> None:
    now = state.observed_ns / 1e9 if state.observed_ns else rl.get_time()
    if state.lateral_active and state.torque_source_available:
      self._steering_at, target = now, max(-1., min(1., state.torque_utilization))
    else:
      # One stale reading isn't the end of steering, so hold the bar for half a second before letting go of it.
      target = self._torque if self._steering_at is not None and 0 <= now - self._steering_at < .5 else 0.
    elapsed = 0. if self._torque_at is None else max(0., now - self._torque_at)
    self._torque = target if self._torque_at is None or elapsed > 1 else self._torque + (target - self._torque) * min(1., elapsed / (.1 + elapsed))
    self._torque_at = now
    effort = abs(self._torque)
    # Has to drop 4% under a color's start to leave it, so the words don't flicker between two colors.
    self._near = 2 if effort > LIMIT - (.04 if self._near == 2 else 0) else 1 if effort > WARN - (.04 if self._near else 0) else 0
    self._ieloop_shown = ieloop_charged(state, self._ieloop_shown)
    if state.ieloop_available:
      self.ieloop.update(now, state.ieloop_charge_percent, state.ieloop_regen)

  def close(self) -> None:
    self.torque_bar.close()

  def top_fade(self, road) -> None:
    height = round(190 * self.scale[1] / 2)
    x, y, width = int(road.x), int(road.y), int(road.width)
    rl.draw_rectangle_gradient_v(x, y, width, height, color((0, 0, 0), .72), color((0, 0, 0), .396))
    rl.draw_rectangle_gradient_v(x, y + height, width, height, color((0, 0, 0), .396), color((0, 0, 0), 0.))

  # ---- top left

  @staticmethod
  def _digits(value: str, x: float, y: float, small: bool, rgb=WHITE) -> None:
    height, pitch, prefix = (30, 436 * 30 / 578, 'd') if small else (70, DIGIT_PITCH, 'D')
    if len(value) == 3 and value[0] == '1':
      x -= 290 * height / 578  # a 1 only uses the right edge of its cell
    for index, digit in enumerate(value):
      draw_art(prefix + digit, x + index * pitch, y, color(rgb))

  @staticmethod
  def _shown_speed(state) -> int | None:
    speed = state.display_speed_mps
    return None if speed is None else round(speed * (3.6 if state.metric else 2.2369362921))

  def _presented(self, state):
    from openpilot.starpilot.ui.unified_speed_presentation import resolve_unified_speed
    return resolve_unified_speed(state)

  def _speed(self, state) -> None:
    presented, speed = self._presented(state), self._shown_speed(state)
    limit = int(presented.posted_text) if presented.posted_text.isdigit() else None
    rgb = speed_color(speed, limit, state.customization, state.metric)
    if speed is None:
      for x in (20, 20 + DIGIT_PITCH):
        draw_art('dash', x, 13, color(OFF), 45.779, 70)
    else:
      self._digits(str(min(speed, 999)), 20, 13, False, rgb)
    draw_art('km/h' if state.metric else 'mph', 20, 88.1, color(rgb))
    x = 141 + self._cruise_offset(state, speed)
    on = state.cruise_active
    draw_art('cruise', x, 12.6, color(GREEN if on else OFF))
    if on and presented.max_text.isdigit():
      self._digits(presented.max_text, x, 53, True)
    else:
      for index in range(2):
        draw_art('dash', x + index * 436 * 30 / 578, 53, color(OFF))

  def _cruise_offset(self, state, speed: int | None) -> float:
    """The cruise symbol and set speed stay next to the speed: a digit to the left under 10, and out of the way of 200 (km/h)."""
    target = 0. if speed is None or 10 <= speed < 200 else DIGIT_PITCH * -1 if speed < 10 else 35.
    now = state.observed_ns / 1e9 if state.observed_ns else rl.get_time()
    elapsed, self._cruise_at = now - self._cruise_at, now
    if self._cruise_shift is None or not 0 <= elapsed < 1:
      self._cruise_shift = target
    else:
      self._cruise_shift += (target - self._cruise_shift) * min(1., elapsed / .08)
      if abs(target - self._cruise_shift) < .3:
        self._cruise_shift = target
    return self._cruise_shift

  def _limit(self, state) -> None:
    if manual_slc_confirmation(self.fonts.profile, state) or speed_limit_bounds(self.fonts.profile, state) is None:
      return
    text = self._presented(state).posted_text
    if not text.isdigit():
      return
    if state.metric:
      draw_art('ring', 19, 133)
      self.text.draw(text, 49, 172.5 if len(text) < 3 else 171, 27 if len(text) < 3 else 22, rgb=(17, 17, 17), align=.5, shadow=False)
    else:
      draw_art('sign', 19, 126)
      self.text.draw(text, 49, 191.4, 32.4 if len(text) < 3 else 27, rgb=(17, 17, 17), align=.5, shadow=False)

  # ---- top center

  def _compass(self, state) -> None:
    heading = self.drive.heading
    if heading is None:
      return
    # A wide speed or the turn card gets close, so the strip narrows.
    pitch, reach = (1.9, 72) if (self._shown_speed(state) or 0) > 99 else (2.35, 140)
    for step in range(-6, 7):
      angle = round(heading / 15 + step) * 15
      x = 400 + (angle - heading) * pitch
      away = abs(x - 400)
      if away > reach:
        continue
      alpha = 1 - (away / reach) ** 2.6
      if angle % 45:
        draw_art('tick', x - 1.4, 22, color(WHITE, alpha * .6))
      else:
        name = DIRECTIONS[angle % 360 // 45]
        self.text.draw(name, x, 39, 33 if len(name) == 1 else 26.5, rgb=RED if name == 'N' else WHITE, align=.5, alpha=alpha)
    draw_art('marker', 389.5, 47.5, color(RED))

  # ---- top right

  def _card_up(self, state) -> bool:
    """The big turn card, once the turn is close enough to matter. A blind spot camera needs that room more."""
    from openpilot.starpilot.ui.onroad_navigation import maneuver_needed
    nav = state.navigation
    return bool(nav is not None and state.alert.size == AlertSize.NONE and not self.pip_showing and self._place(state, layout.TOP)['enabled'] and
                maneuver_needed(nav, state.speed_mps))

  def _clock_row(self, state):
    """(clock, clock's left edge, temperature, temperature's left edge)"""
    now = self.wall_clock()
    clock = '' if now is None else now.strftime('%H:%M' if state.customization.get('clock24Hour') else '%I:%M')
    clock = clock if state.customization.get('clock24Hour') else clock.lstrip('0')
    reading = state.weather
    if reading is None and self.drive.location is not None:
      if self.weather is None:
        from openpilot.starpilot.ui.weather import WeatherClient
        self.weather = WeatherClient()
      reading = self.weather.observe(self.drive.location)
    temperature = '' if reading is None else (f'{round(reading.temperature_c)}°C' if state.metric else f'{round(reading.temperature_c * 1.8 + 32)}°F')
    clock_x = 726 - (self.text.width(clock, 20.5) if clock else -17)
    # The degree sign isn't in the font sheet, so it's drawn: leave its room.
    return clock, clock_x, temperature, clock_x - 17 - (self._temperature_width(temperature) if temperature else 0)

  def _temperature_width(self, temperature) -> float:
    number, unit = temperature.split('°')
    return self.text.width(number, 20.5, FontRole.MEDIUM) + 8.5 + self.text.width(unit, 20.5, FontRole.MEDIUM)

  def _top(self, state) -> None:
    if self._card_up(state):
      self._turn_card(state, 588, 12, 200)
      return
    clock, clock_x, temperature, temperature_x = self._clock_row(state)
    if clock:
      self.text.draw(clock, clock_x, 35.4, 20.5)
    if temperature:
      number, unit = temperature.split('°')
      x = temperature_x + self.text.draw(number, temperature_x, 35.4, 20.5, FontRole.MEDIUM, SOFT)
      center = rl.Vector2(x + 4, 23.4)
      rl.draw_ring(rl.Vector2(center.x + .4, center.y + 1.2), 1.6, 3.4, 0, 360, 20, color((0, 0, 0), .62))
      rl.draw_ring(center, 1.6, 3.4, 0, 360, 20, color(SOFT))
      self.text.draw(unit, x + 8.5, 35.4, 20.5, FontRole.MEDIUM, SOFT)
    nav = state.navigation
    if nav is not None:
      self._maneuver_icon('arrive' if nav.arrived else nav.maneuver_type, nav.modifier, 586, 60, 46)
      self.text.draw('Arrived' if nav.arrived else distance_text(nav.distance_m, state.metric), 642, 81, 27)
      road = self.text.shorten(road_name(nav.text), 18, FontRole.MEDIUM, 145)
      self.text.draw(road, 642, 103, 18, FontRole.MEDIUM, (238, 241, 243))

  def _maneuver_icon(self, kind, modifier, x, y, size, tint=None) -> None:
    from openpilot.starpilot.ui.navigation_icons import icon_name
    texture = self.navigation._icon(icon_name(kind, modifier))
    rl.draw_texture_pro(texture, rl.Rectangle(0, 0, texture.width, texture.height), rl.Rectangle(x, y, size, size), rl.Vector2(0, 0), 0., tint or rl.WHITE)

  def _turn_card(self, state, x, y, width) -> None:
    from openpilot.starpilot.ui.onroad_navigation import LANES_SHOW_M, THEN_MAX_GAP_M, arrival_time
    nav, center = state.navigation, x + width / 2
    lanes = () if nav.arrived or nav.distance_m > LANES_SHOW_M else nav.lanes
    then = (not nav.arrived and nav.then_type and nav.then_distance_m is not None and
            1 < nav.then_distance_m - nav.distance_m <= THEN_MAX_GAP_M)
    below = 178 + (54 if lanes else 0)
    height = below + (0 if nav.arrived else 30) + (34 if then else 0)
    self._plate(x, y, width, height)
    self._maneuver_icon('arrive' if nav.arrived else nav.maneuver_type, nav.modifier, center - 43, y + 12, 86)
    now = not nav.arrived and nav.distance_m <= NOW_M
    label = 'Arrived' if nav.arrived else 'Now' if now else distance_text(nav.distance_m, state.metric)
    self.text.draw(label, center, y + 140, 38, rgb=AMBER if now else WHITE, align=.5)
    self.text.draw(self.text.shorten(road_name(nav.text), 17.5, FontRole.SEMI_BOLD, width - 16), center, y + 166, 17.5, FontRole.SEMI_BOLD, align=.5)
    if lanes:
      self._lanes(lanes, center, y + 180, width - 16)
    if nav.arrived:
      return
    clock = self.wall_clock()
    left = '' if clock is None else arrival_time(nav.remaining_seconds, clock).split()[0]
    right = distance_text(nav.remaining_distance_m, state.metric)
    room = self.text.width(left, 16, FontRole.MEDIUM) if left else 0
    start = center - (room + (13 if left else 0) + self.text.width(right, 16, FontRole.MEDIUM)) / 2
    base = y + below + 16
    if left:
      self.text.draw(left, start, base, 16, FontRole.MEDIUM, SOFT)
      draw_art('dot', start + room + 5, base - 7.2, color(SOFT), 3, 3)
      start += room + 13
    self.text.draw(right, start, base, 16, FontRole.MEDIUM, SOFT)
    if then:
      self.text.draw('Then', center - 62, base + 33, 16, FontRole.MEDIUM, SOFT)
      self._maneuver_icon(nav.then_type, nav.then_modifier, center - 22, base + 16, 22)
      self.text.draw(distance_text(nav.then_distance_m - nav.distance_m, state.metric), center + 10, base + 33, 16, FontRole.SEMI_BOLD)

  @staticmethod
  def _plate(x, y, width, height) -> None:
    """The card's background: rounded top and bottom from the art, and a plain middle."""
    left, top, w, _, _ = ART['card']
    texture, k, tint, cap = sheet('art.png'), ART_SCALE, color(DARK, .86), 20
    for source, target, tall in ((top, y, cap), (top + 60 - cap, y + height - cap, cap), (top + 25, y + cap, height - 2 * cap)):
      rl.draw_texture_pro(texture, rl.Rectangle(left * k, source * k, w * k, min(tall, cap) * k / (1 if tall == cap else 4)),
                          rl.Rectangle(x, target, width, tall), rl.Vector2(0, 0), 0., tint)

  def _lanes(self, lanes, center, y, room) -> None:
    cell = min(40., (room + 8) / len(lanes) - 8)
    x = center - (len(lanes) * (cell + 8) - 8) / 2
    size = cell * .75
    for active, directions, chosen in lanes:
      draw_art('box', x, y, color(WHITE, 1. if active else .14), cell, 44)
      direction = chosen if active and chosen else (directions[0] if directions else 'straight')
      self._maneuver_icon('turn', direction, x + (cell - size) / 2, y + 22 - size / 2, size, color((17, 17, 17)) if active else color(WHITE, .5))
      x += cell + 8

  def _at_home(self, state, key) -> bool:
    place, (x, y, _, _) = self._place(state, key), self.boxes[key]
    return (place['x'], place['y']) == (x, y)

  def monitor(self, state, renderer) -> None:
    """The driver monitor icon. On the turn card it loses its own circle."""
    place, on_card = self._place(state, layout.MONITOR), self._card_up(state) and self._at_home(state, layout.TOP)
    size = layout.MONITOR_SIZE
    x, y = place['x'] + size / 2, place['y'] + size / 2
    if on_card and self._at_home(state, layout.MONITOR):
      x, y = x + (757 - 761) * self.scale[0], y + (42 - 31) * self.scale[1]
    else:
      draw_art('disc', x - size / 2, y - size / 2, color(DARK, .62), size, size)
    active = renderer.effective_active
    away = active and (renderer.attention_warning or renderer._awareness_unfull or not getattr(renderer, '_face_detected', True))
    art, target = size * 52 / 60, rl.Rectangle(x, y, size * 52 / 60, size * 52 / 60)
    parts = [(PERSON, 0., color(AMBER if away else WHITE, .95 if active else .45))]
    if active:
      parts.append((CONE, renderer._rotation_filter.x - 90, color(AMBER if away else GREEN)))
    for name, turn, tint in parts:
      texture = gui_app.texture(name, 92, 92)
      rl.draw_texture_pro(texture, rl.Rectangle(0, 0, texture.width, texture.height), target, rl.Vector2(art / 2, art / 2), turn, tint)

  def exit(self, state) -> None:
    """Always drawn, inside the spot that takes the touch. Next to the temperature normally, or in the turn card's corner."""
    place = self._place(state, 'car_exit')
    x, y = place['x'] + 48 - 12.5 * self.scale[0], place['y'] + 48 - 12.5 * self.scale[1]
    top = self._place(state, layout.TOP)
    if top['enabled'] and self._at_home(state, layout.TOP) and self._at_home(state, layout.EXIT) and state.alert.size != AlertSize.FULL:
      if self._card_up(state):
        x, y = x + 18 * self.scale[0], y + 5.5 * self.scale[1]
      else:
        _, clock_x, temperature, temperature_x = self._clock_row(state)
        want = (temperature_x if temperature else clock_x - 17) - 34 + (0 if temperature else 9)
        x += max(-8., min(8., want - 581)) * self.scale[0]
    rl.rl_push_matrix()
    try:
      rl.rl_translatef(x, y, 0)
      rl.rl_scalef(*self.scale, 1)
      draw_art('exit', 0, 0, color(WHITE, .75))
    finally:
      rl.rl_pop_matrix()

  # ---- bottom

  def _trip(self, state) -> None:
    if self.drive.trip_seconds is None:
      return
    draw_art('clock', 18.5, 363.5, color(SOFT))
    x = 43 + self.text.draw(trip_time(self.drive.trip_seconds), 43, 379.7, 19)
    if self.drive.trip_meters is not None:
      draw_art('road', x + 15, 365, color(SOFT))
      self.text.draw(trip_distance(self.drive.trip_meters, state.metric), x + 38, 379.7, 19)

  def _ieloop(self, state) -> None:
    if not self._ieloop_shown:
      return
    word, level = self.ieloop.word, max(0, min(6, state.ieloop_charge_level))
    if word in ('REGEN', 'CHARGE'):
      bar, label = (48, 172, 103), (79, 214, 140)
    elif level <= 2:
      bar, label = (214, 139, 12), AMBER
    else:
      bar, label = (190, 197, 202), WHITE
    self.text.draw('i-ELOOP', 685, 369.1, 15, align=1.)
    if word:
      self.text.draw(word, 685, 385.3, 14, rgb=label, align=1.)
    draw_art('bars', 694, 358.9)
    for index in range(level):
      draw_art('bar', 694 + 15 * index, 358.9, color(bar))

  def _panel(self, state) -> None:
    on = state.lateral_active
    amber_tab = self._near == 1 or not self.drive.lanes_found
    tab, icon = ((TAB_OFF, DIM) if not on else (TAB_HOT, WHITE) if self._near == 2 else
                 (TAB_AMBER, (26, 18, 0)) if amber_tab else (TAB_RED, WHITE))
    track = self.now_playing.showing() if self.now_playing is not None else None
    self._glass()
    self._tab(0, tab)
    self._tab(742, TAB_RED if track else TAB_OFF)
    draw_art('wheel', 4, 414, color(icon))
    draw_art('note', 751, 418, color(WHITE if track else DIM))
    self.torque_bar.draw(self._torque, self.scale)
    draw_art('hair', 67, 438)
    self._gear(state)
    self.text.draw('Auto-Steer', 69, 466, 25, rgb=DIM if not on else (GREEN, AMBER, RED)[self._near])
    if track:
      self._song(track)

  def _glass(self) -> None:
    """Both halves of the panel. The line ends where the torque bar does, so it follows the bar as it swells."""
    frame = round(self.torque_bar.swell(self._torque) * (PANEL_FRAMES - 1))
    (width, height), (side, above), k = PANEL_SIZE, PANEL_TRIM, ART_SCALE
    texture = sheet('panel.png')
    x, y = frame % 2 * width * k, (frame // 2 * height + above) * k
    width, height = width - side, height - above
    for left, flip in ((0, 1), (800 - width, -1)):
      rl.draw_texture_pro(texture, rl.Rectangle(x, y, flip * width * k, height * k), rl.Rectangle(left, PANEL_TOP + above, width, height),
                          rl.Vector2(0, 0), 0., rl.WHITE)

  @staticmethod
  def _tab(x, stops) -> None:
    top, middle, bottom = (rl.Color(*stop) for stop in stops)
    rl.draw_rectangle_gradient_v(x, 393, 58, 49, top, middle)
    rl.draw_rectangle_gradient_v(x, 442, 58, 38, middle, bottom)

  def _gear(self, state) -> None:
    shown = gear_text(state.gear_shifter, state.gear_number, state.gear_manual)
    letter, number = shown if shown is not None else ('', '')
    row = 'PRN' + (letter if letter and letter not in 'PRN' else 'D')
    x = 69.
    for name in row:
      if name != letter:
        self.text.draw(name, x, 427.5, 24.13, FontRole.SEMI_BOLD, alpha=.42)
        x += 26.67
        continue
      manual = letter == 'M'
      self.text.draw(name, x, 427.5, 31.75, rgb=AMBER if manual else (255, 143, 143) if letter == 'R' else WHITE)
      if number:
        self.text.draw(number, x + (33 if manual else 26), 427.5, 31.75, rgb=WHITE if manual else RED)
      x += 31.75

  def _song(self, track) -> None:
    from openpilot.starpilot.soloist.now_playing import elapsed_ms
    from openpilot.starpilot.ui.onroad_now_playing import nfc
    self._song_line(nfc(track['title']), 422, 22, FontRole.SEMI_BOLD, WHITE, 'title')
    if artist := nfc(track.get('artist') or track.get('album') or ''):
      self._song_line(artist, 446, 18.5, FontRole.MEDIUM if artist.isascii() else FontRole.NORMAL, (223, 228, 232), 'artist')
    duration = track.get('durationMs')
    if not duration or not track.get('position'):
      return
    done = max(0., min(1., elapsed_ms(track, self.now_playing.clock() * 1000) / duration))
    fill(590, 460, 141, 4, color(WHITE, .32))
    fill(590, 460, 141 * done, 4, color(WHITE))
    draw_art('dot', 590 + 141 * done - 4.5, 457.5, color(RED))

  def _song_line(self, text, baseline, size, role, rgb, slot) -> None:
    """One name against the tab. A longer one scrolls, the same way as in the Classic now playing card."""
    from openpilot.starpilot.ui.onroad_now_playing import SCROLL_GAP, scroll_offset
    # These fonts also cover names in other alphabets.
    names, (unit, drop) = self.now_playing.text, self.text._fit(role)
    width, y = names.measure(text, role, size * unit, slot).width, baseline - drop * size

    def draw(x):
      names.draw(text, role, size * unit, x + .4, y + Text.SHADOW, color((0, 0, 0), .62), slot)
      names.draw(text, role, size * unit, x, y, color(rgb), slot)
    if width <= SONG_WIDTH:
      draw(731 - width)
      return
    now = self.now_playing.ticks()
    held = self._scroll.get(slot)
    if held is None or held[0] != text:
      held = self._scroll[slot] = text, now
    offset = scroll_offset(width * self.scale[0], SONG_WIDTH * self.scale[0], now - held[1]) / self.scale[0]
    left, (sx, sy) = 731 - SONG_WIDTH, self.scale
    clip.begin_scissor_mode(layout.BORDER + left * sx, layout.BORDER + (baseline - size) * sy, SONG_WIDTH * sx, size * 1.35 * sy)
    try:
      for x in (left - offset, left - offset + width + SCROLL_GAP / sx):
        if x < 731:
          draw(x)
    finally:
      clip.end_scissor_mode()
