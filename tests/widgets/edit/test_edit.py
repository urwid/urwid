from __future__ import annotations

import typing
import unittest
from unittest import mock

import urwid
import urwid.testing
from tests.widgets.edit.util import FAMILY
from urwid.command_map import Command
from urwid.util import set_temporary_encoding


class GutterEdit(urwid.Edit):
    """Edit drawn right of a gutter, mapping cursor coordinates through overridden methods."""

    gutter = 2

    def get_cursor_coords(self, size: tuple[int]) -> tuple[int, int] | None:
        (maxcol,) = size
        coords = super().get_cursor_coords((maxcol - self.gutter,))
        return None if coords is None else (coords[0] + self.gutter, coords[1])

    def move_cursor_to_coords(self, size: tuple[int], x: int | str, y: int) -> bool:
        (maxcol,) = size
        if isinstance(x, int):
            x -= self.gutter
        return super().move_cursor_to_coords((maxcol - self.gutter,), x, y)


class EditBasicsTest(unittest.TestCase):
    def test_selectable(self) -> None:
        self.assertTrue(urwid.Edit().selectable())

    def test_sizing(self) -> None:
        self.assertEqual(urwid.Edit().sizing(), frozenset([urwid.FLOW]))

    def test_mask_property(self) -> None:
        edit = urwid.Edit("pw: ", "secret", mask="*")
        self.assertEqual(edit.mask, "*")
        self.assertEqual(urwid.testing.render_text(edit, (10,)), ["pw: ******"])
        edit.mask = None
        self.assertIsNone(edit.mask)
        self.assertEqual(urwid.testing.render_text(edit, (10,)), ["pw: secret"])
        edit.set_mask("#")
        self.assertEqual(edit.mask, "#")
        self.assertEqual(urwid.testing.render_text(edit, (10,)), ["pw: ######"])
        self.assertIsNone(urwid.Edit().mask)

    def test_mask_bytes_caption(self) -> None:
        """A str mask hides the text of an Edit with a bytes caption."""
        edit = urwid.Edit(b"pw: ", b"secret", mask="*")
        self.assertEqual(edit.get_text(), (b"pw: ******", []))
        self.assertEqual(urwid.testing.render_text(edit, (10,)), ["pw: ******"])
        edit.keypress((10,), "backspace")
        self.assertEqual(edit.edit_text, b"secre")
        self.assertEqual(urwid.testing.render_text(edit, (10,)), ["pw: ***** "])
        edit.set_mask("#")
        self.assertEqual(edit.mask, "#")
        self.assertEqual(urwid.testing.render_text(edit, (10,)), ["pw: ##### "])

    def test_get_text_masked(self) -> None:
        e = urwid.Edit("pw:", "secret", mask="*")
        self.assertEqual(e.get_text(), ("pw:******", []))

    def test_repr_masked_hides_text(self) -> None:
        """repr() of a masked Edit shows the mask, never the text."""
        e = urwid.Edit("pw: ", "hunter2", mask="*")
        self.assertEqual(repr(e), "<Edit selectable flow widget '*******' caption='pw: ' edit_pos=7 mask='*'>")

    def test_insert_text_result_error_masked_hides_text(self) -> None:
        """The ValueError raised for a masked Edit does not carry the text."""
        e = urwid.Edit("", "hunter2", mask="*")
        e._edit_text = b"hunter2"
        with self.assertRaises(ValueError) as ctx:
            e.insert_text_result("x")
        self.assertNotIn("hunter2", str(ctx.exception))

    def test_valid_char_rejects_control_characters(self) -> None:
        """Control characters, which render as '?' but count as zero columns, are refused."""
        e = urwid.Edit()
        for ch in ("\x00", "\x1b", "\x7f", "\x80", "\x9b", "\x9f"):
            with self.subTest(ch=ch):
                self.assertFalse(e.valid_char(ch))
                self.assertEqual(e.keypress((20,), ch), ch)
        self.assertEqual(e.edit_text, "")
        for ch in (" ", "a", "~", "\xa0", "\xe9", "\u044f"):
            with self.subTest(ch=ch):
                self.assertTrue(e.valid_char(ch))

    def test_valid_char_bytes(self) -> None:
        """A byte is refused only when it is a C0 control or DEL: 0x80-0xff are letters in KOI8-R."""
        e = urwid.Edit(b"", b"")
        with set_temporary_encoding("koi8-r"):
            for ch in (b"\x00", b"\x1f", b"\x7f"):
                with self.subTest(ch=ch):
                    self.assertFalse(e.valid_char(ch))
            for ch in (b" ", b"a", b"\x80", b"\x9f", b"\xbf", b"\xff"):
                with self.subTest(ch=ch):
                    self.assertTrue(e.valid_char(ch))

    def test_text_property(self) -> None:
        e = urwid.Edit("Y/n? ", "yes")
        self.assertEqual(e.text, "Y/n? yes")

    def test_attrib_property(self) -> None:
        e = urwid.Edit(("bold", "cap "), "text")
        self.assertEqual(e.attrib, [("bold", 4)])

    def test_set_align_mode(self) -> None:
        e = urwid.Edit()
        e.set_align_mode(urwid.RIGHT)
        self.assertEqual(e.align, urwid.RIGHT)

    def test_set_wrap_mode(self) -> None:
        e = urwid.Edit()
        e.set_wrap_mode(urwid.CLIP)
        self.assertEqual(e.wrap, urwid.CLIP)

    def test_set_layout(self) -> None:
        e = urwid.Edit("", "hello world", wrap="space")
        e.set_layout(urwid.CENTER, urwid.CLIP)
        self.assertEqual(e.align, urwid.CENTER)
        self.assertEqual(e.wrap, urwid.CLIP)

    def test_layout_property(self) -> None:
        e = urwid.Edit()
        self.assertIs(e.layout, e._w.layout)

    def test_set_caption(self) -> None:
        e = urwid.Edit("")
        e.set_caption("cap1")
        self.assertEqual(e.caption, "cap1")
        e.set_caption(("bold", "cap2"))
        self.assertEqual(e.caption, "cap2")
        self.assertEqual(e.attrib, [("bold", 4)])

    def test_normalize_to_caption_bytes_caption(self) -> None:
        e = urwid.Edit(b"cap: ", b"")
        e.insert_text("hi")
        self.assertEqual(e.edit_text, b"hi")

    def test_normalize_to_caption_str_caption(self) -> None:
        e = urwid.Edit("cap: ", "")
        e.insert_text(b"hi")
        self.assertEqual(e.edit_text, "hi")

    def test_get_pref_col_cached(self) -> None:
        size = (10,)
        e = urwid.Edit("", "word")
        e.keypress(size, "left")
        self.assertEqual(e.get_pref_col(size), 3)
        # Same maxcol as last time: hits the cached pref_col_maxcol branch.
        self.assertEqual(e.get_pref_col(size), 3)

    def test_insert_text_result_with_highlight(self) -> None:
        e = urwid.Edit("", "hello world")
        e.highlight = (0, 5)
        result_text, result_pos = e.insert_text_result("HI")
        self.assertEqual(result_text, "HI world")
        self.assertEqual(result_pos, 2)

    def test_insert_text_result_raises_value_error(self) -> None:
        e = urwid.Edit("", "hi")
        # Force a type mismatch between edit_text and the inserted text so the
        # concatenation in insert_text_result() raises, which is re-raised as ValueError.
        e._edit_text = b"hi"
        with self.assertRaises(ValueError):
            e.insert_text_result("x")

    def test_keypress_encodes_str_key_for_bytes_caption(self) -> None:
        e = urwid.Edit(b"cap: ", b"")
        e.keypress((20,), "x")
        self.assertEqual(e.edit_text, b"x")

    def test_keypress_left(self) -> None:
        e = urwid.Edit("", "word")
        e.keypress((20,), "left")
        self.assertEqual(e.edit_pos, 3)

    def test_keypress_left_at_start(self) -> None:
        e = urwid.Edit("", "word", edit_pos=0)
        self.assertEqual(e.keypress((20,), "left"), "left")

    def test_keypress_right(self) -> None:
        e = urwid.Edit("", "word", edit_pos=0)
        e.keypress((20,), "right")
        self.assertEqual(e.edit_pos, 1)

    def test_keypress_right_at_end(self) -> None:
        e = urwid.Edit("", "word")
        self.assertEqual(e.keypress((20,), "right"), "right")

    def test_keypress_down(self) -> None:
        e = urwid.Edit("", "one\ntwo", multiline=True, edit_pos=1)
        e.keypress((20,), "down")
        self.assertEqual(e.edit_pos, 5)

    def test_keypress_up(self) -> None:
        e = urwid.Edit("", "one\ntwo", multiline=True, edit_pos=5)
        e.keypress((20,), "up")
        self.assertEqual(e.edit_pos, 1)

    def test_keypress_up_out_of_bounds_returns_key(self) -> None:
        e = urwid.Edit("", "word")
        self.assertEqual(e.keypress((20,), "up"), "up")

    def test_keypress_tab_allowed(self) -> None:
        e = urwid.Edit("", "", allow_tab=True)
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, " " * 8)

    def test_keypress_tab_expanded_to_next_stop(self) -> None:
        e = urwid.Edit("", "abc", allow_tab=True)
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, "abc     ")

    def test_keypress_tab_expanded_from_selection_start(self) -> None:
        e = urwid.Edit("", "abc", allow_tab=True, allow_select=True, edit_pos=1)
        e.keypress((20,), "shift right")
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, "a       c")
        self.assertEqual(e.edit_pos, 8)

    def test_keypress_tab_replacing_multiline_selection(self) -> None:
        e = urwid.Edit("", "中文\nx", multiline=True, allow_tab=True)
        e.highlight = (2, 4)
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, "中文    ")

    def test_keypress_tab_expanded_by_rendered_width(self) -> None:
        # "中文" is 2 characters, but 4 screen columns
        e = urwid.Edit("", "中文", allow_tab=True)
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, "中文    ")

    def test_keypress_tab_expanded_after_zwj_sequence(self) -> None:
        # 3 code points joined by ZWJ, 2 screen columns
        e = urwid.Edit("", "👩‍💻", allow_tab=True)
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, "👩‍💻      ")

    def test_keypress_tab_expanded_from_line_start(self) -> None:
        e = urwid.Edit("", "abc\nd", multiline=True, allow_tab=True)
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, "abc\nd       ")

    def test_keypress_tab_expanded_after_tab_character(self) -> None:
        e = urwid.Edit("", "a\tbc", allow_tab=True)
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, "a\tbc      ")

    def test_keypress_tab_expanded_with_layout_tab_stops(self) -> None:
        e = urwid.Edit("", "a", allow_tab=True, layout=urwid.StandardTextLayout(tab_stops=(3,)))
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, "a  ")

    def test_keypress_tab_expanded_with_custom_layout(self) -> None:
        class CustomLayout(urwid.TextLayout):
            def layout(self, text: str, width: int, align: str, wrap: str) -> list[list[tuple[int, int, int]]]:
                return [[(len(text), 0, len(text))]] if text else [[]]

        e = urwid.Edit("", "ab", allow_tab=True, layout=CustomLayout())
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, "ab      ")

    def test_keypress_tab_expanded_to_zero_width(self) -> None:
        e = urwid.Edit("", "ab", allow_tab=True, layout=urwid.StandardTextLayout(tab_stop_every=0))
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, "ab")

    def test_keypress_tab_expanded_bytes(self) -> None:
        e = urwid.Edit(b"", b"ab", allow_tab=True)
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, b"ab      ")

    def test_keypress_tab_character(self) -> None:
        e = urwid.Edit("", "ab", allow_tab=True, edit_pos=1, expand_tabs=False)
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, "a\tb")
        self.assertEqual(e.edit_pos, 2)
        self.assertEqual(e.get_cursor_coords((20,)), (8, 0))

    def test_keypress_tab_character_bytes(self) -> None:
        e = urwid.Edit(b"", b"", allow_tab=True, expand_tabs=False)
        e.keypress((20,), "tab")
        self.assertEqual(e.edit_text, b"\t")

    def test_keypress_tab_not_allowed(self) -> None:
        e = urwid.Edit("", "")
        self.assertEqual(e.keypress((20,), "tab"), "tab")


class EditKeypressTest(unittest.TestCase):
    def test_keypress_max_length(self) -> None:
        """A key that would make the text longer than max_length inserts nothing and is returned."""
        tab = {"allow_tab": True}
        cases: tuple[
            tuple[str, str | bytes, str, dict[str, typing.Any], tuple[str, ...], tuple[str | None, ...], str | bytes],
            ...,
        ] = (
            ("typed past the limit", "", "", {"max_length": 3}, ("a", "b", "c", "d"), (None, None, None, "d"), "abc"),
            ("code points", "", "", {"max_length": 3}, ("A", "界", "🙂", "x"), (None, None, None, "x"), "A界🙂"),
            ("bytes caption", b"", "", {"max_length": 3}, ("a", "b", "é", "c"), (None, None, "é", None), b"abc"),
            ("expanded tab", "", "ab", {"max_length": 3, **tab}, ("tab",), ("tab",), "ab"),
            (
                "tab character",
                "",
                "a",
                {"max_length": 2, **tab, "expand_tabs": False},
                ("tab", "tab"),
                (None, "tab"),
                "a\t",
            ),
            ("multiline enter", "", "ab", {"max_length": 2, "multiline": True}, ("enter",), ("enter",), "ab"),
            (
                "bytes enter",
                b"",
                "",
                {"max_length": 2, "multiline": True},
                ("a", "enter", "enter"),
                (None, None, "enter"),
                b"a\n",
            ),
            ("full, then shortened", "", "ab", {"max_length": 2}, ("x", "backspace", "x"), ("x", None, None), "ax"),
            ("zero", "", "", {"max_length": 0}, ("a",), ("a",), ""),
            ("no limit", "", "", {"max_length": None}, ("a", "b"), (None, None), "ab"),
        )
        for label, caption, text, kwargs, keys, returned, expected in cases:
            with self.subTest(case=label):
                e = urwid.Edit(caption, text, **kwargs)
                self.assertEqual(tuple(e.keypress((20,), key) for key in keys), returned)
                self.assertEqual(e.edit_text, expected)

    def test_keypress_max_length_replaces_highlight(self) -> None:
        """At the limit, a key replacing a highlighted range is inserted, and a refused key keeps the highlight."""
        e = urwid.Edit("", "abc", max_length=3)
        e.highlight = (0, 2)
        self.assertIsNone(e.keypress((20,), "x"))
        self.assertEqual(e.edit_text, "xc")

        e = urwid.Edit("", "abc", max_length=3, allow_tab=True)
        e.highlight = (0, 1)
        self.assertEqual(e.keypress((20,), "tab"), "tab")
        self.assertEqual((e.edit_text, e.highlight), ("abc", (0, 1)))

    def test_max_length_limits_all_text(self) -> None:
        """Text longer than max_length is refused from every source, leaving the text and signals untouched."""
        changes: list[str] = []

        def record(edit: urwid.Edit, new: str) -> None:
            changes.append(new)

        e = urwid.Edit("", "ab", max_length=2)
        urwid.connect_signal(e, "change", record)
        with self.assertRaises(ValueError):
            e.set_edit_text("abc")
        with self.assertRaises(ValueError):
            e.insert_text("c")
        self.assertEqual((e.edit_text, e.edit_pos, changes), ("ab", 2, []))

        with self.assertRaises(ValueError):
            urwid.Edit("", "abc", max_length=2)
        with self.assertRaises(ValueError):
            urwid.Edit(max_length=-1)
        with self.assertRaises(ValueError):
            e.max_length = -1
        with self.assertRaises(ValueError):
            e.max_length = 1
        self.assertEqual(e.max_length, 2)
        e.max_length = None
        e.set_edit_text("abcd")
        self.assertEqual(e.edit_text, "abcd")

    def test_keypress_enter_multiline(self) -> None:
        e = urwid.Edit("", "ab", multiline=True, edit_pos=1)
        e.keypress((20,), "enter")
        self.assertEqual(e.edit_text, "a\nb")

    def test_keypress_enter_not_multiline(self) -> None:
        e = urwid.Edit("", "ab")
        self.assertEqual(e.keypress((20,), "enter"), "enter")

    def test_submit_signal(self) -> None:
        """A single-line Edit sends "submit" on enter and still returns the key; a multiline one does not."""
        submitted: list[tuple[urwid.Edit, str]] = []
        e = urwid.Edit("", "ab")
        urwid.connect_signal(e, "submit", lambda edit, text: submitted.append((edit, text)))
        self.assertEqual(e.keypress((20,), "enter"), "enter")
        self.assertEqual(e.keypress((20,), "esc"), "esc")
        self.assertEqual(submitted, [(e, "ab")])

        m = urwid.Edit("", "ab", multiline=True)
        urwid.connect_signal(m, "submit", lambda edit, text: submitted.append((edit, text)))
        m.keypress((20,), "enter")
        self.assertEqual(submitted, [(e, "ab")])

        i = urwid.IntEdit("", 12)
        urwid.connect_signal(i, "submit", lambda edit, text: submitted.append((edit, text)))
        self.assertEqual(i.keypress((20,), " "), " ")
        self.assertEqual(i.keypress((20,), "enter"), "enter")
        self.assertEqual(submitted, [(e, "ab"), (i, "12")])

        r = urwid.Edit("", "ab")
        r._command_map = urwid.CommandMap()
        r._command_map["enter"] = Command.MAX_LEFT
        urwid.connect_signal(r, "submit", lambda edit, text: submitted.append((edit, text)))
        self.assertIsNone(r.keypress((20,), "enter"))
        self.assertEqual(r.edit_pos, 0)
        self.assertEqual(submitted, [(e, "ab"), (i, "12")])

    def test_cancel_signal(self) -> None:
        """An Edit sends "cancel" on a key mapped to 'menu' and still returns the key, multiline or not."""
        cancelled: list[tuple[urwid.Edit, str]] = []
        e = urwid.Edit("", "ab")
        urwid.connect_signal(e, "cancel", lambda edit, text: cancelled.append((edit, text)))
        self.assertEqual(e.keypress((20,), "enter"), "enter")
        self.assertEqual(e.keypress((20,), "esc"), "esc")
        self.assertEqual(cancelled, [(e, "ab")])

        m = urwid.Edit("", "a\nb", multiline=True)
        urwid.connect_signal(m, "cancel", lambda edit, text: cancelled.append((edit, text)))
        self.assertEqual(m.keypress((20,), "esc"), "esc")
        self.assertEqual(cancelled, [(e, "ab"), (m, "a\nb")])

        r = urwid.Edit("", "ab")
        r._command_map = urwid.CommandMap()
        r._command_map["esc"] = Command.MAX_LEFT
        r._command_map["f10"] = Command.MENU
        urwid.connect_signal(r, "cancel", lambda edit, text: cancelled.append((edit, text)))
        self.assertIsNone(r.keypress((20,), "esc"))
        self.assertEqual(r.keypress((20,), "f10"), "f10")
        self.assertEqual(cancelled, [(e, "ab"), (m, "a\nb"), (r, "ab")])

    def test_set_edit_text_edit_pos(self) -> None:
        """edit_pos is set, clipped, before "postchange"; None keeps the current position clipped to the text."""
        positions: list[int] = []
        e = urwid.Edit("", "hello", edit_pos=4)
        urwid.connect_signal(e, "postchange", lambda edit, old: positions.append(edit.edit_pos))
        e.set_edit_text("hi")
        e.set_edit_text("hello world", edit_pos=11)
        e.set_edit_text("abc", edit_pos=10)
        e.set_edit_text("abcdef")
        self.assertEqual(positions, [2, 11, 3, 3])

    def test_keypress_postchange_sees_new_edit_pos(self) -> None:
        """Every editing key has moved the cursor before "postchange", also with a set_edit_text(text) override."""

        class TextOnlyEdit(urwid.Edit):
            """An Edit subclass overriding set_edit_text(text) without the edit_pos keyword."""

            def set_edit_text(self, text: str) -> None:  # type: ignore[override]  # no edit_pos keyword
                super().set_edit_text(text)

        def record(seen: list[tuple[str, int]], edit: urwid.Edit, old: str) -> None:
            seen.append((edit.edit_text, edit.edit_pos))

        cm = urwid.CommandMap()
        cm.bind(Command.DELETE_WORD_LEFT, "ctrl w")
        cm.bind(Command.DELETE_WORD_RIGHT, "meta d")
        cm.bind(Command.DELETE_TO_LINE_START, "ctrl u")
        cm.bind(Command.DELETE_TO_LINE_END, "ctrl k")
        cm.bind(Command.LINE_START, "ctrl a")
        cm.bind(Command.LINE_END, "ctrl e")
        cm.bind(Command.DELETE_SPACE_WORD_LEFT, "meta w")
        cm.bind(Command.DELETE_RIGHT, "ctrl d")
        cases = (
            ("insert", "ab", 1, None, "X", "aXb", 2),
            ("insert over highlight", "hello", 5, (1, 4), "X", "hXo", 2),
            ("backspace", "abcd", 2, None, "backspace", "acd", 1),
            ("backspace highlight", "hello", 5, (1, 4), "backspace", "ho", 1),
            ("delete", "abc", 1, None, "delete", "ac", 1),
            ("delete highlight", "hello", 0, (1, 4), "delete", "ho", 1),
            ("delete word left", "foo bar baz", 7, None, "ctrl w", "foo  baz", 4),
            ("delete word right", "foo bar baz", 3, None, "meta d", "foo baz", 3),
            ("delete to line start", "foo bar baz", 7, None, "ctrl u", " baz", 0),
            ("delete to line end", "foo bar baz", 3, None, "ctrl k", "foo", 3),
        )
        for cls in (urwid.Edit, TextOnlyEdit):
            for label, text, pos, highlight, key, expected_text, expected_pos in cases:
                with self.subTest(cls=cls.__name__, case=label):
                    e = cls("", text, edit_pos=pos)
                    e._command_map = cm
                    e.highlight = highlight
                    seen: list[tuple[str, int]] = []
                    urwid.connect_signal(e, "postchange", record, user_args=[seen])
                    self.assertIsNone(e.keypress((20,), key))
                    self.assertEqual(seen, [(expected_text, expected_pos)])
                    self.assertEqual(e.edit_pos, expected_pos)

    def test_keypress_keeps_cursor_moved_by_postchange_handler(self) -> None:
        """A "postchange" handler that moves the cursor, directly or by a nested key, keeps its position."""

        def move_home(edit: urwid.Edit, old: str) -> None:
            edit.set_edit_pos(0)

        def type_b_after_a(edit: urwid.Edit, old: str) -> None:
            if edit.edit_text == "a":
                edit.keypress((20,), "b")

        moved = urwid.Edit("", "ab")
        urwid.connect_signal(moved, "postchange", move_home)
        moved.keypress((20,), "x")
        self.assertEqual((moved.edit_text, moved.edit_pos), ("abx", 0))

        nested = urwid.Edit()
        urwid.connect_signal(nested, "postchange", type_b_after_a)
        nested.keypress((20,), "a")
        self.assertEqual((nested.edit_text, nested.edit_pos), ("ab", 2))

    def test_keypress_moves_cursor_through_set_edit_pos_override(self) -> None:
        """An editing key moves the cursor through an overridden set_edit_pos(), before "postchange"."""

        class RecordingEdit(urwid.Edit):
            """An Edit subclass recording every set_edit_pos() call with the text it was made for."""

            def __init__(self, edit_text: str) -> None:
                self.moves: list[tuple[str, int]] = []
                super().__init__("", edit_text)

            def set_edit_pos(self, pos: int) -> None:
                self.moves.append((self.edit_text, pos))
                super().set_edit_pos(pos)

        def count_moves(edit: RecordingEdit, old: str) -> None:
            seen.append(len(edit.moves))

        e = RecordingEdit("ab")
        seen: list[int] = []
        urwid.connect_signal(e, "postchange", count_moves)
        e.moves.clear()
        e.keypress((20,), "x")
        e.keypress((20,), "backspace")
        self.assertEqual(e.moves, [("abx", 3), ("ab", 2)])
        self.assertEqual(seen, [1, 2])

    def test_move_cursor_to_coords_through_set_edit_pos_override(self) -> None:
        """Up, down, home, end and a mouse click move the cursor through an overridden set_edit_pos()."""

        class RecordingEdit(urwid.Edit):
            """An Edit subclass recording every set_edit_pos() call."""

            def __init__(self) -> None:
                self.moves: list[int] = []
                super().__init__("", "one\ntwo\nthree", multiline=True, edit_pos=5)
                self.moves.clear()

            def set_edit_pos(self, pos: int) -> None:
                self.moves.append(pos)
                super().set_edit_pos(pos)

        for key, expected in (("up", 1), ("down", 9), ("home", 4), ("end", 7)):
            with self.subTest(key=key):
                e = RecordingEdit()
                self.assertIsNone(e.keypress((20,), key))
                self.assertEqual(e.moves, [expected])
                self.assertEqual(e.edit_pos, expected)

        e = RecordingEdit()
        self.assertTrue(e.mouse_event((20,), "mouse press", 1, 2, 2, True))
        self.assertEqual(e.moves, [10])
        self.assertEqual(e.edit_pos, 10)

    def test_set_edit_text_moves_cursor_through_set_edit_pos_override(self) -> None:
        """set_edit_text(edit_pos=) and a cursor clipped to a shorter text call the set_edit_pos() override."""

        class RecordingEdit(urwid.Edit):
            """An Edit subclass recording every set_edit_text() and set_edit_pos() call."""

            def __init__(self) -> None:
                self.calls: list[tuple[str, str | int]] = []
                super().__init__("", "hello")
                self.calls.clear()

            def set_edit_text(self, text: str, *, edit_pos: int | None = None) -> None:
                self.calls.append(("text", text))
                super().set_edit_text(text, edit_pos=edit_pos)

            def set_edit_pos(self, pos: int) -> None:
                self.calls.append(("pos", pos))
                super().set_edit_pos(pos)

        cases = (
            ("set_edit_text edit_pos", lambda e: e.set_edit_text("abc", edit_pos=1), [("text", "abc"), ("pos", 1)]),
            ("set_edit_text clips", lambda e: e.set_edit_text("a"), [("text", "a"), ("pos", 1)]),
        )
        for label, write, expected in cases:
            with self.subTest(case=label):
                e = RecordingEdit()
                write(e)
                self.assertEqual(e.calls, expected)

    def test_edit_pos_signal(self) -> None:
        """Send "edit_pos" with the old and the new position for each cursor move.

        A text change sends it before "postchange", and a write that keeps the position sends nothing.
        """
        cm = urwid.CommandMap()
        cm.bind(Command.UNDO, "ctrl _")
        e = urwid.Edit("", "hello", edit_pos=5, undo_limit=10)
        e._command_map = cm
        seen: list[object] = []
        urwid.connect_signal(e, "edit_pos", lambda _w, old, new: seen.append((old, new)))
        urwid.connect_signal(e, "postchange", lambda w, _old: seen.append(("postchange", w.edit_pos)))
        steps = (
            ("left", lambda: e.keypress((20,), "left"), [(5, 4)]),
            ("typed", lambda: e.keypress((20,), "x"), [(4, 5), ("postchange", 5)]),
            ("undo", lambda: e.keypress((20,), "ctrl _"), [(5, 4), ("postchange", 4)]),
            ("same position", lambda: e.set_edit_pos(4), []),
            ("clipped by a shorter text", lambda: e.set_edit_text("hi"), [(4, 2), ("postchange", 2)]),
            ("offset kept by a longer text", lambda: e.set_edit_text("hiya"), [("postchange", 2)]),
            ("explicit position", lambda: e.set_edit_text("hey", edit_pos=0), [(2, 0), ("postchange", 0)]),
            ("property", lambda: setattr(e, "edit_pos", 9), [(0, 3)]),
            ("mouse", lambda: e.mouse_event((20,), "mouse press", 1, 1, 0, True), [(3, 1)]),
        )
        for label, step, expected in steps:
            with self.subTest(step=label):
                seen.clear()
                step()
                self.assertEqual(seen, expected)

    def test_keypress_cursor_after_set_edit_text_override_moves_it(self) -> None:
        """An editing key leaves the cursor at the edit when a set_edit_text() override moves it after the base call."""

        class CursorToEndEdit(urwid.Edit):
            """An Edit subclass whose set_edit_text() puts the cursor at the end unless a position is given."""

            def set_edit_text(self, text: str, edit_pos: int | None = None) -> None:
                super().set_edit_text(text)
                self.set_edit_pos(edit_pos or len(text))

        for key, expected in (("X", ("abXcdef", 3)), ("backspace", ("acdef", 1))):
            with self.subTest(key=key):
                e = CursorToEndEdit("", "abcdef", edit_pos=2)
                self.assertIsNone(e.keypress((20,), key))
                self.assertEqual((e.edit_text, e.edit_pos), expected)

        e = CursorToEndEdit("", "ab", edit_pos=0)
        e.set_edit_text("abcd")
        self.assertEqual(e.edit_pos, 4)

    def test_keypress_cursor_kept_by_set_edit_text_called_from_handler(self) -> None:
        """A set_edit_text() call made by a "change" handler keeps its own cursor rule."""
        e = urwid.Edit("", "ab", edit_pos=1)
        calls: list[int] = []

        def on_change(edit: urwid.Edit, new_text: str) -> None:
            if not calls:
                calls.append(edit.edit_pos)
                edit.set_edit_text("zz")
                calls.append(edit.edit_pos)

        urwid.connect_signal(e, "change", on_change)
        e.keypress((20,), "X")
        self.assertEqual(calls, [1, 1])
        self.assertEqual((e.edit_text, e.edit_pos), ("aXb", 2))

    def test_keypress_rejected_by_set_edit_text_override(self) -> None:
        """A set_edit_text() override that raises leaves the text, the cursor and the next call unchanged."""

        class RejectingEdit(urwid.Edit):
            """An Edit subclass whose set_edit_text() refuses every text while reject is set."""

            reject = False

            def set_edit_text(self, text: str) -> None:  # type: ignore[override]  # no edit_pos keyword
                if self.reject:
                    raise ValueError(text)
                super().set_edit_text(text)

        e = RejectingEdit("", "ab", edit_pos=1)
        e.reject = True
        with self.assertRaises(ValueError):
            e.keypress((20,), "X")
        self.assertEqual((e.edit_text, e.edit_pos), ("ab", 1))
        e.reject = False
        e.set_edit_text("abc")
        self.assertEqual(e.edit_pos, 1)

    def test_subclass_with_own_keypress_helper(self) -> None:
        """A subclass helper named _keypress that calls the base keypress is not called back by it."""

        class HelperEdit(urwid.Edit):
            def keypress(self, size: tuple[int], key: str) -> str | None:  # type: ignore[override]
                return self._keypress(size, key)

            def _keypress(self, size: tuple[int], key: str) -> str | None:
                return None if key == "f2" else super().keypress(size, key)

        e = HelperEdit("", "ab")
        self.assertIsNone(e.keypress((20,), "x"))
        self.assertIsNone(e.keypress((20,), "f2"))
        self.assertEqual(e.edit_text, "abx")

    def test_keypress_readline_commands(self) -> None:
        """The readline commands move and delete by word and to the line ends, and return the key at a boundary."""
        cm = urwid.CommandMap()
        cm.bind(Command.WORD_LEFT, "meta b")
        cm.bind(Command.WORD_RIGHT, "meta f")
        cm.bind(Command.DELETE_WORD_LEFT, "ctrl w")
        cm.bind(Command.DELETE_WORD_RIGHT, "meta d")
        cm.bind(Command.DELETE_TO_LINE_START, "ctrl u")
        cm.bind(Command.DELETE_TO_LINE_END, "ctrl k")
        cm.bind(Command.LINE_START, "ctrl a")
        cm.bind(Command.LINE_END, "ctrl e")
        cm.bind(Command.DELETE_SPACE_WORD_LEFT, "meta w")
        cm.bind(Command.DELETE_RIGHT, "ctrl d")
        cases = (
            ("one, two", 8, "meta b", "one, two", 5, None),
            ("one, two", 5, "meta b", "one, two", 0, None),
            ("one, two", 0, "meta b", "one, two", 0, "meta b"),
            ("one, two", 0, "meta f", "one, two", 3, None),
            ("one, two", 3, "meta f", "one, two", 8, None),
            ("one, two", 8, "meta f", "one, two", 8, "meta f"),
            ("one, two  ", 10, "ctrl w", "one, ", 5, None),
            ("one, two", 3, "meta d", "one", 3, None),
            ("café au", 7, "meta b", "café au", 6, None),
            ("café au", 6, "meta b", "café au", 0, None),
            ("a ❤️ b", 5, "meta b", "a ❤️ b", 0, None),
            ("a ❤️ b", 6, "ctrl w", "a ❤️ ", 5, None),
            ("a ❤️", 4, "ctrl w", "", 0, None),
            ("one two", 1, "meta d", "o two", 1, None),
            ("one, two", 4, "meta d", "one,", 4, None),
            ("foo_bar baz", 0, "meta f", "foo_bar baz", 7, None),
            ("x foo_bar", 9, "ctrl w", "x ", 2, None),
            (b"x foo_bar", 9, "meta b", b"x foo_bar", 2, None),
            ("ab\ncd ef", 6, "ctrl u", "ab\nef", 3, None),
            ("ab\ncd ef", 3, "ctrl u", "ab\ncd ef", 3, "ctrl u"),
            ("ab\ncd\nef", 4, "ctrl k", "ab\nc\nef", 4, None),
            ("ab\ncd", 3, "ctrl k", "ab\n", 3, None),
            ("ab", 2, "ctrl k", "ab", 2, "ctrl k"),
            (b"one two", 7, "ctrl w", b"one ", 4, None),
            (b"ab\ncd", 4, "ctrl u", b"ab\nd", 3, None),
            # a wrapped line: the line commands go past the screen row, to the newline or the text edge
            ("alpha beta gamma delta epsilon", 23, "ctrl a", "alpha beta gamma delta epsilon", 0, None),
            ("alpha beta gamma delta epsilon", 3, "ctrl e", "alpha beta gamma delta epsilon", 30, None),
            ("ab\ncd\nef", 4, "ctrl a", "ab\ncd\nef", 3, None),
            ("ab\ncd\nef", 4, "ctrl e", "ab\ncd\nef", 5, None),
            ("ab\ncd\nef", 3, "ctrl a", "ab\ncd\nef", 3, "ctrl a"),
            ("ab\ncd\nef", 5, "ctrl e", "ab\ncd\nef", 5, "ctrl e"),
            ("ab\ncd\nef", 2, "ctrl e", "ab\ncd\nef", 2, "ctrl e"),
            (b"ab\ncd", 5, "ctrl a", b"ab\ncd", 3, None),
            (b"ab\ncd", 0, "ctrl e", b"ab\ncd", 2, None),
            # bash's ctrl w (unix-word-rubout) and ctrl d (delete-char) give the same results
            ("ls /usr/local/", 14, "meta w", "ls ", 3, None),
            ("ls /usr/local/  ", 16, "meta w", "ls ", 3, None),
            ("one, two", 4, "meta w", " two", 0, None),
            ("a\nb c", 3, "meta w", "a\n c", 2, None),
            ("  ", 2, "meta w", "", 0, None),
            ("ab", 0, "meta w", "ab", 0, "meta w"),
            (b"x \xc3\xa9t\xc3\xa9", 7, "meta w", b"x ", 2, None),
            ("abc", 1, "ctrl d", "ac", 1, None),
            ("abc", 3, "ctrl d", "abc", 3, "ctrl d"),
            ("a" + FAMILY + "b", 1, "ctrl d", "ab", 1, None),
        )
        for text, pos, key, expected_text, expected_pos, returned in cases:
            with self.subTest(text=text, pos=pos, key=key):
                e = urwid.Edit(b"" if isinstance(text, bytes) else "", text, multiline=True, edit_pos=pos)
                e._command_map = cm
                self.assertEqual(e.keypress((20,), key), returned)
                self.assertEqual((e.edit_text, e.edit_pos), (expected_text, expected_pos))

    def test_keypress_readline_word_bytes_wide_encoding(self) -> None:
        """A double-byte character is not split, even when its trail byte is an ASCII letter."""
        with set_temporary_encoding("big5"):
            e = urwid.Edit(b"", b"x \xa4\x41")
            e._command_map = urwid.CommandMap()
            e._command_map.bind(Command.DELETE_WORD_LEFT, "ctrl w")
            e.keypress((20,), "ctrl w")
            self.assertEqual((e.edit_text, e.edit_pos), (b"x ", 2))

    def test_keypress_readline_word_masked(self) -> None:
        """A masked text is one word, so the cursor does not reveal where the hidden text has spaces."""
        e = urwid.Edit("", "one two", mask="*", edit_pos=4)
        e._command_map = urwid.CommandMap()
        e._command_map.bind(Command.WORD_LEFT, "meta b")
        e._command_map.bind(Command.WORD_RIGHT, "meta f")
        e.keypress((20,), "meta f")
        self.assertEqual(e.edit_pos, 7)
        e.keypress((20,), "meta b")
        self.assertEqual(e.edit_pos, 0)
        e._command_map.bind(Command.DELETE_WORD_RIGHT, "meta d")
        e.keypress((20,), "meta d")
        self.assertEqual(e.edit_text, "")

    def test_readline_commands_unbound_by_default(self) -> None:
        """No key reaches the readline commands unless the application binds it."""
        e = urwid.Edit("", "one two")
        keys = (
            "ctrl a",
            "ctrl e",
            "ctrl u",
            "ctrl k",
            "ctrl w",
            "ctrl d",
            "meta b",
            "meta f",
            "meta d",
            "meta backspace",
        )
        for key in keys:
            with self.subTest(key=key):
                self.assertEqual(e.keypress((20,), key), key)
                self.assertEqual((e.edit_text, e.edit_pos), ("one two", 7))

    def test_readline_preset_on_shared_map(self) -> None:
        """With the preset on the shared map, ctrl a moves an Edit and leaves a ListBox focus where it is."""
        cm = urwid.CommandMap()
        cm.bind_readline()
        with mock.patch.object(urwid.Widget, "_command_map", cm):
            e = urwid.Edit("", "one two")
            self.assertIsNone(e.keypress((20,), "ctrl a"))
            self.assertEqual(e.edit_pos, 0)
            listbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.SelectableIcon(str(n)) for n in range(20)]))
            listbox.focus_position = 10
            self.assertEqual(listbox.keypress((10, 5), "ctrl a"), "ctrl a")
            self.assertEqual(listbox.focus_position, 10)

    def test_keypress_up_down_raises_when_pref_col_none(self) -> None:
        e = urwid.Edit("", "hello")

        def broken_get_pref_col(size: tuple[int]) -> None:
            return None

        e.get_pref_col = broken_get_pref_col  # type: ignore[method-assign]
        with self.assertRaises(ValueError):
            e.keypress((20,), "up")

    def test_keypress_backspace_with_highlight(self) -> None:
        e = urwid.Edit("", "hello world")
        e.highlight = (0, 6)
        e.keypress((20,), "backspace")
        self.assertEqual(e.edit_text, "world")
        self.assertIsNone(e.highlight)

    def test_keypress_backspace_at_start(self) -> None:
        e = urwid.Edit("", "hi", edit_pos=0)
        self.assertEqual(e.keypress((20,), "backspace"), "backspace")

    def test_keypress_backspace_removes_char(self) -> None:
        e = urwid.Edit("", "hi")
        e.keypress((20,), "backspace")
        self.assertEqual(e.edit_text, "h")

    def test_keypress_delete_with_highlight(self) -> None:
        e = urwid.Edit("", "hello world")
        e.highlight = (0, 6)
        e.keypress((20,), "delete")
        self.assertEqual(e.edit_text, "world")
        self.assertIsNone(e.highlight)

    def test_keypress_delete_at_end(self) -> None:
        e = urwid.Edit("", "hi", edit_pos=2)
        self.assertEqual(e.keypress((20,), "delete"), "delete")

    def test_keypress_delete_removes_char(self) -> None:
        e = urwid.Edit("", "hi", edit_pos=0)
        e.keypress((20,), "delete")
        self.assertEqual(e.edit_text, "i")

    def test_keypress_max_right(self) -> None:
        e = urwid.Edit("", "hello", edit_pos=0)
        e.keypress((20,), "end")
        self.assertEqual(e.edit_pos, 5)


class EditKeypressMovementTest(unittest.TestCase):
    def setUp(self):
        self.t1 = urwid.Edit(b"", "blah blah")
        self.t2 = urwid.Edit(b"stuff:", "blah blah")
        self.t3 = urwid.Edit(b"junk:\n", "blah blah\n\nbloo", 1)
        self.t4 = urwid.Edit("better:")

    def ktest(self, e, key, expected, pos, desc):
        got = e.keypress((12,), key)
        assert got == expected, f"{desc}.  got: {got!r} expected:{expected!r}"
        assert e.edit_pos == pos, f"{desc}. pos: {e.edit_pos!r} expected pos: {pos!r}"

    def test_vertical_keys_use_an_overridden_get_cursor_coords(self):
        for key, start, expected in (("up", 10, 3), ("down", 3, 10), ("home", 10, 7), ("end", 3, 6)):
            with self.subTest(key):
                edit = GutterEdit("", "abcdef\nabcdef")
                edit.set_edit_pos(start)
                self.assertIsNone(edit.keypress((10,), key))
                self.assertEqual(expected, edit.edit_pos)

    def test_keys_without_a_cursor_from_an_override(self):
        """A gutter as wide as the whole edit leaves no columns for the text, so there is no cursor to move from."""
        for key in ("up", "down", "home", "end"):
            with self.subTest(key):
                edit = GutterEdit("", "ab\ncd")
                edit.set_edit_pos(4)
                self.assertEqual(key, edit.keypress((2,), key))
                self.assertEqual(4, edit.edit_pos)

    def test_keys_at_zero_columns(self):
        """With no columns there is no cursor, and the keys that need one still work from the edit position."""
        for key, expected in (("up", "up"), ("down", "down"), ("home", None), ("end", None)):
            with self.subTest(key):
                edit = urwid.Edit("", "ab\ncd")
                edit.set_edit_pos(4)
                self.assertEqual(expected, edit.keypress((0,), key))

    def test1_left(self):
        self.t1.set_edit_pos(0)
        self.ktest(self.t1, "left", "left", 0, "left at left edge")

        self.ktest(self.t2, "left", None, 8, "left within text")

        self.t3.set_edit_pos(10)
        self.ktest(self.t3, "left", None, 9, "left after newline")

    def test2_right(self):
        self.ktest(self.t1, "right", "right", 9, "right at right edge")

        self.t2.set_edit_pos(8)
        self.ktest(self.t2, "right", None, 9, "right at right edge-1")
        self.t3.set_edit_pos(0)
        self.t3.keypress((12,), "right")
        assert self.t3.get_pref_col((12,)) == 1

    def test3_up(self):
        self.ktest(self.t1, "up", "up", 9, "up at top")
        self.t2.set_edit_pos(2)
        self.t2.keypress((12,), "left")
        assert self.t2.get_pref_col((12,)) == 7
        self.ktest(self.t2, "up", "up", 1, "up at top again")
        assert self.t2.get_pref_col((12,)) == 7
        self.t3.set_edit_pos(10)
        self.ktest(self.t3, "up", None, 0, "up at top+1")

    def test4_down(self):
        self.ktest(self.t1, "down", "down", 9, "down single line")
        self.t3.set_edit_pos(5)
        self.ktest(self.t3, "down", None, 10, "down line 1 to 2")
        self.ktest(self.t3, "down", None, 15, "down line 2 to 3")
        self.ktest(self.t3, "down", "down", 15, "down at bottom")

    def test_utf8_input(self):
        with set_temporary_encoding("utf-8"):
            self.t1.set_edit_text("")
            self.t1.keypress((12,), "û")
            self.assertEqual(self.t1.edit_text, "û".encode())
            self.t4.keypress((12,), "û")
            self.assertEqual(self.t4.edit_text, "û")


class EditOverwriteTest(unittest.TestCase):
    """Overwriting: typed text replaces the characters after the cursor, up to the end of the line."""

    def overwriting(self, text: str, pos: int, **kwargs: typing.Any) -> urwid.Edit:
        """Return an edit of *text* with the cursor at *pos*, overwriting, with Insert bound to toggle it."""
        e = urwid.Edit("", text, edit_pos=pos, overwrite=True, **kwargs)
        e._command_map = urwid.CommandMap()
        e._command_map.bind(Command.TOGGLE_OVERWRITE, "insert")
        return e

    def test_typed_text_replaces_up_to_the_line_end(self) -> None:
        """Each key replaces one character; a line break and a key past the text end are inserted."""
        e = self.overwriting("abc\ndef", 1, multiline=True)
        for key in "XYZ":
            self.assertIsNone(e.keypress((20,), key))
        self.assertEqual(("aXYZ\ndef", 4), (e.edit_text, e.edit_pos))
        self.assertIsNone(e.keypress((20,), "enter"))
        self.assertEqual("aXYZ\n\ndef", e.edit_text, "a line break is inserted")
        e.set_edit_pos(len(e.edit_text))
        e.keypress((20,), "!")
        self.assertEqual("aXYZ\n\ndef!", e.edit_text, "at the end of the text a key inserts")

    def test_what_is_inserted_instead(self) -> None:
        """A combining mark, a selection, a whole cluster and text with a line break."""
        for label, text, pos, inserted, highlight, expected in (
            ("a combining mark joins the character before", "abc", 1, "\N{COMBINING ACUTE ACCENT}", None, "a\u0301bc"),
            ("a selection is replaced as it is", "abcdef", 1, "X", (1, 4), "aXef"),
            ("a cluster replaces a whole cluster", "a\U0001f469\u200d\U0001f4bbb", 1, "Q", None, "aQb"),
            ("text with a line break", "abc", 1, "X\nY", None, "aX\nYbc"),
        ):
            with self.subTest(label):
                e = self.overwriting(text, pos, multiline=True)
                e.highlight = highlight
                e.insert_text(inserted)
                self.assertEqual(expected, e.edit_text)

    def test_bytes(self) -> None:
        """A bytes edit overwrites byte by byte."""
        e = urwid.Edit(b"", b"abc", edit_pos=1, overwrite=True)  # type: ignore[arg-type]
        e.insert_text(b"XY")  # type: ignore[arg-type]
        self.assertEqual((b"aXY", 3), (e.edit_text, e.edit_pos))

    def test_a_full_edit_still_overwrites(self) -> None:
        """Overwriting keeps the length, so an edit at max_length still takes keys over its text."""
        e = self.overwriting("1234", 0, max_length=4)
        self.assertIsNone(e.keypress((20,), "9"))
        self.assertEqual("9234", e.edit_text)
        e.set_edit_pos(4)
        self.assertEqual("5", e.keypress((20,), "5"), "past the end the key would make the text longer")

    def test_one_undo_step_per_run(self) -> None:
        """A run of overwriting keys is one undo step."""
        e = self.overwriting("abcd", 0, undo_limit=10)
        for key in "XY":
            e.keypress((20,), key)
        self.assertEqual("XYcd", e.edit_text)
        self.assertTrue(e.undo())
        self.assertEqual(("abcd", 0), (e.edit_text, e.edit_pos))

    def test_toggle_signal_and_cursor_shape(self) -> None:
        """The key switches the mode, the signal follows each change, and the cursor shows the mode."""
        e = self.overwriting("abc", 1)
        seen: list[bool] = []
        urwid.connect_signal(e, "overwrite", lambda _w, overwrite: seen.append(overwrite))
        self.assertEqual("block", e.render((10,), focus=True).cursor_shape)
        self.assertIsNone(e.keypress((10,), "insert"))
        self.assertEqual("bar", e.render((10,), focus=True).cursor_shape)
        self.assertIsNone(e.render((10,)).cursor_shape, "an unfocused edit has no cursor")
        plain = urwid.Edit("", "abc")
        self.assertIsNone(plain.render((10,), focus=True).cursor_shape, "no key switches it: the display's default")
        plain.overwrite = True
        self.assertEqual("block", plain.render((10,), focus=True).cursor_shape)
        e.overwrite = False
        e.overwrite = True
        self.assertEqual([False, True], seen, "sent once per change")
        e.keypress((10,), "X")
        self.assertEqual("aXc", e.edit_text)

    def test_yank_inserts(self) -> None:
        """The text a delete command put in the kill buffer comes back inserted, as readline yanks."""
        e = self.overwriting("hello world", 11, kill_buffer=[])
        e._command_map.bind_readline()
        self.assertIsNone(e.keypress((20,), "ctrl w"))
        e.set_edit_pos(0)
        self.assertIsNone(e.keypress((20,), "ctrl y"))
        self.assertEqual(("worldhello ", True), (e.edit_text, e.overwrite))

    def test_insert_is_unbound_by_default(self) -> None:
        """Without a binding Insert is returned, and the mode is off."""
        e = urwid.Edit("", "abc", edit_pos=1)
        self.assertEqual("insert", e.keypress((10,), "insert"))
        self.assertFalse(e.overwrite)
        self.assertIn("overwrite=True", repr(urwid.Edit(overwrite=True)))


if __name__ == "__main__":
    unittest.main()
