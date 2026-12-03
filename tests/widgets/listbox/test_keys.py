from __future__ import annotations

import typing
import unittest
from unittest import mock

import urwid
import urwid.testing
from tests.util import FocusHeightWidget, SelectableText
from tests.widgets.listbox.util import V1ProtocolWalker

if typing.TYPE_CHECKING:
    from collections.abc import Callable

    from urwid.widget import AbstractFlowWidget


class NoMouseEventWidget:
    """A minimal flow widget that does not implement Widget's mouse_event API."""

    _sizing = frozenset([urwid.Sizing.FLOW])

    def __init__(self, text="x"):
        self._text = text

    def selectable(self):
        return False

    def rows(self, size, focus=False):
        return 1

    def render(self, size, focus=False):
        return urwid.Text(self._text).render(size, focus)


class PageDownAboveTopTest(unittest.TestCase):
    def test_page_down_does_not_raise(self):
        # Two-row rows so the four-item list does not fit the viewport at once.
        lb = urwid.ListBox(
            urwid.SimpleListWalker(
                [
                    urwid.Text("a0\nb0"),
                    SelectableText("a1\nb1"),
                    urwid.Text("a2\nb2"),
                    urwid.Text("a3\nb3"),
                ]
            )
        )
        size = (7, 4)
        lb.set_focus(0)
        lb.render(size, focus=True)
        lb.keypress(size, "page down")  # used to raise ListBoxError
        self.assertEqual(lb.focus_position, 3)
        canvas = lb.render(size, focus=True)
        self.assertEqual([b"a2     ", b"b2     ", b"a3     ", b"b3     "], canvas.text)
        # a second page down at the bottom is a no-op, not a crash
        lb.keypress(size, "page down")
        self.assertEqual(lb.focus_position, 3)


class ListBoxMirroredKeysTest(unittest.TestCase):
    """Up and page up act on a body as down and page down act on the same body upside down."""

    def test_reaches_widget_that_grows_in_focus(self) -> None:
        """A widget 0 rows high out of focus is reached when it scrolls in from outside the view."""
        size = (10, 3)
        # (key, the lines of the text between the start and the target, start position, target position)
        for key, gap, start, target in (
            ("down", "a\nb\nc\nd\ne", 0, 2),
            ("up", "a\nb\nc\nd\ne", 3, 1),
            ("page down", "a\nb\nc", 0, 2),
            ("page up", "a\nb\nc", 3, 1),
        ):
            with self.subTest(key=key):
                body = [
                    urwid.Button("x"),
                    urwid.Text(gap),
                    FocusHeightWidget(unfocused_rows=0, focused_rows=1),
                    urwid.Text("end"),
                ]
                if start:
                    body.reverse()
                lb = urwid.ListBox(urwid.SimpleFocusListWalker(body))
                lb.focus_position = start
                visited = []
                for _ in range(len(body) * 3):
                    lb.render(size, focus=True)
                    if lb.keypress(size, key) is not None:
                        break
                    visited.append(lb.focus_position)
                self.assertIn(target, visited)

    def test_cursor_fallback_passes_over_zero_height_widget(self) -> None:
        """A cursor that keeps the focus from scrolling moves the focus past a 0-height widget, not onto it."""
        size = (8, 1)
        for key, body, start, inset, expected in (
            (
                "up",
                [SelectableText("3a"), urwid.Pile([]), FocusHeightWidget(focused_rows=4, cursor_row=2)],
                2,
                -2,
                0,
            ),
            (
                "down",
                [FocusHeightWidget(focused_rows=4, cursor_row=1), urwid.Pile([]), SelectableText("3a")],
                0,
                -1,
                2,
            ),
        ):
            with self.subTest(key=key):
                lb = urwid.ListBox(urwid.SimpleFocusListWalker(body))
                lb.change_focus(size, start, inset)
                lb.render(size, focus=True)
                self.assertIsNone(lb.keypress(size, key))
                self.assertEqual(expected, lb.focus_position)
                self.assertEqual([b"3a      "], lb.render(size, focus=True).text)

    def test_cursor_fallback_stops_at_focus_on_wrapping_body(self) -> None:
        """A wrapping body that leads back to the focus past 0-height widgets leaves the view where it is."""
        size = (10, 6)
        for key, cursor_row, shift in (("up", 6, -1), ("down", 3, -4)):
            with self.subTest(key=key):
                body = [
                    FocusHeightWidget(unfocused_rows=10, focused_rows=10, cursor_row=cursor_row),
                    FocusHeightWidget(unfocused_rows=2, focused_rows=0),
                ]
                lb = urwid.ListBox(urwid.SimpleFocusListWalker(body, wrap_around=True))
                lb.render(size, focus=True)
                lb.shift_focus(size, shift)
                before = lb.get_focus_offset_inset(size)
                self.assertIsNone(lb.keypress(size, key))
                self.assertEqual(0, lb.focus_position)
                self.assertEqual(before, lb.get_focus_offset_inset(size))

    def test_page_up_keeps_focus_offset_in_view(self) -> None:
        """Page up onto a widget below the new view stores the row it is drawn on, as page down does above it."""
        size = (8, 6)
        lb = urwid.ListBox(
            urwid.SimpleFocusListWalker(
                [
                    SelectableText("0a\n0b\n0c\n0d"),
                    urwid.Text("1a\n1b\n1c"),
                    urwid.Text("2a\n2b\n2c"),
                    SelectableText("3a"),
                    urwid.Text("4a\n4b"),
                ]
            )
        )
        lb.change_focus(size, 4, 0)
        lb.render(size, focus=True)
        lb.keypress(size, "page up")
        self.assertEqual(3, lb.focus_position)
        self.assertEqual((5, 0), lb.get_focus_offset_inset(size))
        self.assertEqual(5, lb.calculate_visible(size, focus=True).middle.offset)


class ListBoxEdgeModeTest(unittest.TestCase):
    """``edge`` decides whether Up at the first row and Down at the last row leave the list."""

    def test_keys_at_ends(self):
        """With "return" the Pile moves the focus out of the list; with "stop" it stays on the end row."""
        cases = (
            ("return", "up", 0, 0),
            ("return", "down", 2, 2),
            ("stop", "up", 0, 1),
            ("stop", "down", 2, 1),
        )
        for edge, key, row, pile_focus in cases:
            with self.subTest(edge=edge, key=key):
                walker = urwid.SimpleFocusListWalker([SelectableText(c) for c in "abc"])
                walker.set_focus(row)
                lbox = urwid.ListBox(walker, edge=edge)
                pile = urwid.Pile([urwid.Edit(), (3, lbox), urwid.Edit()])
                pile.focus_position = 1
                self.assertIsNone(pile.keypress((10,), key))
                self.assertEqual(pile_focus, pile.focus_position)
                self.assertEqual(row, lbox.focus_position)

    def test_keys_inside_list_move_focus(self):
        """With "stop" Up and Down still move the focus between rows."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([SelectableText(c) for c in "abc"]), edge="stop")
        self.assertIsNone(lbox.keypress((10, 3), "down"))
        self.assertEqual(1, lbox.focus_position)
        self.assertIsNone(lbox.keypress((10, 3), "up"))
        self.assertEqual(0, lbox.focus_position)

    def test_empty_returns_key(self):
        """An empty list box returns Up and Down also with "stop"."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([]), edge="stop")
        for key in ("up", "down"):
            with self.subTest(key=key):
                self.assertEqual(key, lbox.keypress((10, 3), key))

    def test_setter(self):
        """The mode can be changed after creation, and an unknown value is refused."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([SelectableText("a")]))
        self.assertEqual("return", lbox.edge)
        self.assertEqual("up", lbox.keypress((10, 3), "up"))
        lbox.edge = "stop"
        self.assertIsNone(lbox.keypress((10, 3), "up"))
        with self.assertRaises(ValueError):
            lbox.edge = "wrap"  # type: ignore[assignment]
        self.assertEqual("stop", lbox.edge)
        with self.assertRaises(ValueError):
            urwid.ListBox([], edge="wrap")  # type: ignore[arg-type]


class ListBoxHomeEndModeTest(unittest.TestCase):
    """``home_end`` and ``scroll_to_selectable()`` focus the first or last selectable widget, with what is beyond it."""

    size = (6, 4)

    @staticmethod
    def _body() -> list[urwid.Widget]:
        """Return a heading, a divider, rows "b0" to "b7" and a footer; positions 0, 1 and 10 are not selectable."""
        return [
            urwid.Text("head"),
            urwid.Divider("-"),
            *(SelectableText(f"b{i}") for i in range(8)),
            urwid.Text("foot"),
        ]

    def _rows(self, lbox: urwid.ListBox) -> list[str]:
        """Return the rows of `lbox` rendered in focus at the test size, without trailing spaces."""
        return [line.decode().rstrip() for line in lbox.render(self.size, focus=True).text]

    def test_keys(self) -> None:
        """Home and End reach the end widgets with "any" and the end selectable widgets with "selectable"."""
        cases = (
            ("any", "home", 0, ["head", "------", "b0", "b1"]),
            ("any", "end", 10, ["b5", "b6", "b7", "foot"]),
            ("selectable", "home", 2, ["head", "------", "b0", "b1"]),
            ("selectable", "end", 9, ["b5", "b6", "b7", "foot"]),
        )
        for walker_cls in (urwid.SimpleFocusListWalker, urwid.SimpleFocusDequeWalker, V1ProtocolWalker):
            for home_end, key, position, rows in cases:
                if walker_cls is V1ProtocolWalker and home_end == "any":
                    continue  # scroll_to_top() needs positions(), see test_keypress_max_left_no_positions
                with self.subTest(walker=walker_cls.__name__, home_end=home_end, key=key):
                    lbox = urwid.ListBox(walker_cls(self._body()), home_end=home_end)
                    lbox.focus_position = 5
                    self._rows(lbox)
                    self.assertIsNone(lbox.keypress(self.size, key))
                    self.assertEqual(position, lbox.focus_position)
                    self.assertEqual(rows, self._rows(lbox))

    def test_placement(self) -> None:
        """The widgets beyond the new focus fill only the rows the view has left next to it."""
        tall = urwid.Text("\n".join("abcde"))
        cases = (
            ("heading taller than the room", [tall, SelectableText("x")], "top", 1, ["d", "e", "x"]),
            ("footer taller than the room", [SelectableText("x"), tall], "bottom", 0, ["x", "a", "b"]),
            (
                "focus taller than the view",
                [urwid.Text("h"), SelectableText("\n".join("pqrs"))],
                "top",
                1,
                ["p", "q", "r"],
            ),
            (
                "focus taller than the view",
                [SelectableText("\n".join("pqrs")), urwid.Text("f")],
                "bottom",
                0,
                ["q", "r", "s"],
            ),
            ("nothing beyond", [SelectableText("x"), urwid.Text("t")], "top", 0, ["x", "t", ""]),
        )
        for label, body, end, position, rows in cases:
            with self.subTest(label, end=end):
                lbox = urwid.ListBox(urwid.SimpleFocusListWalker(body))
                lbox.focus_position = len(body) - 1 if end == "top" else 0
                lbox.render((6, 3), focus=True)
                self.assertTrue(lbox.scroll_to_selectable((6, 3), end))
                self.assertEqual(position, lbox.focus_position)
                self.assertEqual(rows, [line.decode().rstrip() for line in lbox.render((6, 3), focus=True).text])

    def test_zero_rows_with_focus_aligned_to_bottom(self) -> None:
        """A view with no rows places a multi-row focus aligned to the bottom without raising."""
        cases = (
            ("pending bottom valign", "top", 1),
            ("bottom end", "bottom", 2),
        )
        for label, end, position in cases:
            with self.subTest(label):
                edit = urwid.Edit("", "1\n2\n3\n4", multiline=True)
                lbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text("t"), urwid.Button("a"), edit]))
                lbox.focus_position = 2
                lbox.set_focus_valign("bottom")
                self.assertTrue(lbox.scroll_to_selectable((10, 0), end))
                self.assertEqual(position, lbox.focus_position)

    def test_pending_focus_is_replaced(self) -> None:
        """A focus or an alignment set before the call does not replace the placement at the next render."""
        for label, prepare in (
            ("focus_position", lambda lbox: setattr(lbox, "focus_position", 9)),
            ("set_focus_valign", lambda lbox: lbox.set_focus_valign("top")),
        ):
            with self.subTest(label):
                lbox = urwid.ListBox(urwid.SimpleFocusListWalker(self._body()))
                lbox.focus_position = 6
                self._rows(lbox)
                prepare(lbox)
                self.assertTrue(lbox.scroll_to_selectable(self.size, "top"))
                self.assertEqual(["head", "------", "b0", "b1"], self._rows(lbox))
                self.assertEqual(2, lbox.focus_position)

    def test_wrap_around_walker(self) -> None:
        """A walker created with ``wrap_around`` is searched from its first or its last position."""
        for walker_cls in (urwid.SimpleFocusListWalker, urwid.SimpleFocusDequeWalker):
            with self.subTest(walker=walker_cls.__name__):
                lbox = urwid.ListBox(walker_cls(self._body(), wrap_around=True))
                lbox.focus_position = 5
                self._rows(lbox)
                self.assertTrue(lbox.scroll_to_selectable(self.size, "bottom"))
                self.assertEqual(9, lbox.focus_position)
                self.assertEqual(["b5", "b6", "b7", "foot"], self._rows(lbox))
                self.assertTrue(lbox.scroll_to_selectable(self.size, "top"))
                self.assertEqual(2, lbox.focus_position)
                self.assertEqual(["head", "------", "b0", "b1"], self._rows(lbox))

    def test_no_selectable_widget(self) -> None:
        """Without a selectable widget the method changes nothing, and the keys move to the end widgets."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text(str(i)) for i in range(8)]), home_end="selectable")
        lbox.focus_position = 3
        before = self._rows(lbox)
        self.assertFalse(lbox.scroll_to_selectable(self.size, "top"))
        self.assertFalse(lbox.scroll_to_selectable(self.size, "bottom"))
        self.assertEqual(3, lbox.focus_position)
        self.assertEqual(before, self._rows(lbox))
        self.assertIsNone(lbox.keypress(self.size, "end"))
        self.assertEqual(7, lbox.focus_position)
        self.assertIsNone(lbox.keypress(self.size, "home"))
        self.assertEqual(0, lbox.focus_position)
        empty = urwid.ListBox(urwid.SimpleFocusListWalker([]), home_end="selectable")
        self.assertFalse(empty.scroll_to_selectable(self.size, "top"))

    def test_invalid_values(self) -> None:
        """The mode can be changed after creation, and an unknown mode or end is refused."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker(self._body()))
        self.assertEqual("any", lbox.home_end)
        lbox.home_end = "selectable"
        self.assertEqual("selectable", lbox.home_end)
        with self.assertRaises(ValueError):
            lbox.home_end = "first"  # type: ignore[assignment]
        self.assertEqual("selectable", lbox.home_end)
        with self.assertRaises(ValueError):
            urwid.ListBox([], home_end="first")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            lbox.scroll_to_selectable(self.size, "middle")  # type: ignore[arg-type]


class ListBoxEdgeReachedTest(unittest.TestCase):
    """``"edge reached"`` is sent when a key or a wheel notch moves nothing at an end of the list."""

    SIZE = (5, 3)

    def make(
        self, *, edge: typing.Literal["return", "stop"] = "return", wheel: typing.Literal["focus", "view"] = "focus"
    ) -> tuple[urwid.ListBox, list[str]]:
        lbox = urwid.ListBox(
            urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(10)]),
            edge=edge,
            wheel=wheel,
        )
        ends: list[str] = []
        urwid.connect_signal(lbox, "edge reached", lambda _widget, end: ends.append(end))
        lbox.render(self.SIZE, focus=True)
        return lbox, ends

    def go_to(self, lbox: urwid.ListBox, ends: list[str], end: typing.Literal["top", "bottom"]) -> None:
        """Move the view to *end* with page keys, then forget the signals sent on the way."""
        key = "page up" if end == "top" else "page down"
        for _ in range(10):
            lbox.keypress(self.SIZE, key)
            lbox.render(self.SIZE, focus=True)
        ends.clear()

    def test_keys(self) -> None:
        """Up, down, page up and page down at an end send the end in both modes.

        The end is reached by page keys, or by setting the focus position from the other end,
        which leaves the stored offset of the view different from the drawn one.
        """
        for edge in ("return", "stop"):
            for key, end in (("up", "top"), ("down", "bottom"), ("page up", "top"), ("page down", "bottom")):
                for reached_by in ("keys", "focus_position"):
                    with self.subTest(edge=edge, key=key, reached_by=reached_by):
                        lbox, ends = self.make(edge=edge)
                        if reached_by == "keys":
                            self.go_to(lbox, ends, end)
                        else:
                            self.go_to(lbox, ends, "bottom" if end == "top" else "top")
                            lbox.focus_position = 0 if end == "top" else 9
                            lbox.render(self.SIZE, focus=True)
                        lbox.keypress(self.SIZE, key)
                        self.assertEqual([end], ends)

    def test_keys_that_move(self) -> None:
        """A key that moves the view sends nothing, including the page key that reaches the end."""
        lbox, ends = self.make()
        # Each page key moves the view two rows, the last one only one row.
        for key in ("down", "down", "page down", "page down", "page down", "up", "page up", "page up"):
            lbox.keypress(self.SIZE, key)
            lbox.render(self.SIZE, focus=True)
        self.assertEqual([], ends)

    def test_wheel(self) -> None:
        """A wheel notch at an end sends the end in both wheel modes, and a notch that moves nothing else sends none."""
        for wheel in ("focus", "view"):
            for button, start, end in ((4, 0, "top"), (5, 9, "bottom")):
                with self.subTest(wheel=wheel, button=button):
                    lbox, ends = self.make(wheel=wheel)
                    lbox.focus_position = start
                    lbox.render(self.SIZE, focus=True)
                    self.assertFalse(lbox.mouse_event(self.SIZE, "mouse press", button, 0, 0, focus=True))
                    self.assertEqual([end], ends)
            with self.subTest(wheel=wheel, notch="inside"):
                lbox, ends = self.make(wheel=wheel)
                lbox.focus_position = 5
                lbox.render(self.SIZE, focus=True)
                self.assertTrue(lbox.mouse_event(self.SIZE, "mouse press", 5, 0, 0, focus=True))
                self.assertEqual([], ends)

    def test_empty(self) -> None:
        """An empty list box sends no signal."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([]))
        ends: list[str] = []
        urwid.connect_signal(lbox, "edge reached", lambda _widget, end: ends.append(end))
        self.assertEqual("up", lbox.keypress(self.SIZE, "up"))
        self.assertEqual([], ends)


class ListBoxWheelModeTest(unittest.TestCase):
    """``wheel`` decides whether a wheel notch moves the focus or scrolls the view."""

    def test_wheel_notches(self) -> None:
        """Each notch scrolls one row in "view" mode and moves the focus one row in "focus" mode."""
        size = (5, 3)
        # Each notch: button, then the expected result, first visible row and focus position after it.
        cases: tuple[tuple[typing.Literal["focus", "view"], tuple[tuple[int, bool, int, int], ...]], ...] = (
            ("focus", ((5, True, 0, 2), (5, True, 1, 3))),
            # The focus stays while visible, then the first or last widget in view takes it.
            ("view", ((5, True, 1, 1), (5, True, 2, 2), (4, True, 1, 2), (4, True, 0, 2), (4, False, 0, 2))),
        )
        for wheel, notches in cases:
            with self.subTest(wheel=wheel):
                walker = urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(10)])
                lbox = urwid.ListBox(walker, wheel=wheel)
                lbox.focus_position = 1
                lbox.render(size, focus=True)
                for button, handled, top, focus_position in notches:
                    self.assertIs(handled, lbox.mouse_event(size, "mouse press", button, 0, 0, focus=True))
                    lbox.render(size, focus=True)
                    self.assertEqual((top, focus_position), (lbox.get_scrollpos(size), lbox.focus_position))

    def test_view_selectable(self) -> None:
        """A notch that scrolls the focus out of view hands it to the nearest selectable widget in the view."""
        size = (5, 3)
        # Items 0, 1, 5 and 9 are selectable, the others are not; each item takes one row.
        selectable = {0, 1, 5, 9}
        walker = urwid.SimpleFocusListWalker(
            [SelectableText(str(i)) if i in selectable else urwid.Text(str(i)) for i in range(10)]
        )
        lbox = urwid.ListBox(walker, wheel="view")
        lbox.render(size, focus=True)
        # Each notch: button, then the expected first visible row and focus position after it.
        # Rows 2-4 hold no selectable widget, so the widget at the edge takes the focus there.
        for button, top, focus_position in ((5, 1, 1), (5, 2, 2), (5, 3, 5), (4, 2, 4), (4, 1, 1)):
            self.assertTrue(lbox.mouse_event(size, "mouse press", button, 0, 0, focus=True))
            lbox.render(size, focus=True)
            self.assertEqual((top, focus_position), (lbox.get_scrollpos(size), lbox.focus_position))

    def test_view_selectable_with_cursor_out_of_view(self) -> None:
        """A selectable widget whose cursor would move the view leaves the focus to the widget at the edge.

        The preferred cursor column stays the one the notch found, not the one of the widget that was passed over.
        """
        size = (5, 3)
        # Item 2 has its cursor in column 0; item 5 is a three-row Edit with its cursor at the end of its last row.
        walker = urwid.SimpleFocusListWalker(
            [
                *map(urwid.Text, "01"),
                urwid.Edit("", "ab", edit_pos=0),
                *map(urwid.Text, "34"),
                urwid.Edit("", "5a\n5b\n5c", multiline=True),
                *map(urwid.Text, "6789"),
            ]
        )
        lbox = urwid.ListBox(walker, wheel="view")
        lbox.render(size, focus=True)
        lbox.change_focus(size, 2, 0)
        lbox.render(size, focus=True)
        self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
        lbox.render(size, focus=True)
        self.assertEqual((3, 3, 0), (lbox.get_scrollpos(size, focus=True), lbox.focus_position, lbox.pref_col))

    def test_view_moves_focus_once(self) -> None:
        """A notch moves the focus of the body at most once, whichever candidates it passes over."""
        size = (10, 3)
        # The Edit is the candidate twice, and its cursor on its last row keeps it out of a one-row scroll each time.
        edit = urwid.Edit("", "l1\nl2\nl3\nl4", multiline=True)
        walker = urwid.SimpleFocusListWalker([SelectableText("a"), edit, SelectableText("c")])
        moves: list[tuple[int | None, int | None]] = []
        walker.set_focus_moved_callback(lambda old, new: moves.append((old, new)))
        lbox = urwid.ListBox(walker, wheel="view")
        lbox.render(size, focus=True)
        self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
        self.assertEqual([(0, 1)], moves)

    def test_view_returns_wheel_at_the_end(self) -> None:
        """At the last row a further notch down is returned unhandled, so a parent can use it."""
        size = (5, 3)
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(5)]), wheel="view")
        lbox.render(size, focus=True)
        self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
        self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
        self.assertFalse(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
        self.assertEqual(2, lbox.get_scrollpos(size))

    def test_view_with_cursor(self) -> None:
        """A cursor that holds the view moves the focus instead; out of focus the cursor does not hold the view."""
        size = (10, 3)
        # Each Edit takes rows 0-3 of its own, with the cursor on its first row.
        for focus, expected in (
            (True, [(4, 1), (8, 2)]),
            (False, [(1, 0), (2, 0), (3, 0)]),
        ):
            with self.subTest(focus=focus):
                walker = urwid.SimpleFocusListWalker([urwid.Edit("", "a\nb\nc\nd", edit_pos=0) for _ in range(3)])
                lbox = urwid.ListBox(walker, wheel="view")
                lbox.render(size, focus=focus)
                for top, focus_position in expected:
                    self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=focus))
                    lbox.render(size, focus=focus)
                    self.assertEqual((top, focus_position), (lbox.get_scrollpos(size, focus), lbox.focus_position))

    def test_view_falls_back_like_focus(self) -> None:
        """When the view cannot land one row on, the notch does exactly what it does in "focus" mode."""

        def cursor_rows() -> list[AbstractFlowWidget]:
            return [urwid.Edit("", "a"), urwid.Edit("", "0\n1\n2\n3", multiline=True, edit_pos=0), urwid.Edit("", "c")]

        cases: tuple[tuple[str, Callable[[], list[AbstractFlowWidget]], tuple[int, int], int, int, int], ...] = (
            # name, body, size, focus position, its row in the view, button
            ("cursor on the next widget", cursor_rows, (5, 3), 2, 2, 4),
            ("no rows below the end", lambda: [*map(urwid.Text, "abc"), urwid.Pile([])], (5, 2), 1, 0, 5),
            ("no rows above the end", lambda: [urwid.Pile([]), *map(urwid.Text, "abc")], (5, 2), 2, 1, 4),
        )
        for name, body, size, position, row, button in cases:
            results = []
            wheels: tuple[typing.Literal["focus", "view"], ...] = ("focus", "view")
            for wheel in wheels:
                lbox = urwid.ListBox(urwid.SimpleFocusListWalker(body()), wheel=wheel)
                lbox.render(size, focus=True)
                lbox.change_focus(size, position, row)
                lbox.render(size, focus=True)
                handled = lbox.mouse_event(size, "mouse press", button, 0, 0, focus=True)
                lbox.render(size, focus=True)
                results.append((handled, lbox.get_scrollpos(size, focus=True), lbox.focus_position))
            with self.subTest(name):
                self.assertEqual(results[0], results[1])

    def test_view_measures_only_rows_near_the_view(self) -> None:
        """A notch in the middle of a long body visits only positions near the view, however long the body is."""
        size = (5, 3)
        walker = urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(10_000)])
        walker.set_focus(5_000)
        lbox = urwid.ListBox(walker, wheel="view")
        lbox.render(size, focus=True)
        with (
            mock.patch.object(walker, "get_next", wraps=walker.get_next) as get_next,
            mock.patch.object(walker, "get_prev", wraps=walker.get_prev) as get_prev,
        ):
            for button in (5, 5, 4):
                get_next.reset_mock()
                get_prev.reset_mock()
                self.assertTrue(lbox.mouse_event(size, "mouse press", button, 0, 0, focus=True))
                self.assertLess(get_next.call_count + get_prev.call_count, 50)

    def test_view_wrap_around(self) -> None:
        """A body without ends, which the scrolling protocol refuses, still scrolls one row per notch."""
        size = (5, 3)
        walker = urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(5)], wrap_around=True)
        lbox = urwid.ListBox(walker, wheel="view")
        lbox.render(size, focus=True)
        for first_row in ("1", "2", "3", "4", "0"):
            self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
            self.assertEqual(first_row, lbox.render(size, focus=True).decoded_text[0].strip())

    def test_view_through_scrollbar(self) -> None:
        """A notch over the scrollbar reaches the list box, which scrolls its view."""
        size = (6, 3)
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(10)]), wheel="view")
        widget = urwid.ScrollBar(lbox)
        widget.render(size, focus=True)
        self.assertTrue(widget.mouse_event(size, "mouse press", 5, 5, 0, focus=True))
        widget.render(size, focus=True)
        self.assertEqual((1, 1), (lbox.get_scrollpos(), lbox.focus_position))

    def test_setter(self) -> None:
        """The mode can be changed after creation, and an unknown value is refused."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([SelectableText("a")]))
        self.assertEqual("focus", lbox.wheel)
        lbox.wheel = "view"
        self.assertEqual("view", lbox.wheel)
        with self.assertRaises(ValueError):
            lbox.wheel = "page"  # type: ignore[assignment]
        self.assertEqual("view", lbox.wheel)


class ListBoxKeypressEdgeTest(unittest.TestCase):
    def test_keypress_empty_listbox(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertEqual("up", lbox.keypress((4, 5), "up"))

    def test_keypress_unhandled_key(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        self.assertEqual("x", lbox.keypress((4, 5), "x"))

    def test_keypress_page_up_middle_none(self):
        class FlakyEmptyWalker(urwid.ListWalker):
            def __init__(self, widget):
                self._widget = widget
                self._calls = 0

            def get_focus(self):
                self._calls += 1
                if self._calls <= 3:
                    return self._widget, 0
                return None, None

            def get_next(self, position):
                return None, None

            def get_prev(self, position):
                return None, None

            def set_focus(self, position):
                pass

        lbox = urwid.ListBox(FlakyEmptyWalker(urwid.Text("a")))
        self.assertEqual("page up", lbox.keypress((4, 5), "page up"))

    def test_keypress_page_down_middle_none(self):
        class FlakyEmptyWalker(urwid.ListWalker):
            def __init__(self, widget):
                self._widget = widget
                self._calls = 0

            def get_focus(self):
                self._calls += 1
                if self._calls <= 3:
                    return self._widget, 0
                return None, None

            def get_next(self, position):
                return None, None

            def get_prev(self, position):
                return None, None

            def set_focus(self, position):
                pass

        lbox = urwid.ListBox(FlakyEmptyWalker(urwid.Text("a")))
        self.assertEqual("page down", lbox.keypress((4, 5), "page down"))

    def test_page_up_all_visible_selectable_at_top(self):
        body = [SelectableText("a"), SelectableText("b"), SelectableText("c")]
        lbox = urwid.ListBox(urwid.SimpleListWalker(body))
        lbox.set_focus(2)
        lbox.keypress((4, 5), "page up")  # must not raise

    def test_page_down_all_visible_selectable_at_bottom(self):
        body = [SelectableText("a"), SelectableText("b"), SelectableText("c")]
        lbox = urwid.ListBox(urwid.SimpleListWalker(body))
        lbox.keypress((4, 5), "page down")  # must not raise

    def test_page_up_zero_row_selectable(self):
        zero = urwid.Pile([])
        zero.selectable = lambda: True
        body = [zero, urwid.Text("\n"), urwid.Text("\n"), SelectableText("\n\n")]
        lbox = urwid.ListBox(urwid.SimpleListWalker(body))
        lbox.set_focus(3)
        lbox.shift_focus((4, 10), 3)
        lbox.keypress((4, 5), "page up")  # must not raise

    def test_page_down_zero_row_selectable(self):
        zero = urwid.Pile([])
        zero.selectable = lambda: True
        body = [SelectableText("\n\n"), urwid.Text("\n"), urwid.Text("\n"), zero]
        lbox = urwid.ListBox(urwid.SimpleListWalker(body))
        lbox.shift_focus((4, 10), 0)
        lbox.keypress((4, 5), "page down")  # must not raise

    def test_keypress_home_end(self):
        """Home and End, and scroll_to_top() and scroll_to_bottom(), focus an end row although it is not selectable."""
        size = (4, 5)
        for how in ("key", "method"):
            with self.subTest(how=how):
                items = [urwid.Text(str(i)) for i in range(10)]
                lbox = urwid.ListBox(urwid.SimpleListWalker(items))
                lbox.set_focus(5)
                if how == "key":
                    lbox.keypress(size, "home")
                else:
                    lbox.scroll_to_top()
                self.assertEqual(0, lbox.focus_position)
                self.assertEqual(b"0   ", lbox.render(size).text[0])
                if how == "key":
                    lbox.keypress(size, "end")
                else:
                    lbox.scroll_to_bottom()
                self.assertEqual(9, lbox.focus_position)
                self.assertEqual(b"9   ", lbox.render(size).text[-1])

    def test_scroll_to_ends_empty_body(self):
        """scroll_to_top() and scroll_to_bottom() leave an empty body as it is."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([]))
        lbox.scroll_to_top()
        lbox.scroll_to_bottom()
        self.assertEqual([b"    "] * 5, lbox.render((4, 5)).text)

    def test_keypress_max_left_no_positions(self):
        lbox = urwid.ListBox(V1ProtocolWalker([urwid.Text(str(i)) for i in range(4)]))
        with self.assertRaises(TypeError):
            lbox.keypress((20, 5), "home")
        with self.assertRaises(TypeError):
            lbox.scroll_to_top()

    def test_keypress_max_right_no_positions(self):
        lbox = urwid.ListBox(V1ProtocolWalker([urwid.Text(str(i)) for i in range(4)]))
        with self.assertRaises(TypeError):
            lbox.keypress((20, 5), "end")
        with self.assertRaises(TypeError):
            lbox.scroll_to_bottom()

    def test_keypress_up_middle_none(self):
        class FlakyEmptyWalker(urwid.ListWalker):
            def __init__(self, widget):
                self._widget = widget
                self._calls = 0

            def get_focus(self):
                self._calls += 1
                if self._calls <= 3:
                    return self._widget, 0
                return None, None

            def get_next(self, position):
                return None, None

            def get_prev(self, position):
                return None, None

            def set_focus(self, position):
                pass

        lbox = urwid.ListBox(FlakyEmptyWalker(urwid.Text("a")))
        self.assertEqual("up", lbox.keypress((4, 5), "up"))

    def test_keypress_down_middle_none(self):
        class FlakyEmptyWalker(urwid.ListWalker):
            def __init__(self, widget):
                self._widget = widget
                self._calls = 0

            def get_focus(self):
                self._calls += 1
                if self._calls <= 3:
                    return self._widget, 0
                return None, None

            def get_next(self, position):
                return None, None

            def get_prev(self, position):
                return None, None

            def set_focus(self, position):
                pass

        lbox = urwid.ListBox(FlakyEmptyWalker(urwid.Text("a")))
        self.assertEqual("down", lbox.keypress((4, 5), "down"))


class ListBoxMouseEventTest(unittest.TestCase):
    def test_mouse_event_empty(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertFalse(lbox.mouse_event((4, 5), "mouse press", 1, 0, 0, True))

    def test_mouse_event_click_changes_focus(self):
        items = [SelectableText(str(i)) for i in range(5)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.mouse_event((4, 5), "mouse press", 1, 0, 2, True)
        self.assertEqual(2, lbox.focus_position)

    def test_mouse_event_no_row_match(self):
        items = [urwid.Text("a")]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        result = lbox.mouse_event((4, 5), "mouse press", 1, 0, 4, True)
        self.assertFalse(result)

    def test_mouse_event_widget_without_mouse_event(self):
        w = NoMouseEventWidget()
        lbox = urwid.ListBox(urwid.SimpleListWalker([w]))
        with self.assertWarns(DeprecationWarning):
            result = lbox.mouse_event((4, 5), "mouse press", 1, 0, 0, True)
        self.assertFalse(result)

    def test_mouse_event_scroll_up(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.set_focus(10)
        lbox.render((4, 5), focus=True)
        handled = lbox.mouse_event((4, 5), "mouse press", 4, 0, 0, True)
        self.assertTrue(handled)

    def test_mouse_event_scroll_down(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.render((4, 5), focus=True)
        handled = lbox.mouse_event((4, 5), "mouse press", 5, 0, 0, True)
        self.assertTrue(handled)

    def test_mouse_event_release_no_scroll(self):
        items = [urwid.Text(str(i)) for i in range(5)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        result = lbox.mouse_event((4, 5), "mouse release", 1, 0, 0, True)
        self.assertFalse(result)

    def test_mouse_event_widget_handles_click(self):
        cb = urwid.CheckBox("opt")
        lbox = urwid.ListBox(urwid.SimpleListWalker([cb]))
        handled = lbox.mouse_event((10, 5), "mouse press", 1, 2, 0, True)
        self.assertTrue(handled)
        self.assertTrue(cb.state)
