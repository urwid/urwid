"""Tests of the examples/calc.py calculator: its command line and its Theme menu."""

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
