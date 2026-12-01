from __future__ import annotations

import typing
import unittest

import urwid
import urwid.testing
from tests.util import SelectableText
from tests.widgets.listbox.util import (
    CappedWrappingWalker,
    V1ProtocolWalker,
    make_positions,
)


class EmptyNoPositionsWalker(urwid.ListWalker):
    """ListWalker subclass without positions() that can also be empty.

    urwid.TreeWalker always has a focus node and cannot represent "no widgets",
    so it cannot be used for this specific empty-body case.
    """

    def get_focus(self):
        return None, None


class CountingPosition:
    """Walker position that counts equality comparisons made against it."""

    eq_calls: typing.ClassVar[int] = 0

    def __init__(self, index: int) -> None:
        """Create the position at *index* in the walker."""
        self.index = index

    def __hash__(self) -> int:
        """Hash by index, so distinct positions do not collide in a set."""
        return hash(self.index)

    def __eq__(self, other: object) -> bool:
        """Compare by index and count the call."""
        CountingPosition.eq_calls += 1
        return isinstance(other, CountingPosition) and self.index == other.index


class ListBoxRenderEmptyTest(unittest.TestCase):
    def test_render_empty_listbox(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        canvas = lbox.render((4, 5))
        self.assertEqual([b"    "] * 5, canvas.text)

    def test_render_row_count_mismatch(self):
        class BadRowsText(urwid.Text):
            def rows(self, size, focus=False):
                return super().rows(size, focus) + 1

        lbox = urwid.ListBox(urwid.SimpleListWalker([BadRowsText("a"), urwid.Text("b")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)

    def test_render_fill_above_row_count_mismatch(self):
        class BadRowsText(urwid.Text):
            def rows(self, size, focus=False):
                return super().rows(size, focus) + 1

        lbox = urwid.ListBox(urwid.SimpleListWalker([BadRowsText("a"), urwid.Text("b")]))
        lbox.set_focus(1)
        lbox.shift_focus((4, 10), 1)
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)

    def test_render_fill_below_row_count_mismatch(self):
        class BadRowsText(urwid.Text):
            def rows(self, size, focus=False):
                return super().rows(size, focus) + 1

        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a"), BadRowsText("b")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)

    def test_render_cursor_mismatch(self):
        class LyingCursorEdit(urwid.Edit):
            def render(self, size, focus=False):
                canvas = super().render(size, focus)
                if focus:
                    canvas = urwid.CompositeCanvas(canvas)
                    canvas.cursor = (0, 0)
                return canvas

        e = LyingCursorEdit("", "ab")
        lbox = urwid.ListBox(urwid.SimpleListWalker([e]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)

    def test_render_too_short_extra_widget(self):
        class FlakyNextWalker(urwid.ListWalker):
            """A ListWalker that claims there is nothing below the focus while calculate_visible() is filling the view.

            It then reveals a real, non-empty widget when render() double-checks afterwards --
            this simulates a buggy/inconsistent ListWalker implementation.
            """

            def __init__(self, widgets):
                self._widgets = widgets
                self.focus = 0
                self._calls = 0

            def get_focus(self):
                return self._widgets[self.focus], self.focus

            def get_next(self, position):
                self._calls += 1
                if self._calls <= 2:
                    return None, None
                pos = position + 1
                if pos >= len(self._widgets):
                    return None, None
                return self._widgets[pos], pos

            def get_prev(self, position):
                if position <= 0:
                    return None, None
                return self._widgets[position - 1], position - 1

            def set_focus(self, position):
                self.focus = position

        lbox = urwid.ListBox(FlakyNextWalker([urwid.Text("a"), urwid.Text("b")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)

    def test_render_infinite_next_position_guard(self):
        class LoopingWalker(urwid.ListWalker):
            """Like FlakyNextWalker above,
            it claims there is nothing below the focus while calculate_visible() fills the view.

            On every subsequent call it keeps reporting the very same zero-row widget/position pair --
            simulating a buggy next_position() that never advances.
            """

            def __init__(self, widgets):
                self._widgets = widgets
                self.focus = 0
                self._calls = 0

            def get_focus(self):
                return self._widgets[self.focus], self.focus

            def get_next(self, position):
                self._calls += 1
                if self._calls <= 2:
                    return None, None
                return self._widgets[-1], len(self._widgets) - 1

            def get_prev(self, position):
                if position <= 0:
                    return None, None
                return self._widgets[position - 1], position - 1

            def set_focus(self, position):
                self.focus = position

        zero_rows = urwid.Pile([])
        zero_rows.selectable = lambda: False
        lbox = urwid.ListBox(LoopingWalker([urwid.Text("a"), zero_rows]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)


class ListBoxFocusWhenEmptyTest(unittest.TestCase):
    """``focus_when_empty`` decides whether an empty ListBox is selectable."""

    def test_default_selectable_when_empty(self):
        """By default an empty ListBox accepts the focus, as before."""
        self.assertTrue(urwid.ListBox(urwid.SimpleFocusListWalker([])).selectable())

    def test_selectable_follows_body(self):
        """With ``focus_when_empty=False`` the result follows the body as rows come and go."""
        walker = urwid.SimpleFocusListWalker([])
        lbox = urwid.ListBox(walker, focus_when_empty=False)
        self.assertFalse(lbox.selectable())
        walker.append(urwid.Text("a"))
        self.assertTrue(lbox.selectable())
        walker.clear()
        self.assertFalse(lbox.selectable())

    def test_instance_selectable_flag_wins(self):
        """An instance that sets ``_selectable`` to False stays unselectable with rows."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text("a")]), focus_when_empty=False)
        lbox._selectable = False
        self.assertFalse(lbox.selectable())

    def test_container_skips_empty_listbox(self):
        """A Pile focuses the next selectable child instead of the empty ListBox."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([]), focus_when_empty=False)
        edit = urwid.Edit()
        pile = urwid.Pile([(3, lbox), edit])
        self.assertIs(edit, pile.focus)

    def test_keys_move_focus_past_empty_listbox(self):
        """Down moves the Pile focus over an empty ListBox, also inside ``ScrollBar(delegate_selectable=True)``."""
        for wrap in (lambda w: w, lambda w: urwid.ScrollBar(w, delegate_selectable=True)):
            with self.subTest(wrap=wrap):
                lbox = urwid.ListBox(urwid.SimpleFocusListWalker([]), focus_when_empty=False)
                first, last = urwid.Edit(), urwid.Edit()
                pile = urwid.Pile([first, (3, wrap(lbox)), last])
                self.assertIsNone(pile.keypress((10,), "down"))
                self.assertIs(last, pile.focus)


class ListBoxContentsTest(unittest.TestCase):
    def test_getitem_len_repr(self):
        items = [urwid.Text(str(i)) for i in range(3)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        contents = lbox.contents

        self.assertEqual(3, len(contents))
        widget, options = contents[1]
        self.assertIs(items[1], widget)
        self.assertIsNone(options)
        self.assertIn("ListBoxContents", repr(contents))

        with self.assertRaises(KeyError):
            contents[100]

    def test_getitem_v1_protocol(self):
        widgets = [urwid.Text(str(i)) for i in range(3)]
        lbox = urwid.ListBox(V1ProtocolWalker(widgets))
        contents = lbox.contents

        self.assertEqual((widgets[1], None), contents[1])
        self.assertIs(widgets[1], lbox[1])
        self.assertEqual(0, lbox.body.focus)

        with self.assertRaises(KeyError):
            contents[100]

    def test_getitem_no_set_focus(self):
        class NoGetItemNoSetFocus(urwid.ListWalker):
            def get_focus(self):
                return urwid.Text("a"), 0

        lbox = urwid.ListBox(NoGetItemNoSetFocus())
        with self.assertRaises(TypeError):
            _ = lbox.contents[0]

    def test_options(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        self.assertIsNone(lbox.options())


class ListBoxEndsVisibleTest(unittest.TestCase):
    def test_ends_visible_empty(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertEqual(["top", "bottom"], lbox.ends_visible((4, 5)))

    def test_ends_visible_both(self):
        items = [urwid.Text(str(i)) for i in range(3)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertIn("top", result)
        self.assertIn("bottom", result)

    def test_ends_visible_top_only(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertIn("top", result)
        self.assertNotIn("bottom", result)

    def test_ends_visible_bottom_only(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.set_focus(19)
        lbox.render((4, 5), focus=True)
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertIn("bottom", result)
        self.assertNotIn("top", result)

    def test_ends_visible_neither(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.set_focus(10)
        lbox.render((4, 5), focus=True)
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertEqual([], result)

    def test_ends_visible_trim_bottom_nonzero(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("1\n2\n3\n4\n5\n6")]))
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertNotIn("bottom", result)

    def test_ends_visible_trim_top_nonzero(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("1\n2\n3\n4\n5\n6")]))
        lbox.shift_focus((4, 10), -1)
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertNotIn("top", result)


class ListBoxIterTest(unittest.TestCase):
    def test_iter_with_positions(self):
        items = [urwid.Text(str(i)) for i in range(5)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        self.assertEqual(list(range(5)), list(iter(lbox)))

    def test_reversed_with_positions(self):
        items = [urwid.Text(str(i)) for i in range(5)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        self.assertEqual(list(range(4, -1, -1)), list(reversed(lbox)))

    def test_iter_without_positions(self):
        walker = V1ProtocolWalker([urwid.Text(str(i)) for i in range(5)])
        walker.focus = 2
        lbox = urwid.ListBox(walker)
        self.assertEqual([2, 3, 4, 1, 0], list(iter(lbox)))

    def test_reversed_without_positions(self):
        walker = V1ProtocolWalker([urwid.Text(str(i)) for i in range(5)])
        walker.focus = 2
        lbox = urwid.ListBox(walker)
        self.assertEqual([1, 0, 2, 3, 4], list(reversed(lbox)))

    def test_iter_empty_without_positions(self):
        lbox = urwid.ListBox(EmptyNoPositionsWalker())
        self.assertEqual([], list(iter(lbox)))
        self.assertEqual([], list(reversed(lbox)))


class ListBoxWrapAroundRenderTest(unittest.TestCase):
    """A wrapping walker must not repeat its contents to fill a tall listbox (#464)."""

    @staticmethod
    def _rows(walker, size: tuple[int, int]) -> list[str]:
        return urwid.testing.render_text(urwid.ListBox(walker), size, focus=True, strip=True)

    def test_short_list_is_shown_once(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Text(t) for t in ("a", "b", "c")], wrap_around=True)
        self.assertEqual(["a", "b", "c", "", ""], self._rows(walker, (4, 5)))

    def test_short_focus_list_is_shown_once(self) -> None:
        walker = urwid.SimpleFocusListWalker([urwid.Text(t) for t in ("a", "b", "c")], wrap_around=True)
        self.assertEqual(["a", "b", "c", "", ""], self._rows(walker, (4, 5)))

    def test_focus_in_middle_is_shown_once(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Text(t) for t in ("a", "b", "c")], wrap_around=True)
        walker.set_focus(1)
        self.assertEqual(["b", "c", "a", "", ""], self._rows(walker, (4, 5)))

    def test_long_list_still_fills_the_screen(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Text(t) for t in "abcdefgh"], wrap_around=True)
        self.assertEqual(["a", "b", "c"], self._rows(walker, (4, 3)))

    def test_keyboard_focus_still_wraps(self) -> None:
        walker = urwid.SimpleFocusListWalker([urwid.Button(t) for t in ("a", "b", "c")], wrap_around=True)
        listbox = urwid.ListBox(walker)
        listbox.render((8, 5), focus=True)
        listbox.keypress((8, 5), "up")
        self.assertEqual(2, walker.focus)
        self.assertEqual(3, sum(bool(line.strip()) for line in listbox.render((8, 5), focus=True).text))
        listbox.keypress((8, 5), "down")
        self.assertEqual(0, walker.focus)

    def test_zero_height_items_do_not_loop(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Pile([]), urwid.Text("a")], wrap_around=True)
        self.assertEqual(["a", "", "", "", ""], self._rows(walker, (4, 5)))

    def test_collecting_above_focus_does_not_repeat_items(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Text(t) for t in ("a", "b", "c")], wrap_around=True)
        listbox = urwid.ListBox(walker)
        listbox.render((4, 5), focus=True)
        listbox.shift_focus((4, 5), 4)
        rows = [line.decode().rstrip() for line in listbox.render((4, 5), focus=True).text]
        self.assertEqual(["b", "c", "a", "", ""], rows)


class ListBoxWrapAroundZeroRowsTest(unittest.TestCase):
    """Walking a wrapping body of 0-height widgets ends."""

    size = (4, 5)

    kinds = ("hashable", "unhashable")

    def _listbox(self, kind: str) -> urwid.ListBox:
        return urwid.ListBox(CappedWrappingWalker([urwid.Pile([]) for _ in range(5)], make_positions(5, kind)))

    def test_keys_do_not_loop(self) -> None:
        """Scrolling keys stop once a cycle of the body adds no rows, and keep the focus."""
        for kind in self.kinds:
            for key, expected in (("up", "up"), ("down", "down"), ("page up", None), ("page down", None)):
                with self.subTest(kind=kind, key=key):
                    listbox = self._listbox(kind)
                    focus = listbox.focus_position
                    self.assertEqual(expected, listbox.keypress(self.size, key))
                    self.assertEqual(focus, listbox.focus_position)
                    self.assertEqual([b"    "] * 5, listbox.render(self.size, focus=True).text)

    def test_page_keys_keep_the_only_row(self) -> None:
        """Page keys keep the focus on the one widget with rows instead of moving it to a 0-height one."""
        for kind in self.kinds:
            for shape, focus_index in (("TZZ", 0), ("ZZT", 2)):
                for key in ("page up", "page down"):
                    with self.subTest(kind=kind, shape=shape, key=key):
                        widgets = [urwid.Text("t") if c == "T" else urwid.Pile([]) for c in shape]
                        positions = make_positions(len(widgets), kind)
                        walker = CappedWrappingWalker(widgets, positions)
                        walker.set_focus(positions[focus_index])
                        listbox = urwid.ListBox(walker)
                        self.assertIsNone(listbox.keypress(self.size, key))
                        self.assertEqual(positions[focus_index], listbox.focus_position)
                        self.assertEqual([b"t   ", *[b"    "] * 4], listbox.render(self.size, focus=True).text)

    def test_calculate_visible_is_linear(self) -> None:
        """Checking for repeated positions does not compare each one against every earlier one."""
        count = 300
        positions = [CountingPosition(i) for i in range(count + 1)]
        walker = CappedWrappingWalker(
            [*(urwid.Pile([]) for _ in range(count)), urwid.Text("a")],
            positions,
            max_steps=10 * count,
        )
        walker.set_focus(positions[-1])
        listbox = urwid.ListBox(walker)
        listbox.shift_focus(self.size, 4)
        CountingPosition.eq_calls = 0
        listbox.calculate_visible(self.size)
        self.assertLess(CountingPosition.eq_calls, count)


class ListBoxUnhashablePositionsTest(unittest.TestCase):
    """Positions that only support ``==`` work wherever hashable ones do."""

    size = (4, 5)
    keys = ("down", "down", "page down", "up", "page up", "up", "up", "page up", "page down")

    def _trace(self, texts: str, kind: str) -> list[list[str]]:
        walker = CappedWrappingWalker([SelectableText(t) for t in texts], make_positions(len(texts), kind))
        listbox = urwid.ListBox(walker)
        trace = [urwid.testing.render_text(listbox, self.size, focus=True)]
        for key in self.keys:
            listbox.keypress(self.size, key)
            trace.append(urwid.testing.render_text(listbox, self.size, focus=True))
        return trace

    def test_same_as_integer_positions(self) -> None:
        """Rendering and scrolling give the same rows as with integer positions, for tall and short bodies."""
        for texts in ("abcdefgh", "ab"):
            expected = self._trace(texts, "hashable")
            for kind in ("unhashable", "mixed"):
                with self.subTest(texts=texts, kind=kind):
                    self.assertEqual(expected, self._trace(texts, kind))
