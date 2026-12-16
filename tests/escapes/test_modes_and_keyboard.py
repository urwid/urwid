"""Tests covering escape sequences processing."""

from __future__ import annotations

import itertools
import unittest

from tests.escapes.util import decode_by_key
from urwid import util
from urwid.display import escape


class OutputSequenceTest(unittest.TestCase):
    def test_set_cursor_position(self):
        self.assertEqual(f"{escape.ESC}[6;11H", escape.set_cursor_position(10, 5))
        self.assertRaises(TypeError, escape.set_cursor_position, "10", 5)
        self.assertRaises(TypeError, escape.set_cursor_position, 10, "5")

    def test_move_cursor_right(self):
        self.assertEqual("", escape.move_cursor_right(0))
        self.assertEqual(f"{escape.ESC}[3C", escape.move_cursor_right(3))

    def test_move_cursor_up(self):
        self.assertEqual("", escape.move_cursor_up(0))
        self.assertEqual(f"{escape.ESC}[3A", escape.move_cursor_up(3))

    def test_move_cursor_down(self):
        self.assertEqual("", escape.move_cursor_down(0))
        self.assertEqual(f"{escape.ESC}[3B", escape.move_cursor_down(3))


class PrivateModeTest(unittest.TestCase):
    def test_members_are_plain_strings(self):
        # str(member) has to render the bare mode number (not "PrivateMode.BRACKETED_PASTE"),
        # since query_private_mode() interpolates it directly into an escape sequence.
        self.assertEqual("1004", str(escape.PrivateMode.FOCUS_REPORTING))
        self.assertEqual("2004", str(escape.PrivateMode.BRACKETED_PASTE))
        self.assertEqual("2026", str(escape.PrivateMode.SYNCHRONIZED_OUTPUT))
        self.assertEqual("2027", str(escape.PrivateMode.GRAPHEME_CLUSTERING))


class QueryPrivateModeTest(unittest.TestCase):
    def test_query_private_mode(self):
        self.assertEqual(f"{escape.ESC}[?1004$p", escape.PrivateMode.FOCUS_REPORTING.query)
        self.assertEqual(f"{escape.ESC}[?2004$p", escape.PrivateMode.BRACKETED_PASTE.query)
        self.assertEqual(f"{escape.ESC}[?2026$p", escape.PrivateMode.SYNCHRONIZED_OUTPUT.query)


class ReadPrivateModeReportTest(unittest.TestCase):
    def test_recognized_reply(self):
        result = escape.input_trie.read_private_mode_report(list(b"[?2004;1$y"), False)
        self.assertEqual((("private mode report", "2004", 1), []), result)

    def test_unrecognized_reply(self):
        result = escape.input_trie.read_private_mode_report(list(b"[?2026;0$y"), False)
        self.assertEqual((("private mode report", "2026", 0), []), result)

    def test_trailing_bytes_are_left_unconsumed(self):
        result = escape.input_trie.read_private_mode_report(list(b"[?2026;1$yab"), False)
        self.assertEqual((("private mode report", "2026", 1), [ord("a"), ord("b")]), result)

    def test_not_a_private_mode_report_returns_none(self):
        self.assertIsNone(escape.input_trie.read_private_mode_report(list(b"[6;5R"), False))
        self.assertIsNone(escape.input_trie.read_private_mode_report([], False))

    def test_incomplete_reply_raises_more_input_required_when_more_available(self):
        for prefix in (b"[", b"[?", b"[?2004", b"[?2004;", b"[?2004;1", b"[?2004;1$"):
            with self.subTest(prefix=prefix), self.assertRaises(escape.MoreInputRequired):
                escape.input_trie.read_private_mode_report(list(prefix), True)

    def test_incomplete_reply_returns_none_when_no_more_available(self):
        for prefix in (b"[", b"[?", b"[?2004", b"[?2004;", b"[?2004;1", b"[?2004;1$"):
            with self.subTest(prefix=prefix):
                self.assertIsNone(escape.input_trie.read_private_mode_report(list(prefix), False))

    def test_parameters_longer_than_the_limit_are_not_a_report(self):
        """Stop waiting for more input once the parameters exceed the limit.

        A sequence with no terminator is then not buffered forever.
        """
        too_long = b"1" * (escape._CSI_PARAMETERS_MAX_LEN + 3)
        for codes in (b"[?" + too_long, b"[?1;" + too_long, b"[?1;" + too_long + b"$y"):
            with self.subTest(codes=codes):
                self.assertIsNone(escape.input_trie.read_private_mode_report(list(codes), True))
        longest = b"[?1;" + b"1" * (escape._CSI_PARAMETERS_MAX_LEN - 2) + b"$y"
        self.assertEqual("private mode report", escape.input_trie.read_private_mode_report(list(longest), False)[0][0])

    def test_recognized_through_process_keyqueue(self):
        codes = [27, *b"[?2004;1$y"]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertEqual([("private mode report", "2004", 1)], actual)
        self.assertEqual([], rest)

    def test_decrqm_recognized_values(self):
        for value in (1, 2, 3, 4):
            self.assertIn(value, escape.DECRQM_RECOGNIZED_VALUES)
        self.assertNotIn(0, escape.DECRQM_RECOGNIZED_VALUES)


class KeyReportTest(unittest.TestCase):
    """Key reports of the kitty keyboard protocol and xterm's modifyOtherKeys, and modifiers the trie has no entry for."""

    def test_reports_decode_to_key_names(self):
        for sequence, key in (
            # kitty keyboard protocol: CSI code[:shifted] ; modifiers u
            (b"[97;5u", "ctrl a"),
            (b"[105;5u", "ctrl i"),
            (b"[109;5u", "ctrl m"),
            (b"[47;5u", "ctrl /"),
            (b"[32;5u", "ctrl  "),
            (b"[32;6u", "ctrl  "),
            (b"[32;4u", "meta  "),
            (b"[97;3u", "meta a"),
            (b"[97:65;4u", "meta A"),
            (b"[97;6u", "ctrl A"),
            (b"[49:33;6u", "ctrl !"),
            (b"[49;6u", "shift ctrl 1"),
            (b"[97;9u", "super a"),
            (b"[97;17u", "hyper a"),
            (b"[97;33u", "meta a"),
            (b"[97;69u", "ctrl a"),
            (b"[13;5u", "ctrl enter"),
            (b"[13;2u", "shift enter"),
            (b"[9;5u", "ctrl tab"),
            (b"[9;6u", "shift ctrl tab"),
            (b"[127;3u", "meta backspace"),
            (b"[27u", "esc"),
            (b"[27;3u", "meta esc"),
            (b"[57376u", "f13"),
            (b"[57398;5u", "ctrl f35"),
            (b"[57399u", "0"),
            (b"[57414;5u", "ctrl enter"),
            (b"[57427u", "5"),
            (b"[57441u", "left shift"),
            (b"[57440u", "mute volume"),
            (b"[1078;5u", "ctrl ж"),
            (b"[1078;6u", "ctrl Ж"),
            # xterm modifyOtherKeys: CSI 27 ; modifiers ; code ~, where code is the character after shift
            (b"[27;5;13~", "ctrl enter"),
            (b"[27;6;9~", "shift ctrl tab"),
            (b"[27;5;97~", "ctrl a"),
            (b"[27;6;65~", "ctrl A"),
            (b"[27;6;33~", "ctrl !"),
            (b"[27;3;97~", "meta a"),
            (b"[27;5;32~", "ctrl  "),
            (b"[27;6;32~", "ctrl  "),
            (b"[27;4;32~", "meta  "),
            # legacy forms with super, hyper or a lock modifier, which the trie has no entry for
            (b"[1;9A", "super up"),
            (b"[1;129A", "up"),
            (b"[1;133D", "ctrl left"),
            (b"[3;133~", "ctrl delete"),
            (b"[15;9~", "super f5"),
            (b"[1;9P", "super f1"),
            # F3 shares CSI 1 ; modifiers R with a cursor position report from the first row
            (b"[1;9R", "super f3"),
            (b"[1;16R", "shift meta ctrl super f3"),
        ):
            with self.subTest(sequence=sequence):
                actual, rest = escape.process_keyqueue([27, *sequence, ord("x")], more_available=False)
                self.assertEqual([key], actual)
                self.assertEqual([ord("x")], rest)

    def test_sequences_that_name_no_key_are_not_key_reports(self):
        for sequence in (
            b"[0;5u",  # a text event without a key, only sent with the associated text enhancement
            b"[1114112;5u",  # past the last code point
            b"[1;5u",  # a C0 control code is never a key's code
            b"[97;0u",  # the modifiers parameter is one more than the bits, so it is never 0
            b"[;5u",
            b"[99;5~",
            b"[2;5A",
            b"[1;17R",  # a cursor position report from the first row: xterm sends F3 with modifiers up to super
            b"[1;257R",  # a cursor position report: the bits past the modifier flags count as well
            b"[2;9R",  # a cursor position report: F3 is CSI 1 ; modifiers R
            b"[27;5~",
            b"[27;5;~",
            b"[97;5:x",
        ):
            with self.subTest(sequence=sequence):
                self.assertIsNone(escape.input_trie.read_key_report(list(sequence), more_available=False))

    def test_truncated_report_waits_for_more_input(self):
        sequence = b"[27;6;65~"
        for length in range(1, len(sequence)):
            with self.subTest(length=length), self.assertRaises(escape.MoreInputRequired):
                escape.process_keyqueue([27, *sequence[:length]], more_available=True)

    def test_overlong_parameters_are_not_buffered(self):
        codes = [ord("["), *b"1" * 65]
        self.assertIsNone(escape.input_trie.read_key_report(codes, more_available=True))

    def test_csi_p_is_f1_only_with_the_kitty_keyboard_protocol(self):
        for keyboard_protocol, key in ((None, "delete"), ("modify other keys", "delete"), ("kitty", "f1")):
            with self.subTest(keyboard_protocol=keyboard_protocol):
                actual, rest = escape.process_keyqueue(
                    [27, *b"[P"], more_available=False, keyboard_protocol=keyboard_protocol
                )
                self.assertEqual([key], actual)
                self.assertEqual([], rest)

    def test_meta_prefixed_csi_p_keeps_the_kitty_keyboard_reading(self):
        actual, _rest = escape.process_keyqueue([27, 27, *b"[P"], more_available=False, keyboard_protocol="kitty")
        self.assertEqual(["meta f1"], actual)

    def test_csi_u_carries_the_shifted_character_with_modify_other_keys(self):
        """Xterm's formatOtherKeys sends modifyOtherKeys reports as CSI u, with the character typed with shift."""
        for keyboard_protocol, key in (
            (None, "shift ctrl !"),
            ("kitty", "shift ctrl !"),
            ("modify other keys", "ctrl !"),
        ):
            with self.subTest(keyboard_protocol=keyboard_protocol):
                actual, _rest = escape.process_keyqueue(
                    [27, *b"[33;6u"], more_available=False, keyboard_protocol=keyboard_protocol
                )
                self.assertEqual([key], actual)

    def test_shift_space_with_modify_other_keys_is_a_space(self):
        self.assertEqual(([" "], []), escape.process_keyqueue([27, *b"[27;2;32~"], more_available=False))

    def test_window_size_report_round_trip(self):
        """Decode the window size report urwid builds into the size it was built for."""
        report = list(escape.window_size_report(132, 43).encode())
        self.assertEqual(([("window size report", 132, 43)], len(report)), escape.decode_input(report, False))

    def test_csi_q_and_csi_s_are_f2_and_f4(self):
        for sequence, key in ((b"[Q", "f2"), (b"[S", "f4")):
            with self.subTest(sequence=sequence):
                self.assertEqual(([key], []), escape.process_keyqueue([27, *sequence], more_available=False))


class ReadKeyboardQueryReplyTest(unittest.TestCase):
    def test_replies_through_process_keyqueue(self):
        for sequence, report in (
            (b"[?5u", ("keyboard protocol report", 5)),
            (b"[?0u", ("keyboard protocol report", 0)),
            (b"[?62;22c", ("device attributes", (62, 22))),
            (b"[?6c", ("device attributes", (6,))),
            # kitty ends the parameters with ";", and ECMA-48 allows an empty one anywhere
            (b"[?62;52;c", ("device attributes", (62, 52))),
            (b"[?62;;22c", ("device attributes", (62, 22))),
            (b"[?;62c", ("device attributes", (62,))),
            (b"[>4;2m", ("modify keys report", 4, 2)),
            (b"[>4m", ("modify keys report", 4, None)),
            (b"[48;24;80;0;0t", ("window size report", 80, 24)),
            (b"[48;30;100;600;1000t", ("window size report", 100, 30)),
            # the pixel size is optional, may exceed 16 bits, and sub-parameters are ignored
            (b"[48;24;80t", ("window size report", 80, 24)),
            (b"[48;24;80;;t", ("window size report", 80, 24)),
            (b"[48;24;80;1234567;7654321t", ("window size report", 80, 24)),
            (b"[48;24:1;80:2:3;0:4;0t", ("window size report", 80, 24)),
            (b"[48;65535;65535;0;0t", ("window size report", 65535, 65535)),
            # the text area in pixels, height first, as VTE 0.84 answers CSI 14 t
            (b"[4;408;640t", ("text area report", 640, 408)),
            # a size in pixels the terminal does not know, as urwid's Terminal answers
            (b"[4;0;0t", ("text area report", 0, 0)),
            (b"P>|XTerm(390)\x1b\\", ("terminal version", "XTerm(390)")),
            (b"P>|\x1b\\", ("terminal version", "")),
            (b"P1+r636f6c6f7273=323536\x1b\\", ("terminal capabilities", (("colors", "256"),))),
            # a boolean capability has no value, and a string one may hold an escape sequence
            (b"P1+r524742\x1b\\", ("terminal capabilities", (("RGB", ""),))),
            (b"P1+r536D756C78=1B5B343A257031256D\x1b\\", ("terminal capabilities", (("Smulx", "\x1b[4:%p1%m"),))),
            (b"P0+r536574756C63\x1b\\", ("terminal capabilities", (("Setulc", None),))),
            (b"P0+r\x1b\\", ("terminal capabilities", ())),
            # kitty 0.45 and Konsole 25.12 answer the query of desktop notifications
            (
                b"]99;i=urwid:p=?;a=focus:p=title,body\x1b\\",
                ("notification report", "i=urwid:p=?;a=focus:p=title,body"),
            ),
            (b"]99;i=urwid;p=?;p=title,body\x1b\\", ("notification report", "i=urwid;p=?;p=title,body")),
            # the Terminal widget ends each name it answers with ";"
            (b"P1+r524742;;\x1b\\", ("terminal capabilities", (("RGB", ""),))),
            # the default colors, ended by ST or by BEL
            (b"]10;rgb:0000/0000/0000\x1b\\", ("default color", 10, "rgb:0000/0000/0000")),
            (b"]11;rgb:ff/ff/ff\x07", ("default color", 11, "rgb:ff/ff/ff")),
            (b"]11;rgba:0000/0000/0000/dddd\x1b\\", ("default color", 11, "rgba:0000/0000/0000/dddd")),
            # the colour scheme, 1 dark and 2 light
            (b"[?997;1n", ("color scheme", "dark")),
            (b"[?997;2n", ("color scheme", "light")),
        ):
            with self.subTest(sequence=sequence):
                actual, rest = escape.process_keyqueue([27, *sequence, ord("x")], more_available=False)
                self.assertEqual([report], actual)
                self.assertEqual([ord("x")], rest)

    def test_malformed_replies_are_not_reports(self):
        for sequence in (
            b"[?u",
            b"[?1;2u",
            b"[?1:2u",
            b"[?;c",
            b"[?;u",
            b"[?62:1;c",
            b"[?997;3n",
            b"[?997n",
            b"[?996;1n",
            b"[?997;1:2n",
        ):
            with self.subTest(sequence=sequence):
                self.assertIsNone(escape.input_trie.read_private_report(list(sequence), more_available=False))
        for sequence in (b"[>m", b"[>;2m", b"[>4;2;1m", b"[>4:1m"):
            with self.subTest(sequence=sequence):
                self.assertIsNone(escape.input_trie.read_modify_keys_report(list(sequence), more_available=False))
        # a DCS reply needs ST, printable ASCII before it, a body no longer than 256, and a known introducer
        for sequence in (
            b"P>|XTerm(390)\x1b",
            b"P>|XTerm(390)\x1bx",
            b"P>|XTerm\x07(390)\x1b\\",
            b"P>|" + b"x" * 257 + b"\x1b\\",
            b"P2+r524742\x1b\\",
            # an OSC reply has a color in the rgb: form, and only the default colors are read
            b"]11;#ffffff\x07",
            b"]11;white\x1b\\",
            b"]12;rgb:0/0/0\x07",
            b"]11;rgb:0/0/0\x1bx",
        ):
            with self.subTest(sequence=sequence):
                self.assertIsNone(escape.input_trie.read_string_report(list(sequence), more_available=False))
        # a complete XTGETTCAP reply with a body that is not hex-encoded capabilities answers nothing
        for sequence in (
            b"P1+r52474\x1b\\",
            b"P1+rzz=31\x1b\\",
            b"P1+r52 47 42\x1b\\",
            b"P1+r=31\x1b\\",
            b"P1+r0A=31\x1b\\",
            b"P1+r524742=3\x1b\\",
        ):
            with self.subTest(sequence=sequence):
                self.assertEqual(
                    (("terminal capabilities", ()), []),
                    escape.input_trie.read_string_report(list(sequence), more_available=False),
                )
        # a window size report has two or four values, and a row and a column count from 1 to 65535
        for sequence in (
            b"[48;24t",
            b"[48;24;80;0t",
            b"[48;24;80;0;0;0t",
            b"[48;;80;0;0t",
            b"[48;24;;0;0t",
            b"[48;:1;80t",
            b"[48;0;80;0;0t",
            b"[48;24;0;0;0t",
            b"[48;65536;80;0;0t",
            b"[48;24;65536t",
            b"[4;408t",
            b"[4;408;640;1t",
            b"[4;0;640t",
            b"[4;408;0t",
            b"[4;408:1;640t",
            b"[4;408;65536t",
        ):
            with self.subTest(sequence=sequence):
                actual, _rest = escape.process_keyqueue([27, *sequence], more_available=False)
                self.assertEqual([f"<csi {sequence[1:].decode()}>"], actual)

    def test_truncated_replies_wait_for_more_input(self):
        """Wait for the rest of a reply, except after ESC P alone, which is also the key Alt+Shift+P."""
        for sequence, first in (
            (b"[?62;22c", 1),
            (b"[>4;2m", 1),
            (b"[48;24;80;0;0t", 1),
            (b"[48;24:1;80;1234567;7654321t", 1),
            (b"P>|XTerm(390)\x1b\\", 2),
            (b"P1+r524742\x1b\\", 2),
            (b"P0+r524742\x1b\\", 2),
        ):
            for length in range(first, len(sequence)):
                with self.subTest(sequence=sequence, length=length), self.assertRaises(escape.MoreInputRequired):
                    escape.process_keyqueue([27, *sequence[:length]], more_available=True)
        self.assertEqual((["meta P"], []), escape.process_keyqueue([27, ord("P")], more_available=True))


class DecodeInputTest(unittest.TestCase):
    """Tests for ``decode_input``, checked against a loop over ``process_keyqueue``."""

    # whole sequences, their parts, bytes of UTF-8 characters and curses key codes, so pairs of them
    # also hold sequences cut short and sequences broken by other input
    UNITS = (
        *([code] for code in b"\x1b[M<?>;:019muR$ycOAPa !\x00\xff\xc3\xa9\xe2\x94\x80\xf0\x9f"),
        *(
            list(sequence)
            for sequence in (
                b"\x1b[B",
                b"\x1b[<0;10;10M",
                b"\x1b[M !!",
                b"\x1b[M !",
                b"\x1b[M ",
                b"\x1b[1;2;3x",
                b"\x1b[10;10R",
                b"\x1b[97;5u",
                b"\x1b[?2026;2$y",
                b"\x1b[?1;2c",
                b"\x1b[>4;2m",
                b"\x1b[27;5;97~",
                b"\x1b[P",
                b"1" * 70,
                b";" * 40,
                b"\x1b" * 5,
                b"\x1b[" + b"1" * 63,
                b"\x1b[<" + b"1" * 31,
            )
        ),
        [258],
        [300],
        [409],
        [1000],
    )

    def test_matches_a_loop_over_process_keyqueue(self):
        """Decode every ordered pair of units as a loop decoding one input event at a time does."""
        cases = [[*first, *second] for first, second in itertools.product(self.UNITS, repeat=2)]
        for encoding in ("utf-8", "ascii", "euc-jp", "iso-8859-1"):
            for keyboard_protocol in (None, "kitty", "modify other keys"):
                for more_available in (True, False):
                    with (
                        self.subTest(
                            encoding=encoding,
                            keyboard_protocol=keyboard_protocol,
                            more_available=more_available,
                        ),
                        util.set_temporary_encoding(encoding),
                    ):
                        for codes in cases:
                            decoded, consumed = escape.decode_input(
                                codes,
                                more_available,
                                keyboard_protocol=keyboard_protocol,
                            )
                            self.assertEqual(
                                decode_by_key(
                                    codes,
                                    more_available=more_available,
                                    keyboard_protocol=keyboard_protocol,
                                ),
                                (decoded, codes[consumed:]),
                                codes,
                            )


class KeyboardProtocolOutputTest(unittest.TestCase):
    def test_sequences(self):
        self.assertEqual(f"{escape.ESC}[?u", escape.KITTY_KEYBOARD_QUERY)
        self.assertEqual(f"{escape.ESC}[>5u", escape.KITTY_KEYBOARD_PUSH)
        self.assertEqual(f"{escape.ESC}[<u", escape.KITTY_KEYBOARD_POP)
        self.assertEqual(f"{escape.ESC}[?4m", escape.MODIFY_OTHER_KEYS_QUERY)
        self.assertEqual(f"{escape.ESC}[>4;2m", escape.MODIFY_OTHER_KEYS_ON)
        self.assertEqual(f"{escape.ESC}[>4;1m", escape.set_modify_other_keys(1))
        self.assertEqual(f"{escape.ESC}[>4m", escape.set_modify_other_keys(None))
        self.assertEqual(f"{escape.ESC}[c", escape.REPORT_DEVICE_ATTRIBUTES)
