# Copyright (C) 2026 Urwid developers
#    This library is free software; you can redistribute it and/or
#    modify it under the terms of the GNU Lesser General Public
#    License as published by the Free Software Foundation; either
#    version 2.1 of the License, or (at your option) any later version.
#
#    This library is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
#    Lesser General Public License for more details.
#
#    You should have received a copy of the GNU Lesser General Public
#    License along with this library; if not, write to the Free Software
#    Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
#
# Urwid web site: https://urwid.org/
"""Themes: the colors of a color scheme for palettes and syntax highlighting.

Each theme is a module of the namespace package :mod:`urwid.display.themes` with a :class:`Theme` named ``THEME``.
Importing :mod:`urwid` or this module loads no theme: :func:`load` imports the one asked for.
Another distribution adds a theme by installing a module into that package,
``urwid/display/themes/<name>.py``, with no ``__init__.py`` beside it;
:func:`available` then lists it like the themes urwid ships.
"""

from __future__ import annotations

import dataclasses
import functools
import importlib
import pkgutil
import re
import types
import typing

from urwid.display.common import _BASIC_COLORS

if typing.TYPE_CHECKING:
    from collections.abc import Hashable, Iterable, Iterator, Mapping, Sequence

    from urwid.util import _TagMarkup

__all__ = (
    "COLOR_ROLES",
    "DEFAULT_SYNTAX_ROLES",
    "PACKAGE",
    "ROLES",
    "ROLE_PREFIX",
    "SYNTAX",
    "SYNTAX_ROLES",
    "BasicColors",
    "Highlighter",
    "Lexer",
    "PaletteEntry",
    "SyntaxStyle",
    "Theme",
    "available",
    "load",
)

#: The roles of syntax tokens, named after the highlight captures of tree-sitter.
#: :data:`SYNTAX` maps the token types to them.
#: A theme gives them colors of their own, or they take the colors of a color role, see :attr:`Theme.syntax_roles`.
SYNTAX_ROLES: typing.Final = (
    "keyword",
    "type",  # type and class names
    "function",  # function and property names
    "attribute",  # attributes and decorators
    "builtin",  # built-in names
    "constant",  # constants and literals other than strings
    "string",
    "escape",  # escapes, interpolation and regular expressions in strings
    "operator",
    "punctuation",
    "tag",  # markup tags and the keys of data files
    "label",
    "preprocessor",
)

#: The prefix of a role in a color spec, such as ``"@panel"`` or ``"@red,bold"``.
#: No color spec starts with it, so a role never reads as a color and a color never reads as a role,
#: whatever color names urwid accepts.
ROLE_PREFIX: typing.Final = "@"

#: The roles every theme gives a color to: the surfaces, the text on them, and the named colors.
COLOR_ROLES: typing.Final = (
    "background",  # the screen
    "panel",  # bars, dialogs and buttons on the background
    "selection",  # selected text, and buttons on a panel
    "shadow",  # shadows, darker than the background in a dark theme
    "text",  # text on the background
    "panel_text",  # text on a panel
    "selection_text",  # text on the selection
    "comment",  # text of less importance
    "red",
    "maroon",  # a softer red
    "orange",
    "yellow",
    "green",
    "teal",
    "cyan",
    "blue",
    "purple",
    "pink",
)

#: The roles of a theme; palette entries name a role, written after :data:`ROLE_PREFIX`, instead of a color.
#: A program adds roles of its own with :meth:`Theme.extend`.
ROLES: typing.Final = (*COLOR_ROLES, *SYNTAX_ROLES)

#: Color role of each syntax role that a theme gives neither a color nor a color role of its own.
#: Keywords, tags and preprocessor lines are blue, strings green, constants and escapes orange, and the rest text,
#: so code stays readable in a theme of any colors, and red keeps meaning an error.
DEFAULT_SYNTAX_ROLES: typing.Final[Mapping[str, str]] = types.MappingProxyType(
    {
        "keyword": "blue",
        "type": "text",
        "function": "text",
        "attribute": "text",
        "builtin": "text",
        "constant": "orange",
        "string": "green",
        "escape": "orange",
        "operator": "text",
        "punctuation": "text",
        "tag": "blue",
        "label": "text",
        "preprocessor": "blue",
    }
)

#: A palette entry as :meth:`BaseScreen.register_palette <urwid.BaseScreen.register_palette>` takes it:
#: name, 16-color foreground, 16-color background, monochrome settings, high-color foreground and background.
PaletteEntry: typing.TypeAlias = "tuple[Hashable, str, str, str | None, str, str]"


class BasicColors(typing.NamedTuple):
    """The 16-color foreground and background of a role."""

    #: One of the 16 basic colors.
    foreground: str
    #: One of the 8 basic colors every terminal has as a background.
    background: str


class SyntaxStyle(typing.NamedTuple):
    """The style of a syntax token type in a theme."""

    #: Role of the foreground, with settings after a comma, such as ``"@text,bold"``.
    foreground: str
    #: Role of the background, such as ``"@red"``; ``None`` for the background of the text the token is in.
    background: str | None = None
    #: Settings on a monochrome display.
    mono: str = ""


#: Style of each pygments token type, by syntax role, for the themes urwid ships and as the default of a theme.
#: A token type that is not listed takes the style of its nearest parent; one with no listed parent is plain text.
#: The diff and markup tokens of ``Generic`` and ``Error`` name color roles.
SYNTAX: typing.Final[Mapping[tuple[str, ...], SyntaxStyle]] = types.MappingProxyType(
    {
        ("Comment",): SyntaxStyle("@comment"),
        ("Comment", "Preproc"): SyntaxStyle("@preprocessor"),
        ("Comment", "PreprocFile"): SyntaxStyle("@string"),
        ("Keyword",): SyntaxStyle("@keyword", mono="bold"),
        ("Keyword", "Constant"): SyntaxStyle("@constant"),
        ("Keyword", "Type"): SyntaxStyle("@type"),
        ("Name", "Attribute"): SyntaxStyle("@attribute"),
        ("Name", "Builtin"): SyntaxStyle("@builtin"),
        ("Name", "Class"): SyntaxStyle("@type", mono="underline"),
        ("Name", "Constant"): SyntaxStyle("@constant"),
        ("Name", "Decorator"): SyntaxStyle("@attribute"),
        ("Name", "Entity"): SyntaxStyle("@constant"),
        ("Name", "Exception"): SyntaxStyle("@type"),
        ("Name", "Function"): SyntaxStyle("@function"),
        ("Name", "Label"): SyntaxStyle("@label"),
        ("Name", "Property"): SyntaxStyle("@function"),
        ("Name", "Tag"): SyntaxStyle("@tag"),
        ("Name", "Variable", "Magic"): SyntaxStyle("@builtin"),
        ("Literal",): SyntaxStyle("@constant"),
        ("Literal", "Date"): SyntaxStyle("@string"),
        ("Literal", "String"): SyntaxStyle("@string"),
        ("Literal", "String", "Escape"): SyntaxStyle("@escape"),
        ("Literal", "String", "Interpol"): SyntaxStyle("@escape"),
        ("Literal", "String", "Regex"): SyntaxStyle("@escape"),
        ("Operator",): SyntaxStyle("@operator"),
        ("Operator", "Word"): SyntaxStyle("@keyword", mono="bold"),
        ("Punctuation",): SyntaxStyle("@punctuation"),
        ("Generic", "Deleted"): SyntaxStyle("@red"),
        ("Generic", "Emph"): SyntaxStyle("@text,italics", mono="italics"),
        ("Generic", "EmphStrong"): SyntaxStyle("@text,bold,italics", mono="bold,italics"),
        ("Generic", "Error"): SyntaxStyle("@red", mono="bold"),
        ("Generic", "Heading"): SyntaxStyle("@text,bold", mono="bold"),
        ("Generic", "Inserted"): SyntaxStyle("@green"),
        ("Generic", "Output"): SyntaxStyle("@comment"),
        ("Generic", "Prompt"): SyntaxStyle("@comment", mono="bold"),
        ("Generic", "Strong"): SyntaxStyle("@text,bold", mono="bold"),
        ("Generic", "Subheading"): SyntaxStyle("@comment,bold", mono="bold"),
        ("Generic", "Traceback"): SyntaxStyle("@red"),
        ("Error",): SyntaxStyle("@text", "@red", mono="standout"),
    }
)


class Lexer(typing.Protocol):
    """The part of a ``pygments`` lexer that :class:`Highlighter` uses."""

    def get_tokens_unprocessed(self, text: str) -> Iterator[tuple[int, tuple[str, ...], str]]:
        """Return the offset, the token type and the text of each token of *text*."""
        ...


#: the namespace package the theme modules are in
PACKAGE: typing.Final = "urwid.display.themes"

#: the role of the text drawn on each role that is a surface for text
_SURFACE_TEXT: typing.Final = {"background": "text", "panel": "panel_text", "selection": "selection_text"}
_HIGH_COLOR: typing.Final = re.compile(r"#[0-9a-f]{6}")
_EXTRA_ROLE: typing.Final = re.compile(r"[a-z][a-z0-9_]*")


def _role(spec: str) -> str | None:
    """Return the role a color spec names after :data:`ROLE_PREFIX`, ``None`` for a color or an unknown role."""
    role = spec.partition(",")[0].removeprefix(ROLE_PREFIX)
    return role if spec.startswith(ROLE_PREFIX) and role in ROLES else None


#: the 16 basic foreground colors, and the 8 of them every terminal has as a background
_BASIC_FOREGROUNDS: typing.Final = frozenset(_BASIC_COLORS)
_BASIC_BACKGROUNDS: typing.Final = frozenset(_BASIC_COLORS[:8])


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True, eq=False)
class Theme:
    """The colors of one color scheme, by role, and the styles of syntax tokens in it.

    A palette entry of a program names a role, such as ``"@panel"`` or ``"@cyan,bold"``, in its high-color fields.
    :meth:`palette` replaces each role with the color of the theme,
    so one list of entries draws the program in any theme.
    A theme without high colors, such as :mod:`urwid.display.themes.linux`, uses the 16-color fields
    of each entry on every terminal instead.
    A program with roles of its own adds them with :meth:`extend`, and every theme then draws them.

    >>> from urwid.display.themes import monokai_dark
    >>> monokai_dark.THEME.palette([("status", "black", "dark green", "standout", "@background,bold", "@green")])
    [('status', 'black', 'dark green', 'standout', '#272822,bold', '#a6e22e')]
    """

    #: Name of the theme for a person to read.
    name: str
    #: ``#rrggbb`` color of each role the theme gives, or ``None`` for a theme of the 16 basic colors only.
    #: A theme gives every one of the :data:`COLOR_ROLES` and may give syntax roles, the same ones as in :attr:`basic`.
    #: A syntax role it does not give takes the colors of a color role, see :attr:`syntax_roles`.
    colors: Mapping[str, str] | None
    #: 16-color foreground and background of each role the theme gives, for the syntax palette.
    #: A background is one of the 8 colors every terminal has as a background.
    #: The 16-color fields of a program's own palette entries assume a black terminal background,
    #: so a light theme uses the same table as a dark one, and its syntax palette matches them.
    basic: Mapping[str, BasicColors]
    # The default is a factory: a mapping proxy is not hashable before Python 3.12, so it cannot be a default there.
    #: Style of each syntax token type, as a pygments token type tuple such as ``("Literal", "String")``.
    #: A token type without a style of its own takes the style of its nearest parent, see :meth:`token_attr`.
    #: :data:`SYNTAX` unless given, which styles the tokens by the :data:`SYNTAX_ROLES`.
    syntax: Mapping[tuple[str, ...], SyntaxStyle] = dataclasses.field(default_factory=lambda: SYNTAX)
    #: Color role each syntax role takes its colors from, such as ``{"punctuation": "text"}``.
    #: A syntax role that the theme gives neither colors nor a color role takes the one of
    #: :data:`DEFAULT_SYNTAX_ROLES`.
    #: A syntax role given both colors and a color role must have the colors of that role.
    #: A syntax role that takes the color of ``"text"`` is drawn in the text role of the surface it is on,
    #: see :meth:`syntax_palette`.
    syntax_roles: Mapping[str, str] = dataclasses.field(default_factory=dict)
    #: Roles a program adds, each with the built-in role it takes its colors from, see :meth:`extend`.
    extra_roles: Mapping[str, str] = dataclasses.field(default_factory=dict)
    #: ``#rrggbb`` color the theme gives a role of :attr:`extra_roles` instead of the color of its built-in role.
    extra_colors: Mapping[str, str] = dataclasses.field(default_factory=dict)
    # color role of every syntax role that has one: of syntax_roles, else of DEFAULT_SYNTAX_ROLES for a role not given
    _color_roles: Mapping[str, str] = dataclasses.field(init=False, repr=False)

    def __post_init__(self) -> None:
        """Check every role and color, and keep read-only copies of the mappings.

        :raises ValueError: a color role is missing, a role is unknown, :attr:`colors` and :attr:`basic` give
            different syntax roles, a color is not ``#rrggbb`` in lower case,
            a 16-color foreground is not one of the 16 basic colors,
            a 16-color background is not one of the 8 basic backgrounds,
            a syntax style names an unknown role, the background of a syntax style has settings,
            or :attr:`syntax_roles` maps a name that is not a syntax role, or to one that is not a color role,
            or to a color role whose colors differ from those the theme gives the syntax role.
            Also when an extra role is not a lower-case name or is a built-in role, its built-in role is unknown,
            or :attr:`extra_colors` colors a role that is not extra, or is given to a theme without high colors.
        """
        tables = {"basic": self.basic} if self.colors is None else {"colors": self.colors, "basic": self.basic}
        for field, table in tables.items():
            if not set(COLOR_ROLES) <= set(table) <= set(ROLES):
                raise ValueError(
                    f"{field} of theme {self.name!r} must have the roles {COLOR_ROLES} and may have syntax roles, "
                    f"not {sorted(table)}"
                )
        if self.colors is not None and set(self.colors) != set(self.basic):
            raise ValueError(f"colors and basic of theme {self.name!r} give different syntax roles")
        for role, color in {**(self.colors or {}), **self.extra_colors}.items():
            if not _HIGH_COLOR.fullmatch(color):
                raise ValueError(f"color of {role!r} in theme {self.name!r} is not '#rrggbb': {color!r}")
        for role, (foreground, background) in self.basic.items():
            if foreground not in _BASIC_FOREGROUNDS:
                raise ValueError(f"16-color foreground of {role!r} in theme {self.name!r} is not basic: {foreground!r}")
            if background not in _BASIC_BACKGROUNDS:
                raise ValueError(f"16-color background of {role!r} in theme {self.name!r} is not basic: {background!r}")
        for token, style in self.syntax.items():
            for spec in (style.foreground, style.background):
                if spec is not None and _role(spec) is None:
                    raise ValueError(f"style of {token} in theme {self.name!r} names no role: {spec!r}")
            if style.background is not None and "," in style.background:
                raise ValueError(f"background of {token} in theme {self.name!r} has settings: {style.background!r}")
        for syntax_role, color_role in self.syntax_roles.items():
            if syntax_role not in SYNTAX_ROLES or color_role not in COLOR_ROLES:
                raise ValueError(
                    f"syntax_roles of theme {self.name!r} maps {syntax_role!r} to {color_role!r}: "
                    "the keys are syntax roles, the values color roles"
                )
            for field, table in tables.items():
                if syntax_role in table and table[syntax_role] != table[color_role]:
                    raise ValueError(
                        f"{field} of theme {self.name!r} gives {syntax_role!r} other colors than {color_role!r}, "
                        "which syntax_roles says it takes"
                    )
        for role, built_in in self.extra_roles.items():
            if not _EXTRA_ROLE.fullmatch(role) or role in ROLES or built_in not in ROLES:
                raise ValueError(
                    f"extra role {role!r} of theme {self.name!r} must be a lower-case name other than a built-in role, "
                    f"and take the colors of a built-in role, not {built_in!r}"
                )
        if unknown := set(self.extra_colors) - set(self.extra_roles):
            raise ValueError(f"extra_colors of theme {self.name!r} color roles that are not extra: {sorted(unknown)}")
        if self.colors is None and self.extra_colors:
            raise ValueError(f"theme {self.name!r} has no high colors, so it has no extra_colors")
        color_roles = {role: DEFAULT_SYNTAX_ROLES[role] for role in SYNTAX_ROLES if role not in self.basic}
        color_roles.update(self.syntax_roles)
        if self.colors is not None:
            object.__setattr__(self, "colors", types.MappingProxyType(dict(self.colors)))
        object.__setattr__(self, "basic", types.MappingProxyType(dict(self.basic)))
        object.__setattr__(self, "syntax", types.MappingProxyType(dict(self.syntax)))
        object.__setattr__(self, "syntax_roles", types.MappingProxyType(dict(self.syntax_roles)))
        object.__setattr__(self, "extra_roles", types.MappingProxyType(dict(self.extra_roles)))
        object.__setattr__(self, "extra_colors", types.MappingProxyType(dict(self.extra_colors)))
        object.__setattr__(self, "_color_roles", types.MappingProxyType(color_roles))

    def _given(self, role: str) -> str:
        """Return the role whose colors the theme gives for the built-in *role*: itself, or the color role it takes."""
        return role if role in self.basic else self._color_roles[role]

    def extend(self, roles: Mapping[str, str], *, colors: Mapping[str, str] | None = None) -> Theme:
        """Return the theme with the roles of a program added.

        A palette entry names an extra role after :data:`ROLE_PREFIX`, as it names a built-in role.
        Each extra role takes the colors of the built-in role *roles* gives it, unless *colors* gives it a color.
        A role the theme already has as extra takes its new built-in role, and keeps an earlier color only when it
        is not given a new built-in role.

        >>> from urwid.display.themes import monokai_dark
        >>> theme = monokai_dark.THEME.extend({"hint": "comment", "alert": "red"}, colors={"alert": "#ff0000"})
        >>> theme.color("@hint"), theme.color("@alert,bold")
        ('#75715e', '#ff0000,bold')

        :param roles: the built-in role of each extra role
        :param colors: ``#rrggbb`` color of extra roles, for a theme with high colors
        :raises ValueError: an extra role is not a lower-case name or is a built-in role,
            or the role it takes the colors of is not built in.
            Also when *colors* names a role that is not extra, holds a color other than ``#rrggbb`` in lower case,
            or is given to a theme without high colors.
        """
        kept = {role: color for role, color in self.extra_colors.items() if role not in roles}
        return dataclasses.replace(
            self,
            extra_roles={**self.extra_roles, **roles},
            extra_colors={**kept, **(colors or {})},
        )

    def color(self, spec: str, *, background: bool = False) -> str:
        """Return *spec* with a role at its start replaced by the color of the role.

        A spec that does not start with :data:`ROLE_PREFIX`, such as ``"inherit"``, ``"yellow"`` or ``"#000000"``,
        is a color and is returned as it is.
        An extra role, see :meth:`extend`, has the color of :attr:`extra_colors` or of its built-in role.
        A theme without high colors gives the 16-color foreground of the role,
        or its background when *background* is set.

        >>> from urwid.display.themes import monokai_dark
        >>> (
        ...     monokai_dark.THEME.color("@cyan,bold"),
        ...     monokai_dark.THEME.color("@keyword"),
        ...     monokai_dark.THEME.color("yellow"),
        ... )
        ('#66d9ef,bold', '#f92672', 'yellow')

        :raises ValueError: *spec* starts with :data:`ROLE_PREFIX` but names none of the :data:`ROLES`
            and none of the :attr:`extra_roles`.
        """
        if not spec.startswith(ROLE_PREFIX):
            return spec
        name, comma, settings = spec.partition(",")
        role = name.removeprefix(ROLE_PREFIX)
        if role in self.extra_colors:
            return self.extra_colors[role] + comma + settings
        role = self.extra_roles.get(role, role)
        if role not in ROLES:
            raise ValueError(f"unknown role in {spec!r}; the roles are {', '.join((*ROLES, *self.extra_roles))}")
        role = self._given(role)
        if self.colors is None:
            basic = self.basic[role]
            return (basic.background if background else basic.foreground) + comma + settings
        return self.colors[role] + comma + settings

    def palette(self, entries: Iterable[PaletteEntry]) -> list[PaletteEntry]:
        """Return *entries* with the roles in their high-color foreground and background replaced, see :meth:`color`.

        A theme without high colors puts the 16-color foreground and background of each entry there instead,
        so the program looks the same on every terminal that has colors.

        :param entries: palette entries whose last two fields name roles.
        """
        if self.colors is None:
            palette: list[PaletteEntry] = []
            for name, foreground, background, mono, high_foreground, high_background in entries:
                # Checked as a theme with high colors would, so an unknown role fails in every theme.
                self.color(high_foreground)
                self.color(high_background, background=True)
                palette.append((name, foreground, background, mono, foreground, background))
            return palette
        return [
            (name, foreground, background, mono, self.color(high_foreground), self.color(high_background))
            for name, foreground, background, mono, high_foreground, high_background in entries
        ]

    def syntax_palette(self, *, background: str = "@background") -> list[PaletteEntry]:
        """Return a palette entry for each syntax token type that has a style, named by the token type tuple.

        A token styled ``"@text"`` without a background of its own is drawn in the text role of *background*,
        such as ``"@panel_text"`` on ``"@panel"``.
        So is a token styled with a syntax role that takes the color of ``"text"``, see :attr:`syntax_roles`.
        An extra role as *background* counts as the built-in role it takes its colors from.

        :param background: role of the background of a token without a background of its own,
            the background of the text the tokens are drawn in.
        :raises ValueError: *background* is not one of the roles or of the :attr:`extra_roles`,
            written after :data:`ROLE_PREFIX` such as ``"@panel"``, or has settings after a comma.
        """
        name = background.removeprefix(ROLE_PREFIX)
        surface = self.extra_roles.get(name, name)
        if not background.startswith(ROLE_PREFIX) or "," in background or surface not in ROLES:
            raise ValueError(f"not a role: {background!r}")
        entries: list[PaletteEntry] = []
        for token, (style_foreground, token_background, mono) in self.syntax.items():
            role = typing.cast("str", _role(style_foreground))
            _role_spec, comma, settings = style_foreground.partition(",")
            if token_background is None and "text" in {role, self._color_roles.get(role)}:
                role = _SURFACE_TEXT.get(surface, role)
            back = typing.cast("str", _role(token_background)) if token_background else surface
            high_back = token_background or background
            entries.append(
                (
                    token,
                    self.basic[self._given(role)].foreground + comma + settings,
                    self.basic[self._given(back)].background,
                    mono,
                    self.color(ROLE_PREFIX + role + comma + settings),
                    self.color(high_back, background=True),
                )
            )
        return entries

    def token_attr(self, token: Sequence[str]) -> tuple[str, ...] | None:
        """Return the palette entry name of a pygments token type: the type or its nearest parent with a style.

        A pygments token type is a tuple of names, so it is passed as it is.
        ``None`` means the token is drawn as plain text.

        >>> from urwid.display.themes import monokai_dark
        >>> monokai_dark.THEME.token_attr(("Literal", "String", "Double"))
        ('Literal', 'String')
        >>> print(monokai_dark.THEME.token_attr(("Text",)))
        None
        """
        for end in range(len(token), 0, -1):
            prefix = tuple(token[:end])
            if prefix in self.syntax:
                return prefix
        return None


def available() -> tuple[str, ...]:
    """Return the names of the theme modules in :data:`PACKAGE`, sorted, without importing any of them.

    A module whose name starts with an underscore is a helper of the themes, not a theme.

    >>> available()
    ('catppuccin_latte', 'catppuccin_mocha', 'linux', 'monokai_dark', 'monokai_light')
    """
    package = importlib.import_module(PACKAGE)
    return tuple(sorted(module.name for module in pkgutil.iter_modules(package.__path__) if module.name[0] != "_"))


def load(name: str) -> Theme:
    """Import the theme module *name* and return its theme.

    Only that module is imported, the first time it is asked for.

    >>> load("monokai_light").name
    'Monokai light'

    :raises ValueError: *name* is not one of :func:`available`.
    :raises TypeError: the module has no :class:`Theme` named ``THEME``.
    """
    names = available()
    if name not in names:
        raise ValueError(f"no theme {name!r}; the themes are {', '.join(names)}")
    theme = getattr(importlib.import_module(f"{PACKAGE}.{name}"), "THEME", None)
    if not isinstance(theme, Theme):
        raise TypeError(f"theme module {name!r} has no Theme named THEME")
    return theme


class Highlighter:
    """Highlighter for :attr:`urwid.Edit.highlighter` that colors text by the tokens of a ``pygments`` lexer.

    Each token is drawn with the palette entry :meth:`Theme.token_attr` names,
    so the palette of the loop includes :meth:`Theme.syntax_palette`.
    The markup is built from slices of the text itself, between the offsets the lexer reports,
    so it always joins back to exactly the text it was given.

    >>> from urwid.display.themes import monokai_dark
    >>> class Words:
    ...     def get_tokens_unprocessed(self, text):
    ...         yield 0, ("Keyword",), text[:3]
    ...         yield 3, ("Text",), text[3:]
    >>> Highlighter(Words(), monokai_dark.THEME)("def f")
    [(('Keyword',), 'def'), ' f']
    """

    __slots__ = ("__weakref__", "_attr", "lexer")

    def __init__(self, lexer: Lexer, theme: Theme) -> None:
        """Highlight with *lexer* in the styles of *theme*."""
        self.lexer = lexer
        # pygments has a few hundred token types
        self._attr = functools.lru_cache(maxsize=256)(theme.token_attr)

    def __call__(self, text: str) -> _TagMarkup:
        """Return *text* as markup, colored by token type, with adjacent runs of one color joined."""
        runs: list[tuple[tuple[str, ...] | None, int, int]] = []  # (palette entry or None, start, end) of each run
        done = 0
        for offset, token, value in self.lexer.get_tokens_unprocessed(text):
            if offset < done:  # an offset the lexer reports out of order is left uncolored
                continue
            end = min(offset + len(value), len(text))
            for attr, start, stop in ((None, done, offset), (self._attr(token), offset, end)):
                if start == stop:
                    continue
                if runs and runs[-1][0] == attr:
                    runs[-1] = (attr, runs[-1][1], stop)
                else:
                    runs.append((attr, start, stop))
            done = end
        if done < len(text):
            runs.append((None, done, len(text)))
        return [text[start:stop] if attr is None else (attr, text[start:stop]) for attr, start, stop in runs] or ""
