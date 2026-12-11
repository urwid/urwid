#!/usr/bin/env python3
#
# Urwid example: a pager that reads a text file only as far as it is shown
#    Copyright (C) 2004-2009  Ian Ward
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
"""Example: a pager that reads a text file only as far as it is shown.

A :class:`urwid.RecordListWalker` reads the lines from the file in chunks as the list box reaches them,
and keeps at most a few thousand of them, so even a huge file opens at once and paging through it uses little memory.

Keys:

- the arrows, :kbd:`page up` and :kbd:`page down` scroll;
- :kbd:`home` goes to the first line, and :kbd:`end` reads the last lines from the end of the file;
- a number followed by :kbd:`g` goes to that line, and :kbd:`g` alone to the first line;
- :kbd:`esc` forgets a number typed so far;
- :kbd:`q` or :kbd:`Q` quits;
- a click or a drag on the scroll bar goes to that place in the file, estimated from the length of the lines read.

The file is read as UTF-8, with any bytes that are not UTF-8 shown as replacement characters.
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import itertools
import pathlib
import string
import sys
import typing

import urwid
from urwid.display.themes import monokai_dark

if typing.TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE: typing.Final = monokai_dark.THEME.palette(
    [
        ("body", "light gray", "black", None, "@text", "@background"),
        ("status", "black", "dark green", "standout", "@background", "@green"),
    ]
)
# Most digits a line number may have; more are ignored.
MAX_DIGITS: typing.Final = 12
# How many lines are read at a time, and the most lines kept.
CHUNK: typing.Final = 256
MAXLEN: typing.Final = 16 * CHUNK
# The line length the scroll bar assumes before any line is read.
LINE_LENGTH: typing.Final = 80


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True)
class Line:
    """One line of the file.

    It holds its text, and the offsets in the file where it starts and where the next line starts,
    which is where reading goes on.
    """

    offset: int
    end: int
    text: str


class LineSource:
    """The lines of an open binary file, read after or before a line without keeping any of them."""

    __slots__ = ("__weakref__", "_bytes", "_file", "_lines")

    # How many bytes are read at a time when reading backwards.
    BLOCK: typing.ClassVar[int] = 64 * 1024

    def __init__(self, file: typing.BinaryIO) -> None:
        """Read the lines of *file*.

        The file stays open while the source is in use, and nothing is read yet.
        """
        self._file = file
        # the bytes and the lines loaded so far, whose ratio is the line length the scroll bar assumes
        self._bytes = 0
        self._lines = 0

    def load(self, anchor: Line | None, count: int, *, before: bool) -> list[Line]:
        """Return up to *count* lines after *anchor*, or before it.

        *anchor* is ``None`` for the first lines of the file, or its last lines with *before*.
        """
        if not before:
            lines = self._read_after(0 if anchor is None else anchor.end, count)
        else:
            lines = self._read_before(self._size() if anchor is None else anchor.offset, count)
        self._bytes += sum(line.end - line.offset for line in lines)
        self._lines += len(lines)
        return lines

    def estimate(self, line: Line) -> tuple[int, int]:
        """Return the estimated number of *line*, counted from 0, and the estimated number of lines in the file."""
        length = self._line_length()
        return int(line.offset / length), max(int(self._size() / length), 1)

    def locate(self, index: int) -> Line | None:
        """Return the line at the estimated number *index*, counted from 0, the reverse of :meth:`estimate`.

        :returns: the line that starts at or after the estimated offset, the last line past the end of the file,
            and ``None`` for an empty file.
        """
        size = self._size()
        if not size:
            return None
        offset = min(max(int(index * self._line_length()), 0), size - 1)
        if offset:
            # the rest of the line the estimated offset falls into, so the line returned starts at or after it
            self._file.seek(offset - 1)
            offset += len(self._file.readline()) - 1
        line = next(self._lines_from(offset), None)
        return line if line is not None else self._read_before(size, 1)[-1]

    def _size(self) -> int:
        """Return the size of the file, which may grow while it is shown."""
        return self._file.seek(0, 2)

    def _line_length(self) -> float:
        """Return the average length of the lines loaded so far."""
        return self._bytes / self._lines if self._lines else LINE_LENGTH

    def line(self, number: int) -> Line | None:
        """Return line *number*, counted from 1, reading the file from its start up to it.

        :returns: the last line when the file is shorter, the first line for a number below 1,
            and ``None`` for an empty file.
        """
        last = collections.deque(itertools.islice(self._lines_from(0), max(number, 1)), maxlen=1)
        return last[0] if last else None

    def _read_after(self, offset: int, count: int) -> list[Line]:
        """Return up to *count* lines that start at *offset* or after it."""
        return list(itertools.islice(self._lines_from(offset), count))

    def _lines_from(self, offset: int) -> Iterator[Line]:
        """Yield the lines that start at *offset* or after it, reading each one as it is taken."""
        self._file.seek(offset)
        while raw := self._file.readline():
            yield Line(offset, offset + len(raw), _text(raw))
            offset += len(raw)

    def _read_before(self, offset: int, count: int) -> list[Line]:
        """Return up to *count* lines that end at *offset* or before it.

        *offset* starts a line or ends the file.
        """
        start = offset
        # the blocks read, last first, so each byte is read and counted once however long a line is
        blocks: list[bytes] = []
        newlines = 0
        # count + 1 newlines hold count whole lines, as the bytes before the first newline may be a part of a line
        while start > 0 and newlines <= count:
            end = start
            start = max(0, start - self.BLOCK)
            self._file.seek(start)
            blocks.append(self._file.read(end - start))
            newlines += blocks[-1].count(b"\n")
        data = b"".join(reversed(blocks))
        if start > 0:
            cut = data.index(b"\n") + 1
            start += cut
            data = data[cut:]
        lines = []
        # split at "\n" alone, as readline() does, so a line has the same offset whichever way it was read
        pieces = data.split(b"\n")
        for index, piece in enumerate(pieces):
            raw = piece if index == len(pieces) - 1 else piece + b"\n"
            if raw:
                lines.append(Line(start, start + len(raw), _text(raw)))
                start += len(raw)
        return lines[-count:]


def _text(raw: bytes) -> str:
    """Return the text of a line read from the file.

    It is decoded, without its line end, and with the tabs expanded.
    """
    return raw.decode("utf-8", errors="replace").rstrip("\r\n").expandtabs()


class Pager:
    """The pager screen: the lines of the file and a status line, with the keys the list box leaves unused."""

    __slots__ = ("__weakref__", "frame", "keys", "listbox", "number", "source", "walker")

    def __init__(self, source: LineSource, name: str) -> None:
        """Show the lines of *source*, with *name* on the status line."""
        self.source = source
        # Each line is keyed by its offset in the file, which is known whichever way the file is read.
        self.walker: urwid.RecordListWalker[Line, urwid.Text] = urwid.RecordListWalker(
            (),
            lambda line: urwid.Text(line.text),
            key=lambda line: line.offset,
            load=source.load,
            chunk=CHUNK,
            maxlen=MAXLEN,
            estimate=source.estimate,
            locate=source.locate,
        )
        self.listbox: urwid.ListBox[int] = urwid.ListBox(self.walker)
        # The digits typed so far for a following "g".
        self.number = ""
        # The number typed so far and the keys, right of the file name, which is cut to fit.
        self.keys = urwid.Text("")
        status = urwid.Columns(
            [
                urwid.Text(name, wrap=urwid.WrapMode.ELLIPSIS),
                (urwid.PACK, self.keys),
            ],
            dividechars=2,
        )
        self.frame: urwid.Frame[urwid.ScrollBar[urwid.ListBox[int]], None, urwid.AttrMap[urwid.Columns]] = urwid.Frame(
            urwid.ScrollBar(self.listbox, scroll_by_focus=True),
            footer=urwid.AttrMap(status, "status"),
        )
        self.show_status()

    def show_status(self) -> None:
        """Show the number typed so far and the keys."""
        typed = f"{self.number}g  " if self.number else ""
        self.keys.set_text(f"{typed}<number>g: go to line, q: quit")

    def go_to(self, number: int) -> None:
        """Show line *number*, counted from 1, at the top.

        A file shorter than that shows its last line, and an empty file stays as it is.
        """
        line = self.source.line(number)
        if line is not None:
            self.walker.load_at(line)
            self.listbox.set_focus(self.walker.position(line.offset))
            self.listbox.set_focus_valign("top")

    def unhandled_input(self, key: str | tuple[str, int, int, int]) -> bool | None:
        """Handle a key the list box did not use.

        :returns: ``True`` when the key was handled, ``None`` otherwise.
        :raises urwid.ExitMainLoop: on :kbd:`q` or :kbd:`Q`.
        """
        if not isinstance(key, str):
            return None
        if len(key) == 1 and key in string.digits:
            self.number = (self.number + key)[:MAX_DIGITS]
        elif key == "g":
            self.go_to(int(self.number or "1"))
            self.number = ""
        elif key == "esc":
            self.number = ""
        elif key in {"q", "Q"}:
            raise urwid.ExitMainLoop
        else:
            return None
        self.show_status()
        return True


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description="Page through a text file.")
    parser.add_argument("file", type=pathlib.Path, help="the file to show")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the pager and return the exit status."""
    args = parse_args(argv)
    try:
        file = args.file.open("rb")
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 1
    with file:
        pager = Pager(LineSource(file), str(args.file))
        urwid.MainLoop(urwid.AttrMap(pager.frame, "body"), PALETTE, unhandled_input=pager.unhandled_input).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
