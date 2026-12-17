from __future__ import annotations

import typing
import unittest
from unittest import mock

import urwid
import urwid.ansi_parser
import urwid.vterm
from tests.vterm.util import DEFAULT, ST, TermTestBase
from urwid.display._raw_display_base import _detection as raw_detection


class TermResponsesTest(TermTestBase):
    def test_responses(self) -> None:
        """Answer each terminal query on the PTY."""
        for label, query, answer in (
            ("CPR reports the 1-based cursor position", r"\e[3;5H\e[6n", b"\x1b[3;5R"),
            (
                "CPR in origin mode counts the row from the top margin, as CUP does",
                r"\e[3;7r\e[?6h\e[2;4H\e[6n",
                b"\x1b[2;4R",
            ),
            ("DSR reports the terminal OK", r"\e[5n", b"\x1b[0n"),
            ("DECXCPR reports the cursor position on page 1", r"\e[3;5H\e[?6n", b"\x1b[?3;5;1R"),
            (
                "DECXCPR in origin mode counts the row from the top margin",
                r"\e[3;7r\e[?6h\e[2;4H\e[?6n",
                b"\x1b[?2;4;1R",
            ),
            (
                "the DEC DSR forms report the terminal OK, no printer, unlocked keys and the keyboard",
                r"\e[?5n\e[?15n\e[?25n\e[?26n",
                b"\x1b[?0n\x1b[?13n\x1b[?20n\x1b[?27;1;0;0n",
            ),
            ("the DEC DSR forms of the other reports are not answered", r"\e[?53n\e[15n\e[25n\e[26n", b""),
            (
                "DA reports a VT420 with selective erase, horizontal scrolling, ANSI colour and rectangular editing",
                r"\e[c",
                b"\x1b[?64;6;21;22;28c",
            ),
            (
                "DA reports a VT420 at a lower conformance level too, as in xterm",
                r'\e[62;1"p\e[c',
                b"\x1b[?64;6;21;22;28c",
            ),
            ("DA with a private marker is not answered", r"\e[?c", b""),
            ("DECID reports a VT420", r"\eZ", b"\x1b[?64;6;21;22;28c"),
            ("DECID after an unfinished ESC # reports a VT420", r"\e#\eZ", b"\x1b[?64;6;21;22;28c"),
            ("ESC # Z is no DECID and is not answered", r"\e#Z", b""),
            ("the kitty keyboard flags are answered before DA", r"\e[?u\e[c", b"\x1b[?0u\x1b[?64;6;21;22;28c"),
            ("Secondary DA reports a VT420", r"\e[>c\e[>0c", b"\x1b[>41;10;0c" * 2),
            ("Secondary DA with a parameter other than 0 is not answered", r"\e[>1c", b""),
            ("Tertiary DA reports unit ID zero", r"\e[=c\e[=0c", b"\x1bP!|00000000\x1b\\" * 2),
            ("Tertiary DA with a parameter other than 0 is not answered", r"\e[=1c", b""),
            (
                "Tertiary DA is answered at the VT420 level only, as in xterm",
                r'\e[63;1"p\e[=c\e[62;1"p\e[=c\e[61"p\e[=c\e[64;1"p\e[=c',
                b"\x1bP!|00000000\x1b\\",
            ),
            ("DECRQCRA counts a blank cell 0", r"\e[5;1;1;1;1;1*y", b"\x1bP5!~0000\x1b\\"),
            (
                "DECRQCRA adds bold, blink, reverse and underline to the character, not faint or colours",
                r"A\e[1mA\e[0;5mA\e[0;7mA\e[0;4mA\e[0;2;31mA\e[0m"
                + "".join(rf"\e[1;1;1;{col};1;{col}*y" for col in range(1, 7)),
                b"".join(b"\x1bP1!~%s\x1b\\" % code for code in (b"FFBF", b"FF3F", b"FF7F", b"FF9F", b"FFAF", b"FFBF")),
            ),
            ("DECRQCRA takes the low 7 bits of a character", "\xc3\xa9\\e[1;1;1;1;1;1*y", b"\x1bP1!~FF97\x1b\\"),
            ("DECRQCRA sums a rectangle, the whole page by default", r"AB\e[1;1*y", b"\x1bP1!~FF7D\x1b\\"),
            (
                "DECRQCRA counts rows from the top margin in origin mode",
                r"\e[3;7r\e[?6hA\e[1;1;1;1;1;1*y",
                b"\x1bP1!~FFBF\x1b\\",
            ),
            (
                "DECRQCRA without parameters is not answered, and an empty Pid is 65535, as in xterm",
                r"\e[*y\e[;*y\e[7*y",
                b"\x1bP65535!~0000\x1b\\\x1bP7!~0000\x1b\\",
            ),
            (
                "DECRQCRA is answered at the VT420 level only, as in xterm",
                "".join(rf'\e[{level}"p\e[1;1;1;1;1;1*y' for level in ("63;1", "62;1", "61", "64;1")),
                b"\x1bP1!~0000\x1b\\",
            ),
            (
                "DECFRA fills in the current attributes, and DECERA erases",
                r"\e[1m\e[88;1;1;2;3$x\e[0m\e[1;1;1;1;2;3*y\e[1;1;1;1$z\e[1;1;1;1;1;1*y\e[1;1;1;2;1;2*y",
                b"\x1bP1!~FAF0\x1b\\\x1bP1!~FFE0\x1b\\\x1bP1!~FF28\x1b\\",
            ),
            *(
                (
                    f"DECRQCRA counts a cell left by {label} as xterm does",
                    "\\ec" + data + "\\e[0m" + rf"\e[1;1;{row};{col};{row};{col}*y",
                    b"\x1bP1!~%s\x1b\\" % value,
                )
                for label, data, row, col, value in (
                    ("EL, never written", "ABCD\\e[1;2H\\e[1m\\e[K", 1, 2, b"0000"),
                    ("ED, never written", "ABCD\\e[1;2H\\e[1m\\e[J", 1, 2, b"0000"),
                    ("EL 1, a space without attributes", "ABCD\\e[1;2H\\e[1m\\e[1K", 1, 1, b"FFE0"),
                    ("ED 1, a space on the cursor row", "ABCD\\e[2;2H\\e[1m\\e[1J", 2, 2, b"FFE0"),
                    ("ED 1, never written above the cursor row", "ABCD\\e[2;2H\\e[1m\\e[1J", 1, 1, b"0000"),
                    ("ECH, a space without attributes", "ABCD\\e[1;2H\\e[1m\\e[2X", 1, 2, b"FFE0"),
                    ("ECH up to the last column, never written", "ABCD\\e[1;1H\\e[1m\\e[80X", 1, 1, b"0000"),
                    ("ICH, a space without attributes", "ABCD\\e[1;2H\\e[1m\\e[2@", 1, 2, b"FFE0"),
                    ("DECIC, a space without attributes", "ABCD\\e[1;2H\\e[1m\\e['}", 1, 2, b"FFE0"),
                    ("DCH, never written", "ABCD\\e[1;1H\\e[1m\\e[2P", 1, 80, b"0000"),
                    ("IL, never written", "ABCD\\e[1;1H\\e[1m\\e[L", 1, 1, b"0000"),
                    ("scrolling, never written", "ABCD\\e[1m\\e[24;1H\n", 24, 1, b"0000"),
                    ("DECERA, a space in the attributes", "ABCD\\e[1m\\e[1;2;1;2$z", 1, 2, b"FF60"),
                    ("a written space", " ", 1, 1, b"FFE0"),
                    ("a written bold space", "\\e[1m ", 1, 1, b"FF60"),
                    ("a tab, never written", "\\e[1m\tX", 1, 2, b"0000"),
                    ("DECALN, a plain E", "\\e[1m\\e#8", 1, 1, b"FFBB"),
                    ("a Latin-1 character, its low 7 bits", "\xc3\xa9", 1, 1, b"FF97"),
                    ("a no-break space", "\xc2\xa0", 1, 1, b"FFE5"),
                    ("U+00FF", "\xc3\xbf", 1, 1, b"0000"),
                    ("a character past Latin-1", "\xe2\x82\xac", 1, 1, b"FFE5"),
                    ("a DEC graphics character", "\\e(0q", 1, 1, b"FFE3"),
                    ("a DEC graphics blank", "\\e(0_", 1, 1, b"0000"),
                    ("a DEC graphics degree sign", "\\e(0f", 1, 1, b"FF50"),
                )
            ),
            (
                "DECRQCRA values a blank and a written space apart in one request",
                r"\e[2;1H \e[1;1;1;1;2;1*y",
                b"\x1bP1!~FFE0\x1b\\",
            ),
            *(
                (
                    f"DECRQCRA counts the cells as xterm does after {label}",
                    '\\ecA\\e[1"qBC\\e[0"qD'
                    + data
                    + "".join(rf"\e[1;1;{row};{col};{row};{col}*y" for col in range(1, 5)),
                    b"".join(b"\x1bP1!~%s\x1b\\" % value for value in values.encode().split()),
                )
                for label, data, row, values in (
                    ("DECSCA, which adds 0x04 to a protected character", "", 1, "FFBF FFBA FFB9 FFBC"),
                    ("DECSEL, which keeps protected characters", r"\e[1;1H\e[?K", 1, "FFE0 FFBA FFB9 0000"),
                    ("DECSEL 1", r"\e[1;3H\e[?1K", 1, "FFE0 FFBA FFB9 FFBC"),
                    ("DECSEL 2", r"\e[?2K", 1, "FFE0 FFBA FFB9 0000"),
                    ("DECSED 0", r"\e[1;1H\e[?J", 1, "FFE0 FFBA FFB9 0000"),
                    ("DECSED 2", r"\e[?2J", 1, "FFE0 FFBA FFB9 0000"),
                    ("EL, which erases protected characters", r"\e[1;1H\e[K", 1, "0000 0000 0000 0000"),
                    ("ECH, which erases protected characters", r"\e[1;1H\e[4X", 1, "FFE0 FFE0 FFE0 FFE0"),
                    ("DECERA, which erases protected characters", r"\e[1;1;1;4$z", 1, "FFE0 FFE0 FFE0 FFE0"),
                    ("DECERA while DECSCA protects", r'\e[1"q\e[1;1;1;4$z\e[0"q\e[?2K', 1, "FFDC FFDC FFDC FFDC"),
                    ("DECFRA while DECSCA protects", r'\e[1"q\e[88;1;1;1;4$x\e[0"q\e[?2K', 1, "FFA4 FFA4 FFA4 FFA4"),
                    ("EL while DECSCA protects", r'\e[1"q\e[1;1H\e[K\e[0"q\e[?2K', 1, "0000 0000 0000 0000"),
                    (
                        "DECCRA, which copies the protection",
                        r"\e[1;1;1;4;1;2;1$v\e[2;1H\e[?2K",
                        2,
                        "FFE0 FFBA FFB9 0000",
                    ),
                    ("overwriting a protected character", r"\e[1;2HX\e[?2K", 1, "FFE0 FFE0 FFB9 0000"),
                    ("DECSERA on a cell never written", r"\e[2;1;2;1${", 2, "FFE0 0000 0000 0000"),
                    ("RIS", r"\ecABCD\e[?2K", 1, "0000 0000 0000 0000"),
                    ("SPA, which adds 0x04 too, and ED", r"\ecX\eVAB\eWC\e[1;1H\e[J", 1, "FFE0 FFBB FFBA 0000"),
                    ("SPA and ECH", r"\ecX\eVAB\eWC\e[1;1H\e[4X", 1, "FFE0 FFBB FFBA FFE0"),
                )
            ),
            *(
                (f"DECRQSS reports DECSCA {label}", rf'\ec{data}\eP$q"q{ST}', b'\x1bP1$r%s"q\x1b\\' % value)
                for label, data, value in (
                    ("off at startup", "", b"0"),
                    ("set", r'\e[1"q', b"1"),
                    ("reset by 2", r'\e[1"q\e[2"q', b"0"),
                    ("reset by no parameter", r'\e[1"q\e["q', b"0"),
                    ("set, ignoring a value past 2", r'\e[1"q\e[5"q', b"1"),
                    ("set, ignoring SGR 0", r'\e[1"q\e[0m', b"1"),
                    ("set, as DECRC restores it", r'\e[1"q\e7\e[0"q\e8', b"1"),
                    ("set, as SCORC restores it", r'\e[1"q\e[s\e[0"q\e[u', b"1"),
                    ("off while SPA protects", r"\eV", b"0"),
                    ("set by DECSCA after SPA", r'\eV\e[1"q', b"1"),
                    ("off, as EPA ends DECSCA", r'\e[1"q\eW', b"0"),
                    ("off after DECSTR", r'\e[1"q\e[!p', b"0"),
                    ("off after RIS", r'\e[1"q\ec', b"0"),
                )
            ),
            *(
                (
                    f"DECRQCRA counts the cells as xterm does after {label}",
                    "\\ec"
                    + data
                    + "".join(
                        rf"\e[1;1;{row};{col};{row};{col}*y" for row in range(1, rows + 1) for col in range(1, 5)
                    ),
                    b"".join(b"\x1bP1!~%s\x1b\\" % value for value in values.encode().split()),
                )
                for label, data, rows, values in (
                    ("DECCARA setting bold", r"ABCD\e[1;2;1;3;1$r", 1, "FFBF FF3E FF3D FFBC"),
                    (
                        "DECCARA setting underline, blink and reverse video",
                        r"ABCD\e[1;1;1;1;4$r\e[1;2;1;2;5$r\e[1;3;1;3;7$r",
                        1,
                        "FFAF FF7E FF9D FFBC",
                    ),
                    ("DECCARA 0", r"\e[1;4;5;7mABCD\e[0m\e[1;1;1;4;0$r", 1, "FFBF FFBE FFBD FFBC"),
                    ("DECCARA without attributes", r"\e[1;4;5;7mABCD\e[0m\e[1;1;1;4$r", 1, "FECF FECE FECD FECC"),
                    (
                        "DECCARA resetting each attribute",
                        r"\e[1;4;5;7mABCD\e[0m\e[1;1;1;1;22$r\e[1;2;1;2;24$r\e[1;3;1;3;25$r\e[1;4;1;4;27$r",
                        1,
                        "FF4F FEDE FF0D FEEC",
                    ),
                    ("DECCARA in order", r"ABCD\e[1;1;1;1;1;22$r\e[1;2;1;2;22;1$r", 1, "FFBF FF3E FFBD FFBC"),
                    ("DECCARA ignoring another parameter", r"A\e[1;1;1;1;1;99$r", 1, "FF3F 0000 0000 0000"),
                    ("DECCARA keeping the protection", r'\e[1"qA\e[0"q\e[1;1;1;1;1$r', 1, "FF3B 0000 0000 0000"),
                    (
                        "DECCARA in origin mode",
                        "ABCD\nEFGH" + r"\e[2;5r\e[?6h\e[1;1;1;1;1$r\e[?6l\e[r",
                        2,
                        "FFBF FFBE FFBD FFBC FF3B FFBA FFB9 FFB8",
                    ),
                    ("DECRARA", r"ABCD\e[1;1;1;2;7$r\e[1;2;1;3;7$t", 1, "FF9F FFBE FF9D FFBC"),
                    ("DECRARA 0", r"\e[1mA\e[0mB\e[1;1;1;2;0$t", 1, "FF4F FECE 0000 0000"),
                    ("DECRARA without attributes", r"\e[1mA\e[0mB\e[1;1;1;2$t", 1, "FF3F FFBE 0000 0000"),
                    ("DECRARA ignoring 22", r"\e[1mA\e[0m\e[1;1;1;1;22$t", 1, "FF3F 0000 0000 0000"),
                    ("DECRARA reversing twice", r"A\e[1;1;1;1;1;1$t", 1, "FFBF 0000 0000 0000"),
                    (
                        "DECCARA in a stream, the default",
                        "ABCD\nEFGH\nIJKL" + r"\e[1;2;3;3;1$r",
                        3,
                        "FFBF FF3E FF3D FF3C FF3B FF3A FF39 FF38 FF37 FF36 FF35 FFB4",
                    ),
                    (
                        "DECCARA in a rectangle after DECSACE 2",
                        "ABCD\nEFGH\nIJKL" + r"\e[2*x\e[1;2;3;3;1$r",
                        3,
                        "FFBF FF3E FF3D FFBC FFBB FF3A FF39 FFB8 FFB7 FF36 FF35 FFB4",
                    ),
                    (
                        "DECCARA in a stream after DECSACE 3",
                        "ABCD\nEFGH" + r"\e[3*x\e[1;2;2;3;1$r",
                        2,
                        "FFBF FF3E FF3D FF3C FF3B FF3A FF39 FFB8",
                    ),
                    (
                        "DECCARA in a stream, skipping cells never written",
                        r"AB\e[1;1;1;4;1$r",
                        1,
                        "FF3F FF3E 0000 0000",
                    ),
                    ("DECCARA in a rectangle, writing spaces", r"AB\e[2*x\e[1;1;1;4;1$r", 1, "FF3F FF3E FF60 FF60"),
                    ("DECRARA in a rectangle", r"AB\e[2*x\e[1;1;1;4;7$t", 1, "FF9F FF9E FFC0 FFC0"),
                    ("DECCARA 0 in a rectangle", r"\e[2*x\e[1;1;1;1;0$r", 1, "FFE0 0000 0000 0000"),
                    ("DECCARA without attributes in a rectangle", r"\e[2*x\e[1;1;1;1$r", 1, "FFE0 0000 0000 0000"),
                    (
                        "DECERA after DECSACE 1, still on a rectangle",
                        "ABCD\nEFGH" + r"\e[1*x\e[1;2;2;3$z",
                        2,
                        "FFBF FFE0 FFE0 FFBC FFBB FFE0 FFE0 FFB8",
                    ),
                )
            ),
            (
                "DECRQSS reports any DECSACE, and no parameter as 0",
                rf"\eP$q*x{ST}\e[2*x\eP$q*x{ST}\e[3*x\eP$q*x{ST}\e[*x\eP$q*x{ST}",
                b"".join(b"\x1bP1$r%s*x\x1b\\" % value for value in (b"0", b"2", b"3", b"0")),
            ),
            (
                "DECSTR keeps DECSACE, and RIS resets it",
                rf"\e[2*x\e[!p\eP$q*x{ST}\ec\eP$q*x{ST}",
                b"\x1bP1$r2*x\x1b\\\x1bP1$r0*x\x1b\\",
            ),
            (
                "DECCIR reports DECSCA, and DECRSPS restores it",
                rf'\e[1"q\e[1$w\e[0"q\eP1$t1;1;1;@;A;@;0;2;@;BBBB{ST}\eP$q"q{ST}',
                b'\x1bP1$u1;1;1;@;A;@;0;2;@;B0BB\x1b\\\x1bP1$r1"q\x1b\\',
            ),
            (
                "DECRSPS keeps the protection SPA started, which DECCIR does not report",
                rf'\eV\eP1$t1;1;1;@;@;@;0;2;@;B0BB{ST}\e[5"q\eP$q"q{ST}',
                b'\x1bP1$r1"q\x1b\\',
            ),
            (
                "DECCIR does not report SPA",
                r"\eV\e[1$w",
                b"\x1bP1$u1;1;1;@;@;@;0;2;@;B0BB\x1b\\",
            ),
            *(
                (
                    f"DECCIR reports no pending wrap after {label}, as xterm does",
                    "A" * 80 + data + r"\e[1$w",
                    b"\x1bP1$u1;%d;1;@;@;@;0;2;@;B0BB\x1b\\" % column,
                )
                for label, data, column in (
                    ("CR", "\r", 1),
                    ("BS", "\b", 79),
                    ("DECSTBM", r"\e[1;3r", 1),
                    ("DECOM reset", r"\e[?6l", 1),
                    ("ED", r"\e[2J", 80),
                    ("EL", r"\e[K", 80),
                    ("ECH", r"\e[X", 80),
                    ("the alternate screen is shown", r"\e[?1049h", 80),
                )
            ),
            ("DECRQDE reports the screen", r'\e["v', b'\x1b[24;80;1;1;1"w'),
            (
                "DECRQM reports DECLRMM set and reset, and DECKBUM permanently reset",
                r"\e[?69$p\e[?69h\e[?69$p\e[?68$p",
                b"\x1b[?69;2$y\x1b[?69;1$y\x1b[?68;4$y",
            ),
            (
                "DECRQSS reports the full-width margins and the lines per screen",
                rf"\eP$qs{ST}\eP$q*|{ST}",
                b"\x1bP1$r1;80s\x1b\\\x1bP1$r24*|\x1b\\",
            ),
            ("DECFRA ignores a control character", r"\e[10;1;1;1;1$x\e[1;1;1;1;1;1*y", b"\x1bP1!~0000\x1b\\"),
            (
                "DECCRA copies a rectangle and leaves the source",
                r"AB\e[1;1;1;2;1;3;5;1$v\e[1;1;3;5;3;6*y\e[1;1;1;1;1;2*y",
                b"\x1bP1!~FF7D\x1b\\" * 2,
            ),
            ("DECRQSS reports the lines per page", rf"\eP$qt{ST}", b"\x1bP1$r24t\x1b\\"),
            (
                "DECRQSS reports the cursor style DECSCUSR set, 0 being 1, a style past 6 ignored",
                rf"\eP$q q{ST}\e[0 q\eP$q q{ST}\e[5 q\e[7 q\eP$q q{ST}",
                b"\x1bP1$r2 q\x1b\\\x1bP1$r1 q\x1b\\\x1bP1$r5 q\x1b\\",
            ),
            (
                "DECSTR and RIS restore the steady block cursor",
                rf"\e[5 q\e[!p\eP$q q{ST}\e[5 q\ec\eP$q q{ST}",
                b"\x1bP1$r2 q\x1b\\" * 2,
            ),
            ("DECRQM reports a mode reset", r"\e[?2048$p", b"\x1b[?2048;2$y"),
            ("DECRQM reports a mode set", r"\e[?2004h\e[?2004$p", b"\x1b[?2004;1$y"),
            (
                "DECRQM reports the mouse tracking mode set",
                r"\e[?1002h\e[?1002$p\e[?1000$p",
                b"\x1b[?1002;1$y\x1b[?1000;2$y",
            ),
            ("DECRQM reports a mode with no state as unknown", r"\e[?30$p\e[?9999$p", b"\x1b[?30;0$y\x1b[?9999;0$y"),
            *(
                (
                    f"DECRQM reports ANSI mode {mode} permanently reset, as xterm does",
                    rf"\e[{mode}$p",
                    b"\x1b[%d;4$y" % mode,
                )
                for mode in (1, 5, 7, 10, 11, 13, 14, 15, 16, 17, 18, 19)
            ),
            *(
                (f"DECRQM reports DEC mode {mode} permanently reset", rf"\e[?{mode}$p", b"\x1b[?%d;4$y" % mode)
                for mode in (4, 8, 18, 19, 42)
            ),
            ("DECRQM reports DECCOLM reset, as xterm does without 132 columns", r"\e[?3h\e[?3$p", b"\x1b[?3;2$y"),
            (
                "DECRQM reports ANSI mode (DECANM) permanently set, as VT52 mode is not implemented",
                r"\e[?2l\e[?2$p",
                b"\x1b[?2;3$y",
            ),
            ("DECRQUPSS reports ISO Latin-1", r"\e[&u", b"\x1bP1!uA\x1b\\"),
            (
                "DECRQUPSS is answered from the VT300 level on",
                r'\e[61"p\e[&u\e[62;1"p\e[&u\e[63;1"p\e[&u',
                b"\x1bP1!uA\x1b\\",
            ),
            (
                "DECRQDE is answered from the VT300 level on",
                r'\e[61"p\e["v\e[62;1"p\e["v\e[63;1"p\e["v',
                b'\x1b[24;80;1;1;1"w',
            ),
            ("DECRQM is not answered without a mode", r"\e[?$p\e[?1;2$p", b""),
            ("other sequences ending in p are not answered", r'\e[5p\e[!p\e[61;1"p', b""),
            (
                "DECRQM reports the ANSI modes",
                r"\e[4h\e[20h\e[4$p\e[20$p\e[3$p\e[2$p\e[12$p\e[99$p",
                b"\x1b[4;1$y\x1b[20;1$y\x1b[3;2$y\x1b[2;4$y\x1b[12;3$y\x1b[99;0$y",
            ),
            ("DECRQM for an ANSI mode is not answered without a mode", r"\e[$p\e[4;20$p", b""),
            (
                "DECRQM reports the keypad and backarrow modes",
                r"\e[?66$p\e=\e[?66$p\e>\e[?66$p\e[?66h\e[?66$p\e[?67$p\e[?67h\e[?67$p",
                b"\x1b[?66;2$y\x1b[?66;1$y\x1b[?66;2$y\x1b[?66;1$y\x1b[?67;2$y\x1b[?67;1$y",
            ),
            (
                "RIS resets the keypad and backarrow modes",
                r"\e[?66h\e[?67h\ec\e[?66$p\e[?67$p",
                b"\x1b[?66;2$y\x1b[?67;2$y",
            ),
            ("DECRQSS reports the default SGR", rf"\eP$qm{ST}", b"\x1bP1$r0m\x1b\\"),
            (
                "DECRQSS reports the SGR set, bold making the colour bright",
                rf"\e[1;2;3;4;5;7;9;53;31;44m\eP$qm{ST}",
                b"\x1bP1$r0;1;2;3;4;5;7;9;53;91;44m\x1b\\",
            ),
            (
                "DECRQSS reports SGR 91 after bold ends, and the colour bold brightened as set",
                rf"\e[91;1m\e[22m\eP$qm{ST}\e[31;1m\e[22m\eP$qm{ST}",
                b"\x1bP1$r0;91m\x1b\\\x1bP1$r0;31m\x1b\\",
            ),
            (
                "DECRQSS after a hyperlink and the end of bold reports SGR 91, and the colour bold brightened as set",
                rf"\e[91;1m\e]8;;http://x{ST}\e[22m\eP$qm{ST}\e[0;31;1m\e]8;;http://x{ST}\e[22m\eP$qm{ST}",
                b"\x1bP1$r0;91m\x1b\\\x1bP1$r0;31m\x1b\\",
            ),
            (
                "DECRQSS reports a 256-colour SGR",
                rf"\e[38;5;100;48;5;7m\eP$qm{ST}",
                b"\x1bP1$r0;38;5;100;48;5;7m\x1b\\",
            ),
            (
                "DECRQSS reports a basic colour beside a 256-colour one as set",
                rf"\e[31;48;5;146m\eP$qm{ST}",
                b"\x1bP1$r0;31;48;5;146m\x1b\\",
            ),
            ("DECRQSS reports a true-colour SGR", rf"\e[48;2;1;2;3m\eP$qm{ST}", b"\x1bP1$r0;48;2;1;2;3m\x1b\\"),
            ("DECRQSS leaves the hyperlink out of SGR", rf"\e]8;;http://x{ST}\eP$qm{ST}", b"\x1bP1$r0m\x1b\\"),
            ("DECRQSS reports the scrolling region", rf"\e[2;5r\eP$qr{ST}", b"\x1bP1$r2;5r\x1b\\"),
            ("DECRQSS reports the whole screen as the region", rf"\eP$qr{ST}", b"\x1bP1$r1;24r\x1b\\"),
            ("DECRQSS reports the conformance level", rf'\eP$q"p{ST}', b'\x1bP1$r64;1"p\x1b\\'),
            ("DECRQSS reports the columns per page", rf"\eP$q$|{ST}", b"\x1bP1$r80$|\x1b\\"),
            (
                "DECSCL sets the level DECRQSS reports, and ignores another level",
                rf'\e[62;1"p\eP$q"p{ST}\e[65"p\e[60"p\eP$q"p{ST}\e[64"p\eP$q"p{ST}',
                b'\x1bP1$r62;1"p\x1b\\\x1bP1$r62;1"p\x1b\\\x1bP1$r64;1"p\x1b\\',
            ),
            (
                "at the VT100 level DECRQPSR is not answered, DECRQM for a private mode and DECRQSS still are,"
                " as in xterm",
                rf'\e[61"p\eP$qm{ST}\e[1$w\e[2$w\e[?66$p',
                b"\x1bP1$r0m\x1b\\\x1b[?66;2$y",
            ),
            (
                "at the VT200 level DECRQM for an ANSI mode, DECRQPSR and the page of DECXCPR are not answered,"
                " as in xterm",
                r'\e[62;1"p\e[4$p\e[1$w\e[?6n\e[63;1"p\e[4$p\e[?6n\e[2$w',
                b"\x1b[?1;1R\x1b[4;2$y\x1b[?1;1;1R\x1bP2$u1/9/17/25/33/41/49/57/65/73\x1b\\",
            ),
            (
                "at the VT100 level DECRQSS does not answer the conformance level, as in xterm",
                rf'\e[61"p\eP$q"p{ST}\eP$qr{ST}',
                b"\x1bP1$r1;24r\x1b\\",
            ),
            (
                "DECRSPS is applied from the VT300 level on, as in xterm",
                rf'\e[61"p\e[2;2H\eP1$t5;5;1;@;@;@;0;2;@;BBBB{ST}\e[6n'
                rf'\e[62;1"p\e[2;2H\eP1$t5;5;1;@;@;@;0;2;@;BBBB{ST}\e[6n'
                rf'\e[63;1"p\e[2;2H\eP1$t5;5;1;@;@;@;0;2;@;BBBB{ST}\e[6n',
                b"\x1b[2;2R\x1b[2;2R\x1b[5;5R",
            ),
            ("DECSCL performs a soft reset", r'\e[?25l\e[63;1"p\e[?25$p', b"\x1b[?25;1$y"),
            (
                "DECRSPS keeps faint and the colours, which DECCIR does not carry",
                rf"\e[2;31m\eP1$t1;1;1;A;@;@;0;2;@;B0BB{ST}\eP$qm{ST}",
                b"\x1bP1$r0;1;2;91m\x1b\\",
            ),
            (
                "DECCIR reports the screen row in origin mode, and DECRSPS restores it",
                rf"\e[3;7r\e[?6h\e[1$w\eP1$t4;1;1;@;@;A;0;2;@;B0BB{ST}\e[1$w",
                b"\x1bP1$u3;1;1;@;@;A;0;2;@;B0BB\x1b\\\x1bP1$u4;1;1;@;@;A;0;2;@;B0BB\x1b\\",
            ),
            ("RIS keeps the level DECSCL selected, as in xterm", rf'\e[62;1"p\ec\eP$q"p{ST}', b'\x1bP1$r62;1"p\x1b\\'),
            (
                "DECSTR keeps the level DECSCL selected, as in xterm",
                rf'\e[62;1"p\e[!p\eP$q"p{ST}',
                b'\x1bP1$r62;1"p\x1b\\',
            ),
            (
                "DECCIR reports the cursor and the startup state",
                r"\e[3;5H\e[1$w",
                b"\x1bP1$u3;5;1;@;@;@;0;2;@;B0BB\x1b\\",
            ),
            (
                "DECCIR reports bold, underline, blink and reverse, not faint, italics or strikethrough",
                r"\e[1;4;5;7m\e[1$w\e[0;2;3;9m\e[1$w",
                b"\x1bP1$u1;1;1;O;@;@;0;2;@;B0BB\x1b\\\x1bP1$u1;1;1;@;@;@;0;2;@;B0BB\x1b\\",
            ),
            (
                "DECCIR reports origin mode and a pending autowrap",
                r"\e[?6h\e[1$w\e[?6l\e[1;80Hx\e[1$w",
                b"\x1bP1$u1;1;1;@;@;A;0;2;@;B0BB\x1b\\\x1bP1$u1;80;1;@;@;H;0;2;@;B0BB\x1b\\",
            ),
            (
                "DECCIR reports a pending single shift and the shifts into GL and GR",
                "\\eN\\e[1$w\\eO\\e[1$wy\x0e\\e|\\e[1$w",
                (
                    b"\x1bP1$u1;1;1;@;@;B;0;2;@;B0BB\x1b\\"
                    b"\x1bP1$u1;1;1;@;@;D;0;2;@;B0BB\x1b\\"
                    b"\x1bP1$u1;2;1;@;@;@;1;3;@;B0BB\x1b\\"
                ),
            ),
            (
                "DECCIR reports the designations, 96-character sets marked",
                r"\e(0\e)B\e*<\e[1$w\e-A\e.A\e/A\e[1$w",
                b"\x1bP1$u1;1;1;@;@;@;0;2;@;0B<B\x1b\\\x1bP1$u1;1;1;@;@;@;0;2;N;0AAA\x1b\\",
            ),
            (
                "DECTABSR reports the tab stops",
                r"\e[2$w\e[3g\e[1;3H\eH\e[1;10H\eH\e[2$w",
                b"\x1bP2$u1/9/17/25/33/41/49/57/65/73\x1b\\\x1bP2$u3/10\x1b\\",
            ),
            ("DECRQPSR for another report is not answered", r"\e[0$w\e[3$w\e[$w", b""),
            (
                "DECRSPS restores the tab stops, dropping one past the edge, and an empty list clears them",
                rf"\eP2$t5/9/81/33{ST}\e[2$w\eP2$t{ST}\e[2$w\eP2$t3{ST}\eP2$t5/x{ST}\e[2$w",
                b"\x1bP2$u5/9/33\x1b\\\x1bP2$u\x1b\\\x1bP2$u3\x1b\\",
            ),
            (
                "DECRSPS restores the cursor information DECCIR reported",
                rf"\eP1$t2;7;1;A;@;C;1;3;D;0BAB{ST}\e[1$w\e[6n",
                b"\x1bP1$u2;7;1;A;@;C;1;3;D;0BAB\x1b\\\x1b[2;7R",
            ),
            (
                "DECRSPS sets origin mode before the cursor, and ends a single shift the report has none of",
                rf"\e[3;5r\e[?6h\eN\eP1$t1;1;1;@;@;@;0;2;@;BBBB{ST}\e[1$w",
                b"\x1bP1$u1;1;1;@;@;@;0;2;@;BBBB\x1b\\",
            ),
            (
                "DECCIR reports a final byte it cannot carry as the default set",
                "\\e(\xc3\xa9\\e);\\e-\xc3\xa9\\e[1$w",
                b"\x1bP1$u1;1;1;@;@;@;0;2;B;BBBB\x1b\\",
            ),
            (
                "DECRSPS ignores a malformed DECCIR whole",
                rf"\e[2;2H\eP1$t5;5;1;A;@;@;0;2;@;0B{ST}\eP1$tzz{ST}\e[6n",
                b"\x1b[2;2R",
            ),
            (
                "DECRQSS reports the underline style and color with sub-parameters",
                rf"\e[0;4:3;58:5:196m\eP$qm{ST}\e[0;21;58:2:1:2:3m\eP$qm{ST}",
                b"\x1bP1$r0;4:3;58:5:196m\x1b\\\x1bP1$r0;4:2;58:2::1:2:3m\x1b\\",
            ),
            (
                "DECRQSS answers a setting not reported as invalid",
                rf"\eP$q$}}{ST}\eP$qmm{ST}\eP$q{ST}",
                b"\x1bP0$r\x1b\\" * 3,
            ),
            ("DECRQSS ignores BEL and ends only at ST", f"\\eP$q\x07m{ST}", b"\x1bP1$r0m\x1b\\"),
            ("a DCS that is no DECRQSS is not answered", rf"\eP1$qm{ST}\ePzz{ST}", b""),
            ("an over-long DECRQSS is not answered", r"\eP$q" + "m" * 4096 + rf"{ST}", b""),
            ("DECRQSS aborted by CAN is not answered", f"\\eP$qm\x18{ST}", b""),
            ("mode 2048 reports the size on each set", r"\e[?2048h\e[?2048h", b"\x1b[48;24;80;0;0t" * 2),
            ("mode 2048 is reset by RIS", r"\e[?2048h\ec\e[?2048$p", b"\x1b[48;24;80;0;0t\x1b[?2048;2$y"),
            (
                "XTVERSION names urwid and its version",
                r"\e[>q\e[>0q",
                f"\x1bP>|urwid({urwid.__version__})\x1b\\".encode("ascii") * 2,
            ),
            ("XTVERSION with a parameter other than 0 is not answered", r"\e[>1q", b""),
            (
                "XTVERSION is answered at the VT100 level too, as in xterm",
                r'\e[61"p\e[>q',
                f"\x1bP>|urwid({urwid.__version__})\x1b\\".encode("ascii"),
            ),
            ("XTWINOPS 18 reports the text area in characters", r"\e[18t", b"\x1b[8;24;80t"),
            ("XTWINOPS 14 reports the text area in pixels as unknown", r"\e[14t\e[14;2t", b"\x1b[4;0;0t" * 2),
            ("the other XTWINOPS operations are not answered", r"\e[19t\e[22;0t\e[8;10;10t", b""),
            (
                "XTGETTCAP answers an unknown first name as invalid",
                rf"\eP+qzz;436f{ST}",
                b"\x1bP0+r\x1b\\",
            ),
            (
                "DECRQM reports the cursor blink and the urxvt mouse permanently reset, as they are never used",
                r"\e[?12h\e[?12$p\e[?1015h\e[?1015$p",
                b"\x1b[?12;4$y\x1b[?1015;4$y",
            ),
            (
                "DECRQM reports Meta and Alt sending ESC permanently set, as the keys are always sent that way",
                r"\e[?1036l\e[?1036$p\e[?1039l\e[?1039$p",
                b"\x1b[?1036;3$y\x1b[?1039;3$y",
            ),
            ("XTGETTCAP is answered at the VT100 level too, as in xterm", rf'\e[61"p\eP+qzz{ST}', b"\x1bP0+r\x1b\\"),
            (
                "mode 1007 is reported, and reset by RIS",
                r"\e[?1007h\e[?1007$p\ec\e[?1007$p",
                b"\x1b[?1007;1$y\x1b[?1007;2$y",
            ),
            (
                "mode 1004 is reported, and reset by RIS",
                r"\e[?1004h\e[?1004$p\ec\e[?1004$p",
                b"\x1b[?1004;1$y\x1b[?1004;2$y",
            ),
        ):
            with self.subTest(label):
                self.restart()
                self.write(query)
                self.read()
                self.assertEqual(bytes(self.pty.from_widget), answer)

    def test_xtgettcap_describes_24_bit_colors(self) -> None:
        """Answer the 256 colors of the palette and RGB, as the canvas takes any color and the screen converts it.

        As in xterm, the names known are answered in one reply, up to the first one that is not,
        and the reply ends with a semicolon only when it stopped at such a name.
        """
        for query, answer in (
            (rf"\eP+q436f;636F6C6F7273;524742;544E;436f{ST}", b"436f=323536;636F6C6F7273=323536;524742=38;"),
            (rf"\eP+q436f;524742{ST}", b"436f=323536;524742=38"),
            (rf"\eP+q436f;{ST}", b"436f=323536;"),
            (rf"\eP+q436f;zz{ST}", b"436f=323536;"),
        ):
            with self.subTest(query):
                self.restart()
                self.write(query)
                self.term.wait_and_feed()
                self.assertEqual(bytes(self.pty.from_widget), b"\x1bP1+r" + answer + b"\x1b\\")

    def test_raw_display_reads_the_answers_to_its_own_queries(self) -> None:
        """Decode what the widget answers to the queries a raw display sends as it starts, as replies and no keys."""
        queries = urwid.display.escape.REPORT_TERMINAL_VERSION + "".join(
            urwid.display.escape.request_capability(name) for name in raw_detection._QUERIED_CAPABILITIES
        )
        self.write(queries.replace("\x1b", r"\e") + r"\e[c")
        self.term.wait_and_feed()

        decoded, _consumed = urwid.display.escape.decode_input(list(bytes(self.pty.from_widget)), more_available=False)

        self.assertEqual([], [item for item in decoded if isinstance(item, str)])
        self.assertIn(("terminal capabilities", (("colors", "256"),)), decoded)
        self.assertIn(("terminal capabilities", (("RGB", "8"),)), decoded)

    def test_render_takes_the_default_colors_from_the_main_loop(self) -> None:
        """Take the default colors from the screen of the running main loop, unknown for a screen without them."""
        for screen, defaults in (
            (mock.Mock(terminal_default_colors=("rgb:0/0/0", "rgb:f/f/f")), ("rgb:0/0/0", "rgb:f/f/f")),
            (mock.Mock(spec=[]), (None, None)),
        ):
            with self.subTest(defaults=defaults):
                loop = mock.Mock(screen=screen)
                with mock.patch("urwid.event_loop.get_running_loop_or_none", return_value=loop):
                    self.term.render(self.termsize, focus=False)
                self.assertEqual(self.term.term.display_default_colors, defaults)

    def test_input_the_pty_does_not_take_is_sent_later_in_order(self) -> None:
        """Keep the replies and keys the pty does not take, without blocking, and send them in order as the child reads.

        The rest is written by an alarm on the event loop the pty is watched on.
        """
        replies = b"\x1b[1;1R" * 5
        self.pty.room = 10
        self.write("\\e[6n" * 5)
        self.term.wait_and_feed()
        self.assertEqual(bytes(self.pty.from_widget), replies[:10])
        self.term.keygrab = True
        self.assertIsNone(self.term.keypress(self.termsize, "a"))
        self.assertEqual(bytes(self.pty.from_widget), replies[:10])

        delay, retry = self.event_loop.alarm.call_args.args
        self.assertEqual(delay, urwid.vterm._session._UNSENT_RETRY_DELAY)
        self.pty.room = None
        retry()
        self.assertEqual(bytes(self.pty.from_widget), replies + b"a")
        self.assertEqual(self.event_loop.alarm.call_count, 2)
        # non-blocking for the whole session, so no write could wait
        self.assertTrue(self.pty.nonblocking)

    def test_report_is_sent_once_the_unsent_input_is(self) -> None:
        """Send a report when the pty takes the input kept before it, and drop it while that input is still kept."""
        for room, sent in ((6, b"\x1b[1;1R"), (None, b"\x1b[1;1R\x1b[O")):
            with self.subTest(room=room):
                self.restart()
                self.write("\\e[?1004h")
                self.read()
                self.pty.from_widget.clear()
                self.pty.room = 0
                self.write("\\e[6n")
                self.term.wait_and_feed()
                self.pty.room = room
                self.term.keypress(self.termsize, "focus out")
                self.assertEqual(bytes(self.pty.from_widget), sent)

    def test_terminate_removes_the_retry_alarm(self) -> None:
        """Remove the alarm that writes the unsent input again when the terminal is terminated."""
        self.pty.room = 0
        self.write("\\e[6n")
        self.term.wait_and_feed()
        handle = self.event_loop.alarm.return_value
        self.term.terminate()
        self.event_loop.remove_alarm.assert_called_with(handle)

    def test_unsent_input_is_limited(self) -> None:
        """Drop input that would make the kept input longer than its limit, and send what was kept."""
        self.pty.room = 0
        with mock.patch("urwid.vterm._session._UNSENT_INPUT_LIMIT", 20):
            self.write("\\e[6n" * 3)
            self.term.wait_and_feed()
            self.term.keygrab = True
            self.term.keypress(self.termsize, "a")
            self.term.keypress(self.termsize, "b")
            self.term.keypress(self.termsize, "c")
        self.pty.room = None
        self.term.render(self.termsize)
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[1;1R" * 3 + b"ab")

    def test_in_band_resize_reports_each_new_size(self) -> None:
        """Send the child a report after its new size is set, while mode 2048 is set and the pty takes input."""
        for mode, child_reads, answer in (
            (r"\e[?2048h", True, b"\x1b[48;30;100;0;0t"),
            (r"\e[?2048h\e[?2048l", True, b""),
            (r"\e[?2048h", False, b""),
        ):
            with self.subTest(mode=mode, child_reads=child_reads):
                self.restart()
                self.write(mode)
                self.read()
                self.pty.from_widget.clear()
                self.pty.child_reads = child_reads
                order: list[str] = []
                ioctl = mock.Mock(side_effect=lambda *_args, order=order: order.append("size") or 0)
                write = urwid.vterm._pty.os.write

                def taken(*args: typing.Any, order: list[str] = order, write: typing.Any = write) -> int:
                    # a write the pty refuses sends nothing, so only a taken one counts
                    count = write(*args)
                    order.append("report")
                    return count

                with (
                    mock.patch("urwid.vterm._pty.fcntl.ioctl", ioctl),
                    mock.patch("urwid.vterm._pty.os.write", side_effect=taken),
                ):
                    self.resize(100, 30)

                self.assertEqual(bytes(self.pty.from_widget), answer)
                self.assertEqual(["size", "report"] if answer else ["size"], order)

    def test_save_restore_cursor_esc_keeps_attributes(self) -> None:
        """Restore the attributes saved by DECSC, SCOSC or mode 1048 together with the cursor position."""
        red = urwid.AttrSpec("dark red", "default")
        for save, restore in ((r"\e7", r"\e8"), (r"\e[s", r"\e[u"), (r"\e[?1048h", r"\e[?1048l")):
            with self.subTest(save=save):
                self.restart()
                self.write(rf"\e[31mab{save}\e[0m\e[2;1Hcd{restore}e")
                self.expect(
                    [
                        [(red, None, b"a"), (red, None, b"b"), (red, None, b"e")],
                        [(DEFAULT, None, b"c"), (DEFAULT, None, b"d")],
                    ],
                    raw=True,
                )

    def test_save_restore_cursor_keeps_origin_mode_and_pending_wrap(self) -> None:
        """Restore origin mode and a pending autowrap with the cursor saved by DECSC or SCOSC, as xterm does."""
        for save, restore in ((r"\e7", r"\e8"), (r"\e[s", r"\e[u")):
            with self.subTest(save=save):
                self.restart(10, 8)
                # saved in origin mode inside the region rows 3 to 7, restored after origin mode was reset
                self.write(rf"\e[3;7r\e[?6h\e[2;2H{save}\e[?6l\e[1;1H{restore}\e[?6$p\e[6n")
                self.read()
                self.assertEqual(bytes(self.pty.from_widget), b"\x1b[?6;1$y\x1b[2;2R")
                self.restart(10, 8)
                # saved with the cursor waiting to wrap at the last column: the next character starts the next row
                self.write(rf"\e[1;10Hx{save}\e[3;3H{restore}y")
                self.expect([[*[(DEFAULT, None, b" ")] * 9, (DEFAULT, None, b"x")], [(DEFAULT, None, b"y")]], raw=True)

    def test_saved_origin_mode_is_kept_per_screen(self) -> None:
        """Keep origin mode saved by DECSC with the screen it was saved on, as the position is kept."""
        self.restart(10, 8)
        self.write(r"\e[3;7r\e[?6h\e[2;2H\e7\e[?6l\e[?47h\e8\e[?6$p\e[?47l\e8\e[?6$p\e[6n")
        self.read()
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[?6;2$y\x1b[?6;1$y\x1b[2;2R")

    def test_restore_cursor_without_a_saved_one_resets_it(self) -> None:
        """Move home and reset the attributes, the charsets and origin mode at DECRC or SCORC with nothing saved."""
        for restore in (r"\e8", r"\e[u"):
            with self.subTest(restore=restore):
                self.restart(10, 8)
                self.write(f"\\e[3;7r\\e[5;5H\\e[1;31m\x0e\\e[?6h{restore}q\\e[?6$p")
                self.expect([[(DEFAULT, None, b"q")]], raw=True)
                self.assertEqual(bytes(self.pty.from_widget), b"\x1b[?6;2$y")


if __name__ == "__main__":
    unittest.main()
