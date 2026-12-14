from __future__ import annotations

import sys
import unittest
from unittest import mock

import urwid
import urwid.testing


class IntEditTest(unittest.TestCase):
    def test_bytes_caption_trims_zeros_and_preserves_cursor_and_signals(self) -> None:
        for caption in ("", b""):
            for initial, keys, expected, expected_pos, changes in (
                ("0", ("7",), "7", 1, 1),
                ("0", ("0",), "0", 1, 0),
                ("0002", ("end",), "2", 1, 1),
                ("5002", ("home", "delete", "end"), "2", 1, 2),
            ):
                with self.subTest(caption=caption, initial=initial, keys=keys):
                    e = urwid.IntEdit(caption, initial)
                    seen = []
                    urwid.connect_signal(
                        e, "postchange", lambda widget, old, seen=seen: seen.append((widget.edit_text, widget.edit_pos))
                    )
                    for key in keys:
                        self.assertIsNone(e.keypress((20,), key))
                    typed_expected = expected.encode("ascii") if isinstance(caption, bytes) else expected
                    self.assertEqual(e.edit_text, typed_expected)
                    self.assertEqual(e.edit_pos, expected_pos)
                    self.assertEqual(e.value(), int(expected))
                    self.assertEqual(len(seen), changes)
                    if seen:
                        self.assertEqual(seen[-1], (typed_expected, expected_pos))

    def test_bytes_caption_insert_text_trims_zeros_before_cursor(self) -> None:
        for caption, inserted, expected in (("", "7", "7"), (b"", b"7", b"7")):
            with self.subTest(caption=caption):
                e = urwid.IntEdit(caption, 0)
                e.insert_text(inserted)
                self.assertEqual(e.edit_text, expected)
                self.assertEqual(e.edit_pos, 1)

    def test_valid_char(self) -> None:
        e = urwid.IntEdit()
        self.assertTrue(e.valid_char("5"))
        self.assertFalse(e.valid_char("a"))

    def test_default_none(self) -> None:
        e = urwid.IntEdit()
        self.assertEqual(e.edit_text, "")

    def test_keypress_trims_leading_zeros(self) -> None:
        e = urwid.IntEdit("", 5002)
        e.keypress((10,), "home")
        e.keypress((10,), "delete")
        self.assertEqual(e.edit_text, "002")
        e.keypress((10,), "end")
        self.assertEqual(e.edit_text, "2")

    def test_keypress_keeps_lone_zero(self) -> None:
        e = urwid.IntEdit()
        e.keypress((10,), "0")
        e.keypress((10,), "0")
        self.assertEqual(e.edit_text, "0")
        e = urwid.IntEdit("", 0)
        e.keypress((10,), "end")
        self.assertEqual(e.edit_text, "0")
        self.assertEqual(e.value(), 0)

    def test_keypress_postchange_once_per_change(self) -> None:
        """A key sends "postchange" once with the trimmed text and cursor, and not at all when the text stays."""

        def record(seen: list[tuple[str, int]], edit: urwid.IntEdit, old: str) -> None:
            seen.append((edit.edit_text, edit.edit_pos))

        cases: tuple[tuple[str, str, tuple[str, ...], list[tuple[str, int]]], ...] = (
            ("digit after zero", "0", ("7",), [("7", 1)]),
            ("zero after zero", "0", ("0",), []),
            ("digits into empty", "", ("0", "5"), [("0", 1), ("5", 1)]),
            ("zeros trimmed after delete", "5002", ("home", "delete", "end"), [("002", 0), ("2", 1)]),
        )
        for label, text, keys, expected in cases:
            with self.subTest(case=label):
                e = urwid.IntEdit("", text)
                seen: list[tuple[str, int]] = []
                urwid.connect_signal(e, "postchange", record, user_args=[seen])
                for key in keys:
                    self.assertIsNone(e.keypress((10,), key))
                self.assertEqual(seen, expected)

    def test_keypress_unhandled_passthrough(self) -> None:
        e = urwid.IntEdit()
        self.assertEqual(e.keypress((10,), "shift f1"), "shift f1")

    def test_overwrite_strips_leading_zeros(self) -> None:
        """A digit typed over another goes through the rule for inserted ones: zeros before the cursor go."""
        e = urwid.IntEdit("", 305)
        e.overwrite = True
        e.set_edit_pos(0)
        self.assertIsNone(e.keypress((10,), "0"))
        self.assertEqual(("05", 0), (e.edit_text, e.edit_pos))
        self.assertIsNone(e.keypress((10,), "9"))
        self.assertEqual(("95", 1), (e.edit_text, e.edit_pos))

    def test_value(self) -> None:
        e = urwid.IntEdit()
        e.keypress((10,), "5")
        e.keypress((10,), "1")
        self.assertEqual(e.value(), 51)

    def test_keypress_refuses_digits_beyond_int_limit(self) -> None:
        """Typing stops at the int digit limit, so value() still converts the text."""
        e = urwid.IntEdit("", "1" * 9)
        with mock.patch.object(sys, "get_int_max_str_digits", return_value=10):
            self.assertIsNone(e.keypress((20,), "2"))
            self.assertEqual(e.keypress((20,), "3"), "3")
        self.assertEqual(e.edit_text, "1" * 9 + "2")
        self.assertEqual(e.value(), 1111111112)

    def test_keypress_without_int_limit(self) -> None:
        """A limit of 0 accepts digits without bound."""
        e = urwid.IntEdit("", "1" * 9)
        with mock.patch.object(sys, "get_int_max_str_digits", return_value=0):
            self.assertIsNone(e.keypress((20,), "2"))
        self.assertEqual(e.edit_text, "1" * 9 + "2")

    def test_keypress_replaces_highlight_at_int_limit(self) -> None:
        """A digit replacing a highlighted range is accepted when the result stays within the limit."""
        e = urwid.IntEdit("", "1" * 10)
        e.highlight = (0, 2)
        with mock.patch.object(sys, "get_int_max_str_digits", return_value=10):
            self.assertIsNone(e.keypress((20,), "2"))
        self.assertEqual(e.edit_text, "2" + "1" * 8)

    def test_completion_with_leading_zeros_keeps_cycling(self) -> None:
        """Candidates are held without the leading zeros keypress() removes, so the cycle goes on."""
        completer = mock.Mock(return_value=[("007", 3), ("0042", 4)])
        e = urwid.IntEdit("", 1)
        e.text_completer = completer
        seen = []
        for _key in range(3):
            self.assertIsNone(e.keypress((10,), "tab"))
            seen.append((e.edit_text, e.edit_pos))
        self.assertEqual(seen, [("7", 1), ("42", 2), ("1", 1)])
        completer.assert_called_once_with("1", 1)

    def test_completion_from_text_with_leading_zeros_keeps_cycling(self) -> None:
        """A cycle started from text set with leading zeros returns to it without them, and goes on."""
        completer = mock.Mock(return_value=[("10", 2), ("20", 2)])
        e = urwid.IntEdit()
        e.set_edit_text("007")
        e.set_edit_pos(3)
        e.text_completer = completer
        seen = []
        for _key in range(4):
            self.assertIsNone(e.keypress((10,), "tab"))
            seen.append((e.edit_text, e.edit_pos))
        self.assertEqual(seen, [("10", 2), ("20", 2), ("7", 1), ("10", 2)])
        completer.assert_called_once_with("007", 3)

    def test_value_empty(self) -> None:
        e = urwid.IntEdit()
        self.assertEqual(e.value(), 0)


if __name__ == "__main__":
    unittest.main()
