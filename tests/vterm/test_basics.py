from __future__ import annotations

import itertools
import unittest

import urwid
import urwid.ansi_parser
import urwid.vterm
from tests.vterm.util import DEFAULT, TermTestBase
from urwid.util import set_temporary_encoding


class TermBasicsTest(TermTestBase):
    def test_simplestring(self):
        self.write("hello world")
        self.expect("hello world")

    def test_linefeed(self):
        self.write("hello\x0aworld")
        self.expect("hello\nworld")

    def test_linefeed2(self):
        self.write("aa\b\b\\eDbb")
        self.expect("aa\nbb")

    def test_carriage_return(self):
        self.write("hello\x0dworld")
        self.expect("world")

    def test_insertlines(self):
        self.write("\\e[0;0flast\\e[0;0f\\e[10L\\e[0;0ffirst\nsecond\n\\e[11D")
        self.expect("first\nsecond\n\n\n\n\n\n\n\n\nlast")

    def test_deletelines(self):
        self.write("1\n2\n3\n4\\e[2;1f\\e[2M")
        self.expect("1\n4")

    def test_nul(self):
        self.write("a\0b")
        self.expect("ab")

    def test_movement(self):
        self.write(r"\e[10;20H11\e[10;0f\e[20C\e[K")
        self.expect("\n" * 9 + " " * 19 + "1")
        self.write("\\e[A\\e[B\\e[C\\e[D\b\\e[K")
        self.expect("")
        self.write(r"\e[50A2")
        self.expect(" " * 19 + "2")
        self.write("\b\\e[K\\e[50B3")
        self.expect("\n" * 23 + " " * 19 + "3")
        self.write("\b\\e[K" + r"\eM" * 30 + r"\e[100C4")
        self.expect(" " * 79 + "4")
        self.write(r"\e[100D\e[K5")
        self.expect("5")

    def test_horizontal_resize(self):
        self.resize(80, 24)
        self.edgewall()
        self.expect("1-" + " " * 76 + "-2" + "\n" * 22 + "3-" + " " * 76 + "-4")
        self.resize(78, 24, soft=True)
        self.flush()
        self.expect("1-" + "\n" * 22 + "3-")
        self.resize(80, 24, soft=True)
        self.flush()
        self.expect("1-" + "\n" * 22 + "3-")

    def test_vertical_resize(self):
        self.resize(80, 24)
        self.edgewall()
        self.expect("1-" + " " * 76 + "-2" + "\n" * 22 + "3-" + " " * 76 + "-4")
        # the bottom line is redrawn one row higher each time, and the blank rows below it go first,
        # so the top line stays on the screen
        for y in range(23, 1, -1):
            self.resize(80, y, soft=True)
            self.write(r"\e[%df\e[J3-\e[%d;%df-4" % (y, y, 79))
            desc = "try to rescale to 80x%d." % y
            self.expect("1-" + " " * 76 + "-2" + "\n" * (y - 1) + "3-" + " " * 76 + "-4", desc)
        self.resize(80, 24, soft=True)
        self.flush()
        self.expect("1-" + " " * 76 + "-2" + "\n" + "3-" + " " * 76 + "-4")

    def test_defargs(self):
        self.write_movements("")
        self.expect("aaa   ddd      eee\n   ccc   fff bbb")

    def test_nullargs(self):
        self.write_movements("0")
        self.expect("aaa   ddd      eee\n   ccc   fff bbb")

    def test_erase_line(self):
        self.write("1234567890\\e[5D\\e[K\n1234567890\\e[5D\\e[1K\naaaaaaaaaaaaaaa\\e[2Ka")
        self.expect("12345\n      7890\n               a")

    def test_erase_display(self):
        self.write(r"1234567890\e[5D\e[Ja")
        self.expect("12345a")
        self.write(r"98765\e[8D\e[1Jx")
        self.expect("   x5a98765")
        # mode 1 erases through the cursor cell, also on a row below the first
        self.write("\\ecabc\ndef\ngh\\e[2;2H\\e[1J")
        self.expect("\n  f\ngh")
        self.write("\\ecabc\ndef\\e[2;1H\\e[1J")
        self.expect("\n ef")
        # in origin mode the rows outside the scrolling region are erased too, as in xterm
        for erase, screen in (
            (r"\e[2J", ""),
            (r"\e[?2J", ""),
            (r"\e[H\e[J", "X"),
            (r"\e[2;1H\e[1J", "\n\n\nX\nX\nX"),
        ):
            with self.subTest(erase):
                self.write("\\ecX\nX\nX\nX\nX\nX\\e[2;4r\\e[?6h" + erase)
                self.expect(screen)

    def test_erased_cells_keep_the_colours_only(self) -> None:
        """Give erased, inserted and scrolled-in cells the colours but not the attribute flags, as xterm does.

        DECERA keeps the flags, and DECALN fills with plain E's, also as in xterm.
        """
        blue = urwid.AttrSpec("default", "dark blue")
        reverse = urwid.AttrSpec("default,standout", "dark blue")
        for label, data, cell in (
            ("EL", r"\e[7;4;1;44m\e[K", (blue, None, b" ")),
            ("ECH", r"\e[7;4;1;44m\e[2X", (blue, None, b" ")),
            ("DECSEL", r"\e[7;4;1;44m\e[?K", (blue, None, b" ")),
            ("ICH", r"X\e[1;1H\e[7;4;1;44m\e[@", (blue, None, b" ")),
            ("IL", r"\e[7;4;1;44m\e[L", (blue, None, b" ")),
            ("ED with default colours", r"\e[7;4m\e[2J", (None, None, b" ")),
            ("ED from the middle row", r"\e[2;2H\e[44m\e[1J", (blue, None, b" ")),
            ("DECERA keeps the flags", r"\e[7;44m\e[1;1;1;2$z", (reverse, None, b" ")),
            ("DECALN ignores the attributes and the charset", r"\e[7;44m\e(0\e#8", (None, None, b"E")),
        ):
            with self.subTest(label):
                self.restart(4, 2)
                self.write(data)
                self.read()
                self.assertEqual(self.term.term.term[0][0], cell)

    def test_selective_erase(self) -> None:
        """Keep the protected characters in the erases xterm keeps them in.

        Those DECSCA protected are kept by DECSED, DECSEL and DECSERA, and those SPA protected by ED, EL, ECH, DECSED
        and DECSEL until DECSCA, DECSTR or RIS.
        """
        for label, data, screen in (
            ("DECSEL", r"\e[1;1H\e[?K", " BC"),
            ("DECSED", "\nEF\\e[?2J", " BC"),
            ("DECSERA", r"\e[1;1;1;4${", " BC"),
            ("DECSERA outside the rectangle", r"\e[1;3;1;4${", "ABC"),
            ("EL", r"\e[1;1H\e[K", ""),
            ("DCH, which shifts the protection", r"\e[1;1H\e[P\e[?K", "BC"),
            ("insert mode, which protects the inserted characters", '\\e[1;1H\\e[4h\\e[1"qE\\e[1;1H\\e[?K', "E BC"),
            (
                "DECRC on the alternate screen, which restores DECSCA",
                '\\e[1"q\\e[?1049h\\e[0"q\\e[?1049lE\\e[1;1H\\e[?K',
                " BC E",
            ),
        ):
            with self.subTest(label):
                self.restart()
                self.write('A\\e[1"qBC\\e[0"qD' + data)
                self.expect(screen)

        for label, data, screen in (
            ("ED", r"\e[1;1H\e[2J", " BC"),
            ("EL", r"\e[1;1H\e[K", " BC"),
            ("ECH", r"\e[1;1H\e[4X", " BC"),
            ("DECSED", r"\e[?2J", " BC"),
            ("DECSERA, which erases them", r"\e[1;1;1;4${", ""),
            ("ED after DECSCA, which ends the ISO protection with any value", r'\e[5"q\e[2J', ""),
            ("DECSED after DECSCA", r'\e[0"q\e[?2J', " BC"),
            ("ED after DECSTR", r"\e[!p\e[2J", ""),
            ("ED after DECRC, which does not restore the ISO protection", r'\e7\e[0"q\e8\e[2J', ""),
            ("ED, as DECRC restores the protection SPA set", r"\e[1;1H\eV\e7\eW\e8E\eW\e[2J", "EBC"),
            ("DECSEL, as EPA ends DECSCA", r'\e[1"qE\eWF\e[?2J', " BC E"),
        ):
            with self.subTest(f"SPA, {label}"):
                self.restart()
                self.write(r"A\eVBC\eWD" + data)
                self.expect(screen)

        self.restart()
        self.write(r"\eV\ec")
        self.read()
        self.assertFalse(self.term.term.modes.iso_protection, "RIS ends the ISO protection")

        red = urwid.AttrSpec("default", "dark red")
        self.restart(4, 2)
        self.write(r"\e[41mX\e[0;7;44m\e[${")
        self.read()
        self.assertEqual(self.term.term.term[0][0][::2], (red, b" "), "DECSERA keeps the cell's own attributes")

    def test_area_attributes_change_as_sgr(self) -> None:
        """Change attributes with DECCARA and DECRARA as SGR does, so bold brightens a basic colour and faint stays."""
        for label, data, sgr in (
            ("DECCARA 1", r"\e[31mA\e[0m\e[1;1;1;1;1$r", r"\e[31;1m"),
            ("DECCARA 22", r"\e[31;1mA\e[0m\e[1;1;1;1;22$r", r"\e[31m"),
            ("DECCARA 22 keeping faint", r"\e[1;2mA\e[0m\e[1;1;1;1;22$r", r"\e[2m"),
            ("DECRARA 1", r"\e[31;1mA\e[0m\e[1;1;1;1;1$t", r"\e[31m"),
            ("DECCARA 0 keeping the colours", r"\e[1;4;31;44mA\e[0m\e[1;1;1;1;0$r", r"\e[31;44m"),
            ("DECRARA 4 ending an underline in a style", r"\e[31;4:3mA\e[0m\e[1;1;1;1;4$t", r"\e[31m"),
            ("DECCARA 24 ending an underline in a style", r"\e[31;4:3mA\e[0m\e[1;1;1;1;24$r", r"\e[31m"),
        ):
            with self.subTest(label):
                self.restart(4, 2)
                self.write(sgr + "A")
                self.read()
                expected = self.term.term.term[0][0]
                self.restart(4, 2)
                self.write(data)
                self.read()
                self.assertEqual(self.term.term.term[0][0], expected)

    def test_scrolling_region_simple(self):
        # TODO(Aleksei): Issue #544
        self.write("\\e[10;20r\\e[10f1\n2\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12\\e[faa")
        self.expect("aa" + "\n" * 9 + "2\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12")

    def test_scrolling_region_reverse(self):
        self.write("\\e[2J\\e[1;2r\\e[5Baaa\r\\eM\\eM\\eMbbb\nXXX")
        self.expect("\n\nbbb\nXXX\n\naaa")

    def test_scrolling_region_move(self):
        self.write("\\e[10;20r\\e[2J\\e[10Bfoo\rbar\rblah\rmooh\r\\e[10Aone\r\\eM\\eMtwo\r\\eM\\eMthree\r\\eM\\eMa")
        self.expect("ahree\n\n\n\n\n\n\n\n\n\nmooh")

    def test_scrolling_twice(self):
        self.write(r"\e[?6h\e[10;20r\e[2;5rtest")
        self.expect("\ntest")

    def test_scrolling_region_scrollback(self) -> None:
        """Save the lines scrolled off a region only when it starts at the top row, as xterm does."""
        for region, row, saved, screen in (
            ("3;5", 5, [], "STATUS\nL1\nN1\nN2\nN3"),
            ("1;4", 4, [b"STATUS", b"L1", b"L2"], "L3\nN1\nN2\nN3\nL4"),
        ):
            with self.subTest(region=region):
                self.restart(10, 5)
                self.write(f"STATUS\nL1\nL2\nL3\nL4\\e[{region}r\\e[{row};1H\nN1\nN2\nN3")
                self.expect(screen)
                self.assertEqual(
                    [
                        b"".join(text for _attr, _charset, text in line).rstrip()
                        for line in self.term.term.scrollback_buffer
                    ],
                    saved,
                )
        # a view frozen with scroll_on_output off keeps the status line above such a region on its row
        self.restart(10, 5, scroll_on_output=False)
        self.write("L0\nL1\nL2\nL3\nL4\nL5\nL6\\e[1;1HSTATUS\\e[3;5r\\e[5;1H")
        self.drain()
        self.term.term.scroll_buffer(up=True, lines=2)
        self.expect("L0\nL1\nSTATUS\nL3\nL4")
        self.write("\nN1\nN2\nN3")
        self.expect("L0\nL1\nSTATUS\nL3\nN1")

    def test_wrap_below_scrolling_region(self) -> None:
        """Wrapping on a row below the scrolling region moves down a row, or stays on the last one, without scrolling."""
        for label, row, screen in (
            ("below the region", 5, "1\n2\n3\n\n" + "a" * 80 + "\nb"),
            ("on the last row", 24, "1\n2\n3" + "\n" * 21 + "b" + "a" * 79),
        ):
            with self.subTest(label):
                self.restart()
                self.write(f"1\n2\n3\\e[1;3r\\e[{row};1H" + "a" * 80 + "b")
                self.expect(screen)

    def test_cursor_scrolling_region(self):
        # TODO(Aleksei): Issue #544
        self.write("\\e[?6h\\e[10;20r\\e[10f1\n2\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12\\e[faa")
        self.expect("\n" * 9 + "aa\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12")

    def test_scrolling_region_simple_with_focus(self):
        # TODO(Aleksei): Issue #544
        self.write("\\e[10;20r\\e[10f1\n2\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12\\e[faa")
        self.expect("aa" + "\n" * 9 + "2\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12", focus=True)

    def test_scrolling_region_reverse_with_focus(self):
        self.write("\\e[2J\\e[1;2r\\e[5Baaa\r\\eM\\eM\\eMbbb\nXXX")
        self.expect("\n\nbbb\nXXX\n\naaa", focus=True)

    def test_scrolling_region_move_with_focus(self):
        self.write("\\e[10;20r\\e[2J\\e[10Bfoo\rbar\rblah\rmooh\r\\e[10Aone\r\\eM\\eMtwo\r\\eM\\eMthree\r\\eM\\eMa")
        self.expect("ahree\n\n\n\n\n\n\n\n\n\nmooh", focus=True)

    def test_scrolling_twice_with_focus(self):
        self.write(r"\e[?6h\e[10;20r\e[2;5rtest")
        self.expect("\ntest", focus=True)

    def test_cursor_scrolling_region_with_focus(self):
        # TODO(Aleksei): Issue #544
        self.write("\\e[?6h\\e[10;20r\\e[10f1\n2\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12\\e[faa")
        self.expect("\n" * 9 + "aa\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12", focus=True)

    def test_relative_region_jump(self):
        self.write(r"\e[21H---\e[10;20r\e[?6h\e[18Htest")
        self.expect("\n" * 19 + "test\n---")

    def test_set_multiple_modes(self):
        self.write(r"\e[?6;5htest")
        self.expect("test")
        self.assertTrue(self.term.term_modes.constrain_scrolling)
        self.assertTrue(self.term.term_modes.reverse_video)
        self.write(r"\e[?6;5l")
        self.expect("test")
        self.assertFalse(self.term.term_modes.constrain_scrolling)
        self.assertFalse(self.term.term_modes.reverse_video)

    def test_wrap_simple(self):
        self.write(r"\e[?7h\e[1;%dHtt" % self.term.width)
        self.expect(" " * (self.term.width - 1) + "t\nt")

    def test_wrap_backspace_tab(self):
        self.write("\\e[?7h\\e[1;%dHt\b\b\t\ta" % self.term.width)
        self.expect(" " * (self.term.width - 1) + "a")

    def test_tabulation_by_count(self) -> None:
        """Move the cursor forward (CHT) and back (CBT) by tab stops, stopping at the edges of the line."""
        for label, data, screen in (
            ("CHT moves to the second tab stop", r"a\e[2Ib", "a" + " " * 15 + "b"),
            ("CHT stops at the last column", r"\e[99Ib", " " * 79 + "b"),
            ("CBT moves to the tab stop before", r"\e[20G\e[Zb", " " * 16 + "b"),
            ("CBT moves to the second tab stop before", r"\e[20G\e[2Zb", " " * 8 + "b"),
            ("CBT stops at the first column", r"\e[20G\e[99Zb", "b"),
            ("CBT on a tab stop moves to the one before", r"\e[17G\e[Zb", " " * 8 + "b"),
            ("CBT from the last column", r"\e[1;80H\e[Zb", " " * 72 + "b"),
        ):
            with self.subTest(label):
                self.restart()
                self.write(data)
                self.expect(screen)

    def test_tabs_keep_a_pending_wrap(self) -> None:
        """Leave a pending wrap and the cursor as they are, as xterm does, so the next character wraps."""
        for label, tab in (
            ("HT", "\t"),
            ("CHT", r"\e[I"),
            ("CBT", r"\e[2Z"),
        ):
            with self.subTest(label):
                self.restart()
                self.write(r"\e[1;80Hx" + tab + "b")
                self.expect(" " * 79 + "x\nb")

    def test_repeat_character(self) -> None:
        """Repeat the character written just before REP, and nothing after anything else, as xterm does."""
        for label, data, screen in (
            ("the last character", r"ab\e[3bc", "abbbbc"),
            ("a count of 0 repeats once", r"a\e[0bc", "aac"),
            ("the base character of a cluster", "e\u0301\\e[2b", "e\u0301ee"),
            (
                "the base character of a cluster moved to the next line",
                "\\e[1;80H\u2764\ufe0f\\e[2b",
                "\n\u2764\ufe0f\u2764\u2764",
            ),
            ("nothing before the first character", r"\e[3ba", "a"),
            ("nothing after RIS", r"a\ec\e[3bb", "b"),
            ("nothing after a cursor move", r"a\e[3G\e[2b", "a"),
            ("nothing after CR", "ab\r\\e[2b", "ab"),
            ("nothing after LF", "ab\n\\e[2b", "ab"),
            ("nothing after NUL", "a\x00\\e[2b", "a"),
            ("nothing after DEL", "a\x7f\\e[2b", "a"),
            ("nothing after BEL", "a\x07\\e[2b", "a"),
            ("nothing after SGR", r"a\e[1m\e[2b", "a"),
            ("nothing after an unknown CSI", r"a\e[99z\e[2b", "a"),
            ("nothing after an OSC", "a\\e]2;t\x07\\e[2b", "a"),
            ("nothing after DECSC", r"a\e7\e[2b", "a"),
            ("nothing after a CSI cancelled by CAN", "a\\e[1\x18\\e[2b", "a"),
            ("nothing after a control character inside the REP", "a\\e[\x072b", "a"),
            ("nothing after another REP", r"a\e[2b\e[2b", "aaa"),
            ("nothing after a charset designation", r"a\e(B\e[2b", "a"),
            ("a wide character", "一\\e[2b", "一" * 3),
            ("wrapping to the next line", r"\e[1;79Ha\e[3b", " " * 78 + "aa\naa"),
        ):
            with self.subTest(label):
                self.restart()
                self.write(data.encode("utf-8").decode("iso8859-1"))
                self.expect(screen.encode("utf-8").decode("iso8859-1"))

        with self.subTest("a DEC special graphics character"), set_temporary_encoding("ascii"):
            self.restart()
            self.write(r"\e(0q\e[2b")
            self.expect([[(DEFAULT, "0", b"q")] * 3], raw=True)

    def test_repeat_count_far_larger_than_the_screen(self) -> None:
        """Leave the screen and the cursor as the same characters written one by one would.

        The count is at most 65535, as in xterm, and it is not run down, so a huge count returns at once.
        """
        for char, count in itertools.product(("a", "一"), (65532, 65533, 65534, 65535, 65536, 999999999)):
            with self.subTest(char=char, count=count):
                self.restart(5, 2)
                self.write(f"{char}\\e[{count}b".encode().decode("iso8859-1"))
                screen = self.read()
                state = (self.term.term.term_cursor, self.term.term.is_rotten_cursor)
                # the same number of characters modulo the line, past the first full screen
                written = 20 + (1 + min(count, 65535)) % (5 if char == "a" else 2)
                self.restart(5, 2)
                self.write((char * written).encode().decode("iso8859-1"))
                self.assertEqual(screen, self.read())
                self.assertEqual(state, (self.term.term.term_cursor, self.term.term.is_rotten_cursor))

    def test_cursor_motion_cancels_pending_wrap(self) -> None:
        """A character written after moving the cursor off a pending wrap stays where the cursor was moved to."""
        for label, move in (
            ("CUP", r"\e[2;80H"),
            ("CUD", r"\e[B"),
            ("VPA", r"\e[2d"),
            ("IND", r"\eD"),
            ("VT", "\v"),
            ("DECRC", r"\e8"),
            ("SCORC", r"\e[u"),
        ):
            with self.subTest(label):
                self.restart()
                self.write(r"\e[2;80H\e7\e[s\e[1;80HA" + move + "B")
                self.expect(" " * 79 + "A\n" + " " * 79 + "B")

    def test_cursor_visibility(self):
        self.write(r"\e[?25linvisible")
        self.expect("invisible", focus=True)
        self.assertEqual(self.term.term.cursor, None)
        self.assertIsNone(self.term.get_cursor_coords(self.termsize))
        self.write("\rvisible\\e[?25h\\e[K")
        self.expect("visible", focus=True)
        self.assertNotEqual(self.term.term.cursor, None)
        self.assertEqual(self.term.get_cursor_coords(self.termsize), self.term.term.cursor)

    def test_get_utf8_len(self):
        length = self.term.term.get_utf8_len(int("11110000", 2))
        self.assertEqual(length, 3)
        length = self.term.term.get_utf8_len(int("11000000", 2))
        self.assertEqual(length, 1)
        length = self.term.term.get_utf8_len(int("11111101", 2))
        self.assertEqual(length, 5)

    def test_encoding_unicode(self):
        """Read UTF-8 output as one cell per character.

        Under a UTF-8 encoding by either name, with or without ESC % G.
        """
        for encoding in ("utf-8", "utf8"):
            for select_utf8 in ("\\e%G", ""):
                with self.subTest(encoding=encoding, select_utf8=select_utf8), set_temporary_encoding(encoding):
                    self.write(f"\\ec{select_utf8}\xe2\x80\x94")
                    self.expect([[(DEFAULT, None, b"\xe2\x80\x94")]], raw=True)

    def test_encoding_unicode_ascii(self):
        with set_temporary_encoding("ascii"):
            self.write("\\e%G\xe2\x80\x94")
            self.expect("?")

    def test_encoding_unicode_csi_byte(self):
        """Show a UTF-8 character that is the CSI byte in urwid's encoding as a cell, and keep escapes as they were."""
        self.connect_signal("title")
        with set_temporary_encoding("cp1252"):
            # U+203A is 0x9B in cp1252.
            self.write("\\e%Ga\xe2\x80\xba1m")
            self.expect([[(DEFAULT, None, char) for char in (b"a", b"\x9b", b"1", b"m")]], raw=True)
            # In an OSC string the character is part of the title.
            self.write("\\e]2;a\xe2\x80\xbab\a")
            self.read()
            self.expect_signal("a\u203ab")
            # In CSI parameters it starts a new CSI, so ESC [ U+203A 25 l does not hide the cursor.
            self.write("\\e[\xe2\x80\xba25l")
            self.read()
            self.assertTrue(self.term.term_modes.visible_cursor)
        self.disconnect_signal("title")

    def test_encoding_unicode_ascii_dec_special(self):
        """A DEC drawing character, or a fallback to one, from a UTF-8 child is one cell in the DEC character set."""
        self.addCleanup(urwid.set_ascii_fallbacks, urwid.get_ascii_fallbacks())
        urwid.set_ascii_fallbacks({"\N{EM DASH}": "-", "\N{FULL BLOCK}": "\N{BOX DRAWINGS LIGHT VERTICAL}"})
        dec_q, dec_x = (DEFAULT, "0", b"q"), (DEFAULT, "0", b"x")
        with set_temporary_encoding("ascii"):
            # U+2500, U+2014 and U+2588 in UTF-8, then an ASCII "q" in the active character set
            self.write("\\e%G\xe2\x94\x80\xe2\x80\x94\xe2\x96\x88q")
            self.expect([[dec_q, (DEFAULT, None, b"-"), dec_x, (DEFAULT, None, b"q")]], raw=True)

            # the IBM PC mapping does not remap a cell that is already in the DEC character set
            self.write("\\ec\\e%G\\e[11m\xe2\x94\x80\\e[10m")
            self.expect([[dec_q]], raw=True)

            # insert mode stores the cell in the DEC character set as well
            self.write("\\ec\\e%Ga\\e[4h\\e[D\xe2\x94\x80")
            self.expect([[dec_q, (DEFAULT, None, b"a")]], raw=True)

    def test_encoding_wrong_unicode(self):
        with set_temporary_encoding("utf-8"):
            self.write("\\e%G\xc0\x99")
            self.expect("")

    def test_encoding_vt100_graphics(self):
        with set_temporary_encoding("ascii"):
            self.write("\\e)0\\e(0\x0fg\x0eg\\e)Bn\\e)0g\\e)B\\e(B\x0fn")
            self.expect(
                [
                    [
                        (DEFAULT, "0", b"g"),
                        (DEFAULT, "0", b"g"),
                        (DEFAULT, None, b"n"),
                        (DEFAULT, "0", b"g"),
                        (DEFAULT, None, b"n"),
                    ]
                ],
                raw=True,
            )

    def test_ibmpc_mapping(self):
        with set_temporary_encoding("ascii"):
            self.write("\\e[11m\x18\\e[10m\x18")
            self.expect([[(DEFAULT, "U", b"\x18")]], raw=True)

            # SO turns display control mode on, as on the Linux console, so CAN is drawn from G1; SI turns it off
            self.write("\\ec\\e)U\x0e\x18\x0f\\e[3h\x18\\e[3l\x18")
            self.expect([[(DEFAULT, "U", b"\x18"), (DEFAULT, None, b"\x18")]], raw=True)

            # SI, SO and DECRC end the IBM PC mapping of SGR 11, as on the Linux console
            for shift in ("\x0f", "\x0e", "\\e7\\e8", "\\e[s\\e[u"):
                self.write(f"\\ec\\e)B\\e[11m{shift}\xdb")
                self.expect([[(DEFAULT, None, b"\xdb")]], raw=True)

            # a slot designated as the IBM PC set stays one across DECRC
            self.write("\\ec\\e)U\x0e\\e7\\e8\xdb")
            self.expect([[(DEFAULT, "U", b"\xdb")]], raw=True)

            self.write("\\ec\\e[11m\xdb\x18\\e[10m\xdb")
            self.expect(
                [[(DEFAULT, "U", b"\xdb"), (DEFAULT, "U", b"\x18"), (DEFAULT, None, b"\xdb")]],
                raw=True,
            )

        with set_temporary_encoding("utf-8"):
            # a display writes "U" cells unchanged, so the C0 CAN and the C1 OSC must not reach a UTF-8 host terminal
            self.write("\\ec\\e%G\\e[11m\x18\xc2\x9d\xc3\xa9\\e[10m")
            self.expect([[(DEFAULT, "U", b"?"), (DEFAULT, "U", b"?"), (DEFAULT, "U", b"\xc3\xa9")]], raw=True)


if __name__ == "__main__":
    unittest.main()
