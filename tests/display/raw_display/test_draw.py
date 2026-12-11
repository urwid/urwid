from __future__ import annotations

import errno
import gc
import itertools
import re
import sys
import unittest
import weakref
from unittest import mock

import urwid
from tests.display.raw_display.util import LineTerminal, draw, runs_canvas
from urwid.display import escape
from urwid.display.common import NO_HYPERLINK, AttrSpec
from urwid.util import set_temporary_encoding


def insert(text: str, *, windows: bool) -> str:
    """Return how the raw display inserts *text*, one column wide, into the last cell of the screen."""
    return f"\x1b[1@{text}" if windows else f"\x1b[4h{text}\x1b[4l"


def raw_link_canvas() -> urwid.TextCanvas:
    """Return a canvas carrying OSC 8 bytes in zero-width charset "U" runs, as applications inject them."""
    raw_open = b"\x1b]8;;https://a.example\x1b\\"
    raw_close = b"\x1b]8;;\x1b\\"
    return urwid.TextCanvas(
        [b"ab" + raw_open + b"cd" + raw_close + b"  ", b"xy  ", b"pqrstu"],
        [
            [("plain", 2), (None, len(raw_open)), ("plain", 2), (None, len(raw_close)), (None, 2)],
            [("plain", 4)],
            [("plain", 6)],
        ],
        [[(None, 2), ("U", len(raw_open)), (None, 2), ("U", len(raw_close)), (None, 2)], [(None, 4)], [(None, 6)]],
        maxcol=6,
        check_width=False,
    )


def link_screen(hyperlinks: bool = True) -> urwid.display.raw.Screen:
    """Return a 16-color screen drawing OSC 8 hyperlinks when *hyperlinks* is set, with a "plain" palette entry."""
    screen = urwid.display.raw.Screen()
    screen.set_terminal_properties(colors=16, bright_is_bold=False, hyperlinks=hyperlinks)
    screen.back_color_erase = True
    screen.register_palette([("plain", "dark red", "default")])
    return screen


LINK_A = AttrSpec("dark red", "default", hyperlink="https://a.example")
LINK_B = AttrSpec("dark red", "default", hyperlink="https://b.example")
OPEN_A = "\x1b]8;;https://a.example\x1b\\"
OPEN_B = "\x1b]8;;https://b.example\x1b\\"
CLOSE = "\x1b]8;;\x1b\\"
RED = "\x1b[0;31;49m"
DEFAULT = "\x1b[0;39;49m"
# written before the first row of every draw
DRAW_START = "\x1b)0\x1b[?25l\x1b[0;39;49m\x1b[H\x1b[1;1H"


class TestRawDisplayDraw(unittest.TestCase):
    def test_attrspec_to_escape(self):
        s = urwid.display.raw.Screen()
        s.set_terminal_properties(colors=256)
        a2e = s._attrspec_to_escape
        self.assertEqual("\x1b[0;33;42m", a2e(s.AttrSpec("brown", "dark green")))
        self.assertEqual("\x1b[0;38;5;229;4;48;5;164m", a2e(s.AttrSpec("#fea,underline", "#d0d")))
        self.assertEqual("\x1b[0;33;2;42m", a2e(s.AttrSpec("brown,faint", "dark green")))
        self.assertEqual("\x1b[0;33;9;53;42m", a2e(s.AttrSpec("brown,overline,strikethrough", "dark green")))

    @unittest.skipUnless(
        sys.implementation.name == "cpython",
        "relies on reference counting freeing the screen as soon as it is dropped",
    )
    def test_dropped_screen_is_freed_without_the_cyclic_collector(self):
        """Nothing in a new screen refers back to it, so dropping it releases its sockets at once."""
        gc.disable()
        self.addCleanup(gc.enable)
        s = urwid.display.raw.Screen()
        screen_ref = weakref.ref(s)
        del s

        self.assertIsNone(screen_ref())

    def test_attrspec_faint(self):
        a = urwid.AttrSpec("dark red,faint", "")
        self.assertTrue(a.faint)
        self.assertEqual("dark red,faint", a.foreground)
        # faint can be combined with other settings and is kept on round-trip
        self.assertEqual(
            "AttrSpec('yellow,bold,faint', 'dark blue')",
            repr(urwid.AttrSpec("yellow,faint,bold", "dark blue")),
        )
        self.assertFalse(urwid.AttrSpec("dark red", "").faint)

    def test_attrspec_overline(self):
        """Keep overline as a setting of its own, also turned off, and next to an underline style."""
        self.assertTrue(urwid.AttrSpec("dark red,overline", "").overline)
        self.assertFalse(urwid.AttrSpec("dark red", "").overline)
        self.assertEqual(
            "AttrSpec('yellow,curly underline,overline', 'dark blue')",
            repr(urwid.AttrSpec("yellow,overline,curly underline", "dark blue")),
        )
        self.assertEqual("inherit,no-overline", urwid.AttrSpec("inherit,no-overline", "inherit").foreground)
        with self.assertRaises(urwid.AttrSpecError):
            urwid.AttrSpec("dark red,overline,no-overline", "")

    def test_last_row_drawn_untouched(self):
        """A last row with nothing of any width before Z, or raw sequence bytes after Y or in Y or Z, is untouched."""
        s = urwid.display.raw.Screen()
        wide, rlm = "\u65e5".encode(), "\u200f".encode()
        osc_open, osc_close = b"\x1b]8;;https://a.example\x1b\\", b"\x1b]8;;\x1b\\"
        for row in (
            [(None, None, wide)],
            [(None, None, wide), ("b", None, rlm)],
            [(None, None, b"x"), (None, "U", osc_open), (None, None, b"abc"), (None, "U", osc_close)],
            [(None, None, b"xab"), (None, "U", osc_open), (None, None, b"c"), (None, "U", osc_close)],
            [(None, "U", osc_open), (None, None, b"abc"), (None, "U", osc_close), (None, None, b"d")],
            [(None, "U", b"xa" + osc_open + b"b")],
            [(None, "U", b"ab" + osc_close)],
            [(None, "U", osc_open + b"a"), (None, None, b"b")],
            [(None, "U", b"ab\xc2\x9b31m")],  # a C1 CSI, as UTF-8
            [(None, "U", b"ab\xc2\x9d0;t\xc2\x9c")],  # a C1 OSC, as UTF-8
        ):
            with self.subTest(row=row), set_temporary_encoding("utf-8"):
                self.assertEqual((row, 0, []), s._last_row(row))

        row = [(None, "U", b"ab\x1b[1m")]
        with self.subTest(row=row), set_temporary_encoding("iso8859-1"):
            self.assertEqual((row, 0, []), s._last_row(row))

    def test_last_row_moves_back_over_the_last_character(self):
        """Z is drawn where Y starts, so the cursor moves back as many columns as Z is wide, not Y.

        Runs of no width are neither Y nor Z: those after Z are drawn after it, and those between Y and Z follow Y.
        """
        s = urwid.display.raw.Screen()
        wide = "\u65e5".encode()
        # the Hebrew word "shalom": "shin lamed", then Y "vav" and Z "final mem"
        head, y, z = "\u05e9\u05dc".encode(), "\u05d5".encode(), "\u05dd".encode()
        rli, pdi, rlm, acute = "\u2067".encode(), "\u2069".encode(), "\u200f".encode(), "\u0301".encode()
        for row, expected in (
            ([(None, None, b"a" + wide + b"c")], ([(None, None, b"a"), (None, None, b"c")], 1, [(None, None, wide)])),
            (
                [("x", None, b"ab "), ("y", None, wide)],
                ([("x", None, b"ab"), ("y", None, wide)], 2, [("x", None, b" ")]),
            ),
            (
                [("a", None, head + y + z), ("b", None, rlm)],
                ([("a", None, head), ("a", None, z), ("b", None, rlm)], 1, [("a", None, y)]),
            ),
            (
                [("a", None, b"x " + rli + head + y + z), ("b", None, pdi)],
                ([("a", None, b"x " + rli + head), ("a", None, z), ("b", None, pdi)], 1, [("a", None, y)]),
            ),
            (
                [("a", None, b"abce"), ("b", None, acute)],
                ([("a", None, b"ab"), ("a", None, b"e"), ("b", None, acute)], 1, [("a", None, b"c")]),
            ),
            (
                [("x", None, b"ab"), ("y", None, b"c"), ("b", None, rlm)],
                ([("x", None, b"a"), ("y", None, b"c"), ("b", None, rlm)], 1, [("x", None, b"b")]),
            ),
            (
                [("a", None, b"xy"), ("b", None, rlm), ("a", None, b"z"), ("b", None, rlm)],
                ([("a", None, b"x"), ("a", None, b"z"), ("b", None, rlm)], 1, [("a", None, b"y"), ("b", None, rlm)]),
            ),
            (
                [("a", None, b"abc"), ("b", None, acute), ("a", None, b"d")],
                ([("a", None, b"ab"), ("a", None, b"d")], 1, [("a", None, b"c"), ("b", None, acute)]),
            ),
            # a C1 byte inside a UTF-8 character is not a control
            (
                [(None, "U", "ab\u011b".encode())],
                ([(None, "U", b"a"), (None, "U", "\u011b".encode())], 1, [(None, "U", b"b")]),
            ),
            # a raw escape sequence in a run that neither Y nor Z is taken from does not matter
            (
                [(None, "U", b"\x1b[1ma"), (None, None, b"bc")],
                ([(None, "U", b"\x1b[1ma"), (None, None, b"c")], 1, [(None, None, b"b")]),
            ),
        ):
            with self.subTest(row=row), set_temporary_encoding("utf-8"):
                self.assertEqual(expected, s._last_row(row))

        # bytes 0x80-0x9f in an IBM PC character set run are glyphs, not controls
        row = [(None, "U", b"ab\x82")]
        with self.subTest(row=row), set_temporary_encoding("iso8859-1"):
            self.assertEqual(([(None, "U", b"a"), (None, "U", b"\x82")], 1, [(None, "U", b"b")]), s._last_row(row))

    def test_draw_screen_last_row_inserts_y_in_front_of_z(self):
        """Draw the last row without Y, move back over Z and insert Y in front of it.

        A narrow character before a wide last one is inserted in front of it, not into its second column,
        and a mark in a run of its own between Y and Z is written after Y is inserted, so it stays on Y.
        """
        mark, red = "\u0301", AttrSpec("dark red", "default")
        for windows in (False, True):
            with set_temporary_encoding("utf-8"):
                cases = (
                    (urwid.Text("ab 日").render((5,)), f"ab日\x08\x08{insert(' ', windows=windows)}"),
                    (
                        runs_canvas([[(None, None, b"abc"), (red, None, mark.encode()), (None, None, b"d")]], 4),
                        f"abd\x08{insert('c', windows=windows)}{RED}{mark}",
                    ),
                )
                for canvas, expected in cases:
                    with self.subTest(windows=windows, expected=expected):
                        s = urwid.display.raw.Screen()
                        s.set_terminal_properties(colors=16)

                        self.assertEqual(f"{DRAW_START}{expected}", draw(s, canvas, windows=windows))

    def test_attrspec_to_escape_fbterm(self) -> None:
        """Write the default colors and then the settings as SGR on fbterm, and only a set color as a palette entry.

        fbterm's SGR 39 also ends underline, so the settings come after it.
        TERM names fbterm in any case.
        """
        for term in ("fbterm", "FBTERM"):
            s = urwid.display.raw.Screen()
            s.set_terminal_properties(colors=256)
            s.term = term
            a2e = s._attrspec_to_escape  # pylint: disable=protected-access  # the encoder has no public entry point
            for fg, bg, expected in (
                ("default", "default", "\x1b[0;39;49m"),
                ("black", "default", "\x1b[0;39;49m\x1b[1;0}"),
                ("brown,bold,underline", "dark green", "\x1b[0;39;49;1;4m\x1b[1;3}\x1b[2;2}"),
                ("default,underline", "default", "\x1b[0;39;49;4m"),
                ("default,standout", "#d0d", "\x1b[0;39;49;7m\x1b[2;164}"),
                ("#fea", "light blue", "\x1b[0;39;49m\x1b[1;229}\x1b[2;12}"),
            ):
                with self.subTest(term=term, fg=fg, bg=bg):
                    self.assertEqual(expected, a2e(s.AttrSpec(fg, bg)))

    def test_subclass_attrspec_to_escape_draws(self) -> None:
        """Draw each attribute with the sequence a subclass's _attrspec_to_escape() returns for it."""

        class MarkedScreen(urwid.display.raw.Screen):
            def _attrspec_to_escape(self, a: AttrSpec) -> str:
                return f"<{a.foreground}>"

        s = MarkedScreen()
        s.set_terminal_properties(colors=16)
        s.register_palette([("plain", "dark red", "default")])
        # outside UTF-8 the screen also writes the SI shift before the text
        with set_temporary_encoding("utf-8"):
            output = draw(s, runs_canvas([[("plain", None, b"ab")], [(None, None, b"  ")]], 2))
        self.assertIn("<dark red>ab", output)

    def test_subclass_underline_parameters_draws(self) -> None:
        """Write the underline parameters a subclass's _underline_parameters() returns, on any terminal."""

        class PlainUnderlineScreen(urwid.display.raw.Screen):
            def _underline_parameters(self, a: AttrSpec) -> str:
                return "4;" if a.underline else ""

        aspec = AttrSpec("default,curly underline", "default", underline_color="h196")
        for term, expected in (("xterm-256color", "\x1b[0;39;4;49m"), ("fbterm", "\x1b[0;39;49;4m")):
            with self.subTest(term=term):
                s = PlainUnderlineScreen()
                s.set_terminal_properties(colors=256, underline_styles=True)
                s.term = term
                self.assertEqual(expected, s._attrspec_to_escape(aspec))  # pylint: disable=protected-access

    def test_attrspec_truecolor_to_escape(self):
        s = urwid.display.raw.Screen()
        s.set_terminal_properties(colors=16777216)
        a2e = s._attrspec_to_escape

        self.assertEqual(
            "\x1b[0;38;2;118;185;0;48;2;0;0;0m",
            a2e(s.AttrSpec("#76b900", "#000000")),
        )

    def test_underline_style_and_color_to_escape(self) -> None:
        """Write the underline style and color as colon sub-parameters to a terminal that draws them, else a plain 4."""
        aspec = AttrSpec("default,curly underline", "default", underline_color="h196")
        for underline_styles, colors, spec, expected in (
            (True, 256, aspec, "\x1b[0;39;4:3;58:5:196;49m"),
            (False, 256, aspec, "\x1b[0;39;4;49m"),
            (
                True,
                2**24,
                AttrSpec("default,dashed underline", "default", 2**24, underline_color="#102030"),
                "\x1b[0;39;4:5;58:2::16:32:48;49m",
            ),
            (
                True,
                256,
                AttrSpec("default,underline", "default", underline_color="light red"),
                "\x1b[0;39;4;58:5:9;49m",
            ),
            (True, 256, AttrSpec("default,underline", "default", underline_color="default"), "\x1b[0;39;4;49m"),
            (True, 256, AttrSpec("default", "default", underline_color="light red"), "\x1b[0;39;49m"),
        ):
            with self.subTest(underline_styles=underline_styles, spec=spec):
                screen = urwid.display.raw.Screen(underline_styles=underline_styles)
                screen.set_terminal_properties(colors=colors)
                self.assertEqual(expected, screen._attrspec_to_escape(spec))

    def test_underline_styles_property_drops_cached_escapes(self) -> None:
        """Draw the attributes again in the new form when set_terminal_properties() changes underline_styles."""
        screen = urwid.display.raw.Screen(underline_styles=False)
        aspec = AttrSpec("default,curly underline", "default")
        self.assertEqual("\x1b[0;39;4;49m", screen._attr_to_escape(aspec))
        screen.set_terminal_properties(underline_styles=True)
        self.assertEqual("\x1b[0;39;4:3;49m", screen._attr_to_escape(aspec))

    def test_terminal_property_attributes(self) -> None:
        """Read and replace the fields of one set of terminal properties, by attribute or set_terminal_properties().

        A setting cannot be deleted.
        """
        screen = urwid.display.raw.Screen(underline_styles=True)
        screen.set_terminal_properties(colors=256, hyperlinks=True)
        screen.back_color_erase = True
        self.assertEqual(
            (256, True, True, True),
            (screen.colors, screen.hyperlinks, screen.back_color_erase, screen.underline_styles),
        )
        properties = screen._terminal_properties
        self.assertEqual(
            (256, True, True, True),
            (properties.colors, properties.hyperlinks, properties.back_color_erase, properties.underline_styles),
        )
        screen.clear = mock.Mock()
        screen.set_terminal_properties(colors=256, hyperlinks=True)
        screen.clear.assert_not_called()
        with self.assertRaisesRegex(AttributeError, "colors is a setting of every screen"):
            del screen.colors
        self.assertEqual(256, screen.colors)

    def test_named_palette_attr_to_escape(self):
        # Bright foreground colors render either as bold or as a 90-series color depending on the
        # terminal, so bright_is_bold is pinned instead of inherited from the ambient TERM.
        for bright_is_bold, expected in ((True, "\x1b[0;1;32;1;44m"), (False, "\x1b[0;92;1;44m")):
            with self.subTest(bright_is_bold=bright_is_bold):
                s = urwid.display.raw.Screen()
                s.set_terminal_properties(colors=256, bright_is_bold=bright_is_bold)
                s.register_palette_entry("focus", "light green,bold", "dark blue")

                self.assertEqual(expected, s._attr_to_escape("focus"))

    def test_replaced_palette_drops_cached_escapes(self) -> None:
        """Draw a name removed by a palette replacement in default colors, not with its cached escape."""
        s = urwid.display.raw.Screen()
        s.set_terminal_properties(colors=16, bright_is_bold=False)
        s.register_palette([("plain", "dark red", "default")])
        self.assertEqual(RED, s._attr_to_escape("plain"))  # cached per name from here on

        s.register_palette([], replace=True)

        self.assertEqual(DEFAULT, s._attr_to_escape("plain"))

    def test_draw_screen_two_columns_wide_characters(self):
        """Drawing double width text on a two column screen used to raise IndexError."""
        s = urwid.display.raw.Screen()
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        s._started = True

        with set_temporary_encoding("utf-8"):
            canvas = urwid.Text("日本語").render((2,))
            s.draw_screen((2, canvas.rows()), canvas)

        self.assertEqual(3, canvas.rows())
        self.assertIn("語", "".join(written))

    def test_draw_screen_shows_cursor_when_set(self):
        s = urwid.display.raw.Screen()
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        s._started = True

        canvas = urwid.Edit("x").render((10,), focus=True)
        s.draw_screen((10, canvas.rows()), canvas)

        output = "".join(written)
        self.assertEqual((1, 0), canvas.cursor)
        self.assertIn(escape.SHOW_CURSOR, output)
        self.assertIn(escape.HIDE_CURSOR, output)

    def test_draw_screen_writes_the_cursor_shape_when_it_changes(self):
        """Write DECSCUSR for a changed shape only, the canvas cursor's own winning over the screen's default.

        The stop gives the terminal its own shape back, and the Linux console gets no shape.
        """
        canvas = urwid.Edit("x").render((10,), focus=True)
        shaped = urwid.CompositeCanvas(canvas)
        shaped.cursor_shape = "bar"
        for term, steps, expected, reset in (
            ("xterm-256color", ((None, canvas), (None, canvas)), ["", ""], ""),
            ("xterm-256color", (("underline", canvas), ("underline", canvas)), ["\x1b[4 q", ""], "\x1b[0 q"),
            ("xterm-256color", (("underline", shaped), ("underline", canvas)), ["\x1b[6 q", "\x1b[4 q"], "\x1b[0 q"),
            ("xterm-256color", (("block", canvas), (None, canvas)), ["\x1b[2 q", "\x1b[0 q"], ""),
            ("linux", (("block", shaped),), [""], ""),
        ):
            with self.subTest(term=term, steps=steps):
                s = urwid.display.raw.Screen()
                s.term = term
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None
                s._started = True
                shapes = []
                for default, drawn in steps:
                    s.set_cursor_shape(default)
                    written.clear()
                    s.screen_buf = None
                    s.draw_screen((10, drawn.rows()), drawn)
                    shapes.append("".join(re.findall(r"\x1b\[\d q", "".join(written))))
                self.assertEqual(expected, shapes)

                written.clear()
                s._restore_cursor_shape()
                self.assertEqual(reset, "".join(written))

        with self.assertRaises(ValueError):
            urwid.display.raw.Screen().set_cursor_shape("box")  # type: ignore[arg-type]

        # a frame write that fails part way may have set the shape, so the stop resets it and the next frame sets it
        for error in (errno.EINTR, errno.EIO):
            with self.subTest(errno=errno.errorcode[error]):
                s = urwid.display.raw.Screen()
                s.term = "xterm-256color"
                s.flush = lambda: None
                s._started = True
                s._terminal_changed = True

                def write(data: str, error: int = error) -> None:
                    if "\x1b[6 q" in data:
                        raise OSError(error, "write failed")

                s.write = write
                if error == errno.EINTR:
                    s.draw_screen((10, shaped.rows()), shaped)
                else:
                    with self.assertRaises(OSError):
                        s.draw_screen((10, shaped.rows()), shaped)
                self.assertIn("\x1b[0 q", s.stop_sequence())
                written = []
                s.write = written.append
                s.draw_screen((10, shaped.rows()), shaped)
                self.assertIn("\x1b[6 q", "".join(written))

    def test_draw_screen_replaces_control_characters(self):
        """Displayed text must not reach the terminal as C0 or C1 control sequences (e.g. OSC 52, CSI)."""
        for encoding in ("utf-8", "latin-1"):
            with self.subTest(encoding=encoding), set_temporary_encoding(encoding):
                s = urwid.display.raw.Screen()
                written: list[str] = []
                s.write = written.append
                s.flush = lambda: None

                # a canvas built directly, as Text leaves control characters out of the canvas it renders
                text = "a\x1b]0;t\x07 \x9d52;c;SGVsbG8=\x9c \x9b2J \x85é".encode(encoding)
                canvas = urwid.TextCanvas([text], maxcol=40)
                with mock.patch.object(s, "_started", True):
                    s.draw_screen((40, canvas.rows()), canvas)

                output = "".join(written)
                self.assertIn("a?]0;t? ?52;c;SGVsbG8=? ?2J ?é", output)
                self.assertFalse(any("\x80" <= char <= "\x9f" for char in output))

    def test_draw_screen_output_of_plain_and_raw_runs(self):
        """Pin the bytes written for plain attributes and application-injected charset "U" runs."""
        for windows in (False, True):
            with self.subTest(windows=windows), set_temporary_encoding("utf-8"):
                s = urwid.display.raw.Screen()
                s.set_terminal_properties(colors=16, bright_is_bold=False)
                s.back_color_erase = True
                s.register_palette([("plain", "dark red", "default")])

                self.assertEqual(
                    "\x1b)0\x1b[?25l\x1b[0;39;49m\x1b[H\x1b[1;1H"
                    "\x1b[0;31;49mab\x1b[0;39;49m\x1b]8;;https://a.example\x1b\\\x1b[0;31;49mcd\x1b[0;39;49m\x1b]8;;\x1b\\\x1b[K"
                    "\x1b[2;1H\x1b[0;31;49mxy\x1b[K"
                    f"\x1b[3;1Hpqrsu\x08{insert('t', windows=windows)}",
                    draw(s, raw_link_canvas(), windows=windows),
                )


class TestNormalBufferDraw(unittest.TestCase):
    """Tests for the rows a frame lands on in the normal buffer."""

    def test_row_of_no_width_sends_no_backspace(self) -> None:
        """A row whose text has no width leaves the cursor in the first column, where no backspace is sent.

        The row is a raw run of an escape sequence and trailing spaces, which are erased instead of written.
        A terminal that moves a backspace in the first column to the row above, as kitty does, would draw the next
        row one row too high.
        """
        s = urwid.display.raw.Screen()
        s._rows_used = 0
        terminal = LineTerminal(["shell"], 4, 10, reverse_wrap=True)
        canvas = runs_canvas([[(None, "U", b"\x1b[1m"), (None, None, b" " * 10)], [(None, None, b"x" + b" " * 9)]], 10)

        terminal.write(draw(s, canvas))

        self.assertEqual(["shell", "", "x", ""], terminal.text)

    def test_blank_row_with_a_background_is_drawn(self) -> None:
        """A blank row with a background color is drawn between two text rows and as the last row of the frame.

        A blank row in the default attributes below the text is left out.
        """
        s = urwid.display.raw.Screen()
        s._rows_used = 0
        s.register_palette_entry("bar", "default", "dark blue")
        terminal = LineTerminal(["shell"], 6, 10)
        bar = urwid.AttrMap(urwid.Divider(), "bar")
        pile = urwid.Pile([urwid.Text("a"), bar, urwid.Text("b"), bar, urwid.Divider()])

        terminal.write(draw(s, pile.render((10,))))

        self.assertEqual(["shell", "a", "", "b", "", ""], terminal.text)
        self.assertEqual([2, 4], terminal.styled_rows)
        self.assertEqual(3, s._rows_used)


class TestRawDisplayHyperlinks(unittest.TestCase):
    def test_hyperlinks_off_write_no_osc_8(self):
        """Adjacent runs that differ only by their hyperlink repeat their SGR once, and no OSC 8 is written."""
        plain = AttrSpec("dark red", "default")
        for windows in (False, True):
            with self.subTest(windows=windows), set_temporary_encoding("utf-8"):
                expected = draw(
                    link_screen(False),
                    runs_canvas([[("plain", None, b"ab"), (plain, None, b"cdef")]], 6),
                    windows=windows,
                )
                output = draw(
                    link_screen(False),
                    runs_canvas([[("plain", None, b"ab"), (LINK_A, None, b"cd"), (LINK_B, None, b"ef")]], 6),
                    windows=windows,
                )

                self.assertEqual(f"{DRAW_START}{RED}ab{RED}cdf\x08{insert('e', windows=windows)}", expected)
                self.assertEqual(f"{DRAW_START}{RED}ab{RED}cd{RED}f\x08{insert('e', windows=windows)}", output)

    def test_hyperlink_open_and_close(self):
        cursor_canvas = runs_canvas([[(LINK_A, None, b"ab")], [(None, None, b"cd")]], 2)
        cursor_canvas.cursor = (0, 1)
        cases = (
            (
                "attribute change and row end",
                runs_canvas(
                    [[("plain", None, b"ab"), (LINK_A, None, b"cd"), (LINK_B, None, b"ef")], [(None, None, b"      ")]],
                    6,
                ),
                f"{RED}ab{RED}{OPEN_A}cd{RED}{OPEN_B}ef{CLOSE}\x1b[2;1H{DEFAULT}\x1b[K",
            ),
            (
                "linked trailing spaces keep their cells",
                runs_canvas([[("plain", None, b"ab"), (LINK_A, None, b"  ")], [(None, None, b"    ")]], 4),
                f"{RED}ab{RED}{OPEN_A}  {CLOSE}\x1b[2;1H{DEFAULT}\x1b[K",
            ),
            (
                "each row reopens",
                runs_canvas([[(LINK_A, None, b"ab")], [(LINK_A, None, b"cd")], [(None, None, b"  ")]], 2),
                f"{RED}{OPEN_A}ab{CLOSE}\x1b[2;1H{RED}{OPEN_A}cd{CLOSE}\x1b[3;1H{DEFAULT}\x1b[K",
            ),
            (
                "explicit no link closes once",
                runs_canvas(
                    [
                        [
                            (LINK_A, None, b"ab"),
                            (AttrSpec(hyperlink=NO_HYPERLINK), None, b"cd"),
                            ("plain", None, b"ef"),
                        ],
                        [(None, None, b"  ")],
                    ],
                    6,
                ),
                f"{RED}{OPEN_A}ab{CLOSE}{DEFAULT}cd{RED}ef\x1b[2;1H{DEFAULT}\x1b[K",
            ),
            (
                "last row insert",
                runs_canvas([[(None, None, b"abc")], [("plain", None, b"x"), (LINK_A, None, b"yz")]], 3),
                f"abc\x1b[2;1H{RED}x{RED}{OPEN_A}z\x08{{y}}{CLOSE}",
            ),
            (
                "cursor",
                cursor_canvas,
                f"{RED}{OPEN_A}ab{CLOSE}\x1b[2;1H{DEFAULT}d\x08{{c}}\x1b[2;1H\x1b[?25h",
            ),
        )
        # {c} and {y} stand for the last cell of the screen, inserted as the platform does it
        for (name, canvas, expected), windows in itertools.product(cases, (False, True)):
            inserts = {cell: insert(cell, windows=windows) for cell in "cy"}
            with self.subTest(name, windows=windows), set_temporary_encoding("utf-8"):
                self.assertEqual(
                    f"{DRAW_START}{expected.format_map(inserts)}",
                    draw(link_screen(), canvas, windows=windows),
                )

    def test_hyperlinks_and_raw_runs(self):
        """OSC 8 bytes of charset "U" runs are written unchanged, and urwid's own link is reopened after them."""
        raw_open = OPEN_B.encode()
        raw_close = CLOSE.encode()
        cases = (
            (
                "raw link before an attribute link",
                runs_canvas(
                    [
                        [
                            (None, "U", raw_open),
                            ("plain", None, b"ab"),
                            (None, "U", raw_close),
                            (LINK_A, None, b"cd"),
                        ],
                        [(None, None, b"    ")],
                    ],
                    4,
                ),
                f"{OPEN_B}{RED}ab{DEFAULT}{CLOSE}{RED}{OPEN_A}cd{CLOSE}\x1b[2;1H{DEFAULT}\x1b[K",
            ),
            (
                "raw link across rows",
                runs_canvas(
                    [[("plain", None, b"ab"), (None, "U", raw_open)], [(None, "U", raw_close), ("plain", None, b"cd")]],
                    2,
                ),
                f"{RED}ab{DEFAULT}{OPEN_B}\x1b[2;1H{DEFAULT}{CLOSE}{RED}d\x08{{c}}",
            ),
            (
                "raw run inside an attribute link",
                runs_canvas(
                    [[(LINK_A, None, b"ab"), (LINK_A, "U", raw_open), (LINK_A, None, b"cd")], [(None, None, b"    ")]],
                    4,
                ),
                f"{RED}{OPEN_A}ab{OPEN_B}{RED}{OPEN_A}cd{CLOSE}\x1b[2;1H{DEFAULT}\x1b[K",
            ),
        )
        # {c} and {y} stand for the last cell of the screen, inserted as the platform does it
        for (name, canvas, expected), windows in itertools.product(cases, (False, True)):
            inserts = {cell: insert(cell, windows=windows) for cell in "cy"}
            with self.subTest(name, windows=windows), set_temporary_encoding("utf-8"):
                self.assertEqual(
                    f"{DRAW_START}{expected.format_map(inserts)}",
                    draw(link_screen(), canvas, windows=windows),
                )

    def test_linked_trailing_spaces_are_erased_with_hyperlinks_off(self):
        output = draw(
            link_screen(False),
            runs_canvas([[("plain", None, b"ab"), (LINK_A, None, b"  ")], [(None, None, b"    ")]], 4),
        )

        self.assertEqual(f"{DRAW_START}{RED}ab{RED}\x1b[K\x1b[2;1H{DEFAULT}\x1b[K", output)

    def test_screen_attrspec_shortcut_passes_the_hyperlink(self):
        screen = link_screen()

        self.assertEqual(
            AttrSpec("dark red", "default", 16, hyperlink="https://a.example"),
            screen.AttrSpec("dark red", "default", hyperlink="https://a.example"),
        )

    def test_hyperlink_change_redraws_only_its_row(self):
        screen = link_screen()
        draw(screen, runs_canvas([[(LINK_A, None, b"ab")], [("plain", None, b"cd")]], 2))

        output = draw(screen, runs_canvas([[(LINK_B, None, b"ab")], [("plain", None, b"cd")]], 2))

        self.assertEqual(f"\x1b[?25l{DEFAULT}\x1b[H\x1b[1;1H{RED}{OPEN_B}ab{CLOSE}", output)

    def test_set_hyperlinks_alone_clears_the_caches(self):
        screen = link_screen(False)
        screen.screen_buf = []
        self.assertEqual(RED, screen._attr_to_escape(LINK_A))

        screen.set_terminal_properties(hyperlinks=True)

        self.assertTrue(screen.hyperlinks)
        self.assertIsNone(screen.screen_buf)
        self.assertEqual(f"{RED}{OPEN_A}", screen._attr_to_escape(LINK_A))

    def test_stop_closes_a_hyperlink_when_hyperlinks_are_on(self):
        for hyperlinks in (False, True):
            with self.subTest(hyperlinks=hyperlinks):
                screen = link_screen(hyperlinks)
                written: list[str] = []
                screen.write = written.append
                screen.flush = lambda: None

                with mock.patch.object(screen, "_mouse_tracking"):
                    screen._stop_mouse_restore_buffer()

                output = "".join(written)
                self.assertEqual(hyperlinks, output.startswith(CLOSE))
                self.assertEqual(int(hyperlinks), output.count("\x1b]8"))
