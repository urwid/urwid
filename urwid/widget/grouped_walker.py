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


"""GroupedListWalker: rows in groups, each under a header that shows or hides them."""

from __future__ import annotations

import collections
import typing
import weakref

from urwid import signals

from .collapsible import CollapsibleTitle
from .constants import Sizing
from .list_walker import ListWalker
from .widget import AbstractWidget

if typing.TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from urwid.util import _TagMarkup

    from .widget import AbstractFlowWidget

__all__ = ("GroupedListWalker", "RowGroup")


def _check_bound(name: str, bound: int | None) -> int | None:
    """Return *bound*, or raise when it is negative.

    :raises ValueError: *bound* is below 0.
    """
    if bound is not None and bound < 0:
        raise ValueError(f"{name} must be None or >= 0, not {bound!r}")
    return bound


def _check_rows(rows: Iterable[AbstractWidget]) -> list[AbstractFlowWidget]:
    """Return *rows* as a list, or raise for the first row that cannot be one.

    :raises TypeError: a row is not a widget.
    :raises ValueError: a row does not support flow sizing.
    """
    checked = list(rows)
    for row in checked:
        if not isinstance(row, AbstractWidget):
            raise TypeError(f"a row must be a widget, not {row!r}")
        if Sizing.FLOW not in row.sizing():
            raise ValueError(f"a row must support flow sizing, which {row!r} does not")
    return typing.cast("list[AbstractFlowWidget]", checked)


class RowGroup:
    """The rows of one group of a :class:`GroupedListWalker`, under a :class:`CollapsibleTitle` header.

    Row numbers count from the first row ever appended to the group and never restart,
    so a row keeps its number, and its position in the walker, while it exists.
    A group removed from its walker keeps its rows and its bound, takes later rows, and sends nothing.

    A group can also show a :attr:`pinned` row, such as a summary or a table of its own, first under its header while
    it is expanded. The pinned row is not counted against the bounds, so they never drop it.

    Each row is a widget that supports flow sizing, because a :class:`ListBox` measures and renders every row with
    a flow size.
    It is checked once, when it is stored, and has to keep flow sizing for as long as the group holds it.
    A :class:`Collapsible` with a box-only body loses flow sizing when it is expanded, so as a row its body is
    wrapped in a :class:`BoxAdapter`.
    """

    __slots__ = (
        "__weakref__",
        "_first",
        "_maxlen",
        "_next",
        "_next_group",
        "_pinned",
        "_prev_group",
        "_rows",
        "_signal_key",
        "_walker",
        "dropped",
        "header",
    )

    #: The row number of the :attr:`pinned` row in a position; no row of the group has it.
    PINNED: typing.Final[int] = -1

    def __init__(self, header: CollapsibleTitle, *, maxlen: int | None) -> None:
        """Build an empty group under *header*.

        :meth:`GroupedListWalker.add_group` builds the groups of a walker.

        :param header: the header row; its state is the state of the group.
        :param maxlen: the most rows the group keeps, or ``None`` for no bound.
        :raises ValueError: *maxlen* is negative.
        """
        #: The header row; its :attr:`~CollapsibleTitle.expanded` is the state of the group.
        self.header: typing.Final = header
        #: The rows dropped through a bound since the group was built; :meth:`clear` does not count.
        self.dropped = 0
        self._maxlen = _check_bound("maxlen", maxlen)
        self._rows: dict[int, AbstractFlowWidget] = {}
        self._pinned: AbstractFlowWidget | None = None
        self._first = 0
        self._next = 0
        # The walker and the group before this one are held weakly: the walker owns its groups.
        self._walker: weakref.ReferenceType[GroupedListWalker] | None = None
        self._prev_group: weakref.ReferenceType[RowGroup] | None = None
        self._next_group: RowGroup | None = None
        self._signal_key: signals.Key | None = None

    def __repr__(self) -> str:
        """Return the class, the header text and the row count."""
        return f"<{type(self).__name__} {self.header.title!r} rows={len(self._rows)} first={self._first}>"

    def __len__(self) -> int:
        """Return the number of rows kept in the group, shown or not."""
        return len(self._rows)

    def __iter__(self) -> Iterator[AbstractFlowWidget]:
        """Yield the rows kept in the group, oldest first."""
        return iter(self._rows.values())

    @property
    def expanded(self) -> bool:
        """Whether the rows are shown.

        It reads and sets :attr:`CollapsibleTitle.expanded` of :attr:`header`.
        """
        return self.header.expanded

    @expanded.setter
    def expanded(self, expanded: bool) -> None:
        self.header.expanded = expanded

    @property
    def first(self) -> int:
        """The row number of the oldest row kept, or of the next row while the group is empty."""
        return self._first

    @property
    def maxlen(self) -> int | None:
        """The most rows the group keeps, or ``None`` for no bound of its own."""
        return self._maxlen

    @property
    def pinned(self) -> AbstractFlowWidget | None:
        """The row shown first under the header while the group is expanded, or ``None`` for none.

        Its position is ``(group, RowGroup.PINNED)``. It is not one of the rows: :func:`len`, iteration, the bounds
        and :meth:`clear` leave it out.
        Setting ``None`` removes it, and a focus on it moves to the header.
        It is checked when it is set, and has to keep flow sizing while the group holds it.
        """
        return self._pinned

    @pinned.setter
    def pinned(self, row: AbstractWidget | None) -> None:
        """Set the pinned row.

        :raises TypeError: *row* is neither a widget nor ``None``.
        :raises ValueError: *row* does not support flow sizing.
        """
        checked = None if row is None else _check_rows((row,))[0]
        walker = None if self._walker is None else self._walker()
        if walker is not None:
            walker._set_pinned(self, checked)  # pylint: disable=protected-access
            return
        self._pinned = checked

    def append(self, row: AbstractWidget) -> None:
        """Add *row* after the last row, then apply the bounds.

        A row is checked once, when it is stored, and has to keep flow sizing while the group holds it:
        a :class:`Collapsible` with a box-only body loses flow sizing when expanded, so wrap that body in a
        :class:`BoxAdapter`.

        :raises TypeError: *row* is not a widget.
        :raises ValueError: *row* does not support flow sizing.
        """
        self.extend((row,))

    def extend(self, rows: Iterable[AbstractWidget]) -> None:
        """Add *rows* after the last row, then apply the bounds.

        One ``"modified"`` covers the call.
        Every row is checked before the first is stored, so a call that raises changes nothing.
        A row is checked once, when it is stored, and has to keep flow sizing while the group holds it:
        a :class:`Collapsible` with a box-only body loses flow sizing when expanded, so wrap that body in a
        :class:`BoxAdapter`.

        :raises TypeError: a row is not a widget.
        :raises ValueError: a row does not support flow sizing.
        """
        checked = _check_rows(rows)
        walker = None if self._walker is None else self._walker()
        if walker is not None:
            walker._add_rows(self, checked)  # pylint: disable=protected-access
            return
        for row in checked:
            self._store(row)
            if self._maxlen is not None and len(self._rows) > self._maxlen:
                self._drop_oldest()

    def clear(self) -> None:
        """Remove every row.

        A focus on one of the rows moves to the header, and :attr:`dropped` is unchanged.
        The :attr:`pinned` row stays, and so does a focus on it.
        """
        walker = None if self._walker is None else self._walker()
        if walker is not None:
            walker._clear_group(self)  # pylint: disable=protected-access
            return
        self._rows.clear()
        self._first = self._next

    def _store(self, row: AbstractFlowWidget) -> int:
        """Store *row* under the next row number and return the number."""
        number = self._next
        self._rows[number] = row
        self._next += 1
        return number

    def _drop_oldest(self) -> int:
        """Remove the oldest row, count it in :attr:`dropped` and return its number."""
        number = self._first
        del self._rows[number]
        self._first += 1
        self.dropped += 1
        return number

    def _last(self) -> int | None:
        """Return the number of the newest row kept, or ``None`` while the group is empty."""
        return self._next - 1 if self._rows else None

    def _last_shown(self) -> int | None:
        """Return the number of the last item under the header while expanded.

        :returns: the newest row, else :attr:`PINNED` when there is a pinned row, else ``None``.
        """
        if self._rows:
            return self._next - 1
        return None if self._pinned is None else self.PINNED

    def _shown_while_expanded(self) -> int:
        """Return the number of items under the header while the group is expanded, the pinned row included."""
        return len(self._rows) + (self._pinned is not None)

    def _visible_rows(self) -> int:
        """Return the items under the header the walker shows: all of them while expanded, none while collapsed."""
        return self._shown_while_expanded() if self.header.expanded else 0


class GroupedListWalker(ListWalker[tuple[RowGroup, int | None], "AbstractFlowWidget"]):
    """A list walker over groups of rows, each group under a :class:`CollapsibleTitle` header.

    The walker shows each header, and the rows of the expanded groups below it.
    A collapsed group costs the :class:`ListBox` nothing for its rows, so a group can hold a long log.
    Activating a header or clicking it toggles its group.

    Positions are ``(group, row_number)`` for a row, ``(group, None)`` for a header,
    and ``(group, RowGroup.PINNED)`` for the :attr:`~RowGroup.pinned` row of a group.
    While a row exists, its position and the widget at it do not change; a pinned row keeps its position, and
    the widget at it changes only when :attr:`RowGroup.pinned` is set:
    a row added, a group toggled or a row dropped elsewhere leaves the focus position and the focus widget the same.
    Which rows are visible can still change, since a :class:`ListBox` lays the view out around the focus row.

    Bounds, applied after each row is added:

    - *group_maxlen* drops the oldest row of the group that went over it.
    - *maxlen* counts the rows of all groups, headers and pinned rows excluded, and drops the oldest row of the
      earliest collapsed group that has rows, or else of the earliest expanded one.

    Signals, sent once per call after the call has finished its changes:

    - ``"modified"``, with no arguments, when anything visible changed.
    - ``"dropped"``, after it, once per group that lost rows through a bound: handlers receive the group and the
      number of rows this call dropped from it.

    A lookup, a step to the next or the previous position, and adding a row are O(1);
    a drop through *maxlen* scans the groups once, so the walker is meant for tens of groups.
    The walker is used from the loop thread only.

    >>> from urwid import ListBox, Text
    >>> walker = GroupedListWalker()
    >>> group = walker.add_group("Build", rows=[Text("compiling"), Text("linking")], expanded=True)
    >>> ListBox(walker).render((12, 4)).text
    [b'- Build     ', b'compiling   ', b'linking     ', b'            ']
    >>> group.expanded = False
    >>> ListBox(walker).render((12, 2)).text
    [b'+ Build     ', b'            ']
    """

    signals: typing.ClassVar[list[str]] = ["modified", "dropped"]

    def __init__(
        self,
        *,
        maxlen: int | None = None,
        group_maxlen: int | None = None,
        follow_end: bool = False,
    ) -> None:
        """Build an empty walker.

        :param maxlen: the most rows of all groups together, or ``None`` for no bound.
        :param group_maxlen: the most rows of each group added later, or ``None`` for no bound.
        :param follow_end: keep the focus on the newest row of an expanded group while rows are added to it,
            when the focus was on its newest row, or on its header or its pinned row while it had none.
            While the group keeps no row, the focus goes to its pinned row, else to its header.
        :raises ValueError: *maxlen* or *group_maxlen* is negative.
        """
        super().__init__()
        self._maxlen = _check_bound("maxlen", maxlen)
        self._group_maxlen = _check_bound("group_maxlen", group_maxlen)
        self.follow_end = follow_end
        self._head: RowGroup | None = None
        self._tail: RowGroup | None = None
        self._focus: tuple[RowGroup, int | None] | None = None
        self._total = 0
        self._visible = 0

    @property
    def maxlen(self) -> int | None:
        """The most rows of all groups together, or ``None``."""
        return self._maxlen

    @property
    def group_maxlen(self) -> int | None:
        """The most rows of each group added later, or ``None``."""
        return self._group_maxlen

    @property
    def groups(self) -> tuple[RowGroup, ...]:
        """The groups in order."""
        return tuple(self._iter_groups())

    def _iter_groups(self) -> Iterator[RowGroup]:
        """Yield the groups in order."""
        group = self._head
        while group is not None:
            yield group
            group = group._next_group  # pylint: disable=protected-access

    def __len__(self) -> int:
        """Return the number of visible items, headers included."""
        return self._visible

    # The group internals are read throughout: the two classes form one structure.
    # pylint: disable=protected-access

    def add_group(
        self,
        title: _TagMarkup | AbstractWidget,
        *,
        rows: Iterable[AbstractWidget] = (),
        pinned: AbstractWidget | None = None,
        expanded: bool = False,
        before: RowGroup | None = None,
    ) -> RowGroup:
        """Add a group with a new header, then add *rows* to it as :meth:`RowGroup.extend` does.

        A walker without a focus gives it to the new header.
        Every row is checked before the group is added, so a call that raises changes nothing.
        A row is checked once, when it is stored, and has to keep flow sizing while the group holds it:
        a :class:`Collapsible` with a box-only body loses flow sizing when expanded, so wrap that body in a
        :class:`BoxAdapter`.
        With :attr:`follow_end`, a group added at the end takes the focus from the last visible item:
        on its newest row when it is expanded and keeps one, else on its pinned row when it is expanded and has one,
        else on its header.

        :param title: the header title: text markup or a flow widget.
        :param rows: the first rows.
        :param pinned: the :attr:`~RowGroup.pinned` row, or ``None`` for none.
        :param expanded: the initial state of the header.
        :param before: the group to insert the new one before, or ``None`` to add it at the end.
        :returns: the new group.
        :raises TypeError: a row, or *pinned*, is not a widget.
        :raises ValueError: a row, or *pinned*, does not support flow sizing.
            It is also raised when *before* is not a group of this walker.
        :raises CollapsibleError: *title* is a widget without flow sizing.
        """
        checked = _check_rows(rows)
        checked_pinned = None if pinned is None else _check_rows((pinned,))[0]
        if before is not None and not self._owns(before):
            raise ValueError(f"{before!r} is not a group of this walker")
        group = RowGroup(CollapsibleTitle(title, expanded=expanded), maxlen=self._group_maxlen)
        group._pinned = checked_pinned
        follow = self.follow_end and before is None and self._focus is not None and self._focus == self._last_item()
        self._link(group, before)
        self._visible += 1 + (checked_pinned is not None and expanded)
        if self._focus is None or follow:
            self._focus = (group, None)
        self._add_rows(group, checked, follow=follow, changed=True)
        return group

    def remove_group(self, group: RowGroup) -> None:
        """Remove *group* from the walker.

        The group keeps its rows and takes later rows, but the walker no longer shows it.

        ::

            group not in this walker -> ValueError
            focus inside the group?
            +- next group      -> focus its header
            +- else previous   -> focus its header
            +- else            -> no focus
            unlink the group from its neighbours, the head and the tail
            stop following its header; the group sends nothing from now on
            -> "modified"

        :raises ValueError: *group* is not a group of this walker.
        """
        if not self._owns(group):
            raise ValueError(f"{group!r} is not a group of this walker")
        prev_group = None if group._prev_group is None else group._prev_group()
        next_group = group._next_group
        if self._focus is not None and self._focus[0] is group:
            neighbour = next_group if next_group is not None else prev_group
            self._focus = None if neighbour is None else (neighbour, None)
        if prev_group is None:
            self._head = next_group
        else:
            prev_group._next_group = next_group
        if next_group is None:
            self._tail = prev_group
        else:
            next_group._prev_group = group._prev_group
        if group._signal_key is not None:
            signals.disconnect_signal_by_key(group.header, "postchange", group._signal_key)
        group._walker = group._prev_group = group._next_group = group._signal_key = None
        self._visible -= 1 + group._visible_rows()
        self._total -= len(group)
        self._modified()

    def _owns(self, group: RowGroup) -> bool:
        """Return whether *group* is attached to this walker."""
        return isinstance(group, RowGroup) and group._walker is not None and group._walker() is self

    def _link(self, group: RowGroup, before: RowGroup | None) -> None:
        """Insert *group* before *before*, or at the end, and follow its header's state."""
        group._walker = weakref.ref(self)
        if before is None:
            group._prev_group = None if self._tail is None else weakref.ref(self._tail)
            if self._tail is None:
                self._head = group
            else:
                self._tail._next_group = group
            self._tail = group
        else:
            group._prev_group = before._prev_group
            group._next_group = before
            prev_group = None if before._prev_group is None else before._prev_group()
            if prev_group is None:
                self._head = group
            else:
                prev_group._next_group = group
            before._prev_group = weakref.ref(group)
        group._signal_key = signals.connect_signal(
            group.header,
            "postchange",
            GroupedListWalker._header_toggled,
            weak_args=(self, group),
        )

    def _last_item(self) -> tuple[RowGroup, int | None] | None:
        """Return the last visible position, or ``None`` while the walker is empty."""
        if self._tail is None:
            return None
        last = self._tail._last_shown() if self._tail.expanded else None
        return self._tail, last

    def _header_toggled(self, group: RowGroup, _header: CollapsibleTitle, _old: bool) -> None:
        """Show or hide the rows of *group*.

        A collapse moves a focus on one of its rows to its header.
        """
        if group.expanded:
            self._visible += group._shown_while_expanded()
        else:
            self._visible -= group._shown_while_expanded()
            if self._focus is not None and self._focus[0] is group:
                self._focus = (group, None)
        self._modified()

    def _set_pinned(self, group: RowGroup, row: AbstractFlowWidget | None) -> None:
        """Set the pinned row of *group*, as :attr:`RowGroup.pinned` describes."""
        shown = group.expanded and (group._pinned is not None or row is not None)
        if group.expanded:
            self._visible += (row is not None) - (group._pinned is not None)
        group._pinned = row
        focus = self._focus
        if row is None and focus == (group, RowGroup.PINNED):
            self._focus = (group, None)
        if shown or self._focus != focus:
            self._modified()

    def _add_rows(
        self,
        group: RowGroup,
        rows: list[AbstractFlowWidget],
        *,
        follow: bool = False,
        changed: bool = False,
    ) -> None:
        """Store *rows* in *group*, apply the bounds and the focus rules, then send the signals.

        :param follow: move the focus to the newest row of *group*, as :meth:`add_group` decides.
        :param changed: something visible already changed before this call.
        """
        focus = self._focus
        if not follow and self.follow_end and focus is not None and focus[0] is group and group.expanded:
            follow = focus[1] == group._last() if group._rows else focus[1] in {None, RowGroup.PINNED}
        dropped: collections.Counter[RowGroup] = collections.Counter()
        for row in rows:
            group._store(row)
            self._total += 1
            if group.expanded:
                self._visible += 1
                changed = True
            if group._maxlen is not None and len(group) > group._maxlen:
                changed |= self._drop(group, dropped)
            while self._maxlen is not None and self._total > self._maxlen:
                changed |= self._drop(self._victim(), dropped)
        if follow and group.expanded:
            self._focus = (group, group._last_shown())
        elif (
            self._focus is not None
            and self._focus[1] not in {None, RowGroup.PINNED}
            and self._focus[1] not in self._focus[0]._rows
        ):
            kept = self._focus[0]
            self._focus = (kept, kept._first if kept._rows else None)
        changed |= self._focus != focus
        if changed:
            self._modified()
        for lost, count in dropped.items():
            signals.emit_signal(self, "dropped", lost, count)

    def _victim(self) -> RowGroup:
        """Return the group that loses a row through :attr:`maxlen`.

        It is the earliest collapsed group that has rows, or else the earliest expanded one.
        """
        first_expanded = None
        for group in self._iter_groups():
            if not group._rows:
                continue
            if not group.expanded:
                return group
            if first_expanded is None:
                first_expanded = group
        if first_expanded is None:
            raise RuntimeError("the total row count is above zero, so a group has rows")
        return first_expanded

    def _drop(self, group: RowGroup, dropped: collections.Counter[RowGroup]) -> bool:
        """Drop the oldest row of *group*, count it, and return whether a visible row went."""
        group._drop_oldest()
        dropped[group] += 1
        self._total -= 1
        if group.expanded:
            self._visible -= 1
            return True
        return False

    def _clear_group(self, group: RowGroup) -> None:
        """Remove every row of *group*, as :meth:`RowGroup.clear` describes."""
        visible_rows = len(group) if group.expanded else 0
        self._total -= len(group)
        self._visible -= visible_rows
        group._rows.clear()
        group._first = group._next
        focus = self._focus
        if focus is not None and focus[0] is group and focus[1] not in {None, RowGroup.PINNED}:
            self._focus = (group, None)
        if visible_rows or self._focus != focus:
            self._modified()

    def _check_position(self, position: tuple[RowGroup, int | None]) -> AbstractFlowWidget:
        """Return the widget at the visible *position*.

        :raises IndexError: *position* is not a visible item of this walker.
        """
        try:
            group, number = position
        except (TypeError, ValueError):
            raise IndexError(f"{position!r} is not a position of this walker") from None
        if not self._owns(group):
            raise IndexError(f"{position!r} is not a position of this walker")
        if number is None:
            return group.header
        if number == RowGroup.PINNED and group.expanded and group._pinned is not None:
            return group._pinned
        if not group.expanded or number not in group._rows:
            raise IndexError(f"no visible row at {position!r}")
        return group._rows[number]

    def __getitem__(self, position: tuple[RowGroup, int | None]) -> AbstractFlowWidget:
        """Return the header or the row at *position*.

        :raises IndexError: *position* is not a visible item of this walker.
        """
        return self._check_position(position)

    def get_focus(self) -> tuple[AbstractFlowWidget, tuple[RowGroup, int | None]] | tuple[None, None]:
        """Return the ``(widget, position)`` in focus, or ``(None, None)`` while the walker is empty."""
        if self._focus is None:
            return None, None
        return self._check_position(self._focus), self._focus

    def set_focus(self, position: tuple[RowGroup, int | None]) -> None:
        """Move the focus to *position*.

        :raises IndexError: *position* is not a visible item of this walker.
        """
        self._check_position(position)
        self._focus = position
        self._modified()

    def next_position(self, position: tuple[RowGroup, int | None]) -> tuple[RowGroup, int | None]:
        """Return the visible position after *position*.

        :raises IndexError: there is none, or *position* is not a visible item of this walker.
        """
        self._check_position(position)
        group, number = position
        if number is None and group.expanded and group._pinned is not None:
            return group, RowGroup.PINNED
        if group.expanded and group._rows:
            following = group._first if number is None or number == RowGroup.PINNED else number + 1
            if following < group._next:
                return group, following
        if group._next_group is None:
            raise IndexError(f"no visible item after {position!r}")
        return group._next_group, None

    def prev_position(self, position: tuple[RowGroup, int | None]) -> tuple[RowGroup, int | None]:
        """Return the visible position before *position*.

        :raises IndexError: there is none, or *position* is not a visible item of this walker.
        """
        self._check_position(position)
        group, number = position
        if number == RowGroup.PINNED:
            return group, None
        if number is not None:
            if number > group._first:
                return group, number - 1
            return group, (None if group._pinned is None else RowGroup.PINNED)
        prev_group = None if group._prev_group is None else group._prev_group()
        if prev_group is None:
            raise IndexError(f"no visible item before {position!r}")
        return prev_group, (prev_group._last_shown() if prev_group.expanded else None)

    def positions(self, *, reverse: bool = False) -> Iterator[tuple[RowGroup, int | None]]:
        """Yield the visible positions in order, without visiting the rows of collapsed groups.

        :param reverse: yield them from the last to the first.
        """
        if not reverse:
            for group in self._iter_groups():
                yield group, None
                if group.expanded:
                    if group._pinned is not None:
                        yield group, RowGroup.PINNED
                    for number in range(group._first, group._next):
                        yield group, number
            return
        previous = self._tail
        while previous is not None:
            if previous.expanded:
                for number in range(previous._next - 1, previous._first - 1, -1):
                    yield previous, number
                if previous._pinned is not None:
                    yield previous, RowGroup.PINNED
            yield previous, None
            previous = None if previous._prev_group is None else previous._prev_group()
