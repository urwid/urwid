from __future__ import annotations

import re
import unittest

import urwid
import urwid.ansi_parser
import urwid.vterm
from tests.vterm.util import DEFAULT, TermTestBase
from urwid.util import set_temporary_encoding


class TermModesTest(TermTestBase):
    def test_set_leds(self):
        self.connect_signal("leds")
        self.write(r"\e[0qtest1")
        self.expect("test1")
        self.expect_signal("clear")
        self.write(r"\e[3q\e[H\e[Ktest2")
        self.expect("test2")
        self.expect_signal("caps_lock")
        self.disconnect_signal("leds")

    def test_in_listbox(self):
        listbox = urwid.ListBox([urwid.BoxAdapter(self.term, 80)])
        listbox.render((80, 24))

    def test_bracketed_paste_mode_on(self):
        self.write(r"\e[?2004htest")
        self.expect("test")
        self.assertTrue(self.term.term_modes.bracketed_paste)
        self.term.keypress(None, "begin paste")
        self.term.keypress(None, "A")
        self.term.keypress(None, "end paste")
        self.expect(r"test^[[200~A^[[201~")

    def test_bracketed_paste_mode_off(self):
        self.write(r"\e[?2004ltest")
        self.expect("test")
        self.assertFalse(self.term.term_modes.bracketed_paste)
        self.term.keypress(None, "begin paste")
        self.term.keypress(None, "B")
        self.term.keypress(None, "end paste")
        self.expect(r"testB")

    def test_focus_reporting(self) -> None:
        """Send the focus changes the display reports as CSI I and CSI O while mode 1004 is set.

        Without the mode the focus keys are not handled, and a focus change never starts a key grab.
        A report the pty cannot take, as the child reads no input, is dropped rather than waited for.
        """
        for label, mode, child_reads, sent, result in (
            ("mode set", r"\e[?1004h", True, b"\x1b[I\x1b[O", None),
            ("mode set, the child reads no input", r"\e[?1004h", False, b"", None),
            ("mode reset", r"\e[?1004h\e[?1004l", True, b"", "focus in"),
            ("mode never set", "", True, b"", "focus in"),
        ):
            with self.subTest(label):
                self.restart()
                self.write(mode)
                self.read()
                self.pty.from_widget.clear()
                self.pty.child_reads = child_reads
                self.term.keygrab = False
                self.assertEqual(self.term.keypress(self.termsize, "focus in"), result)
                self.assertEqual(self.term.keypress(self.termsize, "focus out"), result and "focus out")
                self.assertEqual(bytes(self.pty.from_widget), sent)
                self.assertFalse(self.term.keygrab)

    def test_synchronized_output_mode_on(self):
        self.write(r"\e[?2026htest")
        self.expect("test")
        self.assertTrue(self.term.term_modes.synchronized_output)

    def test_synchronized_output_mode_off(self):
        self.write(r"\e[?2026ltest")
        self.expect("test")
        self.assertFalse(self.term.term_modes.synchronized_output)

    def test_synchronized_output_block_spanning_chunks_drains_in_one_feed(self):
        """A synchronized-output block bigger than one os.read() chunk (4096 bytes) is fully
        drained within a single feed() call, so a render() in between never lands mid-block.
        """
        self.write(r"\e[?2026h" + "a" * 5000 + r"\e[?2026l" + "B")

        got = self.read()

        self.assertFalse(self.term.term_modes.synchronized_output)
        self.assertTrue(got.endswith(b"B"))

    def test_control_sequences(self) -> None:
        """Draw the screen each control sequence is specified to produce."""
        for label, size, output, screen in (
            ("ICH inserts blanks at the cursor", (80, 24), r"abcdef\e[1G\e[2@XY", "XYabcdef"),
            ("DCH pulls the rest of the line left", (80, 24), r"abcdef\e[2G\e[2P", "adef"),
            ("ECH blanks cells without moving the rest", (80, 24), r"abcdef\e[2G\e[3X", "a   ef"),
            ("HTS sets a tabstop", (80, 24), "\\e[3g\\e[1;5H\\eH\\e[1G\ta", "    a"),
            ("TBC 0 clears the tabstop at the cursor", (80, 24), "\\e[1;9H\\e[g\\e[1G\ta", " " * 16 + "a"),
            ("TBC 3 clears every tabstop", (80, 24), "\\e[3g\\e[1G\ta", " " * 79 + "a"),
            ("HT moves over cells without erasing them", (80, 24), "abc\r\tX", "abc     X"),
            ("NEL and RI", (80, 24), r"a\eEb\eMc", "ac\nb"),
            ("IND keeps the column", (80, 24), r"a\eDb", "a\n b"),
            ("IRM inserts instead of replacing", (80, 24), r"abc\e[1G\e[4hX", "Xabc"),
            ("LNM makes VT a newline", (80, 24), "\\e[20hab\x0bcd", "ab\ncd"),
            ("DECALN fills the screen with E", (4, 2), r"\e#8", "EEEE\nEEEE"),
            ("OSC palette set ends with its 7th hex digit", (80, 24), r"\e]Pabcdef0xy", "xy"),
            ("OSC palette reset ends with its R", (80, 24), r"\e]Rxy", "xy"),
            ("OSC palette set cut short by ST", (80, 24), r"\e]Pabcdef\e\xy", "xy"),
            ("OSC palette set cut short by a CSI", (80, 24), r"ab\e]Pabcdef\e[1GX", "Xb"),
            ("A control inside an OSC palette set is executed", (80, 24), "ab\\e]P0\rff0000c", "cb"),
            ("BEL inside an OSC palette set does not end it", (80, 24), "a\\e]P0\x07ff0000b", "ab"),
            ("CAN cancels an OSC palette set", (80, 24), "a\\e]P0\x18f0b", "af0b"),
            ("SUB cancels an OSC palette set", (80, 24), "a\\e]P0\x1af0b", "af0b"),
            ("DEL inside an OSC palette set is ignored", (80, 24), "a\\e]P0\x7fff0000b", "ab"),
            ("SO inside an OSC palette set is executed", (80, 24), "\\e)Ba\\e]P\x0e0ff0000\tb", "a\tb"),
            ("DECRC leaves display control mode on", (80, 24), "\\e[3h\\e7\\e8a\tb", "a\tb"),
            ("ESC inside a CSI sequence starts a new one", (80, 24), r"ab\e[3\e[1GX", "Xb"),
            ("C1 CSI is displayed in display control mode", (80, 24), "\\e[3hab\x9bc", "ab\x9bc"),
            ("HT is displayed in display control mode", (80, 24), "\\e[3ha\tb", "a\tb"),
            ("SO turns display control mode on", (80, 24), "\\e)Ba\x0e\tb", "a\tb"),
            ("SI turns display control mode off", (80, 24), "\\e[11ma\x0f\tb", "a       b"),
            ("SO inside a CSI is executed, and the CSI continues", (80, 24), "\\e)Bab\\e[1\x0eC\tc", "ab \tc"),
            ("display control mode still executes CR and FF", (80, 24), "\\e[3hab\rc\x0cd", "cb\n d"),
            ("display control mode executes FF inside a CSI", (80, 24), "\\e[3hab\\e[2\x0cCc", "ab\n    c"),
            ("display control mode executes CR after an ESC", (80, 24), "\\e[3hab\\e\r[1Cc", "ac"),
            ("ESC after an ESC starts a new sequence", (80, 24), r"ab\e\e[1GX", "Xb"),
            ("ESC inside ESC % starts a new sequence", (80, 24), r"ab\e%\e[1GX", "Xb"),
            ("ESC inside ESC ( starts a new sequence", (4, 2), r"\e(\e#8", "EEEE\nEEEE"),
            ("ESC inside ESC # starts a new sequence", (80, 24), r"ab\e#\ecd", "d"),
            ("ESC # c is no terminal reset", (80, 24), r"ab\e#cd", "abd"),
            ("ESC # M is no reverse line feed", (80, 24), "a\nb\\e#Mc", "a\nbc"),
            ("DECSTBM with top below bottom is ignored", (80, 24), r"\e[5;2rtext", "text"),
            ("CUU, CUF, CUD and CUB are relative", (80, 24), r"\e[3;3H\e[2A\e[2C\e[1B\e[3Dx", "\n x"),
            ("CNL and CPL go to the first column", (80, 24), r"\e[2;5H\e[1Ea\e[2Fb", "b\n\na"),
            ("VPA keeps the column", (80, 24), r"\e[3dx", "\n\nx"),
            ("SCOSC and SCORC", (80, 24), r"ab\e[s\e[3;1Hcd\e[uXY", "abXY\n\ncd"),
            ("UTF-8 and default charset selection", (80, 24), r"\e%G\e%@ab", "ab"),
            ("IL pushes the bottom line off the region", (3, 3), "a\nb\nc\\e[H\\e[L", "\na\nb"),
            ("IL below the scrolling region is ignored", (3, 4), "a\nb\nc\nd\\e[1;2r\\e[4;1H\\e[L", "a\nb\nc\nd"),
            ("DL below the scrolling region is ignored", (3, 4), "a\nb\nc\nd\\e[1;2r\\e[4;1H\\e[M", "a\nb\nc\nd"),
            ("IL moves the cursor to the first column", (3, 3), "abc\nabc\\e[2;3H\\e[LX", "abc\nX\nabc"),
            ("DL moves the cursor to the first column", (3, 3), "abc\nabc\nabc\\e[2;3H\\e[MX", "abc\nXbc"),
            ("IL ends a pending wrap", (3, 3), "abc\\e[LX", "X\nabc"),
            (
                "IL outside the scrolling region keeps the cursor",
                (3, 4),
                "a\nb\nc\nd\\e[1;2r\\e[4;2H\\e[LX",
                "a\nb\nc\ndX",
            ),
        ):
            with self.subTest(label):
                self.restart(*size)
                self.write(output)
                self.expect(screen)

    def test_color_probe_keeps_the_saved_cursor_and_the_rendition(self) -> None:
        """The raw display's rendition probe, ended by the SGR sequence of its last frame, changes neither."""
        frame = "\x1b[0;33;1;4;44m"
        probe = "\x1b[48:2::135:175:215m\x1bP$qm\x1b\\\x1b[49m\x1b[c" + frame
        request = "\x1bP$qm\x1b\\"
        self.write(f"\x1b[3;5H\x1b7\x1b[1;1H{frame}{request}{probe}{request}\x1b8\x1b[6n")
        self.drain()

        replies = bytes(self.pty.from_widget)
        before, probed, after = re.findall(rb"\x1bP1\$r([0-9;:]*m)\x1b\\", replies)
        self.assertEqual(b"0;1;4;33;48;2;135;175;215m", probed)
        self.assertEqual(before, after)
        self.assertTrue(replies.endswith(b"\x1b[3;5R"), replies)


class TermCsiTest(TermTestBase):
    def test_c1_csi(self) -> None:
        """Run byte 0x9B as CSI in an 8-bit encoding.

        There it starts a sequence as ESC [ does.
        """
        for label, output, screen in (
            ("ESC inside a C1 CSI sequence starts a new one", "ab\x9b3\\e[1GX", "Xb"),
            ("C1 CSI inside a CSI sequence starts a new one", "ab\\e[3\x9b1GX", "Xb"),
            ("C1 CSI inside ESC ( starts a new sequence", "ab\\e(\x9b1GX", "Xb"),
            ("C1 CSI after an ESC starts a new sequence", "ab\\e\x9b1GX", "Xb"),
            ("C1 CSI after an over-long CSI starts a new one", "ab\\e[" + "1;" * 300 + "\x9b1GX", "Xb"),
            ("C1 CSI after an ESC inside an OSC string starts a CSI", "ab\\e]0;t\\e\x9b1GX", "Xb"),
        ):
            with self.subTest(label), set_temporary_encoding("iso8859-1"):
                self.restart(80, 24)
                self.write(output)
                self.expect(screen)

    def test_lone_csi_byte_in_utf8_is_dropped(self) -> None:
        """Drop byte 0x9B in UTF-8, as xterm does.

        On its own it is not valid UTF-8, and it is dropped also inside an escape sequence or a command string.
        """
        for label, output, screen in (
            ("outside a sequence", "ab\x9b3\\e[1GX", "Xb3"),
            ("inside a CSI sequence, which continues", "ab\\e[3\x9b1GX", "ab" + " " * 28 + "X"),
            ("inside ESC (", "ab\\e(\x9b1GX", "abGX"),
            ("after an ESC", "ab\\e\x9b1GX", "abGX"),
            ("before parameters", "ab\x9b2DC", "ab2DC"),
            ("after an ESC inside an OSC string", "ab\\e]0;t\\e\x9b1GX", "abGX"),
        ):
            with self.subTest(label), set_temporary_encoding("utf-8"):
                self.restart(80, 24)
                self.write(output)
                self.expect(screen)

    def test_huge_counts_are_bounded_by_the_screen(self) -> None:
        """Apply an ICH, DCH, IL or DL count larger than the screen at once instead of once per unit.

        A count applied one unit at a time does not finish, and the project-wide pytest timeout fails the test.
        """
        count = 10**15
        for label, size, output, screen in (
            ("ICH", (80, 24), rf"abcdef\e[3G\e[{count}@x", "abx"),
            ("DCH", (80, 24), rf"abcdef\e[3G\e[{count}Px", "abx"),
            ("IL", (3, 3), f"a\nb\nc\\e[2;1H\\e[{count}Lx", "a\nx"),
            ("DL", (3, 3), f"a\nb\nc\\e[2;1H\\e[{count}Mx", "a\nx"),
        ):
            with self.subTest(label):
                self.restart(*size)
                self.write(output)
                self.expect(screen)

    def test_overlong_sequences_are_bounded_and_skipped(self) -> None:
        """Skip a CSI or OSC sequence over the shared length limit, without buffering more than the limit."""
        csi_limit = urwid.ansi_parser.MAX_CSI_LENGTH
        osc_limit = urwid.ansi_parser.MAX_OSC_LENGTH
        for label, output in (
            ("CSI over the limit is not applied", "a\\e[" + "1;" * csi_limit + "31mb"),
            ("OSC over the limit ends at BEL", "a\\e]0;" + "A" * osc_limit + "\ab"),
            ("OSC over the limit ends at ST", "a\\e]0;" + "A" * osc_limit + "\\e\\b"),
        ):
            with self.subTest(label):
                self.restart()
                self.connect_signal("title")
                self.write(output)
                self.drain()
                self.expect([[(DEFAULT, None, b"a"), (DEFAULT, None, b"b")]], raw=True)
                self.assertIsNone(self._sig_response)
                self.disconnect_signal("title")
        for label, output, limit in (
            ("unterminated CSI", "\\e[" + "1;" * 10 * csi_limit, csi_limit),
            ("unterminated OSC", "\\e]0;" + "A" * 10 * osc_limit, osc_limit),
        ):
            with self.subTest(label):
                self.restart()
                self.write(output)
                self.drain()
                self.assertLessEqual(len(self.term.term.escbuf), limit)
        # an ESC other than ST ends an over-long OSC and starts the next sequence
        self.restart()
        self.write("\\e]0;" + "A" * osc_limit + "\\e[31mx")
        self.drain()
        self.expect([[(urwid.AttrSpec("dark red", "default"), None, b"x")]], raw=True)

    def test_insert_and_remove_lines_at_a_given_row(self) -> None:
        """Insert or remove lines at the row passed in, not at the cursor or the top of the scrolling region."""
        for label, edit, screen in (
            ("insert", lambda canvas: canvas.insert_lines(row=1), "a\n\nb"),
            ("remove", lambda canvas: canvas.remove_lines(row=1), "a\nc"),
        ):
            with self.subTest(label):
                self.restart(3, 3)
                self.write("a\nb\nc")
                self.read()
                edit(self.term.term)
                self.expect(screen)


if __name__ == "__main__":
    unittest.main()
