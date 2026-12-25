"""Display-only path and lane colors, shared by both native UI profiles."""

from functools import lru_cache

from openpilot.starpilot.ui.raylib import rl

from openpilot.starpilot.ui.onroad_customization import ROAD_COLORS
from openpilot.system.ui.lib.shader_polygon import Gradient


def road_style(state, profile: str) -> dict:
  """The saved road colors for one screen, plus ``hidePath`` while the car is stopped and the driver chose to hide it."""
  style = state.customization["roadColors"][profile]
  if state.customization.get("look") == "MZD" and profile == "large":
    from openpilot.starpilot.ui.onroad_mzd import road_style as mzd_road_style
    style = mzd_road_style(state, style)
  return {**style, "hidePath": True} if getattr(state, "standstill", False) and state.customization.get("hidePathStopped") is True else style


def path_mode(style: dict) -> str:
  # "default" predates per-layout path styles; RainbowPath retirement rewrote rainbow users.
  mode = style.get("pathMode", "default")
  return "acceleration" if mode == "default" else mode


def lane_color(style: dict, adjacent: bool, default: rl.Color, probability: float) -> rl.Color:
  color = style.get("pathEdge" if adjacent else "laneLines")
  if color is None:
    return default
  red, green, blue, alpha = _rgba(color)
  return rl.Color(red, green, blue, int(max(0.0, min(0.7, probability)) * alpha))


def _rgba(color: str) -> tuple[int, ...]:
  return tuple(int(color[index:index + 2], 16) for index in (1, 3, 5, 7))


def lead_marker_color(style: dict, opacity: float) -> rl.Color | None:
  color = style.get("leadMarker")
  if color is None:
    return None
  red, green, blue, alpha = _rgba(color)
  return rl.Color(red, green, blue, int(alpha * max(0.0, min(1.0, opacity))))


@lru_cache(maxsize=16)
def solid_gradient(color: str = ROAD_COLORS["path"]) -> Gradient:
  red, green, blue, alpha = _rgba(color)
  return Gradient(start=(0.0, 1.0), end=(0.0, 0.0),
                  colors=[rl.Color(red, green, blue, int(alpha * fade)) for fade in (1.0, 0.55, 0.10)],
                  stops=[0.0, 0.5, 1.0])


def edge_width(style: dict) -> float:
  """Half the width of each edge strip, in meters. The MZD look has a thin line instead of a strip."""
  return 0.02 if style.get("pathEdgeSolid") else 0.09


def edge_fill(style: dict) -> Gradient:
  return edge_gradient(style["pathEdge"], True) if style.get("pathEdgeSolid") else edge_gradient(style["pathEdge"])


@lru_cache(maxsize=16)
def edge_gradient(color: str, solid: bool = False) -> Gradient:
  """``solid`` is for the MZD look, where the edges stay bright until they fade out in the distance."""
  red, green, blue, alpha = _rgba(color)
  return Gradient(start=(0.0, 1.0), end=(0.0, 0.0),
                  colors=[rl.Color(red, green, blue, int(alpha * fade)) for fade in ((1.0, 0.9, 0.25) if solid else (0.4, 0.35, 0.0))],
                  stops=[0.0, 0.5, 1.0])
