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


"""The running-loop registry, the thread-call records and the helpers shared by the layers of MainLoop."""

from __future__ import annotations

import contextvars
import enum
import inspect
import sys
import threading
import typing
import weakref
from collections import deque
from contextlib import suppress

from ..abstract_loop import ExitMainLoop

if typing.TYPE_CHECKING:
    import concurrent.futures
    import socket
    from collections.abc import Callable

    from ._main_loop import MainLoop

    _T = typing.TypeVar("_T")


IS_WINDOWS = sys.platform == "win32"
PIPE_BUFFER_READ_SIZE = 4096  # can expect this much on Linux, so try for that
# Calls run by one pass of MainLoop.call_from_thread() work; the event loop serves input and alarms between passes.
_THREAD_CALLS_PER_PASS: typing.Final = 64
_NOT_RUNNING: typing.Final = "the urwid MainLoop is not running"
_CANNOT_WATCH: typing.Final = "the event loop of this urwid MainLoop cannot watch files, which call_from_thread() needs"
# Shortest MainLoop.poll_interval: the curses screen waits in tenths of a second, and rounds less to no wait at all.
_MIN_POLL_INTERVAL: typing.Final = 0.1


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
    """One call queued by :meth:`MainLoop.call_from_thread` or :meth:`MainLoop.submit_from_thread`."""

    __slots__ = ("__weakref__", "call", "future", "taken")

    def __init__(
        self,
        call: Callable[[], object],
        *,
        future: concurrent.futures.Future[typing.Any] | None = None,
    ) -> None:
        self.call: typing.Final = call
        self.future: typing.Final = future  # the future submit_from_thread() returned, cancelled if the call is dropped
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

    __slots__ = ("__weakref__", "active", "calls", "draw_requested", "drawn", "handle", "reader", "writer")

    def __init__(self, reader: socket.socket, writer: socket.socket) -> None:
        # append() and popleft() of a deque are atomic, so neither a thread nor a signal handler takes a lock.
        self.calls: deque[_ThreadCall] = deque()
        self.reader: typing.Final = reader  # watched by the event loop; one byte is sent per wake-up
        self.writer: typing.Final = writer
        self.handle: typing.Any = None  # the event loop's watch of reader
        self.active = True  # False once the run ended: a pass in progress stops after its current call
        self.drawn = True  # the screen was drawn since the last pass
        # a MainLoop.request_redraw() wake-up is pending, so a further request sends none
        self.draw_requested = False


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


def _hold_callback(callback: Callable[..., object]) -> Callable[[], Callable[..., object] | None]:
    """Return a getter of *callback* that holds a bound method through a weak reference.

    A bound method of an object that cannot be weakly referenced, and any other callable, is held strongly.
    The getter returns None once the method's object is gone.
    """
    if inspect.ismethod(callback):
        with suppress(TypeError):  # the object takes no weak reference
            return weakref.WeakMethod(callback)
    return lambda: callback


class CantUseExternalLoop(Exception):
    """Raised when an event loop given to :class:`MainLoop` cannot be reused as an external loop."""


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
