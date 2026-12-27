"""Tests covering escape sequences processing."""

from __future__ import annotations

import unittest

import urwid
from tests.escapes.util import decode_by_key
from urwid import util
from urwid.display import escape


class EscapeModifierTest(unittest.TestCase):
    def test_all_combinations(self):
        expected = {
            "1": "",
            "2": "shift ",
            "3": "meta ",
            "4": "shift meta ",
            "5": "ctrl ",
            "6": "shift ctrl ",
            "7": "meta ctrl ",
            "8": "shift meta ctrl ",
        }
        for digit, prefix in expected.items():
            self.assertEqual(prefix, escape.escape_modifier(digit))


class InputEscapeSequenceParserTest(unittest.TestCase):
    """Tests for parser of input escape sequences"""

    def test_st_editing_keys(self):
        for sequence, key in ((b"\x1b[4h", "insert"), (b"\x1b[P", "delete")):
            with self.subTest(key=key):
                actual, rest = escape.process_keyqueue(list(sequence) + [ord("x")], more_available=False)
                self.assertEqual([key], actual)
                self.assertEqual([ord("x")], rest)

    def test_st_editing_keys_wait_for_complete_sequence(self):
        for sequence in (b"\x1b[4h", b"\x1b[P"):
            for length in range(1, len(sequence)):
                with (
                    self.subTest(sequence=sequence, length=length),
                    self.assertRaises(escape.MoreInputRequired),
                ):
                    escape.process_keyqueue(list(sequence[:length]), more_available=True)

    def test_rxvt_modified_cursor_keys(self):
        """Cursor keys from rxvt: SS3 a-d with Ctrl and CSI a-d with Shift."""
        for letter, key in zip("abcd", ("up", "down", "right", "left"), strict=True):
            for prefix, modifier in (("O", "ctrl "), ("[", "shift ")):
                with self.subTest(key=modifier + key):
                    actual, rest = escape.process_keyqueue([27, *f"{prefix}{letter}".encode()], more_available=False)
                    self.assertListEqual([modifier + key], actual)
                    self.assertListEqual([], rest)

    def test_rxvt_modified_editing_keys(self):
        """Editing keys from rxvt end with $ for Shift, ^ for Ctrl and @ for both."""
        keys = zip("235678", ("insert", "delete", "page up", "page down", "home", "end"), strict=True)
        for digit, key in keys:
            for symbol, modifier in (("$", "shift "), ("^", "ctrl "), ("@", "shift ctrl ")):
                with self.subTest(key=modifier + key):
                    actual, rest = escape.process_keyqueue([27, *f"[{digit}{symbol}".encode()], more_available=False)
                    self.assertListEqual([modifier + key], actual)
                    self.assertListEqual([], rest)

    def test_bare_escape(self):
        codes = [27]
        expected = ["esc"]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertListEqual(expected, actual)
        self.assertListEqual([], rest)

    def test_meta(self):
        codes = [27, ord("4"), ord("2")]
        expected = ["meta 4"]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertListEqual(expected, actual)
        self.assertListEqual([ord("2")], rest)

    def test_shift_arrows(self):
        codes = [27, ord("["), ord("a")]
        expected = ["shift up"]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertListEqual(expected, actual)
        self.assertListEqual([], rest)

    def test_ctrl_pgup(self):
        codes = [27, 91, 53, 59, 53, 126]
        expected = ["ctrl page up"]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertListEqual(expected, actual)
        self.assertListEqual([], rest)

    def test_esc_meta_1(self):
        codes = [27, 27, 49]
        expected = ["esc", "meta 1"]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertListEqual(expected, actual)
        self.assertListEqual([], rest)

    def test_midsequence(self):
        # '[11~' is F1, '[12~' is F2, etc
        codes = [27, ord("["), ord("1")]

        with self.assertRaises(escape.MoreInputRequired):
            escape.process_keyqueue(codes, more_available=True)

        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertListEqual(["meta ["], actual)
        self.assertListEqual([ord("1")], rest)

    def test_unrecognised_control_sequence(self):
        """An unrecognised control sequence is consumed whole instead of being decoded as meta [ and characters."""
        for sequence, key in (
            (b"\x1b[1;2X", "<csi 1;2X>"),
            (b"\x1b[?1;2z", "<csi ?1;2z>"),
            (b"\x1b[1;5I", "<csi 1;5I>"),
            (b"\x1b[99~", "<csi 99~>"),
            (b"\x1b[>1 q", "<csi >1 q>"),
            (b"\x1b[" + b">" * 64 + b"q", f"<csi {'>' * 64}q>"),
        ):
            with self.subTest(sequence=sequence):
                actual, rest = escape.process_keyqueue([*sequence, ord("x")], more_available=False)
                self.assertListEqual([key], actual)
                self.assertListEqual([ord("x")], rest)
                for length in range(3, len(sequence)):
                    with self.assertRaises(escape.MoreInputRequired):
                        escape.process_keyqueue(list(sequence[:length]), more_available=True)

    def test_alt_with_command_string_introducers(self):
        """Alt with P, ], X, ^ or _ is a key of its own, also when the keys after it look like a terminated string.

        Terminal replies such as OSC strings start with the same codes, but key bindings of these keys are kept.
        """
        for codes, expected in (
            ([*b"\x1bXabc"], ["meta X", "a", "b", "c"]),
            ([*b"\x1b]11;x"], ["meta ]", "1", "1", ";", "x"]),
            ([*b"\x1bP\x1b\\"], ["meta P", "meta \\"]),
            ([*b"\x1b]\x07"], ["meta ]", "ctrl g"]),
            ([*b"\x1bXabc\x1b\\"], ["meta X", "a", "b", "c", "meta \\"]),
            ([*b"\x1b^a\x1b\\"], ["meta ^", "a", "meta \\"]),
            ([*b"\x1b_a\x1b\\"], ["meta _", "a", "meta \\"]),
            ([*b"\x1b]11;x\x07"], ["meta ]", "1", "1", ";", "x", "ctrl g"]),
            # a curses key code after the start of an OSC 10 reply
            ([*b"\x1b]10;", 259], ["meta ]", "1", "0", ";", "up"]),
            ([*b"\x1b]10;r", 259], ["meta ]", "1", "0", ";", "r", "up"]),
            # text typed after the start of an OSC 99 reply, which only urwid's identifier starts
            ([*b"\x1b]99;ab\x1b\\"], ["meta ]", "9", "9", ";", "a", "b", "meta \\"]),
            ([*b"\x1b]99;i=u", 259], ["meta ]", "9", "9", ";", "i", "=", "u", "up"]),
        ):
            with self.subTest(codes=codes):
                for more_available in (False, True):
                    self.assertListEqual(expected, decode_by_key(codes, more_available=more_available)[0])

    def test_unrecognised_control_sequence_after_escape(self):
        """ESC before an unrecognised control sequence stays a key of its own, as the sequence may be a report."""
        self.assertListEqual(["esc", "<csi 99~>"], decode_by_key([27, *b"\x1b[99~"])[0])
        self.assertListEqual(["esc", "esc", "<csi 99~>"], decode_by_key([27, 27, *b"\x1b[99~"])[0])

    def test_not_a_control_sequence(self):
        """Codes after ESC [ that do not form a control sequence keep decoding as meta [ and separate keys."""
        for codes, expected in (
            ([*b"\x1b[1 2x"], ["meta [", "1", " ", "2", "x"]),
            ([*b"\x1b[1", 0xC3, 0xA9], ["meta [", "1", "\xe9"]),
            ([*b"\x1b[x"], ["meta [", "x"]),
            ([*b"\x1b[", *b"1" * 65, *b"~"], ["meta [", *"1" * 65, "~"]),
        ):
            with self.subTest(codes=codes), util.set_temporary_encoding("utf-8"):
                self.assertListEqual(expected, decode_by_key(codes)[0])

    def test_mouse_press(self):
        codes = [27, 91, 77, 32, 41, 48]
        expected = [("mouse press", 1.0, 8, 15)]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertListEqual(expected, actual)
        self.assertListEqual([], rest)

    def test_bug_104(self):
        """GH #104: click-Esc & Esc-click crashes urwid apps"""
        codes = [27, 27, 91, 77, 32, 127, 59]
        expected = ["esc", ("mouse press", 1.0, 94, 26)]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertListEqual(expected, actual)
        self.assertListEqual([], rest)

        codes = [27, 27, 91, 77, 35, 120, 59]
        expected = ["esc", ("mouse release", 0, 87, 26)]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertListEqual(expected, actual)
        self.assertListEqual([], rest)

    def test_functional_keys(self):
        """Test for functional keys F1-F4, F5-F12."""

        def check_key(expected: str, codes: list[int]) -> None:
            actual, rest = escape.process_keyqueue(codes, more_available=False)
            self.assertEqual(
                [expected],
                actual,
                f"Codes {codes!r} ({[chr(code) for code in codes]}) was not decoded to {expected!r}",
            )

        # F1-F4
        for num in range(1, 5):
            codes = [27, ord("O"), 79 + num]
            check_key(f"f{num}", codes)

        # F5-F8
        for num, offset in enumerate((0, 2, 3, 4), start=5):
            codes = [27, ord("["), ord("1"), 53 + offset, ord("~")]
            check_key(f"f{num}", codes)

        # F9-F12
        for num, offset in enumerate((0, 1, 3, 4), start=9):
            codes = [27, ord("["), ord("2"), 48 + offset, ord("~")]
            check_key(f"f{num}", codes)

    def test_functional_keys_mods_f1_f4(self):
        """Test for modifiers handling for functional keys F1-F4."""
        prefixes = ("O", "[1;")
        masks = "12345678"
        letters = "PQRS"

        for prefix in prefixes:
            encoded_prefix = tuple(ord(element) for element in prefix)
            for num, letter in enumerate(letters, start=1):
                for mask in masks:
                    codes = [27, *encoded_prefix, ord(mask), ord(letter)]
                    actual, rest = escape.process_keyqueue(codes, more_available=False)
                    expected = escape.escape_modifier(mask) + f"f{num}"
                    self.assertEqual(
                        [expected],
                        actual,
                        f"Codes {codes!r} ({[chr(code) for code in codes]}) was not decoded to {expected!r}",
                    )

    def test_functional_keys_mods_simple_f1_20(self):
        """Test for modifiers handling for functional keys F1-F20."""
        masks = "12345678"
        numbers = (11, 12, 13, 14, 15, 17, 18, 19, 20, 21, 23, 24, 25, 26, 28, 29, 31, 32, 33, 34)
        for num, number in enumerate(numbers, start=1):
            encoded_number = tuple(ord(element) for element in str(number))
            for mask in masks:
                codes = [27, ord("["), *encoded_number, ord(";"), ord(mask), ord("~")]
                actual, rest = escape.process_keyqueue(codes, more_available=False)
                expected = escape.escape_modifier(mask) + f"f{num}"
                self.assertEqual(
                    [expected],
                    actual,
                    f"Codes {codes!r} ({[chr(code) for code in codes]}) was not decoded to {expected!r}",
                )

    def test_editing_keys_mods(self):
        """Test for modifiers handling for editing keys in the [X;#~ form."""
        for number, key in ((2, "insert"), (3, "delete"), (5, "page up"), (6, "page down")):
            for mask in "12345678":
                sequence = f"\x1b[{number};{mask}~".encode()
                expected = escape.escape_modifier(mask) + key
                with self.subTest(sequence=sequence):
                    actual, rest = escape.process_keyqueue(list(sequence), more_available=False)
                    self.assertEqual([expected], actual)
                    self.assertEqual([], rest)

    def test_application_keypad_keys(self):
        """Test for keypad keys sent in application keypad mode (SS3 form)."""
        for sequence, key in (
            (b"\x1bOM", "enter"),
            (b"\x1bOE", "5"),
            (b"\x1bOl", ","),
            (b"\x1bOX", "="),
            (b"\x1bOo", "/"),
            (b"\x1bOj", "*"),
            (b"\x1bOm", "-"),
            (b"\x1bOk", "+"),
            (b"\x1bOn", "."),
            *((f"\x1bO{ord('p') + n:c}".encode(), str(n)) for n in range(10)),
        ):
            with self.subTest(sequence=sequence):
                actual, rest = escape.process_keyqueue(list(sequence), more_available=False)
                self.assertEqual([key], actual)
                self.assertEqual([], rest)

    def test_sgrmouse(self):
        prefix = (27, ord("["), ord("<"))
        x = 4
        y = 8
        coord = (ord(f"{x + 1}"), ord(";"), ord(f"{y + 1}"))
        action = ord("M")
        modifiers = ((0, ""), (8, "meta "), (16, "ctrl "), (24, "meta ctrl "))
        for key, code in enumerate((0b0, 0b1, 0b10, 0b1000000, 0b1000001), start=1):
            for mod_code, mod in modifiers:
                key_code = tuple(ord(element) for element in str(code | mod_code))
                codes = [*prefix, *key_code, ord(";"), *coord, action]
                actual, rest = escape.process_keyqueue(codes, more_available=False)
                expected = [(mod + "mouse press", key, x, y)]
                self.assertEqual(
                    expected,
                    actual,
                    f"Codes {codes!r} ({[chr(code) for code in codes]}) was not decoded to {expected!r}",
                )

    def test_sgrmouse_shift_modifier(self):
        prefix = (27, ord("["), ord("<"))
        x = 4
        y = 8
        coord = (ord(f"{x + 1}"), ord(";"), ord(f"{y + 1}"))
        key_code = tuple(ord(element) for element in str(0 | 4))
        codes = [*prefix, *key_code, ord(";"), *coord, ord("M")]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertEqual([("shift mouse press", 1, x, y)], actual)
        self.assertListEqual([], rest)

    def test_sgrmouse_drag(self):
        prefix = (27, ord("["), ord("<"))
        x = 4
        y = 8
        coord = (ord(f"{x + 1}"), ord(";"), ord(f"{y + 1}"))
        key_code = tuple(ord(element) for element in str(0 | escape.MouseBit.DRAG))
        codes = [*prefix, *key_code, ord(";"), *coord, ord("M")]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertEqual([("mouse drag", 1, x, y)], actual)
        self.assertListEqual([], rest)

    def test_sgrmouse_release(self):
        prefix = (27, ord("["), ord("<"))
        x = 4
        y = 8
        coord = (ord(f"{x + 1}"), ord(";"), ord(f"{y + 1}"))
        key_code = tuple(ord(element) for element in str(0))
        codes = [*prefix, *key_code, ord(";"), *coord, ord("m")]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertEqual([("mouse release", 1, x, y)], actual)
        self.assertListEqual([], rest)

    def test_sgrmouse_truncated(self):
        codes = [27, ord("["), ord("<")]
        with self.assertRaises(escape.MoreInputRequired):
            escape.process_keyqueue(codes, more_available=True)
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertListEqual(["meta ["], actual)
        self.assertListEqual([ord("<")], rest)

    def test_sgrmouse_missing_terminator(self):
        codes = [ord("0"), ord(";"), ord("5"), ord(";"), ord("8")]
        with self.assertRaises(escape.MoreInputRequired):
            escape.input_trie.read_sgrmouse_info(codes, more_available=True)
        self.assertIsNone(escape.input_trie.read_sgrmouse_info(codes, more_available=False))

    def test_sgrmouse_empty_keys(self):
        with self.assertRaises(escape.MoreInputRequired):
            escape.input_trie.read_sgrmouse_info([], more_available=True)
        self.assertIsNone(escape.input_trie.read_sgrmouse_info([], more_available=False))

    def test_sgrmouse_malformed_is_not_a_report(self):
        """Input after ``ESC [ <`` that is not ``Pb;Px;Py`` decodes as keys instead of raising."""
        for body, key, remaining in (
            (b"hello M", "<csi <h>", b"ello M"),
            (b"1;2M", "<csi <1;2M>", b""),
            (b";;M", "<csi <;;M>", b""),
            (b"1;2;3;4M", "<csi <1;2;3;4M>", b""),
            (b"1;x;3M", "<csi <1;x>", b";3M"),
        ):
            with self.subTest(body=body):
                self.assertIsNone(escape.input_trie.read_sgrmouse_info(list(body), more_available=True))
                actual, rest = escape.process_keyqueue([27, *b"[<", *body], more_available=False)
                self.assertListEqual([key], actual)
                self.assertListEqual(list(remaining), rest)

    def test_sgrmouse_overlong_body_is_not_buffered(self):
        """A digit run far longer than any report is rejected rather than held waiting for a terminator."""
        codes = [ord("1")] * 100
        self.assertIsNone(escape.input_trie.read_sgrmouse_info(codes, more_available=True))

    def test_sgrmouse_body_length_limit(self):
        """A body up to the length limit is still awaited, one past it is not a report."""
        with self.assertRaises(escape.MoreInputRequired):
            escape.input_trie.read_sgrmouse_info([ord("1")] * 32, more_available=True)
        self.assertIsNone(escape.input_trie.read_sgrmouse_info([ord("1")] * 33, more_available=True))

    def test_report_after_escape(self):
        """A terminal report following ESC keeps the ESC as a separate key instead of raising."""
        actual, rest = escape.process_keyqueue([27, 27, *b"[?1000;1$y"], more_available=False)
        self.assertListEqual(["esc", ("private mode report", "1000", 1)], actual)
        self.assertListEqual([], rest)

    def test_escape_run_awaiting_more_input(self):
        """The first of three ESCs is decoded at once while the rest wait for more input."""
        actual, rest = escape.process_keyqueue([27, 27, 27], more_available=True)
        self.assertListEqual(["esc"], actual)
        self.assertListEqual([27, 27], rest)

    def test_long_escape_run(self):
        """A long run of ESC bytes decodes without exhausting the recursion limit."""
        self.assertListEqual(["esc"] * 5000, decode_by_key([27] * 5000)[0])

    def test_escape_run_before_meta_key(self):
        """Only the ESC directly before a key sequence turns it into a meta key."""
        self.assertListEqual(["esc", "esc", "meta up"], decode_by_key([27, 27, 27, 27, ord("["), ord("A")])[0])

    def test_sgrmouse_wheel(self):
        prefix = (27, ord("["), ord("<"))
        x = 4
        y = 8
        coord = (ord(f"{x + 1}"), ord(";"), ord(f"{y + 1}"))
        # code 64-67 (0b1000000-0b1000011) sets the "high button" bit, reporting wheel buttons 4-7
        for code, expected_button in (
            (0b1000000, urwid.MouseButton.WHEEL_UP),
            (0b1000001, urwid.MouseButton.WHEEL_DOWN),
            (0b1000010, urwid.MouseButton.WHEEL_LEFT),
            (0b1000011, urwid.MouseButton.WHEEL_RIGHT),
        ):
            with self.subTest(button=expected_button.name):
                key_code = tuple(ord(element) for element in str(code))
                codes = [*prefix, *key_code, ord(";"), *coord, ord("M")]
                actual, rest = escape.process_keyqueue(codes, more_available=False)
                self.assertEqual([("mouse press", expected_button, x, y)], actual)
                self.assertIs(type(actual[0][1]), int)
                self.assertListEqual([], rest)

    def test_sgrmouse_extra_buttons(self):
        prefix = (27, ord("["), ord("<"))
        x = 4
        y = 8
        coord = (ord(f"{x + 1}"), ord(";"), ord(f"{y + 1}"))
        # code 128-131 (0b10000000-0b10000011) sets the "extra button" bit, reporting buttons 8-11
        for code, expected_button in (
            (0b10000000, urwid.MouseButton.BACK),
            (0b10000001, urwid.MouseButton.FORWARD),
            (0b10000010, urwid.MouseButton(10)),
            (0b10000011, urwid.MouseButton(11)),
        ):
            key_code = tuple(ord(element) for element in str(code))
            codes = [*prefix, *key_code, ord(";"), *coord, ord("M")]
            actual, rest = escape.process_keyqueue(codes, more_available=False)
            self.assertEqual([("mouse press", expected_button, x, y)], actual)
            self.assertListEqual([], rest)

    def test_mouse_x10_modifiers(self):
        x, y = 8, 15
        coord = (x + 33, y + 33)
        for bit, prefix in ((4, "shift "), (8, "meta "), (16, "ctrl "), (4 | 8 | 16, "shift meta ctrl ")):
            codes = [27, 91, 77, 32 + bit, *coord]
            actual, rest = escape.process_keyqueue(codes, more_available=False)
            self.assertEqual([(f"{prefix}mouse press", 1, x, y)], actual)
            self.assertListEqual([], rest)

    def test_mouse_x10_drag(self):
        x, y = 8, 15
        codes = [27, 91, 77, 32 + escape.MouseBit.DRAG, x + 33, y + 33]
        actual, rest = escape.process_keyqueue(codes, more_available=False)
        self.assertEqual([("mouse drag", 1, x, y)], actual)
        self.assertListEqual([], rest)

    def test_mouse_x10_truncated(self):
        codes = [27, 91, 77, 32]
        with self.assertRaises(escape.MoreInputRequired):
            escape.process_keyqueue(codes, more_available=True)
        self.assertEqual((None, []), escape.input_trie.read_mouse_info([32], more_available=False))
        self.assertIsNone(escape.input_trie.read_mouse_info([], more_available=False))

    def test_mouse_x10_cut_short_is_dropped(self):
        """Drop an X10 report missing a byte and decode the input after it.

        The FreeBSD vt console leaves out a column or row past 94.
        """
        press_cut = list(bytes.fromhex("1b5b4d2021"))  # the column byte left out
        release_cut = list(bytes.fromhex("1b5b4d2321"))
        press = list(bytes.fromhex("1b5b4d202121"))
        for name, codes, expected in (
            ("cut press at the end", press_cut, []),
            ("cut press before a cut release", press_cut + release_cut, []),
            ("cut press before a whole one", press_cut + press, [("mouse press", 1, 0, 0)]),
            ("ESC before a cut press", [27, *press_cut], ["esc"]),
        ):
            with self.subTest(name):
                self.assertEqual(expected, decode_by_key(codes)[0])

    def test_mouse_x10_wrapped_coordinate(self):
        """Decode a coordinate byte wrapped past 255.

        The Linux console wraps a column or row past 222 this way.
        """
        for name, codes, expected in (
            ("column 236", [27, *b"[M", 32, 13, 33], [("mouse press", 1, 236, 0)]),
            ("row 230", [27, *b"[M", 32, 33, 7], [("mouse press", 1, 0, 230)]),
            ("row 250 at the end", [27, *b"[M", 32, 33, 27], [("mouse press", 1, 0, 250)]),
            (
                "row 250 before a report",
                [27, *b"[M", 32, 33, 27, *b"\x1b[M !!"],
                [("mouse press", 1, 0, 250), ("mouse press", 1, 0, 0)],
            ),
            ("column 250 of row 58", [27, *b"[M", 32, 27, *b"[x"], [("mouse press", 1, 250, 58), "x"]),
        ):
            with self.subTest(name):
                self.assertEqual(expected, decode_by_key(codes)[0])
        for codes in ([27, *b"[M", 32, 33, 27], [27, *b"[M", 32, 27, *b"["]):
            with self.subTest(codes=codes), self.assertRaises(escape.MoreInputRequired):
                escape.process_keyqueue(codes, more_available=True)

    def test_mouse_x10_release(self):
        x, y = 8, 15
        # button bits 0b11 (3) always mean "release", regardless of the MOUSE_RELEASE_FLAG bit
        keys = [32 + 3, x + 33, y + 33]
        result = escape.input_trie.read_mouse_info(keys, more_available=False)
        self.assertEqual((("mouse release", urwid.MouseButton.UNKNOWN, x, y), []), result)

    def test_mouse_x10_extra_buttons(self):
        x, y = 8, 15
        # code 128-131 sets the "extra button" bit, reporting buttons 8-11; bits 0b11 (button 11)
        # does not mean "release" here, unlike the plain 0b11 case in test_mouse_x10_release
        for code, expected_button in (
            (128, urwid.MouseButton.BACK),
            (129, urwid.MouseButton.FORWARD),
            (130, urwid.MouseButton(10)),
            (131, urwid.MouseButton(11)),
        ):
            keys = [32 + code, x + 33, y + 33]
            result = escape.input_trie.read_mouse_info(keys, more_available=False)
            self.assertEqual((("mouse press", expected_button, x, y), []), result)

    def test_mouse_x10_wheel_button_7_is_not_release(self):
        x, y = 8, 15
        # bits 0b11 combined with the "high button" flag (0b1000011 = 64 + 3) is wheel button 7, not a release
        keys = [32 + 0b1000011, x + 33, y + 33]
        result = escape.input_trie.read_mouse_info(keys, more_available=False)
        self.assertEqual((("mouse press", urwid.MouseButton.WHEEL_RIGHT, x, y), []), result)

    def test_mouse_x10_double_click(self):
        for x, y in ((8, 15), (300, 1000)):  # the curses display passes a coordinate past a byte unencoded
            with self.subTest(x=x, y=y):
                keys = [32 + escape.MOUSE_MULTIPLE_CLICK_FLAG, x + 33, y + 33]
                result = escape.input_trie.read_mouse_info(keys, more_available=False)
                self.assertEqual((("double mouse click", 1, x, y), []), result)

    def test_mouse_x10_triple_click(self):
        x, y = 8, 15
        keys = [32 + escape.MOUSE_MULTIPLE_CLICK_FLAG * 2, x + 33, y + 33]
        result = escape.input_trie.read_mouse_info(keys, more_available=False)
        self.assertEqual((("triple mouse click", 1, x, y), []), result)

    def test_mouse_x10_double_click_release(self):
        x, y = 8, 15
        keys = [32 + escape.MOUSE_MULTIPLE_CLICK_FLAG + escape.MOUSE_RELEASE_FLAG, x + 33, y + 33]
        result = escape.input_trie.read_mouse_info(keys, more_available=False)
        self.assertEqual((("double mouse release", 1, x, y), []), result)

    def test_mouse_x10_leftover_keys_after_report(self):
        x, y = 8, 15
        keys = [32, x + 33, y + 33, ord("z")]
        result = escape.input_trie.read_mouse_info(keys, more_available=False)
        self.assertEqual((("mouse press", 1, x, y), [ord("z")]), result)

    def test_utf8_multibyte_decoding(self):
        old_encoding = util.get_encoding()
        try:
            urwid.set_encoding("utf-8")

            for text, codes in (
                ("\xe9", list(b"\xc3\xa9")),  # 2-byte
                ("€", list(b"\xe2\x82\xac")),  # 3-byte
                ("\U0001f600", list(b"\xf0\x9f\x98\x80")),  # 4-byte
                ("\xa0", list(b"\xc2\xa0")),  # the first character after the C1 controls
            ):
                with self.subTest(text=text):
                    actual, rest = escape.process_keyqueue(codes, more_available=False)
                    self.assertEqual([text], actual)
                    self.assertListEqual([], rest)

            # invalid continuation byte falls back to a placeholder
            actual, rest = escape.process_keyqueue([0xC3, ord("A")], more_available=False)
            self.assertEqual(["<195>"], actual)
            self.assertListEqual([ord("A")], rest)

            # a C1 control character is named by its value, as a byte that is not valid utf-8 is
            actual, rest = escape.process_keyqueue([0xC2, 0x85], more_available=False)
            self.assertEqual(["<133>"], actual)
            self.assertListEqual([], rest)

            # a standalone byte that is not a valid utf-8 lead byte (a bare continuation byte)
            actual, rest = escape.process_keyqueue([0x80], more_available=False)
            self.assertEqual(["<128>"], actual)
            self.assertListEqual([], rest)

            # overlong 2-byte encoding of NUL is structurally valid but fails to decode
            actual, rest = escape.process_keyqueue([0xC0, 0x80], more_available=False)
            self.assertEqual(["<192>"], actual)
            self.assertListEqual([0x80], rest)

            # truncated multi-byte sequence
            with self.assertRaises(escape.MoreInputRequired):
                escape.process_keyqueue([0xC3], more_available=True)
            actual, rest = escape.process_keyqueue([0xC3], more_available=False)
            self.assertEqual(["<195>"], actual)
            self.assertListEqual([], rest)
        finally:
            urwid.set_encoding(old_encoding)

    def test_narrow_and_wide_encoding_decoding(self):
        old_encoding = util.get_encoding()
        try:
            for encoding, codes, expected, expected_rest in (
                ("koi8-r", [0xC1], ["а"], []),  # single byte of a narrow encoding
                ("iso-8859-1", [0xE9], ["é"], []),
                ("iso-8859-1", [0x9B], ["<155>"], []),  # a C1 control character is named by its value
                ("cp1252", [0x9B], ["\u203a"], []),  # the same byte is a printable character in cp1252
                ("gbk", [0xD6, 0xD0, ord("A")], ["中"], [ord("A")]),  # double byte of a wide encoding
                # lead byte with an invalid trail: decoded one by one, as a C1 control named by its value
                ("gbk", [0x81, 0xFF], ["<129>"], [0xFF]),
                ("ascii", [0xE9], ["é"], []),  # not a character of the encoding: read as Latin-1
            ):
                with self.subTest(encoding=encoding, codes=codes):
                    urwid.set_encoding(encoding)
                    actual, rest = escape.process_keyqueue(codes, more_available=False)
                    self.assertEqual(expected, actual)
                    self.assertListEqual(expected_rest, rest)
        finally:
            urwid.set_encoding(old_encoding)

    def test_nul_byte_fallback(self):
        old_encoding = util.get_encoding()
        try:
            urwid.set_encoding("utf-8")
            actual, rest = escape.process_keyqueue([0], more_available=False)
            self.assertEqual(["<0>"], actual)
            self.assertListEqual([], rest)
        finally:
            urwid.set_encoding(old_encoding)

    def test_ctrl_lowercase_range(self):
        # codes 8, 9, 10, 13 are intercepted earlier by _keyconv (backspace/tab/enter)
        for code in set(range(1, 27)) - {8, 9, 10, 13}:
            with self.subTest(code=code):
                actual, rest = escape.process_keyqueue([code], more_available=False)
                self.assertEqual([f"ctrl {chr(ord('a') + code - 1)}"], actual)
                self.assertListEqual([], rest)

    def test_ctrl_uppercase_range(self):
        for code in range(28, 32):
            with self.subTest(code=code):
                actual, rest = escape.process_keyqueue([code], more_available=False)
                self.assertEqual([f"ctrl {chr(ord('A') + code - 1)}"], actual)
                self.assertListEqual([], rest)

    def test_keyconv_lookup(self):
        for code, key in ((8, "backspace"), (9, "tab"), (10, "enter"), (13, "enter"), (127, "backspace")):
            with self.subTest(code=code):
                actual, rest = escape.process_keyqueue([code], more_available=False)
                self.assertEqual([key], actual)
                self.assertListEqual([], rest)


class KeyqueueTrieTest(unittest.TestCase):
    def test_init_rejects_dict_result(self):
        self.assertRaises(TypeError, escape.KeyqueueTrie, [("a", {})])

    def test_add_rejects_empty_sequence(self):
        trie = escape.KeyqueueTrie([])
        self.assertRaises(RuntimeError, trie.add, trie.data, "", "x")

    def test_add_prefix_of_existing_sequence_conflicts(self):
        # "ab" is added first, so "a" collides with the branch node it created
        trie = escape.KeyqueueTrie([("ab", "X")])
        self.assertRaises(RuntimeError, trie.add, trie.data, "a", "Y")

    def test_add_extension_of_existing_sequence_conflicts(self):
        # "a" is added first as a leaf, so "ab" collides with that leaf
        trie = escape.KeyqueueTrie([("a", "X")])
        self.assertRaises(ValueError, trie.add, trie.data, "ab", "Y")

    def test_read_cursor_position_empty_keys(self):
        with self.assertRaises(escape.MoreInputRequired):
            escape.input_trie.read_cursor_position([], more_available=True)
        self.assertIsNone(escape.input_trie.read_cursor_position([], more_available=False))

    def test_read_cursor_position_wrong_prefix(self):
        self.assertIsNone(escape.input_trie.read_cursor_position([ord("x")], more_available=False))

    def test_read_cursor_position_missing_y(self):
        # semicolon before any digit
        codes = [ord("["), ord(";"), ord("5"), ord("R")]
        self.assertIsNone(escape.input_trie.read_cursor_position(codes, more_available=False))

    def test_read_cursor_position_non_digit_y(self):
        codes = [ord("["), ord("x")]
        self.assertIsNone(escape.input_trie.read_cursor_position(codes, more_available=False))

    def test_read_cursor_position_leading_zero_y(self):
        codes = [ord("["), ord("0"), ord("1"), ord(";"), ord("5"), ord("R")]
        self.assertIsNone(escape.input_trie.read_cursor_position(codes, more_available=False))

    def test_read_cursor_position_truncated_after_y(self):
        codes = [ord("["), ord("5"), ord(";")]
        with self.assertRaises(escape.MoreInputRequired):
            escape.input_trie.read_cursor_position(codes, more_available=True)
        self.assertIsNone(escape.input_trie.read_cursor_position(codes, more_available=False))

    def test_read_cursor_position_non_digit_x(self):
        codes = [ord("["), ord("5"), ord(";"), ord("y")]
        self.assertIsNone(escape.input_trie.read_cursor_position(codes, more_available=False))

    def test_read_cursor_position_leading_zero_x(self):
        codes = [ord("["), ord("5"), ord(";"), ord("0"), ord("1"), ord("R")]
        self.assertIsNone(escape.input_trie.read_cursor_position(codes, more_available=False))

    def test_read_cursor_position_missing_x(self):
        # 'R' immediately after the semicolon, with no digit for x
        codes = [ord("["), ord("5"), ord(";"), ord("R")]
        self.assertIsNone(escape.input_trie.read_cursor_position(codes, more_available=False))

    def test_read_cursor_position_truncated_after_x_digits(self):
        codes = [ord("["), ord("5"), ord(";"), ord("3")]
        with self.assertRaises(escape.MoreInputRequired):
            escape.input_trie.read_cursor_position(codes, more_available=True)
        self.assertIsNone(escape.input_trie.read_cursor_position(codes, more_available=False))

    def test_read_cursor_position_success(self):
        codes = [ord("["), ord("5"), ord(";"), ord("3"), ord("R"), ord("z")]
        result = escape.input_trie.read_cursor_position(codes, more_available=False)
        self.assertEqual((("cursor position", 2, 4), [ord("z")]), result)

    def test_read_cursor_position_length_limit(self):
        """A report body is accepted up to 64 bytes, and a longer digit run is not held waiting for more input."""
        report = [*b"[", *b"1" * 31, *b";", *b"2" * 32, *b"R"]
        result = escape.input_trie.read_cursor_position(report, more_available=True)
        self.assertEqual((("cursor position", int("2" * 32) - 1, int("1" * 31) - 1), []), result)
        for codes in ([*b"[", *b"1" * 65], [*b"[1;", *b"2" * 63]):
            with self.subTest(length=len(codes)):
                self.assertIsNone(escape.input_trie.read_cursor_position(codes, more_available=True))
        actual, rest = escape.process_keyqueue([27, *b"[", *b"1" * 200], more_available=True)
        self.assertListEqual(["meta ["], actual)
        self.assertEqual(200, len(rest))


class MouseBitTest(unittest.TestCase):
    def test_operators_return_int(self) -> None:
        """Combine and test the bits with int's own operators, which return a plain int."""
        for value in (
            escape.MouseBit.SHIFT | escape.MouseBit.CTRL,
            52 | escape.MouseBit.DRAG,
            52 & escape.MouseBit.SHIFT,
            escape.MouseBit.DRAG & 63,
        ):
            with self.subTest(value=value):
                self.assertIs(type(value), int)

    def test_renamed_private_names_warn(self) -> None:
        """Resolve the names the bits had before MouseBit to their values, with a deprecation warning."""
        for name, value in (
            ("_MOUSE_SHIFT_FLAG", 4),
            ("_MOUSE_META_FLAG", 8),
            ("_MOUSE_CTRL_FLAG", 16),
            ("_MOUSE_HIGH_BUTTON_FLAG", 64),
            ("_MOUSE_EXTRA_BUTTON_FLAG", 128),
            ("_MOUSE_BUTTON_MASK", 3),
        ):
            with self.subTest(name=name), self.assertWarns(DeprecationWarning):
                self.assertEqual(getattr(escape, name), value)
        with self.assertRaises(AttributeError):
            getattr(escape, "_MOUSE_NO_SUCH_FLAG")


class MouseButtonTest(unittest.TestCase):
    def test_values_are_the_button_numbers(self) -> None:
        """Give each named button the number the screens report for it."""
        self.assertEqual(
            {
                "UNKNOWN": 0,
                "LEFT": 1,
                "MIDDLE": 2,
                "RIGHT": 3,
                "WHEEL_UP": 4,
                "WHEEL_DOWN": 5,
                "WHEEL_LEFT": 6,
                "WHEEL_RIGHT": 7,
                "BACK": 8,
                "FORWARD": 9,
            },
            {member.name: member for member in urwid.MouseButton},
        )
        self.assertIs(urwid.MouseButton(0), urwid.MouseButton.UNKNOWN)

    def test_unnamed_button(self) -> None:
        """Convert a number above the named buttons to a member named after it."""
        button = urwid.MouseButton(10)
        self.assertEqual(10, button)
        self.assertEqual("BUTTON_10", button.name)
        self.assertIsInstance(button, urwid.MouseButton)
        self.assertEqual("found", {10: "found"}[button])

    def test_unnamed_buttons_are_not_stored(self) -> None:
        """Leave the members unchanged after converting many unnamed numbers."""
        for number in range(10, 1010):
            urwid.MouseButton(number)
        self.assertEqual(10, len(urwid.MouseButton._value2member_map_))
        self.assertEqual(10, len(urwid.MouseButton))

    def test_invalid_value_raises(self) -> None:
        """Reject a negative number and a value that is not an int."""
        for value in (-1, "1", 1.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                urwid.MouseButton(value)
