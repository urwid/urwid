from __future__ import annotations

import dataclasses
import errno
import os
import typing
import unittest
from unittest import mock

import urwid
from tests.display.posix_raw_display.util import (
    IS_WINDOWS,
    make_screen,
    send_mode_queries,
)
from urwid.display import AttrSpec, escape
from urwid.display._raw_display_base import _base as raw_base
from urwid.display._raw_display_base import _detection as raw_detection

if typing.TYPE_CHECKING:
    from urwid.display._posix_raw_display import Screen


def _capabilities_reply(*capabilities: tuple[str, str | None]) -> bytes:
    """Build the XTGETTCAP reply listing *capabilities*: their value, "" for a boolean one, None for an unknown one."""
    valid = all(value is not None for _name, value in capabilities)
    items = ";".join(
        name.encode().hex() + ("" if not value else "=" + value.encode().hex()) for name, value in capabilities
    )
    return f"\x1bP{int(valid)}+r{items}\x1b\\".encode()


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestDetectTerminalModes(unittest.TestCase):
    """_detect_terminal_modes() only writes the DECRQM queries; it does not wait for a reply."""

    def _screen_over_pipe(
        self,
        *,
        bracketed_paste_mode=None,
        focus_reporting=None,
        extended_keys=False,
        in_band_resize=None,
        color_scheme_reporting=None,
    ):
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = make_screen(
            read_fd,
            bracketed_paste_mode=bracketed_paste_mode,
            focus_reporting=focus_reporting,
            extended_keys=extended_keys,
            in_band_resize=in_band_resize,
            color_scheme_reporting=color_scheme_reporting,
        )
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        return s, written

    @mock.patch("os.isatty", return_value=True)
    def test_queries_every_mode_left_at_its_sentinel(self, mock_isatty):
        s, written = self._screen_over_pipe()

        s._detect_terminal_modes()

        output = "".join(written)
        self.assertIn(escape.PrivateMode.SYNCHRONIZED_OUTPUT.query, output)
        self.assertIn(escape.PrivateMode.GRAPHEME_CLUSTERING.query, output)
        self.assertIn(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.query, output)
        self.assertIn(escape.PrivateMode.MOUSE_REPORTING.query, output)
        self.assertIn(escape.PrivateMode.MOUSE_SGR_MODE.query, output)
        self.assertIn(escape.PrivateMode.BRACKETED_PASTE.query, output)
        self.assertIn(escape.PrivateMode.FOCUS_REPORTING.query, output)
        self.assertIn(escape.PrivateMode.IN_BAND_RESIZE.query, output)
        self.assertIn(escape.PrivateMode.COLOR_SCHEME_REPORTING.query, output)

    @mock.patch("os.isatty", return_value=True)
    def test_skips_modes_given_an_explicit_preference(self, mock_isatty):
        s, written = self._screen_over_pipe(
            bracketed_paste_mode=True,
            focus_reporting=False,
            in_band_resize=True,
            color_scheme_reporting=False,
        )

        s._detect_terminal_modes()

        output = "".join(written)
        # synchronized_output/grapheme_clustering have no sentinel to skip: always queried.
        self.assertIn(escape.PrivateMode.SYNCHRONIZED_OUTPUT.query, output)
        self.assertIn(escape.PrivateMode.GRAPHEME_CLUSTERING.query, output)
        self.assertNotIn(escape.PrivateMode.BRACKETED_PASTE.query, output)
        self.assertNotIn(escape.PrivateMode.FOCUS_REPORTING.query, output)
        self.assertNotIn(escape.PrivateMode.IN_BAND_RESIZE.query, output)
        self.assertNotIn(escape.PrivateMode.COLOR_SCHEME_REPORTING.query, output)

    @mock.patch("os.isatty", return_value=True)
    def test_in_band_resize_is_not_queried_on_iterm2_with_incomplete_reports(self, mock_isatty):
        """iTerm2 3.5.6 to 3.5.10 leave the final byte off a report; a forced preference is kept."""
        for environ, in_band_resize, expected in (
            ({"LC_TERMINAL": "iTerm2", "LC_TERMINAL_VERSION": "3.5.10"}, None, False),
            ({"LC_TERMINAL": "iTerm2", "LC_TERMINAL_VERSION": "3.5.6beta2"}, None, False),
            ({"LC_TERMINAL": "iTerm2"}, None, False),
            ({"LC_TERMINAL": "iTerm2", "LC_TERMINAL_VERSION": "3.5.10"}, True, True),
            ({"LC_TERMINAL": "iTerm2", "LC_TERMINAL_VERSION": "3.5.11"}, None, None),
            ({"LC_TERMINAL": "iTerm2", "LC_TERMINAL_VERSION": "3.6.0"}, None, None),
            # inherited by a multiplexer, which sends the reports itself
            ({"LC_TERMINAL": "iTerm2", "LC_TERMINAL_VERSION": "3.5.10", "TERM": "tmux-256color"}, None, None),
            ({"LC_TERMINAL": "iTerm2", "LC_TERMINAL_VERSION": "3.5.10", "TERM": "screen.xterm-256color"}, None, None),
            ({}, None, None),
        ):
            with self.subTest(environ=environ, in_band_resize=in_band_resize):
                with mock.patch.dict(os.environ, environ, clear=True):
                    s, written = self._screen_over_pipe(in_band_resize=in_band_resize)

                s._detect_terminal_modes()

                self.assertIs(expected, s.modes.in_band_resize)
                self.assertEqual(expected is None, escape.PrivateMode.IN_BAND_RESIZE.query in "".join(written))

    def test_not_a_tty_writes_nothing(self):
        # os.isatty is left unmocked here: a plain pipe is never a tty.
        s, written = self._screen_over_pipe()

        s._detect_terminal_modes()

        self.assertEqual([], written)

    @mock.patch("os.isatty", return_value=True)
    def test_extended_keys_query_both_protocols_before_primary_da(self, mock_isatty):
        s, written = self._screen_over_pipe(extended_keys=True)
        # set by the application, so no capability query is sent with the keyboard protocol queries
        s.set_terminal_properties(colors=s.colors, underline_styles=s.underline_styles)

        s._detect_terminal_modes()

        self.assertTrue(
            "".join(written).endswith(
                escape.KITTY_KEYBOARD_QUERY + escape.MODIFY_OTHER_KEYS_QUERY + escape.REPORT_DEVICE_ATTRIBUTES
            )
        )

    @mock.patch("os.isatty", return_value=True)
    def test_keyboard_protocols_are_queried_once_while_the_answer_is_pending(self, mock_isatty):
        s, written = self._screen_over_pipe(extended_keys=True)

        s._detect_terminal_modes()
        s._detect_terminal_modes()

        self.assertEqual(1, "".join(written).count(escape.REPORT_DEVICE_ATTRIBUTES))

    @mock.patch("os.isatty", return_value=True)
    def test_keyboard_protocols_are_not_queried_without_extended_keys(self, mock_isatty):
        s, written = self._screen_over_pipe()
        s.set_terminal_properties(colors=s.colors, underline_styles=s.underline_styles)

        s._detect_terminal_modes()

        output = "".join(written)
        self.assertNotIn(escape.KITTY_KEYBOARD_QUERY, output)
        self.assertNotIn(escape.MODIFY_OTHER_KEYS_QUERY, output)
        self.assertNotIn(escape.REPORT_DEVICE_ATTRIBUTES, output)


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestApplyPrivateModeReports(unittest.TestCase):
    """parse_input() recognizes a DECRPM reply, applies it to self.modes, and strips it out."""

    @staticmethod
    def _screen(*, bracketed_paste: bool | None = None):
        s = make_screen()
        s.modes.bracketed_paste = bracketed_paste
        send_mode_queries(s)
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        return s, written

    def test_recognized_reply_resolves_the_sentinel_and_is_not_returned(self):
        s, _written = self._screen()

        keys, _raw = s.parse_input(None, None, list(b"\x1b[?2026;1$y"))

        self.assertEqual([], keys)
        self.assertTrue(s.modes.synchronized_output)

    def test_grapheme_clustering_reply_is_recorded_without_acting_on_it(self):
        """Queried (see TestDetectTerminalModes above), but nothing enables or reads it back."""
        s, written = self._screen()

        keys, _raw = s.parse_input(None, None, list(b"\x1b[?2027;1$y"))

        self.assertEqual([], keys)
        self.assertTrue(s.modes.grapheme_clustering)
        self.assertEqual([], written)

    def test_bracketed_paste_confirmed_from_the_sentinel_is_enabled_immediately(self):
        s, written = self._screen(bracketed_paste=None)

        s.parse_input(None, None, list(b"\x1b[?2004;1$y"))

        self.assertTrue(s.modes.bracketed_paste)
        self.assertIn(escape.PrivateMode.BRACKETED_PASTE.enable_seq, "".join(written))

    def test_color_scheme_reporting_confirmed_from_the_sentinel_is_enabled_and_asked(self):
        """The terminal reports only a change, so the screen asks for the scheme it has now."""
        s = make_screen(color_scheme_reporting=None)
        send_mode_queries(s)
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        s.parse_input(None, None, list(b"\x1b[?2031;2$y"))

        self.assertTrue(s.modes.color_scheme_reporting)
        self.assertEqual(
            [escape.PrivateMode.COLOR_SCHEME_REPORTING.enable_seq + escape.REPORT_COLOR_SCHEME],
            written,
        )

    def test_in_band_resize_confirmed_on_a_started_screen_is_enabled_immediately(self):
        """A settable mode is turned on at once, and its reports count from then on."""
        for value in (1, 2):
            with self.subTest(value=value):
                s, written = self._screen()
                s._started = True

                s.parse_input(None, None, list(f"\x1b[?2048;{value}$y".encode()))

                self.assertTrue(s.modes.in_band_resize)
                self.assertTrue(s._in_band_resize)
                self.assertEqual([escape.PrivateMode.IN_BAND_RESIZE.enable_seq], written)

    def test_in_band_resize_is_not_enabled_unconfirmed_or_while_stopped(self):
        """An unsupported mode, a reply to no query, or a reply read while stopped writes nothing."""
        for reply, started, queried in (
            (b"\x1b[?2048;0$y", True, True),
            (b"\x1b[?2048;4$y", True, True),
            (b"\x1b[?2048;1$y", True, False),
            (b"\x1b[?2048;1$y", False, True),
        ):
            with self.subTest(reply=reply, started=started, queried=queried):
                s, written = self._screen()
                if not queried:
                    s._mode_queries_pending.clear()
                s._started = started

                s.parse_input(None, None, list(reply))

                self.assertFalse(s._in_band_resize)
                self.assertEqual([], written)

    def test_unrecognized_reply_resolves_the_sentinel_to_false_without_enabling(self):
        s, written = self._screen(bracketed_paste=None)

        s.parse_input(None, None, list(b"\x1b[?2004;0$y"))

        self.assertFalse(s.modes.bracketed_paste)
        self.assertEqual([], written)

    def test_reply_for_an_already_forced_mode_does_not_write_enable_again(self):
        """A mode that was never at its sentinel must not get ENABLE written a second time."""
        s, written = self._screen(bracketed_paste=True)

        s.parse_input(None, None, list(b"\x1b[?2004;1$y"))

        self.assertTrue(s.modes.bracketed_paste)
        self.assertEqual([], written)

    def test_reply_to_no_pending_query_is_dropped(self):
        """Apply a reply only as the answer to a pending query.

        Input that only looks like a reply then cannot change the modes.
        """
        s = make_screen()
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        keys, _raw = s.parse_input(None, None, list(b"\x1b[?2004;1$y"))
        self.assertEqual([], keys)
        self.assertIsNone(s.modes.bracketed_paste)

        send_mode_queries(s)
        written.clear()
        s.parse_input(None, None, list(b"\x1b[?2004;0$y\x1b[?2004;1$y"))
        self.assertFalse(s.modes.bracketed_paste)
        self.assertEqual([], written)

    def test_reply_for_a_mode_urwid_does_not_track_is_dropped_without_error(self):
        s, _written = self._screen()

        keys, _raw = s.parse_input(None, None, list(b"\x1b[?9999;1$y"))

        self.assertEqual([], keys)

    def test_ordinary_input_around_a_reply_still_comes_through(self):
        s, _written = self._screen()

        keys, _raw = s.parse_input(None, None, [ord("a"), *b"\x1b[?2026;1$y", ord("b")])

        self.assertEqual(["a", "b"], keys)
        self.assertTrue(s.modes.synchronized_output)

    def test_past_end_mouse_events_dropped_without_sgr_reports(self):
        """An X10 report at the past-end NUL byte is dropped once the terminal answered 1006 as unsupported."""
        past_end = [*b"\x1b[M", 32, 0, 33]
        inside = [*b"\x1b[M", 32, 255, 33]
        release = [*b"\x1b[M", 35, 0, 33]
        for sgr, expected in (
            (None, [("mouse press", 1, 223, 0), ("mouse press", 1, 222, 0), ("mouse release", 0, 223, 0)]),
            (False, [("mouse press", 1, 222, 0), ("mouse release", 0, 223, 0)]),
        ):
            with self.subTest(sgr=sgr):
                s, _written = self._screen()
                s.modes.mouse_sgr_mode = sgr
                keys, _raw = s.parse_input(None, None, [*past_end, *inside, *release])
                self.assertEqual(expected, keys)

    def test_sgr_reply_applies_to_the_mouse_events_after_it(self):
        for value in (0, 4):
            with self.subTest(value=value):
                s, _written = self._screen()
                reply = f"\x1b[?1006;{value}$y\x1b[M".encode()
                keys, _raw = s.parse_input(None, None, [*reply, 32, 0, 33, ord("a")])
                self.assertEqual(["a"], keys)


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestTerminalCapabilities(unittest.TestCase):
    """The XTVERSION and XTGETTCAP replies raise the colour count and turn the underline styles on."""

    @staticmethod
    def _screen(*, colors: int = 16, query: bool = True) -> Screen:
        s = make_screen()
        # as if detected, so the replies may raise them
        s._terminal_properties = dataclasses.replace(s._terminal_properties, colors=colors, underline_styles=False)
        s.write = lambda data: None
        s.flush = lambda: None
        if query:
            send_mode_queries(s)
        return s

    def test_queries_end_with_primary_da(self):
        s = make_screen()
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        send_mode_queries(s)
        send_mode_queries(s)

        output = "".join(written)
        capability_queries = (
            escape.REPORT_TERMINAL_VERSION
            + escape.REPORT_NOTIFICATIONS
            + "".join(escape.request_capability(name) for name in ("colors", "RGB", "Tc", "Smulx", "Setulc"))
        )
        self.assertIn(escape.REPORT_DEFAULT_COLORS + capability_queries + escape.REPORT_DEVICE_ATTRIBUTES, output)
        # sent once while the answer is pending
        self.assertEqual(1, output.count(escape.REPORT_TERMINAL_VERSION))

    def test_no_query_when_the_application_set_both_properties(self):
        s = make_screen()
        s.colors = 256
        s.set_terminal_properties(underline_styles=False)
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        send_mode_queries(s)

        self.assertNotIn(escape.REPORT_TERMINAL_VERSION, "".join(written))
        self.assertNotIn(escape.REPORT_DEVICE_ATTRIBUTES, "".join(written))

    def test_no_query_on_the_linux_console(self):
        s = make_screen()
        s.term = "linux"
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        send_mode_queries(s)

        self.assertNotIn(escape.REPORT_TERMINAL_VERSION, "".join(written))

    def test_replies_raise_the_detected_properties(self):
        for label, reply, colors, underline_styles in (
            ("colors", _capabilities_reply(("colors", "256")), 256, False),
            ("RGB", _capabilities_reply(("RGB", "")), 2**24, False),
            ("RGB bits", _capabilities_reply(("RGB", "8")), 2**24, False),
            ("RGB bits per component", _capabilities_reply(("RGB", "8/8/8")), 2**24, False),
            ("RGB of a palette", _capabilities_reply(("RGB", "-1"), ("colors", "256")), 256, False),
            ("Tc", _capabilities_reply(("Tc", "")), 2**24, False),
            ("Smulx", _capabilities_reply(("Smulx", "\x1b[4:%p1%dm")), 16, True),
            ("Setulc", _capabilities_reply(("Setulc", "\x1b[58:2::%p1%dm")), 16, True),
            ("unknown capabilities", _capabilities_reply(("RGB", None), ("Smulx", None)), 16, False),
            ("fewer colours", _capabilities_reply(("colors", "8")), 16, False),
        ):
            with self.subTest(label):
                s = self._screen()

                keys, _raw = s.parse_input(None, None, [*reply, ord("a")])

                self.assertEqual(["a"], keys)
                self.assertEqual((colors, underline_styles), (s.colors, s.underline_styles))

    def test_default_color_replies_are_kept(self):
        s = self._screen()
        self.assertEqual((None, None), s.terminal_default_colors)

        keys, _raw = s.parse_input(None, None, [*b"\x1b]11;rgb:ffff/ffff/dddd\x07\x1b]10;rgb:0/0/0\x1b\\", ord("a")])

        self.assertEqual(["a"], keys)
        self.assertEqual(("rgb:0/0/0", "rgb:ffff/ffff/dddd"), s.terminal_default_colors)

    def test_default_color_reply_after_primary_da_is_dropped(self):
        s = self._screen()
        keys, _raw = s.parse_input(None, None, [*b"\x1b[?62;22c\x1b]11;rgb:0/0/0\x07"])
        self.assertEqual(([], (None, None)), (keys, s.terminal_default_colors))

    def test_terminal_version_turns_the_underline_styles_on(self):
        s = self._screen()
        with mock.patch.dict(raw_detection._XTVERSION_UNDERLINE_STYLE_FLOORS, {"term": (1, 2)}):
            s.parse_input(None, None, list(b"\x1bP>|Term(1.1)\x1b\\"))
            self.assertFalse(s.underline_styles)
            s.parse_input(None, None, list(b"\x1bP>|Term(1.2.3)\x1b\\"))
        self.assertTrue(s.underline_styles)

    def test_terminal_version_of_a_true_color_terminal(self):
        # tmux converts 24-bit colours for the terminal around it
        for reply in (
            b"\x1bP>|Konsole 25.12.3\x1b\\",
            b"\x1bP>|tmux 3.6\x1b\\",
            b"\x1bP>|xterm.js(6.1.0-beta.337)\x1b\\",
        ):
            with self.subTest(reply=reply):
                s = self._screen(colors=256)
                s.parse_input(None, None, list(reply))
                self.assertEqual(2**24, s.colors)

        s = self._screen(colors=256)
        s.parse_input(None, None, list(b"\x1bP>|XTerm(407)\x1b\\"))
        self.assertEqual(256, s.colors)

    def test_a_reply_does_not_lower_or_override(self):
        s = self._screen(colors=256)
        s.parse_input(None, None, list(_capabilities_reply(("colors", "88"))))
        self.assertEqual(256, s.colors)

        s = self._screen()
        s.set_terminal_properties(colors=16)
        s.parse_input(None, None, list(_capabilities_reply(("RGB", ""), ("Smulx", ""))))
        self.assertEqual((16, True), (s.colors, s.underline_styles))

        # the constructor's setting is the application's choice as well
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = make_screen(
            read_fd,
            underline_styles=False,
        )
        s.write = lambda data: None
        s.flush = lambda: None
        send_mode_queries(s)
        s.parse_input(None, None, list(_capabilities_reply(("Smulx", ""))))
        self.assertFalse(s.underline_styles)

    def test_a_reply_does_not_change_the_colors_the_environment_decided(self):
        for environ, colors in (
            ({"NO_COLOR": "1"}, 1),
            ({"CLICOLOR": "0"}, 1),
            ({"FORCE_COLOR": "1"}, 16),
            ({"FORCE_COLOR": "2"}, 256),
        ):
            with self.subTest(environ=environ), mock.patch.dict(os.environ, environ):
                for name in {"NO_COLOR", "CLICOLOR", "FORCE_COLOR", "CLICOLOR_FORCE"} - environ.keys():
                    os.environ.pop(name, None)
                s = make_screen()
                s.write = lambda data: None
                s.flush = lambda: None
                send_mode_queries(s)

                s.parse_input(None, None, list(_capabilities_reply(("RGB", ""), ("Tc", ""), ("Smulx", ""))))
                s.parse_input(None, None, list(b"\x1bP>|Konsole 25.12.3\x1b\\"))

                self.assertEqual((colors, True), (s.colors, s.underline_styles))

    def test_only_replies_before_primary_da_count(self):
        reply = list(_capabilities_reply(("RGB", "")))
        s = self._screen(query=False)
        s.parse_input(None, None, reply)
        self.assertEqual(16, s.colors)

        s = self._screen()
        keys, _raw = s.parse_input(None, None, [*b"\x1b[?62;22c", *reply])
        self.assertEqual(([], 16), (keys, s.colors))
        written: list[str] = []
        s.write = written.append
        send_mode_queries(s)
        # the terminal answered what it could, so it is not asked again
        self.assertNotIn(escape.REPORT_TERMINAL_VERSION, "".join(written))

    def test_a_stop_before_the_answer_asks_again(self):
        s = self._screen()
        s._disable_keyboard_protocol()
        written: list[str] = []
        s.write = written.append

        send_mode_queries(s)

        self.assertIn(escape.REPORT_TERMINAL_VERSION, "".join(written))


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestNotify(unittest.TestCase):
    """notify() writes OSC 99 where the terminal answered its query, OSC 9 to iTerm2 and OSC 777 elsewhere."""

    DEVICE_ATTRIBUTES = b"\x1b[?62;22c"
    # the process each OSC 99 identifier names
    PID = os.getpid()

    def _screen(self, *, environ: dict[str, str] | None = None) -> tuple[Screen, list[str]]:
        """Build a started screen after its startup queries, on a terminal named by *environ*."""
        clean = {name: value for name, value in os.environ.items() if name != "TERM_PROGRAM"}
        with mock.patch.dict(os.environ, {**clean, **(environ or {})}, clear=True):
            s = make_screen()
        s.term = "xterm-256color"
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        send_mode_queries(s)
        s._started = True
        written.clear()
        return s, written

    def test_sequence_by_terminal(self):
        for label, environ, replies, expected in (
            # kitty 0.45 and Konsole 25.12, whose answer has ";" after the identifier
            (
                "kitty",
                None,
                b"\x1b]99;i=urwid:p=?;a=focus,report:p=title,body\x1b\\",
                f"\x1b]99;i=urwid{self.PID}-1:d=0;Build\x1b\\\x1b]99;i=urwid{self.PID}-1:p=body;done; 3 tests\x1b\\",
            ),
            (
                "Konsole",
                None,
                b"\x1b]99;i=urwid;p=?;p=title,body\x1b\\",
                f"\x1b]99;i=urwid{self.PID}-1:d=0;Build\x1b\\\x1b]99;i=urwid{self.PID}-1:p=body;done; 3 tests\x1b\\",
            ),
            ("iTerm2 by its version", None, b"\x1bP>|iTerm2 3.5.0\x1b\\", "\x1b]9;Build: done; 3 tests\x1b\\"),
            ("iTerm2 by TERM_PROGRAM", {"TERM_PROGRAM": "iTerm.app"}, b"", "\x1b]9;Build: done; 3 tests\x1b\\"),
            ("iTerm2 and a subcommand", {"TERM_PROGRAM": "iTerm.app"}, b"", "\x1b]9; 4;1: done; 3 tests\x1b\\"),
            ("no answer", None, b"\x1bP>|XTerm(407)\x1b\\", "\x1b]777;notify;Build;done; 3 tests\x1b\\"),
            # tmux 3.6 forwards only its passthrough, with each ESC inside doubled
            (
                "tmux by its version",
                None,
                b"\x1bP>|tmux 3.6\x1b\\",
                "\x1bPtmux;\x1b\x1b]777;notify;Build;done; 3 tests\x1b\x1b\\\x1b\\",
            ),
        ):
            with self.subTest(label):
                s, written = self._screen(environ=environ)
                s.parse_input(None, None, [*replies, *self.DEVICE_ATTRIBUTES])

                s.notify("4;1" if "subcommand" in label else "Build", "done; 3 tests")

                self.assertEqual([expected], written)

    def test_tmux_passthrough_by_term(self):
        """A TERM naming tmux wraps the sequence without a version reply; one naming screen does not.

        tmux does not answer the OSC 99 query; the case with its answer checks that two sequences share one wrap.
        A version reply naming another terminal wins over TERM.
        """
        for term, replies, expected in (
            (
                "tmux-256color",
                b"\x1b]99;i=urwid:p=?;p=title,body\x1b\\",
                f"\x1bPtmux;\x1b\x1b]99;i=urwid{self.PID}-1:d=0;Build\x1b\x1b\\"
                f"\x1b\x1b]99;i=urwid{self.PID}-1:p=body;done\x1b\x1b\\\x1b\\",
            ),
            ("screen.xterm-256color", b"", "\x1b]777;notify;Build;done\x1b\\"),
            ("tmux-256color", b"\x1bP>|foot(1.20.2)\x1b\\", "\x1b]777;notify;Build;done\x1b\\"),
        ):
            with self.subTest(term=term, replies=replies):
                s, written = self._screen()
                s.term = term
                s.parse_input(None, None, [*replies, *self.DEVICE_ATTRIBUTES])

                s.notify("Build", "done")

                self.assertEqual([expected], written)

    def test_reply_counts_only_while_the_startup_queries_wait(self):
        s, written = self._screen()
        s.parse_input(None, None, list(self.DEVICE_ATTRIBUTES))

        s.parse_input(None, None, list(b"\x1b]99;i=urwid:p=?;p=title\x1b\\"))
        s.notify("Build")

        self.assertEqual(["\x1b]777;notify;Build;\x1b\\"], written)

    def test_each_osc_99_notification_has_its_own_identifier(self):
        s, written = self._screen()
        s.parse_input(None, None, [*b"\x1b]99;i=urwid:p=?;\x1b\\", *self.DEVICE_ATTRIBUTES])

        s.notify("One")
        s.notify("Two")

        self.assertEqual([f"\x1b]99;i=urwid{self.PID}-1;One\x1b\\", f"\x1b]99;i=urwid{self.PID}-2;Two\x1b\\"], written)

    def test_controls_are_removed(self):
        s, written = self._screen()
        s.parse_input(None, None, list(self.DEVICE_ATTRIBUTES))

        s.notify("a;b\x07c\x1b[7m", "d\te\x9bf\nok")

        self.assertEqual(["\x1b]777;notify;abc[7m;def" + "ok\x1b\\"], written)

    def test_encoding_controls_and_gaps_are_replaced(self):
        """In a single-byte encoding, a character written as a C1 control byte, or not at all, becomes ``?``."""
        s, written = self._screen()
        s.parse_input(None, None, list(self.DEVICE_ATTRIBUTES))

        with (
            mock.patch.object(urwid.util, "get_encoding_mode", return_value="narrow"),
            mock.patch.object(urwid.util, "get_encoding", return_value="cp1252"),
        ):
            # cp1252 writes œ as 0x9c, ST, and has no Ж
            s.notify("C\u0153ur", "\u0416")

        self.assertEqual(["\x1b]777;notify;C?ur;?\x1b\\"], written)

    def test_not_sent_where_it_would_print(self):
        s, written = self._screen()
        s.term = "linux"

        s.notify("Build")

        self.assertEqual([], written)

    def test_refused_before_the_start(self):
        s, _written = self._screen()
        s._started = False

        with self.assertRaises(RuntimeError):
            s.notify("Build")


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestColorScheme(unittest.TestCase):
    """A colour scheme report is input while mode 2031 is on, and the screen then asks for the default colours again."""

    LIGHT = b"\x1b[?997;2n"
    DEVICE_ATTRIBUTES = b"\x1b[?62;22c"
    QUERY = escape.REPORT_DEFAULT_COLORS + escape.REPORT_DEVICE_ATTRIBUTES

    def _screen(self, **options: typing.Any) -> tuple[Screen, list[str]]:
        s = make_screen(**options)
        s.term = "xterm-256color"
        s._started = True
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        return s, written

    def test_report_is_input_and_refreshes_the_default_colors(self):
        s, written = self._screen(color_scheme_reporting=True)

        keys, _raw = s.parse_input(None, None, [ord("a"), *self.LIGHT, ord("b")])

        self.assertEqual(["a", ("color scheme", "light"), "b"], keys)
        self.assertEqual([self.QUERY], written)
        # the replies count up to the Primary DA reply that ends them
        s.parse_input(None, None, [*b"\x1b]11;rgb:ffff/ffff/ffff\x1b\\", *self.DEVICE_ATTRIBUTES])
        s.parse_input(None, None, list(b"\x1b]10;rgb:0/0/0\x1b\\"))
        self.assertEqual((None, "rgb:ffff/ffff/ffff"), s.terminal_default_colors)

    def test_first_report_after_the_startup_query_asks_nothing(self):
        """The start asked for the default colours, so the answer to its colour scheme question needs no new query."""
        for answered_before in (False, True):
            with self.subTest(answered_before=answered_before):
                s, written = self._screen(color_scheme_reporting=True)
                s._capabilities_answered = answered_before
                send_mode_queries(s)
                s.parse_input(None, None, list(self.DEVICE_ATTRIBUTES))
                written.clear()

                s.parse_input(None, None, list(self.LIGHT))
                # a start that did not ask for them, as its terminal answered before, asks after the report
                self.assertEqual([self.QUERY] if answered_before else [], written)

                if not answered_before:
                    # a later report is a change, so the default colours are asked for again
                    s.parse_input(None, None, list(self.LIGHT))
                    self.assertEqual([self.QUERY], written)

    def test_first_report_after_detection_asks_nothing(self):
        """The mode turned on by its DECRQM reply asks the start's question too, which needs no new query."""
        s, written = self._screen(color_scheme_reporting=None)
        send_mode_queries(s)
        written.clear()

        s.parse_input(None, None, [*b"\x1b[?2031;2$y", *self.DEVICE_ATTRIBUTES])
        self.assertEqual([escape.PrivateMode.COLOR_SCHEME_REPORTING.enable_seq + escape.REPORT_COLOR_SCHEME], written)
        written.clear()

        keys, _raw = s.parse_input(None, None, list(self.LIGHT))
        self.assertEqual(([("color scheme", "light")], []), (keys, written))

    def test_report_is_dropped_while_the_mode_is_off(self):
        for color_scheme_reporting in (False, None):
            with self.subTest(color_scheme_reporting=color_scheme_reporting):
                s, written = self._screen(color_scheme_reporting=color_scheme_reporting)

                keys, _raw = s.parse_input(None, None, [*self.LIGHT, ord("a")])

                self.assertEqual((["a"], []), (keys, written))

    def test_query_waits_for_the_startup_replies(self):
        """The query ends with a Primary DA request, so it waits until no other query waits for that reply."""
        s, written = self._screen(color_scheme_reporting=True)
        s._capability_query_pending = True

        keys, _raw = s.parse_input(None, None, list(self.LIGHT))

        self.assertEqual(([("color scheme", "light")], []), (keys, written))
        s.parse_input(None, None, list(self.DEVICE_ATTRIBUTES))
        self.assertEqual([self.QUERY], written)
        self.assertTrue(s._default_color_query_pending)

        # a second report while the query waits sends it once more after the reply
        written.clear()
        s.parse_input(None, None, list(self.LIGHT))
        self.assertEqual([], written)
        s.parse_input(None, None, list(self.DEVICE_ATTRIBUTES))
        self.assertEqual([self.QUERY], written)

    def test_stop_forgets_the_query(self):
        """A query sent, or one still to be sent, ends with the run."""
        for stop in ("_disable_keyboard_protocol", "_forget_stop_state"):
            with self.subTest(stop=stop):
                s, written = self._screen(color_scheme_reporting=True)
                s.parse_input(None, None, list(self.LIGHT))
                getattr(s, stop)()
                s.parse_input(None, None, list(b"\x1b]11;rgb:0/0/0\x07"))
                self.assertEqual((None, None), s.terminal_default_colors)

                # a query waiting for the startup replies is not sent after a stop
                s, written = self._screen(color_scheme_reporting=True)
                s._capability_query_pending = True
                s.parse_input(None, None, list(self.LIGHT))
                getattr(s, stop)()
                s._capability_query_pending = True
                s.parse_input(None, None, list(self.DEVICE_ATTRIBUTES))
                self.assertEqual([], written)

    def test_linux_console_is_not_asked(self):
        s, written = self._screen(color_scheme_reporting=True)
        s.term = "linux"

        keys, _raw = s.parse_input(None, None, list(self.LIGHT))

        self.assertEqual(([("color scheme", "light")], []), (keys, written))


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestCellSize(unittest.TestCase):
    """The cell size comes from the system's pixels, or else from the reply to a text area query sent per size."""

    QUERY = escape.REPORT_TEXT_AREA_SIZE + escape.REPORT_DEVICE_ATTRIBUTES
    DEVICE_ATTRIBUTES = b"\x1b[?62;22c"
    # VTE 0.84 answers for 80x24 cells of 8x17 pixels
    VTE_REPLY = b"\x1b[4;408;640t"

    def _screen(self, window_size: tuple[int, int, int, int]) -> tuple[Screen, list[str]]:
        """Build a screen just started on a terminal whose system size is *window_size*: rows, columns, pixels."""
        s = make_screen()
        s.term = "xterm-256color"
        s._started = True
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        for name, value in (("_system_window_size", window_size), ("_is_real_terminal", True)):
            patcher = mock.patch.object(s, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # what the start sets, without its other queries
        s._text_area_check = True
        return s, written

    def feed(self, s: Screen, data: bytes = b"a") -> list:
        return s.parse_input(None, None, list(data))[0]

    def resize(self, s: Screen, window_size: tuple[int, int, int, int], report: bytes = b"") -> None:
        """Resize the terminal, reported by SIGWINCH, or by *report* when it is given, with no key after it."""
        s._system_window_size.return_value = window_size
        if report:
            s._in_band_resize = True
        else:
            s._resized = True
        self.assertEqual(["window resize"], self.feed(s, report))

    def test_system_pixels_give_it_without_a_query(self):
        # xterm 407 with its 2-pixel border: 80 columns of 6 pixels and 24 rows of 13
        s, written = self._screen((24, 80, 484, 316))

        self.feed(s)

        self.assertEqual(((6, 13), []), (s.cell_size, written))

    def test_text_area_reply_gives_it_once_per_size(self):
        s, written = self._screen((24, 80, 0, 0))
        self.assertIsNone(s.cell_size)

        self.assertEqual(["a"], self.feed(s))
        self.assertEqual([self.QUERY], written)
        self.assertEqual(["a"], self.feed(s, self.VTE_REPLY + self.DEVICE_ATTRIBUTES + b"a"))
        self.assertEqual((8, 17), s.cell_size)

        # a resize to the same size asks nothing, one to a new size asks again; the last cell size stands meanwhile
        self.resize(s, (24, 80, 0, 0))
        self.feed(s)
        self.assertEqual([self.QUERY], written)
        self.resize(s, (30, 100, 0, 0))
        self.assertEqual(([self.QUERY, self.QUERY], (8, 17)), (written, s.cell_size))

    def test_unknown_pixel_size_is_a_reply_and_no_cell_size(self):
        """A reply of 0 by 0 pixels, as urwid's Terminal answers, ends the query and reaches the application as nothing.

        A terminal of 0 columns and rows takes no cell size from any reply.
        """
        for label, window_size, reply in (
            ("unknown pixels", (24, 80, 0, 0), b"\x1b[4;0;0t"),
            ("unknown pixels on a terminal without a size", (0, 0, 0, 0), b"\x1b[4;0;0t"),
            ("pixels on a terminal without a size", (0, 0, 0, 0), self.VTE_REPLY),
        ):
            with self.subTest(label):
                s, written = self._screen(window_size)
                self.feed(s)

                self.assertEqual(["a"], self.feed(s, reply + self.DEVICE_ATTRIBUTES + b"a"))
                self.assertEqual(([self.QUERY], None), (written, s.cell_size))

    def test_in_band_resize_asks_again(self):
        """A window size report, which is how a Windows console reports a resize, asks as a SIGWINCH does."""
        s, written = self._screen((24, 80, 0, 0))
        self.feed(s)
        self.feed(s, self.VTE_REPLY + self.DEVICE_ATTRIBUTES)

        self.resize(s, (30, 100, 0, 0), escape.window_size_report(100, 30).encode())

        self.assertEqual([self.QUERY, self.QUERY], written)

    def test_reply_for_another_size_is_dropped(self):
        for label, window_size, reply in (
            ("resized before the terminal read the query", (30, 100, 0, 0), self.VTE_REPLY),
            ("fewer pixels than cells", (24, 80, 0, 0), b"\x1b[4;20;40t"),
        ):
            with self.subTest(label):
                s, _written = self._screen((24, 80, 0, 0))
                self.feed(s)
                s._system_window_size.return_value = window_size

                self.feed(s, reply + self.DEVICE_ATTRIBUTES)

                self.assertIsNone(s.cell_size)

    def test_reply_counts_only_while_the_query_waits(self):
        s, written = self._screen((24, 80, 0, 0))
        s._text_area_check = False

        self.assertEqual([], self.feed(s, self.VTE_REPLY))
        self.assertIsNone(s.cell_size)
        # a terminal that answers nothing is asked once for the size, and its Primary DA reply ends the wait
        s._text_area_check = True
        self.feed(s)
        self.feed(s, self.DEVICE_ATTRIBUTES)
        self.feed(s, self.VTE_REPLY)
        self.assertEqual(([self.QUERY], None), (written, s.cell_size))

    def test_query_waits_for_the_other_queries(self):
        for pending in ("_capability_query_pending", "_default_color_query_pending"):
            with self.subTest(pending):
                s, written = self._screen((24, 80, 0, 0))
                setattr(s, pending, True)

                self.feed(s)
                self.assertEqual([], written)
                self.feed(s, self.DEVICE_ATTRIBUTES)
                self.assertEqual([self.QUERY], written)

    def test_start_and_stop_forget_the_run(self):
        s, written = self._screen((24, 80, 0, 0))
        self.feed(s)
        s._disable_keyboard_protocol()
        self.assertFalse(s._text_area_query_pending)

        self.feed(s, self.VTE_REPLY + self.DEVICE_ATTRIBUTES)
        self.assertIsNone(s.cell_size)
        s._text_area_query_pending = True
        self.feed(s, self.VTE_REPLY + self.DEVICE_ATTRIBUTES)
        self.assertEqual((8, 17), s.cell_size)

        # another terminal may answer the next start, so its cell size is asked for again
        s._capabilities_answered = True
        send_mode_queries(s)
        written.clear()
        self.assertIsNone(s.cell_size)
        self.feed(s)
        self.assertEqual([self.QUERY], written)

    def test_linux_console_is_not_asked(self):
        s, written = self._screen((24, 80, 0, 0))
        s.term = "linux"

        self.feed(s)

        self.assertEqual(([], None), (written, s.cell_size))


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestMousePixels(unittest.TestCase):
    """Mode 1016 is turned on where the terminal reports it, and its reports become cells with a pixel offset."""

    MODE = escape.PrivateMode.MOUSE_SGR_PIXEL_MODE
    SUPPORTED = b"\x1b[?1016;2$y\x1b[?1006;2$y\x1b[?62;22c"
    CONFIRMED = b"\x1b[?1016;1$y"

    def _screen(self, *, mouse_pixels: bool = True) -> tuple[Screen, list[str]]:
        """Build a started screen with mouse tracking on, on an 80x24 terminal of 6x13 cells, after its queries."""
        s = make_screen(mouse_pixels=mouse_pixels)
        s.term = "xterm-256color"
        s._started = True
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        patcher = mock.patch.object(s, "_system_window_size", return_value=(24, 80, 484, 316))
        patcher.start()
        self.addCleanup(patcher.stop)
        send_mode_queries(s)
        s.get_cols_rows()
        s.set_mouse_tracking()
        return s, written

    def feed(self, s: Screen, data: bytes) -> list:
        return s.parse_input(None, None, list(data))[0]

    def test_reports_after_the_confirmation_carry_pixels(self):
        s, written = self._screen()
        self.assertIn(self.MODE.query, written[0])
        self.assertEqual(escape.MOUSE_TRACKING_ON, written[-1])

        # a report the terminal sent before it read the mode carries cells
        self.assertEqual([("mouse press", 1, 2, 1)], self.feed(s, self.SUPPORTED + b"\x1b[<0;3;2M"))
        self.assertEqual(self.MODE.enable_seq + self.MODE.query, written[-1])
        self.assertEqual([("mouse press", 1, 2, 1)], self.feed(s, b"\x1b[<0;3;2M"))

        keys = self.feed(s, self.CONFIRMED + b"\x1b[<0;14;28M\x1b[<0;1;1m\x1b[<0;0;0M\x1b[<32;9999;9999M")
        self.assertEqual(
            [
                ("mouse press", 1, 2, 2, (1, 1)),
                # xterm's first pixel is 1, kitty's 0
                ("mouse release", 1, 0, 0, (0, 0)),
                ("mouse press", 1, 0, 0, (0, 0)),
                # past the last cell, such as in the border
                ("mouse drag", 1, 79, 23, (5, 12)),
            ],
            [(*key, key.pixel_offset) for key in keys],
        )
        self.assertTrue(all(isinstance(key, urwid.display.PixelMouseEvent) for key in keys))

    def test_tracking_off_and_stop_turn_the_mode_off(self):
        s, written = self._screen()
        s._terminal_changed = True
        self.feed(s, self.SUPPORTED + self.CONFIRMED)
        self.assertIn(self.MODE.disable_seq + escape.MOUSE_TRACKING_OFF, s.stop_sequence())

        s.set_mouse_tracking(False)
        self.assertEqual(self.MODE.disable_seq + escape.MOUSE_TRACKING_OFF, written[-1])
        self.assertNotIn(self.MODE.disable_seq, s.stop_sequence())
        self.assertEqual([("mouse press", 1, 2, 1)], self.feed(s, b"\x1b[<0;3;2M"))

        # turned on again, the reports carry cells until the new confirmation
        s.set_mouse_tracking()
        self.assertEqual(self.MODE.enable_seq + self.MODE.query, written[-1])
        self.assertEqual([("mouse press", 1, 2, 1)], self.feed(s, b"\x1b[<0;3;2M"))

    def test_mode_stays_off_where_it_cannot_be_used(self):
        for label, mouse_pixels, replies in (
            ("not asked for", False, self.SUPPORTED),
            ("not recognised", True, b"\x1b[?1016;0$y\x1b[?1006;2$y\x1b[?62;22c"),
            ("no SGR reports", True, b"\x1b[?1016;2$y\x1b[?1006;0$y\x1b[?62;22c"),
            ("not set when asked", True, self.SUPPORTED + b"\x1b[?1016;2$y"),
        ):
            with self.subTest(label):
                s, written = self._screen(mouse_pixels=mouse_pixels)
                self.assertEqual(mouse_pixels, self.MODE.query in written[0])

                self.feed(s, replies)

                self.assertEqual([("mouse press", 1, 2, 1)], [tuple(key) for key in self.feed(s, b"\x1b[<0;3;2M")])
                self.assertNotIsInstance(self.feed(s, b"\x1b[<0;3;2M")[0], urwid.display.PixelMouseEvent)

    def test_text_area_reply_turns_the_mode_on(self):
        """A cell size that only the reply to the text area query gives turns the mode on when the reply comes."""
        s, written = self._screen()
        s._system_window_size.return_value = (24, 80, 0, 0)
        s._is_real_terminal = lambda: True

        self.feed(s, self.SUPPORTED)
        self.assertNotIn(self.MODE.enable_seq, "".join(written))
        self.assertEqual(escape.REPORT_TEXT_AREA_SIZE + escape.REPORT_DEVICE_ATTRIBUTES, written[-1])

        self.feed(s, b"\x1b[4;312;480t\x1b[?62;22c")
        self.assertEqual(self.MODE.enable_seq + self.MODE.query, written[-1])
        keys = self.feed(s, self.CONFIRMED + b"\x1b[<0;14;28M")
        self.assertEqual([(1, 1)], [key.pixel_offset for key in keys])

    def test_restart_turns_the_mode_on_without_asking_again(self):
        s, written = self._screen()
        self.feed(s, self.SUPPORTED + self.CONFIRMED)
        s.set_mouse_tracking(False)
        written.clear()

        send_mode_queries(s)
        s.set_mouse_tracking()

        self.assertNotIn(self.MODE.query, written[0])
        self.assertEqual(self.MODE.enable_seq + self.MODE.query, written[-1])

    def test_normal_buffer_keeps_the_offset(self):
        s, _written = self._screen()
        s._rows_used = 4
        s._frame_origin = 10

        (event,) = s._apply_frame_origin([urwid.display.PixelMouseEvent("mouse press", 1, 2, 12, pixel_offset=(1, 3))])

        self.assertEqual((("mouse press", 1, 2, 2), (1, 3)), (event, event.pixel_offset))

    def test_no_cell_size_keeps_the_mode_off(self):
        s, written = self._screen()
        s._system_window_size.return_value = (24, 80, 0, 0)

        self.feed(s, self.SUPPORTED)

        self.assertNotIn(self.MODE.enable_seq, "".join(written))


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestColorProbe(unittest.TestCase):
    """The rendition probe: sent once per run on the alternate screen, and its reply confirms the colour count."""

    PROBE = "\x1b[48:2::135:175:215m\x1bP$qm\x1b\\\x1b[49m\x1b[c"
    ALTERNATE_SET = b"\x1b[?1049;1$y"
    DEVICE_ATTRIBUTES = b"\x1b[?62;22c"
    ATTR = AttrSpec("light red,bold", "dark blue")
    # the SGR sequence ATTR is drawn with on a 16-colour xterm
    RENDITION = "\x1b[0;91;1;44m"

    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"TERM": "xterm"})
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("NO_COLOR", "CLICOLOR", "FORCE_COLOR", "CLICOLOR_FORCE"):
            os.environ.pop(name, None)
        self.screen = make_screen()
        self.screen._terminal_properties = dataclasses.replace(self.screen._terminal_properties, colors=16)
        self.written: list[str] = []
        self.screen.write = self.written.append
        self.screen.flush = lambda: None

    def start(self, *, alternate_buffer: bool = True) -> None:
        """Start a run as `_start()` does: switch screens, then send the queries."""
        self.screen._started = True
        self.screen._alternate_buffer = alternate_buffer
        send_mode_queries(self.screen)

    def frame(self, attr: object = None, text: bytes = b"ab") -> str:
        """Draw a one-row frame of *text* in *attr*, ATTR by default, and return what it wrote."""
        canvas = urwid.TextCanvas([text], [[(self.ATTR if attr is None else attr, len(text))]], maxcol=len(text))
        start = len(self.written)
        self.screen.draw_screen((len(text), 1), canvas)
        return "".join(self.written[start:])

    def feed(self, data: bytes) -> list:
        return self.screen.parse_input(None, None, list(data))[0]

    def probes(self) -> int:
        return "".join(self.written).count(self.PROBE)

    def test_sent_after_the_alternate_screen_report_and_the_startup_reply(self):
        self.start()
        self.assertEqual(0, self.probes())
        self.frame()
        self.assertEqual(0, self.probes())

        self.assertEqual([], self.feed(self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES))

        self.assertEqual(self.PROBE + self.RENDITION, self.written[-1])
        self.assertEqual([], self.feed(b"\x1bP1$r0;48:2::135:175:215m\x1b\\" + self.DEVICE_ATTRIBUTES))
        self.assertEqual(2**24, self.screen.colors)
        self.assertIs(raw_base._ColorProbe.FINISHED, self.screen._color_probe)

    def test_waits_for_the_default_color_query_of_a_color_scheme_report(self):
        """The probe's Primary DA request would end that query's replies, so the probe waits for its reply."""
        self.screen.modes.color_scheme_reporting = True
        self.start()
        # no frame yet, so the startup reply sends no probe;
        # the first report answers the start's question, and the second, a change, sends its query
        self.feed(self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES + b"\x1b[?997;1n\x1b[?997;2n")
        self.assertTrue(self.screen._default_color_query_pending)
        self.frame()

        self.assertEqual(["a"], self.feed(b"a"))
        self.assertEqual(0, self.probes())
        self.feed(self.DEVICE_ATTRIBUTES)
        self.assertFalse(self.screen._default_color_query_pending)
        self.assertEqual(self.PROBE + self.RENDITION, self.written[-1])

    def test_kitty_primary_da_reply_ends_the_startup_queries(self):
        """Read kitty's Primary DA reply, which ends its parameters with an empty one, as a reply.

        kitty 0.45 answers ``CSI ? 62;52;c``; the reply is not passed on as a key.
        """
        self.start()
        self.frame()

        self.assertEqual(["a"], self.feed(self.ALTERNATE_SET + b"\x1b[?62;52;ca"))

        self.assertFalse(self.screen._capability_query_pending)
        self.assertEqual(self.PROBE + self.RENDITION, self.written[-1])

    def test_report_and_startup_reply_in_separate_batches(self):
        self.start()
        self.frame()
        self.feed(self.ALTERNATE_SET)
        self.assertEqual(0, self.probes())
        self.feed(self.DEVICE_ATTRIBUTES)
        self.assertEqual(1, self.probes())

    def test_no_probe_without_a_report_of_the_alternate_screen(self):
        reset_reply = b"\x1bP1$r0;48:5:110m\x1b\\"
        for label, report, alternate_buffer in (
            ("reset", b"\x1b[?1049;2$y", True),
            ("not recognised", b"\x1b[?1049;0$y", True),
            ("no report", b"", True),
            ("normal screen asked for", self.ALTERNATE_SET, False),
        ):
            with self.subTest(label):
                self.written.clear()
                self.start(alternate_buffer=alternate_buffer)
                self.frame()
                self.feed(report + self.DEVICE_ATTRIBUTES + reset_reply + self.DEVICE_ATTRIBUTES + b"a")
                output = "".join(self.written)
                self.assertNotIn("48:2::135:175:215", output)
                self.assertNotIn(escape.REQUEST_RENDITION, output)
                self.assertEqual(16, self.screen.colors)

    def test_no_probe_when_the_colors_are_decided(self):
        for label, decide in (
            ("application", lambda: self.screen.set_terminal_properties(colors=16)),
            ("assigned", lambda: setattr(self.screen, "colors", 16)),
            ("environment", lambda: setattr(self.screen, "_colors_from_environment", True)),
        ):
            with self.subTest(label):
                self.setUp()
                decide()
                self.start()
                self.frame()
                self.feed(self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES)
                self.feed(b"\x1bP1$r0;48:2::135:175:215m\x1b\\" + self.DEVICE_ATTRIBUTES)
                self.assertEqual((0, 16), (self.probes(), self.screen.colors))

    def test_no_probe_before_a_frame_of_the_run(self):
        self.start()
        self.feed(self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES)
        self.assertEqual(0, self.probes())

        self.frame()
        self.assertEqual(self.PROBE + self.RENDITION, self.written[-1])

    def test_sent_once(self):
        self.start()
        self.frame()
        self.feed(self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES)
        self.assertEqual(1, self.probes())

        self.feed(b"a\x1b[?1049;1$y\x1b[?2004;1$y")
        self.frame(text=b"cd")
        self.assertEqual(1, self.probes())
        # a Primary DA reply without a DECRQSS reply ends it
        self.feed(self.DEVICE_ATTRIBUTES)
        self.assertIs(raw_base._ColorProbe.FINISHED, self.screen._color_probe)
        self.feed(b"b" + self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES)
        self.frame(text=b"ef")
        self.assertEqual((1, 16), (self.probes(), self.screen.colors))

    def test_replies(self):
        for label, setting, colors in (
            ("TermCanvas after a frame", "0;1;4;33;48;2;135;175;215m", 2**24),
            ("kitty", "0;22;1;33;48:2:135:175:215;4m", 2**24),
            ("xterm", "0;1;4;93;48:2::135:175:215m", 2**24),
            ("xterm storing a palette entry", "0;1;4;93;48:5:110m", 256),
            ("semicolon palette entry", "0;48;5;110m", 256),
            ("a palette entry both palettes have", "0;48:5:16m", 16),
            ("another RGB value", "0;48:2::1:2:3m", 16),
            ("no background", "0;1m", 16),
            ("truncated group after the entry", "0;48:5:110;48:2:1:2m", 16),
            ("entry out of range after the entry", "0;48:5:110;48:5:999m", 16),
            ("codes with leading zeros, cut short after the entry", "0;048;5;110;048;5m", 16),
            ("a code with leading zeros", "0;048;5;110m", 256),
            ("foreground argument that looks like a background", "0;38;5;48;48;2;135;175;215m", 2**24),
        ):
            with self.subTest(label):
                self.setUp()
                self.start()
                self.frame()
                self.feed(self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES)
                self.feed(f"\x1bP1$r{setting}\x1b\\".encode() + self.DEVICE_ATTRIBUTES)
                self.assertEqual(colors, self.screen.colors)
        for label, reply in (("refused", b"\x1bP0$r\x1b\\"), ("refused with a setting", b"\x1bP0$r0;48:5:110m\x1b\\")):
            with self.subTest(label):
                self.setUp()
                self.start()
                self.frame()
                self.feed(self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES)
                self.assertEqual([], self.feed(reply + self.DEVICE_ATTRIBUTES))
                self.assertEqual(16, self.screen.colors)

    def test_a_confirmed_count_replaces_the_guesses(self):
        """Take 256 colours for an xterm without direct colour that was taken for 24-bit: it answers RGB=-1."""
        self.screen._terminal_properties = dataclasses.replace(self.screen._terminal_properties, colors=2**24)
        self.start()
        self.frame()
        self.feed(_capabilities_reply(("colors", "256"), ("RGB", "-1"), ("Tc", None)))
        self.feed(self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES)
        self.feed(b"\x1bP1$r0;1;4;93;48:5:110m\x1b\\" + self.DEVICE_ATTRIBUTES)
        self.assertEqual(256, self.screen.colors)
        # a later guess does not raise it again, and the next run sends no probe
        self.screen._raise_terminal_properties(2**24, False)
        self.assertEqual(256, self.screen.colors)
        self.start()
        self.frame(text=b"cd")
        self.feed(self.ALTERNATE_SET)
        self.assertEqual(1, self.probes())

    def test_a_reply_without_the_probe_is_dropped(self):
        self.start()
        self.frame()
        self.feed(self.DEVICE_ATTRIBUTES)
        self.assertEqual([], self.feed(b"\x1bP1$r0;48:2::135:175:215m\x1b\\"))
        self.assertEqual(16, self.screen.colors)

    def test_a_failed_frame_is_drawn_again_and_its_rendition_is_unknown(self):
        for failing in ("flush", "write"):
            with self.subTest(failing):
                self.setUp()
                self.start()
                attr = AttrSpec("default", "dark red")
                failed: list[str] = []

                def write(data: str) -> None:
                    # the frame reaches the terminal, then the write or the following flush fails, once
                    self.written.append(data)
                    if "41m" in data and not failed:
                        failed.append(data)
                        if failing == "write":
                            raise OSError(errno.EINTR, "interrupted")

                def flush() -> None:
                    if failing == "flush" and len(failed) == 1:
                        failed.append("flushed")
                        raise OSError(errno.EINTR, "interrupted")

                self.screen.write = write
                self.screen.flush = flush
                canvas = urwid.TextCanvas([b"ab"], [[(attr, 2)]], maxcol=2)
                self.screen.draw_screen((2, 1), canvas)
                self.assertTrue(failed)
                self.feed(self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES)
                self.assertEqual(0, self.probes())
                # the same canvas is drawn again, not taken as drawn
                self.written.clear()
                self.screen.draw_screen((2, 1), canvas)
                self.assertIn("41m", self.written[0])
                self.assertEqual(self.PROBE + "\x1b[0;39;41m", self.written[-1])

    def test_a_raw_run_makes_the_rendition_unknown(self):
        self.start()
        self.feed(self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES)
        raw = b"\x1b[1mab"
        canvas = urwid.TextCanvas([raw], [[(self.ATTR, len(raw))]], [[("U", len(raw))]], maxcol=2, check_width=False)
        self.screen.draw_screen((2, 1), canvas)
        self.assertEqual(0, self.probes())

        self.frame()
        self.assertEqual(self.PROBE + self.RENDITION, self.written[-1])

    def test_a_new_run_waits_for_its_own_frame(self):
        self.start()
        self.frame()
        self.screen._disable_keyboard_protocol()  # as a stop does
        self.start()
        self.feed(self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES)
        self.assertEqual(0, self.probes())

        self.frame(AttrSpec("default", "dark green"))
        self.assertEqual(self.PROBE + "\x1b[0;39;42m", self.written[-1])

    def test_the_probe_restores_the_last_frames_rendition(self):
        self.screen.set_terminal_properties(hyperlinks=True)
        self.screen._properties_set.discard("hyperlinks")
        self.start()
        linked = AttrSpec("light red,bold", "dark blue", hyperlink="https://urwid.org")
        output = self.frame(linked)
        self.assertIn(self.RENDITION + "\x1b]8;;https://urwid.org\x1b\\", output)
        # a depth change after the frame: the terminal is still in the frame's rendition
        self.feed(_capabilities_reply(("RGB", "")) + self.ALTERNATE_SET + self.DEVICE_ATTRIBUTES)
        self.assertEqual(2**24, self.screen.colors)
        self.assertEqual(self.PROBE + self.RENDITION, self.written[-1])


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestKeyboardProtocol(unittest.TestCase):
    """With extended_keys, the replies up to the Primary DA reply decide which keyboard protocol is turned on."""

    KITTY_REPLY = b"\x1b[?0u"
    DEVICE_ATTRIBUTES_REPLY = b"\x1b[?62;22c"

    def _queried_screen(self):
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = make_screen(
            read_fd,
            extended_keys=True,
        )
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None
        with mock.patch("os.isatty", return_value=True):
            s._detect_terminal_modes()
        written.clear()
        # as start() leaves it: the replies are read while the screen runs
        s._started = True
        return s, written

    def test_kitty_keyboard_protocol_is_pushed_and_decoded(self):
        s, written = self._queried_screen()

        keys, _raw = s.parse_input(None, None, [*self.KITTY_REPLY, *self.DEVICE_ATTRIBUTES_REPLY])

        self.assertEqual([], keys)
        self.assertTrue(s.modes.kitty_keyboard)
        self.assertEqual([escape.KITTY_KEYBOARD_PUSH], written)
        keys, _raw = s.parse_input(None, None, [*b"\x1b[P", *b"\x1b[13;5u"])
        self.assertEqual(["f1", "ctrl enter"], keys)

        written.clear()
        s._disable_keyboard_protocol()
        self.assertEqual([escape.KITTY_KEYBOARD_POP], written)
        keys, _raw = s.parse_input(None, None, list(b"\x1b[P"))
        self.assertEqual(["delete"], keys)

    def test_modify_other_keys_is_turned_on_and_its_reported_value_restored(self):
        for reply, restore in ((b"\x1b[>4;1m", "\x1b[>4;1m"), (b"\x1b[>4m", "\x1b[>4m")):
            with self.subTest(reply=reply):
                s, written = self._queried_screen()

                keys, _raw = s.parse_input(None, None, [*reply, *self.DEVICE_ATTRIBUTES_REPLY])

                self.assertEqual([], keys)
                self.assertFalse(s.modes.kitty_keyboard)
                self.assertTrue(s.modes.modify_other_keys)
                self.assertEqual([escape.MODIFY_OTHER_KEYS_ON], written)
                written.clear()
                s._disable_keyboard_protocol()
                self.assertEqual([restore], written)

    def test_kitty_keyboard_protocol_is_preferred_to_modify_other_keys(self):
        s, written = self._queried_screen()

        s.parse_input(None, None, [*self.KITTY_REPLY, *b"\x1b[>4;0m", *self.DEVICE_ATTRIBUTES_REPLY])

        self.assertEqual([escape.KITTY_KEYBOARD_PUSH], written)

    def test_no_reply_before_primary_da_turns_nothing_on(self):
        s, written = self._queried_screen()

        s.parse_input(None, None, list(self.DEVICE_ATTRIBUTES_REPLY))

        self.assertIs(False, s.modes.kitty_keyboard)
        self.assertIs(False, s.modes.modify_other_keys)
        self.assertEqual([], written)

    def test_replies_split_across_reads_are_collected_until_primary_da(self):
        s, written = self._queried_screen()

        keys, _raw = s.parse_input(None, None, [ord("a"), *self.KITTY_REPLY])
        self.assertEqual(["a"], keys)
        self.assertEqual([], written)
        keys, _raw = s.parse_input(None, None, [*self.DEVICE_ATTRIBUTES_REPLY, ord("b")])

        self.assertEqual(["b"], keys)
        self.assertEqual([escape.KITTY_KEYBOARD_PUSH], written)

    def test_reply_out_of_sync_with_the_queries_is_dropped(self):
        """A reply after the Primary DA reply, or with no query sent, did not answer urwid's query."""
        s, written = self._queried_screen()

        keys, _raw = s.parse_input(None, None, [*self.DEVICE_ATTRIBUTES_REPLY, *self.KITTY_REPLY, ord("a")])
        self.assertEqual(["a"], keys)
        keys, _raw = s.parse_input(None, None, [*self.DEVICE_ATTRIBUTES_REPLY, *b"\x1b[>4;1m"])

        self.assertEqual([], keys)
        self.assertIs(False, s.modes.kitty_keyboard)
        self.assertIs(False, s.modes.modify_other_keys)
        self.assertEqual([], written)

    def test_reply_read_while_stopped_turns_nothing_on(self):
        """Nothing would pop the flags pushed while the screen is stopped."""
        s, written = self._queried_screen()
        s._started = False

        s.parse_input(None, None, [*self.KITTY_REPLY, *self.DEVICE_ATTRIBUTES_REPLY])

        self.assertTrue(s.modes.kitty_keyboard)
        self.assertEqual([], written)

    @mock.patch("os.isatty", return_value=True)
    def test_queries_are_sent_again_after_a_stop_discarded_their_replies(self, mock_isatty):
        s, written = self._queried_screen()

        s._disable_keyboard_protocol()
        s._detect_terminal_modes()

        self.assertIn(escape.KITTY_KEYBOARD_QUERY + escape.MODIFY_OTHER_KEYS_QUERY, "".join(written))
        self.assertTrue(s._keyboard_query_pending)

    def test_reply_for_another_key_modifier_resource_is_ignored(self):
        s, written = self._queried_screen()

        s.parse_input(None, None, [*b"\x1b[>1;2m", *self.DEVICE_ATTRIBUTES_REPLY])

        self.assertIs(False, s.modes.modify_other_keys)
        self.assertEqual([], written)

    def test_start_turns_a_resolved_protocol_on_and_stop_restores_it_on_the_alternate_screen(self):
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        s = make_screen(
            read_fd,
            extended_keys=True,
        )
        s.modes.kitty_keyboard = True
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        for _ in range(2):
            written.clear()
            s.start()
            output = "".join(written)
            self.assertEqual(1, output.count(escape.KITTY_KEYBOARD_PUSH))
            self.assertLess(
                output.index(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.enable_seq),
                output.index(escape.KITTY_KEYBOARD_PUSH),
            )

            written.clear()
            s.stop()
            output = "".join(written)
            self.assertEqual(1, output.count(escape.KITTY_KEYBOARD_POP))
            self.assertLess(
                output.index(escape.KITTY_KEYBOARD_POP),
                output.index(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.disable_seq),
            )

    def test_resolved_protocol_stays_off_without_extended_keys(self):
        s = make_screen()
        s.modes.kitty_keyboard = True
        written: list[str] = []
        s.write = written.append
        s.flush = lambda: None

        s.start()
        s.stop()

        self.assertNotIn(escape.KITTY_KEYBOARD_PUSH, "".join(written))
