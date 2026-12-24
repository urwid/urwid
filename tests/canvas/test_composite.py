from __future__ import annotations

import unittest

import urwid
from urwid import canvas
from urwid.util import get_encoding


class CanvasJoinTest(unittest.TestCase):
    def cjtest(self, desc, l, expected):
        l = [(c, None, False, n) for c, n in l]
        result = list(urwid.CanvasJoin(l).content())

        assert result == expected, f"{desc} expected {expected!r}, got {result!r}"

    def test(self):
        C = urwid.TextCanvas
        hello = C([b"hello"])
        there = C([b"there"], [[("a", 5)]])
        a = C([b"a"])
        hi = C([b"hi"])
        how = C([b"how"], [[("a", 1)]])
        dy = C([b"dy"])
        how_you = C([b"how", b"you"])

        self.cjtest("one", [(hello, 5)], [[(None, None, b"hello")]])
        self.cjtest(
            "two",
            [(hello, 5), (there, 5)],
            [[(None, None, b"hello"), ("a", None, b"there")]],
        )
        self.cjtest(
            "two space",
            [(hello, 7), (there, 5)],
            [[(None, None, b"hello"), (None, None, b"  "), ("a", None, b"there")]],
        )
        self.cjtest(
            "three space",
            [(hi, 4), (how, 3), (dy, 2)],
            [
                [(None, None, b"hi"), (None, None, b"  "), ("a", None, b"h"), (None, None, b"ow"), (None, None, b"dy")],
            ],
        )
        self.cjtest(
            "four space",
            [(a, 2), (hi, 3), (dy, 3), (a, 1)],
            [
                [
                    (None, None, b"a"),
                    (None, None, b" "),
                    (None, None, b"hi"),
                    (None, None, b" "),
                    (None, None, b"dy"),
                    (None, None, b" "),
                    (None, None, b"a"),
                ]
            ],
        )
        self.cjtest(
            "pile 2",
            [(how_you, 4), (hi, 2)],
            [
                [(None, None, b"how"), (None, None, b" "), (None, None, b"hi")],
                [(None, None, b"you"), (None, None, b" "), (None, None, b"  ")],
            ],
        )
        self.cjtest(
            "pile 2r",
            [(hi, 4), (how_you, 3)],
            [
                [(None, None, b"hi"), (None, None, b"  "), (None, None, b"how")],
                [(None, None, b"    "), (None, None, b"you")],
            ],
        )

    def test_shortcuts_are_attributed_to_the_joined_canvas_position(self) -> None:
        left = urwid.TextCanvas([b"hi"])
        left.shortcuts["k"] = "original"
        right = urwid.TextCanvas([b"there"])

        joined = urwid.CanvasJoin([(left, "left-pos", False, 2), (right, None, False, 5)])

        self.assertEqual({"k": "left-pos"}, joined.shortcuts)


class CanvasOverlayTest(unittest.TestCase):
    def setUp(self) -> None:
        self.old_encoding = get_encoding()

    def tearDown(self) -> None:
        urwid.set_encoding(self.old_encoding)

    def cotest(self, desc, bgt, bga, fgt, fga, l, r, et):
        with self.subTest(desc):
            bgt = bgt.encode("iso8859-1")
            fgt = fgt.encode("iso8859-1")
            bg = urwid.CompositeCanvas(urwid.TextCanvas([bgt], [bga]))
            fg = urwid.CompositeCanvas(urwid.TextCanvas([fgt], [fga]))
            bg.overlay(fg, l, 0)
            result = list(bg.content())
            assert result == et, f"{desc} expected {et!r}, got {result!r}"

    def test1(self):
        self.cotest(
            "left",
            "qxqxqxqx",
            [],
            "HI",
            [],
            0,
            6,
            [[(None, None, b"HI"), (None, None, b"qxqxqx")]],
        )
        self.cotest(
            "right",
            "qxqxqxqx",
            [],
            "HI",
            [],
            6,
            0,
            [[(None, None, b"qxqxqx"), (None, None, b"HI")]],
        )
        self.cotest(
            "center",
            "qxqxqxqx",
            [],
            "HI",
            [],
            3,
            3,
            [[(None, None, b"qxq"), (None, None, b"HI"), (None, None, b"xqx")]],
        )
        self.cotest(
            "center2",
            "qxqxqxqx",
            [],
            "HI  ",
            [],
            2,
            2,
            [[(None, None, b"qx"), (None, None, b"HI  "), (None, None, b"qx")]],
        )
        self.cotest(
            "full",
            "rz",
            [],
            "HI",
            [],
            0,
            0,
            [[(None, None, b"HI")]],
        )

    def test2(self):
        self.cotest(
            "same",
            "asdfghjkl",
            [("a", 9)],
            "HI",
            [("a", 2)],
            4,
            3,
            [[("a", None, b"asdf"), ("a", None, b"HI"), ("a", None, b"jkl")]],
        )
        self.cotest(
            "diff",
            "asdfghjkl",
            [("a", 9)],
            "HI",
            [("b", 2)],
            4,
            3,
            [[("a", None, b"asdf"), ("b", None, b"HI"), ("a", None, b"jkl")]],
        )
        self.cotest(
            "None end",
            "asdfghjkl",
            [("a", 9)],
            "HI  ",
            [("a", 2)],
            2,
            3,
            [[("a", None, b"as"), ("a", None, b"HI"), (None, None, b"  "), ("a", None, b"jkl")]],
        )
        self.cotest(
            "float end",
            "asdfghjkl",
            [("a", 3)],
            "HI",
            [("a", 2)],
            4,
            3,
            [[("a", None, b"asd"), (None, None, b"f"), ("a", None, b"HI"), (None, None, b"jkl")]],
        )
        self.cotest(
            "cover 2",
            "asdfghjkl",
            [("a", 5), ("c", 4)],
            "HI",
            [("b", 2)],
            4,
            3,
            [[("a", None, b"asdf"), ("b", None, b"HI"), ("c", None, b"jkl")]],
        )
        self.cotest(
            "cover 2-2",
            "asdfghjkl",
            [("a", 4), ("d", 1), ("e", 1), ("c", 3)],
            "HI",
            [("b", 2)],
            4,
            3,
            [[("a", None, b"asdf"), ("b", None, b"HI"), ("c", None, b"jkl")]],
        )

    def test3(self):
        urwid.set_encoding("euc-jp")
        self.cotest(
            "db0",
            "\xa1\xa1\xa1\xa1\xa1\xa1",
            [],
            "HI",
            [],
            2,
            2,
            [[(None, None, b"\xa1\xa1"), (None, None, b"HI"), (None, None, b"\xa1\xa1")]],
        )
        self.cotest(
            "db1",
            "\xa1\xa1\xa1\xa1\xa1\xa1",
            [],
            "OHI",
            [],
            1,
            2,
            [[(None, None, b" "), (None, None, b"OHI"), (None, None, b"\xa1\xa1")]],
        )
        self.cotest(
            "db2",
            "\xa1\xa1\xa1\xa1\xa1\xa1",
            [],
            "OHI",
            [],
            2,
            1,
            [[(None, None, b"\xa1\xa1"), (None, None, b"OHI"), (None, None, b" ")]],
        )
        self.cotest(
            "db3",
            "\xa1\xa1\xa1\xa1\xa1\xa1",
            [],
            "OHIO",
            [],
            1,
            1,
            [[(None, None, b" "), (None, None, b"OHIO"), (None, None, b" ")]],
        )


class CompositeCanvasWrapTest(unittest.TestCase):
    def test_wrap_preserves_dimensions_text_and_cursor(self) -> None:
        """Wrapping a rendered canvas keeps its size and allows cursor updates."""
        base = urwid.Edit("x").render((10,), focus=True)
        wrapped = urwid.CompositeCanvas(canv=base)

        self.assertEqual((10, 1), (wrapped.cols(), wrapped.rows()))
        self.assertEqual([b"x         "], wrapped.text)
        self.assertEqual((1, 0), wrapped.cursor)

        wrapped.cursor = (3, 0)
        self.assertEqual((3, 0), wrapped.cursor)

    def test_wrap_accepts_pop_up_metadata(self) -> None:
        """Pop-up placement is recorded on a wrapped canvas."""
        inner = urwid.SolidFill(" ").render((20, 10))
        popup = urwid.Text("hi")
        wrapped = urwid.CompositeCanvas(canv=inner)
        wrapped.set_pop_up(popup, 5, 3, 8, 4)

        self.assertEqual((20, 10), (wrapped.cols(), wrapped.rows()))
        self.assertEqual((5, 3, (popup, 8, 4)), wrapped.get_pop_up())

    def test_wrap_inherits_shortcuts_as_wrap(self) -> None:
        inner = urwid.SolidCanvas(" ", 3, 1)
        inner.shortcuts["x"] = "original"
        wrapped = urwid.CompositeCanvas(canv=inner)
        self.assertEqual({"x": "wrap"}, wrapped.shortcuts)


class CompositeCanvasDimensionsTest(unittest.TestCase):
    def test_rows_rejects_a_non_integer_row_count(self) -> None:
        canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 3, 1))
        canv.shards = [(1.5, canv.shards[0][1])]
        with self.assertRaises(TypeError):
            canv.rows()

    def test_cols_rejects_a_non_integer_column_count(self) -> None:
        canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 3, 1))
        num_rows, cviews = canv.shards[0]
        (trim_left, trim_top, _cols, rows, attr_map, cv) = cviews[0]
        canv.shards = [(num_rows, [(trim_left, trim_top, 1.5, rows, attr_map, cv)])]
        with self.assertRaises(TypeError):
            canv.cols()


class CompositeCanvasTrimTest(unittest.TestCase):
    def test_trim_argument_validation(self) -> None:
        canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 3, 5))

        with self.subTest("negative top"), self.assertRaises(ValueError):
            canv.trim(-1)

        with self.subTest("top at or beyond the row count"), self.assertRaises(ValueError):
            canv.trim(5)

    def test_trim_end_argument_validation(self) -> None:
        canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 3, 5))

        with self.subTest("non-positive end"), self.assertRaises(ValueError):
            canv.trim_end(0)

        with self.subTest("end beyond the row count"), self.assertRaises(ValueError):
            canv.trim_end(6)

    def test_trim_to_no_rows_keeps_the_width(self) -> None:
        for description, trim in (
            ("trim", lambda c: c.trim(0, 0)),
            ("trim below a top cut", lambda c: c.trim(2, 0)),
            ("trim_end", lambda c: c.trim_end(5)),
        ):
            with self.subTest(description):
                canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 3, 5))
                trim(canv)
                self.assertEqual((3, 0), (canv.cols(), canv.rows()))
                self.assertEqual([], list(canv.content()))

    def test_trim_drops_a_cursor_outside_the_kept_rows(self) -> None:
        for description, cursor, trim, expected in (
            ("above a top cut", (1, 0), lambda c: c.trim(2), None),
            ("below the kept rows", (1, 4), lambda c: c.trim(0, 3), None),
            ("trim to no rows", (1, 0), lambda c: c.trim(0, 0), None),
            ("trim_end", (1, 4), lambda c: c.trim_end(1), None),
            ("inside the kept rows", (1, 3), lambda c: c.trim(2), (1, 1)),
        ):
            with self.subTest(description):
                canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 3, 5))
                canv.cursor = cursor
                trim(canv)
                self.assertEqual(expected, canv.cursor)

    def test_side_trim_drops_a_cursor_outside_the_kept_columns(self) -> None:
        for description, cursor, left, right, expected in (
            ("left of a left cut", (0, 1), -1, 0, None),
            ("right of a right cut", (3, 1), 0, -1, None),
            ("cut on both sides", (3, 1), -1, -1, None),
            ("inside the kept columns", (2, 1), -1, -1, (1, 1)),
            ("pad on one side, cut on the other", (0, 1), 2, -1, (2, 1)),
        ):
            with self.subTest(description):
                canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 4, 3))
                canv.cursor = cursor
                canv.pad_trim_left_right(left, right)
                self.assertEqual(expected, canv.cursor)

    def test_trims_cut_the_focus_area(self) -> None:
        """Each trim cuts the area to the part left on the canvas, and a pad moves it."""
        for description, area, trim, expected in (
            ("trim above the area", (0, 2, (3, 2)), lambda c: c.trim(1), (0, 1, 3, 2)),
            ("trim into the area", (0, 2, (3, 2)), lambda c: c.trim(3), (0, 0, 3, 1)),
            ("trim below the area", (0, 1, (3, 2)), lambda c: c.trim(0, 2), (0, 1, 3, 1)),
            ("trim_end into the area", (0, 2, (3, 2)), lambda c: c.trim_end(2), (0, 2, 3, 1)),
            ("trim left into the area", (1, 0, (2, 5)), lambda c: c.pad_trim_left_right(-2, 0), (0, 0, 1, 5)),
            ("trim right into the area", (1, 0, (2, 5)), lambda c: c.pad_trim_left_right(0, -1), (1, 0, 1, 5)),
            ("trim top and bottom", (0, 1, (3, 3)), lambda c: c.pad_trim_top_bottom(-2, -2), (0, 0, 3, 1)),
            ("pad shifts the area", (1, 1, (1, 1)), lambda c: c.pad_trim_left_right(2, 1), (3, 1, 1, 1)),
            ("pad top shifts the area", (1, 1, (1, 1)), lambda c: c.pad_trim_top_bottom(2, 1), (1, 3, 1, 1)),
            ("trim removes the area", (0, 0, (3, 2)), lambda c: c.trim(2), None),
            ("trim_end removes the area", (0, 3, (3, 2)), lambda c: c.trim_end(2), None),
            ("trim left removes the area", (0, 0, (1, 5)), lambda c: c.pad_trim_left_right(-1, 0), None),
            ("trim to no rows", (0, 0, (3, 5)), lambda c: c.trim(0, 0), None),
        ):
            with self.subTest(description):
                canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 3, 5))
                canv.coords["focus"] = area
                trim(canv)
                self.assertEqual(expected, canv.focus_area)

    def test_a_cut_area_stays_cut_when_the_canvas_is_stacked(self) -> None:
        """The rows a trim removed do not come back as the rows of the canvas below."""
        canv = urwid.CompositeCanvas(urwid.SolidCanvas("x", 3, 5))
        canv.coords["focus"] = (0, 0, (3, 5))
        canv.trim_end(3)
        combined = urwid.CanvasCombine([(canv, None, True), (urwid.SolidCanvas("y", 3, 2), None, False)])
        self.assertEqual((0, 0, 3, 2), combined.focus_area)

    def test_mutation_on_finalized_canvas_raises(self) -> None:
        widget = urwid.SolidFill(" ")
        for description, mutate in (
            ("trim", lambda c: c.trim(1)),
            ("trim_end", lambda c: c.trim_end(1)),
            ("pad_trim_left_right", lambda c: c.pad_trim_left_right(1, 0)),
            ("pad_trim_top_bottom", lambda c: c.pad_trim_top_bottom(1, 0)),
            ("overlay", lambda c: c.overlay(urwid.CompositeCanvas(urwid.SolidCanvas(" ", 1, 1)), 0, 0)),
            ("fill_attr_apply", lambda c: c.fill_attr_apply({})),
            ("set_depends", lambda c: c.set_depends([])),
        ):
            with self.subTest(description):
                canv = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 3, 5))
                canv.finalize(widget, (3, 5), False)
                with self.assertRaises(urwid.CanvasError):
                    mutate(canv)


class CompositeCanvasOverlayValidationTest(unittest.TestCase):
    def test_overlay_rejects_a_mismatched_size(self) -> None:
        base = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 5, 5))

        with self.subTest("too wide"), self.assertRaises(ValueError):
            base.overlay(urwid.CompositeCanvas(urwid.SolidCanvas(" ", 3, 2)), 3, 0)

        with self.subTest("too tall"), self.assertRaises(ValueError):
            base.overlay(urwid.CompositeCanvas(urwid.SolidCanvas(" ", 2, 3)), 0, 3)

    def test_overlay_on_a_rowless_canvas_keeps_its_width(self) -> None:
        base = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 5, 5))
        base.trim(0, 0)  # no rows left to overlay onto
        self.assertEqual((5, 0), (base.cols(), base.rows()))

        base.overlay(urwid.CompositeCanvas(), 0, 0)  # empty, so it fits
        self.assertEqual((5, 0), (base.cols(), base.rows()))
        self.assertEqual([], list(base.content()))

    def test_overlay_of_a_rowless_canvas_changes_nothing(self) -> None:
        """A top canvas of no rows leaves the canvas as it is, wherever it is placed."""
        for top in (0, 1, 3):
            with self.subTest(top=top):
                base = urwid.CompositeCanvas(urwid.SolidCanvas("#", 4, 3))
                base.overlay(urwid.CompositeCanvas(urwid.SolidCanvas(" ", 2, 0)), 1, top)
                self.assertEqual([b"####"] * 3, base.text)


class CompositeCanvasFillAttrTest(unittest.TestCase):
    def test_fill_attr_sets_the_default_attribute(self) -> None:
        canv = urwid.CompositeCanvas(urwid.TextCanvas([b"hi"]))
        canv.fill_attr("a")
        self.assertEqual([[("a", None, b"hi")]], list(canv.content()))

    def test_fill_attr_apply(self) -> None:
        """Map the attribute of each run through every map applied, innermost first."""
        layered = urwid.LayeredAttr
        cases = (
            (
                # an outer map also maps what an inner map produced
                "maps are combined",
                b"hi",
                [("a", 2)],
                [{"a": "b"}, {"b": "c", "z": "z"}],
                [("c", None, b"hi")],
            ),
            (
                # an unnamed attribute is placed over the None attribute; one mapped to None shows it
                "unmapped attributes over the default",
                b"abcd",
                [("fg", 1), (None, 1), ("old", 1), ("gone", 1)],
                [{None: "bg", "old": "new", "gone": None}],
                [
                    (layered("fg", "bg"), None, b"a"),
                    ("bg", None, b"b"),
                    (layered("new", "bg"), None, b"c"),
                    ("bg", None, b"d"),
                ],
            ),
            (
                # every layer goes through the outer map, then over the outer None attribute
                "nested maps stack their defaults",
                b"ab",
                [("fg", 1)],
                [{None: "inner"}, {None: "outer", "inner": "mapped"}],
                [(layered("fg", "mapped", "outer"), None, b"a"), (layered("mapped", "outer"), None, b"b")],
            ),
            (
                "layers mapped to None are dropped",
                b"ab",
                [(layered("x", "y"), 1), (layered("x", "x2"), 1)],
                [{None: "bg", "x": None, "x2": None}],
                [(layered("y", "bg"), None, b"a"), ("bg", None, b"b")],
            ),
            (
                # a layer repeated next to itself is kept once, and a single remaining layer is unwrapped
                "mapped layers are merged",
                b"ab",
                [(layered("a", "b"), 1), (layered("c", "b"), 1)],
                [{"a": "x", "b": "x", "c": None}],
                [("x", None, b"a"), ("x", None, b"b")],
            ),
        )
        for name, text, runs, maps, expected in cases:
            with self.subTest(name):
                canv = urwid.CompositeCanvas(urwid.TextCanvas([text], [runs]))
                for mapping in maps:
                    canv.fill_attr_apply(mapping)
                self.assertEqual([expected], list(canv.content()))

    def test_solid_and_padding_take_the_default(self) -> None:
        canv = urwid.CompositeCanvas(urwid.SolidCanvas("-", 2, 1))
        canv.pad_trim_left_right(0, 1)
        canv.fill_attr("bg")
        self.assertEqual([[("bg", None, b"--"), ("bg", None, b" ")]], list(canv.content()))


class CanvasPadTrimTopBottomTest(unittest.TestCase):
    def test_pad_top_and_bottom(self) -> None:
        canvas = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 3, 1))

        canvas.pad_trim_top_bottom(1, 2)

        self.assertEqual(4, canvas.rows())
        self.assertEqual(3, canvas.cols())
        self.assertEqual([b"   ", b"   ", b"   ", b"   "], canvas.text)

    def test_trim_bottom(self) -> None:
        canvas = urwid.CompositeCanvas(urwid.TextCanvas([b"a", b"b", b"c", b"d", b"e"]))

        canvas.pad_trim_top_bottom(0, -2)

        self.assertEqual(3, canvas.rows())
        self.assertEqual([b"a", b"b", b"c"], canvas.text)

    def test_trim_top(self) -> None:
        canvas = urwid.CompositeCanvas(urwid.TextCanvas([b"a", b"b", b"c"]))

        canvas.pad_trim_top_bottom(-1, 0)

        self.assertEqual(2, canvas.rows())
        self.assertEqual([b"b", b"c"], canvas.text)


class CanvasCombineTest(unittest.TestCase):
    def test_stacks_canvases_vertically(self) -> None:
        top = urwid.Text("top").render(())
        middle = urwid.Text("mid").render(())
        bottom = urwid.Text("bot").render(())

        combined = urwid.CanvasCombine(
            [
                (top, None, False),
                (middle, None, True),
                (bottom, None, False),
            ]
        )

        self.assertEqual(3, combined.rows())
        self.assertEqual(3, combined.cols())
        self.assertEqual([b"top", b"mid", b"bot"], combined.text)

    def test_moves_the_focus_area_with_its_canvas(self) -> None:
        """Stacking and joining move the area to where its canvas lands."""
        top = urwid.CompositeCanvas(urwid.SolidCanvas("t", 3, 2))
        focused = urwid.CompositeCanvas(urwid.SolidCanvas("f", 3, 2))
        focused.coords["focus"] = (1, 0, (2, 1))

        combined = urwid.CanvasCombine([(top, None, False), (focused, None, True)])
        joined = urwid.CanvasJoin([(top, None, False, 4), (focused, None, True, 3)])

        self.assertEqual((1, 2, 2, 1), combined.focus_area)
        self.assertEqual((5, 0, 2, 1), joined.focus_area)

    def test_shortcuts_are_attributed_to_the_stacked_canvas_position(self) -> None:
        top = urwid.Text("top").render(())
        top.shortcuts["k"] = "original"
        bottom = urwid.Text("bot").render(())

        combined = urwid.CanvasCombine([(top, "top-pos", False), (bottom, None, False)])

        self.assertEqual({"k": "top-pos"}, combined.shortcuts)


class CanvasOverlayFunctionTest(unittest.TestCase):
    def test_text_canvases_can_be_overlaid(self) -> None:
        top = urwid.TextCanvas([b"a"])
        bottom = urwid.TextCanvas([b"xyz"])

        overlayed = canvas.CanvasOverlay(top, bottom, 0, 0)

        self.assertEqual([b"ayz"], overlayed.text)
        self.assertEqual([b"a"], top.text)
        self.assertEqual([b"xyz"], bottom.text)

    def test_finalized_text_canvas_preserves_cursor_and_attributes(self) -> None:
        top = urwid.TextCanvas([b"ab"], [[("foreground", 1), (None, 1)]], cursor=(1, 0))
        top.finalize(urwid.Text("ab"), (2,), True)
        bottom = urwid.SolidCanvas(".", 5, 3)

        overlayed = canvas.CanvasOverlay(top, bottom, 1, 1)

        self.assertEqual([b".....", b".ab..", b"....."], overlayed.text)
        self.assertEqual((2, 1), overlayed.cursor)
        self.assertEqual((1, 0), top.cursor)
        self.assertEqual(
            [(None, None, b"."), ("foreground", None, b"a"), (None, None, b"b"), (None, None, b"..")],
            list(overlayed.content())[1],
        )
        self.assertIs(top, overlayed.children[0][2].children[0][2])

    def test_plain_foreground_widget_invalidates_cached_overlay(self) -> None:
        foreground = urwid.Text("a")
        background = urwid.Text("xyz")
        owner = urwid.Text("overlay")
        overlayed = canvas.CanvasOverlay(foreground.render((1,)), background.render((3,)), 0, 0)
        overlayed.finalize(owner, (3,), False)
        urwid.CanvasCache.store(type(owner), overlayed)
        self.assertIs(overlayed, urwid.CanvasCache.fetch(owner, type(owner), (3,), False))

        foreground.set_text("b")

        self.assertIsNone(urwid.CanvasCache.fetch(owner, type(owner), (3,), False))

    def test_solid_foreground_canvas_at_an_offset(self) -> None:
        top = urwid.SolidCanvas("#", 2, 2)
        top.shortcuts["k"] = "original"
        bottom = urwid.SolidCanvas(".", 5, 3)
        bottom.shortcuts["b"] = "background"

        overlayed = canvas.CanvasOverlay(top, bottom, 1, 1)

        self.assertEqual([b".....", b".##..", b".##.."], overlayed.text)
        self.assertEqual({"k": "fg"}, overlayed.shortcuts)
        self.assertEqual({"k": "original"}, top.shortcuts)
        self.assertEqual({"b": "background"}, bottom.shortcuts)

    def test_shortcuts_from_the_top_canvas_are_marked_fg(self) -> None:
        top = urwid.CompositeCanvas(urwid.SolidCanvas(" ", 2, 2))
        top.shortcuts["k"] = "original"
        bottom = urwid.SolidCanvas(" ", 5, 5)

        overlayed = canvas.CanvasOverlay(top, bottom, 1, 1)

        self.assertEqual({"k": "fg"}, overlayed.shortcuts)
        self.assertEqual((5, 5), (overlayed.cols(), overlayed.rows()))
        self.assertIs(top, overlayed.children[0][2])


class CanvasPadTrimTest(unittest.TestCase):
    def cptest(self, desc, ct, ca, l, r, et):
        with self.subTest(desc):
            ct = ct.encode("iso8859-1")
            c = urwid.CompositeCanvas(urwid.TextCanvas([ct], [ca]))
            c.pad_trim_left_right(l, r)
            result = list(c.content())
            self.assertEqual(result, et, f"{desc} expected {et!r}, got {result!r}")

    def test1(self):
        self.cptest("none", "asdf", [], 0, 0, [[(None, None, b"asdf")]])
        self.cptest("left pad", "asdf", [], 2, 0, [[(None, None, b"  "), (None, None, b"asdf")]])
        self.cptest("right pad", "asdf", [], 0, 2, [[(None, None, b"asdf"), (None, None, b"  ")]])

    def test2(self):
        self.cptest("left trim", "asdf", [], -2, 0, [[(None, None, b"df")]])
        self.cptest("right trim", "asdf", [], 0, -2, [[(None, None, b"as")]])

    def test_pad_covers_a_trailing_shard_of_no_rows(self):
        """Padding reaches a shard of no rows after the last row, so canvases joined next to it still render."""
        narrow = urwid.CompositeCanvas(urwid.SolidCanvas("d", 1, 0))
        narrow.pad_trim_left_right(0, 1)
        rowless = urwid.CompositeCanvas(
            urwid.CanvasCombine(
                [(urwid.CompositeCanvas(urwid.SolidCanvas("d", 2, 0)), None, False), (narrow, None, False)]
            )
        )
        rowless.pad_trim_left_right(1, 0)
        rowless.pad_trim_top_bottom(0, 3)
        blank = urwid.CompositeCanvas(urwid.SolidCanvas("b", 4, 0))
        blank.pad_trim_top_bottom(0, 3)
        joined = urwid.CanvasJoin(
            [
                (rowless, None, False, 3),
                (urwid.TextCanvas([b"h", b"g", b"q"], maxcol=1), None, False, 1),
                (blank, None, False, 4),
            ]
        )
        self.assertEqual([b"   h    ", b"   g    ", b"   q    "], joined.text)
