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

"""Scrollable: a decoration that scrolls a FLOW or FIXED widget in a box."""

from __future__ import annotations

import contextlib
import typing

from urwid import _deprecation

from ..constants import Sizing
from ..widget import _InvalidatingAttribute
from ..widget_decoration import WidgetDecoration
from ._protocol import (
    SCROLL_LINE_DOWN,
    SCROLL_LINE_UP,
    SCROLL_PAGE_DOWN,
    SCROLL_PAGE_UP,
    SCROLL_TO_END,
    SCROLL_TO_TOP,
    ScrollableError,
    WrappedScrollWidget,
)

if typing.TYPE_CHECKING:
    from typing import Literal

    from urwid import CompositeCanvas

    from ..container import WidgetContainerListContentsMixin
    from ..widget import AbstractFlowWidget, AbstractWidget


class Scrollable(WidgetDecoration[WrappedScrollWidget]):
    """Widget decoration that makes a fixed or flow widget vertically scrollable.

    It is a box widget, and a flow widget as well with :attr:`flow` set.

    .. deprecated:: 5.3.0
        Setting ``automove_cursor_on_scroll`` on the wrapped container is deprecated.
        With it set, :meth:`render` moves the focus of the container to the first selectable child in view
        when the cursor of the container is scrolled out of view.
        Urwid has no replacement for it: an application that needs it sets the focus position of the container itself.
        This hook will be removed in version 7.0.
    """

    #: Whether this Scrollable reports FLOW sizing as well, around a FLOW widget; see :meth:`sizing`.
    flow = _InvalidatingAttribute[bool](default=False)

    def sizing(self) -> frozenset[Sizing]:
        """Return BOX, and FLOW as well when :attr:`flow` is set and the wrapped widget is a FLOW widget."""
        if self.flow and Sizing.FLOW in self._original_widget.sizing():
            return frozenset((Sizing.BOX, Sizing.FLOW))
        return frozenset((Sizing.BOX,))

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the rows of the wrapped widget at the width of *size*.

        A flow render shows all of them.

        :raises ScrollableError: the wrapped widget is not a FLOW widget.
        """
        ow = self._original_widget
        if Sizing.FLOW not in ow.sizing():
            raise ScrollableError(f"Not a flow widget: {ow!r}")
        return typing.cast("AbstractFlowWidget", ow).rows(size, focus)

    def _box_size(self, size: tuple[int] | tuple[int, int], focus: bool) -> tuple[int, int]:
        """Return *size* as a box size, giving a flow size the rows of the wrapped widget."""
        if len(size) == 1:
            return (size[0], self.rows(size, focus))
        return size

    def selectable(self) -> bool:
        """Return whether the widget accepts the input focus.

        Always ``True``, unless :attr:`delegate_selectable` is set: then what the wrapped widget returns.
        """
        return not self.delegate_selectable or self._original_widget.selectable()

    def __init__(
        self,
        widget: WrappedScrollWidget,
        force_forward_keypress: bool = False,
        *,
        delegate_selectable: bool = False,
        flow: bool = False,
    ) -> None:
        """Make a fixed or flow widget vertically scrollable.

        .. note::
            Focusable widgets are handled, including switching focus, but possibly not intuitively,
            depending on the arrangement of widgets.

            When switching focus to a widget that is ouside of the visible part of the original widget,
            the canvas scrolls up/down to the focused widget.

            It would be better to scroll until the next focusable widget is in sight first.
            But for that to work we must somehow obtain a list of focusable rows in the original canvas.

        :param widget: fixed or flow widget to scroll.
        :param force_forward_keypress: pass every key to *widget* first, even when it shows no cursor.
        :param delegate_selectable: take the input focus only when *widget* is selectable.
            A widget that is not, such as a :class:`Text`, then cannot be scrolled by keys.
        :param flow: report FLOW sizing as well, so that a container can lay the Scrollable out
            with the rows of *widget*; see :meth:`sizing`.

        :raises ValueError: *widget* is neither a FIXED nor a FLOW widget.
        :raises ValueError: *flow* is set and *widget* is not a FLOW widget.
        """
        widget_sizing = widget.sizing()
        if not widget_sizing & frozenset((Sizing.FIXED, Sizing.FLOW)):
            raise ValueError(f"Not a fixed or flow widget: {widget!r}")
        if flow and Sizing.FLOW not in widget_sizing:
            raise ValueError(f"Not a flow widget, which flow=True needs: {widget!r}")

        self._trim_top = 0
        self._scroll_action: str | None = None
        self._forward_keypress: bool | None = None
        # cursor of the wrapped widget at the last focused render; a different one is scrolled into view
        self._cursor_seen: tuple[int, int] | None = None
        self._rows_max_cached = 0
        # whether render() has warned that the wrapped widget sets automove_cursor_on_scroll
        self._automove_warned = False
        self.force_forward_keypress = force_forward_keypress
        # whether selectable() asks the wrapped widget instead of reporting True
        self.delegate_selectable = delegate_selectable
        super().__init__(widget)
        self.flow = flow

    def render(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        focus: bool = False,
    ) -> CompositeCanvas:
        """Render the wrapped widget, trimmed to the current scroll position.

        A flow *size* renders all the rows of the wrapped widget, so it never needs scrolling.

        :raises ScrollableError: *size* is a flow size and the wrapped widget is not a FLOW widget.
        """
        from urwid import canvas

        size = self._box_size(size, focus)
        maxcol, maxrow = size

        def automove_cursor() -> None:
            ch = 0
            last_hidden = False
            first_visible = False
            for pwi, (w, _o) in enumerate(
                typing.cast(
                    "WidgetContainerListContentsMixin[tuple[AbstractWidget, typing.Any]]",
                    ow,
                ).contents
            ):
                wcanv = w.render((maxcol,))

                if wh := wcanv.rows():
                    ch += wh

                if not last_hidden and ch >= self._trim_top:
                    last_hidden = True

                elif last_hidden:
                    if not first_visible:
                        first_visible = True

                    if not w.selectable():
                        continue

                    typing.cast(
                        "WidgetContainerListContentsMixin[tuple[AbstractWidget, typing.Any]]",
                        ow,
                    ).focus_position = pwi

                    st = None
                    nf = ow.focus
                    if hasattr(nf, "key_timeout"):
                        st = nf
                    elif (no := getattr(nf, "original_widget", None)) is not None:
                        if hasattr(no, "original_widget"):
                            st = no.original_widget
                        elif hasattr(no, "key_timeout"):
                            st = no

                    if st and hasattr(st, "key_timeout") and callable(getattr(st, "keypress", None)):
                        st.keypress(None, None)  # type: ignore[arg-type]  # Do not break legacy API

                    break

        # Render complete original widget
        ow = self._original_widget
        ow_size = self._get_original_widget_size(size)
        canv_full = ow.render(ow_size, focus)  # type: ignore[arg-type]

        # Make full canvas editable
        canv = canvas.CompositeCanvas(canv_full)
        canv_cols, canv_rows = canv.cols(), canv.rows()

        if canv_cols <= maxcol and (pad_width := maxcol - canv_cols) > 0:
            # Canvas is narrower than available horizontal space
            canv.pad_trim_left_right(0, pad_width)

        if canv_rows <= maxrow and (fill_height := maxrow - canv_rows) > 0:
            # Canvas is lower than available vertical space
            canv.pad_trim_top_bottom(0, fill_height)

        trim_top = self._resolve_trim_top(maxrow, canv_rows, canv_full.cursor)
        # A scroll key moves the view once: at the render that follows it.
        self._scroll_action = None
        if canv_full.cursor is not None:
            self._cursor_seen = canv_full.cursor
            self._forward_keypress = True

        if canv_cols <= maxcol and canv_rows <= maxrow:
            # Canvas is small enough to fit without trimming.
            return canv

        self._trim_top = trim_top

        # Trim canvas if necessary
        trim_end = canv_rows - maxrow - trim_top
        trim_right = canv_cols - maxcol
        if trim_top > 0:
            canv.trim(trim_top)
        if trim_end > 0:
            canv.trim_end(trim_end)
        if trim_right > 0:
            canv.pad_trim_left_right(0, -trim_right)

        # Disable cursor display if cursor is outside of visible canvas parts
        if canv.cursor is not None:
            # Pylint check acts here a bit weird.
            curscol, cursrow = canv.cursor  # pylint: disable=unpacking-non-sequence,useless-suppression
            if not (0 <= cursrow < maxrow and curscol < maxcol):
                canv.cursor = None

        # A widget with a cursor gets every key first, also while its cursor is scrolled out of view:
        # a key it handles moves the cursor, and the next render scrolls back to it.
        if canv_full.cursor is not None:
            # Reset cursor position on page/up down scrolling
            if canv.cursor is None and getattr(ow, "automove_cursor_on_scroll", False):
                if not self._automove_warned:
                    self._automove_warned = True
                    _deprecation.warn(
                        "Setting automove_cursor_on_scroll on the widget wrapped by Scrollable is deprecated. "
                        "There is no replacement: set the focus position of the container in the application instead.",
                        since="5.3.0",
                        removed_in="7.0",
                        category=PendingDeprecationWarning,
                    )
                with contextlib.suppress(Exception):
                    automove_cursor()

        else:
            # Original widget does not have a cursor, but may be selectable

            # FIXME: Using ow.selectable() is bad because the original
            # widget may be selectable because it's a container widget with
            # a key-grabbing widget that is scrolled out of view.
            # ow.selectable() returns True anyway because it doesn't know
            # how we trimmed our canvas.
            #
            # To fix this, we need to resolve ow.focus and somehow
            # ask canv whether it contains bits of the focused widget.  I
            # can't see a way to do that.
            self._forward_keypress = ow.selectable()

        return canv

    def keypress(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        key: str,
    ) -> str | None:
        """Offer the key to the wrapped widget first, then scroll by the key it returns.

        The wrapped widget gets the key when it has a cursor, also one scrolled out of view,
        when it is selectable and shows no cursor, and always with :attr:`force_forward_keypress`.
        A key it handles brings its cursor back into view at the next render.
        A scrolling key that would not move the view is returned, so that a container can move the focus instead.
        That is a key towards an end the view already shows, or any scrolling key while the content fits,
        which is always the case at a flow *size*.
        """
        from urwid.command_map import Command

        # Maybe offer key to original widget
        if self._forward_keypress or self.force_forward_keypress:
            ow = self._original_widget
            ow_size = self._get_original_widget_size(size)
            if (handled := ow.keypress(ow_size, key)) is not None:  # type: ignore[arg-type]
                key = handled
            else:
                # A handled key can change the text without moving the cursor, such as Delete.
                self._cursor_seen = None
                return None

        # Handle up/down, page up/down, etc.
        command_map = self._command_map
        if command_map[key] == Command.UP:
            action = SCROLL_LINE_UP
        elif command_map[key] == Command.DOWN:
            action = SCROLL_LINE_DOWN

        elif command_map[key] == Command.PAGE_UP:
            action = SCROLL_PAGE_UP
        elif command_map[key] == Command.PAGE_DOWN:
            action = SCROLL_PAGE_DOWN

        elif command_map[key] == Command.MAX_LEFT:  # 'home'
            action = SCROLL_TO_TOP
        elif command_map[key] == Command.MAX_RIGHT:  # 'end'
            action = SCROLL_TO_END

        else:
            return key

        if len(size) == 1:
            return key
        ow = self._original_widget
        cursor = None
        if hasattr(ow, "get_cursor_coords"):
            cursor = ow.get_cursor_coords(self._get_original_widget_size(size))
        rows = self.rows_max(size, True)
        # The key replaces a scroll still pending from an earlier key, so it is taken when it moves the view
        # from where it stands or from where the pending scroll would put it.
        pending = self._scroll_action
        positions = set()
        for candidate in (None, pending, action):
            self._scroll_action = candidate
            positions.add(self._resolve_trim_top(size[1], rows, cursor))
        if len(positions) == 1:
            self._scroll_action = pending
            return key

        self._invalidate()
        return None

    def mouse_event(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Forward a mouse event to the wrapped widget, adjusting the row for the current scroll position."""
        ow = self._original_widget
        if hasattr(ow, "mouse_event"):
            ow_size = self._get_original_widget_size(size)
            # render() keeps the position while the content fits, but draws the content from its first row.
            # A flow size always fits the content.
            if len(size) == 2 and self.rows_max(size, focus) > size[1]:
                row += self._trim_top
            return ow.mouse_event(
                ow_size,  # type: ignore[arg-type]
                event,
                button,
                col,
                row,
                focus,
            )

        return False

    def _resolve_trim_top(self, maxrow: int, rows: int, cursor: tuple[int, int] | None) -> int:
        """Return the rows to hide above the view, with the pending scroll action and a moved cursor applied.

        It changes no state, so that :meth:`get_cursor_coords` reports the position the next :meth:`render` draws.

        :param maxrow: rows of the view.
        :param rows: rows of the wrapped widget.
        :param cursor: cursor of the wrapped widget, ``None`` when it shows none.
        """
        if rows <= maxrow:
            return 0

        trim_top = self._trim_top
        if trim_top < 0:
            # Negative trim_top values use bottom of canvas as reference
            trim_top = rows - maxrow + trim_top + 1

        action = self._scroll_action
        if action == SCROLL_LINE_UP:
            trim_top -= 1
        elif action == SCROLL_LINE_DOWN:
            trim_top += 1
        elif action == SCROLL_PAGE_UP:
            trim_top -= maxrow - 1
        elif action == SCROLL_PAGE_DOWN:
            trim_top += maxrow - 1
        elif action == SCROLL_TO_TOP:
            trim_top = 0
        elif action == SCROLL_TO_END:
            trim_top = rows - maxrow

        # A cursor that moved since the last render is scrolled into view.
        # One that stayed, such as an Edit cursor on its last row when Down is pressed, lets the view scroll away.
        if cursor is not None and cursor != self._cursor_seen:
            _curscol, cursrow = cursor
            trim_top = min(max(trim_top, cursrow - maxrow + 1), cursrow)

        return max(0, min(rows - maxrow, trim_top))

    def _visible_trim_top(self, size: tuple[int] | tuple[int, int], cursor: tuple[int, int] | None) -> int:
        """Return the rows the next render at *size* hides above the view.

        A flow size hides none.
        """
        if len(size) == 1:
            return 0
        return self._resolve_trim_top(size[1], self.rows_max(size, True), cursor)

    def get_cursor_coords(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        """Return the cursor of the wrapped widget, moved up by the rows scrolled out of view.

        :returns: ``None`` when the wrapped widget has no ``get_cursor_coords``, no cursor,
            or its cursor is outside the view.
        """
        ow = self._original_widget
        if not hasattr(ow, "get_cursor_coords"):
            return None
        if (cursor := ow.get_cursor_coords(self._get_original_widget_size(size))) is None:
            return None
        col, row = cursor
        row -= self._visible_trim_top(size, cursor)
        maxcol, maxrow = self._box_size(size, True)
        if not (0 <= row < maxrow and col < maxcol):
            return None
        return col, row

    def get_pref_col(self, size: tuple[int] | tuple[int, int]) -> int | Literal["left", "right"] | None:
        """Return the preferred column of the wrapped widget.

        :returns: ``None`` when the wrapped widget has no ``get_pref_col`` or no preferred column.
        """
        ow = self._original_widget
        if not hasattr(ow, "get_pref_col"):
            return None
        return typing.cast(
            "int | Literal['left', 'right'] | None",
            ow.get_pref_col(self._get_original_widget_size(size)),
        )

    def move_cursor_to_coords(
        self,
        size: tuple[int] | tuple[int, int],
        col: int | Literal["left", "right"],
        row: int,
    ) -> bool:
        """Move the cursor of the wrapped widget to *col* and the view row *row*.

        :returns: what the wrapped widget returns, or ``True`` when it has no ``move_cursor_to_coords``.
        """
        ow = self._original_widget
        if not hasattr(ow, "move_cursor_to_coords"):
            return True
        # The moved cursor lands inside the view as it stands, so the next render keeps that view.
        trim_top = self._visible_trim_top(size, None)
        return typing.cast(
            "bool",
            ow.move_cursor_to_coords(self._get_original_widget_size(size), col, row + trim_top),
        )

    def _get_original_widget_size(
        self,
        size: tuple[int] | tuple[int, int],
    ) -> tuple[int] | tuple[()]:
        """
        Return the size to render the wrapped widget with.

        :raises ScrollableError: the wrapped widget supports neither FLOW nor FIXED sizing.
        """
        ow = self._original_widget
        sizing = ow.sizing()
        if Sizing.FLOW in sizing:
            return (size[0],)
        if Sizing.FIXED in sizing:
            return ()
        raise ScrollableError(f"{ow!r} sizing is not supported")

    def get_scrollpos(self, size: tuple[int, int] | None = None, focus: bool = False) -> int:
        """Return the current scrolling position.

        Lower limit is 0, upper limit is the maximum number of rows with the given maxcol minus maxrow.

        ..note::
            The returned value may be too low or too high if the position has
            changed but the widget wasn't rendered yet.
        """
        return self._trim_top

    def set_scrollpos(self, position: typing.SupportsInt) -> None:
        """Set scrolling position.

        If `position` is positive it is interpreted as lines from the top.
        If `position` is negative it is interpreted as lines from the bottom.

        Values that are too high or too low values are automatically adjusted during rendering.
        """
        self._trim_top = int(position)
        self._invalidate()

    def rows_max(self, size: tuple[int, int] | None = None, focus: bool = False) -> int:
        """Return the number of rows for `size`.

        If `size` is not given, the currently rendered number of rows is returned.

        :raises ScrollableError: the wrapped widget is neither a FLOW nor a FIXED widget.
        """
        if size is not None:
            ow = self._original_widget
            ow_size = self._get_original_widget_size(size)
            sizing = ow.sizing()
            if Sizing.FIXED in sizing:
                self._rows_max_cached = ow.pack(ow_size, focus)[1]  # type: ignore[arg-type]
            elif Sizing.FLOW in sizing:
                self._rows_max_cached = typing.cast("AbstractFlowWidget", ow).rows(
                    typing.cast("tuple[int]", ow_size),
                    focus,
                )
            else:
                raise ScrollableError(f"Not a flow/fixed widget: {self._original_widget!r}")
        return self._rows_max_cached
