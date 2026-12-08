from __future__ import annotations

import typing
import unittest
import warnings
import weakref

import urwid
import urwid.testing
from tests.util import SelectableText, collect_and_count_alive


def _flow_body() -> list[urwid.Widget]:
    """Return widgets of different heights at width 5, the last two selectable."""
    return [urwid.Text("one two"), urwid.Divider(), urwid.CheckBox("x"), urwid.Edit("", "abc def")]


class DuckTypedWalker:
    """Minimal duck-typed ListWalker-like object (not a ListWalker subclass)."""

    def __init__(self, widgets):
        self._widgets = widgets
        self._focus = 0

    def get_focus(self):
        if not self._widgets:
            return None, None
        return self._widgets[self._focus], self._focus

    def get_next(self, position):
        pos = position + 1
        if pos >= len(self._widgets):
            return None, None
        return self._widgets[pos], pos

    def get_prev(self, position):
        pos = position - 1
        if pos < 0:
            return None, None
        return self._widgets[pos], pos

    def set_focus(self, position):
        self._focus = position


class ListBoxSetBodyTest(unittest.TestCase):
    def test_signal_connected(self):
        lb = urwid.ListBox([])
        lb.body = urwid.SimpleListWalker([])
        self.assertEqual(
            lb.body._urwid_signals["modified"][0][1],
            urwid.ListBox._invalidate,
            "outdated canvas cache reuse after ListWalker's contents modified",
        )


class ListBoxFlowSizeTest(unittest.TestCase):
    """A ListBox rendered at a flow size shows all its widgets; its sizing is BOX unless flow is set."""

    def test_sizing_stays_box(self) -> None:
        """Containers keep laying a ListBox out as a box widget."""
        self.assertEqual(frozenset((urwid.BOX,)), urwid.ListBox(_flow_body()).sizing())

    def test_sizing_follows_flow_and_the_body(self) -> None:
        """With flow set, FLOW is reported only over a body that reports its length and does not wrap around."""
        box_flow = frozenset((urwid.BOX, urwid.FLOW))
        box = frozenset((urwid.BOX,))
        for walker_class in (urwid.SimpleListWalker, urwid.SimpleFocusListWalker, urwid.SimpleFocusDequeWalker):
            with self.subTest(walker=walker_class.__name__):
                self.assertEqual(box_flow, urwid.ListBox(walker_class([urwid.Text("a")]), flow=True).sizing())

        wrapping = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")], wrap_around=True), flow=True)
        self.assertEqual(box, wrapping.sizing())
        wrapping.body.wrap_around = False
        self.assertEqual(box_flow, wrapping.sizing())
        replaced = urwid.ListBox([urwid.Text("a")], flow=True)
        replaced.body = urwid.SimpleListWalker([urwid.Text("a")], wrap_around=True)
        self.assertEqual(box, replaced.sizing())

        with self.assertWarns(DeprecationWarning):
            duck = urwid.ListBox(DuckTypedWalker([urwid.Text("a")]), flow=True)
        self.assertEqual(box, duck.sizing())
        duck.body = urwid.SimpleListWalker([urwid.Text("a")])
        self.assertEqual(box_flow, duck.sizing())
        sized = urwid.ListBox([urwid.Text("a")], flow=True)
        with self.assertWarns(DeprecationWarning):
            sized.body = DuckTypedWalker([urwid.Text("a")])
        self.assertEqual(box, sized.sizing())

    def test_flow_attribute(self) -> None:
        """Setting flow changes the sizing a parent Pile reports and redraws it at a flow size."""
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(f"item{i}") for i in range(3)]))
        pile = urwid.Pile([("weight", 1, lbox), ("pack", urwid.Text("end"))])
        self.assertEqual(["item0 ", "end   "], urwid.testing.render_text(pile, (6, 2)))
        self.assertNotIn(urwid.FLOW, pile.sizing())
        lbox.flow = True
        self.assertIn(urwid.FLOW, pile.sizing())
        self.assertEqual(["item0 ", "item1 ", "item2 ", "end   "], urwid.testing.render_text(pile, (6,)))
        self.assertIs(True, vars(lbox)["flow"])

    def test_in_flow_columns(self) -> None:
        """In a Columns rendered at a flow size, a ListBox with flow set takes the rows of its widgets."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text(f"item{i}") for i in range(4)]), flow=True)
        columns = urwid.Columns([lbox, urwid.Text("a\nb")])
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            self.assertEqual(
                ["item0 a     ", "item1 b     ", "item2       ", "item3       "],
                urwid.testing.render_text(columns, (12,)),
            )

    def test_check_flow_sizing(self) -> None:
        """A flow render has the rows that rows() reports, and the cursor that get_cursor_coords() reports.

        With flow set, every sizing mode renders the size it reports.
        """
        for widgets in ([], [urwid.Text("hello")], [urwid.Text("hello"), urwid.Edit("> ", "ab")]):
            with self.subTest(count=len(widgets)):
                urwid.testing.check_flow_sizing(urwid.ListBox(urwid.SimpleListWalker(widgets)))
                urwid.testing.check_sizing(urwid.ListBox(urwid.SimpleListWalker(widgets), flow=True), cols=10)

    def test_rows(self) -> None:
        """The rows are those of all widgets, whatever the focus position and the focus flag."""
        widgets = _flow_body()
        expected = sum(widget.rows((5,)) for widget in widgets)
        lbox = urwid.ListBox(urwid.SimpleListWalker(widgets))
        for position in range(len(widgets)):
            for focus in (False, True):
                with self.subTest(position=position, focus=focus):
                    lbox.focus_position = position
                    self.assertEqual(expected, lbox.rows((5,), focus))
        self.assertEqual(0, urwid.ListBox([]).rows((5,)))

    def test_rows_wrapping_body(self) -> None:
        """A body that wraps around has no flow rows."""
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")], wrap_around=True))
        with self.assertRaises(urwid.ListBoxError):
            lbox.rows((5,))

    def test_render_equals_box_render(self) -> None:
        """A flow render equals the box render at the flow rows."""
        for position in (0, 3):
            with self.subTest(position=position):
                lbox = urwid.ListBox(urwid.SimpleListWalker(_flow_body()))
                lbox.focus_position = position
                rows = lbox.rows((5,), True)
                flow_text = urwid.testing.render_text(lbox, (5,), focus=True)
                self.assertEqual(rows, len(flow_text))
                self.assertEqual(urwid.testing.render_text(lbox, (5, rows), focus=True), flow_text)

    def test_input_at_a_flow_size(self) -> None:
        """Keys, clicks and the cursor work at a flow size."""
        lbox = urwid.ListBox(urwid.SimpleListWalker(_flow_body()))
        lbox.render((10,), focus=True)
        self.assertEqual(2, lbox.focus_position)  # the first selectable widget

        self.assertEqual([], urwid.testing.press(lbox, (10,), "down"))
        self.assertEqual(3, lbox.focus_position)
        canvas = lbox.render((10,), focus=True)
        self.assertEqual(canvas.cursor, lbox.get_cursor_coords((10,)))

        checkbox = lbox.body[2]
        self.assertTrue(urwid.testing.click(lbox, (10,), 0, 2))
        self.assertEqual(2, lbox.focus_position)
        self.assertTrue(checkbox.state)

    def test_tree_list_box_keys_at_a_flow_size(self) -> None:
        """TreeListBox moves the focus to the parent at a flow size.

        With flow set, it reports FLOW only over a TreeWalker that reports its length,
        since a TreeWalker can generate children without end.
        """

        class Leaf(urwid.TreeNode):
            """Leaf node shown as a TreeWidget."""

            def load_widget(self) -> urwid.TreeWidget:
                return urwid.TreeWidget(self)

            def get_display_text(self) -> str:
                """Return the label of the node."""
                return "leaf"

        class Root(urwid.ParentNode):
            """Root node with one leaf."""

            def load_widget(self) -> urwid.TreeWidget:
                return urwid.TreeWidget(self)

            def get_display_text(self) -> str:
                """Return the label of the node."""
                return "root"

            def load_child_keys(self) -> list[int]:
                return [0]

            def load_child_node(self, key: int) -> Leaf:
                return Leaf(None, parent=self, key=key, depth=1)

        class SizedTreeWalker(urwid.TreeWalker):
            """TreeWalker that reports the length of a tree known to be finite."""

            def __len__(self) -> int:
                return 2

        root = Root(None)
        tree = urwid.TreeListBox(urwid.TreeWalker(root))
        self.assertEqual(len(urwid.testing.render_text(tree, (10,))), tree.rows((10,)))
        tree.focus_position = root.get_child_node(0)
        self.assertEqual([], urwid.testing.press(tree, (10,), "left"))
        self.assertIs(root, tree.focus_position)

        self.assertEqual(frozenset((urwid.BOX,)), urwid.TreeListBox(urwid.TreeWalker(root), flow=True).sizing())
        sized = urwid.TreeListBox(SizedTreeWalker(root), flow=True)
        self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), sized.sizing())
        urwid.testing.check_sizing(sized, cols=10)


class ListBoxConsumerApiTest(unittest.TestCase):
    def test_simple_list_walker_clear_and_append(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Text("old")])
        listbox = urwid.ListBox(walker)

        walker.clear()
        walker.append(urwid.AttrMap(urwid.Text("new"), None))

        self.assertEqual(1, len(listbox))
        self.assertEqual(0, listbox.focus_position)
        self.assertEqual("new", listbox.focus.original_widget.text)

    def test_set_focus_and_len(self) -> None:
        items = [urwid.Text(str(idx)) for idx in range(3)]
        listbox = urwid.ListBox(urwid.SimpleListWalker(items))

        listbox.set_focus(2)
        self.assertEqual(2, listbox.focus_position)
        self.assertIs(items[2], listbox.focus)
        self.assertEqual(3, len(listbox))
        self.assertEqual([items[2]], listbox.get_focus_widgets())

    def test_focus_position_setter_calls_overridden_set_focus(self) -> None:
        calls: list[int] = []

        class RecordingListBox(urwid.ListBox):
            def set_focus(self, position, coming_from=None):
                calls.append(position)
                super().set_focus(position, coming_from)

        listbox = RecordingListBox(urwid.SimpleFocusListWalker([urwid.Text(str(idx)) for idx in range(3)]))
        listbox.focus_position = 1
        listbox.keypress((10, 3), "end")
        self.assertEqual([1, 2], calls)
        self.assertEqual(2, listbox.focus_position)


class ListBoxInitAndBodySetterTest(unittest.TestCase):
    def test_init_duck_typed_body_warns(self):
        widgets = [urwid.Text("a"), urwid.Text("b")]
        walker = DuckTypedWalker(widgets)
        with self.assertWarns(DeprecationWarning):
            lbox = urwid.ListBox(walker)
        self.assertIs(lbox.body, walker)
        # non-ListWalker body has no "modified" signal, so caching is disabled
        canvas = lbox.render((4, 2), focus=True)
        self.assertEqual([b"a   ", b"b   "], canvas.text)

    def test_body_setter_duck_typed_warns(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        walker = DuckTypedWalker([urwid.Text("x")])
        with self.assertWarns(DeprecationWarning):
            lbox.body = walker
        self.assertIs(lbox.body, walker)

    def test_body_setter_plain_iterable(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        lbox.body = [urwid.Text("x"), urwid.Text("y")]
        self.assertIsInstance(lbox.body, urwid.SimpleListWalker)
        self.assertEqual(2, len(lbox.body))

    def test_length_hint_sized(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(str(i)) for i in range(3)]))
        self.assertEqual(3, lbox.__length_hint__())

    def test_length_hint_not_sized(self):
        class TestWalker(urwid.ListWalker):
            @property
            def contents(self):
                return self

            @staticmethod
            def next_position(position: int) -> tuple[urwid.Text, int]:
                return urwid.Text(str(position)), position

            @staticmethod
            def prev_position(position: int) -> tuple[urwid.Text, int]:
                return urwid.Text(str(position)), position

        lbox = urwid.ListBox(TestWalker())
        with self.assertRaises(AttributeError):
            lbox.__length_hint__


class ListBoxScrollProtocolTest(unittest.TestCase):
    def test_check_support_scrolling_missing_methods(self):
        class NoGetPrevWalker:
            def __init__(self, widgets):
                self._widgets = widgets
                self._focus = 0

            def get_focus(self):
                return self._widgets[self._focus], self._focus

            def get_next(self, position):
                return None, None

            def set_focus(self, position):
                self._focus = position

        with self.assertWarns(DeprecationWarning):
            lbox = urwid.ListBox(NoGetPrevWalker([urwid.Text("a")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.rows_max()

    def test_check_support_scrolling_not_sized(self):
        with self.assertWarns(DeprecationWarning):
            lbox = urwid.ListBox(DuckTypedWalker([urwid.Text("a")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.get_scrollpos()

    def test_check_support_scrolling_wrap_around(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a"), urwid.Text("b")], wrap_around=True))
        with self.assertRaises(urwid.ListBoxError):
            lbox.get_first_visible_pos((4, 5))

    def test_check_support_scrolling_wraps_without_flag(self):
        """A walker that wraps around without a ``wrap_around`` attribute is refused instead of walked forever."""

        class WrappingWalker(urwid.ListWalker):
            """Wrap around with unhashable positions, and fail the test instead of hanging."""

            def __init__(self, widgets: list[urwid.Text]) -> None:
                self._widgets = widgets
                self._focus = 0
                self.steps = 0

            def __len__(self) -> int:
                return len(self._widgets)

            def _step(self, position: list[int], step: int) -> tuple[urwid.Text, list[int]]:
                self.steps += 1
                if self.steps > 1000:
                    raise AssertionError("ListBox walks the wrapped body forever")
                index = (position[0] + step) % len(self._widgets)
                return self._widgets[index], [index]

            def get_focus(self) -> tuple[urwid.Text, list[int]]:
                return self._widgets[self._focus], [self._focus]

            def set_focus(self, position: list[int]) -> None:
                self._focus = position[0]
                self._modified()

            def get_next(self, position: list[int]) -> tuple[urwid.Text, list[int]]:
                return self._step(position, 1)

            def get_prev(self, position: list[int]) -> tuple[urwid.Text, list[int]]:
                return self._step(position, -1)

        size = (4, 5)
        for name, call in (
            ("rows_max", lambda lbox: lbox.rows_max(size)),
            ("get_scrollpos", lambda lbox: lbox.get_scrollpos(size)),
            ("set_scrollpos", lambda lbox: (lbox.render(size), lbox.set_scrollpos(0))),
            ("get_first_visible_pos", lambda lbox: lbox.get_first_visible_pos(size)),
            ("ScrollBar.render", lambda lbox: urwid.ScrollBar(lbox).render((5, 5))),
        ):
            with self.subTest(name):
                lbox = urwid.ListBox(WrappingWalker([urwid.Text(str(i)) for i in range(20)]))
                with self.assertRaises(urwid.ListBoxError):
                    call(lbox)

    def test_scroll_protocol_empty_body(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertEqual(0, lbox.get_scrollpos((4, 5)))
        self.assertEqual(0, lbox.get_first_visible_pos((4, 5)))
        self.assertEqual(1, lbox.get_visible_amount((4, 5)))

    def test_set_scrollpos(self) -> None:
        """The view starts at the requested row, and the focus stays while any of its rows is in view."""
        size = (5, 3)
        # Rows: items 0-4 one row each (rows 0-4), item 5 three rows (rows 5-7), items 6-9 one row each (rows 8-11).
        texts = [*map(str, range(5)), "5a\n5b\n5c", *map(str, range(6, 10))]
        for start_focus, position, expected_top, expected_focus in (
            (0, 0, 0, 0),  # nothing moves
            (0, 1, 1, 1),  # the focus left above: the first widget in view takes it
            (0, 4, 4, 4),
            (0, 6, 6, 5),  # the first widget in view is cut by one row
            (0, 100, 9, 7),  # limited to the last full view
            (5, 7, 7, 5),  # the last row of the focus is still in view
            (9, 7, 7, 7),  # the focus left below: the last widget in view takes it
            (9, 2, 2, 4),
            (9, -5, 0, 2),
        ):
            with self.subTest(start_focus=start_focus, position=position):
                lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(text) for text in texts]))
                lbox.set_focus(start_focus)
                lbox.render(size)
                lbox.set_scrollpos(position)
                self.assertEqual(expected_focus, lbox.focus_position)
                canvas = lbox.render(size)
                self.assertEqual(expected_top, lbox.get_scrollpos(size))
                self.assertEqual(
                    tuple(row.ljust(size[0]) for row in "\n".join(texts).splitlines()[expected_top : expected_top + 3]),
                    canvas.decoded_text,
                )

    def test_set_scrollpos_selectable(self) -> None:
        """A focus that leaves the view goes to the selectable widget nearest the edge it left by."""
        size = (5, 3)
        # Items 0, 1, 5 and 9 are selectable, the others are not; each item takes one row.
        selectable = {0, 1, 5, 9}
        for start_focus, position, expected_focus in (
            (0, 3, 5),  # the focus left above: the first selectable widget from the top of the view
            (0, 2, 2),  # no selectable widget in the view: the first widget in it
            (9, 0, 1),  # the focus left below: the first selectable widget from the bottom of the view
            (9, 4, 5),
        ):
            with self.subTest(start_focus=start_focus, position=position):
                lbox = urwid.ListBox(
                    urwid.SimpleListWalker(
                        [SelectableText(str(i)) if i in selectable else urwid.Text(str(i)) for i in range(10)]
                    )
                )
                lbox.set_focus(start_focus)
                lbox.render(size)
                lbox.set_scrollpos(position)
                lbox.render(size)
                self.assertEqual((position, expected_focus), (lbox.get_scrollpos(size), lbox.focus_position))

    def test_set_scrollpos_after_pending_focus(self) -> None:
        """A focus placement still pending from before does not move the view away from the requested row."""
        size = (5, 3)
        for name, pending, position in (
            ("set_focus", lambda lbox: lbox.set_focus(6, coming_from="above"), 5),
            ("valign middle", lambda lbox: lbox.set_focus_valign("middle"), 10),
            ("valign bottom", lambda lbox: lbox.set_focus_valign("bottom"), 5),
        ):
            with self.subTest(name):
                lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(str(i)) for i in range(20)]))
                lbox.render(size)
                pending(lbox)
                lbox.set_scrollpos(position)
                lbox.render(size)
                self.assertEqual(position, lbox.get_scrollpos(size))

    def test_set_scrollpos_without_scrolling(self) -> None:
        """A body that fits, an empty body, or a ListBox not rendered yet keeps its view and its focus."""
        for texts, render in ((["0", "1"], True), ([], True), ([str(i) for i in range(10)], False)):
            with self.subTest(texts=texts, render=render):
                lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(text) for text in texts]))
                if texts:
                    lbox.set_focus(1)
                if render:
                    lbox.render((5, 3))
                lbox.set_scrollpos(5)
                if texts:
                    self.assertEqual(1, lbox.focus_position)
                self.assertEqual(0, lbox.get_scrollpos((5, 3)))

    def test_scroll_protocol_focus_at_top(self):
        # focus at position 0 means nothing is above it, so top.fill is empty
        # and get_scrollpos()/get_first_visible_pos() fall back to focus_pos.
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        size = (4, 5)
        self.assertEqual(0, lbox.get_scrollpos(size))
        self.assertEqual(0, lbox.get_first_visible_pos(size))

    def test_rows_max_no_focus(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertEqual(0, lbox.rows_max((4, 5)))

    def test_rows_max_reset_when_body_changes(self) -> None:
        """A walker modification or a new body is reflected by the next ``rows_max()`` without a size."""
        walker = urwid.SimpleListWalker([urwid.Text("a"), urwid.Text("b")])
        lbox = urwid.ListBox(walker)
        self.assertEqual(2, lbox.rows_max((5, 3)))

        walker.append(urwid.Text("c"))
        self.assertEqual(3, lbox.rows_max())

        lbox.body = urwid.SimpleListWalker([urwid.Text("d")])
        self.assertEqual(1, lbox.rows_max())

    def test_rows_max_ignores_an_overridden_rows(self) -> None:
        """A subclass that defines its own rows() keeps the scroll measurement of the body."""

        class ShortListBox(urwid.ListBox):
            """ListBox that reports at most 3 rows as a flow widget."""

            _sizing = frozenset((urwid.BOX, urwid.FLOW))

            def rows(self, size: tuple[int], focus: bool = False) -> int:
                return min(len(self.body), 3)

        lbox = ShortListBox(urwid.SimpleListWalker([urwid.Text(str(i)) for i in range(10)]))
        self.assertEqual(10, lbox.rows_max((10, 3)))

    def test_rows_max_measures_the_focus_widget_in_focus(self) -> None:
        """The focus widget is measured in focus and the others out of focus, whatever the focus argument is."""

        class FocusHeightText(SelectableText):
            """Selectable Text that is one row taller in focus."""

            def rows(self, size: tuple[int], focus: bool = False) -> int:
                return super().rows(size, focus) + focus

        lbox = urwid.ListBox(urwid.SimpleListWalker([FocusHeightText("a") for _ in range(3)]))
        for focus in (False, True):
            with self.subTest(focus=focus):
                self.assertEqual(4, lbox.rows_max((5, 3), focus))

    def test_scroll_protocol(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.set_focus(10)
        size = (4, 5)

        pos = lbox.get_scrollpos(size)
        self.assertIsInstance(pos, int)

        rows = lbox.rows_max(size)
        self.assertIsInstance(rows, int)
        # second call without size hits the cached branch
        self.assertEqual(rows, lbox.rows_max())

        first_visible = lbox.get_first_visible_pos(size)
        self.assertIsInstance(first_visible, int)

        visible_amount = lbox.get_visible_amount(size)
        self.assertGreaterEqual(visible_amount, 1)

        self.assertFalse(lbox.require_relative_scroll((4, 10)))
        big_lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(str(i)) for i in range(100)]))
        self.assertTrue(big_lbox.require_relative_scroll((4, 2)))

    def test_position_index(self) -> None:
        """A walker's position_index gives the index of the first visible position, as walking the body counts it."""
        texts = [urwid.Text(str(i)) for i in range(40)]
        full_deque = urwid.SimpleFocusDequeWalker(list(texts), maxlen=30)
        full_deque.extend([urwid.Text(str(i)) for i in range(40, 45)])
        for walker in (
            urwid.SimpleListWalker(list(texts)),
            urwid.SimpleFocusListWalker(list(texts)),
            urwid.SimpleDequeWalker(list(texts)),
            urwid.SimpleFocusDequeWalker(list(texts)),
            full_deque,
            urwid.FilteredListWalker(
                urwid.SimpleFocusListWalker(list(texts)), predicate=lambda w: int(w.text) % 3 == 0
            ),
        ):
            with self.subTest(type(walker).__name__, length=len(walker)):
                lbox = urwid.ListBox(walker)
                lbox.set_focus(list(lbox)[-3])
                size = (4, 5)
                lbox.render(size)
                visible = lbox.calculate_visible(size)
                first = visible.top.fill[-1].position if visible.top.fill else lbox.focus_position
                walked = sum(1 for _ in lbox._walk_body(first, forward=False))
                self.assertEqual(walked, lbox.get_first_visible_pos(size))
                self.assertEqual(walked, walker.position_index(first))

    def test_filtered_position_index_of_hidden_positions(self) -> None:
        """A hidden position, or one past either end, counts the visible positions before it."""
        source = urwid.SimpleFocusListWalker([urwid.Text(str(i)) for i in range(10)])
        walker = urwid.FilteredListWalker(source, predicate=lambda w: int(w.text) % 2 == 0)
        self.assertEqual([0, 0, 1, 1, 2, 5, 5], [walker.position_index(p) for p in (-1, 0, 1, 2, 3, 9, 11)])

    def test_position_index_must_be_an_integer(self) -> None:
        """A position_index that returns no integer raises TypeError."""

        class Walker(urwid.SimpleFocusListWalker):
            def position_index(self, position: int) -> int:
                return typing.cast("int", str(position))

        lbox = urwid.ListBox(Walker([urwid.Text(str(i)) for i in range(40)]))
        lbox.set_focus(30)
        lbox.render((4, 5))
        with self.assertRaises(TypeError):
            lbox.get_first_visible_pos((4, 5))


class ListBoxBodySignalTest(unittest.TestCase):
    """A ListBox does not keep itself alive through its body's "modified" signal."""

    def test_dropped_listboxes_are_collected(self) -> None:
        """A ListBox over a long-lived walker is collected, and its handler removed with it."""
        walker = urwid.SimpleFocusListWalker([urwid.Text("a")])
        refs = [weakref.ref(urwid.ListBox(walker)) for _ in range(10)]
        self.assertEqual(0, collect_and_count_alive(refs))
        self.assertEqual((), vars(walker)["_urwid_signals"]["modified"])

    def test_body_replacement_disconnects(self) -> None:
        """Replacing the body disconnects the handler from the old one."""
        old = urwid.SimpleFocusListWalker([urwid.Text("a")])
        new = urwid.SimpleFocusListWalker([urwid.Text("b")])
        listbox = urwid.ListBox(old)
        listbox.body = new
        self.assertEqual((), vars(old)["_urwid_signals"]["modified"])
        self.assertEqual(1, len(vars(new)["_urwid_signals"]["modified"]))

    def test_live_listbox_is_invalidated(self) -> None:
        """A change to the walker invalidates the cached canvas of a live ListBox."""
        walker = urwid.SimpleFocusListWalker([urwid.Text("a")])
        listbox = urwid.ListBox(walker)
        self.assertEqual([b"a   ", b"    "], listbox.render((4, 2)).text)
        walker.append(urwid.Text("b"))
        self.assertEqual([b"a   ", b"b   "], listbox.render((4, 2)).text)
