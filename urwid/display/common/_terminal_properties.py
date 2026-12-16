# Urwid common display code
#    Copyright (C) 2004-2011  Ian Ward
#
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

"""The properties of a terminal that decide how text is written for it."""

from __future__ import annotations

import dataclasses

from urwid.display.common import _depth

__all__ = ("TerminalProperties",)

# bound at run time, so typing.get_type_hints() and the documentation resolve the annotation
_ColorCount = _depth.ColorCount


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True)
class TerminalProperties:
    """The properties of a terminal.

    They decide how text is written for the terminal.
    A raw screen draws with the properties of its terminal.
    The raw, curses, web and WebSocket screens give theirs as ``terminal_properties``,
    and :func:`~urwid.display.canvas_to_ansi` and the other ANSI writers take them.
    :func:`~urwid.display.raw.detect_terminal_properties` takes them from TERM, its terminfo entry and the environment;
    it never turns on :attr:`hyperlinks`, since no query for OSC 8 support exists.
    """

    colors: _ColorCount
    has_underline: bool
    fg_bright_is_bold: bool
    bg_bright_is_blink: bool
    back_color_erase: bool
    underline_styles: bool = False
    hyperlinks: bool = False
    #: the terminal takes palette colors from fbterm's own ``CSI 1;n }`` and ``CSI 2;n }`` and draws no true color
    fbterm_colors: bool = False
