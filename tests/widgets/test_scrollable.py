from __future__ import annotations

import itertools
import string
import typing
import unittest
import warnings

import urwid
import urwid.testing
from urwid.util import apply_target_encoding, get_encoding
from urwid.widget.scrollable import ScrollableError
from urwid.widget.scrollable._geometry import _pos_at_thumb_offset, _thumb_extent, _thumb_offset

if typing.TYPE_CHECKING:
    from collections.abc import Iterable

LGPL_HEADER = """
Copyright (C) <year>  <name of author>

This library is free software; you can redistribute it and/or
modify it under the terms of the GNU Lesser General Public
License as published by the Free Software Foundation; either
version 2.1 of the License, or (at your option) any later version.

This library is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
Lesser General Public License for more details.

You should have received a copy of the GNU Lesser General Public
License along with this library; if not, write to the Free Software
Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301  USA
"""


class ColumnRecorder(urwid.Text):
    """Selectable text that records the column and row of every mouse event it gets."""

    def __init__(self, markup, seen: list[tuple[int, int]] | None = None) -> None:
        """Record into `seen`, or into a new list when it is not given."""
        super().__init__(markup)
        self.seen: list[tuple[int, int]] = [] if seen is None else seen

    def selectable(self) -> bool:
        """Return ``True``: the recorder stands in for an interactive widget."""
        return True

    def mouse_event(self, size, event, button, col, row, focus) -> bool:
        """Record the position and leave the event unhandled."""
        self.seen.append((col, row))
        return False


class TestScrollable(unittest.TestCase):
    def test_basic(self):
        """Test basic init and scroll."""
        long_content = urwid.Text(LGPL_HEADER)
        reduced_size = (80, 5)
        content_size = long_content.pack()

        widget = urwid.Scrollable(long_content)
        self.assertEqual(frozenset((urwid.BOX,)), widget.sizing())

        long_content_canvas = long_content.render((reduced_size[0],))
        cropped_content_canvas = urwid.CompositeCanvas(long_content_canvas)
        cropped_content_canvas.trim_end(content_size[1] - reduced_size[1])
        top_decoded = cropped_content_canvas.decoded_text

        self.assertEqual(
            top_decoded,
            widget.render(reduced_size).decoded_text,
        )

        for key_1, key_2 in (("down", "up"), ("page down", "page up"), ("end", "home")):
            widget.keypress(reduced_size, key_1)

            self.assertNotEqual(top_decoded, widget.render(reduced_size).decoded_text)

            widget.keypress(reduced_size, key_2)

            self.assertEqual(top_decoded, widget.render(reduced_size).decoded_text)

    def test_negative(self):
        with self.assertRaises(ValueError):
            urwid.Scrollable(urwid.SolidFill(" "))

    def test_selectable(self):
        widget = urwid.Scrollable(urwid.Text("hi"))
        self.assertTrue(widget.selectable())

    def test_delegate_selectable(self):
        """With ``delegate_selectable`` Scrollable reports what the wrapped widget does."""
        for content, expected in ((urwid.Text("hi"), False), (urwid.Edit("hi"), True)):
            with self.subTest(content=content):
                widget = urwid.Scrollable(content, delegate_selectable=True)
                self.assertIs(expected, widget.selectable())

    def test_render_pads_height_and_trims_width(self):
        """A fixed widget wider than the viewport but short enough to fit vertically is padded to the full height,
        has its scroll position reset, and is trimmed horizontally.
        """
        widget = urwid.Scrollable(urwid.BigText("12", urwid.HalfBlockHeavy6x5Font()))
        widget.set_scrollpos(3)
        size = (8, 10)
        canv = widget.render(size)

        self.assertEqual(0, widget.get_scrollpos())
        self.assertEqual(10, canv.rows())
        self.assertEqual(8, canv.cols())

    def test_set_scrollpos_negative_counts_from_bottom(self):
        content = urwid.Text("\n".join(string.ascii_letters))
        size = (5, 5)

        widget = urwid.Scrollable(content)
        widget.set_scrollpos(-3)
        canv = widget.render(size)

        reference = urwid.Scrollable(urwid.Text("\n".join(string.ascii_letters)))
        reference.set_scrollpos(45)
        reference_canv = reference.render(size)

        self.assertEqual(45, widget.get_scrollpos())
        self.assertEqual(reference_canv.decoded_text, canv.decoded_text)

    def test_scroll_keys_while_content_fits_are_returned(self):
        """Scroll keys pressed while the content fits are returned and do not move the view once the content grows."""
        size = (5, 3)
        content = urwid.Text("")
        widget = urwid.Scrollable(content)
        widget.render(size)
        self.assertEqual(["down", "page down"], urwid.testing.press(widget, size, "down", "page down"))
        widget.render(size)
        content.set_text("\n".join("abcdefg"))
        self.assertEqual(["a    ", "b    ", "c    "], urwid.testing.render_text(widget, size))

    def test_keys_leave_a_scrollable_in_a_pile(self) -> None:
        """A scrolling key that would not move the view moves the focus of a Pile instead."""
        button = urwid.Button("ok")
        size = (10, 3)
        pile = urwid.Pile([(2, urwid.Scrollable(urwid.Text("\n".join("abc")))), button])
        for focus_position in (0, 1):
            pile.render(size, True)
            self.assertEqual([], urwid.testing.press(pile, size, "down"))
            self.assertEqual(["b         ", "c         ", "< ok     >"], urwid.testing.render_text(pile, size))
            self.assertEqual(focus_position, pile.focus_position)

        edit = urwid.Edit("", "\n".join("abcde"), multiline=True, edit_pos=0)
        pile = urwid.Pile([button, (2, urwid.Scrollable(edit))])
        pile.focus_position = 1
        pile.render(size, True)
        self.assertEqual([], urwid.testing.press(pile, size, "down", "down"))
        pile.render(size, True)
        self.assertEqual([], urwid.testing.press(pile, size, "up", "up", "up"))
        self.assertEqual(0, pile.focus_position)

    def test_scroll_keys_before_a_render_stay_in_the_scrollable(self) -> None:
        """A second scrolling key sent before the next render is taken while the view can still move."""
        size = (10, 4)
        for start, keys, position in (
            ("home", ("down", "down"), 1),
            ("home", ("page down", "page down"), 2),
            ("end", ("up", "down"), 7),  # Down at the end replaces the pending Up
        ):
            with self.subTest(keys=keys):
                scrollable = urwid.Scrollable(urwid.Text("\n".join("abcdefghij")))
                pile = urwid.Pile([(3, scrollable), urwid.Button("ok")])
                urwid.testing.press(pile, size, start)
                pile.render(size, True)
                self.assertEqual([], urwid.testing.press(pile, size, *keys))
                pile.render(size, True)
                self.assertEqual(0, pile.focus_position)
                self.assertEqual(position, scrollable.get_scrollpos())

    def test_scrollpos_kept_while_content_fits(self):
        """A position set while the content fits, or reached before it shrank, is used again once it grows."""
        size = (5, 3)
        rows = "\n".join("abcdefg")
        for start, position, expected in (
            ("x", -1, ["e    ", "f    ", "g    "]),  # counted from the bottom
            (rows, 3, ["d    ", "e    ", "f    "]),  # the content shrinks and grows again
        ):
            with self.subTest(position=position):
                content = urwid.Text(start)
                widget = urwid.Scrollable(content)
                widget.set_scrollpos(position)
                widget.render(size)
                content.set_text("x")
                widget.render(size)
                content.set_text(rows)
                self.assertEqual(expected, urwid.testing.render_text(widget, size))

    def test_cursor_hidden_when_scrolled_out_of_view(self):
        """Scrolling the cursor's row out of the visible canvas hides it (unrelated to automove_cursor)."""
        edit = urwid.Edit("", "\n".join(f"line{index}" for index in range(10)), multiline=True)
        edit.set_edit_pos(0)
        widget = urwid.Scrollable(edit)
        size = (10, 3)

        canv = widget.render(size, True)
        self.assertIsNotNone(canv.cursor)

        widget.set_scrollpos(5)
        canv = widget.render(size, True)
        self.assertIsNone(canv.cursor)

    def test_automove_cursor_on_scroll_deprecated(self):
        """A container setting automove_cursor_on_scroll gets its focus moved into view, with one warning."""
        pile = urwid.Pile([urwid.Edit("", f"line{index}") for index in range(10)])
        pile.automove_cursor_on_scroll = True
        widget = urwid.Scrollable(pile)
        size = (10, 3)
        widget.render(size, True)

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            widget.set_scrollpos(5)
            widget.render(size, True)
            self.assertEqual(5, pile.focus_position)
            # The focus moved after the canvas was rendered: the next render shows its cursor, already in view.
            widget.render(size, True)
            self.assertEqual(5, widget.get_scrollpos())

            widget.set_scrollpos(7)
            widget.render(size, True)
            self.assertEqual(7, pile.focus_position)

        self.assertEqual([PendingDeprecationWarning], [warning.category for warning in caught])
        self.assertIn("automove_cursor_on_scroll", str(caught[0].message))

    def test_keypress_unhandled_returns_key(self):
        widget = urwid.Scrollable(urwid.Text("hello"))
        size = (10, 3)
        widget.render(size)

        self.assertEqual("x", widget.keypress(size, "x"))

    def test_keypress_forwarded_follows_cursor_out_of_view(self):
        """The view follows a cursor that keys move past its top or bottom row."""
        edit = urwid.Edit("", "\n".join(f"line{index}" for index in range(20)), multiline=True)
        edit.set_edit_pos(0)
        widget = urwid.Scrollable(edit)
        size = (10, 3)

        canv = widget.render(size, True)
        self.assertEqual((0, 0), canv.cursor)

        for _ in range(3):
            self.assertIsNone(widget.keypress(size, "down"))
            widget.render(size, True)

        self.assertGreater(widget.get_scrollpos(), 0)
        self.assertEqual((0, 3), edit.get_cursor_coords((10,)))

        # Now move the cursor back up past the top of the current viewport: trim_top follows it up too.
        for _ in range(3):
            self.assertIsNone(widget.keypress(size, "up"))
            widget.render(size, True)

        self.assertEqual(0, widget.get_scrollpos())
        self.assertEqual((0, 0), edit.get_cursor_coords((10,)))

    def test_keys_reach_a_cursor_scrolled_out_of_view(self) -> None:
        """A key the Edit handles while its cursor is scrolled away moves the cursor and scrolls back to it."""
        # The view scrolls back just far enough to show the cursor.
        for key, edit_pos, scrollpos, cursor in (
            ("x", 1, 0, (1, 0)),
            ("down", 7, 1, (0, 0)),
            ("delete", 0, 0, (0, 0)),  # changes the text without moving the cursor
        ):
            with self.subTest(key=key):
                edit = urwid.Edit("", "\n".join(f"line{index:02}" for index in range(20)), multiline=True)
                edit.set_edit_pos(0)
                widget = urwid.Scrollable(edit)
                size = (10, 3)
                widget.render(size, True)
                self.assertIsNone(widget.keypress(size, "page down"))
                self.assertIsNone(widget.render(size, True).cursor)

                self.assertIsNone(widget.keypress(size, key))
                canv = widget.render(size, True)
                self.assertEqual(edit_pos, edit.edit_pos)
                self.assertEqual(scrollpos, widget.get_scrollpos())
                self.assertEqual(cursor, canv.cursor)

    def test_view_follows_a_cursor_moved_without_a_key(self) -> None:
        """A cursor moved by the application, or starting below the view, is scrolled into view."""
        text = "\n".join(f"line{index:02}" for index in range(20))
        size = (10, 3)
        edit = urwid.Edit("", text, multiline=True)
        widget = urwid.Scrollable(edit)
        self.assertEqual((6, 2), widget.render(size, True).cursor)
        self.assertEqual(17, widget.get_scrollpos())

        edit.set_edit_pos(len("line00\nline01\nline02\nline03\nline04\n"))
        self.assertEqual((0, 0), widget.render(size, True).cursor)
        self.assertEqual(5, widget.get_scrollpos())
        self.assertEqual(["line05", "line06", "line07"], [row.decode().rstrip() for row in widget.render(size).text])

    def test_get_cursor_coords_matches_render(self) -> None:
        """get_cursor_coords called before render reports the cursor that render then draws."""
        text = "\n".join(f"line{index:02}" for index in range(20))
        size = (11, 3)
        steps: tuple[tuple[str, typing.Callable[[urwid.Edit, urwid.Scrollable], object]], ...] = (
            ("start", lambda edit, widget: None),
            ("page down", lambda edit, widget: widget.keypress(size, "page down")),
            ("down", lambda edit, widget: widget.keypress(size, "down")),
            ("set_edit_pos", lambda edit, widget: edit.set_edit_pos(len(text))),
            ("scrollpos", lambda edit, widget: widget.set_scrollpos(0)),
        )
        for side in ("left", "right"):
            edit = urwid.Edit("", text, multiline=True)
            edit.set_edit_pos(0)
            scrollable = urwid.Scrollable(edit)
            for wrapper in (scrollable, urwid.ScrollBar(scrollable, side=side)):
                for name, step in steps:
                    with self.subTest(side=side, wrapper=type(wrapper).__name__, step=name):
                        step(edit, scrollable)
                        coords = wrapper.get_cursor_coords(size)
                        self.assertEqual(wrapper.render(size, True).cursor, coords)

    def test_in_a_list_box(self) -> None:
        """A ListBox checks the reported cursor against the drawn one, also after the cursor moved out of view."""
        edit = urwid.Edit("", "\n".join(f"line{index:02}" for index in range(20)), multiline=True)
        edit.set_edit_pos(0)
        listbox = urwid.ListBox([urwid.BoxAdapter(urwid.ScrollBar(urwid.Scrollable(edit)), 3)])
        size = (11, 3)
        listbox.render(size, True)
        edit.set_edit_pos(len(edit.edit_text))
        self.assertEqual((6, 2), listbox.render(size, True).cursor)

    def test_cursor_column_kept_moving_into_it(self) -> None:
        """Moving down from an Edit above keeps the screen column, on the first row of the view."""
        for (side, edit_col), drawn_focused in itertools.product((("right", 4), ("left", 3)), (True, False)):
            with self.subTest(side=side, drawn_focused=drawn_focused):
                # Not drawn focused, the cursor at the end of the text was never shown and is not followed.
                edit = urwid.Edit("", "\n".join(f"line{index:02}" for index in range(20)), multiline=True)
                if drawn_focused:
                    edit.set_edit_pos(0)
                scrollable = urwid.Scrollable(edit)
                bar = urwid.ScrollBar(scrollable, side=side)
                pile = urwid.Pile([(urwid.PACK, urwid.Edit("", "0123456789", edit_pos=4)), (3, bar)])
                size = (11, 4)
                pile.focus_position = int(drawn_focused)
                pile.render(size, True)
                scrollable.set_scrollpos(5)
                pile.render(size, True)
                pile.focus_position = 0

                self.assertIsNone(pile.keypress(size, "down"))
                self.assertEqual(1, pile.focus_position)
                self.assertEqual(5 * len("line00\n") + edit_col, edit.edit_pos)
                self.assertEqual((4, 1), pile.render(size, True).cursor)
                self.assertEqual(5, scrollable.get_scrollpos())

    def test_scrollbar_cursor_columns(self) -> None:
        """A left scrollbar shifts integer columns, clamps one over the bar, and passes "left"/"right" through."""
        edit = urwid.Edit("", "\n".join(f"line{index:02}" for index in range(20)), multiline=True)
        edit.set_edit_pos(2)
        bar = urwid.ScrollBar(urwid.Scrollable(edit), side="left")
        size = (11, 3)
        bar.render(size, True)
        self.assertEqual(3, bar.get_pref_col(size))
        for col, edit_pos in ((0, 0), (5, 4), ("right", 6), ("left", 0)):
            with self.subTest(col=col):
                self.assertTrue(bar.move_cursor_to_coords(size, col, 0))
                self.assertEqual(edit_pos, edit.edit_pos)

    def test_keypress_forwarded_without_get_cursor_coords(self):
        """force_forward_keypress works with a widget that has no get_cursor_coords method,
        and an unhandled forwarded key falls through to Scrollable's own scroll handling.
        """

        class NoCursorCoordsWidget:
            def sizing(self):
                return frozenset((urwid.FLOW,))

            def selectable(self):
                return True

            def rows(self, size, focus=False):
                return 20

            def render(self, size, focus=False):
                return urwid.SolidCanvas(" ", size[0], 20)

            def keypress(self, size, key):
                return key  # never handles anything

        with self.assertWarns(DeprecationWarning):
            widget = urwid.Scrollable(NoCursorCoordsWidget(), force_forward_keypress=True)
        size = (10, 3)

        widget.render(size, True)
        self.assertEqual(0, widget.get_scrollpos())

        widget.keypress(size, "down")
        widget.render(size, True)

        self.assertGreater(widget.get_scrollpos(), 0)

    def test_mouse_event_without_ow_support(self):
        class NoMouseWidget:
            def sizing(self):
                return frozenset((urwid.FLOW,))

            def selectable(self):
                return False

            def render(self, size, focus=False):
                return urwid.SolidCanvas(" ", size[0], 1)

            def keypress(self, size, key):
                return key

        with self.assertWarns(DeprecationWarning):
            widget = urwid.Scrollable(NoMouseWidget())

        self.assertFalse(widget.mouse_event((10, 3), "mouse press", 1, 0, 0, False))

    def test_get_original_widget_size_raises_for_unsupported_sizing(self):
        class MutableSizingText(urwid.Text):
            forced_sizing: frozenset | None = None

            def sizing(self):
                if self.forced_sizing is not None:
                    return self.forced_sizing
                return super().sizing()

        inner = MutableSizingText("hi")
        widget = urwid.Scrollable(inner)
        inner.forced_sizing = frozenset()

        with self.assertRaises(ScrollableError):
            widget.render((10, 3))

    def test_rows_max_raises_for_unsupported_sizing(self):
        """rows_max() raises ScrollableError for a wrapped widget that stops reporting FLOW or FIXED."""

        # Reporting FLOW only for the construction check lets the Scrollable be built around the widget.
        class TwoStageSizingText(urwid.Text):
            def __init__(self, markup):
                super().__init__(markup)
                self.calls = 0

            def sizing(self):
                self.calls += 1
                if self.calls <= 1:
                    return frozenset((urwid.FLOW,))
                return frozenset()

        inner = TwoStageSizingText("hi")
        widget = urwid.Scrollable(inner)

        with self.assertRaises(ScrollableError):
            widget.rows_max((10, 3))

    def test_rows_max_flow_widget(self):
        # Edit is FLOW-only (unlike Text, which is also FIXED), so this exercises the
        # `Sizing.FLOW in sizing` branch of rows_max() rather than the `Sizing.FIXED` one.
        widget = urwid.Scrollable(urwid.Edit("", "a\nb\nc", multiline=True))

        self.assertEqual(3, widget.rows_max((10, 2)))
        self.assertEqual(3, widget.rows_max())  # cached value, no size given

    def test_mouse_event_row(self) -> None:
        """A click reaches the row drawn under it.

        The row is moved by the scroll position, but not while the content fits.
        """
        size = (5, 3)
        for position, expected in ((1, [(0, 1)]), (-1, [(0, 2)])):  # -1 shows the last 3 of the 5 rows
            with self.subTest(position=position):
                content = ColumnRecorder("\n".join("abcde"))
                widget = urwid.Scrollable(content)
                widget.set_scrollpos(position)
                widget.render(size)
                urwid.testing.click(widget, size, 0, 0)
                self.assertEqual(expected, content.seen)

                # The position is kept while the content fits, and the content is drawn from its first row.
                content.set_text("a\nb")
                self.assertEqual(["a    ", "b    ", "     "], urwid.testing.render_text(widget, size))
                content.seen.clear()
                urwid.testing.click(widget, size, 0, 1)
                self.assertEqual([(0, 1)], content.seen)


class TestScrollableFlow(unittest.TestCase):
    """Scrollable at a flow size, and its FLOW sizing with flow set."""

    TEXT = "one two three four five six"

    def test_sizing(self) -> None:
        """FLOW is reported with flow set around a FLOW widget, and BOX only otherwise."""
        box = frozenset((urwid.BOX,))
        for name, widget, expected in (
            ("flow text", urwid.Scrollable(urwid.Text("a"), flow=True), frozenset((urwid.BOX, urwid.FLOW))),
            ("box text", urwid.Scrollable(urwid.Text("a")), box),
            ("flow set to a false value", urwid.Scrollable(urwid.Text("a"), flow=0), box),  # type: ignore[arg-type]
        ):
            with self.subTest(name):
                self.assertEqual(expected, widget.sizing())

        widget = urwid.Scrollable(urwid.Text("a"))
        widget.flow = True
        self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), widget.sizing())

    def test_flow_needs_a_flow_widget(self) -> None:
        """flow=True needs a FLOW widget.

        It is refused around a FIXED-only widget, and FLOW is not reported once one replaces the content.
        """
        with self.assertRaises(ValueError):
            urwid.Scrollable(urwid.BigText("1", urwid.HalfBlock5x4Font()), flow=True)

        widget = urwid.Scrollable(urwid.Text("a"), flow=True)
        widget.original_widget = urwid.BigText("1", urwid.HalfBlock5x4Font())
        self.assertEqual(frozenset((urwid.BOX,)), widget.sizing())
        with self.assertRaises(ScrollableError):
            widget.rows((10,))

    def test_rows_and_render(self) -> None:
        """A flow render shows all the rows of the content, with or without flow set."""
        for flow in (True, False):
            with self.subTest(flow=flow):
                widget = urwid.Scrollable(urwid.Text(self.TEXT), flow=flow)
                self.assertEqual(3, widget.rows((10,)))
                self.assertEqual(
                    ["one two   ", "three four", "five six  "],
                    urwid.testing.render_text(widget, (10,)),
                )
                urwid.testing.check_flow_sizing(widget, cols=10)

    def test_check_sizing(self) -> None:
        """Every sizing mode renders the size it reports, around a Text and around an Edit."""
        urwid.testing.check_sizing(urwid.Scrollable(urwid.Text(self.TEXT), flow=True), cols=10, rows=2)
        urwid.testing.check_sizing(urwid.Scrollable(urwid.Edit("> ", self.TEXT), flow=True), cols=10, rows=2)

    def test_box_size_still_scrolls(self) -> None:
        """With flow set, a box size smaller than the content scrolls by keys as without it."""
        widget = urwid.Scrollable(urwid.Text(self.TEXT), flow=True)
        size = (10, 2)
        self.assertEqual(["one two   ", "three four"], urwid.testing.render_text(widget, size))
        self.assertEqual([], urwid.testing.press(widget, size, "down"))
        self.assertEqual(["three four", "five six  "], urwid.testing.render_text(widget, size))
        self.assertEqual(["one two   ", "three four", "five six  "], urwid.testing.render_text(widget, (10,)))
        self.assertEqual(["three four", "five six  "], urwid.testing.render_text(widget, size))

    def test_mouse_event_at_a_flow_size(self) -> None:
        """A click at a flow size reaches the row drawn under it, whatever the scroll position."""
        content = ColumnRecorder(self.TEXT)
        widget = urwid.Scrollable(content, flow=True)
        widget.set_scrollpos(2)
        widget.render((10, 1))
        widget.render((10,))
        urwid.testing.click(widget, (10,), 0, 1)
        self.assertEqual([(0, 1)], content.seen)


class FixedLines(urwid.Widget):
    """A FIXED widget of text lines with an optional cursor, drawn only with focus.

    It handles only the keys of *cursor_keys*, each by moving the cursor to its column and row.
    It records the position of every mouse event and of every cursor move it gets,
    and leaves the mouse events unhandled.
    """

    _sizing = frozenset((urwid.FIXED,))

    def __init__(
        self,
        *lines: str,
        cursor: tuple[int, int] | None = None,
        pref_col: int | None = None,
        cursor_keys: dict[str, tuple[int, int]] | None = None,
    ) -> None:
        super().__init__()
        self.lines = lines
        self.cursor = cursor
        self.pref_col = pref_col
        self.cursor_keys = cursor_keys or {}
        self.seen: list[tuple[str, int, int, int]] = []
        self.moved_to: list[tuple[int | str, int]] = []

    def selectable(self) -> bool:
        return True

    def pack(self, size: tuple[()] = (), focus: bool = False) -> tuple[int, int]:
        return max(len(line) for line in self.lines), len(self.lines)

    def render(self, size: tuple[()], focus: bool = False) -> urwid.TextCanvas:
        cols, _rows = self.pack()
        return urwid.TextCanvas(
            [line.ljust(cols).encode() for line in self.lines],
            cursor=self.cursor if focus else None,
            maxcol=cols,
        )

    def keypress(self, size: tuple[()], key: str) -> str | None:
        if key in self.cursor_keys:
            self.cursor = self.cursor_keys[key]
            self._invalidate()
            return None
        return key

    def mouse_event(
        self,
        size: tuple[()],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool:
        self.seen.append((event, button, col, row))
        return False

    def get_cursor_coords(self, size: tuple[()]) -> tuple[int, int] | None:
        return self.cursor

    def get_pref_col(self, size: tuple[()]) -> int | None:
        return self.pref_col

    def move_cursor_to_coords(self, size: tuple[()], col: int | str, row: int) -> bool:
        self.moved_to.append((col, row))
        return True


class TestScrollableHorizontal(unittest.TestCase):
    """Scrollable scrolling a FIXED widget wider than the view sideways."""

    LINE = "0123456789abcdefghij"  # 20 columns
    SIZE = (8, 1)

    def scrollable(self, **kwargs: typing.Any) -> tuple[urwid.Scrollable, FixedLines]:
        content = FixedLines(self.LINE, **kwargs)
        return urwid.Scrollable(content), content

    def test_protocol_before_and_after_render(self) -> None:
        """The protocol answers from the size alone; set_hscrollpos limits the position to the content."""
        widget, _content = self.scrollable()
        self.assertIsInstance(widget, urwid.widget.scrollable.SupportsHorizontalScroll)
        self.assertEqual(20, widget.cols_max(self.SIZE))
        self.assertEqual((0, 8), widget.hscroll_viewport(self.SIZE))
        self.assertEqual(0, widget.get_hscrollpos(self.SIZE))
        for position, expected, text in (
            (5, 5, "56789abc"),
            (100, 12, "cdefghij"),
            (-3, 0, "01234567"),
        ):
            with self.subTest(position=position):
                widget.set_hscrollpos(self.SIZE, position)
                self.assertEqual(expected, widget.get_hscrollpos(self.SIZE))
                self.assertEqual((text,), widget.render(self.SIZE).decoded_text)

    def test_content_that_fits_does_not_scroll(self) -> None:
        """A FIXED widget as wide as the view, and a FLOW widget at any width, keep column 0 and return the keys."""
        for content, size in (
            (FixedLines("01234567"), (8, 1)),
            (urwid.Text(self.LINE), (8, 3)),
            (urwid.GridFlow([], cell_width=1, h_sep=3, v_sep=1, align="left"), (8, 3)),
        ):
            with self.subTest(content=content):
                widget = urwid.Scrollable(content)
                self.assertEqual(8, widget.cols_max(size))
                widget.set_hscrollpos(size, 3)
                self.assertEqual(0, widget.get_hscrollpos(size))
                self.assertEqual("right", widget.keypress(size, "right"))
                self.assertEqual("left", widget.keypress(size, "left"))

    def test_left_and_right_keys(self) -> None:
        """Left and right scroll by a column, and are returned at the end of the content."""
        widget, _content = self.scrollable()
        self.assertEqual("left", widget.keypress(self.SIZE, "left"))
        self.assertIsNone(widget.keypress(self.SIZE, "right"))
        self.assertEqual(("12345678",), widget.render(self.SIZE).decoded_text)
        widget.set_hscrollpos(self.SIZE, 12)
        self.assertEqual("right", widget.keypress(self.SIZE, "right"))
        self.assertIsNone(widget.keypress(self.SIZE, "left"))
        self.assertEqual(("bcdefghi",), widget.render(self.SIZE).decoded_text)

    def test_keys_leave_a_scrollable_in_columns_at_the_end(self) -> None:
        """Columns moves the focus on the key the Scrollable returns at the end of the content."""
        widget, _content = self.scrollable()
        columns = urwid.Columns([(8, urwid.BoxAdapter(widget, 1)), urwid.Edit()])
        size = (20,)
        widget.set_hscrollpos(self.SIZE, 11)
        self.assertIsNone(columns.keypress(size, "right"))
        self.assertEqual(0, columns.focus_position)
        self.assertIsNone(columns.keypress(size, "right"))
        self.assertEqual(1, columns.focus_position)

    def test_wheel(self) -> None:
        """The horizontal wheel and the vertical wheel with shift scroll by a column, until the end."""
        for event, button, start, expected in (
            ("mouse press", urwid.MouseButton.WHEEL_RIGHT, 0, 1),
            ("mouse press", urwid.MouseButton.WHEEL_LEFT, 5, 4),
            ("shift mouse press", urwid.MouseButton.WHEEL_DOWN, 0, 1),
            ("shift mouse press", urwid.MouseButton.WHEEL_UP, 5, 4),
        ):
            with self.subTest(event=event, button=button):
                widget, content = self.scrollable()
                widget.set_hscrollpos(self.SIZE, start)
                self.assertTrue(widget.mouse_event(self.SIZE, event, button, 0, 0, True))
                self.assertEqual(expected, widget.get_hscrollpos(self.SIZE))
                self.assertEqual([], content.seen)
        widget, content = self.scrollable()
        self.assertFalse(widget.mouse_event(self.SIZE, "mouse press", urwid.MouseButton.WHEEL_LEFT, 0, 0, True))
        self.assertEqual([], content.seen)

    def test_wheel_reaches_content_that_fits(self) -> None:
        """While the content fits, the wheel goes to the wrapped widget as any other event."""
        content = FixedLines("0123")
        widget = urwid.Scrollable(content)
        widget.mouse_event(self.SIZE, "mouse press", urwid.MouseButton.WHEEL_RIGHT, 2, 0, True)
        widget.mouse_event(self.SIZE, "shift mouse press", urwid.MouseButton.WHEEL_DOWN, 2, 0, True)
        self.assertEqual(
            [
                ("mouse press", urwid.MouseButton.WHEEL_RIGHT, 2, 0),
                ("shift mouse press", urwid.MouseButton.WHEEL_DOWN, 2, 0),
            ],
            content.seen,
        )

    def test_mouse_column(self) -> None:
        """Other mouse events reach the wrapped widget at the content column under the pointer."""
        widget, content = self.scrollable()
        widget.set_hscrollpos(self.SIZE, 5)
        widget.render(self.SIZE)
        urwid.testing.click(widget, self.SIZE, 2, 0)
        self.assertEqual(("mouse press", 1, 7, 0), content.seen[0])

    def test_cursor(self) -> None:
        """A cursor that moved is scrolled into view, and the cursor methods use view columns."""
        widget, content = self.scrollable(cursor=(15, 0), pref_col=15)
        canvas = widget.render(self.SIZE, focus=True)
        self.assertEqual(("89abcdef",), canvas.decoded_text)
        self.assertEqual((7, 0), canvas.cursor)
        self.assertEqual((7, 0), widget.get_cursor_coords(self.SIZE))
        self.assertEqual(7, widget.get_pref_col(self.SIZE))
        widget.move_cursor_to_coords(self.SIZE, 2, 0)
        widget.move_cursor_to_coords(self.SIZE, "left", 0)
        self.assertEqual([(10, 0), ("left", 0)], content.moved_to)
        # a cursor that stays where it was lets the view scroll away from it
        self.assertIsNone(widget.keypress(self.SIZE, "right"))
        self.assertEqual((6, 0), widget.get_cursor_coords(self.SIZE))
        canvas = widget.render(self.SIZE, focus=True)
        self.assertEqual(("9abcdefg",), canvas.decoded_text)
        self.assertEqual((6, 0), canvas.cursor)
        widget.set_hscrollpos(self.SIZE, 0)
        canvas = widget.render(self.SIZE, focus=True)
        self.assertIsNone(canvas.cursor)
        self.assertIsNone(widget.get_cursor_coords(self.SIZE))

    def test_cursor_moved_left_of_the_view(self) -> None:
        """A cursor moved left of a scrolled view brings the view back to it."""
        widget, _content = self.scrollable(cursor=(15, 0), cursor_keys={"x": (2, 0)})
        widget.render(self.SIZE, focus=True)
        self.assertIsNone(widget.keypress(self.SIZE, "x"))
        canvas = widget.render(self.SIZE, focus=True)
        self.assertEqual(("23456789",), canvas.decoded_text)
        self.assertEqual((0, 0), canvas.cursor)

    def test_key_the_moved_cursor_would_undo_is_returned(self) -> None:
        """Right is returned when a cursor moved by an earlier key keeps the view where it is."""
        widget, _content = self.scrollable(cursor=(15, 0), cursor_keys={"x": (8, 0)})
        self.assertEqual(("89abcdef",), widget.render(self.SIZE, focus=True).decoded_text)
        self.assertIsNone(widget.keypress(self.SIZE, "x"))
        self.assertEqual("right", widget.keypress(self.SIZE, "right"))
        self.assertEqual(8, widget.get_hscrollpos(self.SIZE, focus=True))
        self.assertEqual(("89abcdef",), widget.render(self.SIZE, focus=True).decoded_text)

    def test_unfocused_view_ignores_the_cursor(self) -> None:
        """Without focus the cursor is not drawn, so the bar and the wheel follow the view, not the cursor."""
        widget, _content = self.scrollable(cursor=(15, 0))
        bar = urwid.HorizontalScrollBar(widget, "#", ".")
        bar_size = (8, 2)
        self.assertEqual(("01234567", "###....."), bar.render(bar_size).decoded_text)
        self.assertFalse(widget.mouse_event(self.SIZE, "mouse press", urwid.MouseButton.WHEEL_LEFT, 0, 0, False))
        self.assertEqual(("01234567", "###....."), bar.render(bar_size).decoded_text)

    def test_in_a_horizontal_scroll_bar(self) -> None:
        """A HorizontalScrollBar draws the position, steps on its markers and scrolls on a thumb drag."""
        widget, _content = self.scrollable()
        bar = urwid.HorizontalScrollBar(widget, "#", ".", end_markers=("<", ">"))
        bar_size = (8, 2)
        self.assertEqual(("01234567", "<##....>"), bar.render(bar_size).decoded_text)
        self.assertTrue(bar.mouse_event(bar_size, "mouse press", 1, 7, 1, False))
        self.assertEqual(1, widget.get_hscrollpos(self.SIZE))
        self.assertTrue(bar.mouse_event(bar_size, "mouse press", 1, 6, 1, False))
        self.assertTrue(bar.mouse_event(bar_size, "mouse release", 1, 6, 1, False))
        self.assertEqual(12, widget.get_hscrollpos(self.SIZE))
        self.assertEqual(("cdefghij", "<....##>"), bar.render(bar_size).decoded_text)


class TestScrollableNaturalWidth(unittest.TestCase):
    """Scrollable(natural_width=True) renders a FLOW widget at its pack(()) width and scrolls it sideways."""

    def test_long_lines_scroll_instead_of_wrapping(self) -> None:
        """A Text keeps its lines and scrolls; without the option it wraps at the view width."""
        text = "first line is long\nshort"
        wrapped = urwid.Scrollable(urwid.Text(text))
        self.assertEqual(8, wrapped.cols_max((8, 3)))
        self.assertEqual(("first   ", "line is ", "long    "), wrapped.render((8, 3)).decoded_text)
        widget = urwid.Scrollable(urwid.Text(text), natural_width=True)
        size = (8, 3)
        self.assertEqual(18, widget.cols_max(size))
        self.assertEqual(2, widget.rows_max(size))
        self.assertEqual(("first li", "short   ", "        "), widget.render(size).decoded_text)
        self.assertIsNone(widget.keypress(size, "right"))
        self.assertEqual(("irst lin", "hort    ", "        "), widget.render(size).decoded_text)

    def test_content_narrower_than_the_view_fills_it(self) -> None:
        """The wrapped widget gets at least the view width, so it is laid out as it is without the option."""
        widget = urwid.Scrollable(urwid.Text("ab", align="right"), natural_width=True)
        self.assertEqual(6, widget.cols_max((6, 1)))
        self.assertEqual(("    ab",), widget.render((6, 1)).decoded_text)

    def test_edit_grows_and_the_view_follows_its_cursor(self) -> None:
        """Typing past the view widens the content, and the cursor stays in view after the text."""
        edit = urwid.Edit("> ", "hello")
        widget = urwid.Scrollable(edit, natural_width=True)
        size = (5, 1)
        canvas = widget.render(size, focus=True)
        self.assertEqual(8, widget.cols_max(size))
        self.assertEqual(("ello ",), canvas.decoded_text)
        self.assertEqual((4, 0), canvas.cursor)
        for key in "xyz":
            self.assertIsNone(widget.keypress(size, key))
        canvas = widget.render(size, focus=True)
        self.assertEqual(11, widget.cols_max(size))
        self.assertEqual(("oxyz ",), canvas.decoded_text)
        self.assertEqual((4, 0), canvas.cursor)
        self.assertEqual("helloxyz", edit.edit_text)

    def test_flow_size(self) -> None:
        """At a flow size the Scrollable takes the rows of the natural width, not of the view width."""
        widget = urwid.Scrollable(urwid.Text("first line is long\nshort"), flow=True, natural_width=True)
        self.assertEqual(2, widget.rows((8,)))
        self.assertEqual(("first li", "short   "), widget.render((8,)).decoded_text)

    def test_widget_without_a_natural_width(self) -> None:
        """A FLOW-only widget whose pack(()) raises makes the Scrollable raise ScrollableError."""

        class FlowOnly(urwid.Widget):
            _sizing = frozenset((urwid.FLOW,))

            def rows(self, size: tuple[int], focus: bool = False) -> int:
                return 1

            def render(self, size: tuple[int], focus: bool = False) -> urwid.Canvas:
                return urwid.SolidCanvas("x", size[0], 1)

        widget = urwid.Scrollable(FlowOnly(), natural_width=True)
        with self.assertRaises(ScrollableError):
            widget.render((5, 2))
        widget.natural_width = False
        self.assertEqual(("xxxxx", "     "), widget.render((5, 2)).decoded_text)


class TestScrollBarScrollable(unittest.TestCase):
    def test_degenerate_sizes(self):
        """The canvas has the requested size, including no rows, whether or not the scrollbar is drawn."""
        for wrapped, side, visible, end_markers in itertools.product(
            ("Scrollable", "ListBox"),
            ("right", "left"),
            (None, True, False),
            (None, ("^", "v")),
        ):
            with self.subTest(wrapped=wrapped, side=side, visible=visible, end_markers=end_markers):
                texts = [urwid.Text("x") for _ in range(30)]
                body = urwid.Scrollable(urwid.Pile(texts)) if wrapped == "Scrollable" else urwid.ListBox(texts)
                widget = urwid.ScrollBar(body, side=side, visible=visible, end_markers=end_markers)
                urwid.testing.check_box_sizing(widget)

    def test_basic(self):
        """Test basic init and scroll.

        Unlike `Scrollable`, `ScrollBar` can be also scrolled with a mouse wheel.
        """
        long_content = urwid.Text(LGPL_HEADER)
        reduced_size = (40, 5)
        widget = urwid.ScrollBar(urwid.Scrollable(long_content))

        self.assertEqual(frozenset((urwid.BOX,)), widget.sizing())

        top_position_rendered = (
            "                                       █",
            "Copyright (C) <year>  <name of author>  ",
            "                                        ",
            "This library is free software; you can  ",
            "redistribute it and/or                  ",
        )
        pos_1_down_rendered = (
            "Copyright (C) <year>  <name of author>  ",
            "                                       █",
            "This library is free software; you can  ",
            "redistribute it and/or                  ",
            "modify it under the terms of the GNU    ",
        )

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "down")

        self.assertEqual(pos_1_down_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "up")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "page down")

        self.assertEqual(
            (
                "redistribute it and/or                  ",
                "modify it under the terms of the GNU   █",
                "Lesser General Public                   ",
                "License as published by the Free        ",
                "Software Foundation; either             ",
            ),
            widget.render(reduced_size).decoded_text,
        )

        widget.keypress(reduced_size, "page up")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "end")

        self.assertEqual(
            (
                "not, write to the Free Software         ",
                "Foundation, Inc., 51 Franklin Street,   ",
                "Fifth Floor, Boston, MA  02110-1301     ",
                "USA                                     ",
                "                                       █",
            ),
            widget.render(reduced_size).decoded_text,
        )

        widget.keypress(reduced_size, "home")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 5, 1, 1, False))

        self.assertEqual(pos_1_down_rendered, widget.render(reduced_size).decoded_text)

        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 4, 1, 1, False))

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

    def test_mouse_left_click_scrollbar(self):
        """Left click on the rendered scrollbar jumps to the clicked position, also through a decoration."""
        reduced_size = (3, 5)
        scrollbar_col = reduced_size[0] - 1  # right side scrollbar
        for wrapped in (lambda w: w, trivial_AttrMap):
            with self.subTest(wrapped=wrapped):
                content = urwid.Text("\n".join(string.ascii_letters))  # 52 single-char lines
                scrollable = urwid.Scrollable(content)
                widget = urwid.ScrollBar(wrapped(scrollable))

                self.assertEqual(0, scrollable.get_scrollpos())

                # posmax == 52 - 5 == 47, thumb_length == 1, thumb travel == 5 - 1 == 4.
                # Clicking the bottom row moves past the end and is clamped to posmax.
                self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 4, False))
                self.assertEqual(47, scrollable.get_scrollpos())

                # Clicking the top row scrolls back to the top.
                self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 0, False))
                self.assertEqual(0, scrollable.get_scrollpos())

                # Intermediate rows map to the position whose thumb is drawn on the clicked row,
                # nearest to row * posmax / travel: 35 would draw the thumb on row 2, so row 3 gets 36.
                self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 1, False))
                self.assertEqual(12, scrollable.get_scrollpos())

                self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 3, False))
                self.assertEqual(36, scrollable.get_scrollpos())
                self.assertEqual("█", widget.render(reduced_size).text[3].decode()[-1])

    def test_thumb_drawn_on_clicked_row(self):
        """The position chosen for a row draws the thumb on that row, also where float truncation lowers it."""
        for row, posmax, thumb_travel in ((3, 47, 4), (14, 55, 55), (15, 44, 22)):
            with self.subTest(row=row, posmax=posmax, thumb_travel=thumb_travel):
                self.assertEqual(
                    row, _thumb_offset(_pos_at_thumb_offset(row, posmax, thumb_travel), posmax, thumb_travel)
                )

    def test_thumb_rows_for_every_position(self) -> None:
        """The thumb rows follow one rounding rule at every bar height, content length and position."""
        marker_min_rows = 4  # end markers are drawn only when they leave a track of at least 2 rows
        for maxrow, end_markers in itertools.product(range(1, 9), (None, ("^", "v"))):
            for content_rows in range(1, maxrow + 9):
                scrollable = urwid.Scrollable(urwid.Text("\n".join("x" * content_rows)))
                widget = urwid.ScrollBar(scrollable, "#", ".", visible=True, end_markers=end_markers)
                markers = end_markers is not None and maxrow >= marker_min_rows
                track = maxrow - 2 * markers
                length = min(track, max(1, round(min(1.0, maxrow / content_rows) * track)))
                posmax = max(0, content_rows - maxrow)
                for pos in range(posmax + 1):
                    with self.subTest(maxrow=maxrow, end_markers=end_markers, content_rows=content_rows, pos=pos):
                        scrollable.set_scrollpos(pos)
                        weight = pos / max(1, posmax)
                        offset = int((track - length) * weight)
                        if offset == 0 and weight > 0:
                            offset = min(1, track - length)
                        bar = "." * offset + "#" * length + "." * (track - length - offset)
                        if markers:
                            bar = f"^{bar}v"
                        rendered = "".join(line.decode()[-1] for line in widget.render((2, maxrow)).text)
                        self.assertEqual(bar, rendered)

    def test_thumb_extent_reserve(self) -> None:
        """Reserved track cells shorten the thumb so it can move, but never below one cell of a track that has one."""
        for share, pos, posmax, track_length, reserve, expected in (
            (0.8, 0, 1, 2, 0, (0, 2)),
            (0.8, 0, 1, 2, 1, (0, 1)),
            (0.8, 1, 1, 2, 1, (1, 1)),
            (0.5, 2, 3, 2, 2, (1, 1)),
            (0.5, 0, 3, 1, 2, (0, 1)),
            (0.5, 0, 3, 0, 1, (0, 0)),
        ):
            with self.subTest(share=share, pos=pos, posmax=posmax, track_length=track_length, reserve=reserve):
                self.assertEqual(expected, _thumb_extent(share, pos, posmax, track_length, reserve=reserve))

    def test_mouse_left_click_content_ignored(self):
        """Left click outside of the scrollbar columns does not scroll."""
        content = urwid.Text("\n".join(string.ascii_letters))
        reduced_size = (3, 5)
        widget = urwid.ScrollBar(urwid.Scrollable(content))
        scrollable = widget.original_widget

        self.assertEqual(0, scrollable.get_scrollpos())

        # Column 0 belongs to the wrapped content, not the scrollbar.
        self.assertFalse(widget.mouse_event(reduced_size, "mouse press", 1, 0, 4, False))
        self.assertEqual(0, scrollable.get_scrollpos())

    def test_mouse_left_click_left_side_scrollbar(self):
        """Left click detection honours a left-aligned scrollbar."""
        content = urwid.Text("\n".join(string.ascii_letters))
        reduced_size = (3, 5)
        widget = urwid.ScrollBar(urwid.Scrollable(content), side="left")
        scrollable = widget.original_widget

        self.assertEqual(0, scrollable.get_scrollpos())

        # The scrollbar occupies column 0 when aligned to the left.
        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, 0, 4, False))
        self.assertEqual(47, scrollable.get_scrollpos())

        # A click on the content columns is ignored.
        self.assertFalse(widget.mouse_event(reduced_size, "mouse press", 1, 1, 0, False))
        self.assertEqual(47, scrollable.get_scrollpos())

    def test_mouse_left_click_without_scrollbar(self):
        """Without a rendered scrollbar a left click is not handled."""
        content = urwid.Text("a\nb")  # fits into the available height
        reduced_size = (3, 5)
        widget = urwid.ScrollBar(urwid.Scrollable(content))
        scrollable = widget.original_widget

        self.assertFalse(widget.mouse_event(reduced_size, "mouse press", 1, 2, 2, False))
        self.assertEqual(0, scrollable.get_scrollpos())

    def test_mouse_left_click_scrollbar_over_selectable_content(self):
        """The scrollbar keeps its columns even when the wrapped widget consumes every click."""
        clicked: list[int] = []
        buttons = []
        for index in range(20):
            button = urwid.Button(f"b{index}")
            urwid.connect_signal(button, "click", lambda _button, idx=index: clicked.append(idx))
            buttons.append(button)

        reduced_size = (14, 5)
        widget = urwid.ScrollBar(urwid.Scrollable(urwid.Pile(buttons)))
        scrollable = widget.original_widget
        scrollbar_col = reduced_size[0] - 1

        widget.render(reduced_size, True)
        self.assertEqual(0, scrollable.get_scrollpos())

        # Button.mouse_event answers any left press without looking at the column,
        # so delegating first would turn a click on the scrollbar into a button press.
        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 4, True))
        self.assertEqual([], clicked)
        self.assertEqual(15, scrollable.get_scrollpos())

        # A click on the content columns still reaches the buttons.
        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, 2, 0, True))
        self.assertEqual([15], clicked)

    def test_mouse_left_click_left_side_scrollbar_over_selectable_content(self):
        """The same protection applies to a left-aligned scrollbar."""
        clicked: list[int] = []
        buttons = []
        for index in range(20):
            button = urwid.Button(f"b{index}")
            urwid.connect_signal(button, "click", lambda _button, idx=index: clicked.append(idx))
            buttons.append(button)

        reduced_size = (14, 5)
        widget = urwid.ScrollBar(urwid.Scrollable(urwid.Pile(buttons)), side="left")
        scrollable = widget.original_widget

        widget.render(reduced_size, True)
        self.assertEqual(0, scrollable.get_scrollpos())

        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, 0, 4, True))
        self.assertEqual([], clicked)
        self.assertEqual(15, scrollable.get_scrollpos())

    def test_mouse_event_translates_column_for_left_side_scrollbar(self):
        """A left-aligned scrollbar shifts the wrapped widget, so the column has to be shifted back."""
        content = ColumnRecorder("\n".join(f"line{index}" for index in range(20)))
        reduced_size = (10, 5)
        widget = urwid.ScrollBar(urwid.Scrollable(content), side="left")
        sb_width = widget.scrollbar_width

        widget.render(reduced_size, True)

        # Screen column ``sb_width`` is the first column the wrapped widget draws into.
        widget.mouse_event(reduced_size, "mouse press", 1, sb_width, 0, True)
        self.assertEqual([(0, 0)], content.seen)

        # The last screen column maps to the last column the wrapped widget owns.
        content.seen.clear()
        widget.mouse_event(reduced_size, "mouse press", 1, reduced_size[0] - 1, 0, True)
        self.assertEqual([(reduced_size[0] - 1 - sb_width, 0)], content.seen)

    def test_alt_symbols(self):
        long_content = urwid.Text(LGPL_HEADER)
        reduced_size = (40, 5)
        widget = urwid.ScrollBar(
            urwid.Scrollable(long_content),
            trough_char=urwid.ScrollBar.Symbols.LITE_SHADE,
        )

        self.assertEqual(
            (
                "                                       █",
                "Copyright (C) <year>  <name of author> ░",
                "                                       ░",
                "This library is free software; you can ░",
                "redistribute it and/or                 ░",
            ),
            widget.render(reduced_size).decoded_text,
        )

    def test_fixed(self):
        """Test with fixed wrapped widget."""
        widget = urwid.ScrollBar(
            urwid.Scrollable(urwid.BigText("1", urwid.HalfBlockHeavy6x5Font())),
            trough_char=urwid.ScrollBar.Symbols.LITE_SHADE,
            thumb_char=urwid.ScrollBar.Symbols.DARK_SHADE,
        )
        reduced_size = (8, 3)

        self.assertEqual(
            (
                " ▐█▌   ▓",
                " ▀█▌   ▓",
                "  █▌   ░",
            ),
            widget.render(reduced_size).decoded_text,
        )

        widget.keypress(reduced_size, "page down")

        self.assertEqual(
            (
                "  █▌   ░",
                "  █▌   ▓",
                " ███▌  ▓",
            ),
            widget.render(reduced_size).decoded_text,
        )

    def test_negative(self):
        with self.assertRaises(ValueError):
            urwid.ScrollBar(urwid.Text(" "))

        with self.assertRaises(TypeError):
            urwid.ScrollBar(urwid.SolidFill(" "))

    def test_no_scrollbar(self):
        """If widget fit without scroll - no scrollbar needed"""
        widget = urwid.ScrollBar(
            urwid.Scrollable(urwid.BigText("1", urwid.HalfBlockHeavy6x5Font())),
            trough_char=urwid.ScrollBar.Symbols.LITE_SHADE,
            thumb_char=urwid.ScrollBar.Symbols.DARK_SHADE,
        )
        reduced_size = (8, 5)
        self.assertEqual(
            (
                " ▐█▌    ",
                " ▀█▌    ",
                "  █▌    ",
                "  █▌    ",
                " ███▌   ",
            ),
            widget.render(reduced_size).decoded_text,
        )

    def test_visible(self):
        """With visible=True the scrollbar is drawn even if the widget fits without scroll."""
        widget = urwid.ScrollBar(
            urwid.Scrollable(urwid.BigText("1", urwid.HalfBlockHeavy6x5Font())),
            trough_char=urwid.ScrollBar.Symbols.LITE_SHADE,
            thumb_char=urwid.ScrollBar.Symbols.DARK_SHADE,
            visible=True,
        )
        self.assertTrue(widget.visible)
        reduced_size = (8, 6)
        self.assertEqual(
            (
                " ▐█▌   ▓",
                " ▀█▌   ▓",
                "  █▌   ▓",
                "  █▌   ▓",
                " ███▌  ▓",
                "       ▓",
            ),
            widget.render(reduced_size).decoded_text,
        )
        # The click lands on the scrollbar and keeps the only valid position
        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, 7, 3, True))
        self.assertEqual(0, widget.scrolling_base_widget.get_scrollpos(reduced_size))

        widget.visible = None
        self.assertEqual(
            (
                " ▐█▌    ",
                " ▀█▌    ",
                "  █▌    ",
                "  █▌    ",
                " ███▌   ",
                "        ",
            ),
            widget.render(reduced_size).decoded_text,
        )

    def test_invisible(self):
        """With visible=False no scrollbar is drawn, and the full-width widget still scrolls by keys and wheel."""
        lines = [f"line{index}" for index in range(20)]
        reduced_size = (8, 3)
        for name, content in (
            ("ListBox", lambda: urwid.ListBox(urwid.SimpleListWalker([urwid.Text(line) for line in lines]))),
            ("Scrollable", lambda: urwid.Scrollable(urwid.Text("\n".join(lines)))),
        ):
            with self.subTest(content=name):
                widget = urwid.ScrollBar(content(), visible=False)
                self.assertEqual(("line0   ", "line1   ", "line2   "), widget.render(reduced_size).decoded_text)

                widget.keypress(reduced_size, "page down")
                top = widget.render(reduced_size).decoded_text[0]
                self.assertNotEqual("line0   ", top)

                self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 5, reduced_size[0] - 1, 0, True))
                self.assertNotEqual(top, widget.render(reduced_size).decoded_text[0])
                self.assertEqual(8, len(widget.render(reduced_size).decoded_text[0]))

    def test_selectable(self):
        widget = urwid.ScrollBar(urwid.Scrollable(urwid.Text("hi")))
        self.assertTrue(widget.selectable())

    def test_delegate_selectable(self):
        """With ``delegate_selectable`` ScrollBar follows an empty ListBox; without it, it stays selectable."""
        walker = urwid.SimpleFocusListWalker([])
        listbox = urwid.ListBox(walker, focus_when_empty=False)
        self.assertTrue(urwid.ScrollBar(listbox).selectable())

        widget = urwid.ScrollBar(listbox, delegate_selectable=True)
        self.assertFalse(widget.selectable())
        walker.append(urwid.Text("a"))
        self.assertTrue(widget.selectable())

        widget.delegate_selectable = False
        walker.clear()
        self.assertTrue(widget.selectable())

    def test_scrollbar_side_property(self):
        widget = urwid.ScrollBar(urwid.Scrollable(urwid.Text("hi")))
        self.assertEqual("right", widget.scrollbar_side)

        widget.scrollbar_side = "left"
        self.assertEqual("left", widget.scrollbar_side)

        with self.assertRaises(ValueError):
            widget.scrollbar_side = "top"

    def test_scrolling_base_widget_missing(self):
        """The error names the innermost wrapped widget."""
        for wrapped in (lambda w: w, trivial_AttrMap):
            with self.subTest(wrapped=wrapped):
                text = urwid.Text("hi")
                widget = urwid.ScrollBar(urwid.Scrollable(urwid.Text("hi")))
                widget.original_widget = wrapped(text)  # no longer wraps anything SupportsScroll-compatible

                with self.assertRaises(ScrollableError) as ctx:
                    _ = widget.scrolling_base_widget
                self.assertEqual(f"Not compatible to be wrapped by ScrollBar: {text!r}", str(ctx.exception))

    def test_mouse_event_after_scrolling_base_widget_removed(self):
        """Without a scrollbar, mouse events still reach a replaced widget that cannot scroll."""
        widget = urwid.ScrollBar(urwid.Scrollable(urwid.Text("hi")), visible=False)
        content = ColumnRecorder("hi")
        widget.original_widget = content  # no longer wraps anything SupportsScroll-compatible

        for button in (1, 5):
            with self.subTest(button=button):
                content.seen.clear()
                self.assertFalse(widget.mouse_event((10, 3), "mouse press", button, 1, 0, True))
                self.assertEqual([(1, 0)], content.seen)

    @staticmethod
    def thumb_rows(widget: urwid.ScrollBar, size: tuple[int, int]) -> list[int]:
        """Return the rows of the thumb, drawn as ``#`` in the last column."""
        return [row for row, line in enumerate(widget.render(size).text) if line.decode()[-1] == "#"]

    def test_thumb_press_keeps_the_grab_offset(self) -> None:
        """A press on the thumb scrolls nothing, and a drag moves the thumb by the rows the pointer moved."""
        scrollable = urwid.Scrollable(urwid.Text("\n".join("x" * 20)))
        widget = urwid.ScrollBar(scrollable, "#", ".")
        size = (3, 10)
        self.assertEqual([0, 1, 2, 3, 4], self.thumb_rows(widget, size))  # posmax 10, thumb travel 5
        self.assertTrue(widget.mouse_event(size, "mouse press", 1, 2, 2, False))
        self.assertEqual(0, scrollable.get_scrollpos())
        self.assertTrue(widget.mouse_event(size, "mouse drag", 1, 2, 4, False))
        self.assertEqual([2, 3, 4, 5, 6], self.thumb_rows(widget, size))
        self.assertTrue(widget.mouse_event(size, "mouse drag", 1, 2, 3, False))
        self.assertEqual([1, 2, 3, 4, 5], self.thumb_rows(widget, size))
        widget.mouse_event(size, "mouse release", 0, 2, 3, False)  # the raw display reports no button
        self.assertEqual([1, 2, 3, 4, 5], self.thumb_rows(widget, size))

    def test_track_press_grabs_where_the_thumb_lands(self) -> None:
        """A press on the trough jumps, grabs the thumb where it lands under the pointer, and the drag keeps that grab."""
        scrollable = urwid.Scrollable(urwid.Text("\n".join("x" * 20)))
        widget = urwid.ScrollBar(scrollable, "#", ".")
        size = (3, 10)
        widget.render(size)
        scrollable.set_scrollpos(10)
        self.assertEqual([5, 6, 7, 8, 9], self.thumb_rows(widget, size))
        self.assertTrue(widget.mouse_event(size, "mouse press", 1, 2, 2, False))
        self.assertEqual([2, 3, 4, 5, 6], self.thumb_rows(widget, size))
        self.assertTrue(widget.mouse_event(size, "mouse drag", 1, 2, 1, False))
        self.assertEqual([1, 2, 3, 4, 5], self.thumb_rows(widget, size))
        # Near the end the thumb stops at the end of the trough, with the pointer on its fourth row.
        self.assertTrue(widget.mouse_event(size, "mouse release", 1, 2, 1, False))
        self.assertTrue(widget.mouse_event(size, "mouse press", 1, 2, 8, False))
        self.assertEqual(10, scrollable.get_scrollpos())
        self.assertTrue(widget.mouse_event(size, "mouse drag", 1, 2, 7, False))
        self.assertEqual([4, 5, 6, 7, 8], self.thumb_rows(widget, size))

    def test_stationary_thumb_click_keeps_the_position(self) -> None:
        """A click on the thumb row keeps a position the row would not map back to, also with a drag report there."""
        # 105 rows in 5: posmax 100, a thumb of 1 row with 4 rows of travel, drawn on row 1 at position 11,
        # and row 1 maps back to position 25.
        for drag in (False, True):
            with self.subTest(drag=drag):
                scrollable = urwid.Scrollable(urwid.Text("\n".join("x" * 105)))
                widget = urwid.ScrollBar(scrollable, "#", ".")
                size = (3, 5)
                scrollable.set_scrollpos(11)
                self.assertEqual([1], self.thumb_rows(widget, size))
                self.assertTrue(widget.mouse_event(size, "mouse press", 1, 2, 1, False))
                if drag:
                    self.assertTrue(widget.mouse_event(size, "mouse drag", 1, 2, 1, False))
                # curses reports the button of a release
                self.assertTrue(widget.mouse_event(size, "mouse release", 1, 2, 1, False))
                self.assertEqual(11, scrollable.get_scrollpos())

    def test_release_without_drag_finishes_the_drag(self) -> None:
        """A display that reports no drags moves the thumb on the release, by the rows the pointer moved."""
        scrollable = urwid.Scrollable(urwid.Text("\n".join("x" * 20)))
        widget = urwid.ScrollBar(scrollable, "#", ".")
        size = (3, 10)
        self.assertEqual([0, 1, 2, 3, 4], self.thumb_rows(widget, size))
        self.assertTrue(widget.mouse_event(size, "mouse press", 1, 2, 2, False))
        self.assertTrue(widget.mouse_event(size, "mouse release", 1, 2, 4, False))
        self.assertEqual([2, 3, 4, 5, 6], self.thumb_rows(widget, size))

    def test_thumb_press_keeps_the_listbox_focus(self) -> None:
        """With scroll_by_focus, a press on the thumb moves no focus, and a drag scrolls by the rows moved."""
        listbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text(str(index)) for index in range(20)]))
        widget = urwid.ScrollBar(listbox, "#", ".", scroll_by_focus=True)
        size = (3, 10)
        self.assertEqual([0, 1, 2, 3, 4], self.thumb_rows(widget, size))
        self.assertTrue(widget.mouse_event(size, "mouse press", 1, 2, 2, False))
        self.assertEqual(0, listbox.focus_position)
        self.assertTrue(widget.mouse_event(size, "mouse drag", 1, 2, 3, False))
        self.assertEqual([1, 2, 3, 4, 5], self.thumb_rows(widget, size))

    def test_wheel_step(self) -> None:
        """The wheel and an end marker scroll by wheel_step rows, and stop at the ends."""
        scrollable = urwid.Scrollable(urwid.Text("\n".join("x" * 12)))
        widget = urwid.ScrollBar(scrollable, end_markers=("^", "v"), wheel_step=3)
        size = (3, 5)  # posmax 7
        widget.render(size)
        self.assertTrue(widget.mouse_event(size, "mouse press", urwid.MouseButton.WHEEL_DOWN, 0, 2, False))
        self.assertEqual(3, scrollable.get_scrollpos())
        self.assertTrue(widget.mouse_event(size, "mouse press", 1, 2, 4, False))  # the down marker
        self.assertEqual(6, scrollable.get_scrollpos())
        self.assertTrue(widget.mouse_event(size, "mouse press", urwid.MouseButton.WHEEL_DOWN, 2, 2, False))
        self.assertEqual(7, scrollable.get_scrollpos())
        self.assertTrue(widget.mouse_event(size, "mouse press", 1, 2, 0, False))  # the up marker
        self.assertEqual(4, scrollable.get_scrollpos())

    def test_wheel_step_leaves_a_listbox_to_itself(self) -> None:
        """A ListBox scrolls itself on the wheel over the scrollbar, by its own step, whatever wheel_step is."""
        positions = []
        for wheel_step in (1, 3):
            listbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text(str(index)) for index in range(20)]))
            widget = urwid.ScrollBar(listbox, wheel_step=wheel_step)
            size = (3, 5)
            widget.render(size)
            self.assertTrue(widget.mouse_event(size, "mouse press", urwid.MouseButton.WHEEL_DOWN, 2, 2, False))
            positions.append(listbox.focus_position)
        self.assertEqual(positions[0], positions[1])

    def test_wheel_step_below_one(self) -> None:
        """A wheel step below 1 is rejected."""
        with self.assertRaises(ValueError):
            urwid.ScrollBar(urwid.Scrollable(urwid.Text("a")), wheel_step=0)

    def test_mouse_click_scrollbar_zero_thumb_travel(self):
        """When the thumb fills the whole trough, a click and its drag and release are handled and scroll nothing."""
        content = urwid.Text("a\nb\nc")
        widget = urwid.ScrollBar(urwid.Scrollable(content))
        scrollable = widget.original_widget
        size = (5, 1)

        scrollable.set_scrollpos(1)
        widget.render(size)
        layout = widget._scrollbar_layout(size, False)
        self.assertEqual(0, layout.thumb_travel)

        for event in ("mouse press", "mouse drag", "mouse release"):
            self.assertTrue(widget.mouse_event(size, event, 1, size[0] - 1, 0, False))
            self.assertEqual(1, scrollable.get_scrollpos())

    def test_mouse_wheel_on_scrollbar_column_still_scrolls(self):
        """A wheel event landing on the scrollbar's own column still scrolls the content."""
        content = urwid.Text("\n".join(string.ascii_letters))
        widget = urwid.ScrollBar(urwid.Scrollable(content))
        scrollable = widget.original_widget
        size = (5, 5)
        scrollbar_col = size[0] - 1

        scrollable.set_scrollpos(5)
        widget.render(size)

        self.assertTrue(widget.mouse_event(size, "mouse press", 4, scrollbar_col, 0, False))
        self.assertEqual(4, scrollable.get_scrollpos())

        self.assertTrue(widget.mouse_event(size, "mouse press", 5, scrollbar_col, 0, False))
        self.assertEqual(5, scrollable.get_scrollpos())

    def test_end_markers(self):
        """End markers take the first and the last row, and the one whose end is visible gets the dim attribute."""
        content = urwid.Text("\n".join(string.ascii_letters[:10]))
        widget = urwid.ScrollBar(urwid.Scrollable(content), end_markers=("^", "v"), marker_dim_attr="dim")
        scrollable = widget.original_widget
        size = (3, 5)

        canv = widget.render(size)
        self.assertEqual(("a ^", "b █", "c █", "d  ", "e v"), canv.decoded_text)
        self.assertEqual(["dim", None, None, None, None], [line[-1][0] for line in canv.content()])

        scrollable.set_scrollpos(2)
        canv = widget.render(size)
        self.assertEqual(("c ^", "d  ", "e █", "f █", "g v"), canv.decoded_text)
        self.assertEqual([None] * 5, [line[-1][0] for line in canv.content()])

        scrollable.set_scrollpos(5)
        canv = widget.render(size)
        self.assertEqual(("f ^", "g  ", "h █", "i █", "j v"), canv.decoded_text)
        self.assertEqual([None, None, None, None, "dim"], [line[-1][0] for line in canv.content()])

        # Too few rows for the markers and a trough the thumb can move in: no markers are drawn.
        self.assertEqual(("f  ", "g █"), widget.render((3, 2)).decoded_text)
        self.assertEqual(("f  ", "g █", "h  "), widget.render((3, 3)).decoded_text)
        self.assertEqual(("f ^", "g  ", "h █", "i v"), widget.render((3, 4)).decoded_text)

        with self.assertRaises(ValueError):
            urwid.ScrollBar(urwid.Scrollable(content), end_markers=("^",))

    def test_symbols_drawn_without_utf8(self):
        """The symbols the docstring lists as ASCII or DEC special graphics are the ones a narrow encoding keeps."""
        old_encoding = get_encoding()
        urwid.set_encoding("ascii")
        try:
            kept = {symbol.name for symbol in urwid.ScrollBar.Symbols if apply_target_encoding(symbol)[0] != b"?"}
        finally:
            urwid.set_encoding(old_encoding)
        self.assertEqual(
            {
                "MEDIUM_SHADE",
                "DRAWING_LIGHT",
                "BLACK_VERTICAL_RECTANGLE",
                "MIDDLE_DOT",
                "ARROW_ASCII_UP",
                "ARROW_ASCII_DOWN",
            },
            kept,
        )

    def test_end_markers_mouse(self):
        """A click on an end marker scrolls one step, and its release does not move the thumb."""
        content = urwid.Text("\n".join(string.ascii_letters))
        widget = urwid.ScrollBar(
            urwid.Scrollable(content),
            end_markers=(urwid.ScrollBar.Symbols.ARROW_ASCII_UP, urwid.ScrollBar.Symbols.ARROW_ASCII_DOWN),
        )
        scrollable = widget.original_widget
        size = (3, 5)
        scrollbar_col = size[0] - 1
        widget.render(size)

        self.assertTrue(widget.mouse_event(size, "mouse press", 1, scrollbar_col, 4, False))
        self.assertEqual(1, scrollable.get_scrollpos())
        self.assertTrue(widget.mouse_event(size, "mouse drag", 1, scrollbar_col, 2, False))
        self.assertTrue(widget.mouse_event(size, "mouse release", 1, scrollbar_col, 4, False))
        self.assertEqual(1, scrollable.get_scrollpos())

        self.assertTrue(widget.mouse_event(size, "mouse press", 1, scrollbar_col, 0, False))
        self.assertEqual(0, scrollable.get_scrollpos())
        self.assertTrue(widget.mouse_event(size, "mouse release", 1, scrollbar_col, 0, False))

        # The trough lies between the markers: its last row is the end of the content.
        self.assertTrue(widget.mouse_event(size, "mouse press", 1, scrollbar_col, 3, False))
        self.assertEqual(47, scrollable.get_scrollpos())
        self.assertEqual(("V ^", "W  ", "X  ", "Y █", "Z v"), widget.render(size).decoded_text)

    def test_attributes(self):
        """The bar and the thumb get their own attributes, with focused variants."""
        content = urwid.Text("\n".join(string.ascii_letters[:10]))
        size = (3, 4)
        for kwargs, unfocused, focused in (
            ({}, [None, None, None, None], [None, None, None, None]),
            ({"attr": "bar"}, ["bar"] * 4, ["bar"] * 4),
            ({"attr": "bar", "focus_attr": "bar f"}, ["bar"] * 4, ["bar f"] * 4),
            (
                {"attr": "bar", "focus_attr": "bar f", "thumb_attr": "thumb"},
                ["thumb", "thumb", "bar", "bar"],
                ["thumb", "thumb", "bar f", "bar f"],
            ),
            (
                {"attr": "bar", "focus_attr": "bar f", "thumb_attr": "thumb", "thumb_focus_attr": "thumb f"},
                ["thumb", "thumb", "bar", "bar"],
                ["thumb f", "thumb f", "bar f", "bar f"],
            ),
        ):
            with self.subTest(**kwargs):
                widget = urwid.ScrollBar(urwid.Scrollable(content), **kwargs)
                self.assertEqual(unfocused, [line[-1][0] for line in widget.render(size).content()])
                self.assertEqual(focused, [line[-1][0] for line in widget.render(size, True).content()])

    def test_scrollbar_layout_relative_scroll_all_visible_falls_back_to_absolute(self):
        """When relative scrolling reports every row visible, the absolute geometry is still computed."""

        class RelativeScrollFake(urwid.Widget):
            _sizing = frozenset((urwid.BOX,))

            def __init__(self, length, visible_amount, pos, rows_max_value):
                self._length = length
                self._visible_amount = visible_amount
                self._pos = pos
                self._rows_max_value = rows_max_value

            def sizing(self):
                return self._sizing

            def selectable(self):
                return False

            def render(self, size, focus=False):
                return urwid.SolidCanvas(" ", size[0], size[1])

            def __len__(self):
                return self._length

            def require_relative_scroll(self, size, focus=False):
                return True

            def get_first_visible_pos(self, size, focus=False):
                return self._pos

            def get_visible_amount(self, size, focus=False):
                return self._visible_amount

            def get_scrollpos(self, size=None, focus=False):
                return self._pos

            def set_scrollpos(self, position):
                self._pos = position

            def rows_max(self, size=None, focus=False):
                return self._rows_max_value

        fake = RelativeScrollFake(length=5, visible_amount=5, pos=0, rows_max_value=10)
        widget = urwid.ScrollBar(fake)

        layout = widget._scrollbar_layout((10, 5), False)

        self.assertIsNotNone(layout)
        self.assertEqual(5, layout.posmax)
        self.assertEqual(2, layout.thumb_length)

    def test_mouse_wheel_stops_at_the_last_row(self) -> None:
        """The wheel scrolls down until the last row is shown, and no further, also through a decoration."""
        size = (10, 3)
        # Column 0 is the content, column 9 the scrollbar.
        for wrapped, col in itertools.product((lambda w: w, trivial_AttrMap), (0, 9)):
            with self.subTest(wrapped=wrapped, col=col):
                scrollable = urwid.Scrollable(urwid.Text("\n".join("abcdefg")))
                widget = urwid.ScrollBar(wrapped(scrollable))
                widget.render(size)
                for _ in range(6):
                    self.assertTrue(widget.mouse_event(size, "mouse press", 5, col, 0, False))
                self.assertEqual(4, scrollable.get_scrollpos(size))

    def test_mouse_wheel_keeps_the_position_while_content_fits(self) -> None:
        """The wheel leaves the position of content that fits, so it is used again once the content grows."""
        size = (10, 3)
        rows = "\n".join("abcdefg")
        for start, position, button, expected in (
            ("1\n2\n3", -1, 5, ["e", "f", "g"]),  # counted from the bottom, on content exactly as tall as the view
            (rows, 3, 4, ["d", "e", "f"]),  # reached before the content shrank
        ):
            with self.subTest(position=position, button=button):
                content = urwid.Text(start)
                scrollable = urwid.Scrollable(content)
                widget = urwid.ScrollBar(scrollable)
                scrollable.set_scrollpos(position)
                widget.render(size)
                content.set_text(start if position < 0 else "x")
                widget.render(size)
                self.assertTrue(widget.mouse_event(size, "mouse press", button, 0, 0, False))
                widget.render(size)
                content.set_text(rows)
                self.assertEqual(expected, [line.strip(" █") for line in urwid.testing.render_text(widget, size)])

    def test_empty_text(self) -> None:
        """An empty Text has no cursor, and the keys and the wheel leave it at the top, on either side and visibility."""
        size = (10, 3)
        for side, visible in itertools.product(("right", "left"), (None, True, False)):
            with self.subTest(side=side, visible=visible):
                content = urwid.Text("")
                scrollable = urwid.Scrollable(content)
                widget = urwid.ScrollBar(scrollable, side=side, visible=visible)
                self.assertIsNone(widget.render(size, focus=True).cursor)
                self.assertIsNone(widget.get_cursor_coords(size))
                urwid.testing.check_sizing(urwid.BoxAdapter(widget, 3))

                widget.render(size, focus=True)
                urwid.testing.press(widget, size, "down")
                widget.mouse_event(size, "mouse press", 5, 5, 0, True)
                widget.render(size, focus=True)
                self.assertEqual(0, scrollable.get_scrollpos(size))
                content.set_text("\n".join("abcdefg"))
                self.assertEqual("a", widget.render(size, focus=True).decoded_text[0].strip(" █"))


class TestScrollBarListBox(unittest.TestCase):
    def test_relative_non_selectable(self):
        widget = urwid.ScrollBar(
            urwid.ListBox(urwid.SimpleListWalker(urwid.Text(line) for line in LGPL_HEADER.splitlines()))
        )

        reduced_size = (40, 5)

        top_position_rendered = (
            "                                       █",
            "Copyright (C) <year>  <name of author>  ",
            "                                        ",
            "This library is free software; you can  ",
            "redistribute it and/or                  ",
        )
        pos_1_down_rendered = (
            "Copyright (C) <year>  <name of author>  ",
            "                                       █",
            "This library is free software; you can  ",
            "redistribute it and/or                  ",
            "modify it under the terms of the GNU    ",
        )

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "down")

        self.assertEqual(pos_1_down_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "up")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "page down")

        self.assertEqual(
            (
                "modify it under the terms of the GNU    ",
                "Lesser General Public                  █",
                "License as published by the Free        ",
                "Software Foundation; either             ",
                "version 2.1 of the License, or (at your ",
            ),
            widget.render(reduced_size).decoded_text,
        )

        widget.keypress(reduced_size, "page up")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "end")

        self.assertEqual(
            (
                "License along with this library; if     ",
                "not, write to the Free Software         ",
                "Foundation, Inc., 51 Franklin Street,   ",
                "Fifth Floor, Boston, MA  02110-1301     ",
                "USA                                    █",
            ),
            widget.render(reduced_size).decoded_text,
        )

        widget.keypress(reduced_size, "home")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 5, 1, 1, False))

        self.assertEqual(pos_1_down_rendered, widget.render(reduced_size).decoded_text)

        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 4, 1, 1, False))

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

    def test_empty(self):
        """Empty widget should be correctly rendered, with a full-height thumb if the scrollbar is always visible."""
        reduced_size = (10, 5)
        for visible, expected in (
            (None, ("          ",) * 5),
            (True, ("         █",) * 5),
            (False, ("          ",) * 5),
        ):
            with self.subTest(visible=visible):
                widget = urwid.ScrollBar(urwid.ListBox(urwid.SimpleListWalker(())), visible=visible)
                self.assertEqual(expected, widget.render(reduced_size).decoded_text)

    def test_keypress_reaches_a_row_focused_since_the_last_render(self):
        """A key reaches the focused row when the focus moved before any render, or since the last one."""
        for rendered in (False, True):
            with self.subTest(rendered=rendered):
                listbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Edit("", "a")]))
                widget = urwid.ScrollBar(listbox)
                if rendered:
                    widget.render((20, 3))
                listbox.body.append(urwid.Edit("", ""))
                listbox.focus_position = 1
                self.assertIsNone(widget.keypress((20, 3), "b"))
                self.assertEqual("b", listbox.body[1].edit_text)

    def test_mouse_event_scrollbar_columns(self):
        """The scrollbar does not scroll a ListBox through set_scrollpos, but still keeps its columns from the rows."""
        reduced_size = (10, 4)
        for side, items, visible in (
            ("left", 10, None),
            ("left", 2, True),
            ("right", 10, None),
            ("right", 2, True),
        ):
            with self.subTest(side=side, items=items, visible=visible):
                seen: list[tuple[int, int]] = []
                listbox = urwid.ListBox(
                    urwid.SimpleListWalker([ColumnRecorder(f"line{index}", seen) for index in range(items)])
                )
                widget = urwid.ScrollBar(listbox, side=side, visible=visible)
                sb_width = widget.scrollbar_width
                if side == "left":
                    scrollbar_col, content_first_col = 0, sb_width
                else:
                    scrollbar_col, content_first_col = reduced_size[0] - 1, 0

                widget.render(reduced_size, True)

                # The first column the wrapped widget draws into is its own column 0.
                widget.mouse_event(reduced_size, "mouse press", 1, content_first_col, 0, True)
                self.assertEqual([(0, 0)], seen)

                # Without scroll_by_focus a click on the scrollbar neither reaches the rows nor moves the focus.
                seen.clear()
                self.assertFalse(widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 1, True))
                self.assertEqual([], seen)
                self.assertEqual(0, listbox.focus_position)

                # The wheel over the scrollbar still scrolls the ListBox.
                self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 5, scrollbar_col, 0, True))
                self.assertEqual(1, listbox.focus_position)

    def test_mouse_drag_listbox_subclass_set_scrollpos(self) -> None:
        """A ListBox subclass that defines its own set_scrollpos is scrolled through it on a click or drag."""
        positions: list[int] = []

        class PositionListBox(urwid.ListBox):
            """ListBox that records the positions it is scrolled to."""

            def set_scrollpos(self, position: typing.SupportsInt) -> None:
                positions.append(int(position))

        size = (10, 5)
        widget = urwid.ScrollBar(PositionListBox(urwid.SimpleListWalker([urwid.Text(str(i)) for i in range(10)])))
        widget.render(size)
        self.assertTrue(widget.mouse_event(size, "mouse press", 1, 9, 4, focus=False))
        self.assertEqual([5], positions)

    def test_mouse_drag_scrollbar(self):
        """A drag on the scrollbar moves the thumb top to the pointer row."""
        reduced_size = (10, 5)
        lines = [f"line{index}" for index in range(20)]
        for name, content in (
            ("ListBox", lambda: urwid.ListBox(urwid.SimpleListWalker([urwid.Text(line) for line in lines]))),
            ("Scrollable", lambda: urwid.Scrollable(urwid.Text("\n".join(lines)))),
        ):
            for side in ("left", "right"):
                with self.subTest(content=name, side=side):
                    widget = urwid.ScrollBar(content(), side=side, scroll_by_focus=True)
                    scrollbar_col = 0 if side == "left" else reduced_size[0] - 1
                    widget.render(reduced_size)

                    self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 0, True))
                    self.assertTrue(widget.mouse_event(reduced_size, "mouse drag", 1, scrollbar_col, 4, True))
                    self.assertIn("line15", widget.render(reduced_size).text[0].decode())

                    self.assertTrue(widget.mouse_event(reduced_size, "mouse drag", 1, scrollbar_col, 2, True))
                    canvas_text = [line.decode() for line in widget.render(reduced_size).text]
                    self.assertIn("line8", canvas_text[0])
                    self.assertIn("█", canvas_text[2])  # the thumb is drawn on the pointer row

                    widget.mouse_event(reduced_size, "mouse release", 0, scrollbar_col, 2, True)
                    self.assertIn("line8", widget.render(reduced_size).text[0].decode())

    def test_mouse_drag_scrollbar_variable_height(self):
        """Dragging over items of different heights scrolls by rows, also into the middle of an item."""
        items = [urwid.Text("\n".join(f"i{index}r{row}" for row in range(index % 3 + 1))) for index in range(6)]
        listbox = urwid.ListBox(urwid.SimpleListWalker(items))
        widget = urwid.ScrollBar(listbox, scroll_by_focus=True)
        reduced_size = (8, 4)
        scrollbar_col = reduced_size[0] - 1
        widget.render(reduced_size)

        widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 0, True)
        # 12 rows in 4: the thumb travels 3 rows over 8 scroll positions; down first, then back up.
        for row, scrollpos, top in ((3, 8, "i4r1"), (1, 3, "i2r0"), (0, 0, "i0r0")):
            widget.mouse_event(reduced_size, "mouse drag", 1, scrollbar_col, row, True)
            self.assertEqual(scrollpos, listbox.get_scrollpos())
            self.assertEqual(top, widget.render(reduced_size).text[0].decode().split()[0])
        widget.mouse_event(reduced_size, "mouse release", 0, scrollbar_col, 0, True)

    def test_mouse_scrollbar_keeps_focus(self):
        """The focus moves only when the view does."""
        reduced_size = (10, 5)
        scrollbar_col = reduced_size[0] - 1
        for items, visible in ((8, None), (3, True)):
            with self.subTest(items=items, visible=visible):
                listbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Button(f"b{index}") for index in range(items)]))
                listbox.focus_position = 2
                widget = urwid.ScrollBar(listbox, visible=visible, scroll_by_focus=True)
                widget.render(reduced_size, True)

                self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 0, True))
                widget.mouse_event(reduced_size, "mouse release", 0, scrollbar_col, 0, True)
                self.assertEqual(2, listbox.focus_position)

    def test_mouse_drag_follows_press(self):
        """Inside the widget, drag and release events go where the press went."""
        reduced_size = (10, 4)
        for side in ("left", "right"):
            with self.subTest(side=side):
                seen: list[tuple[int, int]] = []
                listbox = urwid.ListBox(
                    urwid.SimpleListWalker([ColumnRecorder(f"line{index}", seen) for index in range(10)])
                )
                widget = urwid.ScrollBar(listbox, side=side, scroll_by_focus=True)
                scrollbar_col = 0 if side == "left" else reduced_size[0] - 1
                content_col = 4
                ow_col = content_col - 1 if side == "left" else content_col
                edge_ow_col = 0 if side == "left" else reduced_size[0] - 2
                widget.render(reduced_size, True)

                # A scrollbar drag keeps moving the thumb over the rows, and its release does not reach them.
                widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 0, True)
                self.assertTrue(widget.mouse_event(reduced_size, "mouse drag", 1, content_col, 3, True))
                widget.mouse_event(reduced_size, "mouse release", 0, content_col, 3, True)
                self.assertEqual([], seen)
                self.assertEqual(6, listbox.get_scrollpos())

                # A drag on the rows stays with them over the scrollbar, at the nearest column they own.
                widget.mouse_event(reduced_size, "mouse press", 1, content_col, 0, True)
                widget.mouse_event(reduced_size, "mouse drag", 1, scrollbar_col, 0, True)
                widget.mouse_event(reduced_size, "mouse release", 0, scrollbar_col, 0, True)
                self.assertEqual([(ow_col, 0), (edge_ow_col, 0), (edge_ow_col, 0)], seen)
                self.assertEqual(6, listbox.get_scrollpos())

                # A release that lands outside the widget is not seen; the next press here starts over.
                seen.clear()
                widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 0, True)
                widget.mouse_event(reduced_size, "mouse press", 1, content_col, 1, True)
                widget.mouse_event(reduced_size, "mouse drag", 1, scrollbar_col, 1, True)
                self.assertEqual([(ow_col, 0), (edge_ow_col, 0)], seen)
                self.assertEqual(0, listbox.get_scrollpos())

                # A horizontal wheel tick during the drag sends no release and does not change its target.
                seen.clear()
                widget.mouse_event(reduced_size, "mouse press", 6, scrollbar_col, 1, True)
                widget.mouse_event(reduced_size, "mouse drag", 1, scrollbar_col, 3, True)
                widget.mouse_event(reduced_size, "mouse release", 0, scrollbar_col, 3, True)
                self.assertEqual(0, listbox.get_scrollpos())
                self.assertEqual([(edge_ow_col, 0), (edge_ow_col, 0)], seen)

                # A double click after its press and release is not a drag: on the scrollbar it moves the thumb.
                seen.clear()
                widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 3, True)
                widget.mouse_event(reduced_size, "mouse release", 0, scrollbar_col, 3, True)
                self.assertTrue(widget.mouse_event(reduced_size, "double mouse click", 1, scrollbar_col, 0, True))
                self.assertEqual([], seen)
                self.assertEqual(0, listbox.get_scrollpos())

                # A drag and drop started in another widget ends in the wrapped widget, also over the scrollbar.
                seen.clear()
                widget.mouse_event(reduced_size, "mouse drag", 1, scrollbar_col, 2, True)
                widget.mouse_event(reduced_size, "mouse release", 0, scrollbar_col, 2, True)
                self.assertEqual([(edge_ow_col, 0), (edge_ow_col, 0)], seen)
                self.assertEqual(0, listbox.get_scrollpos())

    def test_get_cursor_coords(self) -> None:
        """The cursor of the wrapped ListBox is reported where it is drawn, before and after a render."""
        size = (10, 3)
        for side, items, expected in (
            ("right", 5, (3, 0)),
            ("left", 5, (5, 0)),  # past the 2 scrollbar columns
            ("right", 1, (3, 0)),
            ("left", 1, (3, 0)),  # no scrollbar is drawn when the content fits
        ):
            with self.subTest(side=side, items=items):
                listbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Edit("", "abc") for _ in range(items)]))
                widget = urwid.ScrollBar(listbox, side=side, width=2)
                self.assertEqual(expected, widget.get_cursor_coords(size))
                self.assertEqual(expected, widget.render(size, focus=True).cursor)
                self.assertEqual(expected, widget.get_cursor_coords(size))

    def test_get_cursor_coords_without_cursor(self) -> None:
        """No cursor is reported when the wrapped widget has none."""
        for wrapped in (
            urwid.ListBox([urwid.Text("a")]),
            urwid.Scrollable(urwid.Text("abc")),
        ):
            with self.subTest(wrapped=type(wrapped).__name__):
                self.assertIsNone(urwid.ScrollBar(wrapped).get_cursor_coords((10, 3)))

    def test_check_sizing_in_box_adapter(self) -> None:
        """A BoxAdapter reports the cursor a ScrollBar draws."""
        urwid.testing.check_sizing(
            urwid.BoxAdapter(urwid.ScrollBar(urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Edit("> ", "abc")]))), 3)
        )

    def test_minimal_height(self):
        """If we have only 1 line render height and thumb position in the middle - do not render top."""
        widget = urwid.ScrollBar(
            urwid.ListBox(
                (
                    urwid.CheckBox("A"),
                    urwid.CheckBox("B"),
                    urwid.CheckBox("C"),
                )
            )
        )
        reduced_size = (7, 1)
        self.assertEqual(("[ ] A █",), widget.render(reduced_size).decoded_text)
        widget.keypress(reduced_size, "down")
        self.assertEqual(("[ ] B █",), widget.render(reduced_size).decoded_text)
        widget.keypress(reduced_size, "down")
        self.assertEqual(("[ ] C █",), widget.render(reduced_size).decoded_text)

    def test_shade_symbols_around_listbox(self) -> None:
        """Thumb/trough characters used by list windows."""
        widget = urwid.ScrollBar(
            urwid.ListBox(urwid.SimpleListWalker([urwid.Text(f"item {idx}") for idx in range(6)])),
            thumb_char=urwid.ScrollBar.Symbols.DARK_SHADE,
            trough_char=urwid.ScrollBar.Symbols.LITE_SHADE,
        )

        self.assertEqual("▓", urwid.ScrollBar.Symbols.DARK_SHADE)
        self.assertEqual("░", urwid.ScrollBar.Symbols.LITE_SHADE)
        self.assertEqual(
            (
                "item 0 ▓",
                "item 1 ▓",
                "item 2 ░",
            ),
            widget.render((8, 3)).decoded_text,
        )

    def test_end_markers_dim_listbox_cut_off_item(self) -> None:
        """In a ListBox scrolled by items, an end marker is dimmed only once no row of that end is cut off."""
        widget = urwid.ScrollBar(
            urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text(f"{idx}.0\n{idx}.1\n{idx}.2") for idx in range(40)])),
            end_markers=("^", "v"),
            marker_dim_attr="dim",
        )
        listbox = widget.original_widget
        size = (6, 5)
        ow_size = (5, 5)

        for focus_pos, offset, first, last, attrs in (
            (0, 0, "0.0  ^", "1.1  v", ["dim", None]),
            (1, 1, "0.2  ^", "2.0  v", [None, None]),
            (39, 3, "38.0 ^", "39.1 v", [None, None]),
            (39, 2, "38.1 ^", "39.2 v", [None, "dim"]),
        ):
            with self.subTest(focus_pos=focus_pos, offset=offset):
                listbox.change_focus(ow_size, focus_pos, offset_inset=offset)
                canv = widget.render(size)
                self.assertEqual((first, last), (canv.decoded_text[0], canv.decoded_text[-1]))
                content = [line[-1][0] for line in canv.content()]
                self.assertEqual(attrs, [content[0], content[-1]])

    def test_end_markers_dim_listbox_empty_end_items(self) -> None:
        """Items that render no rows at the ends of a ListBox do not keep an end marker from dimming."""
        items = [urwid.Pile([]), *(urwid.Text(str(idx)) for idx in range(20)), urwid.Pile([])]
        widget = urwid.ScrollBar(
            urwid.ListBox(urwid.SimpleFocusListWalker(items)),
            end_markers=("^", "v"),
            marker_dim_attr="dim",
        )
        listbox = widget.original_widget
        size = (4, 4)

        for focus_pos, valign, first, last, attrs in (
            (1, "top", "0  ^", "3  v", ["dim", None]),
            (20, "bottom", "16 ^", "19 v", [None, "dim"]),
        ):
            with self.subTest(focus_pos=focus_pos):
                listbox.set_focus(focus_pos)
                listbox.set_focus_valign(valign)
                canv = widget.render(size)
                self.assertEqual((first, last), (canv.decoded_text[0], canv.decoded_text[-1]))
                content = [line[-1][0] for line in canv.content()]
                self.assertEqual(attrs, [content[0], content[-1]])
                self.assertTrue(widget._scrollbar_layout(size).relative)

    def test_end_markers_scroll_listbox(self) -> None:
        """A click on an end marker scrolls a ListBox as the mouse wheel does."""
        widget = urwid.ScrollBar(
            urwid.ListBox(urwid.SimpleListWalker([urwid.Text(f"item {idx}") for idx in range(10)])),
            end_markers=("^", "v"),
        )
        size = (8, 5)
        self.assertEqual(
            ("item 0 ^", "item 1 █", "item 2 █", "item 3  ", "item 4 v"),
            widget.render(size).decoded_text,
        )
        self.assertTrue(widget.mouse_event(size, "mouse press", 1, 7, 4, True))
        self.assertEqual("item 1 ^", widget.render(size).decoded_text[0])
        self.assertTrue(widget.mouse_event(size, "mouse press", 1, 7, 0, True))
        self.assertEqual("item 0 ^", widget.render(size).decoded_text[0])


def trivial_AttrMap(widget):
    return urwid.AttrMap(widget, {})


class TestScrollBarFlowSize(unittest.TestCase):
    """ScrollBar rendered at a flow size; its sizing is BOX unless the wrapped ListBox has flow set."""

    TEXT = "one two three four five six"

    def make(self, **kwargs: typing.Any) -> urwid.ScrollBar:
        """Return a ScrollBar over a ListBox of a wrapping Text and an Edit."""
        return urwid.ScrollBar(urwid.ListBox([urwid.Text(self.TEXT), urwid.Edit("", "abc")]), **kwargs)

    def test_sizing_stays_box(self) -> None:
        """Containers keep laying a ScrollBar out as a box widget."""
        self.assertEqual(frozenset((urwid.BOX,)), self.make().sizing())

    def test_rows(self) -> None:
        """The content is measured without the scrollbar column unless the scrollbar is always visible."""
        lbox_rows = {
            width: urwid.ListBox([urwid.Text(self.TEXT), urwid.Edit("", "abc")]).rows((width,)) for width in (9, 10)
        }
        self.assertNotEqual(lbox_rows[9], lbox_rows[10])
        for visible, width in ((None, 10), (False, 10), (True, 9)):
            with self.subTest(visible=visible):
                self.assertEqual(lbox_rows[width], self.make(visible=visible).rows((10,)))

    def test_render(self) -> None:
        """A flow render shows the whole content, with a full thumb when the scrollbar is always visible."""
        self.assertEqual(
            ["one two   ", "three four", "five six  ", "abc       "],
            urwid.testing.render_text(self.make(), (10,)),
        )
        self.assertEqual(
            ["one two   ", "three four", "five six  ", "abc       "],
            urwid.testing.render_text(self.make(visible=False), (10,)),
        )
        self.assertEqual(
            ["one two  █", "three    █", "four five█", "six      █", "abc      █"],
            urwid.testing.render_text(self.make(visible=True), (10,)),
        )
        self.assertEqual(
            ["one two  ^", "three    █", "four five█", "six      █", "abc      v"],
            urwid.testing.render_text(self.make(visible=True, end_markers=("^", "v")), (10,)),
        )

    def test_check_flow_sizing(self) -> None:
        """A flow render has the rows that rows() reports, on either side and for every visibility."""
        for side, visible in itertools.product(("right", "left"), (None, True, False)):
            with self.subTest(side=side, visible=visible):
                widget = urwid.ScrollBar(
                    urwid.ListBox([urwid.Edit("", "abcd"), urwid.Edit("", "efgh")]), side=side, visible=visible
                )
                urwid.testing.check_flow_sizing(widget)

    def test_sizing_follows_the_wrapped_widget(self) -> None:
        """FLOW is reported around a ListBox with flow set that reports FLOW, and BOX only otherwise.

        A wrapped ListBox that reports FLOW on its own, without flow set, is laid out as BOX.
        """

        class OwnFlowListBox(urwid.ListBox):
            """ListBox that reports FLOW on its own, without flow set."""

            def sizing(self) -> frozenset[urwid.Sizing]:
                return frozenset((urwid.BOX, urwid.FLOW))

        box = frozenset((urwid.BOX,))
        wrapping = urwid.SimpleListWalker([urwid.Text("a")], wrap_around=True)
        for name, wrapped, expected in (
            ("flow list", urwid.ListBox([urwid.Text("a")], flow=True), frozenset((urwid.BOX, urwid.FLOW))),
            (
                "flow list in an AttrMap",
                urwid.AttrMap(urwid.ListBox([urwid.Text("a")], flow=True), "list"),
                frozenset((urwid.BOX, urwid.FLOW)),
            ),
            (
                "flow list in a Filler that hides FLOW",
                urwid.Filler(urwid.ListBox([urwid.Text("a")], flow=True), height=(urwid.RELATIVE, 100)),
                box,
            ),
            ("box list", urwid.ListBox([urwid.Text("a")]), box),
            ("wrapping flow list", urwid.ListBox(wrapping, flow=True), box),
            ("scrollable", urwid.Scrollable(urwid.Text("a")), box),
            ("flow scrollable", urwid.Scrollable(urwid.Text("a"), flow=True), frozenset((urwid.BOX, urwid.FLOW))),
            (
                "flow scrollable in an AttrMap",
                urwid.AttrMap(urwid.Scrollable(urwid.Text("a"), flow=True), "text"),
                frozenset((urwid.BOX, urwid.FLOW)),
            ),
            ("FLOW reported on its own", OwnFlowListBox([urwid.Text("a")]), box),
        ):
            with self.subTest(name):
                self.assertEqual(expected, urwid.ScrollBar(wrapped).sizing())

    def test_sizing_agrees_with_the_list_box(self) -> None:
        """The ScrollBar reports FLOW exactly when the ListBox it wraps does, whatever true or false flow it has."""
        for flow in (True, 1, "yes", False, 0, None):
            with self.subTest(flow=flow):
                lbox = urwid.ListBox([urwid.Text("a")], flow=flow)  # type: ignore[arg-type]
                self.assertEqual(lbox.sizing(), urwid.ScrollBar(lbox).sizing())

    def test_sizing_with_a_cursor(self) -> None:
        """Around a ListBox with flow set, every sizing mode renders the size it reports, cursor included."""
        for side, visible in itertools.product(("right", "left"), (None, True, False)):
            with self.subTest(side=side, visible=visible):
                lbox = urwid.ListBox([urwid.Text(self.TEXT), urwid.Edit("> ", "ab")], flow=True)
                urwid.testing.check_sizing(urwid.ScrollBar(lbox, side=side, visible=visible), cols=10)
                wrapped = urwid.AttrMap(urwid.ListBox([urwid.Text(self.TEXT), urwid.Edit("> ", "ab")], flow=True), "a")
                urwid.testing.check_sizing(urwid.ScrollBar(wrapped, side=side, visible=visible), cols=10)

    def test_get_cursor_coords(self) -> None:
        """The cursor of the Edit below the wrapped Text is reported where a flow render draws it."""
        for side, visible, expected in (
            ("right", None, (3, 3)),
            ("left", None, (3, 3)),  # no scrollbar at a flow size
            ("left", False, (3, 3)),
            ("right", True, (3, 4)),  # the Text wraps to one more row next to the scrollbar
            ("left", True, (4, 4)),
        ):
            with self.subTest(side=side, visible=visible):
                widget = self.make(side=side, visible=visible)
                widget.render((10,), focus=True)  # moves the ListBox focus to the Edit, the only selectable row
                self.assertEqual(expected, widget.get_cursor_coords((10,)))
                self.assertEqual(expected, widget.render((10,), focus=True).cursor)

    def test_render_without_scrollbar_over_rows_the_estimate_misses(self) -> None:
        """A flow render draws no scrollbar, or a full thumb when it is visible, whatever the item count says."""
        empty = [urwid.Pile([]) for _ in range(8)]  # items of no rows, which the item count still includes
        widget = urwid.ScrollBar(
            urwid.ListBox(urwid.SimpleListWalker([*empty, urwid.Text("aaa bbb"), urwid.Text("ccc")]))
        )
        self.assertEqual(["aaa bbb", "ccc    "], urwid.testing.render_text(widget, (7,), focus=True))
        widget.visible = True
        self.assertEqual(["aaa bbb█", "ccc    █"], urwid.testing.render_text(widget, (8,), focus=True))

    def test_mouse_at_a_flow_size_with_a_visible_scrollbar(self) -> None:
        """A click on the full thumb scrolls nothing, whatever the item count says, and the content takes clicks."""
        empty = [urwid.Pile([]) for _ in range(8)]  # items of no rows, which the item count still includes
        checkbox = urwid.CheckBox("bbb")
        lbox = urwid.ListBox(urwid.SimpleListWalker([*empty, urwid.CheckBox("aaa"), checkbox]))
        widget = urwid.ScrollBar(lbox, visible=True, scroll_by_focus=True)
        self.assertEqual(["[ ] aaa █", "[ ] bbb █"], urwid.testing.render_text(widget, (9,), focus=True))
        self.assertEqual(8, lbox.focus_position)
        widget.mouse_event((9,), "mouse press", 1, 8, 0, True)
        self.assertEqual(8, lbox.focus_position)
        self.assertTrue(urwid.testing.click(widget, (9,), 1, 1))
        self.assertTrue(checkbox.state)

    def test_input_at_a_flow_size(self) -> None:
        """Keys and clicks reach the wrapped ListBox at a flow size."""
        edit = urwid.Edit("", "abc")
        lbox = urwid.ListBox([urwid.Text("text"), edit])
        widget = urwid.ScrollBar(lbox)
        widget.render((10,), focus=True)
        self.assertEqual(1, lbox.focus_position)
        self.assertEqual([], urwid.testing.press(widget, (10,), "x"))
        self.assertEqual("abcx", edit.edit_text)

        checkbox = urwid.CheckBox("check")
        lbox = urwid.ListBox([urwid.Edit("", "abc"), checkbox])
        widget = urwid.ScrollBar(lbox)
        widget.render((10,), focus=True)
        self.assertTrue(urwid.testing.click(widget, (10,), 1, 1))
        self.assertEqual(1, lbox.focus_position)
        self.assertTrue(checkbox.state)

    def test_scrollable(self) -> None:
        """Around a Scrollable with flow set, a flow render shows the whole text.

        The text is measured at the width it gets beside the scrollbar, when one is drawn.

        With ``visible=None`` no scrollbar is drawn, so the text is measured at the full width and no row is left blank.
        """
        for visible, expected in (
            (None, ["one two   ", "three four", "five six  "]),
            (False, ["one two   ", "three four", "five six  "]),
            (True, ["one two  █", "three    █", "four five█", "six      █"]),
        ):
            with self.subTest(visible=visible):
                widget = urwid.ScrollBar(urwid.Scrollable(urwid.Text(self.TEXT), flow=True), visible=visible)
                self.assertEqual(len(expected), widget.rows((10,)))
                self.assertEqual(expected, urwid.testing.render_text(widget, (10,)))

    def test_scrollable_check_sizing(self) -> None:
        """Around a Scrollable with flow set, every sizing mode renders the size it reports."""
        for side, visible in itertools.product(("right", "left"), (None, True, False)):
            with self.subTest(side=side, visible=visible):
                scrollable = urwid.Scrollable(urwid.Text(self.TEXT), flow=True)
                urwid.testing.check_sizing(urwid.ScrollBar(scrollable, side=side, visible=visible), cols=10, rows=2)

    def test_scrollable_box_size_still_scrolls(self) -> None:
        """Around a Scrollable with flow set, a box size smaller than the content draws the scrollbar and scrolls."""
        widget = urwid.ScrollBar(urwid.Scrollable(urwid.Text(self.TEXT), flow=True))
        size = (10, 2)
        self.assertEqual(["one two  █", "three     "], urwid.testing.render_text(widget, size))
        self.assertEqual([], urwid.testing.press(widget, size, "end"))
        self.assertEqual(["four five ", "six      █"], urwid.testing.render_text(widget, size))

    def test_scrollable_in_a_pile(self) -> None:
        """A Pile gives the whole text its rows, or scrolls it when too short.

        A pack item takes the rows of the whole text, and a weighted item in a box Pile too short for it scrolls it.
        """
        pile = urwid.Pile(
            [
                (urwid.PACK, urwid.ScrollBar(urwid.Scrollable(urwid.Text(self.TEXT), flow=True))),
                urwid.Text("end"),
            ]
        )
        self.assertEqual(
            ["one two   ", "three four", "five six  ", "end       "],
            urwid.testing.render_text(pile, (10,)),
        )
        weighted = urwid.Pile(
            [
                urwid.ScrollBar(urwid.Scrollable(urwid.Text(self.TEXT), flow=True)),
                (urwid.PACK, urwid.Text("end")),
            ]
        )
        self.assertEqual(
            ["one two  █", "three     ", "end       "],
            urwid.testing.render_text(weighted, (10, 3)),
        )

    def test_scrollable_keys_leave_a_pile_item(self) -> None:
        """At a flow size, a scrolling key moves the focus of a Pile, since the whole content fits."""
        button = urwid.Button("ok")
        pile = urwid.Pile([(urwid.PACK, urwid.ScrollBar(urwid.Scrollable(urwid.Text(self.TEXT), flow=True))), button])
        pile.render((10,), True)
        self.assertEqual([], urwid.testing.press(pile, (10,), "down"))
        self.assertEqual(1, pile.focus_position)
        self.assertEqual([], urwid.testing.press(pile, (10,), "up"))
        self.assertEqual(0, pile.focus_position)


class TestScrollableAttrMap(unittest.TestCase):
    def test_basic(self):
        """Test basic init and scroll."""
        long_content = urwid.Text(LGPL_HEADER)
        reduced_size = (80, 5)
        content_size = long_content.pack()

        widget = urwid.Scrollable(trivial_AttrMap(long_content))
        self.assertEqual(frozenset((urwid.BOX,)), widget.sizing())

        cropped_content_canvas = urwid.CompositeCanvas(long_content.render((reduced_size[0],)))
        cropped_content_canvas.trim_end(content_size[1] - reduced_size[1])
        top_decoded = cropped_content_canvas.decoded_text

        self.assertEqual(
            top_decoded,
            widget.render(reduced_size).decoded_text,
        )

        for key_1, key_2 in (("down", "up"), ("page down", "page up"), ("end", "home")):
            widget.keypress(reduced_size, key_1)

            self.assertNotEqual(top_decoded, widget.render(reduced_size).decoded_text)

            widget.keypress(reduced_size, key_2)

            self.assertEqual(top_decoded, widget.render(reduced_size).decoded_text)

    def test_negative(self):
        with self.assertRaises(ValueError):
            urwid.Scrollable(trivial_AttrMap(urwid.SolidFill(" ")))


class TestScrollBarAttrMap(unittest.TestCase):
    def test_basic(self):
        """Test basic init and scroll.

        Unlike `Scrollable`, `ScrollBar` can be also scrolled with a mouse wheel.
        """
        long_content = urwid.Text(LGPL_HEADER)
        reduced_size = (40, 5)
        widget = urwid.ScrollBar(urwid.Scrollable(trivial_AttrMap(long_content)))

        self.assertEqual(frozenset((urwid.BOX,)), widget.sizing())

        top_position_rendered = (
            "                                       █",
            "Copyright (C) <year>  <name of author>  ",
            "                                        ",
            "This library is free software; you can  ",
            "redistribute it and/or                  ",
        )
        pos_1_down_rendered = (
            "Copyright (C) <year>  <name of author>  ",
            "                                       █",
            "This library is free software; you can  ",
            "redistribute it and/or                  ",
            "modify it under the terms of the GNU    ",
        )

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "down")

        self.assertEqual(pos_1_down_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "up")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "page down")

        self.assertEqual(
            (
                "redistribute it and/or                  ",
                "modify it under the terms of the GNU   █",
                "Lesser General Public                   ",
                "License as published by the Free        ",
                "Software Foundation; either             ",
            ),
            widget.render(reduced_size).decoded_text,
        )

        widget.keypress(reduced_size, "page up")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "end")

        self.assertEqual(
            (
                "not, write to the Free Software         ",
                "Foundation, Inc., 51 Franklin Street,   ",
                "Fifth Floor, Boston, MA  02110-1301     ",
                "USA                                     ",
                "                                       █",
            ),
            widget.render(reduced_size).decoded_text,
        )

        widget.keypress(reduced_size, "home")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 5, 1, 1, False))

        self.assertEqual(pos_1_down_rendered, widget.render(reduced_size).decoded_text)

        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 4, 1, 1, False))

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)


class TestScrollBarListBoxAttrMap(unittest.TestCase):
    def test_relative_non_selectable(self):
        widget = urwid.ScrollBar(
            trivial_AttrMap(
                urwid.ListBox(urwid.SimpleListWalker(urwid.Text(line) for line in LGPL_HEADER.splitlines()))
            )
        )

        reduced_size = (40, 5)

        top_position_rendered = (
            "                                       █",
            "Copyright (C) <year>  <name of author>  ",
            "                                        ",
            "This library is free software; you can  ",
            "redistribute it and/or                  ",
        )
        pos_1_down_rendered = (
            "Copyright (C) <year>  <name of author>  ",
            "                                       █",
            "This library is free software; you can  ",
            "redistribute it and/or                  ",
            "modify it under the terms of the GNU    ",
        )

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "down")

        self.assertEqual(pos_1_down_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "up")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "page down")

        self.assertEqual(
            (
                "modify it under the terms of the GNU    ",
                "Lesser General Public                  █",
                "License as published by the Free        ",
                "Software Foundation; either             ",
                "version 2.1 of the License, or (at your ",
            ),
            widget.render(reduced_size).decoded_text,
        )

        widget.keypress(reduced_size, "page up")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "end")

        self.assertEqual(
            (
                "License along with this library; if     ",
                "not, write to the Free Software         ",
                "Foundation, Inc., 51 Franklin Street,   ",
                "Fifth Floor, Boston, MA  02110-1301     ",
                "USA                                    █",
            ),
            widget.render(reduced_size).decoded_text,
        )

        widget.keypress(reduced_size, "home")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 5, 1, 1, False))

        self.assertEqual(pos_1_down_rendered, widget.render(reduced_size).decoded_text)

        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 4, 1, 1, False))

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

    def test_large_non_selectable(self):
        top = urwid.Text("\n".join(string.ascii_letters))
        bottom = urwid.Text("\n".join(string.digits))
        widget = urwid.ScrollBar(urwid.ListBox(urwid.SimpleListWalker((top, bottom))))

        reduced_size = (3, 5)

        top_position_rendered = ("a █", "b  ", "c  ", "d  ", "e  ")
        pos_1_down_rendered = ("b  ", "c █", "d  ", "e  ", "f  ")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "down")

        self.assertEqual(pos_1_down_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "up")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "page down")

        self.assertEqual(
            ("f  ", "g █", "h  ", "i  ", "j  "),
            widget.render(reduced_size).decoded_text,
        )

        widget.keypress(reduced_size, "page up")

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 5, 1, 1, False))

        self.assertEqual(pos_1_down_rendered, widget.render(reduced_size).decoded_text)

        self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 4, 1, 1, False))

        self.assertEqual(top_position_rendered, widget.render(reduced_size).decoded_text)

    def test_large_selectable(self):
        """Input is handled by LineBox and wrapped widgets."""
        top = urwid.Edit("\n".join(string.ascii_letters))
        bottom = urwid.IntEdit("\n".join(string.digits))
        widget = urwid.ScrollBar(urwid.ListBox(urwid.SimpleListWalker((top, bottom))))

        reduced_size = (3, 10)

        top_position_rendered = ("a █", "b █", "c  ", "d  ", "e  ", "f  ", "g  ", "h  ", "i  ", "j  ")
        pos_1_down_rendered = ("0  ", "1  ", "2  ", "3  ", "4  ", "5  ", "6  ", "7  ", "8 █", "9 █")

        self.assertEqual((top_position_rendered), widget.render(reduced_size).decoded_text)

        widget.keypress(reduced_size, "down")

        self.assertEqual(pos_1_down_rendered, widget.render(reduced_size).decoded_text)

    def test_hinted_len(self):
        class HintedWalker(urwid.ListWalker):
            def __init__(self, items: Iterable[str]) -> None:
                self.items: tuple[str] = tuple(items)
                self.focus = 0
                self.requested_numbers: set[int] = set()

            def __length_hint__(self) -> int:
                return len(self.items)

            def __getitem__(self, item: int) -> urwid.Text:
                self.requested_numbers.add(item)
                return urwid.Text(self.items[item])

            def set_focus(self, item: int) -> None:
                self.focus = item

            def next_position(self, position: int) -> int:
                if position + 1 < len(self.items):
                    return position + 1
                raise IndexError

            def prev_position(self, position: int) -> int:
                if position - 1 >= 0:
                    return position - 1
                raise IndexError

        widget = urwid.ScrollBar(urwid.ListBox(HintedWalker((f"Line {idx:02}") for idx in range(1, 51))))
        size = (10, 10)
        widget.original_widget.focus_position = 19
        self.assertEqual(
            (
                "Line 16   ",
                "Line 17   ",
                "Line 18   ",
                "Line 19  █",
                "Line 20  █",
                "Line 21   ",
                "Line 22   ",
                "Line 23   ",
                "Line 24   ",
                "Line 25   ",
            ),
            widget.render(size).decoded_text,
        )
        self.assertNotIn(
            30,
            widget.original_widget.body.requested_numbers,
            "Requested index out of range [0, last shown]. This means not relative scroll bar built.",
        )


class StripWithoutSetter(urwid.Widget):
    """One row of text that scrolls sideways, supporting the horizontal scroll protocol without set_hscrollpos.

    It records the size and position of every key and mouse event it gets, and scrolls on the horizontal wheel.
    """

    _sizing = frozenset((urwid.FLOW, urwid.BOX))

    def __init__(self, text: str, *, cursor: tuple[int, int] | None = None) -> None:
        super().__init__()
        self.text = text
        self.pos = 0
        self.cursor = cursor
        self.events: list[tuple[tuple[int, ...], str, int, int, int]] = []

    def selectable(self) -> bool:
        return True

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        return 1

    def render(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> urwid.Canvas:
        maxcol = size[0]
        pos = self.get_hscrollpos(size)
        canvas = urwid.CompositeCanvas(
            urwid.Text(self.text[pos : pos + maxcol].ljust(maxcol), wrap="clip").render((maxcol,))
        )
        if len(size) > 1:
            canvas.pad_trim_top_bottom(0, size[1] - 1)
        return canvas

    def keypress(self, size: tuple[int] | tuple[int, int], key: str) -> str | None:
        self.events.append((size, key, 0, 0, 0))
        return key

    def get_cursor_coords(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        return self.cursor

    def cols_max(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> int:
        return max(len(self.text), size[0])

    def hscroll_viewport(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> tuple[int, int]:
        return 0, size[0]

    def get_hscrollpos(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> int:
        return min(self.pos, max(0, len(self.text) - size[0]))

    def scroll_to(self, size: tuple[int] | tuple[int, int], position: int) -> None:
        self.pos = max(0, min(position, len(self.text) - size[0]))
        self._invalidate()

    def mouse_event(self, size, event, button, col, row, focus) -> bool:
        self.events.append((size, event, button, col, row))
        if event == "mouse press" and button in {urwid.MouseButton.WHEEL_LEFT, urwid.MouseButton.WHEEL_RIGHT}:
            step = 1 if button == urwid.MouseButton.WHEEL_RIGHT else -1
            self.scroll_to(size, self.get_hscrollpos(size) + step)
            return True
        return False


class StripFake(StripWithoutSetter):
    """A strip that can be scrolled to a position from the bar."""

    def set_hscrollpos(self, size: tuple[int] | tuple[int, int], position: int, focus: bool = False) -> None:
        self.scroll_to(size, position)


class TestHorizontalScrollBar(unittest.TestCase):
    """HorizontalScrollBar around a widget of the horizontal scroll protocol."""

    TEXT = "abcdefghijklmnopqrst"  # 20 columns

    def bar(self, **kwargs: typing.Any) -> tuple[urwid.HorizontalScrollBar, StripFake]:
        strip = kwargs.pop("strip", None) or StripFake(self.TEXT)
        return urwid.HorizontalScrollBar(strip, "#", ".", **kwargs), strip

    @staticmethod
    def text(widget: urwid.Widget, size: tuple[int, ...]) -> list[str]:
        return [line.decode() for line in widget.render(size).text]

    def test_visible_side_and_size(self) -> None:
        """The bar row is drawn by visible, on the chosen side, for box and flow sizes."""
        for side, visible, size, expected in (
            ("bottom", None, (10,), ["abcdefghij", "#####....."]),
            ("top", None, (10,), ["#####.....", "abcdefghij"]),
            ("bottom", None, (10, 3), ["abcdefghij", "          ", "#####....."]),
            ("top", None, (10, 3), ["#####.....", "abcdefghij", "          "]),
            ("bottom", None, (20,), ["abcdefghijklmnopqrst"]),
            ("bottom", True, (20,), ["abcdefghijklmnopqrst", "####################"]),
            ("bottom", False, (10,), ["abcdefghij"]),
            ("bottom", False, (10, 2), ["abcdefghij", "          "]),
        ):
            with self.subTest(side=side, visible=visible, size=size):
                bar, _strip = self.bar(side=side, visible=visible)
                self.assertEqual(expected, self.text(bar, size))
                if len(size) == 1:
                    self.assertEqual(len(expected), bar.rows(size))

    def test_small_sizes(self) -> None:
        """A size with no room for the bar gives the whole size to the widget; markers need 4 columns."""
        for size, expected in (
            ((0, 3), [b"", b"", b""]),
            ((10, 1), [b"abcdefghij"]),
            ((10, 0), []),
            ((1,), [b"a", b"#"]),
            ((3,), [b"abc", b"#.."]),
            ((4,), [b"abcd", b"<#.>"]),
        ):
            with self.subTest(size=size):
                bar, _strip = self.bar(end_markers=("<", ">"))
                self.assertEqual(expected, bar.render(size).text)

    def test_thumb_positions(self) -> None:
        """The thumb is at the start, in between and at the end, and touches an end only at that end."""
        bar, strip = self.bar()
        for pos, expected in (
            (0, "#####....."),
            (1, ".#####...."),
            (5, "..#####..."),
            (9, "....#####."),
            (10, ".....#####"),
        ):
            with self.subTest(pos=pos):
                strip.pos = pos
                strip._invalidate()
                self.assertEqual(expected, self.text(bar, (10,))[1])

    def test_short_tracks(self) -> None:
        """A short track keeps cells for the thumb to move in while content is hidden."""
        bar, strip = self.bar(strip=StripFake("abcde"), end_markers=("<", ">"))
        # 5 columns in a viewport of 4: a track of 2 cells, one position each
        self.assertEqual("<#.>", self.text(bar, (4,))[1])
        strip.set_hscrollpos((4,), 1)
        self.assertEqual("<.#>", self.text(bar, (4,))[1])
        # a track of 2 cells with more than one position to hide: only position 0 is at the start
        bar, strip = self.bar(end_markers=("<", ">"))
        for pos, expected in ((0, "<#.>"), (1, "<.#>"), (8, "<.#>"), (16, "<.#>")):
            with self.subTest(pos=pos):
                strip.set_hscrollpos((4,), pos)
                self.assertEqual(expected, self.text(bar, (4,))[1])

    def test_track_of_one_cell(self) -> None:
        """A press and a drag on a track of one cell set nothing; the wheel on the bar still steps."""
        bar, strip = self.bar()
        self.assertEqual(["a", "#"], self.text(bar, (1,)))
        for event in ("mouse press", "mouse drag", "mouse release"):
            self.assertTrue(bar.mouse_event((1,), event, 1, 0, 1, False))
            self.assertEqual(0, strip.pos)
        self.assertTrue(bar.mouse_event((1,), "mouse press", urwid.MouseButton.WHEEL_RIGHT, 0, 1, False))
        self.assertEqual(1, strip.pos)

    def test_marker_press_steps(self) -> None:
        """A marker press is a wheel step to the widget, with or without set_hscrollpos; its drag does nothing."""
        for strip_type in (StripFake, StripWithoutSetter):
            with self.subTest(strip=strip_type.__name__):
                strip = strip_type(self.TEXT)
                bar, _strip = self.bar(strip=strip, end_markers=("<", ">"))
                self.assertTrue(bar.mouse_event((10,), "mouse press", 1, 9, 1, False))
                self.assertEqual(((10,), "mouse press", urwid.MouseButton.WHEEL_RIGHT, 0, 0), strip.events[-1])
                self.assertTrue(bar.mouse_event((10,), "mouse drag", 1, 5, 1, False))
                self.assertTrue(bar.mouse_event((10,), "mouse release", 1, 5, 1, False))
                self.assertEqual(1, len(strip.events))

    def test_thumb_drag_and_track_jump(self) -> None:
        """A press on the thumb grabs it, a drag moves it, also over the widget's row; the trough jumps."""
        bar, strip = self.bar()
        self.assertTrue(bar.mouse_event((10,), "mouse press", 1, 2, 1, False))
        self.assertEqual(0, strip.pos)
        self.assertTrue(bar.mouse_event((10,), "mouse drag", 1, 4, 0, False))  # over the widget's row
        self.assertEqual("..#####...", self.text(bar, (10,))[1])
        self.assertTrue(bar.mouse_event((10,), "mouse release", 1, 4, 0, False))
        self.assertTrue(bar.mouse_event((10,), "mouse press", 1, 9, 1, False))
        self.assertEqual(".....#####", self.text(bar, (10,))[1])
        self.assertEqual([], strip.events)

    def test_thumb_press_without_setter(self) -> None:
        """Without set_hscrollpos a press on the thumb or the trough is not handled."""
        bar, strip = self.bar(strip=StripWithoutSetter(self.TEXT))
        self.assertFalse(bar.mouse_event((10,), "mouse press", 1, 2, 1, False))
        self.assertFalse(bar.mouse_event((10,), "mouse press", 1, 8, 1, False))
        self.assertEqual(0, strip.pos)

    def test_other_events_on_the_bar(self) -> None:
        """The horizontal wheel on the bar row goes to the widget's row nearest to the bar; others are not handled."""
        for side, size, bar_row, nearest in (
            ("bottom", (10, 4), 3, 2),
            ("top", (10, 4), 0, 0),
            ("bottom", (10,), 1, 0),
        ):
            with self.subTest(side=side, size=size):
                bar, strip = self.bar(side=side)
                self.assertTrue(bar.mouse_event(size, "mouse press", urwid.MouseButton.WHEEL_RIGHT, 3, bar_row, False))
                ow_size = (10, 3) if len(size) > 1 else size
                self.assertEqual((ow_size, "mouse press", urwid.MouseButton.WHEEL_RIGHT, 3, nearest), strip.events[-1])
                self.assertFalse(bar.mouse_event(size, "mouse press", 3, 3, bar_row, False))
                self.assertEqual(1, len(strip.events))

    def test_blank_cells_beside_the_viewport(self) -> None:
        """A press on the bar row outside the viewport is not handled, and the drag after it moves nothing."""

        class Inset(StripFake):
            """A strip whose scrolling part starts at column 2 and leaves the last column."""

            def hscroll_viewport(self, size, focus=False):
                return 2, size[0] - 3

        strip = Inset(self.TEXT)
        bar = urwid.HorizontalScrollBar(strip, "#", ".")
        strip.set_hscrollpos((10,), 5)
        self.assertEqual("  .##.... ", self.text(bar, (10,))[1])
        for col in (0, 1, 9):
            with self.subTest(col=col):
                self.assertFalse(bar.mouse_event((10,), "mouse press", 1, col, 1, False))
                self.assertTrue(bar.mouse_event((10,), "mouse drag", 1, 5, 1, False))
                self.assertTrue(bar.mouse_event((10,), "mouse release", 1, 5, 1, False))
                self.assertEqual(5, strip.pos)

    def test_events_reach_the_widget_below_a_top_bar(self) -> None:
        """Mouse events, keys and the cursor of the widget are moved past a bar on top, before any render."""
        strip = StripFake(self.TEXT, cursor=(3, 0))
        bar, _strip = self.bar(strip=strip, side="top")
        self.assertEqual((3, 1), bar.get_cursor_coords((10,)))
        self.assertEqual("x", bar.keypress((10, 3), "x"))
        self.assertEqual(((10, 2), "x", 0, 0, 0), strip.events[-1])
        bar.mouse_event((10, 3), "mouse press", 1, 4, 2, False)
        self.assertEqual(((10, 2), "mouse press", 1, 4, 1), strip.events[-1])

    def test_resize_without_render(self) -> None:
        """A click at a new size uses that size: content that fitted and no longer fits gets the bar, and back."""
        bar, strip = self.bar()
        self.assertEqual(1, len(bar.render((20,)).text))
        self.assertTrue(bar.mouse_event((10,), "mouse press", 1, 9, 1, False))
        self.assertEqual(10, strip.pos)
        self.assertEqual(2, len(bar.render((10,)).text))
        bar.mouse_event((20,), "mouse press", 1, 9, 1, False)
        self.assertEqual(10, strip.pos)  # no bar row at 20 columns: the press reached the widget's row 1

    def test_attr_map_between(self) -> None:
        """An AttrMap between the bar and the widget is passed through for rendering, the mouse and the cursor."""
        strip = StripFake(self.TEXT, cursor=(2, 0))
        bar = urwid.HorizontalScrollBar(urwid.AttrMap(urwid.AttrMap(strip, "a"), "b"), "#", ".", side="top")
        self.assertEqual(["#####.....", "abcdefghij"], self.text(bar, (10,)))
        self.assertTrue(bar.mouse_event((10,), "mouse press", 1, 9, 0, False))
        self.assertEqual(10, strip.pos)
        self.assertEqual((2, 1), bar.get_cursor_coords((10,)))
        self.assertIs(strip, bar.scrolling_base_widget)

    def test_other_decorations_refused(self) -> None:
        """A decoration that changes the size or the columns is refused, also when assigned later."""
        strip = StripFake(self.TEXT)
        with self.assertRaisesRegex(TypeError, "Padding"):
            urwid.HorizontalScrollBar(urwid.Padding(strip, left=1))
        with self.assertRaisesRegex(TypeError, "Not a horizontally scrollable"):
            urwid.HorizontalScrollBar(urwid.Text("a"))
        bar = urwid.HorizontalScrollBar(strip)
        with self.assertRaisesRegex(TypeError, "LineBox"):
            bar.original_widget = urwid.LineBox(strip)
        self.assertIs(strip, bar.original_widget)

    def test_side_validated(self) -> None:
        """The side is "top" or "bottom", and the end markers a pair."""
        with self.assertRaises(ValueError):
            self.bar(side="left")
        with self.assertRaises(ValueError):
            self.bar(end_markers=("<",))


class TestScrollBarAroundHorizontalScrollBar(unittest.TestCase):
    """ScrollBar around a HorizontalScrollBar around a Scrollable: both axes, with a blank corner cell."""

    SIZE = (12, 6)

    @staticmethod
    def lines(count: int, width: int) -> list[str]:
        return [f"{index:02}" + string.ascii_lowercase[: width - 2] for index in range(count)]

    def bars(
        self,
        count: int = 12,
        width: int = 20,
        *,
        side: typing.Literal["top", "bottom"] = "bottom",
        **options: typing.Any,
    ) -> tuple[urwid.ScrollBar, urwid.Scrollable]:
        scrollable = urwid.Scrollable(FixedLines(*self.lines(count, width)))
        bars = urwid.ScrollBar(urwid.HorizontalScrollBar(scrollable, "#", ".", side=side), "|", " ", **options)
        return bars, scrollable

    def test_corner_and_end_of_the_rows(self) -> None:
        """The track spans the scrolled rows only, and at the last row the thumb ends beside it."""
        content = [f"{index:02}abcdefghi" for index in range(12)]
        for side, start, end in (
            (
                "bottom",
                [*(row + mark for row, mark in zip(content[:5], "||   ", strict=True)), "######..... "],
                [*(row + mark for row, mark in zip(content[7:], "   ||", strict=True)), "######..... "],
            ),
            (
                "top",
                ["######..... ", *(row + mark for row, mark in zip(content[:5], "||   ", strict=True))],
                ["######..... ", *(row + mark for row, mark in zip(content[7:], "   ||", strict=True))],
            ),
        ):
            with self.subTest(side=side):
                bars, scrollable = self.bars(side=side)
                self.assertEqual(tuple(start), bars.render(self.SIZE, True).decoded_text)
                self.assertIsNone(bars.keypress(self.SIZE, "end"))
                self.assertEqual(tuple(end), bars.render(self.SIZE, True).decoded_text)
                self.assertEqual(7, scrollable.get_scrollpos())

    def test_drag_and_wheel_reach_the_last_row(self) -> None:
        """A thumb drag to the last row of the bar column and the wheel both stop at the last row, not before it.

        With the horizontal bar at the bottom, the drag ends on the corner cell.
        """
        for side, first in (("bottom", 0), ("top", 1)):
            with self.subTest(side=side):
                bars, scrollable = self.bars(side=side)
                bars.render(self.SIZE, True)
                self.assertTrue(bars.mouse_event(self.SIZE, "mouse press", 1, 11, first, True))
                self.assertTrue(bars.mouse_event(self.SIZE, "mouse drag", 1, 11, 5, True))
                self.assertTrue(bars.mouse_event(self.SIZE, "mouse release", 1, 11, 5, True))
                self.assertEqual(7, scrollable.get_scrollpos())
                for col in (3, 11):
                    scrollable.set_scrollpos(0)
                    for _ in range(10):
                        bars.mouse_event(self.SIZE, "mouse press", urwid.MouseButton.WHEEL_DOWN, col, first, True)
                    self.assertEqual(7, scrollable.get_scrollpos())

    def test_wheel_without_the_vertical_bar(self) -> None:
        """With visible=False the wheel still stops at the last row the horizontal bar leaves room for."""
        bars, scrollable = self.bars(visible=False)
        self.assertEqual(("00abcdefghij", "#######....."), bars.render(self.SIZE, True).decoded_text[::5])
        for _ in range(10):
            bars.mouse_event(self.SIZE, "mouse press", urwid.MouseButton.WHEEL_DOWN, 3, 0, True)
        self.assertEqual(7, scrollable.get_scrollpos())

    def test_corner_press(self) -> None:
        """A press on the corner is not handled, and the drag and release after it do nothing."""
        for side, corner in (("bottom", 5), ("top", 0)):
            with self.subTest(side=side):
                bars, scrollable = self.bars(side=side)
                bars.render(self.SIZE, True)
                self.assertFalse(bars.mouse_event(self.SIZE, "mouse press", 1, 11, corner, True))
                self.assertTrue(bars.mouse_event(self.SIZE, "mouse drag", 1, 11, 3, True))
                self.assertTrue(bars.mouse_event(self.SIZE, "mouse release", 1, 11, 3, True))
                self.assertEqual(0, scrollable.get_scrollpos())

    def test_each_bar_needs_the_room_the_other_leaves(self) -> None:
        """With visible=None, each bar is drawn when the other bar's row or column makes the content overflow."""
        for count, width, expected in (
            (5, 20, [*(f"{index:02}abcdefghij" for index in range(5)), "#######....."]),
            (6, 20, [*(f"{index:02}abcdefghi" + mark for index, mark in enumerate("|||| ")), "######..... "]),
            (12, 12, [*(f"{index:02}abcdefghi" + mark for index, mark in enumerate("||   ")), "##########. "]),
            (5, 12, [*(f"{index:02}abcdefghij" for index in range(5)), " " * 12]),
        ):
            with self.subTest(count=count, width=width):
                bars, _scrollable = self.bars(count, width)
                self.assertEqual(tuple(expected), bars.render(self.SIZE).decoded_text)

    def test_end_markers_beside_the_rows_through_attr_map(self) -> None:
        """End markers sit beside the scrolled rows, also with an AttrMap between the two bars."""
        scrollable = urwid.Scrollable(FixedLines(*self.lines(12, 20)))
        bars = urwid.ScrollBar(
            urwid.AttrMap(urwid.HorizontalScrollBar(scrollable, "#", "."), "body"),
            "|",
            " ",
            end_markers=("^", "v"),
        )
        self.assertEqual(
            (
                "00abcdefghi^",
                "01abcdefghi|",
                "02abcdefghi ",
                "03abcdefghi ",
                "04abcdefghiv",
                "######..... ",
            ),
            bars.render(self.SIZE).decoded_text,
        )
        self.assertTrue(bars.mouse_event(self.SIZE, "mouse press", 1, 11, 4, True))
        self.assertEqual(1, scrollable.get_scrollpos())
