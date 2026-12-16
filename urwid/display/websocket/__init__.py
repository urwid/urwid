"""Display that draws into a browser page over a WebSocket, whatever server library carries the connection.

The screen knows nothing about HTTP or WebSocket libraries.
An adapter written for the server library connects it to one WebSocket connection:

- It serves the page from :func:`html_page` and the files in :data:`STATIC_FILES`.
- It creates one :class:`Screen` and one :class:`~urwid.MainLoop` per connection,
  on the event loop the server library runs on, and calls :meth:`~urwid.MainLoop.start`.
  It wraps that event loop in a :class:`~urwid.GuardedEventLoop` per connection,
  so an exception in one session closes that session instead of stopping the event loop.
- It passes every message from the browser to :meth:`Screen.feed`,
  and closes the connection when that raises :exc:`InvalidMessageError`.
- It calls :meth:`~urwid.MainLoop.stop` when the connection closes.
- It counts the messages its library has not written yet.
  At a high mark it calls :meth:`Screen.pause_writing`, and at a low mark :meth:`Screen.resume_writing`.
  A slow page then gets fewer frames instead of a growing queue of them.

The screen sends through a :class:`Transport`, which the adapter implements over its connection.
Several sessions run on one event loop, each with its own screen and main loop.

The ``examples/websocket_tornado.py`` script is such an adapter for Tornado.
"""

from __future__ import annotations

from ._screen import (
    MAX_COLS,
    MAX_MESSAGE_LENGTH,
    MAX_PENDING_INPUT,
    MAX_ROWS,
    STATIC_FILES,
    InvalidMessageError,
    Screen,
    StaticFile,
    Transport,
    html_page,
)

__all__ = (
    "MAX_COLS",
    "MAX_MESSAGE_LENGTH",
    "MAX_PENDING_INPUT",
    "MAX_ROWS",
    "STATIC_FILES",
    "InvalidMessageError",
    "Screen",
    "StaticFile",
    "Transport",
    "html_page",
)
