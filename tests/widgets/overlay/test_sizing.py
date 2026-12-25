from __future__ import annotations

import warnings

import urwid
import urwid.testing
from tests.util import FocusHeightWidget
from tests.widgets.overlay.util import OverlayTestBase, make_table_dialog
from urwid.widget import overlay as overlay_mod


class FixedCursorSolidFill(urwid.SolidFill):
    """A box widget reporting a cursor row far beyond any size it will ever be rendered at."""

    def get_cursor_coords(self, size: tuple[int, int]) -> tuple[int, int]:
        return 0, 100


class ZeroHeightFixed(urwid.Widget):
    """A FIXED widget whose `pack()` reports zero rows."""

    _sizing = frozenset((urwid.FIXED,))

    def pack(self, size: tuple[()] = (), focus: bool = False) -> tuple[int, int]:
        return 5, 0

    def render(self, size: tuple[()] | tuple[int, int], focus: bool = False) -> urwid.Canvas:
        maxcol, maxrow = size or (5, 0)
        return urwid.SolidCanvas(" ", maxcol, maxrow)


class OverlaySizingTest(OverlayTestBase):
    def test_sizing_flow_fixed(self) -> None:
        top_w = urwid.Text("Flow and Fixed widget")
        bottom_w = urwid.SolidFill("#")
        widgets = {"top_w": top_w, "bottom_w": bottom_w}

        for description, kwargs, sizing in (
            (
                "Fixed render no size",
                {
                    **widgets,
                    "align": urwid.CENTER,
                    "width": None,
                    "valign": urwid.MIDDLE,
                    "height": None,
                },
                frozenset((urwid.BOX, urwid.FIXED)),
            ),
            (
                "Fixed render + corners",
                {
                    **widgets,
                    "align": urwid.CENTER,
                    "width": None,
                    "valign": urwid.MIDDLE,
                    "height": None,
                    "left": 1,
                    "right": 1,
                    "top": 1,
                    "bottom": 1,
                },
                frozenset((urwid.BOX, urwid.FIXED)),
            ),
            (
                "Fixed render from FLOW",
                {
                    **widgets,
                    "align": urwid.CENTER,
                    "width": 10,
                    "valign": urwid.MIDDLE,
                    "height": None,
                },
                frozenset((urwid.BOX, urwid.FLOW, urwid.FIXED)),
            ),
            (
                "Fixed render from FLOW + corners",
                {
                    **widgets,
                    "align": urwid.CENTER,
                    "width": 10,
                    "valign": urwid.MIDDLE,
                    "height": None,
                    "left": 1,
                    "right": 1,
                    "top": 1,
                    "bottom": 1,
                },
                frozenset((urwid.BOX, urwid.FLOW, urwid.FIXED)),
            ),
        ):
            with self.subTest(description):
                widget = urwid.Overlay(**kwargs)
                self.assertEqual(sizing, widget.sizing())

                def_cols, def_rows = top_w.pack()

                if kwargs["width"] is None:
                    args_cols = def_cols
                else:
                    args_cols = kwargs["width"]

                cols = args_cols + kwargs.get("left", 0) + kwargs.get("right", 0)
                rows = top_w.rows((args_cols,)) + kwargs.get("top", 0) + kwargs.get("bottom", 0)
                self.assertEqual((cols, rows), widget.pack(()))

                canvas = widget.render(())
                self.assertEqual(cols, canvas.cols())
                self.assertEqual(rows, canvas.rows())

        with self.subTest("Fixed Relative"):
            min_width = 23
            relative_width = 90
            widget = urwid.Overlay(
                top_w,
                bottom_w,
                align=urwid.CENTER,
                width=(urwid.RELATIVE, relative_width),
                valign=urwid.MIDDLE,
                height=None,
                min_width=23,
            )
            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW, urwid.FIXED)), widget.sizing())

            cols = int(min_width * 100 / relative_width + 0.5)
            rows = top_w.rows((min_width,))
            self.assertEqual((cols, rows), widget.pack(()))
            canvas = widget.render(())
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

            self.assertEqual("#Flow and Fixed widget  ##", str(canvas))

        with self.subTest("Flow Relative"):
            cols = 25
            min_width = 23
            relative_width = 90
            widget = urwid.Overlay(
                top_w,
                bottom_w,
                align=urwid.CENTER,
                width=(urwid.RELATIVE, relative_width),
                valign=urwid.MIDDLE,
                height=None,
                min_width=23,
            )
            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW, urwid.FIXED)), widget.sizing())

            rows = top_w.rows((min_width,))
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

            self.assertEqual("#Flow and Fixed widget  #", str(canvas))

        with self.subTest("Fixed Relative + corners"):
            min_width = 23
            relative_width = 90
            widget = urwid.Overlay(
                top_w,
                bottom_w,
                align=urwid.CENTER,
                width=(urwid.RELATIVE, relative_width),
                valign=urwid.MIDDLE,
                height=None,
                min_width=23,
                top=1,
                bottom=1,
            )
            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW, urwid.FIXED)), widget.sizing())

            cols = int(min_width * 100 / relative_width + 0.5)
            rows = top_w.rows((min_width,)) + 2
            self.assertEqual((cols, rows), widget.pack(()))
            canvas = widget.render(())
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

            self.assertEqual(
                "##########################\n#Flow and Fixed widget  ##\n##########################",
                str(canvas),
            )

        with self.subTest("Fixed Relative + corners"):
            cols = 25
            min_width = 23
            relative_width = 90
            widget = urwid.Overlay(
                top_w,
                bottom_w,
                align=urwid.CENTER,
                width=(urwid.RELATIVE, relative_width),
                valign=urwid.MIDDLE,
                height=None,
                min_width=23,
                top=1,
                bottom=1,
            )
            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW, urwid.FIXED)), widget.sizing())

            rows = top_w.rows((min_width,)) + 2
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

            self.assertEqual(
                "#########################\n#Flow and Fixed widget  #\n#########################",
                str(canvas),
            )

    def test_sizing_box_fixed_given(self):
        top_w = urwid.SolidFill("*")
        bottom_w = urwid.SolidFill("#")

        min_width = 5
        min_height = 3

        widget = urwid.Overlay(
            top_w,
            bottom_w,
            align=urwid.CENTER,
            width=min_width,
            valign=urwid.MIDDLE,
            height=min_height,
            top=1,
            bottom=1,
            left=2,
            right=2,
        )
        self.assertEqual(frozenset((urwid.BOX, urwid.FLOW, urwid.FIXED)), widget.sizing())

        cols = min_width + 4
        rows = min_height + 2
        for description, call_args in (
            ("All GIVEN FIXED", ()),
            ("ALL GIVEN FLOW", (cols,)),
            ("ALL GIVEN BOX", (cols, rows)),
        ):
            with self.subTest(description):
                self.assertEqual((cols, rows), widget.pack(call_args))
                canvas = widget.render(call_args)
                self.assertEqual(cols, canvas.cols())
                self.assertEqual(rows, canvas.rows())

                self.assertEqual(
                    [
                        "#########",
                        "##*****##",
                        "##*****##",
                        "##*****##",
                        "#########",
                    ],
                    [line.decode("utf-8") for line in canvas.text],
                )

    def test_sizing_box_fixed_relative(self):
        top_w = urwid.SolidFill("*")
        bottom_w = urwid.SolidFill("#")

        relative_width = 50
        relative_height = 50
        min_width = 4
        min_height = 2

        widget = urwid.Overlay(
            top_w,
            bottom_w,
            align=urwid.CENTER,
            width=(urwid.RELATIVE, relative_width),
            valign=urwid.MIDDLE,
            height=(urwid.RELATIVE, relative_height),
            min_width=min_width,
            min_height=min_height,
            top=1,
            bottom=1,
            left=2,
            right=2,
        )
        cols = int(min_width * 100 / relative_width + 0.5)
        rows = int(min_height * 100 / relative_height + 0.5)
        for description, call_args in (
            ("All GIVEN FIXED", ()),
            ("ALL GIVEN FLOW", (cols,)),
            ("ALL GIVEN BOX", (cols, rows)),
        ):
            with self.subTest(description):
                self.assertEqual(frozenset((urwid.BOX, urwid.FLOW, urwid.FIXED)), widget.sizing())

                self.assertEqual((cols, rows), widget.pack(call_args))
                canvas = widget.render(call_args)
                self.assertEqual(cols, canvas.cols())
                self.assertEqual(rows, canvas.rows())

                self.assertEqual(
                    [
                        "########",
                        "##****##",
                        "##****##",
                        "########",
                    ],
                    [line.decode("utf-8") for line in canvas.text],
                )

    def test_relative(self):
        ovl = urwid.Overlay(
            urwid.Text("aaa"),
            urwid.SolidFill(urwid.SolidFill.Symbols.LITE_SHADE),
            width=urwid.PACK,
            height=urwid.PACK,
            align=(urwid.RELATIVE, 30),
            valign=(urwid.RELATIVE, 70),
        )
        self.assertEqual(
            ovl.contents[1][1],
            (urwid.RELATIVE, 30, urwid.PACK, None, None, 0, 0, urwid.RELATIVE, 70, urwid.PACK, None, None, 0, 0),
        )
        self.assertEqual(
            (
                "░░░░░░░░░░░░░░░░░░░░",
                "░░░░░░░░░░░░░░░░░░░░",
                "░░░░░░░░░░░░░░░░░░░░",
                "░░░░░░░░░░░░░░░░░░░░",
                "░░░░░░░░░░░░░░░░░░░░",
                "░░░░░░░░░░░░░░░░░░░░",
                "░░░░░aaa░░░░░░░░░░░░",
                "░░░░░░░░░░░░░░░░░░░░",
                "░░░░░░░░░░░░░░░░░░░░",
                "░░░░░░░░░░░░░░░░░░░░",
            ),
            ovl.render((20, 10)).decoded_text,
        )

    def test_pack_width_not_fitting_is_clipped(self):
        """An oversized PACK width is clipped into the available columns instead of raising.

        Regression test: negative padding used to be passed to the canvas overlay as a position,
        producing a canvas wider than the size requested.
        """
        top_w = urwid.Text("Some long text")
        self.assertEqual((14, 1), top_w.pack(()))

        ovl = urwid.Overlay(
            top_w,
            urwid.SolidFill("#"),
            urwid.CENTER,
            urwid.PACK,
            urwid.MIDDLE,
            urwid.PACK,
        )
        self.assertEqual((-2, -2, 1, 1), ovl.calculate_padding_filler((10, 3), False))

        canvas = ovl.render((10, 3))
        self.assertEqual(10, canvas.cols())
        self.assertEqual(3, canvas.rows())
        self.assertEqual(("##########", "me long te", "##########"), canvas.decoded_text)

        with self.subTest("clipped on both axes"):
            top_w = urwid.LineBox(urwid.Text("Some long text"))
            self.assertEqual((16, 3), top_w.pack(()))

            ovl = urwid.Overlay(
                top_w,
                urwid.SolidFill("#"),
                urwid.CENTER,
                urwid.PACK,
                urwid.MIDDLE,
                urwid.PACK,
            )
            self.assertEqual((-3, -3, 0, -1), ovl.calculate_padding_filler((10, 2), False))

            canvas = ovl.render((10, 2))
            self.assertEqual(10, canvas.cols())
            self.assertEqual(2, canvas.rows())
            self.assertEqual(("──────────", "me long te"), canvas.decoded_text)

    def test_pack_height_measured_at_top_widget_width(self):
        """A PACK height is measured at the width top_w is given, not at the full width.

        Regression test for https://github.com/urwid/urwid/issues/471: the row count was measured
        at the full width of the overlay, so a wrapping flow widget was placed too low
        and mouse events below the wrapped text were dropped.
        """
        check_box = urwid.CheckBox("x")
        top_w = urwid.Pile([urwid.Text("one two three"), check_box])
        self.assertEqual(4, top_w.rows((5,)))
        self.assertEqual(2, top_w.rows((20,)))

        ovl = urwid.Overlay(top_w, urwid.SolidFill("#"), urwid.CENTER, 5, urwid.MIDDLE, urwid.PACK)
        self.assertEqual((7, 8, 3, 3), ovl.calculate_padding_filler((20, 10), False))

        self.assertEqual(
            (
                "####################",
                "####################",
                "####################",
                "#######one  ########",
                "#######two  ########",
                "#######three########",
                "#######[ ] x########",
                "####################",
                "####################",
                "####################",
            ),
            ovl.render((20, 10)).decoded_text,
        )

        # the check box is rendered on the last row of top_w, so a click there must reach it
        self.assertTrue(ovl.mouse_event((20, 10), "mouse press", 1, 8, 6, True))
        self.assertTrue(check_box.state)


class OverlayShrinkToFitTest(OverlayTestBase):
    def test_get_cursor_coords_none_without_support(self) -> None:
        ovl = urwid.Overlay(urwid.SolidFill("*"), urwid.SolidFill("#"), urwid.CENTER, 10, urwid.MIDDLE, 5)
        self.assertIsNone(ovl.get_cursor_coords((20, 10)))
        # the top widget supports cursors but has none to show
        ovl = urwid.Overlay(urwid.Filler(urwid.Text("x")), urwid.SolidFill("#"), urwid.CENTER, 10, urwid.MIDDLE, 5)
        self.assertIsNone(ovl.get_cursor_coords((20, 10)))

    def test_get_cursor_coords_flow_top_widget(self) -> None:
        """A flow top widget gets a flow size, as it does for render."""
        ovl = urwid.Overlay(urwid.Edit("", "ab"), urwid.SolidFill("#"), urwid.CENTER, 10, urwid.MIDDLE, urwid.PACK)
        self.assertEqual((7, 2), ovl.get_cursor_coords((20, 5)))

    def test_get_cursor_coords_clamped_to_last_row(self) -> None:
        ovl = urwid.Overlay(FixedCursorSolidFill("*"), urwid.SolidFill("#"), urwid.CENTER, 5, urwid.MIDDLE, 5)
        self.assertEqual((0, 4), ovl.get_cursor_coords((5, 5)))

    def test_no_cursor_in_clipped_rows(self) -> None:
        """A cursor in the rows cut off a top widget taller than the overlay is not reported."""
        edit = urwid.Edit("", "a\nb\nc\nd", multiline=True)
        ovl = urwid.Overlay(edit, urwid.SolidFill("#"), urwid.LEFT, 5, urwid.TOP, urwid.PACK)
        for edit_pos, expected in ((2, (0, 1)), (4, None), (6, None)):
            with self.subTest(edit_pos=edit_pos):
                edit.edit_pos = edit_pos
                self.assertEqual(expected, ovl.render((5, 2), focus=True).cursor)
                self.assertEqual(expected, ovl.get_cursor_coords((5, 2)))
                # ListBox raises if the two disagree
                urwid.ListBox([urwid.BoxAdapter(ovl, 2)]).render((5, 4), focus=True)

    def test_calculate_padding_filler_raises_for_zero_height_fixed(self) -> None:
        ovl = urwid.Overlay(ZeroHeightFixed(), urwid.SolidFill("#"), urwid.CENTER, None, urwid.MIDDLE, None)
        with self.assertRaises(overlay_mod.OverlayError):
            ovl.calculate_padding_filler((10, 5), False)

    def test_margins_leave_no_rows_for_a_box_top_widget(self) -> None:
        """The top widget is rendered at no rows when the margins take every row, and only the bottom shows."""
        ovl = urwid.Overlay(
            urwid.SolidFill("x"),
            urwid.SolidFill("#"),
            urwid.CENTER,
            4,
            urwid.MIDDLE,
            (urwid.RELATIVE, 100),
            top=1,
            bottom=1,
        )
        self.assertEqual(["######", "######"], urwid.testing.render_text(ovl, (6, 2)))
        urwid.testing.check_box_sizing(ovl)

    def test_calculate_padding_filler_shrinks_bottom_for_oversized_flow(self) -> None:
        """A PACK-height flow widget taller than maxrow has its bottom filler go negative instead of raising."""
        top_w = urwid.Text("one two three four five six seven eight nine ten")
        ovl = urwid.Overlay(top_w, urwid.SolidFill("#"), urwid.CENTER, 5, urwid.TOP, None)
        height = top_w.rows((5,))
        self.assertGreater(height, 3)
        self.assertEqual((0, 0, 0, 3 - height), ovl.calculate_padding_filler((5, 3), False))

    def test_shrink_to_fit(self) -> None:
        """With shrink_to_fit, a PACK top widget taller than the screen is rendered as a box at the screen rows.

        It keeps its border and scrolls.
        A top widget that fits is rendered at its flow size, and the flag off clips the top widget as before.
        """
        flow_text = urwid.testing.render_text(make_table_dialog(6).top_w, (6,), focus=True)
        self.assertEqual(8, len(flow_text))
        clipped = make_table_dialog(6)
        self.assertEqual(flow_text[:4], urwid.testing.render_text(clipped, (6, 4), focus=True))

        ovl = make_table_dialog(6, shrink_to_fit=True)
        self.assertEqual((0, 0, 0, 0), ovl.calculate_padding_filler((6, 4), True))
        self.assertEqual((6, 4), ovl.top_w_size((6, 4), 0, 0, 0, 0))
        self.assertEqual(
            ["┌────┐", "│r0  │", "│r1  │", "└────┘"],
            urwid.testing.render_text(ovl, (6, 4), focus=True),
        )
        self.assertEqual([], urwid.testing.press(ovl, (6, 4), *["down"] * 5))
        self.assertEqual(
            ["┌────┐", "│r4  │", "│r5  │", "└────┘"],
            urwid.testing.render_text(ovl, (6, 4), focus=True),
        )
        self.assertEqual((6,), ovl.top_w_size((6, 9), *ovl.calculate_padding_filler((6, 9), True)))
        self.assertEqual([*flow_text, "######"], urwid.testing.render_text(ovl, (6, 9), focus=True))
        urwid.testing.check_box_sizing(ovl)

    def test_shrink_to_fit_with_margins(self) -> None:
        """The rows between the top and bottom margins are the box a top widget taller than them is rendered at.

        A negative margin adds no rows to that box.
        """
        for margins, fillers, lines in (
            (
                {"top": 1, "bottom": 1},
                (0, 0, 1, 1),
                ["######", "┌────┐", "│r0  │", "│r1  │", "└────┘", "######"],
            ),
            (
                {"top": -1},
                (0, 0, 0, 0),
                ["┌────┐", "│r0  │", "│r1  │", "│r2  │", "│r3  │", "└────┘"],
            ),
        ):
            with self.subTest(**margins):
                ovl = make_table_dialog(6, shrink_to_fit=True, **margins)
                self.assertEqual(fillers, ovl.calculate_padding_filler((6, 6), True))
                self.assertEqual(lines, urwid.testing.render_text(ovl, (6, 6), focus=True))

    def test_shrink_to_fit_focus_dependent_height(self) -> None:
        """A top widget taller than the rows available only in focus is rendered as a box in either focus.

        A box canvas has the rows it is given, so it matches the fillers of either focus.
        """
        ovl = urwid.Overlay(
            FocusHeightWidget(),
            urwid.SolidFill("#"),
            urwid.LEFT,
            4,
            urwid.TOP,
            urwid.PACK,
            shrink_to_fit=True,
        )
        size = (4, 3)
        for focus, fillers, lines in (
            (False, (0, 0, 0, 1), ["xxxx", "xxxx", "####"]),
            (True, (0, 0, 0, 0), ["xxxx", "xxxx", "xxxx"]),
        ):
            with self.subTest(focus=focus):
                self.assertEqual(fillers, ovl.calculate_padding_filler(size, focus))
                self.assertEqual((4, 3 - fillers[3]), ovl.top_w_size(size, *fillers))
                self.assertEqual(lines, urwid.testing.render_text(ovl, size, focus=focus))

    def test_shrink_to_fit_input_sizes(self) -> None:
        """Keys, mouse events and the cursor reach a top widget taller than the screen at the box size.

        With the flag off they reach it at the flow size.
        """
        for shrink_to_fit, top_w_size in ((True, (4, 3)), (False, (4,))):
            with self.subTest(shrink_to_fit=shrink_to_fit):
                top_w = FocusHeightWidget()
                ovl = urwid.Overlay(
                    top_w,
                    urwid.SolidFill("#"),
                    urwid.LEFT,
                    4,
                    urwid.TOP,
                    urwid.PACK,
                    shrink_to_fit=shrink_to_fit,
                )
                size = (4, 3)
                self.assertEqual("x", ovl.keypress(size, "x"))
                self.assertEqual((0, 0), ovl.get_cursor_coords(size))
                self.assertTrue(ovl.mouse_event(size, "mouse press", 1, 0, 0, True))
                self.assertEqual(
                    [(method, top_w_size) for method in ("keypress", "get_cursor_coords", "mouse_event")],
                    top_w.sizes,
                )

    def test_shrink_to_fit_without_box_support(self) -> None:
        """A top widget without BOX support is clipped with the flag set, as without it."""
        top_w = urwid.Text("one two three four five six seven eight nine ten")
        height = top_w.rows((5,))
        for shrink_to_fit in (False, True):
            with self.subTest(shrink_to_fit=shrink_to_fit):
                ovl = urwid.Overlay(
                    top_w,
                    urwid.SolidFill("#"),
                    urwid.CENTER,
                    5,
                    urwid.TOP,
                    None,
                    shrink_to_fit=shrink_to_fit,
                )
                self.assertEqual((0, 0, 0, 3 - height), ovl.calculate_padding_filler((5, 3), False))
                self.assertEqual((5,), ovl.top_w_size((5, 3), 0, 0, 0, 3 - height))
                self.assertEqual(["one  ", "two  ", "three"], urwid.testing.render_text(ovl, (5, 3)))

    def test_list_dialog_fits(self) -> None:
        """A dialog that fits takes the rows of all its buttons and draws no scrollbar, with the flag set or not."""
        for shrink_to_fit in (False, True):
            with self.subTest(shrink_to_fit=shrink_to_fit), warnings.catch_warnings():
                warnings.simplefilter("error")
                overlay, _lbox = self.make_list_dialog(shrink_to_fit=shrink_to_fit)
                self.assertEqual(
                    [
                        "##############",
                        "#┌──────────┐#",
                        *(f"#│< b{i}     >│#" for i in range(6)),
                        "#│< ok     >│#",
                        "#└──────────┘#",
                        "##############",
                        "##############",
                    ],
                    urwid.testing.render_text(overlay, (14, 12), focus=True),
                )

    def test_list_dialog_taller_than_the_screen(self) -> None:
        """With shrink_to_fit, a dialog taller than the screen keeps its OK button, and its list scrolls.

        The focus stays visible as it moves down the list.
        Without the flag the dialog is clipped at the bottom.
        """
        overlay, lbox = self.make_list_dialog(shrink_to_fit=True)
        size = (14, 6)
        self.assertEqual(
            [
                "#┌──────────┐#",
                "#│< b0    >█│#",
                "#│< b1    >█│#",
                "#│< b2    > │#",
                "#│< ok     >│#",
                "#└──────────┘#",
            ],
            urwid.testing.render_text(overlay, size, focus=True),
        )
        self.assertEqual([], urwid.testing.press(overlay, size, *["down"] * 5))
        self.assertEqual(5, lbox.focus_position)
        self.assertEqual(
            [
                "#┌──────────┐#",
                "#│< b3    > │#",
                "#│< b4    >█│#",
                "#│< b5    >█│#",
                "#│< ok     >│#",
                "#└──────────┘#",
            ],
            urwid.testing.render_text(overlay, size, focus=True),
        )
        self.assertEqual((4, 3), overlay.get_cursor_coords(size))

        clipped, _lbox = self.make_list_dialog()
        self.assertEqual(
            ["#┌──────────┐#", *(f"#│< b{i}     >│#" for i in range(5))],
            urwid.testing.render_text(clipped, size, focus=True),
        )

    def test_shrink_to_fit_repr(self) -> None:
        """The flag is shown in the repr when it is set."""
        for shrink_to_fit in (False, True):
            with self.subTest(shrink_to_fit=shrink_to_fit):
                ovl = make_table_dialog(1, shrink_to_fit=shrink_to_fit)
                self.assertEqual(shrink_to_fit, "shrink_to_fit=True" in repr(ovl))
                self.assertIn(("shrink_to_fit", shrink_to_fit, False), list(ovl.__rich_repr__()))
