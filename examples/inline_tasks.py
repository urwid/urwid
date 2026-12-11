#!/usr/bin/env python3
#
# Urwid example: a task list drawn below the shell prompt, in the terminal's normal buffer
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
"""Example: tasks with progress bars drawn below the shell prompt.

The screen draws in the terminal's normal buffer, so what the shell printed before stays on the screen
and in the scrollback. The frame is only as tall as its content: it grows when tasks are added and shrinks
as they finish. A finished task is written above the frame with ``print_above()``, into the terminal's history.

Press :kbd:`a` to add tasks, click :guilabel:`skip` to finish a task at once, :kbd:`p` to pause or go on,
:kbd:`s` to take one step while paused, and :kbd:`q` to exit.
The last frame stays on the terminal below the printed lines, or is erased with ``--erase-on-exit``.
With ``--paused`` the tasks wait for :kbd:`p` or :kbd:`s` before they make progress.

The script reads and writes no files. It exits with status 0.
"""

from __future__ import annotations

import argparse
import dataclasses
import itertools
import typing

import urwid

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence

# Seconds between two progress steps.
TICK: typing.Final = 0.1
# Tasks that make progress at the same time; the others wait.
RUNNING_AT_ONCE: typing.Final = 3
# The task names, and the steps each one takes; "a" adds the next three of them, in a cycle.
TASK_KINDS: typing.Final = (
    ("download sources", 25),
    ("unpack archive", 12),
    ("configure", 18),
    ("compile", 40),
    ("run tests", 30),
    ("build documentation", 20),
    ("package", 10),
)
PALETTE: typing.Final = (
    ("name", "default", "default"),
    ("bar", "black", "dark gray"),
    ("bar done", "black", "dark cyan"),
    ("done", "dark green", "default"),
    ("skipped", "brown", "default"),
    ("waiting", "dark gray", "default"),
    ("help", "dark gray", "default"),
)


@dataclasses.dataclass(slots=True, weakref_slot=True)
class Task:
    """A task in the list: its name, its steps, and how far it got."""

    name: str
    steps: int
    done: int = 0
    # one of the tasks making progress, not one that waits
    started: bool = False
    skipped: bool = False


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line and return the parsed arguments."""
    parser = argparse.ArgumentParser(description="Tasks with progress bars below the shell prompt.")
    parser.add_argument(
        "--erase-on-exit",
        action="store_true",
        help="erase the last frame when the program exits, instead of leaving it on the terminal",
    )
    parser.add_argument(
        "--paused",
        action="store_true",
        help="start paused: p goes on, s takes one step",
    )
    return parser.parse_args(argv)


def task_row(task: Task, skip: Callable[[Task], None]) -> urwid.Columns:
    """Return the row of a running *task*: its name, its progress bar and a skip button."""
    button = urwid.Button("skip", on_press=lambda _button: skip(task))
    return urwid.Columns(
        [
            (22, urwid.AttrMap(urwid.Text(task.name, wrap=urwid.WrapMode.ELLIPSIS), "name")),
            urwid.ProgressBar("bar", "bar done", task.done, task.steps),
            (urwid.PACK, button),
        ],
        dividechars=1,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the task list until :kbd:`q` is pressed, and return the exit status."""
    args = parse_args(argv)
    kinds: Iterator[tuple[str, int]] = itertools.cycle(TASK_KINDS)
    tasks: list[Task] = []
    rows = urwid.Pile([])
    waiting = urwid.Text("")
    help_text = urwid.Text(("help", "a: add tasks   click skip: finish   p: pause   s: step   q: quit"))
    # Content at the top of a Filler: the blank rows below it are not drawn, so the frame is as tall as its content.
    body = urwid.Filler(urwid.Pile([rows, waiting, help_text]), valign=urwid.TOP)
    screen = urwid.display.raw.Screen(alternate_buffer=False, erase_on_exit=args.erase_on_exit)

    def add_tasks() -> None:
        tasks.extend(Task(name, steps) for name, steps in itertools.islice(kinds, 3))
        for task in tasks[:RUNNING_AT_ONCE]:
            task.started = True

    def finish(task: Task) -> None:
        tasks.remove(task)
        if task.skipped:
            screen.print_above([("skipped", "skipped  "), task.name])
        else:
            screen.print_above([("done", "done     "), task.name, f", {task.steps} steps"])

    def skip(task: Task) -> None:
        task.skipped = True
        finish(task)
        for waiting_task in tasks[:RUNNING_AT_ONCE]:
            waiting_task.started = True
        show()

    def show() -> None:
        running = [task for task in tasks if task.started]
        rows.contents = [(task_row(task, skip), rows.options()) for task in running]
        count = len(tasks) - len(running)
        if count:
            waiting.set_text(("waiting", f"{count} waiting"))
        elif not tasks:
            waiting.set_text(("waiting", "All tasks finished."))
        else:
            waiting.set_text("")

    def step() -> None:
        for task in tasks[:RUNNING_AT_ONCE]:
            task.started = True
            task.done += 1
        # a task is finished in the step that completes it, so no full bar is left to skip
        for task in [task for task in tasks if task.done >= task.steps]:
            finish(task)
        for task in tasks[:RUNNING_AT_ONCE]:
            task.started = True
        show()

    # the alarm of the next step, None while paused
    alarm: object = None

    def tick(_loop: urwid.MainLoop, _data: object) -> None:
        nonlocal alarm
        step()
        alarm = loop.set_alarm_in(TICK, tick)

    def unhandled(key: str | tuple[str, int, int, int]) -> None:
        nonlocal alarm
        if key in {"q", "Q"}:
            raise urwid.ExitMainLoop
        if key in {"a", "A"}:
            add_tasks()
            show()
        elif key in {"p", "P"}:
            if alarm is None:
                alarm = loop.set_alarm_in(TICK, tick)
            else:
                loop.remove_alarm(alarm)
                alarm = None
        elif key in {"s", "S"} and alarm is None:
            step()

    loop = urwid.MainLoop(body, PALETTE, screen=screen, unhandled_input=unhandled)
    add_tasks()
    show()
    if not args.paused:
        alarm = loop.set_alarm_in(TICK, tick)
    loop.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
