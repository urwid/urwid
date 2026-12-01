"""Type checker fixture for the widgets ScrollBar accepts.

mypy and Pyrefly check this module; nothing in it runs.
The line carrying an ignore pins a checker-visible behaviour: once the behaviour changes, the ignore is unused and
mypy's warn_unused_ignores fails the check.
"""

from __future__ import annotations

import typing

if typing.TYPE_CHECKING:
    from typing import assert_type

    import urwid

    def decorated(listbox: urwid.ListBox[int]) -> None:
        """Accept a decoration of a box widget, and type the result with it."""
        assert_type(
            urwid.ScrollBar(urwid.AttrMap(listbox, "body")),
            urwid.ScrollBar[urwid.AttrMap[urwid.ListBox[int]]],
        )
        assert_type(
            urwid.ScrollBar(urwid.Padding(listbox, left=1)),
            urwid.ScrollBar[urwid.Padding[urwid.ListBox[int]]],
        )

    def not_a_box_widget(text: urwid.Text) -> None:
        """Reject a widget that is not a box widget."""
        urwid.ScrollBar(text)  # type: ignore[type-var]

    def wheel_step(listbox: urwid.ListBox[int]) -> None:
        """Accept the rows a wheel notch scrolls as a keyword-only int."""
        urwid.ScrollBar(listbox, wheel_step=3)
        urwid.ScrollBar(listbox, wheel_step="3")  # type: ignore[arg-type]

    def horizontal(table: urwid.Table) -> None:
        """Type a horizontal bar with the widget it wraps, and its protocol."""
        assert_type(urwid.HorizontalScrollBar(table, side="top"), urwid.HorizontalScrollBar[urwid.Table])
        urwid.HorizontalScrollBar(table, thumb_char=urwid.HorizontalScrollBar.Symbols.MEDIUM_SHADE)
        urwid.HorizontalScrollBar(table, side="left")  # type: ignore[arg-type]
        assert_type(table.get_hscrollpos((10,)), int)
        assert_type(table.hscroll_viewport((10, 3)), tuple[int, int])

    def horizontal_scrollable(text: urwid.BigText) -> None:
        """Type a horizontal bar around a Scrollable, which supports the protocol."""
        scrollable = urwid.Scrollable(text)
        assert_type(urwid.HorizontalScrollBar(scrollable), urwid.HorizontalScrollBar[urwid.Scrollable[urwid.BigText]])
        assert_type(scrollable.get_hscrollpos((10, 3)), int)
        scrollable.set_hscrollpos((10, 3), 2)
