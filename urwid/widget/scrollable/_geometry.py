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
    The track is the part of the bar the thumb moves in.
    It is all of the bar column except the end marker cells and the blank corner cell, when they are drawn.
    """

    ow_size: tuple[int, int]
    sb_width: int
    pos: int
    posmax: int
    track_length: int  # cells the thumb and the trough share
    thumb_offset: int  # trough cells of the track before the thumb
    thumb_length: int
    relative: bool  # pos and posmax count items rather than rows
    markers: bool  # the cells before and after the track hold the end markers
    start_visible: bool  # the start of the content is on screen
    end_visible: bool  # the end of the content is on screen
    corner_row: int | None  # row of the blank cell beside a horizontal scroll bar row, None without that row

    @property
    def cell_offset(self) -> int:
        """Rows of the bar column above its first cell.

        It is 1 below a blank corner at the top, and 0 otherwise.
        """
        return int(self.corner_row == 0)

    @property
    def track_start(self) -> int:
        """Cell of the bar at which the track starts, after the start marker."""
        return int(self.markers)

    @property
    def thumb_travel(self) -> int:
        """Track cells the thumb does not cover, which are the cells it can move by."""
        return self.track_length - self.thumb_length

    def marker_step(self, cell: int) -> int:
        """Return -1 for the start marker cell, 1 for the end marker cell, and 0 for any other cell of the bar."""
        if self.markers:
            if cell == self.track_start - 1:
                return -1
            if cell == self.track_start + self.track_length:
                return 1
        return 0


def _thumb_extent(share: float, pos: int, posmax: int, track_length: int, *, reserve: int = 0) -> tuple[int, int]:
    """Return the offset and the length of the thumb in a track of *track_length* cells.

    The thumb length is *share*, the visible part of the content, of the track, and at least 1 cell of a track
    that has any.
    *reserve* track cells are kept free for the thumb to move in, unless that would leave the thumb no cell.

    :returns: the trough cells before the thumb, and the thumb cells.
    """
    length = min(track_length, max(1, round(share * track_length)))
    length = max(min(1, track_length), min(length, track_length - reserve))
    return _thumb_offset(pos, posmax, track_length - length), length


def _thumb_offset(pos: int, posmax: int, thumb_travel: int) -> int:
    """Return the trough cells before the thumb for scroll position *pos*."""
    weight = float(pos) / max(1, posmax)
    offset = int(thumb_travel * weight)
    # The thumb may only touch an end of the track if that end of the content is visible.
    if offset == 0 and weight > 0:
        offset = min(1, thumb_travel)
    return offset


def _pos_at_thumb_offset(cell: int, posmax: int, thumb_travel: int) -> int:
    """Return the scroll position whose thumb is drawn nearest to *cell*, inverting :func:`_thumb_offset`."""
    if thumb_travel <= 0 or posmax <= 0:
        return 0
    exact = cell * posmax / thumb_travel
    # _thumb_offset truncates a float product, so the position drawn at cell can be one above ceil(exact).
    candidates = [max(0, min(posmax, math.floor(exact) + step)) for step in (0, 1, 2)]
    return min(
        candidates,
        key=lambda pos: (abs(_thumb_offset(pos, posmax, thumb_travel) - cell), abs(pos - exact)),
    )
