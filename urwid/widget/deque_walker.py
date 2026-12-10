# Urwid DequeWalker classes
#    Copyright (C) 2026  urwid contributors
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

"""List walkers backed by a monitored deque."""

from __future__ import annotations

import operator
import typing
from collections import deque
from collections.abc import Iterable

from .list_walker import _REVERSE_NOT_GIVEN, ListWalker, ListWalkerError, _positions_reverse, _set_focus
from .monitored_deque import MonitoredDeque, MonitoredFocusDeque

if typing.TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Self

    # Imported by name for type checkers, see urwid._deprecation.
    from typing_extensions import deprecated
else:
    from urwid._deprecation import deprecated

_T = typing.TypeVar("_T")

__all__ = ("SimpleDequeWalker", "SimpleFocusDequeWalker")


class _DequeWalker(deque[_T]):
    """Construct walker results without treating their capacity as a wrap setting."""

    wrap_around: bool

    def copy(self) -> Self:
        """Return a shallow copy with the same capacity and wrapping setting."""
        result = type(self)(self) if self.maxlen is None else type(self)(self, maxlen=self.maxlen)
        result.wrap_around = self.wrap_around
        return result

    __copy__ = copy

    def __add__(self, other: deque[_T]) -> Self:
        """Concatenate deques, retaining this walker's capacity and wrapping setting."""
        if not isinstance(other, deque):
            return NotImplemented
        result = self.copy()
        deque.__iadd__(result, other)
        return result

    def __mul__(self, multiplier: typing.SupportsIndex) -> Self:
        """Repeat contents in a new walker with the same capacity and wrapping setting."""
        try:
            count = operator.index(multiplier)
        except TypeError:
            return NotImplemented
        result = self.copy()
        deque.__imul__(result, count)
        return result

    __rmul__ = __mul__

    def __reduce__(self) -> tuple[typing.Any, ...]:
        """Pass the capacity in its walker constructor position when reconstructing."""
        factory, _args, state, *_items = super().__reduce__()
        # Pass the items to the constructor: restored after the state, they would clamp the focus.
        contents = list(self)
        walker_args = (contents,) if self.maxlen is None else (contents, self.wrap_around, self.maxlen)
        return factory, walker_args, state


class SimpleDequeWalker(
    _DequeWalker[_T],
    MonitoredDeque[_T],
    ListWalker[int, _T],
):
    """A :class:`ListWalker` backed by a :class:`MonitoredDeque`.

    Mirrors :class:`SimpleListWalker` method-for-method,
    adapted to ``deque``'s narrower API (in particular, ``maxlen``-bounded eviction).

    .. note::
        :meth:`ListWalker.get_focus`/:meth:`ListWalker.get_next`/:meth:`ListWalker.get_prev`
        (inherited, unmodified) index via ``self[position]``, and ``deque.__getitem__``
        is O(n) (linked-block structure) rather than a list's O(1)
        -- worth bearing in mind for a very large unbounded deque,
        though the bounded/``maxlen`` scrollback use case this class targets is small enough
        that it does not matter in practice. No caching layer is provided.
    """

    def __init__(self, contents: Iterable[_T], wrap_around: bool = False, maxlen: int | None = None) -> None:
        """Initialize a deque walker, which can be treated as a deque since it inherits :class:`MonitoredDeque`.

        Changes made to this object (when it is treated as a deque) are detected automatically
        and will cause ListBox objects using this list walker to be updated.

        :param contents: iterable to copy into this object
        :param wrap_around: if true, jumps to beginning/end of deque on move
        :param maxlen: if set, bounds the deque's length; the oldest items are silently evicted
            from the opposite end once full
        :raises ListWalkerError: *contents* is not iterable.
        """
        if not isinstance(contents, Iterable):
            raise ListWalkerError(f"SimpleDequeWalker expecting iterable object, got: {contents!r}")
        super().__init__(contents, maxlen)
        self.focus = 0
        self.wrap_around = wrap_around

    @property
    def contents(self) -> SimpleDequeWalker[_T]:
        """Return self.

        Provides compatibility with old SimpleListWalker class.
        """
        return self

    def _modified(self) -> None:
        if self.focus >= len(self):
            self.focus = max(0, len(self) - 1)
        ListWalker._modified(self)

    def copy(self) -> Self:
        """Return a shallow copy with the same capacity, wrapping setting and focus."""
        result = super().copy()
        result.focus = self.focus
        return result

    __copy__ = copy

    def set_modified_callback(self, callback: Callable[[], typing.Any]) -> typing.NoReturn:
        """Raise :exc:`NotImplementedError`: this function inherited from MonitoredDeque is not implemented here.

        Use ``connect_signal(list_walker, "modified", ...)`` instead.

        :raises NotImplementedError: always
        """
        raise NotImplementedError('Use connect_signal(list_walker, "modified", ...) instead.')

    def set_focus(self, position: int) -> None:
        """Set focus position.

        :param position: position to focus
        :raises IndexError: if there is no widget at ``position``
        """
        if not 0 <= position < len(self):
            raise IndexError(f"No widget at position {position}")

        self.focus = position
        self._modified()

    def next_position(self, position: int) -> int:
        """Return position after ``position``.

        :param position: position to start from
        :raises IndexError: if there is no next position and ``wrap_around`` is false
        """
        if len(self) - 1 <= position:
            if self.wrap_around:
                return 0
            raise IndexError
        return position + 1

    def prev_position(self, position: int) -> int:
        """Return position before ``position``.

        :param position: position to start from
        :raises IndexError: if there is no previous position and ``wrap_around`` is false
        """
        if position <= 0:
            if self.wrap_around:
                return len(self) - 1
            raise IndexError
        return position - 1

    @typing.overload
    def positions(self, *, reverse: bool = False) -> Iterable[int]: ...

    @typing.overload
    @deprecated(
        "Passing reverse to positions() positionally is deprecated. Pass it by keyword instead. "
        "Deprecated since urwid 5.0.0, will be removed in version 8.0.",
        category=None,
    )
    def positions(self, reverse: bool, /) -> Iterable[int]: ...

    def positions(self, *args: bool, reverse: object = _REVERSE_NOT_GIVEN) -> Iterable[int]:
        """Return an iterable of positions. Optional method.

        :param args: *reverse* passed positionally, the deprecated form
        :param reverse: if true, return positions in reverse order
        :raises TypeError: more than one positional argument is given, or *reverse* is given both ways.

        .. deprecated:: 5.0.0
            Passing *reverse* positionally is deprecated. Pass it by keyword.
        """
        if _positions_reverse(args, reverse=reverse):
            return range(len(self) - 1, -1, -1)
        return range(len(self))

    def position_index(self, position: int) -> int:
        """Return the number of positions before *position*.

        A position is an index, so it is *position* itself.
        See :ref:`list-walker-interface`.

        >>> SimpleDequeWalker([]).position_index(3)
        3
        """
        return position


class SimpleFocusDequeWalker(
    _DequeWalker[_T],
    MonitoredFocusDeque[_T],
    ListWalker[int, _T],
):
    """A :class:`ListWalker` backed by a :class:`MonitoredFocusDeque`.

    Mirrors :class:`SimpleFocusListWalker` method-for-method, adapted to
    ``deque``'s narrower API. See the performance caveat documented on
    :class:`SimpleDequeWalker` -- it applies equally here.
    """

    def __init__(
        self,
        contents: Iterable[_T],
        wrap_around: bool = False,
        maxlen: int | None = None,
        *,
        focus: int = 0,
        follow_end: bool = False,
    ) -> None:
        """Build the walker, wrapping *contents* in a focus-tracking deque.

        This class inherits :class:`MonitoredFocusDeque`, which means it can be treated as a deque.

        Changes made to this object (when it is treated as a deque) are detected automatically
        and will cause ListBox objects using this list walker to be updated.

        Also, items added or removed before the widget in focus with normal deque methods --
        including eviction caused by ``maxlen`` -- will cause the focus to be updated
        intelligently.

        :param contents: iterable to copy into this object
        :param wrap_around: if true, jumps to beginning/end of deque on move
        :param maxlen: if set, bounds the deque's length; the oldest items are silently evicted
            from the opposite end once full, and focus is adjusted to keep tracking a sensible
            item (see :class:`MonitoredFocusDeque`)
        :param focus: the index of the initial focus item
        :param follow_end: if true, items added after a focused last item take the focus, so a :class:`ListBox`
            showing a growing log keeps showing its newest line until the user moves the focus up;
            see :attr:`MonitoredFocusDeque.follow_end`
        :raises ListWalkerError: *contents* is not iterable.
        :raises TypeError: *focus* is not an integer.
        :raises IndexError: *focus* is not an index of the items kept, which is ignored when there are none.
        """
        if not isinstance(contents, Iterable):
            raise ListWalkerError(f"SimpleFocusDequeWalker expecting iterable object, got: {contents!r}")
        super().__init__(contents, maxlen, focus=focus, follow_end=follow_end)
        self.wrap_around = wrap_around

    def copy(self) -> Self:
        """Return a shallow copy with the same capacity, wrapping and :attr:`follow_end` settings, and focus."""
        result = super().copy()
        result.follow_end = self.follow_end
        if (focus := self.focus) is not None:
            result.focus = focus
        return result

    __copy__ = copy

    def _modified(self) -> None:
        # Prefer ListWalker's signal emission over MonitoredDeque's callback hook.
        ListWalker._modified(self)

    def set_modified_callback(self, callback: typing.Any) -> typing.NoReturn:
        """Raise :exc:`NotImplementedError`: this function inherited from MonitoredFocusDeque is not implemented here.

        Use ``connect_signal(list_walker, "modified", ...)`` instead.

        :raises NotImplementedError: always
        """
        raise NotImplementedError('Use connect_signal(list_walker, "modified", ...) instead.')

    def set_focus(self, position: int) -> None:
        """Set focus position.

        :param position: position to focus
        :raises IndexError: *position* is out of range.
        :raises TypeError: *position* is not an integer.
        :raises BaseException: whatever a focus callback of the deque raises.
            ``"modified"`` is still sent when the focus moved before the callback raised.
        """
        _set_focus(self, position, self._modified)

    def next_position(self, position: typing.SupportsIndex) -> int:
        """Return position after ``position``.

        :param position: position to start from
        :raises IndexError: if there is no next position and ``wrap_around`` is false
        """
        pos = int(position)
        if len(self) - 1 <= pos:
            if self.wrap_around:
                return 0
            raise IndexError
        return pos + 1

    def prev_position(self, position: typing.SupportsIndex) -> int:
        """Return position before ``position``.

        :param position: position to start from
        :raises IndexError: if there is no previous position and ``wrap_around`` is false
        """
        pos = int(position)
        if pos <= 0:
            if self.wrap_around:
                return len(self) - 1
            raise IndexError
        return pos - 1

    @typing.overload
    def positions(self, *, reverse: bool = False) -> Iterable[int]: ...

    @typing.overload
    @deprecated(
        "Passing reverse to positions() positionally is deprecated. Pass it by keyword instead. "
        "Deprecated since urwid 5.0.0, will be removed in version 8.0.",
        category=None,
    )
    def positions(self, reverse: bool, /) -> Iterable[int]: ...

    def positions(self, *args: bool, reverse: object = _REVERSE_NOT_GIVEN) -> Iterable[int]:
        """Return an iterable of positions. Optional method.

        :param args: *reverse* passed positionally, the deprecated form
        :param reverse: if true, return positions in reverse order
        :raises TypeError: more than one positional argument is given, or *reverse* is given both ways.

        .. deprecated:: 5.0.0
            Passing *reverse* positionally is deprecated. Pass it by keyword.
        """
        if _positions_reverse(args, reverse=reverse):
            return range(len(self) - 1, -1, -1)
        return range(len(self))

    def position_index(self, position: int) -> int:
        """Return the number of positions before *position*.

        A position is an index, so it is *position* itself.
        See :ref:`list-walker-interface`.

        >>> SimpleFocusDequeWalker([]).position_index(3)
        3
        """
        return position
