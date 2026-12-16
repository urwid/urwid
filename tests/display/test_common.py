from __future__ import annotations

import copy
import typing
import unittest

from tests.util import StartRecordingScreen
from urwid import LayeredAttr, signals
from urwid import util as urwid_util
from urwid.display import common
from urwid.display.common import (
    NO_HYPERLINK,
    AttrSpec,
    AttrSpecError,
    Hyperlink,
    PixelMouseEvent,
    _browser_href,
    _depth,
    attr_spec_to_css,
)
from urwid.testing import ScriptedScreen

if typing.TYPE_CHECKING:
    from collections.abc import Hashable


class HyperlinkTest(unittest.TestCase):
    """Tests for the Hyperlink value type and the scheme check of the HTML-producing screens."""

    def test_rejected_values(self) -> None:
        for name, uri, link_id in (
            ("non-ASCII URI", "https://urwid.org/\u00e9", ""),
            ("escape in URI", "https://urwid.org/\x1b]8;;\x1b\\", ""),
            ("DEL in URI", "https://urwid.org/\x7f", ""),
            ("newline in id", "https://urwid.org", "a\nb"),
            ("colon in id", "https://urwid.org", "a:b"),
            ("semicolon in id", "https://urwid.org", "a;b"),
            ("URI too long", "https://urwid.org/" + "a" * 2066, ""),
            ("id too long", "https://urwid.org", "a" * 251),
            ("id without URI", "", "x"),
        ):
            with self.subTest(name), self.assertRaises(ValueError):
                Hyperlink(uri, id=link_id)

    def test_accepted_values(self) -> None:
        self.assertEqual(2083, len(Hyperlink("https://urwid.org/" + "a" * 2065).uri))
        self.assertEqual(250, len(Hyperlink("https://urwid.org", id="a" * 250).id))
        self.assertEqual(NO_HYPERLINK, Hyperlink(""))

    def test_browser_href(self) -> None:
        for uri, expected in (
            (" javascript:alert(1)", None),
            ("JaVaScRiPt:alert(1)", None),
            ("data:text/html,<script>alert(1)</script>", None),
            ("vbscript:msgbox(1)", None),
            ("blob:https://urwid.org/1", None),
            ("ftp://urwid.org/file", None),
            ("urwid.org", None),
            ("", None),
            (" https://urwid.org/?q=javascript:x ", "https://urwid.org/?q=javascript:x"),
            ("MAILTO:a@b", "MAILTO:a@b"),
            ("sftp://urwid.org/file", "sftp://urwid.org/file"),
            ("file:///tmp/a.txt", "file:///tmp/a.txt"),
        ):
            with self.subTest(uri):
                self.assertEqual(expected, _browser_href(Hyperlink(uri)))


class PixelMouseEventTest(unittest.TestCase):
    def test_is_the_four_tuple_of_a_mouse_event(self):
        event = PixelMouseEvent("mouse press", 1, 3, 2, pixel_offset=(4, 7))

        event_name, button, col, row = event
        self.assertEqual(("mouse press", 1, 3, 2), (event_name, button, col, row))
        self.assertEqual(("mouse press", 1, 3, 2), event)
        self.assertTrue(urwid_util.is_mouse_event(event))

    def test_copy_keeps_the_offset(self):
        event = PixelMouseEvent("mouse drag", 1, 0, 5, pixel_offset=(0, 12))
        for copy_function in (copy.copy, copy.deepcopy):
            with self.subTest(copy_function.__name__):
                clone = copy_function(event)
                self.assertEqual((event, (0, 12)), (clone, clone.pixel_offset))
                self.assertIsInstance(clone, PixelMouseEvent)


class AttrSpecToCssTest(unittest.TestCase):
    """Tests for common.attr_spec_to_css, which translates an AttrSpec into the inline CSS
    shared by the web and html_fragment display modules -- their equivalent of raw_display's
    _attrspec_to_escape.
    """

    def test_default_colours_fall_back_to_black_on_light_gray(self) -> None:
        fg, bg, extra = attr_spec_to_css(AttrSpec("default", "default"))

        self.assertEqual("#000000", fg)
        self.assertEqual("#e5e5e5", bg)
        self.assertEqual("", extra)

    def test_named_colours_render_as_hex(self) -> None:
        fg, bg, extra = attr_spec_to_css(AttrSpec("white", "black"))

        self.assertEqual("#ffffff", fg)
        self.assertEqual("#000000", bg)
        self.assertEqual("", extra)

    def test_high_colour_renders_exact_rgb(self) -> None:
        fg, bg, _extra = attr_spec_to_css(AttrSpec("#76b900", "#000000", colors=16777216))

        self.assertEqual("#76b900", fg)
        self.assertEqual("#000000", bg)

    def test_basic_colour_beside_true_colour_renders_its_palette_rgb(self) -> None:
        for aspec, expected in (
            (AttrSpec("dark red", "#010203", colors=16777216), ("#cd0000", "#010203")),
            (AttrSpec("#010203", "dark blue", colors=16777216), ("#010203", "#0000ee")),
        ):
            with self.subTest(aspec=aspec):
                fg, bg, _extra = attr_spec_to_css(aspec)

                self.assertEqual(expected, (fg, bg))

    def test_standout_swaps_foreground_and_background(self) -> None:
        fg, bg, _extra = attr_spec_to_css(AttrSpec("white,standout", "black"))

        self.assertEqual("#000000", fg)
        self.assertEqual("#ffffff", bg)

    def test_all_attributes_combine_into_one_style(self) -> None:
        aspec = AttrSpec("white,bold,italics,underline,blink,strikethrough,faint,overline", "black")
        fg, bg, extra = attr_spec_to_css(aspec)

        self.assertIn(";text-decoration:underline overline line-through", extra)
        self.assertIn(";font-weight:bold", extra)
        self.assertIn(";font-style:italic", extra)
        self.assertIn(";animation:urwid-blink 1s step-start infinite", extra)
        self.assertEqual(("#808080", "#000000"), (fg, bg))

    def test_faint_dims_the_text_and_not_the_background(self) -> None:
        """A faint text color is half-way to the drawn background, which keeps its color."""
        for description, aspec, expected in (
            ("on black", AttrSpec("white,faint", "black"), ("#808080", "#000000")),
            ("true color", AttrSpec("#ff0000,faint", "#000000", 2**24), ("#800000", "#000000")),
            ("default colors", AttrSpec("default,faint", "default"), ("#737373", "#e5e5e5")),
            ("standout swaps first", AttrSpec("white,faint,standout", "black"), ("#808080", "#ffffff")),
        ):
            with self.subTest(description):
                fg, bg, extra = attr_spec_to_css(aspec)

                self.assertEqual(expected, (fg, bg))
                self.assertNotIn("opacity", extra)

    def test_faint_dims_an_explicit_underline_color_with_the_text(self) -> None:
        """An underline color is dimmed toward the background as the text is; without faint it is kept."""
        for faint, line in ((",faint", "#800000"), ("", "#ff0000")):
            with self.subTest(faint=bool(faint)):
                aspec = AttrSpec(f"white,underline{faint}", "black", 2**24, underline_color="#ff0000")

                _fg, _bg, extra = attr_spec_to_css(aspec)

                self.assertIn(f";text-decoration-color:{line}", extra)

    def test_underline_alone_has_no_line_through(self) -> None:
        _fg, _bg, extra = attr_spec_to_css(AttrSpec("white,underline", "black"))

        self.assertEqual(";text-decoration:underline", extra)

    def test_underline_style_and_color(self) -> None:
        """Draw the underline style and color as the text-decoration style and color."""
        for aspec, expected in (
            (AttrSpec("white,curly underline", "black"), ";text-decoration:underline;text-decoration-style:wavy"),
            (AttrSpec("white,double underline", "black"), ";text-decoration:underline;text-decoration-style:double"),
            (
                AttrSpec("white,underline", "black", underline_color="light red"),
                ";text-decoration:underline;text-decoration-color:#ff0000",
            ),
            (AttrSpec("white,underline", "black", underline_color="default"), ";text-decoration:underline"),
            (AttrSpec("white", "black", underline_color="light red"), ""),
        ):
            with self.subTest(aspec=aspec):
                self.assertEqual(expected, attr_spec_to_css(aspec)[2])

    def test_no_attributes_gives_empty_extra(self) -> None:
        _fg, _bg, extra = attr_spec_to_css(AttrSpec("white", "black"))

        self.assertEqual("", extra)

    def test_hyperlinks_share_the_cache_entry_of_their_style(self) -> None:
        common._style_to_css.cache_clear()
        expected = attr_spec_to_css(AttrSpec("white", "black"))

        for number in range(10):
            self.assertEqual(expected, attr_spec_to_css(AttrSpec("white", "black", hyperlink=f"https://a.b/{number}")))
        self.assertEqual(1, common._style_to_css.cache_info().currsize)


class AttrSpecRgbTest(unittest.TestCase):
    """The red, green and blue values of the 256 colors."""

    def test_gray_ramp_is_xterms(self) -> None:
        """Give the gray ramp 232 to 255 xterm's values, 8 plus 10 per step."""
        for number in range(232, 256):
            with self.subTest(number=number):
                gray = 8 + 10 * (number - 232)
                self.assertEqual((gray, gray, gray), AttrSpec(f"h{number:d}", "default").get_rgb_values()[:3])


class AttrSpecInheritTest(unittest.TestCase):
    """Tests for the 'inherit' color of AttrSpec and AttrSpec.layered_over."""

    def test_inherit_is_parsed_and_round_trips(self) -> None:
        spec = AttrSpec("inherit,bold", "inherit")

        self.assertTrue(spec.foreground_inherit)
        self.assertTrue(spec.background_inherit)
        self.assertTrue(spec.bold)
        self.assertEqual(1, spec.colors)
        self.assertEqual((None,) * 6, spec.get_rgb_values())
        self.assertEqual("AttrSpec('inherit,bold', 'inherit')", repr(spec))
        self.assertEqual(spec, AttrSpec("inherit", "inherit").copy_modified(fg="inherit,bold"))
        self.assertEqual(spec, spec.copy_modified())

    def test_inherit_differs_from_default(self) -> None:
        inherit, default = AttrSpec("inherit", "inherit"), AttrSpec("default", "default")

        self.assertNotEqual(default, inherit)
        self.assertNotEqual(hash(default), hash(inherit))
        self.assertFalse(default.foreground_inherit)
        self.assertFalse(AttrSpec("bold", "").background_inherit)

    def test_setting_parsing(self) -> None:
        """Keep 'no-' settings in the attribute, as a terminal keeps them, and refuse contradicting settings."""
        for foreground, background, expected in (
            ("inherit,no-underline,bold", "inherit", "inherit,bold,no-underline"),
            ("dark red,no-bold", "dark blue", "dark red,no-bold"),
        ):
            with self.subTest(foreground):
                self.assertEqual(expected, AttrSpec(foreground, background).foreground)
        self.assertNotEqual(AttrSpec("dark red", "dark blue"), AttrSpec("dark red,no-bold", "dark blue"))
        for foreground in ("bold,no-bold", "no-bold,no-bold"):
            with self.subTest(foreground), self.assertRaises(AttrSpecError):
                AttrSpec(foreground, "inherit")

    def test_copy_modified_adds_a_color(self) -> None:
        for name, spec, changes, expected in (
            (
                "default gets a background",
                AttrSpec("default", "default"),
                {"bg": "dark blue"},
                AttrSpec("default", "dark blue"),
            ),
            ("inherit gets a high color", AttrSpec("inherit", "inherit"), {"fg": "#fea"}, AttrSpec("#fea", "inherit")),
            ("88 colors kept", AttrSpec("inherit", "inherit", 88), {"fg": "#fea"}, AttrSpec("#fea", "inherit", 88)),
            (
                "basic colors get a background",
                AttrSpec("dark red", "dark blue", 16),
                {"bg": "brown"},
                AttrSpec("dark red", "brown"),
            ),
        ):
            with self.subTest(name):
                self.assertEqual(expected, spec.copy_modified(**changes))

    def test_defaults_to_inherit(self) -> None:
        self.assertEqual(AttrSpec("inherit", "inherit"), AttrSpec())

    def test_hyperlink_is_part_of_the_value(self) -> None:
        plain = AttrSpec("dark red", "default")
        linked = AttrSpec("dark red", "default", hyperlink="https://urwid.org")
        same = AttrSpec("dark red", "default", hyperlink=Hyperlink("https://urwid.org"))

        self.assertEqual(Hyperlink("https://urwid.org"), linked.hyperlink)
        self.assertIsNone(plain.hyperlink)
        self.assertEqual(same, linked)
        self.assertEqual(hash(same), hash(linked))
        self.assertNotEqual(plain, linked)
        self.assertNotEqual(hash(plain), hash(linked))
        self.assertNotEqual(linked, AttrSpec("dark red", "default", hyperlink=NO_HYPERLINK))
        self.assertEqual(
            "AttrSpec('dark red', 'default', hyperlink=Hyperlink(uri='https://urwid.org', id='x'))",
            repr(plain.copy_modified(hyperlink=Hyperlink("https://urwid.org", id="x"))),
        )
        self.assertIs(plain, plain.style_only())
        self.assertEqual(plain, linked.style_only())
        with self.assertRaises(ValueError):
            AttrSpec(hyperlink="https://urwid.org/\x1b")

    def test_copy_modified_hyperlink(self) -> None:
        linked = AttrSpec("dark red", "inherit", hyperlink="https://urwid.org")

        for name, changes, expected in (
            ("kept", {"bg": "dark blue"}, AttrSpec("dark red", "dark blue", hyperlink="https://urwid.org")),
            ("replaced", {"hyperlink": "https://a.b"}, AttrSpec("dark red", "inherit", hyperlink="https://a.b")),
            ("explicit off", {"hyperlink": NO_HYPERLINK}, AttrSpec("dark red", "inherit", hyperlink=NO_HYPERLINK)),
            ("inherit", {"hyperlink": None}, AttrSpec("dark red", "inherit")),
        ):
            with self.subTest(name):
                self.assertEqual(expected, linked.copy_modified(**changes))

    def test_subclass_with_three_parameter_constructor(self) -> None:
        class Spec(AttrSpec):
            def __init__(self, fg: str, bg: str, colors: int = 256) -> None:
                super().__init__(fg, bg, colors)

        spec = Spec("dark red", "inherit")
        changed = spec.copy_modified(bg="dark blue")
        layered = spec.layered_over(AttrSpec("inherit", "brown", hyperlink="https://urwid.org"))

        self.assertIsInstance(changed, Spec)
        self.assertEqual(AttrSpec("dark red", "dark blue"), changed)
        self.assertEqual(AttrSpec("dark red", "brown", hyperlink="https://urwid.org"), layered)
        opaque = Spec("dark red", "default").layered_over(AttrSpec("inherit", "brown", hyperlink="https://urwid.org"))
        self.assertEqual(AttrSpec("dark red", "default", hyperlink="https://urwid.org"), opaque)
        with self.assertRaises(TypeError):
            spec.copy_modified(hyperlink="https://urwid.org")

    def test_layered_over_hyperlink(self) -> None:
        inner_link, outer_link = "https://inner.example", "https://outer.example"
        for name, inner, outer, expected in (
            (
                "inner wins",
                AttrSpec("inherit", "inherit", hyperlink=inner_link),
                AttrSpec("dark red", "black", hyperlink=outer_link),
                AttrSpec("dark red", "black", hyperlink=inner_link),
            ),
            (
                "outer taken",
                AttrSpec("inherit,bold", "inherit"),
                AttrSpec("dark red", "black", hyperlink=outer_link),
                AttrSpec("dark red,bold", "black", hyperlink=outer_link),
            ),
            (
                "opaque inner gains only the link",
                AttrSpec("dark red", "default"),
                AttrSpec("yellow,bold", "dark blue", hyperlink=outer_link),
                AttrSpec("dark red", "default", hyperlink=outer_link),
            ),
            (
                "explicit off hides the outer link",
                AttrSpec("inherit", "inherit", hyperlink=NO_HYPERLINK),
                AttrSpec("dark red", "black", hyperlink=outer_link),
                AttrSpec("dark red", "black", hyperlink=NO_HYPERLINK),
            ),
            (
                "true color mode kept by an opaque inner attribute",
                AttrSpec("dark red", "default", 2**24),
                AttrSpec("inherit", "inherit", hyperlink=outer_link),
                AttrSpec("dark red", "default", 2**24, hyperlink=outer_link),
            ),
        ):
            with self.subTest(name):
                self.assertEqual(expected, inner.layered_over(outer))

    def test_opaque_attribute_is_returned_unchanged(self) -> None:
        inner = AttrSpec("dark red", "default")

        self.assertIs(inner, inner.layered_over(AttrSpec("yellow,bold", "dark blue")))
        self.assertIs(inner, inner.layered_over(AttrSpec("yellow,bold", "dark blue"), colors=1))

    def test_given_color_mode_refuses_colors_it_cannot_hold(self) -> None:
        with self.assertRaises(AttrSpecError):
            AttrSpec("dark red", "inherit").layered_over(AttrSpec("inherit", "dark blue"), colors=1)

    def test_layered_over(self) -> None:
        """Take inherited colors from the outer attribute; settings from the inner one, else from the outer one."""
        cases = (
            ("fg over bg", ("dark red", "inherit"), ("inherit", "dark blue"), {}, ("dark red", "dark blue")),
            ("bg over fg", ("inherit", "dark blue"), ("dark red", "brown"), {}, ("dark red", "dark blue")),
            (
                "settings are combined",
                ("inherit,bold", "black"),
                ("white,underline", "brown"),
                {},
                ("white,bold,underline", "black"),
            ),
            ("outer inherit stays", ("inherit", "black"), ("inherit", "brown"), {}, ("inherit", "black")),
            (
                "inner no- wins",
                ("inherit,no-bold", "inherit"),
                ("yellow,bold,underline", "dark blue"),
                {},
                ("yellow,underline,no-bold", "dark blue"),
            ),
            (
                "outer no- is kept",
                ("inherit", "dark blue"),
                ("inherit,no-bold", "inherit"),
                {},
                ("inherit,no-bold", "dark blue"),
            ),
            (
                "larger color mode, an 88-color entry as its RGB value",
                ("#fea", "inherit", 88),
                ("inherit", "#76b900", 2**24),
                {},
                ("#ffff8b", "#76b900", 2**24),
            ),
            (
                "palette entry kept beside a true color",
                ("h196", "inherit", 256),
                ("inherit", "#76b900", 2**24),
                {},
                ("h196", "#76b900", 2**24),
            ),
            (
                "given true color mode parses the palette's description",
                ("h196", "inherit", 256),
                ("inherit", "#76b900", 2**24),
                {"colors": 2**24},
                ("#ff0000", "#76b900", 2**24),
            ),
            (
                "given 88 colors take a 256-color entry by its description",
                ("h196", "inherit", 256),
                ("inherit", "#ccc", 2**24),
                {"colors": 88},
                ("#f00", "g82", 88),
            ),
            (
                "given color mode",
                ("#f0d", "inherit", 256),
                ("inherit", "#ccc", 2**24),
                {"colors": 88},
                ("#f0d", "g82", 88),
            ),
        )
        for name, inner, outer, options, expected in cases:
            with self.subTest(name):
                self.assertEqual(AttrSpec(*expected), AttrSpec(*inner).layered_over(AttrSpec(*outer), **options))


class AttrSpecHighColorTest(unittest.TestCase):
    """The names of the high colors of the 88- and 256-color modes."""

    def test_88_color_zero_is_named(self) -> None:
        """Name high color 0 in 88-color mode as in 256-color mode, for the foreground, background and underline."""
        for colors in (88, 256):
            with self.subTest(colors=colors):
                aspec = AttrSpec("h0", "h0", colors, underline_color="h0")
                self.assertEqual(("h0", "h0"), (aspec.foreground, aspec.background))
                self.assertEqual(0, aspec.foreground_number)
                self.assertIsNotNone(aspec.underline_color)

    def test_rgb_hex_is_the_nearest_entry(self) -> None:
        """Take the entry above 15 nearest to a ``#rrggbb`` color, by the distance of its red, green and blue values."""
        for colors, color, expected in (
            (256, "#a6e22e", (175, 215, 0)),
            (256, "#3e3d32", (58, 58, 58)),
            (256, "#e6db74", (215, 215, 135)),
            (256, "#ff0000", (255, 0, 0)),
            (88, "#a6e22e", (139, 205, 0)),
            (88, "#d7d7d7", (208, 208, 208)),
            (88, "#ff0000", (255, 0, 0)),
        ):
            with self.subTest(colors=colors, color=color):
                self.assertEqual(expected, AttrSpec(color, "default", colors).get_rgb_values()[:3])

    def test_invalid_rgb_hex_is_rejected(self) -> None:
        """Reject a seven-character ``#`` color that is not six hex digits, in both modes."""
        for colors in (88, 256):
            for color in ("#zzzzzz", "#-12345", "#12 34 "):
                with self.subTest(colors=colors, color=color), self.assertRaises(AttrSpecError):
                    AttrSpec(color, "default", colors)


class AttrSpecChannelTest(unittest.TestCase):
    """Each color channel keeps its kind: a basic color, a palette entry or an RGB value."""

    def test_true_color_mode_keeps_palette_entries(self) -> None:
        """Keep ``hN`` as entry N in true color mode, and name the mode in ``repr``, which parses back equal."""
        for spec, text in (
            (AttrSpec("h1", "default", 2**24), "AttrSpec('h1', 'default', colors=16777216)"),
            (AttrSpec("dark red", "dark blue", 2**24), "AttrSpec('dark red', 'dark blue', colors=16777216)"),
            (AttrSpec("default", "default", 2**24), "AttrSpec('default', 'default', colors=16777216)"),
            (
                AttrSpec("h196", "default", 2**24, underline_color="h46"),
                "AttrSpec('h196', 'default', colors=16777216, underline_color='h46')",
            ),
            (
                AttrSpec("h196,bold", "#102030", 2**24, underline_color="h46"),
                "AttrSpec('h196,bold', '#102030', colors=16777216, underline_color='h46')",
            ),
            (AttrSpec("#102030", "default", 2**24), "AttrSpec('#102030', 'default', colors=16777216)"),
        ):
            with self.subTest(text):
                self.assertEqual(text, repr(spec))
                self.assertEqual(spec, eval(repr(spec)))  # noqa: S307  # the repr of an AttrSpec this test built
        mixed = AttrSpec("h196", "#102030", 2**24, underline_color="h46")
        self.assertEqual((True, 196), (mixed.foreground_high, mixed.foreground_number))
        self.assertEqual((255, 0, 0, 16, 32, 48), mixed.get_rgb_values())
        self.assertEqual((0, 255, 0), mixed.underline_rgb_values())
        self.assertEqual(256, AttrSpec("h1", "default", 2**24).colors)
        self.assertEqual(2**24, mixed.colors)

    def test_descriptions_of_one_mode_are_unchanged(self) -> None:
        for spec, foreground, background, line in (
            (AttrSpec("h196", "g40", underline_color="h46"), "#f00", "g38", "#0f0"),
            (AttrSpec("h22", "#ccf", 88, underline_color="h3"), "#08c", "#ccf", "h3"),
            (AttrSpec("dark red", "light gray", 16, underline_color="yellow"), "dark red", "light gray", "yellow"),
        ):
            with self.subTest(repr(spec)):
                self.assertEqual(
                    (foreground, background, line), (spec.foreground, spec.background, spec.underline_color)
                )
                self.assertEqual(spec, eval(repr(spec)))  # noqa: S307  # the repr of an AttrSpec this test built

    def test_copy_modified_keeps_the_colors_not_given(self) -> None:
        for name, spec, changes, foreground, line in (
            (
                "true color background",
                AttrSpec("h1", "default", 2**24, underline_color="h2"),
                {"bg": "#102030"},
                (True, 1),
                "h2",
            ),
            (
                "true color background with the mode",
                AttrSpec("h1", "default", 2**24, underline_color="h2"),
                {"bg": "#102030", "colors": 2**24},
                (True, 1),
                "h2",
            ),
            (
                "256 colors into true color",
                AttrSpec("h196", "g40", underline_color="h46"),
                {"bg": "#010203", "colors": 2**24},
                (True, 196),
                "h46",
            ),
            (
                "256-color background",
                AttrSpec("h196", "g40", underline_color="h46"),
                {"bg": "#010203"},
                (True, 196),
                "#0f0",
            ),
        ):
            with self.subTest(name):
                changed = spec.copy_modified(**changes)
                self.assertEqual(foreground, (changed.foreground_high, changed.foreground_number))
                self.assertEqual(line, changed.underline_color)
        # a description is parsed in the mode of the result, as it always was
        self.assertEqual((0, 0, 0), AttrSpec("h196", "g40").copy_modified(bg="#010203").get_rgb_values()[3:])
        # an 88-color entry leaving 88 colors is its RGB value, and an entry 0-15 keeps its number
        promoted = AttrSpec("h22", "h3", 88).copy_modified(fg="inherit", colors=2**24)
        self.assertEqual("AttrSpec('inherit', 'h3', colors=16777216)", repr(promoted))
        self.assertEqual((0, 139, 205), AttrSpec("h22", "h3", 88).copy_modified(colors=2**24).get_rgb_values()[:3])
        # a mode that cannot hold a color approximates it, or refuses it, as before
        self.assertEqual(
            "AttrSpec('#f00', 'default')", repr(AttrSpec("#ff0000", "default", 2**24).copy_modified(colors=256))
        )
        with self.assertRaises(AttrSpecError):
            AttrSpec("h196", "default").copy_modified(colors=16)

    def test_replace_channels(self) -> None:
        line = _depth.Channel(_depth.Kind.INDEX_256, 2)
        for colors in (16, 88, 256):
            with self.subTest(colors=colors):
                spec = AttrSpec("dark red,bold", "dark blue", colors, hyperlink="https://urwid.org")
                changed = _depth.replace_channels(spec, background=_depth.rgb(1, 2, 3), underline=line)
                self.assertEqual((1, 2, 3), changed.get_rgb_values()[3:])
                self.assertEqual("h2", changed.underline_color)
                self.assertEqual(("dark red,bold", True), (changed.foreground, changed.foreground_basic))
                self.assertEqual(spec.hyperlink, changed.hyperlink)
        self.assertEqual(
            AttrSpec("default", "#010203", 2**24), _depth.replace_channels(None, background=_depth.rgb(1, 2, 3))
        )
        # the 88-color entries left beside the RGB channel are promoted
        spec = AttrSpec("h22", "h3", 88, underline_color="h50")
        changed = _depth.replace_channels(spec, underline=_depth.rgb(1, 2, 3))
        self.assertEqual((0, 139, 205), changed.get_rgb_values()[:3])
        self.assertEqual((True, 3), (changed.background_high, changed.background_number))
        self.assertEqual(
            (_depth.Channel(_depth.Kind.RGB, 0x008BCD), _depth.Channel(_depth.Kind.INDEX_256, 3)),
            _depth.channels(changed)[:2],
        )
        with self.assertRaises(ValueError):
            _depth.replace_channels(None, foreground=_depth.Channel(_depth.Kind.INDEX_256, 256))


class ConversionMatrixTest(unittest.TestCase):
    """Each color channel is converted to what a display draws, by the kind it has."""

    def test_matrix(self) -> None:
        kind = _depth.Kind
        default = _depth.DEFAULT_CHANNEL

        def basic(number: int) -> _depth.Channel:
            return _depth.Channel(kind.BASIC, number)

        def index_88(number: int) -> _depth.Channel:
            return _depth.Channel(kind.INDEX_88, number)

        def index_256(number: int) -> _depth.Channel:
            return _depth.Channel(kind.INDEX_256, number)

        sky = _depth.rgb(135, 175, 215)
        # source -> the channel drawn at 1, 8, 16, 88, 256 and 2**24 colors
        matrix = (
            ("default", default, (default, default, default, default, default, default)),
            ("basic 0-7", basic(3), (default, basic(3), basic(3), basic(3), basic(3), basic(3))),
            ("basic 8-15", basic(11), (default, basic(3), basic(11), basic(11), basic(11), basic(11))),
            ("entry 0-15", index_256(13), (default, basic(5), basic(13), index_88(13), index_256(13), index_256(13))),
            ("88 entry 0-15", index_88(5), (default, basic(5), basic(5), index_88(5), index_256(5), index_256(5))),
            (
                "88 entry",
                index_88(22),
                (default, basic(6), basic(6), index_88(22), index_256(32), _depth.rgb(0, 139, 205)),
            ),
            ("256 entry", index_256(110), (default, basic(7), basic(8), index_88(42), index_256(110), index_256(110))),
            ("rgb", sky, (default, basic(7), basic(8), index_88(42), index_256(110), sky)),
        )
        for name, source, drawn in matrix:
            for draws, expected in zip((1, 8, 16, 88, 256, 2**24), drawn, strict=True):
                mode = 88 if kind.INDEX_88 in {source.kind, expected.kind} else 2**24
                spec = _depth.build(source, source, source, settings=0, hyperlink=None, mode=mode)
                with self.subTest(name, draws=draws):
                    self.assertEqual((expected,) * 3, _depth.channels(_depth.convert(spec, draws)))

    def test_settings_and_hyperlink_are_kept(self) -> None:
        spec = AttrSpec("#87afd7,bold,curly underline", "h22", 88, hyperlink="https://urwid.org")
        for draws in (1, 8, 16, 88, 256, 2**24):
            with self.subTest(draws=draws):
                drawn = _depth.convert(spec, draws)
                self.assertEqual(
                    ("bold", "curly", spec.hyperlink), ("bold" * drawn.bold, drawn.underline_style, drawn.hyperlink)
                )

    def test_drawn_attr_converts_a_resolve_attr_override(self) -> None:
        class Screen(ScriptedScreen):
            def resolve_attr(self, attr: Hashable, index: int) -> AttrSpec:
                return AttrSpec("#87afd7,bold", "dark red" if attr == "x" else "default", 2**24)

        screen = Screen()
        self.assertEqual(AttrSpec("h110,bold", "dark red", 256), screen._drawn_attr("x", 3, 256))
        self.assertEqual(AttrSpec("light gray,bold", "default"), screen._drawn_attr("y", 0, 8))

    def test_drawn_attr_follows_palette_changes(self) -> None:
        screen = ScriptedScreen()
        screen.register_palette([("title", "inherit", "inherit", None, "h22", "inherit")])
        attr = LayeredAttr("title", AttrSpec("default", "#102030", 2**24))
        self.assertEqual(AttrSpec("h22", "#102030", 2**24), screen._drawn_attr(attr, 4, 2**24))
        screen.register_palette_entry("title", "inherit", "inherit", None, "#87afd7", "inherit")
        self.assertEqual(AttrSpec("h110", "g11", 256), screen._drawn_attr(attr, 3, 256))
        self.assertEqual(AttrSpec("#87afd7", "#102030", 2**24), screen._drawn_attr(attr, 4, 2**24))


class AttrSpecUnderlineTest(unittest.TestCase):
    """The underline style settings and the underline color of an AttrSpec."""

    def test_underline_styles(self) -> None:
        """Parse an underline style as the underline setting in that style, and refuse a second underline."""
        for setting, style in (
            ("underline", "single"),
            ("double underline", "double"),
            ("curly underline", "curly"),
            ("dotted underline", "dotted"),
            ("dashed underline", "dashed"),
        ):
            with self.subTest(setting):
                aspec = AttrSpec(f"dark red,bold,{setting}", "default")
                self.assertTrue(aspec.underline)
                self.assertEqual(style, aspec.underline_style)
                self.assertEqual(f"dark red,bold,{setting}", aspec.foreground)
        self.assertIsNone(AttrSpec("dark red", "default").underline_style)
        self.assertNotEqual(AttrSpec("default,underline", "default"), AttrSpec("default,curly underline", "default"))
        for foreground in (
            "underline,curly underline",
            "dotted underline,dashed underline",
            "no-underline,curly underline",
        ):
            with self.subTest(foreground), self.assertRaises(AttrSpecError):
                AttrSpec(foreground, "default")

    def test_underline_color(self) -> None:
        """Parse the underline color as a background color, and count it among the colors the attribute needs."""
        for color, colors, expected, needed in (
            ("light red", 256, "light red", 16),
            ("h196", 256, "#f00", 256),
            ("#102030", 2**24, "#102030", 2**24),
            ("#ccf", 88, "#ccf", 88),
            ("default", 256, "default", 1),
            ("inherit", 256, None, 1),
        ):
            with self.subTest(color):
                aspec = AttrSpec("default", "default", colors, underline_color=color)
                self.assertEqual(expected, aspec.underline_color)
                self.assertEqual(needed, aspec.colors)
        self.assertNotEqual(AttrSpec("default", "default"), AttrSpec("default", "default", underline_color="default"))
        self.assertEqual(
            "AttrSpec('default,underline', 'default', underline_color='light red')",
            repr(AttrSpec("default,underline", "default", underline_color="light red")),
        )
        for color, colors in (("unknown", 256), ("#102030", 16)):
            with self.subTest(color), self.assertRaises(AttrSpecError):
                AttrSpec("default", "default", colors, underline_color=color)

    def test_underline_rgb_values(self) -> None:
        """Return the underline color's components, and None for the text color or the enclosing color."""
        for aspec, expected in (
            (AttrSpec(underline_color="light red"), (255, 0, 0)),
            (AttrSpec(underline_color="#102030", colors=2**24), (16, 32, 48)),
            (AttrSpec(underline_color="#ccf", colors=88), (205, 205, 255)),
            (AttrSpec(underline_color="default"), None),
            (AttrSpec(), None),
        ):
            with self.subTest(aspec=aspec):
                self.assertEqual(expected, aspec.underline_rgb_values())

    def test_copy_modified_underline_color(self) -> None:
        """Keep the underline color unless it is given, and pass it to a subclass only when there is one."""
        aspec = AttrSpec("default,curly underline", "default", underline_color="light red")
        self.assertEqual("light red", aspec.copy_modified(bg="dark blue").underline_color)
        self.assertEqual("#f00", aspec.copy_modified(underline_color="h196").underline_color)
        self.assertIsNone(aspec.copy_modified(underline_color=None).underline_color)

        class Spec(AttrSpec):
            def __init__(self, fg: str, bg: str, colors: typing.Literal[1, 16, 88, 256, 16777216] = 256) -> None:
                super().__init__(fg, bg, colors)

        self.assertEqual(Spec("dark red", "default").copy_modified(bg="dark blue"), AttrSpec("dark red", "dark blue"))

    def test_layered_over_underline(self) -> None:
        """Take the underline color from the outer attribute when the inner one has none, and keep a style."""
        outer = AttrSpec("yellow,curly underline", "dark blue", underline_color="light red")
        for name, inner, enclosing, expected in (
            (
                "inherit takes the style and the color",
                AttrSpec("inherit,bold", "inherit"),
                outer,
                AttrSpec("yellow,bold,curly underline", "dark blue", underline_color="light red"),
            ),
            (
                "own style and color win",
                AttrSpec("inherit,dotted underline", "inherit", underline_color="h196"),
                outer,
                AttrSpec("yellow,dotted underline", "dark blue", underline_color="h196"),
            ),
            (
                "opaque takes the color only",
                AttrSpec("dark red", "default"),
                outer,
                AttrSpec("dark red", "default", underline_color="light red"),
            ),
            (
                "opaque keeps its colors and takes the color as it is",
                AttrSpec("h100,underline", "default", 256),
                AttrSpec("default", "default", 2**24, underline_color="#123456"),
                AttrSpec("h100,underline", "default", 2**24, underline_color="#123456"),
            ),
            (
                "opaque 88-color entry beside a 256-color one is its RGB value",
                AttrSpec("h80,underline", "default", 88),
                AttrSpec("default", "default", 256, underline_color="h196"),
                AttrSpec("#2e2e2e,underline", "default", 2**24, underline_color="h196"),
            ),
        ):
            with self.subTest(name):
                result = inner.layered_over(enclosing)
                self.assertEqual(expected, result)
                self.assertEqual(expected.foreground, result.foreground)
        # with a color mode given, an opaque attribute keeps its mode and converts the color, as it always did
        for inner, enclosing, colors, expected in (
            (
                AttrSpec("h100,underline", "default", 256),
                AttrSpec("default", "default", 2**24, underline_color="#123456"),
                256,
                AttrSpec("h100,underline", "default", 256, underline_color="#066"),
            ),
            (
                AttrSpec("h80,underline", "default", 88),
                AttrSpec("default", "default", 256, underline_color="h196"),
                88,
                AttrSpec("h80,underline", "default", 88, underline_color="#f00"),
            ),
        ):
            with self.subTest(colors=colors):
                self.assertEqual(expected, inner.layered_over(enclosing, colors=colors))


class ResolveAttrTest(unittest.TestCase):
    """Tests for BaseScreen.resolve_attr, which turns a canvas run attribute into the AttrSpec to draw."""

    def setUp(self) -> None:
        """Register a palette with partial and opaque entries."""
        self.screen = ScriptedScreen()
        self.screen.register_palette(
            [
                (None, "light gray", "black"),
                ("red_fg", "dark red", "inherit", "bold"),
                ("blue_bg", "inherit", "dark blue", "underline"),
                ("opaque", "yellow", "default"),
            ]
        )

    def test_resolve_attr(self) -> None:
        """Place each layer, outermost first, over the result so far, starting from the entry of None."""
        self.screen.register_palette(
            [
                ("panel", "inherit", "dark blue", None, "inherit", "#ccc"),
                ("parent", "inherit,bold", "inherit", "bold"),
                ("plain", "inherit,no-bold", "inherit", "no-bold"),
            ]
        )
        cases = (
            ("name over the None entry", "red_fg", 0, AttrSpec("dark red", "black")),
            ("opaque name", "opaque", 0, AttrSpec("yellow", "default")),
            ("two layers", LayeredAttr("red_fg", "blue_bg"), 0, AttrSpec("dark red", "dark blue")),
            (
                "AttrSpec layer",
                LayeredAttr(AttrSpec("inherit", "inherit"), "blue_bg"),
                0,
                AttrSpec("light gray", "dark blue"),
            ),
            ("opaque inner layer", LayeredAttr("opaque", "blue_bg"), 0, AttrSpec("yellow", "default")),
            (
                "88-color screen",
                LayeredAttr(AttrSpec("#f0d", "inherit", 256), "panel"),
                2,
                AttrSpec("#f0d", "#ccc", 88),
            ),
            (
                "256-color screen",
                LayeredAttr(AttrSpec("#f0d", "inherit", 256), "panel"),
                3,
                AttrSpec("#f0d", "#ccc", 256),
            ),
            (
                "88-color screen names a 256-color entry by its description",
                LayeredAttr(AttrSpec("h196", "inherit", 256), "panel"),
                2,
                AttrSpec("#f00", "#ccc", 88),
            ),
            (
                "88-color entry over a true color as its RGB value",
                LayeredAttr(AttrSpec("h22", "inherit", 88), AttrSpec("default", "#102030", 2**24)),
                3,
                AttrSpec("#008bcd", "#102030", 2**24),
            ),
            (
                "enclosing settings kept",
                LayeredAttr("red_fg", "blue_bg", "parent"),
                0,
                AttrSpec("dark red,bold", "dark blue"),
            ),
            (
                "monochrome enclosing settings kept",
                LayeredAttr("red_fg", "blue_bg", "parent"),
                1,
                AttrSpec("default,bold,underline", "default", 1),
            ),
            (
                "monochrome settings combined",
                LayeredAttr("red_fg", "blue_bg"),
                1,
                AttrSpec("default,bold,underline", "default", 1),
            ),
            ("monochrome no- kept", LayeredAttr("plain", "parent"), 1, AttrSpec("default,no-bold", "default", 1)),
            ("unknown name hides layers", LayeredAttr("red_fg", "missing"), 0, AttrSpec("dark red", "default")),
            ("unknown name", "missing", 0, AttrSpec("default", "default")),
        )
        for name, attr, index, expected in cases:
            with self.subTest(name):
                self.assertEqual(expected, self.screen.resolve_attr(attr, index))

    def test_hyperlink_resolution(self) -> None:
        link = AttrSpec(hyperlink="https://urwid.org")

        self.assertEqual(
            AttrSpec("dark red", "dark blue", hyperlink="https://urwid.org"),
            self.screen.resolve_attr(LayeredAttr("red_fg", link, "blue_bg"), 0),
        )
        self.assertEqual(
            AttrSpec("dark red", "black", hyperlink="https://urwid.org"),
            self.screen.resolve_attr(LayeredAttr(link, "red_fg"), 0),
        )

    def test_palette_changes_are_seen(self) -> None:
        attr = LayeredAttr("red_fg", "blue_bg")
        self.screen.resolve_attr(attr, 0)  # resolved once, so it is cached

        self.screen.register_palette_entry("blue_bg", "inherit", "dark cyan")
        self.assertEqual(AttrSpec("dark red", "dark cyan"), self.screen.resolve_attr(attr, 0))
        self.screen.register_palette_entry(None, "default", "dark magenta")
        self.assertEqual(AttrSpec("dark red", "dark magenta"), self.screen.resolve_attr("red_fg", 0))
        self.screen.register_palette([("alias", "opaque")])
        self.assertEqual(AttrSpec("yellow", "default"), self.screen.resolve_attr("alias", 0))
        self.screen.register_palette([("blue_bg", "inherit", "dark green")], replace=True)
        self.assertEqual(AttrSpec("default", "default"), self.screen.resolve_attr("red_fg", 0))


class PaletteTest(unittest.TestCase):
    """Tests for reading BaseScreen.palette, and changing it with register_palette() and remove_palette_entry()."""

    def setUp(self) -> None:
        """Register a default entry, two plain entries and an alias."""
        self.screen = ScriptedScreen()
        self.screen.register_palette(
            [
                (None, "light gray", "black"),
                ("title", "white", "dark blue"),
                ("body", "black", "light gray"),
                ("alias", "title"),
            ]
        )

    def test_palette_view(self) -> None:
        """Read entries through a view that follows changes and refuses assignment."""
        view = self.screen.palette
        self.assertEqual(AttrSpec("white", "dark blue"), view["title"].basic)
        self.assertEqual(AttrSpec("white", "dark blue", 256), view["title"].high_256)
        self.assertEqual(view["title"].high_256, view["title"][3])
        self.assertEqual(view["title"], view["alias"])
        with self.assertRaises(TypeError):
            view["title"] = view["body"]  # type: ignore[index]
        self.screen.register_palette_entry("footer", "yellow", "black")
        self.assertIn("footer", view)

    def test_replace(self) -> None:
        """Remove the entries the new palette does not name, keeping the None entry unless it is named."""
        cases = (
            ("plain entry", [("body", "white", "black")], [None, "body"], AttrSpec("light gray", "black")),
            ("alias of a removed entry", [("copy", "title")], [None, "copy"], AttrSpec("light gray", "black")),
            ("default entry", [(None, "black", "white")], [None], AttrSpec("black", "white")),
            ("default entry as alias", [(None, "title")], [None], AttrSpec("white", "dark blue")),
            ("nothing", list[tuple[str, str, str]](), [None], AttrSpec("light gray", "black")),
        )
        for name, palette, expected, default in cases:
            with self.subTest(name):
                self.setUp()
                self.screen.register_palette(palette, replace=True)
                self.assertEqual(expected, list(self.screen.palette))
                self.assertEqual(default, self.screen.palette[None][0])

    def test_without_replace_entries_are_kept(self) -> None:
        """Keep the entries the new palette does not name."""
        self.screen.register_palette([("body", "white", "black")])
        self.assertEqual([None, "title", "body", "alias"], list(self.screen.palette))

    def test_replace_reports_removed_entries(self) -> None:
        """Send each removed name with the default colors it is drawn with from then on."""
        sent: dict[Hashable, tuple[AttrSpec, ...]] = {}

        def collect(name: Hashable, *specs: AttrSpec) -> None:
            sent[name] = specs

        signals.connect_signal(self.screen, common.UPDATE_PALETTE_ENTRY, collect)
        self.screen.register_palette([("body", "white", "black")], replace=True)

        self.assertEqual({"body", "title", "alias"}, set(sent))
        self.assertEqual(self.screen.palette["body"], sent["body"])
        default_specs = tuple(AttrSpec("default", "default", colors) for colors in (16, 1, 88, 256, 16777216))
        self.assertEqual(default_specs, sent["title"])
        self.assertEqual(AttrSpec("default", "default"), self.screen.resolve_attr("title", 0))

    def test_raising_handler_leaves_no_stale_colors(self) -> None:
        """Resolve every name by the palette as it is when a signal handler raises during the removals."""
        for name in ("title", "body", "alias"):
            self.screen.resolve_attr(name, 0)  # cached

        def fail_on_alias(name: Hashable, *_specs: AttrSpec) -> None:
            if name == "alias":
                raise RuntimeError(name)

        signals.connect_signal(self.screen, common.UPDATE_PALETTE_ENTRY, fail_on_alias)
        with self.assertRaises(RuntimeError):
            self.screen.register_palette([("body", "white", "black")], replace=True)

        self.assertEqual([None, "body", "alias"], list(self.screen.palette))
        for name, expected in (
            ("title", AttrSpec("default", "default")),
            ("body", AttrSpec("white", "black")),
            ("alias", AttrSpec("white", "dark blue")),
        ):
            with self.subTest(name):
                self.assertEqual(expected, self.screen.resolve_attr(name, 0))

    def test_saved_entry_is_put_back(self) -> None:
        """Put back an entry read from the palette view, under its own name or another one, and report it."""
        sent: list[tuple[Hashable, tuple[AttrSpec, ...]]] = []

        def collect(name: Hashable, *specs: AttrSpec) -> None:
            sent.append((name, specs))

        saved = self.screen.palette["title"]
        self.screen.resolve_attr("title", 0)  # cached
        self.screen.register_palette_entry("title", "yellow", "black")
        signals.connect_signal(self.screen, common.UPDATE_PALETTE_ENTRY, collect)
        self.screen.register_palette([("title", saved), ("copy", saved)])

        self.assertEqual(saved, self.screen.palette["title"])
        self.assertEqual(saved, self.screen.palette["copy"])
        self.assertEqual(AttrSpec("white", "dark blue"), self.screen.resolve_attr("title", 0))
        self.assertEqual([("title", tuple(saved)), ("copy", tuple(saved))], sent)

    def test_remove_palette_entry(self) -> None:
        """Remove one entry, report the default colors it is drawn with from then on, and keep the others."""
        sent: dict[Hashable, tuple[AttrSpec, ...]] = {}

        def collect(name: Hashable, *specs: AttrSpec) -> None:
            sent[name] = specs

        self.screen.resolve_attr("title", 0)  # cached
        signals.connect_signal(self.screen, common.UPDATE_PALETTE_ENTRY, collect)
        self.screen.remove_palette_entry("title")

        self.assertEqual([None, "body", "alias"], list(self.screen.palette))
        default_specs = tuple(AttrSpec("default", "default", colors) for colors in (16, 1, 88, 256, 16777216))
        self.assertEqual({"title": default_specs}, sent)
        self.assertEqual(AttrSpec("default", "default"), self.screen.resolve_attr("title", 0))
        self.assertEqual(AttrSpec("white", "dark blue"), self.screen.resolve_attr("alias", 0))
        with self.assertRaises(common.ScreenError):
            self.screen.remove_palette_entry("title")

    def test_invalid_entry_removes_nothing(self) -> None:
        """Remove no entry when the new palette has an invalid entry."""
        for name, palette in (
            ("wrong length", [("body", "white", "black"), ("bad", "white", "black", None, None)]),
            ("unknown alias target", [("body", "white", "black"), ("copy", "missing")]),
        ):
            with self.subTest(name):
                self.setUp()
                with self.assertRaises(common.ScreenError):
                    self.screen.register_palette(palette, replace=True)  # type: ignore[arg-type]
                self.assertEqual([None, "title", "body", "alias"], list(self.screen.palette))
                self.assertEqual(AttrSpec("white", "black"), self.screen.palette["body"][0])


class StartArgumentsTest(unittest.TestCase):
    """Tests for the arguments BaseScreen.start() passes to _start() and records for a start without arguments."""

    _cases: typing.ClassVar[
        tuple[tuple[str, list[tuple[str, tuple[typing.Any, ...], dict[str, typing.Any]]], list[typing.Any]], ...]
    ] = (
        (
            "bare start repeats the last arguments",
            [("start", (1,), {"x": 2}), ("stop", (), {}), ("start", (), {})],
            [((1,), {"x": 2}), ((1,), {"x": 2})],
        ),
        ("never started screen gets none", [("start", (), {})], [((), {})]),
        (
            "new arguments replace the record",
            [("start", (1,), {"x": 2}), ("stop", (), {}), ("start", (3,), {}), ("stop", (), {}), ("start", (), {})],
            [((1,), {"x": 2}), ((3,), {}), ((3,), {})],
        ),
        (
            "start on a started screen calls nothing and keeps the record",
            [("start", (1,), {}), ("start", (4,), {}), ("stop", (), {}), ("start", (), {})],
            [((1,), {}), ((1,), {})],
        ),
        (
            "start after a failed start repeats its arguments",
            [("failing start", (5,), {}), ("start", (), {})],
            [((5,), {}), ((5,), {})],
        ),
    )

    def test_start_arguments(self) -> None:
        """Pass the given arguments to _start(), or the recorded ones when none are given."""
        for label, steps, expected in self._cases:
            with self.subTest(label):
                screen = StartRecordingScreen()
                for step, args, kwargs in steps:
                    if step == "stop":
                        screen.stop()
                    elif step == "failing start":
                        screen.fail_next_start = True
                        with self.assertRaises(OSError):
                            screen.start(*args, **kwargs)
                        self.assertFalse(screen.started)
                    else:
                        screen.start(*args, **kwargs)
                self.assertEqual(expected, screen.start_calls)


class TerminalPropertiesTest(unittest.TestCase):
    def test_annotations_resolve_at_run_time(self) -> None:
        """typing.get_type_hints() resolves every field, as a serializer or the documentation needs."""
        hints = typing.get_type_hints(common.TerminalProperties)

        self.assertEqual(typing.Literal[1, 16, 88, 256, 16777216], hints["colors"])
        self.assertEqual(bool, hints["fbterm_colors"])


class RealTerminalsTest(unittest.TestCase):
    """The started terminals whose signal keys a Terminal widget under a screen takes."""

    def test_a_screen_is_its_own_terminal_while_started(self) -> None:
        """A screen that is a terminal gives itself while started, and a screen that is none gives nothing."""

        class TerminalScreen(ScriptedScreen, common.RealTerminal):
            """A scripted screen that is a terminal."""

        terminal, other = TerminalScreen(inputs=None), ScriptedScreen(inputs=None)
        self.assertEqual((), terminal._real_terminals())
        for screen in (terminal, other):
            screen.start()
            self.addCleanup(screen.stop)
        self.assertEqual((terminal,), terminal._real_terminals())
        self.assertEqual((), other._real_terminals())
