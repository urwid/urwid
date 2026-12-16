# Urwid screen that draws one view on several screens
#    Copyright (C) 2026  urwid contributors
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

"""The attached screens of :class:`Screen`, their failures and the calls passed on to them."""

from __future__ import annotations

import contextlib
import typing

from urwid import signals
from urwid.display.common import (
    MOUSE_DRAG_INTERRUPTED,
    STARTED_SCREENS_CHANGED,
    BaseScreen,
    RealTerminal,
)
from urwid.display.escape import _checked_progress

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Iterable, Iterator

    from urwid.display.common import PaletteEntrySpecs
    from urwid.display.common._screen import _SignalKeys
    from urwid.display.escape._sequences import ProgressState

    _Input = str | tuple[str, int, int, int]
    # (name, foreground, background, ...), (name, like_other_name) or (name, PaletteEntrySpecs)
    _PaletteEntry = tuple[typing.Any, ...]


class _AttachedScreens(BaseScreen):  # pylint: disable=abstract-method  # _MultiScreenView draws
    """The attached screens of :class:`Screen`, their failures and the calls passed on to them."""

    _screens: list[BaseScreen]
    _read_only: set[BaseScreen]
    _kept_features: dict[str, tuple[tuple[typing.Any, ...], dict[str, typing.Any]]]
    _mouse_tracking: bool | None
    _signal_handler_setter: Callable[..., typing.Any] | None
    _started_screens: tuple[BaseScreen, ...]
    _pressed_on: dict[int, BaseScreen]
    _handler_error: BaseException | None
    _checking_depth: int = 0
    _kept_signal_keys: _SignalKeys
    _kept_through: dict[BaseScreen, tuple[bool, bool, bool, bool, bool]]

    @property
    def screens(self) -> tuple[BaseScreen, ...]:
        """Return the attached screens, in the order they were attached."""
        return tuple(self._screens)

    def _real_terminals(self, *, started: bool = True) -> tuple[RealTerminal, ...]:
        """Return the started terminals of the attached screens, in the order of :attr:`screens`.

        With *started* false, the stopped ones count too.
        """
        # pylint: disable-next=protected-access  # BaseScreen's own method, called on each attached screen
        return tuple(terminal for screen in self._screens for terminal in screen._real_terminals(started=started))

    def tty_signal_keys(
        self,
        intr: typing.Literal["undefined"] | int | bytes | None = None,
        quit: typing.Literal["undefined"] | int | bytes | None = None,  # noqa: A002  # pylint: disable=redefined-builtin
        start: typing.Literal["undefined"] | int | bytes | None = None,
        stop: typing.Literal["undefined"] | int | bytes | None = None,
        susp: typing.Literal["undefined"] | int | bytes | None = None,
        *,
        keep: bool | None = None,
    ) -> dict[RealTerminal, tuple[bytes, bytes, bytes, bytes, bytes] | None]:
        """Read and/or set the signal keys of every terminal attached at any depth.

        Each attached terminal gets the call as :meth:`RealTerminal.tty_signal_keys` describes,
        and an attached multi-screen passes it on to its own.
        A call without *keep* leaves a stopped terminal as it is, since another program may own it.
        With ``keep=True`` the keys are kept for the screens attached later too.
        ``keep=False`` with keys sets them and stops keeping them.
        ``keep=False`` with no keys, and a detach, stop keeping every key kept through this screen,
        and a running terminal gets the values it had when it started.
        An attached multi-screen then releases every key it keeps, also those kept on it directly.
        Every terminal gets the call before a failure is raised.

        :returns: the keys of each started terminal before the call, ``None`` for one on no tty.
        :raises Exception: the failure of the one terminal that failed, such as ``termios.error``.
        :raises ExceptionGroup: the failures, when more than one terminal failed.
        """
        keys: _SignalKeys = (intr, quit, start, stop, susp)
        # first, so that a screen attached meanwhile gets the keep too
        if keep is not None:
            if not keep and keys == (None,) * 5:
                self._kept_signal_keys = (None,) * 5
            else:
                self._kept_signal_keys = typing.cast(
                    "_SignalKeys",
                    tuple(
                        now if key is None else key if keep else None
                        for key, now in zip(keys, self._kept_signal_keys, strict=True)
                    ),
                )
        found: dict[RealTerminal, tuple[bytes, bytes, bytes, bytes, bytes] | None] = {}
        errors: list[Exception] = []
        for screen in tuple(self._screens):
            try:
                found.update(self._pass_signal_keys(screen, keys, keep))
            except Exception as exc:  # noqa: BLE001  # every terminal gets the call first
                errors.append(exc)
        if len(errors) == 1:
            raise errors[0]
        if errors:
            raise ExceptionGroup("terminals failed to give or set their signal keys", errors)
        return found

    def _pass_signal_keys(
        self,
        screen: BaseScreen,
        keys: _SignalKeys,
        keep: bool | None,
    ) -> dict[RealTerminal, tuple[bytes, bytes, bytes, bytes, bytes] | None]:
        """Pass a :meth:`tty_signal_keys` call to the attached *screen*, recording which keys it keeps through here.

        :returns: what the call read, for the started terminals.
        :raises Exception: the failure of *screen*'s terminals.
        """
        if isinstance(screen, _AttachedScreens):
            return screen.tty_signal_keys(*keys, keep=keep)
        if not isinstance(screen, RealTerminal) or (keep is None and not screen.started):
            # a stopped terminal is usually another program's until it starts again: only a keep reaches it
            return {}
        named = tuple(key is not None for key in keys)
        kept = self._kept_through.get(screen, (False,) * 5)
        if keep is False and not any(named):
            try:
                current = screen.tty_signal_keys() if screen.started else None
            finally:
                # released also when the tty cannot be read
                self._kept_through.pop(screen, None)
                if any(kept):
                    screen._release_kept_signal_keys(kept)  # pylint: disable=protected-access  # the display package's
        else:
            current = screen.tty_signal_keys(*keys, keep=keep)
            if keep is not None:
                through = tuple(keep if name else was for name, was in zip(named, kept, strict=True))
                if any(through):
                    self._kept_through[screen] = typing.cast("tuple[bool, bool, bool, bool, bool]", through)
                else:
                    self._kept_through.pop(screen, None)
        return {screen: current} if screen.started else {}

    def _descendants(self) -> Iterator[BaseScreen]:
        """Yield the attached screens, and those of each attached multi-screen, at every depth."""
        for screen in self._screens:
            yield screen
            if isinstance(screen, _AttachedScreens):
                yield from screen._descendants()  # pylint: disable=protected-access  # the same class

    def _started_descendants(self) -> Iterator[BaseScreen]:
        """Yield the started attached screens, and those of each started attached multi-screen, at every depth."""
        for screen in self._screens:
            if screen.started:
                yield screen
                if isinstance(screen, _AttachedScreens):
                    yield from screen._started_descendants()  # pylint: disable=protected-access  # the same class

    def _screens_changed(self, *, always: bool = False) -> None:
        """Send STARTED_SCREENS_CHANGED when the attached screens that are started changed since it was last sent.

        With *always*, it is sent anyway, as after an attach or a detach.
        ``MOUSE_DRAG_INTERRUPTED`` is sent last when a screen a mouse press came from is no longer started below,
        also when a handler of the first signal raises.
        """
        started = tuple(screen for screen in self._screens if screen.started)
        try:
            if always or started != self._started_screens:
                self._started_screens = started
                self._emit(STARTED_SCREENS_CHANGED)
        finally:
            self._check_drags()

    def _check_drags(self) -> None:
        """Send ``MOUSE_DRAG_INTERRUPTED`` when a screen a mouse press came from is no longer started below.

        The main loop then ends every drag, so the presses are forgotten.
        """
        if self._pressed_on and not set(self._pressed_on.values()) <= set(self._started_descendants()):
            self._pressed_on.clear()
            self._emit(MOUSE_DRAG_INTERRUPTED)

    def _emit(self, name: str) -> None:
        """Send the signal *name*.

        An exception its handlers raise is recorded as the main loop's, not a screen's.
        Its handlers, such as the main loop's end of a drag, may run inside a callback of an attached screen.
        """
        try:
            signals.emit_signal(self, name)
        except BaseException as exc:
            self._main_loop_raised(exc)
            raise

    def _main_loop_raised(self, exc: BaseException) -> None:
        """Record *exc* as the main loop's own exception, when a block that checks for it runs."""
        if self._checking_depth:
            self._handler_error = exc

    @contextlib.contextmanager
    def _checking(self) -> Iterator[None]:
        """Check for the main loop's exception inside the block.

        The exception is recorded for :meth:`_failed` inside the block and forgotten when the outermost block ends.
        """
        self._checking_depth += 1
        try:
            yield
        finally:
            self._checking_depth -= 1
            if not self._checking_depth:
                self._handler_error = None

    def _failed(self, screen: BaseScreen, exc: Exception) -> None:
        """Hand *exc* to :meth:`screen_failed`.

        An exception the main loop's own code raised through *screen* is raised again instead.

        :raises Exception: *exc*, when it is the main loop's, or as :meth:`screen_failed` raises it.
        """
        if exc is self._handler_error:
            self._handler_error = None
            raise exc
        self.screen_failed(screen, exc)

    def screen_failed(self, screen: BaseScreen, exc: Exception) -> None:
        """Handle *exc*, raised by the attached *screen*.

        It is raised while *screen* is started, drawn, erased or stopped, while it gives its size,
        or by a callback it registered with the event loop, such as the one that reads its input.

        The default raises *exc* again, as a single screen would.
        A subclass may detach *screen* and return: the other screens are then still served.

        :raises Exception: *exc*, by default.
        """
        raise exc

    def set_mouse_tracking(self, enable: bool = True) -> None:
        """Set the mouse tracking of every attached screen, and of the screens attached later.

        A screen attached with ``read_only`` keeps its mouse tracking off.
        """
        self._mouse_tracking = enable
        for screen in self._screens:
            if screen not in self._read_only:
                screen.set_mouse_tracking(enable)

    def set_input_timeouts(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Set the input timeouts of the attached screens that have them."""
        for screen in self._screens:
            if hasattr(screen, "set_input_timeouts"):
                screen.set_input_timeouts(*args, **kwargs)

    def clear(self) -> None:
        """Make every attached screen draw its whole frame again at the next draw."""
        for screen in self._screens:
            screen.clear()

    @property
    def terminal_default_colors(self) -> tuple[str | None, str | None]:
        """Return the default foreground and background colors of the first attached terminal that knows them.

        The pair comes whole from the first screen in the order of :attr:`screens`
        that is started, has ``terminal_default_colors`` and knows at least one of the two.
        Without one, both are None.
        They are the defaults of that one terminal.
        Another attached terminal may draw other defaults.
        They are read anew on each access, as the screens learn them from their terminals' replies.
        """
        for screen in self._screens:
            colors: tuple[str | None, str | None] = getattr(screen, "terminal_default_colors", (None, None))
            if screen.started and colors != (None, None):
                return colors
        return None, None

    # the features of a terminal that are no part of the view, up to copy_to_clipboard(): each attached screen
    # that has the method gets the call, and one that fails is logged, while the others still get it

    def set_title(self, title: str | None) -> None:
        """Set the title on every attached screen that shows one.

        Each screen that has ``set_title()`` gets it, whether started or not, and a screen that attaches later
        gets the last title set, None included.
        A screen that fails to set it is logged as an error, and the other screens still get it.

        :param title: the title, or None to give each screen back the title it had before.
        """
        no_keywords: dict[str, typing.Any] = {}
        self._kept_features["set_title"] = ((title,), no_keywords)
        for screen in tuple(self._screens):
            self._pass_on(screen, "set_title", title)

    def set_progress(self, state: ProgressState | None, *, percent: int = 0) -> None:
        """Show the progress of a task on every attached screen that shows one.

        Each screen that has ``set_progress()`` gets it, whether started or not, and a screen that attaches later
        gets the last progress set, None included.
        A screen that fails to show it is logged as an error, and the other screens still get it.

        :param state: ``"normal"``, ``"error"`` or ``"paused"`` with *percent*, ``"indeterminate"`` for a task whose
            progress is not known, or None to remove the progress.
        :param percent: how much of the task is done, from 0 to 100; ``"indeterminate"`` and None ignore it.
        :raises TypeError: *percent* is not an integer, for a state that takes it.
        :raises ValueError: *percent* is outside 0 to 100, for a state that takes it.
            Also raised when *state* is none of the states.
        """
        _checked_progress(state, percent)
        self._kept_features["set_progress"] = ((state,), {"percent": percent})
        for screen in tuple(self._screens):
            self._pass_on(screen, "set_progress", state, percent=percent)

    def bell(self) -> None:
        """Ring the bell of every started attached screen that has one.

        A screen that fails to ring it is logged as an error, and the other screens still ring.
        """
        self._pass_on_started("bell")

    def notify(self, title: str, body: str = "") -> None:
        """Show a desktop notification with *title* and *body* through every started attached screen that can.

        A screen that fails to show it is logged as an error, and the other screens still show it.
        """
        self._pass_on_started("notify", title, body)

    def copy_to_clipboard(self, text: str) -> None:
        """Copy *text* to the clipboard through every started attached screen that can.

        A screen that fails to copy it is logged as an error, and the other screens still copy it.
        """
        self._pass_on_started("copy_to_clipboard", text)

    def _pass_on_started(self, name: str, *args: typing.Any) -> None:
        """Call the method *name* with *args* on every started attached screen."""
        for screen in tuple(self._screens):
            if screen.started:
                self._pass_on(screen, name, *args)

    def _pass_on(self, screen: BaseScreen, name: str, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Call the method *name* of *screen* when it has one, logging a failure."""
        method = getattr(screen, name, None)
        if method is None:
            return
        try:
            method(*args, **kwargs)
        except Exception:
            self.logger.exception(f"{screen!r} failed to {name.replace('_', ' ')}")

    @property
    def signal_handler_setter(self) -> Callable[..., typing.Any] | None:
        """Return the function the attached screens set their signal handlers with."""
        return self._signal_handler_setter

    @signal_handler_setter.setter
    def signal_handler_setter(self, setter: Callable[..., typing.Any]) -> None:
        self._signal_handler_setter = setter
        for screen in self._screens:
            if hasattr(screen, "signal_handler_setter"):
                typing.cast("typing.Any", screen).signal_handler_setter = setter

    # palette: a change reaches the attached screens as the resolved entry, which each draws at its own depth

    def register_palette_entry(self, name: Hashable, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Register a palette entry here and on every attached screen, as :meth:`BaseScreen.register_palette_entry`."""
        super().register_palette_entry(name, *args, **kwargs)
        self._forward((name,))

    def register_palette(self, palette: Iterable[_PaletteEntry], *, replace: bool = False) -> None:
        """Register palette entries here and on every attached screen, as :meth:`BaseScreen.register_palette`.

        The entries registered before an invalid one reach the attached screens too.

        :raises ScreenError: an entry is invalid, as for :meth:`BaseScreen.register_palette`.
        """
        palette = list(palette)
        try:
            super().register_palette(palette, replace=replace)
        finally:
            # the longer entries went through register_palette_entry() already
            self._forward(item[0] for item in palette if len(item) == 2 and item[0] in self.palette)

    def remove_palette_entry(self, name: Hashable) -> None:
        """Remove a palette entry here and on the attached screens that have it.

        :raises ScreenError: no entry is registered as *name* here.
        """
        super().remove_palette_entry(name)
        for screen in self._screens:
            if name in screen.palette:
                screen.remove_palette_entry(name)

    def _forward(self, names: Iterable[Hashable]) -> None:
        """Register the entries *names* of this palette on every attached screen."""
        entries: list[tuple[Hashable, PaletteEntrySpecs]] = [(name, self.palette[name]) for name in names]
        if not entries:
            return
        for screen in self._screens:
            screen.register_palette(entries)
