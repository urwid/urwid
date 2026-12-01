from __future__ import annotations

import urwid
import urwid.testing

LGPL_HEADER = """
Copyright (C) <year>  <name of author>

This library is free software; you can redistribute it and/or
modify it under the terms of the GNU Lesser General Public
License as published by the Free Software Foundation; either
version 2.1 of the License, or (at your option) any later version.

This library is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
Lesser General Public License for more details.

You should have received a copy of the GNU Lesser General Public
License along with this library; if not, write to the Free Software
Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301  USA
"""


class ColumnRecorder(urwid.Text):
    """Selectable text that records the column and row of every mouse event it gets."""

    def __init__(self, markup, seen: list[tuple[int, int]] | None = None) -> None:
        """Record into `seen`, or into a new list when it is not given."""
        super().__init__(markup)
        self.seen: list[tuple[int, int]] = [] if seen is None else seen

    def selectable(self) -> bool:
        """Return ``True``: the recorder stands in for an interactive widget."""
        return True

    def mouse_event(self, size, event, button, col, row, focus) -> bool:
        """Record the position and leave the event unhandled."""
        self.seen.append((col, row))
        return False


class FixedLines(urwid.Widget):
    """A FIXED widget of text lines with an optional cursor, drawn only with focus.

    It handles only the keys of *cursor_keys*, each by moving the cursor to its column and row.
    It records the position of every mouse event and of every cursor move it gets,
    and leaves the mouse events unhandled.
    """

    _sizing = frozenset((urwid.FIXED,))

    def __init__(
        self,
        *lines: str,
        cursor: tuple[int, int] | None = None,
        pref_col: int | None = None,
        cursor_keys: dict[str, tuple[int, int]] | None = None,
    ) -> None:
        super().__init__()
        self.lines = lines
        self.cursor = cursor
        self.pref_col = pref_col
        self.cursor_keys = cursor_keys or {}
        self.seen: list[tuple[str, int, int, int]] = []
        self.moved_to: list[tuple[int | str, int]] = []

    def selectable(self) -> bool:
        return True

    def pack(self, size: tuple[()] = (), focus: bool = False) -> tuple[int, int]:
        return max(len(line) for line in self.lines), len(self.lines)

    def render(self, size: tuple[()], focus: bool = False) -> urwid.TextCanvas:
        cols, _rows = self.pack()
        return urwid.TextCanvas(
            [line.ljust(cols).encode() for line in self.lines],
            cursor=self.cursor if focus else None,
            maxcol=cols,
        )

    def keypress(self, size: tuple[()], key: str) -> str | None:
        if key in self.cursor_keys:
            self.cursor = self.cursor_keys[key]
            self._invalidate()
            return None
        return key

    def mouse_event(
        self,
        size: tuple[()],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool:
        self.seen.append((event, button, col, row))
        return False

    def get_cursor_coords(self, size: tuple[()]) -> tuple[int, int] | None:
        return self.cursor

    def get_pref_col(self, size: tuple[()]) -> int | None:
        return self.pref_col

    def move_cursor_to_coords(self, size: tuple[()], col: int | str, row: int) -> bool:
        self.moved_to.append((col, row))
        return True


def trivial_AttrMap(widget):
    return urwid.AttrMap(widget, {})
