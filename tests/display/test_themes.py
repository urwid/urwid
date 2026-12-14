from __future__ import annotations

import contextlib
import dataclasses
import importlib
import pathlib
import sys
import tempfile
import typing
import unittest
from unittest import mock

import urwid
from urwid.display import theming
from urwid.display.themes import catppuccin_mocha, linux, monokai_dark

if typing.TYPE_CHECKING:
    from collections.abc import Iterator

try:
    from pygments import token as pygments_token
except ImportError:
    pygments_token = None  # type: ignore[assignment]

THEME_MODULES = (
    "urwid.display.themes.catppuccin_latte",
    "urwid.display.themes.catppuccin_mocha",
    "urwid.display.themes.linux",
    "urwid.display.themes.monokai_dark",
    "urwid.display.themes.monokai_light",
)
EXTRA_THEME = """\
from urwid.display import theming
from urwid.display.themes import linux

THEME = theming.Theme(name="Extra", colors=None, basic=linux.THEME.basic, syntax={})
"""


class ScriptedLexer:
    """Lexer that reports the tokens it was given, for :class:`theming.Highlighter`."""

    def __init__(self, *tokens: tuple[int, tuple[str, ...], str]) -> None:
        self.tokens = tokens

    def get_tokens_unprocessed(self, _text: str) -> Iterator[tuple[int, tuple[str, ...], str]]:
        yield from self.tokens


@contextlib.contextmanager
def isolated_themes() -> Iterator[None]:
    """Let a test import theme modules, and restore the modules and the attributes of the themes package after it."""
    package = importlib.import_module(theming.PACKAGE)
    attributes = dict(vars(package))
    with mock.patch.dict(sys.modules):
        try:
            yield
        finally:
            for name in set(vars(package)) - set(attributes):
                delattr(package, name)
            for name, value in attributes.items():
                setattr(package, name, value)


class LoadingTest(unittest.TestCase):
    def test_available_imports_no_theme(self) -> None:
        with isolated_themes():
            for name in THEME_MODULES:
                sys.modules.pop(name, None)
            self.assertEqual(
                ("catppuccin_latte", "catppuccin_mocha", "linux", "monokai_dark", "monokai_light"), theming.available()
            )
            self.assertFalse(set(THEME_MODULES) & set(sys.modules))

    def test_load_imports_only_the_theme_asked_for(self) -> None:
        with isolated_themes():
            for name in THEME_MODULES:
                sys.modules.pop(name, None)
            theme = theming.load("monokai_light")
            self.assertEqual("Monokai light", theme.name)
            self.assertIn("urwid.display.themes.monokai_light", sys.modules)
            self.assertNotIn("urwid.display.themes.monokai_dark", sys.modules)

    def test_theme_of_another_distribution(self) -> None:
        # another distribution installs urwid/display/themes/extra.py; here a second urwid/display directory has it
        with tempfile.TemporaryDirectory() as root, isolated_themes():
            themes = pathlib.Path(root, "themes")
            themes.mkdir()
            (themes / "extra.py").write_text(EXTRA_THEME, encoding="utf-8")
            with mock.patch.object(urwid.display, "__path__", [*urwid.display.__path__, root]):
                self.assertEqual(
                    ("catppuccin_latte", "catppuccin_mocha", "extra", "linux", "monokai_dark", "monokai_light"),
                    theming.available(),
                )
                self.assertEqual("Extra", theming.load("extra").name)

    def test_load_rejects_what_is_not_a_theme(self) -> None:
        for name in ("_syntax", "_basic", "_catppuccin", "missing", "../linux", "linux.THEME"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                theming.load(name)


class ThemeTest(unittest.TestCase):
    def test_every_entry_is_a_valid_attribute(self) -> None:
        entries = [("body", "light gray", "black", None, "@text", "@background")]
        for name in theming.available():
            theme = theming.load(name)
            for entry in (*theme.palette(entries), *theme.syntax_palette(), *theme.syntax_palette(background="@panel")):
                with self.subTest(theme=name, entry=entry[0]):
                    _name, foreground, background, mono, high_foreground, high_background = entry
                    urwid.AttrSpec(foreground, background, colors=16)
                    urwid.AttrSpec(high_foreground, high_background, colors=256)
                    urwid.AttrSpec(high_foreground, high_background, colors=16777216)
                    urwid.AttrSpec(mono or "default", "default", colors=1)

    def test_palette_replaces_roles_only(self) -> None:
        self.assertEqual(
            [("a", "black", "light gray", None, "#66d9ef,bold", "inherit")],
            monokai_dark.THEME.palette([("a", "black", "light gray", None, "@cyan,bold", "inherit")]),
        )

    def test_only_a_prefixed_role_is_replaced(self) -> None:
        theme = monokai_dark.THEME
        for spec in ("yellow", "light red,bold", "#123456", "inherit", "text"):
            with self.subTest(spec):
                self.assertEqual(spec, theme.color(spec))
        self.assertEqual("#e6db74", theme.color("@yellow"))
        for spec in ("@magenta", "@", "@yellow_ish,bold"):
            with self.subTest(spec), self.assertRaises(ValueError):
                theme.color(spec)
        with self.assertRaises(ValueError):
            theme.syntax_palette(background="panel")
        for theme_with_role_check in (monokai_dark.THEME, linux.THEME):
            with self.subTest(theme_with_role_check.name), self.assertRaises(ValueError):
                theme_with_role_check.palette([("a", "black", "light gray", None, "@nosuch", "@panel")])
            with self.subTest(theme_with_role_check.name, field="background"), self.assertRaises(ValueError):
                theme_with_role_check.palette([("a", "black", "light gray", None, "@text", "@nosuch")])

    def test_syntax_palette_background(self) -> None:
        entries = {entry[0]: entry for entry in monokai_dark.THEME.syntax_palette(background="@panel")}
        self.assertEqual((("Comment",), "dark gray", "black", "", "#75715e", "#3e3d32"), entries[("Comment",)])
        self.assertEqual((("Error",), "light gray", "dark red", "standout", "#f8f8f2", "#f92672"), entries[("Error",)])
        with self.assertRaises(ValueError):
            monokai_dark.THEME.syntax_palette(background="#000000")

    def test_a_syntax_role_colors_every_token_type_mapped_to_it(self) -> None:
        colors = {**dict(monokai_dark.THEME.colors or {}), "string": "#123456"}
        basic = {**monokai_dark.THEME.basic, "string": monokai_dark.THEME.basic["yellow"]}
        theme = theming.Theme(name="test", colors=colors, basic=basic)
        self.assertEqual(dict(theming.SYNTAX), dict(theme.syntax))
        entries = {entry[0]: entry for entry in theme.syntax_palette()}
        for token in (("Literal", "String", "Double"), ("Literal", "Date"), ("Comment", "PreprocFile")):
            with self.subTest(token=token):
                self.assertEqual("#123456", entries[theme.token_attr(token)][4])

    def test_syntax_text_takes_the_text_role_of_its_surface(self) -> None:
        colors = {**dict(monokai_dark.THEME.colors or {}), "panel_text": "#000000", "selection_text": "#111111"}
        theme = theming.Theme(
            name="test", colors=colors, basic=monokai_dark.THEME.basic, syntax=monokai_dark.THEME.syntax
        )
        for background, text in (("@background", "#f8f8f2"), ("@panel", "#000000"), ("@selection", "#111111")):
            entries = {entry[0]: entry for entry in theme.syntax_palette(background=background)}
            with self.subTest(background):
                self.assertEqual(text + ",bold", entries[("Generic", "Heading")][4])
                self.assertEqual("#f8f8f2", entries[("Error",)][4], "a token on its own background keeps the text role")

    def test_syntax_role_of_the_text_color_follows_its_surface(self) -> None:
        """Monokai's punctuation and Catppuccin's label take the text color, so on a panel they are panel text."""
        for shipped, token in (
            (monokai_dark.THEME, ("Punctuation",)),
            (catppuccin_mocha.THEME, ("Name", "Label")),
        ):
            colors = {**dict(shipped.colors or {}), "panel_text": "#000000"}
            basic = {**shipped.basic, "panel_text": theming.BasicColors("black", "black")}
            theme = dataclasses.replace(shipped, colors=colors, basic=basic)
            with self.subTest(theme.name):
                attr = theme.token_attr(token)
                panel_entry = {e[0]: e for e in theme.syntax_palette(background="@panel")}[attr]
                self.assertEqual(("black", "#000000"), (panel_entry[1], panel_entry[4]))
                text = dict(theme.colors or {})["text"]
                self.assertEqual(text, {e[0]: e for e in theme.syntax_palette()}[attr][4])
                # given its own color and no color role, the role keeps its own color
                syntax_role = shipped.syntax[token].foreground.removeprefix(theming.ROLE_PREFIX)
                plain = dataclasses.replace(
                    theme,
                    colors={**colors, syntax_role: text},
                    basic={**basic, syntax_role: basic["text"]},
                    syntax_roles={},
                )
                self.assertEqual(text, {e[0]: e for e in plain.syntax_palette(background="@panel")}[attr][4])

    def test_invalid_theme(self) -> None:
        colors = dict(monokai_dark.THEME.colors or {})
        basic = dict(monokai_dark.THEME.basic)
        cases = {
            "missing role": ({k: v for k, v in colors.items() if k != "red"}, basic, {}),
            "unknown role": ({**colors, "magenta": "#ff00ff"}, {**basic, "magenta": ("light magenta", "black")}, {}),
            "syntax role in one table only": (colors, {**basic, "string": basic["yellow"]}, {}),
            "upper case color": ({**colors, "red": "#F92672"}, basic, {}),
            "named color": ({**colors, "red": "light red"}, basic, {}),
            "bright 16-color background": (colors, {**basic, "red": ("light red", "light red")}, {}),
            "unknown syntax role": (colors, basic, {("Keyword",): theming.SyntaxStyle("magenta")}),
            "unknown syntax background": (colors, basic, {("Error",): theming.SyntaxStyle("@text", "magenta")}),
            "syntax background with settings": (colors, basic, {("Error",): theming.SyntaxStyle("@text", "@red,bold")}),
        }
        for label, (theme_colors, theme_basic, syntax) in cases.items():
            with self.subTest(label), self.assertRaises(ValueError):
                theming.Theme(name="test", colors=theme_colors, basic=theme_basic, syntax=syntax)
        for label, syntax_roles in (
            ("not a syntax role", {"text": "red"}),
            ("to an unknown role", {"punctuation": "magenta"}),
            ("to another syntax role", {"punctuation": "keyword"}),
            ("to a role of other colors", {"punctuation": "red"}),
        ):
            with self.subTest(label), self.assertRaises(ValueError):
                theming.Theme(
                    name="test",
                    colors={**colors, "punctuation": colors["text"]},
                    basic={**basic, "punctuation": basic["text"]},
                    syntax_roles=syntax_roles,
                )

    def test_syntax_roles_default_to_color_roles(self) -> None:
        """A theme of the color roles only takes the colors of :data:`theming.DEFAULT_SYNTAX_ROLES` for code."""
        shipped = monokai_dark.THEME
        colors = {**{role: dict(shipped.colors or {})[role] for role in theming.COLOR_ROLES}, "panel_text": "#000000"}
        basic = {role: shipped.basic[role] for role in theming.COLOR_ROLES}
        theme = theming.Theme(name="test", colors=colors, basic=basic)
        self.assertEqual({}, dict(theme.syntax_roles))
        for syntax_role, color_role in theming.DEFAULT_SYNTAX_ROLES.items():
            with self.subTest(syntax_role):
                self.assertEqual(colors[color_role], theme.color(f"@{syntax_role}"))
        self.assertNotIn("red", theming.DEFAULT_SYNTAX_ROLES.values())
        panel = {entry[0]: entry for entry in theme.syntax_palette(background="@panel")}
        self.assertEqual("#000000", panel[("Punctuation",)][4], "a role of the text color follows its surface")
        self.assertEqual(colors["text"], {e[0]: e for e in theme.syntax_palette()}[("Punctuation",)][4])
        bluer = dataclasses.replace(theme, colors={**colors, "blue": "#0000ff"})
        self.assertEqual("#0000ff", bluer.color("@keyword"), "a syntax role follows the color role it takes")

    def test_given_syntax_colors_and_roles_win_over_the_default(self) -> None:
        """A syntax color or color role the theme gives is kept, and the rest take the default."""
        shipped = monokai_dark.THEME
        colors = {**{role: dict(shipped.colors or {})[role] for role in theming.COLOR_ROLES}, "string": "#123456"}
        basic = {
            **{role: shipped.basic[role] for role in theming.COLOR_ROLES},
            "string": theming.BasicColors("white", "black"),
        }
        theme = theming.Theme(name="test", colors=colors, basic=basic, syntax_roles={"keyword": "red"})
        self.assertEqual("#123456", theme.color("@string"))
        self.assertEqual("white", {e[0]: e for e in theme.syntax_palette()}[("Literal", "String")][1])
        self.assertEqual(colors["red"], theme.color("@keyword"))
        self.assertEqual(colors["text"], theme.color("@type"))

    def test_extend(self) -> None:
        """Extra roles take the colors of their built-in role or their own, in themes with and without high colors."""
        theme = monokai_dark.THEME.extend({"hint": "comment", "alert": "red"}, colors={"alert": "#ff0000"})
        self.assertEqual("#75715e", theme.color("@hint"))
        self.assertEqual("#ff0000,bold", theme.color("@alert,bold"))
        self.assertEqual(
            [("a", "black", "light gray", None, "#ff0000", "#272822")],
            theme.palette([("a", "black", "light gray", None, "@alert", "@background")]),
        )
        again = theme.extend({"hint": "green", "quote": "string"})
        self.assertEqual(
            ("#a6e22e", "#ff0000", "#e6db74"), (again.color("@hint"), again.color("@alert"), again.color("@quote"))
        )
        self.assertEqual(monokai_dark.THEME.syntax_palette(), again.syntax_palette())
        with self.assertRaises(ValueError):
            monokai_dark.THEME.color("@hint")
        remapped = theme.extend({"alert": "green"})
        self.assertEqual("#a6e22e", remapped.color("@alert"), "a new built-in role drops the earlier color")
        sidebar = monokai_dark.THEME.extend({"sidebar": "panel"}, colors={"sidebar": "#101010"})
        entries = {e[0]: e for e in sidebar.syntax_palette(background="@sidebar")}
        self.assertEqual(("#101010", "black"), (entries[("Keyword",)][5], entries[("Keyword",)][2]))
        self.assertEqual("#f8f8f2", entries[("Punctuation",)][4], "the surface text of the built-in panel")
        with self.assertRaises(ValueError):
            sidebar.syntax_palette(background="@sidebar,bold")
        basic_only = linux.THEME.extend({"hint": "comment"})
        self.assertEqual(
            ("dark gray", "black"), (basic_only.color("@hint"), basic_only.color("@hint", background=True))
        )
        self.assertEqual(
            [("a", "white", "black", None, "white", "black")],
            basic_only.palette([("a", "white", "black", None, "@hint", "@background")]),
        )

    def test_invalid_extension(self) -> None:
        """An extra role must be a new lower-case name, taking the colors of a built-in role."""
        for label, roles, colors in (
            ("upper case", {"Hint": "comment"}, None),
            ("not a name", {"hint-text": "comment"}, None),
            ("a built-in role", {"red": "comment"}, None),
            ("an unknown built-in role", {"hint": "magenta"}, None),
            ("another extra role", {"hint": "comment", "note": "hint"}, None),
            ("a color of a role that is not extra", {"hint": "comment"}, {"red": "#000000"}),
            ("a named color", {"hint": "comment"}, {"hint": "red"}),
        ):
            with self.subTest(label), self.assertRaises(ValueError):
                monokai_dark.THEME.extend(roles, colors=colors)
        with self.assertRaises(ValueError):
            linux.THEME.extend({"hint": "comment"}, colors={"hint": "#000000"})

    def test_theme_without_high_colors(self) -> None:
        entry = ("status", "black", "dark green", "standout", "@background,bold", "@green")
        self.assertEqual(
            [("status", "black", "dark green", "standout", "black", "dark green")], linux.THEME.palette([entry])
        )
        self.assertEqual("light red,bold", linux.THEME.color("@red,bold"))
        self.assertEqual("dark red", linux.THEME.color("@red", background=True))
        entries = {entry[0]: entry for entry in linux.THEME.syntax_palette()}
        self.assertEqual(
            (("Error",), "light gray", "dark red", "standout", "light gray", "dark red"), entries[("Error",)]
        )
        with self.assertRaises(ValueError):
            theming.Theme(name="test", colors=None, basic={**linux.THEME.basic, "red": ("pink", "dark red")}, syntax={})

    def test_theme_is_hashable(self) -> None:
        self.assertEqual({monokai_dark.THEME}, {monokai_dark.THEME, monokai_dark.THEME})

    def test_theme_mappings_are_read_only(self) -> None:
        with self.assertRaises(TypeError):
            monokai_dark.THEME.colors["red"] = "#000000"  # type: ignore[index]

    def test_token_attr(self) -> None:
        for token, expected in (
            (("Literal", "String", "Double"), ("Literal", "String")),
            (("Literal", "String", "Escape"), ("Literal", "String", "Escape")),
            (("Keyword", "Namespace"), ("Keyword",)),
            (("Text",), None),
            ((), None),
        ):
            with self.subTest(token=token):
                self.assertEqual(expected, monokai_dark.THEME.token_attr(token))

    @unittest.skipIf(pygments_token is None, "needs pygments")
    def test_pygments_token_types(self) -> None:
        plain = {
            str(token_type)
            for token_type in pygments_token.STANDARD_TYPES
            if monokai_dark.THEME.token_attr(token_type) is None
        }
        # identifiers, punctuation and plain text keep the text color
        self.assertTrue(
            all(
                name.startswith(("Token.Name", "Token.Punctuation", "Token.Text"))
                for name in plain - {"Token", "Token.Escape", "Token.Other", "Token.Generic"}
            ),
            plain,
        )
        self.assertEqual(("Keyword",), monokai_dark.THEME.token_attr(pygments_token.Keyword.Reserved))


class HighlighterTest(unittest.TestCase):
    def test_runs_join_back_to_the_text(self) -> None:
        lexer = ScriptedLexer(
            (0, ("Keyword",), "def"),
            (3, ("Text",), " "),
            (4, ("Name", "Function"), "f"),
            (5, ("Name", "Function"), "g"),
            (3, ("Keyword",), "x"),  # out of order: left uncolored
        )
        markup = theming.Highlighter(lexer, monokai_dark.THEME)("def fg()")
        self.assertEqual([(("Keyword",), "def"), " ", (("Name", "Function"), "fg"), "()"], markup)

    def test_markup_renders_with_the_syntax_palette(self) -> None:
        highlighter = theming.Highlighter(ScriptedLexer((0, ("Keyword",), "if")), monokai_dark.THEME)
        canvas = urwid.Text(highlighter("if")).render((2,))
        self.assertEqual([[(("Keyword",), None, b"if")]], list(canvas.content()))

    def test_empty_text(self) -> None:
        self.assertEqual("", theming.Highlighter(ScriptedLexer(), monokai_dark.THEME)(""))
