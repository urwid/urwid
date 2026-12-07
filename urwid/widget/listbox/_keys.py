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


"""Key handling of :class:`ListBox`: the key dispatch, the ends of the body and the selectable search."""

from __future__ import annotations

import itertools
import typing

from ..constants import VAlign
from ..container import (
    _SELECT_COMMANDS,
)
from ..widget import _select_enter_child
from ._common import ListBoxError, _SeenPositions
from ._moves import _ListBoxMoves

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from typing import Literal

    from ..widget import AbstractFlowWidget

    _K = typing.TypeVar("_K")
else:
    _K = typing.TypeVar("_K")


class _ListBoxKeys(_ListBoxMoves[_K]):
    """The key handling of :class:`ListBox`."""

    select_navigation: bool

    @property
    def edge(self) -> Literal["return", "stop"]:
        """What :kbd:`up` at the first row and :kbd:`down` at the last row do.

        - ``"return"``: the key is returned unhandled, so a parent container such as :class:`Pile`
          moves the focus out of the list.
        - ``"stop"``: the key is consumed and the focus stays in the list.

        An empty list box returns the key in both modes, since it has no row to keep the focus on.
        """
        return self._edge

    @edge.setter
    def edge(self, edge: Literal["return", "stop"]) -> None:
        """Set what :kbd:`up` and :kbd:`down` do at the ends of the list.

        :raises ValueError: *edge* is neither ``"return"`` nor ``"stop"``.
        """
        if edge not in {"return", "stop"}:
            raise ValueError(f'edge must be "return" or "stop", not {edge!r}')
        self._edge: Literal["return", "stop"] = edge

    @property
    def home_end(self) -> Literal["any", "selectable"]:
        """What :kbd:`home` and :kbd:`end` move the focus to.

        - ``"any"``: the first or the last widget of the body, as :meth:`scroll_to_top` and :meth:`scroll_to_bottom`
          move it.
        - ``"selectable"``: the first or the last selectable widget, with the widgets before or after it in view,
          as :meth:`scroll_to_selectable` moves it.
          A body with no selectable widget is handled as in ``"any"``.
        """
        return self._home_end

    @home_end.setter
    def home_end(self, home_end: Literal["any", "selectable"]) -> None:
        """Set what :kbd:`home` and :kbd:`end` move the focus to.

        :raises ValueError: *home_end* is neither ``"any"`` nor ``"selectable"``.
        """
        if home_end not in {"any", "selectable"}:
            msg = f'home_end must be "any" or "selectable", not {home_end!r}'
            raise ValueError(msg)
        self._home_end: Literal["any", "selectable"] = home_end

    def keypress(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        key: str,
    ) -> str | None:
        """Move selection through the list elements scrolling when necessary.

        Keystrokes are first passed to widget in focus in case that widget can handle them.
        A list box with no rows shows nothing and returns every key unhandled.

        Keystrokes handled by this widget are:

        :kbd:`up`
            up one line (or widget)
        :kbd:`down`
            down one line (or widget)
        :kbd:`page up`
            move cursor up one listbox length (or widget)
        :kbd:`page down`
            move cursor down one listbox length (or widget)
        :kbd:`home`
            move to the first widget, or to the first selectable one; see :attr:`home_end`
        :kbd:`end`
            move to the last widget, or to the last selectable one; see :attr:`home_end`

        With a list walker created with ``wrap_around=True``, :kbd:`up`, :kbd:`down`, :kbd:`page up` and
        :kbd:`page down` continue at the other end of the list.
        A non-empty list then never returns them, and :attr:`edge` has no effect.

        With :attr:`edge` ``"stop"``, :kbd:`up` at the first row and :kbd:`down` at the last row are consumed.
        Whatever :attr:`edge` is, a key that moves nothing at an end sends the ``"edge reached"`` signal.

        With :attr:`select_navigation`, unhandled ``'next selectable'`` and ``'prev selectable'`` commands
        move the focus to the next or previous selectable widget.
        """
        from urwid.command_map import Command

        (maxcol, maxrow) = self._box_size(size, True)
        if not maxrow:
            return key

        if self.set_focus_pending or self.set_focus_valign_pending:
            self._set_focus_complete((maxcol, maxrow), focus=True)

        focus_widget, _pos = self._body.get_focus()
        if focus_widget is None:  # empty listbox, can't do anything
            return key

        if focus_widget.selectable():
            if handled := focus_widget.keypress((maxcol,), key):
                key = handled
            else:
                self.make_cursor_visible((maxcol, maxrow))
                return None

        if self.select_navigation and self._command_map[key] in _SELECT_COMMANDS:
            return self._select_keypress_unhandled(key)

        def actual_key(unhandled: str | bool | None) -> str | None:
            if unhandled:
                return key
            return None

        # pass off the heavy lifting
        if self._command_map[key] == Command.UP:
            unhandled = self._keypress_up((maxcol, maxrow))
            if unhandled:
                self._emit("edge reached", "top")
            return actual_key(unhandled and self._edge == "return")

        if self._command_map[key] == Command.DOWN:
            unhandled = self._keypress_down((maxcol, maxrow))
            if unhandled:
                self._emit("edge reached", "bottom")
            return actual_key(unhandled and self._edge == "return")

        if self._command_map[key] == Command.PAGE_UP:
            return actual_key(self._keypress_page(self._keypress_page_up, (maxcol, maxrow), "top"))

        if self._command_map[key] == Command.PAGE_DOWN:
            return actual_key(self._keypress_page(self._keypress_page_down, (maxcol, maxrow), "bottom"))

        if self._command_map[key] == Command.MAX_LEFT:
            return actual_key(self._keypress_max_left((maxcol, maxrow)))  # type: ignore[func-returns-value]

        if self._command_map[key] == Command.MAX_RIGHT:
            return actual_key(self._keypress_max_right((maxcol, maxrow)))  # type: ignore[func-returns-value]

        return key

    def _keypress_page(
        self,
        move: Callable[[tuple[int, int]], bool | None],
        size: tuple[int, int],
        end: Literal["top", "bottom"],
    ) -> bool | None:
        """Run a page key and send ``"edge reached"`` when it moved nothing at *end*.

        The return value of a page key does not tell whether the view moved, so the focus and its offset are compared.
        The offset is the one drawn, because the stored one can differ from it after the focus is set,
        and rendering does not update it.
        """
        middle = self.calculate_visible(size, focus=True)[0]
        before = None if middle is None else (middle.offset, middle.focus_pos)
        unhandled = move(size)
        middle = self.calculate_visible(size, focus=True)[0]
        if (
            middle is not None  # a body can lose its rows while the key is handled
            and before == (middle.offset, middle.focus_pos)
            and end in self.ends_visible(size, True)
        ):
            self._emit("edge reached", end)
        return unhandled

    def _select_walk(
        self,
        position: typing.Any,
        *,
        forward: bool,
        seen: _SeenPositions,
        edges: tuple[typing.Any, typing.Any] | None,
    ) -> Iterator[tuple[AbstractFlowWidget, typing.Any]]:
        """Yield the widgets and positions after *position*, or before it when *forward* is false.

        The walk ends at the end of the body or at a position already in *seen*, which a cyclic walker repeats.

        :param edges: the first and last positions of a wrapping body, where the walk ends as well;
            ``None`` for a body that ends on its own.
        """
        edge = None if edges is None else edges[1] if forward else edges[0]
        while True:
            if edges is not None and position == edge:
                return
            widget, position = self._body.get_next(position) if forward else self._body.get_prev(position)
            if widget is None or position in seen:
                return
            seen.add(position)
            yield widget, position

    def _select_wrap_edges(self) -> tuple[typing.Any, typing.Any] | None:
        """Return the first and last positions of a body created with ``wrap_around``.

        Such a walker steps from its last position to its first one, so its edges are where a walk stops.

        :returns: ``None`` for a body that does not wrap, has no ``positions()``, or yields no position.
        """
        body = self._body
        if not getattr(body, "wrap_around", False) or not hasattr(body, "positions"):
            return None
        missing = object()
        first = next(iter(body.positions()), missing)
        last = next(iter(body.positions(reverse=True)), missing)
        if first is missing or last is missing:
            return None
        return first, last

    def _select_candidates(self, *, reverse: bool, from_edge: bool) -> Iterator[_K]:
        """Yield the positions of the selectable widgets in the traversal order.

        The body is walked lazily from the focus, so a step reads only up to the next selectable widget.

        :param reverse: yield them from the bottom to the top.
        :param from_edge: start at the top (bottom when *reverse*) of the body instead of after the focus.
        """
        focus_widget, focus_pos = self._body.get_focus()
        if focus_widget is None:
            return
        edges = self._select_wrap_edges()
        seen = _SeenPositions()
        seen.add(focus_pos)
        if from_edge:
            # Selectable positions between the focus and the edge, nearest to the focus first.
            before_focus = [
                position
                for widget, position in self._select_walk(focus_pos, forward=reverse, seen=seen, edges=edges)
                if widget.selectable()
            ]
            yield from reversed(before_focus)
            if focus_widget.selectable():
                yield typing.cast("_K", focus_pos)
        for widget, position in self._select_walk(focus_pos, forward=not reverse, seen=seen, edges=edges):
            if widget.selectable():
                yield position

    def _select_enter_focus(self, *, reverse: bool) -> None:
        """Call the entry hook of the widget in focus."""
        _select_enter_child(self.focus, reverse=reverse)

    def scroll_to_top(self) -> None:
        """Move the focus to the first position of the body and show it at the top, as :kbd:`home` does.

        The first position gets the focus whether its widget is selectable or not,
        unlike :meth:`focus_first_selectable`.
        An empty body is left as it is.

        :raises TypeError: the body does not implement ``positions``.
        """
        self._scroll_to_end(bottom=False)

    def scroll_to_bottom(self) -> None:
        """Move the focus to the last position of the body and show it at the bottom, as :kbd:`end` does.

        The last position gets the focus whether its widget is selectable or not,
        unlike :meth:`focus_last_selectable`.
        An empty body is left as it is.

        :raises TypeError: the body does not implement ``positions``.
        """
        self._scroll_to_end(bottom=True)

    def _scroll_to_end(self, *, bottom: bool) -> None:
        """Move the focus to one end of the body and show it there.

        The end is the last position when *bottom* is true, and the first one otherwise.

        :raises TypeError: the body does not implement ``positions``.
        """
        if not hasattr(self.body, "positions"):
            raise TypeError(f"{type(self.body)}.positions is not implemented.")

        for position in self.body.positions(reverse=True) if bottom else self.body.positions():
            self.focus_position = position
            self.set_focus_valign(VAlign.BOTTOM if bottom else VAlign.TOP)
            return

    def focus_next_match(
        self,
        predicate: Callable[[AbstractFlowWidget], bool],
        *,
        reverse: bool = False,
        wrap: bool = True,
    ) -> _K | None:
        """Move the focus to the next widget for which *predicate* returns true.

        The body is walked lazily from the position next to the focus in the search direction, so a match before the
        end of the body is found without reading the rest of it.
        A wrapped search reads the other side of the focus whole, and checks the widget in focus last,
        so a single match is found again.

        >>> import urwid
        >>> listbox = urwid.ListBox([urwid.Text(word) for word in ("apple", "pear", "plum", "peach")])
        >>> listbox.focus_next_match(lambda widget: widget.text.startswith("p"))
        1
        >>> listbox.focus_next_match(lambda widget: widget.text.startswith("p"), reverse=True)
        3
        >>> listbox.focus_next_match(lambda widget: widget.text == "apple", wrap=False) is None
        True
        >>> listbox.focus_position
        3

        :param predicate: called with each candidate widget.
        :param reverse: search towards the top of the body.
        :param wrap: continue from the other end of the body once this end is reached.
            Only a body that ends, or declares ``wrap_around``, has an end to stop at; one that cycles without
            declaring it is searched once round from the focus either way.
        :returns: the new focus position, or ``None`` when nothing matches and the focus stays where it was.
        """
        focus_widget, focus_pos = self._body.get_focus()
        if focus_widget is None:
            return None
        edges = self._select_wrap_edges()
        seen = _SeenPositions()
        seen.add(focus_pos)

        def wrapped() -> Iterator[tuple[AbstractFlowWidget, typing.Any]]:
            # Walked only once the first side is exhausted, since both walks share `seen`.
            # The walk goes from the focus outwards, so it is read whole and searched from its far end.
            yield from reversed(list(self._select_walk(focus_pos, forward=reverse, seen=seen, edges=edges)))
            yield focus_widget, focus_pos

        candidates = self._select_walk(focus_pos, forward=not reverse, seen=seen, edges=edges)
        for widget, position in itertools.chain(candidates, wrapped()) if wrap else candidates:
            if predicate(widget):
                self.focus_position = position
                return typing.cast("_K", position)
        return None

    def scroll_to_selectable(self, size: tuple[int, int], end: Literal["top", "bottom"]) -> bool:
        """Move the focus to the first or the last selectable widget and show the widgets beyond it.

        The widgets between *end* and the new focus are shown as far as the view has room for them,
        so a heading above the first selectable widget stays in view.
        A widget taller than the view shows its last rows when *end* is ``"bottom"``,
        or the rows from its cursor down when its cursor is above them.
        Unlike :meth:`focus_first_selectable` and :meth:`focus_last_selectable`,
        it places the view, and it does not enter the widget.

        >>> import urwid
        >>> fruit = [urwid.Button(name) for name in ("apple", "pear", "plum")]
        >>> listbox = urwid.ListBox([urwid.Text("Fruit"), *fruit, urwid.Text("3 items")])
        >>> listbox.focus_position = 3
        >>> listbox.scroll_to_selectable((12, 3), "top")
        True
        >>> listbox.focus_position
        1
        >>> [line.decode() for line in listbox.render((12, 3)).text]
        ['Fruit       ', '< apple    >', '< pear     >']

        :param size: the box size the list box is rendered at.
        :param end: ``"top"`` for the first selectable widget, ``"bottom"`` for the last one.
        :returns: whether the body has a selectable widget; without one nothing changes.
        :raises ValueError: *end* is neither ``"top"`` nor ``"bottom"``.
        :raises TypeError: the body does not implement ``set_focus``.
        :raises ListBoxError: the body has no widget at a position its walk returned.
        """
        if end not in {"top", "bottom"}:
            msg = f'end must be "top" or "bottom", not {end!r}'
            raise ValueError(msg)
        maxcol, maxrow = size
        last = end == "bottom"
        # A focus or alignment still pending would be completed at the next render and replace this placement.
        if self.set_focus_pending or self.set_focus_valign_pending:
            self._set_focus_complete(size, focus=True)
        missing = object()
        position = next(self._select_candidates(reverse=last, from_edge=True), missing)
        if position is missing:
            return False
        widget = self._body_widget_at(position)
        if widget is None:
            raise ListBoxError(f"The body has no widget at {position!r}, a position its walk returned.")
        room = maxrow - widget.rows((maxcol,), True)
        # Rows between the widget and the end, read only while they still fit in the view next to it.
        beyond = 0
        seen = _SeenPositions()
        seen.add(position)
        for neighbour, _neighbour_pos in self._select_walk(
            position,
            forward=last,
            seen=seen,
            edges=self._select_wrap_edges(),
        ):
            if beyond >= room:
                break
            beyond += neighbour.rows((maxcol,), False)
        shown = max(0, min(beyond, room))
        if not last:
            offset_inset = shown
        elif maxrow:
            # A widget taller than the view gets a negative room, so at the bottom it shows its last rows.
            offset_inset = room - shown
        else:
            offset_inset = 0  # a view with no rows shows no row of the widget to choose from
        self.change_focus(size, typing.cast("_K", position), offset_inset=offset_inset)
        if offset_inset < 0:
            self.make_cursor_visible(size)
        return True

    def _keypress_max_left(self, size: tuple[int, int]) -> None:
        """Move the focus to the first widget of the body, or to the first selectable one, as :attr:`home_end` says."""
        if self._home_end == "selectable" and self.scroll_to_selectable(size, "top"):
            return
        self.scroll_to_top()

    def _keypress_max_right(self, size: tuple[int, int]) -> None:
        """Move the focus to the last widget of the body, or to the last selectable one, as :attr:`home_end` says."""
        if self._home_end == "selectable" and self.scroll_to_selectable(size, "bottom"):
            return
        self.scroll_to_bottom()
