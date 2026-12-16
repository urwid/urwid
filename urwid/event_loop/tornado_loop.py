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

"""Tornado IOLoop based urwid EventLoop implementation.

Tornado library is required.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import logging
import sys
import threading
import typing
import weakref

from tornado import ioloop

from ._asyncio_tasks import cancel_tasks, run_and_raise, take_failure
from .abstract_loop import EventLoop, ExitMainLoop

if typing.TYPE_CHECKING:
    from collections.abc import Callable
    from concurrent.futures import Executor
    from typing import Literal, ParamSpec

    from tornado.platform.asyncio import BaseAsyncIOLoop

    _Spec = ParamSpec("_Spec")
    _T = typing.TypeVar("_T")

__all__ = ("TornadoEventLoop",)


class TornadoEventLoop(EventLoop):
    """This is an Urwid-specific event loop to plug into its MainLoop.

    It acts as an adaptor for Tornado's IOLoop which does all heavy lifting except idle-callbacks.

    .. note::
        :meth:`alarm`, :meth:`watch_file` and :meth:`enter_idle` accept an ``async def``
        callback in addition to a plain callable. A coroutine function is scheduled as
        an ``asyncio.Task`` on the IOLoop's underlying asyncio loop instead of being
        called directly.
    """

    def __init__(self, loop: ioloop.IOLoop | None = None) -> None:
        """Wrap `loop`, or the IOLoop of the thread's asyncio loop when none is given.

        Without `loop`, outside a running asyncio loop, a new asyncio loop is made the thread's current loop and
        wrapped. The instance owns it, and :meth:`__del__` closes it where that is safe.
        """
        super().__init__()
        self.logger = logging.getLogger(__name__).getChild(self.__class__.__name__)
        self._owned_asyncio_loop: asyncio.AbstractEventLoop | None = None
        # The thread on which the owned loop was made the current loop.
        self._owner_thread: int | None = None
        # The asyncio policy of that thread then, recorded only where get_event_loop() can create a loop.
        self._owner_policy: object | None = None
        if loop:
            self._loop: ioloop.IOLoop = loop
        else:
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                created = asyncio.new_event_loop()
                asyncio.set_event_loop(created)
                self._loop = ioloop.IOLoop.current()
                self._owned_asyncio_loop = created
                self._owner_thread = threading.get_ident()
                if sys.version_info < (3, 14):
                    self._owner_policy = asyncio.get_event_loop_policy()
            else:
                self._loop = ioloop.IOLoop.current()

        self._pending_alarms: weakref.WeakSet[asyncio.TimerHandle] = weakref.WeakSet()
        self._pending_custom_alarms: set[object] = set()
        self._watch_handles: dict[int, int] = {}  # {<watch_handle> : <file_descriptor>}
        self._max_watch_handle: int = 0
        self._exc: BaseException | None = None
        # Runs in progress, nested ones included: outside a run, a callback's failure is the loop owner's.
        self._runs = 0

        self._idle_asyncio_handle: object | None = None
        self._idle_handle: int = 0
        self._idle_callbacks: dict[int, Callable[[], typing.Any]] = {}
        self._background_tasks: set[asyncio.Task[typing.Any]] = set()

    def __del__(self) -> None:
        """Close the asyncio loop this instance created, where that is safe.

        It is closed only when all of these hold:

        - It is finalized on the thread the loop was made current on.
        - No asyncio loop runs on that thread, and the loop does not run elsewhere.
        - Before Python 3.14, the thread's asyncio policy is still the one of that time,
          so that looking up the current loop does not create one.

        Otherwise the loop is left open.
        Before it is closed, its pending tasks are cancelled and run until they finish,
        as :meth:`asyncio.Runner.close` does.
        While the loop is still the thread's current loop, the thread is left with no current loop first,
        as :meth:`asyncio.Runner.close` does.
        ``IOLoop.current()`` and :func:`asyncio.get_event_loop` then do not return a closed loop.
        Any other user of the loop, such as a second :class:`TornadoEventLoop` wrapping it, finds it closed.
        """
        owned = self._owned_asyncio_loop
        # The loop can be closed already, by a call to the IOLoop's close() or by a second instance's finalizer.
        if owned is None or owned.is_closed() or owned.is_running() or threading.get_ident() != self._owner_thread:
            return
        if sys.version_info < (3, 14) and asyncio.get_event_loop_policy() is not self._owner_policy:
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            return
        self._close_owned(owned)

    def close(self) -> None:
        """Close the asyncio loop this instance created, as the finalizer does, but where it is called.

        Its pending tasks are cancelled and run until they finish first, as :meth:`asyncio.Runner.close` does.
        A loop that was passed in, or found running, is left to its owner.
        A second call does nothing.

        :raises RuntimeError: called on a thread other than the one the loop was made current on,
            or the loop is running, or another asyncio loop is running in this thread.
        """
        owned = self._owned_asyncio_loop
        if owned is None or owned.is_closed():
            return
        if threading.get_ident() != self._owner_thread:
            msg = "The event loop is closed on the thread it was made current on"
            raise RuntimeError(msg)
        if owned.is_running():
            # Also inside a nested run, which _check_run() lets through.
            msg = "Cannot close a running event loop"
            raise RuntimeError(msg)
        self._check_run()
        self._close_owned(owned)

    def _close_owned(self, owned: asyncio.AbstractEventLoop) -> None:
        """Cancel the tasks of the asyncio loop this instance created, and close it.

        The thread is left with no current loop if the loop is still its current one,
        unless the asyncio policy was replaced before Python 3.14: a lookup could then create a loop.
        """
        cancel_tasks(owned, started=self._background_tasks)
        if sys.version_info >= (3, 14) or asyncio.get_event_loop_policy() is self._owner_policy:
            try:
                # With the policy that set it, no loop is created on this thread: the call returns the loop or raises.
                current = asyncio.get_event_loop()
            except RuntimeError:
                current = None
            if current is owned:
                asyncio.set_event_loop(None)
        # Tornado's close also drops its record of the asyncio loop, which it would keep until it next wraps a loop.
        self._loop.close()

    def _also_call_idle(self, callback: Callable[_Spec, _T]) -> Callable[_Spec, _T | None]:
        """Wrap the callback to also call _entering_idle."""

        @functools.wraps(callback)
        def wrapper(*args: _Spec.args, **kwargs: _Spec.kwargs) -> _T | None:
            if not self._idle_asyncio_handle:
                self._idle_asyncio_handle = self._loop.call_later(0, self.handle_exit(self._entering_idle))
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
            task = asyncio.get_running_loop().create_task(callback(*args, **kwargs))
            self._background_tasks.add(task)
            task.add_done_callback(self._handle_task_exception)
            return None
        return callback(*args, **kwargs)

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
        executor: Executor,
        func: Callable[_Spec, _T],
        *args: _Spec.args,
        **kwargs: _Spec.kwargs,
    ) -> asyncio.Future[_T]:
        """Run callable in executor.

        :param executor: Executor to use for running the function
        :param func: function to call
        :param args: arguments to function (positional only)
        :param kwargs: keyword arguments to function (keyword only)
        :returns: future object for the function call outcome.
        """
        return typing.cast(
            "asyncio.Future[_T]",
            self._loop.run_in_executor(executor, functools.partial(func, *args, **kwargs)),
        )

    def alarm(self, seconds: float, callback: Callable[[], typing.Any]) -> object:
        """Schedule *callback* to run after *seconds* and return a handle for :meth:`remove_alarm`."""

        @self._also_call_idle
        @functools.wraps(callback)
        def wrapped() -> None:
            fired_handle = handle_ref()
            if isinstance(fired_handle, asyncio.TimerHandle):
                self._pending_alarms.discard(fired_handle)
            else:
                self._pending_custom_alarms.discard(fired_handle)
            self.handle_exit(callback)()

        handle = self._loop.add_timeout(self._loop.time() + seconds, wrapped)
        handle_ref: Callable[[], object]
        if isinstance(handle, asyncio.TimerHandle):
            # Native asyncio timers support weak references and a cancelled-state query.
            handle_ref = weakref.ref(handle)
            self._pending_alarms.add(handle)
        else:
            # IOLoop subclasses may return any opaque handle, without cancel() or weak references.
            def handle_ref() -> object:
                return handle

            self._pending_custom_alarms.add(handle)
        return handle

    def remove_alarm(self, handle: object) -> bool:
        """Cancel an alarm, returning whether it was still pending.

        Native asyncio timers cancelled directly are no longer pending. Other IOLoop implementations
        return opaque handles, so only cancellation through this wrapper can be tracked for them.
        """
        if isinstance(handle, asyncio.TimerHandle):
            existed = handle in self._pending_alarms and not handle.cancelled()
            self._pending_alarms.discard(handle)
        else:
            existed = handle in self._pending_custom_alarms
            self._pending_custom_alarms.discard(handle)
        self._loop.remove_timeout(handle)
        return existed

    def watch_file(self, fd: int, callback: Callable[[], typing.Any]) -> int:
        """Call *callback* whenever *fd* is readable and return a handle for :meth:`remove_watch_file`.

        A watch already set on *fd* is replaced, and its handle is no longer valid.
        """

        @self._also_call_idle
        def handler(_fd: int, _events: int) -> None:
            self.handle_exit(callback)()

        for old_handle in [old for old, watched_fd in self._watch_handles.items() if watched_fd == fd]:
            self.remove_watch_file(old_handle)
        self._loop.add_handler(fd, handler, ioloop.IOLoop.READ)
        self._max_watch_handle += 1
        handle = self._max_watch_handle
        self._watch_handles[handle] = fd
        return handle

    def remove_watch_file(self, handle: int) -> bool:
        """Stop watching a file descriptor registered by :meth:`watch_file`, returning whether it was watched."""
        if (fd := self._watch_handles.pop(handle, None)) is not None:
            self._loop.remove_handler(fd)
            return True

        return False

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

    def _stop_after_error(self, exc: BaseException | None) -> None:
        """Stop the IOLoop after a callback failed, the same way a synchronous callback's would.

        A callback that fails after the run ended neither stops the loop nor fails the next run:
        its failure goes to the exception handler of the asyncio loop, as any other callback's does.

        :param exc: exception the callback raised; recorded unless it is an :exc:`ExitMainLoop`,
            or ``None`` for a clean :exc:`ExitMainLoop`
        """
        if not self._runs:
            if exc is not None and not isinstance(exc, ExitMainLoop):
                # Every IOLoop of the supported Tornado releases runs on an asyncio loop.
                asyncio_loop = typing.cast("BaseAsyncIOLoop", self._loop).asyncio_loop
                asyncio_loop.call_exception_handler(
                    {
                        "message": "an exception in an urwid callback after the run of its event loop ended",
                        "exception": exc,
                    }
                )
            return
        if exc is not None and not isinstance(exc, ExitMainLoop):
            self._exc = exc

        if self._idle_asyncio_handle:
            # clean it up to prevent old callbacks
            # from messing things up if loop is restarted
            self._loop.remove_timeout(self._idle_asyncio_handle)
            self._idle_asyncio_handle = None

        self._loop.stop()

    def _handle_task_exception(self, task: asyncio.Task[typing.Any]) -> None:
        """Stop the loop if a background task scheduled from an ``async def`` callback failed.

        A task no longer in :attr:`_background_tasks` was handled when the run ended, while this callback was queued.

        :param task: finished background task scheduled by :meth:`_run_callback`
        """
        if (exc := take_failure(self._background_tasks, task)) is not None:
            self._stop_after_error(exc)

    def handle_exit(self, f: Callable[_Spec, _T]) -> Callable[_Spec, _T | Literal[False] | None]:
        """Wrap *f* so that a raised exception stops the loop instead of propagating."""

        @functools.wraps(f)
        def wrapper(*args: _Spec.args, **kwargs: _Spec.kwargs) -> _T | Literal[False] | None:
            try:
                return self._run_callback(f, *args, **kwargs)
            except ExitMainLoop as exc:
                self._stop_after_error(exc)
            except Exception as exc:  # noqa: BLE001  # special case
                self._stop_after_error(exc)

            return False

        return wrapper

    def run(self) -> None:
        """
        Start the event loop and run it until :exc:`ExitMainLoop` is raised.

        :raises BaseException: the exception that stopped the loop, once the loop has been left.
        """
        run_and_raise(
            self._start,
            # Every IOLoop of the supported Tornado releases runs on an asyncio loop.
            typing.cast("BaseAsyncIOLoop", self._loop).asyncio_loop,
            started=self._background_tasks,
            take_recorded=self._take_exc,
        )

    def _start(self) -> None:
        """Run the IOLoop until it is stopped, counted as a run of this instance."""
        self._runs += 1
        try:
            self._loop.start()
        finally:
            self._runs -= 1

    def _take_exc(self) -> BaseException | None:
        """Return the recorded failure and forget it."""
        exc, self._exc = self._exc, None
        return exc

    def _check_run(self) -> None:
        """Raise the error :mod:`asyncio` raises for a run of the IOLoop's asyncio loop while a loop is running.

        A :class:`asyncio.BaseEventLoop` is asked through its own check, which its ``run_forever()`` calls,
        so a loop whose check is replaced to allow a nested run, as by ``nest_asyncio``, is not refused.

        :raises RuntimeError: the asyncio loop under the IOLoop is running,
            or another asyncio loop is running in this thread.
            Neither is refused when the loop's own check was replaced to allow a nested run.
        """
        # Every IOLoop of the supported Tornado releases runs on an asyncio loop.
        asyncio_loop = typing.cast("BaseAsyncIOLoop", self._loop).asyncio_loop
        if isinstance(asyncio_loop, asyncio.BaseEventLoop):
            # pyrefly: ignore[missing-attribute]  # private to asyncio and not in typeshed
            asyncio_loop._check_running()  # type: ignore[attr-defined]  # pylint: disable=protected-access
            return
        if asyncio_loop.is_running():
            msg = "This event loop is already running"
            raise RuntimeError(msg)
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        msg = "Cannot run the event loop while another loop is running"
        raise RuntimeError(msg)
