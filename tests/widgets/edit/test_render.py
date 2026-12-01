from __future__ import annotations

import itertools
import typing
import unittest

import urwid
import urwid.testing
from tests.widgets.edit.util import FAMILY, RI_S, RI_U
from urwid.util import set_temporary_encoding


class EditMouseRenderAndCursorTest(unittest.TestCase):
    def test_mouse_event_button1(self) -> None:
        e = urwid.Edit("", "words here")
        self.assertTrue(e.mouse_event((20,), "mouse press", 1, 2, 0, True))
        self.assertEqual(e.edit_pos, 2)

    def test_mouse_event_other_button(self) -> None:
        e = urwid.Edit("", "words here")
        self.assertFalse(e.mouse_event((20,), "mouse press", 2, 2, 0, True))

    def test_mouse_drag_and_release_need_a_press_on_the_edit(self) -> None:
        """A button 1 drag or release moves the cursor only after a press on the same Edit, whatever the modifiers."""
        cases = (
            ("press here", [("mouse press", 1, 2, 0)], 6, True),
            ("press with a modifier", [("ctrl mouse press", 1, 2, 0)], 6, True),
            ("no press", [], 0, False),
            ("press of another button", [("mouse press", 3, 2, 0)], 0, False),
            ("press, then focus lost", [("mouse press", 1, 2, 0), "unfocused render"], 2, False),
            ("press already released", [("mouse press", 1, 2, 0), ("mouse release", 1, 4, 0)], 4, False),
        )
        events = ("mouse drag", "mouse release", "meta mouse drag", "double mouse release")
        for (label, before, expected_pos, handled), event in itertools.product(cases, events):
            with self.subTest(case=label, event=event):
                e = urwid.Edit("", "words here", edit_pos=0)
                for step in before:
                    if step == "unfocused render":
                        e.render((20,), focus=False)
                    else:
                        e.mouse_event((20,), *step, True)
                self.assertEqual(e.mouse_event((20,), event, 1, 6, 0, True), handled)
                self.assertEqual(e.edit_pos, expected_pos)

    def test_mouse_drag_and_release_after_a_press_on_a_sibling(self) -> None:
        """A press on one Edit of a Pile, dragged and released over another, leaves the cursor of the other alone."""
        top, bottom = urwid.Edit("", "top text", edit_pos=0), urwid.Edit("", "bottom", edit_pos=0)
        pile = urwid.Pile([top, bottom])
        pile.mouse_event((20,), "mouse press", 1, 3, 1, True)
        pile.render((20,), focus=True)
        pile.mouse_event((20,), "mouse drag", 1, 4, 0, True)
        pile.mouse_event((20,), "mouse release", 1, 5, 0, True)
        self.assertEqual((top.edit_pos, bottom.edit_pos, pile.focus), (0, 3, bottom))

    def test_render(self) -> None:
        e = urwid.Edit("? ", "yes")
        canv = e.render((10,), focus=True)
        self.assertEqual(list(canv.text), [b"? yes     "])
        self.assertEqual(canv.cursor, (5, 0))

    def test_render_no_focus(self) -> None:
        e = urwid.Edit("? ", "yes")
        canv = e.render((10,), focus=False)
        self.assertIsNone(canv.cursor)

    def test_get_line_translation_shifts_view_left(self) -> None:
        e = urwid.Edit("", "a very long line of text", wrap=urwid.CLIP)
        e.set_edit_pos(len(e.edit_text))
        canv = e.render((5,), focus=True)
        self.assertEqual(canv.cursor[0], 4)

    def test_get_line_translation_shifts_view_right(self) -> None:
        e = urwid.Edit("", "a very long line of text", wrap=urwid.CLIP)
        e.set_edit_pos(len(e.edit_text))
        e.render((5,), focus=True)
        e.set_edit_pos(0)
        canv = e.render((5,), focus=True)
        self.assertEqual(canv.cursor[0], 0)

    def test_render_ellipsis_scrolls_to_cursor(self) -> None:
        """In focus, an ellipsis Edit clips and scrolls to the cursor; out of focus, it shows the ellipsis again."""
        with set_temporary_encoding("utf-8"):
            e = urwid.Edit("", "abcdefghij", wrap=urwid.ELLIPSIS)
            for pos, row in ((2, "abcde"), (7, "defgh"), (10, "ghij ")):
                with self.subTest(pos=pos):
                    e.set_edit_pos(pos)
                    canv = e.render((5,), focus=True)
                    self.assertEqual(canv.text, [row.encode()])
                    self.assertEqual(canv.cursor, (min(pos, 4), 0))
            self.assertEqual(e.render((5,)).text, ["abcd…".encode()])

            m = urwid.Edit("", "abcdefghij\nklmnopqrstu", multiline=True, wrap=urwid.ELLIPSIS, edit_pos=19)
            canv = m.render((5,), focus=True)
            self.assertEqual(canv.text, ["abcd…".encode(), b"opqrs"])
            self.assertEqual(canv.cursor, (4, 1))

        class FirstLineEllipsisLayout(urwid.StandardTextLayout):
            """A layout whose ellipsis mode shows the first line only, so it has fewer rows than clip."""

            def layout(
                self,
                text: str | bytes,
                width: int,
                align: typing.Literal["left", "center", "right"] | urwid.Align,
                wrap: typing.Literal["any", "space", "clip", "ellipsis"] | urwid.WrapMode,
            ) -> list[list[tuple[int, int, int | bytes] | tuple[int, int | None]]]:
                rows = super().layout(text, width, align, wrap)
                return rows[:1] if wrap == urwid.ELLIPSIS else rows

        f = urwid.Edit("", "ab\ncd", multiline=True, wrap=urwid.ELLIPSIS, layout=FirstLineEllipsisLayout())
        self.assertEqual(f.render((5,), focus=True).rows(), f.rows((5,), True))

    def test_edit_pos_snaps_to_grapheme_cluster_start(self) -> None:
        """A position set inside a grapheme cluster moves back to the cluster start."""
        for label, text, inside, start in (
            ("combining", "e\u0301x", 1, 0),
            ("flag", f"a{RI_U}{RI_S}b", 2, 1),
            ("zwj", f"a{FAMILY}b", 3, 1),
        ):
            with self.subTest(label):
                e = urwid.Edit("", text)
                e.set_edit_pos(inside)
                self.assertEqual(e.edit_pos, start)
                e.edit_pos = inside
                self.assertEqual(e.edit_pos, start)
                e.set_edit_text(text, edit_pos=inside)
                self.assertEqual(e.edit_pos, start)

    def test_typing_into_next_cluster_moves_cursor_past_it(self) -> None:
        """A typed code point that joins the cluster after the cursor leaves the cursor after that cluster."""
        e = urwid.Edit("", f"ab{RI_S}")
        e.keypress((20,), "left")
        self.assertEqual(e.insert_text_result(RI_U), (f"ab{RI_U}{RI_S}", 4))
        e.keypress((20,), RI_U)
        self.assertEqual((e.edit_text, e.edit_pos), (f"ab{RI_U}{RI_S}", 4))
        e.keypress((20,), "c")
        self.assertEqual(e.edit_text, f"ab{RI_U}{RI_S}c")

        e = urwid.Edit("", RI_S, edit_pos=1)
        e.insert_text(RI_U)
        self.assertEqual((e.edit_text, e.edit_pos), (f"{RI_S}{RI_U}", 2))

    def test_deleting_into_one_cluster_keeps_cursor_on_boundary(self) -> None:
        """Deleting the character between two regional indicators leaves the cursor before the flag they form."""
        for key, pos in (("backspace", 2), ("delete", 1)):
            with self.subTest(key):
                e = urwid.Edit("", f"{RI_U}x{RI_S}", edit_pos=pos)
                e.keypress((20,), key)
                self.assertEqual((e.edit_text, e.edit_pos), (f"{RI_U}{RI_S}", 0))
                e.keypress((20,), "c")
                self.assertEqual(e.edit_text, f"c{RI_U}{RI_S}")

    def test_mouse_click_on_wide_character(self) -> None:
        """A click on either half of a double-width character puts the cursor at its start."""
        for col in (2, 3):
            with self.subTest(col=col):
                e = urwid.Edit("", "ab日x")
                self.assertTrue(e.mouse_event((20,), "mouse press", 1, col, 0, True))
                self.assertEqual(e.edit_pos, 2)

    def test_clip_scroll_keeps_wide_characters_whole(self) -> None:
        """Scrolling a clipped row never cuts a double-width character, and shows the one under the cursor."""
        with set_temporary_encoding("utf-8"):
            for wrap in (urwid.CLIP, urwid.ELLIPSIS):
                for text, pos, cols, row, cursor in (
                    ("日本語", 3, 4, "語  ", 2),
                    ("日本語", 3, 2, "  ", 0),
                    ("日本語", 3, 1, " ", 0),
                    ("日本語x", 2, 3, "語x", 0),
                    ("日本語x", 2, 1, " ", 0),
                    # the cursor column fits, but the wide character under it crosses the right edge
                    ("a日本", 1, 2, "日", 0),
                    ("ab日", 2, 3, "b日", 1),
                ):
                    with self.subTest(wrap=wrap, text=text, cols=cols):
                        canv = urwid.Edit("", text, wrap=wrap, edit_pos=pos).render((cols,), focus=True)
                        self.assertEqual(canv.text, [row.encode()])
                        self.assertEqual(canv.cursor, (cursor, 0))

            for pos in range(5):
                with self.subTest(pos=pos):
                    e = urwid.Edit("", "日本語ab", wrap=urwid.CLIP, edit_pos=pos)
                    urwid.testing.check_flow_sizing(e, cols=4)
                    urwid.testing.check_flow_sizing(e, cols=2)

    def test_invalid_utf8_bytes_edit(self) -> None:
        """A bytes Edit holding text that is not valid UTF-8 keeps the cursor where it is set, and scrolls."""
        with set_temporary_encoding("utf-8"):
            e = urwid.Edit(b"", b"a\xff\xfeb", edit_pos=1, wrap=urwid.CLIP)
            e.keypress((20,), "x")
            self.assertEqual((e.edit_text, e.edit_pos), (b"ax\xff\xfeb", 2))
            e.set_edit_pos(3)
            self.assertEqual(e.edit_pos, 3)
            with self.assertWarns(UnicodeWarning):
                self.assertEqual(e.get_cursor_coords((2,)), (1, 0))

    def test_cursor_after_control_characters(self) -> None:
        """The cursor sits where its character is drawn, with the control characters left out of the canvas."""
        e = urwid.Edit("\x07> ", "a\x1b[1mb")

        canv = e.render((10,), focus=True)
        self.assertEqual([b"> ab      "], canv.text)
        self.assertEqual((4, 0), canv.cursor)

        e.set_edit_pos(1)
        self.assertEqual((3, 0), e.render((10,), focus=True).cursor)
        self.assertEqual("a\x1b[1mb", e.edit_text)
        self.assertEqual(("\x07> a\x1b[1mb", []), e.get_text())

    def test_delete_highlighted_no_highlight(self) -> None:
        e = urwid.Edit("", "hi")
        self.assertFalse(e._delete_highlighted())

    def test_delete_highlighted_with_highlight(self) -> None:
        e = urwid.Edit("", "hello world")
        e.highlight = (0, 6)
        self.assertTrue(e._delete_highlighted())
        self.assertEqual(e.edit_text, "world")
        self.assertEqual(e.edit_pos, 0)
        self.assertIsNone(e.highlight)


class EditRenderTest(unittest.TestCase):
    def rtest(self, w, expected_text, expected_cursor):
        expected_text = [t.encode("iso8859-1") for t in expected_text]
        get_cursor = w.get_cursor_coords((4,))
        assert get_cursor == expected_cursor, f"got: {get_cursor!r} expected: {expected_cursor!r}"
        r = w.render((4,), focus=1)
        text = [t for a, cs, t in [ln[0] for ln in r.content()]]
        assert text == expected_text, f"got: {text!r} expected: {expected_text!r}"
        assert r.cursor == expected_cursor, f"got: {r.cursor!r} expected: {expected_cursor!r}"

    def test1_SpaceWrap(self):
        w = urwid.Edit("", "blah blah")
        w.set_edit_pos(0)
        self.rtest(w, ["blah", "blah"], (0, 0))

        w.set_edit_pos(4)
        self.rtest(w, ["blah", "blah"], (3, 0))

        w.set_edit_pos(5)
        self.rtest(w, ["blah", "blah"], (0, 1))

        w.set_edit_pos(9)
        self.rtest(w, ["blah", "blah"], (3, 1))

    def test2_ClipWrap(self):
        w = urwid.Edit("", "blah\nblargh", 1)
        w.set_wrap_mode("clip")
        w.set_edit_pos(0)
        self.rtest(w, ["blah", "blar"], (0, 0))

        w.set_edit_pos(10)
        self.rtest(w, ["blah", "argh"], (3, 1))

        w.set_align_mode("right")
        w.set_edit_pos(6)
        self.rtest(w, ["blah", "larg"], (0, 1))

    def test3_AnyWrap(self):
        w = urwid.Edit("", "blah blah")
        w.set_wrap_mode("any")

        self.rtest(w, ["blah", " bla", "h   "], (1, 2))

    def test_zero_width_has_no_cursor(self):
        for wrap in ("space", "any", "clip"):
            with self.subTest(wrap):
                w = urwid.Edit("? ", "yes", wrap=wrap)
                self.assertIsNone(w.get_cursor_coords((0,)))
                self.assertIsNone(w.render((0,), focus=True).cursor)

    def test4_CursorNudge(self):
        w = urwid.Edit("", "hi", align="right")
        w.keypress((4,), "end")

        self.rtest(w, ["  hi"], (3, 0))

        w.keypress((4,), "left")
        self.rtest(w, ["  hi"], (3, 0))

    def test_render_cache_follows_focus(self) -> None:
        """Cache a focused and an unfocused render apart.

        Both are replaced after an invalidation.
        """
        e = urwid.Edit(
            "? ",
            "ab",
            validator=lambda _text: "bad",
            validation_attr={urwid.Severity.ERROR: "err"},
            validation_focus_attr={urwid.Severity.ERROR: "err focus"},
        )
        plain = e.render((6,))
        focused = e.render((6,), focus=True)
        self.assertIsNone(plain.cursor)
        self.assertEqual(focused.cursor, (4, 0))
        self.assertEqual(next(iter(plain.content())), [("err", None, b"? ab  ")])
        self.assertEqual(next(iter(focused.content())), [("err focus", None, b"? ab  ")])
        self.assertIs(e.render((6,)), plain)
        self.assertIs(e.render((6,), focus=True), focused)
        e._invalidate()
        self.assertIsNot(e.render((6,)), plain)
        self.assertIsNot(e.render((6,), focus=True), focused)

    def test_pack_reserves_the_cursor_column(self) -> None:
        """Pack leaves a column for the cursor after the text, except for right-aligned text."""
        for name, edit, unlimited, narrow in (
            ("text", urwid.Edit("> ", "hello"), (8, 1), (5, 2)),
            ("empty", urwid.Edit(), (1, 1), (1, 1)),
            ("multiline", urwid.Edit("", "ab\ncdef", multiline=True), (5, 2), (5, 2)),
            ("centre", urwid.Edit("> ", "hello", align="center"), (8, 1), (5, 2)),
            ("right", urwid.Edit("> ", "hello", align="right"), (7, 1), (5, 2)),
            ("as wide as the size", urwid.Edit("", "abcde"), (6, 1), (5, 1)),
        ):
            with self.subTest(name):
                self.assertEqual(unlimited, edit.pack(()))
                self.assertEqual(unlimited, edit.pack((), focus=True))
                self.assertEqual(narrow, edit.pack((5,)))

    def test_pack_width_shows_the_end_cursor(self) -> None:
        """At its pack width, a focused edit draws the cursor after the last character, also inside containers."""
        for name, widget, size, text in (
            ("edit", urwid.Edit("> ", "hello"), (8,), "> hello "),
            ("clip edit", urwid.Edit("> ", "hello", wrap="clip"), (8,), "> hello "),
            ("padding", urwid.Padding(urwid.Edit("> ", "hello"), width="pack"), (10,), "> hello   "),
            ("columns", urwid.Columns([("pack", urwid.Edit("> ", "hello")), urwid.Text("|")]), (10,), "> hello | "),
        ):
            with self.subTest(name):
                canvas = widget.render(size, focus=True)
                self.assertEqual((text,), canvas.decoded_text)
                self.assertEqual((7, 0), canvas.cursor)


class EditPlaceholderTest(unittest.TestCase):
    def test_drawn_while_empty_focused_or_not(self) -> None:
        e = urwid.Edit("? ", placeholder="name")
        for focus in (False, True):
            with self.subTest(focus=focus):
                self.assertEqual(e.render((10,), focus=focus).text, [b"? name    "])
        self.assertEqual(e.render((10,), focus=True).cursor, (2, 0))
        e.keypress((10,), "x")
        self.assertEqual(e.render((10,)).text, [b"? x       "])

    def test_not_part_of_text(self) -> None:
        e = urwid.Edit("? ", placeholder="name", max_length=1)
        self.assertEqual(e.get_text(), ("? ", []))
        self.assertEqual(e.edit_text, "")
        self.assertEqual((6, 1), e.pack((10,)))  # pack measures the drawn placeholder, "? name"
        self.assertIsNone(e.keypress((10,), "x"))

    def test_pack_measures_the_placeholder(self) -> None:
        """A pack-sized edit shows its whole placeholder, and pack agrees with rows() at the packed width."""
        for name, edit, packed, rows in (
            ("one line", urwid.Edit("> ", placeholder="type here"), (11, 1), ("> type here|",)),
            (
                "multiline",
                urwid.Edit("", multiline=True, placeholder="line one\nline two"),
                (8, 2),
                ("line one|   ", "line two    "),
            ),
            ("short", urwid.Edit("> ", placeholder="x"), (3, 1), ("> x|        ",)),
        ):
            with self.subTest(name):
                self.assertEqual(packed, edit.pack(()))
                self.assertEqual(packed[1], edit.rows((packed[0],)))
                columns = urwid.Columns([("pack", edit), urwid.Text("|")])
                self.assertEqual(rows, columns.render((12,), focus=True).decoded_text)

    def test_attributes_follow_caption(self) -> None:
        e = urwid.Edit("? ", placeholder=("hint", "name"))
        self.assertEqual(
            next(iter(e.render((8,)).content())),
            [(None, None, b"? "), ("hint", None, b"name"), (None, None, b"  ")],
        )

    def test_never_masked(self) -> None:
        e = urwid.Edit("pw: ", mask="*", placeholder="secret")
        self.assertEqual(e.render((12,)).text, [b"pw: secret  "])
        e.keypress((12,), "a")
        self.assertEqual(e.render((12,)).text, [b"pw: *       "])

    def test_bytes_caption(self) -> None:
        e = urwid.Edit(b"? ", b"", placeholder="name")
        self.assertEqual(e.render((8,)).text, [b"? name  "])

    def test_not_drawn_when_caption_does_not_fit(self) -> None:
        """A caption that needs a horizontal shift to show the cursor is drawn without the placeholder."""
        e = urwid.Edit("longcaption", placeholder="x", wrap="clip")
        self.assertEqual(e.render((5,)).text, [b"longc"])
        self.assertEqual(e.render((5,), focus=True).text, [b"tion "])

    def test_rows_by_mode(self) -> None:
        cases = [
            ("single-line default clips", False, None, [b"? a   "]),
            ("single-line grows when asked", False, True, [b"? a   ", b"long  ", b"hint  "]),
            ("multiline default grows", True, None, [b"? a   ", b"long  ", b"hint  "]),
            ("multiline clips when asked", True, False, [b"? a   "]),
        ]
        for (label, multiline, grow, expected), focus in itertools.product(cases, (False, True)):
            with self.subTest(label, focus=focus):
                e = urwid.Edit("? ", multiline=multiline, placeholder="a long hint", placeholder_grow=grow)
                rows = e.rows((6,), focus)  # uncached: no canvas has been rendered yet
                canvas = e.render((6,), focus)
                self.assertEqual(canvas.text, expected)
                self.assertEqual(rows, canvas.rows())
                self.assertEqual(e.render((6,), focus=True).cursor, (2, 0))

    def test_clip_pads_to_caption_rows(self) -> None:
        """A caption laid out on more rows than caption and placeholder together keeps its row count."""
        e = urwid.Edit("ab ", placeholder="c")
        rows = e.rows((2,))
        canvas = e.render((2,))
        self.assertEqual(rows, urwid.Edit("ab ").rows((2,)))
        self.assertEqual(canvas.rows(), rows)

    def test_cursor_with_right_alignment(self) -> None:
        """The cursor stays where the caption alone puts it."""
        e = urwid.Edit("? ", align="right", placeholder="name")
        self.assertEqual(e.get_cursor_coords((10,)), urwid.Edit("? ", align="right").get_cursor_coords((10,)))
        canvas = e.render((10,), focus=True)
        self.assertEqual(canvas.text, [b"    ? name"])
        self.assertEqual(canvas.cursor, (9, 0))

    def test_setters_invalidate(self) -> None:
        e = urwid.Edit("? ", multiline=True)
        self.assertEqual(e.render((6,)).text, [b"?     "])
        e.placeholder = "a long hint"
        self.assertEqual(e.placeholder, "a long hint")
        self.assertEqual(e.render((6,)).text, [b"? a   ", b"long  ", b"hint  "])
        e.placeholder_grow = False
        self.assertEqual(e.render((6,)).text, [b"? a   "])
        self.assertEqual(e.rows((6,)), 1)
        e.placeholder = None
        self.assertEqual(e.render((6,)).text, [b"?     "])

    def test_invalid_placeholder_raises_on_assignment(self) -> None:
        with self.assertRaises(urwid.TagMarkupException):
            urwid.Edit("? ", placeholder=5)
        with self.assertRaises(UnicodeError):
            urwid.Edit(b"? ", b"", placeholder="h\xe9")
        e = urwid.Edit("? ", placeholder="name")
        with self.assertRaises(urwid.TagMarkupException):
            e.placeholder = 5
        self.assertEqual(e.render((8,)).text, [b"? name  "])

    def test_repr(self) -> None:
        self.assertEqual(
            repr(urwid.Edit("? ", placeholder="name")),
            "<Edit selectable flow widget '' caption='? ' edit_pos=0 placeholder='name'>",
        )


if __name__ == "__main__":
    unittest.main()
