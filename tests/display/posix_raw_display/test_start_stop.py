from __future__ import annotations

import errno
import functools
import itertools
import os
import signal
import typing
import unittest
from unittest import mock

import urwid
from tests.display.posix_raw_display.util import (
    IS_WINDOWS,
    make_screen,
    normal_buffer_screen,
    send_mode_queries,
)
from tests.display.raw_display.util import (
    BUFFER_CHOICES,
    LineTerminal,
    draw_letters,
    normal_buffer_runs,
    started_buffers,
)
from urwid.display import escape

if typing.TYPE_CHECKING:
    from collections.abc import Callable

if not IS_WINDOWS:
    import pty
    import termios
    import tty

    from urwid.display._posix_raw_display import Screen


class _StrictBytes(bytes):
    """A termios key that fails on comparison with a str, as `python -bb` makes every bytes object do."""

    __hash__ = bytes.__hash__

    def __eq__(self, other: object) -> bool:
        if isinstance(other, str):
            raise BytesWarning(f"comparison of {self!r} with {other!r}")
        return super().__eq__(other)


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestStartStop(unittest.TestCase):
    def test_start_stop_not_a_tty(self):
        """Termios is left untouched when the input fd is not a tty (a pipe here)."""
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = make_screen(
            read_fd,
            bracketed_paste_mode=True,
            focus_reporting=True,
            color_scheme_reporting=True,
        )
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        s.start()
        self.addCleanup(s.stop)

        output = "".join(written)
        self.assertIn(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.enable_seq, output)
        self.assertIn(escape.PrivateMode.BRACKETED_PASTE.enable_seq, output)
        self.assertIn(escape.PrivateMode.FOCUS_REPORTING.enable_seq, output)
        self.assertIn(escape.PrivateMode.COLOR_SCHEME_REPORTING.enable_seq + escape.REPORT_COLOR_SCHEME, output)
        self.assertIsNone(s._old_termios_settings)

        written.clear()
        s.stop()
        output = "".join(written)
        self.assertIn(escape.PrivateMode.BRACKETED_PASTE.disable_seq, output)
        self.assertIn(escape.PrivateMode.FOCUS_REPORTING.disable_seq, output)
        self.assertIn(escape.PrivateMode.COLOR_SCHEME_REPORTING.disable_seq, output)

    def test_alternate_scroll_is_set_while_running_and_set_back(self) -> None:
        """Set alternate scroll mode on start, and set back the state the terminal reported on stop.

        Left to the terminal by default, the mode is neither queried nor written.
        Without a report, or with one that does not recognise the mode, it stays as the screen set it.
        """
        mode = escape.PrivateMode.ALTERNATE_SCROLL
        for alternate_scroll, report, on_start, on_stop in (
            (None, None, None, None),
            (True, 2, mode.enable_seq, mode.disable_seq),
            (True, 1, mode.enable_seq, mode.enable_seq),
            (False, 3, mode.disable_seq, mode.enable_seq),
            (False, 4, mode.disable_seq, mode.disable_seq),
            (True, 0, mode.enable_seq, None),
            (True, None, mode.enable_seq, None),
            (False, None, mode.disable_seq, None),
        ):
            with self.subTest(alternate_scroll=alternate_scroll, report=report):
                read_fd, write_fd = os.pipe()
                self.addCleanup(os.close, write_fd)
                s = make_screen(
                    read_fd,
                    alternate_scroll=alternate_scroll,
                )
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                send_mode_queries(s)
                self.assertEqual(alternate_scroll is not None, mode.query in "".join(written))

                s.start()
                self.addCleanup(s.stop)
                if report is not None:
                    s._apply_terminal_reports([("private mode report", mode, report)])
                started = "".join(written)
                written.clear()
                s.stop()
                stopped = "".join(written)

                for output, expected in ((started, on_start), (stopped, on_stop)):
                    sent = [seq for seq in (mode.enable_seq, mode.disable_seq) if seq in output]
                    self.assertEqual([] if expected is None else [expected], sent)

        with self.subTest("a stop after a start that did not set it"):
            read_fd, write_fd = os.pipe()
            self.addCleanup(os.close, write_fd)
            s = make_screen(
                read_fd,
                alternate_scroll=True,
            )
            written = []
            s.write = written.append
            s._write_alternate_scroll(restore=True)
            self.assertEqual([], written)

    def test_stop_sequence_is_what_stop_writes(self) -> None:
        """``stop_sequence()`` returns what the next ``stop()`` writes, changes nothing, and is empty when stopped."""

        def kitty(s: Screen) -> None:
            s.modes.kitty_keyboard = True

        def linux(s: Screen) -> None:
            s.term = "linux"

        def changed_palette(s: Screen) -> None:
            s.modify_terminal_palette([(1, 255, 0, 0)])

        def reported_alternate_scroll(s: Screen) -> None:
            s._alternate_scroll_reported = False

        def modify_other_keys(s: Screen) -> None:
            s.modes.kitty_keyboard = False
            s.modes.modify_other_keys = True

        def fbterm(s: Screen) -> None:
            s.term = "fbterm"

        def in_band_resize(s: Screen) -> None:
            s._set_in_band_resize(True)

        def hyperlinks(s: Screen) -> None:
            s.set_terminal_properties(hyperlinks=True)

        def nothing(_s: Screen) -> None:
            pass

        def drawn_frame(s: Screen) -> None:
            # the terminal keeps the frame's width up to the stop
            self.enterContext(mock.patch.object(s, "_system_cols_rows", return_value=(10, 5)))
            draw_letters(s, "abc", 10, 5)

        def drawn_cursor_shape(s: Screen) -> None:
            """Draw a frame whose cursor has a shape."""
            s.set_cursor_shape("bar")
            canvas = urwid.Edit("x").render((10,), focus=True)
            s.draw_screen((10, canvas.rows()), canvas)

        # name, screen options, set-up before start, set-up after start, a sequence the result must contain
        cases: tuple[
            tuple[str, dict[str, typing.Any], Callable[[Screen], None], Callable[[Screen], None], str], ...
        ] = (
            ("plain", {}, nothing, nothing, escape.SHOW_CURSOR),
            (
                "modes",
                {"bracketed_paste_mode": True, "focus_reporting": True, "color_scheme_reporting": True},
                nothing,
                nothing,
                escape.PrivateMode.BRACKETED_PASTE.disable_seq
                + escape.PrivateMode.FOCUS_REPORTING.disable_seq
                + escape.PrivateMode.COLOR_SCHEME_REPORTING.disable_seq,
            ),
            ("kitty keyboard", {"extended_keys": True}, kitty, nothing, escape.KITTY_KEYBOARD_POP),
            ("palette", {}, nothing, changed_palette, f"{escape.OSC}104;1{escape.ST}"),
            ("linux palette", {}, linux, changed_palette, escape.LINUX_RESET_PALETTE),
            ("title", {}, nothing, lambda s: s.set_title("app"), escape.TITLE_POP),
            ("progress", {}, nothing, lambda s: s.set_progress("normal", percent=5), f"{escape.SET_PROGRESS}0;0"),
            ("cursor shape", {}, nothing, drawn_cursor_shape, f"{escape.CSI}0 q"),
            (
                "alternate scroll",
                {"alternate_scroll": True},
                nothing,
                reported_alternate_scroll,
                escape.PrivateMode.ALTERNATE_SCROLL.disable_seq,
            ),
            ("mouse", {}, nothing, lambda s: s.set_mouse_tracking(), escape.MOUSE_TRACKING_OFF),
            (
                "modify other keys",
                {"extended_keys": True},
                modify_other_keys,
                nothing,
                escape.set_modify_other_keys(None),
            ),
            ("fbterm palette", {}, fbterm, changed_palette, escape.SHOW_CURSOR),
            ("in-band resize", {}, nothing, in_band_resize, escape.PrivateMode.IN_BAND_RESIZE.disable_seq),
            ("hyperlinks", {}, hyperlinks, nothing, escape.HYPERLINK_CLOSE),
            ("erase on exit", {"erase_on_exit": True}, nothing, drawn_frame, escape.ERASE_IN_DISPLAY_BELOW),
        )
        for name, options, before_start, after_start, expected in cases:
            with self.subTest(name):
                s = make_screen(**options)
                before_start(s)
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                self.assertEqual("", s.stop_sequence())
                s.start(alternate_buffer=name not in {"plain", "erase on exit"})
                after_start(s)
                sequence = s.stop_sequence()
                self.assertIn(expected, sequence)
                self.assertEqual(sequence, s.stop_sequence())
                written.clear()
                s.stop()
                self.assertEqual("".join(written), sequence)
                self.assertEqual("", s.stop_sequence())

    @mock.patch("termios.tcsetattr")
    @mock.patch("termios.tcgetattr")
    @mock.patch("tty.setcbreak")
    @mock.patch("os.isatty", return_value=True)
    def test_start_stop_saves_and_restores_termios_for_a_tty(
        self,
        mock_isatty,
        mock_setcbreak,
        mock_tcgetattr,
        mock_tcsetattr,
    ):
        """`start()` clears IEXTEN and FLUSHO and keeps ISIG as it was; `stop()` restores the saved attributes."""
        for name, lflag in (
            ("IEXTEN | ISIG", termios.IEXTEN | termios.ISIG),
            ("IEXTEN | FLUSHO | ISIG", termios.IEXTEN | termios.FLUSHO | termios.ISIG),
            ("ISIG", termios.ISIG),
            ("IEXTEN", termios.IEXTEN),
            ("none", 0),
        ):
            with self.subTest(lflag=name):
                for patched in (mock_tcgetattr, mock_tcsetattr, mock_setcbreak):
                    patched.reset_mock()
                # A minimally realistic termios attribute list: [iflag, oflag, cflag, lflag, ispeed,
                # ospeed, cc], with `cc` large enough to index by any of the VINTR/VQUIT/... constants
                # that tty_signal_keys() reads out of it. A fresh list per call, as termios returns.
                mock_tcgetattr.side_effect = lambda fd, lflag=lflag: [0, 0, 0, lflag, 0, 0, [0] * 32]
                s = make_screen()
                s.write = lambda data: None
                s.flush = lambda: None

                s.start()
                self.addCleanup(s.stop)

                fd = s._input_fileno()
                mock_tcgetattr.assert_any_call(fd)
                mock_setcbreak.assert_called_once_with(fd)
                mock_tcsetattr.assert_any_call(
                    fd, termios.TCSANOW, [0, 0, 0, lflag & ~(termios.IEXTEN | termios.FLUSHO), 0, 0, [0] * 32]
                )
                self.assertEqual([0, 0, 0, lflag, 0, 0, [0] * 32], s._old_termios_settings)

                s.stop()
                mock_tcsetattr.assert_any_call(fd, termios.TCSAFLUSH, [0, 0, 0, lflag, 0, 0, [0] * 32])

    @mock.patch.dict(os.environ, {"TERM": "xterm"})  # keeps the gpm helper off
    def test_start_clears_iexten_on_a_real_tty_and_stop_restores_it(self) -> None:
        """The terminal driver accepts the mode `start()` sets, and `stop()` gives back the original in full.

        FLUSHO is set before the start, as a ctrl o typed earlier leaves it.
        """
        for isig in (termios.ISIG, 0):
            with self.subTest(isig=bool(isig)):
                try:
                    master, slave = pty.openpty()
                except OSError as exc:
                    raise unittest.SkipTest(f"no pseudo-terminal available: {exc}") from exc
                self.addCleanup(os.close, master)
                tty_in = os.fdopen(slave, "rb", buffering=0)
                self.addCleanup(tty_in.close)
                tty_out = open(os.devnull, "w")  # noqa: SIM115
                self.addCleanup(tty_out.close)

                mode = termios.tcgetattr(slave)
                mode[tty.LFLAG] |= termios.IEXTEN | termios.FLUSHO | termios.ICANON | termios.ECHO
                mode[tty.LFLAG] = (mode[tty.LFLAG] & ~termios.ISIG) | isig
                termios.tcsetattr(slave, termios.TCSANOW, mode)
                expected = termios.tcgetattr(slave)

                s = Screen(input=tty_in, output=tty_out, bracketed_paste_mode=True, focus_reporting=True)
                self.addCleanup(s.stop)
                s.start()

                lflag = termios.tcgetattr(slave)[tty.LFLAG]
                self.assertFalse(lflag & (termios.IEXTEN | termios.FLUSHO | termios.ICANON | termios.ECHO))
                self.assertEqual(isig, lflag & termios.ISIG)

                s.stop()
                self.assertEqual(expected, termios.tcgetattr(slave))

    def test_signal_keys_of_the_screen_input(self) -> None:
        """Without a file descriptor, read and set the signal keys of the terminal the screen reads, not of stdin."""
        try:
            master, slave = pty.openpty()
        except OSError as exc:
            raise unittest.SkipTest(f"no pseudo-terminal available: {exc}") from exc
        self.addCleanup(os.close, master)
        tty_in = os.fdopen(slave, "rb", buffering=0)
        self.addCleanup(tty_in.close)
        tty_out = open(os.devnull, "w")  # noqa: SIM115
        self.addCleanup(tty_out.close)
        intr = termios.tcgetattr(slave)[tty.CC][termios.VINTR]

        s = Screen(input=tty_in, output=tty_out)
        with mock.patch("sys.stdin.fileno", side_effect=AssertionError("stdin used")):
            old = s.tty_signal_keys(intr="undefined")
            self.assertEqual(intr, old[0])
            self.assertEqual(b"\x00", termios.tcgetattr(slave)[tty.CC][termios.VINTR])
            s.tty_signal_keys(*old)
        self.assertEqual(intr, termios.tcgetattr(slave)[tty.CC][termios.VINTR])

        no_fd = Screen(input=mock.Mock(spec=["read"]), output=tty_out)
        self.assertIsNone(no_fd.tty_signal_keys(intr="undefined"))

    def _pty_screen(self) -> tuple[Screen, int]:
        """Return a screen on a new pseudo-terminal, stopped at the end of the test, and the terminal's descriptor."""
        try:
            master, slave = pty.openpty()
        except OSError as exc:
            raise unittest.SkipTest(f"no pseudo-terminal available: {exc}") from exc
        self.addCleanup(os.close, master)
        tty_in = os.fdopen(slave, "rb", buffering=0)
        self.addCleanup(tty_in.close)
        tty_out = open(os.devnull, "w")  # noqa: SIM115
        self.addCleanup(tty_out.close)
        screen = Screen(input=tty_in, output=tty_out, bracketed_paste_mode=False, focus_reporting=False)
        self.addCleanup(screen.stop)
        return screen, slave

    @staticmethod
    def _intr(fd: int) -> bytes:
        """Return the interrupt key of the terminal *fd*."""
        key: bytes = termios.tcgetattr(fd)[tty.CC][termios.VINTR]
        return key

    @staticmethod
    def _set_intr(fd: int, key: bytes) -> None:
        """Set the interrupt key of the terminal *fd* behind the screen's back, as ``stty intr`` does."""
        mode = termios.tcgetattr(fd)
        mode[tty.CC][termios.VINTR] = key
        termios.tcsetattr(fd, termios.TCSANOW, mode)

    @mock.patch.dict(os.environ, {"TERM": "xterm"})  # keeps the gpm helper off
    def test_each_start_saves_the_signal_keys_its_stop_puts_back(self) -> None:
        """A stop puts back the keys of its own start, so a change made while the screen was stopped stays."""
        s, fd = self._pty_screen()
        s.start()
        s.tty_signal_keys(intr="undefined")
        s.stop()
        self._set_intr(fd, b"\x18")

        s.start()
        s.tty_signal_keys(intr="undefined")
        s.stop()

        self.assertEqual(b"\x18", self._intr(fd))

    @mock.patch.dict(os.environ, {"TERM": "xterm"})  # keeps the gpm helper off
    def test_kept_signal_keys_are_set_again_at_each_start(self) -> None:
        """Keys set with keep=True come back at each start; a call without keep does not change what is kept."""
        s, fd = self._pty_screen()
        original = self._intr(fd)
        s.start()
        s.tty_signal_keys(intr="undefined", keep=True)
        s.stop()
        self.assertEqual(original, self._intr(fd))

        s.start()
        self.assertEqual(b"\x00", self._intr(fd))
        # a key given back without keep, as a Terminal widget does when it loses the focus
        s.tty_signal_keys(intr=original)
        self.assertEqual(original, self._intr(fd))
        s.stop()

        s.start()
        self.assertEqual(b"\x00", self._intr(fd))
        s.stop()
        self.assertEqual(original, self._intr(fd))

    @mock.patch.dict(os.environ, {"TERM": "xterm"})  # keeps the gpm helper off
    def test_kept_signal_keys_are_released_with_keep_false(self) -> None:
        """keep=False on a running screen sets the keys it names and stops keeping them; the others stay kept."""
        s, fd = self._pty_screen()
        s.start()
        old = s.tty_signal_keys(intr="undefined", susp="undefined", keep=True)
        if old is None:
            self.fail("the pseudo-terminal reported no signal keys")
        s.tty_signal_keys(intr=old[0], keep=False)
        self.assertEqual(old[0], self._intr(fd))
        s.stop()

        s.start()
        mode = termios.tcgetattr(fd)
        s.stop()

        self.assertEqual(old[0], mode[tty.CC][termios.VINTR])
        self.assertEqual(b"\x00", mode[tty.CC][termios.VSUSP])

    @mock.patch.dict(os.environ, {"TERM": "xterm"})  # keeps the gpm helper off
    def test_keys_kept_before_a_run_and_released_after_it(self) -> None:
        """keep=True before the first start takes effect at the start; keep=False after the stop leaves the original."""
        s, fd = self._pty_screen()
        original = self._intr(fd)
        old = s.tty_signal_keys(intr="undefined", susp="undefined", keep=True)
        if old is None:
            self.fail("the pseudo-terminal reported no signal keys")
        self.assertEqual(original, self._intr(fd))

        s.start()
        self.assertEqual(b"\x00", self._intr(fd))
        s.stop()
        self.assertEqual(original, self._intr(fd))

        s.tty_signal_keys(*old, keep=False)
        s.start()
        self.assertEqual(original, self._intr(fd))
        s.stop()
        self.assertEqual(original, self._intr(fd))

    @mock.patch.dict(os.environ, {"TERM": "xterm"})  # keeps the gpm helper off
    def test_keep_false_on_a_stopped_screen_leaves_the_terminal_alone(self) -> None:
        """keep=False on a stopped screen only stops keeping the keys, so another program's change stays."""
        s, fd = self._pty_screen()
        original = self._intr(fd)
        s.start()
        s.tty_signal_keys(intr="undefined", keep=True)
        s.stop()
        # another program owns the terminal now, as a password prompt does
        self._set_intr(fd, b"\x18")

        reported = s.tty_signal_keys(intr=original, keep=False)
        if reported is None:
            self.fail("the pseudo-terminal reported no signal keys")
        self.assertEqual(b"\x18", reported[0])
        self.assertEqual(b"\x18", self._intr(fd))

        s.start()
        self.assertEqual(b"\x18", self._intr(fd))
        s.stop()

    @mock.patch.dict(os.environ, {"TERM": "xterm"})  # keeps the gpm helper off
    def test_a_failed_keep_is_not_kept(self) -> None:
        """A key refused with keep=True is not set again at the next start, which then works.

        A key the terminal cannot hold is refused when it is kept, on a running screen and on a stopped one alike.
        """
        for running in (True, False):
            for name, key, error in (
                ("a string", "not a key", TypeError),
                ("an integer above a byte", 2**70, (ValueError, OverflowError)),
            ):
                with self.subTest(running=running, key=name):
                    s, fd = self._pty_screen()
                    original = self._intr(fd)
                    if running:
                        s.start()
                    with self.assertRaises(error):
                        s.tty_signal_keys(intr=key, keep=True)  # type: ignore[arg-type]
                    if running:
                        s.stop()

                    s.start()
                    self.assertEqual(original, self._intr(fd))
                    s.stop()

    @mock.patch("termios.tcsetattr")
    @mock.patch("termios.tcgetattr")
    @mock.patch("tty.setcbreak")
    @mock.patch("os.isatty", return_value=True)
    def test_start_stop_restores_bytes_signal_keys_without_comparing_them_to_str(
        self,
        mock_isatty,
        mock_setcbreak,
        mock_tcgetattr,
        mock_tcsetattr,
    ):
        """Termios reports the signal keys as bytes, and `stop()` passes them back to `tty_signal_keys()`.

        Comparing them with the str "undefined" raises BytesWarning under `python -bb` (#512), so the keys
        here fail on any comparison with a str, which needs no interpreter flag.
        """
        cc = [_StrictBytes(b"\0")] * 32
        keys = {
            termios.VINTR: _StrictBytes(b"\x03"),
            termios.VQUIT: _StrictBytes(b"\x1c"),
            termios.VSTART: _StrictBytes(b"\x11"),
            termios.VSTOP: _StrictBytes(b"\x13"),
            termios.VSUSP: _StrictBytes(b"\x1a"),
        }
        for index, key in keys.items():
            cc[index] = key
        mock_tcgetattr.side_effect = lambda fd: [0, 0, 0, 0, 0, 0, cc.copy()]
        s = make_screen()
        s.write = lambda data: None
        s.flush = lambda: None

        s.start()
        self.addCleanup(s.stop)
        self.assertEqual(tuple(keys.values()), s._old_signal_keys)

        s.stop()
        restored = mock_tcsetattr.call_args_list[-1].args
        self.assertEqual((s._input_fileno(), termios.TCSANOW), restored[:2])
        self.assertEqual(cc, restored[2][6])

    def test_failed_start_leaves_the_alternate_screen_and_a_stopped_screen(self):
        """A start that fails after entering the alternate screen leaves it again and marks the screen stopped.

        A title set afterwards is not sent, as for any stopped screen.
        """
        s = make_screen()
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        s.tty_signal_keys = mock.Mock(side_effect=RuntimeError("boom"))

        with self.assertRaises(RuntimeError):
            s.start()

        self.assertFalse(s.started)
        output = "".join(written)
        self.assertIn(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.disable_seq, output)
        self.assertGreater(
            output.rindex(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.disable_seq),
            output.index(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.enable_seq),
        )
        written.clear()
        s.set_title("app")
        s.stop()  # nothing left to undo
        self.assertEqual([], written)

    def test_stop_moves_below_the_frame_before_leaving_the_alternate_screen(self):
        """Stop works whether or not the terminal switched screens, and before any DECRQM reply."""
        for reply in (b"", b"\x1b[?1049;0$y", b"\x1b[?1049;1$y"):
            with self.subTest(reply=reply):
                s = make_screen()
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s.start()
                send_mode_queries(s)
                s.parse_input(None, None, list(reply))
                s.maxrow = 5
                written.clear()
                s.stop()
                self.assertIn(
                    escape.set_cursor_position(0, 5) + "\n" + escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.disable_seq,
                    "".join(written),
                )

    def test_normal_buffer_frames_follow_the_printed_lines(self) -> None:
        """In the normal buffer each frame is drawn below the printed lines, and a stop leaves the cursor below it.

        The terminal is 12 rows high: 2 printed lines leave room for both runs, and with 6 the frames scroll it.
        A terminal that moves a backspace in the first column to the row above, as kitty does, shows the same rows.
        """
        height = 12
        for reverse_wrap, shell_lines in itertools.product((False, True), (2, 6)):
            with self.subTest(reverse_wrap=reverse_wrap, shell_lines=shell_lines):
                shell = [f"shell {n}" for n in range(1, shell_lines + 1)]
                terminal = LineTerminal(shell, height, 10, reverse_wrap=reverse_wrap)

                lines = [*shell, *normal_buffer_runs(make_screen(), terminal)]

                self.assertEqual((lines[-height:] + [""] * height)[:height], terminal.text)
                self.assertEqual((min(len(lines), height) - 1, 0), (terminal.row, terminal.col))

    def test_normal_buffer_stop_without_a_frame_leaves_the_cursor(self) -> None:
        """A stop in the normal buffer after a start that drew no frame leaves the cursor where the start found it."""
        written: list[str] = []
        s = make_screen()
        s.write = written.append
        s.flush = lambda: None
        s.start(alternate_buffer=False)
        s.maxrow = 10
        written.clear()

        s.stop()

        self.assertNotIn("\n", "".join(written))
        self.assertNotIn(escape.CURSOR_HOME_COL, "".join(written))

    def test_normal_buffer_frame_after_a_width_change(self) -> None:
        """After the terminal's width changes, the frame starts again on the first row.

        The rows that were visible are moved into the history above it.
        A terminal that wraps its lines again at the new width, as kitty, tmux and VTE do, has moved the earlier
        frame's rows; one that cuts them, as xterm does, has not. Both show one whole frame.
        Every visible row is scrolled, also when the application draws fewer rows than the terminal has.
        """
        height = 10
        for rewrap, frame_rows in itertools.product((False, True), (height, 4)):
            with self.subTest(rewrap=rewrap, frame_rows=frame_rows):
                terminal = LineTerminal(["shell 1", "shell 2"], height, 10)
                s = normal_buffer_screen(self, terminal)

                draw_letters(s, "abc", 10, frame_rows)
                terminal.resize(7, rewrap=rewrap)
                visible = terminal.text
                draw_letters(s, "ABC", 7, frame_rows)
                s.stop()
                terminal.write("after\r\n")

                self.assertEqual(["AAAAAAA", "BBBBBBB", "CCCCCCC", "after", *[""] * 6], terminal.text)
                self.assertEqual((4, 0), (terminal.row, terminal.col))
                self.assertEqual(visible, terminal.history[-height:])

    def test_erase_after_a_width_change_scrolls_the_visible_rows_away(self) -> None:
        """An erase after the terminal's width changed, before a frame was drawn at it, keeps every row in the history.

        The rows that were visible are moved into the history, as before a frame after a width change,
        and what follows starts on the first row of an empty screen.
        This holds for a terminal that wraps its rows again, as kitty, tmux and VTE do, and for one that cuts them,
        as xterm does, and for the erase of a stop with ``erase_on_exit`` and that of ``erase_frame()``.
        """
        height = 10
        for rewrap, eraser in itertools.product((False, True), ("stop", "erase_frame")):
            with self.subTest(rewrap=rewrap, eraser=eraser):
                terminal = LineTerminal(["shell 1", "shell 2"], height, 10)
                s = normal_buffer_screen(self, terminal, erase_on_exit=True)
                draw_letters(s, "abc", 10, height)
                terminal.resize(7, rewrap=rewrap)
                visible = terminal.text

                if eraser == "stop":
                    s.stop()
                else:
                    s.erase_frame()
                terminal.write("after\r\n")

                self.assertEqual(["after", *[""] * (height - 1)], terminal.text)
                self.assertEqual(visible, terminal.history[-height:])

    def test_erase_reads_the_width_past_a_kept_size_report(self) -> None:
        """The erase compares the width the system reports now, not that of a size report the screen still keeps.

        After a resize whose report the terminal has not sent yet, the kept report still names the frame's width,
        and only the system's width shows the change, so the rows are scrolled away as after any width change.
        When the system cannot tell the output's size, as for a pipe, the kept report decides, and the frame is erased.
        """
        height = 10
        for system in ("read", "unreadable"):
            with self.subTest(system):
                terminal = LineTerminal(["shell 1", "shell 2"], height, 10)
                s = normal_buffer_screen(self, terminal, in_band_resize=True)
                s.parse_input(None, None, [*escape.window_size_report(10, height).encode()])
                draw_letters(s, "abc", 10, height)
                if system == "read":
                    terminal.resize(7, rewrap=True)
                else:
                    self.enterContext(mock.patch.object(s, "_system_cols_rows", return_value=None))
                visible = terminal.text

                s.erase_frame()
                terminal.write("after\r\n")

                if system == "read":
                    self.assertEqual(["after", *[""] * (height - 1)], terminal.text)
                    self.assertEqual(visible, terminal.history[-height:])
                else:
                    self.assertEqual(["shell 1", "shell 2", "after", *[""] * (height - 3)], terminal.text)
                    self.assertEqual([], terminal.history)

    def test_normal_buffer_start_after_a_width_change_starts_on_the_cursors_row(self) -> None:
        """A width change while the screen was stopped scrolls nothing away: each start draws from the cursor's row."""
        terminal = LineTerminal(["shell 1", "shell 2"], 10, 10)
        s = normal_buffer_screen(self, terminal)
        draw_letters(s, "abc", 10, 10)
        s.stop()
        terminal.resize(7, rewrap=False)
        terminal.write("printed\r\n")
        s.start()
        draw_letters(s, "ABC", 7, 10)

        self.assertEqual([], terminal.history)
        self.assertEqual(
            ["shell 1", "shell 2", "aaaaaaa", "bbbbbbb", "ccccccc", "printed", "AAAAAAA"], terminal.text[:7]
        )

    def test_normal_buffer_frame_of_another_width_on_the_same_terminal(self) -> None:
        """A frame drawn at another width while the terminal keeps its width is drawn in place, and nothing scrolls."""
        terminal = LineTerminal(["shell 1", "shell 2"], 10, 10)
        s = normal_buffer_screen(self, terminal)

        draw_letters(s, "abc", 10, 10)
        draw_letters(s, "ABC", 7, 10)

        self.assertEqual(["shell 1", "shell 2"], terminal.text[:2])
        self.assertEqual(["AAAAAAA", "BBBBBBB", "CCCCCCC"], [row[:7] for row in terminal.text[2:5]])
        self.assertEqual([], terminal.history)

    def test_alternate_buffer_frame_reads_no_terminal_size(self) -> None:
        """A frame on the alternate screen does not read the terminal's size, which only the normal buffer follows."""
        s = make_screen()
        s.write = lambda *_a: None
        s.flush = lambda: None
        s.start()
        self.addCleanup(s.stop)
        self.enterContext(mock.patch.object(s, "_read_cols_rows", side_effect=AssertionError("terminal size read")))

        draw_letters(s, "abc", 10, 10)

    def test_erase_on_exit_erases_the_last_frame(self) -> None:
        """A screen made with ``erase_on_exit`` erases its last frame on the stop, leaving the cursor on its first row.

        What is printed after the stop follows the lines printed before the start, also when the frame scrolled the
        terminal, and when the cursor was left in a row above the frame's last row.
        """
        height = 10
        for shell_lines, cursor in itertools.product((2, 8), (False, True)):
            with self.subTest(shell_lines=shell_lines, cursor=cursor):
                shell = [f"shell {n}" for n in range(1, shell_lines + 1)]
                terminal = LineTerminal(shell, height, 10)
                s = normal_buffer_screen(self, terminal, erase_on_exit=True)

                draw_letters(s, "abc", 10, height, cursor=cursor)
                s.stop()
                terminal.write("after\r\n")

                self.assertEqual([*shell, "after"], [*terminal.history, *terminal.text][: shell_lines + 1])
                self.assertEqual([""] * (height - terminal.row), terminal.text[terminal.row :])

    def test_erase_frame_writes_nothing_without_a_normal_buffer_frame(self) -> None:
        """``erase_frame()`` does nothing on the alternate screen, before the first frame and while stopped."""
        for case in ("alternate buffer", "no frame", "stopped"):
            with self.subTest(case):
                written: list[str] = []
                s = make_screen()
                s.write = written.append
                s.flush = lambda: None
                s.start(alternate_buffer=case == "alternate buffer")
                if case != "no frame":
                    with mock.patch.object(s, "_read_cols_rows", return_value=(10, 5)):
                        draw_letters(s, "abc", 10, 5)
                if case == "stopped":
                    s.stop()
                written.clear()

                s.erase_frame()

                self.assertEqual([], written)
                s.stop()

    def test_erase_frame_on_a_hung_up_terminal_raises_only_other_errors(self) -> None:
        """A hang-up or a closed pipe is not raised, so a stop that follows restores the terminal; other errors are."""
        for error, raised in ((errno.EIO, False), (errno.ENXIO, False), (errno.EPIPE, False), (errno.ENOSPC, True)):
            with self.subTest(errno.errorcode[error]):
                terminal = LineTerminal(["shell 1"], 10, 10)
                s = normal_buffer_screen(self, terminal)
                draw_letters(s, "abc", 10, 10)
                failure = OSError(error, os.strerror(error))

                with mock.patch.object(s, "write", side_effect=failure):
                    if raised:
                        with self.assertRaises(OSError):
                            s.erase_frame()
                    else:
                        s.erase_frame()

                row = terminal.row
                s.stop()

                # After an error that is raised the frame is kept, as after a draw that failed,
                # and the stop moves below its rows; after a hang-up nothing is written.
                self.assertEqual(4 if raised else row, terminal.row)
                self.assertNotEqual(4, row)

    def test_buffer_of_a_start(self) -> None:
        """The argument of a start decides the buffer, then that of the last start given one, then the setting."""
        for label, setting, starts, expected in BUFFER_CHOICES:
            with self.subTest(label):
                self.assertEqual(expected, started_buffers(make_screen(alternate_buffer=setting), starts))

    def test_in_band_resize_is_on_while_started(self):
        """A supported mode is turned on at each start and off at each stop, with the reported size forgotten."""
        s = make_screen()
        s.modes.in_band_resize = True
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        for _ in range(2):
            written.clear()
            s.start()
            self.assertIn(escape.PrivateMode.IN_BAND_RESIZE.enable_seq, "".join(written))
            self.assertTrue(s._in_band_resize)
            s._reported_cols_rows = (100, 30)

            written.clear()
            s.stop()
            self.assertIn(escape.PrivateMode.IN_BAND_RESIZE.disable_seq, "".join(written))
            self.assertFalse(s._in_band_resize)
            self.assertIsNone(s._reported_cols_rows)

    def test_in_band_resize_is_left_alone_unless_supported(self):
        """A mode not yet confirmed, or reported unsupported, is neither turned on nor off."""
        for in_band_resize in (None, False):
            with self.subTest(in_band_resize=in_band_resize):
                s = make_screen()
                s.modes.in_band_resize = in_band_resize
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None

                s.start()
                s.stop()

                self.assertNotIn("?2048", "".join(written))

    def test_restart_after_no_alternate_screen_reported_skips_only_the_switch(self):
        """The frames are still drawn on the whole screen, as on the first start."""
        s = make_screen()
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        s.start()
        send_mode_queries(s)
        s.parse_input(None, None, list(b"\x1b[?1049;0$y"))
        s.stop()

        written.clear()
        s.start()
        self.addCleanup(s.stop)
        self.assertNotIn(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.enable_seq, "".join(written))
        self.assertTrue(s._alternate_buffer)
        self.assertIsNone(s._rows_used)

    def test_title_is_shown_on_start_and_given_back_on_stop(self) -> None:
        """A title and a progress set before start are shown on each start, and each stop takes them back.

        The terminal's own title comes back, and the progress is removed.
        """
        s = make_screen()
        self.addCleanup(s._term_output_file.close)
        s.term = "xterm-256color"
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        s.set_title("app")
        s.set_progress("paused", percent=30)
        self.assertEqual([], written)

        for _ in range(2):
            written.clear()
            s.start()
            self.assertIn(f"{escape.TITLE_PUSH}\x1b]2;app\x07", "".join(written))
            self.assertIn(f"{escape.SET_PROGRESS}4;30{escape.ST}", "".join(written))
            written.clear()
            s.stop()
            self.assertEqual(1, "".join(written).count(escape.TITLE_POP))
            self.assertEqual(1, "".join(written).count(f"{escape.SET_PROGRESS}0;0{escape.ST}"))

    def test_start_installs_signal_handlers_and_stop_restores_them(self):
        s = make_screen()
        s.write = lambda *_a: None
        s.flush = lambda: None

        previous_winch = signal.getsignal(signal.SIGWINCH)
        previous_tstp = signal.getsignal(signal.SIGTSTP)
        previous_cont = signal.signal(signal.SIGCONT, signal.SIG_IGN)
        self.addCleanup(signal.signal, signal.SIGCONT, previous_cont)

        s.start()
        self.assertEqual(s._sigwinch_handler, signal.getsignal(signal.SIGWINCH))
        self.assertEqual(s._sigtstp_handler, signal.getsignal(signal.SIGTSTP))

        s.stop()
        self.assertEqual(previous_winch, signal.getsignal(signal.SIGWINCH))
        self.assertEqual(previous_tstp, signal.getsignal(signal.SIGTSTP))
        # SIGCONT belongs to the application: neither start() nor stop() replaces it.
        self.assertEqual(signal.SIG_IGN, signal.getsignal(signal.SIGCONT))

    def test_subclass_start_failing_before_the_screen_starts_moves_no_cursor(self) -> None:
        """A restart a subclass fails before its super()._start() undoes nothing a stop already undid."""

        class FailingRestart(Screen):
            """A screen whose second start fails in its own setup."""

            def _start(self, *args: typing.Any, **kwargs: typing.Any) -> None:
                if self.maxrow is not None:
                    raise RuntimeError("setup failed")
                super()._start(*args, **kwargs)

        s = make_screen(screen_class=FailingRestart)
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        s.start(alternate_buffer=False)
        s.maxrow = 23  # as get_cols_rows() of the first run leaves it
        s.stop()
        written.clear()

        with self.assertRaisesRegex(RuntimeError, "setup failed"):
            s.start(alternate_buffer=False)

        self.assertNotIn(escape.set_cursor_position(0, 23), "".join(written))

    def test_signal_init_failing_after_its_first_handler_restores_that_handler(self) -> None:
        """The handler set before the failure is set back, since the undo of the failed start restores none."""
        s = make_screen()
        s.write = lambda *_a: None
        s.flush = lambda: None
        previous_handler = mock.Mock()
        s.signal_handler_setter = setter = mock.Mock(
            side_effect=[previous_handler, ValueError("SIGTSTP refused"), None]
        )

        with self.assertRaisesRegex(ValueError, "SIGTSTP refused"):
            s.start()

        self.assertFalse(s.started)
        self.assertEqual(mock.call(signal.SIGWINCH, previous_handler), setter.call_args_list[-1])

    @mock.patch("os.kill")  # guard: the gpm helper must be stopped through its Popen object only
    @mock.patch("termios.tcsetattr")
    @mock.patch("termios.tcgetattr", return_value=[0, 0, 0, 0, 0, 0, [b"\0"] * 32])
    @mock.patch("tty.setcbreak")
    @mock.patch("os.isatty", return_value=True)
    def test_failed_start_undoes_only_what_it_changed(
        self,
        mock_isatty: mock.Mock,
        mock_setcbreak: mock.Mock,
        mock_tcgetattr: mock.Mock,
        mock_tcsetattr: mock.Mock,
        mock_kill: mock.Mock,
    ) -> None:
        """Undo a failed start as far as it got, and nothing an earlier start and stop already undid.

        A restart that fails before changing anything restores no signal handler, no terminal settings saved by the
        earlier start, and no screen.
        A failed signal_init() runs before anything else, so nothing is written and the terminal settings stay.
        """
        disable_alternate = escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.disable_seq
        with self.subTest("restart fails before any change"):
            s = make_screen()
            written: list[str] = []
            s.write = written.append
            s.flush = lambda: None
            s.signal_handler_setter = setter = mock.Mock(return_value=None)
            s.start()
            s.maxrow = 23  # as get_cols_rows() of the first run leaves it
            s.stop()
            move_to_last_row = escape.set_cursor_position(0, 23)
            self.assertIn(move_to_last_row, "".join(written))
            written.clear()
            setter.reset_mock()
            mock_tcsetattr.reset_mock()

            with self.assertRaises(TypeError):
                s.start(unexpected=True)

            self.assertFalse(s.started)
            setter.assert_not_called()
            # the signal keys saved by the first start are set back at every stop, so only the settings are checked
            self.assertNotIn(termios.TCSAFLUSH, [call.args[1] for call in mock_tcsetattr.mock_calls])
            self.assertNotIn(disable_alternate, "".join(written))
            self.assertNotIn(move_to_last_row, "".join(written))
            self.assertEqual(23, s.maxrow)  # kept for the next run that starts

        with self.subTest("start fails after signal_init()"):
            s = make_screen()
            s.write = lambda *_a: None
            s.flush = lambda: None
            s.signal_handler_setter = setter = mock.Mock(return_value=None)

            with (
                mock.patch.object(s, "tty_signal_keys", side_effect=termios.error(5, "signal keys")),
                self.assertRaises(termios.error),
            ):
                s.start()

            self.assertFalse(s.started)
            self.assertEqual(
                [signal.SIGWINCH, signal.SIGTSTP, signal.SIGTSTP, signal.SIGWINCH],
                [call.args[0] for call in setter.call_args_list],
            )

        with self.subTest("signal_init() fails"):
            s = make_screen()
            written = []
            s.write = written.append
            s.flush = lambda: None
            s.signal_handler_setter = setter = mock.Mock(side_effect=ValueError("not the main thread"))
            mock_tcsetattr.reset_mock()

            with self.assertRaisesRegex(ValueError, "not the main thread"):
                s.start()

            self.assertFalse(s.started)
            setter.assert_called_once()
            self.assertEqual([], written)
            mock_tcsetattr.assert_not_called()

    @mock.patch("termios.tcsetattr")
    @mock.patch("termios.tcgetattr", return_value=[0, 0, 0, 0, 0, 0, [b"\0"] * 32])
    @mock.patch("tty.setcbreak")
    @mock.patch("os.isatty", return_value=True)
    def test_stop_after_a_failed_signal_restore_restores_the_terminal(
        self,
        mock_isatty: mock.Mock,
        mock_setcbreak: mock.Mock,
        mock_tcgetattr: mock.Mock,
        mock_tcsetattr: mock.Mock,
    ) -> None:
        """A stop whose signal_restore() raised, as off the main thread, leaves the terminal to the next stop."""
        s = make_screen()
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        s.signal_handler_setter = setter = mock.Mock(return_value=None)
        s.start()
        setter.side_effect = ValueError("not the main thread")

        with self.assertRaisesRegex(ValueError, "not the main thread"):
            s.stop()
        written.clear()
        mock_tcsetattr.reset_mock()
        s.stop()

        self.assertFalse(s.started)
        self.assertIn(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.disable_seq, "".join(written))
        mock_tcsetattr.assert_any_call(s._input_fileno(), termios.TCSAFLUSH, mock_tcgetattr.return_value)

    @mock.patch.dict(os.environ, {"TERM": "xterm"})  # fbterm has no palette reset to flush
    @mock.patch("os.kill")  # guard: the gpm helper must be stopped through its Popen object only
    @mock.patch("termios.tcsetattr")
    @mock.patch("termios.tcgetattr", return_value=[0, 0, 0, 0, 0, 0, [b"\0"] * 32])
    @mock.patch("tty.setcbreak")
    @mock.patch("os.isatty", return_value=True)
    def test_stop_on_a_hung_up_terminal_ends_stopped_and_restores_the_rest(
        self,
        mock_isatty: mock.Mock,
        mock_setcbreak: mock.Mock,
        mock_tcgetattr: mock.Mock,
        mock_tcsetattr: mock.Mock,
        mock_kill: mock.Mock,
    ) -> None:
        """Stop without raising when the output is gone.

        Everything that is not written to the output is still restored.
        The first flush that fails is the palette reset, so the steps after it never run.
        """
        previous_winch = signal.getsignal(signal.SIGWINCH)
        for error in (errno.EIO, errno.ENXIO, errno.EPIPE):
            with self.subTest(error=errno.errorcode[error]):
                mock_tcsetattr.reset_mock()
                s = make_screen()
                write = self.enterContext(mock.patch.object(s, "write"))
                flush = self.enterContext(mock.patch.object(s, "flush"))
                s.start()
                s._modified_palette_entries.add(1)
                s.set_title("run")
                s._keyboard_protocol_enabled = "kitty"
                gpm_mev = s.gpm_mev = mock.MagicMock()
                flush.side_effect = OSError(error, os.strerror(error))

                s.stop()

                self.assertFalse(s.started)
                self.assertEqual(previous_winch, signal.getsignal(signal.SIGWINCH))
                mock_tcsetattr.assert_any_call(s._input_fileno(), termios.TCSAFLUSH, mock_tcgetattr.return_value)
                gpm_mev.send_signal.assert_called_once_with(signal.SIGINT)
                self.assertIsNone(s.gpm_mev)
                # undoing a later start that fails moves no cursor below frames it never drew,
                # and leaves no alternate screen it never switched to
                self.assertFalse(s._start_complete)
                flush.side_effect = None
                write.reset_mock()
                with self.assertRaises(TypeError):
                    s.start(unexpected=True)
                written = "".join(call.args[0] for call in write.call_args_list)
                for sequence in (
                    escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.disable_seq,
                    "\x1b]104",
                    escape.TITLE_POP,
                    escape.KITTY_KEYBOARD_POP,
                ):
                    self.assertNotIn(sequence, written)
                # the next run that starts saves the title again before its stop gives the saved one back;
                # it passes the default, since a start without arguments repeats those of the failed start
                write.reset_mock()
                s.start(alternate_buffer=True)
                s.stop()
                written = "".join(call.args[0] for call in write.call_args_list)
                self.assertLess(written.index(escape.TITLE_PUSH), written.index(escape.TITLE_POP))

    @mock.patch("termios.tcsetattr")
    @mock.patch("termios.tcgetattr", return_value=[0, 0, 0, 0, 0, 0, [b"\0"] * 32])
    @mock.patch("tty.setcbreak")
    @mock.patch("os.isatty", return_value=True)
    def test_stop_failing_at_its_first_write_ends_like_a_full_stop(
        self,
        mock_isatty: mock.Mock,
        mock_setcbreak: mock.Mock,
        mock_tcgetattr: mock.Mock,
        mock_tcsetattr: mock.Mock,
    ) -> None:
        """Leave no state of the run behind when an unbuffered write fails before every stop step."""
        s = make_screen()
        written: list[str] = []
        write = self.enterContext(mock.patch.object(s, "write", side_effect=written.append))
        self.enterContext(mock.patch.object(s, "flush"))
        s.start()
        s.modes.bracketed_paste = True
        s._keyboard_protocol_enabled = "kitty"
        s._keyboard_query_pending = True
        write.side_effect = OSError(errno.EIO, os.strerror(errno.EIO))

        s.stop()

        self.assertEqual(
            (None, False, False, False, False),
            (
                s._keyboard_protocol_enabled,
                s._keyboard_query_pending,
                s._in_band_resize,
                s._alternate_buffer,
                s._setup_G1_done,
            ),
        )

    @mock.patch.dict(os.environ, {"TERM": "xterm"})  # fbterm has no palette reset to flush
    @mock.patch("termios.tcsetattr")
    @mock.patch("termios.tcgetattr", return_value=[0, 0, 0, 0, 0, 0, [b"\0"] * 32])
    @mock.patch("tty.setcbreak")
    @mock.patch("os.isatty", return_value=True)
    def test_stop_raises_other_output_errors(
        self,
        mock_isatty: mock.Mock,
        mock_setcbreak: mock.Mock,
        mock_tcgetattr: mock.Mock,
        mock_tcsetattr: mock.Mock,
    ) -> None:
        """Raise an output error that does not mean the terminal is gone, such as a full disk.

        The terminal settings are restored all the same.
        """
        s = make_screen()
        self.enterContext(mock.patch.object(s, "write"))
        flush = self.enterContext(mock.patch.object(s, "flush"))
        s.start()
        s._modified_palette_entries.add(1)
        flush.side_effect = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

        with self.assertRaises(OSError) as raised:
            s.stop()
        self.assertEqual(errno.ENOSPC, raised.exception.errno)
        mock_tcsetattr.assert_any_call(s._input_fileno(), termios.TCSAFLUSH, mock_tcgetattr.return_value)
        flush.side_effect = None
        s.stop()

    @mock.patch("termios.tcsetattr")
    @mock.patch("termios.tcgetattr", return_value=[0, 0, 0, 0, 0, 0, [b"\0"] * 32])
    @mock.patch("tty.setcbreak")
    @mock.patch("os.isatty")
    def test_stop_ignores_a_hang_up_during_the_termios_restore_only(
        self,
        mock_isatty: mock.Mock,
        mock_setcbreak: mock.Mock,
        mock_tcgetattr: mock.Mock,
        mock_tcsetattr: mock.Mock,
    ) -> None:
        """Ignore a termios error during the restore only when the terminal is no tty any more.

        A terminal that is still a tty reports its error.
        The hang-up lands between the isatty() check and the call, as a hang-up during the teardown can.
        """
        for failing in (mock_tcsetattr, mock_tcgetattr):
            for hung_up in (True, False):
                with self.subTest(failing=failing._mock_name, hung_up=hung_up):
                    mock_isatty.return_value = True
                    failing.side_effect = None
                    s = make_screen()
                    self.enterContext(mock.patch.object(s, "write"))
                    self.enterContext(mock.patch.object(s, "flush"))
                    s.start()

                    def hang_up(*_args: object, hung_up: bool = hung_up) -> None:
                        mock_isatty.return_value = not hung_up
                        raise termios.error(errno.EIO, os.strerror(errno.EIO))

                    failing.side_effect = hang_up

                    if hung_up:
                        s.stop()
                        self.assertFalse(s.started)
                    else:
                        with self.assertRaises(termios.error):
                            s.stop()
                        failing.side_effect = None
                        s.stop()


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestSignalHandlers(unittest.TestCase):
    def test_sigwinch_handler_chains_to_previous(self):
        s = make_screen()
        calls = []
        s._prev_sigwinch_handler = lambda signum, frame: calls.append((signum, frame))
        s._resized = False

        s._sigwinch_handler(signal.SIGWINCH, None)

        self.assertTrue(s._resized)
        self.assertEqual([(signal.SIGWINCH, None)], calls)

    def _started_screen(
        self,
        *,
        alternate_buffer: bool = True,
        written: list[str] | None = None,
        screen_class: type[Screen] | None = None,
        screen_options: dict[str, typing.Any] | None = None,
    ) -> Screen:
        """Start a screen over a pipe whose write end stays open, so reading input finds nothing rather than EOF.

        :param alternate_buffer: passed to :meth:`Screen.start` when False; True starts without the argument.
        :param written: collects what the screen writes; it is dropped when None.
        :param screen_class: passed to :func:`make_screen`.
        :param screen_options: the keyword arguments of the Screen constructor.
        """
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = make_screen(read_fd, screen_class=screen_class, **(screen_options or {}))
        s.write = (lambda *_a: None) if written is None else written.append
        s.flush = lambda: None
        if alternate_buffer:
            s.start()
        else:
            s.start(alternate_buffer=False)
        self.addCleanup(s.stop)
        return s

    @mock.patch("os.kill")
    def test_sigtstp_handler_only_requests_a_suspend(self, mock_kill):
        """The handler leaves the terminal alone and wakes the input loop instead."""
        s = self._started_screen()

        signal.getsignal(signal.SIGTSTP)(signal.SIGTSTP, None)

        self.assertTrue(s.started)
        mock_kill.assert_not_called()
        self.assertEqual(b"R", s.get_input_descriptors()[0].recv(16))

    def test_requested_suspend_runs_in_the_input_path(self):
        """The screen is stopped, with the previous SIGTSTP disposition back, before the process suspends."""
        previous_tstp = signal.getsignal(signal.SIGTSTP)
        s = self._started_screen()
        handler = signal.getsignal(signal.SIGTSTP)
        state_at_kill = []

        def fake_kill(pid: int, signum: int) -> None:
            state_at_kill.append((pid, signum, s.started, signal.getsignal(signal.SIGTSTP)))

        handler(signal.SIGTSTP, None)
        with mock.patch("os.kill", side_effect=fake_kill):
            keys, _raw = s.parse_input(None, None, s.get_available_raw_input())

        self.assertEqual([(os.getpid(), signal.SIGTSTP, False, previous_tstp)], state_at_kill)
        self.assertTrue(s.started)
        self.assertEqual(handler, signal.getsignal(signal.SIGTSTP))
        self.assertEqual(["window resize"], keys)

    @mock.patch("os.kill")
    def test_restart_keeps_the_alternate_buffer_of_the_start(self, mock_kill):
        """A screen started on the normal buffer comes back on it after a suspend and after MainLoop.paused().

        The normal buffer is chosen by the argument of the start, or by the setting the screen was made with.
        """
        for restart, chosen_by in itertools.product(("suspend", "paused"), ("argument", "setting")):
            with self.subTest(restart=restart, chosen_by=chosen_by):
                mock_kill.reset_mock()
                written: list[str] = []
                if chosen_by == "argument":
                    s = self._started_screen(alternate_buffer=False, written=written)
                else:
                    s = self._started_screen(written=written, screen_options={"alternate_buffer": False})
                written.clear()

                if restart == "suspend":
                    signal.getsignal(signal.SIGTSTP)(signal.SIGTSTP, None)
                    s.get_available_raw_input()
                    mock_kill.assert_called_once_with(os.getpid(), signal.SIGTSTP)
                else:
                    with urwid.MainLoop(urwid.SolidFill(), screen=s, handle_mouse=False).paused():
                        pass

                self.assertTrue(s.started)
                self.assertFalse(s._alternate_buffer)
                self.assertNotIn(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.enable_seq, "".join(written))

    @mock.patch("os.kill")
    def test_hand_over_in_the_normal_buffer_erases_the_frame(self, mock_kill):
        """A suspend, ``MainLoop.paused()`` and ``MainLoop.pause()`` erase the frame before the other program writes.

        Its output follows the lines printed before the start, and the frame is drawn again once, below it,
        also when the frame scrolled the terminal.
        """
        height = 10
        for hand_over, shell_lines in itertools.product(("suspend", "paused", "pause"), (2, 8)):
            with self.subTest(hand_over=hand_over, shell_lines=shell_lines):
                shell = [f"shell {n}" for n in range(1, shell_lines + 1)]
                terminal = LineTerminal(shell, height, 10)
                s = self._started_screen(alternate_buffer=False)
                s.write = terminal.write
                size = functools.partial(lambda model: (model.cols, len(model.screen)), terminal)
                self.enterContext(mock.patch.object(s, "_system_cols_rows", side_effect=size))
                loop = urwid.MainLoop(urwid.SolidFill(), screen=s, handle_mouse=False)
                draw_letters(s, "abc", 10, height)

                if hand_over == "suspend":
                    mock_kill.side_effect = functools.partial(lambda model, *_a: model.write("printed\r\n"), terminal)
                    signal.getsignal(signal.SIGTSTP)(signal.SIGTSTP, None)
                    # the resize it reports is the redraw after the resume
                    keys, _raw = s.parse_input(None, None, s.get_available_raw_input())
                    self.assertEqual(["window resize"], keys)
                elif hand_over == "paused":
                    with loop.paused():
                        terminal.write("printed\r\n")
                else:
                    resume = loop.pause()
                    terminal.write("printed\r\n")
                    resume()
                draw_letters(s, "ABC", 10, height)

                frame = ["A" * 10, "B" * 10, "C" * 10]
                lines = [*terminal.history, *terminal.text]
                self.assertEqual([*shell, "printed", *frame], lines[: shell_lines + 4])
                self.assertEqual([""] * (len(lines) - shell_lines - 4), lines[shell_lines + 4 :])

    @mock.patch("os.kill")
    def test_suspend_restarts_a_subclass_whose_start_takes_no_arguments(self, mock_kill):
        """The restart after a suspend calls start() without arguments, which every override accepts."""

        class NoArgumentStartScreen(Screen):
            """Screen overriding start() with no parameters."""

            def start(self) -> urwid.display.common.StoppingContext:  # type: ignore[override]
                return super().start()

        s = self._started_screen(screen_class=NoArgumentStartScreen)

        signal.getsignal(signal.SIGTSTP)(signal.SIGTSTP, None)
        s.get_available_raw_input()

        mock_kill.assert_called_once_with(os.getpid(), signal.SIGTSTP)
        self.assertTrue(s.started)

    def test_resize_during_a_suspend_follows_the_keys_read_before_it(self):
        """Report a resize made while the process was suspended after the keys read in the pass that suspended it.

        On a terminal the restart asks for a status report, and the resize does not wait for its reply.
        """
        for terminal in (False, True):
            with self.subTest(terminal=terminal):
                s = self._started_screen()
                sizes = [(80, 24)]
                with (
                    mock.patch.object(s, "_read_cols_rows", side_effect=lambda sizes=sizes: sizes[-1]),
                    mock.patch.object(s, "_is_real_terminal", return_value=terminal),
                ):
                    s.get_cols_rows()
                    signal.getsignal(signal.SIGTSTP)(signal.SIGTSTP, None)
                    with (
                        mock.patch("os.kill", side_effect=lambda _pid, _signum, sizes=sizes: sizes.append((100, 30))),
                        mock.patch.object(s, "_get_input_codes", return_value=[ord("a")]),
                    ):
                        keys, _raw = s.parse_input(None, None, s.get_available_raw_input())

                self.assertEqual(["a", "window resize"], keys)
                self.assertEqual(terminal, bool(s._status_requests))

    @mock.patch("os.kill")
    def test_suspend_requested_while_reading_input_is_not_lost(self, mock_kill):
        """A request whose wake-up byte is drained by the same pass is still carried out in that pass."""
        s = self._started_screen()
        handler = signal.getsignal(signal.SIGTSTP)

        def read_while_signalled() -> list[int]:
            handler(signal.SIGTSTP, None)
            return []

        with mock.patch.object(s, "_get_input_codes", side_effect=read_while_signalled):
            s.get_available_raw_input()

        mock_kill.assert_called_once_with(os.getpid(), signal.SIGTSTP)

    def test_suspend_from_a_main_loop_watch_re_hooks_the_event_loop(self):
        """A suspend carried out from the main loop's input watch leaves the loop watching the restarted screen.

        While the process is suspended, the screen is stopped and the loop watches none of its descriptors.
        """
        # pylint: disable=protected-access  # the event loop's watches and the screen's pipe have no public view
        s = self._started_screen()
        event_loop = urwid.SelectEventLoop()
        loop = urwid.MainLoop(urwid.SolidFill(), screen=s, event_loop=event_loop, handle_mouse=False)
        loop.start()
        self.addCleanup(loop.stop)
        watched = set(event_loop._watch_files)
        thread_calls = {loop._thread_calls.reader.fileno()}
        state_at_kill = []

        def fake_kill(pid: int, signum: int) -> None:
            state_at_kill.append((signum, s.started, set(event_loop._watch_files) - thread_calls))

        signal.getsignal(signal.SIGTSTP)(signal.SIGTSTP, None)
        with mock.patch("os.kill", side_effect=fake_kill):
            # what the event loop calls when the wake-up byte makes the descriptor readable
            event_loop._watch_files[s._resize_pipe_rd.fileno()]()

        self.assertEqual([(signal.SIGTSTP, False, set())], state_at_kill)
        self.assertTrue(s.started)
        self.assertEqual(watched, set(event_loop._watch_files))
        self.assertIn(s._resize_pipe_rd.fileno(), watched)

    @mock.patch("os.kill")
    def test_stop_discards_a_pending_suspend(self, mock_kill):
        """A suspend requested before stop() does not stop the process after the next start()."""
        s = self._started_screen()
        signal.getsignal(signal.SIGTSTP)(signal.SIGTSTP, None)

        s.stop()
        s.start()
        s.get_available_raw_input()

        mock_kill.assert_not_called()
