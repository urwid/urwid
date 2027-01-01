"""Tests for the Windows console input of the raw display."""

from __future__ import annotations

import contextlib
import dataclasses
import os
import signal
import socket
import sys
import time
import typing
import unittest
from unittest import mock

import urwid
from tests.display.raw_display.util import (
    BUFFER_CHOICES,
    LineTerminal,
    draw_letters,
    normal_buffer_runs,
    started_buffers,
)
from urwid import TextCanvas, signals
from urwid.display import escape
from urwid.display.common import INPUT_DESCRIPTORS_CHANGED, AttrSpec, InputClosedError, RealTerminal

if typing.TYPE_CHECKING:
    import collections.abc
    import ctypes

IS_WINDOWS = sys.platform == "win32"

try:
    from urwid.display import _win32, _win32_raw_display
except ImportError:  # the console API is bound through ctypes.windll, which exists only on Windows
    _win32 = _win32_raw_display = None


def _key_record(char: str, virtual_key: int = 0, *, down: bool = True) -> typing.Any:
    """Build a console input record of a key press, or of a release, for one UTF-16 code unit."""
    record = _win32.INPUT_RECORD()
    record.EventType = _win32.EventType.KEY_EVENT
    record.Event.KeyEvent.bKeyDown = down
    record.Event.KeyEvent.wVirtualKeyCode = virtual_key
    record.Event.KeyEvent.uChar.UnicodeChar = char
    return record


def _resize_record() -> typing.Any:
    """Build a console screen buffer size change record."""
    record = _win32.INPUT_RECORD()
    record.EventType = _win32.EventType.WINDOW_BUFFER_SIZE_EVENT
    return record


@contextlib.contextmanager
def _console_with_redirected_input(
    screen: _win32_raw_display.Screen,
    window_size: tuple[int, int] | None,
) -> collections.abc.Iterator[mock.Mock]:
    """Stand in for a console whose input is redirected, so a start sets no console mode.

    :returns: the mock of SetConsoleMode.
    """

    def get_mode(handle: str, mode: typing.Any) -> int:
        mode._obj.value = 0
        return int(handle == "out")  # the input is no console

    with (
        mock.patch.object(
            _win32,
            "GetStdHandle",
            side_effect=lambda handle: {
                _win32.STD_OUTPUT_HANDLE: "out",
                _win32.STD_INPUT_HANDLE: "in",
            }[handle],
        ),
        mock.patch.object(_win32, "GetConsoleMode", side_effect=get_mode),
        mock.patch.object(_win32, "SetConsoleMode") as set_mode,
        mock.patch.object(_win32_raw_display, "ReadInputThread"),
        mock.patch.object(screen, "_console_window_size", return_value=window_size),
    ):
        yield set_mode


@unittest.skipUnless(IS_WINDOWS, "_win32_raw_display needs the Windows console API")
class TestReadInputThread(unittest.TestCase):
    """The background thread that turns console key events into input bytes."""

    def _run_reads(
        self,
        *batches: list[typing.Any] | None,
        read_succeeds: bool = True,
        resize: mock.Mock | None = None,
        window_sizes: tuple[tuple[int, int] | None, ...] = (None,),
        start_window_size: tuple[int, int] | None = None,
        sent: list[typing.Any] | None = None,
        send: typing.Callable[[bytes], int] | None = None,
        high_surrogate: str = "",
        waiting: int | tuple[int, ...] | None = None,
    ) -> list[typing.Any]:
        """Run the reader over console reads returning *batches*, and return what it sent.

        A batch holds key characters and console input records; a batch of None is a wait that times out.
        The window size reported to the reader goes through *window_sizes*, then stays at the last one.
        What is sent is appended to *sent*, a new list by default, unless *send* stands in for the socket's send.
        The reader starts with *high_surrogate*, and is kept in ``self.reader`` for the test to inspect.
        With *waiting*, the number of console records waiting at the start, it is asked for a status reply;
        a tuple gives the count each time the reader asks, then stays at the last one.
        """
        sent = [] if sent is None else sent
        sizes = iter(window_sizes)
        thread = _win32_raw_display.ReadInputThread(
            mock.Mock(send=send or (lambda data: sent.append(bytes(data)) or len(data))),
            resize or mock.Mock(),
            window_size=lambda: next(sizes, window_sizes[-1]),
            start_window_size=start_window_size,
            high_surrogate=high_surrogate,
            status_reply=waiting is not None,
        )
        self.reader = thread
        pending = list(batches)

        def wait(_handle: int, _timeout: int) -> int:
            if not pending:
                thread.should_exit = True
                return _win32.WAIT_TIMEOUT
            if pending[0] is None:
                pending.pop(0)
                return _win32.WAIT_TIMEOUT
            return _win32.WAIT_OBJECT_0

        def read_console(_handle: int, records: typing.Any, _size: int, read_count: typing.Any) -> bool:
            batch = pending.pop(0)
            assert batch is not None  # a None batch is a wait that times out, which reads nothing
            for index, item in enumerate(batch):
                records[index] = _key_record(item) if isinstance(item, str) else item
            read_count.value = len(batch)
            return read_succeeds

        counts = waiting if isinstance(waiting, tuple) else (waiting or 0,)
        next_counts = iter(counts)

        def count_waiting(_handle: int, count: typing.Any) -> bool:
            count.value = next(next_counts, counts[-1])
            return True

        with (
            mock.patch.object(_win32_raw_display, "byref", side_effect=lambda value: value),
            mock.patch.object(_win32, "GetNumberOfConsoleInputEvents", side_effect=count_waiting),
            mock.patch.object(_win32, "GetStdHandle", return_value=1),
            mock.patch.object(_win32, "WaitForSingleObject", side_effect=wait),
            mock.patch.object(_win32, "ReadConsoleInputW", side_effect=read_console),
        ):
            thread.run()
        return sent

    def test_status_reply_follows_the_input_waiting_at_the_start(self) -> None:
        """Send the console input that waits at the start, then the status reply, then the input read later."""
        for label, waiting, batches, expected in (
            ("keys waiting", 2, (["a", "b"], None, ["c"]), [b"ab", b"\x1b[0n", b"c"]),
            ("nothing waiting", 0, (["c"],), [b"\x1b[0n", b"c"]),
            (
                "a resize waiting",
                2,
                (["a", _resize_record()], ["c"]),
                [b"a", escape.window_size_report(100, 30).encode(), b"\x1b[0n", b"c"],
            ),
        ):
            with self.subTest(label):
                sent = self._run_reads(*batches, waiting=waiting, window_sizes=((100, 30),))

                self.assertEqual(expected, sent)

    def test_status_reply_reads_no_more_records_than_wait(self) -> None:
        """Read only the records still waiting, so a read does not block on records another reader took."""
        # 3 records were counted at the start; another reader took 2 of them before the second read
        sent = self._run_reads(["a"], ["b"], None, ["c"], waiting=(3, 1, 0))

        self.assertEqual([b"a", b"b", b"\x1b[0n", b"c"], sent)

    def test_status_reply_is_not_left_for_a_later_run(self) -> None:
        """Leave no status reply unsent when told to stop, as the next reader would send it to a later run."""
        thread = _win32_raw_display.ReadInputThread(mock.Mock(), mock.Mock(), status_reply=True)
        thread.should_exit = True
        with (
            mock.patch.object(_win32, "GetStdHandle", return_value=1),
            mock.patch.object(_win32, "GetNumberOfConsoleInputEvents", return_value=0),
        ):
            thread.run()

        self.assertEqual(b"", bytes(thread.unsent))

    def test_closed_socket_ends_the_reader(self):
        """End the reader quietly when the screen closed the input socket under it."""
        closed = mock.Mock(side_effect=OSError(10038, "not a socket"))
        with self.assertNoLogs("urwid.display._win32_raw_display", "WARNING"):
            self._run_reads(["a"], ["b"], send=closed)
        closed.assert_called_once()

    def test_character_split_across_reads_is_joined(self):
        """A character outside the BMP whose two UTF-16 halves arrive in separate reads is sent whole."""
        self.assertEqual([b"a", "\U0001f600b".encode()], self._run_reads(["a", "\ud83d"], ["\ude00", "b"]))

    def test_character_split_across_a_restart_is_joined(self):
        """The first half of a pair a stopped reader read last is joined by the next reader with the second half."""
        self.assertEqual([b"a"], self._run_reads(["a", "\ud83d"]))
        held = self.reader.high_surrogate
        self.assertEqual("\ud83d", held)
        self.assertEqual(["\U0001f600b".encode()], self._run_reads(["\ude00", "b"], high_surrogate=held))

    def test_partial_and_refused_sends_keep_the_order(self):
        """Send the rest of a partly sent chunk, and wait for room when the socket refuses one, keeping the order."""
        sent: list[bytes] = []
        replies = iter([1, BlockingIOError()])

        def send(data: bytes) -> int:
            reply = next(replies, None)
            if isinstance(reply, BaseException):
                raise reply
            taken = len(data) if reply is None else reply
            sent.append(bytes(data[:taken]))
            return taken

        with mock.patch.object(_win32_raw_display.select, "select") as wait:
            self._run_reads(["a", "b", "c"], ["d"], send=send)
        self.assertEqual(b"abcd", b"".join(sent))
        wait.assert_called_once()

    def test_lone_surrogate_and_phantom_nul_do_not_stop_the_reader(self):
        """A half of a pair with no other half is replaced, and modifier-key NUL input is dropped."""
        self.assertEqual(["�x".encode(), b"y"], self._run_reads(["\ude00", "\x00", "x"], ["y"]))

    def test_release_of_alt_sends_the_character_it_carries(self) -> None:
        """Send the character an Alt code gives on the release of Alt, and nothing for the release of another key."""

        def alt_code(char: str) -> list[typing.Any]:
            return [
                _key_record("\x00", _win32.VK_MENU),
                _key_record("\x00", 0x61),  # 1 on the numeric keypad, which gives no character
                _key_record("\x00", 0x61, down=False),
                _key_record(char, _win32.VK_MENU, down=False),
            ]

        for label, batches, expected in (
            ("one character", (["a", *alt_code("\u20ac"), "b"],), ["a\u20acb".encode()]),
            ("surrogate pair", ([*alt_code("\ud83d"), *alt_code("\ude00")],), ["\U0001f600".encode()]),
            ("surrogate pair over two reads", (alt_code("\ud83d"), alt_code("\ude00")), ["\U0001f600".encode()]),
            ("Alt without a character", (alt_code("\x00"),), []),
            ("release of a letter key", (["a", _key_record("a", ord("A"), down=False)],), [b"a"]),
        ):
            with self.subTest(label):
                self.assertEqual(expected, self._run_reads(*batches))

    def test_failed_read_ends_the_reader(self):
        """A failing console read ends the thread instead of looping over stale records."""
        self.assertEqual([], self._run_reads(["a"], ["b"], read_succeeds=False))

    def test_keys_and_a_resize_of_one_read_keep_their_order(self) -> None:
        """Send the keys typed before a resize record, report the resize, then send the keys typed after it."""
        report = _win32_raw_display.escape.window_size_report(100, 30).encode()
        for label, batch, window_sizes, expected in (
            ("keys around the resize", ["a", _resize_record(), "b"], ((100, 30),), [b"a", report, b"b"]),
            ("size unread: reported out of band", ["a", _resize_record(), "b"], (None,), [b"a", "resize", b"b"]),
            (
                "a character split by the resize",
                ["\ud83d", _resize_record(), "\ude00"],
                ((100, 30),),
                [report, "\U0001f600".encode()],
            ),
        ):
            with self.subTest(label):
                events: list[typing.Any] = []
                resize = mock.Mock(side_effect=lambda events=events: events.append("resize"))

                self._run_reads(batch, resize=resize, window_sizes=window_sizes, sent=events)

                self.assertEqual(expected, events)

    def test_resize_is_reported_for_a_buffer_or_a_window_change(self) -> None:
        """A buffer size event or a new window size reports one resize; an unchanged or unread size reports none.

        A resize is counted whether it is written into the input as a window size report or reported out of band.
        """
        for label, batches, window_sizes, start_size, resizes in (
            ("buffer size event", ([_resize_record(), "a"],), ((80, 24),), None, 1),
            ("window change while idle", (None, None), ((80, 24), (80, 24), (80, 30)), None, 1),
            ("window change with a buffer size event", ([_resize_record()],), ((80, 24), (100, 30)), None, 1),
            (
                "window change after a buffer size event",
                ([_resize_record()],),
                ((80, 24), (100, 30), (120, 40)),
                None,
                2,
            ),
            ("unchanged window", (None, ["a"]), ((80, 24),), None, 0),
            ("no console window", (None,), (None,), None, 0),
            ("failed size query", (None, None), ((80, 24), None, (80, 24)), None, 0),
            ("window differs from the start size", (None,), ((100, 30),), (80, 24), 1),
        ):
            with self.subTest(label):
                resize = mock.Mock()
                sent = self._run_reads(*batches, resize=resize, window_sizes=window_sizes, start_window_size=start_size)
                reports = [data for data in sent if data.startswith(b"\x1b[48;")]
                self.assertEqual(resizes, resize.call_count + len(reports))


@unittest.skipUnless(IS_WINDOWS, "_win32_raw_display needs the Windows console API")
class TestScreenInput(unittest.TestCase):
    """The Windows screen's handling of its input thread and input socket."""

    def test_unhook_removes_an_alarm_whose_handle_is_false(self):
        """Remove the pending escape-completion alarm on unhook, also when its handle is false, such as 0."""
        s = _win32_raw_display.Screen()
        event_loop = mock.Mock()
        s._input_timeout = 0
        s.unhook_event_loop(event_loop)
        event_loop.remove_alarm.assert_called_once_with(0)
        self.assertIsNone(s._input_timeout)

    def test_stop_ends_the_console_reader_and_unhook_keeps_it(self):
        """The reader ends with the screen, not with each re-hook of the event loop."""
        s = _win32_raw_display.Screen()
        s.write = lambda *_a: None
        s.flush = lambda: None
        reader = mock.Mock()

        with mock.patch.object(s, "_input_thread", reader), mock.patch.object(s, "_started", True):
            s.unhook_event_loop(mock.Mock())
            reader.join.assert_not_called()

            s.stop()

        self.assertTrue(reader.should_exit)
        reader.join.assert_called_once()

    def test_stop_restores_both_console_modes_when_a_step_fails(self):
        """Set both console modes back and stop the reader when a write or the output mode fails.

        The failure is still raised.
        """
        for failure, write_error, mode_results in (
            ("write", OSError(9, "bad file descriptor"), [1, 1]),
            ("output mode", None, [0, 1]),
        ):
            with self.subTest(failure=failure):
                s = _win32_raw_display.Screen()
                s.write = mock.Mock(side_effect=write_error)
                s.flush = lambda: None
                s.modes.bracketed_paste = True
                s._dwOriginalOutMode, s._dwOriginalInMode = 1, 2
                reader = mock.Mock()

                with (
                    mock.patch.object(s, "_input_thread", reader),
                    mock.patch.object(s, "_started", True),
                    mock.patch.object(_win32, "GetStdHandle", side_effect=["out", "in"]),
                    mock.patch.object(_win32, "SetConsoleMode", side_effect=mode_results) as set_mode,
                    self.assertRaises(OSError if write_error else RuntimeError),
                ):
                    s.stop()

                self.assertEqual([mock.call("out", 1), mock.call("in", 2)], set_mode.call_args_list)
                self.assertTrue(reader.should_exit)

    def test_start_with_a_console_mode_that_cannot_be_set_leaves_the_screen_stopped(self) -> None:
        """A failed console mode or argument check is raised, and the stopped screen sends no title.

        On a console without VT processing, neither the start nor its undo writes escape sequences.
        A console that had VT processing before gets the usual restore sequences.
        """
        vt = _win32.ConsoleOutputMode.ENABLE_VIRTUAL_TERMINAL_PROCESSING
        for failure, original_mode, mode_results, restored, writes, kwargs, error in (
            ("output mode", 0, [0], [], False, {}, RuntimeError),
            (
                "input mode",
                0,
                [1, 0, 1, 1],
                [mock.call("out", mock.ANY), mock.call("in", mock.ANY)],
                False,
                {},
                RuntimeError,
            ),
            ("output mode with VT before", vt, [0], [], True, {}, RuntimeError),
            ("unexpected argument", 0, [], [], False, {"unexpected": True}, TypeError),
        ):
            with self.subTest(failure=failure):
                s = _win32_raw_display.Screen()
                s.term = "xterm-256color"
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None

                def get_mode(_handle: str, mode: typing.Any, original: int = original_mode) -> int:
                    mode._obj.value = original
                    return 1

                with (
                    mock.patch.object(
                        _win32,
                        "GetStdHandle",
                        side_effect=lambda handle: {
                            _win32.STD_OUTPUT_HANDLE: "out",
                            _win32.STD_INPUT_HANDLE: "in",
                        }[handle],
                    ),
                    mock.patch.object(_win32, "GetConsoleMode", side_effect=get_mode),
                    mock.patch.object(_win32, "SetConsoleMode", side_effect=mode_results) as set_mode,
                    mock.patch.object(_win32, "SetConsoleTitleW") as set_title,
                    self.assertRaises(error),
                ):
                    s.start(**kwargs)

                self.assertFalse(s.started)
                self.assertEqual(restored, set_mode.call_args_list[2:])
                self.assertEqual(writes, escape.SHOW_CURSOR in "".join(written))
                written.clear()
                s.set_title("app")
                self.assertEqual([], written)
                set_title.assert_not_called()

    def test_start_reports_an_output_mode_it_cannot_set_back(self) -> None:
        """When the input mode fails and the output mode cannot be set back either, the output failure is raised."""
        s = _win32_raw_display.Screen()
        s.write = lambda _data: None
        s.flush = lambda: None

        def get_mode(_handle: str, mode: typing.Any) -> int:
            mode._obj.value = 0
            return 1

        with (
            mock.patch.object(_win32, "GetStdHandle", side_effect=lambda handle: handle),
            mock.patch.object(_win32, "GetConsoleMode", side_effect=get_mode),
            mock.patch.object(_win32, "SetConsoleMode", side_effect=[1, 0, 0, 1]),
            self.assertRaisesRegex(RuntimeError, "for output") as raised,
        ):
            s.start()

        self.assertFalse(s.started)
        self.assertRegex(str(raised.exception.__context__), "for input")

    def test_console_control_handler_lives_while_the_console_modes_are_changed(self) -> None:
        """Register the console control handler when the start changes the console modes, and remove it at the stop.

        None is registered with ``install_signal_handlers=False``, or when the input is no console.
        """

        def get_mode(_handle: str, mode: typing.Any) -> int:
            mode._obj.value = 0
            return 1

        for name, kwargs, console in (
            ("default", {}, True),
            ("install_signal_handlers=False", {"install_signal_handlers": False}, True),
            ("redirected input", {}, False),
        ):
            with self.subTest(name):
                s = _win32_raw_display.Screen(**kwargs)
                s.write = lambda _data: None
                s.flush = lambda: None
                with contextlib.ExitStack() as stack:
                    if console:
                        stack.enter_context(mock.patch.object(_win32, "GetStdHandle", side_effect=lambda h: h))
                        stack.enter_context(mock.patch.object(_win32, "GetConsoleMode", side_effect=get_mode))
                        stack.enter_context(mock.patch.object(_win32, "SetConsoleMode", return_value=1))
                        stack.enter_context(mock.patch.object(_win32_raw_display, "ReadInputThread"))
                        stack.enter_context(mock.patch.object(s, "_console_window_size", return_value=(80, 24)))
                    else:
                        stack.enter_context(_console_with_redirected_input(s, (80, 24)))
                    set_handler = stack.enter_context(
                        mock.patch.object(_win32, "SetConsoleCtrlHandler", return_value=1),
                    )
                    s.start()
                    handler = s._control_handler
                    s.stop()

                if name == "default":
                    self.assertEqual(
                        [mock.call(handler, True), mock.call(handler, False)],
                        set_handler.call_args_list,
                    )
                    self.assertIsNone(s._control_handler)
                else:
                    set_handler.assert_not_called()

    def test_console_control_handler_removed_with_a_screen_never_stopped(self) -> None:
        """Unregister the handler when a started screen goes away unstopped, as the console keeps only its pointer."""
        s = _win32_raw_display.Screen()
        handler = s._control_handler = _win32.PHANDLER_ROUTINE(s._on_console_control)
        with mock.patch.object(_win32, "SetConsoleCtrlHandler", return_value=1) as set_handler:
            s.__del__()
        set_handler.assert_called_once_with(handler, False)

    def test_console_control_restores_the_console_before_the_process_ends(self) -> None:
        """Undo the screen's modes on Ctrl+Break, or Ctrl+C, that Python leaves to end the process.

        Nothing changes while Python handles the signal, and a failing restore still lets the process end.
        """
        events = _win32.ConsoleControlEvent

        def app_handler(*_args: typing.Any) -> None:
            """Stand in for an application's own handler."""

        for name, event, signal_number, handler, failure, restored in (
            ("Ctrl+Break", events.CTRL_BREAK_EVENT, signal.SIGBREAK, signal.SIG_DFL, None, True),
            ("Ctrl+Break the application handles", events.CTRL_BREAK_EVENT, signal.SIGBREAK, app_handler, None, False),
            (
                "Ctrl+C as Python handles it",
                events.CTRL_C_EVENT,
                signal.SIGINT,
                signal.default_int_handler,
                None,
                False,
            ),
            ("Ctrl+C left to Windows", events.CTRL_C_EVENT, signal.SIGINT, signal.SIG_DFL, None, True),
            ("a close of the window", events.CTRL_CLOSE_EVENT, signal.SIGBREAK, signal.SIG_DFL, None, False),
            ("a failing restore", events.CTRL_BREAK_EVENT, signal.SIGBREAK, signal.SIG_DFL, TypeError("gone"), True),
        ):
            with self.subTest(name):
                read_end, write_end = os.pipe()
                self.addCleanup(os.close, read_end)
                output = open(write_end, "w")  # noqa: SIM115
                self.addCleanup(output.close)
                s = _win32_raw_display.Screen(output=output)
                s.modes.bracketed_paste = True
                s.modes.color_scheme_reporting = True
                s._alternate_buffer = True
                s._progress_shown = True
                s._drawn_cursor_shape = 2
                s._dwOriginalOutMode, s._dwOriginalInMode = 1, 2
                self.addCleanup(signal.signal, signal_number, signal.signal(signal_number, handler))

                with (
                    mock.patch.object(_win32, "GetStdHandle", side_effect=lambda handle: handle),
                    mock.patch.object(_win32, "SetConsoleMode", side_effect=failure, return_value=1) as set_mode,
                ):
                    # through the callback Windows calls, which has to return 0 on every path
                    self.assertEqual(0, _win32.PHANDLER_ROUTINE(s._on_console_control)(event))

                output.close()
                written = os.read(read_end, 4096).decode("ascii")
                if restored:
                    for sequence in (
                        escape.SI,
                        escape.MOUSE_TRACKING_OFF,
                        escape.PrivateMode.BRACKETED_PASTE.disable_seq,
                        escape.PrivateMode.COLOR_SCHEME_REPORTING.disable_seq,
                        escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.disable_seq,
                        f"{escape.SET_PROGRESS}0;0{escape.ST}",
                        f"{escape.CSI}0 q",
                        escape.SHOW_CURSOR,
                    ):
                        self.assertIn(sequence, written)
                    set_mode.assert_any_call(_win32.STD_OUTPUT_HANDLE, 1)
                else:
                    self.assertEqual("", written)
                    set_mode.assert_not_called()

    def test_stop_after_a_start_with_redirected_input_restores_the_screen(self) -> None:
        """A start that wrote to a console without VT processing, its input redirected, is fully undone by stop()."""
        s = _win32_raw_display.Screen()
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        with _console_with_redirected_input(s, None) as set_mode:  # the handles are no real ones
            s.start()
            written.clear()
            s.stop()

        set_mode.assert_not_called()
        self.assertIn(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.disable_seq, "".join(written))
        self.assertFalse(s._alternate_buffer)

    def test_normal_buffer_frames_follow_the_printed_lines(self) -> None:
        """In the normal buffer each frame is drawn below the printed lines, and a restart starts below them."""
        s = _win32_raw_display.Screen()
        terminal = LineTerminal(["shell 1", "shell 2"], 12, 10)

        with _console_with_redirected_input(s, None):
            lines = ["shell 1", "shell 2", *normal_buffer_runs(s, terminal)]

        self.assertEqual((lines + [""] * 12)[:12], terminal.text)
        self.assertEqual((len(lines) - 1, 0), (terminal.row, terminal.col))

    def test_erase_on_exit_erases_the_last_frame(self) -> None:
        """``erase_on_exit`` makes the stop erase the last frame and leave the cursor on its first row."""
        s = _win32_raw_display.Screen(erase_on_exit=True)
        terminal = LineTerminal(["shell 1", "shell 2"], 12, 10)
        s.write = terminal.write
        s.flush = lambda: None

        with _console_with_redirected_input(s, None), mock.patch.object(s, "_read_cols_rows", return_value=(10, 12)):
            s.start(alternate_buffer=False)
            draw_letters(s, "abc", 10, 12)
            s.stop()

        self.assertEqual(["shell 1", "shell 2", *[""] * 10], terminal.text)
        self.assertEqual((2, 0), (terminal.row, terminal.col))

    def test_buffer_of_a_start(self) -> None:
        """The argument of a start decides the buffer, then that of the last start given one, then the setting."""
        for label, setting, starts, expected in BUFFER_CHOICES:
            with self.subTest(label):
                s = _win32_raw_display.Screen(alternate_buffer=setting)
                with _console_with_redirected_input(s, None):
                    self.assertEqual(expected, started_buffers(s, starts))

    def test_start_takes_the_bottom_row_and_a_failed_restart_moves_no_cursor(self) -> None:
        """Take the window's rows at a restart, without recording the size the application read.

        Undoing a failed restart moves no cursor, and the bottom row is kept.
        A subclass with its own get_cols_rows() keeps the bottom row it set.
        """

        class OwnSize(_win32_raw_display.Screen):
            """A screen whose size comes from elsewhere than its console."""

            def get_cols_rows(self) -> tuple[int, int]:
                return 80, 50

        for label, screen_class, last_row in (
            ("this screen's size", _win32_raw_display.Screen, 30),
            ("a subclass's own size", OwnSize, 12),
        ):
            with self.subTest(label):
                s = screen_class()
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s.maxrow = 12  # as get_cols_rows() of an earlier run leaves it
                with _console_with_redirected_input(s, (100, 30)):
                    s.start()
                    self.assertEqual(last_row, s.maxrow)
                    self.assertIsNone(s._last_cols_rows)
                    s.stop()
                    self.assertIn(escape.set_cursor_position(0, last_row), "".join(written))
                    written.clear()

                    with self.assertRaises(TypeError):
                        s.start(unexpected=True)

                self.assertNotIn(escape.set_cursor_position(0, last_row), "".join(written))
                self.assertEqual(last_row, s.maxrow)  # kept for the next run that starts

    def test_stop_with_a_full_input_pair_hands_the_input_to_the_next_reader(self):
        """Stop the reader at once while the application reads no input, and send what it held after the restart."""
        s = _win32_raw_display.Screen()
        send_end, read_end = s._send_input, s._term_input_file
        read_end.settimeout(5)  # a read the reader never answers fails the test instead of hanging it
        # a blocking send end would hold the reader, and this test's own filling below, until the pair is read
        self.assertFalse(send_end.getblocking(), "the reader's end of the input pair blocks")
        filled = 0
        with contextlib.suppress(BlockingIOError):
            while True:
                filled += send_end.send(b"f" * 65536)
        console = [["x", "y"]]

        def wait(_handle: int, _timeout: int) -> int:
            if console:
                return _win32.WAIT_OBJECT_0
            time.sleep(0.01)
            return _win32.WAIT_TIMEOUT

        def read_console(_handle: int, records: typing.Any, _size: int, read_count: typing.Any) -> bool:
            batch = console.pop(0)
            for index, char in enumerate(batch):
                records[index] = _key_record(char)
            read_count.value = len(batch)
            return True

        with (
            mock.patch.object(_win32_raw_display, "byref", side_effect=lambda value: value),
            mock.patch.object(_win32, "GetStdHandle", return_value=1),
            mock.patch.object(_win32, "WaitForSingleObject", side_effect=wait),
            mock.patch.object(_win32, "ReadConsoleInputW", side_effect=read_console),
            mock.patch.object(s, "_console_window_size", return_value=None),
        ):
            s._start_input_thread()
            reader = typing.cast("_win32_raw_display.ReadInputThread", s._input_thread)
            deadline = time.monotonic() + 5
            while bytes(reader.unsent) != b"xy" and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(b"xy", bytes(reader.unsent), "the reader did not take the keys or sent them")

            started = time.monotonic()
            s._stop_input_thread()
            self.assertLess(time.monotonic() - started, 1.0)
            self.assertFalse(reader.is_alive())
            self.assertEqual(b"xy", s._unsent_input)

            # the application reads its input again, and a new reader sends the held keys first
            received = bytearray()
            while len(received) < filled:
                received += read_end.recv(1 << 20)
            s._start_input_thread()
            while len(received) < filled + 2:
                received += read_end.recv(1 << 20)
            s._stop_input_thread()
        self.assertEqual(b"xy", bytes(received[filled:]))

    def test_no_reader_outlives_a_stop_that_re_hooks_the_screen(self):
        """A main loop re-hooking the screen while it stops does not leave a reader running."""
        readers: list[mock.Mock] = []
        s = _win32_raw_display.Screen()
        s.write = lambda *_a: None
        s.flush = lambda: None
        event_loop = mock.Mock()
        signals.connect_signal(
            s,
            INPUT_DESCRIPTORS_CHANGED,
            lambda: (s.unhook_event_loop(event_loop), s.hook_event_loop(event_loop, mock.Mock())),
        )

        with (
            mock.patch.object(
                _win32_raw_display,
                "ReadInputThread",
                side_effect=lambda *_a, **_kw: readers.append(mock.Mock(should_exit=False)) or readers[-1],
            ),
            mock.patch.object(s, "_started", True),
            mock.patch.object(s, "_console_window_size", return_value=None),  # no real console handle in the test
        ):
            s.hook_event_loop(event_loop, mock.Mock())
            s.stop()
            signals.emit_signal(s, INPUT_DESCRIPTORS_CHANGED)  # a re-notification after stop() starts no reader

        self.assertTrue(readers)
        self.assertTrue(all(reader.should_exit for reader in readers))

    def test_start_reports_a_window_resized_while_stopped(self) -> None:
        """Starting the reader reports a window whose size differs from the last drawn size, before the next draw.

        The report goes where the reader's status reply is, after the console input that waits at the start,
        unless the rest of a sequence read before the stop is kept, which it goes after.
        """
        for label, last_size, window, waiting, resized, at_reply in (
            ("resized while stopped", (80, 24), (100, 30), None, True, True),
            ("unsent bytes from before the stop", (80, 24), (100, 30), "unsent", True, True),
            ("half of a UTF-16 pair from before the stop", (80, 24), (100, 30), "surrogate", True, True),
            ("rest of a sequence from before the stop", (80, 24), (100, 30), "partial", True, False),
            ("bytes in the input socket", (80, 24), (100, 30), "socket", True, True),
            ("unchanged", (100, 30), (100, 30), None, False, False),
            ("never drawn", None, (100, 30), None, False, False),
            ("no console window", (80, 24), None, None, False, False),
        ):
            with self.subTest(label):
                s = _win32_raw_display.Screen()
                match waiting:
                    case "unsent":
                        s._unsent_input = b"a"
                    case "surrogate":
                        s._held_surrogate = "\ud83d"
                    case "partial":
                        s._partial_codes = [27]
                    case "socket":
                        s._send_input.send(b"a")
                    case None:
                        pass
                with (
                    mock.patch.object(_win32_raw_display, "ReadInputThread") as reader_class,
                    mock.patch.object(s, "_console_window_size", return_value=window) as window_size,
                    mock.patch.object(s, "_last_cols_rows", last_size),
                    mock.patch.object(s, "_wake_input_loop"),
                ):
                    s._start_input_thread()

                self.assertEqual(resized, s._resized or s._resize_at_status_reply)
                # a resize with its own place in the input is not also a plain one, which would report it twice
                self.assertEqual(resized and not at_reply, s._resized)
                self.assertEqual(at_reply, s._resize_at_status_reply)
                self.assertEqual(at_reply, bool(s._status_requests))
                self.assertEqual(at_reply, reader_class.call_args.kwargs["status_reply"])
                self.assertEqual(window_size, reader_class.call_args.kwargs["window_size"])
                self.assertEqual(window, reader_class.call_args.kwargs["start_window_size"])

    @mock.patch("urwid.display._raw_display_base._INPUT_READ_LIMIT", 4)
    def test_input_beyond_the_read_limit_is_left_for_the_next_pass(self):
        """One call stops reading once the limit is in, so a producer that keeps writing cannot keep it reading."""
        input_socket, peer = socket.socketpair()
        self.addCleanup(input_socket.close)
        self.addCleanup(peer.close)
        s = _win32_raw_display.Screen(input=input_socket)
        data = bytes(range(256)) * 6  # more than one 1024-byte chunk past the limit
        peer.sendall(data)
        # a socket pair on Windows is a TCP loopback connection, which can deliver the data in parts
        for _ in range(100):
            if len(input_socket.recv(len(data), socket.MSG_PEEK)) == len(data):
                break
            time.sleep(0.01)

        with mock.patch.object(s, "_started", True):
            first = s.get_available_raw_input()
            rest = s.get_available_raw_input()

        self.assertLess(len(first), 4 + 1024)
        self.assertEqual(list(data), first + rest)

    @mock.patch("urwid.display._raw_display_base._INPUT_READ_LIMIT", 4)
    def test_resize_is_reported_after_the_input_read_before_it(self):
        """Report a resize only once the input that was waiting when it came is read, so keys keep their layout."""
        input_socket, peer = socket.socketpair()
        self.addCleanup(input_socket.close)
        self.addCleanup(peer.close)
        s = _win32_raw_display.Screen(input=input_socket)
        data = b"a" * 1500  # more than one 1024-byte chunk past the limit
        peer.sendall(data)
        # a socket pair on Windows is a TCP loopback connection, which can deliver the data in parts
        for _ in range(100):
            if len(input_socket.recv(len(data), socket.MSG_PEEK)) == len(data):
                break
            time.sleep(0.01)
        s._sigwinch_handler()

        with mock.patch.object(s, "_started", True):
            first = s.get_input()
            rest = s.get_input()

        self.assertEqual(0, first.count("window resize"))
        self.assertEqual([*"a" * len(data), "window resize"], first + rest)

    def test_resize_from_the_console_reader_keeps_its_place_among_the_keys(self):
        """Report a resize the console reader wrote into the input at its place among the keys."""
        s = _win32_raw_display.Screen()
        report = _win32_raw_display.escape.window_size_report(100, 30).encode()
        s._send_input.sendall(b"a" + report + b"b")

        with mock.patch.object(s, "_started", True):
            self.assertEqual(["a", "window resize", "b"], s.get_input())

    def test_every_console_reader_report_is_a_resize(self):
        """Report a resize for each report, also of the size already read: the reader writes one per change.

        The console has the new size before the report is read, and the application may have read it already.
        """
        for in_band_resize in (None, False):
            with self.subTest(in_band_resize=in_band_resize):
                s = _win32_raw_display.Screen(in_band_resize=in_band_resize)
                self.assertIs(False, s.modes.in_band_resize)  # the console is not queried for mode 2048
                s._last_cols_rows = (100, 30)
                s._send_input.sendall(b"a" + _win32_raw_display.escape.window_size_report(100, 30).encode() + b"b")

                with mock.patch.object(s, "_started", True):
                    self.assertEqual(["a", "window resize", "b"], s.get_input())

    def test_notify_resize_reports_a_resize_with_or_without_signal_handlers(self) -> None:
        """Accept install_signal_handlers as on POSIX, and report a resize notify_resize() was told about."""
        for install_signal_handlers in (True, False):
            with self.subTest(install_signal_handlers=install_signal_handlers):
                s = _win32_raw_display.Screen(install_signal_handlers=install_signal_handlers)
                s.notify_resize()

                with mock.patch.object(s, "_started", True):
                    self.assertEqual(["window resize"], s.get_input())

    def test_closed_input_socket_raises(self):
        """Input from a caller's socket whose other end closed raises instead of spinning."""
        input_socket, peer = socket.socketpair()
        self.addCleanup(input_socket.close)
        s = _win32_raw_display.Screen(input=input_socket)
        peer.close()

        with mock.patch.object(s, "_started", True), self.assertRaises(InputClosedError):
            s.get_available_raw_input()


@unittest.skipUnless(IS_WINDOWS, "_win32_raw_display needs the Windows console API")
class TestGetColsRows(unittest.TestCase):
    """The Windows screen's terminal size."""

    def test_falls_back_to_80x24_for_output_other_than_stdout(self):
        """An output stream without a console buffer keeps the 80 columns by 24 rows fallback."""
        s = _win32_raw_display.Screen()

        with mock.patch.object(s, "_term_output_file", mock.Mock()):
            cols, rows = s.get_cols_rows()

        self.assertEqual((80, 24), (cols, rows))
        self.assertEqual(24, s.maxrow)
        self.assertEqual((80, 24), s._last_cols_rows)  # a restart compares the console with the size drawn

    def test_uses_the_visible_window_of_the_console_buffer(self):
        """The size is the visible window, not the whole buffer with its scrollback."""
        info = _win32.CONSOLE_SCREEN_BUFFER_INFO()
        info.dwSize.X, info.dwSize.Y = 120, 9001
        info.srWindow.Left, info.srWindow.Top, info.srWindow.Right, info.srWindow.Bottom = 10, 8950, 109, 8979
        s = _win32_raw_display.Screen()

        with (
            mock.patch.object(s, "_term_output_file", sys.stdout),
            mock.patch.object(_win32, "GetStdHandle"),
            mock.patch.object(_win32, "CONSOLE_SCREEN_BUFFER_INFO", return_value=info),
            mock.patch.object(_win32, "GetConsoleScreenBufferInfo", return_value=1),
        ):
            cols, rows = s.get_cols_rows()

        self.assertEqual((100, 30), (cols, rows))
        self.assertEqual(30, s.maxrow)
        self.assertEqual((100, 30), s._last_cols_rows)

    def test_reading_the_size_handles_the_resize_reported_last(self) -> None:
        """Report a resize that follows one the application handled by reading the size, with no input between."""
        s = _win32_raw_display.Screen()
        s._resized = True
        first, _raw = s.parse_input(None, None, [])

        with mock.patch.object(s, "_term_output_file", mock.Mock()):
            s.get_cols_rows()
        s._resized = True
        second, _raw = s.parse_input(None, None, [])

        self.assertEqual(["window resize"], first)
        self.assertEqual(["window resize"], second)


@unittest.skipUnless(IS_WINDOWS, "_win32_raw_display needs the Windows console API")
class TestTitle(unittest.TestCase):
    """The window title of a Windows console, which has no title stack."""

    def test_console_title_is_set_and_given_back_through_the_console_api(self) -> None:
        """A console gets the title through the console API, and its own title back; nothing is written."""
        for label, old_title, restored in (("title read", "shell", ["shell"]), ("read failed", "", [])):
            with self.subTest(label):
                s = _win32_raw_display.Screen()
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                titles: list[str] = []

                def get_title(buffer: ctypes.Array[ctypes.c_wchar], _size: int, title: str = old_title) -> int:
                    buffer.value = title
                    return len(title)

                with (
                    mock.patch.object(_win32, "GetConsoleTitleW", side_effect=get_title),
                    mock.patch.object(_win32, "SetConsoleTitleW", side_effect=titles.append),
                    mock.patch.object(s, "_console_mode_active", True),
                    mock.patch.object(s, "_started", True),
                ):
                    s.set_title("app")
                    s.set_title(None)

                self.assertEqual(["app", *restored], titles)
                self.assertEqual([], written)

    def test_title_outside_a_console_uses_the_title_stack(self) -> None:
        """Without a console, such as in a terminal emulator running over a pipe, the escape sequences are written."""
        s = _win32_raw_display.Screen()
        s.term = "xterm-256color"
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        with (
            mock.patch.object(_win32, "SetConsoleTitleW") as set_title,
            mock.patch.object(s, "_started", True),
        ):
            s.set_title("app")
            s.set_title(None)

        set_title.assert_not_called()
        self.assertEqual("\x1b[22;0t\x1b]2;app\x07\x1b[23;0t", "".join(written))

    def test_stop_sequence_leaves_out_what_the_console_api_restores(self) -> None:
        """A console's title comes back through the console API, so the stop sequence carries no title pop.

        Outside a console it does, and a console without VT processing gets no sequences at all.
        """
        for label, console in (("console", True), ("terminal emulator", False)):
            with self.subTest(label):
                s = _win32_raw_display.Screen()
                s.term = "xterm-256color"
                s._title_saved = True
                s._drawn_cursor_shape = 6
                with mock.patch.object(s, "_console_mode_active", console), mock.patch.object(s, "_started", True):
                    sequence = s.stop_sequence()
                self.assertEqual(not console, escape.TITLE_POP in sequence)
                self.assertIn(f"{escape.CSI}0 q", sequence)
                self.assertIn(escape.SHOW_CURSOR, sequence)
                # the console reader reports resizes, and the screen never sets the terminal's mode 2048
                self.assertTrue(s._in_band_resize)
                self.assertNotIn(escape.PrivateMode.IN_BAND_RESIZE.disable_seq, sequence)

        s = _win32_raw_display.Screen()
        s._console_without_vt = True
        with mock.patch.object(s, "_started", True):
            self.assertEqual("", s.stop_sequence())


@unittest.skipUnless(IS_WINDOWS, "_win32_raw_display needs the Windows console API")
class TestColorProbe(unittest.TestCase):
    """The Windows screen sends the rendition probe as the POSIX one does, and takes the colour count it confirms."""

    def test_probe_after_the_alternate_screen_report_and_its_reply(self) -> None:
        s = _win32_raw_display.Screen()
        s.term = "xterm-256color"
        s._terminal_properties = dataclasses.replace(s._terminal_properties, colors=16, fg_bright_is_bold=False)
        s._colors_from_environment = False
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        attr = AttrSpec("light red,bold", "dark blue")
        canvas = TextCanvas([b"ab"], [[(attr, 2)]], maxcol=2)

        with (
            mock.patch.object(s, "_is_real_terminal", return_value=True),
            mock.patch.object(s, "_started", True),
            mock.patch.object(s, "_alternate_buffer", True),
        ):
            s._detect_terminal_modes()
            s.draw_screen((2, 1), canvas)
            s.parse_input(None, None, list(b"\x1b[?1049;1$y\x1b[?62;22c"))

            self.assertEqual("\x1b[48:2::135:175:215m\x1bP$qm\x1b\\\x1b[49m\x1b[c\x1b[0;91;1;44m", written[-1])
            s.parse_input(None, None, list(b"\x1bP1$r0;48:5:110m\x1b\\\x1b[?62;22c"))

        self.assertEqual(256, s.colors)


class _Console:
    """A Windows console input whose mode the tests read and set through patched console API calls."""

    def __init__(self, mode: int | None) -> None:
        """Start with *mode*; ``None`` stands for input that is no console."""
        self.mode = mode
        self.refuse = False
        self.set_modes: list[int] = []

    def get_mode(self, _handle: str, mode: typing.Any) -> int:
        if self.mode is None:
            return 0
        mode._obj.value = self.mode
        return 1

    def set_mode(self, _handle: str, mode: int) -> int:
        self.set_modes.append(mode)
        if self.refuse:
            return 0
        self.mode = mode
        return 1

    @contextlib.contextmanager
    def patched(self) -> collections.abc.Iterator[None]:
        """Patch the console API calls with this console."""
        with (
            mock.patch.object(_win32, "GetStdHandle", return_value="in"),
            mock.patch.object(_win32, "GetConsoleMode", side_effect=self.get_mode),
            mock.patch.object(_win32, "SetConsoleMode", side_effect=self.set_mode),
        ):
            yield


@unittest.skipUnless(IS_WINDOWS, "the signal keys of a Windows console need the Windows console API")
class TestSignalKeys(unittest.TestCase):
    """Ctrl+C on a Windows console: a signal in its processed input mode, a key without it."""

    # a console's default input modes, with the processed input mode among them
    DEFAULT_MODE = 0x01F7
    PROCESSED = 0x0001
    SIGNAL = (b"\x03", b"\x00", b"\x00", b"\x00", b"\x00")
    KEY = (b"\x00", b"\x00", b"\x00", b"\x00", b"\x00")

    def test_ctrl_c_is_turned_into_a_key_and_back(self) -> None:
        """Turn the processed input mode off for "undefined", and on again with the settings it returned."""
        console = _Console(self.DEFAULT_MODE)
        terminal = RealTerminal()
        with console.patched():
            old = terminal.tty_signal_keys()
            self.assertEqual(self.SIGNAL, old)
            self.assertEqual(old, terminal.tty_signal_keys(*(["undefined"] * 5)))
            self.assertEqual(self.DEFAULT_MODE & ~self.PROCESSED, console.mode)
            self.assertEqual(self.KEY, terminal.tty_signal_keys())
            terminal.tty_signal_keys(*old)
        self.assertEqual(self.DEFAULT_MODE, console.mode)
        self.assertEqual(2, len(console.set_modes))

    def test_console_in_the_mode_already_is_left_alone(self) -> None:
        """Set no mode for a key that is already what the console does with Ctrl+C."""
        for mode, intr in ((self.DEFAULT_MODE, b"\x03"), (self.DEFAULT_MODE & ~self.PROCESSED, "undefined")):
            with self.subTest(intr=intr):
                console = _Console(mode)
                with console.patched():
                    RealTerminal().tty_signal_keys(intr)
                self.assertEqual([], console.set_modes)

    def test_input_that_is_no_console(self) -> None:
        """Return None and set nothing for input that is no console."""
        console = _Console(None)
        with console.patched():
            self.assertIsNone(RealTerminal().tty_signal_keys("undefined"))
        self.assertEqual([], console.set_modes)

    def test_refused_mode_raises(self) -> None:
        """Raise the console's error when it refuses the mode."""
        console = _Console(self.DEFAULT_MODE)
        console.refuse = True
        with console.patched(), self.assertRaises(OSError):
            RealTerminal().tty_signal_keys("undefined")

    def test_focused_terminal_gets_ctrl_c_as_a_key(self) -> None:
        """Let Ctrl+C reach a Terminal while it has the focus, and make it a signal again when the focus leaves."""
        console = _Console(self.DEFAULT_MODE)
        # entered first, so the terminate() cleanup below still runs against the patched console
        self.enterContext(console.patched())
        transport = mock.create_autospec(urwid.TerminalTransport, instance=True)
        term = urwid.Terminal(transport=transport, main_loop=mock.create_autospec(urwid.EventLoop, instance=True))
        self.addCleanup(term.terminate)
        term.change_focus(True)
        self.assertEqual(self.DEFAULT_MODE & ~self.PROCESSED, console.mode)
        term.change_focus(False)
        self.assertEqual(self.DEFAULT_MODE, console.mode)
