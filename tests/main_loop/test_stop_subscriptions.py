"""MainLoop.subscribe_stop() and MainLoop.unsubscribe_stop()."""

from __future__ import annotations

import gc
import sys
import typing
import unittest
import weakref

import urwid
from tests.main_loop.util import ScriptedInputScreen, stop_screen_cb
from tests.util import external_loop


class _Recorder:
    """An object whose bound method subscribes, recording each call."""

    def __init__(self, calls: list[tuple[str, ...]]) -> None:
        self.calls = calls

    def stopped(self, *args: str) -> None:
        self.calls.append(args)


class MainLoopStopSubscriptionTest(unittest.TestCase):
    """MainLoop.subscribe_stop() calls each callback once, at the next stop of the loop."""

    def test_stop_calls_each_callback_once_in_order(self) -> None:
        """The callbacks run after the loop stopped being the running loop, and a second stop calls none."""
        loop = external_loop()
        calls: list[tuple[object, ...]] = []
        with loop.start():
            loop.subscribe_stop(lambda *args: calls.append((*args, urwid.get_running_loop_or_none())), "first")
            loop.subscribe_stop(calls.append, ("second",))

        self.assertEqual([("first", None), ("second",)], calls)
        loop.start()
        loop.stop()
        self.assertEqual(2, len(calls))

    def test_end_of_run_calls_the_callbacks(self) -> None:
        """run() stops the loop on an external event loop and on a screen without event loop support."""
        for name, loop in (
            ("external event loop", external_loop()),
            ("screen event loop", urwid.MainLoop(urwid.SolidFill(), screen=ScriptedInputScreen([]))),
        ):
            with self.subTest(name):
                calls: list[str] = []
                loop.subscribe_stop(calls.append, "stopped")
                loop.set_alarm_in(0, stop_screen_cb)

                loop.run()

                self.assertEqual(["stopped"], calls)

    def test_paused_does_not_stop_the_loop(self) -> None:
        """A callback stays subscribed while the terminal is handed over."""
        loop = external_loop()
        calls: list[str] = []
        with loop.start():
            loop.subscribe_stop(calls.append, "stopped")
            with loop.paused():
                pass
            self.assertEqual([], calls)

        self.assertEqual(["stopped"], calls)

    def test_unsubscribe_reports_whether_the_callback_was_still_subscribed(self) -> None:
        """A removed callback is not called, and a second removal or one after the stop returns False."""
        loop = external_loop()
        calls: list[str] = []
        with loop.start():
            removed = loop.subscribe_stop(calls.append, "removed")
            stopped = loop.subscribe_stop(calls.append, "stopped")
            self.assertTrue(loop.unsubscribe_stop(removed))
            self.assertFalse(loop.unsubscribe_stop(removed))

        self.assertEqual(["stopped"], calls)
        self.assertFalse(loop.unsubscribe_stop(stopped))

    def test_every_callback_runs_when_one_raises(self) -> None:
        """The first error is raised once all callbacks ran, and a later one is logged."""
        loop = external_loop()
        calls: list[str] = []

        def fail(message: str) -> typing.NoReturn:
            raise RuntimeError(message)

        loop.start()
        loop.subscribe_stop(fail, "first")
        loop.subscribe_stop(fail, "second")
        loop.subscribe_stop(calls.append, "third")

        with self.assertLogs(loop.logger, "ERROR") as logs, self.assertRaisesRegex(RuntimeError, "first"):
            loop.stop()

        self.assertEqual(["third"], calls)
        self.assertEqual(1, len(logs.records))
        self.assertIsNone(urwid.get_running_loop_or_none())

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting to free the object")
    def test_bound_method_does_not_keep_its_object_alive(self) -> None:
        """A subscriber dropped before the stop is freed, and its callback is not called."""
        loop = external_loop()
        calls: list[tuple[str, ...]] = []
        with loop.start():
            recorder = _Recorder(calls)
            loop.subscribe_stop(recorder.stopped, "dropped")
            recorder_ref = weakref.ref(recorder)
            del recorder
            gc.collect()
            self.assertIsNone(recorder_ref())

        self.assertEqual([], calls)
