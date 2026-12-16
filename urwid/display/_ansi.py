# Urwid ANSI text output without a terminal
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

"""ANSI text written from display attributes, markup and canvases, without a terminal.

These are the writing counterpart of :mod:`urwid.ansi_parser`: what they write, it reads back.
"""

from __future__ import annotations

import dataclasses
import logging
import typing

from urwid import util
from urwid.display import _sgr, escape
from urwid.display._raw_display_base import detect_terminal_properties
from urwid.display._raw_display_base._attributes import _ATTRSPEC_INDEX_BY_COLORS
from urwid.display.common import (
    UNPRINTABLE_C1_TRANS_TABLE,
    UNPRINTABLE_TRANS_TABLE,
    AttrSpec,
    TerminalProperties,
    _depth,
    _layered,
)

if typing.TYPE_CHECKING:
    from collections.abc import Hashable, Iterable, Mapping

    from urwid.canvas import Canvas
    from urwid.display.common import BaseScreen, Hyperlink

LOGGER: typing.Final = logging.getLogger(__name__)

#: what a run of the default attributes is written with: a plain reset
_RESET: typing.Final = f"{escape.CSI}0m"
#: the hyperlink state after text that may have opened, closed or replaced a link
_UNKNOWN_LINK: typing.Final = object()


def _rendition(aspec: AttrSpec, properties: TerminalProperties) -> str:
    """Return the SGR sequence of *aspec*, in the colors it declares, on a terminal with *properties*."""
    return _sgr.sequence(
        aspec,
        fg_bright_flag=properties.fg_bright_is_bold,
        bg_bright_flag=properties.bg_bright_is_blink,
        underline=_sgr.underline_parameters(aspec, styles=properties.underline_styles),
        fbterm=properties.fbterm_colors,
    )


def attr_spec_to_sgr(aspec: AttrSpec, *, properties: TerminalProperties | None = None) -> str:
    r"""Return the escape sequence that draws text with *aspec* on a terminal with *properties*.

    The sequence starts with a reset, so it does not depend on what was written before it.
    The colors are first converted to the number of colors *properties* gives.
    With :attr:`~urwid.display.TerminalProperties.fbterm_colors`, a color is written as fbterm's own sequence,
    in at most 256 colors.
    The hyperlink of *aspec* is not part of the sequence.

    :param aspec: the attributes to write.
    :param properties: the terminal to write for; :func:`~urwid.display.raw.detect_terminal_properties` by default.

    >>> from urwid import AttrSpec
    >>> from urwid.display import TerminalProperties
    >>> xterm = TerminalProperties(
    ...     colors=256, has_underline=True, fg_bright_is_bold=False, bg_bright_is_blink=False, back_color_erase=True
    ... )
    >>> attr_spec_to_sgr(AttrSpec("brown,bold", "dark green"), properties=xterm)
    '\x1b[0;33;1;42m'
    >>> attr_spec_to_sgr(AttrSpec("#ff8000", "default", 2**24), properties=xterm)
    '\x1b[0;38;5;208;49m'
    """
    if properties is None:
        properties = detect_terminal_properties()
    return _rendition(
        _depth.convert(aspec, _sgr.drawn_colors(properties.colors, fbterm=properties.fbterm_colors)),
        properties,
    )


def _write_runs(runs: Iterable[tuple[AttrSpec | None, str]], properties: TerminalProperties) -> str:
    """Return *runs* as text with the escape sequences that draw each one with its attributes.

    A sequence is written only where the attributes change, and the text ends with the default attributes.

    :param runs: ``(attributes, text)`` pairs, already in the colors *properties* gives.
        ``None`` attributes mean the text may carry sequences of its own, so the next run writes its attributes again.
    :param properties: the terminal to write for.
    """
    plain = _rendition(AttrSpec("default", "default"), properties)
    output: list[str] = []
    # the sequence the terminal is left in; None after text that may have changed it
    rendition: str | None = plain
    # the hyperlink open in the output, if any
    link: Hyperlink | object | None = None
    for spec, text in runs:
        if spec is None:
            output.append(text)
            rendition = None
            if properties.hyperlinks:
                link = _UNKNOWN_LINK
            continue
        wanted = _rendition(spec, properties)
        if wanted != rendition:
            output.append(_RESET if wanted == plain else wanted)
            rendition = wanted
        wanted_link = spec.hyperlink if properties.hyperlinks and spec.hyperlink and spec.hyperlink.uri else None
        if wanted_link != link:
            if link is not None:
                output.append(escape.HYPERLINK_CLOSE)
            if wanted_link is not None:
                output.append(escape.hyperlink_open(wanted_link))
            link = wanted_link
        output.append(text)
    if link is not None:
        output.append(escape.HYPERLINK_CLOSE)
    if rendition != plain:
        output.append(_RESET)
    return "".join(output)


def markup_to_ansi(
    markup: str | bytes | tuple[Hashable, typing.Any] | list[typing.Any],
    *,
    palette: Mapping[Hashable, AttrSpec] | None = None,
    properties: TerminalProperties | None = None,
    screen: BaseScreen | None = None,
) -> str:
    r"""Return text *markup* as ANSI text, with the escape sequences that draw its attributes.

    Each display attribute of the markup is resolved as a screen resolves a canvas run:

    - a name is looked up in *palette*, or in the palette of *screen*,
      and a name neither defines is drawn with the default colors;
    - an :class:`AttrSpec` is used as it is;
    - the layers of a :class:`~urwid.LayeredAttr` are placed over each other with :meth:`AttrSpec.layered_over`.

    A sequence is written only where the attributes change, and the text ends with the default attributes.
    The text itself, control characters and line ends included, is written unchanged.
    With :attr:`TerminalProperties.hyperlinks`, the text of an attribute with a hyperlink is written as an OSC 8 link.

    :param markup: text markup, as :class:`~urwid.Text` takes it; bytes are in the target encoding.
    :param palette: the attributes of each name in *markup*; ``None`` names the default attributes.
    :param properties: the terminal to write for; :func:`~urwid.display.raw.detect_terminal_properties` by default.
    :param screen: the screen whose palette the names in *markup* are looked up in, and whose own resolution of
        layers is used, as :func:`canvas_to_ansi` does; not together with *palette*.
    :raises TagMarkupException: *markup* is not valid text markup.
    :raises TypeError: both *palette* and *screen* are given.

    >>> from urwid import AttrSpec
    >>> from urwid.display import TerminalProperties
    >>> xterm = TerminalProperties(
    ...     colors=16, has_underline=True, fg_bright_is_bold=False, bg_bright_is_blink=False, back_color_erase=True
    ... )
    >>> markup_to_ansi(
    ...     ["ok: ", ("error", "failed")], palette={"error": AttrSpec("dark red", "default")}, properties=xterm
    ... )
    'ok: \x1b[0;31;49mfailed\x1b[0m'
    """
    if palette is not None and screen is not None:
        raise TypeError("markup_to_ansi() takes a palette or a screen, not both")
    if properties is None:
        properties = detect_terminal_properties()
    entries: Mapping[Hashable, AttrSpec] = palette or {}
    draws = _sgr.drawn_colors(properties.colors, fbterm=properties.fbterm_colors)
    index = _ATTRSPEC_INDEX_BY_COLORS[draws]
    text, attributes = util.decompose_tagmarkup(markup)
    encoding = util.get_encoding()

    def drawn(attr: Hashable) -> AttrSpec:
        """Return the attributes a run with display attribute *attr* is drawn with."""
        if screen is not None:
            return screen._drawn_attr(attr, index, draws)  # pylint: disable=protected-access  # same package
        return _depth.convert(_layered(attr, entries.get, colors=None, logger=LOGGER), draws)

    return _write_runs(
        (
            (drawn(attr), run.decode(encoding, "replace") if isinstance(run, bytes) else run)
            for attr, run in util.rle_segments(text, attributes)
        ),
        properties,
    )


def canvas_to_ansi(
    canvas: Canvas,
    *,
    screen: BaseScreen | None = None,
    properties: TerminalProperties | None = None,
    colors: typing.Literal[1, 16, 88, 256, 16777216] | None = None,
) -> str:
    r"""Return the rows of *canvas* as lines of ANSI text, each ending with a line feed.

    The text is what a terminal shows after printing it from the current position, as ``cat`` of a colored file does:
    there is no cursor movement and no alternate character set, and each line ends with the default attributes.
    The attributes of each run are the ones *screen* draws it with: its palette, and its own resolution of layers.
    Without a screen, an :class:`AttrSpec` run is drawn as it is, and a palette name with the default colors.
    DEC special graphics runs are written as the Unicode characters they draw.
    Control characters are replaced with ``?``, as the raw display replaces them, except in a run whose bytes the
    canvas marks to be written unchanged.

    :param canvas: the canvas to write, as rendered by a widget.
    :param screen: the screen whose palette the attributes of *canvas* name.
    :param properties: the terminal to write for; :func:`~urwid.display.raw.detect_terminal_properties` by default.
    :param colors: the number of colors to write in, replacing the one *properties* gives.
    :raises ValueError: *colors* is not 1, 16, 88, 256 or 2**24.

    >>> from urwid import Text
    >>> from urwid.display import TerminalProperties
    >>> xterm = TerminalProperties(
    ...     colors=256, has_underline=True, fg_bright_is_bold=False, bg_bright_is_blink=False, back_color_erase=True
    ... )
    >>> canvas_to_ansi(Text("one\ntwo").render((5,)), properties=xterm)
    'one  \ntwo  \n'
    """
    if properties is None:
        properties = detect_terminal_properties()
    if colors is not None:
        if colors not in _ATTRSPEC_INDEX_BY_COLORS:
            raise ValueError(f"Color count must be 1, 16, 88, 256 or 2**24: {colors!r}")
        properties = dataclasses.replace(properties, colors=colors)
    draws = _sgr.drawn_colors(properties.colors, fbterm=properties.fbterm_colors)
    index = _ATTRSPEC_INDEX_BY_COLORS[draws]
    encoding = util.get_encoding()

    def drawn(attr: Hashable) -> AttrSpec:
        """Return the attributes a run with display attribute *attr* is drawn with."""
        if screen is not None:
            return screen._drawn_attr(attr, index, draws)  # pylint: disable=protected-access  # same package
        return _depth.convert(_layered(attr, lambda _name: None, colors=None, logger=LOGGER), draws)

    def row_runs(
        row: Iterable[tuple[Hashable, typing.Literal["0", "U"] | None, bytes]],
    ) -> Iterable[tuple[AttrSpec | None, str]]:
        """Yield the runs of one canvas row as ``(attributes, text)`` pairs for :func:`_write_runs`."""
        for attr, charset, run in row:
            if charset == "U":
                # the bytes may carry sequences of their own, which leave the attributes unknown
                yield drawn(attr), ""
                yield None, run.decode(encoding, "replace")
                continue
            text = run.translate(UNPRINTABLE_TRANS_TABLE).decode(encoding, "replace")
            if not text.isascii():
                text = text.translate(UNPRINTABLE_C1_TRANS_TABLE)
            if charset == escape.DEC_TAG:
                text = text.translate(escape._DEC_SPECIAL_GRAPHICS)  # pylint: disable=protected-access
            yield drawn(attr), text

    return "".join(f"{_write_runs(row_runs(row), properties)}\n" for row in canvas.content())
