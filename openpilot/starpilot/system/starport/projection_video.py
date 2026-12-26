"""Dims the top, left and right edges of the StarPort road video, so it's less distracting.

It's part of the camera shader, so the path, lane lines and widgets drawn over the video keep their full brightness.
Positions are in picture widths, from the top left corner of the video.
"""
import numpy as np

CHOICES = VIGNETTE, OFF = ('Vignette', 'Off')

_UNIFORMS = """
  uniform int video_look;
  uniform highp vec4 video_view;
  uniform highp vec2 video_horizon;
  highp float video_brightness(highp vec2 coord) {
    highp vec2 p = video_view.xy + coord * video_view.zw;
    highp vec2 d = vec2((p.x - video_horizon.x) * 2.0, max(0.0, 1.0 - p.y / video_horizon.y));
    return 1.0 - 0.8 * smoothstep(0.35, 1.1, length(d));
  }
"""
_MAIN, _END = 'void main() {', '\n  }\n'


def with_video_look(source: str) -> str:
  """The camera shader with the dimming added after its own colors."""
  head, main, body = source.rpartition(_MAIN)
  body, end, tail = body.rpartition(_END)
  if not main or not end or tail.strip():
    return source  # the shader has a new shape: show the plain video rather than none
  return f'{head}{_UNIFORMS}  {main}{body}\n    if (video_look != 0) {{\n      fragColor.rgb *= video_brightness(fragTexCoord);\n    }}{end}{tail}'


class VideoLook:
  """Sends the chosen look to the camera shader."""

  def __init__(self, rl, shader):
    self.choice = VIGNETTE
    self._rl, self._shader = rl, shader
    self._at = {name: rl.get_shader_location(shader, name) for name in ('video_look', 'video_view', 'video_horizon')} if shader is not None else {}

  def apply(self, *, road_camera: bool, transform, rect, picture, coord_scale: float) -> None:
    """rect is the visible part of the screen, picture is where the whole camera image lands."""
    if self._shader is None or self._at['video_look'] < 0:
      return
    kinds = self._rl.ShaderUniformDataType
    horizon = _horizon(transform, rect) if road_camera and self.choice == VIGNETTE else None
    self._set('video_look', np.array([horizon is not None], np.int32), kinds.SHADER_UNIFORM_INT)
    if horizon is not None:
      self._set('video_view', np.array(((picture.x - rect.x) / rect.width, (picture.y - rect.y) / rect.width,
                                        picture.width * coord_scale / rect.width, picture.height / rect.width), np.float32), kinds.SHADER_UNIFORM_VEC4)
      self._set('video_horizon', np.array(horizon, np.float32), kinds.SHADER_UNIFORM_VEC2)

  def _set(self, name, value, kind) -> None:
    self._rl.set_shader_value(self._shader, self._at[name], value, kind)


def _horizon(transform, rect) -> tuple[float, float] | None:
  """The point straight ahead, kept inside the middle of the picture."""
  x, y, depth = (float(value) for value in transform[:, 0])
  if not depth > 1e-6 or rect.width <= 0 or rect.height <= 0:
    return None
  bottom = rect.height / rect.width
  return (min(.75, max(.25, (x / depth - rect.x) / rect.width)),
          min(.8 * bottom, max(.2 * bottom, (y / depth - rect.y) / rect.width)))
