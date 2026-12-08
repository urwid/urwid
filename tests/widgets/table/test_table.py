"""Tests of Table, TableRow and TableLayout."""

from __future__ import annotations

import gc
import sys
import typing
import unittest
import weakref
from unittest import mock

import urwid
from tests.util import SelectableText
from tests.widgets.table.util import PACK, WEIGHT, Column, CountingText, TableTestBase
from urwid.testing import (
    check_sizing,
    click,
    press,
    render_runs,
    render_text,
)
from urwid.widget import TableLayout
from urwid.widget import table as table_module

if typing.TYPE_CHECKING:
    from collections.abc import Hashable


class TableBasicsTest(TableTestBase):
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
        """A dropped table and its rows are freed by reference counting alone, with no collector run."""
        table = self.make()
        refs = (weakref.ref(table), weakref.ref(table.body), weakref.ref(table.body[0]))
        was_enabled = gc.isenabled()
        gc.disable()
        try:
            del table
            self.assertEqual((None, None, None), tuple(ref() for ref in refs))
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


class TableRowsTest(TableTestBase):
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

    def test_index_after_changes(self) -> None:
        """Every row's index is its position after each kind of removal and insertion."""
        for label, change in (
            ("removed at the top", lambda body: body.__delitem__(slice(0, 2))),
            ("every other row", lambda body: body.__delitem__(slice(None, None, 2))),
            ("the top rows in reverse order", lambda body: body.__delitem__(slice(1, None, -1))),
            ("from the middle", lambda body: body.__delitem__(slice(2, 4))),
            ("inserted at the top", lambda body: body.insert(0, ["new", "9"])),
            ("top, then appended", lambda body: (body.pop(0), body.append(["new", "9"]))),
            ("reversed", lambda body: body.reverse()),
        ):
            with self.subTest(label):
                table = self.make(6)
                change(table.body)
                self.assertEqual(list(range(len(table.body))), [row.index for row in table.body])

    def test_row_attr_index_after_window_drops(self) -> None:
        """row_attr gets each row's current position after a full maxlen window drops rows at the top."""
        seen: dict[str, int] = {}

        def record(index: int, data: typing.Any) -> None:
            seen[data] = index

        table = urwid.Table(self.columns, maxlen=3, row_attr=record, header=False)
        for number in range(5):
            table.body.append(table.layout.row([f"r{number}", str(number)], data=f"r{number}"))
        render_text(table, (10, 3))
        self.assertEqual({"r2": 0, "r3": 1, "r4": 2}, {key: seen[key] for key in ("r2", "r3", "r4")})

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

    def test_maxlen(self) -> None:
        """Rows past maxlen go at the end farther from the change that added them, the top on a tie."""

        def names(table: urwid.Table) -> list[str]:
            return [typing.cast("urwid.Text", row.cells[0]).text for row in table.body]

        for label, change, expected in (
            ("append", lambda body: body.append(["new", "9"]), ["r1", "r2", "new"]),
            ("extend", lambda body: body.extend([["a", "8"], ["b", "9"]]), ["r2", "a", "b"]),
            ("insert at the top", lambda body: body.insert(0, ["new", "9"]), ["new", "r0", "r1"]),
            ("insert nearer the top", lambda body: body.insert(1, ["new", "9"]), ["r0", "new", "r1"]),
            ("insert nearer the end", lambda body: body.insert(2, ["new", "9"]), ["r1", "new", "r2"]),
            (
                "replace all",
                lambda body: body.__setitem__(slice(None), [[f"n{i}", "1"] for i in range(5)]),
                ["n2", "n3", "n4"],
            ),
        ):
            with self.subTest(label):
                table = self.make(maxlen=3)
                change(table.body)
                self.assertEqual(expected, names(table))
                self.assertEqual([0, 1, 2], [row.index for row in table.body])
        self.assertEqual(["r3", "r4"], names(self.make(5, maxlen=2)))
        empty = self.make(maxlen=0)
        empty.body.append(["new", "9"])
        self.assertEqual([], names(empty))
        self.assertEqual(0, empty.maxlen)
        self.assertIsNone(self.make().maxlen)

    def test_maxlen_window(self) -> None:
        """With follow_end, a full table shows the newest row and releases the row it drops."""
        table = self.make(maxlen=3, header=False)
        table.body.follow_end = True
        table.focus_position = 2
        changes: list[tuple[int | None, int | None]] = []
        urwid.connect_signal(table, "focus changed", lambda _table, old, new: changes.append((old, new)))
        dropped = table.body[0]
        table.body.append(["much longer", "3"])
        self.assertEqual(["r1          1", "r2          2", "much longer 3"], render_text(table, (13, 3)))
        self.assertEqual(2, table.focus_position)
        self.assertIsNone(dropped.index)
        self.assertEqual([(2, 3), (3, 2)], changes)
        table.body.extend([["a", "4"], ["b", "5"], ["c", "6"]])
        self.assertEqual((4, 1), table.layout.widths(13))

    def test_maxlen_raising_handler(self) -> None:
        """A "modified" handler that raises does not leave more rows than maxlen."""
        table = self.make(maxlen=3)

        def fail() -> None:
            raise ZeroDivisionError

        urwid.connect_signal(table.body, "modified", fail)
        with self.assertRaises(ZeroDivisionError):
            table.body.append(["new", "9"])
        self.assertEqual(3, len(table.body))

    def test_maxlen_construction_skips_dropped_rows(self) -> None:
        """A table built with more rows than maxlen neither checks nor measures the rows it drops."""
        table = urwid.Table(
            self.columns,
            [["a very long dropped row", "1"], ["b", "2"], ["c", "3"]],
            maxlen=2,
            keep_widest=True,
        )
        self.assertEqual((4, 1), table.layout.widths(30))
        unchecked = urwid.Table(self.columns, [["too", "many", "cells"], ["b", "2"]], maxlen=1)
        self.assertEqual(1, len(unchecked.body))

    def test_maxlen_invalid(self) -> None:
        """A maxlen other than None or an int of at least 0 is refused."""
        for maxlen in (-1, 1.5, True):
            with self.subTest(maxlen=maxlen), self.assertRaises(urwid.TableError):
                self.make(maxlen=maxlen)

    def test_keep_widest(self) -> None:
        """With keep_widest, a PACK column keeps its widest width until invalidate_widths."""
        table = self.make(maxlen=3, keep_widest=True)
        self.assertTrue(table.layout.keep_widest)
        table.body.append(["much longer", "3"])
        table.body.extend([["a", "4"], ["b", "5"], ["c", "6"]])
        self.assertEqual((11, 1), table.layout.widths(20))
        typing.cast("urwid.Text", table.body[0].cells[0]).set_text("wider than before")
        typing.cast("urwid.Text", table.body[0].cells[0]).set_text("a")
        self.assertEqual((17, 1), table.layout.widths(20))
        table.layout.invalidate_widths()
        self.assertEqual((4, 1), table.layout.widths(20))
        self.assertFalse(self.make().layout.keep_widest)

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


if __name__ == "__main__":
    unittest.main()
