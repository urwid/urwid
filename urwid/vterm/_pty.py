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

"""The child process on a pty: starting it, sizing, reading and writing the pty, and ending it.

Every function takes the pid or the pty master it acts on, and keeps nothing between calls.
:class:`PtyTransport` holds the pid and the master of one child and calls them.
"""

from __future__ import annotations

import contextlib
import errno
import os
import signal
import struct
import sys
import threading
import time
import traceback
import typing
from contextlib import suppress

from urwid.vterm._transport import SessionClosedError, TerminalTransport, TransportClosedError

# Windows has no pty: this module is imported there all the same, and only a Terminal without a transport uses it
if sys.platform != "win32":
    import fcntl
    import pty
    import termios

if typing.TYPE_CHECKING:
    from collections.abc import Callable


def fork_child(
    command: tuple[str | bytes | os.PathLike[str] | os.PathLike[bytes], ...]
    | list[str | bytes | os.PathLike[str] | os.PathLike[bytes]]
    | Callable[[], typing.Any],
    env: dict[str, str],
) -> tuple[int, int]:
    """Fork a child process that runs *command* with *env* on a new pty.

    A callable command is called in the child, which then exits with 0, also when it raises.
    A command that cannot be started exits with 127, as in a shell.
    A command starts with SIGPIPE and SIGXFSZ at their default actions, as with :mod:`subprocess`.
    Python itself ignores both.

    :returns: in the parent, the child's pid and the pty master. The child never returns.
    :raises OSError: no pty or no process could be created.
    """
    # imported on every platform this runs on: nothing calls it on Windows
    pid, master = pty.fork()  # pylint: disable=possibly-used-before-assignment

    if pid == 0:
        if callable(command):
            try:
                # noinspection PyBroadException
                try:
                    command()
                except BaseException:  # noqa: BLE001  # special case
                    sys.stderr.write(traceback.format_exc())
                for stream in (sys.stderr, sys.stdout):
                    with suppress(OSError, ValueError):
                        stream.flush()
            finally:
                os._exit(0)
        try:
            # a command is still run when its signals cannot be reset to their default actions
            with suppress(OSError, ValueError):
                for signum in (signal.SIGPIPE, signal.SIGXFSZ):
                    signal.signal(signum, signal.SIG_DFL)
            os.execvpe(command[0], command, env)  # noqa: S606
        except (OSError, TypeError, ValueError) as exc:
            reason = getattr(exc, "strerror", None) or exc
            with suppress(OSError):
                os.write(2, f"{os.fsdecode(command[0])}: {reason}\r\n".encode(errors="replace"))
        finally:
            # 127 is the shell's "command not found" status
            os._exit(127)

    return pid, master


def set_size(master: int, width: int, height: int) -> None:
    """Tell the pty of *master* the terminal window is now *width* by *height* characters.

    :raises OSError: the pty refuses the size, or *master* is not open.
    """
    winsize = struct.pack("HHHH", height, width, 0, 0)
    # imported on every platform this runs on: nothing calls it on Windows
    fcntl.ioctl(master, termios.TIOCSWINSZ, winsize)  # pylint: disable=possibly-used-before-assignment


def set_nonblocking(master: int) -> int:
    """Make reads and writes on *master* return at once instead of waiting.

    :returns: the file status flags before, for :func:`restore_flags`.
    :raises OSError: *master* is not open.
    """
    flags = fcntl.fcntl(master, fcntl.F_GETFL)
    fcntl.fcntl(master, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    return flags


def restore_flags(master: int, flags: int) -> None:
    """Give *master* back the file status *flags* that :func:`set_nonblocking` returned.

    :raises OSError: *master* is not open.
    """
    fcntl.fcntl(master, fcntl.F_SETFL, flags)


def read(master: int) -> bytes | None:
    """Read the output that arrived on the non-blocking *master*.

    :returns: the output, ``b""`` when the child side is closed, or ``None`` when nothing arrived.
    :raises OSError: reading failed for another reason.
    """
    try:
        return os.read(master, 4096)
    except BlockingIOError:
        return None
    except OSError as exc:
        # Linux reports a pty whose child side is closed as EIO, not as end of file
        if exc.errno == errno.EIO:
            return b""
        raise


def write(master: int, data: bytes | bytearray) -> int:
    """Write what the non-blocking *master* takes of *data* now.

    :returns: the number of leading bytes of *data* written, 0 when the pty takes none now.
    :raises SessionClosedError: the child side of the pty is closed.
    :raises OSError: writing failed for another reason.
    """
    try:
        return os.write(master, data)
    except BlockingIOError:
        return 0
    except OSError as exc:
        if exc.errno == errno.EIO:
            raise SessionClosedError("the child side of the pty is closed") from exc
        raise


def write_to_blocking(master: int, data: bytes | bytearray) -> int:
    """Write what a blocking *master* takes of *data* now, non-blocking for this write only.

    :returns: as :func:`write`.
    :raises SessionClosedError: as :func:`write`.
    :raises OSError: as :func:`write`.
    """
    flags = fcntl.fcntl(master, fcntl.F_GETFL)
    fcntl.fcntl(master, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    try:
        return write(master, data)
    finally:
        fcntl.fcntl(master, fcntl.F_SETFL, flags)


def end_child(
    pid: int,
    master: int,
    store_status: Callable[[int], object],
    *,
    poll: Callable[[int, float, Callable[[int], object]], bool] | None = None,
) -> None:
    """Signal the child *pid* until it exits, close *master*, and reap the child.

    Signals escalate from SIGHUP to SIGKILL, each sent only while the child runs.
    A child that may not be signalled, such as a setuid program, only gets the hangup from closing the master.
    It is then waited for at most one second, and left unreaped if it keeps running.
    A child that SIGKILL did not end within that second is reaped by a daemon thread instead.
    The master is closed and the child is waited for also when sending a signal raises.

    :param pid: the child, which this function reaps or leaves to the thread.
    :param master: the pty master of the child, closed by this function.
    :param store_status: called with the exit status of the reaped child, in the form of
        :attr:`subprocess.Popen.returncode`, from that thread for a child it reaps.
        It is not called for a child reaped elsewhere.
    :param poll: called instead of :func:`poll_exit` to wait for the child, with the same arguments and result.
    :raises OSError: closing *master* failed; the child is still waited for.
    """
    poll = poll or poll_exit
    reaped = killed = False
    try:
        try:
            for sig in (signal.SIGHUP, signal.SIGCONT, signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    # reaped by someone else: a further signal could hit a process that reuses the pid
                    reaped = True
                    break
                except PermissionError:
                    # e.g. a setuid child: only the hangup from closing the master below reaches it
                    break
                killed = sig == signal.SIGKILL
                if reaped := poll(pid, 0.1, store_status):
                    break
        finally:
            os.close(master)
    finally:
        if not reaped and not poll(pid, 1.0, store_status) and killed:

            def reap() -> None:
                with suppress(ChildProcessError):  # reaped by someone else
                    store_status(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))

            threading.Thread(target=reap, name=f"urwid.Terminal reaper of {pid}", daemon=True).start()


def poll_exit(pid: int, timeout: float, store_status: Callable[[int], object]) -> bool:
    """Poll for the exit of the child *pid* for up to *timeout* seconds.

    The status of a child reaped here is given to *store_status*.

    :returns: whether the child is reaped, here or elsewhere.
    """
    deadline = time.monotonic() + timeout
    with suppress(ChildProcessError):  # reaped by someone else
        while (reaped := os.waitpid(pid, os.WNOHANG))[0] == 0:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.01)
        store_status(os.waitstatus_to_exitcode(reaped[1]))
    return True


class PtyTransport(TerminalTransport):
    """A child process on a pty, the transport of a :class:`~urwid.Terminal` built without one.

    It owns the child's :attr:`pid` and the pty :attr:`master`, both ``None`` until :meth:`start`.
    The master is non-blocking from the start on.

    :param command: what :func:`fork_child` runs.
    :param env: the child's environment, ``TERM`` included.
    :param poll: what :func:`end_child` waits for the child with, see there.
    """

    __slots__ = ("_closed", "_eof", "_poll", "_size", "command", "env", "exit_status", "master", "pid")

    def __init__(
        self,
        command: tuple[str | bytes | os.PathLike[str] | os.PathLike[bytes], ...]
        | list[str | bytes | os.PathLike[str] | os.PathLike[bytes]]
        | Callable[[], typing.Any],
        env: dict[str, str],
        *,
        poll: Callable[[int, float, Callable[[int], object]], bool] | None = None,
    ) -> None:
        self.command = command
        self.env = env
        self._poll = poll
        #: The child's pid, ``None`` before :meth:`start`.
        self.pid: int | None = None
        #: The pty master, ``None`` before :meth:`start`.
        self.master: int | None = None
        self._size: tuple[int, int] | None = None
        self._eof = False
        self._closed = False
        self.exit_status: int | None = None

    def start(self, width: int, height: int) -> None:
        """Fork the child on a new pty of *width* by *height* characters.

        :raises TransportClosedError: :meth:`close` was called before.
        :raises RuntimeError: the transport was started before.
        :raises OSError: the child could not be started, or the pty refused the size;
            a child that was forked is ended before.
        """
        if self._closed:
            raise TransportClosedError("the transport was closed before it was started")
        if self.pid is not None:
            raise RuntimeError("a transport is started once")
        pid, master = fork_child(self.command, self.env)
        with contextlib.ExitStack() as undo:
            # the transport stays new when the start fails, so the status of this child is nobody's
            undo.callback(end_child, pid, master, lambda _status: None)
            set_nonblocking(master)
            set_size(master, width, height)
            undo.pop_all()
        self.pid, self.master, self._size = pid, master, (width, height)

    def fileno(self) -> int:
        """Return the pty master."""
        return typing.cast("int", self.master)

    def read(self) -> bytes | None:
        """Return the child's output, see :func:`read`; ``b""`` again on every call after the end.

        :raises OSError: as :func:`read`.
        """
        if self._eof:
            return b""
        data = read(typing.cast("int", self.master))
        self._eof = data == b""
        return data

    def write(self, data: bytes) -> int:
        """Write what the pty takes of *data* now, see :func:`write`.

        :raises SessionClosedError: the child side of the pty is closed.
        :raises OSError: as :func:`write`.
        """
        return write(typing.cast("int", self.master), data)

    def resize(self, width: int, height: int) -> None:
        """Set the pty's size, unless it has that size already.

        :raises OSError: as :func:`set_size`.
        """
        if self._size == (width, height):
            return
        set_size(typing.cast("int", self.master), width, height)
        self._size = (width, height)

    def close(self) -> None:
        """End the child and close the master, see :func:`end_child`; :attr:`exit_status` keeps how it ended.

        :raises OSError: as :func:`end_child`.
        """
        if self._closed:
            return
        self._closed = True
        if self.pid is None or self.pid <= 0:
            return

        def store_status(status: int) -> None:
            self.exit_status = status

        end_child(self.pid, typing.cast("int", self.master), store_status, poll=self._poll)
