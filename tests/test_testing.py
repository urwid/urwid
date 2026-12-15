from __future__ import annotations

import asyncio
import gc
import math
import socket
import sys
import threading
import time
import typing
import unittest
import warnings
import weakref

import urwid
import urwid.testing
from tests.util import external_loop
from urwid.display.common import INPUT_DESCRIPTORS_CHANGED
from urwid.util import set_temporary_encoding

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Hashable


class FocusText(urwid.Widget):
    """Flow widget showing whether it was rendered in focus."""

    _sizing = frozenset((urwid.Sizing.FLOW,))

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        return 1

    def render(self, size: tuple[int], focus: bool = False) -> urwid.Canvas:
        (maxcol,) = size
        return urwid.Text("on" if focus else "off").render((maxcol,))


class LyingFlow(urwid.Widget):
    """Flow widget whose rows() reports one row more than it renders."""

    _sizing = frozenset((urwid.Sizing.FLOW,))
    ignore_focus = True

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        return 2

    def render(self, size: tuple[int], focus: bool = False) -> urwid.Canvas:
        (maxcol,) = size
        return urwid.SolidCanvas("x", maxcol, 1)


class CursorOutside(urwid.Widget):
    """Widget of one sizing mode whose canvas has a cursor right of its last column."""

    def __init__(self, sizing: urwid.Sizing) -> None:
        super().__init__()
        self._sizing = frozenset((sizing,))

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        return 1

    def pack(self, size: tuple[()] | tuple[int] | tuple[int, int] = (), focus: bool = False) -> tuple[int, int]:
        return 2, 1

    def render(self, size: tuple[()] | tuple[int] | tuple[int, int], focus: bool = False) -> urwid.Canvas:
        cols = size[0] if size else 2
        rows = size[1] if len(size) == 2 else 1
        canvas = urwid.CompositeCanvas(urwid.SolidCanvas("x", cols, rows))
        canvas.cursor = (cols, 0)
        return canvas


class CursorMismatch(urwid.Widget):
    """Flow widget showing a cursor in focus that get_cursor_coords() does not report."""

    _sizing = frozenset((urwid.Sizing.FLOW,))

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        return 1

    def render(self, size: tuple[int], focus: bool = False) -> urwid.Canvas:
        (maxcol,) = size
        canvas = urwid.CompositeCanvas(urwid.SolidCanvas("x", maxcol, 1))
        if focus and maxcol:
            canvas.cursor = (0, 0)
        return canvas

    def get_cursor_coords(self, size: tuple[int]) -> tuple[int, int] | None:
        return None


class PackLiar(urwid.Widget):
    """Fixed widget whose pack(()) reports a wider size than it renders."""

    _sizing = frozenset((urwid.Sizing.FIXED,))

    def pack(self, size: tuple[()] = (), focus: bool = False) -> tuple[int, int]:
        return 3, 1

    def render(self, size: tuple[()], focus: bool = False) -> urwid.Canvas:
        return urwid.SolidCanvas("x", 2, 1)


class NoSizing(urwid.Widget):
    """Widget supporting no sizing mode."""

    _sizing = frozenset()


class NarrowWhenRowless(urwid.Widget):
    """Box widget rendering a canvas of no columns when it has no rows."""

    _sizing = frozenset((urwid.Sizing.BOX,))

    def render(self, size: tuple[int, int], focus: bool = False) -> urwid.Canvas:
        maxcol, maxrow = size
        return urwid.SolidCanvas("x", maxcol if maxrow else 0, maxrow)


class KeyTranslator(urwid.Widget):
    """Widget handling ``"a"``, translating ``"x"`` to ``"y"`` and returning every other key."""

    _selectable = True
    _sizing = frozenset((urwid.Sizing.FLOW,))

    def keypress(self, size: tuple[int], key: str) -> str | None:
        if key == "a":
            return None
        if key == "x":
            return "y"
        return key


class MouseRecorder(urwid.Widget):
    """Widget recording the arguments of each mouse event and returning a scripted value."""

    _sizing = frozenset((urwid.Sizing.FLOW,))

    def __init__(self, result: bool | None) -> None:
        super().__init__()
        self.result = result
        self.events: list[tuple[typing.Any, ...]] = []

    def mouse_event(
        self,
        size: tuple[int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        self.events.append((size, event, button, col, row, focus))
        return self.result


class RenderTextTest(unittest.TestCase):
    def test_focus(self) -> None:
        for focus, expected in ((False, ["off "]), (True, ["on  "])):
            with self.subTest(focus=focus):
                self.assertEqual(expected, urwid.testing.render_text(FocusText(), (4,), focus=focus))

    def test_strip(self) -> None:
        widget = urwid.Text("ab cd")
        self.assertEqual(["ab ", "cd "], urwid.testing.render_text(widget, (3,)))
        self.assertEqual(["ab", "cd"], urwid.testing.render_text(widget, (3,), strip=True))

    def test_box_and_fixed_sizes(self) -> None:
        self.assertEqual(["x", " "], urwid.testing.render_text(urwid.Filler(urwid.Text("x"), "top"), (1, 2)))
        self.assertEqual(["ab"], urwid.testing.render_text(urwid.Text("ab"), ()))

    def test_decodes_with_the_target_encoding(self) -> None:
        widget = urwid.Text("a\N{LATIN SMALL LETTER E WITH ACUTE}")
        for encoding, expected in (("utf-8", ["a\N{LATIN SMALL LETTER E WITH ACUTE} "]), ("ascii", ["a? "])):
            with self.subTest(encoding), set_temporary_encoding(encoding):
                urwid.CanvasCache.clear()
                self.assertEqual(expected, urwid.testing.render_text(widget, (3,)))


class RenderRunsTest(unittest.TestCase):
    def test_merges_runs_split_by_character_set(self) -> None:
        widget = urwid.Text("a\N{BOX DRAWINGS LIGHT HORIZONTAL}b")
        with set_temporary_encoding("ascii"):
            urwid.CanvasCache.clear()
            # The line-drawing character is drawn from the DEC special graphics set, in a run of its own.
            self.assertEqual(3, len(next(iter(widget.render((4,)).content()))))
            self.assertEqual([[(None, "aqb ")]], urwid.testing.render_runs(widget, (4,)))

    def test_keeps_distinct_attributes_apart(self) -> None:
        widget = urwid.Text([("a", "x"), ("a", "y"), ("b", "z")])
        self.assertEqual([[("a", "xy"), ("b", "z"), (None, "  ")]], urwid.testing.render_runs(widget, (5,)))

    def test_nested_attr_maps_give_a_layered_attribute(self) -> None:
        widget = urwid.AttrMap(urwid.AttrMap(urwid.Text("x"), "inner"), "outer")
        self.assertEqual(
            [[(urwid.LayeredAttr("inner", "outer"), "x")]],
            urwid.testing.render_runs(widget, (1,)),
        )

    def test_focus(self) -> None:
        widget = urwid.AttrMap(urwid.SelectableIcon("x"), "normal", "focused")
        self.assertEqual([[("normal", "x")]], urwid.testing.render_runs(widget, (1,)))
        self.assertEqual([[("focused", "x")]], urwid.testing.render_runs(widget, (1,), focus=True))

    def test_no_rows(self) -> None:
        self.assertEqual([], urwid.testing.render_runs(urwid.SolidFill(), (0, 0)))


class AttrsForTextTest(unittest.TestCase):
    """Tests for :func:`urwid.testing.attrs_for_text`."""

    def test_attributes_of_the_runs_holding_the_text(self) -> None:
        """Every run holding the text contributes its attribute, on any row."""
        widget = urwid.Pile([urwid.Text([("a", "ok"), ("b", "fail")]), urwid.Text(("c", "ok"))])
        self.assertEqual(frozenset({"a", "c"}), urwid.testing.attrs_for_text(widget, (6,), "ok"))
        self.assertEqual(frozenset({"b"}), urwid.testing.attrs_for_text(widget, (6,), "fail"))

    def test_text_across_two_attributes_is_not_found(self) -> None:
        """A text that spans two attributes is in no single run."""
        widget = urwid.Text([("a", "ok"), ("b", "fail")])
        self.assertEqual(frozenset(), urwid.testing.attrs_for_text(widget, (6,), "kf"))

    def test_text_in_runs_split_by_the_canvas(self) -> None:
        """Runs the canvas splits for a character set are merged before the search."""
        widget = urwid.Text(("a", "a\N{BOX DRAWINGS LIGHT HORIZONTAL}b"))
        with set_temporary_encoding("ascii"):
            urwid.CanvasCache.clear()
            self.assertEqual(frozenset({"a"}), urwid.testing.attrs_for_text(widget, (3,), "aqb"))

    def test_focus(self) -> None:
        """The runs are taken from the canvas rendered with *focus*."""
        widget = urwid.AttrMap(urwid.SelectableIcon("x"), "normal", "focused")
        self.assertEqual(frozenset({"focused"}), urwid.testing.attrs_for_text(widget, (1,), "x", focus=True))


class ResolveAttrTest(unittest.TestCase):
    palette: typing.ClassVar[list[tuple[Hashable, ...]]] = [
        ("x", "dark red", "light gray", "bold", "#f00", "#000"),
        ("over", "inherit", "dark blue"),
    ]

    def test_colors_select_the_palette_column(self) -> None:
        for colors, expected in (
            (1, urwid.AttrSpec("default,bold", "default", colors=1)),
            (16, urwid.AttrSpec("dark red", "light gray", colors=16)),
            (88, urwid.AttrSpec("#f00", "#000", colors=88)),
            (256, urwid.AttrSpec("#f00", "#000", colors=256)),
            (2**24, urwid.AttrSpec("#f00", "#000", colors=2**24)),
        ):
            with self.subTest(colors=colors):
                self.assertEqual(expected, urwid.testing.resolve_attr("x", self.palette, colors=colors))

    def test_layered_attribute(self) -> None:
        self.assertEqual(
            urwid.AttrSpec("dark red", "dark blue", colors=16),
            urwid.testing.resolve_attr(urwid.LayeredAttr("over", "x"), self.palette, colors=16),
        )

    def test_unknown_name_gives_default_colors(self) -> None:
        self.assertEqual(
            urwid.AttrSpec("default", "default", colors=16),
            urwid.testing.resolve_attr("missing", self.palette, colors=16),
        )

    def test_unsupported_colors(self) -> None:
        for function in (
            lambda: urwid.testing.resolve_attr("x", self.palette, colors=8),
            lambda: urwid.testing.resolve_runs([], self.palette, colors=8),
        ):
            with self.subTest(function), self.assertRaisesRegex(ValueError, "colors must be one of"):
                function()

    def test_resolve_runs_keeps_text_and_shape(self) -> None:
        runs = [[("x", "ab"), ("missing", "c")], [("x", "d")]]
        x = urwid.AttrSpec("dark red", "light gray", colors=16)
        default = urwid.AttrSpec("default", "default", colors=16)
        self.assertEqual(
            [[(x, "ab"), (default, "c")], [(x, "d")]],
            urwid.testing.resolve_runs(runs, self.palette, colors=16),
        )


class SizingCheckTest(unittest.TestCase):
    def test_consistent_widgets_pass(self) -> None:
        for widget in (
            urwid.SolidFill(),
            urwid.Filler(urwid.Text("x")),
            urwid.Filler(urwid.Edit("> ", "abc")),
            urwid.Edit("> ", "abc"),
            urwid.Text("ab cd"),
            urwid.Pile([urwid.Text("x"), urwid.Edit("> ")]),
            urwid.Columns([urwid.Text("x"), urwid.Edit("> ")]),
        ):
            with self.subTest(widget):
                urwid.testing.check_sizing(widget)

    def test_failures(self) -> None:
        for description, check, message in (
            (
                "rows() differs from the canvas",
                lambda: urwid.testing.check_flow_sizing(LyingFlow()),
                r"^LyingFlow\.render\(\(0,\), focus=False\): canvas rows expected 2, got 1$",
            ),
            (
                "flow cursor outside the canvas",
                lambda: urwid.testing.check_flow_sizing(CursorOutside(urwid.Sizing.FLOW)),
                r"^CursorOutside\.render\(\(0,\), focus=False\): cursor expected inside 0x1 canvas, got \(0, 0\)$",
            ),
            (
                "box cursor outside the canvas",
                lambda: urwid.testing.check_box_sizing(CursorOutside(urwid.Sizing.BOX)),
                r"^CursorOutside\.render\(\(80, 0\), focus=False\): cursor expected inside 80x0 canvas, got \(80, 0\)$",
            ),
            (
                "fixed cursor outside the canvas",
                lambda: urwid.testing.check_fixed_sizing(CursorOutside(urwid.Sizing.FIXED)),
                r"^CursorOutside\.render\(\(\), focus=False\): cursor expected inside 2x1 canvas, got \(2, 0\)$",
            ),
            (
                "pack(()) differs from the canvas",
                lambda: urwid.testing.check_fixed_sizing(PackLiar()),
                r"^PackLiar\.render\(\(\), focus=False\): canvas size expected \(3, 1\) from pack\(\(\)\), got \(2, 1\)$",
            ),
            (
                "empty sizing()",
                lambda: urwid.testing.check_sizing(NoSizing()),
                r"^NoSizing\.sizing\(\) is empty$",
            ),
            (
                "no columns at (cols, 0)",
                lambda: urwid.testing.check_box_sizing(NarrowWhenRowless()),
                r"^NarrowWhenRowless\.render\(\(80, 0\), focus=False\): canvas cols expected 80, got 0$",
            ),
        ):
            with self.subTest(description), self.assertRaisesRegex(AssertionError, message):
                check()

    def test_cursor_differs_from_get_cursor_coords(self) -> None:
        with self.assertRaisesRegex(
            AssertionError,
            r"^CursorMismatch\.render\(\(1,\), focus=True\): cursor expected None from get_cursor_coords, got \(0, 0\)$",
        ):
            urwid.testing.check_flow_sizing(CursorMismatch())

    def test_cached_canvases_do_not_answer_rows(self) -> None:
        """A canvas cached before the check, of the widget or of a wrapped child, does not hide a rows() mismatch."""
        for description, widget in (("widget", LyingFlow()), ("wrapped child", urwid.WidgetWrap(LyingFlow()))):
            with self.subTest(description):
                cached = [widget.render((width,), focus=focus) for width in (0, 1, 80) for focus in (False, True)]
                with self.assertRaisesRegex(AssertionError, "canvas rows expected 2, got 1"):
                    urwid.testing.check_flow_sizing(widget)
                del cached


class StaleFill(urwid.Widget):
    """Box widget that draws :attr:`char` but does not redraw when it is set."""

    _sizing = frozenset((urwid.Sizing.BOX,))

    def __init__(self, char: str = " ") -> None:
        super().__init__()
        self.char = char

    def render(self, size: tuple[int, int], focus: bool = False) -> urwid.Canvas:
        return urwid.SolidCanvas(self.char, *size)


class StaleRows(urwid.Widget):
    """Flow widget that draws :attr:`lines` rows but keeps answering rows() with its first value.

    The canvas cache keeps none of its canvases.
    """

    _sizing = frozenset((urwid.Sizing.FLOW,))
    no_cache: typing.ClassVar[list[str]] = ["render", "rows"]

    def __init__(self, lines: int = 1) -> None:
        super().__init__()
        self.lines = lines
        self._rows = lines

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        return self._rows

    def render(self, size: tuple[int], focus: bool = False) -> urwid.Canvas:
        return urwid.SolidCanvas("x", size[0], self.lines)


class RedrawCheckTest(unittest.TestCase):
    def test_redrawn_widgets_pass(self) -> None:
        text = urwid.Text("a")
        urwid.testing.check_redraw(urwid.Pile([text]), (3,), lambda: text.set_text("b"), ["b  "], cached=True)
        fill = urwid.testing.check_attribute_redraw(urwid.SolidFill, (2, 1), "fill_char", "y")
        self.assertEqual("y", fill.fill_char)
        self.assertIsNone(urwid.CanvasCache.fetch(fill, urwid.SolidFill, (2, 1), False))

    def test_cached_under_another_class_or_focus(self) -> None:
        """A canvas the cache keeps under the class that defines render(), or without focus, counts as cached."""

        class PileSubclass(urwid.Pile):
            pass

        class Wrapped(urwid.WidgetWrap[urwid.Pile]):
            def __init__(self, child: urwid.Widget) -> None:
                super().__init__(urwid.Pile([child]))

        for description, make, focus in (
            ("subclass that defines no render()", PileSubclass, False),
            ("WidgetWrap subclass", lambda child: Wrapped(child[0]), False),
            ("widget that ignores focus, rendered in focus", lambda child: child[0], True),
        ):
            with self.subTest(description):
                text = urwid.Text("a")
                urwid.testing.check_redraw(
                    make([text]), (3,), lambda text=text: text.set_text("b"), ["b  "], focus=focus, cached=True
                )

    def test_expected_given_as_one_string(self) -> None:
        text = urwid.Text("a")
        with self.assertRaisesRegex(TypeError, "^expected is the rows of the canvas, not one string: 'b  '$"):
            urwid.testing.check_redraw(text, (3,), lambda: text.set_text("b"), "b  ")  # type: ignore[arg-type]

    def test_failures(self) -> None:
        text = urwid.Text("a")
        for description, check, message in (
            (
                "not cached before the change",
                lambda: urwid.testing.check_redraw(StaleRows(), (2,), lambda: None, ["yy"], cached=True),
                r"^StaleRows canvas for size \(2,\) was not cached before the change$",
            ),
            (
                "still cached after the change",
                lambda: urwid.testing.check_redraw(text, (3,), lambda: None, ["b  "]),
                r"^Text canvas of 3x1 is still cached after the change$",
            ),
            (
                "expected rows already shown",
                lambda: urwid.testing.check_redraw(text, (3,), lambda: text.set_text("a"), ["a  "]),
                r"^Text showed \['a  '\] already before the change$",
            ),
            (
                "other rows after the change",
                lambda: urwid.testing.check_redraw(text, (3,), lambda: text.set_text("c"), ["b  "]),
                r"^Text drew \['c  '\] after the change, expected \['b  '\]$",
            ),
            (
                "value draws nothing new",
                lambda: urwid.testing.check_attribute_redraw(urwid.SolidFill, (2, 1), "fill_char", " "),
                r"^SolidFill\.fill_char = ' ' does not change what the widget draws$",
            ),
            (
                "not drawn again",
                lambda: urwid.testing.check_attribute_redraw(StaleFill, (2, 1), "char", "y"),
                r"^StaleFill\.char = 'y' draws \['  '\], a widget built with it draws \['yy'\]$",
            ),
            (
                "rows() not updated",
                lambda: urwid.testing.check_attribute_redraw(StaleRows, (2,), "lines", 2),
                r"^StaleRows\.lines = 2 gives 1 rows, a widget built with it gives 2$",
            ),
        ):
            with self.subTest(description), self.assertRaisesRegex(AssertionError, message):
                check()


class CollectAndCountAliveTest(unittest.TestCase):
    def test_counts_what_is_still_referenced(self) -> None:
        """Count an object that is still referenced, and not one that only the cyclic collector frees."""
        kept = urwid.Text("kept")
        cycled = urwid.Text("cycled")
        cycled.loop = cycled  # type: ignore[attr-defined]  # a reference cycle through the widget itself
        refs = [weakref.ref(kept), weakref.ref(cycled)]
        del cycled
        self.assertEqual(1, urwid.testing.collect_and_count_alive(refs))


class PressTest(unittest.TestCase):
    def test_returns_unhandled_keys_in_order(self) -> None:
        self.assertEqual(["b", "y"], urwid.testing.press(KeyTranslator(), (5,), "a", "b", "x"))

    def test_non_selectable_widget(self) -> None:
        self.assertEqual(["a", "enter"], urwid.testing.press(urwid.Text("x"), (5,), "a", "enter"))


class ClickTest(unittest.TestCase):
    def test_result(self) -> None:
        for result, expected in ((None, False), (False, False), (True, True)):
            with self.subTest(result=result):
                self.assertIs(expected, urwid.testing.click(MouseRecorder(result), (5,), 1, 0))

    def test_forwards_arguments(self) -> None:
        widget = MouseRecorder(True)
        urwid.testing.click(widget, (5,), 2, 3)
        urwid.testing.click(widget, (5,), 4, 0, button=3, event="mouse release", focus=False)
        self.assertEqual(
            [((5,), "mouse press", 1, 2, 3, True), ((5,), "mouse release", 3, 4, 0, False)],
            widget.events,
        )
        self.assertIs(int, type(widget.events[0][2]))


class ScriptedScreenTest(unittest.TestCase):
    def test_manual_draws_record_distinct_frames(self) -> None:
        screen = urwid.testing.ScriptedScreen(size=(6, 1))
        loop = urwid.MainLoop(urwid.Filler(urwid.Edit("> ")), screen=screen)
        with self.assertRaises(IndexError):
            _ = screen.last_text
        loop.draw_screen()
        loop.process_input(["a"])
        loop.draw_screen()
        loop.draw_screen()
        self.assertEqual([(">",), ("> a",)], [tuple(t.rstrip() for t in c.decoded_text) for c in screen.canvases])
        self.assertEqual(3, screen.draw_count)
        self.assertEqual(["> a   "], screen.last_text)

    def test_unchanged_screen_adds_no_frame(self) -> None:
        screen = urwid.testing.ScriptedScreen(size=(6, 1))
        loop = urwid.MainLoop(urwid.Filler(urwid.Edit("> ")), screen=screen)
        loop.draw_screen()
        loop.process_input(["f5"])
        loop.draw_screen()
        self.assertEqual(1, len(screen.canvases))
        self.assertEqual(2, screen.draw_count)

    def test_cursor_move_adds_a_frame(self) -> None:
        screen = urwid.testing.ScriptedScreen(size=(6, 1))
        loop = urwid.MainLoop(urwid.Filler(urwid.Edit("> ", "ab")), screen=screen)
        loop.draw_screen()
        loop.process_input(["left"])
        loop.draw_screen()
        first, second = screen.canvases
        self.assertEqual(first.decoded_text, second.decoded_text)
        self.assertEqual((4, 0), first.cursor)
        self.assertEqual((3, 0), second.cursor)

    def test_resize_adds_a_frame_without_rows(self) -> None:
        screen = urwid.testing.ScriptedScreen(size=(5, 0))
        loop = urwid.MainLoop(urwid.SolidFill(), screen=screen)
        loop.draw_screen()
        screen.size = (7, 0)
        loop.process_input(["window resize"])
        loop.screen_size = None
        loop.draw_screen()
        self.assertEqual([5, 7], [canvas.cols() for canvas in screen.canvases])

    def test_run(self) -> None:
        def make_loop() -> urwid.EventLoop:
            asyncio_loop = asyncio.new_event_loop()
            self.addCleanup(asyncio_loop.close)
            return urwid.AsyncioEventLoop(loop=asyncio_loop)

        draw_counts = {}
        for name, event_loop_factory in (("select", urwid.SelectEventLoop), ("asyncio", make_loop)):
            with self.subTest(name):
                screen = urwid.testing.ScriptedScreen(size=(6, 1), inputs=[["a", "b"], ["f5"], ["backspace"]])
                urwid.MainLoop(urwid.Filler(urwid.Edit("> ")), screen=screen, event_loop=event_loop_factory()).run()
                self.assertEqual(
                    [(">",), ("> ab",), ("> a",)],
                    [tuple(t.rstrip() for t in c.decoded_text) for c in screen.canvases],
                )
                self.assertFalse(screen.started)
                self.assertIsNone(screen._event_loop)
                self.assertIsNone(screen._feed_handle)
                draw_counts[name] = screen.draw_count
        # AsyncioEventLoop runs the idle callbacks after the start alarm as well, so it draws the first frame twice.
        self.assertLess(draw_counts["select"], draw_counts["asyncio"])

    def test_run_with_resize(self) -> None:
        screen = urwid.testing.ScriptedScreen(size=(5, 1), inputs=[["r"], ["window resize"]])

        def resize(key: str | tuple[str, int, int, int]) -> bool:
            screen.size = (3, 2)
            return True

        urwid.MainLoop(urwid.Filler(urwid.Text("ab cd")), screen=screen, unhandled_input=resize).run()
        self.assertEqual([["ab cd"], ["ab ", "cd "]], [list(canvas.decoded_text) for canvas in screen.canvases])

    def test_palette_through_main_loop(self) -> None:
        screen = urwid.testing.ScriptedScreen(size=(2, 1))
        loop = urwid.MainLoop(
            urwid.Filler(urwid.Text(("x", "hi"))),
            palette=[("x", "dark red", "default")],
            screen=screen,
        )
        loop.draw_screen()
        ((run,),) = urwid.testing.render_runs(urwid.Filler(urwid.Text(("x", "hi"))), (2, 1))
        self.assertEqual(urwid.AttrSpec("dark red", "default", colors=16), screen.resolve_attr(run[0], 0))

    def test_run_continues_after_the_input_hook_is_reset(self) -> None:
        """Resetting the input hook while a batch is pending cancels it, and the next draw schedules it again."""
        screen = urwid.testing.ScriptedScreen(size=(6, 1), inputs=[["f5"], ["a"]])

        def reset(key: str | tuple[str, int, int, int]) -> bool:
            loop.draw_screen()  # schedules the next batch
            urwid.emit_signal(screen, INPUT_DESCRIPTORS_CHANGED)
            return True

        loop = urwid.MainLoop(urwid.Filler(urwid.Edit("> ")), screen=screen, unhandled_input=reset)
        loop.run()
        self.assertEqual(["> a   "], screen.last_text)

    def test_batch_that_is_not_a_sequence_of_inputs_is_rejected(self) -> None:
        for batch in ("enter", b"ab", ("mouse press", 1, 0, 0), [1]):
            with self.subTest(batch), self.assertRaisesRegex(TypeError, "each input batch must be a sequence"):
                urwid.testing.ScriptedScreen(inputs=[["a"], batch])
        screen = urwid.testing.ScriptedScreen(inputs=[("a", ("mouse press", 1, 0, 0))])
        self.assertEqual(["a", ("mouse press", 1, 0, 0)], screen.get_input(False))

    def test_get_input(self) -> None:
        screen = urwid.testing.ScriptedScreen(inputs=[["a", ("mouse press", 1, 2, 3)], ["b"]])
        self.assertEqual(["a", ("mouse press", 1, 2, 3)], screen.get_input(False))
        self.assertEqual((["b"], []), screen.get_input(True))
        with self.assertRaises(urwid.ExitMainLoop):
            screen.get_input(True)

    def test_unscripted_screen_keeps_a_started_loop_running(self) -> None:
        """A loop started on ``inputs=None`` serves a thread's call and later alarms; the default screen ends it."""

        def start_worker(_loop: urwid.MainLoop, worker: threading.Thread | None) -> None:
            if worker is None:
                raise AssertionError("the alarm was set without its worker")
            worker.start()
            self.addCleanup(worker.join, 5)

        for inputs in (None, ()):
            with self.subTest(inputs=inputs):
                event_loop = urwid.testing.VirtualClockEventLoop()
                text = urwid.Text("")
                screen = urwid.testing.ScriptedScreen(size=(6, 1), inputs=inputs)
                loop = urwid.MainLoop(urwid.Filler(text), screen=screen, event_loop=event_loop)
                fired: list[tuple[str, float]] = []

                def show(label: str) -> None:
                    fired.append((label, event_loop.now))
                    text.set_text(label)

                with loop.start():
                    loop.set_alarm_in(1, lambda *_: show("first"))
                    loop.set_alarm_in(2, lambda *_: show("second"))
                    if inputs is None:
                        worker = threading.Thread(target=loop.call_from_thread, args=(show, "thread"))
                        # Alarms due at the same time fire in the order they were set, and this one is set after the
                        # first-draw alarm of start(), so the worker starts after that draw.
                        # The pause lets its call in before the clock jumps to the first alarm.
                        loop.set_alarm_in(0, start_worker, worker)
                        event_loop.run_until_idle(pause=1.0)
                        self.assertIsNone(screen._feed_handle)
                    else:
                        with self.assertRaises(urwid.ExitMainLoop):
                            event_loop.run_until_idle()
                if inputs is None:
                    self.assertEqual([("thread", 0), ("first", 1), ("second", 2)], fired)
                    self.assertEqual(
                        [("",), ("thread",), ("first",), ("second",)],
                        [tuple(t.rstrip() for t in c.decoded_text) for c in screen.canvases],
                    )
                    self.assertEqual(([], []), screen.get_input(True))
                else:
                    self.assertEqual([], fired)

    def test_unhook_cancels_the_pending_feed(self) -> None:
        event_loop = urwid.SelectEventLoop()
        fed: list[list[typing.Any]] = []
        screen = urwid.testing.ScriptedScreen(inputs=[["a"]])
        screen.hook_event_loop(event_loop, lambda keys, raw: fed.append(keys))
        screen.draw_screen((80, 24), urwid.SolidFill().render((80, 24)))
        self.assertEqual(1, len(event_loop._alarms))
        screen.unhook_event_loop(event_loop)
        self.assertEqual([], event_loop._alarms)
        self.assertEqual([], fed)


class VirtualClockEventLoopTest(unittest.TestCase):
    """Tests for :class:`urwid.testing.VirtualClockEventLoop`."""

    def setUp(self) -> None:
        """Create a loop and the list :meth:`record` appends to."""
        self.event_loop = urwid.testing.VirtualClockEventLoop()
        self.fired: list[tuple[str, float]] = []

    def record(self, name: str) -> Callable[[], None]:
        """Return a callback that appends *name* and the loop's time to :attr:`fired`."""
        return lambda: self.fired.append((name, self.event_loop.now))

    def socket_pair(self) -> tuple[socket.socket, socket.socket]:
        """Return a connected ``(reader, writer)`` pair, closed after the test."""
        reader, writer = socket.socketpair()
        self.addCleanup(reader.close)
        self.addCleanup(writer.close)
        return reader, writer

    def test_advance_fires_due_alarms_in_order_at_their_time(self) -> None:
        """Alarms fire in due order, ties in the order set, each at its due time; a removed one never fires."""
        self.event_loop.alarm(2, self.record("late"))
        self.event_loop.alarm(1, self.record("first"))
        self.event_loop.alarm(1, self.record("second"))
        self.event_loop.remove_alarm(self.event_loop.alarm(1.5, self.record("removed")))
        self.event_loop.alarm(3, self.record("after"))
        self.event_loop.advance(2)
        self.assertEqual([("first", 1), ("second", 1), ("late", 2)], self.fired)
        self.assertEqual(2, self.event_loop.now)
        self.event_loop.advance(0.5)
        self.assertEqual(2.5, self.event_loop.now)
        self.assertEqual(3, len(self.fired))
        self.event_loop.advance(0)
        self.assertEqual(3, len(self.fired))

    def test_alarm_set_by_an_alarm_fires_in_the_same_advance(self) -> None:
        """An alarm set by a firing alarm is due from the firing alarm's time."""

        def chain() -> None:
            self.fired.append(("chain", self.event_loop.now))
            self.event_loop.alarm(0.2, self.record("chained"))

        self.event_loop.alarm(1, chain)
        self.event_loop.advance(5)
        self.assertEqual([("chain", 1), ("chained", 1.2)], self.fired)
        self.assertEqual(5, self.event_loop.now)

    def test_negative_step_or_pause_is_rejected(self) -> None:
        """The clock never moves back, and a pause is a finite, non-negative real time."""
        calls: tuple[tuple[str, Callable[[], None], str], ...] = (
            ("advance", lambda: self.event_loop.advance(-1), "must not be negative"),
            ("negative pause", lambda: self.event_loop.run_until_idle(pause=-1), "must be finite and not negative"),
            ("nan pause", lambda: self.event_loop.run_until_idle(pause=math.nan), "must be finite and not negative"),
            ("inf pause", lambda: self.event_loop.run_until_idle(pause=math.inf), "must be finite and not negative"),
        )
        for name, call, message in calls:
            with self.subTest(name), self.assertRaisesRegex(ValueError, message):
                call()

    def test_exceptions_from_an_alarm_reach_the_caller(self) -> None:
        """``ExitMainLoop`` and any other exception raised by an alarm leave ``advance()``."""
        for exc in (urwid.ExitMainLoop, ZeroDivisionError):
            with self.subTest(exc.__name__):

                def fail(exc: type[BaseException] = exc) -> typing.NoReturn:
                    raise exc

                self.event_loop.alarm(1, fail)
                with self.assertRaises(exc):
                    self.event_loop.advance(1)

    def test_clock_stops_at_the_alarm_that_raised(self) -> None:
        """An exception leaves the clock at the failing alarm, and the next call goes on from there."""

        def fail() -> typing.NoReturn:
            raise ZeroDivisionError

        for name, args in (("advance", (5,)), ("run_until_idle", ())):
            with self.subTest(name):
                self.setUp()
                self.event_loop.alarm(1, fail)
                self.event_loop.alarm(2, self.record("next"))
                with self.assertRaises(ZeroDivisionError):
                    getattr(self.event_loop, name)(*args)
                self.assertEqual(1, self.event_loop.now)
                self.event_loop.advance(1)
                self.assertEqual([("next", 2)], self.fired)
                self.assertEqual(2, self.event_loop.now)

    def test_runs_cannot_be_nested(self) -> None:
        """A callback that starts any run of its own loop is refused, and the outer call goes on."""
        errors: list[str] = []

        def nest(call: Callable[[], None]) -> None:
            try:
                call()
            except RuntimeError as exc:
                errors.append(str(exc))

        def stop() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        self.event_loop.alarm(1, lambda: nest(lambda: self.event_loop.advance(1)))
        self.event_loop.alarm(2, lambda: nest(self.event_loop.run))
        self.event_loop.alarm(3, self.record("after"))
        self.event_loop.advance(3)
        self.event_loop.alarm(1, lambda: nest(lambda: self.event_loop.advance(0)))
        self.event_loop.alarm(2, stop)
        self.event_loop.run()
        self.event_loop.alarm(1, lambda: nest(self.event_loop.run_until_idle))
        self.event_loop.run_until_idle()
        self.assertEqual(["advance(), run() and run_until_idle() cannot be called while the loop runs"] * 4, errors)
        self.assertEqual([("after", 3)], self.fired)
        self.assertEqual(6, self.event_loop.now)

    def test_run_until_idle_fires_every_alarm_and_stops_at_the_last(self) -> None:
        """Alarms set by alarms fire too, idle runs after each, and an unreadable watched file is not waited for."""
        reader, _writer = self.socket_pair()
        self.event_loop.watch_file(reader.fileno(), self.record("read"))
        self.event_loop.enter_idle(self.record("idle"))

        def chain() -> None:
            self.fired.append(("chain", self.event_loop.now))
            self.event_loop.alarm(3600, self.record("chained"))

        self.event_loop.alarm(2, chain)
        self.event_loop.alarm(1, self.record("first"))
        self.event_loop.run_until_idle()
        expected = [("first", 1), ("idle", 1), ("chain", 2), ("idle", 2), ("chained", 3602), ("idle", 3602)]
        self.assertEqual(expected, self.fired)
        self.assertEqual(3602, self.event_loop.now)
        self.fired.clear()
        self.event_loop.run_until_idle()
        self.assertEqual([], self.fired)
        self.assertEqual(3602, self.event_loop.now)

    def test_run_until_idle_with_nothing_to_do(self) -> None:
        """A loop with no alarm and no watched file returns at once, where ``run()`` fails."""
        self.event_loop.run_until_idle()
        self.assertEqual(0, self.event_loop.now)

    def test_run_until_idle_gives_up_after_the_real_time_timeout(self) -> None:
        """Endless alarms end ``run_until_idle()`` with an error, and a pause does not outlast the timeout."""

        def rearm() -> None:
            self.event_loop.alarm(1, rearm)

        for pause in (0, 3600):
            with self.subTest(pause=pause):
                self.event_loop = urwid.testing.VirtualClockEventLoop(timeout=0.05)
                self.event_loop.alarm(1, rearm)
                with self.assertRaises(TimeoutError):
                    self.event_loop.run_until_idle(pause=pause)

    def test_run_until_idle_pause_lets_a_thread_answer_before_the_next_alarm(self) -> None:
        """With a pause, a file a thread makes readable is served before the clock jumps to the next alarm."""
        reader, writer = self.socket_pair()
        self.event_loop.watch_file(reader.fileno(), lambda: self.fired.append((reader.recv(1).decode(), 0)))
        self.event_loop.alarm(1, self.record("alarm"))
        # Without the pause the clock jumps to the alarm, and the loop returns, before the worker has sent.
        worker = threading.Timer(0.05, writer.send, args=(b"x",))
        worker.start()
        self.event_loop.run_until_idle(pause=0.5)
        worker.join(timeout=5)
        self.assertEqual([("x", 0), ("alarm", 1)], self.fired)

    def test_idle_runs_after_alarms(self) -> None:
        """The idle callbacks run after the alarms that fired, before the clock moves on."""
        self.event_loop.enter_idle(self.record("idle"))
        self.event_loop.alarm(1, self.record("alarm"))
        self.event_loop.advance(5)
        self.assertEqual([("alarm", 1), ("idle", 1)], self.fired)

    def test_readable_file_is_served_without_waiting(self) -> None:
        """A readable watched file is served on the way; an unreadable one is not waited for."""
        reader, writer = self.socket_pair()
        self.event_loop.watch_file(reader.fileno(), lambda: self.fired.append((reader.recv(1).decode(), 0)))
        self.event_loop.advance(1)
        self.assertEqual([], self.fired)
        writer.send(b"x")
        self.event_loop.advance(0)
        self.assertEqual([("x", 0)], self.fired)

    def test_run_jumps_to_the_alarm_that_exits(self) -> None:
        """``run()`` reaches an alarm an hour ahead without waiting for it."""

        def stop() -> typing.NoReturn:
            raise urwid.ExitMainLoop

        self.event_loop.alarm(3600, stop)
        self.event_loop.run()
        self.assertEqual(3600, self.event_loop.now)

    def test_run_with_nothing_to_wait_for(self) -> None:
        """``run()`` with no alarm and no watched file fails instead of hanging."""
        with self.assertRaisesRegex(RuntimeError, "would wait forever"):
            self.event_loop.run()

    def test_run_gives_up_after_the_real_time_timeout(self) -> None:
        """``run()`` fails after the real-time timeout, waiting for a file or firing endless alarms."""
        reader, _writer = self.socket_pair()

        def rearm() -> None:
            self.event_loop.alarm(1, rearm)

        starts: tuple[tuple[str, Callable[[], None]], ...] = (("idle file", lambda: None), ("endless alarms", rearm))
        for name, start in starts:
            with self.subTest(name):
                event_loop = self.event_loop = urwid.testing.VirtualClockEventLoop(timeout=0.05)
                event_loop.watch_file(reader.fileno(), self.record("read"))
                start()
                with self.assertRaises(TimeoutError):
                    event_loop.run()
                self.assertEqual([], self.fired)

    def test_advance_gives_up_after_the_real_time_timeout(self) -> None:
        """An alarm that re-arms itself at no delay ends ``advance()`` with an error, the clock left at that alarm."""
        event_loop = urwid.testing.VirtualClockEventLoop(timeout=0.05)

        def rearm() -> None:
            event_loop.alarm(0, rearm)

        event_loop.alarm(1, rearm)
        with self.assertRaises(TimeoutError):
            event_loop.advance(2)
        self.assertEqual(1, event_loop.now)

    def test_main_loop_alarms_draw_and_thread_calls(self) -> None:
        """A ``MainLoop`` alarm and a ``call_from_thread()`` call are drawn on the following idle."""
        text = urwid.Text("start")
        loop = external_loop(urwid.Filler(text), event_loop=self.event_loop)
        draw_screen = typing.cast("unittest.mock.Mock", loop.screen.draw_screen)

        def shown() -> str:
            _size, canvas = draw_screen.call_args.args
            rows: tuple[str, ...] = canvas.decoded_text
            return "".join(rows).strip()

        loop.set_alarm_in(10, lambda _loop, _data: text.set_text("alarm"))
        with loop.start():
            self.event_loop.advance(9)
            self.assertEqual("start", shown())
            self.event_loop.advance(1)
            self.assertEqual("alarm", shown())
            worker = threading.Thread(target=loop.call_from_thread, args=(text.set_text, "thread"))
            worker.start()
            worker.join(timeout=5)
            self.event_loop.advance(0)
            self.assertEqual("thread", shown())


class VirtualClockAsyncioLoopTest(unittest.TestCase):
    """Tests for :class:`urwid.testing.VirtualClockAsyncioLoop`."""

    def run_on(self, main: Callable[[], Coroutine[typing.Any, typing.Any, object]], **kwargs: float) -> object:
        """Run *main* on a new loop created with *kwargs*, and return its result.

        :param main: coroutine function to run.
        :param kwargs: arguments of the loop.
        """
        with asyncio.Runner(loop_factory=lambda: urwid.testing.VirtualClockAsyncioLoop(**kwargs)) as runner:
            return runner.run(main())

    def test_timers_fire_in_order_at_their_time_without_waiting(self) -> None:
        """Timers fire in due order, each at its due time; a cancelled one never fires; an hour passes at once."""
        fired: list[tuple[str, float]] = []

        async def main() -> float:
            loop = asyncio.get_running_loop()

            def record(name: str) -> None:
                fired.append((name, loop.time()))

            for delay, name in ((2, "late"), (1, "first"), (1, "second"), (3600, "hour")):
                loop.call_later(delay, record, name)
            loop.call_later(1.5, fired.append, ("cancelled", 0)).cancel()
            await asyncio.sleep(3600)
            return loop.time()

        started = time.monotonic()
        self.assertEqual(3600, self.run_on(main))
        self.assertLess(time.monotonic() - started, 1)
        # asyncio sets no order for timers due at the same time.
        self.assertEqual({("first", 1), ("second", 1)}, set(fired[:2]))
        self.assertEqual([("late", 2), ("hour", 3600)], fired[2:])

    def test_asyncio_timeout_runs_on_the_clock(self) -> None:
        """``asyncio.timeout()`` expires on the loop's clock."""

        async def main() -> float:
            with self.assertRaises(TimeoutError):
                async with asyncio.timeout(60):
                    await asyncio.Event().wait()
            return asyncio.get_running_loop().time()

        self.assertEqual(60, self.run_on(main))

    def test_waits_for_another_thread_with_no_timer(self) -> None:
        """With no timer scheduled, the loop waits in real time for a thread that hands it a result."""

        async def main() -> str:
            loop = asyncio.get_running_loop()
            future: asyncio.Future[str] = loop.create_future()
            worker = threading.Timer(0.05, loop.call_soon_threadsafe, args=(future.set_result, "answer"))
            worker.start()
            try:
                return await future
            finally:
                worker.join(timeout=5)

        self.assertEqual("answer", self.run_on(main))

    def answer_order(self, pause: float) -> list[str]:
        """Return in which order a timer due in 1 s and a thread answering after 0.05 s of real time arrive.

        :param pause: the loop's pause.
        """
        order: list[str] = []

        async def main() -> None:
            loop = asyncio.get_running_loop()
            done = loop.create_future()
            loop.call_later(1, order.append, "timer")
            worker = threading.Timer(0.05, loop.call_soon_threadsafe, args=(done.set_result, None))
            worker.start()
            try:
                await done
                order.append("thread")
                await asyncio.sleep(1)
            finally:
                worker.join(timeout=5)

        self.run_on(main, pause=pause)
        return order

    def test_pause_lets_a_thread_answer_before_the_next_timer(self) -> None:
        """With a pause, a thread's answer arrives before a timer due later on the clock; without it, after."""
        # A pause far longer than the thread needs, so a slow machine does not swap the order.
        for pause, expected in ((0.0, ["timer", "thread"]), (2.0, ["thread", "timer"])):
            with self.subTest(pause=pause):
                self.assertEqual(expected, self.answer_order(pause)[:2])

    def test_gives_up_after_the_real_time_timeout(self) -> None:
        """A run fails after its real-time timeout, waiting for a thread or firing endless timers."""

        async def wait_forever() -> None:
            await asyncio.Event().wait()

        async def endless_timers() -> None:
            loop = asyncio.get_running_loop()

            def rearm() -> None:
                loop.call_later(1, rearm)

            rearm()
            await asyncio.Event().wait()

        async def endless_callbacks() -> None:
            loop = asyncio.get_running_loop()

            def again() -> None:
                loop.call_soon(again)

            again()
            await asyncio.Event().wait()

        cases = (
            ("waiting", wait_forever),
            ("endless timers", endless_timers),
            ("endless callbacks", endless_callbacks),
        )
        for name, main in cases:
            with self.subTest(name), self.assertRaises(TimeoutError):
                self.run_on(main, timeout=0.05)

    def test_arguments_are_validated(self) -> None:
        """A timeout is a finite, positive real time, and a pause a finite, non-negative one."""
        cases: list[tuple[dict[str, float], str]] = [
            *(({"timeout": timeout}, "timeout must be finite and positive") for timeout in (0, -1, math.nan, math.inf)),
            *(({"pause": pause}, "pause must be finite and not negative") for pause in (-1, math.nan, math.inf)),
        ]
        for kwargs, message in cases:
            with self.subTest(**kwargs), self.assertRaisesRegex(ValueError, message):
                urwid.testing.VirtualClockAsyncioLoop(**kwargs)

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting")
    def test_refused_loop_is_closed(self) -> None:
        """A loop refused for its arguments is closed, so freeing it reports no ResourceWarning."""
        # Garbage earlier tests left in reference cycles is collected first: a socket one of them left would be
        # reported here otherwise.
        gc.collect()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            with self.assertRaises(ValueError):
                urwid.testing.VirtualClockAsyncioLoop(pause=-1)
            gc.collect()
        self.assertEqual([], [str(warning.message) for warning in caught if warning.category is ResourceWarning])

    def test_refused_nested_run_keeps_the_deadline(self) -> None:
        """A nested ``run_forever()`` is refused, and the running loop still gives up after its timeout."""
        results: list[BaseException] = []

        async def main() -> None:
            with self.assertRaises(RuntimeError):
                asyncio.get_running_loop().run_forever()
            await asyncio.Event().wait()

        def run() -> None:
            try:
                self.run_on(main, timeout=0.05)
            except TimeoutError as exc:
                results.append(exc)

        # A thread, so that a loop that lost its deadline fails the test instead of hanging it.
        runner = threading.Thread(target=run, daemon=True)
        runner.start()
        runner.join(timeout=5)
        self.assertFalse(runner.is_alive())
        self.assertEqual(1, len(results))

    def test_default_executor_shuts_down_on_close(self) -> None:
        """Closing the runner waits for the default executor's threads in real time, with no warning."""

        def work() -> str:
            time.sleep(0.05)
            return "done"

        async def main() -> str:
            return await asyncio.to_thread(work)

        with warnings.catch_warnings():
            warnings.simplefilter("error")
            self.assertEqual("done", self.run_on(main))

    def test_main_loop_alarm_and_thread_call(self) -> None:
        """A ``MainLoop`` alarm fires on the clock, and a ``call_from_thread()`` call wakes the loop; both are drawn."""
        text = urwid.Text("start")
        drawn: list[asyncio.Event] = []

        class RecordingScreen(urwid.testing.ScriptedScreen):
            """Scripted screen that signals once it drew the text the thread set."""

            def draw_screen(self, size: tuple[int, int], canvas: urwid.Canvas) -> None:
                super().draw_screen(size, canvas)
                if self.last_text == ["thread"]:
                    drawn[0].set()

        screen = RecordingScreen(size=(6, 1), inputs=None)

        async def main() -> None:
            drawn.append(asyncio.Event())
            loop = urwid.MainLoop(urwid.Filler(text), screen=screen, event_loop=urwid.AsyncioEventLoop())
            with loop.start():
                loop.set_alarm_in(10, lambda *_: text.set_text("alarm"))
                await asyncio.sleep(10)
                worker = threading.Thread(target=loop.call_from_thread, args=(text.set_text, "thread"))
                worker.start()
                worker.join(timeout=5)
                # No timer is pending, so the loop waits for the wake-up in real time; a sleep here would run on the
                # virtual clock and could end before the wake-up arrives.
                await drawn[0].wait()

        started = time.monotonic()
        self.run_on(main)
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual(["start ", "alarm ", "thread"], [frame.decoded_text[0] for frame in screen.canvases])
