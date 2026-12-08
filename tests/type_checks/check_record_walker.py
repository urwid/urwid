"""Type checker fixture for the RecordListWalker list walker.

mypy and Pyrefly check this module; nothing in it runs.
"""

from __future__ import annotations

import typing

if typing.TYPE_CHECKING:
    from collections.abc import Hashable, Iterable, Iterator
    from typing import assert_type

    import urwid

    def record_list_walker() -> None:
        """Type the walker over records of one type and widgets of another."""
        walker = urwid.RecordListWalker([1, 2, 3], lambda number: urwid.Text(str(number)), key=lambda number: number)
        assert_type(walker, urwid.RecordListWalker[int, urwid.Text])
        assert_type(walker.records, urwid.MonitoredFocusList[int])
        assert_type(walker[0], urwid.Text)
        assert_type(walker.get_focus(), tuple[urwid.Text, int] | tuple[None, None])
        assert_type(walker.positions(), Iterator[int])
        assert_type(walker.focus_key, Hashable)
        assert_type(walker.position(2), int)
        walker.focus_key = 3
        walker.refresh(1, 2)
        walker.sort(key=lambda number: -number, reverse=True)
        walker.records.append(4)
        urwid.ListBox(walker)

    def lazy_record_list_walker() -> None:
        """Type a walker over a lazy source."""

        def load(anchor: int | None, count: int, *, before: bool) -> Iterable[int]:
            start = (0 if anchor is None else anchor) + (-count if before else 1)
            return range(start, start + count)

        walker = urwid.RecordListWalker((), lambda number: urwid.Text(str(number)), load=load, maxlen=64, chunk=8)
        assert_type(walker, urwid.RecordListWalker[int, urwid.Text])
        assert_type(walker.load_more(), bool)
