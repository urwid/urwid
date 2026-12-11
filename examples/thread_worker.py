#!/usr/bin/env python3
#
# Urwid example: a worker thread that logs each run into a group of its own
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
# ]
# ///
"""Example: run a slow computation on a worker thread and show its progress, its log and its result.

Press :kbd:`Enter` on the button to start the computation and :kbd:`q` to exit.
The interface keeps answering keys while the worker runs.
Each run logs its steps through :class:`urwid.log_handler.ListWalkerHandler` into a group of its own
in a :class:`urwid.GroupedListWalker` below the result.
The header of the running group shows a spinner, and a finished run collapses; :kbd:`Enter` on a header toggles it.
"""

from __future__ import annotations

import contextlib
import dataclasses
import logging
import sys
import threading
import time
import typing

import urwid
import urwid.log_handler
from urwid.display.themes import monokai_dark

STEPS = 20
# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE: typing.Final = monokai_dark.THEME.palette(
    [
        ("body", "light gray", "black", None, "@text", "@background"),
        ("button normal", "light gray", "black", "standout", "@panel_text", "@panel"),
        ("button select", "black", "dark cyan", None, "@background", "@cyan"),
        ("pg normal", "light gray", "black", "standout", "@panel_text", "@panel"),
        ("pg complete", "black", "dark green", None, "@background", "@green"),
    ]
)


@dataclasses.dataclass(frozen=True, slots=True)
class Run:
    """One run of the computation: its number, its group of log rows and what logs into the group."""

    number: int
    group: urwid.RowGroup
    logger: logging.Logger
    handler: urwid.log_handler.ListWalkerHandler
    spinner: urwid.Spinner


class App:
    """The widgets, the main loop and the runs of the example."""

    def __init__(
        self,
        *,
        screen: urwid.BaseScreen | None = None,
        event_loop: urwid.EventLoop | None = None,
        delay: float = 0.2,
    ) -> None:
        """Build the widgets and the loop.

        :param screen: screen of the loop; ``None`` uses the default terminal screen.
        :param event_loop: event loop of the loop; ``None`` uses the default one.
        :param delay: seconds each step of the computation sleeps.
        """
        self.delay = delay
        self.status = urwid.Text("Not started.")
        self.progress = urwid.ProgressBar("pg normal", "pg complete", done=STEPS)
        self.walker = urwid.GroupedListWalker(group_maxlen=100, follow_end=True)
        self.worker: threading.Thread | None = None
        self.active: Run | None = None
        self.runs = 0
        body = urwid.Pile(
            [
                (
                    urwid.PACK,
                    urwid.AttrMap(urwid.Button("Compute", on_press=self.start), "button normal", "button select"),
                ),
                (urwid.PACK, self.progress),
                (urwid.PACK, self.status),
                urwid.ListBox(self.walker),
            ],
        )
        self.loop = urwid.MainLoop(
            urwid.AttrMap(body, "body"),
            palette=PALETTE,
            unhandled_input=self.handle_key,
            screen=screen,
            event_loop=event_loop,
        )

    def begin_run(self) -> Run:
        """Add a group for a new run, with a logger that only its handler handles, and start the spinner.

        Call it on the loop thread while the loop runs.
        """
        self.runs += 1
        spinner = urwid.Spinner()
        title = urwid.Columns([(urwid.PACK, spinner), urwid.Text(f"Run {self.runs}")], dividechars=1)
        group = self.walker.add_group(title, expanded=True)
        handler = urwid.log_handler.ListWalkerHandler(group, loop=self.loop)
        # A logger of its own that does not propagate, so a record reaches only this run's group.
        # It is not registered with getLogger(), which keeps every logger for the life of the process.
        logger = logging.Logger(f"thread_worker.run{self.runs}", logging.INFO)  # noqa: LOG001
        logger.propagate = False
        logger.addHandler(handler)
        spinner.start()
        self.status.set_text("Working...")
        self.progress.set_completion(0)
        self.active = Run(self.runs, group, logger, handler, spinner)
        return self.active

    def compute(self, run: Run) -> None:
        """Sum the squares of 1 to :data:`STEPS` slowly, reporting each step to the loop.

        Runs on the worker thread: widgets are changed only through :meth:`urwid.MainLoop.call_from_thread`,
        and the log handler hands its records to the loop the same way.
        """
        total = 0
        # RuntimeError: the loop stopped, so nothing shows the result any more
        with contextlib.suppress(RuntimeError):
            for step in range(1, STEPS + 1):
                time.sleep(self.delay)
                total += step * step
                run.logger.info("step %d of %d: total %d", step, STEPS, total)
                self.loop.call_from_thread(self.progress.set_completion, step)
            self.loop.call_from_thread(self.finish, run, total)

    def finish(self, run: Run, total: int) -> None:
        """Show the result, detach the run's handler and collapse its group, on the loop thread."""
        # close() drops the records still queued, so they are shown first.
        run.handler.flush()
        run.logger.removeHandler(run.handler)
        run.handler.close()
        run.spinner.stop()
        run.group.header.title = f"Run {run.number}: the sum of squares is {total}"
        run.group.expanded = False
        self.status.set_text(f"Done: the sum of squares is {total}.")
        if self.active is run:
            self.active = None

    def start(self, _button: urwid.Button | None = None) -> None:
        """Start a run on a worker thread, unless one is still running."""
        if self.worker is not None and self.worker.is_alive():
            return
        run = self.begin_run()
        # A daemon thread, so that q does not wait for the computation to finish.
        self.worker = threading.Thread(target=self.compute, args=(run,), daemon=True)
        self.worker.start()

    @staticmethod
    def handle_key(key: str | tuple[str, int, int, int]) -> None:
        """Exit on :kbd:`q`.

        :param key: unhandled key or mouse event
        :raises urwid.ExitMainLoop: when the user presses :kbd:`q`
        """
        if key in {"q", "Q"}:
            raise urwid.ExitMainLoop

    def run(self) -> None:
        """Run the loop, and detach the handler of a run still working when it ends."""
        try:
            self.loop.run()
        finally:
            if self.active is not None:
                self.active.logger.removeHandler(self.active.handler)
                self.active.handler.close()


def main() -> int:
    """Run the example.

    :returns: the exit status, 0.
    """
    App().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
