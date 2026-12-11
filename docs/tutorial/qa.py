from __future__ import annotations

import urwid
from urwid.display.themes import monokai_dark


def exit_on_q(key: str | tuple[str, int, int, int]) -> None:
    if key in {"q", "Q"}:
        raise urwid.ExitMainLoop


def on_submit(_edit: urwid.Edit, name: str) -> None:
    fill.original_widget = urwid.Text(["Nice to meet you,\n", ("name", name), ".\n\nPress Q to exit."])


# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE = monokai_dark.THEME.palette(
    [
        (None, "light gray", "black", "", "@text", "@background"),
        ("question", "light cyan", "black", "bold", "@cyan,bold", "@background"),
        ("hint", "dark gray", "black", "", "@comment", "@background"),
        ("name", "yellow", "black", "bold", "@yellow,bold", "@background"),
    ]
)

edit = urwid.Edit(("question", "What is your name?\n"), placeholder=("hint", "type it, then Enter"))
urwid.connect_signal(edit, "submit", on_submit)
fill = urwid.Filler(edit)
loop = urwid.MainLoop(fill, PALETTE, unhandled_input=exit_on_q)
loop.run()
