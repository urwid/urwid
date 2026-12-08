from __future__ import annotations

import typing
import unittest

import urwid
import urwid.testing
from tests.widgets.table.util import Column

if typing.TYPE_CHECKING:
    from collections.abc import Callable

_Event = tuple[str, int, int, int]
# the widget, its size, the events that grab and release the thumb, and the selection drag that follows
_Case = tuple[urwid.Widget, tuple[int, int], tuple[_Event, ...], tuple[_Event, ...]]
# a selection drag started in the Edit at the top left and carried to the bottom right corner, over the bar
_SELECT: tuple[_Event, ...] = (
    ("mouse press", 1, 1, 0),
    ("mouse drag", 1, 5, 0),
    ("mouse drag", 1, 21, 5),
    ("mouse release", 1, 21, 5),
)


def _edit() -> urwid.Edit:
    return urwid.Edit("", "some text", allow_select=True)


def _scroll_bar() -> _Case:
    bar = urwid.ScrollBar(urwid.Scrollable(urwid.Pile([urwid.Text(str(i)) for i in range(60)])))
    top = urwid.Columns([(12, urwid.Filler(_edit(), "top")), (10, bar)])
    grab = (("mouse press", 1, 21, 0), ("mouse drag", 1, 21, 2), ("mouse release", 1, 3, 1))
    return top, (22, 6), grab, _SELECT


def _table_scroll_bar() -> _Case:
    table = urwid.Table([Column("A")], [[str(i)] for i in range(60)], scrollbar=True, scrollbar_scroll_by_focus=True)
    top = urwid.Columns([(12, urwid.Filler(_edit(), "top")), (10, table)])
    grab = (("mouse press", 1, 21, 1), ("mouse drag", 1, 21, 3), ("mouse release", 1, 3, 1))
    return top, (22, 6), grab, _SELECT


def _table_overflow_bar() -> _Case:
    table = urwid.Table(
        [Column(name) for name in "ABCDEFGHIJ"],
        [list("0123456789")] * 3,
        overflow="scroll",
        overflow_scrollbar=True,
    )
    top = urwid.Pile([("pack", _edit()), table])
    grab = (("mouse press", 1, 1, 5), ("mouse drag", 1, 4, 5), ("mouse release", 1, 3, 0))
    select = (("mouse press", 1, 1, 0), ("mouse drag", 1, 6, 0), ("mouse drag", 1, 11, 5), ("mouse release", 1, 11, 5))
    return top, (12, 6), grab, select


class ScrollBarDragReleaseTest(unittest.TestCase):
    """A scroll bar ends its press when the release goes to another widget, through the running loop."""

    def test_release_elsewhere_ends_the_press(self) -> None:
        """A drag started in another widget and carried over the bar after such a release does not scroll it."""
        cases: tuple[tuple[str, Callable[[], _Case]], ...] = (
            ("ScrollBar", _scroll_bar),
            ("Table scroll bar", _table_scroll_bar),
            ("Table overflow bar", _table_overflow_bar),
        )
        for label, make in cases:
            with self.subTest(label):
                top, size, grab, select = make()
                loop = urwid.MainLoop(top, screen=urwid.testing.ScriptedScreen(size=size))

                def screen(top: urwid.Widget = top, size: tuple[int, int] = size) -> list[bytes]:
                    return top.render(size, focus=True).text

                def send(events: tuple[_Event, ...], loop: urwid.MainLoop = loop) -> None:
                    # each event is dispatched after a draw, as the loop does, since the bar needs its last layout
                    for event in events:
                        screen()
                        loop.process_input([event])

                start = screen()
                send(grab)
                grabbed = screen()
                send(select)

                self.assertNotEqual(start, grabbed)  # the grab itself scrolled
                self.assertEqual(grabbed, screen())
