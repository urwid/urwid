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

"""The child process on a pty: starting it, sizing and writing to the pty, and ending it.

Every function takes the pid or the pty master it acts on, and keeps nothing between calls.
"""

from __future__ import annotations

import fcntl
import os
import pty
import signal
import struct
import sys
import termios
import threading
import time
import traceback
import typing
from contextlib import suppress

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

    :returns: in the parent, the child's pid and the pty master. The child never returns.
    :raises OSError: no pty or no process could be created.
    """
    pid, master = pty.fork()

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
    fcntl.ioctl(master, termios.TIOCSWINSZ, winsize)


def write_available(master: int, data: bytearray) -> None:
    """Write as much of *data* to *master* as the pty takes now, without blocking.

    What was written is removed from the front of *data* after each write, so it is gone also when a later write raises.

    :raises OSError: writing to *master* failed for a reason other than a full pty.
    """
    flags = fcntl.fcntl(master, fcntl.F_GETFL)
    # non-blocking for this write only: the reads stay blocking, guarded by select()
    fcntl.fcntl(master, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    try:
        with suppress(BlockingIOError):
            while data:
                del data[: os.write(master, data)]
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
