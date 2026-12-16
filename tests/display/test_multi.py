"""Tests for the screen that draws one view on several screens."""

from __future__ import annotations

import asyncio
import gc
import json
import sys
import typing
import unittest
import weakref
from unittest import mock

import urwid
from tests.display import test_websocket
from tests.display.test_websocket import FakeTransport
from urwid import util
from urwid.display import multi, websocket
from urwid.display.html_fragment import HtmlGenerator
from urwid.testing import ScriptedScreen, VirtualClockEventLoop

if typing.TYPE_CHECKING:
    from collections.abc import Callable

    _Input = str | tuple[str, int, int, int]


def scripted(cols: int, rows: int) -> ScriptedScreen:
    """Return an unscripted screen of *cols* by *rows*."""
    return ScriptedScreen(size=(cols, rows), inputs=None)


def key_message(name: str) -> str:
    """Return the WebSocket message of a key."""
    return json.dumps({"type": "key", "key": name})


def deliver(screen: ScriptedScreen, keys: list[_Input]) -> None:
    """Hand *keys* to the callback *screen* is hooked with, as the screen would."""
    callback = screen._callback  # pylint: disable=protected-access  # the hook the multi-screen gave the screen
    assert callback is not None
    callback(keys, [])


class Failing(ScriptedScreen):
    """A scripted screen that fails on the calls named in *fail*."""

    def __init__(self, *, size: tuple[int, int], fail: frozenset[str]) -> None:
        """Create an unscripted screen of *size* that raises ``OSError`` in the methods named in *fail*."""
        super().__init__(size=size, inputs=None)
        self.fail = fail
        self.stops = 0
        self.erases = 0

    def _start(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        if "start" in self.fail:
            raise OSError("start failed")

    def _stop(self) -> None:
        self.stops += 1
        if "stop" in self.fail:
            raise OSError("stop failed")

    def draw_screen(self, size: tuple[int, int], canvas: urwid.Canvas) -> None:
        """Fail when *draw* is in :attr:`fail`, else record the frame."""
        if "draw" in self.fail:
            raise OSError("draw failed")
        super().draw_screen(size, canvas)

    def erase_frame(self) -> None:
        """Fail when *erase* is in :attr:`fail`, else count the erase."""
        if "erase" in self.fail:
            raise OSError("erase failed")
        self.erases += 1


class Colored(ScriptedScreen):
    """A scripted screen whose terminal answered its default colors with *colors*."""

    def __init__(self, colors: tuple[str | None, str | None]) -> None:
        """Create an unscripted screen of 20 by 5 that knows *colors*."""
        super().__init__(size=(20, 5), inputs=None)
        self.terminal_default_colors = colors


class Reporting(ScriptedScreen):
    """A scripted screen that records the terminal features it is asked for and the resizes it is told of."""

    def __init__(self, *, fail: bool = False) -> None:
        """Create an unscripted screen of 20 by 5 that raises ``OSError`` for each feature when *fail* is set."""
        super().__init__(size=(20, 5), inputs=None)
        self.fail = fail
        self.calls: list[tuple[object, ...]] = []
        self.resizes = 0

    def _record(self, *call: object, running: bool = False) -> None:
        """Record *call*, or fail.

        A feature that needs a running screen raises, as the real screens do.
        """
        if running and not self.started:
            raise RuntimeError("not running")
        if self.fail:
            raise OSError("feature failed")
        self.calls.append(call)

    def set_title(self, title: str | None) -> None:
        """Record the title."""
        self._record("set_title", title)

    def set_progress(self, state: str | None, *, percent: int = 0) -> None:
        """Record the progress."""
        self._record("set_progress", state, percent)

    def bell(self) -> None:
        """Record the bell."""
        self._record("bell", running=True)

    def notify(self, title: str, body: str = "") -> None:
        """Record the notification."""
        self._record("notify", title, body, running=True)

    def copy_to_clipboard(self, text: str) -> None:
        """Record the text."""
        self._record("copy_to_clipboard", text, running=True)

    def notify_resize(self) -> None:
        """Count the resize."""
        self.resizes += 1


class Tolerant(multi.Screen):
    """A multi-screen that detaches a failing screen and goes on."""

    def __init__(self, **kwargs: typing.Any) -> None:
        """Create it with no failure recorded."""
        super().__init__(**kwargs)
        self.failed: list[tuple[urwid.display.BaseScreen, Exception]] = []

    def screen_failed(self, screen: urwid.display.BaseScreen, exc: Exception) -> None:
        """Record the failure and detach *screen*."""
        self.failed.append((screen, exc))
        self.detach(screen)


class Offset(multi.Screen):
    """A multi-screen whose smaller screens show the part of the view at a fixed corner."""

    def __init__(self, origin: tuple[int, int], **kwargs: typing.Any) -> None:
        """Create it with *origin* as the corner of the part shown."""
        super().__init__(**kwargs)
        self.origin = origin

    def view_origin(
        self,
        screen: urwid.display.BaseScreen,
        screen_size: tuple[int, int],
        size: tuple[int, int],
        canvas: urwid.Canvas,
    ) -> tuple[int, int]:
        """Return the fixed corner."""
        return self.origin


class MultiScreenCase(unittest.TestCase):
    """A multi-screen under a main loop on a virtual clock, with the input the main loop got."""

    def setUp(self) -> None:
        """Make the event loop and an empty record of the input the main loop got."""
        self.event_loop = VirtualClockEventLoop()
        self.batches: list[list[_Input]] = []

    def record(self, keys: list[_Input], raw: list[int]) -> list[_Input]:
        """Record a batch the main loop got, and pass it on."""
        self.batches.append(list(keys))
        return keys

    def started(
        self,
        screen: multi.Screen,
        widget: urwid.Widget | None = None,
        **kwargs: typing.Any,
    ) -> urwid.MainLoop:
        """Start a main loop on *screen*, draw the first frame, and stop it at the end of the test."""
        loop = urwid.MainLoop(
            widget or urwid.Filler(urwid.Text("hello world"), valign="top"),
            screen=screen,
            event_loop=self.event_loop,
            input_filter=self.record,
            **kwargs,
        )
        loop.start()
        self.addCleanup(loop.stop)
        self.event_loop.run_until_idle()
        return loop


class MultiScreenTest(MultiScreenCase):
    """The multi-screen under a main loop on a virtual clock."""

    def test_view_size(self) -> None:
        """The view has the smallest columns and rows of the started screens, and the given size without any.

        A screen that reports 0 columns or 0 rows is left out.
        """
        for name, sizes, expected in (
            ("none", [], (30, 7)),
            ("one", [(20, 5)], (20, 5)),
            ("several", [(20, 9), (40, 4), (25, 6)], (20, 4)),
            ("one without a size", [(20, 5), (0, 0)], (20, 5)),
            ("one without columns", [(20, 5), (0, 3)], (20, 5)),
            ("one without rows", [(20, 5), (10, 0)], (20, 5)),
            ("only one without a size", [(0, 0)], (30, 7)),
        ):
            with self.subTest(name):
                screen = multi.Screen(size=(30, 7))
                for cols, rows in sizes:
                    attached = scripted(cols, rows)
                    screen.attach(attached)
                with screen.start():
                    self.assertEqual(expected, screen.get_cols_rows())

        with self.subTest("after a resize of each"):
            screen = multi.Screen()
            first, second = scripted(20, 9), scripted(40, 4)
            screen.attach(first)
            screen.attach(second)
            with screen.start():
                first.size = (50, 9)
                self.assertEqual((40, 4), screen.get_cols_rows())
                second.size = (60, 3)
                self.assertEqual((50, 3), screen.get_cols_rows())

    def test_a_screen_without_a_size_is_not_drawn_until_it_has_one(self) -> None:
        """A screen of 0 columns or rows gets no frame, and joins the view once it reports a size."""
        screen = multi.Screen(fill=".")
        unsized, sized = scripted(0, 0), scripted(40, 9)
        screen.attach(unsized)
        screen.attach(sized)
        loop = self.started(screen)
        self.batches.clear()

        self.assertEqual(0, unsized.draw_count)
        self.assertEqual((40, 9), loop.screen_size)

        unsized.size = (20, 5)
        # from the event loop, as a screen's input arrives, so that the loop draws when it goes idle
        self.event_loop.alarm(0, lambda: deliver(unsized, ["window resize"]))
        self.event_loop.run_until_idle()

        self.assertEqual([["window resize"]], self.batches)
        self.assertEqual((20, 5), (unsized.canvases[-1].cols(), unsized.canvases[-1].rows()))
        # the larger screen now shows the 20 by 5 view with the fill around it
        self.assertEqual(["." * 20] * 4, [line[20:] for line in sized.last_text[1:5]])
        self.assertEqual(["." * 40] * 4, sized.last_text[5:])

        # a drawn screen that loses its size again shows nothing, so its mouse events are dropped and its keys pass
        unsized.size = (0, 0)
        self.event_loop.alarm(0, lambda: deliver(unsized, ["window resize"]))
        self.event_loop.run_until_idle()
        self.batches.clear()
        deliver(unsized, [("mouse press", 1, 1, 1), "x"])
        self.assertEqual([["x"]], self.batches)

    def test_a_screen_of_the_view_size_gets_the_same_canvas(self) -> None:
        """A screen of the view's size is drawn with the canvas the main loop rendered, not a copy."""
        screen = multi.Screen()
        same = scripted(20, 3)
        screen.attach(same)
        screen.attach(scripted(30, 5))
        self.started(screen)

        canvas = urwid.SolidCanvas("x", 20, 3)
        screen.draw_screen((20, 3), canvas)

        self.assertIs(canvas, same.canvases[-1])

    def test_fitting(self) -> None:
        """A larger screen shows the fill around the view; a smaller one shows the part view_origin() chooses."""
        widget = urwid.Filler(urwid.Text(["abcdef", "\nghijkl", "\nmnopqr"]), valign="top")
        for name, origin, size, expected in (
            ("larger", (0, 0), (8, 4), ["abcdef..", "ghijkl..", "mnopqr..", "........"]),
            ("smaller, top left", (0, 0), (3, 2), ["abc", "ghi"]),
            ("smaller, at an offset", (2, 1), (3, 2), ["ijk", "opq"]),
            ("smaller, offset cut to the view", (9, 9), (3, 2), ["jkl", "pqr"]),
        ):
            with self.subTest(name):
                screen = Offset(origin, fill=".")
                other = scripted(*size)
                screen.attach(other)
                loop = self.started(screen, widget)
                loop.screen_size = (6, 3)
                loop.draw_screen()
                self.assertEqual(expected, other.last_text)

    def test_cursor(self) -> None:
        """A cursor inside the part shown is moved with it; one outside is not shown."""
        for name, origin, expected in (
            ("outside", (0, 0), None),
            ("inside, moved", (2, 1), (1, 0)),
        ):
            with self.subTest(name):
                screen = Offset(origin)
                small = scripted(3, 2)
                screen.attach(small)
                self.started(screen)
                canvas = urwid.CompositeCanvas(urwid.SolidCanvas("x", 6, 3))
                canvas.cursor = (3, 1)
                screen.draw_screen((6, 3), canvas)
                self.assertEqual(expected, small.canvases[-1].cursor)

    def test_mouse(self) -> None:
        """A mouse event on the fill or after a resize is dropped; one in a part is moved by the part's corner."""
        screen = Offset((2, 1))
        large, small = scripted(10, 5), scripted(3, 2)
        screen.attach(large)
        screen.attach(small)
        loop = self.started(screen, handle_mouse=True)
        loop.screen_size = (6, 3)
        loop.draw_screen()
        self.batches.clear()

        # the frame was drawn larger than the view: the resize comes first, and the click on the old frame is dropped
        deliver(large, [("mouse press", 1, 5, 2)])
        self.assertEqual([["window resize"]], self.batches)
        self.batches.clear()

        deliver(large, [("mouse press", 1, 7, 1), ("mouse press", 1, 1, 4), ("mouse press", 1, 5, 2)])
        deliver(small, [("mouse press", 1, 1, 1)])
        pixel = urwid.display.PixelMouseEvent("mouse press", 1, 0, 0, pixel_offset=(3, 4))
        deliver(small, [pixel])

        self.assertEqual(
            [[("mouse press", 1, 5, 2)], [("mouse press", 1, 3, 2)], [("mouse press", 1, 2, 1)]],
            self.batches,
        )
        moved = self.batches[-1][0]
        self.assertIsInstance(moved, urwid.display.PixelMouseEvent)
        self.assertEqual((3, 4), typing.cast("urwid.display.PixelMouseEvent", moved).pixel_offset)

    def test_input_is_merged_in_order(self) -> None:
        """The batches of every screen reach the main loop in the order they arrive, each in its own order."""
        screen = multi.Screen()
        first, second = scripted(20, 5), scripted(20, 5)
        screen.attach(first)
        screen.attach(second)
        self.started(screen)
        self.batches.clear()

        deliver(first, ["a", "b"])
        deliver(second, ["c"])
        deliver(first, ["d"])

        self.assertEqual([["a", "b"], ["c"], ["d"]], self.batches)

    def test_window_resize(self) -> None:
        """A screen's "window resize" is passed when the view's size changed, and dropped when it did not."""
        screen = multi.Screen()
        small, large = scripted(20, 5), scripted(40, 9)
        screen.attach(small)
        screen.attach(large)
        self.started(screen)

        for name, change, expected in (
            ("larger screen grows", lambda: setattr(large, "size", (50, 10)), [["x"]]),
            ("smaller screen grows", lambda: setattr(small, "size", (30, 6)), [["window resize", "x"]]),
        ):
            with self.subTest(name):
                self.batches.clear()
                change()
                deliver(large if "larger" in name else small, ["window resize", "x"])
                self.assertEqual(expected, self.batches)
                self.event_loop.run_until_idle()

    def test_a_resize_reported_late_comes_before_the_next_input(self) -> None:
        """A size read after the screen's own resize is passed once, first in the next batch."""
        screen = multi.Screen()
        page = scripted(20, 5)
        screen.attach(page)
        self.started(screen)
        self.batches.clear()

        # a WebSocket screen reports its old size while it delivers its resize, and the new one afterwards
        deliver(page, ["window resize"])
        page.size = (30, 6)
        deliver(page, ["a"])
        deliver(page, ["b"])

        self.assertEqual([["window resize", "a"], ["b"]], self.batches)

    def test_a_resize_is_passed_where_the_screen_reported_it(self) -> None:
        """A resize after other keys keeps its place, and a size changed back is reported again."""
        screen = multi.Screen()
        page = scripted(20, 5)
        screen.attach(page)
        self.started(screen)
        self.batches.clear()

        page.size = (30, 6)
        deliver(page, ["a", "window resize", "b"])
        page.size = (20, 5)
        deliver(page, ["window resize", "c"])

        self.assertEqual([["a", "window resize", "b"], ["window resize", "c"]], self.batches)

    def test_an_unchanged_view_size_is_not_reported(self) -> None:
        """Attaching a larger screen, or a stop and a start, does not tell the main loop of a resize."""
        screen = multi.Screen()
        screen.attach(scripted(20, 5))
        loop = self.started(screen)
        self.batches.clear()

        screen.attach(scripted(40, 9))
        self.event_loop.run_until_idle()
        loop.stop()
        loop.start()
        self.event_loop.run_until_idle()

        self.assertEqual([], self.batches)

    def test_no_resize_is_reported_during_a_pause(self) -> None:
        """While the main loop is paused, a detach or input reports no size: the resume reads it."""
        screen = multi.Screen()
        first, second = scripted(20, 5), scripted(10, 3)
        screen.attach(first)
        screen.attach(second)
        loop = self.started(screen)
        self.batches.clear()

        resume = loop.pause()
        screen.detach(second)
        self.event_loop.run_until_idle()
        deliver(first, ["a"])
        resume()
        self.event_loop.run_until_idle()

        self.assertEqual([["a"]], self.batches)
        self.assertEqual((20, 5), (first.canvases[-1].cols(), first.canvases[-1].rows()))

    def test_a_pause_erases_the_frame_of_the_started_screens(self) -> None:
        """A pause erases the frame of each started screen that has erase_frame(), as it does for that screen alone."""
        screen = multi.Screen()
        inline = Failing(size=(20, 5), fail=frozenset())
        stopped = Failing(size=(20, 5), fail=frozenset())
        # a screen without erase_frame() is passed over: the pause does not raise for it
        without = scripted(20, 5)
        for attached in (inline, stopped, without):
            screen.attach(attached)
        loop = self.started(screen)
        stopped.stop()

        loop.pause()()

        self.assertEqual(1, inline.erases)
        self.assertEqual(0, stopped.erases)

    def test_terminal_default_colors(self) -> None:
        """The default colors come whole from the first started screen that knows one of them."""
        known, background = ("rgb:0/0/0", "rgb:f/f/f"), (None, "rgb:1/1/1")
        cases: list[tuple[str, list[ScriptedScreen], tuple[str | None, str | None]]] = [
            ("none attached", [], (None, None)),
            ("a screen without them", [scripted(20, 5)], (None, None)),
            ("one known pair", [Colored(known)], known),
            ("the first unknown, the second known", [Colored((None, None)), Colored(known)], known),
            ("the first knows one color, taken whole", [Colored(background), Colored(known)], background),
            ("a stopped first screen", [Colored(background), Colored(known)], known),
        ]
        for name, screens, expected in cases:
            with self.subTest(name):
                screen = multi.Screen()
                for attached in screens:
                    screen.attach(attached)
                screen.start()
                self.addCleanup(screen.stop)
                if name == "a stopped first screen":
                    screens[0].stop()
                self.assertEqual(expected, screen.terminal_default_colors)

    def test_terminal_features(self) -> None:
        """Pass each feature on to the screens that have it.

        A failing screen is logged, and the others still get the feature.
        The title and the progress reach the stopped screens too.
        The bell, a notification and a copy reach the started ones.
        """
        screen = multi.Screen()
        failing, without, shown, stopped = Reporting(fail=True), scripted(20, 5), Reporting(), Reporting()
        for attached in (failing, without, shown, stopped):
            screen.attach(attached)
        screen.start()
        self.addCleanup(screen.stop)
        stopped.stop()
        with self.assertLogs(screen.logger, "ERROR") as logged:
            screen.set_title("title")
            screen.set_progress("normal", percent=40)
            screen.set_progress("indeterminate")
            screen.bell()
            screen.notify("title", "body")
            screen.copy_to_clipboard("text")
        kept = [("set_title", "title"), ("set_progress", "normal", 40), ("set_progress", "indeterminate", 0)]
        once = [("bell",), ("notify", "title", "body"), ("copy_to_clipboard", "text")]
        self.assertEqual(kept + once, shown.calls)
        self.assertEqual(kept, stopped.calls)
        self.assertEqual(6, len(logged.records))
        with self.assertRaises(ValueError):
            screen.set_progress("normal", percent=101)
        self.assertEqual(6, len(shown.calls))

    def test_title_and_progress_given_to_a_screen_that_attaches(self) -> None:
        """Give a screen that attaches the last title and progress set, None included, and nothing before any is set."""
        screen = multi.Screen()
        first = Reporting()
        screen.attach(first)
        self.assertEqual([], first.calls)
        screen.set_title("title")
        screen.set_progress("paused", percent=7)
        late = Reporting()
        screen.attach(late)
        self.assertEqual([("set_title", "title"), ("set_progress", "paused", 7)], late.calls)
        screen.detach(late)
        screen.set_title(None)
        screen.set_progress(None)
        late.calls.clear()
        screen.attach(late)
        self.assertEqual([("set_title", None), ("set_progress", None, 0)], late.calls)

    def test_a_failure_to_take_the_title_does_not_stop_an_attach(self) -> None:
        """Log a screen that fails to take the kept title as it attaches, and attach it."""
        screen = multi.Screen()
        screen.set_title("title")
        failing = Reporting(fail=True)
        with self.assertLogs(screen.logger, "ERROR"):
            screen.attach(failing)
        self.assertEqual((failing,), screen.screens)

    def test_notify_resize(self) -> None:
        """A resize reaches the attached screens that take it, after an attach and a detach."""
        screen = multi.Screen()
        first, second = Reporting(), Reporting()
        screen.attach(first)
        screen.attach(scripted(20, 5))
        screen.attach(second)
        screen.notify_resize()
        screen.detach(second)
        screen.notify_resize()
        self.assertEqual((2, 1), (first.resizes, second.resizes))

    def test_input_after_an_exit_is_not_routed(self) -> None:
        """After ExitMainLoop no input reaches the main loop, and unhooking drops the pending exit."""

        def unhandled(key: _Input) -> None:
            raise urwid.ExitMainLoop

        screen = multi.Screen()
        page = scripted(20, 5)
        screen.attach(page)
        loop = self.started(screen, unhandled_input=unhandled)
        self.batches.clear()

        deliver(page, ["a"])
        deliver(page, ["b"])
        self.assertEqual([["a"]], self.batches)

        screen.unhook_event_loop(self.event_loop)
        screen.hook_event_loop(self.event_loop, loop._update)  # pylint: disable=protected-access
        self.event_loop.run_until_idle()  # raises ExitMainLoop if the exit outlived the unhook
        deliver(page, ["c"])
        self.assertEqual([["a"], ["c"]], self.batches)

    def test_exit_main_loop_from_a_websocket_key_ends_the_main_loop(self) -> None:
        """A key on a WebSocket screen that raises ExitMainLoop ends the main loop and leaves the page open."""

        def unhandled(key: _Input) -> None:
            if key == "f8":
                raise urwid.ExitMainLoop

        screen = multi.Screen()
        transport = FakeTransport()
        page = websocket.Screen(transport, cols=30, rows=6)
        screen.attach(scripted(50, 10))
        screen.attach(page)
        loop = urwid.MainLoop(
            urwid.Filler(urwid.Edit("name: ")),
            screen=screen,
            event_loop=self.event_loop,
            unhandled_input=unhandled,
        )
        self.event_loop.alarm(0.1, lambda: page.feed(key_message("a")))
        self.event_loop.alarm(0.2, lambda: page.feed(key_message("f8")))

        loop.run()

        self.assertFalse(page.closed)
        self.assertEqual(0, transport.close_count)

    def test_palette(self) -> None:
        """A screen attached before, the multi-screen and one attached later end with the same palette."""
        screen = multi.Screen()
        early = scripted(20, 5)
        screen.attach(early)
        screen.register_palette([("a", "light red", "black"), ("b", "a")])
        screen.register_palette_entry("c", "yellow", "black", "bold", "#fa0", "g19")
        late = scripted(20, 5)
        screen.attach(late)

        for name in ("a", "b", "c"):
            with self.subTest(entry=name):
                self.assertEqual(screen.palette[name], early.palette[name])
                self.assertEqual(screen.palette[name], late.palette[name])

        with self.subTest("removal"):
            screen.remove_palette_entry("b")
            self.assertNotIn("b", early.palette)
            self.assertNotIn("b", late.palette)

        with self.subTest("an invalid entry after a copy"), self.assertRaises(urwid.display.ScreenError):
            screen.register_palette([("d", "a"), ("e", "unknown")])
        with self.subTest("the copy before the invalid entry"):
            self.assertEqual(screen.palette["d"], early.palette["d"])

        with self.subTest("replace"):
            screen.register_palette([("a", "dark green", "black")], replace=True)
            self.assertEqual(["a"], [name for name in early.palette if name is not None])
            self.assertEqual(screen.palette["a"], late.palette["a"])

    def test_attach_and_detach(self) -> None:
        """An attach while started starts and draws the screen at once; a detach stops it; both resize the view."""
        screen = multi.Screen()
        first = scripted(30, 6)
        screen.attach(first)
        loop = self.started(screen)
        self.assertEqual((30, 6), loop.screen_size)

        second = scripted(20, 5)
        screen.attach(second)
        self.assertTrue(second.started)
        self.assertTrue(second.canvases, "drawn with the last frame at the attach")
        self.event_loop.run_until_idle()
        self.assertEqual((20, 5), loop.screen_size)
        self.assertEqual(["hello world".ljust(20), *[" " * 20] * 4], second.last_text)

        screen.detach(second)
        self.assertFalse(second.started)
        self.assertEqual((first,), screen.screens)
        self.event_loop.run_until_idle()
        self.assertEqual((30, 6), loop.screen_size)

        deliver_after = scripted(20, 5)
        with self.subTest("attached while stopped, started with the multi-screen"):
            loop.stop()
            screen.attach(deliver_after)
            self.assertFalse(deliver_after.started)
            loop.start()
            self.event_loop.run_until_idle()
            self.assertTrue(deliver_after.started)
            self.assertEqual((20, 5), loop.screen_size)

    def test_a_screen_attached_during_a_pause_gets_its_input(self) -> None:
        """A screen attached while the main loop is paused is hooked, so its input arrives after the resume."""
        screen = multi.Screen()
        screen.attach(scripted(30, 6))
        loop = self.started(screen)
        resume = loop.pause()
        later = scripted(30, 6)
        screen.attach(later)
        resume()
        self.event_loop.run_until_idle()
        self.batches.clear()

        deliver(later, ["z"])

        self.assertEqual([["z"]], self.batches)

    def test_fill(self) -> None:
        """The fill is the middle dot, "." without it in the target encoding, or the character given."""
        for name, fill, encoding, expected in (
            ("middle dot", None, "utf-8", "·"),
            ("no middle dot in the encoding", None, "ascii", "."),
            ("given", "#", "utf-8", "#"),
        ):
            with self.subTest(name), util.set_temporary_encoding(encoding):
                screen = multi.Screen(fill=fill)
                larger = scripted(4, 1)
                screen.attach(larger)
                screen.start()
                self.addCleanup(screen.stop)
                screen.draw_screen((2, 1), urwid.SolidCanvas("x", 2, 1))
                self.assertEqual(["xx" + expected * 2], larger.last_text)

        for fill in ("中", "ab", ""):
            with self.subTest(refused=fill), self.assertRaises(ValueError):
                multi.Screen(fill=fill)

    def test_a_screen_stopped_and_started_on_its_own(self) -> None:
        """A screen its owner stops is left out of the size and the draws, and counts again once started."""
        screen = multi.Screen()
        small, large = scripted(20, 5), scripted(40, 9)
        screen.attach(small)
        screen.attach(large)
        loop = self.started(screen)
        drawn = small.draw_count

        small.stop()
        self.event_loop.run_until_idle()
        self.assertEqual((40, 9), loop.screen_size)
        self.assertEqual(drawn, small.draw_count)

        small.start()
        loop.draw_screen()
        self.event_loop.run_until_idle()
        self.assertEqual((20, 5), loop.screen_size)
        self.assertEqual(["hello world".ljust(20), *[" " * 20] * 4], small.last_text)

    def test_a_screen_that_ignores_the_size(self) -> None:
        """A screen attached with ignore_size shows the view at the size the others set, and its mouse is read in it."""
        screen = Offset((2, 1), fill=".")
        terminal, small, large = scripted(6, 3), scripted(3, 2), scripted(8, 4)
        screen.attach(terminal)
        screen.attach(small, ignore_size=True)
        screen.attach(large, ignore_size=True)
        widget = urwid.Filler(urwid.Text(["abcdef", "\nghijkl", "\nmnopqr"]), valign="top")
        loop = self.started(screen, widget, handle_mouse=True)
        self.batches.clear()

        self.assertEqual((6, 3), loop.screen_size)
        self.assertEqual(["abcdef", "ghijkl", "mnopqr"], terminal.last_text)
        self.assertEqual(["ijk", "opq"], small.last_text)
        self.assertEqual(["abcdef..", "ghijkl..", "mnopqr..", "........"], large.last_text)

        deliver(small, [("mouse press", 1, 1, 1)])
        deliver(large, [("mouse press", 1, 7, 1), ("mouse press", 1, 5, 2)])
        self.assertEqual([[("mouse press", 1, 3, 2)], [("mouse press", 1, 5, 2)]], self.batches)

    def test_a_screen_that_ignores_the_size_is_drawn_at_its_new_size(self) -> None:
        """Its own resize reaches no main loop, and a real event loop draws it at its new size at once."""

        def resize(event_loop: urwid.EventLoop, ignoring: ScriptedScreen) -> None:
            self.batches.clear()
            ignoring.size = (8, 4)
            event_loop.alarm(0, lambda: deliver(ignoring, ["window resize"]))

        def check(screen: multi.Screen, ignoring: ScriptedScreen) -> None:
            self.assertEqual([], self.batches)
            self.assertEqual((6, 3), screen.get_cols_rows())
            self.assertEqual(["hello ..", "world ..", "      ..", "........"], ignoring.last_text)

        async def under_asyncio(screen: multi.Screen, ignoring: ScriptedScreen) -> None:
            loop = urwid.MainLoop(
                urwid.Filler(urwid.Text("hello world"), valign="top"),
                screen=screen,
                event_loop=urwid.AsyncioEventLoop(),
                input_filter=self.record,
            )
            with loop.start():
                await asyncio.sleep(1)
                resize(loop.event_loop, ignoring)
                await asyncio.sleep(1)
                check(screen, ignoring)

        for name in ("select", "asyncio"):
            with self.subTest(name):
                screen = multi.Screen(fill=".")
                ignoring = scripted(3, 2)
                screen.attach(scripted(6, 3))
                screen.attach(ignoring, ignore_size=True)
                if name == "select":
                    self.started(screen)
                    resize(self.event_loop, ignoring)
                    self.event_loop.run_until_idle()
                    check(screen, ignoring)
                else:
                    with asyncio.Runner(loop_factory=urwid.testing.VirtualClockAsyncioLoop) as runner:
                        runner.run(under_asyncio(screen, ignoring))

    def test_attaching_a_screen_that_ignores_the_size_reports_no_resize(self) -> None:
        """Attaching and detaching it changes no view size, while STARTED_SCREENS_CHANGED is sent as for any."""
        screen = multi.Screen()
        screen.attach(scripted(20, 5))
        loop = self.started(screen)
        self.batches.clear()
        sent: list[None] = []
        urwid.connect_signal(screen, multi.STARTED_SCREENS_CHANGED, lambda: sent.append(None))

        ignoring = scripted(10, 3)
        screen.attach(ignoring, ignore_size=True)
        self.event_loop.run_until_idle()
        self.assertEqual((20, 5), loop.screen_size)
        screen.detach(ignoring)
        self.event_loop.run_until_idle()

        self.assertEqual([], self.batches)
        self.assertEqual([None, None], sent)

    def test_only_screens_that_ignore_the_size(self) -> None:
        """With only screens that ignore the size attached, the view has the size the multi-screen was made with."""
        screen = multi.Screen(size=(30, 7))
        screen.attach(scripted(10, 3), ignore_size=True)
        screen.attach(scripted(50, 9), ignore_size=True)
        loop = self.started(screen)

        self.assertEqual((30, 7), loop.screen_size)
        self.assertEqual((30, 7), screen.get_cols_rows())

    def test_the_view_keeps_its_size_while_no_screen_sets_it(self) -> None:
        """A stop, start, detach or zero size of the screen that sets the size leaves the view as it was."""
        screen = multi.Screen()
        terminal, viewer = scripted(20, 5), scripted(40, 9)
        screen.attach(terminal)
        screen.attach(viewer, ignore_size=True)
        loop = self.started(screen)
        self.batches.clear()

        for name, change in (
            ("stopped", terminal.stop),
            ("started again", terminal.start),
            ("reporting a zero size", lambda: setattr(terminal, "size", (0, 0))),
            ("detached", lambda: screen.detach(terminal)),
        ):
            with self.subTest(name):
                change()
                self.event_loop.alarm(0, lambda: deliver(viewer, ["x"]))
                self.event_loop.run_until_idle()
                self.assertEqual((20, 5), screen.get_cols_rows())
                self.assertEqual((20, 5), loop.screen_size)
                self.assertEqual(
                    ["hello world".ljust(20), *[" " * 20] * 4], [line[:20] for line in viewer.last_text[:5]]
                )

        self.assertEqual([["x"]] * 4, self.batches)

    def test_the_view_keeps_a_size_passed_before_the_next_frame(self) -> None:
        """A screen that grows and stops before the next frame leaves the view at the size the main loop learned."""
        screen = multi.Screen()
        terminal, viewer = scripted(20, 5), scripted(40, 9)
        screen.attach(terminal)
        screen.attach(viewer, ignore_size=True)
        self.started(screen)
        self.batches.clear()

        terminal.size = (30, 6)
        deliver(terminal, ["window resize"])
        terminal.stop()
        deliver(viewer, ["x"])

        self.assertEqual([["window resize"], ["x"]], self.batches)
        self.assertEqual((30, 6), screen.get_cols_rows())

    def test_ignore_size_ends_with_the_detach(self) -> None:
        """A screen attached again without the flag sets the view's size."""
        screen = multi.Screen()
        screen.attach(scripted(20, 5))
        again = scripted(10, 3)
        screen.attach(again, ignore_size=True)
        screen.detach(again)
        screen.attach(again)

        with screen.start():
            self.assertEqual((10, 3), screen.get_cols_rows())

    def test_nested_multi_screens_and_ignore_size(self) -> None:
        """A multi-screen attached with ignore_size sets no size; one inside a counting one ignores the size there."""
        for name, outer_ignores, expected in (
            ("the inner multi-screen ignores the size", True, (20, 5)),
            ("a screen inside the inner multi-screen ignores it", False, (20, 5)),
        ):
            with self.subTest(name):
                inner = multi.Screen(size=(30, 7))
                inner_screen = scripted(10, 3)
                inner.attach(inner_screen, ignore_size=not outer_ignores)
                outer = multi.Screen()
                outer.attach(scripted(20, 5))
                outer.attach(inner, ignore_size=outer_ignores)
                loop = self.started(outer)

                self.assertEqual(expected, loop.screen_size)
                self.assertEqual(["hello worl", " " * 10, " " * 10], inner_screen.last_text)

    def test_a_nested_multi_screen_without_a_screen_that_sets_its_size(self) -> None:
        """It is left out of the outer size and drawn at the outer view's size, whatever size it was made with.

        When its last screen that sets the size goes or its first one comes,
        the main loop learns of the new size before the next frame.
        """
        for name, change, before, after in (
            ("only screens that ignore the size", None, (20, 5), (20, 5)),
            ("its screen that sets the size stopped", "stop", (10, 3), (20, 5)),
            ("its screen that sets the size detached", "detach", (10, 3), (20, 5)),
            ("a screen that sets the size attached to it", "attach", (20, 5), (10, 3)),
        ):
            with self.subTest(name):
                inner = multi.Screen(size=(8, 2), fill=".")
                viewer = scripted(24, 6)
                inner.attach(viewer, ignore_size=True)
                counting = scripted(10, 3)
                if change in {"stop", "detach"}:
                    inner.attach(counting)
                outer = multi.Screen(fill=".")
                outer.attach(scripted(20, 5))
                outer.attach(inner)
                loop = self.started(outer)
                self.assertEqual(before, loop.screen_size)
                with mock.patch.object(outer, "draw_screen", wraps=outer.draw_screen) as draw_screen:
                    if change == "stop":
                        counting.stop()
                    elif change == "detach":
                        inner.detach(counting)
                    elif change == "attach":
                        inner.attach(counting)
                    self.event_loop.run_until_idle()

                self.assertEqual(after, loop.screen_size)
                self.assertEqual(after, inner.get_cols_rows())
                if change is not None:
                    # one frame, of the new size: none of the old size is drawn before the main loop learns of it
                    self.assertEqual([after], [call.args[0] for call in draw_screen.call_args_list])
                if after == (20, 5):
                    self.assertEqual("hello world".ljust(20) + "....", viewer.last_text[0])
                    self.assertEqual("." * 24, viewer.last_text[5])

    def test_a_nested_multi_screen_that_overrides_its_size(self) -> None:
        """A nested subclass that overrides get_cols_rows() sets the size it returns, and is drawn once a frame."""

        class Overriding(multi.Screen):
            """A multi-screen whose size is bound by 30 by 8."""

            def __init__(self, bound: Callable[[int, int], int]) -> None:
                super().__init__(size=(8, 2))
                self.bound = bound

            def get_cols_rows(self) -> tuple[int, int]:
                cols, rows = super().get_cols_rows()
                return self.bound(cols, 30), self.bound(rows, 8)

        for name, bound, expected in (("a minimum", max, (20, 5)), ("a maximum", min, (8, 2))):
            with self.subTest(name):
                inner = Overriding(bound)
                viewer = scripted(40, 10)
                inner.attach(viewer, ignore_size=True)
                outer = multi.Screen()
                outer.attach(scripted(20, 5))
                outer.attach(inner)
                loop = self.started(outer)
                draws = viewer.draw_count
                loop.draw_screen()
                self.event_loop.run_until_idle()

                self.assertEqual(expected, loop.screen_size)
                self.assertEqual(draws + 1, viewer.draw_count)

    def test_a_read_only_screen_gives_no_input(self) -> None:
        """Keys, mouse events and raw codes of a read-only screen reach nothing; another screen's do."""
        screen = multi.Screen()
        watcher, operator = scripted(20, 5), scripted(20, 5)
        screen.attach(watcher, read_only=True)
        screen.attach(operator)
        self.started(screen, handle_mouse=True)
        callback = screen._callback  # pylint: disable=protected-access  # the main loop's, to see the raw codes
        assert callback is not None
        with mock.patch.object(screen, "_callback", wraps=callback) as main_loop:
            for attached in (watcher, operator):
                attached_callback = attached._callback  # pylint: disable=protected-access
                assert attached_callback is not None
                attached_callback(["a", ("mouse press", 1, 2, 1), "f5"], [97, 27])

        self.assertEqual(
            [mock.call(["a", ("mouse press", 1, 2, 1), "f5"], [97, 27])],
            main_loop.call_args_list,
        )

    def test_a_read_only_screen_resizes(self) -> None:
        """Its resize is passed, also in one batch with a key, and a batch of only dropped input calls nothing."""
        screen = multi.Screen()
        watcher = scripted(20, 5)
        screen.attach(scripted(40, 9))
        screen.attach(watcher, read_only=True)
        loop = self.started(screen)
        self.batches.clear()

        deliver(watcher, ["x", ("mouse press", 1, 0, 0)])
        self.assertEqual([], self.batches)
        watcher.size = (30, 6)
        with mock.patch.object(screen, "draw_screen", wraps=screen.draw_screen) as draw_screen:
            self.event_loop.alarm(0, lambda: deliver(watcher, ["x", "window resize", "y"]))
            self.event_loop.run_until_idle()

        self.assertEqual([["window resize"]], self.batches)
        self.assertEqual((30, 6), loop.screen_size)
        # the resize came with the batch: no frame of the old size was drawn before it
        self.assertEqual([(30, 6)], [call.args[0] for call in draw_screen.call_args_list])

    def test_a_read_only_websocket_page(self) -> None:
        """A key message is accepted and dropped, a resize resizes, and a mouse message is dropped by the page."""
        screen = multi.Screen()
        page = websocket.Screen(FakeTransport(), cols=40, rows=9)
        screen.attach(scripted(30, 6))
        screen.attach(page, read_only=True)
        loop = self.started(screen, handle_mouse=True)
        self.batches.clear()

        page.feed(test_websocket.mouse("mouse press", 1, 2, 1))
        self.assertEqual([], page._pending)  # pylint: disable=protected-access  # the page dropped the click itself
        page.feed(key_message("a"))
        self.event_loop.run_until_idle()
        self.assertEqual([], self.batches)

        page.feed(test_websocket.resize(20, 5))
        self.event_loop.run_until_idle()
        page.feed(key_message("b"))
        self.event_loop.run_until_idle()

        self.assertEqual([["window resize"]], self.batches)
        self.assertEqual((20, 5), loop.screen_size)

    def test_mouse_tracking_of_a_read_only_screen(self) -> None:
        """A read-only screen gets its mouse tracking switched off at the attach, and never on; the others get it."""
        screen = multi.Screen()
        before, operator = scripted(20, 5), scripted(20, 5)
        screen.attach(before, read_only=True)
        screen.attach(operator)
        self.started(screen, handle_mouse=True)
        after = scripted(20, 5)
        with (
            mock.patch.object(before, "set_mouse_tracking") as before_tracking,
            mock.patch.object(operator, "set_mouse_tracking") as operator_tracking,
            mock.patch.object(after, "set_mouse_tracking") as after_tracking,
        ):
            screen.attach(after, read_only=True)
            screen.set_mouse_tracking(True)

        before_tracking.assert_not_called()
        after_tracking.assert_called_once_with(False)
        operator_tracking.assert_called_once_with(True)

    def test_a_read_only_screen_that_tracked_the_mouse_before(self) -> None:
        """A screen that turns its earlier mouse tracking on again at each start has it off once attached read-only.

        This holds when it restarts on its own, and for a nested multi-screen attached read-only while stopped.
        """

        class Remembering(ScriptedScreen):
            """A scripted screen that keeps its mouse tracking across a stop, as the raw display does."""

            def __init__(self) -> None:
                super().__init__(size=(20, 5), inputs=None)
                self.tracking = False

            def set_mouse_tracking(self, enable: bool = True) -> None:
                self.tracking = enable

            def _start(self, *args: typing.Any, **kwargs: typing.Any) -> None:
                super()._start(*args, **kwargs)
                urwid.emit_signal(self, urwid.display.common.INPUT_DESCRIPTORS_CHANGED)

        for name, nested, started_first in (
            ("attached while started", False, True),
            ("attached while stopped", False, False),
            ("in a nested multi-screen attached while stopped", True, False),
        ):
            with self.subTest(name):
                screen = multi.Screen()
                screen.attach(scripted(20, 5))
                watcher = Remembering()
                watcher.set_mouse_tracking(True)
                attached: urwid.display.BaseScreen = watcher
                if nested:
                    attached = multi.Screen()
                    attached.attach(watcher)
                    attached.set_mouse_tracking(True)
                if started_first:
                    self.started(screen, handle_mouse=True)
                    screen.attach(attached, read_only=True)
                else:
                    screen.attach(attached, read_only=True)
                    self.started(screen, handle_mouse=True)
                self.assertFalse(watcher.tracking)
                if nested:
                    # the nested multi-screen keeps it off for the screens attached to it later
                    later = Remembering()
                    attached.attach(later)
                    self.assertFalse(later.tracking)
                    continue

                # a restart on its own, with the tracking it had before
                watcher.stop()
                watcher.tracking = True
                watcher.start()
                self.assertFalse(watcher.tracking)

    def test_read_only_ends_with_the_detach_and_goes_with_ignore_size(self) -> None:
        """A screen attached again without the flag gives input; with both flags it neither gives input nor sizes."""
        screen = multi.Screen()
        screen.attach(scripted(20, 5))
        both, again = scripted(10, 3), scripted(20, 5)
        screen.attach(both, read_only=True, ignore_size=True)
        screen.attach(again, read_only=True)
        screen.detach(again)
        screen.attach(again)
        loop = self.started(screen)
        self.batches.clear()

        deliver(both, ["a"])
        deliver(again, ["b"])

        self.assertEqual((20, 5), loop.screen_size)
        self.assertEqual([["b"]], self.batches)

    def test_a_nested_read_only_multi_screen(self) -> None:
        """All input of the screens of a multi-screen attached read-only is dropped at the outer one."""
        inner = multi.Screen()
        inner_screen = scripted(20, 5)
        inner.attach(inner_screen)
        outer = multi.Screen()
        outer.attach(scripted(20, 5))
        outer.attach(inner, read_only=True)
        self.started(outer)
        self.batches.clear()

        deliver(inner_screen, ["a", ("mouse press", 1, 0, 0)])

        self.assertEqual([], self.batches)

    def test_a_screen_attaches_once(self) -> None:
        """A screen attached anywhere, or an attach that would make a cycle, is refused.

        A detach frees the screen to attach elsewhere.
        """
        a, b, c, s = "outer", "middle", "inner", "screen"
        for name, setup, refused, message in (
            ("to the same multi-screen", [(a, s)], (a, s), "attached already"),
            ("to two multi-screens", [(a, s)], (b, s), "attached already"),
            ("to a nested one after the outer one", [(a, s), (a, b)], (b, s), "attached already"),
            ("to the outer one after a nested one", [(b, s), (a, b)], (a, s), "attached already"),
            ("a multi-screen to itself", [], (a, a), "cycle"),
            ("the outer one to a nested one", [(a, b)], (b, a), "cycle"),
            ("the outermost one two levels down", [(a, b), (b, c)], (c, a), "cycle"),
        ):
            with self.subTest(name):
                screens = {a: multi.Screen(), b: multi.Screen(), c: multi.Screen(), s: scripted(20, 5)}
                for holder, attached in setup:
                    typing.cast("multi.Screen", screens[holder]).attach(screens[attached])
                holder, attached = refused
                with self.assertRaisesRegex(ValueError, message):
                    typing.cast("multi.Screen", screens[holder]).attach(screens[attached])

        first, second = multi.Screen(), multi.Screen()
        screen = scripted(20, 5)
        first.attach(screen)
        first.detach(screen)
        second.attach(screen)
        self.assertEqual((screen,), second.screens)

    @unittest.skipUnless(sys.implementation.name == "cpython", "needs reference counting to free the multi-screen")
    def test_a_screen_of_a_freed_multi_screen_attaches_again(self) -> None:
        """A multi-screen that is freed without a detach leaves its screens free to attach elsewhere."""
        screen = scripted(20, 5)
        multi.Screen().attach(screen)

        other = multi.Screen()
        other.attach(screen)

        self.assertEqual((screen,), other.screens)

    def test_input_descriptors_changed_hooks_the_screen_again(self) -> None:
        """INPUT_DESCRIPTORS_CHANGED of an attached screen hooks it again, with a callback that still works."""
        screen = multi.Screen()
        attached = scripted(20, 5)
        screen.attach(attached)
        self.started(screen)
        before = attached._callback  # pylint: disable=protected-access

        urwid.emit_signal(attached, urwid.display.common.INPUT_DESCRIPTORS_CHANGED)
        self.batches.clear()
        deliver(attached, ["q"])

        self.assertIsNot(before, attached._callback)  # pylint: disable=protected-access
        self.assertEqual([["q"]], self.batches)

    def test_failing_screen(self) -> None:
        """A failing screen raises by default; a screen_failed() that detaches it lets the others go on."""
        for call in ("start", "draw", "erase", "stop"):
            with self.subTest(call, screen_failed="default"):
                screen = multi.Screen()
                screen.attach(Failing(size=(20, 5), fail=frozenset({call})))
                with self.assertRaisesRegex(OSError, f"{call} failed"):
                    screen.start()
                    screen.draw_screen((20, 5), urwid.SolidCanvas("x", 20, 5))
                    screen.erase_frame()
                    screen.stop()

            with self.subTest(call, screen_failed="detach"):
                screen = Tolerant()
                bad = Failing(size=(20, 5), fail=frozenset({call}))
                good = scripted(20, 5)
                screen.attach(bad)
                screen.attach(good)
                screen.start()
                screen.draw_screen((20, 5), urwid.SolidCanvas("x", 20, 5))
                screen.erase_frame()
                screen.stop()
                self.assertEqual([bad], [failed for failed, _exc in screen.failed])
                self.assertEqual((good,), screen.screens)
                self.assertTrue(good.canvases)
                self.assertFalse(good.started)
                self.assertEqual(1, bad.stops, "stopped once, never again by the detach")

        with self.subTest("several fail to stop"):
            screen = multi.Screen()
            for _ in range(2):
                screen.attach(Failing(size=(20, 5), fail=frozenset({"stop"})))
            screen.start()
            with self.assertRaises(ExceptionGroup) as raised:
                screen.stop()
            self.assertEqual(2, len(raised.exception.exceptions))
            self.assertEqual([1, 1], [typing.cast("Failing", attached).stops for attached in screen.screens])

        with self.subTest("attach while started"):
            screen = multi.Screen()
            screen.start()
            self.addCleanup(screen.stop)
            with self.assertRaisesRegex(OSError, "start failed"):
                screen.attach(Failing(size=(20, 5), fail=frozenset({"start"})))

    def test_refused_calls(self) -> None:
        """A screen without input hooks, an attach twice, an unknown detach and start arguments are refused."""
        screen = multi.Screen()
        attached = scripted(20, 5)
        screen.attach(attached)
        refused: list[tuple[str, type[Exception], Callable[[], object]]] = [
            ("no input hooks", TypeError, lambda: screen.attach(HtmlGenerator())),
            ("attached already", ValueError, lambda: screen.attach(attached)),
            ("not attached", ValueError, lambda: screen.detach(scripted(20, 5))),
            ("start arguments", TypeError, lambda: screen.start(alternate_buffer=False)),
        ]
        for name, error, call in refused:
            with self.subTest(name), self.assertRaises(error):
                call()
        self.assertEqual((attached,), screen.screens)
        with screen.start():
            self.assertTrue(attached.started, "a refused start leaves the next one free")

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting to free at once")
    def test_an_attached_screen_keeps_nothing_of_the_multi_screen_alive(self) -> None:
        """An attached screen, also while it is hooked, holds nothing strong to the multi-screen."""
        screen = multi.Screen()
        attached = scripted(20, 5)
        screen.attach(attached)
        screen.hook_event_loop(self.event_loop, lambda keys, raw: None)
        freed = weakref.ref(screen)

        del screen
        gc.collect()

        self.assertIsNone(freed())
        self.assertIsNotNone(attached._callback)  # pylint: disable=protected-access  # still hooked
