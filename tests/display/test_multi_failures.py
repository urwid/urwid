"""Tests for the failures of attached screens of the multi-screen."""

from __future__ import annotations

import traceback
import typing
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
    """Failures of attached screens."""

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
        """A press of a screen detached while its batch reads the size does not reach the main loop."""
        ends: list[object] = []
        # larger than the other screen, so the view keeps its size and no resize drops the press
        failing = Failing(size=(30, 8), fail=frozenset())
        screen = Tolerant()
        screen.attach(scripted(20, 5))
        screen.attach(failing)
        loop = self.started(screen, Dragged(ends), handle_mouse=True)
        # the size is read for a batch once a frame was drawn
        loop.draw_screen()

        with mock.patch.object(failing, "get_cols_rows", side_effect=OSError("size failed")):
            deliver(failing, [("mouse press", 1, 2, 1)])

        self.assertEqual([failing], [failed for failed, _exc in screen.failed])
        self.assertEqual([], loop._mouse_release_subscriptions)  # pylint: disable=protected-access  # no press passed
