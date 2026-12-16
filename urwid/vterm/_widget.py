# Urwid terminal emulation widget
#    Copyright (C) 2010  aszlig
#    Copyright (C) 2011  Ian Ward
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


"""Terminal emulator widget that runs a child process on a pty."""

from __future__ import annotations

import codecs
import os
import sys
import threading
import typing

from urwid import _deprecation, event_loop
from urwid.canvas.term import (
    TermCanvas,
    TermModes,
)
from urwid.canvas.term import _state as _term_state
from urwid.vterm import _conpty
from urwid.vterm._input import _TerminalInput
from urwid.widget import Sizing

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping
    from typing import Literal

    from urwid.canvas.term._state import TermType
    from urwid.vterm._session import _WatchLoop
    from urwid.vterm._transport import TerminalTransport


class Terminal(_TerminalInput):
    """Widget that renders the terminal output of a child process (or callable) on a pty, or of a transport's peer."""

    _selectable = True
    _sizing = frozenset([Sizing.BOX])

    signals: typing.ClassVar[list[str]] = ["closed", "beep", "leds", "title", "resize", "progress"]

    def __init_subclass__(cls, **kwargs: typing.Any) -> None:
        """Warn about a subclass that overrides the deprecated :meth:`_reap_child` or :meth:`_send`."""
        super().__init_subclass__(**kwargs)
        if "_reap_child" in cls.__dict__:
            _deprecation.warn(
                f"{cls.__module__}.{cls.__qualname__} overrides Terminal._reap_child(). "
                "Terminal.terminate() reaps the child itself.",
                since="5.3.0",
                removed_in="6.0",
            )
        if "_send" in cls.__dict__:
            _deprecation.warn(
                f"{cls.__module__}.{cls.__qualname__} overrides Terminal._send(). "
                "Give the Terminal a transport to send its input elsewhere.",
                since="5.3.0",
                removed_in="6.0",
            )

    def __init__(
        self,
        command: tuple[str | bytes | os.PathLike[str] | os.PathLike[bytes], ...]
        | list[str | bytes | os.PathLike[str] | os.PathLike[bytes]]
        | Callable[[], typing.Any]
        | None = None,
        env: Mapping[str, str] | Iterable[tuple[str, str]] | None = None,
        main_loop: _WatchLoop | None = None,
        escape_sequence: str | None = None,
        encoding: str = "utf-8",
        *,
        scroll_on_output: bool = True,
        pass_signal_keys: bool = True,
        term: TermType | None = None,
        transport: TerminalTransport | None = None,
        scrollback: int = _term_state.SCROLLBACK,
        grab_keys: bool = False,
        cursor_shapes: Literal["draw", "report"] = "draw",
    ) -> None:
        """Initialize a terminal emulator widget.

        ``command`` is the command to execute inside the terminal,
        provided as a list of the command followed by its arguments.
        If 'command' is None, the command is the current user's shell, ``COMSPEC`` on Windows.
        You can also provide a callable instead of a command, which will be executed in the subprocess;
        not on Windows, which has no fork.
        On Windows the child runs on a pseudoconsole, see :class:`ConPtyTransport`.
        A command list is started without running code of this process in the child,
        so other threads of the application cannot hold a lock the child needs.

        .. warning::
            A callable runs in a child forked from this process.
            So does a command list in an application whose interpreter cannot run urwid's helper file,
            such as a frozen application, and on PyPy, which has no :func:`os.posix_spawn`.
            When the application has other threads, a lock one of them held at the fork stays locked in the child,
            and the child can hang on it. Python 3.12 and later warn about such a fork.
            Use a command list in a multithreaded application.

        ``env`` can be used to pass custom environment variables. If omitted,
        os.environ is used.

        ``main_loop`` is the loop to watch the pty on: an event loop or a :class:`MainLoop`,
        whose remove_watch_file must accept the handle its watch_file returned.
        Left out, the terminal watches the pty on the started :class:`MainLoop` it is rendered under,
        and while none runs it reads the pty on every render.
        The watch moves at the first render under another loop, or under no loop, and is removed by :meth:`terminate`.

        ``escape_sequence`` is the urwid key symbol which should be used to break
        out of the terminal widget. If it's not specified, ``ctrl a`` is used, unless *grab_keys* is set.

        ``encoding`` specifies the encoding that is being used when local
        keypresses in Unicode are encoded into raw bytes. UTF-8 is used by default.
        Set this to the encoding of your terminal if you need to transmit
        characters to the spawned process in non-UTF8 encoding.
        Applies to Python 3.x only.
        A pseudoconsole reads its input as UTF-8 only, so there it has to be UTF-8.

        ``scroll_on_output`` moves a view scrolled back with :kbd:`Page Up` back to the bottom when the child writes,
        as xterm does by default. Set it to ``False`` to keep the view on the lines it shows while new output scrolls
        into the scrollback below them.

        ``pass_signal_keys`` turns off the signal keys of the terminal the screen reads, such as :kbd:`Ctrl+C`,
        while the widget has the focus, so they reach the child as keys; see :meth:`change_focus`.
        Under a :class:`display.multi.Screen` they are those of every started terminal attached to it.
        Set it to ``False`` to leave that terminal's keys as they are.
        On a Windows console only :kbd:`Ctrl+C` is such a key; :kbd:`Ctrl+Break` stays a signal.

        ``term`` is the terminal type: ``"linux"`` follows the Linux console where it differs from xterm,
        and ``"xterm-256color"`` follows xterm, in the keys sent and in the control functions read,
        as :ref:`the manual <basic-grafic-widgets>` describes.
        ``"conpty"`` is the type of a Windows pseudoconsole, which writes xterm's control functions and takes
        xterm's keys, or Windows console input records once it sets win32-input-mode (9001), as
        :ref:`the manual <terminal-win32-input>` describes.
        ``None`` means ``"conpty"`` for a child on a pseudoconsole, and ``"linux"`` otherwise.
        A child on a pty is given it as ``TERM``; what the peer of another transport takes the terminal to be is
        that transport's business.

        ``transport`` is the channel to the program shown, a :class:`TerminalTransport`,
        instead of a child process on a pty or, on Windows, on a pseudoconsole; *command* and *env* are then left out.

        ``scrollback`` is the most lines that scrolled off the top of the main screen kept for :kbd:`Page Up`.

        ``grab_keys`` starts a key grab at once, so every key the child has a byte form for goes to it from the start,
        :kbd:`Page Up` and :kbd:`Page Down` included. With no *escape_sequence*, no key ends the grab.

        ``cursor_shapes`` is what becomes of a cursor style the child sets with DECSCUSR.
        ``"draw"`` draws the cursor cell in the canvas, so any display shows it.
        ``"report"`` gives the canvas the cursor with its shape instead,
        for a display or a writer that draws cursor shapes, such as :func:`urwid.display.canvas_to_svg`.
        It does not report a cursor color the child sets with OSC 12.

        :raises ValueError: *term* is not one of those terminal types or is ``"linux"`` for a pseudoconsole,
            *command* or *env* is given with *transport*, *command* is a callable on Windows,
            *encoding* is not UTF-8 for a pseudoconsole, or *scrollback* is negative.
            *cursor_shapes* is not ``"draw"`` or ``"report"``.
        :raises LookupError: *encoding* names no codec, for a pseudoconsole.

        .. note::

            If your Terminal instance does not show Unicode glyphs correctly, urwid's encoding is not UTF-8.
            It is taken from the locale at start-up, and ``urwid.set_encoding("utf-8")`` sets it.
            See :ref:`text-encodings` for more details.
        """
        if transport is None:
            on_pseudo_console = sys.platform == "win32"
        else:
            on_pseudo_console = isinstance(transport, _conpty.ConPtyTransport)
        if term is None:
            term = "conpty" if on_pseudo_console else "linux"
        if term not in _term_state.TERM_TYPES:
            raise ValueError(f"term must be one of {sorted(_term_state.TERM_TYPES)}, not {term!r}")
        if on_pseudo_console and term == "linux":
            raise ValueError("a pseudoconsole writes the control functions of xterm, not of the Linux console")
        if on_pseudo_console and codecs.lookup(encoding).name != "utf-8":
            raise ValueError(f"a pseudoconsole reads its input as UTF-8, not as {encoding!r}")
        if transport is not None and (command is not None or env is not None):
            raise ValueError("command and env are for a child on a pty, which a transport replaces")
        if transport is None and sys.platform == "win32" and callable(command):
            raise ValueError("a callable command runs in a forked child, and Windows has no fork")
        if scrollback < 0:
            raise ValueError(f"scrollback must not be negative, not {scrollback!r}")
        if cursor_shapes not in {"draw", "report"}:
            raise ValueError(f"cursor_shapes must be 'draw' or 'report', not {cursor_shapes!r}")
        super().__init__()

        #: The terminal type the child is given, see :meth:`__init__`.
        self.term_type: TermType = term
        self.escape_sequence: str | None = escape_sequence or (None if grab_keys else "ctrl a")
        self._scroll_on_output = scroll_on_output
        self._pass_signal_keys = pass_signal_keys
        self._scrollback = scrollback
        self._cursor_shapes: Literal["draw", "report"] = cursor_shapes

        self.env = dict(env or os.environ)

        if sys.platform == "win32":
            self.command = command or [self.env.get("COMSPEC", "cmd.exe")]
        else:
            self.command = command or [self.env.get("SHELL", "/bin/sh")]

        self.encoding = encoding

        self.keygrab = grab_keys
        self.last_key: str | None = None
        # the keys between "begin paste" and "end paste" are being handled
        self._pasting = False
        # the button of the last press reported to the child, for a release or a drag that does not name its button
        self._pressed_button = 0

        self.response_buffer: list[str] = []
        # the child's input the pty did not take yet, sent before anything later, see _send()
        self._unsent = bytearray()
        # the event loop and handle of the alarm that tries to write _unsent again, None without one
        self._unsent_retry: tuple[event_loop.EventLoop, typing.Any] | None = None

        self.term_modes = TermModes()

        self.main_loop = main_loop

        # the channel to the program shown: given, or the PtyTransport spawn() builds; None before that
        self._transport = transport
        # spawn() returned, so the session runs or ran
        self._started = False
        # spawn() ran by a direct call, and the next render or key installs the watch
        self._unwatched_start = False
        # the size touch_term() is about to apply, which spawn() starts the session at
        self._start_size: tuple[int, int] | None = None
        # the latest size whose in-band report the transport took none of, sent when it has room
        self._pending_size: tuple[int, int] | None = None
        # sizes the peer is told once the input before them is written: how many bytes of _unsent come first,
        # the size, and the time.monotonic() it was first held at; in order, with no two at the same place
        self._held_termsizes: list[tuple[int, tuple[int, int], float]] = []
        # the peer takes no more input, while its output may still come
        self._input_closed = False
        # request_terminate() was called; the widget ends the session where it is in control
        self._terminate_requested = False
        # the pty master and the child of a subclass that assigns them itself, without a transport
        self._master: int | None = None
        self._pid: int | None = None
        # the loop add_watch() watches the pty on, None while no watch is set
        self._watch_loop: _WatchLoop | None = None
        # what _watch_loop.watch_file() returned for the pty; not always the descriptor, as tornado and trio show
        self._watch_handle: typing.Any = None
        # for a MainLoop found running: the start the watch lasts for, and the subscribe_stop() handle that ends it
        self._watch_activation: object = None
        self._watch_stop_handle: object = None
        # how the child ended, see exit_status
        self._exit_status: int | None = None

        self.width: int | None = None
        self.height: int | None = None
        self.term: TermCanvas | None = None
        self.has_focus = False
        # the signal keys from before the first focused Terminal took them, see _SignalKeys
        self.old_tios: tuple[bytes, bytes, bytes, bytes, bytes] | None = None
        self.terminated = False
        self._terminate_lock = threading.Lock()
