# Urwid HTML output without a screen
#    Copyright (C) 2004-2007  Ian Ward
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

"""HTML written from canvases, without a screen."""

from __future__ import annotations

import functools
import html
import logging
import pathlib
import typing

from urwid import str_util, util
from urwid.display import escape
from urwid.display._raw_display_base._attributes import _ATTRSPEC_INDEX_BY_COLORS
from urwid.display.common import AttrSpec, _browser_href, _layered, attr_spec_to_css

if typing.TYPE_CHECKING:
    from collections.abc import Hashable

    from urwid.canvas import Canvas
    from urwid.display.common import BaseScreen

LOGGER: typing.Final = logging.getLogger(__name__)

# replace control characters with ?'s
_TRANS_TABLE: typing.Final = str.maketrans(dict.fromkeys(range(32), "?"))


@functools.lru_cache(maxsize=1)
def _blink_keyframes() -> str:
    """Return the animation a blinking span names.

    It is read from the web display's style sheet, so both pages blink alike.
    """
    return next(
        line
        for line in pathlib.Path(__file__).with_name("_web.css").read_text("utf-8").splitlines()
        if line.startswith("@keyframes urwid-blink ")
    )


def html_span(s: str, aspec: AttrSpec, cursor: int = -1) -> str:
    """Wrap *s* in an HTML ``<span>`` styled from *aspec*, splitting it around *cursor* when given a valid index.

    Each non-empty piece is also wrapped in an ``<a>`` element when *aspec* has a hyperlink
    with a scheme a browser may follow (see :ref:`hyperlinks`).
    """
    html_fg, html_bg, extra = attr_spec_to_css(aspec)
    href = _browser_href(aspec.hyperlink) if aspec.hyperlink is not None else None

    def _span(fg: str, bg: str, string: str) -> str:
        if not s:
            return ""
        span = f'<span style="color:{fg};background:{bg}{extra}">{html.escape(string)}</span>'
        if href is None or not string:
            return span
        return f'<a href="{html.escape(href, quote=True)}">{span}</a>'

    if cursor >= 0:
        c_off, _ign = str_util.calc_text_pos(s, 0, len(s), cursor)
        c2_off = str_util.move_next_char(s, c_off, len(s))
        return (
            _span(html_fg, html_bg, s[:c_off])
            + _span(html_bg, html_fg, s[c_off:c2_off])
            + _span(html_fg, html_bg, s[c2_off:])
        )

    return _span(html_fg, html_bg, s)


def canvas_to_html(
    canvas: Canvas,
    *,
    screen: BaseScreen | None = None,
    colors: typing.Literal[1, 16, 88, 256, 16777216] = 16,
) -> str:
    r"""Return the rows of *canvas* as an HTML ``<pre>`` element, with the attributes of each run as inline CSS.

    The attributes of each run are the ones *screen* resolves it to: its palette, and its own resolution of layers.
    Without a screen, an :class:`AttrSpec` run is drawn as it is, and a palette name with the default colors.
    Every color is written exactly, since a browser draws any RGB color.
    The cursor of the canvas is drawn with the foreground and background swapped.
    When text blinks, the element is preceded by the ``<style>`` element that defines its animation.
    DEC special graphics runs are written as the Unicode characters they draw.
    The C0 control characters, 0x00 to 0x1F, are replaced with ``?``.

    :param canvas: the canvas to write, as rendered by a widget.
    :param screen: the screen whose palette the attributes of *canvas* name.
    :param colors: which of the specifications of a palette entry is used, by the number of colors it is for.
    :raises ValueError: *colors* is not 1, 16, 88, 256 or 2**24.

    >>> from urwid import AttrSpec, Text
    >>> canvas_to_html(Text((AttrSpec("dark red", "black"), "hi")).render((2,)))
    '<pre><span style="color:#cd0000;background:#000000">hi</span>\n</pre>'
    """
    if colors not in _ATTRSPEC_INDEX_BY_COLORS:
        raise ValueError(f"Color count must be 1, 16, 88, 256 or 2**24: {colors!r}")
    index = _ATTRSPEC_INDEX_BY_COLORS[colors]
    encoding = util.get_encoding()

    def drawn(attr: Hashable) -> AttrSpec:
        """Return the attributes a run with display attribute *attr* is drawn with."""
        if screen is not None:
            return screen._drawn_attr(attr, index, 16777216)  # pylint: disable=protected-access  # same package
        return _layered(attr, lambda _name: None, colors=None, logger=LOGGER)

    if canvas.cursor is not None:
        cx, cy = canvas.cursor
    else:
        cx = cy = -1  # no cursor: matches no row

    lines: list[str] = []
    blinks = False
    for y, row in enumerate(canvas.content()):
        col = 0
        for attr, charset, run in row:
            text = run.decode(encoding, "replace").translate(_TRANS_TABLE)
            if charset == escape.DEC_TAG:
                text = text.translate(escape._DEC_SPECIAL_GRAPHICS)  # pylint: disable=protected-access
            aspec = drawn(attr)
            blinks = blinks or aspec.blink
            if y == cy and col <= cx:
                run_width = str_util.calc_width(text, 0, len(text))
                lines.append(html_span(text, aspec, cx - col) if col + run_width > cx else html_span(text, aspec))
                col += run_width
            else:
                lines.append(html_span(text, aspec))
        lines.append("\n")

    style = f"<style>{_blink_keyframes()}</style>" if blinks else ""
    return f"{style}<pre>{''.join(lines)}</pre>"
