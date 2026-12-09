"""Arrangement of the rows and the horizontal view of :class:`Table`."""

# The layout, its rows and their table keep one set of bookkeeping between them through their protected members.
# pylint: disable=protected-access

from __future__ import annotations

import operator
import sys
import typing
import weakref
from typing import Literal

from .. import _overflow
from ..container import WidgetContainerMixin
from ..scrollable import SCROLLBAR_LEFT, ScrollBar
from ..widget import Widget
from ._common import _Arrangement

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable

    from ..attr_map import _AttrMapLike
    from ..listbox import ListBox
    from ..scrollable._horizontal_bar import _HorizontalLayout
    from ._layout import TableLayout
    from ._row import TableRow, _RowStore, _TableHeaderRow, _TableRows
    from ._scroll_bar import _TableScrollBar


# render is implemented by _TableInput
class _TableArrange(Widget, WidgetContainerMixin[int]):  # pylint: disable=abstract-method
    """The arrangement of the rows and the horizontal view of :class:`Table`."""

    _layout: TableLayout
    _rows: _RowStore
    _listbox: ListBox[int]
    _header: _TableHeaderRow | None
    _header_focused: bool
    _header_column: int | None
    _header_drop: int | None
    _footer: TableRow | None
    _footer_drop: int | None
    _row_attr: Callable[[int, typing.Any], _AttrMapLike | None] | None
    _max_rows: int | None
    _scrollbar: bool | None
    _select_navigation: bool
    _frozen_columns: int
    _scroll_offset: int
    _scroll_target: Hashable
    _bar: ScrollBar[ListBox[int]] | None
    _hbar: _TableScrollBar | None

    @staticmethod
    def _valid_overflow(overflow: Literal["hide", "scroll"]) -> Literal["hide", "scroll"]:
        """Return *overflow* unchanged.

        :raises ValueError: it is neither ``"hide"`` nor ``"scroll"``.
        """
        if overflow not in {"hide", "scroll"}:
            raise ValueError(f'overflow must be "hide" or "scroll", not {overflow!r}')
        return overflow

    @property
    def overflow(self) -> Literal["hide", "scroll"]:
        """What a width too narrow for the columns does.

        ``"hide"`` shrinks the columns and then hides some, see :meth:`TableLayout.widths`.
        ``"scroll"`` keeps their natural widths and scrolls them, see the class description.

        :raises ValueError: the value set is neither ``"hide"`` nor ``"scroll"``.
        """
        return self._overflow

    @overflow.setter
    def overflow(self, overflow: Literal["hide", "scroll"]) -> None:
        self._overflow = self._valid_overflow(overflow)
        self._scroll_offset = 0
        self._invalidate()

    def _invalidate(self) -> None:
        """Drop the cached canvases of the table, and of the view its horizontal scroll bar wraps.

        That view is rendered from the table, so its canvases, and the bar's built from them, go too.
        """
        if self._hbar is not None:
            self._hbar.view._invalidate()
        super()._invalidate()

    def _drawn_hbar(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool,
    ) -> tuple[_TableScrollBar, tuple[int] | tuple[int, int], _HorizontalLayout] | None:
        """Return the horizontal scroll bar, the size to give it and its layout there, or ``None`` when not drawn.

        The size ``()`` is taken as the flow size of the natural width.
        Each public method asks this once and passes the layout on, so the bar is laid out once per call.
        """
        if self._hbar is None or self._overflow != "scroll":
            return None
        bar_size = size or (self._natural_width(),)
        layout = self._hbar._layout(bar_size, focus)
        return (self._hbar, bar_size, layout) if layout.drawn else None

    def _header_target(self, arrangement: _Arrangement, markers: tuple[str, str] | None) -> int | None:
        """Return the header column the focus is shown on at *arrangement*, or ``None`` when it cannot be shown.

        *markers* are the overflow markers the columns are shown with, as for :meth:`_view`.

        It is the stored column when it is visible, otherwise the nearest visible column on its left on screen,
        or on its right when none is on the left.
        When none is stored, it is the first visible column, or the first one scrolled into view.
        """
        if not self._rows or not arrangement.header_rows:
            return None
        spans = self._layout._column_spans(arrangement.content)
        visible = list(spans)
        if not visible:
            return None
        stored = self._header_column
        if stored is None:
            first = 0
            if arrangement.visible < arrangement.content:
                # the offset as _scroll_view shows it, also when the columns changed since the last render
                marker = _overflow.marker_widths(markers, arrangement.visible)[0]
                first = min(self._scroll_offset, arrangement.content - (arrangement.visible - marker))
                # the frozen columns are always shown, the first of them leftmost
                first = 0 if arrangement.frozen else first
            return next(index for index, (start, width) in spans.items() if start + width > first)
        if stored in visible:
            return stored
        place = self._layout._display.index
        left = [index for index in visible if place(index) < place(stored)]
        return left[-1] if left else visible[0]

    def _end_header_focus(self) -> None:
        """Give the focus back to the rows when the header has it."""
        if self._header_focused:
            self._header_focused = False
            self._invalidate()

    def _natural_width(self) -> int:
        """Return the natural width of the columns, with the scrollbar column while the scrollbar is on."""
        bar = 0 if self._bar is None else self._bar.scrollbar_width
        return self._layout.natural_width() + bar

    def _rows_modified(self) -> None:
        """Register the rows a change added, release those it removed, and number the rows from the change on."""
        # connected for the rows the table keeps itself only
        rows = typing.cast("_TableRows", self._rows)
        first, removed, added = (0, (), ()) if (change := rows._change) is None else change
        # the removed rows are the first ones in order, so every other row moves up by as many
        top_removal = (
            first == 0 and bool(removed) and not added and all(row.index == i for i, row in enumerate(removed))
        )
        added_ids = {id(row) for row in added}
        removed_ids = {id(row) for row in removed}
        released = [row for row in removed if id(row) not in added_ids]
        for row in released:
            row._index = None
            row._rows = None
            row._w.select_navigation = False
        self._layout._release(released)
        rows_ref: weakref.ref[_RowStore] = weakref.ref(rows)
        for row in added:
            if id(row) not in removed_ids:
                row._rows = rows_ref
                row._w.select_navigation = self._select_navigation
                self._layout._adopt(row)
        if top_removal:
            rows._offset -= len(removed)
            renumbered = range(0)
        else:
            renumbered = range(first, len(rows))
        for index in renumbered:
            rows[index]._index = index - rows._offset
        if self._row_attr is not None:
            # a row_attr result can depend on the index, which changed for each row from the change on
            for index in range(first, len(rows)):
                rows[index]._invalidate()
        if not rows:
            self._header_focused = False
        self._invalidate()

    def _widths_changed(self) -> None:
        """Drop what was laid out with the old column widths."""
        self._listbox._invalidate()
        for edge in (self._header, self._footer):
            if edge is not None:
                edge._invalidate()
        self._invalidate()

    def _body_rows(self, maxcol: int, limit: int) -> int:
        """Return the rows of the body at *maxcol*, counting no further than one past *limit*."""
        total = 0
        for row, focus in self._rows._rows_for_height():
            total += row.rows((maxcol,), focus)
            if total > limit:
                break
        return total

    def _edge_rows(self, content: int, maxrow: int | None) -> tuple[int, int]:
        """Return the rows shown of the header and of the footer at *content* columns.

        A flow size, with *maxrow* ``None``, shows both whole.
        A box size drops them by their thresholds, then cuts what is left to *maxrow*.
        The header keeps its rows first, so the footer is cut first.
        """
        hrows = 0 if self._header is None else self._header.rows((content,))
        frows = 0 if self._footer is None else self._footer.rows((content,))
        if maxrow is None:
            return hrows, frows
        thresholds = [
            (threshold, part)
            for part, threshold in (("footer", self._footer_drop), ("header", self._header_drop))
            if threshold is not None
        ]
        # a stable sort keeps the footer ahead of the header on equal thresholds
        thresholds.sort(key=operator.itemgetter(0), reverse=True)
        for threshold, part in thresholds:
            body = maxrow - hrows - frows
            # every later threshold is smaller, so the body satisfies those as well
            if body >= threshold or self._body_rows(content, max(body, 0)) <= body:
                break
            if part == "header":
                hrows = 0
            else:
                frows = 0
        hrows = min(hrows, maxrow)
        return hrows, min(frows, maxrow - hrows)

    def _arrange(self, size: tuple[()] | tuple[int] | tuple[int, int]) -> _Arrangement:
        """Divide *size* between the header, the rows, the footer and the scrollbar.

        Columns that scroll are laid out at their natural width, which is then the *content* of the result.
        """
        screen = maxcol = size[0] if size else self._natural_width()
        bar_width = 0 if self._bar is None else self._bar.scrollbar_width
        maxrow = size[1] if len(size) == 2 else None
        # the narrowest the columns are laid out at
        natural = self._layout.natural_width() if self._overflow == "scroll" else 0

        if maxrow is not None:
            limit: int | None = maxrow - sum(self._edge_rows(max(maxcol, natural), maxrow))
        else:
            limit = self._max_rows

        if self._bar is None:
            bar = False
        elif self._scrollbar:
            bar = True
        else:
            # measured at the full width: rows that fit there need no bar, even where the bar's columns would wrap them
            content = max(maxcol, natural)
            bar = limit is not None and self._body_rows(content, limit) > limit

        visible = max(maxcol - bar_width, 0) if bar else maxcol
        content = max(visible, natural)
        maxcol += content - visible
        hrows, frows = self._edge_rows(content, maxrow)
        if maxrow is not None:
            body_rows: int | None = maxrow - hrows - frows
        elif self._max_rows is not None:
            body_rows = min(self._body_rows(content, self._max_rows), self._max_rows)
        else:
            body_rows = None
        frozen = self._frozen_width(content, visible)
        return _Arrangement(maxcol, content, hrows, frows, body_rows, bar, screen, visible, frozen)

    def _frozen_width(self, content: int, visible: int) -> int:
        """Return the columns kept in place at the left of *content* columns shown in *visible* columns.

        They reach the start of the first column that scrolls, so the divider before it stays in place too.
        It is 0 while the columns fit, while the frozen columns are every shown column,
        and while they leave no screen column to the others.
        """
        if not self._frozen_columns or visible >= content:
            return 0
        starts = [start for start, _width in self._layout._column_spans(content).values()]
        if len(starts) <= self._frozen_columns:
            return 0
        frozen = starts[self._frozen_columns]
        return frozen if frozen < visible else 0

    def _body_widget_size(
        self,
        maxcol: int,
        body_rows: int | None,
        bar: bool,
    ) -> tuple[ListBox[int] | ScrollBar[ListBox[int]], tuple[int] | tuple[int, int]]:
        """Return the widget that draws the body and the size to give it."""
        widget: ListBox[int] | ScrollBar[ListBox[int]] = self._listbox
        if bar and self._bar is not None:
            widget = self._bar
        if body_rows is None:
            return widget, (maxcol,)
        return widget, (maxcol, body_rows)

    def _content_rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the header, body and footer rows, at most :attr:`max_rows` of body."""
        arrangement = self._arrange(size)
        if (body_rows := arrangement.body_rows) is None:
            body_rows = self._body_rows(arrangement.content, sys.maxsize)
        return arrangement.header_rows + body_rows + arrangement.footer_rows

    def _scrollbar_lead(self, arrangement: _Arrangement) -> int:
        """Return the screen columns of a scrollbar drawn on the left of the columns, 0 without one."""
        if arrangement.bar and self._bar is not None and self._bar.scrollbar_side == SCROLLBAR_LEFT:
            return arrangement.maxcol - arrangement.content
        return 0

    def _view(
        self,
        arrangement: _Arrangement,
        markers: tuple[str, str] | None,
    ) -> tuple[_overflow.View | None, Hashable]:
        """Return the part of the columns shown at *arrangement*, and the name of what it keeps in view.

        It changes nothing; :meth:`_scroll_view` stores what it returns.
        The view is ``None`` when the columns do not scroll.
        *markers* are the overflow markers drawn at the edges, or ``None`` for a view without them.
        A selectable focused cell, or the focused header label, is scrolled into view when it differs from the one
        stored, and no target is stored after the columns fitted.
        A label or cell wider than the view is shown from its first column.
        The view counts in columns of the content, and starts after the frozen columns, which are always shown.
        """
        total, maxcol, frozen = arrangement.content, arrangement.visible, arrangement.frozen
        if maxcol >= total:
            return None, None
        widths = _overflow.marker_widths(markers, maxcol - frozen)
        middle = maxcol - frozen - sum(widths)

        def view_at(offset: int) -> _overflow.View:
            # the columns right of the frozen ones are the strip that scrolls
            strip = _overflow.edge_view(
                total - frozen,
                maxcol - frozen,
                widths,
                offset - frozen,
                at_left=offset <= frozen,
                at_right=offset >= total - (maxcol - widths[0]) + frozen,
            )
            return _overflow.View(strip.offset + frozen, strip.left + frozen, strip.width)

        view = view_at(self._scroll_offset)
        target, span = self._scroll_focus(arrangement, markers)
        # a frozen cell or label is always shown, so it scrolls nothing into view
        if target is not None and target != self._scroll_target and span[0] >= frozen:
            start, width = span
            if start < view.offset or width > view.width:
                view = view_at(start)
            elif start + width > view.offset + view.width:
                view = view_at(start + width - middle)
                if view.offset > start:
                    view = view_at(start)
        return view, target

    def _scroll_view(self, arrangement: _Arrangement, markers: tuple[str, str] | None) -> _overflow.View | None:
        """Return the view of :meth:`_view`, and store its offset and its target as shown."""
        view, target = self._view(arrangement, markers)
        # while the columns fit nothing is kept, so the focused cell is scrolled into view once they scroll again
        self._scroll_offset = 0 if view is None else view.offset
        self._scroll_target = target
        return view

    def _scroll_focus(
        self,
        arrangement: _Arrangement,
        markers: tuple[str, str] | None,
    ) -> tuple[Hashable, tuple[int, int]]:
        """Return a name for what the columns keep in view, and its first column and width.

        It is the focused header label, or else the focused cell of the focused row when that cell is selectable.
        The name is ``None``, with ``(0, 0)``, when there is nothing to keep in view.
        """
        spans = self._layout._column_spans(arrangement.content)
        if self._header_focused and (column := self._header_target(arrangement, markers)) is not None:
            return ("header", column), spans[column]
        row, position = self._rows._focus_row()
        if row is None:
            return None, (0, 0)
        cells = row._w
        if cells._span:
            return None, (0, 0)
        cells._sync()
        if cells.focus is None or not cells.focus.selectable():
            return None, (0, 0)
        column = cells._display[cells.focus_position]
        if column not in spans:
            return None, (0, 0)
        return (position, column), spans[column]

    def _scroll_by(self, arrangement: _Arrangement, view: _overflow.View, step: Literal[-1, 1]) -> bool:
        """Scroll the columns of *view* by a column towards *step*, by *view* width at most.

        :returns: whether the columns scrolled; they do not at the end of the columns.
        """
        starts = [start for start, _width in self._layout._column_spans(arrangement.content).values()]
        if step > 0:
            end = view.offset + view.width
            if end >= arrangement.content:
                return False
            offset = min(next((start for start in starts if start > view.offset), end), end)
        else:
            if view.offset <= arrangement.frozen:
                return False
            offset = max(max((start for start in starts if start < view.offset), default=0), view.offset - view.width)
        self._scroll_offset = offset
        self._invalidate()
        return True

    def _screen_col(self, arrangement: _Arrangement, view: _overflow.View, col: int) -> int | None:
        """Return the screen column of the laid out column *col* of the columns, or ``None`` when *view* hides it."""
        lead = self._scrollbar_lead(arrangement)
        if 0 <= col - lead < arrangement.frozen:
            return col
        place = col - lead - view.offset
        return lead + view.left + place if 0 <= place < view.width else None

    def _header_cursor(self, arrangement: _Arrangement, column: int) -> tuple[int, int]:
        """Return the cursor on the first screen column of the label of the visible *column*."""
        start = self._layout._column_spans(arrangement.content)[column][0]
        if arrangement.bar and self._bar is not None and self._bar.scrollbar_side == SCROLLBAR_LEFT:
            start += arrangement.maxcol - arrangement.content
        return start, 0

    def _body_call_size(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
    ) -> tuple[ListBox[int] | ScrollBar[ListBox[int]], tuple[int] | tuple[int, int], _Arrangement] | None:
        """Return the body widget, its size and the arrangement of *size*, or ``None`` when no row is shown."""
        if not self._rows:
            return None
        arrangement = self._arrange(size)
        if arrangement.body_rows == 0:
            return None
        widget, body_size = self._body_widget_size(arrangement.maxcol, arrangement.body_rows, arrangement.bar)
        return widget, body_size, arrangement
