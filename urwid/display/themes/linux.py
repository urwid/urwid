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
"""The 16 basic colors only, as the terminal defines them, such as the Linux console's palette.

The theme has no high colors: a palette built with it uses the 16-color fields of each entry on every terminal,
and the syntax palette uses the 16-color foreground and background of each role.
"""

from __future__ import annotations

import typing

from urwid.display import theming
from urwid.display.themes import _basic, _syntax

THEME: typing.Final = theming.Theme(
    name="Linux",
    colors=None,
    basic=_syntax.with_syntax_roles(_basic.DARK, _syntax.MONOKAI),
    syntax_roles=_syntax.MONOKAI,
)
