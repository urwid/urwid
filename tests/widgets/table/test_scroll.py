"""Tests of Table, TableRow and TableLayout."""

from __future__ import annotations

import typing
import unittest
from unittest import mock

import urwid
from tests.util import SelectableText
from tests.widgets.table.util import Column
from urwid.testing import (
    click,
    press,
    render_text,
)


class TableScrollTest(unittest.TestCase):
    """Tests of columns that scroll sideways with overflow="scroll"."""

    @staticmethod
    def make(**kwargs: typing.Any) -> urwid.Table:
        """Return a table of five 4-column labels and two rows of text, 24 columns wide."""
        columns = [Column(f"Col{index}") for index in range(5)]
        return urwid.Table(columns, [[f"a{row}{index}" for index in range(5)] for row in range(2)], **kwargs)

    def test_hide_or_scroll(self) -> None:
        """A narrow table shrinks columns by default; "scroll" keeps them and marks the edge with hidden columns."""
        self.assertEqual(["C C C Co Co", "a a a a0 a0", "a a a a1 a1"], render_text(self.make(), (11, 3)))
        table = self.make(overflow="scroll")
        self.assertEqual("scroll", table.overflow)
        self.assertEqual(["Col0 Col1 >", "a00  a01  >", "a10  a11  >"], render_text(table, (11, 3)))
        self.assertEqual(render_text(self.make(), (30, 3)), render_text(table, (30, 3)))
        self.assertEqual(3, table.rows((11,)))
        self.assertEqual((24, 3), table.pack(()))

    def test_keys_scroll_by_column(self) -> None:
        """Left and right scroll by a column; an edge with nothing hidden gives its marker column to the columns."""
        table = self.make(overflow="scroll")
        size = (11, 3)
        headers = [render_text(table, size)[0]]
        self.assertEqual([], press(table, size, "right"))
        headers.append(render_text(table, size)[0])
        self.assertEqual([], press(table, size, "right", "right"))
        headers.append(render_text(table, size)[0])
        self.assertEqual(["right"], press(table, size, "right"))
        self.assertEqual([], press(table, size, "left"))
        headers.append(render_text(table, size)[0])
        self.assertEqual([], press(table, size, "left", "left"))
        self.assertEqual(["left"], press(table, size, "left"))
        headers.append(render_text(table, size)[0])
        self.assertEqual(["Col0 Col1 >", "<Col1 Col2>", "< Col3 Col4", "<Col2 Col3>", "Col0 Col1 >"], headers)

    def test_wide_column_scrolls_by_view(self) -> None:
        """A column wider than the view is scrolled through by the width of the view, not skipped."""
        table = urwid.Table([Column("A" * 20), Column("B")], [["a", "b"]], overflow="scroll", header=True)
        size = (8, 2)
        seen = [render_text(table, size)[0]]
        # capped, so that a step that stops moving fails the test instead of hanging it
        for _step in range(10):
            if press(table, size, "right"):
                break
            seen.append(render_text(table, size)[0])
        self.assertEqual(["AAAAAAA>", "<AAAAAA>", "<AAAAAA>", "<AAAAA B"], seen)
        self.assertEqual([], press(table, size, "left"))
        self.assertEqual("<AAAAAA>", render_text(table, size)[0])

    def test_marker_click_and_wheel(self) -> None:
        """Button 1 on a marker and the horizontal wheel scroll; another button on a marker is not handled."""
        table = self.make(overflow="scroll")
        size = (11, 3)
        self.assertFalse(click(table, size, 10, 1, button=urwid.MouseButton.RIGHT))
        self.assertTrue(click(table, size, 10, 1))
        self.assertEqual("<Col1 Col2>", render_text(table, size)[0])
        self.assertTrue(click(table, size, 0, 2))
        self.assertEqual("Col0 Col1 >", render_text(table, size)[0])
        self.assertTrue(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_RIGHT))
        self.assertEqual("<Col1 Col2>", render_text(table, size)[0])
        self.assertTrue(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_LEFT))
        self.assertFalse(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_LEFT))

    def test_shift_wheel_scrolls_sideways(self) -> None:
        """The vertical wheel with shift scrolls the columns as the horizontal wheel does; other modifiers do not."""
        table = self.make(overflow="scroll")
        size = (11, 3)
        self.assertTrue(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_DOWN, event="shift mouse press"))
        self.assertEqual("<Col1 Col2>", render_text(table, size)[0])
        self.assertTrue(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_UP, event="shift mouse press"))
        self.assertEqual("Col0 Col1 >", render_text(table, size)[0])
        self.assertFalse(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_UP, event="shift mouse press"))
        click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_DOWN, event="ctrl mouse press")
        self.assertEqual("Col0 Col1 >", render_text(table, size)[0])

    def test_shift_wheel_without_scrolling_columns(self) -> None:
        """Without columns to scroll, the vertical wheel with shift goes to the rows as before."""
        for overflow, width in (("scroll", 30), ("hide", 11)):
            with self.subTest(overflow=overflow):
                table = self.make(overflow=overflow)
                size = (width, 3)
                before = render_text(table, size)
                with mock.patch.object(urwid.ListBox, "mouse_event", return_value=True) as body_event:
                    self.assertTrue(
                        click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_DOWN, event="shift mouse press")
                    )
                body_event.assert_called_once()
                self.assertEqual(before, render_text(table, size))

    def test_overflow_wheel_step(self) -> None:
        """A notch of the wheel scrolls by overflow_wheel_step columns, and stops at the last column."""
        table = self.make(overflow="scroll", overflow_wheel_step=2)
        size = (11, 3)
        self.assertTrue(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_RIGHT))
        self.assertEqual("<Col2 Col3>", render_text(table, size)[0])
        self.assertTrue(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_DOWN, event="shift mouse press"))
        self.assertEqual("< Col3 Col4", render_text(table, size)[0])
        self.assertFalse(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_RIGHT))
        self.assertTrue(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_LEFT))
        self.assertEqual("<Col1 Col2>", render_text(table, size)[0])
        self.assertTrue(click(table, size, 10, 1))  # a marker press still scrolls by one column
        self.assertEqual("<Col2 Col3>", render_text(table, size)[0])

    def test_overflow_wheel_step_below_one(self) -> None:
        """A wheel step below 1 is rejected."""
        with self.assertRaises(ValueError):
            self.make(overflow_wheel_step=0)

    def test_focused_cell_scrolled_into_view(self) -> None:
        """Moving to a selectable cell scrolls to it; the columns may then scroll away from it until it moves."""
        columns = [Column(f"C{index}", width=4) for index in range(5)]
        table = urwid.Table(columns, [[SelectableText(f"s{index}") for index in range(5)]], overflow="scroll")
        size = (11, 2)
        self.assertEqual("C0   C1   >", render_text(table, size)[0])
        table.focus.focus_position = 4
        self.assertEqual("< C3   C4  ", render_text(table, size)[0])
        table.focus.focus_position = 2
        self.assertEqual("<C2   C3  >", render_text(table, size)[0])
        self.assertTrue(click(table, size, 5, 1, button=urwid.MouseButton.WHEEL_RIGHT))
        self.assertEqual("< C3   C4  ", render_text(table, size)[0])
        # a second render keeps the view: the focused cell is scrolled into view only when it changes
        self.assertEqual("< C3   C4  ", render_text(table, size)[0])
        self.assertEqual([], press(table, size, "right"))
        self.assertEqual(3, table.focus.focus_position)
        self.assertEqual("< C3   C4  ", render_text(table, size)[0])

    def test_focused_cell_back_in_view_after_fitting(self) -> None:
        """A width that fits the columns, or the "hide" mode, forgets the scroll, and the focus is shown again."""
        columns = [Column(f"C{index}", width=4) for index in range(5)]
        table = urwid.Table(columns, [[SelectableText(f"s{index}") for index in range(5)]], overflow="scroll")
        size = (11, 2)
        table.focus.focus_position = 4
        self.assertEqual("< C3   C4  ", render_text(table, size)[0])
        render_text(table, (40, 2))
        self.assertEqual("< C3   C4  ", render_text(table, size)[0])
        table.overflow = "hide"
        render_text(table, size)
        table.overflow = "scroll"
        self.assertEqual("< C3   C4  ", render_text(table, size)[0])

    def test_header_focus_after_columns_hidden(self) -> None:
        """The header takes the focus on the first label shown when the columns shrank past the scroll offset."""
        table = urwid.Table(
            [Column(f"Col{index}") for index in range(8)],
            [[f"a{index}" for index in range(8)]],
            overflow="scroll",
            sortable=True,
        )
        size = (11, 2)
        press(table, size, *["right"] * 7)
        render_text(table, size)
        table.layout.column_order = [0, 1, 2]
        self.assertEqual([], press(table, size, "up"))
        self.assertEqual(1, table.header_column)
        self.assertEqual("< Col1 Col2", render_text(table, size)[0])

    def test_marker_passes_other_events(self) -> None:
        """Over a marker, events other than a press of button 1 reach the rows, such as the vertical wheel."""
        table = urwid.Table(
            [Column(f"Col{index}") for index in range(5)],
            [[f"a{row}{index}" for index in range(5)] for row in range(20)],
            overflow="scroll",
            wheel="view",
        )
        size = (11, 4)
        self.assertEqual("Col0 Col1 >", render_text(table, size)[0])
        self.assertTrue(click(table, size, 10, 1, button=urwid.MouseButton.WHEEL_DOWN))
        self.assertEqual(["Col0 Col1 >", "a10  a11  >"], render_text(table, size)[:2])

    def test_scroll_into_view_cases(self) -> None:
        """A cell wider than the view shows from its first column; a span row or a cell of no width keeps the view."""
        columns = [Column("C0", width=3), Column("C1", width=0), Column("C2", width=14)]
        row = [SelectableText("x"), SelectableText("y"), SelectableText("z" * 14)]
        table = urwid.Table(columns, [row], overflow="scroll")
        size = (11, 3)
        table.focus.focus_position = 2
        self.assertEqual(["<C2       >", "<zzzzzzzzz>"], render_text(table, (11, 2)))
        table.body.append(table.layout.row(["span"], span=True))
        table.focus_position = 1
        self.assertEqual("<C2       >", render_text(table, size)[0])
        table.focus_position = 0
        table.focus.focus_position = 1
        self.assertEqual([], press(table, size, "left"))
        self.assertEqual("C0  C2    >", render_text(table, size)[0])

    def test_mouse_and_cursor_follow_the_view(self) -> None:
        """A click reaches the cell under it, and the cursor is placed in view or is None out of it."""
        columns = [Column(f"C{index}", width=4) for index in range(5)]
        table = urwid.Table(columns, [[urwid.Edit("", f"e{index}") for index in range(5)]], overflow="scroll")
        size = (11, 2)
        self.assertEqual((2, 1), table.get_cursor_coords(size))
        table.focus.focus_position = 4
        self.assertEqual("< C3   C4  ", render_text(table, size)[0])
        self.assertTrue(click(table, size, 2, 1))
        self.assertEqual(3, table.focus.focus_position)
        self.assertEqual((2, 1), table.get_cursor_coords(size))
        self.assertEqual((2, 1), table.render(size, focus=True).cursor)
        self.assertTrue(click(table, size, 0, 1))
        self.assertEqual("<C2   C3  >", render_text(table, size)[0])
        self.assertEqual(3, table.focus.focus_position)
        self.assertEqual((6, 1), table.get_cursor_coords(size))
        self.assertTrue(click(table, size, 0, 1))
        self.assertEqual("<C1   C2  >", render_text(table, size)[0])
        self.assertIsNone(table.get_cursor_coords(size))
        self.assertIsNone(table.render(size, focus=True).cursor)

    def test_header_focus(self) -> None:
        """The header of a sortable table takes the focus on the first label in view, and scrolls to its label."""
        table = self.make(overflow="scroll", sortable=True)
        size = (11, 3)
        press(table, size, "right", "right")
        self.assertEqual([], press(table, size, "up"))
        self.assertEqual(2, table.header_column)
        self.assertEqual((1, 0), table.get_cursor_coords(size))
        self.assertEqual([], press(table, size, "right", "right"))
        self.assertEqual("< Col3 Col4", render_text(table, size)[0])
        self.assertEqual(4, table.header_column)
        self.assertEqual(["right"], press(table, size, "right"))
        activated: list[int] = []
        urwid.connect_signal(table, "header activated", lambda _table, column: activated.append(column))
        self.assertFalse(click(table, size, 3, 0))
        self.assertEqual([3], activated)

    def test_scrollbar_keeps_its_place(self) -> None:
        """The scrollbar stays at its side while the header, the rows and the footer scroll."""
        cases: tuple[tuple[typing.Literal["left", "right"], list[str]], ...] = (
            ("right", ["<Col1 Col2> ", "<a01  a02 >\u2588", "<a11  a12 > ", "<f1   f2  > "]),
            ("left", [" <Col1 Col2>", "\u2588<a01  a02 >", " <a11  a12 >", " <f1   f2  >"]),
        )
        for side, expected in cases:
            with self.subTest(side=side):
                table = urwid.Table(
                    [Column(f"Col{index}") for index in range(5)],
                    [[f"a{row}{index}" for index in range(5)] for row in range(4)],
                    footer=[f"f{index}" for index in range(5)],
                    overflow="scroll",
                    scrollbar=True,
                    scrollbar_side=side,
                )
                size = (12, 4)
                lead = 1 if side == "left" else 0
                self.assertTrue(click(table, size, lead + 10, 1))
                self.assertEqual(expected, render_text(table, size))
                click(table, size, lead + 3, 2)
                self.assertEqual(1, table.focus_position)

    def test_narrow_sizes(self) -> None:
        """A width with no room for the markers draws none, and a width of 0 draws nothing."""
        table = self.make(overflow="scroll")
        self.assertEqual(["", "", ""], render_text(table, (0, 3)))
        self.assertEqual(["C", "a", "a"], render_text(table, (1, 3)))
        self.assertEqual(["Co", "a0", "a1"], render_text(table, (2, 3)))
        self.assertEqual(["", ""], render_text(urwid.Table([Column("A" * 9)], overflow="scroll"), (0, 2)))

    def test_options(self) -> None:
        """The markers come from Table.Symbols or any strings, and both options are validated."""
        self.assertIs(urwid.Tabs.Symbols, urwid.Table.Symbols)
        self.assertIs(urwid.widget.tabs.TabsSymbols, urwid.Table.Symbols)
        symbols = (urwid.Table.Symbols.GUILLEMET_LEFT, urwid.Table.Symbols.GUILLEMET_RIGHT)
        table = self.make(overflow="scroll", overflow_markers=symbols)
        self.assertEqual(symbols, table.overflow_markers)
        press(table, (11, 3), "right")
        self.assertEqual("\u00abCol1 Col2\u00bb", render_text(table, (11, 3))[0])
        table.overflow_markers = None
        self.assertIsNone(table.overflow_markers)
        self.assertEqual("Col1 Col2 C", render_text(table, (11, 3))[0])
        table.overflow = "hide"
        self.assertEqual("C C C Co Co", render_text(table, (11, 3))[0])
        for value in ("clip", None):
            with self.subTest(overflow=value), self.assertRaises(ValueError):
                table.overflow = value  # type: ignore[assignment]
        for value in (("<",), "<>", ("<", "a\nb")):
            with self.subTest(overflow_markers=value), self.assertRaises(ValueError):
                table.overflow_markers = value  # type: ignore[assignment]
        with self.assertRaises(ValueError):
            self.make(overflow="wrap")

    def test_frozen_columns_stay(self) -> None:
        """Frozen columns stay at the left while the others scroll, with the left marker after them."""
        table = self.make(overflow="scroll", frozen_columns=1)
        self.assertEqual(1, table.frozen_columns)
        size = (16, 3)
        self.assertEqual(["Col0 Col1 Col2 >", "a00  a01  a02  >", "a10  a11  a12  >"], render_text(table, size))
        self.assertEqual([], press(table, size, "right"))
        self.assertEqual(["Col0 <Col2 Col3>", "a00  <a02  a03 >", "a10  <a12  a13 >"], render_text(table, size))
        self.assertEqual(["right"], press(table, size, "right", "right"))
        self.assertEqual(["Col0 < Col3 Col4", "a00  < a03  a04 ", "a10  < a13  a14 "], render_text(table, size))
        self.assertEqual(["left"], press(table, size, "left", "left", "left"))
        self.assertEqual("Col0 Col1 Col2 >", render_text(table, size)[0])
        # a press on the left marker scrolls, one on a frozen column does not
        self.assertTrue(click(table, size, 15, 1))
        self.assertEqual("Col0 <Col2 Col3>", render_text(table, size)[0])
        self.assertTrue(click(table, size, 5, 1))
        self.assertEqual("Col0 Col1 Col2 >", render_text(table, size)[0])
        click(table, size, 2, 2)
        self.assertEqual(1, table.focus_position)
        self.assertEqual("Col0 Col1 Col2 >", render_text(table, size)[0])

    def test_frozen_columns_without_effect(self) -> None:
        """Frozen columns change nothing with "hide", when they are every column, or when they leave no room."""
        # "hide" at a narrow width, a width that fits, a width the frozen column fills, every column frozen
        cases: tuple[tuple[typing.Literal["hide", "scroll"], tuple[int, int], int], ...] = (
            ("hide", (11, 3), 1),
            ("scroll", (30, 3), 1),
            ("scroll", (5, 3), 1),
            ("scroll", (11, 3), 5),
        )
        for overflow, size, frozen in cases:
            with self.subTest(overflow=overflow, size=size, frozen=frozen):
                table = self.make(overflow=overflow, frozen_columns=frozen)
                expected = self.make(overflow=overflow)
                self.assertEqual(render_text(expected, size), render_text(table, size))
                self.assertEqual(press(expected, size, "right"), press(table, size, "right"))
                self.assertEqual(render_text(expected, size), render_text(table, size))

    def test_frozen_cell_scrolls_nothing(self) -> None:
        """Focus on a selectable cell of a frozen column keeps the scroll, and focus on another scrolls to it."""
        columns = [Column(f"C{index}", width=4) for index in range(5)]
        table = urwid.Table(
            columns,
            [[urwid.Edit("", f"s{index}") for index in range(5)]],
            overflow="scroll",
            frozen_columns=1,
        )
        size = (16, 2)
        table.focus.focus_position = 4
        self.assertEqual("C0   < C3   C4  ", render_text(table, size)[0])
        self.assertEqual((14, 1), table.get_cursor_coords(size))
        table.focus.focus_position = 0
        self.assertEqual("C0   < C3   C4  ", render_text(table, size)[0])
        self.assertEqual((2, 1), table.get_cursor_coords(size))
        table.focus.focus_position = 1
        self.assertEqual("C0   C1   C2   >", render_text(table, size)[0])

    def test_frozen_columns_scroll_protocol(self) -> None:
        """The scroll protocol and the horizontal bar cover only the columns right of the frozen ones."""
        for side, lead in (("right", 0), ("left", 1)):
            with self.subTest(side=side):
                table = self.make(
                    overflow="scroll",
                    overflow_markers=None,
                    frozen_columns=1,
                    scrollbar=True,
                    scrollbar_side=side,
                )
                size = (17, 3)
                self.assertEqual(19, table.cols_max(size))
                self.assertEqual((lead + 5, 11), table.hscroll_viewport(size))
                self.assertEqual(0, table.get_hscrollpos(size))
                table.set_hscrollpos(size, 6)
                self.assertEqual(5, table.get_hscrollpos(size))
                self.assertEqual("Col0 Col2 Col3 C", render_text(table, size)[0][lead : lead + 16])
                table.set_hscrollpos(size, 100)
                self.assertEqual(8, table.get_hscrollpos(size))
                table.set_hscrollpos(size, -3)
                self.assertEqual(0, table.get_hscrollpos(size))
        table = self.make(overflow="scroll", frozen_columns=1, overflow_scrollbar=True)
        size = (16, 4)
        self.assertEqual("     \u2588\u2588\u2588\u2588\u2588\u2588     ", render_text(table, size)[3])
        press(table, size, "right", "right")
        self.assertEqual(
            ["Col0 2 Col3 Col4", "          \u2588\u2588\u2588\u2588\u2588\u2588"], render_text(table, size)[::3]
        )

    def test_frozen_columns_header_wheel_and_width(self) -> None:
        """The header focus, the wheel and a width change keep the frozen column in place and the offset stored."""
        table = self.make(overflow="scroll", frozen_columns=1, sortable=True)
        size = (16, 3)
        self.assertEqual([], press(table, size, "up"))
        self.assertEqual((0, 0), table.get_cursor_coords(size))
        self.assertEqual([], press(table, size, "right", "right", "right"))
        self.assertEqual(3, table.header_column)
        self.assertEqual("Col0 <Col2 Col3>", render_text(table, size)[0])
        self.assertEqual((11, 0), table.get_cursor_coords(size))
        self.assertEqual([], press(table, size, "left", "left", "left"))
        self.assertEqual(0, table.header_column)
        self.assertEqual("Col0 <Col2 Col3>", render_text(table, size)[0])
        self.assertEqual((0, 0), table.get_cursor_coords(size))
        self.assertEqual([], press(table, size, "down"))
        self.assertTrue(click(table, size, 8, 1, button=urwid.MouseButton.WHEEL_RIGHT))
        self.assertEqual("Col0 < Col3 Col4", render_text(table, size)[0])
        # a width the frozen column fills scrolls every column, from the same offset
        self.assertEqual(["< Co>", "< a0>", "< a1>"], render_text(table, (5, 3)))
        self.assertEqual("Col0 < Col3 Col4", render_text(table, size)[0])
        self.assertTrue(click(table, size, 8, 1, button=urwid.MouseButton.WHEEL_LEFT))
        self.assertTrue(click(table, size, 8, 1, button=urwid.MouseButton.WHEEL_LEFT))
        self.assertFalse(click(table, size, 8, 1, button=urwid.MouseButton.WHEEL_LEFT))
        self.assertEqual("Col0 Col1 Col2 >", render_text(table, size)[0])

    def test_frozen_columns_set(self) -> None:
        """The frozen columns can be changed after construction; anything but an int >= 0 is rejected."""
        table = self.make(overflow="scroll")
        size = (16, 3)
        press(table, size, "right")
        self.assertEqual("<Col1 Col2 Col3>", render_text(table, size)[0])
        table.frozen_columns = 1
        self.assertEqual("Col0 Col1 Col2 >", render_text(table, size)[0])
        for value in (-1, True, 1.0, "1"):
            with self.subTest(value=value):
                with self.assertRaises(urwid.TableError):
                    table.frozen_columns = value
                with self.assertRaises(urwid.TableError):
                    self.make(frozen_columns=value)
        self.assertEqual(1, table.frozen_columns)


if __name__ == "__main__":
    unittest.main()
