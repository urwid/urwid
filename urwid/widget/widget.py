# Urwid basic widget classes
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


"""The base Widget class, its metaclass, and the protocols of the widget API."""

from __future__ import annotations

import abc
import contextvars
import enum
import functools
import logging
import types
import typing
import warnings
from operator import attrgetter

from urwid import _deprecation, signals
from urwid.canvas import Canvas, CanvasCache, CompositeCanvas
from urwid.command_map import command_map
from urwid.split_repr import split_repr

from .constants import Sizing

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Mapping
    from typing import Self


__all__ = (
    "AbstractBoxWidget",
    "AbstractFixedWidget",
    "AbstractFlowWidget",
    "AbstractWidget",
    "Widget",
    "WidgetError",
    "WidgetMeta",
    "WidgetSizingError",
    "WidgetWarning",
    "WidgetWrap",
    "WidgetWrapError",
    "cache_widget_render",
    "cache_widget_rows",
    "delegate_to_widget_mixin",
    "fixed_size",
    "nocache_widget_render",
    "nocache_widget_render_instance",
)


WrappedWidget = typing.TypeVar("WrappedWidget", bound="AbstractWidget")
LOGGER = logging.getLogger(__name__)


class _FocusRequest:
    """Mark that a widget asked for the focus during one container's call of a child's ``mouse_event()``."""

    __slots__ = ("requested",)

    def __init__(self) -> None:
        """Start unmarked."""
        self.requested = False


# The request of the innermost container that is calling a child's mouse_event(), or None outside such a call.
# A context variable rather than an attribute, so each dispatch step, thread and task sees only its own request.
_FOCUS_REQUEST: contextvars.ContextVar[_FocusRequest | None] = contextvars.ContextVar(
    "urwid_focus_request",
    default=None,
)


class WidgetMeta(
    signals.MetaSignals,
    type(typing.Protocol),  # type: ignore[misc]  # hack: _ProtocolMeta is private, but need to subclass protocols
):
    """
    Bases: :class:`MetaSignals`.

    Automatic caching of render and rows methods.

    The ``render``, ``rows``, ``pack``, ``keypress`` and ``mouse_event`` methods a class defines
    raise :exc:`WidgetSizingError` when they get a size of a sizing mode the widget does not support.

    Class variable *no_cache* is a list of names of methods to not cache automatically.
    Valid method names for *no_cache* are ``'render'`` and ``'rows'``.

    Class variable *ignore_focus* if defined and set to ``True`` indicates
    that the canvas this widget renders is not affected by the focus parameter, so it may be ignored when caching.
    """

    def __init__(
        cls,
        name: str,
        bases: tuple[type, ...],
        d: dict[str, typing.Any],
    ) -> None:
        """Wrap the new class's widget methods with the sizing check, and `render`/`rows` with caching.

        `render` and `rows` are not cached when listed in `no_cache`.
        """
        no_cache = d.get("no_cache", [])

        super().__init__(name, bases, d)

        # setattr() rather than `cls.render = ...`: Pyright reads an assignment to `cls` in a metaclass as a declaration
        # of that attribute on every widget, with the wrapper's Callable type, which is not bound to the instance.
        if "render" in d:
            if "render" not in no_cache:
                render_fn = cache_widget_render(cls)
            else:
                render_fn = nocache_widget_render(cls)
            setattr(cls, "render", render_fn)  # noqa: B010  # see the comment above

        if "rows" in d and "rows" not in no_cache:
            setattr(cls, "rows", cache_widget_rows(cls))  # noqa: B010  # see the comment above
        elif isinstance(d.get("rows"), types.FunctionType):
            setattr(cls, "rows", _check_sizing(d["rows"]))  # noqa: B010  # see the comment above

        for method_name in ("pack", "keypress", "mouse_event"):
            # A property, such as one that returns a delegate's bound method, is left as it is.
            if isinstance(d.get(method_name), types.FunctionType):
                setattr(cls, method_name, _check_sizing(d[method_name]))
        if "no_cache" in d:
            del cls.no_cache
        if "ignore_focus" in d:
            del cls.ignore_focus


@typing.runtime_checkable
class AbstractWidget(typing.Protocol):
    """Protocol for widget.

    Act as protocol for attributes-based type checking and as abstract base class for widget implementation.
    While normal widgets are expected to subclass :class:`Widget`,
    in some special cases we may deal with "implementation from scratch".
    In this case `isinstance` will fail to compare with :class:`Widget`,
    but if all required interfaces present - we can use it as valid widget implementation.

    .. note::
        Sizing specific arguments are left as `typing.Any` to prevent static type checking errors.

    .. note::
        `focus_position` is not listed, since it raises `IndexError` on an attribute access check.
    """

    # Base widget methods (from Widget)
    @abc.abstractmethod
    def sizing(self) -> frozenset[Sizing]:
        """Return the set of sizing modes this widget supports."""

    @abc.abstractmethod
    def selectable(self) -> bool:
        """Return whether this widget can take the input focus."""

    @abc.abstractmethod
    def pack(
        self,
        size: typing.Any,
        focus: bool = False,
    ) -> tuple[int, int]:
        """Return the number of columns and rows this widget requires to render."""

    @property
    @abc.abstractmethod
    def base_widget(self) -> AbstractWidget:
        """Return the widget without decoration, unwrapping every layer of container/decoration widget."""

    @property
    @abc.abstractmethod
    def focus(self) -> AbstractWidget | None:
        """Return the widget in focus, or ``None`` if this widget has no focus."""

    @abc.abstractmethod
    def keypress(self, size: typing.Any, key: str) -> str | None:
        """Handle a keypress, returning the key if it was not handled by this widget."""

    @abc.abstractmethod
    def mouse_event(
        self,
        size: typing.Any,
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Handle a mouse event, returning ``True`` if it was handled by this widget."""

    @abc.abstractmethod
    def render(
        self,
        size: typing.Any,
        focus: bool = False,
    ) -> Canvas:
        """Render this widget into a canvas of the given size."""

    # Protected methods

    @abc.abstractmethod
    def _invalidate(self) -> None: ...


@typing.runtime_checkable
class AbstractBoxWidget(AbstractWidget, typing.Protocol):
    """Box widget protocol.

    Used internally to declare explicit required API.
    """

    @abc.abstractmethod
    def keypress(self, size: tuple[int, int], key: str) -> str | None:
        """Handle a keypress for a box-sized widget, returning the key if it was not handled."""

    @abc.abstractmethod
    def mouse_event(
        self,
        size: tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Handle a mouse event for a box-sized widget, returning ``True`` if it was handled."""

    @abc.abstractmethod
    def pack(
        self,
        size: tuple[int, int],
        focus: bool = False,
    ) -> tuple[int, int]:
        """Return the number of columns and rows this box widget requires to render."""

    @abc.abstractmethod
    def render(
        self,
        size: tuple[int, int],
        focus: bool = False,
    ) -> Canvas:
        """Render this box widget into a canvas of the given size."""


@typing.runtime_checkable
class AbstractFlowWidget(AbstractWidget, typing.Protocol):
    """Flow widget protocol.

    Used internally to declare explicit required API.
    """

    @abc.abstractmethod
    def keypress(self, size: tuple[int], key: str) -> str | None:
        """Handle a keypress for a flow-sized widget, returning the key if it was not handled."""

    @abc.abstractmethod
    def mouse_event(
        self,
        size: tuple[int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Handle a mouse event for a flow-sized widget, returning ``True`` if it was handled."""

    @abc.abstractmethod
    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the number of rows this flow widget will occupy for the given number of columns."""

    @abc.abstractmethod
    def pack(
        self,
        size: tuple[int],
        focus: bool = False,
    ) -> tuple[int, int]:
        """Return the number of columns and rows this flow widget requires to render."""

    @abc.abstractmethod
    def render(
        self,
        size: tuple[int],
        focus: bool = False,
    ) -> Canvas:
        """Render this flow widget into a canvas of the given size."""


@typing.runtime_checkable
class AbstractFixedWidget(AbstractWidget, typing.Protocol):
    """Fixed widget protocol.

    Used internally to declare explicit required API.
    """

    @abc.abstractmethod
    def keypress(self, size: tuple[()], key: str) -> str | None:
        """Handle a keypress for a fixed-sized widget, returning the key if it was not handled."""

    @abc.abstractmethod
    def mouse_event(
        self,
        size: tuple[()],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Handle a mouse event for a fixed-sized widget, returning ``True`` if it was handled."""

    @abc.abstractmethod
    def pack(
        self,
        size: tuple[()],
        focus: bool = False,
    ) -> tuple[int, int]:
        """Return the number of columns and rows this fixed-sized widget requires to render."""

    @abc.abstractmethod
    def render(
        self,
        size: tuple[()],
        focus: bool = False,
    ) -> Canvas:
        """Render this fixed-sized widget into a canvas."""


class WidgetError(Exception):
    """Widget specific errors."""


class WidgetWarning(Warning):
    """Widget specific warnings."""


class WidgetSizingError(WidgetError):
    """A widget got a size of a sizing mode it does not support.

    The message names the widget, the size it got and the sizing modes it supports.
    The exception notes list the widgets that passed the size down to it, innermost first.
    The error that the wrong size caused is the ``__cause__``.
    A pickled error keeps the message, the size, the notes and an attribute name, and drops the widget.

    The instances raised are also a :exc:`ValueError`, an :exc:`IndexError` or an :exc:`AttributeError`,
    the type of that cause, so code that catches the cause's type still catches them.
    """

    def __init__(
        self,
        message: str,
        *,
        widget: AbstractWidget | None = None,
        size: tuple[int, ...] | None = None,
    ) -> None:
        """Create the error for *widget*, which got *size*; *size* is ``None`` when it is not known."""
        super().__init__(message)
        #: The widget that got the size it does not support.
        self.widget = widget
        #: The size that widget got.
        self.size = size
        # An id rather than a reference, so the error does not keep the widget tree alive.
        self._outermost_id = id(widget)

    def __reduce__(self) -> tuple[typing.Any, ...]:
        """Pickle the error without the widget, which may not be picklable."""
        # The id of the outermost widget means nothing in the process that unpickles the error.
        state = {key: value for key, value in vars(self).items() if key not in {"widget", "_outermost_id"}}
        if isinstance(self, AttributeError):
            state["name"] = self.name
        return type(self), self.args, state

    def __setstate__(self, state: dict[str, typing.Any] | None) -> None:
        """Restore the pickled state with ``setattr()``.

        PyPy's default puts ``name`` into the instance dict instead of setting ``AttributeError.name``.
        """
        for key, value in (state or {}).items():
            setattr(self, key, value)

    def add_parent(self, widget: AbstractWidget, size: object) -> None:
        """Note that *widget* passed the size down, with its own *size*, to the widget with the error.

        A widget whose method calls the same method of its base class reaches here twice and is noted once.
        """
        if id(widget) != self._outermost_id:
            self._outermost_id = id(widget)
            self.add_note(f"  inside {type(widget).__name__} with size {size!r}")


class _WidgetSizingValueError(WidgetSizingError, ValueError):
    """A sizing error that unpacking a size of the wrong length caused."""


class _WidgetSizingIndexError(WidgetSizingError, IndexError):
    """A sizing error that indexing a size of the wrong length caused."""


class _WidgetSizingAttributeError(WidgetSizingError, AttributeError):
    """A sizing error that calling ``rows()`` of a widget without a FLOW sizing caused."""


#: The sizing mode of a size, by the length of the size tuple.
_SIZE_SIZING: typing.Final[Mapping[int, Sizing]] = {0: Sizing.FIXED, 1: Sizing.FLOW, 2: Sizing.BOX}
#: How to give a widget a size of the mode it is keyed by.
_SIZING_HINTS: typing.Final[Mapping[Sizing, str]] = {
    Sizing.BOX: "To give it a BOX size, wrap a FLOW widget in Filler, or a FIXED widget in Filler(Padding(...)).",
    Sizing.FLOW: "To give it a FLOW size, wrap a BOX widget in BoxAdapter with a height, or a FIXED widget in Padding.",
    Sizing.FIXED: "Only a FIXED widget takes the () size; give the widget a width, for example with Padding.",
}


def _raise_sizing_error(
    widget: AbstractWidget,
    size: object,
    exc: ValueError | IndexError | AttributeError,
) -> None:
    """Raise a :exc:`WidgetSizingError` when *exc* comes from a size of a sizing mode a widget does not support.

    Return without raising when *exc* is a :exc:`WidgetError`, has another cause, or a ``sizing()`` call fails.
    The caller then re-raises it unchanged.
    A :exc:`WidgetSizingError` from a widget inside *widget* gets *widget* noted and is re-raised by the caller.

    The widget with the wrong size is found in this order:

    - a widget whose ``rows()`` *widget* called, when that widget has no ``rows()``;
    - *widget* itself, when the sizing mode of *size* is not in its :meth:`Widget.sizing`.

    :raises WidgetSizingError: *exc* comes from a size of a sizing mode a widget does not support.
    """
    if isinstance(exc, WidgetSizingError):
        exc.add_parent(widget, size)
        return

    if isinstance(exc, WidgetError):  # A widget's own error already says what is wrong.
        return

    try:
        if isinstance(exc, AttributeError) and exc.name == "rows" and isinstance(exc.obj, Widget):
            failed: AbstractWidget = exc.obj
            mode = Sizing.FLOW
            supported = failed.sizing()
            failed_size: tuple[int, ...] | None = None
            if Sizing.FLOW in supported:
                message = f"{failed!r} has FLOW sizing but no rows() method"
                hint = "A FLOW widget defines rows(); define it, or leave FLOW out of sizing()."
            else:
                message = f"{failed!r} has no rows() method, so it cannot take a FLOW size"
                hint = _SIZING_HINTS[mode]
        elif isinstance(exc, (ValueError, IndexError)) and isinstance(size, tuple) and len(size) in _SIZE_SIZING:
            failed = widget
            mode = _SIZE_SIZING[len(size)]
            supported = widget.sizing()
            if mode in supported:
                return
            failed_size = size
            message = f"{widget!r} got the {mode.upper()} size {size!r}"
            hint = _SIZING_HINTS[mode]
        else:
            return
        supported_text = ", ".join(sorted(sizing.upper() for sizing in supported)) or "no"
    except Exception:  # noqa: BLE001  # the caller re-raises *exc*, which a broken sizing() must not replace
        return

    if isinstance(exc, AttributeError):
        attribute_error = _WidgetSizingAttributeError(
            f"{message}; it supports {supported_text} sizing. {hint}",
            widget=failed,
            size=failed_size,
        )
        attribute_error.name, attribute_error.obj = exc.name, exc.obj
        error: WidgetSizingError = attribute_error
        del attribute_error  # A second name for the error would survive the del below.
    else:
        error_type = _WidgetSizingValueError if isinstance(exc, ValueError) else _WidgetSizingIndexError
        error = error_type(f"{message}; it supports {supported_text} sizing. {hint}", widget=failed, size=failed_size)
    if failed is not widget:
        error.add_parent(widget, size)
    try:
        raise error from exc
    finally:
        # The traceback holds this frame, so the local would make a reference cycle that keeps the widget alive.
        del error


_Method = typing.TypeVar("_Method", bound="Callable[..., typing.Any]")


def _check_sizing(fn: _Method) -> _Method:
    """Wrap a widget method whose first argument is a size to raise :exc:`WidgetSizingError` for a wrong size."""

    @functools.wraps(fn)
    def checked(self: AbstractWidget, *args: typing.Any, **kwargs: typing.Any) -> typing.Any:
        try:
            return fn(self, *args, **kwargs)
        except (ValueError, IndexError, AttributeError) as exc:
            # A pack() with a default size can be called without one; there is then no size to check.
            _raise_sizing_error(self, args[0] if args else kwargs.get("size"), exc)
            raise

    return typing.cast("_Method", checked)


def validate_size(
    widget: AbstractWidget,
    size: tuple[()] | tuple[int] | tuple[int, int],
    canv: Canvas,
) -> None:
    """
    Raise a WidgetError if a canv does not match size.

    :raises WidgetError: *canv* does not have the size the widget was rendered with.
    """
    if (size and size[1:] != (0,) and size[0] != canv.cols()) or (len(size) > 1 and size[1] != canv.rows()):
        raise WidgetError(
            f"Widget {widget!r} rendered ({canv.cols():d} x {canv.rows():d}) canvas when passed size {size!r}!"
        )


def cache_widget_render(
    cls: WidgetMeta,
) -> Callable[[AbstractWidget, tuple[()] | tuple[int] | tuple[int, int], bool], Canvas]:
    """Return a function that wraps the cls.render() method and fetches and stores canvases with CanvasCache."""
    ignore_focus = bool(getattr(cls, "ignore_focus", False))
    fn: Callable[..., Canvas] = cls.render

    @functools.wraps(fn)
    def cached_render(
        self: AbstractWidget,
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool = False,
    ) -> Canvas:
        if focus and ignore_focus and self.selectable():
            # The class renders and caches the same canvas in and out of focus.
            # An uncached wrapper finalized in focus records the area of the focused widget.
            in_focus = CompositeCanvas(cached_render(self, size, False))
            in_focus.finalize(self, size, True)
            return in_focus

        focus = focus and not ignore_focus

        if canv := CanvasCache.fetch(self, cls, size, focus):
            return canv

        try:
            canv = fn(self, size, focus=focus)
        except (ValueError, IndexError, AttributeError) as exc:
            _raise_sizing_error(self, size, exc)
            raise
        validate_size(self, size, canv)
        if canv.widget_info:
            canv = CompositeCanvas(canv)
        canv.finalize(self, size, focus)
        CanvasCache.store(cls, canv)
        return canv

    cached_render.original_fn = fn  # type: ignore[attr-defined]
    return cached_render


def nocache_widget_render(
    cls: WidgetMeta,
) -> Callable[[AbstractWidget, tuple[()] | tuple[int] | tuple[int, int], bool], Canvas]:
    """Return a function that wraps the cls.render() method and finalizes the canvas that it returns."""
    fn: Callable[..., Canvas] = cls.render
    if hasattr(fn, "original_fn"):
        fn = fn.original_fn

    @functools.wraps(fn)
    def finalize_render(
        self: AbstractWidget,
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool = False,
    ) -> Canvas:
        try:
            canv = fn(self, size, focus=focus)
        except (ValueError, IndexError, AttributeError) as exc:
            _raise_sizing_error(self, size, exc)
            raise
        if canv.widget_info:
            canv = CompositeCanvas(canv)
        validate_size(self, size, canv)
        canv.finalize(self, size, focus)
        return canv

    finalize_render.original_fn = fn  # type: ignore[attr-defined]  # un-cache
    return finalize_render


def nocache_widget_render_instance(
    self: AbstractWidget,
) -> Callable[[tuple[()] | tuple[int] | tuple[int, int], bool], Canvas]:
    """Return a function that wraps the cls.render() method and finalizes the canvas, without caching it."""
    fn = self.render.original_fn  # type: ignore[attr-defined]

    @functools.wraps(fn)
    def finalize_render(
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool = False,
    ) -> Canvas:
        try:
            canv = typing.cast("Canvas", fn(self, size, focus=focus))
        except (ValueError, IndexError, AttributeError) as exc:
            _raise_sizing_error(self, size, exc)
            raise
        if canv.widget_info:
            canv = CompositeCanvas(canv)
        canv.finalize(self, size, focus)
        return canv

    finalize_render.original_fn = fn  # type: ignore[attr-defined]  # un-cache
    return finalize_render


def cache_widget_rows(cls: WidgetMeta) -> Callable[[AbstractWidget, tuple[int], bool], int]:
    """Return a function that wraps the cls.rows() method and returns rows from the CanvasCache if available."""
    ignore_focus = bool(getattr(cls, "ignore_focus", False))
    fn: Callable[..., int] = cls.rows

    @functools.wraps(fn)
    def cached_rows(
        self: AbstractWidget,
        size: tuple[int],
        focus: bool = False,
    ) -> int:
        focus = focus and not ignore_focus

        if canv := CanvasCache.fetch(self, cls, size, focus):
            return canv.rows()

        try:
            return fn(self, size, focus)
        except (ValueError, IndexError, AttributeError) as exc:
            _raise_sizing_error(self, size, exc)
            raise

    return cached_rows


class Widget(AbstractWidget, metaclass=WidgetMeta):
    """
    Widget base class.

    .. attribute:: _selectable
       :annotation: = False

       The default :meth:`.selectable` method returns this value.

    .. attribute:: _sizing
       :annotation: = frozenset(['flow', 'box', 'fixed'])

       The default :meth:`.sizing` method returns this value.

    .. attribute:: _command_map
       :annotation: = urwid.command_map

       A shared :class:`CommandMap` instance. May be redefined in subclasses or widget instances.


    .. method:: rows(size, focus=False)

       .. note::

          This method is not implemented in :class:`.Widget` but
          must be implemented by any flow widget.  See :meth:`.sizing`.

       See :meth:`Widget.render` for parameter details.

       :returns: The number of rows required for this widget given a number of columns in *size*

       This is the method flow widgets use to communicate their size to other
       widgets without having to render a canvas. This should be a quick
       calculation as this function may be called a number of times in normal
       operation. If your implementation may take a long time you should add
       your own caching here.

       There is some metaclass magic defined in the :class:`Widget`
       metaclass :class:`WidgetMeta` that causes the
       result of this function to be retrieved from any
       canvas cached by :class:`CanvasCache`, so if your widget
       has been rendered you may not receive calls to this function. The class
       variable :attr:`ignore_focus` may be defined and set to ``True`` if this
       widget renders the same size regardless of the value of the *focus*
       parameter.

    .. method:: get_cursor_coords(size)

       .. note::

          This method is not implemented in :class:`.Widget` but
          must be implemented by any widget that may return cursor
          coordinates as part of the canvas that :meth:`render` returns.

       :param size: See :meth:`Widget.render` for details.

       :returns: (*col*, *row*) if this widget has a cursor, ``None`` otherwise

       Return the cursor coordinates (*col*, *row*) of a cursor that will appear
       as part of the canvas rendered by this widget when in focus, or ``None``
       if no cursor is displayed.

       The :class:`ListBox` widget
       uses this method to make sure a cursor in the focus widget is not scrolled out of view.
       It is a separate method to avoid having to render the whole widget while calculating layout.

       Container widgets will typically call the :meth:`.get_cursor_coords` method on their focus widget.


    .. method:: get_pref_col(size)

       .. note::

          This method is not implemented in :class:`.Widget` but may be implemented by a subclass.

       :param size: See :meth:`Widget.render` for details.

       :returns: a column number or ``'left'`` for the leftmost available
                 column or ``'right'`` for the rightmost available column

       Return the preferred column for the cursor to be displayed in this
       widget. This value might not be the same as the column returned from
       :meth:`get_cursor_coords`.

       The :class:`ListBox` and :class:`Pile`
       widgets call this method on a widget losing focus and use the value
       returned to call :meth:`.move_cursor_to_coords` on the widget becoming
       the focus. This allows the focus to move up and down through widgets
       while keeping the cursor in approximately the same column on screen.


    .. method:: move_cursor_to_coords(size, col, row)

       .. note::

          This method is not implemented in :class:`.Widget` but may be implemented by a subclass.
          Not implementing this method is equivalent to having a method that always returns
          ``False``.

       :param size: See :meth:`Widget.render` for details.
       :param col: new column for the cursor, 0 is the left edge of this widget
       :param row: new row for the cursor, 0 it the top row of this widget

       :returns: ``True`` if the position was set successfully anywhere on *row*, ``False`` otherwise
    """

    _selectable = False
    _sizing = frozenset([Sizing.FLOW, Sizing.BOX, Sizing.FIXED])
    _command_map = command_map

    def __init__(self) -> None:
        """Initialize a logger scoped to the concrete widget subclass."""
        self.logger = logging.getLogger(f"{self.__class__.__module__}.{self.__class__.__name__}")

    def _invalidate(self) -> None:
        """Mark cached canvases rendered by this widget as dirty so that they will not be used again."""
        CanvasCache.invalidate(self)

    @property
    def cached_size(self) -> tuple[int, int] | None:
        """The ``(cols, rows)`` the widget was rendered at, read from the canvas cache.

        The cache keeps a canvas while something holds it, normally the display,
        which holds the canvas of the screen it shows.
        Nothing else is kept, so it is ``None``:

        - before the widget is first rendered;
        - after any change to the widget or to a widget inside it, until it is rendered again;
        - while nothing holds a canvas of the widget: with a display that keeps no canvas between frames,
          such as the web display, or after the display dropped its canvas, as on a palette change.

        A canvas that the application or a widget such as :class:`PopUpTarget` holds keeps its size readable
        after the widget has left the screen.
        After a resize it is the old size until the screen is drawn again.
        :class:`MainLoop` draws the screen before it calls its resize handler, unless *resize_delay* is 0.
        A widget shown more than once gives the size of its canvas stored last.

        >>> from urwid import Text
        >>> text = Text("hello world")
        >>> print(text.cached_size)
        None
        >>> canvas = text.render((5,))
        >>> text.cached_size
        (5, 2)
        """
        return CanvasCache.cached_size(self)

    def _emit(self, name: Hashable, *args: typing.Any) -> None:
        """Emit signals with self as first argument."""
        signals.emit_signal(self, name, self, *args)

    def selectable(self) -> bool:
        """
        Return whether this widget is designed to take the focus.

        :returns: ``True`` if this widget contains something the user might want to interact with,
            ``False`` otherwise.

        This default implementation returns :attr:`_selectable`.
        Subclasses may leave it as is if they are not selectable, or,
        if they are always selectable, set the :attr:`_selectable` class variable to ``True``.

        If this method returns ``True`` then the :meth:`Widget.keypress` method must be implemented.

        Returning ``False`` does not guarantee that this widget will never be in
        focus, only that this widget will usually be skipped over when changing
        focus. It is still possible for non selectable widgets to have the focus
        (typically when there are no other selectable widgets visible).
        """
        return self._selectable

    def sizing(self) -> frozenset[Sizing]:
        """Return the sizing modes this widget supports.

        :returns: A frozenset including one or more of ``'box'``, ``'flow'`` and
                  ``'fixed'``.  Default implementation returns the value of
                  :attr:`._sizing`, which for this class includes all three.

        The sizing modes returned indicate the modes that may be
        supported by this widget, but is not sufficient to know
        that using that sizing mode will work.  Subclasses should
        make an effort to remove sizing modes they know will not
        work given the state of the widget, but many do not yet
        do this.

        If a sizing mode is missing from the set then the widget
        should fail when used in that mode.

        If ``'flow'`` is among the values returned then the other
        methods in this widget must be able to accept a
        single-element tuple (*maxcol*,) to their ``size``
        parameter, and the :meth:`rows` method must be defined.

        If ``'box'`` is among the values returned then the other
        methods must be able to accept a two-element tuple
        (*maxcol*, *maxrow*) to their size parameter.

        If ``'fixed'`` is among the values returned then the other
        methods must be able to accept an empty tuple () to
        their size parameter, and the :meth:`pack` method must
        be defined.
        """
        return self._sizing

    def pack(self, size: tuple[()] | tuple[int] | tuple[int, int], focus: bool = False) -> tuple[int, int]:
        """
        See :meth:`Widget.render` for parameter details.

        :returns: A "packed" size (*maxcol*, *maxrow*) for this widget
        :raises NotImplementedError: the widget supports FIXED sizing but does not override this method.
        :raises WidgetError: *size* does not match any sizing mode the widget supports.

        Calculate and return a minimum
        size where all content could still be displayed. Fixed widgets must
        implement this method and return their size when ``()`` is passed as the
        *size* parameter.

        This default implementation returns the *size* passed, or the *maxcol*
        passed and the value of :meth:`rows` as the *maxrow* when (*maxcol*,)
        is passed as the *size* parameter.

        .. note::

           This is a new method that hasn't been fully implemented across the
           standard widget types. In particular it has not yet been
           implemented for container widgets.

        :class:`Text` widgets have implemented this method.
        You can use :meth:`Text.pack` to calculate the minimum
        columns and rows required to display a text widget without wrapping,
        or call it iteratively to calculate the minimum number of columns
        required to display the text wrapped into a target number of rows.
        """
        if not size:
            if Sizing.FIXED in self.sizing():
                raise NotImplementedError(f"{self!r} must override Widget.pack()")
            raise WidgetError(f"Cannot pack () size, this is not a fixed widget: {self!r}")

        if len(size) == 1:
            if Sizing.FLOW in self.sizing():
                # can not announce abstract
                return (*size, self.rows(size, focus))  # type: ignore[attr-defined]  # pylint: disable=no-member

            raise WidgetError(f"Cannot pack (maxcol,) size, this is not a flow widget: {self!r}")

        return size

    @property
    def base_widget(self) -> AbstractWidget:
        """Read-only property that steps through decoration widgets and returns the one at the base.

        This default implementation returns self.
        """
        return self

    @property
    def focus(self) -> AbstractWidget | None:
        """The child widget in focus for container widgets.

        This default implementation always returns ``None``, indicating that this widget has no children.
        """
        return None

    @property
    def focus_position(self) -> typing.Any:
        """Read or set the focus position for container widgets.

        This default implementation raises :exc:`IndexError`,
        making normal widgets fail the same way accessing :attr:`.focus_position` on an empty container widget would.

        :raises IndexError: this widget is not a container widget.
        """
        raise IndexError(f"No focus_position, {self!r} is not a container widget")

    @focus_position.setter
    def focus_position(self, position: typing.Any) -> None:
        """
        Reject setting a focus position: this widget is not a container widget.

        :param position: the focus position that cannot be set
        :raises IndexError: this widget is not a container widget.
        """
        raise IndexError(f"No focus_position, {self!r} is not a container widget")

    def __repr__(self) -> str:
        """Return a friendly repr for widgets.

        Designed to be extended by subclasses with _repr_words and _repr_attr methods.
        """
        return split_repr(self)

    def _repr_words(self) -> list[str]:
        words: list[str] = []
        if self.selectable():
            words = ["selectable", *words]
        if self.sizing() and self.sizing() != frozenset([Sizing.FLOW, Sizing.BOX, Sizing.FIXED]):
            words.append("/".join(sorted(self.sizing())))
        return [*words, "widget"]

    def _repr_attrs(self) -> dict[str, typing.Any]:
        return {}

    def keypress(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        key: str,
    ) -> str | None:
        """Keyboard input handler.

        :param size: See :meth:`Widget.render` for details
        :param key: a single keystroke value; see :ref:`keyboard-input`
        :returns: ``None`` if *key* was handled, *key* (the same value passed) if it was not handled
        :warns WidgetWarning: the widget is not selectable and its class did not call ``super().__init__()``.
        """
        if not self.selectable():
            if hasattr(self, "logger"):
                self.logger.debug(f"keypress sent to non selectable widget {self!r}")
            else:
                warnings.warn(
                    f"Widget {self.__class__.__name__} did not call 'super().__init__()",
                    WidgetWarning,
                    stacklevel=3,
                )
                LOGGER.debug(f"Widget {self!r} is not selectable")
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
        """Mouse event handler.

        :param size: See :meth:`Widget.render` for details.
        :param event: Values such as ``'mouse press'``, ``'ctrl mouse press'``,
                     ``'mouse release'``, ``'meta mouse release'``,
                     ``'mouse drag'``; see :ref:`mouse-input`
        :param button: a :class:`MouseButton` value, usually as a plain :class:`int`.
            Buttons 1 to 3 are the mouse buttons, 4 to 7 the wheel, and 8 to 11 extra buttons.
            It is 0 when a release does not say which button was released (a terminal's X10 report).
        :param col: Column of the event, 0 is the left edge of this widget
        :param row: Row of the event, 0 it the top row of this widget
        :param focus: Set to ``True`` if this widget or one of its children is in focus
        :returns: ``True`` if the event was handled by this widget, ``False`` otherwise
        :warns WidgetWarning: the widget is not selectable and its class did not call ``super().__init__()``.
        """
        if not self.selectable():
            if hasattr(self, "logger"):
                self.logger.debug(f"Widget {self!r} is not selectable")
            else:
                warnings.warn(
                    f"Widget {self.__class__.__name__} not called 'super().__init__()",
                    WidgetWarning,
                    stacklevel=3,
                )
                LOGGER.debug(f"Widget {self!r} is not selectable")
        return False

    def request_focus(self) -> None:
        """Ask the containers on the path of the current mouse event for the focus, from inside :meth:`mouse_event`.

        It is for an event the containers do not move the focus for themselves, such as a press of mouse button 3.
        Each container applies the request when the child it sent the event to returns, then passes it to the
        container above, so the whole path from the top to the widget under the pointer gets the focus.
        The request is for that path whichever widget makes the call, so a widget calls it on itself.

        - A container that the handler changed so that its child is no longer at the position it was called at
          drops the request.
          A :class:`ListBox` whose list walker keeps its widgets checks the widget itself;
          with a list walker that creates a new widget on each call it checks that the walker still has the
          position.
        - A container whose focus the handler set itself keeps that focus, and still passes the request up.
        - A container whose child on the path is not selectable does not move its focus, and passes the request up.

        A request made outside a container's call of :meth:`mouse_event` does nothing, so it never carries over into
        a later event.
        The request goes up through every widget that called :meth:`mouse_event` on the way to this one, including a
        widget that forwards an event it received to another widget.
        A :meth:`mouse_event` that raises an exception takes its request with it: no container applies it.
        """
        if (request := _FOCUS_REQUEST.get()) is not None:
            request.requested = True

    def render(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool = False,
    ) -> Canvas:
        """Render widget and produce canvas.

        :param size: One of the following, *maxcol* and *maxrow* are integers > 0:

            (*maxcol*, *maxrow*)
              for box sizing -- the parent chooses the exact
              size of this widget

            (*maxcol*,)
              for flow sizing -- the parent chooses only the
              number of columns for this widget

            ()
              for fixed sizing -- this widget is a fixed size
              which can't be adjusted by the parent
        :param focus: set to ``True`` if this widget or one of its children is in focus

        :returns: A :class:`Canvas` subclass instance containing the rendered content of this widget
        :raises NotImplementedError: the subclass does not implement rendering.

        :class:`Text` widgets return a :class:`TextCanvas` (arbitrary text and display attributes),
        :class:`SolidFill` widgets return a :class:`SolidCanvas` (a single character repeated across the whole surface)
        and container widgets return a :class:`CompositeCanvas` (one or more other canvases arranged arbitrarily).

        If *focus* is ``False``, the returned canvas may not have a cursor position set.

        There is some metaclass magic defined in the :class:`Widget` metaclass :class:`WidgetMeta`
        that causes the result of this method to be cached by :class:`CanvasCache`.
        Later calls will automatically look up the value in the cache first.

        As a small optimization the class variable :attr:`ignore_focus`
        may be defined and set to ``True`` if this widget renders the same
        canvas regardless of the value of the *focus* parameter.
        Such a widget that is selectable gets, in focus, an uncached canvas around the cached one,
        which records its :attr:`Canvas.focus_area`.

        Any time the content of a widget changes it should call
        :meth:`_invalidate` to remove any cached canvases, or the widget
        may render the cached canvas instead of creating a new one.
        """
        raise NotImplementedError


_AttributeValue = typing.TypeVar("_AttributeValue")


class _NoDefault(enum.Enum):
    """Marker type for an :class:`_InvalidatingAttribute` without a default."""

    TOKEN = enum.auto()


class _InvalidatingAttribute(typing.Generic[_AttributeValue]):
    """Widget attribute whose assignment invalidates the widget's cached canvases and rows.

    The value is stored in the instance dictionary under the attribute's own name,
    so the instance state, which pickles and copies carry, is the one a plain attribute has.
    """

    __slots__ = ("__weakref__", "_default", "_name", "_validate")

    def __init__(
        self,
        *,
        default: _AttributeValue | typing.Literal[_NoDefault.TOKEN] = _NoDefault.TOKEN,
        validate: Callable[[_AttributeValue], None] | None = None,
    ) -> None:
        """Declare the attribute.

        :param default: the value read from an instance that has none stored, such as a widget unpickled from a
            release that did not have the attribute yet.
            Without a default, such a read raises :exc:`AttributeError`.
            The default is shared by every such instance, so it is an immutable value.
        :param validate: called with each assigned value before it is stored; it raises to reject the value.
        """
        # Empty until __set_name__ runs: no attribute is stored under "", so a lookup by it misses.
        self._name = ""
        self._default = default
        self._validate = validate

    def __set_name__(self, owner: type[AbstractWidget], name: str) -> None:
        self._name = name

    def _attribute_name(self) -> str:
        """Return the name the attribute is declared under.

        :raises TypeError: the attribute was not created in a class body, so it has no name.
        """
        if not self._name:
            msg = f"{type(self).__name__} is used outside a class body and has no attribute name"
            raise TypeError(msg)
        return self._name

    @typing.overload
    def __get__(self, instance: None, owner: type[AbstractWidget]) -> Self: ...

    @typing.overload
    def __get__(self, instance: AbstractWidget, owner: type[AbstractWidget]) -> _AttributeValue: ...

    def __get__(self, instance: AbstractWidget | None, owner: type[AbstractWidget]) -> Self | _AttributeValue:
        if instance is None:
            return self
        # Layout code reads these attributes on every call, so the lookup uses the stored name directly.
        try:
            value: _AttributeValue = vars(instance)[self._name]
        except KeyError:
            if self._default is not _NoDefault.TOKEN:
                return self._default
            name = self._attribute_name()
            msg = f"{type(instance).__name__!r} object has no attribute {name!r}"
            raise AttributeError(msg, name=name, obj=instance) from None
        return value

    def __set__(self, instance: AbstractWidget, value: _AttributeValue) -> None:
        if self._validate is not None:
            self._validate(value)
        vars(instance)[self._attribute_name()] = value
        instance._invalidate()


def fixed_size(size: tuple[()]) -> None:
    """
    Raise ValueError if size != ().

    Used by FixedWidgets to test size parameter.

    :raises ValueError: *size* is not the empty tuple a FIXED widget expects.
    """
    if size:
        raise ValueError(f"FixedWidget takes only () for size.passed: {size!r}")


if typing.TYPE_CHECKING:

    class _DelegateToWidgetMixin(Widget):
        """Checker-only view of the class delegate_to_widget_mixin() builds, for a base listed before WidgetDecoration.

        Runtime behaviour and the documented contract are on delegate_to_widget_mixin().
        The bodies raise NotImplementedError so that pylint does not infer a ``None`` return from a docstring-only body.
        _DelegateToWidgetAfterDecorationMixin repeats these declarations for a base listed after WidgetDecoration,
        because one typing class used in both positions gives a class inheriting from both an inconsistent MRO.
        Edit both together.
        """

        def render(self, size: typing.Any, focus: bool = False) -> Canvas:
            """Render the delegate and wrap its canvas in a CompositeCanvas."""
            raise NotImplementedError

        def selectable(self) -> bool:
            """Return whether the delegate can take the input focus."""
            raise NotImplementedError

        def sizing(self) -> frozenset[Sizing]:
            """Return the delegate's sizing modes."""
            raise NotImplementedError

        def pack(self, size: typing.Any, focus: bool = False) -> tuple[int, int]:
            """Return the delegate's preferred size."""
            raise NotImplementedError

        def keypress(self, size: typing.Any, key: str) -> str | None:
            """Pass the keypress to the delegate."""
            raise NotImplementedError

        def mouse_event(
            self,
            size: typing.Any,
            event: str,
            button: int,
            col: int,
            row: int,
            focus: bool,
        ) -> bool | None:
            """Pass the mouse event to the delegate."""
            raise NotImplementedError

        def rows(self, size: tuple[int], focus: bool = False) -> int:
            """Return the delegate's number of rows."""
            raise NotImplementedError

        def get_cursor_coords(self, size: typing.Any, /) -> tuple[int, int] | None:
            """Return the delegate's cursor position."""
            raise NotImplementedError

        def get_pref_col(self, size: typing.Any, /) -> int | None:
            """Return the delegate's preferred cursor column."""
            raise NotImplementedError

        def move_cursor_to_coords(self, size: typing.Any, col: int, row: int, /) -> bool:
            """Move the delegate's cursor."""
            raise NotImplementedError

    class _DelegateToWidgetAfterDecorationMixin(Widget):
        """Same declarations as _DelegateToWidgetMixin, for a base listed after WidgetDecoration; edit both together."""

        def render(self, size: typing.Any, focus: bool = False) -> Canvas:
            """Render the delegate and wrap its canvas in a CompositeCanvas."""
            raise NotImplementedError

        def selectable(self) -> bool:
            """Return whether the delegate can take the input focus."""
            raise NotImplementedError

        def sizing(self) -> frozenset[Sizing]:
            """Return the delegate's sizing modes."""
            raise NotImplementedError

        def pack(self, size: typing.Any, focus: bool = False) -> tuple[int, int]:
            """Return the delegate's preferred size."""
            raise NotImplementedError

        def keypress(self, size: typing.Any, key: str) -> str | None:
            """Pass the keypress to the delegate."""
            raise NotImplementedError

        def mouse_event(
            self,
            size: typing.Any,
            event: str,
            button: int,
            col: int,
            row: int,
            focus: bool,
        ) -> bool | None:
            """Pass the mouse event to the delegate."""
            raise NotImplementedError

        def rows(self, size: tuple[int], focus: bool = False) -> int:
            """Return the delegate's number of rows."""
            raise NotImplementedError

        def get_cursor_coords(self, size: typing.Any, /) -> tuple[int, int] | None:
            """Return the delegate's cursor position."""
            raise NotImplementedError

        def get_pref_col(self, size: typing.Any, /) -> int | None:
            """Return the delegate's preferred cursor column."""
            raise NotImplementedError

        def move_cursor_to_coords(self, size: typing.Any, col: int, row: int, /) -> bool:
            """Move the delegate's cursor."""
            raise NotImplementedError


def delegate_to_widget_mixin(attribute_name: str) -> type[Widget]:
    """Return a mixin class that delegates all standard widget methods to an attribute given by attribute_name.

    This mixin is designed to be used as a superclass of another widget.
    Each call returns a new class, and *attribute_name* may be a dotted path such as ``"holder.child"``.

    The class forwards ``render``, ``selectable``, ``sizing``, ``pack``, ``keypress`` and ``mouse_event``
    with the parameters of :class:`Widget`, and ``rows``, ``get_cursor_coords``, ``get_pref_col`` and
    ``move_cursor_to_coords`` with the parameters of the delegate.
    ``render`` returns the delegate's canvas wrapped in a :class:`CompositeCanvas`.
    ``keypress`` calls the delegate's ``keypress``.
    Every other name returns the delegate's own bound method, looked up when the attribute is read.
    The last four raise :exc:`AttributeError` when the delegate does not define them,
    so containers can probe for them with :func:`hasattr`.

    Type checkers see ``get_pref_col`` as returning ``int | None``
    and ``move_cursor_to_coords`` as taking an ``int`` column,
    although :meth:`Edit.get_pref_col` may return ``'left'`` or ``'right'``
    and :meth:`Edit.move_cursor_to_coords` accepts those values for the column.
    """
    # FIXME: this is so common, let's add proper support for it
    # when layout and rendering are separated

    get_delegate = attrgetter(attribute_name)

    class DelegateToWidgetMixin(Widget):
        """Mixin that forwards widget behaviour to the wrapped widget named by `attribute_name`."""

        no_cache: typing.ClassVar[list[str]] = ["rows"]  # crufty metaclass work-around

        def render(
            self,
            size: tuple[()] | tuple[int] | tuple[int, int],
            focus: bool = False,
        ) -> CompositeCanvas:
            canv = get_delegate(self).render(size, focus=focus)
            return CompositeCanvas(canv)

        @property
        def selectable(self) -> Callable[[], bool]:
            return typing.cast("Callable[[], bool]", get_delegate(self).selectable)

        @property
        def get_cursor_coords(self) -> Callable[[tuple[()] | tuple[int] | tuple[int, int]], tuple[int, int] | None]:
            """Return the delegate widget's `get_cursor_coords` method, if it has one."""
            # TODO(Aleksei):  Get rid of property usage after getting rid of "if getattr"
            return typing.cast(
                "Callable[[tuple[()] | tuple[int] | tuple[int, int]], tuple[int, int] | None]",
                get_delegate(self).get_cursor_coords,
            )

        @property
        def get_pref_col(self) -> Callable[[tuple[()] | tuple[int] | tuple[int, int]], int | None]:
            """Return the delegate widget's `get_pref_col` method, if it has one."""
            # TODO(Aleksei):  Get rid of property usage after getting rid of "if getattr"
            return typing.cast(
                "Callable[[tuple[()] | tuple[int] | tuple[int, int]], int | None]",
                get_delegate(self).get_pref_col,
            )

        def keypress(self, size: tuple[()] | tuple[int] | tuple[int, int], key: str) -> str | None:
            return typing.cast("str | None", get_delegate(self).keypress(size, key))

        @property
        def move_cursor_to_coords(self) -> Callable[[tuple[()] | tuple[int] | tuple[int, int], int, int], bool]:
            """Return the delegate widget's `move_cursor_to_coords` method, if it has one."""
            # TODO(Aleksei):  Get rid of property usage after getting rid of "if getattr"
            return typing.cast(
                "Callable[[tuple[()] | tuple[int] | tuple[int, int], int, int], bool]",
                get_delegate(self).move_cursor_to_coords,
            )

        @property
        def rows(self) -> Callable[[tuple[int], bool], int]:
            """Return the delegate widget's `rows` method."""
            return typing.cast("Callable[[tuple[int], bool], int]", get_delegate(self).rows)

        @property
        def mouse_event(
            self,
        ) -> Callable[[tuple[()] | tuple[int] | tuple[int, int], str, int, int, int, bool], bool | None]:
            # TODO(Aleksei):  Get rid of property usage after getting rid of "if getattr"
            return typing.cast(
                "Callable[[tuple[()] | tuple[int] | tuple[int, int], str, int, int, int, bool], bool | None]",
                get_delegate(self).mouse_event,
            )

        @property
        def sizing(self) -> Callable[[], frozenset[Sizing]]:
            return typing.cast("Callable[[], frozenset[Sizing]]", get_delegate(self).sizing)

        @property
        def pack(self) -> Callable[[tuple[()] | tuple[int] | tuple[int, int], bool], tuple[int, int]]:  # type: ignore[override]
            return typing.cast(
                "Callable[[tuple[()] | tuple[int] | tuple[int, int], bool], tuple[int, int]]",
                get_delegate(self).pack,
            )

    return DelegateToWidgetMixin


def _select_enter_child(widget: object, *, reverse: bool) -> None:
    """Call the ``enter_selectable`` entry hook of *widget*, when it has one."""
    if (enter_selectable := getattr(widget, "enter_selectable", None)) is not None:
        enter_selectable(reverse=reverse)


class WidgetWrapError(Exception):
    """Error raised for invalid :class:`WidgetWrap` usage."""


if typing.TYPE_CHECKING:
    _WrappedWidgetDelegate = _DelegateToWidgetMixin
else:
    _WrappedWidgetDelegate = delegate_to_widget_mixin("_wrapped_widget")


class WidgetWrap(
    _WrappedWidgetDelegate,
    typing.Generic[WrappedWidget],
):
    """Base class for widgets that compose another widget for their display and behaviour."""

    def __init__(self, w: WrappedWidget) -> None:
        """
        :param w: widget to wrap, stored as self._w

        This object will pass the functions defined in Widget interface
        definition to self._w.

        The purpose of this widget is to provide a base class for
        widgets that compose other widgets for their display and
        behaviour.  The details of that composition should not affect
        users of the subclass.  The subclass may decide to expose some
        of the wrapped widgets by behaving like a ContainerWidget or
        WidgetDecoration, or it may hide them from outside access.

        .. deprecated:: 2.4.0
            Wrapping an object that does not implement the Widget API (see ``AbstractWidget``) is deprecated.
            Support will be removed in version 7.0.
        """
        super().__init__()
        if not isinstance(w, AbstractWidget):
            obj_class_path = f"{w.__class__.__module__}.{w.__class__.__name__}"
            _deprecation.warn(f"{obj_class_path} is not implementing Widget API.", since="2.4.0", removed_in="7.0")
        self._wrapped_widget = w

    @property
    def _w(self) -> WrappedWidget:
        return self._wrapped_widget

    @_w.setter
    def _w(self, new_widget: WrappedWidget) -> None:
        """Change the wrapped widget.

        This is meant to be called only by subclasses.

        >>> size = (10,)
        >>> ww = WidgetWrap(Edit("hello? ", "hi"))
        >>> ww.render(size).text  # ... = b in Python 3
        [...'hello? hi ']
        >>> ww.selectable()
        True
        >>> ww._w = Text("goodbye")
        >>> ww.render(size).text
        [...'goodbye   ']
        >>> ww.selectable()
        False
        """
        self._wrapped_widget = new_widget
        self._invalidate()

    def enter_selectable(self, *, reverse: bool = False) -> None:
        """Forward the entry hook to the wrapped widget, when it has one.

        A container with ``select_navigation`` calls this when it moves its focus to this widget,
        see :ref:`select-navigation`.
        The hook goes to the widget that :meth:`keypress` sends keys to:
        a subclass that sends keys elsewhere overrides this method to match.

        :param reverse: start at the last selectable widget instead of the first one.
        """
        _select_enter_child(self._wrapped_widget, reverse=reverse)


def _test() -> None:
    import doctest

    doctest.testmod()


if __name__ == "__main__":
    _test()
