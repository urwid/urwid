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


"""Layout of the view around the focus, and focus changes, of :class:`ListBox`."""

from __future__ import annotations

import typing
from collections.abc import Iterable, Sized
from contextlib import suppress

from urwid import _deprecation, signals

from ..constants import VAlign, WHSettings, normalize_valign
from ..container import (
    SelectNavigationMixin,
    _UnfocusedFocusAttrMixin,
)
from ..filler import calculate_top_bottom_filler
from ..list_walker import (
    EstimatedSized,
    ListWalker,
    ScrollSupportingBody,
    SimpleListWalker,
)
from ..widget import Widget, nocache_widget_render_instance
from ._common import (
    ListBoxError,
    VisibleInfo,
    VisibleInfoFillItem,
    VisibleInfoMiddle,
    VisibleInfoTopBottom,
    _pref_col_of,
    _SeenPositions,
    _snap_offset_inset,
)

if typing.TYPE_CHECKING:
    from collections.abc import Iterator
    from typing import Literal

    from ..widget import AbstractFlowWidget, AbstractWidget

    _K = typing.TypeVar("_K")
else:
    _K = typing.TypeVar("_K")


# render is implemented by _ListBoxScroll, the selection hooks of SelectNavigationMixin by _ListBoxKeys
class _ListBoxFocus(Widget, SelectNavigationMixin[_K], _UnfocusedFocusAttrMixin):  # pylint: disable=abstract-method
    """The view laid out around the focus, and the focus changes of :class:`ListBox`."""

    _body: ListWalker[typing.Any, AbstractFlowWidget]
    offset_rows: int
    inset_fraction: tuple[int, int]
    pref_col: int | str
    set_focus_pending: (
        Literal["first selectable"] | tuple[Literal["above", "below"] | None, AbstractWidget, typing.Any] | None
    )
    set_focus_valign_pending: tuple[VAlign | Literal[WHSettings.RELATIVE], int | None] | None
    _rows_max_cached: int

    def _invalidate(self) -> None:
        """Drop the cached canvases and the cached :meth:`rows_max` result."""
        self._rows_max_cached = 0
        super()._invalidate()

    @property
    def body(self) -> ListWalker[_K, AbstractFlowWidget]:
        """A ListWalker subclass such as :class:`SimpleFocusListWalker` that contains widgets.

        The widgets are to be displayed inside the list box.

        .. deprecated:: 4.0.2
            Assigning a body that is not a :class:`ListWalker` but has a ``get_focus`` method is deprecated.
            Support will be removed in version 7.0.
        """
        return typing.cast("ListWalker[_K, AbstractFlowWidget]", self._body)

    @body.setter
    def body(self, body: Iterable[AbstractFlowWidget] | ListWalker[_K, AbstractFlowWidget]) -> None:
        with suppress(AttributeError):
            signals.disconnect_signal(self._body, "modified", type(self)._invalidate, weak_args=[self])
            # _body may be not yet assigned

        if isinstance(body, ListWalker):
            self._body = body
        elif getattr(body, "get_focus", None):
            self._body = typing.cast("ListWalker[typing.Any, AbstractFlowWidget]", body)
            _deprecation.warn(
                f"ListWalker or Iterable[Widget] argument expected, got: {type(body)}.",
                since="4.0.2",
                removed_in="7.0",
            )
        else:
            self._body = SimpleListWalker(body)
        # Kept as a flag so that sizing(), called per child on every layout of a parent, stays a cheap read.
        # A TreeWalker can generate its children without end, so only a body that knows its length is measured.
        self._body_has_length = isinstance(self._body, ScrollSupportingBody) and isinstance(
            self._body,
            (Sized, EstimatedSized),
        )
        try:
            # A weak reference lets a ListBox over a long-lived walker be collected; the handler goes with it.
            signals.connect_signal(self._body, "modified", type(self)._invalidate, weak_args=[self])
        except NameError:
            # our list walker has no modified signal,
            # so we must not cache our canvases because we don't know when our content has changed
            self.render = nocache_widget_render_instance(self)  # type: ignore[method-assign,assignment]
        self._invalidate()

    def calculate_visible(
        self,
        size: tuple[int, int],
        focus: bool = False,
    ) -> VisibleInfo | tuple[None, None, None]:
        """Return the widgets that would be displayed in the ListBox given the current *size* and *focus*.

        see :meth:`Widget.render` for parameter details

        :returns: (*middle*, *top*, *bottom*) or (``None``, ``None``, ``None``)

        *middle*
            (*row offset*(when +ve) or *inset*(when -ve),
            *focus widget*, *focus position*, *focus rows*,
            *cursor coords* or ``None``)
        *top*
            (*# lines to trim off top*,
            list of (*widget*, *position*, *rows*) tuples above focus in order from bottom to top)
        *bottom*
            (*# lines to trim off bottom*,
            list of (*widget*, *position*, *rows*) tuples below focus in order from top to bottom)
        """
        (maxcol, maxrow) = size

        # 0. set the focus if a change is pending; with no rows it waits for a size that has some
        if maxrow and (self.set_focus_pending or self.set_focus_valign_pending):
            self._set_focus_complete((maxcol, maxrow), focus)

        # 1. start with the focus widget
        focus_widget, focus_pos = self._body.get_focus()
        if focus_widget is None:  # list box is empty?
            return None, None, None

        return self._calculate_visible_around(
            (maxcol, maxrow),
            focus,
            (focus_widget, focus_pos),
            self.get_focus_offset_inset((maxcol, maxrow)),
        )

    def _calculate_visible_around(
        self,
        size: tuple[int, int],
        focus: bool,
        focus_at: tuple[AbstractFlowWidget, typing.Any],
        offset_inset: tuple[int, int],
    ) -> VisibleInfo:
        """Return what :meth:`calculate_visible` returns, laid out around the widget and position in *focus_at*.

        The body's focus is neither read nor moved, so the layout around a position other than the focus has no
        side effect on the body.

        :param focus_at: the widget to lay out as the focus, and its position in the body.
        :param offset_inset: rows between the top of the list box and the start of that widget,
            and rows of that widget hidden above the top of the list box.
        """
        (maxcol, maxrow) = size
        focus_widget, focus_pos = focus_at
        offset_rows, inset_rows = offset_inset

        #    force at least one line of focus to be visible
        if maxrow and offset_rows >= maxrow:
            offset_rows = maxrow - 1

        #    adjust position so cursor remains visible
        cursor = None
        if maxrow and focus_widget.selectable() and focus and hasattr(focus_widget, "get_cursor_coords"):
            cursor = focus_widget.get_cursor_coords((maxcol,))

        if cursor is not None:
            _cx, cy = cursor
            effective_cy = cy + offset_rows - inset_rows

            if effective_cy < 0:  # cursor above top?
                inset_rows = cy
            elif effective_cy >= maxrow:  # cursor below bottom?
                offset_rows = maxrow - cy - 1
                if offset_rows < 0:  # need to trim the top
                    inset_rows, offset_rows = -offset_rows, 0

        #    set trim_top by focus trimmimg
        trim_top = inset_rows
        focus_rows = focus_widget.rows((maxcol,), True)

        # 2. collect the widgets above the focus
        pos = focus_pos
        fill_lines = offset_rows
        fill_above = []
        top_pos = pos
        # A body that wraps around hands out the same widgets again once the list is exhausted.
        shown_pos = _SeenPositions()
        shown_pos.add(focus_pos)
        while fill_lines > 0:
            prev, pos = self._body.get_prev(pos)
            if prev is None or pos in shown_pos:  # run out of widgets above?
                offset_rows -= fill_lines
                break
            shown_pos.add(pos)
            top_pos = pos

            p_rows = prev.rows((maxcol,))
            if p_rows:  # filter out 0-height widgets
                fill_above.append(VisibleInfoFillItem(prev, pos, p_rows))
            if p_rows > fill_lines:  # crosses top edge?
                trim_top = p_rows - fill_lines
                break
            fill_lines -= p_rows

        trim_bottom = max(focus_rows + offset_rows - inset_rows - maxrow, 0)

        # 3. collect the widgets below the focus
        pos = focus_pos
        fill_lines = maxrow - focus_rows - offset_rows + inset_rows
        fill_below = []
        while fill_lines > 0:
            next_pos, pos = self._body.get_next(pos)
            if next_pos is None or pos in shown_pos:  # run out of widgets below?
                break
            shown_pos.add(pos)

            n_rows = next_pos.rows((maxcol,))
            if n_rows:  # filter out 0-height widgets
                fill_below.append(VisibleInfoFillItem(next_pos, pos, n_rows))
            if n_rows > fill_lines:  # crosses bottom edge?
                trim_bottom = n_rows - fill_lines
                fill_lines -= n_rows
                break
            fill_lines -= n_rows

        # 4. fill from top again if necessary & possible
        fill_lines = max(0, fill_lines)

        if fill_lines > 0 and trim_top > 0:
            if fill_lines <= trim_top:
                trim_top -= fill_lines
                offset_rows += fill_lines
                fill_lines = 0
            else:
                fill_lines -= trim_top
                offset_rows += trim_top
                trim_top = 0
        pos = top_pos
        while fill_lines > 0:
            prev, pos = self._body.get_prev(pos)
            if prev is None or pos in shown_pos:
                break
            shown_pos.add(pos)

            p_rows = prev.rows((maxcol,))
            fill_above.append(VisibleInfoFillItem(prev, pos, p_rows))
            if p_rows > fill_lines:  # more than required
                trim_top = p_rows - fill_lines
                offset_rows += fill_lines
                break
            fill_lines -= p_rows
            offset_rows += p_rows

        # 5. return the interesting bits
        return VisibleInfo(
            VisibleInfoMiddle(offset_rows - inset_rows, focus_widget, focus_pos, focus_rows, cursor),
            VisibleInfoTopBottom(trim_top, fill_above),
            VisibleInfoTopBottom(trim_bottom, fill_below),
        )

    def _check_support_scrolling(self) -> None:
        """
        Reject the body if it cannot support the scrolling protocol.

        :raises ListBoxError: the body does not implement the scrolling protocol, its size cannot be estimated, or it
            wraps around, which leaves the scroll position undefined.
        """
        from ..treetools import TreeWalker

        if not isinstance(self._body, ScrollSupportingBody):
            raise ListBoxError(f"{self} body do not implement methods required for scrolling protocol")

        if not isinstance(self._body, (Sized, EstimatedSized, TreeWalker)):
            raise ListBoxError(
                f"{self} body is not a Sized, can not estimate it's size and not a TreeWalker. "
                f"Scroll is not allowed due to risk of infinite cycle of widgets load."
            )

        if getattr(self._body, "wrap_around", False):
            raise ListBoxError("Body is wrapped around. Scroll position calculation is undefined.")

    def _walk_body(self, position: typing.Any, forward: bool) -> Iterator[tuple[AbstractFlowWidget, typing.Any]]:
        """Yield the widgets and positions after *position*, or before it when *forward* is false.

        :raises ListBoxError: the walk comes back to *position*: the body wraps around without saying so.
        """
        start = position
        while True:
            widget, position = self._body.get_next(position) if forward else self._body.get_prev(position)
            if widget is None:
                return
            if position == start:
                raise ListBoxError("Body is wrapped around. Scroll position calculation is undefined.")
            yield widget, position

    def set_focus_valign(
        self,
        valign: Literal["top", "middle", "bottom"] | VAlign | tuple[Literal["relative", WHSettings.RELATIVE], int],
    ) -> None:
        r"""Set the focus widget's display offset and inset.

        A focus widget taller than the list box shows its last rows with ``'bottom'``, or the rows from its cursor down
        when its cursor is above them, and its first rows with any other alignment.

        >>> import urwid
        >>> listbox = urwid.ListBox([urwid.Text("title"), urwid.Text("1\n2\n3\n4")])
        >>> listbox.focus_position = 1
        >>> listbox.set_focus_valign("bottom")
        >>> [line.decode() for line in listbox.render((5, 2)).text]
        ['3    ', '4    ']

        :param valign: one of: 'top', 'middle', 'bottom' ('relative', percentage 0=top 100=bottom)
        """
        vt, va = normalize_valign(valign, ListBoxError)
        self.set_focus_valign_pending = vt, va
        self._invalidate()

    def set_focus(self, position: _K, coming_from: Literal["above", "below"] | None = None) -> None:
        """
        Set the focus position and try to keep the old focus in view.

        Without *coming_from*, preserve the target widget's cursor and nested focus.
        With *coming_from*, move its cursor from the indicated edge.

        :param position: a position compatible with :meth:`self._body.set_focus`
        :param coming_from: set to 'above' or 'below' if you know that
                            old position is above or below the new position.
        :raises ListBoxError: *coming_from* is not ``'above'``, ``'below'`` or ``None``.
        :raises TypeError: the body does not implement ``set_focus``.
        :raises IndexError: the ListBox is empty.
        """
        if coming_from not in {"above", "below", None}:
            raise ListBoxError(f"coming_from value invalid: {coming_from!r}")

        if not hasattr(self._body, "set_focus"):
            raise TypeError(f"{type(self._body)}.set_focus is not implemented.")

        focus_widget, focus_pos = self._body.get_focus()
        if focus_widget is None:
            raise IndexError("Can't set focus, ListBox is empty")

        pending = self.set_focus_pending
        stored = (coming_from, focus_widget, focus_pos)
        self.set_focus_pending = stored
        returned = False
        try:
            self._body.set_focus(position)
            returned = True
        finally:
            # A body that raised without moving its focus leaves a move set before, and not yet rendered,
            # as the one to finish; a render or another set_focus meanwhile replaced the value and is kept.
            # A body that also fails this check keeps the error it raised first.
            if not returned:
                with suppress(Exception):
                    if self.set_focus_pending is stored and self._body.get_focus()[1] == focus_pos:
                        self.set_focus_pending = pending

    @property
    def focus(self) -> AbstractFlowWidget | None:
        """
        The child widget in focus or None when ListBox is empty.

        Return the widget in focus according to our :obj:`list walker <ListWalker>`.
        """
        return self._body.get_focus()[0]

    def _get_focus_position(self) -> _K:
        """Return the list walker position of the widget in focus.

        The type of value returned depends on the :obj:`list walker <ListWalker>`.

        :raises IndexError: the ListBox is empty.
        """
        w, pos = self._body.get_focus()
        if w is None:
            raise IndexError("No focus_position, ListBox is empty")
        # the walker reports position `None` only together with the widget
        return typing.cast("_K", pos)

    @property  # type: ignore[override]  # walker positions are not limited to int | str
    def focus_position(self) -> _K:
        """Return the position of the child widget in focus.

        The valid values for this position depend on the list walker in use.

        :raises IndexError: the ListBox is empty.
        """
        return self._get_focus_position()

    @focus_position.setter
    def focus_position(self, position: _K) -> None:
        """Set the focus to *position* through :meth:`set_focus`, so an override in a subclass applies.

        :raises IndexError: *position* is not valid for the list walker.
        """
        self.set_focus(position)

    def _set_focus_valign_complete(self, size: tuple[int, int], focus: bool) -> None:
        """Finish setting the offset and inset now that we have have a maxcol & maxrow."""
        (maxcol, maxrow) = size
        pending = self.set_focus_valign_pending
        if pending is None:  # pragma: no cover  # only called with a pending valign
            return
        vt, va = pending
        self.set_focus_valign_pending = None
        self.set_focus_pending = None

        focus_widget, _focus_pos = self._body.get_focus()
        if focus_widget is None:
            return

        if vt == VAlign.BOTTOM and maxrow:
            # The focus widget is laid out in focus, as shift_focus() measures it.
            # calculate_top_bottom_filler() never returns a negative top, so it would show the first rows instead.
            focused_rows = focus_widget.rows((maxcol,), True)
            if focused_rows > maxrow:
                self.shift_focus((maxcol, maxrow), maxrow - focused_rows)
                # Store the inset a focused render draws, also when this completes out of focus.
                self.make_cursor_visible((maxcol, maxrow))
                return
        rows = focus_widget.rows((maxcol,), focus)
        rtop, _rbot = calculate_top_bottom_filler(
            maxrow,
            vt,
            va,
            WHSettings.GIVEN,
            rows,
            None,
            0,
            0,
        )

        # A 0-height focus aligned at or near the bottom would start below the last row: put it on the last row.
        self.shift_focus((maxcol, maxrow), min(rtop, maxrow - 1))

    def _set_focus_first_selectable(self, size: tuple[int, int], focus: bool) -> None:
        """Choose the first visible, selectable widget below the current focus as the focus widget.

        :raises TypeError: the body does not implement ``set_focus``.
        """
        (maxcol, maxrow) = size
        self.set_focus_valign_pending = None
        self.set_focus_pending = None
        middle, top, bottom = self.calculate_visible((maxcol, maxrow), focus=focus)
        if middle is None or top is None or bottom is None:
            return

        row_offset, focus_widget, _focus_pos, focus_rows, _cursor = middle  # pylint: disable=unpacking-non-sequence
        _trim_top, _fill_above = top
        trim_bottom, fill_below = bottom

        if focus_widget.selectable():
            return

        if not hasattr(self._body, "set_focus"):
            raise TypeError(f"{type(self._body)}.set_focus is not implemented.")

        if trim_bottom:
            fill_below = fill_below[:-1]
        new_row_offset = row_offset + focus_rows
        for widget, pos, rows in fill_below:
            if widget.selectable():
                self._body.set_focus(pos)
                self.shift_focus((maxcol, maxrow), new_row_offset)
                return
            new_row_offset += rows

    def _body_widget_at(self, position: typing.Any) -> AbstractFlowWidget | None:
        """Return the body's widget at *position* without moving the body's focus.

        It steps from a neighbour back to *position* with ``get_prev()`` and ``get_next()``.
        A body that has no ``__getitem__`` supports that too.
        A position with no neighbour on either side is checked against the body's focus, which is where the only
        position of a one-item body is.

        :returns: the widget, or ``None`` when *position* is no longer in the body.
        """
        try:
            prev_widget, prev_pos = self._body.get_prev(position)
            if prev_widget is not None:
                widget, pos = self._body.get_next(prev_pos)
            else:
                next_widget, next_pos = self._body.get_next(position)
                if next_widget is None:
                    widget, pos = self._body.get_focus()
                else:
                    widget, pos = self._body.get_prev(next_pos)
        except (IndexError, KeyError, ValueError):
            # A body may reject a position it no longer holds instead of reporting no neighbour.
            return None
        return widget if pos == position else None

    def _set_focus_complete(self, size: tuple[int, int], focus: bool) -> None:
        """Finish setting the position now that we have maxcol & maxrow.

        :raises TypeError: the body does not implement ``set_focus``.
        """
        (maxcol, maxrow) = size
        self._invalidate()
        if self.set_focus_pending == "first selectable":
            return self._set_focus_first_selectable((maxcol, maxrow), focus)
        if self.set_focus_valign_pending is not None:
            return self._set_focus_valign_complete((maxcol, maxrow), focus)
        pending = self.set_focus_pending
        if pending is None or isinstance(pending, str):  # pragma: no cover  # nothing to complete
            return None
        coming_from, _focus_widget, focus_pos = pending
        self.set_focus_pending = None

        # new position
        new_focus_widget, position = self._body.get_focus()
        if focus_pos == position or new_focus_widget is None:
            # nothing moved, or the body was emptied after ListBox.set_focus()
            return None

        if not hasattr(self._body, "set_focus"):
            raise TypeError(f"{type(self._body)}.set_focus is not implemented.")

        # The old focus is laid out where it is, without moving the body's focus back to it,
        # so the body reports the single move ListBox.set_focus() made.
        old_widget = self._body_widget_at(focus_pos)
        if old_widget is not None:
            visible = self._calculate_visible_around(
                (maxcol, maxrow),
                focus,
                (old_widget, focus_pos),
                self._offset_inset_of(old_widget, maxcol),
            )

            # The new focus among the rows around the old one: (widget, position, offset, side the old focus is on).
            found: tuple[AbstractFlowWidget, typing.Any, int, Literal["above", "below"]] | None = None
            offset = visible.middle.offset
            for row_widget, pos, rows in visible.top.fill:
                offset -= rows
                if pos == position:
                    found = row_widget, pos, offset, "below"
                    break
            if found is None:
                offset = visible.middle.offset + visible.middle.focus_rows
                for row_widget, pos, rows in visible.bottom.fill:
                    if pos == position:
                        found = row_widget, pos, offset, "above"
                        break
                    offset += rows

            if found is not None:
                target, pos, offset, side = found
                # An undirected focus change must preserve the target's cursor and nested focus.
                if coming_from is None and target.selectable():
                    offset = _snap_offset_inset(offset, target.rows((maxcol,), True), maxrow, side, maxrow - 1)
                # change_focus() reads the preferred column from the body's focus, which is the new focus already:
                # hand it the old focus's column, and keep that column when the move is undirected.
                old_pref_col = _pref_col_of(old_widget, maxcol)
                pref_col = self.pref_col if old_pref_col is None else old_pref_col
                if coming_from is None:
                    self.change_focus((maxcol, maxrow), pos, offset)
                    self.pref_col = pref_col
                else:
                    self.change_focus((maxcol, maxrow), pos, offset, side, (pref_col,))
                return None

        # The new focus is not visible from the old one, or the body lost the old focus position
        # after ListBox.set_focus().
        widget, position = self._body.get_focus()
        # the body focuses the new position, so it has a focus widget
        rows = typing.cast("AbstractFlowWidget", widget).rows((maxcol,), focus)

        if coming_from == "below":
            offset = 0
        elif coming_from == "above":
            offset = maxrow - rows
        else:
            offset = (maxrow - rows) // 2
        self.shift_focus((maxcol, maxrow), offset)
        return None

    def shift_focus(self, size: tuple[int, int], offset_inset: int) -> None:
        """Move the location of the current focus relative to the top.

        This is used internally by methods that know the widget's *size*.

        See also :meth:`.set_focus_valign`.

        :param size: see :meth:`Widget.render` for details
        :param offset_inset: either the number of rows between the
            top of the listbox and the start of the focus widget (+ve
            value) or the number of lines of the focus widget hidden off
            the top edge of the listbox (-ve value) or ``0`` if the top edge
            of the focus widget is aligned with the top edge of the
            listbox.
        :raises ListBoxError: *offset_inset* falls outside the listbox rows or the rows of the focus widget.
        """
        (maxcol, maxrow) = size

        if offset_inset >= 0:
            if offset_inset >= maxrow:
                raise ListBoxError(f"Invalid offset_inset: {offset_inset!r}, only {maxrow!r} rows in list box")
            self.offset_rows = offset_inset
            self.inset_fraction = (0, 1)
        else:
            target, _ignore = self._body.get_focus()
            tgt_rows = typing.cast("AbstractFlowWidget", target).rows((maxcol,), True)
            if offset_inset + tgt_rows <= 0:
                raise ListBoxError(f"Invalid offset_inset: {offset_inset!r}, only {tgt_rows!r} rows in target!")
            self.offset_rows = 0
            self.inset_fraction = (-offset_inset, tgt_rows)
        self._invalidate()

    def update_pref_col_from_focus(self, size: tuple[int, int]) -> None:
        """Update self.pref_col from the focus widget."""
        # TODO: should this not be private?
        (maxcol, _maxrow) = size

        widget, _old_pos = self._body.get_focus()
        if widget is None:
            return

        pref_col = _pref_col_of(widget, maxcol)
        if pref_col is not None:
            self.pref_col = pref_col

    def change_focus(
        self,
        size: tuple[int, int],
        position: _K,
        offset_inset: int = 0,
        coming_from: Literal["above", "below"] | None = None,
        cursor_coords: tuple[int | str, int] | tuple[int | str] | None = None,
        snap_rows: int | None = None,
    ) -> None:
        """Change the current focus widget.

        This is used internally by methods that know the widget's *size*.

        See also :meth:`.set_focus`.

        :param size: see :meth:`Widget.render` for details
        :param position: a position compatible with :meth:`self._body.set_focus`
        :param offset_inset: either the number of rows between the
            top of the listbox and the start of the focus widget (+ve
            value) or the number of lines of the focus widget hidden off
            the top edge of the listbox (-ve value) or 0 if the top edge
            of the focus widget is aligned with the top edge of the
            listbox (default if unspecified)
        :param coming_from: either 'above', 'below' or unspecified `None`
        :param cursor_coords: (x, y) tuple indicating the desired column and row for the cursor,
            a (x,) tuple indicating only the column for the cursor, or unspecified
        :param snap_rows: the maximum number of extra rows to scroll
            when trying to "snap" a selectable focus into the view
        :raises TypeError: the body does not implement ``set_focus``.
        :raises ListBoxError: *offset_inset* leaves no row of the target visible, or *cursor_coords* names a row outside
            the target widget.
        :raises ValueError: the cursor row is unspecified and *coming_from* is neither ``'above'`` nor ``'below'``.
        """
        (maxcol, maxrow) = size

        if not hasattr(self._body, "set_focus"):
            raise TypeError(f"{type(self._body)}.set_focus is not implemented.")

        # update pref_col before change
        if cursor_coords:
            self.pref_col = cursor_coords[0]
        else:
            self.update_pref_col_from_focus((maxcol, maxrow))

        self._invalidate()

        self._body.set_focus(position)
        widget, _ignore = self._body.get_focus()
        # focus was just set to `position`, so the walker has a focus widget
        target = typing.cast("AbstractFlowWidget", widget)
        tgt_rows = target.rows((maxcol,), True)
        if snap_rows is None:
            snap_rows = maxrow - 1

        if target.selectable():
            offset_inset = _snap_offset_inset(offset_inset, tgt_rows, maxrow, coming_from, snap_rows)

        # convert offset_inset to offset_rows or inset_fraction
        if offset_inset >= 0:
            self.offset_rows = offset_inset
            self.inset_fraction = (0, 1)
        else:
            if offset_inset + tgt_rows <= 0:
                raise ListBoxError(f"Invalid offset_inset: {offset_inset}, only {tgt_rows} rows in target!")
            self.offset_rows = 0
            self.inset_fraction = (-offset_inset, tgt_rows)

        if cursor_coords is None:
            if coming_from is None:
                return  # must either know row or coming_from
            cursor_coords = (self.pref_col,)

        if not hasattr(target, "move_cursor_to_coords"):
            return

        attempt_rows: Iterable[int] = []

        if len(cursor_coords) == 1:
            # only column (not row) specified
            # start from closest edge and move inwards
            (pref_col,) = cursor_coords
            if coming_from == "above":
                attempt_rows = range(tgt_rows)
            else:
                if coming_from != "below":
                    raise ValueError("must specify coming_from ('above' or 'below') if cursor row is not specified")
                attempt_rows = range(tgt_rows, -1, -1)
        else:
            # both column and row specified
            # start from preferred row and move back to closest edge
            (pref_col, pref_row) = cursor_coords
            if pref_row < 0 or pref_row >= tgt_rows:
                raise ListBoxError(
                    f"cursor_coords row outside valid range for target. pref_row:{pref_row!r} target_rows:{tgt_rows!r}"
                )

            if coming_from == "above":
                attempt_rows = range(pref_row, -1, -1)
            elif coming_from == "below":
                attempt_rows = range(pref_row, tgt_rows)
            else:
                attempt_rows = range(pref_row, pref_row + 1)

        for row in attempt_rows:
            if target.move_cursor_to_coords((maxcol,), pref_col, row):
                break

    def get_focus_offset_inset(self, size: tuple[int, int]) -> tuple[int, int]:
        """Return (offset rows, inset rows) for focus widget.

        :raises ListBoxError: the stored inset fraction is invalid or exceeds the rows of the focus widget.
        """
        (maxcol, _maxrow) = size
        focus_widget, _pos = self._body.get_focus()
        return self._offset_inset_of(typing.cast("AbstractFlowWidget", focus_widget), maxcol)

    def _offset_inset_of(self, focus_widget: AbstractFlowWidget, maxcol: int) -> tuple[int, int]:
        """Return (offset rows, inset rows) for *focus_widget* placed where the focus is.

        :raises ListBoxError: the stored inset fraction is invalid or exceeds the rows of *focus_widget*.
        """
        focus_rows = focus_widget.rows((maxcol,), True)
        offset_rows = self.offset_rows
        inset_rows = 0
        if offset_rows == 0:
            inum, iden = self.inset_fraction
            if inum < 0 or iden < 0 or inum >= iden:
                raise ListBoxError(f"Invalid inset_fraction: {self.inset_fraction!r}")
            inset_rows = focus_rows * inum // iden
            if inset_rows and inset_rows >= focus_rows:
                raise ListBoxError("urwid inset_fraction error (please report)")
        return offset_rows, inset_rows

    def make_cursor_visible(self, size: tuple[int, int]) -> None:
        """Shift the focus widget so that its cursor is visible."""
        (maxcol, maxrow) = size

        focus_widget, _pos = self._body.get_focus()
        if focus_widget is None:
            return
        if not focus_widget.selectable():
            return
        if not hasattr(focus_widget, "get_cursor_coords"):
            return
        cursor = focus_widget.get_cursor_coords((maxcol,))
        if cursor is None:
            return
        _cx, cy = cursor
        offset_rows, inset_rows = self.get_focus_offset_inset((maxcol, maxrow))

        if cy < inset_rows:
            self.shift_focus((maxcol, maxrow), -(cy))
            return

        if offset_rows - inset_rows + cy >= maxrow:
            self.shift_focus((maxcol, maxrow), maxrow - cy - 1)
            return

    def ends_visible(self, size: tuple[int, int], focus: bool = False) -> list[Literal["top", "bottom"]]:
        """
        Return a list that may contain ``'top'`` and/or ``'bottom'``.

        i.e. this function will return one of: [], [``'top'``],
        [``'bottom'``] or [``'top'``, ``'bottom'``].

        convenience function for checking whether the top and bottom
        of the list are visible
        """
        (maxcol, maxrow) = size
        result: list[Literal["top", "bottom"]] = []
        middle, top, bottom = self.calculate_visible((maxcol, maxrow), focus=focus)
        if middle is None or top is None or bottom is None:  # empty listbox
            return ["top", "bottom"]
        trim_top, above = top
        trim_bottom, below = bottom

        if trim_bottom == 0:
            row_offset, _w, pos, rows, _c = middle  # pylint: disable=unpacking-non-sequence
            row_offset += rows
            for _w, pos, rows in below:  # noqa: B007  # magic with scope
                row_offset += rows
            if row_offset < maxrow or (self._body.get_next(pos) == (None, None)):
                result.append("bottom")

        if trim_top == 0:
            row_offset, _w, pos, _rows, _c = middle
            for _w, pos, rows in above:  # noqa: B007  # magic with scope
                row_offset -= rows
            if self._body.get_prev(pos) == (None, None):
                result.insert(0, "top")

        return result
