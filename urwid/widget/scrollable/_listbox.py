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

"""How a :class:`ScrollBar` reads and scrolls a :class:`ListBox`."""

from __future__ import annotations

import typing

from ..listbox import ListBox

if typing.TYPE_CHECKING:
    from ._geometry import _ScrollbarLayout
    from ._protocol import SupportsScroll


def _scrolls_by_scrollpos(widget: SupportsScroll | None) -> bool:
    """Return whether the scrollbar scrolls *widget* through its `set_scrollpos`.

    :meth:`ListBox.set_scrollpos` is left out, so the scrollbar keeps scrolling a :class:`ListBox` by its focus.
    A subclass that defines its own `set_scrollpos` is scrolled through it.
    """
    return (
        hasattr(widget, "set_scrollpos") and getattr(type(widget), "set_scrollpos", None) is not ListBox.set_scrollpos
    )


def _listbox_ends_visible(listbox: ListBox[typing.Any], size: tuple[int, int], focus: bool) -> tuple[bool, bool]:
    """Return whether the first and the last row of *listbox* content are on screen at *size*.

    An end is on screen when the outermost visible item on that side is not cut off
    and every item beyond it renders no rows, since :meth:`ListBox.calculate_visible` leaves such items out.
    """
    middle, top, bottom = listbox.calculate_visible(size, focus)
    if middle is None or top is None or bottom is None:
        return True, True  # empty body

    body = listbox.body
    maxcol = size[0]

    def only_empty_beyond(position: typing.Any, forward: bool) -> bool:
        while True:
            widget, position = body.get_next(position) if forward else body.get_prev(position)
            if widget is None:
                return True
            if widget.rows((maxcol,)) > 0:
                return False

    first_pos = top.fill[-1].position if top.fill else middle.focus_pos
    last_pos = bottom.fill[-1].position if bottom.fill else middle.focus_pos
    return (
        top.trim == 0 and only_empty_beyond(first_pos, forward=False),
        bottom.trim == 0 and only_empty_beyond(last_pos, forward=True),
    )


def _scroll_listbox_to(listbox: ListBox[typing.Any], layout: _ScrollbarLayout, newpos: int, focus: bool) -> None:
    """Scroll *listbox* so *newpos*, in the units of *layout*, is at its top.

    A ListBox view always contains its focus, so the focus moves to the widget that ends up at the top.
    When the layout counts widgets, a body with ``position_at_index()`` gives the position of the widget at *newpos*.
    Any other body is walked from the top of the view, one position per widget.
    """
    if newpos == layout.pos:
        return  # the view stays, so the focus it already contains stays too

    middle, top, _bottom = listbox.calculate_visible(layout.ow_size, focus)
    if middle is None or top is None:
        return  # empty body

    if top.fill:
        widget, position = top.fill[-1].widget, top.fill[-1].position
    else:
        widget, position = middle.focus_widget, middle.focus_pos

    body = listbox.body
    maxcol = layout.ow_size[0]

    if layout.relative:
        position_at_index = getattr(body, "position_at_index", None)
        target = None if position_at_index is None else position_at_index(newpos)
        if target is not None:
            listbox.change_focus(layout.ow_size, target, 0)
            return
        step = newpos - layout.pos
        while step:
            candidate, candidate_pos = body.get_next(position) if step > 0 else body.get_prev(position)
            if candidate is None:
                break
            position = candidate_pos
            step += -1 if step > 0 else 1
        listbox.change_focus(layout.ow_size, position, 0)
        return

    # Find the widget that holds row newpos, starting from the row at which the top widget begins.
    start = layout.pos - top.trim
    rows = widget.rows((maxcol,))
    while start + rows <= newpos:
        candidate, candidate_pos = body.get_next(position)
        if candidate is None:
            break
        start += rows
        widget, position, rows = candidate, candidate_pos, candidate.rows((maxcol,))
    while start > newpos:
        candidate, candidate_pos = body.get_prev(position)
        if candidate is None:
            break
        widget, position, rows = candidate, candidate_pos, candidate.rows((maxcol,))
        start -= rows
    listbox.change_focus(layout.ow_size, position, min(0, start - newpos))
