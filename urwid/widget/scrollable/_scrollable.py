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

"""Scrollable: a decoration that scrolls a FLOW or FIXED widget in a box, and a wider FIXED widget sideways."""

from __future__ import annotations

import contextlib
import typing

from urwid import _deprecation

from ..constants import MouseButton, Sizing
from ..widget import _InvalidatingAttribute
from ..widget_decoration import WidgetDecoration, WidgetError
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
    from ..widget import AbstractFixedWidget, AbstractFlowWidget, AbstractWidget


class Scrollable(WidgetDecoration[WrappedScrollWidget]):
    """Widget decoration that makes a fixed or flow widget scrollable.

    It is a box widget, and a flow widget as well with :attr:`flow` set.

    A FIXED widget wider than the view, such as a :class:`BigText`, also scrolls sideways.
    The Scrollable supports :class:`~urwid.widget.scrollable.SupportsHorizontalScroll`
    for a :class:`HorizontalScrollBar` around it.
    A FLOW widget is rendered at the width of the view, so it never scrolls sideways.
    With :attr:`natural_width` set, it is rendered at its natural width instead, as ``pack(())`` reports it,
    so long lines scroll sideways rather than wrap.
    While the content is wider than the view:

    - :kbd:`left` and :kbd:`right` that the wrapped widget returns scroll by a column.
      A key that would not move the view, such as one at the end of the content, is returned.
    - A notch of the horizontal mouse wheel, or of the vertical wheel with :kbd:`shift`, scrolls by a column.

    A cursor of the wrapped widget is scrolled into view in both directions when it moves or the view changes size.
    A cursor that stays where it is lets the view scroll away from it.

    :kbd:`page up` and :kbd:`page down` that the wrapped widget returns scroll the view by a page.
    With :attr:`page_keys` set to ``"cursor"`` they move the cursor of the wrapped widget by a page instead,
    as a text editor does, and the view moves by the same rows, so the cursor keeps its row on the screen.

    .. deprecated:: 5.3.0
        Setting ``automove_cursor_on_scroll`` on the wrapped container is deprecated.
        With it set, :meth:`render` moves the focus of the container to the first selectable child in view
        when the cursor of the container is scrolled out of view.
        Urwid has no replacement for it: an application that needs it sets the focus position of the container itself.
        This hook will be removed in version 7.0.
    """

    #: Whether this Scrollable reports FLOW sizing as well, around a FLOW widget; see :meth:`sizing`.
    flow = _InvalidatingAttribute[bool](default=False)
    #: Whether a FLOW widget is rendered at the width of its ``pack(())``, at least the view width.
    natural_width = _InvalidatingAttribute[bool](default=False)

    def sizing(self) -> frozenset[Sizing]:
        """Return BOX, and FLOW as well when :attr:`flow` is set and the wrapped widget is a FLOW widget."""
        if self.flow and Sizing.FLOW in self._original_widget.sizing():
            return frozenset((Sizing.BOX, Sizing.FLOW))
        return frozenset((Sizing.BOX,))

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the rows of the wrapped widget at the width it is rendered at within *size*.

        A flow render shows all of them.

        :raises ScrollableError: the wrapped widget is not a FLOW widget.
        :raises ScrollableError: :attr:`natural_width` is set and ``pack(())`` of the wrapped widget raises
            :exc:`WidgetError`.
        """
        ow = self._original_widget
        if Sizing.FLOW not in ow.sizing():
            raise ScrollableError(f"Not a flow widget: {ow!r}")
        ow_size = typing.cast("tuple[int]", self._get_original_widget_size(size, focus))
        return typing.cast("AbstractFlowWidget", ow).rows(ow_size, focus)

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
        natural_width: bool = False,
        page_keys: Literal["view", "cursor"] = "view",
    ) -> None:
        """Make a fixed or flow widget scrollable.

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
        :param natural_width: render a FLOW *widget* at its natural width, so that long lines scroll sideways;
            see :attr:`natural_width`.
            A FIXED-only *widget* is always rendered at its natural width.
        :param page_keys: what :kbd:`page up` and :kbd:`page down` move, the view or the cursor;
            see :attr:`page_keys`.

        :raises ValueError: *widget* is neither a FIXED nor a FLOW widget.
        :raises ValueError: *flow* is set and *widget* is not a FLOW widget.
        :raises ValueError: *page_keys* is neither ``"view"`` nor ``"cursor"``.
        """
        widget_sizing = widget.sizing()
        if not widget_sizing & frozenset((Sizing.FIXED, Sizing.FLOW)):
            raise ValueError(f"Not a fixed or flow widget: {widget!r}")
        if flow and Sizing.FLOW not in widget_sizing:
            raise ValueError(f"Not a flow widget, which flow=True needs: {widget!r}")

        self._trim_top = 0
        # content columns hidden left of the view
        self._trim_left = 0
        self._scroll_action: str | None = None
        self._forward_keypress: bool | None = None
        # cursor of the wrapped widget at the last focused render; a different one is scrolled into view
        self._cursor_seen: tuple[int, int] | None = None
        # view size of that render, read only while _cursor_seen is set; at another size the cursor counts as moved
        self._size_seen = (0, 0)
        self._rows_max_cached = 0
        # whether render() has warned that the wrapped widget sets automove_cursor_on_scroll
        self._automove_warned = False
        self.force_forward_keypress = force_forward_keypress
        self._page_keys: Literal["view", "cursor"] = "view"
        self.page_keys = page_keys
        # whether selectable() asks the wrapped widget instead of reporting True
        self.delegate_selectable = delegate_selectable
        super().__init__(widget)
        self.flow = flow
        self.natural_width = natural_width

    @property
    def page_keys(self) -> Literal["view", "cursor"]:
        """What :kbd:`page up` and :kbd:`page down` move.

        ``"view"`` scrolls the view by a page.
        ``"cursor"`` moves the cursor of the wrapped widget by a page, to the row a page up or down,
        or to the first or the last row when that is closer, at the column a vertical move keeps.
        The view moves by the same rows, within the content.
        A key with the cursor already on that first or last row is returned.
        A wrapped widget that shows no cursor, or has no ``get_pref_col`` and ``move_cursor_to_coords``,
        scrolls the view as with ``"view"``, and so does one that refuses the row, such as an :class:`Edit`
        for a row of its caption or a :class:`Pile` for a row of a widget that is not selectable.

        :raises ValueError: on assignment, the value is neither ``"view"`` nor ``"cursor"``.
        """
        return self._page_keys

    @page_keys.setter
    def page_keys(self, value: Literal["view", "cursor"]) -> None:
        if value not in {"view", "cursor"}:
            raise ValueError(f"page_keys must be 'view' or 'cursor', not {value!r}")
        self._page_keys = value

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
        ow_size = self._get_original_widget_size(size, focus)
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
        trim_left = self._resolve_trim_left(maxcol, canv_cols, canv_full.cursor)
        # A scroll key moves the view once: at the render that follows it.
        self._scroll_action = None
        # Decided before the early return below, so that content which fits the view gets its keys as well.
        # A widget with a cursor gets every key first, also while its cursor is scrolled out of view:
        # a key it handles moves the cursor, and the next render scrolls back to it.
        if canv_full.cursor is not None:
            self._cursor_seen = canv_full.cursor
            self._size_seen = (maxcol, maxrow)
            self._forward_keypress = True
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

        if canv_cols <= maxcol and canv_rows <= maxrow:
            # Canvas is small enough to fit without trimming.
            return canv

        self._trim_top = trim_top
        self._trim_left = trim_left

        # Trim canvas if necessary
        trim_end = canv_rows - maxrow - trim_top
        trim_right = canv_cols - maxcol - trim_left
        if trim_top > 0:
            canv.trim(trim_top)
        if trim_end > 0:
            canv.trim_end(trim_end)
        if trim_left > 0 or trim_right > 0:
            canv.pad_trim_left_right(-trim_left, -trim_right)

        # Disable cursor display if cursor is outside of visible canvas parts
        if canv.cursor is not None:
            # Pylint check acts here a bit weird.
            curscol, cursrow = canv.cursor  # pylint: disable=unpacking-non-sequence,useless-suppression
            if not (0 <= cursrow < maxrow and 0 <= curscol < maxcol):
                canv.cursor = None

        # Reset cursor position on page/up down scrolling
        if canv_full.cursor is not None and canv.cursor is None and getattr(ow, "automove_cursor_on_scroll", False):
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

        return canv

    def keypress(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        key: str,
    ) -> str | None:
        """Offer the key to the wrapped widget first, then scroll by the key it returns.

        The wrapped widget gets the key when it has a cursor, also one scrolled out of view,
        when it is selectable and shows no cursor, and always with :attr:`force_forward_keypress`.
        Before the first render, a selectable wrapped widget gets the key.
        A key it handles brings its cursor back into view at the next render.
        A scrolling key that would not move the view is returned, so that a container can move the focus instead.
        That is a key towards an end the view already shows, or any scrolling key while the content fits,
        which is always the case at a flow *size*.
        With :attr:`page_keys` set to ``"cursor"``, :kbd:`page up` and :kbd:`page down` move the cursor instead,
        and are returned when the cursor is already on the first or the last row.
        :kbd:`left` and :kbd:`right` scroll the columns, as the class documentation describes.
        """
        from urwid.command_map import Command

        # Maybe offer key to original widget
        ow = self._original_widget
        forward = ow.selectable() if self._forward_keypress is None else self._forward_keypress
        if forward or self.force_forward_keypress:
            ow_size = self._get_original_widget_size(size, True)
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

        elif command_map[key] in {Command.LEFT, Command.RIGHT}:
            step = 1 if command_map[key] == Command.RIGHT else -1
            return None if self._scroll_columns(size, step, True) else key

        else:
            return key

        if len(size) == 1:
            return key
        if self._page_keys == "cursor" and action in {SCROLL_PAGE_UP, SCROLL_PAGE_DOWN}:
            moved = self._page_cursor(size, -1 if action == SCROLL_PAGE_UP else 1)
            if moved is not None:
                return None if moved else key
        cursor = self._ow_cursor(size)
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
        """Forward a mouse event to the wrapped widget, adjusting the row and the column for the scroll position.

        While the content is wider than the view, a notch of the horizontal wheel,
        or of the vertical wheel with :kbd:`shift`, scrolls the columns instead.

        :returns: what the wrapped widget returns, ``False`` when it has no ``mouse_event``,
            and for a wheel notch that scrolls the columns, whether they moved.
        """
        # Content no wider than the view does not scroll sideways, so the wrapped widget gets the notch.
        if (
            (event == "mouse press" and button in {MouseButton.WHEEL_LEFT, MouseButton.WHEEL_RIGHT})
            or (event == "shift mouse press" and button in {MouseButton.WHEEL_UP, MouseButton.WHEEL_DOWN})
        ) and self.cols_max(size, focus) > size[0]:
            step = 1 if button in {MouseButton.WHEEL_RIGHT, MouseButton.WHEEL_DOWN} else -1
            return self._scroll_columns(size, step, focus)
        ow = self._original_widget
        if hasattr(ow, "mouse_event"):
            ow_size = self._get_original_widget_size(size, focus)
            # render() keeps the position while the content fits, but draws the content from its first row.
            # A flow size always fits the content.
            if len(size) == 2 and self.rows_max(size, focus) > size[1]:
                row += self._trim_top
            if self.cols_max(size, focus) > size[0]:
                col += self._trim_left
            return ow.mouse_event(
                ow_size,  # type: ignore[arg-type]
                event,
                button,
                col,
                row,
                focus,
            )

        return False

    def _page_cursor(self, size: tuple[int, int], step: int) -> bool | None:
        """Move the cursor of the wrapped widget, and the view with it, by a page in the direction of *step*.

        :returns: whether the cursor moved, ``False`` when it is already on the first or the last row,
            or ``None`` when the wrapped widget shows no cursor, cannot move it or refuses the row,
            and the view scrolls instead.
        """
        ow = self._original_widget
        cursor = self._ow_cursor(size)
        if cursor is None or not hasattr(ow, "move_cursor_to_coords") or not hasattr(ow, "get_pref_col"):
            return None
        maxrow = size[1]
        rows = self.rows_max(size, True)
        col, row = cursor
        target = min(max(row + step * max(1, maxrow - 1), 0), rows - 1)
        if target == row:
            return False
        ow_size = self._get_original_widget_size(size, True)
        pref_col = ow.get_pref_col(ow_size)
        trim_top = self._resolve_trim_top(maxrow, rows, cursor)
        if not ow.move_cursor_to_coords(ow_size, col if pref_col is None else pref_col, target):
            return None
        self._trim_top = max(0, min(rows - maxrow, trim_top + target - row))
        self._scroll_action = None
        self._invalidate()
        return True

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
            trim_top -= max(1, maxrow - 1)
        elif action == SCROLL_PAGE_DOWN:
            trim_top += max(1, maxrow - 1)
        elif action == SCROLL_TO_TOP:
            trim_top = 0
        elif action == SCROLL_TO_END:
            trim_top = rows - maxrow

        # A cursor that moved since the last render, or was seen in a view of another height, is scrolled into view.
        # One that stayed, such as an Edit cursor on its last row when Down is pressed, lets the view scroll away.
        if cursor is not None and (cursor != self._cursor_seen or maxrow != self._size_seen[1]):
            _curscol, cursrow = cursor
            trim_top = min(max(trim_top, cursrow - maxrow + 1), cursrow)

        # a view without rows keeps one row to trim from the end: a canvas cannot be trimmed whole from the top
        return max(0, min(rows - max(1, maxrow), trim_top))

    def _resolve_trim_left(self, maxcol: int, cols: int, cursor: tuple[int, int] | None) -> int:
        """Return the columns to hide left of the view, with a moved cursor scrolled into view.

        It changes no state, as :meth:`_resolve_trim_top` does not.

        :param maxcol: columns of the view.
        :param cols: columns of the wrapped widget.
        :param cursor: cursor of the wrapped widget, ``None`` when it shows none.
        """
        if cols <= maxcol:
            return 0
        trim_left = self._trim_left
        if cursor is not None and (cursor != self._cursor_seen or maxcol != self._size_seen[0]):
            curscol, _cursrow = cursor
            trim_left = min(max(trim_left, curscol - maxcol + 1), curscol)
        return max(0, min(cols - maxcol, trim_left))

    def _ow_cursor(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        """Return the cursor of the wrapped widget, ``None`` when it has none or no ``get_cursor_coords``."""
        ow = self._original_widget
        if not hasattr(ow, "get_cursor_coords"):
            return None
        return typing.cast(
            "tuple[int, int] | None",
            ow.get_cursor_coords(self._get_original_widget_size(size, True)),
        )

    def _scroll_columns(self, size: tuple[int] | tuple[int, int], step: int, focus: bool) -> bool:
        """Scroll the columns by *step* from the position the next render draws.

        A step that would not move the view changes nothing.
        That is a step past the end of the content, a step while the content fits,
        and a step that a moved cursor, scrolled into view, would undo.

        :returns: whether the view moves.
        """
        stored = self._trim_left
        position = self.get_hscrollpos(size, focus)
        self.set_hscrollpos(size, position + step, focus)
        if self.get_hscrollpos(size, focus) != position:
            return True
        self._trim_left = stored
        return False

    def _visible_trim_top(self, size: tuple[int] | tuple[int, int], cursor: tuple[int, int] | None) -> int:
        """Return the rows the next render at *size* hides above the view.

        A flow size hides none.
        """
        if len(size) == 1:
            return 0
        return self._resolve_trim_top(size[1], self.rows_max(size, True), cursor)

    def get_cursor_coords(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        """Return the cursor of the wrapped widget, moved by the rows and the columns scrolled out of view.

        :returns: ``None`` when the wrapped widget has no ``get_cursor_coords``, no cursor,
            or its cursor is outside the view.
        """
        if (cursor := self._ow_cursor(size)) is None:
            return None
        col, row = cursor
        row -= self._visible_trim_top(size, cursor)
        col -= self._resolve_trim_left(size[0], self.cols_max(size, True), cursor)
        maxcol, maxrow = self._box_size(size, True)
        if not (0 <= row < maxrow and 0 <= col < maxcol):
            return None
        return col, row

    def get_pref_col(self, size: tuple[int] | tuple[int, int]) -> int | Literal["left", "right"] | None:
        """Return the preferred column of the wrapped widget, moved by the columns scrolled out of view.

        :returns: ``None`` when the wrapped widget has no ``get_pref_col`` or no preferred column.
        """
        ow = self._original_widget
        if not hasattr(ow, "get_pref_col"):
            return None
        pref_col = typing.cast(
            "int | Literal['left', 'right'] | None",
            ow.get_pref_col(self._get_original_widget_size(size, True)),
        )
        if isinstance(pref_col, int):
            return pref_col - self.get_hscrollpos(size, True)
        return pref_col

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
        if isinstance(col, int):
            col += self._resolve_trim_left(size[0], self.cols_max(size, True), None)
        return typing.cast(
            "bool",
            ow.move_cursor_to_coords(self._get_original_widget_size(size, True), col, row + trim_top),
        )

    def _get_original_widget_size(
        self,
        size: tuple[int] | tuple[int, int],
        focus: bool = False,
    ) -> tuple[int] | tuple[()]:
        """Return the size to render the wrapped widget with.

        A FLOW widget gets the width of *size*.
        With :attr:`natural_width` it gets the width of its ``pack(())`` instead, when that is wider.
        A widget that is FIXED only gets ``()``.

        :raises ScrollableError: the wrapped widget supports neither FLOW nor FIXED sizing.
        :raises ScrollableError: :attr:`natural_width` is set and ``pack(())`` of the wrapped widget raises
            :exc:`WidgetError`.
        """
        ow = self._original_widget
        sizing = ow.sizing()
        if Sizing.FLOW in sizing:
            if not self.natural_width:
                return (size[0],)
            try:
                width = ow.pack((), focus)[0]  # type: ignore[arg-type]
            except WidgetError as exc:
                raise ScrollableError(f"natural_width needs a widget that answers pack(()), not {ow!r}") from exc
            return (max(size[0], width),)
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
        :raises ScrollableError: :attr:`natural_width` is set and ``pack(())`` of the wrapped widget raises
            :exc:`WidgetError`.
        """
        if size is not None:
            ow = self._original_widget
            ow_size = self._get_original_widget_size(size, focus)
            if ow_size:
                self._rows_max_cached = typing.cast("AbstractFlowWidget", ow).rows(ow_size, focus)
            else:
                self._rows_max_cached = typing.cast("AbstractFixedWidget", ow).pack((), focus)[1]
        return self._rows_max_cached

    def cols_max(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> int:
        """Return the columns of the content at *size*.

        It is the width the wrapped widget is rendered at: the width of *size* for a FLOW widget,
        or its ``pack(())`` width when that is wider and :attr:`natural_width` is set,
        and the ``pack(())`` width of a widget that is FIXED only.

        :raises ScrollableError: the wrapped widget is neither a FLOW nor a FIXED widget.
        :raises ScrollableError: :attr:`natural_width` is set and ``pack(())`` of the wrapped widget raises
            :exc:`WidgetError`.
        """
        ow_size = self._get_original_widget_size(size, focus)
        if ow_size:
            return ow_size[0]
        return typing.cast("AbstractFixedWidget", self._original_widget).pack((), focus)[0]

    def hscroll_viewport(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> tuple[int, int]:
        """Return ``(0, size[0])``, as the columns scroll across the whole width."""
        return 0, size[0]

    def get_hscrollpos(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> int:
        """Return the first content column the next render at *size* shows.

        In a focused render, a cursor of the wrapped widget that moved since the last render is scrolled into view.

        :raises ScrollableError: as :meth:`cols_max` does.
        """
        cols = self.cols_max(size, focus)
        # Content that fits has no position to resolve, so the wrapped widget is not asked for its cursor.
        if cols <= size[0]:
            return 0
        # A widget draws its cursor only with focus, and render() follows the cursor it draws.
        return self._resolve_trim_left(size[0], cols, self._ow_cursor(size) if focus else None)

    def set_hscrollpos(self, size: tuple[int] | tuple[int, int], position: int, focus: bool = False) -> None:
        """Scroll the columns so that *position* is the first one shown.

        *position* is limited to the range of :meth:`get_hscrollpos`.

        :raises ScrollableError: as :meth:`cols_max` does.
        """
        position = max(0, min(self.cols_max(size, focus) - size[0], position))
        if position != self._trim_left:
            self._trim_left = position
            self._invalidate()
