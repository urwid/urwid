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
import logging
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

    from urwid.vterm import _ctty

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Generator, Sequence

#: The helper the child runs to take the pty as its controlling terminal, see :mod:`urwid.vterm._ctty`.
_CTTY_HELPER: typing.Final = os.path.join(os.path.dirname(__file__), "_ctty.py")
#: Seconds after the start from which input no longer waits for the child's pipe to reach end of file.
_HOLD_LIMIT: typing.Final = 2.0
#: Seconds close() waits for a read, write or resize of the master on another thread to end.
_CLOSE_WAIT: typing.Final = 1.0

_LOGGER = logging.getLogger(__package__)


def start_child(
    command: Sequence[str | bytes | os.PathLike[str] | os.PathLike[bytes]],
    env: dict[str, str],
    width: int,
    height: int,
) -> tuple[int, int, int] | None:
    """Start *command* with *env* on a new pty of *width* by *height* characters.

    No code of this process runs in the child: it starts this interpreter afresh on the :mod:`urwid.vterm._ctty`
    helper file, which takes the pty as its controlling terminal and replaces itself with the command.
    ``sys.executable`` is taken to be that interpreter, as :mod:`multiprocessing` takes it.
    The command gets exactly *env*, and SIGPIPE and SIGXFSZ at their default actions, as with :mod:`subprocess`.
    A command that cannot be started exits with 127, after a message on the pty.

    The helper starts with the signals of this process's terminal blocked:
    until it leads a session of its own, it is in this process's process group, which they reach.

    Nothing is started where the helper cannot run or the command cannot be passed to it, and
    :func:`fork_child` then starts the command and reports what fails in the child:

    - ``sys.executable`` is no interpreter that can run a file, as in a frozen application;
    - the helper is not a file on disk, as with urwid imported from a zip file;
    - this Python has no :func:`os.posix_spawn`, as PyPy;
    - *command* is a string;
    - the interpreter cannot be started with the argument list and *env*, for example as one holds a NUL.

    :returns: the child's pid, the pty master, and the non-blocking read end of a pipe.
        The pipe reaches end of file once the child has taken the pty, or has ended.
        ``None`` when nothing was started.
    :raises OSError: no pty or pipe could be created, the pty refused the size,
        or a descriptor could not be moved off those the child gets.
    """
    if (
        isinstance(command, (str, bytes))
        or not hasattr(os, "posix_spawn")
        or getattr(sys, "frozen", False)
        or not sys.executable
        or not os.path.isfile(_CTTY_HELPER)
    ):
        return None
    # The helper restores LC_CTYPE, which the interpreter's locale coercion (PEP 538) may set at its start.
    lc_ctype = "=" + env["LC_CTYPE"] if "LC_CTYPE" in env else "-"
    blocked = signal.pthread_sigmask(signal.SIG_BLOCK, ())
    added = sorted(_ctty.TERMINAL_SIGNALS - blocked)  # pylint: disable=possibly-used-before-assignment
    argv = [sys.executable, "-I", "-S", _CTTY_HELPER, lc_ctype, ",".join(str(int(s)) for s in added) or "-", *command]
    master, child_side = os.openpty()
    with contextlib.ExitStack() as undo:
        undo.callback(os.close, master)
        # the child's ends are closed in this process on every path
        with contextlib.ExitStack() as child_ends:
            child_ends.callback(os.close, child_side)
            taken, taken_by_child = os.pipe()
            undo.callback(os.close, taken)
            child_ends.callback(os.close, taken_by_child)

            def above_the_child_fds(fd: int) -> int:
                """Return *fd*, or a copy of it above the descriptors the child gets, also closed on every path.

                dup2() onto itself would keep it closed on exec, and onto another of them would replace that one.
                """
                if fd > _ctty.PTY_TAKEN_FD:
                    return fd
                # fcntl exists wherever a pty does
                moved: int = fcntl.fcntl(  # pylint: disable=possibly-used-before-assignment
                    fd,
                    fcntl.F_DUPFD_CLOEXEC,
                    _ctty.PTY_TAKEN_FD + 1,
                )
                child_ends.callback(os.close, moved)
                return moved

            child_side, taken_by_child = above_the_child_fds(child_side), above_the_child_fds(taken_by_child)
            os.set_blocking(taken, False)
            # before the start, so the child never reads another size
            set_size(master, width, height)
            try:
                pid = os.posix_spawn(
                    sys.executable,
                    argv,
                    env,
                    file_actions=[
                        *[(os.POSIX_SPAWN_DUP2, child_side, fd) for fd in (0, 1, 2)],
                        (os.POSIX_SPAWN_DUP2, taken_by_child, _ctty.PTY_TAKEN_FD),
                    ],
                    setsigmask=blocked | set(added),
                )
            except (OSError, TypeError, ValueError):
                # fork_child() then reports in the child what fails for the command
                return None
        undo.pop_all()
    return pid, master, taken


def fork_child(
    command: tuple[str | bytes | os.PathLike[str] | os.PathLike[bytes], ...]
    | list[str | bytes | os.PathLike[str] | os.PathLike[bytes]]
    | Callable[[], typing.Any],
    env: dict[str, str],
) -> tuple[int, int]:
    """Fork a child process that runs *command* with *env* on a new pty.

    Python runs in the forked child before the command starts, and runs a callable command there entirely.
    In a process with other threads that is unsafe: a lock another thread held at the fork stays locked in the child.
    :func:`start_child` starts a command without that, where it can.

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
    A command is started by :func:`start_child`, and a callable command, or a command it does not start,
    by :func:`fork_child`.

    :param command: the command and its arguments, or a callable to call in the child.
    :param env: the child's environment, ``TERM`` included.
    :param poll: what :func:`end_child` waits for the child with, see there.
    """

    __slots__ = (
        "_close_lock",
        "_closed",
        "_eof",
        "_hold",
        "_idle",
        "_poll",
        "_size",
        "_users",
        "command",
        "env",
        "exit_status",
        "master",
        "pid",
    )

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
        # Makes close() run once, also when two threads call it: a second os.close() could hit a reused number.
        self._close_lock = threading.Lock()
        # The read(), write() and resize() calls using the master now; close() closes it once none is left,
        # so none of them reaches a closed descriptor, or a number another thread opened since.
        self._users = 0
        self._idle = threading.Condition(self._close_lock)
        # The read end of start_child()'s pipe, and the time.monotonic() deadline of the wait on it.
        # None once input goes to the pty.
        self._hold: tuple[int, float] | None = None
        self.exit_status: int | None = None

    def start(self, width: int, height: int) -> None:
        """Start the child on a new pty of *width* by *height* characters.

        :raises TransportClosedError: :meth:`close` was called before.
        :raises RuntimeError: the transport was started before.
        :raises OSError: the child could not be started, or the pty refused the size;
            a child that was started is ended before.
        """
        if self._closed:
            raise TransportClosedError("the transport was closed before it was started")
        if self.pid is not None:
            raise RuntimeError("a transport is started once")
        started = None if callable(self.command) else start_child(self.command, self.env, width, height)
        if started is None:
            pid, master = fork_child(self.command, self.env)
            hold = None
        else:
            pid, master, hold = started
        with contextlib.ExitStack() as undo:
            # the transport stays new when the start fails, so the status of this child is nobody's
            undo.callback(end_child, pid, master, lambda _status: None)
            if hold is not None:
                undo.callback(os.close, hold)
            set_nonblocking(master)
            if started is None:
                set_size(master, width, height)
            undo.pop_all()
        self.pid, self.master, self._size = pid, master, (width, height)
        self._hold = None if hold is None else (hold, time.monotonic() + _HOLD_LIMIT)

    def fileno(self) -> int:
        """Return the pty master."""
        return typing.cast("int", self.master)

    @contextlib.contextmanager
    def _using(self) -> Generator[bool]:
        """Count the block as a call that uses the master, unless :meth:`close` was called.

        A :meth:`close` waiting for the last counted block is woken when it ends.

        :returns: whether the block may use the master; it is not counted when it may not.
        """
        with self._close_lock:
            usable = not self._closed
            if usable:
                self._users += 1
        try:
            yield usable
        finally:
            if usable:
                with self._close_lock:
                    self._users -= 1
                    if not self._users:
                        self._idle.notify_all()

    def read(self) -> bytes | None:
        """Return the child's output, see :func:`read`; ``b""`` again on every call after the end or :meth:`close`.

        :raises OSError: as :func:`read`.
        """
        if self._eof:
            return b""
        with self._using() as usable:
            if not usable:
                return b""
            data = read(typing.cast("int", self.master))
        self._eof = data == b""
        return data

    def write(self, data: bytes) -> int:
        """Write what the pty takes of *data* now, see :func:`write`.

        A child :func:`start_child` started takes the pty some milliseconds after the start.
        Until then nothing is taken, and the caller keeps the input.
        The pty has no foreground process group before that.
        Its driver would drop a Ctrl-C, together with the input before it.
        A write ``_HOLD_LIMIT`` seconds or more after the start is no longer held, as the child may never signal.

        :returns: the number of leading bytes of *data* written, 0 while the input is held or the pty takes none.
        :raises SessionClosedError: the child side of the pty is closed, or :meth:`close` was called.
        :raises OSError: as :func:`write`.
        """
        with self._using() as usable:
            if not usable:
                raise SessionClosedError("the transport is closed")
            if self._hold is not None:
                # Under the lock as well, as a close() that stopped waiting for this call takes the pipe.
                # Both calls are non-blocking.
                with self._close_lock:
                    if self._hold is not None:
                        pipe, limit = self._hold
                        try:
                            os.read(pipe, 1)
                        except BlockingIOError:
                            # the child has not closed its end of the pipe yet
                            if time.monotonic() < limit:
                                return 0
                        # cleared first, so a failed close cannot leave a number that may name another descriptor
                        self._hold = None
                        os.close(pipe)
            return write(typing.cast("int", self.master), data)

    def resize(self, width: int, height: int) -> None:
        """Set the pty's size, unless it has that size already; after :meth:`close`, do nothing.

        :raises OSError: as :func:`set_size`.
        """
        if self._size == (width, height):
            return
        with self._using() as usable:
            if not usable:
                return
            set_size(typing.cast("int", self.master), width, height)
        self._size = (width, height)

    def close(self) -> None:
        """End the child and close the master, see :func:`end_child`; :attr:`exit_status` keeps how it ended.

        A :meth:`read`, :meth:`write` or :meth:`resize` running on another thread ends first.
        Each is one non-blocking call, so the wait is bounded by ``_CLOSE_WAIT`` only against a defect.
        Calls made afterwards do not use the master.

        :raises OSError: as :func:`end_child`.
        """
        with self._close_lock:
            if self._closed:
                return
            self._closed = True
            idle = self._idle.wait_for(lambda: not self._users, _CLOSE_WAIT)
            hold, self._hold = self._hold, None
        if not idle:
            # closing the master anyway is what hangs up the child
            _LOGGER.warning("A call on the pty master did not end within %s seconds; closing it anyway", _CLOSE_WAIT)
        try:
            if self.pid is None or self.pid <= 0:
                return

            def store_status(status: int) -> None:
                self.exit_status = status

            end_child(self.pid, typing.cast("int", self.master), store_status, poll=self._poll)
        finally:
            if hold is not None:
                os.close(hold[0])
