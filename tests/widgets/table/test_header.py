"""Tests of Table, TableRow and TableLayout."""

from __future__ import annotations

import typing
import unittest

import urwid
from tests.widgets.table.util import Column, TableTestBase
from urwid.testing import (
    click,
    press,
    render_runs,
    render_text,
)
from urwid.widget import TableLayout


class TableSortTest(TableTestBase):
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

    def test_sort_mark_kept_in_narrow_column(self) -> None:
        """A label too wide for its column with the sort mark is cut or wrapped before the mark.

        A column narrower than the mark cuts the mark.
        """
        for label, column, expected in (
            ("max_width, clip", Column("Name", max_width=4), "Na ^ B  "),
            ("max_width, ellipsis", Column("A long label", max_width=5, wrap=urwid.ELLIPSIS), "A … ^ B "),
            ("max_width, right", Column("Name", max_width=4, align=urwid.RIGHT), "me ^ B  "),
            ("max_width, wide characters", Column("\u540d\u524d\u3067\u3059", max_width=5), "\u540d  ^ B "),
            ("too narrow for the mark", Column("Na", max_width=2), "Na B    "),
        ):
            with self.subTest(label):
                table = urwid.Table([column, Column("B")], [["abcdefgh", "1"]], sortable=True)
                table.sort(0)
                self.assertEqual(expected, render_text(table, (8,))[0])
                self.assertEqual(f"{column.label} ^", self.labels(table)[0])

        for label, column, expected in (
            (
                "wrapped",
                Column("A long label", max_width=6, wrap=urwid.SPACE),
                ["A    ^", "long  ", "labe  ", "l     "],
            ),
            (
                "wrapped, right",
                Column("A long label", max_width=6, align=urwid.RIGHT, wrap=urwid.SPACE),
                ["   A ^", "long  ", "labe  ", "   l  "],
            ),
            (
                "wrapped, center",
                Column("A long label", max_width=6, align=urwid.CENTER, wrap=urwid.SPACE),
                ["  A  ^", "long  ", "labe  ", "  l   "],
            ),
            ("a newline, right", Column("ab\ncdefgh", max_width=4, align=urwid.RIGHT), ["ab ^", "gh  "]),
        ):
            with self.subTest(f"{label}: the mark follows the first line"):
                table = urwid.Table([column], [["x"]], sortable=True)
                table.sort(0)
                self.assertEqual(expected, render_text(table, (len(expected[0]),))[: len(expected)])

        with self.subTest("a label with attributes keeps them, the mark has none"):
            table = urwid.Table([Column([("em", "Name")], max_width=4)], [["x"]], sortable=True)
            table.sort(0)
            self.assertEqual([[("em", "Na"), (None, " ^")]], render_runs(table, (4,))[:1])

        with self.subTest("narrowed for lack of room"):
            table = urwid.Table([Column("Name"), Column("Size")], [["abcdef", "1"]], sortable=True)
            table.sort(0)
            self.assertEqual(["Na ^ Size", "abcd 1   "], render_text(table, (9,)))

    def test_mark_sorted(self) -> None:
        """mark_sorted() records the order and shows its mark without moving a row; None clears it."""
        table = self.make_unsorted()
        events: list[str] = []
        urwid.connect_signal(table.body, "modified", lambda: events.append("modified"))
        for column, reverse, labels in (
            ("name", True, ["Name v", "N"]),
            (1, False, ["Name", "N ^"]),
            (None, False, ["Name", "N"]),
        ):
            with self.subTest(column=column, reverse=reverse):
                table.mark_sorted(column, reverse=reverse)
                self.assertEqual(["b", "a", "c"], self.names(table))
                self.assertEqual(labels, self.labels(table))
                self.assertEqual(
                    (None if column is None else table.layout.column_index(column), reverse),
                    (table.sort_column, table.sort_reverse),
                )
        self.assertEqual([], events)

        with self.subTest("an unknown column changes nothing"):
            table.mark_sorted(0)
            with self.assertRaises(IndexError):
                table.mark_sorted("size", reverse=True)
            self.assertEqual((0, False, ["Name ^", "N"]), (table.sort_column, table.sort_reverse, self.labels(table)))

        with self.subTest("a rendered table draws the mark and widens its column"):
            self.assertEqual(["Name ^  N  ", "b       2  "], render_text(table, (11,))[:2])
            table.mark_sorted(1, reverse=True)
            self.assertEqual(["Name N v   ", "b      2   "], render_text(table, (11,))[:2])

        with self.subTest("a table that is not sortable records the order without a mark"):
            plain = self.make()
            plain.mark_sorted(1, reverse=True)
            self.assertEqual((1, True, ["Name", "N"]), (plain.sort_column, plain.sort_reverse, self.labels(plain)))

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


class TableHeaderTest(TableTestBase):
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
        """A footer click, a removed row, a release on the rows and a rejected set_focus keep the header focus."""

        def click_footer(table: urwid.Table) -> None:
            self.assertFalse(click(table, (10, 5), 0, 4))

        def release_on_rows(table: urwid.Table) -> None:
            click(table, (10, 5), 0, 2, event="mouse release")

        def remove_row(table: urwid.Table) -> None:
            del table.body[0]

        def bad_position(table: urwid.Table) -> None:
            with self.assertRaises(IndexError):
                table.set_focus(9)

        def bad_coming_from(table: urwid.Table) -> None:
            with self.assertRaises(urwid.ListBoxError):
                table.set_focus(2, "sideways")  # type: ignore[arg-type]
            self.assertEqual(0, table.focus_position)

        for action in (click_footer, release_on_rows, remove_row, bad_position, bad_coming_from):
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


if __name__ == "__main__":
    unittest.main()
