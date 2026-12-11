from __future__ import annotations

import urwid
from urwid.display.themes import monokai_dark

HOSTS = [
    ("alpha", "10.0.0.1", "up", "4 days"),
    ("bravo", "10.0.0.2", "up", "12 days"),
    ("charlie", "10.0.0.3", ("down", "down"), "-"),
    ("delta", "10.0.0.4", "up", "3 hours"),
    ("echo", "10.0.0.5", "up", "40 days"),
]
LOG = [f"{minute:02}:00 check {HOSTS[minute % len(HOSTS)][0]}" for minute in range(60)]


def exit_on_q(key: str | tuple[str, int, int, int]) -> None:
    if key in {"q", "Q"}:
        raise urwid.ExitMainLoop


# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE = monokai_dark.THEME.palette(
    [
        (None, "light gray", "black", "", "@text", "@background"),
        ("header", "black", "light gray", "bold", "@panel_text,bold", "@panel"),
        ("footer", "black", "light gray", "", "@comment", "@panel"),
        ("tab", "dark gray", "black", "", "@comment", "@background"),
        ("tab selected", "light green", "black", "bold", "@green,bold", "@background"),
        ("focus", "black", "dark cyan", "standout", "@background", "@cyan"),
        ("column", "yellow", "black", "bold", "@yellow,bold", "@background"),
        ("down", "light red", "black", "", "@red", "@background"),
        ("thumb", "dark gray", "black", "", "@comment", "@background"),
    ]
)

hosts = urwid.Table(
    [
        urwid.TableColumn("Host"),
        urwid.TableColumn("Address"),
        urwid.TableColumn("State"),
        urwid.TableColumn("Uptime", width=(urwid.WEIGHT, 1), align=urwid.RIGHT),
    ],
    HOSTS,
    header_attr="column",
    focus_attr="focus",
    sortable=True,
    header_focus_attr="focus",
)
log = urwid.ScrollBar(urwid.ListBox([urwid.Text(line) for line in LOG]), thumb_attr="thumb")
tabs = urwid.Tabs(
    [("Hosts", hosts), ("Log", log)],
    bar_selectable=True,
    underline=(urwid.Tabs.Symbols.LINE_LIGHT, urwid.Tabs.Symbols.LINE_HEAVY),
    attr_map="tab",
    selected_map="tab selected",
    focus_map="focus",
)
header = urwid.AttrMap(urwid.Text(" Cluster monitor"), "header")
footer = urwid.AttrMap(urwid.Text(" Up: tab bar  Left/Right: tabs  Enter: select  Q: quit"), "footer")
urwid.MainLoop(urwid.Frame(tabs, header=header, footer=footer), PALETTE, unhandled_input=exit_on_q).run()
