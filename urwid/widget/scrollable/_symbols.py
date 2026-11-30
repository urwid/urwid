# Copyright (C) 2024 Urwid developers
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
#
# Copyright (C) 2017-2024 rndusr (https://github.com/rndusr)
# Re-licensed from gpl-3.0 with author permission.
# Permission comment link: https://github.com/markqvist/NomadNet/pull/46#issuecomment-1892712616

"""Symbols for drawing a :class:`ScrollBar` and a :class:`HorizontalScrollBar`."""

from __future__ import annotations

import enum

from ..constants import BOX_SYMBOLS, SHADE_SYMBOLS, OverflowSymbols


class ScrollbarSymbols(enum.StrEnum):
    """Common symbols suitable for scrollbar.

    The thumb and trough symbols come first, and the ``ARROW_*`` pairs for the end markers follow them.

    Only these members are also drawn on terminals without UTF-8, where the others are drawn as ``?``:

    - ASCII: :attr:`ARROW_ASCII_UP` and :attr:`ARROW_ASCII_DOWN`.
    - DEC special graphics: :attr:`MEDIUM_SHADE`, :attr:`DRAWING_LIGHT`, :attr:`BLACK_VERTICAL_RECTANGLE`
      and :attr:`MIDDLE_DOT`.

    .. note::
        The default terminal fonts of GNOME, KDE Plasma and Xfce on Ubuntu, Fedora and Arch,
        and of Windows Terminal, show every member.
        The default fonts of the Linux virtual console are:

        - Ubuntu: Fixed 8x16.
        - Fedora and openSUSE: eurlatgr.
        - Arch: the built-in 8x16 font of the kernel.

        The default fonts of the Linux virtual console and of the classic Windows console
        show these non-ASCII members:

        =============================  ======  ======  ======  ====  =======
        Member                         Symbol  Ubuntu  Fedora  Arch  Windows
        =============================  ======  ======  ======  ====  =======
        ``FULL_BLOCK``                 █       yes     yes     yes   yes
        ``DARK_SHADE``                 ▓       no      yes     yes   yes
        ``MEDIUM_SHADE``               ▒       yes     yes     yes   yes
        ``LITE_SHADE``                 ░       yes     yes     yes   yes
        ``DRAWING_LIGHT``              │       yes     yes     yes   yes
        ``DRAWING_LIGHT_2_DASH``       ╎       yes     no      no    no
        ``DRAWING_LIGHT_3_DASH``       ┆       yes     no      no    no
        ``DRAWING_LIGHT_4_DASH``       ┊       yes     no      no    no
        ``DRAWING_HEAVY``              ┃       yes     yes     no    no
        ``DRAWING_HEAVY_2_DASH``       ╏       yes     no      no    no
        ``DRAWING_HEAVY_3_DASH``       ┇       yes     no      no    no
        ``DRAWING_HEAVY_4_DASH``       ┋       yes     no      no    no
        ``DRAWING_DOUBLE``             ║       yes     yes     yes   yes
        ``BLACK_VERTICAL_RECTANGLE``   ▮       yes     no      no    no
        ``MIDDLE_DOT``                 ·       yes     yes     yes   yes
        ``WHITE_VERTICAL_RECTANGLE``   ▯       no      no      no    no
        ``BLACK_SQUARE``               ■       yes     yes     yes   yes
        ``WHITE_SQUARE``               □       no      no      no    yes
        ``BULLET``                     •       yes     yes     yes   yes
        ``BLACK_CIRCLE``               ●       yes     yes     no    yes
        ``WHITE_CIRCLE``               ○       no      no      yes   yes
        ``ARROW_TRIANGLE_UP``          ▲       yes     no      yes   yes
        ``ARROW_TRIANGLE_DOWN``        ▼       yes     no      yes   yes
        ``ARROW_SMALL_TRIANGLE_UP``    ▴       yes     no      no    no
        ``ARROW_SMALL_TRIANGLE_DOWN``  ▾       yes     no      no    no
        ``ARROW_WHITE_TRIANGLE_UP``    △       no      no      no    no
        ``ARROW_WHITE_TRIANGLE_DOWN``  ▽       no      no      no    no
        ``ARROW_UP``                   ↑       yes     yes     yes   yes
        ``ARROW_DOWN``                 ↓       yes     yes     yes   yes
        ``ARROW_HEAVY_UP``             ⬆       no      no      no    no
        ``ARROW_HEAVY_DOWN``           ⬇       no      no      no    no
        ``ARROW_MODIFIER_UP``          U+02C4  no      no      no    no
        ``ARROW_MODIFIER_DOWN``        U+02C5  no      no      no    no
        =============================  ======  ======  ======  ====  =======

        A member marked ``no`` needs a console font with wider coverage.
    """

    FULL_BLOCK = SHADE_SYMBOLS.FULL_BLOCK
    DARK_SHADE = SHADE_SYMBOLS.DARK_SHADE
    MEDIUM_SHADE = SHADE_SYMBOLS.MEDIUM_SHADE
    LITE_SHADE = SHADE_SYMBOLS.LITE_SHADE

    DRAWING_LIGHT = BOX_SYMBOLS.LIGHT.VERTICAL
    DRAWING_LIGHT_2_DASH = BOX_SYMBOLS.LIGHT.VERTICAL_2_DASH
    DRAWING_LIGHT_3_DASH = BOX_SYMBOLS.LIGHT.VERTICAL_3_DASH
    DRAWING_LIGHT_4_DASH = BOX_SYMBOLS.LIGHT.VERTICAL_4_DASH

    DRAWING_HEAVY = BOX_SYMBOLS.HEAVY.VERTICAL
    DRAWING_HEAVY_2_DASH = BOX_SYMBOLS.HEAVY.VERTICAL_2_DASH
    DRAWING_HEAVY_3_DASH = BOX_SYMBOLS.HEAVY.VERTICAL_3_DASH
    DRAWING_HEAVY_4_DASH = BOX_SYMBOLS.HEAVY.VERTICAL_4_DASH

    DRAWING_DOUBLE = BOX_SYMBOLS.DOUBLE.VERTICAL

    BLACK_VERTICAL_RECTANGLE = "▮"
    MIDDLE_DOT = "·"
    WHITE_VERTICAL_RECTANGLE = "▯"
    BLACK_SQUARE = "■"
    WHITE_SQUARE = "□"
    BULLET = "•"
    BLACK_CIRCLE = "●"
    WHITE_CIRCLE = "○"

    ARROW_TRIANGLE_UP = "▲"
    ARROW_TRIANGLE_DOWN = "▼"
    ARROW_SMALL_TRIANGLE_UP = "▴"
    ARROW_SMALL_TRIANGLE_DOWN = "▾"
    ARROW_WHITE_TRIANGLE_UP = "△"
    ARROW_WHITE_TRIANGLE_DOWN = "▽"
    ARROW_UP = "↑"
    ARROW_DOWN = "↓"
    ARROW_HEAVY_UP = "⬆"
    ARROW_HEAVY_DOWN = "⬇"
    ARROW_MODIFIER_UP = "˄"  # noqa: RUF001
    ARROW_MODIFIER_DOWN = "˅"
    ARROW_ASCII_UP = "^"
    ARROW_ASCII_DOWN = "v"


class HorizontalScrollbarSymbols(enum.StrEnum):
    """Common symbols suitable for a horizontal scroll bar.

    It pairs with :class:`ScrollbarSymbols` member for member: the lines run sideways,
    and the ``ARROW_*`` pairs for the end markers point left and right.

    Only these members are also drawn on terminals without UTF-8, where the others are drawn as ``?``:

    - ASCII: :attr:`ARROW_ASCII_LEFT` and :attr:`ARROW_ASCII_RIGHT`.
    - DEC special graphics: :attr:`MEDIUM_SHADE`, :attr:`DRAWING_LIGHT` and :attr:`MIDDLE_DOT`.

    .. note::
        The default terminal fonts of GNOME, KDE Plasma and Xfce on Ubuntu, Fedora and Arch,
        and of Windows Terminal, show every member.
        The default fonts of the Linux virtual console are:

        - Ubuntu: Fixed 8x16.
        - Fedora and openSUSE: eurlatgr.
        - Arch: the built-in 8x16 font of the kernel.

        The default fonts of the Linux virtual console and of the classic Windows console
        show these non-ASCII members:

        ==============================  ======  ======  ======  ====  =======
        Member                          Symbol  Ubuntu  Fedora  Arch  Windows
        ==============================  ======  ======  ======  ====  =======
        ``FULL_BLOCK``                  █       yes     yes     yes   yes
        ``DARK_SHADE``                  ▓       no      yes     yes   yes
        ``MEDIUM_SHADE``                ▒       yes     yes     yes   yes
        ``LITE_SHADE``                  ░       yes     yes     yes   yes
        ``DRAWING_LIGHT``               ─       yes     yes     yes   yes
        ``DRAWING_LIGHT_2_DASH``        ╌       yes     no      no    no
        ``DRAWING_LIGHT_3_DASH``        ┄       yes     no      no    no
        ``DRAWING_LIGHT_4_DASH``        ┈       yes     no      no    no
        ``DRAWING_HEAVY``               ━       yes     yes     no    no
        ``DRAWING_HEAVY_2_DASH``        ╍       yes     no      no    no
        ``DRAWING_HEAVY_3_DASH``        ┅       yes     no      no    no
        ``DRAWING_HEAVY_4_DASH``        ┉       yes     no      no    no
        ``DRAWING_DOUBLE``              ═       yes     yes     yes   yes
        ``MIDDLE_DOT``                  ·       yes     yes     yes   yes
        ``BLACK_SQUARE``                ■       yes     yes     yes   yes
        ``WHITE_SQUARE``                □       no      no      no    yes
        ``BULLET``                      •       yes     yes     yes   yes
        ``BLACK_CIRCLE``                ●       yes     yes     no    yes
        ``WHITE_CIRCLE``                ○       no      no      yes   yes
        ``ARROW_TRIANGLE_LEFT``         ◀       yes     no      yes   no
        ``ARROW_TRIANGLE_RIGHT``        ▶       yes     no      yes   no
        ``ARROW_SMALL_TRIANGLE_LEFT``   ◂       yes     no      no    no
        ``ARROW_SMALL_TRIANGLE_RIGHT``  ▸       yes     no      no    no
        ``ARROW_WHITE_TRIANGLE_LEFT``   ◁       no      no      no    no
        ``ARROW_WHITE_TRIANGLE_RIGHT``  ▷       no      no      no    no
        ``ARROW_LEFT``                  ←       yes     yes     yes   yes
        ``ARROW_RIGHT``                 →       yes     yes     yes   yes
        ==============================  ======  ======  ======  ====  =======

        A member marked ``no`` needs a console font with wider coverage.
    """

    FULL_BLOCK = SHADE_SYMBOLS.FULL_BLOCK
    DARK_SHADE = SHADE_SYMBOLS.DARK_SHADE
    MEDIUM_SHADE = SHADE_SYMBOLS.MEDIUM_SHADE
    LITE_SHADE = SHADE_SYMBOLS.LITE_SHADE

    DRAWING_LIGHT = BOX_SYMBOLS.LIGHT.HORIZONTAL
    DRAWING_LIGHT_2_DASH = BOX_SYMBOLS.LIGHT.HORIZONTAL_2_DASHES
    DRAWING_LIGHT_3_DASH = BOX_SYMBOLS.LIGHT.HORIZONTAL_3_DASHES
    DRAWING_LIGHT_4_DASH = BOX_SYMBOLS.LIGHT.HORIZONTAL_4_DASHES

    DRAWING_HEAVY = BOX_SYMBOLS.HEAVY.HORIZONTAL
    DRAWING_HEAVY_2_DASH = BOX_SYMBOLS.HEAVY.HORIZONTAL_2_DASHES
    DRAWING_HEAVY_3_DASH = BOX_SYMBOLS.HEAVY.HORIZONTAL_3_DASHES
    DRAWING_HEAVY_4_DASH = BOX_SYMBOLS.HEAVY.HORIZONTAL_4_DASHES

    DRAWING_DOUBLE = BOX_SYMBOLS.DOUBLE.HORIZONTAL

    MIDDLE_DOT = ScrollbarSymbols.MIDDLE_DOT.value
    BLACK_SQUARE = ScrollbarSymbols.BLACK_SQUARE.value
    WHITE_SQUARE = ScrollbarSymbols.WHITE_SQUARE.value
    BULLET = ScrollbarSymbols.BULLET.value
    BLACK_CIRCLE = ScrollbarSymbols.BLACK_CIRCLE.value
    WHITE_CIRCLE = ScrollbarSymbols.WHITE_CIRCLE.value

    ARROW_TRIANGLE_LEFT = OverflowSymbols.ARROW_TRIANGLE_LEFT.value
    ARROW_TRIANGLE_RIGHT = OverflowSymbols.ARROW_TRIANGLE_RIGHT.value
    ARROW_SMALL_TRIANGLE_LEFT = OverflowSymbols.ARROW_SMALL_TRIANGLE_LEFT.value
    ARROW_SMALL_TRIANGLE_RIGHT = OverflowSymbols.ARROW_SMALL_TRIANGLE_RIGHT.value
    ARROW_WHITE_TRIANGLE_LEFT = OverflowSymbols.ARROW_WHITE_TRIANGLE_LEFT.value
    ARROW_WHITE_TRIANGLE_RIGHT = OverflowSymbols.ARROW_WHITE_TRIANGLE_RIGHT.value
    ARROW_LEFT = OverflowSymbols.ARROW_LEFT.value
    ARROW_RIGHT = OverflowSymbols.ARROW_RIGHT.value
    ARROW_ASCII_LEFT = OverflowSymbols.ARROW_ASCII_LEFT.value
    ARROW_ASCII_RIGHT = OverflowSymbols.ARROW_ASCII_RIGHT.value
