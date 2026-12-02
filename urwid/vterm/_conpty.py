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

"""A child process of :class:`~urwid.Terminal` on Windows, on a pseudoconsole (ConPTY)."""

from __future__ import annotations

import contextlib
import ctypes
import logging
import os
import sys
import threading
import time
import typing

from urwid.vterm._transport import InputClosedError, ThreadedTransport, TransportClosedError

if typing.TYPE_CHECKING:
    import types
    from collections.abc import Mapping, Sequence

__all__ = ("ConPtyTransport",)

_LOGGER = logging.getLogger(__package__)

#: the most bytes one read of the pseudoconsole's output returns
_READ_SIZE: typing.Final = 1 << 16
#: seconds a program has to end after its pseudoconsole closed, before it is ended by force
_EXIT_GRACE: typing.Final = 0.5
#: seconds to wait for the end of a program ended by force
_TERMINATE_WAIT: typing.Final = 1.0
#: the characters that make an argument need quotes in a command line
_QUOTED: typing.Final = frozenset(' \t\n\v"')


def _api() -> types.ModuleType:
    """Return the ctypes bindings of the pseudoconsole.

    :raises NotImplementedError: outside Windows, and before Windows 10 1809, which have no pseudoconsole.
    """
    if sys.platform != "win32":
        raise NotImplementedError("the pseudoconsole (ConPTY) exists on Windows only")
    try:
        from urwid.vterm import _conpty_api  # ctypes.WinDLL exists on Windows only
    except AttributeError as exc:
        # a kernel32 function the bindings declare is missing
        raise NotImplementedError("the pseudoconsole (ConPTY) needs Windows 10 1809 or later") from exc
    return _conpty_api


def _quote(argument: str) -> str:
    r"""Return *argument* quoted for a command line, as the Microsoft C runtime splits one.

    >>> print(_quote("plain"), _quote("two words"), _quote('say "hi"'), _quote("c:\\x y\\"), _quote(""))
    plain "two words" "say \"hi\"" "c:\x y\\" ""
    """
    if argument and not _QUOTED.intersection(argument):
        return argument
    quoted = ['"']
    backslashes = 0
    for char in argument:
        if char == "\\":
            backslashes += 1
            continue
        # backslashes are literal unless a quote follows them, which they then escape in pairs
        quoted.append("\\" * (backslashes * 2 + 1) + char if char == '"' else "\\" * backslashes + char)
        backslashes = 0
    quoted.append("\\" * (backslashes * 2) + '"')
    return "".join(quoted)


def command_line(command: Sequence[str | bytes | os.PathLike[str] | os.PathLike[bytes]] | str | None) -> str:
    r"""Return the command line of *command*: a program and its arguments, or a command line already.

    ``None`` is ``COMSPEC``, the command interpreter.

    >>> print(command_line(["python", "-c", "print('a b')"]))
    python -c "print('a b')"
    """
    if command is None:
        return os.environ.get("COMSPEC", "cmd.exe")
    if isinstance(command, str):
        return command
    if not command:
        raise ValueError("the command is empty")
    return " ".join(_quote(os.fsdecode(argument)) for argument in command)


def environment_block(env: Mapping[str, str]) -> str:
    """Return *env* as the environment block of a new process: ``NAME=value`` strings, sorted, each ended by a NUL.

    :raises ValueError: a name is empty, holds ``=`` after its first character, or a name or value holds a NUL.
    """
    for name, value in env.items():
        if not name or "=" in name[1:] or "\0" in name or "\0" in value:
            raise ValueError(f"the environment cannot hold the variable {name!r}")
    block = "".join(f"{name}={value}\0" for name, value in sorted(env.items(), key=lambda item: item[0].upper()))
    # the block ends with one more NUL, and an empty block is two of them
    return block + "\0" if block else "\0\0"


class ConPtyTransport(ThreadedTransport):
    """A program on a Windows pseudoconsole (ConPTY), the transport of a :class:`~urwid.Terminal` on Windows.

    The pseudoconsole turns the program's console calls into the control sequences of xterm, and the keys the widget
    sends back into console input, so a :class:`~urwid.Terminal` shows it with the ``"conpty"`` terminal type.
    :meth:`close` closes the pseudoconsole, which sends the program ``CTRL_CLOSE_EVENT``,
    and ends a program that has not ended half a second later.
    :attr:`exit_status` is set before the widget reads end of file.

    :param command: the program and its arguments, quoted as the Microsoft C runtime splits a command line,
        or a command line as one string; ``None`` runs ``COMSPEC``, the command interpreter.
    :param env: the program's environment, ``None`` for this process's.
    :param close_timeout: as for :class:`ThreadedTransport`.
    :raises NotImplementedError: outside Windows, and before Windows 10 1809, which have no pseudoconsole.
    :raises ValueError: *command* is empty, or *env* holds a variable Windows cannot hold.

    .. warning::

        Before Windows build 26100 (Windows 11 24H2 and Windows Server 2025), closing a pseudoconsole waits
        for its output to be read; this transport does not wait for that, but it has not been run on such a build.
    """

    __slots__ = (
        "_buffer",
        "_close_event",
        "_command_line",
        "_coordinator",
        "_environment",
        "_handles_lock",
        "_input",
        "_output",
        "_process",
        "_pseudo_console",
        "_status_known",
        "_win",
        "exit_status",
    )

    def __init__(
        self,
        command: Sequence[str | bytes | os.PathLike[str] | os.PathLike[bytes]] | str | None = None,
        env: Mapping[str, str] | None = None,
        *,
        close_timeout: float = 2.0,
    ) -> None:
        self._win = _api()
        super().__init__(close_timeout=close_timeout)
        self._command_line = command_line(command)
        self._environment = None if env is None else environment_block(env)
        self.exit_status: int | None = None
        # guards the handles another thread may release: _pseudo_console, _close_event and the pipe ends
        self._handles_lock = threading.Lock()
        # the handles, None before connect(): the pipe ends the reader and the writer use, the pseudoconsole,
        # the program, and the event that asks the coordinator to end the session
        self._output: int | None = None
        self._input: int | None = None
        self._pseudo_console: int | None = None
        self._process: int | None = None
        self._close_event: int | None = None
        # set once exit_status holds the program's status, or the coordinator gave up on it
        self._status_known = threading.Event()
        self._coordinator: threading.Thread | None = None
        self._buffer = ctypes.create_string_buffer(_READ_SIZE)

    def connect(self, width: int, height: int) -> None:
        """Create the pseudoconsole of *width* by *height* characters and start the program on it.

        :raises OSError: a Windows call failed; what was created is released again.
        """
        win = self._win
        with contextlib.ExitStack() as undo:
            input_read, input_write = win.create_pipe()
            undo.callback(win.close_handle, input_write)
            # the ends the pseudoconsole reads and writes, which it holds duplicates of
            given = undo.enter_context(contextlib.ExitStack())
            given.callback(win.close_handle, input_read)
            output_read, output_write = win.create_pipe()
            given.callback(win.close_handle, output_write)
            read_end = undo.enter_context(contextlib.ExitStack())
            read_end.callback(win.close_handle, output_read)
            pseudo_console = win.create_pseudo_console(width, height, input_read, output_write)
            undo.callback(win.close_pseudo_console, pseudo_console)
            # Before build 26100 closing a pseudoconsole can wait until its output is read, so on a failure the read
            # end is closed first.
            undo.push(read_end.pop_all())
            close_event = win.create_event()
            undo.callback(win.close_handle, close_event)
            process = win.create_process(self._command_line, self._environment, pseudo_console)
            undo.callback(win.close_handle, process)
            undo.callback(win.terminate, process)
            given.close()
            with self._handles_lock:
                self._output, self._input = output_read, input_write
                self._pseudo_console, self._process, self._close_event = pseudo_console, process, close_event
            # from here on the attributes own the handles, which a close() on another thread may release already
            undo.pop_all()
            undo.callback(self._abandon_start)
            coordinator = threading.Thread(
                target=self._coordinate,
                name=f"{type(self).__name__} coordinator",
                daemon=True,
            )
            coordinator.start()
            undo.pop_all()
        self._coordinator = coordinator

    def start(self, width: int, height: int) -> None:
        """Start the program on a pseudoconsole of *width* by *height* characters, see :meth:`ThreadedTransport.start`.

        :raises TransportClosedError: as :meth:`ThreadedTransport.start`.
        :raises RuntimeError: as :meth:`ThreadedTransport.start`.
        :raises OSError: as :meth:`connect`.
        """
        try:
            super().start(width, height)
        except TransportClosedError:
            # closed while connect() ran: the program is being ended, and no worker uses the pipes
            self._release_pipes()
            raise

    def receive(self) -> bytes:
        """Return the next output of the pseudoconsole, or ``b""`` once it ended and :attr:`exit_status` is set.

        :raises OSError: reading the pipe failed.
        """
        data: bytes = self._win.read(self._output, self._buffer)
        if data:
            return data
        if not self._closing():
            # The output ends after the program, or alone when the pseudoconsole failed: the coordinator ends the
            # program in both cases, so the end of file comes after its status.
            self._request_end()
            if not self._status_known.wait(self._close_timeout):
                _LOGGER.warning("The exit status of the program on the pseudoconsole is not known")
        return b""

    def send(self, data: bytes) -> None:
        """Write all of *data* to the pseudoconsole's input.

        :raises InputClosedError: the pseudoconsole takes no more input.
        :raises OSError: writing the pipe failed.
        """
        view = memoryview(data)
        while view:
            try:
                written = self._win.write(self._input, bytes(view))
            except BrokenPipeError as exc:
                raise InputClosedError("the pseudoconsole takes no more input") from exc
            view = view[written:]

    def send_size(self, width: int, height: int) -> None:
        """Resize the pseudoconsole, unless it is closing.

        :raises OSError: the pseudoconsole refused the size.
        """
        # ResizePseudoConsole returns at once, also while the output is not read (measured on build 26300)
        with self._handles_lock:
            if self._pseudo_console is not None:
                self._win.resize_pseudo_console(self._pseudo_console, width, height)

    def disconnect(self) -> None:
        """Ask the coordinator to end the session, and cancel the reader's and the writer's calls on the pipes."""
        self._request_end()
        with self._handles_lock:
            for handle in (self._output, self._input):
                if handle is not None:
                    self._win.cancel_io(handle)

    def close(self) -> None:
        """End the session, see :meth:`ThreadedTransport.close`, and wait for the program's status.

        The pipes are closed once their workers are out of every call on them; a worker still running at the
        deadline keeps its pipe open.
        The wait for the status ends at the same deadline.
        """
        deadline = time.monotonic() + self._close_timeout
        super().close()
        self._release_pipes()
        if self._coordinator is not None:
            self._coordinator.join(max(0.0, deadline - time.monotonic()))
            if self._coordinator.is_alive():
                _LOGGER.warning("%s did not end within %s seconds", self._coordinator.name, self._close_timeout)

    def _release_pipes(self) -> None:
        """Close the pipe ends whose worker never started or ended."""
        reader, writer = self._threads or (None, None)
        with self._handles_lock:
            for worker, name in ((reader, "_output"), (writer, "_input")):
                handle = getattr(self, name)
                if handle is None:
                    continue
                setattr(self, name, None)
                if worker is None or not worker.is_alive():
                    self._win.close_handle(handle)
                else:
                    # still inside a call on the pipe: closed once it returned
                    try:
                        threading.Thread(
                            target=self._close_after,
                            args=(worker, handle),
                            name=f"{type(self).__name__} pipe closer",
                            daemon=True,
                        ).start()
                    except RuntimeError:
                        _LOGGER.warning("No thread is left to close a pipe of %s, which stays open", worker.name)

    def _close_after(self, worker: threading.Thread, handle: int) -> None:
        """Close the pipe end *handle* once *worker*, the thread that uses it, ended."""
        worker.join()
        with contextlib.suppress(OSError):
            self._win.close_handle(handle)

    def _abandon_start(self) -> None:
        """End the program of a start that failed before its coordinator ran, and release the handles left."""
        with self._handles_lock:
            output, input_handle = self._output, self._input
            pseudo_console, process, close_event = self._pseudo_console, self._process, self._close_event
            self._output = self._input = self._pseudo_console = self._process = self._close_event = None
        win = self._win
        # Each step runs whatever an earlier one raised, last registered first: the program ends, then the read end
        # goes before the pseudoconsole, whose close can wait for the clients and for its output to be read.
        with contextlib.ExitStack() as release:
            release.callback(win.close_handle, close_event)
            release.callback(win.close_handle, process)
            if pseudo_console is not None:
                release.callback(win.close_pseudo_console, pseudo_console)
            for handle in (input_handle, output):
                if handle is not None:
                    release.callback(win.close_handle, handle)
            release.callback(win.terminate, process)

    def _request_end(self) -> None:
        """Ask the coordinator to end the session, unless it ended already."""
        with self._handles_lock:
            if self._close_event is not None:
                self._win.set_event(self._close_event)

    def _close_pseudo_console(self) -> None:
        """Close the pseudoconsole on a thread of its own, once: the call can wait for the output to be read."""
        with self._handles_lock:
            pseudo_console, self._pseudo_console = self._pseudo_console, None
        if pseudo_console is None:
            return
        try:
            threading.Thread(
                target=self._win.close_pseudo_console,
                args=(pseudo_console,),
                name=f"{type(self).__name__} closer",
                daemon=True,
            ).start()
        except RuntimeError:
            # no thread to spare: close it here, as it has to be closed for the program and the output to end
            self._win.close_pseudo_console(pseudo_console)

    def _coordinate(self) -> None:
        """Wait for the program's end or a request to end it, store its status, and close the pseudoconsole.

        The output pipe ends only after the pseudoconsole is closed (measured on build 26300), also when the
        program exited by itself.

        .. code-block:: text

            program ended ------------------------------------> store status -> close pseudoconsole
            end requested -> close pseudoconsole -> wait _EXIT_GRACE -+-> ended --------> store status
                                                                      +-> TerminateProcess, wait -> store status
        """
        win = self._win
        process = typing.cast("int", self._process)
        try:
            if win.wait_any((process, typing.cast("int", self._close_event))) == 0:
                self.exit_status = win.exit_code(process)
            else:
                self._close_pseudo_console()
                if not win.wait(process, _EXIT_GRACE):
                    win.terminate(process)
                if win.wait(process, _TERMINATE_WAIT):
                    self.exit_status = win.exit_code(process)
                else:
                    _LOGGER.warning("The program on the pseudoconsole did not end after TerminateProcess")
        except OSError:
            _LOGGER.exception("Waiting for the program on the pseudoconsole failed")
            # the handle is closed below, and a program left running then could not be ended any more
            with contextlib.suppress(OSError):
                win.terminate(process)
        finally:
            self._status_known.set()
            self._close_pseudo_console()
            with self._handles_lock:
                close_event, self._close_event = self._close_event, None
            for handle in (process, close_event):
                with contextlib.suppress(OSError):
                    win.close_handle(handle)
