from __future__ import annotations

import typing
import warnings

import urwid
import urwid.testing
from tests.util import SelectableText
from tests.widgets.pile.util import NotAWidget, ParentMutatingText, PileTestBase


class ImplementWidget:
    __slots__ = ("name", "symbol")

    def sizing(self) -> frozenset[urwid.Sizing]:
        return frozenset((urwid.BOX, urwid.FLOW))

    @property
    def base_widget(self) -> urwid.AbstractWidget:
        return self

    def __init__(self, name: str, symbol: bytes) -> None:
        self.name = name
        self.symbol = symbol

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r}, symbol={self.symbol!r})"

    def selectable(self) -> bool:
        return False

    @property
    def focus(self) -> None:
        return None

    def _invalidate(self) -> None:
        pass

    def rows(self, max_col_row: tuple[int], focus: bool = False) -> int:
        return 1

    def pack(self, size: typing.Any, focus: bool = False) -> tuple[int, int]:
        return self.rows(size, focus)

    def render(self, max_col_row: tuple[int, int] | tuple[int], focus: bool = False) -> urwid.Canvas:
        maxcol = max_col_row[0]
        line = self.symbol * maxcol
        if len(max_col_row) == 1:
            return urwid.TextCanvas((line,), maxcol=maxcol)
        return urwid.TextCanvas((line,) * max_col_row[1], maxcol=maxcol)

    def keypress(self, size: tuple[int, int] | tuple[int], key: str) -> str | None:
        return key

    def mouse_event(
        self,
        size: tuple[int, int] | tuple[int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        return False


class ZeroRowsText(SelectableText):
    def rows(self, size: tuple[int], focus: bool = False) -> int:
        return 0

    def pack(self, size: tuple[()] | tuple[int] = (), focus: bool = False) -> tuple[int, int]:
        return (3, 0)

    def move_cursor_to_coords(self, size: tuple[int], col: int, row: int) -> bool:
        return True


class PileHiddenRowTest(PileTestBase):
    def test_hidden_focus_gets_no_keys_or_cursor(self) -> None:
        for rule in (0, (urwid.GIVEN, 0), (urwid.WEIGHT, 0)):
            with self.subTest(rule=rule):
                hidden = urwid.Edit("", "hidden")
                item = (*rule, urwid.Filler(hidden)) if isinstance(rule, tuple) else (rule, urwid.Filler(hidden))
                pile = urwid.Pile([item, (urwid.PACK, urwid.Edit("", "visible"))], focus_item=0)
                canvas = pile.render((20, 5), True)
                self.assertEqual("visible             ", canvas.decoded_text[0])
                self.assertIsNone(canvas.cursor)
                self.assertIsNone(pile.get_cursor_coords((20, 5)))
                self.assertEqual("x", pile.keypress((20, 5), "x"))
                self.assertEqual("hidden", hidden.edit_text)
                self.assertEqual(0, pile.focus_position)
                self.assertIsNone(pile.keypress((20, 5), "down"))
                self.assertEqual(1, pile.focus_position)

    def test_default_focus_skips_hidden_rows(self) -> None:
        """A row of height or weight 0 gets the initial focus only when no other row is selectable."""
        for item in (
            (0, urwid.Filler(urwid.Edit())),
            (urwid.GIVEN, 0, urwid.Filler(urwid.Edit())),
            (urwid.WEIGHT, 0, urwid.Filler(urwid.Edit())),
        ):
            with self.subTest(item=item[0], other_selectable=True):
                pile = urwid.Pile([item, (urwid.PACK, urwid.Edit())])
                self.assertEqual(1, pile.focus_position)
            with self.subTest(item=item[0], other_selectable=False):
                pile = urwid.Pile([(urwid.PACK, urwid.Text("text")), item, (*item[:-1], urwid.Filler(urwid.Edit()))])
                self.assertEqual(1, pile.focus_position)

    def test_visible_focus_still_receives_keys(self) -> None:
        visible = urwid.Edit("", "visible")
        pile = urwid.Pile([(0, urwid.Filler(urwid.Edit())), (urwid.PACK, visible)], focus_item=1)
        self.assertIsNone(pile.keypress((20, 5), "x"))
        self.assertEqual("visiblex", visible.edit_text)
        self.assertEqual((8, 0), pile.get_cursor_coords((20, 5)))

    def test_hidden_focus_tab_navigation(self) -> None:
        """Up, down, Tab and Shift+Tab leave a hidden focus row and skip hidden rows, ``h`` in the layout."""
        for hidden in (
            lambda: (urwid.GIVEN, 0, urwid.Filler(urwid.Edit())),
            lambda: (urwid.WEIGHT, 0, urwid.Filler(urwid.Edit())),
            lambda: (urwid.PACK, ZeroRowsText("")),
        ):
            for layout, key, start, expected in (
                ("hvh", "tab", 0, 1),
                ("hvh", "shift tab", 2, 1),
                ("hvh", "down", 0, 1),
                ("hvh", "up", 2, 1),
                ("vhv", "tab", 0, 2),
                ("vhv", "shift tab", 2, 0),
                ("vhv", "down", 0, 2),
                ("vhv", "up", 2, 0),
            ):
                with self.subTest(hidden=hidden()[0], layout=layout, key=key):
                    pile = urwid.Pile(
                        [hidden() if kind == "h" else (urwid.PACK, urwid.Edit()) for kind in layout],
                        focus_item=start,
                        select_navigation=True,
                    )
                    self.assertIsNone(pile.keypress((20, 5), key))
                    self.assertEqual(expected, pile.focus_position)

    def test_select_row_hidden_by_last_layout(self) -> None:
        """The focus moves skip a row only while the last layout gave it no rows, focused or not."""

        class TallWhenFocused(SelectableText):
            """Selectable text that packs to 1 row when focused and 0 otherwise."""

            def pack(self, size=(), focus=False):
                return (3, 1 if focus else 0)

            def rows(self, size, focus=False):
                return 1 if focus else 0

        with self.subTest("0 rows only while unfocused"):
            pile = urwid.Pile([(urwid.PACK, urwid.Edit()), (urwid.PACK, TallWhenFocused("")), urwid.SolidFill()])
            self.assertIsNone(pile.keypress((20, 5), "down"))
            self.assertEqual(1, pile.focus_position)

        with self.subTest("box pile packs a pack row with no rows method"):

            class PacksToZero(urwid.Widget):
                """Selectable box widget that packs to 0 rows and has no ``rows`` method."""

                _sizing = frozenset((urwid.BOX,))
                _selectable = True

                def pack(self, size=(), focus=False):
                    return (size[0] if size else 0, 0)

            pile = urwid.Pile([(urwid.PACK, urwid.Edit()), (urwid.PACK, PacksToZero()), (urwid.PACK, urwid.Edit())])
            with self.assertWarns(urwid.widget.PileWarning):
                self.assertIsNone(pile.keypress((20, 5), "down"))
            self.assertEqual(2, pile.focus_position)

        with self.subTest("fixed pile hides weight 0"):
            pile = urwid.Pile(
                [
                    (urwid.PACK, SelectableText("a")),
                    (urwid.WEIGHT, 0, SelectableText("b")),
                    (urwid.PACK, SelectableText("c")),
                ]
            )
            self.assertIsNone(pile.keypress((), "down"))
            self.assertEqual(2, pile.focus_position)

        for key in ("down", "tab"):
            with self.subTest("contents changed by the focus row", key=key):
                pile = urwid.Pile(
                    [
                        (
                            urwid.PACK,
                            ParentMutatingText("a", lambda: pile.contents.append((urwid.Edit(), pile.options()))),
                        ),
                        (urwid.WEIGHT, 0, urwid.Filler(urwid.Edit())),
                        (urwid.PACK, urwid.Edit()),
                    ],
                    select_navigation=True,
                )
                pile.render((20, 6), focus=True)
                self.assertIsNone(pile.keypress((20, 6), key))
                self.assertEqual(2, pile.focus_position)

        for size in ((20,), ()):
            with self.subTest("weighted row 0 rows focused too", size=size):
                pile = urwid.Pile(
                    [
                        (urwid.PACK, SelectableText("a")),
                        (urwid.WEIGHT, 1, ZeroRowsText("b")),
                        (urwid.PACK, SelectableText("c")),
                    ]
                )
                self.assertIsNone(pile.keypress(size, "down"))
                self.assertEqual(2, pile.focus_position)

        with self.subTest("flow pile draws weight 0"):
            pile = urwid.Pile([(urwid.PACK, urwid.Edit()), (urwid.WEIGHT, 0, urwid.Edit()), (urwid.PACK, urwid.Edit())])
            self.assertIsNone(pile.keypress((20,), "down"))
            self.assertEqual(1, pile.focus_position)

        with self.subTest("focus_first_selectable"):
            pile = urwid.Pile([(urwid.WEIGHT, 0, urwid.Filler(urwid.Edit())), (urwid.PACK, urwid.Edit())])
            pile.focus_position = 0
            pile.get_rows_sizes((20, 5), focus=True)
            self.assertTrue(pile.focus_first_selectable())
            self.assertEqual(1, pile.focus_position)

        with self.subTest("contents changed after the layout"):
            pile = urwid.Pile([(urwid.WEIGHT, 0, urwid.Filler(urwid.Edit())), (urwid.PACK, urwid.Edit())])
            pile.get_rows_sizes((20, 5), focus=True)
            pile.contents.insert(0, (urwid.Edit(), pile.options(urwid.PACK)))
            self.assertTrue(pile.focus_first_selectable())
            self.assertEqual(0, pile.focus_position)

    def test_explicit_hidden_widget_focus_is_preserved(self) -> None:
        hidden = urwid.Filler(urwid.Edit())
        pile = urwid.Pile([(0, hidden), (urwid.PACK, urwid.Edit())], focus_item=hidden)
        self.assertIs(hidden, pile.focus)
        self.assertEqual("x", pile.keypress((20, 5), "x"))

    def test_hidden_after_resize_gets_no_keys(self) -> None:
        edit = urwid.Edit("", "value")
        pile = urwid.Pile([urwid.Filler(edit)])
        self.assertIsNone(pile.keypress((20, 1), "x"))
        self.assertEqual("x", pile.keypress((20, 0), "x"))
        self.assertEqual("valuex", edit.edit_text)
        self.assertIsNone(pile.get_cursor_coords((20, 0)))


class PileSizingTest(PileTestBase):
    def test_basic_sizing(self) -> None:
        box_only = urwid.SolidFill("#")
        flow_only = urwid.ProgressBar(None, None)
        fixed_only = urwid.BigText("0", urwid.Thin3x3Font())
        flow_fixed = urwid.Text("text")

        with self.subTest("BOX-only widget"):
            widget = urwid.Pile((box_only,))
            self.assertEqual(frozenset((urwid.BOX,)), widget.sizing())

            cols, rows = 2, 2

            self.assertEqual((cols, rows), widget.pack((cols, rows)))
            canvas = widget.render((cols, rows))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

        with self.subTest("GIVEN BOX -> BOX/FLOW"):
            widget = urwid.Pile(((2, box_only),))
            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), widget.sizing())

            cols, rows = 2, 5
            self.assertEqual((cols, rows), widget.pack((cols, rows)))
            canvas = widget.render((cols, rows))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

            cols, rows = 5, 2
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

        with self.subTest("FLOW-only"):
            widget = urwid.Pile((flow_only,))
            self.assertEqual(frozenset((urwid.FLOW,)), widget.sizing())

            cols, rows = 5, 1
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

        with self.subTest("FIXED -> FIXED"):
            widget = urwid.Pile(((urwid.PACK, fixed_only),))
            self.assertEqual(frozenset((urwid.FIXED,)), widget.sizing())

            cols, rows = 3, 3
            self.assertEqual((cols, rows), widget.pack(()))
            canvas = widget.render(())
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(
                [
                    "┌─┐",
                    "│ │",
                    "└─┘",
                ],
                [line.decode("utf-8") for line in canvas.text],
            )

        with self.subTest("FLOW/FIXED -> FLOW/FIXED"):
            widget = urwid.Pile(((urwid.PACK, flow_fixed),))
            self.assertEqual(frozenset((urwid.FLOW, urwid.FIXED)), widget.sizing())

            cols, rows = 4, 1
            self.assertEqual((cols, rows), widget.pack(()))
            canvas = widget.render(())
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(
                ["text"],
                [line.decode("utf-8") for line in widget.render(()).text],
            )

            cols, rows = 2, 2
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(
                [
                    "te",
                    "xt",
                ],
                [line.decode("utf-8") for line in canvas.text],
            )

        with self.subTest("FLOW + FLOW/FIXED -> FLOW/FIXED"):
            widget = urwid.Pile((flow_only, (urwid.PACK, flow_fixed)))
            self.assertEqual(frozenset((urwid.FLOW, urwid.FIXED)), widget.sizing())

            cols, rows = 4, 2
            self.assertEqual((cols, rows), widget.pack(()))
            canvas = widget.render(())
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(
                [
                    " 0 %",
                    "text",
                ],
                [line.decode("utf-8") for line in canvas.text],
            )

            cols, rows = 2, 3
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(
                [
                    "0 ",
                    "te",
                    "xt",
                ],
                [line.decode("utf-8") for line in canvas.text],
            )

        with self.subTest("FLOW + FIXED widgets -> FLOW/FIXED"):
            widget = urwid.Pile((flow_only, (urwid.PACK, fixed_only)))
            self.assertEqual(frozenset((urwid.FLOW, urwid.FIXED)), widget.sizing())

            cols, rows = 3, 4
            self.assertEqual((cols, rows), widget.pack(()))
            canvas = widget.render(())
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(
                [
                    "0 %",
                    "┌─┐",
                    "│ │",
                    "└─┘",
                ],
                [line.decode("utf-8") for line in canvas.text],
            )

            cols, rows = 10, 4
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(
                [
                    "    0 %   ",
                    "┌─┐",
                    "│ │",
                    "└─┘",
                ],
                [line.decode("utf-8") for line in canvas.text],
            )

        with self.subTest("GIVEN BOX + FIXED widgets -> BOX/FLOW/FIXED"):
            widget = urwid.Pile(((1, box_only), (urwid.PACK, fixed_only), (1, box_only)))
            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW, urwid.FIXED)), widget.sizing())

            cols, rows = 3, 5
            self.assertEqual((cols, rows), widget.pack(()))
            canvas = widget.render(())
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(
                [
                    "###",
                    "┌─┐",
                    "│ │",
                    "└─┘",
                    "###",
                ],
                [line.decode("utf-8") for line in canvas.text],
            )

            cols, rows = 5, 5
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(
                [
                    "#####",
                    "┌─┐",
                    "│ │",
                    "└─┘",
                    "#####",
                ],
                [line.decode("utf-8") for line in canvas.text],
            )

            cols, rows = 5, 6
            self.assertEqual((cols, rows), widget.pack((cols, rows)))
            canvas = widget.render((cols, rows))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(
                [
                    "#####",
                    "┌─┐",
                    "│ │",
                    "└─┘",
                    "#####",
                    "     ",
                ],
                [line.decode("utf-8") for line in canvas.text],
            )

    def test_pack_render_fixed(self) -> None:
        """Potential real world case"""
        widget = urwid.LineBox(
            urwid.Pile(
                (
                    urwid.Text("Modal window", align=urwid.CENTER),
                    urwid.Divider("─"),
                    urwid.Columns(
                        (urwid.Button(label, align=urwid.CENTER) for label in ("OK", "Cancel", "Help")),
                        dividechars=1,
                    ),
                )
            )
        )
        cols, rows = 34, 5
        self.assertEqual((cols, rows), widget.pack(()))
        canvas = widget.render(())
        self.assertEqual(cols, canvas.cols())
        self.assertEqual(rows, canvas.rows())
        self.assertEqual(
            [
                "┌────────────────────────────────┐",
                "│          Modal window          │",
                "│────────────────────────────────│",
                "│<   OK   > < Cancel > <  Help  >│",
                "└────────────────────────────────┘",
            ],
            [line.decode("utf-8") for line in canvas.text],
        )
        self.assertEqual("OK", widget.focus.focus.label)
        widget.keypress((), "right")
        self.assertEqual("Cancel", widget.focus.focus.label)

    def test_not_a_widget(self):
        with self.subTest("Box"), self.assertWarns(urwid.widget.PileWarning) as ctx:
            items = (NotAWidget("First", b"*"), NotAWidget("Second", b"^"))
            widget = urwid.Pile(items)

            self.assertEqual(("****", "^^^^"), widget.render((4, 2)).decoded_text)
            self.assertEqual(f"{items[0]!r} is not a Widget", str(ctx.warnings[0].message))
            self.assertEqual(f"{items[1]!r} is not a Widget", str(ctx.warnings[1].message))

        with self.subTest("Flow"), self.assertWarns(urwid.widget.PileWarning) as ctx:
            items = (NotAWidget("First", b"*"), NotAWidget("Second", b"^"))
            widget = urwid.Pile(items)

            self.assertEqual(("******", "^^^^^^"), widget.render((6,)).decoded_text)
            self.assertEqual(f"{items[0]!r} is not a Widget", str(ctx.warnings[0].message))
            self.assertEqual(f"{items[1]!r} is not a Widget", str(ctx.warnings[1].message))

    def test_implement_widget_interface(self):
        with (
            warnings.catch_warnings(record=True) as collected_w,
            self.subTest("Box"),
        ):
            items = (ImplementWidget("First", b"*"), ImplementWidget("Second", b"^"))
            widget = urwid.Pile(items)

            self.assertEqual(("****", "^^^^"), widget.render((4, 2)).decoded_text)

            pile_warnings = tuple(
                warning.message for warning in collected_w if warning.category == urwid.widget.PileWarning
            )
            self.assertTrue(len(pile_warnings) == 0, "No warnings expected")

        with (
            warnings.catch_warnings(record=True) as collected_w,
            self.subTest("Flow"),
        ):
            items = (ImplementWidget("First", b"*"), ImplementWidget("Second", b"^"))
            widget = urwid.Pile(items)

            self.assertEqual(("******", "^^^^^^"), widget.render((6,)).decoded_text)

            pile_warnings = tuple(
                warning.message for warning in collected_w if warning.category == urwid.widget.PileWarning
            )
            self.assertTrue(len(pile_warnings) == 0, "No warnings expected")
