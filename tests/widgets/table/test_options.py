"""Tests of Table, TableRow and TableLayout."""

from __future__ import annotations

import signal
import typing
import unittest

import urwid
from tests.util import SelectableText
from tests.widgets.table.util import Column
from urwid.testing import (
    click,
    press,
    render_runs,
    render_text,
)
from urwid.widget import table as table_module


class TableOptionsTest(unittest.TestCase):
    """Tests of the scrollbar and the rows spanning every column."""

    def test_wheel(self) -> None:
        """A notch moves the focus by default; in "view" mode it scrolls the rows under the header."""
        cases: tuple[tuple[typing.Literal["focus", "view"], list[str]], ...] = (
            ("focus", ["A  ", "0  ", "1  ", "2  "]),
            ("view", ["A  ", "1  ", "2  ", "3  "]),
        )
        for wheel, expected in cases:
            with self.subTest(wheel=wheel):
                table = urwid.Table([Column("A")], [[str(i)] for i in range(10)], wheel=wheel)
                self.assertEqual(wheel, table.wheel)
                render_text(table, (3, 4))
                self.assertTrue(table.mouse_event((3, 4), "mouse press", 5, 0, 1, focus=True))
                self.assertEqual(expected, render_text(table, (3, 4)))
        with self.assertRaises(ValueError):
            table.wheel = "page"  # type: ignore[assignment]

    def test_home_end(self) -> None:
        """Home and end focus the first or last row; in "selectable" mode the first or last selectable one."""
        cases: tuple[tuple[typing.Literal["any", "selectable"], str, int], ...] = (
            ("any", "home", 0),
            ("any", "end", 5),
            ("selectable", "home", 1),
            ("selectable", "end", 4),
        )
        for home_end, key, expected in cases:
            with self.subTest(home_end=home_end, key=key):
                table = urwid.Table([Column("A")], home_end=home_end)
                note = table.layout.row
                table.body.extend(
                    [note(["title"], selectable=False), ["a"], ["b"], ["c"], ["d"], note(["total"], selectable=False)]
                )
                self.assertEqual(home_end, table.home_end)
                table.focus_position = 2
                self.assertIsNone(table.keypress((9, 8), key))
                self.assertEqual(expected, table.focus_position)
        table.home_end = "any"
        self.assertEqual("any", table.home_end)
        with self.assertRaises(ValueError):
            table.home_end = "first"  # type: ignore[assignment]
        with self.assertRaises(ValueError):
            urwid.Table([Column("A")], home_end="first")  # type: ignore[arg-type]

    def test_scrollbar_natural_width(self) -> None:
        """The scrollbar column counts in the natural width, and the header is padded over it."""
        table = urwid.Table([Column("A"), Column("B")], [["a", "b"]] * 5, scrollbar=True)
        self.assertEqual(4, table.pack(())[0])
        lines = render_text(table, (6, 3))
        self.assertEqual("A B   ", lines[0])
        self.assertTrue(all(len(line) == 6 for line in lines))

    def test_scrollbar_only_when_needed(self) -> None:
        """With scrollbar=None the bar is drawn only once the rows do not fit."""
        table = urwid.Table([Column("A"), Column("B")], [["a", "b"]] * 2, scrollbar=None)
        self.assertEqual(["A B ", "a b ", "a b "], render_text(table, (4, 3)))
        table.body.extend([["c", "d"]] * 3)
        lines = render_text(table, (4, 3))
        self.assertIn("\u2588", "".join(line[-1] for line in lines[1:]))
        self.assertEqual("A B ", lines[0])

    def test_scrollbar_not_drawn_for_rows_that_fit_only_without_it(self) -> None:
        """With scrollbar=None, rows that fit the full width draw no bar, though the bar's column would wrap one.

        This holds in a box as tall as the flow rows, and at a flow size limited by ``max_rows``.
        """
        for max_rows, size in ((None, (10, 2)), (2, (10,))):
            with self.subTest(max_rows=max_rows):
                table = urwid.Table(
                    [Column("A", min_width=1), Column("B", width=(urwid.WHSettings.WEIGHT, 1))],
                    header=False,
                    scrollbar=None,
                    max_rows=max_rows,
                )
                table.body.extend(
                    [
                        urwid.TableRow(table.layout, (urwid.Text("title row"),), selectable=False, span=True),
                        urwid.TableRow(table.layout, (urwid.Text("a"), urwid.Text("12345678"))),
                    ]
                )
                self.assertEqual(2, table.rows((10,)))
                self.assertEqual(["title row ", "a 12345678"], render_text(table, size))

    def test_scrollbar_options(self) -> None:
        """The scrollbar options reach the scrollbar: its characters, width, end markers and attributes."""
        table = urwid.Table(
            [Column("A")],
            [["a"]] * 10,
            scrollbar=True,
            scrollbar_thumb_char="#",
            scrollbar_trough_char=".",
            scrollbar_width=2,
            scrollbar_end_markers=("^", "v"),
            scrollbar_attr="trough",
            scrollbar_thumb_attr="thumb",
        )
        self.assertEqual(3, table.pack(())[0])
        runs = render_runs(table, (4, 6))
        self.assertEqual([(None, "A   ")], runs[0])
        self.assertEqual([(None, "a "), ("trough", "^^")], runs[1])
        self.assertEqual([(None, "a "), ("thumb", "##")], runs[2])
        self.assertEqual([(None, "a "), ("trough", "vv")], runs[5])

    def test_scrollbar_options_left(self) -> None:
        """With the scrollbar on the left the header and the footer are padded on the left, over the scrollbar."""
        table = urwid.Table(
            [Column("A"), Column("B")],
            [["a", "b"]] * 5,
            scrollbar=True,
            scrollbar_side="left",
            scrollbar_thumb_char="#",
            scrollbar_trough_char=".",
        )
        self.assertEqual([" A B", "#a b", "#a b", ".a b"], render_text(table, (4, 4)))
        table.footer = ["t", "5"]
        self.assertEqual([" A B", "#a b", ".a b", " t 5"], render_text(table, (4, 4)))

    def test_scrollbar_options_ignored_without_scrollbar(self) -> None:
        """With scrollbar=False the options are not used and no column is kept for a scrollbar."""
        table = urwid.Table([Column("A")], [["a"]] * 5, scrollbar_width=3)
        self.assertEqual(1, table.pack(())[0])

    def test_scrollbar_options_invalid(self) -> None:
        """A keyword that is no option, an option the scrollbar rejects, or ``visible`` raises at construction."""
        options: dict[str, typing.Any]
        for scrollbar, options, error in (
            (True, {"thumb_char": "#"}, TypeError),
            (True, {"scrollbar_visible": None}, TypeError),
            (True, {"scrollbar_delegate_selectable": True}, TypeError),
            (False, {"scrollbar_unknown": 1}, TypeError),
            (True, {"scrollbar_end_markers": ("^",)}, ValueError),
        ):
            with self.subTest(scrollbar=scrollbar, options=options), self.assertRaises(error):
                urwid.Table([Column("A")], scrollbar=scrollbar, **options)

    def test_scrollbar_mouse_offsets(self) -> None:
        """A click on the last column beside the scrollbar reaches the row under it, on either side of it."""
        sides: tuple[tuple[typing.Literal["left", "right"], int], ...] = (("right", 6), ("left", 7))
        clicked: list[str] = []

        def on_press(button: urwid.Button) -> None:
            clicked.append(button.label)

        for side, col in sides:
            with self.subTest(side=side):
                clicked.clear()
                table = urwid.Table(
                    [Column("A", width=(urwid.WEIGHT, 1))],
                    [[urwid.Button(str(i), on_press=on_press)] for i in range(10)],
                    scrollbar=True,
                    scrollbar_side=side,
                )
                size = (8, 4)
                table.focus_position = 0
                # the scrollbar finds where its columns are from the last render, as on a screen
                table.render(size, focus=True)
                click(table, size, col, 2)
                click(table, size, col, 2, event="mouse release")
                self.assertEqual(1, table.focus_position)
                self.assertEqual(["1"], clicked)

    def test_span_row(self) -> None:
        """A span row takes the whole width at any size, is not measured, and takes no column attr."""
        table = urwid.Table([Column("A", attr="col"), Column("B")], [["a", "b"]])
        table.body.append(table.layout.row(["a row spanning both columns"], span=True))
        for maxcol in (3, 10, 40):
            with self.subTest(maxcol=maxcol):
                lines = render_text(table, (maxcol,))
                self.assertTrue(all(len(line) == maxcol for line in lines))
        self.assertEqual(["A B", "a b", "a r"], render_text(table, (3,)))
        self.assertEqual([("col", "a"), (None, " b")], render_runs(table, (3,))[1])
        self.assertEqual([(None, "a r")], render_runs(table, (3,))[2])
        self.assertEqual(3, table.pack(())[0])
        with self.assertRaises(urwid.TableError):
            table.layout.row(["a", "b"], span=True)

    def test_span_row_under_row_attr(self) -> None:
        """row_attr colours a span row like any other."""
        table = urwid.Table([Column("A")], [["a"]], header=False, row_attr=lambda index, data: f"r{index}")
        table.body.append(table.layout.row(["span"], span=True))
        self.assertEqual(["r0", "r1"], [runs[0][0] for runs in render_runs(table, (4, 2))])


class TableSelectNavigationTest(unittest.TestCase):
    """Tests of Tab and Shift+Tab across the cells and rows."""

    def make(self) -> urwid.Table:
        """Return a table of two rows of Edit cells with select navigation."""
        return urwid.Table(
            [Column("A"), Column("B"), Column("C")],
            [
                [urwid.Edit("", "a0"), urwid.Edit("", "b0"), "c0"],
                [urwid.Edit("", "a1"), urwid.Edit("", "b1", allow_tab=False), urwid.Edit("", "c1")],
            ],
            select_navigation=True,
        )

    def test_tab_across_cells_then_rows(self) -> None:
        """Tab moves across the cells, then to the next row, and returns the key past the last cell."""
        table = self.make()
        events: list[tuple[int | None, int | None]] = []
        urwid.connect_signal(table, "focus changed", lambda _w, old, new: events.append((old, new)))
        size = (20, 4)
        positions = []
        for _ in range(4):
            self.assertEqual([], press(table, size, "tab"))
            positions.append((table.focus_position, table.focus._w.focus_position))
        self.assertEqual([(0, 1), (1, 0), (1, 1), (1, 2)], positions)
        self.assertEqual([(0, 1)], events)
        # past the last cell of the last row: the key is returned and the focus wraps to the first cell
        self.assertEqual(["tab"], press(table, size, "tab"))
        self.assertEqual((0, 0), (table.focus_position, table.focus._w.focus_position))
        table.focus_position = 1
        table.focus._w.focus_position = 0
        self.assertEqual([], press(table, size, "shift tab"))
        self.assertEqual((0, 1), (table.focus_position, table.focus._w.focus_position))

    def test_edit_with_allow_tab_keeps_tab(self) -> None:
        """An Edit that takes Tab keeps it."""
        table = urwid.Table([Column("A")], [[urwid.Edit("", "x", allow_tab=True)], ["b"]], select_navigation=True)
        self.assertEqual([], press(table, (10, 4), "tab"))
        self.assertEqual(0, table.focus_position)

    def test_without_select_navigation(self) -> None:
        """Without select navigation Tab is left unhandled."""
        table = urwid.Table([Column("A"), Column("B")], [[urwid.Edit("", "a"), urwid.Edit("", "b")]])
        self.assertEqual(["tab"], press(table, (10, 3), "tab"))
        self.assertEqual(0, table.focus._w.focus_position)

    def test_cell_focus_map_under_column_attr(self) -> None:
        """A cell's own focus map highlights only the focused cell when its column has an attr."""
        table = urwid.Table(
            [Column("A", attr="col"), Column("B", attr="col")],
            [[urwid.AttrMap(SelectableText("x"), "c", "cf"), urwid.AttrMap(SelectableText("y"), "c", "cf")]],
            header=False,
            select_navigation=True,
        )
        cf, c = urwid.LayeredAttr("cf", "col"), urwid.LayeredAttr("c", "col")
        self.assertEqual([[(cf, "x"), (None, " "), (c, "y")]], render_runs(table, (3, 1), focus=True))
        self.assertEqual([], press(table, (3, 1), "tab"))
        self.assertEqual([[(c, "x"), (None, " "), (cf, "y")]], render_runs(table, (3, 1), focus=True))

    def test_hidden_cells_skipped(self) -> None:
        """Tab skips a cell of a column hidden by a given width of 0, or by priority for lack of room."""
        for label, middle, size in (
            ("width 0", Column("B", width=0), (10, 3)),
            ("priority", Column("B", min_width=3, priority=-1), (5, 3)),
        ):
            with self.subTest(label):
                table = urwid.Table(
                    [Column("A"), middle, Column("C")],
                    [[urwid.Edit("", "a"), urwid.Edit("", "b"), urwid.Edit("", "c")]],
                    select_navigation=True,
                )
                table.render(size, focus=True)
                self.assertEqual([], press(table, size, "tab"))
                self.assertEqual(2, table.focus._w.focus_position)

        with self.subTest("column order"):
            # SelectableText leaves left and right to the row, where an Edit would move its cursor
            table = urwid.Table(
                [Column("A"), Column("B"), Column("C")],
                [[SelectableText("a"), SelectableText("b"), SelectableText("c")]],
                select_navigation=True,
            )
            table.layout.column_order = (2, 0)
            row = table.body[0]
            row.focus_position = 2
            size = (10, 3)
            for key, returned, column in (
                ("tab", [], 0),
                ("shift tab", [], 2),
                ("right", [], 0),
                ("right", ["right"], 0),
                ("left", [], 2),
            ):
                self.assertEqual(returned, press(table, size, key))
                self.assertEqual(column, row.focus_position)
            table.layout.column_order = (0, 1, 2)
            self.assertEqual(2, row.focus_position)

    def test_entered_from_parent(self) -> None:
        """A parent with select navigation enters the table at its first or last selectable cell."""

        def cell_focus(table: urwid.Table) -> tuple[int, int]:
            return table.focus_position, table.focus._w.focus_position

        skipping = urwid.Table([Column("A"), Column("B"), Column("C")], select_navigation=True)
        skipping.body.extend(
            [
                [urwid.Edit("", "a0"), urwid.Edit("", "b0"), "c0"],
                skipping.layout.row([urwid.Edit("", "a1")], selectable=False),
            ]
        )
        skipping.focus_position = 1
        plain = urwid.Table(
            [Column("A"), Column("B")],
            [[urwid.Edit("", "a0"), urwid.Edit("", "b0")], [urwid.Edit("", "a1"), urwid.Edit("", "b1")]],
        )
        plain.focus_position = 1
        plain.focus._w.focus_position = 0
        cases = (
            # (label, table, start in the pile, key, cell focus after the key, "focus changed" events)
            ("shift tab from below", self.make(), 2, "shift tab", (1, 2), [(0, 1)]),
            ("tab from above", self.make(), 0, "tab", (0, 0), [(1, 0)]),
            ("skips a trailing text cell and a non-selectable row", skipping, 2, "shift tab", (0, 1), [(1, 0)]),
            ("without select navigation", plain, 2, "shift tab", (1, 0), []),
        )
        for label, table, start, key, expected, expected_events in cases:
            with self.subTest(label):
                if label == "tab from above":
                    table.focus_position = 1
                    table.focus._w.focus_position = 2
                events: list[tuple[int | None, int | None]] = []
                urwid.connect_signal(table, "focus changed", lambda _w, old, new, e=events: e.append((old, new)))
                pile = urwid.Pile([urwid.Edit("", "above"), table, urwid.Edit("", "below")], select_navigation=True)
                pile.focus_position = start
                self.assertEqual([], press(pile, (20,), key))
                self.assertIs(table, pile.focus)
                self.assertEqual(expected, cell_focus(table))
                self.assertEqual(expected_events, events)

        for rendered in (False, True):
            with self.subTest("column order, no render after the change", rendered=rendered):
                table = urwid.Table(
                    [Column("A"), Column("B"), Column("C")],
                    [[urwid.Edit("", "a"), urwid.Edit("", "b"), urwid.Edit("", "c")]],
                    select_navigation=True,
                )
                if rendered:
                    table.render((20, 2), focus=True)
                table.layout.column_order = (2, 0)
                row = table.body[0]
                table.enter_selectable()
                self.assertEqual(2, row.focus_position)
                table.enter_selectable(reverse=True)
                self.assertEqual(0, row.focus_position)
        for order, first, last in (((1, 0, 2), 0, 2), ((0, 2, 1), 0, 2), ((2, 1, 0), 2, 0)):
            with self.subTest("a column of given width 0", order=order):
                table = urwid.Table(
                    [Column("A"), Column("B", width=0), Column("C")],
                    [[urwid.Edit("", "a"), urwid.Edit("", "b"), urwid.Edit("", "c")]],
                    select_navigation=True,
                )
                table.layout.column_order = order
                row = table.body[0]
                table.enter_selectable()
                self.assertEqual(first, row.focus_position)
                table.enter_selectable(reverse=True)
                self.assertEqual(last, row.focus_position)


class TableHorizontalBarTest(unittest.TestCase):
    """Tests of overflow_scrollbar and the horizontal scroll protocol of a table."""

    @staticmethod
    def make(**kwargs: typing.Any) -> urwid.Table:
        """Return a table of five 4-column labels and two rows of text, 24 columns wide, with "#" and "." bars."""
        columns = [Column(f"Col{index}") for index in range(5)]
        kwargs.setdefault("overflow", "scroll")
        kwargs.setdefault("overflow_scrollbar_thumb_char", "#")
        kwargs.setdefault("overflow_scrollbar_trough_char", ".")
        return urwid.Table(columns, [[f"a{row}{index}" for index in range(5)] for row in range(2)], **kwargs)

    @staticmethod
    def wide(**kwargs: typing.Any) -> urwid.Table:
        """Return a table of four 5-column labels without dividers, 20 columns wide, and one selectable row."""
        columns = [Column(letter * 5, width=5) for letter in "ABCD"]
        return urwid.Table(
            columns,
            [[SelectableText(letter.lower() * 5) for letter in "ABCD"]],
            dividechars=0,
            overflow="scroll",
            **kwargs,
        )

    def test_option_values(self) -> None:
        """None draws the bar while the columns do not fit, True always, False never; the markers go with the bar."""
        for value, size, expected in (
            (None, (11, 4), ["Col0 Col1 C", "a00  a01  a", "a10  a11  a", "#####......"]),
            (None, (11,), ["Col0 Col1 C", "a00  a01  a", "a10  a11  a", "#####......"]),
            (
                None,
                (30,),
                ["Col0 Col1 Col2 Col3 Col4      ", "a00  a01  a02  a03  a04       ", "a10  a11  a12  a13  a14       "],
            ),
            (True, (30,), [*render_text(self.make(), (30,)), "#" * 30]),
            (False, (11,), ["Col0 Col1 >", "a00  a01  >", "a10  a11  >"]),
        ):
            with self.subTest(value=value, size=size):
                table = self.make(overflow_scrollbar=value)
                self.assertEqual(value, table.overflow_scrollbar)
                self.assertEqual(expected, render_text(table, size))
                if len(size) == 1:
                    self.assertEqual(len(expected), table.rows(size))

    def test_with_the_vertical_bar(self) -> None:
        """The bar covers the columns only, beside a vertical scrollbar on either side."""
        for side, bar_row, start in (("right", "####...... ", 0), ("left", " ####......", 1)):
            with self.subTest(side=side):
                table = self.make(
                    overflow_scrollbar=None,
                    overflow_markers=None,
                    scrollbar=True,
                    scrollbar_side=side,
                    scrollbar_thumb_char="|",
                )
                self.assertEqual(bar_row, render_text(table, (11, 4))[-1])
                self.assertEqual((start, 10), table.hscroll_viewport((11, 4)))

    def test_rows_needed_for_the_bar(self) -> None:
        """The bar needs a row of body beside it; where it has none, the markers are drawn instead."""
        table = self.make(overflow_scrollbar=None)
        self.assertEqual(["Col0 Col1 >", "a00  a01  >"], render_text(table, (11, 2)))
        self.assertEqual(["Col0 Col1 C", "a00  a01  a", "#####......"], render_text(table, (11, 3)))
        footer_only = self.make(overflow_scrollbar=None, header=False, footer=["f0", "f1", "f2", "f3", "f4"])
        self.assertEqual(["a00  a01  >", "f0   f1   >"], render_text(footer_only, (11, 2)))
        self.assertEqual(["a00  a01  a", "f0   f1   f", "#####......"], render_text(footer_only, (11, 3)))

    def test_bar_row_brings_the_vertical_bar(self) -> None:
        """The row the bar takes can leave the rows too few, which brings the vertical scrollbar."""
        table = self.make(overflow_scrollbar=None, scrollbar=None, scrollbar_thumb_char="|")
        self.assertEqual("#####......", render_text(table, (11, 4))[-1])
        # the header leaves the column of the vertical scrollbar blank
        self.assertEqual(["Col0 Col1  ", "a00  a01  |", "####...... "], render_text(table, (11, 3)))

    def test_marker_press_steps_by_the_wheel_step(self) -> None:
        """An end marker of the bar scrolls as a notch of the horizontal wheel, by overflow_wheel_step columns."""
        table = self.make(overflow_scrollbar=None, overflow_wheel_step=2, overflow_scrollbar_end_markers=("<", ">"))
        self.assertTrue(click(table, (11, 4), 10, 3))
        self.assertEqual("Col2 Col3 C", render_text(table, (11, 4))[0])

    def test_focus_change_is_in_the_thumb_of_the_first_render(self) -> None:
        """After a focus change, the position the protocol reports is the one the next render draws."""
        for header in (False, True):
            with self.subTest(header=header):
                table = self.wide(overflow_markers=None, overflow_scrollbar=True, sortable=header)
                size = (10, 4)
                if header:
                    table.header_column = 3
                else:
                    table.focus.focus_position = 3
                self.assertEqual(10, table.get_hscrollpos(size))
                lines = render_text(table, size)
                self.assertEqual(
                    ["CCCCCDDDDD", "cccccddddd", "     \u2588\u2588\u2588\u2588\u2588"], [lines[0], lines[1], lines[-1]]
                )

    def test_query_at_another_size_stores_nothing(self) -> None:
        """A protocol query or a layout at a size that is never rendered leaves the stored view as it was."""
        table = self.wide(overflow_markers=None, overflow_scrollbar=None)
        render_text(table, (10, 4))
        table.focus.focus_position = 3
        stored = table._scroll_offset, table._scroll_target
        for size in ((8, 4), (12,), (20, 4)):
            table.cols_max(size)
            table.hscroll_viewport(size)
            table.get_hscrollpos(size)
            table.rows((size[0],))
        self.assertEqual(stored, (table._scroll_offset, table._scroll_target))

    def test_set_position_wins_over_a_pending_reveal(self) -> None:
        """A position set after a focus change is kept by the next render; a later focus change is revealed."""
        table = self.wide(overflow_markers=None, overflow_scrollbar=True)
        size = (10, 4)
        render_text(table, size)
        table.focus.focus_position = 3
        table.set_hscrollpos(size, 5)
        self.assertEqual("BBBBBCCCCC", render_text(table, size)[0])
        table.focus.focus_position = 0
        self.assertEqual("AAAAABBBBB", render_text(table, size)[0])

    def test_bar_view_has_no_markers(self) -> None:
        """With the bar drawn, a cell hidden only by a marker is not scrolled to; without the bar it is."""
        columns = [Column("A", width=5), Column("B", width=5), Column("C", width=5)]
        for header in (False, True):
            for bar in (True, False):
                with self.subTest(header=header, bar=bar):
                    table = urwid.Table(
                        columns,
                        [[SelectableText("a"), SelectableText("b"), SelectableText("c")]],
                        overflow="scroll",
                        overflow_scrollbar=bar,
                        sortable=header,
                        overflow_scrollbar_thumb_char="#",
                        overflow_scrollbar_trough_char=".",
                    )
                    size = (11, 3)
                    render_text(table, size)
                    if header:
                        table.header_column = 1
                    else:
                        table.focus.focus_position = 1
                    # column B ends at screen column 11: shown without markers, under the right marker with them
                    lines = render_text(table, size)
                    self.assertEqual("A     B    " if bar else "<    B    >", lines[0])
                    if bar:
                        self.assertEqual("#", lines[-1][0])  # the thumb stays at the start

    def test_right_end(self) -> None:
        """20 content columns in 10: each contract draws and reports the right end."""
        size = (10, 3)
        outside = self.wide(overflow_markers=None)
        bar = urwid.HorizontalScrollBar(outside, "#", ".")
        outside.set_hscrollpos((10, 2), 99)
        self.assertEqual(10, outside.get_hscrollpos((10, 2)))
        self.assertEqual(["CCCCCDDDDD", "cccccddddd", ".....#####"], render_text(bar, size))
        own = self.wide(overflow_scrollbar=True, overflow_scrollbar_thumb_char="#", overflow_scrollbar_trough_char=".")
        self.assertEqual([], press(own, size, "right", "right", "right"))
        self.assertEqual(["CCCCCDDDDD", "cccccddddd", ".....#####"], render_text(own, size))
        plain = self.wide()
        self.assertEqual([], press(plain, size, "right", "right", "right"))
        self.assertEqual(["<CCCCDDDDD", "<ccccddddd"], render_text(plain, (10, 2)))
        for table in (own, plain):
            for method in (table.cols_max, table.hscroll_viewport, table.get_hscrollpos):
                with (
                    self.subTest(method=method.__name__),
                    self.assertRaisesRegex(table_module.TableError, "overflow_markers=None"),
                ):
                    method(size)
            with self.assertRaises(table_module.TableError):
                table.set_hscrollpos(size, 0)
        hide = self.wide()
        hide.overflow = "hide"
        self.assertEqual(hide.hscroll_viewport(size)[1], hide.cols_max(size))

    def test_protocol_rule_is_the_same_at_every_size(self) -> None:
        """The markers decide whether the protocol answers, whether the bar is drawn, unneeded, or has no room."""
        sizes = ((8, 4), (30, 4), (8, 2))
        marked = self.make(overflow_scrollbar=None)
        for size in sizes:
            with self.subTest(size=size), self.assertRaises(table_module.TableError):
                marked.get_hscrollpos(size)
        unmarked = self.make(overflow_scrollbar=None, overflow_markers=None)
        for size in sizes:
            with self.subTest(size=size):
                unmarked.set_hscrollpos(size, 5)
                lines = render_text(unmarked, size)
                start, width = unmarked.hscroll_viewport(size)
                position = unmarked.get_hscrollpos(size)
                full = render_text(self.make(), (30, 1))[0]
                self.assertEqual(full[position : position + width], lines[0][start : start + width])

    def test_set_position_at_an_empty_view(self) -> None:
        """An empty view keeps the stored position, and a later render at a normal size shows it."""
        if hasattr(signal, "SIGALRM"):
            # a defect here is a loop over stops that never advances; elsewhere the pytest-timeout setting guards it

            def hung(_sig: int, _frame: object) -> None:
                self.fail("set_hscrollpos did not return at an empty view")

            previous = signal.signal(signal.SIGALRM, hung)
            self.addCleanup(signal.signal, signal.SIGALRM, previous)
            self.addCleanup(signal.alarm, 0)
            signal.alarm(5)
        table = self.make(overflow_markers=None)
        table.set_hscrollpos((11, 3), 5)
        stored = table._scroll_offset, table._scroll_target
        with_bar = self.make(overflow_markers=None, scrollbar=True)
        with_bar.set_hscrollpos((11, 3), 5)
        for widget, size in ((table, (0, 3)), (table, (0,)), (with_bar, (1, 3))):
            with self.subTest(size=size):
                before = widget._scroll_offset, widget._scroll_target
                widget.set_hscrollpos(size, 10)
                self.assertEqual(before, (widget._scroll_offset, widget._scroll_target))
                self.assertEqual(0, widget.get_hscrollpos(size))
        self.assertEqual(stored, (table._scroll_offset, table._scroll_target))
        self.assertEqual("Col1 Col2 C", render_text(table, (11, 3))[0])

    def test_snapping(self) -> None:
        """A position goes to the nearest stop, the lower of two equally near, within the range."""
        columns = [Column("a" * 3), Column("b" * 7), Column("c" * 4), Column("d" * 2)]
        table = urwid.Table(columns, [["x", "y", "z", "w"]], overflow="scroll", overflow_markers=None)
        size = (6, 2)  # content 19: starts 0, 4, 12, 17, and the last view at 13; column b stops at 4 and 10
        for position, expected in (
            (-5, 0),
            (1, 0),
            (2, 0),
            (3, 4),
            (6, 4),
            (7, 4),
            (8, 10),
            (11, 10),
            (12, 12),
            (15, 13),
            (40, 13),
        ):
            with self.subTest(position=position):
                table.set_hscrollpos(size, position)
                self.assertEqual(expected, table.get_hscrollpos(size))

    def test_wide_column_by_drag_and_wheel(self) -> None:
        """A column wider than the view is stopped in by view widths, and the wheel position is reported as set."""
        table = urwid.Table([Column("A" * 20), Column("B")], [["a", "b"]], overflow="scroll", overflow_markers=None)
        size = (8, 2)  # content 22, last view 14; stops 0, 8, 14, 21 -> 14
        table.set_hscrollpos(size, 7)
        self.assertEqual(8, table.get_hscrollpos(size))
        render_text(table, size)
        self.assertTrue(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_RIGHT))
        self.assertEqual(14, table.get_hscrollpos(size))
        self.assertTrue(click(table, size, 3, 1, button=urwid.MouseButton.WHEEL_LEFT))
        self.assertEqual(6, table.get_hscrollpos(size))
        # the thumb drag goes through the same stops
        dragged = urwid.Table(
            [Column("A" * 20), Column("B")],
            [["a", "b"]],
            overflow="scroll",
            overflow_markers=None,
            overflow_scrollbar=True,
        )
        bar_size = (8, 3)
        render_text(dragged, bar_size)
        self.assertTrue(click(dragged, bar_size, 0, 2))
        positions = []
        for col in range(1, 8):
            click(dragged, bar_size, col, 2, event="mouse drag")
            positions.append(dragged.get_hscrollpos(bar_size))
        self.assertEqual([0, 8, 8, 14, 14, 14, 14], positions)

    def test_changes_redraw_through_the_bar(self) -> None:
        """A change of the table redraws it at the same size through the bar, the columns and the thumb."""
        size = (11,)

        def changes() -> typing.Iterator[tuple[str, typing.Callable[[urwid.Table], None]]]:
            yield "key", lambda t: press(t, size, "right")
            yield "wheel", lambda t: click(t, size, 3, 1, button=urwid.MouseButton.WHEEL_RIGHT)
            yield "thumb", lambda t: (click(t, size, 2, 3), click(t, size, 5, 3, event="mouse drag"))
            yield "set", lambda t: t.set_hscrollpos(size, 5)
            yield "append", lambda t: t.body.append(["n0", "n1", "n2", "n3", "n4"])
            yield "bar", lambda t: setattr(t, "overflow_scrollbar", False)
            yield "header", lambda t: setattr(t, "header_column", 2)

        for name, change in changes():
            with self.subTest(change=name):
                table = self.make(overflow_scrollbar=None, overflow_markers=None, sortable=True)
                before = render_text(table, size)
                change(table)
                after = render_text(table, size)
                self.assertNotEqual(before, after)
                fresh = self.make(overflow_scrollbar=None, overflow_markers=None, sortable=True)
                change(fresh)
                self.assertEqual(render_text(fresh, size), after)

    def test_width_change_redraws(self) -> None:
        """A cell changed in place and invalidate_widths() redraw the columns and the thumb at the same size."""
        cell = urwid.Text("a")
        table = urwid.Table(
            [Column("A"), Column("B"), Column("C")],
            [[cell, "b", "c"]],
            overflow="scroll",
            overflow_scrollbar=True,
            overflow_scrollbar_thumb_char="#",
            overflow_scrollbar_trough_char=".",
        )
        self.assertEqual(["A B C", "a b c", "#####"], render_text(table, (5, 3)))
        cell.set_text("aaaaa")
        table.layout.invalidate_widths()
        self.assertEqual(["A     B", "aaaaa b", "#####.."], render_text(table, (7, 3)))
        self.assertEqual("###..", render_text(table, (5, 3))[-1])

    def test_sortable_header_through_the_bar(self) -> None:
        """A click on a header label focuses it and is reported with the column scrolled to."""
        table = self.make(overflow_scrollbar=None, overflow_markers=None, sortable=True)
        size = (11, 4)
        activated: list[int] = []
        urwid.connect_signal(table, "header activated", lambda _table, column: activated.append(column))
        render_text(table, size)
        press(table, size, "right")
        click(table, size, 1, 0)
        self.assertEqual([1], activated)
        self.assertEqual((0, 0), table.get_cursor_coords(size))

    def test_sizes(self) -> None:
        """pack(), sizing() and the () size count the bar row while it is drawn."""
        table = self.make(overflow_scrollbar=True)
        self.assertEqual((24, 4), table.pack(()))
        self.assertEqual(4, len(render_text(table, ())))
        self.assertIn(urwid.FIXED, table.sizing())
        self.assertEqual((24, 3), self.make(overflow_scrollbar=None).pack(()))


if __name__ == "__main__":
    unittest.main()
