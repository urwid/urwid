# Urwid ListWalker classes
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

"""List walkers: the objects that supply widgets to a ListBox."""

from __future__ import annotations

import typing
from collections.abc import Iterable

from urwid import _deprecation, signals

from .monitored_list import MonitoredFocusList, MonitoredList

if typing.TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Self

    from .monitored_deque import MonitoredFocusDeque
    from .widget import AbstractWidget

    _T = typing.TypeVar("_T")
    _K = typing.TypeVar("_K")
    _K_contra = typing.TypeVar("_K_contra", contravariant=True)
    _V_co = typing.TypeVar("_V_co", covariant=True)

    class ListWalkerContainer(typing.Protocol[_K, _V_co]):
        """Protocol for a positionable container a :class:`ListWalker` can page through."""

        def __getitem__(self, key: _K) -> _V_co: ...

        def next_position(self, position: _K) -> _K:
            """Return the position following `position`."""
            ...

        def prev_position(self, position: _K) -> _K:
            """Return the position preceding `position`."""
            ...

    class ListBoxContentsProto(typing.Protocol[_K_contra]):
        """Read-only `(widget, options)` view over the :class:`ListBox` body."""

        def __getitem__(self, key: _K_contra) -> tuple[AbstractWidget, None]: ...

        def __len__(self) -> int: ...

    # Imported by name for type checkers, see urwid._deprecation.
    from typing_extensions import deprecated
else:
    from urwid._deprecation import deprecated

    _T = typing.TypeVar("_T")
    _K = typing.TypeVar("_K")
    _V_co = typing.TypeVar("_V_co", covariant=True)

# Default of the ``reverse`` keyword of ``positions()``, which tells an omitted keyword from an explicit ``None``.
_REVERSE_NOT_GIVEN: typing.Final = object()

__all__ = (
    "EstimatedSized",
    "ListWalker",
    "ListWalkerError",
    "ScrollSupportingBody",
    "SimpleFocusListWalker",
    "SimpleListWalker",
)


class ListWalkerError(Exception):
    """ListWalker related errors."""


@typing.runtime_checkable
class ScrollSupportingBody(typing.Protocol[_K]):
    """Protocol for ListWalkers."""

    def get_focus(self) -> tuple[AbstractWidget, _K] | tuple[None, None]:
        """Return the ``(widget, position)`` currently in focus, or ``(None, None)`` if the body is empty."""
        ...

    def set_focus(self, position: _K, /) -> None:
        """Set the focus to *position*."""

    def get_next(self, position: _K, /) -> tuple[AbstractWidget, _K] | tuple[None, None]:
        """Return the ``(widget, position)`` after *position*, or ``(None, None)`` if there is none."""
        ...

    def get_prev(self, position: _K, /) -> tuple[AbstractWidget, _K] | tuple[None, None]:
        """Return the ``(widget, position)`` before *position*, or ``(None, None)`` if there is none."""
        ...


@typing.runtime_checkable
class EstimatedSized(typing.Protocol):
    """Widget can estimate it's size.

    PEP 424 defines API for memory-efficiency.
    For the ListBox it's a sign of the limited body length.
    The main use-case is lazy-load, where real length calculation is expensive.
    """

    def __length_hint__(self) -> int:
        """Return an estimate of the number of items, per PEP 424."""
        ...


class ListWalker(
    typing.Generic[_K, _V_co],
    metaclass=signals.MetaSignals,
):
    """Base class for objects that supply widgets to a :class:`ListBox` on demand, by position."""

    # mixin not named as mixin
    signals: typing.ClassVar[list[str]] = ["modified"]

    def _modified(self) -> None:
        signals.emit_signal(self, "modified")

    def get_focus(self) -> tuple[_V_co, _K] | tuple[None, None]:
        """Return the ``(widget, position)`` currently in focus.

        This default implementation relies on a ``focus`` attribute and a ``__getitem__()``
        method defined in a subclass.

        Override and don't call this method if these are not defined.

        :returns: ``(widget, position)`` or ``(None, None)``
        """
        try:
            # pylint: disable=no-member,unsubscriptable-object
            focus = self.focus  # type: ignore[attr-defined]  # we're OK with fail
            return typing.cast("ListWalkerContainer[_K, _V_co]", self)[focus], focus
        except (IndexError, KeyError, TypeError):
            return None, None

    def get_next(
        self,
        position: _K,
    ) -> tuple[_V_co, _K] | tuple[None, None]:
        """Return the ``(widget, position)`` after ``position``.

        This default implementation relies on a ``next_position()`` method and a
        ``__getitem__()`` method defined in a subclass.

        Override and don't call this method if these are not defined.

        :param position: position to start from
        :returns: ``(widget, position)`` or ``(None, None)``
        """
        try:
            # pylint: disable=no-member,unsubscriptable-object
            position = typing.cast("ListWalkerContainer[_K, _V_co]", self).next_position(position)
            return typing.cast("ListWalkerContainer[_K, _V_co]", self)[position], position
        except (IndexError, KeyError):
            return None, None

    def get_prev(
        self,
        position: _K,
    ) -> tuple[_V_co, _K] | tuple[None, None]:
        """Return the ``(widget, position)`` before ``position``.

        This default implementation relies on a ``prev_position()`` method and a
        ``__getitem__()`` method defined in a subclass.

        Override and don't call this method if these are not defined.

        :param position: position to start from
        :returns: ``(widget, position)`` or ``(None, None)``
        """
        try:
            # pylint: disable=no-member,unsubscriptable-object
            position = typing.cast("ListWalkerContainer[_K, _V_co]", self).prev_position(position)
            return typing.cast("ListWalkerContainer[_K, _V_co]", self)[position], position
        except (IndexError, KeyError):
            return None, None


class SimpleListWalker(
    MonitoredList[_T],
    ListWalker[int, _T],
):
    """ListWalker that presents a plain list of widgets, addressed by integer position."""

    def __init__(self, contents: Iterable[_T], wrap_around: bool = False) -> None:
        """Initialize a list walker, which can be treated as a list since it inherits :class:`MonitoredList`.

        Changes made to this object (when it is treated as a list) are detected automatically
        and will cause ListBox objects using this list walker to be updated.

        :param contents: list to copy into this object
        :param wrap_around: if true, jumps to beginning/end of list on move
        :raises ListWalkerError: *contents* is not iterable.
        """
        if not isinstance(contents, Iterable):
            raise ListWalkerError(f"SimpleListWalker expecting list like object, got: {contents!r}")
        super().__init__(contents)
        self.focus = 0
        self.wrap_around = wrap_around

    @property
    def contents(self) -> Self:
        """Return self.

        Provides compatibility with old SimpleListWalker class.
        """
        return self

    def _modified(self) -> None:
        if self.focus >= len(self):
            self.focus = max(0, len(self) - 1)
        ListWalker._modified(self)

    def set_modified_callback(self, callback: Callable[[], typing.Any]) -> typing.NoReturn:
        """Raise :exc:`NotImplementedError`: this function inherited from MonitoredList is not implemented here.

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

        >>> SimpleListWalker([]).position_index(3)
        3
        """
        return position


class SimpleFocusListWalker(
    MonitoredFocusList[_T],
    ListWalker[int, _T],
):
    """ListWalker like :class:`SimpleListWalker` that also keeps focus tracking items across edits."""

    def __init__(
        self,
        contents: Iterable[_T],
        wrap_around: bool = False,
        *,
        focus: int = 0,
        follow_end: bool = False,
    ) -> None:
        """Initialize a list walker, which can be treated as a list since it inherits :class:`MonitoredList`.

        Changes made to this object (when it is treated as a list) are detected automatically
        and will cause ListBox objects using this list walker to be updated.

        Also, items added or removed before the widget in focus with normal list methods will
        cause the focus to be updated intelligently.

        :param contents: list to copy into this object
        :param wrap_around: if true, jumps to beginning/end of list on move
        :param focus: the index of the initial focus item
        :param follow_end: if true, items added after a focused last item take the focus, so a :class:`ListBox`
            showing a growing log keeps showing its newest line until the user moves the focus up;
            see :attr:`MonitoredFocusList.follow_end`
        :raises ListWalkerError: *contents* is not iterable.
        :raises TypeError: *focus* is not an integer.
        :raises IndexError: *focus* is not an index of *contents*' items, which is ignored when there are none.
        """
        if not isinstance(contents, Iterable):
            raise ListWalkerError(f"SimpleFocusListWalker expecting iterable object, got: {contents!r}")
        super().__init__(contents, focus=focus, follow_end=follow_end)
        self.wrap_around = wrap_around

    def _modified(self) -> None:
        # Prefer ListWalker's signal emission over MonitoredList's callback hook.
        ListWalker._modified(self)

    def set_modified_callback(self, callback: typing.Any) -> typing.NoReturn:
        """Raise :exc:`NotImplementedError`: this function inherited from MonitoredList is not implemented here.

        Use ``connect_signal(list_walker, "modified", ...)`` instead.

        :raises NotImplementedError: always
        """
        raise NotImplementedError('Use connect_signal(list_walker, "modified", ...) instead.')

    def set_focus(self, position: int) -> None:
        """Set focus position.

        :param position: position to focus
        :raises IndexError: *position* is out of range.
        :raises TypeError: *position* is not an integer.
        :raises BaseException: whatever a focus callback of the list raises.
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

        >>> SimpleFocusListWalker([]).position_index(3)
        3
        """
        return position


def _positions_reverse(args: tuple[bool, ...], *, reverse: object) -> bool:
    """Return the *reverse* argument of a ``positions()`` call that may still pass it positionally.

    :param args: the positional arguments of the call
    :param reverse: the keyword argument of the call, ``_REVERSE_NOT_GIVEN`` when it is not given
    :raises TypeError: more than one positional argument is given, or *reverse* is given both ways.
    :warns DeprecationWarning: *reverse* is passed positionally.
    """
    if not args:
        return reverse is not _REVERSE_NOT_GIVEN and bool(reverse)
    if len(args) > 1:
        msg = f"positions() takes at most 1 positional argument ({len(args)} given)"
        raise TypeError(msg)
    if reverse is not _REVERSE_NOT_GIVEN:
        msg = "positions() got multiple values for argument 'reverse'"
        raise TypeError(msg)
    _deprecation.warn(
        "Passing reverse to positions() positionally is deprecated. Pass it by keyword instead.",
        since="5.0.0",
        removed_in="8.0",
    )
    return args[0]


def _set_focus(
    focus_list: MonitoredFocusList[typing.Any] | MonitoredFocusDeque[typing.Any],
    index: int,
    modified: Callable[[], typing.Any],
) -> None:
    """Move the focus of *focus_list*, a list walker's focus, to *index*, then call *modified*.

    A focus moved callback of *focus_list* runs after the move, so *modified* is also called when it raises.
    A list box showing the walker has to redraw the focus that moved.

    :param focus_list: the list holding the walker's focus
    :param index: the new focus index
    :param modified: sends the walker's ``"modified"``
    :raises BaseException: whatever the focus setter of *focus_list* or its callbacks raise.
    """
    old_focus = focus_list.focus
    try:
        focus_list.focus = index
    except BaseException:
        if focus_list.focus != old_focus:
            modified()
        raise
    modified()
