from __future__ import annotations

import os
import typing
import unittest
from unittest import mock

import urwid
from tests.event_loops.util import (
    IS_WINDOWS,
    ClosingSocketPair,
    EventLoopTestMixin,
    MainLoopTestMixin,
)
from tests.util import external_loop, pipe_terminal

if typing.TYPE_CHECKING:
    from collections.abc import Callable

try:
    import trio
except ImportError:
    TRIO_AVAILABLE = False
else:
    TRIO_AVAILABLE = True


@unittest.skipUnless(TRIO_AVAILABLE, "Trio not available")
@unittest.skipIf(
    IS_WINDOWS,
    "Windows is temporary not supported by TrioEventLoop due to race conditions.",
)
class TrioEventLoopTest(unittest.TestCase, EventLoopTestMixin, MainLoopTestMixin):
    def setUp(self):
        self.evl = urwid.TrioEventLoop()

    @unittest.skipIf(IS_WINDOWS, "Terminal is not supported under windows")
    def test_terminal_watches_the_pty_again_on_a_second_run(self) -> None:
        """A terminal without ``main_loop=`` shows child output written during the second run of its loop.

        Trio ends the watch tasks of a run when it returns, so the watch of the first run is gone by then.
        """
        shown: list[bytes] = []
        with pipe_terminal() as (term, child_out):
            loop = external_loop(term, self.evl)
            typing.cast("mock.Mock", loop.screen).get_cols_rows.return_value = (20, 3)

            def check(main_loop: urwid.MainLoop, expected: bytes, attempt: int = 0) -> None:
                if (term.term is not None and expected in term.term.text[0]) or attempt > 100:
                    shown.append(term.term.text[0].rstrip() if term.term is not None else b"")
                    raise urwid.ExitMainLoop
                main_loop.draw_screen()
                main_loop.set_alarm_in(0.02, lambda *_args: check(main_loop, expected, attempt + 1))

            for chunk in (b"one", b"two"):
                loop.set_alarm_in(0, lambda *_args, chunk=chunk: os.write(child_out, chunk))
                loop.set_alarm_in(0, lambda main_loop, _data, chunk=chunk: check(main_loop, chunk))
                loop.run()

        self.assertEqual([b"one", b"onetwo"], shown)

    _expected_idle_handle = None

    def test_remove_alarm_before_run(self) -> None:
        """Alarms may be created before run(), and removed there too."""
        evl = typing.cast("urwid.TrioEventLoop", self.evl)
        handle = evl.alarm(50, lambda: None)
        self.assertTrue(evl.remove_alarm(handle))
        self.assertFalse(evl.remove_alarm(handle))

    def test_remove_watch_file_before_run(self) -> None:
        """A file watch may be removed before run()."""
        evl = typing.cast("urwid.TrioEventLoop", self.evl)
        with ClosingSocketPair() as (rd, _wr):
            handle = evl.watch_file(rd.fileno(), lambda: None)
            self.assertTrue(evl.remove_watch_file(handle))
            self.assertFalse(evl.remove_watch_file(handle))

    def test_remove_directly_cancelled_alarm_before_run(self) -> None:
        """A scope cancelled with handle.cancel() before run() reports as removed, not pending."""
        evl = typing.cast("urwid.TrioEventLoop", self.evl)
        handle = evl.alarm(50, lambda: None)
        handle.cancel()
        self.assertFalse(evl.remove_alarm(handle))

    def test_alarm_removed_before_run_never_fires(self) -> None:
        """An alarm removed before run() stays removed through the run."""
        evl = typing.cast("urwid.TrioEventLoop", self.evl)
        fired: list[str] = []
        handle = evl.alarm(0.01, lambda: fired.append("x"))
        self.assertTrue(evl.remove_alarm(handle))

        def exit_clean() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        evl.alarm(0.05, exit_clean)
        evl.run()
        self.assertEqual([], fired)

    def test_error(self):
        evl = self.evl
        evl.alarm(0, lambda: 1 / 0)  # Simulate error in event loop
        self.assertRaises(ZeroDivisionError, evl.run)

    @unittest.skip("not implemented for trio event loop")
    def test_run_in_executor(self):
        """Not implemented for trio event loop."""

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

    def test_idle_pass_follows_later_work_of_a_task_an_idle_callback_started(self) -> None:
        """A task started by an idle callback causes an idle pass once it does work after waiting."""
        evl = typing.cast("urwid.TrioEventLoop", self.evl)
        out: list[str] = []

        async def worker() -> None:
            await trio.sleep(0.05)
            out.append("updated")

        def idle() -> None:
            out.append("idle")
            if out == ["idle"]:
                evl._nursery.start_soon(worker)  # pylint: disable=protected-access  # as user code holding it

        def exit_clean() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        evl.enter_idle(idle)
        # The only other event: an idle pass after "updated" can only come from the worker's own step.
        evl.alarm(0.5, exit_clean)
        evl.run()
        self.assertEqual(["idle", "updated", "idle"], out)

    def _replace_watch_in_one_batch(self) -> list[str]:
        """Make two descriptors ready at once, and replace the second one's watch from the first one's callback.

        :returns: the events in order: "replaced", and "old" or "new" for each call of the second descriptor's watch.
        """
        evl = self.evl = urwid.TrioEventLoop()
        out: list[str] = []
        with ClosingSocketPair() as (rd1, wr1), ClosingSocketPair() as (rd2, wr2):

            def replace() -> None:
                rd1.recv(1)
                if "replaced" not in out:
                    out.append("replaced")
                    evl.watch_file(rd2.fileno(), new)

            def old() -> None:
                out.append("old")
                rd2.recv(1)

            def new() -> None:
                out.append("new")
                rd2.recv(1)

            def exit_clean() -> typing.NoReturn:
                raise urwid.ExitMainLoop

            evl.watch_file(rd1.fileno(), replace)
            evl.watch_file(rd2.fileno(), old)
            wr1.send(b"x")
            wr2.send(b"x")
            self._exit_once_seen(out, exit_clean, "replaced")
            evl.run()
        return out

    def test_replaced_watch_does_not_run_after_replacement(self) -> None:
        """A watch replaced by a callback woken in the same batch does not run its old callback afterwards."""
        # Trio runs the tasks of one batch in random order, so the race is repeated to meet both orders.
        for _ in range(20):
            out = self._replace_watch_in_one_batch()
            self.assertNotIn("old", out[out.index("replaced") :], out)

    def test_job_posted_during_an_idle_pass_causes_an_idle_pass(self) -> None:
        """A run_sync_soon job, as posted from another thread, is work even when the idle pass wakes the loop."""
        evl = typing.cast("urwid.TrioEventLoop", self.evl)
        out: list[str] = []

        async def started_by_idle() -> None:
            await trio.sleep(10)

        def idle() -> None:
            out.append("idle")
            if out == ["idle", "ready", "idle"]:
                trio.lowlevel.current_trio_token().run_sync_soon(out.append, "updated")
                evl._nursery.start_soon(started_by_idle)  # pylint: disable=protected-access  # as user code holding it

        def exit_clean() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        evl.enter_idle(idle)
        evl.alarm(0.05, lambda: out.append("ready"))
        # The only other event: an idle pass after "updated" can only come from the posted job.
        evl.alarm(0.5, exit_clean)
        evl.run()
        self.assertEqual(["idle", "ready", "idle", "updated", "idle"], out)

    def test_work_started_or_woken_by_idle_callbacks_does_not_repeat_idle(self) -> None:
        """Tasks that idle callbacks start or wake, directly or through other idle work, cause no idle pass."""
        cases: dict[str, Callable[[urwid.TrioEventLoop, list[None]], None]] = {
            "nursery in an async idle callback": self._idle_starts_a_nursery,
            "alarm from an async idle callback": self._idle_sets_an_alarm_from_a_task,
            "task woken by a sync idle callback": self._idle_wakes_a_task,
        }
        for name, set_up in cases.items():
            with self.subTest(name):
                evl = urwid.TrioEventLoop()
                idle_passes: list[None] = []
                set_up(evl, idle_passes)
                evl.alarm(0.2, self._exit_clean)
                evl.run()
                self.assertLess(len(idle_passes), 10)

    def test_embedded_loops_do_not_repeat_each_others_idle(self) -> None:
        """Two loops embedded in one Trio run do not count each other's idle work as work."""
        idle_passes: list[list[None]] = [[], []]
        loops = [urwid.TrioEventLoop(), urwid.TrioEventLoop()]
        for evl, passes in zip(loops, idle_passes, strict=True):
            self._idle_starts_a_nursery(evl, passes)
            evl.alarm(0.2, self._exit_clean)

        async def body() -> None:
            async with trio.open_nursery() as nursery:
                nursery.start_soon(loops[1].run_async)
                await loops[0].run_async()

        trio.run(body)
        self.assertLess(len(idle_passes[0]), 10)
        self.assertLess(len(idle_passes[1]), 10)

    @staticmethod
    def _exit_clean() -> typing.NoReturn:
        raise urwid.ExitMainLoop

    @staticmethod
    def _idle_starts_a_nursery(evl: urwid.TrioEventLoop, idle_passes: list[None]) -> None:
        async def idle() -> None:
            idle_passes.append(None)
            async with trio.open_nursery() as nursery:
                nursery.start_soon(trio.lowlevel.checkpoint)

        evl.enter_idle(idle)

    @staticmethod
    def _idle_sets_an_alarm_from_a_task(evl: urwid.TrioEventLoop, idle_passes: list[None]) -> None:
        async def idle() -> None:
            idle_passes.append(None)
            evl.alarm(10, lambda: None)

        evl.enter_idle(idle)

    @staticmethod
    def _idle_wakes_a_task(evl: urwid.TrioEventLoop, idle_passes: list[None]) -> None:
        events = [trio.Event()]

        async def worker() -> typing.NoReturn:
            while True:
                await events[0].wait()
                events[0] = trio.Event()

        def idle() -> None:
            idle_passes.append(None)
            events[0].set()

        evl.enter_idle(idle)
        evl.alarm(0, worker)

    def test_async_idle_callback_does_not_repeat_idle(self) -> None:
        """An async idle callback runs at once, and its task does not cause another idle pass by that alone."""
        evl = self.evl
        out: list[str] = []

        async def say_waiting() -> None:
            out.append("waiting")

        def exit_clean() -> typing.NoReturn:
            out.append("clean exit")
            raise urwid.ExitMainLoop

        evl.enter_idle(say_waiting)
        evl.alarm(0.2, exit_clean)
        evl.run()
        self.assertEqual("clean exit", out[-1])
        self.assertLess(out.count("waiting"), 10)

    def test_idle_callbacks_run_only_while_the_nursery_is_open(self) -> None:
        """Idle callbacks, which need the nursery when async, are not run while Trio polls after it closed."""
        evl = typing.cast("urwid.TrioEventLoop", self.evl)
        out: list[str] = []

        async def say_waiting() -> None:
            out.append("waiting")

        def exit_clean() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        evl.enter_idle(lambda: out.append("idle" if evl._nursery else "idle after exit"))
        evl.enter_idle(say_waiting)
        self._exit_once_seen(out, exit_clean, "waiting")
        evl.run()

        self.assertIn("waiting", out)
        self.assertNotIn("idle after exit", out)

    def test_async_alarm_callback_error(self):
        evl = self.evl

        async def error_coro() -> typing.NoReturn:
            1 / 0  # Simulate error in coroutine

        evl.alarm(0, error_coro)
        self.assertRaises(ZeroDivisionError, evl.run)

    def test_watch_file_callback_self_cancel_exits_cleanly(self):
        # A callback that cancels its own watch (rather than raising ExitMainLoop)
        # has to leave the watching task's loop, not have it call wait_readable
        # again on an fd it just gave up watching.
        evl = self.evl
        out: list[str] = []

        with ClosingSocketPair() as (rd, wr):

            def step() -> None:
                out.append(rd.recv(2).decode("ascii"))
                evl.remove_watch_file(handle)

            handle = evl.watch_file(rd.fileno(), step)
            wr.send(b"hi")

            def exit_clean() -> typing.NoReturn:
                raise urwid.ExitMainLoop

            self._exit_once_seen(out, exit_clean, "hi")
            evl.run()

        self.assertEqual(["hi"], out)

    def test_remove_directly_cancelled_alarm(self) -> None:
        """An alarm whose scope was cancelled directly is not pending, also before its task unwinds."""
        evl = self.evl
        out: list[bool] = []

        def step() -> typing.NoReturn:
            handle = evl.alarm(3600, lambda: None)
            handle.cancel()
            out.append(evl.remove_alarm(handle))
            raise urwid.ExitMainLoop

        evl.alarm(0, step)
        evl.run()
        self.assertEqual([False], out)

    def test_run_async_embeds_in_an_existing_trio_run(self):
        evl = self.evl
        out: list[str] = []

        async def body() -> None:
            async with trio.open_nursery() as nursery:

                def exit_clean() -> typing.NoReturn:
                    out.append("clean exit")
                    raise urwid.ExitMainLoop

                evl.alarm(0.01, exit_clean)
                await evl.run_async()
                nursery.cancel_scope.cancel()

        trio.run(body)
        self.assertEqual(["clean exit"], out)

    def test_run_async_reraises_a_callback_error(self):
        # No outer nursery here (unlike the embedding example above): wrapping the
        # await in one more nursery would let *its* __aexit__ re-wrap the already
        # unwrapped error in a fresh single-exception ExceptionGroup of its own.
        evl = self.evl
        evl.alarm(0, lambda: 1 / 0)

        async def body() -> None:
            await evl.run_async()

        self.assertRaises(ZeroDivisionError, trio.run, body)

    def test_multi_exception_group_is_not_unwrapped(self):
        # A single failing task's exception is unwrapped from its ExceptionGroup
        # (see test_error above), but a group of more than one exception has to
        # be raised as-is so neither exception is silently dropped. Triggering
        # two *simultaneous* task failures through evl.run() is inherently racy
        # (trio cancels not-yet-started sibling tasks before they can raise
        # their own exception), so the group is built directly instead.
        evl = self.evl
        group = BaseExceptionGroup("multiple failures", [ZeroDivisionError(), RuntimeError("boom")])

        with self.assertRaises(BaseExceptionGroup) as ctx:
            evl._handle_main_loop_exception(group)
        self.assertIs(group, ctx.exception)
