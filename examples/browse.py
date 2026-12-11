#!/usr/bin/env python3
#
# Urwid example lazy directory browser / tree view
#    Copyright (C) 2004-2011  Ian Ward
#    Copyright (C) 2010  Kirk McDonald
#    Copyright (C) 2010  Rob Lanphier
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
Urwid example lazy directory browser / tree view.

Features:
- custom selectable widgets for files and directories
- custom message widgets to identify access errors and empty directories
- custom list walker for displaying widgets in a tree fashion
- outputs a quoted list of files and directories "selected" on exit
- copies the path in focus to the clipboard of the terminal (OSC 52)

It reads the directory tree from the current directory up and down as it is browsed, and writes no files.
On exit it prints the flagged names to standard output and exits with status 0.
"""

from __future__ import annotations

import itertools
import os
import re
import typing

import urwid
from urwid.display.themes import monokai_dark

if typing.TYPE_CHECKING:
    from collections.abc import Hashable

_TreeNode = typing.TypeVar("_TreeNode", bound="urwid.TreeNode[typing.Any]")


class FlagFileWidget(urwid.TreeWidget[_TreeNode]):
    """Tree widget that can be flagged, with a highlighted appearance while flagged."""

    # apply an attribute to the expand/unexpand icons
    unexpanded_icon = urwid.AttrMap(urwid.TreeWidget.unexpanded_icon, "dirmark")
    expanded_icon = urwid.AttrMap(urwid.TreeWidget.expanded_icon, "dirmark")

    def __init__(self, node: _TreeNode) -> None:
        """Initialize unflagged, wrapping the tree widget's display in an extra `AttrMap`."""
        super().__init__(node)
        # insert an extra AttrWrap for our own use; TreeWidget declares its wrapped widget as the Padding
        # pyrefly: ignore[bad-argument-type]
        self._w = urwid.AttrMap(self._w, None)  # type: ignore[assignment]
        self.flagged = False
        self.update_w()

    def selectable(self) -> bool:
        """Return whether this widget can take focus."""
        return True

    def keypress(self, size: tuple[int] | tuple[()], key: str) -> str | None:  # type: ignore[override]
        """Handle a keypress, passing any unhandled key on to :meth:`unhandled_keys`.

        :param size: render size passed by the parent widget
        :param key: key that was pressed
        :returns: the key if it was not handled, ``None`` otherwise
        """
        if (unhandled := super().keypress(size, key)) is not None:
            unhandled = self.unhandled_keys(size, unhandled)
        else:
            return None
        return unhandled

    def unhandled_keys(self, size: tuple[int] | tuple[()], key: str) -> str | None:
        """Override this method to intercept keystrokes in subclasses.

        Default behavior: toggle flagged on space, ignore other keys.

        :param size: render size passed by the parent widget
        :param key: key that was not handled by the base widget
        :returns: the key if it was not handled, ``None`` otherwise
        """
        if key == " ":
            self.flagged = not self.flagged
            self.update_w()
            return None

        return key

    def update_w(self) -> None:
        """Update the attributes of self.widget based on self.flagged."""
        if self.flagged:
            self._w.attr_map = {None: "flagged"}  # type: ignore[attr-defined]
            self._w.focus_map = {None: "flagged focus"}  # type: ignore[attr-defined]
        else:
            self._w.attr_map = {None: "body"}  # type: ignore[attr-defined]
            self._w.focus_map = {None: "focus"}  # type: ignore[attr-defined]


class FileTreeWidget(FlagFileWidget["FileNode"]):
    """Widget for individual files."""

    def __init__(self, node: FileNode) -> None:
        """Initialize and register this widget under its file's path."""
        super().__init__(node)
        path = node.get_value()
        add_widget(path, self)

    def get_display_text(self) -> str:
        """Return the file name to display."""
        return typing.cast("str", self.get_node().get_key())


class EmptyWidget(urwid.TreeWidget["EmptyNode"]):
    """A marker for expanded directories with no contents."""

    def get_display_text(self) -> str | tuple[Hashable, str] | list[str | tuple[Hashable, str]]:
        """Return the placeholder text shown for an empty directory."""
        return ("flag", "(empty directory)")


class ErrorWidget(urwid.TreeWidget["ErrorNode"]):
    """A marker for errors reading directories."""

    def get_display_text(self) -> str | tuple[Hashable, str] | list[str | tuple[Hashable, str]]:
        """Return the placeholder text shown for a directory that could not be read."""
        return ("error", "(error/permission denied)")


class DirectoryWidget(FlagFileWidget["DirectoryNode"]):
    """Widget for a directory."""

    def __init__(self, node: DirectoryNode) -> None:
        """Initialize, register this widget under its directory's path, and set its initial expanded state."""
        super().__init__(node)
        path = node.get_value()
        add_widget(path, self)
        self.expanded = starts_expanded(path)
        self.update_expanded_icon()

    def get_display_text(self) -> str:
        """Return the directory name to display, or the whole path for the root."""
        node = self.get_node()
        if node.get_depth() == 0:
            return node.get_value()

        return typing.cast("str", node.get_key())


class FileNode(urwid.TreeNode[str]):
    """Metadata storage for individual files."""

    def __init__(self, path: str, parent: DirectoryNode | None = None) -> None:
        """Initialize with the key and depth derived from `path`."""
        depth = os.path.splitdrive(path)[1].count(dir_sep())
        key = os.path.basename(path)
        super().__init__(path, key=key, parent=parent, depth=depth)

    def load_parent(self) -> DirectoryNode:
        """Return the (freshly loaded) parent directory node."""
        parentname, _myname = os.path.split(self.get_value())
        parent = DirectoryNode(parentname)
        parent.set_child_node(self.get_key(), self)
        return parent

    def load_widget(self) -> FileTreeWidget:
        """Return a new widget for this file."""
        return FileTreeWidget(self)


class EmptyNode(urwid.TreeNode[None]):
    """Placeholder child of a directory with no contents."""

    def load_widget(self) -> EmptyWidget:
        """Return a new widget for this placeholder."""
        return EmptyWidget(self)


class ErrorNode(urwid.TreeNode[None]):
    """Placeholder child of a directory that could not be read."""

    def load_widget(self) -> ErrorWidget:
        """Return a new widget for this placeholder."""
        return ErrorWidget(self)


class DirectoryNode(urwid.ParentNode[str]):
    """Metadata storage for directories."""

    def __init__(self, path: str, parent: DirectoryNode | None = None) -> None:
        """Initialize with the key and depth derived from `path`, with no children read yet."""
        # a root is its own parent: "/" on POSIX, a drive or a share such as "C:\" on Windows
        if os.path.dirname(path) == path:
            depth = 0
            key = None
        else:
            depth = os.path.splitdrive(path)[1].count(dir_sep())
            key = os.path.basename(path)
        super().__init__(path, key=key, parent=parent, depth=depth)
        self.dir_count = 0
        self.read_error = False

    def load_parent(self) -> DirectoryNode:
        """Return the (freshly loaded) parent directory node."""
        parentname, _myname = os.path.split(self.get_value())
        parent = DirectoryNode(parentname)
        parent.set_child_node(self.get_key(), self)
        return parent

    def load_child_keys(self) -> list[str] | list[None]:
        """Return the sorted directory-entry keys, or ``[None]`` for an empty or unreadable directory."""
        dirs: list[str] = []
        files: list[str] = []
        try:
            path = self.get_value()
            # separate dirs and files
            for a in os.listdir(path):
                if os.path.isdir(os.path.join(path, a)):
                    dirs.append(a)
                else:
                    files.append(a)
        except OSError:
            # the placeholder child itself is built by load_child_node
            self.read_error = True
            self.dir_count = 0
            return [None]

        # sort dirs and files
        dirs.sort(key=alphabetize)
        files.sort(key=alphabetize)
        # store where the first file starts
        self.read_error = False
        self.dir_count = len(dirs)
        # collect dirs and files together again
        keys: list[str] | list[None] = dirs + files
        if len(keys) == 0:
            keys = [None]
        return keys

    def load_child_node(
        self,
        key: str | None,  # type: ignore[override]  # We have explicit type
    ) -> EmptyNode | ErrorNode | DirectoryNode | FileNode:
        """Return the child node for a directory entry.

        :param key: entry name, or ``None`` for the placeholder child of an empty or unreadable directory
        :returns: a placeholder node, a :class:`FileNode`, or a :class:`DirectoryNode`
        """
        if key is None:
            depth = self.get_depth() + 1
            if self.read_error:
                return ErrorNode(None, parent=self, key=None, depth=depth)

            return EmptyNode(None, parent=self, key=None, depth=depth)

        path = os.path.join(self.get_value(), key)
        if self.get_child_index(key) < self.dir_count:
            return DirectoryNode(path, parent=self)

        return FileNode(path, parent=self)

    def load_widget(self) -> DirectoryWidget:
        """Return a new widget for this directory."""
        return DirectoryWidget(self)


class DirectoryBrowser:
    """Interactive lazy directory tree browser."""

    # The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
    palette: typing.ClassVar = monokai_dark.THEME.palette(
        [
            ("body", "light gray", "black", None, "@text", "@background"),
            ("flagged", "light green,bold", "black", "bold,underline", "@green,bold", "@background"),
            ("focus", "black", "dark cyan", "standout", "@background", "@cyan"),
            ("flagged focus", "black,bold", "dark green", "bold,standout,underline", "@background,bold", "@green"),
            ("head", "black", "dark green", "standout", "@background", "@green"),
            ("foot", "light gray", "black", None, "@panel_text", "@panel"),
            ("key", "light cyan", "black", "underline", "@cyan", "@panel"),
            ("title", "yellow,bold", "black", "bold", "@yellow,bold", "@panel"),
            ("dirmark", "light magenta,bold", "black", "bold", "@purple,bold", "@background"),
            ("flag", "dark gray", "black", None, "@comment", "@background"),
            ("error", "light red", "black", None, "@red", "@background"),
        ]
    )

    footer_text: typing.ClassVar[list[tuple[str, str] | str]] = [
        ("title", "Directory Browser"),
        "    ",
        ("key", "UP"),
        ",",
        ("key", "DOWN"),
        ",",
        ("key", "PAGE UP"),
        ",",
        ("key", "PAGE DOWN"),
        "  ",
        ("key", "SPACE"),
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
        ("key", "C"),
        "  ",
        ("key", "Q"),
    ]

    def __init__(self) -> None:
        """Initialize the tree view rooted at the current working directory."""
        cwd = os.getcwd()
        store_initial_cwd(cwd)
        self.header = urwid.Text("")
        self.listbox = urwid.TreeListBox(urwid.TreeWalker(DirectoryNode(cwd)))
        self.listbox.offset_rows = 1
        self.footer = urwid.AttrMap(urwid.Text(self.footer_text), "foot")
        self.screen = urwid.display.raw.Screen()
        self.view = urwid.Frame(
            urwid.AttrMap(
                urwid.ScrollBar(
                    self.listbox,
                    thumb_char=urwid.ScrollBar.Symbols.FULL_BLOCK,
                    trough_char=urwid.ScrollBar.Symbols.LITE_SHADE,
                ),
                "body",
            ),
            header=urwid.AttrMap(self.header, "head"),
            footer=self.footer,
        )

    def main(self) -> None:
        """Run the program."""
        loop = urwid.MainLoop(
            self.view,
            self.palette,
            screen=self.screen,
            unhandled_input=self.unhandled_input,
        )
        loop.run()

        # on exit, write the flagged filenames to the console
        names = [escape_filename_sh(x) for x in get_flagged_names()]
        print(" ".join(names))

    def unhandled_input(self, k: str | tuple[str, int, int, int]) -> None:
        """Handle keys not consumed by the widgets.

        :kbd:`c` copies the path in focus to the clipboard, and :kbd:`q` exits.

        :param k: unhandled key or mouse event
        :raises urwid.ExitMainLoop: when the user presses :kbd:`q`
        """
        # update display of focus directory
        if k in {"q", "Q"}:
            raise urwid.ExitMainLoop
        if k in {"c", "C"} and isinstance(focus := self.listbox.focus, FlagFileWidget):
            self.screen.copy_to_clipboard(focus.get_node().get_value())


def main() -> None:
    """Run the directory browser example program."""
    DirectoryBrowser().main()


#######
# global cache of widgets
_widget_cache: dict[str, DirectoryWidget | FileTreeWidget] = {}


def add_widget(path: str, widget: DirectoryWidget | FileTreeWidget) -> None:
    """Add the widget for a given path."""
    _widget_cache[path] = widget


def get_flagged_names() -> list[str]:
    """Return a list of all filenames marked as flagged."""
    names = [w.get_node().get_value() for w in _widget_cache.values() if w.flagged]
    return names


######
# store path components of initial current working directory
_initial_cwd: list[str] = []


def store_initial_cwd(name: str) -> None:
    """Store the initial current working directory path components."""
    _initial_cwd.clear()
    _initial_cwd.extend(name.split(dir_sep()))


def starts_expanded(name: str) -> bool:
    """Return True if directory is a parent of initial cwd."""
    if os.path.dirname(name) == name:
        return True

    path_elements = name.split(dir_sep())
    if len(path_elements) > len(_initial_cwd):
        return False

    return path_elements == _initial_cwd[: len(path_elements)]


def escape_filename_sh(name: str) -> str:
    """Return a hopefully safe shell-escaped version of a filename."""
    # check whether we have unprintable characters
    for ch in name:
        if ord(ch) < 32:
            # found one so use the ansi-c escaping
            return escape_filename_sh_ansic(name)

    # all printable characters, so return a double-quoted version
    name = name.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{name}"'


def escape_filename_sh_ansic(name: str) -> str:
    """Return an ansi-c shell-escaped version of a filename."""
    out = []
    # gather the escaped characters into a list
    for ch in name:
        if ord(ch) < 32:
            out.append(f"\\x{ord(ch):02x}")
        elif ch == "\\":
            out.append("\\\\")
        else:
            out.append(ch)

    # slap them back together in an ansi-c quote  $'...'
    return f"$'{''.join(out)}'"


SPLIT_RE = re.compile(r"[a-zA-Z]+|\d+")


def alphabetize(s: str) -> list[tuple[str, int]]:
    """Return a sort key that orders embedded numbers numerically rather than lexically.

    :param s: string to build a sort key for
    :returns: list of (lower-cased text, number) pairs usable as a sort key
    """
    listing: list[tuple[str, int]] = []
    for isdigit, group in itertools.groupby(SPLIT_RE.findall(s), key=str.isdigit):
        if isdigit:
            listing.extend(("", int(n)) for n in group)
        else:
            listing.append(("".join(group).lower(), 0))
    return listing


def dir_sep() -> str:
    """Return the separator used in this os."""
    return getattr(os.path, "sep", "/")


if __name__ == "__main__":
    main()
