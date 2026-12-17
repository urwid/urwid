from __future__ import annotations

import re
import unittest
from unittest import mock

from urwid.ansi_parser import (
    LOGGER,
    MAX_CSI_LENGTH,
    MAX_OSC_LENGTH,
    AnsiParser,
    CharsetState,
    ParsedLine,
    SkippedOp,
    _parser,
    _vt_parser,
    attrspec_with_hyperlink,
    parse_ansi_line,
    parse_ansi_text,
    resolve_osc_hyperlink,
    sgi_params_to_attrspec,
)
from urwid.display import NO_HYPERLINK, AttrSpec, Hyperlink
from urwid.util import rle_len


class LineSplittingTest(unittest.TestCase):
    def test_basic_split(self) -> None:
        lines = parse_ansi_line("one\ntwo\nthree")
        self.assertEqual(["one", "two", "three"], [line.text for line in lines])
        self.assertEqual(3, len(lines))

    def test_crlf_collapses_to_one_split(self) -> None:
        lines = parse_ansi_line("one\r\ntwo\n\rthree")
        self.assertEqual(["one", "two", "three"], [line.text for line in lines])

    def test_two_lfs_are_independent_splits(self) -> None:
        # two identical line-end characters in a row are two separate
        # splits, not a collapsed pair (only \r\n / \n\r collapse)
        lines = parse_ansi_line("a\n\nb")
        self.assertEqual(["a", "", "b"], [line.text for line in lines])

    def test_trailing_unterminated_fragment(self) -> None:
        lines = parse_ansi_line("a\nb")
        self.assertEqual(["a", "b"], [line.text for line in lines])

    def test_trailing_line_end_yields_final_empty_fragment(self) -> None:
        # a line end is a structural split point: content after the final
        # split (even if empty) is still a real, returned line
        lines = parse_ansi_line("a\n")
        self.assertEqual(["a", ""], [line.text for line in lines])

    def test_empty_input(self) -> None:
        lines = parse_ansi_line("")
        self.assertEqual(1, len(lines))
        self.assertEqual("", lines[0].text)

    def test_no_content_lost(self) -> None:
        original = "abc\ndef\r\nghi\n\rjkl"
        lines = parse_ansi_line(original)
        # every printable character from the input appears somewhere in the
        # returned lines (only the line-end bytes themselves are consumed
        # as structural splits, never any other content)
        self.assertEqual("abcdefghijkl", "".join(line.text for line in lines))


class SgrContinuationTest(unittest.TestCase):
    def test_continuation_across_calls(self) -> None:
        first = parse_ansi_line("\x1b[31mred")
        second = parse_ansi_line("still red", previous_attr=first[-1].last_attr)
        self.assertIsNotNone(first[-1].last_attr)
        self.assertEqual(first[-1].last_attr, second[0].attrib[0][0])

    def test_continuation_within_single_call(self) -> None:
        lines = parse_ansi_line("\x1b[31mred\nstill red")
        self.assertEqual(2, len(lines))
        self.assertEqual(lines[0].last_attr, lines[1].last_attr)
        self.assertEqual(lines[0].last_attr, lines[1].attrib[0][0])
        self.assertIsNotNone(lines[0].last_attr)

    def test_continuation_from_parsed_line(self) -> None:
        """Carry the character sets as well when the previous ParsedLine itself is passed as previous_attr."""
        lines = parse_ansi_line("\x0ea\nb\x0fc\x1b)A\nd")
        self.assertEqual(
            [CharsetState("B", "0", 1), CharsetState("B", "A", 0), CharsetState("B", "A", 0)],
            [line.last_charsets for line in lines],
        )
        first = parse_ansi_line("\x1b[31m\x1b(A\x0eq")[-1]
        self.assertEqual(CharsetState("A", "0", 1), first.last_charsets)
        red = AttrSpec("dark red", "inherit")
        for mode, line, attr_only in (
            ("one_line", parse_ansi_line("q\x0fq", first)[0], parse_ansi_line("q\x0fq", first.last_attr)[0]),
            ("block", parse_ansi_text("q\x0fq", first), parse_ansi_text("q\x0fq", first.last_attr)),
        ):
            with self.subTest(mode=mode):
                self.assertEqual("\u2500q", line.text)
                self.assertEqual([(red, 2)], line.attrib)
                self.assertEqual(CharsetState("A", "0", 0), line.last_charsets)
                # the attribute alone starts with the default character sets
                self.assertEqual("qq", attr_only.text)


class StreamingFeedTest(unittest.TestCase):
    def test_chunked_feed_matches_single_call(self) -> None:
        parser = AnsiParser(one_line=True)
        parser.feed("ab")
        parser.feed("c\nd")
        streamed = parser.finalize()

        single = parse_ansi_line("abc\nd")
        self.assertEqual([line.text for line in single], [line.text for line in streamed])
        self.assertEqual([line.attrib for line in single], [line.attrib for line in streamed])

    def test_sequences_at_their_length_limits_feed_alike(self) -> None:
        """Give the same result fed whole, one character per call, or one character per step of the state machine.

        The last way switches off the steps that take a run of text, CSI parameters or a string body at once.
        """
        cases = {
            "text and sgr": "ab\x1b[1;31mcd\x1b[mef\x1b(0lqk\x1b(Bg",
            "wide and combining text": "ab\u4e2de\u0301\x1b[2Gxy\u4e2d\u0301\x1b[1G\u4e2d",
            "csi interrupted": "a\x1b[31\x1b[32mb",
            "csi split by a line end": "a\x1b[3\n1mb",
            "csi at limit": f"\x1b[{'1' * (MAX_CSI_LENGTH - 1)}mX",
            "csi past limit": f"\x1b[{'1' * (MAX_CSI_LENGTH + 4)}mX",
            "osc esc at limit": f"\x1b]2;{'t' * (MAX_OSC_LENGTH - 3)}\x1b\\X",
            "osc esc past limit": f"\x1b]2;{'t' * (MAX_OSC_LENGTH - 2)}\x1b\\X",
            "osc 8 past limit": f"\x1b]8;;{'u' * MAX_OSC_LENGTH}\x07X",
            "osc palette": "\x1b]P0abcdef12X\x1b]RX",
            "osc del after esc": "\x1b]2;t\x7fu\x1b\x7f\\X",
            "dcs del after esc": "\x1bPq\x7fr\x1b\x7f\\X",
            "dcs esc at limit": f"\x1bP{'q' * (MAX_OSC_LENGTH - 2)}\x1b\\X",
            "dcs past limit": f"\x1bP{'q' * MAX_OSC_LENGTH}\x1b\\X",
            "dcs ended by another sequence": f"\x1bP{'q' * MAX_OSC_LENGTH}\x1b[31mX",
            "repeat": "ab\x1b[3bc\x1b[31m\x1b[2b\x1b(0q\x1b[2b中\x1b[1bé\x1b[b",
            "repeat after a line end": "a\r\n\x1b[2b",
        }
        for name, text in cases.items():
            for one_line in (True, False):
                with self.subTest(name, one_line=one_line):
                    whole = AnsiParser(one_line=one_line)
                    whole.feed(text)
                    expected = whole.finalize()
                    parser = AnsiParser(one_line=one_line)
                    for char in text:
                        parser.feed(char)
                    self.assertEqual(expected, parser.finalize())
                    with (
                        mock.patch.object(_vt_parser._VTParser, "_vt_append_run", lambda _self, _text, start: start),
                        mock.patch.object(_parser, "_TEXT_RUN", re.compile("(?!)")),
                    ):
                        stepped = AnsiParser(one_line=one_line)
                        stepped.feed(text)
                        self.assertEqual(expected, stepped.finalize())

    def test_sgr_settings_reset_and_reenabled_across_feed_calls(self) -> None:
        parser = AnsiParser(one_line=True)
        for chunk in ("\x1b[3;9ma", "\x1b[23mb", "\x1b[3mc"):
            parser.feed(chunk)
        lines = parser.finalize()

        self.assertEqual(
            [
                (AttrSpec("inherit,italics,strikethrough", "inherit"), 1),
                (AttrSpec("inherit,strikethrough,no-italics", "inherit"), 1),
                (AttrSpec("inherit,italics,strikethrough", "inherit"), 1),
            ],
            lines[0].attrib,
        )

    def test_line_end_split_across_feed_calls(self) -> None:
        parser = AnsiParser(one_line=True)
        parser.feed("one\r")
        parser.feed("\ntwo")
        lines = parser.finalize()
        self.assertEqual(["one", "two"], [line.text for line in lines])

    def test_escape_sequence_split_across_feed_calls(self) -> None:
        parser = AnsiParser(one_line=True)
        parser.feed("\x1b[3")
        parser.feed("1mred")
        lines = parser.finalize()
        self.assertEqual("red", lines[0].text)
        self.assertIsNotNone(lines[0].last_attr)


class HorizontalMovementTest(unittest.TestCase):
    def test_columns_are_screen_cells(self) -> None:
        """Count columns in screen cells: a wide character takes two, and a combining mark joins its base."""
        red = AttrSpec("dark red", "inherit")
        cases = (
            ("a wide character takes two columns", "\u4e2d\x1b[3Gx", "\u4e2dx", [(None, 2)]),
            ("a combining mark joins its base", "e\u0301\x1b[2Gx", "e\u0301x", [(None, 3)]),
            ("writing over the second half blanks the first", "\u4e2d\x1b[2Gx", " x", [(None, 2)]),
            ("writing over the first half blanks the second", "\u4e2d\x1b[1Gx", "x ", [(None, 2)]),
            ("a run writing over the first half blanks the second", "ab\u4e2d\x1b[1Gxyz", "xyz ", [(None, 4)]),
            ("no width and nothing to join takes no cell", "\u0301a", "a", [(None, 1)]),
            ("a variation selector widens its emoji", "\u2764\ufe0f\x1b[3Gx", "\u2764\ufe0fx", [(None, 3)]),
            ("attributes count characters", "\x1b[31me\u0301\x1b[0mx", "e\u0301x", [(red, 2), (None, 1)]),
            ("a wide character over the last cell appends its second half", "ab\x1b[2G\u4e2d", "a\u4e2d", [(None, 2)]),
            (
                "a third regional indicator starts a cell",
                "\U0001f1fa\U0001f1f8\U0001f1eb",
                "\U0001f1fa\U0001f1f8\U0001f1eb",
                [(None, 3)],
            ),
            ("a cluster takes at most 32 code points", "a" + "\u0301" * 40, "a" + "\u0301" * 31, [(None, 32)]),
            (
                "a cluster widened over a wide character blanks its other half",
                "\u2764\u4e2d\x1b[2G\ufe0f",
                "\u2764\ufe0f ",
                [(None, 3)],
            ),
        )
        for label, text, expected, attrib in cases:
            for one_line in (True, False):
                with self.subTest(label, one_line=one_line):
                    parser = AnsiParser(one_line=one_line)
                    parser.feed(text)
                    (line,) = parser.finalize()
                    self.assertEqual(expected, line.text)
                    self.assertEqual(attrib, line.attrib)

    def test_row_sequences(self) -> None:
        """Apply the sequences that act within the cursor's row, as xterm does.

        Tab stops are every 8 columns.
        """
        cases = (
            ("a tab leaves the cells it passes", "abcdefghij\x1b[G\tX", "abcdefghXj"),
            ("CBT onto a wide character", "中" * 5 + "\x1b[Zx", "中" * 4 + "x "),
            ("a tab writes nothing at the end of the row", "A\t", "A"),
            ("CHT moves to the n-th next tab stop", "ab\x1b[2Ic", "ab" + " " * 14 + "c"),
            ("CBT moves to the tab stop before the cursor", "abcdefghijk\x1b[Zx", "abcdefghxjk"),
            ("CBT from a tab stop moves to the one before", "abcdefgh\x1b[Zx", "xbcdefgh"),
            ("CBT stops at the first column", "abcdefghijk\x1b[5Zx", "xbcdefghijk"),
            ("HPA is an absolute column", "a\x1b[5`b", "a   b"),
            ("HPR is a relative column", "a\x1b[3ab", "a   b"),
            ("DECFI moves one column right", "a\x1b9b", "a b"),
            ("REP repeats the character written before it", "a\x1b[3b", "aaaa"),
            ("REP counts 0 as 1", "a\x1b[0b", "aa"),
            ("REP repeats a wide character", "中\x1b[2bx", "中中中x"),
            ("REP copies over a wide character blank its other half", "中" * 3 + "\x1b[Ga\x1b[2b", "aaa 中"),
            ("REP repeats the base of a cluster", "é\x1b[2b", "éee"),
            ("REP repeats a DEC Special Graphics character", "\x1b(0q\x1b[2b", "───"),
            ("REP after another sequence writes nothing", "a\x1b[31m\x1b[3b", "a"),
            ("REP after a control character writes nothing", "a\x07\x1b[3b", "a"),
            ("REP interrupted by a control character writes nothing", "a\x1b[\x073b", "a"),
            ("REP after a REP writes nothing", "a\x1b[1b\x1b[1b", "aa"),
        )
        for label, text, expected in cases:
            for one_line in (True, False):
                with self.subTest(label, one_line=one_line):
                    parser = AnsiParser(one_line=one_line)
                    parser.feed(text)
                    (line,) = parser.finalize()
                    self.assertEqual(expected, line.text)
                    self.assertEqual([], line.skipped)

    def test_private_marker_is_no_horizontal_move(self) -> None:
        """Skip a horizontal move or REP with a ``?`` marker, which a terminal ignores."""
        for final in "CDGa`IZb":
            with self.subTest(final=final):
                line = parse_ansi_line(f"ab\x1b[?3{final}c")[0]
                self.assertEqual("abc", line.text)
                self.assertEqual([("unknown", f"\x1b[?3{final}")], [(op.kind, op.raw) for op in line.skipped])

    def test_repeat_needs_the_character_in_the_same_line(self) -> None:
        """Write nothing for a REP after a line end, which comes between it and the character."""
        self.assertEqual(["a", ""], [line.text for line in parse_ansi_line("a\n\x1b[2b")])
        self.assertEqual("a\n", parse_ansi_text("a\n\x1b[2b").text)

    def test_right_then_overwrite(self) -> None:
        # move right past "abc", write "Z" at position 5 (padding gap with
        # None-attr spaces), leaving "abc" untouched
        lines = parse_ansi_line("abc\x1b[2CZ")
        self.assertEqual("abc  Z", lines[0].text)

    def test_left_overwrite(self) -> None:
        lines = parse_ansi_line("abc\x1b[2DZY")
        self.assertEqual("aZY", lines[0].text)

    def test_absolute_column_pads_with_none_attr(self) -> None:
        lines = parse_ansi_line("\x1b[31mX\x1b[5GY")
        line = lines[0]
        self.assertEqual("X   Y", line.text)
        # the gap between the written "X" and the absolute-column "Y" was
        # never actually printed to, so it carries a None attr, distinct
        # from a space printed in the current (red) colour -- "Y" itself,
        # having been actually written, carries the current (red) attrspec
        expanded: list = []
        for attr, run in line.attrib:
            expanded.extend([attr] * run)
        self.assertIsNone(expanded[1])  # first gap cell
        self.assertIsNone(expanded[3])  # last gap cell, just before "Y"
        self.assertIsNotNone(expanded[4])  # "Y" itself: written, carries current attrspec

    def test_backspace_is_non_destructive(self) -> None:
        lines = parse_ansi_line("ab\bC")
        self.assertEqual("aC", lines[0].text)

    def test_tab_pads_with_none_attr(self) -> None:
        """Leave the cells a tab passes unwritten, as a terminal does, so they carry no attribute."""
        line = parse_ansi_line("\x1b[31mA\tB")[0]
        self.assertEqual("A       B", line.text)
        red = AttrSpec("dark red", "inherit")
        self.assertEqual([(red, 1), (None, 7), (red, 1)], line.attrib)


class StripAndLogTest(unittest.TestCase):
    def _assert_skip(self, text: str, kind: str, level: str) -> SkippedOp:
        with self.assertLogs(LOGGER, level="DEBUG") as captured:
            lines = parse_ansi_line(text)
        line = lines[0]
        self.assertTrue(line.skipped, f"expected a SkippedOp for {text!r}")
        op = line.skipped[0]
        self.assertEqual(kind, op.kind)
        self.assertEqual({level}, {record.levelname for record in captured.records})
        return op

    def test_vertical_move_up_down(self) -> None:
        self._assert_skip("\x1b[2A", "vertical-move", "DEBUG")
        self._assert_skip("\x1b[2B", "vertical-move", "DEBUG")

    def test_vertical_move_next_prev_line(self) -> None:
        self._assert_skip("\x1b[1E", "vertical-move", "DEBUG")
        self._assert_skip("\x1b[1F", "vertical-move", "DEBUG")

    def test_vertical_move_absolute_row(self) -> None:
        self._assert_skip("\x1b[5d", "vertical-move", "DEBUG")

    def test_vertical_move_row_col(self) -> None:
        self._assert_skip("\x1b[3;4H", "vertical-move", "DEBUG")
        self._assert_skip("\x1b[3;4f", "vertical-move", "DEBUG")

    def test_terminal_setting_modes(self) -> None:
        self._assert_skip("\x1b[?25h", "terminal-setting", "DEBUG")
        self._assert_skip("\x1b[?25l", "terminal-setting", "DEBUG")

    def test_terminal_setting_scroll_region(self) -> None:
        self._assert_skip("\x1b[1;10r", "terminal-setting", "DEBUG")

    def test_terminal_setting_erase(self) -> None:
        self._assert_skip("\x1b[2J", "terminal-setting", "DEBUG")
        self._assert_skip("\x1b[K", "terminal-setting", "DEBUG")

    def test_terminal_setting_save_restore_cursor(self) -> None:
        self._assert_skip("\x1b[s", "terminal-setting", "DEBUG")
        self._assert_skip("\x1b[u", "terminal-setting", "DEBUG")
        self._assert_skip("\x1b7", "terminal-setting", "DEBUG")
        self._assert_skip("\x1b8", "terminal-setting", "DEBUG")

    def test_terminal_setting_charset(self) -> None:
        self._assert_skip("\x1b%G", "terminal-setting", "DEBUG")

    def test_fbterm_setting_other_than_a_color(self) -> None:
        """Skip an fbterm sequence that sets no color, such as a palette entry, and a color index out of range."""
        self._assert_skip("\x1b[3;1;2;3}", "terminal-setting", "DEBUG")
        self._assert_skip("\x1b[1;256}", "unknown", "DEBUG")

    def test_terminal_setting_reset(self) -> None:
        self._assert_skip("\x1bc", "terminal-setting", "DEBUG")

    def test_escape_interrupted_by_escape(self) -> None:
        """Drop a sequence still being read at an ESC, record it as skipped, and parse the new sequence."""
        red = AttrSpec("dark red", "inherit")
        interrupted = "escape sequence interrupted by ESC"
        for text, skipped, expected_text, attrib in (
            ("\x1b[3\x1b[31mx", [("\x1b[3", interrupted)], "x", [(red, 1)]),
            ("\x1b\x1b[31mx", [("\x1b", interrupted)], "x", [(red, 1)]),
            ("\x1b(\x1b(0q", [("\x1b(", interrupted)], "\u2500", [(None, 1)]),
            ("\x1b#\x1b[31mx", [("\x1b#", interrupted)], "x", [(red, 1)]),
            ("\x1b%\x1b[31mx", [("\x1b%", interrupted)], "x", [(red, 1)]),
            # the first ESC ends the OSC string unapplied and starts a sequence that the second one drops
            (
                "\x1b]0;t\x1b\x1b[31mx",
                [("\x1b]0;t", "unterminated OSC string"), ("\x1b", interrupted)],
                "x",
                [(red, 1)],
            ),
            (
                f"\x1b[{'1' * 300}\x1b[31mx",
                [
                    (
                        f"\x1b[{'1' * 256}",
                        f"{interrupted}, its CSI parameters of 256 characters or more truncated",
                    )
                ],
                "x",
                [(red, 1)],
            ),
        ):
            for one_line in (True, False):
                for split in range(len(text) + 1):
                    with self.subTest(text=text[:20], one_line=one_line, split=split):
                        parser = AnsiParser(one_line=one_line)
                        parser.feed(text[:split])
                        parser.feed(text[split:])
                        (line,) = parser.finalize()
                        self.assertEqual(expected_text, line.text)
                        self.assertEqual(attrib, line.attrib)
                        self.assertEqual(skipped, [(op.raw, op.reason) for op in line.skipped])

    def test_escape_with_hash_intermediate_is_no_single_character_sequence(self) -> None:
        """Skip ESC # followed by a final other than 8 as unknown, not as the sequence of that final alone."""
        for final in "cHM7":
            with self.subTest(final=final):
                self._assert_skip(f"\x1b#{final}", "unknown", "DEBUG")
        self.assertEqual("\u2500", parse_ansi_text("\x0e\x1b#cq").text)

    def test_terminal_setting_insert_delete(self) -> None:
        for final in "@LMPX":
            self._assert_skip(f"\x1b[1{final}", "terminal-setting", "DEBUG")

    def test_terminal_setting_device_queries(self) -> None:
        self._assert_skip("\x1b[c", "terminal-setting", "DEBUG")
        self._assert_skip("\x1b[5n", "terminal-setting", "DEBUG")

    def test_terminal_setting_tabstops(self) -> None:
        self._assert_skip("\x1bH", "terminal-setting", "DEBUG")
        self._assert_skip("\x1b[g", "terminal-setting", "DEBUG")

    def test_terminal_setting_osc_palette(self) -> None:
        """Skip a palette set, which ends with its 7th hex digit, and a palette reset, keeping the text after them."""
        for text, raw in (("\x1b]Pabcdef0xy", "\x1b]Pabcdef0"), ("\x1b]Rxy", "\x1b]R")):
            with self.subTest(text=text):
                op = self._assert_skip(text, "terminal-setting", "DEBUG")
                self.assertEqual(raw, op.raw)
                self.assertEqual("xy", parse_ansi_text(text).text)

    def test_osc_palette_set_cut_short_by_escape(self) -> None:
        """End a palette set cut short by ST or by a new sequence at the ESC, not take the ESC as its 7th digit."""
        line = parse_ansi_text("\x1b]Pabcdef\x1b\\xy")
        self.assertEqual("xy", line.text)
        self.assertEqual([("terminal-setting", "\x1b]Pabcdef")], [(op.kind, op.raw) for op in line.skipped])
        line = parse_ansi_text("\x1b]Pabcdef\x1b[31mxy")
        self.assertEqual("xy", line.text)
        self.assertEqual([(AttrSpec("dark red", "inherit"), 2)], line.attrib)

    def test_terminal_setting_unrecognised_osc(self) -> None:
        self._assert_skip("\x1b]666parsed right?\x1b\\", "terminal-setting", "DEBUG")

    def test_unknown_csi_logs_debug(self) -> None:
        op = self._assert_skip("\x1b[9~", "unknown", "DEBUG")
        self.assertEqual("unknown", op.kind)

    def test_unknown_escape_logs_debug(self) -> None:
        self._assert_skip("\x1b|", "unknown", "DEBUG")

    def test_csi_with_sub_parameters_or_intermediate_bytes_is_skipped_whole(self) -> None:
        """Strip a whole CSI sequence other than SGR with sub-parameters, a private marker or intermediate bytes.

        ECMA-48 5.4 defines them; SGR is the one sequence that reads sub-parameters.
        """
        for sequence in (
            "\x1b[2:1C",
            "\x1b[2 q",
            "\x1b[>4;1m",
            "\x1b[?4m",
            "\x1b[=5u",
            "\x1b[!p",
        ):
            with self.subTest(sequence=sequence):
                op = self._assert_skip(f"{sequence}text", "unknown", "DEBUG")
                self.assertEqual(sequence, op.raw)
                line = parse_ansi_text(f"{sequence}text")
                self.assertEqual("text", line.text)
                self.assertIsNone(line.last_attr)

    def test_sgr_sub_parameters(self) -> None:
        """Apply the colors and the underline style SGR gives with sub-parameters, and nothing for another group."""
        for sequence, attr in (
            ("\x1b[38:5:196m", AttrSpec("h196", "inherit", colors=256)),
            ("\x1b[38:2::255:0:0m", AttrSpec("#ff0000", "inherit", colors=2**24)),
            ("\x1b[1;4:3m", AttrSpec("inherit,bold,curly underline", "inherit")),
            ("\x1b[1;58:2::255:0:0m", AttrSpec("inherit,bold", "inherit", 2**24, underline_color="#ff0000")),
        ):
            with self.subTest(sequence=sequence):
                line = parse_ansi_text(f"{sequence}text")
                self.assertEqual("text", line.text)
                self.assertEqual([(attr, 4)], line.attrib)
                self.assertEqual([], line.skipped)

    def test_never_raises(self) -> None:
        # a grab-bag of recognised and unrecognised sequences must never
        # raise, regardless of classification
        text = "\x1b[2A\x1b[?25h\x1b[31m\x1b[2C\x1b]666bad\x1b\\\x1b[9~\x1b|ok"
        lines = parse_ansi_line(text)
        self.assertEqual("ok", lines[0].text[-2:])


class SideChannelTest(unittest.TestCase):
    def test_bel_counted_and_excluded_from_text(self) -> None:
        lines = parse_ansi_line("a\x07\x07b")
        self.assertEqual("ab", lines[0].text)
        self.assertEqual(2, lines[0].bel)

    def test_bel_resets_per_line(self) -> None:
        lines = parse_ansi_line("a\x07\nb")
        self.assertEqual(1, lines[0].bel)
        self.assertEqual(0, lines[1].bel)

    def test_title_captured_and_excluded_from_text(self) -> None:
        lines = parse_ansi_line("\x1b]0;my title\x07rest")
        self.assertEqual("rest", lines[0].text)
        self.assertEqual("my title", lines[0].title)

    def test_title_prefixes(self) -> None:
        for prefix in (";", "0;", "2;"):
            lines = parse_ansi_line(f"\x1b]{prefix}hello\x07")
            self.assertEqual("hello", lines[0].title)

    def test_title_resets_per_line(self) -> None:
        lines = parse_ansi_line("\x1b]0;t1\x07a\nb")
        self.assertEqual("t1", lines[0].title)
        self.assertIsNone(lines[1].title)

    def test_title_terminated_by_st(self) -> None:
        lines = parse_ansi_line("\x1b];stupid title\x1b\\rest")
        self.assertEqual("stupid title", lines[0].title)
        self.assertEqual("rest", lines[0].text)

    def test_leds_captured_and_excluded_from_text(self) -> None:
        lines = parse_ansi_line("\x1b[3qtest")
        self.assertEqual("test", lines[0].text)
        self.assertEqual("caps_lock", lines[0].leds)

    def test_leds_mode_mapping(self) -> None:
        mapping = {0: "clear", 1: "scroll_lock", 2: "num_lock", 3: "caps_lock"}
        for mode, expected in mapping.items():
            lines = parse_ansi_line(f"\x1b[{mode}q")
            self.assertEqual(expected, lines[0].leds)

    def test_leds_resets_per_line(self) -> None:
        lines = parse_ansi_line("\x1b[3qa\nb")
        self.assertEqual("caps_lock", lines[0].leds)
        self.assertIsNone(lines[1].leds)


class HyperlinkTest(unittest.TestCase):
    """OSC 8 sets the hyperlink of the text written after it, independently of SGR."""

    LINK = Hyperlink("https://urwid.org", id="home")

    def test_link_opened_and_closed(self) -> None:
        """Link the text between the opening and the closing OSC 8, with either terminator."""
        for terminator in ("\x07", "\x1b\\"):
            with self.subTest(terminator=terminator):
                line = parse_ansi_text(f"a\x1b]8;id=home;https://urwid.org{terminator}link\x1b]8;;{terminator}b")
                self.assertEqual("alinkb", line.text)
                self.assertEqual(
                    [(None, 1), (AttrSpec(hyperlink=self.LINK), 4), (None, 1)],
                    line.attrib,
                )
                self.assertEqual([], line.skipped)
                self.assertIsNone(line.last_attr)

    def test_sgr_does_not_end_link(self) -> None:
        """Keep the link through SGR changes and SGR 0, as terminals do."""
        line = parse_ansi_text("\x1b]8;;https://urwid.org\x07\x1b[31ma\x1b[0mb\x1b]8;;\x07\x1b[31mc")
        link = Hyperlink("https://urwid.org")
        self.assertEqual(
            [
                (AttrSpec("dark red", "inherit", hyperlink=link), 1),
                (AttrSpec(hyperlink=link), 1),
                (AttrSpec("dark red", "inherit"), 1),
            ],
            line.attrib,
        )

    def test_link_carried_to_next_line(self) -> None:
        """Carry the link across line ends and into a parser seeded with ``last_attr``."""
        first, second = parse_ansi_line("\x1b]8;id=home;https://urwid.org\x07a\nb")
        self.assertEqual([(AttrSpec(hyperlink=self.LINK), 1)], second.attrib)
        (continued,) = parse_ansi_line("c\x1b]8;;\x07d", first.last_attr)
        self.assertEqual([(AttrSpec(hyperlink=self.LINK), 1), (None, 1)], continued.attrib)

    def test_invalid_link_ends_current_link(self) -> None:
        """Skip an OSC 8 command urwid cannot draw, and draw the text after it without the previous link."""
        for body in ("8;;https://urwid.org/\u00e9", "8;id=x", f"8;;{'u' * 2084}"):
            with self.subTest(body=body[:20]):
                line = parse_ansi_text(f"\x1b]8;;https://urwid.org\x07a\x1b]{body}\x07b")
                self.assertEqual("ab", line.text)
                self.assertEqual([(AttrSpec(hyperlink="https://urwid.org"), 1), (None, 1)], line.attrib)
                self.assertEqual(
                    [SkippedOp("unknown", f"\x1b]{body}", "invalid OSC 8 hyperlink, current link ended")],
                    line.skipped,
                )

    def test_overlong_link_ends_current_link(self) -> None:
        """End the current link at an OSC 8 command too long to buffer, as at any other refused one."""
        line = parse_ansi_text(f"\x1b]8;;https://urwid.org\x07a\x1b]8;;{'u' * MAX_OSC_LENGTH}\x07b")
        self.assertEqual("ab", line.text)
        self.assertEqual([(AttrSpec(hyperlink="https://urwid.org"), 1), (None, 1)], line.attrib)

    def test_link_on_attrspec_subclass(self) -> None:
        """Set a link over a ``previous_attr`` whose class constructor takes no ``hyperlink`` keyword."""

        class LegacyAttrSpec(AttrSpec):
            def __init__(self, fg: str, bg: str, colors: int = 256) -> None:  # type: ignore[override]
                super().__init__(fg, bg, colors)  # type: ignore[arg-type]

        (line,) = parse_ansi_line("\x1b]8;;https://urwid.org\x07a", LegacyAttrSpec("dark red", "inherit"))
        self.assertEqual([(AttrSpec("dark red", "inherit", hyperlink="https://urwid.org"), 1)], line.attrib)

    def test_resolve_osc_hyperlink(self) -> None:
        """Take the id parameter, ignore other parameters, and keep ``;`` inside the URI."""
        cases = {
            "8;;https://urwid.org": Hyperlink("https://urwid.org"),
            "8;foo=bar:id=home:baz;https://urwid.org/a;b": Hyperlink("https://urwid.org/a;b", id="home"),
            "08;;https://urwid.org": Hyperlink("https://urwid.org"),
            "8;id=home;": NO_HYPERLINK,
            "2;title": None,
            "666": None,
        }
        for body, expected in cases.items():
            with self.subTest(body=body):
                self.assertEqual(expected, resolve_osc_hyperlink(body))

    def test_attrspec_with_hyperlink_removal(self) -> None:
        """Return ``None`` for an attribute left with nothing but unset colors, and keep any other attribute."""
        linked = AttrSpec("default", "default", hyperlink=self.LINK)
        self.assertIsNone(attrspec_with_hyperlink(linked, NO_HYPERLINK, unset_color="default"))
        self.assertEqual(
            AttrSpec("default,bold", "default"),
            attrspec_with_hyperlink(linked.copy_modified(fg="default,bold"), None, unset_color="default"),
        )

    def test_attrspec_with_hyperlink_keeps_the_underline_color(self) -> None:
        """Keep the underline color when the link is set or removed."""
        styled = AttrSpec("default,curly underline", "default", underline_color="light red")
        self.assertEqual(
            styled.copy_modified(hyperlink=self.LINK),
            attrspec_with_hyperlink(styled, self.LINK, unset_color="default"),
        )
        colored = AttrSpec("default", "default", underline_color="light red", hyperlink=self.LINK)
        self.assertEqual(
            AttrSpec("default", "default", underline_color="light red"),
            attrspec_with_hyperlink(colored, None, unset_color="default"),
        )

    def test_attrspec_with_hyperlink_keeps_bold_brightening(self) -> None:
        """Keep whether bold brightened the foreground, so SGR 22 after the link darkens only that color again."""
        for params, expected in (([31, 1], "dark red"), ([91, 1], "light red")):
            with self.subTest(params=params):
                linked = attrspec_with_hyperlink(sgi_params_to_attrspec(params, None), self.LINK, unset_color="default")
                self.assertEqual(
                    AttrSpec(expected, "default", hyperlink=self.LINK),
                    sgi_params_to_attrspec([22], linked),
                )

    def test_attrspec_with_hyperlink_keeps_the_color_mode(self) -> None:
        """Keep the color mode the attribute was made for, also when its colors need fewer."""
        for label, spec in (
            ("24-bit with palette entries only", AttrSpec("h1", "default", 2**24)),
            ("24-bit with an RGB color", AttrSpec("#102030", "h5", 2**24)),
            ("88 colors", AttrSpec("h20", "h3", 88)),
            ("16 colors", AttrSpec("dark red", "default", 16)),
        ):
            with self.subTest(label):
                self.assertEqual(
                    spec.copy_modified(hyperlink=self.LINK),
                    attrspec_with_hyperlink(spec, self.LINK, unset_color="default"),
                )


class ParsedLineDataclassTest(unittest.TestCase):
    def test_fields_have_expected_defaults(self) -> None:
        line = ParsedLine(text="", attrib=[], last_attr=None)
        self.assertEqual(0, line.bel)
        self.assertIsNone(line.title)
        self.assertIsNone(line.leds)
        self.assertEqual([], line.skipped)
        self.assertEqual(CharsetState("B", "0", 0), line.last_charsets)

    def test_charset_state_refuses_other_slots(self) -> None:
        """Refuse a selected slot other than G0 or G1 when the state is built."""
        for selected in (-1, 2):
            with self.subTest(selected=selected), self.assertRaises(ValueError):
                CharsetState(selected=selected)  # type: ignore[arg-type]

    def test_rle_len_matches_text_length(self) -> None:
        lines = parse_ansi_line("\x1b[31mred\x1b[0m and plain")
        for line in lines:
            self.assertEqual(len(line.text), rle_len(line.attrib))


class AnsiParserScreenModeTest(unittest.TestCase):
    def test_plain_multiline_roundtrips(self) -> None:
        result = parse_ansi_text("one\ntwo\nthree")
        self.assertEqual("one\ntwo\nthree", result.text)

    def test_empty_input(self) -> None:
        result = parse_ansi_text("")
        self.assertEqual("", result.text)

    def test_bare_cr_overwrites_current_row(self) -> None:
        """Return to column 0 of the same row at a bare CR in both modes, wherever the input is split."""
        red = AttrSpec("dark red", "inherit")
        cases = {
            "progress redraw": ("progress: 10%\rprogress: 20%", ["progress: 20%"], [None]),
            "overwrite a prefix": ("abc\rX", ["Xbc"], [None]),
            "then a line end": ("abc\rX\ny", ["Xbc", "y"], [None, None]),
            "two in a row": ("abc\r\rX", ["Xbc"], [None]),
            "CR then CRLF": ("abc\r\r\nX", ["abc", "X"], [None, None]),
            "inside a CSI": ("\x1b[31\rmX", ["X"], [red]),
        }
        for one_line in (True, False):
            for label, (text, rows, attrs) in cases.items():
                for split in range(len(text) + 1):
                    with self.subTest(label, one_line=one_line, split=split):
                        parser = AnsiParser(one_line=one_line)
                        parser.feed(text[:split])
                        parser.feed(text[split:])
                        lines = parser.finalize()
                        if one_line:
                            self.assertEqual(rows, [line.text for line in lines])
                            self.assertEqual(attrs, [line.attrib[0][0] for line in lines])
                        else:
                            self.assertEqual("\n".join(rows), lines[0].text)
                            self.assertEqual(attrs[0], lines[0].attrib[0][0])

    def test_bare_cr_keeps_the_side_channels_of_the_line(self) -> None:
        """Keep the BEL count and the title of a line across a bare CR in one_line mode, and reset them at its end."""
        lines = parse_ansi_line("a\x07\x1b]0;t\x07\rb\nc")
        self.assertEqual(["b", "c"], [line.text for line in lines])
        self.assertEqual([1, 0], [line.bel for line in lines])
        self.assertEqual(["t", None], [line.title for line in lines])

    def test_crlf_and_lfcr_are_genuine_newlines(self) -> None:
        result = parse_ansi_text("one\r\ntwo\n\rthree")
        self.assertEqual("one\ntwo\nthree", result.text)

    def test_cr_split_across_feed_calls_stays_bare(self) -> None:
        parser = AnsiParser(one_line=False)
        parser.feed("progress: 10%\r")
        parser.feed("progress: 20%")
        result = parser.finalize()[0]
        self.assertEqual("progress: 20%", result.text)

    def test_crlf_split_across_feed_calls_is_still_one_newline(self) -> None:
        parser = AnsiParser(one_line=False)
        parser.feed("one\r")
        parser.feed("\ntwo")
        result = parser.finalize()[0]
        self.assertEqual("one\ntwo", result.text)

    def test_lfcr_split_across_feed_calls_is_still_one_newline(self) -> None:
        parser = AnsiParser(one_line=False)
        parser.feed("one\n")
        parser.feed("\rtwo")
        result = parser.finalize()[0]
        self.assertEqual("one\ntwo", result.text)

    def test_cursor_up_and_down(self) -> None:
        # write "AB" on row 0, drop to row 1, move back up onto row 0 -- the
        # column is untouched by CSI A/B, so the write lands right after "AB"
        result = parse_ansi_text("AB\n12\x1b[1AX")
        self.assertEqual("ABX\n12", result.text)

    def test_cursor_up_clamps_at_row_zero(self) -> None:
        result = parse_ansi_text("\x1b[5AX")
        self.assertEqual("X", result.text)

    def test_cursor_down_extends_with_blank_rows(self) -> None:
        # column untouched by CSI B: "A" leaves the column at 1, so the "B"
        # lands at column 1 on the extended row, padded with one space
        result = parse_ansi_text("A\x1b[3BB")
        self.assertEqual("A\n\n\n B", result.text)

    def test_cursor_next_line(self) -> None:
        result = parse_ansi_text("AB\x1b[1EX")
        self.assertEqual("AB\nX", result.text)

    def test_cursor_prev_line(self) -> None:
        result = parse_ansi_text("AB\nCD\x1b[1FX")
        self.assertEqual("XB\nCD", result.text)

    def test_cursor_absolute_row(self) -> None:
        # column untouched by CSI d, same padding reasoning as CSI B above
        result = parse_ansi_text("A\x1b[3dB")
        self.assertEqual("A\n\n B", result.text)

    def test_cursor_position_row_and_column(self) -> None:
        result = parse_ansi_text("\x1b[2;3HX")
        self.assertEqual("\n  X", result.text)

    def test_sgr_continuation_across_rows(self) -> None:
        result = parse_ansi_text("\x1b[31mred\nstill red")
        self.assertIsNotNone(result.last_attr)
        expanded: list = []
        for attr, run in result.attrib:
            expanded.extend([attr] * run)
        # "red" (positions 0-2) and "still red" (after the \n separator)
        # both carry the same non-None SGR attrspec
        self.assertEqual(result.last_attr, expanded[0])
        self.assertEqual(result.last_attr, expanded[-1])

    def test_bel_title_leds_aggregate_across_rows(self) -> None:
        # the leading \x07 and the one straight after "c" are real BEL
        # characters; the two used to terminate the OSC title sequences are
        # not counted as BEL
        result = parse_ansi_text("\x07a\n\x1b]0;first\x07b\n\x1b[3qc\x07\x1b]0;second\x07d")
        self.assertEqual(2, result.bel)
        self.assertEqual("second", result.title)
        self.assertEqual("caps_lock", result.leds)

    def test_terminal_setting_still_stripped_and_logged(self) -> None:
        with self.assertLogs(LOGGER, level="DEBUG"):
            result = parse_ansi_text("a\x1b[2Jb")
        self.assertTrue(result.skipped)
        self.assertEqual("terminal-setting", result.skipped[0].kind)
        self.assertEqual("ab", result.text)

    def test_terminal_setting_save_restore_cursor_still_stripped(self) -> None:
        with self.assertLogs(LOGGER, level="DEBUG"):
            result = parse_ansi_text("a\x1b[sb")
        self.assertTrue(result.skipped)
        self.assertEqual("terminal-setting", result.skipped[0].kind)

    def test_never_raises(self) -> None:
        text = "\x1b[2A\x1b[?25h\x1b[31m\x1b[2C\x1b]666bad\x1b\\\x1b[9~\x1b|ok"
        result = parse_ansi_text(text)
        self.assertTrue(result.text.endswith("ok"))

    def test_rle_len_matches_text_length(self) -> None:
        from urwid.util import rle_len

        result = parse_ansi_text("\x1b[31mred\nplain\rover\x1b[1Bnext")
        self.assertEqual(len(result.text), rle_len(result.attrib))


if __name__ == "__main__":
    unittest.main()
