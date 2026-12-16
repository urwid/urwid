# Urwid screen that draws one view on several screens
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
"""A screen that draws one view on every screen attached to it, and merges their input."""

from __future__ import annotations

import contextlib
import functools
import inspect
import typing
import weakref

from urwid import signals, str_util, util
from urwid.canvas import CanvasCombine, CanvasJoin, CompositeCanvas, SolidCanvas
from urwid.display.common import (
    INPUT_DESCRIPTORS_CHANGED,
    MOUSE_DRAG_INTERRUPTED,
    STARTED_SCREENS_CHANGED,
    BaseScreen,
    PixelMouseEvent,
    RealTerminal,
)
from urwid.display.escape import _checked_progress
from urwid.event_loop.abstract_loop import ExitMainLoop
from urwid.event_loop.guarded_loop import GuardedEventLoop

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Iterable, Iterator

    from urwid.canvas import Canvas
    from urwid.display.common import PaletteEntrySpecs
    from urwid.display.escape._sequences import ProgressState
    from urwid.event_loop import EventLoop
    from urwid.util import StoppingContext

    _Input = str | tuple[str, int, int, int]
    _InputCallback = Callable[[list[_Input], list[int]], typing.Any]
    # (name, foreground, background, ...), (name, like_other_name) or (name, PaletteEntrySpecs)
    _PaletteEntry = tuple[typing.Any, ...]

__all__ = ("MOUSE_DRAG_INTERRUPTED", "STARTED_SCREENS_CHANGED", "Screen")

# the mouse buttons of the wheel, whose press starts no drag in the main loop
_WHEEL_BUTTONS: typing.Final = range(4, 8)
# drawn outside the view on a larger screen, as tmux does
_MIDDLE_DOT: typing.Final = "·"

# the multi-screen each screen is attached to; weak both ways, so that neither side keeps the other alive
_HOLDERS: typing.Final[weakref.WeakKeyDictionary[BaseScreen, weakref.ref[Screen]]] = weakref.WeakKeyDictionary()


class _Shown(typing.NamedTuple):
    """The part of the view one attached screen was drawn with last, in view coordinates."""

    left: int
    top: int
    cols: int
    rows: int


class _ScreenEventLoop(GuardedEventLoop):
    """The event loop as one attached screen sees it.

    An :exc:`Exception` from a callback the screen registers goes to :meth:`Screen.screen_failed` for that screen.
    The main loop's own exception, which its code raised through the screen's callback, passes untouched,
    and so does :exc:`~urwid.ExitMainLoop`.
    """

    __slots__ = ("_multi",)

    def __init__(self, loop: EventLoop, multi: Screen, screen: BaseScreen) -> None:
        """Serve *screen*, attached to *multi*, from *loop*."""
        # weak: a hooked screen keeps nothing of the multi-screen alive
        multi_ref = weakref.ref(multi)

        def on_error(exc: Exception) -> None:
            if isinstance(exc, ExitMainLoop) or (alive := multi_ref()) is None:
                raise exc
            alive._failed(screen, exc)  # pylint: disable=protected-access  # the screen's own policy

        super().__init__(loop, on_error)
        self._multi = multi_ref

    def _guard(self, callback: Callable[[], typing.Any]) -> Callable[[], typing.Any]:
        """Return *callback* guarded and counted.

        It is counted as a block that checks for the main loop's exception while it runs,
        so the record of that exception ends with the outermost block.
        """
        guarded = super()._guard(callback)
        if inspect.iscoroutinefunction(guarded):

            @functools.wraps(guarded)
            async def counted_coroutine() -> typing.Any:
                if (multi := self._multi()) is None:
                    return await guarded()
                # tasks that interleave only raise the depth; the record is matched by identity
                with multi._checking():  # pylint: disable=protected-access  # the multi-screen's own record
                    return await guarded()

            return counted_coroutine

        @functools.wraps(guarded)
        def counted() -> typing.Any:
            if (multi := self._multi()) is None:
                return guarded()
            with multi._checking():  # pylint: disable=protected-access  # the multi-screen's own record
                return guarded()

        return counted


class Screen(BaseScreen):
    """Screen that draws one view on every screen attached to it, and merges their input.

    :class:`~urwid.MainLoop` uses it as its one screen.
    Every attached screen shows the same view, and any of them can give input.
    Screens attach and detach while the main loop runs.
    A screen is attached to one multi-screen at a time, and no multi-screen holds itself at any depth.

    - The view has the smallest size of the attached screens that are started,
      except those attached with ``ignore_size``.
      While no screen that sets the size is started with a size, the view keeps its size.
    - An attached multi-screen none of whose own screens sets its size is left out of that size,
      unless it overrides :meth:`get_cols_rows`.
      It is then drawn at the view's size.
    - A screen that reports 0 columns or 0 rows is left out of that size and not drawn, until it reports a size.
    - A screen of that size gets the same canvas.
    - A larger screen shows the view at the top left and the fill character in the rest.
    - A smaller screen shows the part of the view :meth:`view_origin` chooses.
      A cursor outside that part is not shown, and a mouse event is moved by the part's corner.
    - An attached screen that is stopped on its own is left out until it is started again.

    A screen can attach when it takes its input through ``hook_event_loop()``,
    as the raw, WebSocket and LCD screens and :class:`urwid.testing.ScriptedScreen` do.
    The curses screen cannot.
    A screen attached with ``read_only`` is drawn, and its keys and mouse events are dropped.
    A WebSocket screen whose page is gone stays attached and keeps its size:
    the owner of its transport detaches it when the connection closes.

    Every method is called on the thread that runs the event loop, except :meth:`notify_resize`.

    The supported ways to extend it in a subclass:

    - override :meth:`draw_screen` to act on every frame before the screens are drawn;
    - override :meth:`get_cols_rows` for another view size, such as a minimum;
    - override :meth:`view_origin` to choose the part of the view a smaller screen shows;
    - override :meth:`screen_failed` for a policy on a failing screen;
    - read :attr:`screens`.

    It sends ``MOUSE_DRAG_INTERRUPTED``, with no arguments, when a screen an unfinished mouse drag may have started on
    stops or is detached, also inside an attached multi-screen.
    :class:`~urwid.MainLoop` then ends every unfinished drag.
    It sends ``STARTED_SCREENS_CHANGED``, with no arguments, after each attach and detach,
    and when the set of its started attached screens changes, also inside an attached multi-screen.

    >>> from urwid import Filler, MainLoop, Text
    >>> from urwid.testing import ScriptedScreen
    >>> multi = Screen(fill=".")
    >>> wide, narrow = ScriptedScreen(size=(8, 2), inputs=None), ScriptedScreen(size=(6, 1), inputs=None)
    >>> multi.attach(wide)
    >>> multi.attach(narrow)
    >>> loop = MainLoop(Filler(Text("hello world"), valign="top"), screen=multi)
    >>> with loop.start():
    ...     loop.draw_screen()
    >>> wide.last_text, narrow.last_text
    (['hello ..', '........'], ['hello '])
    """

    signals: typing.ClassVar[list[str]] = [*BaseScreen.signals, STARTED_SCREENS_CHANGED, MOUSE_DRAG_INTERRUPTED]

    def __init__(self, *, size: tuple[int, int] = (80, 24), fill: str | None = None) -> None:
        """Create a screen with no screen attached.

        :param size: ``(cols, rows)`` of the view until a started attached screen sets it,
            as :meth:`get_cols_rows` describes.
        :param fill: the one-column character drawn outside the view on a larger screen;
            ``None`` for the middle dot, or ``"."`` where urwid's target encoding cannot encode it.
        :raises ValueError: *fill* is not exactly one column wide.
        """
        if fill is not None and str_util.calc_width(fill, 0, len(fill)) != 1:
            raise ValueError(f"the fill must be one column wide, got {fill!r}")
        super().__init__()
        self._size = size
        self._fill = fill
        self._screens: list[BaseScreen] = []
        # the attached screens that do not set the view's size, each until its detach
        self._size_ignored: set[BaseScreen] = set()
        # the attached screens whose input is dropped, each until its detach
        self._read_only: set[BaseScreen] = set()
        # the part of the view each screen was drawn with last; a mouse event is read in it
        self._shown: dict[BaseScreen, _Shown] = {}
        self._event_loop: EventLoop | None = None
        self._callback: _InputCallback | None = None
        # the size and canvas of the last frame, drawn on a screen that attaches while started
        self._last: tuple[tuple[int, int], Canvas] | None = None
        self._mouse_tracking: bool | None = None
        self._signal_handler_setter: Callable[..., typing.Any] | None = None
        self._resize_alarm: typing.Any = None
        # the screen whose failed stop screen_failed() handles: a detach there does not stop it again
        self._failed_stop: BaseScreen | None = None
        # the view size the last "window resize" since the last frame was passed for, which the main loop now holds
        self._resize_passed: tuple[int, int] | None = None
        # the alarm that ends the main loop after ExitMainLoop; no input is routed while it is pending
        self._exit_alarm: typing.Any = None
        # the last call of each kept feature, set_title() and set_progress(), given again to a screen that attaches;
        # a None passed on once one was set, so a screen attached again does not keep an older value
        self._kept_features: dict[str, tuple[tuple[typing.Any, ...], dict[str, typing.Any]]] = {}
        # notify_resize() of the attached screens that have it, replaced whole at each attach and detach,
        # since notify_resize() reads it from a signal handler or another thread
        self._resize_notifiers: tuple[Callable[[], None], ...] = ()
        # the attached screens that were started when STARTED_SCREENS_CHANGED was last sent
        self._started_screens: tuple[BaseScreen, ...] = ()
        # the screen at any depth below each mouse button not released yet was pressed on, which may have started a drag
        self._pressed_on: dict[int, BaseScreen] = {}
        # while a batch is handed to the main loop: the screen at any depth below that the batch came from
        self._input_source: BaseScreen | None = None
        # the event loop each hooked screen was given, which routes the failures of its callbacks
        self._screen_loops: dict[BaseScreen, _ScreenEventLoop] = {}
        # an exception the main loop's code raised through this screen, which is not an attached screen's failure;
        # recorded only inside a block that checks for it, and cleared when the outermost one ends;
        # a suspended coroutine callback of an attached screen keeps its block open, and the record with it
        self._handler_error: BaseException | None = None
        # how many blocks that check for the main loop's exception run now, one inside another
        self._checking_depth = 0

    @property
    def screens(self) -> tuple[BaseScreen, ...]:
        """Return the attached screens, in the order they were attached."""
        return tuple(self._screens)

    def attach(self, screen: BaseScreen, *, ignore_size: bool = False, read_only: bool = False) -> None:
        """Attach *screen*, so that it shows the view.

        It gets the whole palette; entries it had before stay.
        It gets the last title and progress set, as :meth:`set_title` and :meth:`set_progress` describe;
        a failure there is logged, and the attach goes on.
        It shows the view from the next frame on.
        Its input reaches the main loop, unless *read_only* is given.
        While this screen is started, *screen* is started too and drawn with the last frame at once.
        The main loop learns of the view's size when the attach changes it.
        A failure on *screen* goes to :meth:`screen_failed`; *screen* stays attached.

        With *ignore_size*, *screen* never changes the view's size, as a tmux client with ``ignore-size``.
        It is drawn and read like any other attached screen.

        With *read_only*, *screen* only watches, as a tmux client with ``read-only``.
        Its keys, mouse events and raw key codes are dropped.
        Its mouse tracking is switched off at the attach and whenever this screen starts it.
        It is also switched off when *screen* tells of a start of its own, as the raw display does.
        Its own resize is handled as for any attached screen.
        While a focused :class:`~urwid.Terminal` holds the signal keys of the attached terminals, it holds them
        on *screen* too.
        Such a key then arrives as input and is dropped.
        Otherwise the signal keys of a watching terminal are the caller's set-up.

        Each flag holds until *screen* is detached.

        :raises ValueError: *screen* is attached already, to this or to another multi-screen.
            Also raised when *screen* is this screen, or a multi-screen that holds it at any depth.
        :raises TypeError: *screen* takes no input through ``hook_event_loop()``, as the curses screen.
        :raises Exception: the failure to start or draw *screen*, which :meth:`screen_failed` raises again by default.
        """
        if (holder := _HOLDERS.get(screen)) is not None and holder() is not None:
            raise ValueError(f"{screen!r} is attached already")
        # pylint: disable-next=protected-access  # the same class, one level down
        if screen is self or (isinstance(screen, Screen) and self in screen._descendants()):
            raise ValueError(f"{screen!r} holds this screen: attaching it would make a cycle")
        if not hasattr(screen, "hook_event_loop") or not hasattr(screen, "unhook_event_loop"):
            raise TypeError(f"{screen!r} cannot attach: it takes no input through hook_event_loop()")
        screen.register_palette(list(self.palette.items()))
        if self._signal_handler_setter is not None and hasattr(screen, "signal_handler_setter"):
            typing.cast("typing.Any", screen).signal_handler_setter = self._signal_handler_setter
        for name, (args, kwargs) in self._kept_features.items():
            self._pass_on(screen, name, *args, **kwargs)
        self._screens.append(screen)
        _HOLDERS[screen] = weakref.ref(self)
        if ignore_size:
            self._size_ignored.add(screen)
        if read_only:
            self._read_only.add(screen)
        self._update_resize_notifiers()
        # weak arguments: an attached screen keeps nothing of this screen alive
        signals.connect_signal(screen, INPUT_DESCRIPTORS_CHANGED, _rehook, weak_args=(self, screen))
        if STARTED_SCREENS_CHANGED in getattr(type(screen), "signals", ()):
            signals.connect_signal(screen, STARTED_SCREENS_CHANGED, _inner_screens_changed, weak_args=(self,))
        self._hook(screen)
        try:
            if not self.started:
                return
            with self._checking():
                try:
                    screen.start()
                    if read_only:
                        screen.set_mouse_tracking(False)
                    elif self._mouse_tracking is not None:
                        screen.set_mouse_tracking(self._mouse_tracking)
                    if self._last is not None:
                        self._draw_on(screen, *self._last)
                except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                    self._failed(screen, exc)
            self._report_resize()
        finally:
            self._screens_changed(always=True)

    def detach(self, screen: BaseScreen) -> None:
        """Detach *screen*, which stops showing the view.

        Its input is no longer read, and it is stopped.
        The main loop learns of the view's size when the detach changes it.
        It keeps its palette.
        A screen whose failed stop :meth:`screen_failed` is handling is not stopped again.

        :raises ValueError: *screen* is not attached.
        :raises Exception: whatever stopping *screen* raises, once it is detached.
        """
        if screen not in self._screens:
            raise ValueError(f"{screen!r} is not attached")
        self._screens.remove(screen)
        del _HOLDERS[screen]
        self._size_ignored.discard(screen)
        self._read_only.discard(screen)
        self._update_resize_notifiers()
        self._shown.pop(screen, None)
        signals.disconnect_signal(screen, INPUT_DESCRIPTORS_CHANGED, _rehook, weak_args=(self, screen))
        if STARTED_SCREENS_CHANGED in getattr(type(screen), "signals", ()):
            signals.disconnect_signal(screen, STARTED_SCREENS_CHANGED, _inner_screens_changed, weak_args=(self,))
        if self._event_loop is not None:
            typing.cast("typing.Any", screen).unhook_event_loop(self._screen_loops.pop(screen, self._event_loop))
        try:
            if screen.started and screen is not self._failed_stop:
                screen.stop()
        finally:
            self._report_resize()
            self._screens_changed(always=True)

    def _real_terminals(self, *, started: bool = True) -> tuple[RealTerminal, ...]:
        """Return the started terminals of the attached screens, in the order of :attr:`screens`.

        With *started* false, the stopped ones count too.
        """
        # pylint: disable-next=protected-access  # BaseScreen's own method, called on each attached screen
        return tuple(terminal for screen in self._screens for terminal in screen._real_terminals(started=started))

    def _descendants(self) -> Iterator[BaseScreen]:
        """Yield the attached screens, and those of each attached multi-screen, at every depth."""
        for screen in self._screens:
            yield screen
            if isinstance(screen, Screen):
                yield from screen._descendants()  # pylint: disable=protected-access  # the same class

    def _started_descendants(self) -> Iterator[BaseScreen]:
        """Yield the started attached screens, and those of each started attached multi-screen, at every depth."""
        for screen in self._screens:
            if screen.started:
                yield screen
                if isinstance(screen, Screen):
                    yield from screen._started_descendants()  # pylint: disable=protected-access  # the same class

    def _screens_changed(self, *, always: bool = False) -> None:
        """Send STARTED_SCREENS_CHANGED when the attached screens that are started changed since it was last sent.

        With *always*, it is sent anyway, as after an attach or a detach.
        ``MOUSE_DRAG_INTERRUPTED`` is sent last when a screen a mouse press came from is no longer started below,
        also when a handler of the first signal raises.
        """
        started = tuple(screen for screen in self._screens if screen.started)
        try:
            if always or started != self._started_screens:
                self._started_screens = started
                self._emit(STARTED_SCREENS_CHANGED)
        finally:
            self._check_drags()

    def _check_drags(self) -> None:
        """Send ``MOUSE_DRAG_INTERRUPTED`` when a screen a mouse press came from is no longer started below.

        The main loop then ends every drag, so the presses are forgotten.
        """
        if self._pressed_on and not set(self._pressed_on.values()) <= set(self._started_descendants()):
            self._pressed_on.clear()
            self._emit(MOUSE_DRAG_INTERRUPTED)

    def _emit(self, name: str) -> None:
        """Send the signal *name*.

        An exception its handlers raise is recorded as the main loop's, not a screen's.
        Its handlers, such as the main loop's end of a drag, may run inside a callback of an attached screen.
        """
        try:
            signals.emit_signal(self, name)
        except BaseException as exc:
            self._main_loop_raised(exc)
            raise

    def _main_loop_raised(self, exc: BaseException) -> None:
        """Record *exc* as the main loop's own exception, when a block that checks for it runs."""
        if self._checking_depth:
            self._handler_error = exc

    def view_origin(
        self,
        screen: BaseScreen,
        screen_size: tuple[int, int],
        size: tuple[int, int],
        canvas: Canvas,
    ) -> tuple[int, int]:
        """Return the top left corner of the part of the view that a screen smaller than the view shows.

        The default is the top left corner of the view.
        A subclass may follow the cursor or :attr:`~urwid.Canvas.focus_area` instead.
        The corner returned is moved inside the view.

        :param screen: the attached screen being drawn.
        :param screen_size: its ``(cols, rows)``; at least one is smaller than the view's.
        :param size: the view's ``(cols, rows)``.
        :param canvas: the view.
        :returns: ``(left, top)`` in the view's columns and rows.
        """
        return 0, 0

    @contextlib.contextmanager
    def _checking(self) -> Iterator[None]:
        """Check for the main loop's exception inside the block.

        The exception is recorded for :meth:`_failed` inside the block and forgotten when the outermost block ends.
        """
        self._checking_depth += 1
        try:
            yield
        finally:
            self._checking_depth -= 1
            if not self._checking_depth:
                self._handler_error = None

    def _failed(self, screen: BaseScreen, exc: Exception) -> None:
        """Hand *exc* to :meth:`screen_failed`.

        An exception the main loop's own code raised through *screen* is raised again instead.

        :raises Exception: *exc*, when it is the main loop's, or as :meth:`screen_failed` raises it.
        """
        if exc is self._handler_error:
            self._handler_error = None
            raise exc
        self.screen_failed(screen, exc)

    def screen_failed(self, screen: BaseScreen, exc: Exception) -> None:
        """Handle *exc*, raised by the attached *screen*.

        It is raised while *screen* is started, drawn, erased or stopped, while it gives its size,
        or by a callback it registered with the event loop, such as the one that reads its input.

        The default raises *exc* again, as a single screen would.
        A subclass may detach *screen* and return: the other screens are then still served.

        :raises Exception: *exc*, by default.
        """
        raise exc

    # BaseScreen

    def start(self, *args: typing.Any, **kwargs: typing.Any) -> StoppingContext:
        """Start this screen and every attached screen, as :meth:`BaseScreen.start`.

        Each attached screen starts with the arguments its own last start recorded.

        :raises TypeError: arguments were given, which would mean something else to each screen.
            Nothing is recorded, so a later start without arguments is not refused.
        :raises Exception: the failure to start a screen, which :meth:`screen_failed` raises again by default.
        """
        if args or kwargs:
            raise TypeError("a multi-screen starts each screen as that screen was started last: give no arguments")
        return super().start()

    def _start(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Start every attached screen, each with the arguments its own last start recorded."""
        try:
            with self._checking():
                for screen in tuple(self._screens):
                    try:
                        screen.start()
                        if screen in self._read_only:
                            # also a nested multi-screen, which tells of no start
                            screen.set_mouse_tracking(False)
                    except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                        self._failed(screen, exc)
        finally:
            self._screens_changed()

    def _stop(self) -> None:
        """Stop every attached screen, also after one of them failed.

        The errors are raised once every screen was tried.

        :raises Exception: the one error :meth:`screen_failed` raised again.
        :raises ExceptionGroup: the errors, when more than one screen failed.
        """
        errors: list[Exception] = []
        with self._checking():
            for screen in tuple(self._screens):
                if not screen.started:
                    continue
                try:
                    screen.stop()
                except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                    self._failed_stop = screen
                    try:
                        self._failed(screen, exc)
                    except Exception as raised:  # noqa: BLE001  # every screen gets its stop first
                        errors.append(raised)
                    finally:
                        self._failed_stop = None
        if len(errors) == 1:
            raise errors[0]
        if errors:
            raise ExceptionGroup("screens failed to stop", errors)

    def get_cols_rows(self) -> tuple[int, int]:
        """Return the view's ``(cols, rows)``.

        They are the smallest columns and rows of the attached screens that are started,
        except those attached with ``ignore_size``.
        A screen that reports 0 columns or 0 rows, such as a terminal without a window size, is left out.
        An attached multi-screen is left out while none of its own screens sets its size,
        unless it overrides this method.
        With none left, the view keeps the size the main loop last learned:
        the size of the last ``"window resize"`` passed since the last frame, or else the size of that frame.
        Before the first frame, it is the size this screen was made with.
        A screen that fails to give its size goes to :meth:`screen_failed`, and is left out when that returns.

        :raises Exception: the failure to read a screen's size, which :meth:`screen_failed` raises again by default.
        """
        if sizes := self._set_sizes():
            return min(cols for cols, _rows in sizes), min(rows for _cols, rows in sizes)
        if self._resize_passed is not None:
            return self._resize_passed
        return self._size if self._last is None else self._last[0]

    def _set_sizes(self) -> list[tuple[int, int]]:
        """Return the sizes of the attached screens that set the view's size.

        They are the screens :meth:`get_cols_rows` counts.
        A multi-screen none of whose own screens sets its size is not one of them.
        A screen that fails to give its size goes to :meth:`screen_failed`, and is left out when that returns.

        :raises Exception: the failure to read a screen's size, which :meth:`screen_failed` raises again by default.
        """
        sizes: list[tuple[int, int]] = []
        with self._checking():
            for screen in tuple(self._screens):
                if not screen.started or screen in self._size_ignored:
                    continue
                try:
                    if _is_unsized(screen):
                        continue
                    size = screen.get_cols_rows()
                except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                    self._failed(screen, exc)
                    continue
                if 0 not in size:
                    sizes.append(size)
        return sizes

    def set_mouse_tracking(self, enable: bool = True) -> None:
        """Set the mouse tracking of every attached screen, and of the screens attached later.

        A screen attached with ``read_only`` keeps its mouse tracking off.
        """
        self._mouse_tracking = enable
        for screen in self._screens:
            if screen not in self._read_only:
                screen.set_mouse_tracking(enable)

    def set_input_timeouts(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Set the input timeouts of the attached screens that have them."""
        for screen in self._screens:
            if hasattr(screen, "set_input_timeouts"):
                screen.set_input_timeouts(*args, **kwargs)

    def clear(self) -> None:
        """Make every attached screen draw its whole frame again at the next draw."""
        for screen in self._screens:
            screen.clear()

    def erase_frame(self) -> None:
        """Erase the frame of every attached screen that is started and has ``erase_frame()``.

        A screen that draws in the normal buffer, such as the raw display without the alternate buffer,
        then leaves its terminal as it was before the frame, ready to be handed to another program.
        A failure on a screen goes to :meth:`screen_failed`.

        :raises Exception: the failure to erase a screen's frame, which :meth:`screen_failed` raises again by default.
        """
        with self._checking():
            for screen in tuple(self._screens):
                erase_frame = getattr(screen, "erase_frame", None)
                if not screen.started or erase_frame is None:
                    continue
                try:
                    erase_frame()
                except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                    self._failed(screen, exc)

    @property
    def terminal_default_colors(self) -> tuple[str | None, str | None]:
        """Return the default foreground and background colors of the first attached terminal that knows them.

        The pair comes whole from the first screen in the order of :attr:`screens`
        that is started, has ``terminal_default_colors`` and knows at least one of the two.
        Without one, both are None.
        They are the defaults of that one terminal.
        Another attached terminal may draw other defaults.
        They are read anew on each access, as the screens learn them from their terminals' replies.
        """
        for screen in self._screens:
            colors: tuple[str | None, str | None] = getattr(screen, "terminal_default_colors", (None, None))
            if screen.started and colors != (None, None):
                return colors
        return None, None

    # the features of a terminal that are no part of the view, up to notify_resize(): each attached screen that has
    # the method gets the call, and one that fails is logged, while the others still get it

    def set_title(self, title: str | None) -> None:
        """Set the title on every attached screen that shows one.

        Each screen that has ``set_title()`` gets it, whether started or not, and a screen that attaches later
        gets the last title set, None included.
        A screen that fails to set it is logged as an error, and the other screens still get it.

        :param title: the title, or None to give each screen back the title it had before.
        """
        no_keywords: dict[str, typing.Any] = {}
        self._kept_features["set_title"] = ((title,), no_keywords)
        for screen in tuple(self._screens):
            self._pass_on(screen, "set_title", title)

    def set_progress(self, state: ProgressState | None, *, percent: int = 0) -> None:
        """Show the progress of a task on every attached screen that shows one.

        Each screen that has ``set_progress()`` gets it, whether started or not, and a screen that attaches later
        gets the last progress set, None included.
        A screen that fails to show it is logged as an error, and the other screens still get it.

        :param state: ``"normal"``, ``"error"`` or ``"paused"`` with *percent*, ``"indeterminate"`` for a task whose
            progress is not known, or None to remove the progress.
        :param percent: how much of the task is done, from 0 to 100; ``"indeterminate"`` and None ignore it.
        :raises TypeError: *percent* is not an integer, for a state that takes it.
        :raises ValueError: *percent* is outside 0 to 100, for a state that takes it.
            Also raised when *state* is none of the states.
        """
        _checked_progress(state, percent)
        self._kept_features["set_progress"] = ((state,), {"percent": percent})
        for screen in tuple(self._screens):
            self._pass_on(screen, "set_progress", state, percent=percent)

    def bell(self) -> None:
        """Ring the bell of every started attached screen that has one.

        A screen that fails to ring it is logged as an error, and the other screens still ring.
        """
        self._pass_on_started("bell")

    def notify(self, title: str, body: str = "") -> None:
        """Show a desktop notification with *title* and *body* through every started attached screen that can.

        A screen that fails to show it is logged as an error, and the other screens still show it.
        """
        self._pass_on_started("notify", title, body)

    def copy_to_clipboard(self, text: str) -> None:
        """Copy *text* to the clipboard through every started attached screen that can.

        A screen that fails to copy it is logged as an error, and the other screens still copy it.
        """
        self._pass_on_started("copy_to_clipboard", text)

    def _pass_on_started(self, name: str, *args: typing.Any) -> None:
        """Call the method *name* with *args* on every started attached screen."""
        for screen in tuple(self._screens):
            if screen.started:
                self._pass_on(screen, name, *args)

    def _pass_on(self, screen: BaseScreen, name: str, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Call the method *name* of *screen* when it has one, logging a failure."""
        method = getattr(screen, name, None)
        if method is None:
            return
        try:
            method(*args, **kwargs)
        except Exception:
            self.logger.exception(f"{screen!r} failed to {name.replace('_', ' ')}")

    def notify_resize(self) -> None:
        """Tell every attached screen that has ``notify_resize()`` that its terminal's size may have changed.

        Call it from any thread or from a signal handler, such as the program's own ``SIGWINCH`` handler.
        It only calls those screens' ``notify_resize()``, which record the resize for their own input loop.
        """
        for notify in self._resize_notifiers:
            notify()

    def _update_resize_notifiers(self) -> None:
        """Record the ``notify_resize()`` of the attached screens that have it, for :meth:`notify_resize`."""
        self._resize_notifiers = tuple(
            typing.cast("typing.Any", screen).notify_resize
            for screen in self._screens
            if hasattr(screen, "notify_resize")
        )

    @property
    def signal_handler_setter(self) -> Callable[..., typing.Any] | None:
        """Return the function the attached screens set their signal handlers with."""
        return self._signal_handler_setter

    @signal_handler_setter.setter
    def signal_handler_setter(self, setter: Callable[..., typing.Any]) -> None:
        self._signal_handler_setter = setter
        for screen in self._screens:
            if hasattr(screen, "signal_handler_setter"):
                typing.cast("typing.Any", screen).signal_handler_setter = setter

    # palette: a change reaches the attached screens as the resolved entry, which each draws at its own depth

    def register_palette_entry(self, name: Hashable, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Register a palette entry here and on every attached screen, as :meth:`BaseScreen.register_palette_entry`."""
        super().register_palette_entry(name, *args, **kwargs)
        self._forward((name,))

    def register_palette(self, palette: Iterable[_PaletteEntry], *, replace: bool = False) -> None:
        """Register palette entries here and on every attached screen, as :meth:`BaseScreen.register_palette`.

        The entries registered before an invalid one reach the attached screens too.

        :raises ScreenError: an entry is invalid, as for :meth:`BaseScreen.register_palette`.
        """
        palette = list(palette)
        try:
            super().register_palette(palette, replace=replace)
        finally:
            # the longer entries went through register_palette_entry() already
            self._forward(item[0] for item in palette if len(item) == 2 and item[0] in self.palette)

    def remove_palette_entry(self, name: Hashable) -> None:
        """Remove a palette entry here and on the attached screens that have it.

        :raises ScreenError: no entry is registered as *name* here.
        """
        super().remove_palette_entry(name)
        for screen in self._screens:
            if name in screen.palette:
                screen.remove_palette_entry(name)

    def _forward(self, names: Iterable[Hashable]) -> None:
        """Register the entries *names* of this palette on every attached screen."""
        entries: list[tuple[Hashable, PaletteEntrySpecs]] = [(name, self.palette[name]) for name in names]
        if not entries:
            return
        for screen in self._screens:
            screen.register_palette(entries)

    # drawing

    def draw_screen(self, size: tuple[int, int], canvas: Canvas) -> None:
        """Draw *canvas*, the view, on every attached screen that is started, fitted to that screen's size.

        A screen that reports 0 columns or 0 rows is not drawn.
        It is drawn again from the first frame after it reports a size.
        A failure on a screen goes to :meth:`screen_failed`.
        When the view's size now differs from *size*, as after an attached screen was started on its own,
        the new size is reported to the main loop.

        .. important::
            An override calls ``super().draw_screen()``.
            This method records the last frame, which the resize reports and the screens attached later depend on.
            Without it, no ``"window resize"`` reaches the main loop.

        :raises Exception: the failure to draw a screen, which :meth:`screen_failed` raises again by default.
        """
        # a screen whose start sends no INPUT_DESCRIPTORS_CHANGED is picked up here
        self._screens_changed()
        self._last = (size, canvas)
        self._resize_passed = None
        with self._checking():
            for screen in tuple(self._screens):
                if not screen.started:
                    continue
                try:
                    self._draw_on(screen, size, canvas)
                except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                    self._failed(screen, exc)
        if self.get_cols_rows() != size:
            self._report_resize()

    def _draw_on(self, screen: BaseScreen, size: tuple[int, int], canvas: Canvas) -> None:
        """Draw the view *canvas* of *size* on *screen*, fitted to the size *screen* reports now.

        Nothing is drawn on a screen that reports 0 columns or 0 rows, and its mouse events are dropped.
        An attached multi-screen none of whose own screens sets its size is drawn at *size*, which it then keeps.
        """
        cols, rows = size
        screen_size = screen_cols, screen_rows = size if _is_unsized(screen) else screen.get_cols_rows()
        if 0 in screen_size:
            self._shown[screen] = _Shown(0, 0, 0, 0)
            return
        if screen_size == size:
            self._shown[screen] = _Shown(0, 0, cols, rows)
            screen.draw_screen(size, canvas)
            return
        shown_cols, shown_rows = min(cols, screen_cols), min(rows, screen_rows)
        left = top = 0
        if shown_cols < cols or shown_rows < rows:
            left, top = self.view_origin(screen, screen_size, size, canvas)
            left = max(0, min(left, cols - shown_cols))
            top = max(0, min(top, rows - shown_rows))
        fitted = CompositeCanvas(canvas)
        if shown_cols < cols:
            fitted.pad_trim_left_right(-left, -(cols - shown_cols - left))
        if shown_rows < rows:
            fitted.pad_trim_top_bottom(-top, -(rows - shown_rows - top))
        # a trim moves the cursor and keeps one that ends outside the part shown
        if (cursor := fitted.cursor) is not None and not (0 <= cursor[0] < shown_cols and 0 <= cursor[1] < shown_rows):
            fitted.cursor = None
        fill = self._fill_character()
        if shown_cols < screen_cols:
            right = SolidCanvas(fill, screen_cols - shown_cols, shown_rows)
            fitted = CanvasJoin([(fitted, None, True, shown_cols), (right, None, False, screen_cols - shown_cols)])
        if shown_rows < screen_rows:
            below = SolidCanvas(fill, screen_cols, screen_rows - shown_rows)
            fitted = CanvasCombine([(fitted, None, True), (below, None, False)])
        self._shown[screen] = _Shown(left, top, shown_cols, shown_rows)
        screen.draw_screen(screen_size, fitted)

    def _fill_character(self) -> str:
        """Return the fill character.

        It is chosen at each draw, since the target encoding can change after construction.
        """
        if self._fill is not None:
            return self._fill
        try:
            _MIDDLE_DOT.encode(util.get_encoding())
        except (UnicodeEncodeError, LookupError):
            return "."
        return _MIDDLE_DOT

    # input

    def get_input(self, raw_keys: bool = False) -> list[_Input] | tuple[list[_Input], list[int]]:
        """Return no input: the input of the attached screens comes through :meth:`hook_event_loop` only."""
        return ([], []) if raw_keys else []

    def hook_event_loop(self, event_loop: EventLoop, callback: _InputCallback) -> None:
        """Hand the input of every attached screen to *callback*, each screen through *event_loop*.

        :param event_loop: the event loop the main loop runs on.
        :param callback: takes the keys and mouse events of one batch, and its raw key codes.
        """
        self._event_loop = event_loop
        self._callback = callback
        for screen in self._screens:
            self._hook(screen)

    def unhook_event_loop(self, event_loop: EventLoop) -> None:
        """Stop reading the input of the attached screens.

        A size report and an end of the main loop that are still pending are dropped.
        """
        for screen in self._screens:
            typing.cast("typing.Any", screen).unhook_event_loop(self._screen_loops.pop(screen, event_loop))
        for alarm in (self._resize_alarm, self._exit_alarm):
            if alarm is not None:
                event_loop.remove_alarm(alarm)
        self._resize_alarm = self._exit_alarm = None
        self._event_loop = None
        self._callback = None

    def _hook(self, screen: BaseScreen) -> None:
        """Connect *screen* to the event loop with a callback that knows it serves *screen*."""
        if self._event_loop is None:
            return
        # weak: a hooked screen keeps nothing of this screen alive
        multi = weakref.ref(self)

        def from_screen(keys: list[_Input], raw: list[int]) -> None:
            if (alive := multi()) is not None:
                try:
                    alive._input(screen, keys, raw)  # pylint: disable=protected-access
                except BaseException as exc:
                    alive._main_loop_raised(exc)  # pylint: disable=protected-access
                    raise

        screen_loop = self._screen_loops[screen] = _ScreenEventLoop(self._event_loop, self, screen)
        typing.cast("typing.Any", screen).hook_event_loop(screen_loop, from_screen)

    def _input(self, screen: BaseScreen, keys: list[_Input], raw: list[int]) -> None:
        """Pass a batch of *screen* to the main loop, in its order.

        - A mouse event is read in the part of the view *screen* was drawn with last:
          one on the fill is dropped, another is moved by the part's corner.
          So the input of one screen never depends on a resize of another that is not drawn yet.
        - ``"window resize"`` is passed when the view's size differs from the size the main loop last learned,
          at the place of the screen's own resize in the batch, or first.
          The size is read when the batch is routed: a screen such as the WebSocket screen reports a new size
          only from the batch after its resize, and that batch then starts with the resize.
          So the input after a change of size is laid out at the new size, and an unchanged size is not reported.
          A mouse event after the resize is dropped, as on the raw display: it was aimed at a frame of the old size.
        - :exc:`~urwid.ExitMainLoop` from the main loop's callback is raised again from an alarm.
          A WebSocket screen takes it from its input as the end of its own session only,
          and the main loop is meant to end for every screen.
          No input is routed until the main loop ends.
        - The keys, mouse events and raw key codes of a screen attached with ``read_only`` are dropped.
          Its resize is passed as above.
          So is the input of a screen no longer attached at any depth,
          such as one that :meth:`screen_failed` detached while the size was read.
        """
        callback = self._callback
        if callback is None or self._exit_alarm is not None:
            return
        shown = self._shown.get(screen)
        passed: list[_Input] = []
        resize_at: int | None = None
        for key in keys:
            if key == "window resize":
                if resize_at is None:
                    resize_at = len(passed)
                continue
            if shown is None or not util.is_mouse_event(key):
                passed.append(key)
                continue
            event, button, col, row = typing.cast("tuple[str, int, int, int]", key)[:4]
            if col >= shown.cols or row >= shown.rows:
                continue
            if isinstance(key, PixelMouseEvent):
                passed.append(
                    PixelMouseEvent(event, button, col + shown.left, row + shown.top, pixel_offset=key.pixel_offset)
                )
            else:
                passed.append((event, button, col + shown.left, row + shown.top))
        if screen in self._read_only:
            passed.clear()
            raw = raw[:0]
        if self._take_size_change():
            at = 0 if resize_at is None else resize_at
            # a mouse event after the resize was aimed at a frame of the old size, as on the raw display
            passed = [*passed[:at], "window resize", *(key for key in passed[at:] if not util.is_mouse_event(key))]
        # the screen the batch came from at any depth, which an attached multi-screen names while it passes the batch
        # pylint: disable-next=protected-access  # the same class
        source = (screen._input_source if isinstance(screen, Screen) else None) or screen
        if source not in set(self._descendants()):
            # it is no longer attached at any depth, for example after screen_failed() detached it during the size
            # query: only the view's new size is passed
            passed = [key for key in passed if key == "window resize"]
            raw = raw[:0]
        # the drags the main loop follows: a press of a button other than the wheel starts one,
        # its release or a release that names no button (0) ends it
        for key in passed:
            if util.is_mouse_event(key):
                event, button = typing.cast("tuple[str, int, int, int]", key)[:2]
                if event.endswith("mouse press") and button not in _WHEEL_BUTTONS:
                    self._pressed_on[button] = source
                elif event.endswith("mouse release"):
                    if button:
                        self._pressed_on.pop(button, None)
                    else:
                        self._pressed_on.clear()
        if not passed and not raw:
            return
        self._input_source = source
        try:
            callback(passed, raw)
        except ExitMainLoop:
            if self._event_loop is None:
                raise
            multi = weakref.ref(self)

            def exit_main_loop() -> None:
                if (alive := multi()) is not None:
                    alive._exit_alarm = None  # pylint: disable=protected-access
                raise ExitMainLoop

            self._exit_alarm = self._event_loop.alarm(0, exit_main_loop)
        finally:
            self._input_source = None

    def _take_size_change(self) -> bool:
        """Return whether a ``"window resize"`` is due now.

        A resize that is due is recorded as passed.
        It is due when the view's size differs from the size the main loop last learned:
        the size of the last resize passed since the last frame, or else the size of that frame.
        None is due before the first frame or while stopped: the main loop reads the size for both.
        """
        if self._last is None or not self.started:
            return False
        known = self._resize_passed if self._resize_passed is not None else self._last[0]
        if (size := self.get_cols_rows()) == known:
            return False
        self._resize_passed = size
        return True

    def _report_resize(self) -> None:
        """Report a change of the view's size from an alarm.

        The main loop gets a ``"window resize"`` when one is due by :meth:`_take_size_change`,
        and none while an end of the main loop is pending.
        A draw follows an alarm, so the new size is drawn.
        """
        if self._event_loop is None or self._callback is None or self._resize_alarm is not None:
            return
        multi = weakref.ref(self)

        def report() -> None:
            if (alive := multi()) is None:
                return
            # pylint: disable=protected-access  # the screen's own alarm, kept off the screen for the weak reference
            alive._resize_alarm = None
            callback = alive._callback
            if callback is not None and alive._exit_alarm is None and alive._take_size_change():
                callback(["window resize"], [])

        self._resize_alarm = self._event_loop.alarm(0, report)


def _rehook(multi: Screen, screen: BaseScreen) -> None:
    """Connect the attached *screen* to the event loop again after its input descriptors changed.

    A module-level function with weak arguments, so that *screen* keeps nothing of *multi* alive.
    """
    # pylint: disable=protected-access  # the screen's own handler, kept off the screen for the weak arguments
    if screen not in multi._screens:
        return
    try:
        if screen in multi._read_only and screen.started:
            # a raw display turns the mouse tracking it had before on again at each start
            screen.set_mouse_tracking(False)
        if multi._event_loop is not None:
            typing.cast("typing.Any", screen).unhook_event_loop(multi._screen_loops.pop(screen, multi._event_loop))
            multi._hook(screen)
            multi._report_resize()
    finally:
        # a stop, or a start that failed; last, since its handlers may raise
        multi._screens_changed()


def _inner_screens_changed(multi: Screen) -> None:
    """Send STARTED_SCREENS_CHANGED from *multi* when an attached multi-screen sent it.

    Report a change of the view size of *multi* too, since the attached multi-screen may now set it or no longer set it.
    End the drags when a screen a press came from is no longer started below *multi*.
    A module-level function with a weak argument, so that the attached multi-screen keeps nothing of *multi* alive.
    """
    # pylint: disable=protected-access  # the screen's own handler, kept off the screen for the weak argument
    try:
        multi._emit(STARTED_SCREENS_CHANGED)
        multi._report_resize()
    finally:
        # a screen a press came from may have stopped inside the attached multi-screen
        multi._check_drags()


def _is_unsized(screen: BaseScreen) -> bool:
    """Return whether *screen* is a multi-screen none of whose own screens sets its size.

    A subclass that overrides :meth:`Screen.get_cols_rows` sets its size itself, so it is never unsized.
    """
    # pylint: disable-next=protected-access  # the same class, one level down
    return isinstance(screen, Screen) and type(screen).get_cols_rows is Screen.get_cols_rows and not screen._set_sizes()
