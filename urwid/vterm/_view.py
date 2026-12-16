# Urwid terminal emulation widget
#    Copyright (C) 2010  aszlig
#    Copyright (C) 2011  Ian Ward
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


"""The screen of :class:`Terminal`: its size, rendering and focus."""

from __future__ import annotations

import time
import typing

from urwid import event_loop
from urwid.canvas import SolidCanvas
from urwid.canvas.term import TermCanvas
from urwid.display import BaseScreen, RealTerminal
from urwid.vterm import _session
from urwid.vterm._session import _TerminalSession
from urwid.vterm._transport import TransportClosedError

if typing.TYPE_CHECKING:
    from typing import Literal


class _TerminalView(_TerminalSession):
    """The screen of :class:`Terminal`: its size, rendering, focus and the signals the screen emits."""

    _scroll_on_output: bool
    _pass_signal_keys: bool
    _scrollback: int
    _cursor_shapes: Literal["draw", "report"]
    has_focus: bool
    old_tios: tuple[bytes, bytes, bytes, bytes, bytes] | None

    @property
    def scroll_on_output(self) -> bool:
        """Whether output from the child moves a view scrolled back with :kbd:`Page Up` back to the bottom.

        Turning it on leaves a view scrolled back where it is until the child writes again.
        """
        return self._scroll_on_output

    @scroll_on_output.setter
    def scroll_on_output(self, value: bool) -> None:
        self._scroll_on_output = value
        if self.term is not None:
            self.term.scroll_on_output = value

    def get_cursor_coords(self, size: tuple[int, int]) -> tuple[int, int] | None:
        """Return where the cursor is drawn at *size* when the widget has focus.

        :returns: the ``(column, row)`` of the cursor, or ``None`` when it is not drawn:
            the child hid it, or the view is scrolled back so far that its row is not shown.
        """
        if self.term is None or not self.term.modes.visible_cursor:
            return None

        # temporarily set width/height to figure out the new cursor position
        # given the provided width/height
        orig_width, orig_height = self.term.width, self.term.height

        self.term.width = size[0]
        self.term.height = size[1]

        x, y = self.term.constrain_coords(
            self.term.term_cursor[0],
            self.term.term_cursor[1],
        )

        self.term.width, self.term.height = orig_width, orig_height

        if self.term.scrolling_up >= size[1] - y:
            return None
        return (x, y + self.term.scrolling_up)

    def beep(self) -> None:
        """Emit a "beep" signal for anything listening on this widget."""
        self._emit("beep")

    def leds(self, which: Literal["clear", "scroll_lock", "num_lock", "caps_lock"]) -> None:
        """Emit a "leds" signal asking the display to set keyboard LED state *which*."""
        self._emit("leds", which)

    def progress(self, state: Literal["normal", "error", "indeterminate", "paused"] | None, percent: int) -> None:
        """Emit a "progress" signal with the progress of a task the child set, None removing it."""
        self._emit("progress", state, percent)

    def touch_term(self, width: int, height: int) -> None:
        """Spawn the child process if needed, then resize the pty and terminal canvas to *width* by *height*.

        A start that fails is undone before its exception is raised again:

        - When no child exists yet, the widget stays not started, and the next render or key tries again.
        - When the child exists, :meth:`terminate` ends it, and no ``"closed"`` signal is sent.

        Either way the outer terminal's signal keys are restored, and no watch is left.
        """
        process_opened = not self._started and self.pid is None
        try:
            if process_opened:
                self._start_size = (width, height)
                try:
                    self.spawn()
                except TransportClosedError:
                    # whoever closed the transport ended the session; there is nothing to report
                    process_opened = False
                    self.terminate()
                    return
                # a termination requested during the start ends the session before anything is watched
                if self._consume_terminate_request():
                    return

            if self.width == width and self.height == height:
                return

            if self._unsent:
                # given by _write_unsent() between the input typed before and after it;
                # a size with no input after it yet is replaced
                place = len(self._unsent)
                if self._held_termsizes and self._held_termsizes[-1][0] == place:
                    self._held_termsizes[-1] = (place, (width, height), self._held_termsizes[-1][2])
                else:
                    self._held_termsizes.append((place, (width, height), time.monotonic()))
            else:
                self.set_termsize(width, height)

            if not self.term:
                self.term = TermCanvas(
                    width,
                    height,
                    self,
                    scroll_on_output=self._scroll_on_output,
                    term_type=self.term_type,
                    scrollback=self._scrollback,
                    cursor_shapes=self._cursor_shapes,
                )
            else:
                self.term.resize(width, height)
                if self.term.modes.in_band_resize:
                    # Sent after the size the child reads on SIGWINCH is set, as a terminal sends it.
                    # A peer without a size of its own has only this report, so one not taken is sent later.
                    self._report_size(width, height)

            self.width = width
            self.height = height

            if process_opened or self._unwatched_start:
                self._unwatched_start = False
                self.add_watch()
        except BaseException:
            if process_opened:
                self._roll_back_start()
            raise

        # a session that ended meanwhile, at a termination request or at end of file, sent "closed" already
        if self.terminated:
            return
        self._emit("resize", (width, height))

    def _roll_back_start(self) -> None:
        """Undo what a failed start did.

        :meth:`touch_term` describes what is undone.
        An error of the cleanup itself is logged and not raised,
        so the exception that made the start fail is the one the caller sees.
        """
        try:
            if self._started or self.pid is not None:
                self.terminate()
            elif self.has_focus:
                # The focused render that tried the start took the signal keys; the next one takes them again.
                self.has_focus = False
                _session.SIGNAL_KEYS.give_back(self)
        except Exception:
            self.logger.exception("Cleaning up after a failed start of the terminal failed")

    def set_title(self, title: str) -> None:
        """Emit a "title" signal with the terminal's new *title*."""
        self._emit("title", title)

    def change_focus(self, has_focus: bool) -> None:
        """Turn off the signal keys of the screen's terminals while this widget has the focus.

        The screen is the one of :attr:`main_loop`, or of the running :class:`MainLoop`.
        Without either, the keys are those of the terminal :data:`sys.stdin` is on.
        The terminals of a :class:`display.multi.Screen` are its started attached terminals, all of them,
        since input from any of them reaches this widget.
        A screen that is no terminal, such as the web display, has no keys to turn off,
        and a screen that has not started has not saved its own keys yet, so none are taken before it starts.
        When taking the keys of one terminal fails, those already taken are given back.
        Nothing changes for a widget made to leave the signal keys alone.

        :raises BaseException: the failure to take a terminal's keys, such as ``termios.error``,
            or an interrupt during it.
            A failure to give back the keys already taken is added to it as a note.
        :raises Exception: the failure to give a terminal its keys back as the widget loses the focus.
        :raises ExceptionGroup: the failures, when more than one terminal could not get its keys back.
        """
        if self.terminated:
            return

        focus_changed = has_focus != self.has_focus
        self.has_focus = has_focus

        if self.term is not None:
            self.term.has_focus = has_focus
            self.term.set_term_cursor()

        if not focus_changed or not self._pass_signal_keys:
            return

        if not has_focus:
            _session.SIGNAL_KEYS.give_back(self)
            return
        # the keys belong to the terminal the screen reads, found through the loop the widget is drawn under
        loop = (
            self.main_loop if isinstance(self.main_loop, event_loop.MainLoop) else event_loop.get_running_loop_or_none()
        )
        if loop is None:
            self.old_tios = _session.SIGNAL_KEYS.take(self, None)
            return
        screen = loop.screen
        if isinstance(screen, BaseScreen):
            # a protected member of the display package, which urwid.vterm is part of
            terminals = screen._real_terminals()  # pylint: disable=protected-access
        else:
            # a screen of another kind is a terminal by its class alone
            terminals = (screen,) if isinstance(screen, RealTerminal) and screen.started else ()
        try:
            for index, terminal in enumerate(terminals):
                saved = _session.SIGNAL_KEYS.take(self, terminal)
                if index == 0:
                    self.old_tios = saved
        except BaseException as exc:
            # no terminal is left without its keys by a focus change that failed
            try:
                _session.SIGNAL_KEYS.give_back(self)
            except Exception as failed:  # noqa: BLE001  # the take's failure is the one raised
                exc.add_note(f"Giving back the signal keys already taken failed too: {failed!r}")
            raise

    def render(self, size: tuple[int, int], focus: bool = False) -> TermCanvas | SolidCanvas:  # type: ignore[override]
        """Resize the terminal to *size*, read any pending child output, and return the terminal canvas.

        A widget terminated before it made its canvas, by :meth:`terminate` or by a failed start, renders blank.
        """
        if not self._consume_terminate_request():
            self.change_focus(focus)

            width, height = size
            self.touch_term(width, height)

        if not self.terminated:
            self._read_display()

            if self.main_loop is None:
                running = event_loop.get_running_loop_or_none()
                if self._watch_loop is not None and (
                    running is None
                    or running is not self._watch_loop
                    or running._activation is not self._watch_activation  # pylint: disable=protected-access
                ):
                    self.remove_watch()
                self.add_watch()
                # add_watch() ends the session when a termination request is waiting
                if self._watch_loop is None and not self.terminated:
                    self.wait_and_feed(0)
            self._write_unsent()

        if self.term is None:
            return SolidCanvas(" ", *size)
        return self.term
