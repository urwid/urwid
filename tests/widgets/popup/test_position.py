from __future__ import annotations

import typing
import unittest

import urwid
from tests.widgets.popup.util import AnchoredLauncher


class NestedDialog(urwid.PopUpLauncher[urwid.Filler[urwid.Edit]]):
    """A pop-up launcher whose own pop-up is another :class:`NestedDialog`.

    Used to reproduce https://github.com/urwid/urwid/issues/469: a pop-up
    launcher opened from inside an already-open pop-up.
    """

    def __init__(
        self,
        level: int,
        *,
        close_on_menu_levels: frozenset[int] = frozenset(),
        close_on_click_outside_levels: frozenset[int] = frozenset(),
    ) -> None:
        self.level = level
        self.close_on_menu_levels = close_on_menu_levels
        self.close_on_click_outside_levels = close_on_click_outside_levels
        super().__init__(
            urwid.Filler(urwid.Edit("", f"level {level}")),
            close_on_menu=level in close_on_menu_levels,
            close_on_click_outside=level in close_on_click_outside_levels,
        )

    def create_pop_up(self) -> NestedDialog:
        return NestedDialog(
            self.level + 1,
            close_on_menu_levels=self.close_on_menu_levels,
            close_on_click_outside_levels=self.close_on_click_outside_levels,
        )

    def get_pop_up_parameters(self) -> dict:
        return {"left": self.level * 12, "top": 0, "overlay_width": 10, "overlay_height": 3}


class DialogWithLauncher(urwid.PopUpLauncher[urwid.Text]):
    """A launcher whose pop-up is a dialog at (6, 4) holding `inner` under a title row."""

    def __init__(self, inner: urwid.Widget, *, dialog_height: int = 4, valign: str = "top") -> None:
        super().__init__(urwid.Text("O"))
        self.inner = inner
        self.dialog_height = dialog_height
        self.valign = valign

    def create_pop_up(self) -> urwid.Filler[urwid.Pile]:
        return urwid.Filler(urwid.Pile([urwid.Text("dlg"), self.inner]), valign=self.valign)

    def get_pop_up_parameters(self) -> dict:
        return {"left": 6, "top": 4, "overlay_width": 5, "overlay_height": self.dialog_height}


class NegativePopUpPositionTest(unittest.TestCase):
    def test_negative_position(self) -> None:
        """A pop-up may open left of and above its launcher; past a screen edge it is moved, or shrunk, to fit."""
        for description, launcher_row, left, top, pop_up_height, expected_col, expected_rows in (
            ("over the launcher", 2, 1, -1, 2, 1, range(1, 3)),
            ("past the top left screen corner", 0, -2, -1, 2, 0, range(2)),
            ("taller than the screen", 2, 0, -1, 9, 0, range(5)),
        ):
            with self.subTest(description):
                launcher = AnchoredLauncher(pop_up_height, anchor_height=None, left=left, top=top)
                pile = urwid.Pile([urwid.BoxAdapter(urwid.SolidFill("x"), launcher_row), launcher])
                target = urwid.PopUpTarget(urwid.Filler(pile, valign="top"))
                launcher.open_pop_up()
                rows = [line.decode() for line in target.render((6, 5)).text]

                self.assertEqual(
                    [(row, expected_col) for row in expected_rows],
                    [(index, line.index("ppp")) for index, line in enumerate(rows) if "ppp" in line],
                )


class RelativePopUpSizeTest(unittest.TestCase):
    def test_relative_size(self) -> None:
        """A relative size is a percentage of the space from the pop-up's edge to the far edge of the target."""
        for description, left, top, size, expected in (
            ("whole space", 0, 0, ("relative", 100), [" ppppppppppp"] * 5),
            ("fractional percentage", 0, 0, ("relative", 100.0), [" ppppppppppp"] * 5),
            # More than the space: the Overlay moves the pop-up left and up to fit, and shrinks it to the target.
            ("above 100%", 0, 0, ("relative", 250), ["pppppppppppp"] * 5),
            # The product of the space and the percentage is infinite; the result is the same as for 250%.
            ("huge percentage", 0, 0, ("relative", 1e308), ["pppppppppppp"] * 5),
            # 33.4% of 11 columns is 3.67, rounded up to 4; of 5 rows it is 1.67, rounded up to 2.
            ("fractional, rounded", 0, 0, ("relative", 33.4), [*[" pppp       "] * 2, *[" " * 12] * 3]),
            # 50% of the 9 columns right of column 3 rounds up to 5; 50% of the 4 rows below row 1 is 2.
            ("half, offset", 2, 1, ("relative", 50), [" L          ", *["   ppppp    "] * 2, *[" " * 12] * 2]),
        ):
            with self.subTest(description):
                launcher = AnchoredLauncher(size, pop_up_width=size, anchor_height=None, left=left, top=top)
                target = urwid.PopUpTarget(urwid.Filler(urwid.Padding(launcher, left=1), valign="top"))
                launcher.open_pop_up()
                self.assertEqual(expected, [line.decode() for line in target.render((12, 5)).text])

    def test_relative_height_with_no_room_below_is_anchored_above(self) -> None:
        """A relative height is at least one row, so an anchored pop-up with no rows below goes above."""
        launcher = AnchoredLauncher(("relative", 100))
        pile = urwid.Pile([urwid.BoxAdapter(urwid.SolidFill("x"), 4), launcher])
        target = urwid.PopUpTarget(urwid.Filler(pile, valign="top"))
        launcher.open_pop_up()
        self.assertEqual(["xxx", "xxx", "xxx", "ppp", "L  "], [line.decode() for line in target.render((3, 5)).text])


class PackedPopUpSizeTest(unittest.TestCase):
    @staticmethod
    def render(launcher: AnchoredLauncher, launcher_row: int = 0, size: tuple[int, int] = (6, 5)) -> list[str]:
        pile = urwid.Pile([urwid.BoxAdapter(urwid.SolidFill("x"), launcher_row), launcher])
        target = urwid.PopUpTarget(urwid.Filler(pile, valign="top"))
        launcher.open_pop_up()
        return [line.decode() for line in target.render(size).text]

    def test_packed_size(self) -> None:
        """A 'pack' width is the fixed size of the widget, a 'pack' height its rows at the pop-up width."""
        for description, width, height, expected in (
            ("pack height", 4, urwid.PACK, ["L     ", "ab    ", "cde   ", *["      "] * 2]),
            ("pack width and height", "pack", "pack", ["L     ", "ab    ", "cde   ", *["      "] * 2]),
            # At 2 columns "cde" wraps to a third row.
            ("pack height at a narrow width", 2, "pack", ["L     ", "ab    ", "cd    ", "e     ", "      "]),
        ):
            with self.subTest(description):
                launcher = AnchoredLauncher(
                    height,
                    pop_up_width=width,
                    pop_up=urwid.Text("ab\ncde"),
                    anchor_height=None,
                )
                self.assertEqual(expected, self.render(launcher))

    def test_packed_height_taller_than_the_space_is_cut_off_the_anchor_rows(self) -> None:
        """A flow pop-up taller than its side loses its last rows rather than covering the launcher."""
        text = urwid.Text("\n".join(f"t{index}" for index in range(6)))
        launcher = AnchoredLauncher("pack", pop_up=text)
        self.assertEqual(["xxxxxx", "xxxxxx", "L     ", "t0    ", "t1    "], self.render(launcher, launcher_row=2))

    def test_packed_list_box_takes_the_box_size(self) -> None:
        """A ListBox(flow=True) is rendered as a box when cut down, so it can scroll to its focus."""
        walker = urwid.SimpleFocusListWalker([urwid.Text(f"l{index}") for index in range(6)])
        walker.set_focus(5)
        launcher = AnchoredLauncher("pack", pop_up=urwid.ListBox(walker, flow=True))
        self.assertEqual(["xxxxxx", "xxxxxx", "L     ", "l4    ", "l5    "], self.render(launcher, launcher_row=2))

    def test_packed_flow_pop_up_takes_keys(self) -> None:
        edit = urwid.Edit()
        launcher = AnchoredLauncher("pack", pop_up_width=4, pop_up=edit, anchor_height=None)
        pile = urwid.Pile([launcher])
        target = urwid.PopUpTarget(urwid.Filler(pile, valign="top"))
        launcher.open_pop_up()
        target.render((6, 5), focus=True)
        self.assertIsNone(target.keypress((6, 5), "a"))
        self.assertEqual("a", edit.edit_text)

    def test_click_in_a_cut_off_packed_pop_up_hits_the_row_shown(self) -> None:
        """A packed flow pop-up scrolled to its focus takes a click on the row it shows there."""
        pressed: list[int] = []
        buttons = urwid.Pile(
            [urwid.Button(f"b{index}", on_press=lambda _button, i=index: pressed.append(i)) for index in range(6)]
        )
        launcher = AnchoredLauncher("pack", pop_up_width=6, pop_up=buttons, close_on_click_outside=True)
        pile = urwid.Pile([urwid.BoxAdapter(urwid.SolidFill("x"), 2), launcher])
        target = urwid.PopUpTarget(urwid.Filler(pile, valign="top"))
        launcher.open_pop_up()
        size = (6, 5)
        for _ in range(5):
            target.keypress(size, "down")
        rows = [line.decode() for line in target.render(size, focus=True).text]
        self.assertEqual(["< b4 >", "< b5 >"], rows[3:])

        target.mouse_event(size, "mouse press", 1, 2, 3, True)
        self.assertEqual([4], pressed)
        self.assertIsNotNone(launcher.pop_up_widget)

        # The launcher row is outside the pop-up: the press closes it and does not reach the launcher.
        self.assertTrue(target.mouse_event(size, "mouse press", 1, 0, 2, True))
        self.assertIsNone(launcher.pop_up_widget)

    def test_packed_pop_up_keeps_its_filler_between_renders(self) -> None:
        launcher = AnchoredLauncher("pack", pop_up=urwid.Text("ab"), anchor_height=None)
        target = urwid.PopUpTarget(urwid.Filler(launcher, valign="top"))
        launcher.open_pop_up()
        target.render((6, 5))
        first = target._pop_up_levels[0][1].top_w
        launcher.pop_up_width = 4
        launcher._invalidate()
        target.render((6, 5))

        self.assertIsInstance(first, urwid.Filler)
        self.assertEqual(4, target._pop_up_levels[0][1].width_amount)
        self.assertIs(first, target._pop_up_levels[0][1].top_w)

    def test_nested_pop_up_inside_a_packed_pop_up(self) -> None:
        """A pop-up opened from a packed flow pop-up is placed relative to it, through the Filler around it."""
        inner = AnchoredLauncher(1, anchor_height=None, left=1, top=1)
        outer = AnchoredLauncher("pack", pop_up_width=4, pop_up=inner, anchor_height=None, top=2)
        target = urwid.PopUpTarget(urwid.Filler(outer, valign="top"))
        self.assertEqual((), target.placements)
        outer.open_pop_up()
        inner.open_pop_up()

        self.assertEqual(
            ["L     ", "      ", "L     ", " ppp  ", "      "],
            [line.decode() for line in target.render((6, 5)).text],
        )
        self.assertEqual(
            [
                urwid.PopUpPlacement(inner, 0, 2, 4, 1),
                urwid.PopUpPlacement(typing.cast("urwid.Widget", inner.pop_up_widget), 1, 3, 3, 1),
            ],
            list(target.placements),
        )
        outer.close_pop_up()
        target.keypress((6, 5), "x")
        self.assertEqual((), target.placements)

    def test_packed_size_needs_a_matching_widget(self) -> None:
        for description, width, height in (
            ("pack width of a box widget", "pack", 2),
            ("pack height of a box widget", 3, "pack"),
            ("pack width of a fixed only widget", "pack", 2),
        ):
            with self.subTest(description):
                pop_up = (
                    urwid.BigText("A", urwid.Thin3x3Font())
                    if description.endswith("fixed only widget")
                    else urwid.SolidFill("p")
                )
                launcher = AnchoredLauncher(height, pop_up_width=width, pop_up=pop_up, anchor_height=None)
                with self.assertRaises(urwid.WidgetError):
                    self.render(launcher)


class AlignedPopUpTest(unittest.TestCase):
    def test_alignment_inside_the_target(self) -> None:
        """An aligned axis is placed inside the whole target after the size is known, wherever the launcher is."""
        blank = " " * 12
        for description, left, top, width, height, expected in (
            (
                "packed and centred",
                "center",
                "middle",
                "pack",
                "pack",
                ["xxxxxxxxxxxx", "xxxxab xxxxx", "xxxxcdexxxxx", "  L         ", blank],
            ),
            (
                "right and bottom",
                urwid.RIGHT,
                urwid.BOTTOM,
                3,
                "pack",
                ["xxxxxxxxxxxx", "xxxxxxxxxxxx", "xxxxxxxxxxxx", "  L      ab ", "         cde"],
            ),
            # Relative to all 12 columns, not to the 10 right of the launcher.
            (
                "relative and centred",
                "center",
                -3,
                ("relative", 50),
                "pack",
                ["xxxab    xxx", "xxxcde   xxx", "xxxxxxxxxxxx", "  L         ", blank],
            ),
        ):
            with self.subTest(description):
                launcher = AnchoredLauncher(
                    height,
                    pop_up_width=width,
                    pop_up=urwid.Text("ab\ncde"),
                    anchor_height=None,
                    left=left,
                    top=top,
                )
                pile = urwid.Pile([urwid.BoxAdapter(urwid.SolidFill("x"), 3), urwid.Padding(launcher, left=2)])
                target = urwid.PopUpTarget(urwid.Filler(pile, valign="top"))
                launcher.open_pop_up()
                self.assertEqual(expected, [line.decode() for line in target.render((12, 5)).text])
                ((_widget, left_col, top_row, cols, rows),) = target.placements
                self.assertEqual(
                    ["ab", "cde"][:rows],
                    [line[left_col : left_col + cols].strip() for line in expected[top_row : top_row + rows]],
                )

    def test_margin(self) -> None:
        """A margin caps every kind of size, holds an aligned pop-up, and leaves a numeric position as it is."""
        wide = urwid.Text("\n".join("w" * 20 for _ in range(9)))
        for description, left, top, width, height, pop_up, margin, expected in (
            ("packed, larger than the inside", "center", "middle", "pack", "pack", wide, (2, 1), (2, 1, 8, 4)),
            ("cells, larger than the inside", "center", "middle", 20, 10, None, (2, 1), (2, 1, 8, 4)),
            (
                "relative to the inside",
                "center",
                "middle",
                ("relative", 50),
                ("relative", 50),
                None,
                (2, 1),
                (4, 2, 4, 2),
            ),
            ("right and bottom", "right", "bottom", 3, 1, None, (2, 1), (7, 4, 3, 1)),
            ("at a position", 0, 0, 20, 10, None, (2, 1), (0, 0, 8, 4)),
            # Reduced to 5 columns and 2 rows, which leave 2 cells on each axis, so the pop-up stays centred.
            ("margins larger than the target", "center", "middle", 3, 3, None, (9, 9), (5, 2, 2, 2)),
        ):
            with self.subTest(description):
                launcher = AnchoredLauncher(
                    height,
                    pop_up_width=width,
                    pop_up=pop_up,
                    anchor_height=None,
                    left=left,
                    top=top,
                    margin=margin,
                )
                target = urwid.PopUpTarget(urwid.Filler(launcher, valign="top"))
                launcher.open_pop_up()
                target.render((12, 6))
                self.assertEqual([expected], [placement[1:] for placement in target.placements])

    def test_margin_of_a_nested_pop_up(self) -> None:
        """A nested pop-up keeps its own margin inside the whole target, and the outer margin stays out of it."""
        for description, inner_margin, outer_margin, expected in (
            ("margin on the nested pop-up", (2, 1), None, (2, 1, 8, 4)),
            ("margin on the outer pop-up only", None, (3, 2), (0, 0, 12, 6)),
        ):
            with self.subTest(description):
                inner = AnchoredLauncher(
                    10,
                    pop_up_width=20,
                    anchor_height=None,
                    left="center",
                    top="middle",
                    margin=inner_margin,
                )
                outer = AnchoredLauncher(
                    "pack",
                    pop_up_width=4,
                    pop_up=inner,
                    anchor_height=None,
                    top=2,
                    margin=outer_margin,
                )
                target = urwid.PopUpTarget(urwid.Filler(outer, valign="top"))
                outer.open_pop_up()
                inner.open_pop_up()
                target.render((12, 6))
                self.assertEqual([(0, 2, 4, 1), expected], [placement[1:] for placement in target.placements])

    def test_margin_caps_an_anchored_pop_up(self) -> None:
        """A margin caps the size of an anchored pop-up, which stays beside its anchor rather than inside the margin."""
        for description, launcher, size, expected in (
            ("anchor height", AnchoredLauncher(10, pop_up_width=3, margin=(0, 2)), (12, 8), (0, 1, 3, 4)),
            (
                "anchor width",
                AnchoredLauncher(
                    2,
                    pop_up_width=20,
                    anchor_height=None,
                    anchor_width=1,
                    left=1,
                    top=0,
                    margin=(3, 0),
                ),
                (12, 4),
                (1, 0, 6, 2),
            ),
        ):
            with self.subTest(description):
                target = urwid.PopUpTarget(urwid.Filler(launcher, valign="top"))
                launcher.open_pop_up()
                target.render(size)
                self.assertEqual([expected], [placement[1:] for placement in target.placements])

    def test_nested_aligned_pop_up_is_centred_in_the_target(self) -> None:
        """An aligned nested pop-up ignores the position of the pop-up that opened it."""
        inner = AnchoredLauncher(1, anchor_height=None, left="center", top="middle")
        outer = DialogWithLauncher(inner)
        target = urwid.PopUpTarget(urwid.Filler(outer, valign="top"))
        outer.open_pop_up()
        inner.open_pop_up()
        rows = [line.decode() for line in target.render((12, 10)).text]
        self.assertEqual([(4, 4)], [(index, line.index("ppp")) for index, line in enumerate(rows) if "ppp" in line])


class AnchoredPopUpTest(unittest.TestCase):
    def test_placement(self) -> None:
        """Below if it fits, else above if it fits, else the larger side clipped; never over the launcher."""
        maxrow = 11
        for description, launcher_row, pop_up_height, expected_rows in (
            ("fits below", 2, 4, range(3, 7)),
            ("fits above only", 8, 4, range(4, 8)),
            ("clipped below, more rows below", 4, 10, range(5, 11)),
            ("clipped above, more rows above", 6, 10, range(6)),
            ("clipped below on equal sides", 5, 10, range(6, 11)),
        ):
            with self.subTest(description):
                launcher = AnchoredLauncher(pop_up_height)
                pile = urwid.Pile([urwid.BoxAdapter(urwid.SolidFill("x"), launcher_row), launcher])
                target = urwid.PopUpTarget(urwid.Filler(pile, valign="top"))
                launcher.open_pop_up()
                rows = [line.decode() for line in target.render((3, maxrow)).text]

                self.assertEqual("L  ", rows[launcher_row])
                self.assertEqual(list(expected_rows), [index for index, line in enumerate(rows) if line == "ppp"])

    def test_no_room_on_either_side_falls_back_to_overlay_placement(self) -> None:
        launcher = AnchoredLauncher(2)
        target = urwid.PopUpTarget(urwid.Filler(launcher, valign="top"))
        launcher.open_pop_up()
        self.assertEqual([b"ppp"], target.render((3, 1)).text)

    @staticmethod
    def render_beside(
        launcher_col: int,
        anchor_width: int,
        anchor_side: str,
        pop_up_width: int | tuple[str, float] | str,
        *,
        pop_up: urwid.Widget | None = None,
        pop_up_height: int | str = 1,
        size: tuple[int, int] = (10, 2),
        on_anchor_side: typing.Callable[[str], None] | None = None,
    ) -> list[str]:
        """Render a launcher of `anchor_width` columns at `launcher_col` on row 0, its pop-up anchored beside it.

        The pop-up starts on row 1, so the launcher row stays visible; the launcher is drawn as "L" characters.
        """
        launcher = AnchoredLauncher(
            pop_up_height,
            pop_up_width=pop_up_width,
            pop_up=pop_up,
            anchor_height=None,
            anchor_width=anchor_width,
            anchor_side=anchor_side,
            left=anchor_width if anchor_side == "left" else 0,
            label="L" * anchor_width,
            on_anchor_side=on_anchor_side,
        )
        columns = urwid.Columns([(launcher_col, urwid.Text("")), (anchor_width, launcher), urwid.Text("")])
        target = urwid.PopUpTarget(urwid.Filler(columns, valign="top"))
        launcher.open_pop_up()
        rows = [line.decode() for line in target.render(size).text]
        assert rows[0] == " " * launcher_col + "L" * anchor_width + " " * (size[0] - launcher_col - anchor_width)
        return rows

    @staticmethod
    def columns_of(line: str, char: str) -> list[int]:
        return [index for index, cell in enumerate(line) if cell == char]

    def test_horizontal_placement(self) -> None:
        """The preferred side if it fits, else the other side if it fits, else the larger side clipped."""
        # The target has 10 columns; the launcher covers `anchor_width` columns from `launcher_col`.
        for description, launcher_col, anchor_width, side, width, expected_cols in (
            ("left anchor: fits right", 2, 2, "left", 3, range(4, 7)),
            ("left anchor: flips left", 6, 2, "left", 3, range(3, 6)),
            ("left anchor: clipped right, more columns right", 3, 2, "left", 8, range(5, 10)),
            ("left anchor: clipped left, more columns left", 5, 2, "left", 8, range(5)),
            ("left anchor: clipped right on equal sides", 4, 2, "left", 8, range(6, 10)),
            ("left anchor: no column on either side", 0, 10, "left", 3, range(7, 10)),
            ("right anchor: fits left", 5, 2, "right", 3, range(2, 5)),
            ("right anchor: flips right", 1, 2, "right", 3, range(3, 6)),
            ("right anchor: clipped right, more columns right", 3, 2, "right", 8, range(5, 10)),
            ("right anchor: clipped left, more columns left", 5, 2, "right", 8, range(5)),
            ("right anchor: clipped left on equal sides", 4, 2, "right", 8, range(4)),
            ("right anchor: no column on either side", 0, 10, "right", 3, range(3)),
        ):
            with self.subTest(description):
                rows = self.render_beside(launcher_col, anchor_width, side, width)
                self.assertEqual(list(expected_cols), self.columns_of(rows[1], "p"))
                anchor = set(range(launcher_col, launcher_col + anchor_width))
                if anchor_width < 10:
                    self.assertFalse(anchor & set(expected_cols))

    def test_side_the_anchor_ended_up_on(self) -> None:
        """on_anchor_side is told the side of the pop-up the anchor is on after placement, in anchor_side terms."""
        for description, launcher_col, side, width, expected in (
            ("left anchor kept", 2, "left", 3, "left"),
            ("left anchor, pop-up flipped to its left", 6, "left", 3, "right"),
            ("left anchor, clipped on the left", 5, "left", 8, "right"),
            ("left anchor, no column on either side", 0, "left", 3, "left"),
            ("right anchor kept", 5, "right", 3, "right"),
            ("right anchor, pop-up flipped to its right", 1, "right", 3, "left"),
        ):
            with self.subTest(description):
                anchor_width = 10 if "no column" in description else 2
                seen: list[str] = []
                self.render_beside(launcher_col, anchor_width, side, width, on_anchor_side=seen.append)
                self.assertEqual(expected, seen[-1])

    def test_horizontal_anchor_sizes(self) -> None:
        """A relative width is a share of the preferred side; a "pack" width is measured, on either side."""
        for description, launcher_col, side, width, pop_up, expected_cols in (
            ("relative, left anchor: half of the 6 columns right", 2, "left", ("relative", 50), None, range(4, 7)),
            ("relative, right anchor: half of the 6 columns left", 6, "right", ("relative", 50), None, range(3, 6)),
            ("pack, left anchor", 2, "left", "pack", urwid.Text("ppp"), range(4, 7)),
            ("pack, right anchor", 6, "right", "pack", urwid.Text("ppp"), range(3, 6)),
        ):
            with self.subTest(description):
                rows = self.render_beside(launcher_col, 2, side, width, pop_up=pop_up)
                self.assertEqual(list(expected_cols), self.columns_of(rows[1], "p"))

    def test_packed_height_is_measured_at_the_clipped_width(self) -> None:
        """A "pack" height takes the rows of the text at the width the horizontal anchor leaves."""
        # 5 columns are left right of the launcher: "aaa bbb ccc" wraps to 3 rows there, and to 2 at the asked 8.
        rows = self.render_beside(3, 2, "left", 8, pop_up=urwid.Text("aaa bbb ccc"), pop_up_height="pack", size=(10, 6))
        # Measured at 8 columns the pop-up would get 2 rows, and "ccc" would be cut off.
        self.assertEqual(["     aaa  ", "     bbb  ", "     ccc  "], rows[1:4])

    def test_both_anchors(self) -> None:
        """A launcher in the bottom right corner gets its pop-up above it and to its left."""
        launcher = AnchoredLauncher(2, anchor_height=1, anchor_width=2, left=2, top=1, label="LL")
        columns = urwid.Columns([(7, urwid.Text("")), (2, launcher), urwid.Text("")])
        pile = urwid.Pile([urwid.BoxAdapter(urwid.SolidFill(" "), 3), columns])
        target = urwid.PopUpTarget(urwid.Filler(pile, valign="top"))
        launcher.open_pop_up()
        rows = [line.decode() for line in target.render((10, 4)).text]
        self.assertEqual(["          ", "    ppp   ", "    ppp   ", "       LL "], rows)


class NestedPopUpTest(unittest.TestCase):
    def test_nested_pop_up_is_rendered(self) -> None:
        outer = NestedDialog(0)
        target = urwid.PopUpTarget(outer)
        outer.open_pop_up()
        inner = outer._pop_up_widget

        inner.open_pop_up()  # nest a second pop-up inside the first one

        canv = target.render((25, 10))
        text = b"\n".join(canv.text).decode()
        self.assertIn("level 1", text)
        self.assertIn("level 2", text)
        self.assertEqual(len(target._pop_up_levels), 2)

    def test_click_outside_closes_only_the_topmost_pop_up(self) -> None:
        """Close only the topmost pop-up on an outside click.

        The click closes it only when its own launcher asked for that.
        """
        outer = NestedDialog(0, close_on_click_outside_levels=frozenset({1}))
        target = urwid.PopUpTarget(outer)
        outer.open_pop_up()
        inner = outer.pop_up_widget
        inner.open_pop_up()

        # Column 5 is inside the level 1 pop-up (columns 0-9) and outside the level 2 one (columns 12-21).
        self.assertTrue(target.mouse_event((40, 10), "mouse press", 1, 5, 5, True))
        self.assertIsNone(inner.pop_up_widget)
        self.assertIsNotNone(outer.pop_up_widget)

        # The level 0 launcher did not ask for it, so its pop-up stays open.
        self.assertFalse(target.mouse_event((40, 10), "mouse press", 1, 5, 5, True))
        self.assertIsNotNone(outer.pop_up_widget)

    def test_closing_inner_pop_up_reverts_to_outer(self) -> None:
        outer = NestedDialog(0)
        target = urwid.PopUpTarget(outer)
        outer.open_pop_up()
        inner = outer._pop_up_widget
        inner.open_pop_up()
        target.render((25, 10))

        inner.close_pop_up()
        canv = target.render((25, 10))
        text = b"\n".join(canv.text).decode()
        self.assertIn("level 1", text)
        self.assertNotIn("level 2", text)
        self.assertEqual(len(target._pop_up_levels), 1)

    def test_closing_outer_pop_up_closes_everything(self) -> None:
        outer = NestedDialog(0)
        target = urwid.PopUpTarget(outer)
        outer.open_pop_up()
        inner = outer._pop_up_widget
        inner.open_pop_up()
        target.render((25, 10))

        outer.close_pop_up()
        canv = target.render((25, 10))
        text = b"\n".join(canv.text).decode()
        self.assertNotIn("level 1", text)
        self.assertNotIn("level 2", text)
        self.assertEqual(target._pop_up_levels, [])

    def test_keypress_reaches_innermost_pop_up(self) -> None:
        outer = NestedDialog(0)
        target = urwid.PopUpTarget(outer)
        outer.open_pop_up()
        inner = outer._pop_up_widget
        inner.open_pop_up()
        innermost = inner._pop_up_widget

        target.keypress((20, 10), "x")
        self.assertEqual(innermost.original_widget.original_widget.edit_text, "level 2x")

    def test_menu_key_closes_only_the_topmost_pop_up(self) -> None:
        """Only the topmost pop-up's launcher decides what a menu key does."""
        for description, close_on_menu_levels, expected, outer_open, inner_open in (
            ("both launchers close on menu", frozenset({0, 1}), None, True, False),
            ("only the outer launcher closes on menu", frozenset({0}), "esc", True, True),
        ):
            with self.subTest(description):
                outer = NestedDialog(0, close_on_menu_levels=close_on_menu_levels)
                target = urwid.PopUpTarget(outer)
                outer.open_pop_up()
                inner = outer.pop_up_widget
                inner.open_pop_up()

                self.assertEqual(expected, target.keypress((25, 10), "esc"))
                self.assertEqual(outer_open, outer.pop_up_widget is not None)
                self.assertEqual(inner_open, inner.pop_up_widget is not None)


class NestedPopUpOffsetTest(unittest.TestCase):
    def test_nested_pop_up_is_placed_relative_to_its_launcher(self) -> None:
        """A nested pop-up's position is relative to the pop-up containing its launcher, not to the screen."""
        for description, dialog, pop_up_height, anchor_height, expected_rows in (
            ("plain, below", {}, 3, None, range(6, 9)),
            ("anchored, below", {}, 4, 1, range(6, 10)),
            ("anchored, flipped above", {}, 5, 1, range(5)),
            # Relative to the space below the pop-up's top on the screen, not inside the 4-row dialog.
            ("relative height", {}, ("relative", 100), None, range(6, 10)),
            # The dialog is too tall for the screen, so the Overlay shrinks it to the 10 screen rows and the
            # Filler centres its 2 rows there: the launcher is on screen row 5, not where a 14-row dialog has it.
            ("dialog shrunk to the screen", {"dialog_height": 14, "valign": "middle"}, 2, None, range(6, 8)),
        ):
            with self.subTest(description):
                inner = AnchoredLauncher(pop_up_height, anchor_height=anchor_height)
                outer = DialogWithLauncher(inner, **dialog)
                target = urwid.PopUpTarget(urwid.Filler(outer, valign="top"))
                outer.open_pop_up()
                inner.open_pop_up()

                rows = [line.decode() for line in target.render((12, 10)).text]

                self.assertEqual("L", rows[5][6])
                self.assertEqual(
                    list(expected_rows),
                    [index for index, line in enumerate(rows) if line[6:9] == "ppp"],
                )

    def test_nested_pop_up_with_a_horizontal_anchor(self) -> None:
        """The anchor columns of a nested pop-up are offset by where the dialog holding its launcher is."""
        # The launcher is on screen column 6; 5 columns are right of it and 6 left of it.
        for description, pop_up_width, expected_cols in (
            ("fits right of the launcher", 4, range(7, 11)),
            ("flips left of the launcher", 6, range(6)),
        ):
            with self.subTest(description):
                inner = AnchoredLauncher(1, pop_up_width=pop_up_width, anchor_height=None, anchor_width=1, left=1)
                outer = DialogWithLauncher(inner)
                target = urwid.PopUpTarget(urwid.Filler(outer, valign="top"))
                outer.open_pop_up()
                inner.open_pop_up()

                rows = [line.decode() for line in target.render((12, 10)).text]

                self.assertEqual("L", rows[5][6])
                self.assertEqual(list(expected_cols), [index for index, cell in enumerate(rows[6]) if cell == "p"])


if __name__ == "__main__":
    unittest.main()
