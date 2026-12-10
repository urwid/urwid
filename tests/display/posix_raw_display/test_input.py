from __future__ import annotations

import contextlib
import errno
import os
import signal
import stat
import struct
import subprocess
import time
import unittest
from unittest import mock

import urwid
from tests.display.posix_raw_display.util import IS_WINDOWS, make_screen
from urwid import signals
from urwid.display import escape
from urwid.display.common import INPUT_DESCRIPTORS_CHANGED

if not IS_WINDOWS:
    import pty

    from urwid.display._posix_raw_display import _GPM_B_LEFT, _GPM_MOD_SHIFT, Screen


def _device_stat(major: int, minor: int, *, file_type: int = stat.S_IFCHR) -> os.stat_result:
    """Build the result `os.fstat` gives for a device node, without touching a real one."""
    return os.stat_result((file_type | 0o620, 0, 0, 1, 0, 0, 0, 0, 0, 0), {"st_rdev": os.makedev(major, minor)})


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestGpmTracking(unittest.TestCase):
    @mock.patch("os.path.isfile", return_value=False)
    def test_start_gpm_tracking_skips_when_mev_missing(self, mock_isfile):
        s = make_screen()
        s._start_gpm_tracking()
        self.assertIsNone(s.gpm_mev)
        mock_isfile.assert_called_once_with("/usr/bin/mev")

    @mock.patch.dict(os.environ, {"TERM": "xterm"})
    @mock.patch("os.path.isfile", return_value=True)
    def test_start_gpm_tracking_skips_when_term_not_linux(self, mock_isfile):
        s = make_screen()
        s._start_gpm_tracking()
        self.assertIsNone(s.gpm_mev)

    @mock.patch.dict(os.environ, {"TERM": "linux"})
    @mock.patch("os.set_blocking")
    @mock.patch("urwid.display._posix_raw_display.Popen")
    @mock.patch("os.path.isfile", return_value=True)
    def test_start_gpm_tracking_success_sets_nonblocking(self, mock_isfile, mock_popen_cls, mock_set_blocking):
        mock_proc = mock.MagicMock()
        mock_proc.stdout.fileno.return_value = 99
        mock_popen_cls.return_value = mock_proc

        s = make_screen()
        with mock.patch("os.fstat", return_value=_device_stat(4, 12)):  # /dev/tty12
            s._start_gpm_tracking()

        mock_popen_cls.assert_called_once_with(
            ["/usr/bin/mev", "-e", "158", "-C", "c"],
            stdin=mock.ANY,
            stdout=mock.ANY,
            close_fds=True,
            encoding="ascii",
        )
        mock_set_blocking.assert_called_once_with(99, False)
        self.assertIs(mock_proc, s.gpm_mev)

    @mock.patch.dict(os.environ, {"TERM": "xterm"})
    @mock.patch("os.set_blocking")
    @mock.patch("urwid.display._posix_raw_display.Popen")
    @mock.patch("os.path.isfile", return_value=True)
    def test_start_gpm_tracking_follows_the_screen_term(self, mock_isfile, mock_popen_cls, mock_set_blocking):
        """The helper starts for every Linux console name the screen's term holds, whatever TERM says now."""
        # pylint: disable=protected-access  # the gpm start is called directly, as in the tests above
        for term, started in (
            ("linux", True),
            ("linux-16color", True),
            ("linux.utf8", True),
            ("linux2.6.26", True),
            ("linux3.0", True),
            ("linuxfoo", False),
            ("screen.linux", False),
        ):
            with self.subTest(term=term):
                mock_popen_cls.reset_mock()
                s = make_screen()
                s.term = term

                with mock.patch("os.fstat", return_value=_device_stat(4, 1)):  # /dev/tty1
                    s._start_gpm_tracking()

                self.assertEqual(started, mock_popen_cls.called)
                self.assertEqual(started, s.gpm_mev is mock_popen_cls.return_value)

    @mock.patch.dict(os.environ, {"TERM": "linux"})
    @mock.patch("os.set_blocking")
    @mock.patch("urwid.display._posix_raw_display.Popen")
    @mock.patch("os.path.isfile", return_value=True)
    def test_start_gpm_tracking_follows_the_input_device(self, mock_isfile, mock_popen_cls, mock_set_blocking):
        """The helper starts only for a virtual console as input, and is attached to it by its number in hex.

        Input through /dev/tty or /dev/console is judged by the terminal TIOCGDEV names behind it.
        """
        enotty = OSError(errno.ENOTTY, "Inappropriate ioctl for device")
        for name, input_stat, behind_alias, console in (
            ("/dev/tty1", _device_stat(4, 1), None, "1"),
            ("/dev/tty12", _device_stat(4, 12), None, "c"),
            ("/dev/tty63", _device_stat(4, 63), None, "3f"),
            ("/dev/tty0, the foreground console", _device_stat(4, 0), None, None),
            ("/dev/ttyS0, a serial port", _device_stat(4, 64), None, None),
            ("/dev/pts/0, a pseudo-terminal", _device_stat(136, 0), None, None),
            ("a block device with the console's number", _device_stat(4, 1, file_type=stat.S_IFBLK), None, None),
            ("/dev/tty on /dev/tty3", _device_stat(5, 0), os.makedev(4, 3), "3"),
            ("/dev/console on /dev/tty1", _device_stat(5, 1), os.makedev(4, 1), "1"),
            ("/dev/tty on /dev/pts/2", _device_stat(5, 0), os.makedev(136, 2), None),
            ("/dev/console on /dev/ttyS0", _device_stat(5, 1), os.makedev(4, 64), None),
            ("/dev/tty without TIOCGDEV", _device_stat(5, 0), enotty, None),
        ):
            with self.subTest(name):
                mock_popen_cls.reset_mock()
                s = make_screen()

                with (
                    mock.patch("os.fstat", return_value=input_stat),
                    mock.patch("fcntl.ioctl") as mock_ioctl,
                    # the real request number depends on the architecture
                    mock.patch("urwid.display._posix_raw_display._TIOCGDEV", 0x5432),
                ):
                    if isinstance(behind_alias, OSError):
                        mock_ioctl.side_effect = behind_alias
                    elif behind_alias is not None:
                        mock_ioctl.return_value = struct.pack("I", behind_alias)
                    s._start_gpm_tracking()

                if behind_alias is None:
                    mock_ioctl.assert_not_called()
                else:
                    mock_ioctl.assert_called_once_with(s._input_fileno(), 0x5432, mock.ANY)
                if console is None:
                    mock_popen_cls.assert_not_called()
                    self.assertIsNone(s.gpm_mev)
                else:
                    self.assertEqual(["/usr/bin/mev", "-e", "158", "-C", console], mock_popen_cls.call_args.args[0])
                    self.assertIs(mock_popen_cls.return_value, s.gpm_mev)

    @mock.patch.dict(os.environ, {"TERM": "linux"})
    @mock.patch("urwid.display._posix_raw_display.Popen")
    @mock.patch("os.path.isfile", return_value=True)
    def test_start_gpm_tracking_skips_when_input_not_a_terminal(self, mock_isfile, mock_popen_cls):
        """A screen reading from a pipe starts no helper, whatever TERM says."""
        s = make_screen()
        s._start_gpm_tracking()
        mock_popen_cls.assert_not_called()
        self.assertIsNone(s.gpm_mev)

    @mock.patch.dict(os.environ, {"TERM": "linux"})
    @mock.patch("urwid.display._posix_raw_display.Popen")
    @mock.patch("os.path.isfile", return_value=True)
    def test_start_gpm_tracking_raises_when_stdout_missing(self, mock_isfile, mock_popen_cls):
        mock_proc = mock.MagicMock()
        mock_proc.stdout = None
        mock_popen_cls.return_value = mock_proc

        s = make_screen()
        with mock.patch("os.fstat", return_value=_device_stat(4, 1)), self.assertRaises(RuntimeError):
            s._start_gpm_tracking()

        mock_proc.kill.assert_called_once()
        mock_proc.__exit__.assert_called_once()

    @mock.patch("os.kill")  # guard: the helper must be stopped through its Popen object only
    def test_stop_gpm_tracking(self, mock_kill):
        """The helper is interrupted, its pipes closed and reaped, and the event loop told to stop watching it."""
        s = make_screen()
        fake_proc = mock.MagicMock()
        s.gpm_mev = fake_proc
        seen = []
        signals.connect_signal(s, INPUT_DESCRIPTORS_CHANGED, lambda: seen.append(s.gpm_mev))

        s._stop_gpm_tracking()

        fake_proc.send_signal.assert_called_once_with(signal.SIGINT)
        fake_proc.wait.assert_called_once_with(1.0)
        fake_proc.kill.assert_not_called()
        fake_proc.__exit__.assert_called_once()
        mock_kill.assert_not_called()
        self.assertIsNone(s.gpm_mev)
        self.assertEqual([None], seen)

    @mock.patch.dict(os.environ, {"TERM": "linux"})
    @mock.patch("os.kill")  # guard: the helper must be stopped through its Popen object only
    @mock.patch("os.set_blocking")
    @mock.patch("urwid.display._posix_raw_display.Popen")
    @mock.patch("os.path.isfile", return_value=True)
    def test_toggling_mouse_tracking_updates_watched_descriptors(
        self, mock_isfile, mock_popen_cls, mock_set_blocking, mock_kill
    ):
        """Turning mouse tracking on and off at run time adds and removes the helper's output from the watch."""
        fake_proc = mock_popen_cls.return_value = mock.MagicMock()
        s = make_screen()
        seen = []
        signals.connect_signal(s, INPUT_DESCRIPTORS_CHANGED, lambda: seen.append(s.gpm_mev))

        with mock.patch("os.fstat", return_value=_device_stat(4, 1)):  # /dev/tty1
            s.set_mouse_tracking(True)
        s.set_mouse_tracking(False)

        self.assertEqual([fake_proc, None], seen)
        fake_proc.__exit__.assert_called_once()
        mock_kill.assert_not_called()

    @mock.patch.dict(os.environ, {"TERM": "linux"})
    @mock.patch("os.kill")  # guard: the helper must be stopped through its Popen object only
    @mock.patch("os.set_blocking")
    @mock.patch("urwid.display._posix_raw_display.Popen")
    @mock.patch("os.path.isfile", return_value=True)
    def test_helper_that_does_not_exit_is_killed(self, mock_isfile, mock_popen_cls, mock_set_blocking, mock_kill):
        """A helper still running after the timeout is killed rather than waited for without limit."""
        fake_proc = mock_popen_cls.return_value = mock.MagicMock()
        fake_proc.wait.side_effect = subprocess.TimeoutExpired("mev", 1.0)
        s = make_screen()

        with mock.patch("os.fstat", return_value=_device_stat(4, 1)):  # /dev/tty1
            s.set_mouse_tracking(True)
        s.set_mouse_tracking(False)

        fake_proc.kill.assert_called_once_with()
        fake_proc.__exit__.assert_called_once()

    def test_stop_gpm_tracking_noop_when_not_tracking(self):
        s = make_screen()
        s._stop_gpm_tracking()  # must not raise
        self.assertIsNone(s.gpm_mev)


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestEncodeGpmEvent(unittest.TestCase):
    @staticmethod
    def _gpm_line(ev_hex: str, x: int, y: int, buttons: int, modifiers_hex: str) -> str:
        # Field layout mirrors what _encode_gpm_event's parser expects:
        #  - event type: hex digits after the last "x"
        #  - x: last whitespace-separated token
        #  - y: first whitespace-separated token (after stripping leading space)
        #  - a 4th field that is ignored
        #  - buttons: last whitespace-separated token, parsed as decimal
        #  - modifiers: hex digits after the last "x"
        return f"Ax{ev_hex}, Ax  {x}, {y} y, dx 0x0, buttons {buttons}, modifiers 0x{modifiers_hex}\n"

    def _screen_with_gpm_line(self, line: str) -> Screen:
        s = make_screen()
        gpm_mev = mock.MagicMock()
        gpm_mev.stdout.readline.return_value = line
        s.gpm_mev = gpm_mev
        return s

    def test_press_left_button(self):
        s = self._screen_with_gpm_line(self._gpm_line("14", 7, 10, _GPM_B_LEFT, "0"))  # ev=20
        s.last_bstate = 0

        result = s._encode_gpm_event()

        self.assertEqual([27, ord("["), ord("M"), 32, 7 + 32, 10 + 32], result)
        self.assertEqual(1, s.last_bstate)
        self.assertFalse(s.gpm_event_pending)

    def test_drag_middle_button(self):
        s = self._screen_with_gpm_line(self._gpm_line("92", 3, 4, 2, "0"))  # ev=146, buttons=GPM_B_MIDDLE
        s.last_bstate = 0

        result = s._encode_gpm_event()

        expected_button = 1 + escape.MouseBit.DRAG + 32
        self.assertEqual([27, ord("["), ord("M"), expected_button, 3 + 32, 4 + 32], result)
        # drag does not change the tracked button state
        self.assertEqual(0, s.last_bstate)

    def test_release_left_button(self):
        s = self._screen_with_gpm_line(self._gpm_line("8", 1, 2, _GPM_B_LEFT, "0"))  # ev=8 (plain "up")
        s.last_bstate = 1  # left button was down

        result = s._encode_gpm_event()

        expected_button = escape.MOUSE_RELEASE_FLAG + 32
        self.assertEqual([27, ord("["), ord("M"), expected_button, 1 + 32, 2 + 32], result)
        self.assertEqual(0, s.last_bstate)

    def test_double_click_release_emits_release_and_multi_click(self):
        s = self._screen_with_gpm_line(self._gpm_line("28", 5, 6, _GPM_B_LEFT, "0"))  # ev=40
        s.last_bstate = 1  # left button was down

        result = s._encode_gpm_event()

        release_button = escape.MOUSE_RELEASE_FLAG + 32
        double_button = escape.MOUSE_MULTIPLE_CLICK_FLAG + 32
        self.assertEqual(
            [
                27,
                ord("["),
                ord("M"),
                release_button,
                5 + 32,
                6 + 32,
                27,
                ord("["),
                ord("M"),
                double_button,
                5 + 32,
                6 + 32,
            ],
            result,
        )
        self.assertEqual(0, s.last_bstate)

    def test_triple_click_press(self):
        s = self._screen_with_gpm_line(self._gpm_line("34", 8, 9, _GPM_B_LEFT, "0"))  # ev=52
        s.last_bstate = 1  # left button already tracked as down from the preceding double click

        result = s._encode_gpm_event()

        triple_button = escape.MOUSE_MULTIPLE_CLICK_FLAG * 2 + 32
        self.assertEqual([27, ord("["), ord("M"), triple_button, 8 + 32, 9 + 32], result)
        self.assertEqual(1, s.last_bstate)

    def test_shift_modifier_is_applied(self):
        s = self._screen_with_gpm_line(self._gpm_line("14", 0, 0, _GPM_B_LEFT, "1"))  # ev=20, mod=GPM_MOD_SHIFT
        s.last_bstate = 0

        result = s._encode_gpm_event()

        # shift maps to xterm's mod bit 4, ORed into the button byte
        self.assertEqual(4 + 32, result[3])
        self.assertEqual(_GPM_MOD_SHIFT, 1)  # sanity: the constant used to build the fixture

    @mock.patch("os.kill")  # guard: the helper must be stopped through its Popen object only
    def test_malformed_line_stops_tracking(self, mock_kill):
        s = self._screen_with_gpm_line("not,enough,fields\n")
        gpm_mev = s.gpm_mev
        seen = []
        signals.connect_signal(s, INPUT_DESCRIPTORS_CHANGED, lambda: seen.append(True))

        result = s._encode_gpm_event()

        self.assertEqual([], result)
        self.assertIsNone(s.gpm_mev)
        self.assertEqual([True], seen)
        gpm_mev.send_signal.assert_called_once_with(signal.SIGINT)
        mock_kill.assert_not_called()


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestReadRawInput(unittest.TestCase):
    def test_reads_bytes_of_several_writes_in_one_call(self):
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = make_screen(read_fd)
        s.write = lambda *_a: None
        s.flush = lambda: None
        s.start()
        self.addCleanup(s.stop)

        os.write(write_fd, b"abc")
        os.write(write_fd, b"def")

        result = s._read_raw_input(1)

        self.assertEqual(bytearray(b"abcdef"), result)

    @mock.patch("urwid.display._raw_display_base._INPUT_READ_LIMIT", 4)
    def test_input_beyond_the_read_limit_is_left_for_the_next_pass(self):
        """One call reads at most the limit, so a producer that keeps writing cannot keep it reading."""
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = make_screen(read_fd)
        s.write = lambda *_a: None
        s.flush = lambda: None
        s.start()
        self.addCleanup(s.stop)

        os.write(write_fd, b"abcdef")

        self.assertEqual(list(b"abcd"), s.get_available_raw_input())
        self.assertEqual(list(b"ef"), s.get_available_raw_input())

    @mock.patch("urwid.display._raw_display_base._INPUT_READ_LIMIT", 4)
    def test_resize_is_reported_after_the_input_read_before_it(self):
        """Report a resize only once the input that was waiting when it came is read, so keys keep their layout."""
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = make_screen(read_fd)
        s.write = lambda *_a: None
        s.flush = lambda: None
        s.start()
        self.addCleanup(s.stop)

        os.write(write_fd, b"abcdef")
        s._sigwinch_handler()

        self.assertEqual(list("abcd"), s.get_input())
        self.assertEqual([*"ef", "window resize"], s.get_input())

    def test_resize_after_the_read_waits_for_the_next_pass(self):
        """Hold a resize that comes after the read, since input typed before it can have arrived after the read."""
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = make_screen(read_fd)
        s.write = lambda *_a: None
        s.flush = lambda: None
        s.start()
        self.addCleanup(s.stop)

        os.write(write_fd, b"a")
        codes = s.get_available_raw_input()
        os.write(write_fd, b"b")
        s._sigwinch_handler()

        self.assertEqual(["a"], s.parse_input(None, None, codes)[0])
        self.assertEqual(["b", "window resize"], s.get_input())

    def test_resize_comes_after_a_burst_waiting_on_a_terminal(self):
        """Report a resize after all input typed before it, though a terminal returns it over several short reads."""
        try:
            master, slave = pty.openpty()
        except OSError as exc:
            self.skipTest(f"no pseudo-terminal available: {exc}")
        self.addCleanup(os.close, master)
        s = make_screen(slave)
        s.write = lambda *_a: None
        s.flush = lambda: None
        # a finite wait, so a resize that is never reported fails the test instead of hanging it
        s.set_input_timeouts(max_wait=0.1)
        s.start()
        self.addCleanup(s.stop)
        # More than one read of the Linux line discipline buffer.
        # A system with a smaller pseudo-terminal queue takes what fits, since a blocking write would wait forever.
        os.set_blocking(master, False)
        data = b"a" * os.write(master, b"a" * 10000)
        s._sigwinch_handler()
        keys: list[str] = []
        for _ in range(100):
            keys += s.get_input()
            if "window resize" in keys:
                break

        self.assertEqual([*data.decode(), "window resize"], keys)

    def test_returns_empty_on_timeout_with_nothing_available(self):
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = make_screen(read_fd)
        s.write = lambda *_a: None
        s.flush = lambda: None
        s.start()
        self.addCleanup(s.stop)

        result = s._read_raw_input(0)

        self.assertEqual(bytearray(), result)

    def test_raises_input_closed_error_on_eof(self):
        """Raise InputClosedError at end of file, from the raw read and from get_input().

        It is a RuntimeError, so a handler for that still catches it.
        """
        for label, read in (
            ("raw read", lambda screen: screen._read_raw_input(1)),
            ("get_input()", lambda screen: screen.get_input()),
        ):
            with self.subTest(label):
                read_fd, write_fd = os.pipe()
                input_file = os.fdopen(read_fd, "rb", buffering=0)
                self.addCleanup(input_file.close)
                output_file = open(os.devnull, "w")  # noqa: SIM115  # closed by the cleanup
                self.addCleanup(output_file.close)
                s = Screen(input=input_file, output=output_file)
                s.write = lambda *_a: None
                s.flush = lambda: None
                s.start()
                self.addCleanup(s.stop)

                os.close(write_fd)  # EOF with nothing ever written

                with self.assertRaises(urwid.InputClosedError) as ctx:
                    read(s)
                self.assertIsInstance(ctx.exception, RuntimeError)


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestMouseTracking(unittest.TestCase):
    def test_enable_writes_the_sequence_when_support_is_unresolved(self):
        s = make_screen()
        written: list[str] = []
        s.write = written.append

        s._mouse_tracking(True)

        self.assertIn(escape.MOUSE_TRACKING_ON, written)
        self.assertTrue(s._mouse_tracking_enabled)

    def test_enable_is_a_noop_once_confirmed_unsupported(self):
        s = make_screen()
        s.modes.mouse_reporting = False
        written: list[str] = []
        s.write = written.append

        s._mouse_tracking(True)

        self.assertEqual([], written)
        self.assertFalse(s._mouse_tracking_enabled)

    def test_becoming_confirmed_unsupported_resets_a_previously_enabled_state(self):
        s = make_screen()
        s.write = lambda *_a: None
        s._mouse_tracking(True)
        self.assertTrue(s._mouse_tracking_enabled)

        s.modes.mouse_reporting = False
        s._mouse_tracking(True)

        self.assertFalse(s._mouse_tracking_enabled)

    def test_disable_always_writes_the_sequence(self):
        s = make_screen()
        s.modes.mouse_reporting = False
        written: list[str] = []
        s.write = written.append

        s._mouse_tracking(False)

        self.assertIn(escape.MOUSE_TRACKING_OFF, written)
        self.assertFalse(s._mouse_tracking_enabled)

    def test_set_mouse_tracking_is_a_noop_when_already_at_the_requested_state(self):
        s = make_screen()
        written: list[str] = []
        s.write = written.append

        s.set_mouse_tracking(False)  # already disabled by default

        self.assertEqual([], written)

    @mock.patch("urwid.display._posix_raw_display.Screen._start_gpm_tracking")
    def test_stop_and_restart_keeps_mouse_tracking(self, _mock_start_gpm_tracking: mock.Mock) -> None:
        """A restarted screen turns on the mouse tracking the application enabled before the stop."""
        s = make_screen()
        written: list[str] = []
        self.addCleanup(s.stop)
        with mock.patch.object(s, "write", written.append):
            s.start()
            s.set_mouse_tracking(True)

            s.stop()
            self.assertIn(escape.MOUSE_TRACKING_OFF, "".join(written))
            written.clear()
            s.start()

        self.assertIn(escape.MOUSE_TRACKING_ON, "".join(written))


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestGetInputDescriptors(unittest.TestCase):
    def test_empty_when_not_started(self):
        s = make_screen()
        self.assertEqual([], s.get_input_descriptors())

    @mock.patch("os.waitpid")
    @mock.patch("os.kill")
    def test_includes_gpm_stdout_when_tracking_and_started(self, mock_kill, mock_waitpid):
        s = make_screen()
        s.write = lambda *_a: None
        s.flush = lambda: None
        s.start()

        gpm_mev = mock.MagicMock()
        gpm_mev.pid = 4343
        s.gpm_mev = gpm_mev

        descriptors = s.get_input_descriptors()

        self.assertIn(gpm_mev.stdout, descriptors)

        # stop() while the os.kill/os.waitpid mocks are still active, since _stop_gpm_tracking()
        # would otherwise try to signal a fake pid for real.
        s.stop()


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestGetColsRows(unittest.TestCase):
    @mock.patch("fcntl.ioctl")
    def test_uses_ioctl_result(self, mock_ioctl):
        """Return the size the device holds, whose fields are unsigned shorts, also above 32767."""
        for rows, cols in ((40, 100), (40000, 65535)):
            with self.subTest(rows=rows, cols=cols):
                mock_ioctl.return_value = struct.pack("HHHH", rows, cols, 0, 0)
                s = make_screen()

                self.assertEqual((cols, rows), s.get_cols_rows())
                self.assertEqual(rows, s.maxrow)

    @mock.patch("fcntl.ioctl")
    def test_falls_back_to_80x24_for_ansi_vt100_when_ioctl_gives_non_positive(self, mock_ioctl):
        """TERM names the terminal in any case."""
        mock_ioctl.return_value = struct.pack("hhhh", 0, 0, 0, 0)
        for term in ("ansi", "VT100"):
            with self.subTest(term=term):
                s = make_screen()
                s.term = term

                cols, rows = s.get_cols_rows()

                self.assertEqual((80, 24), (cols, rows))

    @mock.patch("fcntl.ioctl")
    def test_reported_size_is_used_until_the_next_sigwinch(self, mock_ioctl):
        """A window size report sets the size, even where the system's size never changes; SIGWINCH reads it again."""
        mock_ioctl.return_value = struct.pack("hhhh", 24, 80, 0, 0)
        s = make_screen()
        s._in_band_resize = True

        keys, _raw = s.parse_input(None, None, list(escape.window_size_report(100, 30).encode()))

        self.assertEqual(["window resize"], keys)
        self.assertEqual((100, 30), s.get_cols_rows())
        self.assertEqual(30, s.maxrow)

        s._sigwinch_handler()
        keys, _raw = s.parse_input(None, None, [])

        self.assertEqual(["window resize"], keys)
        self.assertEqual((80, 24), s.get_cols_rows())

    @mock.patch("fcntl.ioctl")
    def test_report_is_a_resize_before_its_sigwinch_is_handled(self, mock_ioctl):
        """Report a resize at the report's place while the device has the new size and SIGWINCH is not handled yet.

        The terminal sets the size before it sends the report, and an event loop can read the input first.
        """
        mock_ioctl.return_value = struct.pack("hhhh", 24, 80, 0, 0)
        s = make_screen()
        s._in_band_resize = True
        self.assertEqual((80, 24), s.get_cols_rows())
        mock_ioctl.return_value = struct.pack("hhhh", 30, 100, 0, 0)

        keys, _raw = s.parse_input(None, None, [*escape.window_size_report(100, 30).encode(), ord("x")])

        self.assertEqual(["window resize", "x"], keys)
        self.assertEqual((100, 30), s.get_cols_rows())

    @mock.patch("fcntl.ioctl")
    def test_start_reads_the_bottom_row_without_recording_the_size(self, mock_ioctl):
        """Take the rows the terminal has now when a run that had a bottom row starts again.

        No get_cols_rows() call is needed for the stop to leave below them.
        The size the application read stays as it was, so a report of the new size is still a resize.
        """
        mock_ioctl.return_value = struct.pack("HHHH", 24, 80, 0, 0)
        s = make_screen()
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        self.assertEqual((80, 24), s.get_cols_rows())
        s.start()
        s.stop()
        mock_ioctl.return_value = struct.pack("HHHH", 30, 100, 0, 0)  # resized while stopped
        written.clear()

        s.start()
        s.stop()

        self.assertEqual(30, s.maxrow)
        self.assertIn(escape.set_cursor_position(0, 30), "".join(written))
        self.assertEqual((80, 24), s._last_cols_rows)

    @mock.patch("fcntl.ioctl")
    def test_start_reports_a_terminal_resized_while_stopped(self, mock_ioctl):
        """Report a resize made while the screen was stopped before the first input after the start.

        The resize counts when the size differs from the one the application read.
        No SIGWINCH handler of the screen runs while it is stopped, as while an external editor runs.
        On a terminal the start asks for a status report, and the resize goes where the reply is:
        input before it was sent before the start, such as a click still on its way when the stop discarded the rest.
        Input that can be from before the stop otherwise keeps the resize after it.
        That is the rest of a cut-short sequence, and anything waiting in input that is not a terminal.
        """

        class StatusLine(Screen):
            """A screen that keeps its last row for itself, sizing the rest from this screen's size."""

            def get_cols_rows(self) -> tuple[int, int]:
                cols, rows = super().get_cols_rows()
                return cols, rows - 1

        x = ord("x")
        reply = [*b"\x1b[0n"]
        click = [*b"\x1b[<0;3;2M"]
        for label, screen_class, terminal, read_size, (cols, rows), pending, codes, expected in (
            ("resized while stopped", Screen, True, True, (100, 30), [], [*reply, x], ["window resize", "x"]),
            (
                "click on its way at the stop",
                Screen,
                True,
                True,
                (100, 30),
                [],
                [*click, *reply, x],
                [("mouse press", 1, 2, 1), "window resize", "x"],
            ),
            ("unchanged", Screen, True, True, (80, 24), [], [x], ["x"]),
            ("size never read", Screen, True, False, (100, 30), [], [x], ["x"]),
            (
                "subclass sizing from this screen",
                StatusLine,
                True,
                True,
                (100, 30),
                [],
                [*reply, x],
                ["window resize", "x"],
            ),
            ("input not a terminal", Screen, False, True, (100, 30), [], [x], ["x", "window resize"]),
            (
                "rest of a sequence from before",
                Screen,
                True,
                True,
                (100, 30),
                [27],
                [27, x],
                ["meta x", "window resize"],
            ),
        ):
            with self.subTest(label):
                mock_ioctl.return_value = struct.pack("HHHH", 24, 80, 0, 0)
                input_fd = None
                if terminal:
                    master, input_fd = pty.openpty()
                    self.addCleanup(os.close, master)
                s = make_screen(input_fd, screen_class=screen_class)
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                if read_size:
                    s.get_cols_rows()
                s.start()
                self.addCleanup(s.stop)
                s.stop()
                s._partial_codes = pending
                mock_ioctl.return_value = struct.pack("HHHH", rows, cols, 0, 0)
                written.clear()

                s.start()
                keys, _raw = s.parse_input(None, None, codes)
                s.stop()

                self.assertEqual(expected, keys)
                # the codes carry a reply where the start asks
                self.assertEqual(bytes(reply) in bytes(codes), escape.REPORT_STATUS in "".join(written))
                if read_size:
                    s.get_cols_rows()
                    self.assertEqual((cols, rows), s._last_cols_rows)

    @mock.patch("fcntl.ioctl")
    def test_start_after_a_run_that_reported_no_resize_reports_one(self, mock_ioctl):
        """A resize a run stopped before reporting is merged with the next start's, and goes at that start's reply.

        Both starts ask for a status report, and both replies are taken off the input.
        """
        mock_ioctl.return_value = struct.pack("HHHH", 24, 80, 0, 0)
        master, input_fd = pty.openpty()
        self.addCleanup(os.close, master)
        s = make_screen(input_fd)
        s.write = lambda _data: None
        s.flush = lambda: None
        s.get_cols_rows()
        s.start()
        self.addCleanup(s.stop)
        for cols in (100, 120):
            s.stop()
            mock_ioctl.return_value = struct.pack("HHHH", 30, cols, 0, 0)
            s.start()

        keys, _raw = s.parse_input(None, None, [*b"\x1b[0n\x1b[0nx"])

        self.assertEqual(["window resize", "x"], keys)

    @mock.patch("fcntl.ioctl")
    def test_start_wakes_the_input_loop_for_a_resize_an_earlier_run_left(self, mock_ioctl):
        """A start of the same size wakes the input loop for a resize the earlier run stopped before reporting.

        Without input nothing else makes a pass that reports it, or that sets the alarm of its wait again.
        """
        mock_ioctl.return_value = struct.pack("HHHH", 24, 80, 0, 0)
        master, input_fd = pty.openpty()
        self.addCleanup(os.close, master)
        s = make_screen(input_fd)
        s.write = lambda _data: None
        s.flush = lambda: None
        s.get_cols_rows()
        s.start()
        self.addCleanup(s.stop)
        s._resized = s._resize_at_status_reply = True
        s._status_requests = [time.monotonic()]
        s.stop()
        with contextlib.suppress(BlockingIOError):
            s._resize_pipe_rd.recv(16)

        s.start()

        self.assertEqual(b"R", s._resize_pipe_rd.recv(16))

    @mock.patch("fcntl.ioctl")
    def test_run_that_never_read_the_size_moves_no_cursor(self, mock_ioctl):
        """A run that only reads keys has no bottom row, so its stop leaves the cursor where it is."""
        mock_ioctl.return_value = struct.pack("HHHH", 24, 80, 0, 0)
        s = make_screen()
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        s.start(alternate_buffer=False)
        s.stop()

        self.assertIsNone(s.maxrow)
        self.assertNotIn(escape.set_cursor_position(0, 24), "".join(written))

    @mock.patch("fcntl.ioctl", side_effect=OSError)  # as on a socket
    def test_start_keeps_the_bottom_row_of_a_subclass_with_its_own_size(self, mock_ioctl):
        """A subclass with its own get_cols_rows() keeps the bottom row it set, not the 24 rows this screen reads."""

        class OwnSize(Screen):
            """A screen whose size comes from elsewhere than its terminal, as on a socket."""

            def get_cols_rows(self) -> tuple[int, int]:
                return 80, 50

        # moved_to: which of the candidate rows (12 from the earlier run, 24 from this screen's size,
        # 50 from the subclass's size) the stop moves the cursor to
        for label, earlier_row, moved_to in (
            ("no row set", None, []),
            ("row set by an earlier run", 12, [12]),
        ):
            with self.subTest(label):
                s = make_screen(screen_class=OwnSize)
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s.maxrow = earlier_row

                s.start()
                s.stop()

                self.assertEqual(earlier_row, s.maxrow)
                output = "".join(written)
                self.assertEqual(
                    moved_to, [row for row in (12, 24, 50) if escape.set_cursor_position(0, row) in output]
                )

    @mock.patch("fcntl.ioctl", side_effect=OSError)
    def test_falls_back_to_80x24_when_ioctl_fails(self, mock_ioctl):
        """An output that is not a terminal reports 80 columns by 24 rows."""
        s = make_screen()

        cols, rows = s.get_cols_rows()

        self.assertEqual((80, 24), (cols, rows))
        self.assertEqual(24, s.maxrow)
