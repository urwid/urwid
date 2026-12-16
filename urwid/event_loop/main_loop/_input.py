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


"""Input processing, mouse drags and resize reports of :class:`MainLoop`."""

from __future__ import annotations

import threading
import typing
from contextlib import contextmanager

from urwid import _deprecation
from urwid.command_map import Command, command_map
from urwid.util import is_mouse_event
from urwid.widget import MouseButton
from urwid.widget.constants import _WHEEL_BUTTONS

from ._common import _hold_callback
from ._threads import _MainLoopThreads

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable
    from typing import Literal

    # Imported by name for type checkers, see urwid._deprecation.
    from typing_extensions import deprecated

    from ..abstract_loop import EventLoop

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

else:
    from urwid._deprecation import deprecated


class _MainLoopInput(_MainLoopThreads):
    """Input processing, mouse drags and resize reports of :class:`MainLoop`."""

    __slots__ = ()

    _input_filter: (
        Callable[[list[str | tuple[str, int, int, int]], list[int]], list[str | tuple[str, int, int, int]]] | None
    )
    _unhandled_input: Callable[[str | tuple[str, int, int, int]], bool | None] | None
    _resized: Callable[[tuple[int, int]], None] | None
    _resize_delay: float
    _resize_alarm: typing.Any
    _size_reported: tuple[int, int] | None
    _size_read_after_resize: bool
    _mouse_release_subscriptions: list[_MouseReleaseSubscription]
    _dispatched_press: tuple[threading.Thread, int] | None
    _drag_ends: int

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
          on entry to :meth:`paused`, and at :meth:`end_mouse_drag`.

        A press or a release of another button, such as a wheel step or a click of a second button, does not end it.
        A wheel step starts no drag, since a terminal reports no release for it.
        Events that *input_filter* drops do not end a drag.
        A bound method is held through a weak reference, so a widget removed during a drag is not kept alive.
        A bound method of an object that cannot be weakly referenced, and any other callable, is held strongly
        until the drag ends.

        :returns: ``True`` if the callback was subscribed,
            ``False`` if this loop is not dispatching a ``"mouse press"`` of a button other than the wheel
            in the calling thread, since that is the one event that starts a drag.
        """
        if self._dispatched_press is None:
            return False
        thread, button = self._dispatched_press
        if thread is not threading.current_thread():
            return False
        self._mouse_release_subscriptions.append((_hold_callback(callback), args, button))
        return True

    def end_mouse_drag(self) -> None:
        """End the unfinished mouse drag.

        The loop does so itself when it stops or hands the terminal over,
        and when a screen that gathers the input of other screens, such as :class:`display.multi.Screen`,
        loses the screen the drag started on.
        Call it when the input of the screen the drag started on goes away without the loop stopping,
        such as when that one screen is handed to another program.
        Each :meth:`subscribe_mouse_release` callback is called with ``None``, also when one before it raises.
        The first exception a callback raised is raised once all are called, and each later one is logged.
        A handler that ends the drag while a press is dispatched leaves nothing to end later:
        a later handler of that press can no longer subscribe.

        :raises BaseException: the first exception a callback raised.
        """
        self._dispatched_press = None
        # pylint: disable-next=no-member  # MainLoop.__init__ assigns it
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

    @deprecated(
        "MainLoop._end_mouse_drag() is replaced by MainLoop.end_mouse_drag(). "
        "Deprecated since urwid 5.4.0, will be removed in version 6.0.",
        category=None,
    )
    def _end_mouse_drag(self) -> None:
        """End the unfinished mouse drag.

        .. deprecated:: 5.4.0
            Use :meth:`end_mouse_drag` instead.
            This method will be removed in version 6.0.
        """
        _deprecation.warn(
            "MainLoop._end_mouse_drag() is replaced by MainLoop.end_mouse_drag().",
            since="5.4.0",
            removed_in="6.0",
        )
        self.end_mouse_drag()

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
        key: (
            str
            | tuple[str, int, int, int]
            | tuple[Literal["cursor position"], int, int]
            | tuple[Literal["color scheme"], Literal["dark", "light"]]
        ),
    ) -> Generator[None]:
        """Call the mouse release subscriptions that *key* ends, around its dispatch in the block.

        A press ends the drags its button started, before the block, since their release was lost.
        A release ends them after the block, and a release of :attr:`MouseButton.UNKNOWN` ends every drag.
        The block may subscribe again only for a press of a button other than the wheel,
        and only those subscriptions wait for the next drag end.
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
        # pylint: disable-next=no-member  # MainLoop.__init__ assigns it
        dispatched_press, drag_ends = self._dispatched_press, self._drag_ends
        starts_drag = press and button not in _WHEEL_BUTTONS
        self._dispatched_press = (threading.current_thread(), button) if starts_drag else None
        try:
            yield
        except BaseException:
            if release:
                self._mouse_release_subscriptions[:0] = pending
            raise
        finally:
            # an end of the drags inside the block, by end_mouse_drag(), ended those of the dispatch around it too
            # pylint: disable-next=no-member  # MainLoop.__init__ assigns it
            self._dispatched_press = dispatched_press if self._drag_ends == drag_ends else None
        if release:
            self._call_mouse_release_subscriptions(pending, mouse_key)

    def _reset_input_descriptors(self) -> None:
        screen = typing.cast("_ExternalLoopScreen", self.screen)
        screen.unhook_event_loop(self.event_loop)
        screen.hook_event_loop(self.event_loop, self._update)

    def _update(self, keys: list[str | tuple[str, int, int, int]], raw: list[int]) -> None:
        """Filter *keys* and pass them to :meth:`process_input`, resetting :attr:`screen_size` on a window resize.

        >>> from urwid import MainLoop
        >>> from urwid.event_loop.main_loop import _refl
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

    def process_input(
        self,
        keys: Iterable[
            str
            | tuple[str, int, int, int]
            | tuple[Literal["cursor position"], int, int]
            | tuple[Literal["color scheme"], Literal["dark", "light"]]
        ],
    ) -> bool:
        """Pass keyboard input and mouse events to :attr:`widget`.

        This method is called automatically from the :meth:`run` method when
        there is input, but may also be called to simulate input from the user.

        *keys* is a list of input returned from :attr:`screen`'s get_input() method or its event loop hook.
        The input after a ``"window resize"`` is handled at the screen size read after it.
        The widgets handle it with this loop as the running loop, also when the loop is not started.
        A cursor position report and a color scheme report are skipped, since no widget handles them.
        A mouse event that ends a drag calls the :meth:`subscribe_mouse_release` callbacks around its dispatch.
        An application that queries the cursor position, or turns color scheme reports on, takes the report in its
        *input_filter*.

        :returns: ``True`` if any key was handled by a widget or the :meth:`unhandled_input` method.
        :raises TypeError: an item of *keys* is neither a key name, a mouse event tuple, a cursor position report
            nor a color scheme report.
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
                    if self._resized is not None or type(self).resized is not _MainLoopInput.resized:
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

                    elif isinstance(key, tuple) and len(key) == 2 and key[0] == "color scheme":
                        self.logger.debug(f"Skipped a color scheme report no input filter took: {key!r}")
                        continue

                    else:
                        raise TypeError(
                            f"{key!r} is neither a key name, a mouse event tuple, a cursor position report "
                            "nor a color scheme report"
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

        >>> from urwid import MainLoop
        >>> from urwid.event_loop.main_loop import _refl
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
        It reports changes only: the application lays itself out for the size it starts at by itself,
        and a size it was last called with in this run of the loop is not reported again.
        A subclass may override this method instead of passing *resized*.

        It is called *resize_delay* seconds after the last resize of a series, once, with the size read then.
        A size that changed while :meth:`paused` or :meth:`pause` handed the terminal over is reported the same way,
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
        # one resize can be reported twice, by the screen and by paused()
        if self.screen_size == self._size_reported:
            return
        self._size_reported = self.screen_size
        self.resized(self.screen_size)

    def _schedule_resize_report(self) -> None:
        """Report the screen size *resize_delay* seconds from now, replacing a pending report."""
        # One report once the resizes stop: a report per resize holds up the input during a drag.
        self._remove_resize_alarm()
        self._resize_alarm = self.set_alarm_in(self._resize_delay, _MainLoopInput._report_resize)

    def _remove_resize_alarm(self) -> None:
        """Remove the pending alarm that calls :meth:`resized`, if any."""
        if (handle := self._resize_alarm) is not None:
            self._resize_alarm = None
            self.event_loop.remove_alarm(handle)
