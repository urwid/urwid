# Copyright (C) 2026 Urwid developers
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


"""The part of a wide strip shown in fewer screen columns, between overflow markers.

:class:`~urwid.Tabs` shows its label row this way, and :class:`~urwid.Table` its columns with ``overflow="scroll"``.
A marker is drawn at an edge only while some of the strip is hidden past that edge.
"""

from __future__ import annotations

import typing

from urwid.canvas import CanvasCombine, CompositeCanvas

from .constants import WrapMode
from .text import Text

if typing.TYPE_CHECKING:
    from collections.abc import Hashable

    from urwid.canvas import Canvas


class View(typing.NamedTuple):
    """The part of the strip shown.

    The screen columns left and right of it hold the overflow markers.
    """

    offset: int  # first strip column shown
    left: int  # screen column it is shown at, after a left marker
    width: int  # strip columns shown


def valid_markers(markers: tuple[str, str] | None) -> tuple[str, str] | None:
    """Return *markers* as a tuple, or ``None``.

    :raises ValueError: it is not ``None`` or a pair of one-line strings.
    """
    if markers is None:
        return None
    pair = tuple(markers) if isinstance(markers, (tuple, list)) else ()
    # a marker shares its row with the strip
    if len(pair) != 2 or not all(isinstance(marker, str) and "\n" not in marker for marker in pair):
        raise ValueError(f"overflow_markers must be None or a pair of one-line strings, not {markers!r}")
    return pair[0], pair[1]


def marker_widths(markers: tuple[str, str] | None, maxcol: int) -> tuple[int, int]:
    """Return the screen columns of the left and the right marker in *maxcol* columns.

    Both are 0 when the two markers would leave no column for the strip.
    """
    left, right = (Text(marker).pack(())[0] for marker in markers or ("", ""))
    if left + right >= maxcol:
        return 0, 0
    return left, right


def edge_view(
    total: int,
    maxcol: int,
    widths: tuple[int, int],
    offset: int,
    *,
    at_left: bool,
    at_right: bool,
) -> View:
    """Return the view of a strip *total* columns wide in *maxcol* columns, from strip column *offset*.

    An edge with nothing hidden past it, *at_left* or *at_right*, gives its marker columns to the strip,
    and the view then reaches that end of the strip.
    *widths* are the marker widths of :func:`marker_widths`.
    """
    marker_left, marker_right = widths
    if at_left:
        return View(0, 0, maxcol - marker_right)
    if at_right:
        width = maxcol - marker_left
        return View(total - width, marker_left, width)
    return View(offset, marker_left, maxcol - marker_left - marker_right)


def render_marker(marker: str, rows: int, attr_map: dict[Hashable, Hashable] | None) -> Canvas:
    """Render *marker* on each of *rows* rows, with *attr_map* applied."""
    canvas = CompositeCanvas(Text(marker, wrap=WrapMode.CLIP).render(()))
    if attr_map is not None:
        canvas.fill_attr_apply(attr_map)
    if rows == 1:
        return canvas
    # one canvas stacked, as ScrollBar stacks its trough rows
    return CanvasCombine([(canvas, None, False)] * rows)
