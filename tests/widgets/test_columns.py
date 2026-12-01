from __future__ import annotations

import math
import typing
import unittest
import warnings

import urwid
import urwid.testing
from tests.util import SelectableText, assert_redraws_after_child_change

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Collection
    from typing import Literal


class NotAWidget:
    __slots__ = ("name", "symbol")

    def __init__(self, name: str, symbol: bytes) -> None:
        self.name = name
        self.symbol = symbol

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r}, symbol={self.symbol!r})"

    def selectable(self) -> bool:
        return False

    def rows(self, max_col_row: tuple[int], focus: bool = False) -> int:
        return 1

    def render(self, max_col_row: tuple[int, int] | tuple[int], focus: bool = False) -> urwid.Canvas:
        maxcol = max_col_row[0]
        line = self.symbol * maxcol
        if len(max_col_row) == 1:
            return urwid.TextCanvas((line,), maxcol=maxcol)
        return urwid.TextCanvas((line,) * max_col_row[1], maxcol=maxcol)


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


class ParentMutatingText(SelectableText):
    """Selectable text that runs *callback* before returning a key unhandled or accepting a cursor move."""

    def __init__(self, markup: str, callback: Callable[[], object]) -> None:
        """Run *callback* on every keypress and cursor move."""
        super().__init__(markup)
        self.callback = callback

    def keypress(self, size: tuple[int], key: str) -> str:
        """Run the callback, then return *key* unhandled."""
        self.callback()
        return super().keypress(size, key)

    def move_cursor_to_coords(self, _size: tuple[int], _col: int, _row: int) -> bool:
        """Run the callback, then accept the cursor move."""
        self.callback()
        return True


class ColumnsTest(unittest.TestCase):
    def test_basic_sizing(self) -> None:
        box_only = urwid.SolidFill("#")
        flow_only = urwid.ProgressBar(None, None)
        fixed_only = urwid.BigText("0", urwid.Thin3x3Font())
        flow_fixed = urwid.Text("text")

        with self.subTest("No sizing calculation possible"), self.assertWarns(urwid.widget.ColumnsWarning) as ctx:
            widget = urwid.Columns(((urwid.PACK, fixed_only), box_only), box_columns=(1,))
            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), widget.sizing())

        for description, kwargs in (
            ("BOX-only widget", {"widget_list": (box_only,)}),
            ('BOX-only widget with "get height from max"', {"widget_list": (box_only,), "box_columns": (0,)}),
            ("No FLOW - BOX only", {"widget_list": (box_only, urwid.SolidFill(" ")), "box_columns": (0, 1)}),
            ("GIVEN BOX only -> BOX only", {"widget_list": ((5, box_only),), "box_columns": (0,)}),
        ):
            with self.subTest(description):
                widget = urwid.Columns(**kwargs)
                self.assertEqual(frozenset((urwid.BOX,)), widget.sizing())

                cols, rows = 2, 2

                self.assertEqual((cols, rows), widget.pack((cols, rows)))
                canvas = widget.render((cols, rows))
                self.assertEqual(cols, canvas.cols())
                self.assertEqual(rows, canvas.rows())

        with self.subTest("FLOW-only"):
            widget = urwid.Columns((flow_only,))
            self.assertEqual(frozenset((urwid.FLOW,)), widget.sizing())
            cols, rows = 2, 1
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

        with self.subTest('BOX/FLOW by "box_columns": can be rendered as box only as fallback'):
            widget = urwid.Columns((flow_only, box_only), box_columns=(1,))
            self.assertEqual(frozenset((urwid.FLOW,)), widget.sizing())
            cols, rows = 2, 1
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

            self.assertEqual((cols, rows), widget.pack((cols, rows)))
            canvas = widget.render((cols, rows))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

        with self.subTest("FLOW/FIXED"):
            widget = urwid.Columns((flow_fixed,))
            self.assertEqual(frozenset((urwid.FLOW, urwid.FIXED)), widget.sizing())
            cols, rows = 4, 1
            self.assertEqual((cols, rows), widget.pack(()))
            canvas = widget.render(())
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

            cols, rows = 2, 2
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

        with self.subTest("FIXED only"):
            widget = urwid.Columns(((urwid.PACK, fixed_only),))
            self.assertEqual(frozenset((urwid.FLOW, urwid.FIXED)), widget.sizing())
            cols, rows = 3, 3
            self.assertEqual((cols, rows), widget.pack(()))
            canvas = widget.render(())
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

        with self.subTest("FIXED only use FLOW methods - drop & replace by solid"):
            widget = urwid.Columns(((urwid.PACK, fixed_only),))
            self.assertEqual(frozenset((urwid.FLOW, urwid.FIXED)), widget.sizing())
            cols, rows = 2, 1
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual("  ", str(canvas))

        with self.subTest("FIXED only use FLOW methods - add empty space"):
            widget = urwid.Columns(((urwid.PACK, fixed_only),))
            self.assertEqual(frozenset((urwid.FLOW, urwid.FIXED)), widget.sizing())
            cols, rows = 5, 3
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(
                (
                    "┌─┐  ",
                    "│ │  ",
                    "└─┘  ",
                ),
                canvas.decoded_text,
            )

        with self.subTest("GIVEN BOX + FLOW/FIXED, but other widgets do not support box"):
            widget = urwid.Columns((flow_fixed, (3, box_only)), box_columns=(1,))
            self.assertEqual(frozenset((urwid.FLOW, urwid.FIXED)), widget.sizing())
            cols, rows = 7, 1
            self.assertEqual((cols, rows), widget.pack(()))
            canvas = widget.render(())
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())

            cols, rows = 4, 4
            self.assertEqual((cols, rows), widget.pack((cols,)))
            canvas = widget.render((cols,))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual([b"t###", b"e###", b"x###", b"t###"], canvas.text)

            cols, rows = 2, 2
            self.assertEqual((cols, rows), widget.pack((cols, rows)))
            canvas = widget.render((cols, rows))
            self.assertEqual(cols, canvas.cols())
            self.assertEqual(rows, canvas.rows())
            self.assertEqual([b"te", b"xt"], canvas.text)

        with (
            self.subTest("Wrong sizing -> fallback to historic hardcoded"),
            self.assertWarns(urwid.widget.ColumnsWarning) as ctx,
        ):
            widget = urwid.Columns(((urwid.PACK, box_only),))
            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), widget.sizing())
            self.assertEqual(
                f"Sizing combination of widget {box_only} (position=0) not supported: PACK box=False",
                str(ctx.warnings[0].message),
            )

        with (
            self.subTest("Wrong sizing -> fallback to historic hardcoded 2"),
            self.assertWarns(urwid.widget.ColumnsWarning) as ctx,
        ):
            widget = urwid.Columns(((urwid.WEIGHT, 1, fixed_only),))
            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), widget.sizing())
            self.assertEqual(
                f"Sizing combination of widget {fixed_only} (position=0) not supported: WEIGHT box=False",
                str(ctx.warnings[0].message),
            )

        with (
            self.subTest('BOX not added to "box_columns" but widget handled as FLOW'),
            self.assertWarns(urwid.widget.ColumnsWarning) as ctx,
        ):
            self.maxDiff = None
            contents = (
                (urwid.WEIGHT, 1, urwid.SolidFill()),
                (urwid.FIXED, 10, urwid.Button("OK", align=urwid.CENTER)),
                (urwid.WEIGHT, 1, urwid.SolidFill()),
                (urwid.FIXED, 10, urwid.Button("Cancel", align=urwid.CENTER)),
                (urwid.WEIGHT, 1, urwid.SolidFill()),
            )
            widget = urwid.Columns(contents)

            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), widget.sizing())

            self.assertEqual(
                "Columns widget contents flags not allow to determine supported render kind:\n"
                "BOX WEIGHT, FIXED|FLOW GIVEN\n"
                "Using fallback hardcoded BOX|FLOW sizing kind.",
                str(ctx.warnings[0].message),
            )

            cols, rows = 30, 1
            self.assertEqual((cols, rows), widget.pack((cols,)))

            canvas = widget.render((cols,))
            self.assertEqual(rows, canvas.rows())
            self.assertEqual(cols, canvas.cols())
            self.assertEqual([b"   <   OK   >    < Cancel >   "], canvas.text)
            self.assertEqual(
                "Widgets in columns [0, 2, 4] "
                f"({[elem[-1] for elem in contents[:6:2]]}) "
                f'are BOX widgets not marked "box_columns" '
                f"while FLOW render is requested (size=(30,))",
                str(ctx.warnings[2].message),
            )

            self.assertEqual("OK", widget.focus.label)
            self.assertIsNone(widget.keypress((cols,), "right"))
            self.assertEqual(
                "Widgets in columns [0, 2, 4] "
                f"({[elem[-1] for elem in contents[:6:2]]}) "
                f'are BOX widgets not marked "box_columns" '
                f"while FLOW render is requested (size=(30,))",
                str(ctx.warnings[3].message),
            )
            self.assertEqual("Cancel", widget.focus.label)

    def test_pack_render_fixed(self) -> None:
        """Cover weighted FIXED/FLOW widgets pack.

        One of the popular use-cases: rows of buttons/radiobuttons/checkboxes in pop-up windows.
        """
        widget = urwid.Columns(
            (urwid.Button(label, align=urwid.CENTER) for label in ("OK", "Cancel", "Help")),
            dividechars=1,
        )
        self.assertEqual((32, 1), widget.pack(()))
        self.assertEqual([b"<   OK   > < Cancel > <  Help  >"], widget.render(()).text)

    def test_render_fixed_consistency(self) -> None:
        """Widgets supporting FIXED should be rendered with PACK side the same way as not FIXED."""
        widget = urwid.Columns(((urwid.PACK, urwid.Text("Prefix:")), (urwid.PACK, urwid.Button("Btn"))), dividechars=1)

        cols, _ = widget.pack(())

        self.assertEqual(((7, 7), (1, 1), ((), ())), widget.get_column_sizes(()))
        self.assertEqual(((7, 7), (1, 1), ((7,), (7,))), widget.get_column_sizes((cols,)))

        self.assertEqual(("Prefix: < Btn >",), widget.render(()).decoded_text)
        self.assertEqual(("Prefix: < Btn >",), widget.render((cols,)).decoded_text)

    def test_render_pack_item_not_fit(self):
        items = urwid.Text("123"), urwid.Text("456")
        widget = urwid.Columns((urwid.PACK, item) for item in items)
        # Make width < widget fixed pack
        width = items[0].pack(())[0] - 1
        height = items[0].rows((width,))
        self.assertEqual((width, height), widget.pack((width,)))

        canvas = widget.render((width,))
        # Rendered should be not empty
        self.assertEqual(items[0].render((width,)).decoded_text, canvas.decoded_text)
        self.assertEqual(width, canvas.cols())

    def test_pack_render_broken_sizing(self) -> None:
        use_sizing = frozenset((urwid.BOX,))

        class BrokenSizing(urwid.Text):
            def sizing(self) -> frozenset[urwid.Sizing]:
                return use_sizing

        with self.assertWarns(urwid.widget.ColumnsWarning) as ctx:
            element = BrokenSizing("Test")
            widget = urwid.Columns(((urwid.PACK, element),))
            self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), widget.sizing())
            self.assertEqual(
                f"Sizing combination of widget {element} (position=0) not supported: PACK box=False",
                str(ctx.warnings[0].message),
            )

        with self.assertWarns(urwid.widget.ColumnsWarning) as ctx:
            canvas = widget.render((10,))
            self.assertEqual([b"Test      "], canvas.text)
            self.assertEqual(
                f"Unusual widget {element} sizing for {urwid.PACK} (box=False). "
                f"Assuming wrong sizing and using FLOW for width calculation",
                str(ctx.warnings[0].message),
            )

    def test_pack_render_skip_widget(self):
        widget = urwid.Columns(((0, urwid.Text("Ignore\nme")), (urwid.Text("Count"))))
        cols, rows = 5, 1
        self.assertEqual((cols, rows), widget.pack(()))
        self.assertEqual((cols, rows), widget.pack((cols,)))
        self.assertEqual("Count", str(widget.render(())))
        self.assertEqual("Count", str(widget.render((cols,))))

    def test_pack_flow_with_fixed_item(self):
        widget = urwid.Columns(
            (
                (urwid.PACK, urwid.BigText("3", urwid.Thin3x3Font())),
                (urwid.Text("Multi\nline\ntext\n???")),
            ),
            dividechars=1,
        )
        with self.subTest("Skip"):
            self.assertEqual(3, widget.rows((3,)))
            self.assertEqual((3, 3), widget.pack((3,)))
            self.assertEqual(
                (
                    "┌─┐",
                    " ─┤",
                    "└─┘",
                ),
                widget.render((3,)).decoded_text,
            )
        with self.subTest("Fit all"):
            self.assertEqual(4, widget.rows((9,)))
            self.assertEqual((9, 4), widget.pack((9,)))
            self.assertEqual(
                (
                    "┌─┐ Multi",
                    " ─┤ line ",
                    "└─┘ text ",
                    "    ???  ",
                ),
                widget.render((9,)).decoded_text,
            )
        with self.subTest("Use SolidCanvas instead"):
            self.assertEqual(1, widget.rows((2,)))
            self.assertEqual((2, 1), widget.pack((2,)))
            self.assertEqual(("  ",), widget.render((2,)).decoded_text)

    def test_pack_render_empty_widget(self):
        widget = urwid.Columns(())
        self.assertEqual(frozenset((urwid.FLOW, urwid.BOX)), widget.sizing())
        cols, rows = 10, 1
        self.assertEqual((cols, rows), widget.pack((cols,)))
        canvas = widget.render((cols,))
        self.assertEqual(rows, canvas.rows())
        self.assertEqual(("          ",), canvas.decoded_text)

    def test_not_a_widget(self):
        with self.subTest("Box"), self.assertWarns(urwid.widget.ColumnsWarning) as ctx:
            items = (NotAWidget("First", b"*"), NotAWidget("Second", b"^"))
            widget = urwid.Columns(items)

            self.assertEqual(("**^^", "**^^"), widget.render((4, 2)).decoded_text)
            self.assertEqual(f"{items[0]!r} is not a Widget", str(ctx.warnings[0].message))
            self.assertEqual(f"{items[1]!r} is not a Widget", str(ctx.warnings[1].message))

        with self.subTest("Flow"), self.assertWarns(urwid.widget.ColumnsWarning) as ctx:
            items = (NotAWidget("First", b"*"), NotAWidget("Second", b"^"))
            widget = urwid.Columns(items)

            self.assertEqual(("***^^^",), widget.render((6,)).decoded_text)
            self.assertEqual(f"{items[0]!r} is not a Widget", str(ctx.warnings[0].message))
            self.assertEqual(f"{items[1]!r} is not a Widget", str(ctx.warnings[1].message))

    def test_implement_widget_interface(self):
        with (
            warnings.catch_warnings(record=True) as collected_w,
            self.subTest("Box"),
        ):
            items = (ImplementWidget("First", b"*"), ImplementWidget("Second", b"^"))
            widget = urwid.Columns(items)

            self.assertEqual(("**^^", "**^^"), widget.render((4, 2)).decoded_text)

            columns_warnings = tuple(
                warning.message for warning in collected_w if warning.category == urwid.widget.ColumnsWarning
            )
            self.assertTrue(len(columns_warnings) == 0, "No warnings expected")

        with (
            warnings.catch_warnings(record=True) as collected_w,
            self.subTest("Flow"),
        ):
            items = (ImplementWidget("First", b"*"), ImplementWidget("Second", b"^"))
            widget = urwid.Columns(items)

            self.assertEqual(("***^^^",), widget.render((6,)).decoded_text)

            columns_warnings = tuple(
                warning.message for warning in collected_w if warning.category == urwid.widget.ColumnsWarning
            )
            self.assertTrue(len(columns_warnings) == 0, "No warnings expected")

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

    def test_pack_fixed_pack_item_not_fixed(self) -> None:
        widget = urwid.Columns([(urwid.PACK, urwid.Text("x")), (urwid.PACK, urwid.ProgressBar(None, None))])
        with self.assertRaises(urwid.ColumnsError):
            widget.pack(())

    def test_options_given_amount_not_int(self) -> None:
        with self.assertRaises(urwid.ColumnsError):
            urwid.Columns.options(urwid.GIVEN, 1.5)

    def test_box_widget_not_bool_rejected(self) -> None:
        """A box_widget flag that is not a bool is rejected by options(), as the contents reject it."""
        for width_type in (urwid.PACK, urwid.GIVEN, urwid.WEIGHT):
            amount = None if width_type == urwid.PACK else 1
            with self.subTest(width_type=width_type):
                with self.assertRaises(urwid.ColumnsError):
                    urwid.Columns.options(width_type, amount, 1)
                columns = urwid.Columns([])
                with self.assertRaises(urwid.ColumnsError):
                    columns.contents.append((urwid.Text("a"), (width_type, amount, 1)))

    def test_pack_not_enough_info(self):
        """Test special case for not official fixed pack and render support."""
        widget = urwid.Columns(
            (
                (urwid.WEIGHT, 16, urwid.SolidFill(urwid.SolidFill.Symbols.LITE_SHADE)),
                (10, urwid.Button("First")),
                urwid.SolidFill(urwid.SolidFill.Symbols.LITE_SHADE),
                (10, urwid.Button("Second")),
                (urwid.WEIGHT, 16, urwid.SolidFill(urwid.SolidFill.Symbols.LITE_SHADE)),
            ),
            box_columns=(0, 2, 4),
        )
        cols, rows = 53, 1
        self.assertEqual(frozenset((urwid.FLOW,)), widget.sizing())
        self.assertEqual((cols, rows), widget.pack(()))
        self.assertEqual(
            ("░░░░░░░░░░░░░░░░< First  >░< Second >░░░░░░░░░░░░░░░░",),
            widget.render(()).decoded_text,
        )

    def test_no_height(self):
        widget = urwid.Columns(
            (
                (urwid.WEIGHT, 16, urwid.SolidFill(urwid.SolidFill.Symbols.LITE_SHADE)),
                urwid.SolidFill(urwid.SolidFill.Symbols.LITE_SHADE),
                (urwid.WEIGHT, 16, urwid.SolidFill(urwid.SolidFill.Symbols.LITE_SHADE)),
            ),
            box_columns=(0, 1, 2),
        )
        self.assertEqual(frozenset((urwid.BOX,)), widget.sizing())
        with self.assertRaises(urwid.widget.ColumnsError):
            widget.pack(())

    def assert_column_widths(
        self,
        expected: Collection[int],
        widget: urwid.Columns,
        size: tuple[int, int] | tuple[int] | tuple[()],
        description: str,
    ) -> None:
        column_widths, _, _ = widget.get_column_sizes(size)
        self.assertEqual(expected, column_widths, f"{description} expected {expected}, got {column_widths}")

    def test_widths(self):
        x = urwid.Text("")  # sample "column"

        self.assert_column_widths((20,), urwid.Columns([x]), (20,), "simple 1")
        self.assert_column_widths((10, 10), urwid.Columns([x, x]), (20,), "simple 2")

        self.assert_column_widths((10, 9), urwid.Columns([x, x], 1), (20,), "simple 2+1")

        self.assert_column_widths((6, 6, 6), urwid.Columns([x, x, x], 1), (20,), "simple 3+1")
        self.assert_column_widths((5, 6, 5), urwid.Columns([x, x, x], 2), (20,), "simple 3+2")
        self.assert_column_widths((6, 6, 5), urwid.Columns([x, x, x], 2), (21,), "simple 3+2")

        simple_4 = urwid.Columns([x, x, x, x], 1)
        for expected, cols, description in (
            ((6, 5, 6, 5), 25, "simple 4+1"),
            ((1, 1, 1, 1), 7, "squish 4+1"),
            ((1, 2, 1), 6, "squish 4+1"),
            ((2, 1), 4, "squish 4+1"),
        ):
            with self.subTest(description):
                self.assert_column_widths(expected, simple_4, (cols,), description)

        fixed = urwid.Columns([("fixed", 4, x), ("fixed", 6, x), ("fixed", 2, x)], 1)
        for expected, size, description in (
            ((4, 6, 2), (), "FIXED"),
            ((4, 6, 2), (25,), "fixed 3"),
            ((4, 6), (13,), "fixed 3 cut"),
            ((4,), (10,), "fixed 3 cut2"),
        ):
            with self.subTest(description):
                self.assert_column_widths(expected, fixed, size, description)

        mixed = urwid.Columns([("weight", 2, x), ("fixed", 5, x), x, ("weight", 3, x)], 1)
        for expected, cols, description in (
            ((2, 5, 1, 3), 14, "mixed 4"),
            ((1, 5, 1, 2), 12, "mixed 4 a"),
            ((2, 5, 1), 10, "mixed 4 b"),
            ((4, 5, 2, 6), 20, "mixed 4 c"),
        ):
            with self.subTest(description):
                self.assert_column_widths(expected, mixed, (cols,), description)

    def test_widths_focus_end(self):
        x = urwid.Text("")  # sample "column"
        self.assert_column_widths(
            (10, 10),
            urwid.Columns([x, x], focus_column=1),
            (20,),
            "end simple 2",
        )
        self.assert_column_widths(
            (10, 9),
            urwid.Columns([x, x], 1, 1),
            (20,),
            "end simple 2+1",
        )
        self.assert_column_widths(
            (6, 6, 6),
            urwid.Columns([x, x, x], 1, 2),
            (20,),
            "end simple 3+1",
        )
        self.assert_column_widths(
            (5, 6, 5),
            urwid.Columns([x, x, x], 2, 2),
            (20,),
            "end simple 3+2",
        )
        self.assert_column_widths(
            (6, 6, 5),
            urwid.Columns([x, x, x], 2, 2),
            (21,),
            "end simple 3+2",
        )

        simple_4 = urwid.Columns([x, x, x, x], 1, 3)
        for expected, cols, description in (
            ((6, 5, 6, 5), 25, "end simple 4+1"),
            ((1, 1, 1, 1), 7, "end squish 4+1"),
            ((0, 1, 2, 1), 6, "end squish 4+1"),
            ((0, 0, 2, 1), 4, "end squish 4+1"),
        ):
            with self.subTest(description):
                self.assert_column_widths(expected, simple_4, (cols,), description)

        fixed = urwid.Columns([("fixed", 4, x), ("fixed", 6, x), ("fixed", 2, x)], 1, 2)
        for expected, size, description in (
            ((4, 6, 2), (), "FIXED"),
            ((4, 6, 2), (25,), "end fixed 3"),
            ((0, 6, 2), (13,), "end fixed 3 cut"),
            ((0, 0, 2), (8,), "end fixed 3 cut2"),
        ):
            with self.subTest(description):
                self.assert_column_widths(expected, fixed, size, description)

        mixed = urwid.Columns([("weight", 2, x), ("fixed", 5, x), x, ("weight", 3, x)], 1, 3)
        for expected, cols, description in (
            ((2, 5, 1, 3), 14, "end mixed 4"),
            ((1, 5, 1, 2), 12, "end mixed 4 a"),
            ((0, 5, 1, 2), 10, "end mixed 4 b"),
            ((4, 5, 2, 6), 20, "end mixed 4 c"),
        ):
            with self.subTest(description):
                self.assert_column_widths(expected, mixed, (cols,), description)

    def check_move_cursor(
        self,
        expected: bool,
        widget: urwid.Columns,
        size: tuple[int, int] | tuple[int] | tuple[()],
        col: int | Literal["left", "right"],
        row: int,
        focus_position: int,
        pref_col: int | Literal["left", "right"] | None,
        description: str,
    ) -> None:
        moved = widget.move_cursor_to_coords(size, col, row)
        self.assertEqual(expected, moved, f"{description} expected {expected!r}, got {moved!r}")
        self.assertEqual(
            focus_position,
            widget.focus_position,
            f"{description} expected focus_position {focus_position!r}, got {widget.focus_position!r}",
        )
        w_pref_col = widget.get_pref_col(size)
        self.assertEqual(
            pref_col,
            w_pref_col,
            f"{description} expected pref_col {pref_col!r}, got {w_pref_col!r}",
        )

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
