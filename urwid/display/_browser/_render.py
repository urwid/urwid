# Urwid browser display rendering
#    Copyright (C) 2004-2007  Ian Ward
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

"""Rendering shared by the screens that draw into a browser page.

The page script that reads the row format lives in ``common.js`` next to this module,
and the style sheet of the pages in ``common.css``.
"""

from __future__ import annotations

import pathlib
import typing
import unicodedata

import urwid.canvas
from urwid.display import escape
from urwid.display.common import AttrSpec, BaseScreen, TerminalProperties, _browser_href, _depth, attr_spec_to_css
from urwid.str_util import calc_text_pos, calc_width, move_next_char
from urwid.util import get_encoding

if typing.TYPE_CHECKING:
    from urwid.canvas import Canvas, CursorShape

#: the directory of the shared page script ``common.js`` and style sheet ``common.css``
ASSET_DIR: typing.Final = pathlib.Path(__file__).parent

MAX_COLS = 200
MAX_ROWS = 100

# replace control characters with ?'s
_trans_table = str.maketrans(dict.fromkeys(range(32), "?"))

# the separator between the fields of a span in the wire format: inline CSS, the optional link URL, and the text;
# safe because control characters in the text have already been replaced by _trans_table,
# and a Hyperlink URI is printable ASCII
_STYLE_SEP = "\x01"

#: index into the (basic, mono, high_88, high_256, high_true) tuple stored per palette entry,
#: selected by the ``colors`` value passed to :meth:`BrowserScreen.set_terminal_properties`
_COLOUR_INDEX = {1: 1, 16: 0, 88: 2, 256: 3, 2**24: 4}

_default_foreground = "black"
_default_background = "light gray"

# a row of a canvas with its attributes resolved, plus the cursor column and shape when the cursor is on that row
_RowSignature: typing.TypeAlias = tuple[tuple[AttrSpec, str] | int | str | None, ...]

# the names urwid uses for the keys the page script sends by name, without modifiers
_KEY_NAMES: typing.Final = frozenset(
    {
        "backspace",
        "tab",
        "enter",
        "esc",
        "page up",
        "page down",
        "end",
        "home",
        "left",
        "up",
        "right",
        "down",
        "insert",
        "delete",
        *(f"f{number}" for number in range(1, 13)),
    }
)
# the modifier prefixes of a key name or a mouse event, in the order the page script writes them
_MODIFIERS: typing.Final = ("shift ", "meta ", "ctrl ")


def is_key_name(key: str) -> bool:
    """Return whether `key` is a key name the page script sends.

    The name is any single character or one of the named keys, after the modifier prefixes in the script's order.
    A control character and a lone surrogate are not key names.

    >>> is_key_name("shift meta page up")
    True
    >>> is_key_name("ctrl shift a")
    False
    """
    name = key
    for modifier in _MODIFIERS:
        name = name.removeprefix(modifier)
    # Cc and Cs do not change between Unicode versions
    return name in _KEY_NAMES or (len(name) == 1 and unicodedata.category(name) not in {"Cc", "Cs"})


def code_span(s: str, aspec: AttrSpec, cursor: int = -1, *, shape: CursorShape | None = None) -> str:
    """Return `s` wrapped in an HTML ``<code>`` span styled per `aspec`, with the cursor column highlighted.

    A piece is sent as ``css SEP text``, or as ``css SEP url SEP text`` when *aspec* has a hyperlink
    with a scheme a browser may follow (see :ref:`hyperlinks`).

    The cursor is drawn in *shape*, one of :data:`urwid.canvas.CURSOR_SHAPES`.
    None draws a steady block, the text in the background colour on the foreground colour.
    An underline or a bar is a line in the foreground colour along the bottom or the left edge of the cell.
    A blinking cursor shows the cell as it is without the cursor every other half second.
    """
    fg, bg, extra = attr_spec_to_css(aspec)
    href = _browser_href(aspec.hyperlink) if aspec.hyperlink is not None else None
    link = "" if href is None else f"{href}{_STYLE_SEP}"

    def _piece(fg_: str, bg_: str, text: str, *, cursor_css: str = "") -> str:
        return f"color:{fg_};background-color:{bg_}{extra}{cursor_css}{_STYLE_SEP}{link}{text}\n"

    if cursor >= 0:
        c_off, _ign = calc_text_pos(s, 0, len(s), cursor)
        c2_off = move_next_char(s, c_off, len(s))
        # the page's urwid-cursor-blink animation draws the cell in these colours, without the cursor;
        # it replaces the animation of blinking text, so that one is listed again after it
        blink = (
            f";--urwid-fg:{fg};--urwid-bg:{bg};animation:urwid-cursor-blink 1s step-start infinite"
            f"{',urwid-blink 1s step-start infinite' if aspec.blink else ''}"
            if shape is not None and shape.startswith("blinking ")
            else ""
        )
        match shape:
            case None | "block" | "blinking block":
                cursor_piece = _piece(bg, fg, s[c_off:c2_off], cursor_css=blink)
            case "underline" | "blinking underline":
                cursor_piece = _piece(fg, bg, s[c_off:c2_off], cursor_css=f";box-shadow:inset 0 -2px {fg}{blink}")
            case "bar" | "blinking bar":
                cursor_piece = _piece(fg, bg, s[c_off:c2_off], cursor_css=f";box-shadow:inset 2px 0 {fg}{blink}")
            case _:
                typing.assert_never(shape)

        return _piece(fg, bg, s[:c_off]) + cursor_piece + _piece(fg, bg, s[c2_off:])

    return _piece(fg, bg, s)


class BrowserScreen(BaseScreen):  # pylint: disable=abstract-method  # the subclasses draw
    """Base of the screens that send their rows to a page script in a browser.

    It holds the palette handling and the row format the page script draws.
    A row that the browser already shows is sent as a reference to that row instead of its text.
    """

    def __init__(self) -> None:
        """Initialize an unstarted screen defaulting to true color."""
        super().__init__()
        self.has_color = True
        self.bright_is_bold = False  # ignored: the browser renders bold as requested
        self.has_underline = True  # ignored: the browser renders underline as requested
        self._colors: _depth.ColorCount = 16777216
        self._colour_index = _COLOUR_INDEX[self._colors]
        # the rows the browser shows, by signature, so an unchanged row is sent as a reference
        self.last_screen: dict[_RowSignature, list[int]] = {}
        self.last_screen_width = 0
        # the shape of a cursor whose canvas gives none
        self._cursor_shape: CursorShape | None = None
        self.register_palette_entry(None, _default_foreground, _default_background)

    def set_cursor_shape(self, shape: CursorShape | None) -> None:
        """Set the cursor shape for a cursor whose canvas does not give one, from the next draw on.

        A widget gives its cursor a shape through :attr:`Canvas.cursor_shape`, and that shape wins.
        None draws a steady block.

        :param shape: one of :data:`urwid.canvas.CURSOR_SHAPES`, or None.
        :raises ValueError: *shape* is none of the shapes.
        """
        if shape is not None and shape not in urwid.canvas.CURSOR_SHAPES:
            raise ValueError(f"Unknown cursor shape {shape!r}; expected one of {urwid.canvas.CURSOR_SHAPES}")
        self._cursor_shape = shape

    @property
    def colors(self) -> _depth.ColorCount:
        """The number of colors the page draws named palette entries in.

        Assigning it is :meth:`set_terminal_properties` with *colors*.
        True color is the default, since a browser can render any RGB color directly.

        :raises KeyError: an assigned count is not one of 1, 16, 88, 256 or 2**24.
        """
        return self._colors

    @colors.setter
    def colors(self, colors: int) -> None:
        self.set_terminal_properties(colors=colors)

    @property
    def terminal_properties(self) -> TerminalProperties:
        """The properties ANSI text is written with to look as the page shows it.

        The color count is :attr:`colors`.
        The other fields are what a browser draws: bold apart from bright colors, underline with its styles and color,
        and hyperlinks.
        The object is built at each read and is frozen, so a value read is a record of that moment.
        Pass it to :func:`urwid.display.canvas_to_ansi` to write text as this screen draws it.
        """
        return TerminalProperties(
            colors=self._colors,
            has_underline=True,
            fg_bright_is_bold=False,
            bg_bright_is_blink=False,
            back_color_erase=True,
            underline_styles=True,
            hyperlinks=True,
        )

    def set_terminal_properties(
        self,
        colors: int | None = None,
        bright_is_bold: bool | None = None,
        has_underline: bool | None = None,
    ) -> None:
        """Set the number of colors used to resolve named palette entries.

        :param colors: one of 1, 16, 88, 256 or 2**24 (2**24, true color, is the default,
            since a browser can render any RGB color directly)
        :param bright_is_bold: ignored, kept for API parity with the other display modules
        :param has_underline: ignored, kept for API parity with the other display modules
        :raises KeyError: *colors* is not one of the supported palette sizes.
        """
        if colors is not None:
            self._colour_index = _COLOUR_INDEX[colors]
            # the lookup above raised for any count but the supported ones
            self._colors = typing.cast("_depth.ColorCount", colors)
        if bright_is_bold is not None:
            self.bright_is_bold = bright_is_bold
        if has_underline is not None:
            self.has_underline = has_underline

    def _render_rows(self, size: tuple[int, int], canvas: Canvas) -> list[str]:
        """Return the rows of *canvas* in the page script's row format, and remember them as shown.

        Each row is its spans, one ``code_span`` piece per line, followed by an empty line.
        A row the browser already shows is a single ``<N`` line naming the row to copy.

        :raises ValueError: *canvas* does not have the number of rows given by *size*.
        """
        (cols, rows) = size
        encoding = get_encoding()

        if cols != self.last_screen_width:
            self.last_screen = {}

        if canvas.rows() != rows:
            raise ValueError(rows)

        if canvas.cursor is not None:
            cx, cy = canvas.cursor
        else:
            cx = cy = -1  # no cursor: matches no row
        shape = canvas.cursor_shape or self._cursor_shape

        sendq: list[str] = []
        new_screen: dict[_RowSignature, list[int]] = {}

        y = -1
        for row in canvas.content():
            y += 1
            # resolved and translated, so a row is sent again when a palette change gives it other colors,
            # and a DEC special graphics run does not match plain text with the same bytes
            runs: list[tuple[AttrSpec, str]] = []
            for attr_, charset, run_bytes in row:
                text = run_bytes.decode(encoding, "replace")
                if charset == escape.DEC_TAG:
                    text = text.translate(escape._DEC_SPECIAL_GRAPHICS)  # pylint: disable=protected-access
                # the browser draws any RGB color, so every color is kept as it is
                runs.append((self._drawn_attr(attr_, self._colour_index, 16777216), text))
            l_row = tuple(runs)

            line = []

            sig: _RowSignature = l_row
            if y == cy:
                sig = (*sig, cx, shape)
            new_screen.setdefault(sig, []).append(y)

            if (old_line_numbers := self.last_screen.get(sig, None)) is not None:
                old_line = y if y in old_line_numbers else old_line_numbers[0]
                sendq.append(f"<{old_line:d}\n")
                continue

            col = 0
            for aspec, run in l_row:
                t_run = run.translate(_trans_table)
                if y == cy and col <= cx:
                    run_width = calc_width(t_run, 0, len(t_run))
                    if col + run_width > cx:
                        line.append(code_span(t_run, aspec, cx - col, shape=shape))
                    else:
                        line.append(code_span(t_run, aspec))
                    col += run_width
                else:
                    line.append(code_span(t_run, aspec))

            sendq.append(f"{''.join(line)}\n")
        self.last_screen = new_screen
        self.last_screen_width = cols
        return sendq
