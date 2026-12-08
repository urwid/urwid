"""Tests of Table, TableRow and TableLayout."""

from __future__ import annotations

import gc
import math
import sys
import typing
import unittest
from unittest import mock
import weakref

import urwid
from tests.widgets.table.util import PACK, WEIGHT, Column, CountingText
from urwid.testing import (
    check_flow_sizing,
    render_runs,
    render_text,
)
from urwid.widget import TableLayout

if typing.TYPE_CHECKING:
    from collections.abc import Hashable


class TableLayoutTest(unittest.TestCase):
    """Tests of the shared widths, without a Table."""

    def test_validation(self) -> None:
        """An invalid specification is rejected when the layout takes it, naming the column."""
        for columns, kwargs in (
            ([Column(width=-1)], {}),
            ([Column(width=1.5)], {}),
            ([Column(width=True)], {}),
            ([Column(width=(WEIGHT, 0))], {}),
            ([Column(width=(WEIGHT, -1))], {}),
            ([Column(width=(WEIGHT, math.inf))], {}),
            ([Column(width=(WEIGHT, math.nan))], {}),
            ([Column(width=(WEIGHT, "1"))], {}),
            ([Column(width=("given", 1))], {}),
            ([Column(min_width=0)], {}),
            ([Column(width=(WEIGHT, 1), min_width=1.5)], {}),
            ([Column(width=(WEIGHT, 1), min_width=PACK)], {}),
            ([Column(align="justify")], {}),
            ([Column(wrap="any")], {}),
            ([Column(max_width=0)], {}),
            ([Column(max_width=2.5)], {}),
            ([Column(max_width=True)], {}),
            ([Column(width=4, max_width=4)], {}),
            ([Column(width=(WEIGHT, 1), max_width=4)], {}),
            ([Column(min_width=5, max_width=4)], {}),
            ([Column(min_width=PACK, max_width=4)], {}),
            ([("a", PACK)], {}),
            ([Column()], {"dividechars": -1}),
            ([Column()], {"dividechars": 1.0}),
        ):
            with self.subTest(columns=columns, kwargs=kwargs), self.assertRaises(urwid.TableError):
                TableLayout(columns, **kwargs)

        for invalid in (
            Column(width=-1),
            Column(attr={"a": []}),
            Column(priority=True),
            Column(priority=1.0),
            Column(priority="1"),
            Column(priority=None),
            Column(key=1),
            Column(key=True),
            Column(key=1.0),
            Column(key=1j),
            Column(key=[]),
            Column(key="a"),
        ):
            with (
                self.subTest("the index is named", column=invalid),
                self.assertRaisesRegex(urwid.TableError, "column 1"),
            ):
                TableLayout([Column(key="a") if invalid.key == "a" else Column(), invalid])

        with self.subTest("a given width ignores min_width"):
            self.assertEqual((0, 1), TableLayout([Column(width=0, min_width=0), Column()]).widths(5))
            self.assertEqual((3, 1), TableLayout([Column(width=3, min_width=PACK), Column()]).widths(5))

    def test_column_index(self) -> None:
        """A column is found by its index, its key, or the text of its label; anything else is an IndexError."""
        layout = TableLayout([Column("Name"), Column("Size", key="bytes"), Column("Last change", key="mtime")])
        for column, index in ((0, 0), (2, 2), ("name", 0), ("bytes", 1), ("mtime", 2)):
            with self.subTest(column=column):
                self.assertEqual(index, layout.column_index(column))
        for column in (-1, 3, True, False, 1.0, "size", "last change", "Name", [], None):
            with self.subTest(column=column), self.assertRaises(IndexError):
                layout.column_index(column)
        for order in ((True,), (1.0,)):
            with self.subTest("a bool or a float in the order", order=order), self.assertRaises(IndexError):
                layout.column_order = order
        self.assertEqual((0, 1, 2), layout.column_order)

    def test_generated_keys(self) -> None:
        """A column without a key is found by its label in lower case, while that text names it alone."""
        cases: tuple[tuple[str, list[urwid.TableColumn], dict[Hashable, int | None]], ...] = (
            # (label, columns, {key: index, or None for no column})
            ("plain labels", [Column("Name"), Column("Size")], {"name": 0, "size": 1, "Name": None}),
            ("markup", [Column(("bold", "Name")), Column(["a ", ("b", "Size")])], {"name": 0, "a size": 1}),
            ("spaces and upper case", [Column("  Last Change ")], {"last change": 0, "  last change ": None}),
            ("an explicit key wins", [Column("Name"), Column("Other", key="name")], {"name": 1, "other": None}),
            ("repeated labels", [Column("A"), Column("a"), Column("B")], {"a": None, "b": 2}),
            ("empty and bytes labels", [Column(""), Column(b"Raw"), Column("x")], {"": None, "raw": None, "x": 2}),
        )
        for label, columns, keys in cases:
            layout = TableLayout(columns)
            for key, index in keys.items():
                with self.subTest(label, key=key):
                    if index is None:
                        with self.assertRaises(IndexError):
                            layout.column_index(key)
                    else:
                        self.assertEqual(index, layout.column_index(key))
            self.assertEqual([column.key for column in columns], [column.key for column in layout.columns])

    def test_column_order(self) -> None:
        """The order shows, hides and reorders the columns; widths stay by index, one divider between shown ones."""
        columns = [Column("A"), Column("B", align=urwid.RIGHT), Column("C"), Column("D", width=0)]
        cases: tuple[tuple[str, tuple[Hashable, ...], tuple[int, ...], int, list[str]], ...] = (
            # (label, order, widths, natural width, the two rows at the natural width or 3 columns when it is 0)
            ("default", (0, 1, 2, 3), (2, 2, 3, 0), 9, ["a  bb ccc", "aa  b c  "]),
            ("reordered", (2, "a", "b"), (2, 2, 3, 0), 9, ["ccc a  bb", "c   aa  b"]),
            ("hidden", (0, 2), (2, 0, 3, 0), 6, ["a  ccc", "aa c  "]),
            ("hidden and reordered", ("c", 0), (2, 0, 3, 0), 6, ["ccc a ", "c   aa"]),
            ("empty", (), (0, 0, 0, 0), 0, ["   ", "   "]),
            ("with a given width of 0", (3, 1), (0, 2, 0, 0), 2, ["bb", " b"]),
        )
        for label, order, widths, natural, rendered in cases:
            with self.subTest(label):
                layout = TableLayout(columns)
                pile = urwid.Pile([layout.row(["a", "bb", "ccc", "d"]), layout.row(["aa", "b", "c", "dd"])])
                layout.column_order = order
                self.assertEqual(tuple(layout.column_index(column) for column in order), layout.column_order)
                self.assertEqual(widths, layout.widths(12))
                self.assertEqual(natural, layout.natural_width())
                self.assertEqual(rendered, render_text(pile, (natural or 3,)))

    def test_column_order_errors(self) -> None:
        """A rejected order leaves the order as it was."""
        layout = TableLayout([Column("A"), Column("B", key="b")])
        layout.column_order = (1,)
        cases: tuple[tuple[typing.Any, type[Exception]], ...] = (
            ((0, 0), urwid.TableError),
            ((0, "b", 1), urwid.TableError),
            ("ab", urwid.TableError),
            (b"ab", urwid.TableError),
            ((0, "c"), IndexError),
            ((2,), IndexError),
            ((0, -1), IndexError),
        )
        for order, error in cases:
            with self.subTest(order=order), self.assertRaises(error):
                layout.column_order = order
            self.assertEqual((1,), layout.column_order)

    def test_column_order_reaches_every_row(self) -> None:
        """Rows built before and after a change, and a row released and added back, follow the new order."""
        table = urwid.Table([Column("A"), Column("B")], [["a", "b"], ["c", "d"]], header=False)
        self.assertEqual(["a b", "c d"], render_text(table, (3,)))
        removed = table.body.pop(1)
        free = table.layout.row(["g", "h"])
        table.layout.column_order = (1, 0)
        table.body.append(["e", "f"])
        table.body.append(removed)
        self.assertEqual(["b a", "f e", "d c"], render_text(table, (3,)))
        self.assertEqual(["h g"], render_text(free, (3,)))

    def test_rows_share_widths(self) -> None:
        """Rows built through one layout line up, and a wider row widens every row."""
        layout = TableLayout([Column(), Column(align=urwid.RIGHT), Column()])
        pile = urwid.Pile([layout.row(["a", "1", "x"]), layout.row(["bbb", "22"])])
        self.assertEqual(["a    1 x", "bbb 22  "], render_text(pile, (8,)))
        pile.contents.append((layout.row(["cccc", "333", "y"]), pile.options()))
        self.assertEqual(["a      1 x", "bbb   22  ", "cccc 333 y"], render_text(pile, (10,)))

    def test_wide_characters(self) -> None:
        """Cells are measured in screen columns, so wide characters line up."""
        layout = TableLayout([Column(), Column()])
        pile = urwid.Pile([layout.row(["中文", "a"]), layout.row(["ab", "b"])])
        self.assertEqual(["中文 a", "ab   b"], render_text(pile, (6,)))

    def test_multi_line_cell(self) -> None:
        """The widest line of a cell is its width."""
        layout = TableLayout([Column(), Column()])
        pile = urwid.Pile([layout.row(["a\nlonger", "x"]), layout.row(["b", "y"])])
        self.assertEqual(["a      x", "longer  ", "b      y"], render_text(pile, (8,)))

    def test_pack_min_width(self) -> None:
        """A PACK column with min_width PACK keeps its widest cell and label: the table hides a column instead."""
        for label, columns, expected in (
            ("shrinks by default", [Column(), Column("Size")], {9: (4, 4), 8: (3, 4), 6: (2, 3), 5: (2, 2)}),
            ("never shrinks", [Column(), Column("Size", min_width=PACK)], {9: (4, 4), 8: (3, 4), 6: (1, 4), 5: (4, 0)}),
        ):
            layout = TableLayout(columns, dividechars=1)
            rows = [layout.row(["aaaa", "12"])]
            for maxcol, widths in expected.items():
                with self.subTest(label, maxcol=maxcol):
                    self.assertEqual(widths, layout.widths(maxcol))
            self.assertIsNotNone(rows)

        with self.subTest("the floor follows the widest cell"):
            layout = TableLayout([Column(min_width=PACK), Column(min_width=PACK)], dividechars=1)
            rows = [layout.row(["aa", "bb"])]
            self.assertEqual((2, 2), layout.widths(5))
            rows.append(layout.row(["aaaa", "b"]))
            self.assertEqual((4, 0), layout.widths(5))

    def test_min_width_capped_by_natural_width(self) -> None:
        """A PACK column narrower than its min_width keeps its natural width; a wider one shrinks to min_width."""
        layout = TableLayout([Column(min_width=4), Column(min_width=4)], dividechars=1)
        rows = [layout.row(["ab", "abcdef"])]
        self.assertEqual(9, layout.natural_width())
        self.assertEqual((2, 6), layout.widths(9))
        self.assertEqual((2, 4), layout.widths(7))
        self.assertEqual((2, 0), layout.widths(6))
        self.assertIsNotNone(rows)

    def test_max_width(self) -> None:
        """A PACK column with max_width is no wider than it, and still shrinks for lack of room."""
        layout = TableLayout([Column("Name", max_width=10, wrap=urwid.ELLIPSIS), Column("Size")], keep_widest=True)
        row = layout.row(["x" * 100, "12"])
        self.assertEqual(15, layout.natural_width())
        self.assertEqual(
            {200: (10, 4), 15: (10, 4), 8: (4, 3)}, {maxcol: layout.widths(maxcol) for maxcol in (200, 15, 8)}
        )
        self.assertEqual(["xxxxxxxxx… 12  "], render_text(row, (15,)))

        with self.subTest("a narrower column keeps its widest cell"):
            row.cells[0].set_text("abc")
            layout.invalidate_widths()
            self.assertEqual((4, 4), layout.widths(20))

        with self.subTest("widen() is limited to max_width"):
            layout.widen({0: 30})
            self.assertEqual((10, 4), layout.widths(20))

        with self.subTest("a label wider than max_width is cut"):
            table = urwid.Table([Column("A long label", max_width=5), Column("B")], [["abc", "1"]])
            self.assertEqual(["A lon B ", "abc   1 "], render_text(table, (8,)))

    def test_unmeasurable_cell(self) -> None:
        """A FLOW-only cell is not measured: it counts as min_width in a PACK column while it is there."""
        edit = urwid.Edit("", "a long value")
        layout = TableLayout([Column(min_width=3), Column()])
        rows = [layout.row([edit, "x"]), layout.row(["ab", "y"])]
        self.assertEqual((3, 1), layout.widths(10))
        self.assertEqual(5, layout.natural_width())
        self.assertEqual([None, 1], list(rows[0]._cell_widths))

        with self.subTest("the room goes with the last unmeasured cell"):
            table = urwid.Table([Column(min_width=6), Column()], [["ab", "x"]], header=False)
            self.assertEqual(4, table.layout.natural_width())
            table.body.append(urwid.TableRow(table.layout, [urwid.Edit(), "y"]))
            self.assertEqual(8, table.layout.natural_width())
            del table.body[-1]
            self.assertEqual(4, table.layout.natural_width())

    def test_cell_kinds(self) -> None:
        """Buttons, check boxes, decorations, nested Columns and FIXED widgets are cells; a BOX-only widget is not."""
        layout = TableLayout([Column(), Column(), Column()])
        row = layout.row([urwid.Button("ok"), urwid.CheckBox("c"), urwid.AttrMap(urwid.Text("t"), "x")])
        self.assertEqual(1, row.rows((40,)))
        layout.row([urwid.Padding(urwid.Text("p"), width=3), urwid.Columns([urwid.Text("a"), urwid.Text("b")])])
        layout.row([urwid.Columns([(PACK, urwid.Text("a")), (PACK, urwid.Text("b"))])])
        with self.assertRaises(urwid.TableError):
            layout.row([urwid.SolidFill("x")])

    def test_fixed_cell(self) -> None:
        """A FIXED-only cell sizes its PACK column, is aligned as the column says, and is cut to a narrower column."""
        font = urwid.Thin3x3Font()
        big = urwid.BigText("12", font)
        self.assertEqual((6, 3), big.pack(()))
        layout = TableLayout([Column(), Column(align=urwid.RIGHT, width=8), Column(width=4)])
        row = layout.row([big, urwid.BigText("7", font), urwid.BigText("12", font)])
        self.assertEqual(6, layout.natural_width() - 8 - 4 - 2)
        self.assertEqual(3, row.rows((20,)))
        twelve, seven = render_text(big, ()), render_text(urwid.BigText("7", font), ())
        # left in its PACK column, right-aligned in 8 columns, cut to 4 columns
        expected = [f"{a} {b:>8} {a[:4]}" for a, b in zip(twelve, seven, strict=True)]
        self.assertEqual(expected, render_text(row, (20,)))
        span = layout.row([urwid.BigText("1", font)], span=True)
        self.assertEqual(3, span.rows((20,)))
        self.assertIs(big, row.cells[0])
        # a cut cell shows the part its column's align keeps, under the column's attr
        for align, part in ((urwid.LEFT, slice(0, 3)), (urwid.CENTER, slice(2, 5)), (urwid.RIGHT, slice(3, 6))):
            with self.subTest(align=align):
                cut = TableLayout([Column(align=align, width=3, attr="cell")]).row([urwid.BigText("12", font)])
                self.assertEqual([line[part] for line in twelve], render_text(cut, (3,)))
                self.assertEqual({"cell"}, {attr for runs in cut.render((3,)).content() for attr, _cs, _text in runs})
        self.assertEqual(["x  "], render_text(TableLayout([]).row([urwid.Text("x")], span=True), (3,)))

    def test_row_length(self) -> None:
        """A short row is padded with empty text cells; a long row is rejected."""
        layout = TableLayout([Column(), Column()])
        row = layout.row(["a"])
        self.assertEqual(2, len(row.cells))
        self.assertEqual("", typing.cast("urwid.Text", row.cells[1]).text)
        with self.assertRaises(urwid.TableError):
            layout.row(["a", "b", "c"])
        for text in ("ab", b"ab"):
            with self.subTest(text=text), self.assertRaisesRegex(urwid.TableError, "not text"):
                layout.row(text)

    def test_cells_are_copied(self) -> None:
        """Changing the list the row was built from changes nothing."""
        layout = TableLayout([Column(), Column()])
        cells: list[typing.Any] = ["a", "b"]
        row = layout.row(cells)
        cells.append("c")
        self.assertEqual(2, len(row.cells))

    def test_fit(self) -> None:
        """Given and PACK columns keep their width, weighted columns share the rest as Columns shares it."""
        layout = TableLayout(
            [Column(width=3), Column(width=(WEIGHT, 1)), Column(width=(WEIGHT, 2)), Column()],
            dividechars=1,
        )
        row = layout.row(["a", "b", "c", "dd"])
        columns = urwid.Columns(
            [
                (3, urwid.Text("a")),
                (WEIGHT, 1, urwid.Text("b")),
                (WEIGHT, 2, urwid.Text("c")),
                (PACK, urwid.Text("dd")),
            ],
            dividechars=1,
        )
        for maxcol in (10, 17, 40):
            with self.subTest(maxcol=maxcol):
                self.assertEqual(tuple(columns.column_widths((maxcol,))), layout.widths(maxcol))
        self.assertIsNotNone(row)

    def test_rounding_and_minimum(self) -> None:
        """A weighted column pinned at its minimum leaves the others the rest, and the total never exceeds maxcol."""
        layout = TableLayout(
            [Column(width=(WEIGHT, 1), min_width=5), Column(width=(WEIGHT, 1)), Column(width=(WEIGHT, 1))],
            dividechars=0,
        )
        self.assertEqual((5, 3, 2), layout.widths(10))
        for maxcol in range(7, 40):
            with self.subTest(maxcol=maxcol):
                widths = layout.widths(maxcol)
                self.assertEqual(maxcol, sum(widths))
                self.assertGreaterEqual(widths[0], 5)

    def test_minimum_pinned_last(self) -> None:
        """A weighted column pinned at a large minimum after the others took their share takes the room back."""
        layout = TableLayout(
            [Column(width=(WEIGHT, 1)), Column(width=(WEIGHT, 1)), Column(width=(WEIGHT, 1), min_width=5)],
            dividechars=0,
        )
        self.assertEqual((1, 1, 5), layout.widths(7))
        self.assertEqual((2, 2, 5), layout.widths(9))

    def test_huge_weights(self) -> None:
        """Weights whose product with the room could overflow a float keep their ratio."""
        layout = TableLayout([Column(width=(WEIGHT, sys.float_info.max)), Column(width=(WEIGHT, sys.float_info.max))])
        self.assertEqual((5, 4), layout.widths(10))

    def test_integer_weights_divided_exactly(self) -> None:
        """Round the share of an integer weight from its exact value, not from a float quotient."""
        # 10 * w / (w + w2) is just under 4.5, which a float quotient rounds to 4.5
        layout = TableLayout(
            [Column(width=(WEIGHT, 127047204232940595)), Column(width=(WEIGHT, 155279916284705177))],
            dividechars=0,
        )
        self.assertEqual((4, 6), layout.widths(10))

    def test_overflow(self) -> None:
        """Weighted columns go to their minimum, PACK columns shrink by their slack, given widths are kept."""
        layout = TableLayout(
            [Column(width=4), Column(min_width=2), Column(min_width=4), Column(width=(WEIGHT, 1), min_width=2)],
            dividechars=1,
        )
        row = layout.row(["a", "x" * 10, "y" * 6, "z"])
        # natural 4 + 10 + 6 + 2 + 3 dividers = 25
        self.assertEqual((4, 10, 6, 2), layout.widths(25))
        # 5 short: slack 8 and 2 give up 5 * 8 // 10 = 4 and 5 * 2 // 10 = 1
        self.assertEqual((4, 6, 5, 2), layout.widths(20))
        # 9 short: 7 and 1, then one more from the widest shrunk column
        self.assertEqual((4, 3, 4, 2), layout.widths(16))
        # 10 short: every PACK column at its minimum
        self.assertEqual((4, 2, 4, 2), layout.widths(15))
        # no slack left: the rightmost column is hidden with its divider, and the others shrink again from natural
        self.assertEqual((4, 4, 4, 0), layout.widths(14))
        self.assertEqual((4, 2, 4, 0), layout.widths(12))
        self.assertEqual((4, 6, 0, 0), layout.widths(11))
        self.assertEqual((4, 2, 0, 0), layout.widths(7))
        self.assertEqual((4, 0, 0, 0), layout.widths(5))
        self.assertEqual((4, 0, 0, 0), layout.widths(4))
        self.assertEqual((0, 0, 0, 0), layout.widths(3))
        self.assertEqual((0, 0, 0, 0), layout.widths(0))
        with self.assertRaises(urwid.TableError):
            layout.widths(-1)
        self.assertIsNotNone(row)

    def test_review_example(self) -> None:
        """Given 9 and a weighted minimum of 4 in 10 columns: the weighted column is hidden, the given one kept."""
        layout = TableLayout([Column(width=9), Column(width=(WEIGHT, 1), min_width=4)], dividechars=0)
        self.assertEqual((9, 0), layout.widths(10))

    def test_priority(self) -> None:
        """A lack of room hides the lowest priority first, the rightmost of equal ones first."""
        packed = ["aaaa", "bbbb", "cccc"]
        cases: tuple[tuple[str, list[urwid.TableColumn], list[str], dict[int, tuple[int, ...]]], ...] = (
            # (label, columns, cells, {maxcol: widths})
            (
                "a lower priority in the middle goes first",
                [Column(min_width=4), Column(min_width=4, priority=-1), Column(min_width=4)],
                packed,
                {14: (4, 4, 4), 13: (4, 0, 4), 9: (4, 0, 4), 8: (4, 0, 0), 4: (4, 0, 0), 3: (0, 0, 0), 0: (0, 0, 0)},
            ),
            (
                "equal priorities go rightmost first",
                [Column(min_width=4, priority=2), Column(min_width=4, priority=2), Column(min_width=4, priority=2)],
                packed,
                {13: (4, 4, 0), 8: (4, 0, 0), 3: (0, 0, 0)},
            ),
            (
                "a higher priority outlives the defaults",
                [Column(min_width=4), Column(min_width=4), Column(min_width=4, priority=1)],
                packed,
                {13: (4, 0, 4), 8: (0, 0, 4), 3: (0, 0, 0)},
            ),
            (
                "a given width of the lowest priority goes before PACK and weighted columns",
                [Column(width=3, priority=-1), Column(width=(WEIGHT, 1), min_width=3), Column(min_width=4)],
                ["a", "b", "bbbb"],
                {12: (3, 3, 4), 11: (0, 6, 4), 8: (0, 3, 4), 7: (0, 7, 0), 2: (0, 0, 0)},
            ),
            (
                "the remaining columns are laid out again from their natural widths",
                [Column(min_width=2), Column(width=4, priority=-1), Column(min_width=4)],
                ["x" * 8, "y", "zzzz"],
                {18: (8, 4, 4), 12: (2, 4, 4), 11: (6, 0, 4), 7: (2, 0, 4), 6: (6, 0, 0)},
            ),
        )
        for label, columns, cells, expected in cases:
            layout = TableLayout(columns, dividechars=1)
            row = layout.row(cells)
            for maxcol, widths in expected.items():
                with self.subTest(label, maxcol=maxcol):
                    self.assertEqual(widths, layout.widths(maxcol))
            self.assertIsNotNone(row)

        with self.subTest("equal priorities go rightmost on screen first"):
            layout = TableLayout([Column(min_width=4)] * 3, dividechars=1)
            row = layout.row(packed)
            layout.column_order = (2, 0, 1)
            self.assertEqual((4, 0, 4), layout.widths(13))
            self.assertEqual((0, 0, 4), layout.widths(8))

    def test_priority_strict_order(self) -> None:
        """A hidden column stays hidden when hiding a later one leaves room for it."""
        layout = TableLayout(
            [Column(width=2, priority=-2), Column(width=8, priority=-1), Column(width=2)],
            dividechars=1,
        )
        # column 0 goes first, column 1 next; 2 + 1 + 2 would fit in 5, but column 0 is not shown again
        self.assertEqual((0, 8, 2), layout.widths(11))
        self.assertEqual((0, 0, 2), layout.widths(5))

    def test_priority_of_zero_width_column(self) -> None:
        """A column of given width 0 never uses up a hiding step, whatever its priority."""
        cells = ["", "aaaa", "bbbb"]
        lowest = TableLayout([Column(width=0, priority=-5), Column(min_width=4), Column(min_width=4)])
        default = TableLayout([Column(width=0), Column(min_width=4), Column(min_width=4)])
        rows = [lowest.row(cells), default.row(cells)]
        for maxcol in range(12):
            with self.subTest(maxcol=maxcol):
                self.assertEqual(default.widths(maxcol), lowest.widths(maxcol))
        self.assertEqual((0, 4, 0), lowest.widths(8))
        self.assertEqual(2, len(rows))

        with self.subTest("in a column order"):
            ordered = TableLayout(
                [Column(min_width=4), Column(width=0, priority=-5), Column(min_width=4, priority=-1), Column()]
            )
            row = ordered.row(["aaaa", "", "bbbb", "cccc"])
            ordered.column_order = (3, 1, 0, 2)
            for maxcol in range(16):
                with self.subTest(maxcol=maxcol):
                    self.assertEqual(0, ordered.widths(maxcol)[1])
            self.assertEqual((4, 0, 0, 4), ordered.widths(9))
            self.assertIsNotNone(row)

    def test_hidden_column_removes_divider(self) -> None:
        """A column of given width 0 has no divider, and neither has a column hidden for lack of room."""
        layout = TableLayout([Column(), Column(width=0), Column()], dividechars=2)
        pile = urwid.Pile([layout.row(["a", "hidden", "b"])])
        self.assertEqual(["a  b"], render_text(pile, (4,)))
        self.assertEqual(4, layout.natural_width())
        self.assertEqual(["a  "], render_text(pile, (3,)))

        with self.subTest("a middle column hidden by priority"):
            layout = TableLayout([Column(), Column(min_width=2, priority=-1), Column()], dividechars=2)
            pile = urwid.Pile([layout.row(["a", "bb", "c"])])
            self.assertEqual(["a  bb  c"], render_text(pile, (8,)))
            self.assertEqual(["a  c   "], render_text(pile, (7,)))

    def test_shrunk_space_and_clip(self) -> None:
        """A shrunk SPACE column wraps its row onto more lines; a shrunk CLIP column keeps one line."""
        layout = TableLayout([Column(wrap=urwid.SPACE, min_width=3), Column(min_width=3)], dividechars=1)
        row = layout.row(["aaa bbb", "ccc ddd"])
        self.assertEqual(1, row.rows((15,)))
        self.assertEqual(["aaa ccc", "bbb    "], render_text(row, (7,)))

    def test_natural_width(self) -> None:
        """The natural width counts weighted columns at their minimum and skips hidden given columns."""
        layout = TableLayout(
            [Column("label"), Column(width=0), Column(width=(WEIGHT, 1), min_width=3), Column(width=2)]
        )
        self.assertEqual(5 + 3 + 2 + 2, layout.natural_width())
        row = layout.row(["a longer cell"])
        self.assertEqual(13 + 3 + 2 + 2, layout.natural_width())
        del row
        gc.collect()
        self.assertEqual(5 + 3 + 2 + 2, layout.natural_width())

    def test_keep_widest_free_rows(self) -> None:
        """With keep_widest, a collected free row leaves its width, and invalidate_widths drops it."""
        layout = TableLayout([Column("label")], keep_widest=True)
        row = layout.row(["a longer cell"])
        del row
        gc.collect()
        self.assertEqual(13, layout.natural_width())
        layout.invalidate_widths()
        self.assertEqual(5, layout.natural_width())

    def test_keep_widest_collection_skips_the_recount(self) -> None:
        """With keep_widest, a collected free row starts no recount unless a column counts an unmeasured cell."""
        for label, cell, recounts in (
            ("measured cells", "text", 0),
            ("an unmeasured cell", urwid.Filler(urwid.Text("x")), 1),
        ):
            with self.subTest(label):
                layout = TableLayout([Column("label")], keep_widest=True)
                row = layout.row([cell])
                with mock.patch.object(layout, "_recompute_maxima", wraps=layout._recompute_maxima) as recount:
                    del row
                    gc.collect()
                    layout.natural_width()
                self.assertEqual(recounts, recount.call_count)

    def test_widen(self) -> None:
        """widen() raises PACK widths by index or key, keeps wider ones, and invalidate_widths drops it."""
        layout = TableLayout([Column("PID", key="pid"), Column("Command")], keep_widest=True)
        layout.widen({"pid": 7, 0: 5, 1: 2})
        self.assertEqual((7, 7), layout.widths(30))
        row = layout.row(["1", "a very long command"])
        layout.widen({1: 3})
        self.assertEqual((7, 19), layout.widths(30))
        layout.invalidate_widths()
        self.assertEqual((3, 19), layout.widths(30))
        self.assertIsNotNone(row)

    def test_widen_survives_rows_going(self) -> None:
        """A widened width stays when a free row is collected and when a row leaves the table."""
        table = urwid.Table([Column("A")], [["x"]], keep_widest=True, header=False)
        table.layout.widen({0: 6})
        free = table.layout.row(["y"])
        del free
        gc.collect()
        del table.body[0]
        self.assertEqual((6,), table.layout.widths(10))

    def test_widen_hidden_column_and_redraw(self) -> None:
        """A hidden column keeps a widened width for when it is shown, and a drawn table is laid out again."""
        table = urwid.Table([Column("A"), Column("B")], [["a", "b"]], keep_widest=True, header=False)
        self.assertEqual(["a b"], [line.rstrip() for line in render_text(table, (10, 1))])
        table.layout.widen({0: 4})
        self.assertEqual(["a    b"], [line.rstrip() for line in render_text(table, (10, 1))])
        table.layout.column_order = (1,)
        table.layout.widen({0: 6})
        self.assertEqual((0, 1), table.layout.widths(10))
        table.layout.column_order = (0, 1)
        self.assertEqual((6, 1), table.layout.widths(10))

    def test_widen_refused(self) -> None:
        """widen() changes nothing and raises for a layout without keep_widest, a column not PACK, or a bad width."""
        columns = [Column("PID"), Column("Fixed", width=5), Column("W", width=(WEIGHT, 1))]
        for label, keep_widest, widths, error in (
            ("without keep_widest", False, {0: 7}, urwid.TableError),
            ("a given width", True, {0: 7, 1: 9}, urwid.TableError),
            ("a weighted column", True, {0: 7, 2: 9}, urwid.TableError),
            ("negative", True, {0: -1}, urwid.TableError),
            ("bool", True, {0: True}, urwid.TableError),
            ("unknown column", True, {0: 7, "nope": 3}, IndexError),
        ):
            with self.subTest(label):
                layout = TableLayout(columns, keep_widest=keep_widest)
                with self.assertRaises(error):
                    layout.widen(widths)
                self.assertEqual((3, 5, 20), layout.widths(30))

    def test_focused_edit_does_not_widen(self) -> None:
        """Focusing an Edit cell does not change the width of its column."""
        layout = TableLayout([Column(width=(WEIGHT, 1)), Column()])
        row = layout.row([urwid.Edit("", "abc"), "x"])
        before = render_text(row, (10,))
        self.assertEqual(before, render_text(row, (10,), focus=True))
        self.assertEqual((8, 1), layout.widths(10))

    def test_table_text_measures_itself(self) -> None:
        """set_text on a text cell the layout made re-measures its column, on screen and off."""
        for attr in (None, "col"):
            with self.subTest(attr=attr):
                layout = TableLayout([Column(attr=attr), Column()])
                first = layout.row(["a", "x"])
                second = layout.row(["b", "y"])
                pile = urwid.Pile([first, second])
                self.assertEqual(["a x", "b y"], render_text(pile, (3,)))
                typing.cast("urwid.Text", first.cells[0]).set_text("wide")
                self.assertEqual(["wide x", "b    y"], render_text(pile, (6,)))
                typing.cast("urwid.Text", first.cells[0]).set_text("a")
                self.assertEqual(["a x   ", "b y   "], render_text(pile, (6,)))

                off_screen = layout.row(["c", "z"])
                typing.cast("urwid.Text", off_screen.cells[0]).set_text("offscreen")
                self.assertEqual(["a         x", "b         y"], render_text(pile, (11,)))
                self.assertIsNotNone(off_screen)

        with self.subTest("a column left out of the order"):
            layout = TableLayout([Column(), Column()])
            row = layout.row(["a", "x"])
            layout.column_order = (1,)
            typing.cast("urwid.Text", row.cells[0]).set_text("wide")
            layout.column_order = (0, 1)
            self.assertEqual(["wide x"], render_text(row, (6,)))

    def test_shared_table_text_updates_all_columns(self) -> None:
        """A generated text cell reused in another column keeps both widths current."""
        layout = TableLayout([Column(), Column()])
        first = layout.row(["a", "x"])
        second = layout.row([first.cells[0], first.cells[0]])
        pile = urwid.Pile([first, second])
        self.assertEqual(["a x", "a a"], render_text(pile, (3,)))
        typing.cast("urwid.Text", first.cells[0]).set_text("wide")
        self.assertEqual((4, 4), layout.widths(9))
        self.assertEqual(["wide x   ", "wide wide"], render_text(pile, (9,)))
        typing.cast("urwid.Text", first.cells[0]).set_text("a")
        self.assertEqual((1, 1), layout.widths(3))
        self.assertEqual(["a x", "a a"], render_text(pile, (3,)))

    def test_shared_table_text_survives_removed_row(self) -> None:
        """Removing and collecting a borrowing row does not steal the original cell's updates."""
        table = urwid.Table([Column()], [["a"]], header=False)
        original = table.body[0]
        borrowed = table.layout.row([original.cells[0]])
        table.body.append(borrowed)
        self.assertEqual(["a         ", "a         "], render_text(table, (10, 2)))
        table.body.pop()
        del borrowed
        gc.collect()
        typing.cast("urwid.Text", original.cells[0]).set_text("long text")
        self.assertEqual((9,), table.layout.widths(10))
        self.assertEqual(["long text "], render_text(table, (10, 1)))

    def test_shared_table_text_updates_other_layout(self) -> None:
        """Reusing a generated cell in another layout updates each independent maximum."""
        layout = TableLayout([Column()])
        first = layout.row(["a"])
        other = TableLayout([Column()])
        second = other.row([first.cells[0]])
        typing.cast("urwid.Text", first.cells[0]).set_text("wide")
        self.assertEqual((4,), layout.widths(10))
        self.assertEqual((4,), other.widths(10))
        self.assertEqual(["wide"], render_text(first, (4,)))
        self.assertEqual(["wide"], render_text(second, (4,)))

    def test_caller_widget_needs_invalidate_widths(self) -> None:
        """A caller's text widget changed in place keeps the old width until invalidate_widths()."""
        layout = TableLayout([Column(), Column()])
        cell = urwid.Text("a", wrap=urwid.CLIP)
        pile = urwid.Pile([layout.row([cell, "x"]), layout.row(["b", "y"])])
        self.assertEqual(["a x", "b y"], render_text(pile, (3,)))
        cell.set_text("wide")
        self.assertEqual(["w x", "b y"], render_text(pile, (3,)))
        layout.invalidate_widths()
        self.assertEqual(["wide x", "b    y"], render_text(pile, (6,)))

    def test_canvases_redrawn_after_width_change(self) -> None:
        """Canvases rendered at the old widths are not reused once a wider row arrives."""
        layout = TableLayout([Column(), Column()])
        rows = [layout.row(["a", "x"]), layout.row(["b", "y"])]
        pile = urwid.Pile(rows)
        old = pile.render((8,))
        self.assertEqual([b"a x     ", b"b y     "], old.text)
        wider = layout.row(["ccc", "z"])
        self.assertEqual(["a   x   ", "b   y   "], render_text(pile, (8,)))
        layout.column_order = (1, 0)
        self.assertEqual(["x a     ", "y b     "], render_text(pile, (8,)))
        del wider

    def test_allocation_cache_bounded(self) -> None:
        """The layout keeps the widths of the two most recent maxcol values."""
        layout = TableLayout([Column(width=(WEIGHT, 1))])
        for maxcol in range(10):
            layout.widths(maxcol)
        self.assertEqual([8, 9], sorted(layout._allocations))
        layout.widths(8)
        layout.widths(20)
        self.assertEqual([8, 20], sorted(layout._allocations))

    def test_check_flow_sizing(self) -> None:
        """A row renders the rows its rows() reports, a span row as well."""
        layout = TableLayout([Column(), Column(width=(WEIGHT, 1)), Column(width=3)])
        check_flow_sizing(layout.row(["abc", urwid.Edit("", "x"), "d"]))
        check_flow_sizing(layout.row(["whole row"], span=True))

    def test_attribute_redraws(self) -> None:
        """Setting attr or focus_attr on a rendered row redraws it as a row built with the value."""
        layout = TableLayout([Column(), Column()])
        for name, value in (("attr", {None: "a"}), ("focus_attr", {None: "f"})):
            with self.subTest(name):
                row = layout.row(["a", "b"])
                old = render_runs(row, (5,), focus=True)
                setattr(row, name, value)
                self.assertNotEqual(old, render_runs(row, (5,), focus=True))
                self.assertEqual(
                    render_runs(layout.row(["a", "b"], **{name: value}), (5,), focus=True),
                    render_runs(row, (5,), focus=True),
                )
                self.assertEqual(value, getattr(row, name))

    def test_row_attributes(self) -> None:
        """The attr and focus_attr maps apply to the row, and a dict maps the cells' own attributes."""
        layout = TableLayout([Column(), Column()])
        row = layout.row([("cell", "a"), "b"], attr={None: "row", "cell": "row cell"}, focus_attr="focus")
        self.assertEqual([[(urwid.LayeredAttr("row cell", "row"), "a"), ("row", " b")]], render_runs(row, (3,)))
        self.assertEqual(
            [[(urwid.LayeredAttr("cell", "focus"), "a"), ("focus", " b")]], render_runs(row, (3,), focus=True)
        )
        row.attr = None
        self.assertEqual([[("cell", "a"), (None, " b")]], render_runs(row, (3,)))
        self.assertIsNone(row.index)

        with self.subTest("column attr"):
            layout = TableLayout([Column(attr="col"), Column()])
            row = layout.row(["a", "b"])
            self.assertEqual([[("col", "a"), (None, " b")]], render_runs(row, (3,)))
            self.assertNotIsInstance(row.cells[0], urwid.AttrMap)
            self.assertEqual("a", typing.cast("urwid.Text", row.cells[0]).text)
            row.attr = "row"
            row.focus_attr = {None: "focus", "col": "col focus"}
            self.assertEqual([[(urwid.LayeredAttr("col", "row"), "a"), ("row", " b")]], render_runs(row, (3,)))
            self.assertEqual(
                [[(urwid.LayeredAttr("col focus", "focus"), "a"), ("focus", " b")]], render_runs(row, (3,), focus=True)
            )

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting")
    def test_dropped_row_not_measured(self) -> None:
        """A row the caller dropped is not kept alive, and its width stops counting."""
        layout = TableLayout([Column(), Column()])
        layout.row(["a", "x"])
        kept = layout.row(["b", "y"])
        dropped = layout.row(["wide", "z"])
        self.assertEqual((4, 1), layout.widths(10))
        ref = weakref.ref(dropped)
        del dropped
        gc.collect()
        self.assertIsNone(ref())
        self.assertEqual(3, layout.natural_width())
        self.assertIsNotNone(kept)

    def test_measured_once(self) -> None:
        """Cells are packed when their row is built; renders and keys do not pack them again."""
        layout = TableLayout([Column(), Column()])
        cells = [CountingText("a"), CountingText("bb")]
        row = layout.row([cells[0], cells[1]])
        pile = urwid.Pile([row, layout.row(["c", "d"])])
        self.assertEqual([1, 1], [cell.packs for cell in cells])
        for maxcol in range(100):
            urwid.CanvasCache.clear()
            pile.render((5 + maxcol % 3,), focus=True)
            pile.keypress((5,), "down")
        self.assertEqual([1, 1], [cell.packs for cell in cells])
        layout.invalidate_widths()
        self.assertEqual([2, 2], [cell.packs for cell in cells])

    def test_invalidation_reaches_rendered_rows_only(self) -> None:
        """A width change invalidates the row columns laid out since the last change and no other."""
        layout = TableLayout([Column(), Column()])
        rows = [layout.row([str(i), "x"]) for i in range(5)]
        for row in rows[:2]:
            row.render((10,))
        invalidated: list[int] = []
        for i, row in enumerate(rows):
            original = row._w._invalidate
            row._w._invalidate = lambda i=i, original=original: (invalidated.append(i), original())[1]  # type: ignore[method-assign]
        layout.row(["wider", "x"])
        self.assertEqual([0, 1], sorted(invalidated))


if __name__ == "__main__":
    unittest.main()
