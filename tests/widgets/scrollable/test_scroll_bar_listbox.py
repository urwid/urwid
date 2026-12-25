from __future__ import annotations

import itertools
import string
import typing
import unittest

import urwid
import urwid.testing
from tests.widgets.scrollable.util import LGPL_HEADER, ColumnRecorder, trivial_AttrMap

if typing.TYPE_CHECKING:
    from collections.abc import Iterable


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

    def test_mouse_drag_uses_position_at_index(self) -> None:
        """A click moves to the position position_at_index() gives, and walks to it when that is None."""

        class IndexedWalker(urwid.SimpleFocusListWalker):
            def __init__(self, contents: Iterable[urwid.Text], answer: bool) -> None:
                super().__init__(contents)
                self.answer = answer
                self.asked: list[int] = []
                self.steps = 0

            def position_at_index(self, index: int) -> int | None:
                self.asked.append(index)
                return index if self.answer else None

            def get_next(self, position: int) -> tuple[typing.Any, typing.Any]:
                self.steps += 1
                return super().get_next(position)

        reduced_size = (10, 5)
        scrollbar_col = reduced_size[0] - 1
        for answer in (True, False):
            with self.subTest(answer=answer):
                walker = IndexedWalker([urwid.Text(f"line{index}") for index in range(100)], answer)
                widget = urwid.ScrollBar(urwid.ListBox(walker), scroll_by_focus=True)
                widget.render(reduced_size)
                walker.steps = 0
                self.assertTrue(widget.mouse_event(reduced_size, "mouse press", 1, scrollbar_col, 3, True))
                # the view is laid out a few times either way, and walking adds a step per position
                steps = walker.steps
                widget.mouse_event(reduced_size, "mouse release", 0, scrollbar_col, 3, True)
                self.assertEqual(1, len(walker.asked))
                self.assertIn(f"line{walker.asked[0]}", widget.render(reduced_size).text[0].decode())
                if answer:
                    self.assertLess(steps, walker.asked[0])
                else:
                    self.assertGreaterEqual(steps, walker.asked[0])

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

    def test_mouse_event_before_first_render_and_after_resize(self) -> None:
        """Clicks reach the wrapped ListBox at the current size before the first render and after a resize."""
        boxes = [urwid.CheckBox(f"b{idx}") for idx in range(10)]
        listbox = urwid.ListBox(urwid.SimpleFocusListWalker(boxes), flow=True)
        widget = urwid.ScrollBar(listbox)

        self.assertTrue(widget.mouse_event((10, 4), "mouse press", 1, 1, 1, True))
        self.assertEqual(1, listbox.focus_position)
        self.assertTrue(boxes[1].state)

        widget.render((10, 3), focus=True)
        self.assertTrue(widget.mouse_event((10, 8), "mouse press", 1, 1, 6, True))
        self.assertEqual(6, listbox.focus_position)
        self.assertTrue(boxes[6].state)

        listbox.focus_position = 0
        widget.render((10, 2), focus=True)
        self.assertTrue(widget.mouse_event((10,), "mouse press", 1, 1, 4, True))
        self.assertEqual(4, listbox.focus_position)
        self.assertTrue(boxes[4].state)

    def test_get_cursor_coords_after_content_overflow_at_same_size(self) -> None:
        """Cursor coordinates account for a newly needed left scrollbar before the next render."""
        walker = urwid.SimpleFocusListWalker([urwid.Edit("", "ab")])
        widget = urwid.ScrollBar(urwid.ListBox(walker), side="left")
        size = (10, 2)
        self.assertEqual((2, 0), widget.render(size, focus=True).cursor)

        walker.extend(urwid.Edit("", f"x{idx}") for idx in range(4))
        self.assertEqual((3, 0), widget.get_cursor_coords(size))
        self.assertEqual((3, 0), widget.render(size, focus=True).cursor)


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

        class IndexedWalker(HintedWalker):
            def position_index(self, position: int) -> int:
                return position

        indexed = urwid.ScrollBar(urwid.ListBox(IndexedWalker((f"Line {idx:02}") for idx in range(1, 51))))
        indexed.original_widget.focus_position = 19
        self.assertEqual(widget.render(size).decoded_text, indexed.render(size).decoded_text)
        # The first render after a focus move lays out the old focus as well; a later render shows whether the
        # positions above the view are walked to the top, which position_index avoids.
        for scroll_bar, walks in ((widget, True), (indexed, False)):
            listbox = scroll_bar.original_widget
            listbox.body.requested_numbers.clear()
            listbox._invalidate()
            scroll_bar.render(size)
            self.assertEqual(walks, 0 in listbox.body.requested_numbers)
