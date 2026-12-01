from __future__ import annotations

import math
import unittest
import warnings

import urwid
import urwid.testing
from tests.util import SelectableText, assert_redraws_after_child_change
from tests.widgets.pile.util import PileTestBase


class PileFocusAndWeightsTest(PileTestBase):
    def test_select_change(self):
        self.ktest("simple up", [SelectableText("")], 0, "up", "up", 0, 0)
        self.ktest("simple down", [SelectableText("")], 0, "down", "down", 0, 0)
        self.ktest("ignore up", [urwid.Text(""), SelectableText("")], 1, "up", "up", 1, 0)
        self.ktest("ignore down", [SelectableText(""), urwid.Text("")], 0, "down", "down", 0, 0)
        self.ktest("step up", [SelectableText(""), SelectableText("")], 1, "up", None, 0, 0)
        self.ktest("step down", [SelectableText(""), SelectableText("")], 0, "down", None, 1, 0)
        self.ktest("skip step up", [SelectableText(""), urwid.Text(""), SelectableText("")], 2, "up", None, 0, 0)
        self.ktest("skip step down", [SelectableText(""), urwid.Text(""), SelectableText("")], 0, "down", None, 2, 0)
        self.ktest(
            "pad skip step up",
            [urwid.Text(""), SelectableText(""), urwid.Text(""), SelectableText("")],
            3,
            "up",
            None,
            1,
            0,
        )
        self.ktest(
            "pad skip step down",
            [SelectableText(""), urwid.Text(""), SelectableText(""), urwid.Text("")],
            0,
            "down",
            None,
            2,
            0,
        )
        self.ktest(
            "padi skip step up",
            [SelectableText(""), urwid.Text(""), SelectableText(""), urwid.Text(""), SelectableText("")],
            4,
            "up",
            None,
            2,
            0,
        )
        self.ktest(
            "padi skip step down",
            [SelectableText(""), urwid.Text(""), SelectableText(""), urwid.Text(""), SelectableText("")],
            0,
            "down",
            None,
            2,
            0,
        )
        e = urwid.Edit("", "abcd", edit_pos=1)
        e.keypress((20,), "right")  # set a pref_col
        self.ktest("pref step up", [SelectableText(""), urwid.Text(""), e], 2, "up", None, 0, 2)
        self.ktest("pref step down", [e, urwid.Text(""), SelectableText("")], 0, "down", None, 2, 2)
        z = urwid.Edit("", "1234")
        self.ktest("prefx step up", [z, urwid.Text(""), e], 2, "up", None, 0, 2)
        assert z.get_pref_col((20,)) == 2
        z = urwid.Edit("", "1234")
        self.ktest("prefx step down", [e, urwid.Text(""), z], 0, "down", None, 2, 2)
        assert z.get_pref_col((20,)) == 2

    def test_init_with_a_generator(self):
        urwid.Pile(urwid.Text(c) for c in "ABC")

    def test_change_focus_with_mouse(self):
        p = urwid.Pile([urwid.Edit(), urwid.Edit()])
        self.assertEqual(p.focus_position, 0)
        p.mouse_event((10,), "button press", 1, 1, 1, True)
        self.assertEqual(p.focus_position, 1)

    def test_zero_weight(self):
        p = urwid.Pile(
            [
                urwid.SolidFill("a"),
                ("weight", 0, urwid.SolidFill("d")),
            ]
        )
        p.render((5, 4))

    def test_non_finite_size_rejected(self) -> None:
        """Reject a size that is not a finite number of at least 0."""
        for kind, amount in (
            ("weight", -1),
            ("given", -1),
            ("weight", math.inf),
            ("weight", math.nan),
            ("weight", 10**400),  # too large for a float
            ("given", math.inf),
            ("given", 10**400),  # too large for a float
        ):
            with self.subTest(kind=kind, amount=amount):
                with self.assertRaises(urwid.PileError):
                    urwid.Pile.options(kind, amount)
                with self.assertRaises(urwid.PileError):
                    urwid.Pile([(kind, amount, urwid.SolidFill())])
                pile = urwid.Pile([])
                with self.assertRaises(urwid.PileError):
                    pile.contents.append((urwid.SolidFill(), (kind, amount)))
                self.assertEqual(0, len(pile.contents))

    def test_given_size_not_int_rejected(self) -> None:
        """A given height is a number of rows, so a float is rejected even when it is integral."""
        for amount in (1.5, 3.0):
            with self.subTest(amount=amount):
                with self.assertRaises(urwid.PileError):
                    urwid.Pile([(urwid.GIVEN, amount, urwid.SolidFill())])
                with self.assertRaises(urwid.PileError):
                    urwid.Pile([(amount, urwid.SolidFill())])
                pile = urwid.Pile([])
                with self.assertRaises(urwid.PileError):
                    pile.contents.append((urwid.SolidFill(), (urwid.GIVEN, amount)))
                with self.assertRaises(urwid.PileError):
                    pile.contents = [(urwid.SolidFill(), (urwid.GIVEN, amount))]
                self.assertEqual(0, len(pile.contents))
        self.assertEqual(1, len(urwid.Pile([(urwid.WEIGHT, 1.5, urwid.SolidFill())]).contents))

    def test_huge_finite_weights_render(self) -> None:
        """Split rows by weight ratio even when the weights, their sum or rows * weight overflow a float."""
        for weights, expected in (
            ((1e308, 1e308), (25, 25)),  # float sum overflows
            ((10**308, 10**308), (25, 25)),  # int sum is too large for a float
            ((1e307, 1), (50, 0)),  # rows * weight overflows
        ):
            with self.subTest(weights=weights):
                pile = urwid.Pile([("weight", weight, urwid.SolidFill()) for weight in weights])
                self.assertEqual(expected, pile.get_rows_sizes((10, 50))[1])
                self.assertEqual(50, pile.render((10, 50)).rows())

    def test_integer_weights_divided_exactly(self) -> None:
        """Round the share of an integer weight from its exact value, not from a float quotient."""
        # 10 * w / (w + w2) is just under 4.5, which a float quotient rounds to 4.5
        pile = urwid.Pile(
            [("weight", weight, urwid.SolidFill()) for weight in (127047204232940595, 155279916284705177)]
        )
        self.assertEqual((4, 6), pile.get_rows_sizes((10, 10))[1])
        self.assertEqual(10, pile.render((10, 10)).rows())

    def test_weighted_heights_independent_of_focus(self) -> None:
        """Divide rows between weighted rows in index order, whichever row has the focus."""
        for weights, maxrow, expected in (
            ((1, 1), 3, (2, 1)),
            ((1, 1), 5, (3, 2)),
            ((1, 1), 7, (4, 3)),
            ((1, 1, 1), 10, (3, 4, 3)),
            ((2, 1, 1), 7, (4, 2, 1)),
            ((85, 15), 10, (9, 1)),
        ):
            for focus_item in range(len(weights)):
                with self.subTest(weights=weights, maxrow=maxrow, focus_item=focus_item):
                    pile = urwid.Pile(
                        [(urwid.WEIGHT, weight, urwid.SolidFill()) for weight in weights],
                        focus_item=focus_item,
                    )
                    self.assertEqual(expected, pile.get_rows_sizes((10, maxrow), focus=True)[1])
                    self.assertEqual(expected, pile.get_rows_sizes((10, maxrow), focus=False)[1])

    def test_weighted_focus_row_takes_a_row_from_nearest(self) -> None:
        """Give a weighted focus row left with no rows one row, from the nearest weighted row that has one."""
        for weights, focus_item, expected in (
            ((1, 1, 1), 0, (1, 1, 0)),
            ((1, 1, 1), 2, (1, 0, 1)),
            ((1, 0.1, 1), 1, (0, 1, 1)),  # rows 0 and 2 are equally near: the row above gives
        ):
            with self.subTest(weights=weights, focus_item=focus_item):
                pile = urwid.Pile(
                    [(urwid.WEIGHT, weight, urwid.SolidFill()) for weight in weights],
                    focus_item=focus_item,
                )
                self.assertEqual(expected, pile.get_rows_sizes((10, 2), focus=True)[1])

    def test_redraw_after_undrawn_row_changes(self) -> None:
        """Draw the Pile again when a row it did not draw, but whose own height it used, changes."""
        flow_adapter = urwid.BoxAdapter(urwid.SolidFill("#"), 0)
        box_adapter = urwid.BoxAdapter(urwid.SolidFill("#"), 0)
        only_adapter = urwid.BoxAdapter(urwid.SolidFill("#"), 0)
        nested = urwid.Pile([])
        weighted_nested = urwid.Pile([])
        shrinking = urwid.Text("a\nb\nc")
        for name, pile, size, change, expected, focus in (
            (
                "flow",
                urwid.Pile([urwid.Text("top"), flow_adapter]),
                (5,),
                lambda: setattr(flow_adapter, "height", 2),
                (b"top  ", b"#####", b"#####"),
                False,
            ),
            (
                "box",
                urwid.Pile([(urwid.PACK, urwid.Text("top")), (urwid.PACK, box_adapter), urwid.SolidFill(".")]),
                (5, 4),
                lambda: setattr(box_adapter, "height", 2),
                (b"top  ", b"#####", b"#####", b"....."),
                False,
            ),
            (
                "fixed",
                urwid.Pile([(urwid.PACK, urwid.Text("top")), (urwid.PACK, nested)]),
                (),
                lambda: nested.contents.append((urwid.Text("new"), nested.options())),
                (b"top", b"new"),
                False,
            ),
            (
                "fixed, weighted row",
                urwid.Pile([(urwid.PACK, urwid.Text("top")), (urwid.WEIGHT, 1, weighted_nested)]),
                (),
                lambda: weighted_nested.contents.append((urwid.Text("new"), weighted_nested.options())),
                (b"top", b"new"),
                False,
            ),
            (
                "pack row hidden for the focus",
                urwid.Pile([(urwid.PACK, shrinking), urwid.ListBox([urwid.Button("x")])], focus_item=1),
                (5, 3),
                lambda: shrinking.set_text("a"),
                (b"a    ", b"< x >", b"     "),
                True,
            ),
            (
                "every row hidden",
                urwid.Pile([(urwid.PACK, only_adapter)]),
                (5, 2),
                lambda: setattr(only_adapter, "height", 1),
                (b"#####", b"     "),
                False,
            ),
        ):
            with self.subTest(name):
                assert_redraws_after_child_change(self, pile, size, change, expected, focus=focus)

    def test_mouse_event_in_empty_pile(self):
        p = urwid.Pile([])
        p.mouse_event((5,), "button press", 1, 1, 1, False)
        p.mouse_event((5,), "button press", 1, 1, 1, True)

    def test_length(self):
        pile = urwid.Pile(urwid.Text(c) for c in "ABC")
        self.assertEqual(3, len(pile))
        self.assertEqual(3, len(pile.contents))

    def test_common(self):
        t1 = urwid.Text("one")
        t2 = urwid.Text("two")
        t3 = urwid.Text("three")
        sf = urwid.SolidFill("x")
        p = urwid.Pile([])

        with self.subTest("Focus"):
            self.assertEqual(p.focus, None)
            self.assertRaises(IndexError, lambda: p.focus_position)
            self.assertRaises(IndexError, lambda: setattr(p, "focus_position", None))
            self.assertRaises(IndexError, lambda: setattr(p, "focus_position", 0))

        with self.subTest("Contents change"):
            p.contents = [(t1, ("pack", None)), (t2, ("pack", None)), (sf, ("given", 3)), (t3, ("pack", None))]
            p.focus_position = 1
            del p.contents[0]
            self.assertEqual(p.focus_position, 0)
            p.contents[0:0] = [(t3, ("pack", None)), (t2, ("pack", None))]
            p.contents.insert(3, (t1, ("pack", None)))
            self.assertEqual(p.focus_position, 2)

        with self.subTest("Contents change validation"):
            p.contents.clear()
            self.assertRaises(urwid.PileError, lambda: p.contents.append(t1))
            self.assertRaises(urwid.PileError, lambda: p.contents.append((t1, None)))
            self.assertRaises(urwid.PileError, lambda: p.contents.append((t1, "given")))
            self.assertRaises(urwid.PileError, lambda: p.contents.append((t1, ("given",))))
            # Incorrect kind
            self.assertRaises(urwid.PileError, lambda: p.contents.append((t1, ("what", 0))))
            # incorrect size type
            self.assertRaises(urwid.PileError, lambda: p.contents.append((t1, ("given", ()))))
            # incorrect size
            self.assertRaises(urwid.PileError, lambda: p.contents.append((t1, ("given", -1))))
            # Float and int weight accepted
            p.contents.append((t1, ("weight", 1)))
            p.contents.append((t2, ("weight", 0.5)))
            self.assertEqual(("one", "two"), p.render((3,)).decoded_text)

    def test_delete_contents_with_negative_step(self) -> None:
        widgets = [urwid.Text(str(index)) for index in range(5)]
        for focus, expected_focus in enumerate((1, 1, 3, 3, 3)):
            with self.subTest(focus=focus):
                pile = urwid.Pile(widgets, focus_item=focus)
                del pile.contents[::-2]
                self.assertEqual([widgets[1], widgets[3]], [item[0] for item in pile.contents])
                self.assertIs(widgets[expected_focus], pile.focus)

    def test_focus_position(self):
        t1 = urwid.Text("one")
        t2 = urwid.Text("two")
        p = urwid.Pile([t1, t2])
        self.assertEqual(p.focus, t1)
        self.assertEqual(p.focus_position, 0)
        p.focus_position = 1
        self.assertEqual(p.focus, t2)
        self.assertEqual(p.focus_position, 1)
        p.focus_position = 0
        self.assertRaises(IndexError, lambda: setattr(p, "focus_position", -1))
        self.assertRaises(IndexError, lambda: setattr(p, "focus_position", 2))

    def test_focused_not_fit(self):
        """Pile not fit in size and focused widget is out of default display window"""
        widget = urwid.Pile(
            (
                (urwid.PACK, urwid.Text("top 0")),
                (urwid.PACK, urwid.Text("top 1")),
                urwid.ListBox((urwid.CheckBox("cb 0"),)),
                (urwid.PACK, urwid.Text("btm -2")),
                (urwid.PACK, urwid.Text("btm -1")),
            )
        )

        with self.subTest("Fit selectable only"):
            canvas = widget.render((8, 1), True)
            self.assertEqual(("[ ] cb 0",), canvas.decoded_text)

        with self.subTest("Fit selectable and some items"):
            canvas = widget.render((8, 2), True)
            self.assertEqual(
                (
                    "top 1   ",
                    "[ ] cb 0",
                ),
                canvas.decoded_text,
            )

        with self.subTest("Fit selectable and symmetric items"):
            canvas = widget.render((8, 3), True)
            self.assertEqual(
                (
                    "top 1   ",
                    "[ ] cb 0",
                    "btm -2  ",
                ),
                canvas.decoded_text,
            )

        with self.subTest("Not symmetric top"):
            canvas = urwid.Pile(
                (
                    (urwid.PACK, urwid.Text("top 0")),
                    (urwid.PACK, urwid.Text("top 1")),
                    urwid.ListBox((urwid.CheckBox("cb 0"),)),
                    (urwid.PACK, urwid.Text("btm -1")),
                )
            ).render((8, 3), True)
            self.assertEqual(
                (
                    "top 1   ",
                    "[ ] cb 0",
                    "btm -1  ",
                ),
                canvas.decoded_text,
            )

        with self.subTest("Not symmetric bottom"):
            canvas = urwid.Pile(
                (
                    (urwid.PACK, urwid.Text("top 0")),
                    urwid.ListBox((urwid.CheckBox("cb 0"),)),
                    (urwid.PACK, urwid.Text("btm -2")),
                    (urwid.PACK, urwid.Text("btm -1")),
                )
            ).render((8, 3), True)
            self.assertEqual(
                (
                    "top 0   ",
                    "[ ] cb 0",
                    "btm -2  ",
                ),
                canvas.decoded_text,
            )

        with self.subTest("Non-linear sizes should not break rendering"):
            canvas = urwid.Pile(
                (
                    (urwid.PACK, urwid.Text("multi\nline")),
                    (urwid.PACK, urwid.Text("top 1")),
                    urwid.ListBox((urwid.CheckBox("cb 0"),)),
                    (urwid.PACK, urwid.Text("also\nlines")),
                )
            ).render((8, 3), True)
            self.assertEqual(
                (
                    "top 1   ",
                    "[ ] cb 0",
                    "        ",
                ),
                canvas.decoded_text,
            )

        with self.subTest("In multiple weighted need to choose correct to show"):
            canvas = urwid.Pile(
                (
                    (urwid.PACK, urwid.Text("top 0")),
                    urwid.ListBox((urwid.CheckBox("cb 0"),)),
                    (urwid.PACK, urwid.Text("top 1")),
                    urwid.ListBox((urwid.CheckBox("cb 1"),)),
                    (urwid.PACK, urwid.Text("btm -2")),
                    urwid.ListBox((urwid.CheckBox("cb 1"),)),
                    (urwid.PACK, urwid.Text("btm -1")),
                ),
                focus_item=3,
            ).render((8, 3), True)
            self.assertEqual(
                (
                    "top 1   ",
                    "[ ] cb 1",
                    "btm -2  ",
                ),
                canvas.decoded_text,
            )


class PileListBoxFlowTest(unittest.TestCase):
    """A Pile holding a weighted ListBox with flow set."""

    def test_weight_list_box_with_pack_items(self) -> None:
        """The flow render equals the box render at the flow rows, and a box render gives the list what is left."""
        lbox = urwid.ListBox([urwid.Text("one two three four five"), urwid.Text("six")], flow=True)
        pile = urwid.Pile(
            [
                ("weight", 1, lbox),
                ("pack", urwid.Divider()),
                ("pack", urwid.Columns([urwid.Button("OK"), urwid.Button("Cancel")])),
            ]
        )
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            # FIXED comes from the button row, which gives the width the list is then laid out at.
            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW, urwid.FIXED)), pile.sizing())
            urwid.testing.check_sizing(pile, cols=20)
            rows = pile.rows((20,))
            self.assertEqual(lbox.rows((20,)) + 2, rows)
            self.assertEqual(
                urwid.testing.render_text(pile, (20, rows), focus=True),
                urwid.testing.render_text(pile, (20,), focus=True),
            )
            self.assertEqual(
                ["one two three four  ", "                    ", "< OK     >< Cancel >"],
                urwid.testing.render_text(pile, (20, 3), focus=True),
            )

    def test_up_and_down_keep_the_list_focus(self) -> None:
        """Up and Down from a pack item into the list leave the list focus where it was, with or without a bar."""
        for scrollbar, size, start, key, list_focus in (
            (False, (20,), 2, "up", 0),
            (False, (20,), 0, "down", 2),
            (True, (20,), 2, "up", 0),
            (False, (20, 4), 2, "up", 0),
            (True, (20, 4), 0, "down", 2),
        ):
            with self.subTest(scrollbar=scrollbar, size=size, key=key):
                lbox = urwid.ListBox(
                    urwid.SimpleListWalker([urwid.CheckBox(f"item {i}") for i in range(3)]),
                    flow=True,
                )
                middle = urwid.ScrollBar(lbox) if scrollbar else lbox
                pile = urwid.Pile(
                    [("pack", urwid.Edit("", "top")), ("weight", 1, middle), ("pack", urwid.Edit("", "bottom"))],
                )
                lbox.focus_position = list_focus
                pile.focus_position = start
                pile.render(size, focus=True)
                self.assertEqual([], urwid.testing.press(pile, size, key))
                self.assertEqual(1, pile.focus_position)
                self.assertEqual(list_focus, lbox.focus_position)


class PileSelectNavigationTest(unittest.TestCase):
    """``select_navigation`` moves the focus on unhandled ``'next selectable'``/``'prev selectable'``."""

    size = (10,)

    def _pile(self, *, select_navigation: bool = True) -> urwid.Pile:
        return urwid.Pile(
            [SelectableText("a"), urwid.Text("-"), SelectableText("b"), urwid.Text("-"), SelectableText("c")],
            select_navigation=select_navigation,
        )

    def test_off_by_default(self) -> None:
        """Without the flag the key is returned and the entry hook keeps the focus."""
        pile = self._pile(select_navigation=False)
        self.assertFalse(urwid.Pile([]).select_navigation)
        self.assertEqual("tab", pile.keypress(self.size, "tab"))
        self.assertEqual(0, pile.focus_position)
        pile.focus_position = 2
        pile.enter_selectable()
        self.assertEqual(2, pile.focus_position)

    def test_traversal(self) -> None:
        """Steps skip non-selectable children, and past the edge the key is returned after a reset."""
        pile = self._pile()
        self.assertIsNone(pile.keypress(self.size, "tab"))
        self.assertEqual(2, pile.focus_position)
        self.assertIsNone(pile.keypress(self.size, "tab"))
        self.assertEqual(4, pile.focus_position)
        self.assertEqual("tab", pile.keypress(self.size, "tab"))
        self.assertEqual(0, pile.focus_position)
        self.assertEqual("shift tab", pile.keypress(self.size, "shift tab"))
        self.assertEqual(4, pile.focus_position)
        self.assertIsNone(pile.keypress(self.size, "shift tab"))
        self.assertEqual(2, pile.focus_position)

    def test_contents_changed_between_presses(self) -> None:
        """An appended selectable is reached, and a removal continues from the new focus."""
        pile = self._pile()
        pile.focus_position = 4
        pile.contents.append((SelectableText("d"), pile.options()))
        self.assertIsNone(pile.keypress(self.size, "tab"))
        self.assertEqual(5, pile.focus_position)
        del pile.contents[3:]
        self.assertEqual(2, pile.focus_position)
        self.assertEqual("tab", pile.keypress(self.size, "tab"))
        self.assertEqual(0, pile.focus_position)

    def test_child_keeps_handled_key(self) -> None:
        """A child that handles the key keeps it."""
        pile = urwid.Pile([urwid.Edit(allow_tab=True), SelectableText("b")], select_navigation=True)
        self.assertIsNone(pile.keypress(self.size, "tab"))
        self.assertEqual(0, pile.focus_position)
        self.assertTrue(pile.focus.edit_text)

    def test_no_selectable_child(self) -> None:
        """Without a selectable child the key is returned."""
        pile = urwid.Pile([urwid.Text("a")], select_navigation=True)
        self.assertEqual("tab", pile.keypress(self.size, "tab"))
        self.assertFalse(pile.focus_first_selectable())

    def test_repr(self) -> None:
        """The flag shows in the repr only when set."""
        self.assertNotIn("select_navigation", repr(self._pile(select_navigation=False)))
        self.assertIn("select_navigation=True", repr(self._pile()))
