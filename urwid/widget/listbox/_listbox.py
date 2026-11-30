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

import typing
from collections.abc import Iterable, Sized

from urwid import _deprecation

from ..constants import MouseButton, Sizing, VAlign, WHSettings
from ..container import (
    _focus_request_scope,
)
from ..list_walker import (
    ListWalker,
    SimpleListWalker,
)
from ..widget import _InvalidatingAttribute
from ._keys import _ListBoxKeys

if typing.TYPE_CHECKING:
    from collections.abc import Iterator
    from typing import Literal

    from ..attr_map import _AttrMapLike
    from ..container import _UnfocusedFocusAttrFunc
    from ..list_walker import ListBoxContentsProto
    from ..widget import AbstractFlowWidget, AbstractWidget
    from ._common import VisibleInfo

    _K = typing.TypeVar("_K")
else:
    _K = typing.TypeVar("_K")


class _ListBoxContents(Sized, typing.Generic[_K]):
    """Mapping-like view onto a ListBox's items, indexed by position, as :attr:`ListBox.contents` returns it."""

    __slots__ = ("__weakref__", "_listbox")

    def __init__(self, listbox: ListBox[_K]) -> None:
        """Hold the ListBox the view reads."""
        self._listbox = listbox

    def __getitem__(self, key: _K) -> tuple[AbstractFlowWidget, None]:
        """Return the ``(widget, options)`` pair at *key*.

        :raises TypeError: the body does not implement ``set_focus``.
        :raises KeyError: *key* is not a position in the body.
        """
        return self._listbox._contents__getitem__(key)

    def __len__(self) -> int:
        """Return the number of items in the ListBox.

        :raises AttributeError: the body is not :class:`Sized`.
        """
        return self._listbox.__len__()  # a property returning the body's __len__

    def __repr__(self) -> str:
        """Return the ListBox and the view's address."""
        return f"<ListBoxContents for {self._listbox!r} at 0x{id(self):X}>"


class ListBox(_ListBoxKeys[_K]):
    """Vertically stacked list of widgets.

    Signals:

    ``"edge reached"``
        Sent with the end, ``"top"`` or ``"bottom"``, when a key or a wheel notch asks the view to move past it
        and nothing moves.
        It is sent in both :attr:`edge` modes, after the key or notch has been handled, so the end is already in view.
    """

    # (this variable is picked up by the MetaSignals metaclass)
    signals: typing.ClassVar[list[str]] = ["edge reached"]

    _selectable = True

    _sizing = frozenset([Sizing.BOX])

    #: Whether this ListBox reports FLOW sizing as well, when the body allows it; see :meth:`sizing`.
    flow = _InvalidatingAttribute[bool](default=False)

    @typing.overload
    def __init__(
        self,
        body: ListWalker[_K, AbstractFlowWidget],
        *,
        select_navigation: bool = False,
        unfocused_focus_attr: _AttrMapLike | None = None,
        unfocused_focus_attr_func: _UnfocusedFocusAttrFunc | None = None,
        focus_when_empty: bool = True,
        edge: Literal["return", "stop"] = "return",
        wheel: Literal["focus", "view"] = "focus",
        home_end: Literal["any", "selectable"] = "any",
        flow: bool = False,
    ) -> None: ...

    @typing.overload
    def __init__(
        self: ListBox[int],
        body: Iterable[AbstractFlowWidget],
        *,
        select_navigation: bool = False,
        unfocused_focus_attr: _AttrMapLike | None = None,
        unfocused_focus_attr_func: _UnfocusedFocusAttrFunc | None = None,
        focus_when_empty: bool = True,
        edge: Literal["return", "stop"] = "return",
        wheel: Literal["focus", "view"] = "focus",
        home_end: Literal["any", "selectable"] = "any",
        flow: bool = False,
    ) -> None: ...

    def __init__(
        self,
        body: ListWalker[_K, AbstractFlowWidget] | Iterable[AbstractFlowWidget],
        *,
        select_navigation: bool = False,
        unfocused_focus_attr: _AttrMapLike | None = None,
        unfocused_focus_attr_func: _UnfocusedFocusAttrFunc | None = None,
        focus_when_empty: bool = True,
        edge: Literal["return", "stop"] = "return",
        wheel: Literal["focus", "view"] = "focus",
        home_end: Literal["any", "selectable"] = "any",
        flow: bool = False,
    ) -> None:
        """Create the ListBox widget.

        :param body: a ListWalker subclass such as :class:`SimpleFocusListWalker`
            that contains widgets to be displayed inside the list box
        :param select_navigation: handle the ``'next selectable'`` and ``'prev selectable'`` commands,
            see :ref:`select-navigation`.
        :param unfocused_focus_attr: attribute map applied to the focus child while the list box renders without
            focus, in any form :class:`AttrMap` takes; see :attr:`unfocused_focus_attr`.
        :param unfocused_focus_attr_func: function that gives the map applied to the focus child while the list box
            renders without focus, instead of *unfocused_focus_attr*; see :attr:`unfocused_focus_attr_func`.
        :param focus_when_empty: whether the ListBox accepts the input focus while its body is empty;
            ``False`` lets a container move the focus past an empty ListBox.
        :param edge: what :kbd:`up` at the first row and :kbd:`down` at the last row do; see :attr:`edge`.
        :param wheel: what a notch of the vertical mouse wheel moves; see :attr:`wheel`.
        :param home_end: what :kbd:`home` and :kbd:`end` move the focus to; see :attr:`home_end`.
        :param flow: report FLOW sizing as well, so that a container can lay the ListBox out with the rows of all
            its widgets; see :meth:`sizing`.

        .. deprecated:: 4.0.2
            Passing a *body* that is not a :class:`ListWalker` but has a ``get_focus`` method is deprecated.
            Support will be removed in version 7.0.
        """
        super().__init__()
        if isinstance(body, ListWalker):
            self._body: ListWalker[typing.Any, AbstractFlowWidget] = body
        elif getattr(body, "get_focus", None):
            self._body = typing.cast("ListWalker[typing.Any, AbstractFlowWidget]", body)
            _deprecation.warn(
                f"ListWalker or Iterable[Widget] argument expected, got: {type(body)}.",
                since="4.0.2",
                removed_in="7.0",
            )
        else:
            self._body = SimpleListWalker(body)

        self.body = self._body  # Initialization hack

        # offset_rows is the number of rows between the top of the view
        # and the top of the focused item
        self.offset_rows = 0
        # inset_fraction is used when the focused widget is off the
        # top of the view.  it is the fraction of the widget cut off
        # at the top.  (numerator, denominator)
        self.inset_fraction = (0, 1)

        # pref_col is the preferred column for the cursor when moving
        # between widgets that use the cursor (edit boxes etc.)
        self.pref_col: int | str = "left"

        # variable for delayed focus change used by set_focus
        self.set_focus_pending: (
            Literal["first selectable"] | tuple[Literal["above", "below"] | None, AbstractWidget, typing.Any] | None
        ) = "first selectable"

        # variable for delayed valign change used by set_focus_valign
        self.set_focus_valign_pending: tuple[VAlign | Literal[WHSettings.RELATIVE], int | None] | None = None

        # used for scrollable protocol
        self._rows_max_cached = 0
        self._rendered_size = 0, 0

        self.select_navigation = select_navigation
        self._set_unfocused_focus_attr(unfocused_focus_attr)
        self._unfocused_focus_attr_func = unfocused_focus_attr_func
        # whether selectable() reports True while the body has no focus widget
        self.focus_when_empty = focus_when_empty
        self.edge = edge
        self.wheel = wheel
        self.home_end = home_end
        self.flow = flow

    def sizing(self) -> frozenset[Sizing]:
        """Return BOX, and FLOW as well when :attr:`flow` is set and the body allows it.

        The body allows it when it reports its length, or an estimate of it, and does not wrap around.
        The whole body is measured on each flow layout, so this is meant for lists short enough for a dialog.
        """
        if self.flow and self._body_has_length and not getattr(self._body, "wrap_around", False):
            return self._sizing | {Sizing.FLOW}
        return self._sizing

    def selectable(self) -> bool:
        """Return whether the ListBox accepts the input focus.

        With :attr:`focus_when_empty` ``False`` it does not while its body is empty.
        """
        return self._selectable and (self.focus_when_empty or self._body.get_focus()[0] is not None)

    @property
    def wheel(self) -> Literal["focus", "view"]:
        """What a notch of the vertical mouse wheel moves.

        It applies when the widget under the pointer does not handle the notch.

        - ``"focus"``: the focus moves one row up or down, as :kbd:`up` and :kbd:`down` do.
        - ``"view"``: the view scrolls one row, and the focus moves as :meth:`set_scrollpos` moves it.
          When the cursor of the selectable widget the focus would move to keeps the view from moving one row,
          the widget at the edge takes the focus instead.
          When the cursor of the focus widget keeps the view from moving, the notch moves the focus as in ``"focus"``.

        At the ends of the list the event is returned unhandled in both modes.
        """
        return self._wheel

    @wheel.setter
    def wheel(self, wheel: Literal["focus", "view"]) -> None:
        """Set what a notch of the mouse wheel moves.

        :raises ValueError: *wheel* is neither ``"focus"`` nor ``"view"``.
        """
        if wheel not in {"focus", "view"}:
            msg = f'wheel must be "focus" or "view", not {wheel!r}'
            raise ValueError(msg)
        self._wheel: Literal["focus", "view"] = wheel

    def _contents(self) -> ListBoxContentsProto[_K]:
        return _ListBoxContents(self)

    def _contents__getitem__(self, key: _K) -> tuple[AbstractFlowWidget, None]:
        # try list walker protocol v2 first
        """
        Return the ``(widget, options)`` pair at *key*, for the container contents protocol.

        :raises TypeError: the body does not implement ``set_focus``.
        :raises KeyError: *key* is not a position in the body.
        """
        if hasattr(self._body, "__getitem__"):
            try:
                # pyrefly: ignore[bad-index]  # pyrefly does not narrow on hasattr(..., "__getitem__")
                return (self._body[key], None)
            except (IndexError, KeyError) as exc:
                raise KeyError(f"ListBox.contents key not found: {key!r}").with_traceback(exc.__traceback__) from exc
        # fall back to v1
        if not hasattr(self._body, "set_focus"):
            raise TypeError(f"{type(self._body)}.set_focus is not implemented.")

        _w, old_focus = self._body.get_focus()

        try:
            self._body.set_focus(key)
            widget, _pos = self._body.get_focus()
        except (IndexError, KeyError) as exc:
            raise KeyError(f"ListBox.contents key not found: {key!r}").with_traceback(exc.__traceback__) from exc
        finally:
            self._body.set_focus(old_focus)
        if widget is None:
            raise KeyError(f"ListBox.contents key not found: {key!r}")
        return (widget, None)

    @property
    def contents(self) -> ListBoxContentsProto[_K]:
        """An object that allows reading widgets from the ListBox's list walker.

        Widgets are read as a `(widget, options)` tuple. `None` is currently the only value for options.

        .. warning::

            This object may not be used to set or iterate over contents.

            You must use the list walker stored as
            :attr:`.body` to perform manipulation and iteration, if supported.
        """
        return self._contents()

    def options(self) -> None:
        """
        There are currently no options for ListBox contents.

        Return None as a placeholder for future options.
        """

    def mouse_event(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Pass the event to the contained widgets.

        May change focus on button 1 press, and on a :meth:`Widget.request_focus` from the widget under the pointer.
        A vertical wheel notch the widget under the pointer does not handle moves what :attr:`wheel` selects,
        and sends the ``"edge reached"`` signal when the view is already at that end.

        .. deprecated:: 2.4.0
            Support for a contained widget that does not implement ``mouse_event`` is deprecated.
            Support will be removed in version 7.0.
        """
        from urwid.util import is_mouse_press

        (maxcol, maxrow) = self._box_size(size, focus)
        middle, top, bottom = self.calculate_visible((maxcol, maxrow), focus=True)
        if middle is None or top is None or bottom is None:
            return False

        _ignore, focus_widget, focus_pos, focus_rows, _cursor = middle  # pylint: disable=unpacking-non-sequence
        trim_top, fill_above = top  # pylint: disable=unpacking-non-sequence
        _ignore, fill_below = bottom  # pylint: disable=unpacking-non-sequence

        fill_above.reverse()  # fill_above is in bottom-up order
        w_list = [*fill_above, (focus_widget, focus_pos, focus_rows), *fill_below]

        wrow = -trim_top
        for w, w_pos, w_rows in w_list:  # noqa: B007  # magic with scope
            if wrow + w_rows > row:
                break
            wrow += w_rows
        else:
            return False

        if is_mouse_press(event) and button == MouseButton.LEFT and w.selectable():
            self.change_focus((maxcol, maxrow), w_pos, wrow)

        if not hasattr(w, "mouse_event"):
            _deprecation.warn(
                f"{w.__class__.__module__}.{w.__class__.__name__} is not implementing Widget API.",
                since="2.4.0",
                removed_in="7.0",
            )
            return False

        body = self._body
        focus_before = body.get_focus()[1]
        with _focus_request_scope() as request:
            handled = w.mouse_event((maxcol,), event, button, col, row - wrow, focus and w == focus_widget)
        # The handler may have replaced the body or changed it, so the request applies only while the same body
        # still has the position; a focus the handler moved itself stays.
        # A body that keeps its widgets gives the same object twice, and an insertion or a removal can move another
        # widget to an index position, so there the clicked widget itself must still be at it.
        # A body that creates a new widget on each call gives two different objects, and the position alone
        # identifies the row.
        if (
            request.requested
            and self._body is body
            and (current := self._body_widget_at(w_pos)) is not None
            and (current is w or current is not self._body_widget_at(w_pos))
        ):
            if body.get_focus()[1] == focus_before and w_pos != focus_before and w.selectable():
                self.change_focus((maxcol, maxrow), w_pos, wrow)
            self.request_focus()
        if handled:
            return True

        if not is_mouse_press(event) or button not in {MouseButton.WHEEL_UP, MouseButton.WHEEL_DOWN}:
            return False

        step: Literal[-1, 1] = -1 if button == MouseButton.WHEEL_UP else 1
        end: Literal["top", "bottom"] = "top" if step < 0 else "bottom"
        if (
            self._wheel == "view"
            and (scrolled := self._wheel_scroll_view((maxcol, maxrow), step, focus=focus)) is not None
        ):
            if not scrolled:
                self._emit("edge reached", end)
            return scrolled
        # In "view" mode this is reached when the cursor of the focus widget held the view.

        unhandled = self._keypress_up((maxcol, maxrow)) if step < 0 else self._keypress_down((maxcol, maxrow))
        if unhandled:
            self._emit("edge reached", end)
        return not unhandled

    def _wheel_scroll_view(self, size: tuple[int, int], step: Literal[-1, 1], *, focus: bool) -> bool | None:
        """Scroll the view one row for a wheel notch in ``"view"`` mode.

        Only the rows around the view are measured, so a notch costs the same however long the body is.
        The focus keeps its widget while one of its rows stays in view.
        Otherwise it moves as :meth:`set_scrollpos` moves it.
        When the cursor of that widget would move the view, the widget at the edge takes the focus instead.

        :param step: ``1`` scrolls down, ``-1`` scrolls up.
        :returns: whether the view moved, ``False`` at that end of the list,
            or ``None`` when the view did not land one row on, with the list left as the notch found it.
        """
        maxcol, maxrow = size
        if ("bottom" if step > 0 else "top") in self.ends_visible(size, focus):
            return False
        # ends_visible() reported an end for an empty body, so there is a focus widget
        middle = typing.cast("VisibleInfo", self.calculate_visible(size, focus)).middle
        focus_rows = middle.focus_rows
        # Where the focus may go, in order: a selectable widget in the new view, then the widget at its edge.
        targets: list[tuple[AbstractFlowWidget, _K, int]] = [
            (middle.focus_widget, middle.focus_pos, middle.offset - step)
        ]
        if step > 0 and middle.offset - step <= -focus_rows:
            start = middle.offset + focus_rows  # the first row below the focus widget
            for widget, position in self._walk_body(middle.focus_pos, forward=True):
                rows = widget.rows((maxcol,))
                if start + rows > 1:
                    targets = [
                        self._selectable_in_view(size, widget, position, start - 1, forward=True),
                        (widget, position, start - 1),
                    ]
                    break
                start += rows
            else:
                return False  # only widgets without rows follow
        elif step < 0 and middle.offset - step >= maxrow:
            start = middle.offset  # the row where the focus widget starts
            for widget, position in self._walk_body(middle.focus_pos, forward=False):
                start -= widget.rows((maxcol,))
                if start < maxrow - 1:
                    targets = [
                        self._selectable_in_view(size, widget, position, start + 1, forward=False),
                        (widget, position, start + 1),
                    ]
                    break
            else:
                return False  # only widgets without rows precede

        # Each candidate is laid out without moving the body's focus, so a notch moves it at most once.
        for widget, target, new_offset in targets:
            # The view can land elsewhere: a render in focus keeps the cursor of the focus widget visible,
            # and widgets without rows past an end are not reported by ends_visible().
            offset_inset = (max(new_offset, 0), max(-new_offset, 0))
            if self._calculate_visible_around(size, focus, (widget, target), offset_inset).middle.offset == new_offset:
                self.change_focus(size, target, new_offset)
                return True
        return None

    def __iter__(self) -> Iterator[_K]:
        """
        Return an iterator over the positions in this ListBox.

        If self._body does not implement positions() then iterate
        from the focus widget down to the bottom, then from above
        the focus up to the top.  This is the best we can do with
        a minimal list walker implementation.
        """
        if positions_fn := getattr(self._body, "positions", None):
            yield from positions_fn()
            return

        focus_widget, focus_pos = self._body.get_focus()
        if focus_widget is None:
            return
        pos = focus_pos
        while True:
            yield typing.cast("_K", pos)
            w, pos = self._body.get_next(pos)
            if not w:
                break
        pos = focus_pos
        while True:
            w, pos = self._body.get_prev(pos)
            if not w:
                break
            yield typing.cast("_K", pos)

    def __reversed__(self) -> Iterator[_K]:
        """
        Return a reversed iterator over the positions in this ListBox.

        If :attr:`body` does not implement :meth:`positions` then iterate
        from above the focus widget up to the top, then from the focus
        widget down to the bottom.  Note that this is not actually the
        reverse of what `__iter__()` produces, but this is the best we can
        do with a minimal list walker implementation.
        """
        if positions_fn := getattr(self._body, "positions", None):
            yield from positions_fn(reverse=True)
            return

        focus_widget, focus_pos = self._body.get_focus()
        if focus_widget is None:
            return
        pos = focus_pos
        while True:
            w, pos = self._body.get_prev(pos)
            if not w:
                break
            yield typing.cast("_K", pos)
        pos = focus_pos
        while True:
            yield typing.cast("_K", pos)
            w, pos = self._body.get_next(pos)
            if not w:
                break
