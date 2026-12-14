#!/usr/bin/env python3
#
# Urwid example: a text editor with a menu bar, file dialogs and syntax highlighting
#    Copyright (C) 2004-2009  Ian Ward
#    Copyright (C) 2026 Urwid developers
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
#     "pygments>=2.20",
# ]
# ///
"""Example: a text editor with a menu bar, Open and Save As dialogs, syntax highlighting and text selection.

The screen has a menu bar on the top row, the text in the middle and a status line on the bottom row.
The menus open with :kbd:`meta f`, :kbd:`meta e`, :kbd:`meta t` and :kbd:`meta h`, with :kbd:`f10`,
or from the focused bar with :kbd:`enter`.
:menuselection:`Help --> Keys` lists the keys, those of the text read from its command map.
:menuselection:`Theme` lists the themes of :mod:`urwid.display.themes` and redraws the screen in the one chosen;
``--theme`` chooses the first one.
The whole file is read into one multiline :class:`urwid.Edit`, in a :class:`urwid.Scrollable` with
``natural_width=True``, so long lines are kept whole and scroll sideways instead of wrapping.
A :class:`urwid.ScrollBar` on the right and a :class:`urwid.HorizontalScrollBar` at the bottom show where the view is,
each only while the text overflows that way.
:kbd:`page up` and :kbd:`page down` move the cursor by a page, and the view with it, as in other text editors.
The mouse wheel scrolls the view, the horizontal wheel or :kbd:`shift` with the wheel scrolls it sideways,
and the next key the text takes scrolls back to the cursor.
A drag with the left mouse button selects text, and so do :kbd:`shift` with the arrow keys, :kbd:`home` and :kbd:`end`.
The text has a command map of its own, with the readline editing keys of :meth:`urwid.CommandMap.bind_readline`,
such as :kbd:`ctrl w`, :kbd:`ctrl k` and :kbd:`ctrl y`, and :kbd:`ctrl left` and :kbd:`ctrl right` for words;
:kbd:`meta f` stays the File menu.
:kbd:`insert` switches between inserting and overwriting (:attr:`urwid.Edit.overwrite`), and the status line shows
"OVR" while overwriting.
The cursor is a bar while typing inserts and a block while it overwrites, in a terminal that draws cursor shapes.
:menuselection:`Edit --> Cut`, :menuselection:`Edit --> Copy` and :menuselection:`Edit --> Delete` are enabled
while there is a selection.
Delete removes it, and Cut and Copy put it on the terminal's clipboard,
which works in a terminal that accepts OSC 52 clipboard writes.
Not every terminal does: Konsole copies the text, the terminal of PyCharm does not.
The program cannot tell which case it was, because the terminal sends no reply.
The terminal's own selection needs its modifier key, usually :kbd:`shift`, while the editor runs.

The program reads and writes only the files chosen in its dialogs, as UTF-8.
A file with one kind of line ending is written back byte for byte when unchanged:
its line endings and its last newline are kept.
A file with mixed line endings is written with its first one; the status line says "mixed".
Highlighting needs ``pygments``; without it the Highlight item is disabled.
It exits with status 0 from :menuselection:`File --> Exit`, and with status 2 when the file given cannot be read.

Usage: ``edit.py [--theme THEME] [FILE]``
"""

from __future__ import annotations

import argparse
import dataclasses
import pathlib
import re
import sys
import typing

import urwid
from urwid.command_map import Command
from urwid.display import theming

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from pygments.lexer import Lexer


NEWLINE: typing.Final = re.compile(r"\r\n|\n|\r")
NEWLINE_NAMES: typing.Final = {"\n": "LF", "\r\n": "CRLF", "\r": "CR"}
#: the theme module the editor starts with
DEFAULT_THEME: typing.Final = "monokai_dark"
#: palette entries: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role)
ENTRIES: typing.Final = (
    ("menu", "light gray", "black", "standout", "@panel_text", "@panel"),
    ("menu focus", "black", "dark cyan", "bold,standout", "@background", "@cyan"),
    ("menu key", "brown", "black", "underline", "@orange", "@panel"),
    (
        "menu key focus",
        "black,underline",
        "dark cyan",
        "bold,underline,standout",
        "@background,underline",
        "@cyan",
    ),
    ("menu disabled", "dark gray", "black", "", "@comment", "@panel"),
    ("text", "light gray", "black", "", "@text", "@background"),
    ("selected", "inherit", "dark blue", "standout", "inherit", "@selection"),
    ("status", "black", "dark green", "standout", "@background", "@green"),
    ("dialog", "light gray", "black", "", "@panel_text", "@panel"),
    ("dialog shadow", "black", "black", "", "black", "black"),
    ("button", "light gray", "black", "", "@selection_text", "@selection"),
    ("button focus", "black", "dark cyan", "standout", "@background", "@cyan"),
    ("row focus", "black", "dark cyan", "standout", "@background", "@cyan"),
    ("row marked", "black", "light gray", "underline", "@text", "@comment"),
    ("field", "black", "light gray", "underline", "@text", "@background"),
    ("field focus", "black", "dark cyan", "underline,bold", "@background", "@cyan"),
    ("dim", "dark gray", "black", "", "@comment", "@panel"),
    ("mark", "brown", "black", "bold", "@orange,bold", "@panel"),
    ("error", "light red", "black", "bold", "@red,bold", "@panel"),
)


def palette(theme: theming.Theme) -> list[theming.PaletteEntry]:
    """Return the palette of the editor in *theme*, with the entries of the syntax tokens."""
    return [*theme.palette(ENTRIES), *theme.syntax_palette()]


@dataclasses.dataclass(frozen=True, slots=True)
class Document:
    """Text read from a file, with the line ending it is written back with."""

    #: The text with every line ending turned into ``\n``.
    text: str
    #: The first line ending of the file, ``\n`` for a file with none.
    newline: str = "\n"
    #: Whether the file had more than one kind of line ending; it is saved with :attr:`newline` alone.
    mixed: bool = False


def read_document(path: pathlib.Path) -> Document:
    """Read *path* as UTF-8 without translating line endings.

    :raises UnicodeDecodeError: the file is not valid UTF-8; nothing is replaced.
    :raises OSError: the file cannot be read.
    """
    with path.open(encoding="utf-8", newline="") as stream:
        raw = stream.read()
    endings = {match.group() for match in NEWLINE.finditer(raw)}
    first = NEWLINE.search(raw)
    return Document(NEWLINE.sub("\n", raw), "\n" if first is None else first.group(), len(endings) > 1)


def write_document(path: pathlib.Path, text: str, newline: str, *, exclusive: bool) -> None:
    r"""Write *text* to *path* as UTF-8, with each ``\n`` turned into *newline*.

    :param path: the file to write
    :param text: the text, with ``\n`` line endings
    :param newline: the line ending written for each ``\n``
    :param exclusive: create the file, failing when it exists, instead of replacing it
    :raises FileExistsError: *exclusive* is set and the file exists.
    :raises OSError: the file cannot be written.
    """
    with path.open("x" if exclusive else "w", encoding="utf-8", newline="") as stream:
        stream.write(text.replace("\n", newline))


def lexer_for(path: pathlib.Path | None) -> Lexer | None:
    """Return the ``pygments`` lexer for the name of *path*, plain text when none fits; ``None`` without pygments."""
    try:
        from pygments import lexers, util  # pylint: disable=import-outside-toplevel
    except ImportError:
        return None
    if path is not None:
        try:
            return lexers.get_lexer_for_filename(path.name)
        except util.ClassNotFound:
            pass
    return lexers.get_lexer_by_name("text")


# BarMenu and MenuBar are the same as in calc.py: a change to one is made in both.


class BarMenu(urwid.ActionMenu):
    """A menu of the menu bar: its launcher is the bare label, with no indicator after it."""

    menu_indicator = urwid.Text("")

    def __init__(self, name: str, items: Sequence[urwid.MenuItem | None]) -> None:
        """Make the menu *name*, whose first letter is its Alt shortcut, with the list *items*."""
        #: The name of the menu on the bar.
        self.name = name
        #: The key that opens the menu: :kbd:`meta` with the first letter of its name.
        self.shortcut = f"meta {name[0].lower()}"
        super().__init__(
            [" ", ("menu key", name[0]), name[1:] + " "],
            items,
            open_keys=("enter", " ", "down"),
            pass_arrows_below=True,
            show_keys=True,
            attr_map="menu",
            focus_map="menu focus",
            disabled_map="menu disabled",
            launcher_focus_map={None: "menu focus", "menu key": "menu key focus"},
        )


class MenuBar(urwid.WidgetWrap[urwid.Columns]):
    """A row of :class:`urwid.ActionMenu` launchers that keeps exactly one list open while the user moves along it.

    :kbd:`left` and :kbd:`right` in an open list move to the neighbouring menu and open it.
    """

    def __init__(self, menus: Sequence[BarMenu]) -> None:
        """Lay out *menus* left to right."""
        self.menus = tuple(menus)
        #: The launcher whose list is open, or ``None``.
        self.open_owner: urwid.ActionMenu | None = None
        for menu in self.menus:
            urwid.connect_signal(menu, "open", MenuBar._opened, weak_args=[self])
            urwid.connect_signal(menu, "close", MenuBar._closed, weak_args=[self])
        super().__init__(urwid.Columns([(urwid.PACK, menu) for menu in self.menus]))

    def _opened(self, menu: urwid.ActionMenu) -> None:
        """Record *menu* as the owner of the open list."""
        self.open_owner = menu

    def _closed(self, menu: urwid.ActionMenu) -> None:
        """Clear the owner, unless a newer list opened before *menu* sent its late close."""
        if self.open_owner is menu:
            self.open_owner = None

    def menu_for(self, key: str) -> BarMenu | None:
        """Return the menu whose shortcut is *key*, or ``None``."""
        return next((menu for menu in self.menus if menu.shortcut == key), None)

    def open_menu(self, menu: BarMenu) -> None:
        """Focus *menu* and open its list, closing any other open list first."""
        if self.open_owner is not None and self.open_owner is not menu:
            self.open_owner.close_pop_up()
        self._w.focus = menu
        menu.open_pop_up()

    def keypress(self, size: tuple[int], key: str) -> str | None:  # type: ignore[override]
        """Move between menus; reopen the list on the newly focused menu when one was open."""
        owner = self.open_owner
        before = self._w.focus_position
        result = super().keypress(size, key)
        if owner is not None and self._w.focus_position != before:
            self.menus[self._w.focus_position].open_pop_up()
        return result


#: the keys the program handles itself, other than the menu keys, and what each does, listed last
OTHER_HELP: typing.Final = (
    ("Esc", "close the menu, then go back to the text"),
    ("Shift with arrows, Home, End", "select text"),
    ("Page Up, Page Down", "move the cursor by a page"),
)


def edit_keys() -> urwid.CommandMap:
    """Return the command map of the text: the readline editing keys, words on Ctrl+arrows, Insert to overwrite.

    :kbd:`meta f` is left to the File menu, so a word right is :kbd:`ctrl right` only.
    Each command gets the description :menuselection:`Help --> Keys` shows, in the order the dialog lists them.
    """
    keys = urwid.command_map.copy()
    keys.bind_readline()
    del keys["meta f"]
    keys.describe(Command.LINE_START, "start of the line")
    keys.describe(Command.LINE_END, "end of the line")
    keys.bind(Command.WORD_LEFT, "ctrl left", description="a word left")
    keys.bind(Command.WORD_RIGHT, "ctrl right", description="a word right")
    keys.describe(Command.DELETE_SPACE_WORD_LEFT, "delete back to the previous space")
    keys.describe(Command.DELETE_WORD_LEFT, "delete the word before the cursor")
    keys.describe(Command.DELETE_WORD_RIGHT, "delete the word after the cursor")
    keys.describe(Command.DELETE_TO_LINE_START, "delete to the start of the line")
    keys.describe(Command.DELETE_TO_LINE_END, "delete to the end of the line")
    keys.describe(Command.DELETE_RIGHT, "delete the character under the cursor")
    keys.describe(Command.YANK, "paste back the text deleted last")
    keys.describe(Command.UNDO, "undo")
    keys.bind(Command.TOGGLE_OVERWRITE, "insert", description="switch between inserting and overwriting")
    return keys


def _press(_button: urwid.Button, call: Callable[[], object]) -> None:
    """Call *call* for a button press."""
    call()


class Dialog(urwid.WidgetWrap[urwid.AttrMap[urwid.LineBox[urwid.Pile]]]):
    """A framed dialog: a body above a message line and a row of buttons."""

    def __init__(
        self,
        title: str,
        body: urwid.Widget,
        buttons: Sequence[tuple[str, Callable[[], object]]],
        *,
        extra: Sequence[urwid.Widget] = (),
    ) -> None:
        """Build the dialog; each button calls its function with no argument."""
        #: The widget above the message line.
        self.body = body
        #: The line that shows an error or a hint.
        self.message = urwid.Text("")
        #: The buttons by label.
        self.buttons = {label: urwid.Button(label, on_press=_press, user_data=call) for label, call in buttons}
        row = [urwid.AttrMap(button, "button", "button focus") for button in self.buttons.values()]
        columns = urwid.Columns([*((urwid.PACK, widget) for widget in extra), *((urwid.PACK, item) for item in row)])
        columns.dividechars = 2
        pile = urwid.Pile([(urwid.WEIGHT, 1, body), (urwid.PACK, self.message), (urwid.PACK, columns)])
        pile.select_navigation = True
        super().__init__(urwid.AttrMap(urwid.LineBox(pile, title), "dialog"))


class EditorApp:
    """The editor: its widgets, the open file and the actions of its menus."""

    def __init__(
        self,
        path: pathlib.Path | None = None,
        *,
        screen: urwid.display.raw.Screen,
        theme: str = DEFAULT_THEME,
    ) -> None:
        """Build the widgets for *screen* in the theme module *theme*, then open *path* when given.

        :raises ValueError: *theme* is not one of :func:`urwid.display.theming.available`.
        :raises OSError: *path* exists and cannot be read.
        :raises UnicodeDecodeError: *path* is not valid UTF-8.
        """
        #: The screen whose clipboard Copy and Cut write to.
        self.screen = screen
        #: The name of the theme module the screen is drawn in.
        self.theme_name = theme
        #: The theme the screen is drawn in.
        self.theme = theming.load(theme)
        self.path: pathlib.Path | None = None
        #: Whether :attr:`path` was read from or written to; a new name is created exclusively on its first save.
        self.on_disk = False
        self.document = Document("")
        self.modified = False
        self.lexer: Lexer | None = None
        self.edit = urwid.Edit(
            multiline=True,
            allow_tab=True,
            undo_limit=200,
            kill_buffer=[],
            allow_select=True,
            select_attr="selected",
        )
        self.edit._command_map = edit_keys()  # documented for widget instances, see urwid.Widget
        self.status = urwid.Text("")
        available = lexer_for(None) is not None
        highlight = urwid.MenuItem(
            "Highlight" if available else "Highlight (needs pygments)",
            "highlight",
            key="h",
            enabled=available,
        )
        file_menu = BarMenu(
            "File",
            [
                urwid.MenuItem("Open...", "open", key="o"),
                urwid.MenuItem("Save", "save", key="s"),
                urwid.MenuItem("Save as...", "save as", key="a"),
                None,
                urwid.MenuItem("Exit", "exit", key="x"),
            ],
        )
        edit_menu = BarMenu(
            "Edit",
            [
                urwid.MenuItem("Undo", "undo", key="u"),
                urwid.MenuItem("Redo", "redo", key="r"),
                None,
                urwid.MenuItem("Cut", "cut", key="t", enabled=False),
                urwid.MenuItem("Copy", "copy", key="c", enabled=False),
                urwid.MenuItem("Delete", "delete", key="d", enabled=False),
                None,
                highlight,
            ],
        )
        self.theme_menu = BarMenu("Theme", self.theme_items())
        help_menu = BarMenu("Help", [urwid.MenuItem("Keys", "keys", key="k")])
        for menu in (file_menu, edit_menu, self.theme_menu, help_menu):
            urwid.connect_signal(menu, "action", self.on_action)
        self.edit_menu = edit_menu
        self.menu_bar = MenuBar([file_menu, edit_menu, self.theme_menu, help_menu])
        #: Keys other than a menu's own shortcut that open a menu.
        self.menu_keys: dict[str, BarMenu] = {"f10": file_menu}
        body = urwid.AttrMap(
            urwid.ScrollBar(
                urwid.HorizontalScrollBar(urwid.Scrollable(self.edit, natural_width=True, page_keys="cursor"))
            ),
            "text",
        )
        self.frame = urwid.Frame(
            body,
            header=urwid.AttrMap(self.menu_bar, "menu"),
            footer=urwid.AttrMap(self.status, "status"),
            focus_part="body",
        )
        self.stack = urwid.OverlayStack(self.frame)
        urwid.connect_signal(self.edit, "postchange", self.on_text_changed)
        urwid.connect_signal(self.edit, "edit_pos", self.on_cursor_moved)
        urwid.connect_signal(self.edit, "highlight", self.on_selection_changed)
        urwid.connect_signal(self.edit, "overwrite", self.on_overwrite_changed)
        if path is not None:
            self.load(path, missing_ok=True)
        self.update_status()

    # --- state

    def load(self, path: pathlib.Path, *, missing_ok: bool = False) -> None:
        """Show the file *path*; a missing *path* with *missing_ok* starts an empty buffer under that name.

        :raises OSError: the file cannot be read.
        :raises UnicodeDecodeError: the file is not valid UTF-8.
        """
        on_disk = True
        try:
            document = read_document(path)
        except FileNotFoundError:
            if not missing_ok:
                raise
            document, on_disk = Document(""), False
        self.path, self.document, self.on_disk = path, document, on_disk
        self.edit.set_edit_text(document.text, edit_pos=0)
        self.modified = False
        self.choose_lexer()
        self.update_status()

    def choose_lexer(self) -> None:
        """Pick the lexer for the file name, and re-apply highlighting when it is on."""
        self.lexer = lexer_for(self.path)
        if self.edit.highlighter is not None and self.lexer is not None:
            self.edit.highlighter = theming.Highlighter(self.lexer, self.theme)

    def on_text_changed(self, _edit: urwid.Edit, _old: str) -> None:
        """Mark the buffer as modified."""
        self.modified = self.edit.edit_text != self.document.text
        self.update_status()

    def on_cursor_moved(self, _edit: urwid.Edit, _old: int, _new: int) -> None:
        """Show the new cursor position."""
        self.update_status()

    def on_selection_changed(
        self,
        _edit: urwid.Edit,
        _old: tuple[int, int] | None,
        new: tuple[int, int] | None,
    ) -> None:
        """Enable Cut, Copy and Delete while there is a selection, and show its size."""
        self.edit_menu.items = [
            dataclasses.replace(item, enabled=new is not None)
            if item is not None and item.value in {"cut", "copy", "delete"}
            else item
            for item in self.edit_menu.items
        ]
        self.update_status()

    def on_overwrite_changed(self, _edit: urwid.Edit, _overwrite: bool) -> None:
        """Show OVR in the status line while overwriting."""
        self.update_status()

    def update_status(self) -> None:
        """Show the file's state, OVR while overwriting, the cursor position and the selection size.

        The file's state is its name, the modified mark, its line endings and its lexer.
        """
        text, pos = self.edit.edit_text, self.edit.edit_pos
        start = text.rfind("\n", 0, pos) + 1
        line = text.count("\n", 0, pos) + 1
        column = urwid.calc_width(text, start, pos) + 1
        parts = [
            str(self.path) if self.path is not None else "(new file)",
            "*" if self.modified else " ",
            NEWLINE_NAMES[self.document.newline] + (" mixed" if self.document.mixed else ""),
            (self.lexer.name if self.lexer is not None else "plain") + ("" if self.edit.highlighter else " (off)"),
            *(["OVR"] if self.edit.overwrite else []),
            f"{line}:{column}",
            *([f"{len(self.edit.selected_text)} selected"] if self.edit.highlight else []),
        ]
        self.status.set_text("  ".join(parts))

    # --- menus and keys

    def on_action(self, _menu: urwid.ActionMenu, item: urwid.MenuItem) -> None:
        """Give the focus back to the text, then run the menu action *item*."""
        self.frame.focus_position = "body"
        match item.value:
            case "open":
                self.unless_modified(self.open_dialog)
            case "save":
                self.save()
            case "save as":
                self.save_as_dialog()
            case "exit":
                self.unless_modified(self.exit)
            case "undo":
                self.edit.undo()
            case "redo":
                self.edit.redo()
            case "copy":
                self.screen.copy_to_clipboard(self.edit.selected_text)
            case "cut":
                self.screen.copy_to_clipboard(self.edit.selected_text)
                with self.edit.editing():  # one step of the undo history
                    self.edit.insert_text("")
            case "delete":
                with self.edit.editing():  # one step of the undo history
                    self.edit.insert_text("")
            case "highlight":
                self.toggle_highlight()
            case "keys":
                self.keys_dialog()
            case ("theme", str() as name):
                self.set_theme(name)
            case _:
                raise ValueError(f"unknown menu action {item.value!r}")

    def unhandled_input(self, key: str | tuple[str, int, int, int]) -> bool | None:
        """Open menus by their shortcuts, and give Esc back to the text.

        Nothing is done while a dialog is open.
        """
        if self.stack.depth > 0 or not isinstance(key, str):
            return None
        match key:
            case _ if (menu := self.menu_bar.menu_for(key) or self.menu_keys.get(key)) is not None:
                self.frame.focus_position = "header"
                self.menu_bar.open_menu(menu)
            case "esc" if self.menu_bar.open_owner is None:
                self.frame.focus_position = "body"
            case _:
                return None
        return True

    def theme_items(self) -> list[urwid.MenuItem]:
        """Return an item for each theme module, with the current one marked."""
        return [
            urwid.MenuItem(
                ("* " if name == self.theme_name else "  ") + name.replace("_", " ").title(), ("theme", name)
            )
            for name in theming.available()
        ]

    def set_theme(self, name: str) -> None:
        """Draw the screen in the theme module *name*, highlighting included."""
        self.theme_name, self.theme = name, theming.load(name)
        self.screen.register_palette(palette(self.theme), replace=True)
        if self.edit.highlighter is not None and self.lexer is not None:
            self.edit.highlighter = theming.Highlighter(self.lexer, self.theme)
        self.theme_menu.items = self.theme_items()

    def toggle_highlight(self) -> None:
        """Switch highlighting on or off."""
        if self.edit.highlighter is None and self.lexer is not None:
            self.edit.highlighter = theming.Highlighter(self.lexer, self.theme)
        else:
            self.edit.highlighter = None
        self.update_status()

    def exit(self) -> None:
        """Stop the program."""
        raise urwid.ExitMainLoop

    # --- dialogs

    def ask(self, question: str, on_yes: Callable[[], object]) -> None:
        """Ask a yes or no *question*; *on_yes* runs after the dialog closes on Yes."""

        def answer(yes: bool) -> None:
            self.stack.close(widget=dialog)
            if yes:
                on_yes()

        dialog = Dialog(
            "Confirm",
            urwid.Filler(urwid.Text(question)),
            [("Yes", lambda: answer(True)), ("No", lambda: answer(False))],
        )
        self.stack.open(dialog, width=50, height=8)

    def unless_modified(self, action: Callable[[], object]) -> None:
        """Run *action*, after asking to discard the unsaved edits when there are some."""
        if self.modified:
            self.ask("The text has unsaved changes. Discard them?", action)
        else:
            action()

    def file_dialog(
        self,
        title: str,
        *,
        must_exist: bool,
        on_accept: Callable[[pathlib.Path], object],
    ) -> urwid.FileChooser:
        """Open a file chooser dialog that calls *on_accept* with the path chosen.

        The dialog stays open under whatever *on_accept* opens, such as an error message;
        :meth:`close_dialogs` closes it once the action succeeded.

        :returns: the chooser of the dialog.
        """
        # the chooser refuses a start path whose directory is gone, such as a new file's missing directory
        has_directory = self.path is not None and self.path.parent.is_dir()
        start = self.path if has_directory else pathlib.Path.cwd()
        chooser = urwid.FileChooser(
            start,
            must_exist=must_exist,
            caption="File: ",
            field_attr="field",
            field_focus_attr="field focus",
            focus_attr="row focus",
            unfocused_focus_attr="row marked",
            dim_attr="dim",
            mark_attr="mark",
            error_attr="error",
            header_focus_attr="row focus",
        )
        hidden = urwid.CheckBox(
            "Show hidden", on_state_change=lambda _box, state: setattr(chooser, "show_hidden", state)
        )

        def accepted(_chooser: urwid.FileChooser, paths: tuple[pathlib.Path, ...]) -> bool:
            on_accept(paths[0])
            return True  # the chooser itself never closes: a success closes every dialog, a failure shows above it

        dialog = Dialog(
            title,
            chooser,
            [("OK", chooser.accept), ("Cancel", lambda: self.stack.close(widget=dialog))],
            extra=[hidden],
        )
        urwid.connect_signal(chooser, "accept", accepted)

        def refused(_chooser: urwid.FileChooser, path: str, reason: str) -> None:
            dialog.message.set_text(("error", f"{path}: {reason}"))

        urwid.connect_signal(chooser, "refused", refused)
        self.stack.open(dialog, width=100, height=30)  # an overlay shrinks a size larger than the screen
        return chooser

    def open_dialog(self) -> None:
        """Choose a file and show it."""

        def chosen(path: pathlib.Path) -> None:
            try:
                self.load(path)
            except (OSError, UnicodeDecodeError) as exc:
                self.message(f"Cannot open {path}: {exc}")
            else:
                self.close_dialogs()

        self.file_dialog("Open", must_exist=True, on_accept=chosen)

    def save(self) -> None:
        """Write the buffer back to its file, or ask for a name when it has none."""
        if self.path is None:
            self.save_as_dialog()
        else:
            self.write(self.path, exclusive=not self.on_disk)

    def save_as_dialog(self) -> None:
        """Choose a name and write the buffer to it, asking before an existing file is replaced."""

        def chosen(path: pathlib.Path) -> None:
            if path.exists():
                self.ask(f"{path} exists. Replace it?", lambda: self.write(path, exclusive=False))
            else:
                self.write(path, exclusive=True)

        self.file_dialog("Save as", must_exist=False, on_accept=chosen)

    def write(self, path: pathlib.Path, *, exclusive: bool) -> None:
        """Write the buffer to *path*; a name that appeared since it was chosen goes to the overwrite question."""
        try:
            write_document(path, self.edit.edit_text, self.document.newline, exclusive=exclusive)
        except FileExistsError:
            self.ask(f"{path} was created meanwhile. Replace it?", lambda: self.write(path, exclusive=False))
            return
        except OSError as exc:
            self.message(f"Cannot write {path}: {exc}")
            return
        self.close_dialogs()
        renamed = path != self.path
        self.path, self.on_disk = path, True
        self.document = Document(self.edit.edit_text, self.document.newline)
        self.modified = False
        if renamed:
            self.choose_lexer()
        self.update_status()

    def close_dialogs(self) -> None:
        """Close every open dialog."""
        while self.stack.close():
            pass

    def keys_dialog(self) -> None:
        """Show the keys: the described commands of the text, the menu keys, then the program's other keys."""
        keys = self.edit._command_map  # pylint: disable=protected-access  # set in __init__
        rows = [
            (", ".join(urwid.key_label(key) for key in bound), description)
            for _command, bound, description in keys.help_rows()
        ]
        rows += [
            (
                ", ".join(
                    urwid.key_label(key)
                    for key in (menu.shortcut, *(key for key, item in self.menu_keys.items() if item is menu))
                ),
                f"open the {menu.name} menu",
            )
            for menu in self.menu_bar.menus
        ]
        lines = urwid.SimpleListWalker(
            [urwid.Columns([(32, urwid.Text(key)), urwid.Text(what)]) for key, what in (*rows, *OTHER_HELP)]
        )
        dialog = Dialog(
            "Keys",
            urwid.ScrollBar(urwid.ListBox(lines)),  # the bar shows while the list is taller than the dialog
            [("OK", lambda: self.stack.close(widget=dialog))],
        )
        self.stack.open(dialog, width=80, height=len(lines) + 4)

    def message(self, text: str) -> None:
        """Show *text* in a dialog with an OK button."""
        dialog = Dialog("Message", urwid.Filler(urwid.Text(text)), [("OK", lambda: self.stack.close(widget=dialog))])
        self.stack.open(dialog, width=60, height=8)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description="Edit a text file.")
    parser.add_argument("file", nargs="?", type=pathlib.Path, help="the file to edit; a missing one is created on save")
    parser.add_argument(
        "--theme",
        choices=theming.available(),
        default=DEFAULT_THEME,
        help=f"the theme to start with (default: {DEFAULT_THEME}); the Theme menu changes it",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the editor and return the exit status."""
    args = parse_args(argv)
    screen = urwid.display.raw.Screen()
    try:
        app = EditorApp(args.file, screen=screen, theme=args.theme)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"Cannot open {args.file}: {exc}", file=sys.stderr)
        return 2
    urwid.MainLoop(app.stack, palette(app.theme), screen, pop_ups=True, unhandled_input=app.unhandled_input).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
