from __future__ import annotations

import dataclasses
import unittest

import urwid
import urwid.testing


class ListBoxKeypressTestBase(unittest.TestCase):
    def ktest(
        self,
        desc: str,
        key,
        body,
        focus: int,
        offset_inset: int,
        exp_focus: int,
        exp_offset_inset: int,
        exp_cur: tuple[int, int] | None,
        lbox=None,
    ) -> tuple[str | None, urwid.ListBox]:

        if lbox is None:
            lbox = urwid.ListBox(urwid.SimpleListWalker(body))
            lbox.body.set_focus(focus)
            lbox.shift_focus((4, 10), offset_inset)

        ret_key = lbox.keypress((4, 5), key)
        middle, top, bottom = lbox.calculate_visible((4, 5), focus=1)
        offset_inset, focus_widget, focus_pos, _ign, cursor = middle

        if cursor is not None:
            x, y = cursor
            y += offset_inset
            cursor = x, y

        exp = exp_focus, exp_offset_inset
        act = focus_pos, offset_inset
        self.assertEqual(exp, act)
        self.assertEqual(exp_cur, cursor)
        return ret_key, lbox


class V1ProtocolWalker(urwid.ListWalker):
    """ListWalker subclass without a ``__getitem__()``, to exercise the v1 contents protocol."""

    def __init__(self, widgets):
        self._widgets = widgets
        self.focus = 0

    def get_focus(self):
        if not self._widgets:
            return None, None
        return self._widgets[self.focus], self.focus

    def get_next(self, position):
        pos = position + 1
        if pos >= len(self._widgets):
            return None, None
        return self._widgets[pos], pos

    def get_prev(self, position):
        pos = position - 1
        if pos < 0:
            return None, None
        return self._widgets[pos], pos

    def set_focus(self, position):
        self.focus = position
        self._modified()


class CappedWrappingWalker(urwid.ListWalker):
    """Wrapping ListWalker without positions() that raises instead of letting a caller walk it forever."""

    def __init__(
        self,
        widgets: list[urwid.Widget],
        positions: list[object] | None = None,
        max_steps: int = 1000,
    ) -> None:
        """Wrap *widgets*, keyed by *positions* (indexes by default), allowing *max_steps* moves in total.

        Positions are looked up by identity, so they need not be hashable and are never compared here.
        """
        self._widgets: list[urwid.Widget] = widgets
        self._positions: list[object] = positions if positions is not None else list(range(len(widgets)))
        self._index: dict[int, int] = {id(pos): i for i, pos in enumerate(self._positions)}
        self._focus: int = 0
        self._steps_left: int = max_steps

    def _step(self, position: object, delta: int) -> tuple[urwid.Widget, object]:
        self._steps_left -= 1
        if self._steps_left < 0:
            raise AssertionError("ListBox walked the wrapping body without end")
        i = (self._index[id(position)] + delta) % len(self._widgets)
        return self._widgets[i], self._positions[i]

    def get_focus(self) -> tuple[urwid.Widget, object]:
        """Return the focus widget and its position."""
        return self._widgets[self._focus], self._positions[self._focus]

    def get_next(self, position: object) -> tuple[urwid.Widget, object]:
        """Return the widget after *position*, wrapping to the first."""
        return self._step(position, 1)

    def get_prev(self, position: object) -> tuple[urwid.Widget, object]:
        """Return the widget before *position*, wrapping to the last."""
        return self._step(position, -1)

    def set_focus(self, position: object) -> None:
        """Move the focus to *position*."""
        self._focus = self._index[id(position)]
        self._modified()


@dataclasses.dataclass
class UnhashablePosition:
    """Walker position that supports ``==`` only, as a non-frozen dataclass does."""

    index: int


def make_positions(count: int, kind: str) -> list[object]:
    """Return *count* walker positions of *kind*: ``hashable``, ``unhashable``, or ``mixed`` (hashable first)."""
    if kind == "hashable":
        return list(range(count))
    if kind == "unhashable":
        return [UnhashablePosition(i) for i in range(count)]
    return [UnhashablePosition(i) if i % 2 else i for i in range(count)]
