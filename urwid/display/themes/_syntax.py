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
"""The color role each color scheme gives the syntax roles, shared by the themes of that scheme."""

from __future__ import annotations

import typing

if typing.TYPE_CHECKING:
    from collections.abc import Mapping

#: Color role of each syntax role in the Monokai color scheme, also used by the 16-color theme.
MONOKAI: typing.Final[Mapping[str, str]] = {
    "keyword": "red",
    "type": "cyan",
    "function": "green",
    "attribute": "green",
    "builtin": "cyan",
    "constant": "purple",
    "string": "yellow",
    "escape": "purple",
    "operator": "red",
    "punctuation": "text",
    "tag": "red",
    "label": "orange",
    "preprocessor": "red",
}

#: Color role of each syntax role after the code editor colors of the Catppuccin style guide:
#: mauve keywords, green strings, peach constants, blue functions, sky operators, overlay 2 comments and delimiters.
CATPPUCCIN: typing.Final[Mapping[str, str]] = {
    "keyword": "purple",
    "type": "yellow",
    "function": "blue",
    "attribute": "yellow",
    "builtin": "red",
    "constant": "orange",
    "string": "green",
    "escape": "pink",
    "operator": "cyan",
    "punctuation": "comment",
    "tag": "blue",
    "label": "text",
    "preprocessor": "pink",
}
