from __future__ import annotations

import typing
import unittest
from unittest import mock

import urwid
from urwid.ansi_parser import parse_ansi_text
from urwid.display import _ansi, _sgr
from urwid.display.common import AttrSpec, _depth
from urwid.display.raw import TerminalProperties
from urwid.util import set_temporary_encoding

if typing.TYPE_CHECKING:
    from collections.abc import Hashable

DEFAULT = AttrSpec("default", "default")
OPEN_A = "\x1b]8;;https://a.example\x1b\\"
OPEN_B = "\x1b]8;;https://b.example\x1b\\"
CLOSE = "\x1b]8;;\x1b\\"


def terminal(colors: typing.Literal[1, 16, 88, 256, 16777216] = 256, **changes: bool) -> TerminalProperties:
    """Return the properties of an xterm-like terminal with *colors* colors and *changes* applied."""
    fields = {"fg_bright_is_bold": False, "bg_bright_is_blink": False, **changes}
    return TerminalProperties(colors=colors, has_underline=True, back_color_erase=True, **fields)


def drawn_key(spec: AttrSpec) -> tuple[typing.Any, ...]:
    """Return what a terminal draws for *spec*: its colors by kind and number, and its settings.

    An 'inherit' color is drawn as the default one, and the color mode the spec is declared in is not drawn.
    """
    colors = tuple(
        (_depth.Kind.DEFAULT, 0) if channel.kind in {_depth.Kind.DEFAULT, _depth.Kind.INHERIT} else channel
        for channel in _depth.channels(spec)
    )
    return (*colors, *(getattr(spec, name) for name in _sgr.FLAG_NAMES), spec.underline_style)


def parsed_runs(text: str) -> list[tuple[tuple[typing.Any, ...], int]]:
    """Return the attribute runs :func:`parse_ansi_text` reads from *text*, as :func:`drawn_key` values."""
    return merged(
        [
            (drawn_key(DEFAULT if attr is None else typing.cast("AttrSpec", attr)), length)
            for attr, length in parse_ansi_text(text).attrib
        ]
    )


def merged(runs: list[tuple[tuple[typing.Any, ...], int]]) -> list[tuple[tuple[typing.Any, ...], int]]:
    """Return *runs* with neighbours of equal attributes joined, and empty runs left out."""
    result: list[tuple[tuple[typing.Any, ...], int]] = []
    for attr, length in runs:
        if not length:
            continue
        if result and result[-1][0] == attr:
            result[-1] = (attr, result[-1][1] + length)
        else:
            result.append((attr, length))
    return result


class AttrSpecToSgrTest(unittest.TestCase):
    """Tests for :func:`urwid.display.attr_spec_to_sgr`."""

    def test_sequences(self) -> None:
        for name, spec, properties, expected in (
            ("basic colors", AttrSpec("brown", "dark green"), terminal(), "\x1b[0;33;42m"),
            ("default colors", DEFAULT, terminal(), "\x1b[0;39;49m"),
            ("inherit is default", AttrSpec("inherit,bold", "inherit"), terminal(), "\x1b[0;39;1;49m"),
            ("bright as 90-97", AttrSpec("light red", "light blue"), terminal(16), "\x1b[0;91;104m"),
            (
                "bright as bold and blink",
                AttrSpec("light red", "light blue"),
                terminal(16, fg_bright_is_bold=True, bg_bright_is_blink=True),
                "\x1b[0;1;31;5;44m",
            ),
            ("24-bit on 256", AttrSpec("#ff8000", "#000080", 2**24), terminal(256), "\x1b[0;38;5;208;48;5;18m"),
            ("24-bit on 16", AttrSpec("#ff8000", "#000080", 2**24), terminal(16), "\x1b[0;33;44m"),
            ("24-bit kept", AttrSpec("#ff8000", "default", 2**24), terminal(2**24), "\x1b[0;38;2;255;128;0;49m"),
            ("monochrome", AttrSpec("light red,bold", "dark blue"), terminal(1), "\x1b[0;39;1;49m"),
            (
                "underline style written",
                AttrSpec("default,curly underline", "default", underline_color="#f00"),
                terminal(underline_styles=True),
                "\x1b[0;39;4:3;58:5:196;49m",
            ),
            (
                "underline style not written",
                AttrSpec("default,curly underline", "default", underline_color="#f00"),
                terminal(),
                "\x1b[0;39;4;49m",
            ),
            (
                "hyperlink left out",
                AttrSpec("dark red", "default", hyperlink="https://urwid.org"),
                terminal(hyperlinks=True),
                "\x1b[0;31;49m",
            ),
        ):
            with self.subTest(name):
                self.assertEqual(expected, urwid.display.attr_spec_to_sgr(spec, properties=properties))

    def test_matches_the_raw_display(self) -> None:
        """Write the sequence the raw display writes for the same attributes in the same colors, fbterm's included."""
        specs = (
            AttrSpec("light red,bold,italics", "dark blue"),
            AttrSpec("#fea,underline,strikethrough", "#d0d"),
            AttrSpec("h100,standout,blink", "g40", 256),
            AttrSpec("#102030,faint", "#c0ffee", 2**24),
        )
        for term in ("xterm", "fbterm"):
            for colors in (1, 16, 88, 256, 2**24):
                screen = urwid.display.raw.Screen()
                screen.term = term
                screen.set_terminal_properties(colors=colors, bright_is_bold=False)
                properties = terminal(colors, fbterm_colors=term == "fbterm")
                for spec in specs:
                    with self.subTest(term=term, colors=colors, spec=spec):
                        self.assertEqual(
                            screen._attrspec_to_escape(screen._drawn_spec(spec)),  # pylint: disable=protected-access
                            urwid.display.attr_spec_to_sgr(spec, properties=properties),
                        )

    def test_detects_the_terminal_by_default(self) -> None:
        with mock.patch.object(_ansi, "detect_terminal_properties", return_value=terminal(16)) as detect:
            self.assertEqual("\x1b[0;93;49m", urwid.display.attr_spec_to_sgr(AttrSpec("#ff0", "default", 2**24)))
        detect.assert_called_once_with()


class MarkupToAnsiTest(unittest.TestCase):
    """Tests for :func:`urwid.display.markup_to_ansi`."""

    def setUp(self) -> None:
        # bytes in markup are in the target encoding, which otherwise follows the locale of the test run
        self.enterContext(set_temporary_encoding("utf-8"))

    palette: typing.ClassVar[dict[Hashable, AttrSpec]] = {
        "red": AttrSpec("dark red", "default"),
        "bold": AttrSpec("inherit,bold", "inherit"),
        None: AttrSpec("dark blue", "default"),
    }

    def test_markup(self) -> None:
        for name, markup, expected in (
            ("plain text", "plain", "plain"),
            ("empty", "", ""),
            ("palette name", ("red", "x"), "\x1b[0;31;49mx\x1b[0m"),
            ("back to default", [("red", "x"), "y"], "\x1b[0;31;49mx\x1b[0my"),
            ("same attributes once", [("red", "x"), ("red", "y")], "\x1b[0;31;49mxy\x1b[0m"),
            ("unknown name", ("missing", "x"), "x"),
            ("AttrSpec", (AttrSpec("brown", "dark green"), "x"), "\x1b[0;33;42mx\x1b[0m"),
            ("layered", (urwid.LayeredAttr("bold", "red"), "x"), "\x1b[0;31;1;49mx\x1b[0m"),
            ("nested markup", ("red", ["a", ("bold", "b")]), "\x1b[0;31;49ma\x1b[0;31;1;49mb\x1b[0m"),
            ("control characters unchanged", ("red", "a\tb\nc\x1b[2J"), "\x1b[0;31;49ma\tb\nc\x1b[2J\x1b[0m"),
            ("bytes", ("red", b"x"), "\x1b[0;31;49mx\x1b[0m"),
            ("non-ASCII bytes", [("red", "\u00e9".encode()), b"x"], "\x1b[0;31;49m\u00e9\x1b[0mx"),
        ):
            palette = {key: value for key, value in self.palette.items() if key is not None}
            with self.subTest(name):
                self.assertEqual(expected, urwid.display.markup_to_ansi(markup, palette=palette, properties=terminal()))

    def test_fbterm_true_color(self) -> None:
        """Write a true color on fbterm as its own sequence for the nearest of 256 colors."""
        self.assertEqual(
            "\x1b[0;39;49m\x1b[1;208}x\x1b[0m",
            urwid.display.markup_to_ansi(
                (AttrSpec("#ff8000", "default", 2**24), "x"),
                properties=terminal(2**24, fbterm_colors=True),
            ),
        )

    def test_screen_palette(self) -> None:
        """Look the names up in the palette of a screen, with its layers, and refuse a palette given as well."""
        screen = urwid.display.raw.Screen()
        screen.register_palette([("red", "dark red", "default"), ("bold", "inherit,bold", "inherit")])
        markup = [("red", "a"), (urwid.LayeredAttr("bold", "red"), "b"), ("missing", "c")]

        self.assertEqual(
            "\x1b[0;31;49ma\x1b[0;31;1;49mb\x1b[0mc",
            urwid.display.markup_to_ansi(markup, screen=screen, properties=terminal()),
        )
        with self.assertRaises(TypeError):
            urwid.display.markup_to_ansi("x", palette={}, screen=screen)

    def test_none_entry_is_under_every_attribute(self) -> None:
        self.assertEqual(
            "\x1b[0;34;49ma\x1b[0;34;1;49mb\x1b[0m",
            urwid.display.markup_to_ansi(["a", ("bold", "b")], palette=self.palette, properties=terminal()),
        )

    def test_hyperlinks(self) -> None:
        link_a = AttrSpec("dark red", "default", hyperlink="https://a.example")
        link_b = AttrSpec("dark red", "default", hyperlink="https://b.example")
        markup = [(link_a, "a"), (link_a, "b"), (link_b, "c"), "d"]
        for name, hyperlinks, expected in (
            (
                "written",
                True,
                f"\x1b[0;31;49m{OPEN_A}ab{CLOSE}{OPEN_B}c\x1b[0m{CLOSE}d",
            ),
            ("left out", False, "\x1b[0;31;49mabc\x1b[0md"),
        ):
            with self.subTest(name):
                self.assertEqual(
                    expected, urwid.display.markup_to_ansi(markup, properties=terminal(hyperlinks=hyperlinks))
                )

    def test_round_trip(self) -> None:
        """Parse back to the attributes each run of the markup is drawn with."""
        palette = {key: value for key, value in self.palette.items() if key is not None}
        markup = ["a", ("red", "bc"), (urwid.LayeredAttr("bold", "red"), "d"), (AttrSpec("#f80", "#008", 256), "ef")]
        text = urwid.display.markup_to_ansi(markup, palette=palette, properties=terminal())
        red = AttrSpec("dark red", "default")
        self.assertEqual("abcdef", parse_ansi_text(text).text)
        self.assertEqual(
            [
                (drawn_key(DEFAULT), 1),
                (drawn_key(red), 2),
                (drawn_key(AttrSpec("dark red,bold", "default")), 1),
                (drawn_key(AttrSpec("#f80", "#008", 256)), 2),
            ],
            parsed_runs(text),
        )


class CanvasToAnsiTest(unittest.TestCase):
    """Tests for :func:`urwid.display.canvas_to_ansi`."""

    def setUp(self) -> None:
        # canvases are rendered in the target encoding, which otherwise follows the locale of the test run
        self.enterContext(set_temporary_encoding("utf-8"))
        self.screen = urwid.display.raw.Screen()
        self.screen.register_palette(
            [
                ("title", "light red,bold", "dark blue", "", "#f80,bold", "#008"),
                ("body", "dark green", "default"),
            ]
        )

    def drawn_runs(
        self,
        canvas: urwid.Canvas,
        colors: typing.Literal[1, 16, 88, 256, 16777216],
    ) -> list[tuple[tuple[typing.Any, ...], int]]:
        """Return the attribute runs the screen draws *canvas* with in *colors*, with one default cell per line end."""
        index = _ansi._ATTRSPEC_INDEX_BY_COLORS[colors]  # pylint: disable=protected-access
        runs: list[tuple[tuple[typing.Any, ...], int]] = []
        for row in canvas.content():
            for attr, _charset, run in row:
                drawn = self.screen._drawn_attr(attr, index, colors)  # pylint: disable=protected-access
                runs.append((drawn_key(drawn), len(run.decode("utf-8"))))
            runs.append((drawn_key(DEFAULT), 1))
        return merged(runs)

    def test_round_trip(self) -> None:
        """Parse back to the text of the canvas and the attributes the screen draws each cell with."""
        widget = urwid.LineBox(
            urwid.Columns([urwid.Text(("title", "ab")), urwid.Text(["x", ("body", "y")])]),
            title="T",
        )
        canvas = widget.render((12,))
        for colors in (16, 256, 2**24):
            with self.subTest(colors=colors):
                text = urwid.display.canvas_to_ansi(canvas, screen=self.screen, properties=terminal(), colors=colors)
                self.assertEqual("┌──── T ───┐\n│ab   xy   │\n└──────────┘\n", parse_ansi_text(text).text)
                self.assertEqual(self.drawn_runs(canvas, colors), parsed_runs(text))

    def test_colors_replace_the_properties(self) -> None:
        canvas = urwid.Text(("title", "x")).render((1,))
        for colors, expected in (
            (None, "\x1b[0;91;1;44mx\x1b[0m\n"),
            (16, "\x1b[0;91;1;44mx\x1b[0m\n"),
            (256, "\x1b[0;38;5;208;1;48;5;18mx\x1b[0m\n"),
            (1, "x\n"),
        ):
            with self.subTest(colors=colors):
                self.assertEqual(
                    expected,
                    urwid.display.canvas_to_ansi(canvas, screen=self.screen, properties=terminal(16), colors=colors),
                )

    def test_fbterm_true_color(self) -> None:
        """Draw true color on fbterm from the 256-color palette entry, in fbterm's own sequence."""
        canvas = urwid.Text(("title", "x")).render((1,))

        self.assertEqual(
            "\x1b[0;39;49;1m\x1b[1;208}\x1b[2;18}x\x1b[0m\n",
            urwid.display.canvas_to_ansi(
                canvas,
                screen=self.screen,
                properties=terminal(16, fbterm_colors=True),
                colors=2**24,
            ),
        )

    def test_invalid_colors(self) -> None:
        canvas = urwid.Text("x").render((1,))
        with self.assertRaises(ValueError):
            urwid.display.canvas_to_ansi(canvas, properties=terminal(), colors=8)  # type: ignore[arg-type]

    def test_without_screen(self) -> None:
        """Draw an AttrSpec run as it is, and a palette name with the default colors."""
        canvas = urwid.Text([(AttrSpec("brown", "dark green"), "a"), ("title", "b")]).render((2,))
        self.assertEqual("\x1b[0;33;42ma\x1b[0mb\n", urwid.display.canvas_to_ansi(canvas, properties=terminal()))

    def test_charsets(self) -> None:
        """Write DEC special graphics as Unicode, replace control characters, and keep "U" bytes unchanged."""
        raw = b"\x1b[1mR"
        canvas = urwid.TextCanvas(
            [b"q\x07" + raw + b"q"],
            [[("body", 2), ("body", len(raw)), ("body", 1)]],
            [[("0", 1), (None, 1), ("U", len(raw)), (None, 1)]],
            maxcol=4,
            check_width=False,
        )
        self.assertEqual(
            "\x1b[0;32;49m─?\x1b[1mR\x1b[0;32;49mq\x1b[0m\n",
            urwid.display.canvas_to_ansi(canvas, screen=self.screen, properties=terminal()),
        )

    def test_raw_bytes_inside_a_hyperlink(self) -> None:
        """Open the hyperlink again after bytes written unchanged, which may have closed it, and close it at the end."""
        link = AttrSpec("dark green", "default", hyperlink="https://a.example")
        raw = CLOSE.encode()
        canvas = urwid.TextCanvas(
            [b"a" + raw + b"b"],
            [[(link, 1), (link, len(raw)), (link, 1)]],
            [[(None, 1), ("U", len(raw)), (None, 1)]],
            maxcol=2,
            check_width=False,
        )
        self.assertEqual(
            f"\x1b[0;32;49m{OPEN_A}a{CLOSE}\x1b[0;32;49m{CLOSE}{OPEN_A}b{CLOSE}\x1b[0m\n",
            urwid.display.canvas_to_ansi(canvas, properties=terminal(hyperlinks=True)),
        )

    def test_non_utf8_encoding(self) -> None:
        """Decode the canvas bytes from the target encoding, DEC special graphics included."""
        with set_temporary_encoding("ascii"):
            canvas = urwid.LineBox(urwid.Text("é")).render((3,))
            self.assertEqual("┌─┐\n│?│\n└─┘\n", urwid.display.canvas_to_ansi(canvas, properties=terminal()))
