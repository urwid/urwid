#!/usr/bin/env python3
#
# Urwid example: monitor the output of a subprocess
#    Copyright (C) 2011 Ian Ward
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
"""Example: monitor and display the output of a subprocess while accepting input.

The subprocess is ``subproc2.py`` from the same directory, run with the same interpreter.
It prints the factors of a large number, and they are shown as they arrive.
:kbd:`Enter` exits and stops the subprocess.
The script writes no files, and exits with status 0.
"""

from __future__ import annotations

import os
import os.path
import subprocess
import sys
import typing

import urwid
from urwid.display.themes import monokai_dark

FACTOR_ME: typing.Final = 362923067964327863989661926737477737673859044111968554257667
RUN_ME: typing.Final = os.path.join(os.path.dirname(os.path.abspath(__file__)), "subproc2.py")
# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE: typing.Final = monokai_dark.THEME.palette(
    [
        ("body", "light gray", "black", None, "@text", "@background"),
        ("header", "black", "dark green", "standout", "@background", "@green"),
    ]
)


def exit_on_enter(key: str | tuple[str, int, int, int]) -> None:
    """Handle keys not consumed by the widgets: :kbd:`enter` to exit.

    :param key: unhandled key or mouse event
    :raises urwid.ExitMainLoop: when the user presses :kbd:`enter`
    """
    if key == "enter":
        raise urwid.ExitMainLoop


def main() -> None:
    """Run the subprocess and show its output until :kbd:`enter` is pressed."""
    output_widget = urwid.Text(f"Factors of {FACTOR_ME:d}:\n")
    edit_widget = urwid.Edit("Type anything or press enter to exit:")
    frame_widget = urwid.Frame[urwid.Filler[urwid.Text], urwid.AttrMap[urwid.Edit], None](
        header=urwid.AttrMap(edit_widget, "header"),
        body=urwid.Filler(output_widget, valign=urwid.BOTTOM),
        focus_part="header",
    )
    loop = urwid.MainLoop(urwid.AttrMap(frame_widget, "body"), PALETTE, unhandled_input=exit_on_enter)

    def received_output(data: bytes) -> bool:
        """Append data received from the subprocess to the output widget.

        :param data: bytes read from the subprocess's standard output
        :returns: ``True`` to keep the pipe watch registered
        """
        output_widget.set_text(typing.cast("str", output_widget.text) + data.decode("utf8"))
        return True

    write_fd = loop.watch_pipe(received_output)
    with subprocess.Popen(  # noqa: S603  # runs a file of this example with this interpreter
        [sys.executable, "-u", RUN_ME, str(FACTOR_ME)],
        stdout=write_fd,
        close_fds=True,
    ) as proc:
        # the child holds its own copy; closing this one lets the watch see the end of the output
        os.close(write_fd)
        try:
            loop.run()
        finally:
            # the search runs for seconds, and leaving the context waits for it
            proc.terminate()


if __name__ == "__main__":
    main()
