# Urwid raw display module
#    Copyright (C) 2004-2009  Ian Ward
#
#    This library is free software; you can redistribute it and/or
#    modify it under the terms of the GNU Lesser General Public
#    License as published by the Free Software Foundation; either
#    version 2.1 of the License, or (at your option) any later version.
#
#    This library is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
#    Lesser General Public License for more details.
#
#    You should have received a copy of the GNU Lesser General Public
#    License along with this library; if not, write to the Free Software
#    Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
#
# Urwid web site: https://urwid.org/


"""Mode negotiation, terminal reports, the window title and the clipboard of the raw display :class:`Screen`."""

from __future__ import annotations

import base64
import os
import re
import time
import typing

from urwid import canvas, util
from urwid.display import escape
from urwid.display._raw_display_base._attributes import _AttributesScreen
from urwid.display._raw_display_base._base import (
    _ORIGIN_REQUEST_COLUMN,
    _ORIGIN_REQUEST_COLUMNS,
    _ORIGIN_REQUEST_KEPT,
    _ORIGIN_REQUEST_TIMEOUT,
    _ORIGIN_REQUESTS_LOST,
    _ColorProbe,
    _MousePixels,
    _OriginRequestState,
)
from urwid.display._raw_display_base._detection import (
    _PROBE_RGB,
    _QUERIED_CAPABILITIES,
    _colors_from_rendition,
    _colors_from_version,
    _is_linux_console,
    _properties_from_capabilities,
    _rejects_osc,
    _term_families,
    _underline_styles_from_version,
)
from urwid.display.common import (
    AttrSpec,
)
from urwid.display.common._mouse_event import PixelMouseEvent
from urwid.display.common._screen import HANG_UP_ERRNOS
from urwid.display.escape import _checked_progress

if typing.TYPE_CHECKING:
    from collections.abc import Hashable, Mapping

    from urwid.canvas import CursorShape
    from urwid.display.escape._sequences import ProgressState

    _MouseInput = tuple[str, int, int, int]
    _CursorPosition = tuple[typing.Literal["cursor position"], int, int]
    _PrivateModeReport = tuple[typing.Literal["private mode report"], str, int]
    _KeyboardProtocolReport = tuple[typing.Literal["keyboard protocol report"], int]
    _ModifyKeysReport = tuple[typing.Literal["modify keys report"], int, int | None]
    _DeviceAttributesReport = tuple[typing.Literal["device attributes"], tuple[int, ...]]
    _TerminalVersionReport = tuple[typing.Literal["terminal version"], str]
    _TerminalCapabilitiesReport = tuple[typing.Literal["terminal capabilities"], tuple[tuple[str, str | None], ...]]
    _DefaultColorReport = tuple[typing.Literal["default color"], int, str]
    _SettingReport = tuple[typing.Literal["setting report"], bool, str]
    _NotificationReport = tuple[typing.Literal["notification report"], str]
    _ColorSchemeReport = tuple[typing.Literal["color scheme"], typing.Literal["dark", "light"]]
    _TerminalReport = (
        _PrivateModeReport
        | _KeyboardProtocolReport
        | _ModifyKeysReport
        | _DeviceAttributesReport
        | _ColorSchemeReport
        | _TerminalVersionReport
        | _TerminalCapabilitiesReport
        | _DefaultColorReport
        | _SettingReport
        | _NotificationReport
    )
    _WindowSizeReport = tuple[typing.Literal["window size report"], int, int]
    _TextAreaReport = tuple[typing.Literal["text area report"], int, int]
    _DecodedInput = list[str | _MouseInput | _CursorPosition | _ColorSchemeReport]


# the DECRPM states of a mode that is set: set (1) and permanently set (3)
_DECRQM_SET_VALUES: typing.Final = frozenset((escape.ModeReportState.SET, escape.ModeReportState.PERMANENTLY_SET))
# the background the rendition probe sets, in the colon form a terminal that does not know ignores as a whole
_PROBE_BACKGROUND: typing.Final = f"{escape.CSI}48:2::{':'.join(map(str, _PROBE_RGB))}m"


# C0 and C1 control characters and DEL: in a window title, BEL, ESC or ST would end the title and start a sequence
_TITLE_CONTROLS = re.compile("[\x00-\x1f\x7f-\x9f]")
# OSC 9 text that ConEmu and the terminals following it read as a subcommand, such as 9;4 for the progress
_OSC9_SUBCOMMAND = re.compile(r"\d+;")
# the sequence that removes the progress set_progress() showed
_PROGRESS_REMOVE: typing.Final = f"{escape.SET_PROGRESS}0;0{escape.ST}"
# DECSCUSR 0: the terminal's own cursor shape again
_CURSOR_SHAPE_RESET: typing.Final = f"{escape.CSI}0 q"
# the DECSCUSR number of each cursor shape
_DECSCUSR_NUMBERS: typing.Final = {shape: number for number, shape in enumerate(canvas.CURSOR_SHAPES, start=1)}
# C0 and C1 control characters and DEL, except tab and line feed:
# in printed lines they would move the cursor or start a sequence
_PRINTED_CONTROLS = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f]")
# bytes a terminal reading 8-bit controls takes as C1 controls, such as 0x9c (ST) and 0x9b (CSI)
_C1_BYTES = re.compile(rb"[\x80-\x9f]")


def _without_c1_bytes(text: str, encoding: str) -> str:
    """Return *text* with ``?`` for each character that *encoding* writes as a C1 control byte, in narrow mode.

    In a single-byte encoding such as cp1251, a printable character such as U+203A is written as 0x9b, which a
    terminal reading 8-bit controls takes as CSI. In the other encoding modes *text* is returned unchanged:
    a terminal decoding a multi-byte encoding reads such bytes as part of a character.
    """
    if util.get_encoding_mode() != "narrow":
        return text
    return "".join("?" if _C1_BYTES.search(char.encode(encoding, "replace")) else char for char in text)


class _ModesScreen(_AttributesScreen):  # pylint: disable=abstract-method  # a platform screen completes it
    """Negotiate the modes of the terminal of a raw display :class:`Screen`, and set its title and clipboard."""

    __slots__ = ()

    def set_mouse_tracking(self, enable: bool = True) -> None:
        """
        Enable (or disable) mouse tracking.

        After calling this function get_input will include mouse click events along with keystrokes.
        """
        if enable == self._mouse_tracking_enabled:
            return

        self._mouse_tracking(enable)

    def _mouse_tracking(self, enable: bool) -> None:
        """Write the mouse tracking escape sequences and track `_mouse_tracking_enabled`.

        A no-op when *enable* is True but mouse reporting was detected unsupported -- there is
        nothing to enable, and the tracked state has to agree.
        """
        if enable and self.modes.mouse_reporting is False:
            self._mouse_tracking_enabled = False
            return
        if enable:
            self.write(escape.MOUSE_TRACKING_ON)
            self._mouse_tracking_enabled = True
            self._enable_mouse_pixels()
            return
        sequence = escape.MOUSE_TRACKING_OFF
        if self._mouse_pixels is not _MousePixels.OFF:
            sequence = escape.PrivateMode.MOUSE_SGR_PIXEL_MODE.disable_seq + sequence
        # before the write: a write that fails part way may still have turned the mode off
        self._mouse_pixels = _MousePixels.OFF
        self.write(sequence)
        self._mouse_tracking_enabled = False

    def _enable_mouse_pixels(self) -> None:
        """Turn on the mouse reports in pixels while the mouse is tracked, when the application asked for them.

        Mode 1016 is set after mode 1006, as a terminal without it would otherwise send X10 reports.
        It is set only when the terminal reported both modes as recognised, and the cell size is known.
        A cell size that only the reply to the text area query gives turns it on when that reply comes.
        A DECRQM query follows it: the reports before its reply carry cells, and those after it pixels.
        The caller flushes the output.
        """
        if not (
            self._mouse_pixels_requested
            and self._mouse_tracking_enabled
            and self._mouse_pixels is _MousePixels.OFF
            and self.modes.mouse_sgr_pixel_mode
            and self.modes.mouse_sgr_mode is not False
            and self.cell_size is not None
        ):
            return
        mode = escape.PrivateMode.MOUSE_SGR_PIXEL_MODE
        # before the write: a write that fails part way may still have turned the mode on
        self._mouse_pixels = _MousePixels.CONFIRMING
        self.write(mode.enable_seq + mode.query)

    # TermModes field -> the sequence that enables it, once confirmed supported from a sentinel.
    _PRIVATE_MODE_ENABLE_SEQUENCE: typing.ClassVar[Mapping[str, str]] = {
        "bracketed_paste": escape.PrivateMode.BRACKETED_PASTE.enable_seq,
        "focus_reporting": escape.PrivateMode.FOCUS_REPORTING.enable_seq,
        # the terminal reports the scheme only when it changes, so the scheme it has now is asked for
        "color_scheme_reporting": escape.PrivateMode.COLOR_SCHEME_REPORTING.enable_seq + escape.REPORT_COLOR_SCHEME,
    }

    def _detect_terminal_modes(self) -> None:
        """Send DECRQM queries for the private modes still at their sentinel; does not wait for a reply.

        Replies are recognized later, during normal `parse_input()`
        (see `escape.KeyqueueTrie.read_private_mode_report`, `_apply_terminal_reports()`).
        With ``extended_keys``, the kitty keyboard protocol and modifyOtherKeys are queried as well, once.
        Until the terminal has answered them, the terminal's version (XTVERSION), its colour and underline style
        capabilities (XTGETTCAP) and its default foreground and background colours (OSC 10 and OSC 11) are queried as
        well, unless the application set both properties itself or the terminal is the Linux console.

        Each call starts a run of the screen: the rendition probe may be sent again, unless an earlier reply to it
        confirmed the colour count, and the rendition and the alternate screen report of an earlier run are forgotten.
        """
        self._color_probe = _ColorProbe.FINISHED if self._colors_confirmed else _ColorProbe.UNSENT
        self._alternate_buffer_reported = False
        self._rendition = None
        self._default_colors_startup_query = False
        # the terminal may have been resized, or its font changed, while the screen was stopped
        self._text_area_asked_for = None
        self._reported_cell_size = None
        self._text_area_check = True
        if not self._is_real_terminal():
            return

        modes = [
            escape.PrivateMode.SYNCHRONIZED_OUTPUT,
            escape.PrivateMode.GRAPHEME_CLUSTERING,
            escape.PrivateMode.ALTERNATE_SCREEN_BUFFER,
            escape.PrivateMode.MOUSE_REPORTING,
            escape.PrivateMode.MOUSE_SGR_MODE,
        ]
        if self.modes.bracketed_paste is None:
            modes.append(escape.PrivateMode.BRACKETED_PASTE)
        if self.modes.focus_reporting is None:
            modes.append(escape.PrivateMode.FOCUS_REPORTING)
        if self.modes.color_scheme_reporting is None:
            modes.append(escape.PrivateMode.COLOR_SCHEME_REPORTING)
        if self.modes.in_band_resize is None:
            modes.append(escape.PrivateMode.IN_BAND_RESIZE)
        if self._mouse_pixels_requested and self.modes.mouse_sgr_pixel_mode is None:
            modes.append(escape.PrivateMode.MOUSE_SGR_PIXEL_MODE)
        if self.modes.alternate_scroll is not None and self._alternate_scroll_reported is None:
            modes.append(escape.PrivateMode.ALTERNATE_SCROLL)

        # a late reply to a query of an earlier start describes the same terminal, so it may answer the new query
        self._mode_queries_pending = set(modes)
        queries = "".join(mode.query for mode in modes)
        # A terminal ignores a query it does not know, and answers Primary DA in the order it reads the queries,
        # so a query that has no reply by the time the Primary DA reply arrives is one the terminal does not answer.
        ends_with_device_attributes = False
        if self.extended_keys and self.modes.kitty_keyboard is None and not self._keyboard_query_pending:
            queries += escape.KITTY_KEYBOARD_QUERY + escape.MODIFY_OTHER_KEYS_QUERY
            self._keyboard_query_pending = True
            ends_with_device_attributes = True
        # the Linux console answers neither query, and nothing it draws depends on them
        if (
            not (self._capabilities_answered or self._capability_query_pending)
            and not self._properties_set.issuperset(("colors", "underline_styles"))
            and not _is_linux_console(self.term)
        ):
            queries += escape.REPORT_DEFAULT_COLORS + escape.REPORT_TERMINAL_VERSION + escape.REPORT_NOTIFICATIONS
            queries += "".join(escape.request_capability(name) for name in _QUERIED_CAPABILITIES)
            self._capability_query_pending = True
            self._default_colors_startup_query = True
            ends_with_device_attributes = True
        if ends_with_device_attributes:
            queries += escape.REPORT_DEVICE_ATTRIBUTES
        self.write(queries)
        self.flush()

    def _write_alternate_scroll(self, *, restore: bool) -> None:
        """Set the alternate scroll mode the screen asked for, or with *restore* the state the terminal reported.

        Nothing is written when the screen leaves the mode to the terminal,
        and nothing is set back when the screen did not set the mode, such as after a start that failed before it,
        or when the terminal reported no state, also when its reply was not read yet: the mode then stays as the screen
        set it, rather than a guess replacing the user's own setting.
        The caller flushes the output.
        """
        if self.modes.alternate_scroll is None or (restore and not self._alternate_scroll_written):
            return
        if restore:
            sequence = self._alternate_scroll_restore_sequence()
            self._alternate_scroll_written = False
            if sequence:
                self.write(sequence)
            return
        self._alternate_scroll_written = True
        mode = escape.PrivateMode.ALTERNATE_SCROLL
        self.write(mode.enable_seq if self.modes.alternate_scroll else mode.disable_seq)

    def _alternate_scroll_restore_sequence(self) -> str:
        """Return what sets the alternate scroll mode back to the state the terminal reported.

        :returns: the sequence, or ``""`` when there is nothing to set back, as :meth:`_write_alternate_scroll` says.
        """
        if (
            self.modes.alternate_scroll is None
            or not self._alternate_scroll_written
            or self._alternate_scroll_reported is None
        ):
            return ""
        mode = escape.PrivateMode.ALTERNATE_SCROLL
        return mode.enable_seq if self._alternate_scroll_reported else mode.disable_seq

    def _in_band_resize_restore_sequence(self) -> str:
        """Return what switches the in-band resize notifications off, ``""`` while the screen has them off."""
        return escape.PrivateMode.IN_BAND_RESIZE.disable_seq if self._in_band_resize else ""

    def _set_in_band_resize(self, enable: bool) -> None:
        """Switch the terminal's in-band resize notifications (DEC private mode 2048) on or off.

        `_in_band_resize` follows the mode, so the reports count exactly while this screen has it on.
        The caller flushes the output.
        """
        mode = escape.PrivateMode.IN_BAND_RESIZE
        # before the write, which can fail on a terminal that hung up, so a stop still counts no report after it
        self._in_band_resize = enable
        self.write(mode.enable_seq if enable else mode.disable_seq)

    def _cols_rows_before_report(self) -> tuple[int, int] | None:
        """Return the size a window size report is compared with, to tell whether it changes the size.

        It is the size the application last read, rather than the system's,
        which the terminal set before it sent the report.

        :returns: the size, or None when none is known yet, so that any report changes it.
        """
        return self._last_cols_rows

    def _apply_window_size_reports(
        self,
        decoded_codes: list[str | _MouseInput | _CursorPosition | _WindowSizeReport | _ColorSchemeReport],
    ) -> _DecodedInput:
        """Replace the window size reports among *decoded_codes* with ``"window resize"`` at their place among the keys.

        A report counts only on a screen whose input carries such reports, see `_in_band_resize`.
        Elsewhere it is dropped, so input that only looks like one cannot cause a redraw.
        A report that counts:

        - becomes the size `get_cols_rows()` returns;
        - is a resize only when its size differs from the one the application last read,
          so the report a terminal sends when the mode is turned on, or after a ``SIGWINCH`` already reported,
          does not redraw the screen again;
        - is merged with an adjacent resize.

        A ``SIGWINCH`` still pending is reported on its own:
        it can come from a later change that sends no report, such as a session attached to another terminal.
        """
        logger = self.logger.getChild("terminal_reports")
        filtered: _DecodedInput = []
        for item in decoded_codes:
            match item:
                case ("window size report", int() as cols, int() as rows) if self._in_band_resize:
                    resized = self._cols_rows_before_report() != (cols, rows)
                    self._reported_cols_rows = cols, rows
                    if not resized:
                        continue
                    self.screen_buf = None
                    self._text_area_check = True
                    # adjacent resizes are one, as the resize flag merges them, so get_input can throttle them
                    if filtered[-1:] != ["window resize"]:
                        filtered.append("window resize")
                case ("window size report", *_):
                    logger.debug(f"Dropped a window size report this screen did not send: {item!r}")
                case _:
                    filtered.append(item)
        self._send_text_area_query()
        return filtered

    def _apply_terminal_reports(
        self,
        decoded_codes: list[
            str | _MouseInput | _CursorPosition | _TerminalReport | _WindowSizeReport | _TextAreaReport
        ],
    ) -> list[str | _MouseInput | _CursorPosition | _WindowSizeReport | _ColorSchemeReport]:
        """Apply the query replies among *decoded_codes* to the modes and terminal properties, and strip them out.

        A reply counts only as the answer to a query urwid sent and has no answer for yet.
        Any other reply is dropped without effect, so input that only looks like a reply cannot change the modes.

        - A private mode report counts once for each mode queried.
        - A keyboard protocol reply counts between the keyboard protocol queries and the Primary DA reply sent
          after them.
        - A terminal version or capabilities reply counts the same way after the capability queries.
          So does the reply to the query of kitty's desktop notifications, see :meth:`notify`.
          It only raises the colour count and turns the underline styles on, see `_raise_terminal_properties()`.
        - A default colour reply counts the same way, and sets `terminal_default_colors`.
          It also counts after the default colour query a colour scheme report sends, until its Primary DA reply.
        - A colour scheme report stays in the input while the screen has mode 2031 on,
          and the default colours are asked for again, see `_send_default_color_query()`.
          The first report of a run is the answer to the start's question, and needs no new query
          when the start of the run asked for the default colours.
        - A DECRPSS reply counts while the rendition probe waits for its Primary DA reply,
          and sets the colour count it confirms.
        - A text area size reply counts while the text area query waits for its Primary DA reply,
          and sets the cell size, see `_send_text_area_query()`.
        - The DECRPM reply for mode 1016 that follows turning the mode on ends the mouse reports in cells.
          The mouse reports after it carry pixels, and become :class:`~urwid.display.PixelMouseEvent` items.

        The rendition probe is sent once the whole of *decoded_codes* is applied, when it can be, see
        `_send_color_probe()`.
        The default colour query a colour scheme report asks for follows it, and then the text area query.
        """
        logger = self.logger.getChild("terminal_reports")
        filtered: list[str | _MouseInput | _CursorPosition | _WindowSizeReport | _ColorSchemeReport] = []
        reports: list[tuple[str, int]] = []
        # read once per call, and only for a mouse report in pixels
        cell_size: tuple[int, int] | None = None
        cols_rows = (0, 0)
        for item in decoded_codes:
            match item:
                case ("private mode report", escape.PrivateMode.MOUSE_SGR_PIXEL_MODE, int() as value) if (
                    self._mouse_pixels is _MousePixels.CONFIRMING
                ):
                    self._mouse_pixels = _MousePixels.ON if value in _DECRQM_SET_VALUES else _MousePixels.OFF
                case (str() as event, int() as button, int() as x, int() as y) if (
                    self._mouse_pixels is _MousePixels.ON and "mouse" in event
                ):
                    if cell_size is None:
                        if (cell_size := self.cell_size) is None:
                            logger.debug(f"Dropped a mouse report in pixels with no cell size known: {item!r}")
                            continue
                        cols_rows = self._read_cols_rows()
                    filtered.append(self._pixel_mouse_event(event, button, x, y, cell_size, cols_rows))
                case ("private mode report", escape.PrivateMode.ALTERNATE_SCROLL, int() as value) if (
                    escape.PrivateMode.ALTERNATE_SCROLL in self._mode_queries_pending
                ):
                    self._mode_queries_pending.discard(escape.PrivateMode.ALTERNATE_SCROLL)
                    # 0, not recognised, leaves nothing to set back
                    if value in escape.DECRQM_RECOGNIZED_VALUES:
                        self._alternate_scroll_reported = value in _DECRQM_SET_VALUES
                case ("private mode report", str() as mode, int() as value) if mode in self._mode_queries_pending:
                    self._mode_queries_pending.discard(mode)
                    reports.append((mode, value))
                    if mode == escape.PrivateMode.ALTERNATE_SCREEN_BUFFER:
                        self._alternate_buffer_reported = value in _DECRQM_SET_VALUES
                case ("private mode report", *_):
                    logger.debug(f"Dropped a reply to a query urwid has no answer pending for: {item!r}")
                case ("keyboard protocol report" | "modify keys report", *_) if not self._keyboard_query_pending:
                    logger.debug(f"Dropped a reply to a query urwid has no answer pending for: {item!r}")
                case ("terminal version" | "terminal capabilities" | "notification report", *_) if (
                    not self._capability_query_pending
                ):
                    logger.debug(f"Dropped a reply to a query urwid has no answer pending for: {item!r}")
                case ("default color", *_) if not (self._capability_query_pending or self._default_color_query_pending):
                    logger.debug(f"Dropped a reply to a query urwid has no answer pending for: {item!r}")
                case ("device attributes", *_) if not (
                    self._keyboard_query_pending
                    or self._capability_query_pending
                    or self._default_color_query_pending
                    or self._text_area_query_pending
                    or self._color_probe is _ColorProbe.PENDING
                ):
                    logger.debug(f"Dropped a reply to a query urwid has no answer pending for: {item!r}")
                case ("color scheme", *_) if not self.modes.color_scheme_reporting:
                    logger.debug(f"Dropped a colour scheme report this screen did not ask for: {item!r}")
                case ("color scheme", *_):
                    filtered.append(item)
                    if self._default_colors_startup_query:
                        # the answer to the start's question; a change between the startup replies and it is missed
                        self._default_colors_startup_query = False
                    else:
                        self._default_colors_stale = True
                case ("text area report", *_) if not self._text_area_query_pending:
                    logger.debug(f"Dropped a reply to a query urwid has no answer pending for: {item!r}")
                case ("text area report", int() as width, int() as height):
                    self._set_reported_cell_size(width, height)
                case ("setting report", *_) if self._color_probe is not _ColorProbe.PENDING:
                    logger.debug(f"Dropped a reply to a query urwid has no answer pending for: {item!r}")
                case ("setting report", bool() as valid, str() as setting):
                    if valid and (colors := _colors_from_rendition(setting)) is not None:
                        self._raise_terminal_properties(colors, False, confirmed=True)
                case ("notification report", str() as metadata):
                    # Konsole 25.12 answers in a form of its own, so only the query's answer is looked for
                    if "p=?" in metadata:
                        self._notification_sequence = "osc99"
                case ("terminal version", str() as version):
                    self._notification_through_tmux = version.startswith("tmux ")
                    if version.startswith("iTerm2") and self._notification_sequence == "osc777":
                        self._notification_sequence = "osc9"
                    self._raise_terminal_properties(
                        _colors_from_version(version),
                        _underline_styles_from_version(version),
                    )
                case ("terminal capabilities", capabilities):
                    self._raise_terminal_properties(*_properties_from_capabilities(capabilities))
                case ("default color", number, color):
                    self._terminal_default_colors[number] = color
                case ("keyboard protocol report", _flags):
                    self.modes.kitty_keyboard = True
                case ("modify keys report", escape.MODIFY_OTHER_KEYS_RESOURCE, value):
                    self.modes.modify_other_keys = True
                    self._modify_other_keys_reported = value
                case ("modify keys report", *_):
                    pass  # another key modifier resource, which urwid did not query
                case ("device attributes", _attributes) if self._text_area_query_pending:
                    # the text area query is sent only while no other query waits for its Primary DA reply
                    self._text_area_query_pending = False
                case ("device attributes", _attributes) if self._default_color_query_pending:
                    # the default colour query is sent only while no other query waits for its Primary DA reply
                    self._default_color_query_pending = False
                case ("device attributes", _attributes):
                    # the Primary DA reply that ends the answers to the queries sent before it;
                    # the probe is sent after the startup reply was read, so a reply with no startup query pending is
                    # the probe's own
                    if not (self._capability_query_pending or self._keyboard_query_pending):
                        self._color_probe = _ColorProbe.FINISHED
                    if self._capability_query_pending:
                        self._capability_query_pending = False
                        self._capabilities_answered = True
                    if self._keyboard_query_pending:
                        self._keyboard_query_pending = False
                        self.modes.kitty_keyboard = bool(self.modes.kitty_keyboard)
                        self.modes.modify_other_keys = bool(self.modes.modify_other_keys)
                        self._enable_keyboard_protocol()
                case _:
                    filtered.append(item)

        if reports:
            newly_supported = self.modes.set_from_codes(*reports)
            enable = [code for field in newly_supported if (code := self._PRIVATE_MODE_ENABLE_SEQUENCE.get(field, ""))]
            # a stopped screen turns the mode on at its next start, from self.modes
            enable_in_band_resize = "in_band_resize" in newly_supported and self._started
            if enable:
                self.write("".join(enable))
            if enable_in_band_resize:
                self._set_in_band_resize(True)
            enable_mouse_pixels = "mouse_sgr_pixel_mode" in newly_supported and self._started
            if enable_mouse_pixels:
                self._enable_mouse_pixels()
            if enable or enable_in_band_resize or enable_mouse_pixels:
                self.flush()

        self._send_color_probe()
        self._send_default_color_query()
        self._send_text_area_query()
        return filtered

    def _pixel_mouse_event(
        self,
        event: str,
        button: int,
        x: int,
        y: int,
        cell_size: tuple[int, int],
        cols_rows: tuple[int, int],
    ) -> PixelMouseEvent:
        """Return the mouse event at the cell that holds pixel (*x*, *y*), with the pixel's offset inside that cell.

        *x* and *y* count from 0, as the decoder made them from xterm's pixels, which count from 1.
        A pixel past the last of the *cols_rows* columns or rows, such as in the window's padding, is in the last cell.
        """
        width, height = cell_size
        cols, rows = cols_rows
        # kitty 0.45 counts its pixels from 0, which the decoder makes -1
        x, y = max(x, 0), max(y, 0)
        col, row = max(min(x // width, cols - 1), 0), max(min(y // height, rows - 1), 0)
        offset = min(x - col * width, width - 1), min(y - row * height, height - 1)
        return PixelMouseEvent(event, button, col, row, pixel_offset=offset)

    def _set_reported_cell_size(self, width: int, height: int) -> None:
        """Take the cell size from a reply to the text area query, which gives *width* and *height* in pixels.

        The reply answers for the size in columns and rows the query was sent at.
        It is dropped when the terminal has another size now, as a resize may have come before the terminal read the
        query; the check after that resize asks again.
        No cell size is taken from fewer pixels than cells, such as the 0 by 0 of a terminal that does not know them,
        nor for a terminal of 0 columns or rows.
        """
        if self._text_area_asked_for is None or self._read_cols_rows() != self._text_area_asked_for:
            return
        cols, rows = self._text_area_asked_for
        if cols and rows and width >= cols and height >= rows:
            self._reported_cell_size = width // cols, height // rows
            if self._mouse_pixels is _MousePixels.OFF and self._mouse_tracking_enabled:
                self._enable_mouse_pixels()
                self.flush()

    def _send_text_area_query(self) -> None:
        """Ask the terminal for the size of its text area in pixels.

        It is asked once for each size, and only where nothing else gives the cell size.
        The size is checked with the input after the start, and after each resize, see `_text_area_check`.
        A font change that keeps the columns and rows is not asked about.
        The query is sent only when all of these hold:

        - the screen runs, and its size differs from the one asked for last;
        - the system's terminal size has no pixels, see `cell_size`;
        - no other query waits for its Primary DA reply, as this one ends with a Primary DA request;
        - the terminal is not the Linux console, which is never queried.

        :raises OSError: the terminal could not be written to.
        """
        if not (self._text_area_check and self._started):
            return
        if (
            self._capability_query_pending
            or self._keyboard_query_pending
            or self._default_color_query_pending
            or self._text_area_query_pending
            or self._color_probe is _ColorProbe.PENDING
        ):
            # checked again with the input that ends the query waiting
            return
        self._text_area_check = False
        if _is_linux_console(self.term) or not self._is_real_terminal() or self._system_cell_size() is not None:
            return
        cols_rows = self._read_cols_rows()
        if cols_rows == self._text_area_asked_for:
            return
        # before the write: a write that fails part way may still have sent the query
        self._text_area_asked_for = cols_rows
        self._text_area_query_pending = True
        self.write(escape.REPORT_TEXT_AREA_SIZE + escape.REPORT_DEVICE_ATTRIBUTES)
        self.flush()

    def _send_default_color_query(self) -> None:
        """Ask for the default colours again after a colour scheme report, which says they changed.

        The query ends with a Primary DA request, so it is sent only while no other query waits for that reply,
        and later otherwise.
        The replies update `terminal_default_colors`.

        :raises OSError: the terminal could not be written to.
        """
        if not (self._default_colors_stale and self._started) or _is_linux_console(self.term):
            return
        if (
            self._capability_query_pending
            or self._keyboard_query_pending
            or self._default_color_query_pending
            or self._text_area_query_pending
            or self._color_probe is _ColorProbe.PENDING
        ):
            return
        # before the write: a write that fails part way may still have sent the query
        self._default_colors_stale = False
        self._default_color_query_pending = True
        self.write(escape.REPORT_DEFAULT_COLORS + escape.REPORT_DEVICE_ATTRIBUTES)
        self.flush()

    def _send_color_probe(self) -> None:
        """Ask the terminal how it stores a 24-bit background, once per run, when nothing else decides the colours.

        The probe sets a background, asks for the rendition with DECRQSS and for Primary DA, and then writes the SGR
        sequence the last frame left the terminal in, so the terminal is back in the rendition it was in.
        It is sent only when all of these hold:

        - it was not sent in this run, and no reply to it confirmed the colour count before;
        - the terminal reported, in this run, that the alternate screen the screen switched to is set,
          so a terminal that ignores the switch does not get the probe on its normal screen;
        - neither the application nor the environment decided the colour count;
        - the Primary DA replies of the startup queries, of the default colour query a colour scheme report sends and
          of the text area query were read, so the next one is the probe's;
        - the rendition a frame left is known;
        - the terminal is not the Linux console, which is never queried.

        :raises OSError: the terminal could not be written to; the probe is not sent again in this run.
        """
        if self._color_probe is not _ColorProbe.UNSENT or self._rendition is None or _is_linux_console(self.term):
            return
        if not (self._alternate_buffer_reported and self._alternate_buffer and self._started):
            return
        colors_decided = "colors" in self._properties_set or self._colors_from_environment
        if (
            colors_decided
            or self._capability_query_pending
            or self._keyboard_query_pending
            or self._default_color_query_pending
            or self._text_area_query_pending
        ):
            return
        # before the write: a write that fails part way may still have sent it
        self._color_probe = _ColorProbe.PENDING
        self.write(
            f"{_PROBE_BACKGROUND}{escape.REQUEST_RENDITION}{escape.CSI}49m"
            f"{escape.REPORT_DEVICE_ATTRIBUTES}{self._rendition}"
        )
        self.flush()

    def _enable_keyboard_protocol(self) -> None:
        """Turn on the keyboard protocol the terminal answered for, preferring kitty's to modifyOtherKeys.

        Only for ``extended_keys``, and once per start of the screen: the kitty flags are pushed on the stack of the
        screen in use, so they are popped before the alternate screen is left (see `_disable_keyboard_protocol()`).
        """
        if not self.extended_keys or not self._started or self._keyboard_protocol_enabled is not None:
            return
        if self.modes.kitty_keyboard:
            self.write(escape.KITTY_KEYBOARD_PUSH)
            self._keyboard_protocol_enabled = "kitty"
        elif self.modes.modify_other_keys:
            self.write(escape.MODIFY_OTHER_KEYS_ON)
            self._keyboard_protocol_enabled = "modify other keys"
        else:
            return
        self.flush()

    def _disable_keyboard_protocol(self) -> None:
        """Restore the keyboard protocol state `_enable_keyboard_protocol()` changed, as the screen stops.

        Replies not read by then can be lost, as a POSIX stop discards the pending input, so queries still waiting for
        them, the capability queries included, are sent again on the next start.
        The rendition probe ends with the run, and a reply to it that arrives later is dropped.
        """
        sequence = self._keyboard_protocol_restore_sequence()
        # before the write, as for the title: a stop that is interrupted and run again must not pop the flags twice
        self._keyboard_protocol_enabled = None
        if sequence:
            self.write(sequence)
        self._keyboard_query_pending = False
        self._capability_query_pending = False
        self._default_color_query_pending = False
        self._default_colors_stale = False
        self._text_area_query_pending = False
        self._color_probe = _ColorProbe.FINISHED

    def _keyboard_protocol_restore_sequence(self) -> str:
        """Return what restores the keyboard protocol state the screen changed, ``""`` when it changed none."""
        if self._keyboard_protocol_enabled == "kitty":
            return escape.KITTY_KEYBOARD_POP
        if self._keyboard_protocol_enabled == "modify other keys":
            return escape.set_modify_other_keys(self._modify_other_keys_reported)
        return ""

    def _drop_past_end_mouse_events(self, codes: _DecodedInput) -> _DecodedInput:
        """Drop the mouse events at a position an X10 report cannot carry, when the terminal has no SGR reports.

        Without SGR reports every mouse report is in the X10 encoding, and xterm sends a column or row past its limit
        as a NUL byte. That byte decodes as the limit itself, so the event would arrive at a wrong position.
        A release is kept, since it ends a press or a drag the application tracks.
        """
        if self.modes.mouse_sgr_mode is not False:
            return codes
        return [
            code
            for code in codes
            if not (
                isinstance(code, tuple)
                and len(code) == 4
                and escape.MOUSE_X10_PAST_END in code[2:]
                # a release ends a press or a drag the application tracks, wherever it happens
                and not code[0].endswith("mouse release")
            )
        ]

    def _follow_frame_origin(self, *, restarted: bool, origin_limit: int) -> None:
        """Move the frame's known origin, and the limit of an awaited request, along with a frame just written.

        :param restarted: the frame starts again on the terminal's first row, after its visible rows were scrolled
            away; an awaited reply then describes rows that are gone.
        :param origin_limit: the highest terminal row the frame's first row can be on now: a frame that moved the
            cursor down past the terminal's last row scrolled the terminal, and its first row with it.
        """
        for request in self._origin_requests.values():
            if request.state is not _OriginRequestState.AWAITED:
                continue
            if restarted:
                request.state = _OriginRequestState.STALE
            else:
                request.limit = origin_limit if request.limit is None else min(request.limit, origin_limit)
        if restarted:
            self._frame_origin = 0
        if self._frame_origin is not None:
            self._frame_origin = min(self._frame_origin, origin_limit)

    def _forget_frame_origin(self) -> None:
        """Make the frame's first row unknown, after a change that moved the frame by rows the screen cannot count."""
        self._frame_origin = None
        for request in self._origin_requests.values():
            if request.state is _OriginRequestState.AWAITED:
                request.state = _OriginRequestState.STALE

    def _next_origin_request_column(self, cols: int) -> int | None:
        """Return the column (from 0) to send a cursor position request from, or None when none is to be sent.

        A request with no reply when its time is up counts as lost, also one that went stale before. Two are lost
        without counting:

        - One sent before a start, whose reply the stop and the start can have discarded.
        - One whose write failed, which may not have reached the terminal.

        A lost request is kept for a while, so that a late reply is taken and not passed on.
        While the screen asks no more, it is kept until its reply, so that a late reply makes the screen ask again.
        None is returned while an awaited request is pending, after too many requests were lost in a row,
        on a terminal narrower than 17 columns, and while every column a request can take is awaited.

        :param cols: the terminal's width.
        """
        now = time.monotonic()
        for request in self._origin_requests.values():
            if now - request.sent > _ORIGIN_REQUEST_TIMEOUT and request.state is not _OriginRequestState.LOST:
                # a request made stale before its time was up is lost all the same when no reply came
                request.state = _OriginRequestState.LOST
                self._origin_requests_lost += 1
        # kept while the screen asks no more, so that a late reply still shows that the terminal answers
        if self._origin_requests_lost < _ORIGIN_REQUESTS_LOST:
            for column, request in list(self._origin_requests.items()):
                if now - request.sent > _ORIGIN_REQUEST_KEPT:
                    del self._origin_requests[column]
        if self._origin_requests_lost >= _ORIGIN_REQUESTS_LOST or any(
            request.state is _OriginRequestState.AWAITED for request in self._origin_requests.values()
        ):
            return None
        count = min(_ORIGIN_REQUEST_COLUMNS, cols - _ORIGIN_REQUEST_COLUMN)
        for step in range(count):
            column = _ORIGIN_REQUEST_COLUMN + (self._origin_requests_sent + step) % count
            if column not in self._origin_requests:
                return column
        return None

    def _apply_frame_origin(self, codes: _DecodedInput) -> _DecodedInput:
        """Take the reply to the screen's own cursor position request, and put mouse events on frame rows.

        In the normal buffer the terminal reports mouse rows from its own first row, and the frame starts lower:

        - A reply to one of the screen's requests, a cursor position report in the column the request was sent from,
          is not passed on. Unless the request went stale, it sets the terminal row of the frame's first row.
          Any other cursor position report is passed on, so an application's own request is answered.
        - A mouse event gets its row counted from the frame's first row.
          It is dropped while that row is not known, and when it is above or below the frame,
          except for a release, which ends a press or a drag and is moved onto the frame's nearest row,
          or its first row while that row is not known.
        - A resize moves the frame by rows the screen cannot count, so the frame's first row is not known from the
          resize on: from its place in the input when the terminal reports it there, and from the first input read
          once the screen was told of it otherwise.

        In the alternate buffer only the replies are taken, since a run there can follow one in the normal buffer.
        """
        # the frame's last row, None on the alternate screen
        last_row = self._rows_used
        if last_row is None and not self._origin_requests:
            return codes
        if self._resized or self._resize_at_status_reply:
            self._forget_frame_origin()
        logger = self.logger.getChild("frame_origin")
        result: _DecodedInput = []
        for code in codes:
            match code:
                case ("cursor position", x, y) if x in self._origin_requests:
                    request = self._origin_requests.pop(x)
                    # the terminal answers, also when a reply comes late
                    self._origin_requests_lost = 0
                    if request.state is _OriginRequestState.AWAITED:
                        origin = y - request.row
                        self._frame_origin = origin if request.limit is None else min(origin, request.limit)
                case "window resize":
                    self._forget_frame_origin()
                    result.append(code)
                case (str() as event, int() as button, int() as x, int() as y) if last_row is not None:
                    row = None if self._frame_origin is None else y - self._frame_origin
                    if event.endswith("mouse release"):
                        row = 0 if row is None else min(max(row, 0), last_row)
                    if row is None or not 0 <= row <= last_row:
                        logger.debug(f"Dropped a mouse event outside the frame, or before its row is known: {code!r}")
                        continue
                    if isinstance(code, PixelMouseEvent):
                        result.append(PixelMouseEvent(event, button, x, row, pixel_offset=code.pixel_offset))
                    else:
                        result.append((event, button, x, row))
                case _:
                    result.append(code)
        return result

    def _stop_mouse_restore_buffer(self) -> None:
        """Stop mouse tracking and restore the screen."""
        # Keep the state the application requested: _start() restores it on a restart.
        mouse_tracking_requested = self._mouse_tracking_enabled
        try:
            self._mouse_tracking(False)
        finally:
            self._mouse_tracking_enabled = mouse_tracking_requested

        self.write(self._restore_buffer_sequence())
        self.flush()
        # a later start that fails before switching screens has no alternate screen to leave, and drew nothing
        self._alternate_buffer = False
        self._start_complete = False
        # leaving the alternate screen restores the G1 the terminal had before, and whatever runs before the next
        # start can reset the character sets, so G1 is designated again then
        self._setup_G1_done = False

    def stop_sequence(self) -> str:
        """Return the escape sequences :meth:`stop` would write now, without writing them.

        It serves a program that gives up waiting for the thread that runs the screen, and so writes the sequences
        to the terminal itself.
        The sequences restore what the screen changed: the modes it set, the keyboard protocol, the palette entries,
        the title on the terminal's title stack, the progress shown in the tab or the taskbar, the cursor shape and the
        alternate screen.
        They also show the cursor again.
        Nothing in the screen changes, so a later :meth:`stop` still writes them.
        The terminal settings (termios), the signal handlers and what the console API sets on Windows, such as a
        console title, are not part of them.

        .. warning::
            Call it only while the screen's thread is stopped or hangs, and does not go on with its stop.
            While that thread changes the screen, the result can mix states from before and after a change, and a
            stop it finishes writes the sequences again: the title and the kitty keyboard flags are stacks, so a
            second pop removes an entry the terminal had before the screen started.
            Bytes the screen wrote but did not flush yet are not part of the result.
            The screen's thread may have stopped inside a sequence, which a CAN control character (0x18) written before
            the result ends.

        :returns: the sequences, ``""`` while the screen has not changed the terminal.
        """
        if not self._started:
            return ""
        parts = []
        if self.modes.bracketed_paste:
            parts.append(escape.PrivateMode.BRACKETED_PASTE.disable_seq)
        if self.modes.focus_reporting:
            parts.append(escape.PrivateMode.FOCUS_REPORTING.disable_seq)
        if self.modes.color_scheme_reporting:
            parts.append(escape.PrivateMode.COLOR_SCHEME_REPORTING.disable_seq)
        parts.extend(
            (
                self._in_band_resize_restore_sequence(),
                self._alternate_scroll_restore_sequence(),
                # in the order of the stop:
                # the kitty keyboard flags are kept per screen, so before the alternate screen is left
                self._keyboard_protocol_restore_sequence(),
                # the Linux console's palette reset has no terminator, so the sequences after it end it
                self._palette_reset_sequence(),
            ),
        )
        if self._title_saved:
            parts.append(self._saved_title_sequence())
        if self._progress_shown:
            parts.append(_PROGRESS_REMOVE)
        if self._drawn_cursor_shape:
            parts.append(_CURSOR_SHAPE_RESET)
        if self._mouse_pixels is not _MousePixels.OFF:
            parts.append(escape.PrivateMode.MOUSE_SGR_PIXEL_MODE.disable_seq)
        parts.extend((escape.MOUSE_TRACKING_OFF, self._restore_buffer_sequence()))
        return "".join(parts)

    def _restore_buffer_sequence(self) -> str:
        """Return what resets the attributes, puts the cursor below the last frame, and shows the cursor.

        In the alternate buffer the cursor goes below the screen's last row, and the alternate screen is left.
        In the normal buffer it goes to the first column of the row below the frame's rows,
        so what is printed after the stop follows the frame;
        with ``erase_on_exit`` the frame is erased instead, as by :meth:`_erase_frame_sequence`.
        """
        move_cursor = ""
        # a start that failed drew nothing, so the cursor stays where it is
        if self._start_complete:
            if self._rows_used is None:
                if self.maxrow is not None:
                    move_cursor = escape.set_cursor_position(0, self.maxrow)
            elif self._erase_on_exit:
                move_cursor, _scrolled = self._erase_frame_sequence()
            elif self._frame_terminal_cols is not None:
                # a frame of this run was written; without one the cursor is still where the start found it
                # The frame uses the rows from 0 to _rows_used, and the cursor is on row _cy.
                # A frame shorter than the one before leaves the cursor below its rows, on the last row it erased.
                below = self._rows_used + 1 - self._cy
                move_cursor = escape.CURSOR_HOME_COL + ("\n" * below if below > 0 else escape.move_cursor_up(-below))
        if self._alternate_buffer:
            # Below the last frame first: the move lands on its last row and the line feed goes past it.
            # A terminal without an alternate screen drew the frames on its main screen and ignores the switch back,
            # and one with it scrolls only the alternate screen and restores the cursor saved by the switch.
            if move_cursor:
                move_cursor += "\n"
            move_cursor += escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.disable_seq
        # an application's own "U" run, or a partly written frame, can leave a hyperlink open
        close = escape.HYPERLINK_CLOSE if self._terminal_properties.hyperlinks else ""
        return close + self._attrspec_to_escape(AttrSpec("", "")) + escape.SI + move_cursor + escape.SHOW_CURSOR

    def _erase_frame_sequence(self) -> tuple[str, bool]:
        """Return what erases the frame of this run in the normal buffer and leaves the cursor on its first row.

        The cursor goes to the first column of the frame's first row, and everything from there to the end of the
        screen is erased, so whatever follows starts where the first frame did.
        A frame taller than the terminal has scrolled its first rows into the history, which no erase reaches.
        After the terminal's width changed, the visible rows are scrolled into the history instead, as by
        :meth:`_scroll_visible_rows_sequence`, and the cursor is left on the first row.

        :returns: the sequences, ``""`` when no frame of this run was written in the normal buffer,
            and whether they scroll the visible rows away.
        """
        if self._rows_used is None or self._frame_terminal_cols is None:
            return "", False
        # the width now, not a size report that may still be on its way, as for a frame;
        # an output whose size cannot be read leaves the size the frames were compared with
        size = self._system_cols_rows()
        cols, rows = size if size is not None and min(size) > 0 else self._read_cols_rows()
        if cols != self._frame_terminal_cols:
            return self._scroll_visible_rows_sequence(rows), True
        # The first row is erased on its own, and the rows below it from the second column.
        # An erase from the first column of the terminal's first row erases the whole screen,
        # which tmux copies into its history first (its option scroll-on-clear).
        return (
            escape.CURSOR_HOME_COL
            + escape.move_cursor_up(self._cy)
            + escape.ERASE_IN_LINE_RIGHT
            + escape.move_cursor_right(1)
            + escape.ERASE_IN_DISPLAY_BELOW
            + escape.CURSOR_HOME_COL
        ), False

    @staticmethod
    def _scroll_visible_rows_sequence(rows: int) -> str:
        """Return what scrolls the *rows* visible rows into the terminal's history and moves the cursor home.

        Terminals that wrap their rows again at a new width, such as kitty, tmux and VTE, move the frame's rows when
        the width changes, so the rows above the cursor are no longer known; this keeps them all, in the history.
        """
        return escape.set_cursor_position(0, rows - 1) + "\n" * rows + escape.CURSOR_HOME

    def erase_frame(self) -> None:
        """Erase the frame drawn in the normal buffer, and leave the cursor on its first row.

        What is written after it, by this program or by another one the terminal is handed to, starts where the
        frame did, and the next :meth:`draw_screen` draws the whole frame again below that.
        It does nothing in the alternate buffer, which the stop leaves, and while the screen is stopped.
        A frame taller than the terminal has scrolled its first rows into the history, which it does not erase.
        After a change of the terminal's width that no frame has been drawn at yet, the rows of the frame are no longer
        known, so every visible row is scrolled into the history instead, and the cursor is left on the first row.

        A hung-up terminal or a closed output pipe has nothing to erase, and the error is not raised,
        so a stop that follows still restores the terminal settings.

        :raises OSError: the terminal could not be written to, for another reason.
        """
        sequence, scrolled = self._erase_frame_sequence() if self._start_complete else ("", False)
        if not sequence:
            return
        # an erase fills with the current background on some terminals, so the attributes are reset first
        close = escape.HYPERLINK_CLOSE if self._terminal_properties.hyperlinks else ""
        # part of the erase may have reached the terminal, so the frame is drawn whole again either way
        self.screen_buf = None
        self._screen_buf_canvas = None
        self._rendition = None
        try:
            self.write(close + self._attrspec_to_escape(AttrSpec("", "")) + sequence)
            self.flush()
        except OSError as exc:
            # after another error the frame's rows are kept, as after a draw that failed,
            # and its first row is not known, since part of the erase may have moved it
            if exc.errno not in HANG_UP_ERRNOS:
                self._forget_frame_origin()
                raise
        # the next frame starts on the row the cursor is left on, as the first frame of a run does
        self._rows_used = 0
        self._cy = 0
        self._frame_terminal_cols = None
        if scrolled:
            # that row is the terminal's first one
            self._follow_frame_origin(restarted=True, origin_limit=0)

    def print_above(self, markup: str | bytes | tuple[Hashable, typing.Any] | list[typing.Any]) -> None:
        """Write text *markup* as lines above the frame drawn in the normal buffer, into the terminal's history.

        The frame is erased as by :meth:`erase_frame`, the lines are written where it started, each ended by a line
        feed, and the next :meth:`draw_screen` draws the whole frame again below them.
        As later output pushes them up, the lines scroll into the terminal's history and stay there after the stop.
        Lines longer than the terminal is wide are wrapped by the terminal.
        While the screen is stopped, the lines are written where the cursor is.

        The attributes of the markup are drawn with this screen's palette and colors.
        Control characters other than tab and line feed are written as ``?``, and so is a character that a single-byte
        encoding writes as a C1 control byte, so the text cannot move the cursor or send the terminal a sequence.
        Each line ends with the default attributes, so its line feed does not color the next row.

        It writes nothing while the screen draws on the alternate screen, which has no history to write into.
        The lines move the frame down, so mouse events wait for the next frame to learn its first row again.

        A hung-up terminal or a closed output pipe has nothing to show the lines on, and the error is not raised.

        :param markup: text markup, as :class:`~urwid.Text` takes it; bytes are in the target encoding.
        :raises TagMarkupException: *markup* is not valid text markup.
        :raises OSError: the terminal could not be written to, for another reason.
        """
        # pylint: disable-next=import-outside-toplevel  # the writers import the display base
        from urwid.display import _ansi

        if self._alternate_buffer:
            return
        text, attributes = util.decompose_tagmarkup(markup)
        encoding = util.get_encoding()
        # the runs of each line, so that each is written with its own reset before its line end;
        # bytes are cut into runs before they are decoded, since the run lengths count bytes
        lines: list[list[tuple[Hashable, str]]] = [[]]
        for attr, run in util.rle_segments(text, attributes):
            decoded = run.decode(encoding, "replace") if isinstance(run, bytes) else run
            first, *rest = _without_c1_bytes(_PRINTED_CONTROLS.sub("?", decoded), encoding).split("\n")
            if first:
                lines[-1].append((attr, first))
            lines.extend([(attr, part)] if part else [] for part in rest)
        if text.endswith(b"\n") if isinstance(text, bytes) else text.endswith("\n"):
            # a final line feed ends the last line rather than starting an empty one
            lines.pop()
        # the line ends are written as CR LF, since the terminal's output processing may be off
        output = "".join(
            f"{_ansi.markup_to_ansi(line, screen=self, properties=self._terminal_properties)}\r\n" for line in lines
        )
        self.erase_frame()
        # the lines move the frame down by a number of rows the terminal's wrapping decides
        self._forget_frame_origin()
        try:
            self.write(output)
            self.flush()
        except OSError as exc:
            if exc.errno not in HANG_UP_ERRNOS:
                raise

    def _forget_stop_state(self) -> None:
        """Clear the state the stop steps clear, for a stop whose output failed before they all ran.

        A later stop then writes nothing for the run that ended, and a later start begins as after a full stop.
        A step added to the stop clears its state here too.
        """
        self._in_band_resize = False
        self._alternate_scroll_written = False
        self._keyboard_protocol_enabled = None
        self._keyboard_query_pending = False
        self._capability_query_pending = False
        self._default_color_query_pending = False
        self._default_colors_stale = False
        self._text_area_query_pending = False
        self._color_probe = _ColorProbe.FINISHED
        self._mouse_pixels = _MousePixels.OFF
        self._modified_palette_entries.clear()
        self._title_saved = False
        self._progress_shown = False
        self._drawn_cursor_shape = 0
        self._alternate_buffer = False
        self._start_complete = False
        self._setup_G1_done = False

    def _stop_restore_palette(self) -> None:
        """Reset any palette entries modify_terminal_palette() changed this session.

        The entries go back to the terminal's default, not to what they were before the screen started.
        OSC 104 resets the changed entries only.
        The Linux console can only reset all 16 entries at once.
        Its reset sequence has no terminator, so a terminal that only claims ``TERM=linux`` reads it as an
        unterminated OSC string: call this before other escape sequences are written, which end that string.
        """
        if not self._modified_palette_entries:
            return
        if sequence := self._palette_reset_sequence():
            self.write(sequence)
            self.flush()
        self._modified_palette_entries.clear()

    def _palette_reset_sequence(self) -> str:
        """Return what resets the palette entries modify_terminal_palette() changed.

        :returns: the sequence, ``""`` when no entry changed or on fbterm, which has no reset.
        """
        # one read of the set: OSC 104 with no index would reset the whole palette
        entries = sorted(self._modified_palette_entries)
        if not entries:
            return ""
        if _is_linux_console(self.term):
            return escape.LINUX_RESET_PALETTE
        if self.term.lower() == "fbterm":
            # fbterm's palette-modification escape (used in modify_terminal_palette) has no
            # known reset counterpart, so there is nothing safe to send here.
            return ""
        return f"{escape.OSC}104;{';'.join(str(index) for index in entries)}{escape.ST}"

    def set_title(self, title: str | None) -> None:
        """Set the window title of the terminal.

        The title is shown while the screen runs.
        One set before :meth:`start` is shown when the screen starts.
        Each start saves the title the terminal had, and stopping the screen gives it back,
        so the shell's title is back while :meth:`MainLoop.paused` runs another program.

        Control characters are removed from *title*: a title built from data could otherwise end the title
        and send the rest of the text as terminal commands.
        Characters the terminal encoding cannot represent are replaced with ``?``.
        So are characters a single-byte encoding writes with a byte from 0x80 to 0x9f,
        which a terminal can read as C1 controls.

        The previous title is saved on the terminal's title stack (xterm ``XTWINOPS`` 22 and 23).
        A terminal without the stack ignores it, and keeps the application's title after the screen stops.
        On a Windows console the title is set and saved through the console API instead.
        Nothing is sent to the Linux virtual console or fbterm, which have no window title.
        Nothing is sent to a ``dumb`` terminal outside Windows either, which would print the title as text.

        :param title: the new window title, or None to give the terminal back the title it had before.
        """
        self._title = None if title is None else _TITLE_CONTROLS.sub("", title)
        if self._started:
            self._show_title()

    def _show_title(self) -> None:
        """Show the title :meth:`set_title` asked for, saving the terminal's own title first."""
        if self._title is None:
            self._restore_title()
            return
        if _rejects_osc(self.term):
            return
        if not self._title_saved:
            self._save_title()
            self._title_saved = True
        self._write_title(self._title)
        self.flush()

    def _restore_title(self) -> None:
        """Give the terminal back the title it had before :meth:`_show_title` saved it."""
        if not self._title_saved:
            return
        self._title_saved = False
        self._restore_saved_title()
        self.flush()

    def _save_title(self) -> None:
        """Save the terminal's current window title; :meth:`_restore_saved_title` gives it back."""
        self.write(escape.TITLE_PUSH)

    def _restore_saved_title(self) -> None:
        """Give the terminal back the window title :meth:`_save_title` saved."""
        self.write(self._saved_title_sequence())

    def _saved_title_sequence(self) -> str:
        """Return what gives the terminal back the window title :meth:`_save_title` saved."""
        return escape.TITLE_POP

    def _write_title(self, title: str) -> None:
        """Write *title*, which has no control characters, as the terminal's window title."""
        encoding = util.get_encoding()
        title = _without_c1_bytes(title, encoding)
        self.write(f"{escape.SET_TITLE}{title.encode(encoding, 'replace').decode(encoding)}{escape.BEL}")

    def copy_to_clipboard(self, text: str) -> None:
        """Copy text to the system clipboard through the terminal.

        The text is sent as UTF-8 in base64 inside OSC 52,
        so no character of it can reach the terminal as a command.
        A lone surrogate, as in a file name that did not decode, is sent as ``?``.
        The sequence travels with the screen output, so it also reaches the user's terminal over SSH.
        What happens next is up to the terminal:

        - many terminal emulators copy the text;
        - some ask the user first, or copy only after the feature is turned on in their settings;
        - tmux passes the text on with its ``set-clipboard`` option on;
        - a terminal without OSC 52 ignores the sequence.

        No reply tells the application which case it was.
        Terminals and multiplexers also drop a sequence longer than their own limit, so a long text may not arrive.
        The whole text is written at once, and a long one holds up the main loop until the terminal has read it.

        Nothing is sent to the Linux virtual console or fbterm, which have no clipboard.
        Nothing is sent to a ``dumb`` terminal outside Windows either, which would print the sequence as text.

        :param text: the text to copy.
        :raises RuntimeError: the screen is not running.
            A console that reads escape sequences only while the screen runs, such as the Windows console,
            would print the sequence as text.
        """
        if not self._started:
            raise RuntimeError("Start the screen before copying to the clipboard")
        if _rejects_osc(self.term):
            return
        data = base64.b64encode(text.encode("utf-8", "replace")).decode("ascii")
        self.write(f"{escape.SET_CLIPBOARD}{data}{escape.BEL}")
        self.flush()

    def set_progress(
        self,
        state: ProgressState | None,
        *,
        percent: int = 0,
    ) -> None:
        """Show the progress of a task in the terminal's tab or taskbar.

        The screen writes OSC 9;4, which ConEmu defined, and which Windows Terminal and other terminals read.
        A terminal without it ignores the sequence.
        A terminal that reads OSC 9 as a desktop notification and does not know 9;4 may show it as a notification.

        The progress is shown while the screen runs.
        One set before :meth:`start` is shown when the screen starts.
        Stopping the screen removes it from the terminal, and the next start shows it again.
        Nothing is sent to the Linux virtual console, fbterm or a ``dumb`` terminal outside Windows,
        which would print the sequence as text.

        :param state: ``"normal"``, ``"error"`` or ``"paused"`` with *percent*, ``"indeterminate"`` for a task whose
            progress is not known, or None to remove the progress.
        :param percent: how much of the task is done, from 0 to 100; ``"indeterminate"`` and None ignore it.
        :raises TypeError: *percent* is not an integer, for a state that takes it.
        :raises ValueError: *percent* is outside 0 to 100, for a state that takes it.
            Also raised when *state* is none of the states.
        """
        progress = _checked_progress(state, percent)
        self._progress = None if progress is None else (escape.PROGRESS_STATES.index(progress[0]), progress[1])
        if self._started:
            self._show_progress()

    def _show_progress(self) -> None:
        """Show the progress :meth:`set_progress` asked for, or remove the one shown."""
        if _rejects_osc(self.term):
            return
        if self._progress is None:
            self._remove_progress()
            return
        state, percent = self._progress
        self.write(f"{escape.SET_PROGRESS}{state:d};{percent:d}{escape.ST}")
        self._progress_shown = True
        self.flush()

    def _remove_progress(self) -> None:
        """Remove the progress :meth:`_show_progress` showed."""
        if not self._progress_shown:
            return
        self._progress_shown = False
        self.write(_PROGRESS_REMOVE)
        self.flush()

    def set_cursor_shape(self, shape: CursorShape | None) -> None:
        """Set the cursor shape for a cursor whose canvas does not give one, from the next draw on.

        A widget gives its cursor a shape through :attr:`Canvas.cursor_shape`, and that shape wins.
        The screen writes DECSCUSR (``CSI Ps SP q``) when the shape of the cursor it draws changes,
        and gives the terminal its own shape back (``CSI 0 SP q``) when it stops.
        A terminal without DECSCUSR keeps its own shape.
        Nothing is sent to the Linux virtual console, fbterm or a ``dumb`` terminal outside Windows.

        :param shape: one of :data:`urwid.canvas.CURSOR_SHAPES`, or None for the terminal's own shape.
        :raises ValueError: *shape* is none of the shapes.
        """
        if shape is not None and shape not in canvas.CURSOR_SHAPES:
            raise ValueError(f"Unknown cursor shape {shape!r}; expected one of {canvas.CURSOR_SHAPES}")
        self._cursor_shape = shape

    def _cursor_shape_sequence(self, shape: CursorShape | None) -> tuple[str, int]:
        """Return what draws the cursor in *shape*, and the DECSCUSR number the terminal then has.

        *shape* is the canvas cursor's own shape, and None leaves it to :meth:`set_cursor_shape`.
        The sequence is empty when the terminal already has the shape, or cannot take the sequence.
        """
        shape = shape or self._cursor_shape
        if _rejects_osc(self.term):
            return "", self._drawn_cursor_shape
        number = 0 if shape is None else _DECSCUSR_NUMBERS[shape]
        return ("" if number == self._drawn_cursor_shape else f"{escape.CSI}{number:d} q"), number

    def _restore_cursor_shape(self) -> None:
        """Give the terminal back its own cursor shape, when the screen changed it."""
        if not self._drawn_cursor_shape:
            return
        self._drawn_cursor_shape = 0
        self.write(_CURSOR_SHAPE_RESET)
        self.flush()

    def bell(self) -> None:
        """Ring the terminal's bell.

        The screen writes BEL.
        The terminal decides what the bell does: it may sound, flash the window, or mark the window or the tab.
        A terminal can also be set to ignore it.

        :raises RuntimeError: the screen is not running.
        """
        if not self._started:
            raise RuntimeError("Start the screen before ringing the bell")
        self.write(escape.BEL)
        self.flush()

    def notify(self, title: str, body: str = "") -> None:
        """Show a desktop notification with *title* and *body*.

        The terminal shows it, through the desktop's notification service. The screen writes:

        - kitty's OSC 99, where the terminal answered its query at the start, such as kitty and Konsole;
        - OSC 9 with the title and the body joined, to iTerm2, known by its version reply or ``TERM_PROGRAM``;
          a space goes before text that starts as a ConEmu subcommand such as ``4;``;
        - OSC 777 ``notify``, elsewhere.

        The query and the version request go with the capability queries,
        which a screen whose application set both terminal properties does not send.

        A terminal without the sequence ignores it, as xterm, VTE, Alacritty and urxvt do.
        Under tmux, known by its version reply or, without a reply, by ``TERM``,
        the sequence goes inside tmux's passthrough (``DCS tmux;``).
        tmux forwards it to the terminal around it only with its ``allow-passthrough`` option on.
        tmux answers the queries itself, so kitty's OSC 99 is not chosen there.
        screen drops the sequence.
        Control characters are removed from the title and the body, and ``;`` from the title of OSC 777,
        where it would end the title.
        So is any character the terminal's encoding writes as a control byte, or cannot write.
        Nothing is sent to the Linux virtual console, fbterm or a ``dumb`` terminal outside Windows.

        .. note::
            Konsole 25.12 drops a notification sent within a few seconds of the one before,
            or of opening its window.

        :param title: the title of the notification.
        :param body: its text, ``""`` for a notification with a title only.
        :raises RuntimeError: the screen is not running.
        """
        if not self._started:
            raise RuntimeError("Start the screen before sending a notification")
        if _rejects_osc(self.term):
            return
        encoding = util.get_encoding()
        # as for the window title: no control character, and no character the encoding writes as a C1 control byte
        title, body = (
            _without_c1_bytes(_TITLE_CONTROLS.sub("", text), encoding).encode(encoding, "replace").decode(encoding)
            for text in (title, body)
        )
        match self._notification_sequence:
            case "osc99":
                self._notifications_sent += 1
                # with the process, so a notification of another program in the same terminal does not replace it
                identifier = f"urwid{os.getpid():d}-{self._notifications_sent:d}"
                if body:
                    sequence = (
                        f"{escape.OSC}99;i={identifier}:d=0;{title}{escape.ST}"
                        f"{escape.OSC}99;i={identifier}:p=body;{body}{escape.ST}"
                    )
                else:
                    sequence = f"{escape.OSC}99;i={identifier};{title}{escape.ST}"
            case "osc9":
                text = f"{title}: {body}" if body else title
                # a space before text that would read as a subcommand
                sequence = f"{escape.OSC}9;{' ' if _OSC9_SUBCOMMAND.match(text) else ''}{text}{escape.ST}"
            case "osc777":
                sequence = f"{escape.OSC}777;notify;{title.replace(';', '')};{body}{escape.ST}"
            case _:
                typing.assert_never(self._notification_sequence)
        through_tmux = self._notification_through_tmux
        if through_tmux is None:
            through_tmux = "tmux" in _term_families(self.term)
        if through_tmux:
            # tmux passes the content of DCS tmux; on, with each ESC in it doubled
            sequence = f"{escape.DCS}tmux;{sequence.replace(escape.ESC, escape.ESC * 2)}{escape.ST}"
        self.write(sequence)
        self.flush()
