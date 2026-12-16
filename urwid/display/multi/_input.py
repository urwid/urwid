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

"""The input of :class:`Screen`: hooking the attached screens and merging their input."""

from __future__ import annotations

import functools
import inspect
import typing
import weakref

from urwid import util
from urwid.display.common import (
    BaseScreen,
    PixelMouseEvent,
)
from urwid.event_loop.abstract_loop import ExitMainLoop
from urwid.event_loop.guarded_loop import GuardedEventLoop

from ._view import _MultiScreenView

if typing.TYPE_CHECKING:
    from collections.abc import Callable

    from urwid.event_loop import EventLoop

    from ._attached import _Input
    from ._view import _InputCallback


# the mouse buttons of the wheel, whose press starts no drag in the main loop
_WHEEL_BUTTONS: typing.Final = range(4, 8)


class _ScreenEventLoop(GuardedEventLoop):
    """The event loop as one attached screen sees it.

    An :exc:`Exception` from a callback the screen registers goes to :meth:`Screen.screen_failed` for that screen.
    The main loop's own exception, which its code raised through the screen's callback, passes untouched,
    and so does :exc:`~urwid.ExitMainLoop`.
    """

    __slots__ = ("_multi",)

    def __init__(self, loop: EventLoop, multi: _MultiScreenInput, screen: BaseScreen) -> None:
        """Serve *screen*, attached to *multi*, from *loop*."""
        # weak: a hooked screen keeps nothing of the multi-screen alive
        multi_ref = weakref.ref(multi)

        def on_error(exc: Exception) -> None:
            if isinstance(exc, ExitMainLoop) or (alive := multi_ref()) is None:
                raise exc
            alive._failed(screen, exc)  # pylint: disable=protected-access  # the screen's own policy

        super().__init__(loop, on_error)
        self._multi = multi_ref

    def _guard(self, callback: Callable[[], typing.Any]) -> Callable[[], typing.Any]:
        """Return *callback* guarded and counted.

        It is counted as a block that checks for the main loop's exception while it runs,
        so the record of that exception ends with the outermost block.
        """
        guarded = super()._guard(callback)
        if inspect.iscoroutinefunction(guarded):

            @functools.wraps(guarded)
            async def counted_coroutine() -> typing.Any:
                if (multi := self._multi()) is None:
                    return await guarded()
                # tasks that interleave only raise the depth; the record is matched by identity
                with multi._checking():  # pylint: disable=protected-access  # the multi-screen's own record
                    return await guarded()

            return counted_coroutine

        @functools.wraps(guarded)
        def counted() -> typing.Any:
            if (multi := self._multi()) is None:
                return guarded()
            with multi._checking():  # pylint: disable=protected-access  # the multi-screen's own record
                return guarded()

        return counted


class _MultiScreenInput(_MultiScreenView):
    """The input of :class:`Screen`: hooking the attached screens and merging their input."""

    _input_source: BaseScreen | None
    _screen_loops: dict[BaseScreen, _ScreenEventLoop]

    def get_input(self, raw_keys: bool = False) -> list[_Input] | tuple[list[_Input], list[int]]:
        """Return no input: the input of the attached screens comes through :meth:`hook_event_loop` only."""
        return ([], []) if raw_keys else []

    def hook_event_loop(self, event_loop: EventLoop, callback: _InputCallback) -> None:
        """Hand the input of every attached screen to *callback*, each screen through *event_loop*.

        :param event_loop: the event loop the main loop runs on.
        :param callback: takes the keys and mouse events of one batch, and its raw key codes.
        """
        self._event_loop = event_loop
        self._callback = callback
        for screen in self._screens:
            self._hook(screen)

    def unhook_event_loop(self, event_loop: EventLoop) -> None:
        """Stop reading the input of the attached screens.

        A size report and an end of the main loop that are still pending are dropped.
        """
        for screen in self._screens:
            typing.cast("typing.Any", screen).unhook_event_loop(self._screen_loops.pop(screen, event_loop))
        for alarm in (self._resize_alarm, self._exit_alarm):
            if alarm is not None:
                event_loop.remove_alarm(alarm)
        self._resize_alarm = self._exit_alarm = None
        self._event_loop = None
        self._callback = None

    def _hook(self, screen: BaseScreen) -> None:
        """Connect *screen* to the event loop with a callback that knows it serves *screen*."""
        if self._event_loop is None:
            return
        # weak: a hooked screen keeps nothing of this screen alive
        multi = weakref.ref(self)

        def from_screen(keys: list[_Input], raw: list[int]) -> None:
            if (alive := multi()) is not None:
                try:
                    alive._input(screen, keys, raw)  # pylint: disable=protected-access
                except BaseException as exc:
                    alive._main_loop_raised(exc)  # pylint: disable=protected-access
                    raise

        screen_loop = self._screen_loops[screen] = _ScreenEventLoop(self._event_loop, self, screen)
        typing.cast("typing.Any", screen).hook_event_loop(screen_loop, from_screen)

    def _input(self, screen: BaseScreen, keys: list[_Input], raw: list[int]) -> None:
        """Pass a batch of *screen* to the main loop, in its order.

        - A mouse event is read in the part of the view *screen* was drawn with last:
          one on the fill is dropped, another is moved by the part's corner.
          So the input of one screen never depends on a resize of another that is not drawn yet.
        - ``"window resize"`` is passed when the view's size differs from the size the main loop last learned,
          at the place of the screen's own resize in the batch, or first.
          The size is read when the batch is routed: a screen such as the WebSocket screen reports a new size
          only from the batch after its resize, and that batch then starts with the resize.
          So the input after a change of size is laid out at the new size, and an unchanged size is not reported.
          A mouse event after the resize is dropped, as on the raw display: it was aimed at a frame of the old size.
        - :exc:`~urwid.ExitMainLoop` from the main loop's callback is raised again from an alarm.
          A WebSocket screen takes it from its input as the end of its own session only,
          and the main loop is meant to end for every screen.
          No input is routed until the main loop ends.
        - The keys, mouse events and raw key codes of a screen attached with ``read_only`` are dropped.
          Its resize is passed as above.
          So is the input of a screen no longer attached at any depth,
          such as one that :meth:`screen_failed` detached while the size was read.
        """
        callback = self._callback
        if callback is None or self._exit_alarm is not None:
            return
        shown = self._shown.get(screen)
        passed: list[_Input] = []
        resize_at: int | None = None
        for key in keys:
            if key == "window resize":
                if resize_at is None:
                    resize_at = len(passed)
                continue
            if shown is None or not util.is_mouse_event(key):
                passed.append(key)
                continue
            event, button, col, row = typing.cast("tuple[str, int, int, int]", key)[:4]
            if col >= shown.cols or row >= shown.rows:
                continue
            if isinstance(key, PixelMouseEvent):
                passed.append(
                    PixelMouseEvent(event, button, col + shown.left, row + shown.top, pixel_offset=key.pixel_offset)
                )
            else:
                passed.append((event, button, col + shown.left, row + shown.top))
        if screen in self._read_only:
            passed.clear()
            raw = raw[:0]
        if self._take_size_change():
            at = 0 if resize_at is None else resize_at
            # a mouse event after the resize was aimed at a frame of the old size, as on the raw display
            passed = [*passed[:at], "window resize", *(key for key in passed[at:] if not util.is_mouse_event(key))]
        # the screen the batch came from at any depth, which an attached multi-screen names while it passes the batch
        # pylint: disable-next=protected-access  # the same class
        source = (screen._input_source if isinstance(screen, _MultiScreenInput) else None) or screen
        if source not in set(self._descendants()):
            # it is no longer attached at any depth, for example after screen_failed() detached it during the size
            # query: only the view's new size is passed
            passed = [key for key in passed if key == "window resize"]
            raw = raw[:0]
        # the drags the main loop follows: a press of a button other than the wheel starts one,
        # its release or a release that names no button (0) ends it
        for key in passed:
            if util.is_mouse_event(key):
                event, button = typing.cast("tuple[str, int, int, int]", key)[:2]
                if event.endswith("mouse press") and button not in _WHEEL_BUTTONS:
                    self._pressed_on[button] = source
                elif event.endswith("mouse release"):
                    if button:
                        self._pressed_on.pop(button, None)
                    else:
                        self._pressed_on.clear()
        if not passed and not raw:
            return
        self._input_source = source
        try:
            callback(passed, raw)
        except ExitMainLoop:
            if self._event_loop is None:
                raise
            multi = weakref.ref(self)

            def exit_main_loop() -> None:
                if (alive := multi()) is not None:
                    alive._exit_alarm = None  # pylint: disable=protected-access
                raise ExitMainLoop

            self._exit_alarm = self._event_loop.alarm(0, exit_main_loop)
        finally:
            self._input_source = None
