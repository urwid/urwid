from __future__ import annotations

import typing
import unittest
import unittest.mock

import wcwidth

import urwid
import urwid.testing
from urwid import canvas, text_layout
from urwid.util import get_encoding, set_temporary_encoding

if typing.TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Literal


class NumericLayout(urwid.TextLayout):
    """
    TextLayout class for bottom-right aligned numbers
    """

    def layout(
        self,
        text: str | bytes,
        width: int,
        align: Literal["left", "center", "right"] | urwid.Align,
        wrap: Literal["any", "space", "clip", "ellipsis"] | urwid.WrapMode,
    ) -> list[list[tuple[int, int, int | bytes] | tuple[int, int | None]]]:
        """
        Return layout structure for right justified numbers.
        """
        lt = len(text)
        r = lt % width  # remaining segment not full width wide
        if r:
            return [
                [(width - r, None), (r, 0, r)],  # right-align the remaining segment on 1st line
                *([(width, x, x + width)] for x in range(r, lt, width)),  # fill the rest of the lines
            ]

        return [[(width, x, x + width)] for x in range(0, lt, width)]


class _CountingText(str):
    """A text that adds the length of every range its ``find`` scans to ``scanned``."""

    __slots__ = ()
    scanned = 0

    def find(self, sub, start=0, end=None):
        """Count the scanned range, then search it."""
        _CountingText.scanned += (len(self) if end is None else end) - start
        return super().find(sub, start, end)


class _CountingBytes(bytes):
    """A byte string that adds the length of every range its ``find`` scans to ``_CountingText.scanned``."""

    __slots__ = ()

    def find(self, sub, start=0, end=None):
        """Count the scanned range, then search it."""
        _CountingText.scanned += (len(self) if end is None else end) - start
        return super().find(sub, start, end)


class CalcBreaksTest(unittest.TestCase):
    def cbtest(self, width, exp, mode, text):
        result = text_layout.default_layout.calculate_text_segments(text, width, mode)
        self.assertEqual(len(exp), len(result), f"Expected: {exp!r}, got {result!r}")
        for l, e in zip(result, exp):
            end = l[-1][-1]
            self.assertEqual(e, end, f"Expected: {exp!r}, got {result!r}")

    def validate(self, mode, text, do):
        for width, exp in do:
            self.cbtest(width, exp, mode, text)

    def test_calc_breaks_char(self):
        self.validate(
            mode="any",
            text=b"abfghsdjf askhtrvs\naltjhgsdf ljahtshgf",
            do=[
                (100, [18, 38]),
                (6, [6, 12, 18, 25, 31, 37, 38]),
                (10, [10, 18, 29, 38]),
            ],
        )

    def test_calc_reaks_db_char(self):
        with urwid.util.set_temporary_encoding("euc-jp"):
            self.validate(
                mode="any",
                text=b"abfgh\xa1\xa1j\xa1\xa1xskhtrvs\naltjhgsdf\xa1\xa1jahtshgf",
                do=[
                    (10, [10, 18, 28, 38]),
                    (6, [5, 11, 17, 18, 25, 31, 37, 38]),
                    (100, [18, 38]),
                ],
            )

    def test_calc_breaks_word(self):
        self.validate(
            mode="space",
            text=b"hello world\nout there. blah",
            do=[
                (10, [5, 11, 22, 27]),
                (5, [5, 11, 17, 22, 27]),
                (100, [11, 27]),
            ],
        )

    def test_calc_breaks_word_2(self):
        self.validate(
            mode="space",
            text=b"A simple set of words, really....",
            do=[
                (10, [8, 15, 22, 33]),
                (17, [15, 33]),
                (13, [12, 22, 33]),
            ],
        )

    def test_calc_breaks_db_word(self):
        with urwid.util.set_temporary_encoding("euc-jp"):
            self.validate(
                mode="space",
                text=b"hel\xa1\xa1 world\nout-\xa1\xa1tre blah",
                # tests
                do=[
                    (10, [5, 11, 21, 26]),
                    (5, [5, 11, 16, 21, 26]),
                    (100, [11, 26]),
                ],
            )

    def test_calc_breaks_utf8(self):
        with urwid.util.set_temporary_encoding("utf-8"):
            self.validate(
                mode="space",
                # As text: "替洼渎溏潺"
                text=b"\xe6\x9b\xbf\xe6\xb4\xbc\xe6\xb8\x8e\xe6\xba\x8f\xe6\xbd\xba",
                do=[
                    (4, [6, 12, 15]),
                    (10, [15]),
                    (5, [6, 12, 15]),
                ],
            )


class CalcBreaksCantDisplayTest(unittest.TestCase):
    def test(self):
        with set_temporary_encoding("euc-jp"):
            self.assertRaises(
                text_layout.CanNotDisplayText,
                text_layout.default_layout.calculate_text_segments,
                b"\xa1\xa1",
                1,
                "space",
            )
        with set_temporary_encoding("utf-8"):
            self.assertRaises(
                text_layout.CanNotDisplayText,
                text_layout.default_layout.calculate_text_segments,
                "颖",
                1,
                "space",
            )


class SubsegTest(unittest.TestCase):
    def setUp(self):
        self.old_encoding = get_encoding()
        urwid.set_encoding("euc-jp")

    def tearDown(self) -> None:
        urwid.set_encoding(self.old_encoding)

    def st(self, seg, text: bytes, start: int, end: int, exp):
        s = urwid.LayoutSegment(seg)
        result = s.subseg(text, start, end)
        self.assertEqual(exp, result, f"Expected {exp!r}, got {result!r}")

    def test1_padding(self):
        self.st((10, None), b"", 0, 8, [(8, None)])
        self.st((10, None), b"", 2, 10, [(8, None)])
        self.st((10, 0), b"", 3, 7, [(4, 0)])
        self.st((10, 0), b"", 0, 20, [(10, 0)])

    def test2_text(self):
        self.st((10, 0, b"1234567890"), b"", 0, 8, [(8, 0, b"12345678")])
        self.st((10, 0, b"1234567890"), b"", 2, 10, [(8, 0, b"34567890")])
        self.st((10, 0, b"12\xa1\xa156\xa1\xa190"), b"", 2, 8, [(6, 0, b"\xa1\xa156\xa1\xa1")])
        self.st((10, 0, b"12\xa1\xa156\xa1\xa190"), b"", 3, 8, [(5, 0, b" 56\xa1\xa1")])
        self.st((10, 0, b"12\xa1\xa156\xa1\xa190"), b"", 2, 7, [(5, 0, b"\xa1\xa156 ")])
        self.st((10, 0, b"12\xa1\xa156\xa1\xa190"), b"", 3, 7, [(4, 0, b" 56 ")])
        self.st((10, 0, b"12\xa1\xa156\xa1\xa190"), b"", 0, 20, [(10, 0, b"12\xa1\xa156\xa1\xa190")])

    def test3_range(self):
        t = b"1234567890"
        self.st((10, 0, 10), t, 0, 8, [(8, 0, 8)])
        self.st((10, 0, 10), t, 2, 10, [(8, 2, 10)])
        self.st((6, 2, 8), t, 1, 6, [(5, 3, 8)])
        self.st((6, 2, 8), t, 0, 5, [(5, 2, 7)])
        self.st((6, 2, 8), t, 1, 5, [(4, 3, 7)])
        t = b"12\xa1\xa156\xa1\xa190"
        self.st((10, 0, 10), t, 0, 8, [(8, 0, 8)])
        self.st((10, 0, 10), t, 2, 10, [(8, 2, 10)])
        self.st((6, 2, 8), t, 1, 6, [(1, 2), (4, 4, 8)])
        self.st((6, 2, 8), t, 0, 5, [(4, 2, 6), (1, 6)])
        self.st((6, 2, 8), t, 1, 5, [(1, 2), (2, 4, 6), (1, 6)])

    def test4_range_inside_a_wide_character(self):
        """A window that lands inside a wide character is padding pointing at the start of that character."""
        t = b"12\xa1\xa156\xa1\xa190"
        self.st((10, 0, 10), t, 2, 3, [(1, 2)])
        self.st((10, 0, 10), t, 3, 4, [(1, 2)])
        self.st((10, 0, 10), t, 7, 8, [(1, 6)])
        self.st((6, 2, 8), t, 1, 2, [(1, 2)])


class NarrowWideCharacterRenderTest(unittest.TestCase):
    """Rendering wide characters into an area too narrow to hold them."""

    CJK = "你好世界"

    def test_clipped_on_both_edges(self):
        with set_temporary_encoding("utf-8"):
            self.assertEqual([" "], urwid.testing.render_text(urwid.Text(self.CJK, wrap="clip"), (1,)))
            self.assertEqual(["你 "], urwid.testing.render_text(urwid.Text(self.CJK, wrap="clip"), (3,)))
            self.assertEqual(["  "], urwid.testing.render_text(urwid.Text(self.CJK, align="center", wrap="clip"), (2,)))
            self.assertEqual([" "], urwid.testing.render_text(urwid.Text(self.CJK, align="right", wrap="clip"), (1,)))

    def test_inside_a_line_box(self):
        with set_temporary_encoding("utf-8"):
            self.assertEqual(
                ["┌─┐", "│ │", "└─┘"],
                urwid.testing.render_text(urwid.LineBox(urwid.Text(self.CJK, wrap="clip")), (3,)),
            )

    def test_shifted_left_by_padding(self):
        with set_temporary_encoding("utf-8"):
            self.assertEqual(
                [" "],
                urwid.testing.render_text(urwid.Padding(urwid.Text(self.CJK, wrap="clip"), left=-1), (1,)),
            )

    def test_every_narrow_width_renders(self):
        with set_temporary_encoding("utf-8"):
            for align in (urwid.Align.LEFT, urwid.Align.CENTER, urwid.Align.RIGHT):
                for width in range(1, 10):
                    with self.subTest(align=align, width=width):
                        canvas = urwid.Text(self.CJK, align=align, wrap=urwid.WrapMode.CLIP).render((width,))
                        self.assertEqual(width, canvas.cols())


class TestEllipsis(unittest.TestCase):
    def test_ellipsis_encoding_support(self):
        widget = urwid.Text("Test label", wrap=urwid.WrapMode.ELLIPSIS)

        with self.subTest("Unicode"), set_temporary_encoding("utf-8"):
            widget._invalidate()
            canvas = widget.render((5,))
            self.assertEqual("Test…", str(canvas))

        with self.subTest("ascii"), set_temporary_encoding("ascii"):
            widget._invalidate()
            canvas = widget.render((5,))
            self.assertEqual("Te...", str(canvas))

        with self.subTest("ascii not fit"), set_temporary_encoding("ascii"):
            widget._invalidate()
            canvas = widget.render((3,))
            self.assertEqual("T..", str(canvas))

        with self.subTest("ascii nothing fit"), set_temporary_encoding("ascii"):
            widget._invalidate()
            canvas = widget.render((1,))
            self.assertEqual("T", str(canvas))

    def test_ellipsis_multichar_alignment(self):
        """A multi-character ellipsis has to be counted at its real width.

        The trimmed text plus the ellipsis fills all the available columns, so
        `align` has nothing left to distribute and every alignment renders alike.
        """
        for encoding, expected in (("utf-8", "Test…"), ("ascii", "Te...")):
            for align in (urwid.Align.LEFT, urwid.Align.CENTER, urwid.Align.RIGHT):
                with self.subTest(encoding=encoding, align=align), set_temporary_encoding(encoding):
                    widget = urwid.Text("Test label", align=align, wrap=urwid.WrapMode.ELLIPSIS)
                    self.assertEqual(expected, str(widget.render((5,))))

    def test_ellipsis_line_declares_available_columns(self):
        """A trimmed line and its ellipsis together declare exactly `width` columns."""
        layout = urwid.StandardTextLayout()
        for encoding in ("utf-8", "ascii"):
            for width in range(3, 10):
                with self.subTest(encoding=encoding, width=width), set_temporary_encoding(encoding):
                    segments = layout.layout("Test label", width, urwid.Align.LEFT, urwid.WrapMode.ELLIPSIS)
                    self.assertEqual(width, sum(segment[0] for segment in segments[0]))


class ZeroWidthLineTrimTest(unittest.TestCase):
    """A line made only of zero-width characters, trimmed by the clip or ellipsis wrap mode."""

    LINES = (
        ("zero width space", "\u200b"),
        ("lone combining mark", "\u0301"),
        ("control character", "\x01"),
    )

    def test_layout(self):
        layout = urwid.StandardTextLayout()
        with set_temporary_encoding("utf-8"):
            for wrap in (urwid.WrapMode.CLIP, urwid.WrapMode.ELLIPSIS):
                for name, line in self.LINES:
                    with self.subTest(wrap=wrap, line=name):
                        self.assertEqual([[(0, 1)]], layout.layout(line, 5, urwid.Align.LEFT, wrap))
                        self.assertEqual(
                            [[(1, 0, 1), (0, 1)], [(0, 3)], [(1, 4, 5), (0, 5)]],
                            layout.layout(f"a\n{line}\nb", 5, urwid.Align.LEFT, wrap),
                        )

    def test_render(self):
        with set_temporary_encoding("utf-8"):
            for wrap in (urwid.WrapMode.CLIP, urwid.WrapMode.ELLIPSIS):
                for align in (urwid.Align.LEFT, urwid.Align.CENTER, urwid.Align.RIGHT):
                    for name, line in self.LINES:
                        with self.subTest(wrap=wrap, align=align, line=name):
                            text = urwid.Text(f"a\n{line}\nb", align=align, wrap=wrap)
                            self.assertEqual(3, text.render((5,)).rows())
                            edit = urwid.Edit("", line, align=align, wrap=wrap)
                            self.assertEqual(1, edit.render((5,), focus=True).rows())


class ZeroWidthBeforeBreakTest(unittest.TestCase):
    """Zero-width characters in front of the space a ``"space"`` wrapped line breaks at."""

    def test_layout(self):
        layout = urwid.StandardTextLayout()
        with set_temporary_encoding("utf-8"):
            for name, chars in (("zero width space", "\u200b"), ("combining mark", "\u0301"), ("control", "\x01")):
                with self.subTest(line=name):
                    self.assertEqual(
                        [[(0, 1)], [(2, 2, 4), (0, 4)]],
                        layout.layout(f"{chars} bb", 2, urwid.Align.LEFT, urwid.WrapMode.SPACE),
                    )

    def test_layout_after_tab(self):
        layout = urwid.StandardTextLayout()
        with set_temporary_encoding("utf-8"):
            for wrap, line in ((urwid.WrapMode.ANY, "\t\x01a"), (urwid.WrapMode.SPACE, "\t\x01 b")):
                with self.subTest(wrap=wrap):
                    for segments in layout.layout(line, 1, urwid.Align.LEFT, wrap):
                        self.assertTrue(all(segment[0] > 0 for segment in segments if len(segment) == 3))

    def test_render(self):
        with set_temporary_encoding("utf-8"):
            self.assertEqual(2, urwid.Text("\x01 bb", wrap=urwid.WrapMode.SPACE).render((2,)).rows())
            for align in (urwid.Align.LEFT, urwid.Align.CENTER, urwid.Align.RIGHT):
                for wrap, line in ((urwid.WrapMode.ANY, "\t\x01a"), (urwid.WrapMode.SPACE, "\t\x01 b")):
                    with self.subTest(align=align, wrap=wrap):
                        urwid.Edit("", line, align=align, wrap=wrap).render((1,), focus=True)


class TestTextLayoutNoPack(unittest.TestCase):
    def test(self):
        """Text widget pack should work also with layout not supporting `pack` method."""
        widget = urwid.Text("123", layout=NumericLayout())
        self.assertEqual((3, 1), widget.pack((3,)))


class SupportsModeTest(unittest.TestCase):
    def test_base_class_supports_everything(self):
        base = text_layout.TextLayout()
        self.assertTrue(base.supports_align_mode("bogus"))
        self.assertTrue(base.supports_wrap_mode("bogus"))

    def test_base_class_layout_not_implemented(self):
        base = text_layout.TextLayout()
        self.assertRaises(NotImplementedError, base.layout, "text", 10, "left", "space")

    def test_standard_layout_align_modes(self):
        layout = text_layout.default_layout
        for align in ("left", "center", "right"):
            self.assertTrue(layout.supports_align_mode(align))
        self.assertFalse(layout.supports_align_mode("bogus"))

    def test_standard_layout_wrap_modes(self):
        layout = text_layout.default_layout
        for wrap in ("any", "space", "clip", "ellipsis"):
            self.assertTrue(layout.supports_wrap_mode(wrap))
        self.assertFalse(layout.supports_wrap_mode("bogus"))


class PackTest(unittest.TestCase):
    def test_empty_layout_raises(self):
        self.assertRaises(ValueError, text_layout.default_layout.pack, 10, [])

    def test_maxcol_returned_when_line_reaches_it(self):
        segs = [[(5, 0, 5)], [(20, 0, 20)]]
        self.assertEqual(10, text_layout.default_layout.pack(10, segs))

    def test_max_line_width_returned_otherwise(self):
        segs = [[(3, 0, 3)], [(7, 0, 7)]]
        self.assertEqual(7, text_layout.default_layout.pack(10, segs))


class AlignLayoutTest(unittest.TestCase):
    def test_invalid_align_raises(self):
        self.assertRaises(
            ValueError,
            text_layout.default_layout.align_layout,
            "abcde",
            10,
            [[(5, 0, 5)]],
            "space",
            "bogus",
        )

    def test_invalid_wrap_mode_raises(self):
        self.assertRaises(
            ValueError,
            text_layout.default_layout.calculate_text_segments,
            "abcdefghij",
            3,
            "bogus",
        )


class WideCharWordWrapTest(unittest.TestCase):
    """Word-wrap (mode "space") breaking right after a wide character."""

    def test_wrap_after_wide_char(self):
        with set_temporary_encoding("euc-jp"):
            for text in (
                b"\xa1\xa1\xa1\xa1\xa1\xa1abcdefgh",
                b"ab\xa1\xa1\xa1\xa1cdefgh",
                b"\xa1\xa1bcdefghij",
            ):
                for width in range(2, 8):
                    with self.subTest(text=text, width=width):
                        # must not raise, just exercise the wide-char break path
                        text_layout.default_layout.calculate_text_segments(text, width, "space")


class ZwjSequenceTest(unittest.TestCase):
    """Emoji ZWJ sequences are one grapheme: no layout offset may point inside one."""

    def test_wrap_never_splits_sequence(self):
        for wrap in ("any", "space"):
            with self.subTest(wrap=wrap):
                self.assertEqual(
                    ["👩‍💻👩‍💻 ", "👩‍💻   "],
                    [row.decode() for row in urwid.Text("👩‍💻👩‍💻👩‍💻", wrap=wrap).render((5,)).text],
                )

    def test_trim_inside_sequence_pads_at_its_start(self):
        text = "ab 👨‍👩‍👧👨‍👩‍👧"
        line = text_layout.default_layout.layout(text, 100, "left", "clip")[0]
        # column 4 is the right half of the first family emoji, which starts at offset 3
        self.assertEqual([(1, 3), (2, 8, 13)], text_layout.trim_line(line, text, 4, 7))

    def test_trim_inside_sequence_renders_space(self):
        text = "👨‍👩‍👧👨‍👩‍👧"
        line = text_layout.default_layout.layout(text, 100, "left", "clip")[0]
        trimmed = text_layout.trim_line(line, text, 1, 4)
        self.assertEqual(" 👨‍👩‍👧", canvas.apply_text_layout(text, [], [trimmed], 3).text[0].decode())


class LongParagraphWorkTest(unittest.TestCase):
    """Laying out a paragraph scans each character a bounded number of times, whatever its length."""

    def count_processed(self, text: str | bytes, wrap: Literal["any", "space"]) -> int:
        """Return how many characters the layout of text hands to the scanning and measuring functions."""
        real_iter_graphemes = wcwidth.iter_graphemes
        real_width = wcwidth.width

        def iter_graphemes(unistr, start=0, end=None):
            if start == 0 and end is None:
                # the C segmenter prepares the whole string before it yields the first cluster
                _CountingText.scanned += len(unistr)
            for grapheme in real_iter_graphemes(unistr, start, end):
                _CountingText.scanned += len(grapheme)
                yield grapheme

        def width(unistr, **kwargs):
            _CountingText.scanned += len(unistr)
            return real_width(unistr, **kwargs)

        _CountingText.scanned = 0
        counting = _CountingText(text) if isinstance(text, str) else _CountingBytes(text)
        with unittest.mock.patch.multiple(wcwidth, iter_graphemes=iter_graphemes, width=width):
            text_layout.default_layout.calculate_text_segments(counting, 20, wrap)
        return _CountingText.scanned

    def assert_linear(self, make_text: Callable[[int], str | bytes]) -> None:
        """Assert that four times the text costs at most five times the work, for both wrap modes."""
        for wrap in ("any", "space"):
            with self.subTest(text=make_text(1), wrap=wrap):
                self.assertLess(
                    self.count_processed(make_text(4000), wrap), 5 * self.count_processed(make_text(1000), wrap)
                )

    def test_unbroken_paragraph(self):
        """A paragraph without spaces, also one holding a tab, costs work linear in its length."""
        self.assert_linear(lambda n: "x" * n)
        self.assert_linear(lambda n: "\u00e9" * n)
        self.assert_linear(lambda n: "x" * n + "\t" + "x" * n)

    def test_unbroken_utf8_paragraph(self):
        """A UTF-8 byte string paragraph without spaces costs work linear in its length."""
        with set_temporary_encoding("utf-8"):
            self.assert_linear(lambda n: b"x" * n)
            self.assert_linear(lambda n: "\u00e9".encode() * n)


class ClusterStartingBeforeLineTest(unittest.TestCase):
    """A grapheme cluster made of a space and a combining character is broken at the space."""

    def capped_segments(self, text: str | bytes, width: int) -> list:
        """Return the space-wrapped segments of text, raising once the layout stops advancing."""
        calls = 0
        real_calc_text_pos = text_layout.calc_text_pos

        def calc_text_pos(*args):
            nonlocal calls
            calls += 1
            if calls > 100:
                raise RuntimeError("the layout does not advance")
            return real_calc_text_pos(*args)

        with unittest.mock.patch.object(text_layout, "calc_text_pos", calc_text_pos):
            return text_layout.default_layout.calculate_text_segments(text, width, "space")

    def test_combining_mark_after_space(self):
        """Wrapping after the space does not measure a range that ends before it starts."""
        text = " \u0301hhgb\u00e9abbd"
        segments = text_layout.default_layout.calculate_text_segments(text, 8, "space")
        self.assertEqual(len(text), segments[-1][-1][-1])

    def test_emoji_modifier_after_space_before_tab(self):
        """Wrapping a line holding a tab advances past the cluster instead of breaking at its space again."""
        text = " \U0001f3fbxx\t"
        self.assertEqual(len(text), self.capped_segments(text, 3)[-1][-1][-1])

    def test_vowel_sign_after_space_in_long_word(self):
        """Joining a broken word with the line before it happens only when the break moves past the space."""
        for text, width in (
            ("abc \u093fdefgh ijk", 2),
            ("abc \u093fdefgh ijk", 4),
            ("\u0917\u0bb7 \u093f\u0939\u0926\u0939\u0928", 3),
        ):
            for encoded in (text, text.encode()):
                with self.subTest(text=encoded, width=width), set_temporary_encoding("utf-8"):
                    self.assertEqual(len(encoded), self.capped_segments(encoded, width)[-1][-1][-1])
