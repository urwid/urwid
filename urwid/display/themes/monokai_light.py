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
"""A light theme derived from the Monokai color scheme by Wimer Hazenberg (2006).

The hues of the dark theme are darkened to read on a light background.
These colors are not part of the original scheme.
"""

from __future__ import annotations

import typing

from urwid.display import theming
from urwid.display.themes import _basic, _syntax

THEME: typing.Final = theming.Theme(
    name="Monokai light",
    colors=_syntax.with_syntax_roles(
        {
            "background": "#fafafa",
            "panel": "#e6e6dc",
            "selection": "#d6d6ca",
            "shadow": "#b8b8ae",
            "text": "#272822",
            "panel_text": "#272822",
            "selection_text": "#272822",
            "comment": "#8a8670",
            "red": "#e0115f",
            "maroon": "#e0115f",
            "orange": "#d75f00",
            "yellow": "#998f00",
            "green": "#5f8700",
            "teal": "#0087af",
            "cyan": "#0087af",
            "blue": "#0087af",
            "purple": "#7a4ec4",
            "pink": "#e0115f",
        },
        _syntax.MONOKAI,
    ),
    basic=_syntax.with_syntax_roles(_basic.DARK, _syntax.MONOKAI),
    syntax_roles=_syntax.MONOKAI,
)
