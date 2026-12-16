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


"""Starting, running, pausing and stopping :class:`MainLoop`."""

from __future__ import annotations

import heapq
import time
import typing
from contextlib import contextmanager, suppress

from urwid import _selectors, signals
from urwid.display.common import INPUT_DESCRIPTORS_CHANGED, MOUSE_DRAG_INTERRUPTED
from urwid.util import StoppingContext

from ..abstract_loop import ExitMainLoop
from ._common import IS_WINDOWS, CantUseExternalLoop, _hold_callback
from ._input import _MainLoopInput

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from ._input import _ExternalLoopScreen

    # a subscribe_stop() callback, or a weak reference to its method, and its arguments
    _StopSubscription = tuple[Callable[[], Callable[..., object] | None], tuple[typing.Any, ...]]

    class _EventLoopWithAlarmsStore(typing.Protocol):
        """Event loop that stores its alarms and watched files (like :class:`SelectEventLoop`).

        Not all event loops store them.
        """

        _alarms: list[tuple[float, int, Callable[[], typing.Any]]]
        _watch_files: dict[int, Callable[[], typing.Any]]


class _MainLoopRun(_MainLoopInput):
    """Starting, running, pausing and stopping :class:`MainLoop`."""

    __slots__ = ()

    handle_mouse: bool
    idle_handle: typing.Any
    _stop_subscriptions: dict[object, _StopSubscription]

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

        >>> from urwid import MainLoop
        >>> from urwid.event_loop.main_loop import _refl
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
        event_loop.watch_file(..., functools.partial(<bound method ..._run_thread_calls...>, ...))
        event_loop.enter_idle(<bound method ...entering_idle...>)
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
        # the application lays itself out for the size it starts at
        self._size_reported = None

        if self.handle_mouse:
            self.screen.set_mouse_tracking()

        if not hasattr(self.screen, "hook_event_loop"):
            raise CantUseExternalLoop(f"Screen {self.screen!r} doesn't support external event loops")

        with suppress(NameError):
            signals.connect_signal(self.screen, INPUT_DESCRIPTORS_CHANGED, self._reset_input_descriptors)
        # sent only by a screen that gathers the input of other screens, such as display.multi.Screen
        if MOUSE_DRAG_INTERRUPTED in getattr(type(self.screen), "signals", ()):
            signals.connect_signal(self.screen, MOUSE_DRAG_INTERRUPTED, self.end_mouse_drag)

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
        The :meth:`subscribe_stop` callbacks are called last.
        """
        try:
            self.end_mouse_drag()
        finally:
            try:
                self._stop_hooks()
            finally:
                try:
                    self._deactivate()
                finally:
                    self._notify_stop()

    def subscribe_stop(self, callback: Callable[..., object], *args: typing.Any) -> object:
        """Call *callback* with *args* once, when the loop next stops.

        The loop stops by :meth:`stop` and at the end of :meth:`run`; :meth:`paused` does not stop it.
        The callbacks are called in the order they were subscribed,
        once the loop removed its own hooks, stopped the screen and stopped being the running loop.
        That is where code that registered alarms or watches through the loop removes them,
        when the event loop goes on running after the loop stopped.
        A bound method is held through a weak reference, so an object that subscribed is not kept alive.
        A bound method of an object that cannot be weakly referenced, and any other callable, is held strongly
        until the loop stops.
        Subscribe in the thread that runs the loop.

        :returns: a handle for :meth:`unsubscribe_stop`.
        """
        handle = object()
        self._stop_subscriptions[handle] = (_hold_callback(callback), args)
        return handle

    def unsubscribe_stop(self, handle: object) -> bool:
        """Remove the callback :meth:`subscribe_stop` returned *handle* for.

        :returns: ``True`` if the callback was still subscribed,
            ``False`` if the loop stopped since then or it was removed already.
        """
        return self._stop_subscriptions.pop(handle, None) is not None

    def _notify_stop(self) -> None:
        """Call each :meth:`subscribe_stop` callback, also when one before it raises.

        The first exception a callback raised is raised once all are called, and each later one is logged.
        """
        pending = self._stop_subscriptions
        self._stop_subscriptions = {}
        first_error: BaseException | None = None
        for get_callback, args in pending.values():
            try:
                if (callback := get_callback()) is not None:
                    callback(*args)
            except BaseException as exc:  # every subscriber has to learn that the loop stopped
                if first_error is None:
                    first_error = exc
                else:
                    self.logger.exception("A stop callback raised after an earlier one")
        if first_error is not None:
            raise first_error

    def _stop_hooks(self) -> None:
        """Remove the hooks :meth:`start` added to the event loop and stop the screen."""
        try:
            self._close_thread_calls()
        finally:
            self._remove_resize_alarm()
            self.event_loop.remove_enter_idle(self.idle_handle)
            self.idle_handle = None
            signals.disconnect_signal(self.screen, INPUT_DESCRIPTORS_CHANGED, self._reset_input_descriptors)
            if MOUSE_DRAG_INTERRUPTED in getattr(type(self.screen), "signals", ()):
                signals.disconnect_signal(self.screen, MOUSE_DRAG_INTERRUPTED, self.end_mouse_drag)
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
        The screen is restarted with the arguments of its last start, as a call to
        :meth:`BaseScreen.start() <urwid.display.common.BaseScreen.start>` without arguments restarts it:
        a screen started with ``alternate_buffer=False`` comes back in the normal buffer.
        Such a screen erases its frame before the stop, through its ``erase_frame()`` method,
        so the other program's output follows the output from before the screen started,
        and the frame is drawn again below it.

        Run an editor on a file:

        >>> editor = shlex.split(os.environ.get("EDITOR", "")) or ["vi"]  # doctest: +SKIP
        >>> with loop.paused():  # doctest: +SKIP
        ...     subprocess.run([*editor, path], check=False)

        The block runs in the event loop's thread and holds it until the block ends,
        so no input, alarm or watched file is handled meanwhile: the terminal belongs to the other program.
        :meth:`pause` hands the terminal over without holding the thread.

        .. important::
            Call it only from the thread running the event loop, like every other widget and screen change.

        .. warning::
            Do not use it with the web display, :class:`urwid.display.web.Screen`, which has no terminal to hand over:
            stopping it ends the browser session, and starting it again reads a new client request from standard input.
        """
        resume = self._pause()
        try:
            yield
        finally:
            resume()

    def pause(self) -> Callable[[], None]:
        """Hand the terminal to another program until the returned function is called.

        The steps are those of :meth:`paused`: this call does those of its entry, and the returned function those of
        its exit. Unlike :meth:`paused`, the event loop goes on in between: alarms, watched files and
        :meth:`call_from_thread` calls are served, while the screen reads no input and is not drawn on idle.
        So the terminal can be handed to code in another thread, such as a debugger or a password prompt,
        while the loop keeps serving its other channels.

        The returned function takes the terminal back. It acts once: a later call does nothing, and so does a call
        after the loop stopped, since the stop has given the terminal back already.

        >>> import urwid.testing
        >>> loop = urwid.MainLoop(urwid.SolidFill(), screen=urwid.testing.ScriptedScreen(inputs=None))
        >>> with loop.start():
        ...     resume = loop.pause()
        ...     loop.screen.started
        ...     resume()
        ...     loop.screen.started
        False
        True

        .. important::
            Call it, and the function it returns, only from the thread running the event loop.
            Do not call :meth:`draw_screen` in between: the screen is stopped.

        .. warning::
            Do not use it with the web display, :class:`urwid.display.web.Screen`, which has no terminal to hand over:
            stopping it ends the browser session, and starting it again reads a new client request from standard input.

        :returns: the function that takes the terminal back.
        :raises CantUseExternalLoop: the screen runs its own input loop, such as the curses display, which would go on
            drawing on the stopped screen and reading its input; :meth:`paused` holds that loop instead.
        """
        if not hasattr(self.screen, "hook_event_loop"):
            raise CantUseExternalLoop(f"Screen {self.screen!r} runs its own input loop; use paused() instead")
        return self._pause()

    def _pause(self) -> Callable[[], None]:
        """Do the steps of :meth:`pause`, for any screen; :meth:`paused` holds the thread until it resumes.

        :returns: the function that takes the terminal back.
        """
        self.end_mouse_drag()
        was_started = self.screen.started
        size_before = self.screen_size
        if not was_started:
            return lambda: None
        # a screen that draws in the normal buffer erases its frame, which the other program's output then replaces
        erase_frame = getattr(self.screen, "erase_frame", None)
        if erase_frame is not None:
            erase_frame()
        self.screen.stop()
        # the stop of the loop takes the terminal back for good
        stop_handle = self.subscribe_stop(lambda: None)

        def resume() -> None:
            if not self.unsubscribe_stop(stop_handle):
                return
            self.screen.start()
            if self.handle_mouse:
                self.screen.set_mouse_tracking()
            self.screen.clear()
            self.screen_size = None
            self._report_size_change_after_pause(size_before)

        return resume

    def _report_size_change_after_pause(self, size_before: tuple[int, int] | None) -> None:
        """Report the screen size to :meth:`resized` when it differs from *size_before*, the size before a pause.

        A stopped screen reports no resize, so the size is compared here instead.
        Nothing is read when nothing takes the report or no size was known before the pause:
        the next draw then reads the size.
        """
        if size_before is None or (self._resized is None and type(self).resized is _MainLoopRun.resized):
            return
        self.screen_size = self.screen.get_cols_rows()
        self._size_read_after_resize = True
        if self.screen_size != size_before:
            self._schedule_resize_report()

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
                    self.end_mouse_drag()
                finally:
                    try:
                        self._close_thread_calls()
                    finally:
                        self._remove_resize_alarm()
                        self._deactivate()
                        try:
                            self.screen.stop()
                        finally:
                            self._notify_stop()
        except BaseException:
            # start() may have failed after starting the screen or hooking the event loop.
            # It raised before making the loop the running one, so an enclosing run stays the running one.
            self._stop_hooks()
            raise

        try:
            self.event_loop.run()
        finally:
            self.stop()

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

        >>> from urwid import MainLoop
        >>> from urwid.event_loop.main_loop import _refl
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
