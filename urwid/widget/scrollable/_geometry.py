# Copyright (C) 2024 Urwid developers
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
# Copyright (C) 2017-2024 rndusr (https://github.com/rndusr)
# Re-licensed from gpl-3.0 with author permission.
# Permission comment link: https://github.com/markqvist/NomadNet/pull/46#issuecomment-1892712616

"""Thumb geometry of a :class:`ScrollBar`."""

from __future__ import annotations

import dataclasses
import math


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True)
class _ScrollbarLayout:
    """Geometry of a scrollbar rendered next to its wrapped widget.

    Produced by :meth:`ScrollBar._scrollbar_layout` and shared between rendering and mouse handling
    so the scrollbar hit-box and the thumb placement always stay in sync.
    """

    ow_size: tuple[int, int]
    sb_width: int
    pos: int
    posmax: int
    thumb_height: int
    top_height: int
    bottom_height: int
    relative: bool  # pos and posmax count items rather than rows
    markers: bool  # the first and the last row hold the end markers instead of the trough
    start_visible: bool  # the first row of the content is on screen
    end_visible: bool  # the last row of the content is on screen

    @property
    def trough_top(self) -> int:
        """Row at which the trough starts."""
        return int(self.markers)

    @property
    def trough_height(self) -> int:
        """Rows the thumb and the trough share."""
        return self.ow_size[1] - 2 * self.markers

    def marker_step(self, row: int) -> int:
        """Return -1 for the up marker row, 1 for the down marker row, and 0 for any other row."""
        if self.markers:
            if row == 0:
                return -1
            if row == self.ow_size[1] - 1:
                return 1
        return 0


def _thumb_top(pos: int, posmax: int, thumb_travel: int) -> int:
    """Return the trough rows above the thumb for scroll position *pos*."""
    top_weight = float(pos) / max(1, posmax)
    top_height = int(thumb_travel * top_weight)
    # Thumb may only touch top/bottom if the first/last row is visible
    if top_height == 0 and top_weight > 0:
        top_height = min(1, thumb_travel)
    return top_height


def _pos_at_thumb_top(row: int, posmax: int, thumb_travel: int) -> int:
    """Return the scroll position whose thumb is drawn nearest to *row*, inverting :func:`_thumb_top`."""
    if thumb_travel <= 0 or posmax <= 0:
        return 0
    exact = row * posmax / thumb_travel
    # _thumb_top truncates a float product, so the position drawn at row can be one above ceil(exact).
    candidates = [max(0, min(posmax, math.floor(exact) + step)) for step in (0, 1, 2)]
    return min(candidates, key=lambda pos: (abs(_thumb_top(pos, posmax, thumb_travel) - row), abs(pos - exact)))
