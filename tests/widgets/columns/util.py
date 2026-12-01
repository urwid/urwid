from __future__ import annotations

import typing
import unittest

import urwid
from tests.util import SelectableText

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Collection
    from typing import Literal

    import urwid.testing


class ParentMutatingText(SelectableText):
    """Selectable text that runs *callback* before returning a key unhandled or accepting a cursor move."""

    def __init__(self, markup: str, callback: Callable[[], object]) -> None:
        """Run *callback* on every keypress and cursor move."""
        super().__init__(markup)
        self.callback = callback

    def keypress(self, size: tuple[int], key: str) -> str:
        """Run the callback, then return *key* unhandled."""
        self.callback()
        return super().keypress(size, key)

    def move_cursor_to_coords(self, _size: tuple[int], _col: int, _row: int) -> bool:
        """Run the callback, then accept the cursor move."""
        self.callback()
        return True


class ColumnsTestBase(unittest.TestCase):
    def assert_column_widths(
        self,
        expected: Collection[int],
        widget: urwid.Columns,
        size: tuple[int, int] | tuple[int] | tuple[()],
        description: str,
    ) -> None:
        column_widths, _, _ = widget.get_column_sizes(size)
        self.assertEqual(expected, column_widths, f"{description} expected {expected}, got {column_widths}")

    def check_move_cursor(
        self,
        expected: bool,
        widget: urwid.Columns,
        size: tuple[int, int] | tuple[int] | tuple[()],
        col: int | Literal["left", "right"],
        row: int,
        focus_position: int,
        pref_col: int | Literal["left", "right"] | None,
        description: str,
    ) -> None:
        moved = widget.move_cursor_to_coords(size, col, row)
        self.assertEqual(expected, moved, f"{description} expected {expected!r}, got {moved!r}")
        self.assertEqual(
            focus_position,
            widget.focus_position,
            f"{description} expected focus_position {focus_position!r}, got {widget.focus_position!r}",
        )
        w_pref_col = widget.get_pref_col(size)
        self.assertEqual(
            pref_col,
            w_pref_col,
            f"{description} expected pref_col {pref_col!r}, got {w_pref_col!r}",
        )
