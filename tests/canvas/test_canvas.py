from __future__ import annotations

import gc
import math
import traceback
import typing
import unittest
import weakref

import urwid
from urwid import canvas
from urwid.util import get_encoding


class CanvasTest(unittest.TestCase):
    def test_basic_info(self):
        """Test str and repr methods for debugging purposes."""
        string = "Hello World!"
        rendered = urwid.Text(string).render(())
        self.assertEqual(string, str(rendered))
        self.assertEqual(
            f"<TextCanvas finalized=True cols={len(string)} rows=1 at 0x{id(rendered):X}>",
            repr(rendered),
        )

    def test_composite_basic_info(self):
        """Composite canvas contain info about canvas inside.

        Use canvas caching feature for test.
        """
        string = "Hello World!"
        widget = urwid.Text(string)
        rendered_widget = widget.render(())
        disabled = urwid.WidgetDisable(widget)
        rendered = disabled.render(())
        self.assertEqual(
            f"<CompositeCanvas "
            f"finalized=True cols={rendered_widget.cols()} rows={rendered_widget.rows()} "
            f"children=({rendered_widget!r}) at 0x{id(rendered):X}>",
            repr(rendered),
        )

    def test_set_pop_up_argument_validation(self):
        """Out of contract pop-up parameters are refused instead of mis-placing the pop-up."""
        widget = urwid.SolidFill("*")

        for description, kwargs, message in (
            ("zero width", {"overlay_width": 0}, "Pop-up size must be positive"),
            ("zero height", {"overlay_height": 0}, "Pop-up size must be positive"),
            ("negative width", {"overlay_width": -3}, "Pop-up size must be positive"),
            ("negative height", {"overlay_height": -3}, "Pop-up size must be positive"),
            ("zero percent width", {"overlay_width": ("relative", 0)}, "Pop-up size must be positive"),
            ("infinite percent height", {"overlay_height": ("relative", math.inf)}, "Pop-up size must be positive"),
            ("NaN percent width", {"overlay_width": ("relative", math.nan)}, "Pop-up size must be positive"),
            ("string percent width", {"overlay_width": ("relative", "50")}, "Pop-up size must be positive"),
            ("fit string width", {"overlay_width": "fit"}, "Pop-up size must be positive"),
            ("float height", {"overlay_height": 2.0}, "Pop-up size must be positive"),
            ("negative anchor height", {"anchor_height": -1}, "Pop-up anchor height must not be negative"),
            ("vertical alignment for left", {"left": "middle"}, "Pop-up position must be a number of cells"),
            ("horizontal alignment for top", {"top": urwid.CENTER}, "Pop-up position must be a number of cells"),
            ("anchor with an aligned top", {"top": "bottom", "anchor_height": 1}, "needs top as a number of rows"),
            ("negative anchor width", {"anchor_width": -1}, "Pop-up anchor width must not be negative"),
            ("anchor width with an aligned left", {"left": "center", "anchor_width": 1}, "needs left as a number"),
            ("unknown anchor side", {"anchor_width": 1, "anchor_side": "top"}, "must be 'left' or 'right'"),
            ("unhashable anchor side", {"anchor_width": 1, "anchor_side": ["left"]}, "must be 'left' or 'right'"),
            ("right anchor side without a width", {"anchor_side": "right"}, "needs an anchor width"),
            ("anchor side callback without a width", {"on_anchor_side": print}, "on_anchor_side needs an anchor width"),
            ("negative margin", {"margin": (2, -1)}, "Pop-up margin must be None or a pair of integers >= 0"),
            ("margin of one number", {"margin": 2}, "Pop-up margin must be None or a pair of integers >= 0"),
            ("float margin", {"margin": (2.0, 1)}, "Pop-up margin must be None or a pair of integers >= 0"),
            ("bool margin", {"margin": (True, 1)}, "Pop-up margin must be None or a pair of integers >= 0"),
        ):
            with self.subTest(description):
                params = {"left": 0, "top": 0, "overlay_width": 4, "overlay_height": 2, **kwargs}
                canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
                with self.assertRaises(urwid.CanvasError) as ctx:
                    canvas.set_pop_up(widget, **params)
                self.assertIn(message, str(ctx.exception))

        with self.subTest("in contract parameters are accepted"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            canvas.set_pop_up(widget, 0, 0, 4, 2)
            self.assertEqual((0, 0, (widget, 4, 2)), canvas.get_pop_up())
            self.assertIsNone(canvas.get_pop_up_anchor_height())
            self.assertIsNone(canvas.get_pop_up_margin())

        with self.subTest("a margin is kept with its pop-up"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            canvas.set_pop_up(widget, 0, 0, 4, 2, margin=(2, 1))
            self.assertEqual((2, 1), canvas.get_pop_up_margin())
            canvas.set_pop_up(widget, 0, 0, 4, 2)
            self.assertIsNone(canvas.get_pop_up_margin())

        with self.subTest("relative sizes are accepted"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            canvas.set_pop_up(widget, 0, 0, ("relative", 50), (urwid.RELATIVE, 100.0))
            self.assertEqual((0, 0, (widget, ("relative", 50), (urwid.RELATIVE, 100.0))), canvas.get_pop_up())

        with self.subTest("pack sizes are accepted"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            canvas.set_pop_up(widget, 0, 0, urwid.PACK, "pack")
            self.assertEqual((0, 0, (widget, urwid.PACK, "pack")), canvas.get_pop_up())

        with self.subTest("alignments are kept beside a zero position"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            self.assertEqual((None, None), canvas.get_pop_up_align())
            canvas.set_pop_up(widget, urwid.CENTER, 2, 4, 2)
            self.assertEqual((0, 2, (widget, 4, 2)), canvas.get_pop_up())
            self.assertEqual(("center", None), canvas.get_pop_up_align())
            canvas.set_pop_up(widget, 1, 2, 4, 2)
            self.assertEqual((None, None), canvas.get_pop_up_align())

        with self.subTest("an alignment of another pop-up at the same position is ignored"):
            aligned = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 1))
            aligned.set_pop_up(urwid.SolidFill("a"), urwid.CENTER, 1, 4, 2)
            plain = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 1))
            plain.set_pop_up(widget, 0, 0, 4, 2)
            # The second canvas starts on row 1, so both pop-ups end up at (0, 1) and its "pop up" entry wins.
            combined = urwid.CanvasCombine([(aligned, None, False), (plain, None, False)])
            self.assertIs(widget, combined.get_pop_up()[2][0])
            self.assertEqual((None, None), combined.get_pop_up_align())

        with self.subTest("a negative position opens the pop-up left of and above the canvas"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            canvas.set_pop_up(widget, -2, -3, 4, 2)
            self.assertEqual((-2, -3, (widget, 4, 2)), canvas.get_pop_up())

        with self.subTest("anchor height moves with the pop-up"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            canvas.set_pop_up(widget, 1, 2, 4, 2, anchor_height=1)
            self.assertEqual(1, canvas.get_pop_up_anchor_height())
            canvas.coords = canvas.translate_coords(3, 4)
            self.assertEqual((4, 6, (widget, 4, 2)), canvas.get_pop_up())
            self.assertEqual(1, canvas.get_pop_up_anchor_height())

        with self.subTest("a pop-up set without an anchor drops the previous anchor"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            canvas.set_pop_up(widget, 0, 0, 4, 2, anchor_height=1)
            canvas.set_pop_up(widget, 0, 0, 4, 2)
            self.assertIsNone(canvas.get_pop_up_anchor_height())

        with self.subTest("an anchor left by another pop-up is ignored"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            canvas.set_pop_up(widget, 0, 0, 4, 2, anchor_height=1)
            canvas.coords["pop up"] = (2, 3, (widget, 4, 2))
            self.assertIsNone(canvas.get_pop_up_anchor_height())

        with self.subTest("anchor width moves with the pop-up"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            self.assertIsNone(canvas.get_pop_up_anchor_width())
            canvas.set_pop_up(widget, 1, 2, 4, 2, anchor_width=3, anchor_side="right")
            canvas.coords = canvas.translate_coords(3, 4)
            self.assertEqual((3, "right"), canvas.get_pop_up_anchor_width())
            canvas.set_pop_up(widget, 1, 2, 4, 2, anchor_width=2)
            self.assertEqual((2, "left"), canvas.get_pop_up_anchor_width())
            canvas.set_pop_up(widget, 1, 2, 4, 2)
            self.assertIsNone(canvas.get_pop_up_anchor_width())

        with self.subTest("an anchor height of another pop-up at the same position is ignored"):
            anchored = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 1))
            anchored.set_pop_up(urwid.SolidFill("a"), 0, 1, 4, 2, anchor_height=1)
            plain = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 1))
            plain.set_pop_up(widget, 0, 0, 4, 2)
            # The second canvas starts on row 1, so both pop-ups end up at (0, 1) and its "pop up" entry wins.
            combined = urwid.CanvasCombine([(anchored, None, False), (plain, None, False)])
            self.assertIs(widget, combined.get_pop_up()[2][0])
            self.assertIsNone(combined.get_pop_up_anchor_height())

        with self.subTest("the anchor side callback moves with the pop-up and belongs to it"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            self.assertIsNone(canvas.get_pop_up_on_anchor_side())
            canvas.set_pop_up(widget, 1, 2, 4, 2, anchor_width=3, on_anchor_side=print)
            canvas.coords = canvas.translate_coords(3, 4)
            self.assertIs(print, canvas.get_pop_up_on_anchor_side())
            canvas.coords["pop up"] = (4, 6, (urwid.SolidFill("+"), 4, 2))
            self.assertIsNone(canvas.get_pop_up_on_anchor_side())

        with self.subTest("an anchor width of another pop-up at the same position is ignored"):
            anchored = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 1))
            anchored.set_pop_up(urwid.SolidFill("a"), 0, 1, 4, 2, anchor_width=2)
            plain = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 1))
            plain.set_pop_up(widget, 0, 0, 4, 2)
            # The second canvas starts on row 1, so both pop-ups end up at (0, 1) and its "pop up" entry wins.
            combined = urwid.CanvasCombine([(anchored, None, False), (plain, None, False)])
            self.assertIs(widget, combined.get_pop_up()[2][0])
            self.assertIsNone(combined.get_pop_up_anchor_width())

        def on_unhandled_key(key: str) -> str | None:
            return key

        def pass_key_below(key: str, send_below: typing.Callable[[str], str | None]) -> str | None:
            return send_below(key)

        with self.subTest("key callbacks move with the pop-up"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            self.assertIsNone(canvas.get_pop_up_unhandled_key())
            self.assertIsNone(canvas.get_pop_up_pass_key_below())
            canvas.set_pop_up(widget, 1, 2, 4, 2, on_unhandled_key=on_unhandled_key, pass_key_below=pass_key_below)
            canvas.coords = canvas.translate_coords(3, 4)
            self.assertIs(on_unhandled_key, canvas.get_pop_up_unhandled_key())
            self.assertIs(pass_key_below, canvas.get_pop_up_pass_key_below())

        with self.subTest("a pop-up set without a callback drops the previous callback"):
            canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
            canvas.set_pop_up(widget, 0, 0, 4, 2, on_unhandled_key=on_unhandled_key, pass_key_below=pass_key_below)
            canvas.set_pop_up(widget, 0, 0, 4, 2)
            self.assertIsNone(canvas.get_pop_up_unhandled_key())
            self.assertIsNone(canvas.get_pop_up_pass_key_below())

        with self.subTest("a callback left by another pop-up is ignored"):
            for other_pop_up in ((2, 3, (widget, 4, 2)), (0, 0, (urwid.SolidFill("+"), 4, 2))):
                canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
                canvas.set_pop_up(
                    widget,
                    0,
                    0,
                    4,
                    2,
                    on_unhandled_key=on_unhandled_key,
                    pass_key_below=pass_key_below,
                )
                canvas.coords["pop up"] = other_pop_up
                self.assertIsNone(canvas.get_pop_up_unhandled_key())
                self.assertIsNone(canvas.get_pop_up_pass_key_below())

    def test_finalize_twice_raises(self):
        widget = urwid.Text("")
        canv = urwid.TextCanvas()
        canv.finalize(widget, (10, 1), False)
        with self.assertRaises(urwid.CanvasError):
            canv.finalize(widget, (10, 1), False)

    def test_set_cursor_on_finalized_cacheable_canvas_raises(self):
        widget = urwid.Text("")
        canv = urwid.TextCanvas()
        canv.finalize(widget, (10, 1), False)
        with self.assertRaises(urwid.CanvasError):
            canv.cursor = (0, 0)

    def test_set_pop_up_on_finalized_cacheable_canvas_raises(self):
        widget = urwid.SolidFill("*")
        canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 10, 5))
        canv.finalize(widget, (10, 5), False)
        with self.assertRaises(urwid.CanvasError):
            canv.set_pop_up(widget, 0, 0, 4, 2)

    def ct(self, text, attr, exp_content):
        with self.subTest(text=text, attr=attr, exp_content=exp_content):
            c = urwid.TextCanvas([t.encode("iso8859-1") for t in text], attr)
            content = list(c.content())
            self.assertEqual(content, exp_content, f"got: {content!r} expected: {exp_content!r}")

    def ct2(self, text, attr, left, top, cols, rows, def_attr, exp_content):
        c = urwid.TextCanvas([t.encode("iso8859-1") for t in text], attr)
        content = list(c.content(left, top, cols, rows, def_attr))
        self.assertEqual(content, exp_content, f"got: {content!r} expected: {exp_content!r}")

    def test1(self):
        self.ct(["Hello world"], None, [[(None, None, b"Hello world")]])
        self.ct(["Hello world"], [[("a", 5)]], [[("a", None, b"Hello"), (None, None, b" world")]])
        self.ct(["Hi", "There"], None, [[(None, None, b"Hi   ")], [(None, None, b"There")]])
        # a line with no list of runs gets the default attribute, rather than being left out of the content
        self.ct(["Hi", "There"], [], [[(None, None, b"Hi   ")], [(None, None, b"There")]])
        self.ct(["Hi", "There"], [[("a", 1)]], [[("a", None, b"H"), (None, None, b"i   ")], [(None, None, b"There")]])

    def test_missing_character_set_lines_get_the_default_set(self):
        """A line with no list of character set runs gets the default set, rather than being left out."""
        canv = urwid.TextCanvas([b"Hi", b"There"], cs=[[("0", 1)]])
        self.assertEqual(
            [[(None, "0", b"H"), (None, None, b"i   ")], [(None, None, b"There")]],
            list(canv.content()),
        )

    def test2(self):
        self.ct2(
            ["Hello"],
            None,
            0,
            0,
            5,
            1,
            None,
            [[(None, None, b"Hello")]],
        )
        self.ct2(
            ["Hello"],
            None,
            1,
            0,
            4,
            1,
            None,
            [[(None, None, b"ello")]],
        )
        self.ct2(
            ["Hello"],
            None,
            0,
            0,
            4,
            1,
            None,
            [[(None, None, b"Hell")]],
        )
        self.ct2(
            ["Hi", "There"],
            None,
            1,
            0,
            3,
            2,
            None,
            [[(None, None, b"i  ")], [(None, None, b"her")]],
        )
        self.ct2(
            ["Hi", "There"],
            None,
            0,
            0,
            5,
            1,
            None,
            [[(None, None, b"Hi   ")]],
        )
        self.ct2(
            ["Hi", "There"],
            None,
            0,
            1,
            5,
            1,
            None,
            [[(None, None, b"There")]],
        )


class ZeroColumnTextCanvasTest(unittest.TestCase):
    def test_empty_text_renders_without_size(self):
        self.assertEqual([b""], urwid.Text("").render(()).text)

    def test_content_of_zero_column_canvas(self):
        canvas = urwid.Text("").render((0,))
        self.assertEqual([[]], list(canvas.content()))
        self.assertEqual([[]], list(urwid.CompositeCanvas(canvas).content()))

    def test_trim_outside_zero_column_canvas_raises(self):
        canvas = urwid.Text("").render((0,))
        with self.assertRaises(ValueError):
            list(canvas.content(trim_left=1))


class FinalizedCanvasErrorTest(unittest.TestCase):
    """Errors raised on misuse of a finalized canvas."""

    def test_repeated_misuse_does_not_keep_the_canvas_alive(self):
        """Each misuse of a finalized canvas raises its own error, so no traceback outlives its handler."""
        canv = urwid.TextCanvas([b"hi"])
        canv.finalize(urwid.Text("hi"), (2,), False)
        tracebacks = []
        for _ in range(5):
            # Not assertRaises: it strips the traceback, which hides the accumulation.
            try:
                canv.finalize(urwid.Text("hi"), (2,), False)
            except urwid.CanvasError as exc:
                tracebacks.append(len(traceback.extract_tb(exc.__traceback__)))
        canv_ref = weakref.ref(canv)
        del canv
        gc.collect()

        self.assertEqual([tracebacks[0]] * 5, tracebacks)
        self.assertIsNone(canv_ref())


class TextCanvasErrorTest(unittest.TestCase):
    def test_text_must_be_bytes(self):
        with self.assertRaises(urwid.CanvasError):
            urwid.TextCanvas(["not bytes"])

    def test_check_width_false_requires_int_maxcol(self):
        with self.assertRaises(TypeError):
            urwid.TextCanvas([b"hi"], check_width=False, maxcol=None)

    def test_text_wider_than_maxcol_raises(self):
        with self.assertRaises(urwid.CanvasError):
            urwid.TextCanvas([b"hello"], maxcol=3)

    def test_attribute_extending_beyond_text_raises(self):
        with self.assertRaises(urwid.CanvasError):
            urwid.TextCanvas([b"hi"], attr=[[(None, 5)]])

    def test_character_set_extending_beyond_text_raises(self):
        with self.assertRaises(urwid.CanvasError):
            urwid.TextCanvas([b"hi"], cs=[[(None, 5)]])

    def test_translated_coords_with_and_without_cursor(self):
        with_cursor = urwid.TextCanvas([b"hi"], cursor=(1, 0))
        self.assertEqual((4, 3), with_cursor.translated_coords(3, 3))

        without_cursor = urwid.TextCanvas([b"hi"])
        self.assertIsNone(without_cursor.translated_coords(3, 3))

    def test_cursor_shape(self):
        """Keep the shape with the cursor when it moves and when canvases are combined, and refuse a bad shape."""
        canv = urwid.CompositeCanvas(urwid.TextCanvas([b"hi"]))
        self.assertIsNone(canv.cursor_shape)
        with self.assertRaises(urwid.CanvasError):
            canv.cursor_shape = "bar"
        canv.cursor = (1, 0)
        with self.assertRaises(ValueError):
            canv.cursor_shape = "box"  # type: ignore[assignment]
        canv.cursor_shape = "bar"
        canv.cursor = (0, 0)
        self.assertEqual(((0, 0), "bar"), (canv.cursor, canv.cursor_shape))

        overlay = urwid.CanvasOverlay(canv, urwid.SolidCanvas(" ", 10, 3), 3, 1)
        joined = urwid.CanvasJoin([(urwid.SolidCanvas(" ", 4, 1), None, False, 4), (canv, None, True, 2)])
        combined = urwid.CanvasCombine([(urwid.SolidCanvas(" ", 2, 1), None, False), (canv, None, True)])
        for name, combination, cursor in (
            ("overlay", overlay, (3, 1)),
            ("join", joined, (4, 0)),
            ("combine", combined, (0, 1)),
        ):
            with self.subTest(name):
                self.assertEqual((cursor, "bar"), (combination.cursor, combination.cursor_shape))

        canv.cursor = None
        self.assertIsNone(canv.cursor_shape)

        canv.cursor = (0, 0)
        canv.finalize(urwid.Text("hi"), (2,), False)
        with self.assertRaises(urwid.CanvasError):
            canv.cursor_shape = "block"

    def test_content_trim_top_out_of_range_raises(self):
        canv = urwid.TextCanvas([b"a", b"b"])
        with self.assertRaises(ValueError):
            list(canv.content(trim_top=5))


class FocusAreaTest(unittest.TestCase):
    """The focus area that Canvas.finalize() records."""

    def test_finalize_records_the_area_of_a_selectable_widget_in_focus(self) -> None:
        """Only a selectable widget rendered in focus records its area."""
        selectable = urwid.SelectableIcon("x")
        for description, widget, focus, expected in (
            ("selectable in focus", selectable, True, (0, 0, 4, 2)),
            ("selectable out of focus", selectable, False, None),
            ("unselectable in focus", urwid.Text("x"), True, None),
        ):
            with self.subTest(description):
                canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 4, 2))
                canv.finalize(widget, (4, 2), focus)
                self.assertEqual(expected, canv.focus_area)

    def test_finalize_keeps_the_area_a_widget_inside_recorded(self) -> None:
        """The innermost selectable widget's area wins over the enclosing widget's."""
        canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 4, 2))
        canv.coords["focus"] = (1, 1, (2, 1))
        canv.finalize(urwid.SelectableIcon("x"), (4, 2), True)
        self.assertEqual((1, 1, 2, 1), canv.focus_area)

    def test_an_area_with_nothing_left_is_none(self) -> None:
        """An empty area reads as None and keeps an enclosing widget from recording its own."""
        for description, area in (("no columns", (1, 1, (0, 1))), ("no rows", (1, 1, (2, 0)))):
            with self.subTest(description):
                canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 4, 2))
                canv.coords["focus"] = area
                self.assertIsNone(canv.focus_area)
                canv.finalize(urwid.SelectableIcon("x"), (4, 2), True)
                self.assertIsNone(canv.focus_area, "an enclosing widget recorded its own area over the removed one")


class BlankCanvasTest(unittest.TestCase):
    def test_a_widget_rendering_the_shared_blank_canvas_raises(self) -> None:
        """The shared blank canvas is never finalized as the canvas a widget rendered."""

        class RendersBlank(urwid.Widget):
            _sizing = frozenset((urwid.FIXED,))

            def render(self, size: tuple[()], focus: bool = False) -> urwid.Canvas:
                return canvas.blank_canvas

        for focus in (False, True):
            with self.subTest(focus=focus):
                with self.assertRaises(urwid.CanvasError):
                    RendersBlank().render((), focus=focus)
                self.assertIsNone(canvas.blank_canvas.widget_info)

    def test_cols_and_rows_are_unknown(self):
        blank = urwid.BlankCanvas()
        with self.assertRaises(NotImplementedError):
            blank.cols()
        with self.assertRaises(NotImplementedError):
            blank.rows()

    def test_content_uses_the_default_attribute_when_given(self):
        blank = urwid.BlankCanvas()
        self.assertEqual([[(None, None, b"   ")]], list(blank.content(cols=3, rows=1)))
        self.assertEqual([[("a", None, b"   ")]], list(blank.content(cols=3, rows=1, attr={None: "a"})))

    def test_content_with_zero_rows_yields_nothing(self):
        blank = urwid.BlankCanvas()
        self.assertEqual([], list(blank.content(cols=3, rows=0)))


class SolidCanvasErrorTest(unittest.TestCase):
    def test_fill_char_not_exactly_one_column_wide_raises(self):
        with self.subTest("empty"), self.assertRaises(ValueError):
            urwid.SolidCanvas("", 3, 1)

        with self.subTest("double-width"), self.assertRaises(ValueError):
            urwid.SolidCanvas("\N{HIRAGANA LETTER A}", 3, 1)


class ApplyTextLayoutTest(unittest.TestCase):
    def setUp(self) -> None:
        self.old_encoding = get_encoding()

    def tearDown(self) -> None:
        urwid.set_encoding(self.old_encoding)

    def test_repeated_offsets_reset_the_attribute_walk(self) -> None:
        # Two lines that both cover text offsets 0-4: the first line leaves
        # the attribute walk sitting at offset 2 (the start of the "b" run),
        # so the second line's request for offset 0 is behind it and arange()
        # has to rewind instead of assuming offsets only increase.
        text = b"abcdefgh"
        attr = [("a", 2), ("b", 2), ("c", 4)]
        ls = [[(4, 0, 4)], [(4, 0, 4)]]

        result = list(canvas.apply_text_layout(text, attr, ls, 4).content())

        expected_line = [("a", None, b"ab"), ("b", None, b"cd")]
        self.assertEqual([expected_line, expected_line], result)

    def test_attribute_change_within_a_double_width_segment(self) -> None:
        # A single word-wrap segment can still contain more than one markup
        # attribute; when the encoding also changes the segment's byte width
        # (double-width euc-jp characters here), each attribute chunk has to
        # be re-encoded on its own to work out how many columns it used.
        urwid.set_encoding("euc-jp")
        text = "ああ"  # two double-width hiragana characters
        attr = [("a", 1), ("b", 1)]
        ls = [[(4, 0, 2)]]

        result = list(canvas.apply_text_layout(text, attr, ls, 4).content())

        self.assertEqual([[("a", None, b"\xa4\xa2"), ("b", None, b"\xa4\xa2")]], result)

    def test_inserted_spaces_take_the_attribute_at_their_offset(self) -> None:
        # Offset 0 is a text offset like any other: only an offset of None
        # draws the inserted spaces in the default attribute.
        text = b"abc"
        attr = [("x", 3)]
        for offs in (0, 1):
            with self.subTest(offs=offs):
                ls = [[(3, offs), (2, 0, 2)]]

                result = list(canvas.apply_text_layout(text, attr, ls, 5).content())

                self.assertEqual([[("x", None, b"   ab")]], result)

        with self.subTest(offs=None):
            ls = [[(3, None), (2, 0, 2)]]

            result = list(canvas.apply_text_layout(text, attr, ls, 5).content())

            self.assertEqual([[(None, None, b"   "), ("x", None, b"ab")]], result)

        with self.subTest("clipped wide character at offset 0"):
            # Clipping cuts the wide character in half and inserts a space at its offset.
            widget = urwid.Text(("x", "\N{CJK UNIFIED IDEOGRAPH-4E2D}ab"), align="right", wrap="clip")

            self.assertEqual([[("x", None, b" ab")]], list(widget.render((3,)).content()))
