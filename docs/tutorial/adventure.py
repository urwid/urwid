from __future__ import annotations

import typing

import urwid
from urwid.display.themes import monokai_dark

if typing.TYPE_CHECKING:
    from collections.abc import Callable, MutableSequence


def action_button(caption: list[str | tuple[str, str]], callback: Callable[[urwid.Button], object]) -> urwid.AttrMap:
    button = urwid.Button(caption, on_press=callback, left="", right="", cursor_position=1)
    return urwid.AttrMap(button, None, focus_map={None: "focus", "place": "focus", "thing": "focus"})


class Place(urwid.WidgetWrap[urwid.AttrMap]):
    def __init__(self, name: str, choices: MutableSequence[urwid.Widget]) -> None:
        super().__init__(action_button([" > go to ", ("place", name)], self.enter_place))
        self.heading = urwid.Text(["\nLocation: ", ("place", name), "\n"])
        self.choices = choices
        # create links back to ourself
        for child in choices:
            if isinstance(child, Place):
                child.choices.insert(0, self)

    def enter_place(self, _button: urwid.Button) -> None:
        game.update_place(self)


class Thing(urwid.WidgetWrap[urwid.Widget]):
    def __init__(self, name: str) -> None:
        super().__init__(action_button([" * take ", ("thing", name)], self.take_thing))
        self.name = name

    def take_thing(self, _button: urwid.Button) -> None:
        self._w = urwid.Text(("taken", f" - {self.name} (taken)"))
        game.take_thing(self)


def exit_program(_button: urwid.Button) -> typing.NoReturn:
    raise urwid.ExitMainLoop


map_top = Place(
    "porch",
    [
        Place("kitchen", [Place("refrigerator", []), Place("cupboard", [Thing("jug")])]),
        Place("garden", [Place("tree", [Thing("lemon"), Thing("bird")])]),
        Place("street", [Place("store", [Thing("sugar")]), Place("lake", [Place("beach", [])])]),
    ],
)


class AdventureGame:
    def __init__(self) -> None:
        self.log = urwid.SimpleFocusListWalker([])
        self.top = urwid.ListBox(self.log)
        self.inventory: set[str] = set()
        self.place = map_top
        self.update_place(map_top)

    def update_place(self, place: Place) -> None:
        if self.log:  # disable interaction with previous place
            self.log[-1] = urwid.WidgetDisable(self.log[-1])
        self.log.append(urwid.Pile([place.heading, *place.choices]))
        self.top.focus_position = len(self.log) - 1
        self.place = place

    def take_thing(self, thing: Thing) -> None:
        self.inventory.add(thing.name)
        if self.inventory >= {"sugar", "lemon", "jug"}:
            response = urwid.Text(("place", "You can make lemonade!\n"))
            done = action_button([" - ", "Joy"], exit_program)
            self.log[:] = [response, done]
        else:
            self.update_place(self.place)


# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE = monokai_dark.THEME.palette(
    [
        (None, "light gray", "black", "", "@text", "@background"),
        ("place", "yellow", "black", "bold", "@yellow,bold", "@background"),
        ("thing", "light green", "black", "", "@green", "@background"),
        ("taken", "dark gray", "black", "", "@comment", "@background"),
        ("focus", "black", "dark cyan", "standout", "@background", "@cyan"),
    ]
)

game = AdventureGame()
urwid.MainLoop(game.top, PALETTE).run()
