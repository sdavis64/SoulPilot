"""The StarPort road video's dimming: Vignette and Off."""
from types import SimpleNamespace as NS
import json

import numpy as np
import pytest

from openpilot.common.transformations.camera import DEVICE_CAMERAS, view_frame_from_device_frame
from openpilot.starpilot.system.starport import projection_video as video
from openpilot.starpilot.system.starport.projection_layout import (decode_layout_for_viewport, default_layout_for_viewport,
                                                                   validate_layout_for_viewport)

VIEWPORT = (1860, 1116)
RECT = NS(x=30., y=30., width=1800., height=1056.)
KINDS = NS(SHADER_UNIFORM_VEC2='vec2', SHADER_UNIFORM_VEC4='vec4', SHADER_UNIFORM_INT='int')


def level_camera():
  camera = DEVICE_CAMERAS[('tici', 'ox03c10')].narrow_road.intrinsics
  screen = np.array([[1.1, 0, 930 - 1.1 * camera[0, 2]], [0, 1.1, 600 - 1.1 * camera[1, 2]], [0, 0, 1]])
  return (screen @ camera @ view_frame_from_device_frame).astype(np.float32)


class Shader:
  """Records what is sent to the shader."""
  ShaderUniformDataType = KINDS

  def __init__(self, missing=False):
    self.sent, self.missing, self.names = {}, missing, []

  def get_shader_location(self, _shader, name):
    self.names.append(name)
    return -1 if self.missing else len(self.names) - 1

  def set_shader_value(self, _shader, location, value, kind):
    self.sent[self.names[location]] = (np.array(value), kind)


def apply(look, *, transform=None, choice=None, road_camera=True):
  look.choice = choice or look.choice
  look.apply(road_camera=road_camera, transform=level_camera() if transform is None else transform, rect=RECT,
             picture=NS(x=-150., y=-60., width=2121., height=1329.), coord_scale=1.)


def test_vignette_is_the_default_and_off_leaves_the_picture_alone():
  rl = Shader()
  look = video.VideoLook(rl, 'shader')
  apply(look)
  assert {name: (value.dtype, kind) for name, (value, kind) in rl.sent.items()} == {
    'video_look': (np.int32, 'int'), 'video_view': (np.float32, 'vec4'), 'video_horizon': (np.float32, 'vec2')}
  assert rl.sent['video_look'][0] == [1]
  np.testing.assert_allclose(rl.sent['video_horizon'][0], (.5, 570 / 1800), atol=1e-3)
  np.testing.assert_allclose(rl.sent['video_view'][0], (-.1, -.05, 2121 / 1800, 1329 / 1800), atol=1e-6)
  rl.sent.clear()
  apply(look, choice='Off')
  assert list(rl.sent) == ['video_look'] and rl.sent['video_look'][0] == [0]


def test_the_picture_is_never_dimmed_when_it_is_not_a_placed_road_camera():
  for options in ({'road_camera': False}, {'transform': np.zeros((3, 3), np.float32)}):
    rl = Shader()
    apply(video.VideoLook(rl, 'shader'), **options)
    assert rl.sent['video_look'][0] == [0]
  apply(video.VideoLook(Shader(missing=True), 'shader'))
  apply(video.VideoLook(Shader(), None))  # drawing without a graphics chip


def test_both_camera_shaders_take_the_dimming_after_their_own_colors():
  from openpilot.selfdrive.ui.onroad.cameraview import FRAME_FRAGMENT_SHADER, TEXTURE_FRAGMENT_SHADER
  for source in (FRAME_FRAGMENT_SHADER, TEXTURE_FRAGMENT_SHADER):
    dimmed = video.with_video_look(source)
    assert dimmed.count('void main()') == 1 and dimmed.count('{') == dimmed.count('}')
    main = dimmed.split('void main()')[1]
    assert main.index('fragColor = vec4') < main.index('fragColor.rgb *= video_brightness(fragTexCoord)')
    assert dimmed.index('float video_brightness') < dimmed.index('void main()')
  assert video.with_video_look('something else') == 'something else'


def test_setting_defaults_to_vignette_for_new_and_saved_layouts():
  document = default_layout_for_viewport(VIEWPORT)
  assert document['videoLook'] == 'Vignette'
  older = {key: value for key, value in document.items() if key != 'videoLook'}
  assert validate_layout_for_viewport(older, VIEWPORT) == document
  for choice in video.CHOICES:
    assert decode_layout_for_viewport(json.dumps({**document, 'videoLook': choice}).encode(), VIEWPORT)['videoLook'] == choice
  for bad in ('vignette', '', 3, True, None, []):
    with pytest.raises(ValueError):
      validate_layout_for_viewport({**document, 'videoLook': bad}, VIEWPORT)
  assert validate_layout_for_viewport({**default_layout_for_viewport((1920, 1080)), 'videoLook': 'Off'}, (1920, 1080))['videoLook'] == 'Off'


def test_a_saved_choice_applies_without_reconnecting():
  from openpilot.starpilot.system.starport.projection_onroad import ProjectionOnroad
  view = NS(camera=NS(video=NS(choice='Off')))
  for customization, choice in ((None, 'Vignette'), ({'videoLook': 'Off'}, 'Off'), ({}, 'Vignette')):
    ProjectionOnroad._apply_camera_options(view, customization)
    assert view.camera.video.choice == choice
