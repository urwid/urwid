from __future__ import annotations

import typing

import urwid
from urwid.display.themes import monokai_dark


def on_ask_change(_edit: urwid.Edit, new_edit_text: str) -> None:
    reply.set_text(("I say", f"Nice to meet you, {new_edit_text}"))


def on_exit_clicked(_button: urwid.Button) -> typing.NoReturn:
    raise urwid.ExitMainLoop


# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE = monokai_dark.THEME.palette(
    [
        (None, "light gray", "black", "", "@text", "@background"),
        ("I say", "light cyan", "black", "bold", "@cyan,bold", "@background"),
        ("button", "black", "light gray", "", "@selection_text", "@selection"),
        ("button focus", "black", "brown", "standout", "@background", "@orange"),
    ]
)

ask = urwid.Edit(("I say", "What is your name?\n"))
reply = urwid.Text("")
button = urwid.Button("Exit", on_press=on_exit_clicked)
div = urwid.Divider()
exit_row = urwid.Columns([(urwid.PACK, urwid.AttrMap(button, "button", "button focus"))])
pile = urwid.Pile([ask, div, reply, div, exit_row])
top = urwid.Filler(pile, valign="top")

urwid.connect_signal(ask, "change", on_ask_change)

urwid.MainLoop(top, PALETTE).run()
