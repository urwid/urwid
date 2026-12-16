from __future__ import annotations

import dataclasses
import itertools
import os
import pathlib
import re
import shutil
import signal
import stat
import struct
import sys
import tempfile
import unittest
from unittest import mock

import urwid
from tests.display.raw_display.util import draw, runs_canvas
from urwid.display import _raw_display_base, escape
from urwid.display._raw_display_base import (
    TermModes,
    detect_term_colors,
    detect_terminal_properties,
)
from urwid.display._raw_display_base import _detection as raw_detection
from urwid.display.common import AttrSpec


def terminfo_entry(colors: int, *, magic: int = 0o432, names: bytes = b"test|test terminal\0") -> bytes:
    """Return a compiled terminfo entry, as term(5) describes it, with one boolean and *colors* as its 14th number."""
    booleans = b"\x01"
    number_format = {0o432: "<h", 0o1036: "<i"}[magic]
    numbers = b"".join(struct.pack(number_format, number) for number in (*(-1,) * 13, colors))
    padding = b"\0" * ((len(names) + len(booleans)) % 2)
    return struct.pack("<6h", magic, len(names), len(booleans), 14, 0, 0) + names + booleans + padding + numbers


def _terminfo_entry(strings: dict[str, bytes]) -> bytes:
    """Return a compiled terminfo entry with no predefined capabilities and the extended string capabilities given."""
    names = b"test|urwid test\x00"
    data = struct.pack("<6h", 0o432, len(names), 0, 0, 0, 0) + names
    data += b"\x00" * (len(data) % 2)
    values = b"".join(value + b"\x00" for value in strings.values())
    keys = b"".join(name.encode("ascii") + b"\x00" for name in strings)
    value_offsets = list(itertools.accumulate((len(value) + 1 for value in strings.values()), initial=0))[:-1]
    name_offsets = list(itertools.accumulate((len(name) + 1 for name in strings), initial=0))[:-1]
    data += struct.pack("<5h", 0, 0, len(strings), 2 * len(strings), len(values) + len(keys))
    data += struct.pack(f"<{len(strings)}h", *value_offsets) + struct.pack(f"<{len(strings)}h", *name_offsets)
    return data + values + keys


class TestTerminalProperties(unittest.TestCase):
    def setUp(self) -> None:
        """Keep the host terminfo database out of the results, and give each test its own database root."""
        self.enterContext(mock.patch.object(raw_detection, "_TERMINFO_SYSTEM_DIRS", ()))
        # Resolved, because the terminfo reader stats the realpath: on macOS the temporary directory is under /var,
        # a symlink to /private/var, and a test matching on the unresolved path never sees the reader's calls.
        self.root = pathlib.Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root)

    def install_terminfo(self, path: str, data: bytes) -> str:
        """Write *data* as the entry at *path* under the temporary root and return the directory of its database."""
        entry = self.root / path
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_bytes(data)
        return str(entry.parent.parent)

    def test_term_families(self) -> None:
        cases = (
            ("", 16, True, True, False, True),
            ("xterm", 16, True, False, False, True),
            ("xterm-256color", 256, True, False, False, True),
            ("xterm-direct", 16777216, True, False, False, True),
            ("linux", 16, True, True, True, True),
            ("linux-16color", 16, True, True, True, True),
            ("linux2.6", 16, True, True, True, True),
            ("linux3.0", 16, True, True, True, True),
            ("gnome-256color", 256, True, False, False, True),
            ("konsole", 16, True, False, False, True),
            ("konsole-direct", 16777216, True, False, False, True),
            ("rxvt-unicode-256color", 256, True, False, False, True),
            ("vte-256color", 256, True, False, False, True),
            ("screen", 16, True, True, False, False),
            ("screen-256color", 256, True, True, False, False),
            ("screen-256color-bce", 256, True, True, False, True),
            ("screen.xterm-256color", 256, True, False, False, False),
            ("tmux-256color", 256, True, False, False, True),
            ("alacritty", 16777216, True, False, False, True),
            ("xterm-kitty", 16777216, True, False, False, True),
            ("dumb", 1, False, True, False, False),
            ("xterm-88color", 88, True, False, False, True),
        )
        for term, colors, underline, bright_bold, blink, bce in cases:
            with self.subTest(term=term):
                props = detect_terminal_properties(term, {}, windows_version=(0, 0, 0))
                self.assertEqual(colors, props.colors)
                self.assertEqual(underline, props.has_underline)
                self.assertEqual(bright_bold, props.fg_bright_is_bold)
                self.assertEqual(blink, props.bg_bright_is_blink)
                self.assertEqual(bce, props.back_color_erase)

    def test_fbterm_colors(self) -> None:
        """Mark fbterm, named in any case, as taking its own color sequences, and no other terminal."""
        for term, expected in (("fbterm", True), ("FBTERM", True), ("xterm-256color", False), ("linux", False)):
            with self.subTest(term=term):
                props = detect_terminal_properties(term, {}, windows_version=(0, 0, 0))
                self.assertEqual(expected, props.fbterm_colors)

    def test_color_environment_variables(self) -> None:
        xterm = "xterm-256color"

        def colors(term: str, environ: dict[str, str]) -> int:
            return detect_term_colors(term, environ, windows_version=(0, 0, 0))

        self.assertEqual(1, colors(xterm, {"NO_COLOR": "1"}))
        self.assertEqual(1, colors(xterm, {"CLICOLOR": "0"}))
        self.assertEqual(16, colors(xterm, {"FORCE_COLOR": "1"}))
        self.assertEqual(256, colors("xterm", {"FORCE_COLOR": "2"}))
        self.assertEqual(16777216, colors("linux", {"FORCE_COLOR": "3"}))
        self.assertEqual(256, colors("xterm", {"CLICOLOR_FORCE": "2"}))
        # NO_COLOR wins over FORCE_COLOR
        self.assertEqual(1, colors(xterm, {"NO_COLOR": "1", "FORCE_COLOR": "3"}))
        # Empty NO_COLOR is unset per the spec
        self.assertEqual(256, colors(xterm, {"NO_COLOR": ""}))

    @unittest.skipIf(sys.platform == "win32", "native Windows has no terminfo lookup")
    def test_terminfo_colors(self) -> None:
        """Check that the ``colors`` of a terminfo entry raises the colour count the TERM name gives."""
        terminfo = self.install_terminfo("terminfo/f/fancy", terminfo_entry(256))
        self.install_terminfo("terminfo/f/fancy-direct32", terminfo_entry(16777216, magic=0o1036, names=b"fancy\0"))
        self.install_terminfo("terminfo/f/fancy-8", terminfo_entry(8))
        self.install_terminfo("terminfo/f/fancy-mono", terminfo_entry(-1))
        self.install_terminfo("terminfo/f/fancy-truncated", terminfo_entry(256)[:-2])
        self.install_terminfo("terminfo/f/fancy-bad-magic", terminfo_entry(256)[2:])
        bad_strings = struct.pack("<6h", 0o432, 0, 0, 14, -5, -5) + terminfo_entry(256)[12 + 20 :]
        self.install_terminfo("terminfo/f/fancy-bad-strings", bad_strings)
        self.install_terminfo("terminfo/a/alacritty", terminfo_entry(256))
        environ = {"TERMINFO": terminfo}
        cases: tuple[tuple[str, dict[str, str], int], ...] = (
            ("fancy", {}, 16),
            ("fancy", environ, 256),
            ("fancy-direct32", environ, 16777216),
            ("fancy-8", environ, 16),
            ("fancy-mono", environ, 16),
            ("fancy-truncated", environ, 16),
            ("fancy-bad-magic", environ, 16),
            ("fancy-bad-strings", environ, 16),
            # the entry raises the count the name gives and never lowers it
            ("alacritty", environ, 16777216),
            # the environment variables still decide over the entry
            ("fancy-direct32", {**environ, "NO_COLOR": "1"}, 1),
            ("fancy-8", {**environ, "FORCE_COLOR": "3"}, 16777216),
            # TERM never leaves the database directory, and only names a file the platform can encode
            ("../f/fancy", {"TERMINFO": f"{terminfo}/f"}, 16),
            ("f:fancy", environ, 16),
            ("fancy\udc80", environ, 16),
        )
        for term, case_environ, colors in cases:
            with self.subTest(term=term, environ=case_environ):
                self.assertEqual(colors, detect_term_colors(term, case_environ, windows_version=(0, 0, 0)))

    @unittest.skipIf(sys.platform == "win32", "native Windows has no terminfo lookup")
    def test_terminfo_search_order(self) -> None:
        """Check that terminfo entries are searched in ncurses' directory order."""
        terminfo = self.install_terminfo("terminfo/f/fancy", terminfo_entry(256))
        self.install_terminfo("home/.terminfo/66/fancy", terminfo_entry(88))  # hexadecimal subdirectory, as on macOS
        first = self.install_terminfo("first/f/fancy", terminfo_entry(16777216, magic=0o1036))
        # Malformed entries and directories named like an entry are passed over.
        broken = self.install_terminfo("broken/f/fancy", terminfo_entry(256)[:-2])
        (self.root / "broken/66/fancy").mkdir(parents=True)
        home = str(self.root / "home")
        cases = (
            ({"TERMINFO": terminfo, "HOME": home, "TERMINFO_DIRS": first}, 256),
            ({"HOME": home, "TERMINFO_DIRS": first}, 88),
            ({"TERMINFO_DIRS": os.pathsep.join(("", first))}, 16777216),
            ({"TERMINFO": broken, "TERMINFO_DIRS": first}, 16777216),
            ({"TERMINFO": "nul\0byte", "HOME": "lone\udc80surrogate", "TERMINFO_DIRS": first}, 16777216),
        )
        for environ, colors in cases:
            with self.subTest(environ=environ):
                self.assertEqual(colors, detect_term_colors("fancy", environ, windows_version=(0, 0, 0)))
        with mock.patch.object(raw_detection, "_TERMINFO_SYSTEM_DIRS", (first,)):
            self.assertEqual(16777216, detect_term_colors("fancy", {}, windows_version=(0, 0, 0)))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFOs are POSIX only")
    def test_terminfo_fifo_is_not_opened(self) -> None:
        """Check that a FIFO named like a terminfo entry is passed over without being opened."""
        fifo = self.root / "terminfo/f/fancy"
        fifo.parent.mkdir(parents=True)
        os.mkfifo(fifo)
        terminfo = self.install_terminfo("first/f/fancy", terminfo_entry(256))
        environ = {"TERMINFO": str(fifo.parent.parent), "TERMINFO_DIRS": terminfo}

        def blocked(_signum: int, _frame: object) -> None:
            # Not an OSError such as TimeoutError, which the lookup would catch and pass over.
            self.fail("reading the FIFO blocked")

        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, blocked))
        self.addCleanup(signal.setitimer, signal.ITIMER_REAL, 0)
        signal.setitimer(signal.ITIMER_REAL, 5)
        with mock.patch.object(os, "open", wraps=os.open) as os_open:
            self.assertEqual(256, detect_term_colors("fancy", environ, windows_version=(0, 0, 0)))
        # Only the valid entry is opened, not the FIFO in front of it.
        self.assertEqual(1, sum(pathlib.PurePath(call.args[0]).name == "fancy" for call in os_open.call_args_list))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFOs are POSIX only")
    def test_terminfo_entry_replaced_after_stat_is_not_opened(self) -> None:
        """Check that an entry swapped for a symlink after its stat() is not followed to what the link names."""
        terminfo = self.install_terminfo("terminfo/f/fancy", terminfo_entry(256))
        entry = self.root / "terminfo/f/fancy"
        device = self.root / "device"  # a FIFO stands in for a device, which a test cannot create
        os.mkfifo(device)
        real_stat = os.stat

        def stat_then_swap(path: str | os.PathLike[str], *, follow_symlinks: bool = True) -> os.stat_result:
            result = real_stat(path, follow_symlinks=follow_symlinks)
            if pathlib.Path(path) == entry:
                entry.unlink()
                entry.symlink_to(device)
            return result

        real_open = os.open
        opened_fifos = []

        def open_and_record(path: str | os.PathLike[str], flags: int, *, dir_fd: int | None = None) -> int:
            fd = real_open(path, flags, dir_fd=dir_fd)
            if stat.S_ISFIFO(os.fstat(fd).st_mode):
                opened_fifos.append(path)
            return fd

        with (
            mock.patch.object(os, "stat", side_effect=stat_then_swap),
            mock.patch.object(os, "open", side_effect=open_and_record),
        ):
            colors = detect_term_colors("fancy", {"TERMINFO": terminfo}, windows_version=(0, 0, 0))
        self.assertEqual(16, colors)
        self.assertTrue(entry.is_symlink())
        self.assertEqual([], opened_fifos)

    def test_terminfo_not_read_on_windows(self) -> None:
        """Check that nothing is opened on Windows, where a file name such as COM1 can name a device."""
        terminfo = self.install_terminfo("terminfo/f/fancy", terminfo_entry(256))
        with (
            mock.patch.object(raw_detection, "IS_WINDOWS", new=True),
            mock.patch.object(os, "stat", wraps=os.stat) as os_stat,
            mock.patch.object(os, "open", wraps=os.open) as os_open,
        ):
            colors = detect_term_colors("fancy", {"TERMINFO": terminfo}, windows_version=(0, 0, 0))
        self.assertEqual(16, colors)
        os_stat.assert_not_called()
        os_open.assert_not_called()

    def test_windows_console_vt(self) -> None:
        win7 = (6, 1, 7601)
        win10_rtm = (10, 0, 10240)
        win10_1511 = (10, 0, 10586)
        win10_1703 = (10, 0, 15063)
        win11 = (10, 0, 22621)

        props = detect_terminal_properties("", {}, windows_version=win7)
        self.assertEqual(16, props.colors)
        self.assertTrue(props.fg_bright_is_bold)

        props = detect_terminal_properties("", {}, windows_version=win10_rtm)
        self.assertEqual(16, props.colors)
        self.assertTrue(props.fg_bright_is_bold)

        props = detect_terminal_properties("", {}, windows_version=win10_1511)
        self.assertEqual(256, props.colors)
        self.assertFalse(props.fg_bright_is_bold)
        self.assertTrue(props.has_underline)
        self.assertTrue(props.back_color_erase)
        self.assertFalse(props.bg_bright_is_blink)

        for version in (win10_1703, win11):
            with self.subTest(windows_version=version):
                props = detect_terminal_properties("", {}, windows_version=version)
                self.assertEqual(16777216, props.colors)
                self.assertFalse(props.fg_bright_is_bold)
                self.assertTrue(props.has_underline)
                self.assertTrue(props.back_color_erase)
                self.assertFalse(props.bg_bright_is_blink)

        self.assertEqual(1, detect_terminal_properties("", {"NO_COLOR": "1"}, windows_version=win11).colors)
        self.assertEqual(1, detect_terminal_properties("dumb", {}, windows_version=win11).colors)

    def test_host_variables_are_not_read(self) -> None:
        """Take nothing from the variables a terminal or multiplexer started inside another one inherits."""
        for environ in (
            {"COLORTERM": "truecolor"},
            {"COLORTERM": "24bit"},
            {"COLORTERM": "rxvt-xpm"},
            {"WT_SESSION": "deadbeef-0000-0000-0000-000000000000"},
            {"WT_PROFILE_ID": "{guid}"},
            {"ConEmuANSI": "ON"},
            {"ConEmuPID": "1234"},
            {"TERM_PROGRAM": "vscode"},
        ):
            for term in ("xterm-256color", "rxvt-unicode-256color", "screen", "screen.xterm-256color"):
                with self.subTest(environ=environ, term=term):
                    self.assertEqual(
                        detect_terminal_properties(term, {}, windows_version=(6, 1, 7601)),
                        detect_terminal_properties(term, environ, windows_version=(6, 1, 7601)),
                    )

    def test_windows_host_names(self) -> None:
        """Draw bright colours without bold under the ncurses names of the Windows hosts."""
        for term in ("ms-terminal", "vscode", "conemu"):
            with self.subTest(term=term):
                props = detect_terminal_properties(term, {}, windows_version=(6, 1, 7601))
                self.assertFalse(props.fg_bright_is_bold)
                self.assertTrue(props.has_underline)
        # the older Microsoft console entries have no SGR 90-97
        self.assertTrue(
            detect_terminal_properties("ms-vt100-color", {}, windows_version=(6, 1, 7601)).fg_bright_is_bold
        )


class TestTermModesSetFromCodes(unittest.TestCase):
    def test_recognized_reply_resolves_sentinel(self) -> None:
        modes = TermModes()
        newly_supported = modes.set_from_codes((escape.PrivateMode.BRACKETED_PASTE, 1))
        self.assertTrue(modes.bracketed_paste)
        self.assertEqual({"bracketed_paste"}, newly_supported)

    def test_unrecognized_reply_resolves_sentinel_to_false(self) -> None:
        modes = TermModes()
        newly_supported = modes.set_from_codes((escape.PrivateMode.BRACKETED_PASTE, 0))
        self.assertFalse(modes.bracketed_paste)
        self.assertEqual(frozenset(), newly_supported)

    def test_permanently_reset_reply_resolves_sentinel_to_false(self) -> None:
        """A mode the terminal recognises but can never turn on is not supported."""
        modes = TermModes()
        newly_supported = modes.set_from_codes((escape.PrivateMode.BRACKETED_PASTE, 4))
        self.assertFalse(modes.bracketed_paste)
        self.assertEqual(frozenset(), newly_supported)

    def test_reply_for_an_already_resolved_field_is_not_reported_as_newly_supported(self) -> None:
        modes = TermModes(bracketed_paste=True)
        newly_supported = modes.set_from_codes((escape.PrivateMode.BRACKETED_PASTE, 1))
        self.assertTrue(modes.bracketed_paste)
        self.assertEqual(frozenset(), newly_supported)

    def test_unmapped_mode_is_ignored(self) -> None:
        modes = TermModes()
        newly_supported = modes.set_from_codes(("9999", 1))
        self.assertEqual(frozenset(), newly_supported)

    def test_multiple_reports_in_one_call(self) -> None:
        modes = TermModes()
        newly_supported = modes.set_from_codes(
            (escape.PrivateMode.BRACKETED_PASTE, 1),
            (escape.PrivateMode.FOCUS_REPORTING, 0),
            (escape.PrivateMode.SYNCHRONIZED_OUTPUT, 2),
        )
        self.assertTrue(modes.bracketed_paste)
        self.assertFalse(modes.focus_reporting)
        self.assertTrue(modes.synchronized_output)
        self.assertEqual({"bracketed_paste", "synchronized_output"}, newly_supported)


class TestInheritedColors(unittest.TestCase):
    """Render widgets whose attributes leave a color to 'inherit', and check the escapes each cell is drawn with."""

    def setUp(self) -> None:
        """Make a 16-color screen with fg-only, bg-only and opaque palette entries."""
        self.screen = urwid.display.raw.Screen()
        self.screen.set_terminal_properties(colors=16, bright_is_bold=False)
        self.screen.register_palette(
            [
                ("red_fg", "dark red", "inherit"),
                ("green_fg", "dark green", "inherit"),
                ("brown_fg", "brown", "inherit"),
                ("blue_bg", "inherit", "dark blue"),
                ("panel_bg", "inherit", "dark cyan"),
                ("focus_bg", "inherit", "light gray"),
                ("error", "black", "dark red"),
                ("opaque", "yellow", "default"),
            ]
        )

    def cells(self, widget: urwid.Widget, size: tuple[int] | tuple[int, int], focus: bool = False) -> list[str]:
        """Return each row of *widget* as the SGR parameters of every cell, joined by spaces."""
        rows = []
        for row in widget.render(size, focus).content():
            codes = []
            for attr, _cs, text in row:
                code = self.screen._attr_to_escape(attr).removeprefix("\x1b[0;").removesuffix("m")
                codes.extend([code] * len(text))
            rows.append(" ".join(codes))
        return rows

    def test_draw_output_and_palette_change_repaint(self) -> None:
        """Write the inherited colors, and after a palette change rewrite only the rows it gives other colors."""
        canvas = urwid.Pile([urwid.AttrMap(urwid.Text(("red_fg", "x")), "blue_bg"), urwid.Text("other")]).render((5,))

        self.assertIn("\x1b[0;31;44mx\x1b[0;39;44m", draw(self.screen, canvas))
        self.screen.register_palette_entry("blue_bg", "inherit", "dark green")
        output = draw(self.screen, canvas)
        self.assertIn("\x1b[0;31;42mx", output)
        self.assertNotIn("other", output)

    def test_monochrome_draw_output(self) -> None:
        """Combine monochrome settings of the layers in the drawn output."""
        self.screen.set_terminal_properties(colors=1)
        self.screen.register_palette(
            [("bold_fg", "dark red", "inherit", "bold"), ("ul_bg", "inherit", "dark blue", "underline")]
        )
        canvas = urwid.AttrMap(urwid.Text(("bold_fg", "x")), "ul_bg").render((1,))

        self.assertIn("\x1b[0;39;1;4;49mx", draw(self.screen, canvas))

    def test_cell_colors(self) -> None:
        focus_rows = [
            urwid.AttrMap(
                urwid.Columns(
                    [
                        urwid.Text(("green_fg", "G")),
                        urwid.Text(("error", "E")),
                        urwid.Text(("brown_fg", "s")),
                    ]
                ),
                None,
                focus_map="focus_bg",
            )
            for _ in range(2)
        ]
        cases = (
            (
                # every cell of a Pile has the AttrMap background, each child keeps its foreground (#329)
                "container background",
                urwid.AttrMap(
                    urwid.Pile(
                        [
                            urwid.Text(("red_fg", "a")),
                            urwid.Divider("-"),
                            urwid.Columns([urwid.Text("b"), urwid.Text(("green_fg", "c"))]),
                        ]
                    ),
                    "panel_bg",
                ),
                (4,),
                False,
                [],
                ["31;46 39;46 39;46 39;46", "39;46 39;46 39;46 39;46", "39;46 39;46 32;46 39;46"],
            ),
            (
                # the focused row is highlighted behind fg-only attributes; a run with its own background keeps it
                "focus highlight",
                urwid.ListBox(urwid.SimpleFocusListWalker(focus_rows)),
                (3, 2),
                True,
                [],
                ["32;47 30;41 33;47", "32;49 30;41 33;49"],
            ),
            (
                "nested markup returns to the outer background",
                urwid.AttrMap(urwid.Text(("red_fg", ["a", ("blue_bg", "b"), "c"])), "panel_bg"),
                (3,),
                False,
                [],
                ["31;46 31;44 31;46"],
            ),
            (
                "screen background from the None entry",
                urwid.Text([("red_fg", "a"), "b"]),
                (2,),
                False,
                [(None, "default", "dark magenta")],
                ["31;45 39;45"],
            ),
        )
        for name, widget, size, focus, palette, expected in cases:
            with self.subTest(name):
                self.screen.register_palette([(None, "default", "default"), *palette])
                self.assertEqual(expected, self.cells(widget, size, focus=focus))

    def test_redefined_alias_is_drawn_with_its_new_entry(self) -> None:
        self.screen.register_palette([("alias", "red_fg")])
        self.screen._attr_to_escape("alias")  # drawn once, so its escape is cached
        self.screen.register_palette([("alias", "blue_bg")])

        self.assertEqual("\x1b[0;39;44m", self.screen._attr_to_escape("alias"))

    def test_opaque_attributes_ignore_enclosing_layers(self) -> None:
        expected = self.screen._attrspec_to_escape(urwid.AttrSpec("yellow", "default", 16))

        for attr in ("opaque", urwid.LayeredAttr("opaque", "panel_bg")):
            with self.subTest(attr=attr):
                self.assertEqual(expected, self.screen._attr_to_escape(attr))


class TestDrawnColors(unittest.TestCase):
    """Draw each color as the terminal's color count allows: kept where it has the color, else approximated."""

    INNER = AttrSpec("h196,underline", "inherit", 256)
    OPAQUE = AttrSpec("h196,underline", "default", 256)
    OUTER = AttrSpec("default", "#87afd7", 2**24, underline_color="#010203")

    def setUp(self) -> None:
        self.screen = urwid.display.raw.Screen()
        self.screen.set_terminal_properties(bright_is_bold=False, underline_styles=True)

    def test_layers_of_different_modes_at_each_depth(self) -> None:
        for colors, inner, opaque, entry_88 in (
            (1, "39;4;49", "39;4;49", "39;49"),
            (16, "91;4;58:5:0;100", "91;4;58:5:0;49", "36;49"),
            (88, "38;5;64;4;58:5:16;48;5;42", "38;5;64;4;58:5:16;49", "38;5;22;49"),
            (256, "38;5;196;4;58:5:16;48;5;110", "38;5;196;4;58:5:16;49", "38;5;32;49"),
            (2**24, "38;5;196;4;58:2::1:2:3;48;2;135;175;215", "38;5;196;4;58:2::1:2:3;49", "38;2;0;139;205;49"),
        ):
            canvas = runs_canvas(
                [
                    [
                        (urwid.LayeredAttr(self.INNER, self.OUTER), None, b"a"),
                        (urwid.LayeredAttr(self.OPAQUE, self.OUTER), None, b"b"),
                        (AttrSpec("h22", "default", 88), None, b"c"),
                    ],
                    [(None, None, b"   ")],
                ],
                3,
            )
            with self.subTest(colors=colors):
                self.screen.set_terminal_properties(colors=colors)
                output = draw(self.screen, canvas)
                self.assertIn(f"\x1b[0;{inner}ma\x1b[0;{opaque}mb\x1b[0;{entry_88}mc", output)

    def test_fbterm_draws_palette_entries(self) -> None:
        self.screen.term = "fbterm"
        self.screen.colors = 2**24
        canvas = runs_canvas([[(AttrSpec("#87afd7", "#010203", 2**24), None, b"a")]], 1)

        self.assertIn("\x1b[0;39;49m\x1b[1;110}\x1b[2;16}a", draw(self.screen, canvas))

    def test_a_depth_change_draws_the_same_canvas_again(self) -> None:
        canvas = runs_canvas([[(AttrSpec("#87afd7", "default", 2**24), None, b"a")]], 1)
        self.screen.colors = 2**24
        self.assertIn("\x1b[0;38;2;135;175;215;49ma", draw(self.screen, canvas))

        self.screen.colors = 256
        self.assertIn("\x1b[0;38;5;110;49ma", draw(self.screen, canvas))

        self.screen.set_terminal_properties(colors=88)
        self.assertIn("\x1b[0;38;5;42;49ma", draw(self.screen, canvas))

    def test_a_reply_that_raises_the_depth_draws_the_same_canvas_again(self) -> None:
        canvas = runs_canvas([[(AttrSpec("#87afd7", "default", 2**24), None, b"a")]], 1)
        self.screen._terminal_properties = dataclasses.replace(self.screen._terminal_properties, colors=256)
        self.assertIn("\x1b[0;38;5;110;49ma", draw(self.screen, canvas))

        self.screen._raise_terminal_properties(2**24, False)
        self.assertIn("\x1b[0;38;2;135;175;215;49ma", draw(self.screen, canvas))

    def test_palette_changes_draw_the_same_canvas_again(self) -> None:
        self.screen.colors = 256
        self.screen.register_palette([("entry", "inherit", "inherit", None, "#87afd7", "inherit"), ("alias", "entry")])
        canvas = runs_canvas([[("entry", None, b"a"), ("alias", None, b"b")], [(None, None, b"  ")]], 2)
        draw(self.screen, canvas)

        for name, change, expected in (
            (
                "entry",
                lambda: self.screen.register_palette_entry("entry", "inherit", "inherit", None, "h1"),
                "38;5;1;49ma",
            ),
            ("default entry", lambda: self.screen.register_palette_entry(None, "default", "dark blue"), "38;5;1;44ma"),
            ("alias", lambda: self.screen.register_palette([("alias", "entry2")]), "39;44mb"),
        ):
            with self.subTest(name):
                self.screen.register_palette_entry("entry2", "default", "inherit")
                change()
                self.assertIn(expected, draw(self.screen, canvas))


class TerminalPropertiesReadTest(unittest.TestCase):
    """The public read of the terminal properties a raw screen draws with."""

    def setUp(self) -> None:
        """Build a screen for a fixed TERM, with the host terminfo database out of reach."""
        self.enterContext(mock.patch.object(raw_detection, "_TERMINFO_SYSTEM_DIRS", ()))
        self.environ = {"TERM": "xterm-256color"}
        self.enterContext(mock.patch.dict(os.environ, self.environ, clear=True))
        self.screen = urwid.display.raw.Screen()

    def test_an_untouched_screen_has_what_the_environment_says(self) -> None:
        """A screen told nothing reads what TERM, its terminfo entry and the environment say."""
        self.assertEqual(detect_terminal_properties("xterm-256color", self.environ), self.screen.terminal_properties)

    def test_a_change_gives_a_new_value_and_keeps_the_old_one(self) -> None:
        """The application's changes are read, and a value read before a change keeps what it recorded."""
        for description, change, field, value in (
            ("set_terminal_properties()", lambda screen: screen.set_terminal_properties(colors=88), "colors", 88),
            ("an assigned field attribute", lambda screen: setattr(screen, "hyperlinks", True), "hyperlinks", True),
            (
                "a terminal reply",
                lambda screen: screen._raise_terminal_properties(None, True),  # pylint: disable=protected-access
                "underline_styles",
                True,
            ),
        ):
            with self.subTest(description):
                screen = urwid.display.raw.Screen()
                before = screen.terminal_properties
                recorded = dataclasses.asdict(before)

                change(screen)

                after = screen.terminal_properties
                self.assertEqual(value, getattr(after, field))
                self.assertIsNot(before, after)
                self.assertEqual(recorded, dataclasses.asdict(before))

    def test_text_written_with_it_has_the_colors_the_screen_draws(self) -> None:
        """canvas_to_ansi() given the screen's properties writes each run in the colors the screen draws it in."""
        canvas = runs_canvas([[(AttrSpec("#87afd7", "default", 2**24), None, b"a")]], 1)
        rendition = re.compile(r"\x1b\[0;[0-9;:]*ma")
        for colors in (16, 88, 256, 2**24):
            with self.subTest(colors=colors):
                self.screen.set_terminal_properties(colors=colors)
                drawn = rendition.findall(draw(self.screen, canvas))

                written = urwid.display.canvas_to_ansi(
                    canvas,
                    screen=self.screen,
                    properties=self.screen.terminal_properties,
                )

                self.assertEqual(1, len(drawn))
                self.assertEqual(drawn, rendition.findall(written))


class UnderlineStylesDetectionTest(unittest.TestCase):
    """Detecting underline styles and colors from the terminfo entry and the terminal's version reply."""

    def test_extended_names(self) -> None:
        """Read the names of the extended capabilities, and refuse an extended section that does not fit the entry."""
        entry = _terminfo_entry({"Smulx": b"\x1b[4:%p1%dm", "Setulc": b"\x1b[58:2::%p1%dm"})
        self.assertEqual(frozenset({"Smulx", "Setulc"}), _raw_display_base._parse_terminfo_extended_names(entry))
        self.assertEqual(frozenset(), _raw_display_base._parse_terminfo_extended_names(_terminfo_entry({})[:-10]))
        # cut after the extended header, before the string offsets it counts
        for data in (entry[:-3], entry[: len(_terminfo_entry({}))]):
            with self.subTest(len(data)), self.assertRaises(ValueError):
                _raw_display_base._parse_terminfo_extended_names(data)

    def test_terminal_version_replies(self) -> None:
        """Turn the styles on for a terminal's XTVERSION reply at or after its first release that draws them all."""
        for reply, expected in (
            ("VTE(7600)", True),
            ("VTE(6800)", False),
            ("Konsole 22.12.0", True),
            ("Konsole 22.08.3", False),
            ("WezTerm 20240203-110809-5046fc22", True),
            ("iTerm2 3.6.7", True),
            ("iTerm2 3.5.10", False),
            ("ghostty 1.2.0", True),
            # a pre-release counts as just before the release its numbers name
            ("ghostty 1.3.0-dev+0123abc", True),
            ("ghostty 1.0.0-dev+0123abc", False),
            ("xterm.js(6.1.0-beta.337)", True),
            # a missing part is a zero
            ("Konsole 22.12.0-rc1", False),
            ("foot(1.18)", True),
            ("mintty 3.7.8", True),
            ("Rio 0.2.33", True),
            ("Rio latest", False),
            ("foot(1.20.0)", True),
            ("foot(1.17.2)", False),
            ("xterm.js(6.1.0)", True),
            ("XTerm(407)", False),
            ("contour 0.6.1.7494", False),
            ("tmux 3.5a", False),
            ("tmux next-3.9", False),
            ("X.Org 7.7(407)", False),
            ("", False),
        ):
            with self.subTest(reply):
                self.assertIs(expected, raw_detection._underline_styles_from_version(reply))

    def test_detection(self) -> None:
        """Take the terminfo entry's Smulx or Setulc, and no terminal version from the environment."""
        smulx = _terminfo_entry({"Smulx": b"\x1b[4:%p1%dm"})
        plain = _terminfo_entry({"AX": b""})
        for label, term, environ, entry, expected in (
            ("Smulx in terminfo", "xterm-256color", {}, smulx, True),
            ("no capability", "xterm-256color", {}, plain, False),
            ("no terminfo entry", "xterm-256color", {}, None, False),
            ("malformed extended section", "xterm-256color", {}, smulx[:-3], False),
            # a terminal started from inside another one inherits these, so only the terminal's own reply counts
            ("VTE_VERSION", "rxvt-unicode", {"VTE_VERSION": "8400"}, plain, False),
            ("KONSOLE_VERSION", "xterm-256color", {"KONSOLE_VERSION": "251203"}, plain, False),
            (
                "TERM_PROGRAM",
                "xterm-256color",
                {"TERM_PROGRAM": "ghostty", "TERM_PROGRAM_VERSION": "1.1.3"},
                plain,
                False,
            ),
            ("LC_TERMINAL", "xterm-256color", {"LC_TERMINAL": "iTerm2", "LC_TERMINAL_VERSION": "3.6.8"}, plain, False),
            ("tmux with Smulx", "tmux-256color", {"VTE_VERSION": "8400"}, smulx, True),
        ):
            with self.subTest(label), mock.patch.object(raw_detection, "_terminfo_entry", return_value=entry):
                self.assertIs(
                    expected, detect_terminal_properties(term, environ, windows_version=(0, 0, 0)).underline_styles
                )
