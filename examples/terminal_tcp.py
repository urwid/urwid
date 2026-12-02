#!/usr/bin/env python3
#
# Urwid example: a Terminal widget connected to a TCP server instead of a pseudo-terminal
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
# requires-python = ">=3.11"
# dependencies = [
#     "urwid>=5.3.0",
# ]
# ///
"""Show a Terminal widget whose peer is a TCP connection rather than a program on a pseudo-terminal.

The script starts a small echo server on ``127.0.0.1``, on a port the system picks,
and connects a :class:`urwid.Terminal` to it through a :class:`urwid.ThreadedTransport`.
The server sends a greeting and echoes what is typed, so the terminal shows the keys the widget sends.
:kbd:`Ctrl+D` in the terminal asks the server to close the connection, which ends the application.
The server is never told the terminal size, as with an SSH session that requests no pseudo-terminal,
so a resize changes only how the widget lays out what it receives.

The server accepts one connection, from this process, and listens only while the application runs.
The script writes no files and exits with status 0.
"""

from __future__ import annotations

import contextlib
import socket
import sys
import threading
import typing

import urwid
import urwid.vterm

TITLE: typing.Final = "Terminal over TCP"
# the echo server listens here; only this host can reach it
ADDRESS: typing.Final = "127.0.0.1"
# how long connect() may block the event loop, and how long the exit waits for the server thread
CONNECT_TIMEOUT: typing.Final = 5.0
# the most bytes taken from the socket at once
CHUNK: typing.Final = 4096
# the key that ends the session: Ctrl+D, the end-of-transmission character
END_OF_TRANSMISSION: typing.Final = b"\x04"
# Enter sends a carriage return; the server answers with a new line
ENTER: typing.Final = b"\r"
# Backspace sends DEL; the server answers by erasing the character before the cursor
BACKSPACE: typing.Final = b"\x7f"
GREETING: typing.Final = (
    b"\x1b[1mConnected to the echo server.\x1b[0m\r\n"
    b"What you type is sent over TCP and echoed back.\r\n"
    b"Ctrl+D closes the connection.\r\n\r\n"
)


def echo(connection: socket.socket) -> None:
    """Greet the peer on *connection* and echo what it sends, until it sends :kbd:`Ctrl+D` or closes."""
    with connection:
        connection.sendall(GREETING)
        while data := connection.recv(CHUNK):
            data, end, _ = data.partition(END_OF_TRANSMISSION)
            connection.sendall(data.replace(ENTER, b"\r\n").replace(BACKSPACE, b"\b \b"))
            if end:
                return


def serve_once(listener: socket.socket) -> None:
    """Accept one connection on *listener* and echo on it.

    A listener shut down by the application ends the wait.
    """
    with listener:
        try:
            connection, _ = listener.accept()
        except OSError:
            # the application ended before it connected, and closed the listener
            return
    with contextlib.suppress(OSError):
        echo(connection)


class TcpTransport(urwid.ThreadedTransport):
    """Connect a terminal to a TCP server."""

    __slots__ = ("address", "sock")

    def __init__(self, address: tuple[str, int]) -> None:
        """Connect to *address*, a host and a port, when the terminal starts."""
        super().__init__()
        self.address = address
        self.sock: socket.socket | None = None

    def connect(self, width: int, height: int) -> None:
        """Open the connection.

        TCP has no terminal size, so *width* and *height* are not sent.
        """
        self.sock = socket.create_connection(self.address, timeout=CONNECT_TIMEOUT)
        # the reader and the writer thread block until data comes or disconnect() shuts the socket down
        self.sock.settimeout(None)

    def receive(self) -> bytes:
        """Return the next output of the server, or ``b""`` when it closed the connection.

        :raises RuntimeError: called before :meth:`connect`, which :meth:`start` never does.
        """
        if self.sock is None:
            raise RuntimeError("receive() before connect()")
        try:
            return self.sock.recv(CHUNK)
        except ConnectionResetError:
            # the server went away without closing the connection: the session has ended all the same
            return b""

    def send(self, data: bytes) -> None:
        """Send all of *data* to the server.

        :raises SessionClosedError: the server closed the connection.
        :raises RuntimeError: called before :meth:`connect`, which :meth:`start` never does.
        """
        if self.sock is None:
            raise RuntimeError("send() before connect()")
        try:
            self.sock.sendall(data)
        except (BrokenPipeError, ConnectionResetError) as exc:
            raise urwid.vterm.SessionClosedError from exc

    def disconnect(self) -> None:
        """Shut the socket down, which wakes both threads, and close it."""
        if self.sock is None:
            return
        with contextlib.suppress(OSError):
            self.sock.shutdown(socket.SHUT_RDWR)
        self.sock.close()


def build_loop(address: tuple[str, int]) -> tuple[urwid.MainLoop, urwid.Terminal]:
    """Return the main loop and the terminal connected to *address*."""
    term = urwid.Terminal(transport=TcpTransport(address), term="xterm-256color")
    status = urwid.Text(f"Connected to {address[0]}:{address[1]}")
    frame = urwid.LineBox(
        urwid.Pile(
            [
                term,
                (urwid.PACK, status),
            ]
        ),
        title=TITLE,
    )

    def end(*_args: typing.Any) -> typing.NoReturn:
        """End the application."""
        raise urwid.ExitMainLoop

    urwid.connect_signal(term, "closed", end)
    return urwid.MainLoop(frame), term


def main() -> int:
    """Run the echo server and the application, and return the process exit status."""
    listener = socket.create_server((ADDRESS, 0))
    server = threading.Thread(target=serve_once, args=(listener,), name="echo server", daemon=True)
    server.start()
    loop, term = build_loop(listener.getsockname()[:2])
    try:
        loop.run()
    finally:
        term.terminate()
        # wakes accept() when the terminal never connected; closing alone does not on Linux
        with contextlib.suppress(OSError):
            listener.shutdown(socket.SHUT_RDWR)
        server.join(CONNECT_TIMEOUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
