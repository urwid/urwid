from __future__ import annotations

import typing

import urwid
from urwid.display.themes import monokai_dark

if typing.TYPE_CHECKING:
    from collections.abc import Iterable

CHOICES = ["Chapman", "Cleese", "Gilliam", "Idle", "Jones", "Palin"]


def menu(title: str, choices: Iterable[str]) -> urwid.ListBox:
    body: list[urwid.Widget] = [urwid.Text(("title", title)), urwid.Divider()]
    for choice in choices:
        button = urwid.Button(choice, on_press=item_chosen, user_data=choice)
        body.append(urwid.AttrMap(button, None, focus_map="focus"))
    return urwid.ListBox(urwid.SimpleFocusListWalker(body))


def item_chosen(_button: urwid.Button, choice: str) -> None:
    response = urwid.Text(["You chose ", ("title", choice), "\n"])
    done = urwid.Button("Ok", on_press=exit_program)
    main.original_widget = urwid.Filler(urwid.Pile([response, urwid.AttrMap(done, None, focus_map="focus")]))


def exit_program(_button: urwid.Button) -> typing.NoReturn:
    raise urwid.ExitMainLoop


# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE = monokai_dark.THEME.palette(
    [
        (None, "light gray", "black", "", "@panel_text", "@panel"),
        ("title", "yellow", "black", "bold", "@yellow,bold", "@panel"),
        ("focus", "black", "dark cyan", "standout", "@background", "@cyan"),
        ("shade", "dark gray", "black", "", "@selection", "@background"),
    ]
)

main = urwid.Padding(menu("Pythons", CHOICES), left=1, right=1)
top = urwid.Overlay(
    urwid.LineBox(main),
    urwid.AttrMap(urwid.SolidFill("\N{MEDIUM SHADE}"), "shade"),
    align=urwid.CENTER,
    width=(urwid.RELATIVE, 60),
    valign=urwid.MIDDLE,
    height=(urwid.RELATIVE, 60),
    min_width=20,
    min_height=11,
)
urwid.MainLoop(top, PALETTE).run()
