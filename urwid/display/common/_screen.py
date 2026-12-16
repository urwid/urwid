# Urwid common display code
#    Copyright (C) 2004-2011  Ian Ward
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


"""Base classes and signals shared by every display module."""

from __future__ import annotations

import abc
import errno
import logging
import os
import sys
import threading
import types
import typing

from urwid import _deprecation, signals
from urwid.display.common import _depth
from urwid.display.common._attr_spec import (
    _RESOLVED_ATTRS_LIMIT,
    AttrSpec,
)
from urwid.display.common._colors import (
    _DEFAULT_COLOR_NAMES,
    DEFAULT,
    INHERIT,
)
from urwid.util import LayeredAttr, StoppingContext

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Iterable, Mapping
    from typing import Literal

    # Imported by name for type checkers, see urwid._deprecation.
    from typing_extensions import deprecated

    from urwid import Canvas

    _SignalKey = Literal["undefined"] | int | bytes | None
    # intr, quit, start, stop and susp, in the order of tty_signal_keys()
    _SignalKeys = tuple[_SignalKey, _SignalKey, _SignalKey, _SignalKey, _SignalKey]

    # One register_palette() item:
    # (name, like_other_name), (name, PaletteEntrySpecs)
    # or the 3, 4 or 6 positional arguments of register_palette_entry().
    # A name is any hashable value, None being the default attribute.
    PaletteEntry = (
        tuple[Hashable, Hashable]
        | tuple[Hashable, "PaletteEntrySpecs"]
        | tuple[Hashable, str, str]
        | tuple[Hashable, str, str, str | tuple[str, ...] | None]
        | tuple[
            Hashable,
            str,
            str,
            str | tuple[str, ...] | None,
            str | None,
            str | None,
        ]
    )
else:
    from urwid._deprecation import deprecated


IS_WINDOWS = sys.platform == "win32"

# for replacing unprintable bytes with '?'
UNPRINTABLE_TRANS_TABLE = bytes.maketrans(bytes(range(32)), b"?" * 32)
# for replacing decoded C1 control characters (U+0080-U+009F) with '?'
UNPRINTABLE_C1_TRANS_TABLE = str.maketrans(dict.fromkeys(range(0x80, 0xA0), "?"))

# the errors of a write to a terminal that hung up (EIO, or ENXIO on FreeBSD) or to a closed output pipe (EPIPE),
# which leave a screen nothing to restore or erase
HANG_UP_ERRNOS: typing.Final = frozenset((errno.EIO, errno.ENXIO, errno.EPIPE))


# signals sent by BaseScreen
UPDATE_PALETTE_ENTRY = "update palette entry"
INPUT_DESCRIPTORS_CHANGED = "input descriptors changed"
# signals sent by display.multi.Screen
STARTED_SCREENS_CHANGED = "started screens changed"
MOUSE_DRAG_INTERRUPTED = "mouse drag interrupted"


class RealTerminal:
    """Mixin providing access to the real terminal's signal key settings."""

    # nothing kept or saved; class attributes as well, so a stand-in made from the class can be read like a screen
    _kept_signal_keys: _SignalKeys = (None, None, None, None, None)
    _old_signal_keys: tuple[bytes, bytes, bytes, bytes, bytes] | None = None
    # a Terminal widget has the keys: each start turns them all off, whatever is kept, until it gives them back
    _signal_keys_taken: bool = False
    # held while keys are read, set and recorded, so that calls from several threads apply in one order;
    # one for all screens, which also serves a subclass that does not run this __init__
    _signal_keys_lock: typing.ClassVar[threading.Lock] = threading.Lock()

    def __init__(self) -> None:
        """Initialize with no signal keys saved or kept yet."""
        super().__init__()
        # the keys the terminal had when the screen started, put back when it stops
        self._old_signal_keys: tuple[bytes, bytes, bytes, bytes, bytes] | None = None
        # intr, quit, start, stop and susp as set with keep=True, None for a key not kept; set again at each start.
        # Replaced whole, never changed in place: a start on another thread reads it once.
        self._kept_signal_keys: _SignalKeys = (None, None, None, None, None)
        self._signal_keys_taken = False

    def _keep_signal_keys(self, keys: _SignalKeys, keep: bool) -> None:
        """Keep the keys a call set, for the starts that follow, or stop keeping them.

        :param keys: intr, quit, start, stop and susp as given, ``None`` for a key left alone.
        :param keep: whether the keys given are kept from now on, or released.
        """
        kept = self._kept_signal_keys
        self._kept_signal_keys = (
            kept[0] if keys[0] is None else keys[0] if keep else None,
            kept[1] if keys[1] is None else keys[1] if keep else None,
            kept[2] if keys[2] is None else keys[2] if keep else None,
            kept[3] if keys[3] is None else keys[3] if keep else None,
            kept[4] if keys[4] is None else keys[4] if keep else None,
        )

    def _take_signal_keys(self) -> None:
        """Turn every key off for a :class:`~urwid.Terminal` widget, now and at each start.

        The keys the application keeps stay recorded, and are set again after :meth:`_give_back_signal_keys`.
        A screen that is not running only records the take: its next start turns the keys off.

        :raises Exception: the failure to change the tty's keys, such as ``termios.error``; the take is as it was then.
        """
        # set first, so that a start on another thread turns the keys off too; a take held already stays on a failure
        was_taken, self._signal_keys_taken = self._signal_keys_taken, True
        if isinstance(self, BaseScreen) and not self.started:
            return
        try:
            self.tty_signal_keys("undefined", "undefined", "undefined", "undefined", "undefined")
        except BaseException:
            self._signal_keys_taken = was_taken
            raise

    def _release_kept_signal_keys(self, released: tuple[bool, bool, bool, bool, bool]) -> None:
        """Stop keeping the keys *released* marks, and give them the values they had when the screen started.

        The tty is not changed while the screen is stopped, while a :class:`~urwid.Terminal` widget has the keys,
        or when no start saved them.

        :param released: for intr, quit, start, stop and susp, whether the key stops being kept.
        :raises Exception: the failure to change the tty's keys, such as ``termios.error``; the keys are released.
        """
        marked = typing.cast("_SignalKeys", tuple("undefined" if release else None for release in released))
        with self._signal_keys_lock:
            self._keep_signal_keys(marked, keep=False)
            old = self._old_signal_keys
        if old and not self._signal_keys_taken and (not isinstance(self, BaseScreen) or self.started):
            restored = (key if release else None for key, release in zip(old, released, strict=True))
            self.tty_signal_keys(*restored)  # type: ignore[arg-type]

    def _give_back_signal_keys(self) -> None:
        """Stop turning the keys off at each start, after a :class:`~urwid.Terminal` widget had them.

        The tty is not changed: the widget's registry gives it its keys back, then calls :meth:`_set_kept_signal_keys`.
        """
        self._signal_keys_taken = False

    @deprecated(
        "RealTerminal._restore_kept_signal_keys() is no longer used: a Terminal widget no longer changes the kept "
        "keys. Deprecated since urwid 5.4.0, will be removed in version 6.0.",
        category=None,
    )
    def _restore_kept_signal_keys(self, kept: _SignalKeys) -> None:
        """Put back the kept keys a :class:`~urwid.Terminal` turned off while it had the keys; the tty is not changed.

        A key kept otherwise since, by the application, stays as it is.

        .. deprecated:: 5.4.0
            A Terminal widget no longer changes the kept keys, so there is nothing to put back.
            This method will be removed in version 6.0.

        :param kept: the kept keys as they were before the widget took the keys.
        """
        _deprecation.warn(
            "RealTerminal._restore_kept_signal_keys() is no longer used: a Terminal widget no longer changes the kept "
            "keys.",
            since="5.4.0",
            removed_in="6.0",
        )

        def restored(now: _SignalKey, before: _SignalKey) -> _SignalKey:
            # compared by type first: comparing bytes with str raises BytesWarning under `python -bb`
            return before if isinstance(now, str) and now == "undefined" else now

        with self._signal_keys_lock:
            now = self._kept_signal_keys
            self._kept_signal_keys = (
                restored(now[0], kept[0]),
                restored(now[1], kept[1]),
                restored(now[2], kept[2]),
                restored(now[3], kept[3]),
                restored(now[4], kept[4]),
            )

    def _kept_while_stopped(self, keys: _SignalKeys, keep: bool | None) -> bool:
        """Change only what is kept, without changing the terminal.

        It applies to a call with *keep* on a screen that is not running. The next start saves the keys the
        terminal has then and sets the kept ones, and another program may own the terminal meanwhile.
        Call it with the keys lock held.

        :param keys: intr, quit, start, stop and susp as given, ``None`` for a key left alone.
        :param keep: the call's *keep*.
        :returns: whether the call was such a change; the call then only reads the keys.
        :raises TypeError: a key is none of ``"undefined"``, an integer that is not a bool, or one byte;
            nothing is kept then.
        :raises ValueError: an integer key is outside 0 to 255, which a terminal cannot hold; nothing is kept then.
        """
        if keep is None or not isinstance(self, BaseScreen) or self.started:
            return False
        for key in keys:
            # compared by type first: comparing bytes with str raises BytesWarning under `python -bb`
            valid = (
                key is None
                or (isinstance(key, str) and key == "undefined")
                or (isinstance(key, int) and not isinstance(key, bool))
                or (isinstance(key, bytes) and len(key) == 1)
            )
            if not valid:
                raise TypeError(f"{key!r} is no signal key")
            if isinstance(key, int) and not 0 <= key <= 255:
                raise ValueError(f"{key!r} is no signal key: a terminal holds 0 to 255")
        self._keep_signal_keys(keys, keep)
        return True

    def _start_signal_keys(self, fileno: int | None = None) -> None:
        """Save the terminal's signal keys for the stop, then set the kept ones.

        The screen calls it as it starts, before it writes to the terminal.

        :param fileno: the terminal's descriptor, ``None`` for the one :meth:`tty_signal_keys` uses by default.
        """
        self._old_signal_keys = self.tty_signal_keys(fileno=fileno)
        self._set_kept_signal_keys(fileno)

    def _set_kept_signal_keys(self, fileno: int | None = None) -> None:
        """Set the keys kept with ``keep=True`` on the terminal, when there are any.

        :param fileno: the terminal's descriptor, ``None`` for the one :meth:`tty_signal_keys` uses by default.
        """
        if self._signal_keys_taken:
            # a Terminal widget has the keys
            self.tty_signal_keys("undefined", "undefined", "undefined", "undefined", "undefined", fileno=fileno)
            return
        kept = self._kept_signal_keys
        if any(key is not None for key in kept):
            self.tty_signal_keys(*kept, fileno=fileno)

    def _stop_signal_keys(self, fileno: int | None = None) -> None:
        """Put back the signal keys the last start saved, once.

        The screen calls it as it stops. Keys that could not be put back stay saved, for a stop that is tried again.

        :param fileno: the terminal's descriptor, ``None`` for the one :meth:`tty_signal_keys` uses by default.
        """
        if old := self._old_signal_keys:
            self.tty_signal_keys(*old, fileno=fileno)
        self._old_signal_keys = None

    def _tty_fileno(self) -> int | None:
        """Return the descriptor of the terminal :meth:`tty_signal_keys` acts on when it is given none."""
        return sys.stdin.fileno()

    if sys.platform == "win32":

        def tty_signal_keys(
            self,
            intr: Literal["undefined"] | int | bytes | None = None,
            quit: Literal["undefined"] | int | bytes | None = None,  # noqa: A002  # pylint: disable=redefined-builtin
            start: Literal["undefined"] | int | bytes | None = None,
            stop: Literal["undefined"] | int | bytes | None = None,
            susp: Literal["undefined"] | int | bytes | None = None,
            fileno: int | None = None,
            *,
            keep: bool | None = None,
        ) -> tuple[bytes, bytes, bytes, bytes, bytes] | None:
            r"""Read and/or set the console's signal key, Ctrl+C.

            A Windows console has no signal keys to map: its processed input mode turns Ctrl+C into a signal,
            and Ctrl+Break is a signal always. So only *intr* has an effect:

            - ``'undefined'``, 0 or ``b"\x00"`` turns the processed input mode off, so Ctrl+C arrives as a key.
            - Any other key turns it on again.

            *quit*, *start*, *stop* and *susp* have no counterpart and are left alone.
            *fileno* is not used: the console input is the one of standard input.
            *keep* has the meaning it has on other platforms, including on a screen that is not running.

            :returns: the current settings, in the shape termios reports them so they may be passed back:
                *intr* is ``b"\x03"`` while Ctrl+C is a signal and ``b"\x00"`` while it is a key,
                and the other four are ``b"\x00"``; ``None`` when the input is no console.
            :raises OSError: the console refused the new mode.
            :raises TypeError: on a screen that is not running, a key given with *keep* is no signal key.
            :raises ValueError: on a screen that is not running, an integer key given with *keep* is outside 0 to 255.
            """
            with self._signal_keys_lock:
                if self._kept_while_stopped((intr, quit, start, stop, susp), keep):
                    intr = quit = start = stop = susp = keep = None  # noqa: A001
                # imported here: this module is imported on every platform, and _win32 binds windll when imported
                import ctypes
                import ctypes.wintypes

                from urwid.display import _win32

                handle = _win32.GetStdHandle(_win32.STD_INPUT_HANDLE)
                mode = ctypes.wintypes.DWORD(0)
                if not _win32.GetConsoleMode(handle, ctypes.byref(mode)):
                    if keep is not None:
                        self._keep_signal_keys((intr, quit, start, stop, susp), keep)
                    return None
                flag = _win32.ConsoleInputMode.ENABLE_PROCESSED_INPUT
                processed = bool(mode.value & flag)
                skeys = (b"\x03" if processed else b"\x00", b"\x00", b"\x00", b"\x00", b"\x00")

                if intr is None:
                    return skeys
                # compared by type first: comparing bytes with str raises BytesWarning under `python -bb`
                as_key = not (
                    (isinstance(intr, str) and intr == "undefined")
                    or (isinstance(intr, int) and intr == 0)
                    or (isinstance(intr, bytes) and intr == b"\x00")
                )
                if as_key != processed:
                    new_mode = mode.value | flag if as_key else mode.value & ~int(flag)
                    if not _win32.SetConsoleMode(handle, new_mode):
                        raise ctypes.WinError()
                if keep is not None:
                    self._keep_signal_keys((intr, quit, start, stop, susp), keep)
                return skeys

    else:

        def tty_signal_keys(
            self,
            intr: Literal["undefined"] | int | bytes | None = None,
            quit: Literal["undefined"] | int | bytes | None = None,  # noqa: A002  # pylint: disable=redefined-builtin
            start: Literal["undefined"] | int | bytes | None = None,
            stop: Literal["undefined"] | int | bytes | None = None,
            susp: Literal["undefined"] | int | bytes | None = None,
            fileno: int | None = None,
            *,
            keep: bool | None = None,
        ) -> tuple[bytes, bytes, bytes, bytes, bytes] | None:
            r"""Read and/or set the tty's signal character settings.

            This function returns the current settings as a tuple of one-byte strings,
            as termios reports them, which may be passed back to restore them.

            Use the string 'undefined' to unmap keys from their signals.
            The value None is used when no change is being made.
            Setting signal keys is done using the integer ascii
            code for the key, eg.  3 for CTRL+C, or its one-byte string, eg. b"\x03".

            The keys change at once, without waiting for output that is still being sent.

            Each start of the screen saves the settings the terminal has then, and its stop puts them back,
            so a change made while the screen runs lasts until it stops,
            and one made while it is stopped stays after the next run.

            With ``keep=True``, the screen also sets the keys this call changes again each time it starts, until a
            later call with *keep* changes them. ``keep=False`` sets the keys the call names and stops keeping them,
            so passing the keys this method returned before releases what an earlier call kept.
            Without *keep* the kept keys stay as they are.
            On a screen that is not running, a call with *keep* only changes what is kept and leaves the terminal as
            it is: the next start saves the keys the terminal has then and sets the kept ones, and its stop puts the
            saved ones back. So keeping keys before a run and releasing them after it, on the thread that starts and
            stops the screen, leaves the terminal's own keys. *fileno* has no effect on such a call: kept keys are
            set on the terminal the screen reads.
            The kept keys are set again also after a start the application does not make itself,
            such as the screen's restart after a suspend.

            Without *fileno* it acts on the terminal the screen reads: :data:`sys.stdin`,
            or the input a raw screen was given.

            :raises TypeError: on a screen that is not running, a key given with *keep* is no signal key.
            :raises ValueError: on a screen that is not running, an integer key given with *keep* is outside 0 to 255.
            """
            with self._signal_keys_lock:
                if self._kept_while_stopped((intr, quit, start, stop, susp), keep):
                    intr = quit = start = stop = susp = keep = None  # noqa: A001
                import termios

                given = (intr, quit, start, stop, susp)
                if fileno is None:
                    fileno = self._tty_fileno()
                if fileno is None or not os.isatty(fileno):
                    if keep is not None:
                        self._keep_signal_keys(given, keep)
                    return None

                tattr = termios.tcgetattr(fileno)
                sattr = tattr[6]
                skeys = (
                    sattr[termios.VINTR],
                    sattr[termios.VQUIT],
                    sattr[termios.VSTART],
                    sattr[termios.VSTOP],
                    sattr[termios.VSUSP],
                )

                # termios reports these keys as bytes, and the tuple returned below is passed back
                # here to restore them, so check the type first: comparing bytes with str raises
                # BytesWarning under `python -bb`.
                if isinstance(intr, str) and intr == "undefined":
                    intr = 0
                if isinstance(quit, str) and quit == "undefined":
                    quit = 0  # noqa: A001
                if isinstance(start, str) and start == "undefined":
                    start = 0
                if isinstance(stop, str) and stop == "undefined":
                    stop = 0
                if isinstance(susp, str) and susp == "undefined":
                    susp = 0

                if intr is not None:
                    tattr[6][termios.VINTR] = intr
                if quit is not None:
                    tattr[6][termios.VQUIT] = quit
                if start is not None:
                    tattr[6][termios.VSTART] = start
                if stop is not None:
                    tattr[6][termios.VSTOP] = stop
                if susp is not None:
                    tattr[6][termios.VSUSP] = susp

                if any(item is not None for item in (intr, quit, start, stop, susp)):
                    # at once: only the control characters change, and waiting for the output to drain would hang
                    # for as long as the output is stopped with ctrl s
                    termios.tcsetattr(fileno, termios.TCSANOW, tattr)
                if keep is not None:
                    self._keep_signal_keys(given, keep)

                return skeys


class ScreenError(Exception):
    """Raised for errors in :class:`BaseScreen` and its subclasses."""


class PaletteEntrySpecs(typing.NamedTuple):
    """The specifications one palette entry is drawn with, one per number of colors.

    The position of each field is the index :meth:`BaseScreen.resolve_attr` takes.
    """

    #: 16 colors
    basic: AttrSpec
    #: monochrome
    mono: AttrSpec
    #: 88 colors
    high_88: AttrSpec
    #: 256 colors
    high_256: AttrSpec
    #: true color
    high_true: AttrSpec


class InputClosedError(RuntimeError):
    """Raised when the screen's input reaches end of file.

    A terminal that hangs up is one cause.
    It is a :exc:`RuntimeError`, so a handler that catches :exc:`RuntimeError` around :meth:`MainLoop.run` catches it
    too.
    """


class BaseScreen(abc.ABC, metaclass=signals.MetaSignals):
    """Base class for Screen classes (display.raw.Screen, ..., etc.)."""

    signals: typing.ClassVar[list[str]] = [UPDATE_PALETTE_ENTRY, INPUT_DESCRIPTORS_CHANGED]

    def __init__(self) -> None:
        """Initialize an unstarted screen with an empty palette."""
        super().__init__()

        self.logger = logging.getLogger(f"{self.__class__.__module__}.{self.__class__.__name__}")

        self._palette: dict[Hashable, PaletteEntrySpecs] = {}
        # resolve_attr() results by (attr, index), and _drawn_attr() results by (attr, index, draws)
        self._resolved_attrs: dict[tuple[Hashable, ...], AttrSpec] = {}
        self._started: bool = False
        # the arguments of the last start, which a start without arguments uses again
        self._start_arguments: tuple[tuple[typing.Any, ...], dict[str, typing.Any]] = ((), {})

    @property
    def started(self) -> bool:
        """Return whether the screen has been started and not yet stopped."""
        return self._started

    @property
    def palette(self) -> Mapping[Hashable, PaletteEntrySpecs]:
        """Return a read-only view of the registered palette entries.

        The view follows later changes to the palette.
        Change the palette with :meth:`register_palette`, :meth:`register_palette_entry`
        and :meth:`remove_palette_entry`.

        >>> from urwid.display.html_fragment import HtmlGenerator
        >>> screen = HtmlGenerator()
        >>> screen.register_palette_entry("title", "white", "dark blue")
        >>> screen.palette["title"].basic
        AttrSpec('white', 'dark blue')

        :returns: per entry name, the specifications it is drawn with; ``None`` names the default attribute.
        """
        return types.MappingProxyType(self._palette)

    def start(self, *args: typing.Any, **kwargs: typing.Any) -> StoppingContext:
        """Set up the screen.

        If the screen has already been started, does nothing.

        May be used as a context manager, in which case :meth:`stop` will
        automatically be called at the end of the block:

            with screen.start():
                ...

        You shouldn't override this method in a subclass; instead, override
        :meth:`_start`.

        The arguments are passed to :meth:`_start` and recorded, also when :meth:`_start` raises.
        A call without arguments starts with the recorded ones, so a screen stopped and started again comes back
        as it was started.
        Before any start was given arguments, :meth:`_start` gets none.
        To go back to the defaults, pass them, such as ``start(alternate_buffer=None)`` on a raw screen,
        which starts in the buffer the screen was made with.
        A call on a started screen changes nothing, also not the record.

        When :meth:`_start` raises, :meth:`_stop` undoes what it set up and the screen is left stopped,
        so nothing that only a started screen sends, such as a window title, reaches a terminal left unprepared.

        :raises BaseException: whatever :meth:`_start` raises,
            or whatever :meth:`_stop` raises while undoing it, with the error of :meth:`_start` as its context.
        """
        if not self._started:
            if args or kwargs:
                # recorded before _start() runs, so a start that failed is repeated the same way
                self._start_arguments = (args, kwargs)
            else:
                args, kwargs = self._start_arguments
            self._started = True
            try:
                self._start(*args, **kwargs)
            except BaseException:
                try:
                    self._stop()
                finally:
                    self._started = False
                    signals.emit_signal(self, INPUT_DESCRIPTORS_CHANGED)
                raise
        return StoppingContext(self)

    def _start(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Perform the actual setup of the screen. Subclasses should override this method."""

    def stop(self) -> None:
        """Tear down the screen if it has been started.

        Emits ``INPUT_DESCRIPTORS_CHANGED`` once the screen is marked stopped,
        so an event loop hooked to the screen stops watching its input.

        You shouldn't override this method; override :meth:`_stop`.
        """
        if not self._started:
            return
        self._stop()
        self._started = False
        signals.emit_signal(self, INPUT_DESCRIPTORS_CHANGED)

    def _stop(self) -> None:
        """Perform actual teardown of the screen. Subclasses should override this method.

        It also runs after a :meth:`_start` that raised, so it undoes only the setup that was done.
        """

    def set_mouse_tracking(self, enable: bool = True) -> None:
        """Enable or disable tracking of mouse movement events. A no-op here; subclasses override it."""

    @abc.abstractmethod
    def draw_screen(self, size: tuple[int, int], canvas: Canvas) -> None:
        """Draw *canvas* of the given *size* to the screen. Subclasses must implement this method."""

    def clear(self) -> None:
        """Clear the screen if possible.

        Force the screen to be completely repainted on the next call to draw_screen().
        """

    def get_cols_rows(self) -> tuple[int, int]:
        """Return the terminal dimensions (num columns, num rows).

        Default (fallback) is 80x24.
        """
        return 80, 24

    def _real_terminals(self, *, started: bool = True) -> tuple[RealTerminal, ...]:
        """Return the started terminals whose signal keys a :class:`~urwid.Terminal` widget under this screen takes.

        It is this screen when it is a :class:`RealTerminal` and started, and none otherwise.
        With *started* false, a stopped terminal counts too.
        """
        return (self,) if isinstance(self, RealTerminal) and (self.started or not started) else ()

    def register_palette(self, palette: Iterable[PaletteEntry], *, replace: bool = False) -> None:
        """Register a set of palette entries.

        With *replace*, the entries that *palette* does not name are removed once all of its entries are registered,
        as :meth:`remove_palette_entry` removes one.
        The ``None`` entry is kept unless *palette* names it, so the screen keeps its default attribute.

        A (name, specs) pair, with specs read from :attr:`palette` earlier, puts that entry back as it was.

        >>> from urwid.display.html_fragment import HtmlGenerator
        >>> screen = HtmlGenerator()
        >>> screen.register_palette([("title", "white", "dark blue"), ("body", "black", "light gray")])
        >>> screen.register_palette([("body", "white", "black")], replace=True)
        >>> list(screen.palette)
        [None, 'body']

        :param palette: a list of (name, like_other_name), (name, :class:`~urwid.display.PaletteEntrySpecs`) or
            (name, foreground, background, mono, foreground_high, background_high) tuples
        :param replace: remove the entries that *palette* does not name
        :raises ScreenError: an entry is neither a 2-, 3-, 4- nor 6-tuple, or copies a name that is not registered yet.
            The entries before it stay registered, and with *replace* no entry is removed.

            The (name, like_other_name) format will copy the settings
            from the palette entry like_other_name, which must appear
            before this tuple in the list.

            The mono and foreground/background_high values are
            optional ie. the second tuple format may have 3, 4 or 6
            values.  See register_palette_entry() for a description
            of the tuple values.
        """
        names: set[Hashable] = {None}
        for item in palette:
            if len(item) in {3, 4, 6}:
                # pyrefly: ignore[bad-argument-type]  # a union of tuples of different lengths
                self.register_palette_entry(*item)
                names.add(item[0])
                continue
            if len(item) != 2:
                raise ScreenError(f"Invalid register_palette entry: {item!r}")
            name, source = item
            if isinstance(source, PaletteEntrySpecs):
                entry = source
            elif source in self._palette:
                entry = self._palette[source]
            else:
                raise ScreenError(f"palette entry '{source}' doesn't exist")
            signals.emit_signal(self, UPDATE_PALETTE_ENTRY, name, *entry)
            self._palette[name] = entry
            self._resolved_attrs.clear()
            names.add(name)
        if not replace:
            return
        for name in [name for name in self._palette if name not in names]:
            self.remove_palette_entry(name)

    def remove_palette_entry(self, name: Hashable) -> None:
        """Remove the palette entry *name*.

        A removed name is drawn in the terminal's default colors, as a name that was never registered is.
        The ``None`` entry can be removed too: the screen's default attribute is then the terminal's default colors.

        >>> from urwid.display.html_fragment import HtmlGenerator
        >>> screen = HtmlGenerator()
        >>> screen.register_palette_entry("title", "white", "dark blue")
        >>> screen.remove_palette_entry("title")
        >>> "title" in screen.palette
        False

        :param name: the entry name.
        :raises ScreenError: no entry is registered as *name*.
        """
        if name not in self._palette:
            raise ScreenError(f"palette entry {name!r} doesn't exist")
        # what the name is drawn with from now on, sent so that displays caching per name draw it again
        default_specs = PaletteEntrySpecs(
            *(AttrSpec(DEFAULT, DEFAULT, colors) for colors in (16, 1, 88, 256, 16777216))
        )
        signals.emit_signal(self, UPDATE_PALETTE_ENTRY, name, *default_specs)
        del self._palette[name]
        self._resolved_attrs.clear()

    def register_palette_entry(
        self,
        name: Hashable,
        foreground: str,
        background: str,
        mono: str | tuple[str, ...] | None = None,
        foreground_high: str | None = None,
        background_high: str | None = None,
    ) -> None:
        """Register a single palette entry.

        :param name: new entry/attribute name, any hashable value; ``None`` names the default attribute

        :param foreground: a string containing a comma-separated foreground
            color and settings

            Color values:
            'default' (use the terminal's default foreground),
            'inherit' (take the color from the enclosing attribute),
            'black', 'dark red', 'dark green', 'brown', 'dark blue',
            'dark magenta', 'dark cyan', 'light gray', 'dark gray',
            'light red', 'light green', 'yellow', 'light blue',
            'light magenta', 'light cyan', 'white'

            Settings:
            'bold', 'italics', 'underline', 'blink', 'standout', 'strikethrough', 'faint', 'overline'

            Some terminals use 'bold' for bright colors.  Most terminals
            ignore the 'blink' setting.  If the color is not given then
            'default' will be assumed.

        :param background: a string containing the background color

            Background color values:
            'default' (use the terminal's default background),
            'inherit' (take the color from the enclosing attribute),
            'black', 'dark red', 'dark green', 'brown', 'dark blue',
            'dark magenta', 'dark cyan', 'light gray'

        :param mono: a comma-separated string containing monochrome terminal
            settings (see "Settings" above.)

            None = no terminal settings (same as 'default')

        :param foreground_high: a string containing a comma-separated
            foreground color and settings, standard foreground
            colors (see "Color values" above) or high-colors may
            be used

            High-color example values:
            '#009' (0% red, 0% green, 60% red, like HTML colors)
            '#fcc' (100% red, 80% green, 80% blue)
            'g40' (40% gray, decimal), 'g#cc' (80% gray, hex),
            '#000', 'g0', 'g#00' (black),
            '#fff', 'g100', 'g#ff' (white)
            'h8' (color number 8), 'h255' (color number 255)

            None = use foreground parameter value

        :param background_high: a string containing the background color,
            standard background colors (see "Background colors" above)
            or high-colors (see "High-color example values" above)
            may be used

            None = use background parameter value
        """
        basic = AttrSpec(foreground, background, 16)

        if isinstance(mono, tuple):
            # old style of specifying mono attributes was to put them in a tuple.  convert to comma-separated string
            mono = ",".join(mono)
        if mono is None:
            mono = DEFAULT
        if basic.foreground_inherit or basic.background_inherit:
            # monochrome has no colors to inherit, but the settings are combined the same way
            mono_settings = [part for part in mono.split(",") if part.strip() not in _DEFAULT_COLOR_NAMES]
            mono_spec = AttrSpec(
                ",".join((INHERIT if basic.foreground_inherit else DEFAULT, *mono_settings)),
                INHERIT if basic.background_inherit else DEFAULT,
                1,
            )
        else:
            mono_spec = AttrSpec(mono, DEFAULT, 1)

        if foreground_high is None:
            foreground_high = foreground
        if background_high is None:
            background_high = background

        high_256 = AttrSpec(foreground_high, background_high, 256)
        high_true = AttrSpec(foreground_high, background_high, 16777216)  # 2**24 is not Literal

        # 'hX' where X > 15 are different in 88/256 color, use
        # basic colors for 88-color mode if high colors are specified
        # in this way (also avoids crash when X > 87)
        def large_h(desc: str) -> bool:
            if not desc.startswith("h"):
                return False
            if "," in desc:
                desc = desc.split(",", 1)[0]
            num = int(desc[1:], 10)
            return num > 15

        if large_h(foreground_high) or large_h(background_high):
            high_88 = basic
        else:
            high_88 = AttrSpec(foreground_high, background_high, 88)

        entry = PaletteEntrySpecs(basic, mono_spec, high_88, high_256, high_true)
        signals.emit_signal(self, UPDATE_PALETTE_ENTRY, name, *entry)
        self._palette[name] = entry
        self._resolved_attrs.clear()

    def resolve_attr(self, attr: Hashable, index: int) -> AttrSpec:
        """Return the :class:`AttrSpec` to draw a canvas run with display attribute *attr*.

        Starting from the palette entry of ``None``, each layer of *attr* (a palette name, an :class:`AttrSpec`
        or a :class:`LayeredAttr`), outermost first, is placed over the result so far with
        :meth:`AttrSpec.layered_over`. A name missing from the palette is drawn with 'default' colors,
        hiding the layers under it.
        At index 2 the layers are placed in 88-color mode; at any other index each color keeps its kind,
        so layers of different color modes give a palette entry beside a 24-bit color.

        :param attr: display attribute of a canvas run
        :param index: position in the palette entry tuple: 0 for 16 colors, 1 for monochrome,
            2 for 88 colors, 3 for 256 colors, 4 for true color
        :raises IndexError: *index* is outside 0-4 and a layer is a palette name.
        """
        key = (attr, index)
        if (found := self._resolved_attrs.get(key)) is not None:
            return found
        # 88-color numbers differ from 256-color ones, so an 88-color screen keeps its own encoding
        return self.__remember(key, self.__layered(attr, index, colors=88 if index == 2 else None))

    def _drawn_attr(self, attr: Hashable, index: int, draws: _depth.Draws) -> AttrSpec:
        """Return the :class:`AttrSpec` a display that draws *draws* colors draws a canvas run with *attr* in.

        The layers of *attr* are placed as :meth:`resolve_attr` places them, with the palette entries of *index*,
        but each color keeps its kind at every index.
        The result is then converted once to the colors the display draws: a color it has is kept, and any other is
        approximated by the nearest one it has.
        When a subclass overrides :meth:`resolve_attr`, its result is the one converted.

        :param attr: display attribute of a canvas run
        :param index: position in the palette entry tuple, as for :meth:`resolve_attr`
        :param draws: the colors the display draws: 1, 8 (the curses color pairs), 16, 88, 256 or 2**24
        :raises IndexError: *index* is outside 0-4 and a layer is a palette name.
        """
        key = (attr, index, draws)
        if (found := self._resolved_attrs.get(key)) is not None:
            return found
        if type(self).resolve_attr is not BaseScreen.resolve_attr:
            spec = self.resolve_attr(attr, index)
        else:
            spec = self.__layered(attr, index, colors=None)
        return self.__remember(key, _depth.convert(spec, draws))

    def __layered(self, attr: Hashable, index: int, *, colors: Literal[88] | None) -> AttrSpec:
        """Return the layers of *attr* placed over each other with :meth:`AttrSpec.layered_over` in *colors*."""
        return _layered(
            attr,
            lambda name: entry[index] if (entry := self._palette.get(name)) is not None else None,
            colors=colors,
            logger=self.logger,
        )

    def __remember(self, key: tuple[Hashable, ...], result: AttrSpec) -> AttrSpec:
        """Keep *result* in the bounded cache of resolved attributes under *key*, and return it."""
        if len(self._resolved_attrs) >= _RESOLVED_ATTRS_LIMIT:
            self._resolved_attrs.clear()
        self._resolved_attrs[key] = result
        return result


def _layered(
    attr: Hashable,
    lookup: Callable[[Hashable], AttrSpec | None],
    *,
    colors: Literal[88] | None,
    logger: logging.Logger,
) -> AttrSpec:
    """Return the layers of *attr* placed over each other with :meth:`AttrSpec.layered_over` in *colors*.

    A layer that is a name is replaced by what *lookup* gives for it.
    The ``None`` layer is under every attribute and is skipped when *lookup* has nothing for it.
    Any other name *lookup* has nothing for is drawn with 'default' colors, hiding the layers under it.

    :param attr: a name, an :class:`AttrSpec`, a :class:`LayeredAttr` or ``None``.
    :param lookup: the :class:`AttrSpec` of a name, or ``None`` for a name it does not define.
    :param colors: the color mode :meth:`AttrSpec.layered_over` places the layers in.
    :param logger: where an undefined name is reported, at debug level.
    """
    if isinstance(attr, LayeredAttr):
        layers: tuple[Hashable, ...] = (*attr.layers, None)
    elif attr is None:
        layers = (None,)
    else:
        layers = (attr, None)
    result: AttrSpec | None = None
    for layer in reversed(layers):
        if isinstance(layer, AttrSpec):
            spec = layer
        elif (found := lookup(layer)) is not None:
            spec = found
        elif layer is None:
            continue
        else:
            logger.debug(f"Undefined attribute: {layer!r}")
            spec = AttrSpec(DEFAULT, DEFAULT)
        result = spec if result is None else spec.layered_over(result, colors=colors)
    return AttrSpec(DEFAULT, DEFAULT) if result is None else result
