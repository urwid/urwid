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

"""The view of :class:`Screen`: its size, and drawing it on each attached screen."""

from __future__ import annotations

import typing
import weakref

from urwid import util
from urwid.canvas import CanvasCombine, CanvasJoin, CompositeCanvas, SolidCanvas

from ._attached import _AttachedScreens

if typing.TYPE_CHECKING:
    from collections.abc import Callable

    from urwid.canvas import Canvas
    from urwid.display.common import (
        BaseScreen,
    )
    from urwid.event_loop import EventLoop
    from urwid.util import StoppingContext

    from ._attached import _Input

    _InputCallback = Callable[[list[_Input], list[int]], typing.Any]


# drawn outside the view on a larger screen, as tmux does
_MIDDLE_DOT: typing.Final = "·"


class _Shown(typing.NamedTuple):
    """The part of the view one attached screen was drawn with last, in view coordinates."""

    left: int
    top: int
    cols: int
    rows: int


def _is_unsized(screen: BaseScreen) -> bool:
    """Return whether *screen* is a multi-screen none of whose own screens sets its size.

    A subclass that overrides :meth:`Screen.get_cols_rows` sets its size itself, so it is never unsized.
    """
    return (
        isinstance(screen, _MultiScreenView)
        and type(screen).get_cols_rows is _MultiScreenView.get_cols_rows
        and not screen._set_sizes()  # pylint: disable=protected-access  # the same class, one level down
    )


class _MultiScreenView(_AttachedScreens):
    """The view of :class:`Screen`: its size, and drawing it on each attached screen."""

    _size: tuple[int, int]
    _fill: str | None
    _size_ignored: set[BaseScreen]
    _callback: _InputCallback | None
    _event_loop: EventLoop | None
    _failed_stop: BaseScreen | None
    _last: tuple[tuple[int, int], Canvas] | None
    _resize_alarm: typing.Any
    _resize_notifiers: tuple[Callable[[], None], ...]
    _resize_passed: tuple[int, int] | None
    _shown: dict[BaseScreen, _Shown]
    _exit_alarm: typing.Any

    def view_origin(
        self,
        screen: BaseScreen,
        screen_size: tuple[int, int],
        size: tuple[int, int],
        canvas: Canvas,
    ) -> tuple[int, int]:
        """Return the top left corner of the part of the view that a screen smaller than the view shows.

        The default is the top left corner of the view.
        A subclass may follow the cursor or :attr:`~urwid.Canvas.focus_area` instead.
        The corner returned is moved inside the view.

        :param screen: the attached screen being drawn.
        :param screen_size: its ``(cols, rows)``; at least one is smaller than the view's.
        :param size: the view's ``(cols, rows)``.
        :param canvas: the view.
        :returns: ``(left, top)`` in the view's columns and rows.
        """
        return 0, 0

    def start(self, *args: typing.Any, **kwargs: typing.Any) -> StoppingContext:
        """Start this screen and every attached screen, as :meth:`BaseScreen.start`.

        Each attached screen starts with the arguments its own last start recorded.

        :raises TypeError: arguments were given, which would mean something else to each screen.
            Nothing is recorded, so a later start without arguments is not refused.
        :raises Exception: the failure to start a screen, which :meth:`screen_failed` raises again by default.
        """
        if args or kwargs:
            raise TypeError("a multi-screen starts each screen as that screen was started last: give no arguments")
        return super().start()

    def _start(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Start every attached screen, each with the arguments its own last start recorded."""
        try:
            with self._checking():
                for screen in tuple(self._screens):
                    try:
                        screen.start()
                        if screen in self._read_only:
                            # also a nested multi-screen, which tells of no start
                            screen.set_mouse_tracking(False)
                    except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                        self._failed(screen, exc)
        finally:
            self._screens_changed()

    def _stop(self) -> None:
        """Stop every attached screen, also after one of them failed.

        The errors are raised once every screen was tried.

        :raises Exception: the one error :meth:`screen_failed` raised again.
        :raises ExceptionGroup: the errors, when more than one screen failed.
        """
        errors: list[Exception] = []
        with self._checking():
            for screen in tuple(self._screens):
                if not screen.started:
                    continue
                try:
                    screen.stop()
                except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                    self._failed_stop = screen
                    try:
                        self._failed(screen, exc)
                    except Exception as raised:  # noqa: BLE001  # every screen gets its stop first
                        errors.append(raised)
                    finally:
                        self._failed_stop = None
        if len(errors) == 1:
            raise errors[0]
        if errors:
            raise ExceptionGroup("screens failed to stop", errors)

    def get_cols_rows(self) -> tuple[int, int]:
        """Return the view's ``(cols, rows)``.

        They are the smallest columns and rows of the attached screens that are started,
        except those attached with ``ignore_size``.
        A screen that reports 0 columns or 0 rows, such as a terminal without a window size, is left out.
        An attached multi-screen is left out while none of its own screens sets its size,
        unless it overrides this method.
        With none left, the view keeps the size the main loop last learned:
        the size of the last ``"window resize"`` passed since the last frame, or else the size of that frame.
        Before the first frame, it is the size this screen was made with.
        A screen that fails to give its size goes to :meth:`screen_failed`, and is left out when that returns.

        :raises Exception: the failure to read a screen's size, which :meth:`screen_failed` raises again by default.
        """
        if sizes := self._set_sizes():
            return min(cols for cols, _rows in sizes), min(rows for _cols, rows in sizes)
        if self._resize_passed is not None:
            return self._resize_passed
        return self._size if self._last is None else self._last[0]

    def _set_sizes(self) -> list[tuple[int, int]]:
        """Return the sizes of the attached screens that set the view's size.

        They are the screens :meth:`get_cols_rows` counts.
        A multi-screen none of whose own screens sets its size is not one of them.
        A screen that fails to give its size goes to :meth:`screen_failed`, and is left out when that returns.

        :raises Exception: the failure to read a screen's size, which :meth:`screen_failed` raises again by default.
        """
        sizes: list[tuple[int, int]] = []
        with self._checking():
            for screen in tuple(self._screens):
                if not screen.started or screen in self._size_ignored:
                    continue
                try:
                    if _is_unsized(screen):
                        continue
                    size = screen.get_cols_rows()
                except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                    self._failed(screen, exc)
                    continue
                if 0 not in size:
                    sizes.append(size)
        return sizes

    def erase_frame(self) -> None:
        """Erase the frame of every attached screen that is started and has ``erase_frame()``.

        A screen that draws in the normal buffer, such as the raw display without the alternate buffer,
        then leaves its terminal as it was before the frame, ready to be handed to another program.
        A failure on a screen goes to :meth:`screen_failed`.

        :raises Exception: the failure to erase a screen's frame, which :meth:`screen_failed` raises again by default.
        """
        with self._checking():
            for screen in tuple(self._screens):
                erase_frame = getattr(screen, "erase_frame", None)
                if not screen.started or erase_frame is None:
                    continue
                try:
                    erase_frame()
                except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                    self._failed(screen, exc)

    def notify_resize(self) -> None:
        """Tell every attached screen that has ``notify_resize()`` that its terminal's size may have changed.

        Call it from any thread or from a signal handler, such as the program's own ``SIGWINCH`` handler.
        It only calls those screens' ``notify_resize()``, which record the resize for their own input loop.
        """
        for notify in self._resize_notifiers:
            notify()

    def _update_resize_notifiers(self) -> None:
        """Record the ``notify_resize()`` of the attached screens that have it, for :meth:`notify_resize`."""
        self._resize_notifiers = tuple(
            typing.cast("typing.Any", screen).notify_resize
            for screen in self._screens
            if hasattr(screen, "notify_resize")
        )

    def draw_screen(self, size: tuple[int, int], canvas: Canvas) -> None:
        """Draw *canvas*, the view, on every attached screen that is started, fitted to that screen's size.

        A screen that reports 0 columns or 0 rows is not drawn.
        It is drawn again from the first frame after it reports a size.
        A failure on a screen goes to :meth:`screen_failed`.
        When the view's size now differs from *size*, as after an attached screen was started on its own,
        the new size is reported to the main loop.

        .. important::
            An override calls ``super().draw_screen()``.
            This method records the last frame, which the resize reports and the screens attached later depend on.
            Without it, no ``"window resize"`` reaches the main loop.

        :raises Exception: the failure to draw a screen, which :meth:`screen_failed` raises again by default.
        """
        # a screen whose start sends no INPUT_DESCRIPTORS_CHANGED is picked up here
        self._screens_changed()
        self._last = (size, canvas)
        self._resize_passed = None
        with self._checking():
            for screen in tuple(self._screens):
                if not screen.started:
                    continue
                try:
                    self._draw_on(screen, size, canvas)
                except Exception as exc:  # noqa: BLE001  # the policy is screen_failed()'s
                    self._failed(screen, exc)
        if self.get_cols_rows() != size:
            self._report_resize()

    def _draw_on(self, screen: BaseScreen, size: tuple[int, int], canvas: Canvas) -> None:
        """Draw the view *canvas* of *size* on *screen*, fitted to the size *screen* reports now.

        Nothing is drawn on a screen that reports 0 columns or 0 rows, and its mouse events are dropped.
        An attached multi-screen none of whose own screens sets its size is drawn at *size*, which it then keeps.
        """
        cols, rows = size
        screen_size = screen_cols, screen_rows = size if _is_unsized(screen) else screen.get_cols_rows()
        if 0 in screen_size:
            self._shown[screen] = _Shown(0, 0, 0, 0)
            return
        if screen_size == size:
            self._shown[screen] = _Shown(0, 0, cols, rows)
            screen.draw_screen(size, canvas)
            return
        shown_cols, shown_rows = min(cols, screen_cols), min(rows, screen_rows)
        left = top = 0
        if shown_cols < cols or shown_rows < rows:
            left, top = self.view_origin(screen, screen_size, size, canvas)
            left = max(0, min(left, cols - shown_cols))
            top = max(0, min(top, rows - shown_rows))
        fitted = CompositeCanvas(canvas)
        if shown_cols < cols:
            fitted.pad_trim_left_right(-left, -(cols - shown_cols - left))
        if shown_rows < rows:
            fitted.pad_trim_top_bottom(-top, -(rows - shown_rows - top))
        # a trim moves the cursor and keeps one that ends outside the part shown
        if (cursor := fitted.cursor) is not None and not (0 <= cursor[0] < shown_cols and 0 <= cursor[1] < shown_rows):
            fitted.cursor = None
        fill = self._fill_character()
        if shown_cols < screen_cols:
            right = SolidCanvas(fill, screen_cols - shown_cols, shown_rows)
            fitted = CanvasJoin([(fitted, None, True, shown_cols), (right, None, False, screen_cols - shown_cols)])
        if shown_rows < screen_rows:
            below = SolidCanvas(fill, screen_cols, screen_rows - shown_rows)
            fitted = CanvasCombine([(fitted, None, True), (below, None, False)])
        self._shown[screen] = _Shown(left, top, shown_cols, shown_rows)
        screen.draw_screen(screen_size, fitted)

    def _fill_character(self) -> str:
        """Return the fill character.

        It is chosen at each draw, since the target encoding can change after construction.
        """
        if self._fill is not None:
            return self._fill
        try:
            _MIDDLE_DOT.encode(util.get_encoding())
        except (UnicodeEncodeError, LookupError):
            return "."
        return _MIDDLE_DOT

    def _take_size_change(self) -> bool:
        """Return whether a ``"window resize"`` is due now.

        A resize that is due is recorded as passed.
        It is due when the view's size differs from the size the main loop last learned:
        the size of the last resize passed since the last frame, or else the size of that frame.
        None is due before the first frame or while stopped: the main loop reads the size for both.
        """
        if self._last is None or not self.started:
            return False
        known = self._resize_passed if self._resize_passed is not None else self._last[0]
        if (size := self.get_cols_rows()) == known:
            return False
        self._resize_passed = size
        return True

    def _report_resize(self) -> None:
        """Report a change of the view's size from an alarm.

        The main loop gets a ``"window resize"`` when one is due by :meth:`_take_size_change`,
        and none while an end of the main loop is pending.
        A draw follows an alarm, so the new size is drawn.
        """
        if self._event_loop is None or self._callback is None or self._resize_alarm is not None:
            return
        multi = weakref.ref(self)

        def report() -> None:
            if (alive := multi()) is None:
                return
            # pylint: disable=protected-access  # the screen's own alarm, kept off the screen for the weak reference
            alive._resize_alarm = None
            callback = alive._callback
            if callback is not None and alive._exit_alarm is None and alive._take_size_change():
                callback(["window resize"], [])

        self._resize_alarm = self._event_loop.alarm(0, report)
