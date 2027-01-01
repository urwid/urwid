# Urwid raw display module
#    Copyright (C) 2004-2009  Ian Ward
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


"""Direct terminal UI implementation."""

from __future__ import annotations

import contextlib
import ctypes
import functools
import logging
import os
import select
import selectors
import signal
import sys
import threading
import time
import typing
from ctypes import byref
from ctypes.wintypes import DWORD

from urwid import _socketpair, signals

from . import _raw_display_base, _win32, escape
from .common import INPUT_DESCRIPTORS_CHANGED, InputClosedError

# milliseconds the console reader waits for input before checking whether it has to stop
_INPUT_POLL_MS = 100
# characters read of the console title: the console API limits a title to 64 KiB
_TITLE_BUFFER_SIZE = 32768

if typing.TYPE_CHECKING:
    import socket
    from collections.abc import Callable

    from urwid.event_loop import EventLoop

    _MouseInput = tuple[str, int, int, int]
    _CursorPosition = tuple[typing.Literal["cursor position"], int, int]
    _ColorSchemeReport = tuple[typing.Literal["color scheme"], typing.Literal["dark", "light"]]
    _DecodedInput = list[str | _MouseInput | _CursorPosition | _ColorSchemeReport]


class Screen(_raw_display_base.Screen):
    """Raw screen backend that drives a real Windows console."""

    _term_input_file: socket.socket
    # Only set for the socket pair created here: an input given by the caller is fed by the caller.
    _send_input: socket.socket | None = None

    def __init__(
        self,
        input: socket.socket | None = None,  # noqa: A002
        output: _raw_display_base.TextWriter = sys.stdout,
        bracketed_paste_mode: bool | None = None,
        focus_reporting: bool | None = None,
        extended_keys: bool = False,
        *,
        in_band_resize: bool | None = None,
        alternate_scroll: bool | None = None,
        underline_styles: bool | None = None,
        alternate_buffer: bool = True,
        erase_on_exit: bool = False,
        install_signal_handlers: bool = True,
        color_scheme_reporting: bool | None = False,
        mouse_pixels: bool = False,
    ) -> None:
        """Initialize a screen that directly prints escape codes to an output terminal.

        :param input: the socket the console input is read from.
            None (default) creates a socket pair and forwards the console input into it.
        :param output: the terminal output, which the escape codes are written to.
        :param bracketed_paste_mode: enable bracketed paste (`begin`/`end paste` keystrokes).
            None (default) auto-detects via DECRQM and enables it once confirmed supported;
            pass True/False to force it without probing.
        :param focus_reporting: enable focus reporting (`focus in`/`focus out` keystrokes).
            None (default) auto-detects via DECRQM and enables it once confirmed supported;
            pass True/False to force it without probing.
        :param extended_keys: report the keys the legacy encodings cannot tell apart, such as ``'ctrl enter'``
            and ``'ctrl i'`` apart from ``'tab'``, through the keyboard protocol the terminal supports.
            Ctrl+C and Ctrl+Z then arrive as keys instead of signals; see :ref:`extended-keys`.
        :param in_band_resize: accepted for the same arguments as on POSIX, with no effect:
            the console reports every resize in order with the keys itself; see :ref:`in-band-resize`.
        :param alternate_scroll: whether the terminal sends the mouse wheel as cursor up and down keys
            while the screen runs (DEC private mode 1007), which it does only on the alternate screen
            and while the screen does not track the mouse.
            None (default) leaves the terminal's own setting.
            True/False set the mode when the screen starts,
            and the state the terminal reported is set back when it stops; without a report the mode stays as set.
        :param underline_styles: draw the underline styles and the underline colors of the display attributes;
            without them an underline is drawn single and in the text color.
            None (default) detects them by the terminfo entry of ``TERM``,
            and turns them on when the terminal's reply to a capability or version query shows them;
            pass True/False to force it.
        :param alternate_buffer: draw on the terminal's alternate screen, which the stop leaves again,
            so what was printed before the start is shown unchanged after it.
            False draws in the normal buffer, below what was printed before the start.
            A :meth:`start` that is given ``alternate_buffer`` uses its value instead,
            and so does every later start without it; see :ref:`raw-screen-buffer`.
        :param erase_on_exit: in the normal buffer, erase the last frame when the screen stops,
            so the cursor is left on the frame's first row.
            False (default) leaves the last frame on the terminal and the cursor below it.
            A hand-over to another program erases the frame either way; see :meth:`erase_frame`.
        :param color_scheme_reporting: report whether the terminal's colours are dark or light
            (``('color scheme', 'dark')`` or ``('color scheme', 'light')`` in the input), also when they change
            (DEC private mode 2031); see :ref:`color-scheme`.
            False (default) leaves the mode off.
            None auto-detects via DECRQM and enables it once confirmed supported;
            True enables it without probing.
        :param mouse_pixels: read the mouse position in pixels where the terminal reports it
            (DEC private mode 1016), so each mouse event is a :class:`~urwid.display.PixelMouseEvent`
            with the position of the pointer inside its cell; see :ref:`mouse-pixels`.
            The mode is turned on only when the terminal reports it, and only while the cell size is known.
            False (default) reads cells, as every mouse event does.
        :param install_signal_handlers: accepted with no effect, so code that passes it to the POSIX screen also runs
            here. This screen installs no signal handler, starts in any thread,
            and learns about a resize from the console reader thread.
            It installs a console control handler instead, while it runs on a console, unless this is False:
            when Ctrl+Break, or Ctrl+C the application left to Windows, ends the process, the handler first restores
            the console, which no stop does then.
            The handler is Python code, so while it is installed these keys wait for the GIL:
            C code that holds it for long, such as a runaway regular expression, delays them until it returns.
        """
        del in_band_resize  # the console implements no mode 2048 to turn on
        # Windows has no SIGWINCH and no SIGTSTP; the flag decides the console control handler
        self._install_control_handler = install_signal_handlers
        # the console input the last reader took and could not send before it stopped, sent first by the next one,
        # and the first half of a UTF-16 pair it read last, which the next one joins with the second half
        self._unsent_input = b""
        self._held_surrogate = ""
        if input is None:
            input, self._send_input = _socketpair.socketpair()  # noqa: A001
            # a reader never waits on a full pair, so a stop is not held up by input the application does not read
            self._send_input.setblocking(False)

        super().__init__(
            input,
            output,
            bracketed_paste_mode=bracketed_paste_mode,
            focus_reporting=focus_reporting,
            extended_keys=extended_keys,
            alternate_scroll=alternate_scroll,
            underline_styles=underline_styles,
            alternate_buffer=alternate_buffer,
            erase_on_exit=erase_on_exit,
            color_scheme_reporting=color_scheme_reporting,
            mouse_pixels=mouse_pixels,
        )
        # the console title before set_title() changed it, read through the console API
        self._saved_title: str | None = None
        # The console reader writes a resize into the input socket it owns; a caller's own socket carries none.
        self._in_band_resize = self._send_input is not None
        # The console implements no mode 2048, so it is not queried: the console reader is what sends the reports.
        self.modes.in_band_resize = False
        # A start failed before writing to a console without VT processing, so _stop() must not write escape sequences.
        self._console_without_vt = False
        # the console control handler registered while the console modes are changed, kept alive here for the console
        self._control_handler: typing.Any = None

    _dwOriginalOutMode: DWORD | None = None
    _dwOriginalInMode: DWORD | None = None
    _console_mode_active: bool = False

    def _is_real_terminal(self) -> bool:
        """Whether stdin/stdout are a real console with VT mode negotiated in `_start()`.

        The base implementation checks `os.isatty` on the input file descriptor, which is wrong
        here: `_input_fileno()` is a socket from `socket.socketpair()`, fed by `ReadInputThread`
        reading the real console, not the console handle itself.
        """
        return self._console_mode_active

    def _save_title(self) -> None:
        """Save the console title through the console API.

        The Windows console has no title stack.
        A title read as empty is not saved, as the console API reports a failed read the same way.
        Outside a console, the title is saved on the terminal's title stack.
        """
        if not self._console_mode_active:
            super()._save_title()
            return
        title = ctypes.create_unicode_buffer(_TITLE_BUFFER_SIZE)
        self._saved_title = title.value if _win32.GetConsoleTitleW(title, len(title)) else None

    def _restore_saved_title(self) -> None:
        """Give the console back the title :meth:`_save_title` read, if it read one."""
        if not self._console_mode_active:
            super()._restore_saved_title()
            return
        saved_title, self._saved_title = self._saved_title, None
        if saved_title is not None:
            _win32.SetConsoleTitleW(saved_title)

    def _saved_title_sequence(self) -> str:
        """Return what gives the terminal back its saved title; a console's title comes back through the console API."""
        return "" if self._console_mode_active else super()._saved_title_sequence()

    def stop_sequence(self) -> str:
        """Return the escape sequences :meth:`stop` would write now, ``""`` on a console without VT processing.

        :returns: the sequences; see :meth:`urwid.display.raw.Screen.stop_sequence`.
        """
        return "" if self._console_without_vt else super().stop_sequence()

    def _in_band_resize_restore_sequence(self) -> str:
        """Return nothing: the console reader reports resizes, and the screen never sets the terminal's mode 2048."""
        return ""

    def _write_title(self, title: str) -> None:
        """Set the console title through the console API.

        The Windows console ignores a title sequence of 255 characters or more, and the API has no such limit.
        """
        if not self._console_mode_active:
            super()._write_title(title)
            return
        _win32.SetConsoleTitleW(title)

    def _start(  # pylint: disable=keyword-arg-before-vararg
        self,
        alternate_buffer: bool | None = None,
        *args: typing.Any,
        **kwargs: typing.Any,
    ) -> None:
        """
        Initialize the screen and input mode.

        :param alternate_buffer: use the alternate screen buffer; None uses the setting the screen was made with.
            The switch is not sent to a terminal that reported it has no alternate screen.
        :param args: not supported; any value raises :exc:`TypeError`.
        :param kwargs: not supported; any value raises :exc:`TypeError`.
        :raises TypeError: unexpected positional or keyword arguments were given.
        :raises RuntimeError: the console mode could not be set.
        :raises OSError: the console refused the kept signal key.
        """
        if alternate_buffer is None:
            alternate_buffer = self._use_alternate_buffer
        self._start_complete = False
        handle_out = _win32.GetStdHandle(_win32.STD_OUTPUT_HANDLE)
        handle_in = _win32.GetStdHandle(_win32.STD_INPUT_HANDLE)
        original_out_mode = DWORD(0)
        original_in_mode = DWORD(0)
        # Read before anything can fail: until VT processing is enabled below,
        # undoing a failed start must not write escape sequences that such a console prints as text.
        output_is_console = bool(_win32.GetConsoleMode(handle_out, byref(original_out_mode)))
        self._console_without_vt = output_is_console and not (
            original_out_mode.value & _win32.ConsoleOutputMode.ENABLE_VIRTUAL_TERMINAL_PROCESSING
        )

        if args or kwargs:
            raise TypeError(f"start() got unexpected arguments: {args=!r}, {kwargs=!r}")

        # The console mode comes first: a console that cannot enable VT processing would print escape sequences as text.
        # The standard handles are not consoles when the process runs detached or with redirected streams.
        # In that case there is no console mode to negotiate, same as a POSIX terminal which is not a tty.
        if output_is_console and _win32.GetConsoleMode(handle_in, byref(original_in_mode)):
            dword_out_mode = DWORD(
                original_out_mode.value
                | _win32.ConsoleOutputMode.ENABLE_VIRTUAL_TERMINAL_PROCESSING
                | _win32.ConsoleOutputMode.DISABLE_NEWLINE_AUTO_RETURN
            )
            dword_in_mode = DWORD(
                original_in_mode.value
                | _win32.ConsoleInputMode.ENABLE_WINDOW_INPUT
                | _win32.ConsoleInputMode.ENABLE_VIRTUAL_TERMINAL_INPUT
            )

            if not (ok := _win32.SetConsoleMode(handle_out, dword_out_mode)):
                raise RuntimeError(f"ConsoleMode set failed for output. Err: {ok!r}")

            # Saved before the input mode is set: undoing a failed start sets the output mode back and checks it.
            self._dwOriginalOutMode = original_out_mode
            self._dwOriginalInMode = original_in_mode
            self._console_mode_active = True

            if not (ok := _win32.SetConsoleMode(handle_in, dword_in_mode)):
                raise RuntimeError(f"ConsoleMode set failed for input. Err: {ok!r}")

            # the stop sets the whole input mode back, the processed input of Ctrl+C included
            self._set_kept_signal_keys()

            if self._install_control_handler:
                handler = _win32.PHANDLER_ROUTINE(self._on_console_control)
                if _win32.SetConsoleCtrlHandler(handler, True):
                    self._control_handler = handler
                else:
                    self.logger.debug("The console control handler could not be registered")

        # from the first escape sequence written on, a stop writes the ones that undo it
        self._console_without_vt = False

        if alternate_buffer:
            # A terminal that reported no alternate screen on an earlier start ignores the switch, and the frames are
            # drawn the same either way.
            if self.modes.alternate_buffer is not False:
                self.write(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.enable_seq)
            self._rows_used = None
        else:
            self._rows_used = 0
        # the first frame of this run starts on the cursor's row, not on the row an earlier run left it on
        self._cy = 0
        self._frame_terminal_cols = None
        self._frame_terminal_rows = None
        # this run's frame starts on another row; a reply to an earlier run's request can still arrive, and is ignored
        self._frame_origin = None
        self._origin_requests_lost = 0
        for request in self._origin_requests.values():
            # its reply can be discarded by the stop or read by another program, which is not the terminal's loss
            request.state = _raw_display_base._OriginRequestState.LOST  # pylint: disable=protected-access  # same package
        # Set as soon as the buffer is actually switched, not after: _stop() (e.g. from cleanup
        # after a later exception in this method) has to know to restore the normal buffer.
        self._alternate_buffer = alternate_buffer

        self._start_input_thread()
        self._detect_terminal_modes()

        if self.modes.bracketed_paste:
            self.write(escape.PrivateMode.BRACKETED_PASTE.enable_seq)

        if self.modes.focus_reporting:
            self.write(escape.PrivateMode.FOCUS_REPORTING.enable_seq)

        if self.modes.color_scheme_reporting:
            self.write(self._PRIVATE_MODE_ENABLE_SEQUENCE["color_scheme_reporting"])

        self._write_alternate_scroll(restore=False)
        self._enable_keyboard_protocol()
        self._show_title()
        self._show_progress()

        signals.emit_signal(self, INPUT_DESCRIPTORS_CHANGED)
        # restore mouse tracking to previous state
        self._mouse_tracking(self._mouse_tracking_enabled)

        # The bottom row of an earlier run follows a resize made while the screen was stopped.
        # A subclass with its own get_cols_rows() sets it there, as the size this screen reads may not be its size.
        if self.maxrow is not None and type(self).get_cols_rows is Screen.get_cols_rows:
            self.maxrow = self._read_cols_rows()[1]
        self._start_complete = True

        super()._start()  # type: ignore[safe-super]

    def __del__(self) -> None:
        # the console keeps only a pointer to the handler, which must not outlive this object
        self._remove_control_handler()
        if self._send_input is not None:  # the socket pair was created here, so it is closed here
            self._send_input.close()
            self._term_input_file.close()
        super().__del__()

    def _stop(self) -> None:
        """
        Restore the screen.

        :raises RuntimeError: the original console mode could not be restored.
        :raises OSError: writing to the output failed; the reader is stopped and the console modes are set back first.
        """
        try:
            # a start that did not enable VT processing wrote nothing, and the console would print these as text
            if not self._console_without_vt:
                self.clear()

                if self.modes.bracketed_paste:
                    self.write(escape.PrivateMode.BRACKETED_PASTE.disable_seq)

                if self.modes.focus_reporting:
                    self.write(escape.PrivateMode.FOCUS_REPORTING.disable_seq)

                if self.modes.color_scheme_reporting:
                    self.write(escape.PrivateMode.COLOR_SCHEME_REPORTING.disable_seq)

                self._write_alternate_scroll(restore=True)

                # before the alternate screen is left: the kitty keyboard flags are kept per screen
                self._disable_keyboard_protocol()

                # before the last writes, so keys typed meanwhile stay in the console for whatever reads it next
                self._stop_input_thread()

                self._stop_restore_palette()
                # before the console mode is restored: the title is saved through the console API while it is active
                self._restore_title()
                self._remove_progress()
                self._restore_cursor_shape()
                self._stop_mouse_restore_buffer()
        finally:
            self._console_without_vt = False
            # the reader is stopped and the console modes are set back also when a step above failed
            self._stop_input_thread()
            self._remove_control_handler()
            self._restore_console_modes()

        super()._stop()  # type: ignore[safe-super]

    def _remove_control_handler(self) -> None:
        """Unregister the console control handler the start registered."""
        if self._control_handler is not None:
            _win32.SetConsoleCtrlHandler(self._control_handler, False)
            self._control_handler = None

    def _on_console_control(self, event: int) -> int:
        """Restore the console before Ctrl+Break, or Ctrl+C, ends the process.

        Windows calls it on a thread of its own, at once, while the screen may be writing on another thread.
        Python ends the process on Ctrl+Break unless the application handles ``SIGBREAK``, and on Ctrl+C when it set
        ``SIGINT`` back to ``SIG_DFL``. No stop runs then, so the console would keep the modes of the screen:
        the mouse and keys would arrive as escape sequences.
        It writes the sequences that undo them straight to the output and sets the console modes back.
        It does nothing for another event, or while Python handles the signal and the screen keeps running.

        Known limits, as the process ends right after:

        - A frame the screen writes between the reset and the end can show up on the restored console.
        - A handler that keeps the process running but that Python does not know of, such as one an extension
          registered, leaves the screen running on a restored console.

        :returns: 0 on every path, so that the next handler, the one that ends the process, runs.
        """
        try:
            self._restore_before_exit(event)
        except Exception:  # an exception here would leave the value Windows reads undefined
            self.logger.debug("The console could not be restored before the process ends", exc_info=True)
        return 0

    def _restore_before_exit(self, event: int) -> None:
        """Restore the console for :meth:`_on_console_control` when Python leaves *event* to end the process."""
        if sys.platform == "win32":  # SIGBREAK exists only there
            signal_number = {
                _win32.ConsoleControlEvent.CTRL_C_EVENT: signal.SIGINT,
                _win32.ConsoleControlEvent.CTRL_BREAK_EVENT: signal.SIGBREAK,
            }.get(event)
        else:
            signal_number = None
        if signal_number is None or signal.getsignal(signal_number) != signal.SIG_DFL:
            return
        # pylint: disable-next=protected-access  # same package
        remove_progress = _raw_display_base._PROGRESS_REMOVE if self._progress_shown else ""
        # pylint: disable-next=protected-access  # same package
        reset_cursor_shape = _raw_display_base._CURSOR_SHAPE_RESET if self._drawn_cursor_shape else ""
        reset = [
            "\x18",  # CAN: ends a sequence the screen was writing when the event came
            escape.HYPERLINK_CLOSE if self._terminal_properties.hyperlinks else "",
            escape.SI,  # a frame drawn in a legacy encoding can stop after its shift out
            f"{escape.CSI}0m",  # the default attributes
            escape.MOUSE_TRACKING_OFF,
            escape.PrivateMode.BRACKETED_PASTE.disable_seq if self.modes.bracketed_paste else "",
            escape.PrivateMode.FOCUS_REPORTING.disable_seq if self.modes.focus_reporting else "",
            escape.PrivateMode.COLOR_SCHEME_REPORTING.disable_seq if self.modes.color_scheme_reporting else "",
            escape.KITTY_KEYBOARD_POP if self._keyboard_protocol_enabled == "kitty" else "",
            (
                escape.set_modify_other_keys(self._modify_other_keys_reported)
                if self._keyboard_protocol_enabled == "modify other keys"
                else ""
            ),
            remove_progress,
            reset_cursor_shape,
            escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.disable_seq if self._alternate_buffer else "",
            escape.SHOW_CURSOR,
        ]
        # an output without a descriptor gets no sequences, and the console modes are still set back
        if isinstance(output := self._term_output_file, _raw_display_base.SupportsFileno):
            os.write(output.fileno(), "".join(reset).encode("ascii"))
        self._restore_console_modes()

    def _restore_console_modes(self) -> None:
        """Set back the console modes saved by the start.

        :raises RuntimeError: a console mode could not be set back.
        """
        if self._dwOriginalOutMode is None or self._dwOriginalInMode is None:
            return
        handle_out = _win32.GetStdHandle(_win32.STD_OUTPUT_HANDLE)
        handle_in = _win32.GetStdHandle(_win32.STD_INPUT_HANDLE)

        # both modes are set before either failure is raised, so a failed output mode leaves no input mode behind
        out_ok = _win32.SetConsoleMode(handle_out, self._dwOriginalOutMode)
        in_ok = _win32.SetConsoleMode(handle_in, self._dwOriginalInMode)
        if not out_ok:
            raise RuntimeError(f"ConsoleMode set failed for output. Err: {out_ok!r}")
        if not in_ok:
            raise RuntimeError(f"ConsoleMode set failed for input. Err: {in_ok!r}")

        self._dwOriginalOutMode = None
        self._dwOriginalInMode = None
        self._console_mode_active = False

    def unhook_event_loop(self, event_loop: EventLoop) -> None:
        """Remove any hooks added by hook_event_loop."""
        for handle in self._current_event_loop_handles:
            event_loop.remove_watch_file(handle)

        if self._input_timeout is not None:
            event_loop.remove_alarm(self._input_timeout)
            self._input_timeout = None

        self._cancel_status_reply_alarm()

    def hook_event_loop(
        self,
        event_loop: EventLoop,
        callback: Callable[[_DecodedInput, list[int]], typing.Any],
    ) -> None:
        """Register the given callback with the event loop, to be called with new input whenever it's available.

        The callback should be passed a list of processed keys and a list of unprocessed keycodes.

        Subclasses may wish to use parse_input to wrap the callback.

        .. deprecated:: 5.0
            A subclass that defines ``get_input_nonblocking()`` is still polled through it.
            Override :meth:`get_available_raw_input` instead. This API will be removed in version 7.0.
        """
        if self._started:  # a stopped screen has no input to read, and the next console user must get it
            self._start_input_thread()

        if hasattr(self, "get_input_nonblocking"):
            wrapper = self._make_legacy_input_wrapper(event_loop, callback)
        else:

            @functools.wraps(callback)
            def wrapper() -> tuple[list[str], typing.Any] | None:
                return self.parse_input(event_loop, callback, self.get_available_raw_input())

        fds = self.get_input_descriptors()
        handles = [event_loop.watch_file(fd if isinstance(fd, int) else fd.fileno(), wrapper) for fd in fds]
        self._current_event_loop_handles = handles

    _input_thread: ReadInputThread | None = None

    def _start_input_thread(self) -> None:
        """Start the background console reader, if it isn't already running."""
        if self._input_thread is not None or self._send_input is None:
            return
        # A window resized while the screen was stopped sent no event: report it before the next draw.
        window = self._console_window_size()
        status_reply = False
        if window is not None and self._last_cols_rows not in {None, window}:
            # Keys typed before the start can still wait in the console input buffer, which the reader has not read.
            # The reader writes a status reply after them, and the resize goes where the reply is.
            # The rest of a sequence already read is from before the stop, and keeps the resize after the input.
            status_reply = not self._partial_codes
            self._resize_at_status_reply = status_reply
            if status_reply:
                self._status_requests.append(time.monotonic())
            # An unreported resize of an earlier run is this resize, not a second one after the input.
            self._resized = not status_reply
            self._wake_input_loop()
        # Console events are only translated for the input socket owned by this screen. signum is
        # left at its default (_raw_display_base._SIGWINCH): this class runs on Windows only,
        # which has no real SIGWINCH to report here anyway.
        self._input_thread = ReadInputThread(
            self._send_input,
            self._sigwinch_handler,
            window_size=self._console_window_size,
            start_window_size=window,
            unsent=self._unsent_input,
            high_surrogate=self._held_surrogate,
            status_reply=status_reply,
        )
        self._unsent_input = b""
        self._held_surrogate = ""
        self._input_thread.start()

    def _stop_input_thread(self) -> None:
        """Stop the background console reader, so it reads no input meant for whatever uses the console next."""
        if self._input_thread is None:
            return
        self._input_thread.should_exit = True
        with contextlib.suppress(RuntimeError):
            self._input_thread.join(5)
        if self._input_thread.is_alive():
            # it never waits longer than one poll, so this is a reader stuck in a console call
            self.logger.warning("The console input reader did not stop, and the input it holds is lost")
        else:
            self._unsent_input = bytes(self._input_thread.unsent)
            self._held_surrogate = self._input_thread.high_surrogate
        self._input_thread = None

    def _read_raw_input(self, timeout: float) -> bytearray:
        """Read the raw input available, waiting at most *timeout* seconds.

        A read stops once `_INPUT_READ_LIMIT` bytes are in, exceeding it by less than one chunk.
        The rest stays in the input socket for the next pass.
        `_hold_resize` is set when a resize can have input typed before it still waiting:
        no notified resize was pending when the read started, or input is still readable after it.

        :raises InputClosedError: the input socket has been closed.
        """
        resize_pending = self._resized
        self._hold_resize = not resize_pending
        ready = self._wait_for_input_ready(timeout)

        fd = self._input_fileno()
        chars = bytearray()

        if fd is None or fd not in ready:
            return chars

        with selectors.DefaultSelector() as selector:
            selector.register(fd, selectors.EVENT_READ)

            limit = _raw_display_base._INPUT_READ_LIMIT  # pylint: disable=protected-access  # same package
            while len(chars) < limit and selector.select(0):
                chunk = self._term_input_file.recv(1024)
                if not chunk:
                    raise InputClosedError("stdin has been closed")
                chars.extend(chunk)

            self._hold_resize = not resize_pending or bool(selector.select(0))
            return chars

    def _console_window_size(self) -> tuple[int, int] | None:
        """Return the visible console window size (num columns, num rows), or None when it cannot be read.

        The console buffer describes the standard output only: any other stream has no size here.
        """
        if self._term_output_file is not sys.stdout:
            return None

        handle = _win32.GetStdHandle(_win32.STD_OUTPUT_HANDLE)
        info = _win32.CONSOLE_SCREEN_BUFFER_INFO()
        if not _win32.GetConsoleScreenBufferInfo(handle, byref(info)):
            return None

        # The visible window, not the buffer, which on the classic console also holds the scrollback.
        window = info.srWindow
        return window.Right - window.Left + 1, window.Bottom - window.Top + 1

    def _cols_rows_before_report(self) -> None:
        """Return None, so every report is a resize.

        The console reader writes one only for a console size event,
        and no SIGWINCH reports a resize this comparison would drop.
        """

    def get_cols_rows(self) -> tuple[int, int]:
        """Return the terminal dimensions (num columns, num rows)."""
        x, y = self._last_cols_rows = self._read_cols_rows()
        self.maxrow = y
        self._resize_unhandled = False
        return x, y

    _own_get_cols_rows = get_cols_rows

    def _read_cols_rows(self) -> tuple[int, int]:
        """Return the size :meth:`get_cols_rows` returns, without recording it as the size the application read."""
        return self._console_window_size() or super().get_cols_rows()


class ReadInputThread(threading.Thread):
    """Background thread that reads console input events and forwards them over a socket."""

    name = "urwid Windows input reader"
    daemon = True
    should_exit: bool = False

    def __init__(
        self,
        input_socket: socket.socket,
        resize: Callable[[], typing.Any],
        *,
        window_size: Callable[[], tuple[int, int] | None] = lambda: None,
        start_window_size: tuple[int, int] | None = None,
        unsent: bytes = b"",
        high_surrogate: str = "",
        status_reply: bool = False,
    ) -> None:
        """Forward console input to *input_socket*, with a resize of the console window in its place among the keys.

        A resize is written as an in-band resize notification (mode 2048), so the input loop sees it after the keys
        typed before it. *resize* is called instead when the window size cannot be read.

        :param input_socket: the socket the console input is written to.
        :param resize: called when the console window changes size to a size that cannot be read.
        :param window_size: returns the visible window size, checked on every wake-up of the thread:
            the console reports a change of its buffer size, which a change of the window alone does not cause.
        :param start_window_size: the window size read before the thread started, to compare later sizes with;
            when it is None, the thread reads it when it starts.
        :param unsent: input an earlier reader could not send, sent before any new one.
        :param high_surrogate: the first half of a UTF-16 pair an earlier reader read last, joined with the next key.
        :param status_reply: write a reply to a status request (``CSI 0 n``) once the console input waiting
            at the start is sent, so the screen knows which input came before the start.
        """
        #: The input taken from the console and not sent yet: what is left when the thread ends,
        #: for the next reader to send first.
        self.unsent = bytearray(unsent)
        #: The first half of a UTF-16 pair waiting for its second half, which can come in a later read,
        #: and what is left when the thread ends, for the next reader.
        self.high_surrogate = high_surrogate
        self._input = input_socket
        self._resize = resize
        self._window_size = window_size
        self._start_window_size = start_window_size
        self._status_reply = status_reply
        self.logger = logging.getLogger(__name__).getChild(self.__class__.__name__)
        super().__init__()

    def run(self) -> None:
        hIn = _win32.GetStdHandle(_win32.STD_INPUT_HANDLE)
        MAX = 2048

        read = DWORD(0)
        arrtype = _win32.INPUT_RECORD * MAX
        input_records = arrtype()
        resize = self._resize
        window_size = self._window_size
        key_event = _win32.EventType.KEY_EVENT
        resize_event = _win32.EventType.WINDOW_BUFFER_SIZE_EVENT

        window = self._start_window_size or window_size()

        def flush() -> None:
            """Send the input not sent yet, waiting for room in the socket only while should_exit is not set."""
            while self.unsent and not self.should_exit:
                try:
                    try:
                        del self.unsent[: self._input.send(self.unsent)]
                    except BlockingIOError:
                        select.select((), (self._input,), (), _INPUT_POLL_MS / 1000)
                except (OSError, ValueError):
                    # the screen closed the socket: OSError from the send or the wait, ValueError from select()
                    self.logger.debug("The input socket is closed, no further input is sent", exc_info=True)
                    self.should_exit = True

        def send_input(data: bytes) -> None:
            """Send *data* after the input not sent yet; what is left at should_exit stays in `unsent`."""
            self.unsent += data
            flush()

        def send_resize(size: tuple[int, int] | None) -> None:
            """Write the resize to the input, after the keys already sent, or report it out of band without a size."""
            if size is None:
                resize()
            else:
                send_input(escape.window_size_report(*size).encode("ascii"))

        def send_text(chars: list[str]) -> None:
            """Send the characters of *chars*, keeping a first half of a UTF-16 pair at their end for the next ones."""
            # On Windows atomic press/release of modifier keys produce phantom input with code NULL.
            text = (self.high_surrogate + "".join(chars)).replace("\x00", "")
            self.high_surrogate = text[-1:] if "\ud800" <= text[-1:] <= "\udbff" else ""
            if self.high_surrogate:
                text = text[:-1]
            if text:
                send_input(text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace").encode("utf-8"))

        def send_records(count: int) -> None:
            """Send the keys and resizes of the first *count* records read, in their order."""
            nonlocal window
            chars: list[str] = []
            for inp in input_records[:count]:
                if inp.EventType == key_event:
                    key = inp.Event.KeyEvent
                    # The release of Alt carries the character of an Alt code. The console also passes on typed or
                    # pasted symbols that are not on the keyboard layout, such as an emoji, as Alt codes.
                    if key.bKeyDown or key.wVirtualKeyCode == _win32.VK_MENU:
                        chars.append(key.uChar.UnicodeChar)
                elif inp.EventType == resize_event:
                    # The keys typed before the resize are sent first, so the input loop sees them before it.
                    send_text(chars)
                    chars = []
                    # The size this resize reports, so the poll below catches a later change of the window alone.
                    if (current_window := window_size()) is not None:
                        window = current_window
                    send_resize(current_window)
                else:
                    pass  # TODO: handle mouse events
            send_text(chars)

        flush()
        if self._status_reply:
            # The records waiting now were made before the start; those read later come after the reply.
            left: int | None = None
            available = DWORD(0)
            while not self.should_exit:
                # A read asks for no more records than wait now, so it never blocks on records another reader took.
                if not _win32.GetNumberOfConsoleInputEvents(hIn, byref(available)):
                    self.logger.warning("Counting the console input failed, the input waiting may follow the resize")
                    break
                if left is None:
                    left = available.value
                count = min(left, available.value, MAX)
                if not count:
                    break
                if not _win32.ReadConsoleInputW(hIn, input_records, count, byref(read)):
                    self.logger.warning("Reading console input failed, no further input is received")
                    return
                send_records(read.value)
                left -= read.value
            if not self.should_exit:
                # a reply left unsent at the stop would reach a later run, after its request was given up on
                send_input(b"\x1b[0n")
        while not self.should_exit:
            # The timeout keeps should_exit and the window size checked while no input arrives.
            wait_result = _win32.WaitForSingleObject(hIn, _INPUT_POLL_MS)

            if wait_result != _win32.WAIT_TIMEOUT:
                if wait_result != _win32.WAIT_OBJECT_0 or not _win32.ReadConsoleInputW(
                    hIn, input_records, MAX, byref(read)
                ):
                    self.logger.warning("Reading console input failed, no further input is received")
                    return
                send_records(read.value)

            # A size that cannot be read is no change: only a size read from the console replaces the last one.
            # A change seen only here has no place among the keys, so it is reported after all of them.
            if (current_window := window_size()) is not None:
                if window is not None and current_window != window:
                    send_resize(current_window)
                window = current_window


def _test() -> None:
    import doctest

    doctest.testmod()


if __name__ == "__main__":
    _test()
