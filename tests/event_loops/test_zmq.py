from __future__ import annotations

import asyncio
import typing
import unittest
from unittest import mock

import urwid
from tests.event_loops.util import (
    IS_WINDOWS,
    AlarmFairnessTestMixin,
    ClosingSocketPair,
    EventLoopTestMixin,
    MainLoopTestMixin,
    StaleReadyWatchTestMixin,
)

try:
    import zmq
except ImportError:
    ZMQ_AVAILABLE = False
else:
    ZMQ_AVAILABLE = True


@unittest.skipUnless(ZMQ_AVAILABLE, "ZMQ is not available")
@unittest.skipIf(IS_WINDOWS, "ZMQEventLoop is not supported under windows")
class ZMQEventLoopTest(
    unittest.TestCase,
    EventLoopTestMixin,
    StaleReadyWatchTestMixin,
    AlarmFairnessTestMixin,
    MainLoopTestMixin,
):
    run_inside_other_asyncio_loop_refused = True

    def setUp(self):
        self.evl = urwid.ZMQEventLoop()

    def _poll_once(self) -> None:
        """Run one iteration of the loop."""
        asyncio.run(self.evl._loop())

    def test_check_run_inside_a_running_loop_unless_asyncio_run_is_replaced(self) -> None:
        """Inside a running loop, the run is refused unless asyncio.run() was replaced, as nest_asyncio does."""
        other = asyncio.new_event_loop()
        self.addCleanup(other.close)

        async def scenario() -> None:
            with self.assertRaisesRegex(RuntimeError, r"asyncio\.run\(\) cannot be called from a running event loop"):
                self.evl._check_run()
            with mock.patch("asyncio.run"):
                self.evl._check_run()

        other.run_until_complete(scenario())

    def test_run_on_a_running_loop_restores_its_handler_and_the_outer_task(self) -> None:
        """A run nested under nest_asyncio gives back the loop's own handler and the outer run's main task."""

        def previous_handler(_loop: asyncio.AbstractEventLoop, _context: dict[str, typing.Any]) -> None:
            """Stand in for an exception handler the application installed."""

        # Stand in for the main task of an outer run of the same event loop.
        running_outer = mock.Mock(spec=asyncio.Task, **{"done.return_value": False})
        finished_outer = mock.Mock(spec=asyncio.Task, **{"done.return_value": True})
        later_run = mock.Mock(spec=asyncio.Task, **{"done.return_value": False})
        cases = [
            ("outer run still going", running_outer, False, running_outer),
            ("outer run finished first", finished_outer, False, None),
            ("another run became the main task", running_outer, True, later_run),
        ]
        for name, outer_task, replaced, expected in cases:
            with self.subTest(name):
                evl = urwid.ZMQEventLoop()
                other = asyncio.new_event_loop()
                self.addCleanup(other.close)
                other.set_exception_handler(previous_handler)
                evl._main_task = outer_task

                def stop(evl: urwid.ZMQEventLoop = evl, replaced: bool = replaced) -> typing.NoReturn:
                    if replaced:
                        evl._main_task = later_run
                    raise urwid.ExitMainLoop

                evl.alarm(0, stop)
                guard = other.call_later(10, other.stop)
                other.run_until_complete(evl._run_async())
                guard.cancel()

                self.assertIs(previous_handler, other.get_exception_handler())
                self.assertIs(expected, evl._main_task)

    def test_fractional_poll_timeout_does_not_busy_spin(self):
        called = []
        self.evl._did_something = False
        with (
            mock.patch("urwid.event_loop.zmq_loop.time.monotonic", return_value=100.0),
            mock.patch.object(self.evl._poller, "poll", new_callable=mock.AsyncMock, return_value=[]) as poll,
        ):
            self.evl.alarm(0.0005, lambda: called.append("alarm"))
            self._poll_once()

        poll.assert_awaited_once_with(1)
        self.assertEqual([], called)

    def test_expired_alarm_runs_while_a_queue_stays_readable(self):
        called = []
        ctx = zmq.Context.instance()
        pull = ctx.socket(zmq.PULL)
        push = ctx.socket(zmq.PUSH)
        try:
            address = f"inproc://{self.id()}"
            pull.bind(address)
            push.connect(address)
            push.send(b"x")
            self.assertTrue(pull.poll(1000, zmq.POLLIN))
            self.evl.watch_queue(pull, lambda: called.append("ready"))
            self.evl.alarm(0, lambda: called.append("alarm"))

            self._poll_once()

            self.assertEqual(["ready", "alarm"], called)
        finally:
            self.evl.remove_watch_queue(pull)
            pull.close(linger=0)
            push.close(linger=0)

    def test_async_expired_alarm_runs_while_a_descriptor_stays_readable(self):
        called = []

        async def on_alarm() -> None:
            called.append("alarm")

        with ClosingSocketPair() as (rd, wr):
            self.evl.watch_file(rd, lambda: called.append("ready"))
            wr.send(b"x")
            self.evl.alarm(0, on_alarm)

            self._poll_once()

        self.assertEqual(["ready", "alarm"], called)

    def test_async_callback_error_stops_the_loop_while_its_task_is_referenced(self):
        """A failing async callback stops the loop without waiting for its task to be garbage collected."""
        evl = self.evl
        tasks: list[asyncio.Task[typing.Any] | None] = []
        out: list[str] = []

        async def error_coro() -> typing.NoReturn:
            tasks.append(asyncio.current_task())
            raise ZeroDivisionError

        def guard_exit() -> typing.NoReturn:
            out.append("guard exit")
            raise urwid.ExitMainLoop

        evl.alarm(0, error_coro)
        evl.alarm(5, guard_exit)
        self.assertRaises(ZeroDivisionError, evl.run)
        self.assertEqual([], out)

    def test_watch_queue_and_remove_watch_queue(self):
        evl = self.evl
        out: list[bytes] = []
        ctx = zmq.Context.instance()
        pull = ctx.socket(zmq.PULL)
        push = ctx.socket(zmq.PUSH)
        try:
            address = f"inproc://{self.id()}"
            pull.bind(address)
            push.connect(address)

            def on_ready() -> typing.NoReturn:
                out.append(pull.recv())
                raise urwid.ExitMainLoop

            handle = evl.watch_queue(pull, on_ready)
            push.send(b"hi")
            evl.run()

            self.assertEqual([b"hi"], out)
            self.assertTrue(evl.remove_watch_queue(handle))
            self.assertFalse(evl.remove_watch_queue(handle))
        finally:
            pull.close()
            push.close()

    def test_watch_file_with_a_zmq_socket(self):
        """A zmq socket given to watch_file() is called back when it has a message."""
        evl = self.evl
        out: list[bytes] = []
        ctx = zmq.Context.instance()
        pull = ctx.socket(zmq.PULL)
        push = ctx.socket(zmq.PUSH)
        try:
            address = f"inproc://{self.id()}"
            pull.bind(address)
            push.connect(address)

            def on_ready() -> typing.NoReturn:
                out.append(pull.recv())
                raise urwid.ExitMainLoop

            def give_up() -> typing.NoReturn:
                raise urwid.ExitMainLoop

            evl.watch_file(pull, on_ready)
            evl.alarm(5, give_up)  # a missed event fails the assertion below instead of hanging the run
            push.send(b"hi")
            evl.run()

            self.assertEqual([b"hi"], out)
            self.assertTrue(evl.remove_watch_file(pull))
        finally:
            pull.close()
            push.close()

    def test_zmq_socket_has_one_watch_for_file_and_queue(self):
        """watch_file() and watch_queue() set the same watch on a zmq socket, and either remove call clears it."""
        evl = self.evl
        pull = zmq.Context.instance().socket(zmq.PULL)
        try:
            evl.watch_file(pull, lambda: None)
            with self.assertRaises(ValueError):
                evl.watch_queue(pull, lambda: None)
            self.assertTrue(evl.remove_watch_queue(pull))
            self.assertFalse(evl.remove_watch_file(pull))

            evl.watch_queue(pull, lambda: None)
            self.assertTrue(evl.remove_watch_file(pull))
            self.assertFalse(evl.remove_watch_queue(pull))
        finally:
            pull.close()

    def test_remove_watch_file_by_object_or_descriptor(self):
        """A watch is removed from the poller whether it is named by the object or by its descriptor number."""
        evl = self.evl
        called = []
        with ClosingSocketPair() as (rd_1, wr_1), ClosingSocketPair() as (rd_2, wr_2):
            evl.watch_file(rd_1, lambda: called.append("by object"))
            evl.watch_file(rd_2.fileno(), lambda: called.append("by descriptor"))

            self.assertTrue(evl.remove_watch_file(rd_1.fileno()))
            self.assertTrue(evl.remove_watch_file(rd_2))
            self.assertFalse(evl.remove_watch_file(rd_1))
            wr_1.send(b"x")
            wr_2.send(b"x")

            def stop() -> typing.NoReturn:
                raise urwid.ExitMainLoop

            evl.alarm(0, stop)
            evl.run()

        self.assertEqual([], called)

    def test_watch_queue_rejects_a_queue_already_being_watched(self):
        evl = self.evl
        pull = zmq.Context.instance().socket(zmq.PULL)
        try:
            evl.watch_queue(pull, lambda: None)
            with self.assertRaises(ValueError):
                evl.watch_queue(pull, lambda: None)
        finally:
            evl.remove_watch_queue(pull)
            pull.close()

    def test_remove_watch_queue_missing_handle(self):
        evl = self.evl
        pull = zmq.Context.instance().socket(zmq.PULL)
        try:
            self.assertFalse(evl.remove_watch_queue(pull))
        finally:
            pull.close()

    def test_async_alarm_callback(self):
        evl = self.evl
        out: list[str] = []

        async def step1() -> typing.NoReturn:
            out.append("async alarm")
            raise urwid.ExitMainLoop

        evl.alarm(0, step1)
        evl.run()
        self.assertEqual(["async alarm"], out)

    def test_async_watch_file_callback(self):
        evl = self.evl
        out: list[str] = []

        with ClosingSocketPair() as (rd, wr):
            # Non-blocking: the fd stays readable for one extra event loop
            # tick after the async callback is scheduled, so it may fire
            # again with no data left to read.
            rd.setblocking(False)

            async def step2() -> None:
                try:
                    data = rd.recv(2)
                except BlockingIOError:
                    return
                out.append(data.decode("ascii"))
                raise urwid.ExitMainLoop

            handle = evl.watch_file(rd.fileno(), step2)
            wr.send(b"hi")
            evl.run()
            evl.remove_watch_file(handle)

        self.assertEqual(["hi"], out)

    def test_async_enter_idle_callback(self):
        evl = self.evl
        out: list[str] = []

        async def say_waiting() -> None:
            out.append("waiting")

        def say_hello() -> None:
            out.append("hello")

        def exit_clean() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        evl.enter_idle(say_waiting)
        evl.alarm(0.005, say_hello)
        self._exit_once_seen(out, exit_clean, "waiting")
        evl.run()
        self.assertIn("waiting", out)

    def test_async_alarm_callback_error(self):
        evl = self.evl

        async def error_coro() -> typing.NoReturn:
            1 / 0  # Simulate error in coroutine

        evl.alarm(0, error_coro)
        self.assertRaises(ZeroDivisionError, evl.run)

    def test_async_callback_runs_concurrently_as_a_background_task(self):
        # ZMQEventLoop runs on top of an asyncio loop (via zmq.asyncio.Poller), so an
        # async def callback is scheduled as a background task there just like on
        # AsyncioEventLoop/TornadoEventLoop: the rest of the loop keeps running rather
        # than waiting for the callback's own internal awaits to resolve.
        evl = self.evl
        out: list[str] = []

        async def slow() -> None:
            out.append("start")
            await asyncio.sleep(10)  # long enough to still be pending when the loop exits
            out.append("end")

        def exit_clean() -> typing.NoReturn:
            out.append("exit")
            raise urwid.ExitMainLoop

        evl.alarm(0, slow)
        evl.alarm(0, exit_clean)
        evl.run()
        self.assertEqual(["start", "exit"], out)

    def test_exception_handler_is_a_no_op_once_the_main_task_is_gone(self):
        # _run_async() clears _main_task in its finally block once the loop stops, so a
        # background task's exception that only surfaces during interpreter/loop shutdown
        # (after _run_async() itself has already returned) must not crash trying to
        # cancel a task that no longer exists.
        evl = self.evl
        self.assertIsNone(evl._main_task)

        evl._exception_handler(typing.cast("typing.Any", None), {"exception": RuntimeError("boom")})

        self.assertIsInstance(evl._exc, RuntimeError)
