#!/usr/bin/env python3
#
# Urwid example similar to dialog(1) program
#    Copyright (C) 2004-2009  Ian Ward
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
"""Urwid example similar to dialog(1) program.

The command line names one dialog mode and its arguments, as ``--help`` lists them.
The dialog runs in the terminal and exits with the status of the button that closed it.
A mode with a result, such as the text typed into ``--inputbox`` or the items picked in ``--checklist``,
writes it to standard error.
``--textbox`` reads the file it is given.
"""

from __future__ import annotations

import argparse
import sys
import typing

import urwid
from urwid.command_map import Command
from urwid.display.themes import linux

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Sequence

    from urwid.util import _TagMarkup

    _Width: typing.TypeAlias = int | tuple[typing.Literal[urwid.WHSettings.RELATIVE], int]
    _Height: typing.TypeAlias = int | typing.Literal[urwid.WHSettings.PACK]
    _ListItem: typing.TypeAlias = "urwid.CheckBox | MenuItem"


class DialogExit(Exception):
    """Raised by a dialog button or key handler to end the main loop with an exit code."""


class ExitButton(urwid.Button):
    """Button that carries the exit code `DialogDisplay.button_press` raises `DialogExit` with."""

    def __init__(
        self,
        label: _TagMarkup,
        on_press: Callable[[ExitButton], typing.NoReturn],
        exitcode: int,
    ) -> None:
        """Initialize with the exit code raised by `DialogDisplay.button_press` on press."""
        super().__init__(label, on_press)
        self.exitcode = exitcode


class BodyScrollingFrame(urwid.Frame[urwid.Widget, urwid.Pile | None, urwid.Pile | None]):
    """Frame that scrolls its body with the arrow and page keys while the header or the footer has the focus."""

    #: Commands whose keys scroll the body, looked up through the widget's command map.
    scroll_commands: typing.ClassVar[frozenset[Command]] = frozenset(
        (
            Command.UP,
            Command.DOWN,
            Command.PAGE_UP,
            Command.PAGE_DOWN,
        )
    )

    def keypress(
        self,
        size: tuple[int, int] | tuple[int],  # type: ignore[override]  # like Frame.keypress, it does not take the fixed size ()
        key: str,
    ) -> str | None:
        """Pass a scroll key to the body and keep the focus where it is.

        :returns: for a scroll key while the header or the footer has the focus, what the body returns;
            for any other key, what :meth:`Frame.keypress` returns.
        """
        if self._command_map[key] not in self.scroll_commands or self.focus_part == "body":
            return super().keypress(size, key)
        if len(size) == 1:
            return self.body.keypress(size, key)
        maxcol, maxrow = size
        (head_rows, foot_rows), _ = self.frame_top_bottom((maxcol, maxrow), True)
        return self.body.keypress((maxcol, maxrow - head_rows - foot_rows), key)


class DialogDisplay:
    """Base dialog widget: a bordered, shadowed frame with an optional header and a button footer.

    A height of 0 sizes the dialog to its content, and shrinks it to the screen when the content is taller.
    A long list then scrolls inside the dialog.
    """

    #: The Frame that holds the header, the body and the buttons.
    frame_class: typing.ClassVar[type[urwid.Frame[urwid.Widget, urwid.Pile | None, urwid.Pile | None]]] = urwid.Frame

    # The 16-color theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
    # It draws the 16-color fields on every terminal, as dialog(1) does; the roles serve a theme with high colors.
    palette: typing.ClassVar = linux.THEME.palette(
        [
            ("body", "black", "light gray", "standout", "@background", "@text"),
            ("border", "black", "dark blue", "", "@background", "@blue"),
            ("shadow", "white", "black", "", "@text", "@shadow"),
            ("selectable", "black", "dark cyan", "", "@background", "@cyan"),
            ("focus", "white", "dark blue", "bold", "@text,bold", "@blue"),
            ("focustext", "light gray", "dark blue", "", "@text", "@blue"),
        ]
    )

    def __init__(
        self,
        text: _TagMarkup | None,
        height: int | str,
        width: int | str,
        body: urwid.Widget | None = None,
    ) -> None:
        """Initialize the bordered, shadowed dialog frame around `body`, with an optional header from `text`."""
        raw_width = int(width)
        parsed_width: _Width = raw_width if raw_width > 0 else (urwid.RELATIVE, 80)
        raw_height = int(height)
        parsed_height: _Height = raw_height if raw_height > 0 else urwid.PACK

        self.body = body
        if body is None:
            # fill space with nothing
            body = urwid.Filler(urwid.Divider(), urwid.TOP)

        # With flow set, the Frame can take the rows of its content.
        # The layers around it are Piles, which are flow widgets as well.
        # On a short screen the Frame trims its header first and keeps the part in focus in view.
        header = None if text is None else urwid.Pile([urwid.Text(text), urwid.Divider()])
        self.frame = self.frame_class(body, header=header, focus_part="footer", flow=True)
        # Exit code of the first button. A dialog can exit with it when no widget handles Enter.
        self.default_exitcode: int | None = None
        w: urwid.Widget = self.frame

        # pad area around listbox
        w = urwid.Padding(w, urwid.LEFT, left=2, right=2)
        w = urwid.Pile([("pack", urwid.Divider()), ("weight", 1, w), ("pack", urwid.Divider())], focus_item=1)
        w = urwid.AttrMap(w, "body")  # pylint: disable=redefined-variable-type  # declared union type

        # "shadow" effect
        shadow = urwid.AttrMap(urwid.Filler(urwid.Text(("border", "  ")), urwid.TOP), "shadow")
        w = urwid.Columns([w, (2, shadow)], box_columns=[1])
        w = urwid.Pile([("weight", 1, w), ("pack", urwid.AttrMap(urwid.Text(("border", "  ")), "shadow"))])

        # outermost border area
        w = urwid.Padding(w, urwid.CENTER, parsed_width)
        w = urwid.Filler(w, urwid.MIDDLE, parsed_height, shrink_to_fit=True)
        w = urwid.AttrMap(w, "border")

        self.view: urwid.Widget = w

    def add_buttons(self, buttons: Sequence[tuple[str, int]]) -> None:
        """Set the row of buttons in the dialog's footer, each raising `DialogExit` with its exit code."""
        lines = [
            urwid.AttrMap(ExitButton(name, self.button_press, exitcode), "selectable", "focus")
            for name, exitcode in buttons
        ]
        self.default_exitcode = buttons[0][1] if buttons else None
        self.frame.footer = urwid.Pile(
            [urwid.Divider(), urwid.GridFlow(lines, 10, 3, 1, urwid.CENTER)],
            focus_item=1,
        )

    def button_press(self, button: ExitButton) -> typing.NoReturn:
        """Raise `DialogExit` with the pressed button's exit code."""
        raise DialogExit(button.exitcode)

    def main(self) -> tuple[int, str]:
        """Run the dialog's main loop and return its exit code and message."""
        loop = urwid.MainLoop(self.view, self.palette, unhandled_input=self.unhandled_input)
        try:
            loop.run()
        except DialogExit as e:
            return self.on_exit(e.args[0])
        raise AssertionError("unreachable: MainLoop.run() returned without raising DialogExit")

    def unhandled_input(self, key: str | tuple[str, int, int, int]) -> bool | None:
        """Move the focus between the body and the buttons on :kbd:`up` and :kbd:`down` that no widget handled.

        :returns: whether the key was handled.
        """
        if not self.frame.body.selectable():
            return None
        if key == "up" and self.frame.focus_part == "footer":
            self.frame.focus_part = "body"
            return True
        if key == "down" and self.frame.focus_part == "body" and self.frame.footer is not None:
            self.frame.focus_part = "footer"
            return True
        return None

    def on_exit(self, exitcode: int) -> tuple[int, str]:
        """Return the exit code together with an empty message."""
        return exitcode, ""


def _decode_label(label: str | bytes) -> str:
    """Return a widget label as `str`, decoding it if urwid returned raw bytes."""
    return label if isinstance(label, str) else label.decode()


class InputDialogDisplay(DialogDisplay):
    """Dialog with a single-line text entry field."""

    def __init__(self, text: _TagMarkup | None, height: int | str, width: int | str) -> None:
        """Initialize with an empty single-line text entry field, focused."""
        self.edit = urwid.Edit()
        body = urwid.AttrMap(urwid.ListBox(urwid.SimpleListWalker([self.edit]), flow=True), "selectable", "focustext")

        super().__init__(text, height, width, body)

        self.frame.focus_part = "body"

    def unhandled_input(self, key: str | tuple[str, int, int, int]) -> bool | None:
        """Press the first button on :kbd:`enter`, which the entry field leaves unhandled.

        Any other key goes to :meth:`DialogDisplay.unhandled_input`.

        :returns: whether :meth:`DialogDisplay.unhandled_input` handled the key.
        :raises DialogExit: on :kbd:`enter`, with the exit code of the first button.
        """
        if key != "enter" or self.default_exitcode is None:
            return super().unhandled_input(key)
        raise DialogExit(self.default_exitcode)

    def on_exit(self, exitcode: int) -> tuple[int, str]:
        """Return the exit code together with the entered text."""
        return exitcode, self.edit.get_edit_text()


class TextDialogDisplay(DialogDisplay):
    """Dialog that displays the contents of a file in a scrollable list box.

    The arrow and page keys scroll the file while the buttons have the focus.
    """

    frame_class = BodyScrollingFrame

    def __init__(self, file: str, height: int | str, width: int | str) -> None:
        """Initialize with the contents of `file` loaded into the scrollable list box."""
        with open(file, encoding="utf-8") as f:
            lines = [urwid.Text(line.rstrip()) for line in f]
        # read the whole file (being slow, not lazy this time)

        body = urwid.AttrMap(urwid.ListBox(urwid.SimpleListWalker(lines), flow=True), "selectable", "focustext")

        super().__init__(None, height, width, body)

    def unhandled_input(self, key: str | tuple[str, int, int, int]) -> bool | None:
        """Move the focus back to the buttons on :kbd:`up` or :kbd:`down` that the file leaves unhandled.

        A mouse click on the file gives it the focus, and the buttons take it back once the file is scrolled to an end.

        :returns: whether the key was handled.
        """
        if key in {"up", "down"} and self.frame.focus_part == "body" and self.frame.footer is not None:
            self.frame.focus_part = "footer"
            return True
        return None


class ListDialogDisplay(DialogDisplay):
    """Dialog listing selectable items, built by `constr` for each `(tag, item, default)` triple."""

    def __init__(
        self,
        text: _TagMarkup | None,
        height: int | str,
        width: int | str,
        constr: Callable[[str, bool], _ListItem],
        items: tuple[str, ...],
        has_default: bool,
    ) -> None:
        """Initialize with one item widget per `(tag, item, default)` triple in `items`, built via `constr`."""
        j: list[tuple[str, ...]] = []
        k: int
        tail: tuple[str, ...]
        if has_default:
            k, tail = 3, ()
        else:
            k, tail = 2, ("no",)
        while items:
            j.append(items[:k] + tail)
            items = items[k:]

        lines = []
        self.items: list[_ListItem] = []
        for tag, item, default in j:
            item_widget = constr(tag, default == "on")
            self.items.append(item_widget)
            w: urwid.Widget = urwid.Columns([(12, item_widget), urwid.Text(item)], 2)
            w = urwid.AttrMap(w, "selectable", "focus")
            lines.append(w)

        lb = urwid.AttrMap(urwid.ListBox(urwid.SimpleListWalker(lines), flow=True), "selectable")
        super().__init__(text, height, width, lb)

        self.frame.focus_part = "body"

    def on_exit(self, exitcode: int) -> tuple[int, str]:
        """Print the tag of the item selected."""
        if exitcode != 0:
            return exitcode, ""
        s = ""
        for i in self.items:
            if i.get_state():
                s = _decode_label(i.get_label())
                break
        return exitcode, s


class CheckListDialogDisplay(ListDialogDisplay):
    """Dialog listing checkbox items, mimicking dialog(1)'s ``--checklist``."""

    def on_exit(self, exitcode: int) -> tuple[int, str]:
        """Put each checked item in double quotes with a trailing space."""
        if exitcode != 0:
            return exitcode, ""
        labels = [_decode_label(i.get_label()) for i in self.items if i.get_state()]

        return exitcode, "".join(f'"{tag}" ' for tag in labels)


class MenuItem(urwid.Text):
    """A custom widget for the --menu option."""

    def __init__(self, label: str | tuple[Hashable, str] | list[str | tuple[Hashable, str]]) -> None:
        """Initialize unselected, with `label` as its text."""
        super().__init__(label, selectable=True)
        self.state = False

    def keypress(self, size: tuple[()] | tuple[int] | tuple[int, int], key: str) -> str | None:
        """Select this item and end the dialog on :kbd:`enter`, otherwise return the key unhandled.

        :raises DialogExit: when `key` is :kbd:`enter`, to end the dialog with this item selected.
        """
        if key == "enter":
            self.state = True
            raise DialogExit(0)
        return key

    def mouse_event(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Select this item and end the dialog on a mouse release.

        :raises DialogExit: when `event` is a mouse release, to end the dialog with this item selected.
        """
        if event == "mouse release":
            self.state = True
            raise DialogExit(0)
        return False

    def get_state(self) -> bool:
        """Return whether this item has been selected."""
        return self.state

    def get_label(self) -> str:
        """Just alias to text."""
        return _decode_label(self.text)


def do_checklist(
    text: str,
    height: str,
    width: str,
    list_height: str,  # ignored, kept for a uniform do_* signature
    *items: str,
) -> CheckListDialogDisplay:
    """Build a checklist dialog for the ``--checklist`` command-line mode."""

    def constr(tag: str, state: bool) -> urwid.CheckBox:
        return urwid.CheckBox(tag, state)

    d = CheckListDialogDisplay(text, height, width, constr, items, True)
    d.add_buttons([("OK", 0), ("Cancel", 1)])
    return d


def do_inputbox(text: str, height: str, width: str) -> InputDialogDisplay:
    """Build an input dialog for the ``--inputbox`` command-line mode."""
    d = InputDialogDisplay(text, height, width)
    d.add_buttons([("Exit", 0)])
    return d


def do_menu(
    text: str,
    height: str,
    width: str,
    menu_height: str,  # ignored, kept for a uniform do_* signature
    *items: str,
) -> ListDialogDisplay:
    """Build a menu dialog for the ``--menu`` command-line mode."""

    def constr(tag: str, state: bool) -> MenuItem:  # state unused, kept for a uniform constr shape
        return MenuItem(tag)

    d = ListDialogDisplay(text, height, width, constr, items, False)
    d.add_buttons([("OK", 0), ("Cancel", 1)])
    return d


def do_msgbox(text: str, height: str, width: str) -> DialogDisplay:
    """Build a plain message dialog for the ``--msgbox`` command-line mode."""
    d = DialogDisplay(text, height, width)
    d.add_buttons([("OK", 0)])
    return d


def do_radiolist(
    text: str,
    height: str,
    width: str,
    list_height: str,  # ignored, kept for a uniform do_* signature
    *items: str,
) -> ListDialogDisplay:
    """Build a radio-button list dialog for the ``--radiolist`` command-line mode."""
    radiolist: list[urwid.RadioButton] = []

    def constr(  # pylint: disable=dangerous-default-value
        tag: str,
        state: bool,
        radiolist: list[urwid.RadioButton] = radiolist,
    ) -> urwid.RadioButton:
        return urwid.RadioButton(radiolist, tag, state)

    d = ListDialogDisplay(text, height, width, constr, items, True)
    d.add_buttons([("OK", 0), ("Cancel", 1)])
    return d


def do_textbox(file: str, height: str, width: str) -> TextDialogDisplay:
    """Build a dialog showing the contents of `file` for the ``--textbox`` command-line mode."""
    d = TextDialogDisplay(file, height, width)
    d.add_buttons([("Exit", 0)])
    return d


def do_yesno(text: str, height: str, width: str) -> DialogDisplay:
    """Build a yes/no dialog for the ``--yesno`` command-line mode."""
    d = DialogDisplay(text, height, width)
    d.add_buttons([("Yes", 0), ("No", 1)])
    return d


# pylint: disable-next=consider-using-namedtuple-or-dataclass  # made before argparse in stdlib
MODES: dict[str, tuple[Callable[..., DialogDisplay], str]] = {
    "--checklist": (do_checklist, "text height width list-height [ tag item status ] ..."),
    "--inputbox": (do_inputbox, "text height width"),
    "--menu": (do_menu, "text height width menu-height [ tag item ] ..."),
    "--msgbox": (do_msgbox, "text height width"),
    "--radiolist": (do_radiolist, "text height width list-height [ tag item status ] ..."),
    "--textbox": (do_textbox, "file height width"),
    "--yesno": (do_yesno, "text height width"),
}


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line and return the raw parsed arguments.

    The mode's own arguments are stored under the mode name without its leading dashes.
    """
    parser = argparse.ArgumentParser(
        description="Show a dialog box in the terminal.",
        epilog="height and width may be set to 0 to auto-size. "
        "list-height and menu-height are currently ignored. "
        "status may be either on or off.",
    )
    modes = parser.add_mutually_exclusive_group(required=True)
    for mode, (_fn, help_mode) in MODES.items():
        if "[" in help_mode:
            modes.add_argument(mode, nargs="+", metavar="ARG", help=help_mode)
        else:
            modes.add_argument(mode, nargs=len(help_mode.split()), metavar=tuple(help_mode.split()), help=help_mode)
    args = parser.parse_args(argv)
    for mode, (_fn, help_mode) in MODES.items():
        values = getattr(args, mode[2:])
        if values is not None and len(values) < len(help_mode.split(" [", 1)[0].split()):
            parser.error(f"{mode} takes {help_mode}")
    return args


def main(argv: Sequence[str] | None = None) -> None:
    """Parse the command line, run the requested dialog mode, and exit with its exit code."""
    args = parse_args(argv)
    mode, values = next((mode, getattr(args, mode[2:])) for mode in MODES if getattr(args, mode[2:]) is not None)

    # Create a DialogDisplay instance
    fn, _help_mode = MODES[mode]
    d = fn(*values)

    # Run it
    exitcode, exitstring = d.main()

    # Exit
    if exitstring:
        sys.stderr.write(f"{exitstring}\n")

    sys.exit(exitcode)


if __name__ == "__main__":
    main()
