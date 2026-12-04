#!/usr/bin/env python3
#
# Urwid example: a spinner for every frame preset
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
"""Example: a spinner for every frame preset, started and stopped together.

Space starts or stops the spinners, + and - make them faster or slower,
s shows the next frame of the stopped spinners, and q or Q exits.

The script reads and writes no files. It exits with status 0.
"""

from __future__ import annotations

import urwid

# Bounds for + and -: a shorter interval redraws the screen almost continuously.
MIN_INTERVAL = 0.0125
MAX_INTERVAL = 1.6
# Dark Monokai: (name, 16-color fg, 16-color bg, monochrome settings, high-color fg, high-color bg).
PALETTE: tuple[tuple[str, str, str, str | None, str, str], ...] = (
    ("body", "light gray", "black", None, "#f8f8f2", "#272822"),
    ("frame", "light cyan", "black", None, "#66d9ef", "#272822"),
    ("help", "black", "dark green", "standout", "#272822", "#a6e22e"),
)


def main() -> None:
    """Build a row per frame preset and the key handling, and run the main loop."""
    spinners = [urwid.Spinner(frames) for frames in urwid.Spinner.Frames]
    rows = [
        urwid.Columns([(urwid.PACK, urwid.AttrMap(spinner, "frame")), urwid.Text(frames.name)], dividechars=1)
        for spinner, frames in zip(spinners, urwid.Spinner.Frames, strict=True)
    ]
    status = urwid.Text("")

    def show_status() -> None:
        state = "running" if spinners[0].running else "stopped"
        status.set_text(
            f"{state}, {spinners[0].interval:g} s per frame  space: start/stop  +/-: faster/slower  s: step  q: quit"
        )

    def start_all(_loop: urwid.MainLoop | None = None, _data: object = None) -> None:
        for spinner in spinners:
            spinner.start()
        show_status()

    def unhandled(key: str | tuple[str, int, int, int]) -> None:
        if key in {"q", "Q"}:
            for spinner in spinners:
                spinner.stop()
            raise urwid.ExitMainLoop
        if key == " ":
            if spinners[0].running:
                for spinner in spinners:
                    spinner.stop()
                show_status()
            else:
                start_all()
        elif key in {"+", "-"}:
            for spinner in spinners:
                spinner.interval = min(MAX_INTERVAL, max(MIN_INTERVAL, spinner.interval * (0.5 if key == "+" else 2)))
            show_status()
        elif key == "s":
            for spinner in spinners:
                if not spinner.running:
                    spinner.step()

    body = urwid.Filler(urwid.Pile(rows), valign=urwid.TOP)
    frame: urwid.Frame[urwid.AttrMap[urwid.Filler[urwid.Pile]], None, urwid.AttrMap[urwid.Text]] = urwid.Frame(
        urwid.AttrMap(body, "body"),
        footer=urwid.AttrMap(status, "help"),
    )
    loop = urwid.MainLoop(frame, PALETTE, unhandled_input=unhandled)
    # Started from an alarm, where the loop is running, so the spinners find it without loop=.
    loop.set_alarm_in(0, start_all)
    loop.run()


if __name__ == "__main__":
    main()
