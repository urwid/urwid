from __future__ import annotations

import math
import unittest

import urwid
import urwid.testing
from tests.util import (
    ParentMutatingText,
    SelectableText,
    assert_redraws_after_child_change,
)
from tests.widgets.columns.util import ColumnsTestBase


class ColumnsCursorTest(ColumnsTestBase):
    def test_move_cursor(self):
        e, s, x = urwid.Edit("", ""), SelectableText(""), urwid.Text("")

        self.check_move_cursor(
            False,
            urwid.Columns([x, x, x], 1),
            (20,),
            9,
            0,
            0,
            None,
            "nothing selectable",
        )

        mid = urwid.Columns([x, s, x], 1)
        self.check_move_cursor(
            True,
            mid,
            (20,),
            9,
            0,
            1,
            9,
            "dead on",
        )
        self.check_move_cursor(
            True,
            mid,
            (20,),
            6,
            0,
            1,
            6,
            "l edge",
        )
        self.check_move_cursor(
            True,
            mid,
            (20,),
            13,
            0,
            1,
            13,
            "r edge",
        )
        self.check_move_cursor(
            True,
            mid,
            (20,),
            2,
            0,
            1,
            2,
            "l off",
        )
        self.check_move_cursor(
            True,
            mid,
            (20,),
            17,
            0,
            1,
            17,
            "r off",
        )

        self.check_move_cursor(
            True,
            urwid.Columns([x, x, s], 1),
            (20,),
            2,
            0,
            2,
            2,
            "l off 2",
        )
        self.check_move_cursor(
            True,
            urwid.Columns([s, x, x], 1),
            (20,),
            17,
            0,
            0,
            17,
            "r off 2",
        )

        self.check_move_cursor(
            True,
            urwid.Columns([s, s, x], 1),
            (20,),
            6,
            0,
            0,
            6,
            "l between",
        )
        self.check_move_cursor(
            True,
            urwid.Columns([x, s, s], 1),
            (20,),
            13,
            0,
            1,
            13,
            "r between",
        )

        l_2 = urwid.Columns([s, s, x], 2)
        self.check_move_cursor(
            True,
            l_2,
            (22,),
            6,
            0,
            0,
            6,
            "l between 2l",
        )
        self.check_move_cursor(
            True,
            l_2,
            (22,),
            7,
            0,
            1,
            7,
            "l between 2r",
        )

        r_2 = urwid.Columns([x, s, s], 2)
        self.check_move_cursor(
            True,
            r_2,
            (22,),
            14,
            0,
            1,
            14,
            "r between 2l",
        )
        self.check_move_cursor(
            True,
            r_2,
            (22,),
            15,
            0,
            2,
            15,
            "r between 2r",
        )

        # unfortunate pref_col shifting
        edge = urwid.Columns([x, e, x], 1)
        self.check_move_cursor(
            True,
            edge,
            (20,),
            6,
            0,
            1,
            7,
            "l e edge",
        )
        self.check_move_cursor(
            True,
            edge,
            (20,),
            13,
            0,
            1,
            12,
            "r e edge",
        )

        # 'left'/'right' special cases
        full = urwid.Columns([e, e, e])
        self.check_move_cursor(
            True,
            full,
            (12,),
            "right",
            0,
            2,
            "right",
            "l e edge",
        )
        self.check_move_cursor(
            True,
            full,
            (12,),
            "left",
            0,
            0,
            "left",
            "r e edge",
        )


class ColumnsContentsTest(ColumnsTestBase):
    def test_init_with_a_generator(self):
        urwid.Columns(urwid.Text(c) for c in "ABC")

    def test_box_column(self):
        c = urwid.Columns([urwid.Filler(urwid.Edit()), urwid.Text("")], box_columns=[0])
        c.keypress((10,), "x")
        c.get_cursor_coords((10,))
        c.move_cursor_to_coords((10,), 0, 0)
        c.mouse_event((10,), "foo", 1, 0, 0, True)
        c.get_pref_col((10,))

    def test_length(self):
        columns = urwid.Columns(urwid.Text(c) for c in "ABC")
        self.assertEqual(3, len(columns))
        self.assertEqual(3, len(columns.contents))

    def test_common(self):
        t1 = urwid.Text("one")
        t2 = urwid.Text("two")
        t3 = urwid.Text("three")
        sf = urwid.SolidFill("x")
        c = urwid.Columns([])

        with self.subTest("Focus"):
            self.assertEqual(c.focus, None)
            self.assertRaises(IndexError, lambda: c.focus_position)
            self.assertRaises(IndexError, lambda: setattr(c, "focus_position", None))
            self.assertRaises(IndexError, lambda: setattr(c, "focus_position", 0))

        with self.subTest("Contents change"):
            c.contents = [
                (t1, ("pack", None, False)),
                (t2, ("weight", 1, False)),
                (sf, ("weight", 2, True)),
                (t3, ("given", 10, False)),
            ]
            c.focus_position = 1
            del c.contents[0]
            self.assertEqual(c.focus_position, 0)
            c.contents[0:0] = [(t3, ("given", 10, False)), (t2, ("weight", 1, False))]
            c.contents.insert(3, (t1, ("pack", None, False)))
            self.assertEqual(c.focus_position, 2)

        with self.subTest("Contents change validation"):
            c.contents.clear()

            self.assertRaises(urwid.ColumnsError, lambda: c.contents.append(t1))
            self.assertRaises(urwid.ColumnsError, lambda: c.contents.append((t1, None)))
            self.assertRaises(urwid.ColumnsError, lambda: c.contents.append((t1, "given")))
            self.assertRaises(urwid.ColumnsError, lambda: c.contents.append((t1, ("given", None))))
            # Incorrect kind
            self.assertRaises(urwid.ColumnsError, lambda: c.contents.append((t1, ("what", 1, False))))
            # Incorrect box field
            self.assertRaises(urwid.ColumnsError, lambda: c.contents.append((t1, ("given", 1, None))))
            # Incorrect size type
            self.assertRaises(urwid.ColumnsError, lambda: c.contents.append((t1, ("given", (), False))))
            # Incorrect size
            self.assertRaises(urwid.ColumnsError, lambda: c.contents.append((t1, ("given", -1, False))))
            # Float and int weight accepted
            c.contents.append((t1, ("weight", 1, False)))
            c.contents.append((t2, ("weight", 0.5, False)))
            self.assertEqual(("one   two",), c.render(()).decoded_text)

    def test_focus_position(self):
        t1 = urwid.Text("one")
        t2 = urwid.Text("two")
        c = urwid.Columns([t1, t2])
        self.assertEqual(c.focus, t1)
        self.assertEqual(c.focus_position, 0)
        c.focus_position = 1
        self.assertEqual(c.focus, t2)
        self.assertEqual(c.focus_position, 1)
        c.focus_position = 0
        self.assertRaises(IndexError, lambda: setattr(c, "focus_position", -1))
        self.assertRaises(IndexError, lambda: setattr(c, "focus_position", 2))

    def test_regression_columns_different_height(self):
        size = (20, 5)
        box_w = urwid.SolidFill("#")
        f_f_widget = urwid.Text("Fixed/Flow")
        box_flow = urwid.LineBox(urwid.Filler(f_f_widget, valign=urwid.TOP))
        self.assertIn(urwid.BOX, box_w.sizing())
        self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), box_flow.sizing())

        with self.subTest("BoxFlow weight"):
            widget = urwid.Columns(((1, box_w), box_flow))

            self.assertEqual(
                (
                    "#┌─────────────────┐",
                    "#│Fixed/Flow       │",
                    "#│                 │",
                    "#│                 │",
                    "#└─────────────────┘",
                ),
                widget.render(size, False).decoded_text,
            )

        with self.subTest("BoxFlow GIVEN"):
            widget = urwid.Columns((box_w, (12, box_flow)))

            self.assertEqual(
                (
                    "########┌──────────┐",
                    "########│Fixed/Flow│",
                    "########│          │",
                    "########│          │",
                    "########└──────────┘",
                ),
                widget.render(size, False).decoded_text,
            )

    def test_focus_changed_callback_replacement(self) -> None:
        """Replace the contents focus callback and read the new index before it is applied."""
        first = urwid.Button("first")
        second = urwid.Button("second")
        columns = urwid.Columns((first, second))
        seen: list[tuple[int, int, urwid.Widget]] = []

        def on_focus_change(new_focus: int) -> None:
            seen.append((new_focus, columns.focus_position, columns.contents[new_focus][0]))
            columns._invalidate()

        columns.contents.set_focus_changed_callback(on_focus_change)
        columns.focus_position = 1

        self.assertEqual([(1, 0, second)], seen)
        self.assertIs(second, columns.focus)
        self.assertEqual(1, columns.focus_position)

    def test_selectable_follows_child_change(self) -> None:
        """A child changing its selectability after it was added is seen by the columns and its keypress."""
        placeholder = urwid.WidgetPlaceholder(urwid.Text("wait"))
        columns = urwid.Columns([placeholder])
        self.assertFalse(columns.selectable())

        placeholder.original_widget = urwid.Edit()
        self.assertTrue(columns.selectable())
        self.assertIsNone(columns.keypress((10,), "a"))

        placeholder.original_widget = urwid.Text("done")
        self.assertFalse(columns.selectable())

    def test_pack_given_and_weight_footer_row(self) -> None:
        """Footer-style row: weighted SolidFill spacers around given-width buttons."""
        ok_button = urwid.Button("OK", align=urwid.CENTER)
        cancel_button = urwid.Button("Cancel", align=urwid.CENTER)
        columns = urwid.Columns(
            (
                (urwid.WHSettings.WEIGHT, 16, urwid.SolidFill()),
                (10, ok_button),
                urwid.SolidFill(),
                (10, cancel_button),
                (urwid.WHSettings.WEIGHT, 16, urwid.SolidFill()),
            ),
            box_columns=(0, 2, 4),
            focus_column=ok_button,
        )

        self.assertIs(ok_button, columns.focus)
        self.assertEqual(1, columns.focus_position)
        canvas = columns.render((53, 1))
        self.assertEqual(53, canvas.cols())
        self.assertEqual(1, canvas.rows())
        self.assertIn(b"<   OK   >", canvas.text[0])
        self.assertIn(b"< Cancel >", canvas.text[0])

    def test_non_finite_width_amount_rejected(self) -> None:
        """Negative, infinite, NaN, and beyond-float-range amounts are rejected by options() and into the contents."""
        for amount in (-1, math.inf, math.nan, 10**400):
            for width_type in (urwid.WEIGHT, urwid.GIVEN):
                with self.subTest(amount=amount, width_type=width_type):
                    with self.assertRaises(urwid.ColumnsError):
                        urwid.Columns.options(width_type, amount)

                    item = (width_type, amount, urwid.Text("a"))
                    with self.assertRaises(urwid.ColumnsError):
                        urwid.Columns([item])

                    columns = urwid.Columns([urwid.Text("b")])
                    options = (width_type, amount, False)
                    with self.assertRaises(urwid.ColumnsError):
                        columns.contents.append((urwid.Text("a"), options))
                    with self.assertRaises(urwid.ColumnsError):
                        columns.contents = [(urwid.Text("a"), options)]

    def test_given_width_not_int_rejected(self) -> None:
        """A given width is a number of columns, so a float is rejected even when it is integral."""
        for amount in (1.5, 3.0):
            with self.subTest(amount=amount):
                with self.assertRaises(urwid.ColumnsError):
                    urwid.Columns([(urwid.GIVEN, amount, urwid.Text("a"))])
                with self.assertRaises(urwid.ColumnsError):
                    urwid.Columns([(amount, urwid.Text("a"))])
                columns = urwid.Columns([])
                with self.assertRaises(urwid.ColumnsError):
                    columns.contents.append((urwid.Text("a"), (urwid.GIVEN, amount, False)))
                with self.assertRaises(urwid.ColumnsError):
                    columns.contents = [(urwid.Text("a"), (urwid.GIVEN, amount, False))]
                self.assertEqual(0, len(columns.contents))
        self.assertEqual(1, len(urwid.Columns([(urwid.WEIGHT, 1.5, urwid.Text("a"))]).contents))

    def test_huge_finite_weights(self) -> None:
        """Weights scaled down to keep a float from overflowing still divide the width between them."""
        columns = urwid.Columns(
            [urwid.Text("a"), (urwid.WEIGHT, 1e308, urwid.Text("b")), (urwid.WEIGHT, 1e308, urwid.Text("c"))]
        )
        self.assertEqual([1, 10, 9], columns.column_widths((20,)))
        self.assertEqual(20, columns.render((20,)).cols())

        # the weight that scaling takes to 0.0 is still nonzero, so its column keeps the floor of a weighted column
        columns = urwid.Columns(
            [(urwid.WEIGHT, 1e-20, urwid.Text("a")), (urwid.WEIGHT, 1.7e308, urwid.Text("b"))],
            min_width=0,
            shrink_pack=True,
        )
        self.assertEqual([1, 9], columns.column_widths((10,)))
        self.assertEqual(10, columns.render((10,)).cols())

    def test_integer_weights_divided_exactly(self) -> None:
        """Round the share of an integer weight from its exact value, not from a float quotient."""
        # 10 * w / (w + w2) is just under 4.5, which a float quotient rounds to 4.5
        columns = urwid.Columns(
            [(urwid.WEIGHT, 127047204232940595, urwid.Text("a")), (urwid.WEIGHT, 155279916284705177, urwid.Text("b"))]
        )
        self.assertEqual([4, 6], columns.column_widths((10,)))
        self.assertEqual(10, columns.render((10,)).cols())

    def test_all_zero_weights(self) -> None:
        """Columns whose weights are all zero keep their minimum width instead of dividing by a zero total."""
        columns = urwid.Columns([(urwid.WEIGHT, 0, urwid.Text("a")), (urwid.WEIGHT, 0, urwid.Text("b"))])
        self.assertEqual([1, 1], columns.column_widths((20,)))
        self.assertEqual(20, columns.render((20,)).cols())

    def test_fixed_column_sizes_weights_too_far_apart(self) -> None:
        """Raise ColumnsError when the weight ratio scales a fixed width past what a float can hold."""
        columns = urwid.Columns([(urwid.WEIGHT, 5e-324, urwid.Text("a")), (urwid.WEIGHT, 1, urwid.Text("b"))])
        with self.assertRaisesRegex(urwid.ColumnsError, "too far apart"):
            columns.pack(())
        with self.assertRaisesRegex(urwid.ColumnsError, "too far apart"):
            columns.render(())

    def test_keypress_child_changes_contents(self) -> None:
        """An unhandled key moves the focus from the contents the focused child left behind."""
        with self.subTest("Items before the focus removed"):
            edits = [urwid.Edit("", text) for text in "abc"]
            columns = urwid.Columns(
                [*edits, ParentMutatingText("d", lambda: columns.contents.__delitem__(slice(0, 2)))]
            )
            columns.focus_position = 3
            self.assertIsNone(columns.keypress((40,), "left"))
            self.assertIs(edits[2], columns.focus)

        with self.subTest("All items removed"):
            columns = urwid.Columns(
                [urwid.Edit("", "a"), ParentMutatingText("b", lambda: columns.contents.__delitem__(slice(None)))]
            )
            columns.focus_position = 1
            self.assertEqual("left", columns.keypress((40,), "left"))

        with self.subTest("All items removed, select navigation"):
            columns = urwid.Columns(
                [urwid.Edit("", "a"), ParentMutatingText("b", lambda: columns.contents.__delitem__(slice(None)))],
                select_navigation=True,
            )
            columns.focus_position = 1
            self.assertEqual("tab", columns.keypress((40,), "tab"))

    def test_move_cursor_to_coords_child_changes_contents(self) -> None:
        """The focus does not move to a position the child's contents change made stale."""
        columns = urwid.Columns([urwid.Edit("", "a"), ParentMutatingText("b", lambda: columns.contents.__delitem__(0))])
        self.assertFalse(columns.move_cursor_to_coords((40,), 30, 0))
        self.assertEqual(0, columns.focus_position)

    def test_redraw_after_undrawn_pack_column_changes(self) -> None:
        """Draw the Columns again when a pack column it did not draw changes width."""
        empty = urwid.Text("")
        dropped = urwid.Text("x" * 10)
        fixed_empty = urwid.Text("")
        for name, columns, size, change, expected in (
            (
                "0 wide",
                urwid.Columns([(urwid.PACK, empty), urwid.Text("rest")]),
                (8,),
                lambda: empty.set_text("ab"),
                (b"abrest  ",),
            ),
            (
                "dropped for room",
                urwid.Columns([urwid.Text("left"), (urwid.PACK, dropped)]),
                (8,),
                lambda: dropped.set_text("y"),
                (b"left   y",),
            ),
            (
                "fixed",
                urwid.Columns([(urwid.PACK, fixed_empty), (urwid.PACK, urwid.Text("rest"))]),
                (),
                lambda: fixed_empty.set_text("ab"),
                (b"abrest",),
            ),
        ):
            with self.subTest(name):
                assert_redraws_after_child_change(self, columns, size, change, expected)

    def test_undrawn_box_only_pack_column(self) -> None:
        """Render a Columns whose undrawn pack column holds a widget that only supports BOX sizing."""

        class ZeroPackFill(urwid.SolidFill):
            """A BOX-only widget that packs to 0 columns, so a pack column holding it is not drawn."""

            def pack(self, size=(), focus=False):
                return (0, 1)

        columns = urwid.Columns([(urwid.PACK, ZeroPackFill("x")), urwid.SolidFill("a")])
        with self.assertWarns(urwid.widget.ColumnsWarning):
            self.assertEqual((b"aaa", b"aaa"), tuple(columns.render((3, 2)).text))

    def test_squish(self):
        urwid.testing.check_box_sizing(urwid.Columns([urwid.SolidFill()]))
        urwid.testing.check_box_sizing(urwid.Columns([(4, urwid.SolidFill())]))


class ColumnsSelectNavigationTest(unittest.TestCase):
    """``select_navigation`` moves the focus on unhandled ``'next selectable'``/``'prev selectable'``."""

    size = (20,)

    def _columns(self, *, select_navigation: bool = True) -> urwid.Columns:
        return urwid.Columns(
            [SelectableText("a"), urwid.Text("-"), SelectableText("b"), urwid.Text("-"), SelectableText("c")],
            select_navigation=select_navigation,
        )

    def test_off_by_default(self) -> None:
        """Without the flag the key is returned and the entry hook keeps the focus."""
        columns = self._columns(select_navigation=False)
        self.assertEqual("tab", columns.keypress(self.size, "tab"))
        self.assertEqual(0, columns.focus_position)
        columns.focus_position = 2
        columns.enter_selectable(reverse=True)
        self.assertEqual(2, columns.focus_position)

    def test_traversal(self) -> None:
        """Steps skip non-selectable children, and past the edge the key is returned after a reset."""
        columns = self._columns()
        self.assertIsNone(columns.keypress(self.size, "tab"))
        self.assertEqual(2, columns.focus_position)
        self.assertIsNone(columns.keypress(self.size, "ctrl n"))
        self.assertEqual(4, columns.focus_position)
        self.assertEqual("tab", columns.keypress(self.size, "tab"))
        self.assertEqual(0, columns.focus_position)
        self.assertEqual("ctrl p", columns.keypress(self.size, "ctrl p"))
        self.assertEqual(4, columns.focus_position)
        self.assertIsNone(columns.keypress(self.size, "shift tab"))
        self.assertEqual(2, columns.focus_position)

    def test_contents_changed_between_presses(self) -> None:
        """An appended selectable is reached, and a removal continues from the new focus."""
        columns = self._columns()
        columns.focus_position = 4
        columns.contents.append((SelectableText("d"), columns.options()))
        self.assertIsNone(columns.keypress(self.size, "tab"))
        self.assertEqual(5, columns.focus_position)
        del columns.contents[3:]
        self.assertEqual(2, columns.focus_position)
        self.assertEqual("tab", columns.keypress(self.size, "tab"))
        self.assertEqual(0, columns.focus_position)

    def test_child_keeps_handled_key(self) -> None:
        """A child that handles the key keeps it."""
        columns = urwid.Columns([urwid.Edit(allow_tab=True), SelectableText("b")], select_navigation=True)
        self.assertIsNone(columns.keypress(self.size, "tab"))
        self.assertEqual(0, columns.focus_position)
