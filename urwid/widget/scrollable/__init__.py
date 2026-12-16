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

"""Scrollable, ScrollBar and HorizontalScrollBar: decorations that scroll a widget and show where it is scrolled."""

from __future__ import annotations

from urwid.util import _WHEEL_BUTTONS as _WHEEL_BUTTONS

from ._geometry import _ScrollbarLayout as _ScrollbarLayout
from ._horizontal_bar import HorizontalScrollBar
from ._listbox import _listbox_ends_visible as _listbox_ends_visible
from ._listbox import _scroll_listbox_to as _scroll_listbox_to
from ._listbox import _scrolls_by_scrollpos as _scrolls_by_scrollpos
from ._options import _SCROLLBAR_OPTIONS as _SCROLLBAR_OPTIONS
from ._options import SCROLLBAR_LEFT as SCROLLBAR_LEFT
from ._options import SCROLLBAR_RIGHT as SCROLLBAR_RIGHT
from ._options import _both_scrollbar_arguments as _both_scrollbar_arguments
from ._options import _BothScrollBarOptions as _BothScrollBarOptions
from ._options import _scrollbar_arguments as _scrollbar_arguments
from ._options import _ScrollBarOptions as _ScrollBarOptions
from ._protocol import SCROLL_LINE_DOWN as SCROLL_LINE_DOWN
from ._protocol import SCROLL_LINE_UP as SCROLL_LINE_UP
from ._protocol import SCROLL_PAGE_DOWN as SCROLL_PAGE_DOWN
from ._protocol import SCROLL_PAGE_UP as SCROLL_PAGE_UP
from ._protocol import SCROLL_TO_END as SCROLL_TO_END
from ._protocol import SCROLL_TO_TOP as SCROLL_TO_TOP
from ._protocol import ScrollableError, SupportsHorizontalScroll, SupportsRelativeScroll, SupportsScroll
from ._protocol import WrappedScrollableWidget as WrappedScrollableWidget
from ._protocol import WrappedScrollWidget as WrappedScrollWidget
from ._protocol import orig_iter as orig_iter
from ._scroll_bar import ScrollBar
from ._scrollable import Scrollable
from ._symbols import HorizontalScrollbarSymbols, ScrollbarSymbols

__all__ = (
    "HorizontalScrollBar",
    "HorizontalScrollbarSymbols",
    "ScrollBar",
    "Scrollable",
    "ScrollableError",
    "ScrollbarSymbols",
    "SupportsHorizontalScroll",
    "SupportsRelativeScroll",
    "SupportsScroll",
)
