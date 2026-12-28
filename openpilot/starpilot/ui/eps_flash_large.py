"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

Developer > EPS Firmware on the comma 3. The rows, the log and the questions are ZoomPilot's comma 3X page by Zeph Leggett
(selfdrive/ui/sunnypilot/layouts/settings/eps_flash.py), and both show what eps_flash/view.py decides. SoulPilot draws it
in its own style, as one full-screen page on the navigation stack instead of a sub-panel of Developer:

- what to do next is always open under the firmware row;
- while something runs, and after it ended until the driver has read how, the whole page is that one thing;
- the page is open from the moment it is pushed until it is popped, whatever dialog is over it, and so is its hold;
- the status is read on a stack tick, so a dialog over the page doesn't stop it: the page still closes when the car leaves
  park, and a question that no longer applies goes away.
"""
import html
from collections.abc import Callable

from openpilot.selfdrive.ui.ui_state import device
from openpilot.starpilot.system.eps_flash import view
from openpilot.starpilot.ui.eps_flash_page import EpsFlashController, page_allowed
from openpilot.starpilot.ui.feature_settings_state import FEATURE_BACK_WIDTH, FEATURE_HEADER_HEIGHT
from openpilot.starpilot.ui.presentation import FontRole
from openpilot.starpilot.ui.raylib import rl
from openpilot.starpilot.ui.settings_geometry import (ACCENT, CONTROL_BG, CONTROL_BORDER, CONTROL_PRESSED_BG, PANEL_BG, PANEL_BORDER, PANEL_INNER_BORDER,
                                                      ROW_SEPARATOR, TEXT_MUTED, TEXT_PRIMARY, TEXT_SECONDARY, draw_rounded_fill, draw_rounded_stroke,
                                                      draw_settings_header)
from openpilot.system.ui.lib.application import MousePos, gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.widgets import DialogResult, Widget
from openpilot.system.ui.widgets.button import ButtonStyle
from openpilot.system.ui.widgets.confirm_dialog import ConfirmDialog, alert_dialog
from openpilot.system.ui.widgets.html_render import HtmlModal

LEFT, RIGHT, TOP = 75, 2094, 122
LABEL_SIZE, TEXT_SIZE, BUTTON_SIZE = 50, 38, 42
ROW_H, LINE_H, BUTTON_H = 128, 52, 84
BACK, LEAVE = "back", "leave"      # the page's own two buttons beside view.py's actions


def cap(text: str) -> str:
  """view.py writes card titles and button names in lower case (the comma 4's style)."""
  return text[:1].upper() + text[1:]


def log_html(st: dict | None) -> str:
  """The last operation: how it ended, every step, what happened, where the file is."""
  e = html.escape
  c = view.log_card(st)
  out = [f"<h2>{e(cap(c.title))}</h2>"]
  out += [f"<p>{e(t)}</p>" for t in (c.sub, c.detail) if t]
  rows = view.steps_all(st)
  if rows:
    out.append(f"<h3>{e(tr('Steps'))}</h3>")
    out += [f"<p>{e(label)}{': ' + e(mark) if mark else ''}</p>" for label, mark, _ in rows]
  lines = view.log_lines(st)
  if lines:
    out.append(f"<h3>{e(tr('What happened'))}</h3>")
    out += [f"<p>{e(t)}</p>" for t in lines]
  if (st or {}).get("log"):
    out.append(f"<p>{e(tr('Full log saved on the comma, in eps_flash/logs.'))}</p>")
  return "".join(out)


class EpsFlashPage(Widget):
  def __init__(self, fonts, status_source: Callable[[], dict | None] | None = None, send: Callable[[dict], None] | None = None):
    super().__init__()
    self.fonts = fonts
    self._open = False
    self._ctl = EpsFlashController(lambda: self._open, status_source, send, close=self.close)
    self.rows = view.rows(None)
    self.going: view.Progress | None = None
    self.prompt: view.Prompt | None = None
    self.stoppable = False
    self._buttons: list[tuple[rl.Rectangle, str]] = []      # what can be tapped, as last drawn
    self._pressed: str | None = None
    self._apply()

  # ---- open from the push to the pop
  def show_event(self):
    super().show_event()
    self._open = True
    gui_app.add_nav_stack_tick(self.refresh)
    self._ctl.open()

  def hide_event(self):
    super().hide_event()
    self._open = False
    self._pressed = None
    gui_app.remove_nav_stack_tick(self.refresh)
    self._ctl.hold(False)

  def close(self):
    """The page and any dialog over it."""
    if gui_app.widget_in_stack(self):
      gui_app.pop_widgets_to(self, instant=True)
      gui_app.pop_widget()

  def timed_out(self):
    """Nobody has touched the screen for SCREEN_TIMEOUT_S: the page must not keep the device offroad. Never under a job."""
    if self._open and (self._ctl.stale() or not view.busy(self._ctl.status)):
      self.close()

  # ---- actions
  def act(self, a: str):
    if a == BACK:
      self.close()
    elif a == LEAVE:
      self._ctl.leave()
      self._apply()
    elif a == "log":
      gui_app.push_widget(HtmlModal(text=log_html(self._ctl.status)))
    else:
      self._ctl.act(a, self._ask)

  def _ask(self, a: str, then: Callable[[], None]):
    def done(result):
      # nothing is sent from a closed page
      if result == DialogResult.CONFIRM and self._open:
        then()
    st = self._ctl.status
    dialog = ConfirmDialog(view.confirm(a, st), cap(view.TITLES[a]), callback=done)
    if view.risky(a, st):
      dialog._confirm_button.set_button_style(ButtonStyle.DANGER)
    gui_app.push_widget(dialog)

  # ---- the status
  def refresh(self):
    if self._ctl.poll():
      self._apply()

  def _apply(self):
    st = self._ctl.status
    was = self.going is not None or self.prompt is not None
    self.rows = view.rows(st, self._ctl.stale())
    self.going = self._ctl.progress()
    self.prompt = None if self.going is not None or self._ctl.stale() else view.prompt(st)
    self.stoppable = ("stop", True) in view.buttons(st)
    if self._open and was != (self.going is not None or self.prompt is not None):
      self._pressed = None
      # something started or ended: a dialog over the page asks about what was there before
      if gui_app.widget_in_stack(self):
        gui_app.pop_widgets_to(self, instant=True)

  # ---- drawing
  def _wrap(self, text: str, size: float, width: float) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
      line = ""
      for word in paragraph.split():
        longer = f"{line} {word}" if line else word
        if line and self.fonts.measure(longer, FontRole.NORMAL, size).width > width:
          lines.append(line)
          line = word
        else:
          line = longer
      lines.append(line)
    return lines if text else []

  def _text(self, text: str, size: float, x: float, center: float, color: rl.Color, role: FontRole = FontRole.NORMAL):
    top, bottom = self.fonts.vertical_ink("Ag", role, size)
    self.fonts.draw(text, role, size, x, center - (top + bottom) / 2, color)

  def _paragraph(self, text: str, size: float, x: float, y: float, width: float, line_h: float, color: rl.Color) -> float:
    lines = self._wrap(text, size, width)
    for i, line in enumerate(lines):
      self._text(line, size, x, y + (i + 0.5) * line_h, color)
    return y + len(lines) * line_h

  def _button(self, action: str, label: str, rect: rl.Rectangle, enabled: bool = True, primary: bool = False):
    pressed = enabled and self._pressed == action
    if enabled:
      self._buttons.append((rect, action))
    draw_rounded_fill(rect, CONTROL_PRESSED_BG if pressed else ACCENT if primary and enabled else CONTROL_BG)
    draw_rounded_stroke(rect, CONTROL_BORDER)
    width = self.fonts.measure(label, FontRole.MEDIUM, BUTTON_SIZE).width
    self._text(label, BUTTON_SIZE, rect.x + (rect.width - width) / 2, rect.y + rect.height / 2, TEXT_PRIMARY if enabled else TEXT_MUTED, FontRole.MEDIUM)

  def _row(self, y: float, title: str, value: str, button: tuple[str, str, bool, bool] | None = None, text: str = "") -> float:
    """button: (action, label, enabled, primary). Returns where the next row starts."""
    center = y + ROW_H / 2
    self._text(title, LABEL_SIZE, LEFT, center, TEXT_PRIMARY)
    right = RIGHT
    if button is not None:
      action, label, enabled, primary = button
      width = max(300, self.fonts.measure(label, FontRole.MEDIUM, BUTTON_SIZE).width + 80)
      self._button(action, label, rl.Rectangle(RIGHT - width, center - BUTTON_H / 2, width, BUTTON_H), enabled, primary)
      right -= width + 40
    self._text(value, TEXT_SIZE, right - self.fonts.measure(value, FontRole.NORMAL, TEXT_SIZE).width, center, TEXT_SECONDARY)
    y += ROW_H
    if text:
      y = self._paragraph(text, TEXT_SIZE, LEFT, y - 14, RIGHT - LEFT, LINE_H, TEXT_SECONDARY) + 24
    rl.draw_line(LEFT, int(y) - 1, RIGHT, int(y) - 1, ROW_SEPARATOR)
    return y

  def _render(self, rect: rl.Rectangle):
    self._buttons = []
    rl.draw_rectangle_rec(rect, rl.BLACK)
    shell = rl.Rectangle(10, 10, 2140, 1060)
    draw_rounded_fill(shell, PANEL_BG, radius_px=32)
    draw_rounded_stroke(shell, PANEL_BORDER, radius_px=32)
    draw_rounded_stroke(rl.Rectangle(12, 12, 2136, 1056), PANEL_INNER_BORDER, radius_px=29)
    alone = self.going is not None or self.prompt is not None
    draw_settings_header(self.fonts, False, tr("EPS Firmware"), tr("Developer"), back=not alone)
    if self.going is not None:
      self._draw_progress(self.going)
    elif self.prompt is not None:
      self._draw_prompt(self.prompt)
    else:
      self._buttons.append((rl.Rectangle(20, 12, FEATURE_BACK_WIDTH, FEATURE_HEADER_HEIGHT), BACK))
      self._draw_rows()

  def _draw_rows(self) -> float:
    r, st = self.rows, self._ctl.status
    y = self._row(TOP, tr("Installed"), tr(r.installed))
    y = self._row(y, tr("EPS Firmware"), tr(cap(r.available)), (r.action or "none", tr(cap(r.label)), r.enabled, True), tr(r.text))
    if r.restore is not None:
      y = self._row(y, tr("Restore Stock"), tr("Backup saved"), ("restore_stock", tr("Restore"), bool(r.restore), False))
    if view.note(st):
      y = self._row(y, tr("Backup"), ", ".join((tr("Saved"), tr(view.NOTE_BACKUP[1]))))
    if (st or {}).get("log"):
      y = self._row(y, tr("Last Operation"), view.op_line(st), ("log", tr("Log"), True, False))
    return y

  def _draw_progress(self, p: view.Progress):
    x, w = LEFT + 100, RIGHT - LEFT - 200
    self._text(tr(cap(p.title)), 90, x, 380, TEXT_PRIMARY, FontRole.MEDIUM)
    bar = rl.Rectangle(x, 520, w, 72)
    draw_rounded_fill(bar, CONTROL_BG)
    if p.bar > 0:
      draw_rounded_fill(rl.Rectangle(bar.x, bar.y, max(36.0, bar.width * min(p.bar, 1.0)), bar.height), ACCENT)
    draw_rounded_stroke(bar, CONTROL_BORDER)
    self._paragraph(tr(p.text), 48, x, 640, w, 66, TEXT_SECONDARY)
    if self.stoppable:
      self._button("stop", tr("Stop"), rl.Rectangle(x, 880, 460, 120))

  def _draw_prompt(self, p: view.Prompt):
    x, w = LEFT + 100, RIGHT - LEFT - 200
    self._text(tr(p.title), 90, x, 280, TEXT_PRIMARY, FontRole.MEDIUM)
    self._paragraph(tr(p.text), 52, x, 380, w, 72, TEXT_SECONDARY)
    if not p.leave:
      return
    self._button(LEAVE, tr("Back"), rl.Rectangle(x, 880, w / 2 - 25, 120))
    if p.action is not None:
      self._button(p.action, tr(p.label), rl.Rectangle(x + w / 2 + 25, 880, w / 2 - 25, 120), primary=True)

  # ---- touch: a button acts when the finger goes down and up on it, and it is still there
  def _at(self, pos: MousePos) -> str | None:
    return next((a for r, a in self._buttons if rl.check_collision_point_rec(rl.Vector2(pos.x, pos.y), r)), None)

  def _handle_mouse_press(self, mouse_pos: MousePos):
    self._pressed = self._at(mouse_pos)

  def _handle_mouse_release(self, mouse_pos: MousePos):
    a, self._pressed = self._pressed, None
    if a is not None and a == self._at(mouse_pos):
      self.act(a)


_page: EpsFlashPage | None = None
_watching = False


def _timed_out():
  if _page is not None:
    _page.timed_out()


def open_eps_flash(fonts=None):
  """Developer's button. fonts: the shell's; the stock settings have none, and the page must open there too."""
  global _page, _watching
  if not page_allowed():
    gui_app.push_widget(alert_dialog(tr("Park the car first. Stop and shift to park to continue.")))
    return
  if fonts is None:
    from openpilot.starpilot.ui.presentation import BitmapFonts, Profile, default_font_directory, shared_gui_fonts
    fonts = BitmapFonts(Profile.LARGE, default_font_directory(), shared_fonts=shared_gui_fonts())
  _page = EpsFlashPage(fonts)
  _page.set_rect(rl.Rectangle(0, 0, gui_app.width, gui_app.height))
  if not _watching:
    device.add_interactive_timeout_callback(_timed_out)
    _watching = True
  gui_app.push_widget(_page)
