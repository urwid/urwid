"""Tests of the examples/ps.py process table: reading the processes of a user, the table and the keys."""

from __future__ import annotations

import dataclasses
import datetime as dt
import importlib.util
import pathlib
import sys
import types
import typing
import unittest
from unittest import mock

import urwid

EXAMPLE: typing.Final = pathlib.Path(__file__).resolve().parent.parent / "ps.py"
SIZE: typing.Final = (60, 6)
TODAY: typing.Final = dt.date(2026, 12, 8)
UTC: typing.Final = dt.UTC


def load_example() -> types.ModuleType:
    """Import examples/ps.py by its path, without running it."""
    spec = importlib.util.spec_from_file_location("ps_example", EXAMPLE)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {EXAMPLE}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ps = load_example()


def fake(pid: int, username: str | None, **info: typing.Any) -> types.SimpleNamespace:
    """Return an object shaped like what psutil.process_iter() yields, with *info* over a complete default."""
    return types.SimpleNamespace(
        info={
            "pid": pid,
            "username": username,
            "status": "sleeping",
            "memory_info": types.SimpleNamespace(rss=3 * 2**20),
            "create_time": dt.datetime(2026, 12, 8, 9, 30, tzinfo=UTC).timestamp(),
            "name": "editor",
            "cmdline": ["editor", "notes.txt"],
        }
        | info
    )


def processes(count: int) -> list[typing.Any]:
    """Return *count* processes with the PIDs 100, 101, ..."""
    started = dt.datetime(2026, 12, 8, 9, 30, tzinfo=UTC)
    return [ps.Process(100 + index, "sleeping", 2**20, started, f"worker {index}") for index in range(count)]


class TestReadProcesses(unittest.TestCase):
    """The processes of the user are read once, in the order psutil gives, with missing values left blank."""

    def test_user_order_and_missing_values(self) -> None:
        """Only the user's processes are kept, in the order psutil gives; a missing value becomes a blank one."""
        listed = [
            fake(30, "alice"),
            fake(20, "bob"),
            fake(10, "alice", cmdline=[], name="kthread", status=None, memory_info=None, create_time=None),
            fake(40, None),
        ]
        with mock.patch.object(ps.psutil, "process_iter", return_value=listed) as process_iter:
            read = ps.read_processes("alice")
        process_iter.assert_called_once_with(ps.ATTRS, ad_value=None)
        self.assertEqual([30, 10], [process.pid for process in read])
        self.assertEqual(ps.Process(10, "?", None, None, "[kthread]"), read[1])
        self.assertEqual(("sleeping", 3 * 2**20, "editor notes.txt"), (read[0].status, read[0].rss, read[0].command))
        self.assertEqual(dt.datetime(2026, 12, 8, 9, 30, tzinfo=UTC), read[0].started)


class TestProcessTable(unittest.TestCase):
    """The table shows the processes under a header, with a status line, and quits on q, Q and esc."""

    @staticmethod
    def screen(table: typing.Any) -> list[str]:
        """Return the rows of the screen as drawn at SIZE."""
        return [row.decode() for row in table.frame.render(SIZE, focus=True).text]

    def test_rows_and_status(self) -> None:
        """The header sorted by PID, a row per process with its control characters shown as ?, and the count."""
        started = dt.datetime(2026, 12, 8, 9, 30, 5).astimezone()
        earlier = dt.datetime(2026, 11, 2, 7, 0).astimezone()
        table = ps.ProcessTable(
            [
                ps.Process(7, "running", 5 * 2**20, started, "shell -i"),
                ps.Process(1234, "sleeping", None, earlier, "clock\x1b[2J"),
            ],
            "alice",
            today=TODAY,
        )
        self.assertEqual(
            [
                "PID ^  Status      RSS MiB  Started     Command             ",
                "    7  running         5.0  09:30:05    shell -i           █",
                " 1234  sleeping          -  2026-11-02  clock?[2J          █",
                "                                                           █",
                "                                                           █",
                "2 processes of alice  q: quit                               ",
            ],
            self.screen(table),
        )

    def test_scrolling(self) -> None:
        """The list scrolls with the keys of the table."""
        table = ps.ProcessTable(processes(30), "alice", today=TODAY)
        self.assertIsNone(table.frame.keypress(SIZE, "end"))
        self.assertEqual(29, table.table.focus_position)
        self.assertIn("worker 29", self.screen(table)[4])
        self.assertIsNone(table.frame.keypress(SIZE, "page up"))
        self.assertLess(table.table.focus_position, 29)

    def test_sort_by_header(self) -> None:
        """A click on a label sorts by that column and reverses on the second click; the focus keeps its process."""
        table = ps.ProcessTable(
            [
                ps.Process(1, "running", 3 * 2**20, None, "Beta"),
                ps.Process(2, "sleeping", None, None, "alpha"),
                ps.Process(3, "idle", 2**20, None, "gamma"),
            ],
            "alice",
            today=TODAY,
        )
        self.assertEqual("PID ^", self.screen(table)[0][:5])
        table.table.focus_position = 1
        rss = self.screen(table)[0].index("RSS")
        self.assertTrue(table.frame.mouse_event(SIZE, "mouse press", 1, rss, 0, True))
        self.assertEqual([2, 3, 1], [process.pid for process in table.walker.records])
        self.assertEqual((2, False), (table.table.sort_column, table.table.sort_reverse))
        self.assertEqual(2, table.walker.focus_key)
        self.assertTrue(table.frame.mouse_event(SIZE, "mouse press", 1, rss, 0, True))
        self.assertEqual([1, 3, 2], [process.pid for process in table.walker.records])
        self.assertTrue(table.table.sort_reverse)
        command = self.screen(table)[0].index("Command")
        self.assertTrue(table.frame.mouse_event(SIZE, "mouse press", 1, command, 0, True))
        self.assertEqual([2, 1, 3], [process.pid for process in table.walker.records])

    def test_sort_from_the_keyboard(self) -> None:
        """Up at the first row focuses the labels; right moves to the next, enter sorts, and the widths stay."""
        # a status shorter than its label with a mark, so a mark that widened the column would show
        table = ps.ProcessTable(
            [dataclasses.replace(process, status="idle") for process in processes(3)],
            "alice",
            today=TODAY,
        )
        widths = table.table.layout.widths(SIZE[0] - 1)
        self.assertIsNone(table.frame.keypress(SIZE, "up"))
        self.assertEqual(0, table.table.header_column)
        self.assertIsNone(table.frame.keypress(SIZE, "right"))
        self.assertIsNone(table.frame.keypress(SIZE, "enter"))
        self.assertEqual((1, False), (table.table.sort_column, table.table.sort_reverse))
        self.assertIsNone(table.frame.keypress(SIZE, "enter"))
        self.assertTrue(table.table.sort_reverse)
        self.screen(table)
        self.assertEqual(widths, table.table.layout.widths(SIZE[0] - 1))
        self.assertIsNone(table.frame.keypress(SIZE, "down"))
        self.assertIsNone(table.table.header_column)

    def test_no_processes(self) -> None:
        """A user with no processes gets an empty table and a count of 0."""
        table = ps.ProcessTable([], "alice", today=TODAY)
        self.assertEqual("0 processes of alice  q: quit", self.screen(table)[-1].rstrip())

    def test_scroll_bar_click(self) -> None:
        """A click and a drag on the scroll bar move the focus through the list."""
        table = ps.ProcessTable(processes(100), "alice", today=TODAY)
        bar = SIZE[0] - 1
        self.assertTrue(table.frame.mouse_event(SIZE, "mouse press", 1, bar, 3, True))
        middle = table.table.focus_position
        self.assertGreater(middle, 0)
        self.assertTrue(table.frame.mouse_event(SIZE, "mouse drag", 1, bar, 4, True))
        self.assertGreater(table.table.focus_position, middle)
        table.frame.mouse_event(SIZE, "mouse release", 0, bar, 4, True)

    def test_keys(self) -> None:
        """q, Q and esc quit; any other input is left unhandled."""
        for key in ("q", "Q", "esc"):
            with self.subTest(key=key), self.assertRaises(urwid.ExitMainLoop):
                ps.ProcessTable.unhandled_input(key)
        for other in ("x", "enter", ("mouse press", 1, 0, 0)):
            with self.subTest(key=other):
                ps.ProcessTable.unhandled_input(other)

    def test_color_scheme_switches_the_theme(self) -> None:
        """A color scheme report draws the screen in that theme and is taken out of the input."""
        screen = mock.Mock(spec=urwid.BaseScreen)
        keys = ["x", ("color scheme", "light"), ("mouse press", 1, 0, 0)]
        self.assertEqual(["x", ("mouse press", 1, 0, 0)], ps.follow_color_scheme(screen, keys))
        screen.register_palette.assert_called_once_with(ps.PALETTES["light"], replace=True)
