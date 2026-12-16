from __future__ import annotations

import itertools
import unittest
from unittest import mock

import urwid
import urwid.ansi_parser
import urwid.vterm
from tests.display.test_multi import Colored
from tests.vterm.util import DEFAULT, TermTestBase
from urwid.util import set_temporary_encoding


class TermOscTest(TermTestBase):
    def test_set_title(self):
        self._the_title = None

        def _change_title(widget, title):
            self._the_title = title

        self.connect_signal("title")
        self.write("\\e]666parsed right?\\e\\te\\e]0;test title\007st1")
        self.expect("test1")
        self.expect_signal("test title")
        self.write("\\e];stupid title\\e\\\\e[0G\\e[2Ktest2")
        self.expect("test2")
        self.expect_signal("stupid title")
        # \xff, a lead byte no UTF-8 sequence uses, cut short by BEL; and the complete but overlong \xc0\x80
        for select_utf8, invalid in itertools.product(("", "\\e%G"), ("\xff", "\xc0\x80")):
            with self.subTest(select_utf8=select_utf8, invalid=invalid), set_temporary_encoding("utf-8"):
                self._sig_response = None
                self.write(f"\\ec{select_utf8}\\e]0;bad {invalid}\007test3")
                self.expect("test3")
                self.assertIsNone(self._sig_response, "a title that is not valid UTF-8 is not set, as in tmux")
        self.disconnect_signal("title")

    def test_progress(self):
        """Pass on OSC 9;4 as the "progress" signal, and ignore an invalid one and other OSC 9 commands."""
        self.connect_signal("progress")
        for label, body, expected in (
            ("normal", "9;4;1;40", ("normal", 40)),
            ("error, leading zeros", "09;04;02;007", ("error", 7)),
            ("indeterminate keeps no percent", "9;4;3;50", ("indeterminate", 0)),
            ("paused", "9;4;4;100", ("paused", 100)),
            ("removed", "9;4;0;55", (None, 0)),
            ("removed with a percent past 100", "9;4;0;255", (None, 0)),
            ("long zero padding", "9;4;1;" + "0" * 700 + "5", ("normal", 5)),
            ("more than three digits", "9;4;1;1000", None),
            ("no percent", "9;4;1", ("normal", 0)),
            ("no state", "9;4", (None, 0)),
            ("unknown state", "9;4;5;10", None),
            ("percent past 100", "9;4;1;101", None),
            ("not a number", "9;4;x;1", None),
            ("third field", "9;4;1;1;1", None),
            ("a notification", "9;hello", None),
        ):
            with self.subTest(label):
                self._sig_response = None
                self.write(f"\\ec\\e]{body}\\e\\x")
                self.expect("x")
                if expected is None:
                    self.assertIsNone(self._sig_response)
                else:
                    self.expect_signal(*expected)
        self.disconnect_signal("progress")

    def test_hyperlink(self):
        """Link the text after an OSC 8 command through SGR changes, and end the link at an empty or invalid one."""
        link = urwid.Hyperlink("https://urwid.org", id="a")
        for select_utf8 in ("", "\\e%G"):
            with self.subTest(select_utf8=select_utf8), set_temporary_encoding("utf-8"):
                self.write(
                    f"\\ec{select_utf8}\\e]8;id=a;https://urwid.org\\e\\\\e[1mab\\e[0mc\\e]8;;\\e\\d"
                    "\\e]8;;https://b.org\007e\\e]8;;bad\x7fbad\x18f\\e]8;;https://b.org\007g\\e]8;;bad\xff\007h"
                )
                self.expect(
                    [
                        [
                            (urwid.AttrSpec("default,bold", "default", hyperlink=link), None, b"a"),
                            (urwid.AttrSpec("default,bold", "default", hyperlink=link), None, b"b"),
                            (urwid.AttrSpec("default", "default", hyperlink=link), None, b"c"),
                            (DEFAULT, None, b"d"),
                            (urwid.AttrSpec("default", "default", hyperlink="https://b.org"), None, b"e"),
                            (urwid.AttrSpec("default", "default", hyperlink="https://b.org"), None, b"f"),
                            (urwid.AttrSpec("default", "default", hyperlink="https://b.org"), None, b"g"),
                            (DEFAULT, None, b"h"),
                        ]
                    ],
                    raw=True,
                )

    def test_hyperlink_not_in_blank_cells(self):
        """Leave erased cells unlinked, and end the link at an over-long OSC 8 command."""
        self.resize(4, 2)
        self.write("\\e[31m\\e]8;;https://urwid.org\\e\\ab\\e[K\n\\e[2K")
        self.write(f"\\e]8;;{'u' * urwid.vterm.MAX_OSC_LENGTH}\\e\\c")
        self.drain()
        blank = (urwid.AttrSpec("dark red", "default"), None, b" ")
        self.expect(
            [
                [
                    (urwid.AttrSpec("dark red", "default", hyperlink="https://urwid.org"), None, b"a"),
                    (urwid.AttrSpec("dark red", "default", hyperlink="https://urwid.org"), None, b"b"),
                    *[blank] * 2,
                ],
                [(urwid.AttrSpec("dark red", "default"), None, b"c"), *[blank] * 3],
            ],
            raw=True,
        )

    def test_control_characters_in_osc_are_ignored(self):
        """Neither execute a control character inside an OSC string nor take it into the body, as a terminal does."""
        self.connect_signal("title")
        self.write("a\\e]8;;https://ur\nwid.org\007L\\e]8;;\007\\e]0;t\r\x01i\b\ttle\007c")
        self.expect(
            [
                [
                    (DEFAULT, None, b"a"),
                    (urwid.AttrSpec("default", "default", hyperlink="https://urwid.org"), None, b"L"),
                    (DEFAULT, None, b"c"),
                ]
            ],
            raw=True,
        )
        self.expect_signal("title")
        self.disconnect_signal("title")

    def test_linux_palette_recolors_the_cells(self) -> None:
        """Draw the colors 0 to 15 and the default ones with the values the Linux palette sequence set.

        The cells written before the sequence change too, RIS keeps the palette, and ESC ] R sets it back.
        """

        def first_cells() -> list[urwid.AttrSpec | None]:
            return [attr for attr, _charset, _text in next(iter(self.term.term.content()))[:3]]

        self.write("\\e[31ma\\e[0mb\\e[38;5;9mc")
        self.term.wait_and_feed()
        unchanged = first_cells()
        self.write("\\e]P1ff8800\\e]P0102030\\e]P2gg0000")
        self.term.wait_and_feed()
        # the exact values, which the screen converts to the colors it draws; entry 9 keeps its slot
        self.assertEqual(
            [
                urwid.AttrSpec("#ff8800", "#102030", 2**24),
                urwid.AttrSpec("default", "#102030", 2**24),
                urwid.AttrSpec("h9", "#102030", 2**24),
            ],
            first_cells(),
        )
        self.assertTrue(first_cells()[2].foreground_high)

        self.write("\\ec\\e[31ma")
        self.term.wait_and_feed()
        self.assertEqual(urwid.AttrSpec("#ff8800", "#102030", 2**24), first_cells()[0])
        self.write("\\e]R")
        self.term.wait_and_feed()
        self.assertEqual(unchanged[0], first_cells()[0])

    def test_xterm_palette_osc(self) -> None:
        """Set, query and set back palette colors with OSC 4 and OSC 104 under xterm-256color.

        The replies are the ones xterm 407 sends for the same output.
        """
        for label, output, reply in (
            ("a query of a default color ended by BEL", "\\e]4;1;?\x07", b"\x1b]4;1;rgb:cdcd/0000/0000\x07"),
            ("a query ended by ST", "\\e]4;1;?\\e\\", b"\x1b]4;1;rgb:cdcd/0000/0000\x1b\\"),
            (
                "each query is answered on its own",
                "\\e]4;1;?;200;?\x07",
                b"\x1b]4;1;rgb:cdcd/0000/0000\x07\x1b]4;200;rgb:ffff/0000/d7d7\x07",
            ),
            ("rgb: scales each component", "\\e]4;1;rgb:f/8/0\x07\\e]4;1;?\x07", b"\x1b]4;1;rgb:ffff/8888/0000\x07"),
            ("rgb: with 3 digits", "\\e]4;1;rgb:123/456/789\x07\\e]4;1;?\x07", b"\x1b]4;1;rgb:1212/4545/7878\x07"),
            ("# gives the high bits", "\\e]4;1;#f80\x07\\e]4;1;?\x07", b"\x1b]4;1;rgb:f0f0/8080/0000\x07"),
            (
                "the prefix is case-insensitive",
                "\\e]4;11;RGB:12/34/56\x07\\e]4;11;?\x07",
                b"\x1b]4;11;rgb:1212/3434/5656\x07",
            ),
            (
                "an index is read as atoi reads it",
                "\\e]4;;?;x;?; 1;?;+2;?;3y;?\x07",
                (
                    b"\x1b]4;0;rgb:0000/0000/0000\x07\x1b]4;0;rgb:0000/0000/0000\x07\x1b]4;1;rgb:cdcd/0000/0000\x07"
                    b"\x1b]4;2;rgb:0000/cdcd/0000\x07\x1b]4;3;rgb:cdcd/cdcd/0000\x07"
                ),
            ),
            (
                "a spec with a space is not read",
                "\\e]4;1; rgb:11/22/33\x07\\e]4;1;?\x07",
                b"\x1b]4;1;rgb:cdcd/0000/0000\x07",
            ),
            (
                "rgb: ignores what follows a slash after the third component",
                "\\e]4;1;rgb:11/22/33/44\x07\\e]4;1;?\x07\\e]4;2;rgb:11/22/33//x\x07\\e]4;2;?\x07",
                b"\x1b]4;1;rgb:1111/2222/3333\x07\x1b]4;2;rgb:1111/2222/3333\x07",
            ),
            (
                "rgb: with text after the third component is not read",
                "\\e]4;1;rgb:11/22/33x\x07\\e]4;1;?\x07",
                b"\x1b]4;1;rgb:cdcd/0000/0000\x07",
            ),
            (
                "rgbi: encodes each linear intensity with the sRGB curve, after optional spaces",
                "\\e]4;1;rgbi:0/0.5/1\x07\\e]4;1;?\x07\\e]4;2;RGBI:1e-1/ .25/0.003/x\x07\\e]4;2;?\x07",
                b"\x1b]4;1;rgb:0000/bcbc/ffff\x07\x1b]4;2;rgb:5959/8989/0a0a\x07",
            ),
            (
                "rgbi: outside 0 to 1, in hexadecimal or with text after a number is not read",
                "\\e]4;1;rgbi:1.5/0/0\x07\\e]4;2;rgbi:-0.1/0/0\x07\\e]4;3;rgbi:0x1/0/0\x07"
                "\\e]4;4;rgbi:0.5/0.5/0.5x\x07\\e]4;5;rgbi:inf/0/0\x07\\e]4;1;?;2;?;3;?;4;?;5;?\x07",
                b"\x1b]4;1;rgb:cdcd/0000/0000\x07\x1b]4;2;rgb:0000/cdcd/0000\x07\x1b]4;3;rgb:cdcd/cdcd/0000\x07"
                b"\x1b]4;4;rgb:0000/0000/eeee\x07\x1b]4;5;rgb:cdcd/0000/cdcd\x07",
            ),
            ("a string that is not valid UTF-8 is ignored", "\\e]4;1;?\xff\x07", b""),
            ("a string with a control character is ignored", "\\e]4;1;\t?\x07", b""),
            ("a query before a NUL is answered", "\\e]4;1;?\x00\x07", b"\x1b]4;1;rgb:cdcd/0000/0000\x07"),
            ("entry 245 of the gray ramp", "\\e]4;245;?\x07", b"\x1b]4;245;rgb:8a8a/8a8a/8a8a\x07"),
            (
                "OSC 104 skips an index past 255",
                "\\e]4;1;rgb:11/22/33;2;rgb:44/55/66\x07\\e]104;1;300;2\x07\\e]4;1;?;2;?\x07",
                b"\x1b]4;1;rgb:cdcd/0000/0000\x07\x1b]4;2;rgb:0000/cdcd/0000\x07",
            ),
            (
                "an index with leading zeros",
                "\\e]4;007;rgb:11/22/33\x07\\e]4;7;?\x07",
                b"\x1b]4;7;rgb:1111/2222/3333\x07",
            ),
            (
                "a spec not read ends the sequence",
                "\\e]4;1;rgb:0/0/0\x07\\e]4;1;orange;2;rgb:11/22/33\x07\\e]4;1;?;2;?\x07",
                b"\x1b]4;1;rgb:0000/0000/0000\x07\x1b]4;2;rgb:0000/cdcd/0000\x07",
            ),
            (
                "an index past 255 ends the sequence",
                "\\e]4;300;rgb:11/11/11;3;rgb:44/55/66\x07\\e]4;3;?\x07",
                b"\x1b]4;3;rgb:cdcd/cdcd/0000\x07",
            ),
            (
                "OSC 104 sets the entries listed back",
                "\\e]4;1;rgb:aa/bb/cc;2;rgb:aa/bb/cc\x07\\e]104;1\x07\\e]4;1;?;2;?\x07",
                b"\x1b]4;1;rgb:cdcd/0000/0000\x07\x1b]4;2;rgb:aaaa/bbbb/cccc\x07",
            ),
            (
                "OSC 104 without a list sets them all back",
                "\\e]4;1;rgb:aa/bb/cc;2;rgb:aa/bb/cc\x07\\e]104\x07\\e]4;1;?;2;?\x07",
                b"\x1b]4;1;rgb:cdcd/0000/0000\x07\x1b]4;2;rgb:0000/cdcd/0000\x07",
            ),
            (
                "OSC 104 stops at an index not read",
                "\\e]4;1;rgb:aa/bb/cc\x07\\e]104;x;1\x07\\e]4;1;?\x07",
                b"\x1b]4;1;rgb:aaaa/bbbb/cccc\x07",
            ),
            (
                "RIS sets the palette back",
                "\\e]4;6;rgb:aa/bb/cc\x07\\ec\\e]4;6;?\x07",
                b"\x1b]4;6;rgb:0000/cdcd/cdcd\x07",
            ),
            (
                "DECSTR sets the palette back",
                "\\e]4;6;rgb:aa/bb/cc\x07\\e[!p\\e]4;6;?\x07",
                b"\x1b]4;6;rgb:0000/cdcd/cdcd\x07",
            ),
            (
                "the alternate screen keeps the palette",
                "\\e]4;6;rgb:aa/bb/cc\x07\\e[?1049h\\e]4;6;?\x07",
                b"\x1b]4;6;rgb:aaaa/bbbb/cccc\x07",
            ),
        ):
            with self.subTest(label):
                self.restart(term="xterm-256color")
                self.write(output)
                self.term.wait_and_feed()
                self.assertEqual(bytes(self.pty.from_widget), reply)

    def test_xterm_dynamic_colors(self) -> None:
        """Set, query and set back xterm's dynamic colors with OSC 10 to 19 and OSC 110 to 119.

        The display's default colors are black on white, as xterm's; the replies are the ones xterm 407 sends.
        Before the child sets them, 11, 14, 16 and 19 are the default background and the others the default
        foreground, as xterm starts them.
        """
        black, white = b"rgb:0000/0000/0000", b"rgb:ffff/ffff/ffff"
        for label, output, reply in (
            ("a query of each", "\\e]10;?\x07\\e]11;?\\e\\", b"\x1b]10;" + black + b"\x07\x1b]11;" + white + b"\x1b\\"),
            ("each item is the next color", "\\e]10;?;?\x07", b"\x1b]10;" + black + b"\x07\x1b]11;" + white + b"\x07"),
            ("a set, then a query of the next", "\\e]10;rgb:11/22/33;?\x07", b"\x1b]11;" + white + b"\x07"),
            ("a color not read is skipped", "\\e]10;orange;?\x07", b"\x1b]11;" + white + b"\x07"),
            ("an index with leading zeros", "\\e]010;?\x07", b"\x1b]10;" + black + b"\x07"),
            ("an empty item sets nothing", "\\e]10;\x07\\e]10;?\x07", b"\x1b]10;" + black + b"\x07"),
            ("# form", "\\e]10;#123\x07\\e]10;?\x07", b"\x1b]10;rgb:1010/2020/3030\x07"),
            (
                "OSC 110 sets the foreground back",
                "\\e]10;rgb:12/34/56\x07\\e]10;?\x07\\e]110\x07\\e]10;?\x07",
                b"\x1b]10;rgb:1212/3434/5656\x07\x1b]10;" + black + b"\x07",
            ),
            (
                "OSC 110 with a parameter is ignored",
                "\\e]10;rgb:44/55/66\x07\\e]110;x\x07\\e]10;?\x07",
                b"\x1b]10;rgb:4444/5555/6666\x07",
            ),
            (
                "the cursor color starts as the default foreground",
                "\\e]12;?\x07\\e]12;rgb:aa/00/00\x07\\e]12;?\x07\\e]112\x07\\e]12;?\x07",
                b"\x1b]12;" + black + b"\x07\x1b]12;rgb:aaaa/0000/0000\x07\x1b]12;" + black + b"\x07",
            ),
            (
                "13 to 19 start as the default foreground or background",
                "\\e]13;?;?;?;?;?;?;?\x07",
                b"".join(
                    b"\x1b]%d;%s\x07" % (number, color)
                    for number, color in zip(
                        range(13, 20), (black, white, black, white, black, black, white), strict=True
                    )
                ),
            ),
            (
                "13 to 19 are kept, one by one and in a chain",
                "\\e]19;rgb:0a/0b/0c\x07\\e]15;rgb:01/02/03;rgb:04/05/06\x07\\e]15;?;?\x07\\e]19;?\x07",
                b"\x1b]15;rgb:0101/0202/0303\x07\x1b]16;rgb:0404/0505/0606\x07\x1b]19;rgb:0a0a/0b0b/0c0c\x07",
            ),
            (
                "OSC 113 to 119 set them back",
                "\\e]17;rgb:01/02/03\x07\\e]117\x07\\e]17;?\x07",
                b"\x1b]17;" + black + b"\x07",
            ),
            (
                "their defaults do not follow OSC 10 and 11",
                "\\e]10;rgb:12/34/56;rgb:65/43/21\x07\\e]12;?;?;?\x07",
                b"\x1b]12;" + black + b"\x07\x1b]13;" + black + b"\x07\x1b]14;" + white + b"\x07",
            ),
            (
                "RIS, DECSTR and the alternate screen keep them",
                "\\e]11;rgb:44/55/66\x07\\ec\\e[!p\\e[?1049h\\e]11;?\x07",
                b"\x1b]11;rgb:4444/5555/6666\x07",
            ),
        ):
            with self.subTest(label):
                self.restart(term="xterm-256color")
                self.term.term.display_default_colors = ("rgb:0000/0000/0000", "rgb:ff/ff/ff")
                self.write(output)
                self.term.wait_and_feed()
                self.assertEqual(bytes(self.pty.from_widget), reply)

    def test_xterm_dynamic_color_unknown_is_not_answered(self) -> None:
        """Leave a query of a dynamic color the display does not report and the child did not set unanswered."""
        black = b"rgb:0000/0000/0000"
        for label, display, output, reply in (
            (
                "no display color, then one color set",
                (None, None),
                "\\e]10;?;?;?;?;?;?;?;?;?;?\x07\\e]11;rgb:01/02/03\x07\\e]10;?;?\x07",
                b"\x1b]11;rgb:0101/0202/0303\x07",
            ),
            (
                "only the display foreground",
                ("rgb:0/0/0", None),
                "\\e]10;?;?;?;?;?;?;?;?;?;?\x07",
                b"".join(b"\x1b]%d;%s\x07" % (number, black) for number in (10, 12, 13, 15, 17, 18)),
            ),
        ):
            with self.subTest(label):
                self.restart(term="xterm-256color")
                self.term.term.display_default_colors = display
                self.write(output)
                self.term.wait_and_feed()
                self.assertEqual(bytes(self.pty.from_widget), reply)

    def test_default_cells_keep_the_terminal_default_colors(self) -> None:
        """Draw the default cells in the terminal's own default colors, under an attribute map or a None palette entry.

        So the colors a query of OSC 10 and OSC 11 answers are the ones drawn.
        """
        self.restart(term="xterm-256color")
        self.write("a\\e[31mb")
        self.term.wait_and_feed()
        screen = urwid.display.raw.Screen()
        screen.register_palette([(None, "light gray", "dark green"), ("body", "white", "dark blue")])
        for label, widget in (
            ("attribute map of a palette name", urwid.AttrMap(self.term, "body")),
            ("attribute map of an AttrSpec", urwid.AttrMap(self.term, urwid.AttrSpec("white", "dark blue"))),
            ("palette entry for None", self.term),
        ):
            with self.subTest(label):
                cells = next(iter(widget.render(self.termsize).content()))[:3]
                self.assertEqual(
                    [DEFAULT, urwid.AttrSpec("dark red", "default"), DEFAULT],
                    [screen._drawn_attr(attr, 3, 256) for attr, _charset, _text in cells],
                )

    def test_xterm_dynamic_colors_draw_the_default_colors(self) -> None:
        """Draw the default foreground and background with the colors OSC 10 and OSC 11 set, under xterm-256color."""
        self.restart(term="xterm-256color")
        self.write("a\\e[31mb\\e]10;rgb:11/22/33\x07\\e]11;rgb:44/55/66\x07")
        self.term.wait_and_feed()
        self.assertEqual(
            [urwid.AttrSpec("#112233", "#445566", 2**24), urwid.AttrSpec("dark red", "#445566", 2**24)],
            [attr for attr, _charset, _text in next(iter(self.term.term.content()))[:2]],
        )

    def test_display_default_colors_learned_after_the_render_answer_the_child(self) -> None:
        """Answer a query with the screen's default colors as they are when the child asks, not at the last render."""
        self.restart(term="xterm-256color")
        screen = mock.Mock(colors=256, terminal_default_colors=(None, None))
        loop = mock.Mock(screen=screen)
        with mock.patch("urwid.event_loop.get_running_loop_or_none", return_value=loop):
            self.term.render(self.termsize, focus=False)
            screen.terminal_default_colors = (None, "rgb:ffff/ffff/ffff")
            self.write("\\e]11;?\x07")
            self.term.wait_and_feed()
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b]11;rgb:ffff/ffff/ffff\x07")

    def test_display_default_colors_through_a_multi_screen(self) -> None:
        """Answer a query with the background of the terminal attached to the multi-screen the loop draws on."""
        self.restart(term="xterm-256color")
        screen = urwid.display.multi.Screen()
        screen.attach(Colored((None, "rgb:ffff/ffff/ffff")))
        screen.start()
        self.addCleanup(screen.stop)
        with mock.patch("urwid.event_loop.get_running_loop_or_none", return_value=mock.Mock(screen=screen)):
            self.term.render(self.termsize, focus=False)
            self.write("\\e]11;?\x07")
            self.term.wait_and_feed()
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b]11;rgb:ffff/ffff/ffff\x07")

    def test_terminal_passes_the_display_default_colors(self) -> None:
        """Give the canvas the default colors of the screen the terminal is rendered on, and none for another screen."""
        for screen, colors in (
            (mock.Mock(colors=256, terminal_default_colors=("rgb:1/2/3", None)), ("rgb:1/2/3", None)),
            (mock.Mock(spec=["colors"], colors=256), (None, None)),
        ):
            with self.subTest(colors=colors):
                self.restart(term="xterm-256color")
                loop = mock.Mock(screen=screen)
                with mock.patch("urwid.event_loop.get_running_loop_or_none", return_value=loop):
                    self.term.render(self.termsize, focus=False)
                self.assertEqual(self.term.term.display_default_colors, colors)

    def test_linux_console_ignores_xterm_palette_osc(self) -> None:
        """Ignore OSC 4, OSC 104 and OSC 10 to 12 under the linux terminal type, as the Linux console does."""
        self.term.term.display_default_colors = ("rgb:0000/0000/0000", "rgb:ff/ff/ff")
        self.write("\\e]4;1;rgb:aa/bb/cc;2;?\x07\\e]104\x07\\e]10;rgb:11/22/33;?\x07")
        self.term.wait_and_feed()
        self.assertEqual(bytes(self.pty.from_widget), b"")
        self.assertEqual(self.term.term._palette, {})
        self.assertEqual(self.term.term._dynamic_colors, {})

    def test_xterm_palette_recolors_the_cells(self) -> None:
        """Draw the 256 palette colors OSC 4 set with their new values, underline colors included, not the defaults."""
        self.restart(term="xterm-256color")
        self.write("\\e[31ma\\e[0mb\\e[38;5;200;48;5;9mc\\e[0;4;58;5;3md")
        self.term.wait_and_feed()
        unchanged = [attr for attr, _charset, _text in next(iter(self.term.term.content()))[:4]]
        self.write(
            "\\e]4;1;rgb:ff/88/00;200;rgb:10/20/30;9;rgb:01/02/03;3;rgb:11/22/33;7;rgb:aa/aa/aa;0;rgb:bb/bb/bb\x07"
        )
        self.term.wait_and_feed()
        self.assertEqual(
            [
                urwid.AttrSpec("#ff8800", "default", 2**24),
                unchanged[1],
                urwid.AttrSpec("#102030", "#010203", 2**24),
                urwid.AttrSpec("default,underline", "default", 2**24, underline_color="#112233"),
            ],
            [attr for attr, _charset, _text in next(iter(self.term.term.content()))[:4]],
        )

    def test_palette_set_split_across_writes(self) -> None:
        """Execute a control inside an OSC palette set that arrives over several writes, which continues it."""
        self.write("ab\\e]P")
        self.write("0\r")
        self.write("ff0000c")
        self.expect("cb")

    def test_osc_controls_after_escape_and_in_display_ctrl_mode(self):
        """Execute a control after an ESC in an OSC string, keep DEL in it, and abort it at CAN with display_ctrl.

        DEL right after the ESC is ignored, as in xterm, so the ESC still starts the ST.
        display_ctrl leaves a control after the ESC executed, as the Linux console executes one inside a sequence.
        """
        self.connect_signal("title")
        self.write("a\\e]0;t\\e\n\\b")
        self.expect("a\nb")
        self.expect_signal("t")
        self.write("\\e]0;u\\e\t\\c")
        self.expect("a\nb       c")
        self.expect_signal("u")
        self.write("\\e]0;v\\e\x01\\")
        self.expect("a\nb       c")
        self.expect_signal("v")
        self.write("\\e]0;ti\x7ftle\007")
        self.expect("a\nb       c")
        self.expect_signal("ti\x7ftle")
        # the DEL in a write of its own, after the one that ends with the ESC
        self.write("\\e]0;w\\e")
        self.write("\x7f\\d")
        self.expect("a\nb       cd")
        self.expect_signal("w")
        self._sig_response = None
        self.term.term.modes.display_ctrl = True
        self.write("\\e]0;x\x18y\007")
        self.read()
        self.assertIsNone(self._sig_response)
        self.write("\\e]0;z\\e\x7f\\")
        self.read()
        self.expect_signal("z")
        self.write("\\e]0;s\\e\r\\")
        self.read()
        self.expect_signal("s")
        self.assertEqual(0, self.term.term.term_cursor[0])
        self.disconnect_signal("title")

    def test_other_controls_are_ignored(self):
        """Ignore C0 control characters a terminal ignores, in text and inside an escape sequence, which continues."""
        self.write("a\x01b\\e[3\x011mR\\e\x01[0mc")
        red = urwid.AttrSpec("dark red", "default")
        self.expect(
            [[(DEFAULT, None, b"a"), (DEFAULT, None, b"b"), (red, None, b"R"), (DEFAULT, None, b"c")]], raw=True
        )

    def test_title_in_output_encoding(self):
        """Decode a title from the encoding UTF-8 input is converted to, so it survives a non-UTF-8 locale."""
        old_encoding = urwid.util.get_encoding()
        urwid.set_encoding("latin-1")
        self.addCleanup(urwid.set_encoding, old_encoding)
        self.connect_signal("title")
        self.write("\\e%G\\e]0;caf\xc3\xa9\007")
        self.read()
        self.expect_signal("caf\xe9")
        # every byte is valid Latin-1, so only the UTF-8 decoding can tell that \xff is not a character
        self._sig_response = None
        self.write("\\e]0;bad \xff\007")
        self.read()
        self.assertIsNone(self._sig_response, "a title that is not valid UTF-8 is not set, as in tmux")
        self.disconnect_signal("title")

    def test_c1_characters_in_title_are_kept(self):
        """Keep U+0080 to U+009F inside an OSC string as part of the title, as tmux does with UTF-8 input."""
        self.connect_signal("title")
        self.write("\\e]0;t\xc2\x9c\xc2\x9ble\007")
        self.read()
        self.expect_signal("t\x9c\x9ble")
        self.disconnect_signal("title")

    def test_unterminated_osc_ends_at_escape(self):
        """End an OSC string unapplied at an ESC not followed by a backslash, and parse what follows."""
        self.connect_signal("title")
        for chunks in (["a\\e]0;title\\e[31mred"], ["a\\e]0;title\\e", "[31mred"]):
            with self.subTest(chunks=chunks):
                for chunk in chunks:
                    self.write(chunk)
                    self.read()
                self.expect(
                    [
                        [
                            (DEFAULT, None, b"a"),
                            *[(urwid.AttrSpec("dark red", "default"), None, c) for c in (b"r", b"e", b"d")],
                        ]
                    ],
                    raw=True,
                )
                self.assertIsNone(self._sig_response)
                self.write("\\e[0m\\e[H\\e[2J")
        self.disconnect_signal("title")

    def test_osc_terminated_by_st_across_chunks(self):
        """Apply an OSC title whose ESC backslash terminator is split across two reads."""
        self.connect_signal("title")
        self.write("\\e]0;title\\e")
        self.read()
        self.assertEqual(self.term.term.escbuf, b"0;title\x1b")
        self.assertIsInstance(self.term.term.escbuf, bytes)
        self.write("\\rest")
        self.expect("rest")
        self.expect_signal("title")
        self.disconnect_signal("title")

    def test_parse_escape_feeds_the_sequence_being_read(self):
        """Feed one character to the sequence being read, as parse_escape did in urwid 5.1.3."""
        canvas = urwid.TermCanvas(10, 3, self.term)
        canvas.parse_escape(b"A")
        self.assertEqual((0, 0), canvas.term_cursor, "outside a sequence nothing is written")
        canvas.within_escape = True
        canvas.parsestate = 1
        canvas.escbuf = bytearray(b"2")
        canvas.parse_escape(b"C")
        self.assertEqual((2, 0), canvas.term_cursor)
        self.assertFalse(canvas.within_escape)
        canvas.within_escape = True
        canvas.parsestate = 1
        canvas.parse_escape(b"\n")
        self.assertEqual((2, 0), canvas.term_cursor, "a control character abandons the sequence unexecuted")
        self.assertFalse(canvas.within_escape)

    def test_title_never_contains_escape(self):
        """Take the title from the OSC string an ESC starts, not from the unterminated one before it."""
        self.connect_signal("title")
        self.write("\\e]0;ti\\e")
        self.read()
        self.write("]0;tle\007x")
        self.expect("x")
        self.expect_signal("tle")
        self.disconnect_signal("title")

    def test_command_strings_are_discarded(self) -> None:
        """Discard a DCS, SOS, PM or APC string up to its ST, ignoring BEL in it, as xterm does."""
        self.beeped = False
        urwid.connect_signal(self.term, "beep", self.caught_beep)
        red = urwid.AttrSpec("dark red", "default")
        for label, chunks, line in (
            ("DCS", [r"a\eP1;1|17/ab\e\b"], [(DEFAULT, None, b"a"), (DEFAULT, None, b"b")]),
            ("SOS", [r"a\eXsos\e\b"], [(DEFAULT, None, b"a"), (DEFAULT, None, b"b")]),
            ("PM", [r"a\e^pm\e\b"], [(DEFAULT, None, b"a"), (DEFAULT, None, b"b")]),
            (
                "APC, as in the kitty graphics protocol",
                [r"a\e_Gf=24;AAAA\e\b"],
                [(DEFAULT, None, b"a"), (DEFAULT, None, b"b")],
            ),
            ("ST across reads", [r"a\ePx\e", r"\b"], [(DEFAULT, None, b"a"), (DEFAULT, None, b"b")]),
            ("BEL inside", ["a\\ePx\x07y\\e\\b"], [(DEFAULT, None, b"a"), (DEFAULT, None, b"b")]),
            ("CAN aborts the string", ["a\\ePx\x18b"], [(DEFAULT, None, b"a"), (DEFAULT, None, b"b")]),
            (
                "an ESC ends the string and starts a sequence",
                [r"a\ePx\e[31mb"],
                [(DEFAULT, None, b"a"), (red, None, b"b")],
            ),
            ("a control after an ESC inside is executed", ["a\\ePx\\e\b\\b"], [(DEFAULT, None, b"b")]),
        ):
            with self.subTest(label):
                self.restart()
                for chunk in chunks:
                    self.write(chunk)
                    self.read()
                self.expect([line], raw=True)
                self.assertEqual(bytes(self.pty.from_widget), b"")
        self.assertFalse(self.beeped)

    def test_escape_with_intermediate_bytes_is_read_whole(self) -> None:
        """Read an escape sequence with any intermediate bytes up to its final byte, printing none of it."""
        for sequence in (
            r"\e G",
            r"\e F",
            r"\e*0",
            r"\e+B",
            r"\e-A",
            r"\e(%5",
            r"\e%/G",
            r"\e*E",
            r"\e+Z",
            r"\e*7",
            r"\e-M",
            r"\e.H",
            r"\e 7",
        ):
            with self.subTest(sequence=sequence):
                self.restart()
                self.write(rf"a{sequence}b")
                self.expect("ab")
                # a final byte that is a single-character sequence of its own, such as DECID, is not run
                self.assertEqual(bytes(self.pty.from_widget), b"")
                self.assertIsNone(self.term.term.saved_cursor)


if __name__ == "__main__":
    unittest.main()
