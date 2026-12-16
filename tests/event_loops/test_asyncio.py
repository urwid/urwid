from __future__ import annotations

import asyncio
import contextlib
import errno
import gc
import sys
import threading
import typing
import unittest
import weakref
from unittest import mock

import urwid
from tests.event_loops.util import (
    IS_WINDOWS,
    ClosingSocketPair,
    EventLoopTestMixin,
    MainLoopTestMixin,
    OwnedAsyncioLoopTestMixin,
)
from tests.util import external_loop
from urwid.event_loop import main_loop as main_loop_module


@unittest.skipIf(IS_WINDOWS, "Windows is temporary not supported by AsyncioEventLoop.")
class AsyncioEventLoopTest(unittest.TestCase, EventLoopTestMixin, MainLoopTestMixin, OwnedAsyncioLoopTestMixin):
    run_inside_other_asyncio_loop_refused = True

    def setUp(self):
        self.evl_runner = asyncio.Runner(loop_factory=asyncio.SelectorEventLoop)
        self.loop = self.evl_runner.get_loop()
        self.evl = urwid.AsyncioEventLoop(loop=self.loop)

    def tearDown(self):
        self.evl_runner.close()

    def _asyncio_loop(self) -> asyncio.AbstractEventLoop:
        """Return the loop of the runner the event loop wraps."""
        return self.loop

    def _owned_event_loop(self) -> tuple[urwid.AsyncioEventLoop, asyncio.AbstractEventLoop]:
        """Return an event loop that created its asyncio loop, and that loop, closed at the end of the test."""
        evl = urwid.AsyncioEventLoop()
        # The finalizer closes the runner, and tolerates a loop the instance's own finalizer closed first.
        self.addCleanup(evl.__del__)  # pylint: disable=unnecessary-dunder-call
        return evl, evl._loop  # pylint: disable=protected-access

    def test_check_run_without_the_base_event_loop_check(self) -> None:
        """A loop that is not a BaseEventLoop, such as uvloop's, is refused in the two cases asyncio refuses."""
        other = asyncio.new_event_loop()
        self.addCleanup(other.close)
        idle = mock.Mock(spec=asyncio.AbstractEventLoop, **{"is_running.return_value": False})
        running = mock.Mock(spec=asyncio.AbstractEventLoop, **{"is_running.return_value": True})

        urwid.AsyncioEventLoop(loop=idle)._check_run()
        with self.assertRaisesRegex(RuntimeError, "This event loop is already running"):
            urwid.AsyncioEventLoop(loop=running)._check_run()

        async def scenario() -> None:
            urwid.AsyncioEventLoop(loop=idle)._check_run()

        with self.assertRaisesRegex(RuntimeError, "Cannot run the event loop while another loop is running"):
            other.run_until_complete(scenario())

    _expected_idle_handle = None

    def test_remove_alarm_from_its_callback(self):
        async def scenario():
            removed = self.loop.create_future()

            def callback():
                removed.set_result(self.evl.remove_alarm(handle))

            handle = self.evl.alarm(0, callback)

            self.assertFalse(await asyncio.wait_for(removed, 1))

        self.loop.run_until_complete(scenario())

    def test_remove_alarm_from_its_async_callback(self):
        async def scenario():
            removed = self.loop.create_future()

            async def callback():
                await asyncio.sleep(0)
                removed.set_result(self.evl.remove_alarm(handle))

            handle = self.evl.alarm(0, callback)

            self.assertFalse(await asyncio.wait_for(removed, 1))

        self.loop.run_until_complete(scenario())

    def test_directly_cancelled_alarm(self):
        async def scenario():
            handle = self.evl.alarm(60, lambda: None)
            handle.cancel()

            self.assertFalse(self.evl.remove_alarm(handle))

        self.loop.run_until_complete(scenario())

    def test_directly_cancelled_handle_is_not_retained(self):
        async def scenario():
            handle = self.evl.alarm(60, lambda: None)
            handle_ref = weakref.ref(handle)
            handle.cancel()
            del handle

            # This fresh loop has no earlier timer: the cancelled handle is at the
            # head of asyncio's scheduled heap and is dropped on the next iteration.
            await asyncio.sleep(0)
            gc.collect()

            self.assertIsNone(handle_ref())

        self.loop.run_until_complete(scenario())

    def test_removing_one_alarm_preserves_another(self):
        async def scenario():
            fired = self.loop.create_future()
            called = []
            cancelled = self.evl.alarm(0, lambda: called.append(True))
            remaining = self.evl.alarm(0, lambda: fired.set_result(None))

            self.assertTrue(self.evl.remove_alarm(cancelled))
            await asyncio.wait_for(fired, 1)

            self.assertFalse(self.evl.remove_alarm(remaining))
            self.assertEqual(called, [])

        self.loop.run_until_complete(scenario())

    def test_fired_handle_stays_uncancelled(self):
        async def scenario():
            fired = self.loop.create_future()
            handle = self.evl.alarm(0, lambda: fired.set_result(None))

            await asyncio.wait_for(fired, 1)

            self.assertFalse(handle.cancelled())

        self.loop.run_until_complete(scenario())

    @unittest.skipUnless(sys.implementation.name == "cpython", "Requires reference counting")
    def test_fired_handle_does_not_require_cyclic_gc(self):
        async def scenario():
            gc_was_enabled = gc.isenabled()
            gc.disable()
            try:
                fired = self.loop.create_future()
                handle = self.evl.alarm(0, lambda: fired.set_result(None))
                handle_ref = weakref.ref(handle)
                del handle

                await asyncio.wait_for(fired, 1)
                await asyncio.sleep(0)

                self.assertIsNone(handle_ref())
            finally:
                if gc_was_enabled:
                    gc.enable()

        self.loop.run_until_complete(scenario())

    def test_main_loops_in_separate_tasks_see_their_own(self) -> None:
        """Two loops started in two tasks of one asyncio loop each see their own; a third task sees none."""
        seen: dict[str, urwid.MainLoop | None] = {}
        loops = {"a": external_loop(event_loop=self.evl), "b": external_loop(event_loop=self.evl)}
        fired = {name: asyncio.Event() for name in loops}
        release = asyncio.Event()

        def record(name: str) -> None:
            seen[name] = urwid.get_running_loop_or_none()
            fired[name].set()

        async def run_one(name: str) -> None:
            with loops[name].start():
                loops[name].set_alarm_in(0, lambda *_args: record(name))
                await release.wait()

        async def outside() -> None:
            for event in fired.values():
                await event.wait()
            seen["outside"] = urwid.get_running_loop_or_none()
            release.set()

        async def main() -> None:
            await asyncio.gather(run_one("a"), run_one("b"), outside())

        self.loop.run_until_complete(main())
        self.assertEqual({"a": loops["a"], "b": loops["b"], "outside": None}, seen)

    def test_cancelled_async_alarm_ends_its_running_loop_entries(self) -> None:
        """An async alarm callback cancelled while it waits ends what it pushed, without logging an error."""
        entries: list[tuple[main_loop_module._Activation, ...]] = []
        tasks: list[asyncio.Task[typing.Any]] = []
        started = asyncio.Event()
        loop = external_loop(event_loop=self.evl)

        async def wait_long(_loop: urwid.MainLoop, _data: object) -> None:
            entries.append(main_loop_module._running.get())
            tasks.append(typing.cast("asyncio.Task[typing.Any]", asyncio.current_task()))
            started.set()
            await asyncio.sleep(3600)

        async def scenario() -> urwid.MainLoop | None:
            with loop.start():
                loop.set_alarm_in(0, wait_long)
                await started.wait()
                tasks[0].cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await tasks[0]
            return urwid.get_running_loop_or_none()

        with self.assertNoLogs(loop.logger, "ERROR"):
            self.assertIsNone(self.loop.run_until_complete(scenario()))
        self.assertTrue(tasks[0].cancelled())
        self.assertEqual([None], list({entry.loop for entry in entries[0]}))

    def test_task_created_by_an_async_alarm_sees_the_loop_until_it_stops(self) -> None:
        """A task an async alarm callback creates sees the loop while it runs and no loop once it stopped."""
        seen: list[urwid.MainLoop | None] = []
        children: list[asyncio.Task[None]] = []
        release = asyncio.Event()
        loop = external_loop(event_loop=self.evl)

        async def child() -> None:
            seen.append(urwid.get_running_loop_or_none())
            loop.set_alarm_in(0, lambda *_args: give_up())
            await release.wait()
            seen.append(urwid.get_running_loop_or_none())

        async def spawn(_loop: urwid.MainLoop, _data: object) -> None:
            children.append(asyncio.get_running_loop().create_task(child()))

        def give_up() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        loop.set_alarm_in(0, spawn)
        loop.run()
        release.set()
        self.loop.run_until_complete(children[0])

        self.assertEqual([loop, None], seen)

    def test_finalizer_tolerates_an_already_closed_owned_loop(self):
        """The finalizer does not fail when the owned loop was closed first, as a cycle collection can do."""
        evl = urwid.AsyncioEventLoop()
        # The loop's own finalizer closes it when it runs first; no public API exposes the owned loop.
        evl._loop.close()  # pylint: disable=protected-access
        # A direct call fixes the finalizer order a cycle collection is free to pick.
        evl.__del__()  # pylint: disable=unnecessary-dunder-call

    def test_finalizer_closes_the_owned_loop_while_another_loop_runs(self) -> None:
        """The finalizer closes the owned loop without running it when a cycle collection runs inside another loop."""
        evl = urwid.AsyncioEventLoop()

        async def finalize() -> None:
            # A direct call stands in for a cycle collection that runs while this loop is running.
            evl.__del__()  # pylint: disable=unnecessary-dunder-call

        with mock.patch.object(sys, "unraisablehook") as unraisablehook:
            self.loop.run_until_complete(finalize())
            gc.collect()

        self.assertTrue(evl._loop.is_closed())  # pylint: disable=protected-access
        unraisablehook.assert_not_called()

    def test_finalizer_on_another_thread_does_not_wait_for_the_executor(self) -> None:
        """The finalizer on another thread closes the owned loop without waiting for the jobs of its executor."""
        evl = urwid.AsyncioEventLoop()
        release = threading.Event()
        self.addCleanup(release.set)
        evl.run_in_executor(None, release.wait, 5)
        # A direct call fixes the finalizer order a cycle collection is free to pick.
        finalizer = threading.Thread(target=evl.__del__, daemon=True)

        finalizer.start()
        finalizer.join(1)

        self.assertFalse(finalizer.is_alive())
        self.assertTrue(evl._loop.is_closed())  # pylint: disable=protected-access

    def test_finalizer_on_the_thread_that_ran_the_loop_closes_the_runner(self) -> None:
        """The finalizer closes the runner on the thread that ran the loop, also when another thread built it."""
        evl = urwid.AsyncioEventLoop()
        runner = evl._runner  # pylint: disable=protected-access
        assert runner is not None

        def run_and_finalize() -> None:
            def stop() -> typing.NoReturn:
                raise urwid.ExitMainLoop

            evl.alarm(0, stop)
            evl.run()
            evl.__del__()  # pylint: disable=unnecessary-dunder-call

        thread = threading.Thread(target=run_and_finalize, daemon=True)
        thread.start()
        thread.join(5)

        self.assertFalse(thread.is_alive())
        with self.assertRaisesRegex(RuntimeError, "closed"):
            runner.get_loop()

    def test_finalizer_tolerates_a_failed_loop_creation(self):
        """The finalizer of an instance whose loop could not be created reports nothing."""
        with (
            mock.patch.object(asyncio, "SelectorEventLoop", side_effect=OSError(errno.EMFILE, "Too many open files")),
            mock.patch.object(sys, "unraisablehook") as unraisablehook,
        ):
            with self.assertRaises(OSError):
                urwid.AsyncioEventLoop()
            gc.collect()

        unraisablehook.assert_not_called()

    def test_error(self):
        evl = self.evl
        evl.alarm(0, lambda: 1 / 0)  # Simulate error in event loop
        self.assertRaises(ZeroDivisionError, evl.run)

    def test_run_restores_the_previous_exception_handler(self):
        """After run() returns or raises, the loop's own exception handler is back in place."""

        def previous_handler(_loop: asyncio.AbstractEventLoop, _context: dict[str, typing.Any]) -> None:
            """Stand in for an exception handler the application installed."""

        def stop() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        self.loop.set_exception_handler(previous_handler)
        self.addCleanup(self.loop.set_exception_handler, None)
        self.evl.alarm(0, stop)
        self.evl.run()
        self.assertIs(previous_handler, self.loop.get_exception_handler())

        self.evl.alarm(0, lambda: 1 / 0)
        with self.assertRaises(ZeroDivisionError):
            self.evl.run()
        self.assertIs(previous_handler, self.loop.get_exception_handler())

    @unittest.skipUnless(
        sys.implementation.name == "cpython",
        "Relies on CPython's refcounting GC to promptly finalize the task and trigger "
        "asyncio's 'Task exception was never retrieved' handler; PyPy uses a "
        "tracing GC, so that finalizer may never run before the process exits and evl.run() "
        "hangs forever.",
    )
    def test_coroutine_error(self):
        evl = self.evl

        async def error_coro():
            result = 1 / 0  # Simulate error in coroutine
            return result

        asyncio.ensure_future(error_coro(), loop=self.loop)
        self.assertRaises(ZeroDivisionError, evl.run)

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

            evl.watch_file(rd.fileno(), step2)
            wr.send(b"hi")
            evl.run()
            # De-register before the fd is closed and its number possibly reused by a later test.
            evl.remove_watch_file(rd.fileno())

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

    @unittest.skipIf(
        sys.implementation.name == "pypy",
        "Well known dead wait (lock?) on pypy.",
    )
    def test_async_alarm_callback_error(self):
        evl = self.evl

        async def error_coro() -> typing.NoReturn:
            1 / 0  # Simulate error in coroutine

        evl.alarm(0, error_coro)
        self.assertRaises(ZeroDivisionError, evl.run)
