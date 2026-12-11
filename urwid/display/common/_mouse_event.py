# Urwid common display code
#    Copyright (C) 2004-2011  Ian Ward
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

"""A mouse event that also carries where in its cell the pointer was."""

from __future__ import annotations

import typing


# No __slots__: a subtype of tuple cannot add slots, so the offset is kept in the instance dictionary.
class PixelMouseEvent(tuple[str, int, int, int]):  # noqa: SLOT001
    """A mouse event with the position of the pointer inside its cell, in pixels.

    It is the 4-tuple ``(event, button, col, row)`` of every mouse event, so it unpacks and compares as one.
    ``pixel_offset`` is ``(x, y)``: the pixels from the left and from the top edge of the cell.

    >>> event = PixelMouseEvent("mouse press", 1, 3, 2, pixel_offset=(4, 7))
    >>> event == ("mouse press", 1, 3, 2), event.pixel_offset
    (True, (4, 7))
    """

    pixel_offset: tuple[int, int]

    def __new__(cls, event: str, button: int, col: int, row: int, *, pixel_offset: tuple[int, int]) -> typing.Self:
        self = super().__new__(cls, (event, button, col, row))
        self.pixel_offset = pixel_offset
        return self

    def __getnewargs_ex__(self) -> tuple[tuple[str, int, int, int], dict[str, tuple[int, int]]]:
        """Return the arguments that build this event again, for :mod:`copy` and :mod:`pickle`."""
        event, button, col, row = self
        return (event, button, col, row), {"pixel_offset": self.pixel_offset}

    def __repr__(self) -> str:
        event, button, col, row = self
        return f"{self.__class__.__name__}({event!r}, {button!r}, {col!r}, {row!r}, pixel_offset={self.pixel_offset!r})"
