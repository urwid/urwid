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


"""Calls from other threads into a running :class:`MainLoop`, and the poll interval."""

from __future__ import annotations

import functools
import inspect
import math
import socket
import typing
import weakref
from contextlib import suppress

from ..abstract_loop import ExitMainLoop
from ._alarms import _MainLoopAlarms
from ._common import (
    _CANNOT_WATCH,
    _MIN_POLL_INTERVAL,
    _NOT_RUNNING,
    _THREAD_CALLS_PER_PASS,
    PIPE_BUFFER_READ_SIZE,
    _NoThreadCalls,
    _ThreadCall,
    _ThreadCalls,
)

if typing.TYPE_CHECKING:
    from collections.abc import Callable
    from typing import ParamSpec

    _Spec = ParamSpec("_Spec")


class _MainLoopThreads(_MainLoopAlarms):
    """Calls from other threads into a running :class:`MainLoop`, and the poll interval."""

    __slots__ = ()

    _poll_interval: float | None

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

    def request_redraw(self) -> None:
        """Ask the running loop to draw the screen once, soon.

        The loop draws on its way back to idle only after its own callbacks.
        Call this after changing widgets from code the loop does not call itself,
        such as a callback given to asyncio directly or a coroutine that resumed after an ``await``.
        The call is safe from any thread and from a signal handler.
        The widgets themselves are still changed only on the thread running the event loop.
        Requests made before the loop takes the first of them usually share one draw.
        Before the loop starts and after it stopped, a request does nothing,
        because :meth:`start` draws the whole screen.
        With a screen that has no event loop support, such as the curses screen,
        the draw waits like a :meth:`call_from_thread` call.

        :raises RuntimeError: the loop runs on an event loop that cannot watch files,
            such as :class:`AsyncioEventLoop` on asyncio's ``ProactorEventLoop``, the default on Windows.
        """
        if (state := self._thread_calls) is None:
            return
        if state is _NoThreadCalls.UNWATCHABLE:
            raise RuntimeError(_CANNOT_WATCH)
        if state.draw_requested:
            return
        state.draw_requested = True
        with suppress(BlockingIOError):  # a full buffer means wake-ups are already pending
            state.writer.send(b"\0")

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
        # After the read: a request made from here on sends a wake-up the read did not take, and so gets its own pass.
        # A request made before it is drawn on the way back to idle from this pass.
        state.draw_requested = False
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
