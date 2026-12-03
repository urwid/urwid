from __future__ import annotations

import asyncio
import contextvars
import gc
import inspect
import math
import socket
import sys
import threading
import typing
import unittest.mock
import weakref

import urwid
import urwid.testing
from tests.main_loop.util import (
    LimitedInputScreen,
    ScriptedInputScreen,
    dummy_raw_main_loop,
    stop_screen_cb,
)
from tests.util import NonExternalLoopScreen, external_loop
from urwid.event_loop import main_loop as main_loop_module

IS_CPYTHON = sys.implementation.name == "cpython"


class LoopRecordingWidget(urwid.Widget):
    """Box widget recording the running loop at each render and keypress, leaving the loop on ``q``."""

    _sizing = frozenset((urwid.BOX,))
    _selectable = True

    def __init__(self) -> None:
        """Start with nothing recorded."""
        super().__init__()
        self.seen: list[tuple[str, urwid.MainLoop | None]] = []

    def render(self, size: tuple[int, int], focus: bool = False) -> urwid.SolidCanvas:
        """Record the running loop and return a blank canvas."""
        self.seen.append(("render", urwid.get_running_loop_or_none()))
        return urwid.SolidCanvas(" ", *size)

    def keypress(self, size: tuple[int, int], key: str) -> None:
        """Record the running loop and handle *key*.

        :raises ExitMainLoop: *key* is ``q``.
        """
        self.seen.append((key, urwid.get_running_loop_or_none()))
        if key == "q":
            raise urwid.ExitMainLoop


def input_callback(loop: urwid.MainLoop) -> typing.Callable[[list[typing.Any], list[int]], None]:
    """Return the input callback a started *loop* hooked into its mock screen."""
    return typing.cast("unittest.mock.Mock", loop.screen).hook_event_loop.call_args.args[1]


class TestRunningLoop(unittest.TestCase):
    """get_running_loop() and get_running_loop_or_none()."""

    def run(self, result: unittest.TestResult | None = None) -> unittest.TestResult | None:
        """Run each test in an empty context, so a loop a failed test left running cannot reach the next one."""
        return contextvars.Context().run(super().run, result)

    def test_no_loop_outside_any_run(self) -> None:
        """Without a running loop, get_running_loop() raises and get_running_loop_or_none() returns None."""
        with self.assertRaises(RuntimeError):
            urwid.get_running_loop()
        self.assertIsNone(urwid.get_running_loop_or_none())

    def test_screen_event_loop_renders_and_dispatches_with_the_loop(self) -> None:
        """On the screen-driven loop, rendering and key handling see the loop, which is gone after run()."""
        widget = LoopRecordingWidget()
        loop = urwid.MainLoop(widget, screen=LimitedInputScreen([(["x"], []), (["q"], [])]), handle_mouse=False)
        loop.run()

        self.assertEqual({"render", "x", "q"}, {name for name, _ in widget.seen})
        self.assertEqual([loop], list({id(seen): seen for _, seen in widget.seen}.values()))
        with self.assertRaises(RuntimeError):
            urwid.get_running_loop()

    def test_alarm_set_before_start_sees_the_loop(self) -> None:
        """An alarm scheduled before run() runs with the loop current."""
        seen: list[urwid.MainLoop | None] = []

        def record(loop: urwid.MainLoop, _data: object) -> typing.NoReturn:
            seen.append(urwid.get_running_loop())
            raise urwid.ExitMainLoop

        with dummy_raw_main_loop() as evl:
            evl.set_alarm_in(0, record)
            evl.run()

        self.assertEqual([evl], seen)

    def test_nested_run_of_another_loop(self) -> None:
        """A loop run from a callback of another is current inside, and the outer loop is current again after."""
        seen: dict[str, urwid.MainLoop | None] = {}

        def inner_alarm(loop: urwid.MainLoop, _data: object) -> typing.NoReturn:
            seen["inner"] = urwid.get_running_loop_or_none()
            raise urwid.ExitMainLoop

        def outer_alarm(_loop: urwid.MainLoop, _data: object) -> typing.NoReturn:
            inner.set_alarm_in(0, inner_alarm)
            inner.run()
            seen["after"] = urwid.get_running_loop_or_none()
            raise urwid.ExitMainLoop

        inner = urwid.MainLoop(urwid.SolidFill(), screen=NonExternalLoopScreen(), handle_mouse=False)
        outer = urwid.MainLoop(urwid.SolidFill(), screen=NonExternalLoopScreen(), handle_mouse=False)
        outer.set_alarm_in(0, outer_alarm)
        outer.run()

        self.assertEqual({"inner": inner, "after": outer}, seen)
        self.assertIsNone(urwid.get_running_loop_or_none())

    def test_nested_run_of_the_same_loop(self) -> None:
        """A loop run again from its own callback keeps its outer run current once the inner run returns."""
        seen: list[object] = []

        def outer_alarm(loop: urwid.MainLoop, _data: object) -> typing.NoReturn:
            outer_activation = loop._activation
            loop.set_alarm_in(0, stop_screen_cb)
            loop.run()
            seen.extend((urwid.get_running_loop_or_none(), loop._activation is outer_activation))
            raise urwid.ExitMainLoop

        loop = urwid.MainLoop(urwid.SolidFill(), screen=NonExternalLoopScreen(), handle_mouse=False)
        loop.set_alarm_in(0, outer_alarm)
        loop.run()

        self.assertEqual([loop, True], seen)
        self.assertIsNone(loop._activation)

    def test_stop_from_another_context(self) -> None:
        """stop() ends the loop both where start() ran and in a context copied from it, whichever runs stop()."""
        loop = external_loop()
        loop.start()
        contextvars.copy_context().run(loop.stop)
        self.assertIsNone(urwid.get_running_loop_or_none())
        self.assertIsNone(contextvars.copy_context().run(urwid.get_running_loop_or_none))

        started_in = contextvars.copy_context()
        started_in.run(loop.start)
        self.assertIs(loop, started_in.run(urwid.get_running_loop_or_none))
        loop.stop()
        self.assertIsNone(started_in.run(urwid.get_running_loop_or_none))

    def test_stopped_entries_do_not_accumulate(self) -> None:
        """Entries ended from another context are dropped when the context holding them starts a loop again."""
        loop = external_loop()
        for _ in range(10):
            loop.start()
            contextvars.copy_context().run(loop.stop)
        self.assertLessEqual(len(main_loop_module._running.get()), 1)

    @unittest.skipUnless(IS_CPYTHON, "relies on reference counting to free the loop at once")
    def test_copied_context_does_not_keep_the_loop_alive(self) -> None:
        """A context copied during a run holds no reference to the loop once the run ended."""
        copied: list[contextvars.Context] = []

        def capture(_loop: urwid.MainLoop, _data: object) -> typing.NoReturn:
            copied.append(contextvars.copy_context())
            raise urwid.ExitMainLoop

        loop = urwid.MainLoop(urwid.SolidFill(), screen=NonExternalLoopScreen(), handle_mouse=False)
        loop.set_alarm_in(0, capture)
        loop.run()
        ref = weakref.ref(loop)
        del loop
        gc.collect()

        self.assertIsNone(ref())
        self.assertIsNone(copied[0].run(urwid.get_running_loop_or_none))

    def test_failed_start_leaves_no_loop(self) -> None:
        """A start() that fails after starting the screen leaves no loop current."""
        loop = external_loop()
        typing.cast("unittest.mock.Mock", loop.screen).hook_event_loop.side_effect = OSError
        with self.assertRaises(OSError):
            loop.run()
        self.assertIsNone(urwid.get_running_loop_or_none())

    def test_failed_nested_start_keeps_the_outer_run(self) -> None:
        """A run of the loop from its own callback that fails to start leaves the outer run current."""
        seen: list[urwid.MainLoop | None] = []
        loop = external_loop()
        typing.cast("unittest.mock.Mock", loop.screen).hook_event_loop.side_effect = [None, OSError]

        def nested(_loop: urwid.MainLoop, _data: object) -> None:
            with self.assertRaises(OSError):
                loop.run()

        def last(_loop: urwid.MainLoop, _data: object) -> typing.NoReturn:
            seen.append(urwid.get_running_loop_or_none())
            raise urwid.ExitMainLoop

        loop.set_alarm_in(0, nested)
        loop.set_alarm_in(0.01, last)
        loop.run()

        self.assertEqual([loop], seen)
        self.assertIsNone(urwid.get_running_loop_or_none())

    def test_failed_stop_leaves_no_loop(self) -> None:
        """A stop() whose screen fails to stop still ends the loop."""
        loop = external_loop()
        loop.start()
        typing.cast("unittest.mock.Mock", loop.screen).stop.side_effect = OSError
        with self.assertRaises(OSError):
            loop.stop()
        self.assertIsNone(urwid.get_running_loop_or_none())

    def test_callbacks_after_stop_see_no_loop(self) -> None:
        """Alarms, watches and input left behind by a stopped loop see no loop; hand-driven calls still do."""
        seen: list[tuple[str, urwid.MainLoop | None]] = []
        widget = LoopRecordingWidget()
        loop = external_loop(widget)
        event_loop = typing.cast("urwid.SelectEventLoop", loop.event_loop)
        rd, wr = socket.socketpair()
        self.addCleanup(rd.close)
        self.addCleanup(wr.close)

        loop.start()
        loop.set_alarm_in(0, lambda *_args: seen.append(("alarm", urwid.get_running_loop_or_none())))
        loop.watch_file(rd.fileno(), lambda: seen.append(("watch", urwid.get_running_loop_or_none())))
        update = input_callback(loop)
        loop.stop()
        wr.send(b"x")
        for _ in range(5):
            event_loop._loop()
        update(["k"], [])

        self.assertIn(("alarm", None), seen)
        self.assertIn(("watch", None), seen)
        self.assertEqual({None}, {seen_loop for _, seen_loop in seen + widget.seen})
        self.assertIn(("k", None), widget.seen)

        widget.seen.clear()
        widget._invalidate()
        loop.draw_screen()
        loop.process_input(["k"])
        self.assertEqual([("render", loop), ("k", loop)], widget.seen)
        self.assertIsNone(urwid.get_running_loop_or_none())

    def test_stop_during_input_ends_the_loop_for_the_rest_of_it(self) -> None:
        """Keys an input filter returns after stopping the loop are handled with no loop current."""
        widget = LoopRecordingWidget()

        def stop_and_pass(keys: list[typing.Any], _raw: list[int]) -> list[typing.Any]:
            loop.stop()
            return keys

        loop = external_loop(widget, input_filter=stop_and_pass)
        loop.start()
        input_callback(loop)(["k"], [])

        self.assertEqual([("k", None)], widget.seen)
        self.assertIsNone(urwid.get_running_loop_or_none())

    def test_stopped_loop_callback_does_not_see_another_running_loop(self) -> None:
        """A callback a stopped loop left on a shared event loop sees no loop, not the loop running there now."""
        event_loop = urwid.SelectEventLoop()
        widget_a = LoopRecordingWidget()
        widget_b = LoopRecordingWidget()
        loop_a = external_loop(widget_a, event_loop)
        loop_b = external_loop(widget_b, event_loop)
        seen: dict[str, urwid.MainLoop | None] = {}
        copied: list[contextvars.Context] = []

        def leftover(_loop: urwid.MainLoop, _data: object) -> None:
            seen["callback"] = urwid.get_running_loop_or_none()
            copied.append(contextvars.copy_context())
            seen["copied during"] = copied[0].run(urwid.get_running_loop_or_none)
            loop_b.draw_screen()

        loop_a.start()
        loop_a.set_alarm_in(0, leftover)
        loop_a.stop()
        with loop_b.start():
            # Until both alarms ran and the loop went idle: then it waits for input, which never comes.
            for _ in range(5):
                if not (event_loop._alarms or event_loop._did_something):
                    break
                event_loop._loop()
            seen["copied after"] = copied[0].run(urwid.get_running_loop_or_none)

        self.assertEqual({"callback": None, "copied during": None, "copied after": loop_b}, seen)
        self.assertIn(("render", loop_b), widget_b.seen)
        self.assertEqual([("render", None)], widget_a.seen)

    def test_restarted_loop_is_not_visible_to_a_context_of_the_first_run(self) -> None:
        """A context copied during one run does not see the loop during or after the next run."""
        copied: list[contextvars.Context] = []
        seen: list[urwid.MainLoop | None] = []

        def capture(_loop: urwid.MainLoop, _data: object) -> typing.NoReturn:
            copied.append(contextvars.copy_context())
            raise urwid.ExitMainLoop

        def check(_loop: urwid.MainLoop, _data: object) -> typing.NoReturn:
            seen.append(copied[0].run(urwid.get_running_loop_or_none))
            raise urwid.ExitMainLoop

        loop = urwid.MainLoop(urwid.SolidFill(), screen=NonExternalLoopScreen(), handle_mouse=False)
        loop.set_alarm_in(0, capture)
        loop.run()
        loop.set_alarm_in(0, check)
        loop.run()

        self.assertEqual([None, None], [*seen, copied[0].run(urwid.get_running_loop_or_none)])

    def test_threads_see_the_loop_only_with_a_copied_context(self) -> None:
        """A thread started with an empty context sees no loop; one running a copied context sees it."""
        seen: dict[str, urwid.MainLoop | None] = {}

        def record(name: str, context: contextvars.Context) -> None:
            seen[name] = context.run(urwid.get_running_loop_or_none)

        def start_threads(_loop: urwid.MainLoop, _data: object) -> typing.NoReturn:
            threads = [
                threading.Thread(target=record, args=("empty", contextvars.Context())),
                threading.Thread(target=record, args=("copied", contextvars.copy_context())),
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=5)
            raise urwid.ExitMainLoop

        loop = urwid.MainLoop(urwid.SolidFill(), screen=NonExternalLoopScreen(), handle_mouse=False)
        loop.set_alarm_in(0, start_threads)
        loop.run()

        self.assertEqual({"empty": None, "copied": loop}, seen)

    def test_raising_callback_restores_the_running_loops(self) -> None:
        """An alarm callback that raises, logged or leaving the loop, leaves the running loops as they were."""

        def fail(_loop: urwid.MainLoop, _data: object) -> typing.NoReturn:
            raise ValueError

        loop = external_loop()
        with loop.start():
            before = main_loop_module._running.get()
            with self.assertLogs(loop.logger, "ERROR"):
                loop._make_alarm_callback(fail, None)()
            self.assertIs(before, main_loop_module._running.get())
            with self.assertRaises(urwid.ExitMainLoop):
                loop._make_alarm_callback(stop_screen_cb, None)()
            self.assertIs(before, main_loop_module._running.get())
            self.assertIs(loop, urwid.get_running_loop_or_none())

    def test_async_callback_closed_from_another_context_ends_its_entry(self) -> None:
        """An async callback closed outside the context it ran in, as the garbage collector does, ends its entry."""
        entries: list[tuple[main_loop_module._Activation, ...]] = []

        class Suspend:
            """Awaitable that suspends its coroutine once, without an event loop."""

            def __await__(self) -> typing.Generator[None]:
                yield

        async def suspended(_loop: urwid.MainLoop, _data: object) -> None:
            entries.append(main_loop_module._running.get())
            await Suspend()

        loop = external_loop()
        with loop.start():
            coroutine = loop._make_alarm_callback(suspended, None)()
            contextvars.copy_context().run(coroutine.send, None)
            coroutine.close()

        self.assertEqual([None], list({entry.loop for entry in entries[0]}))

    def test_watch_file_wraps_the_callback(self) -> None:
        """watch_file() hands the event loop a wrapper that runs the callback with the loop current."""
        seen: list[urwid.MainLoop | None] = []
        event_loop = unittest.mock.Mock(spec=urwid.SelectEventLoop)
        loop = external_loop(event_loop=event_loop)

        def callback() -> str:
            seen.append(urwid.get_running_loop_or_none())
            return "result"

        async def async_callback() -> None:
            seen.append(urwid.get_running_loop_or_none())

        with loop.start():
            loop.watch_file(1, callback)
            wrapper = event_loop.watch_file.call_args.args[1]
            loop.watch_file(1, async_callback)
            async_wrapper = event_loop.watch_file.call_args.args[1]

            self.assertIsNot(callback, wrapper)
            self.assertFalse(inspect.iscoroutinefunction(wrapper))
            self.assertTrue(inspect.iscoroutinefunction(async_wrapper))
            self.assertEqual("result", wrapper())
            asyncio.run(async_wrapper())

        self.assertEqual([loop, loop], seen)


class MainLoopResizedTest(unittest.TestCase):
    """MainLoop(resized=...) reports the screen size once a series of resizes stops."""

    def resizing_loop(self, **kwargs: typing.Any) -> tuple[urwid.MainLoop, urwid.testing.VirtualClockEventLoop]:
        """Return a loop on an unscripted screen of 80x24, driven by a virtual clock."""
        event_loop = urwid.testing.VirtualClockEventLoop()
        loop = urwid.MainLoop(
            urwid.SolidFill(),
            screen=urwid.testing.ScriptedScreen(inputs=None),
            event_loop=event_loop,
            **kwargs,
        )
        return loop, event_loop

    def test_one_report_with_the_last_size_once_the_resizes_stop(self) -> None:
        """A drag resizing every 16 ms is reported once, resize_delay after its last resize, with the final size."""
        sizes: list[tuple[int, int]] = []
        loop, event_loop = self.resizing_loop(resized=sizes.append)
        screen = typing.cast("urwid.testing.ScriptedScreen", loop.screen)
        with loop.start():
            for cols in range(81, 91):
                screen.size = (cols, 24)
                loop.process_input(["window resize"])
                event_loop.advance(0.016)
            self.assertEqual([], sizes)

            event_loop.advance(0.1 - 0.016 - 0.001)
            self.assertEqual([], sizes)
            event_loop.advance(0.001)
            self.assertEqual([(90, 24)], sizes)

            event_loop.run_until_idle()
        self.assertEqual([(90, 24)], sizes)

    def test_resize_delay_sets_the_wait(self) -> None:
        """A resize_delay of 0 reports at the next pass of the event loop."""
        sizes: list[tuple[int, int]] = []
        loop, event_loop = self.resizing_loop(resized=sizes.append, resize_delay=0)
        screen = typing.cast("urwid.testing.ScriptedScreen", loop.screen)
        with loop.start():
            screen.size = (100, 30)
            loop.process_input(["window resize"])
            event_loop.advance(0)
        self.assertEqual([(100, 30)], sizes)

    def test_resize_delay_is_a_finite_non_negative_number(self) -> None:
        """A negative or not finite resize_delay is refused."""
        for resize_delay in (-0.1, math.inf, math.nan):
            with self.subTest(resize_delay=resize_delay), self.assertRaises(ValueError):
                urwid.MainLoop(urwid.SolidFill(), screen=NonExternalLoopScreen(), resize_delay=resize_delay)

    def test_subclass_override_is_called(self) -> None:
        """A subclass overriding resized() is reported to without passing resized."""
        sizes: list[tuple[int, int]] = []

        class Loop(urwid.MainLoop):
            """Main loop recording the reported sizes in its own method."""

            def resized(self, size: tuple[int, int]) -> None:
                sizes.append(size)

        event_loop = urwid.testing.VirtualClockEventLoop()
        loop = Loop(urwid.SolidFill(), screen=urwid.testing.ScriptedScreen(inputs=None), event_loop=event_loop)
        with loop.start():
            loop.process_input(["window resize"])
            event_loop.run_until_idle()
        self.assertEqual([(80, 24)], sizes)

    def test_no_report_is_scheduled_without_a_hook(self) -> None:
        """Without resized, a resize sets no alarm, so the size is read only for the next draw."""
        loop, event_loop = self.resizing_loop()
        with (
            loop.start(),
            unittest.mock.patch.object(loop.screen, "get_cols_rows", return_value=(100, 30)) as get_cols_rows,
        ):
            loop.screen_size = (80, 24)  # the size the screen was last drawn at
            loop.process_input(["window resize"])
            self.assertIsNone(loop._resize_alarm)
            event_loop.run_until_idle()
        get_cols_rows.assert_called_once_with()

    def test_report_reuses_the_size_read_for_the_draw(self) -> None:
        """The report takes the size the draw after the resize read, instead of reading it again."""
        sizes: list[tuple[int, int]] = []
        loop, event_loop = self.resizing_loop(resized=sizes.append)
        with (
            loop.start(),
            unittest.mock.patch.object(loop.screen, "get_cols_rows", return_value=(100, 30)) as get_cols_rows,
        ):
            loop.screen_size = (80, 24)  # the size the screen was last drawn at
            loop.process_input(["window resize"])
            event_loop.run_until_idle()
        get_cols_rows.assert_called_once_with()
        self.assertEqual([(100, 30)], sizes)

    def test_screen_event_loop_reads_the_size_once_for_report_and_draw(self) -> None:
        """Without event loop support, a report due at once reads the size that the next draw then uses."""
        sizes: list[tuple[int, int]] = []
        screen = LimitedInputScreen([(["window resize"], []), (["q"], [])])
        loop = urwid.MainLoop(
            urwid.SolidFill(),
            screen=screen,
            unhandled_input=stop_screen_cb,
            resized=sizes.append,
            resize_delay=0,
        )
        with unittest.mock.patch.object(screen, "get_cols_rows", return_value=(100, 30)) as get_cols_rows:
            loop.run()
        # one read for the first draw, one for the report and the draw after the resize
        self.assertEqual(2, get_cols_rows.call_count)
        self.assertEqual([(100, 30)], sizes)

    def test_stop_drops_a_pending_report(self) -> None:
        """A report still pending when the loop stops never runs."""
        sizes: list[tuple[int, int]] = []
        loop, event_loop = self.resizing_loop(resized=sizes.append)
        with loop.start():
            loop.process_input(["window resize"])
        event_loop.run_until_idle()
        self.assertEqual([], sizes)
        self.assertIsNone(loop._resize_alarm)

    def test_error_in_the_report_is_logged_and_the_loop_goes_on(self) -> None:
        """An exception raised by resized is logged with the callback named, and later alarms still run."""
        calls: list[str] = []

        def failing(_size: tuple[int, int]) -> None:
            raise ZeroDivisionError

        loop, event_loop = self.resizing_loop(resized=failing)
        with loop.start(), self.assertLogs(loop.logger, level="ERROR") as logs:
            loop.process_input(["window resize"])
            loop.set_alarm_in(1, lambda *_args: calls.append("later"))
            event_loop.run_until_idle()
        self.assertEqual(["later"], calls)
        self.assertTrue(any("ZeroDivisionError" in output for output in logs.output))

    def test_report_scheduled_after_stop_in_the_same_batch_is_dropped(self) -> None:
        """A resize after a key whose handler stopped the loop is not reported on the event loop that goes on."""
        sizes: list[tuple[int, int]] = []
        loop, event_loop = self.resizing_loop(
            resized=sizes.append,
            unhandled_input=lambda _key: urwid.get_running_loop().stop(),
        )
        loop.start()
        loop.process_input(["q", "window resize"])
        event_loop.run_until_idle()
        self.assertEqual([], sizes)

    def test_screen_event_loop_drops_a_report_pending_at_exit(self) -> None:
        """Without event loop support, a report pending when run() ends does not fire in the next run()."""
        sizes: list[tuple[int, int]] = []
        # Unlimited empty input after the script: the second run() ends at its own alarm.
        screen = ScriptedInputScreen([(["window resize", "q"], [])])
        loop = urwid.MainLoop(
            urwid.SolidFill(),
            screen=screen,
            unhandled_input=stop_screen_cb,
            resized=sizes.append,
            resize_delay=0.05,
        )
        loop.run()
        loop.set_alarm_in(0.1, stop_screen_cb)
        loop.run()
        self.assertEqual([], sizes)

    def test_exit_main_loop_from_the_report_stops_the_loop(self) -> None:
        """ExitMainLoop raised by resized ends run()."""

        def stop(_size: tuple[int, int]) -> typing.NoReturn:
            raise urwid.ExitMainLoop

        loop, _event_loop = self.resizing_loop(resized=stop)
        loop.set_alarm_in(0, lambda main_loop, _data: main_loop.process_input(["window resize"]))
        loop.run()
        self.assertIsNone(urwid.get_running_loop_or_none())

    def test_size_changed_during_paused_is_reported(self) -> None:
        """A size changed while paused() held the terminal is reported once; an unchanged one is not."""
        for size_after, expected in (((100, 30), [(100, 30)]), ((80, 24), [])):
            with self.subTest(size_after=size_after):
                sizes: list[tuple[int, int]] = []
                loop, event_loop = self.resizing_loop(resized=sizes.append)
                screen = typing.cast("urwid.testing.ScriptedScreen", loop.screen)
                with loop.start():
                    event_loop.run_until_idle()
                    with loop.paused():
                        screen.size = size_after
                    event_loop.run_until_idle()
                self.assertEqual(expected, sizes)

    def test_size_reported_by_paused_and_the_screen_is_reported_once(self) -> None:
        """Report a size once, from paused() and from the screen.

        The screen's own report of the size can arrive after the report paused() made.
        A screen that reports a resize made while it was stopped does so with its next input, which can come after
        the report alarm, as with ``resize_delay=0``. The next run of the loop reports the size again.
        """
        sizes: list[tuple[int, int]] = []
        loop, event_loop = self.resizing_loop(resized=sizes.append, resize_delay=0)
        screen = typing.cast("urwid.testing.ScriptedScreen", loop.screen)
        with loop.start():
            event_loop.run_until_idle()
            with loop.paused():
                screen.size = (100, 30)
            event_loop.run_until_idle()
            loop.process_input(["window resize"])
            event_loop.run_until_idle()
        self.assertEqual([(100, 30)], sizes)

        with loop.start():
            loop.process_input(["window resize"])
            event_loop.run_until_idle()
        self.assertEqual([(100, 30), (100, 30)], sizes)

    def test_paused_from_a_key_after_a_resize_reports_once(self) -> None:
        """A key handler pausing after a resize in the same batch gives one report, with the size after the pause."""
        sizes: list[tuple[int, int]] = []
        loop, event_loop = self.resizing_loop(resized=sizes.append)
        screen = typing.cast("urwid.testing.ScriptedScreen", loop.screen)

        def pause(_key: str | tuple[str, int, int, int]) -> bool:
            with loop.paused():
                screen.size = (120, 40)
            return True

        loop._unhandled_input = pause
        with loop.start():
            event_loop.run_until_idle()
            screen.size = (100, 30)
            loop._update(["window resize", "e"], [])
            event_loop.run_until_idle()
        self.assertEqual([(120, 40)], sizes)
        self.assertEqual((120, 40), loop.screen_size)
