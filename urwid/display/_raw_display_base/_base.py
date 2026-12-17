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


"""State, terminal properties and output stream of the raw display :class:`Screen`."""

from __future__ import annotations

import abc
import contextlib
import dataclasses
import enum
import os
import signal
import typing

from urwid import _socketpair, signals
from urwid.display import escape
from urwid.display._raw_display_base._detection import (
    _ColorCount,
    _environment_colors,
    detect_terminal_properties,
)
from urwid.display.common import (
    UPDATE_PALETTE_ENTRY,
    AttrSpec,
    BaseScreen,
    RealTerminal,
    TerminalProperties,
)

if typing.TYPE_CHECKING:
    from collections.abc import Hashable, Mapping
    from types import FrameType
    from typing import Literal, Self

    from urwid import Canvas, EventLoop
    from urwid.canvas import CursorShape
    from urwid.display import common
    from urwid.display.common import Hyperlink


# signal has no SIGWINCH on Windows; _win32_raw_display passes its own signum explicitly, so this
# default is only ever actually used on POSIX.
_SIGWINCH = getattr(signal, "SIGWINCH", 28)

# most bytes of terminal input read per wake-up
_INPUT_READ_LIMIT = 65536


_T = typing.TypeVar("_T")


class _TerminalProperty(typing.Generic[_T]):
    """A screen attribute that reads and replaces one field of the screen's :class:`TerminalProperties`."""

    __slots__ = ("name",)

    def __init__(self) -> None:
        self.name = ""

    def __set_name__(self, owner: type, name: str) -> None:
        self.name = name

    @typing.overload
    def __get__(self, instance: None, owner: type | None = None) -> Self: ...

    @typing.overload
    def __get__(self, instance: _ScreenBase, owner: type | None = None) -> _T: ...

    def __get__(self, instance: _ScreenBase | None, owner: type | None = None) -> _T | Self:
        if instance is None:
            return self
        return typing.cast("_T", getattr(instance._terminal_properties, self.name))

    def __set__(self, instance: _ScreenBase, value: _T) -> None:
        # the field is named at run time, so its type cannot be checked against the keyword;
        # a changed value draws the whole screen again, in the new colors and settings
        instance._replace_terminal_properties({self.name: value})
        instance._properties_set.add(self.name)

    def __delete__(self, instance: _ScreenBase) -> None:
        """Refuse to delete the setting, which every screen has.

        :raises AttributeError: always. ``mock.patch.object`` restores a patched attribute by deleting it, so a test
            assigns the setting, and its previous value back, instead.
        """
        message = f"{self.name} is a setting of every screen and cannot be deleted; assign it instead"
        raise AttributeError(message)


class _ColorProbe(enum.Enum):
    """The state of the rendition probe in one run of the screen; it is sent at most once per run."""

    #: not sent yet
    UNSENT = enum.auto()
    #: sent, and its Primary DA reply not read yet
    PENDING = enum.auto()
    #: answered, not needed, or ended by a stop
    FINISHED = enum.auto()


class _MousePixels(enum.Enum):
    """Whether the mouse reports carry pixels (DEC private mode 1016), as the screen switched the mode."""

    #: the mode is off, so the reports carry cells
    OFF = enum.auto()
    #: the mode was switched on, and the DECRPM reply that ends the reports in cells has not arrived
    CONFIRMING = enum.auto()
    #: the terminal reported the mode set, so the reports after that reply carry pixels
    ON = enum.auto()


# the first column (from 0) the screen asks for the cursor position from: a reply from columns 1 to 16 of row 1 has
# the form of F3 with modifiers up to super, which the key decoder reads as a key
_ORIGIN_REQUEST_COLUMN: typing.Final = 16
# the columns from _ORIGIN_REQUEST_COLUMN on that requests take in turn, so the column of a reply names its request
_ORIGIN_REQUEST_COLUMNS: typing.Final = 8
# the seconds a request is awaited before it counts as lost and the screen may ask again
_ORIGIN_REQUEST_TIMEOUT: typing.Final = 2.0
# the seconds a lost request is still recognised by its reply, which is then taken and ignored;
# while the screen asks no more, the request is kept until its reply or the next start
_ORIGIN_REQUEST_KEPT: typing.Final = 30.0
# the requests lost in a row after which the screen asks no more until a start or a late reply
_ORIGIN_REQUESTS_LOST: typing.Final = 3

#: the drawn cursor shape while a frame that changes it is written: no DECSCUSR number, and true, so a stop resets it
_UNKNOWN_CURSOR_SHAPE: typing.Final = -1


class _OriginRequestState(enum.Enum):
    """What the reply to a cursor position request of the screen is good for."""

    #: the reply gives the terminal row of the frame
    AWAITED = enum.auto()
    #: the frame moved in a way the reply cannot account for, so the reply is taken and ignored
    STALE = enum.auto()
    #: its time for a reply was up and it was counted as lost, or a start or a failed write made its reply
    #: unreliable without counting it; the reply is taken and ignored, as for a stale one
    LOST = enum.auto()


@dataclasses.dataclass(slots=True, weakref_slot=True)
class _OriginRequest:
    """A cursor position request the screen sent to learn the terminal row of its frame in the normal buffer.

    It is mutable because the frames drawn before its reply arrives narrow :attr:`limit`,
    and :attr:`state` changes when the frame moves where the reply cannot tell, when its time is up, at a start,
    and when the write that carried it fails.
    """

    #: the frame row the cursor was on when the request was written
    row: int
    #: time.monotonic() when the request was written
    sent: float
    #: the highest terminal row the frames drawn since the request leave the frame's first row on, None before one
    limit: int | None = None
    state: _OriginRequestState = _OriginRequestState.AWAITED


@dataclasses.dataclass(slots=True, weakref_slot=True)
class TermModes:
    """Terminal modes negotiated with the real host terminal (counterpart to `canvas.term.TermModes`).

    None: sentinel, resolved by a DECRPM reply (see escape.PrivateMode) or an explicit Screen.__init__ arg.
    """

    alternate_buffer: bool | None = None
    mouse_reporting: bool | None = None
    mouse_sgr_mode: bool | None = None
    focus_reporting: bool | None = None
    bracketed_paste: bool | None = None
    color_scheme_reporting: bool | None = None
    synchronized_output: bool | None = None
    grapheme_clustering: bool | None = None
    in_band_resize: bool | None = None
    # Queried only for Screen(mouse_pixels=True), and set from its reply.
    mouse_sgr_pixel_mode: bool | None = None
    # Set by Screen(alternate_scroll=...) only: None leaves the mode to the terminal, and no reply changes it.
    alternate_scroll: bool | None = None
    # Resolved by the replies to the keyboard protocol queries, which are sent only for Screen(extended_keys=True).
    kitty_keyboard: bool | None = None
    modify_other_keys: bool | None = None

    # escape.PrivateMode member -> the field it resolves.
    _FIELDS: typing.ClassVar[Mapping[str, str]] = {
        escape.PrivateMode.ALTERNATE_SCREEN_BUFFER: "alternate_buffer",
        escape.PrivateMode.MOUSE_REPORTING: "mouse_reporting",
        escape.PrivateMode.MOUSE_SGR_MODE: "mouse_sgr_mode",
        escape.PrivateMode.FOCUS_REPORTING: "focus_reporting",
        escape.PrivateMode.BRACKETED_PASTE: "bracketed_paste",
        escape.PrivateMode.COLOR_SCHEME_REPORTING: "color_scheme_reporting",
        escape.PrivateMode.SYNCHRONIZED_OUTPUT: "synchronized_output",
        escape.PrivateMode.GRAPHEME_CLUSTERING: "grapheme_clustering",
        escape.PrivateMode.IN_BAND_RESIZE: "in_band_resize",
        escape.PrivateMode.MOUSE_SGR_PIXEL_MODE: "mouse_sgr_pixel_mode",
    }

    def set_from_codes(self, *response: tuple[str, int]) -> frozenset[str]:
        """Apply DECRPM (mode, value) pairs; return the field names newly resolved to supported."""
        newly_supported = set()
        for mode, value in response:
            field = self._FIELDS.get(mode)
            if field is None:
                continue
            was_unresolved = getattr(self, field) is None
            supported = value in escape.DECRQM_SETTABLE_VALUES
            setattr(self, field, supported)
            if was_unresolved and supported:
                newly_supported.add(field)
        return frozenset(newly_supported)


@typing.runtime_checkable
class SupportsFileno(typing.Protocol):
    """Object that can be used to obtain an OS-level file descriptor."""

    def fileno(self) -> int:
        """Return the underlying OS-level file descriptor."""
        ...


class TextWriter(typing.Protocol):
    """Text output stream used by the raw display."""

    def write(self, data: str, /) -> object:
        """Write `data` to the stream."""

    def flush(self) -> object:
        """Flush buffered output to the stream."""


class _ScreenBase(BaseScreen, RealTerminal):
    """Hold the state of a raw display :class:`Screen` and write to its output stream.

    Every attribute the raw display layers keep per instance is set here, apart from the input timeout's class default.
    The layers above add attribute output, mode negotiation, input and drawing, and call only the layers below them.
    """

    __slots__ = (
        "_alternate_buffer",
        "_alternate_buffer_reported",
        "_alternate_scroll_reported",
        "_alternate_scroll_written",
        "_capabilities_answered",
        "_capability_query_pending",
        "_color_probe",
        "_colors_confirmed",
        "_colors_from_environment",
        "_cursor_shape",
        "_cy",
        "_default_color_query_pending",
        "_default_colors_stale",
        "_default_colors_startup_query",
        "_drawn_cursor_shape",
        "_drawn_rows",
        "_erase_on_exit",
        "_frame_origin",
        "_frame_terminal_cols",
        "_frame_terminal_rows",
        "_hold_resize",
        "_in_band_resize",
        "_keyboard_protocol_enabled",
        "_keyboard_query_pending",
        "_last_cols_rows",
        "_mode_queries_pending",
        "_modified_palette_entries",
        "_modify_other_keys_reported",
        "_mouse_pixels",
        "_mouse_pixels_requested",
        "_mouse_tracking_enabled",
        "_notification_sequence",
        "_notification_through_tmux",
        "_notifications_sent",
        "_origin_requests",
        "_origin_requests_lost",
        "_origin_requests_sent",
        "_pal_escape",
        "_partial_alarm",
        "_partial_codes",
        "_partial_read_time",
        "_progress",
        "_progress_shown",
        "_properties_set",
        "_rendition",
        "_reported_cell_size",
        "_reported_cols_rows",
        "_resize_at_status_reply",
        "_resize_held_passes",
        "_resize_held_since",
        "_resize_pipe_rd",
        "_resize_pipe_wr",
        "_resize_unhandled",
        "_resized",
        "_rows_used",
        "_screen_buf_canvas",
        "_setup_G1_done",
        "_start_complete",
        "_status_reply_alarm",
        "_status_requests",
        "_term_input_file",
        "_term_output_file",
        "_terminal_default_colors",
        "_terminal_properties",
        "_text_area_asked_for",
        "_text_area_check",
        "_text_area_query_pending",
        "_title",
        "_title_saved",
        "_use_alternate_buffer",
        "complete_wait",
        "extended_keys",
        "last_bstate",
        "max_wait",
        "maxrow",
        "modes",
        "prev_input_resize",
        "resize_wait",
        "screen_buf",
        "signal_handler_setter",
        "term",
    )

    _term_input_file: SupportsFileno

    _term_output_file: TextWriter

    _terminal_properties: TerminalProperties

    # the fields of the terminal properties the screen draws with, set directly or by set_terminal_properties()
    colors = _TerminalProperty[_ColorCount]()

    has_underline = _TerminalProperty[bool]()

    fg_bright_is_bold = _TerminalProperty[bool]()

    bg_bright_is_blink = _TerminalProperty[bool]()

    back_color_erase = _TerminalProperty[bool]()

    underline_styles = _TerminalProperty[bool]()

    hyperlinks = _TerminalProperty[bool]()

    @property
    def terminal_properties(self) -> TerminalProperties:
        """The properties of the terminal the screen draws for.

        Before the start they are what the environment and the terminfo entry say.
        :meth:`set_terminal_properties`, an assigned field attribute such as :attr:`colors`,
        and the terminal's replies after the start change them.
        The object is frozen and the screen replaces it on every change,
        so a value read is a record of that moment: a frame written with it keeps the colors it was drawn in.
        Pass it to :func:`urwid.display.canvas_to_ansi` to write text as this screen draws it.

        >>> import io, urwid
        >>> screen = urwid.display.raw.Screen(input=io.StringIO(), output=io.StringIO())
        >>> screen.set_terminal_properties(colors=256)
        >>> screen.terminal_properties.colors
        256
        """
        return self._terminal_properties

    @property
    def cell_size(self) -> tuple[int, int] | None:
        """Return the width and height of a character cell in pixels, None while nothing gave them.

        The system's terminal size gives it where it has pixels (``TIOCGWINSZ`` on POSIX).
        Elsewhere the terminal's reply to a text area size query (``CSI 14 t``) gives it:
        the screen sends that query with the input after it starts and after each resize, but not on the Linux console.
        Until the reply comes, the cell size the last reply gave in this run stands.
        A font change that keeps the columns and rows is not asked about, so the old cell size stands then.
        """
        return self._system_cell_size() or self._reported_cell_size

    def _system_cell_size(self) -> tuple[int, int] | None:
        """Return the cell size the system's terminal size gives, None where it has no pixels."""
        return None

    @property
    def terminal_default_colors(self) -> tuple[str | None, str | None]:
        """Return the terminal's default foreground and background colors.

        Each is an X11 color spec, such as ``rgb:ffff/ffff/ffff``, as the terminal answered the OSC 10 and OSC 11
        queries, or None when it did not answer.
        The screen sends the queries as it starts, with the capability queries: not on the Linux console, and not when
        the application set both the color count and the underline styles.
        It sends them again after each color scheme report, see ``color_scheme_reporting``, also in that case.
        A run's first report is the exception when the start of that run asked for them.
        The :class:`~urwid.Terminal` widget answers its child's queries with them.
        """
        return self._terminal_default_colors.get(10), self._terminal_default_colors.get(11)

    def __init__(
        self,
        input: SupportsFileno,  # noqa: A002  # pylint: disable=redefined-builtin
        output: TextWriter,
        bracketed_paste_mode: bool | None = None,
        focus_reporting: bool | None = None,
        extended_keys: bool = False,
        *,
        in_band_resize: bool | None = None,
        alternate_scroll: bool | None = None,
        underline_styles: bool | None = None,
        alternate_buffer: bool = True,
        erase_on_exit: bool = False,
        color_scheme_reporting: bool | None = False,
        mouse_pixels: bool = False,
    ) -> None:
        """Initialize a screen that directly prints escape codes to an output terminal.

        :param input: the terminal input, read through its file descriptor.
        :param output: the terminal output, which the escape codes are written to.
        :param bracketed_paste_mode: enable bracketed paste (`begin`/`end paste` keystrokes).
            None (default) auto-detects via DECRQM and enables it once confirmed supported;
            pass True/False to force it without probing.
        :param focus_reporting: enable focus reporting (`focus in`/`focus out` keystrokes).
            None (default) auto-detects via DECRQM and enables it once confirmed supported;
            pass True/False to force it without probing.
        :param extended_keys: report the keys the legacy encodings cannot tell apart, such as ``'ctrl enter'``
            and ``'ctrl i'`` apart from ``'tab'``, through the keyboard protocol the terminal supports.
            Ctrl+C and Ctrl+Z then arrive as keys instead of signals; see :ref:`extended-keys`.
        :param in_band_resize: take the terminal size from the resize notifications the terminal sends in the input
            (DEC private mode 2048), as well as from ``SIGWINCH``; see :ref:`in-band-resize`.
            None (default) auto-detects via DECRQM and enables it once confirmed supported;
            pass True/False to force it without probing.
        :param alternate_scroll: whether the terminal sends the mouse wheel as cursor up and down keys
            while the screen runs (DEC private mode 1007), which it does only on the alternate screen
            and while the screen does not track the mouse.
            None (default) leaves the terminal's own setting.
            True/False set the mode when the screen starts,
            and the state the terminal reported is set back when it stops; without a report the mode stays as set.
        :param underline_styles: draw the underline styles and the underline colors of the display attributes;
            without them an underline is drawn single and in the text color.
            None (default) detects them by the terminfo entry of ``TERM``,
            and turns them on when the terminal's reply to a capability or version query shows them;
            pass True/False to force it.
        :param alternate_buffer: draw on the terminal's alternate screen, which the stop leaves again,
            so what was printed before the start is shown unchanged after it.
            False draws in the normal buffer, below what was printed before the start.
            A :meth:`start` that is given ``alternate_buffer`` uses its value instead,
            and so does every later start without it; see :ref:`raw-screen-buffer`.
        :param erase_on_exit: in the normal buffer, erase the last frame when the screen stops,
            so the cursor is left on the frame's first row.
            False (default) leaves the last frame on the terminal and the cursor below it.
            A hand-over to another program erases the frame either way; see :meth:`erase_frame`.
        :param color_scheme_reporting: report whether the terminal's colours are dark or light
            (``('color scheme', 'dark')`` or ``('color scheme', 'light')`` in the input), also when they change
            (DEC private mode 2031); see :ref:`color-scheme`.
            False (default) leaves the mode off.
            None auto-detects via DECRQM and enables it once confirmed supported;
            True enables it without probing.
        :param mouse_pixels: read the mouse position in pixels where the terminal reports it
            (DEC private mode 1016), so each mouse event is a :class:`~urwid.display.PixelMouseEvent`
            with the position of the pointer inside its cell; see :ref:`mouse-pixels`.
            The mode is turned on only when the terminal reports it, and only while the cell size is known.
            False (default) reads cells, as every mouse event does.
        """
        super().__init__()
        # the buffer a start without an alternate_buffer argument draws in
        self._use_alternate_buffer = alternate_buffer
        # whether a stop in the normal buffer erases the last frame instead of moving below it
        self._erase_on_exit = erase_on_exit

        self._partial_codes: list[int] = []
        # time.monotonic() of the read that left a sequence cut short:
        # get_input() decodes it as it is once no more of it arrived for complete_wait after that read
        self._partial_read_time = 0.0
        # the codes the event loop's alarm decodes, and time.monotonic() of the read that brought them:
        # a pass that gets only them back read no new input, and their wait counts from that read
        self._partial_alarm: tuple[tuple[int, ...], float] | None = None
        self.modes = TermModes(
            bracketed_paste=bracketed_paste_mode,
            focus_reporting=focus_reporting,
            color_scheme_reporting=color_scheme_reporting,
            in_band_resize=in_band_resize,
            alternate_scroll=alternate_scroll,
        )
        self.extended_keys = extended_keys
        # the alternate scroll mode the terminal reported before the screen set it, None while it reported none
        self._alternate_scroll_reported: bool | None = None
        # the screen set the alternate scroll mode and has not set it back yet
        self._alternate_scroll_written = False
        # the keyboard protocol queries were sent and the Primary DA reply that ends their answers has not arrived
        self._keyboard_query_pending = False
        # the XTVERSION and XTGETTCAP queries were sent and the Primary DA reply that ends their answers has not arrived
        self._capability_query_pending = False
        # a colour scheme report changed the default colours, and the query for them is still to be sent
        self._default_colors_stale = False
        # the default colour query after a colour scheme report was sent, and its Primary DA reply has not arrived
        self._default_color_query_pending = False
        # the start of this run asked for the default colours, so its first colour scheme report needs no new query
        self._default_colors_startup_query = False
        # the Primary DA reply after those queries arrived, so the terminal answered what it could
        self._capabilities_answered = False
        # the terminal's default foreground (10) and background (11) colors, as its OSC 10 and OSC 11 replies give them
        self._terminal_default_colors: dict[int, str] = {}
        # the sequence notify() sends: kitty's OSC 99 where the terminal answers its query, iTerm2's OSC 9, OSC 777
        self._notification_sequence: Literal["osc99", "osc9", "osc777"] = (
            "osc9" if os.environ.get("TERM_PROGRAM") == "iTerm.app" else "osc777"
        )
        # whether the terminal's version reply named tmux, so notify() wraps its sequence in tmux's passthrough;
        # None until a reply came, and TERM decides meanwhile
        self._notification_through_tmux: bool | None = None
        # the notifications sent with OSC 99, which numbers each one, so a new one does not replace the last
        self._notifications_sent = 0
        # the terminal properties the application set, which no terminal reply changes
        self._properties_set: set[str] = set()
        # the private modes queried by the last start and not answered yet
        self._mode_queries_pending: set[str] = set()
        # the modifyOtherKeys value the terminal reported, written back when the screen stops
        self._modify_other_keys_reported: int | None = None
        self._keyboard_protocol_enabled: Literal["kitty", "modify other keys"] | None = None
        # SGR and OSC 8 escape sequences per canvas run attribute, filled as attributes are drawn
        self._pal_escape: dict[Hashable, tuple[str, str]] = {}
        self._modified_palette_entries: set[int] = set()
        # Connected through a weak reference: a bound method would be a reference cycle back to this screen,
        # keeping its sockets open until the cyclic garbage collector happened to run.
        signals.connect_signal(self, UPDATE_PALETTE_ENTRY, type(self)._on_update_palette_entry, weak_args=(self,))
        self.term = os.environ.get("TERM", "")
        self._terminal_properties = detect_terminal_properties(self.term, os.environ)
        # NO_COLOR, FORCE_COLOR or CLICOLOR decided the colour count, which no terminal reply changes then
        self._colors_from_environment = _environment_colors(os.environ) is not None
        # a reply to the rendition probe confirmed the colour count, which later guesses no longer change
        self._colors_confirmed = False
        self._color_probe = _ColorProbe.FINISHED
        # the terminal reported, in this run, that the alternate screen the screen switched to is set
        self._alternate_buffer_reported = False
        # the SGR sequence the last frame of this run left the terminal in, None while it is unknown
        self._rendition: str | None = None
        if underline_styles is not None:
            self._terminal_properties = dataclasses.replace(
                self._terminal_properties, underline_styles=underline_styles
            )
            self._properties_set.add("underline_styles")
        # the window title set_title() asked for, shown while the screen runs
        self._title: str | None = None
        # the title the terminal had before is saved, and is given back when the screen stops
        self._title_saved = False
        # the OSC 9;4 state and percent set_progress() asked for, shown while the screen runs; None for no progress
        self._progress: tuple[int, int] | None = None
        # a progress is shown on the terminal, and is removed when the screen stops
        self._progress_shown = False
        # the cursor shape set_cursor_shape() asked for a cursor without a shape of its own, None for the terminal's
        self._cursor_shape: CursorShape | None = None
        # the DECSCUSR number of the cursor shape last written, 0 while the terminal keeps its own,
        # _UNKNOWN_CURSOR_SHAPE while a frame that changes it is written
        self._drawn_cursor_shape = 0
        self.prev_input_resize = 0
        self.set_input_timeouts()
        self.screen_buf: list[list[tuple[Hashable, Literal["0", "U"] | None, bytes]]] | None = None
        # screen_buf with each attribute as its escape sequence: rows are compared by what the terminal shows,
        # so a palette change redraws only the rows it changes
        self._drawn_rows: list[list[tuple[str, Literal["0", "U"] | None, bytes]]] = []
        self._screen_buf_canvas: Canvas | None = None
        # the screen was told of a resize it has not reported yet: the one flag other threads and signal handlers write
        self._resized = False
        # the pending resize was made while the screen was stopped, and goes where the reply to the last status request
        # is in the input: input before the reply was sent before the start
        self._resize_at_status_reply = False
        # the times the screen's own status requests were sent, oldest first, until their replies come
        self._status_requests: list[float] = []
        # the event loop and the alarm that wakes the input loop when the wait for the status reply ends
        self._status_reply_alarm: tuple[EventLoop, typing.Any] | None = None
        # set by the last read of terminal input: a resize may have input typed before it still waiting
        self._hold_resize = False
        # the input carries window size reports in order with the keys:
        # the terminal sends them while this screen has mode 2048 on, or this screen puts them there itself
        self._in_band_resize = False
        # the size the last window size report carried, until a SIGWINCH tells the system's size is newer
        self._reported_cols_rows: tuple[int, int] | None = None
        # the size get_cols_rows() last returned, which the application lays out at
        self._last_cols_rows: tuple[int, int] | None = None
        self._resize_held_passes = 0
        # when a plain resize started waiting behind codes kept for a later pass, or None while none waits so
        self._resize_held_since: float | None = None
        # the input returned last ended with a "window resize", and the application has neither read the size
        # nor drawn a frame since, so it reads the size for its next frame without another one
        self._resize_unhandled = False
        self.maxrow: int | None = None
        # the last _start() finished, so a stop moves the cursor below the frames to maxrow
        self._start_complete = False
        self._alternate_buffer = False
        self._mouse_tracking_enabled = False
        # Screen(mouse_pixels=...): mode 1016 is queried, and turned on with mouse tracking where it is supported
        self._mouse_pixels_requested = mouse_pixels
        self._mouse_pixels = _MousePixels.OFF
        # the cell size the last reply to the text area query gave, None while there was none
        self._reported_cell_size: tuple[int, int] | None = None
        # the size, in columns and rows, of the last text area query of this run, so each size is asked for once
        self._text_area_asked_for: tuple[int, int] | None = None
        # the start or a resize may have changed the size since the last text area query, which the next input checks
        self._text_area_check = False
        # the text area query was sent and the Primary DA reply that ends its answer has not arrived
        self._text_area_query_pending = False
        self.last_bstate = 0
        self._setup_G1_done = False
        self._rows_used: int | None = None
        self._cy = 0
        # the terminal's width when the last frame in the normal buffer was written, None before the first of a run
        self._frame_terminal_cols: int | None = None
        # the terminal's height when the last frame in the normal buffer was written, None before the first of a run
        self._frame_terminal_rows: int | None = None
        # the terminal row (from 0) of the frame's first row in the normal buffer, None while it is not known
        self._frame_origin: int | None = None
        # the cursor position requests whose replies are awaited, by the column (from 0) each was sent from
        self._origin_requests: dict[int, _OriginRequest] = {}
        # the requests sent in this screen's life, which picks the column of the next one
        self._origin_requests_sent = 0
        # the requests of this run lost in a row
        self._origin_requests_lost = 0
        self.register_palette_entry(None, "default", "default")
        self.signal_handler_setter = signal.signal

        # Our connections to the world
        self._term_output_file = output
        self._term_input_file = input

        # pipe for signalling external event loops about resize events
        self._resize_pipe_rd, self._resize_pipe_wr = _socketpair.socketpair()
        self._resize_pipe_rd.setblocking(False)
        self._resize_pipe_wr.setblocking(False)

    def __del__(self) -> None:
        self._resize_pipe_rd.close()
        self._resize_pipe_wr.close()

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}(input={self._term_input_file}, output={self._term_output_file})>"

    def _sigwinch_handler(self, signum: int = _SIGWINCH, frame: FrameType | None = None) -> None:
        """Record a terminal resize and wake the input loop.

        This runs at an arbitrary point of the program (a signal handler, or the console reader thread on Windows),
        so it only sets a flag and writes to the wake-up socket.
        :meth:`parse_input` reports the resize and drops the screen buffer in the thread that draws the screen.

        :param signum: the signal number; it is not used.
        :param frame: will always be None when the GLib event loop is being used.
        """
        self.notify_resize()

    def notify_resize(self) -> None:
        """Tell the screen that the terminal size may have changed.

        The screen reads the size again and reports a ``"window resize"`` with the next input it reads.
        Call it from any thread or from a signal handler.
        It only records the resize and wakes the input loop.
        The thread that draws the screen does the rest.
        An application that made the screen with ``install_signal_handlers=False`` calls it from its own ``SIGWINCH``
        handler.
        """
        # One store of a constant: parse_input() reads the flag once and clears it only when it read it set,
        # so a notification is reported in that pass or left for the next one.
        self._resized = True
        self._wake_input_loop()

    def _wake_input_loop(self) -> None:
        """Make the input descriptors readable, without blocking when a wake-up is already pending."""
        with contextlib.suppress(BlockingIOError):
            self._resize_pipe_wr.send(b"R")

    @property
    def _term_input_io(self) -> SupportsFileno | None:
        if isinstance(self._term_input_file, SupportsFileno):
            return self._term_input_file
        return None

    def _input_fileno(self) -> int | None:
        """Return the fileno of the input stream, or None if it doesn't have one.

        A stream without a fileno can't participate in whatever.
        """
        if isinstance(self._term_input_file, SupportsFileno):
            return self._term_input_file.fileno()

        return None

    def _on_update_palette_entry(self, name: Hashable, *attrspecs: common.AttrSpec) -> None:
        # any drawn attribute may inherit colors from the changed entry; the next draw compares every row again
        self._pal_escape.clear()
        self._screen_buf_canvas = None

    def set_input_timeouts(
        self,
        max_wait: float | None = None,
        complete_wait: float = 0.125,
        resize_wait: float = 0.125,
    ) -> None:
        """Set the get_input timeout values.

        All values are in floating point numbers of seconds.

        :param max_wait: amount of time in seconds to wait for input when there is no input pending, wait forever if
            None
        :param complete_wait: amount of time in seconds to wait for the rest of an escape sequence cut short at the end
            of the available input, before get_input returns it decoded as it is.
            The wait never lasts past the end of *max_wait*: the sequence is then kept for the next get_input.
        :param resize_wait: amount of time in seconds to wait for more input after receiving two screen resize requests
            in a row to stop Urwid from consuming 100% cpu during a gradual window resize operation.
            The wait never lasts past the end of *max_wait*.
        """
        self.max_wait = max_wait
        self.complete_wait = complete_wait
        self.resize_wait = resize_wait

    def _read_cols_rows(self) -> tuple[int, int]:
        """Return the terminal size.

        A platform screen reads it without recording it as the size the application read.
        """
        return self.get_cols_rows()

    def _system_cols_rows(self) -> tuple[int, int] | None:
        """Return the terminal size the system reports now, or None where a platform screen cannot read it.

        Here it is the size :meth:`_read_cols_rows` returns, for a platform screen that keeps no size report.
        One that prefers the size reports the terminal sends in its input reads past them in its override.
        """
        return self._read_cols_rows()

    def _is_real_terminal(self) -> bool:
        """Whether input/output are a real terminal that could answer a DECRQM probe.

        Overridden on Windows, whose input is a socket, not a descriptor `os.isatty` can inspect.
        """
        fd = self._input_fileno()
        return fd is not None and os.isatty(fd)

    @abc.abstractmethod
    def _start(  # pylint: disable=keyword-arg-before-vararg
        self,
        alternate_buffer: bool | None = None,
        *args: typing.Any,
        **kwargs: typing.Any,
    ) -> None:
        """
        Initialize the screen and input mode.

        :param alternate_buffer: use the alternate screen buffer; None uses the setting the screen was made with.
        :param args: not supported; an implementation raises :exc:`TypeError` when any is given.
        :param kwargs: not supported; an implementation raises :exc:`TypeError` when any is given.
        """

    @abc.abstractmethod
    def _stop(self) -> None:
        """Restore the screen."""

    def write(self, data: str) -> None:
        """Write some data to the terminal.

        You may wish to override this if you're using something other than
        regular files for input and output.
        """
        self._term_output_file.write(data)

    def flush(self) -> None:
        """Flush the output buffer.

        You may wish to override this if you're using something other than
        regular files for input and output.
        """
        self._term_output_file.flush()

    def clear(self) -> None:
        """Force the screen to be completely repainted on the next call to draw_screen()."""
        self.screen_buf = None

    def set_terminal_properties(
        self,
        colors: Literal[1, 16, 88, 256, 16777216] | None = None,
        bright_is_bold: bool | None = None,
        has_underline: bool | None = None,
        hyperlinks: bool | None = None,
        *,
        underline_styles: bool | None = None,
    ) -> None:
        """Set the terminal's color and attribute-rendering properties.

        :param colors: number of colors terminal supports (1, 16, 88, 256, or 2**24) or None to leave unchanged
        :param bright_is_bold: set to True if this terminal uses the bold setting to create bright colors (numbers
            8-15), set to False if this Terminal can create bright colors without bold or None to leave unchanged
        :param has_underline: set to True if this terminal can use the underline setting, False if it cannot or None to
            leave unchanged
        :param hyperlinks: set to True to draw the hyperlinks of display attributes as OSC 8 links,
            False to draw them as plain text, or None to leave unchanged.
            Off by default: no query for OSC 8 support exists, so applications that know their terminal set it.
        :param underline_styles: set to True to draw the underline styles and colors of display attributes,
            False to draw every underline single and in the text color, or None to leave unchanged.

        A property given here is the application's choice: the terminal's replies to the capability and version
        queries no longer change it.
        """
        changes: dict[str, typing.Any] = {
            "colors": colors,
            "fg_bright_is_bold": bright_is_bold,
            "has_underline": has_underline,
            "hyperlinks": hyperlinks,
            "underline_styles": underline_styles,
        }
        given = {name: value for name, value in changes.items() if value is not None}
        self._properties_set.update(given)
        self._replace_terminal_properties(given)

    def _replace_terminal_properties(self, changes: Mapping[str, typing.Any]) -> None:
        """Replace the terminal properties named in *changes*, and draw everything again when that changed any."""
        properties = dataclasses.replace(self._terminal_properties, **changes)
        if properties == self._terminal_properties:
            return
        self._terminal_properties = properties

        self.clear()
        self._pal_escape.clear()

    def _raise_terminal_properties(
        self,
        colors: _ColorCount | None,
        underline_styles: bool,
        *,
        confirmed: bool = False,
    ) -> None:
        """Change the properties the application left to detection to what a terminal reply shows the terminal draws.

        The colour count is decided by the first of these that gives one:

        1. the application, through :meth:`set_terminal_properties` or by assigning :attr:`colors`;
        2. ``NO_COLOR``, ``CLICOLOR``, ``FORCE_COLOR`` or ``CLICOLOR_FORCE`` in the environment;
        3. a reply to the rendition probe, which shows what the terminal stores, and replaces 4 and 5 either way;
        4. a capability or version reply, which only raises the count;
        5. the detection from the environment and terminfo.

        A reply turns the underline styles on unless the application set them.

        :param colors: the colour count the terminal reported, None when it reported none.
        :param underline_styles: the terminal reported that it draws the underline styles and colours.
        :param confirmed: *colors* comes from a reply to the rendition probe.
        """
        changes: dict[str, typing.Any] = {}
        if colors is not None and "colors" not in self._properties_set and not self._colors_from_environment:
            if confirmed:
                self._colors_confirmed = True
                changes["colors"] = colors
            elif not self._colors_confirmed and colors > self.colors:
                changes["colors"] = colors
        if underline_styles and "underline_styles" not in self._properties_set:
            changes["underline_styles"] = True
        self._replace_terminal_properties(changes)

    # shortcut for creating an AttrSpec with this screen object's
    # number of colors
    def AttrSpec(
        self,
        fg: str,
        bg: str,
        *,
        hyperlink: Hyperlink | str | None = None,
        underline_color: str | None = None,
    ) -> common.AttrSpec:
        """Create an :class:`AttrSpec` using this screen's number of colors.

        :param fg: the foreground color and settings, as for :class:`AttrSpec`
        :param bg: the background color, as for :class:`AttrSpec`
        :param hyperlink: the terminal hyperlink of the text, as for :class:`AttrSpec`
        :param underline_color: the color of the underline, as for :class:`AttrSpec`
        :raises AttrSpecError: *fg*, *bg* or *underline_color* is invalid or needs more colors than this screen has.
        :raises ValueError: *hyperlink* is a string that is not a valid :class:`Hyperlink` URI.
        """
        return AttrSpec(fg, bg, self._terminal_properties.colors, hyperlink=hyperlink, underline_color=underline_color)
