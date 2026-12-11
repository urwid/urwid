from __future__ import annotations

import struct
import unittest
from unittest import mock

import urwid
import urwid.ansi_parser
import urwid.vterm
from tests.vterm.util import DEFAULT, FAKE_MASTER_FD, TermTestBase

try:
    import termios
except ImportError:  # Windows, where TermTestBase skips its tests
    termios = None  # type: ignore[assignment]


class TermRenditionAndScreensTest(TermTestBase):
    def test_sgr_colors(self) -> None:
        """Set the attributes of 16-colour, 256-colour and true-colour SGR sequences, brightening bold colours.

        A colour value of 0 is not a reset: the other attributes stay.
        """
        self.write(r"\e[1;4;7;31;42ma\e[0mb\e[38;5;100mc\e[0;38;2;1;2;3;48;2;4;5;6md\e[0;1;44m\e[38;5;0me")
        self.expect(
            [
                [
                    (urwid.AttrSpec("light red,bold,underline,standout", "dark green"), None, b"a"),
                    (DEFAULT, None, b"b"),
                    (urwid.AttrSpec("h100", "default", 256), None, b"c"),
                    (urwid.AttrSpec("#010203", "#040506", 2**24), None, b"d"),
                    (urwid.AttrSpec("h0,bold", "h4", 256), None, b"e"),
                ]
            ],
            raw=True,
        )

    def test_sgr_italics_and_strikethrough(self) -> None:
        self.write(r"\e[3;9ma\e[23mb\e[29mc")
        self.expect(
            [
                [
                    (urwid.AttrSpec("default,italics,strikethrough", "default"), None, b"a"),
                    (urwid.AttrSpec("default,strikethrough", "default"), None, b"b"),
                    (DEFAULT, None, b"c"),
                ]
            ],
            raw=True,
        )

    def test_sgr_overline(self) -> None:
        """SGR 53 turns overline on and SGR 55 off; SGR 24 leaves it."""
        self.write(r"\e[4;53ma\e[24mb\e[55mc")
        self.expect(
            [
                [
                    (urwid.AttrSpec("default,underline,overline", "default"), None, b"a"),
                    (urwid.AttrSpec("default,overline", "default"), None, b"b"),
                    (DEFAULT, None, b"c"),
                ]
            ],
            raw=True,
        )

    def test_csi_with_sub_parameters_or_intermediate_bytes_is_ignored_whole(self) -> None:
        """Ignore a whole CSI sequence other than SGR with sub-parameters, a private marker or intermediate bytes.

        ECMA-48 5.4 defines them; SGR is the one sequence that reads sub-parameters.
        """
        self.write(r"\e[2:1Ha\e[2 Bb\e[>4;1mc\e[=5cd\e[1$te\e[>1cf\e[?1mg")
        self.expect("abcdefg")
        self.assertIsNone(self.term.term.attrspec)
        self.assertEqual(bytes(self.pty.from_widget), b"")

    def test_sgr_sub_parameters(self) -> None:
        """Read the colors and the underline style SGR gives with sub-parameters, and ignore any other group.

        An ignored group leaves the other parameters of the sequence applied.
        """
        for label, sgr, attrspec in (
            ("palette color", r"\e[38:5:196m", urwid.AttrSpec("h196", "default", 256)),
            ("RGB color with a color space id", r"\e[48:2::1:2:3m", urwid.AttrSpec("default", "#010203", 2**24)),
            ("RGB color without one", r"\e[38:2:1:2:3m", urwid.AttrSpec("#010203", "default", 2**24)),
            ("curly underline", r"\e[1;4:3m", urwid.AttrSpec("default,bold,curly underline", "default")),
            ("double underline", r"\e[4:2m", urwid.AttrSpec("default,double underline", "default")),
            ("no underline", r"\e[4;1m\e[4:0m", urwid.AttrSpec("default,bold", "default")),
            (
                "underline color",
                r"\e[1;58:2::255:0:0;3m",
                urwid.AttrSpec("default,bold,italics", "default", 2**24, underline_color="#ff0000"),
            ),
            ("unknown group", r"\e[1;7:1;3m", urwid.AttrSpec("default,bold,italics", "default")),
        ):
            with self.subTest(label):
                self.restart()
                self.write(sgr + "x")
                self.expect([[(attrspec, None, b"x")]], raw=True)

    def test_sgr_color_arguments_are_no_sgr_codes(self) -> None:
        """Read the arguments of an extended color, also of the underline color, as the color and not as SGR codes."""
        for label, sgr, attrspec in (
            ("index 11 is no IBM PC character set", r"\e[38;5;11m", urwid.AttrSpec("h11", "default", 256)),
            (
                "RGB component 12 is no IBM PC character set",
                r"\e[48;2;10;11;12m",
                urwid.AttrSpec("default", "#0a0b0c", 2**24),
            ),
            ("underline color index", r"\e[58;5;196m", urwid.AttrSpec("default", "default", underline_color="h196")),
            (
                "underline color RGB",
                r"\e[58;2;9;4;7m",
                urwid.AttrSpec("default", "default", 2**24, underline_color="#090407"),
            ),
        ):
            with self.subTest(label):
                self.restart()
                self.write(sgr + "x")
                self.expect([[(attrspec, None, b"x")]], raw=True)
                self.assertFalse(self.term.term.modes.display_ctrl)
                self.assertFalse(self.term.term.charset.ibmpc_mapped)

    def test_private_form_of_a_command_without_one_is_ignored(self) -> None:
        """Ignore CSI ? 4 m (XTQMODKEYS), CSI ? s and CSI ? r (XTSAVE, XTRESTORE)."""
        self.write(r"a\e[s\e[2;1Hbc\e[?4md\e[?1se\e[?1r\e[uf")
        self.expect("af\nbcde")
        self.assertIsNone(self.term.term.attrspec)
        self.assertEqual(bytes(self.pty.from_widget), b"")

    def test_cursor_coords_follow_resize(self) -> None:
        """Report the cursor position constrained to the size being rendered."""
        self.write("abc")
        self.read()
        self.assertEqual(self.term.get_cursor_coords((80, 24)), (3, 0))
        self.assertEqual(self.term.get_cursor_coords((2, 24)), (1, 0))
        # a view scrolled back moves the cursor down with its row, and drops it once that row is not shown
        self.restart(10, 3)
        self.write("1\n2\n3\n4\n5\n6\\e[1;2H")
        self.read()
        for lines, coords in ((1, (1, 1)), (2, (1, 2)), (3, None)):
            with self.subTest(lines=lines):
                self.term.term.scroll_buffer(up=True, lines=lines)
                self.assertEqual(self.term.get_cursor_coords(self.termsize), coords)
                self.assertEqual(self.term.render(self.termsize, focus=True).cursor, coords)
                self.term.term.scroll_buffer(reset=True)

    def test_resize_keeps_the_cursor_on_its_line(self) -> None:
        """Keep the cursor and the saved cursor on their line across width changes and scrollback moves both ways."""
        self.write("a\nb\nc\\e[2;2H")
        # two rows: the blank rows below the cursor go first, then "a" moves into the scrollback
        for size, char in (((70, 24), "X"), ((70, 2), "Y"), ((80, 24), "Z")):
            self.read()
            self.resize(*size)
            self.write(char)
        self.expect("a\nbXYZ\nc")
        self.write(r"\e[2;2H\e7")
        self.read()
        self.resize(80, 2)
        self.write(r"\e8W")
        self.expect("bWYZ\nc")
        self.write(r"\e[1;3H\e7")
        self.read()
        self.resize(80, 24)
        self.write(r"\e8V")
        self.expect("a\nbWVZ\nc")
        # shrinking past the cursor's row and growing back leaves the cursor at the end of its line
        self.write("\\echello\nworld")
        for size in ((80, 1), (80, 24)):
            self.read()
            self.resize(*size)
        self.write("!")
        self.expect("hello\nworld!")
        # a view scrolled back past what a resize leaves in the scrollback is moved down, and still renders whole
        self.write("\\ec1\n2\n3\n4\n5")
        self.read()
        self.resize(80, 3)
        self.term.term.scroll_buffer(up=True, lines=2)
        self.resize(80, 5)
        self.assertEqual(self.term.term.scrolling_up, 0)
        self.assertEqual(5, len(list(self.term.render((80, 5)).content())))
        # a view scrolled back keeps its top line while a resize moves lines into the scrollback and back
        self.write("\\ec" + "\n".join(map(str, range(10))))
        self.read()
        self.term.term.scroll_buffer(up=True, lines=3)
        self.expect("2\n3\n4\n5\n6")
        self.resize(80, 3)
        self.expect("2\n3\n4")
        self.resize(80, 5)
        self.expect("2\n3\n4\n5\n6")

    def test_resize_adds_cells_without_attributes(self) -> None:
        """Fill the columns and rows a resize adds with cells that do not take the attributes in effect."""
        self.write(r"\e[41m")
        self.read()
        self.resize(90, 26)
        added = {cell for line in self.term.term.term[:24] for cell in line[80:]}
        added |= {cell for line in self.term.term.term[24:] for cell in line}
        self.assertEqual(added, {(None, None, b" ")})

    def test_resize_sets_the_pty_size_and_emits_resize(self) -> None:
        """Pass each new size to the pty and emit "resize" once per change."""
        on_resize = mock.Mock()
        urwid.connect_signal(self.term, "resize", on_resize)
        with mock.patch("urwid.vterm._pty.fcntl.ioctl", return_value=0) as ioctl:
            for size in ((100, 30), (100, 30), (60, 10)):
                self.resize(*size)
        sizes = [(100, 30), (60, 10)]
        self.assertEqual(on_resize.call_args_list, [mock.call(self.term, size) for size in sizes])
        self.assertEqual(
            ioctl.call_args_list,
            [
                mock.call(FAKE_MASTER_FD, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))
                for width, height in sizes
            ],
        )

    def test_alternate_screen(self) -> None:
        """Show the alternate screen while modes 47, 1047 and 1049 are set, keeping the main screen and its scrollback.

        The alternate screen keeps no scrollback. 1049 saves and restores the cursor, and clears the alternate screen
        on entering it. 1047 clears it on leaving it. 47 keeps it.
        """
        for mode, main, alternate in (
            ("47", "2   Z\n3\n4", "\n Y"),
            ("1047", "2   Z\n3\n4", ""),
            ("1049", "2\n3\n4Z", "\n Y"),
        ):
            with self.subTest(mode=mode):
                self.restart(10, 3)
                self.write("1\n2\n3\n4")
                self.read()
                # the alternate screen is shown from its first line on
                self.term.term.scroll_buffer(up=True)
                self.write(rf"\e[?{mode}hX")
                self.expect("\n\n X")
                self.assertTrue(self.term.term_modes.alternate_screen)
                self.write("\\e[2J\\e[3;2HY\n")
                self.expect("\n Y")
                self.term.term.scroll_buffer(up=True)
                self.expect("\n Y")
                self.write(rf"\e[1;5H\e[?{mode}lZ")
                self.expect(main)
                self.assertFalse(self.term.term_modes.alternate_screen)
                self.assertEqual(len(self.term.term.scrollback_buffer), 1)
                self.term.term.scroll_buffer(up=True)
                self.expect("1\n" + main.rsplit("\n", 1)[0])
                self.term.term.scroll_buffer(reset=True)
                self.write(r"\e[?47h")
                self.expect(alternate)

    def test_new_canvas_starts_on_the_main_screen(self) -> None:
        """Start a canvas on its main screen, with a scrollback, also for modes left on the alternate screen."""
        self.write(r"\e[?1049h")
        self.read()
        canvas = urwid.TermCanvas(10, 3, self.term)
        self.assertFalse(self.term.term_modes.alternate_screen)
        # the alternate screen keeps no scrollback
        self.assertGreater(canvas.scrollback_buffer.maxlen, 0)

    def test_reverse_video_covers_both_screens(self) -> None:
        """Show DECSCNM on whichever screen is switched to."""
        self.write(r"a\e[?47hb\e[?5h\e[?47l")
        self.assertTrue(self.rendered_standout()[0][0])
        self.write(r"\e[?5l\e[?47h")
        self.assertFalse(self.rendered_standout()[0][1])

    def test_reverse_video_is_applied_when_rendered(self) -> None:
        """Show every cell in standout while DECSCNM is on, and keep the stored cells as the child wrote them."""
        self.write(r"a\e[31mb\e[?5h")
        self.assertTrue(all(all(line) for line in self.rendered_standout()))
        self.assertFalse(any(attr is not None and attr.standout for attr, _, _ in self.term.term.term[0]))
        self.write(r"\e[?5l")
        self.read()
        self.assertEqual(
            list(self.term.render(self.termsize).content()),
            [
                [(DEFAULT if attr is None else attr, cs, text) for attr, cs, text in line]
                for line in self.term.term.term
            ],
        )

    def test_reverse_video_shows_the_text_written_after_the_change(self) -> None:
        """Show text written after DECSCNM is set, with no SGR sequence in between, in standout."""
        self.write(r"\e[31ma\e[?5hb")
        self.assertEqual(self.rendered_standout()[0][:2], [True, True])

    def test_reverse_video_off_keeps_the_reverse_attribute(self) -> None:
        """Keep the standout of text written with SGR 7 when DECSCNM is set and reset."""
        self.write(r"\e[7ma\e[mb\e[?5h\e[?5l")
        self.assertEqual(self.rendered_standout()[0][:2], [True, False])

    def test_reverse_video_covers_the_scrollback_view(self) -> None:
        """Show the lines scrolled back into view in standout while DECSCNM is on, and normal once it is off."""
        self.write("\n".join(str(number) for number in range(30)) + r"\e[?5h")
        self.read()
        self.term.term.scroll_buffer(up=True, lines=3)
        self.assertTrue(all(all(line) for line in self.rendered_standout()))
        self.write(r"\e[?5l")
        self.assertFalse(any(any(line) for line in self.rendered_standout()))

    def test_reset_turns_reverse_video_off(self) -> None:
        """Show the screen normally again after ESC c clears DECSCNM."""
        self.write(r"\e[?5h\ectext")
        self.assertFalse(any(any(line) for line in self.rendered_standout()))

    def test_reverse_video_change_touches_no_cell(self) -> None:
        """Change DECSCNM without reversing any attribute, so its cost does not grow with the screen area."""
        self.write("text")
        self.read()
        canvas = self.term.term
        with mock.patch.object(canvas, "reverse_attrspec", wraps=canvas.reverse_attrspec) as reverse_attrspec:
            self.write(r"\e[?5h\e[?5l" * 50)
            self.drain()
        self.assertEqual(reverse_attrspec.call_count, 0)

    def test_alternate_screen_resize(self) -> None:
        """Resize the main screen with the alternate one shown, restoring the cursor saved by 1049 to its line."""
        self.restart(10, 3)
        self.write("1\n2\n3\\e[?1049hA")
        self.read()
        self.resize(12, 2)
        self.expect("\n A")
        self.write(r"\e[?1049lZ")
        self.expect("2\n3Z")
        self.assertEqual({len(line) for line in self.term.term.content()}, {12})
        self.write(r"\e[?1049hB")
        self.read()
        self.resize(10, 3)
        self.write(r"\e[?1049lY")
        self.expect("1\n2\n3ZY")
        # the hidden main screen drops its blank rows below the cursor it was hidden with, as the screen shown does;
        # neither the alternate screen's cursor nor a cursor DECSC saved lower down keeps them
        for enter, leave, screen in ((r"\e[?1049h", r"\e[?1049l", "a\nbX"), (r"\e[?47h", r"\e[?47l", "a\nb\nX")):
            with self.subTest(enter=enter):
                self.restart(4, 5)
                self.write(r"\e[5;1H\e7\e[Ha" + "\nb" + enter + r"\e[5;1H")
                self.read()
                self.resize(4, 3)
                self.write(leave + "X")
                self.expect(screen)

    def test_reset_shows_the_main_screen(self) -> None:
        """Show the main screen on a reset, keeping its scrollback, and clear the alternate screen and the flags."""
        self.restart(10, 3)
        self.write("1\n2\n3\n4\\e[>1u\\e[?1049h\\e[>8ualt\\ec")
        self.expect("")
        self.assertFalse(self.term.term_modes.alternate_screen)
        self.assertEqual(self.term.term_modes.keyboard_flags, [])
        self.assertEqual(len(self.term.term.scrollback_buffer), 1)
        self.write(r"\e[?47h\e[?u")
        self.expect("")
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[?0u")


if __name__ == "__main__":
    unittest.main()
