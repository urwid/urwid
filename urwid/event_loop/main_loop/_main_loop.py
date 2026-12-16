# Urwid main loop code
#    Copyright (C) 2004-2012  Ian Ward
#    Copyright (C) 2008 Walter Mundt
#    Copyright (C) 2009 Andrew Psaltis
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


"""MainLoop: the loop that connects a widget tree, a display module and an event loop."""

from __future__ import annotations

import logging
import math
import typing

from urwid import display
from urwid.widget import PopUpTarget

from ..select_loop import SelectEventLoop
from ._run import _MainLoopRun

if typing.TYPE_CHECKING:
    import threading
    from collections.abc import Callable, Iterable

    from urwid.display import BaseScreen
    from urwid.display.common import PaletteEntry
    from urwid.widget import AbstractWidget

    from ..abstract_loop import EventLoop
    from ._common import _Activation, _NoThreadCalls, _ThreadCalls
    from ._input import _ExternalLoopScreen, _MouseReleaseSubscription
    from ._run import _StopSubscription


class MainLoop(_MainLoopRun):
    """This is the standard main loop implementation for a single interactive session.

    :param widget: the topmost widget used for painting the screen, stored as
                   :attr:`widget` and may be modified. Must be a box widget.

    :param palette: initial palette for screen

    :param screen: screen to use, default is a new :class:`display.raw.Screen`
                   instance; stored as :attr:`screen`

    :param handle_mouse: ``True`` to ask :attr:`.screen` to process mouse events

    :param input_filter: a function to filter input before sending it to
                   :attr:`.widget`, called from :meth:`.input_filter`

    :param unhandled_input: a function called when input is not handled by
                            :attr:`.widget`, called from :meth:`.unhandled_input`

    :param event_loop: if :attr:`.screen` supports external an event loop it may be
                       given here, default is a new :class:`SelectEventLoop` instance;
                       stored as :attr:`.event_loop`

    :param pop_ups: `True` to wrap :attr:`.widget` with a :class:`PopUpTarget`
                    instance to allow any widget to open a pop-up anywhere on the screen;
                    required by :class:`DropDown` and other :class:`PopUpLauncher` widgets

    :param poll_interval: seconds between checks of watched files and :meth:`call_from_thread` calls
                          while the curses screen waits for input, except on Windows; stored as :attr:`poll_interval`.
                          ``None``, the default, checks them only after input or an alarm.
                          See :ref:`screens-without-event-loop-support`.

    :param resized: a function called with the new screen size once the screen stopped changing its size,
                    called from :meth:`.resized`

    :param resize_delay: seconds without a further resize that :meth:`.resized` waits for, 0.1 by default


    .. attribute:: screen

        The screen object this main loop uses for screen updates and reading input

    .. attribute:: event_loop

        The event loop object this main loop uses for waiting on alarms and IO

    .. note::
        Some :attr:`event_loop` implementations accept an ``async def`` callback in addition to a
        plain callable - see the specific implementation's own documentation for whether it does,
        and how it runs one. :meth:`set_alarm_in`, :meth:`set_alarm_at`, :meth:`watch_file` and
        :meth:`watch_pipe` all detect an ``async def`` callback and pass that detection through to
        :attr:`event_loop`; whether it actually does anything still depends on :attr:`event_loop`.
    """

    __slots__ = ()

    def __init__(
        self,
        widget: AbstractWidget,
        palette: Iterable[PaletteEntry] = (),
        screen: BaseScreen | None = None,
        handle_mouse: bool = True,
        input_filter: (
            Callable[[list[str | tuple[str, int, int, int]], list[int]], list[str | tuple[str, int, int, int]]] | None
        ) = None,
        unhandled_input: Callable[[str | tuple[str, int, int, int]], bool | None] | None = None,
        event_loop: EventLoop | None = None,
        pop_ups: bool = False,
        *,
        poll_interval: float | None = None,
        resized: Callable[[tuple[int, int]], None] | None = None,
        resize_delay: float = 0.1,
    ) -> None:
        """
        Set up the main loop around a top-level widget, a screen and an event loop.

        :raises NotImplementedError: an *event_loop* is given but *screen* does not support external event loops.
        :raises ValueError: *poll_interval* is not ``None`` or a finite number of seconds of at least 0.1.
            Also when *resize_delay* is not a finite, non-negative number of seconds.
        """
        if not (math.isfinite(resize_delay) and resize_delay >= 0):
            raise ValueError(f"resize_delay must be a finite, non-negative number of seconds, not {resize_delay!r}")
        self._poll_interval: float | None = None
        self.poll_interval = poll_interval
        self._resized = resized
        self._resize_delay = resize_delay
        # the alarm that calls resized() once the resizes stop, while one is pending
        self._resize_alarm: typing.Any = None
        # the size last passed to resized() in this run, so a second report of one size is dropped
        self._size_reported: tuple[int, int] | None = None
        self.logger = logging.getLogger(__package__).getChild(self.__class__.__name__)
        self._widget = widget
        self._topmost_widget = widget
        self.handle_mouse = handle_mouse
        self._pop_ups = False  # only initialize placeholder
        self.pop_ups = pop_ups  # triggers property setting side-effect

        if not screen:
            screen = display.raw.Screen()

        if palette:
            screen.register_palette(palette)

        self.screen: BaseScreen = screen
        self.screen_size: tuple[int, int] | None = None
        # process_input read the screen size after the last "window resize" of its batch, so it is current
        self._size_read_after_resize = False

        self._unhandled_input = unhandled_input
        self._input_filter = input_filter

        if not hasattr(screen, "hook_event_loop") and event_loop is not None:
            raise NotImplementedError(f"screen object passed {screen!r} does not support external event loops")
        if event_loop is None:
            event_loop = SelectEventLoop()
        self.event_loop: EventLoop = event_loop
        self.idle_handle: typing.Any = None

        if hasattr(self.screen, "signal_handler_setter"):
            # Tell the screen what function it must use to set
            # signal handlers
            typing.cast("_ExternalLoopScreen", self.screen).signal_handler_setter = self.event_loop.set_signal_handler

        # write end -> (event loop watch handle, read end)
        self._watch_pipes: dict[int, tuple[typing.Any, int]] = {}
        # set from start() to stop(): the entry that makes this loop the running loop
        self._activation: _Activation | None = None
        # set while the loop runs: the calls other threads hand over through call_from_thread(),
        # or the reason the run takes none
        self._thread_calls: _ThreadCalls | typing.Literal[_NoThreadCalls.UNWATCHABLE] | None = None
        # subscribe_mouse_release() callbacks of the unfinished drag
        self._mouse_release_subscriptions: list[_MouseReleaseSubscription] = []
        # the thread in which process_input() is dispatching a "mouse press" of a button other than the wheel,
        # and its button: the one event subscribe_mouse_release() accepts
        self._dispatched_press: tuple[threading.Thread, int] | None = None
        # how many times _end_mouse_drag() ran: a dispatch that saw it run does not reopen subscribing
        self._drag_ends = 0
        # subscribe_stop() callbacks, called at the next stop, by the handle each returned
        self._stop_subscriptions: dict[object, _StopSubscription] = {}

    @property
    def widget(self) -> AbstractWidget:
        """Property for the topmost widget used to draw the screen.

        This must be a box widget.
        """
        return self._widget

    @widget.setter
    def widget(self, widget: AbstractWidget) -> None:
        self._widget = widget
        if self.pop_ups and hasattr(self._topmost_widget, "original_widget"):
            # pyrefly: ignore[missing-attribute]  # hasattr() does not narrow
            self._topmost_widget.original_widget = self._widget
        else:
            self._topmost_widget = self._widget

    @property
    def pop_ups(self) -> bool:
        """Return whether pop-up widgets opened via :class:`PopUpLauncher` are shown automatically."""
        return self._pop_ups

    @pop_ups.setter
    def pop_ups(self, pop_ups: bool) -> None:
        self._pop_ups = pop_ups
        if pop_ups:
            self._topmost_widget = PopUpTarget(self._widget)
        else:
            self._topmost_widget = self._widget
