from __future__ import annotations

import urwid


def exit_on_q(key: str | tuple[str, int, int, int]) -> None:
    if key in {"q", "Q"}:
        raise urwid.ExitMainLoop


# Dark Monokai: (name, 16-color fg, 16-color bg, monochrome settings, high-color fg, high-color bg).
PALETTE = [
    ("banner", "black", "dark green", "standout", "#272822,bold", "#a6e22e"),
    ("streak", "light gray", "dark magenta", "", "#f8f8f2", "#f92672"),
    ("bg", "light gray", "black", "", "#f8f8f2", "#272822"),
]

txt = urwid.Text(("banner", " Hello World "), align="center")
map1 = urwid.AttrMap(txt, "streak")
fill = urwid.Filler(map1)
map2 = urwid.AttrMap(fill, "bg")
loop = urwid.MainLoop(map2, PALETTE, unhandled_input=exit_on_q)
loop.run()
