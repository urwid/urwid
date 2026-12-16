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


"""The child process or transport behind :class:`Terminal`: starting it, its input and output, ending it."""

from __future__ import annotations

import atexit
import contextlib
import logging
import os
import platform
import selectors
import stat
import struct
import sys
import threading
import time
import typing
import weakref

from urwid import _deprecation, event_loop, signals
from urwid.display import RealTerminal
from urwid.display.common import STARTED_SCREENS_CHANGED, BaseScreen
from urwid.display.escape import window_size_report
from urwid.vterm import _conpty, _pty
from urwid.vterm._transport import InputClosedError, SessionClosedError, TerminalTransport
from urwid.widget import Widget

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Iterable, Iterator

    from urwid.canvas.term import (
        TermCanvas,
        TermModes,
    )
    from urwid.canvas.term._state import TermType

    class _WatchLoop(typing.Protocol):
        """Loop the pty is watched on: an event loop or a :class:`urwid.MainLoop`."""

        def watch_file(self, fd: int, callback: Callable[[], typing.Any]) -> typing.Any:
            """Call *callback* when *fd* is readable and return a handle for :meth:`remove_watch_file`."""

        def remove_watch_file(self, handle: typing.Any) -> object:
            """Stop the watch :meth:`watch_file` returned *handle* for."""


EOF = b""

#: the most bytes of the child's input kept while the pty does not take them; more is dropped, so a child that sends
#: queries and never reads its input cannot make the widget keep the replies without bound
_UNSENT_INPUT_LIMIT: typing.Final = 1 << 20
#: seconds between tries to write the rest of the child's input while the pty does not take it
_UNSENT_RETRY_DELAY: typing.Final = 0.05
#: seconds a size waits for the input typed before it, which a peer that stopped reading never takes
_HELD_SIZE_LIMIT: typing.Final = 1.0


class _MasterView(TerminalTransport):
    """The pty master that a subclass assigned to :attr:`Terminal.master` itself, read through the transport calls.

    The widget owns no child behind it: :meth:`close` does nothing, and :meth:`Terminal.terminate` ends the child.
    The master may be blocking, so a read waits for nothing and a write is non-blocking for that write only.
    """

    __slots__ = ("_widget",)

    def __init__(self, widget: _TerminalSession) -> None:
        self._widget = widget

    def start(self, width: int, height: int) -> None:
        """Refuse to start: the subclass started its child itself.

        :raises RuntimeError: always.
        """
        raise RuntimeError("the child of a pty master assigned by hand is started by its subclass")

    def fileno(self) -> int:
        """Return the master."""
        return typing.cast("int", self._widget.master)

    def read(self) -> bytes | None:
        """Read what arrived, only when the master is readable.

        :raises OSError: as :func:`urwid.vterm._pty.read`.
        """
        with selectors.DefaultSelector() as selector:
            selector.register(self.fileno(), selectors.EVENT_READ)
            if not selector.select(0):
                return None
        return _pty.read(self.fileno())

    def write(self, data: bytes) -> int:
        """Write what the master takes now.

        :raises SessionClosedError: the child side of the pty is closed.
        :raises OSError: as :func:`urwid.vterm._pty.write`.
        """
        return _pty.write_to_blocking(self.fileno(), data)

    def resize(self, width: int, height: int) -> None:
        """Set the pty's size.

        :raises OSError: as :func:`urwid.vterm._pty.set_size`.
        """
        _pty.set_size(self.fileno(), width, height)

    def close(self) -> None:
        """Do nothing: :meth:`Terminal.terminate` ends the child and closes the master."""


_LOGGER: typing.Final = logging.getLogger(__name__)

#: the Linux ioctl TIOCGDEV, _IOR('T', 0x32, unsigned int), which returns the device of the terminal a descriptor is
#: open on; the machines whose ioctl numbers mark a read with 2 rather than 1 encode it differently
_TIOCGDEV: typing.Final = (
    0x40045432 if platform.machine().startswith(("ppc", "powerpc", "mips", "sparc", "alpha")) else 0x80045432
)


class _SignalKeys:
    """The signal keys of each tty a screen reads, taken from it while a Terminal widget on it has the focus.

    A widget takes them through screens that are a :class:`RealTerminal`, or ``None`` for the tty :data:`sys.stdin`
    is on, and can hold several, one per take.
    Screens and ``None`` that read one tty share its keys: they are saved when the first widget takes them,
    and given back when the last one does.
    A widget collected while it has the keys gives nothing back, so its screen keeps turning them off at each start
    until another widget takes and gives back keys through it.
    A widget that took them through a screen sending ``STARTED_SCREENS_CHANGED``, such as a
    :class:`~urwid.display.multi.Screen`, follows it: a terminal that starts under it gives its keys up,
    and one that is detached has its take given back.
    """

    __slots__ = ("_connected", "_followed", "_holders", "_lock", "_saved")

    def __init__(self) -> None:
        """Start with no widget holding keys and none saved."""
        # widgets on different threads change their focus; the lock is also held across the termios calls, which
        # return at once unless the tty's output is stopped, so that a save and a change happen as one step
        self._lock = threading.Lock()
        # each widget that has the keys taken, with the tty and the screen of each take (the screen None for stdin);
        # one collected while it has them gives nothing back, since giving the keys back from a finaliser would change
        # the tty wherever garbage collection runs
        self._holders: weakref.WeakKeyDictionary[
            _TerminalSession,
            tuple[tuple[Hashable, weakref.ref[RealTerminal] | None], ...],
        ] = weakref.WeakKeyDictionary()
        # the keys of each tty before the first widget took them, kept until the last one gives them back
        self._saved: dict[Hashable, tuple[bytes, bytes, bytes, bytes, bytes] | None] = {}
        # the screen each widget follows, connected to its STARTED_SCREENS_CHANGED while one widget follows it
        self._followed: weakref.WeakKeyDictionary[_TerminalSession, weakref.ref[BaseScreen]] = (
            weakref.WeakKeyDictionary()
        )
        # the screens connected to, recorded apart from the followers, which a collected widget leaves without notice
        self._connected: weakref.WeakSet[BaseScreen] = weakref.WeakSet()

    def _held(self) -> Iterator[tuple[Hashable, weakref.ref[RealTerminal] | None]]:
        """Yield the tty and the screen of every take that a widget still holds."""
        for takes in self._holders.values():
            yield from takes

    @staticmethod
    def _tty(terminal: RealTerminal) -> Hashable:
        """Return what identifies the tty of *terminal*: its device, or ``None`` for one without a descriptor."""
        if sys.platform == "win32":
            return "console"  # the keys are a mode of the console the process is attached to
        try:
            # a protected member of the display package, which urwid.vterm is part of
            fileno = terminal._tty_fileno()  # pylint: disable=protected-access
            if fileno is None:
                return None
            status = os.fstat(fileno)
            if not stat.S_ISCHR(status.st_mode):
                return (status.st_dev, status.st_ino)
        except (OSError, ValueError):  # no descriptor, or a closed one: there are no keys to change
            return None
        # /dev/tty (5, 0) names the controlling terminal of whichever process opens it
        if sys.platform == "linux" and status.st_rdev == os.makedev(5, 0):
            import fcntl  # pylint: disable=import-outside-toplevel  # no such module on Windows

            # a kernel that refuses the call leaves /dev/tty and the terminal it stands for as two ttys, as elsewhere
            with contextlib.suppress(OSError):
                device: int = struct.unpack("I", fcntl.ioctl(fileno, _TIOCGDEV, bytes(4)))[0]
                return device
        return status.st_rdev

    def take(
        self,
        widget: _TerminalSession,
        terminal: RealTerminal | None,
    ) -> tuple[bytes, bytes, bytes, bytes, bytes] | None:
        """Take the keys of the tty of *terminal* for *widget*, in addition to those it already holds.

        The keys are saved when no widget has taken them before, and turned off each time.
        Through a screen the take is recorded on it, so the screen turns them all off again each time it starts
        while the widget has them.
        Keys saved earlier are kept, so a widget collected while it had them does not make the next one save
        the taken keys as the original ones.

        :returns: the keys from before the first widget took them, ``None`` when there is no tty.
        """
        with self._lock:
            return self._take_locked(widget, terminal)

    def _take_locked(
        self,
        widget: _TerminalSession,
        terminal: RealTerminal | None,
    ) -> tuple[bytes, bytes, bytes, bytes, bytes] | None:
        """Do :meth:`take` with the lock held."""
        real = terminal if terminal is not None else RealTerminal()
        tty = self._tty(real)
        if tty not in self._saved:
            self._saved[tty] = real.tty_signal_keys()
        try:
            if terminal is not None:
                terminal._take_signal_keys()  # pylint: disable=protected-access
            else:
                real.tty_signal_keys(*(["undefined"] * 5))  # type: ignore[arg-type]
        except BaseException:
            # a failed change left the keys as they were; with no holder, nothing would give back what was saved
            if not any(held == tty for held, _ in self._held()):
                del self._saved[tty]
            raise
        take = (tty, weakref.ref(terminal) if terminal is not None else None)
        self._holders[widget] = (*self._holders.get(widget, ()), take)
        return self._saved[tty]

    def give_back(self, widget: _TerminalSession) -> None:
        """Give back every key *widget* took.

        They go back to the tty when no other widget has them and they are still turned off, as the takes left them.
        Keys a screen put back when it stopped, or set since, are left as they are.
        Each screen the widget took them through stops turning them off at its starts once no widget holds them
        through it.
        Each tty is given its keys back even when another one fails.
        The widget stops following the screen it took them through, and once no widget follows that screen,
        the registry disconnects from it.
        Nothing happens for a widget that neither holds keys nor follows a screen.

        :raises Exception: the error of the one tty that could not be read or changed, such as ``termios.error``.
        :raises ExceptionGroup: the errors, when more than one tty failed.
        """
        with self._lock:
            followed = self._followed.pop(widget, None)
            screen = None if followed is None else followed()
            if screen is not None:
                self._disconnect_unfollowed(screen)
            errors = self._give_back_locked(self._holders.pop(widget, ()))
        if len(errors) == 1:
            raise errors[0]
        if errors:
            raise ExceptionGroup("ttys failed to get their signal keys back", errors)

    def _give_back_locked(self, takes: Iterable[tuple[Hashable, weakref.ref[RealTerminal] | None]]) -> list[Exception]:
        """Give back the keys of *takes*, which no widget holds any longer, with the lock held.

        :returns: the error of each tty that could not be read or changed.
        """
        takes = tuple(takes)
        # what gives each tty its keys back: a live screen of one of the takes on it, or stdin's terminal
        restorers: dict[Hashable, RealTerminal | None] = {}
        for tty, screen_ref in takes:
            if restorers.get(tty) is None:
                restorers[tty] = RealTerminal() if screen_ref is None else screen_ref()
        errors: list[Exception] = []
        for tty, screen_ref in reversed(takes):
            screen = None if screen_ref is None else screen_ref()
            if screen is not None and not any(ref is not None and ref() is screen for _, ref in self._held()):
                # its starts set what the application keeps again; the keys on the tty go back below, or by its stop
                screen._give_back_signal_keys()  # pylint: disable=protected-access
            if any(held == tty for held, _ in self._held()):
                continue
            saved = self._saved.pop(tty, None)
            real = restorers[tty]
            if not saved or real is None:  # no tty, or every screen on it is gone together with its input
                continue
            try:
                current = real.tty_signal_keys()
                if not current:
                    continue
                if not isinstance(real, BaseScreen) or real.started:
                    # each key still off gets back the value it had when the screen started, before what the
                    # application keeps, or else the one saved at the take; one set otherwise since stays as it is
                    # pylint: disable-next=protected-access  # the display package's record
                    own = (real._old_signal_keys if isinstance(real, BaseScreen) else None) or saved
                    back = typing.cast(
                        "tuple[bytes | None, bytes | None, bytes | None, bytes | None, bytes | None]",
                        tuple(old if key in {b"\x00", 0} else None for key, old in zip(current, own, strict=True)),
                    )
                    real.tty_signal_keys(*back)
                    if isinstance(real, BaseScreen):
                        # then what the application keeps, also what it kept while the keys were taken
                        real._set_kept_signal_keys()  # pylint: disable=protected-access
                elif all(key in {b"\x00", 0} for key in current):
                    # a stopped screen put back the keys of its start, unless the tty still has them all off
                    real.tty_signal_keys(*saved)
            except Exception as exc:  # noqa: BLE001  # every tty gets its keys back first
                errors.append(exc)
        return errors

    def take_through(
        self,
        widget: _TerminalSession,
        screen: BaseScreen,
    ) -> tuple[tuple[bytes, bytes, bytes, bytes, bytes] | None, ...]:
        """Take the keys of every terminal under *screen* for *widget*, and follow *screen* when it tells of changes.

        The takes and the follow are one step, so a change *screen* tells of from another thread is not missed.
        A screen that sends ``STARTED_SCREENS_CHANGED`` is followed until :meth:`give_back`.
        A widget that ended takes nothing, so keys taken after its last give-back are not left off.
        When one take fails, the takes before it are given back.

        :returns: what :meth:`take` returns, for each terminal in order.
        :raises BaseException: the failure to take a terminal's keys, such as ``termios.error``, or an interrupt.
            A failure to give back the keys already taken is added to it as a note.
        """
        with self._lock:
            if widget.terminated:
                return ()
            try:
                # a protected member of the display package, which urwid.vterm is part of
                terminals = screen._real_terminals()  # pylint: disable=protected-access
                saved = tuple(self._take_locked(widget, terminal) for terminal in terminals)
            except BaseException as exc:
                for failed in self._give_back_locked(self._holders.pop(widget, ())):
                    exc.add_note(f"Giving back the signal keys already taken failed too: {failed!r}")
                raise
            if STARTED_SCREENS_CHANGED in getattr(type(screen), "signals", ()):
                if screen not in self._connected:
                    # a weak argument: the registry keeps nothing of the screen alive
                    signals.connect_signal(
                        screen, STARTED_SCREENS_CHANGED, _followed_screen_changed, weak_args=(screen,)
                    )
                    self._connected.add(screen)
                self._followed[widget] = weakref.ref(screen)
            return saved

    def _disconnect_unfollowed(self, screen: BaseScreen) -> None:
        """Disconnect from *screen* when no widget follows it any longer, with the lock held."""
        if screen in self._connected and not any(ref() is screen for ref in self._followed.values()):
            signals.disconnect_signal(screen, STARTED_SCREENS_CHANGED, _followed_screen_changed, weak_args=(screen,))
            self._connected.discard(screen)

    def refresh(self, screen: BaseScreen) -> None:
        """Take the keys of the terminals that started under *screen*, and give back those detached from it.

        This is done for each widget that follows *screen*.
        A terminal that stopped and is still attached keeps its take, so it turns its keys off again as it starts.
        A failure is logged, and the other terminals and widgets are still served.
        """
        with self._lock:
            # a widget collected while it followed *screen* leaves the connection for this call to drop
            self._disconnect_unfollowed(screen)
            # a protected member of the display package, which urwid.vterm is part of
            started = screen._real_terminals()  # pylint: disable=protected-access
            attached = screen._real_terminals(started=False)  # pylint: disable=protected-access
            errors: list[Exception] = []
            for widget, followed in tuple(self._followed.items()):
                if followed() is not screen:
                    continue
                takes = self._holders.get(widget, ())
                kept = tuple(take for take in takes if (ref := take[1]) is not None and ref() in attached)
                gone = tuple(take for take in takes if take not in kept)
                if kept:
                    self._holders[widget] = kept
                else:
                    self._holders.pop(widget, None)
                errors.extend(self._give_back_locked(gone))
                held = [ref() for _, ref in kept if ref is not None]
                for terminal in started:
                    if terminal in held:
                        continue
                    try:
                        self._take_locked(widget, terminal)
                    except Exception as exc:  # noqa: BLE001  # the other terminals still give their keys up
                        errors.append(exc)
        for error in errors:
            _LOGGER.error("Following the terminals under %r failed", screen, exc_info=error)


SIGNAL_KEYS: typing.Final = _SignalKeys()


def _followed_screen_changed(screen: BaseScreen) -> None:
    """Follow the terminals under *screen*, which sent ``STARTED_SCREENS_CHANGED``.

    A module-level function with a weak argument, so that the registry keeps nothing of *screen* alive.
    """
    SIGNAL_KEYS.refresh(screen)


class _TerminalSession(Widget):  # pylint: disable=abstract-method  # _TerminalView implements render()
    """The child process or transport of :class:`Terminal`: its start, input, output and end."""

    term_type: TermType
    env: dict[str, str]
    command: (
        tuple[str | bytes | os.PathLike[str] | os.PathLike[bytes], ...]
        | list[str | bytes | os.PathLike[str] | os.PathLike[bytes]]
        | Callable[[], typing.Any]
    )
    response_buffer: list[str]
    _unsent: bytearray
    _unsent_retry: tuple[event_loop.EventLoop, typing.Any] | None
    term_modes: TermModes
    main_loop: _WatchLoop | None
    _transport: TerminalTransport | None
    _started: bool
    _unwatched_start: bool
    _start_size: tuple[int, int] | None
    _pending_size: tuple[int, int] | None
    _held_termsizes: list[tuple[int, tuple[int, int], float]]
    _input_closed: bool
    _terminate_requested: bool
    _master: int | None
    _pid: int | None
    _watch_loop: _WatchLoop | None
    _watch_handle: typing.Any
    _watch_activation: object
    _watch_stop_handle: object
    _exit_status: int | None
    width: int | None
    height: int | None
    term: TermCanvas | None
    terminated: bool
    _terminate_lock: threading.Lock

    # Upper bound on the bytes drained in one feed() call while term_modes.synchronized_output is set,
    # so a child that opens a synchronized-output block (CSI ?2026h) and never closes it --
    # deliberately or by being slow -- cannot stall feed() from ever returning.
    _SYNCHRONIZED_OUTPUT_DRAIN_LIMIT: typing.ClassVar[int] = 1 << 16

    @property
    def exit_status(self) -> int | None:
        """How the child process ended, in the form of :attr:`subprocess.Popen.returncode`.

        It is the exit code, or the negative number of the signal that ended the child.
        :meth:`terminate` sets it when it reaps the child, so it is known before ``"closed"`` is sent.
        A signal :meth:`terminate` sent to a child still running counts as the one that ended it.
        A command that cannot be started exits with 127, as in a shell.
        A callable command exits with 0, also when it raises.

        It is ``None`` while the child runs, and stays ``None`` when the child was reaped elsewhere,
        or did not exit on the hangup alone within the time :meth:`terminate` waits for it.
        For a child that SIGKILL did not end within that time, it is set when the child exits.
        With a transport other than a pty, it is the transport's :attr:`~TerminalTransport.exit_status`.
        """
        if self._transport is not None:
            return self._transport.exit_status
        return self._exit_status

    @property
    def pid(self) -> int | None:
        """The pid of the child on the pty, ``None`` before the start and with a transport other than a pty.

        .. deprecated:: 5.3.0
            Assigning it is deprecated: give the widget a transport instead.
            This API will be removed in version 8.0.
        """
        if isinstance(self._transport, _pty.PtyTransport):
            return self._transport.pid
        if self._transport is not None:
            return None
        return self._pid

    @pid.setter
    def pid(self, pid: int | None) -> None:
        _deprecation.warn(
            "Assigning Terminal.pid is deprecated. Give the Terminal a transport instead.",
            since="5.3.0",
            removed_in="8.0",
            category=PendingDeprecationWarning,
        )
        if isinstance(self._transport, _pty.PtyTransport):
            self._transport.pid = pid
        else:
            self._pid = pid

    @property
    def master(self) -> int | None:
        """The pty master, ``None`` before the start and with a transport other than a pty.

        It is non-blocking from the start on.

        .. deprecated:: 5.3.0
            Assigning it is deprecated: give the widget a transport instead.
            This API will be removed in version 8.0.
        """
        if isinstance(self._transport, _pty.PtyTransport):
            return self._transport.master
        if self._transport is not None:
            return None
        return self._master

    @master.setter
    def master(self, master: int | None) -> None:
        _deprecation.warn(
            "Assigning Terminal.master is deprecated. Give the Terminal a transport instead.",
            since="5.3.0",
            removed_in="8.0",
            category=PendingDeprecationWarning,
        )
        transport = self._transport
        if not isinstance(transport, _pty.PtyTransport):
            self._master = master
        elif master is None or master == transport.master:
            transport.master = master
        elif self._watch_loop is None:
            _pty.set_nonblocking(master)
            transport.master = master
        else:
            self._replace_watched_master(transport, master)

    def _replace_watched_master(self, transport: _pty.PtyTransport, master: int) -> None:
        """Make *master* the descriptor of *transport*, moving the watch to it as one step.

        The old descriptor is the caller's from then on.
        When the loop refuses the new descriptor, the old one is put back with its watch, and the error is raised.
        When it refuses the old one again too, the session cannot be read any more and is ended.
        """
        old = typing.cast("int", transport.master)
        loop = typing.cast("_WatchLoop", self._watch_loop)
        activation = self._watch_activation
        self.remove_watch()
        flags: int | None = None
        try:
            flags = _pty.set_nonblocking(master)
            transport.master = master
            self._watch_handle = loop.watch_file(master, self.feed)
        except BaseException as first:
            transport.master = old
            if flags is not None:
                _pty.restore_flags(master, flags)
            try:
                self._watch_handle = loop.watch_file(old, self.feed)
            except Exception:
                self.logger.exception("Watching the pty master again failed")
                self.terminate()
                raise first from None
            self._set_watch(loop, activation)
            self._write_unsent()
            raise
        self._set_watch(loop, activation)
        self._write_unsent()

    def request_terminate(self) -> None:
        """End the session from any thread, as end of file does: the widget terminates and sends ``"closed"``.

        The request is kept until the widget acts on it, at its next render, key, output, or watch registration.
        On a :class:`MainLoop` that watches the widget, it acts at once, through :meth:`MainLoop.call_from_thread`.
        With an event loop given as *main_loop* that is not a :class:`MainLoop`, it acts at its next operation.
        A request during the start is acted on when the start returns.
        """
        self._terminate_requested = True
        loop = self._watch_loop
        if isinstance(loop, event_loop.MainLoop):
            # a loop that stops leaves the request to the widget's next operation
            with contextlib.suppress(RuntimeError):
                loop.call_from_thread(self._terminate_if_watched_on, loop)

    def _terminate_if_watched_on(self, loop: event_loop.MainLoop) -> None:
        """Act on a termination request on *loop*, unless the watch moved to another loop meanwhile."""
        if self._watch_loop is loop:
            self._consume_terminate_request()

    def _consume_terminate_request(self) -> bool:
        """End the session when a termination was requested, and return whether the widget is terminated."""
        if self._terminate_requested:
            self._end_session()
        return self.terminated

    def _end_session(self) -> None:
        """Terminate the widget and send ``"closed"``, once."""
        if self.terminated:
            return
        self.terminate()
        self._emit("closed")

    def spawn(self) -> None:
        """Start the session: start the transport, or the child running :attr:`command` on a new pty.

        On Windows the child runs on a pseudoconsole, through a :class:`ConPtyTransport`.

        It starts at the size the render or key that needs the session is about to apply, or at 80 by 24 when it is
        called before any.
        A started widget is not started again.

        :raises TransportClosedError: the given transport was closed before.
        :raises NotImplementedError: Windows before 10 1809, which has no pseudoconsole for the child.
        :raises Exception: what the transport's :meth:`~TerminalTransport.start` raised.
        """
        if self._started:
            return
        width, height = self._start_size or (80, 24)
        if self._transport is None and sys.platform == "win32":
            transport = _conpty.ConPtyTransport(typing.cast("list[str]", self.command), self.env)
            transport.start(width, height)
            self._transport = transport
        elif self._transport is None:
            env = self.env
            env["TERM"] = self.term_type
            transport = _pty.PtyTransport(
                self.command,
                env,
                # a subclass that overrides the deprecated _reap_child() keeps waiting through it
                poll=(
                    None
                    if type(self)._reap_child is _TerminalSession._reap_child
                    else lambda _pid, timeout, _store_status: self._reap_child(timeout)
                ),
            )
            transport.start(width, height)
            self._transport = transport
        else:
            self._transport.start(width, height)
        self._started = True
        self._unwatched_start = True
        atexit.register(self.terminate)

    def terminate(self) -> None:
        """Stop watching the transport and close it: end the child process and close the pty master.

        Signals escalate from SIGHUP to SIGKILL until the child exits.
        A child that may not be signalled, such as a setuid program, only gets the hangup from closing the master.
        It is then waited for at most one second, and left unreaped if it keeps running.
        A child that SIGKILL did not end within that second is left to a daemon thread,
        which waits for it and sets :attr:`exit_status` when it exits.
        A transport other than a pty is closed within its own deadline.

        Removing the retry alarm, the watch, and resizing the pty to zero are best effort: an error from any is logged.
        The transport is closed, the child is reaped or left to that thread,
        and the outer terminal's signal keys are restored also when an earlier step raises.
        """
        # The atexit handler and a loop on another thread can both get here; only one may close the pty master.
        with self._terminate_lock:
            if self.terminated:
                return
            self.terminated = True
        atexit.unregister(self.terminate)
        try:
            self._unsent.clear()
            self._pending_size = None
            self._held_termsizes.clear()
            try:
                self._cancel_unsent_retry()
            except Exception:
                self.logger.exception("Removing the alarm that retries the unsent input failed")

            transport = self._transport
            if transport is not None:
                if self._started:
                    try:
                        self.remove_watch()
                    except Exception:
                        self.logger.exception("Removing the watch of the transport failed")
                    if isinstance(transport, _pty.PtyTransport):
                        try:
                            self.set_termsize(0, 0)
                        except Exception:
                            self.logger.exception("Resizing the pty before ending the child failed")
                transport.close()
            elif self.pid is not None and self.pid > 0:
                # a child and a master a subclass assigned itself
                try:
                    self.remove_watch()
                except Exception:
                    self.logger.exception("Removing the watch of the pty failed")
                try:
                    self.set_termsize(0, 0)
                except Exception:
                    self.logger.exception("Resizing the pty before ending the child failed")
                # Held weakly: a reaper thread may wait as long as the child stays in an uninterruptible sleep.
                terminal = weakref.ref(self)

                def store_status(status: int) -> None:
                    if (widget := terminal()) is not None:
                        widget._exit_status = status  # pylint: disable=protected-access

                _pty.end_child(
                    self.pid,
                    typing.cast("int", self.master),
                    store_status,
                    poll=(
                        None
                        if type(self)._reap_child is _TerminalSession._reap_child
                        else lambda _pid, timeout, _store_status: self._reap_child(timeout)
                    ),
                )
        finally:
            # last, so a tty that is already gone cannot stop the cleanup above
            SIGNAL_KEYS.give_back(self)

    def _reap_child(self, timeout: float) -> bool:
        """Poll for the child's exit for up to *timeout* seconds.

        The status of a child reaped here is kept in :attr:`exit_status`.

        :returns: whether the child is reaped, here or elsewhere.

        .. deprecated:: 5.3.0
            :meth:`terminate` reaps the child itself.
            It calls this method only when a subclass overrides it.
            This API will be removed in version 6.0.
        """
        # terminate() reaches it only through an override, which __init_subclass__ warned about already;
        # a warning raised as an error there would stop the shutdown before the child is reaped.
        if not self.terminated:
            _deprecation.warn(
                "Terminal._reap_child() is deprecated: terminate() reaps the child.",
                since="5.3.0",
                removed_in="6.0",
            )

        def store_status(status: int) -> None:
            if isinstance(self._transport, _pty.PtyTransport):
                self._transport.exit_status = status
            else:
                self._exit_status = status

        return _pty.poll_exit(typing.cast("int", self.pid), timeout, store_status)

    def respond(self, string: str) -> None:
        """Respond to the underlying application with 'string'."""
        self.response_buffer.append(string)

    def flush_responses(self) -> None:
        """Send every buffered response to the child, see :meth:`_send`, and clear the buffer.

        A size report among them supersedes a pending one, once the responses are kept for sending.
        """
        if self.response_buffer:
            replies = self.response_buffer
            # taken out while the replies are admitted, so it is not sent ahead of them
            pending, self._pending_size = self._pending_size, None
            kept = self._send_input("".join(replies).encode("ascii"))
            if (
                pending is not None
                and self.width is not None
                and self.height is not None
                and window_size_report(self.width, self.height) in replies
            ):
                pending = None if kept else (self.width, self.height)
            if pending is not None and not self.terminated:
                self._pending_size = pending
                self._write_unsent()
        self.response_buffer = []

    def _write_report(self, data: bytes) -> bool:
        """Send *data*, a report the terminal sends unasked, when no input waits ahead of it, and drop it otherwise.

        It is for a size or focus report, or wheel keys, which a child that stopped reading does not need later.
        The transport decides through :meth:`~TerminalTransport.write_report` whether it takes the report now.
        What it takes part of is sent to the end, in order with later input.

        :returns: whether any of *data* was taken.
        :raises Exception: the transport failed; the session is over.
        """
        if self._input_closed or self.terminated:
            return False
        self._write_unsent()
        if self._unsent or self.terminated:
            return False
        if type(self)._send is not _TerminalSession._send or self._transport is None is self.master:
            # a subclass that sends its input through its own _send(), with or without a pty
            self._send(data)
            return True
        try:
            taken = self._io().write_report(data)
        except BaseException as exc:
            if not self._write_failed(exc):
                raise
            return False
        if not taken:
            return False
        if taken < len(data):
            self._unsent.extend(data[taken:])
            self._write_unsent()
        return True

    def _report_size(self, width: int, height: int) -> None:
        """Send the in-band size report of *width* by *height*, or keep the size to send when the transport has room."""
        self._pending_size = None
        if not self._write_report(window_size_report(width, height).encode("ascii")) and not (
            self.terminated or self._input_closed
        ):
            self._pending_size = (width, height)
            self._retry_unsent_later()

    def _send(self, data: bytes) -> None:
        """Write *data* to the child's input, after what the transport has not taken yet, without blocking.

        What the transport does not take now is kept and written, in order, as the child reads its input:
        at the next render, key, mouse report or reply, and every ``_UNSENT_RETRY_DELAY`` seconds on the event loop
        the transport is watched on, when it is an urwid one.
        *data* that would make more than ``_UNSENT_INPUT_LIMIT`` bytes kept, after the transport took what it can,
        is dropped.

        .. deprecated:: 5.3.0
            Overriding it to send the input elsewhere is deprecated: give the widget a transport instead.
            This API will be removed in version 6.0.
        """
        self._queue_input(data)

    def _send_input(self, data: bytes) -> bool:
        """Send *data* through :meth:`_send`, and return whether it was kept for sending.

        An overridden :meth:`_send` delivers it itself, which counts as kept.
        """
        if type(self)._send is not _TerminalSession._send:
            self._send(data)
            return True
        return self._queue_input(data)

    def _queue_input(self, data: bytes) -> bool:
        """Keep *data* after the input not sent yet and write what the transport takes, see :meth:`_send`.

        :returns: whether *data* was kept; it is dropped over the limit, after the peer closed its input,
            and once the session is over.
        """
        if self._input_closed or self.terminated:
            return False
        if len(self._unsent) + len(data) > _UNSENT_INPUT_LIMIT:
            self._write_unsent()
        if len(self._unsent) + len(data) > _UNSENT_INPUT_LIMIT:
            return False
        self._unsent.extend(data)
        self._write_unsent()
        return True

    def _write_unsent(self) -> None:
        """Write as much of the kept input as the transport takes now, each held size in its place, then a report.

        A held size is given once the input before it is written, and the pending size report after all of it.
        A size held for ``_HELD_SIZE_LIMIT`` seconds is given anyway, the latest of those held.
        What is still kept is retried later.

        :raises Exception: the transport failed; the session is over.
        """
        self._cancel_unsent_retry()
        if self.terminated:
            return
        if self._unsent:
            io = self._io()
            try:
                while self._unsent:
                    # up to the next held size, which goes out before the input after it
                    end = self._held_termsizes[0][0] if self._held_termsizes else len(self._unsent)
                    taken = io.write(bytes(self._unsent[:end]))
                    if not taken:
                        break
                    del self._unsent[:taken]
                    self._held_termsizes = [(offset - taken, size, at) for offset, size, at in self._held_termsizes]
                    while self._held_termsizes and self._held_termsizes[0][0] == 0:
                        self._give_termsize(*self._held_termsizes.pop(0)[1])
            except BaseException as exc:
                if not self._write_failed(exc):
                    raise
                return
        if self._held_termsizes and time.monotonic() - self._held_termsizes[0][2] >= _HELD_SIZE_LIMIT:
            # the peer has stopped reading: a view drawn at the old size is worse than a size out of order
            latest = self._held_termsizes[-1][1]
            self._held_termsizes.clear()
            self._give_termsize(*latest)
        if not self._unsent and self._pending_size is not None:
            # taken out before it is sent, so the write below does not send it a second time
            size, self._pending_size = self._pending_size, None
            if self.term_modes.in_band_resize:
                self._report_size(*size)
        if self._unsent or self._pending_size is not None:
            self._retry_unsent_later()

    def _give_termsize(self, width: int, height: int) -> None:
        """Call :meth:`set_termsize` for a size held behind input, logging an error instead of raising it.

        It runs after the render that changed the size, from a key, a reply or the retry alarm,
        none of which can do anything about a failed resize.
        """
        try:
            self.set_termsize(width, height)
        except Exception:
            self.logger.exception("Telling the peer the size %dx%d failed", width, height)

    def _retry_unsent_later(self) -> None:
        """Set the alarm that calls :meth:`_write_unsent` again, on the urwid event loop the widget is watched on."""
        if self._unsent_retry is not None or self.terminated:
            return
        loop = self._watch_loop.event_loop if isinstance(self._watch_loop, event_loop.MainLoop) else self._watch_loop
        if isinstance(loop, event_loop.EventLoop):
            self._unsent_retry = (loop, loop.alarm(_UNSENT_RETRY_DELAY, self._write_unsent))

    def _write_failed(self, error: BaseException) -> bool:
        """Handle *error* of a write to the transport, and return whether it was handled.

        The input not sent yet and a pending size report are dropped in every case:

        - :exc:`InputClosedError`: later input is dropped too, while the output is still shown.
        - :exc:`SessionClosedError`: later input is dropped, and the output that arrived is shown.
          The session ends when that reaches end of file, here or at a later read.
          A read that fails here ends it too, and its error is logged.
        - anything else: the session ends, and it is not handled.

        The latest size held behind the dropped input is given to the transport after an :exc:`InputClosedError`,
        and the held sizes are dropped otherwise.
        """
        self._unsent.clear()
        self._pending_size = None
        held = self._held_termsizes
        self._held_termsizes = []
        self._cancel_unsent_retry()
        if isinstance(error, InputClosedError):
            self._input_closed = True
            if held:
                # nothing is sent ahead of it any more, and the peer still shows its output
                self._give_termsize(*held[-1][1])
            return True
        if isinstance(error, SessionClosedError):
            self._input_closed = True
            io = self._io()
            drained = 0
            while drained < self._SYNCHRONIZED_OUTPUT_DRAIN_LIMIT:
                try:
                    data = io.read()
                except Exception:
                    self.logger.exception("Reading the output after the peer left failed")
                    self._end_session()
                    break
                if data is None:
                    break
                if not data:
                    self._end_session()
                    break
                self.term.addstr(data)  # type: ignore[union-attr]
                drained += len(data)
            return True
        self._end_session()
        return False

    def _io(self) -> TerminalTransport:
        """Return the transport, or for a pty master a subclass assigned itself, a view of it."""
        if self._transport is not None:
            return self._transport
        return _MasterView(self)

    def _cancel_unsent_retry(self) -> None:
        """Remove the alarm that tries to write the unsent input again, when one is set."""
        if self._unsent_retry is not None:
            loop, handle = self._unsent_retry
            self._unsent_retry = None
            loop.remove_alarm(handle)

    def set_termsize(self, width: int, height: int) -> None:
        """Tell the transport the terminal window is now *width* by *height* characters.

        The widget calls it once the input typed before the change is written, and ahead of the input after it,
        or after ``_HELD_SIZE_LIMIT`` seconds when the peer does not take that input.
        """
        self._io().resize(width, height)

    def add_watch(self) -> None:
        """Register the pty with a loop, so :meth:`feed` runs on new child output.

        The loop is :attr:`main_loop`, or without one the started :class:`MainLoop` running in the caller's context.
        Nothing is registered while a watch is set, or when there is no such loop.
        A watch on a running :class:`MainLoop` found that way is removed when that loop stops.
        """
        if self._watch_loop is not None or self._consume_terminate_request():
            return
        loop = self.main_loop
        activation: object = None
        if loop is None:
            running = event_loop.get_running_loop_or_none()
            # A loop that is not started, found through a render by hand, runs no event loop to call the watch.
            if running is None or running._activation is None:  # pylint: disable=protected-access
                return
            activation = running._activation  # pylint: disable=protected-access
            loop = running
        self._watch_handle = loop.watch_file(self._io().fileno(), self.feed)
        self._set_watch(loop, activation)
        # A request from another thread during watch_file() found no loop to wake; it is acted on here instead.
        self._consume_terminate_request()

    def _set_watch(self, loop: _WatchLoop, activation: object) -> None:
        """Record the watch just registered on *loop*, during the start *activation* of a running loop if any."""
        self._watch_loop, self._watch_activation = loop, activation
        if activation is not None:
            self._watch_stop_handle = typing.cast("event_loop.MainLoop", loop).subscribe_stop(self.remove_watch)

    def remove_watch(self) -> None:
        """Unregister the pty from the loop :meth:`add_watch` registered it on, when it did.

        The alarm that tries to write the unsent input again is removed from that loop too.
        """
        self._cancel_unsent_retry()
        if self._watch_loop is None:
            return
        self._watch_loop.remove_watch_file(self._watch_handle)
        if self._watch_stop_handle is not None:
            typing.cast("event_loop.MainLoop", self._watch_loop).unsubscribe_stop(self._watch_stop_handle)
        self._watch_loop = self._watch_handle = self._watch_activation = self._watch_stop_handle = None

    def wait_and_feed(self, timeout: float = 1.0) -> None:
        """Block up to *timeout* seconds for pty output, then read and process whatever has arrived.

        A terminated widget returns at once, as :meth:`feed` does, since its transport is closed.
        So a loop that waits for output checks :attr:`terminated`, or it would not wait.
        """
        if self.terminated:
            self.feed()
            return
        with selectors.DefaultSelector() as selector:
            selector.register(self._io().fileno(), selectors.EVENT_READ)

            if not selector.select(timeout):
                return

        self.feed()

    def _read_display(self) -> None:
        """Give the canvas the default colors of the display the widget is drawn on, which its replies describe.

        They are the outer terminal's default colors of the screen of :attr:`main_loop`, or of the running
        :class:`MainLoop`; a screen without them, such as curses, leaves them unknown.
        They are read again before each output of the child, since the screen learns them from the outer terminal's
        replies after the first render.
        """
        screen_loop = (
            self.main_loop if isinstance(self.main_loop, event_loop.MainLoop) else event_loop.get_running_loop_or_none()
        )
        if screen_loop is not None and self.term is not None:
            self.term.display_default_colors = getattr(screen_loop.screen, "terminal_default_colors", (None, None))

    def feed(self) -> None:
        """Read pending output from the transport and feed it to the terminal, ending the session on end of file.

        A terminated widget reads nothing: its transport is closed, and a pty's descriptor number may belong to
        another file when a watch outlived it because removing the watch failed.
        It tries to remove such a watch again instead, so the loop does not keep calling it.

        :raises Exception: the transport failed; the session is over.
        """
        if self.terminated:
            try:
                self.remove_watch()
            except Exception:
                self.logger.exception("Removing the watch of the closed transport failed")
            return
        if self._consume_terminate_request():
            return

        io = self._io()
        try:
            data = io.read()
        except Exception:
            self._end_session()
            raise
        if data is None:
            return
        if data == EOF:
            self._end_session()
            return

        self._read_display()
        self.term.addstr(data)  # type: ignore[union-attr]

        # The child just opened a synchronized-output block (CSI ?2026h) and is still writing to it:
        # draining whatever it has already queued before returning keeps the next
        # render() from ever handing out a half-painted mid-block canvas.
        # A child that never closes the block (CSI ?2026l) still gets control back
        # once _SYNCHRONIZED_OUTPUT_DRAIN_LIMIT is hit
        # or the transport simply has nothing more buffered right now.
        drained = 0
        while self.term_modes.synchronized_output and drained < self._SYNCHRONIZED_OUTPUT_DRAIN_LIMIT:
            try:
                more = io.read()
            except Exception:
                self._end_session()
                raise
            if more is None:
                break
            if more == EOF:
                self._end_session()
                return
            self.term.addstr(more)  # type: ignore[union-attr]
            drained += len(more)

        self.flush_responses()
