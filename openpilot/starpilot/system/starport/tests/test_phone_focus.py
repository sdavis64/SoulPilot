from collections import deque

import pytest

from openpilot.starpilot.system.starport.session import (AV_START_INDICATION, AV_STOP_INDICATION, INPUT_EVENT, VIDEO_FOCUS_REQUEST,
                                                         ProjectionSession, VideoMode)
from openpilot.starpilot.system.starport.touch import KeyTracker
from openpilot.starpilot.system.starport.wire import field


def make_session(phone_focus: bool):
  session = ProjectionSession.__new__(ProjectionSession)
  session.focused, session.allow_projection, session.media_started = True, True, True
  session.focus_requested_at = session.focus_granted_at = session.focus_changed_at = session.grace_frame = session.touch = None
  session.frames_sent = session.acked = session.input_events = 0
  session.session_id = 1
  session.mode = VideoMode(3, 0, 1280, 720, 30, 0, 0)
  session.input_channel = 4
  session.phone_focus = phone_focus
  session.keys = KeyTracker()
  session.media_control = None
  session.audio = session.nav = None
  session.sent, session.events = [], []
  def send(channel: int, kind: int, body: bytes = b"", encrypted: bool = True, control: bool = False,
           *, deadline: float | None = None) -> int:
    session.sent.append((channel, kind))
    return 0

  session.send = send
  session._log = lambda name, **values: session.events.append(name)
  return session


def test_focus_loss_stops_video_and_first_touch_asks_for_the_screen_once():
  session = make_session(True)
  session._handle_focus(2, 0)
  assert session.sent == [(3, AV_STOP_INDICATION)]
  session.handle(4, INPUT_EVENT, b"")
  session.handle(4, INPUT_EVENT, b"")
  assert session.sent.count((3, VIDEO_FOCUS_REQUEST)) == 1
  assert "focus_reclaim" in session.events


def test_standard_profile_keeps_old_focus_behavior():
  session = make_session(False)
  session._handle_focus(2, 0)
  session.handle(4, INPUT_EVENT, b"")
  assert session.sent == []



def button(*codes: int, down: int = 1) -> bytes:
  return field(1, 1801446122884) + field(4, b"".join(field(1, field(1, code) + field(2, down)) for code in codes))


# As a 2014 Mazda 3 sends them
KNOB_TURN = field(1, 1801847309550) + field(6, field(1, field(1, 65536) + field(2, 1)))


@pytest.mark.parametrize("data, reclaims", [(button(87), False), (button(88), False), (button(126), False), (button(84), False),
                                            (button(3, down=0), False), (button(23, down=0), False),
                                            (button(19), True), (button(23), True), (button(87, 23), True), (KNOB_TURN, True)])
def test_only_screen_input_takes_the_screen_back(data, reclaims):
  session = make_session(True)
  session._handle_focus(2, 1)
  session.handle(4, INPUT_EVENT, data)
  assert ((3, VIDEO_FOCUS_REQUEST) in session.sent) is reclaims


def test_choosing_android_auto_again_restarts_the_video():
  session = make_session(True)
  session.retired_sessions, session.pending = deque(maxlen=8), deque([1.0])
  session.unacked, session.focus_epoch, session.needs_keyframe = 1, 1, False
  session._handle_focus(2, 1)
  session._handle_focus(1, 1)
  assert session.sent == [(3, AV_STOP_INDICATION), (3, AV_START_INDICATION)]
  assert session.focused and session.needs_keyframe and session.session_id == 2
  assert session.unacked == 0 and not session.pending  # a frame sent just before leaving is not waited for
