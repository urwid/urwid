from __future__ import annotations

import string
import typing
import unittest

import urwid
import urwid.testing
from tests.widgets.scrollable.util import FixedLines


class StripWithoutSetter(urwid.Widget):
    """One row of text that scrolls sideways, supporting the horizontal scroll protocol without set_hscrollpos.

    It records the size and position of every key and mouse event it gets, and scrolls on the horizontal wheel.
    """

    _sizing = frozenset((urwid.FLOW, urwid.BOX))

    def __init__(self, text: str, *, cursor: tuple[int, int] | None = None) -> None:
        super().__init__()
        self.text = text
        self.pos = 0
        self.cursor = cursor
        self.events: list[tuple[tuple[int, ...], str, int, int, int]] = []

    def selectable(self) -> bool:
        return True

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        return 1

    def render(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> urwid.Canvas:
        maxcol = size[0]
        pos = self.get_hscrollpos(size)
        canvas = urwid.CompositeCanvas(
            urwid.Text(self.text[pos : pos + maxcol].ljust(maxcol), wrap="clip").render((maxcol,))
        )
        if len(size) > 1:
            canvas.pad_trim_top_bottom(0, size[1] - 1)
        return canvas

    def keypress(self, size: tuple[int] | tuple[int, int], key: str) -> str | None:
        self.events.append((size, key, 0, 0, 0))
        return key

    def get_cursor_coords(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        return self.cursor

    def cols_max(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> int:
        return max(len(self.text), size[0])

    def hscroll_viewport(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> tuple[int, int]:
        return 0, size[0]

    def get_hscrollpos(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> int:
        return min(self.pos, max(0, len(self.text) - size[0]))

    def scroll_to(self, size: tuple[int] | tuple[int, int], position: int) -> None:
        self.pos = max(0, min(position, len(self.text) - size[0]))
        self._invalidate()

    def mouse_event(self, size, event, button, col, row, focus) -> bool:
        self.events.append((size, event, button, col, row))
        if event == "mouse press" and button in {urwid.MouseButton.WHEEL_LEFT, urwid.MouseButton.WHEEL_RIGHT}:
            step = 1 if button == urwid.MouseButton.WHEEL_RIGHT else -1
            self.scroll_to(size, self.get_hscrollpos(size) + step)
            return True
        return False


class StripFake(StripWithoutSetter):
    """A strip that can be scrolled to a position from the bar."""

    def set_hscrollpos(self, size: tuple[int] | tuple[int, int], position: int, focus: bool = False) -> None:
        self.scroll_to(size, position)


class TestHorizontalScrollBar(unittest.TestCase):
    """HorizontalScrollBar around a widget of the horizontal scroll protocol."""

    TEXT = "abcdefghijklmnopqrst"  # 20 columns

    def bar(self, **kwargs: typing.Any) -> tuple[urwid.HorizontalScrollBar, StripFake]:
        strip = kwargs.pop("strip", None) or StripFake(self.TEXT)
        return urwid.HorizontalScrollBar(strip, "#", ".", **kwargs), strip

    @staticmethod
    def text(widget: urwid.Widget, size: tuple[int, ...]) -> list[str]:
        return [line.decode() for line in widget.render(size).text]

    def test_visible_side_and_size(self) -> None:
        """The bar row is drawn by visible, on the chosen side, for box and flow sizes."""
        for side, visible, size, expected in (
            ("bottom", None, (10,), ["abcdefghij", "#####....."]),
            ("top", None, (10,), ["#####.....", "abcdefghij"]),
            ("bottom", None, (10, 3), ["abcdefghij", "          ", "#####....."]),
            ("top", None, (10, 3), ["#####.....", "abcdefghij", "          "]),
            ("bottom", None, (20,), ["abcdefghijklmnopqrst"]),
            ("bottom", True, (20,), ["abcdefghijklmnopqrst", "####################"]),
            ("bottom", False, (10,), ["abcdefghij"]),
            ("bottom", False, (10, 2), ["abcdefghij", "          "]),
        ):
            with self.subTest(side=side, visible=visible, size=size):
                bar, _strip = self.bar(side=side, visible=visible)
                self.assertEqual(expected, self.text(bar, size))
                if len(size) == 1:
                    self.assertEqual(len(expected), bar.rows(size))

    def test_small_sizes(self) -> None:
        """A size with no room for the bar gives the whole size to the widget; markers need 4 columns."""
        for size, expected in (
            ((0, 3), [b"", b"", b""]),
            ((10, 1), [b"abcdefghij"]),
            ((10, 0), []),
            ((1,), [b"a", b"#"]),
            ((3,), [b"abc", b"#.."]),
            ((4,), [b"abcd", b"<#.>"]),
        ):
            with self.subTest(size=size):
                bar, _strip = self.bar(end_markers=("<", ">"))
                self.assertEqual(expected, bar.render(size).text)

    def test_thumb_positions(self) -> None:
        """The thumb is at the start, in between and at the end, and touches an end only at that end."""
        bar, strip = self.bar()
        for pos, expected in (
            (0, "#####....."),
            (1, ".#####...."),
            (5, "..#####..."),
            (9, "....#####."),
            (10, ".....#####"),
        ):
            with self.subTest(pos=pos):
                strip.pos = pos
                strip._invalidate()
                self.assertEqual(expected, self.text(bar, (10,))[1])

    def test_short_tracks(self) -> None:
        """A short track keeps cells for the thumb to move in while content is hidden."""
        bar, strip = self.bar(strip=StripFake("abcde"), end_markers=("<", ">"))
        # 5 columns in a viewport of 4: a track of 2 cells, one position each
        self.assertEqual("<#.>", self.text(bar, (4,))[1])
        strip.set_hscrollpos((4,), 1)
        self.assertEqual("<.#>", self.text(bar, (4,))[1])
        # a track of 2 cells with more than one position to hide: only position 0 is at the start
        bar, strip = self.bar(end_markers=("<", ">"))
        for pos, expected in ((0, "<#.>"), (1, "<.#>"), (8, "<.#>"), (16, "<.#>")):
            with self.subTest(pos=pos):
                strip.set_hscrollpos((4,), pos)
                self.assertEqual(expected, self.text(bar, (4,))[1])

    def test_track_of_one_cell(self) -> None:
        """A press and a drag on a track of one cell set nothing; the wheel on the bar still steps."""
        bar, strip = self.bar()
        self.assertEqual(["a", "#"], self.text(bar, (1,)))
        for event in ("mouse press", "mouse drag", "mouse release"):
            self.assertTrue(bar.mouse_event((1,), event, 1, 0, 1, False))
            self.assertEqual(0, strip.pos)
        self.assertTrue(bar.mouse_event((1,), "mouse press", urwid.MouseButton.WHEEL_RIGHT, 0, 1, False))
        self.assertEqual(1, strip.pos)

    def test_marker_press_steps(self) -> None:
        """A marker press is a wheel step to the widget, with or without set_hscrollpos; its drag does nothing."""
        for strip_type in (StripFake, StripWithoutSetter):
            with self.subTest(strip=strip_type.__name__):
                strip = strip_type(self.TEXT)
                bar, _strip = self.bar(strip=strip, end_markers=("<", ">"))
                self.assertTrue(bar.mouse_event((10,), "mouse press", 1, 9, 1, False))
                self.assertEqual(((10,), "mouse press", urwid.MouseButton.WHEEL_RIGHT, 0, 0), strip.events[-1])
                self.assertTrue(bar.mouse_event((10,), "mouse drag", 1, 5, 1, False))
                self.assertTrue(bar.mouse_event((10,), "mouse release", 1, 5, 1, False))
                self.assertEqual(1, len(strip.events))

    def test_thumb_drag_and_track_jump(self) -> None:
        """A press on the thumb grabs it, a drag moves it, also over the widget's row; the trough jumps."""
        bar, strip = self.bar()
        self.assertTrue(bar.mouse_event((10,), "mouse press", 1, 2, 1, False))
        self.assertEqual(0, strip.pos)
        self.assertTrue(bar.mouse_event((10,), "mouse drag", 1, 4, 0, False))  # over the widget's row
        self.assertEqual("..#####...", self.text(bar, (10,))[1])
        self.assertTrue(bar.mouse_event((10,), "mouse release", 1, 4, 0, False))
        self.assertTrue(bar.mouse_event((10,), "mouse press", 1, 9, 1, False))
        self.assertEqual(".....#####", self.text(bar, (10,))[1])
        self.assertEqual([], strip.events)

    def test_thumb_press_without_setter(self) -> None:
        """Without set_hscrollpos a press on the thumb or the trough is not handled."""
        bar, strip = self.bar(strip=StripWithoutSetter(self.TEXT))
        self.assertFalse(bar.mouse_event((10,), "mouse press", 1, 2, 1, False))
        self.assertFalse(bar.mouse_event((10,), "mouse press", 1, 8, 1, False))
        self.assertEqual(0, strip.pos)

    def test_other_events_on_the_bar(self) -> None:
        """The horizontal wheel on the bar row goes to the widget's row nearest to the bar; others are not handled."""
        for side, size, bar_row, nearest in (
            ("bottom", (10, 4), 3, 2),
            ("top", (10, 4), 0, 0),
            ("bottom", (10,), 1, 0),
        ):
            with self.subTest(side=side, size=size):
                bar, strip = self.bar(side=side)
                self.assertTrue(bar.mouse_event(size, "mouse press", urwid.MouseButton.WHEEL_RIGHT, 3, bar_row, False))
                ow_size = (10, 3) if len(size) > 1 else size
                self.assertEqual((ow_size, "mouse press", urwid.MouseButton.WHEEL_RIGHT, 3, nearest), strip.events[-1])
                self.assertFalse(bar.mouse_event(size, "mouse press", 3, 3, bar_row, False))
                self.assertEqual(1, len(strip.events))

    def test_blank_cells_beside_the_viewport(self) -> None:
        """A press on the bar row outside the viewport is not handled, and the drag after it moves nothing."""

        class Inset(StripFake):
            """A strip whose scrolling part starts at column 2 and leaves the last column."""

            def hscroll_viewport(self, size, focus=False):
                return 2, size[0] - 3

        strip = Inset(self.TEXT)
        bar = urwid.HorizontalScrollBar(strip, "#", ".")
        strip.set_hscrollpos((10,), 5)
        self.assertEqual("  .##.... ", self.text(bar, (10,))[1])
        for col in (0, 1, 9):
            with self.subTest(col=col):
                self.assertFalse(bar.mouse_event((10,), "mouse press", 1, col, 1, False))
                self.assertTrue(bar.mouse_event((10,), "mouse drag", 1, 5, 1, False))
                self.assertTrue(bar.mouse_event((10,), "mouse release", 1, 5, 1, False))
                self.assertEqual(5, strip.pos)

    def test_events_reach_the_widget_below_a_top_bar(self) -> None:
        """Mouse events, keys and the cursor of the widget are moved past a bar on top, before any render."""
        strip = StripFake(self.TEXT, cursor=(3, 0))
        bar, _strip = self.bar(strip=strip, side="top")
        self.assertEqual((3, 1), bar.get_cursor_coords((10,)))
        self.assertEqual("x", bar.keypress((10, 3), "x"))
        self.assertEqual(((10, 2), "x", 0, 0, 0), strip.events[-1])
        bar.mouse_event((10, 3), "mouse press", 1, 4, 2, False)
        self.assertEqual(((10, 2), "mouse press", 1, 4, 1), strip.events[-1])

    def test_resize_without_render(self) -> None:
        """A click at a new size uses that size: content that fitted and no longer fits gets the bar, and back."""
        bar, strip = self.bar()
        self.assertEqual(1, len(bar.render((20,)).text))
        self.assertTrue(bar.mouse_event((10,), "mouse press", 1, 9, 1, False))
        self.assertEqual(10, strip.pos)
        self.assertEqual(2, len(bar.render((10,)).text))
        bar.mouse_event((20,), "mouse press", 1, 9, 1, False)
        self.assertEqual(10, strip.pos)  # no bar row at 20 columns: the press reached the widget's row 1

    def test_attr_map_between(self) -> None:
        """An AttrMap between the bar and the widget is passed through for rendering, the mouse and the cursor."""
        strip = StripFake(self.TEXT, cursor=(2, 0))
        bar = urwid.HorizontalScrollBar(urwid.AttrMap(urwid.AttrMap(strip, "a"), "b"), "#", ".", side="top")
        self.assertEqual(["#####.....", "abcdefghij"], self.text(bar, (10,)))
        self.assertTrue(bar.mouse_event((10,), "mouse press", 1, 9, 0, False))
        self.assertEqual(10, strip.pos)
        self.assertEqual((2, 1), bar.get_cursor_coords((10,)))
        self.assertIs(strip, bar.scrolling_base_widget)

    def test_other_decorations_refused(self) -> None:
        """A decoration that changes the size or the columns is refused, also when assigned later."""
        strip = StripFake(self.TEXT)
        with self.assertRaisesRegex(TypeError, "Padding"):
            urwid.HorizontalScrollBar(urwid.Padding(strip, left=1))
        with self.assertRaisesRegex(TypeError, "Not a horizontally scrollable"):
            urwid.HorizontalScrollBar(urwid.Text("a"))
        bar = urwid.HorizontalScrollBar(strip)
        with self.assertRaisesRegex(TypeError, "LineBox"):
            bar.original_widget = urwid.LineBox(strip)
        self.assertIs(strip, bar.original_widget)

    def test_side_validated(self) -> None:
        """The side is "top" or "bottom", and the end markers a pair."""
        with self.assertRaises(ValueError):
            self.bar(side="left")
        with self.assertRaises(ValueError):
            self.bar(end_markers=("<",))


class TestScrollBarAroundHorizontalScrollBar(unittest.TestCase):
    """ScrollBar around a HorizontalScrollBar around a Scrollable: both axes, with a blank corner cell."""

    SIZE = (12, 6)

    @staticmethod
    def lines(count: int, width: int) -> list[str]:
        return [f"{index:02}" + string.ascii_lowercase[: width - 2] for index in range(count)]

    def bars(
        self,
        count: int = 12,
        width: int = 20,
        *,
        side: typing.Literal["top", "bottom"] = "bottom",
        **options: typing.Any,
    ) -> tuple[urwid.ScrollBar, urwid.Scrollable]:
        scrollable = urwid.Scrollable(FixedLines(*self.lines(count, width)))
        bars = urwid.ScrollBar(urwid.HorizontalScrollBar(scrollable, "#", ".", side=side), "|", " ", **options)
        return bars, scrollable

    def test_corner_and_end_of_the_rows(self) -> None:
        """The track spans the scrolled rows only, and at the last row the thumb ends beside it."""
        content = [f"{index:02}abcdefghi" for index in range(12)]
        for side, start, end in (
            (
                "bottom",
                [*(row + mark for row, mark in zip(content[:5], "||   ", strict=True)), "######..... "],
                [*(row + mark for row, mark in zip(content[7:], "   ||", strict=True)), "######..... "],
            ),
            (
                "top",
                ["######..... ", *(row + mark for row, mark in zip(content[:5], "||   ", strict=True))],
                ["######..... ", *(row + mark for row, mark in zip(content[7:], "   ||", strict=True))],
            ),
        ):
            with self.subTest(side=side):
                bars, scrollable = self.bars(side=side)
                self.assertEqual(tuple(start), bars.render(self.SIZE, True).decoded_text)
                self.assertIsNone(bars.keypress(self.SIZE, "end"))
                self.assertEqual(tuple(end), bars.render(self.SIZE, True).decoded_text)
                self.assertEqual(7, scrollable.get_scrollpos())

    def test_drag_and_wheel_reach_the_last_row(self) -> None:
        """A thumb drag to the last row of the bar column and the wheel both stop at the last row, not before it.

        With the horizontal bar at the bottom, the drag ends on the corner cell.
        """
        for side, first in (("bottom", 0), ("top", 1)):
            with self.subTest(side=side):
                bars, scrollable = self.bars(side=side)
                bars.render(self.SIZE, True)
                self.assertTrue(bars.mouse_event(self.SIZE, "mouse press", 1, 11, first, True))
                self.assertTrue(bars.mouse_event(self.SIZE, "mouse drag", 1, 11, 5, True))
                self.assertTrue(bars.mouse_event(self.SIZE, "mouse release", 1, 11, 5, True))
                self.assertEqual(7, scrollable.get_scrollpos())
                for col in (3, 11):
                    scrollable.set_scrollpos(0)
                    for _ in range(10):
                        bars.mouse_event(self.SIZE, "mouse press", urwid.MouseButton.WHEEL_DOWN, col, first, True)
                    self.assertEqual(7, scrollable.get_scrollpos())

    def test_wheel_without_the_vertical_bar(self) -> None:
        """With visible=False the wheel still stops at the last row the horizontal bar leaves room for."""
        bars, scrollable = self.bars(visible=False)
        self.assertEqual(("00abcdefghij", "#######....."), bars.render(self.SIZE, True).decoded_text[::5])
        for _ in range(10):
            bars.mouse_event(self.SIZE, "mouse press", urwid.MouseButton.WHEEL_DOWN, 3, 0, True)
        self.assertEqual(7, scrollable.get_scrollpos())

    def test_corner_press(self) -> None:
        """A press on the corner is not handled, and the drag and release after it do nothing."""
        for side, corner in (("bottom", 5), ("top", 0)):
            with self.subTest(side=side):
                bars, scrollable = self.bars(side=side)
                bars.render(self.SIZE, True)
                self.assertFalse(bars.mouse_event(self.SIZE, "mouse press", 1, 11, corner, True))
                self.assertTrue(bars.mouse_event(self.SIZE, "mouse drag", 1, 11, 3, True))
                self.assertTrue(bars.mouse_event(self.SIZE, "mouse release", 1, 11, 3, True))
                self.assertEqual(0, scrollable.get_scrollpos())

    def test_each_bar_needs_the_room_the_other_leaves(self) -> None:
        """With visible=None, each bar is drawn when the other bar's row or column makes the content overflow."""
        for count, width, expected in (
            (5, 20, [*(f"{index:02}abcdefghij" for index in range(5)), "#######....."]),
            (6, 20, [*(f"{index:02}abcdefghi" + mark for index, mark in enumerate("|||| ")), "######..... "]),
            (12, 12, [*(f"{index:02}abcdefghi" + mark for index, mark in enumerate("||   ")), "##########. "]),
            (5, 12, [*(f"{index:02}abcdefghij" for index in range(5)), " " * 12]),
        ):
            with self.subTest(count=count, width=width):
                bars, _scrollable = self.bars(count, width)
                self.assertEqual(tuple(expected), bars.render(self.SIZE).decoded_text)

    def test_end_markers_beside_the_rows_through_attr_map(self) -> None:
        """End markers sit beside the scrolled rows, also with an AttrMap between the two bars."""
        scrollable = urwid.Scrollable(FixedLines(*self.lines(12, 20)))
        bars = urwid.ScrollBar(
            urwid.AttrMap(urwid.HorizontalScrollBar(scrollable, "#", "."), "body"),
            "|",
            " ",
            end_markers=("^", "v"),
        )
        self.assertEqual(
            (
                "00abcdefghi^",
                "01abcdefghi|",
                "02abcdefghi ",
                "03abcdefghi ",
                "04abcdefghiv",
                "######..... ",
            ),
            bars.render(self.SIZE).decoded_text,
        )
        self.assertTrue(bars.mouse_event(self.SIZE, "mouse press", 1, 11, 4, True))
        self.assertEqual(1, scrollable.get_scrollpos())
