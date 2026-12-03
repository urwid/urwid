#!/usr/bin/env python3
# Urwid terminal emulation widget: the controlling terminal of a child on a pty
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
#
# /// script
# requires-python = ">=3.8"
# dependencies = []
# ///
"""Take standard input as the controlling terminal, then replace this process with the command in the arguments.

Run as ``python -I -S _ctty.py LC_CTYPE BLOCKED command [argument ...]``,
with a pty as standard input, output and error.
:func:`urwid.vterm._pty.start_child` starts it so, and no code of the starting process runs in the child.

- LC_CTYPE is ``=`` and the caller's value, or ``-`` when the caller had none.
  The interpreter's locale coercion (PEP 538) may set it at its start, so it is put back for the command.
- BLOCKED lists the numbers of the :data:`TERMINAL_SIGNALS` the caller blocked for this process's start,
  comma-separated, or is ``-``.
  The caller's terminal sends them to this process until it leads a session of its own.
  Once it does, every one of the :data:`TERMINAL_SIGNALS` still pending is discarded, and those in BLOCKED are
  unblocked, so the command starts with the caller's signal mask.
- SIGPIPE and SIGXFSZ are set to their default actions, which Python ignores at its start, as with
  :mod:`subprocess`.
  The :data:`TERMINAL_SIGNALS` are set to their default actions, unless ignored when this process started.
- A new session is started, with the pty as its controlling terminal.
  Descriptor :data:`PTY_TAKEN_FD`, the write end of the caller's pipe, is closed then.
  The caller reads end of file on its end, and writes no input to the pty until then, or until it stops waiting.
  Before that the pty has no foreground process group, and its driver would drop a Ctrl-C.
- The command is found on ``PATH`` as in a shell, and gets the environment this process was given.
- A command that cannot be started, or a pty that cannot become the controlling terminal, is reported on standard
  error, and the exit status is 127, as in a shell.
  Arguments without a command end the process with 127 and no message.
"""

from __future__ import annotations

import contextlib
import dataclasses
import fcntl
import os
import signal
import sys
import termios
import typing

if typing.TYPE_CHECKING:
    from collections.abc import Sequence

#: The exit status of a command that could not be started, the shell's "command not found".
NOT_STARTED: typing.Final = 127
#: The descriptor of the write end of the caller's pipe, closed once the pty is the controlling terminal.
PTY_TAKEN_FD: typing.Final = 3
#: The signals a terminal sends to its foreground process group, SIGHUP for a hangup included.
TERMINAL_SIGNALS: typing.Final = frozenset(
    {signal.SIGHUP, signal.SIGINT, signal.SIGQUIT, signal.SIGTSTP, signal.SIGTTIN, signal.SIGTTOU},
)


@dataclasses.dataclass(frozen=True)
class Arguments:
    """The parsed arguments of the helper."""

    #: The caller's LC_CTYPE, ``None`` when it had none.
    lc_ctype: str | None
    #: The signals the caller blocked for the start.
    blocked: frozenset[int]
    #: The command and its arguments.
    command: tuple[str, ...]


def report(message: str) -> None:
    """Write *message* as a line on standard error, which may be gone already."""
    with contextlib.suppress(OSError):
        os.write(2, f"{message}\r\n".encode(errors="replace"))


def parse_args(argv: Sequence[str] | None = None) -> Arguments | None:
    """Parse the LC_CTYPE marker, the blocked signals and the command.

    The command's own arguments are passed on as they are, options included, so no option parser reads them.

    :param argv: the arguments; those of this process when ``None``.
    :returns: the arguments, or ``None`` when there is no command.
    :raises ValueError: a marker is malformed.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 3:
        return None
    lc_ctype, blocked, *command = args
    if lc_ctype != "-" and not lc_ctype.startswith("="):
        raise ValueError(f"not a LC_CTYPE marker: {lc_ctype}")
    return Arguments(
        None if lc_ctype == "-" else lc_ctype[1:],
        frozenset() if blocked == "-" else frozenset(int(signum) for signum in blocked.split(",")),
        tuple(command),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Take standard input as the controlling terminal and run the command in *argv*.

    :param argv: as :func:`parse_args` takes it.
    :returns: :data:`NOT_STARTED` when the command could not be started; otherwise this function does not return.
    """
    try:
        arguments = parse_args(argv)
    except ValueError as exc:
        report(f"urwid-terminal: {exc}")
        return NOT_STARTED
    if arguments is None:
        return NOT_STARTED
    if arguments.lc_ctype is None:
        os.environ.pop("LC_CTYPE", None)
    else:
        os.environ["LC_CTYPE"] = arguments.lc_ctype
    for signum in (signal.SIGPIPE, signal.SIGXFSZ):
        signal.signal(signum, signal.SIG_DFL)
    ignored = {signum for signum in sorted(TERMINAL_SIGNALS) if signal.getsignal(signum) is signal.SIG_IGN}
    try:
        os.setsid()
    except OSError as exc:
        report(f"urwid-terminal: no session of its own: {exc.strerror or exc}")
        return NOT_STARTED
    # A signal still pending was meant for this process, from the caller's terminal or from the caller ending it.
    # Ignoring it discards it, so the command does not get it.
    for signum in sorted(TERMINAL_SIGNALS):
        signal.signal(signum, signal.SIG_IGN)
        if signum not in ignored:
            signal.signal(signum, signal.SIG_DFL)
    signal.pthread_sigmask(signal.SIG_UNBLOCK, arguments.blocked)
    try:
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    except OSError as exc:
        report(f"urwid-terminal: the pty cannot be the controlling terminal: {exc.strerror or exc}")
        return NOT_STARTED
    with contextlib.suppress(OSError):
        os.close(PTY_TAKEN_FD)
    try:
        os.execvp(arguments.command[0], arguments.command)  # noqa: S606  # the command is run without a shell
    except OSError as exc:
        report(f"{arguments.command[0]}: {exc.strerror or exc}")
    return NOT_STARTED


if __name__ == "__main__":
    sys.exit(main())
