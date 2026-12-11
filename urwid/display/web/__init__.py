"""Urwid web application display module: an application run as a CGI script draws into a browser page."""

from __future__ import annotations

from urwid.display._browser import MAX_COLS, MAX_ROWS, BrowserScreen, code_span, is_key_name

from ._screen import (
    ALARM_DELAY,
    BUF_SZ,
    CURRENT_DIR,
    MAX_INITIAL_READ,
    MAX_LINE_LENGTH,
    MAX_READ,
    POLL_CONNECT,
    TEMP_DIR,
    ErrorLog,
    Screen,
    daemonize,
    handle_short_request,
    is_web_request,
    set_preferences,
)

__all__ = (
    "ALARM_DELAY",
    "BUF_SZ",
    "CURRENT_DIR",
    "MAX_COLS",
    "MAX_INITIAL_READ",
    "MAX_LINE_LENGTH",
    "MAX_READ",
    "MAX_ROWS",
    "POLL_CONNECT",
    "TEMP_DIR",
    "BrowserScreen",
    "ErrorLog",
    "Screen",
    "code_span",
    "daemonize",
    "handle_short_request",
    "is_key_name",
    "is_web_request",
    "set_preferences",
)
