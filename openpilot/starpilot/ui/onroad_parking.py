"""Parking distance from the City Brake lidar, for low speed maneuvering. The lidar only reaches a few meters out, but
it sees anything solid, walls included, which the camera can't promise.

Off by default, turn it on in the layout editor. It hides above PARKING_MAX_SPEED, when there's no fresh lidar data or
no target, and when the car says the sensor is blocked. Distances still use the placeholder scale in mazda/lidar.py
until I do the wall calibration.
"""
from openpilot.starpilot.ui.raylib import rl

from openpilot.common.constants import CV
from openpilot.starpilot.ui.appearance_preferences import CameraViewChoice
from openpilot.starpilot.ui.onroad_customization import PARKING_WIDGET, placement, rgba, widget_size
from openpilot.starpilot.ui.onroad_state import AlertSize, slc_action_occludes
from openpilot.starpilot.ui.onroad_widget_style import draw_widget_frame
from openpilot.starpilot.ui.presentation import FontRole, Profile

PARKING_MAX_SPEED = 15 * CV.KPH_TO_MS
# Amber inside CAUTION_M, red inside CLOSE_M (meters)
CAUTION_M = 3.0
CLOSE_M = 1.5
CAUTION_COLOR = (250, 199, 117)
CLOSE_COLOR = (240, 149, 149)
TEXT_INK = .5  # cap height as a fraction of the widget height


def parking_text(state) -> tuple[str, tuple[int, int, int] | None] | None:
  """(text, accent colour or None) to show, or None when the readout is hidden."""
  distance = state.lidar_distance_m
  speed = state.speed_mps
  if (not state.lidar_available or state.lidar_blocked or not 0. < distance < 20. or speed is None or
      not abs(speed) < PARKING_MAX_SPEED):
    return None
  if state.metric:
    text = f"{distance:.1f} m"
  else:
    text = f"{distance * CV.METER_TO_FOOT:.0f} ft"
  accent = CLOSE_COLOR if distance < CLOSE_M else CAUTION_COLOR if distance < CAUTION_M else None
  return text, accent


def render_parking(fonts, state, center_shift: float = 0) -> None:
  profile = fonts.profile
  position = placement(state.customization, profile, PARKING_WIDGET)
  if (not position["enabled"] or state.alert.size != AlertSize.NONE or
      state.appearance.camera_view == CameraViewChoice.DRIVER or state.reverse_driver_camera):
    return
  shown = parking_text(state)
  if shown is None:
    return
  width, height = widget_size(state.customization, profile, PARKING_WIDGET)
  x, y = position["x"] + center_shift, position["y"]
  if slc_action_occludes(profile, state, (x, y, x + width, y + height)):
    return
  draw_widget_frame(rl.Rectangle(x, y, width, height), state.customization, profile, PARKING_WIDGET)

  text, accent = shown
  role = FontRole.BOLD
  top, bottom = fonts.vertical_ink(text, role, 100)
  size = 100 * TEXT_INK * height / max(bottom - top, 1)
  left, right = fonts.horizontal_ink(text, role, size)
  # Shrink it if it's too wide for the box
  if right - left > .9 * width:
    size *= .9 * width / (right - left)
    left, right = fonts.horizontal_ink(text, role, size)
  ink_top, ink_bottom = fonts.vertical_ink(text, role, size)
  px = x + (width - (right - left)) / 2 - left
  py = y + (height - (ink_bottom - ink_top)) / 2 - ink_top
  base = rl.Color(*rgba(state.customization, "text", profile, PARKING_WIDGET))
  color = rl.Color(*accent, base.a) if accent else base
  offset = 2 if profile == Profile.LARGE else 1
  fonts.draw(text, role, size, px + offset, py + offset, rl.Color(0, 0, 0, min(color.a, 170)))
  fonts.draw(text, role, size, px, py, color)
