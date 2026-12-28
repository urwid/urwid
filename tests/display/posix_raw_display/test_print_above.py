"""Lines printed above the frame of the POSIX raw screen in the terminal's normal buffer."""

from __future__ import annotations

import unittest

from tests.display.posix_raw_display.util import IS_WINDOWS, make_screen, normal_buffer_screen
from tests.display.raw_display.util import LineTerminal, draw_letters
from urwid.util import set_temporary_encoding


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestPrintAbove(unittest.TestCase):
    """raw.Screen.print_above() in the normal buffer, on the alternate screen and while stopped."""

    def test_print_above_writes_lines_above_the_frame(self) -> None:
        """The lines follow the shell's output, in the screen's palette, and the next frame is drawn once below them.

        Also when the frame scrolled the terminal, and when the lines and the frame scroll it again,
        which leaves the lines in the history.
        """
        height = 10
        for shell_lines in (2, 8):
            with self.subTest(shell_lines=shell_lines):
                shell = [f"shell {n}" for n in range(1, shell_lines + 1)]
                terminal = LineTerminal(shell, height, 10)
                s = normal_buffer_screen(self, terminal)
                s.register_palette_entry("red", "dark red", "default")
                draw_letters(s, "abc", 10, height)

                s.print_above(["one\n", ("red", "two")])
                self.assertEqual(shell[-1], [*terminal.history, *terminal.text][shell_lines - 1])
                draw_letters(s, "abc", 10, height)

                lines = [*terminal.history, *terminal.text]
                self.assertEqual([*shell, "one", "two", "a" * 10, "b" * 10, "c" * 10], lines[: shell_lines + 5])
                self.assertEqual([""] * (len(lines) - shell_lines - 5), lines[shell_lines + 5 :])
                # "two" is drawn in the palette's color, "one" above it in the default one
                two = terminal.text.index("two")
                self.assertEqual("one", terminal.text[two - 1])
                self.assertIn(two, terminal.styled_rows)
                self.assertNotIn(two - 1, terminal.styled_rows)

    def test_erase_from_the_first_row_leaves_no_copy_in_the_history(self) -> None:
        """A frame on the terminal's first row is erased without an erase of the whole screen.

        tmux copies a screen that is erased whole into its history.
        """
        height = 4
        for frame in ("abc", "a"):
            with self.subTest(frame=frame):
                terminal = LineTerminal([], height, 10, scroll_on_clear=True)
                s = normal_buffer_screen(self, terminal, erase_on_exit=True)
                draw_letters(s, frame, 10, height)

                for number in range(3):
                    s.print_above(f"line {number}")
                    draw_letters(s, frame, 10, height)

                lines = [f"line {number}" for number in range(3)]
                shown = [*terminal.history, *terminal.text]
                self.assertEqual([*lines, *(letter * 10 for letter in frame)], [row for row in shown if row])

                s.stop()
                shown = [*terminal.history, *terminal.text]
                self.assertEqual(lines, [row for row in shown if row])

    def test_print_above_writes_control_characters_as_question_marks(self) -> None:
        """A control character in the text cannot move the cursor or start a sequence; tab and line feed are kept."""
        terminal = LineTerminal(["shell"], 10, 20)
        s = normal_buffer_screen(self, terminal)

        s.print_above("a\x1b[2J\rb\x9bc\x07d\ne")

        self.assertEqual(["shell", "a?[2J?b?c?d", "e", ""], terminal.text[:4])
        self.assertEqual((3, 0), (terminal.row, terminal.col))

    def test_print_above_writes_c1_bytes_of_a_narrow_encoding_as_question_marks(self) -> None:
        """In cp1251, U+203A is written as 0x9b, which a terminal reading 8-bit controls takes as CSI."""
        written: list[str] = []
        s = make_screen()
        s.write = written.append
        s.flush = lambda: None

        with set_temporary_encoding("cp1251"):
            s.print_above("\u203a2J \u0436")

        self.assertEqual("?2J \u0436\r\n", written[-1])

    def test_print_above_ends_each_line_with_the_default_attributes(self) -> None:
        """A colored run across a line feed is reset before each line end, so no row is filled with its background.

        Bytes are cut into runs before they are decoded, so a character of several bytes does not move the colors.
        """
        # per case: the line ends written, and those right after a reset
        for label, markup, lines, resets in (
            ("run across line feeds", [("red", "a\nb\n")], 2, 2),
            ("bytes", [("red", "été".encode()), b" ok"], 1, 0),
        ):
            with self.subTest(label), set_temporary_encoding("utf-8"):
                written: list[str] = []
                s = make_screen()
                s.register_palette_entry("red", "dark red", "default")
                s.write = written.append
                s.flush = lambda: None

                s.print_above(markup)

                self.assertEqual(lines, written[-1].count("\r\n"))
                self.assertEqual(resets, written[-1].count("\x1b[0m\r\n"))
                if label == "bytes":
                    self.assertTrue(written[-1].endswith("été\x1b[0m ok\r\n"))

    def test_print_above_on_the_alternate_screen_or_stopped(self) -> None:
        """On the alternate screen nothing is written; while stopped the lines are written where the cursor is."""
        for case in ("alternate buffer", "stopped"):
            with self.subTest(case):
                written: list[str] = []
                s = make_screen()
                s.write = written.append
                s.flush = lambda: None
                s.start(alternate_buffer=case == "alternate buffer")
                if case == "stopped":
                    s.stop()
                written.clear()

                s.print_above("line")

                self.assertEqual([] if case == "alternate buffer" else ["line\r\n"], written)
                s.stop()
