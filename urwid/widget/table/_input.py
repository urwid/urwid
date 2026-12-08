"""Rendering, keys and mouse of :class:`Table`."""

# The layout, its rows and their table keep one set of bookkeeping between them through their protected members.
# pylint: disable=protected-access

from __future__ import annotations

import sys
import typing
from typing import Literal

from urwid import signals
from urwid.canvas import CanvasCombine, CanvasJoin, CompositeCanvas, SolidCanvas
from urwid.command_map import Command

from .. import _overflow
from ..constants import MouseButton
from ..scrollable import SCROLLBAR_LEFT
from ._sort import _TableSort

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable

    from urwid.canvas import Canvas

    from ._common import _Arrangement
    from ._row import TableRow


class _TableInput(_TableSort):
    """Rendering, keys and mouse of :class:`Table`."""

    _overflow_wheel_step: int

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the header, body and footer rows, at most :attr:`max_rows` of body, and the horizontal bar row.

        Without :attr:`max_rows` every row is measured.
        """
        return self._content_rows(size, focus) + (self._drawn_hbar(size, focus) is not None)

    def pack(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int] = (),
        focus: bool = False,
    ) -> tuple[int, int]:
        """Return the natural width and the rows at it for ``()``, as :meth:`Widget.pack` does otherwise."""
        if not size:
            maxcol = self._natural_width()
            return maxcol, self.rows((maxcol,), focus)
        return super().pack(size, focus)

    def render(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool = False,
    ) -> Canvas:
        """Render the header, the rows and the footer, top to bottom, and the horizontal bar when it is drawn.

        While the header has the focus, it is rendered with *focus* and the rows without it.
        """
        if (drawn := self._drawn_hbar(size, focus)) is not None:
            bar, bar_size, layout = drawn
            return bar._render_at(layout, bar_size, focus)
        return self._render(size, focus, self._overflow_markers)

    def _render(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool,
        markers: tuple[str, str] | None,
    ) -> Canvas:
        """Render the table with *markers* as the overflow markers, as :meth:`render` describes."""
        arrangement = self._arrange(size)
        maxcol, content, hrows, frows, body_rows, bar, _screen, _visible, _frozen = arrangement
        header_column = self._header_target(arrangement, markers) if self._header_focused else None

        def edge(row: TableRow, rows: int, row_focus: bool = False) -> CompositeCanvas:
            """Render *row* over the scrollbar column, cut to *rows* rows."""
            canvas = CompositeCanvas(row.render((content,), row_focus))
            if bar and self._bar is not None:
                if self._bar.scrollbar_side == SCROLLBAR_LEFT:
                    canvas.pad_trim_left_right(maxcol - content, 0)
                else:
                    canvas.pad_trim_left_right(0, maxcol - content)
            if canvas.rows() > rows:
                canvas.trim_end(canvas.rows() - rows)
            return canvas

        combine: list[tuple[Canvas, Hashable, bool]] = []
        if self._header is not None and hrows:
            if header_column is None:
                combine.append((edge(self._header, hrows), "header", False))
            else:
                if self._header.focus_position != header_column:
                    self._header.focus_position = header_column
                header = edge(self._header, hrows, focus)
                if focus:
                    header.cursor = self._header_cursor(arrangement, header_column)
                combine.append((header, "header", True))
        if self._rows and body_rows != 0:
            widget, body_size = self._body_widget_size(maxcol, body_rows, bar)
            body_focus = focus and header_column is None
            combine.append((widget.render(body_size, body_focus), "body", header_column is None))
        elif body_rows:
            combine.append((SolidCanvas(" ", maxcol, body_rows), "body", False))
        if self._footer is not None and frows:
            combine.append((edge(self._footer, frows), "footer", False))
        if not combine:
            return SolidCanvas(" ", arrangement.screen, 0)
        canvas = CanvasCombine(combine)
        if (view := self._scroll_view(arrangement, markers)) is None:
            return canvas
        return self._render_view(canvas, arrangement, view, markers)

    def _render_view(
        self,
        canvas: Canvas,
        arrangement: _Arrangement,
        view: _overflow.View,
        markers: tuple[str, str] | None,
    ) -> Canvas:
        """Cut the part of *view* out of *canvas*, rendered at the width the columns are laid out at.

        The scrollbar and the frozen columns keep their place,
        and an overflow marker fills each edge of the scrolling columns with columns hidden past it.
        """
        rows = canvas.rows()
        if not arrangement.screen:
            return SolidCanvas(" ", 0, rows)
        lead = self._scrollbar_lead(arrangement)
        trail = arrangement.maxcol - lead - arrangement.content
        frozen = arrangement.frozen
        right = arrangement.visible - view.left - view.width
        left_marker, right_marker = markers or ("", "")

        def part(start: int, width: int) -> Canvas:
            """Return the *width* columns of *canvas* from column *start*."""
            piece = CompositeCanvas(canvas)
            piece.pad_trim_left_right(-start, start + width - arrangement.maxcol)
            return piece

        # a part of no width is left out: a canvas cannot be cut to no columns, and a marker of no width is not drawn
        parts: list[tuple[Callable[[], Canvas], bool, int]] = [
            (lambda: part(0, lead), False, lead),
            (lambda: part(lead, frozen), False, frozen),
            (lambda: _overflow.render_marker(left_marker, rows, None), False, view.left - frozen),
            (lambda: part(lead + view.offset, view.width), True, view.width),
            (lambda: _overflow.render_marker(right_marker, rows, None), False, right),
            (lambda: part(lead + arrangement.content, trail), False, trail),
        ]
        joined = CanvasJoin((make(), None, focus, width) for make, focus, width in parts if width)
        cursor = canvas.cursor
        joined.cursor = (
            None
            if cursor is None or (col := self._screen_col(arrangement, view, cursor[0])) is None
            else (col, cursor[1])
        )
        return joined

    def keypress(self, size: tuple[()] | tuple[int] | tuple[int, int], key: str) -> str | None:
        """Pass the key to the rows; send ``"activate"`` for an ``activate`` command they leave unhandled.

        While the header of a sortable table has the focus, the key goes to the header instead,
        as the class description says.
        :kbd:`left` and :kbd:`right` that the rows leave unhandled scroll columns that scroll.

        :returns: ``None`` if the rows, the header or a handler handled the key, otherwise the key.
            A handler handles the key by returning a true value.
        """
        if (drawn := self._drawn_hbar(size, True)) is not None:
            unhandled = self._keypress(drawn[2].ow_size, key, None)
        else:
            unhandled = self._keypress(size, key, self._overflow_markers)
        self._rows._focus_settled()
        return unhandled

    def _keypress(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        key: str,
        markers: tuple[str, str] | None,
    ) -> str | None:
        """Handle *key* with *markers* as the overflow markers, as :meth:`keypress` describes."""
        if self._header_focused:
            arrangement = self._arrange(size)
            if (column := self._header_target(arrangement, markers)) is not None:
                return self._header_keypress(arrangement, column, key)
            self._end_header_focus()
        if (body := self._body_call_size(size)) is None:
            return key
        widget, body_size, arrangement = body
        if (unhandled := widget.keypress(body_size, key)) is None:
            return None
        command = self._command_map[unhandled]
        if command == Command.ACTIVATE:
            position = self._rows._focus_row()[1]
            if position is not None and signals.emit_signal(self, "activate", self, position):
                return None
        elif (
            command == Command.UP
            and self._sortable
            and (column := self._header_target(arrangement, markers)) is not None
        ):
            if self._header_column is None:
                self._header_column = column
            self._header_focused = True
            self._invalidate()
            return None
        elif (
            command in {Command.LEFT, Command.RIGHT}
            and (view := self._scroll_view(arrangement, markers)) is not None
            and self._scroll_by(arrangement, view, 1 if command == Command.RIGHT else -1)
        ):
            return None
        return unhandled

    def _header_keypress(self, arrangement: _Arrangement, column: int, key: str) -> str | None:
        """Handle *key* while the header has the focus, shown on the visible *column*."""
        command = self._command_map[key]
        if command in {Command.LEFT, Command.RIGHT}:
            visible = list(self._layout._column_spans(arrangement.content))
            position = visible.index(column) + (1 if command == Command.RIGHT else -1)
            if not 0 <= position < len(visible):
                return key
            self._header_column = visible[position]
            self._invalidate()
            return None
        if command == Command.ACTIVATE:
            self._header_column = column
            return None if signals.emit_signal(self, "header activated", self, column) else key
        if command == Command.DOWN or (self._select_navigation and command == Command.SELECT_NEXT):
            self._end_header_focus()
            return None
        return key

    def mouse_event(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Pass the event to the rows; the footer takes no mouse events.

        The header takes none either, except a press of button 1 on a label of a sortable table,
        which focuses that label when the table has rows and sends ``"header activated"``.
        A press of button 1 on the rows gives the focus back to them.
        While the columns scroll, a press of button 1 on an overflow marker scrolls them by a column,
        and a notch of the horizontal mouse wheel, or of the vertical wheel with :kbd:`shift`,
        by *overflow_wheel_step* columns.
        The header and the rows get any other event at the column they are laid out at.
        Any other event on a marker goes to the shown column next to it.

        :returns: whether the rows, a ``"header activated"`` handler or the scrolling handled the event.
        """
        if (drawn := self._drawn_hbar(size, focus)) is not None:
            bar, bar_size, layout = drawn
            handled = bar._mouse_event_at(layout, bar_size, event, button, col, row, focus)
        else:
            handled = self._mouse_event(size, event, button, col, row, focus, self._overflow_markers)
        self._rows._focus_settled()
        return handled

    def _mouse_event(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
        markers: tuple[str, str] | None,
    ) -> bool | None:
        """Handle a mouse event with *markers* as the overflow markers, as :meth:`mouse_event` describes."""
        if self._overflow == "scroll":
            arrangement = self._arrange(size)
            if (view := self._scroll_view(arrangement, markers)) is not None:
                if (event == "mouse press" and button in {MouseButton.WHEEL_LEFT, MouseButton.WHEEL_RIGHT}) or (
                    event == "shift mouse press" and button in {MouseButton.WHEEL_UP, MouseButton.WHEEL_DOWN}
                ):
                    step: Literal[-1, 1] = 1 if button in {MouseButton.WHEEL_RIGHT, MouseButton.WHEEL_DOWN} else -1
                    scrolled = False
                    for _ in range(self._overflow_wheel_step):
                        if not self._scroll_by(arrangement, view, step):
                            break
                        scrolled = True
                        if (view := self._scroll_view(arrangement, markers)) is None:
                            raise AssertionError("scrolling the columns cannot make them fit")
                    return scrolled
                lead = self._scrollbar_lead(arrangement)
                place = col - lead
                if place >= arrangement.visible:
                    col += arrangement.content - arrangement.visible
                elif place >= arrangement.frozen:
                    if not view.left <= place < view.left + view.width:
                        if event == "mouse press" and button == 1:
                            self._scroll_by(arrangement, view, -1 if place < view.left else 1)
                            return True
                        # any other event, such as the vertical wheel or a drag, goes to the column next to it
                        place = min(max(place, view.left), view.left + view.width - 1)
                    col = lead + view.offset + place - view.left
        if self._sortable:
            arrangement = self._arrange(size)
            if row < arrangement.header_rows:
                return self._header_click(arrangement, event, button, col)
            if self._header_focused and self._header_target(arrangement, markers) is None:
                self._end_header_focus()
        if (body := self._body_call_size(size)) is None:
            return False
        widget, body_size, arrangement = body
        row -= arrangement.header_rows
        if row < 0:
            return False
        if arrangement.footer_rows:
            if (body_rows := arrangement.body_rows) is None:
                body_rows = self._body_rows(arrangement.content, sys.maxsize)
            if row >= body_rows:
                return False
        if event == "mouse press" and button == 1:
            self._end_header_focus()
        return widget.mouse_event(body_size, event, button, col, row, focus)

    def _header_click(self, arrangement: _Arrangement, event: str, button: int, col: int) -> bool:
        """Handle a mouse event on the header of a sortable table, *col* screen columns from its left edge."""
        if event != "mouse press" or button != 1:
            return False
        if arrangement.bar and self._bar is not None and self._bar.scrollbar_side == SCROLLBAR_LEFT:
            col -= arrangement.maxcol - arrangement.content
        column = next(
            (
                index
                for index, (start, width) in self._layout._column_spans(arrangement.content).items()
                if start <= col < start + width
            ),
            None,
        )
        if column is None:
            return False
        if self._rows:
            self._header_column = column
            self._header_focused = True
            self._invalidate()
        return signals.emit_signal(self, "header activated", self, column)

    def get_cursor_coords(self, size: tuple[()] | tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        """Return the cursor coordinates of the focused row, below the header, or of the focused header label.

        It is ``None`` while the columns scroll it out of view.
        """
        if (drawn := self._drawn_hbar(size, True)) is not None:
            return drawn[0]._cursor_at(drawn[2])
        return self._cursor_coords(size, self._overflow_markers)

    def _cursor_coords(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        markers: tuple[str, str] | None,
    ) -> tuple[int, int] | None:
        """Return the cursor with *markers* as the overflow markers, as :meth:`get_cursor_coords` describes."""
        arrangement = self._arrange(size)
        if self._header_focused and (column := self._header_target(arrangement, markers)) is not None:
            coords: tuple[int, int] | None = self._header_cursor(arrangement, column)
        elif (body := self._body_call_size(size)) is None:
            return None
        else:
            widget, body_size, arrangement = body
            if (coords := widget.get_cursor_coords(body_size)) is not None:
                coords = coords[0], coords[1] + arrangement.header_rows
        if coords is None or (view := self._scroll_view(arrangement, markers)) is None:
            return coords
        col = self._screen_col(arrangement, view, coords[0])
        return None if col is None else (col, coords[1])
