from types import SimpleNamespace

import pytest

TRACK = {'source': 'spotify', 'status': 'playing', 'title': 'Midnight City', 'artist': 'M83', 'album': '',
         'durationMs': 200000, 'position': {'ms': 50000, 'at': 0, 'speed': 0.0}, 'shuffle': False, 'repeat': 'off',
         'artwork': '', 'device': 'SoulPilot'}
PHONE = {**TRACK, 'source': 'phone', 'shuffle': None, 'repeat': None, 'device': 'Pixel 9'}
COVER = ('https://i.scdn.co/image/a', (580, 290, b'\0' * 580 * 290 * 4))


@pytest.fixture
def widget(monkeypatch):
  from openpilot.starpilot.ui import onroad_now_playing
  from openpilot.starpilot.ui.onroad_now_playing import NowPlayingWidget
  drawn = []
  for name in ('draw_rectangle_rounded', 'draw_texture_pro'):
    monkeypatch.setattr(onroad_now_playing.rl, name, lambda *args, name=name: drawn.append((name, args)))
  texts = []
  fonts = SimpleNamespace(measure=lambda text, role, size: SimpleNamespace(width=len(text) * size * .5, height=size * 1.2),
                          draw=lambda text, *args: texts.append(text))
  return NowPlayingWidget(fonts, clock=lambda: 0.0), drawn, texts


def state(enabled=True, opacity=85, alert='none', collapse=False, y=500, size='big'):
  placed = {'x': 10, 'y': y, 'enabled': enabled, 'opacity': opacity, 'collapse': collapse, 'size': size}
  return SimpleNamespace(alert=SimpleNamespace(size=alert), viewport_width=1860,
                         customization={'layouts': {'large': {'now_playing': placed}}})


def box(rect):
  return rect.x, rect.y, rect.width, rect.height


@pytest.mark.parametrize('track', [TRACK, PHONE])
@pytest.mark.parametrize('size, width', [('big', 580), ('small', 560)])
def test_card_shows_the_song_and_its_times_and_nothing_else(widget, track, size, width):
  card, drawn, texts = widget
  card.track = track
  card.render(state(opacity=50, size=size))
  assert texts == ['Midnight City', 'M83', '0:50', '-2:30']
  background, empty, filled = (args for _, args in drawn)
  assert background[0].width == width and background[3].a == round(255 * .5)
  assert filled[0].width == pytest.approx(empty[0].width * .25)


def test_text_is_readable_after_the_car_screen_shrinks_it():
  from openpilot.starpilot.ui.onroad_now_playing import NO_ART, OVER_ART, SMALL
  shrink = 1920 / 800
  assert min(size for lines in (SMALL, OVER_ART, NO_ART) for size in (lines.title, lines.artist, lines.time)) / shrink >= 13


def test_seek_bar_is_empty_without_a_length_or_position(widget):
  card, drawn, texts = widget
  for change in ({'durationMs': 0}, {'position': None}):
    card.track = {**TRACK, **change}
    texts.clear()
    drawn.clear()
    card.render(state())
    assert texts == ['Midnight City', 'M83'] and len(drawn) == 2


@pytest.mark.parametrize('current', [state(enabled=False), state(alert='full')])
def test_hidden_when_disabled_or_an_alert_is_up(widget, current):
  card, drawn, texts = widget
  card.track = TRACK
  card.render(current)
  assert drawn == [] and texts == [] and card.drawn is None


def test_nothing_drawn_without_a_track(widget):
  card, drawn, texts = widget
  card.render(state())
  assert drawn == [] and texts == []


def test_paused_song_stays_unless_told_to_hide(widget):
  card, drawn, texts = widget
  card.track = {**TRACK, 'status': 'paused'}
  card.render(state())
  assert 'Midnight City' in texts
  drawn.clear()
  card.render(state(collapse=True))
  assert drawn == [] and card.drawn is None


@pytest.mark.parametrize('size, expected', [('big', (10, 500, 580, 290)), ('small', (10, 500, 560, 196))])
@pytest.mark.parametrize('track', [TRACK, PHONE])
def test_card_fills_its_placed_size_and_the_times_fit_inside(widget, size, expected, track):
  from openpilot.starpilot.ui.onroad_now_playing import NO_ART, OVER_ART, SMALL
  card, _, _ = widget
  card.track = track
  card.render(state(size=size))
  assert box(card.drawn) == expected
  for lines in (SMALL,) if size == 'small' else (OVER_ART, NO_ART):
    assert lines.bar_y + 19 + lines.time * 1.2 <= expected[3]


def test_saved_layout_without_a_size_is_small():
  from openpilot.starpilot.ui.onroad_now_playing import card_rect
  placed = state().customization['layouts']['large']['now_playing']
  del placed['size']
  assert box(card_rect(placed, TRACK)) == (10, 500, 560, 196)


def test_scroll_holds_then_runs_one_pass_and_restarts():
  from openpilot.starpilot.ui.onroad_now_playing import SCROLL_GAP, SCROLL_PAUSE, SCROLL_SPEED, scroll_offset
  assert scroll_offset(100, 200, 5.0) == 0.0
  assert scroll_offset(300, 200, SCROLL_PAUSE - .1) == 0.0
  assert scroll_offset(300, 200, SCROLL_PAUSE + 1) == pytest.approx(SCROLL_SPEED)
  cycle = SCROLL_PAUSE + (300 + SCROLL_GAP) / SCROLL_SPEED
  assert scroll_offset(300, 200, cycle + .5) == 0.0


def test_long_title_scrolls_inside_a_clip_and_a_short_one_does_not(widget, monkeypatch):
  from openpilot.starpilot.ui import onroad_now_playing
  card, _, texts = widget
  clips = []
  monkeypatch.setattr(onroad_now_playing.clip, 'begin_scissor_mode', lambda *args: clips.append(args))
  monkeypatch.setattr(onroad_now_playing.clip, 'end_scissor_mode', lambda: clips.append('end'))
  card.track = TRACK
  card.render(state())
  assert clips == []
  title = 'A very long title that will never fit on this card'
  card.track = {**TRACK, 'title': title}
  now = [100.0]
  card.ticks = lambda: now[0]
  texts.clear()
  card.render(state())
  assert texts[:2] == [title, 'M83'] and clips[-1] == 'end'
  now[0] += onroad_now_playing.SCROLL_PAUSE + 34
  texts.clear()
  card.render(state())
  assert texts[:3] == [title, title, 'M83']
  assert clips[0][0] == 10 + 28 and clips[0][2] == 580 - 2 * 28


@pytest.mark.parametrize('ms, shown', [(0, '0:00'), (58_900, '0:58'), (269_000, '4:29'), (3_725_000, '1:02:05')])
def test_times(ms, shown):
  from openpilot.starpilot.ui.onroad_now_playing import clock_text
  assert clock_text(ms) == shown


@pytest.fixture
def textures(monkeypatch):
  from openpilot.starpilot.ui import onroad_now_playing
  rl = onroad_now_playing.rl
  loads, unloads, uploads = [], [], []
  monkeypatch.setattr(rl, 'Image', lambda *args: SimpleNamespace(args=args))
  monkeypatch.setattr(rl, 'load_texture_from_image', lambda image: loads.append(image.args[1:3]) or
                      SimpleNamespace(id=len(loads), width=image.args[1], height=image.args[2]))
  monkeypatch.setattr(rl, 'update_texture', lambda texture, pixels: uploads.append(len(pixels)))
  monkeypatch.setattr(rl, 'set_texture_filter', lambda *args: None)
  monkeypatch.setattr(rl, 'gen_texture_mipmaps', lambda *args: None)
  monkeypatch.setattr(rl, 'is_window_ready', lambda: True)
  monkeypatch.setattr(rl, 'rl_draw_render_batch_active', lambda: None)
  monkeypatch.setattr(rl, 'unload_texture', lambda texture: unloads.append(texture.id))
  return loads, unloads, uploads


def test_cover_is_uploaded_once_drawn_behind_the_text_and_freed(widget, textures):
  loads, unloads, uploads = textures
  card, drawn, texts = widget
  card.track, card.artwork = TRACK, COVER
  card.render(state())
  assert drawn[0][0] == 'draw_texture_pro' and box(drawn[0][1][2]) == (10, 500, 580, 290)
  assert len(drawn) == 3  # the cover replaces the plain background; the seek bar follows
  assert texts == ['Midnight City', 'M83', '0:50', '-2:30']
  card.render(state())
  assert loads == [(580, 290)] and uploads == [580 * 290 * 4]
  card.track, card.artwork = None, ('', None)
  card.render(state())  # held song between tracks keeps its cover
  assert unloads == []
  card.track = TRACK
  card.render(state())
  assert unloads == [1]
  card.close()


def finished_cover(color, size=(300, 300), kind='PNG'):
  import io
  import numpy as np
  from PIL import Image
  from openpilot.starpilot.system.starport.projection_now_playing import decode_cover
  data = io.BytesIO()
  (color if isinstance(color, Image.Image) else Image.new('RGB', size, color)).save(data, kind)
  width, height, pixels = decode_cover(data.getvalue())
  return np.frombuffer(pixels, np.uint8).reshape(height, width, 4).astype(int)


def test_cover_is_its_middle_half_with_round_corners():
  from PIL import Image
  art = Image.new('RGB', (300, 300), (255, 0, 0))
  art.paste((0, 90, 0), (0, 76, 300, 224))  # only the middle half is green
  cover = finished_cover(art)
  assert cover.shape == (290, 580, 4)
  assert (cover[4:-4, :, 1] >= cover[4:-4, :, 0] - 12).all()  # no red from the top and bottom quarters
  assert cover[0, 0, 3] == cover[-1, -1, 3] == 0 and cover[145, 0, 3] == cover[0, 290, 3] == 255


def test_white_cover_is_dimmed_and_dark_behind_the_text():
  cover = finished_cover((255, 255, 255))
  assert cover[2, 290, :3].max() < 130
  assert cover[134:, 290, :3].max() < 45  # from the middle of the title down
  dark = finished_cover((60, 60, 60))
  assert dark[0, 290, 0] == pytest.approx(55, abs=2)  # a dark cover is not turned down further


def test_covers_are_freed_without_a_window(widget, textures, monkeypatch):
  from openpilot.starpilot.ui import onroad_now_playing
  _, unloads, _ = textures
  card, _, _ = widget
  monkeypatch.setattr(onroad_now_playing.rl, 'is_window_ready', lambda: False)
  card.fonts._headless_context = True  # how StarPort draws
  card.track, card.artwork = TRACK, COVER
  card.render(state())
  card.close()
  assert unloads == [1]


@pytest.mark.parametrize('track, size', [(PHONE, 'big'), (TRACK, 'small')])
def test_no_cover_for_phone_music_or_the_small_card(widget, textures, track, size):
  loads, _, _ = textures
  card, drawn, _ = widget
  card.track, card.artwork = track, COVER
  card.render(state(size=size))
  assert loads == [] and not any(name == 'draw_texture_pro' for name, _ in drawn)


class CoveringFonts:
  profile = SimpleNamespace(font_scale=1.0)

  def __init__(self):
    self.drawn = []

  def covers(self, text, role):
    return text.isascii()

  def measure(self, text, role, size):
    return SimpleNamespace(width=len(text) * size * .5, height=size)

  def draw(self, text, *args):
    self.drawn.append(text)


@pytest.fixture
def cut_fonts(monkeypatch):
  from openpilot.starpilot.ui import onroad_now_playing
  loads, unloads, ttf_drawn = [], [], []
  monkeypatch.setattr(onroad_now_playing.TrackText, '_load', staticmethod(lambda text, role: loads.append((text, role)) or f'font:{text}'))
  monkeypatch.setattr(onroad_now_playing.rl, 'is_window_ready', lambda: True)
  monkeypatch.setattr(onroad_now_playing.rl, 'unload_font', unloads.append)
  monkeypatch.setattr(onroad_now_playing.rl, 'rl_draw_render_batch_active', lambda: None)
  monkeypatch.setattr(onroad_now_playing.rl, 'draw_text_ex', lambda font, text, *args: ttf_drawn.append(text))
  monkeypatch.setattr(onroad_now_playing.rl, 'measure_text_ex', lambda font, text, size, spacing: SimpleNamespace(x=len(text) * size * .5, y=size))
  monkeypatch.delattr(onroad_now_playing.rl, '_orig_draw_text_ex', raising=False)
  return onroad_now_playing.TrackText(CoveringFonts()), loads, unloads, ttf_drawn


def test_ascii_names_stay_on_the_bitmap_atlas(cut_fonts):
  from openpilot.starpilot.ui.presentation import FontRole
  text, loads, _, ttf_drawn = cut_fonts
  text.draw('Midnight City', FontRole.SEMI_BOLD, 30, 0, 0, None)
  assert text.fonts.drawn == ['Midnight City'] and loads == [] and ttf_drawn == []


def test_accented_name_is_cut_from_the_ttf_once_and_freed_on_the_next_song(cut_fonts):
  from openpilot.starpilot.ui.presentation import FontRole
  text, loads, unloads, ttf_drawn = cut_fonts
  title = 'Em Về Tinh Khôi'
  for _ in range(3):
    text.measure(title, FontRole.SEMI_BOLD, 30)
    text.draw(title, FontRole.SEMI_BOLD, 30, 0, 0, None)
  assert loads == [(title, FontRole.SEMI_BOLD)] and ttf_drawn == [title] * 3 and text.fonts.drawn == []
  text.draw('Midnight City', FontRole.SEMI_BOLD, 30, 0, 0, None)
  assert unloads == [f'font:{title}'] and text.fonts.drawn == ['Midnight City']
  text.draw('Nắng Ấm Xa Dần', FontRole.NORMAL, 22, 0, 0, None)
  text.close()
  assert unloads == [f'font:{title}', 'font:Nắng Ấm Xa Dần']


def test_failed_ttf_load_falls_back_to_the_atlas(cut_fonts, monkeypatch):
  from openpilot.starpilot.ui import onroad_now_playing
  from openpilot.starpilot.ui.presentation import FontRole
  text, _, unloads, _ = cut_fonts
  monkeypatch.setattr(onroad_now_playing.TrackText, '_load', staticmethod(lambda text, role: None))
  text.draw('Khôi', FontRole.SEMI_BOLD, 30, 0, 0, None)
  text.close()
  assert text.fonts.drawn == ['Khôi'] and unloads == []


def test_decomposed_accents_are_composed_before_drawing(widget):
  import unicodedata
  card, _, texts = widget
  card.track = {**TRACK, 'title': unicodedata.normalize('NFD', 'Về'), 'artist': unicodedata.normalize('NFD', 'Khôi')}
  card.render(state())
  assert texts[:2] == ['Về', 'Khôi']


def test_card_holds_the_last_song_while_the_player_buffers_the_next(widget):
  card, drawn, texts = widget
  now = [100.0]
  card.ticks = lambda: now[0]
  card.track = TRACK
  card.render(state())
  card.track = None
  now[0] += 1
  texts.clear()
  card.render(state())
  assert 'Midnight City' in texts and card.showing() is TRACK
  now[0] += 4
  drawn.clear()
  card.render(state())
  assert drawn == [] and card.showing() is None
