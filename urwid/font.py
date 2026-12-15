# Urwid BigText fonts
#    Copyright (C) 2004-2006  Ian Ward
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


"""Fonts for the BigText widget, and the registry they are looked up in."""

from __future__ import annotations

import typing
import warnings
from pprint import pformat

import wcwidth

from urwid.canvas import CanvasError, TextCanvas
from urwid.display.escape import SAFE_ASCII_DEC_SPECIAL_RE
from urwid.util import apply_target_encoding, get_ascii_fallbacks, get_encoding, get_encoding_mode

if typing.TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence


def separate_glyphs(gdata: str, height: int) -> tuple[dict[str, tuple[int, list[str]]], bool]:
    """Return (dictionary of glyphs, utf8 required).

    :raises ValueError: *gdata* contains tabs, does not have *height* plus one lines per glyph, or has a glyph whose
        columns do not line up.
    """
    gl: list[str] = gdata.split("\n")[1:-1]

    if any("\t" in elem for elem in gl):
        raise ValueError(f"Incorrect glyphs data:\n{gdata!r}")

    if len(gl) != height + 1:
        raise ValueError(f"Incorrect glyphs height (expected: {height}):\n{gdata}")

    key_line: str = gl[0]

    character: str | None = None  # current character
    key_index = 0  # index into character key line
    end_col = 0  # column position at end of glyph
    start_col = 0  # column position at start of glyph
    jl: list[int] = [0] * height  # indexes into lines of gdata (gl)
    result: dict[str, tuple[int, list[str]]] = {}
    utf8_required = False
    while True:
        if character is None:
            if key_index >= len(key_line):
                break
            character = key_line[key_index]

        if key_index < len(key_line) and key_line[key_index] == character:
            end_col += wcwidth.width(character, control_codes="ignore")
            key_index += 1
            continue

        out: list[str] = []
        y = 0
        fill = 0

        for k, line in enumerate(gl[1:]):
            j: int = jl[k]
            y = 0
            fill = 0
            while y < end_col - start_col:
                if j >= len(line):
                    fill = end_col - start_col - y
                    break
                y += wcwidth.width(line[j], control_codes="ignore")
                j += 1
            if y + fill != end_col - start_col:
                raise ValueError(repr((y, fill, end_col)))

            segment = line[jl[k] : j]
            if not SAFE_ASCII_DEC_SPECIAL_RE.match(segment):
                utf8_required = True

            out.append(segment + " " * fill)
            jl[k] = j

        start_col = end_col
        result[character] = (y + fill, out)
        character = None
    return result, utf8_required


class FontRegistryWarning(UserWarning):
    """FontRegistry warning."""


class FontRegistry(type):
    """Font registry.

    Store all registered fonts, register during class creation if possible.
    """

    __slots__ = ()

    __registered: typing.ClassVar[dict[str, FontRegistry]] = {}

    def __iter__(cls) -> Iterator[str]:
        """Iterate over registered font names."""
        return iter(cls.__registered)

    def __getitem__(cls, item: str) -> FontRegistry | None:
        """Get font by name if registered."""
        return cls.__registered.get(item)

    def __class_getitem__(mcs, item: str) -> FontRegistry | None:
        r"""Get font by name if registered.

        This method is needed to get access to font from registry class.
        >>> from urwid.util import set_temporary_encoding
        >>> repr(FontRegistry["a"])
        'None'
        >>> font = FontRegistry["Thin 3x3"]()
        >>> font.height
        3
        >>> with set_temporary_encoding("utf-8"):
        ...     canvas: TextCanvas = font.render("+")
        >>> b"\n".join(canvas.text).decode("utf-8")
        '  \n ┼\n  '
        """
        return mcs.__registered.get(item)

    @property
    def registered(cls) -> Sequence[str]:
        """Registered font names in alphabetical order."""
        return tuple(sorted(cls.__registered))

    @classmethod
    def as_list(mcs) -> list[tuple[str, FontRegistry]]:
        """List of (font name, font class) tuples."""
        return list(mcs.__registered.items())

    def __new__(
        mcs: type[FontRegistry],
        name: str,
        bases: tuple[type, ...],
        namespace: dict[str, typing.Any],
        **kwds: typing.Any,
    ) -> FontRegistry:
        """Create the new font class and register it under its ``name``, if any.

        :warns FontRegistryWarning: another font class is already registered under the same name.
        """
        font_name: str = namespace.setdefault("name", kwds.get("font_name", ""))
        font_class = super().__new__(mcs, name, bases, namespace)
        if font_name:
            if font_name not in mcs.__registered:
                mcs.__registered[font_name] = font_class
            if mcs.__registered[font_name] != font_class:
                warnings.warn(
                    f"{font_name!r} is already registered, please override explicit if required or change name",
                    FontRegistryWarning,
                    stacklevel=2,
                )
        return font_class

    def register(cls, font_name: str) -> None:
        """Register font explicit.

        :param font_name: Font name to use in registration.
        :raises ValueError: *font_name* is empty.
        """
        if not font_name:
            raise ValueError('"font_name" is not set.')
        cls.__registered[font_name] = cls


get_all_fonts = FontRegistry.as_list


class Font(metaclass=FontRegistry):
    """Font base class."""

    __slots__ = ("_canvas_encoding", "canvas", "char", "utf8_required")

    height: int  # pylint: disable=declare-non-slot
    data: Sequence[str]  # pylint: disable=declare-non-slot
    name: str  # pylint: disable=declare-non-slot

    def __init__(self) -> None:
        """
        Decode the glyph data of this font class.

        :raises ValueError: the font class sets no height or no glyph data.
        """
        if not self.height:
            raise ValueError(f'"height" is invalid: {self.height!r}')
        if not self.data:
            raise ValueError(f'"data" is empty: {self.data!r}')

        self.char: dict[str, tuple[int, list[str]]] = {}
        self.canvas: dict[str, TextCanvas] = {}
        # the encoding, its mode and the ASCII fallbacks the glyphs in `canvas` were drawn with
        self._canvas_encoding: tuple[str, str, Mapping[str, str]] | None = None
        self.utf8_required = False
        if isinstance(self.data, str):
            self.add_glyphs(self.data)

        else:
            for gdata in self.data:
                self.add_glyphs(gdata)

    def __getstate__(self) -> tuple[dict[str, typing.Any] | None, dict[str, typing.Any]]:
        """Return the state to pickle or copy.

        The glyphs drawn are left out and drawn again, as the encoding they were drawn with is not kept.
        """
        # object.__getstate__() of a class with slots: the instance dict, or None when it is empty, and the slots
        dict_state, slots = typing.cast(
            "tuple[dict[str, typing.Any] | None, dict[str, typing.Any]]",
            super().__getstate__(),
        )
        return dict_state, {name: value for name, value in slots.items() if name not in {"_canvas_encoding", "canvas"}}

    def __setstate__(
        self,
        state: dict[str, typing.Any] | tuple[dict[str, typing.Any] | None, dict[str, typing.Any]],
    ) -> None:
        """Restore a font from :meth:`__getstate__`, or from the state an earlier release pickled.

        A release before slots pickled the instance dict alone; a later one the instance dict and the slots.
        """
        dict_state, slots = state if isinstance(state, tuple) else (state, {})
        for name, value in {**(dict_state or {}), **slots}.items():
            setattr(self, name, value)
        self.canvas = {}
        self._canvas_encoding = None

    def __repr__(self) -> str:
        """Return the class name as a no-argument constructor call."""
        return f"{self.__class__.__name__}()"

    def __str__(self) -> str:
        """Font description."""
        return f"{self.__class__.__name__}():\n  {self.height!r}\n  {pformat(self.data, indent=4)}"

    def add_glyphs(self, gdata: str) -> None:
        """Parse *gdata* into glyphs and add them to this font's character set."""
        d, utf8_required = separate_glyphs(gdata, self.height)
        self.char.update(d)
        self.utf8_required |= utf8_required

    def characters(self) -> str:
        """Return the characters this font has glyphs for, in sorted order."""
        return "".join(sorted(self.char))

    def char_width(self, character: str) -> int:
        """Return the glyph width of *character*, or 0 if this font has no glyph for it."""
        if character in self.char:
            return self.char[character][0]
        return 0

    def char_data(self, character: str) -> list[str]:
        """Return the raw glyph data rows for *character*."""
        return self.char[character][1]

    def render(self, character: str) -> TextCanvas:
        """
        Return a canvas with *character* drawn in this font.

        A glyph is drawn again after :func:`urwid.set_encoding` or :func:`urwid.set_ascii_fallbacks` changed the output.

        :raises CanvasError: the glyph data for *character* cannot be rendered.
        """
        encoding = (get_encoding(), get_encoding_mode(), get_ascii_fallbacks())
        if encoding != self._canvas_encoding:
            self.canvas = {}
            self._canvas_encoding = encoding
        # the dict checked above, also when another thread replaces it meanwhile
        canvas = self.canvas
        if character in canvas:
            return canvas[character]
        width, line = self.char[character]
        byte_lines = []
        character_set_lines = []
        for d in line:
            t, cs = apply_target_encoding(d)
            byte_lines.append(t)
            character_set_lines.append(cs)

        try:
            canv = TextCanvas(byte_lines, None, character_set_lines, maxcol=width, check_width=False)
        except CanvasError as exc:
            raise CanvasError(f"Failed render of {character!r} from line {line!r}:\n{self}\n:{exc}").with_traceback(
                exc.__traceback__
            ) from exc

        canvas[character] = canv
        return canv


# safe_palette = u"┘┐┌└┼─├┤┴┬│"
# more_palette = u"═║╒╓╔╕╖╗╘╙╚╛╜╝╞╟╠╡╢╣╤╥╦╧╨╩╪╫╬○"
# block_palette = u"▄#█#▀#▌#▐#▖#▗#▘#▙#▚#▛#▜#▝#▞#▟"


class Thin3x3Font(Font):
    """3x3 glyph font drawn with thin box-drawing lines, registered as ``"Thin 3x3"``."""

    name = "Thin 3x3"
    height = 3
    data = (
        """
000111222333444555666777888999  !
┌─┐ ┐ ┌─┐┌─┐  ┐┌─ ┌─ ┌─┐┌─┐┌─┐  │
│ │ │ ┌─┘ ─┤└─┼└─┐├─┐  ┼├─┤└─┤  │
└─┘ ┴ └─ └─┘  ┴ ─┘└─┘  ┴└─┘ ─┘  .
""",
        """
AAABBBCCCDDDEEEFFF
┌─┐┬─┐┌─ ┬─┐┌─ ┌─
├─┤├─┤│  │ │├─ ├─
┴ ┴┴─┘└─ ┴─┘└─ ┴
""",
        r"""
((())){{{|||}}}~~~
 ╭  ╮  ┌  │  ┐
 │  │ ─┤  │  ├─/\/
 ╰  ╯  └  │  ┘
""",
        r"""
"###$$$%%%'*++,--.///:;==???[[\\\]]^__`
" ┼┼┌┼┐O /'         /.. _┌─┐┌ \   ┐^  `
  ┼┼└┼┐ /  * ┼  ─  / ., _ ┌┘│  \  │
    └┼┘/ O    ,  ./       . └   \ ┘ ──
""",
        r"""
−−−×××
   \ /
─── X
   / \
""",  # noqa: RUF001
    )


class Thin4x3Font(Font):
    """4x3 glyph font drawn with thin box-drawing lines, registered as ``"Thin 4x3"``."""

    name = "Thin 4x3"
    height = 3
    data = (
        *Thin3x3Font.data,
        """
0000111122223333444455556666777788889999  ####$$$$
┌──┐  ┐ ┌──┐┌──┐   ┐┌── ┌── ┌──┐┌──┐┌──┐   ┼─┼┌┼┼┐
│  │  │ ┌──┘  ─┤└──┼└──┐├──┐   ┼├──┤└──┤   ┼─┼└┼┼┐
└──┘  ┴ └── └──┘   ┴ ──┘└──┘   ┴└──┘ ──┘      └┼┼┘
""",
        r"""
AAAABBBBCCCCDDDDEEEEFFFFGGGGHHHHIJJJJKKKKLLLLMMMMNNNNOOOOPPPPQQQQRRRRSSSSTTTUUUUVVVVWWWWXXXXYYYYZZZZ
┌──┐┬──┐┌──┐┬──┐┌───┌───┌── ┬  ┬┬   ┐┬ ┌─┬   ┌┐┌┐┬  ┬╭──╮┌──┐┌──┐┌──┐┌──┐───┬  ┬┬  ┬┬  ┬\  /\  /────
├──┤├──┤│   │  │├── ├── │ ─┐├──┤│   │├─┘ │   │└┘││\ ││  │├──┘│  │├──┘└──┐ │ │  │ \/ │┌┐│ \/  \/  /
┴  ┴┴──┘└──┘┴──┘└───┴   └──┘┴  ┴┴└──┘┴ └─└───┴  ┴┴  ┴╰──╯┴   └─\┘┴ └─└──┘ ┴ └──┘  ┴ └┘└┘ /\   ┴ ────
""",
        r"""
&&&&(())<<<>>@@@@{{||}}~~~~
┌┐  ╭ ╮      ┌─┐ ┌ │ ┐
┼┼┘ │ │  / \ │└┤ ┤ │ ├ /\/
└┘└ ╰ ╯  \ / └── └ │ ┘
""",
    )


class Thin5x4Font(Font):
    """5x4 glyph font drawn with thin box-drawing lines, registered as ``"Thin 5x4"``."""

    name = "Thin 5x4"
    height = 4
    data = (
        """
  000001112222233333444445555566666777778888899999
  ┌──┐  ┐ ┌──┐ ┌──┐ ┐  ┐ ┌─── ┌─── ───┐ ┌──┐ ┌──┐
  │  │  │    │  ──┤ │  │ └──┐ ├──┐    │ ├──┤ │  │
  │  │  │ ┌──┘    │ └──┼    │ │  │    │ │  │ └──┤
  └──┘  ┴ └─── └──┘    ┴ ───┘ └──┘    ┴ └──┘ ───┘
""",
        r'''
!!"""######$$$$$%%%%%&&&&&''(())****++++,,----../////
│ ││  ┼ ┼  ┌┼┼┐ O  / ┌─┐  │ ┌ ┐                    /
│    ─┼─┼─ └┼┼┐   /  ├┼┘    │ │ \|/  │            /
│    ─┼─┼─ ┌┼┼┘  /   │└┼┐   │ │ /|\ ─┼─   ───    /
.     ┼ ┼  └┼┼┘ /  O └─┘└   └ ┘      │  ,     . /
''',
        r"""
::;;<<<====>>>?????@@@@@[[[\\\\\]]]^^^_____``{{{||}}}~~~~~~
     /     \  ┌──┐ ┌──┐ ┌─ \    ─┐ /\      \  ┌ │ ┐
. . /  ───  \  ┌─┘ │┌─┤ │   \    │            │ │ │  ╭─╮
    \  ───  /  │   │└─┘ │    \   │           ─┤ │ ├─   ╰─╯
. ,  \     /   .   └─── └─    \ ─┘    ────    └ │ ┘
""",
        """
AAAAABBBBBCCCCCDDDDDEEEEEFFFFFGGGGGHHHHHIIJJJJJKKKKKLLLLLMMMMM
┌──┐ ┬──┐ ┌──┐ ┬──┐ ┬─── ┬─── ┌──┐ ┬  ┬ ┬    ┬ ┬  ┌ ┬    ┌┐┌┐
├──┤ ├──┤ │    │  │ ├──  ├──  │    ├──┤ │    │ │┌─┘ │    │└┘│
│  │ │  │ │    │  │ │    │    │ ─┐ │  │ │ ┬  │ ├┴┐  │    │  │
┴  ┴ ┴──┘ └──┘ ┴──┘ ┴─── ┴    └──┘ ┴  ┴ ┴ └──┘ ┴ └─ └─── ┴  ┴
""",
        r"""
NNNNNOOOOOPPPPPQQQQQRRRRRSSSSSTTTTUUUUUVVVVVWWWWWXXXXXYYYYZZZZZ
┬  ┬ ╭──╮ ┬──┐ ┌──┐ ┬──┐ ┌──┐ ─┬─ ┬  ┬ ┬  ┬ ┬  ┬ ┐  ┌ ┬ ┬ ───┐
│\ │ │  │ ├──┘ │  │ ├─┬┘ └──┐  │  │  │ │  │ │  │ └┐┌┘ └┬┘  ┌─┘
│ \│ │  │ │    │ ┐│ │ └┐    │  │  │  │ └┐┌┘ │┌┐│ ┌┘└┐  │  ┌┘
┴  ┴ ╰──╯ ┴    └─┼┘ ┴  ┴ └──┘  ┴  └──┘  └┘  └┘└┘ ┘  └  ┴  └───
""",
        """
aaaaabbbbbcccccdddddeeeeefffggggghhhhhiijjjjkkkkllmmmmmm
     │            │      ┌─      │    .   . │   │
┌──┐ ├──┐ ┌──┐ ┌──┤ ┌──┐ ┼─ ┌──┐ ├──┐ ┐   ┐ │┌─ │ ┬─┬─┐
┌──┤ │  │ │    │  │ ├──┘ │  └──┤ │  │ │   │ ├┴┐ │ │ │ │
└──┴ └──┘ └──┘ └──┘ └──┘ ┴  └──┘ ┴  ┴ ┴ ──┘ ┴ └ └ ┴ ┴ ┴
""",
        """
nnnnnooooopppppqqqqqrrrrsssssttttuuuuuvvvvvwwwwwwxxxxxyyyyyzzzzz
                              │
┬──┐ ┌──┐ ┬──┐ ┌──┬ ┬─┐ ┌──┐ ─┼─ ┬  ┬ ┬  ┬ ┬ ┬ ┬ ─┐┌─ ┬  ┬ ───┐
│  │ │  │ ├──┘ └──┤ │   └──┐  │  │  │ └┐┌┘ │ │ │  ├┤  └──┤ ┌──┘
┴  ┴ └──┘ ┴       ┴ ┴   └──┘  └─ └──┴  └┘  └─┴─┘ ─┘└─ └──┘ └───
""",
        r"""
−−−−−×××××

      \ /
────   X
      / \
""",  # noqa: RUF001
    )


class Sextant3x3Font(Font):
    """3x3 glyph font drawn with Unicode sextant block characters, registered as ``"Sextant 3x3"``."""

    name = "Sextant 3x3"
    height = 3
    data = (
        """
   !!!###$$$%%%&&&'''((()))***+++,,,---...///
    ▐ 🬞🬲🬲🬞🬍🬋🬉🬄🬖🬦🬧  🬉 🬞🬅 🬁🬢 🬞🬦🬞 🬦            🬖
    🬉 🬇🬛🬛🬞🬰🬗🬞🬅🬭🬦🬈🬖   🬉🬏  🬘 🬇🬨🬈🬁🬨🬂 🬭 🬁🬂🬂 🬭 🬞🬅
    🬁  🬀🬀 🬁   🬂 🬂🬁    🬁 🬁         🬅     🬂
""",
        """
000111222333444555666777888999
🬦🬂🬧🬞🬫 🬇🬂🬧🬁🬂🬧 🬞🬫▐🬂🬂🬞🬅🬀🬁🬂🬙🬦🬂🬧🬦🬂🬧
▐🬁▐ ▐ 🬞🬅🬀 🬂🬧🬇🬌🬫🬁🬂🬧▐🬂🬧 🬔 🬦🬂🬧 🬂🬙
 🬂🬀 🬁 🬁🬂🬂🬁🬂🬀  🬁🬁🬂🬀 🬂🬀 🬀  🬂🬀 🬂
""",
        """
\"\"\"
 🬄🬄


""",
        """
:::;;;<<<===>>>???@@@
 🬭  🬭  🬖🬀   🬁🬢 🬇🬂🬧🬦🬂🬧
 🬰  🬰 🬁🬢 🬠🬰🬰 🬖🬀 🬇🬀▐🬉🬅
 🬂  🬅   🬀   🬁   🬁  🬂🬀
""",
        """
AAABBBCCCDDDEEEFFFGGGHHHIIIJJJKKKLLLMMMNNNOOOPPPQQQ
🬞🬅🬢▐🬂🬧🬦🬂🬈▐🬂🬧▐🬂🬂▐🬂🬂🬦🬂🬈▐ ▐ 🬨🬀  ▐▐🬞🬅▐  ▐🬢🬫▐🬢▐🬦🬂🬧▐🬂🬧🬦🬂🬧
▐🬋🬫▐🬂🬧▐ 🬞▐ ▐▐🬂 ▐🬂 ▐ 🬨▐🬂🬨 ▐ 🬞 ▐▐🬈🬏▐  ▐🬁▐▐ 🬨▐ ▐▐🬂🬀▐🬇🬘
🬁 🬁🬁🬂🬀 🬂🬀🬁🬂🬀🬁🬂🬂🬁   🬂🬂🬁 🬁 🬂🬀 🬂🬀🬁 🬁🬁🬂🬂🬁 🬁🬁 🬁 🬂🬀🬁   🬂🬁
""",
        """
RRRSSSTTTUUUVVVWWWXXXYYYZZZ[[[]]]^^^___```
▐🬂🬧🬦🬂🬈🬁🬨🬂▐ ▐▐ ▐▐ ▐🬉🬏🬘▐ ▐🬁🬂🬙 🬕🬀 🬂▌🬞🬅🬢    🬈🬏
▐🬊🬐🬞🬂🬧 ▐ ▐ ▐🬉🬏🬘▐🬖🬷🬞🬅🬢 🬧🬀🬞🬅  ▌   ▌
🬁 🬁 🬂🬀 🬁  🬂🬀 🬁 🬁 🬁🬁 🬁 🬁 🬁🬂🬂 🬂🬀 🬂🬀   🬂🬂🬂
""",
        """
\\\\\\
🬇🬏
 🬁🬢

""",
        """
{{{|||}}}~~~
 🬔🬀 ▌ 🬁🬧
🬁🬓  ▌  🬦🬀🬅🬈🬅
 🬁🬀 ▌ 🬁🬀
""",
        """
−−−×××
   🬏 🬞
🬋🬋🬋🬠🬋🬐
   🬀 🬁
""",  # noqa: RUF001
    )


class Sextant2x2Font(Font):
    """2x2 glyph font drawn with Unicode sextant block characters, registered as ``"Sextant 2x2"``."""

    name = "Sextant 2x2"
    height = 2
    data = (
        """
..,,%%00112233445566778899
    🬁🬖▐🬨🬇▌🬁🬗🬠🬸🬦▐▐🬒▐🬭🬁🬙▐🬸▐🬸
🬇 🬇🬀🬁🬇🬉🬍 🬄🬉🬋🬇🬍🬁🬊🬇🬅🬉🬍 🬄🬉🬍 🬉
""",
        """
--++**//==−−××
🬞🬏🬞🬱🬇🬖 🬔🬇🬋🬞🬭🬢🬖
   🬀🬁🬁🬉 🬁🬂  🬀🬁
""",  # noqa: RUF001
        """
AABBCCDDEEFF
▐🬸▐🬗▐🬂▐🬧▐🬒▐🬒
🬉🬉🬉🬅🬉🬋🬉🬅🬉🬋🬉
""",
    )


class HalfBlock5x4Font(Font):
    """5x4 glyph font drawn with half-block characters, registered as ``"Half Block 5x4"``."""

    name = "Half Block 5x4"
    height = 4
    data = (
        """
00000111112222233333444445555566666777778888899999  !!
▄▀▀▄  ▄█  ▄▀▀▄ ▄▀▀▄ ▄  █ █▀▀▀ ▄▀▀  ▀▀▀█ ▄▀▀▄ ▄▀▀▄   █
█ ▄█   █    ▄▀   ▄▀ █▄▄█ █▄▄  █▄▄    ▐▌ ▀▄▄▀ ▀▄▄█   █
█▀ █   █  ▄▀   ▄  █    █    █ █  █   █  █  █    █   ▀
 ▀▀   ▀▀▀ ▀▀▀▀  ▀▀     ▀ ▀▀▀   ▀▀    ▀   ▀▀   ▀▀    ▀
""",
        '''
"""######$$$$$$%%%%%&&&&&((()))******++++++,,,-----..////::;;;
█▐▌ █ █  ▄▀█▀▄ ▐▌▐▌ ▄▀▄   █ █   ▄ ▄    ▄              ▐▌
   ▀█▀█▀ ▀▄█▄    █  ▀▄▀  ▐▌ ▐▌ ▄▄█▄▄ ▄▄█▄▄    ▄▄▄▄    █  ▀  ▀
   ▀█▀█▀ ▄ █ █  ▐▌▄ █ ▀▄▌▐▌ ▐▌  ▄▀▄    █             ▐▌  ▀ ▄▀
    ▀ ▀   ▀▀▀   ▀ ▀  ▀▀   ▀ ▀              ▄▀      ▀ ▀
''',
        r"""
<<<<<=====>>>>>?????@@@@@@[[[[\\\\]]]]^^^^____```{{{{||}}}}~~~~''
  ▄▀      ▀▄   ▄▀▀▄ ▄▀▀▀▄ █▀▀ ▐▌  ▀▀█ ▄▀▄     ▀▄  ▄▀ █ ▀▄   ▄  █
▄▀   ▀▀▀▀   ▀▄   ▄▀ █ █▀█ █    █    █            ▄▀  █  ▀▄ ▐▐▌▌
 ▀▄  ▀▀▀▀  ▄▀    ▀  █ ▀▀▀ █    ▐▌   █             █  █  █    ▀
   ▀      ▀      ▀   ▀▀▀  ▀▀▀   ▀ ▀▀▀     ▀▀▀▀     ▀ █ ▀
""",
        """
AAAAABBBBBCCCCCDDDDDEEEEEFFFFFGGGGGHHHHHIIIIJJJJJKKKKK
▄▀▀▄ █▀▀▄ ▄▀▀▄ █▀▀▄ █▀▀▀ █▀▀▀ ▄▀▀▄ █  █ ▀█▀    █ █  █
█▄▄█ █▄▄▀ █    █  █ █▄▄  █▄▄  █    █▄▄█  █     █ █▄▀
█  █ █  █ █  ▄ █  █ █    █    █ ▀█ █  █  █  ▄  █ █ ▀▄
▀  ▀ ▀▀▀   ▀▀  ▀▀▀  ▀▀▀▀ ▀     ▀▀  ▀  ▀ ▀▀▀  ▀▀  ▀  ▀
""",
        """
LLLLLMMMMMMNNNNNOOOOOPPPPPQQQQQRRRRRSSSSSTTTTT
█    █▄ ▄█ ██ █ ▄▀▀▄ █▀▀▄ ▄▀▀▄ █▀▀▄ ▄▀▀▄ ▀▀█▀▀
█    █ ▀ █ █▐▌█ █  █ █▄▄▀ █  █ █▄▄▀ ▀▄▄    █
█    █   █ █ ██ █  █ █    █ ▌█ █  █ ▄  █   █
▀▀▀▀ ▀   ▀ ▀  ▀  ▀▀  ▀     ▀▀▌ ▀  ▀  ▀▀    ▀
""",
        """
UUUUUVVVVVVWWWWWWXXXXXXYYYYYYZZZZZ
█  █ █   █ █   █ █   █ █   █ ▀▀▀█
█  █ ▐▌ ▐▌ █ ▄ █  ▀▄▀   ▀▄▀   ▄▀
█  █  █ █  ▐▌█▐▌ ▄▀ ▀▄   █   █
 ▀▀    ▀    ▀ ▀  ▀   ▀   ▀   ▀▀▀▀
""",
        """
aaaaabbbbbcccccdddddeeeeeffffggggghhhhhiijjjjkkkkk
     █            █       ▄▀▀     █    ▄   ▄ █
 ▀▀▄ █▀▀▄ ▄▀▀▄ ▄▀▀█ ▄▀▀▄ ▀█▀ ▄▀▀▄ █▀▀▄ ▄   ▄ █ ▄▀
▄▀▀█ █  █ █  ▄ █  █ █▀▀   █  ▀▄▄█ █  █ █   █ █▀▄
 ▀▀▀ ▀▀▀   ▀▀   ▀▀▀  ▀▀   ▀   ▄▄▀ ▀  ▀ ▀ ▄▄▀ ▀  ▀
""",
        """
llmmmmmmnnnnnooooopppppqqqqqrrrrssssstttt
█                                     █
█ █▀▄▀▄ █▀▀▄ ▄▀▀▄ █▀▀▄ ▄▀▀█ █▀▀ ▄▀▀▀ ▀█▀
█ █ █ █ █  █ █  █ █  █ █  █ █    ▀▀▄  █
▀ ▀   ▀ ▀  ▀  ▀▀  █▀▀   ▀▀█ ▀   ▀▀▀    ▀
""",
        """
uuuuuvvvvvwwwwwwxxxxxxyyyyyzzzzz

█  █ █  █ █ ▄ █ ▀▄ ▄▀ █  █ ▀▀█▀
█  █ ▐▌▐▌ ▐▌█▐▌  ▄▀▄  ▀▄▄█ ▄▀
 ▀▀   ▀▀   ▀ ▀  ▀   ▀  ▄▄▀ ▀▀▀▀
""",
        """
−−−−−−××××××

▄▄▄▄▄ ▄   ▄
       ▀▄▀
      ▄▀ ▀▄
""",  # noqa: RUF001
    )


class HalfBlock6x5Font(Font):
    """6x5 glyph font drawn with half-block characters, registered as ``"Half Block 6x5"``."""

    name = "Half Block 6x5"
    height = 5
    data = (
        """
000000111111222222333333444444555555666666777777888888999999  ..::////
▄▀▀▀▄  ▄█   ▄▀▀▀▄ ▄▀▀▀▄ ▄  █  █▀▀▀▀ ▄▀▀▀  ▀▀▀▀█ ▄▀▀▀▄ ▄▀▀▀▄         █
█  ▄█   █       █     █ █  █  █     █        ▐▌ █   █ █   █     ▀  ▐▌
█ █ █   █     ▄▀    ▀▀▄ ▀▀▀█▀ ▀▀▀▀▄ █▀▀▀▄    █  ▄▀▀▀▄  ▀▀▀█     ▄  █
█▀  █   █   ▄▀    ▄   █    █      █ █   █   ▐▌  █   █     █       ▐▌
 ▀▀▀   ▀▀▀  ▀▀▀▀▀  ▀▀▀     ▀  ▀▀▀▀   ▀▀▀    ▀    ▀▀▀   ▀▀▀    ▀   ▀
""",
        """
AAAAAABBBBBBCCCCCCDDDDDDEEEEEEFFFFFFGGGGGGHHHHHHIIIIJJJJJJKKKKKKLLLLLLMMMMMM
▄▀▀▀▄ █▀▀▀▄ ▄▀▀▀▄ █▀▀▀▄ █▀▀▀▀ █▀▀▀▀ ▄▀▀▀▄ █   █ ▀█▀     █ █   ▄ █     █▄ ▄█
█   █ █   █ █     █   █ █     █     █     █   █  █      █ █ ▄▀  █     █ ▀ █
█▀▀▀█ █▀▀▀▄ █     █   █ █▀▀▀  █▀▀▀  █  ▀█ █▀▀▀█  █      █ █▀▄   █     █   █
█   █ █   █ █   ▄ █   █ █     █     █   █ █   █  █  ▄   █ █  ▀▄ █     █   █
▀   ▀ ▀▀▀▀   ▀▀▀  ▀▀▀▀  ▀▀▀▀▀ ▀      ▀▀▀  ▀   ▀ ▀▀▀  ▀▀▀  ▀   ▀ ▀▀▀▀▀ ▀   ▀
""",
        """
NNNNNNOOOOOOPPPPPPQQQQQQRRRRRRSSSSSSTTTTTTUUUUUUVVVVVVWWWWWWXXXXXXYYYYYYZZZZZZ
█▄  █ ▄▀▀▀▄ █▀▀▀▄ ▄▀▀▀▄ █▀▀▀▄ ▄▀▀▀▄ ▀▀█▀▀ █   █ █   █ █   █ █   █ █   █ ▀▀▀▀█
█▐▌ █ █   █ █   █ █   █ █   █ █       █   █   █ █   █ █   █ ▀▄ ▄▀ ▀▄ ▄▀    ▄▀
█ █ █ █   █ █▀▀▀  █   █ █▀▀▀   ▀▀▀▄   █   █   █ ▐▌ ▐▌ █ █ █   █     █     █
█ ▐▌█ █   █ █     █ ▀▄█ █  ▀▄ ▄   █   █   █   █  █ █  █ █ █ ▄▀ ▀▄   █   ▄▀
▀  ▀▀  ▀▀▀  ▀      ▀▀ ▀ ▀   ▀  ▀▀▀    ▀    ▀▀▀    ▀    ▀ ▀  ▀   ▀   ▀   ▀▀▀▀▀
""",
        """
aaaaaabbbbbbccccccddddddeeeeeefffffgggggghhhhhhiijjjjkkkkkllmmmmmm
      █               █        ▄▀▀       █           █    █
      █               █        █   ▄▀▀▀▄ █     ▀   ▀ █    █
 ▀▀▀▄ █▀▀▀▄ ▄▀▀▀▄ ▄▀▀▀█ ▄▀▀▀▄ ▀█▀▀ ▀▄▄▄█ █▀▀▀▄ █   █ █ ▄▀ █ █▀▄▀▄
▄▀▀▀█ █   █ █   ▄ █   █ █▀▀▀▀  █       █ █   █ █   █ █▀▄  █ █ █ █
 ▀▀▀▀ ▀▀▀▀   ▀▀▀   ▀▀▀▀  ▀▀▀   ▀    ▀▀▀  ▀   ▀ ▀ ▀▀  ▀  ▀ ▀ ▀ ▀ ▀
""",
        """
nnnnnnooooooppppppqqqqqqrrrrrsssssstttttuuuuuuvvvvvvwwwwwwxxxxxxyyyyyyzzzzzz
                                    ▄
            █▀▀▀▄ ▄▀▀▀█             █                           █   █
█▀▀▀▄ ▄▀▀▀▄ █▄▄▄▀ ▀▄▄▄█ █▄▀▀ ▄▀▀▀▀ ▀█▀▀ █   █ █   █ █   █ ▀▄ ▄▀ ▀▄▄▄█ ▀▀▀▀█
█   █ █   █ █         █ █     ▀▀▀▄  █   █   █ ▀▄ ▄▀ █ █ █  ▄▀▄      █   ▄▀
▀   ▀  ▀▀▀  ▀         ▀ ▀    ▀▀▀▀    ▀▀  ▀▀▀▀   ▀    ▀ ▀  ▀   ▀  ▀▀▀  ▀▀▀▀▀
""",
        '''
!!""""######$$$$$$%%%%%&&&&&&
█ █ █  ▄ ▄   ▄█▄▄ ▀  █  ▄▀▄
█ ▀ ▀ ▀█▀█▀ █ █     ▐▌  ▀▄▀
█      █ █   ▀█▀▄   █  ▄▀▄ ▄
      ▀█▀█▀   █ █  ▐▌  █  ▀▄
▀      ▀ ▀  ▀▀█▀   ▀ ▀  ▀▀ ▀
''',
        r"""
''(((())))******++++++,,,-----;;;<<<<<=====>>>>>??????@@@@@@[[[[\\\\]]]]^^^^^^______```{{{{||}}}}~~~~~~~
█  ▄▀ ▀▄                                        ▄▀▀▀▄ ▄▀▀▀▄ █▀▀ █   ▀▀█  ▄▀▄        ▀▄  █▀ █ ▀█
▀ ▐▌   ▐▌ ▀▄█▄▀   ▄            ▀   ▄▀ ▄▄▄▄ ▀▄      ▄▀ █ ▄▄█ █   ▐▌    █ ▀   ▀           █  █  █
  ▐▌   ▐▌ ▄▀█▀▄ ▀▀█▀▀    ▀▀▀▀    ▄▀   ▄▄▄▄   ▀▄   █   █ █▄█ █    █    █                ▀▄  █  ▄▀ ▄▀▀▄▄▀
  ▐▌   ▐▌         ▀            ▄  ▀▄        ▄▀        █ ▀▀▀ █    ▐▌   █                 █  █  █
   ▀▄ ▄▀              ▄▀      ▄▀    ▀      ▀      ▀    ▀▀▀  ▀▀▀   ▀ ▀▀▀       ▄▄▄▄▄     ▀▄ █ ▄▀
""",
        """
−−−−−−××××××

      ▄   ▄
▀▀▀▀▀  ▀▄▀
      ▄▀ ▀▄

""",  # noqa: RUF001
    )


class HalfBlockHeavy6x5Font(Font):
    """6x5 glyph font drawn with heavy half-block characters, registered as ``"Half Block Heavy 6x5"``."""

    name = "Half Block Heavy 6x5"
    height = 5
    data = (
        """
000000111111222222333333444444555555666666777777888888999999  ..::////
▄███▄  ▐█▌  ▄███▄ ▄███▄    █▌ █████ ▄███▄ █████ ▄███▄ ▄███▄         █▌
█▌ ▐█  ▀█▌  ▀  ▐█ ▀  ▐█ █▌ █▌ █▌    █▌       █▌ █▌ ▐█ █▌ ▐█     █▌ ▐█
█▌█▐█   █▌    ▄█▀   ██▌ █████ ████▄ ████▄   ▐█  ▐███▌ ▀████        █▌
█▌ ▐█   █▌  ▄█▀   ▄  ▐█    █▌    ▐█ █▌ ▐█   █▌  █▌ ▐█    ▐█     █▌▐█
▀███▀  ███▌ █████ ▀███▀    █▌ ████▀ ▀███▀  ▐█   ▀███▀ ▀███▀   █▌  █▌
""",
        """
AAAAAABBBBBBCCCCCCDDDDDDEEEEEEFFFFFFGGGGGGHHHHHHIIIIJJJJJJKKKKKKLLLLLLMMMMMM
▄███▄ ████▄ ▄███▄ ████▄ █████ █████ ▄███▄ █▌ ▐█ ███    ▐█ █▌ ▄█ █▌    █▄ ▄█
█▌ ▐█ █▌ ▐█ █▌  ▀ █▌ ▐█ █▌    █▌    █▌  ▀ █▌ ▐█ ▐█▌    ▐█ █▌▄█▀ █▌    █████
█████ ████▄ █▌    █▌ ▐█ ████  ████  █▌ ██ █████ ▐█▌    ▐█ ███▌  █▌    █▌▀▐█
█▌ ▐█ █▌ ▐█ █▌  ▄ █▌ ▐█ █▌    █▌    █▌ ▐█ █▌ ▐█ ▐█▌ ▄  ▐█ █▌▀█▄ █▌    █▌ ▐█
█▌ ▐█ ████▀ ▀███▀ ████▀ █████ █▌    ▀███▀ █▌ ▐█ ███ ▀███▀ █▌ ▐█ █████ █▌ ▐█
""",
        """
NNNNNNOOOOOOPPPPPPQQQQQQRRRRRRSSSSSSTTTTTTUUUUUUVVVVVVWWWWWWXXXXXXYYYYYYZZZZZZ
█▄ ▐█ ▄███▄ ████▄ ▄███▄ ████▄ ▄███▄ █████ █▌ ▐█ █▌ ▐█ █▌ ▐█ █▌ ▐█ █▌ ▐█ █████
██▄▐█ █▌ ▐█ █▌ ▐█ █▌ ▐█ █▌ ▐█ █▌  ▀  ▐█▌  █▌ ▐█ █▌ ▐█ █▌ ▐█ ▀█▄█▀ ▀█▄█▀   ▄█▀
█▌▀██ █▌ ▐█ ████▀ █▌ ▐█ ████▀ ▀███▄  ▐█▌  █▌ ▐█ ▐█ █▌ █▌█▐█  ▐█▌   ▐█▌   ▄█▀
█▌ ▐█ █▌ ▐█ █▌    █▌▀██ █▌▀█▄ ▄  ▐█  ▐█▌  █▌ ▐█  ███  █████ ▄█▀█▄  ▐█▌  ▄█▀
█▌ ▐█ ▀███▀ █▌    ▀██▀█ █▌ ▐█ ▀███▀  ▐█▌  ▀███▀  ▐█▌  █▀ ▀█ █▌ ▐█  ▐█▌  █████
""",
        """
aaaaaabbbbbbccccccddddddeeeeeefffffgggggghhhhhhiiijjjjkkkkkklllmmmmmm
      █▌             ▐█        ▄██       █▌           █▌    ██
      █▌             ▐█        █▌  ▄████ █▌    ▀▀  ▀▀ █▌    ██
▀▀▀█▄ ████▄ ▄███▄ ▄████ ▄█▀█▄ ████ ▀▄▄▐█ ████▄ ██  ██ █▌▄█▀ ██ █▀█▀▄
▄▀▀▐█ █▌ ▐█ █▌  ▄ █▌ ▐█ ██▀▀▀  █▌     ▐█ █▌ ▐█ ██  ██ ███▄  ██ █ █ █
▀████ ████▀ ▀███▀ ▀████ ▀███▀  █▌  ▀███▀ █▌ ▐█ ██ ██▀ █▌ ▀█ ██ █ █ █
""",
        """
nnnnnnooooooppppppqqqqqqrrrrrsssssstttttuuuuuuvvvvvvwwwwwwxxxxxxyyyyyyzzzzzz
                                    █▌
            ████▄ ▄████             █▌                          █▌ ▐█
████▄ ▄███▄ █▌ ▐█ █▌ ▐█ █▄██ ▄█▀▀▀ ████ █▌ ▐█ █▌ ▐█ █ █ █ ▀█▄█▀ ▀████ ▀▀▀█▀
█▌ ▐█ █▌ ▐█ ████▀ ▀████ █▌   ▀▀▀█▄  █▌  █▌ ▐█ ▐█▄█▌ █ █ █  ▐█▌     ▐█  ▄█▀
█▌ ▐█ ▀███▀ █▌       ▐█ █▌   ▀▀▀▀▀  ▀██ ▀████  ▀█▀  ▀█▀█▀ ▄█▀█▄ ▀███▀ █████
""",
        '''
!!!"""""######$$$$$$%%%%%%%&&&&&&
█▌ █▌█▌  █ █  ▄▄█▄▄ █▌  █▌ ▄██▄
█▌      █████ █▌█      ▐█  █▌▐█
█▌       █ █  ▀███▄   ▐█   ▄██▀▄
        █████   █▐█  ▐█    █▌▀█▀
█▌       █ █  ▀▀█▀▀ ▐█  █▌ ▀██▀█
''',
        r"""
'''(((())))******++++++,,,-----;;;<<<<<<=====>>>>>>??????@@@@@@[[[[\\\\\]]]]^^^^^^______```{{{{{|||}}}}}
█▌  ▄█ █▄                                          ▄███▄ ▄███▄ ███ ▐█   ███  ▄█▄        █▄  ▄██ █▌ ██▄
   ▐█   █▌ █▄█▄█  ▐█▌          ▐█   ▄█▀ ████ ▀█▄   ▀  ▐█ █▌▄▄█ █▌   █▌   ▐█ █▀ ▀█           █▌  █▌  ▐█
   ▐█   █▌  ███  █████    ████    ▄█▀          ▀█▄  ▄█▀  █▌█▄█ █▌   ▐█   ▐█                ██   █▌   ██
   ▐█   █▌ █▀█▀█  ▐█▌  ▐█      ▐█ ▀█▄   ████   ▄█▀       █▌▀▀▀ █▌    █▌  ▐█                 █▌  █▌  ▐█
    ▀█ █▀              █▀      █▀   ▀█▄      ▄█▀    █▌   ▀███▀ ███   ▐█ ███       █████     ▀██ █▌ ██▀
""",
        """
~~~~~~~~

▄██▄  ▄
▀  ▀██▀


""",
        """
−−−−−−××××××

      ▄█ █▄
█████  ▐█▌
      ▀█ █▀

""",  # noqa: RUF001
    )


class Thin6x6Font(Font):
    """6x6 glyph font drawn with thin box-drawing lines, registered as ``"Thin 6x6"``."""

    name = "Thin 6x6"
    height = 6
    data = (
        """
000000111111222222333333444444555555666666777777888888999999''
┌───┐   ┐   ┌───┐ ┌───┐    ┐  ┌───  ┌───  ┌───┐ ┌───┐ ┌───┐ │
│   │   │       │     │ ┌  │  │     │         │ │   │ │   │
│ / │   │   ┌───┘    ─┤ └──┼─ └───┐ ├───┐     ┼ ├───┤ └───┤
│   │   │   │         │    │      │ │   │     │ │   │     │
└───┘   ┴   └───  └───┘    ┴   ───┘ └───┘     ┴ └───┘  ───┘

""",
        r'''
!!   """######$$$$$$%%%%%%&&&&&&((()))******++++++
│    ││  ┌ ┌  ┌─┼─┐ ┌┐  /  ┌─┐   / \
│       ─┼─┼─ │ │   └┘ /   │ │  │   │  \ /    │
│        │ │  └─┼─┐   /   ┌─\┘  │   │ ──X── ──┼──
│       ─┼─┼─   │ │  / ┌┐ │  \, │   │  / \    │
.        ┘ ┘  └─┼─┘ /  └┘ └───\  \ /

''',
        r"""
,,-----..//////::;;<<<<=====>>>>??????@@@@@@
             /                  ┌───┐ ┌───┐
            /  . .   / ──── \       │ │┌──┤
  ────     /        /        \    ┌─┘ ││  │
          /    . ,  \  ────  /    │   │└──┘
,      . /           \      /     .   └───┘

""",
        r"""
[[\\\\\\]]^^^____``{{||}}~~~~~~
┌ \     ┐ /\     \ ┌ │ ┐
│  \    │          │ │ │ ┌─┐
│   \   │          ┤ │ ├   └─┘
│    \  │          │ │ │
└     \ ┘    ────  └ │ ┘

""",
        """
AAAAAABBBBBBCCCCCCDDDDDDEEEEEEFFFFFFGGGGGGHHHHHHIIJJJJJJ
┌───┐ ┬───┐ ┌───┐ ┬───┐ ┬───┐ ┬───┐ ┌───┐ ┬   ┬ ┬     ┬
│   │ │   │ │     │   │ │     │     │     │   │ │     │
├───┤ ├───┤ │     │   │ ├──   ├──   │ ──┬ ├───┤ │     │
│   │ │   │ │     │   │ │     │     │   │ │   │ │ ┬   │
┴   ┴ ┴───┘ └───┘ ┴───┘ ┴───┘ ┴     └───┘ ┴   ┴ ┴ └───┘

""",
        """
KKKKKKLLLLLLMMMMMMNNNNNNOOOOOOPPPPPPQQQQQQRRRRRRSSSSSS
┬   ┬ ┬     ┌─┬─┐ ┬─┐ ┬ ┌───┐ ┬───┐ ┌───┐ ┬───┐ ┌───┐
│ ┌─┘ │     │ │ │ │ │ │ │   │ │   │ │   │ │   │ │
├─┴┐  │     │ │ │ │ │ │ │   │ ├───┘ │   │ ├─┬─┘ └───┐
│  └┐ │     │   │ │ │ │ │   │ │     │  ┐│ │ └─┐     │
┴   ┴ ┴───┘ ┴   ┴ ┴ └─┴ └───┘ ┴     └──┼┘ ┴   ┴ └───┘
                                       └
""",
        """
TTTTTTUUUUUUVVVVVVWWWWWWXXXXXXYYYYYYZZZZZZ
┌─┬─┐ ┬   ┬ ┬   ┬ ┬   ┬ ┬   ┬ ┬   ┬ ┌───┐
  │   │   │ │   │ │   │ └┐ ┌┘ │   │   ┌─┘
  │   │   │ │   │ │ │ │  ├─┤  └─┬─┘  ┌┘
  │   │   │ └┐ ┌┘ │ │ │ ┌┘ └┐   │   ┌┘
  ┴   └───┘  └─┘  └─┴─┘ ┴   ┴   ┴   └───┘

""",
        """
aaaaaabbbbbbccccccddddddeeeeeefffgggggghhhhhhiijjj
                              ┌─┐
      │               │       │        │     .  .
┌───┐ ├───┐ ┌───┐ ┌───┤ ┌───┐ ┼  ┌───┐ ├───┐ ┐  ┐
┌───┤ │   │ │     │   │ ├───┘ │  │   │ │   │ │  │
└───┴ └───┘ └───┘ └───┘ └───┘ ┴  └───┤ ┴   ┴ ┴  │
                                 └───┘         ─┘
""",
        """
kkkkkkllmmmmmmnnnnnnooooooppppppqqqqqqrrrrrssssss

│     │
│ ┌─  │ ┬─┬─┐ ┬───┐ ┌───┐ ┌───┐ ┌───┐ ┬──┐ ┌───┐
├─┴┐  │ │ │ │ │   │ │   │ │   │ │   │ │    └───┐
┴  └─ └ ┴   ┴ ┴   ┴ └───┘ ├───┘ └───┤ ┴    └───┘
                          │         │
""",
        """
ttttuuuuuuvvvvvvwwwwwwxxxxxxyyyyyyzzzzzz

 │
─┼─ ┬   ┬ ┬   ┬ ┬   ┬ ─┐ ┌─ ┬   ┬ ────┬
 │  │   │ └┐ ┌┘ │ │ │  ├─┤  │   │ ┌───┘
 └─ └───┴  └─┘  └─┴─┘ ─┘ └─ └───┤ ┴────
                            └───┘
""",
        r"""
−−−−−−××××××

       \  /
─────   \/
        /\
       /  \

""",  # noqa: RUF001
    )


class HalfBlock7x7Font(Font):
    """7x7 glyph font drawn with half-block characters, registered as ``"Half Block 7x7"``."""

    name = "Half Block 7x7"
    height = 7
    data = (
        """
0000000111111122222223333333444444455555556666666777777788888889999999'''
 ▄███▄   ▐█▌   ▄███▄  ▄███▄     █▌ ▐█████▌ ▄███▄ ▐█████▌ ▄███▄  ▄███▄ ▐█
▐█   █▌  ▀█▌  ▐█   █▌▐█   █▌▐█  █▌ ▐█     ▐█         ▐█ ▐█   █▌▐█   █▌▐█
▐█ ▐ █▌   █▌       █▌   ▐██ ▐█████▌▐████▄ ▐████▄     █▌  █████  ▀████▌
▐█ ▌ █▌   █▌     ▄█▀      █▌    █▌      █▌▐█   █▌   ▐█  ▐█   █▌     █▌
▐█   █▌   █▌   ▄█▀   ▐█   █▌    █▌      █▌▐█   █▌   █▌  ▐█   █▌     █▌
 ▀███▀   ███▌ ▐█████▌ ▀███▀     █▌ ▐████▀  ▀███▀   ▐█    ▀███▀  ▀███▀

""",
        '''
!!!   """""#######$$$$$$$%%%%%%%&&&&&&&(((())))*******++++++
▐█    ▐█ █▌ ▐█ █▌    █    ▄  █▌   ▄█▄    █▌▐█   ▄▄ ▄▄
▐█    ▐█ █▌▐█████▌ ▄███▄ ▐█▌▐█   ▐█ █▌  ▐█  █▌  ▀█▄█▀   ▐█
▐█          ▐█ █▌ ▐█▄█▄▄  ▀ █▌    ███   █▌  ▐█ ▐█████▌ ████▌
▐█         ▐█████▌ ▀▀█▀█▌  ▐█ ▄  ███▌▄  █▌  ▐█  ▄█▀█▄   ▐█
            ▐█ █▌  ▀███▀   █▌▐█▌▐█  █▌  ▐█  █▌  ▀▀ ▀▀
▐█                   █    ▐█  ▀  ▀██▀█▌  █▌▐█

''',
        """
,,,------.../////:::;;;<<<<<<<======>>>>>>>???????@@@@@@@
               █▌          ▄█▌      ▐█▄     ▄███▄  ▄███▄
              ▐█ ▐█ ▐█   ▄█▀  ▐████▌  ▀█▄  ▐█   █▌▐█ ▄▄█▌
   ▐████▌     █▌       ▐██              ██▌    █▌ ▐█▐█▀█▌
             ▐█  ▐█ ▐█   ▀█▄  ▐████▌  ▄█▀     █▌  ▐█▐█▄█▌
             █▌     ▀      ▀█▌      ▐█▀           ▐█ ▀▀▀
▐█       ▐█ ▐█                                █▌   ▀███▀
▀
""",
        r"""
[[[[\\\\\]]]]^^^^^^^_____```{{{{{|||}}}}}~~~~~~~```
▐██▌▐█   ▐██▌  ▐█▌       ▐█    █▌▐█ ▐█           █▌
▐█   █▌    █▌ ▐█ █▌       █▌  █▌ ▐█  ▐█   ▄▄    ▐█
▐█   ▐█    █▌▐█   █▌         ▄█▌ ▐█  ▐█▄ ▐▀▀█▄▄▌
▐█    █▌   █▌                ▀█▌ ▐█  ▐█▀     ▀▀
▐█    ▐█   █▌                 █▌ ▐█  ▐█
▐██▌   █▌▐██▌       █████      █▌▐█ ▐█

""",
        """
AAAAAAABBBBBBBCCCCCCCDDDDDDDEEEEEEEFFFFFFFGGGGGGGHHHHHHHIIIIJJJJJJJ
 ▄███▄ ▐████▄  ▄███▄ ▐████▄ ▐█████▌▐█████▌ ▄███▄ ▐█   █▌ ██▌     █▌
▐█   █▌▐█   █▌▐█     ▐█   █▌▐█     ▐█     ▐█     ▐█   █▌ ▐█      █▌
▐█████▌▐█████ ▐█     ▐█   █▌▐████  ▐████  ▐█     ▐█████▌ ▐█      █▌
▐█   █▌▐█   █▌▐█     ▐█   █▌▐█     ▐█     ▐█  ██▌▐█   █▌ ▐█      █▌
▐█   █▌▐█   █▌▐█     ▐█   █▌▐█     ▐█     ▐█   █▌▐█   █▌ ▐█ ▐█   █▌
▐█   █▌▐████▀  ▀███▀ ▐████▀ ▐█████▌▐█      ▀███▀ ▐█   █▌ ██▌ ▀███▀

""",
        """
KKKKKKKLLLLLLLMMMMMMMMNNNNNNNOOOOOOOPPPPPPPQQQQQQQRRRRRRRSSSSSSS
▐█   █▌▐█      ▄█▌▐█▄ ▐██  █▌ ▄███▄ ▐████▄  ▄███▄ ▐████▄  ▄███▄
▐█  █▌ ▐█     ▐█ ▐▌ █▌▐██▌ █▌▐█   █▌▐█   █▌▐█   █▌▐█   █▌▐█
▐█▄█▌  ▐█     ▐█ ▐▌ █▌▐█▐█ █▌▐█   █▌▐████▀ ▐█   █▌▐█████  ▀███▄
▐█▀█▌  ▐█     ▐█    █▌▐█ █▌█▌▐█   █▌▐█     ▐█   █▌▐█   █▌     █▌
▐█  █▌ ▐█     ▐█    █▌▐█ ▐██▌▐█   █▌▐█     ▐█ █▌█▌▐█   █▌     █▌
▐█   █▌▐█████▌▐█    █▌▐█  ██▌ ▀███▀ ▐█      ▀███▀ ▐█   █▌ ▀███▀
                                               ▀▀
""",
        """
TTTTTTTUUUUUUUVVVVVVVWWWWWWWWXXXXXXXYYYYYYYZZZZZZZ
 █████▌▐█   █▌▐█   █▌▐█    █▌▐█   █▌ █▌  █▌▐█████▌
   █▌  ▐█   █▌ █▌ ▐█ ▐█    █▌ ▐█ █▌  ▐█ ▐█     █▌
   █▌  ▐█   █▌ ▐█ █▌ ▐█    █▌  ▐█▌    ▐██     █▌
   █▌  ▐█   █▌  ███  ▐█ ▐▌ █▌  ███     █▌    █▌
   █▌  ▐█   █▌  ▐█▌  ▐█ ▐▌ █▌ █▌ ▐█    █▌   █▌
   █▌   ▀███▀    █    ▀█▌▐█▀ ▐█   █▌   █▌  ▐█████▌

""",
        """
aaaaaaabbbbbbbcccccccdddddddeeeeeeefffffggggggghhhhhhhiiijjjj
       ▐█                 █▌         ▄█▌       ▐█      █▌  █▌
       ▐█                 █▌        ▐█         ▐█
 ▄███▄ ▐████▄  ▄███▄  ▄████▌ ▄███▄ ▐███  ▄███▄ ▐████▄ ▐█▌ ▐█▌
  ▄▄▄█▌▐█   █▌▐█     ▐█   █▌▐█▄▄▄█▌ ▐█  ▐█   █▌▐█   █▌ █▌  █▌
▐█▀▀▀█▌▐█   █▌▐█     ▐█   █▌▐█▀▀▀   ▐█  ▐█▄▄▄█▌▐█   █▌ █▌  █▌
 ▀████▌▐████▀  ▀███▀  ▀████▌ ▀███▀  ▐█    ▀▀▀█▌▐█   █▌ █▌  █▌
                                         ▀███▀           ▐██
""",
        """
kkkkkkkllllmmmmmmmmnnnnnnnooooooopppppppqqqqqqqrrrrrrsssssss
▐█      ██
▐█      ▐█
▐█  ▄█▌ ▐█  ▄█▌▐█▄ ▐████▄  ▄███▄ ▐████▄  ▄████▌ ▄███▌ ▄███▄
▐█▄█▀   ▐█ ▐█ ▐▌ █▌▐█   █▌▐█   █▌▐█   █▌▐█   █▌▐█    ▐█▄▄▄
▐█▀▀█▄  ▐█ ▐█ ▐▌ █▌▐█   █▌▐█   █▌▐█   █▌▐█   █▌▐█      ▀▀▀█▌
▐█   █▌ ▐█▌▐█    █▌▐█   █▌ ▀███▀ ▐████▀  ▀████▌▐█     ▀███▀
                                 ▐█          █▌
""",
        """
tttttuuuuuuuvvvvvvvwwwwwwwwxxxxxxxyyyyyyyzzzzzzz
  █▌
  █▌
 ███▌▐█   █▌▐█   █▌▐█    █▌▐█   █▌▐█   █▌▐█████▌
  █▌ ▐█   █▌ █▌ ▐█ ▐█    █▌ ▀█▄█▀ ▐█   █▌   ▄█▀
  █▌ ▐█   █▌  ███  ▐█ ▐▌ █▌ ▄█▀█▄ ▐█▄▄▄█▌ ▄█▀
  █▌  ▀███▀   ▐█▌   ▀█▌▐█▀ ▐█   █▌  ▀▀▀█▌▐█████▌
                                   ▀███▀
""",
        """
−−−−−−−×××××××

       ▐▌   ▐▌
▐█████▌ ▀█▄█▀
         ▐█▌
        ▄█▀█▄
       ▐▌   ▐▌

""",  # noqa: RUF001
    )


if __name__ == "__main__":
    all_ascii = frozenset(chr(x) for x in range(32, 127))
    print("Available Fonts:     (U) = UTF-8 required")
    print("----------------")
    for n, font_cls in get_all_fonts():
        f = font_cls()
        u = ""
        if f.utf8_required:
            u = "(U)"
        print(f"{n:<20} {u:>3} ", end=" ")
        chars = f.characters()
        font_chars = frozenset(chars)
        if font_chars == all_ascii:
            print("Full ASCII")
        elif font_chars & all_ascii == all_ascii:
            print(f"Full ASCII + {''.join(font_chars ^ all_ascii)!r}")
        else:
            print(f"Characters: {chars!r}")
