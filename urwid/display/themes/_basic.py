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
"""16-color foreground and background of each role, shared by the themes."""

from __future__ import annotations

import typing

from urwid.display import theming

#: role -> 16-color foreground and background, for a terminal whose background is black
DARK: typing.Final = {
    "background": theming.BasicColors("black", "black"),
    "panel": theming.BasicColors("dark gray", "black"),
    "selection": theming.BasicColors("dark gray", "dark blue"),
    "shadow": theming.BasicColors("black", "black"),
    "text": theming.BasicColors("light gray", "light gray"),
    "panel_text": theming.BasicColors("light gray", "light gray"),
    "selection_text": theming.BasicColors("light gray", "light gray"),
    "comment": theming.BasicColors("dark gray", "black"),
    "red": theming.BasicColors("light red", "dark red"),
    "maroon": theming.BasicColors("light red", "dark red"),
    "orange": theming.BasicColors("brown", "brown"),
    "yellow": theming.BasicColors("yellow", "brown"),
    "green": theming.BasicColors("light green", "dark green"),
    "teal": theming.BasicColors("light cyan", "dark cyan"),
    "cyan": theming.BasicColors("light cyan", "dark cyan"),
    "blue": theming.BasicColors("light blue", "dark blue"),
    "purple": theming.BasicColors("light magenta", "dark magenta"),
    "pink": theming.BasicColors("light magenta", "dark magenta"),
}
