from __future__ import annotations

import itertools
import string
import unittest

import urwid
import urwid.testing
from tests.widgets.scrollable.util import LGPL_HEADER, ColumnRecorder, trivial_AttrMap
from urwid.util import apply_target_encoding, get_encoding
from urwid.widget.scrollable import ScrollableError
from urwid.widget.scrollable._geometry import (
    _pos_at_thumb_offset,
    _thumb_extent,
    _thumb_offset,
)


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

    def test_mouse_wheel_before_first_render_and_after_resize(self) -> None:
        """Wheel events use the current size before the first render and after a resize."""
        short = urwid.Scrollable(urwid.Text("short"))
        widget = urwid.ScrollBar(short)
        self.assertTrue(widget.mouse_event((10, 5), "mouse press", 5, 1, 0, False))
        self.assertEqual(0, short.get_scrollpos())

        tall = urwid.Scrollable(urwid.Text("\n".join("abcdefg")))
        tall_bar = urwid.ScrollBar(tall)
        for _ in range(10):
            self.assertTrue(tall_bar.mouse_event((10, 3), "mouse press", 5, 1, 0, False))
        self.assertEqual(4, tall.get_scrollpos())

        tall_bar.render((10, 3))
        tall.set_scrollpos(0)
        self.assertTrue(tall_bar.mouse_event((10, 7), "mouse press", 5, 1, 0, False))
        self.assertEqual(0, tall.get_scrollpos())

    def test_mouse_event_uses_current_size_after_visibility_change(self) -> None:
        """Changing visibility updates the size passed to the wrapped widget before the next render."""
        seen: list[tuple[tuple[int, int], int, int]] = []

        class SizeRecorder(urwid.Scrollable):
            def mouse_event(self, size, event, button, col, row, focus):
                seen.append((size, col, row))
                return super().mouse_event(size, event, button, col, row, focus)

        widget = urwid.ScrollBar(SizeRecorder(urwid.Text("0123456789")), visible=True)
        widget.render((10, 3))
        widget.visible = False
        widget.mouse_event((10, 3), "mouse press", 1, 9, 0, True)
        self.assertEqual([((10, 3), 9, 0)], seen)

    def test_focused_geometry_updates_when_bar_changes_at_same_size(self) -> None:
        """Cursor coordinates reflect visibility, width, and content overflow changes before the next render."""
        edit = urwid.Edit("", "abc", multiline=True)
        widget = urwid.ScrollBar(urwid.Scrollable(edit), side="left", visible=True)
        size = (10, 2)
        self.assertEqual((4, 0), widget.render(size, focus=True).cursor)
        self.assertEqual((4, 0), widget.get_cursor_coords(size))

        widget.visible = False
        self.assertEqual((3, 0), widget.get_cursor_coords(size))
        self.assertEqual((3, 0), widget.render(size, focus=True).cursor)

        widget.visible = True
        widget.scrollbar_width = 3
        self.assertEqual((6, 0), widget.get_cursor_coords(size))
        self.assertEqual((6, 0), widget.render(size, focus=True).cursor)

        widget.scrollbar_width = 1
        widget.visible = None
        self.assertEqual((3, 0), widget.render(size, focus=True).cursor)
        edit.set_edit_text("a\nb\nc", edit_pos=5)
        self.assertEqual((2, 1), widget.get_cursor_coords(size))
        self.assertEqual((2, 1), widget.render(size, focus=True).cursor)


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
