from __future__ import annotations

import errno
import os
import selectors
import signal
import sys
import typing
import unittest
from itertools import dropwhile
from unittest import mock

import urwid
import urwid.ansi_parser
import urwid.vterm
from tests.util import external_loop

try:
    import fcntl
except ImportError:  # Windows, where TermTestBase skips its tests
    fcntl = None  # type: ignore[assignment]

if typing.TYPE_CHECKING:
    from collections.abc import Callable

IS_WINDOWS = sys.platform == "win32"

#: what TermCanvas.content() yields a cell with the default attributes as
DEFAULT = urwid.AttrSpec("default", "default")

# Sentinel values for the mocked PTY.
# They never collide with real fds/pids because every os.* call in vterm.py is intercepted while the test is running.
FAKE_MASTER_FD = 0xC0FFEE
FAKE_PID = 0xBEEF

# The patches replace these process-wide, so calls for any other fd go to the originals.
REAL_OS_READ = os.read
REAL_OS_WRITE = os.write
REAL_OS_CLOSE = os.close


def pty_echo(data: bytes) -> bytes:
    """Mimic the Linux PTY cooked-mode echo of bytes written to the master.

    Control characters become caret notation (e.g. ESC -> ``^[``),
    matching what a real PTY driver would push back when ECHO/ECHOCTL is enabled
    - which is how the `keypress` writes to show up on the canvas.
    """
    out = bytearray()
    for byte in data:
        if byte < 0x20:
            out.append(0x5E)  # '^'
            out.append(byte + 0x40)
        elif byte == 0x7F:
            out.extend(b"^?")
        else:
            out.append(byte)
    return bytes(out)


#: the string terminator ST, ESC backslash, in the form TermTestBase.write() takes
ST = "\\e\\"


class FakePTY:
    """In-memory replacement for the spawned subprocess + PTY pair, standing in for the ``os`` calls on both.

    ``to_widget`` is the byte stream the widget will read via ``os.read``
    - i.e. what a real subprocess would have written to its stdout.
    ``from_widget`` captures everything the widget writes to the PTY master.
    The child exits on ``exit_signal`` or ``SIGKILL`` and stays a zombie until ``os.waitpid`` reaps it.
    ``wait_status`` is the status ``os.waitpid`` reports: the signal that ended the child, or one a test sets.
    Closing the master hangs the child up, which counts as ``SIGHUP`` even when ``signals_allowed`` is off,
    as for a setuid child.
    With ``reaped_on_exit`` the child is reaped as soon as it exits, as when ``SIGCHLD`` is ignored.
    Without ``child_reads`` the child reads no input, so the master does not take more.
    With ``room`` set, the master takes that many more bytes of input before a write would block;
    ``fcntl`` keeps whether the master is non-blocking, and a blocking write that would wait fails the test.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Return to the state of a freshly spawned child with no output yet."""
        self.to_widget = bytearray()
        self.from_widget = bytearray()
        self.closed = False
        self.exited = False
        self.reaped = False
        self.exit_signal = signal.SIGHUP
        self.wait_status = 0
        self.signals_allowed = True
        self.reaped_on_exit = False
        self.child_reads = True
        self.room: int | None = None
        self.nonblocking = False
        self.signals_sent: list[int] = []

    def is_readable(self) -> bool:
        """Return whether ``os.read`` on the master would return without blocking."""
        return bool(self.to_widget) or self.exited or self.closed

    def read(self, fd: int, n: int) -> bytes:
        """Stand in for ``os.read`` on the master fd, which answers EAGAIN when non-blocking and empty."""
        if fd != FAKE_MASTER_FD:
            return REAL_OS_READ(fd, n)
        if self.closed or self.exited:
            raise OSError(errno.EIO, os.strerror(errno.EIO))
        if not self.to_widget and self.nonblocking:
            raise BlockingIOError(errno.EAGAIN, os.strerror(errno.EAGAIN))
        if not self.to_widget:
            msg = "os.read() on a PTY master with nothing to read would hang a real event loop"
            raise AssertionError(msg)
        chunk = bytes(self.to_widget[:n])
        del self.to_widget[:n]
        return chunk

    def write(self, fd: int, data: bytes) -> int:
        """Stand in for ``os.write``, echoing what the master receives like a PTY in cooked mode."""
        if fd != FAKE_MASTER_FD:
            return REAL_OS_WRITE(fd, data)
        taken = 0 if not self.child_reads else len(data) if self.room is None else min(len(data), self.room)
        if taken < len(data) and not self.nonblocking:
            msg = "a blocking os.write() on a PTY master the child does not read would hang a real event loop"
            raise AssertionError(msg)
        if not taken and data:
            raise BlockingIOError(errno.EAGAIN, os.strerror(errno.EAGAIN))
        if self.room is not None:
            self.room -= taken
        self.from_widget.extend(data[:taken])
        self.to_widget.extend(pty_echo(data[:taken]))
        return taken

    def fcntl(self, fd: int, cmd: int, arg: int = 0) -> int:
        """Stand in for ``fcntl.fcntl``, keeping the master's non-blocking flag."""
        if fd != FAKE_MASTER_FD:
            msg = f"fcntl.fcntl({fd}, {cmd}) outside the fake PTY"
            raise AssertionError(msg)
        if cmd == fcntl.F_SETFL:
            self.nonblocking = bool(arg & os.O_NONBLOCK)
        return os.O_NONBLOCK if self.nonblocking else 0

    def close(self, fd: int) -> None:
        """Stand in for ``os.close``."""
        if fd == FAKE_MASTER_FD:
            self.closed = True
            if self.exit_signal == signal.SIGHUP and not self.exited:
                self.exited = True
                self.wait_status = signal.SIGHUP
            return
        REAL_OS_CLOSE(fd)

    def kill(self, pid: int, sig: int) -> None:
        """Stand in for ``os.kill``, refusing any process other than the fake child."""
        if pid != FAKE_PID:
            msg = f"os.kill({pid}, {sig}) outside the fake child"
            raise AssertionError(msg)
        if self.reaped:
            raise ProcessLookupError(errno.ESRCH, os.strerror(errno.ESRCH))
        if not self.signals_allowed:
            raise PermissionError(errno.EPERM, os.strerror(errno.EPERM))
        self.signals_sent.append(sig)
        if sig in {self.exit_signal, signal.SIGKILL} and not self.exited:
            self.exited = True
            self.wait_status = sig
            self.reaped = self.reaped_on_exit

    def waitpid(self, pid: int, options: int) -> tuple[int, int]:
        """Stand in for ``os.waitpid``, refusing a blocking wait that would never return."""
        if pid != FAKE_PID:
            msg = f"os.waitpid({pid}) outside the fake child"
            raise AssertionError(msg)
        if self.reaped:
            raise ChildProcessError(errno.ECHILD, os.strerror(errno.ECHILD))
        if self.exited:
            self.reaped = True
            return FAKE_PID, self.wait_status
        if options & os.WNOHANG:
            return 0, 0
        msg = "blocking os.waitpid() on a child that is still running"
        raise AssertionError(msg)


class FakeSelector:
    """Stand-in for ``selectors.DefaultSelector`` that reports the fake master readable from the fake PTY state."""

    def __init__(self, pty_state: FakePTY) -> None:
        self.pty_state = pty_state
        self.events = 0

    def __enter__(self) -> typing.Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None

    def register(self, fd: int, events: int) -> None:
        """Accept the fake master fd only."""
        if fd != FAKE_MASTER_FD:
            msg = f"selector registration of fd {fd} outside the fake PTY"
            raise AssertionError(msg)
        self.events |= events

    def select(self, timeout: float | None = None) -> list[tuple[None, int]]:
        """Report the master readable when a read would not block, and writable while the child reads.

        It never waits.
        """
        ready = 0
        if self.events & selectors.EVENT_READ and self.pty_state.is_readable():
            ready |= selectors.EVENT_READ
        if self.events & selectors.EVENT_WRITE and self.pty_state.child_reads and self.pty_state.room != 0:
            ready |= selectors.EVENT_WRITE
        return [(None, ready)] if ready else []


class FakeTTY:
    """Drop-in for ``urwid.display.RealTerminal`` keeping the tty signal keys in memory instead of on a real tty.

    *fileno* stands for the tty's descriptor, which tells one tty from another.
    """

    def __init__(self, fileno: int) -> None:
        self.signal_keys = (3, 28, 17, 19, 26)  # ^C, ^\, ^Q, ^S, ^Z
        self.fileno = fileno
        # the keys set with keep=True, as the real class keeps them for its starts
        self._kept_signal_keys: tuple[typing.Literal["undefined"] | int | None, ...] = (None,) * 5

    def _tty_fileno(self) -> int:
        """Return the descriptor of the tty, like the real method."""
        return self.fileno

    def _restore_kept_signal_keys(self, kept: tuple[typing.Literal["undefined"] | int | None, ...]) -> None:
        """Put back the kept keys, like the real method."""
        self._kept_signal_keys = kept

    def tty_signal_keys(
        self,
        *keys: typing.Literal["undefined"] | int | None,
        keep: bool | None = None,
    ) -> tuple[int, ...]:
        """Return the current signal keys and set the given ones, keeping or releasing them, like the real method."""
        old = self.signal_keys
        if keys:
            self.signal_keys = tuple(
                0 if key == "undefined" else current if key is None else key
                for key, current in zip(keys, old, strict=True)
            )
            if keep is not None:
                self._kept_signal_keys = tuple(
                    current if key is None else key if keep else None
                    for key, current in zip(keys, self._kept_signal_keys, strict=True)
                )
        return old


class FakeAtexit:
    """Stand-in for :mod:`atexit` holding the registered hooks in a list instead of running them at exit."""

    def __init__(self) -> None:
        self.hooks: list[Callable[[], object]] = []

    def register(self, func: Callable[[], object]) -> None:
        """Record the hook."""
        self.hooks.append(func)

    def unregister(self, func: Callable[[], object]) -> None:
        """Drop every hook equal to *func*."""
        self.hooks = [hook for hook in self.hooks if hook != func]


def forbidden(name: str) -> Callable[..., typing.NoReturn]:
    """Return a stand-in for a process-control call that no code under test may make while the child is mocked."""

    def call(*args: object) -> typing.NoReturn:
        msg = f"{name}{args} called while the child process is mocked"
        raise AssertionError(msg)

    return call


@unittest.skipIf(IS_WINDOWS, "Terminal is not supported under windows")
class TermTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.pty = FakePTY()
        self.tty = self.fake_tty()
        self.atexit = FakeAtexit()
        self._install_patches()

        # An event loop that never runs: the tests feed the pty themselves, so a render reads nothing.
        self.event_loop = mock.Mock(spec=urwid.SelectEventLoop)
        # The command is never actually executed: start_child() is mocked to return a fake child,
        # pty.fork to take the parent branch for a callable, and os.execvpe is a no-op for safety.
        self.term = urwid.Terminal(["/bin/false"], main_loop=self.event_loop)
        self.resize(80, 24)

    def fake_tty(self) -> FakeTTY:
        """Return a fake tty with a descriptor of its own, closed at the end of the test."""
        read_end, write_end = os.pipe()
        os.close(write_end)
        self.addCleanup(os.close, read_end)
        return FakeTTY(read_end)

    def restart(
        self,
        width: int = 80,
        height: int = 24,
        soft: bool = False,
        *,
        scroll_on_output: bool = True,
        pass_signal_keys: bool = True,
        term: urwid.canvas.term._state.TermType = "linux",
        scrollback: int = urwid.canvas.term._state.SCROLLBACK,
        grab_keys: bool = False,
        escape_sequence: str | None = None,
        cursor_shapes: typing.Literal["draw", "report"] = "draw",
    ) -> None:
        """Replace the terminal under test with a fresh one on a fresh fake PTY, for one case of a table test."""
        self.term.terminate()
        self.pty.reset()
        self.term = urwid.Terminal(
            ["/bin/false"],
            main_loop=self.event_loop,
            scroll_on_output=scroll_on_output,
            pass_signal_keys=pass_signal_keys,
            term=term,
            scrollback=scrollback,
            grab_keys=grab_keys,
            escape_sequence=escape_sequence,
            cursor_shapes=cursor_shapes,
        )
        self.resize(width, height, soft)

    def tearDown(self) -> None:
        if not self.term.terminated:
            self.term.terminate()

    # ------------------------------------------------------------------
    # Patching
    # ------------------------------------------------------------------

    def _install_patches(self) -> None:
        patches = [
            # no pipe to wait on, so input to the fake child is written at once
            mock.patch("urwid.vterm._pty.start_child", return_value=(FAKE_PID, FAKE_MASTER_FD, None)),
            mock.patch("urwid.vterm._pty.pty.fork", return_value=(FAKE_PID, FAKE_MASTER_FD)),
            mock.patch("urwid.vterm._pty.os.read", side_effect=self.pty.read),
            mock.patch("urwid.vterm._pty.os.write", side_effect=self.pty.write),
            mock.patch("urwid.vterm._pty.os.close", side_effect=self.pty.close),
            mock.patch("urwid.vterm._pty.os.kill", side_effect=self.pty.kill),
            mock.patch("urwid.vterm._pty.os.waitpid", side_effect=self.pty.waitpid),
            mock.patch("urwid.vterm._pty.os.killpg", side_effect=forbidden("os.killpg")),
            mock.patch("urwid.vterm._pty.signal.pthread_kill", side_effect=forbidden("signal.pthread_kill")),
            mock.patch("urwid.vterm._pty.os.execvpe"),
            mock.patch("urwid.vterm._pty.fcntl.fcntl", side_effect=self.pty.fcntl),
            mock.patch("urwid.vterm._pty.fcntl.ioctl", return_value=0),
            mock.patch("urwid.vterm._session.atexit", self.atexit),
            mock.patch("urwid.vterm._session.RealTerminal", return_value=self.tty),
            # one for each test, so a widget an earlier test left focused holds nothing here
            mock.patch("urwid.vterm._session.SIGNAL_KEYS", urwid.vterm._session._SignalKeys()),
            mock.patch("urwid.vterm._session.selectors.DefaultSelector", side_effect=lambda: FakeSelector(self.pty)),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    # ------------------------------------------------------------------
    # Signal helpers
    # ------------------------------------------------------------------

    def connect_signal(self, name: str):
        self._sig_response = None

        def _set_signal_response(widget: urwid.Widget, *args, **kwargs) -> None:
            self._sig_response = (args, kwargs)

        self._set_signal_response = _set_signal_response

        urwid.connect_signal(self.term, name, self._set_signal_response)

    def expect_signal(self, *args, **kwargs):
        self.assertEqual(self._sig_response, (args, kwargs))

    def disconnect_signal(self, name: str) -> None:
        urwid.disconnect_signal(self.term, name, self._set_signal_response)

    def caught_beep(self, obj):
        self.beeped = True

    # ------------------------------------------------------------------
    # Drive the widget
    # ------------------------------------------------------------------

    def resize(self, width: int, height: int, soft: bool = False) -> None:
        self.termsize = (width, height)
        if not soft:
            self.term.render(self.termsize, focus=False)

    def write(self, data: str) -> None:
        """Push bytes into the widget's input stream.

        Equivalent to the spawned subprocess writing to its stdout.
        PTY cooked-mode ONLCR is applied as a bare ``\\n`` becomes ``\\r\\n`` on the master read side
        - matching what the kernel would do for a real child process.
        """
        encoded = data.encode("iso8859-1").replace(rb"\e", b"\x1b")
        encoded = encoded.replace(b"\n", b"\r\n")
        self.pty.to_widget.extend(encoded)

    def drain(self) -> None:
        """Feed the widget until it has read everything written so far, one PTY read at a time."""
        while self.pty.to_widget:
            self.term.wait_and_feed()

    def flush(self) -> None:
        self.write(chr(0x7F))

    @typing.overload
    def read(self, raw: bool = False, focus: bool = ...) -> bytes: ...

    @typing.overload
    def read(self, raw: bool = True, focus: bool = ...) -> list[list[bytes, typing.Any, typing.Any]]: ...

    def read(self, raw: bool = False, focus: bool = False) -> bytes | list[list[bytes, typing.Any, typing.Any]]:
        self.term.wait_and_feed()
        rendered = self.term.render(self.termsize, focus=focus)
        if raw:
            is_empty = lambda c: c == (DEFAULT, None, b" ")
            content = list(rendered.content())
            lines = (tuple(dropwhile(is_empty, reversed(line))) for line in content)
            return [list(reversed(line)) for line in lines if line]
        content = rendered.text
        lines = (line.rstrip() for line in content)
        return b"\n".join(lines).rstrip()

    def expect(
        self,
        what: str | list[tuple[typing.Any, str | None, bytes]],
        desc: str | None = None,
        raw: bool = False,
        focus: bool = False,
    ) -> None:
        if not isinstance(what, list):
            what = what.encode("iso8859-1")
        got = self.read(raw=raw, focus=focus)
        if desc is None:
            desc = ""
        else:
            desc += "\n"
        desc += f"Expected:\n{what!r}\nGot:\n{got!r}"
        self.assertEqual(got, what, desc)

    def edgewall(self):
        edgewall = "1-\\e[1;%(x)df-2\\e[%(y)d;1f3-\\e[%(y)d;%(x)df-4\x0d"
        self.write(edgewall % {"x": self.termsize[0] - 1, "y": self.termsize[1] - 1})

    def write_movements(self, arg):
        fmt = "XXX\n\\e[faaa\\e[Bccc\\e[Addd\\e[Bfff\\e[Cbbb\\e[A\\e[Deee"
        self.write(fmt.replace(r"\e[", r"\e[" + arg))

    def rendered_standout(self) -> list[list[bool]]:
        """Read the pending output and return, per rendered cell, whether it is shown in standout."""
        self.read()
        rendered = self.term.render(self.termsize)
        return [[attr.standout for attr, _, _ in line] for line in rendered.content()]

    def mouse(self, *events: tuple[str, int, int, int]) -> tuple[list[bool | None], bytes]:
        """Send mouse *events* as ``(event, button, col, row)``, and return what each returned and what the child got."""
        self.pty.from_widget.clear()
        handled = [self.term.mouse_event(self.termsize, *event, focus=True) for event in events]
        return handled, bytes(self.pty.from_widget)

    def _default_terminal(self) -> urwid.Terminal:
        """Return a terminal built without ``main_loop=``, terminated at the end of the test."""
        term = urwid.Terminal(["/bin/false"])
        self.addCleanup(term.terminate)
        return term

    def _loop_on(self, widget: urwid.Widget | None = None) -> tuple[urwid.MainLoop, mock.Mock]:
        """Return a main loop over a mock screen and a mock event loop, with that event loop.

        The main loop's own watch, for :meth:`~urwid.MainLoop.call_from_thread`, gets a handle of its own,
        so :meth:`_pty_watches` and :meth:`_pty_removals` can leave it out.
        """
        event_loop = mock.create_autospec(urwid.EventLoop, instance=True)
        event_loop.watch_file.side_effect = lambda fd, _callback: mock.DEFAULT if fd == FAKE_MASTER_FD else object()
        return external_loop(widget, event_loop), event_loop

    @staticmethod
    def _pty_watches(event_loop: mock.Mock) -> list[mock._Call]:
        """Return the calls of :meth:`_loop_on`'s *event_loop* that watched the pty."""
        return [call for call in event_loop.watch_file.call_args_list if call.args[0] == FAKE_MASTER_FD]

    @staticmethod
    def _pty_removals(event_loop: mock.Mock) -> list[mock._Call]:
        """Return the calls of :meth:`_loop_on`'s *event_loop* that removed a watch of the pty."""
        handle = event_loop.watch_file.return_value
        return [call for call in event_loop.remove_watch_file.call_args_list if call.args[0] is handle]
