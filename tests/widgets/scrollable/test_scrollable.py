from __future__ import annotations

import itertools
import string
import typing
import unittest
import warnings

import urwid
import urwid.testing
from tests.widgets.scrollable.util import (
    LGPL_HEADER,
    ColumnRecorder,
    FixedLines,
    trivial_AttrMap,
)
from urwid.widget.scrollable import ScrollableError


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

    def test_keys_reach_a_selectable_widget_whatever_the_last_render(self) -> None:
        """A selectable widget gets its keys before any render and after one out of focus, fitting the view or not."""
        size = (10, 3)
        for text in ("abc", "\n".join("abcdefgh")):
            for render_focus in (None, False, True):
                with self.subTest(lines=text.count("\n") + 1, render_focus=render_focus):
                    edit = urwid.Edit(edit_text=text, multiline=True)
                    widget = urwid.Scrollable(edit)
                    if render_focus is not None:
                        widget.render(size, render_focus)
                    self.assertIsNone(widget.keypress(size, "x"))
                    self.assertEqual(text + "x", edit.edit_text)

    def test_keys_reach_a_fitting_selectable_widget_without_a_cursor(self) -> None:
        """A selectable widget that shows no cursor even in focus gets its keys while it fits the view."""

        class NoCursorWidget(urwid.Text):
            _selectable = True

            def keypress(self, size: tuple[int], key: str) -> str | None:
                self.set_text(self.text + key)
                return None

        size = (10, 3)
        for render_focus in (False, True):
            with self.subTest(render_focus=render_focus):
                inner = NoCursorWidget("a")
                widget = urwid.Scrollable(inner)
                widget.render(size, render_focus)
                self.assertIsNone(widget.keypress(size, "x"))
                self.assertEqual("ax", inner.text)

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

    def test_view_follows_the_cursor_after_a_resize(self) -> None:
        """A cursor that a smaller view would hide is scrolled into view, although the cursor did not move."""
        edit = urwid.Edit("", "a\nb\nc", multiline=True)
        widget = urwid.Scrollable(edit)
        self.assertEqual((1, 2), widget.render((10, 3), True).cursor)
        self.assertEqual((1, 1), widget.get_cursor_coords((10, 2)))
        canvas = widget.render((10, 2), True)
        self.assertEqual((1, 1), canvas.cursor)
        self.assertEqual(("b", "c"), tuple(row.rstrip() for row in canvas.decoded_text))

        # at an unchanged size the cursor counts as seen again, so the view can scroll away from it
        widget.set_scrollpos(0)
        self.assertEqual(("a", "b"), tuple(row.rstrip() for row in widget.render((10, 2), True).decoded_text))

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

    def test_page_keys_scroll_a_single_row_view(self) -> None:
        """A page of a view of one row is one row, as with page_keys="cursor"."""
        widget = urwid.Scrollable(urwid.Text("a\nb\nc"))
        size = (1, 1)
        for key, expected in (("page down", "b"), ("page down", "c"), ("page up", "b"), ("page up", "a")):
            with self.subTest(key=key, expected=expected):
                self.assertIsNone(widget.keypress(size, key))
                self.assertEqual([expected], urwid.testing.render_text(widget, size))
        self.assertEqual("page up", widget.keypress(size, "page up"))

    def test_scroll_keys_in_a_view_without_rows(self) -> None:
        """A container can leave the view no rows, such as an Overlay with a small relative height."""
        for key in ("up", "down", "page up", "page down", "home", "end"):
            with self.subTest(key=key):
                widget = urwid.Scrollable(urwid.Text("a\nb\nc"))
                widget.keypress((1, 0), key)
                self.assertEqual(0, widget.render((1, 0), True).rows())
                self.assertEqual(1, widget.render((1, 1), True).rows())


class TestScrollablePageCursor(unittest.TestCase):
    """page_keys="cursor": the page keys move the cursor by a page, and the view with it."""

    SIZE: typing.ClassVar[tuple[int, int]] = (10, 4)  # a page is 3 rows

    def make(self, text: str, edit_pos: int) -> tuple[urwid.Edit, urwid.Scrollable]:
        edit = urwid.Edit("", text, multiline=True, edit_pos=edit_pos)
        widget = urwid.Scrollable(edit, page_keys="cursor")
        widget.render(self.SIZE, True)
        return edit, widget

    def test_cursor_and_view_move_by_a_page(self) -> None:
        edit, widget = self.make("\n".join(f"line{index:02}" for index in range(20)), 10)  # row 1, column 3
        for key, cursor, scrollpos in (
            ("page down", (3, 4), 3),
            ("page down", (3, 7), 6),
            ("page up", (3, 4), 3),
            ("page up", (3, 1), 0),
            ("page up", (3, 0), 0),  # less than a page above: the first row
        ):
            with self.subTest(key=key, cursor=cursor):
                self.assertIsNone(widget.keypress(self.SIZE, key))
                canv = widget.render(self.SIZE, True)
                self.assertEqual(cursor, edit.get_cursor_coords((10,)))
                self.assertEqual(scrollpos, widget.get_scrollpos())
                self.assertEqual((3, cursor[1] - scrollpos), canv.cursor)
        self.assertEqual(["page up"], urwid.testing.press(widget, self.SIZE, "page up"))

    def test_last_row_returns_the_key(self) -> None:
        edit, widget = self.make("\n".join(f"line{index:02}" for index in range(8)), 0)
        self.assertEqual([], urwid.testing.press(widget, self.SIZE, "page down", "page down"))
        widget.render(self.SIZE, True)
        self.assertEqual((0, 6), edit.get_cursor_coords((10,)))
        self.assertIsNone(widget.keypress(self.SIZE, "page down"))
        widget.render(self.SIZE, True)
        self.assertEqual((0, 7), edit.get_cursor_coords((10,)))
        self.assertEqual(4, widget.get_scrollpos())
        self.assertEqual(["page down"], urwid.testing.press(widget, self.SIZE, "page down"))

    def test_preferred_column_survives_a_short_line(self) -> None:
        lines = ["abcdefgh"] * 10
        lines[3] = "ab"
        edit, widget = self.make("\n".join(lines), 6)
        self.assertIsNone(widget.keypress(self.SIZE, "page down"))
        widget.render(self.SIZE, True)
        self.assertEqual((2, 3), edit.get_cursor_coords((10,)))
        self.assertIsNone(widget.keypress(self.SIZE, "page down"))
        widget.render(self.SIZE, True)
        self.assertEqual((6, 6), edit.get_cursor_coords((10,)))

    def test_widget_without_a_cursor_scrolls_the_view(self) -> None:
        widget = urwid.Scrollable(urwid.Text("\n".join("abcdefghij")), page_keys="cursor")
        widget.render(self.SIZE, True)
        self.assertIsNone(widget.keypress(self.SIZE, "page down"))
        widget.render(self.SIZE, True)
        self.assertEqual(3, widget.get_scrollpos())

    def test_refused_row_scrolls_the_view(self) -> None:
        for label, widget_cursor in (
            # the row above the text is the caption's, which the Edit does not take
            (
                "caption",
                lambda: urwid.Edit("Title:\n", "\n".join(f"line{index:02}" for index in range(20)), True, edit_pos=14),
            ),
            # a page down lands on the Text, which the Pile cannot focus
            ("pile", lambda: urwid.Pile([urwid.Edit(), urwid.Text("\n" * 30), urwid.Edit()])),
        ):
            with self.subTest(label):
                content = widget_cursor()
                widget = urwid.Scrollable(content, page_keys="cursor")
                widget.set_scrollpos(3 if label == "caption" else 0)
                widget.render(self.SIZE, True)
                key = "page up" if label == "caption" else "page down"
                before = widget.get_scrollpos()
                self.assertIsNone(widget.keypress(self.SIZE, key))
                widget.render(self.SIZE, True)
                self.assertNotEqual(before, widget.get_scrollpos())

    def test_view_is_the_default(self) -> None:
        edit = urwid.Edit("", "\n".join(f"line{index:02}" for index in range(20)), multiline=True, edit_pos=0)
        widget = urwid.Scrollable(edit)
        self.assertEqual("view", widget.page_keys)
        widget.render(self.SIZE, True)
        self.assertIsNone(widget.keypress(self.SIZE, "page down"))
        widget.render(self.SIZE, True)
        self.assertEqual((0, 0), edit.get_cursor_coords((10,)))
        self.assertEqual(3, widget.get_scrollpos())

    def test_invalid_value(self) -> None:
        with self.assertRaises(ValueError):
            urwid.Scrollable(urwid.Edit(), page_keys="focus")  # type: ignore[arg-type]
        widget = urwid.Scrollable(urwid.Edit())
        with self.assertRaises(ValueError):
            widget.page_keys = "focus"  # type: ignore[assignment]
        self.assertEqual("view", widget.page_keys)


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

    def test_cursor_after_a_narrower_view(self) -> None:
        """A cursor that a narrower view would hide is scrolled into view, although the cursor did not move."""
        widget, _content = self.scrollable(cursor=(9, 0))
        self.assertEqual((9, 0), widget.render((10, 1), focus=True).cursor)
        canvas = widget.render(self.SIZE, focus=True)
        self.assertEqual(("23456789",), canvas.decoded_text)
        self.assertEqual((7, 0), canvas.cursor)

    def test_view_scrolled_away_from_the_cursor_in_a_scroll_bar(self) -> None:
        """In a ScrollBar with no bar drawn, the columns stay scrolled away from a cursor that did not move."""
        edit = urwid.Edit("", self.LINE, wrap="clip")
        edit.set_edit_pos(0)
        widget = urwid.Scrollable(edit, natural_width=True)
        scroll_bar = urwid.ScrollBar(widget)
        size = (10, 3)
        self.assertEqual((0, 0), scroll_bar.render(size, True).cursor)
        widget.set_hscrollpos(size, 5, True)
        canvas = scroll_bar.render(size, True)
        self.assertEqual("56789abcde", canvas.decoded_text[0])
        self.assertIsNone(canvas.cursor)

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
