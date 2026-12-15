from __future__ import annotations

import errno
import gc
import io
import os
import selectors
import socket
import unittest
from unittest import mock

import urwid
from tests.util import TtyRefusingSelector
from urwid import signals
from urwid.display import escape
from urwid.display._raw_display_base import _detection as raw_detection
from urwid.display.common import INPUT_DESCRIPTORS_CHANGED, AttrSpec
from urwid.util import set_temporary_encoding


class TestRawDisplayTerminalIO(unittest.TestCase):
    def test_restart_after_stop_reconnects_input(self):
        """stop() followed by start() must leave the screen's input descriptors watchable again
        (regression test for urwid/urwid#285).

        MainLoop reacts to INPUT_DESCRIPTORS_CHANGED by re-hooking the event loop
        with whatever ``get_input_descriptors()`` currently returns, so that list
        must be non-empty again once ``start()`` finishes -- otherwise stopping the
        screen to run an external program and then restarting it silently stops
        delivering keypresses.
        """
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = urwid.display.raw.Screen(input=os.fdopen(read_fd, "rb", buffering=0), output=open(os.devnull, "w"))
        self.addCleanup(s._term_input_file.close)
        self.addCleanup(s._term_output_file.close)

        watched = {}

        class FakeEventLoop:
            def watch_file(self, fd, callback):
                fd = fd if isinstance(fd, int) else fd.fileno()
                watched[fd] = callback
                return fd

            def remove_watch_file(self, handle):
                watched.pop(handle, None)
                return True

        event_loop = FakeEventLoop()

        def reset_input_descriptors():
            s.unhook_event_loop(event_loop)
            s.hook_event_loop(event_loop, lambda keys, raw: None)

        s.start()
        signals.connect_signal(s, INPUT_DESCRIPTORS_CHANGED, reset_input_descriptors)
        reset_input_descriptors()
        self.assertTrue(watched, "expected watched descriptors after the initial start()")

        s.stop()
        s.start()

        self.assertTrue(watched, "no descriptors are watched after restart -- regression of urwid/urwid#285")
        s.stop()

    def test_modify_terminal_palette_restored_on_stop(self):
        """Palette entries modified with modify_terminal_palette() must be reset when the screen stops,
        so urwid doesn't leave the user's terminal with a custom palette after the process exits
        (urwid/urwid#458).

        The Linux console has neither OSC 4 nor OSC 104, and fbterm has no reset sequence.
        """
        osc4 = ("\x1b]4;1;rgb:ff/00/00;2;rgb:00/ff/00\x1b\\", "\x1b]104;1;2\x1b\\")
        linux = ("\x1b]P1ff0000\x1b]P200ff00", "\x1b]R")
        for term, (expected_set, expected_restore) in {
            "xterm-256color": osc4,
            # GNU screen interprets the sequences itself, whatever terminal it runs in
            "screen.linux": osc4,
            "fbterm": ("\x1b[3;1;255;0;0;2;0;255;0}", ""),
            # TERM names the terminal in any case
            "FBTerm": ("\x1b[3;1;255;0;0;2;0;255;0}", ""),
            "linux": linux,
            "linux-16color": linux,
            "linux.utf8": linux,
            # versioned terminfo names of the Linux console
            "linux2.6.26": linux,
            "linux3.0": linux,
            "linuxfoo": osc4,
        }.items():
            with self.subTest(term=term):
                s = urwid.display.raw.Screen()
                s.term = term
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s._started = True

                s.modify_terminal_palette([(1, 255, 0, 0), (2, 0, 255, 0)])
                self.assertEqual(expected_set, "".join(written))
                self.assertEqual({1, 2}, s._modified_palette_entries)

                written.clear()
                s._stop_restore_palette()

                self.assertEqual(expected_restore, "".join(written))
                self.assertEqual(set(), s._modified_palette_entries)

    def test_modify_terminal_palette_rejects_unrepresentable_entries(self) -> None:
        """An entry the terminal's sequence cannot carry raises before anything is written.

        A value that is not an integer is rejected by every terminal. The Linux console sequence has one hex digit
        for the index and two per component, so a wider value would end the sequence early.
        """
        for term, entry, error in (
            ("xterm-256color", (1, None, 0, 0), TypeError),
            ("xterm-256color", (1, 0.5, 0, 0), TypeError),
            ("xterm-256color", ("1", 0, 0, 0), TypeError),
            ("fbterm", (1, 0, None, 0), TypeError),
            ("fbterm", (1, 0, "0", 0), TypeError),
            ("linux", (1, 0, 0, None), TypeError),
            ("linux", (1.0, 0, 0, 0), TypeError),
            ("linux", (256, 0, 0, 0), ValueError),
            ("linux", (-1, 0, 0, 0), ValueError),
            ("linux", (1, 256, 0, 0), ValueError),
            ("linux", (1, 0, -1, 0), ValueError),
        ):
            with self.subTest(term=term, entry=entry):
                s = urwid.display.raw.Screen()
                s.term = term
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s._started = True

                with self.assertRaises(error):
                    s.modify_terminal_palette([(0, 0, 0, 0), entry])

                self.assertEqual([], written)
                self.assertEqual(set(), s._modified_palette_entries)

    def test_modify_terminal_palette_linux_console_skips_missing_entries(self) -> None:
        """The Linux console has entries 0-15 only: the others are skipped, and not reset on stop."""
        for entries, expected, modified in (
            ([(1, 255, 0, 0), (16, 0, 255, 0), (255, 0, 0, 255)], "\x1b]P1ff0000", {1}),
            ([(16, 0, 255, 0), (255, 0, 0, 255)], "", set()),
        ):
            with self.subTest(entries=entries):
                s = urwid.display.raw.Screen()
                s.term = "linux"
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s._started = True

                s.modify_terminal_palette(entries)

                self.assertEqual(expected, "".join(written))
                self.assertEqual(modified, s._modified_palette_entries)

    def test_reset_default_terminal_palette_linux_console(self) -> None:
        """The Linux console gets the same 16 basic colors whatever the color mode, since its palette has no more."""
        outputs: set[str] = set()
        for colors in (16, 88, 256, 2**24):
            with self.subTest(colors=colors):
                s = urwid.display.raw.Screen()
                s.term = "linux"
                s.set_terminal_properties(colors=colors)
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s._started = True

                s.reset_default_terminal_palette()

                output = "".join(written)
                self.assertEqual(16, output.count("\x1b]P"))
                self.assertTrue(output.startswith("\x1b]P0000000"))
                self.assertEqual(set(range(16)), s._modified_palette_entries)
                outputs.add(output)
        self.assertEqual(1, len(outputs))

    def test_reset_default_terminal_palette_in_short_sequences(self) -> None:
        """Send every entry in order, at most 16 per OSC 4 sequence, since some terminals drop a long one whole."""
        for colors, count in ((88, 88), (256, 256), (2**24, 256)):
            with self.subTest(colors=colors):
                s = urwid.display.raw.Screen()
                s.term = "xterm-256color"
                s.set_terminal_properties(colors=colors)
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s._started = True

                s.reset_default_terminal_palette()

                sequences = "".join(written).split("\x1b\\")
                self.assertEqual("", sequences.pop())
                indexes: list[int] = []
                for sequence in sequences:
                    self.assertTrue(sequence.startswith("\x1b]4;"), sequence)
                    entries = sequence.removeprefix("\x1b]4;").split(";")[::2]
                    self.assertLessEqual(len(entries), 16)
                    indexes.extend(map(int, entries))
                self.assertEqual(list(range(count)), indexes)
                self.assertEqual(set(range(count)), s._modified_palette_entries)

    def test_stop_restore_palette_noop_when_untouched(self):
        """No reset escape should be sent if the palette was never modified."""
        for term in ("xterm-256color", "linux"):
            with self.subTest(term=term):
                s = urwid.display.raw.Screen()
                s.term = term
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s._started = True

                s._stop_restore_palette()

                self.assertEqual([], written)

    def test_linux_palette_reset_is_not_the_last_write_on_stop(self):
        """A terminal that only claims TERM=linux reads ESC ] R as an unterminated OSC string.

        The sequences written after it on stop end that string, so it cannot swallow the shell prompt.
        """
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = urwid.display.raw.Screen(input=os.fdopen(read_fd, "rb", buffering=0), output=open(os.devnull, "w"))
        self.addCleanup(s._term_input_file.close)
        self.addCleanup(s._term_output_file.close)
        s.start()
        s.term = "linux"
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        s.modify_terminal_palette([(1, 255, 0, 0)])
        written.clear()

        s.stop()

        output = "".join(written)
        self.assertIn(escape.LINUX_RESET_PALETTE, output)
        self.assertIn(escape.ESC, output.partition(escape.LINUX_RESET_PALETTE)[2])

    def test_set_title(self) -> None:
        """The terminal's title is saved once before the first title, and None gives it back."""
        s = urwid.display.raw.Screen()
        s.term = "xterm-256color"
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        s._started = True

        for title, expected in (
            ("one", "\x1b[22;0t\x1b]2;one\x07"),
            ("two", "\x1b]2;two\x07"),
            (None, "\x1b[23;0t"),
            (None, ""),
            ("", "\x1b[22;0t\x1b]2;\x07"),
        ):
            with self.subTest(title=title):
                written.clear()
                s.set_title(title)
                self.assertEqual(expected, "".join(written))

    def test_set_title_removes_control_characters_and_unencodable_ones(self) -> None:
        """BEL, ESC, ST and the other controls cannot end the title, in UTF-8 or as 8-bit bytes of another encoding."""
        for encoding, title, expected in (
            ("utf-8", "a\x07b\x1b]0;c\x1b\\d\x9ce\x7ff\ng\th\x00", "ab]0;c\\defgh"),
            ("utf-8", "naïve 中", "naïve 中"),
            # UTF-8 as set_encoding() spells it, and a double-byte encoding, where 0x80-0x9f are parts of characters
            ("utf8", "Привет", "Привет"),
            ("utf", "Ā", "Ā"),
            ("gbk", "丂", "丂"),
            ("iso8859-1", "naïve 中", "naïve ?"),
            # bytes 0x80-0x9f: 0x9c is the 8-bit ST, 0x9b the 8-bit CSI
            ("koi8_r", "20°C Ж", "20?C Ж"),
            ("cp1252", "œuvre \u203a", "?uvre ?"),
        ):
            with self.subTest(encoding=encoding, title=title), set_temporary_encoding(encoding):
                s = urwid.display.raw.Screen()
                s.term = "xterm-256color"
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s._started = True

                s.set_title(title)

                self.assertEqual(f"\x1b[22;0t\x1b]2;{expected}\x07", "".join(written))

    def test_set_title_sends_nothing_to_a_terminal_that_prints_it(self) -> None:
        """The Linux virtual console and fbterm have no title, and a dumb terminal outside Windows would print it."""
        for term in ("linux", "fbterm", "dumb", "DUMB"):
            with self.subTest(term=term), mock.patch.object(raw_detection, "IS_WINDOWS", new=False):
                s = urwid.display.raw.Screen()
                s.term = term
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s._started = True

                s.set_title("app")
                s._restore_title()

                self.assertEqual([], written)

    def test_copy_to_clipboard(self) -> None:
        """The text goes out as UTF-8 in base64, so controls in it stay data, whatever the terminal encoding."""
        for encoding, text, expected in (
            ("utf-8", "", ""),
            ("utf-8", "hello", "aGVsbG8="),
            ("utf-8", "a\x07b\x1b]0;c\x1b\\d\x9ce 中", "YQdiG10wO2MbXGTCnGUg5Lit"),
            ("iso8859-1", "a\x07b\x1b]0;c\x1b\\d\x9ce 中", "YQdiG10wO2MbXGTCnGUg5Lit"),
            ("utf-8", "a\udcffb", "YT9i"),
        ):
            with self.subTest(encoding=encoding, text=text), set_temporary_encoding(encoding):
                s = urwid.display.raw.Screen()
                s.term = "xterm-256color"
                s._started = True
                written: list[str] = []

                with mock.patch.object(s, "write", side_effect=written.append), mock.patch.object(s, "flush"):
                    s.copy_to_clipboard(text)

                self.assertEqual(f"\x1b]52;c;{expected}\x07", "".join(written))

    def test_copy_to_clipboard_sends_nothing_to_a_terminal_that_prints_it(self) -> None:
        """The Linux virtual console and fbterm have no clipboard, and a dumb terminal outside Windows prints it."""
        for term in ("linux", "fbterm", "dumb", "DUMB"):
            with self.subTest(term=term), mock.patch.object(raw_detection, "IS_WINDOWS", new=False):
                s = urwid.display.raw.Screen()
                s.term = term
                s._started = True

                with mock.patch.object(s, "write") as write, mock.patch.object(s, "flush"):
                    s.copy_to_clipboard("text")

                write.assert_not_called()

    def test_copy_to_clipboard_without_a_useful_term(self) -> None:
        """Send the sequence with no TERM, and on Windows, where TERM does not describe the console."""
        for term, windows in (("", False), ("", True), ("dumb", True), ("fbterm", True)):
            with (
                self.subTest(term=term, windows=windows),
                mock.patch.object(raw_detection, "IS_WINDOWS", new=windows),
            ):
                s = urwid.display.raw.Screen()
                s.term = term
                s._started = True
                written: list[str] = []

                with mock.patch.object(s, "write", side_effect=written.append), mock.patch.object(s, "flush"):
                    s.copy_to_clipboard("hello")

                self.assertEqual("\x1b]52;c;aGVsbG8=\x07", "".join(written))

    def test_copy_to_clipboard_needs_a_running_screen(self) -> None:
        """Raise before the screen starts, and send nothing a console could print as text."""
        s = urwid.display.raw.Screen()
        s.term = "xterm-256color"

        with mock.patch.object(s, "write") as write, mock.patch.object(s, "flush"), self.assertRaises(RuntimeError):
            s.copy_to_clipboard("text")

        write.assert_not_called()

    def test_bell(self) -> None:
        """Write BEL to every terminal while the screen runs, and raise before it starts."""
        for term in ("xterm-256color", "linux", "dumb", ""):
            with self.subTest(term=term):
                s = urwid.display.raw.Screen()
                s.term = term
                written: list[str] = []
                with (
                    mock.patch.object(s, "write", side_effect=written.append),
                    mock.patch.object(s, "flush") as flush,
                ):
                    with self.assertRaises(RuntimeError):
                        s.bell()
                    self.assertEqual([], written)

                    s._started = True
                    s.bell()

                self.assertEqual("\x07", "".join(written))
                flush.assert_called_once_with()

    def test_set_progress(self) -> None:
        """Write each state while the screen runs, the indeterminate one without a percent, and None removes it."""
        s = urwid.display.raw.Screen()
        s.term = "xterm-256color"
        s._started = True
        written: list[str] = []
        with mock.patch.object(s, "write", side_effect=written.append), mock.patch.object(s, "flush"):
            s.set_progress(None)
            for state, percent in (("normal", 0), ("error", 100), ("paused", 30), ("indeterminate", 77)):
                s.set_progress(state, percent=percent)
            s.set_progress(None)
            s.set_progress(None)

        progress = escape.SET_PROGRESS
        self.assertEqual(
            [f"{progress}1;0", f"{progress}2;100", f"{progress}4;30", f"{progress}3;0", f"{progress}0;0"],
            [part.removesuffix(escape.ST) for part in written],
        )

    def test_set_progress_refuses_a_bad_state_or_percent(self) -> None:
        """Raise for a percent that is not an integer from 0 to 100 and for an unknown state, and keep nothing.

        A state without a percent ignores it.
        """
        s = urwid.display.raw.Screen()
        s.term = "xterm-256color"
        with mock.patch.object(s, "write") as write, mock.patch.object(s, "flush"):
            for state, percent, error in (
                ("normal", -1, ValueError),
                ("error", 101, ValueError),
                ("done", 50, ValueError),
                ("paused", 50.5, TypeError),
                ("normal", 50.0, TypeError),
            ):
                with self.subTest(state=state, percent=percent), self.assertRaises(error):
                    s.set_progress(state, percent=percent)  # type: ignore[arg-type]
            self.assertIsNone(s._progress)
            # a refused value is not shown at the next start
            s._started = True
            s._show_progress()
            write.assert_not_called()

            s.set_progress("indeterminate", percent=500)
            s.set_progress(None, percent=-1)

        self.assertEqual(
            [mock.call(f"{escape.SET_PROGRESS}3;0{escape.ST}"), mock.call(f"{escape.SET_PROGRESS}0;0{escape.ST}")],
            write.call_args_list,
        )

    def test_set_progress_sends_nothing_to_a_terminal_that_prints_it(self) -> None:
        """The Linux virtual console, fbterm and a dumb terminal outside Windows would print the sequence."""
        for term in ("linux", "fbterm", "dumb"):
            with self.subTest(term=term), mock.patch.object(raw_detection, "IS_WINDOWS", new=False):
                s = urwid.display.raw.Screen()
                s.term = term
                s._started = True
                with mock.patch.object(s, "write") as write, mock.patch.object(s, "flush"):
                    s.set_progress("normal", percent=10)
                    s.set_progress(None)

                write.assert_not_called()

    def test_draw_screen_ignores_eintr(self):
        """An EINTR OSError from write() during draw_screen() is swallowed (interrupted syscall)."""
        s = urwid.display.raw.Screen()
        s._setup_G1_done = True  # skip the G1-setup write, so the error comes from the frame write under test
        s.write = mock.Mock(side_effect=OSError(errno.EINTR, "interrupted system call"))
        s.flush = lambda: None
        s._started = True

        canvas = urwid.Text("x").render((1,))
        s.draw_screen((1, canvas.rows()), canvas)  # must not raise

    def test_setup_g1_propagates_oserror(self):
        """A terminal that cannot be written to raises instead of retrying, and the setup is tried again later."""
        s = urwid.display.raw.Screen()
        s.write = mock.Mock(side_effect=OSError(errno.EIO, "I/O error"))
        s.flush = lambda: None

        canvas = urwid.Text("x").render((1,))
        with mock.patch.object(s, "_started", True):
            for _ in range(2):
                with self.assertRaises(OSError):
                    s.draw_screen((1, canvas.rows()), canvas)

        self.assertEqual([mock.call(escape.DESIGNATE_G1_SPECIAL)] * 2, s.write.call_args_list)

    def test_setup_g1_after_restart(self) -> None:
        """Designate G1 once while the screen runs, and again on the first draw after it is stopped and restarted."""
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        input_file = self.enterContext(os.fdopen(read_fd, "rb", buffering=0))
        s = urwid.display.raw.Screen(input=input_file, output=io.StringIO())
        written: list[str] = []
        with (
            mock.patch.object(s, "write", side_effect=written.append),
            mock.patch.object(s, "flush"),
        ):
            for _ in range(2):
                s.start()
                for text in ("x", "y"):
                    canvas = urwid.Text(text).render((1,))
                    s.draw_screen((1, canvas.rows()), canvas)
                s.stop()

        self.assertEqual(2, written.count(escape.DESIGNATE_G1_SPECIAL))
        # each run designates G1 in its first frame, before the stop that ends it
        stops = [i for i, data in enumerate(written) if escape.SI in data]
        designations = [i for i, data in enumerate(written) if data == escape.DESIGNATE_G1_SPECIAL]
        self.assertLess(designations[0], stops[0])
        self.assertLess(stops[0], designations[1])

    def test_draw_screen_reraises_other_oserror(self):
        """An OSError with an errno other than EINTR during draw_screen() must propagate."""
        s = urwid.display.raw.Screen()
        s._setup_G1_done = True  # skip the G1-setup write, so the error comes from the frame write under test
        s.write = mock.Mock(side_effect=OSError(errno.EIO, "I/O error"))
        s.flush = lambda: None
        s._started = True

        canvas = urwid.Text("x").render((1,))
        with self.assertRaises(OSError):
            s.draw_screen((1, canvas.rows()), canvas)

    def test_get_available_raw_input_drains_resize_pipe(self):
        """Every pending write on the resize pipe is drained in one call, however many arrived."""
        s = urwid.display.raw.Screen()
        # Only the resize-pipe drain is under test here: route around the keyboard-input side
        # (_wait_for_input_ready()'s select() over get_input_descriptors(), which is platform- and
        # terminal-state-sensitive -- e.g. it needs a started screen with a real selectable input,
        # and an empty descriptor list raises WSAEINVAL when select()ed on Windows) entirely.
        s._get_input_codes = list
        s._resize_pipe_wr.send(b"R")
        s._resize_pipe_wr.send(b"R")
        s._resize_pipe_wr.send(b"R")

        codes = s.get_available_raw_input()

        self.assertEqual([], codes)
        # The pipe is now empty: a second call must not find anything left to drain either.
        self.assertEqual([], s.get_available_raw_input())

    def test_input_refused_by_the_default_selector_is_reported_ready(self):
        """Input the default selector refuses with EINVAL, as kqueue on macOS refuses /dev/tty, is still waited for."""
        gc.collect()  # see TtyRefusingSelector
        s = urwid.display.raw.Screen()
        rd, wr = socket.socketpair()
        self.addCleanup(rd.close)
        self.addCleanup(wr.close)
        s.get_input_descriptors = lambda: [rd.fileno()]
        wr.send(b"x")

        with mock.patch.object(selectors, "DefaultSelector", TtyRefusingSelector):
            ready = s._wait_for_input_ready(0)

        self.assertEqual([rd.fileno()], ready)

    def test_resize_drops_screen_buffer_in_parse_input(self):
        """The resize handler leaves the screen buffer to the drawing thread, which drops it with the report."""
        s = urwid.display.raw.Screen()
        s.screen_buf = [[]]

        s._sigwinch_handler()

        self.assertTrue(s._resized)
        self.assertEqual([[]], s.screen_buf)

        keys, _raw = s.parse_input(None, None, [])

        self.assertEqual(["window resize"], keys)
        self.assertFalse(s._resized)
        self.assertIsNone(s.screen_buf)

    def test_resize_wake_up_does_not_block_on_a_full_socket(self):
        """A wake-up already pending in a full socket is enough, so the handler returns instead of blocking."""
        s = urwid.display.raw.Screen()
        with mock.patch.object(s, "_resize_pipe_wr") as wake_socket:
            wake_socket.send.side_effect = BlockingIOError

            s._sigwinch_handler()

        wake_socket.send.assert_called_once_with(b"R")
        self.assertTrue(s._resized)

    def test_attrspec_hash_is_stable_and_matches_equal_instances(self):
        """AttrSpec caches its hash at construction time; equal instances must still hash equal,
        and the cached value must match what a fresh hash computation would give.
        """
        a = AttrSpec("yellow", "dark blue")
        b = AttrSpec("yellow", "dark blue")

        self.assertEqual(a, b)
        self.assertEqual(hash(a), hash(b))
        self.assertEqual(hash((a.__class__, a._value, a.hyperlink)), hash(a))

    def test_attr_to_escape_uses_attrspec_as_dict_key(self):
        """_pal_escape.get(a) is looked up with an AttrSpec instance directly (not just by
        palette name), which requires AttrSpec to hash and compare consistently.
        """
        s = urwid.display.raw.Screen()
        s.set_terminal_properties(colors=256)
        a = s.AttrSpec("brown", "dark green")
        s._pal_escape[a] = ("sentinel escape", "")

        self.assertEqual("sentinel escape", s._attr_to_escape(a))
        self.assertEqual("sentinel escape", s._attr_to_escape(s.AttrSpec("brown", "dark green")))

    def test_legacy_get_input_nonblocking_warns_and_still_polls(self):
        class LegacyScreen(urwid.display.raw.Screen):
            def get_input_nonblocking(self):
                return None, ["a"], [97]

        s = LegacyScreen()
        received = []
        with self.assertWarns(DeprecationWarning) as ctx:
            wrapper = s._make_legacy_input_wrapper(mock.Mock(), lambda keys, raw: received.append((keys, raw)))
        self.assertEqual(__file__, ctx.filename)
        self.assertIn("will be removed in version 7.0", str(ctx.warning))

        wrapper()
        self.assertEqual([(["a"], [97])], received)
