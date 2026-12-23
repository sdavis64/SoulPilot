"""A published frame wakes starportd at once instead of waiting for its next poll."""

import select
import socket
import time

from openpilot.starpilot.system.starport.frame_source import FORMAT_NV12, WAKE_SUFFIX, FrameConsumer, FrameProducer, FrameRequest, frame_bytes
from openpilot.starpilot.system.starport.session import ProjectionSession

REQUEST = FrameRequest(16, 8, 0, 0, 33_333)
PIXELS = bytes(frame_bytes(16, 8, FORMAT_NV12))


def readable(sock) -> bool:
  return bool(select.select([sock], [], [], 0)[0])


def pair(path):
  consumer = FrameConsumer(str(path))
  consumer.configure(REQUEST)
  consumer.demand()
  producer = FrameProducer(str(path))
  assert producer.pending_request() == REQUEST
  return consumer, producer


def test_publishing_wakes_the_consumer_and_reading_settles_it(tmp_path):
  consumer, producer = pair(tmp_path / "f")
  assert not readable(consumer.wake)
  for _ in range(3):  # unread frames only overwrite each other
    producer.publish(REQUEST, PIXELS, time.monotonic_ns(), FORMAT_NV12)
  assert readable(consumer.wake)
  frame = consumer.latest()
  assert frame is not None and frame.frame_id == 3
  assert not readable(consumer.wake) and consumer.latest() is None
  producer.close()
  consumer.close()
  assert list(tmp_path.iterdir()) == []


def test_a_consumer_that_never_reads_does_not_hold_the_renderer_up(tmp_path):
  consumer, producer = pair(tmp_path / "f")
  started = time.monotonic()
  for _ in range(2000):
    producer.publish(REQUEST, PIXELS, time.monotonic_ns(), FORMAT_NV12)
  assert time.monotonic() - started < 2 and producer.captures == 2000
  frame = consumer.latest()
  assert frame is not None and frame.frame_id == 2000
  producer.close()
  consumer.close()


def test_without_a_wake_socket_frames_are_still_found_by_polling(tmp_path, monkeypatch):
  monkeypatch.setattr(FrameConsumer, "_open_wake", lambda self: None)
  consumer, producer = pair(tmp_path / "f")
  producer.publish(REQUEST, PIXELS, time.monotonic_ns(), FORMAT_NV12)
  assert consumer.latest() is not None
  producer.close()
  consumer.close()


def test_a_path_too_long_for_a_socket_falls_back_to_polling(tmp_path):
  path = tmp_path / ("f" * 120)
  consumer = FrameConsumer(str(path))
  assert consumer.wake is None
  consumer.close()


def test_a_new_consumer_replaces_a_stale_wake_socket(tmp_path):
  path = tmp_path / "f"
  (tmp_path / ("f" + WAKE_SUFFIX)).write_bytes(b"")
  consumer, producer = pair(path)
  producer.publish(REQUEST, PIXELS, time.monotonic_ns(), FORMAT_NV12)
  assert readable(consumer.wake)
  producer.close()
  consumer.close()


def test_a_wake_ends_the_session_wait_without_reading_from_the_car():
  session = object.__new__(ProjectionSession)
  session.authenticated = False
  session.peer, car = socket.socketpair()
  wake, renderer = socket.socketpair(type=socket.SOCK_DGRAM)
  received = []
  session.receive = lambda: (session.peer.recv(1),)
  session.handle = lambda *message: received.append(message)
  renderer.send(b"f")
  started = time.monotonic()
  assert not session.pump(5.0, wake)
  assert time.monotonic() - started < 1 and received == []
  car.send(b"x")
  assert session.pump(5.0, wake) and received == [(b"x",)]  # the car is still heard while a frame waits
  assert not session.pump(0.0)
  for sock in (session.peer, car, wake, renderer):
    sock.close()
