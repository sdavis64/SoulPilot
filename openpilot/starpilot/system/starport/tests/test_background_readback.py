"""The helper-thread readback without a GPU: ordering, pausing, backpressure and failure."""

import ctypes as C
import queue
import threading
import time
from unittest.mock import Mock

import pytest

from openpilot.starpilot.system.starport import headless_egl
from openpilot.starpilot.system.starport.frame_source import (FORMAT_NV12, HEADER_SIZE, FrameProducer, FrameRequest, frame_bytes)


class FakeGL:
  """Each frame's pixels are its fence number; ``gate`` holds the GPU."""

  def __init__(self):
    self.mock = Mock()
    self.gate = threading.Event()
    self.gate.set()
    self.errors: list[int] = []
    self.calls: list[str] = []
    self.fence = 0
    self.waited = None

  def __getattr__(self, name):
    return getattr(self.mock, name)

  def install(self, monkeypatch):
    def fence_sync(*_):
      self.fence += 1
      self.calls.append("fence")
      return self.fence

    def wait_sync(fence, *_):
      self.waited = fence

    def read_pixels(_x, _y, width, height, _format, _type, address):
      assert self.gate.wait(5)
      C.memset(address, self.waited, width * height * 4)

    self.mock.glCheckFramebufferStatus = Mock(return_value=headless_egl.GL_FRAMEBUFFER_COMPLETE)
    self.mock.glFenceSync = Mock(side_effect=fence_sync)
    self.mock.glFlush = Mock(side_effect=lambda: self.calls.append("flush"))
    self.mock.glWaitSync = Mock(side_effect=wait_sync)
    self.mock.glReadPixels = Mock(side_effect=read_pixels)
    self.mock.glGetError = Mock(side_effect=lambda: self.errors.pop(0) if self.errors else 0)
    monkeypatch.setattr(headless_egl.C, "CDLL", lambda _name: self.mock)
    return self


@pytest.fixture
def gl(monkeypatch):
  return FakeGL().install(monkeypatch)


def make(received, shared=None, slots=2):
  return headless_egl.BackgroundReadback(shared or Mock(), list(range(1, slots + 1)), 2, 3,
                                         lambda pixels, meta: received.put((meta, bytes(pixels))))


def test_frames_arrive_in_order_while_the_caller_keeps_drawing(gl):
  received: queue.Queue = queue.Queue()
  shared = Mock()
  readback = make(received, shared)
  gl.gate.clear()  # the GPU is busy with the driving model
  for name in ("first", "second"):
    readback.submit(readback.acquire(), name)  # returns although nothing has been read back
  assert received.empty() and gl.calls == ["fence", "flush"] * 2
  gl.gate.set()
  assert [received.get(timeout=5) for _ in range(2)] == [("first", bytes([1]) * 24), ("second", bytes([2]) * 24)]
  readback.close()
  shared.release_current.assert_called_once_with()
  shared.close.assert_called_once_with()


def test_at_most_one_frame_per_texture_is_in_flight(gl, monkeypatch):
  monkeypatch.setattr(headless_egl.BackgroundReadback, "STALL_TIMEOUT", 0.1)
  received: queue.Queue = queue.Queue()
  readback = make(received)
  gl.gate.clear()
  readback.submit(readback.acquire(), 0)
  readback.submit(readback.acquire(), 1)
  with pytest.raises(RuntimeError, match="no frame finished"):
    readback.acquire()
  with pytest.raises(RuntimeError):
    readback.acquire()  # stays failed, so the caller changes over for good
  shared = readback.shared
  readback.close()
  shared.close.assert_not_called()  # the helper is still inside the driver with that context
  gl.gate.set()
  readback._thread.join(timeout=5)


def test_idle_only_when_every_frame_is_out(gl):
  received: queue.Queue = queue.Queue()
  readback = make(received)
  assert readback.idle()
  gl.gate.clear()
  readback.submit(readback.acquire(), "frame")
  assert not readback.idle()
  gl.gate.set()
  received.get(timeout=5)
  deadline = time.monotonic() + 5
  while not readback.idle() and time.monotonic() < deadline:
    time.sleep(0.001)
  assert readback.idle()
  readback.close()


def test_nothing_drawn_before_a_pause_is_published_after_it(gl):
  received: queue.Queue = queue.Queue()
  readback = make(received)
  gl.gate.clear()
  readback.submit(readback.acquire(), "stale")
  readback.discard()
  gl.gate.set()
  readback.submit(readback.acquire(), "fresh")
  assert received.get(timeout=5)[0] == "fresh" and received.empty()
  readback.close()


def test_one_bad_frame_is_dropped_and_repeated_failures_stop_the_helper(gl):
  received: queue.Queue = queue.Queue()
  readback = make(received)
  gl.errors = [0x505]
  readback.submit(readback.acquire(), "bad")
  readback.submit(readback.acquire(), "good")
  assert received.get(timeout=5)[0] == "good" and readback.error is None
  gl.errors = [0x505] * readback.MAX_FAILURES
  for _ in range(readback.MAX_FAILURES):
    readback.submit(readback.acquire(), "bad")
  readback._thread.join(timeout=5)
  with pytest.raises(RuntimeError, match="0x505"):
    readback.acquire()
  readback.close()


@pytest.mark.parametrize("break_it", ["context", "framebuffer"])
def test_a_helper_that_cannot_start_says_so_at_once(gl, break_it):
  shared = Mock()
  if break_it == "context":
    shared.make_current.side_effect = RuntimeError("not usable")
  else:
    gl.mock.glCheckFramebufferStatus.return_value = 0x8CD6
  with pytest.raises(RuntimeError, match="Background readback unavailable"):
    make(queue.Queue(), shared)
  shared.close.assert_called_once_with()


def test_publishing_from_the_helper_never_meets_a_closed_mapping(tmp_path):
  """starportd can replace the frame file at any time; the drawing thread then remaps it."""
  from openpilot.starpilot.system.starport.frame_source import FILE_SIZE
  path = tmp_path / "frames"
  path.write_bytes(bytes(FILE_SIZE))
  producer = FrameProducer(str(path))
  request = FrameRequest(800, 480, 0, 0, 33_333)
  pixels = memoryview(bytes([7]) * frame_bytes(800, 480, FORMAT_NV12))
  errors, stop = [], threading.Event()

  def publish():
    try:
      while not stop.is_set():
        producer.publish(request, pixels, 1, FORMAT_NV12, advance=False)
    except Exception as error:
      errors.append(error)

  assert producer._ensure_open(0.0)
  helper = threading.Thread(target=publish)
  helper.start()
  for _ in range(200):
    producer._close()
    producer._next_open_check = 0.0
    assert producer._ensure_open(1.0)
  stop.set()
  helper.join(timeout=5)
  assert not errors
  producer.publish(request, pixels, 1, FORMAT_NV12, advance=False)
  assert producer.mm[HEADER_SIZE] == 7
  producer.close()
