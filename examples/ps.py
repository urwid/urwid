#!/usr/bin/env python3
#
# Urwid example: the processes of the current user in a table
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
#     "psutil>=7.2.2",
#     "urwid>=5.3",
# ]
# ///
"""Example: the processes of the current user in a table, read once when the program starts.

The processes are records in a :class:`urwid.RecordListWalker`, and a :class:`urwid.Table` built with ``body=`` shows
them: a row is built for a process only when the table shows it.
``psutil`` reads the processes, so the program runs on Linux, the BSDs, macOS and Windows.

Keys and mouse:

- the arrows, :kbd:`page up`, :kbd:`page down`, :kbd:`home`, :kbd:`end` and the mouse wheel scroll;
- a click or a drag on the scroll bar goes to that place in the list;
- a click on a column label sorts by that column, and a second click on it reverses the order;
- :kbd:`up` at the first row focuses the labels, :kbd:`left` and :kbd:`right` move between them,
  :kbd:`enter` sorts as a click does, and :kbd:`down` goes back to the list;
- :kbd:`q`, :kbd:`Q` or :kbd:`esc` quits.

The list starts sorted by PID.

An error from ``psutil`` while the processes are read ends the program with a traceback and exit status 1.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import sys
import typing

import psutil

import urwid
from urwid.display.themes import monokai_dark
from urwid.widget import TableLayout

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Iterable

    from _typeshed import SupportsRichComparison

# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE: typing.Final = monokai_dark.THEME.palette(
    [
        ("body", "light gray", "black", None, "@text", "@background"),
        ("header", "black", "dark cyan", "standout", "@background", "@cyan"),
        ("focus", "black", "light gray", "standout", "@background", "@text"),
        ("status", "black", "dark green", "standout", "@background", "@green"),
    ]
)
# The attributes read from each process: one call per process reads them all.
ATTRS: typing.Final = ("pid", "username", "status", "memory_info", "create_time", "name", "cmdline")
# C0 and C1 control characters and DEL, shown as "?": a command line is text the program did not write,
# and the terminal would execute them.
CONTROLS: typing.Final = dict.fromkeys([*range(0x20), *range(0x7F, 0xA0)], "?")


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True)
class Process:
    """One process as read when the program started."""

    pid: int
    status: str
    #: resident memory in bytes, ``None`` when the system did not give it
    rss: int | None
    started: dt.datetime | None
    command: str


def read_processes(user: str) -> list[Process]:
    """Return the processes that *user* runs, by process ID, the order ``psutil`` gives them in.

    A process the system does not let the user read the attributes of shows what is known of it.
    A process that ends while it is read is left out.
    """
    processes: list[Process] = []
    for process in psutil.process_iter(ATTRS, ad_value=None):
        info = process.info
        if info["username"] != user:
            continue
        created = info["create_time"]
        processes.append(
            Process(
                pid=info["pid"],
                status=str(info["status"] or "?"),
                rss=None if info["memory_info"] is None else info["memory_info"].rss,
                started=None if created is None else dt.datetime.fromtimestamp(created).astimezone(),
                # a kernel thread or a process of another session can have no command line, only a name
                command=" ".join(info["cmdline"] or ()) or f"[{info['name'] or '?'}]",
            )
        )
    return processes


def _cells(process: Process, today: dt.date) -> list[str]:
    """Return the text of each column for *process*.

    Resident memory is in MiB with one decimal.
    A start on *today* is shown as a time of day, an earlier one as a date.
    A value the system did not give is ``"-"``.
    """
    started = process.started
    return [
        str(process.pid),
        process.status,
        "-" if process.rss is None else f"{process.rss / 2**20:.1f}",
        "-" if started is None else started.strftime("%H:%M:%S" if started.date() == today else "%Y-%m-%d"),
        process.command.translate(CONTROLS),
    ]


# The sort key of each column, in the order of the columns; a value the system did not give sorts first.
SORT_KEYS: typing.Final[tuple[Callable[[Process], SupportsRichComparison], ...]] = (
    lambda process: process.pid,
    lambda process: process.status,
    lambda process: (process.rss is not None, process.rss or 0),
    lambda process: (process.started is not None, 0 if process.started is None else process.started.timestamp()),
    lambda process: process.command.casefold(),
)


class ProcessTable:
    """The screen: the processes in a table under a sortable header and a status line, with the key that quits."""

    __slots__ = ("__weakref__", "frame", "table", "walker")

    def __init__(self, processes: Iterable[Process], user: str, *, today: dt.date) -> None:
        """Show *processes*, which *user* runs.

        A process that started on *today* shows its start as a time of day.
        """
        records = list(processes)
        layout = TableLayout(
            [
                urwid.TableColumn("PID", key="pid", align=urwid.RIGHT),
                urwid.TableColumn("Status", key="status"),
                urwid.TableColumn("RSS MiB", key="rss", align=urwid.RIGHT),
                urwid.TableColumn("Started", key="started"),
                urwid.TableColumn("Command", key="command", width=(urwid.WEIGHT, 1), wrap=urwid.ELLIPSIS),
            ],
            dividechars=2,
            keep_widest=True,
        )
        # The short columns are as wide as their data and their label with a sort mark from the start,
        # so they change neither while rows are built for the view nor when a sort marks their label.
        texts = [_cells(process, today) for process in records]
        widths: dict[Hashable, int] = {}
        for index in range(4):
            marked = urwid.Text([layout.columns[index].label, " ^"]).pack(())[0]
            widths[index] = max((marked, *(len(cells[index]) for cells in texts)))
        layout.widen(widths)
        self.walker: urwid.RecordListWalker[Process, urwid.TableRow] = urwid.RecordListWalker(
            records,
            lambda process: layout.row(_cells(process, today), data=process),
            key=lambda process: process.pid,
        )
        self.table = urwid.Table(
            layout,
            body=self.walker,
            header_attr="header",
            focus_attr="focus",
            scrollbar=True,
            # a click or a drag on the scroll bar moves the focus, which scrolls the list
            scrollbar_scroll_by_focus=True,
            sortable=True,
        )
        self.table.mark_sorted("pid")
        urwid.connect_signal(self.table, "header activated", self.sort)
        status = urwid.Text(f"{len(records)} processes of {user}  q: quit".translate(CONTROLS))
        self.frame: urwid.Frame[urwid.Table, None, urwid.AttrMap[urwid.Text]] = urwid.Frame(
            self.table,
            footer=urwid.AttrMap(status, "status"),
        )

    def sort(self, _table: urwid.Table, column: int) -> bool:
        """Sort the processes by *column*, or reverse the order when they are already sorted by it.

        The walker sorts the records, and the focus stays on its process.

        :returns: ``True``, so the key that sorted is not passed on.
        """
        reverse = self.table.sort_column == column and not self.table.sort_reverse
        self.walker.sort(key=SORT_KEYS[column], reverse=reverse)
        self.table.mark_sorted(column, reverse=reverse)
        return True

    @staticmethod
    def unhandled_input(key: str | tuple[str, int, int, int]) -> None:
        """Quit on :kbd:`q`, :kbd:`Q` or :kbd:`esc`, and leave any other input unhandled.

        :raises urwid.ExitMainLoop: on those keys.
        """
        if key in {"q", "Q", "esc"}:
            raise urwid.ExitMainLoop


def main() -> int:
    """Read the processes of the current user, show them until the user quits, and return the exit status."""
    user = psutil.Process().username()
    screen = ProcessTable(read_processes(user), user, today=dt.datetime.now().astimezone().date())
    urwid.MainLoop(urwid.AttrMap(screen.frame, "body"), PALETTE, unhandled_input=screen.unhandled_input).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
