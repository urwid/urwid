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

"""Scrolling protocols, scroll action names and the error of :class:`Scrollable` and :class:`ScrollBar`."""

from __future__ import annotations

import typing

from ..widget import AbstractBoxWidget, AbstractWidget
from ..widget_decoration import WidgetError

if typing.TYPE_CHECKING:
    from collections.abc import Iterator

    from ..widget import AbstractFixedWidget, AbstractFlowWidget


WrappedScrollableWidget = typing.TypeVar("WrappedScrollableWidget", bound="AbstractBoxWidget")
WrappedScrollWidget = typing.TypeVar("WrappedScrollWidget", bound="AbstractFlowWidget | AbstractFixedWidget")


class ScrollableError(WidgetError):
    """Scrollable specific widget errors."""


# Scroll actions
SCROLL_LINE_UP = "line up"
SCROLL_LINE_DOWN = "line down"
SCROLL_PAGE_UP = "page up"
SCROLL_PAGE_DOWN = "page down"
SCROLL_TO_TOP = "to top"
SCROLL_TO_END = "to end"


@typing.runtime_checkable
class SupportsScroll(AbstractBoxWidget, typing.Protocol):
    """Scroll specific methods."""

    def get_scrollpos(self, size: tuple[int, int], focus: bool = False) -> int:
        """Return the index of the first visible row."""
        ...

    def rows_max(self, size: tuple[int, int] | None = None, focus: bool = False) -> int:
        """Return the total number of rows the widget can render."""
        ...


@typing.runtime_checkable
class SupportsRelativeScroll(AbstractBoxWidget, typing.Protocol):
    """Relative scroll-specific methods."""

    def require_relative_scroll(self, size: tuple[int, int], focus: bool = False) -> bool:
        """Return whether the widget should be scrolled using relative position rather than absolute rows."""
        ...

    def get_first_visible_pos(self, size: tuple[int, int], focus: bool = False) -> int:
        """Return the index of the first visible item."""
        ...

    def get_visible_amount(self, size: tuple[int, int], focus: bool = False) -> int:
        """Return the number of items currently visible."""
        ...


@typing.runtime_checkable
class SupportsHorizontalScroll(typing.Protocol):
    """Horizontal scroll specific methods.

    *size* is the size the scroll bar gives the widget: a flow size ``(maxcol,)`` or a box size ``(maxcol, maxrow)``.
    Each method answers from *size* and the current state of the widget alone,
    so the answer is correct before the first render and right after a resize.
    The three answers describe one picture: the viewport shows exactly the content columns
    from :meth:`get_hscrollpos` to :meth:`get_hscrollpos` plus the viewport width, in every cell of the viewport.

    A widget that can be scrolled from the bar also defines ``set_hscrollpos(size, position, focus=False)``.
    It limits *position* to the range of :meth:`get_hscrollpos`, may move it to a position it can show,
    and invalidates itself when the position changed.
    """

    def cols_max(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> int:
        """Return the content columns in total."""
        ...

    def hscroll_viewport(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> tuple[int, int]:
        """Return the screen column at which the scrolling part starts, and its width.

        A widget that scrolls its whole width returns ``(0, size[0])``.
        """
        ...

    def get_hscrollpos(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> int:
        """Return the first content column shown, from 0 to :meth:`cols_max` less the viewport width."""
        ...


def orig_iter(w: AbstractWidget) -> Iterator[AbstractWidget]:
    """Yield `w` and each of its `original_widget` ancestors, stopping at the first cycle."""
    visited = {w}
    yield w
    while (w := getattr(w, "original_widget", w)) not in visited:
        visited.add(w)
        yield w
