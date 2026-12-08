"""Tests of a Table whose rows come from a list walker given as body."""

from __future__ import annotations

import gc
import sys
import typing
import unittest
import weakref

import urwid
from tests.util import SelectableText
from tests.widgets.table.util import Column
from urwid.testing import (
    check_sizing,
    click,
    press,
    render_text,
)
from urwid.widget import TableLayout

if typing.TYPE_CHECKING:
    from collections.abc import Callable


class Fruit(typing.NamedTuple):
    """A record of the tests."""

    name: str
    price: int


def fruit(count: int) -> list[Fruit]:
    """Return *count* records named f0, f1, ... priced 0, 1, ..."""
    return [Fruit(f"f{index}", index) for index in range(count)]


class PlainWalker(urwid.ListWalker):
    """A list walker of the minimal interface: no length, no positions, no indexing.

    Its positions are strings, and moving its focus sends no ``"modified"``.
    """

    def __init__(self, rows: list[urwid.TableRow]) -> None:
        """Hold *rows* at the positions "p0", "p1", ..."""
        self.rows = rows
        self.focus = 0

    def get_focus(self) -> tuple[urwid.TableRow, str] | tuple[None, None]:
        """Return the focused row and its position."""
        if not self.rows:
            return None, None
        return self.rows[self.focus], f"p{self.focus}"

    def set_focus(self, position: str) -> None:
        """Move the focus without sending "modified"."""
        index = int(position[1:])
        if not 0 <= index < len(self.rows):
            raise IndexError(position)
        self.focus = index

    def get_next(self, position: str) -> tuple[urwid.TableRow, str] | tuple[None, None]:
        """Return the row after *position*."""
        index = int(position[1:]) + 1
        return (self.rows[index], f"p{index}") if index < len(self.rows) else (None, None)

    def get_prev(self, position: str) -> tuple[urwid.TableRow, str] | tuple[None, None]:
        """Return the row before *position*."""
        index = int(position[1:]) - 1
        return (self.rows[index], f"p{index}") if index >= 0 else (None, None)


class EndlessWalker(PlainWalker):
    """A walker of the minimal interface whose rows go on without an end after the last one it holds.

    It counts its calls of get_next and fails past a limit, so a walk to its end fails instead of hanging.
    """

    LIMIT: typing.ClassVar[int] = 1000

    def __init__(self, rows: list[urwid.TableRow]) -> None:
        """Hold *rows*; every position past them gives the last row again."""
        super().__init__(rows)
        self.calls = 0

    def get_next(self, position: str) -> tuple[urwid.TableRow, str] | tuple[None, None]:
        """Return the row after *position*, which always exists."""
        self.calls += 1
        if self.calls > self.LIMIT:
            raise AssertionError("the walker was walked towards its end")
        index = int(position[1:]) + 1
        return self.rows[min(index, len(self.rows) - 1)], f"p{index}"

    def set_focus(self, position: str) -> None:
        """Move the focus to any position from 0 on."""
        self.focus = max(int(position[1:]), 0)

    def get_focus(self) -> tuple[urwid.TableRow, str] | tuple[None, None]:
        """Return the row in focus, the last row for a position past the rows held."""
        return self.rows[min(self.focus, len(self.rows) - 1)], f"p{self.focus}"


class WalkerTableTestBase(unittest.TestCase):
    """Tests of a table over a RecordListWalker whose factory builds rows of the table's layout."""

    @staticmethod
    def layout(**kwargs: typing.Any) -> TableLayout:
        """Return a layout of a name and a price column, keeping the widest widths."""
        return TableLayout(
            [Column("Name", key="name"), Column("Price", key="price", align=urwid.RIGHT)],
            **{"keep_widest": True, **kwargs},
        )

    def make(
        self,
        records: list[Fruit],
        *,
        row: Callable[[TableLayout, Fruit], urwid.TableRow] | None = None,
        **kwargs: typing.Any,
    ) -> tuple[urwid.Table, urwid.RecordListWalker[Fruit, urwid.TableRow]]:
        """Return a table over a walker of *records*, keyed by name, and the walker."""
        layout = self.layout()

        def build(record: Fruit) -> urwid.TableRow:
            if row is not None:
                return row(layout, record)
            return layout.row([record.name, str(record.price)], data=record)

        walker = urwid.RecordListWalker(records, build, key=lambda record: record.name)
        return urwid.Table(layout, body=walker, **kwargs), walker

    @staticmethod
    def record_moves(table: urwid.Table) -> list[tuple[typing.Any, typing.Any]]:
        """Return a list that collects the (old, new) positions of each "focus changed"."""
        moves: list[tuple[typing.Any, typing.Any]] = []
        urwid.connect_signal(table, "focus changed", lambda _table, old, new: moves.append((old, new)))
        return moves


class WalkerTableConstructionTest(WalkerTableTestBase):
    """Building a table over a walker, and what it rejects."""

    def test_rejected_arguments(self) -> None:
        """A body that is not a list walker, or that comes with rows or maxlen, raises TableError."""
        walker = urwid.SimpleFocusListWalker([])
        for kwargs in (
            {"body": [urwid.Text("x")]},
            {"body": walker, "maxlen": 3},
        ):
            with self.subTest(kwargs=sorted(kwargs)), self.assertRaises(urwid.TableError):
                urwid.Table([Column("A")], **kwargs)
        for rows in ([], [["a"]]):
            with self.subTest(rows=rows), self.assertRaises(urwid.TableError):
                urwid.Table([Column("A")], rows, body=walker)

    def test_layout_as_columns(self) -> None:
        """A layout given as columns is the table's; its own settings cannot be given again, nor can it be shared."""
        layout = self.layout(dividechars=2)
        table = urwid.Table(layout, [["a", "1"]])
        self.assertIs(layout, table.layout)
        self.assertEqual(["Name  Price", "a         1"], render_text(table, (11,)))
        for kwargs in ({"dividechars": 1}, {"keep_widest": False}):
            with self.subTest(**kwargs), self.assertRaises(urwid.TableError):
                urwid.Table(self.layout(), **kwargs)
        with self.assertRaises(urwid.TableError):
            urwid.Table(layout, body=urwid.SimpleFocusListWalker([]))

    def test_keep_widest_default(self) -> None:
        """Columns keep their widest widths by default with a walker, and not with rows."""
        self.assertTrue(urwid.Table([Column("A")], body=urwid.SimpleFocusListWalker([])).layout.keep_widest)
        self.assertFalse(urwid.Table([Column("A")]).layout.keep_widest)
        self.assertFalse(
            urwid.Table([Column("A")], body=urwid.SimpleFocusListWalker([]), keep_widest=False).layout.keep_widest
        )

    def test_body_and_sort_raise(self) -> None:
        """The walker is the application's: table.body and Table.sort() raise TableError, maxlen is None."""
        table, _walker = self.make(fruit(3), sortable=True)
        with self.assertRaises(urwid.TableError):
            _ = table.body
        with self.assertRaises(urwid.TableError):
            table.sort("name")
        self.assertIsNone(table.maxlen)

    def test_widget_not_a_row_of_the_layout(self) -> None:
        """A widget that is not a row of the layout, or is the footer, raises TableError when the table asks for it."""
        other = self.layout()
        for widget in (urwid.Text("x"), other.row(["x"])):
            table = urwid.Table(self.layout(), body=urwid.SimpleFocusListWalker([widget]))
            with self.subTest(widget=type(widget).__name__), self.assertRaises(urwid.TableError):
                render_text(table, (10, 3))
        layout = self.layout()
        footer = layout.row(["sum", "9"])
        table = urwid.Table(layout, body=urwid.SimpleFocusListWalker([footer]), footer=footer)
        with self.subTest("footer"), self.assertRaises(urwid.TableError):
            render_text(table, (10, 3))


class WalkerTableDisplayTest(WalkerTableTestBase):
    """Rendering, sizing, the header and sideways scrolling of a table over a walker."""

    def test_sizing(self) -> None:
        """A table over a walker renders the size it reports in each sizing mode, empty as well."""
        for count in (0, 3):
            for kwargs in ({}, {"max_rows": 2}, {"scrollbar": None}, {"footer": ["t"], "footer_drop": 1}):
                with self.subTest(count=count, **kwargs):
                    table, _walker = self.make(fruit(count), **kwargs)
                    check_sizing(table, cols=20, rows=4)

    def test_header_rows_and_footer(self) -> None:
        """The header, the rows the walker builds and the footer share the column widths."""
        table, _walker = self.make([Fruit("apple", 3), Fruit("fig", 120)], footer=["total", "123"])
        self.assertEqual(
            ["Name  Price", "apple     3", "fig     120", "total   123"],
            render_text(table, (11,)),
        )

    def test_flow_size(self) -> None:
        """A flow size shows every row, or at most max_rows of them."""
        table, _walker = self.make(fruit(5))
        self.assertEqual(6, table.rows((12,)))
        self.assertEqual(6, len(render_text(table, (12,))))
        table, _walker = self.make(fruit(50), max_rows=3)
        self.assertEqual(4, table.rows((12,)))
        self.assertEqual(["Name Price ", "f0       0 ", "f1       1 ", "f2       2 "], render_text(table, (11,)))

    def test_rows_built_for_the_view(self) -> None:
        """A box size builds the rows on screen, not every record."""
        built: list[str] = []

        def row(layout: TableLayout, record: Fruit) -> urwid.TableRow:
            built.append(record.name)
            return layout.row([record.name, str(record.price)])

        table, _walker = self.make(fruit(1000), row=row, scrollbar=True)
        render_text(table, (12, 6))
        self.assertLess(len(built), 20)

    def test_scrollbar(self) -> None:
        """The scroll bar is drawn over a walker with a length, and follows the focus."""
        table, _walker = self.make(fruit(20), scrollbar=True)
        size = (12, 5)
        self.assertEqual("█", render_text(table, size)[1][-1])
        press(table, size, "end")
        self.assertEqual(
            ["Name Price  ", "f16     16  ", "f17     17  ", "f18     18  ", "f19     19 █"],
            render_text(table, size),
        )

    def test_scrollbar_when_needed(self) -> None:
        """scrollbar=None draws the bar only while the rows do not fit."""
        table, walker = self.make(fruit(2), scrollbar=None)
        self.assertEqual(["Name Price", "f0       0", "f1       1", "          "], render_text(table, (10, 4)))
        walker.records.extend(fruit(10)[2:])
        self.assertEqual("█", render_text(table, (10, 4))[1][-1])

    def test_home_and_end(self) -> None:
        """Home and End move the focus to the first and the last record."""
        table, _walker = self.make(fruit(30))
        size = (12, 4)
        press(table, size, "end")
        self.assertEqual(29, table.focus_position)
        press(table, size, "home")
        self.assertEqual(0, table.focus_position)

    def test_mark_sorted(self) -> None:
        """A header handler sorts the walker and marks the column; the focus stays on its record."""
        table, walker = self.make([Fruit("b", 2), Fruit("a", 10), Fruit("c", 1)], sortable=True)
        moves = self.record_moves(table)

        def sort(_table: urwid.Table, column: int) -> bool:
            reverse = table.sort_column == column and not table.sort_reverse
            walker.sort(key=lambda record: record[column], reverse=reverse)
            table.mark_sorted(column, reverse=reverse)
            return True

        urwid.connect_signal(table, "header activated", sort)
        size = (12, 4)
        self.assertTrue(click(table, size, 0, 0))
        self.assertEqual(["Name ^ Price", "a         10", "b          2", "c          1"], render_text(table, size))
        self.assertEqual("b", walker.focus_key)
        self.assertEqual([(0, 1)], moves)
        self.assertTrue(click(table, size, 0, 0))
        self.assertEqual(["Name v Price", "c          1", "b          2", "a         10"], render_text(table, size))
        self.assertEqual((0, "name", True), (table.sort_column, table.layout.columns[0].key, table.sort_reverse))

    def test_header_keys(self) -> None:
        """Up at the first row focuses the header of a sortable table, down goes back to the rows."""
        table, _walker = self.make(fruit(3), sortable=True)
        size = (12, 4)
        self.assertEqual([], press(table, size, "up"))
        self.assertEqual(0, table.header_column)
        self.assertEqual([], press(table, size, "down"))
        self.assertIsNone(table.header_column)

    def test_header_focus_ends_when_walker_empties(self) -> None:
        """The header gives the focus back when the walker runs out of records."""
        table, walker = self.make(fruit(3), sortable=True)
        table.header_column = 1
        walker.records.clear()
        self.assertIsNone(table.header_column)

    def test_overflow_scroll_and_frozen_columns(self) -> None:
        """Columns scroll sideways over a walker, with frozen columns kept in place."""
        layout = TableLayout([Column(f"Col{index}") for index in range(5)], keep_widest=True)
        walker = urwid.RecordListWalker(range(2), lambda row: layout.row([f"a{row}{index}" for index in range(5)]))
        table = urwid.Table(layout, body=walker, overflow="scroll", frozen_columns=1)
        size = (15, 3)
        self.assertEqual(["Col0 Col1 Col2>", "a00  a01  a02 >", "a10  a11  a12 >"], render_text(table, size))
        self.assertEqual([], press(table, size, "right", "right"))
        self.assertEqual(["Col0 <Col3 Col4", "a00  <a03  a04 ", "a10  <a13  a14 "], render_text(table, size))

    def test_select_navigation(self) -> None:
        """Rows from the walker get the table's select_navigation: tab moves across cells, then to the next row."""
        layout = TableLayout([Column("A"), Column("B")], keep_widest=True)
        walker = urwid.RecordListWalker(
            range(2),
            lambda row: layout.row([SelectableText(f"a{row}"), SelectableText(f"b{row}")]),
        )
        table = urwid.Table(layout, body=walker, select_navigation=True)
        size = (8, 3)
        self.assertEqual([], press(table, size, "tab"))
        self.assertEqual((0, 1), (table.focus_position, table.focus.focus_position))
        self.assertEqual([], press(table, size, "tab"))
        self.assertEqual((1, 0), (table.focus_position, table.focus.focus_position))


class WalkerTableFocusTest(WalkerTableTestBase):
    """The focus, its signals and the row positions of a table over a walker."""

    def test_positions_and_signals(self) -> None:
        """focus_position, set_focus, "focus changed" and "activate" use the walker's positions."""
        table, walker = self.make(fruit(10))
        moves = self.record_moves(table)
        activated: list[int] = []

        def activate(_table: urwid.Table, position: int) -> bool:
            activated.append(position)
            return True

        urwid.connect_signal(table, "activate", activate)
        size = (12, 4)
        press(table, size, "down", "down")
        self.assertEqual([(0, 1), (1, 2)], moves)
        self.assertEqual(2, table.focus_position)
        self.assertIs(table.focus, walker[2])
        table.set_focus(7)
        self.assertEqual((7, "f7"), (table.focus_position, walker.focus_key))
        self.assertEqual((2, 7), moves[-1])
        self.assertEqual([], press(table, size, "enter"))
        self.assertEqual([7], activated)
        with self.assertRaises(IndexError):
            table.focus_position = 10

    def test_focus_changed_by_walker(self) -> None:
        """A change of the records that moves the focus position sends "focus changed"; one that keeps it does not."""
        table, walker = self.make(fruit(5))
        moves = self.record_moves(table)
        walker.focus_key = "f3"
        walker.records[:] = [Fruit("new", 9), *fruit(5)]
        self.assertEqual([(0, 3), (3, 4)], moves)
        walker.records.append(Fruit("last", 1))
        self.assertEqual([(0, 3), (3, 4)], moves)
        walker.records.clear()
        self.assertEqual((4, None), moves[-1])
        with self.assertRaises(IndexError):
            _ = table.focus_position
        self.assertIsNone(table.focus)

    def test_row_index_and_row_attr(self) -> None:
        """TableRow.index and the index row_attr gets are the positions the walker last gave the row at."""
        seen: list[tuple[int, str]] = []

        def row_attr(index: int, data: Fruit) -> None:
            seen.append((index, data.name))

        table, walker = self.make(fruit(3), row_attr=row_attr)
        size = (12, 4)
        render_text(table, size)
        self.assertEqual([(0, "f0"), (1, "f1"), (2, "f2")], seen)
        row = walker[1]
        self.assertEqual(1, row.index)
        seen.clear()
        walker.records.insert(0, Fruit("new", 9))
        render_text(table, size)
        self.assertEqual(2, row.index)
        self.assertIn((2, "f1"), seen)

    def test_plain_walker(self) -> None:
        """A walker of the minimal interface works: keys, focus, contents, the flow size; a scroll bar is refused."""
        layout = TableLayout([Column("Name")], keep_widest=True)
        walker = PlainWalker([layout.row([f"n{index}"]) for index in range(6)])
        for scrollbar in (True, None):
            with self.subTest(scrollbar=scrollbar), self.assertRaises(urwid.TableError):
                urwid.Table(layout, body=walker, scrollbar=scrollbar)
        table = urwid.Table(layout, body=walker)
        moves = self.record_moves(table)
        size = (6, 4)
        self.assertEqual(["Name  ", "n0    ", "n1    ", "n2    "], render_text(table, size))
        press(table, size, "down", "down")
        self.assertEqual("p2", table.focus_position)
        self.assertEqual([("p0", "p1"), ("p1", "p2")], moves)
        self.assertEqual(7, table.rows((6,)))
        self.assertIs(walker.rows[4], table.contents["p4"][0])
        with self.assertRaises(KeyError):
            _ = table.contents["p9"]
        self.assertEqual("p4", walker.rows[4].index)

    def test_contents_of_a_walker_without_indexing(self) -> None:
        """A position of a walker that cannot be indexed is looked up by its focus, not by a walk to the position."""
        layout = TableLayout([Column("Name")], keep_widest=True)
        walker = EndlessWalker([layout.row([f"n{index}"]) for index in range(3)])
        table = urwid.Table(layout, body=walker)
        walker.set_focus("p2")
        self.assertIs(walker.rows[0], table.contents["p0"][0])
        self.assertEqual("p2", table.focus_position)

    def test_contents_sends_no_focus_changed(self) -> None:
        """A row looked up in a walker that cannot be indexed leaves its focus, and sends no "focus changed"."""

        class ReportingWalker(PlainWalker):
            """A walker of the minimal interface that sends "modified" when its focus moves."""

            def set_focus(self, position: str) -> None:
                """Move the focus and send "modified"."""
                super().set_focus(position)
                self._modified()

        layout = TableLayout([Column("Name")], keep_widest=True)
        walker = ReportingWalker([layout.row([f"n{index}"]) for index in range(3)])
        table = urwid.Table(layout, body=walker)
        moves = self.record_moves(table)
        self.assertIs(walker.rows[2], table.contents["p2"][0])
        self.assertEqual(("p0", []), (table.focus_position, moves))
        with self.assertRaises(KeyError):
            _ = table.contents["p9"]
        self.assertEqual(("p0", []), (table.focus_position, moves))
        walker.set_focus("p1")
        self.assertEqual([("p0", "p1")], moves)

    def test_failed_set_focus_keeps_header_focus(self) -> None:
        """A position the walker rejects leaves the focus, the header focus included, where it was."""
        layout = TableLayout([Column("Name")], keep_widest=True)
        table = urwid.Table(layout, body=PlainWalker([layout.row([f"n{index}"]) for index in range(3)]), sortable=True)
        table.header_column = 0
        with self.assertRaises(IndexError):
            table.set_focus("p9")
        self.assertEqual((0, "p0"), (table.header_column, table.focus_position))
        with self.assertRaises(urwid.ListBoxError):
            table.set_focus("p1", coming_from="sideways")  # type: ignore[arg-type]
        self.assertEqual((0, "p0"), (table.header_column, table.focus_position))
        with self.assertRaises(ValueError):
            table.set_focus("px")
        self.assertEqual((0, "p0"), (table.header_column, table.focus_position))

    def test_moved_then_raised_reports_the_move(self) -> None:
        """A walker that moves its focus and then raises still has the move reported, and its error kept."""

        class FailingWalker(PlainWalker):
            """A walker of the minimal interface whose set_focus moves the focus and then raises."""

            def set_focus(self, position: str) -> None:
                """Move the focus, then raise."""
                super().set_focus(position)
                raise RuntimeError("after the move")

        layout = TableLayout([Column("Name")], keep_widest=True)
        table = urwid.Table(layout, body=FailingWalker([layout.row([f"n{index}"]) for index in range(3)]))
        moves = self.record_moves(table)
        with self.assertRaisesRegex(RuntimeError, "after the move"):
            table.set_focus("p2")
        self.assertEqual([("p0", "p2")], moves)

    def test_set_focus_ends_header_focus_first(self) -> None:
        """A "focus changed" handler sees the header without the focus, as in a table of rows."""
        table, _walker = self.make(fruit(5), sortable=True)
        table.header_column = 1
        seen: list[int | None] = []
        urwid.connect_signal(table, "focus changed", lambda _table, _old, _new: seen.append(table.header_column))
        table.set_focus(3)
        self.assertEqual([None], seen)

    def test_wrap_around_walker_flow_size(self) -> None:
        """A walker that wraps around gives each row once to a flow size."""
        layout = TableLayout([Column("Name")], keep_widest=True)
        walker = urwid.RecordListWalker(range(4), lambda row: layout.row([f"n{row}"]), wrap_around=True)
        table = urwid.Table(layout, body=walker)
        walker.set_focus(2)
        self.assertEqual(5, table.rows((6,)))


class WalkerTableWidthsTest(WalkerTableTestBase):
    """The column widths of a table over a walker."""

    def test_row_of_a_collected_table_counts(self) -> None:
        """A row a dropped table of rows owned counts in the widths when a walker gives it to a new table."""
        layout = TableLayout([Column("N")])
        owner = urwid.Table(layout, [["a-very-long-name"]])
        row = owner.body[0]
        del owner
        gc.collect()
        table = urwid.Table(layout, body=urwid.SimpleFocusListWalker([row]))
        self.assertEqual(["N               ", "a-very-long-name"], render_text(table, (16,)))


class WalkerTableLifetimeTest(WalkerTableTestBase):
    """What keeps a table over a walker alive."""

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting freeing at once")
    def test_freed_without_collector(self) -> None:
        """A dropped table is freed while its walker lives on, and both are freed together, without the collector."""
        was_enabled = gc.isenabled()
        gc.disable()
        try:
            table, walker = self.make(fruit(5), scrollbar=True)
            render_text(table, (12, 4))
            row = walker[0]
            table_ref = weakref.ref(table)
            del table
            self.assertIsNone(table_ref())
            self.assertIsNone(row._table())
            table = urwid.Table(row.layout, body=walker)
            render_text(table, (12, 4))
            refs = (weakref.ref(table), weakref.ref(walker), weakref.ref(row), weakref.ref(row.layout))
            del table, walker, row
            self.assertEqual((None, None, None, None), tuple(ref() for ref in refs))
        finally:
            if was_enabled:
                gc.enable()
