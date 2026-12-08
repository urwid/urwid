# Urwid listbox class
#    Copyright (C) 2004-2012  Ian Ward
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


"""Errors, layout records and helpers shared by the layers of :class:`ListBox`."""

from __future__ import annotations

import typing
from collections.abc import Container, Iterable

if typing.TYPE_CHECKING:
    from typing import Literal, Self

    from ..list_walker import ListWalker
    from ..widget import AbstractFlowWidget


class ListBoxError(Exception):
    """ListBox related errors."""


def _snap_offset_inset(
    offset_inset: int,
    target_rows: int,
    maxrow: int,
    coming_from: Literal["above", "below"] | None,
    snap_rows: int,
) -> int:
    """Snap a selectable target into view without changing its cursor."""
    align_top = 0
    align_bottom = maxrow - target_rows
    if coming_from == "above" and offset_inset > align_bottom:
        if snap_rows >= offset_inset - align_bottom:
            offset_inset = align_bottom
        elif snap_rows >= offset_inset - align_top:
            offset_inset = align_top
        else:
            offset_inset -= snap_rows
    if coming_from == "below" and offset_inset < align_top:
        if snap_rows >= align_top - offset_inset:
            offset_inset = align_top
        elif snap_rows >= align_bottom - offset_inset:
            offset_inset = align_bottom
        else:
            offset_inset += snap_rows
    return offset_inset


def _body_widget_at(body: ListWalker[typing.Any, typing.Any], position: typing.Any) -> typing.Any:
    """Return the widget of *body* at *position* without moving the body's focus.

    It steps from a neighbour back to *position* with ``get_prev()`` and ``get_next()``.
    A body that has no ``__getitem__`` supports that too.
    A position with no neighbour on either side is checked against the body's focus, which is where the only
    position of a one-item body is.

    :returns: the widget, or ``None`` when *position* is not in the body.
    """
    try:
        prev_widget, prev_pos = body.get_prev(position)
        if prev_widget is not None:
            widget, pos = body.get_next(prev_pos)
        else:
            next_widget, next_pos = body.get_next(position)
            if next_widget is None:
                widget, pos = body.get_focus()
            else:
                widget, pos = body.get_prev(next_pos)
    except (IndexError, KeyError, ValueError):
        # A body may reject a position it no longer holds instead of reporting no neighbour.
        return None
    return widget if pos == position else None


def _pref_col_of(widget: AbstractFlowWidget, maxcol: int) -> int | str | None:
    """Return the preferred cursor column of *widget*, or ``None`` when it has none."""
    pref_col = None
    if hasattr(widget, "get_pref_col"):
        pref_col = widget.get_pref_col((maxcol,))
    if pref_col is None and hasattr(widget, "get_cursor_coords"):
        coords = widget.get_cursor_coords((maxcol,))
        if isinstance(coords, tuple):
            pref_col, _y = coords
    return pref_col


class VisibleInfoMiddle(typing.NamedTuple):
    """Named tuple for ListBox internals."""

    offset: int
    focus_widget: AbstractFlowWidget
    focus_pos: typing.Any
    focus_rows: int
    cursor: tuple[int, int] | None


class VisibleInfoFillItem(typing.NamedTuple):
    """Named tuple for ListBox internals."""

    widget: AbstractFlowWidget
    position: typing.Any
    rows: int


class VisibleInfoTopBottom(typing.NamedTuple):
    """Named tuple for ListBox internals."""

    trim: int
    fill: list[VisibleInfoFillItem]

    @classmethod
    def from_raw_data(
        cls,
        trim: int,
        fill: Iterable[tuple[AbstractFlowWidget, typing.Any, int]],
    ) -> Self:
        """Construct from not typed data.

        Useful for overridden cases.
        """
        return cls(trim=trim, fill=[VisibleInfoFillItem(*item) for item in fill])  # pragma: no cover


class VisibleInfo(typing.NamedTuple):
    """Named tuple for ListBox internals."""

    middle: VisibleInfoMiddle
    top: VisibleInfoTopBottom
    bottom: VisibleInfoTopBottom

    @classmethod
    def from_raw_data(
        cls,
        middle: tuple[int, AbstractFlowWidget, typing.Any, int, tuple[int, int] | None],
        top: tuple[int, Iterable[tuple[AbstractFlowWidget, typing.Any, int]]],
        bottom: tuple[int, Iterable[tuple[AbstractFlowWidget, typing.Any, int]]],
    ) -> Self:
        """Construct from not typed data.

        Useful for overridden cases.
        """
        return cls(  # pragma: no cover
            middle=VisibleInfoMiddle(*middle),
            top=VisibleInfoTopBottom.from_raw_data(*top),
            bottom=VisibleInfoTopBottom.from_raw_data(*bottom),
        )


class _SeenPositions(Container[typing.Any]):
    """Collection of walker positions already visited, for loops that must stop on a repeat.

    Positions are opaque objects that only promise ``==``.
    Hashable positions are kept in a set, so a lookup does not grow with the number visited.
    Once a position cannot be hashed, all of them move to a list and are compared with ``==``.
    """

    __slots__ = ("_hashed", "_listed")

    def __init__(self) -> None:
        """Create an empty collection."""
        self._hashed: set[object] = set()
        self._listed: list[object] | None = None

    def __contains__(self, position: object) -> bool:
        """Return whether a position equal to *position* was added."""
        if self._listed is not None:
            return position in self._listed
        try:
            return position in self._hashed
        except TypeError:
            return position in list(self._hashed)

    def add(self, position: object) -> None:
        """Add *position*."""
        if self._listed is None:
            try:
                self._hashed.add(position)
            except TypeError:
                self._listed = list(self._hashed)
            else:
                return
        self._listed.append(position)
