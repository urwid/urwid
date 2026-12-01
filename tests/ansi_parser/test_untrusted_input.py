from __future__ import annotations

import unittest
from unittest import mock

from urwid.ansi_parser import (
    MAX_OSC_LENGTH,
    AnsiParser,
    ParsedLine,
    _parser,
    parse_ansi_line,
    parse_ansi_text,
    sgi_params_to_attrspec,
)
from urwid.display import AttrSpec


class UntrustedInputBoundsTest(unittest.TestCase):
    """Escape sequences from untrusted input cannot make the parser allocate without bound or raise.

    Each input is large enough to exceed the parser's limits, yet small enough to stay cheap if a limit regresses.
    """

    def test_cursor_right_and_absolute_column_are_bounded(self) -> None:
        """Cap the CSI C, a and I steps and the CSI G and ` columns."""
        for text in ("\x1b[100000Cx", "\x1b[100000ax", "\x1b[100000Ix", "\x1b[100000Gx", "ab\x1b[100000`x"):
            with self.subTest(text=text):
                line = parse_ansi_line(text)[0]
                self.assertLessEqual(len(line.text), 1025)
                self.assertTrue(line.text.endswith(" x"))

    def test_cursor_right_step_is_capped_on_long_lines(self) -> None:
        """Advance a cursor past a long line by the full step, capped per sequence."""
        line = parse_ansi_line("a" * 1500 + "\x1b[3Cy")[0]
        self.assertTrue(line.text.endswith("a   y"))
        line = parse_ansi_line("a" * 1500 + "\x1b[100000Cy")[0]
        self.assertEqual(1500 + 1024 + 1, len(line.text))

    def test_repeat_is_bounded(self) -> None:
        """Cap a REP at 1024 copies, and cut the copies at the padding limit however the text is fed.

        The limit is lowered, so the test reaches it without writing a million cells.
        """
        self.assertEqual("a" * 1025, parse_ansi_line("a\x1b[100000b")[0].text)
        budget = 16384
        text = "a\x1b[1024b" * 100
        with mock.patch.object(_parser, "_PADDING_BUDGET", budget):
            whole = AnsiParser()
            whole.feed(text)
            expected = whole.finalize()[0]
            for size in (1, 7):
                with self.subTest(size=size):
                    parser = AnsiParser()
                    for start in range(0, len(text), size):
                        parser.feed(text[start : start + size])
                    self.assertEqual(expected, parser.finalize()[0])
        self.assertLessEqual(len(expected.text), budget + 8 * len(text) + 100)
        self.assertIn("\x1b[1024b", [op.raw for op in expected.skipped if op.reason.startswith("padding limit")])

    def test_cursor_down_and_absolute_row_are_bounded(self) -> None:
        """Cap the CSI B and E steps and the CSI d and H rows and columns."""
        for text in ("\x1b[100000Bx", "\x1b[100000Ex", "\x1b[100000dx", "\x1b[100000;100000Hx"):
            with self.subTest(text=text):
                rows = parse_ansi_text(text).text.split("\n")
                self.assertLessEqual(len(rows), 1025)
                self.assertLessEqual(len(rows[-1]), 1024)
                self.assertTrue(rows[-1].endswith("x"))

    def test_cursor_down_step_is_capped_below_many_rows(self) -> None:
        """Advance a cursor below many newline rows by the full step, capped per sequence."""
        result = parse_ansi_text("\n" * 2000 + "\x1b[5Bx")
        self.assertEqual(2006, len(result.text.split("\n")))
        result = parse_ansi_text("\n" * 2000 + "\x1b[100000Bx")
        self.assertEqual(2000 + 1024 + 1, len(result.text.split("\n")))

    def test_overlong_csi_parameter_is_skipped(self) -> None:
        """Skip a CSI parameter longer than the default 4300-digit limit of int()."""
        result = parse_ansi_text("a\x1b[" + "9" * 5000 + "mb")
        self.assertEqual("ab", result.text)
        self.assertIsNone(result.last_attr)
        self.assertEqual(["unknown"], [op.kind for op in result.skipped])

    def test_unterminated_csi_buffer_is_bounded(self) -> None:
        """Stop buffering CSI parameters at the length bound."""
        parser = AnsiParser()
        parser.feed("\x1b[" + "1;" * 10000)
        self.assertLessEqual(len(parser._escbuf), 640)

    def test_unterminated_osc_buffer_is_bounded(self) -> None:
        """Stop buffering an OSC string at the length bound."""
        parser = AnsiParser()
        parser.feed("\x1b]0;" + "A" * 100000)
        self.assertLessEqual(len(parser._escbuf), 10000)

    def test_overlong_osc_is_skipped_up_to_its_terminator(self) -> None:
        """Skip an over-long OSC string, discarding it up to either terminator."""
        for terminator in ("\x07", "\x1b\\"):
            with self.subTest(terminator=terminator):
                result = parse_ansi_text("a\x1b]0;" + "A" * 10000 + terminator + "b")
                self.assertEqual(["unknown"], [op.kind for op in result.skipped])
                self.assertEqual("ab", result.text)
                self.assertIsNone(result.title)

    def test_out_of_range_extended_colours_are_ignored(self) -> None:
        """Ignore a 256-colour index or truecolour component outside 0..255."""
        for params in ([38, 5, 99999999], [48, 5, 256], [38, 2, 999, 999, 999], [48, 2, 0, 0, 256]):
            with self.subTest(params=params):
                self.assertIsNone(sgi_params_to_attrspec(params, None))
                # the colour's own parameters are consumed, the rest still applies
                self.assertEqual(AttrSpec("dark red", "default"), sgi_params_to_attrspec([*params, 31], None))

    def test_out_of_range_colour_through_parser(self) -> None:
        """Ignore out-of-range extended colours in parsed text."""
        result = parse_ansi_line("\x1b[38;5;99999999mX\x1b[38;2;999;999;999mY")[0]
        self.assertEqual("XY", result.text)
        self.assertIsNone(result.last_attr)

    def test_skipped_list_is_capped(self) -> None:
        """Record only the first 65536 skipped sequences, in both modes, also for a run of ESC bytes."""
        for text, first in (
            ("\x1b[2J" + "\x1b[K" * 70000, ["\x1b[2J", "\x1b[K"]),
            ("\x1b" * 70000, ["\x1b", "\x1b"]),
        ):
            for one_line in (True, False):
                with self.subTest(text=text[:4], one_line=one_line):
                    parser = AnsiParser(one_line=one_line)
                    parser.feed(text)
                    skipped = parser.finalize()[0].skipped
                    self.assertEqual(65536, len(skipped))
                    self.assertEqual(first, [op.raw for op in skipped[:2]])

    def test_skipped_cap_is_per_line_in_one_line_mode(self) -> None:
        """Start each line with an empty skipped list, so a full line does not cap the next one."""
        parser = AnsiParser(one_line=True)
        parser.feed("\x1b[K" * 70000 + "\n\x1b[K")
        lines = parser.finalize()
        self.assertEqual([65536, 1], [len(line.skipped) for line in lines])

    def test_column_padding_is_bounded(self) -> None:
        """Limit the cells padded to reach moved columns to 1024 * 1024 plus 8 per input character."""
        for unit in ("\n\x1b[1024Gx", "\x1b[1024Cx"):
            text = unit * 3000
            for one_line in (True, False):
                with self.subTest(unit=unit, one_line=one_line):
                    parser = AnsiParser(one_line=one_line)
                    parser.feed(text)
                    lines = parser.finalize()
                    cells = sum(len(line.text) - line.text.count("\n") for line in lines)
                    self.assertLessEqual(cells, 1024 * 1024 + 8 * len(text) + 3000)
                    skipped = [op for line in lines for op in line.skipped if op.raw == unit[-8:-1]]
                    self.assertTrue(skipped)

    def test_row_padding_is_bounded(self) -> None:
        """Limit the empty rows vertical moves insert, each counted as 8 cells."""
        text = "\x1b[1024Bx" * 500
        result = parse_ansi_text(text)
        rows = result.text.split("\n")
        self.assertLessEqual(8 * len(rows) + sum(map(len, rows)), 1024 * 1024 + 8 * len(text) + 500)
        self.assertEqual(500, "".join(rows).count("x"))
        self.assertIn("\x1b[1024B", [op.raw for op in result.skipped])

    def test_padding_cut_is_recorded_against_the_column_move(self) -> None:
        """Record a cut against the column move, not a vertical move one_line mode skips."""
        line = parse_ansi_line("\x1b[1024C" * 1100 + "\x1b[5Ax")[0]
        cut = [op.raw for op in line.skipped if op.reason.startswith("padding limit")]
        self.assertEqual(["\x1b[1024C"], cut)

    def test_padding_budget_spans_feed_calls(self) -> None:
        """Cut the padding at the same place however the text is split into feed calls."""
        for unit in ("\n\x1b[1024Gx", "\r\n\x1b[1024Gx", "\x1b[1024Cx", "\x1b[1024Bx"):
            text = unit * 3000
            whole = AnsiParser()
            whole.feed(text)
            expected = whole.finalize()[0]
            rows = expected.text.count("\n")
            cells = len(expected.text) - rows
            self.assertLessEqual(cells, 1024 * 1024 + 8 * len(text) + 3000)
            # the characters parsed grow the limit: an empty row costs 8 cells, see test_row_padding_is_bounded
            self.assertGreater(cells + 8 * rows, 1024 * 1024 + 4 * len(text))
            for size in (1, 7):
                with self.subTest(unit=unit, size=size):
                    parser = AnsiParser()
                    for start in range(0, len(text), size):
                        parser.feed(text[start : start + size])
                    self.assertEqual(expected, parser.finalize()[0])

    def test_sparse_full_screen_drawing_is_kept(self) -> None:
        """Keep the padding of a sparse drawing far below the padding limit."""
        result = parse_ansi_text("\x1b[1;1Htop\x1b[60;200Hmid\x1b[1000;1000Hend")
        expected = ["top"] + [""] * 58 + [" " * 199 + "mid"] + [""] * 939 + [" " * 999 + "end"]
        self.assertEqual(expected, result.text.split("\n"))
        self.assertEqual([], result.skipped)


class OscTerminationTest(unittest.TestCase):
    """An ESC inside an OSC string either starts the ST terminator or ends the string and starts a new sequence."""

    def _parse_chunked(self, chunks: list[str], one_line: bool) -> ParsedLine:
        parser = AnsiParser(one_line=one_line)
        for chunk in chunks:
            parser.feed(chunk)
        return parser.finalize()[0]

    def test_unterminated_osc_ends_at_escape(self) -> None:
        """End an OSC string at an ESC not followed by a backslash, unapplied, and parse what follows."""
        text = "a\x1b]0;title\x1b[31mred text\x07b"
        red = sgi_params_to_attrspec([31], None, unset_color="inherit")
        for one_line in (True, False):
            for split in range(len(text) + 1):
                with self.subTest(one_line=one_line, split=split):
                    line = self._parse_chunked([text[:split], text[split:]], one_line)
                    self.assertEqual("ared textb", line.text)
                    self.assertEqual([(None, 1), (red, 9)], line.attrib)
                    self.assertIsNone(line.title)
                    self.assertEqual(1, line.bel)
                    self.assertEqual([("unknown", "\x1b]0;title")], [(op.kind, op.raw) for op in line.skipped])

    def test_osc_terminated_by_st_across_feed_calls(self) -> None:
        """Apply an OSC title whose ESC backslash terminator is split across two feed calls."""
        for one_line in (True, False):
            with self.subTest(one_line=one_line):
                line = self._parse_chunked(["\x1b]0;title\x1b", "\\rest"], one_line)
                self.assertEqual("title", line.title)
                self.assertEqual("rest", line.text)

    def test_title_never_contains_escape(self) -> None:
        """Take the title from the OSC string an ESC starts, not from the unterminated one before it."""
        for one_line in (True, False):
            with self.subTest(one_line=one_line):
                line = self._parse_chunked(["\x1b]0;ti\x1b", "]0;tle\x07x"], one_line)
                self.assertEqual("tle", line.title)
                self.assertEqual("x", line.text)

    def test_control_characters_in_osc_are_ignored(self) -> None:
        """Neither execute a control character inside an OSC string nor take it into the body, as a terminal does."""
        link = AttrSpec(hyperlink="https://urwid.org")
        for control in ("\n", "\r", "\r\n", "\n\r", "\x00", "\x01", "\b", "\t"):
            text = f"a\x1b]8;;https://ur{control}wid.org\x07b\x1b]0;ti{control}tle\x07\x1b]8;;\x07c"
            for one_line in (True, False):
                for split in range(len(text) + 1):
                    with self.subTest(control=control, one_line=one_line, split=split):
                        line = self._parse_chunked([text[:split], text[split:]], one_line)
                        self.assertEqual("abc", line.text)
                        self.assertEqual([(None, 1), (link, 1), (None, 1)], line.attrib)
                        self.assertEqual("title", line.title)
                        self.assertEqual([], line.skipped)

    def test_osc_cancelled_by_can_and_sub(self) -> None:
        """Abort an OSC string unapplied at CAN or SUB, and parse what follows as text."""
        for cancel in ("\x18", "\x1a"):
            text = f"a\x1b]0;ti{cancel}tle\x07b"
            for one_line in (True, False):
                for split in range(len(text) + 1):
                    with self.subTest(cancel=cancel, one_line=one_line, split=split):
                        line = self._parse_chunked([text[:split], text[split:]], one_line)
                        self.assertEqual("atleb", line.text)
                        self.assertIsNone(line.title)
                        self.assertEqual(1, line.bel)
                        self.assertEqual([("unknown", "\x1b]0;ti")], [(op.kind, op.raw) for op in line.skipped])

    def test_delete_in_osc_is_kept(self) -> None:
        """Keep DEL inside an OSC string as part of it, as a terminal does."""
        for one_line in (True, False):
            with self.subTest(one_line=one_line):
                line = self._parse_chunked(["a\x1b]0;ti\x7ftle\x07b"], one_line)
                self.assertEqual("ab", line.text)
                self.assertEqual("ti\x7ftle", line.title)

    def test_control_after_escape_in_osc_is_executed(self) -> None:
        """Execute a control character between an ESC and the rest of an OSC string, as a terminal does.

        DEL there is ignored, as in xterm, so the ESC still starts the ST.
        """
        for control, text in (
            ("\n", "a\nb"),
            ("\t", "a       b"),
            ("\x00", "ab"),
            ("\x01", "ab"),
            ("\b", "b"),
            ("\x7f", "ab"),
        ):
            with self.subTest(control=control):
                line = parse_ansi_text(f"a\x1b]0;t\x1b{control}\\b")
                self.assertEqual(text, line.text)
                self.assertEqual("t", line.title)
                self.assertEqual([], line.skipped)
        for text, title in (("a\x1b]0;t\x1b\x7f\\b", "t"), (f"a\x1b]0;{'t' * MAX_OSC_LENGTH}\x1b\x7f\\b", None)):
            for one_line in (True, False):
                for split in (text.index("\x7f"), text.index("\x7f") + 1):
                    with self.subTest("DEL after an ESC", title=title, one_line=one_line, split=split):
                        line = self._parse_chunked([text[:split], text[split:]], one_line)
                        self.assertEqual("ab", line.text)
                        self.assertEqual(title, line.title)
        for one_line in (True, False):
            with self.subTest(one_line=one_line):
                line = self._parse_chunked(["a\x1b]0;tx\x1b\tbc"], one_line)
                self.assertEqual("a       c", line.text)
                self.assertIsNone(line.title)
                self.assertEqual(["\x1b]0;tx", "\x1bb"], [op.raw for op in line.skipped])

    def test_unterminated_osc_hides_the_rest(self) -> None:
        """Hide all text after an OSC string left unterminated, line ends included, and record it once."""
        for text, raw in (("a\x1b]0;x\nb\nc", "\x1b]0;xbc"), ("a\x1b]0;x\nb\x1b", "\x1b]0;xb")):
            for one_line in (True, False):
                with self.subTest(text=text, one_line=one_line):
                    parser = AnsiParser(one_line=one_line)
                    parser.feed(text)
                    lines = parser.finalize()
                    self.assertEqual(["a"], [line.text for line in lines])
                    self.assertEqual([("unknown", raw)], [(op.kind, op.raw) for op in lines[0].skipped])

    def test_overlong_osc_discard_ignores_line_end(self) -> None:
        """Keep discarding an over-long OSC string over a line end inside it, up to its terminator."""
        lines = parse_ansi_line("a\x1b]0;" + "A" * 5000 + "\nB\x07b\nc")
        self.assertEqual(["ab", "c"], [line.text for line in lines])
        self.assertEqual([None, None], [line.title for line in lines])
        self.assertEqual([1, 0], [len(line.skipped) for line in lines])

    def test_overlong_osc_discard_ends_at_escape(self) -> None:
        """End the discarded remainder of an over-long OSC string at an ESC not followed by a backslash."""
        red = sgi_params_to_attrspec([31], None, unset_color="inherit")
        for one_line in (True, False):
            with self.subTest(one_line=one_line):
                line = self._parse_chunked(["a\x1b]0;" + "A" * 5000 + "\x1b", "[31mb"], one_line)
                self.assertEqual("ab", line.text)
                self.assertEqual([(None, 1), (red, 1)], line.attrib)
                self.assertIsNone(line.title)


class DiscardedSequenceTest(unittest.TestCase):
    """DCS, SOS, PM and APC strings, and escape sequences with intermediate bytes, leave no text behind."""

    def test_command_strings_are_discarded(self) -> None:
        """Discard a command string up to its ST, ignoring BEL and line ends in it, also across feed calls."""
        red = sgi_params_to_attrspec([31], None, unset_color="inherit")
        for label, text, expected, attrib, bel in (
            ("DCS", "a\x1bP$qm\x1b\\b", "ab", [(None, 2)], 0),
            ("SOS", "a\x1bXsos\x1b\\b", "ab", [(None, 2)], 0),
            ("PM", "a\x1b^pm\x1b\\b", "ab", [(None, 2)], 0),
            ("APC, as in the kitty graphics protocol", "a\x1b_Gf=24;AAAA\x1b\\b", "ab", [(None, 2)], 0),
            ("BEL and line ends inside", "a\x1bPx\x07y\r\nz\x1b\\b", "ab", [(None, 2)], 0),
            ("CAN aborts the string", "a\x1bPx\x18b", "ab", [(None, 2)], 0),
            ("an ESC ends the string and starts a sequence", "a\x1bPx\x1b[31mb", "ab", [(None, 1), (red, 1)], 0),
            ("a control after an ESC inside is executed", "a\x1bPx\x1b\t\\b", "a       b", [(None, 9)], 0),
            ("BEL after an ESC inside is not", "a\x1bPx\x1b\x07\\b", "ab", [(None, 2)], 0),
            ("DEL after an ESC inside is ignored, as in xterm", "a\x1bPx\x1b\x7f\\b", "ab", [(None, 2)], 0),
        ):
            for one_line in (True, False):
                for split in range(len(text) + 1):
                    with self.subTest(label, one_line=one_line, split=split):
                        parser = AnsiParser(one_line=one_line)
                        parser.feed(text[:split])
                        parser.feed(text[split:])
                        line = parser.finalize()[0]
                        self.assertEqual(expected, line.text)
                        self.assertEqual(attrib, line.attrib)
                        self.assertEqual(bel, line.bel)
                        # the ST ends the string; it is never left over as an escape sequence of its own
                        self.assertNotIn("\x1b\\", [op.raw for op in line.skipped])

    def test_escape_with_intermediate_bytes_is_read_whole(self) -> None:
        """Read an escape sequence with any intermediate bytes up to its final byte, and skip it."""
        for sequence in (
            "\x1b G",
            "\x1b F",
            "\x1b*0",
            "\x1b+B",
            "\x1b-A",
            "\x1b(%5",
            "\x1b%/G",
            "\x1b*E",
            "\x1b+Z",
            "\x1b-M",
            "\x1b 7",
        ):
            with self.subTest(sequence=sequence):
                line = parse_ansi_text(f"a{sequence}b")
                self.assertEqual("ab", line.text)
                self.assertEqual([("unknown", sequence)], [(op.kind, op.raw) for op in line.skipped])


class ControlCharacterTest(unittest.TestCase):
    """C0 control characters are executed as in a terminal, and an escape sequence around them continues."""

    RED = AttrSpec("dark red", "inherit")

    def test_escape_continues_on_the_next_line(self) -> None:
        """Apply an escape sequence split by a line end to the next line in one_line mode, also across chunks."""
        cases = (
            ("a\x1b[3\n1mR", [[(None, 1)], [(self.RED, 1)]], ["a", "R"]),
            ("a\x1b[3\x0b1mR", [[(None, 1)], [(self.RED, 1)]], ["a", "R"]),
            ("a\x1b\r\n[31mR", [[(None, 1)], [(self.RED, 1)]], ["a", "R"]),
            ("a\x1b(\nBb", [[(None, 1)], [(None, 1)]], ["a", "b"]),
        )
        for text, attribs, texts in cases:
            for split in range(len(text) + 1):
                with self.subTest(text=text, split=split):
                    parser = AnsiParser(one_line=True)
                    parser.feed(text[:split])
                    parser.feed(text[split:])
                    lines = parser.finalize()
                    self.assertEqual(texts, [line.text for line in lines])
                    self.assertEqual(attribs, [line.attrib for line in lines])
                    self.assertEqual([None, self.RED if "R" in texts else None], [line.last_attr for line in lines])

    def test_osc_title_after_escape_and_line_end(self) -> None:
        """End an OSC string at ESC, line end, backslash, setting the title on the next line in one_line mode."""
        lines = parse_ansi_line("a\x1b]0;t\x1b\n\\b")
        self.assertEqual(["a", "b"], [line.text for line in lines])
        self.assertEqual([None, "t"], [line.title for line in lines])

    def test_vertical_tab_and_form_feed_are_line_feeds(self) -> None:
        """Move one row down in the same column, or complete the line in one_line mode, also inside an escape."""
        for control in ("\v", "\f"):
            with self.subTest(control=control):
                self.assertEqual("ab\n  c", parse_ansi_text(f"ab{control}c").text)
                self.assertEqual(["ab", "c"], [line.text for line in parse_ansi_line(f"ab{control}c")])
                line = parse_ansi_text(f"a\x1b{control}[31mR")
                self.assertEqual("a\n R", line.text)
                self.assertEqual([(None, 3), (self.RED, 1)], line.attrib)
                self.assertEqual([], line.skipped)

    def test_other_controls_are_ignored(self) -> None:
        """Ignore other C0 control characters in text and inside an escape sequence, which continues."""
        for one_line in (True, False):
            with self.subTest(one_line=one_line):
                parser = AnsiParser(one_line=one_line)
                parser.feed("a\x01b\x1b[3\x0e1mR\x1b\x0f[0mc")
                (line,) = parser.finalize()
                self.assertEqual("abRc", line.text)
                self.assertEqual([(None, 2), (self.RED, 1), (None, 1)], line.attrib)
                self.assertEqual([], line.skipped)

    def test_c1_controls_in_text_are_dropped(self) -> None:
        """Drop U+0080 to U+009F written as text.

        They take no column, as in xterm and urwid.vterm with UTF-8 input.
        """
        for control in ("\x80", "\x85", "\x9b", "\x9f"):
            for one_line in (True, False):
                with self.subTest(control=control, one_line=one_line):
                    parser = AnsiParser(one_line=one_line)
                    parser.feed(f"a{control}b\x1b[4Gc")
                    (line,) = parser.finalize()
                    self.assertEqual("ab c", line.text)
                    self.assertEqual([], line.skipped)

    def test_c1_characters_in_osc_are_kept(self) -> None:
        """Keep U+0080 to U+009F inside an OSC string as part of it, as tmux does with UTF-8 input."""
        for one_line in (True, False):
            with self.subTest(one_line=one_line):
                parser = AnsiParser(one_line=one_line)
                parser.feed("a\x1b]0;t\x9c\x9b\x80le\x07b")
                (line,) = parser.finalize()
                self.assertEqual("ab", line.text)
                self.assertEqual("t\x9c\x9b\x80le", line.title)


if __name__ == "__main__":
    unittest.main()
