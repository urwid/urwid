"""Tests of Table, TableRow and TableLayout."""

from __future__ import annotations

import gc
import math
import signal
import sys
import typing
import unittest
import weakref
from unittest import mock

import urwid
from tests.util import SelectableText
from urwid.testing import check_flow_sizing, check_sizing, click, press, render_runs, render_text
from urwid.widget import TableLayout
from urwid.widget import table as table_module

if typing.TYPE_CHECKING:
    from collections.abc import Hashable

PACK = urwid.PACK
WEIGHT = urwid.WEIGHT
Column = urwid.TableColumn


class CountingText(urwid.Text):
    """Text that counts its ``pack()`` calls."""

    def __init__(self, markup: str) -> None:
        """Create the text with a zero call count."""
        super().__init__(markup)
        self.packs = 0

    def pack(self, size=None, focus=False):
        """Count the call and pack as Text does."""
        self.packs += 1
        return super().pack(size, focus)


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


class TableTest(unittest.TestCase):
    """Tests of the Table widget."""

    columns: typing.ClassVar[list[urwid.TableColumn]] = [Column("Name"), Column("N", align=urwid.RIGHT)]

    def make(self, rows: int = 3, **kwargs: typing.Any) -> urwid.Table:
        """Return a two-column table of *rows* rows."""
        return urwid.Table(self.columns, [[f"r{i}", str(i)] for i in range(rows)], **kwargs)

    def test_sizing(self) -> None:
        """A table renders the size it reports in each sizing mode it offers, empty as well."""
        for kwargs in (
            {},
            {"header": False},
            {"max_rows": 2},
            {"scrollbar": True},
            {"scrollbar": None},
            {"footer": ["t"], "header_drop": 2, "footer_drop": 1},
        ):
            with self.subTest(**kwargs):
                table = self.make(**kwargs)
                self.assertEqual(frozenset((urwid.BOX, urwid.FLOW, urwid.FIXED)), table.sizing())
                check_sizing(table, cols=20, rows=4)
        weighted = urwid.Table([Column(width=(WEIGHT, 1))], [["a"]])
        self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), weighted.sizing())
        check_sizing(weighted, cols=20, rows=4)
        empty = urwid.Table(self.columns)
        check_sizing(empty, cols=20, rows=4)

    def test_header_and_body_aligned(self) -> None:
        """The header and the rows share the column widths in every sizing mode."""
        table = self.make()
        table.body.append(["longer", "123"])
        self.assertEqual(
            ["Name     N", "r0       0", "r1       1", "r2       2", "longer 123"], render_text(table, (10,))
        )
        self.assertEqual(["Name     N", "r0       0", "r1       1"], render_text(table, (10, 3)))
        self.assertEqual((10, 5), table.pack(()))
        self.assertEqual(render_text(table, (10,)), render_text(table, ()))

        with self.subTest("in a column order"):
            table.footer = ["sum", "9"]
            table.layout.column_order = (1, 0)
            expected = ["  N Name  ", "  0 r0    ", "  1 r1    ", "  2 r2    ", "123 longer", "  9 sum   "]
            self.assertEqual(expected, render_text(table, (10,)))
            self.assertEqual((10, 6), table.pack(()))

    def test_column_order_keeps_focus_and_view(self) -> None:
        """A change of the order keeps the focused row and cell and the scroll position, and sends no signal."""
        table = urwid.Table(
            [Column("A", width=2), Column("B", width=2)],
            [[urwid.Edit("", f"a{i}"), urwid.Edit("", f"b{i}", edit_pos=0)] for i in range(10)],
        )
        size = (10, 4)
        table.focus_position = 7
        table.focus.focus_position = 1
        self.assertEqual(["A  B      ", "a6 b6     ", "a7 b7     ", "a8 b8     "], render_text(table, size, focus=True))
        self.assertEqual((3, 2), table.get_cursor_coords(size))
        events: list[tuple[int | None, int | None]] = []
        urwid.connect_signal(table, "focus changed", lambda _w, old, new: events.append((old, new)))
        table.layout.column_order = (1, 0)
        self.assertEqual(["B  A      ", "b6 a6     ", "b7 a7     ", "b8 a8     "], render_text(table, size, focus=True))
        self.assertEqual([7, 1], table.get_focus_path())
        self.assertEqual((0, 2), table.get_cursor_coords(size))
        self.assertEqual([], events)

    def test_no_header(self) -> None:
        """Without a header the rows start at the top."""
        table = self.make(header=False)
        self.assertEqual(["r0 0", "r1 1", "r2 2"], render_text(table, (4,)))

    def test_header_attr_and_label_width(self) -> None:
        """A label widens its column, and header_attr alone maps the header, without the column attr."""
        for attr in (None, "col"):
            with self.subTest(attr=attr):
                table = urwid.Table([Column("Long label", attr=attr), Column("x")], [["a", "b"]], header_attr="head")
                self.assertEqual([("head", "Long label x")], render_runs(table, (12,))[0])

    def test_footer(self) -> None:
        """The footer shares the column widths, widens its column, and stays below the rows in every sizing mode."""
        table = self.make(footer=["Total", "3"])
        self.assertEqual(
            ["Name  N   ", "r0    0   ", "r1    1   ", "r2    2   ", "Total 3   "], render_text(table, (10,))
        )
        self.assertEqual(["Name  N   ", "r0    0   ", "Total 3   "], render_text(table, (10, 3)))
        self.assertEqual((7, 5), table.pack(()))
        self.assertEqual(["Name  N", "r0    0", "r1    1", "r2    2", "Total 3"], render_text(table, ()))
        self.assertEqual(
            ["Name N", "      ", "Sum  0"], render_text(urwid.Table(self.columns, footer=["Sum", "0"]), (6, 3))
        )

    def test_footer_attr_and_text_change(self) -> None:
        """footer_attr alone maps a footer built from cells, and a changed footer text re-measures its column."""
        table = urwid.Table([Column("A", attr="col"), Column("B")], [["a", "b"]], footer=["t", "1"], footer_attr="foot")
        self.assertEqual([("foot", "t 1")], render_runs(table, (3,))[2])
        table.footer.cells[0].set_text("total")
        self.assertEqual(["A     B", "a     b", "total 1"], render_text(table, (7,)))

    def test_footer_row(self) -> None:
        """A row of the layout becomes the footer with its own maps; None removes the footer."""
        table = self.make(header=False)
        footer = table.layout.row(["3 rows"], span=True, attr="note")
        table.footer = footer
        self.assertIs(footer, table.footer)
        self.assertEqual([("note", "3 rows")], render_runs(table, (6,))[3])
        table.footer = None
        self.assertIsNone(table.footer)
        self.assertEqual(["r0 0", "r1 1", "r2 2"], render_text(table, (4,)))

    def test_footer_released_row(self) -> None:
        """A row removed from the body counts in the PACK widths again once it becomes the footer."""
        table = urwid.Table([Column()], [["x"], ["a very long cell"]], header=False)
        row = table.body[1]
        del table.body[1]
        self.assertEqual(1, table.layout.natural_width())
        table.footer = row
        self.assertEqual(16, table.layout.natural_width())
        row.cells[0].set_text("an even longer cell")
        self.assertEqual(["x", "an even longer cell"], [line.rstrip() for line in render_text(table, ())])

    def test_footer_rejected(self) -> None:
        """A footer of another layout, a row of the body, and too many cells are rejected; the body takes no footer."""
        table = self.make(footer=["t"])
        footer = table.footer
        for value in (TableLayout(self.columns).row(["x"]), table.body[0], ["a", "b", "c"], "text"):
            with self.subTest(value=value), self.assertRaises(urwid.TableError):
                table.footer = value
        self.assertIs(footer, table.footer)
        with self.assertRaises(urwid.TableError):
            table.body.append(footer)
        with self.assertRaises(urwid.TableError):
            urwid.Table(self.columns, footer=["a", "b", "c"])

    def test_drop_thresholds(self) -> None:
        """A box size that does not fit drops the part with the larger threshold first, then cuts what is left."""
        header = ["Name  N   "]
        footer = ["Tot  45   "]
        rows = [f"r{i}    {i}   " for i in range(10)]
        for kwargs, size, expected in (
            ({}, (10, 4), [*header, *rows[:2], *footer]),
            ({}, (10, 2), [*header, *footer]),
            ({}, (10, 1), header),
            ({"header_drop": 3, "footer_drop": 1}, (10, 4), [*rows[:3], *footer]),
            ({"header_drop": 3, "footer_drop": 1}, (10, 2), [*rows[:1], *footer]),
            ({"header_drop": 3, "footer_drop": 1}, (10, 1), rows[:1]),
            ({"header_drop": 1, "footer_drop": 3}, (10, 4), [*header, *rows[:3]]),
            ({"header_drop": 2, "footer_drop": 2}, (10, 3), [*header, *rows[:2]]),
            ({"header_drop": 2, "footer_drop": 2}, (10, 2), rows[:2]),
            ({"header_drop": 3}, (10, 2), [*rows[:1], *footer]),
            ({"header_drop": 5, "footer_drop": 5}, (10, 12), [*header, *rows, *footer]),
            ({"header_drop": 5, "footer_drop": 5, "max_rows": 2}, (10,), [*header, *rows[:2], *footer]),
        ):
            with self.subTest(size=size, **kwargs):
                table = self.make(10, footer=["Tot", "45"], **kwargs)
                self.assertEqual(expected, render_text(table, size))

    def test_drop_thresholds_keep_short_body(self) -> None:
        """A body whose rows all fit keeps both parts, whatever the thresholds."""
        table = self.make(2, footer=["Tot", "1"], header_drop=5, footer_drop=5)
        self.assertEqual(["Name N", "r0   0", "r1   1", "Tot  1"], render_text(table, (6, 4)))

    def test_drop_threshold_validation(self) -> None:
        """A threshold is None or an int >= 1."""
        for name in ("header_drop", "footer_drop"):
            for value in (0, -1, True, 1.0, "1"):
                with self.subTest(name=name, value=value), self.assertRaises(urwid.TableError):
                    self.make(**{name: value})

    def test_empty(self) -> None:
        """An empty table shows its header, has no focus, and ignores keys and clicks."""
        table = urwid.Table(self.columns)
        self.assertIsNone(table.focus)
        with self.assertRaises(IndexError):
            _ = table.focus_position
        with self.assertRaises(IndexError):
            table.focus_position = 0
        self.assertEqual(["Name N"], render_text(table, (6,)))
        self.assertEqual(["Name N", "      "], render_text(table, (6, 2)))
        self.assertEqual([], render_text(urwid.Table(self.columns, header=False), (6,)))
        self.assertFalse(table.selectable())
        self.assertEqual(["down"], press(table, (6, 3), "down"))
        self.assertFalse(click(table, (6, 3), 0, 1))

    def test_rejected_row_leaves_body(self) -> None:
        """A change with an invalid row raises and leaves the rows as they were."""
        table = self.make()
        other = TableLayout(self.columns).row(["x", "y"])
        before = list(table.body)
        for change in (
            lambda: table.body.append(["a", "b", "c"]),
            lambda: table.body.append(other),
            lambda: table.body.append([urwid.SolidFill()]),
            lambda: table.body.append(table.body[0]),
            lambda: table.body.extend([["ok"], ["a", "b", "c"]]),
            lambda: table.body.__setitem__(slice(0, 1), [table.body[1]]),
            lambda: table.body.__imul__(2),
        ):
            with self.subTest(change=change), self.assertRaises(urwid.TableError):
                change()
            self.assertEqual(before, list(table.body))

    def test_plain_sequence_becomes_row(self) -> None:
        """A sequence appended to the body becomes a row of the table's layout."""
        table = self.make()
        table.body.append(["new", "9"])
        row = table.body[-1]
        self.assertIsInstance(row, urwid.TableRow)
        self.assertIs(table.layout, row.layout)
        self.assertEqual(3, row.index)

    def test_focus_signal(self) -> None:
        """Every focus move sends one signal with the old and the new position; an in-place replacement sends none."""
        table = self.make()
        events: list[tuple[int | None, int | None]] = []
        urwid.connect_signal(table, "focus changed", lambda _w, old, new: events.append((old, new)))
        self.assertEqual(0, table.focus_position)
        self.assertEqual([], press(table, (10, 4), "down"))
        self.assertEqual([(0, 1)], events)

        events.clear()
        table.focus_position = 2
        self.assertEqual([(1, 2)], events)

        events.clear()
        table.body[2] = ["replaced", "7"]
        self.assertEqual([], events)
        self.assertEqual(2, table.focus_position)
        self.assertEqual("replaced", typing.cast("urwid.Text", table.focus.cells[0]).text)

        events.clear()
        del table.body[:]
        self.assertEqual([(2, None)], events)
        self.assertIsNone(table.focus)

        events.clear()
        table.body.extend([["a"], ["b"]])
        self.assertEqual([(None, 1)], events)

    def test_focus_moved_override(self) -> None:
        """A subclass overriding ``_focus_moved`` sees every focus move."""
        moves: list[tuple[int | None, int | None]] = []

        class RecordingTable(urwid.Table):
            def _focus_moved(self, old: int | None, new: int | None) -> None:
                moves.append((old, new))
                super()._focus_moved(old, new)

        table = RecordingTable(self.columns, [["a", "1"], ["b", "2"]])
        table.focus_position = 1
        self.assertEqual([(0, 1)], moves)

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting freeing at once")
    def test_freed_without_collector(self) -> None:
        """A dropped table with rows is freed by reference counting alone, with no collector run."""
        table = self.make()
        ref = weakref.ref(table)
        was_enabled = gc.isenabled()
        gc.disable()
        try:
            del table
            self.assertIsNone(ref())
        finally:
            if was_enabled:
                gc.enable()

    def test_focus_after_removal(self) -> None:
        """Removing the focused row focuses the next one; replacing every row focuses the last new one."""
        table = self.make(5)
        table.focus_position = 2
        del table.body[2]
        self.assertEqual(2, table.focus_position)
        table.body[:] = [["x"], ["y"]]
        self.assertEqual(1, table.focus_position)

    def test_activate(self) -> None:
        """Enter on a row that leaves it unhandled sends activate with the focus position."""
        table = self.make()
        activated: list[int] = []

        def consume(_w: urwid.Table, index: int) -> bool:
            activated.append(index)
            return True

        urwid.connect_signal(table, "activate", consume)
        table.focus_position = 1
        self.assertEqual([], press(table, (10, 4), "enter"))
        self.assertEqual([1], activated)
        self.assertEqual(["x"], press(table, (10, 4), "x"))

    def test_activate_result(self) -> None:
        """Consume the activate key only when a handler returns a true value.

        Every handler runs, whatever the earlier ones returned.
        """
        calls: list[str] = []
        cases: tuple[tuple[str, tuple[object, ...], bool, list[str]], ...] = (
            ("no handler", (), False, []),
            ("None", (None,), False, ["h0"]),
            ("truthy non-bool", (1,), True, ["h0"]),
            ("only the second true", (None, True), True, ["h0", "h1"]),
            ("only the first true", (True, None), True, ["h0", "h1"]),
        )
        for label, results, consumed, expected_calls in cases:
            with self.subTest(label):
                table = self.make()
                for number, result in enumerate(results):
                    urwid.connect_signal(
                        table,
                        "activate",
                        lambda _w, _index, name=f"h{number}", result=result: (calls.append(name), result)[1],
                    )
                for key in ("enter", " "):
                    with self.subTest(key=key):
                        calls.clear()
                        self.assertEqual([] if consumed else [key], press(table, (10, 4), key))
                        self.assertEqual(expected_calls, calls)

    def test_click(self) -> None:
        """A click focuses the row under it and reaches the cell, with or without a column attr; no activate."""
        clicked: list[str] = []
        activated: list[int] = []
        for attr in (None, "col"):
            with self.subTest(attr=attr):
                clicked.clear()
                button = urwid.Button("go", on_press=lambda _b: clicked.append("go"))
                table = urwid.Table([Column("A", attr=attr), Column("B")], [["a", "x"], [button, "y"]])
                urwid.connect_signal(table, "activate", lambda _w, index: activated.append(index))
                self.assertTrue(click(table, (12, 4), 0, 2))
                self.assertEqual(1, table.focus_position)
                click(table, (12, 4), 0, 2, event="mouse release")
                self.assertEqual(["go"], clicked)
                self.assertEqual([], activated)
                self.assertFalse(click(table, (12, 4), 0, 0))
                self.assertEqual(1, table.focus_position)

    def test_cell_widgets_keep_their_keys(self) -> None:
        """A check box cell takes space before the table could send activate, with or without a column attr."""
        activated: list[int] = []
        for attr in (None, "col"):
            with self.subTest(attr=attr):
                check = urwid.CheckBox("c")
                table = urwid.Table([Column("A", attr=attr)], [[check]])
                urwid.connect_signal(table, "activate", lambda _w, index: activated.append(index))
                self.assertEqual([], press(table, (10, 3), " "))
                self.assertTrue(check.state)
                self.assertEqual([], activated)

    def test_edge_reached(self) -> None:
        """A key or a wheel notch that moves nothing at an end of the rows sends that end; others send nothing."""
        size = (10, 4)
        # label, table arguments, start row, keys or a wheel button, the ends sent
        cases: tuple[
            tuple[
                str,
                dict[str, typing.Any],
                int,
                tuple[str, ...] | int,
                list[str],
            ],
            ...,
        ] = (
            ("up at the first row", {}, 0, ("up",), ["top"]),
            ("page up at the first row", {}, 0, ("page up",), ["top"]),
            ("down at the last row", {}, 4, ("down",), ["bottom"]),
            ("page down at the last row", {}, 4, ("page down",), ["bottom"]),
            ("keys that move", {}, 2, ("up", "down", "down"), []),
            ("wheel up at the first row", {}, 0, 4, ["top"]),
            ("wheel down at the last row", {"scrollbar": True}, 4, 5, ["bottom"]),
            ("up to the header of a sortable table", {"sortable": True}, 0, ("up",), ["top"]),
        )
        ends: list[str] = []

        def record(_w: urwid.Table, end: str) -> None:
            ends.append(end)

        for label, kwargs, start, keys, expected in cases:
            with self.subTest(label):
                table = self.make(5, **kwargs)
                table.render(size, focus=True)
                # Moved by keys rather than by focus_position, so that the list box has stored its view offset.
                press(table, size, *(["down"] * start))
                ends.clear()
                urwid.connect_signal(table, "edge reached", record)
                if isinstance(keys, int):
                    click(table, size, 0, 1, button=keys)
                else:
                    press(table, size, *keys)
                self.assertEqual(expected, ends)
        sortable = self.make(5, sortable=True)
        sortable.render(size, focus=True)
        press(sortable, size, "up")
        self.assertEqual(0, sortable.header_column)

    def test_edge_reached_loads_rows(self) -> None:
        """A handler that adds rows at the bottom lets the next key move into them."""
        size = (10, 4)
        table = self.make(2)

        def load(widget: urwid.Table, end: str) -> None:
            if end == "bottom":
                widget.body.extend([[f"r{i}", str(i)] for i in range(len(widget.body), len(widget.body) + 2)])

        urwid.connect_signal(table, "edge reached", load)
        table.focus_position = 1
        table.render(size, focus=True)
        self.assertEqual(["down"], press(table, size, "down"))
        self.assertEqual(4, len(table.body))
        self.assertEqual([], press(table, size, "down"))
        self.assertEqual(2, table.focus_position)

    def test_selectable_rows(self) -> None:
        """Rows of plain text are focusable; rows built not selectable are skipped."""
        table = urwid.Table([Column("A")])
        table.body.extend(
            [table.layout.row(["note"], selectable=False), ["a"], table.layout.row(["sep"], selectable=False), ["b"]]
        )
        table.focus_position = 1
        self.assertEqual([], press(table, (5, 6), "down"))
        self.assertEqual(3, table.focus_position)
        only_notes = urwid.Table([Column("A")], [table.layout.row(["x"], selectable=False)][:0])
        only_notes.body.append(only_notes.layout.row(["x"], selectable=False))
        self.assertEqual(["down"], press(only_notes, (5, 3), "down"))

    def test_max_rows(self) -> None:
        """A flow size shows at most max_rows rows of body, around the focus."""
        table = self.make(10, max_rows=3)
        self.assertEqual(4, table.rows((10,)))
        self.assertEqual(4, len(render_text(table, (10,))))
        table.focus_position = 9
        self.assertEqual(["Name N    ", "r7   7    ", "r8   8    ", "r9   9    "], render_text(table, (10,)))
        short = self.make(2, max_rows=3)
        self.assertEqual(3, short.rows((10,)))

    def test_set_focus_scrolls_as_listbox(self) -> None:
        """``set_focus`` scrolls as :meth:`ListBox.set_focus` does, with and without *coming_from*."""
        size = (3, 5)

        def make_table() -> urwid.Table:
            return urwid.Table([Column("A")], [[f"r{i:02}"] for i in range(22)], header=False)

        listbox = urwid.ListBox([urwid.SelectableIcon(f"r{i:02}", 0) for i in range(22)])
        listbox.render(size, focus=True)

        table = make_table()
        self.assertEqual(["r00", "r01", "r02", "r03", "r04"], render_text(table, size))
        table.set_focus(10, coming_from="above")
        self.assertEqual(["r06", "r07", "r08", "r09", "r10"], render_text(table, size))
        table.set_focus(2, coming_from="below")
        self.assertEqual(["r02", "r03", "r04", "r05", "r06"], render_text(table, size))

        undirected = make_table()
        render_text(undirected, size)
        for position in (10, 2):
            with self.subTest(position=position):
                undirected.focus_position = position
                listbox.set_focus(position)
                self.assertEqual(render_text(listbox, size), render_text(undirected, size))
                self.assertEqual(position, undirected.focus_position)

    def test_set_focus_visible_row_keeps_the_view(self) -> None:
        """A row on screen is focused without scrolling, with and without *coming_from*."""
        for coming_from in (None, "below"):
            with self.subTest(coming_from=coming_from):
                table = urwid.Table([Column("A")], [[f"r{i:02}"] for i in range(22)], header=False)
                table.set_focus(10, coming_from="above")
                render_text(table, (3, 5))
                table.set_focus(7, coming_from)
                self.assertEqual(["r06", "r07", "r08", "r09", "r10"], render_text(table, (3, 5)))
                self.assertEqual(7, table.focus_position)

    def test_set_focus_nested_focus(self) -> None:
        """*coming_from* moves the cursor into a row on screen; every other move keeps the row's focused cell."""
        cases = (
            ("on screen, undirected", 3, None, 1),
            ("on screen, from above", 3, "above", 0),
            ("off screen, undirected", 20, None, 1),
            ("off screen, from above", 20, "above", 1),
        )
        for label, target, coming_from, expected_cell in cases:
            with self.subTest(label):
                table = urwid.Table(
                    [Column("A"), Column("B")],
                    [[urwid.SelectableIcon(f"a{i}", 0), urwid.SelectableIcon(f"b{i}", 0)] for i in range(22)],
                    header=False,
                )
                table.body[target]._w.focus_position = 1
                table.render((10, 5), focus=True)
                table.set_focus(target, coming_from)
                table.render((10, 5), focus=True)
                self.assertEqual(target, table.focus_position)
                self.assertEqual(expected_cell, table.body[target]._w.focus_position)

    def test_set_focus_errors(self) -> None:
        """``set_focus`` rejects a position outside the rows and an unknown *coming_from*."""
        table = self.make()
        with self.assertRaises(IndexError):
            table.set_focus(3)
        with self.assertRaises(urwid.ListBoxError):
            table.set_focus(1, coming_from="left")  # type: ignore[arg-type]

    def test_unfocused_focus_attr_composition(self) -> None:
        """The E12 map is applied over the row's own map, so its keys are the row's mapped attributes."""
        table = urwid.Table(
            [Column("A"), Column("B")],
            [[("cell", "a"), "b"], ["c", "d"]],
            attr={None: "row", "cell": "row cell"},
            unfocused_focus_attr={"row": "row marked", "row cell": "cell marked"},
            header=False,
        )
        self.assertEqual(
            [[(urwid.LayeredAttr("cell marked", "row marked"), "a"), ("row marked", " b")], [("row", "c d")]],
            render_runs(table, (3, 2)),
        )
        table.unfocused_focus_attr = "marked"
        self.assertEqual({None: "marked"}, table.unfocused_focus_attr)

        seen: list[urwid.TableRow] = []

        def by_row(row: urwid.TableRow) -> dict[Hashable, Hashable] | None:
            seen.append(row)
            return None if row.attr is None else {"row": "row by row", "row cell": "cell by row"}

        table.unfocused_focus_attr_func = by_row
        self.assertIs(by_row, table.unfocused_focus_attr_func)
        # a row without its own attr gets None, so the fixed map applies
        self.assertEqual(
            [[(urwid.LayeredAttr("row cell", "row", "marked"), "a"), (urwid.LayeredAttr("row", "marked"), " b")]],
            render_runs(table, (3, 2))[:1],
        )
        self.assertEqual([table.body[0]], seen)
        seen.clear()
        table.body[0] = table.layout.row([("cell", "a"), "b"], attr={None: "row", "cell": "row cell"})
        self.assertEqual(
            [[(urwid.LayeredAttr("cell by row", "row by row"), "a"), ("row by row", " b")], [("row", "c d")]],
            render_runs(table, (3, 2)),
        )
        self.assertEqual([table.body[0]], seen)

    def test_header_never_focused(self) -> None:
        """Up from the first row leaves the key unhandled, and a click on the header changes nothing."""
        table = self.make()
        self.assertEqual(["up"], press(table, (10, 4), "up"))
        self.assertFalse(click(table, (10, 4), 0, 0))
        self.assertEqual(0, table.focus_position)

    def test_footer_never_focused(self) -> None:
        """Down from the last row leaves the key unhandled, and a click on the footer changes nothing."""
        for size in ((10, 5), (10,)):
            with self.subTest(size=size):
                table = self.make(footer=["t"])
                table.focus_position = 2
                self.assertEqual(["down"], press(table, size, "down"))
                self.assertFalse(click(table, size, 0, 4))
                self.assertEqual(2, table.focus_position)
                click(table, size, 0, 2)
                self.assertEqual(1, table.focus_position)

    def test_overlay_pack(self) -> None:
        """An Overlay sizes itself to the table's natural width and rows."""
        table = self.make()
        overlay = urwid.Overlay(table, urwid.SolidFill("."), urwid.CENTER, PACK, urwid.MIDDLE, PACK)
        self.assertEqual(
            ["..........", "..Name N..", "..r0   0..", "..r1   1..", "..r2   2..", ".........."],
            render_text(overlay, (10, 6)),
        )

    def test_row_attr(self) -> None:
        """row_attr runs per render with the row's index, and again for the rows from a change on."""
        calls: list[int] = []

        def stripes(index: int, data: typing.Any) -> Hashable:
            calls.append(index)
            if data == "error":
                return None
            return "even" if index % 2 == 0 else "odd"

        table = urwid.Table([Column("A")], [["a"], ["b"], ["c"]], header=False, row_attr=stripes)
        table.body[1].attr = "error attr"
        table.body[1].data = "error"
        table.focus_position = 0
        table.body[0].focus_attr = "focus"

        # the last canvas is kept, as a screen showing it does, so that rows which did not change reuse theirs
        shown: list[urwid.Canvas] = []

        def attrs() -> list[Hashable]:
            shown[:] = [table.render((1, len(table.body)), focus=True)]
            return [runs[0][0] for runs in render_runs(table, (1, len(table.body)), focus=True)]

        self.assertEqual(["focus", "error attr", "even"], attrs())
        for change, expected, first in (
            (lambda: table.body.insert(0, ["new"]), ["even", "focus", "error attr", "odd"], 0),
            (lambda: table.body.append(["end"]), ["even", "focus", "error attr", "odd", "even"], 4),
            (lambda: table.body.__delitem__(2), ["even", "focus", "even", "odd"], 2),
            (lambda: table.body.__setitem__(3, ["x"]), ["even", "focus", "even", "odd"], 3),
        ):
            with self.subTest(change=change):
                attrs()
                calls.clear()
                change()
                self.assertEqual(expected, attrs())
                self.assertTrue(calls)
                self.assertGreaterEqual(min(calls), first)
                self.assertEqual(list(range(len(table.body))), [row.index for row in table.body])

        calls.clear()
        table.row_attr = lambda index, data: "all"
        self.assertEqual(["all", "focus", "all", "all"], attrs())

        # data changed in place keeps the cached row until the row is invalidated
        record = {"attr": "old"}
        table.body[2].data = record
        table.row_attr = lambda index, data: data["attr"] if isinstance(data, dict) else "all"
        self.assertEqual(["all", "focus", "old", "all"], attrs())
        record["attr"] = "new"
        self.assertEqual(["all", "focus", "old", "all"], attrs())
        table.body[2].invalidate()
        self.assertEqual(["all", "focus", "new", "all"], attrs())

    def test_accessors(self) -> None:
        """Replacing the whole body replaces the rows, and the settings read back as given."""
        stripes = typing.cast("typing.Any", lambda index, data: None)
        table = self.make(max_rows=2, row_attr=stripes)
        self.assertEqual(2, table.max_rows)
        self.assertIs(stripes, table.row_attr)
        table.body[:] = [["x", "1"], ["y", "2"]]
        self.assertEqual(["x", "y"], [typing.cast("urwid.Text", row.cells[0]).text for row in table.body])
        self.assertEqual((10, 3), table.pack((10,)))
        self.assertEqual((10, 2), table.pack((10, 2)))
        for max_rows in (-1, 1.5, True):
            with self.subTest(max_rows=max_rows), self.assertRaises(urwid.TableError):
                self.make(max_rows=max_rows)

    def test_set_selectable(self) -> None:
        """A row made not selectable is skipped by the focus moves."""
        table = self.make()
        table.body[1].set_selectable(False)
        self.assertFalse(table.body[1].selectable())
        self.assertEqual([], press(table, (10, 4), "down"))
        self.assertEqual(2, table.focus_position)

    def test_row_assigned_again(self) -> None:
        """Assigning a row to its own place keeps it registered and reruns row_attr for it."""
        table = urwid.Table([Column("A")], [["a"], ["b"]], header=False, row_attr=lambda index, data: data)
        row = table.body[1]
        self.assertEqual([None, None], [runs[0][0] for runs in render_runs(table, (1, 2))])
        row.data = "changed"
        table.body[1] = table.body[1]
        self.assertIs(row, table.body[1])
        self.assertEqual(1, row.index)
        self.assertEqual([None, "changed"], [runs[0][0] for runs in render_runs(table, (1, 2))])
        typing.cast("urwid.Text", row.cells[0]).set_text("wider")
        self.assertEqual((5,), table.layout.widths(9))

    def test_removed_row_has_no_index(self) -> None:
        """A removed row has no index, and the others are numbered again after a removal or a reordering."""
        table = self.make()
        row = table.body.pop(0)
        self.assertIsNone(row.index)
        self.assertEqual([0, 1], [r.index for r in table.body])
        table.body.reverse()
        self.assertEqual([0, 1], [r.index for r in table.body])
        table.body.append(row)
        self.assertEqual(2, row.index)

    def test_removed_row_widths(self) -> None:
        """A removed row stops counting; a removed row that held a column's maximum narrows it."""
        table = self.make()
        table.body.append(["much longer", "1"])
        self.assertEqual((11, 1), table.layout.widths(20))
        cells = [CountingText(str(i)) for i in range(3)]
        for row, cell in zip(list(table.body)[:3], cells, strict=True):
            table.body[row.index] = [cell, "x"]
        packs = [cell.packs for cell in cells]
        del table.body[0]
        self.assertEqual(packs, [cell.packs for cell in cells])
        del table.body[-1]
        self.assertEqual((4, 1), table.layout.widths(20))

    def test_hidden_focused_cell(self) -> None:
        """A cell hidden by a resize keeps the focus and gets it back visible after the resize back."""
        table = urwid.Table(
            [Column("A", width=4), Column("B", min_width=4)],
            [[SelectableText("a"), urwid.Edit("", "bbbb", edit_pos=0)]],
            header=False,
        )
        row = table.body[0]
        row._w.focus_position = 1
        self.assertEqual((5, 0), table.get_cursor_coords((9, 1)))
        self.assertEqual(["a   "], render_text(table, (4, 1), focus=True))
        self.assertIsNone(table.get_cursor_coords((4, 1)))
        self.assertEqual(1, row._w.focus_position)
        self.assertEqual((5, 0), table.get_cursor_coords((9, 1)))
        self.assertEqual(1, row._w.focus_position)

    def test_budget(self) -> None:
        """BOX render and keys walk the visible rows only, and an append measures the new row only."""
        cells = [CountingText(str(i)) for i in range(2000)]
        table = urwid.Table([Column("N")], [[cell] for cell in cells])
        self.assertEqual({1}, {cell.packs for cell in cells})
        table.focus_position = 0
        for _ in range(100):
            urwid.CanvasCache.clear()
            table.render((10, 5), focus=True)
            table.keypress((10, 5), "down")
            table.keypress((10, 5), "up")
        self.assertEqual({1}, {cell.packs for cell in cells})
        new = CountingText("5")
        table.body.append([new])
        self.assertEqual(1, new.packs)
        self.assertEqual({1}, {cell.packs for cell in cells})

        urwid.CanvasCache.clear()
        with mock.patch.object(table_module._TableColumns, "rows", autospec=True, return_value=1) as rows:
            table.render((10, 5), focus=True)
        self.assertLess(rows.call_count, 50)

    def test_bulk_removal_recomputes_once(self) -> None:
        """Replacing or deleting many rows of equal widths scans the rows once per change, not once per row."""
        table = urwid.Table([Column(), Column()], [["aaaa", "bb"] for _ in range(200)])
        with mock.patch.object(
            TableLayout,
            "_iter_rows",
            autospec=True,
            side_effect=TableLayout._iter_rows,
        ) as iter_rows:
            table.body[:] = [["aaaa", "bb"] for _ in range(200)]
            del table.body[:100]
        self.assertLessEqual(iter_rows.call_count, 2)
        self.assertEqual((4, 2), table.layout.widths(20))

    def make_unsorted(self, **kwargs: typing.Any) -> urwid.Table:
        """Return a sortable two-column table whose rows are not in order of either column."""
        return urwid.Table(
            self.columns,
            [["b", "2"], ["a", "10"], ["c", "1"]],
            **{"sortable": True, **kwargs},
        )

    @staticmethod
    def names(table: urwid.Table) -> list[str]:
        """Return the text of the first cell of each row."""
        return [typing.cast("urwid.Text", row.cells[0]).text for row in table.body]

    @staticmethod
    def labels(table: urwid.Table) -> list[str]:
        """Return the text of each header label."""
        header = table._header
        assert header is not None
        return [typing.cast("urwid.Text", cell).text for cell in header.cells]

    def test_not_sortable_header_inert(self) -> None:
        """Without sortable the header sends nothing, never takes the focus and shows no mark."""
        table = self.make()
        activated: list[int] = []
        urwid.connect_signal(table, "header activated", lambda _w, column: (activated.append(column), True)[1])
        self.assertFalse(table.sortable)
        self.assertFalse(click(table, (10, 4), 0, 0))
        self.assertEqual(["up"], press(table, (10, 4), "up"))
        self.assertEqual([], activated)
        self.assertIsNone(table.header_column)
        with self.assertRaises(urwid.TableError):
            table.header_column = 0
        table.focus_position = 2
        table.sort(1, reverse=True)
        self.assertEqual(["r2", "r1", "r0"], self.names(table))
        self.assertEqual((1, True), (table.sort_column, table.sort_reverse))
        self.assertEqual(["Name", "N"], self.labels(table))
        self.assertEqual(0, table.focus_position)

    def test_sortable_options_validated(self) -> None:
        """A sortable table needs a header; sort_marks and header_focus_attr are checked even when unused."""
        kwargs: dict[str, typing.Any]
        for kwargs in (
            {"sortable": True, "header": False},
            {"sort_marks": ("^",)},
            {"sort_marks": ["^", "v"]},
            {"sort_marks": ("^", 1)},
            {"header_focus_attr": {"a": []}},
        ):
            with self.subTest(**kwargs), self.assertRaises(urwid.TableError):
                self.make(**kwargs)

    def test_sort(self) -> None:
        """Sort by the text of a column or by a key, keeping the focus on the same row."""
        table = self.make_unsorted()
        events: list[tuple[int | None, int | None]] = []
        urwid.connect_signal(table, "focus changed", lambda _w, old, new: events.append((old, new)))
        focused = table.body[1]
        table.focus_position = 1
        events.clear()
        cases: tuple[tuple[str, dict[str, typing.Any], list[str], int | None, bool], ...] = (
            ("by text", {"column": 0}, ["a", "b", "c"], 0, False),
            ("by text, reversed", {"column": 0, "reverse": True}, ["c", "b", "a"], 0, True),
            ("numbers as text", {"column": 1}, ["c", "a", "b"], 1, False),
            (
                "by key with a column",
                {"column": 1, "key": lambda row: int(row.cells[1].text)},
                ["c", "b", "a"],
                1,
                False,
            ),
            ("by key alone", {"key": lambda row: row.cells[0].text, "reverse": True}, ["c", "b", "a"], None, True),
        )
        for label, kwargs, expected, column, reverse in cases:
            with self.subTest(label):
                table.sort(**kwargs)
                self.assertEqual(expected, self.names(table))
                self.assertEqual((column, reverse), (table.sort_column, table.sort_reverse))
                self.assertIs(focused, table.focus)
                self.assertEqual(table.focus_position, focused.index)
        self.assertEqual([(1, 0), (0, 2), (2, 1), (1, 2)], events)

        for label, columns in (
            ("by an explicit key", [Column("Name"), Column("Bytes", key="size")]),
            ("by a key from the label", [Column("Name"), Column("Size")]),
        ):
            with self.subTest(label):
                keyed = urwid.Table(columns, [["b", "2"], ["a", "10"], ["c", "1"]], sortable=True)
                keyed.sort("size")
                self.assertEqual(["c", "a", "b"], self.names(keyed))
                self.assertEqual(1, keyed.sort_column)
                keyed.sort("size", key=lambda row: int(row.cells[1].text))
                self.assertEqual(["c", "b", "a"], self.names(keyed))
                self.assertEqual([columns[0].label, f"{columns[1].label} ^"], self.labels(keyed))

    def test_sort_hidden_column(self) -> None:
        """A column left out of the order sorts, and shows its mark once it is shown again."""
        table = self.make_unsorted()
        table.layout.column_order = (0,)
        table.sort(1)
        self.assertEqual(["c", "a", "b"], self.names(table))
        self.assertEqual(1, table.sort_column)
        table.layout.column_order = (1, 0)
        self.assertEqual(["N ^ Name  ", "  1 c     ", " 10 a     ", "  2 b     "], render_text(table, (10,)))

    def test_sort_errors(self) -> None:
        """A sort that cannot be made leaves the rows, the state and the mark as they were."""
        table = self.make_unsorted()
        table.body.append(table.layout.row(["span"], span=True))
        table.body.append([urwid.Button("x"), "3"])
        table.sort(1, key=lambda row: row.index)
        before = (list(table.body), table.sort_column, table.sort_reverse, self.labels(table))

        def failing(_row: urwid.TableRow) -> int:
            raise ZeroDivisionError

        cases: tuple[tuple[str, dict[str, typing.Any], type[Exception]], ...] = (
            ("neither column nor key", {}, urwid.TableError),
            ("column out of range", {"column": 2}, IndexError),
            ("negative column", {"column": -1}, IndexError),
            ("bool column", {"column": True}, IndexError),
            ("unknown key", {"column": "size"}, IndexError),
            ("span row and widget cell", {"column": 0}, urwid.TableError),
            ("widget cell", {"column": 0, "key": None}, urwid.TableError),
            ("raising key", {"column": 0, "key": failing}, ZeroDivisionError),
            ("keys that do not compare", {"column": 0, "key": lambda row: row.data if row.span else 1}, TypeError),
        )
        for label, kwargs, error in cases:
            with self.subTest(label), self.assertRaises(error):
                table.sort(**kwargs)
            self.assertEqual(before, (list(table.body), table.sort_column, table.sort_reverse, self.labels(table)))
        del table.body[3]
        with self.assertRaisesRegex(urwid.TableError, "row 3: column 0 has no text"):
            table.sort(0)

        for column in (True, 1.0):
            with self.subTest("a bool or a float names no column", column=column):
                keyed = urwid.Table([Column("A"), Column("B")], [["a", "b"]], sortable=True)
                with self.assertRaises(IndexError):
                    keyed.sort(column)
                self.assertIsNone(keyed.sort_column)

    def test_sort_state_seen_by_handlers(self) -> None:
        """A "modified" or "focus changed" handler reads the new state and mark; a raising one keeps them."""
        table = self.make_unsorted()
        seen: list[tuple[str, int | None, bool, list[str]]] = []

        def record(name: str) -> None:
            seen.append((name, table.sort_column, table.sort_reverse, self.labels(table)))

        urwid.connect_signal(table.body, "modified", lambda: record("modified"))
        urwid.connect_signal(table, "focus changed", lambda _w, _old, _new: record("focus changed"))
        table.sort(0, reverse=True)
        self.assertEqual(
            [
                ("modified", 0, True, ["Name v", "N"]),
                ("focus changed", 0, True, ["Name v", "N"]),
            ],
            seen,
        )

        def fail() -> None:
            raise ZeroDivisionError

        urwid.connect_signal(table.body, "modified", fail)
        with self.assertRaises(ZeroDivisionError):
            table.sort(1)
        self.assertEqual(["c", "a", "b"], self.names(table))
        self.assertEqual((1, False, ["Name", "N ^"]), (table.sort_column, table.sort_reverse, self.labels(table)))

    def test_sort_marks(self) -> None:
        """The sorted column's label carries the mark of its direction, and its PACK width follows the mark."""
        table = self.make_unsorted()
        self.assertEqual(["Name  N   ", "b     2   ", "a    10   ", "c     1   "], render_text(table, (10,)))
        table.sort(1)
        self.assertEqual(["Name N ^  ", "c      1  ", "a     10  ", "b      2  "], render_text(table, (10,)))
        table.sort(0, reverse=True)
        self.assertEqual(["Name v  N ", "c       1 ", "b       2 ", "a      10 "], render_text(table, (10,)))
        table.sort(key=lambda row: row.index)
        self.assertEqual(["Name  N   ", "c     1   ", "b     2   ", "a    10   "], render_text(table, (10,)))
        for marks, expected in (
            (None, ["Name", "N"]),
            (("+", "-"), ["Name", "N+"]),
            ((urwid.ScrollBar.Symbols.ARROW_TRIANGLE_UP, "v"), ["Name", "N▲"]),
        ):
            with self.subTest(marks=marks):
                marked = self.make_unsorted(sort_marks=marks)
                marked.sort(1)
                self.assertEqual(expected, self.labels(marked))

    def test_forget_header_column(self) -> None:
        """Up returns to the label used last, until forget_header_column() starts over at the first visible one."""
        table = urwid.Table([Column("A", width=3), Column("B", width=2)], [["a", "b"]], sortable=True)
        size = (10, 2)
        press(table, size, "up", "right", "down")
        self.assertIsNone(table.header_column)
        press(table, size, "up")
        self.assertEqual(1, table.header_column)
        table.forget_header_column()
        self.assertIsNone(table.header_column)
        press(table, size, "up")
        self.assertEqual(0, table.header_column)

        with self.subTest("the header gives the focus back"):
            press(table, size, "right")
            table.forget_header_column()
            self.assertIsNone(table.header_column)
            self.assertEqual(["up"], press(table, size, "up", "up"))
            self.assertEqual(0, table.header_column)

    def test_header_click(self) -> None:
        """A press of button 1 on a label sends its column; a handler's true result consumes it."""
        table = urwid.Table([Column("A", width=3), Column("B", width=2)], [["a", "b"]], sortable=True)
        activated: list[int] = []
        self.assertFalse(click(table, (10, 2), 0, 0))
        self.assertEqual(0, table.header_column)
        urwid.connect_signal(table, "header activated", lambda _w, column: (activated.append(column), True)[1])
        for col, column in ((0, 0), (2, 0), (3, None), (4, 1), (5, 1), (6, None), (9, None)):
            with self.subTest(col=col):
                activated.clear()
                self.assertEqual(column is not None, click(table, (10, 2), col, 0))
                self.assertEqual([] if column is None else [column], activated)
        self.assertEqual(1, table.header_column)
        for kwargs in ({"button": 3}, {"event": "mouse release"}, {"event": "mouse drag"}):
            with self.subTest(**kwargs):
                self.assertFalse(click(table, (10, 2), 0, 0, **kwargs))
        self.assertEqual([], activated)
        self.assertEqual(1, table.header_column)

    def test_header_click_scrollbar(self) -> None:
        """A click on the scrollbar column sends nothing; on the left side the labels start after it."""
        sides: tuple[tuple[typing.Literal["left", "right"], int, int], ...] = (("right", 0, 2), ("left", 1, 0))
        for side, label_col, bar_col in sides:
            with self.subTest(side=side):
                table = urwid.Table([Column("A")], [["a"]] * 5, sortable=True, scrollbar=True, scrollbar_side=side)
                activated: list[int] = []
                urwid.connect_signal(table, "header activated", lambda _w, column, a=activated: a.append(column))
                click(table, (3, 3), bar_col, 0)
                click(table, (3, 3), label_col, 0)
                self.assertEqual([0], activated)
                self.assertEqual((label_col, 0), table.get_cursor_coords((3, 3)))

    def test_header_click_empty_table(self) -> None:
        """A click on the header of an empty table sends the signal and focuses nothing."""
        table = urwid.Table(self.columns, sortable=True)
        activated: list[int] = []
        urwid.connect_signal(table, "header activated", lambda _w, column: activated.append(column))
        self.assertFalse(click(table, (10, 3), 5, 0))
        self.assertEqual([1], activated)
        self.assertIsNone(table.header_column)
        self.assertIsNone(table.get_cursor_coords((10, 3)))
        with self.assertRaises(urwid.TableError):
            table.header_column = 0

    def test_header_keys(self) -> None:
        """Up at the first row focuses the header, which takes left, right, activate and down."""
        cases: tuple[tuple[str, dict[str, typing.Any], tuple[str, ...], list[str], int | None, list[int]], ...] = (
            # (label, table options, keys after up, keys returned, header column after, columns activated)
            ("first column", {}, (), [], 0, []),
            ("right", {}, ("right",), [], 1, []),
            ("right at the edge", {}, ("right", "right"), ["right"], 1, []),
            ("left at the edge", {}, ("left",), ["left"], 0, []),
            ("activate", {}, ("right", "enter"), [], 1, [1]),
            ("down", {}, ("down",), [], None, []),
            ("up leaves", {}, ("up",), ["up"], 0, []),
            ("tab without select navigation", {}, ("tab",), ["tab"], 0, []),
            ("tab with select navigation", {"select_navigation": True}, ("tab",), [], None, []),
            ("shift tab leaves", {"select_navigation": True}, ("shift tab",), ["shift tab"], 0, []),
            ("other key", {}, ("x",), ["x"], 0, []),
        )
        for label, kwargs, keys, returned, column, expected_activated in cases:
            with self.subTest(label):
                table = self.make(sortable=True, **kwargs)
                table.focus_position = 1
                activated: list[int] = []
                urwid.connect_signal(table, "header activated", lambda _w, c, a=activated: (a.append(c), True)[1])
                self.assertEqual([], press(table, (10, 4), "up", "up"))
                self.assertEqual(0, table.focus_position)
                self.assertEqual(returned, press(table, (10, 4), *keys))
                self.assertEqual(column, table.header_column)
                self.assertEqual(expected_activated, activated)
                self.assertEqual(0, table.focus_position)

        for label, columns in (
            ("set by a key from the label", [Column("A"), Column("B")]),
            ("set by an explicit key", [Column("A"), Column("Other", key="b")]),
        ):
            with self.subTest(label):
                keyed = urwid.Table(columns, [["a", "b"]], sortable=True)
                keyed.header_column = "b"
                self.assertEqual(1, keyed.header_column)
                self.assertEqual((2, 0), keyed.get_cursor_coords((10, 2)))
        for column in (True, 1.0):
            with self.subTest("a bool or a float names no column", column=column):
                keyed = urwid.Table([Column("A"), Column("B")], [["a", "b"]], sortable=True)
                with self.assertRaises(IndexError):
                    keyed.header_column = column
                self.assertIsNone(keyed.header_column)

    def test_header_in_column_order(self) -> None:
        """Clicks, left and right and the cursor follow the order on screen, and send column indexes."""
        table = urwid.Table(
            [Column("A", width=3), Column("B", width=3), Column("C", width=3)],
            [["a", "b", "c"]],
            sortable=True,
        )
        table.layout.column_order = (2, 0)
        activated: list[int] = []
        urwid.connect_signal(table, "header activated", lambda _w, column: (activated.append(column), True)[1])
        size = (10, 2)
        self.assertTrue(click(table, size, 0, 0))
        self.assertEqual((2, [2]), (table.header_column, activated))
        self.assertEqual((0, 0), table.get_cursor_coords(size))
        self.assertEqual([], press(table, size, "right"))
        self.assertEqual(0, table.header_column)
        self.assertEqual((4, 0), table.get_cursor_coords(size))
        self.assertEqual(["right"], press(table, size, "right"))
        self.assertEqual([], press(table, size, "left"))
        self.assertEqual(2, table.header_column)
        self.assertTrue(click(table, size, 4, 0))
        self.assertEqual((0, [2, 0]), (table.header_column, activated))

    def test_header_activate_unhandled(self) -> None:
        """Activate on the header is returned when no handler consumes it."""
        table = self.make(sortable=True)
        table.header_column = 1
        self.assertEqual(["enter"], press(table, (10, 4), "enter"))
        urwid.connect_signal(table, "header activated", lambda _w, _column: None)
        self.assertEqual([" "], press(table, (10, 4), " "))
        self.assertEqual(1, table.header_column)

    def test_header_focus_rendering(self) -> None:
        """The focused label has the cursor and header_focus_attr only while the table renders in focus."""
        table = self.make(sortable=True, header_focus_attr="hf", focus_attr="rf")
        table.header_column = 1
        self.assertEqual((5, 0), table.get_cursor_coords((10, 4)))
        canvas = table.render((10, 4), focus=True)
        self.assertEqual((5, 0), canvas.cursor)
        runs = render_runs(table, (10, 4), focus=True)
        self.assertEqual([(None, "Name "), ("hf", "N"), (None, "    ")], runs[0])
        self.assertEqual([(None, "r0   0    ")], runs[1])
        self.assertIsNone(table.render((10, 4)).cursor)
        self.assertEqual([(None, "Name N    ")], render_runs(table, (10, 4))[0])
        self.assertEqual(1, table.header_column)
        self.assertEqual([(None, "Name "), ("hf", "N"), (None, "    ")], render_runs(table, (10, 4), focus=True)[0])
        table.header_column = None
        self.assertEqual([(None, "Name N    ")], render_runs(table, (10, 4), focus=True)[0])
        self.assertEqual([("rf", "r0   0    ")], render_runs(table, (10, 4), focus=True)[1])

    def test_header_focus_ends(self) -> None:
        """A body click, a focus change, the entry hook and an emptied table give the focus back to the rows."""

        def set_focus(table: urwid.Table) -> None:
            table.set_focus(2)

        def set_position(table: urwid.Table) -> None:
            table.focus_position = 2

        def click_body(table: urwid.Table) -> None:
            click(table, (10, 4), 0, 3)
            self.assertEqual(2, table.focus_position)

        def enter(table: urwid.Table) -> None:
            table.enter_selectable()

        def clear(table: urwid.Table) -> None:
            table.body.clear()

        def unset(table: urwid.Table) -> None:
            table.header_column = None

        for action in (set_focus, set_position, click_body, enter, clear, unset):
            with self.subTest(action.__name__):
                table = self.make(sortable=True)
                table.header_column = 1
                action(table)
                self.assertIsNone(table.header_column)

    def test_header_focus_kept(self) -> None:
        """A footer click, a removed row that leaves others, and a release on the rows keep the header focus."""

        def click_footer(table: urwid.Table) -> None:
            self.assertFalse(click(table, (10, 5), 0, 4))

        def release_on_rows(table: urwid.Table) -> None:
            click(table, (10, 5), 0, 2, event="mouse release")

        def remove_row(table: urwid.Table) -> None:
            del table.body[0]

        for action in (click_footer, release_on_rows, remove_row):
            with self.subTest(action.__name__):
                table = self.make(sortable=True, footer=["t"])
                table.header_column = 1
                action(table)
                self.assertEqual(1, table.header_column)

    def test_header_column_setter_errors(self) -> None:
        """The setter rejects an empty table, a value that is no column, and a column of given width 0."""
        table = urwid.Table([Column("A"), Column("B", width=0)], [["a", "b"]], sortable=True)
        for value in (2, -1, True, "0", 1):
            with self.subTest(value=value), self.assertRaises(IndexError):
                table.header_column = value
        self.assertIsNone(table.header_column)

        ordered = urwid.Table([Column("A"), Column("B", width=0), Column("C")], [["a", "b", "c"]], sortable=True)
        ordered.layout.column_order = (0, 1)
        for value in (2, "c", "b", "x"):
            with self.subTest("by key and column order", value=value), self.assertRaises(IndexError):
                ordered.header_column = value
        self.assertIsNone(ordered.header_column)

    def test_header_column_hidden_by_size(self) -> None:
        """A narrower size shows the focus on the visible column on the left, and the wider size restores it."""
        table = urwid.Table(
            [Column("A", width=3), Column("B", width=3), Column("C", width=3)],
            [["a", "b", "c"]],
            sortable=True,
        )
        table.header_column = 2
        self.assertEqual((8, 0), table.get_cursor_coords((11, 2)))
        self.assertEqual((4, 0), table.get_cursor_coords((7, 2)))
        self.assertEqual(2, table.header_column)
        self.assertEqual((8, 0), table.get_cursor_coords((11, 2)))
        # right starts from the column shown, which is the last visible one
        self.assertEqual(["right"], press(table, (7, 2), "right", "left"))
        self.assertEqual(0, table.header_column)

        with self.subTest("no visible column"):
            self.assertIsNone(table.get_cursor_coords((2, 2)))
            self.assertEqual(0, table.header_column)
            self.assertEqual(["up"], press(table, (2, 2), "up"))
            self.assertIsNone(table.header_column)

        with self.subTest("up while the stored column is hidden"):
            table.header_column = 2
            table.header_column = None
            self.assertEqual([], press(table, (7, 2), "up"))
            self.assertEqual(2, table.header_column)
            self.assertEqual((4, 0), table.get_cursor_coords((7, 2)))

        with self.subTest("the first column hidden first"):
            first = urwid.Table(
                [Column("A", width=3, priority=-1), Column("B", width=3), Column("C", width=3)],
                [["a", "b", "c"]],
                sortable=True,
            )
            first.header_column = 0
            # nothing visible on the left of column 0: the focus shows on column 1, at the start of the row
            self.assertEqual((0, 0), first.get_cursor_coords((7, 2)))
            self.assertEqual(0, first.header_column)
            self.assertEqual((0, 0), first.get_cursor_coords((11, 2)))
            self.assertEqual([], press(first, (7, 2), "right"))
            self.assertEqual(2, first.header_column)

        with self.subTest("the stored column hidden by the column order"):
            ordered = urwid.Table(
                [Column("A", width=3, priority=-1), Column("B", width=3), Column("C", width=3)],
                [["a", "b", "c"]],
                sortable=True,
            )
            ordered.layout.column_order = (2, 0, 1)
            ordered.header_column = 0
            self.assertEqual((4, 0), ordered.get_cursor_coords((11, 2)))
            # column 0 hidden for lack of room: the focus shows on column 2, on its left on screen
            self.assertEqual((0, 0), ordered.get_cursor_coords((7, 2)))
            # a column out of the order counts as right of the last one
            ordered.layout.column_order = (1, 2)
            self.assertEqual((4, 0), ordered.get_cursor_coords((11, 2)))
            self.assertEqual(0, ordered.header_column)

        with self.subTest("header dropped"):
            dropped = self.make(sortable=True, header_drop=3)
            dropped.header_column = 0
            self.assertIsNone(dropped.get_cursor_coords((10, 3)))
            self.assertEqual([(None, "r0   0    ")], render_runs(dropped, (10, 3), focus=True)[0])
            self.assertEqual(["x"], press(dropped, (10, 3), "x"))
            self.assertIsNone(dropped.header_column)

    def test_header_with_middle_column_hidden(self) -> None:
        """Header keys, cursor and clicks skip a middle column hidden by priority."""
        narrow, wide = (7, 2), (11, 2)
        table = urwid.Table(
            [Column("A", width=3), Column("B", width=3, priority=-1), Column("C", width=3)],
            [["a", "b", "c"]],
            sortable=True,
        )
        activated: list[int] = []
        urwid.connect_signal(table, "header activated", lambda _w, column: (activated.append(column), True)[1])
        self.assertEqual((3, 0, 3), table.layout.widths(narrow[0]))
        table.header_column = 0
        self.assertEqual([], press(table, narrow, "right"))
        self.assertEqual(2, table.header_column)
        self.assertEqual((4, 0), table.get_cursor_coords(narrow))
        self.assertEqual(["right"], press(table, narrow, "right"))
        self.assertEqual([], press(table, narrow, "left"))
        self.assertEqual(0, table.header_column)
        self.assertEqual(["left"], press(table, narrow, "left"))
        self.assertEqual(0, table.header_column)

        with self.subTest("click and activate"):
            self.assertFalse(click(table, narrow, 3, 0))
            self.assertEqual([], activated)
            self.assertTrue(click(table, narrow, 4, 0))
            self.assertEqual([2], activated)
            self.assertEqual(2, table.header_column)
            self.assertEqual([], press(table, narrow, "enter"))
            self.assertEqual([2, 2], activated)

        with self.subTest("the stored column hidden"):
            table.header_column = 1
            self.assertEqual((0, 0), table.get_cursor_coords(narrow))
            self.assertEqual([], press(table, narrow, "right"))
            self.assertEqual(2, table.header_column)

        with self.subTest("every column visible"):
            table.header_column = 0
            self.assertEqual([], press(table, wide, "right"))
            self.assertEqual(1, table.header_column)

    def test_header_round_trip_in_pile(self) -> None:
        """Leaving the header by shift tab and coming back by tab lands in the rows; a plain focus move does not."""
        table = self.make(sortable=True, select_navigation=True)
        pile = urwid.Pile([urwid.Edit("", "above"), table], select_navigation=True)
        pile.focus_position = 1
        self.assertEqual([], press(pile, (10,), "up"))
        self.assertEqual(0, table.header_column)
        self.assertEqual([], press(pile, (10,), "shift tab"))
        self.assertEqual(0, pile.focus_position)
        self.assertEqual([], press(pile, (10,), "tab"))
        self.assertIs(table, pile.focus)
        self.assertIsNone(table.header_column)

        table.header_column = 1
        pile.focus_position = 0
        pile.focus_position = 1
        self.assertEqual(1, table.header_column)

    def test_header_focus_with_unselectable_rows(self) -> None:
        """A table whose rows are all not selectable focuses its header by up, the setter and a click."""
        table = urwid.Table(self.columns, sortable=True)
        table.body.extend(
            [table.layout.row(["a", "1"], selectable=False), table.layout.row(["b", "2"], selectable=False)]
        )
        self.assertEqual([], press(table, (10, 3), "up"))
        self.assertEqual(0, table.header_column)
        table.header_column = None
        table.header_column = 1
        self.assertEqual(1, table.header_column)
        table.header_column = None
        click(table, (10, 3), 5, 0)
        self.assertEqual(1, table.header_column)


class TableContainerTest(unittest.TestCase):
    """Tests of Table and TableRow as containers: positions, contents and focus paths."""

    def make(self) -> urwid.Table:
        """Return a table of two rows of Edit cells, the first column with an attr."""
        return urwid.Table(
            [Column("A", attr="col"), Column("B")],
            [[urwid.Edit("", "a0"), urwid.Edit("", "b0")], [urwid.Edit("", "a1"), urwid.Edit("", "b1")]],
        )

    def test_container_protocol(self) -> None:
        """Both classes are containers whose positions are indexes."""
        table = self.make()
        row = table.body[1]
        span = table.layout.row(["spanning"], span=True)
        for label, container, positions in (("table", table, [0, 1]), ("row", row, [0, 1]), ("span", span, [0])):
            with self.subTest(label):
                self.assertIsInstance(container, urwid.WidgetContainerMixin)
                self.assertEqual(positions, list(container))
                self.assertEqual(positions[::-1], list(reversed(container)))
                self.assertEqual([None] * len(positions), [container.contents[p][1] for p in positions])
                self.assertIsNone(container.options())
                with self.assertRaises(AttributeError):
                    container.contents = ()

    def test_getitem_gives_bare_cell(self) -> None:
        """``table[row][cell]`` is the cell without the AttrMap of its column; contents holds the AttrMap."""
        table = self.make()
        cell = table.body[1].cells[0]
        self.assertIs(table.body[1], table[1])
        self.assertIs(cell, table[1][0])
        self.assertIsInstance(table[1].contents[0][0], urwid.AttrMap)
        self.assertIs(cell, table[1].contents[0][0].base_widget)

    def test_focus_path(self) -> None:
        """A focus path reaches the cell through the row, and set_focus_path round-trips."""
        table = self.make()
        events: list[tuple[int | None, int | None]] = []
        urwid.connect_signal(table, "focus changed", lambda _w, old, new: events.append((old, new)))
        pile = urwid.Pile([urwid.Text("t"), table])
        self.assertEqual([1, 0, 0], pile.get_focus_path())
        pile.set_focus_path([1, 1, 1])
        self.assertEqual([1, 1, 1], pile.get_focus_path())
        self.assertEqual([(0, 1)], events)
        self.assertEqual((1, 1), (table.focus_position, table.focus.focus_position))
        self.assertIs(table.body[1].cells[1], pile.get_focus_widgets()[-1])
        self.assertIs(table.body[1].cells[1], table.focus.focus)

    def test_row_outside_table(self) -> None:
        """A row built by a layout and put directly in a Pile is entered by the focus path."""
        layout = TableLayout([Column(), Column()])
        pile = urwid.Pile([urwid.Text("t"), layout.row([urwid.Edit("", "a"), urwid.Edit("", "b")])])
        self.assertEqual([1, 0], pile.get_focus_path())
        pile.set_focus_path([1, 1])
        self.assertEqual([1, 1], pile.get_focus_path())

    def test_empty_table(self) -> None:
        """An empty table has an empty focus path and stays true in a boolean test."""
        table = urwid.Table([Column("A")])
        self.assertEqual([], table.get_focus_path())
        self.assertEqual([], list(table))
        self.assertTrue(table)

    def test_invalid_cell_position(self) -> None:
        """An invalid cell position raises as Columns does and leaves the cell focus unchanged, in any order."""

        class Index:
            def __index__(self) -> int:
                return 0

        cases: tuple[tuple[str, typing.Any, type[Exception]], ...] = (
            ("past the end", 2, IndexError),
            ("negative", -1, IndexError),
            ("not an int", "x", IndexError),
            ("a digit string", "0", IndexError),
            ("None", None, IndexError),
            ("an object with __index__", Index(), IndexError),
            ("a float", 1.0, TypeError),
        )
        for order in ((0, 1), (1, 0)):
            table = self.make()
            table.layout.column_order = order
            row = table.body[0]
            for label, position, error in cases:
                with self.subTest(label, order=order):
                    with self.assertRaises(error):
                        row.focus_position = position
                    if error is IndexError:
                        with self.assertRaises(IndexError):
                            table.set_focus_path([0, position])
                    self.assertEqual(0, row.focus_position)
            with self.subTest("True is column 1", order=order):
                row.focus_position = True
                self.assertEqual(1, row.focus_position)
        with self.subTest("a layout without columns"), self.assertRaises(IndexError):
            _ = TableLayout([]).row([]).focus_position

    def test_positions_in_column_order(self) -> None:
        """Positions, contents and focus paths stay column indexes in any order."""
        table = urwid.Table(
            [Column("A", attr="col"), Column("B"), Column("C")],
            [[urwid.Edit("", "a"), urwid.Edit("", "b"), urwid.Edit("", "c")]],
            header=False,
        )
        row = table.body[0]
        cells = row.cells
        table.layout.column_order = (2, 0)
        self.assertEqual(["c a"], render_text(table, (3,)))
        for rendered in (False, True):
            with self.subTest(rendered=rendered):
                if rendered:
                    table.render((20, 3), focus=True)
                self.assertEqual([0, 1, 2], list(row))
                self.assertEqual(list(cells), [cell.base_widget for cell, _options in row.contents])
                self.assertIs(cells[2], row[2])
                row.focus_position = 2
                self.assertEqual(2, row.focus_position)
                self.assertIs(cells[2], row.focus)
                table.set_focus_path([0, 0])
                self.assertEqual([0, 0], table.get_focus_path())
                self.assertIs(cells[0], table.get_focus_widgets()[-1].base_widget)

    def test_span_row_in_column_order(self) -> None:
        """A span row keeps its one position and draws across the shown columns in any order."""
        table = urwid.Table([Column("A"), Column("B")], [["a", "b"]], header=False)
        span = table.layout.row([urwid.Edit("", "spanning")], span=True)
        table.body.append(span)
        table.layout.column_order = (1, 0)
        self.assertEqual(["b a     ", "spanning"], render_text(table, (8,)))
        self.assertEqual([0], list(span))
        self.assertIs(span.cells[0], span.contents[0][0])
        span.focus_position = 0
        self.assertEqual(0, span.focus_position)

    def test_focus_leaves_column_the_order_hides(self) -> None:
        """A focused cell the order hides passes the focus to the nearest shown one, a selectable one first."""
        cases: tuple[tuple[str, list[urwid.TableColumn], list[typing.Any], int, tuple[int, ...], int], ...] = (
            # (label, columns, cells, focus before, order, focus after)
            ("to the right", [Column()] * 3, ["edit"] * 3, 0, (1, 2), 1),
            ("the left one of two at the same distance", [Column()] * 3, ["edit"] * 3, 1, (2, 0), 0),
            ("a selectable cell first", [Column()] * 3, ["edit", "text", "edit"], 2, (0, 1), 0),
            ("no selectable cell shown", [Column()] * 3, ["edit", "text", "edit"], 0, (1,), 1),
            ("not to a column of given width 0", [Column(), Column(width=0), Column()], ["edit"] * 3, 0, (1, 2), 2),
            ("nothing shown", [Column()] * 3, ["edit"] * 3, 1, (), 1),
            ("only a column of given width 0 shown", [Column(), Column(width=0)], ["edit"] * 2, 0, (1,), 0),
        )
        for label, columns, kinds, before, order, after in cases:
            with self.subTest(label):
                layout = TableLayout(columns)
                row = layout.row([urwid.Edit("", "e") if kind == "edit" else "t" for kind in kinds])
                row.focus_position = before
                layout.column_order = order
                self.assertEqual(after, row.focus_position)

        with self.subTest("every row of the layout, drawn or not, the header and footer of a table as well"):
            table = urwid.Table(
                [Column("A"), Column("B"), Column("C")],
                [[urwid.Edit("", "a"), urwid.Edit("", "b"), urwid.Edit("", "c")] for _ in range(20)],
                footer=["x", "y", "z"],
            )
            rows = list(table.body)
            for row in rows:
                row.focus_position = 2
            table.render((20, 3))
            table.layout.column_order = (0, 1)
            table.layout.column_order = (0, 1, 2)
            self.assertEqual([1] * 20, [row.focus_position for row in rows])

        with self.subTest("the keys reach the cell that took the focus, which keeps it when shown again"):
            table = urwid.Table(
                [Column("A"), Column("B"), Column("C")],
                [[urwid.Edit("", "a"), urwid.Edit("", "b"), urwid.Edit("", "c")]],
            )
            table.layout.column_order = (1, 2)
            self.assertEqual([], press(table, (12, 2), "z"))
            self.assertEqual(["a", "bz", "c"], [cell.edit_text for cell in table.body[0].cells])
            table.layout.column_order = (0, 1, 2)
            self.assertEqual(1, table.body[0].focus_position)

    def test_repeated_widget_keeps_focus_column(self) -> None:
        """The focus follows the column, not the widget, when a row holds one widget in two columns."""
        edit = urwid.Edit("", "x")
        layout = TableLayout([Column(), Column(), Column()])
        row = layout.row([edit, "y", edit])
        row.focus_position = 2
        for order, rendered in (((2, 1, 0), ["x y x"]), ((1, 2, 0), ["y x x"])):
            with self.subTest(order=order):
                layout.column_order = order
                self.assertEqual(rendered, render_text(row, (5,)))
                self.assertEqual(2, row.focus_position)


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
