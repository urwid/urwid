from __future__ import annotations

import typing

import urwid
from urwid.display.themes import monokai_dark


def on_action(_menu: urwid.ActionMenu, item: urwid.MenuItem) -> None:
    if item.value == "quit":
        confirm_quit()
    else:
        status.notify(["You chose ", ("title", item.label)])


def confirm_quit() -> None:
    quit_button = urwid.AttrMap(urwid.Button("Quit", on_press=exit_program), "button", "button focus")
    cancel_button = urwid.AttrMap(urwid.Button("Cancel", on_press=close_dialog), "button", "button focus")
    dialog = urwid.Pile(
        [
            urwid.Text("Quit the program?", align=urwid.CENTER),
            urwid.Divider(),
            urwid.Columns([(urwid.PACK, quit_button), (urwid.PACK, cancel_button)], dividechars=2),
        ]
    )
    top.open(urwid.AttrMap(urwid.LineBox(dialog, title="Quit"), "dialog"), width=24, close_on_menu=True)


def close_dialog(_button: urwid.Button) -> None:
    top.close()


def exit_program(_button: urwid.Button) -> typing.NoReturn:
    raise urwid.ExitMainLoop


def menu(label: str, items: list[urwid.MenuItem | None]) -> urwid.ActionMenu:
    return urwid.ActionMenu(
        label,
        items,
        on_action=on_action,
        pass_arrows_below=True,
        show_keys=True,
        attr_map="menu",
        focus_map="menu focus",
        disabled_map="menu disabled",
    )


# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE = monokai_dark.THEME.palette(
    [
        (None, "light gray", "black", "", "@text", "@background"),
        ("title", "yellow", "black", "bold", "@yellow,bold", "@background"),
        ("menu", "black", "light gray", "", "@panel_text", "@panel"),
        ("menu focus", "black", "dark cyan", "standout", "@background", "@cyan"),
        ("menu disabled", "dark gray", "light gray", "", "@comment", "@panel"),
        ("dialog", "black", "light gray", "", "@panel_text", "@panel"),
        ("button", "black", "light gray", "", "@selection_text", "@selection"),
        ("button focus", "black", "brown", "standout", "@background", "@orange"),
        ("status", "black", "dark green", "standout", "@background", "@green"),
    ]
)

menu_bar = urwid.Columns(
    [
        (
            urwid.PACK,
            menu(
                "File",
                [
                    urwid.MenuItem("New", key="n"),
                    urwid.MenuItem("Open", key="o"),
                    urwid.MenuItem("Save", key="s", enabled=False),
                    None,
                    urwid.MenuItem("Quit", "quit", key="q"),
                ],
            ),
        ),
        (
            urwid.PACK,
            menu(
                "Applications",
                [
                    urwid.MenuItem("Accessories", submenu=["Text Editor", "Terminal"]),
                    urwid.MenuItem("Games", submenu=["Adventure"]),
                ],
            ),
        ),
        (
            urwid.PACK,
            menu(
                "System",
                [
                    urwid.MenuItem("Preferences", submenu=["Appearance", "Keyboard"]),
                    urwid.MenuItem("Lock Screen", key="l"),
                ],
            ),
        ),
    ],
    dividechars=1,
)
body = urwid.Filler(urwid.Text("Enter opens a menu, Left and Right move along the bar.", align=urwid.CENTER))
status = urwid.Notifications(max_count=1, default="Ready")
frame = urwid.Frame(
    body,
    header=urwid.AttrMap(menu_bar, "menu"),
    footer=urwid.AttrMap(status, "status"),
    focus_part="header",
)
top = urwid.OverlayStack(frame)
urwid.MainLoop(top, PALETTE, pop_ups=True).run()
