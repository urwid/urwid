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

"""The horizontal scroll bar a :class:`Table` builds for its scrolling columns, and the view it wraps."""

from __future__ import annotations

import typing
import weakref

from ..constants import Sizing
from ..scrollable import HorizontalScrollBar
from ..widget import Widget

if typing.TYPE_CHECKING:
    from urwid import Canvas

    from ._table import Table


class _TableColumnsView(Widget):
    """A table drawn without its overflow markers, for the horizontal scroll bar the table builds.

    The table owns the bar, which owns this view, so the view holds the table weakly.
    Every method calls the private path of the table with the markers off: the view always means "the bar is drawn".
    """

    _sizing = frozenset((Sizing.BOX, Sizing.FLOW))

    def __init__(self, table: Table) -> None:
        super().__init__()
        self._table_ref = weakref.ref(table)

    @property
    def table(self) -> Table:
        """The table this view draws.

        :raises ReferenceError: the table was freed, which leaves nothing that can reach this view.
        """
        if (table := self._table_ref()) is None:
            raise ReferenceError("the table of this view was freed")
        return table

    def selectable(self) -> bool:
        """Return whether the table is selectable."""
        return self.table.selectable()

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the rows of the table, without a bar row."""
        return self.table._content_rows(size, focus)  # pylint: disable=protected-access

    def render(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> Canvas:  # type: ignore[override]
        """Render the table without overflow markers."""
        return self.table._render(size, focus, None)  # pylint: disable=protected-access

    def keypress(self, size: tuple[int] | tuple[int, int], key: str) -> str | None:  # type: ignore[override]
        """Pass the key to the table, with its columns shown without overflow markers."""
        return self.table._keypress(size, key, None)  # pylint: disable=protected-access

    def mouse_event(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Pass the mouse event to the table, with its columns shown without overflow markers."""
        return self.table._mouse_event(size, event, button, col, row, focus, None)  # pylint: disable=protected-access

    def get_cursor_coords(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        """Return the cursor of the table, with its columns shown without overflow markers."""
        return self.table._cursor_coords(size, None)  # pylint: disable=protected-access

    def cols_max(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> int:
        """Return the columns of the table content that scroll."""
        return self.table._cols_max(size)  # pylint: disable=protected-access

    def hscroll_viewport(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> tuple[int, int]:
        """Return the screen column at which the scrolling columns start, and their width on screen."""
        return self.table._hscroll_viewport(size)  # pylint: disable=protected-access

    def get_hscrollpos(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> int:
        """Return the first scrolling column shown, counted from the first column that scrolls."""
        return self.table._get_hscrollpos(size)  # pylint: disable=protected-access

    def set_hscrollpos(self, size: tuple[int] | tuple[int, int], position: int, focus: bool = False) -> None:
        """Scroll the table columns to the stop nearest to *position*."""
        self.table._set_hscrollpos(size, position)  # pylint: disable=protected-access


class _TableScrollBar(HorizontalScrollBar[_TableColumnsView]):
    """The horizontal scroll bar of a table, drawn only while the table keeps a row of body beside it."""

    def __init__(
        self,
        table: Table,
        *,
        visible: bool | None,
        **options: typing.Any,
    ) -> None:
        super().__init__(_TableColumnsView(table), visible=visible, **options)

    def _bar_allowed(self, ow_size: tuple[int] | tuple[int, int], focus: bool) -> bool:
        """Return whether the table keeps a row of body at *ow_size*, which a flow size always does."""
        if len(ow_size) == 1:
            return True
        return bool(self._original_widget.table._arrange(ow_size).body_rows)  # pylint: disable=protected-access

    @property
    def view(self) -> _TableColumnsView:
        """The table view the bar wraps."""
        return self._original_widget
