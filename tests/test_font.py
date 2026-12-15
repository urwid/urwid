from __future__ import annotations

import copy
import pickle
import string
import unittest

import urwid
from urwid.util import get_encoding


class Scaled(urwid.Thin3x3Font):
    """A font subclass with an attribute of its own, at module level so that it can be pickled."""

    def __init__(self) -> None:
        super().__init__()
        self.scale = 2


class TestFontRender(unittest.TestCase):
    def setUp(self) -> None:
        self.old_encoding = get_encoding()
        urwid.set_encoding("utf-8")

    def tearDown(self) -> None:
        urwid.set_encoding(self.old_encoding)

    def test_001_basic(self):
        font = urwid.Thin3x3Font()
        rendered = b"\n".join(font.render("1").text).decode()
        expected = " ┐ \n │ \n ┴ "
        self.assertEqual(expected, rendered)

    def test_002_non_rect(self):
        """Test non rect symbol, which causes spaces based padding.

        Lines as bytes should be not equal length.
        """
        font = urwid.Thin3x3Font()
        rendered = b"\n".join(font.render("2").text).decode()
        expected = "┌─┐\n┌─┘\n└─ "
        self.assertEqual(expected, rendered)

    def test_003_distinct_glyphs(self):
        """No registered font draws two characters the same, such as ``0`` and ``O``."""
        for name, font_cls in urwid.get_all_fonts():
            with self.subTest(font=name):
                font = font_cls()
                seen: dict[tuple[str, ...], str] = {}
                for character in font.characters():
                    glyph = tuple(row.rstrip() for row in font.char_data(character))
                    self.assertNotIn(glyph, seen, f"{character!r} is drawn as {seen.get(glyph)!r}")
                    seen[glyph] = character

    def test_glyphs_follow_the_encoding_and_the_fallbacks(self) -> None:
        """Draw a glyph again after the encoding or the ASCII fallbacks changed, not from the glyphs drawn before."""
        font = urwid.HalfBlock5x4Font()
        old_fallbacks = urwid.util.get_ascii_fallbacks()
        self.addCleanup(urwid.set_ascii_fallbacks, old_fallbacks)

        utf8 = b"".join(font.render("1").text).decode()
        urwid.set_encoding("ascii")
        plain_ascii = b"".join(font.render("1").text)
        urwid.set_ascii_fallbacks({"\N{FULL BLOCK}": "#", "\N{LOWER HALF BLOCK}": "_", "\N{UPPER HALF BLOCK}": "^"})
        with_fallbacks = b"".join(font.render("1").text)

        self.assertIn("\N{FULL BLOCK}", utf8)
        self.assertNotIn(b"#", plain_ascii)
        self.assertIn(b"?", plain_ascii)
        self.assertIn(b"#", with_fallbacks)
        self.assertNotIn(b"?", with_fallbacks)

    def test_font_that_drew_glyphs_pickles_and_copies(self) -> None:
        """Pickle and copy a font that drew glyphs, and load one pickled by an earlier release, with its own state."""
        font = Scaled()
        expected = font.render("1").text
        # what the default protocol pickled for a release with slots and no __getstate__
        earlier = Scaled.__new__(Scaled)
        earlier.__setstate__(
            ({"scale": 2}, {"canvas": dict(font.canvas), "char": font.char, "utf8_required": font.utf8_required})
        )
        pickle.dumps(font)  # the state holds nothing that cannot be pickled; a deep copy goes through the same state

        for label, loaded in (
            ("copy", copy.copy(font)),
            ("deep copy", copy.deepcopy(font)),
            ("earlier release", earlier),
        ):
            with self.subTest(label):
                self.assertEqual(expected, loaded.render("1").text)
                self.assertEqual(2, loaded.scale)

    def test_004_thin_5x4(self):
        """Thin 5x4 glyphs keep their trailing gap column."""
        font = urwid.Thin5x4Font()
        rendered = b"\n".join(font.render("R").text).decode()
        expected = "┬──┐ \n├─┬┘ \n│ └┐ \n┴  ┴ "
        self.assertEqual(expected, rendered)

    def test_005_character_sets(self):
        """Fonts render every character of the sets they cover, at the font's height."""
        letters = frozenset(string.ascii_letters)
        all_fonts = [font_cls() for _, font_cls in urwid.get_all_fonts()]
        cases = (
            (
                "letters and digits",
                frozenset(string.ascii_letters + string.digits),
                [
                    font_cls()
                    for font_cls in (
                        urwid.Thin5x4Font,
                        urwid.HalfBlock5x4Font,
                        urwid.HalfBlock6x5Font,
                        urwid.HalfBlockHeavy6x5Font,
                        urwid.Thin6x6Font,
                        urwid.HalfBlock7x7Font,
                    )
                ],
            ),
            ("hexadecimal", frozenset("0123456789ABCDEF"), all_fonts),
            ("arithmetic", frozenset("+-*/=" + "\u2212\u00d7"), all_fonts),
            (
                "punctuation",
                frozenset(string.punctuation + " "),
                [font for font in all_fonts if letters <= frozenset(font.characters())],
            ),
        )
        for case, expected, fonts in cases:
            for font in fonts:
                with self.subTest(case=case, font=font.name):
                    self.assertEqual(frozenset(), expected - frozenset(font.characters()))
                    for character in sorted(expected):
                        with self.subTest(character=character):
                            self.assertEqual(font.height, font.render(character).rows())

    def test_006_thin_3x3_hexadecimal_and_brackets(self):
        """Thin 3x3 draws the uppercase hexadecimal digits and ``(){}|~`` in a 3x3 cell."""
        font = urwid.Thin3x3Font()
        for character in "0123456789ABCDEF(){}|~":
            with self.subTest(character=character):
                self.assertEqual(3, font.char_width(character))
                self.assertEqual(3, font.render(character).rows())
