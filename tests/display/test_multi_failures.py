"""Tests for the failures of attached screens and the end of a mouse drag under the multi-screen."""

from __future__ import annotations

import gc
import sys
import traceback
import typing
import unittest
import weakref
from unittest import mock

import urwid
from tests.display.test_multi import Failing, MultiScreenCase, Tolerant, deliver, scripted
from urwid.display import multi
from urwid.testing import ScriptedScreen

if typing.TYPE_CHECKING:
    from collections.abc import Callable

    _Input = str | tuple[str, int, int, int]


class Dragged(urwid.SolidFill):
    """A box widget that records how each drag it saw a press of ended."""

    def __init__(self, ends: list[object]) -> None:
        """Record the ends in *ends*."""
        super().__init__(".")
        self.ends = ends

    def mouse_event(
        self,
        size: tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool:
        """Subscribe to the end of the drag each press starts."""
        if event == "mouse press":
            urwid.get_running_loop().subscribe_mouse_release(self.ends.append)
        return True


class Raising(urwid.SolidFill):
    """A box widget whose drag-end callback fails, as a widget with a defect would."""

    def __init__(self) -> None:
        """Fill with dots."""
        super().__init__(".")

    def mouse_event(
        self,
        size: tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool:
        """Subscribe a callback that fails to the end of the drag each press starts."""
        if event == "mouse press":
            urwid.get_running_loop().subscribe_mouse_release(lambda _end: 1 / 0)
        return True


class FailingInput(ScriptedScreen):
    """A scripted screen whose own input callback fails, as a raw screen reading a terminal that is gone."""

    def hook_event_loop(
        self,
        event_loop: urwid.EventLoop,
        callback: Callable[[list[_Input], list[int]], typing.Any],
    ) -> None:
        """Register a callback that fails, after hooking as a scripted screen does."""
        super().hook_event_loop(event_loop, callback)

        def read_input() -> None:
            raise OSError("terminal gone")

        event_loop.alarm(0, read_input)


class MultiScreenFailureTest(MultiScreenCase):
    """Failures of attached screens, and the end of a mouse drag when its screen goes."""

    def test_a_drag_ends_when_its_screen_goes(self) -> None:
        """A drag ends with None when the screen its press came from stops or is detached; other changes end nothing."""
        for name, act, ended in (
            ("its screen stopped", lambda first, second, screen: first.stop(), True),
            ("its screen detached", lambda first, second, screen: screen.detach(first), True),
            ("another screen stopped", lambda first, second, screen: second.stop(), False),
            (
                "released, then its screen stopped",
                lambda first, second, screen: (
                    deliver(first, [("mouse release", 1, 2, 1)]),
                    first.stop(),
                ),
                False,
            ),
        ):
            with self.subTest(name):
                ends: list[object] = []
                screen = multi.Screen()
                first, second = scripted(20, 5), scripted(20, 5)
                screen.attach(first)
                screen.attach(second)
                self.started(screen, Dragged(ends), handle_mouse=True)
                sent: list[None] = []
                urwid.connect_signal(screen, multi.MOUSE_DRAG_INTERRUPTED, lambda record=sent: record.append(None))
                deliver(first, [("mouse press", 1, 2, 1)])
                act(first, second, screen)
                self.assertEqual([None] if ended else [], [end for end in ends if end is None])
                self.assertEqual([None] if ended else [], sent)

    def test_a_drag_follows_the_buttons_as_the_main_loop_does(self) -> None:
        """A wheel step starts no drag, and a release of another button does not end one."""
        for name, on_first, on_second, ends_count in (
            ("a wheel step on the screen that goes", [("mouse press", 4, 2, 1)], [("mouse press", 1, 2, 1)], 0),
            (
                "another button clicked on the other screen",
                [("mouse press", 1, 2, 1)],
                [("mouse press", 3, 2, 1), ("mouse release", 3, 2, 1)],
                1,
            ),
        ):
            with self.subTest(name):
                ends: list[object] = []
                screen = multi.Screen()
                first, second = scripted(20, 5), scripted(20, 5)
                screen.attach(first)
                screen.attach(second)
                self.started(screen, Dragged(ends), handle_mouse=True)
                deliver(first, on_first)
                deliver(second, on_second)
                screen.detach(first)
                self.assertEqual([None] * ends_count, [end for end in ends if end is None])

    def test_a_failing_drag_end_inside_a_screen_s_callback_is_the_main_loop_s(self) -> None:
        """A drag-end callback that fails while a screen stops itself in its own callback is not the screen's."""
        screen = Tolerant()
        first = scripted(20, 5)
        screen.attach(first)
        screen.attach(scripted(20, 5))
        self.started(screen, Raising(), handle_mouse=True)
        deliver(first, [("mouse press", 1, 2, 1)])
        # the screen stops itself in a callback it registered, as the raw display does for a suspend
        screen._screen_loops[first].alarm(0, first.stop)  # pylint: disable=protected-access  # the loop it was given

        with self.assertRaises(ZeroDivisionError):
            self.event_loop.run_until_idle()
        self.assertEqual([], screen.failed)

    def test_a_failing_drag_end_at_a_direct_stop_still_hooks_the_screen_again(self) -> None:
        """A drag-end callback that fails when the application stops a screen still lets the screen be hooked again.

        The failure reaches the caller of the stop, and STARTED_SCREENS_CHANGED is sent before it.
        """
        screen = multi.Screen()
        first = scripted(20, 5)
        screen.attach(first)
        screen.attach(scripted(20, 5))
        self.started(screen, Raising(), handle_mouse=True)
        sent: list[None] = []
        urwid.connect_signal(screen, multi.STARTED_SCREENS_CHANGED, lambda: sent.append(None))
        deliver(first, [("mouse press", 1, 2, 1)])
        before = screen._screen_loops[first]  # pylint: disable=protected-access  # the loop the screen was given

        with self.assertRaises(ZeroDivisionError):
            first.stop()

        # unhooked and hooked again for its new descriptors, with a new loop
        self.assertIsNot(before, screen._screen_loops[first])  # pylint: disable=protected-access
        self.assertEqual([None], sent)

    def test_a_nested_multi_screen_passes_on_the_main_loop_s_failure(self) -> None:
        """A drag-end callback that fails while a nested screen fails is not the nested multi-screen's failure.

        Neither its own drag map nor the outer one keeps a press after the drag ended.
        """
        for name in ("draw", "size"):
            with self.subTest(name):
                inner = Tolerant()
                failing = Failing(size=(20, 5), fail=frozenset())
                inner.attach(failing)
                outer = Tolerant()
                outer.attach(scripted(20, 5))
                outer.attach(inner)
                loop = self.started(outer, Raising(), handle_mouse=True)
                deliver(failing, [("mouse press", 1, 2, 1)])
                if name == "draw":
                    failing.fail = frozenset({"draw"})
                    with self.assertRaises(ZeroDivisionError):
                        loop.draw_screen()
                else:
                    with (
                        mock.patch.object(failing, "get_cols_rows", side_effect=OSError("size gone")),
                        self.assertRaises(ZeroDivisionError),
                    ):
                        outer.get_cols_rows()

                self.assertEqual([failing], [screen for screen, _exc in inner.failed])
                self.assertEqual([], outer.failed)
                # pylint: disable-next=protected-access  # no stale press at either level
                self.assertEqual([{}, {}], [inner._pressed_on, outer._pressed_on])

    def test_no_drag_from_a_read_only_screen(self) -> None:
        """A press of a read-only screen starts nothing, so its stop ends nothing."""
        ends: list[object] = []
        screen = multi.Screen()
        watcher = scripted(20, 5)
        screen.attach(scripted(20, 5))
        screen.attach(watcher, read_only=True)
        self.started(screen, Dragged(ends), handle_mouse=True)

        deliver(watcher, [("mouse press", 1, 2, 1)])
        watcher.stop()

        self.assertEqual([], ends)

    def test_a_drag_from_a_screen_of_a_nested_multi_screen(self) -> None:
        """A drag from a screen of a nested multi-screen ends when that screen stops, as the outer one saw it.

        The outer multi-screen follows the input it passed on, not the nested multi-screen's own record.
        """
        for name, inner_read_only, on_outer, on_inner, ends_count in (
            ("pressed on the nested screen", False, [], [("mouse press", 1, 2, 1)], 1),
            # the outer drops the press, so the drag on its own screen goes on
            ("a read-only press on the nested screen", True, [("mouse press", 1, 2, 1)], [("mouse press", 1, 2, 1)], 0),
            # the outer drops the release on its fill, so the drag is still open when the screen stops
            (
                "released on the outer fill",
                False,
                [],
                [("mouse press", 1, 2, 1), ("mouse release", 1, 15, 4)],
                1,
            ),
        ):
            with self.subTest(name):
                ends: list[object] = []
                inner = multi.Screen()
                inner_screen = scripted(20, 5)
                inner.attach(inner_screen)
                outer = multi.Screen()
                outer_screen = scripted(10, 3)
                outer.attach(outer_screen)
                outer.attach(inner, read_only=inner_read_only)
                self.started(outer, Dragged(ends), handle_mouse=True)

                deliver(outer_screen, on_outer)
                deliver(inner_screen, on_inner)
                inner_screen.stop()

                self.assertEqual([None] * ends_count, [end for end in ends if end is None])

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting to free at once")
    def test_a_detached_screen_of_a_nested_multi_screen_is_freed(self) -> None:
        """Neither multi-screen keeps a screen alive after it was detached, also when its input passed through both."""
        inner = multi.Screen()
        inner_screen = scripted(20, 5)
        inner.attach(inner_screen)
        outer = multi.Screen()
        outer.attach(scripted(20, 5))
        outer.attach(inner)
        self.started(outer, handle_mouse=True)
        deliver(inner_screen, [("mouse press", 1, 2, 1)])
        freed = weakref.ref(inner_screen)

        inner.detach(inner_screen)
        del inner_screen
        gc.collect()

        self.assertIsNone(freed())

    def test_a_coroutine_callback_passes_on_the_main_loop_s_failure(self) -> None:
        """An exception of the main loop raised through a coroutine a screen registers passes screen_failed()."""
        screen = Tolerant()
        screen.attach(scripted(20, 5))
        self.started(screen)
        loop = screen._screen_loops[screen.screens[0]]  # pylint: disable=protected-access  # the screen's own loop

        async def feed() -> None:
            screen._main_loop_raised(error)  # pylint: disable=protected-access  # as the main loop's handler records it
            raise error

        error = ValueError("handler")
        guarded = loop._guard(feed)  # pylint: disable=protected-access  # the wrapper a screen's coroutine gets
        coroutine = guarded()
        with self.assertRaises(ValueError):
            coroutine.send(None)
        self.assertEqual([], screen.failed)
        self.assertIsNone(screen._handler_error)  # pylint: disable=protected-access  # no traceback kept alive

    def test_a_failing_input_callback_goes_to_screen_failed(self) -> None:
        """A failure of a callback an attached screen registers goes to screen_failed() for that screen.

        By default it is raised again, and its traceback holds the screen's own frame.
        """
        for name, tolerant in (("detached", True), ("raised again", False)):
            with self.subTest(name):
                screen = Tolerant() if tolerant else multi.Screen()
                failing = FailingInput(size=(20, 5), inputs=None)
                screen.attach(scripted(20, 5))
                screen.attach(failing)
                loop = urwid.MainLoop(urwid.SolidFill("."), screen=screen, event_loop=self.event_loop)
                loop.start()
                self.addCleanup(loop.stop)
                if tolerant:
                    self.event_loop.run_until_idle()
                    self.assertEqual([failing], [failed for failed, _exc in typing.cast("Tolerant", screen).failed])
                    self.assertEqual(1, len(screen.screens))
                    continue
                # assertRaises() drops the traceback, which is what this checks
                try:
                    self.event_loop.run_until_idle()
                except OSError as exc:
                    frames = [frame.name for frame in traceback.extract_tb(exc.__traceback__)]
                else:
                    self.fail("the screen's failure was not raised again")
                self.assertIn("read_input", frames)

    def test_the_main_loop_s_own_failure_passes_untouched(self) -> None:
        """An exception an input handler raises for a screen's key passes screen_failed() untouched."""

        def unhandled(key: _Input) -> None:
            raise ValueError(key)

        screen = Tolerant()
        # it feeds its key through an alarm it registers, as a screen's input arrives
        screen.attach(ScriptedScreen(size=(20, 5), inputs=[["x"]]))

        with self.assertRaises(ValueError):
            self.started(screen, unhandled_input=unhandled)
        self.assertEqual([], screen.failed)
        self.assertIsNone(screen._handler_error)  # pylint: disable=protected-access  # no traceback kept alive

        # a key handed over outside the screen's own callbacks leaves nothing recorded either
        with self.assertRaises(ValueError):
            deliver(typing.cast("ScriptedScreen", screen.screens[0]), ["y"])
        self.assertEqual([], screen.failed)
        self.assertIsNone(screen._handler_error)  # pylint: disable=protected-access  # no traceback kept alive

    def test_a_failing_size_query_goes_to_screen_failed(self) -> None:
        """A screen that fails to give its size goes to screen_failed(), and the others set the view's size."""
        screen = Tolerant()
        failing = Failing(size=(10, 3), fail=frozenset())
        screen.attach(scripted(20, 5))
        screen.attach(failing)
        loop = self.started(screen)

        with mock.patch.object(failing, "get_cols_rows", side_effect=OSError("size failed")):
            self.assertEqual((20, 5), screen.get_cols_rows())
        self.assertEqual([failing], [failed for failed, _exc in screen.failed])
        self.assertEqual((10, 3), loop.screen_size)

    def test_a_screen_detached_by_its_failing_size_query_passes_no_input(self) -> None:
        """A press of a screen detached while its batch reads the size reaches neither the main loop nor the drags."""
        for name, nested in (("attached", False), ("attached to a nested multi-screen", True)):
            with self.subTest(name):
                ends: list[object] = []
                # larger than the other screen, so the view keeps its size and no resize drops the press
                failing = Failing(size=(30, 8), fail=frozenset())
                inner = Tolerant()
                screen = Tolerant()
                screen.attach(scripted(20, 5))
                if nested:
                    inner.attach(failing)
                    screen.attach(inner)
                else:
                    screen.attach(failing)
                loop = self.started(screen, Dragged(ends), handle_mouse=True)
                # the size is read for a batch once a frame was drawn
                loop.draw_screen()
                # the nested multi-screen reads the size first, and the outer one reads it again
                sizes: list[tuple[int, int] | OSError] = [(30, 8), OSError("size failed")] if nested else []
                sizes.append(OSError("size failed"))

                with mock.patch.object(failing, "get_cols_rows", side_effect=sizes):
                    deliver(failing, [("mouse press", 1, 2, 1)])

                self.assertEqual([failing], [failed for failed, _exc in (inner if nested else screen).failed])
                # pylint: disable-next=protected-access  # no drag from a detached screen
                self.assertEqual({}, screen._pressed_on)
                # pylint: disable-next=protected-access  # no press passed
                self.assertEqual([], loop._mouse_release_subscriptions)
