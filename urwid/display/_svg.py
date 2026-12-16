# Urwid SVG output without a screen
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

"""SVG written from canvases, without a screen."""

from __future__ import annotations

import html
import logging
import re
import typing

from urwid import str_util, util
from urwid.display import _svg_shapes, escape
from urwid.display._raw_display_base._attributes import _ATTRSPEC_INDEX_BY_COLORS
from urwid.display.common import _browser_href, _layered
from urwid.display.common._css import _half_way

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Iterator

    from urwid.canvas import Canvas, CursorShape
    from urwid.display.common import AttrSpec, BaseScreen

LOGGER: typing.Final = logging.getLogger(__name__)

#: The fonts text is drawn with: DejaVu Sans Mono, then fonts that have the characters it lacks.
DEFAULT_FONT_FAMILY: typing.Final = (
    "'DejaVu Sans Mono', 'Noto Sans Mono', 'Noto Sans Mono CJK SC', 'Noto Color Emoji', 'Noto Sans Symbols2', monospace"
)

# the C0 controls, DEL and the C1 controls, which a terminal does not draw and XML 1.0 does not allow or discourages,
# and the two noncharacters of the Basic Multilingual Plane that XML 1.0 does not allow
_TRANS_TABLE: typing.Final = str.maketrans(dict.fromkeys((*range(32), *range(0x7F, 0xA0), 0xFFFE, 0xFFFF), "?"))
# the animation of blinking text: SVG paints text with fill, which the color property of the HTML pages' animation
# does not reach, so the text and its lines fade out instead
_BLINK_KEYFRAMES: typing.Final = "@keyframes urwid-blink { 50% { opacity: 0; } }"
_COLOR: typing.Final = re.compile(r"#[0-9a-fA-F]{6}")
# the height of DejaVu Sans Mono's line, and its ascent, in ems; other monospace fonts are close to it
_LINE_EMS: typing.Final = 1.164
_ASCENT_EMS: typing.Final = 0.928


class _Cell(typing.NamedTuple):
    """One grapheme cluster of a row, with the colors and the attributes it is drawn with."""

    text: str
    column: int
    width: int
    foreground: str
    background: str
    aspec: AttrSpec


def canvas_to_svg(
    canvas: Canvas,
    *,
    screen: BaseScreen | None = None,
    colors: typing.Literal[1, 16, 88, 256, 16777216] = 16,
    cell_width: int = 10,
    cell_height: int = 20,
    font_family: str = DEFAULT_FONT_FAMILY,
    foreground: str = "#000000",
    background: str = "#e5e5e5",
) -> str:
    r"""Return *canvas* as an SVG document that draws it as a terminal would, on a grid of cells.

    Each grapheme cluster is placed at its own column,
    and a single character is squeezed or stretched to the width of the cells it takes,
    so a glyph from any font stays in its cells: a wide character takes two.
    A cluster of several code points, such as a letter with a combining mark, is placed and left to the font.
    A missing glyph cannot be found here: the program that draws the SVG needs fonts with every character.
    The box-drawing characters and the block elements, U+2500 to U+259F, are drawn as shapes, so borders join.
    DEC special graphics runs are drawn as the Unicode characters they stand for.
    Controls are replaced with ``?``.

    The attributes of a run are resolved as :func:`canvas_to_html` resolves them.
    The default colors are *foreground* and *background*.
    The cursor of the canvas is drawn in the shape the canvas asks for, steady:
    a block, or the display's default shape, swaps the foreground and background of its cell,
    and a bar or an underline is a line in the color of the cell's text.
    A hyperlink with a scheme a browser may follow becomes a link.

    :param canvas: the canvas to write, as rendered by a widget.
    :param screen: the screen whose palette the attributes of *canvas* name.
    :param colors: which of the specifications of a palette entry is used, by the number of colors it is for.
    :param cell_width: the width of a cell, in SVG user units.
    :param cell_height: the height of a cell, in SVG user units.
    :param font_family: the CSS font family list the text is drawn with.
    :param foreground: the default foreground color, as ``#rrggbb``.
    :param background: the default background color, as ``#rrggbb``.
    :raises ValueError: *colors* is not 1, 16, 88, 256 or 2**24.
        A cell size is not positive.
        A default color is not ``#rrggbb``.

    >>> from urwid import Text
    >>> svg = canvas_to_svg(Text("hi").render((2,)), cell_width=8, cell_height=16, font_family="monospace")
    >>> print(svg)  # doctest: +NORMALIZE_WHITESPACE
    <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16"
     font-family="monospace" font-size="13.333" xml:space="preserve">
    <rect width="16" height="16" fill="#e5e5e5"/>
    <g fill="#000000"><text x="0" y="12.613" textLength="16" lengthAdjust="spacingAndGlyphs">hi</text></g>
    </svg>
    <BLANKLINE>
    """
    if colors not in _ATTRSPEC_INDEX_BY_COLORS:
        raise ValueError(f"Color count must be 1, 16, 88, 256 or 2**24: {colors!r}")
    if cell_width < 1 or cell_height < 1:
        raise ValueError(f"cell sizes must be positive: {cell_width!r} by {cell_height!r}")
    for color in (foreground, background):
        if not _COLOR.fullmatch(color):
            raise ValueError(f"a default color must be #rrggbb: {color!r}")
    index = _ATTRSPEC_INDEX_BY_COLORS[colors]

    def drawn(attr: Hashable) -> AttrSpec:
        """Return the attributes a run with display attribute *attr* is drawn with."""
        if screen is not None:
            return screen._drawn_attr(attr, index, 16777216)  # pylint: disable=protected-access  # same package
        return _layered(attr, lambda _name: None, colors=None, logger=LOGGER)

    font_size = min(cell_width / 0.6, cell_height / 1.2)
    baseline = (cell_height - font_size * _LINE_EMS) / 2 + font_size * _ASCENT_EMS
    cursor = canvas.cursor
    shape = _cursor_kind(canvas.cursor_shape) if cursor is not None else "block"
    # a block is drawn by swapping the colors of the cell, a bar or an underline as a line over it
    line_cursor = cursor if shape != "block" else None
    if line_cursor is not None:
        cursor = None
    cols, rows = canvas.cols(), canvas.rows()
    width, height = cols * cell_width, rows * cell_height

    backgrounds: list[str] = []
    foregrounds: list[str] = []
    blinks = False
    for row_number, row in enumerate(canvas.content()):
        cells = list(_cells(row, row_number, cursor, drawn, foreground, background))
        top = row_number * cell_height
        backgrounds.extend(_background_rects(cells, top, cell_width, cell_height, background))
        for group in _runs(cells):
            aspec = group[0].aspec
            blinks = blinks or aspec.blink
            foregrounds.append(
                _run_elements(group, top, cell_width, cell_height, _svg_shapes.number(top + baseline), aspec)
            )
        # after the text, so no glyph covers the line
        if line_cursor is not None and line_cursor[1] == row_number:
            foregrounds.extend(_line_cursor(cells, line_cursor[0], shape, top, cell_width, cell_height))

    # the attribute is in double quotes, so the quotes of font names stay as they are
    family = html.escape(font_family, quote=False).replace('"', "&quot;")
    style = f"<style>{_BLINK_KEYFRAMES}</style>" if blinks else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"'
        f' font-family="{family}" font-size="{_svg_shapes.number(font_size)}"'
        f' xml:space="preserve">\n'
        f"{style}"
        f'<rect width="{width}" height="{height}" fill="{background}"/>\n'
        f"{''.join(backgrounds)}"
        f"{''.join(foregrounds)}"
        "</svg>\n"
    )


def _hex(red: int | None, green: int | None, blue: int | None, default: str) -> str:
    """Return the ``#rrggbb`` of a color, or *default* for the terminal's default color."""
    if red is None or green is None or blue is None:
        return default
    return f"#{red:02x}{green:02x}{blue:02x}"


def _cells(
    row: list[tuple[typing.Any, typing.Any, bytes]],
    row_number: int,
    cursor: tuple[int, int] | None,
    drawn: Callable[[Hashable], AttrSpec],
    default_foreground: str,
    default_background: str,
) -> Iterator[_Cell]:
    """Yield the grapheme clusters of one row of a canvas, with the colors each is drawn with."""
    encoding = util.get_encoding()
    column = 0
    for attr, charset, run in row:
        text = run.decode(encoding, "replace").translate(_TRANS_TABLE)
        if charset == escape.DEC_TAG:
            text = text.translate(escape._DEC_SPECIAL_GRAPHICS)  # pylint: disable=protected-access
        aspec = drawn(attr)
        fg_r, fg_g, fg_b, bg_r, bg_g, bg_b = aspec.get_rgb_values()
        fg = _hex(fg_r, fg_g, fg_b, default_foreground)
        bg = _hex(bg_r, bg_g, bg_b, default_background)
        if aspec.standout:
            fg, bg = bg, fg
        if aspec.faint:
            # a terminal dims only the text, so the background keeps its color
            fg = _half_way(fg, bg)
        position = 0
        while position < len(text):
            end = str_util.move_next_char(text, position, len(text))
            cluster = text[position:end]
            cluster_width = str_util.calc_width(cluster, 0, len(cluster))
            # the cursor on the second half of a wide character marks the whole character
            if cursor is not None and cursor[1] == row_number and column <= cursor[0] < column + max(1, cluster_width):
                yield _Cell(cluster, column, cluster_width, bg, fg, aspec)
            else:
                yield _Cell(cluster, column, cluster_width, fg, bg, aspec)
            column += cluster_width
            position = end


def _cursor_kind(shape: CursorShape | None) -> typing.Literal["block", "bar", "underline"]:
    """Return how a cursor of *shape* is drawn; the display's default shape, ``None``, is drawn as a block."""
    match shape:
        case None | "block" | "blinking block":
            return "block"
        case "bar" | "blinking bar":
            return "bar"
        case "underline" | "blinking underline":
            return "underline"
        case _:
            typing.assert_never(shape)


def _line_cursor(
    cells: list[_Cell],
    column: int,
    shape: typing.Literal["block", "bar", "underline"],
    top: int,
    cell_width: int,
    cell_height: int,
) -> Iterator[str]:
    """Yield the bar or the underline of the cursor at *column*, in the color of the text of its cell."""
    for cell in cells:
        # a cluster that takes no cell, such as a combining mark that starts a run, does not hold the cursor
        if cell.width and cell.column <= column < cell.column + cell.width:
            left = cell.column * cell_width
            if shape == "bar":
                yield f'<rect x="{left}" y="{top}" width="{max(1, cell_width // 8)}" height="{cell_height}"'
            else:
                size = max(1, cell_height // 8)
                yield f'<rect x="{left}" y="{top + cell_height - size}" width="{cell_width * cell.width}"'
                yield f' height="{size}"'
            yield f' fill="{cell.foreground}"/>\n'
            return


def _background_rects(
    cells: list[_Cell],
    top: int,
    cell_width: int,
    cell_height: int,
    default_background: str,
) -> Iterator[str]:
    """Yield a rectangle for each stretch of cells of one row whose background is not the default one."""
    start = 0
    while start < len(cells):
        color = cells[start].background
        end = start + 1
        while end < len(cells) and cells[end].background == color:
            end += 1
        left = cells[start].column * cell_width
        # a cluster that takes no cell, such as a combining mark that starts a run, has no background of its own
        right = (cells[end - 1].column + cells[end - 1].width) * cell_width
        if color != default_background and right > left:
            yield f'<rect x="{left}" y="{top}" width="{right - left}" height="{cell_height}" fill="{color}"/>\n'
        start = end


def _runs(cells: list[_Cell]) -> Iterator[list[_Cell]]:
    """Yield the stretches of cells of one row that share their foreground and attributes."""
    start = 0
    while start < len(cells):
        end = start + 1
        while (
            end < len(cells)
            and cells[end].aspec == cells[start].aspec
            and cells[end].foreground == cells[start].foreground
        ):
            end += 1
        yield cells[start:end]
        start = end


def _run_elements(
    cells: list[_Cell],
    top: int,
    cell_width: int,
    cell_height: int,
    baseline: str,
    aspec: AttrSpec,
) -> str:
    """Return the SVG elements of the text, shapes and lines of a stretch of cells drawn alike.

    Printable ASCII characters next to each other share one ``<text>``, whose length is fixed to their cells.
    Every other cluster has a ``<text>`` of its own, squeezed into its cells, or shapes.
    """
    color = cells[0].foreground
    elements: list[str] = []
    ascii_cells: list[_Cell] = []
    solid: list[str] = []  # path commands of the solid shapes, which share one path

    def flush() -> None:
        """Write the printable ASCII characters collected so far, without the spaces at their ends."""
        while ascii_cells and ascii_cells[0].text == " ":
            ascii_cells.pop(0)
        while ascii_cells and ascii_cells[-1].text == " ":
            ascii_cells.pop()
        if ascii_cells:
            text = "".join(cell.text for cell in ascii_cells)
            elements.append(_text(text, ascii_cells[0].column * cell_width, baseline, len(text) * cell_width))
        ascii_cells.clear()

    for cell in cells:
        if len(cell.text) == 1 and " " <= cell.text <= "~":
            ascii_cells.append(cell)
            continue
        flush()
        left = cell.column * cell_width
        if (commands := _svg_shapes.filled(cell.text, left, top, cell_width, cell_height)) is not None:
            solid.append(commands)
        elif _svg_shapes.has_shape(cell.text):
            elements.append(_svg_shapes.shape(cell.text, left, top, cell_width, cell_height, color))
        elif len(cell.text) == 1 and cell.width:
            elements.append(_text(cell.text, left, baseline, cell.width * cell_width))
        else:
            # a length would be shared out between the code points of a cluster and pull a combining mark or the
            # parts of an emoji sequence apart, so such a cluster is placed at its column and shaped by the font
            elements.append(f'<text x="{left}" y="{baseline}">{html.escape(cell.text, quote=False)}</text>')
    flush()
    if solid:
        elements.append(f'<path d="{"".join(solid)}"/>')

    left = cells[0].column * cell_width
    right = (cells[-1].column + cells[-1].width) * cell_width
    if right > left:
        elements.extend(_lines(aspec, color, cells[0].background, left, right - left, top, cell_height))
    if not elements:
        return ""

    attributes = f' fill="{color}"'
    if aspec.bold:
        attributes += ' font-weight="bold"'
    if aspec.italics:
        attributes += ' font-style="italic"'
    if aspec.blink:
        attributes += ' style="animation:urwid-blink 1s step-start infinite"'
    group = f"<g{attributes}>{''.join(elements)}</g>\n"
    if aspec.hyperlink is not None and (href := _browser_href(aspec.hyperlink)) is not None:
        return f'<a href="{html.escape(href, quote=True)}">{group}</a>'
    return group


def _text(text: str, left: int, baseline: str, length: int) -> str:
    """Return a ``<text>`` element that draws *text* from *left*, squeezed or stretched to *length*."""
    return (
        f'<text x="{left}" y="{baseline}" textLength="{length}" lengthAdjust="spacingAndGlyphs">'
        f"{html.escape(text, quote=False)}</text>"
    )


def _lines(
    aspec: AttrSpec,
    color: str,
    background: str,
    left: int,
    width: int,
    top: int,
    cell_height: int,
) -> Iterator[str]:
    """Yield the underline, overline and strikethrough of a stretch of cells, as a terminal draws them.

    They cover every cell of the stretch, spaces included.
    """
    size = max(1, round(cell_height / 16))
    if aspec.overline:
        yield f'<rect x="{left}" y="{top}" width="{width}" height="{size}"/>'
    if aspec.strikethrough:
        yield f'<rect x="{left}" y="{top + (cell_height - size) // 2}" width="{width}" height="{size}"/>'
    if not aspec.underline:
        return
    line_color = color
    if (rgb := aspec.underline_rgb_values()) is not None:
        line_color = _hex(*rgb, color)
        if aspec.faint:
            line_color = _half_way(line_color, background)
    fill = "" if line_color == color else f' fill="{line_color}"'
    y = top + cell_height - 2 * size
    style = aspec.underline_style
    if style == "double":
        yield f'<rect x="{left}" y="{y - 2 * size}" width="{width}" height="{size}"{fill}/>'
        yield f'<rect x="{left}" y="{y}" width="{width}" height="{size}"{fill}/>'
    elif style in {"dotted", "dashed"}:
        dash = f"{size} {size}" if style == "dotted" else f"{3 * size} {2 * size}"
        middle = _svg_shapes.number(y + size / 2)
        yield (
            f'<path d="M{left} {middle}h{width}" stroke="{line_color}" stroke-width="{size}"'
            f' stroke-dasharray="{dash}"/>'
        )
    elif style == "curly":
        # whole waves of about 8 line widths each, fitted to the run's width
        count = max(1, round(width / (8 * size)))
        half = _svg_shapes.number(width / count / 2)
        height = _svg_shapes.number(2 * size)
        steps = f"q{_svg_shapes.number(width / count / 4)} -{height} {half} 0t{half} 0" * count
        yield (
            f'<path d="M{left} {_svg_shapes.number(y + size / 2)}{steps}" fill="none" stroke="{line_color}"'
            f' stroke-width="{size}"/>'
        )
    else:
        yield f'<rect x="{left}" y="{y}" width="{width}" height="{size}"{fill}/>'
