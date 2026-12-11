#!/usr/bin/env python3
#
# Trivial data browser
#    This version:
#      Copyright (C) 2010  Rob Lanphier
#    Derived from browse.py in urwid distribution
#      Copyright (C) 2004-2007  Ian Ward
#
#    This library is free software; you can redistribute it and/or
#    modify it under the terms of the GNU Lesser General Public
#    License as published by the Free Software Foundation; either
#    version 2.1 of the License, or (at your option) any later version.
#
#    This library is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
#    Lesser General Public License for more details.
#
#    You should have received a copy of the GNU Lesser General Public
#    License along with this library; if not, write to the Free Software
#    Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
#
# Urwid web site: https://urwid.org/
#
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "urwid>=5.3",
# ]
# ///
"""
Urwid example tree view of a nested sample data structure.

Features:
- custom tree widgets and nodes over a built-in sample tree
- a TreeListBox to expand, collapse and move through it

The script reads and writes no files. It exits with status 0.
"""

from __future__ import annotations

import typing

import urwid
from urwid.display.themes import monokai_dark

if typing.TYPE_CHECKING:
    from collections.abc import Hashable
    from typing import NotRequired, Self


class SampleTree(typing.TypedDict):
    """Data for a single node of the example tree: a name and, for a parent node, its children."""

    name: str
    children: NotRequired[list[SampleTree]]


_ExampleNode = typing.TypeVar("_ExampleNode", bound="ExampleNode | ExampleParentNode")


class ExampleTreeWidget(urwid.TreeWidget[_ExampleNode]):
    """Display widget for tree nodes, with connector lines and leaves lined up with their parents."""

    leaf_icon = urwid.Text(urwid.TreeWidget.Symbols.SPACE)
    connector_lines = True
    line_attr = "line"

    def get_display_text(self) -> str | tuple[Hashable, str] | list[str | tuple[Hashable, str]]:
        """Return the node's name to display."""
        return self.get_node().get_value()["name"]


class ExampleNode(urwid.TreeNode[SampleTree]):
    """Data storage object for leaf nodes."""

    def load_widget(self) -> ExampleTreeWidget[Self]:
        """Return a new widget for this node."""
        return ExampleTreeWidget(self)


class ExampleParentNode(urwid.ParentNode[SampleTree]):
    """Data storage object for interior/parent nodes."""

    def load_widget(self) -> ExampleTreeWidget[Self]:
        """Return a new widget for this node."""
        return ExampleTreeWidget(self)

    def load_child_keys(self) -> tuple[int, ...]:
        """Return the indices of this node's children."""
        data = self.get_value()
        return tuple(range(len(data.get("children", []))))

    def load_child_node(
        self,
        key: int,  # type: ignore[override]  # We have explicit type
    ) -> ExampleParentNode | ExampleNode:
        """Return the child node at a given index.

        :param key: index of the child within this node's children
        :returns: an :class:`ExampleParentNode` if the child has children of its own, an :class:`ExampleNode`
                  otherwise
        """
        childdata = self.get_value().get("children", [])[key]
        childdepth = self.get_depth() + 1
        if "children" in childdata:
            return ExampleParentNode(childdata, parent=self, key=key, depth=childdepth)

        return ExampleNode(childdata, parent=self, key=key, depth=childdepth)


class ExampleTreeBrowser:
    """Interactive browser for the example tree."""

    # The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
    palette: typing.ClassVar = monokai_dark.THEME.palette(
        [
            ("body", "light gray", "black", None, "@text", "@background"),
            ("line", "dark gray", "black", None, "@comment", "@background"),
            ("focus", "black", "dark cyan", "standout", "@background", "@cyan"),
            ("head", "black", "dark green", "standout", "@background", "@green"),
            ("foot", "light gray", "black", None, "@panel_text", "@panel"),
            ("key", "light cyan", "black", "underline", "@cyan", "@panel"),
            ("title", "yellow,bold", "black", "bold", "@yellow,bold", "@panel"),
            ("flag", "dark gray", "black", None, "@comment", "@background"),
            ("error", "light red", "black", None, "@red", "@background"),
        ]
    )

    footer_text: typing.ClassVar[list[tuple[str, str] | str]] = [
        ("title", "Example Data Browser"),
        "    ",
        ("key", "UP"),
        ",",
        ("key", "DOWN"),
        ",",
        ("key", "PAGE UP"),
        ",",
        ("key", "PAGE DOWN"),
        "  ",
        ("key", "+"),
        ",",
        ("key", "-"),
        "  ",
        ("key", "LEFT"),
        "  ",
        ("key", "HOME"),
        "  ",
        ("key", "END"),
        "  ",
        ("key", "Q"),
    ]

    def __init__(self, data: SampleTree) -> None:
        """Initialize the tree view rooted at `data`."""
        self.topnode = ExampleParentNode(data)
        self.listbox = urwid.TreeListBox(urwid.TreeWalker(self.topnode))
        self.listbox.offset_rows = 1
        self.header = urwid.Text("")
        self.footer = urwid.AttrMap(urwid.Text(self.footer_text), "foot")
        self.view = urwid.Frame(
            urwid.AttrMap(self.listbox, "body"),
            header=urwid.AttrMap(self.header, "head"),
            footer=self.footer,
        )

    def main(self) -> None:
        """Run the program."""
        loop = urwid.MainLoop(self.view, self.palette, unhandled_input=self.unhandled_input)
        loop.run()

    def unhandled_input(self, k: str | tuple[str, int, int, int]) -> None:
        """Handle keys not consumed by the widgets: :kbd:`q` to exit.

        :param k: unhandled key or mouse event
        :raises urwid.ExitMainLoop: when the user presses :kbd:`q`
        """
        if k in {"q", "Q"}:
            raise urwid.ExitMainLoop


def get_example_tree() -> SampleTree:
    """Generate a quick 100 leaf tree for demo purposes.

    :returns: a parent node with 10 children, each having 10 children of their own
    """
    children: list[SampleTree] = []
    for i in range(10):
        grandchildren: list[SampleTree] = [{"name": "grandchild " + str(i) + "." + str(j)} for j in range(10)]
        children.append({"name": f"child {i!s}", "children": grandchildren})
    return {"name": "parent", "children": children}


def main() -> None:
    """Run the tree sample example program."""
    sample = get_example_tree()
    ExampleTreeBrowser(sample).main()


if __name__ == "__main__":
    main()
