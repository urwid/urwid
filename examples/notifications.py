#!/usr/bin/env python3
#
# Urwid example: messages of each severity in the footer of a window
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
"""Example: messages of each severity in the footer of a window, each shown for five seconds.

g, i, w, e and r post a debug, an info, a warning, an error and a critical message,
s posts one that stays until it is dismissed,
d dismisses the newest message, c clears them all, and q exits. The keys work in either case.

The script reads and writes no files. It exits with status 0.
"""

from __future__ import annotations

import itertools

import urwid


def main() -> None:
    """Build the window with the notifications footer and the key handling, and run the main loop."""
    notifications = urwid.Notifications(
        max_count=5,
        severity_attr={
            urwid.Severity.DEBUG: "debug",
            urwid.Severity.INFO: "info",
            urwid.Severity.WARNING: "warning",
            urwid.Severity.ERROR: "error",
            urwid.Severity.CRITICAL: "critical",
        },
        default="g: debug  i: info  w: warning  e: error  r: critical  s: sticky  d: dismiss  c: clear  q: quit",
        default_attr="help",
    )
    numbers = itertools.count(1)
    severities = {
        "g": urwid.Severity.DEBUG,
        "i": urwid.Severity.INFO,
        "w": urwid.Severity.WARNING,
        "e": urwid.Severity.ERROR,
        "r": urwid.Severity.CRITICAL,
    }

    def unhandled(key: str | tuple[str, int, int, int]) -> None:
        if not isinstance(key, str):
            return
        # Shift or Caps Lock sends the upper-case key
        key = key.lower()
        if key == "q":
            raise urwid.ExitMainLoop
        if key in severities:
            severity = severities[key]
            notifications.notify(f"{severity.name.lower()} message {next(numbers)}", severity=severity)
        elif key == "s":
            notifications.notify(f"sticky message {next(numbers)}, d dismisses it", timeout=None)
        elif key == "d" and notifications.notifications:
            notifications.dismiss(notifications.notifications[-1])
        elif key == "c":
            notifications.clear()

    body = urwid.Filler(urwid.Text("Messages appear in the footer, oldest at the top.", align="center"))
    frame: urwid.Frame[urwid.Filler[urwid.Text], None, urwid.Notifications] = urwid.Frame(body, footer=notifications)
    palette: list[tuple[str, str, str]] = [
        ("help", "black", "light gray"),
        ("debug", "dark gray", "black"),
        ("info", "white", "dark blue"),
        ("warning", "black", "brown"),
        ("error", "white", "dark red"),
        ("critical", "yellow", "dark red"),
    ]
    urwid.MainLoop(frame, palette, unhandled_input=unhandled).run()


if __name__ == "__main__":
    main()
