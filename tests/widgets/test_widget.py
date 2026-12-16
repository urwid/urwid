from __future__ import annotations

import copyreg
import gc
import pickle
import sys
import typing
import unittest
import warnings
import weakref

import urwid


class WidgetWrapTest(unittest.TestCase):
    def test_delegates_sizing_pack_and_render(self) -> None:
        wrapped = urwid.WidgetWrap(urwid.Text("hello"))

        self.assertEqual(frozenset((urwid.FLOW, urwid.FIXED)), wrapped.sizing())
        self.assertFalse(wrapped.selectable())
        self.assertEqual((5, 1), wrapped.pack(()))
        self.assertEqual([b"hello"], wrapped.render(()).text)

    def test_replace_wrapped_widget(self) -> None:
        wrap = urwid.WidgetWrap(urwid.Button("edit me"))
        self.assertTrue(wrap.selectable())
        self.assertEqual("left", wrap.keypress((12,), "left"))

        wrap._w = urwid.Text("gone")
        self.assertFalse(wrap.selectable())
        self.assertEqual([b"gone"], wrap.render(()).text)


class _SelectableBox(urwid.WidgetWrap[urwid.Text]):
    """A selectable widget without a cursor."""

    def selectable(self) -> bool:
        return True

    def keypress(self, size: tuple[int], key: str) -> str | None:
        return key


class _SelectableText(urwid.Text):
    """A selectable Text subclass, which keeps the ignore_focus of Text."""

    def selectable(self) -> bool:
        return True

    def keypress(self, size: tuple[int], key: str) -> str | None:
        return key


class _ButtonWithAPopUp(urwid.PopUpLauncher[urwid.Button]):
    """A button that opens a pop-up with a button in it."""

    def __init__(self) -> None:
        super().__init__(urwid.Button("open"))

    def create_pop_up(self) -> urwid.Filler[urwid.Button]:
        return urwid.Filler(urwid.Button("in pop-up"))

    def get_pop_up_parameters(self) -> dict[str, int]:
        return {"left": 2, "top": 1, "overlay_width": 14, "overlay_height": 1}


def _list_box(widgets: list[urwid.Widget], focus_position: int) -> urwid.ListBox:
    """Return a ListBox of *widgets* with the focus at *focus_position*."""
    list_box = urwid.ListBox(urwid.SimpleFocusListWalker(widgets))
    list_box.focus_position = focus_position
    return list_box


def _pop_up(*, opened: bool) -> urwid.PopUpTarget:
    """Return a pop-up target around a launcher, with its pop-up open when *opened*."""
    launcher = _ButtonWithAPopUp()
    if opened:
        launcher.open_pop_up()
    return urwid.PopUpTarget(urwid.Filler(launcher, valign="top"))


def _filler_of_pile(widgets: list[urwid.Widget], focus_position: int) -> urwid.Filler:
    """Return a top-aligned Filler around a Pile of *widgets* with the focus at *focus_position*."""
    pile = urwid.Pile(widgets)
    pile.focus_position = focus_position
    return urwid.Filler(pile, valign="top")


class FocusAreaTest(unittest.TestCase):
    """The focus area of canvases rendered by widgets."""

    def test_the_canvas_records_the_area_of_the_focused_widget(self) -> None:
        """The area is that of the innermost selectable widget rendered in focus, in the coordinates of the view."""
        multi_line_edit = urwid.Edit("", "1\n2\n3\n4\n5", multiline=True, edit_pos=0)
        cases: tuple[
            tuple[
                str,
                typing.Callable[[], urwid.Widget],
                tuple[int, ...],
                bool,
                tuple[int, ...] | None,
            ],
            ...,
        ] = (
            ("Button: its label", lambda: urwid.Button("ok"), (10,), True, (2, 0, 6, 1)),
            ("Pile", lambda: urwid.Pile([urwid.Text("title"), urwid.Button("ok")]), (10,), True, (2, 1, 6, 1)),
            ("Columns", lambda: urwid.Columns([urwid.Text("x"), urwid.Button("ok")]), (20,), True, (12, 0, 6, 1)),
            ("LineBox", lambda: urwid.LineBox(urwid.Edit()), (10,), True, (1, 1, 8, 1)),
            ("Padding", lambda: urwid.Padding(urwid.Edit(), left=3), (10,), True, (3, 0, 7, 1)),
            ("Filler", lambda: urwid.Filler(urwid.Edit(), valign="middle"), (10, 5), True, (0, 2, 10, 1)),
            (
                "ListBox, selectable focus row",
                lambda: _list_box([urwid.Button(str(i)) for i in range(10)], 7),
                (10, 4),
                True,
                (2, 1, 6, 1),
            ),
            (
                "ListBox, unselectable focus row: the ListBox",
                lambda: _list_box([urwid.Text(str(i)) for i in range(10)], 7),
                (10, 4),
                True,
                (0, 0, 10, 4),
            ),
            (
                "Pile, unselectable focus row: the Pile",
                lambda: _filler_of_pile([urwid.Text("title"), urwid.Button("ok")], 0),
                (10, 3),
                True,
                (0, 0, 10, 2),
            ),
            (
                "Overlay",
                lambda: urwid.Overlay(urwid.Edit(), urwid.SolidFill("."), "center", 6, "middle", None),
                (10, 5),
                True,
                (2, 2, 6, 1),
            ),
            ("pop-up closed: the launcher", lambda: _pop_up(opened=False), (20, 5), True, (2, 0, 16, 1)),
            ("pop-up open: the pop-up", lambda: _pop_up(opened=True), (20, 5), True, (4, 1, 10, 1)),
            (
                "trim shifts the area",
                lambda: _filler_of_pile([urwid.Edit(str(i)) for i in range(5)], 4),
                (10, 2),
                True,
                (0, 1, 10, 1),
            ),
            (
                "trim cuts the area",
                lambda: urwid.Pile(
                    [urwid.BoxAdapter(urwid.Filler(multi_line_edit, valign="top"), 2), urwid.Text("below")]
                ),
                (10,),
                True,
                (0, 0, 10, 2),
            ),
            (
                "trim removes the area",
                lambda: _filler_of_pile([urwid.Text("a"), urwid.Text("b"), _SelectableBox(urwid.Text("box"))], 2),
                (10, 2),
                True,
                None,
            ),
            (
                "Text(selectable=True), which ignores the focus",
                lambda: _filler_of_pile([urwid.Text("title"), urwid.Text("row", selectable=True)], 1),
                (10, 3),
                True,
                (0, 1, 10, 1),
            ),
            (
                "ListBox of selectable Text rows",
                lambda: _list_box([_SelectableText(str(i)) for i in range(9)], 3),
                (10, 4),
                True,
                (0, 3, 10, 1),
            ),
            ("no focus", lambda: urwid.Pile([urwid.Button("ok")]), (10,), False, None),
            ("unselectable content", lambda: urwid.Pile([urwid.Text("a"), urwid.Text("b")]), (10,), True, None),
            (
                "selectable widget without a cursor",
                lambda: urwid.Pile([urwid.Text("title"), _SelectableBox(urwid.Text("box"))]),
                (10,),
                True,
                (0, 1, 10, 1),
            ),
        )
        for description, make, size, focus, expected in cases:
            with self.subTest(description):
                canv = make().render(size, focus=focus)
                self.assertEqual(expected, canv.focus_area)


class WidgetPickleTest(unittest.TestCase):
    def test_every_protocol_round_trips(self) -> None:
        """A widget pickled with any protocol loads as an equal widget."""
        for protocol in range(pickle.HIGHEST_PROTOCOL + 1):
            with self.subTest(protocol=protocol):
                text = urwid.Text("a", align="right")
                result = pickle.loads(pickle.dumps(text, protocol=protocol))
                self.assertIs(urwid.Text, type(result))
                self.assertEqual(("a", "right"), (result.text, result.align))

    def test_state_without_an_added_attribute(self) -> None:
        """A widget whose state predates an attribute with a default reads the default and lays out as before."""
        for widget, name, default in (
            (
                urwid.Overlay(urwid.Text("a"), urwid.SolidFill("#"), "center", 4, "middle", "pack"),
                "shrink_to_fit",
                False,
            ),
            (urwid.Filler(urwid.Text("a")), "shrink_to_fit", False),
            (urwid.ListBox([urwid.Text("a")]), "flow", False),
            (urwid.Frame(urwid.ListBox([urwid.Text("a")])), "flow", False),
            (urwid.Frame(urwid.ListBox([urwid.Text("a")])), "min_body_rows", 0),
            (urwid.Frame(urwid.ListBox([urwid.Text("a")])), "trim_first", "header"),
        ):
            with self.subTest(type(widget).__name__):
                state = dict(vars(widget))
                del state[name]
                restored = copyreg.__newobj__(type(widget))
                vars(restored).update(state)
                self.assertEqual(default, getattr(restored, name))
                self.assertEqual(widget.render((6, 3)).text, restored.render((6, 3)).text)


class WidgetSizingErrorTest(unittest.TestCase):
    """A size of an unsupported sizing mode raises an error that names the widget."""

    def test_unsupported_size_names_widget_and_hint(self) -> None:
        """The error names the widget, the size and how to give it that size."""
        cases = (
            ("box size to flow widget", urwid.Text("x"), (20, 10), ValueError, "BOX size (20, 10)", "Filler"),
            ("flow size to box widget", urwid.SolidFill("x"), (20,), ValueError, "FLOW size (20,)", "BoxAdapter"),
            ("box size to BoxAdapter", urwid.BoxAdapter(urwid.SolidFill("x"), 2), (20, 2), ValueError, "BOX", "Filler"),
        )
        for label, widget, size, cause_type, size_text, hint in cases:
            with self.subTest(label), self.assertRaises(urwid.WidgetSizingError) as ctx:
                widget.render(size)
            self.assertIs(widget, ctx.exception.widget)
            self.assertEqual(size, ctx.exception.size)
            self.assertIsInstance(ctx.exception, cause_type)
            self.assertIsInstance(ctx.exception.__cause__, cause_type)
            self.assertIn(size_text, str(ctx.exception))
            self.assertIn(hint, str(ctx.exception))

    def test_notes_list_parents_innermost_first(self) -> None:
        """The notes list the widgets around the failed one, once each."""
        text = urwid.Text("x")
        frame = urwid.Frame(urwid.AttrMap(urwid.Padding(text, left=1), "a"), header=urwid.Text("h"))

        with self.assertRaises(urwid.WidgetSizingError) as ctx:
            frame.render((30, 10))

        self.assertIs(text, ctx.exception.widget)
        self.assertEqual(
            [
                "  inside Padding with size (30, 9)",
                "  inside AttrMap with size (30, 9)",
                "  inside Frame with size (30, 10)",
            ],
            ctx.exception.__notes__,
        )

    def test_rows_of_box_widget_names_the_child(self) -> None:
        """A container that asks a box widget for its rows names that widget."""
        fill = urwid.SolidFill("x")
        pile = urwid.Pile([fill])

        with self.assertWarns(urwid.widget.PileWarning), self.assertRaises(urwid.WidgetSizingError) as ctx:
            pile.rows((20,))

        self.assertIs(fill, ctx.exception.widget)
        self.assertIsNone(ctx.exception.size)
        self.assertIsInstance(ctx.exception, AttributeError)
        self.assertIn("has no rows() method", str(ctx.exception))
        self.assertEqual(["  inside Pile with size (20,)"], ctx.exception.__notes__)

    def test_error_of_supported_size_is_not_converted(self) -> None:
        """An error from a size the widget supports passes through unchanged."""

        class BrokenText(urwid.Text):
            """Text whose render always fails."""

            def render(self, size: tuple[int] | tuple[()], focus: bool = False) -> urwid.Canvas:
                raise ValueError("broken")

        with self.assertRaises(ValueError) as ctx:
            BrokenText("x").render((20,))

        self.assertNotIsInstance(ctx.exception, urwid.WidgetSizingError)


class BoxOnlyWidget(urwid.Widget):
    """A custom box widget whose sizing methods unpack a BOX size."""

    _sizing = frozenset((urwid.BOX,))
    _selectable = True

    def render(self, size: tuple[int, int], focus: bool = False) -> urwid.Canvas:
        """Render a blank box."""
        maxcol, maxrow = size
        return urwid.SolidCanvas(" ", maxcol, maxrow)

    def rows(self, size: tuple[int, int], focus: bool = False) -> int:
        """Return the rows of the box."""
        _maxcol, maxrow = size
        return maxrow

    def pack(self, size: tuple[int, int], focus: bool = False) -> tuple[int, int]:
        """Return the box size."""
        maxcol, maxrow = size
        return maxcol, maxrow

    def keypress(self, size: tuple[int, int], key: str) -> str | None:
        """Leave every key unhandled."""
        _maxcol, _maxrow = size
        return key

    def mouse_event(
        self,
        size: tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Leave every mouse event unhandled."""
        _maxcol, _maxrow = size
        return False


class CustomWidgetSizingErrorTest(unittest.TestCase):
    """Every sizing method a custom widget defines raises a sizing error for a wrong size."""

    def test_methods_of_custom_widget(self) -> None:
        """Each method names the custom widget and the FLOW size it got."""
        widget = BoxOnlyWidget()
        calls = {
            "render": lambda: widget.render((20,)),
            "rows": lambda: widget.rows((20,)),
            "pack": lambda: widget.pack((20,)),
            "keypress": lambda: widget.keypress((20,), "x"),
            "mouse_event": lambda: widget.mouse_event((20,), "mouse press", 1, 0, 0, True),
        }
        for name, call in calls.items():
            with self.subTest(name), self.assertRaises(urwid.WidgetSizingError) as ctx:
                call()
            self.assertIs(widget, ctx.exception.widget)
            self.assertEqual((20,), ctx.exception.size)
            self.assertIsInstance(ctx.exception, ValueError)
            self.assertIn("FLOW size (20,)", str(ctx.exception))

    def test_keypress_inside_container_is_noted(self) -> None:
        """A wrong size passed down by keypress() lists the container in the notes."""
        widget = BoxOnlyWidget()

        with self.assertRaises(urwid.WidgetSizingError) as ctx:
            urwid.Padding(widget, left=1).keypress((20,), "x")

        self.assertIs(widget, ctx.exception.widget)
        self.assertEqual(["  inside Padding with size (20,)"], ctx.exception.__notes__)

    def test_supported_size_is_unchanged(self) -> None:
        """A BOX size reaches the methods and their results come back unchanged."""
        widget = BoxOnlyWidget()

        self.assertEqual((20, 3), widget.pack((20, 3)))
        self.assertEqual("x", widget.keypress((20, 3), "x"))
        self.assertFalse(widget.mouse_event((20, 3), "mouse press", 1, 0, 0, True))

    def test_pickle_drops_the_widget(self) -> None:
        """A pickled error keeps the message, size, notes and AttributeError fields, without the widget."""
        cases = {
            "unpacked size": lambda: urwid.Padding(BoxOnlyWidget(), left=1).keypress((20,), "x"),
            "missing rows": lambda: urwid.Pile([urwid.SolidFill("x")]).rows((20,)),
        }
        for label, call in cases.items():
            with self.subTest(label), warnings.catch_warnings(), self.assertRaises(urwid.WidgetSizingError) as ctx:
                warnings.simplefilter("ignore", urwid.widget.PileWarning)
                call()
            result = pickle.loads(pickle.dumps(ctx.exception))
            self.assertIs(type(ctx.exception), type(result))
            self.assertEqual(str(ctx.exception), str(result))
            self.assertEqual(ctx.exception.size, result.size)
            self.assertEqual(ctx.exception.__notes__, result.__notes__)
            self.assertIsNone(result.widget)
            self.assertEqual(getattr(ctx.exception, "name", None), getattr(result, "name", None))

    def test_missing_rows_keeps_attribute_error_fields(self) -> None:
        """The converted AttributeError keeps the name and object of the missing attribute."""
        fill = urwid.SolidFill("x")

        with self.assertWarns(urwid.widget.PileWarning), self.assertRaises(AttributeError) as ctx:
            urwid.Pile([fill]).rows((20,))

        self.assertEqual("rows", ctx.exception.name)
        self.assertIs(fill, ctx.exception.obj)

    def test_flow_sizing_without_rows(self) -> None:
        """A widget that claims FLOW sizing but has no rows() is told to define it."""

        class NoRows(urwid.Widget):
            """A widget with the default sizing and no rows()."""

            def render(self, size: tuple[int, ...], focus: bool = False) -> urwid.Canvas:
                """Render nothing; the test never renders it."""
                raise NotImplementedError

        with self.assertRaises(urwid.WidgetSizingError) as ctx:
            urwid.Pile([NoRows()]).rows((20,))

        self.assertIn("has FLOW sizing but no rows() method", str(ctx.exception))

    def test_other_errors_pass_through(self) -> None:
        """Errors that a wrong size did not cause, and a failing sizing(), leave the original error."""

        class Broken(BoxOnlyWidget):
            """A box widget whose keypress fails with errors of its own."""

            def keypress(self, size: tuple[int, int], key: str) -> str | None:
                """Raise the error named by the key."""
                errors = {"index": IndexError("own"), "attribute": AttributeError("own")}
                raise errors[key]

        class BrokenSizing(BoxOnlyWidget):
            """A box widget whose sizing() fails."""

            def sizing(self) -> frozenset[urwid.Sizing]:
                """Fail."""
                raise RuntimeError("sizing")

        for key, error_type in (("index", IndexError), ("attribute", AttributeError)):
            with self.subTest(key), self.assertRaises(error_type) as ctx:
                Broken().keypress((20, 3), key)
            self.assertNotIsInstance(ctx.exception, urwid.WidgetSizingError)

        with self.subTest("sizing fails"), self.assertRaises(ValueError) as ctx:
            BrokenSizing().keypress((20,), "x")
        self.assertNotIsInstance(ctx.exception, urwid.WidgetSizingError)

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting freeing the widget")
    def test_error_does_not_keep_widget_alive(self) -> None:
        """The widget is freed by reference counting once the error is dropped."""

        class FlowParent(urwid.Widget):
            """A flow widget that asks its child for rows; unlike Pile, it holds no reference cycle of its own."""

            _sizing = frozenset((urwid.FLOW,))

            def __init__(self, child: urwid.Widget) -> None:
                super().__init__()
                self.child = child

            def rows(self, size: tuple[int], focus: bool = False) -> int:
                """Return the rows of the child."""
                return self.child.rows(size, focus)  # type: ignore[attr-defined]

            def render(self, size: tuple[int], focus: bool = False) -> urwid.Canvas:
                """Render nothing; the test never renders it."""
                raise NotImplementedError

        cases = {
            "unpacked size": (lambda widget: widget.render((20,)), BoxOnlyWidget),
            "missing rows": (lambda widget: FlowParent(widget).rows((20,)), urwid.SolidFill),
        }
        for label, (call, widget_type) in cases.items():
            with self.subTest(label):
                widget = widget_type()
                ref = weakref.ref(widget)
                caught = False
                gc.disable()
                try:
                    # Not assertRaises: it clears the traceback frames, which would hide a reference cycle through them.
                    try:
                        call(widget)
                    except urwid.WidgetSizingError:
                        caught = True
                    del widget
                    self.assertIsNone(ref())
                finally:
                    gc.enable()
                self.assertTrue(caught)


if __name__ == "__main__":
    unittest.main()
