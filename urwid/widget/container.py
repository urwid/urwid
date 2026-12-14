"""Mixins that give container widgets their common API."""

from __future__ import annotations

import abc
import contextlib
import enum
import inspect
import sys
import typing
import warnings
import weakref

from urwid.canvas import CompositeCanvas
from urwid.command_map import Command

from .attr_map import _attr_map_dict
from .constants import Sizing, WHSettings
from .widget import _FOCUS_REQUEST, AbstractWidget, Widget, WidgetWarning, _FocusRequest, _select_enter_child

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Generator, Hashable, Iterable, Iterator, Mapping, MutableSequence, Sequence

    from urwid.canvas import Canvas
    from urwid.command_map import CommandMap

    from .attr_map import _AttrMapLike
    from .monitored_list import MonitoredFocusList

    # A function that gives the map marking a container's focus child while the container renders without focus.
    _UnfocusedFocusAttrFunc: typing.TypeAlias = Callable[[AbstractWidget], _AttrMapLike | None]

    _KT_contra = typing.TypeVar("_KT_contra", contravariant=True)

    class WidgetContainerProto(typing.Protocol[_KT_contra]):
        """Structural type for a container's ``contents`` mapping, indexable by position."""

        def __getitem__(
            self,
            index: _KT_contra,
        ) -> tuple[AbstractWidget, typing.Any]:
            """Return the `(widget, options)` entry at `index`."""
            ...

    class WidgetContainerMixinProto(AbstractWidget, typing.Protocol[_KT_contra]):
        """Structural type for a widget exposing ``contents`` and a settable ``focus_position``."""

        @property
        def contents(self) -> WidgetContainerProto[_KT_contra]:
            """Return the container's contents, indexable by position."""
            ...

        @property
        def focus_position(self) -> int | str:
            """Return the position of the container's currently focused element."""
            ...

        @focus_position.setter
        def focus_position(self, position: int | str) -> None: ...

else:
    _KT_contra = typing.TypeVar("_KT_contra", contravariant=True)

    class WidgetContainerMixinProto(typing.Protocol[_KT_contra]):
        """Generic protocol support."""


_ContentsItem = typing.TypeVar("_ContentsItem", bound=tuple[AbstractWidget, typing.Any])


class _ContainerElementSizingFlag(enum.IntEnum):
    """Bitfield describing the sizing modes and the width/height setting a container element supports.

    .. note::
        Ideally this would be an :class:`enum.IntFlag` coupled with :func:`enum.auto`, but doing many bitwise
        operations on an ``IntFlag`` - which happens when widgets are deeply nested - is orders of magnitude
        slower than doing the same operations on an :class:`enum.IntEnum`.
    """

    # fmt: off
    NONE      = 0b000000
    BOX       = 0b000001
    FLOW      = 0b000010
    FIXED     = 0b000100
    WH_WEIGHT = 0b001000
    WH_PACK   = 0b010000
    WH_GIVEN  = 0b100000
    # fmt: on

    @staticmethod
    def reverse_flag(bitfield: int) -> tuple[frozenset[Sizing], WHSettings | None]:
        """Get flag in public API format."""
        sizing: set[Sizing] = set()

        if bitfield & _ContainerElementSizingFlag.BOX:
            sizing.add(Sizing.BOX)
        if bitfield & _ContainerElementSizingFlag.FLOW:
            sizing.add(Sizing.FLOW)
        if bitfield & _ContainerElementSizingFlag.FIXED:
            sizing.add(Sizing.FIXED)

        if bitfield & _ContainerElementSizingFlag.WH_WEIGHT:
            return frozenset(sizing), WHSettings.WEIGHT
        if bitfield & _ContainerElementSizingFlag.WH_PACK:
            return frozenset(sizing), WHSettings.PACK
        if bitfield & _ContainerElementSizingFlag.WH_GIVEN:
            return frozenset(sizing), WHSettings.GIVEN
        return frozenset(sizing), None

    @staticmethod
    def log_string(bitfield: int) -> str:
        """Get desctiprion in public API format."""
        sizing, render = _ContainerElementSizingFlag.reverse_flag(bitfield)
        render_string = f" {render.upper()}" if render else ""
        return "|".join(sorted(mode.upper() for mode in sizing)) + render_string


_SELECT_COMMANDS: typing.Final = frozenset((Command.SELECT_NEXT, Command.SELECT_PREVIOUS))
# The Widget.focus_position property, which raises IndexError: a container that keeps it has no positions.
_WIDGET_FOCUS_POSITION: typing.Final = inspect.getattr_static(Widget, "focus_position")


@contextlib.contextmanager
def _focus_request_scope() -> Generator[_FocusRequest]:
    """Collect a :meth:`Widget.request_focus` call made by a child's ``mouse_event()`` inside the ``with`` block.

    The container reads the request only after a normal exit, and applies it there.
    """
    request = _FocusRequest()
    token = _FOCUS_REQUEST.set(request)
    try:
        yield request
    finally:
        _FOCUS_REQUEST.reset(token)


def _apply_focus_request(
    container: Widget,
    position: typing.Any,
    child: AbstractWidget,
    focus_before: typing.Any,
) -> None:
    """Give the focus to `child` on its request, for a container whose ``contents[position][0]`` is the child.

    :param position: where `child` was when the container called its ``mouse_event()``.
    :param focus_before: the container's ``focus_position`` just before that call.
    """
    try:
        still_there = container.contents[position][0] is child  # type: ignore[attr-defined]
    except (IndexError, KeyError):
        still_there = False
    if not still_there:
        return
    focus_position = container.focus_position
    if focus_position == focus_before and focus_position != position and child.selectable():
        container.focus_position = position
    container.request_focus()


def _share_by_weight(
    space: int,
    weighted: Iterable[tuple[int | float, int]],
    *,
    minimums: Mapping[int, int] | None = None,
    by_weight: bool = False,
) -> dict[int, int]:
    """Divide *space* between the items of *weighted* in proportion to their weights.

    Each share is rounded half up from what the items before it left.
    When every weight is an int, the weights are divided exactly,
    and the shares add up to *space* unless a minimum raises one of them.
    Otherwise, and when the weights are scaled down to keep a float from overflowing, they are divided through floats.

    :param space: the screen columns or rows to divide, at least 0.
    :param weighted: ``(weight, index)`` of each item, in the order the weights are summed
        and, unless *by_weight* is set, the shares are taken.
    :param minimums: the smallest share of each item, by index; no minimum when not given.
    :param by_weight: take the shares from the smallest weight up, ties in index order.
    :returns: the share of each item, by index; empty when the weights add up to 0.
    """
    weighted = list(weighted)
    if weighted and (max_weight := max(weight for weight, _index in weighted)) > sys.float_info.max / (
        len(weighted) * max(space, 1)
    ):
        # space * weight could overflow a float: scale the weights to at most 1, keeping their ratios
        weighted = [(weight / max_weight, index) for weight, index in weighted]
    # added up in the given order: a float sum depends on it, and the shares follow from the sum
    total = sum(weight for weight, _index in weighted)
    if by_weight:
        weighted.sort()
    shares: dict[int, int] = {}
    if not total:
        return shares
    # an int total means every weight is an int
    exact = isinstance(total, int)
    for weight, index in weighted:
        if not (space and total):
            share = 0
        elif exact:
            # a float quotient within a rounding error of .5 can round to the wrong side
            share = int((2 * space * weight + total) // (2 * total))
        else:
            share = int(space * weight / total + 0.5)
        if minimums is not None:
            share = max(share, minimums[index])
        shares[index] = share
        space -= share
        total -= weight
    return shares


class WidgetContainerMixin(WidgetContainerMixinProto[_KT_contra]):
    """Mixin class for widget containers implementing common container methods."""

    def __getitem__(self, position: _KT_contra) -> AbstractWidget:
        """Give the child widget at position without any widget decorations.

        This is a short-cut for self.contents[position][0].base_widget, allowing for concise traversal of nested
        container widgets such as:

            my_widget[position0][position1][position2] ...
        """
        return self.contents[position][0].base_widget

    def get_focus_path(self) -> list[int | str]:
        """Return the .focus_position values starting from this container.

        Proceeds along each child widget until reaching a leaf (non-container) widget.
        """
        out: list[int | str] = []
        w = self
        while True:
            try:
                # pyrefly: ignore[missing-attribute]  # AbstractWidget does not declare focus_position
                p = w.focus_position
            except IndexError:
                return out
            out.append(p)
            if w.focus is None:
                return out
            # a child is not known to be a container; a leaf ends the loop through IndexError above
            w = w.focus.base_widget  # type: ignore[assignment]

    def set_focus_path(self, positions: Iterable[int | str]) -> None:
        """Set the .focus_position property starting from this container widget.

        Proceeds along newly focused child widgets. Any failed assignment due to incompatible position types or
        invalid positions will raise an IndexError.

        This method may be used to restore a particular widget to the
        focus by passing in the value returned from an earlier call to
        get_focus_path().

        :param positions: sequence of positions
        """
        w: WidgetContainerMixin[typing.Any] | AbstractWidget = self
        for p in positions:
            if p != w.focus_position:  # type: ignore[union-attr]
                w.focus_position = p  # type: ignore[union-attr]  # modifies w.focus
            w = w.focus.base_widget  # type: ignore[union-attr]

    def get_focus_widgets(self) -> list[WidgetContainerMixin[typing.Any] | AbstractWidget]:
        """Return the .focus values starting from this container.

        Proceeds along each child widget until reaching a leaf (non-container) widget.

        Note that the list does not contain the topmost container widget
        (i.e., on which this method is called), but does include the
        lowest leaf widget.
        """
        out: list[WidgetContainerMixin[typing.Any] | AbstractWidget] = []
        w: AbstractWidget = self
        while (focus := w.base_widget.focus) is not None:
            out.append(focus)
            w = focus

        return out

    @property
    @abc.abstractmethod
    def focus(self) -> AbstractWidget | None:
        """The child widget in focus for container widgets; a container may also take one to focus.

        This default implementation always returns ``None``, indicating that this widget has no children.
        """


class WidgetContainerListContentsMixin(typing.Generic[_ContentsItem]):
    """Mixin class for widget containers whose positions are indexes into a list available as self.contents."""

    def __iter__(self) -> Iterator[int]:
        """Return an iterable of positions for this container from first to last."""
        return iter(range(len(self.contents)))

    def __reversed__(self) -> Iterator[int]:
        """Return an iterable of positions for this container from last to first."""
        return iter(range(len(self.contents) - 1, -1, -1))

    def __len__(self) -> int:
        """Return the number of items in this container."""
        return len(self.contents)

    @property
    @abc.abstractmethod
    def contents(self) -> MutableSequence[_ContentsItem]:
        """Return the contents of container as a list of (widget, options)."""

    @contents.setter
    def contents(self, new_contents: Sequence[_ContentsItem]) -> None:
        """Set the contents of container from a list of (widget, options)."""

    @property
    @abc.abstractmethod
    def focus_position(self) -> int | None:
        """Index of child widget in focus."""

    @focus_position.setter
    def focus_position(self, position: int) -> None:
        """Index of child widget in focus."""


class _FocusListContainer(  # pylint: disable=abstract-method
    Widget,
    WidgetContainerMixin[int],
    WidgetContainerListContentsMixin[typing.Any],
):
    """Base of a container whose ``contents`` is a :class:`MonitoredFocusList`.

    It gives the container its :attr:`focus_position` and the item count in its repr.
    """

    def _set_focus(self, item: AbstractWidget | int) -> None:
        """Focus *item*, a child widget or its position, for the ``focus`` setter of the container.

        :raises ValueError: *item* is a widget that is not in the contents.
        :raises IndexError: *item* is a position past the contents.
        """
        if isinstance(item, int):
            self.focus_position = item
            return
        for position, (widget, _options) in enumerate(self.contents):
            if widget == item:
                self.focus_position = position
                return
        raise ValueError(f"Widget not found in {type(self).__name__} contents: {item!r}")

    if typing.TYPE_CHECKING:
        # Each container defines its own contents property, with its own item type.

        @property
        def contents(self) -> MonitoredFocusList[typing.Any]: ...

        @contents.setter
        def contents(self, new_contents: Sequence[typing.Any]) -> None: ...

    @property
    def focus_position(self) -> int:
        """Index of the child widget in focus.

        :raises IndexError: read when the container is empty, or set to a position that is not an index of a child.
        """
        if (focus := self.contents.focus) is not None:
            return focus

        raise IndexError(f"No focus_position, {type(self).__name__} is empty")

    @focus_position.setter
    def focus_position(self, position: int) -> None:
        """Set the child widget in focus by its index.

        :raises IndexError: *position* is not an index of a child widget.
        """
        try:
            if position < 0 or position >= len(self.contents):
                raise IndexError(f"No {type(self).__name__} child widget at position {position}")
        except TypeError as exc:
            raise IndexError(f"No {type(self).__name__} child widget at position {position}").with_traceback(
                exc.__traceback__
            ) from exc
        self.contents.focus = position

    def _repr_words(self) -> list[str]:
        """Return the base repr words followed by the number of items in the contents."""
        if len(self.contents) > 1:
            contents_string = f"({len(self.contents)} items)"
        elif self.contents:
            contents_string = "(1 item)"
        else:
            contents_string = "()"
        return [*super()._repr_words(), contents_string]


class _WeakCallback:
    """Callback that calls ``function(owner, *bound_args, *args)`` while *owner* is alive.

    It holds *owner* through a weak reference, so a contents list that holds it does not keep its container alive.
    Once *owner* is gone, it calls nothing and returns ``None``.
    A deep copy calls the copy of *owner* made in the same copy.
    """

    __slots__ = ("__weakref__", "_bound_args", "_function", "_owner_ref")

    def __init__(self, owner: object, function: Callable[..., typing.Any], *bound_args: typing.Any) -> None:
        """Hold *owner* weakly, and *function* and *bound_args* strongly.

        ``None`` as *owner* stands for an owner that is already gone, as in the copy of such a callback.
        """
        self._owner_ref = None if owner is None else weakref.ref(owner)
        self._function = function
        self._bound_args = bound_args

    def __call__(self, *args: typing.Any) -> typing.Any:
        """Return ``function(owner, *bound_args, *args)``, or ``None`` once *owner* is gone."""
        if self._owner_ref is None or (owner := self._owner_ref()) is None:
            return None
        return self._function(owner, *self._bound_args, *args)

    def __reduce__(self) -> tuple[type[_WeakCallback], tuple[typing.Any, ...]]:
        """Reduce to the owner itself, so that a deep copy refers to the copy of the owner."""
        owner = None if self._owner_ref is None else self._owner_ref()
        return type(self), (owner, self._function, *self._bound_args)


def _invalidate_on_focus_change(container: Widget, _focus: int) -> None:
    """Invalidate *container*, whatever the new focus position *_focus* is."""
    container._invalidate()


class _UnfocusedFocusAttrMixin:
    """Mixin for containers that keep their focus child marked while they render without focus."""

    _unfocused_focus_attr: dict[Hashable, Hashable] | None
    _unfocused_focus_attr_func: _UnfocusedFocusAttrFunc | None

    if typing.TYPE_CHECKING:

        def _invalidate(self) -> None: ...

    @property
    def unfocused_focus_attr(self) -> dict[Hashable, Hashable] | None:
        """Attribute map applied to the focus child while the container renders without focus.

        ``None`` applies none.
        It is set from what :class:`AttrMap` takes as its attribute map.
        A single attribute is stored as ``{None: attribute}``, so the child's own attributes are placed over it.
        A copy is returned.
        :attr:`unfocused_focus_attr_func` takes precedence over it for a child the function gives a map for.
        """
        return None if self._unfocused_focus_attr is None else self._unfocused_focus_attr.copy()

    @unfocused_focus_attr.setter
    def unfocused_focus_attr(self, attr_map: _AttrMapLike | None) -> None:
        self._set_unfocused_focus_attr(attr_map)

    def _set_unfocused_focus_attr(self, attr_map: _AttrMapLike | None) -> None:
        """Store *attr_map* as an attribute mapping dictionary.

        ``None`` turns the marking off.
        The container is invalidated.

        :raises AttrMapError: a key or value of *attr_map* is not hashable.
        """
        self._unfocused_focus_attr = None if attr_map is None else _attr_map_dict(attr_map)
        self._invalidate()

    @property
    def unfocused_focus_attr_func(self) -> _UnfocusedFocusAttrFunc | None:
        """Function that gives the map applied to the focus child while the container renders without focus.

        It is called with the focus child, and returns a map in any form :class:`AttrMap` takes, or ``None``.
        A map it returns is applied instead of :attr:`unfocused_focus_attr`.
        On ``None``, or while the function is ``None``, :attr:`unfocused_focus_attr` applies.

        The function is called on each render the canvas cache does not serve.
        A result that depends on state outside the widget tree is certain to show only after the container
        is invalidated.
        A function that refers to the container, such as its bound method, is a reference cycle,
        as for any callback.
        """
        return self._unfocused_focus_attr_func

    @unfocused_focus_attr_func.setter
    def unfocused_focus_attr_func(self, func: _UnfocusedFocusAttrFunc | None) -> None:
        self._unfocused_focus_attr_func = func
        self._invalidate()

    def _unfocused_focus_map_for(self, focus_widget: AbstractWidget) -> dict[Hashable, Hashable] | None:
        """Return the map that marks *focus_widget* while the container renders without focus, or ``None``.

        :raises AttrMapError: a key or value of the map :attr:`unfocused_focus_attr_func` returned is not hashable.
        """
        if self._unfocused_focus_attr_func is not None:
            attr_map = self._unfocused_focus_attr_func(focus_widget)
            if attr_map is not None:
                return _attr_map_dict(attr_map)
        return self._unfocused_focus_attr

    @staticmethod
    def _mark_unfocused_focus(canvas: Canvas, attr_map: dict[Hashable, Hashable] | None) -> Canvas:
        """Return the focus child's *canvas*, with *attr_map* applied when it is not ``None``."""
        if attr_map is None:
            return canvas
        marked = CompositeCanvas(canvas)
        marked.fill_attr_apply(attr_map)
        return marked


class SelectNavigationMixin(WidgetContainerMixin[_KT_contra]):
    """Mixin for container widgets that handle the ``'next selectable'`` and ``'prev selectable'`` commands.

    The behaviour is described in :ref:`select-navigation`. A container class that uses it is a :class:`Widget` and:

    - implements the :class:`WidgetContainerMixin` interface, with a settable :attr:`focus_position`;
    - implements :meth:`_select_candidates` and :meth:`_select_enter_focus`;
    - in :meth:`keypress`, passes a select command that its child in focus returned unhandled
      to :meth:`_select_keypress_unhandled` when :attr:`select_navigation` is set.

    :class:`SelectNavigationListContentsMixin` implements both methods for containers with list contents.

    A container that keeps the :attr:`Widget.focus_position` of :class:`Widget`, which raises :exc:`IndexError`,
    is a single stop instead: the select commands are returned unhandled, its focus is not changed,
    and a :class:`WidgetWarning` names the class.
    """

    #: Whether the container handles the ``'next selectable'`` and ``'prev selectable'`` commands.
    #: The urwid containers set it from their ``select_navigation`` argument; the class default
    #: keeps a subclass that does not set it working, with the commands left unhandled.
    select_navigation: bool = False

    if typing.TYPE_CHECKING:
        # Provided by Widget.
        _command_map: CommandMap

    @abc.abstractmethod
    def _select_candidates(self, *, reverse: bool, from_edge: bool) -> Iterator[typing.Any]:
        """Yield the positions of the selectable children in the traversal order.

        Positions are produced lazily, so the search stops at the first one used.

        :param reverse: yield them from the last to the first.
        :param from_edge: start at the first (last when *reverse*) position instead of after the focus.
        """

    @abc.abstractmethod
    def _select_enter_focus(self, *, reverse: bool) -> None:
        """Call ``enter_selectable(reverse=reverse)`` of the child in focus, when it has one."""

    def _select_focus(self, *, reverse: bool, from_edge: bool) -> bool:
        """Focus the first candidate through the ``focus_position`` setter and enter it.

        :returns: whether a selectable candidate exists.
        :warns WidgetWarning: the container has no ``focus_position`` of its own, so its focus is left unchanged.
        """
        if inspect.getattr_static(type(self), "focus_position") is _WIDGET_FOCUS_POSITION:
            warnings.warn(
                f"{type(self).__name__} has no focus_position of its own: select navigation leaves its focus unchanged",
                WidgetWarning,
                stacklevel=3,
            )
            return False
        for position in self._select_candidates(reverse=reverse, from_edge=from_edge):
            self.focus_position = position
            self._select_enter_focus(reverse=reverse)
            return True
        return False

    def _select_keypress_unhandled(self, key: str) -> str | None:
        """Handle a select command that the child in focus returned unhandled.

        Move the focus to the next (previous) selectable child and enter it.
        Past the last (first) one, focus the first (last) selectable child, enter it and return *key*,
        so an opted-in parent moves on to its own next child.
        """
        reverse = self._command_map[key] == Command.SELECT_PREVIOUS
        if self._select_focus(reverse=reverse, from_edge=False):
            return None
        self._select_focus(reverse=reverse, from_edge=True)
        return key

    def focus_first_selectable(self) -> bool:
        """Focus the first selectable child through the :attr:`focus_position` setter and enter it.

        It acts whether or not :attr:`select_navigation` is set, see :ref:`select-navigation`.

        :returns: whether a selectable child exists.
        """
        return self._select_focus(reverse=False, from_edge=True)

    def focus_last_selectable(self) -> bool:
        """Focus the last selectable child through the :attr:`focus_position` setter and enter it.

        It acts whether or not :attr:`select_navigation` is set, see :ref:`select-navigation`.

        :returns: whether a selectable child exists.
        """
        return self._select_focus(reverse=True, from_edge=True)

    def enter_selectable(self, *, reverse: bool = False) -> None:
        """Start at the first selectable child, or at the last one when *reverse* is set.

        It is the entry hook a parent container calls, and acts only when :attr:`select_navigation` is set,
        see :ref:`select-navigation`.

        :param reverse: start at the last selectable child instead of the first one.
        """
        if self.select_navigation:
            self._select_focus(reverse=reverse, from_edge=True)


class SelectNavigationListContentsMixin(
    SelectNavigationMixin[int],
    WidgetContainerListContentsMixin[_ContentsItem],
):
    """:class:`SelectNavigationMixin` for containers whose positions are indexes into ``self.contents``.

    It implements :meth:`_select_candidates` and :meth:`_select_enter_focus` from ``contents`` and
    ``focus_position`` only, in the order of ``contents``. A child whose options start with ``(GIVEN, 0)``
    is not drawn, so it is not a candidate.
    """

    # Both base mixins declare `contents` and `focus_position`, with types that differ: this mixin uses the list forms.
    @property
    @abc.abstractmethod
    def contents(self) -> MutableSequence[_ContentsItem]:
        """Return the contents of container as a list of (widget, options)."""

    @contents.setter
    def contents(self, new_contents: Sequence[_ContentsItem]) -> None:
        """Set the contents of container from a list of (widget, options)."""

    @property
    @abc.abstractmethod
    def focus_position(self) -> int:
        """Index of child widget in focus."""

    @focus_position.setter
    def focus_position(self, position: int) -> None:
        """Index of child widget in focus."""

    def _select_candidates(self, *, reverse: bool, from_edge: bool) -> Iterator[int]:
        """Yield the positions of the selectable children in the order of ``contents``, skipping hidden ones."""
        contents = self.contents
        # A child may have emptied the container while handling the key: there is no focus to start from then.
        if not contents:
            return
        if from_edge:
            positions = range(len(contents) - 1, -1, -1) if reverse else range(len(contents))
        else:
            focus = self.focus_position
            positions = range(focus - 1, -1, -1) if reverse else range(focus + 1, len(contents))
        for position in positions:
            widget, options = contents[position]
            # A container defined outside urwid may keep options of any shape.
            hidden = isinstance(options, tuple) and options[:2] == (WHSettings.GIVEN, 0)
            if widget.selectable() and not hidden:
                yield position

    def _select_enter_focus(self, *, reverse: bool) -> None:
        _select_enter_child(self.contents[self.focus_position][0], reverse=reverse)
