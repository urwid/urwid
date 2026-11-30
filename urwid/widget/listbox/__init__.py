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


"""ListBox: a scrolling box container of widgets supplied by a list walker."""

from __future__ import annotations

from ..deque_walker import SimpleDequeWalker, SimpleFocusDequeWalker
from ..list_walker import ListWalker, ListWalkerError, SimpleFocusListWalker, SimpleListWalker
from ._common import ListBoxError, VisibleInfo, VisibleInfoFillItem, VisibleInfoMiddle, VisibleInfoTopBottom
from ._common import _pref_col_of as _pref_col_of
from ._common import _SeenPositions as _SeenPositions
from ._common import _snap_offset_inset as _snap_offset_inset
from ._listbox import _K as _K
from ._listbox import ListBox
from ._listbox import _ListBoxContents as _ListBoxContents

__all__ = (
    "ListBox",
    "ListBoxError",
    "ListWalker",
    "ListWalkerError",
    "SimpleDequeWalker",
    "SimpleFocusDequeWalker",
    "SimpleFocusListWalker",
    "SimpleListWalker",
    "VisibleInfo",
    "VisibleInfoFillItem",
    "VisibleInfoMiddle",
    "VisibleInfoTopBottom",
)
