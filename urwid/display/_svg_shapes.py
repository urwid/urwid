# Urwid SVG shapes of the box-drawing and block element characters
#    Copyright (C) 2026  urwid contributors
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

"""SVG shapes that draw the box-drawing characters (U+2500 to U+257F) and block elements (U+2580 to U+259F).

A font draws these characters with its own line height, which leaves gaps between rows and lines that do not meet.
Shapes fill the whole cell, so a border drawn from them is continuous on every renderer, whatever the font.
"""

from __future__ import annotations

import types
import typing

if typing.TYPE_CHECKING:
    from collections.abc import Mapping

# The weight of each arm of a line character: up, right, down, left; 0 none, 1 light, 2 heavy.
# U+2500 to U+254B and U+2574 to U+257F, in code point order.
_ARMS: Mapping[str, tuple[int, int, int, int]] = types.MappingProxyType(
    dict(
        zip(
            [chr(code) for code in (0x2500, 0x2501, 0x2502, 0x2503, *range(0x250C, 0x254C), *range(0x2574, 0x2580))],
            (
                (0, 1, 0, 1),
                (0, 2, 0, 2),
                (1, 0, 1, 0),
                (2, 0, 2, 0),
                # U+250C to U+251B: the corners
                (0, 1, 1, 0),
                (0, 2, 1, 0),
                (0, 1, 2, 0),
                (0, 2, 2, 0),
                (0, 0, 1, 1),
                (0, 0, 1, 2),
                (0, 0, 2, 1),
                (0, 0, 2, 2),
                (1, 1, 0, 0),
                (1, 2, 0, 0),
                (2, 1, 0, 0),
                (2, 2, 0, 0),
                (1, 0, 0, 1),
                (1, 0, 0, 2),
                (2, 0, 0, 1),
                (2, 0, 0, 2),
                # U+251C to U+252B: vertical and right, vertical and left
                (1, 1, 1, 0),
                (1, 2, 1, 0),
                (2, 1, 1, 0),
                (1, 1, 2, 0),
                (2, 1, 2, 0),
                (2, 2, 1, 0),
                (1, 2, 2, 0),
                (2, 2, 2, 0),
                (1, 0, 1, 1),
                (1, 0, 1, 2),
                (2, 0, 1, 1),
                (1, 0, 2, 1),
                (2, 0, 2, 1),
                (2, 0, 1, 2),
                (1, 0, 2, 2),
                (2, 0, 2, 2),
                # U+252C to U+253B: down and horizontal, up and horizontal
                (0, 1, 1, 1),
                (0, 1, 1, 2),
                (0, 2, 1, 1),
                (0, 2, 1, 2),
                (0, 1, 2, 1),
                (0, 1, 2, 2),
                (0, 2, 2, 1),
                (0, 2, 2, 2),
                (1, 1, 0, 1),
                (1, 1, 0, 2),
                (1, 2, 0, 1),
                (1, 2, 0, 2),
                (2, 1, 0, 1),
                (2, 1, 0, 2),
                (2, 2, 0, 1),
                (2, 2, 0, 2),
                # U+253C to U+254B: vertical and horizontal
                (1, 1, 1, 1),
                (1, 1, 1, 2),
                (1, 2, 1, 1),
                (1, 2, 1, 2),
                (2, 1, 1, 1),
                (1, 1, 2, 1),
                (2, 1, 2, 1),
                (2, 1, 1, 2),
                (2, 2, 1, 1),
                (1, 1, 2, 2),
                (1, 2, 2, 1),
                (2, 2, 1, 2),
                (1, 2, 2, 2),
                (2, 1, 2, 2),
                (2, 2, 2, 1),
                (2, 2, 2, 2),
                # U+2574 to U+257F: half lines
                (0, 0, 0, 1),
                (1, 0, 0, 0),
                (0, 1, 0, 0),
                (0, 0, 1, 0),
                (0, 0, 0, 2),
                (2, 0, 0, 0),
                (0, 2, 0, 0),
                (0, 0, 2, 0),
                (0, 2, 0, 1),
                (1, 0, 2, 0),
                (0, 1, 0, 2),
                (2, 0, 1, 0),
            ),
            strict=True,
        )
    )
)

# Dashed lines: horizontal or not, heavy or not, and the number of dashes.
_DASHES: Mapping[str, tuple[bool, bool, int]] = types.MappingProxyType(
    {
        "┄": (True, False, 3),
        "┅": (True, True, 3),
        "┆": (False, False, 3),
        "┇": (False, True, 3),
        "┈": (True, False, 4),
        "┉": (True, True, 4),
        "┊": (False, False, 4),
        "┋": (False, True, 4),
        "╌": (True, False, 2),
        "╍": (True, True, 2),
        "╎": (False, False, 2),
        "╏": (False, True, 2),
    }
)

# The double and mixed single-double lines, U+2550 to U+256C, as strokes of light weight.
# ("h", row, start, end) is a horizontal stroke and ("v", column, start, end) a vertical one.
# The positions are named: L, R, T and B are the cell's edges; c is the place of a single stroke, 1 and 2 the places
# of the outer and inner strokes of a double line; a trailing "e" is the far side of that stroke.
_DOUBLE: Mapping[str, tuple[tuple[str, str, str, str], ...]] = types.MappingProxyType(
    {
        "═": (("h", "1", "L", "R"), ("h", "2", "L", "R")),
        "║": (("v", "1", "T", "B"), ("v", "2", "T", "B")),
        "╒": (("v", "c", "1", "B"), ("h", "1", "c", "R"), ("h", "2", "c", "R")),
        "╓": (("h", "c", "1", "R"), ("v", "1", "c", "B"), ("v", "2", "c", "B")),
        "╔": (("h", "1", "1", "R"), ("v", "1", "1", "B"), ("h", "2", "2", "R"), ("v", "2", "2", "B")),
        "╕": (("h", "1", "L", "ce"), ("h", "2", "L", "ce"), ("v", "c", "1", "B")),
        "╖": (("h", "c", "L", "2e"), ("v", "1", "c", "B"), ("v", "2", "c", "B")),
        "╗": (("h", "1", "L", "2e"), ("v", "2", "1", "B"), ("h", "2", "L", "1e"), ("v", "1", "2", "B")),
        "╘": (("v", "c", "T", "2e"), ("h", "1", "c", "R"), ("h", "2", "c", "R")),
        "╙": (("h", "c", "1", "R"), ("v", "1", "T", "ce"), ("v", "2", "T", "ce")),
        "╚": (("v", "1", "T", "2e"), ("h", "2", "1", "R"), ("v", "2", "T", "1e"), ("h", "1", "2", "R")),
        "╛": (("v", "c", "T", "2e"), ("h", "1", "L", "ce"), ("h", "2", "L", "ce")),
        "╜": (("h", "c", "L", "2e"), ("v", "1", "T", "ce"), ("v", "2", "T", "ce")),
        "╝": (("v", "2", "T", "2e"), ("h", "2", "L", "2e"), ("v", "1", "T", "1e"), ("h", "1", "L", "1e")),
        "╞": (("v", "c", "T", "B"), ("h", "1", "ce", "R"), ("h", "2", "ce", "R")),
        "╟": (("v", "1", "T", "B"), ("v", "2", "T", "B"), ("h", "c", "2e", "R")),
        "╠": (
            ("v", "1", "T", "B"),
            ("v", "2", "T", "1e"),
            ("h", "1", "2", "R"),
            ("v", "2", "2", "B"),
            ("h", "2", "2", "R"),
        ),
        "╡": (("v", "c", "T", "B"), ("h", "1", "L", "c"), ("h", "2", "L", "c")),
        "╢": (("v", "1", "T", "B"), ("v", "2", "T", "B"), ("h", "c", "L", "1")),
        "╣": (
            ("v", "2", "T", "B"),
            ("v", "1", "T", "1e"),
            ("h", "1", "L", "1e"),
            ("v", "1", "2", "B"),
            ("h", "2", "L", "1e"),
        ),
        "╤": (("h", "1", "L", "R"), ("h", "2", "L", "R"), ("v", "c", "2", "B")),
        "╥": (("h", "c", "L", "R"), ("v", "1", "c", "B"), ("v", "2", "c", "B")),
        "╦": (
            ("h", "1", "L", "R"),
            ("h", "2", "L", "1e"),
            ("v", "1", "2", "B"),
            ("h", "2", "2", "R"),
            ("v", "2", "2", "B"),
        ),
        "╧": (("h", "1", "L", "R"), ("h", "2", "L", "R"), ("v", "c", "T", "1e")),
        "╨": (("h", "c", "L", "R"), ("v", "1", "T", "ce"), ("v", "2", "T", "ce")),
        "╩": (
            ("h", "2", "L", "R"),
            ("h", "1", "L", "1e"),
            ("v", "1", "T", "1e"),
            ("h", "1", "2", "R"),
            ("v", "2", "T", "1e"),
        ),
        "╪": (("v", "c", "T", "B"), ("h", "1", "L", "R"), ("h", "2", "L", "R")),
        "╫": (("v", "1", "T", "B"), ("v", "2", "T", "B"), ("h", "c", "L", "R")),
        "╬": (
            ("h", "1", "L", "1e"),
            ("v", "1", "T", "1e"),
            ("h", "1", "2", "R"),
            ("v", "2", "T", "1e"),
            ("h", "2", "L", "1e"),
            ("v", "1", "2", "B"),
            ("h", "2", "2", "R"),
            ("v", "2", "2", "B"),
        ),
    }
)

# The rounded corners, U+256D to U+2570: the arms each one joins, as (up, right, down, left) flags.
_ARCS: Mapping[str, tuple[bool, bool, bool, bool]] = types.MappingProxyType(
    {
        "╭": (False, True, True, False),
        "╮": (False, False, True, True),
        "╯": (True, False, False, True),
        "╰": (True, True, False, False),
    }
)

# The block elements, U+2580 to U+259F, other than the shades: rectangles as (left, top, right, bottom) in eighths of
# the cell.
_BLOCKS: Mapping[str, tuple[tuple[int, int, int, int], ...]] = types.MappingProxyType(
    {
        "▀": ((0, 0, 8, 4),),
        **{chr(0x2580 + eighths): ((0, 8 - eighths, 8, 8),) for eighths in range(1, 9)},
        **{chr(0x2588 + 8 - eighths): ((0, 0, eighths, 8),) for eighths in range(1, 8)},
        "▐": ((4, 0, 8, 8),),
        "▔": ((0, 0, 8, 1),),
        "▕": ((7, 0, 8, 8),),
        "▖": ((0, 4, 4, 8),),
        "▗": ((4, 4, 8, 8),),
        "▘": ((0, 0, 4, 4),),
        "▙": ((0, 0, 4, 8), (4, 4, 8, 8)),
        "▚": ((0, 0, 4, 4), (4, 4, 8, 8)),
        "▛": ((0, 0, 8, 4), (0, 4, 4, 8)),
        "▜": ((0, 0, 8, 4), (4, 4, 8, 8)),
        "▝": ((4, 0, 8, 4),),
        "▞": ((4, 0, 8, 4), (0, 4, 4, 8)),
        "▟": ((4, 0, 8, 8), (0, 4, 4, 8)),
    }
)

# The shades, U+2591 to U+2593, as the opacity of the full block they draw.
_SHADES: Mapping[str, str] = types.MappingProxyType({"░": "0.25", "▒": "0.5", "▓": "0.75"})


def has_shape(char: str) -> bool:
    """Return whether *char* is drawn as shapes by :func:`shape`."""
    return 0x2500 <= ord(char) <= 0x259F if len(char) == 1 else False


def number(value: float) -> str:
    """Return *value* as a short SVG number, without a fraction when it is whole."""
    return str(int(value)) if value == int(value) else f"{value:.3f}".rstrip("0")


def _rect(left: float, top: float, width: float, height: float) -> str:
    """Return the path commands of a rectangle."""
    return f"M{number(left)} {number(top)}h{number(width)}v{number(height)}h{number(-width)}z"


def filled(char: str, left: int, top: int, width: int, height: int) -> str | None:
    """Return the path commands of *char* in the cell at *left*, *top* of *width* by *height*, when it is solid.

    The block elements other than the shades, and the straight, dashed and double lines, are solid:
    their commands fill in the text's color, and those of several cells can share one path.
    Lines are filled rectangles, so arms that meet in a cell overlap instead of leaving a seam.
    A light line is an eighth of the cell's width thick, at least 1, and a heavy line twice that.
    Any other character gives ``None``.
    """
    light = max(1, round(width / 8))
    heavy = 2 * light
    if char in _BLOCKS:
        return "".join(
            _rect(
                left + round(width * x1 / 8),
                top + round(height * y1 / 8),
                round(width * x2 / 8) - round(width * x1 / 8),
                round(height * y2 / 8) - round(height * y1 / 8),
            )
            for x1, y1, x2, y2 in _BLOCKS[char]
        )
    if char in _ARMS:
        return _arms(_ARMS[char], left, top, width, height, (0, light, heavy))
    if char in _DASHES:
        horizontal, is_heavy, count = _DASHES[char]
        return _dashes(horizontal, count, left, top, width, height, heavy if is_heavy else light)
    if char in _DOUBLE:
        return _double(_DOUBLE[char], left, top, width, height, light)
    return None


def shape(char: str, left: int, top: int, width: int, height: int, color: str) -> str:
    """Return the SVG element that draws *char* in the cell at *left*, *top* of *width* by *height*, in *color*.

    A shade is the full block with a part of its opacity.
    A rounded corner and a diagonal are stroked as thick as a light line.

    :raises KeyError: *char* is not drawn as shapes, which :func:`has_shape` tells.
    """
    light = max(1, round(width / 8))
    if (commands := filled(char, left, top, width, height)) is not None:
        return f'<path d="{commands}" fill="{color}"/>'
    if char in _SHADES:
        return f'<path d="{_rect(left, top, width, height)}" fill="{color}" fill-opacity="{_SHADES[char]}"/>'
    if char in _ARCS:
        return _arc(_ARCS[char], left, top, width, height, light, color)
    return _diagonal(char, left, top, width, height, light, color)


def _arms(
    weights: tuple[int, int, int, int],
    left: int,
    top: int,
    width: int,
    height: int,
    thickness: tuple[int, int, int],
) -> str:
    """Return the path commands of a line character whose arms have *weights*, each as thick as *thickness* says."""
    up, right, down, left_arm = (thickness[weight] for weight in weights)
    across = max(up, down)  # the vertical stroke the horizontal arms start from
    along = max(right, left_arm)  # the horizontal stroke the vertical arms start from
    middle_x = left + (width - across) // 2 if across else left + width // 2
    middle_y = top + (height - along) // 2 if along else top + height // 2
    commands = []
    if right:
        y = top + (height - right) // 2
        commands.append(_rect(middle_x, y, left + width - middle_x, right))
    if left_arm:
        y = top + (height - left_arm) // 2
        commands.append(_rect(left, y, middle_x + across - left if across else middle_x - left, left_arm))
    if down:
        x = left + (width - down) // 2
        commands.append(_rect(x, middle_y, down, top + height - middle_y))
    if up:
        x = left + (width - up) // 2
        commands.append(_rect(x, top, up, middle_y + along - top if along else middle_y - top))
    return "".join(commands)


def _dashes(horizontal: bool, count: int, left: int, top: int, width: int, height: int, size: int) -> str:
    """Return the path commands of *count* dashes of thickness *size* across the cell, each followed by a gap."""
    length = width if horizontal else height
    step = length / count
    dash = step * 0.6
    if horizontal:
        y = top + (height - size) // 2
        return "".join(_rect(left + index * step, y, dash, size) for index in range(count))
    x = left + (width - size) // 2
    return "".join(_rect(x, top + index * step, size, dash) for index in range(count))


def _double(
    strokes: tuple[tuple[str, str, str, str], ...],
    left: int,
    top: int,
    width: int,
    height: int,
    size: int,
) -> str:
    """Return the path commands of the *strokes* of a double line character, each *size* thick."""
    outer_x = left + (width - 3 * size) // 2
    outer_y = top + (height - 3 * size) // 2
    single_x = left + (width - size) // 2
    single_y = top + (height - size) // 2
    xs = {"L": left, "R": left + width, "1": outer_x, "2": outer_x + 2 * size, "c": single_x}
    ys = {"T": top, "B": top + height, "1": outer_y, "2": outer_y + 2 * size, "c": single_y}
    for places in (xs, ys):
        for name in ("1", "2", "c"):
            places[name + "e"] = places[name] + size

    commands = []
    for direction, line, start, end in strokes:
        if direction == "h":
            commands.append(_rect(xs[start], ys[line], xs[end] - xs[start], size))
        else:
            commands.append(_rect(xs[line], ys[start], size, ys[end] - ys[start]))
    return "".join(commands)


def _arc(
    arms: tuple[bool, bool, bool, bool],
    left: int,
    top: int,
    width: int,
    height: int,
    size: int,
    color: str,
) -> str:
    """Return the SVG element of a rounded corner that joins the two *arms* with a quarter circle."""
    up, right, _down, _left = arms
    # the middle of the strokes the corner joins
    center_x = left + (width - size) // 2 + size / 2
    center_y = top + (height - size) // 2 + size / 2
    radius = min(width, height) / 2
    vertical_end = top if up else top + height
    horizontal_end = left + width if right else left
    vertical_turn = center_y - radius if up else center_y + radius
    horizontal_turn = center_x + radius if right else center_x - radius
    # from the vertical arm to the horizontal one the circle turns clockwise for down-right and up-left
    sweep = int(up != right)
    data = (
        f"M{number(center_x)} {number(vertical_end)}"
        f"V{number(vertical_turn)}"
        f"A{number(radius)} {number(radius)} 0 0 {sweep} {number(horizontal_turn)} {number(center_y)}"
        f"H{number(horizontal_end)}"
    )
    return f'<path d="{data}" fill="none" stroke="{color}" stroke-width="{size}"/>'


def _diagonal(char: str, left: int, top: int, width: int, height: int, size: int, color: str) -> str:
    """Return the SVG element of a diagonal line character, U+2571 to U+2573.

    :raises KeyError: *char* is not one of them.
    """
    rising = f"M{left} {top + height}L{left + width} {top}"
    falling = f"M{left} {top}L{left + width} {top + height}"
    # by code point: the characters themselves look like a slash, a backslash and an X
    data = {0x2571: rising, 0x2572: falling, 0x2573: rising + falling}[ord(char)]
    return f'<path d="{data}" fill="none" stroke="{color}" stroke-width="{size}"/>'
