#!/usr/bin/env python3
#
# Urwid example: suspend the main loop to run an external editor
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
"""Example: hand the terminal to an external editor and show what was written in it.

Press :kbd:`e` to edit the text in ``$EDITOR`` (``vi`` when it is not set) and :kbd:`q` to exit.

Each edit writes the text to a new temporary file, runs the editor on it in this terminal,
reads the file back and removes it.
The script exits with status 0.
"""

from __future__ import annotations

import os
import pathlib
import shlex
import subprocess
import tempfile

import urwid


def edit_text(loop: urwid.MainLoop, text_widget: urwid.Text) -> None:
    """Run the editor on a temporary file holding the text and show the edited content.

    :param loop: main loop whose screen is paused while the editor runs
    :param text_widget: the widget whose text is edited
    """
    # $EDITOR is a shell command line such as "vim -f" or "code --wait", not an executable name
    editor = shlex.split(os.environ.get("EDITOR", "")) or ["vi"]
    fd, name = tempfile.mkstemp(suffix=".txt")
    path = pathlib.Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(str(text_widget.text))
        with loop.paused():
            subprocess.run([*editor, str(path)], check=False)  # noqa: S603  # Example can be insecure
        text_widget.set_text(path.read_text(encoding="utf-8"))
    finally:
        path.unlink(missing_ok=True)


def main() -> None:
    """Run the example."""
    text_widget = urwid.Text("Press e to edit this text in $EDITOR, q to exit.\n")

    def handle_key(key: str | tuple[str, int, int, int]) -> None:
        """Handle keys not consumed by the widgets: :kbd:`e` to edit, :kbd:`q` to exit.

        :param key: unhandled key or mouse event
        :raises urwid.ExitMainLoop: when the user presses :kbd:`q`
        """
        if key == "e":
            edit_text(loop, text_widget)
        elif key in {"q", "Q"}:
            raise urwid.ExitMainLoop

    loop = urwid.MainLoop(urwid.Filler(text_widget, valign=urwid.TOP), unhandled_input=handle_key)
    loop.run()


if __name__ == "__main__":
    main()
