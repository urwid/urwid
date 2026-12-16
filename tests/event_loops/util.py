from __future__ import annotations

import asyncio
import concurrent.futures
import socket
import sys
import threading
import time
import typing
from unittest import mock

import urwid
from tests.util import external_loop

if typing.TYPE_CHECKING:
    from collections.abc import Callable
    from concurrent.futures import Future
    from types import TracebackType

IS_WINDOWS = sys.platform == "win32"


class ClosingSocketPair(typing.ContextManager[tuple[socket.socket, socket.socket]]):
    __slots__ = ("rd_s", "wr_s")

    def __init__(self) -> None:
        self.rd_s: socket.socket | None = None
        self.wr_s: socket.socket | None = None

    def __enter__(self) -> tuple[socket.socket, socket.socket]:
        self.rd_s, self.wr_s = socket.socketpair()
        return self.rd_s, self.wr_s

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        if self.rd_s is not None:
            self.rd_s.close()
        if self.wr_s is not None:
            self.wr_s.close()


class EventLoopTestMixin:
    evl: urwid.EventLoop

    def _exit_once_seen(self, out: list[str], exit_clean: Callable[[], typing.NoReturn], *expected: str) -> None:
        """Call *exit_clean* from an alarm once every string in *expected* is in *out*.

        Work the test waits for can finish after any fixed delay on a loaded machine, and alarms that are due
        together run in one pass, so a loop started late can stop before it was ever idle. The check repeats on
        a short alarm and calls *exit_clean* anyway after a generous deadline, so work that never happens fails
        the test instead of hanging it.
        """
        deadline = time.monotonic() + 10

        def exit_once_seen() -> None:
            if not set(expected).issubset(out) and time.monotonic() < deadline:
                self.evl.alarm(0.005, exit_once_seen)
                return
            exit_clean()

        self.evl.alarm(0.01, exit_once_seen)

    def test_event_loop(self):
        evl: urwid.EventLoop = self.evl
        out = []
        rd: socket.socket
        wr: socket.socket

        def step1():
            out.append("writing")
            wr.send(b"hi")

        def step2():
            out.append(rd.recv(2).decode("ascii"))
            raise urwid.ExitMainLoop

        with ClosingSocketPair() as (rd, wr):
            _handle = evl.alarm(0, step1)
            _handle = evl.watch_file(rd.fileno(), step2)

            evl.run()

        self.assertEqual(out, ["writing", "hi"])

    def test_remove_alarm(self):
        evl: urwid.EventLoop = self.evl
        handle = evl.alarm(50, lambda: None)

        def step1():
            self.assertTrue(evl.remove_alarm(handle))
            self.assertFalse(evl.remove_alarm(handle))
            raise urwid.ExitMainLoop

        evl.alarm(0, step1)
        evl.run()

    def test_remove_watch_file(self):
        evl: urwid.EventLoop = self.evl

        with ClosingSocketPair() as (rd, _wr):
            handle = evl.watch_file(rd.fileno(), lambda: None)

            def step1():
                self.assertTrue(evl.remove_watch_file(handle))
                self.assertFalse(evl.remove_watch_file(handle))
                raise urwid.ExitMainLoop

            evl.alarm(0, step1)
            evl.run()

    def test_remove_enter_idle(self):
        evl: urwid.EventLoop = self.evl
        out: list[str] = []

        handle = evl.enter_idle(lambda: out.append("idle"))
        self.assertTrue(evl.remove_enter_idle(handle))
        self.assertFalse(evl.remove_enter_idle(handle))

        def exit_clean() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        evl.alarm(0.01, exit_clean)
        evl.run()
        self.assertEqual([], out)

    def test_alarm_reschedule(self):
        """Reschedule a short alarm until work completes, then exit the loop."""
        evl: urwid.EventLoop = self.evl
        ticks: list[int] = []
        remaining = 3

        def tick() -> None:
            nonlocal remaining
            remaining -= 1
            ticks.append(remaining)
            if remaining:
                evl.alarm(0.01, tick)
            else:
                raise urwid.ExitMainLoop

        evl.alarm(0.01, tick)
        evl.run()
        self.assertEqual([2, 1, 0], ticks)

    def test_idle_callback_exit_main_loop_stops_the_loop(self) -> None:
        """ExitMainLoop raised by an idle callback stops the loop cleanly, as from an alarm callback."""
        evl = self.evl
        out: list[str] = []

        def exit_clean() -> typing.NoReturn:
            out.append("clean exit")
            raise urwid.ExitMainLoop

        def guard_exit() -> typing.NoReturn:
            out.append("guard exit")
            raise urwid.ExitMainLoop

        evl.enter_idle(exit_clean)
        self._exit_once_seen(out, guard_exit, "clean exit")
        evl.run()
        self.assertEqual(["clean exit"], out)

    def test_idle_callback_may_change_the_idle_callbacks(self) -> None:
        """An idle callback that removes itself and adds another does not break the loop."""
        evl = self.evl
        out: list[str] = []
        handles: list[int] = []

        def once() -> None:
            out.append("once")
            evl.remove_enter_idle(handles[0])
            handles.append(evl.enter_idle(lambda: out.append("waiting")))

        def exit_clean() -> typing.NoReturn:
            out.append("clean exit")
            raise urwid.ExitMainLoop

        handles.append(evl.enter_idle(once))
        self._exit_once_seen(out, exit_clean, "waiting")
        evl.run()
        self.assertEqual("once", out[0])
        self.assertIn("waiting", out)
        self.assertEqual("clean exit", out[-1])

    def test_idle_callback_error_is_raised_from_run(self) -> None:
        """An exception raised by an idle callback stops the loop and is raised from run()."""
        evl = self.evl
        out: list[str] = []

        def exit_error() -> typing.NoReturn:
            out.append("error")
            raise ZeroDivisionError

        def guard_exit() -> typing.NoReturn:
            out.append("guard exit")
            raise urwid.ExitMainLoop

        evl.enter_idle(exit_error)
        self._exit_once_seen(out, guard_exit, "error")
        self.assertRaises(ZeroDivisionError, evl.run)
        self.assertEqual(["error"], out)

    def test_alarm_set_by_idle_callback_runs_on_time(self) -> None:
        """An alarm set by an idle callback fires when due, without waiting for another event."""
        evl = self.evl
        out: list[str] = []

        def set_exit_alarm() -> None:
            # Set once the loop has nothing due before the guard alarm.
            if "ready" in out and "alarm set" not in out:
                out.append("alarm set")
                evl.alarm(0.01, exit_clean)

        def exit_clean() -> typing.NoReturn:
            out.append("clean exit")
            raise urwid.ExitMainLoop

        def guard_exit() -> typing.NoReturn:
            out.append("guard exit")
            raise urwid.ExitMainLoop

        evl.enter_idle(set_exit_alarm)
        evl.alarm(0.005, lambda: out.append("ready"))
        evl.alarm(5, guard_exit)
        evl.run()
        self.assertEqual(["ready", "alarm set", "clean exit"], out)

    def test_idle_callback_setting_an_alarm_does_not_repeat_idle(self) -> None:
        """An idle callback that sets an alarm on each pass does not cause another idle pass by that alone."""
        evl = self.evl
        idle_passes: list[None] = []

        def set_alarm() -> None:
            idle_passes.append(None)
            evl.alarm(10, lambda: None)

        def exit_clean() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        evl.enter_idle(set_alarm)
        evl.alarm(0.2, exit_clean)
        evl.run()
        self.assertLess(len(idle_passes), 10)

    def test_remove_alarm_after_it_fired(self) -> None:
        """Removing an alarm that has already fired reports that it was not pending."""
        evl = self.evl
        out: list[bool] = []
        fired = evl.alarm(0, lambda: None)

        def check() -> typing.NoReturn:
            out.append(evl.remove_alarm(fired))
            raise urwid.ExitMainLoop

        evl.alarm(0.01, check)
        evl.run()
        self.assertEqual([False], out)

    def test_watch_file_twice_replaces_the_watch(self) -> None:
        """A second watch on one descriptor replaces the first one."""
        evl = self.evl
        out: list[str] = []

        with ClosingSocketPair() as (rd, wr):

            def first() -> None:
                out.append("first")

            def second() -> typing.NoReturn:
                out.append(rd.recv(2).decode("ascii"))
                raise urwid.ExitMainLoop

            def guard_exit() -> typing.NoReturn:
                out.append("guard exit")
                raise urwid.ExitMainLoop

            evl.watch_file(rd.fileno(), first)
            handle = evl.watch_file(rd.fileno(), second)
            evl.alarm(5, guard_exit)
            wr.send(b"hi")
            evl.run()
            evl.remove_watch_file(handle)

        self.assertEqual(["hi"], out)

    _expected_idle_handle = 1

    def test_run(self):
        evl: urwid.EventLoop = self.evl
        out = []
        wr: socket.socket
        rd: socket.socket

        def say_hello():
            out.append("hello")

        def say_waiting():
            out.append("waiting")

        def exit_clean() -> typing.NoReturn:
            out.append("clean exit")
            raise urwid.ExitMainLoop

        def exit_error() -> typing.NoReturn:
            1 / 0

        with ClosingSocketPair() as (rd, wr):
            self.assertEqual(wr.send(b"data"), 4)

            self._exit_once_seen(out, exit_clean, "waiting", "hello")
            _handle = evl.alarm(0.005, say_hello)
            idle_handle = evl.enter_idle(say_waiting)
            if self._expected_idle_handle is not None:
                self.assertEqual(idle_handle, 1)

            evl.run()
            self.assertTrue("waiting" in out, out)
            self.assertTrue("hello" in out, out)
            self.assertTrue("clean exit" in out, out)
            handle = evl.watch_file(rd.fileno(), exit_clean)
            del out[:]

            evl.run()
            self.assertEqual(["clean exit"], out)
            self.assertTrue(evl.remove_watch_file(handle))
            _handle = evl.alarm(0, exit_error)
            self.assertRaises(ZeroDivisionError, evl.run)
            _handle = evl.watch_file(rd.fileno(), exit_error)
            self.assertRaises(ZeroDivisionError, evl.run)

    def test_run_in_executor(self):
        out: list[str] = []

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:

            def start():
                out.append("started")
                self.evl.run_in_executor(executor, func).add_done_callback(callback)

            def func() -> bool:
                out.append("future called")
                return True

            def callback(fut: Future) -> None:
                out.append(f"callback called with future outcome: {fut.result()}")

            def exit_clean() -> typing.NoReturn:
                out.append("clean exit")
                raise urwid.ExitMainLoop

            self._exit_once_seen(out, exit_clean, "callback called with future outcome: True")
            _handle = self.evl.alarm(0.005, start)
            self.evl.run()

        self.assertEqual(
            [
                "started",
                "future called",
                "callback called with future outcome: True",
                "clean exit",
            ],
            out,
        )


class StaleReadyWatchTestMixin:
    """Descriptors reported ready together, where an earlier callback changes the watch of a later one."""

    def _poll_once(self) -> None:
        """Run one iteration of the loop."""
        raise NotImplementedError

    def test_watch_removed_by_earlier_callback_is_skipped(self):
        """A descriptor that was ready but lost its watch earlier in the same pass is not called back."""
        evl = self.evl
        called = []
        with ClosingSocketPair() as (rd_1, wr_1), ClosingSocketPair() as (rd_2, wr_2):

            def first() -> None:
                called.append("first")
                evl.remove_watch_file(rd_2.fileno())

            def second() -> None:
                called.append("second")
                evl.remove_watch_file(rd_1.fileno())

            evl.watch_file(rd_1.fileno(), first)
            evl.watch_file(rd_2.fileno(), second)
            wr_1.send(b"x")
            wr_2.send(b"x")

            self._poll_once()

        # Both descriptors were ready; whichever callback ran first removed the other one's watch.
        self.assertEqual(1, len(called))

    def test_watch_replaced_by_earlier_callback_is_skipped(self):
        """A watch replaced earlier in the same pass is not called with the readiness seen for the old one."""
        evl = self.evl
        called = []
        with ClosingSocketPair() as (rd_1, wr_1), ClosingSocketPair() as (rd_2, wr_2):

            def replacement() -> None:
                called.append("replacement")

            def first() -> None:
                called.append("first")
                evl.remove_watch_file(rd_2.fileno())
                evl.watch_file(rd_2.fileno(), replacement)

            def second() -> None:
                called.append("second")
                evl.remove_watch_file(rd_1.fileno())
                evl.watch_file(rd_1.fileno(), replacement)

            evl.watch_file(rd_1.fileno(), first)
            evl.watch_file(rd_2.fileno(), second)
            wr_1.send(b"x")
            wr_2.send(b"x")

            self._poll_once()

        self.assertEqual(1, len(called))
        self.assertNotIn("replacement", called)


class AlarmFairnessTestMixin:
    def test_alarm_ignores_a_wall_clock_step(self):
        """An alarm does not run early when the wall clock is set forward after it was scheduled."""
        called = []
        self.evl._did_something = True  # pylint: disable=protected-access  # poll without waiting for the alarm
        self.evl.alarm(10, lambda: called.append("alarm"))
        with mock.patch("time.time", return_value=time.time() + 3600):
            self._poll_once()

        self.assertEqual([], called)

    def test_expired_alarm_runs_while_a_descriptor_stays_readable(self):
        """A due alarm runs in the first poll even if input remains readable."""
        called = []
        with ClosingSocketPair() as (rd, wr):
            self.evl.watch_file(rd, lambda: called.append("ready"))
            wr.send(b"x")
            self.evl.alarm(0, lambda: called.append("alarm"))

            self._poll_once()

        self.assertEqual(["ready", "alarm"], called)

    def test_future_alarm_waits_while_a_descriptor_is_readable(self):
        """Readable input does not fire an alarm before its deadline."""
        called = []
        with ClosingSocketPair() as (rd, wr):
            self.evl.watch_file(rd, lambda: called.append("ready"))
            wr.send(b"x")
            self.evl.alarm(60, lambda: called.append("alarm"))

            self._poll_once()

        self.assertEqual(["ready"], called)

    def test_ready_callback_can_cancel_an_expired_alarm(self):
        """Use the current alarm heap after an input callback cancels an alarm."""
        called = []
        handle = self.evl.alarm(0, lambda: called.append("cancelled"))
        with ClosingSocketPair() as (rd, wr):
            self.evl.watch_file(rd, lambda: self.evl.remove_alarm(handle))
            wr.send(b"x")

            self._poll_once()

        self.assertEqual([], called)
        self.assertFalse(self.evl.remove_alarm(handle))

    def test_only_one_expired_alarm_runs_per_poll_with_readable_input(self):
        """Keep input processing between callbacks when several alarms are due."""
        called = []
        with ClosingSocketPair() as (rd, wr):
            self.evl.watch_file(rd, lambda: called.append("ready"))
            wr.send(b"x")
            self.evl.alarm(0, lambda: called.append("first"))
            self.evl.alarm(0, lambda: called.append("second"))

            self._poll_once()
            self.assertEqual(["ready", "first"], called)
            self._poll_once()

        self.assertEqual(["ready", "first", "ready", "second"], called)


class MainLoopTestMixin:
    """MainLoop run on the event loop of the test case."""

    evl: urwid.EventLoop
    # Whether the event loop refuses run() while it is running. The select loop runs inside its own run.
    nested_run_refused: typing.ClassVar[bool] = True
    # Whether the event loop refuses run() while an asyncio loop it does not run on is running in the thread.
    run_inside_other_asyncio_loop_refused: typing.ClassVar[bool] = False

    def _main_loop_event_loop(self) -> urwid.EventLoop:
        """Return the event loop to run a :class:`urwid.MainLoop` on."""
        return self.evl

    def test_main_loop_run_inside_another_asyncio_loop_starts_nothing(self) -> None:
        """A run() the event loop refuses inside another running asyncio loop is refused before the screen starts."""
        if not self.run_inside_other_asyncio_loop_refused:
            self.skipTest("the event loop runs inside another asyncio loop")
        loop = external_loop(event_loop=self._main_loop_event_loop())
        other = asyncio.new_event_loop()
        self.addCleanup(other.close)

        async def scenario() -> urwid.MainLoop | None:
            # The task runs in its own copy of the context, so the running loop is read inside it.
            with self.assertRaises(RuntimeError):
                loop.run()
            return urwid.get_running_loop_or_none()

        self.assertIsNone(other.run_until_complete(scenario()))
        typing.cast("mock.Mock", loop.screen).start.assert_not_called()

    def _asyncio_loop(self) -> asyncio.AbstractEventLoop | None:
        """Return the asyncio loop the event loop's run() runs, or None when it has none of its own."""
        return None

    def test_check_run_uses_the_asyncio_loop_check(self) -> None:
        """The asyncio loop's own check decides, so a check replaced to allow a nested run lets the run through."""
        if (asyncio_loop := self._asyncio_loop()) is None:
            self.skipTest("the event loop runs no asyncio loop of its own")
        other = asyncio.new_event_loop()
        self.addCleanup(other.close)

        async def scenario() -> mock.Mock:
            # Replaced with a no-op, as nest_asyncio does; the original refuses inside a running loop.
            with mock.patch.object(asyncio_loop, "_check_running") as check:
                self.evl._check_run()
            return check

        other.run_until_complete(scenario()).assert_called_once_with()

    def test_main_loop_refused_nested_run_keeps_the_outer_run(self) -> None:
        """A run() from a callback that the event loop refuses leaves the outer run reading its started screen."""
        if not self.nested_run_refused:
            self.skipTest("the event loop runs inside its own run")
        out: list[object] = []
        rd: socket.socket
        wr: socket.socket

        def nested() -> None:
            try:
                loop.run()
            except RuntimeError:
                out.append("refused")
            out.append(("started", loop.screen.started))
            wr.send(b"x")

        def give_up() -> typing.NoReturn:
            out.append("timeout")
            raise urwid.ExitMainLoop

        def unhandled(key: str | tuple[str, int, int, int]) -> typing.NoReturn:
            out.append(key)
            raise urwid.ExitMainLoop

        with (
            ClosingSocketPair() as (rd, wr),
            ClosingSocketPair() as (_output_rd, output_wr),
            output_wr.makefile("w", encoding="utf-8") as output,
        ):
            loop = urwid.MainLoop(
                urwid.SolidFill(),
                screen=urwid.display.raw.Screen(input=rd, output=output),
                event_loop=self._main_loop_event_loop(),
                handle_mouse=False,
                unhandled_input=unhandled,
            )
            loop.set_alarm_in(0, lambda *_args: nested())
            loop.set_alarm_in(10, lambda *_args: give_up())
            loop.run()

        self.assertEqual(["refused", ("started", True), "x"], out)
        self.assertIsNone(urwid.get_running_loop_or_none())

    def test_main_loop_paused_watches_the_input_again(self) -> None:
        """Input written while MainLoop.paused() runs is read from the restarted screen once the block ends."""
        out: list[tuple[str, bool]] = []
        rd: socket.socket
        wr: socket.socket

        def pause() -> None:
            with loop.paused():
                out.append(("paused", loop.screen.started))
                wr.send(b"x")

        def give_up() -> typing.NoReturn:
            out.append(("timeout", loop.screen.started))
            raise urwid.ExitMainLoop

        def unhandled(key: str | tuple[str, int, int, int]) -> typing.NoReturn:
            out.append((str(key), loop.screen.started))
            raise urwid.ExitMainLoop

        with (
            ClosingSocketPair() as (rd, wr),
            ClosingSocketPair() as (_output_rd, output_wr),
            output_wr.makefile("w", encoding="utf-8") as output,
        ):
            screen = urwid.display.raw.Screen(input=rd, output=output)
            loop = urwid.MainLoop(
                urwid.SolidFill(),
                screen=screen,
                event_loop=self._main_loop_event_loop(),
                handle_mouse=False,
                unhandled_input=unhandled,
            )
            loop.set_alarm_in(0, lambda *_args: pause())
            loop.set_alarm_in(10, lambda *_args: give_up())
            loop.run()

        self.assertEqual([("paused", False), ("x", True)], out)

    def test_main_loop_callbacks_see_the_running_loop(self) -> None:
        """An alarm set before run(), a watched file and a key from the screen all run with the loop current."""
        seen: dict[str, bool] = {}
        rd: socket.socket
        wr: socket.socket
        watched: socket.socket
        writer: socket.socket

        def alarm() -> None:
            seen["alarm"] = urwid.get_running_loop_or_none() is loop
            handles.append(loop.watch_file(watched.fileno(), on_watch))
            writer.send(b"w")

        def on_watch() -> None:
            seen["watch"] = urwid.get_running_loop_or_none() is loop
            loop.remove_watch_file(handles[0])
            wr.send(b"x")

        def unhandled(_key: str | tuple[str, int, int, int]) -> typing.NoReturn:
            seen["input"] = urwid.get_running_loop_or_none() is loop
            raise urwid.ExitMainLoop

        def give_up() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        handles: list[typing.Any] = []
        with (
            ClosingSocketPair() as (rd, wr),
            ClosingSocketPair() as (watched, writer),
            ClosingSocketPair() as (_output_rd, output_wr),
            output_wr.makefile("w", encoding="utf-8") as output,
        ):
            loop = urwid.MainLoop(
                urwid.SolidFill(),
                screen=urwid.display.raw.Screen(input=rd, output=output),
                event_loop=self._main_loop_event_loop(),
                handle_mouse=False,
                unhandled_input=unhandled,
            )
            loop.set_alarm_in(0, lambda *_args: alarm())
            loop.set_alarm_in(10, lambda *_args: give_up())
            loop.run()

        self.assertEqual({"alarm": True, "watch": True, "input": True}, seen)
        self.assertIsNone(urwid.get_running_loop_or_none())

    def test_main_loop_call_from_thread(self) -> None:
        """A call from another thread runs on the loop thread with the loop current, and can stop the loop.

        A submitted call hands its result back to the thread.
        """
        seen: list[tuple[str, int, bool]] = []
        submitted: list[int] = []

        def record(name: str) -> None:
            seen.append((name, threading.get_ident(), urwid.get_running_loop_or_none() is loop))

        def finish() -> typing.NoReturn:
            record("finish")
            raise urwid.ExitMainLoop

        def work() -> None:
            loop.call_from_thread(record, "first")
            submitted.append(loop.submit_from_thread(threading.get_ident).result(5))
            loop.call_from_thread(finish)

        def give_up() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        worker = threading.Thread(target=work)
        with (
            ClosingSocketPair() as (rd, _wr),
            ClosingSocketPair() as (_output_rd, output_wr),
            output_wr.makefile("w", encoding="utf-8") as output,
        ):
            loop = urwid.MainLoop(
                urwid.SolidFill(),
                screen=urwid.display.raw.Screen(input=rd, output=output),
                event_loop=self._main_loop_event_loop(),
                handle_mouse=False,
            )
            loop.set_alarm_in(0, lambda *_args: worker.start())
            loop.set_alarm_in(10, lambda *_args: give_up())
            loop.run()
        worker.join(10)

        loop_thread = threading.get_ident()
        self.assertEqual([("first", loop_thread, True), ("finish", loop_thread, True)], seen)
        self.assertEqual([loop_thread], submitted)

    def test_main_loop_request_redraw_from_thread(self) -> None:
        """A redraw requested from another thread is drawn while nothing else wakes the loop."""
        drawn = threading.Condition()
        outcome: list[bool] = []

        def count_draw(*_args: object) -> None:
            with drawn:
                drawn.notify_all()

        def draws() -> int:
            return typing.cast("mock.Mock", loop.screen).draw_screen.call_count

        def finish() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        def work(started_at: int) -> None:
            with drawn:
                # the draw on the way back to idle from the alarm that started this thread
                drawn.wait_for(lambda: draws() > started_at, 5)
                before = draws()
            loop.request_redraw()
            with drawn:
                outcome.append(drawn.wait_for(lambda: draws() > before, 5))
            loop.call_from_thread(finish)

        def start_worker() -> None:
            worker = threading.Thread(target=work, args=(draws(),))
            workers.append(worker)
            worker.start()

        workers: list[threading.Thread] = []
        loop = external_loop(event_loop=self._main_loop_event_loop())
        typing.cast("mock.Mock", loop.screen).draw_screen.side_effect = count_draw
        loop.set_alarm_in(0, lambda *_args: start_worker())
        loop.set_alarm_in(10, lambda *_args: finish())  # guard: the worker's last call never arrives
        loop.run()
        for worker in workers:
            worker.join(10)

        self.assertEqual([True], outcome)


class OwnedAsyncioLoopTestMixin:
    """Tests of an event loop that wraps an asyncio loop, and creates one when it is given none."""

    def _owned_event_loop(self) -> tuple[urwid.EventLoop, asyncio.AbstractEventLoop]:
        """Return an event loop that created its asyncio loop, and that loop, closed at the end of the test."""
        raise NotImplementedError

    def test_run_cancels_the_tasks_left_on_the_loop_it_created(self) -> None:
        """When run() returns, the tasks left on a loop the event loop created are cancelled, and it can run again.

        A failure in a cancelled task goes to the loop's exception handler, as in :func:`asyncio.run`,
        also for a task an ``async def`` callback started.
        run() raises the failure that stopped the loop, and nothing from the cleanup reaches the next run.
        A loop the event loop was given keeps its tasks.
        """

        async def forever() -> None:
            await asyncio.sleep(3600)

        async def fail_when_cancelled() -> None:
            try:
                await asyncio.sleep(3600)
            except asyncio.CancelledError:
                raise ValueError("cleanup") from None

        def stop() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        def interrupt() -> typing.NoReturn:
            raise KeyboardInterrupt

        with self.subTest("cancelled, and run again"):
            evl, loop = self._owned_event_loop()
            task = loop.create_task(forever())
            evl.alarm(0, forever)
            evl.alarm(0, stop)
            evl.run()
            self.assertTrue(task.cancelled())
            self.assertEqual(set(), asyncio.all_tasks(loop))
            evl.alarm(0, stop)
            evl.run()

        with self.subTest("a task's failure goes to the exception handler"):
            evl, loop = self._owned_event_loop()
            handler = mock.Mock()
            loop.set_exception_handler(handler)
            task = loop.create_task(fail_when_cancelled())
            evl.alarm(0, stop)
            evl.run()
            handler.assert_called_once()
            self.assertIs(task, handler.call_args.args[1]["task"])
            self.assertIsInstance(handler.call_args.args[1]["exception"], ValueError)

        with self.subTest("callback tasks' failures go to the exception handler"):
            evl, loop = self._owned_event_loop()
            handler = mock.Mock()
            loop.set_exception_handler(handler)
            evl.alarm(0, fail_when_cancelled)
            evl.alarm(0, fail_when_cancelled)
            evl.alarm(0.01, stop)
            evl.run()
            self.assertEqual(2, handler.call_count)
            for call in handler.call_args_list:
                self.assertIsInstance(call.args[1]["exception"], ValueError)
            self.assertEqual(set(), asyncio.all_tasks(loop))
            evl.alarm(0, stop)
            evl.run()

        with self.subTest("an interrupt leaves nothing for the next run"):
            evl, loop = self._owned_event_loop()
            loop.set_exception_handler(mock.Mock())

            evl.alarm(0, fail_when_cancelled)
            evl.alarm(0.01, lambda: 1 / 0)
            evl.alarm(0.01, interrupt)
            with self.assertRaises(KeyboardInterrupt) as raised:
                evl.run()
            self.assertIsInstance(raised.exception.__context__, ZeroDivisionError)
            evl.alarm(0, stop)
            evl.run()

        with self.subTest("an interrupted cleanup reports the failure once the task finishes"):
            evl, loop = self._owned_event_loop()
            handler = mock.Mock()
            loop.set_exception_handler(handler)

            async def fail_slowly_when_cancelled() -> None:
                try:
                    await asyncio.sleep(3600)
                except asyncio.CancelledError:
                    await asyncio.sleep(0.1)
                    raise ValueError("cleanup") from None

            evl.alarm(0, fail_slowly_when_cancelled)
            evl.alarm(0.01, stop)
            # A plain asyncio callback, so that it comes due during the cleanup the stop starts.
            loop.call_later(0.05, interrupt)
            with self.assertRaises(KeyboardInterrupt):
                evl.run()
            handler.assert_not_called()
            # Reported once: through the loop's handler, or raised by the run, whose handler urwid's is.
            seen: list[BaseException] = []
            handler.side_effect = lambda _loop, context: seen.append(context["exception"])
            evl.alarm(0.3, stop)
            try:
                evl.run()
            except ValueError as raised_later:
                seen.append(raised_later)
            self.assertEqual(1, len(seen))
            self.assertIsInstance(seen[0], ValueError)

        with self.subTest("the failure that stopped the loop is raised"):
            evl, loop = self._owned_event_loop()
            handler = mock.Mock()
            loop.set_exception_handler(handler)
            evl.alarm(0, fail_when_cancelled)
            evl.alarm(0.01, lambda: 1 / 0)
            with self.assertRaises(ZeroDivisionError):
                evl.run()
            handler.assert_called_once()
            self.assertIsInstance(handler.call_args.args[1]["exception"], ValueError)

        with self.subTest("the next run is not stopped"):
            evl, loop = self._owned_event_loop()

            async def exit_when_cancelled() -> None:
                try:
                    await asyncio.sleep(3600)
                except asyncio.CancelledError:
                    raise urwid.ExitMainLoop from None

            evl.alarm(0, exit_when_cancelled)
            evl.alarm(0.01, stop)
            evl.run()
            seen: list[str] = []
            evl.alarm(0.01, lambda: seen.append("alarm"))
            evl.alarm(0.02, stop)
            evl.run()
            self.assertEqual(["alarm"], seen)

        with self.subTest("a failure recorded in an interrupted cleanup is reported, not kept"):
            evl, loop = self._owned_event_loop()
            handler = mock.Mock()
            loop.set_exception_handler(handler)

            async def finish_slowly_when_cancelled() -> None:
                try:
                    await asyncio.sleep(3600)
                except asyncio.CancelledError:
                    await asyncio.sleep(0.2)

            async def fail() -> None:
                raise ValueError("late")

            evl.alarm(0, finish_slowly_when_cancelled)
            evl.alarm(0.01, stop)
            # Due during the cleanup: the alarm's task fails there, then the interrupt ends the cleanup.
            evl.alarm(0.05, fail)
            loop.call_later(0.1, interrupt)
            with self.assertRaises(KeyboardInterrupt):
                evl.run()
            handler.assert_called_once()
            self.assertIsInstance(handler.call_args.args[1]["exception"], ValueError)
            evl.alarm(0.3, stop)
            evl.run()

        with self.subTest("a given loop keeps its tasks"):
            loop = self._asyncio_loop()
            task = loop.create_task(forever())
            self.evl.alarm(0, stop)
            self.evl.run()
            self.assertFalse(task.done())
            task.cancel()
            loop.run_until_complete(asyncio.gather(task, return_exceptions=True))

    def test_a_callback_task_failing_as_the_run_stops_is_raised_by_that_run(self) -> None:
        """A callback task that fails in the iteration the run stops in is raised by that run, not by the next one.

        Its done callback is still queued when the loop stops.
        """

        async def stop_and_fail() -> None:
            asyncio.get_running_loop().stop()
            raise ValueError("failed as the run stopped")

        def stop() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        for name, (evl, _loop) in (
            ("a loop it created", self._owned_event_loop()),
            ("a given loop", (self.evl, self._asyncio_loop())),
        ):
            with self.subTest(name):
                evl.alarm(0, stop_and_fail)
                with self.assertRaisesRegex(ValueError, "failed as the run stopped"):
                    evl.run()
                ran: list[str] = []
                evl.alarm(0.01, lambda: ran.append("alarm"))
                evl.alarm(0.02, stop)
                evl.run()
                self.assertEqual(["alarm"], ran)
