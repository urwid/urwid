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

"""ScrollBar: a decoration that draws a scroll bar next to a scrollable box widget."""

from __future__ import annotations

import typing

from urwid.util import is_mouse_press

from ..attr_map import AttrMap
from ..constants import MouseButton, Sizing
from ..listbox import ListBox
from ..widget_decoration import WidgetDecoration
from ._geometry import _pos_at_thumb_offset, _ScrollbarLayout, _thumb_extent
from ._horizontal_bar import HorizontalScrollBar
from ._listbox import _listbox_ends_visible, _scroll_listbox_to, _scrolls_by_scrollpos
from ._options import SCROLLBAR_LEFT, SCROLLBAR_RIGHT
from ._press import _PressTracker
from ._protocol import ScrollableError, SupportsRelativeScroll, SupportsScroll, WrappedScrollableWidget, orig_iter
from ._scrollable import Scrollable
from ._symbols import ScrollbarSymbols

if typing.TYPE_CHECKING:
    from collections.abc import Hashable
    from typing import Literal

    from urwid import Canvas, CompositeCanvas

    from ..widget import AbstractFlowWidget


class ScrollBar(WidgetDecoration[WrappedScrollableWidget]):
    """Widget decoration that adds a scrollbar alongside a scrollable wrapped widget."""

    Symbols: typing.ClassVar[type[ScrollbarSymbols]] = ScrollbarSymbols

    def sizing(self) -> frozenset[Sizing]:
        """Return BOX, and FLOW as well for a wrapped :class:`ListBox` or :class:`Scrollable` with ``flow`` set.

        The ListBox or the Scrollable may be wrapped in decorations such as :class:`AttrMap`,
        as long as they report FLOW too.
        """
        # Only the opt-in of the ListBox or the Scrollable counts:
        # a wrapped widget that reports FLOW on its own is laid out as BOX.
        # The flag is tested by truth, as ListBox.sizing() and Scrollable.sizing() test it.
        # Containers call sizing() on every layout, so a box-only wrapped widget is answered before any walk,
        # and the walk tests a class rather than the SupportsScroll protocol, which is slow for a widget it misses.
        ow = self._original_widget
        if Sizing.FLOW not in ow.sizing():
            return frozenset((Sizing.BOX,))

        base = next((w for w in orig_iter(ow) if isinstance(w, (ListBox, Scrollable))), None)
        if base is not None and base.flow:
            return frozenset((Sizing.BOX, Sizing.FLOW))
        return frozenset((Sizing.BOX,))

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the rows of the wrapped widget at the width it is rendered at.

        With :attr:`visible` ``True`` the scrollbar always takes its columns, so the wrapped widget gets the rest.
        Otherwise a flow render draws no scrollbar, so the wrapped widget is measured at the full width.

        :raises AttributeError: the wrapped widget has no ``rows()``.
        :raises ScrollableError: the wrapped widget is a :class:`Scrollable` around a widget that is not a FLOW widget.
        """
        (maxcol,) = size
        bar_width = self._scrollbar_width if self._visible is True else 0
        return typing.cast("AbstractFlowWidget", self._original_widget).rows((max(0, maxcol - bar_width),), focus)

    def _flow_without_bar(self, size: tuple[int] | tuple[int, int]) -> bool:
        """Return whether *size* is a flow size that draws no scrollbar.

        A flow size gives the wrapped widget all its rows, so with :attr:`visible` ``None`` it needs no scrollbar,
        whatever the scrolling protocol of the wrapped widget estimates.
        """
        return len(size) == 1 and self._visible is None

    def _box_size(self, size: tuple[int] | tuple[int, int], focus: bool) -> tuple[int, int]:
        """Return *size* as a box size, measuring the wrapped widget for a flow size."""
        if len(size) == 1:
            return (size[0], self.rows((size[0],), focus))
        return size

    def selectable(self) -> bool:
        """Return whether the widget accepts the input focus.

        Always ``True``, unless :attr:`delegate_selectable` is set: then what the wrapped widget returns.
        """
        return not self.delegate_selectable or self._original_widget.selectable()

    def __init__(
        self,
        widget: WrappedScrollableWidget,
        thumb_char: str = ScrollbarSymbols.FULL_BLOCK,
        trough_char: str = " ",
        side: Literal["left", "right"] = SCROLLBAR_RIGHT,
        width: int = 1,
        *,
        visible: bool | None = None,
        scroll_by_focus: bool = False,
        wheel_step: int = 1,
        delegate_selectable: bool = False,
        end_markers: tuple[str, str] | None = None,
        attr: Hashable = None,
        focus_attr: Hashable = None,
        thumb_attr: Hashable = None,
        thumb_focus_attr: Hashable = None,
        marker_dim_attr: Hashable = None,
    ) -> None:
        """Create a widget that adds a scrollbar to `widget`.

        :param widget: box widget that has, or wraps a widget that has, the following methods:

            - `get_scrollpos` takes the arguments `size` and `focus` and returns the index of the first visible row.
            - `set_scrollpos` (optional, on the same widget as `get_scrollpos`; needed for mouse click and drag
              support on the scrollbar) takes the index of the first visible row.
              The scrollbar does not use :meth:`ListBox.set_scrollpos`; see *scroll_by_focus* instead.
            - `rows_max` takes `size` and `focus` and returns the total number of rows `widget` can render.
        :param thumb_char: character used for the scrollbar handle.
        :param trough_char: character used for the space above and below the handle.
        :param side: side the scrollbar is drawn on, ``'left'`` or ``'right'``.
        :param width: number of columns the scrollbar uses, at least 1.
        :param visible: when the scrollbar is drawn: ``None`` draws it only when `widget` needs scrolling,
            ``True`` always, so the wrapped widget always gets the same width,
            and ``False`` never, so the wrapped widget gets the full width and is still scrolled by keys and wheel.
        :param scroll_by_focus: let a click or drag on the scrollbar scroll a :class:`ListBox`
            by moving its focus to the widget at the top of the new view.
            The focus then changes without passing through the ListBox ``keypress`` or ``mouse_event``,
            so this is off by default for code that tracks the focus there.
        :param wheel_step: rows that a notch of the vertical mouse wheel, or a click on an end marker, scrolls
            a widget the scrollbar scrolls through `set_scrollpos`, such as :class:`Scrollable`.
            A :class:`ListBox` scrolls itself on the wheel, so this does not apply to it.
        :param delegate_selectable: take the input focus only when `widget` is selectable;
            a :class:`ListBox` created with ``focus_when_empty=False`` is not while it is empty.
            Off by default, so a wrapped widget that is not selectable can still be scrolled by keys.
        :param end_markers: characters drawn in the first and the last scrollbar row, or ``None`` for no markers,
            such as ``(ScrollBar.Symbols.ARROW_TRIANGLE_UP, ScrollBar.Symbols.ARROW_TRIANGLE_DOWN)``.
            They are drawn only when the scrollbar has at least 4 rows, so the thumb has 2 trough rows to move in,
            and a click on one scrolls one step towards its end, as the mouse wheel does.
        :param attr: display attribute of the trough and the end markers.
        :param focus_attr: display attribute of the trough and the end markers when rendered in focus;
            ``None`` uses *attr*.
        :param thumb_attr: display attribute of the thumb; ``None`` uses *attr*.
        :param thumb_focus_attr: display attribute of the thumb when rendered in focus;
            ``None`` uses *thumb_attr* when it is set, and *focus_attr* otherwise.
        :param marker_dim_attr: display attribute of an end marker whose end of the content is visible;
            ``None`` draws it like the other marker.
            An end counts as visible only when the first or last row of the content is on screen.
            A custom widget scrolled by items rather than rows, through ``SupportsRelativeScroll``,
            cannot report cut-off rows, so for it an end counts once its first or last item is on screen.

        :raises ValueError: *widget* is not a BOX widget, *end_markers* is not a pair,
            or *wheel_step* is below 1.
        :raises TypeError: *widget* does not wrap anything that supports the scrolling protocol.
        """
        if Sizing.BOX not in widget.sizing():
            raise ValueError(f"Not a box widget: {widget!r}")

        if not any(isinstance(w, SupportsScroll) for w in orig_iter(widget)):
            raise TypeError(f"Not a scrollable widget: {widget!r}")

        if end_markers is not None and len(end_markers) != 2:
            raise ValueError(f"end_markers must be a pair of characters, not {end_markers!r}")

        if wheel_step < 1:
            raise ValueError(f"wheel_step must be at least 1, not {wheel_step!r}")

        super().__init__(widget)
        self._thumb_char = thumb_char
        self._trough_char = trough_char
        self.scrollbar_side = side
        self.scrollbar_width = max(1, width)
        self.visible = visible
        self.scroll_by_focus = scroll_by_focus
        self._wheel_step = wheel_step
        # whether selectable() asks the wrapped widget instead of reporting True
        self.delegate_selectable = delegate_selectable
        self._end_markers = end_markers
        self._attr = attr
        self._focus_attr = attr if focus_attr is None else focus_attr
        self._thumb_attr = attr if thumb_attr is None else thumb_attr
        if thumb_focus_attr is None:
            thumb_focus_attr = self._focus_attr if thumb_attr is None else thumb_attr
        self._thumb_focus_attr = thumb_focus_attr
        self._marker_dim_attr = marker_dim_attr
        self._press = _PressTracker()
        self._original_widget_size = (0, 0)
        self._rendered_size: tuple[int, int] | None = None  # size of the last render, which set the size above

    def _render_original(
        self,
        size: tuple[int, int],
        focus: bool = False,
    ) -> Canvas:
        self._original_widget_size = size
        return self._original_widget.render(size, focus)

    def _base_size(
        self,
        ow_size: tuple[int, int],
        focus: bool,
    ) -> tuple[tuple[int, int], Literal["top", "bottom"] | None]:
        """Return the size the scrolled widget gets when the wrapped widget gets *ow_size*.

        A :class:`HorizontalScrollBar` wrapped directly, or under :class:`AttrMap` decorations,
        takes a row of *ow_size* when it draws its bar there.

        :returns: the size of the scrolled widget, and the side of the horizontal bar row,
            ``None`` when no such row is drawn.
        """
        widget: object = self._original_widget
        while isinstance(widget, AttrMap):
            widget = widget.original_widget
        if not isinstance(widget, HorizontalScrollBar):
            return ow_size, None
        layout = widget._layout(ow_size, focus)  # pylint: disable=protected-access
        if not layout.drawn:
            return ow_size, None
        return typing.cast("tuple[int, int]", layout.ow_size), widget.scrollbar_side

    def _scrollbar_layout(
        self,
        size: tuple[int, int],
        focus: bool = False,
        *,
        shows_all: bool = False,
        overflows: bool = False,
    ) -> _ScrollbarLayout | None:
        """Compute the scrollbar geometry for ``size``.

        With *shows_all*, the wrapped widget is known to show all its rows, as at a flow size,
        so the geometry is measured in rows rather than estimated from item counts.
        Beside the row of a :class:`HorizontalScrollBar` it wraps, the bar column has a blank corner cell,
        and the track spans the rows of the scrolled widget only.
        The geometry follows that row as drawn at the width this scrollbar leaves.
        With :attr:`visible` ``None`` and a scroll measured in rows,
        whether this scrollbar is needed is decided from that row as drawn at the full width.
        With *overflows*, the caller already knows that the scrollbar is drawn, and that check is skipped.

        :returns: ``None`` is returned as a "not shown" flag when no scrollbar is drawn:
            :attr:`visible` is ``False``, or it is ``None`` and the wrapped widget fits without scrolling.
            Otherwise, the thumb and trough placement is returned,
            so :meth:`render` and :meth:`mouse_event` can share the same geometry without duplicating the maths.
        :raises TypeError: the wrapped widget does not support the scrolling protocol.
        """
        if self._visible is False:
            return None

        maxcol, maxrow = size

        ow_size = (max(0, maxcol - self._scrollbar_width), maxrow)
        sb_width = maxcol - ow_size[0]
        base_size, hbar_side = self._base_size(ow_size, focus)
        base_rows = base_size[1]
        markers = self._end_markers is not None and base_rows >= 4
        track_length = base_rows - 2 * markers
        ends_visible: tuple[bool, bool] | None = None  # set where the item counts cannot tell

        ow_base = self.scrolling_base_widget

        # Use hasattr instead of protocol: hasattr will return False in case of getattr raise AttributeError
        # Use __length_hint__ first since it's less resource intensive
        require_absolute = True

        if (
            not shows_all
            and isinstance(ow_base, SupportsRelativeScroll)
            and callable(len_getter := getattr(ow_base, "__len__", getattr(ow_base, "__length_hint__", None)))
            and ow_base.require_relative_scroll(size, focus)
        ):
            # `operator.length_hint` is Protocol (Spec) over class base and can end false-negative on the instance
            # use length_hint-like approach with safe `AttributeError` handling
            ow_len = len_getter()
            visible_amount = ow_base.get_visible_amount(base_size, focus)
            pos = ow_base.get_first_visible_pos(base_size, focus)

            # in the case of estimated length, it can be smaller than real widget length
            ow_len = max(ow_len, visible_amount, pos)
            posmax = ow_len - visible_amount
            thumb_weight = min(1.0, visible_amount / max(1, ow_len))

            # Corner case possible: formally all contents indexes should be visible, but this does not mean all rows
            if ow_len != visible_amount:
                require_absolute = False

                if markers and isinstance(ow_base, ListBox):
                    ends_visible = _listbox_ends_visible(ow_base, base_size, focus)

        if require_absolute:
            if not isinstance(ow_base, SupportsScroll):
                raise TypeError(f"Not a scrollable widget: {ow_base!r}")

            # The full-width check is skipped when the scrollbar is drawn anyway
            if self._visible is None and not overflows:
                full_size, _side = self._base_size(size, focus)
                if ow_base.rows_max(full_size, focus) <= full_size[1]:
                    # Canvas fits without scrolling - no scrollbar needed
                    return None

            # re-calculate using wrapped size
            ow_rows_max = ow_base.rows_max(base_size, focus)
            pos = ow_base.get_scrollpos(base_size, focus)
            posmax = max(0, ow_rows_max - base_rows)
            thumb_weight = min(1.0, base_rows / max(1, ow_rows_max))

        # pylint: disable-next=possibly-used-before-assignment
        thumb_offset, thumb_length = _thumb_extent(thumb_weight, pos, posmax, track_length)

        return _ScrollbarLayout(
            ow_size=ow_size,
            sb_width=sb_width,
            pos=pos,
            posmax=posmax,
            track_length=track_length,
            thumb_offset=thumb_offset,
            thumb_length=thumb_length,
            relative=not require_absolute,
            markers=markers,
            start_visible=pos <= 0 if ends_visible is None else ends_visible[0],
            end_visible=pos >= posmax if ends_visible is None else ends_visible[1],
            corner_row=None if hbar_side is None else (0 if hbar_side == "top" else base_rows),
        )

    def render(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        focus: bool = False,
    ) -> Canvas:
        """Render the wrapped widget together with the scrollbar, when scrolling is needed.

        A flow *size* renders the wrapped widget at its flow rows, so it never needs scrolling.
        """
        from urwid import canvas

        flow = len(size) == 1
        no_bar = self._visible is False or self._flow_without_bar(size)
        size = self._box_size(size, focus)
        self._rendered_size = size
        if no_bar:
            return self._render_original(size, focus)

        # The wrapped widget is rendered once per frame, at the width the bar leaves or at the full width:
        # a widget that remembers the size of its last render, such as Scrollable, sees one size per frame.
        layout = self._scrollbar_layout(size, focus, shows_all=flow)
        if layout is None:
            # Canvas fits without scrolling - no scrollbar needed
            return self._render_original(size, focus)
        ow_canv = self._render_original(layout.ow_size, focus)
        # The render applies a pending scroll action, which moves the thumb.
        # Whether the bar is drawn is not decided again: the scroll position does not change it.
        # A pending ListBox focus change that the render applies can change it for a child whose rows depend on focus;
        # the bar then follows from the next frame.
        if (layout := self._scrollbar_layout(size, focus, shows_all=flow, overflows=True)) is None:
            raise AssertionError("a scrollbar with visible=False was not caught before its layout")

        def row_canvas(char: str, attr: Hashable) -> CompositeCanvas:
            canv = canvas.CompositeCanvas(canvas.SolidCanvas(char, layout.sb_width, 1))
            canv.fill_attr(attr)
            return canv

        bar_attr = self._focus_attr if focus else self._attr
        thumb_attr = self._thumb_focus_attr if focus else self._thumb_attr

        # Create scrollbar canvas
        # Creating SolidCanvases of correct height may result in
        # "cviews do not fill gaps in shard_tail!" or "cviews overflow gaps in shard_tail!" exceptions.
        # Stacking the same SolidCanvas is a workaround.
        # https://github.com/urwid/urwid/issues/226#issuecomment-437176837
        trough = row_canvas(self._trough_char, bar_attr)
        thumb = row_canvas(self._thumb_char, thumb_attr)
        rows: list[Canvas] = [
            *(trough for _ in range(layout.thumb_offset)),
            *(thumb for _ in range(layout.thumb_length)),
            *(trough for _ in range(layout.thumb_travel - layout.thumb_offset)),
        ]
        if layout.markers and self._end_markers is not None:
            dim_attr = bar_attr if self._marker_dim_attr is None else self._marker_dim_attr
            up_char, down_char = self._end_markers
            rows.insert(0, row_canvas(up_char, dim_attr if layout.start_visible else bar_attr))
            rows.append(row_canvas(down_char, dim_attr if layout.end_visible else bar_attr))
        if layout.corner_row is not None:
            rows.insert(layout.corner_row, row_canvas(" ", bar_attr))
        if rows:
            sb_canv = canvas.CanvasCombine([(row, None, False) for row in rows])
        else:
            # No rows: an empty combination would lose the width.
            sb_canv = canvas.CompositeCanvas(canvas.SolidCanvas(self._trough_char, layout.sb_width, 0))

        combinelist = [
            (ow_canv, None, True, layout.ow_size[0]),
            (sb_canv, None, False, layout.sb_width),
        ]

        if self._scrollbar_side != SCROLLBAR_LEFT:
            return canvas.CanvasJoin(combinelist)

        return canvas.CanvasJoin(reversed(combinelist))

    @property
    def scrollbar_width(self) -> int:
        """Columns the scrollbar uses."""
        return max(1, self._scrollbar_width)

    @scrollbar_width.setter
    def scrollbar_width(self, width: typing.SupportsInt) -> None:
        self._scrollbar_width = max(1, int(width))
        self._invalidate()

    @property
    def visible(self) -> bool | None:
        """When the scrollbar is drawn: ``None`` when scrolling is needed, ``True`` always, ``False`` never."""
        return self._visible

    @visible.setter
    def visible(self, visible: bool | None) -> None:
        self._visible = visible
        self._invalidate()

    @property
    def scroll_by_focus(self) -> bool:
        """Whether a click or drag on the scrollbar scrolls a :class:`ListBox` by moving its focus."""
        return self._scroll_by_focus

    @scroll_by_focus.setter
    def scroll_by_focus(self, scroll_by_focus: bool) -> None:
        self._scroll_by_focus = scroll_by_focus

    @property
    def scrollbar_side(self) -> Literal["left", "right"]:
        """Where to display the scrollbar; must be 'left' or 'right'."""
        return self._scrollbar_side

    @scrollbar_side.setter
    def scrollbar_side(self, side: Literal["left", "right"]) -> None:
        """
        Set the side of the widget the scrollbar is drawn on.

        :raises ValueError: *side* is neither ``'left'`` nor ``'right'``.
        """
        if side not in {SCROLLBAR_LEFT, SCROLLBAR_RIGHT}:
            raise ValueError(f'scrollbar_side must be "left" or "right", not {side!r}')
        self._scrollbar_side: Literal["left", "right"] = side
        self._invalidate()

    @property
    def scrolling_base_widget(self) -> SupportsScroll:
        """Nearest `original_widget` that is compatible with the scrolling API.

        :raises ScrollableError: no wrapped widget supports the scrolling protocol.
        """
        if (base := self._find_scrolling_base()) is not None:
            return base

        *_, w = orig_iter(self)
        raise ScrollableError(f"Not compatible to be wrapped by ScrollBar: {w!r}")

    def _find_scrolling_base(self) -> SupportsScroll | None:
        """Return `scrolling_base_widget`, or ``None`` when the wrapped widget was replaced by one without it."""
        return next((w for w in orig_iter(self) if isinstance(w, SupportsScroll)), None)

    def _focused_original_geometry(self, size: tuple[int] | tuple[int, int]) -> tuple[tuple[int, int], int]:
        """Return the size the wrapped widget is rendered at in focus within *size*, and the column it starts at."""
        ow_size = self._original_widget_size
        box_size = self._box_size(size, True)
        if box_size != self._rendered_size:
            # Not rendered at this size yet: before the first render, or after a resize.
            layout = None if self._flow_without_bar(size) else self._scrollbar_layout(box_size, True)
            ow_size = box_size if layout is None else layout.ow_size
        if self._scrollbar_side == SCROLLBAR_LEFT:
            return ow_size, box_size[0] - ow_size[0]
        return ow_size, 0

    def keypress(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        key: str,
    ) -> str | None:
        """Forward a keypress to the wrapped widget, at the size it is rendered at within ``size``."""
        ow_size, _ = self._focused_original_geometry(size)
        return self._original_widget.keypress(ow_size, key)

    def get_cursor_coords(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        """Return the cursor of the wrapped widget, moved past the scrollbar columns when they are on the left.

        :returns: ``None`` when the wrapped widget has no ``get_cursor_coords`` or no cursor.
        """
        if not hasattr(self._original_widget, "get_cursor_coords"):
            return None
        ow_size, col_offset = self._focused_original_geometry(size)
        if (coords := self._original_widget.get_cursor_coords(ow_size)) is None:
            return None
        col, row = coords
        return col + col_offset, row

    def get_pref_col(self, size: tuple[int] | tuple[int, int]) -> int | Literal["left", "right"] | None:
        """Return the preferred column of the wrapped widget, moved past the scrollbar columns on the left.

        :returns: ``None`` when the wrapped widget has no ``get_pref_col`` or no preferred column.
        """
        if not hasattr(self._original_widget, "get_pref_col"):
            return None
        ow_size, col_offset = self._focused_original_geometry(size)
        col: int | Literal["left", "right"] | None = self._original_widget.get_pref_col(ow_size)
        if isinstance(col, int):
            return col + col_offset
        return col

    def move_cursor_to_coords(
        self,
        size: tuple[int] | tuple[int, int],
        col: int | Literal["left", "right"],
        row: int,
    ) -> bool:
        """Move the cursor of the wrapped widget, with *col* taken past the scrollbar columns on the left.

        A column over the scrollbar moves the cursor to the nearest column of the wrapped widget.

        :returns: what the wrapped widget returns, or ``True`` when it has no ``move_cursor_to_coords``.
        """
        if not hasattr(self._original_widget, "move_cursor_to_coords"):
            return True
        ow_size, col_offset = self._focused_original_geometry(size)
        if isinstance(col, int):
            col = min(max(col - col_offset, 0), ow_size[0] - 1)
        return typing.cast("bool", self._original_widget.move_cursor_to_coords(ow_size, col, row))

    def mouse_event(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Handle a mouse event, dispatching it to the scrollbar thumb/trough or to the wrapped widget.

        A press of button 1 on the thumb grabs it and scrolls nothing.
        A press of button 1 on the trough moves the thumb top to the pointer row, as far as the trough allows,
        and grabs the thumb where it is then under the pointer.
        The drag that follows either press moves the thumb so that it stays grabbed under the pointer row,
        and scrolls only when the pointer has left the row it was last at.
        So does its release on displays that report the button of a release, such as curses, which send no drags.
        A press of button 1 on an end marker scrolls one step towards that end, as the mouse wheel does,
        and the drag and release that follow it do nothing.
        A press on the blank corner cell beside a :class:`HorizontalScrollBar` row is not handled,
        and the drag and release that follow it do nothing.
        Events in the wrapped widget's columns go to it.
        On the scrollbar, the vertical mouse wheel of a widget the scrollbar does not scroll through `set_scrollpos`
        (such as :class:`ListBox`) is passed on, together with the drags and releases described below;
        other events there are not.

        A drag or release goes where its press went: a drag started on the scrollbar keeps moving the thumb
        over the wrapped widget's columns, and a drag started on the wrapped widget stays with it over the scrollbar.
        A drag or release whose press was not seen here, such as the end of a drag and drop started in another
        widget, goes to the wrapped widget.
        Events outside this widget never reach it.
        While a main loop runs, a release there still ends the press, through :meth:`MainLoop.subscribe_mouse_release`.
        A later drag that crosses the scrollbar then goes to the wrapped widget.
        Without a running loop, the next press here starts over.
        """
        flow = len(size) == 1
        no_bar = self._flow_without_bar(size)
        size = self._box_size(size, focus)
        ow = self._original_widget
        ow_base = self._find_scrolling_base()
        ow_size = self._original_widget_size
        supports_scroll = _scrolls_by_scrollpos(ow_base)
        on_scrollbar = False
        ow_col = col

        # The geometry is needed before the event is passed on: the wrapped widget cannot tell
        # that a column belongs to the scrollbar, and would answer a click that is not its own.
        layout = None if no_bar else self._scrollbar_layout(size, focus, shows_all=flow)
        if layout is not None:
            if self._scrollbar_side == SCROLLBAR_LEFT:
                on_scrollbar = col < layout.sb_width
                # The wrapped widget is drawn after the scrollbar, so its own column 0 sits at
                # screen column sb_width and the offset has to be taken back out.
                ow_col = col - layout.sb_width
            else:
                on_scrollbar = col >= layout.ow_size[0]

        # bar cell of the row, and whether the row is the blank corner, which never moves the thumb
        cell = row - (0 if layout is None else layout.cell_offset)
        at_corner = layout is not None and row == layout.corner_row
        at_marker = on_scrollbar and layout is not None and (at_corner or layout.marker_step(cell) != 0)
        on_scrollbar, on_marker, follows_press = self._press.route(event, button, on_scrollbar, at_marker)
        if follows_press and layout is not None and not on_scrollbar:
            # A drag can leave the wrapped widget's columns; it still gets a column it owns.
            ow_col = min(max(0, ow_col), max(0, layout.ow_size[0] - 1))

        if layout is not None:
            if on_scrollbar and button == MouseButton.LEFT:
                if not on_marker:
                    return self._move_thumb(layout, event, cell, focus)
                if not is_mouse_press(event):
                    return True  # the drag or release of a marker or corner press
                if at_corner or not (step := layout.marker_step(cell)):
                    return False
                # A marker press scrolls one step, as the wheel does.
                button = (MouseButton.WHEEL_UP if step < 0 else MouseButton.WHEEL_DOWN).value

            if on_scrollbar and not supports_scroll and button in {MouseButton.WHEEL_UP, MouseButton.WHEEL_DOWN}:
                # A widget not scrolled through set_scrollpos (such as ListBox) scrolls itself on the wheel.
                # A column past its right edge reaches no child, so the list scrolls even when the
                # child on that row would handle the wheel itself.
                on_scrollbar = False
                ow_col = max(0, ow_col)

        handled: bool | None = False
        if not on_scrollbar and hasattr(ow, "mouse_event"):
            handled = ow.mouse_event(ow_size, event, button, ow_col, row, focus)

        if (
            not handled
            and ow_base is not None
            and supports_scroll
            and button in {MouseButton.WHEEL_UP, MouseButton.WHEEL_DOWN}
        ):
            base_size, _side = self._base_size(ow_size, focus)
            pos = ow_base.get_scrollpos(base_size)
            posmax = ow_base.rows_max(base_size) - base_size[1]
            # Content that fits keeps its position, as with the scroll keys, and the wheel stops at the last row.
            if posmax > 0:
                step = self._wheel_step
                newpos = max(pos - step, 0) if button == MouseButton.WHEEL_UP else min(pos + step, posmax)
                ow_base.set_scrollpos(newpos)  # type: ignore[attr-defined]  # gated
            return True

        return handled

    def _move_thumb(self, layout: _ScrollbarLayout, event: str, row: int, focus: bool) -> bool:
        """Move the thumb for a mouse event of button 1 on the track, as :meth:`_PressTracker.thumb_target` says.

        :returns: whether the wrapped widget can be scrolled from the scrollbar.
        """
        ow_base = self.scrolling_base_widget
        by_scrollpos = _scrolls_by_scrollpos(ow_base)
        if not by_scrollpos and not (self._scroll_by_focus and isinstance(ow_base, ListBox)):
            return False

        if (offset := self._press.thumb_target(event, row, layout)) is None:
            return True
        newpos = _pos_at_thumb_offset(offset, layout.posmax, layout.thumb_travel)

        if by_scrollpos:
            ow_base.set_scrollpos(newpos)  # type: ignore[attr-defined]  # gated
            return True

        _scroll_listbox_to(typing.cast("ListBox[typing.Any]", ow_base), layout, newpos, focus)
        return True
