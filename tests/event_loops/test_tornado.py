from __future__ import annotations

import asyncio
import gc
import sys
import threading
import typing
import unittest
import warnings
import weakref
from unittest import mock

import urwid
from tests.event_loops.util import (
    IS_WINDOWS,
    ClosingSocketPair,
    EventLoopTestMixin,
    MainLoopTestMixin,
    CallbackTaskTestMixin,
)

try:
    import tornado
except ImportError:
    TORNADO_AVAILABLE = False
else:
    TORNADO_AVAILABLE = True


@unittest.skipUnless(TORNADO_AVAILABLE, "Tornado not available")
@unittest.skipIf(
    IS_WINDOWS,
    "Windows is temporary not supported by TornadoEventLoop due to race conditions.",
)
class TornadoEventLoopTest(unittest.TestCase, EventLoopTestMixin, MainLoopTestMixin, CallbackTaskTestMixin):
    run_inside_other_asyncio_loop_refused = True

    def setUp(self):
        from tornado.ioloop import IOLoop

        # Not made current: that calls asyncio.get_event_loop(), which before Python 3.14 creates a default loop when
        # none is set, and the IOLoop keeps that loop to restore it on close, where nothing ever closes it.
        native = IOLoop(make_current=False)
        self.addCleanup(native.close)
        self.evl = urwid.TornadoEventLoop(native)

    def _asyncio_loop(self, evl: urwid.TornadoEventLoop | None = None) -> asyncio.AbstractEventLoop:
        """Return the asyncio loop under the IOLoop of `evl`, or of the test's event loop."""
        return (evl or self.evl)._loop.asyncio_loop  # pylint: disable=protected-access

    def _owned_event_loop(self) -> tuple[urwid.TornadoEventLoop, asyncio.AbstractEventLoop]:
        """Return an event loop that created its asyncio loop, and that loop, closed at the end of the test."""
        self.addCleanup(asyncio.set_event_loop, None)
        evl = urwid.TornadoEventLoop()
        created = self._asyncio_loop(evl)
        self.addCleanup(created.close)
        # Closes the IOLoop too, which drops Tornado's record of the asyncio loop.
        self.addCleanup(evl.__del__)  # pylint: disable=unnecessary-dunder-call
        return evl, created

    _expected_idle_handle = None

    def test_error(self):
        evl = self.evl
        evl.alarm(0, lambda: 1 / 0)  # Simulate error in event loop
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

    def test_async_alarm_callback_error(self):
        evl = self.evl

        async def error_coro() -> typing.NoReturn:
            1 / 0  # Simulate error in coroutine

        evl.alarm(0, error_coro)
        self.assertRaises(ZeroDivisionError, evl.run)

    def test_finalizer_closes_the_created_asyncio_loop(self) -> None:
        """Close the asyncio loop an instance made without a loop created, and leave the thread without a loop."""
        from tornado.ioloop import IOLoop

        # The tests leave no current loop rather than the one before: reading that one can create a loop before 3.14.
        self.addCleanup(asyncio.set_event_loop, None)
        evl = urwid.TornadoEventLoop()
        created = self._asyncio_loop(evl)
        self.assertFalse(created.is_closed())

        del evl
        gc.collect()

        self.assertTrue(created.is_closed())
        with self.assertRaises(RuntimeError):
            asyncio.get_event_loop()
        # Tornado keeps a record per asyncio loop until the IOLoop is closed.
        self.assertNotIn(created, IOLoop._ioloop_for_asyncio)  # pylint: disable=protected-access

    def test_finalizer_cancels_the_tasks_of_the_created_loop(self) -> None:
        """run() leaves the tasks of the created loop pending; the finalizer cancels them before it closes the loop.

        A failure in a cancelled task, one an ``async def`` callback started included, goes to the exception handler.
        """
        self.addCleanup(asyncio.set_event_loop, None)
        evl = urwid.TornadoEventLoop()
        created = self._asyncio_loop(evl)
        self.addCleanup(created.close)
        handler = mock.Mock()
        created.set_exception_handler(handler)

        async def forever() -> None:
            await asyncio.sleep(3600)

        async def fail_when_cancelled() -> None:
            try:
                await asyncio.sleep(3600)
            except asyncio.CancelledError:
                raise ValueError("cleanup") from None

        def stop() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        task = created.create_task(forever())
        evl.alarm(0, fail_when_cancelled)
        evl.alarm(0.01, stop)
        evl.run()
        self.assertEqual(2, len(asyncio.all_tasks(created)))

        evl.__del__()  # pylint: disable=unnecessary-dunder-call

        self.assertTrue(task.cancelled())
        self.assertTrue(created.is_closed())
        handler.assert_called_once()
        self.assertIsInstance(handler.call_args.args[1]["exception"], ValueError)

    def test_close_refuses_another_thread(self) -> None:
        """close() on a thread other than the one the created loop was made current on refuses and leaves it open."""
        evl, created = self._owned_event_loop()
        refused: list[RuntimeError] = []

        def close() -> None:
            try:
                evl.close()
            except RuntimeError as exc:
                refused.append(exc)

        thread = threading.Thread(target=close)
        thread.start()
        thread.join(timeout=5)

        self.assertFalse(thread.is_alive())
        self.assertEqual(1, len(refused))
        self.assertFalse(created.is_closed())

    def test_finalizer_closes_a_created_loop_that_is_no_longer_current(self) -> None:
        """Close the created loop and keep the thread's current loop once another loop is current."""
        self.addCleanup(asyncio.set_event_loop, None)
        evl = urwid.TornadoEventLoop()
        created = self._asyncio_loop(evl)
        other = asyncio.new_event_loop()
        self.addCleanup(other.close)
        asyncio.set_event_loop(other)

        evl.__del__()  # pylint: disable=unnecessary-dunder-call

        self.assertTrue(created.is_closed())
        self.assertIs(other, asyncio.get_event_loop())

    @unittest.skipIf(sys.version_info >= (3, 14), "asyncio.get_event_loop() creates no loop from Python 3.14 on")
    def test_finalizer_leaves_a_created_loop_open_under_another_policy(self) -> None:
        """Leave the created loop open once the asyncio policy was replaced, so that a lookup creates no loop."""
        self.addCleanup(asyncio.set_event_loop, None)
        self.addCleanup(asyncio.set_event_loop_policy, None)
        evl = urwid.TornadoEventLoop()
        created = self._asyncio_loop(evl)
        self.addCleanup(created.close)
        asyncio.set_event_loop_policy(asyncio.DefaultEventLoopPolicy())

        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            evl.__del__()  # pylint: disable=unnecessary-dunder-call

        self.assertFalse(created.is_closed())

    @unittest.skipIf(sys.version_info >= (3, 14), "asyncio.get_event_loop() creates no loop from Python 3.14 on")
    def test_close_under_another_policy_closes_the_loop_and_creates_none(self) -> None:
        """close() after the asyncio policy was replaced closes the created loop, and looks up no current loop."""
        self.addCleanup(asyncio.set_event_loop, None)
        self.addCleanup(asyncio.set_event_loop_policy, None)
        evl = urwid.TornadoEventLoop()
        created = self._asyncio_loop(evl)
        self.addCleanup(created.close)
        asyncio.set_event_loop_policy(asyncio.DefaultEventLoopPolicy())

        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            evl.close()

        self.assertTrue(created.is_closed())

    def test_finalizer_leaves_a_created_loop_open_where_closing_is_unsafe(self) -> None:
        """Leave the created loop open while a loop runs on the thread, and when finalized on another thread."""
        self.addCleanup(asyncio.set_event_loop, None)
        evl = urwid.TornadoEventLoop()
        created = self._asyncio_loop(evl)
        self.addCleanup(created.close)

        async def finalize() -> None:
            # A direct call stands in for a cycle collection while a second instance runs the same loop.
            evl.__del__()  # pylint: disable=unnecessary-dunder-call

        with self.subTest("running"):
            created.run_until_complete(finalize())
            self.assertFalse(created.is_closed())

        with self.subTest("another loop running"):
            other = asyncio.new_event_loop()
            self.addCleanup(other.close)
            other.run_until_complete(finalize())
            self.assertFalse(created.is_closed())
            self.assertIs(created, asyncio.get_event_loop())

        with self.subTest("another thread"):
            thread = threading.Thread(target=evl.__del__)
            thread.start()
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
            self.assertFalse(created.is_closed())
            self.assertIs(created, asyncio.get_event_loop())


@unittest.skipUnless(TORNADO_AVAILABLE, "Tornado is not available")
class TornadoNativeAlarmTest(unittest.TestCase):
    """The native IOLoop can cancel Urwid alarms without going through remove_alarm."""

    def setUp(self) -> None:
        from tornado.platform.asyncio import AsyncIOLoop

        self.loop = asyncio.new_event_loop()
        self.native = AsyncIOLoop(asyncio_loop=self.loop, make_current=False)  # as in TornadoEventLoopTest
        self.evl = urwid.TornadoEventLoop(self.native)
        self.addCleanup(self.native.close)

    def test_remove_natively_cancelled_alarm(self) -> None:
        """A native removal leaves no pending alarm for Urwid to remove."""
        handle = self.evl.alarm(3600, lambda: None)
        self.native.remove_timeout(handle)
        self.assertFalse(self.evl.remove_alarm(handle))

    def test_remove_directly_cancelled_alarm(self) -> None:
        """A timer handle cancelled directly is no longer pending either."""
        handle = typing.cast("asyncio.TimerHandle", self.evl.alarm(3600, lambda: None))
        handle.cancel()
        self.assertFalse(self.evl.remove_alarm(handle))

    def test_native_cancel_does_not_retain_handles(self) -> None:
        """Cancelled native timers are collectible once the scheduler releases them."""
        references = []
        for _ in range(1000):
            handle = self.evl.alarm(3600, lambda: None)
            references.append(weakref.ref(handle))
            self.native.remove_timeout(handle)
        del handle
        self.loop.run_until_complete(asyncio.sleep(0))
        gc.collect()
        self.assertTrue(all(reference() is None for reference in references))

    def test_cancel_one_preserves_other_alarm(self) -> None:
        """Native cancellation must neither run its callback nor remove another timer."""
        called = []
        cancelled = self.evl.alarm(0, lambda: called.append("cancelled"))
        remaining = self.evl.alarm(0, lambda: called.append("remaining"))
        self.native.remove_timeout(cancelled)
        self.loop.run_until_complete(asyncio.sleep(0))
        self.assertEqual(["remaining"], called)
        self.assertFalse(self.evl.remove_alarm(remaining))
        self.assertFalse(self.evl.remove_alarm(cancelled))

    def test_pending_alarm_is_kept_by_the_native_loop(self) -> None:
        """Dropping the caller's handle must not drop a pending callback."""
        called = []
        self.evl.alarm(0, lambda: called.append("fired"))
        gc.collect()
        self.loop.run_until_complete(asyncio.sleep(0))
        self.assertEqual(["fired"], called)

    def test_removing_pending_alarm_reports_once(self) -> None:
        """The wrapper still reports successful removal of its own pending alarm."""
        called = []
        handle = self.evl.alarm(0, lambda: called.append("cancelled"))
        self.assertTrue(self.evl.remove_alarm(handle))
        self.assertFalse(self.evl.remove_alarm(handle))
        self.loop.run_until_complete(asyncio.sleep(0))
        self.assertEqual([], called)

    def test_fired_timer_has_no_callback_cycle(self) -> None:
        """A fired handle need not wait for cyclic garbage collection on CPython."""
        if sys.implementation.name != "cpython":
            self.skipTest("Requires reference counting")
        was_enabled = gc.isenabled()
        gc.disable()
        try:
            handle = self.evl.alarm(0, lambda: None)
            reference = weakref.ref(handle)
            del handle
            self.loop.run_until_complete(asyncio.sleep(0))
            self.assertIsNone(reference())
        finally:
            if was_enabled:
                gc.enable()


@unittest.skipUnless(TORNADO_AVAILABLE, "Tornado is not available")
class TornadoOpaqueAlarmTest(unittest.TestCase):
    """IOLoop subclasses may return handles without cancel() or weak-reference support."""

    def setUp(self) -> None:
        from tornado.platform.asyncio import AsyncIOLoop

        class OpaqueIOLoop(AsyncIOLoop):
            def initialize(self, **kwargs):
                super().initialize(**kwargs)
                self.timers = {}
                self.make_handle = object

            def call_at(self, when, callback, *args, **kwargs):
                handle = self.make_handle()

                def fire():
                    self.timers.pop(handle, None)
                    callback(*args, **kwargs)

                self.timers[handle] = super().call_at(when, fire)
                return handle

            def remove_timeout(self, handle):
                timer = self.timers.pop(handle, None)
                if timer is not None:
                    super().remove_timeout(timer)

        self.loop = asyncio.new_event_loop()
        self.native = OpaqueIOLoop(asyncio_loop=self.loop, make_current=False)  # as in TornadoEventLoopTest
        self.evl = urwid.TornadoEventLoop(self.native)
        self.addCleanup(self.native.close)

    def test_pending_opaque_alarm_fires(self) -> None:
        """An unreferenced opaque handle must keep its callback until firing."""
        called = []
        self.evl.alarm(0, lambda: called.append("fired"))
        self.loop.run_until_complete(asyncio.sleep(0))
        self.assertEqual(["fired"], called)

    def test_remove_opaque_alarm(self) -> None:
        """Removing an opaque pending alarm succeeds only once and prevents firing."""
        called = []
        handle = self.evl.alarm(0, lambda: called.append("cancelled"))
        self.assertTrue(self.evl.remove_alarm(handle))
        self.assertFalse(self.evl.remove_alarm(handle))
        self.loop.run_until_complete(asyncio.sleep(0))
        self.assertEqual([], called)

    def test_remove_fired_opaque_alarm(self) -> None:
        """An opaque alarm already dispatched is no longer pending."""
        handle = self.evl.alarm(0, lambda: None)
        self.loop.run_until_complete(asyncio.sleep(0))
        self.assertFalse(self.evl.remove_alarm(handle))

    def test_integer_alarm_handle(self) -> None:
        """An integer token remains a supported IOLoop alarm handle."""
        self.native.make_handle = lambda: 17
        handle = self.evl.alarm(3600, lambda: None)
        self.assertEqual(17, handle)
        self.assertTrue(self.evl.remove_alarm(handle))
        self.assertFalse(self.evl.remove_alarm(handle))

    def test_weakrefable_opaque_handle_without_cancelled(self) -> None:
        """Weak-reference support alone does not imply the asyncio timer API."""

        class Handle:
            pass

        self.native.make_handle = Handle
        called = []
        cancelled = self.evl.alarm(0, lambda: called.append("cancelled"))
        fired = self.evl.alarm(0, lambda: called.append("fired"))
        self.assertTrue(self.evl.remove_alarm(cancelled))
        self.loop.run_until_complete(asyncio.sleep(0))
        self.assertEqual(["fired"], called)
        self.assertFalse(self.evl.remove_alarm(fired))

    def test_unknown_opaque_alarm(self) -> None:
        """An unknown opaque handle remains a false removal, not a type error."""
        self.assertFalse(self.evl.remove_alarm(object()))
