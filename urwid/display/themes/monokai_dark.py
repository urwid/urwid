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
"""The dark Monokai theme: the colors of the Monokai color scheme by Wimer Hazenberg (2006)."""

from __future__ import annotations

import typing

from urwid.display import theming
from urwid.display.themes import _basic, _syntax

THEME: typing.Final = theming.Theme(
    name="Monokai dark",
    colors=_syntax.with_syntax_roles(
        {
            "background": "#272822",
            "panel": "#3e3d32",
            "selection": "#49483e",
            "shadow": "#1e1f1c",
            "text": "#f8f8f2",
            "panel_text": "#f8f8f2",
            "selection_text": "#f8f8f2",
            "comment": "#75715e",
            "red": "#f92672",
            "maroon": "#f92672",
            "orange": "#fd971f",
            "yellow": "#e6db74",
            "green": "#a6e22e",
            "teal": "#66d9ef",
            "cyan": "#66d9ef",
            "blue": "#66d9ef",
            "purple": "#ae81ff",
            "pink": "#f92672",
        },
        _syntax.MONOKAI,
    ),
    basic=_syntax.with_syntax_roles(_basic.DARK, _syntax.MONOKAI),
    syntax_roles=_syntax.MONOKAI,
)
