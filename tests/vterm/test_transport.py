from __future__ import annotations

import os
import selectors
import socket
import threading
import time
import typing
import unittest
from unittest import mock

import urwid
from tests.util import interleave
from tests.vterm.test_threaded_transport import WAIT, Channel
from tests.vterm.util import IS_WINDOWS, forbidden

try:
    import fcntl
    import pty
except ImportError:  # Windows, where the tests that use them skip themselves
    fcntl = pty = None  # type: ignore[assignment]
from urwid.display.escape import window_size_report
from urwid.vterm import InputClosedError, SessionClosedError, TransportClosedError

if typing.TYPE_CHECKING:
    from collections.abc import Callable


class SocketTransport(urwid.TerminalTransport):
    """A transport over a socket pair whose other end, :attr:`peer`, the test reads and writes.

    ``accept`` limits the bytes one :meth:`write` takes, and ``accept_report`` those one :meth:`write_report` takes;
    ``None`` takes all of it.
    """

    def __init__(self) -> None:
        self.own: socket.socket | None = None
        self.peer: socket.socket | None = None
        self.started_at: tuple[int, int] | None = None
        self.sizes: list[tuple[int, int]] = []
        # the input taken and the sizes given, in the order the widget gave them
        self.events: list[bytes | tuple[int, int]] = []
        self.closes = 0
        self.accept: int | None = None
        self.accept_report: int | None = None
        self.write_error: BaseException | None = None
        self.start_error: BaseException | None = None
        # called inside start(), for a test that acts while the start is running
        self.during_start: Callable[[], object] | None = None
        self.filenos = 0

    def start(self, width: int, height: int) -> None:
        if self.closes:
            raise TransportClosedError("closed before the start")
        if self.during_start is not None:
            self.during_start()
        if self.start_error is not None:
            raise self.start_error
        self.own, self.peer = socket.socketpair()
        self.own.setblocking(False)
        self.peer.setblocking(False)
        if self.own.family in {socket.AF_INET, socket.AF_INET6}:
            # Windows pairs over TCP loopback, where Nagle's algorithm holds a second small write until the first is
            # acknowledged, so received() would return before it arrives
            for end in (self.own, self.peer):
                end.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.started_at = (width, height)

    def fileno(self) -> int:
        self.filenos += 1
        return typing.cast("socket.socket", self.own).fileno()

    def read(self) -> bytes | None:
        try:
            return typing.cast("socket.socket", self.own).recv(4096)
        except BlockingIOError:
            return None

    def _take(self, data: bytes, limit: int | None) -> int:
        if self.write_error is not None:
            raise self.write_error
        taken = len(data) if limit is None else min(limit, len(data))
        typing.cast("socket.socket", self.own).sendall(bytes(data[:taken]))
        if taken:
            self.events.append(bytes(data[:taken]))
        return taken

    def write(self, data: bytes) -> int:
        return self._take(data, self.accept)

    def write_report(self, data: bytes) -> int:
        return self._take(data, self.accept if self.accept_report is None else self.accept_report)

    def resize(self, width: int, height: int) -> None:
        self.sizes.append((width, height))
        self.events.append((width, height))

    def close(self) -> None:
        self.closes += 1
        for end in (self.own, self.peer):
            if end is not None:
                end.close()

    def output(self, data: bytes) -> None:
        """Send *data* from the peer to the widget."""
        typing.cast("socket.socket", self.peer).sendall(data)

    def received(self) -> bytes:
        """Return what the widget sent to the peer since the last call."""
        data = bytearray()
        while True:
            try:
                chunk = typing.cast("socket.socket", self.peer).recv(4096)
            except BlockingIOError:
                return bytes(data)
            if not chunk:
                return bytes(data)
            data += chunk


class TransportTestBase(unittest.TestCase):
    size = (40, 10)

    def setUp(self) -> None:
        self.loop = mock.create_autospec(urwid.EventLoop, instance=True)
        self.transport = SocketTransport()
        self.term = self.make()

    def make(self, cls: type[urwid.Terminal] = urwid.Terminal, **kwargs: typing.Any) -> urwid.Terminal:
        """Return a terminal over :attr:`transport` on :attr:`loop`, terminated at the end of the test."""
        term = cls(transport=self.transport, main_loop=self.loop, **kwargs)
        self.addCleanup(term.terminate)
        self.closed = mock.Mock()
        urwid.connect_signal(term, "closed", self.closed)
        return term

    def output(self, data: bytes) -> None:
        """Send *data* from the peer and let the widget read it, as its watch does."""
        self.transport.output(data)
        self.term.feed()

    def retry(self) -> None:
        """Run the alarm that retries the input not sent yet, as the event loop does."""
        delay, callback = self.loop.alarm.call_args.args
        self.assertEqual(urwid.vterm._session._UNSENT_RETRY_DELAY, delay)
        callback()


class TransportSessionTest(TransportTestBase):
    def test_session_over_the_transport(self) -> None:
        """Start at the rendered size, show the output, send keys, resize, and end at end of file, once."""
        self.term.render(self.size, focus=True)
        self.assertEqual(self.size, self.transport.started_at)
        self.loop.watch_file.assert_called_once_with(self.transport.own.fileno(), self.term.feed)
        self.assertIsNone(self.term.pid)
        self.assertIsNone(self.term.master)
        self.assertEqual("linux", self.term.term_type)

        self.output(b"hello")
        self.assertEqual(b"hello", self.term.render(self.size).text[0].rstrip())
        self.term.keypress(self.size, "x")
        self.assertEqual(b"x", self.transport.received())
        self.term.render((50, 12))
        self.assertEqual([(40, 10), (50, 12)], self.transport.sizes)

        self.transport.peer.close()
        self.term.feed()
        self.term.feed()
        self.closed.assert_called_once()
        self.assertTrue(self.term.terminated)
        self.assertEqual(1, self.transport.closes)
        self.loop.remove_watch_file.assert_called_once_with(self.loop.watch_file.return_value)
        self.assertIsNone(self.term.exit_status)

    def test_command_or_env_with_a_transport_is_refused(self) -> None:
        """Refuse *command* and *env*, which only a child on a pty takes."""
        for kwargs in ({"command": ["sh"]}, {"env": {}}):
            with self.subTest(**kwargs), self.assertRaises(ValueError):
                urwid.Terminal(transport=SocketTransport(), **kwargs)

    def test_direct_spawn_starts_at_the_default_size_once(self) -> None:
        """Start at 80 by 24 from a direct spawn(), resize and watch at the first render, and start once."""
        self.term.spawn()
        self.assertEqual((80, 24), self.transport.started_at)
        self.loop.watch_file.assert_not_called()
        self.term.spawn()
        self.term.render(self.size)
        self.assertEqual([self.size], self.transport.sizes)
        self.loop.watch_file.assert_called_once()
        self.term.render(self.size)
        self.loop.watch_file.assert_called_once()

    def test_transport_closed_before_the_start(self) -> None:
        """Show a closed transport as a terminated widget: no error, no watch, no descriptor asked for."""
        self.transport.close()
        canvas = self.term.render(self.size, focus=True)
        self.assertEqual((self.size[0], self.size[1]), (canvas.cols(), canvas.rows()))
        self.assertTrue(self.term.terminated)
        self.assertEqual(0, self.transport.filenos)
        self.loop.watch_file.assert_not_called()

    def test_failed_start_is_tried_again(self) -> None:
        """Raise the start's error, stay not started, and start at the next render."""
        self.transport.start_error = ConnectionRefusedError("refused")
        with self.assertRaises(ConnectionRefusedError):
            self.term.render(self.size)
        self.assertFalse(self.term.terminated)
        self.transport.start_error = None
        self.term.render(self.size)
        self.assertEqual(self.size, self.transport.started_at)
        self.loop.watch_file.assert_called_once()


class TransportWriteFailureTest(TransportTestBase):
    """A write the transport fails, from a key and from the retry alarm with input queued."""

    def fail_writes(self, error: BaseException, entry: str) -> None:
        """Make the next write raise *error*, entered by a key or by the retry alarm."""
        self.term.render(self.size)
        if entry == "key":
            self.transport.write_error = error
            self.term.keypress(self.size, "x")
        else:
            self.transport.accept = 0
            self.term.keypress(self.size, "x")
            self.transport.write_error = error
            self.retry()

    def test_input_closed(self) -> None:
        """Drop the input, keep showing the output, write no further key, and end once at end of file."""
        for entry in ("key", "alarm"):
            with self.subTest(entry):
                self.setUp()
                self.fail_writes(InputClosedError("no more input"), entry)
                self.assertEqual(b"", bytes(self.term._unsent))
                self.assertIsNone(self.term._unsent_retry)
                self.assertIsNotNone(self.term._watch_loop)
                self.transport.write_error = AssertionError("written after the input closed")
                self.assertIsNone(self.term.keypress(self.size, "y"))
                self.output(b"still here")
                self.assertEqual(b"still here", self.term.render(self.size).text[0].rstrip())
                self.transport.peer.close()
                self.term.feed()
                self.closed.assert_called_once()

    def test_session_closed(self) -> None:
        """Show the output still buffered, then end the session once, without raising."""
        for entry in ("key", "alarm"):
            with self.subTest(entry):
                self.setUp()
                self.term.render(self.size)
                self.transport.output(b"last words")
                self.transport.peer.shutdown(socket.SHUT_WR)
                self.fail_writes(SessionClosedError("gone"), entry)
                self.assertTrue(self.term.terminated)
                self.assertEqual(b"last words", self.term.render(self.size).text[0].rstrip())
                self.closed.assert_called_once()
                self.loop.remove_watch_file.assert_called_once()

    def test_session_closed_with_more_output_than_one_drain(self) -> None:
        """Keep reading after a session closure until end of file, so no output the peer sent is lost."""
        self.term.render(self.size)
        shown = 0

        def count(data: bytes) -> None:
            nonlocal shown
            shown += len(data)

        output = b"x" * (3 * self.term._SYNCHRONIZED_OUTPUT_DRAIN_LIMIT)
        self.transport.peer.setblocking(True)
        writer = threading.Thread(target=self.transport.output, args=(output,))
        with mock.patch.object(self.term.term, "addstr", side_effect=count):
            writer.start()
            self.transport.write_error = SessionClosedError("gone")
            self.term.keypress(self.size, "x")
            self.assertFalse(self.term.terminated)
            while self.term.feed() is None and shown < len(output):
                pass
            writer.join(WAIT)
            self.transport.peer.close()
            self.term.feed()
        self.assertEqual(len(output), shown)
        self.closed.assert_called_once()

    def test_session_closed_raises_an_error_of_a_signal_handler(self) -> None:
        """Raise an error of a handler run by the output shown after the closure, as feed() does, and log nothing."""
        self.term.render(self.size)
        urwid.connect_signal(self.term, "title", mock.Mock(side_effect=RuntimeError("handler failed")))
        self.transport.output(b"\x1b]2;title\x07")
        self.transport.write_error = SessionClosedError("gone")
        with self.assertNoLogs("urwid.vterm._widget.Terminal"), self.assertRaises(RuntimeError):
            self.term.keypress(self.size, "x")
        self.assertFalse(self.term.terminated)

    def test_other_error(self) -> None:
        """End the session once, and raise the error."""
        for entry in ("key", "alarm"):
            with self.subTest(entry):
                self.setUp()
                with self.assertRaises(RuntimeError):
                    self.fail_writes(RuntimeError("broken"), entry)
                self.assertTrue(self.term.terminated)
                self.closed.assert_called_once()
                self.assertEqual(1, self.transport.closes)


class TransportReportTest(TransportTestBase):
    """Reports are sent only when nothing waits ahead of them; a size report not taken is sent later."""

    def start_with(self, modes: bytes) -> None:
        self.term.render(self.size)
        self.output(modes)
        self.transport.received()

    def test_report_taken_in_part_is_sent_to_the_end(self) -> None:
        """Drop a focus report taken not at all, and send the rest of one taken in part before later input."""
        for accept, sent in ((0, b"x"), (2, b"\x1b[Ix"), (None, b"\x1b[Ix")):
            with self.subTest(accept=accept):
                self.setUp()
                self.start_with(b"\x1b[?1004h")
                self.transport.accept_report = accept
                self.term.keypress(self.size, "focus in")
                self.term.keypress(self.size, "x")
                self.assertEqual(sent, self.transport.received())

    def test_focus_report_not_taken_is_not_sent_later(self) -> None:
        """Send no late focus report once the transport has room."""
        self.start_with(b"\x1b[?1004h")
        self.transport.accept_report = 0
        self.term.keypress(self.size, "focus out")
        self.transport.accept_report = None
        self.term.render(self.size)
        self.assertEqual(b"", self.transport.received())

    def test_size_report_not_taken_is_sent_once_with_the_latest_size(self) -> None:
        """Keep one pending size, replaced by later ones, and let the alarm alone send it when there is room."""
        self.start_with(b"\x1b[?2048h")
        self.transport.accept_report = 0
        self.term.render((41, 10))
        self.term.render((42, 11))
        self.assertEqual(b"", self.transport.received())
        self.transport.accept_report = None
        self.retry()
        self.assertEqual(window_size_report(42, 11).encode(), self.transport.received())
        self.term.render((42, 11))
        self.assertEqual(b"", self.transport.received())

    def test_pending_size_is_dropped_when_the_mode_is_reset(self) -> None:
        """Send no pending size report after the child turned mode 2048 off."""
        self.start_with(b"\x1b[?2048h")
        self.transport.accept_report = 0
        self.term.render((41, 10))
        self.output(b"\x1b[?2048l")
        self.transport.accept_report = None
        self.retry()
        self.assertEqual(b"", self.transport.received())

    def test_report_taken_in_part_is_completed_before_a_newer_size(self) -> None:
        """Complete a size report taken in part even after the mode is reset, and send no newer one."""
        self.start_with(b"\x1b[?2048h")
        self.transport.accept_report = 3
        self.transport.accept = 0
        self.term.render((41, 10))
        self.output(b"\x1b[?2048l")
        self.term.render((42, 10))
        self.transport.accept_report = self.transport.accept = None
        self.retry()
        self.assertEqual(window_size_report(41, 10).encode(), self.transport.received())

    def test_mode_reset_and_set_in_one_read_supersedes_the_pending_size(self) -> None:
        """Send the reply to a new set of mode 2048 once, and no second report for the size that was pending."""
        self.start_with(b"\x1b[?2048h")
        self.transport.accept_report = 0
        self.term.render((41, 10))
        self.output(b"\x1b[?2048l\x1b[?2048h")
        self.transport.accept_report = None
        self.term.render((41, 10))
        self.assertEqual(window_size_report(41, 10).encode(), self.transport.received())

    def test_dropped_reply_leaves_the_current_size_pending(self) -> None:
        """Keep the current size pending when the reply that would supersede it is dropped at the input limit."""
        self.start_with(b"\x1b[?2048h")
        self.transport.accept_report = 0
        self.transport.accept = 0
        self.term.render((41, 10))
        with mock.patch("urwid.vterm._session._UNSENT_INPUT_LIMIT", 0):
            self.output(b"\x1b[?2048l\x1b[?2048h")
        self.assertEqual(b"", self.transport.received())
        self.transport.accept_report = self.transport.accept = None
        self.retry()
        self.assertEqual(window_size_report(41, 10).encode(), self.transport.received())

    def test_older_input_draining_during_the_reply_sends_the_size_once(self) -> None:
        """Write the size once, as the reply after the older input, not ahead of it."""
        self.start_with(b"\x1b[?2048h")
        self.transport.accept_report = 0
        self.transport.accept = 0
        self.term.keypress(self.size, "a")
        self.term.render((41, 10))
        self.transport.accept_report = self.transport.accept = None
        self.output(b"\x1b[?2048l\x1b[?2048h")
        self.assertEqual(b"a" + window_size_report(41, 10).encode(), self.transport.received())


class TransportResizeOrderTest(TransportTestBase):
    """The peer is told a new size after the input typed at the size before, which the transport has not taken yet."""

    def setUp(self) -> None:
        super().setUp()
        self.term.render(self.size)
        self.transport.events.clear()
        self.transport.accept = 0
        self.term.keypress(self.size, "a")

    def test_size_follows_the_input_kept_before_it(self) -> None:
        """Hold the size while the input before it is kept, and give the latest one after that input."""
        self.term.render((41, 10))
        self.term.render((42, 11))
        self.assertEqual([], self.transport.events)
        self.transport.accept = None
        self.retry()
        self.assertEqual([b"a", (42, 11)], self.transport.events)

    def test_each_size_goes_between_the_input_typed_before_and_after_it(self) -> None:
        """Give each held size after the input before it and ahead of the input after it."""
        # a transport that takes a byte at a time, and one that would take all of the input at once
        for accept in (1, None):
            with self.subTest(accept=accept):
                self.setUp()
                self.term.render((41, 10))
                self.term.keypress((41, 10), "b")
                self.term.render((42, 11))
                self.term.keypress((42, 11), "c")
                self.transport.accept = accept
                self.retry()
                self.assertEqual([b"a", (41, 10), b"b", (42, 11), b"c"], self.transport.events)

    def test_size_held_too_long_is_given_anyway(self) -> None:
        """Give the latest held size once the oldest waited the limit for input the peer does not take."""
        clock = [0.0]
        with mock.patch("urwid.vterm._session.time.monotonic", side_effect=lambda: clock[0]):
            self.term.render((41, 10))
            self.term.keypress((41, 10), "b")
            self.term.render((42, 11))
            clock[0] = urwid.vterm._session._HELD_SIZE_LIMIT / 2
            self.retry()
            self.assertEqual([], self.transport.events)
            clock[0] = urwid.vterm._session._HELD_SIZE_LIMIT
            self.retry()
            self.assertEqual([(42, 11)], self.transport.events)
            self.transport.accept = None
            self.retry()
        self.assertEqual([(42, 11), b"ab"], self.transport.events)

    def test_replacing_size_keeps_the_time_of_the_first(self) -> None:
        """Count the limit from the first of the sizes that replaced each other, not from the last."""
        clock = [0.0]
        with mock.patch("urwid.vterm._session.time.monotonic", side_effect=lambda: clock[0]):
            self.term.render((41, 10))
            clock[0] = urwid.vterm._session._HELD_SIZE_LIMIT / 2
            self.term.render((42, 11))
            clock[0] = urwid.vterm._session._HELD_SIZE_LIMIT
            self.retry()
        self.assertEqual([(42, 11)], self.transport.events)

    def test_failed_held_size_is_logged(self) -> None:
        """Log an error of the transport's resize() for a held size, and still write the input after it."""
        self.term.render((41, 10))
        self.term.keypress((41, 10), "b")
        self.transport.accept = None
        with (
            mock.patch.object(self.transport, "resize", side_effect=OSError("no size")),
            self.assertLogs(self.term.logger, "ERROR"),
        ):
            self.retry()
        self.assertEqual([b"a", b"b"], self.transport.events)

    def test_wait_and_feed_after_the_end_returns(self) -> None:
        """A terminated widget waits for nothing and reads nothing, as feed() does."""
        self.term.render(self.size)
        self.term.terminate()

        self.term.wait_and_feed(0.01)

        self.assertTrue(self.term.terminated)

    def test_terminate_drops_the_held_size(self) -> None:
        """Give no held size once the session is ended."""
        self.term.render((41, 10))
        self.term.terminate()
        self.assertEqual([], self.transport.events)

    def test_size_report_follows_the_size(self) -> None:
        """Send an in-band size report after the input before it and after the size it reports."""
        self.transport.accept = None
        self.retry()
        self.output(b"\x1b[?2048h")
        self.transport.received()
        self.transport.events.clear()
        self.transport.accept = 0
        self.term.keypress(self.size, "b")
        self.term.render((41, 10))
        self.transport.accept = None
        self.retry()
        self.assertEqual([b"b", (41, 10), window_size_report(41, 10).encode()], self.transport.events)

    def test_size_is_given_when_the_input_closes(self) -> None:
        """Give the held size once the peer takes no more input, since its output is still shown."""
        self.term.render((41, 10))
        self.transport.write_error = InputClosedError("no more input")
        self.transport.accept = None
        self.retry()
        self.assertEqual([(41, 10)], self.transport.events)


class TerminateRequestTest(TransportTestBase):
    def test_terminate_on_two_threads_closes_the_transport_once(self) -> None:
        """Close the transport once when two threads terminate the widget at the same time."""

        class PausedFlagTerminal(urwid.Terminal):
            """Terminal that runs ``hook`` once, right after the next read of :attr:`terminated`."""

            hook: typing.ClassVar[typing.Callable[[], object] | None] = None

            @property
            def terminated(self) -> bool:
                value = self.__dict__["_terminated"]
                hook, PausedFlagTerminal.hook = PausedFlagTerminal.hook, None
                if hook is not None:
                    hook()
                return value

            @terminated.setter
            def terminated(self, value: bool) -> None:
                self.__dict__["_terminated"] = value

        term = self.make(PausedFlagTerminal)
        patcher = mock.patch.object(self.transport, "close", wraps=self.transport.close)
        close = patcher.start()
        self.addCleanup(patcher.stop)
        interleave(term.terminate, term.terminate, lambda pause: setattr(PausedFlagTerminal, "hook", pause))
        close.assert_called_once_with()

    def test_request_without_a_loop_waits_for_the_next_render(self) -> None:
        """Do nothing at the request with no loop running, and end the session at the next render."""
        self.term.render(self.size)
        self.term.request_terminate()
        self.assertFalse(self.term.terminated)
        self.term.render(self.size)
        self.assertTrue(self.term.terminated)
        self.closed.assert_called_once()

    def test_request_during_the_start_is_honoured_before_the_watch(self) -> None:
        """Let the start complete, register nothing, and end the session in the same operation."""
        self.transport.during_start = self.term.request_terminate
        self.term.render(self.size)
        self.assertEqual(self.size, self.transport.started_at)
        self.loop.watch_file.assert_not_called()
        self.assertTrue(self.term.terminated)
        self.closed.assert_called_once()

    def test_request_from_another_thread_with_a_bare_event_loop(self) -> None:
        """End the session at the next output after a request from another thread, not before."""
        self.term.render(self.size)
        thread = threading.Thread(target=self.term.request_terminate)
        thread.start()
        thread.join(5)
        self.assertFalse(self.term.terminated)
        self.output(b"more")
        self.assertTrue(self.term.terminated)
        self.closed.assert_called_once()
        self.assertEqual(1, self.transport.closes)

    def test_request_on_a_main_loop_and_a_moved_watch(self) -> None:
        """Queue the check on the MainLoop that watches; do nothing there once the watch moved."""
        loop = mock.create_autospec(urwid.MainLoop, instance=True)
        self.term.render(self.size)
        self.term._watch_loop = loop
        self.term.request_terminate()
        callback, queued_loop = loop.call_from_thread.call_args.args
        self.term._watch_loop = self.loop
        callback(queued_loop)
        self.assertFalse(self.term.terminated)
        self.term._watch_loop = loop
        callback(queued_loop)
        self.assertTrue(self.term.terminated)

    def test_request_taken_by_the_watch_of_a_render_without_a_loop(self) -> None:
        """End the session at the watch registration of a render, and read nothing from the closed transport."""
        term = urwid.Terminal(transport=self.transport)
        self.addCleanup(term.terminate)
        closed = mock.Mock()
        urwid.connect_signal(term, "closed", closed)
        with mock.patch.object(term, "_read_display", side_effect=term.request_terminate):
            canvas = term.render(self.size)
        self.assertTrue(term.terminated)
        closed.assert_called_once()
        self.assertEqual(self.size, (canvas.cols(), canvas.rows()))

    def test_request_during_the_watch_registration(self) -> None:
        """End the session for a request that arrives while watch_file() runs and finds no loop to wake."""
        self.loop.watch_file.side_effect = lambda _fd, _callback: self.term.request_terminate()
        resized = mock.Mock()
        urwid.connect_signal(self.term, "resize", resized)
        self.term.render(self.size)
        self.assertTrue(self.term.terminated)
        self.closed.assert_called_once()
        self.loop.remove_watch_file.assert_called_once()
        # nothing follows "closed"
        resized.assert_not_called()

    def test_request_on_a_stopped_main_loop(self) -> None:
        """Keep the request when the MainLoop refuses the call, and act on it at the next operation."""
        loop = mock.create_autospec(urwid.MainLoop, instance=True)
        loop.call_from_thread.side_effect = RuntimeError("not running")
        self.term.render(self.size)
        self.term._watch_loop = loop
        self.term.request_terminate()
        self.term._watch_loop = self.loop
        self.assertEqual("x", self.term.keypress(self.size, "x"))
        self.assertTrue(self.term.terminated)


class SendOverrideWithTransportTest(TransportTestBase):
    def test_reports_reach_an_override_that_calls_the_base(self) -> None:
        """Pass a focus report through a _send override that logs and calls the base, with a transport."""
        with self.assertWarns(DeprecationWarning):

            class Logged(urwid.Terminal):
                logged: typing.ClassVar[list[bytes]] = []

                def _send(self, data: bytes) -> None:
                    self.logged.append(data)
                    super()._send(data)

        self.term = self.make(Logged)
        self.term.render(self.size)
        self.output(b"\x1b[?1004h")
        self.transport.received()
        Logged.logged.clear()
        self.term.keypress(self.size, "focus in")
        self.assertEqual([b"\x1b[I"], Logged.logged)
        self.assertEqual(b"\x1b[I", self.transport.received())


class LegacySendOverrideTest(unittest.TestCase):
    """A subclass without a pty that overrides _send, spawn and the watch hooks gets every kind of report."""

    def test_reports_reach_the_overridden_send(self) -> None:
        """Send a focus report, an in-band size report and alternate-scroll wheel keys through the override."""
        with self.assertWarns(DeprecationWarning):

            class Remote(urwid.Terminal):
                sent: typing.ClassVar[list[bytes]] = []

                def spawn(self) -> None:
                    self.pid = -1

                def _send(self, data: bytes) -> None:
                    self.sent.append(data)

                def add_watch(self) -> None:
                    pass

                def remove_watch(self) -> None:
                    pass

                def set_termsize(self, width: int, height: int) -> None:
                    pass

        term = Remote(["unused"], main_loop=mock.create_autospec(urwid.EventLoop, instance=True))
        with self.assertWarns(PendingDeprecationWarning):
            term.render((20, 5))
        term.term.addstr(b"\x1b[?1004h\x1b[?2048h\x1b[?1049h\x1b[?1007h")
        term.response_buffer.clear()
        Remote.sent.clear()
        term.keypress((20, 5), "focus in")
        term.render((21, 5))
        term.mouse_event((21, 5), "mouse press", 4, 0, 0, focus=True)
        self.assertEqual([b"\x1b[I", window_size_report(21, 5).encode(), b"\x1b[A" * 5], Remote.sent)


class ThreadedTransportWidgetTest(unittest.TestCase):
    def test_widget_over_a_threaded_transport(self) -> None:
        """Show the output the reader passes on, send the size and keys through the writer, and close at termination."""
        loop = mock.create_autospec(urwid.EventLoop, instance=True)
        transport = Channel()
        term = urwid.Terminal(transport=transport, main_loop=loop)
        self.addCleanup(term.terminate)
        term.render((20, 3))
        transport.incoming.put(b"remote")
        fd, callback = loop.watch_file.call_args.args
        self.assertEqual(transport.fileno(), fd)
        with selectors.DefaultSelector() as selector:
            selector.register(fd, selectors.EVENT_READ)
            self.assertTrue(selector.select(WAIT))
        callback()
        self.assertEqual(b"remote", term.render((20, 3)).text[0].rstrip())
        term.keypress((20, 3), "k")
        deadline = time.monotonic() + WAIT
        while len(transport.sent) < 2 and time.monotonic() < deadline:
            time.sleep(0.005)
        # the size of the first render, which the widget gives the started transport, comes before the key
        self.assertEqual([(20, 3), b"k"], transport.sent)
        term.terminate()
        self.assertFalse(any(thread.is_alive() for thread in transport._threads))


@unittest.skipIf(IS_WINDOWS, "replaces the master of a pty, which Windows does not have")
class MasterReplacementTest(unittest.TestCase):
    """Assigning :attr:`Terminal.master` of a watched pty moves the watch as one step."""

    def setUp(self) -> None:
        self.ptys = [pty.openpty() for _ in range(2)]
        # end_child() is mocked below, so nothing else closes them
        for pair in self.ptys:
            for fd in pair:
                self.addCleanup(os.close, fd)
        (self.old, _), (self.new, self.new_child) = self.ptys
        for name in ("kill", "killpg"):
            patcher = mock.patch(f"urwid.vterm._pty.os.{name}", side_effect=forbidden(f"os.{name}"))
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch("urwid.vterm._pty.end_child")
        self.end_child = patcher.start()
        self.addCleanup(patcher.stop)

        self.loop = mock.create_autospec(urwid.EventLoop, instance=True)
        self.loop.watch_file.side_effect = lambda fd, _callback: ("watch", fd)
        self.term = urwid.Terminal(["unused"], main_loop=self.loop)
        self.transport = urwid.vterm._pty.PtyTransport(["unused"], {})
        self.transport.pid, self.transport.master = 4242, self.old
        self.term._transport = self.transport
        self.term._started = True
        self.term.render((20, 3))
        self.term.add_watch()
        self.addCleanup(self.term.terminate)

    def test_assignment_moves_the_watch(self) -> None:
        """Watch the new descriptor only, non-blocking, read its output, and end the child on it."""
        with self.assertWarns(PendingDeprecationWarning):
            self.term.master = self.new
        self.loop.remove_watch_file.assert_called_once_with(("watch", self.old))
        self.assertEqual(mock.call(self.new, self.term.feed), self.loop.watch_file.call_args)
        self.assertTrue(fcntl.fcntl(self.new, fcntl.F_GETFL) & os.O_NONBLOCK)
        os.write(self.new_child, b"moved")
        self.term.feed()
        self.assertEqual(b"moved", self.term.render((20, 3)).text[0].rstrip())
        self.term.terminate()
        self.assertEqual((4242, self.new), self.end_child.call_args.args[:2])

    def test_refused_descriptor_keeps_the_old_one(self) -> None:
        """Put the old descriptor back with its watch, keep retrying the pending input, and raise the refusal."""
        refusal = OSError("refused")
        self.loop.watch_file.side_effect = [refusal, ("watch", self.old)]
        flags = fcntl.fcntl(self.new, fcntl.F_GETFL)
        with mock.patch.object(urwid.vterm._pty.PtyTransport, "write", return_value=0):
            self.term._unsent += b"queued"
            with self.assertWarns(PendingDeprecationWarning), self.assertRaises(OSError) as raised:
                self.term.master = self.new
        self.assertIs(refusal, raised.exception)
        self.assertEqual(self.old, self.term.master)
        self.assertEqual(mock.call(self.old, self.term.feed), self.loop.watch_file.call_args)
        self.assertEqual(flags, fcntl.fcntl(self.new, fcntl.F_GETFL))
        self.assertIsNotNone(self.term._unsent_retry)

    def test_refusal_of_both_descriptors_raises_the_first(self) -> None:
        """End the session when the old descriptor is refused too, and raise the refusal of the new one."""
        first = OSError("new refused")
        self.loop.watch_file.side_effect = [first, OSError("old refused")]
        with (
            self.assertWarns(PendingDeprecationWarning),
            self.assertLogs("urwid.vterm._widget.Terminal", "ERROR"),
            self.assertRaises(OSError) as raised,
        ):
            self.term.master = self.new
        self.assertIs(first, raised.exception)
        self.assertTrue(self.term.terminated)

    def test_assignment_before_the_watch_makes_it_non_blocking(self) -> None:
        """Make a descriptor assigned while nothing watches non-blocking, as the start makes its own."""
        self.term.remove_watch()
        with self.assertWarns(PendingDeprecationWarning):
            self.term.master = self.new
        self.assertEqual(self.new, self.transport.master)
        self.assertTrue(fcntl.fcntl(self.new, fcntl.F_GETFL) & os.O_NONBLOCK)


if __name__ == "__main__":
    unittest.main()
