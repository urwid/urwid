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
"""The Catppuccin Latte theme: the light flavor of the Catppuccin color scheme, https://catppuccin.com.

The colors are in :mod:`urwid.display.themes._catppuccin`, under the MIT licence of Catppuccin.
"""

from __future__ import annotations

import typing

from urwid.display import theming
from urwid.display.themes import _basic, _catppuccin, _syntax

THEME: typing.Final = theming.Theme(
    name="Catppuccin Latte",
    colors=_syntax.with_syntax_roles(
        {
            role: _catppuccin.LATTE[name]
            for role, name in (
                ("background", "base"),
                ("panel", "surface0"),
                ("selection", "surface1"),
                ("shadow", "crust"),
                ("text", "text"),
                ("panel_text", "text"),
                ("selection_text", "text"),
                ("comment", "overlay2"),
                ("red", "red"),
                ("maroon", "maroon"),
                ("orange", "peach"),
                ("yellow", "yellow"),
                ("green", "green"),
                ("teal", "teal"),
                ("cyan", "sky"),
                ("blue", "blue"),
                ("purple", "mauve"),
                ("pink", "pink"),
            )
        },
        _syntax.CATPPUCCIN,
    ),
    basic=_syntax.with_syntax_roles(_basic.DARK, _syntax.CATPPUCCIN),
    syntax_roles=_syntax.CATPPUCCIN,
)
