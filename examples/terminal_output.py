#!/usr/bin/env python3
#
# Urwid example: the output of a command in a terminal output widget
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
#     "urwid>=5.2",
# ]
# ///
"""Example: a chart drawn with terminal escape sequences, shown in a TerminalOutput widget.

The chart is drawn again for the new size whenever the window is resized, and the chart drawn before scrolls into
the scrollback: Page Up and Page Down, or the mouse wheel, scroll through it, and q or Q exits.

The script reads and writes no files. It exits with status 0.
"""

from __future__ import annotations

import math

import urwid

# A cell filled from the bottom in eighths, from empty to full.
EIGHTHS = " ▁▂▃▄▅▆▇█"


def chart(columns: int, rows: int) -> str:
    """Return the escape sequences and text that draw the chart on a screen of *columns* by *rows*."""
    parts = [
        # move the chart drawn before into the scrollback, then start again at the top-left corner
        f"\x1b[{rows};1H" + "\n" * rows + "\x1b[H",
        f"\x1b[1mTerminalOutput {columns}x{rows}\x1b[0m",
        # a strip of the 216 colors of the 256-color cube
        "\x1b[2;1H" + "".join(f"\x1b[48;5;{16 + column * 216 // columns}m " for column in range(columns)) + "\x1b[0m",
    ]
    height = rows - 2
    for row in range(height):
        level = (height - 1 - row) * 8
        line = []
        for column in range(columns):
            value = (math.sin(4 * math.pi * column / columns) + 1) / 2 * height * 8
            red, blue = 255 * column // columns, 255 - 255 * column // columns
            line.append(f"\x1b[38;2;{red};96;{blue}m{EIGHTHS[min(8, max(0, round(value) - level))]}")
        parts.append(f"\x1b[{row + 3};1H" + "".join(line) + "\x1b[0m")
    return "".join(parts)


def main() -> None:
    """Show the chart, drawn again on each resize, with the key handling."""
    # a size no window has, so the first render resizes and draws the chart for the real size
    output = urwid.TerminalOutput(size=(1, 1))

    def draw_for(widget: urwid.TerminalOutput, size: tuple[int, int]) -> None:
        widget.write(chart(*size))

    urwid.connect_signal(output, "resize", draw_for)

    def unhandled(key: str | tuple[str, int, int, int]) -> None:
        if key in {"q", "Q"}:
            raise urwid.ExitMainLoop

    frame: urwid.Frame[urwid.TerminalOutput, None, urwid.Text] = urwid.Frame(
        output,
        footer=urwid.Text("Page Up/Page Down or the mouse wheel: scroll back  q: quit"),
    )
    urwid.MainLoop(frame, unhandled_input=unhandled).run()


if __name__ == "__main__":
    main()
