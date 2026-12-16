from __future__ import annotations

import contextlib
import errno
import gc
import os
import stat
import struct
import sys
import typing
import unittest
import weakref
from unittest import mock

import urwid
import urwid.ansi_parser
import urwid.vterm
from tests.util import external_loop
from tests.vterm.util import FakeTTY, TermTestBase

try:
    import pty
    import termios
    import tty
except ImportError:  # POSIX only, and the tests that use them are skipped elsewhere
    pty = termios = tty = None  # type: ignore[assignment]


class TermKeysTest(TermTestBase):
    def test_keyboard_flags(self) -> None:
        """Answer the kitty keyboard flags query after pushing, popping and setting the flags, on each screen."""
        # none of these sequences is the restore of the cursor that CSI u is without a private marker
        self.write(r"a\e[s\e[2;1Hb\e[>1u\e[=1u\e[<uc")
        self.expect("a\nbc")
        steps = (
            ("", 0),
            (r"\e[>1u", 1),
            (r"\e[>5u", 5),
            (r"\e[<u", 1),
            (r"\e[=4;2u", 5),
            (r"\e[=1;3u", 4),
            (r"\e[=8u", 8),
            (r"\e[=1;4u", 8),
            (r"\e[>1:2u\e[>1;2:3u", 8),
            (r"\e[<5u", 0),
            (r"\e[=3u", 3),
            (r"\e[<u", 0),
            (r"\e[>255u", 31),
            (r"\e[>u", 0),
            ("".join(rf"\e[>{flags}u" for flags in range(1, 11)) + r"\e[<7u", 3),
            (r"\e[<u", 0),
            (r"\e[>2u\e[?47h", 0),
            (r"\e[>4u", 4),
            (r"\e[?47l", 2),
            (r"\e[?47h", 4),
        )
        for written, flags in steps:
            with self.subTest(written=written):
                self.pty.from_widget.clear()
                self.write(rf"{written}\e[?u")
                self.read()
                self.assertEqual(bytes(self.pty.from_widget), f"\x1b[?{flags}u".encode())

    def test_wait_and_feed_without_output_returns(self) -> None:
        """Return after the timeout without reading when the child wrote nothing."""
        self.term.wait_and_feed(0)
        self.expect("")

    def test_synchronized_output_block_left_open_returns(self) -> None:
        """Return from feed() once the PTY is drained, even inside an unfinished synchronized-output block."""
        self.write(r"\e[?2026hpartial")
        self.expect("partial")
        self.assertTrue(self.term.term_modes.synchronized_output)

    def test_ctrl_keys_send_control_characters(self) -> None:
        r"""Send the C0 control character for ctrl with a letter or one of @[\]^_."""
        for key, sent in (
            ("ctrl b", b"\x02"),
            ("ctrl B", b"\x02"),
            ("ctrl @", b"\x00"),
            ("ctrl [", b"\x1b"),
            ("ctrl _", b"\x1f"),
        ):
            with self.subTest(key=key):
                self.pty.from_widget.clear()
                self.term.keygrab = True
                self.assertIsNone(self.term.keypress(self.termsize, key))
                self.assertEqual(bytes(self.pty.from_widget), sent)

    def test_keypress_before_first_render(self) -> None:
        """Start the child at the keypress size only for a key sent to it before the first render."""
        for key, handled, sent in (
            ("a", None, b"a"),
            ("page up", None, None),
            ("page down", None, None),
            ("up", "up", None),
            ("shift up", "shift up", None),
        ):
            with self.subTest(key=key):
                self.restart(40, 10, soft=True)
                self.assertEqual(self.term.keypress(self.termsize, key), handled)
                if sent is None:
                    self.assertIsNone(self.term.term)
                    self.assertIsNone(self.term.pid)
                else:
                    self.assertEqual((self.term.term.width, self.term.term.height), self.termsize)
                    self.assertEqual(bytes(self.pty.from_widget), sent)

    def test_ctrl_keys_without_control_character_are_not_handled(self) -> None:
        """Return a ctrl key that has no C0 control character unhandled, writing nothing to the child."""
        for key in (
            "ctrl f5",
            "ctrl up",
            "ctrl 5",
            "ctrl \N{LATIN SMALL LETTER LONG S}",
            "ctrl \N{LATIN SMALL LETTER DOTLESS I}",
        ):
            with self.subTest(key=key):
                self.term.keygrab = True
                self.assertEqual(self.term.keypress(self.termsize, key), key)
                self.assertEqual(bytes(self.pty.from_widget), b"")

    def test_backarrow_key_mode(self) -> None:
        """Send BS for Backspace while DECBKM is set, and DEL while it is reset, its default."""
        for mode, key, sent in (
            ("", "backspace", b"\x7f"),
            (r"\e[?67h", "backspace", b"\x08"),
            (r"\e[?67h", "shift backspace", b"\x08"),
            (r"\e[?67h\e[?67l", "backspace", b"\x7f"),
        ):
            with self.subTest(mode=mode, key=key):
                self.restart()
                self.write(mode)
                self.read()
                self.pty.from_widget.clear()
                self.term.keygrab = True
                self.assertIsNone(self.term.keypress(self.termsize, key))
                self.assertEqual(bytes(self.pty.from_widget), sent)

    def test_meta_keys_send_escape_prefix(self) -> None:
        """Send ESC before the key's character for a meta key, which urwid's own input parser reads back as that key."""
        for key, sent in (
            ("meta x", b"\x1bx"),
            ("meta X", b"\x1bX"),
            ("meta ctrl x", b"\x1b\x18"),
            ("meta enter", b"\x1b\r"),
            ("meta backspace", b"\x1b\x7f"),
            ("meta tab", b"\x1b\t"),
        ):
            with self.subTest(key=key):
                self.pty.from_widget.clear()
                self.term.keygrab = True
                self.assertIsNone(self.term.keypress(self.termsize, key))
                self.assertEqual(bytes(self.pty.from_widget), sent)
                self.assertEqual(urwid.display.escape.process_keyqueue(list(sent), more_available=False), ([key], []))

    def test_c1_control_keys_send_the_character(self) -> None:
        """Send the C1 control character that the input decoder names by its value, as in ``'<133>'``."""
        for key, sent in (("<128>", "\x80"), ("<133>", "\x85"), ("<159>", "\x9f"), ("meta <155>", "\x1b\x9b")):
            with self.subTest(key=key):
                self.pty.from_widget.clear()
                self.term.keygrab = True
                self.assertIsNone(self.term.keypress(self.termsize, key))
                self.assertEqual(bytes(self.pty.from_widget), sent.encode(self.term.encoding))

    def test_keyboard_protocol_keys_are_sent_as_a_legacy_terminal_sends_them(self) -> None:
        """Send a key only the keyboard protocols report apart as the legacy key it collapses to."""
        for key, sent in (
            ("ctrl enter", b"\r"),
            ("shift enter", b"\r"),
            ("shift ctrl enter", b"\r"),
            ("meta ctrl enter", b"\x1b\r"),
            ("ctrl tab", b"\t"),
            ("shift ctrl tab", b"\x1b\t"),
            ("shift backspace", b"\x7f"),
            ("ctrl backspace", b"\x08"),
            ("ctrl esc", b"\x1b"),
            ("ctrl  ", b"\x00"),
            ("ctrl /", b"\x1f"),
            ("ctrl ?", b"\x7f"),
            ("ctrl ~", b"\x1e"),
            ("shift ctrl /", b"\x1f"),
        ):
            with self.subTest(key=key):
                self.pty.from_widget.clear()
                self.term.keygrab = True
                self.assertIsNone(self.term.keypress(self.termsize, key))
                self.assertEqual(bytes(self.pty.from_widget), sent)

    def test_meta_enter_in_lf_nl_mode(self) -> None:
        """Send ESC CR LF for meta enter while LF/NL mode is set, as for enter."""
        self.write(r"\e[20h")
        self.drain()
        self.assertTrue(self.term.term_modes.lfnl)
        self.term.keygrab = True
        self.assertIsNone(self.term.keypress(self.termsize, "meta enter"))
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b\r\n")

    def test_meta_keys_without_single_character_are_not_handled(self) -> None:
        """Return a meta key sent as an escape sequence, or without a control character, unhandled."""
        for key in ("meta up", "meta f5", "meta ctrl up", "meta ctrl 5", "meta shift tab"):
            with self.subTest(key=key):
                self.term.keygrab = True
                self.assertEqual(self.term.keypress(self.termsize, key), key)
                self.assertEqual(bytes(self.pty.from_widget), b"")

    def test_shift_tab_sends_linux_back_tab(self) -> None:
        """Send shift tab as ESC TAB, the back-tab key of the linux terminal type the child is given."""
        self.term.keygrab = True
        self.assertIsNone(self.term.keypress(self.termsize, "shift tab"))
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b\t")

    def test_key_names_without_byte_form_are_not_handled(self) -> None:
        """Return a key name the linux terminal type has no byte form for unhandled instead of writing it as text."""
        for key in (
            "shift up",
            "shift f1",
            "shift meta ctrl f12",
            "meta shift up",
            "f21",
            "focus in",
            "<255>",
            "<160>",
            "<0133>",
            "super enter",
            "super a",
            "super \u0436",
            "hyper \u00e9",
        ):
            with self.subTest(key=key):
                self.term.keygrab = True
                self.assertEqual(self.term.keypress(self.termsize, key), key)
                self.assertEqual(bytes(self.pty.from_widget), b"")

    def test_unhandled_key_keeps_the_key_grab_state(self) -> None:
        """A key the child has no byte form for neither starts nor ends a key grab."""
        for grabbed in (False, True):
            for key in ("focus in", "ctrl up", "meta up"):
                with self.subTest(grabbed=grabbed, key=key):
                    self.term.keygrab = grabbed
                    self.assertEqual(self.term.keypress(self.termsize, key), key)
                    self.assertEqual(self.term.keygrab, grabbed)

    def test_grab_keys(self) -> None:
        """Give every key to the child from the start with grab_keys, until the escape key when there is one."""
        cases = (
            # (grab_keys, escape_sequence, [(key, returned to the parent, bytes the child got)])
            (False, None, [("up", "up", b""), ("page up", None, b""), ("ctrl a", None, b"")]),
            (True, None, [("up", None, b"\x1b[A"), ("page up", None, b"\x1b[5~"), ("ctrl a", None, b"\x01")]),
            (
                True,
                "ctrl b",
                [("up", None, b"\x1b[A"), ("ctrl b", None, b""), ("up", "up", b""), ("page up", None, b"")],
            ),
        )
        for grab_keys, escape_sequence, keys in cases:
            with self.subTest(grab_keys=grab_keys, escape_sequence=escape_sequence):
                self.restart(grab_keys=grab_keys, escape_sequence=escape_sequence)
                for key, returned, sent in keys:
                    self.pty.from_widget.clear()
                    self.assertEqual(self.term.keypress(self.termsize, key), returned, key)
                    self.assertEqual(bytes(self.pty.from_widget), sent, key)

    def test_unhandled_key_keeps_the_scrollback_view(self) -> None:
        """A key the child has no byte form for leaves the view where it was scrolled to."""
        self.resize(10, 3)
        self.write("1\n2\n3\n4\n5")
        self.drain()
        self.term.term.scroll_buffer(up=True, lines=2)
        self.term.keygrab = True
        self.assertEqual(self.term.keypress(self.termsize, "shift up"), "shift up")
        self.assertEqual(self.term.term.scrolling_up, 2)

    def test_output_while_scrolled_back(self) -> None:
        """Return the view to the bottom on output, or keep it on the lines being read with scroll_on_output off."""
        for scroll_on_output, view in ((True, "6\n7\n8"), (False, "1\n2\n3")):
            with self.subTest(scroll_on_output=scroll_on_output):
                self.restart(10, 3, scroll_on_output=scroll_on_output)
                self.write("1\n2\n3\n4\n5")
                self.drain()
                self.term.term.scroll_buffer(up=True, lines=2)
                self.write("\n6\n7\n8")
                self.expect(view)

    def test_scroll_on_output_set_later(self) -> None:
        """Follow scroll_on_output when it is set after the terminal is made, before or after its first render."""
        for before_render in (True, False):
            with self.subTest(before_render=before_render):
                self.restart(10, 3, soft=before_render)
                self.term.scroll_on_output = False
                if before_render:
                    self.resize(10, 3)
                self.assertFalse(self.term.scroll_on_output)
                self.write("1\n2\n3\n4\n5")
                self.drain()
                self.term.term.scroll_buffer(up=True, lines=2)
                self.write("\n6\n7\n8")
                self.expect("1\n2\n3")
                self.term.scroll_on_output = True
                self.write("\n9")
                self.expect("7\n8\n9")

    def test_xterm_keys(self) -> None:
        """Send the cursor, editing and function keys as xterm does under the xterm-256color terminal type.

        urwid's own input parser reads each one back as the same key, except F13 to F24, which it reads as F1 to F12
        with shift, and shift ctrl tab, which it reads as shift tab.
        """
        for mode, key, sent in (
            ("", "up", b"\x1b[A"),
            ("\\e[?1h", "up", b"\x1bOA"),
            ("", "home", b"\x1b[H"),
            ("", "end", b"\x1b[F"),
            ("\\e[?1h", "end", b"\x1bOF"),
            ("", "f1", b"\x1bOP"),
            ("", "f4", b"\x1bOS"),
            ("", "f5", b"\x1b[15~"),
            ("", "f12", b"\x1b[24~"),
            ("", "insert", b"\x1b[2~"),
            ("", "page down", b"\x1b[6~"),
            ("", "shift tab", b"\x1b[Z"),
            ("", "shift ctrl tab", b"\x1b[Z"),
            ("", "shift up", b"\x1b[1;2A"),
            ("\\e[?1h", "shift up", b"\x1b[1;2A"),
            ("", "meta left", b"\x1b[1;3D"),
            ("", "ctrl home", b"\x1b[1;5H"),
            ("", "shift meta ctrl f1", b"\x1b[1;8P"),
            ("", "ctrl f5", b"\x1b[15;5~"),
            ("", "meta delete", b"\x1b[3;3~"),
            ("", "f13", b"\x1b[1;2P"),
            ("", "ctrl f20", b"\x1b[19;6~"),
            ("", "f3", b"\x1bOR"),
            ("", "ctrl f3", b"\x1b[1;5R"),
            # the other keys are sent as under the linux terminal type
            ("", "backspace", b"\x7f"),
            ("", "meta x", b"\x1bx"),
            ("", "ctrl b", b"\x02"),
        ):
            with self.subTest(mode=mode, key=key):
                self.restart(term="xterm-256color")
                self.write(mode)
                self.read()
                self.pty.from_widget.clear()
                self.term.keygrab = True
                self.assertIsNone(self.term.keypress(self.termsize, key))
                self.assertEqual(bytes(self.pty.from_widget), sent)
                if key not in {"f13", "ctrl f20", "shift ctrl tab"}:
                    self.assertEqual(
                        urwid.display.escape.process_keyqueue(list(sent), more_available=False), ([key], [])
                    )

    def test_xterm_keys_without_byte_form_are_not_handled(self) -> None:
        """Return a key xterm has no byte form for unhandled under the xterm-256color terminal type."""
        self.restart(term="xterm-256color")
        for key in ("super up", "shift f13", "focus in"):
            with self.subTest(key=key):
                self.term.keygrab = True
                self.assertEqual(self.term.keypress(self.termsize, key), key)
                self.assertEqual(bytes(self.pty.from_widget), b"")

    def test_terminal_type(self) -> None:
        """Give the child the terminal type as TERM, and refuse a terminal type the widget does not emulate.

        G1 starts as DEC Special Graphics on the Linux console, and as ASCII in xterm, also after RIS and DECSTR.
        """
        for term, g1 in (("linux", b"0"), ("xterm-256color", b"B")):
            with self.subTest(term=term):
                self.restart(term=term)
                self.assertEqual(self.term.env["TERM"], term)
                for reset in ("", "\\e)A\\ec", "\\e)A\\e[!p"):
                    self.write(reset)
                    self.read()
                    self.assertEqual(self.term.term.charset.designations[0][1:2], g1)
        with self.assertRaises(ValueError):
            urwid.Terminal(["/bin/false"], term="vt100")  # type: ignore[arg-type]

    def test_xterm_control_functions(self) -> None:
        """Read the control functions the Linux console and xterm differ in as xterm under xterm-256color."""
        for label, output, screen in (
            ("SO selects G1 only", "\\e)Ba\x0e\tb", "a       b"),
            ("SGR 11 is ignored", "\\e[11ma\x01\tb", "a       b"),
            ("CSI 3 h is ignored", "\\e[3ha\tb", "a       b"),
            ("the palette set is an OSC string up to BEL", "a\\e]P1ff0000b\x07c", "ac"),
            ("the palette reset is an OSC string up to ST", "a\\e]Rb\\e\\c", "ac"),
        ):
            with self.subTest(label):
                self.restart(term="xterm-256color")
                self.write(output)
                self.expect(screen)
                self.assertEqual(self.term.term._palette, {})

    def test_xterm_reports_display_control_mode_as_reset(self) -> None:
        """Report display control mode (3) to DECRQM as reset under xterm-256color also after CSI 3 h, as in xterm."""
        self.restart(term="xterm-256color")
        self.write("\\e[3h\\e[3$p")
        self.read()
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[3;2$y")

    def test_function_keys_above_f12_send_linux_sequences(self) -> None:
        """Send F13-F20 as the linux terminal type defines them, which urwid's own input parser reads back."""
        for sent in (
            b"\x1b[25~",
            b"\x1b[26~",
            b"\x1b[28~",
            b"\x1b[29~",
            b"\x1b[31~",
            b"\x1b[32~",
            b"\x1b[33~",
            b"\x1b[34~",
        ):
            with self.subTest(sent=sent):
                self.pty.from_widget.clear()
                keys, rest = urwid.display.escape.process_keyqueue(list(sent), more_available=False)
                self.assertEqual(rest, [])
                self.term.keygrab = True
                self.assertIsNone(self.term.keypress(self.termsize, keys[0]))
                self.assertEqual(bytes(self.pty.from_widget), sent)

    def test_keys_in_the_kitty_keyboard_protocol(self) -> None:
        """Send keys as the kitty keyboard protocol reports them under the flags the child set.

        urwid's own input parser reads each report back as the same key.
        """
        for flags, key, sent in (
            # disambiguate escape codes
            (1, "a", b"a"),
            (1, "A", b"A"),
            (1, "ctrl b", b"\x1b[98;5u"),
            (1, "ctrl A", b"\x1b[97;6u"),
            (1, "ctrl c", b"\x1b[99;5u"),
            (1, "meta a", b"\x1b[97;3u"),
            (1, "meta ctrl super hyper x", b"\x1b[120;31u"),
            (1, "ctrl  ", b"\x1b[32;5u"),
            (1, "shift 1", b"\x1b[49;2u"),
            (1, "ctrl 5", b"\x1b[53;5u"),
            (1, "ctrl \u0436", b"\x1b[1078;5u"),
            (1, "ctrl \u0416", b"\x1b[1078;6u"),
            (1, "esc", b"\x1b[27u"),
            (1, "enter", b"\r"),
            (1, "tab", b"\t"),
            (1, "backspace", b"\x7f"),
            (1, "shift enter", b"\x1b[13;2u"),
            (1, "shift tab", b"\x1b[9;2u"),
            (1, "ctrl backspace", b"\x1b[127;5u"),
            (1, "up", b"\x1b[A"),
            (1, "ctrl up", b"\x1b[1;5A"),
            (1, "f1", b"\x1b[P"),
            (1, "shift f4", b"\x1b[1;2S"),
            (1, "f3", b"\x1b[13~"),
            (1, "shift f3", b"\x1b[13;2~"),
            (1, "page up", b"\x1b[5~"),
            (1, "f12", b"\x1b[24~"),
            (1, "f13", b"\x1b[57376u"),
            (1, "media play", b"\x1b[57428u"),
            (1, "left shift", None),
            (1, "caps lock", None),
            (1, "focus in", None),
            (1, "<130>", None),
            # event types are accepted, and only presses are reported
            (3, "ctrl b", b"\x1b[98;5u"),
            # report alternate keys
            (5, "ctrl A", b"\x1b[97:65;6u"),
            (5, "meta A", b"\x1b[97:65;4u"),
            (5, "ctrl b", b"\x1b[98;5u"),
            (5, "A", b"A"),
            # report all keys as escape codes
            (8, "a", b"\x1b[97u"),
            (8, "A", b"\x1b[97;2u"),
            (8, "1", b"\x1b[49u"),
            (8, "enter", b"\x1b[13u"),
            (8, "left shift", b"\x1b[57441u"),
            (8, "shift caps lock", b"\x1b[57358;2u"),
            # and associated text
            (28, "a", b"\x1b[97;;97u"),
            (28, "A", b"\x1b[97:65;2;65u"),
            (28, "ctrl b", b"\x1b[98;5u"),
            # event types or alternate keys alone change no key press
            (2, "ctrl b", b"\x02"),
            (4, "f1", b"\x1b[[A"),
            (20, "meta a", b"\x1ba"),
        ):
            with self.subTest(flags=flags, key=key):
                self.restart()
                self.write(rf"\e[={flags}u")
                self.read()
                self.term.keygrab = True
                self.assertEqual(self.term.keypress(self.termsize, key), None if sent else key)
                self.assertEqual(bytes(self.pty.from_widget), sent or b"")
                if sent is not None:
                    keys, rest = urwid.display.escape.process_keyqueue(
                        list(sent), more_available=False, keyboard_protocol="kitty"
                    )
                    self.assertEqual((keys, rest), ([key], []))

    def test_modify_other_keys_level(self) -> None:
        """Answer the modifyOtherKeys query after each change of the level, as xterm 407 does."""
        # neither sequence is an SGR
        self.write(r"a\e[?4mb\e[>4;2mc")
        self.expect("abc")
        self.assertIsNone(self.term.term.attrspec)
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[>4;0m")
        steps = (
            ("", 2),
            (r"\e[>4;1m", 1),
            (r"\e[>4m", 0),
            (r"\e[>4;2m\e[>4;m", 0),
            # no resource leaves the level as it is
            (r"\e[>4;2m\e[>m", 2),
            # any value is kept, and a level from 2 on sends the keys as level 2
            (r"\e[>4;9m", 9),
            (r"\e[>1;2m", 9),
            (r"\e[>4;2m\e[!p", 0),
            (r"\e[>4;2m\ec", 0),
            (r"\e[>4;2m\e[?1049h", 2),
        )
        for written, level in steps:
            with self.subTest(written=written):
                self.pty.from_widget.clear()
                self.write(rf"{written}\e[?4m")
                self.read()
                self.assertEqual(bytes(self.pty.from_widget), f"\x1b[>4;{level}m".encode())
        # only the modifyOtherKeys resource is answered
        self.pty.from_widget.clear()
        self.write(r"\e[?4;1m\e[?1m")
        self.read()
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[>4;2m")

    def test_keys_with_modify_other_keys(self) -> None:
        """Send modified keys as xterm 407 sends them at each modifyOtherKeys level.

        urwid's own input parser reads each report back as the same key.
        A key whose legacy form urwid has keeps it at level 1, Ctrl+Meta+Space too, which xterm reports.
        """
        for level, key, sent in (
            # level 1: only a key whose legacy form is missing or loses the modifier
            (1, "shift enter", b"\x1b[27;2;13~"),
            (1, "ctrl enter", b"\x1b[27;5;13~"),
            (1, "shift ctrl enter", b"\x1b[27;6;13~"),
            (1, "ctrl tab", b"\x1b[27;5;9~"),
            (1, "ctrl 1", b"\x1b[27;5;49~"),
            (1, "ctrl ,", b"\x1b[27;5;44~"),
            (1, "meta ctrl  ", b"\x1b\x00"),
            (1, "enter", b"\r"),
            (1, "A", b"A"),
            (1, "ctrl b", b"\x02"),
            (1, "ctrl B", b"\x02"),
            (1, "meta a", b"\x1ba"),
            (1, "ctrl /", b"\x1f"),
            (1, "ctrl backspace", b"\x08"),
            # level 2: every modified key
            (2, "a", b"a"),
            (2, "enter", b"\r"),
            (2, "A", b"\x1b[27;2;65~"),
            (2, "ctrl b", b"\x1b[27;5;98~"),
            (2, "ctrl B", b"\x1b[27;6;66~"),
            (2, "meta a", b"\x1b[27;3;97~"),
            (2, "meta A", b"\x1b[27;4;65~"),
            (2, "ctrl /", b"\x1b[27;5;47~"),
            (2, "ctrl  ", b"\x1b[27;5;32~"),
            (2, "shift esc", b"\x1b[27;2;27~"),
            (2, "meta backspace", b"\x1b[27;3;127~"),
            (2, "shift ctrl backspace", b"\x1b[27;6;8~"),
            (9, "ctrl b", b"\x1b[27;5;98~"),
            # keys that keep their legacy form at every level
            (2, "ctrl backspace", b"\x08"),
            (2, "up", b"\x1b[A"),
        ):
            with self.subTest(level=level, key=key):
                self.restart()
                self.write(rf"\e[>4;{level}m")
                self.read()
                self.term.keygrab = True
                self.assertIsNone(self.term.keypress(self.termsize, key))
                self.assertEqual(bytes(self.pty.from_widget), sent)
                if sent.startswith(b"\x1b[27;"):
                    keys, rest = urwid.display.escape.process_keyqueue(list(sent), more_available=False)
                    self.assertEqual((keys, rest), ([key], []))

    def test_kitty_keyboard_flags_take_precedence_over_modify_other_keys(self) -> None:
        """Send keys in the kitty keyboard protocol while its flags change key reports, whatever modifyOtherKeys is."""
        self.write(r"\e[>4;2m\e[=1u")
        self.read()
        self.term.keygrab = True
        self.term.keypress(self.termsize, "ctrl b")
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[98;5u")

    def test_kitty_keyboard_protocol_keeps_cursor_key_and_lf_nl_modes_apart(self) -> None:
        """Send the cursor keys in their CSI form also in cursor key mode, and enter as CR LF in LF/NL mode."""
        self.write(r"\e[?1h\e[20h\e[=1u")
        self.read()
        self.term.keygrab = True
        for key in ("up", "enter"):
            self.term.keypress(self.termsize, key)
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[A\r\n")

    def test_pasted_text_is_sent_as_text_under_the_kitty_keyboard_protocol(self) -> None:
        """Send the keys between "begin paste" and "end paste" as typed, also when all keys are escape codes."""
        self.write(r"\e[?2004h\e[=8u")
        self.read()
        self.term.keygrab = True
        for key in ("begin paste", "a", "enter", "end paste", "a"):
            self.term.keypress(self.termsize, key)
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[200~a\r\x1b[201~\x1b[97u")


class TermWin32InputTest(TermTestBase):
    """win32-input-mode (9001), which a Windows pseudoconsole sets under the ``"conpty"`` terminal type."""

    def start_conpty(self, modes: str = "") -> None:
        """Restart under the conpty terminal type with win32-input-mode and *modes* set, and grab the keys."""
        self.restart(term="conpty")
        self.write(rf"\e[?9001h{modes}")
        self.read()
        self.pty.from_widget.clear()
        self.term.keygrab = True

    def test_mode_is_recognised_under_conpty_only(self) -> None:
        """Set the mode and report it to DECRQM under conpty; under the other types it is not recognised."""
        for term, after_set, after_reset in (
            ("conpty", b"\x1b[?9001;1$y", b"\x1b[?9001;2$y"),
            ("linux", b"\x1b[?9001;0$y", b"\x1b[?9001;0$y"),
            ("xterm-256color", b"\x1b[?9001;0$y", b"\x1b[?9001;0$y"),
        ):
            with self.subTest(term=term):
                self.restart(term=term)
                self.write(r"\e[?9001h\e[?9001$p")
                self.read()
                self.assertEqual(bytes(self.pty.from_widget), after_set)
                self.assertEqual(self.term.term_modes.win32_input, term == "conpty")
                self.pty.from_widget.clear()
                self.write(r"\e[?9001l\e[?9001$p")
                self.read()
                self.assertEqual(bytes(self.pty.from_widget), after_reset)
                self.assertFalse(self.term.term_modes.win32_input)

    def test_reset_ends_the_mode_and_soft_reset_keeps_it(self) -> None:
        """End the mode on RIS, which resets every input mode, and keep it on DECSTR."""
        for reset, kept in ((r"\ec", False), (r"\e[!p", True)):
            with self.subTest(reset=reset):
                self.start_conpty(reset)
                self.assertEqual(self.term.term_modes.win32_input, kept)

    def test_every_named_key_is_sent_as_a_press_and_a_release(self) -> None:
        """Send each key of the table as a key press record and a key release record with the table's fields."""
        for name, row in urwid.vterm._win32_keys._NAMED_KEYS.items():
            with self.subTest(key=name):
                self.start_conpty()
                self.assertIsNone(self.term.keypress(self.termsize, name))
                fields = f"{row.virtual_key};{row.scan_code};{row.char}"
                released = row.state & urwid.vterm._win32_keys.ControlKeyState.ENHANCED_KEY
                self.assertEqual(
                    bytes(self.pty.from_widget),
                    f"\x1b[{fields};1;{row.state:d}_\x1b[{fields};0;{released:d}_".encode(),
                )

    def test_keys_with_modifiers(self) -> None:
        """Send named keys with modifiers, and the letter and digit combinations no legacy key carries, as records.

        Text, and ctrl or meta with a letter, are sent as legacy keys; a key with super or with a letter outside ASCII
        is not handled, as without the mode.
        """
        for key, sent in (
            ("shift enter", b"\x1b[13;28;13;1;16_\x1b[13;28;13;0;16_"),
            ("ctrl enter", b"\x1b[13;28;10;1;8_\x1b[13;28;10;0;8_"),
            ("ctrl backspace", b"\x1b[8;14;127;1;8_\x1b[8;14;127;0;8_"),
            ("shift ctrl tab", b"\x1b[9;15;0;1;24_\x1b[9;15;0;0;24_"),
            ("meta up", b"\x1b[38;72;0;1;258_\x1b[38;72;0;0;258_"),
            ("shift meta ctrl f3", b"\x1b[114;61;0;1;26_\x1b[114;61;0;0;26_"),
            ("shift caps lock", b"\x1b[20;58;0;1;16_\x1b[20;58;0;0;16_"),
            ("shift ctrl enter", b"\x1b[13;28;0;1;24_\x1b[13;28;0;0;24_"),
            # the right key gives its modifier with its own bit, which its release clears
            ("ctrl right ctrl", b"\x1b[17;29;0;1;260_\x1b[17;29;0;0;256_"),
            ("meta right alt", b"\x1b[18;56;0;1;257_\x1b[18;56;0;0;256_"),
            ("ctrl left ctrl", b"\x1b[17;29;0;1;8_\x1b[17;29;0;0;0_"),
            ("ctrl 1", b"\x1b[49;2;0;1;8_\x1b[49;2;0;0;8_"),
            ("shift ctrl a", b"\x1b[65;30;1;1;24_\x1b[65;30;1;0;24_"),
            ("shift ctrl 6", b"\x1b[54;7;30;1;24_\x1b[54;7;30;0;24_"),
            ("meta ctrl 0", b"\x1b[48;11;0;1;10_\x1b[48;11;0;0;10_"),
            ("shift z", b"\x1b[90;44;90;1;16_\x1b[90;44;90;0;16_"),
            ("shift  ", b"\x1b[32;57;32;1;16_\x1b[32;57;32;0;16_"),
            ("a", b"a"),
            ("1", b"1"),
            ("ж", "ж".encode()),
            ("ctrl b", b"\x02"),
            ("meta x", b"\x1bx"),
            ("meta ctrl b", b"\x1b\x02"),
            ("ctrl  ", b"\x00"),
            ("<133>", "\x85".encode()),
            ("super up", None),
            ("ctrl ж", None),
            # KELVIN SIGN, whose lower case is the ASCII letter k
            ("ctrl \u212a", None),
        ):
            with self.subTest(key=key):
                self.start_conpty()
                self.assertEqual(self.term.keypress(self.termsize, key), None if sent else key)
                self.assertEqual(bytes(self.pty.from_widget), sent or b"")

    def test_paste_mouse_and_focus_are_sent_as_without_the_mode(self) -> None:
        """Send pasted text and its markers, mouse reports and focus reports as without the mode."""
        self.start_conpty(r"\e[?2004h\e[?1004h\e[?1000h\e[?1006h")
        for key in ("begin paste", "a", "enter", "end paste", "focus in"):
            self.term.keypress(self.termsize, key)
        self.assertTrue(self.term.mouse_event(self.termsize, "mouse press", 1, 0, 0, focus=True))
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[200~a\r\x1b[201~\x1b[I\x1b[<0;1;1M")

    def test_kitty_keyboard_flags_take_precedence(self) -> None:
        """Send keys in the kitty keyboard protocol while its flags change key reports, as Windows Terminal does."""
        self.start_conpty(r"\e[=1u")
        self.term.keypress(self.termsize, "ctrl up")
        self.assertEqual(bytes(self.pty.from_widget), b"\x1b[1;5A")


class TermMouseTest(TermTestBase):
    def test_mouse_events_reported_as_xterm_does(self) -> None:
        """Report mouse events to a child that tracks the mouse, in its tracking mode and encoding."""
        for modes, events, sent in (
            ("1000", [("mouse press", 1, 4, 2), ("mouse release", 0, 4, 2)], b"\x1b[M %#\x1b[M#%#"),
            (
                "1000",
                [
                    ("mouse press", 1, 0, 0),
                    ("mouse press", 3, 0, 0),
                    ("mouse release", 0, 0, 0),
                    ("mouse release", 0, 0, 0),
                ],
                b'\x1b[M !!\x1b[M"!!\x1b[M#!!\x1b[M#!!',
            ),
            ("1000", [("mouse press", 1, 0, 0), ("shift mouse release", 0, 0, 0)], b"\x1b[M !!\x1b[M'!!"),
            ("1000", [("shift ctrl mouse press", 3, 0, 0)], b"\x1b[M6!!"),
            ("1002", [("mouse drag", 0, 0, 0)], b""),
            (
                "1002",
                [("mouse press", 1, 0, 0), ("mouse press", 4, 0, 0), ("mouse drag", 0, 1, 0)],
                b'\x1b[M !!\x1b[M`!!\x1b[M@"!',
            ),
            (
                "1000;1006",
                [("mouse press", 1, 0, 0), ("mouse release", 0, 0, 0), ("mouse release", 0, 0, 0)],
                b"\x1b[<0;1;1M\x1b[<0;1;1m",
            ),
            ("1000;1006", [("mouse press", 9, 0, 0), ("mouse release", 9, 0, 0)], b"\x1b[<129;1;1M\x1b[<129;1;1m"),
            ("1000", [("meta mouse press", 8, 0, 0)], b"\x1b[M\xa8!!"),
            ("1000", [("mouse press", 5, 0, 0), ("mouse release", 5, 0, 0)], b"\x1b[Ma!!"),
            ("1000", [("mouse press", 1, 0, 0), ("mouse drag", 1, 1, 0)], b"\x1b[M !!"),
            ("1002", [("mouse press", 1, 0, 0), ("mouse drag", 1, 1, 0)], b'\x1b[M !!\x1b[M@"!'),
            ("1003", [("mouse press", 2, 0, 0), ("mouse drag", 0, 1, 0)], b'\x1b[M!!!\x1b[MA"!'),
            ("1000", [("mouse press", 1, 222, 300)], b"\x1b[M \xff\x00"),
            ("1000;1005", [("mouse press", 1, 94, 300)], b"\x1b[M \x7f\xc5\x8d"),
            ("1000;1005", [("mouse press", 1, 3000, 0)], b"\x1b[M \x00!"),
            ("1000;1006", [("mouse press", 2, 4, 2), ("mouse release", 2, 4, 2)], b"\x1b[<1;5;3M\x1b[<1;5;3m"),
            ("1000;1006", [("mouse press", 3, 4, 2), ("mouse release", 0, 4, 2)], b"\x1b[<2;5;3M\x1b[<2;5;3m"),
            ("1000;1006", [("mouse release", 0, 0, 0)], b""),
            ("1000;1006", [("mouse press", 4, 300, 0)], b"\x1b[<64;301;1M"),
            ("1002;1006", [("ctrl mouse drag", 1, 0, 0)], b"\x1b[<48;1;1M"),
            ("1000;1005;1006", [("mouse press", 1, 0, 0)], b"\x1b[<0;1;1M"),
            ("9", [("shift ctrl mouse press", 1, 4, 2)], b"\x1b[M %#"),
            (
                "9",
                [
                    ("mouse press", 3, 0, 0),
                    ("mouse drag", 3, 1, 0),
                    ("mouse release", 0, 1, 0),
                    ("mouse press", 4, 0, 0),
                ],
                b'\x1b[M"!!',
            ),
            ("9;1006", [("meta mouse press", 2, 4, 2), ("mouse release", 2, 4, 2)], b"\x1b[<1;5;3M"),
        ):
            with self.subTest(modes=modes, events=events):
                self.restart()
                self.write(f"\\e[?{modes}h")
                self.drain()
                self.assertEqual(self.mouse(*events), ([True] * len(events), sent))

    def test_alternate_scroll_sends_the_wheel_as_cursor_keys(self) -> None:
        """Send a wheel press as five cursor keys on the alternate screen in mode 1007, as xterm does.

        Only a wheel press without modifiers is sent, only while the child does not track the mouse.
        The keys the pty cannot take, as the child reads no input, are dropped rather than waited for.
        """
        up, down = ("mouse press", 4, 0, 0), ("mouse press", 5, 0, 0)
        for label, modes, events, results, sent in (
            ("wheel up and down", "1049;1007", [up, down], [True, True], b"\x1b[A" * 5 + b"\x1b[B" * 5),
            ("the child reads no input", "1049;1007", [up], [True], None),
            ("application cursor keys", "1049;1007;1", [up], [True], b"\x1bOA" * 5),
            ("on the main screen", "1007", [up], [False], b""),
            ("without the mode", "1049", [up], [False], b""),
            ("with a modifier", "1049;1007", [("shift mouse press", 4, 0, 0)], [False], b""),
            ("not a wheel button", "1049;1007", [("mouse press", 1, 0, 0)], [False], b""),
            ("while the child tracks the mouse", "1049;1007;1000;1006", [up], [True], b"\x1b[<64;1;1M"),
        ):
            with self.subTest(label):
                self.restart()
                self.write(f"\\e[?{modes}h")
                self.drain()
                self.pty.child_reads = sent is not None
                self.assertEqual(self.mouse(*events), (results, sent or b""))

    def test_mouse_reports_read_back_as_the_same_event(self) -> None:
        """Encode a mouse event so that urwid's own input parser reads the event back."""
        for modes in ("1002", "1002;1006"):
            for event in (
                ("mouse press", 1, 4, 2),
                ("shift meta ctrl mouse press", 3, 0, 0),
                ("mouse press", 7, 0, 0),
                ("mouse press", 11, 0, 0),
                ("mouse drag", 2, 9, 9),
            ):
                with self.subTest(modes=modes, event=event):
                    self.restart()
                    self.write(f"\\e[?{modes}h")
                    self.drain()
                    _, sent = self.mouse(event)
                    keys, rest = urwid.display.escape.process_keyqueue(list(sent), more_available=False)
                    self.assertEqual((keys, rest), ([event], []))

    def test_mouse_events_not_handled(self) -> None:
        """Leave a mouse event to the parent when the child does not track the mouse or cannot receive it."""
        self.assertEqual(self.mouse(("mouse press", 1, 0, 0)), ([False], b""))

        self.write("\\e[?1000h")
        self.drain()
        for event in ("double mouse click", "mouse click"):
            with self.subTest(event=event):
                self.assertEqual(self.mouse((event, 1, 0, 0)), ([False], b""))

        # highlight tracking is not implemented, so its press would wait for a CSI T answer that never comes
        self.write("\\e[?1001h")
        self.drain()
        self.assertEqual(self.mouse(("mouse press", 1, 0, 0)), ([False], b""))
        self.write("\\e[?1000h")
        self.drain()

        self.resize(10, 3)
        self.write("1\n2\n3\n4\n5")
        self.drain()
        self.term.term.scroll_buffer(up=True, lines=1)
        self.assertEqual(self.mouse(("mouse press", 1, 0, 0)), ([False], b""))

        self.term.term.scroll_buffer(reset=True)
        self.term.terminate()
        self.assertEqual(self.mouse(("mouse press", 1, 0, 0)), ([False], b""))

    def test_mouse_modes_set_and_reset(self) -> None:
        """Track the mouse modes as xterm does: one tracking mode and one encoding at a time."""
        mode = urwid.display.escape.PrivateMode
        for sequence, tracking, encoding in (
            ("\\e[?1000h\\e[?1003h", mode.MOUSE_ANY_EVENT_TRACKING, None),
            ("\\e[?1003h\\e[?1000l", None, None),
            ("\\e[?1006h\\e[?1005h", None, mode.MOUSE_UTF8_MODE),
            ("\\e[?1006h\\e[?1005l", None, mode.MOUSE_SGR_MODE),
            ("\\e[?1006h\\e[?1006l", None, None),
            ("\\e[?1002;1006h\\ec", None, None),
            ("\\e[?1000h\\e[?1001h", mode.MOUSE_HIGHLIGHT_TRACKING, None),
            ("\\e[?1003h\\e[?1001l", None, None),
            ("\\e[?1006h\\e[?1015h", None, mode.MOUSE_SGR_MODE),
            ("\\e[?1015h", None, None),
            ("\\e[?9h", mode.MOUSE_X10, None),
            ("\\e[?9h\\e[?9l", None, None),
            ("\\e[?1000h\\e[?9h", mode.MOUSE_REPORTING, None),
            ("\\e[?1003h\\e[?9h\\e[?9l", mode.MOUSE_ANY_EVENT_TRACKING, None),
            ("\\e[?9h\\e[?1002h", mode.MOUSE_BUTTON_TRACKING, None),
            ("\\e[?9h\\e[?1000l", None, None),
            ("\\e[?1002;1006h\\e[?12;1036;1039h", mode.MOUSE_BUTTON_TRACKING, mode.MOUSE_SGR_MODE),
        ):
            with self.subTest(sequence=sequence):
                self.restart()
                self.write(sequence)
                self.drain()
                modes = self.term.term_modes
                self.assertEqual((modes.mouse_tracking, modes.mouse_encoding), (tracking, encoding))

    def test_focus_restores_tty_signal_keys(self) -> None:
        """Restore the tty signal keys seen before the first focused render, on unfocus and on terminate."""
        original = self.tty.signal_keys
        self.read(focus=True)
        self.read(focus=True)
        self.assertEqual(self.tty.signal_keys, (0, 0, 0, 0, 0))
        self.read(focus=False)
        self.assertEqual(self.tty.signal_keys, original)
        self.read(focus=True)
        self.term.terminate()
        self.assertEqual(self.tty.signal_keys, original)

    def test_tty_signal_keys_are_shared_by_the_terminals(self) -> None:
        """Take the signal keys once for all focused Terminals, and give them back when the last one has none."""
        original = self.tty.signal_keys
        transport = mock.create_autospec(urwid.TerminalTransport, instance=True)
        other = urwid.Terminal(transport=transport, main_loop=self.event_loop)
        self.addCleanup(other.terminate)
        for label, leave in (
            ("focus moved on", lambda: other.change_focus(False)),
            ("terminated while the other has the focus", other.terminate),
        ):
            with self.subTest(label):
                other.change_focus(True)
                # the newly focused one renders before the one losing the focus, as in Columns
                self.term.change_focus(True)
                leave()
                self.assertEqual((0, 0, 0, 0, 0), self.tty.signal_keys)
                self.term.change_focus(False)
                self.assertEqual(original, self.tty.signal_keys)

    @unittest.skipUnless(sys.implementation.name == "cpython", "needs reference counting to collect the widget")
    def test_tty_signal_keys_outlive_a_collected_holder(self) -> None:
        """Keep the original keys when a widget that had them taken is collected, for the next one to give back."""
        original = self.tty.signal_keys
        transport = mock.create_autospec(urwid.TerminalTransport, instance=True)
        other = urwid.Terminal(transport=transport, main_loop=self.event_loop)
        other.change_focus(True)
        holder = weakref.ref(other)
        del other
        gc.collect()
        self.assertIsNone(holder())
        self.term.change_focus(True)
        self.term.change_focus(False)
        self.assertEqual(original, self.tty.signal_keys)

    def _screen_on(self, tty: FakeTTY) -> urwid.MainLoop:
        """Return a loop over a started mock screen that reads *tty*."""
        loop = external_loop()
        loop.screen.tty_signal_keys.side_effect = tty.tty_signal_keys
        loop.screen._tty_fileno.side_effect = tty._tty_fileno
        return loop

    def _terminal_under(self, main_loop: urwid.MainLoop | urwid.EventLoop) -> urwid.Terminal:
        """Return a Terminal over a mock transport, drawn under *main_loop*."""
        transport = mock.create_autospec(urwid.TerminalTransport, instance=True)
        term = urwid.Terminal(transport=transport, main_loop=main_loop)
        self.addCleanup(term.terminate)
        return term

    def test_tty_signal_keys_of_the_screen(self) -> None:
        """Take the signal keys of the tty the loop's screen reads, apart from those of stdin's tty.

        The widget that took the keys of stdin's tty gives them back there, also once a loop runs.
        """
        original = self.tty.signal_keys
        screen_tty = self.fake_tty()
        screen_tty.signal_keys = (1, 2, 3, 4, 5)
        for how in ("main_loop", "running loop"):
            with self.subTest(how):
                loop = self._screen_on(screen_tty)
                on_screen = self._terminal_under(loop if how == "main_loop" else self.event_loop)
                self.term.change_focus(True)
                with loop.start() if how == "running loop" else contextlib.nullcontext():
                    on_screen.change_focus(True)
                    self.assertEqual((0, 0, 0, 0, 0), screen_tty.signal_keys)
                    self.assertEqual((0, 0, 0, 0, 0), self.tty.signal_keys)
                    self.term.change_focus(False)
                    self.assertEqual(original, self.tty.signal_keys)
                    on_screen.change_focus(False)
                    self.assertEqual((1, 2, 3, 4, 5), screen_tty.signal_keys)

    def test_tty_signal_keys_of_stdin_and_a_screen_on_it_are_one(self) -> None:
        """Share the keys of one tty between a widget that takes them from stdin and one that takes them on a screen."""
        original = self.tty.signal_keys
        on_screen = self._terminal_under(self._screen_on(self.tty))
        self.term.change_focus(True)
        on_screen.change_focus(True)
        self.term.change_focus(False)
        self.assertEqual((0, 0, 0, 0, 0), self.tty.signal_keys)
        on_screen.change_focus(False)
        self.assertEqual(original, self.tty.signal_keys)

    def test_tty_signal_keys_after_the_screen_stopped(self) -> None:
        """Leave the keys a stopped screen put back, and take none through a screen that has not started."""
        loop = self._screen_on(self.tty)
        on_screen = self._terminal_under(loop)
        on_screen.change_focus(True)
        self.assertEqual((0, 0, 0, 0, 0), self.tty.signal_keys)
        # stop() put back the keys of its start, which an application may have changed: here ^C and ^Z are off
        loop.screen.started = False
        self.tty.signal_keys = (0, 28, 17, 19, 0)
        on_screen.change_focus(False)
        self.assertEqual((0, 28, 17, 19, 0), self.tty.signal_keys)
        on_screen.change_focus(True)
        self.assertEqual((0, 28, 17, 19, 0), self.tty.signal_keys)

    def test_tty_signal_keys_given_back_on_the_running_screen(self) -> None:
        """Give the keys back on a running screen when the last holder took them through a screen that stopped."""
        original = self.tty.signal_keys
        first_loop, second_loop = self._screen_on(self.tty), self._screen_on(self.tty)
        first, second = self._terminal_under(first_loop), self._terminal_under(second_loop)
        first.change_focus(True)
        first_loop.screen.started = False
        self.tty.signal_keys = original  # the first screen's stop()
        second.change_focus(True)
        self.assertEqual((0, 0, 0, 0, 0), self.tty.signal_keys)
        second.change_focus(False)
        first.change_focus(False)
        self.assertEqual(original, self.tty.signal_keys)

    def test_tty_signal_keys_taken_again_after_a_restart(self) -> None:
        """Turn the keys off on each take, as a screen that stopped and started again has put them back."""
        original = self.tty.signal_keys
        loop = self._screen_on(self.tty)
        first, second = self._terminal_under(loop), self._terminal_under(loop)
        first.change_focus(True)
        self.tty.signal_keys = original  # the screen's stop() and start() since
        second.change_focus(True)
        self.assertEqual((0, 0, 0, 0, 0), self.tty.signal_keys)
        first.change_focus(False)
        second.change_focus(False)
        self.assertEqual(original, self.tty.signal_keys)

    def test_tty_of_a_descriptor(self) -> None:
        """Tell ttys apart by their device, with /dev/tty standing for the terminal it is open on, under Linux."""
        terminal = mock.Mock(spec=urwid.display.RealTerminal)
        terminal._tty_fileno.return_value = 5
        pts, dev_tty = os.makedev(136, 3), os.makedev(5, 0)
        refused = OSError(errno.ENOTTY, "refused")
        for name, mode, rdev, platform, ioctl, expected in (
            ("a pty", stat.S_IFCHR, pts, "linux", struct.pack("I", pts), pts),
            ("/dev/tty under Linux", stat.S_IFCHR, dev_tty, "linux", struct.pack("I", pts), pts),
            ("/dev/tty with the ioctl refused", stat.S_IFCHR, dev_tty, "linux", refused, dev_tty),
            ("/dev/tty elsewhere", stat.S_IFCHR, dev_tty, "freebsd", struct.pack("I", pts), dev_tty),
            ("a pipe", stat.S_IFIFO, 0, "linux", struct.pack("I", pts), (1, 9)),
        ):
            with self.subTest(name):
                status = mock.Mock(st_mode=mode, st_dev=1, st_ino=9, st_rdev=rdev)
                with (
                    mock.patch("urwid.vterm._session.os.fstat", return_value=status),
                    mock.patch("urwid.vterm._session.sys.platform", platform),
                    mock.patch("fcntl.ioctl", side_effect=[ioctl]),
                ):
                    self.assertEqual(expected, urwid.vterm._session._SignalKeys._tty(terminal))

    def test_tty_signal_keys_after_a_failed_take(self) -> None:
        """Save the keys again after a take whose change failed, which left them as they were."""
        loop = self._screen_on(self.tty)
        on_screen = self._terminal_under(loop)
        loop.screen.tty_signal_keys.side_effect = [(1, 2, 3, 4, 5), OSError(errno.EIO, "hung up")]
        with self.assertRaises(OSError):
            on_screen.change_focus(True)
        loop.screen.tty_signal_keys.side_effect = self.tty.tty_signal_keys
        original = self.tty.signal_keys
        other = self._terminal_under(loop)
        other.change_focus(True)
        self.assertEqual(original, other.old_tios)

    def test_tty_signal_keys_of_a_screen_that_is_no_terminal(self) -> None:
        """Change no signal keys for a screen with no terminal, such as a display in a browser."""
        original = self.tty.signal_keys
        loop = external_loop()
        loop.screen = mock.Mock(spec=urwid.BaseScreen)
        loop.screen._real_terminals.return_value = ()
        on_screen = self._terminal_under(loop)
        on_screen.change_focus(True)
        self.assertEqual(original, self.tty.signal_keys)
        on_screen.terminate()
        self.assertEqual(original, self.tty.signal_keys)

    def _multi_on(self, *screens: urwid.display.BaseScreen) -> urwid.MainLoop:
        """Return a loop over a multi-screen with *screens* attached."""
        screen = urwid.display.multi.Screen()
        for attached in screens:
            screen.attach(attached)
        return urwid.MainLoop(urwid.SolidFill(), screen=screen, event_loop=self.event_loop, handle_mouse=False)

    def test_tty_signal_keys_of_the_terminals_of_a_multi_screen(self) -> None:
        """Take the keys of every started terminal attached to a multi-screen, and give them all back."""
        for count in (1, 2):
            with self.subTest(terminals=count):
                ttys = [self.fake_tty() for _ in range(count)]
                for keys, attached_tty in enumerate(ttys, start=1):
                    attached_tty.signal_keys = (keys,) * 5
                on_multi = self._terminal_under(self._multi_on(*(self._screen_on(each).screen for each in ttys)))
                on_multi.change_focus(True)
                self.assertEqual([(0, 0, 0, 0, 0)] * count, [each.signal_keys for each in ttys])
                self.assertEqual((1,) * 5, on_multi.old_tios)
                on_multi.change_focus(False)
                self.assertEqual([(keys,) * 5 for keys in range(1, count + 1)], [each.signal_keys for each in ttys])
                on_multi.change_focus(True)
                on_multi.terminate()
                self.assertEqual([(keys,) * 5 for keys in range(1, count + 1)], [each.signal_keys for each in ttys])

    def test_tty_signal_keys_of_a_multi_screen_leave_other_screens_alone(self) -> None:
        """Take no keys through an attached screen that is no terminal, nor through a stopped one."""
        terminal_tty, stopped_tty = self.fake_tty(), self.fake_tty()
        stopped = self._screen_on(stopped_tty).screen
        loop = self._multi_on(
            urwid.testing.ScriptedScreen(size=(10, 5), inputs=None),
            stopped,
            self._screen_on(terminal_tty).screen,
        )
        stopped.started = False
        on_multi = self._terminal_under(loop)
        before = stopped_tty.signal_keys
        on_multi.change_focus(True)
        self.assertEqual((0, 0, 0, 0, 0), terminal_tty.signal_keys)
        self.assertEqual(before, stopped_tty.signal_keys)

    def test_tty_signal_keys_of_a_multi_screen_in_a_multi_screen(self) -> None:
        """Take the keys of the terminals of a multi-screen attached to another one."""
        inner_tty, outer_tty = self.fake_tty(), self.fake_tty()
        inner = urwid.display.multi.Screen()
        inner.attach(self._screen_on(inner_tty).screen)
        on_multi = self._terminal_under(self._multi_on(inner, self._screen_on(outer_tty).screen))
        on_multi.change_focus(True)
        self.assertEqual([(0, 0, 0, 0, 0)] * 2, [inner_tty.signal_keys, outer_tty.signal_keys])
        on_multi.change_focus(False)
        self.assertEqual([(3, 28, 17, 19, 26)] * 2, [inner_tty.signal_keys, outer_tty.signal_keys])

    def test_tty_signal_keys_given_back_when_a_later_take_fails(self) -> None:
        """Give back the keys already taken when taking those of a later terminal fails."""
        first_tty, failing_tty = self.fake_tty(), self.fake_tty()
        failing = self._screen_on(failing_tty).screen
        failing.tty_signal_keys.side_effect = [(1, 2, 3, 4, 5), OSError(errno.EIO, "hung up")]
        on_multi = self._terminal_under(self._multi_on(self._screen_on(first_tty).screen, failing))
        original = first_tty.signal_keys
        with self.assertRaises(OSError):
            on_multi.change_focus(True)
        self.assertEqual(original, first_tty.signal_keys)
        self.assertNotIn(on_multi, urwid.vterm._session.SIGNAL_KEYS._holders)

    def test_tty_signal_keys_given_back_to_each_terminal_when_one_fails(self) -> None:
        """Give every terminal its keys back when giving them back to another one fails, then raise that failure."""
        first_tty, failing_tty = self.fake_tty(), self.fake_tty()
        failing = self._screen_on(failing_tty).screen
        on_multi = self._terminal_under(self._multi_on(self._screen_on(first_tty).screen, failing))
        original = first_tty.signal_keys
        on_multi.change_focus(True)
        failing.tty_signal_keys.side_effect = OSError(errno.EIO, "hung up")
        with self.assertRaises(OSError):
            on_multi.change_focus(False)
        self.assertEqual(original, first_tty.signal_keys)

    def test_tty_signal_keys_given_back_through_a_live_screen_on_the_tty(self) -> None:
        """Give a tty its keys back through a live screen on it, when the other screen it was taken through is gone."""
        original = self.tty.signal_keys
        kept = self._screen_on(self.tty).screen
        gone = self._screen_on(self.tty).screen
        # a tuple, as on a real screen: a child mock would point back at its screen and keep it alive
        kept._kept_signal_keys = gone._kept_signal_keys = (None,) * 5
        loop = self._multi_on(kept, gone)
        on_multi = self._terminal_under(loop)
        on_multi.change_focus(True)
        typing.cast("urwid.display.multi.Screen", loop.screen).detach(gone)
        collected = weakref.ref(gone)
        del gone
        gc.collect()
        self.assertIsNone(collected())
        on_multi.change_focus(False)
        self.assertEqual(original, self.tty.signal_keys)

    def test_tty_signal_keys_given_back_raise_every_failure(self) -> None:
        """Raise the failures of several terminals that could not get their keys back as one group."""
        screens = [self._screen_on(self.fake_tty()).screen for _ in range(2)]
        on_multi = self._terminal_under(self._multi_on(*screens))
        on_multi.change_focus(True)
        for screen in screens:
            screen.tty_signal_keys.side_effect = OSError(errno.EIO, "hung up")
        with self.assertRaises(ExceptionGroup) as raised:
            on_multi.change_focus(False)
        self.assertEqual(2, len(raised.exception.exceptions))

    def test_a_failed_take_is_raised_when_giving_back_fails_too(self) -> None:
        """Raise the failure of the take, with the failure to give back the keys already taken as a note."""
        first, failing = self._screen_on(self.fake_tty()).screen, self._screen_on(self.fake_tty()).screen
        first.tty_signal_keys.side_effect = [(1, 2, 3, 4, 5), (1, 2, 3, 4, 5), OSError(errno.EIO, "closed")]
        failing.tty_signal_keys.side_effect = [(1, 2, 3, 4, 5), OSError(errno.EIO, "hung up")]
        on_multi = self._terminal_under(self._multi_on(first, failing))
        with self.assertRaisesRegex(OSError, "hung up") as raised:
            on_multi.change_focus(True)
        self.assertIn("closed", "".join(getattr(raised.exception, "__notes__", ())))

    def test_a_terminal_attached_while_focused_gives_its_keys_up(self) -> None:
        """Take the keys of a terminal that attaches to the multi-screen while the widget has the focus."""
        first_tty, late_tty = self.fake_tty(), self.fake_tty()
        loop = self._multi_on(self._screen_on(first_tty).screen)
        on_multi = self._terminal_under(loop)
        on_multi.change_focus(True)
        typing.cast("urwid.display.multi.Screen", loop.screen).attach(self._screen_on(late_tty).screen)
        self.assertEqual((0, 0, 0, 0, 0), late_tty.signal_keys)
        on_multi.change_focus(False)
        self.assertEqual([(3, 28, 17, 19, 26)] * 2, [first_tty.signal_keys, late_tty.signal_keys])

    def test_a_terminal_started_without_a_signal_gives_its_keys_up_at_the_next_frame(self) -> None:
        """Take the keys of an attached terminal that started without telling, when the next frame is drawn."""
        late_tty = self.fake_tty()
        late = self._screen_on(late_tty).screen
        late.started = False
        loop = self._multi_on(self._screen_on(self.fake_tty()).screen, late)
        on_multi = self._terminal_under(loop)
        on_multi.change_focus(True)
        late.started = True
        before = late_tty.signal_keys
        loop.screen.draw_screen((10, 5), urwid.SolidCanvas(" ", 10, 5))
        self.assertEqual(((3, 28, 17, 19, 26), (0, 0, 0, 0, 0)), (before, late_tty.signal_keys))

    def test_a_terminal_stopped_while_attached_keeps_its_take(self) -> None:
        """Keep the take of an attached terminal that stopped, so its keys stay off when it starts without telling."""
        stopped_tty = self.fake_tty()
        stopped = self._screen_on(stopped_tty).screen
        loop = self._multi_on(stopped)
        on_multi = self._terminal_under(loop)
        on_multi.change_focus(True)
        stopped.started = False
        typing.cast("urwid.display.multi.Screen", loop.screen).attach(self._screen_on(self.fake_tty()).screen)
        stopped.started = True
        self.assertEqual((0, 0, 0, 0, 0), stopped_tty.signal_keys)
        on_multi.change_focus(False)
        self.assertEqual((3, 28, 17, 19, 26), stopped_tty.signal_keys)

    def test_a_terminal_attached_to_an_inner_multi_screen_gives_its_keys_up(self) -> None:
        """Take the keys of a terminal that attaches to a multi-screen inside the one the widget took keys through."""
        late_tty = self.fake_tty()
        inner = urwid.display.multi.Screen()
        on_multi = self._terminal_under(self._multi_on(inner, self._screen_on(self.fake_tty()).screen))
        on_multi.change_focus(True)
        inner.attach(self._screen_on(late_tty).screen)
        self.assertEqual((0, 0, 0, 0, 0), late_tty.signal_keys)
        on_multi.change_focus(False)
        self.assertEqual((3, 28, 17, 19, 26), late_tty.signal_keys)

    def test_no_connection_is_left_after_the_last_give_back(self) -> None:
        """Connect to the multi-screen while a widget holds keys through it, and only then."""
        loop = self._multi_on(self._screen_on(self.fake_tty()).screen)
        first, second = self._terminal_under(loop), self._terminal_under(loop)

        def connected() -> int:
            handlers = getattr(loop.screen, "_urwid_signals", {}).get(urwid.display.multi.STARTED_SCREENS_CHANGED, ())
            return len(handlers)

        self.assertEqual(0, connected())
        first.change_focus(True)
        second.change_focus(True)
        self.assertEqual(1, connected())
        first.change_focus(False)
        self.assertEqual(1, connected())
        second.change_focus(False)
        self.assertEqual(0, connected())

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting freeing the objects")
    def test_a_followed_multi_screen_and_its_widget_are_freed(self) -> None:
        """Keep neither the multi-screen nor the widget alive by following it."""
        loop = self._multi_on(self._screen_on(self.fake_tty()).screen)
        transport = mock.create_autospec(urwid.TerminalTransport, instance=True)
        on_multi = urwid.Terminal(transport=transport, main_loop=loop)
        on_multi.change_focus(True)
        screen, widget = weakref.ref(loop.screen), weakref.ref(on_multi)
        del loop, on_multi, transport
        gc.collect()
        self.assertIsNone(screen())
        self.assertIsNone(widget())
        # a widget collected while it has the keys gives nothing back: a later take and give-back on the tty does
        restore = self._terminal_under(self._multi_on(self._screen_on(self.tty).screen))
        restore.change_focus(True)
        restore.change_focus(False)

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting freeing the widget")
    def test_a_widget_collected_while_it_follows_leaves_no_connection(self) -> None:
        """Connect once to a multi-screen whose follower was collected, and disconnect at the last give-back."""
        loop = self._multi_on(self._screen_on(self.tty).screen)
        transport = mock.create_autospec(urwid.TerminalTransport, instance=True)
        collected = urwid.Terminal(transport=transport, main_loop=loop)
        collected.change_focus(True)
        del collected
        gc.collect()
        follower = self._terminal_under(loop)
        follower.change_focus(True)
        handlers = getattr(loop.screen, "_urwid_signals", {}).get(urwid.display.multi.STARTED_SCREENS_CHANGED, ())
        self.assertEqual(1, len(handlers))
        follower.change_focus(False)
        handlers = getattr(loop.screen, "_urwid_signals", {}).get(urwid.display.multi.STARTED_SCREENS_CHANGED, ())
        self.assertEqual(0, len(handlers))

    def test_a_terminated_widget_takes_and_follows_nothing(self) -> None:
        """Take no keys and follow no screen for a widget that already ended."""
        late_tty = self.fake_tty()
        loop = self._multi_on(self._screen_on(self.fake_tty()).screen)
        ended = self._terminal_under(loop)
        ended.terminate()
        self.assertEqual((), urwid.vterm._session.SIGNAL_KEYS.take_through(ended, loop.screen))
        typing.cast("urwid.display.multi.Screen", loop.screen).attach(self._screen_on(late_tty).screen)
        self.assertEqual((3, 28, 17, 19, 26), late_tty.signal_keys)

    def test_focus_leaves_tty_signal_keys_on_request(self) -> None:
        """Leave the tty signal keys alone with pass_signal_keys=False, focused or not."""
        self.restart(pass_signal_keys=False)
        original = self.tty.signal_keys
        self.read(focus=True)
        self.assertEqual(self.tty.signal_keys, original)
        self.read(focus=False)
        self.term.terminate()
        self.assertEqual(self.tty.signal_keys, original)


if __name__ == "__main__":
    unittest.main()


class _Holder:
    """Stands for a Terminal widget that holds the signal keys."""


@unittest.skipIf(sys.platform == "win32", "a pseudo-terminal is POSIX only")
class TermSignalKeysRestartTest(unittest.TestCase):
    """The signal keys a Terminal took through a screen, while that screen stops and starts again."""

    def test_keys_stay_off_through_a_restart_and_the_application_keeps_its_own(self) -> None:
        """Turn the keys off again after a restart while a widget holds them.

        Giving them back keeps what the application kept itself, before the take and while the widget held them.
        """
        try:
            master, slave = pty.openpty()
        except OSError as exc:
            raise unittest.SkipTest(f"no pseudo-terminal available: {exc}") from exc
        self.addCleanup(os.close, master)
        tty_in = os.fdopen(slave, "rb", buffering=0)
        self.addCleanup(tty_in.close)
        tty_out = open(os.devnull, "w")  # noqa: SIM115
        self.addCleanup(tty_out.close)
        screen = urwid.display.raw.Screen(input=tty_in, output=tty_out, bracketed_paste_mode=False)
        self.addCleanup(screen.stop)

        def keys() -> tuple[bytes, bytes, bytes]:
            cc = termios.tcgetattr(slave)[tty.CC]
            return cc[termios.VINTR], cc[termios.VQUIT], cc[termios.VSTART]

        intr, _quit, _start = keys()
        screen.tty_signal_keys(quit="undefined", keep=True)
        with mock.patch.dict(os.environ, {"TERM": "xterm"}):  # keeps the gpm helper off
            screen.start()
            signal_keys = urwid.vterm._session._SignalKeys()
            holder = _Holder()
            signal_keys.take(holder, screen)  # type: ignore[arg-type]
            screen.stop()
            screen.start()
            self.assertEqual((b"\x00", b"\x00", b"\x00"), keys())
            screen.tty_signal_keys(start=b"\x05", keep=True)

            signal_keys.give_back(holder)  # type: ignore[arg-type]
            screen.stop()
            screen.start()
        self.assertEqual((intr, b"\x00", b"\x05"), keys())

    def test_each_screen_under_a_multi_screen_keeps_what_its_application_kept(self) -> None:
        """Give back the keys of every terminal of a multi-screen, with what each application kept itself."""
        screens, slaves = [], []
        for _ in range(2):
            try:
                master, slave = pty.openpty()
            except OSError as exc:
                raise unittest.SkipTest(f"no pseudo-terminal available: {exc}") from exc
            self.addCleanup(os.close, master)
            tty_in = os.fdopen(slave, "rb", buffering=0)
            self.addCleanup(tty_in.close)
            tty_out = open(os.devnull, "w")  # noqa: SIM115
            self.addCleanup(tty_out.close)
            screen = urwid.display.raw.Screen(input=tty_in, output=tty_out, bracketed_paste_mode=False)
            self.addCleanup(screen.stop)
            screens.append(screen)
            slaves.append(slave)

        def keys(slave: int) -> tuple[bytes, bytes, bytes]:
            cc = termios.tcgetattr(slave)[tty.CC]
            return cc[termios.VINTR], cc[termios.VQUIT], cc[termios.VSTART]

        before = [keys(slave) for slave in slaves]
        screens[0].tty_signal_keys(quit="undefined", keep=True)
        screens[1].tty_signal_keys(start=b"\x05", keep=True)
        multi = urwid.display.multi.Screen()
        for screen in screens:
            multi.attach(screen)
        loop = urwid.MainLoop(urwid.SolidFill(), screen=multi, event_loop=urwid.SelectEventLoop(), handle_mouse=False)
        term = urwid.Terminal(transport=mock.create_autospec(urwid.TerminalTransport, instance=True), main_loop=loop)
        self.addCleanup(term.terminate)
        with mock.patch.dict(os.environ, {"TERM": "xterm"}):  # keeps the gpm helper off
            for screen in screens:
                screen.start()
            term.change_focus(True)
            self.assertEqual([(b"\x00", b"\x00", b"\x00")] * 2, [keys(slave) for slave in slaves])
            term.change_focus(False)
            for screen in screens:
                screen.stop()
                screen.start()
        self.assertEqual(
            [(before[0][0], b"\x00", before[0][2]), (before[1][0], before[1][1], b"\x05")],
            [keys(slave) for slave in slaves],
        )

    def _raw_screens(self, count: int) -> tuple[list[urwid.display.raw.Screen], list[int]]:
        """Return *count* raw screens, each on its own pseudo-terminal, and the descriptors of those terminals."""
        screens, slaves = [], []
        for _ in range(count):
            try:
                master, slave = pty.openpty()
            except OSError as exc:
                raise unittest.SkipTest(f"no pseudo-terminal available: {exc}") from exc
            self.addCleanup(os.close, master)
            tty_in = os.fdopen(slave, "rb", buffering=0)
            self.addCleanup(tty_in.close)
            tty_out = open(os.devnull, "w")  # noqa: SIM115
            self.addCleanup(tty_out.close)
            screen = urwid.display.raw.Screen(input=tty_in, output=tty_out, bracketed_paste_mode=False)
            self.addCleanup(screen.stop)
            screens.append(screen)
            slaves.append(slave)
        return screens, slaves

    @staticmethod
    def _intr(slave: int) -> bytes:
        """Return the interrupt key of the terminal *slave* is open on."""
        return termios.tcgetattr(slave)[tty.CC][termios.VINTR]

    def _focused_under(self, multi: urwid.display.multi.Screen) -> urwid.Terminal:
        """Return a Terminal over a mock transport under a loop on *multi*, with the focus."""
        loop = urwid.MainLoop(urwid.SolidFill(), screen=multi, event_loop=urwid.SelectEventLoop(), handle_mouse=False)
        term = urwid.Terminal(transport=mock.create_autospec(urwid.TerminalTransport, instance=True), main_loop=loop)
        self.addCleanup(term.terminate)
        term.change_focus(True)
        return term

    def test_a_terminal_detached_while_focused_keeps_its_keys_when_started_alone(self) -> None:
        """Leave the keys of a detached terminal alone when it starts again on its own."""
        (kept, detached), (_kept_slave, slave) = self._raw_screens(2)
        multi = urwid.display.multi.Screen()
        with mock.patch.dict(os.environ, {"TERM": "xterm"}):  # keeps the gpm helper off
            for screen in (kept, detached):
                screen.start()
                multi.attach(screen)
            intr = b"\x03"
            self._focused_under(multi)
            self.assertEqual(b"\x00", self._intr(slave))
            multi.detach(detached)
            self.assertEqual(intr, self._intr(slave))
            detached.start()
            self.assertEqual(intr, self._intr(slave))

    def test_a_terminal_started_or_restarted_on_its_own_while_focused_gives_its_keys_up(self) -> None:
        """Turn the keys off for an attached terminal stopped and started again on its own, and for one started late."""
        (restarted, late), (restarted_slave, late_slave) = self._raw_screens(2)
        multi = urwid.display.multi.Screen()
        with mock.patch.dict(os.environ, {"TERM": "xterm"}):  # keeps the gpm helper off
            restarted.start()
            multi.attach(restarted)
            multi.attach(late)
            self._focused_under(multi)
            restarted.stop()
            self.assertEqual(b"\x03", self._intr(restarted_slave))
            restarted.start()
            self.assertEqual(b"\x00", self._intr(restarted_slave))
            late.start()
            self.assertEqual(b"\x00", self._intr(late_slave))
