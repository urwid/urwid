"""Tests of the examples/month_calendar.py example: the names, the month table and the panel."""

from __future__ import annotations

import datetime as dt
import importlib.util
import pathlib
import sys
import typing
import unittest
from unittest import mock

import urwid
import urwid.testing

if typing.TYPE_CHECKING:
    import types

EXAMPLE: typing.Final = pathlib.Path(__file__).resolve().parent.parent / "month_calendar.py"
# Tuesday; December 2026 starts on a Tuesday and has five weeks from Monday
TODAY: typing.Final = dt.date(2026, 12, 15)
NOW: typing.Final = dt.datetime(2026, 12, 15, 13, 5, 9, 250_000, tzinfo=dt.UTC)


def load_example() -> types.ModuleType:
    """Import examples/month_calendar.py by its path, without running it."""
    spec = importlib.util.spec_from_file_location("month_calendar_example", EXAMPLE)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {EXAMPLE}")
    module = importlib.util.module_from_spec(spec)
    # registered first, as importlib does: dataclasses resolve the module's string annotations through sys.modules
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


month_calendar = load_example()


def iso_week(day: dt.date) -> int:
    """Return the ISO week number of *day*."""
    return day.isocalendar().week


def month_title(day: dt.date) -> str:
    """Return *day* as year and month."""
    return f"{day:%Y-%m}"


def clock_text(now: dt.datetime) -> str:
    """Return the time of *now*."""
    return f"{now:%H:%M:%S}"


def iso_names(first_weekday: int = 0) -> typing.Any:
    """Return fixed English names with ISO week numbers, starting the week on *first_weekday*."""
    return month_calendar.CalendarNames(
        first_weekday=first_weekday,
        day_names=("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"),
        week_number=iso_week,
        month_title=month_title,
        clock_text=clock_text,
    )


def make(names: typing.Any = None) -> typing.Any:
    """Return the application for :data:`TODAY` with :func:`iso_names`, its clock stopped at :data:`NOW`."""
    return month_calendar.CalendarApp(TODAY, names or iso_names(), clock=lambda: NOW)


class TestNames(unittest.TestCase):
    """The names, the first weekday and the week numbers."""

    def test_system_names(self) -> None:
        """Without babel the week starts on Monday and its number is the ISO week."""
        names = month_calendar.system_names()
        self.assertEqual(0, names.first_weekday)
        self.assertEqual(7, len(names.day_names))
        self.assertEqual(1, names.week_number(dt.date(2026, 12, 28)) - 52)

    def test_babel_names(self) -> None:
        """Babel gives each locale its first weekday, its week numbers and its names."""
        if importlib.util.find_spec("babel") is None:
            self.skipTest("babel is not installed")
        cases = (
            ("de_DE", 0, "Mo.", 51, "Dezember 2026", "13:05:09"),
            ("en_US", 6, "Mon", 51, "December 2026", "1:05:09\u202fPM"),
        )
        for name, first, monday, week, title, clock in cases:
            with self.subTest(locale=name):
                names = month_calendar.babel_names(name)
                self.assertEqual(first, names.first_weekday)
                self.assertEqual(monday, names.day_names[0])
                self.assertEqual(week, names.week_number(TODAY))
                self.assertEqual(title, names.month_title(TODAY))
                self.assertEqual(clock, names.clock_text(NOW))
        self.assertIsNone(month_calendar.babel_names("zz_ZZ"))


class TestMonthTable(unittest.TestCase):
    """The table of the month."""

    def test_weeks_and_days(self) -> None:
        """A row per week, its number first, then the dates of this month in their weekday columns."""
        app = make()
        table = app.table
        self.assertEqual(5, len(table.body))
        self.assertEqual(
            ["", "Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"], [column.label for column in table.layout.columns]
        )
        first = table.body[0].cells
        self.assertEqual("49", first[0].text)
        self.assertEqual("", first[1].text)
        self.assertEqual(1, first[2].base_widget.day.day)
        self.assertEqual(31, table.body[4].cells[4].base_widget.day.day)

    def test_first_weekday(self) -> None:
        """A week starting on Sunday puts Sunday first, both in the header and in the rows."""
        app = make(iso_names(first_weekday=6))
        self.assertEqual(["", "Su", "Mo", "Tu"], [column.label for column in app.table.layout.columns[:4]])
        self.assertEqual(1, app.table.body[0].cells[3].base_widget.day.day)

    def test_past_today_future(self) -> None:
        """Dates before today are dimmed, and today has its own colour; the focus starts on today."""
        app = make()
        week = app.table.body[2].cells
        self.assertEqual(
            ["past", "today", "future"],
            [cell.attr_map[None] for cell in week[1:4]],
        )
        self.assertEqual(2, app.table.focus_position)
        self.assertEqual(2, app.table.focus.focus_position)

    def test_scrolls_on_a_small_screen(self) -> None:
        """At 60 by 16 the dates scroll sideways under a bar, and the week numbers stay in place."""
        app = make()
        size = (60, 16)
        rows = urwid.testing.render_text(app.top, size, focus=True)
        self.assertIn("█" * 10, rows[-1])
        self.assertTrue(rows[2].startswith("49 "))
        for _ in range(10):
            app.top.keypress(size, "right")
        rows = urwid.testing.render_text(app.top, size, focus=True)
        self.assertTrue(rows[2].startswith("49 "))
        self.assertIn("Su", rows[1])

    def test_week_numbers_check_box(self) -> None:
        """The check box hides the week numbers, and then every column scrolls."""
        app = make()
        app.week_box.set_state(False)
        self.assertEqual((1, 2, 3, 4, 5, 6, 7), app.table.layout.column_order)
        self.assertEqual(0, app.table.frozen_columns)
        rows = urwid.testing.render_text(app.top, (120, 30), focus=True)
        self.assertNotIn("49", rows[2])
        app.week_box.set_state(True)
        self.assertEqual(1, app.table.frozen_columns)


class TestPanel(unittest.TestCase):
    """The clock and the Exit button."""

    def test_clock(self) -> None:
        """The time is shown, and the next tick comes at the start of the next second."""
        app = make()
        self.assertEqual("13:05:09", app.clock_text.text)
        loop = mock.Mock(spec=urwid.MainLoop)
        app.tick(loop)
        loop.set_alarm_in.assert_called_once_with(0.75, app.tick)

    def test_exit(self) -> None:
        """Exit stops the main loop."""
        with self.assertRaises(urwid.ExitMainLoop):
            make().exit()


if __name__ == "__main__":
    unittest.main()
