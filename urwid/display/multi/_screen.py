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

import typing
import weakref

from urwid import signals, str_util
from urwid.display.common import (
    INPUT_DESCRIPTORS_CHANGED,
    MOUSE_DRAG_INTERRUPTED,
    STARTED_SCREENS_CHANGED,
    BaseScreen,
)

from ._input import _MultiScreenInput, _ScreenEventLoop

if typing.TYPE_CHECKING:
    from collections.abc import Callable

    from urwid.canvas import Canvas
    from urwid.display.common._screen import _SignalKeys
    from urwid.event_loop import EventLoop

    from ._view import _InputCallback, _Shown


# the multi-screen each screen is attached to; weak both ways, so that neither side keeps the other alive
_HOLDERS: typing.Final[weakref.WeakKeyDictionary[BaseScreen, weakref.ref[Screen]]] = weakref.WeakKeyDictionary()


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


class Screen(_MultiScreenInput):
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
        # the signal keys kept with tty_signal_keys(keep=True), set on screens attached later; None for a key not kept
        self._kept_signal_keys: _SignalKeys = (None, None, None, None, None)
        # for intr, quit, start, stop and susp, whether each attached terminal keeps the key through this screen
        self._kept_through: dict[BaseScreen, tuple[bool, bool, bool, bool, bool]] = {}

    def attach(self, screen: BaseScreen, *, ignore_size: bool = False, read_only: bool = False) -> None:
        """Attach *screen*, so that it shows the view.

        It gets the whole palette; entries it had before stay.
        It gets the last title and progress set, as :meth:`set_title` and :meth:`set_progress` describe;
        a failure there is logged, and the attach goes on.
        It shows the view from the next frame on.
        It gets the signal keys kept with :meth:`tty_signal_keys`.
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
        :raises Exception: the failure to set the signal keys kept with :meth:`tty_signal_keys`, or to start or draw
            *screen*, which :meth:`screen_failed` raises again by default.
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
            if self._kept_signal_keys != (None,) * 5:
                with self._checking():
                    try:
                        self._pass_signal_keys(screen, self._kept_signal_keys, keep=True)
                    except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                        self._failed(screen, exc)
                if screen not in self._screens:
                    return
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
        The signal keys kept through this screen are released on it, as :meth:`tty_signal_keys` describes.
        The main loop learns of the view's size when the detach changes it.
        It keeps its palette.
        A screen whose failed stop :meth:`screen_failed` is handling is not stopped again.

        :raises ValueError: *screen* is not attached.
        :raises Exception: whatever releasing the signal keys kept through this screen or stopping *screen* raises,
            once it is detached; it is stopped also when the release fails.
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
            try:
                # pylint: disable-next=protected-access  # the same class
                nested_keeps = isinstance(screen, Screen) and screen._kept_signal_keys != (None,) * 5
                if screen in self._kept_through or nested_keeps:
                    # what is kept through this screen is released, and a nested multi-screen releases its own
                    self._pass_signal_keys(screen, (None,) * 5, keep=False)
            finally:
                if screen.started and screen is not self._failed_stop:
                    screen.stop()
        finally:
            self._report_resize()
            self._screens_changed(always=True)
