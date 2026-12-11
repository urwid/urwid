from __future__ import annotations

import urwid
from urwid.display.themes import monokai_dark


def question() -> urwid.Pile:
    edit = urwid.Edit(("I say", "What is your name?\n"))
    pile = urwid.Pile([edit])
    urwid.connect_signal(edit, "submit", on_submit, pile)
    return pile


def on_submit(_edit: urwid.Edit, name: str, pile: urwid.Pile) -> None:
    if not name:
        raise urwid.ExitMainLoop
    # replace or add the response
    pile.contents[1:] = [(urwid.Text(("answer", f"Nice to meet you, {name}\n")), pile.options())]
    # add a new question after this one
    position = walker.index(pile) + 1
    walker.insert(position, question())
    walker.set_focus(position)


# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE = monokai_dark.THEME.palette(
    [
        (None, "light gray", "black", "", "@text", "@background"),
        ("I say", "light cyan", "black", "bold", "@cyan,bold", "@background"),
        ("answer", "light green", "black", "", "@green", "@background"),
        ("thumb", "dark gray", "black", "", "@comment", "@background"),
    ]
)

walker = urwid.SimpleFocusListWalker([question()])
listbox = urwid.ListBox(walker)
urwid.MainLoop(urwid.ScrollBar(listbox, thumb_attr="thumb"), PALETTE).run()
