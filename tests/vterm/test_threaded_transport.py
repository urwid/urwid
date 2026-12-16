from __future__ import annotations

import gc
import os
import queue
import selectors
import socket
import sys
import threading
import time
import traceback
import typing
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import urwid
from urwid.vterm import InputClosedError, SessionClosedError, TransportClosedError

if typing.TYPE_CHECKING:
    from collections.abc import Callable

#: seconds a test waits for a worker thread before it fails instead of hanging
WAIT = 5.0

IS_LINUX = sys.platform.startswith("linux")


class Channel(urwid.ThreadedTransport):
    """A blocking channel driven by the test: :meth:`receive` returns what the test puts into :attr:`incoming`."""

    def __init__(self, **kwargs: float) -> None:
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self.incoming: queue.Queue[bytes | BaseException] = queue.Queue()
        # the input send() got, and the sizes send_size() got as (width, height)
        self.sent: list[bytes | tuple[int, int]] = []
        # cleared to hold send() until the test sets it
        self.send_gate = threading.Event()
        self.send_gate.set()
        self.sending = threading.Event()
        self.send_error: BaseException | None = None
        self.connect_gate = threading.Event()
        self.connect_gate.set()
        self.connecting = threading.Event()
        self.connected: tuple[int, int] | None = None
        self.connect_error: BaseException | None = None
        self.disconnects = 0
        self.receives = 0
        # set when disconnect() should not wake receive(), as for a call nothing can interrupt
        self.uninterruptible = False

    def connect(self, width: int, height: int) -> None:
        self.connecting.set()
        if not self.connect_gate.wait(WAIT):
            raise AssertionError("connect() was not released")
        if self.connect_error is not None:
            raise self.connect_error
        self.connected = (width, height)

    def receive(self) -> bytes:
        self.receives += 1
        try:
            item = self.incoming.get(timeout=WAIT)
        except queue.Empty:
            return b""
        if isinstance(item, BaseException):
            raise item
        return item

    def send(self, data: bytes) -> None:
        self.sending.set()
        if not self.send_gate.wait(WAIT):
            raise AssertionError("send() was not released")
        if self.send_error is not None:
            raise self.send_error
        self.sent.append(data)

    def send_size(self, width: int, height: int) -> None:
        self.sending.set()
        if not self.send_gate.wait(WAIT):
            raise AssertionError("send_size() was not released")
        if self.send_error is not None:
            raise self.send_error
        self.sent.append((width, height))

    def disconnect(self) -> None:
        self.disconnects += 1
        self.send_gate.set()
        if not self.uninterruptible:
            self.incoming.put(b"discarded")


def read_until_eof(transport: urwid.ThreadedTransport) -> bytes:
    """Read the transport until end of file, waiting for its descriptor, and return what came before it."""
    received = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(transport.fileno(), selectors.EVENT_READ)
        deadline = time.monotonic() + WAIT
        while time.monotonic() < deadline:
            selector.select(WAIT)
            data = transport.read()
            if data == b"":
                return bytes(received)
            if data is not None:
                received += data
    raise AssertionError(f"no end of file, after {bytes(received)!r}")


def wait_for(condition: Callable[[], bool], what: str) -> None:
    """Wait until *condition* holds, or fail the test naming *what*."""
    deadline = time.monotonic() + WAIT
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.005)


def open_descriptors(*, collect: bool = False) -> int:
    """Return how many descriptors the process has open.

    :param collect: collect the garbage first, so that garbage other tests left, such as a socket in a reference cycle,
        is not closed by a collection during the test. Not for a count after the code under test: a collection there
        would close a descriptor it leaked.
    """
    if collect:
        gc.collect()
    return len(os.listdir("/proc/self/fd"))


class ThreadedTransportTest(unittest.TestCase):
    def started(self, **kwargs: float) -> Channel:
        transport = Channel(**kwargs)
        transport.start(80, 24)
        self.addCleanup(transport.close)
        return transport

    def test_output_arrives_in_order_then_end_of_file(self) -> None:
        """Pass the output on in order, read end of file when receive() returns ``b""``, and again after it."""
        transport = self.started()
        self.assertEqual((80, 24), transport.connected)
        for chunk in (b"one ", b"two ", b"three", b""):
            transport.incoming.put(chunk)
        self.assertEqual(b"one two three", read_until_eof(transport))
        self.assertEqual(b"", transport.read())
        self.assertIsNone(transport.exit_status)

    def test_receive_error_comes_after_the_output_before_it(self) -> None:
        """Return the output before an error of receive(), raise the error once, then read end of file."""
        transport = self.started()
        error = RuntimeError("the channel broke")
        transport.incoming.put(b"last words")
        transport.incoming.put(error)
        received = bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(transport.fileno(), selectors.EVENT_READ)
            with self.assertRaises(RuntimeError) as raised:
                while True:
                    selector.select(WAIT)
                    received += transport.read() or b""
        self.assertIs(error, raised.exception)
        self.assertEqual(b"last words", bytes(received))
        self.assertEqual(b"", transport.read())

    def test_input_is_sent_in_order(self) -> None:
        """Hand each accepted chunk to send() on the writer thread, in order."""
        transport = self.started()
        for chunk in (b"a", b"bc", b"def"):
            self.assertEqual(len(chunk), transport.write(chunk))
        wait_for(lambda: len(transport.sent) == 3, "three sends")
        self.assertEqual([b"a", b"bc", b"def"], transport.sent)

    def test_queue_is_bounded_while_send_blocks(self) -> None:
        """Take at most *max_queued* bytes, counting the chunk being sent, and nothing more while send() blocks."""
        transport = self.started(max_queued=10)
        transport.send_gate.clear()
        started = time.monotonic()
        self.assertEqual(8, transport.write(b"x" * 8))
        self.assertTrue(transport.sending.wait(WAIT))
        self.assertEqual(2, transport.write(b"y" * 8))
        self.assertEqual(0, transport.write(b"z"))
        self.assertLess(time.monotonic() - started, 1.0)
        transport.send_gate.set()
        wait_for(lambda: transport.sent == [b"x" * 8, b"yy"], "the queued input")
        self.assertEqual(1, transport.write(b"z"))

    def test_report_is_taken_only_while_the_writer_is_idle(self) -> None:
        """Refuse a report while a chunk is queued or being sent, and take it once the writer is idle."""
        transport = self.started()
        transport.send_gate.clear()
        transport.write(b"input")
        self.assertTrue(transport.sending.wait(WAIT))
        self.assertEqual(0, transport.write_report(b"focus"))
        transport.write(b"more")
        self.assertEqual(0, transport.write_report(b"focus"))
        transport.send_gate.set()
        wait_for(lambda: len(transport.sent) == 2 and not transport._in_flight, "an idle writer")
        self.assertEqual(5, transport.write_report(b"focus"))
        wait_for(lambda: len(transport.sent) == 3, "the report")
        self.assertEqual([b"input", b"more", b"focus"], transport.sent)

    def test_size_is_sent_in_its_place_among_the_input(self) -> None:
        """Hand each size to send_size() on the writer thread, between the input before and after it."""
        transport = self.started()
        transport.write(b"before")
        transport.resize(100, 30)
        transport.write(b"after")
        wait_for(lambda: len(transport.sent) == 3, "the input and the size")
        self.assertEqual([b"before", (100, 30), b"after"], transport.sent)

    def test_resize_does_not_wait_for_the_writer(self) -> None:
        """Return from resize() at once while send_size() blocks."""
        transport = self.started()
        transport.send_gate.clear()
        transport.resize(90, 20)
        self.assertTrue(transport.sending.wait(WAIT))
        started = time.monotonic()
        transport.resize(91, 21)
        self.assertLess(time.monotonic() - started, 1.0)
        transport.send_gate.set()
        wait_for(lambda: transport.sent[-1:] == [(91, 21)], "the last size")
        self.assertEqual([(90, 20), (91, 21)], transport.sent)

    def test_waiting_size_is_replaced_by_a_newer_one(self) -> None:
        """Send only the last of the sizes waiting together, and every size that input separates."""
        transport = self.started()
        transport.send_gate.clear()
        transport.write(b"typed")
        self.assertTrue(transport.sending.wait(WAIT))
        for width in (90, 91, 92):
            transport.resize(width, 20)
        transport.write(b"more")
        transport.resize(93, 21)
        transport.send_gate.set()
        wait_for(lambda: transport.sent[-1:] == [(93, 21)], "the last size")
        self.assertEqual([b"typed", (92, 20), b"more", (93, 21)], transport.sent)

    def test_report_waits_for_a_size(self) -> None:
        """Refuse a report while a size is queued or being sent, and take it once the writer is idle."""
        transport = self.started()
        transport.send_gate.clear()
        transport.resize(100, 30)
        self.assertTrue(transport.sending.wait(WAIT))
        # send_size() blocks, and nothing is queued
        self.assertEqual(0, transport.write_report(b"report"))
        transport.resize(101, 31)
        self.assertEqual(0, transport.write_report(b"report"))
        transport.send_gate.set()
        wait_for(lambda: transport.sent[-1:] == [(101, 31)], "the sizes")
        wait_for(lambda: not transport._sending_size, "an idle writer")
        self.assertEqual(6, transport.write_report(b"report"))
        wait_for(lambda: transport.sent[-1:] == [b"report"], "the report")
        self.assertEqual([(100, 30), (101, 31), b"report"], transport.sent)

    def test_size_before_the_start_is_dropped(self) -> None:
        """Drop a size given before the start: connect() gets the size then."""
        transport = Channel()
        self.addCleanup(transport.close)
        transport.resize(100, 30)
        transport.start(80, 24)
        transport.write(b"x")
        wait_for(lambda: b"x" in transport.sent, "the input")
        self.assertEqual([b"x"], transport.sent)

    def test_size_after_a_closure_is_dropped(self) -> None:
        """Drop a size after send() reported the input closed, and after close()."""
        transport = self.started()
        transport.send_error = InputClosedError("no more input")
        transport.write(b"lost")
        wait_for(lambda: transport._input_closed is not None, "the closure")
        transport.resize(101, 31)
        self.assertFalse(transport._queue)
        transport.close()
        transport.resize(102, 32)
        self.assertFalse(transport._queue)
        self.assertEqual([], transport.sent)

    def test_send_size_closure_ends_the_session(self) -> None:
        """Handle a SessionClosedError of send_size() as one of send(): raise it from write(), then end of file."""
        transport = self.started()
        transport.send_error = SessionClosedError("gone")
        transport.resize(100, 30)
        wait_for(lambda: transport._input_closed is not None, "the closure")
        with self.assertRaises(SessionClosedError):
            transport.write(b"later")
        self.assertEqual(b"", read_until_eof(transport))

    def test_send_size_failure_is_raised_by_read(self) -> None:
        """Handle another error of send_size() as one of send(): read() raises it."""
        transport = self.started()
        error = RuntimeError("the channel broke")
        transport.send_error = error
        transport.resize(100, 30)
        with self.assertRaises(RuntimeError) as raised:
            read_until_eof(transport)
        self.assertIs(error, raised.exception)

    def test_closure_reported_by_send(self) -> None:
        """Raise the closure send() reported from the next write; a session closure also ends the output."""
        for error in (InputClosedError("no more input"), SessionClosedError("gone")):
            with self.subTest(type(error).__name__):
                transport = self.started()
                transport.send_error = error
                transport.write(b"lost")
                wait_for(lambda transport=transport: transport._input_closed is not None, "the closure")
                depths = []
                for _ in range(3):
                    # caught by hand: assertRaises resets the traceback this measures
                    try:
                        transport.write(b"later")
                    except type(error) as raised:
                        depths.append(len(traceback.extract_tb(raised.__traceback__)))
                self.assertEqual(3, len(depths))
                # raised again and again without a traceback growing by each raise
                self.assertEqual(1, len(set(depths)))
                with self.assertRaises(type(error)):
                    transport.write_report(b"report")
                if isinstance(error, SessionClosedError):
                    self.assertEqual(b"", read_until_eof(transport))
                else:
                    transport.incoming.put(b"still talking")
                    transport.incoming.put(b"")
                    self.assertEqual(b"still talking", read_until_eof(transport))

    def test_end_of_file_stays_after_a_later_error(self) -> None:
        """Keep reading end of file once it was read, and keep no error of send() that fails after it."""
        transport = self.started()
        transport.incoming.put(b"")
        self.assertEqual(b"", read_until_eof(transport))
        transport.send_error = RuntimeError("too late")
        transport.write(b"x")
        writer = transport._threads[1]
        writer.join(WAIT)
        self.assertFalse(writer.is_alive())
        # nobody would raise or drop it, and its traceback would keep the writer's frames alive
        self.assertIsNone(transport._error)
        self.assertEqual(b"", transport.read())

    @unittest.skipUnless(IS_LINUX, "counts descriptors in /proc/self/fd")
    def test_close_while_connect_runs(self) -> None:
        """Refuse to start when close() ran during connect(): disconnect, close the bridge, start no thread."""
        before = open_descriptors(collect=True)
        threads = threading.active_count()
        transport = Channel()
        transport.connect_error = None
        original = transport.connect

        def connect(width: int, height: int) -> None:
            original(width, height)
            transport.close()

        transport.connect = connect  # type: ignore[method-assign]
        with self.assertRaises(TransportClosedError):
            transport.start(80, 24)
        self.assertEqual(1, transport.disconnects)
        self.assertEqual(before, open_descriptors())
        self.assertEqual(threads, threading.active_count())

    @unittest.skipUnless(IS_LINUX, "counts descriptors in /proc/self/fd")
    def test_close_finishes_when_disconnect_raises(self) -> None:
        """Join the threads and close the bridge when disconnect() raises, and raise its error."""
        before = open_descriptors(collect=True)
        transport = Channel(close_timeout=WAIT)
        transport.start(80, 24)

        def disconnect() -> None:
            transport.incoming.put(b"wake")
            raise RuntimeError("disconnect failed")

        transport.disconnect = disconnect  # type: ignore[method-assign]
        with self.assertRaises(RuntimeError):
            transport.close()
        self.assertFalse(any(thread.is_alive() for thread in transport._threads))
        self.assertEqual(before, open_descriptors())

    def test_send_error_wakes_the_reader_side(self) -> None:
        """Make the descriptor readable for an error of send(), with no output arriving, and raise it from read()."""
        transport = self.started()
        error = RuntimeError("send failed")
        transport.send_error = error
        transport.write(b"x")
        with selectors.DefaultSelector() as selector:
            selector.register(transport.fileno(), selectors.EVENT_READ)
            self.assertTrue(selector.select(WAIT))
        with self.assertRaises(RuntimeError) as raised:
            transport.read()
        self.assertIs(error, raised.exception)

    def test_bridge_passes_small_writes_on_at_once(self) -> None:
        """Turn Nagle's algorithm off on a bridge that is a TCP pair, as on Windows, so output is not held back."""
        transport = self.started()
        bridge = (transport._read_end, transport._write_end)  # noqa: SLF001  # the bridge is private
        for end in bridge:
            end = typing.cast("socket.socket", end)
            if end.family not in {socket.AF_INET, socket.AF_INET6}:
                self.skipTest("the bridge is a Unix domain pair here")
            self.assertTrue(end.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY))

    @unittest.skipUnless(IS_LINUX, "counts descriptors in /proc/self/fd")
    def test_close_ends_both_threads_and_leaks_no_descriptor(self) -> None:
        """End the threads within the deadline and close the bridge, while receive() and send() block."""
        before = open_descriptors(collect=True)
        transport = Channel(close_timeout=WAIT)
        transport.start(80, 24)
        transport.send_gate.clear()
        transport.write(b"held")
        self.assertTrue(transport.sending.wait(WAIT))
        started = time.monotonic()
        transport.close()
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertFalse(any(thread.is_alive() for thread in transport._threads))
        self.assertEqual(before, open_descriptors())
        self.assertEqual(1, transport.disconnects)
        transport.close()
        self.assertEqual(1, transport.disconnects)
        self.assertEqual(0, transport.write(b"after close"))

    def test_large_output_is_preserved_after_bridge_backpressure(self) -> None:
        """Deliver every byte in order even when a chunk takes multiple bridge writes."""
        transport = self.started()
        data = bytes(range(256)) * 8192
        transport.incoming.put(data)
        transport.incoming.put(b"")
        self.assertEqual(data, read_until_eof(transport))

    def test_close_wakes_a_reader_where_shutdown_wakes_nothing(self) -> None:
        """Close a full bridge even when socket shutdown cannot wake the sender."""
        with mock.patch.object(socket.socket, "shutdown"):
            self.test_close_wakes_a_reader_blocked_on_the_unread_bridge()

    def test_close_wakes_a_reader_blocked_on_the_unread_bridge(self) -> None:
        """End the reader that waits to pass output the widget never reads."""
        transport = self.started(close_timeout=WAIT)
        for _ in range(64):
            transport.incoming.put(b"x" * 65536)
        wait_for(lambda: transport.incoming.qsize() < 64, "the reader")

        def stalled() -> bool:
            left = transport.incoming.qsize()
            time.sleep(0.05)
            return left == transport.incoming.qsize()

        wait_for(stalled, "a reader blocked on the bridge")
        self.assertGreater(transport.incoming.qsize(), 0)
        started = time.monotonic()
        transport.close()
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertFalse(transport._threads[0].is_alive())

    def test_close_returns_at_the_deadline_when_receive_never_returns(self) -> None:
        """Return after *close_timeout* when disconnect() cannot interrupt receive(), and log the thread left."""
        transport = self.started(close_timeout=0.2)
        transport.uninterruptible = True
        # a reader that has not reached receive() yet sees the close and ends by itself
        wait_for(lambda: transport.receives == 1, "the reader inside receive()")
        started = time.monotonic()
        with self.assertLogs("urwid.vterm", "WARNING"):
            transport.close()
        self.assertLess(time.monotonic() - started, 1.0)
        reader = transport._threads[0]
        self.assertTrue(reader.is_alive())
        # what the call returns now belongs to a session that is over
        transport.incoming.put(b"late")
        reader.join(WAIT)
        self.assertFalse(reader.is_alive())
        self.assertEqual(1, transport.receives)

    def test_receive_is_not_called_after_close(self) -> None:
        """Stop calling receive() after close(), so a subclass that reconnects in it opens nothing new."""
        transport = self.started()
        transport.incoming.put(b"first")
        wait_for(lambda: transport.receives == 2, "the second receive()")
        transport.close()
        self.assertEqual(2, transport.receives)

    @unittest.skipUnless(IS_LINUX, "counts descriptors in /proc/self/fd")
    def test_failed_connect_leaves_nothing(self) -> None:
        """Close the bridge and start no thread when connect() raises, and raise its error."""
        before = open_descriptors(collect=True)
        threads = threading.active_count()
        transport = Channel()
        transport.connect_error = ConnectionRefusedError("refused")
        with self.assertRaises(ConnectionRefusedError):
            transport.start(80, 24)
        self.assertEqual(before, open_descriptors())
        self.assertEqual(threads, threading.active_count())
        transport.close()
        self.assertEqual(0, transport.disconnects)

    def test_start_rejects_a_second_caller_during_connect(self) -> None:
        """Claim the transport before connecting, so only one caller can open a channel."""
        transport = Channel(close_timeout=WAIT)
        transport.connect_gate.clear()
        self.addCleanup(transport.close)
        with ThreadPoolExecutor(max_workers=1) as executor:
            first_start = executor.submit(transport.start, 80, 24)
            try:
                self.assertTrue(transport.connecting.wait(WAIT))
                with self.assertRaisesRegex(RuntimeError, "started once"):
                    transport.start(100, 40)
            finally:
                transport.connect_gate.set()
            first_start.result(timeout=WAIT)
        self.assertEqual((80, 24), transport.connected)

    def test_start_can_retry_after_failed_connect(self) -> None:
        """A failed connection releases the start claim without marking the transport closed."""
        transport = Channel(close_timeout=WAIT)
        self.addCleanup(transport.close)
        transport.connect_error = ConnectionRefusedError("refused")
        with self.assertRaises(ConnectionRefusedError):
            transport.start(80, 24)
        transport.connect_error = None
        transport.start(80, 24)
        transport.incoming.put(b"ready")
        transport.incoming.put(b"")
        self.assertEqual(b"ready", read_until_eof(transport))

    def test_start_once_and_not_after_close(self) -> None:
        """Refuse a second start, and a start after close() with the closed error."""
        transport = self.started()
        with self.assertRaises(RuntimeError):
            transport.start(80, 24)
        closed = Channel()
        closed.close()
        with self.assertRaises(TransportClosedError):
            closed.start(80, 24)

    def test_max_queued_must_be_positive(self) -> None:
        """Refuse a queue that could take nothing."""
        with self.assertRaises(ValueError):
            Channel(max_queued=0)


if __name__ == "__main__":
    unittest.main()
