#!/usr/bin/env python3
#
# Urwid example: the current month as a table of big dates
#    Copyright (C) 2026 Urwid developers
#
#    This library is free software; you can redistribute it and/or
#    modify it under the terms of the GNU Lesser General Public
#    License as published by the Free Software Foundation; either
#    version 2.1 of the License, or (at your option) any later version.
#
#    This library is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
#    Lesser General Public License for more details.
#
#    You should have received a copy of the GNU Lesser General Public
#    License along with this library; if not, write to the Free Software
#    Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
#
# Urwid web site: https://urwid.org/
#
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "urwid>=5.3",
#     "babel>=2.18",
# ]
# ///
"""Example: the current month as a table of big dates, with a clock beside it.

It is not a working calendar: it shows how a :class:`urwid.Table` lays out cells and scrolls them.

- Every date is a :class:`urwid.BigText` cell; the column headers are the names of the weekdays.
- The first column holds the week numbers and stays in place while the dates scroll sideways
  (``frozen_columns=1``).
- Today has its own colour, and the dates before it are dimmed.
- Six weeks of three-row dates, the header and the title need 20 rows, and the table with the panel about 78 columns,
  so on a smaller terminal the table scrolls, with a scroll bar for each direction that overflows.
- On the right are the time, a check box that shows or hides the week numbers, and an Exit button.
  :kbd:`q` or :kbd:`Q` exits as well.

The arrows move between the dates; :kbd:`right` past the last date, and the mouse, reach the panel on the right.

The first day of the week, the week numbers and the names follow the locale of the environment (``LC_TIME``)
when ``babel`` is installed.
Without it, the names come from the C library's locale, the week starts on Monday and its number is the ISO week.
The month and today are fixed at start.
"""

from __future__ import annotations

import calendar
import contextlib
import dataclasses
import datetime as dt
import locale
import typing

import urwid
from urwid.display.themes import monokai_dark

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Sequence

# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE: typing.Final = monokai_dark.THEME.palette(
    [
        ("body", "light gray", "black", None, "@text", "@background"),
        ("title", "yellow,bold", "black", "bold", "@yellow,bold", "@background"),
        ("header", "black", "dark green", "standout", "@background", "@green"),
        ("week", "light cyan", "black", None, "@cyan", "@background"),
        ("past", "dark gray", "black", None, "@comment", "@background"),
        ("past focus", "black", "dark cyan", "standout", "@background", "@cyan"),
        ("today", "white,bold", "dark red", "bold", "@background,bold", "@red"),
        ("today focus", "dark red,bold", "dark cyan", "bold,standout", "@red,bold", "@cyan"),
        ("future", "light gray", "black", None, "@text", "@background"),
        ("future focus", "black,bold", "dark cyan", "bold,standout", "@background,bold", "@cyan"),
        ("clock", "light green,bold", "black", "bold", "@green,bold", "@background"),
        ("button", "light gray", "black", None, "@panel_text", "@panel"),
        ("button focus", "black", "dark cyan", "standout", "@background", "@cyan"),
    ]
)
#: The width of the panel on the right of the table.
PANEL_WIDTH: typing.Final = 18


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True)
class CalendarNames:
    """How the calendar orders, numbers and names days and weeks."""

    #: The first day of the week: 0 is Monday, as in the :mod:`calendar` module.
    first_weekday: int
    #: The short names of the weekdays, Monday first.
    day_names: Sequence[str]
    week_number: Callable[[dt.date], int]
    month_title: Callable[[dt.date], str]
    clock_text: Callable[[dt.datetime], str]


def system_names() -> CalendarNames:
    """Return the names of the C library's locale, with weeks from Monday numbered as ISO weeks."""
    return CalendarNames(
        first_weekday=calendar.MONDAY,
        day_names=tuple(calendar.day_abbr),
        week_number=lambda day: day.isocalendar().week,
        month_title=lambda day: day.strftime("%B %Y"),
        clock_text=lambda now: now.strftime("%X"),
    )


def babel_names(name: str | None) -> CalendarNames | None:
    """Return the names of the locale *name*, such as ``"de_DE"``, from ``babel``.

    :returns: ``None`` for the C locale (*name* ``None``), and when ``babel`` is not installed or does not know
        the locale.
    """
    if name is None:
        return None
    try:
        import babel  # pylint: disable=import-outside-toplevel
        import babel.dates  # pylint: disable=import-outside-toplevel
    except ImportError:
        return None
    try:
        known = babel.Locale.parse(name)
    except (babel.UnknownLocaleError, ValueError):
        return None
    days = known.days["format"]["abbreviated"]
    return CalendarNames(
        first_weekday=known.first_week_day,
        day_names=tuple(days[weekday] for weekday in range(7)),
        week_number=lambda day: int(babel.dates.format_date(day, "w", locale=known)),
        month_title=lambda day: babel.dates.format_date(day, "LLLL y", locale=known),
        clock_text=lambda now: babel.dates.format_time(now, "medium", locale=known),
    )


class DayCell(urwid.WidgetWrap[urwid.BigText]):
    """A date in big digits that takes the focus, so that the arrows move between the dates."""

    def __init__(self, day: dt.date, font: urwid.Font) -> None:
        """Draw the day of the month of *day* in *font*."""
        super().__init__(urwid.BigText(str(day.day), font))
        self.day = day

    def selectable(self) -> bool:
        """Return ``True``: a date takes the focus."""
        return True

    def keypress(self, size: tuple[()], key: str) -> str:  # type: ignore[override]
        """Return every key, for the table to move the focus."""
        return key


class CalendarApp:
    """The month table, and the clock, the week numbers check box and the Exit button beside it."""

    def __init__(
        self,
        today: dt.date,
        names: CalendarNames,
        *,
        clock: Callable[[], dt.datetime],
    ) -> None:
        """Build the month of *today* with *names*; *clock* returns the time the clock shows."""
        self.names = names
        self.clock = clock
        font = urwid.Thin3x3Font()
        weeks = calendar.Calendar(names.first_weekday).monthdatescalendar(today.year, today.month)
        columns = [urwid.TableColumn("", align=urwid.RIGHT)]
        columns.extend(
            urwid.TableColumn(names.day_names[(names.first_weekday + offset) % 7], align=urwid.RIGHT)
            for offset in range(7)
        )
        self.table = urwid.Table(
            columns,
            [self.week_row(week, today, font) for week in weeks],
            header_attr="header",
            dividechars=2,
            scrollbar=None,
            overflow="scroll",
            overflow_scrollbar=None,
            frozen_columns=1,
        )
        row = next(index for index, week in enumerate(weeks) if today in week)
        self.table.focus_position = row
        self.table.body[row].focus_position = 1 + weeks[row].index(today)

        self.clock_text = urwid.Text("", align=urwid.CENTER)
        self.week_box = urwid.CheckBox("Week numbers", state=True)
        urwid.connect_signal(self.week_box, "change", self.show_weeks)
        exit_button = urwid.Button("Exit", on_press=self.exit)
        panel = urwid.Pile(
            [
                (urwid.PACK, urwid.AttrMap(self.clock_text, "clock")),
                (urwid.PACK, urwid.Divider()),
                (urwid.PACK, urwid.AttrMap(self.week_box, "button", "button focus")),
                urwid.SolidFill(" "),
                (urwid.PACK, urwid.AttrMap(exit_button, "button", "button focus")),
            ]
        )
        title = urwid.AttrMap(urwid.Text(names.month_title(today), align=urwid.CENTER), "title")
        self.top = urwid.AttrMap(
            urwid.Columns(
                [urwid.Frame(self.table, header=title), (PANEL_WIDTH, panel)],
                dividechars=1,
            ),
            "body",
        )
        self.update_clock()

    def week_row(
        self,
        week: Sequence[dt.date],
        today: dt.date,
        font: urwid.Font,
    ) -> list[urwid.Widget | tuple[str, str]]:
        """Return the cells of one week: its number, then a date for each day of this month."""
        cells: list[urwid.Widget | tuple[str, str]] = [("week", str(self.names.week_number(week[0])))]
        for day in week:
            if day.month != today.month:
                cells.append(("", ""))
                continue
            kind = "past" if day < today else "today" if day == today else "future"
            cells.append(urwid.AttrMap(DayCell(day, font), kind, f"{kind} focus"))
        return cells

    def show_weeks(self, _check_box: urwid.CheckBox, state: bool) -> None:
        """Show or hide the week numbers; while they are hidden, every column scrolls."""
        self.table.layout.column_order = range(8) if state else range(1, 8)
        self.table.frozen_columns = 1 if state else 0

    def update_clock(self) -> dt.datetime:
        """Show the time now, and return it."""
        now = self.clock()
        self.clock_text.set_text(self.names.clock_text(now))
        return now

    def tick(self, loop: urwid.MainLoop, _user_data: object = None) -> None:
        """Show the time, and come back at the start of the next second."""
        now = self.update_clock()
        loop.set_alarm_in(1 - now.microsecond / 1_000_000, self.tick)

    def exit(self, _button: urwid.Button | None = None) -> typing.NoReturn:
        """Stop the program."""
        raise urwid.ExitMainLoop

    def unhandled_input(self, key: str | tuple[str, int, int, int]) -> None:
        """Stop the program on :kbd:`q` or :kbd:`Q`."""
        if key in {"q", "Q"}:
            self.exit()


def local_now() -> dt.datetime:
    """Return the time now in the local time zone."""
    return dt.datetime.now().astimezone()


def main() -> int:
    """Show the current month until Exit, :kbd:`q` or :kbd:`Q` is pressed."""
    # an unknown locale in the environment leaves the C locale
    with contextlib.suppress(locale.Error):
        locale.setlocale(locale.LC_ALL, "")
    # babel is given the C library's time locale, so both agree on it
    names = babel_names(locale.getlocale(locale.LC_TIME)[0]) or system_names()
    app = CalendarApp(local_now().date(), names, clock=local_now)
    loop = urwid.MainLoop(app.top, PALETTE, unhandled_input=app.unhandled_input)
    app.tick(loop)
    loop.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
