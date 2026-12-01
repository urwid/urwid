from __future__ import annotations

import typing
import unittest

import urwid
import urwid.testing
from tests.util import SelectableText

if typing.TYPE_CHECKING:
    from collections.abc import Callable


class NotAWidget:
    __slots__ = ("name", "symbol")

    def __init__(self, name: str, symbol: bytes) -> None:
        self.name = name
        self.symbol = symbol

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r}, symbol={self.symbol!r})"

    def selectable(self) -> bool:
        return False

    def pack(self, max_col_row: tuple[int, int] | tuple[int], focus: bool = False) -> int:
        if len(max_col_row) == 2:
            return max_col_row
        return max_col_row[0], self.rows(max_col_row)

    def rows(self, max_col_row: tuple[int], focus=False) -> int:
        return 1

    def render(self, max_col_row: tuple[int, int] | tuple[int], focus: bool = False) -> urwid.Canvas:
        maxcol = max_col_row[0]
        line = self.symbol * maxcol
        if len(max_col_row) == 1:
            return urwid.TextCanvas((line,), maxcol=maxcol)
        return urwid.TextCanvas((line,) * max_col_row[1], maxcol=maxcol)


class ParentMutatingText(SelectableText):
    """Selectable text that runs *callback* before returning a key unhandled or answering a cursor move."""

    def __init__(self, markup: str, callback: Callable[[], object], *, accept_cursor: bool = True) -> None:
        """Run *callback* on every keypress and cursor move, and answer cursor moves with *accept_cursor*."""
        super().__init__(markup)
        self.callback = callback
        self.accept_cursor = accept_cursor

    def keypress(self, size: tuple[int], key: str) -> str:
        """Run the callback, then return *key* unhandled."""
        self.callback()
        return super().keypress(size, key)

    def move_cursor_to_coords(self, _size: tuple[int], _col: int, _row: int) -> bool:
        """Run the callback, then report whether the cursor move is accepted."""
        self.callback()
        return self.accept_cursor


class PileTestBase(unittest.TestCase):
    def ktest(self, desc, contents, focus_item, key, rkey, rfocus, rpref_col):
        p = urwid.Pile(contents, focus_item)
        rval = p.keypress((20,), key)
        assert rkey == rval, f"{desc} key expected {rkey!r} but got {rval!r}"
        new_focus = contents.index(p.focus)
        assert new_focus == rfocus, f"{desc} focus expected {rfocus!r} but got {new_focus!r}"
        new_pref = p.get_pref_col((20,))
        assert new_pref == rpref_col, f"{desc} pref_col expected {rpref_col!r} but got {new_pref!r}"
