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
    "PACKAGE",
    "ROLES",
    "BasicColors",
    "Highlighter",
    "Lexer",
    "PaletteEntry",
    "SyntaxStyle",
    "Theme",
    "available",
    "load",
)

#: The roles a theme gives a color to; palette entries name a role instead of a color.
ROLES: typing.Final = (
    "background",  # the screen
    "panel",  # bars, dialogs and buttons on the background
    "selection",  # selected text, and buttons on a panel
    "shadow",  # shadows, darker than the background in a dark theme
    "text",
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

    #: Role of the foreground, with settings after a comma, such as ``"text,bold"``.
    foreground: str
    #: Role of the background, ``None`` for the background of the text the token is in.
    background: str | None = None
    #: Settings on a monochrome display.
    mono: str = ""


class Lexer(typing.Protocol):
    """The part of a ``pygments`` lexer that :class:`Highlighter` uses."""

    def get_tokens_unprocessed(self, text: str) -> Iterator[tuple[int, tuple[str, ...], str]]:
        """Return the offset, the token type and the text of each token of *text*."""
        ...


#: the namespace package the theme modules are in
PACKAGE: typing.Final = "urwid.display.themes"

_HIGH_COLOR: typing.Final = re.compile(r"#[0-9a-f]{6}")
#: the 16 basic foreground colors, and the 8 of them every terminal has as a background
_BASIC_FOREGROUNDS: typing.Final = frozenset(_BASIC_COLORS)
_BASIC_BACKGROUNDS: typing.Final = frozenset(_BASIC_COLORS[:8])


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True, eq=False)
class Theme:
    """The colors of one color scheme, by role, and the styles of syntax tokens in it.

    A palette entry of a program names a role, such as ``"panel"`` or ``"cyan,bold"``, in its high-color fields.
    :meth:`palette` replaces each role with the color of the theme,
    so one list of entries draws the program in any theme.
    A theme without high colors, such as :mod:`urwid.display.themes.linux`, uses the 16-color fields
    of each entry on every terminal instead.

    >>> from urwid.display.themes import monokai_dark
    >>> monokai_dark.THEME.palette([("status", "black", "dark green", "standout", "background,bold", "green")])
    [('status', 'black', 'dark green', 'standout', '#272822,bold', '#a6e22e')]
    """

    #: Name of the theme for a person to read.
    name: str
    #: ``#rrggbb`` color of each of the :data:`ROLES`, or ``None`` for a theme of the 16 basic colors only.
    colors: Mapping[str, str] | None
    #: 16-color foreground and background of each of the :data:`ROLES`, for the syntax palette.
    #: A background is one of the 8 colors every terminal has as a background.
    #: The 16-color fields of a program's own palette entries assume a black terminal background,
    #: so a light theme uses the same table as a dark one, and its syntax palette matches them.
    basic: Mapping[str, BasicColors]
    #: Style of each syntax token type, as a pygments token type tuple such as ``("Literal", "String")``.
    #: A token type without a style of its own takes the style of its nearest parent, see :meth:`token_attr`.
    syntax: Mapping[tuple[str, ...], SyntaxStyle]

    def __post_init__(self) -> None:
        """Check every role and color, and keep read-only copies of the mappings.

        :raises ValueError: a role is missing or unknown, a color is not ``#rrggbb`` in lower case,
            a 16-color foreground is not one of the 16 basic colors,
            a 16-color background is not one of the 8 basic backgrounds,
            or a syntax style names an unknown role.
        """
        tables = {"basic": self.basic} if self.colors is None else {"colors": self.colors, "basic": self.basic}
        for field, table in tables.items():
            if set(table) != set(ROLES):
                raise ValueError(f"{field} of theme {self.name!r} must have the roles {ROLES}, not {sorted(table)}")
        for role, color in (self.colors or {}).items():
            if not _HIGH_COLOR.fullmatch(color):
                raise ValueError(f"color of {role!r} in theme {self.name!r} is not '#rrggbb': {color!r}")
        for role, (foreground, background) in self.basic.items():
            if foreground not in _BASIC_FOREGROUNDS:
                raise ValueError(f"16-color foreground of {role!r} in theme {self.name!r} is not basic: {foreground!r}")
            if background not in _BASIC_BACKGROUNDS:
                raise ValueError(f"16-color background of {role!r} in theme {self.name!r} is not basic: {background!r}")
        for token, style in self.syntax.items():
            for named in (style.foreground.partition(",")[0], style.background):
                if named is not None and named not in ROLES:
                    raise ValueError(f"style of {token} in theme {self.name!r} names an unknown role {named!r}")
        if self.colors is not None:
            object.__setattr__(self, "colors", types.MappingProxyType(dict(self.colors)))
        object.__setattr__(self, "basic", types.MappingProxyType(dict(self.basic)))
        object.__setattr__(self, "syntax", types.MappingProxyType(dict(self.syntax)))

    def color(self, spec: str, *, background: bool = False) -> str:
        """Return *spec* with a role at its start replaced by the color of the role.

        A spec that does not start with a role, such as ``"inherit"`` or ``"#000000"``, is returned as it is.
        A theme without high colors gives the 16-color foreground of the role,
        or its background when *background* is set.

        >>> from urwid.display.themes import monokai_dark
        >>> monokai_dark.THEME.color("cyan,bold"), monokai_dark.THEME.color("inherit")
        ('#66d9ef,bold', 'inherit')
        """
        role, comma, settings = spec.partition(",")
        if role not in self.basic:
            return spec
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
            return [
                (name, foreground, background, mono, foreground, background)
                for name, foreground, background, mono, _high_foreground, _high_background in entries
            ]
        return [
            (name, foreground, background, mono, self.color(high_foreground), self.color(high_background))
            for name, foreground, background, mono, high_foreground, high_background in entries
        ]

    def syntax_palette(self, *, background: str = "background") -> list[PaletteEntry]:
        """Return a palette entry for each syntax token type that has a style, named by the token type tuple.

        :param background: role of the background of a token without a background of its own,
            the background of the text the tokens are drawn in.
        :raises ValueError: *background* is not one of the :data:`ROLES`.
        """
        if background not in ROLES:
            raise ValueError(f"unknown role {background!r}")
        entries: list[PaletteEntry] = []
        for token, (foreground, token_background, mono) in self.syntax.items():
            role, comma, settings = foreground.partition(",")
            back = token_background or background
            entries.append(
                (
                    token,
                    self.basic[role].foreground + comma + settings,
                    self.basic[back].background,
                    mono,
                    self.color(foreground),
                    self.color(back, background=True),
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
