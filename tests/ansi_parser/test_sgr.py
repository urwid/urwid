from __future__ import annotations

import os
import typing
import unittest
from unittest import mock

import urwid.display.raw
from urwid.ansi_parser import (
    AnsiParser,
    SkippedOp,
    parse_ansi_line,
    parse_ansi_text,
    parse_sgr_parameters,
    sgi_params_to_attrspec,
    split_sgr_parameters,
)
from urwid.display import AttrSpec, Hyperlink, escape
from urwid.display._sgr import underline_color_parameter


class SgiParamsToAttrspecTest(unittest.TestCase):
    def test_basic_foreground(self) -> None:
        self.assertEqual(AttrSpec("dark red", "default"), sgi_params_to_attrspec([31], None))

    def test_basic_background(self) -> None:
        self.assertEqual(AttrSpec("default", "dark blue"), sgi_params_to_attrspec([44], None))

    def test_bright_aixterm_foreground(self) -> None:
        result = sgi_params_to_attrspec([91], None)
        self.assertEqual(AttrSpec("light red", "default", colors=16), result)

    def test_256_colour(self) -> None:
        result = sgi_params_to_attrspec([38, 5, 200], None)
        self.assertEqual(AttrSpec("#f0d", "default", colors=256), result)

    def test_truecolour(self) -> None:
        result = sgi_params_to_attrspec([38, 2, 10, 20, 30], None)
        expected = AttrSpec("#0a141e", "default", colors=2**24)
        self.assertEqual(expected, result)

    def test_underline_color_and_style(self) -> None:
        """Set the underline color (SGR 58, whose arguments are no SGR codes of their own) and the underline style.

        SGR 21 is a double underline, as ECMA-48 defines it, and SGR 59 draws the underline in the text color.
        """
        for params, unset_color, expected in (
            ([58, 5, 196], "default", AttrSpec("default", "default", 256, underline_color="h196")),
            ([58, 2, 9, 4, 7], "default", AttrSpec("default", "default", 2**24, underline_color="#090407")),
            (
                [1, 58, 5, 5, 3],
                "default",
                AttrSpec("default,bold,italics", "default", 16, underline_color="dark magenta"),
            ),
            ([(4, 3)], "default", AttrSpec("default,curly underline", "default")),
            ([21], "default", AttrSpec("default,double underline", "default")),
            ([(4, 5), (4, 0)], "default", None),
            ([58, 5, 1, 59], "default", None),
            ([58, 5, 1, 59], "inherit", AttrSpec("inherit", "inherit", 16, underline_color="default")),
            ([(4, 2), 58, 5, 1, 0], "default", None),
            # groups parse_sgr_parameters would have dropped, given by the caller, are ignored
            ([(4, 7)], "default", None),
            ([(4, 3, 1)], "default", None),
            ([(1, 9)], "default", None),
            ([(58, 5)], "default", None),
            ([(38, 5)], "default", None),
            ([(48, 2, 1)], "default", None),
        ):
            with self.subTest(params=params, unset_color=unset_color):
                self.assertEqual(expected, sgi_params_to_attrspec(params, None, unset_color=unset_color))

    def test_underline_style_and_color_carry_over(self) -> None:
        """Keep the style and the color of the previous underline through other SGR codes."""
        previous = AttrSpec("default,dotted underline", "default", underline_color="h196")
        self.assertEqual(
            AttrSpec("default,bold,dotted underline", "default", underline_color="h196"),
            sgi_params_to_attrspec([1], previous),
        )

    def test_parse_sgr_parameters(self) -> None:
        """Keep sub-parameter groups as one code each, an empty parameter as 0, and drop other groups."""
        for body, expected in (
            ("", [(0,)]),
            (";1;", [(0,), (1,), (0,)]),
            ("38:5:196", [(38, 5, 196)]),
            ("48:2:1:2:3", [(48, 2, 1, 2, 3)]),
            ("58:2:7:1:2:3", [(58, 2, 1, 2, 3)]),
            ("38:2::1:2:3", [(38, 2, 1, 2, 3)]),
            ("4:0;4:1;4:5", [(4, 0), (4, 1), (4, 5)]),
            ("4:6;38:5;38:2:1:2;7:1;1", [(1,)]),
            ("38;5;11;4:3", [(38, 5, 11), (4, 3)]),
        ):
            with self.subTest(body=body):
                self.assertEqual(expected, parse_sgr_parameters(body))

    def test_split_sgr_parameters(self) -> None:
        """Keep an extended color with its arguments, and a color cut short or of an unknown model as codes alone."""
        for params, expected in (
            ([1, 38, 5, 11, 0], [(1,), (38, 5, 11), (0,)]),
            ([58, 2, 1, 2, 3, 4], [(58, 2, 1, 2, 3), (4,)]),
            ([38, 5], [(38,), (5,)]),
            ([48, 2, 1, 2], [(48,), (2,), (1,), (2,)]),
            ([38, 7, 1], [(38,), (7,), (1,)]),
        ):
            with self.subTest(params=params):
                self.assertEqual(expected, split_sgr_parameters(params))

    def test_bold_set_and_unset(self) -> None:
        bold = sgi_params_to_attrspec([1], None)
        self.assertTrue(bold.bold)
        unbold = sgi_params_to_attrspec([22], bold)
        self.assertFalse(unbold.bold if unbold else False)

    def test_underline_blink_standout(self) -> None:
        result = sgi_params_to_attrspec([4, 5, 7], None)
        self.assertTrue(result.underline)
        self.assertTrue(result.blink)
        self.assertTrue(result.standout)
        unset = sgi_params_to_attrspec([24, 25, 27], result)
        self.assertFalse(unset.underline if unset else False)
        self.assertFalse(unset.blink if unset else False)
        self.assertFalse(unset.standout if unset else False)

    def test_reset(self) -> None:
        coloured = sgi_params_to_attrspec([31, 1], None)
        self.assertIsNotNone(coloured)
        reset = sgi_params_to_attrspec([0], coloured)
        self.assertIsNone(reset)

    def test_default_default_is_none(self) -> None:
        """Return no attribute for default colors, also after a reset of a setting that was never set."""
        for params in ([39, 49], [22], [23], [29]):
            with self.subTest(params=params):
                self.assertIsNone(sgi_params_to_attrspec(params, None))

    def test_never_raises_on_charset_codes(self) -> None:
        # SGR 10/11/12 toggle vterm-only charset/display-control state;
        # sgi_params_to_attrspec must not raise and must simply ignore them
        result = sgi_params_to_attrspec([10], None)
        self.assertIsNone(result)
        result = sgi_params_to_attrspec([31, 11], None)
        self.assertEqual(AttrSpec("dark red", "default"), result)

    def test_extended_color_value_zero_is_no_reset(self) -> None:
        """Keep the settings and the other color when an extended color ends in a 0, and reset on a final SGR 0."""
        previous = sgi_params_to_attrspec([1, 44], None)
        for params, expected in (
            ([38, 5, 0], AttrSpec("h0,bold", "dark blue", 256)),
            ([38, 2, 1, 2, 0], AttrSpec("#010200,bold", "dark blue", 16777216)),
            ([1, 0], None),
            ([38, 5, 1, 0], None),
            ([38, 2, 1, 2, 3, 0], None),
        ):
            with self.subTest(params=params):
                self.assertEqual(expected, sgi_params_to_attrspec(params, previous))

    def test_bold_without_brightening(self) -> None:
        """Keep bold a setting of its own, apart from the brightness of the foreground, without bright_is_bold."""
        for steps, expected in (
            ([[31, 1]], AttrSpec("dark red,bold", "inherit")),
            ([[1, 31], [4]], AttrSpec("dark red,bold,underline", "inherit")),
            ([[91, 1]], AttrSpec("light red,bold", "inherit")),
            ([[91, 1], [22]], AttrSpec("light red,no-bold,no-faint", "inherit")),
        ):
            with self.subTest(steps=steps):
                attr = None
                for params in steps:
                    attr = sgi_params_to_attrspec(params, attr, unset_color="inherit", bright_is_bold=False)
                self.assertEqual(expected, attr)

    def test_color_mode_is_that_of_the_colors_left(self) -> None:
        """Brighten a bold SGR 30-37 color beside any other color, and keep basic colors basic, as in xterm.

        The colors in effect decide, not a color replaced or reset.
        """
        for steps, expected in (
            ([[38, 5, 208, 1, 31]], AttrSpec("light red,bold", "default")),
            ([[38, 2, 1, 2, 3, 1, 31]], AttrSpec("light red,bold", "default")),
            ([[38, 5, 208], [1, 31]], AttrSpec("light red,bold", "default")),
            ([[48, 5, 70], [31], [49], [1]], AttrSpec("light red,bold", "default")),
            ([[31, 48, 5, 146]], AttrSpec("dark red", "h146", 256)),
            ([[38, 5, 1, 1]], AttrSpec("h1,bold", "default", 256)),
            ([[38, 5, 2, 1, 48, 5, 93]], AttrSpec("h2,bold", "h93", 256)),
            ([[32, 1, 48, 5, 93]], AttrSpec("light green,bold", "h93", 256)),
            ([[32, 1, 48, 2, 1, 2, 3]], AttrSpec("light green,bold", "#010203", 2**24)),
            ([[32, 1, (58, 5, 200)]], AttrSpec("light green,bold", "default", underline_color="h200")),
            ([[32, 1, 48, 5, 93], [22]], AttrSpec("dark green", "h93", 256)),
        ):
            with self.subTest(steps=steps):
                attr = None
                for params in steps:
                    attr = sgi_params_to_attrspec(params, attr)
                self.assertEqual(expected, attr)

    def test_palette_entries_beside_true_color_keep_their_slots(self) -> None:
        for label, steps in (
            ("one sequence", [[38, 5, 196, (58, 5, 46), 48, 2, 1, 2, 3]]),
            ("successive sequences", [[48, 2, 1, 2, 3], [38, 5, 196], [(58, 5, 46)]]),
        ):
            with self.subTest(label):
                attr = None
                for params in steps:
                    attr = sgi_params_to_attrspec(params, attr)
                assert attr is not None
                self.assertEqual(
                    (True, 196, (1, 2, 3), "58:5:46"),
                    (
                        attr.foreground_high,
                        attr.foreground_number,
                        attr.get_rgb_values()[3:],
                        underline_color_parameter(attr),
                    ),
                )

    def test_88_color_previous_keeps_its_colors(self) -> None:
        """An 88-color entry of the previous attribute is its own color, not the 256-color entry of that number."""
        attr = sgi_params_to_attrspec([1], AttrSpec("h50", "h17", 88))
        assert attr is not None
        self.assertEqual((205, 0, 205, 0, 0, 139), attr.get_rgb_values())
        self.assertTrue(attr.bold)

    def test_applied_on_top_of_previous(self) -> None:
        """Apply each step of SGR parameters on top of the attribute the steps before it produced.

        Cases by unset_color:

        - 'default': a color keeps its own depth and brightness, and a setting stays, when other parameters change.
        - 'inherit': unset colors and settings are left to the enclosing attribute.
          SGR 22, 23 and 29 are kept as 'no-' settings, and SGR 0 clears everything.
        """
        for label, unset_color, steps, expected in (
            (
                "default: 256-color foreground beside a true-color background",
                "default",
                [[38, 5, 100, 48, 2, 1, 2, 3]],
                AttrSpec("h100", "#010203", colors=2**24),
            ),
            (
                "default: 256-color foreground and underline beside a true-color background",
                "default",
                [[38, 5, 196, (58, 5, 46), 48, 2, 1, 2, 3]],
                AttrSpec("h196", "#010203", colors=2**24, underline_color="h46"),
            ),
            (
                "default: 256-color foreground and underline in sequences after a true-color background",
                "default",
                [[48, 2, 1, 2, 3], [38, 5, 196], [(58, 5, 46)]],
                AttrSpec("h196", "#010203", colors=2**24, underline_color="h46"),
            ),
            (
                "default: basic foreground beside a true-color background",
                "default",
                [[48, 2, 1, 2, 3, 31]],
                AttrSpec("dark red", "#010203", colors=2**24),
            ),
            (
                "default: basic foreground after a true-color background",
                "default",
                [[48, 2, 1, 2, 3], [31]],
                AttrSpec("dark red", "#010203", colors=2**24),
            ),
            (
                "default: 256-color foreground after a true-color background",
                "default",
                [[48, 2, 1, 2, 3], [38, 5, 100]],
                AttrSpec("h100", "#010203", colors=2**24),
            ),
            (
                "default: bright foreground keeps its brightness",
                "default",
                [[91], [4]],
                AttrSpec("light red,underline", "default"),
            ),
            (
                "default: bright background keeps its brightness",
                "default",
                [[101], [4]],
                AttrSpec("default,underline", "light red"),
            ),
            (
                "default: bold brightening stays while bold",
                "default",
                [[1, 31], [4]],
                AttrSpec("light red,bold,underline", "default"),
            ),
            ("default: bold brightening goes with bold", "default", [[1, 31], [22]], AttrSpec("dark red", "default")),
            (
                "default: SGR 91 stays bright when bold ends",
                "default",
                [[91, 1], [22]],
                AttrSpec("light red", "default"),
            ),
            (
                "default: SGR 92 stays bright beside a later palette background",
                "default",
                [[92, 1], [48, 5, 93]],
                AttrSpec("light green,bold", "h93"),
            ),
            ("default: italics kept across a color", "default", [[3], [31]], AttrSpec("dark red,italics", "default")),
            (
                "default: strikethrough kept across a color",
                "default",
                [[9], [31]],
                AttrSpec("dark red,strikethrough", "default"),
            ),
            ("inherit: foreground only", "inherit", [[31]], AttrSpec("dark red", "inherit")),
            ("inherit: SGR 39 resets the foreground", "inherit", [[31, 44], [39]], AttrSpec("inherit", "dark blue")),
            ("inherit: SGR 0 resets everything", "inherit", [[31, 44], [0]], None),
            (
                "inherit: SGR 22 turns bold off",
                "inherit",
                [[31, 1], [22]],
                AttrSpec("dark red,no-bold,no-faint", "inherit"),
            ),
            (
                "inherit: SGR 91 stays bright when bold ends",
                "inherit",
                [[91, 1], [22]],
                AttrSpec("light red,no-bold,no-faint", "inherit"),
            ),
            (
                "inherit: SGR 1 turns bold on again",
                "inherit",
                [[31, 1], [22], [1]],
                AttrSpec("light red,bold,no-faint", "inherit"),
            ),
            ("inherit: SGR 0 clears a reset", "inherit", [[22], [0]], None),
            (
                "inherit: a reset survives explicit colors",
                "inherit",
                [[22], [31, 41], [39, 49]],
                AttrSpec("inherit,no-bold,no-faint", "inherit"),
            ),
            ("inherit: SGR 3 italics", "inherit", [[3]], AttrSpec("inherit,italics", "inherit")),
            (
                "inherit: italics kept across colors",
                "inherit",
                [[3], [31, 44]],
                AttrSpec("dark red,italics", "dark blue"),
            ),
            ("inherit: SGR 23 turns italics off", "inherit", [[3], [23]], AttrSpec("inherit,no-italics", "inherit")),
            ("inherit: italics on again", "inherit", [[3], [23], [3]], AttrSpec("inherit,italics", "inherit")),
            ("inherit: SGR 9 strikethrough", "inherit", [[9]], AttrSpec("inherit,strikethrough", "inherit")),
            (
                "inherit: strikethrough kept across colors",
                "inherit",
                [[9], [31, 44]],
                AttrSpec("dark red,strikethrough", "dark blue"),
            ),
            (
                "inherit: SGR 29 turns strikethrough off",
                "inherit",
                [[9], [29]],
                AttrSpec("inherit,no-strikethrough", "inherit"),
            ),
            (
                "inherit: strikethrough on again",
                "inherit",
                [[9], [29], [9]],
                AttrSpec("inherit,strikethrough", "inherit"),
            ),
            (
                "inherit: overline kept across colors",
                "inherit",
                [[53], [31, 44]],
                AttrSpec("dark red,overline", "dark blue"),
            ),
            ("inherit: SGR 55 turns overline off", "inherit", [[53], [55]], AttrSpec("inherit,no-overline", "inherit")),
        ):
            with self.subTest(label):
                attr = None
                for params in steps:
                    attr = sgi_params_to_attrspec(params, attr, unset_color=unset_color)
                self.assertEqual(expected, attr)


class RawDisplayRoundTripTest(unittest.TestCase):
    """Parse back what the raw display writes for each attribute and character set it draws."""

    def _screen(
        self,
        *,
        colors: typing.Literal[16, 88, 256, 16777216],
        bright_is_bold: bool = False,
        term: str = "xterm",
    ) -> urwid.display.raw.Screen:
        # the properties detected from TERM follow term, rather than the TERM of the host running the test
        with mock.patch.dict(os.environ, {"TERM": term}):
            screen = urwid.display.raw.Screen()
        screen.set_terminal_properties(colors=colors, bright_is_bold=bright_is_bold, hyperlinks=True)
        return screen

    def _drawn(self, screen: urwid.display.raw.Screen, attr: AttrSpec) -> str:
        """Return the text the raw display writes for "x" drawn with *attr*."""
        # the escape draw_screen() writes for an attribute, without the cursor and line-erase sequences around it
        return f"{screen._attr_to_escape(attr)}x"  # pylint: disable=protected-access

    def _round_trip(self, screen: urwid.display.raw.Screen, fg: str, bg: str) -> AttrSpec | None:
        line = parse_ansi_text(self._drawn(screen, screen.AttrSpec(fg, bg)))
        self.assertEqual("x", line.text)
        self.assertEqual([], line.skipped)
        return line.last_attr

    def test_attributes(self) -> None:
        """Parse each color and setting back as drawn, with the terminal default colors left to the enclosing widget."""
        basic = (
            ("dark red", "dark blue"),
            ("light red", "dark blue"),
            ("dark red,bold", "default"),
            ("yellow", "light gray"),
            ("black", "light blue"),
            *(
                (f"default,{setting}", "default")
                for setting in (
                    "bold",
                    "faint",
                    "italics",
                    "underline",
                    "blink",
                    "standout",
                    "strikethrough",
                    "overline",
                )
            ),
        )
        for screen, cases in (
            (self._screen(colors=16), basic),
            (self._screen(colors=256), (*basic, ("#f80", "#008"), ("h123", "h45"))),
            (self._screen(colors=16777216), (*basic, ("#123456", "#abcdef"))),
        ):
            for fg, bg in cases:
                with self.subTest(colors=screen.colors, fg=fg, bg=bg):
                    expected = AttrSpec(
                        fg.replace("default", "inherit"),
                        bg.replace("default", "inherit"),
                        screen.colors,
                    )
                    attr = self._round_trip(screen, fg, bg)
                    self.assertEqual(expected.foreground, attr.foreground if attr else "inherit")
                    self.assertEqual(expected.background, attr.background if attr else "inherit")

    def test_hyperlink(self) -> None:
        """Parse an OSC 8 hyperlink back with the colors drawn before it."""
        screen = self._screen(colors=256)
        link = Hyperlink("https://urwid.org", id="home")
        line = parse_ansi_text(self._drawn(screen, screen.AttrSpec("dark red", "default", hyperlink=link)))
        self.assertEqual(AttrSpec("dark red", "inherit", hyperlink=link), line.last_attr)

    def test_fbterm_colors(self) -> None:
        """Parse fbterm's colors back as the 256-color palette entries drawn."""
        screen = self._screen(colors=256, term="fbterm")
        for fg, bg in (("dark red", "dark blue"), ("yellow", "light gray"), ("#f80", "#008")):
            with self.subTest(fg=fg, bg=bg):
                drawn = screen.AttrSpec(fg, bg)
                attr = self._round_trip(screen, fg, bg)
                self.assertEqual(AttrSpec(f"h{drawn.foreground_number}", f"h{drawn.background_number}", 256), attr)

    def test_ambiguous_attributes(self) -> None:
        """Parse an escape that two attributes share as the one it most commonly means elsewhere."""
        # a terminal that draws bold text in bright colors gets bright colors as bold
        screen = self._screen(colors=16, bright_is_bold=True)
        self.assertEqual(AttrSpec("dark red,bold", "inherit"), self._round_trip(screen, "light red", "default"))
        # the Linux console draws blink as a bright background
        screen = self._screen(colors=16)
        screen.bg_bright_is_blink = True
        self.assertEqual(AttrSpec("dark red,blink", "dark blue"), self._round_trip(screen, "dark red", "light blue"))
        # an 88-color index is read as the 256-color index of the same number
        screen = self._screen(colors=88)
        self.assertEqual(AttrSpec("h68", "h17", 256), self._round_trip(screen, "#f80", "#008"))

    def test_dec_special_graphics(self) -> None:
        """Draw the characters the raw display shifts in as DEC Special Graphics, as the terminal shows them."""
        drawn = escape.DEC_SPECIAL_CHARS.translate(escape.DEC_SPECIAL_CHARMAP)
        for designation in ("", escape.DESIGNATE_G1_SPECIAL):
            with self.subTest(designation=designation):
                line = parse_ansi_text(f"{designation}a{drawn}b")
                self.assertEqual(f"a{escape.DEC_SPECIAL_CHARS}b", line.text)
                self.assertEqual([], line.skipped)

    def test_charset_designation(self) -> None:
        """Draw ASCII again once G1 is designated ASCII, and DEC Special Graphics once G0 is designated it."""
        for text, expected in (
            ("\x1b)B\x0eq\x0f-q", "q-q"),
            ("q\x1b(0q\x1b(Bq", "q\u2500q"),
        ):
            with self.subTest(text=text):
                line = parse_ansi_text(text)
                self.assertEqual(expected, line.text)
                self.assertEqual([], line.skipped)

    def test_unsupported_charset_designation(self) -> None:
        """Draw an unsupported character set as ASCII and record its designation as skipped."""
        for designation in ("\x1b(A", "\x1b)U", "\x1b(["):
            with self.subTest(designation=designation):
                # the designated slot is selected with SI for G0 and SO for G1, both set to DEC Special Graphics first
                shift = "\x0e" if designation.startswith("\x1b)") else "\x0f"
                line = parse_ansi_text(f"\x1b(0\x1b)0{designation}{shift}q")
                self.assertEqual("q", line.text)
                self.assertEqual(
                    [
                        SkippedOp(
                            "terminal-setting", designation, "unsupported character set designation, drawn as ASCII"
                        )
                    ],
                    line.skipped,
                )

    def test_charset_state_within_one_parser(self) -> None:
        """Keep the selected character set across lines and feed() calls, and drop a designation CAN aborts."""
        lines = parse_ansi_line("\x0eq\nq\x0f\nq")
        self.assertEqual(["\u2500", "\u2500", "q"], [line.text for line in lines])

        for chunks in (("\x1b(0", "q"), ("\x0e", "q"), ("\x1b(", "0q")):
            with self.subTest(chunks=chunks):
                parser = AnsiParser()
                for chunk in chunks:
                    parser.feed(chunk)
                self.assertEqual("\u2500", parser.finalize()[0].text)

        line = parse_ansi_text("\x1b(\x180q")
        self.assertEqual("0q", line.text)

    def test_terminal_reset_selects_ascii(self) -> None:
        """Designate US ASCII to G0 and G1 and select G0 on a terminal reset, keeping the SGR state."""
        # G1 is designated DEC Special Graphics again after the reset, so the text stays ASCII only with G0 selected
        line = parse_ansi_text("\x1b(0\x1b)0\x0e\x1b[31mq\x1bcq\x1b)0q")
        self.assertEqual("\u2500qq", line.text)
        self.assertEqual([(AttrSpec("dark red", "inherit"), 3)], line.attrib)
        self.assertEqual(["terminal-setting"], [op.kind for op in line.skipped])
        self.assertEqual("\u2500q", parse_ansi_text("\x1b)0\x0eq\x1bc\x0eq").text)

    def test_fbterm_color_keeps_other_attributes(self) -> None:
        """Keep the settings and the hyperlink in effect when an fbterm color is set, and read an empty index as 0."""
        link = Hyperlink("https://urwid.org")
        line = parse_ansi_text("\x1b]8;;https://urwid.org\x1b\\\x1b[1;31m\x1b[2;4}x\x1b[1;}y")
        self.assertEqual(
            [
                (AttrSpec("dark red,bold", "h4", 256, hyperlink=link), 1),
                (AttrSpec("h0,bold", "h4", 256, hyperlink=link), 1),
            ],
            line.attrib,
        )
        self.assertEqual("terminal-setting", parse_ansi_line("\x1b[;3}")[0].skipped[0].kind)


if __name__ == "__main__":
    unittest.main()
