#!/usr/bin/env python3
#
# Urwid example: urwid with Python asyncio, on a socket server
#    Copyright (C) 2014 Eevee (Alex Munroe)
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
#     "urwid>=5.2",
# ]
# ///
"""Run an urwid application on the asyncio event loop, in the terminal or for clients of a TCP server.

The command line argument picks the demo:

- ``1`` runs the application in this terminal, with asyncio as the event loop.
- ``2`` listens on TCP port 12345 on every interface and serves one copy of the application to each client,
  until the process is interrupted.
  A client connects with ``socat TCP:127.0.0.1:12345 STDIN,rawer``.

Each copy shows a clock and three text fields, and :kbd:`ctrl c` ends it.
The script exits with status 2 and a usage message when the argument is missing or unknown.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import typing
import weakref
from datetime import datetime

import urwid
from urwid.display.raw import Screen

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    # Mirrors the private urwid.display._raw_display_base.Screen._DecodedInput alias, which isn't exported.
    _DecodedInput = list[
        str
        | tuple[str, int, int, int]
        | tuple[typing.Literal["cursor position"], int, int]
        | tuple[typing.Literal["color scheme"], typing.Literal["dark", "light"]]
    ]


# -----------------------------------------------------------------------------
# General-purpose setup code


def build_widgets(loop: asyncio.AbstractEventLoop) -> urwid.Filler[urwid.Pile]:
    """Build the demo widget tree, with a self-updating clock and three text inputs.

    :param loop: the asyncio event loop that updates the clock.
    :returns: the top-level widget for the demo.
    """
    input1 = urwid.Edit("What is your name? ")
    input2 = urwid.Edit("What is your quest? ")
    input3 = urwid.Edit("What is the capital of Assyria? ")
    inputs = [input1, input2, input3]

    def update_clock(widget_ref: weakref.ReferenceType[urwid.Text]) -> None:
        widget = widget_ref()
        if not widget:
            # widget is dead; the main loop must've been destroyed
            return

        widget.set_text(datetime.now().isoformat())  # noqa: DTZ005  # use naive time

        # Schedule us to update the clock again in one second
        loop.call_later(1, update_clock, widget_ref)

    clock = urwid.Text("")
    update_clock(weakref.ref(clock))

    return urwid.Filler(urwid.Pile([clock, *inputs]), urwid.TOP)


def unhandled(key: str | tuple[str, int, int, int]) -> None:
    """Exit the main loop when the user presses :kbd:`ctrl c`.

    :param key: the unhandled key or mouse event passed by :class:`urwid.MainLoop`.
    :raises urwid.ExitMainLoop: always, when ``key`` is :kbd:`ctrl c`.
    """
    if key == "ctrl c":
        raise urwid.ExitMainLoop


# -----------------------------------------------------------------------------
# Demo 1


def demo1(loop: asyncio.AbstractEventLoop) -> None:
    """Plain old urwid app.  Just happens to be run atop asyncio as the event loop.

    Note that the clock is updated using the asyncio loop directly, not via any
    of urwid's facilities.
    """
    main_widget = build_widgets(loop)

    urwid_loop = urwid.MainLoop(
        main_widget,
        event_loop=urwid.AsyncioEventLoop(loop=loop),
        unhandled_input=unhandled,
    )
    urwid_loop.run()


# -----------------------------------------------------------------------------
# Demo 2


class AsyncScreen(Screen):
    """An urwid screen that speaks to an asyncio stream, rather than polling file descriptors.

    This is fairly limited; it can't, for example, determine the size of the
    remote screen.  Fixing that depends on the nature of the stream.
    """

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        reader: asyncio.StreamReader,
        writer: asyncio.WriteTransport,
        *,
        encoding: str = "utf-8",
    ) -> None:
        """Speak the screen protocol over *reader* and *writer*, with the reads scheduled on *loop*."""
        self.loop = loop
        self.reader = reader
        self.writer = writer
        self.encoding = encoding
        # the read in progress while the screen is hooked into the event loop
        self._pending_task: asyncio.Task[bytes] | None = None

        # AsyncScreen overrides every method that would touch the underlying input/output files, so the defaults
        # (sys.stdin/sys.stdout) used by the base Screen are never actually read from or written to.
        super().__init__()

    def write(self, data: str) -> None:
        """Encode ``data`` and write it to the asyncio stream writer."""
        self.writer.write(data.encode(self.encoding))

    def flush(self) -> None:
        """Do nothing; the underlying asyncio writer has no separate flush step."""

    def hook_event_loop(
        self,
        event_loop: urwid.EventLoop,
        callback: Callable[[_DecodedInput, list[int]], typing.Any],
    ) -> None:
        """Pump input from the asyncio stream reader into the urwid event loop.

        :param event_loop: must be an :class:`urwid.AsyncioEventLoop`, since the reads are asyncio tasks.
        :param callback: called with the decoded keys and the raw input codes of each read.
        :raises TypeError: if ``event_loop`` is not an :class:`urwid.AsyncioEventLoop`.
        """
        if not isinstance(event_loop, urwid.AsyncioEventLoop):
            msg = "AsyncScreen requires an AsyncioEventLoop"
            raise TypeError(msg)

        # Wait on the reader's read coro, and when there's data to read, call
        # the callback and then wait again
        def pump_reader(fut: asyncio.Future[bytes] | None = None) -> None:
            if fut is None:
                # First call, do nothing
                pass
            elif fut.cancelled():
                # This is in response to an earlier .read() call, so don't
                # schedule another one!
                return
            elif fut.exception():
                pass
            else:
                try:
                    self.parse_input(event_loop, callback, list(fut.result()))
                except urwid.ExitMainLoop:
                    # This will immediately close the transport and thus the
                    # connection, which in turn calls connection_lost, which
                    # stops the screen and the loop
                    self.writer.abort()

            self._pending_task = self.loop.create_task(self.reader.read(1024))
            self._pending_task.add_done_callback(pump_reader)

        pump_reader()

    def unhook_event_loop(self, event_loop: urwid.EventLoop) -> None:
        """Cancel the pending read task started by :meth:`hook_event_loop`."""
        if self._pending_task:
            self._pending_task.cancel()
            self._pending_task = None


class UrwidProtocol(asyncio.Protocol):
    """An asyncio protocol that drives an urwid UI over the connection."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        """Serve the UI on the asyncio event loop *loop*."""
        self.loop = loop
        # StreamReader is super convenient here; it has a regular method on our
        # end (feed_data), and a coroutine on the other end that will
        # faux-block until there's data to be read.  We could also just call a
        # method directly on the screen, but this keeps the screen somewhat
        # separate from the protocol.
        self.reader = asyncio.StreamReader(loop=loop)
        # None until a client connects
        self.urwid_loop: urwid.MainLoop | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        """Start the urwid UI once a client connects.

        :param transport: the transport for the new connection; must support writing, since :class:`AsyncScreen`
            writes urwid's output straight back to it.
        :raises TypeError: if ``transport`` doesn't support writing.
        """
        if not isinstance(transport, asyncio.WriteTransport):
            msg = "UrwidProtocol requires a write-capable transport"
            raise TypeError(msg)

        print("Got a client!")
        screen = AsyncScreen(self.loop, self.reader, transport)

        main_widget = build_widgets(self.loop)
        self.urwid_loop = urwid.MainLoop(
            main_widget,
            event_loop=urwid.AsyncioEventLoop(loop=self.loop),
            screen=screen,
            unhandled_input=unhandled,
        )

        self.urwid_loop.start()

    def data_received(self, data: bytes) -> None:
        """Feed received bytes to the stream reader driving :class:`AsyncScreen`."""
        self.reader.feed_data(data)

    def connection_lost(self, exc: Exception | None) -> None:
        """Tear down the urwid UI once the client disconnects."""
        print("Lost a client...")
        self.reader.feed_eof()
        # the loop is missing when connection_made refused the transport
        if self.urwid_loop is not None:
            self.urwid_loop.stop()


def demo2(loop: asyncio.AbstractEventLoop) -> None:
    """Urwid app served over the network to multiple clients at once, using an asyncio Protocol."""
    coro = loop.create_server(lambda: UrwidProtocol(loop), port=12345)
    loop.run_until_complete(coro)
    print("OK, good to go!  Try this in another terminal (or two):")
    print()
    print("    socat TCP:127.0.0.1:12345 STDIN,rawer")
    print()
    loop.run_forever()


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line and return the raw parsed arguments."""
    parser = argparse.ArgumentParser(description="Run urwid on the asyncio event loop.")
    parser.add_argument(
        "demo",
        choices=("1", "2"),
        help="1 runs the application in this terminal, 2 serves it to the clients of a TCP server on port 12345",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Run the demo the command line names."""
    demo = parse_args(argv).demo
    logging.basicConfig()
    loop = asyncio.new_event_loop()
    try:
        if demo == "1":
            demo1(loop)
        else:
            demo2(loop)
    finally:
        loop.close()


if __name__ == "__main__":
    main()
