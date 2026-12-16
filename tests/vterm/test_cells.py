from __future__ import annotations

import typing
import unittest
from unittest import mock

import urwid
import urwid.ansi_parser
import urwid.vterm
from tests.vterm.util import DEFAULT, ST, TermTestBase
from urwid.util import set_temporary_encoding

try:
    from urwid.display import curses as curses_display
except ImportError:  # no stdlib curses on this platform
    curses_display = None


class TermCharsetsAndCellsTest(TermTestBase):
    def test_charset_designation(self) -> None:
        """Draw with the DEC special graphics set while it is designated as G0."""
        self.write(r"\e(0q\e(Bq")
        self.expect([[(DEFAULT, "0", b"q"), (DEFAULT, None, b"q")]], raw=True)

    def test_g2_and_g3_shifts(self) -> None:
        """Draw from G2 and G3 with the locking shifts LS2 and LS3, and for one character with SS2 and SS3."""
        dec = (DEFAULT, "0", b"q")
        ascii_q = (DEFAULT, None, b"q")
        for label, data, line in (
            ("SS2 shifts one character", r"\e*0q\eNqq", [ascii_q, dec, ascii_q]),
            ("SS3 shifts one character", r"\e+0q\eOqq", [ascii_q, dec, ascii_q]),
            ("SS2 returns to the locking shift in effect", "\\e*0\x0e\\eNqq", [dec, dec]),
            ("a designation during SS2 keeps it a single shift", r"\e*0\eN\e(Bqq", [dec, ascii_q]),
            ("SGR 10 during SS2 keeps it a single shift", r"\e*0\eN\e[10mqq", [dec, ascii_q]),
            ("SI during SS2 changes the slot it returns to", "\\e*0\x0e\\eN\x0fqq", [dec, ascii_q]),
            ("LS2 and LS3 stay until SI", "\\e*0\\e+0\\enq\\eoq\x0fq", [dec, dec, ascii_q]),
            ("a 96-character set is drawn as the default set", "\\e)0\\e-A\\e.A\\e/A\x0eq\\enq", [ascii_q, ascii_q]),
            ("RIS resets G2 and G3", r"\e*0\ec\enq", [ascii_q]),
            (
                "the VT100 level ignores the shifts, as xterm does",
                r'\e[61"p\e*0\e+0\enq\eNq\eoq\eOq',
                [ascii_q] * 4,
            ),
            ("the VT200 level takes the shifts, as xterm does", r'\e[62;1"p\e*0\enq', [dec]),
        ):
            with self.subTest(label):
                self.restart()
                self.write(data)
                self.expect([line], raw=True)

    def test_designation_after_decsc_does_not_change_the_saved_charsets(self) -> None:
        """Restore the character sets DECSC saved, also after a designation made between DECSC and DECRC."""
        self.write("\\e7\\e(0\\e8\x0fq")
        self.expect([[(DEFAULT, None, b"q")]], raw=True)

    def test_cursor_style_is_drawn_after_decscusr(self) -> None:
        """Draw the cursor cell in the style DECSCUSR set instead of the display's cursor, until DECSTR or RIS."""
        reverse = urwid.AttrSpec("default,standout", "default")
        underline = urwid.AttrSpec("default,underline", "default")
        red_reverse = urwid.AttrSpec("dark red,standout", "default")
        for label, data, cell, cursor in (
            ("the display's cursor before a DECSCUSR", r"AB\e[1;1H", (DEFAULT, None, b"A"), (0, 0)),
            ("a block in reverse video", r"AB\e[1;1H\e[2 q", (reverse, None, b"A"), None),
            ("a blinking underline drawn steady", r"AB\e[1;1H\e[3 q", (underline, None, b"A"), None),
            ("a bar in reverse video", r"AB\e[1;1H\e[6 q", (reverse, None, b"A"), None),
            (
                "a reverse cell drawn back to normal",
                r"\e[7mA\e[0mB\e[1;1H\e[2 q",
                (urwid.AttrSpec("default", "default"), None, b"A"),
                None,
            ),
            (
                "an underlined cell drawn without the underline",
                r"\e[4mA\e[0mB\e[1;1H\e[4 q",
                (urwid.AttrSpec("default", "default"), None, b"A"),
                None,
            ),
            ("the cell keeps its colour", r"\e[31mA\e[0mB\e[1;1H\e[2 q", (red_reverse, None, b"A"), None),
            ("a hidden cursor is not drawn", r"AB\e[1;1H\e[2 q\e[?25l", (DEFAULT, None, b"A"), None),
            ("DECSTR returns to the display's cursor", r"AB\e[1;1H\e[2 q\e[!p", (DEFAULT, None, b"A"), (0, 0)),
            ("RIS returns to the display's cursor", r"\e[2 q\ecAB\e[1;1H", (DEFAULT, None, b"A"), (0, 0)),
        ):
            with self.subTest(label):
                self.restart(10, 3)
                self.write(data)
                self.term.wait_and_feed()
                canvas = self.term.render(self.termsize, focus=True)
                self.assertEqual(next(iter(canvas.content()))[0], cell)
                self.assertEqual(canvas.cursor, cursor)
        # out of focus no cursor is drawn
        self.restart(10, 3)
        self.write(r"AB\e[1;1H\e[2 q")
        self.term.wait_and_feed()
        self.assertEqual(next(iter(self.term.render(self.termsize, focus=False).content()))[0], (DEFAULT, None, b"A"))

    def test_cursor_style_is_reported_with_report(self) -> None:
        """With cursor_shapes="report", a DECSCUSR style is the canvas's cursor shape, and the cells stay as written."""
        for label, data, shape in (
            ("the display's default before a DECSCUSR", r"AB\e[1;1H", None),
            ("a block", r"AB\e[1;1H\e[2 q", "block"),
            ("a blinking underline", r"AB\e[1;1H\e[3 q", "blinking underline"),
            ("a bar", r"AB\e[1;1H\e[6 q", "bar"),
            ("0 is a blinking block, as in xterm", r"AB\e[1;1H\e[0 q", "blinking block"),
        ):
            with self.subTest(label):
                self.restart(10, 3, cursor_shapes="report")
                self.write(data)
                self.term.wait_and_feed()
                canvas = self.term.render(self.termsize, focus=True)
                self.assertEqual((DEFAULT, None, b"A"), next(iter(canvas.content()))[0])
                self.assertEqual((0, 0), canvas.cursor)
                self.assertEqual(shape, canvas.cursor_shape)
        with self.subTest("DECSTR returns to the display's default"):
            self.restart(10, 3, cursor_shapes="report")
            self.write(r"AB\e[1;1H\e[6 q")
            self.term.wait_and_feed()
            self.assertEqual("bar", self.term.render(self.termsize, focus=True).cursor_shape)
            self.write(r"\e[!p")
            self.term.wait_and_feed()
            canvas = self.term.render(self.termsize, focus=True)
            self.assertEqual(((0, 0), None), (canvas.cursor, canvas.cursor_shape))
        with self.subTest("the shape follows the cursor, and comes back when the cursor is shown again"):
            self.restart(10, 3, cursor_shapes="report")
            self.write(r"AB\e[1;1H\e[4 q\e[2;3H")
            self.term.wait_and_feed()
            canvas = self.term.render(self.termsize, focus=True)
            self.assertEqual(((2, 1), "underline"), (canvas.cursor, canvas.cursor_shape))
            self.write(r"\e[?25l\e[?25h")
            self.term.wait_and_feed()
            canvas = self.term.render(self.termsize, focus=True)
            self.assertEqual(((2, 1), "underline"), (canvas.cursor, canvas.cursor_shape))
        with self.subTest("out of focus there is no cursor, and in focus again it has its shape"):
            self.assertIsNone(self.term.render(self.termsize, focus=False).cursor)
            canvas = self.term.render(self.termsize, focus=True)
            self.assertEqual(((2, 1), "underline"), (canvas.cursor, canvas.cursor_shape))
        with self.subTest("a cursor color is not drawn into the cells"):
            self.restart(10, 3, term="xterm-256color", cursor_shapes="report")
            self.write(r"AB\e]12;#ff0000\a\e[1;1H\e[2 q")
            self.term.wait_and_feed()
            canvas = self.term.render(self.termsize, focus=True)
            self.assertEqual((DEFAULT, None, b"A"), next(iter(canvas.content()))[0])
            self.assertEqual("block", canvas.cursor_shape)
        with self.subTest("a hidden cursor is not reported"):
            self.restart(10, 3, cursor_shapes="report")
            self.write(r"AB\e[1;1H\e[6 q\e[?25l")
            self.term.wait_and_feed()
            self.assertIsNone(self.term.render(self.termsize, focus=True).cursor)
        with self.subTest("anything else is refused"):
            with self.assertRaises(ValueError):
                urwid.Terminal(["/bin/false"], cursor_shapes="hide")  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                urwid.canvas.term.TermCanvas(10, 3, self.term, cursor_shapes="hide")  # type: ignore[arg-type]

    def test_redefined_entries_keep_the_other_slots(self) -> None:
        """A palette entry beside a 24-bit color keeps its slot, and becomes the exact value OSC 4 gives it."""
        for label, data in (
            ("one sequence", "\\e[38;5;196;58:5:46;4;48;2;1;2;3mA"),
            ("successive sequences", "\\e[48;2;1;2;3m\\e[38;5;196m\\e[58:5:46;4mA"),
        ):
            with self.subTest(label):
                self.restart(10, 3, term="xterm-256color")
                self.write(data)
                self.term.wait_and_feed()
                expected = urwid.AttrSpec("h196,underline", "#010203", 2**24, underline_color="h46")
                self.assertEqual(expected, next(iter(self.term.term.content()))[0][0])

                self.write("\\e]4;46;rgb:12/34/56\x07")
                self.term.wait_and_feed()
                cell = next(iter(self.term.term.content()))[0][0]
                self.assertEqual(
                    urwid.AttrSpec("h196,underline", "#010203", 2**24, underline_color="#123456"),
                    cell,
                )
                self.assertTrue(cell.foreground_high)

    def test_default_colors_drawn_beside_palette_entries(self) -> None:
        """OSC 11 replaces the default background only; the entries are drawn with their slots."""
        self.restart(10, 3, term="xterm-256color")
        self.write("\\e[38;5;1;58:5:2;4mA\\e]11;rgb:10/20/30\x07")
        self.term.wait_and_feed()
        attr = next(iter(self.term.term.content()))[0][0]
        screen = urwid.display.raw.Screen()
        screen.set_terminal_properties(underline_styles=True)
        for colors, background in ((256, "48;5;234"), (2**24, "48;2;16;32;48")):
            with self.subTest(colors=colors):
                screen.colors = colors
                self.assertEqual(f"\x1b[0;38;5;1;4;58:5:2;{background}m", screen._attr_to_escape(attr))

    def test_cursor_color_stays_visible_where_colors_are_not_drawn(self) -> None:
        """A cursor in the OSC 12 color differs from the same cell without it on screens that drop colors."""
        mono = urwid.display.raw.Screen()
        mono.set_terminal_properties(colors=1)
        plain_underline = urwid.display.raw.Screen()
        plain_underline.set_terminal_properties(colors=256, underline_styles=False)
        drawn: dict[str, typing.Callable[[urwid.AttrSpec | None], object]] = {
            "monochrome": mono._attr_to_escape,
            "no underline colors": plain_underline._attr_to_escape,
        }
        if curses_display is not None:
            curses_screen = curses_display.Screen()
            curses_screen.s = mock.Mock()
            curses_screen.has_color = True
            self.enterContext(mock.patch.object(curses_display.curses, "color_pair", side_effect=lambda n: n << 8))

            def curses_attr(attr: urwid.AttrSpec | None) -> int:
                curses_screen._setattr(attr)
                return curses_screen.s.attrset.call_args.args[0]

            drawn["curses"] = curses_attr
        for style in ("\\e[2 q", "\\e[4 q"):
            for cell in ("", "\\e[7m", "\\e[4m"):
                self.restart(10, 3, term="xterm-256color")
                self.write(f"{style}\\e]12;rgb:00/ff/00\x07{cell}AA\\e[0m\\e[1;1H")
                self.term.wait_and_feed()
                (cursor, *_), (reference, *_) = next(iter(self.term.render(self.termsize, focus=True).content()))[:2]
                for name, draw in drawn.items():
                    with self.subTest(style=style, cell=cell, screen=name):
                        self.assertNotEqual(draw(reference), draw(cursor))

    def test_cursor_style_is_drawn_in_the_cursor_color(self) -> None:
        """Draw the cursor DECSCUSR set in the color OSC 12 set, as xterm 407 draws it, under xterm-256color.

        The color is exact, whatever the screen draws; where it would be the only difference from the cell, the cursor
        is drawn as without a color.
        """
        true_colors = 2**24
        green = "\\e]12;rgb:00/ff/00\x07"
        block = urwid.AttrSpec("#00ff00,standout", "default", true_colors)
        for label, data, attr in (
            ("a block: the cell in the color, the text in the cell's background", "AB", block),
            ("a bar is drawn as a block", "AB\\e[6 q", block),
            (
                "a block keeps the cell's settings and takes its background color",
                "\\e[1;31;44mA\\e[0mB",
                urwid.AttrSpec("#00ff00,bold,standout", "dark blue", true_colors),
            ),
            (
                "a block keeps a palette entry of the cell",
                "\\e[38;5;100;48;5;200mA\\e[0mB",
                urwid.AttrSpec("#00ff00,standout", "h200", true_colors),
            ),
            (
                "a block on a reverse cell: the text in the cell's foreground",
                "\\e[7mA\\e[0mB",
                urwid.AttrSpec("default", "#00ff00", true_colors),
            ),
            (
                "a block on a cell of the cursor color: reverse video",
                "\\e[48;2;0;255;0mA\\e[0mB",
                urwid.AttrSpec("default,standout", "#00ff00", true_colors),
            ),
            (
                "an underline in the color",
                "AB\\e[4 q",
                urwid.AttrSpec("default,underline", "default", true_colors, underline_color="#00ff00"),
            ),
            (
                "an underline on an underlined cell: the underline is taken away",
                "\\e[4mA\\e[0mB\\e[4 q",
                urwid.AttrSpec("default", "default"),
            ),
            ("reverse video after OSC 112", "AB\\e]112\x07", urwid.AttrSpec("default,standout", "default")),
        ):
            with self.subTest(label):
                self.restart(10, 3, term="xterm-256color")
                # the block is set first, so a later DECSCUSR in data replaces it
                self.write(f"\\e[2 q{green}{data}\\e[1;1H")
                self.term.wait_and_feed()
                canvas = self.term.render(self.termsize, focus=True)
                self.assertEqual(next(iter(canvas.content()))[0], (attr, None, b"A"))

    def test_wide_and_combining_characters(self) -> None:
        """Give a wide character two cells and a combining character the cell before it.

        Which characters are wide is urwid's own width calculation, which differs between Unicode versions and so
        between terminals; the cases take characters whose width has not changed.
        """
        wide = "\u4e2d"
        for label, data, screen, cursor in (
            ("a wide character", wide, wide, (2, 0)),
            ("a character after a wide one", f"{wide}X", f"{wide}X", (3, 0)),
            ("a wide character in the last two columns", rf"\e[1;11H{wide}", " " * 10 + wide, (11, 0)),
            (
                "autowrap after a wide character in the last two columns",
                rf"\e[1;11H{wide}Y",
                " " * 10 + f"{wide}\nY",
                (1, 1),
            ),
            ("autowrap before a wide character in the last column", rf"\e[1;12H{wide}Y", f"\n{wide}Y", (3, 1)),
            ("no autowrap: dropped in the last column", rf"\e[?7l\e[1;12H{wide}Y", " " * 11 + "Y", (11, 0)),
            ("no autowrap: written in the last two columns", rf"\e[?7l\e[1;11H{wide}", " " * 10 + wide, (11, 0)),
            ("no autowrap: overwritten in the last column", rf"\e[?7l\e[1;11H{wide}Y", " " * 11 + "Y", (11, 0)),
            ("no autowrap: dropped past the last column", rf"\e[?7l\e[1;10H{wide}{wide}", " " * 9 + wide, (11, 0)),
            ("overwriting the first half", rf"{wide}\e[1;1HX", "X", (1, 0)),
            ("overwriting the second half", rf"{wide}\e[1;2HX", " X", (2, 0)),
            ("a wide character over a second half", rf"AB{wide}\e[1;4H{wide}", f"AB {wide}", (5, 0)),
            ("a wide character over two halves", rf"{wide}{wide}\e[1;2H{wide}", f" {wide}", (3, 0)),
            ("ICH in a wide character", rf"{wide}AB\e[1;2H\e[@", "   AB", (1, 0)),
            ("ICH before a wide character", rf"{wide}AB\e[1;1H\e[@", f" {wide}AB", (0, 0)),
            ("ICH pushing a wide character past the edge", rf"{'A' * 10}{wide}\e[1;1H\e[@", " " + "A" * 10, (0, 0)),
            ("DCH of the first half", rf"{wide}AB\e[1;1H\e[P", " AB", (0, 0)),
            ("DCH of the second half", rf"{wide}AB\e[1;2H\e[P", " AB", (1, 0)),
            ("DCH before a wide character", rf"A{wide}B\e[1;1H\e[P", f"{wide}B", (0, 0)),
            ("ECH of the first half", rf"{wide}AB\e[1;1H\e[X", "  AB", (0, 0)),
            ("ECH of the second half", rf"{wide}AB\e[1;2H\e[X", "  AB", (1, 0)),
            ("EL 1 of the first half", rf"{wide}AB\e[1;1H\e[1K", "  AB", (0, 0)),
            ("EL of the second half", rf"{wide}AB\e[1;2H\e[K", "", (1, 0)),
            ("insert mode", rf"ABC\e[1;1H\e[4h{wide}", f"{wide}ABC", (2, 0)),
            ("BS onto the second half", f"{wide}\bX", " X", (2, 0)),
            ("a tab onto the second half", rf"{wide * 3}\e[3g\e[1;4H\eH\e[1;1H" + "\tX", f"{wide} X{wide}", (4, 0)),
            ("DECCRA of a second half", rf"{wide}AB\e[1;2;1;3;1;2;1$v", f"{wide}AB\n A", (4, 0)),
            ("DECERA of a second half", rf"{wide}AB\e[1;2;1;2$z", "  AB", (4, 0)),
            ("DECFRA of a second half", rf"{wide}AB\e[88;1;2;1;2$x", " XAB", (4, 0)),
            ("DECIC in a wide character", rf"{wide}AB\e[1;2H\e['}}", "   AB", (1, 0)),
            ("DECDC in a wide character", rf"{wide}AB\e[1;2H\e['~", " AB", (1, 0)),
            ("DECSED keeps a protected wide character", rf'\e[1"q{wide}\e[0"q\e[?2J', wide, (2, 0)),
            ("an emoji", "\U0001f600X", "\U0001f600X", (3, 0)),
            ("a combining accent", "e\u0301X", "e\u0301X", (2, 0)),
            ("a combining accent at the start of a line, dropped", "\u0301X", "X", (1, 0)),
            ("a combining accent after the last column", "\\e[1;12He\u0301X", " " * 11 + "e\u0301\nX", (1, 1)),
            ("a combining accent on a wide character", f"{wide}\u0301X", f"{wide}\u0301X", (3, 0)),
            ("a combining accent on a blank", "e\\e[C\u0301X", "e \u0301X", (3, 0)),
            ("a zero width joiner", "a\u200dX", "a\u200dX", (2, 0)),
            ("a wide character after CR from the last column", f"{'A' * 12}\r{wide}", f"{wide}{'A' * 10}", (2, 0)),
            ("a wide character after BS from the last column", f"{'A' * 12}\b{wide}", f"{'A' * 10}{wide}", (11, 0)),
            (
                "a wide character after DECSTBM homes the cursor",
                rf"{'A' * 12}\e[1;3r{wide}",
                f"{wide}{'A' * 10}",
                (2, 0),
            ),
            ("a combining accent after CR from the last column, dropped", f"{'A' * 12}\r\u0301", "A" * 12, (0, 0)),
            (
                "no autowrap: a combining accent after the last column",
                "\\e[?7l\\e[1;11Hde\u0301",
                " " * 10 + "de\u0301",
                (11, 0),
            ),
            (
                "autowrap set after a write in the last column wraps",
                rf"\e[?7l{'A' * 12}\e[?7hB",
                "A" * 12 + "\nB",
                (1, 1),
            ),
            ("combining accents up to the cluster bound", "e" + "\u0301" * 40 + "X", "e" + "\u0301" * 31 + "X", (2, 0)),
            ("a combining accent on a DEC graphics character, dropped", "\\e(0q\u0301\\e(BX", "qX", (2, 0)),
        ):
            with self.subTest(label), set_temporary_encoding("utf-8"):
                self.restart(12, 3)
                self.write(data.encode().decode("iso8859-1"))
                self.assertEqual(self.read(), screen.encode())
                self.assertEqual(self.term.term.term_cursor, cursor)

        with set_temporary_encoding("utf-8"):
            self.restart(12, 3)
            self.write(rf"{wide}\e[1;1;1;1;1;2*y".encode().decode("iso8859-1"))
            self.read()
            self.assertEqual(
                bytes(self.pty.from_widget),
                b"\x1bP1!~FFC5\x1b\\",
                "DECRQCRA counts the first half as 0x1B and the second as a space, as xterm does",
            )

            self.restart(12, 3)
            self.write(rf"\e[11m{wide}".encode().decode("iso8859-1"))
            self.read()
            self.assertEqual(self.term.term.term[0][0][1], "U", "the IBM PC mapping stores a wide character in it")

            self.restart(12, 3)
            self.write(f"{'A' * 10}{wide}".encode().decode("iso8859-1"))
            self.read()
            self.resize(11, 3)
            self.assertEqual(self.read(), b"A" * 10, "a resize cutting a wide character in half leaves no half")

            self.restart(12, 3)
            self.write(rf"{wide}\e[D\e[2 q".encode().decode("iso8859-1"))
            self.term.wait_and_feed()
            first = next(iter(self.term.render(self.termsize, focus=True).content()))[0]
            self.assertEqual(
                first,
                (urwid.AttrSpec("default,standout", "default"), None, wide.encode()),
                "the cursor on the second half is drawn on the first",
            )

    def test_grapheme_clusters(self) -> None:
        """Give a grapheme cluster the cells urwid's width calculation draws it in, as kitty does.

        The widths come from urwid itself, since they differ between Unicode versions.
        """
        for label, cluster in (
            ("a zero width joiner sequence", "\U0001f468\u200d\U0001f469"),
            ("a flag", "\U0001f1fa\U0001f1f8"),
            ("a skin tone modifier", "\U0001f44d\U0001f3fd"),
            ("an emoji variation selector", "\u2764\ufe0f"),
            ("a keycap", "1\ufe0f\u20e3"),
            ("Hangul jamo", "\u1100\u1161\u11a8"),
            ("a Devanagari conjunct", "\u0915\u094d\u0937"),
            ("a Thai spacing mark", "\u0e01\u0e33"),
        ):
            with self.subTest(label), set_temporary_encoding("utf-8"):
                self.restart(12, 3)
                self.write(f"{cluster}X".encode().decode("iso8859-1"))
                self.assertEqual(self.read(), f"{cluster}X".encode())
                width = urwid.str_util.calc_width(cluster, 0, len(cluster))
                self.assertEqual(self.term.term.term_cursor, (width + 1, 0))
                self.assertEqual(
                    [cell[2] for cell in self.term.term.term[0][:width]],
                    [cluster.encode(), *[b""] * (width - 1)],
                    "the cluster is one cell, and its second half an empty one",
                )

        flag = "\U0001f1fa\U0001f1f8"
        heart = "\u2764\ufe0f"
        for label, data, screen, cursor in (
            ("a third regional indicator starts a cluster", f"{flag}\U0001f1e9X", f"{flag}\U0001f1e9X", (5, 0)),
            ("a cluster growing into the next cell", "\u2764AB\\e[1;2H\ufe0f", f"{heart}B", (2, 0)),
            (
                "a cluster growing in the last column moves to the next line",
                "\\e[1;12H\u2764\ufe0fX",
                f"\n{heart}X",
                (3, 1),
            ),
            (
                "a cluster cannot grow in the last column without autowrap",
                "\\e[?7l\\e[1;12H\u2764\ufe0f",
                " " * 11 + "\u2764",
                (11, 0),
            ),
            ("the second half joins the cluster", "\U0001f1fa\\e[1;3H\U0001f1f8X", f"{flag}X", (3, 0)),
            ("Hangul jamo that make no syllable take cells of their own", "\u1100\u1100X", "\u1100\u1100X", (5, 0)),
            ("a cluster growing in insert mode", "ABCD\\e[1;2H\\e[4h\u2764\ufe0fX", f"A{heart}XBCD", (4, 0)),
            ("a cluster growing over the first half of a wide character", "\u2764\u4e2d\\e[1;2H\ufe0f", heart, (2, 0)),
            ("a cluster moving from the bottom row scrolls", "\\e[3;12H\u2764\ufe0fX", f"\n\n{heart}X", (3, 2)),
        ):
            with self.subTest(label), set_temporary_encoding("utf-8"):
                self.restart(12, 3)
                self.write(data.encode().decode("iso8859-1"))
                self.assertEqual(self.read(), screen.encode())
                self.assertEqual(self.term.term.term_cursor, cursor)

        with set_temporary_encoding("utf-8"):
            # a cluster growing on a screen too narrow for it keeps its character
            self.restart(1, 3)
            self.write("\u2764\ufe0f".encode().decode("iso8859-1"))
            self.assertEqual(self.read(), "\u2764".encode())

            # a protected cluster stays protected when it grows into the next cell
            self.restart(12, 3)
            self.write('\\e[1"q\u2764\\e[0"q\ufe0f\\e[?2J'.encode().decode("iso8859-1"))
            self.assertEqual(self.read(), heart.encode())

    def test_scroll_up_and_down(self) -> None:
        """Scroll the scrolling region with SU and SD, keeping the cursor and the scrollback, as xterm does."""
        for label, data, screen, cursor in (
            ("SU", r"\e[S", "2\n3\n4\n5", (1, 4)),
            ("SU 2", r"\e[2S", "3\n4\n5", (1, 4)),
            ("SU 0 scrolls one line", r"\e[0S", "2\n3\n4\n5", (1, 4)),
            ("SU past the region clears it", r"\e[99S", "", (1, 4)),
            ("SU in the scrolling region", r"\e[2;4r\e[5;2H\e[S", "1\n3\n4\n\n5", (1, 4)),
            ("SD", r"\e[T", "\n1\n2\n3\n4", (1, 4)),
            ("SD 2 in the scrolling region", r"\e[2;4r\e[5;2H\e[2T", "1\n\n\n2\n5", (1, 4)),
            (
                "SD with more parameters is ignored, as xterm's mouse highlight tracking",
                r"\e[2;1T",
                "1\n2\n3\n4\n5",
                (1, 4),
            ),
            ("SU with ? is not SU", r"\e[?1S", "1\n2\n3\n4\n5", (1, 4)),
            ("SD 0 is ignored, as in xterm", r"\e[0T", "1\n2\n3\n4\n5", (1, 4)),
            ("SD with ? is not SD", r"\e[?1T", "1\n2\n3\n4\n5", (1, 4)),
            ("SD as ECMA-48 corrected it", r"\e[2^", "\n\n1\n2\n3", (1, 4)),
            ("SD as ECMA-48 corrected it, 0 scrolling one line, as in xterm", r"\e[0^", "\n1\n2\n3\n4", (1, 4)),
        ):
            with self.subTest(label):
                self.restart(10, 5)
                self.write("1\n2\n3\n4\n5" + data)
                self.expect(screen)
                self.assertEqual(self.term.term.term_cursor, cursor)
                self.assertEqual(len(self.term.term.scrollback_buffer), 0, "the lines scrolled off are not saved")

        self.restart(10, 5)
        self.write(r"\e[5;1H" + "A" * 10 + r"\e[SB")
        # the wrap at the bottom row scrolls once more
        self.expect("\n\n" + "A" * 10 + "\n\nB")
        self.assertEqual(self.term.term.term_cursor, (1, 4), "SU keeps a pending wrap")

    def test_c1_controls_in_utf8_are_dropped(self) -> None:
        """Neither run nor draw a C1 control written in UTF-8, as xterm and kitty do."""
        for label, data in (
            ("NEL", "AB\u0085C"),
            ("IND", "AB\u0084C"),
            ("RI", "AB\u008dC"),
            ("an unassigned one", "AB\u0081C"),
            ("CSI", "AB\u009b2DC"),
            ("OSC", "AB\u009d0;t\u009cC"),
        ):
            with self.subTest(label), set_temporary_encoding("utf-8"):
                self.restart(12, 3)
                self.write(data.encode().decode("iso8859-1"))
                text = data.encode("ascii", "ignore").decode()
                self.assertEqual(self.read(), text.encode())
                self.assertEqual(self.term.term.term_cursor, (len(text), 0))

        with set_temporary_encoding("iso8859-1"):
            # U+009B is byte 0x9B in this encoding, which a display would send to the host terminal as CSI
            self.restart(12, 3)
            self.write("\\e%GAB" + "\u009b2DC".encode().decode("iso8859-1"))
            self.assertEqual(self.read(), b"AB2DC")

        for label, data in (
            ("the IBM PC mapping designated", "\\e(UA\u0085B"),
            ("display control mode", "\\e[3hA\u0085B"),
        ):
            with self.subTest(f"drawn with {label}"), set_temporary_encoding("utf-8"):
                self.restart(12, 3)
                self.write(data.encode().decode("iso8859-1"))
                self.read()
                self.assertEqual(self.term.term.term_cursor, (3, 0))

    def test_column_operations(self) -> None:
        """Insert and delete columns in the scrolling region with DECIC, DECDC, DECBI and DECFI, as xterm does."""
        for label, sequence, rows, cursor in (
            ("DECIC at the cursor column", r"\e[1;3H\e[2'}", ["AB  CDEF"] * 4, (2, 0)),
            ("DECDC at the cursor column", r"\e[2;3H\e[2'~", ["ABEF"] * 4, (2, 1)),
            (
                "DECIC only in the scrolling region",
                r"\e[2;3r\e[2;3H\e['}",
                ["ABCDEF", "AB CDEF", "AB CDEF", "ABCDEF"],
                (2, 1),
            ),
            ("DECIC outside the scrolling region", r"\e[2;3r\e[1;3H\e['}", ["ABCDEF"] * 4, (2, 0)),
            ("DECBI at the left edge", r"\e[2;1H\e6", [" ABCDEF"] * 4, (0, 1)),
            ("DECBI elsewhere moves left", r"\e[2;3H\e6", ["ABCDEF"] * 4, (1, 1)),
            ("DECFI at the right edge", r"\e[2;10H\e9", ["BCDEF"] * 4, (9, 1)),
            ("DECFI elsewhere moves right", r"\e[2;3H\e9", ["ABCDEF"] * 4, (3, 1)),
        ):
            with self.subTest(label):
                self.restart(10, 4)
                self.write("ABCDEF\nABCDEF\nABCDEF\nABCDEF" + sequence)
                self.read()
                self.assertEqual([line.rstrip() for line in self.term.term.text], [row.encode() for row in rows])
                self.assertEqual(self.term.term.term_cursor, cursor)

    def test_soft_reset(self) -> None:
        """Reset the modes, the region, the attributes and the charsets DECSTR resets, keeping the cursor, as xterm."""
        self.write(r"\e[?1h\e[?25l\e[4h\e[?7l\e[2;4r\e[1;31m\e=\e(0\e[3;5H\e7\e[2;2H\e[!p")
        self.read()
        self.assertEqual(self.term.term.term_cursor, (1, 1))
        self.write(rf"\e[?1$p\e[?6$p\e[?7$p\e[?25$p\e[4$p\e[?66$p\eP$qm{ST}\eP$qr{ST}")
        self.read()
        self.assertEqual(
            bytes(self.pty.from_widget),
            b"\x1b[?1;2$y\x1b[?6;2$y\x1b[?7;1$y\x1b[?25;1$y\x1b[4;2$y\x1b[?66;2$y\x1bP1$r0m\x1b\\\x1bP1$r1;24r\x1b\\",
        )
        self.pty.from_widget.clear()
        # the cursor DECSC saved before is replaced by the home position with the reset attributes and charsets
        self.write(r"\e[2J\e8q\e[6n")
        self.read()
        self.assertEqual(self.term.term.term[0][0], (None, None, b"q"))
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[1;2R")

    def test_scrollback(self) -> None:
        """Scroll the view through the scrollback buffer within its bounds."""
        self.resize(10, 3)
        self.write("1\n2\n3\n4\n5")
        self.expect("3\n4\n5")
        self.term.term.scroll_buffer(up=True, lines=2)
        self.expect("1\n2\n3")
        self.term.term.scroll_buffer(up=False, lines=1)
        self.expect("2\n3\n4")
        self.term.term.scroll_buffer(up=True, lines=1000)
        self.assertEqual(self.term.term.scrolling_up, len(self.term.term.scrollback_buffer))
        self.term.term.scroll_buffer(up=False, lines=1000)
        self.assertEqual(self.term.term.scrolling_up, 0)
        self.expect("3\n4\n5")
        self.term.term.scroll_buffer(up=True)
        self.term.term.scroll_buffer(reset=True)
        self.expect("3\n4\n5")

        # lines pushed into the scrollback at the old width are shown at the current one
        for width in (6, 14):
            with self.subTest(width=width):
                self.resize(width, 3)
                self.term.term.scroll_buffer(up=True, lines=2)
                self.assertEqual({len(line) for line in self.term.term.content()}, {width})
                self.term.term.scroll_buffer(reset=True)
        # the padding of those lines does not take the attributes in effect now
        self.write(r"\e[41m")
        self.read()
        self.term.term.scroll_buffer(up=True, lines=2)
        self.assertEqual({cell for line in self.term.term.content() for cell in line[10:]}, {(DEFAULT, None, b" ")})
        self.term.term.scroll_buffer(reset=True)
        self.resize(14, 5)
        self.assertEqual({cell for line in self.term.term.term[:2] for cell in line[10:]}, {(None, None, b" ")})

    def test_scrollback_size(self) -> None:
        """Keep at most the given number of lines that scrolled off, the newest ones, and refuse a negative number."""
        for scrollback, view in ((2, "2\n3\n4"), (0, "4\n5\n6")):
            with self.subTest(scrollback=scrollback):
                self.restart(10, 3, scrollback=scrollback)
                self.write("1\n2\n3\n4\n5\n6")
                self.expect("4\n5\n6")
                self.term.term.scroll_buffer(up=True, lines=1000)
                self.expect(view)
        with self.assertRaises(ValueError):
            urwid.Terminal(["/bin/false"], main_loop=self.event_loop, scrollback=-1)


if __name__ == "__main__":
    unittest.main()
