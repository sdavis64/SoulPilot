"""Widget for i-ELOOP, Mazda's abandonware feature (the only other place to see it is a CMU menu). It's a capacitor
stack that gets charged by the wheels and alternator, and it only shows up while there's actually charge in it.

While it's regenerating the tyres and alternator light up, chevrons flow up into the stack and "Regen" pulses. After
that the charge drains into the 12V system (the "12V" cue) until it's back at idle and the widget hides again.

That's too much detail for a small car screen, so StarPort gets a plain 4 bar meter instead.
"""
import math

import numpy as np

from openpilot.starpilot.ui.raylib import rl

from openpilot.starpilot.ui.appearance_preferences import CameraViewChoice
from openpilot.starpilot.ui.onroad_customization import IELOOP_WIDGET, placement, widget_size
from openpilot.starpilot.ui.onroad_state import AlertSize, slc_action_occludes
from openpilot.starpilot.ui.onroad_widget_style import draw_widget_frame
from openpilot.starpilot.ui.presentation import FontRole

# On my car the capacitor idles around 37-40%, but the alternator tops it up to 42-48% while just cruising. Real regen
# goes well past 50%. It shows at SHOW_PERCENT and stays until it drops under HIDE_PERCENT, so it can't flicker in between.
SHOW_PERCENT = 50
HIDE_PERCENT = 45
PLATES = 6
METER_BARS = 4
ITALIC_SHEAR = .2

BLUE = (133, 183, 235)
GLOW = (181, 212, 244)
AMBER = (250, 199, 117)
METER = (92, 178, 255)


def _color(rgb, alpha: float) -> rl.Color:
  return rl.Color(*rgb, max(0, min(255, round(alpha * 255))))


WHITE_LINE = _color((255, 255, 255), .78)
DIM = _color((255, 255, 255), .14)


def charged(state, shown: bool) -> bool:
  """Whether the charge is worth showing, given whether it's on screen already."""
  return bool(state.ieloop_available and state.ieloop_charge_percent >= (HIDE_PERCENT if shown else SHOW_PERCENT))


def meter_bars(charge_level: int) -> int:
  """The car's own 0-6 bar as 1-4. It sits at 1-2 while idling, so 3 (about 50%) is the first bar and 6 (88%) is full."""
  return max(1, min(METER_BARS, charge_level - 2))


def shear_steps(k: float) -> tuple[float, float, float, float]:
  """(a, sx, sy, b) with rotate(a) @ scale(sx, sy) @ rotate(b) == [[1, -k], [0, 1]] (degrees): an x-shear from the
  rotate/scale primitives Raylib's matrix stack has, leaning glyph tops right in y-down screen space."""
  u, s, vt = np.linalg.svd(np.array([[1., -k], [0., 1.]]))
  if np.linalg.det(u) < 0:
    u[:, 1] *= -1
    vt[1, :] *= -1
  return math.degrees(math.atan2(u[1, 0], u[0, 0])), float(s[0]), float(s[1]), math.degrees(math.atan2(vt[1, 0], vt[0, 0]))


class IeloopWidget:
  def __init__(self, meter: bool = False):
    self.meter = meter
    self._shown = False
    self._roll = 0.
    self._last_s: float | None = None

  def render(self, fonts, state) -> None:
    profile = fonts.profile
    position = placement(state.customization, profile, IELOOP_WIDGET)
    now_s = state.observed_ns / 1e9 if state.observed_ns else rl.get_time()
    speed = state.speed_mps or 0.
    if self._last_s is not None and 0 < now_s - self._last_s < 1:
      self._roll += speed * 3.6 * .05 * (now_s - self._last_s)
    self._last_s = now_s
    self._shown = charged(state, self._shown)
    if (not position["enabled"] or not self._shown or state.alert.size != AlertSize.NONE or
        state.appearance.camera_view == CameraViewChoice.DRIVER or state.reverse_driver_camera):
      return
    w, h = widget_size(state.customization, profile, IELOOP_WIDGET)
    x0, y0 = position["x"], position["y"]
    if slc_action_occludes(profile, state, (x0, y0, x0 + w, y0 + h)):
      return
    draw_widget_frame(rl.Rectangle(x0, y0, w, h), state.customization, profile, IELOOP_WIDGET)
    if self.meter:
      self._draw_meter(fonts, state, x0, y0, w, h, profile)
    else:
      self._draw(fonts, state, x0, y0, w, h, now_s, profile)

  def _draw_meter(self, fonts, state, x0, y0, w, h, profile):
    size = h * .27 / profile.font_scale
    left, right = fonts.horizontal_ink("i-ELOOP", FontRole.BOLD, size)
    self._text(fonts, "i-ELOOP", FontRole.BOLD, size, x0 + (w - right + left) / 2, y0 + h * .34, rl.WHITE)
    pad, gap = w * .1, w * .045
    bar = (w - 2 * pad - (METER_BARS - 1) * gap) / METER_BARS
    lit = meter_bars(state.ieloop_charge_level)
    for i in range(METER_BARS):
      rl.draw_rectangle_rounded(rl.Rectangle(x0 + pad + i * (bar + gap), y0 + h * .46, bar, h * .4), .3, 6,
                                _color(METER, 1) if i < lit else DIM)

  def _draw(self, fonts, state, x0, y0, w, h, t, profile):
    on = bool(state.ieloop_regen)
    phase = t * (4 + state.ieloop_regen_level * .6)
    cy, r = y0 + h * .85, h * .1
    line = _color(GLOW, 1) if on else WHITE_LINE
    # Axle, tyres and alternator
    rl.draw_line_ex(rl.Vector2(x0 + w * .1, cy), rl.Vector2(x0 + w * .9, cy), r * .3, _color(GLOW, .35) if on else DIM)
    for tx, side in ((x0 + w * .09, -1), (x0 + w * .91, 1)):
      self._tyre(tx, cy, r, side, on, t, line)
    self._alternator(x0 + w * .5, cy, r * .8, on, line)
    for i in range(4):
      self._chevron(x0 + w * .19 + i * w * .064, cy, r * .85, 'r', on, phase, i)
      self._chevron(x0 + w * .81 - i * w * .064, cy, r * .85, 'l', on, phase, i)
    for i in range(2):
      self._chevron(x0 + w * .5, cy - h * .12 - i * h * .08 * .6, h * .08, 'u', on, phase, i)
    self._stack(x0 + w * .39, y0 + h * .06, w * .22, h * .6, max(0, min(PLATES, state.ieloop_charge_level)), on, t)
    # Labels
    fs = h * .11 / profile.font_scale
    self._italic(fonts, "i-ELOOP", FontRole.BOLD, fs * .85, x0 + w * .05, y0 + h * .14, rl.WHITE)
    self._text(fonts, f"{state.ieloop_charge_percent}%", FontRole.BOLD, fs * 1.3, x0 + w * .05, y0 + h * .14 + h * .176, rl.WHITE)
    right = x0 + w * .95
    if on:
      self._text(fonts, "Regen", FontRole.BOLD, fs * 1.15, right, y0 + h * .17, _color(GLOW, .7 + .3 * abs(math.sin(t * 3))), anchor='end')
    else:
      label_left = self._text(fonts, "12V", FontRole.SEMI_BOLD, fs, right, y0 + h * .17, _color(AMBER, 1), anchor='end')
      ay, ax = y0 + h * .17 - fs * profile.font_scale * .35, label_left - h * .03
      rl.draw_line_ex(rl.Vector2(ax - h * .12, ay), rl.Vector2(ax, ay), max(1., h * .015), _color(AMBER, 1))
      rl.draw_line_ex(rl.Vector2(ax - h * .035, ay - h * .03), rl.Vector2(ax, ay), max(1., h * .015), _color(AMBER, 1))
      rl.draw_line_ex(rl.Vector2(ax - h * .035, ay + h * .03), rl.Vector2(ax, ay), max(1., h * .015), _color(AMBER, 1))

  @staticmethod
  def _text(fonts, text, role, size, x, baseline, color, anchor='start') -> float:
    """Draw with the ink bottom on the baseline; returns the ink's left edge."""
    left, right = fonts.horizontal_ink(text, role, size)
    _, bottom = fonts.vertical_ink(text, role, size)
    px = x - right if anchor == 'end' else x - left
    shadow = rl.Color(0, 0, 0, min(color.a, 170))
    fonts.draw(text, role, size, px + 2, baseline - bottom + 2, shadow)
    fonts.draw(text, role, size, px, baseline - bottom, color)
    return px + left

  def _italic(self, fonts, text, role, size, x, baseline, color):
    if not all(hasattr(rl, name) for name in ('rl_push_matrix', 'rl_pop_matrix', 'rl_translatef', 'rl_rotatef', 'rl_scalef')):
      self._text(fonts, text, role, size, x, baseline, color)
      return
    a, sx, sy, b = shear_steps(ITALIC_SHEAR)
    rl.rl_push_matrix()
    try:
      rl.rl_translatef(x, baseline, 0)
      rl.rl_rotatef(a, 0, 0, 1)
      rl.rl_scalef(sx, sy, 1)
      rl.rl_rotatef(b, 0, 0, 1)
      self._text(fonts, text, role, size, 0, 0, color)
    finally:
      rl.rl_pop_matrix()

  def _tyre(self, x, y, r, side, on, t, line):
    tw, th = r * .82, r * 2.1
    rect = rl.Rectangle(x - tw / 2, y - th / 2, tw, th)
    roundness = .84
    rl.draw_rectangle_rounded(rect, roundness, 8, _color(BLUE, .32) if on else _color((255, 255, 255), .07))
    gap = th / 7
    offset = (self._roll * r * .9) % gap
    tread = _color(GLOW, .75) if on else _color((255, 255, 255), .35)
    inset = tw * .42
    for k in range(-1, 9):
      ty = y - th / 2 + k * gap + offset
      if ty < y - th / 2 + inset * .6 or ty + gap * .35 > y + th / 2 - inset * .6:
        continue
      mid = rl.Vector2(x, ty + gap * .35)
      rl.draw_line_ex(rl.Vector2(x - tw / 2 + r * .06, ty), mid, r * .07, tread)
      rl.draw_line_ex(mid, rl.Vector2(x + tw / 2 - r * .06, ty), r * .07, tread)
    rl.draw_rectangle_rounded_lines_ex(rect, roundness, 8, r * .11, line)
    hub_x = x + tw / 2 if side < 0 else x - tw / 2 - r * .18
    rl.draw_rectangle_rounded(rl.Rectangle(hub_x, y - r * .42, r * .18, r * .84), .4, 4, line)
    if on:
      glow = rl.Rectangle(rect.x - r * .12, rect.y - r * .12, tw + r * .24, th + r * .24)
      rl.draw_rectangle_rounded_lines_ex(glow, roundness, 8, r * .08, _color(GLOW, .25 + .2 * math.sin(t * 5)))

  @staticmethod
  def _alternator(x, y, r, on, line):
    rect = rl.Rectangle(x - r, y - r * .75, 2 * r, 1.5 * r)
    rl.draw_rectangle_rounded(rect, .3, 6, _color(BLUE, .35) if on else _color((255, 255, 255), .07))
    rl.draw_rectangle_rounded_lines_ex(rect, .3, 6, r * .12, line)
    for k in (-.5, 0, .5):
      rl.draw_line_ex(rl.Vector2(x + k * r, y - r * .5), rl.Vector2(x + k * r, y + r * .5), r * .1, line)

  @staticmethod
  def _chevron(x, y, s, direction, on, phase, i):
    color = _color(GLOW, .25 + .75 * ((math.sin(phase - i * 1.1) + 1) / 2)) if on else DIM
    if direction == 'r':
      points = ((x, y - s / 2), (x + s * .45, y), (x, y + s / 2))
    elif direction == 'l':
      points = ((x, y - s / 2), (x - s * .45, y), (x, y + s / 2))
    else:
      points = ((x - s / 2, y), (x, y - s * .45), (x + s / 2, y))
    thick = s * .2
    for a, b in zip(points, points[1:], strict=False):
      rl.draw_line_ex(rl.Vector2(*a), rl.Vector2(*b), thick, color)
    for p in points:
      rl.draw_circle_v(rl.Vector2(*p), thick / 2, color)

  @staticmethod
  def _stack(x, y, w, h, lit, on, t):
    rl.draw_rectangle_rounded_lines_ex(rl.Rectangle(x - w * .06, y - h * .03, w * 1.12, h * 1.05), .16, 6, max(1., w * .025),
                                       _color((255, 255, 255), .35))
    plate = h / PLATES
    for i in range(PLATES):
      py = y + h - (i + 1) * plate + plate * .1
      filled = i < lit
      if filled:
        alpha = .55 + .45 * abs(math.sin(t * 4)) if on and i == lit - 1 else .92
        fill = _color(GLOW if on else BLUE, alpha)
      else:
        fill = DIM
      rl.draw_rectangle_rounded(rl.Rectangle(x, py, w, plate * .8), .35, 6, fill)
      if filled:
        rl.draw_rectangle_rounded(rl.Rectangle(x + w * .06, py + plate * .1, w * .88, plate * .12), 1., 4, _color((255, 255, 255), .35))
