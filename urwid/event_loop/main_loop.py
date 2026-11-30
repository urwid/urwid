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


"""The main loop that connects a widget tree, a display module and an event loop."""

from __future__ import annotations

import contextvars
import enum
import functools
import heapq
import inspect
import logging
import math
import os
import socket
import sys
import threading
import time
import typing
import weakref
from collections import deque
from contextlib import contextmanager, suppress

from urwid import _selectors, display, signals
from urwid.command_map import Command, command_map
from urwid.display.common import INPUT_DESCRIPTORS_CHANGED
from urwid.util import StoppingContext, is_mouse_event
from urwid.widget import MouseButton, PopUpTarget

from .abstract_loop import ExitMainLoop
from .select_loop import SelectEventLoop

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable
    from typing import Literal, ParamSpec, Self

    from urwid.display import BaseScreen
    from urwid.display.common import PaletteEntry
    from urwid.widget import AbstractWidget

    from .abstract_loop import EventLoop

    _T = typing.TypeVar("_T")
    _Spec = ParamSpec("_Spec")
    # a subscribe_mouse_release() callback, or a weak reference to its method, its arguments,
    # and the button whose press started the drag
    _MouseReleaseSubscription = tuple[Callable[[], Callable[..., object] | None], tuple[typing.Any, ...], int]

    class _ExternalLoopScreen(typing.Protocol):
        """Screen able to drive an external event loop (e.g. raw_display / curses screens).

        These members are not part of :class:`BaseScreen`;
        :class:`MainLoop` only uses them after guarding with ``hasattr``
        (or after :meth:`MainLoop.start` raised :exc:`CantUseExternalLoop`),
        so accessing them through this protocol via ``cast`` is safe.
        """

        signal_handler_setter: Callable[..., typing.Any]

        def hook_event_loop(
            self,
            event_loop: EventLoop,
            callback: Callable[[list[str | tuple[str, int, int, int]], list[int]], typing.Any],
        ) -> None:
            """Register `callback` with `event_loop` to be called when input is available."""

        def unhook_event_loop(self, event_loop: EventLoop) -> None:
            """Remove the input callback previously registered with `event_loop`."""

        def get_input(self, raw_keys: Literal[True]) -> tuple[list[str | tuple[str, int, int, int]], list[int]]:
            """Return the input received since the last call, alongside its raw key codes."""
            ...

        def set_input_timeouts(self, max_wait: float | None = ...) -> None:
            """Set the maximum time to wait for input before returning, in seconds."""

    class _EventLoopWithAlarmsStore(typing.Protocol):
        """Event loop that stores its alarms and watched files (like :class:`SelectEventLoop`).

        Not all event loops store them.
        """

        _alarms: list[tuple[float, int, Callable[[], typing.Any]]]
        _watch_files: dict[int, Callable[[], typing.Any]]


IS_WINDOWS = sys.platform == "win32"
PIPE_BUFFER_READ_SIZE = 4096  # can expect this much on Linux, so try for that
# Calls run by one pass of MainLoop.call_from_thread() work; the event loop serves input and alarms between passes.
_THREAD_CALLS_PER_PASS: typing.Final = 64
_NOT_RUNNING: typing.Final = "the urwid MainLoop is not running"
_CANNOT_WATCH: typing.Final = "the event loop of this urwid MainLoop cannot watch files, which call_from_thread() needs"
# Shortest MainLoop.poll_interval: the curses screen waits in tenths of a second, and rounds less to no wait at all.
_MIN_POLL_INTERVAL: typing.Final = 0.1

__all__ = ("CantUseExternalLoop", "MainLoop", "get_running_loop", "get_running_loop_or_none")


class _Activation:
    """One entry of the running-loop stack, shared by every context that copied the tuple holding it.

    Ending an entry clears :attr:`loop`, which ends it in all of those contexts at once and releases the loop.
    """

    __slots__ = ("__weakref__", "loop", "previous", "running", "thread")

    def __init__(self, loop: MainLoop, *, running: bool, previous: _Activation | None = None) -> None:
        self.loop: MainLoop | None = loop  # None once the entry ended: lookups skip it
        self.running: typing.Final = running  # False: a mask, which hides every entry below it
        self.previous = previous  # the start entry of the same loop that this one is nested in
        self.thread: typing.Final = threading.current_thread()  # the thread that pushed it


class _ThreadCall:
    """One call queued by :meth:`MainLoop.call_from_thread`."""

    __slots__ = ("__weakref__", "call", "taken")

    def __init__(self, call: Callable[[], object]) -> None:
        self.call: typing.Final = call
        # Set by the loop thread before it runs the call, so the sender can tell a call that ran from a dropped one.
        self.taken = False


class _NoThreadCalls(enum.Enum):
    """Why a run of :class:`MainLoop` takes no :meth:`MainLoop.call_from_thread` calls although it is running."""

    UNWATCHABLE = enum.auto()  # the event loop cannot watch files, such as asyncio's ProactorEventLoop


class _ThreadCalls:
    """Calls handed to a running :class:`MainLoop` from other threads, for one run of the loop.

    A sender keeps the object it found, so a call made across :meth:`MainLoop.stop` lands in the deque of the ended
    run, which nothing reads any more, and never in the deque of a later run.
    """

    __slots__ = ("__weakref__", "active", "calls", "drawn", "handle", "reader", "writer")

    def __init__(self, reader: socket.socket, writer: socket.socket) -> None:
        # append() and popleft() of a deque are atomic, so neither a thread nor a signal handler takes a lock.
        self.calls: deque[_ThreadCall] = deque()
        self.reader: typing.Final = reader  # watched by the event loop; one byte is sent per wake-up
        self.writer: typing.Final = writer
        self.handle: typing.Any = None  # the event loop's watch of reader
        self.active = True  # False once the run ended: a pass in progress stops after its current call
        self.drawn = True  # the screen was drawn since the last pass


# Immutable tuples: a mutable default would be shared by every context of the process.
_running: typing.Final[contextvars.ContextVar[tuple[_Activation, ...]]] = contextvars.ContextVar(
    "urwid_running_loops",
    default=(),
)


def get_running_loop_or_none() -> MainLoop | None:
    """Return the :class:`MainLoop` running in the current thread or task, or ``None`` when there is none.

    A loop is running between its :meth:`~MainLoop.start` (or :meth:`~MainLoop.run`) and its :meth:`~MainLoop.stop`.
    It is also the running loop inside every alarm, watch, input and render call it makes,
    and inside :meth:`~MainLoop.draw_screen` and :meth:`~MainLoop.process_input` called by hand.
    A context copied from one where the loop runs sees it too, until the loop stops.

    >>> print(get_running_loop_or_none())
    None
    """
    for entry in reversed(_running.get()):
        if (loop := entry.loop) is not None:
            return loop if entry.running else None
    return None


def _get_running_loop_of_this_thread() -> MainLoop | None:
    """Return the loop :func:`get_running_loop_or_none` finds, when the current thread started it or runs its callback.

    A thread that only runs in a copy of the loop's context, such as every thread started from a loop callback on a
    free-threaded build, gets ``None``.
    """
    if (loop := get_running_loop_or_none()) is None:
        return None
    thread = threading.current_thread()
    return loop if any(entry.loop is loop and entry.thread is thread for entry in _running.get()) else None


def get_running_loop() -> MainLoop:
    """Return the :class:`MainLoop` running in the current thread or task.

    It is the loop :func:`get_running_loop_or_none` finds.

    :raises RuntimeError: no loop is running in the current thread or task.
    """
    if (loop := get_running_loop_or_none()) is None:
        raise RuntimeError("no urwid MainLoop is running in this thread or task")
    return loop


class CantUseExternalLoop(Exception):
    """Raised when an event loop given to :class:`MainLoop` cannot be reused as an external loop."""


class MainLoop:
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

    __slots__ = (
        "__dict__",
        "__weakref__",
        "_activation",
        "_dispatched_press",
        "_drag_ends",
        "_input_filter",
        "_mouse_release_subscriptions",
        "_poll_interval",
        "_pop_ups",
        "_resize_alarm",
        "_resize_delay",
        "_resized",
        "_size_read_after_resize",
        "_thread_calls",
        "_topmost_widget",
        "_unhandled_input",
        "_watch_pipes",
        "_widget",
        "event_loop",
        "handle_mouse",
        "idle_handle",
        "logger",
        "screen",
        "screen_size",
    )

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
        self.logger = logging.getLogger(__name__).getChild(self.__class__.__name__)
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
        # the thread in which process_input() is dispatching a "mouse press", and its button:
        # the one event subscribe_mouse_release() accepts
        self._dispatched_press: tuple[threading.Thread, int] | None = None
        # how many times _end_mouse_drag() ran: a dispatch that saw it run does not reopen subscribing
        self._drag_ends = 0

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
    def poll_interval(self) -> float | None:
        """Seconds between checks of watched files while the curses screen waits for input, or ``None``.

        ``None`` checks them only after input or an alarm.
        A change takes effect at the next wait for input, also while the loop runs.
        See :ref:`screens-without-event-loop-support`.
        """
        return self._poll_interval

    @poll_interval.setter
    def poll_interval(self, poll_interval: float | None) -> None:
        """Set the seconds between checks of watched files while the curses screen waits for input.

        :raises ValueError: *poll_interval* is not ``None`` or a finite number of seconds of at least 0.1.
        """
        if poll_interval is not None and not (math.isfinite(poll_interval) and poll_interval >= _MIN_POLL_INTERVAL):
            msg = f"poll_interval must be None or at least {_MIN_POLL_INTERVAL} seconds, not {poll_interval!r}"
            raise ValueError(msg)
        self._poll_interval = poll_interval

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

    def _make_alarm_callback(
        self,
        callback: Callable[[Self, _T | None], typing.Any],
        user_data: _T | None,
    ) -> Callable[[], typing.Any]:
        """Wrap *callback* for :attr:`event_loop`, preserving ``async def`` support.

        An event loop implementation that supports scheduling an ``async def`` callback
        detects it by checking the callback it is directly given, so the wrapper returned
        here has to be an ``async def`` function itself whenever *callback* is one.

        :param callback: function to call with this main loop object and *user_data*
        :param user_data: user data to pass to *callback*
        :returns: a zero-argument callback suitable for :meth:`EventLoop.alarm`
        """
        if inspect.iscoroutinefunction(callback):

            async def cb() -> None:
                with self._as_running():
                    try:
                        await callback(self, user_data)
                    except ExitMainLoop:
                        raise
                    except Exception:
                        self.logger.exception("Unhandled exception in alarm callback %r", callback)

        else:

            def cb() -> None:  # type: ignore[misc]  # intentionally the sync variant of the branch above
                with self._as_running():
                    try:
                        callback(self, user_data)
                    except ExitMainLoop:
                        raise
                    except Exception:
                        self.logger.exception("Unhandled exception in alarm callback %r", callback)

        return cb

    def set_alarm_in(
        self,
        sec: float,
        callback: Callable[[Self, _T | None], typing.Any],
        user_data: _T | None = None,
    ) -> typing.Any:
        """Schedule an alarm in *sec* seconds that will call *callback* from the within the :meth:`run` method.

        :param sec: seconds until alarm
        :param callback: function to call with two parameters: this main loop
                         object and *user_data*
        :param user_data: optional user data to pass to the callback
        :returns: a handle that may be passed to :meth:`remove_alarm`.

        .. note::
            *callback* may be an ``async def`` function on an :attr:`event_loop`
            implementation that supports one; see the note on :class:`MainLoop`.

        .. note::
            *callback* is called as ``callback(loop, user_data)``.
            Exceptions raised by *callback* (for example from a callback
            declared with the wrong signature) are logged with their
            traceback, naming the callback, and do not stop the loop.
            :exc:`ExitMainLoop` still exits the loop as usual.
        """
        self.logger.debug(f"Setting alarm in {sec!r} seconds with callback {callback!r}")
        return self.event_loop.alarm(sec, self._make_alarm_callback(callback, user_data))

    def set_alarm_at(
        self,
        tm: float,
        callback: Callable[[Self, _T | None], typing.Any],
        user_data: _T | None = None,
    ) -> typing.Any:
        """Schedule an alarm at *tm* time that will call *callback* from the within the :meth:`run` function.

        :param tm: time to call callback e.g. ``time.time() + 5``
        :param callback: function to call with two parameters: this main loop
                         object and *user_data*
        :param user_data: optional user data to pass to the callback
        :returns: a handle that may be passed to :meth:`remove_alarm`.

        .. note::
            *callback* may be an ``async def`` function on an :attr:`event_loop`
            implementation that supports one; see the note on :class:`MainLoop`.

        .. note::
            Exceptions raised by *callback* are logged with their traceback,
            naming the callback, and do not stop the loop.
            :exc:`ExitMainLoop` still exits the loop as usual.
        """
        sec = tm - time.time()
        self.logger.debug(f"Setting alarm in {sec!r} seconds with callback {callback!r}")
        return self.event_loop.alarm(sec, self._make_alarm_callback(callback, user_data))

    def remove_alarm(self, handle: typing.Any) -> bool:
        """Remove an alarm. Return ``True`` if *handle* was found, ``False`` otherwise."""
        return self.event_loop.remove_alarm(handle)

    if not IS_WINDOWS:

        def watch_pipe(self, callback: Callable[[bytes], bool | None]) -> int:
            """Create a pipe used by another thread or subprocess to trigger *callback* in the main loop.

            :param callback: function taking one parameter to call from within the process/thread running the main loop

            This method returns a file descriptor attached to the write end of a pipe.
            The read end of the pipe is added to the list of files :attr:`event_loop` is watching.
            When data is written to the pipe the callback function will be called
            and passed a single value containing data read from the pipe.

            This method may be used any time you want to update widgets from a subprocess.
            Another thread hands work to the loop with :meth:`call_from_thread` instead.

            Data may be written to the returned file descriptor with ``os.write(fd, data)``.
            Ensure that data is less than 512 bytes (or 4K on Linux)
            so that the callback will be triggered just once with the complete value of data passed in.

            If the callback returns ``False`` then the watch will be removed from :attr:`event_loop`
            and the read end of the pipe will be closed.
            The same happens once every write end is closed: the callback then receives ``b""`` one last time.
            You are responsible for closing the write end of the pipe with ``os.close(fd)``.

            .. note::
                *callback* may be an ``async def`` function on an :attr:`event_loop`
                implementation that supports one; see the note on :class:`MainLoop`.
            """
            import fcntl

            pipe_rd, pipe_wr = os.pipe()
            fcntl.fcntl(pipe_rd, fcntl.F_SETFL, os.O_NONBLOCK)
            entry: tuple[typing.Any, int] | None = None

            # A callback acts only while its own entry is registered: once remove_watch_pipe() closed the read end,
            # its descriptor number may already belong to another file.
            if inspect.iscoroutinefunction(callback):

                async def cb() -> None:
                    if self._watch_pipes.get(pipe_wr) is not entry:
                        return
                    try:
                        data = os.read(pipe_rd, PIPE_BUFFER_READ_SIZE)
                    except BlockingIOError:
                        return  # a task started by an earlier wake-up already read the data
                    with self._as_running():
                        if not data:
                            # Removed before awaiting: the pipe stays readable at its end, starting a task per pass.
                            self.remove_watch_pipe(pipe_wr)
                            await callback(data)
                        elif await callback(data) is False and self._watch_pipes.get(pipe_wr) is entry:
                            self.remove_watch_pipe(pipe_wr)

            else:

                def cb() -> None:  # type: ignore[misc]  # intentionally the sync variant of the branch above
                    if self._watch_pipes.get(pipe_wr) is not entry:
                        return
                    data = os.read(pipe_rd, PIPE_BUFFER_READ_SIZE)
                    with self._as_running():
                        if (callback(data) is False or not data) and self._watch_pipes.get(pipe_wr) is entry:
                            self.remove_watch_pipe(pipe_wr)

            # An entry left under this number belongs to a write end the caller has closed since.
            self.remove_watch_pipe(pipe_wr)
            entry = (self.event_loop.watch_file(pipe_rd, cb), pipe_rd)
            self._watch_pipes[pipe_wr] = entry
            return pipe_wr

        def remove_watch_pipe(self, write_fd: int) -> bool:
            """
            Close the read end of the pipe and remove the watch created by :meth:`watch_pipe`.

            :returns: ``True`` if the watch pipe exists, ``False`` otherwise

            .. note:: You are responsible for closing the write end of the pipe.
            """
            try:
                watch_handle, pipe_rd = self._watch_pipes.pop(write_fd)
            except KeyError:
                return False

            self.event_loop.remove_watch_file(watch_handle)
            os.close(pipe_rd)
            return True

    def watch_file(self, fd: int, callback: Callable[[], typing.Any]) -> typing.Any:
        """Call *callback* when *fd* has some data to read. No parameters are passed to callback.

        :returns: a handle that may be passed to :meth:`remove_watch_file`.

        .. note::
            *callback* may be an ``async def`` function on an :attr:`event_loop`
            implementation that supports one; see the note on :class:`MainLoop`.

        .. note::
            With a screen that has no event loop support, such as the curses screen,
            *fd* is checked after input or an alarm, and every :attr:`poll_interval` seconds when it is set,
            except on Windows.
        """
        self.logger.debug(f"Setting watch file descriptor {fd!r} with {callback!r}")
        if inspect.iscoroutinefunction(callback):

            async def cb() -> typing.Any:
                with self._as_running():
                    return await callback()

        else:

            def cb() -> typing.Any:  # type: ignore[misc]  # intentionally the sync variant of the branch above
                with self._as_running():
                    return callback()

        return self.event_loop.watch_file(fd, cb)

    def remove_watch_file(self, handle: typing.Any) -> bool:
        """Remove a watch file. Returns ``True`` if the watch file exists, ``False`` otherwise."""
        return self.event_loop.remove_watch_file(handle)

    def call_from_thread(
        self,
        callback: Callable[_Spec, object],
        /,
        *args: _Spec.args,
        **kwargs: _Spec.kwargs,
    ) -> None:
        """Run ``callback(*args, **kwargs)`` on the thread running the event loop, soon.

        Safe to call from any thread, and from a signal handler.
        A signal handler catches the :exc:`RuntimeError`: the signal can arrive while the loop stops.
        The callback runs on the loop thread with this loop as the running loop, like an alarm callback:

        - a widget it changes is drawn on the way back to idle;
        - :exc:`ExitMainLoop` raised by it stops the loop;
        - any other exception is logged, and the loop goes on.

        Calls run in the order they were made.
        Called on the loop thread itself, it defers the callback the same way instead of running it at once.
        Calls still queued when the loop stops are dropped.
        With a screen that has no event loop support, such as the curses screen,
        a call waits for the next input or alarm, or up to :attr:`poll_interval` seconds when it is set,
        except on Windows.

        :raises TypeError: *callback* is an ``async def`` function, which this method cannot await.
        :raises RuntimeError: the loop is not running: before :meth:`start` or :meth:`run`, or after :meth:`stop`.
            Also when the loop stops while this method runs, before it takes the call, which is then dropped.
            A call the loop took does not raise, even when that call stopped the loop.
            Also while it runs on an event loop that cannot watch files,
            such as :class:`AsyncioEventLoop` on asyncio's ``ProactorEventLoop``, the default on Windows.
        """
        if inspect.iscoroutinefunction(callback):
            msg = f"call_from_thread() cannot await {callback!r}"
            raise TypeError(msg)
        if (state := self._thread_calls) is None:
            raise RuntimeError(_NOT_RUNNING)
        if state is _NoThreadCalls.UNWATCHABLE:
            raise RuntimeError(_CANNOT_WATCH)
        entry = _ThreadCall(functools.partial(callback, *args, **kwargs))
        state.calls.append(entry)
        with suppress(BlockingIOError):  # a full buffer means wake-ups are already pending
            state.writer.send(b"\0")
        if not state.active and not entry.taken:
            # The loop stopped before taking the call, so the call never runs.
            raise RuntimeError(_NOT_RUNNING)

    def _open_thread_calls(self) -> None:
        """Start accepting :meth:`call_from_thread` calls, unless a run of this loop already set them up."""
        if self._thread_calls is not None:
            return
        # A socket pair rather than a pipe: select() on Windows takes sockets only.
        reader, writer = socket.socketpair()
        try:
            reader.setblocking(False)
            writer.setblocking(False)
            state = _ThreadCalls(reader, writer)
            state.handle = self.event_loop.watch_file(reader.fileno(), functools.partial(self._run_thread_calls, state))
        except NotImplementedError:
            # asyncio's ProactorEventLoop cannot watch a socket; a screen that watches no files still runs on it.
            reader.close()
            writer.close()
            self._thread_calls = _NoThreadCalls.UNWATCHABLE
            return
        except BaseException:
            reader.close()
            writer.close()
            raise
        # Closed once nothing holds the state, so no sender is inside send(): a send() on a closed or shut down socket
        # would write into a reused descriptor number, or raise SIGPIPE where the application restored its default.
        weakref.finalize(state, reader.close)
        weakref.finalize(state, writer.close)
        self._thread_calls = state  # pylint: disable=redefined-variable-type  # the state, or why a run has none

    def _close_thread_calls(self) -> None:
        """Stop accepting :meth:`call_from_thread` calls and drop the calls still queued."""
        state = self._thread_calls
        self._thread_calls = None
        if not isinstance(state, _ThreadCalls):
            return
        try:
            state.active = False
            self.event_loop.remove_watch_file(state.handle)
        finally:
            state.calls.clear()

    def _run_thread_calls(self, state: _ThreadCalls) -> None:
        """Run up to :data:`_THREAD_CALLS_PER_PASS` calls that :meth:`call_from_thread` queued.

        Calls left in the deque get a new wake-up, so the event loop serves input and alarms before running them.
        """
        with suppress(BlockingIOError):
            state.reader.recv(PIPE_BUFFER_READ_SIZE)
        if not state.active:
            return  # dispatched after the run ended
        try:
            # The select loop goes idle, and draws, only when no descriptor is ready:
            # under a stream of calls a pass that follows a pass draws first.
            if not state.drawn:
                self.entering_idle()
            state.drawn = False
            with self._as_running():
                for _ in range(_THREAD_CALLS_PER_PASS):
                    try:
                        entry = state.calls.popleft()
                    except IndexError:
                        break
                    entry.taken = True
                    try:
                        entry.call()
                    except ExitMainLoop:
                        raise
                    except Exception:
                        self.logger.exception("Unhandled exception in callback %r called from a thread", entry.call)
                    if not state.active:
                        break  # a call stopped the loop
        finally:
            # Also after ExitMainLoop: an event loop the application runs itself may go on.
            if state.active and state.calls:
                with suppress(BlockingIOError):
                    state.writer.send(b"\0")

    def run(self) -> None:
        """Start the main loop handling input events and updating the screen.

        The loop will continue until an :exc:`ExitMainLoop` exception is raised.

        If you would prefer to manage the event loop yourself, don't use this
        method.  Instead, call :meth:`start` before starting the event loop,
        and :meth:`stop` once it's finished.

        :raises RuntimeError: the event loop refuses to run from where this is called.
            The asyncio, Tornado, Trio, Twisted and ZMQ loops refuse while they are running.
            The asyncio, Tornado and ZMQ loops also refuse while another asyncio loop is running in this thread.
            The Trio loop also refuses inside another Trio run.
            Under ``nest_asyncio``, which lets asyncio loops run nested,
            the asyncio, Tornado and ZMQ loops do not refuse.
            Nothing is started before the error.
        """
        with suppress(ExitMainLoop):
            self._run()

    def _test_run(self) -> None:
        """Doctest for :meth:`run`.

        >>> w = _refl("widget")  # _refl prints out function calls
        >>> w.render_rval = "fake canvas"  # *_rval is used for return values
        >>> scr = _refl("screen")
        >>> scr.get_input_descriptors_rval = [42]
        >>> scr.get_cols_rows_rval = (20, 10)
        >>> scr.started = True
        >>> scr._urwid_signals = {}
        >>> evl = _refl("event_loop")
        >>> evl.enter_idle_rval = 1
        >>> evl.watch_file_rval = 2
        >>> ml = MainLoop(w, [], scr, event_loop=evl)
        >>> ml.run()  # doctest:+ELLIPSIS
        event_loop._check_run()
        screen.start()
        screen.set_mouse_tracking()
        screen.unhook_event_loop(...)
        screen.hook_event_loop(...)
        event_loop.watch_file(..., functools.partial(<bound method MainLoop._run_thread_calls...>, ...))
        event_loop.enter_idle(<bound method MainLoop.entering_idle...>)
        event_loop.run()
        event_loop.remove_watch_file(2)
        event_loop.remove_enter_idle(1)
        screen.unhook_event_loop(...)
        screen.stop()
        >>> ml.draw_screen()  # doctest:+ELLIPSIS
        screen.get_cols_rows()
        widget.render((20, 10), focus=True)
        screen.draw_screen((20, 10), 'fake canvas')
        """

    def start(self) -> StoppingContext:
        """Set up the main loop, hooking into the event loop where necessary.

        Starts the :attr:`screen` if it hasn't already been started.

        If you want to control starting and stopping the event loop yourself,
        you should call this method before starting, and call `stop` once the
        loop has finished.  You may also use this method as a context manager,
        which will stop the loop automatically at the end of the block:

            with main_loop.start():
                ...

        Note that some event loop implementations don't handle exceptions
        specially if you manage the event loop yourself.  In particular, the
        Twisted and asyncio loops won't stop automatically when
        :exc:`ExitMainLoop` (or anything else) is raised.

        Once started, the loop is what :func:`get_running_loop` returns in the caller's thread and task,
        and in everything that copies their context, and it accepts :meth:`call_from_thread`.

        :raises CantUseExternalLoop: the screen does not support external event loops.
        """
        self.logger.debug(f"Starting event loop {self.event_loop.__class__.__name__!r} to manage display.")

        self.screen.start()

        if self.handle_mouse:
            self.screen.set_mouse_tracking()

        if not hasattr(self.screen, "hook_event_loop"):
            raise CantUseExternalLoop(f"Screen {self.screen!r} doesn't support external event loops")

        with suppress(NameError):
            signals.connect_signal(self.screen, INPUT_DESCRIPTORS_CHANGED, self._reset_input_descriptors)

        # watch our input descriptors
        self._reset_input_descriptors()
        self._open_thread_calls()
        self.idle_handle = self.event_loop.enter_idle(self.entering_idle)

        # the screen is redrawn automatically after input and alarms,
        # however, there can be none of those at the start,
        # so draw the initial screen here unconditionally
        self.event_loop.alarm(0, self.entering_idle)

        self._activate()
        return StoppingContext(self)

    def stop(self) -> None:
        """Clean up any hooks added to the event loop.

        Only call this if you're managing the event loop yourself, after the loop stops.

        An unfinished mouse drag ends first: each :meth:`subscribe_mouse_release` callback is called with ``None``.
        The loop stops being the running loop everywhere :meth:`start` made it one, also when a step raises.
        """
        try:
            self._end_mouse_drag()
        finally:
            try:
                self._stop_hooks()
            finally:
                self._deactivate()

    def subscribe_mouse_release(self, callback: Callable[..., object], *args: typing.Any) -> bool:
        """Call *callback* once, when the mouse drag that the press being dispatched starts ends.

        A widget subscribes from its :meth:`~urwid.Widget.mouse_event` for a press,
        and learns that the drag ended although the release went to another widget.
        It tells a release over itself from one elsewhere by whether its own ``mouse_event`` received it,
        since a release is dispatched before the callbacks are called.

        *callback* is called with *args* and the event that ends the drag:

        - the ``"mouse release"`` event tuple of the button that started the drag,
          or of :attr:`MouseButton.UNKNOWN`, which does not say which button was released;
        - the next press of that button, when the terminal did not report the release,
          before that press is dispatched;
        - ``None``, when the loop stops, by :meth:`stop` or at the end of :meth:`run`,
          and on entry to :meth:`paused`.

        A press or a release of another button, such as a wheel step or a click of a second button, does not end it.
        Events that *input_filter* drops do not end a drag.
        A bound method is held through a weak reference, so a widget removed during a drag is not kept alive.
        A bound method of an object that cannot be weakly referenced, and any other callable, is held strongly
        until the drag ends.

        :returns: ``True`` if the callback was subscribed,
            ``False`` if this loop is not dispatching a ``"mouse press"`` in the calling thread,
            since that is the one event that starts a drag.
        """
        if self._dispatched_press is None:
            return False
        thread, button = self._dispatched_press
        if thread is not threading.current_thread():
            return False
        weak_callback: weakref.WeakMethod[Callable[..., object]] | None = None
        if inspect.ismethod(callback):
            with suppress(TypeError):  # the object takes no weak reference
                weak_callback = weakref.WeakMethod(callback)
        self._mouse_release_subscriptions.append((weak_callback or (lambda: callback), args, button))
        return True

    def _end_mouse_drag(self) -> None:
        """End the unfinished drag as the loop stops or hands the terminal over.

        Each :meth:`subscribe_mouse_release` callback is called with ``None``, also when one before it raises.
        The first exception a callback raised is raised once all are called, and each later one is logged.
        A handler that stops or pauses the loop while a press is dispatched leaves nothing to end later:
        a later handler of that press can no longer subscribe.
        """
        self._dispatched_press = None
        self._drag_ends += 1
        pending = self._mouse_release_subscriptions
        self._mouse_release_subscriptions = []
        first_error: BaseException | None = None
        for get_callback, args, _button in pending:
            try:
                if (callback := get_callback()) is not None:
                    callback(*args, None)
            except BaseException as exc:  # every subscriber has to learn that its drag ended
                if first_error is None:
                    first_error = exc
                else:
                    self.logger.exception("A mouse release callback raised after an earlier one")
        if first_error is not None:
            raise first_error

    def _call_mouse_release_subscriptions(
        self,
        subscriptions: list[_MouseReleaseSubscription],
        key: tuple[str, int, int, int] | None,
    ) -> None:
        """Call each of *subscriptions* whose callback is still alive with its arguments and *key*.

        When a callback raises, the ones after it are subscribed again, so the next drag end or :meth:`stop` calls
        them.
        """
        for index, (get_callback, args, _button) in enumerate(subscriptions):
            try:
                if (callback := get_callback()) is not None:
                    callback(*args, key)
            except BaseException:
                self._mouse_release_subscriptions[:0] = subscriptions[index + 1 :]
                raise

    @contextmanager
    def _ending_mouse_drag(
        self,
        key: str | tuple[str, int, int, int] | tuple[Literal["cursor position"], int, int],
    ) -> Generator[None]:
        """Call the mouse release subscriptions that *key* ends, around its dispatch in the block.

        A press ends the drags its button started, before the block, since their release was lost.
        A release ends them after the block, and a release of :attr:`MouseButton.UNKNOWN` ends every drag.
        The block may subscribe again only for a press, and only those subscriptions wait for the next drag end.
        When the block raises, the subscriptions a release would call stay subscribed.
        """
        press = release = False
        button: int = MouseButton.UNKNOWN
        mouse_key: tuple[str, int, int, int] | None = None
        if is_mouse_event(key):
            event, button, _col, _row = mouse_key = typing.cast("tuple[str, int, int, int]", key)
            press = event.endswith("mouse press")
            release = event.endswith("mouse release")
        pending: list[_MouseReleaseSubscription] = []
        if press or release:
            ends_all = release and button == MouseButton.UNKNOWN
            waiting: list[_MouseReleaseSubscription] = []
            for subscription in self._mouse_release_subscriptions:
                (pending if ends_all or subscription[2] == button else waiting).append(subscription)
            self._mouse_release_subscriptions = waiting
        if press:
            self._call_mouse_release_subscriptions(pending, mouse_key)
        dispatched_press, drag_ends = self._dispatched_press, self._drag_ends
        self._dispatched_press = (threading.current_thread(), button) if press else None
        try:
            yield
        except BaseException:
            if release:
                self._mouse_release_subscriptions[:0] = pending
            raise
        finally:
            # a stop or a pause inside the block ended the drags of the dispatch around it too
            self._dispatched_press = dispatched_press if self._drag_ends == drag_ends else None
        if release:
            self._call_mouse_release_subscriptions(pending, mouse_key)

    def _stop_hooks(self) -> None:
        """Remove the hooks :meth:`start` added to the event loop and stop the screen."""
        try:
            self._close_thread_calls()
        finally:
            self._remove_resize_alarm()
            self.event_loop.remove_enter_idle(self.idle_handle)
            self.idle_handle = None
            signals.disconnect_signal(self.screen, INPUT_DESCRIPTORS_CHANGED, self._reset_input_descriptors)
            typing.cast("_ExternalLoopScreen", self.screen).unhook_event_loop(self.event_loop)

            self.screen.stop()

    @contextmanager
    def paused(self) -> Generator[None]:
        """Hand the terminal to another program for the duration of the block.

        The :attr:`screen` is stopped on entry, which gives the terminal back its normal mode and buffer
        and stops reading its input, and is started again on exit, also when the block raises.
        On exit the mouse tracking is restored when :attr:`handle_mouse` is set,
        the screen is cleared and the screen size is read again, so the next draw repaints all of it
        at the terminal's current size.
        A size that changed during the block is reported to :meth:`resized`, like a resize,
        when the size was known before the block.
        A screen that is not started is left alone on both sides of the block.
        An unfinished mouse drag ends on entry, since its release goes to the other program:
        each :meth:`subscribe_mouse_release` callback is called with ``None``.
        The screen is restarted the way :meth:`start` starts it:
        an application that started its screen with ``alternate_buffer=False`` comes back in the alternate buffer.

        Run an editor on a file:

        >>> editor = shlex.split(os.environ.get("EDITOR", "")) or ["vi"]  # doctest: +SKIP
        >>> with loop.paused():  # doctest: +SKIP
        ...     subprocess.run([*editor, path], check=False)

        The block runs in the event loop's thread and holds it until the block ends,
        so no input, alarm or watched file is handled meanwhile: the terminal belongs to the other program.

        .. important::
            Call it only from the thread running the event loop, like every other widget and screen change.

        .. warning::
            Do not use it with the web display, :class:`urwid.display.web.Screen`, which has no terminal to hand over:
            stopping it ends the browser session, and starting it again reads a new client request from standard input.
        """
        self._end_mouse_drag()
        was_started = self.screen.started
        size_before = self.screen_size
        if was_started:
            self.screen.stop()
        try:
            yield
        finally:
            if was_started:
                self.screen.start()
                if self.handle_mouse:
                    self.screen.set_mouse_tracking()
                self.screen.clear()
                self.screen_size = None
                self._report_size_change_after_pause(size_before)

    def _report_size_change_after_pause(self, size_before: tuple[int, int] | None) -> None:
        """Report the screen size to :meth:`resized` when it differs from *size_before*, the size before a pause.

        A stopped screen reports no resize, so the size is compared here instead.
        Nothing is read when nothing takes the report or no size was known before the pause:
        the next draw then reads the size.
        """
        if size_before is None or (self._resized is None and type(self).resized is MainLoop.resized):
            return
        self.screen_size = self.screen.get_cols_rows()
        self._size_read_after_resize = True
        if self.screen_size != size_before:
            self._schedule_resize_report()

    def _activate(self) -> None:
        """Make this loop the running loop of the current context until :meth:`_deactivate`."""
        self._activation = _Activation(self, running=True, previous=self._activation)
        _running.set((*(entry for entry in _running.get() if entry.loop is not None), self._activation))

    def _deactivate(self) -> None:
        """End the entry of the latest :meth:`_activate` in every context holding it.

        Nothing happens when there is no such entry.
        """
        if (activation := self._activation) is None:
            return
        self._activation = activation.previous
        activation.loop = activation.previous = None
        if activation in (entries := _running.get()):
            _running.set(tuple(entry for entry in entries if entry.loop is not None))

    @contextmanager
    def _as_running(self, *, explicit: bool = False) -> Generator[None]:
        """Make this loop the running loop of the current context for the duration of the block.

        A loop callback (*explicit* false) pushes a mask under the start entry,
        so a callback that runs after :meth:`stop`, or goes on after it, sees no running loop.
        An explicit call pushes the start entry,
        or a temporary entry when the loop is not started, so a render or input fed by hand finds the loop.
        It pushes nothing when the loop stopped during a callback of its own that is still running.
        """
        entries = tuple(entry for entry in _running.get() if entry.loop is not None)
        activation = self._activation
        ended: _Activation | None = None  # the entry this block creates, ended on exit
        if not explicit:
            ended = _Activation(self, running=False)
            entries = (*entries, ended)
        elif activation is None and not (entries and entries[-1].loop is self and not entries[-1].running):
            activation = ended = _Activation(self, running=True)
        if activation is not None:
            entries = (*entries, activation)
        token = _running.set(entries)
        try:
            yield
        finally:
            if ended is not None:
                ended.loop = None
            # A suspended async callback closed by the garbage collector ends here in another context,
            # whose value this block never set and must not change.
            with suppress(ValueError):
                _running.reset(token)

    def _reset_input_descriptors(self) -> None:
        screen = typing.cast("_ExternalLoopScreen", self.screen)
        screen.unhook_event_loop(self.event_loop)
        screen.hook_event_loop(self.event_loop, self._update)

    def _run(self) -> None:
        # start() changes the screen and the hooks of a run that is already in progress,
        # so a run the event loop refuses is refused before it.
        self.event_loop._check_run()  # pylint: disable=protected-access  # cooperating class
        try:
            self.start()
        except CantUseExternalLoop:
            self._activate()
            try:
                self._open_thread_calls()
                self._run_screen_event_loop()
                return
            finally:
                try:
                    self._end_mouse_drag()
                finally:
                    try:
                        self._close_thread_calls()
                    finally:
                        self._remove_resize_alarm()
                        self._deactivate()
                        self.screen.stop()
        except BaseException:
            # start() may have failed after starting the screen or hooking the event loop.
            # It raised before making the loop the running one, so an enclosing run stays the running one.
            self._stop_hooks()
            raise

        try:
            self.event_loop.run()
        finally:
            self.stop()

    def _update(self, keys: list[str | tuple[str, int, int, int]], raw: list[int]) -> None:
        """Filter *keys* and pass them to :meth:`process_input`, resetting :attr:`screen_size` on a window resize.

        >>> w = _refl("widget")
        >>> w.selectable_rval = True
        >>> w.mouse_event_rval = True
        >>> scr = _refl("screen")
        >>> scr.get_cols_rows_rval = (15, 5)
        >>> evl = _refl("event_loop")
        >>> ml = MainLoop(w, [], scr, event_loop=evl)
        >>> ml._input_timeout = "old timeout"
        >>> ml._update(["y"], [121])  # doctest:+ELLIPSIS
        screen.get_cols_rows()
        widget.selectable()
        widget.keypress((15, 5), 'y')
        >>> ml._update([("mouse press", 1, 5, 4)], [])
        widget.mouse_event((15, 5), 'mouse press', 1, 5, 4, focus=True)
        >>> ml._update([], [])
        """
        with self._as_running():
            if keys := self.input_filter(keys, raw):
                self.process_input(keys)
                # one read of the screen size per resize, as a screen that scripts its sizes expects
                if "window resize" in keys and not self._size_read_after_resize:
                    self.screen_size = None
                self._size_read_after_resize = False

    def _run_screen_event_loop(self) -> None:
        """Run the screen event loop, used when the screen does not support using external event loops.

        The alarms and watched files stored in the SelectEventLoop in :attr:`event_loop` are handled by this method.
        Watched files are checked after each input and each expired alarm.
        With :attr:`poll_interval` set, the wait for input is also cut into polls of that length, except on Windows,
        where the curses screen cannot stop waiting before a key arrives.
        """
        # pylint: disable=protected-access  # special case for alarms and watched files handling
        self.logger.debug(f"Starting screen {self.screen!r} event loop")

        screen = typing.cast("_ExternalLoopScreen", self.screen)
        event_loop = typing.cast("_EventLoopWithAlarmsStore", self.event_loop)

        # The alarms stay in the heap until they run, so a callback can add an earlier alarm or remove a pending one.
        alarms = event_loop._alarms
        watch_files = event_loop._watch_files

        while True:
            self.draw_screen()

            keys: list[str | tuple[str, int, int, int]] = []
            raw: list[int] = []
            while not keys:
                timeout = max(0.0, alarms[0][0] - time.monotonic()) if alarms else None
                if watch_files and (poll := self._poll_interval) is not None and not IS_WINDOWS:
                    timeout = poll if timeout is None else min(timeout, poll)
                screen.set_input_timeouts(timeout)
                keys, raw = screen.get_input(True)

                watch_ran = False
                if watch_files:
                    with _selectors.read_selector(watch_files.items()) as selector:
                        ready = selector.select(0)
                    for record, _events in ready:
                        # An earlier callback in this pass may have removed or replaced the watch and closed its fd.
                        callback = watch_files.get(typing.cast("int", record.fileobj))
                        if callback is not None and callback is record.data:
                            callback()
                            watch_ran = True
                if not keys and (watch_ran or (alarms and alarms[0][0] <= time.monotonic())):
                    break

            if keys := self.input_filter(keys, raw):
                self.process_input(keys)

            while alarms and alarms[0][0] <= time.monotonic():
                _tm, _tie_break, callback = heapq.heappop(alarms)
                callback()

            # one read of the screen size per resize, as a screen that scripts its sizes expects
            if "window resize" in keys and not self._size_read_after_resize:
                self.screen_size = None
            self._size_read_after_resize = False

    def _test_run_screen_event_loop(self) -> None:
        """Doctest for :meth:`_run_screen_event_loop`.

        >>> w = _refl("widget")
        >>> scr = _refl("screen")
        >>> scr.get_cols_rows_rval = (10, 5)
        >>> scr.get_input_rval = [], []
        >>> ml = MainLoop(w, screen=scr)
        >>> def stop_now(loop, data):
        ...     raise ExitMainLoop
        >>> handle = ml.set_alarm_in(0, stop_now)
        >>> try:
        ...     ml._run_screen_event_loop()
        ... except ExitMainLoop:
        ...     pass
        screen.get_cols_rows()
        widget.render((10, 5), focus=True)
        screen.draw_screen((10, 5), None)
        screen.set_input_timeouts(0.0)
        screen.get_input(True)
        """

    def process_input(
        self,
        keys: Iterable[str | tuple[str, int, int, int] | tuple[Literal["cursor position"], int, int]],
    ) -> bool:
        """Pass keyboard input and mouse events to :attr:`widget`.

        This method is called automatically from the :meth:`run` method when
        there is input, but may also be called to simulate input from the user.

        *keys* is a list of input returned from :attr:`screen`'s get_input() method or its event loop hook.
        The input after a ``"window resize"`` is handled at the screen size read after it.
        The widgets handle it with this loop as the running loop, also when the loop is not started.
        A cursor position report is skipped, since no widget handles it.
        A mouse event that ends a drag calls the :meth:`subscribe_mouse_release` callbacks around its dispatch.
        An application that queries the cursor position takes the report in its *input_filter*.

        :returns: ``True`` if any key was handled by a widget or the :meth:`unhandled_input` method.
        :raises TypeError: an item of *keys* is neither a key name, a mouse event tuple nor a cursor position report.
        """
        with self._as_running(explicit=True):
            self.logger.debug(f"Processing input: keys={keys!r}")
            if not self.screen_size:
                self.screen_size = self.screen.get_cols_rows()

            something_handled = False

            for key in keys:
                if key == "window resize":
                    # the keys after it in the same batch arrived at the new size
                    self.screen_size = None
                    self._size_read_after_resize = False
                    if self._resized is not None or type(self).resized is not MainLoop.resized:
                        self._schedule_resize_report()
                    continue

                # a handler of an earlier key may have paused the loop, which drops the screen size
                if not self.screen_size:
                    self.screen_size = self.screen.get_cols_rows()
                    self._size_read_after_resize = True

                with self._ending_mouse_drag(key):
                    if isinstance(key, str):
                        if self._topmost_widget.selectable():
                            if handled_key := self._topmost_widget.keypress(self.screen_size, key):
                                key = handled_key  # noqa: PLW2901

                            else:
                                something_handled = True
                                continue

                    # is_mouse_event() checks the type and the length too, but mypy narrows *key* only by these checks
                    elif isinstance(key, tuple) and len(key) == 4 and is_mouse_event(key):
                        event, button, col, row = key
                        if hasattr(self._topmost_widget, "mouse_event") and self._topmost_widget.mouse_event(
                            self.screen_size,
                            event,
                            button,
                            col,
                            row,
                            focus=True,
                        ):
                            something_handled = True
                            continue

                    elif isinstance(key, tuple) and len(key) == 3 and key[0] == "cursor position":
                        self.logger.debug(f"Skipped a cursor position report no input filter took: {key!r}")
                        continue

                    else:
                        raise TypeError(
                            f"{key!r} is neither a key name, a mouse event tuple nor a cursor position report"
                        )

                    if key:
                        if command_map[key] == Command.REDRAW_SCREEN:  # type: ignore[index]  # not `str` is mouse event
                            self.screen.clear()
                            something_handled = True
                        else:
                            something_handled |= bool(self.unhandled_input(key))
                    else:
                        something_handled = True

            return something_handled

    def _test_process_input(self) -> None:
        """Doctest for :meth:`process_input`.

        >>> w = _refl("widget")
        >>> w.selectable_rval = True
        >>> scr = _refl("screen")
        >>> scr.get_cols_rows_rval = (10, 5)
        >>> ml = MainLoop(w, [], scr)
        >>> ml.process_input(["enter", ("mouse drag", 1, 14, 20)])
        screen.get_cols_rows()
        widget.selectable()
        widget.keypress((10, 5), 'enter')
        widget.mouse_event((10, 5), 'mouse drag', 1, 14, 20, focus=True)
        True
        """

    def input_filter(
        self,
        keys: list[str | tuple[str, int, int, int]],
        raw: list[int],
    ) -> list[str | tuple[str, int, int, int]]:
        """Pass each of the input events and raw keystroke values through *input_filter*.

        These values are passed to the *input_filter* function passed to the constructor. That function must
        return a list of keys to be passed to the widgets to handle. If no *input_filter* was defined this
        implementation will return all the input events.
        """
        if self._input_filter:
            return self._input_filter(keys, raw)
        return keys

    def unhandled_input(self, data: str | tuple[str, int, int, int]) -> bool | None:
        """Call the *unhandled_input* function passed to the constructor with any input not handled by the widgets.

        If no *unhandled_input* was defined then the input will be ignored.

        *input* is the keyboard or mouse input.

        The *unhandled_input* function should return ``True`` if it handled
        the input.
        """
        if self._unhandled_input:
            return self._unhandled_input(data)
        return False

    def resized(self, size: tuple[int, int]) -> None:
        """Call the *resized* function passed to the constructor.

        A ``"window resize"`` never reaches :meth:`unhandled_input`, so an application that lays itself out
        by the screen size, such as one choosing its columns by the width, does it here.
        It reports changes only: the application lays itself out for the size it starts at by itself.
        A subclass may override this method instead of passing *resized*.

        It is called *resize_delay* seconds after the last resize of a series, once, with the size read then.
        A size that changed while :meth:`paused` held the terminal is reported the same way,
        when the size was known before it.
        The widgets meanwhile render at every new size, so the screen stays correct while it changes.

        It runs on the thread running the event loop, like an alarm callback:

        - a widget it changes is drawn on the way back to idle;
        - :exc:`ExitMainLoop` raised by it stops the loop;
        - any other exception is logged, and the loop goes on.

        The loop handles no input while it runs, so slow work goes to another thread,
        which hands its result back with :meth:`call_from_thread`.
        A report still pending when the loop stops is dropped.

        :param size: ``(cols, rows)`` of the screen
        """
        if self._resized is not None:
            self._resized(size)

    def _report_resize(self, _user_data: None) -> None:
        """Call :meth:`resized` with the screen size, reading it unless it was read after the resize."""
        self._resize_alarm = None
        if self._activation is None:
            # Scheduled after stop(), by a resize later in the batch whose handler stopped the loop,
            # on an event loop the application keeps running.
            return
        if not self.screen_size:
            self.screen_size = self.screen.get_cols_rows()
            # the screen event loop then keeps it for the next draw, as a screen that scripts its sizes expects
            self._size_read_after_resize = True
        self.resized(self.screen_size)

    def _schedule_resize_report(self) -> None:
        """Report the screen size *resize_delay* seconds from now, replacing a pending report."""
        # One report once the resizes stop: a report per resize holds up the input during a drag.
        self._remove_resize_alarm()
        self._resize_alarm = self.set_alarm_in(self._resize_delay, MainLoop._report_resize)

    def _remove_resize_alarm(self) -> None:
        """Remove the pending alarm that calls :meth:`resized`, if any."""
        if (handle := self._resize_alarm) is not None:
            self._resize_alarm = None
            self.event_loop.remove_alarm(handle)

    def entering_idle(self) -> None:
        """Call :meth:`draw_screen` to update the screen when anything has changed.

        This method is called whenever the event loop is about to enter the idle state.
        """
        with self._as_running():
            if self.screen.started:
                self.draw_screen()
            else:
                self.logger.debug(f"No redrawing screen: {self.screen!r} is not started.")

    def draw_screen(self) -> None:
        """Render the widgets and paint the screen.

        This method is called automatically from :meth:`entering_idle`, which runs whenever the
        event loop is about to go idle -- including after handling input
        and after an alarm callback fires. So screen updates made from
        input handlers or alarm callbacks are redrawn automatically.

        If you modify the widgets displayed from a callback that does not go through the event loop's idle handling,
        you will need to call this method yourself to repaint the screen.

        .. important::
            Call it only from the thread running the event loop, like every other widget and screen change.
            Another thread hands the work over with :meth:`call_from_thread` instead.

        The widgets render with this loop as the running loop, also when the loop is not started.
        """
        with self._as_running(explicit=True):
            if isinstance(thread_calls := self._thread_calls, _ThreadCalls):
                thread_calls.drawn = True
            if not self.screen_size:
                self.screen_size = self.screen.get_cols_rows()
                self.logger.debug(f"Screen size recalculated: {self.screen_size!r}")

            canvas = self._topmost_widget.render(self.screen_size, focus=True)
            self.screen.draw_screen(self.screen_size, canvas)


def _refl(name: str, rval: _T | None = None, loop_exit: bool = False) -> Callable[..., _T | typing.Any]:
    """Build a reflection helper used to test the main loop classes.

    >>> scr = _refl("screen")
    >>> scr.function("argument")
    screen.function('argument')
    >>> scr.callme(when="now")
    screen.callme(when='now')
    >>> scr.want_something_rval = 42
    >>> x = scr.want_something()
    screen.want_something()
    >>> x
    42

    """

    class Reflect:
        """Callable stand-in that records its calls and returns a fixed value."""

        def __init__(self, name: str, rval: typing.Any = None) -> None:
            self._name = name
            self._rval = rval

        def __call__(self, *argl: typing.Any, **argd: typing.Any) -> typing.Any:
            """
            Record the call and return the configured return value.

            :raises ExitMainLoop: this call was set up to leave the main loop.
            """
            args = ", ".join([repr(a) for a in argl])
            if args and argd:
                args = f"{args}, "
            args += ", ".join([f"{k}={v!r}" for k, v in argd.items()])
            print(f"{self._name}({args})")
            if loop_exit:
                raise ExitMainLoop
            return self._rval

        def __getattr__(self, attr: str) -> Reflect:  # pylint: disable=undefined-variable
            """
            Return a nested :class:`Reflect` that records access to *attr*.

            :raises AttributeError: *attr* names a return-value slot rather than a call.
            """
            if attr.endswith("_rval"):
                raise AttributeError
            # print(self._name+"."+attr)
            if hasattr(self, f"{attr}_rval"):
                return Reflect(f"{self._name}.{attr}", getattr(self, f"{attr}_rval"))
            return Reflect(f"{self._name}.{attr}")

    return Reflect(name)


def _test() -> None:
    import doctest

    doctest.testmod()


if __name__ == "__main__":
    _test()
