"""Type checker fixture for the GroupedListWalker.

mypy and Pyrefly check this module; nothing in it runs.
"""

from __future__ import annotations

import typing

if typing.TYPE_CHECKING:
    from typing import assert_type

    import urwid

    def grouped_walker() -> None:
        """Type the groups, the positions and the signals' subjects."""
        walker = urwid.GroupedListWalker(maxlen=1000, group_maxlen=200, follow_end=True)
        group = walker.add_group(("bold", "Build"), rows=[urwid.Text("compiling")], expanded=True)
        assert_type(group, urwid.RowGroup)
        assert_type(group.header, urwid.CollapsibleTitle)
        assert_type(group.first, int)
        assert_type(group.maxlen, int | None)
        group.append(urwid.Text("linking"))
        group.extend(urwid.Text(line) for line in ("a", "b"))
        group.pinned = urwid.Text("summary")
        group.pinned = None
        assert_type(urwid.RowGroup.PINNED, int)
        walker.add_group("Deploy", pinned=urwid.Text("3 of 5 nodes"))
        assert_type(walker.groups, tuple[urwid.RowGroup, ...])
        _widget, position = walker.get_focus()
        if position is not None:
            assert_type(position, tuple[urwid.RowGroup, int | None])
        walker.set_focus((group, None))
        urwid.ListBox(walker)
