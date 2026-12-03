"""Type checker fixture for the Collapsible widget.

mypy and Pyrefly check this module; nothing in it runs.
"""

from __future__ import annotations

import typing

if typing.TYPE_CHECKING:
    from collections.abc import Hashable, Mapping
    from typing import Literal, assert_type

    import urwid

    def collapsible(edit: urwid.Edit) -> None:
        """Accept markup, a flow widget or a header as the title, and type the parts and the positions."""
        widget = urwid.Collapsible("Title", edit, expanded=True)
        assert_type(widget.header, urwid.CollapsibleTitle)
        assert_type(widget.title, urwid.widget.AbstractWidget)
        assert_type(widget.body, urwid.widget.AbstractWidget)
        assert_type(widget.expanded, bool)
        assert_type(widget.focus_position, Literal["title", "body"])
        assert_type(widget.contents, Mapping[Literal["title", "body"], tuple[urwid.widget.AbstractWidget, None]])
        assert_type(widget.attr_map, dict[Hashable, Hashable] | None)
        widget.focus_position = "body"
        widget.title = ("bold", "New title")
        widget.indicators = (
            urwid.CollapsibleTitle.Symbols.TRIANGLE_RIGHT,
            urwid.CollapsibleTitle.Symbols.TRIANGLE_DOWN,
        )
        header = urwid.CollapsibleTitle(urwid.Text("Header"), expanded=False, focus_map="focused")
        urwid.Collapsible(header, urwid.SolidFill("#"))
        assert_type(header.indicators, tuple[str, str])
        header.toggle()
