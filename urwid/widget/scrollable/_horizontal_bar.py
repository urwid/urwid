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

"""HorizontalScrollBar: a decoration that draws a scroll bar under or over a widget that scrolls sideways."""

from __future__ import annotations

import dataclasses
import typing

from urwid.util import is_mouse_press

from ..attr_map import AttrMap
from ..constants import MouseButton, Sizing
from ..widget_decoration import WidgetDecoration
from ._geometry import _pos_at_thumb_offset, _thumb_extent
from ._press import _PressTracker
from ._protocol import SupportsHorizontalScroll, orig_iter
from ._symbols import HorizontalScrollbarSymbols

if typing.TYPE_CHECKING:
    from collections.abc import Hashable
    from typing import Literal

    from urwid import Canvas

    from ..widget import AbstractFlowWidget, AbstractWidget

WrappedHorizontalWidget = typing.TypeVar("WrappedHorizontalWidget", bound="AbstractWidget")

# end markers are drawn only on a viewport this wide, so the thumb keeps a track of 2 cells
_MARKER_MIN_WIDTH: typing.Final = 4
# a box size draws the bar only with this many rows: the bar row and a row of the wrapped widget
_MIN_BOX_ROWS: typing.Final = 2


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True)
class _HorizontalLayout:
    """How a :class:`HorizontalScrollBar` divides one size between the wrapped widget and its bar row.

    The thumb geometry is in cells of the viewport, the part of the bar row over the scrolling columns.
    """

    drawn: bool
    ow_size: tuple[int] | tuple[int, int]  # the size the wrapped widget gets
    row_offset: int  # rows of the bar above the wrapped widget: 1 for a bar drawn on top, else 0
    start: int  # screen column of the viewport
    width: int  # columns of the viewport
    pos: int
    posmax: int
    thumb_offset: int  # trough cells of the track before the thumb
    thumb_length: int
    markers: bool  # the first and the last cell of the viewport hold the end markers

    @property
    def track_start(self) -> int:
        """Cell of the viewport at which the track starts, after the start marker."""
        return int(self.markers)

    @property
    def track_length(self) -> int:
        """Cells the thumb and the trough share."""
        return self.width - 2 * self.markers

    @property
    def thumb_travel(self) -> int:
        """Track cells the thumb does not cover, which are the cells it can move by."""
        return self.track_length - self.thumb_length

    def marker_step(self, cell: int) -> int:
        """Return -1 for the start marker cell of the viewport, 1 for the end marker cell, and 0 for any other."""
        if self.markers:
            if cell == 0:
                return -1
            if cell == self.width - 1:
                return 1
        return 0


class HorizontalScrollBar(WidgetDecoration[WrappedHorizontalWidget]):
    """Widget decoration that draws a scroll bar row under or over a widget that scrolls its columns.

    The wrapped widget supports :class:`SupportsHorizontalScroll`, itself or under :class:`AttrMap` decorations.
    Any other decoration between the bar and that widget changes its size or moves its columns,
    so it goes outside the bar.
    Steps and thumb drags move by whatever positions the wrapped widget can show.
    """

    Symbols: typing.ClassVar[type[HorizontalScrollbarSymbols]] = HorizontalScrollbarSymbols

    def __init__(
        self,
        widget: WrappedHorizontalWidget,
        thumb_char: str = HorizontalScrollbarSymbols.FULL_BLOCK,
        trough_char: str = " ",
        side: Literal["top", "bottom"] = "bottom",
        *,
        visible: bool | None = None,
        delegate_selectable: bool = False,
        end_markers: tuple[str, str] | None = None,
        attr: Hashable = None,
        focus_attr: Hashable = None,
        thumb_attr: Hashable = None,
        thumb_focus_attr: Hashable = None,
        marker_dim_attr: Hashable = None,
    ) -> None:
        """Create a widget that adds a horizontal scroll bar to `widget`.

        :param widget: widget that supports :class:`SupportsHorizontalScroll`,
            or :class:`AttrMap` decorations around one.
            Mouse clicks and drags on the thumb and the trough need its optional ``set_hscrollpos``.
        :param thumb_char: character used for the thumb.
        :param trough_char: character used for the trough on either side of the thumb.
        :param side: ``'bottom'`` draws the bar under `widget`, ``'top'`` over it.
        :param visible: when the bar is drawn: ``None`` only when the columns of `widget` do not fit,
            ``True`` always, so `widget` always gets the same rows, and ``False`` never.
        :param delegate_selectable: take the input focus only when `widget` is selectable.
        :param end_markers: characters drawn in the first and the last cell of the bar, or ``None`` for no markers,
            such as ``(HorizontalScrollBar.Symbols.ARROW_TRIANGLE_LEFT,
            HorizontalScrollBar.Symbols.ARROW_TRIANGLE_RIGHT)``.
            They are drawn only over a viewport of at least 4 columns,
            and a click on one scrolls one step towards its end, as the horizontal mouse wheel does.
        :param attr: display attribute of the trough and the end markers.
        :param focus_attr: display attribute of the trough and the end markers when rendered in focus;
            ``None`` uses *attr*.
        :param thumb_attr: display attribute of the thumb; ``None`` uses *attr*.
        :param thumb_focus_attr: display attribute of the thumb when rendered in focus;
            ``None`` uses *thumb_attr* when it is set, and *focus_attr* otherwise.
        :param marker_dim_attr: display attribute of an end marker whose end of the content is visible;
            ``None`` draws it like the other marker.
        :raises TypeError: `widget` does not support :class:`SupportsHorizontalScroll`,
            or a decoration other than :class:`AttrMap` is between the bar and the widget that does.
        :raises ValueError: *side* is neither ``'top'`` nor ``'bottom'``, or *end_markers* is not a pair.
        """
        self._scrolling_base(widget)
        match end_markers:
            case None | (str(), str()):
                pass
            case _:
                raise ValueError(f"end_markers must be None or a pair of characters, not {end_markers!r}")
        super().__init__(widget)
        self._thumb_char = thumb_char
        self._trough_char = trough_char
        self.scrollbar_side = side
        self.visible = visible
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

    @staticmethod
    def _scrolling_base(widget: AbstractWidget) -> SupportsHorizontalScroll:
        """Return the widget under the :class:`AttrMap` decorations of *widget* that scrolls sideways.

        :raises TypeError: that widget does not support :class:`SupportsHorizontalScroll`.
        """
        base = widget
        while not isinstance(base, SupportsHorizontalScroll) and isinstance(base, AttrMap):
            base = base.original_widget
        if not isinstance(base, SupportsHorizontalScroll):
            below = next((w for w in orig_iter(base) if isinstance(w, SupportsHorizontalScroll)), None)
            if below is None:
                raise TypeError(f"Not a horizontally scrollable widget: {widget!r}")
            raise TypeError(
                f"{type(base).__name__} cannot be between HorizontalScrollBar and {type(below).__name__}: "
                f"it changes the size or the columns, so put it outside the bar"
            )
        return base

    @WidgetDecoration.original_widget.setter  # type: ignore[attr-defined,untyped-decorator]
    def original_widget(self, original_widget: WrappedHorizontalWidget) -> None:
        """Set the wrapped widget.

        :raises TypeError: as the constructor does for *widget*.
        """
        self._scrolling_base(original_widget)
        self._original_widget = original_widget
        self._invalidate()

    @property
    def scrolling_base_widget(self) -> SupportsHorizontalScroll:
        """The wrapped widget, under its :class:`AttrMap` decorations, that scrolls sideways."""
        return self._scrolling_base(self._original_widget)

    @property
    def visible(self) -> bool | None:
        """When the bar is drawn: ``None`` when the columns do not fit, ``True`` always, ``False`` never."""
        return self._visible

    @visible.setter
    def visible(self, visible: bool | None) -> None:
        self._visible = visible
        self._invalidate()

    @property
    def scrollbar_side(self) -> Literal["top", "bottom"]:
        """Where the bar is drawn; ``'top'`` or ``'bottom'``.

        :raises ValueError: the value set is neither ``'top'`` nor ``'bottom'``.
        """
        return self._scrollbar_side

    @scrollbar_side.setter
    def scrollbar_side(self, side: Literal["top", "bottom"]) -> None:
        if side not in {"top", "bottom"}:
            raise ValueError(f'scrollbar_side must be "top" or "bottom", not {side!r}')
        self._scrollbar_side: Literal["top", "bottom"] = side
        self._invalidate()

    def _bar_allowed(self, ow_size: tuple[int] | tuple[int, int], focus: bool) -> bool:
        """Return whether the bar may be drawn with the wrapped widget at *ow_size*.

        A subclass adds a rule of its own here; this one allows it always.
        """
        return True

    def _layout(self, size: tuple[int] | tuple[int, int], focus: bool) -> _HorizontalLayout:
        """Divide *size* between the wrapped widget and the bar row, and place the thumb.

        Every method that draws or forwards asks this, so a click and the render before it agree at one size.
        """
        hidden = _HorizontalLayout(False, size, 0, 0, 0, 0, 0, 0, 0, False)
        maxcol = size[0]
        if self._visible is False or maxcol < 1 or (len(size) > 1 and size[1] < _MIN_BOX_ROWS):
            return hidden
        ow_size: tuple[int] | tuple[int, int] = (maxcol,) if len(size) == 1 else (maxcol, size[1] - 1)
        base = self.scrolling_base_widget
        if self._visible is None:
            # A bar needed at the full size stays, so the decision takes one pass and cannot alternate.
            width = base.hscroll_viewport(size, focus)[1]
            if base.cols_max(size, focus) <= width:
                return hidden
        start, width = base.hscroll_viewport(ow_size, focus)
        if width < 1 or not self._bar_allowed(ow_size, focus):
            return hidden
        return self._placed(ow_size, start, width, focus)

    def _placed(
        self,
        ow_size: tuple[int] | tuple[int, int],
        start: int,
        width: int,
        focus: bool,
    ) -> _HorizontalLayout:
        """Return the layout of a drawn bar with the thumb at the current position of the wrapped widget."""
        base = self.scrolling_base_widget
        cols = base.cols_max(ow_size, focus)
        pos = base.get_hscrollpos(ow_size, focus)
        posmax = max(0, cols - width)
        markers = self._end_markers is not None and width >= _MARKER_MIN_WIDTH
        # a short track keeps cells for the thumb to move in while content is hidden
        reserve = min(posmax, 2)
        offset, length = _thumb_extent(
            min(1.0, width / max(1, cols)),
            pos,
            posmax,
            width - 2 * markers,
            reserve=reserve,
        )
        row_offset = 1 if self._scrollbar_side == "top" else 0
        return _HorizontalLayout(True, ow_size, row_offset, start, width, pos, posmax, offset, length, markers)

    def sizing(self) -> frozenset[Sizing]:
        """Return BOX, and FLOW as well when the wrapped widget reports FLOW."""
        if Sizing.FLOW in self._original_widget.sizing():
            return frozenset((Sizing.BOX, Sizing.FLOW))
        return frozenset((Sizing.BOX,))

    def selectable(self) -> bool:
        """Return whether the widget accepts the input focus.

        Always ``True``, unless :attr:`delegate_selectable` is set: then what the wrapped widget returns.
        """
        return not self.delegate_selectable or self._original_widget.selectable()

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the rows of the wrapped widget, and the bar row when the bar is drawn."""
        layout = self._layout(size, focus)
        return self._flow_rows(size[0], focus) + int(layout.drawn)

    def _flow_rows(self, maxcol: int, focus: bool) -> int:
        """Return the rows of the wrapped widget at the flow size *maxcol*."""
        return typing.cast("AbstractFlowWidget", self._original_widget).rows((maxcol,), focus)

    def render(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> Canvas:  # type: ignore[override]
        """Render the wrapped widget together with the bar row, when the bar is drawn."""
        return self._render_at(self._layout(size, focus), size, focus)

    def _render_at(self, layout: _HorizontalLayout, size: tuple[int] | tuple[int, int], focus: bool) -> Canvas:
        """Render as :meth:`render` does, with *layout* already calculated for *size*."""
        from urwid import canvas

        ow_canvas = self._original_widget.render(layout.ow_size, focus)
        if not layout.drawn:
            return ow_canvas
        # The thumb is placed after the render, so a scroll the widget applies while rendering is in this frame.
        layout = self._placed(layout.ow_size, layout.start, layout.width, focus)
        bar_attr = self._focus_attr if focus else self._attr
        thumb_attr = self._thumb_focus_attr if focus else self._thumb_attr

        def cells(char: str, width: int, attr: Hashable) -> tuple[Canvas, None, bool, int]:
            piece = canvas.CompositeCanvas(canvas.SolidCanvas(char, width, 1))
            piece.fill_attr(attr)
            return piece, None, False, width

        travel = layout.thumb_travel
        parts = [
            (" ", layout.start, None),
            (self._trough_char, layout.thumb_offset, bar_attr),
            (self._thumb_char, layout.thumb_length, thumb_attr),
            (self._trough_char, travel - layout.thumb_offset, bar_attr),
            (" ", size[0] - layout.start - layout.width, None),
        ]
        if layout.markers and self._end_markers is not None:
            dim_attr = bar_attr if self._marker_dim_attr is None else self._marker_dim_attr
            first, last = self._end_markers
            parts.insert(1, (first, 1, dim_attr if layout.pos <= 0 else bar_attr))
            parts.insert(-1, (last, 1, dim_attr if layout.pos >= layout.posmax else bar_attr))
        bar = canvas.CanvasJoin(
            # refurb's starmap form leaves out the width filter
            [cells(char, width, attr) for char, width, attr in parts if width > 0],  # noqa: FURB140
        )
        rows: list[tuple[Canvas, None, bool]] = [(ow_canvas, None, True), (bar, None, False)]
        if self._scrollbar_side == "top":
            rows.reverse()
        return canvas.CanvasCombine(rows)

    def _ow_rows(self, layout: _HorizontalLayout, focus: bool) -> int:
        """Return the rows of the wrapped widget at the size of *layout*."""
        if len(layout.ow_size) > 1:
            return layout.ow_size[1]
        return self._flow_rows(layout.ow_size[0], focus)

    def keypress(self, size: tuple[int] | tuple[int, int], key: str) -> str | None:  # type: ignore[override]
        """Forward a keypress to the wrapped widget, at the size it is rendered at within *size*."""
        return self._original_widget.keypress(self._layout(size, True).ow_size, key)

    def get_cursor_coords(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        """Return the cursor of the wrapped widget, moved past the bar row when the bar is on top.

        :returns: ``None`` when the wrapped widget has no ``get_cursor_coords`` or no cursor.
        """
        return self._cursor_at(self._layout(size, True))

    def _cursor_at(self, layout: _HorizontalLayout) -> tuple[int, int] | None:
        """Return the cursor as :meth:`get_cursor_coords` does, with *layout* already calculated."""
        if not hasattr(self._original_widget, "get_cursor_coords"):
            return None
        if (coords := self._original_widget.get_cursor_coords(layout.ow_size)) is None:
            return None
        col, row = coords
        return col, row + layout.row_offset

    def get_pref_col(self, size: tuple[int] | tuple[int, int]) -> int | Literal["left", "right"] | None:
        """Return the preferred column of the wrapped widget.

        :returns: ``None`` when the wrapped widget has no ``get_pref_col`` or no preferred column.
        """
        if not hasattr(self._original_widget, "get_pref_col"):
            return None
        ow_size = self._layout(size, True).ow_size
        col: int | Literal["left", "right"] | None = self._original_widget.get_pref_col(ow_size)
        return col

    def move_cursor_to_coords(
        self,
        size: tuple[int] | tuple[int, int],
        col: int | Literal["left", "right"],
        row: int,
    ) -> bool:
        """Move the cursor of the wrapped widget, with *row* taken past the bar row when the bar is on top.

        A row on the bar moves the cursor to the nearest row of the wrapped widget.

        :returns: what the wrapped widget returns, or ``True`` when it has no ``move_cursor_to_coords``.
        """
        if not hasattr(self._original_widget, "move_cursor_to_coords"):
            return True
        layout = self._layout(size, True)
        row = min(max(row - layout.row_offset, 0), max(0, self._ow_rows(layout, True) - 1))
        return typing.cast("bool", self._original_widget.move_cursor_to_coords(layout.ow_size, col, row))

    def mouse_event(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Handle a mouse event on the bar row, or pass it to the wrapped widget.

        On the bar row, by where the press of button 1 went::

            end marker      -> one step, as a notch of the horizontal wheel: what the wrapped widget returns;
                               the drag and release after it do nothing
            thumb or trough -> needs set_hscrollpos, else not handled;
                               a press on the thumb grabs it and scrolls nothing,
                               a press on the trough moves the thumb start to the pointer and grabs it there,
                               and the drag or release after either keeps the grabbed cell under the pointer

        A drag or release goes where its press went, so a drag started on the bar keeps moving the thumb
        over the wrapped rows.
        While a main loop runs, a release outside this widget ends the press too,
        through :meth:`MainLoop.subscribe_mouse_release`.
        The horizontal wheel on the bar row goes to the wrapped widget, on its row nearest to the bar.
        Other events on the bar row are not handled.
        Events on the wrapped rows go to the wrapped widget.
        A press on a blank cell of the bar row, beside the viewport, is not handled,
        and the drag and release after it do nothing.
        """
        return self._mouse_event_at(self._layout(size, focus), size, event, button, col, row, focus)

    def _mouse_event_at(
        self,
        layout: _HorizontalLayout,
        size: tuple[int] | tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Handle a mouse event as :meth:`mouse_event` does, with *layout* already calculated for *size*."""
        forward = getattr(self._original_widget, "mouse_event", None)
        if not layout.drawn:
            return False if forward is None else forward(size, event, button, col, row, focus)
        ow_rows = self._ow_rows(layout, focus)
        on_top = self._scrollbar_side == "top"
        cell = col - layout.start
        on_bar = row == (0 if on_top else ow_rows)
        # an end marker, or a blank cell beside the viewport, takes a press but never moves the thumb
        inert = on_bar and (not 0 <= cell < layout.width or layout.marker_step(cell) != 0)
        on_bar, on_marker, _follows = self._press.route(event, button, on_bar, inert)
        # a drag that leaves the wrapped rows, and a step from the bar, reach the wrapped row nearest to the bar
        nearest_row = 0 if on_top else max(0, ow_rows - 1)
        if on_marker and button == MouseButton.LEFT:
            if not is_mouse_press(event):
                return True  # the drag or release of a marker press, or of a press on a blank cell
            if not 0 <= cell < layout.width or not (step := layout.marker_step(cell)):
                return False
            # a marker press is a notch of the horizontal wheel, at the start of the viewport
            event, col = "mouse press", layout.start
            button = (MouseButton.WHEEL_LEFT if step < 0 else MouseButton.WHEEL_RIGHT).value
        if not on_bar or button in {MouseButton.WHEEL_LEFT, MouseButton.WHEEL_RIGHT}:
            ow_row = min(max(row - layout.row_offset, 0), max(0, ow_rows - 1)) if not on_bar else nearest_row
            return False if forward is None else forward(layout.ow_size, event, button, col, ow_row, focus)
        base = self.scrolling_base_widget
        if button != MouseButton.LEFT or not hasattr(base, "set_hscrollpos"):
            return False
        if (offset := self._press.thumb_target(event, cell, layout)) is not None:
            position = _pos_at_thumb_offset(offset, layout.posmax, layout.thumb_travel)
            base.set_hscrollpos(layout.ow_size, position, focus)
        return True
