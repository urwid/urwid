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

"""The channel a :class:`~urwid.Terminal` talks to its peer through, and a base for channels driven by threads."""

from __future__ import annotations

import abc
import collections
import contextlib
import logging
import socket
import threading
import time
import typing

from urwid import _socketpair

__all__ = (
    "InputClosedError",
    "SessionClosedError",
    "TerminalTransport",
    "ThreadedTransport",
    "TransportClosedError",
)

_LOGGER = logging.getLogger(__package__)

#: the most bytes one read() of a ThreadedTransport returns
_READ_SIZE: typing.Final = 1 << 16
#: seconds to wait for a full bridge before checking whether the transport closed
_BRIDGE_SEND_TIMEOUT: typing.Final = 0.05


class _Size(typing.NamedTuple):
    """A terminal size waiting in the queue of a :class:`ThreadedTransport` for :meth:`~ThreadedTransport.send_size`."""

    width: int
    height: int


class TransportClosedError(Exception):
    """The transport was closed before it was started, so it cannot start."""


class InputClosedError(Exception):
    """The peer takes no more input; its output may still come."""


class SessionClosedError(Exception):
    """The peer is gone in both directions."""


class TerminalTransport(abc.ABC):
    """The channel between a :class:`~urwid.Terminal` and the program it shows: a pty, a socket, a serial line.

    The widget watches :meth:`fileno` on its event loop and calls :meth:`read` when it is readable.
    No method blocks: :meth:`read` and :meth:`write` return at once with what is available.

    One widget owns a transport, and starts it once, at the first render or key.
    While the widget owns it, only the widget calls :meth:`close`;
    other code ends the session with :meth:`Terminal.request_terminate <urwid.Terminal.request_terminate>`.
    """

    __slots__ = ("__weakref__",)

    #: How the program on the other side ended, in the form of :attr:`subprocess.Popen.returncode`.
    #: ``None`` while it runs, and for a transport whose protocol has no exit status.
    #: A transport that has one sets it before :meth:`read` first returns end of file.
    exit_status: int | None = None

    @abc.abstractmethod
    def start(self, width: int, height: int) -> None:
        """Connect to the peer or start the program, with a terminal of *width* by *height* characters.

        It is called once, when the widget first needs the session.

        :raises TransportClosedError: :meth:`close` was called before; the widget then shows nothing and no error.
        :raises Exception: any other error, after releasing everything this call acquired;
            the widget then tries again at its next render or key.
        """

    @abc.abstractmethod
    def fileno(self) -> int:
        """Return the descriptor that is readable when :meth:`read` has data or end of file.

        It is the same descriptor from the end of :meth:`start` until :meth:`close`.
        On Windows the event loop watches sockets only, so it is a socket there, as for :class:`ThreadedTransport`.
        """

    @abc.abstractmethod
    def read(self) -> bytes | None:
        """Return the output that arrived, without blocking.

        :returns: the output, ``b""`` at end of file and on every call after it, or ``None`` when nothing arrived.
        :raises Exception: the channel failed; the widget ends the session and raises it again.
        """

    @abc.abstractmethod
    def write(self, data: bytes) -> int:
        """Take as much of *data* as the channel accepts now, without blocking.

        :returns: the number of leading bytes of *data* taken, 0 when none fit now.
        :raises InputClosedError: the peer takes no more input, while its output may still come.
        :raises SessionClosedError: the peer is gone in both directions.
        """

    def write_report(self, data: bytes) -> int:
        """Take *data*, a report the terminal sends unasked, only when no earlier input waits to be sent.

        The default is :meth:`write`, right for a channel that takes what it can at once, such as a pty.

        :returns: as :meth:`write`.
        :raises InputClosedError: as :meth:`write`.
        :raises SessionClosedError: as :meth:`write`.
        """
        return self.write(data)

    def resize(self, width: int, height: int) -> None:  # noqa: B027  # a channel without a size does nothing
        """Tell the peer the terminal is now *width* by *height* characters. The default does nothing."""

    @abc.abstractmethod
    def close(self) -> None:
        """End the session and release everything, within the transport's own deadline.

        A second call does nothing.
        """


class ThreadedTransport(TerminalTransport):
    """A transport over a blocking channel, such as a websocket or a serial line library, run by two threads.

    A subclass implements the blocking calls :meth:`receive` and :meth:`send`, and :meth:`connect` and
    :meth:`disconnect` where the channel needs them:

    - A reader thread calls :meth:`receive` and passes the output to the widget through a socket pair,
      whose end the event loop watches.
    - A writer thread calls :meth:`send` with the input the widget gave :meth:`write`.
      The input waits in a queue of at most *max_queued* bytes, so a peer that stops reading
      does not block the widget: :meth:`write` then takes nothing.
    - The same thread calls :meth:`send_size` with the sizes the widget gave :meth:`resize`,
      in their place among the input the transport has taken.

    :param max_queued: the most bytes of input queued or being sent at once.
    :param close_timeout: how long :meth:`close` waits for the threads to end, in seconds.
        A thread still running then is left as a daemon thread, and a warning is logged.
    """

    __slots__ = (
        "_close_timeout",
        "_eof",
        "_error",
        "_in_flight",
        "_input_closed",
        "_lock",
        "_max_queued",
        "_queue",
        "_queued",
        "_read_end",
        "_sending_size",
        "_state",
        "_threads",
        "_write_end",
    )

    def __init__(self, *, max_queued: int = 1 << 16, close_timeout: float = 1.0) -> None:
        if max_queued <= 0:
            raise ValueError(f"max_queued must be positive, not {max_queued!r}")
        self._max_queued = max_queued
        self._close_timeout = close_timeout
        self._lock = threading.Condition()
        # the state, changed under _lock: "new", "starting", "started" or "closed"
        self._state = "new"
        # input chunks and sizes, in the order the widget gave them; _queued counts the bytes of the chunks only
        self._queue: collections.deque[bytes | _Size] = collections.deque()
        self._queued = 0
        # bytes of the chunk send() is called with, 0 while none is being sent
        self._in_flight = 0
        # send_size() is running
        self._sending_size = False
        # the closure send() reported, raised by the next write()
        self._input_closed: InputClosedError | SessionClosedError | None = None
        # the first error of receive() or send(), raised once by read() after the buffered output
        self._error: BaseException | None = None
        # read() returned end of file, and returns it from then on
        self._eof = False
        # the bridge: the widget reads _read_end, the reader thread writes _write_end
        self._read_end: socket.socket | None = None
        self._write_end: socket.socket | None = None
        self._threads: tuple[threading.Thread, ...] = ()

    def connect(self, width: int, height: int) -> None:
        """Open the channel, blocking, for a terminal of *width* by *height* characters. The default does nothing.

        It runs in :meth:`start`, on the thread that starts the widget's session.
        """

    @abc.abstractmethod
    def receive(self) -> bytes:
        """Wait for the next output of the peer, blocking, on the reader thread.

        :returns: the output, or ``b""`` when the peer closed the channel.
        :raises Exception: the channel failed; :meth:`read` raises it after the output that came before it.
        """

    @abc.abstractmethod
    def send(self, data: bytes) -> None:
        """Send all of *data* to the peer, blocking, on the writer thread.

        :raises InputClosedError: the peer takes no more input; :meth:`write` raises it from then on.
        :raises SessionClosedError: the peer is gone; the widget reads end of file.
            Output that :meth:`receive` returned and the reader has not passed on yet is dropped,
            since the session ends also when :meth:`receive` never returns.
        :raises Exception: the channel failed; :meth:`read` raises it after the output that came before it.
        """

    def send_size(self, width: int, height: int) -> None:
        """Tell the peer the terminal is now *width* by *height* characters, blocking, on the writer thread.

        The default does nothing.

        :raises InputClosedError: as :meth:`send`.
        :raises SessionClosedError: as :meth:`send`.
        :raises Exception: as :meth:`send`.
        """

    def disconnect(self) -> None:
        """Interrupt :meth:`receive` and :meth:`send` and close the channel, without waiting. The default does nothing.

        It is called by :meth:`close`, on the thread that closes the widget's session.
        A loop of the subclass's own inside :meth:`receive`, such as one that reconnects, has to stop here too:
        after :meth:`close` the reader calls :meth:`receive` no more, but a call already running ends only
        when it returns.
        :meth:`close` cannot cut short a :meth:`disconnect` that blocks.
        """

    def start(self, width: int, height: int) -> None:
        """Make the bridge, call :meth:`connect`, and start the reader and the writer thread.

        :raises TransportClosedError: :meth:`close` was called before, or while :meth:`connect` ran.
        :raises RuntimeError: the transport has started or another caller is starting it.
        :raises BaseException: a bridge setup or :meth:`connect` failure, after releasing the start claim.
        """
        with self._lock:
            if self._state == "closed":
                raise TransportClosedError("the transport was closed before it was started")
            if self._state != "new":
                raise RuntimeError("a transport is started once")
            self._state = "starting"
        try:
            read_end, write_end = _socketpair.socketpair()
            with contextlib.ExitStack() as undo:
                undo.callback(write_end.close)
                undo.callback(read_end.close)
                read_end.setblocking(False)
                write_end.settimeout(_BRIDGE_SEND_TIMEOUT)
                self.connect(width, height)
                undo.pop_all()
        except BaseException:
            with self._lock:
                if self._state == "starting":
                    self._state = "new"
            raise
        self._read_end, self._write_end = read_end, write_end
        self._threads = (
            threading.Thread(target=self._read_loop, name=f"{type(self).__name__} reader", daemon=True),
            threading.Thread(target=self._write_loop, name=f"{type(self).__name__} writer", daemon=True),
        )
        with self._lock:
            closed_meanwhile = self._state == "closed"
            if not closed_meanwhile:
                self._state = "started"
        if closed_meanwhile:
            # a close() that ran during connect() found nothing started; what connect() opened is released here
            try:
                self.disconnect()
            finally:
                read_end.close()
                write_end.close()
            raise TransportClosedError("the transport was closed while it started")
        for thread in self._threads:
            thread.start()

    def fileno(self) -> int:
        """Return the widget's end of the bridge."""
        return typing.cast("socket.socket", self._read_end).fileno()

    def read(self) -> bytes | None:
        """Return the output the reader thread passed on, without blocking.

        :returns: as :meth:`TerminalTransport.read`.
        :raises Exception: the first error of :meth:`receive` or :meth:`send`, once, after the output before it.
        """
        if self._eof:
            return b""
        try:
            data = typing.cast("socket.socket", self._read_end).recv(_READ_SIZE)
        except BlockingIOError:
            return None
        except OSError:
            # the bridge was shut down by close()
            data = b""
        if data:
            return data
        with self._lock:
            # raised once and dropped, so its traceback does not keep the worker's frames alive; _fail() stores
            # nothing after this, since end of file was read
            self._eof = True
            error, self._error = self._error, None
        if error is not None:
            raise error
        return b""

    def write(self, data: bytes) -> int:
        """Queue as much of *data* for the writer thread as fits in *max_queued* bytes.

        :returns: as :meth:`TerminalTransport.write`; 0 also after :meth:`close`.
        :raises InputClosedError: :meth:`send` reported that the peer takes no more input.
        :raises SessionClosedError: :meth:`send` reported that the peer is gone.
        """
        return self._enqueue(data, report=False)

    def write_report(self, data: bytes) -> int:
        """Queue *data* only while nothing is queued and neither :meth:`send` nor :meth:`send_size` is running.

        A report that waited behind input the peer does not read would describe a state that is over when it arrives.

        :returns: as :meth:`TerminalTransport.write`.
        :raises InputClosedError: as :meth:`write`.
        :raises SessionClosedError: as :meth:`write`.
        """
        return self._enqueue(data, report=True)

    def _enqueue(self, data: bytes, *, report: bool) -> int:
        """Queue the leading bytes of *data* that fit, and return how many; see :meth:`write`."""
        with self._lock:
            if self._input_closed is not None:
                # raised again on every call: without a reset its traceback would grow by each raise
                raise self._input_closed.with_traceback(None)
            if self._state != "started" or (report and (self._queue or self._in_flight or self._sending_size)):
                return 0
            taken = min(len(data), self._max_queued - self._queued - self._in_flight)
            if taken <= 0:
                return 0
            self._queue.append(data[:taken])
            self._queued += taken
            self._lock.notify()
        return taken

    def resize(self, width: int, height: int) -> None:
        """Queue the size for :meth:`send_size` on the writer thread, without blocking.

        A size still waiting is replaced, not followed, when no input was queued after it.
        Before the start the size goes to :meth:`connect` instead, and after :meth:`close` or a closure that
        :meth:`send` reported it is dropped.
        """
        with self._lock:
            if self._state != "started" or self._input_closed is not None:
                return
            if self._queue and isinstance(self._queue[-1], _Size):
                self._queue[-1] = _Size(width, height)
            else:
                self._queue.append(_Size(width, height))
            self._lock.notify()

    def close(self) -> None:
        """Refuse further input, wake both threads, call :meth:`disconnect`, and wait for the threads.

        The wait ends after *close_timeout* seconds; the bridge is closed whatever happened before.
        """
        with self._lock:
            if self._state == "closed":
                return
            started = self._state == "started"
            self._state = "closed"
            self._queue.clear()
            self._queued = 0
            self._lock.notify_all()
        if not started:
            return
        deadline = time.monotonic() + self._close_timeout
        bridge = (typing.cast("socket.socket", self._read_end), typing.cast("socket.socket", self._write_end))
        # Stop passing output now, even if the widget never drains the bridge.
        for end in bridge:
            with contextlib.suppress(OSError):
                end.shutdown(socket.SHUT_RDWR)
        try:
            self.disconnect()
        finally:
            for thread in self._threads:
                if thread.ident is None:
                    # never started: start() failed at thread.start()
                    continue
                thread.join(max(0.0, deadline - time.monotonic()))
                if thread.is_alive():
                    _LOGGER.warning(
                        "%s did not end within %s seconds and is left running", thread.name, self._close_timeout
                    )
            for end in bridge:
                end.close()

    def _closing(self) -> bool:
        """Return whether :meth:`close` was called."""
        with self._lock:
            return self._state == "closed"

    def _fail(self, error: BaseException) -> None:
        """Keep the first worker *error* for :meth:`read`, unless :meth:`close` caused it, and wake the widget."""
        with self._lock:
            if self._state == "closed" or self._eof:
                return
            if self._error is None:
                self._error = error
        self._end_output()

    def _end_output(self) -> None:
        """Shut down the reader's end of the bridge, so the widget reads end of file after the output before it."""
        with contextlib.suppress(OSError):
            typing.cast("socket.socket", self._write_end).shutdown(socket.SHUT_WR)

    def _read_loop(self) -> None:
        """Pass what :meth:`receive` returns to the bridge until the peer closes or :meth:`close` is called."""
        write_end = typing.cast("socket.socket", self._write_end)
        while not self._closing():
            try:
                data = self.receive()
            except BaseException as exc:  # noqa: BLE001  # given to the widget by read()
                self._fail(exc)
                return
            # what a receive() interrupted by close() returned belongs to a session that is over
            if self._closing():
                return
            if not data:
                self._end_output()
                return
            remaining = memoryview(data)
            while remaining and not self._closing():
                try:
                    sent = write_end.send(remaining)
                except TimeoutError:
                    # On macOS, shutdown need not wake a blocked bridge write.
                    continue
                except OSError:
                    # the bridge was shut down by close()
                    return
                if not sent:
                    return
                remaining = remaining[sent:]

    def _write_loop(self) -> None:
        """Call :meth:`send` or :meth:`send_size` with each queued entry in turn, until :meth:`close` is called."""
        while True:
            with self._lock:
                while not self._queue and self._state != "closed":
                    self._lock.wait()
                if self._state == "closed":
                    return
                entry = self._queue.popleft()
                if isinstance(entry, _Size):
                    self._sending_size = True
                else:
                    self._queued -= len(entry)
                    self._in_flight = len(entry)
            try:
                if isinstance(entry, _Size):
                    self.send_size(entry.width, entry.height)
                else:
                    self.send(entry)
            except (InputClosedError, SessionClosedError) as exc:
                with self._lock:
                    self._input_closed = exc
                    self._in_flight = 0
                    self._sending_size = False
                    self._queue.clear()
                    self._queued = 0
                if isinstance(exc, SessionClosedError):
                    self._end_output()
                return
            except BaseException as exc:  # noqa: BLE001  # given to the widget by read()
                with self._lock:
                    self._in_flight = 0
                    self._sending_size = False
                self._fail(exc)
                return
            with self._lock:
                self._in_flight = 0
                self._sending_size = False
