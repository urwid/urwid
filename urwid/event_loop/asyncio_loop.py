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

"""Asyncio based urwid EventLoop implementation."""

from __future__ import annotations

import asyncio
import functools
import inspect
import logging
import threading
import typing
import weakref

from ._asyncio_tasks import run_and_raise, take_failure
from .abstract_loop import EventLoop, ExitMainLoop

if typing.TYPE_CHECKING:
    from collections.abc import Callable
    from concurrent.futures import Executor
    from typing import ParamSpec

    _Spec = ParamSpec("_Spec")
    _T = typing.TypeVar("_T")

__all__ = ("AsyncioEventLoop",)


class AsyncioEventLoop(EventLoop):
    """
    Event loop based on the standard library ``asyncio`` module.

    .. note::
        A change to widgets made outside the callbacks urwid registered (input, alarms, watched files,
        :meth:`MainLoop.call_from_thread`), for example from an :class:`asyncio.Task`, is not drawn by itself.
        Call :meth:`MainLoop.request_redraw` after such a change.

    .. note::
        :meth:`alarm`, :meth:`watch_file` and :meth:`enter_idle` accept an ``async def``
        callback in addition to a plain callable. A coroutine function is scheduled as
        an ``asyncio.Task`` instead of being called directly.
    """

    def __init__(self, *, loop: asyncio.AbstractEventLoop | None = None, **kwargs: typing.Any) -> None:
        """Wrap `loop`, or the running asyncio event loop when none is given.

        Without either, a new ``SelectorEventLoop`` is created in an ``asyncio.Runner`` owned by this instance.
        """
        super().__init__()
        self.logger = logging.getLogger(__name__).getChild(self.__class__.__name__)

        self._runner: asyncio.Runner | None = None
        # the thread that ran the loop last, or built it: Runner.close() runs the loop there, and only there
        self._thread = weakref.ref(threading.current_thread())

        if loop:
            self._loop: asyncio.AbstractEventLoop = loop
        else:
            try:
                self._loop = asyncio.get_running_loop()
            except RuntimeError:
                runner = asyncio.Runner(loop_factory=asyncio.SelectorEventLoop)
                self._loop = runner.get_loop()
                # Kept only once the loop exists: __del__ reads the loop of every runner it holds.
                self._runner = runner

        self._exc: BaseException | None = None
        # Runs in progress, nested ones included: outside a run, a callback's failure is the loop owner's.
        self._runs = 0

        self._idle_asyncio_handle: asyncio.TimerHandle | None = None
        self._idle_handle: int = 0
        self._idle_callbacks: dict[int, Callable[[], typing.Any]] = {}
        self._background_tasks: set[asyncio.Task[typing.Any]] = set()
        self._pending_alarms: weakref.WeakSet[asyncio.TimerHandle] = weakref.WeakSet()

    def __del__(self) -> None:
        """Close the runner created for a loop that was neither given nor running.

        ``Runner.close()`` runs the owned loop to cancel its tasks and waits for its executor's jobs.
        It does so only in the thread that ran the loop last, with no other asyncio loop running there.
        Elsewhere, such as in a cycle collection on another thread, only the owned loop is closed, without waiting.
        Its pending tasks are then not cancelled, and asyncio logs them as destroyed while pending,
        and its async generators are not finalized.
        :meth:`close` does the full cleanup on the thread an application calls it on.
        """
        # In a reference cycle the loop's own finalizer can run first and close the loop already.
        if self._runner is None or self._loop.is_closed():
            return
        if self._thread() is threading.current_thread():
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                # Runner.close() reports the failures of the tasks it cancels; the done callbacks leave them to it.
                self._background_tasks.clear()
                self._runner.close()
                return
        self._loop.close()

    def close(self) -> None:
        """Close the asyncio loop this instance created, on the calling thread.

        ``Runner.close()`` cancels its pending tasks and runs them until they finish,
        finalizes its async generators and waits for the jobs of its default executor.
        The finalizer does that only on the thread that ran the loop last.
        A loop that was passed in, or found running, is left to its owner.
        A second call does nothing.

        :raises RuntimeError: the loop is running, or another asyncio loop is running in this thread.
        """
        if self._runner is None or self._loop.is_closed():
            return
        if self._loop.is_running():
            # Also inside a nested run, which _check_run() lets through.
            msg = "Cannot close a running event loop"
            raise RuntimeError(msg)
        self._check_run()
        # Runner.close() reports the failures of the tasks it cancels; the done callbacks leave them to it.
        self._background_tasks.clear()
        self._runner.close()

    def _also_call_idle(self, callback: Callable[_Spec, _T]) -> Callable[_Spec, _T | None]:
        """Wrap the callback to also call _entering_idle."""

        @functools.wraps(callback)
        def wrapper(*args: _Spec.args, **kwargs: _Spec.kwargs) -> _T | None:
            if not self._idle_asyncio_handle:
                self._idle_asyncio_handle = self._loop.call_later(0, self._entering_idle)
            return self._run_callback(callback, *args, **kwargs)

        return wrapper

    def _run_callback(self, callback: Callable[_Spec, _T], *args: _Spec.args, **kwargs: _Spec.kwargs) -> _T | None:
        """Call callback, scheduling it as a task instead if it is a coroutine function.

        :param callback: function or coroutine function to call
        :param args: positional arguments to pass to callback
        :param kwargs: keyword arguments to pass to callback
        :returns: callback return value, or None if it was scheduled as a background task
        """
        if inspect.iscoroutinefunction(callback):
            task = self._loop.create_task(callback(*args, **kwargs))
            self._background_tasks.add(task)
            task.add_done_callback(self._background_task_done)
            return None
        return callback(*args, **kwargs)

    def _background_task_done(self, task: asyncio.Task[typing.Any]) -> None:
        """Report a background task's exception directly rather than relying on GC.

        A background task's exception would otherwise only surface through asyncio's
        "Task exception was never retrieved" mechanism,
        which CPython triggers from ``Task.__del__`` as soon as the task is refcounted to zero.
        PyPy uses a tracing garbage collector instead,
        so that finalizer runs at an unpredictable time (if at all before the process exits),
        leaving :meth:`run` blocked forever on an exception that already happened,
        including a plain :exc:`ExitMainLoop`.

        A task no longer in :attr:`_background_tasks` was handled when the run ended, while this callback was queued.
        A task that fails after the run ended neither stops the loop nor fails the next run:
        its failure goes to the loop's exception handler, as any other task's does.
        """
        if (exc := take_failure(self._background_tasks, task)) is None:
            return
        if self._runs:
            self._exception_handler(self._loop, {"exception": exc})
        elif not isinstance(exc, ExitMainLoop):
            self._loop.call_exception_handler(
                {
                    "message": "an exception in an urwid callback after the run of its event loop ended",
                    "exception": exc,
                    "task": task,
                }
            )

    def _entering_idle(self) -> None:
        """Call all the registered idle callbacks."""
        try:
            # A callback may add or remove idle callbacks.
            for callback in list(self._idle_callbacks.values()):
                self._run_callback(callback)
        finally:
            self._idle_asyncio_handle = None

    def run_in_executor(
        self,
        executor: Executor | None,
        func: Callable[_Spec, _T],
        *args: _Spec.args,
        **kwargs: _Spec.kwargs,
    ) -> asyncio.Future[_T]:
        """Run callable in executor.

        :param executor: Executor to use for running the function. Default asyncio executor is used if None.
        :param func: function to call
        :param args: arguments to function (positional only)
        :param kwargs: keyword arguments to function (keyword only)
        :returns: future object for the function call outcome.
        """
        return self._loop.run_in_executor(executor, functools.partial(func, *args, **kwargs))

    def alarm(self, seconds: float, callback: Callable[[], typing.Any]) -> asyncio.TimerHandle:
        """Call callback() a given time from now.

        No parameters are passed to callback. Returns a handle that may be passed to remove_alarm().

        :param seconds: time in seconds to wait before calling callback
        :param callback: function to call from event loop
        """
        call_idle = self._also_call_idle(callback)

        def fire() -> None:
            # The loop holds the running handle alive; keep only a weak reference here.
            fired_handle = typing.cast("asyncio.TimerHandle", handle_ref())
            self._pending_alarms.discard(fired_handle)
            call_idle()

        handle = self._loop.call_later(seconds, fire)
        handle_ref = weakref.ref(handle)
        self._pending_alarms.add(handle)
        return handle

    def remove_alarm(self, handle: asyncio.TimerHandle) -> bool:
        """
        Remove an alarm.

        :returns: True if the alarm was still pending, False if it has fired, was removed already,
            or was cancelled directly with handle.cancel().
        """
        existed = handle in self._pending_alarms and not handle.cancelled()
        self._pending_alarms.discard(handle)
        handle.cancel()
        return existed

    def watch_file(self, fd: int, callback: Callable[[], typing.Any]) -> int:
        """Call callback() when fd has some data to read.

        No parameters are passed to callback. Returns a handle that may be passed to remove_watch_file().

        :param fd: file descriptor to watch for input
        :param callback: function to call when input is available
        """
        self._loop.add_reader(fd, self._also_call_idle(callback))
        return fd

    def remove_watch_file(self, handle: int) -> bool:
        """
        Remove an input file.

        :returns: True if the input file exists, False otherwise
        """
        return self._loop.remove_reader(handle)

    def enter_idle(self, callback: Callable[[], typing.Any]) -> int:
        """
        Add a callback for entering idle.

        :returns: a handle that may be passed to remove_enter_idle()
        """
        # XXX there's no such thing as "idle" in most event loops; this fakes
        # it by adding extra callback to the timer and file watch callbacks.
        self._idle_handle += 1
        self._idle_callbacks[self._idle_handle] = callback
        return self._idle_handle

    def remove_enter_idle(self, handle: int) -> bool:
        """
        Remove an idle callback.

        :returns: True if the handle was removed.
        """
        try:
            del self._idle_callbacks[handle]
        except KeyError:
            return False
        return True

    def _exception_handler(self, loop: asyncio.AbstractEventLoop, context: dict[str, typing.Any]) -> None:
        if exc := context.get("exception"):
            loop.stop()

            if self._idle_asyncio_handle:
                # clean it up to prevent old callbacks
                # from messing things up if loop is restarted
                self._idle_asyncio_handle.cancel()
                self._idle_asyncio_handle = None

            if not isinstance(exc, ExitMainLoop):
                # Store the exc_info so we can re-raise after the loop stops
                self._exc = exc
        else:
            loop.default_exception_handler(context)

    def run(self) -> None:
        """Start the event loop.

        Exit the loop when any callback raises an exception.
        If ExitMainLoop is raised, exit cleanly.

        :raises BaseException: the exception that stopped the loop, once the loop has been left.
        """
        # The handler stops the loop on any exception, so it must not stay on a loop shared with other code.
        previous_handler = self._loop.get_exception_handler()
        self._loop.set_exception_handler(self._exception_handler)
        self._thread = weakref.ref(threading.current_thread())

        def run_forever() -> None:
            self._runs += 1
            try:
                self._loop.run_forever()
            finally:
                self._loop.set_exception_handler(previous_handler)
                self._runs -= 1

        run_and_raise(
            run_forever,
            self._loop,
            started=self._background_tasks,
            take_recorded=self._take_exc,
        )

    def _take_exc(self) -> BaseException | None:
        """Return the recorded failure and forget it."""
        exc, self._exc = self._exc, None
        return exc

    def _check_run(self) -> None:
        """Raise the error :mod:`asyncio` raises for a run of the loop while a loop is running.

        A :class:`asyncio.BaseEventLoop` is asked through its own check, which its ``run_forever()`` calls,
        so a loop whose check is replaced to allow a nested run, as by ``nest_asyncio``, is not refused.

        :raises RuntimeError: the asyncio loop is running, or another asyncio loop is running in this thread.
            Neither is refused when the loop's own check was replaced to allow a nested run.
        """
        if isinstance(self._loop, asyncio.BaseEventLoop):
            # pyrefly: ignore[missing-attribute]  # private to asyncio and not in typeshed
            self._loop._check_running()  # type: ignore[attr-defined]  # pylint: disable=protected-access
            return
        if self._loop.is_running():
            msg = "This event loop is already running"
            raise RuntimeError(msg)
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        msg = "Cannot run the event loop while another loop is running"
        raise RuntimeError(msg)
