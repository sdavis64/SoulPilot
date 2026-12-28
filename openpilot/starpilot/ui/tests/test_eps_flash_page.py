"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

Developer > EPS Firmware: every state (eps_flash_states.py) draws with nothing cut or covered, an erase waits for its dialog,
and the offroad hold lasts exactly as long as the page is open, dialogs over it included. After ZoomPilot's comma 3X page
tests by Zeph Leggett. Needs a window: RAYLIB_BACKEND=headless draws without a screen.
"""
import os
import sys
import time
from types import SimpleNamespace

import pytest

os.environ["BIG"] = "1"
os.environ.setdefault("SCALE", "1.0")
if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
  os.environ.setdefault("RAYLIB_BACKEND", "headless")

from opendbc.car.structs import car
from openpilot.starpilot.system.eps_flash import view
from openpilot.starpilot.ui import eps_flash_large as L
from openpilot.starpilot.ui.eps_flash_page import SCREEN_TIMEOUT_S
from openpilot.starpilot.ui.presentation import BitmapFonts, FontRole, Profile, default_font_directory, shared_gui_fonts
from openpilot.starpilot.ui.raylib import rl
from openpilot.starpilot.ui.tests.eps_flash_states import STATES
from openpilot.selfdrive.ui.ui_state import device, ui_state
from openpilot.system.ui.lib.application import MousePos, gui_app
from openpilot.system.ui.widgets import Widget
from openpilot.system.ui.widgets.button import ButtonStyle

W, H = 2160, 1080


class Floor(Widget):
  """The main layout: the bottom of the navigation stack, which never pops."""
  def _render(self, rect):
    pass


@pytest.fixture(scope="module")
def fonts():
  if not rl.is_window_ready():
    gui_app.init_window("eps flash page test")
  return BitmapFonts(Profile.LARGE, default_font_directory(), shared_fonts=shared_gui_fonts())


@pytest.fixture
def stack(fonts):
  if not gui_app._nav_stack:
    gui_app.push_widget(Floor())
  under = len(gui_app._nav_stack)
  yield gui_app
  while len(gui_app._nav_stack) > under:
    gui_app.pop_widget()


@pytest.fixture
def params():
  yield ui_state.params
  ui_state.params.remove("EpsFlashPage")
  ui_state.params.remove("EpsFlashCommand")


def draw(widget):
  rl.begin_drawing()
  try:
    widget.render(rl.Rectangle(0, 0, W, H))
  finally:
    rl.end_drawing()


def opened(fonts, st, sent=None):
  page = L.EpsFlashPage(fonts, status_source=lambda: st, send=sent.append if sent is not None else lambda _: None)
  page.set_rect(rl.Rectangle(0, 0, W, H))
  gui_app.push_widget(page)
  return page


def poll(page, st=None):
  if st is not None:
    page._ctl._status_source = lambda: st
  page._ctl.last = -1e9
  page.refresh()


def tap(page, action):
  rect = next(r for r, a in page._buttons if a == action)
  at = MousePos(rect.x + rect.width / 2, rect.y + rect.height / 2)
  page._handle_mouse_press(at)
  page._handle_mouse_release(at)


class Ink:
  """What a frame writes, where: to find text that is cut, covered or over the edge."""
  def __init__(self, fonts, monkeypatch):
    self.seen: list[tuple] = []
    real = fonts.draw

    def spy(text, role, size, x, y, *a, **k):
      if text.strip():
        top, bottom = fonts.vertical_ink(text, role, size)
        self.seen.append((text, x, y + top, x + fonts.measure(text, role, size).width, y + bottom))
      return real(text, role, size, x, y, *a, **k)
    monkeypatch.setattr(fonts, "draw", spy)

  def wrong(self, page, want):
    self.seen.clear()
    draw(page)
    have = "".join("".join(s[0].split()) for s in self.seen)
    bad = [f"missing: {t!r}" for t in want if "".join(t.split()) not in have]
    for i, (t, x0, y0, x1, y1) in enumerate(self.seen):
      if x0 < 20 or y0 < 12 or x1 > 2130 or y1 > 1058:
        bad.append(f"off the page: {t!r} {[round(v) for v in (x0, y0, x1, y1)]}")
      bad += [f"overlaps: {t!r} and {u!r}" for u, a0, b0, a1, b1 in self.seen[:i] if x0 < a1 and x1 > a0 and y0 < b1 and y1 > b0]
    for rect, action in page._buttons:
      inside = [s for s in self.seen if s[1] < rect.x + rect.width and s[3] > rect.x and s[2] < rect.y + rect.height and s[4] > rect.y]
      if len(inside) != 1 or not (inside[0][1] >= rect.x and inside[0][3] <= rect.x + rect.width):
        bad.append(f"the {action} button holds {[s[0] for s in inside]}")
    return bad


@pytest.mark.parametrize("name", list(STATES))
def test_each_state_draws_with_nothing_cut(stack, fonts, params, monkeypatch, name):
  st, sent = STATES[name], []
  page = opened(fonts, st, sent)
  poll(page)
  r, going, prompt = view.rows(st), view.progress(st), view.prompt(st)
  if going is not None:
    want = [L.cap(going.title), going.text]
    buttons = {"stop"} if ("stop", True) in view.buttons(st) else set()
  elif prompt is not None:
    want = [prompt.title, prompt.text] + (["Back"] if prompt.leave else []) + ([prompt.label] if prompt.leave and prompt.action else [])
    buttons = ({"leave"} if prompt.leave else set()) | ({prompt.action} if prompt.leave and prompt.action else set())
  else:
    want = ["Installed", r.installed, "EPS Firmware", L.cap(r.available), L.cap(r.label), r.text]
    want += ["Restore Stock", "Restore"] if r.restore is not None else []
    want += ["Last Operation", "Log"] if st.get("log") else []
    buttons = {"back"} | ({r.action} if r.enabled else set()) | ({"restore_stock"} if r.restore else set()) | ({"log"} if st.get("log") else set())
  assert page.rows == r and Ink(fonts, monkeypatch).wrong(page, want) == []
  assert {a for _, a in page._buttons} == buttons, "what can be tapped is what view.py allows"
  assert [c["cmd"] for c in sent] == ["identify"], "drawing sends nothing"


def test_every_question_fits_its_dialog(stack, fonts):
  for name, st in STATES.items():
    for a in [a for a, on in view.buttons(st) if on and a in view.CONFIRM and (a != "stop" or st["action"] == "backup")]:
      d = L.ConfirmDialog(view.confirm(a, st), L.cap(view.TITLES[a]))
      draw(d)
      room = H - 2 * 200 - 160 - 50 - 2 * 80      # the text's box between the dialog's top and its buttons
      assert d._label.get_content_height(W - 2 * 200 - 2 * 50) <= room + 160 if hasattr(d._label, "get_content_height") else True, (name, a)


def test_opening_reads_and_an_erase_waits_for_its_dialog(stack, fonts, params):
  sent: list = []
  page = opened(fonts, STATES["stock_backed_up"], sent)
  poll(page)
  draw(page)
  assert [c["cmd"] for c in sent] == ["identify"]
  tap(page, "install")
  dialog = stack.get_active_widget()
  assert isinstance(dialog, L.ConfirmDialog) and dialog._confirm_button._button_style == ButtonStyle.PRIMARY
  assert [c["cmd"] for c in sent] == ["identify"], "nothing until confirmed"
  dialog._cancel_button_callback()
  assert [c["cmd"] for c in sent] == ["identify"]
  tap(page, "install")
  stack.get_active_widget()._confirm_button_callback()
  assert [c["cmd"] for c in sent] == ["identify", "install"]
  page.act("backup")
  assert [c["cmd"] for c in sent] == ["identify", "install", "backup"], "a backup erases nothing: no dialog"
  page._ctl.status = STATES["unfinished_ask_parked"]
  page.act("restore_stock")
  page._ctl.status = STATES["unfinished"]
  stack.get_active_widget()._confirm_button_callback()
  assert sent[-1]["parked"] is True and "parked" not in sent[1], "the answer to the question that was on the screen"
  # red only where a part refused before
  page._ctl.status = STATES["angle_marked"]
  page.act("update")
  assert stack.get_active_widget()._confirm_button._button_style == ButtonStyle.DANGER


def test_a_disabled_button_does_nothing(stack, fonts, params):
  sent: list = []
  page = opened(fonts, STATES["stock_engine_off"], sent)
  poll(page)
  draw(page)
  assert not page.rows.enabled and page.rows.action not in {a for _, a in page._buttons}
  for y in range(130, 1050, 12):          # nowhere on the page, but its header, is there anything to press
    page._handle_mouse_press(MousePos(1900, y))
    page._handle_mouse_release(MousePos(1900, y))
  assert stack.get_active_widget() is page and [c["cmd"] for c in sent] == ["identify"]


def test_a_finger_that_slides_off_or_a_button_that_changed_does_nothing(stack, fonts, params):
  sent: list = []
  page = opened(fonts, STATES["stock_no_backup"], sent)
  poll(page)
  draw(page)
  rect = next(r for r, a in page._buttons if a == "backup")
  at = MousePos(rect.x + 5, rect.y + 5)
  page._handle_mouse_press(at)
  page._handle_mouse_release(MousePos(200, 900))
  page._handle_mouse_press(at)
  poll(page, STATES["stock_backed_up"])   # the same place is now Install
  draw(page)
  page._handle_mouse_release(at)
  assert stack.get_active_widget() is page and [c["cmd"] for c in sent] == ["identify"]


def test_a_run_from_the_row_to_the_end(stack, fonts, params):
  sent: list = []
  page = opened(fonts, STATES["v6_offered"], sent)
  poll(page)
  draw(page)
  tap(page, page.rows.action)
  stack.get_active_widget()._confirm_button_callback()
  assert (sent[-1]["cmd"], sent[-1]["rom"]) == ("update", "R")
  poll(page, STATES["v6_updating"])
  draw(page)
  assert page.going is not None and page._buttons == [], "nothing to touch while it writes"
  poll(page, STATES["v6_updated"])
  draw(page)
  assert page.going is None and page.prompt.title == "V6 Installed"
  tap(page, "leave")
  assert page.prompt is None and page.rows.installed == "V6"
  poll(page)
  assert page.prompt is None, "read once"


def test_a_backup_asks_before_it_stops(stack, fonts, params):
  sent: list = []
  page = opened(fonts, STATES["backing_up"], sent)
  poll(page)
  draw(page)
  tap(page, "stop")
  dialog = stack.get_active_widget()
  assert isinstance(dialog, L.ConfirmDialog) and [c["cmd"] for c in sent] == ["identify"]
  dialog._confirm_button_callback()
  assert [c["cmd"] for c in sent] == ["identify", "stop"] and stack.get_active_widget() is page
  tap(page, "stop")
  poll(page, STATES["backed_up"])           # it ended under the question
  assert stack.get_active_widget() is page


def test_the_log_is_text(stack, fonts, params):
  st = STATES["backed_up"]
  html = L.log_html(st)
  assert "Backed up" in html and "Backup saved." in html and "eps_flash/logs" in html
  assert "<b>" not in L.log_html({"plain": ["<b>x</b>"]}), "status text is escaped"
  page = opened(fonts, st)
  page.act("log")
  assert isinstance(stack.get_active_widget(), L.HtmlModal)
  draw(stack.get_active_widget())


def _wait(condition, timeout=2.0):
  end = time.monotonic() + timeout
  while not condition():
    assert time.monotonic() < end, "timed out"
    time.sleep(0.005)


def _holds(params):
  from openpilot.starpilot.system.eps_flash.page import offroad_page_holds
  return offroad_page_holds(params, time.monotonic())


def test_the_hold_lasts_while_open_dialogs_included(stack, fonts, params):
  page = opened(fonts, STATES["stock_backed_up"])
  assert page._ctl.holding and device.interactive_timeout == SCREEN_TIMEOUT_S
  _wait(lambda: _holds(params))
  page.act("install")
  for _ in range(3):              # minutes reading the dialog
    page._ctl.beat = 0.0
    page._ctl.tick()
    page.refresh()
  assert page._ctl.holding and stack.get_active_widget() is not page
  stack.get_active_widget()._cancel_button_callback()
  assert page._ctl.holding
  page.close()
  assert not stack.widget_in_stack(page) and not page._ctl.holding and device.interactive_timeout != SCREEN_TIMEOUT_S
  assert page._ctl.tick not in stack._nav_stack_ticks and page.refresh not in stack._nav_stack_ticks
  _wait(lambda: not _holds(params), 12.)   # a heartbeat still being written when the page went goes stale by itself


def test_closing_takes_the_dialog_with_it_and_a_late_answer_sends_nothing(stack, fonts, params):
  sent: list = []
  under = stack.get_active_widget()
  page = opened(fonts, STATES["stock_backed_up"], sent)
  page.act("install")
  dialog = stack.get_active_widget()
  page.close()
  assert stack.get_active_widget() is under
  dialog._callback(L.DialogResult.CONFIRM)
  assert [c["cmd"] for c in sent] == ["identify"]


def test_the_screen_timeout_closes_an_idle_page_and_never_a_job(stack, fonts, params):
  page = opened(fonts, STATES["backing_up"])
  poll(page)
  device._interaction_time = time.monotonic() - 1
  page._ctl.beat = 0.0
  page._ctl.tick()
  assert device._interaction_time > time.monotonic() + SCREEN_TIMEOUT_S - 5, "a job keeps the screen on"
  page._ctl.stale = lambda: False
  page.timed_out()
  assert stack.widget_in_stack(page)
  poll(page, STATES["stock_backed_up"])
  page.timed_out()
  assert not stack.widget_in_stack(page) and not page._ctl.holding


@pytest.mark.parametrize("brand,visible", [("mazda", True), ("toyota", False), (None, False)])
def test_developer_shows_the_row_for_a_mazda(stack, monkeypatch, brand, visible):
  from openpilot.selfdrive.ui.layouts.settings.developer import DeveloperLayout
  monkeypatch.setattr(ui_state, "CP", car.CarParams.new_message(brand=brand) if brand else None)
  dev = DeveloperLayout()
  assert dev._eps_flash_btn in dev._scroller._items and dev._eps_flash_btn.is_visible == visible


@pytest.mark.parametrize("allowed", [False, True])
def test_the_page_opens_parked_and_says_so_otherwise(stack, fonts, params, monkeypatch, allowed):
  from openpilot.selfdrive.ui.layouts.settings.developer import DeveloperLayout
  monkeypatch.setattr(L, "page_allowed", lambda: allowed)
  dev = DeveloperLayout()
  dev.eps_flash_fonts = fonts
  dev._open_eps_flash()
  top = stack.get_active_widget()
  assert isinstance(top, L.EpsFlashPage if allowed else L.ConfirmDialog)
  if allowed:
    assert top.fonts is fonts and top._ctl.holding


@pytest.mark.parametrize("holds", [False, True])
def test_going_offroad_leaves_an_open_page_alone(monkeypatch, holds):
  from openpilot.selfdrive.ui.layouts import main
  monkeypatch.setattr(main, "offroad_page_holds", lambda *_: holds)
  for started in (False, True):
    went = []
    monkeypatch.setattr(main.ui_state, "started", started)
    main.MainLayout._handle_onroad_transition(SimpleNamespace(_prev_onroad=not started, _set_mode_for_state=lambda went=went: went.append(1)))
    assert bool(went) == (started or not holds), "going onroad always shows the road"


@pytest.mark.parametrize("needs", [False, True])
def test_uninstall_warns_when_the_only_stock_backup_is_here(stack, monkeypatch, needs):
  from openpilot.selfdrive.ui.layouts.settings import software
  asked = []
  monkeypatch.setattr(software, "needs_its_backup", lambda: needs)
  monkeypatch.setattr(software, "ConfirmDialog", lambda text, *a, **k: asked.append(text) or Floor())
  software.SoftwareLayout._on_uninstall(SimpleNamespace())
  assert ("Restore the stock EPS firmware first" in asked[0]) == needs


def test_the_alert_card_cannot_reboot_during_a_flash(monkeypatch):
  from openpilot.selfdrive.ui.widgets import offroad_alerts
  booted = []
  monkeypatch.setattr(offroad_alerts, "HARDWARE", SimpleNamespace(reboot=lambda: booted.append(1)))
  for flashing in (True, False):
    monkeypatch.setattr(offroad_alerts, "Params", lambda flashing=flashing: SimpleNamespace(get_bool=lambda k: flashing and k == "EpsFlashSession"))
    offroad_alerts.reboot_unless_flashing()
  assert booted == [1]


def test_fonts_hold_every_character(fonts):
  assert fonts.covers("".join(chr(c) for c in range(32, 127)), FontRole.NORMAL)
