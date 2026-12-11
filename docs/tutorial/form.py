from __future__ import annotations

import typing

import urwid
from urwid.display.themes import monokai_dark

LEVELS = ["debug", "info", "warning", "error"]


def check_name(text: str) -> str | None:
    return None if text.strip() else "a name is required"


def check_port(text: str) -> str | urwid.ValidationMessage | None:
    if not text:
        return "a port is required"
    if not 0 < int(text) < 65536:
        return "a port is between 1 and 65535"
    if int(text) < 1024:
        return urwid.ValidationMessage(urwid.Severity.WARNING, "a port below 1024 needs root")
    return None


def field(label: str, widget: urwid.Widget) -> urwid.Columns:
    # select_navigation lets Tab enter a field with several selectable widgets, such as the radio buttons
    return urwid.Columns([(10, urwid.Text(label)), widget], select_navigation=True)


def on_save(_button: urwid.Button) -> None:
    problems = [f"{label}: {message.message}" for label, edit in edits.items() for message in edit.validation]
    if any(edit.severity == urwid.Severity.ERROR for edit in edits.values()):
        status.notify("; ".join(problems), severity=urwid.Severity.ERROR)
        return
    protocol = next(button.label for button in protocols if button.state)
    summary = f"{name.edit_text}:{port.value()} over {protocol}, logging at {LEVELS[level.selected]}"
    if boot.state:
        summary += ", started on boot"
    status.notify(f"Saved {summary}", severity=urwid.Severity.INFO)


def exit_on_esc(key: str | tuple[str, int, int, int]) -> None:
    if key == "esc":
        raise urwid.ExitMainLoop


def on_quit(_button: urwid.Button) -> typing.NoReturn:
    raise urwid.ExitMainLoop


# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE = monokai_dark.THEME.palette(
    [
        (None, "light gray", "black", "", "@text", "@background"),
        ("field", "black", "light gray", "underline", "@panel_text", "@panel"),
        ("field focus", "black", "dark cyan", "underline,bold", "@background", "@cyan"),
        ("field error", "dark red", "light gray", "bold", "@red,bold", "@panel"),
        ("field warning", "brown", "light gray", "bold", "@orange,bold", "@panel"),
        ("button", "black", "light gray", "", "@selection_text", "@selection"),
        ("button focus", "black", "brown", "standout", "@background", "@orange"),
        ("error", "light red", "black", "bold", "@red,bold", "@background"),
        ("info", "light green", "black", "", "@green", "@background"),
        ("hint", "dark gray", "black", "", "@comment", "@background"),
    ]
)
VALIDATION_ATTR = {urwid.Severity.ERROR: "field error", urwid.Severity.WARNING: "field warning"}

name = urwid.Edit(validator=check_name, validation_attr=VALIDATION_ATTR, validation_focus_attr=VALIDATION_ATTR)
port = urwid.IntEdit(default=8080)
port.max_length = 5
port.validator = check_port
port.validation_attr = VALIDATION_ATTR
port.validation_focus_attr = VALIDATION_ATTR
edits = {"Name": name, "Port": port}

protocols: list[urwid.RadioButton] = []
for protocol_name in ("TCP", "UDP"):
    urwid.RadioButton(protocols, protocol_name)
level = urwid.DropDown(LEVELS, selected=1, attr_map="field", focus_map="field focus")
boot = urwid.CheckBox("Start on boot")

buttons = urwid.Columns(
    [
        (urwid.PACK, urwid.AttrMap(urwid.Button("Save", on_press=on_save), "button", "button focus")),
        (urwid.PACK, urwid.AttrMap(urwid.Button("Quit", on_press=on_quit), "button", "button focus")),
    ],
    dividechars=2,
    select_navigation=True,
)
rows = [
    field("Name", urwid.AttrMap(name, "field", "field focus")),
    field("Port", urwid.AttrMap(port, "field", "field focus")),
    urwid.Divider(),
    field("Protocol", urwid.Pile(protocols, select_navigation=True)),
    field("Log level", level),
    boot,
    urwid.Divider(),
    buttons,
]
form = urwid.ListBox(urwid.SimpleFocusListWalker(rows), select_navigation=True)
status = urwid.Notifications(
    max_count=1,
    default=("hint", "Tab: next field  Esc: quit"),
    severity_attr={urwid.Severity.ERROR: "error", urwid.Severity.INFO: "info"},
)
top = urwid.Frame(urwid.LineBox(form, title="Service"), footer=status)
urwid.MainLoop(top, PALETTE, pop_ups=True, unhandled_input=exit_on_esc).run()
