"""Tests of the examples/calc.py calculator: its command line, its Theme menu and its key routing."""

from __future__ import annotations

import importlib.util
import pathlib
import sys
import typing
import unittest
from unittest import mock

import urwid
from urwid.display import theming

if typing.TYPE_CHECKING:
    import types

EXAMPLE: typing.Final = pathlib.Path(__file__).resolve().parent.parent / "calc.py"
SIZE: typing.Final = (80, 30)


def load_example() -> types.ModuleType:
    """Import examples/calc.py by its path, without running it."""
    spec = importlib.util.spec_from_file_location("calc_example", EXAMPLE)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {EXAMPLE}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


calc = load_example()


class TestThemes(unittest.TestCase):
    """The --theme option and the Theme menu."""

    def test_theme_option(self) -> None:
        """--theme names the theme to start with, and only an available one."""
        self.assertEqual(calc.DEFAULT_THEME, calc.parse_args([]).theme)
        self.assertEqual("linux", calc.parse_args(["--theme", "linux"]).theme)
        with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            calc.parse_args(["--theme", "missing"])

    def test_every_theme_gives_a_palette(self) -> None:
        """Each available theme gives a palette of valid 16-color and high-color attributes."""
        for name in theming.available():
            for entry_name, foreground, background, _mono, high_foreground, high_background in calc.palette(name):
                with self.subTest(theme=name, entry=entry_name):
                    urwid.AttrSpec(foreground, background, colors=16)
                    urwid.AttrSpec(high_foreground, high_background, colors=16777216)

    def test_choosing_a_theme(self) -> None:
        """Choosing a theme replaces the screen's palette and moves the mark in the menu."""
        screen = mock.Mock(spec=urwid.display.raw.Screen)
        themes = calc.ThemeChoice(screen, "monokai_dark")
        themes.choose("linux")
        screen.register_palette.assert_called_once_with(calc.palette("linux"), replace=True)
        marked = [str(item.label) for item in themes.menu.items if str(item.label).startswith("*")]
        self.assertEqual(["* Linux"], marked)


class TestKeyRouting(unittest.TestCase):
    """The keys that open the help and the menus, leave the menu bar and exit, and the menu actions."""

    def setUp(self) -> None:
        """Build the window without a loop, under a pop-up target as MainLoop(pop_ups=True) puts it."""
        self.screen = mock.Mock(spec=urwid.display.raw.Screen)
        self.app = calc.CalculatorApp(screen=self.screen)
        self.top = urwid.PopUpTarget(self.app.stack)
        self.top.render(SIZE, focus=True)
        self.file_menu, self.theme_menu, self.help_menu = self.app.menu_bar.menus

    def send(self, *keys: str) -> None:
        """Send *keys* as MainLoop does: to the top widget, then what comes back to unhandled_input."""
        for key in keys:
            if self.top.keypress(SIZE, key) is not None:
                self.app.unhandled_input(key)
            self.top.render(SIZE, focus=True)

    def check(self, owner: urwid.ActionMenu | None) -> None:
        """Assert that *owner* alone has its list open, and that the menu bar has the focus while one is open."""
        self.assertIs(owner, self.app.menu_bar.open_owner)
        open_menus = [menu for menu in self.app.menu_bar.menus if menu.pop_up_widget is not None]
        self.assertEqual([] if owner is None else [owner], open_menus)
        if owner is not None:
            self.assertIs(self.app.menu_row, self.app.body.focus)

    def test_menu_keys(self) -> None:
        """F10 and Alt+F open File, F2 and Alt+T open Theme, and Alt+H opens Help."""
        for key, menu in (
            ("f10", self.file_menu),
            ("meta f", self.file_menu),
            ("f2", self.theme_menu),
            ("meta t", self.theme_menu),
            ("meta h", self.help_menu),
        ):
            with self.subTest(key=key):
                self.send(key)
                self.check(menu)
                self.send("esc")
                self.check(None)

    def test_escape_on_the_menu_bar_returns_to_the_calculator(self) -> None:
        """Esc closes an open menu, then a second Esc gives the focus back to the calculator."""
        self.send("f10", "esc")
        self.assertIs(self.app.menu_row, self.app.body.focus)
        self.send("esc")
        self.assertIs(self.app.tabs, self.app.body.focus)

    def test_f1_opens_the_help_once(self) -> None:
        """F1 opens the help dialog, a second F1 opens no second one, and its OK button closes it."""
        self.send("f1", "f1")
        self.assertEqual(1, self.app.stack.depth)
        self.send("enter")
        self.assertEqual(0, self.app.stack.depth)

    def test_keys_do_nothing_with_the_help_open(self) -> None:
        """The menu keys and the calculator's keys are ignored while the help is open."""
        self.send("f1", "meta f", "7")
        self.check(None)
        self.assertEqual("0", self.app.panes[0].calculator.display)

    def test_f8_exits(self) -> None:
        """F8 exits, also while the help is open."""
        for keys in ((), ("f1",)):
            with self.subTest(keys=keys):
                self.send(*keys)
                with self.assertRaises(urwid.ExitMainLoop):
                    self.send("f8")

    def test_exit_action(self) -> None:
        """File, Exit exits."""
        with self.assertRaises(urwid.ExitMainLoop):
            self.send("meta f", "x")

    def test_help_action(self) -> None:
        """Help, Keys opens the help and gives the focus back to the calculator."""
        self.send("meta h", "k")
        self.check(None)
        self.assertEqual(1, self.app.stack.depth)
        self.assertIs(self.app.tabs, self.app.body.focus)

    def test_theme_action(self) -> None:
        """Choosing a theme in the Theme menu draws the screen in it and gives the focus back to the calculator."""
        names = theming.available()
        self.send("f2", *["down"] * names.index("linux"), "enter")
        self.screen.register_palette.assert_called_once_with(calc.palette("linux"), replace=True)
        self.assertEqual("linux", self.app.themes.name)
        self.assertIs(self.app.tabs, self.app.body.focus)

    def test_alt_right_moves_the_number_to_the_programmer_tab(self) -> None:
        """Alt+Right selects the Programmer tab, which shows the number typed on the Normal tab."""
        # main() binds the key on the global command map, so the test restores the binding it found
        self.addCleanup(urwid.command_map.__setitem__, "meta right", urwid.command_map["meta right"])
        urwid.command_map["meta right"] = calc.Command.NEXT_TAB
        self.send("4", "2", "meta right")
        self.assertEqual(1, self.app.tabs.focus_position)
        self.assertEqual("42", self.app.panes[1].calculator.display)

    def test_keys_from_the_tab_bar_go_to_the_calculator(self) -> None:
        """The keys the tab bar leaves unhandled reach the calculator of the selected tab."""
        pane = self.app.panes[0]
        # the focus starts on the button pad's top row, and up from there moves it to the tab bar
        self.send("up")
        # Enter selects a tab there, so the result is asked for with =
        with mock.patch.object(pane, "keypress", wraps=pane.keypress) as keypress:
            self.send("1", "+", "2", "=")
        keypress.assert_not_called()
        self.assertEqual("3", pane.calculator.display)
