from __future__ import annotations

import signal
import typing
import unittest

import urwid
from tests.event_loops.util import (
    IS_WINDOWS,
    ClosingSocketPair,
    EventLoopTestMixin,
    MainLoopTestMixin,
)

if typing.TYPE_CHECKING:
    import socket

try:
    import twisted
    import twisted.internet.defer
    import twisted.internet.error
    import twisted.internet.testing
except ImportError:
    TWISTED_AVAILABLE = False
else:
    TWISTED_AVAILABLE = True


@unittest.skipUnless(TWISTED_AVAILABLE, "Twisted is not available")
@unittest.skipIf(
    IS_WINDOWS,
    "Windows is temporary not supported by TwistedEventLoop due to race conditions.",
)
class TwistedEventLoopTest(unittest.TestCase, EventLoopTestMixin, MainLoopTestMixin):
    def setUp(self):
        self.evl = urwid.TwistedEventLoop()

    # can't restart twisted reactor, so use shortened tests
    def test_event_loop(self):
        pass

    def test_remove_alarm(self):
        pass

    def test_remove_watch_file(self):
        pass

    def test_remove_enter_idle(self):
        pass

    def test_alarm_reschedule(self):
        pass

    def test_idle_callback_exit_main_loop_stops_the_loop(self) -> None:
        """Skipped: the shared test stops the reactor, which cannot be started again."""

    def test_idle_callback_error_is_raised_from_run(self) -> None:
        """Skipped: the shared test stops the reactor, which cannot be started again."""

    def test_alarm_set_by_idle_callback_runs_on_time(self) -> None:
        """Skipped: the shared test stops the reactor, which cannot be started again."""

    def test_idle_callback_setting_an_alarm_does_not_repeat_idle(self) -> None:
        """Skipped: the shared test stops the reactor, which cannot be started again."""

    def test_remove_alarm_after_it_fired(self) -> None:
        """Skipped: the shared test stops the reactor, which cannot be started again."""

    def _main_loop_event_loop(self) -> urwid.EventLoop:
        """Return a loop on a reactor of its own: the shared reactor cannot be started again."""
        from twisted.internet.selectreactor import SelectReactor

        reactor = SelectReactor()
        self.addCleanup(reactor.waker.connectionLost, None)
        # reactor.run() points SIGINT and SIGTERM at this reactor and never restores them
        for signum in (signal.SIGINT, signal.SIGTERM):
            self.addCleanup(signal.signal, signum, signal.getsignal(signum))
        return urwid.TwistedEventLoop(reactor=reactor)

    def test_check_run_while_startup_is_pending(self) -> None:
        """A run is refused once the reactor's run() was called, before it reports running."""
        evl = typing.cast("urwid.TwistedEventLoop", self._main_loop_event_loop())
        reactor = evl.reactor
        unmanaged = urwid.TwistedEventLoop(reactor=reactor, manage_reactor=False)
        startup: twisted.internet.defer.Deferred[None] = twisted.internet.defer.Deferred()
        # A before-startup trigger that has not fired keeps the reactor out of the running state.
        reactor.addSystemEventTrigger("before", "startup", lambda: startup)
        seen: list[object] = []

        def probe() -> None:
            # Twisted logs and swallows an exception from a callLater callback, so every outcome is recorded.
            try:
                seen.append(reactor.running)
                for loop in (evl, unmanaged):
                    try:
                        loop._check_run()
                    except twisted.internet.error.ReactorAlreadyRunning:
                        seen.append("refused" if loop is evl else "unmanaged refused")
            finally:
                startup.callback(None)

        reactor.callLater(0, probe)
        reactor.callWhenRunning(reactor.stop)
        guard = reactor.callLater(10, reactor.stop)
        reactor.run()
        if guard.active():
            guard.cancel()

        self.assertEqual([False, "refused"], seen)

    def test_check_run_with_a_reactor_that_is_not_a_reactor_base(self) -> None:
        """A reactor such as MemoryReactorClock is checked through its public running attribute."""
        reactor = twisted.internet.testing.MemoryReactorClock()
        evl = urwid.TwistedEventLoop(reactor=reactor)
        unmanaged = urwid.TwistedEventLoop(reactor=reactor, manage_reactor=False)
        seen: list[str] = []

        def probe() -> None:
            for loop in (evl, unmanaged):
                try:
                    loop._check_run()
                except twisted.internet.error.ReactorAlreadyRunning:
                    seen.append("refused" if loop is evl else "unmanaged refused")

        evl._check_run()
        # Its run() reports running only while it calls these hooks, then stops and returns.
        reactor.callWhenRunning(probe)
        reactor.run()

        self.assertEqual(["refused"], seen)

    def test_watch_file_twice_replaces_the_watch(self) -> None:
        """A second watch on one descriptor replaces the first one in the reactor."""
        from twisted.internet.selectreactor import SelectReactor

        # The epoll reactor keeps one reader per descriptor by itself; the select reactor keeps every one added.
        reactor = SelectReactor()
        self.addCleanup(reactor.waker.connectionLost, None)
        evl = urwid.TwistedEventLoop(reactor=reactor, manage_reactor=False)
        with ClosingSocketPair() as (rd, _wr):
            evl.watch_file(rd.fileno(), lambda: None)
            handle = evl.watch_file(rd.fileno(), lambda: None)
            try:
                watching = [reader for reader in reactor.getReaders() if reader.fileno() == rd.fileno()]
                self.assertEqual(1, len(watching))
            finally:
                evl.remove_watch_file(handle)

    def test_idle_callback_may_change_the_idle_callbacks(self) -> None:
        """An idle callback that removes itself and adds another does not break idle handling."""
        from twisted.internet.task import Clock

        clock = Clock()
        evl = urwid.TwistedEventLoop(reactor=clock, manage_reactor=False)
        out: list[str] = []
        handles: list[int] = []

        def once() -> None:
            out.append("once")
            evl.remove_enter_idle(handles[0])
            handles.append(evl.enter_idle(lambda: out.append("waiting")))

        handles.append(evl.enter_idle(once))
        with self.assertNoLogs(evl.logger):
            clock.advance(1)
            evl.alarm(0, lambda: None)
            clock.advance(1)
            clock.advance(1)
        self.assertEqual(["once", "waiting"], out)

    def test_idle_callback_error_keeps_idle_callbacks_running(self) -> None:
        """An idle callback that raises is logged and does not stop later idle passes."""
        from twisted.internet.task import Clock

        clock = Clock()
        evl = urwid.TwistedEventLoop(reactor=clock, manage_reactor=False)
        out: list[str] = []

        def fail_once() -> None:
            out.append("idle")
            if len(out) == 1:
                raise ZeroDivisionError

        evl.enter_idle(fail_once)
        with self.assertLogs(evl.logger, "ERROR"):
            clock.advance(1)
        evl.alarm(0, lambda: None)
        clock.advance(1)
        clock.advance(1)
        self.assertEqual(["idle", "idle"], out)

    def test_run(self):
        from twisted.internet import threads

        evl = self.evl
        out = []
        wr: socket.socket
        rd: socket.socket

        def step2() -> str:
            data = rd.recv(2).decode("ascii")
            out.append(data)
            return data  # the watch must stay: Twisted stops watching when the descriptor's doRead() returns this

        def say_hello():
            out.append("hello")

        def say_waiting():
            out.append("waiting")

        def test_remove_alarm():
            handle = evl.alarm(50, lambda: None)
            self.assertTrue(evl.remove_alarm(handle))
            self.assertFalse(evl.remove_alarm(handle))
            out.append("remove_alarm ok")

        def test_remove_watch_file():
            with ClosingSocketPair() as (rd_, _wr):
                handle = evl.watch_file(rd_.fileno(), lambda: None)
                self.assertTrue(evl.remove_watch_file(handle))
                self.assertFalse(evl.remove_watch_file(handle))

            out.append("remove_watch_file ok")

        def test_threaded():
            out.append("schedule to thread")
            threads.deferToThread(func).addCallback(callback)

        def func() -> bool:
            out.append("future called")
            return True

        def callback(result: bool) -> None:
            out.append(f"callback called with future outcome: {result}")

        def exit_clean() -> typing.NoReturn:
            out.append("clean exit")
            raise urwid.ExitMainLoop

        def exit_error() -> typing.NoReturn:
            1 / 0

        with ClosingSocketPair() as (rd, wr):
            self.assertEqual(wr.send(b"data"), 4)

            _handle = evl.watch_file(rd.fileno(), step2)
            self._exit_once_seen(out, exit_clean, "callback called with future outcome: True")
            _handle = evl.alarm(0.05, say_hello)
            _handle = evl.alarm(0.06, test_remove_alarm)
            _handle = evl.alarm(0.07, test_remove_watch_file)
            _handle = evl.alarm(0.08, test_threaded)
            self.assertEqual(evl.enter_idle(say_waiting), 1)
            evl.run()

        self.assertIn("da", out)
        self.assertIn("ta", out)
        self.assertIn("hello", out)
        self.assertIn("remove_alarm ok", out)
        self.assertIn("clean exit", out)
        self.assertIn("schedule to thread", out)
        self.assertIn("future called", out)
        self.assertIn("callback called with future outcome: True", out)

    def test_error(self):
        evl = self.evl
        evl.alarm(0, lambda: 1 / 0)  # Simulate error in event loop
        self.assertRaises(ZeroDivisionError, evl.run)

    @unittest.skip("not implemented for twisted event loop")
    def test_run_in_executor(self):
        """Not implemented for twisted event loop."""
