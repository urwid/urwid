from __future__ import annotations

import urwid
import urwid.testing
from tests.util import SelectableText
from tests.widgets.columns.util import ColumnsTestBase, ParentMutatingText


class ColumnsHiddenColumnTest(ColumnsTestBase):
    def test_zero_width_column(self):
        elem_1 = urwid.BoxAdapter(urwid.SolidFill("#"), 2)
        elem_2 = urwid.BoxAdapter(urwid.SolidFill("*"), 4)

        widget = urwid.Columns((elem_1, (0, elem_2)))
        self.assertEqual((3, 2), widget.pack((3,)))

        canvas = widget.render((3,))
        self.assertEqual(2, canvas.rows())
        self.assertEqual(3, canvas.cols())
        self.assertEqual([b"###", b"###"], canvas.text)

    def test_hidden_focus_column_cursor(self) -> None:
        widget = urwid.Columns([(10, urwid.Edit("", "abc"))])
        self.assertEqual([0], widget.column_widths((5,), focus=True))
        self.assertIsNone(widget.render((5,), focus=True).cursor)
        self.assertIsNone(widget.get_cursor_coords((5,)))
        self.assertEqual(0, widget.get_pref_col((5,)))

        canvas = urwid.ListBox([widget]).render((5, 3), focus=True)
        self.assertIsNone(canvas.cursor)

    def test_hidden_column_positions(self) -> None:
        def make_columns() -> tuple[urwid.Columns, urwid.Edit]:
            edit = urwid.Edit("", "cdef", edit_pos=2)
            # the first column is dropped and rendered without its divider
            return urwid.Columns([(6, urwid.Edit("", "ab")), (4, edit)], dividechars=1, focus_column=1), edit

        widget, edit = make_columns()
        self.assertEqual([0, 4], widget.column_widths((5,), focus=True))
        canvas = widget.render((5,), focus=True)
        self.assertEqual([b"cdef "], canvas.text)
        self.assertEqual((2, 0), canvas.cursor)
        self.assertEqual((2, 0), widget.get_cursor_coords((5,)))
        self.assertEqual(2, widget.get_pref_col((5,)))

        with self.subTest("move_cursor_to_coords"):
            widget, edit = make_columns()
            self.assertTrue(widget.move_cursor_to_coords((5,), 1, 0))
            self.assertEqual(1, edit.edit_pos)

        with self.subTest("mouse_event"):
            widget, edit = make_columns()
            self.assertTrue(widget.mouse_event((5,), "mouse press", 1, 1, 0, True))
            self.assertEqual(1, edit.edit_pos)

    def test_given_zero_column_has_no_divider(self) -> None:
        """A column sized ``(GIVEN, 0)`` reserves no divider, as render draws none for it."""
        with self.subTest("hidden middle column"):
            widget = urwid.Columns(
                [(4, urwid.Text("aaaa")), (0, urwid.Text("bbbb")), (4, urwid.Text("cccc"))],
                dividechars=3,
            )
            self.assertEqual([4, 0, 4], widget.column_widths((11,)))
            self.assertEqual([b"aaaa   cccc"], widget.render((11,)).text)

        with self.subTest("pack column of width 0"):
            widget = urwid.Columns(
                [(4, urwid.Text("aaaa")), (urwid.PACK, urwid.Text("")), (4, urwid.Text("cccc"))],
                dividechars=3,
            )
            self.assertEqual([4, 0, 4], widget.column_widths((11,)))
            self.assertEqual([b"aaaa   cccc"], widget.render((11,)).text)

        with self.subTest("hidden last column"):
            widget = urwid.Columns([(4, urwid.Text("aaaa")), (0, urwid.Text("bbbb"))], dividechars=3)
            self.assertEqual([4, 0], widget.column_widths((4,)))
            self.assertEqual([b"aaaa"], widget.render((4,)).text)

        with self.subTest("pack"):
            widget = urwid.Columns(
                [(0 if i % 2 else 1, SelectableText("x")) for i in range(14)],
                dividechars=1,
            )
            self.assertEqual((13, 1), widget.pack(()))
            self.assertEqual(13, widget.render(()).cols())

    def test_hidden_column_gets_no_cursor_or_keys(self) -> None:
        """The cursor movement does not focus a hidden column, and a hidden focus column gets no keys."""
        for col, expected in (("left", 1), ("right", 1), (-1, 1), (0, 1)):
            with self.subTest(col=col):
                widget = urwid.Columns(
                    [(0, urwid.Edit("", "a")), (3, urwid.Edit("", "b")), (0, urwid.Edit("", "c"))],
                    focus_column=1,
                )
                self.assertTrue(widget.move_cursor_to_coords((5,), col, 0))
                self.assertEqual(expected, widget.focus_position)

        edit = urwid.Edit("", "abc")
        widget = urwid.Columns([(3, SelectableText("a")), (0, edit)], focus_column=1)
        self.assertEqual("x", widget.keypress((5,), "x"))
        self.assertEqual("abc", edit.edit_text)
        self.assertIsNone(widget.keypress((5,), "left"))
        self.assertEqual(0, widget.focus_position)

    def test_focus_column(self):
        button_1 = urwid.Button("Selectable")
        button_2 = urwid.Button("Other selectable")
        widget_list = [
            (urwid.PACK, urwid.Text("Non selectable")),
            (urwid.PACK, button_1),
            (urwid.PACK, button_2),
            (urwid.PACK, urwid.Text("The end")),
        ]
        with self.subTest("Not provided -> select first selectable"):
            widget = urwid.Columns(widget_list)
            self.assertEqual(1, widget.focus_position)
            widget.keypress((), "left")
            self.assertEqual(1, widget.focus_position)

        with self.subTest("Exact index"):
            widget = urwid.Columns(widget_list, focus_column=2)
            self.assertEqual(2, widget.focus_position)
            widget.keypress((), "left")
            self.assertEqual(1, widget.focus_position)

        with self.subTest("Exact widget"):
            widget = urwid.Columns(widget_list, focus_column=button_2)
            self.assertEqual(2, widget.focus_position)
            self.assertEqual(button_2, widget.focus)
            widget.keypress((), "left")
            self.assertEqual(1, widget.focus_position)

        with self.subTest("Widget not in the list, as Pile does"), self.assertRaises(ValueError):
            urwid.Columns(widget_list, focus_column=urwid.Text("Other"))

    def test_keypress_empty_contents(self) -> None:
        self.assertEqual("x", urwid.Columns([]).keypress((10,), "x"))

    def test_cursor_empty_contents(self) -> None:
        """An empty Columns has no cursor and nothing to move to, as an empty Pile."""
        columns = urwid.Columns([])
        for size in ((10,), (10, 3)):
            with self.subTest(size=size):
                self.assertIsNone(columns.get_cursor_coords(size))
                self.assertIsNone(columns.get_pref_col(size))
                self.assertFalse(columns.move_cursor_to_coords(size, 0, 0))

    def test_keypress_skips_hidden_column(self) -> None:
        """A column that is not drawn is skipped by the arrow keys and Tab.

        The cases are ``(GIVEN, 0)``, packed to 0, of weight 0 with a ``min_width`` of 0, and of weight 0 in a fixed
        Columns.
        """
        for hidden, min_width, size in (
            ((urwid.GIVEN, 0, SelectableText("hidden")), 1, (20,)),
            ((urwid.PACK, SelectableText("")), 1, (20,)),
            ((urwid.PACK, SelectableText("")), 1, ()),
            ((urwid.WEIGHT, 0, SelectableText("hidden")), 0, (20,)),
            ((urwid.WEIGHT, 0, SelectableText("hidden")), 1, ()),
        ):
            for key, start, expected in (("right", 0, 2), ("left", 2, 0), ("tab", 0, 2), ("shift tab", 2, 0)):
                with self.subTest(hidden=hidden[0], min_width=min_width, size=size, key=key):
                    columns = urwid.Columns(
                        [SelectableText("a"), hidden, SelectableText("c")],
                        min_width=min_width,
                        select_navigation=True,
                    )
                    columns.focus_position = start
                    self.assertIsNone(columns.keypress(size, key))
                    self.assertEqual(expected, columns.focus_position)

    def test_select_column_hidden_by_last_layout(self) -> None:
        """The focus moves skip a column only while the last layout left it 0 wide."""

        class WideWhenFocused(SelectableText):
            """Selectable text that packs 3 columns wide when focused and 0 otherwise."""

            def pack(self, size=(), focus=False):
                return (3 if focus else 0, 1)

        with self.subTest("0 wide while unfocused"):
            columns = urwid.Columns([(urwid.PACK, SelectableText("a")), (urwid.PACK, WideWhenFocused(""))])
            self.assertEqual("right", columns.keypress((20,), "right"))
            self.assertEqual(0, columns.focus_position)

        with self.subTest("weight 0 drawn min_width wide"):
            columns = urwid.Columns([SelectableText("a"), (urwid.WEIGHT, 0, SelectableText("b"))])
            self.assertIsNone(columns.keypress((20,), "right"))
            self.assertEqual(1, columns.focus_position)

        for key in ("right", "tab"):
            with self.subTest("contents changed by the focus column", key=key):
                columns = urwid.Columns(
                    [
                        ParentMutatingText(
                            "a", lambda: columns.contents.append((SelectableText("new"), columns.options()))
                        ),
                        (urwid.WEIGHT, 0, SelectableText("hidden")),
                        SelectableText("c"),
                    ],
                    min_width=0,
                    select_navigation=True,
                )
                columns.render((20,), focus=True)
                self.assertIsNone(columns.keypress((20,), key))
                self.assertEqual(2, columns.focus_position)

        with self.subTest("fixed layout between two equal layouts"):
            columns = urwid.Columns([SelectableText("a"), (urwid.WEIGHT, 0, SelectableText("b")), SelectableText("c")])
            columns.column_widths((20,), focus=True)
            columns.get_column_sizes((), focus=True)
            self.assertIsNone(columns.keypress((20,), "right"))
            self.assertEqual(1, columns.focus_position)

        with self.subTest("focus_first_selectable"):
            columns = urwid.Columns([(urwid.PACK, SelectableText("")), SelectableText("b")], focus_column=1)
            columns.column_widths((20,), focus=True)
            self.assertTrue(columns.focus_first_selectable())
            self.assertEqual(1, columns.focus_position)

        for hidden in ((urwid.PACK, SelectableText("")), (urwid.WEIGHT, 0, SelectableText(""))):
            with self.subTest("contents changed after the layout", hidden=hidden[0]):
                columns = urwid.Columns([hidden, SelectableText("b")], focus_column=1, min_width=0)
                columns.column_widths((20,), focus=True)
                columns.contents.insert(0, (SelectableText("a"), columns.options()))
                self.assertTrue(columns.focus_first_selectable())
                self.assertEqual(0, columns.focus_position)

    def test_select_skips_every_zero_width_column(self) -> None:
        """Left, right and select navigation skip a column of width 0, whatever left it 0 wide."""

        class OverriddenWidths(urwid.Columns):
            """Columns that lays out its middle column 0 wide through an overridden ``column_widths``."""

            def column_widths(self, size, focus=False):
                return [3, 0, size[0] - 3]

        cases = {
            "dropped for lack of room": (
                lambda: urwid.Columns(
                    [(5, SelectableText("a")), (5, SelectableText("b")), (5, SelectableText("c"))],
                    focus_column=2,
                    select_navigation=True,
                ),
                (5,),
                2,
                ("left", "shift tab"),
                None,
            ),
            "packed to 0": (
                lambda: urwid.Columns(
                    [SelectableText("a"), (urwid.PACK, SelectableText("")), SelectableText("c")],
                    select_navigation=True,
                ),
                (20,),
                0,
                ("right", "tab"),
                2,
            ),
            "weight 0 with min_width 0": (
                lambda: urwid.Columns(
                    [SelectableText("a"), (urwid.WEIGHT, 0, SelectableText("b")), SelectableText("c")],
                    min_width=0,
                    select_navigation=True,
                ),
                (20,),
                0,
                ("right", "tab"),
                2,
            ),
            "overridden column_widths": (
                lambda: OverriddenWidths(
                    [SelectableText("a"), SelectableText("b"), SelectableText("c")],
                    select_navigation=True,
                ),
                (20,),
                0,
                ("right", "tab"),
                2,
            ),
        }
        for name, (make, size, start, keys, expected) in cases.items():
            for key in keys:
                with self.subTest(name, key=key):
                    columns = make()
                    columns.focus_position = start
                    columns.render(size, focus=True)
                    if expected is None:
                        # every column left of the focus is dropped: the key is returned and the focus stays
                        self.assertEqual(key, columns.keypress(size, key))
                        self.assertEqual(start, columns.focus_position)
                    else:
                        self.assertIsNone(columns.keypress(size, key))
                        self.assertEqual(expected, columns.focus_position)

    def test_navigation_does_not_scroll_to_columns_left_out(self) -> None:
        """Columns that do not fit the width are not reached by the keys, so the focus never moves off screen."""
        for key, start in (("right", 0), ("left", 2), ("tab", 0), ("shift tab", 2)):
            with self.subTest(key=key):
                columns = urwid.Columns(
                    [(10, SelectableText(str(i))) for i in range(3)],
                    focus_column=start,
                    select_navigation=True,
                )
                columns.render((15,), focus=True)
                self.assertEqual(key, columns.keypress((15,), key))
                self.assertEqual(start, columns.focus_position)

    def test_hidden_focus_column_kept_through_resize(self) -> None:
        """A resize that hides the focus column and one that shows it again leave the focus position unchanged."""
        columns = urwid.Columns(
            [(5, SelectableText("a")), (5, urwid.Edit("", "b")), (5, SelectableText("c"))],
            focus_column=1,
        )
        columns.render((15,), focus=True)
        self.assertEqual((5 + 1, 0), columns.get_cursor_coords((15,)))

        with self.subTest("hidden"):
            # the column left of the focus is dropped first, the one right of it is not laid out
            self.assertEqual([0, 0], columns.column_widths((4,), focus=True))
            columns.render((4,), focus=True)
            self.assertIsNone(columns.get_cursor_coords((4,)))
            for key in ("left", "right"):
                self.assertEqual(key, columns.keypress((4,), key))
                self.assertEqual(1, columns.focus_position)

        with self.subTest("shown again"):
            columns.render((15,), focus=True)
            self.assertEqual(1, columns.focus_position)
            self.assertEqual((5 + 1, 0), columns.get_cursor_coords((15,)))

    def test_layout_attributes_invalidate(self) -> None:
        """Setting ``dividechars`` or ``min_width`` lays the columns out again and redraws them."""
        with self.subTest("dividechars"):
            widget = urwid.Columns([(4, urwid.Text("aaaa")), (4, urwid.Text("cccc"))])
            self.assertEqual([b"aaaacccc"], widget.render((8,)).text)
            widget.dividechars = 1
            self.assertEqual([4], widget.column_widths((8,)))
            self.assertEqual([b"aaaa    "], widget.render((8,)).text)

        with self.subTest("min_width"):
            widget = urwid.Columns([urwid.Text("a"), urwid.Text("b"), urwid.Text("c")])
            self.assertEqual([1, 1], widget.column_widths((2,)))
            widget.min_width = 2
            self.assertEqual([2], widget.column_widths((2,)))

        with self.subTest("shrink_pack"):
            widget = urwid.Columns([(urwid.PACK, urwid.Text("aaaa")), SelectableText("b")], focus_column=1)
            self.assertEqual([0, 3], widget.column_widths((3,)))
            widget.shrink_pack = True
            self.assertEqual([2, 1], widget.column_widths((3,)))

    def test_shrink_pack(self) -> None:
        """With ``shrink_pack`` a 'pack' column that renders at any width narrows before a column is dropped."""

        class FixedBox(urwid.Widget):
            """A widget 6 columns wide when packed, which renders as a box but not as a flow widget."""

            _sizing = frozenset((urwid.FIXED, urwid.BOX))

            def pack(self, size: tuple[()] | tuple[int, int] = (), focus: bool = False) -> tuple[int, int]:
                return (6, 1)

            def render(self, size: tuple[()] | tuple[int, int], focus: bool = False) -> urwid.SolidCanvas:
                return urwid.SolidCanvas("x", *(size or self.pack(size, focus)))

        label = "Select the file system:"
        for name, contents, kwargs, size, widths in (
            ("flow, not narrowed", [(urwid.PACK, urwid.Text(label)), urwid.Edit()], {}, (23,), [0, 23]),
            ("flow", [(urwid.PACK, urwid.Text(label)), urwid.Edit()], {"shrink_pack": True}, (23,), [22, 1]),
            (
                "floor at min_width",
                [(urwid.PACK, urwid.Text(label)), urwid.Edit()],
                {"shrink_pack": True, "min_width": 10},
                (22,),
                [12, 10],
            ),
            (
                "in proportion to the width above the floor",
                [(urwid.PACK, urwid.Text("a" * 10)), (urwid.PACK, urwid.Text("b" * 20)), urwid.Edit()],
                {"shrink_pack": True},
                (23,),
                [8, 14, 1],
            ),
            (
                "FIXED only keeps its width",
                [(urwid.PACK, urwid.BigText("1234", urwid.Thin3x3Font())), urwid.Edit()],
                {"shrink_pack": True},
                (10,),
                [0, 10],
            ),
            ("BOX in a flow render", [(urwid.PACK, FixedBox()), urwid.Edit()], {"shrink_pack": True}, (5,), [0, 5]),
            ("BOX in a box render", [(urwid.PACK, FixedBox()), urwid.Edit()], {"shrink_pack": True}, (5, 2), [4, 1]),
            (
                "min_width 0, not narrowed",
                [(urwid.PACK, urwid.Text("x" * 12)), (urwid.PACK, urwid.Text("yyy")), urwid.Edit()],
                {"min_width": 0},
                (10,),
                [0, 3, 7],
            ),
            (
                "min_width 0 keeps the weighted focus column",
                [(urwid.PACK, urwid.Text("x" * 12)), (urwid.PACK, urwid.Text("yyy")), urwid.Edit()],
                {"shrink_pack": True, "min_width": 0},
                (10,),
                [6, 3, 1],
            ),
            (
                "min_width 0 keeps the weighted columns after the focus",
                [(urwid.PACK, urwid.Text("x" * 7)), urwid.Edit(), urwid.Edit()],
                {"shrink_pack": True, "min_width": 0, "dividechars": 2, "focus_column": 0},
                (10,),
                [4, 1, 1],
            ),
            (
                "a column after the focus, not narrowed",
                [urwid.Edit(), (urwid.PACK, urwid.Text("a" * 10))],
                {"dividechars": 1, "focus_column": 0},
                (8,),
                [8],
            ),
            (
                "a column after the focus kept by narrowing",
                [urwid.Edit(), (urwid.PACK, urwid.Text("a" * 10))],
                {"shrink_pack": True, "dividechars": 1, "focus_column": 0},
                (8,),
                [1, 6],
            ),
            (
                "the focus column narrows",
                [(urwid.PACK, urwid.Text("a" * 10)), (urwid.PACK, SelectableText("b" * 10))],
                {"shrink_pack": True, "dividechars": 1},
                (12,),
                [5, 6],
            ),
        ):
            with self.subTest(name):
                widget = urwid.Columns(contents, **{"focus_column": len(contents) - 1, "dividechars": 0, **kwargs})
                self.assertEqual(widths, widget.column_widths(size, focus=True))

        with self.subTest("BOX in a flow render, then in a box render of the same width"):
            widget = urwid.Columns([(urwid.PACK, FixedBox()), urwid.Edit()], focus_column=1, shrink_pack=True)
            self.assertEqual([0, 5], widget.column_widths((5,), focus=True))
            self.assertEqual([4, 1], widget.column_widths((5, 2), focus=True))

        with self.subTest("the narrowed text wraps"):
            widget = urwid.Columns(
                [(urwid.PACK, urwid.Text("aaaa bbbb")), SelectableText("c")],
                focus_column=1,
                dividechars=1,
                shrink_pack=True,
            )
            self.assertEqual([b"aaaa c", b"bbbb  "], widget.render((6,), focus=True).text)
            self.assertEqual(
                "<Columns selectable fixed/flow widget (2 items) dividechars=1 focus_column=1 shrink_pack=True>",
                repr(widget),
            )

    def test_default_focus_skips_hidden_columns(self) -> None:
        """A column that is not drawn gets the initial focus only when no other column is selectable."""
        for hidden, min_width in (
            ((urwid.GIVEN, 0, SelectableText("hidden")), 1),
            ((urwid.WEIGHT, 0, SelectableText("hidden")), 0),
        ):
            with self.subTest(hidden=hidden[0], other_selectable=True):
                columns = urwid.Columns([hidden, SelectableText("b")], min_width=min_width)
                self.assertEqual(1, columns.focus_position)
            with self.subTest(hidden=hidden[0], other_selectable=False):
                columns = urwid.Columns(
                    [urwid.Text("a"), hidden, (*hidden[:-1], SelectableText("hidden"))],
                    min_width=min_width,
                )
                self.assertEqual(1, columns.focus_position)
        with self.subTest("weight 0 drawn min_width wide"):
            columns = urwid.Columns([(urwid.WEIGHT, 0, SelectableText("a")), SelectableText("b")])
            self.assertEqual(0, columns.focus_position)

    def test_select_reset_skips_given_zero(self) -> None:
        """The reset past the last column and ``focus_first_selectable`` skip a hidden first column."""
        columns = urwid.Columns(
            [(urwid.GIVEN, 0, SelectableText("hidden")), SelectableText("b"), SelectableText("c")],
            select_navigation=True,
        )
        columns.focus_position = 2
        self.assertEqual("tab", columns.keypress((20,), "tab"))
        self.assertEqual(1, columns.focus_position)
        columns.focus_position = 0
        self.assertTrue(columns.focus_first_selectable())
        self.assertEqual(1, columns.focus_position)
