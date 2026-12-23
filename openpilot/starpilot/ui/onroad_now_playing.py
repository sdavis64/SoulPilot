"""The Android Auto now-playing card; both live rendering and previews use this drawing.

It only shows what is playing. My Mazda doesn't take touches for Android Auto, so there are no buttons.
Cover art, TrackText and scrolling names are adapted from Peter Nguyen's now-playing card.
"""
import time
import unicodedata
from importlib.resources import as_file, files
from typing import NamedTuple

import numpy as np

from openpilot.starpilot.ui.raylib import rl

from openpilot.starpilot.soloist.now_playing import elapsed_ms
from openpilot.starpilot.system.starport.projection_layout import NOW_PLAYING_RADIUS, NOW_PLAYING_WIDGET, now_playing_size
from openpilot.starpilot.ui import clip
from openpilot.starpilot.ui.presentation import FontRole, TextSize

TEXT = rl.Color(250, 245, 245, 255)
MUTED = rl.Color(224, 212, 213, 255)
TRACK_LINE = rl.Color(255, 255, 255, 56)
WASH = (44, 14, 18)

PAD = 28


class Lines(NamedTuple):
  """Text sizes and where each line sits below the card's top; names by their middle, the rest by their top."""
  title: int
  title_y: int
  artist: int
  artist_y: int
  bar_y: int
  time: int


SMALL = Lines(42, 46, 36, 93, 126, 32)
OVER_ART = Lines(54, 134, 40, 187, 220, 32)
NO_ART = Lines(68, 70, 48, 146, 194, 38)  # phone music sends no cover, so the names get its room
BAR_HEIGHT = 14
SCROLL_SPEED = 40
SCROLL_GAP = 60
SCROLL_PAUSE = 2.0
HOLD = 4.0
TRACK_FONTS = {FontRole.SEMI_BOLD: 'Inter-SemiBold.ttf', FontRole.NORMAL: 'Inter-Regular.ttf'}
TRACK_FONT_PX = 48
ASCII = range(32, 127)


def card_rect(placed, track):
  """The rect the card fills, or None."""
  if not placed or not placed['enabled'] or not track or (track['status'] != 'playing' and placed.get('collapse')):
    return None
  return rl.Rectangle(placed['x'], placed['y'], *now_playing_size(placed))


def clock_text(ms):
  minutes, seconds = divmod(max(0, int(ms // 1000)), 60)
  return f'{minutes // 60}:{minutes % 60:02d}:{seconds:02d}' if minutes >= 60 else f'{minutes}:{seconds:02d}'


def scroll_offset(text_width, width, seconds):
  """How far a too-wide line has scrolled left: still for SCROLL_PAUSE, then one pass to where its repeat starts."""
  if text_width <= width:
    return 0.0
  travel = text_width + SCROLL_GAP
  return min(travel, max(0.0, seconds % (SCROLL_PAUSE + travel / SCROLL_SPEED) - SCROLL_PAUSE) * SCROLL_SPEED)


def nfc(text):
  return unicodedata.normalize('NFC', text)


def context_ready(fonts) -> bool:
  """StarPort draws without a window, where Raylib's own flag stays false and nothing would ever be freed."""
  return rl.is_window_ready() or getattr(fonts, '_headless_context', False)


class TrackText:
  """Song and device names. The bitmap atlases hold ASCII only, so other names are drawn from the Inter TTF
  cut to ASCII plus that name's letters, one atlas per slot, replaced when the name changes."""

  def __init__(self, fonts):
    self.fonts = fonts
    self._cut = {}

  def _font(self, text, role, slot):
    covers = getattr(self.fonts, 'covers', None)
    if covers is None or role not in TRACK_FONTS:
      return None
    key = (role, slot)
    cut = self._cut.get(key)
    if cut is None or cut[0] != text:
      self._unload(key)
      self._cut[key] = (text, None if covers(text, role) else self._load(text, role))
    return self._cut[key][1]

  @staticmethod
  def _load(text, role):
    codepoints = sorted({*ASCII, *map(ord, text)})
    glyphs = np.array(codepoints, dtype=np.int32)
    with as_file(files("openpilot.selfdrive").joinpath("assets/fonts", TRACK_FONTS[role])) as path:
      font = rl.load_font_ex(str(path), TRACK_FONT_PX, glyphs, len(codepoints))
    if font.texture.id in (0, rl.get_font_default().texture.id) or font.glyphCount == 0:
      return None
    rl.gen_texture_mipmaps(font.texture)
    rl.set_texture_filter(font.texture, rl.TextureFilter.TEXTURE_FILTER_TRILINEAR)
    rl.release_font_glyph_images(font)
    return font

  def _unload(self, key):
    cut = self._cut.pop(key, None)
    if cut is not None and cut[1] is not None and context_ready(self.fonts):
      rl.rl_draw_render_batch_active()  # draws already queued with this atlas
      rl.unload_font(cut[1])

  def close(self):
    for key in list(self._cut):
      self._unload(key)

  def measure(self, text, role, size, slot=None):
    if (font := self._font(text, role, slot)) is None:
      return self.fonts.measure(text, role, size)
    measured = rl.measure_text_ex(font, text, size * self.fonts.profile.font_scale, 0)  # noqa: TID251
    return TextSize(measured.x, measured.y)

  def draw(self, text, role, size, x, y, color, slot=None):
    if (font := self._font(text, role, slot)) is None:
      self.fonts.draw(text, role, size, x, y, color)
      return
    draw = getattr(rl, "_orig_draw_text_ex", rl.draw_text_ex)
    draw(font, text, rl.Vector2(x, y), size * self.fonts.profile.font_scale, 0, color)


class NowPlayingWidget:
  def __init__(self, fonts, clock=time.time, ticks=time.monotonic):  # noqa: TID251 epoch-ms track anchors
    self.fonts = fonts
    self.text = TrackText(fonts)
    self.clock = clock
    self.ticks = ticks
    self.track = None
    self.artwork: tuple[str, tuple[int, int, bytes] | None] = ('', None)
    self._art = None  # (url, texture or None)
    self._scroll = {}
    self._shown = None
    self.drawn = None  # where the last frame drew the card, or None

  def showing(self):
    """The feed's song, or the last one for HOLD seconds so a skip does not blink the card out."""
    if self.track:
      return self.track
    if self._shown is not None and self.ticks() - self._shown[1] < HOLD:
      return self._shown[0]
    return None

  def close(self):
    self._drop_cover()
    self.text.close()

  def _drop_cover(self):
    if self._art is not None and self._art[1] is not None and context_ready(self.fonts):
      rl.rl_draw_render_batch_active()
      rl.unload_texture(self._art[1])
    self._art = None

  def _cover_texture(self):
    url, data = self.artwork
    if not url and self.track is None and self._art is not None:
      return self._art[1]  # between songs: keep the last cover rather than flash the plain card
    if self._art is not None and self._art[0] == url:
      return self._art[1]
    self._drop_cover()
    texture = None
    if url and data:
      width, height, pixels = data
      texture = rl.load_texture_from_image(rl.Image(None, width, height, 1, rl.PixelFormat.PIXELFORMAT_UNCOMPRESSED_R8G8B8A8))
      if texture.id:
        rl.update_texture(texture, pixels)
        rl.gen_texture_mipmaps(texture)  # car screens shrink the card, often by more than half
        rl.set_texture_filter(texture, rl.TextureFilter.TEXTURE_FILTER_TRILINEAR)
      else:
        texture = None
    self._art = (url, texture)
    return texture

  def _scrolling(self, slot, text, line_width, draw, x, y, width, height):
    """``draw(left)`` once when the line fits ``width``; otherwise scroll it left inside a clip, then repeat."""
    if line_width <= width:
      draw(x)
      return
    now = self.ticks()
    held = self._scroll.get(slot)
    if held is None or held[0] != text:
      held = self._scroll[slot] = (text, now)
    offset = scroll_offset(line_width, width, now - held[1])
    clip.begin_scissor_mode(x, y, width, height)
    try:
      for start in (x - offset, x - offset + line_width + SCROLL_GAP):
        if start < x + width:
          draw(start)
    finally:
      clip.end_scissor_mode()

  def _line(self, text, role, size, x, cy, width, color, slot):
    """One name, vertically centered on ``cy``, scrolling when wider than ``width``."""
    measured = self.text.measure(text, role, size, slot)
    top = cy - measured.height / 2
    self._scrolling(slot, text, measured.width, lambda left: self.text.draw(text, role, size, left, top, color, slot),
                    x, top - 4, width, measured.height + 8)

  def render(self, state):
    self.drawn = None
    placed = state.customization['layouts']['large'].get(NOW_PLAYING_WIDGET)
    if self.track:
      self._shown = (self.track, self.ticks())
    track = self.showing()
    if state.alert.size != 'none' or not placed or not track:
      return
    rect = card_rect(placed, track)
    if rect is None:
      return
    self.drawn = rect
    big = placed.get('size') == 'big'
    cover = self._cover_texture() if big and track.get('source') == 'spotify' else None
    lines = OVER_ART if cover is not None else NO_ART if big else SMALL
    if cover is not None:
      # Already cropped, darkened behind the text and given round corners by the feed.
      rl.draw_texture_pro(cover, rl.Rectangle(0, 0, cover.width, cover.height), rect, rl.Vector2(0, 0), 0, rl.WHITE)
    else:
      rl.draw_rectangle_rounded(rect, min(1.0, 2 * NOW_PLAYING_RADIUS / min(rect.width, rect.height)), 24,
                                rl.Color(*WASH, round(255 * placed.get('opacity', 85) / 100)))
    left, width = rect.x + PAD, rect.width - 2 * PAD
    self._line(nfc(track['title']), FontRole.SEMI_BOLD, lines.title, left, rect.y + lines.title_y, width, TEXT, 'title')
    if artist := nfc(track.get('artist') or track.get('album') or ''):
      self._line(artist, FontRole.NORMAL, lines.artist, left, rect.y + lines.artist_y, width, MUTED, 'artist')
    self._seek_bar(left, rect.y + lines.bar_y, width, lines.time, track)

  def _seek_bar(self, left, y, width, size, track):
    """How far in on the left, how much is left on the right."""
    rl.draw_rectangle_rounded(rl.Rectangle(left, y, width, BAR_HEIGHT), 1.0, 8, TRACK_LINE)
    duration = track.get('durationMs')
    if not duration or not track.get('position'):
      return
    elapsed = min(duration, elapsed_ms(track, self.clock() * 1000))
    if elapsed > 0:
      rl.draw_rectangle_rounded(rl.Rectangle(left, y, max(BAR_HEIGHT, width * elapsed / duration), BAR_HEIGHT), 1.0, 8, TEXT)
    remaining = '-' + clock_text(duration - elapsed)
    self.fonts.draw(clock_text(elapsed), FontRole.NORMAL, size, left, y + 19, MUTED)
    self.fonts.draw(remaining, FontRole.NORMAL, size, left + width - self.fonts.measure(remaining, FontRole.NORMAL, size).width,
                    y + 19, MUTED)
