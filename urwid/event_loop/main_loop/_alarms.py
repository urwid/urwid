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


"""Alarms, file watches and drawing of :class:`MainLoop`."""

from __future__ import annotations

import inspect
import os
import time
import typing
from contextlib import contextmanager, suppress

from ..abstract_loop import ExitMainLoop
from ._common import IS_WINDOWS, PIPE_BUFFER_READ_SIZE, _Activation, _NoThreadCalls, _running, _ThreadCalls

if typing.TYPE_CHECKING:
    import logging
    from collections.abc import Callable, Generator
    from typing import Self

    from urwid.display import BaseScreen
    from urwid.widget import AbstractWidget

    from ..abstract_loop import EventLoop
    from ._common import _T
    from ._main_loop import MainLoop


class _MainLoopAlarms:
    """The alarms, file watches and drawing of :class:`MainLoop`."""

    logger: logging.Logger
    screen: BaseScreen
    screen_size: tuple[int, int] | None
    event_loop: EventLoop
    _topmost_widget: AbstractWidget
    _activation: _Activation | None
    _thread_calls: _ThreadCalls | typing.Literal[_NoThreadCalls.UNWATCHABLE] | None
    _watch_pipes: dict[int, tuple[typing.Any, int]]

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
        "_size_reported",
        "_stop_subscriptions",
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
            The callback gets at most 4096 bytes per call.
            A larger write arrives split over several calls, and writes made before the loop wakes arrive joined,
            so data that needs message boundaries carries its own framing.

            If the callback returns ``False`` then the watch will be removed from :attr:`event_loop`
            and the read end of the pipe will be closed.
            The same happens once every write end is closed: the callback then receives ``b""`` one last time.
            A callback that raises also removes the watch, and the exception propagates unchanged.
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
                        else:
                            keep = False  # stays False when the callback raises
                            try:
                                keep = await callback(data) is not False
                            finally:
                                if not keep and self._watch_pipes.get(pipe_wr) is entry:
                                    self.remove_watch_pipe(pipe_wr)

            else:

                def cb() -> None:  # type: ignore[misc]  # intentionally the sync variant of the branch above
                    if self._watch_pipes.get(pipe_wr) is not entry:
                        return
                    data = os.read(pipe_rd, PIPE_BUFFER_READ_SIZE)
                    with self._as_running():
                        keep = False  # stays False when the callback raises
                        try:
                            keep = callback(data) is not False and bool(data)
                        finally:
                            if not keep and self._watch_pipes.get(pipe_wr) is entry:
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

    def _activate(self) -> None:
        """Make this loop the running loop of the current context until :meth:`_deactivate`."""
        self._activation = _Activation(typing.cast("MainLoop", self), running=True, previous=self._activation)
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
            ended = _Activation(typing.cast("MainLoop", self), running=False)
            entries = (*entries, ended)
        elif activation is None and not (entries and entries[-1].loop is self and not entries[-1].running):
            activation = ended = _Activation(typing.cast("MainLoop", self), running=True)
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

    def entering_idle(self) -> None:
        """Call :meth:`draw_screen` while the screen is started.

        This method is called whenever the event loop is about to enter the idle state.
        It draws on every call.
        Unchanged widgets return their cached canvases, so a draw with no change is cheap.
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
        call this method yourself to repaint the screen, or :meth:`request_redraw` to have one draw for many changes.

        .. important::
            Call it only from the thread running the event loop, like every other widget and screen change.
            Another thread hands the work over with :meth:`call_from_thread` instead.

        The widgets render with this loop as the running loop, also when the loop is not started.
        """
        with self._as_running(explicit=True):
            if isinstance(thread_calls := self._thread_calls, _ThreadCalls):
                thread_calls.drawn = True
                # Before rendering, so a request made during the render wakes the loop again.
                # Also recovers a flag that a send which failed left set without a pending wake-up.
                thread_calls.draw_requested = False
            if not self.screen_size:
                self.screen_size = self.screen.get_cols_rows()
                self.logger.debug(f"Screen size recalculated: {self.screen_size!r}")

            canvas = self._topmost_widget.render(self.screen_size, focus=True)
            self.screen.draw_screen(self.screen_size, canvas)
