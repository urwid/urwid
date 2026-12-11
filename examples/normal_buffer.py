#!/usr/bin/env python3
#
# Urwid example: a full-screen application in the terminal's normal buffer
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
"""Example: an application that fills the terminal, in the normal buffer.

The screen draws in the terminal's normal buffer instead of the alternate screen.
Each frame takes every row, so the shell's earlier output scrolls into the terminal's history above the first frame,
and the frames replace the visible screen. Use it to check the normal buffer by hand:

- resize the window: after a width change the visible rows scroll into the history and the frame starts again
  on the first row;
- click the items and scroll with the wheel: the header shows each input event, with the row it reached;
- press :kbd:`p` to pause the screen, as for another program: the frame is erased, a prompt waits for
  :kbd:`Enter`, and the frame is drawn again below what was typed;
- press :kbd:`e` to print a line above the frame with ``print_above()``;
- press :kbd:`ctrl z` to suspend, on POSIX systems, and :kbd:`q` to exit.

The last frame stays on the terminal, or is erased with ``--erase-on-exit``.

The script reads and writes no files. It exits with status 0.
"""

from __future__ import annotations

import argparse
import contextlib
import time
import typing

import urwid

if typing.TYPE_CHECKING:
    from collections.abc import Sequence

# Items in the list, more than a terminal shows, so the list scrolls.
ITEMS: typing.Final = 60
PALETTE: typing.Final = (
    ("header", "black", "light gray"),
    ("item", "light gray", "default"),
    ("item focus", "black", "dark cyan"),
    ("footer", "black", "dark green"),
)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line and return the parsed arguments."""
    parser = argparse.ArgumentParser(description="A full-screen application in the terminal's normal buffer.")
    parser.add_argument(
        "--erase-on-exit",
        action="store_true",
        help="erase the last frame when the program exits, instead of leaving it on the terminal",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the application until :kbd:`q` is pressed, and return the exit status."""
    args = parse_args(argv)
    screen = urwid.display.raw.Screen(alternate_buffer=False, erase_on_exit=args.erase_on_exit)
    size = urwid.Text("")
    event = urwid.Text("no input yet")
    pressed = urwid.Text("")

    def press(button: urwid.Button) -> None:
        pressed.set_text(f"pressed: {button.label}")

    items = [
        urwid.AttrMap(urwid.Button(f"item {number}", on_press=press), "item", "item focus")
        for number in range(1, ITEMS + 1)
    ]
    header = urwid.AttrMap(urwid.Pile([size, event, pressed]), "header")
    footer = urwid.AttrMap(
        urwid.Text("p: pause   e: print above   ctrl z: suspend   q: quit"),
        "footer",
    )
    frame = urwid.Frame(urwid.ListBox(urwid.SimpleFocusListWalker(items)), header=header, footer=footer)

    def show_size() -> None:
        cols, rows = screen.get_cols_rows()
        size.set_text(f"normal buffer, {cols} columns by {rows} rows")

    def record_input(
        keys: list[str | tuple[str, int, int, int]],
        _raw: list[int],
    ) -> list[str | tuple[str, int, int, int]]:
        # every event, mouse events with the column and the frame row they reached
        for key in keys:
            if key == "window resize":
                show_size()
            event.set_text(f"last input: {key!r}")
        return keys

    def unhandled(key: str | tuple[str, int, int, int]) -> None:
        if key in {"q", "Q"}:
            raise urwid.ExitMainLoop
        if key in {"p", "P"}:
            # ctrl d ends the prompt as Enter does
            with loop.paused(), contextlib.suppress(EOFError):
                input("The screen is paused. Type a line and press Enter to return: ")
        elif key in {"e", "E"}:
            screen.print_above(f"printed above the frame at {time.strftime('%H:%M:%S')}")

    loop = urwid.MainLoop(frame, PALETTE, screen=screen, input_filter=record_input, unhandled_input=unhandled)
    show_size()
    loop.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
