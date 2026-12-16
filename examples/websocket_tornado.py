#!/usr/bin/env -S uv run --script
#
# Urwid example: an urwid application served to web browsers over a WebSocket
#    Copyright (C) 2026 Urwid developers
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
#     "tornado>=6.5.8",
#     "urwid>=5.3",
# ]
# ///
"""Serve an urwid application to web browsers over a WebSocket, with Tornado.

Every browser page that connects gets its own session: one :class:`urwid.display.websocket.Screen`
and one :class:`urwid.MainLoop`, all on the one Tornado event loop.
The session ends when the page closes, when the user selects :guilabel:`Exit`,
or when no input arrived for the idle timeout.

With ``--terminal`` there is one application instead, shown on this terminal and on every browser page at once
through a :class:`urwid.display.multi.Screen`.
Each page attaches its screen when it connects, and is detached when its connection closes.
:guilabel:`Exit` then ends the application and the server, and so does an exception in the application.
It needs:

- ``--token-file``, since a new token could not be shown while the application has the terminal;
- the terminal on standard input and standard output, since the application reads its keys there and draws there;
- standard error redirected away from the terminal, since the log would draw over the screen;
- an urwid with :mod:`urwid.display.multi`.

Started through its shebang or ``uv run --script``, the script gets the urwid release its metadata asks for.
To use another urwid, such as a source checkout, run the script in one of these ways:

- with ``python`` from an environment that has that urwid;
- with ``uv run --active --script`` while such an environment is activated;
- with ``PYTHONPATH=<urwid checkout>``.

.. warning::
    This is an example of how to connect the screen to a server library, not a production server.
    Its TLS support only loads the certificate and key it is given, and it was not tested against real clients.
    Whoever builds a production service on it is responsible for its TLS:
    the certificates and their renewal, the protocol versions and ciphers,
    and usually a reverse proxy or load balancer that terminates TLS.
    The same holds for authentication beyond the single shared token shown here.

The example is as strict as Tornado allows:

- It listens on ``127.0.0.1`` unless told otherwise,
  and refuses another address unless it has TLS.
- It answers only requests whose ``Host`` header names an allowed origin,
  and accepts a WebSocket only from a page whose ``Origin`` is an allowed origin.
  The default origins are the address it listens on, and ``localhost`` for a loopback address.
- Every request needs HTTP Basic authentication with the user name from ``--user``
  and the token from ``--token-file`` as the password,
  also on the loopback address, where every user of the host can connect.
  When the file does not exist, the example creates it, readable by its owner only, with a new random token.
  Without ``--token-file``, it creates the token in a private temporary directory that is removed on exit.
  An existing token file is refused unless it is a regular file of this user that no other user can read or write.
  The user name and the token are compared in constant time.
  The token never appears in a URL or a log line.
- After repeated failed logins from one client, or from all clients together, logins are refused for a while
  without checking the token.
- The page has no inline script or style,
  and every response forbids inline script, framing, content sniffing and the ``Referer`` header.
- A WebSocket message is limited in size, the number of sessions is limited,
  and a session whose page stops reading its screen updates is closed.
- An exception in one session's application closes that session; the server and the other sessions go on.
  With ``--terminal`` there is one application, and an exception in it stops the server.

Behind a reverse proxy that terminates TLS and authenticates users, listen on ``127.0.0.1``,
pass the public origin with ``--allowed-origin https://tui.example.org``,
and have the proxy forward the ``Host`` header unchanged and pass the WebSocket upgrade through.

To make a token file by hand::

    (umask 077; python3 -c "import secrets; print(secrets.token_urlsafe(32))" > token)

The script reads only the files named by its options, writes nothing but a new token file,
prints the addresses to open and the login to standard output, and logs to standard error.
It prints the password only for the token in its temporary directory, not for a token file.
It exits with status 0 after Ctrl+C (``SIGINT``), ``SIGTERM`` or ``SIGHUP``, or with ``--terminal`` after
:guilabel:`Exit`; with status 1 when it cannot listen on the address, or with ``--terminal`` after an exception in
the application; and with status 2 when an option is invalid.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import collections
import contextlib
import dataclasses
import hmac
import importlib.util
import ipaddress
import logging
import math
import os
import pathlib
import re
import secrets
import signal
import ssl
import stat
import sys
import tempfile
import time
import types
import typing
import urllib.parse
from contextlib import suppress

import tornado.httputil
import tornado.ioloop
import tornado.web
import tornado.websocket

import urwid
import urwid.display.websocket as urwid_websocket
from urwid.display.themes import monokai_dark, monokai_light

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Sequence

LOG: typing.Final = logging.getLogger("websocket_tornado")

TITLE: typing.Final = "Urwid WebSocket demo"
# the WebSocket URL, relative to the page
WEBSOCKET_PATH: typing.Final = "ws"
# UTF-8 takes at most 4 bytes per character
MAX_MESSAGE_BYTES: typing.Final = urwid_websocket.MAX_MESSAGE_LENGTH * 4
# messages not yet written at which the screen pauses its frames
PAUSE_UNWRITTEN_UPDATES: typing.Final = 8
# messages not yet written at which the screen sends its frames again
RESUME_UNWRITTEN_UPDATES: typing.Final = 2
# messages not yet written at which the session is closed
MAX_UNWRITTEN_UPDATES: typing.Final = 32
# seconds the screen may stay paused before the session is closed
MAX_PAUSED_SECONDS: typing.Final = 30.0
# random bytes in a token the example creates
NEW_TOKEN_BYTES: typing.Final = 32
# a token file larger than this is refused rather than read
MAX_TOKEN_FILE_BYTES: typing.Final = 4096
# a token shorter than this is refused, since it is the only secret
MIN_TOKEN_BYTES: typing.Final = 16
PING_INTERVAL: typing.Final = 30.0
# failed logins, in seconds, that count towards the limits below
FAILURE_WINDOW: typing.Final = 60.0
# failed logins from one client network within the window before its logins are refused
MAX_FAILURES_PER_CLIENT: typing.Final = 5
# failed logins from all clients within the window before every login is refused; it bounds guessing from many addresses
MAX_FAILURES_TOTAL: typing.Final = 100
# Tornado caps the timeout at the interval
PING_TIMEOUT: typing.Final = 20.0

# The palette entries: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE_ENTRIES: typing.Final = (
    ("body", "light gray", "black", None, "@text", "@background"),
    ("header", "black", "dark green", "standout", "@background", "@green"),
    ("button", "light gray", "black", None, "@panel_text", "@panel"),
    ("button focus", "black", "dark cyan", "standout", "@background", "@cyan"),
)
# The Monokai theme in the browser's color scheme, which the page reports when it connects and when it changes.
PALETTES: typing.Final = types.MappingProxyType(
    {
        "dark": monokai_dark.THEME.palette(PALETTE_ENTRIES),
        "light": monokai_light.THEME.palette(PALETTE_ENTRIES),
    }
)
# The steps of the progress the Progress button advances, and a full bar, in percent.
PROGRESS_STEP: typing.Final = 25
PROGRESS_FULL: typing.Final = 100


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True)
class Config:
    """Validated server settings."""

    host: str
    port: int
    # Origin header values accepted on the WebSocket handshake
    allowed_origins: frozenset[str]
    # Host header values accepted on any request
    allowed_hosts: frozenset[str]
    user: bytes
    token: bytes = dataclasses.field(repr=False)
    # --token-file, or None for the token in the example's temporary directory, which is printed
    token_file: pathlib.Path | None
    tls: ssl.SSLContext | None = dataclasses.field(repr=False)
    max_sessions: int
    idle_timeout: float
    # the largest screen a page may report, in columns and rows
    max_cols: int
    max_rows: int
    # one application, shown on this terminal and on every page
    terminal: bool


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line and return the raw parsed arguments."""
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default: %(default)s)")
    parser.add_argument("--port", type=int, default=8080, help="port to listen on (default: %(default)s)")
    parser.add_argument(
        "--allowed-origin",
        action="append",
        metavar="ORIGIN",
        help="origin such as https://tui.example.org the page is served from; repeat for several; "
        "replaces the default of the listening address",
    )
    parser.add_argument(
        "--certfile",
        type=pathlib.Path,
        help="TLS certificate chain in PEM format; production TLS is the deployer's responsibility",
    )
    parser.add_argument("--keyfile", type=pathlib.Path, help="TLS private key in PEM format")
    parser.add_argument("--user", default="urwid", help="user name users log in with (default: %(default)s)")
    parser.add_argument(
        "--token-file",
        type=pathlib.Path,
        help=f"file holding the token users enter as the password, at least {MIN_TOKEN_BYTES} bytes; "
        "created with a new random token when it does not exist; "
        "without it, a new token is created in a temporary directory removed on exit",
    )
    parser.add_argument("--max-sessions", type=int, default=8, help="sessions at a time (default: %(default)s)")
    parser.add_argument(
        "--max-cols",
        type=int,
        default=urwid_websocket.MAX_COLS,
        help="widest screen a page may use, in columns (default: %(default)s)",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=urwid_websocket.MAX_ROWS,
        help="tallest screen a page may use, in rows (default: %(default)s)",
    )
    parser.add_argument(
        "--idle-timeout",
        type=float,
        default=900.0,
        help="seconds without input before a session is closed (default: %(default)s)",
    )
    parser.add_argument(
        "--terminal",
        action="store_true",
        help="show one application on this terminal and on every browser page at once; "
        "needs --token-file, the terminal on standard input and output, "
        "standard error redirected away from the terminal, and an urwid with urwid.display.multi",
    )
    parser.add_argument("--debug", action="store_true", help="log debug messages")
    return parser.parse_args(argv)


def load_token(path: pathlib.Path) -> bytes:
    """Return the token in *path*.

    When the file does not exist, it is created, readable by its owner only, with a new random token.
    Creating it never writes through an existing file or symbolic link, and its path is logged, never the token.

    An existing file is read only when it is a regular file reached without a symbolic link,
    no larger than ``MAX_TOKEN_FILE_BYTES``, owned by this user, and neither readable nor writable by others.
    So a file another user planted at the path, a FIFO or a device is refused instead of trusted or waited on.

    :raises ValueError: the file is not such a file, or holds a token shorter than ``MIN_TOKEN_BYTES``.
    :raises OSError: the file cannot be created or opened, or the path is a symbolic link.
    """
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(descriptor, "w", encoding="ascii") as new_file:
            new_file.write(secrets.token_urlsafe(NEW_TOKEN_BYTES) + "\n")
        LOG.debug("Created %s with a new token", path)

    # Windows has neither flag; there the type and size checks below still apply
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as token_file:
        status = os.fstat(token_file.fileno())
        if not stat.S_ISREG(status.st_mode) or status.st_size > MAX_TOKEN_FILE_BYTES:
            raise ValueError(f"{path} is not a regular file of at most {MAX_TOKEN_FILE_BYTES} bytes")
        # Windows file owners and modes do not describe who can read the file
        if os.name == "posix":
            if status.st_uid != os.geteuid():
                raise ValueError(f"{path} belongs to another user")
            if status.st_mode & 0o077:
                raise ValueError(f"other users can read or write {path}; make it private with: chmod 600 {path}")
        token = token_file.read(MAX_TOKEN_FILE_BYTES).rstrip(b"\r\n")
    if len(token) < MIN_TOKEN_BYTES:
        raise ValueError(f"the token must be at least {MIN_TOKEN_BYTES} bytes long")
    return token


def build_config(args: argparse.Namespace, token_file: pathlib.Path) -> Config:
    """Check the parsed arguments and turn them into a :class:`Config`.

    :param args: the result of :func:`parse_args`.
    :param token_file: ``--token-file``, or the file to create a new token in when it was not given.

    :raises ValueError: an argument is invalid, or the combination of arguments is unsafe.
    :raises OSError: the token file cannot be read or created, or the certificate or key cannot be read.
    :raises ssl.SSLError: the certificate or key is invalid.
    """
    if not 0 < args.port < 65536:
        raise ValueError(f"--port must be between 1 and 65535: {args.port}")
    if args.max_sessions < 1:
        raise ValueError("--max-sessions must be at least 1")
    if args.max_cols < 1 or args.max_rows < 1:
        raise ValueError("--max-cols and --max-rows must be at least 1")
    if not args.idle_timeout > 0:
        raise ValueError("--idle-timeout must be positive")
    if (args.certfile is None) != (args.keyfile is None):
        raise ValueError("--certfile and --keyfile go together")
    # HTTP Basic authentication ends the user name at the first colon
    if not args.user or ":" in args.user or not args.user.isprintable():
        raise ValueError(f"--user must be printable, non-empty and without a colon: {args.user!r}")
    if args.terminal and args.token_file is None:
        raise ValueError("--terminal needs --token-file: a new token could not be shown while the terminal is in use")
    if args.terminal and importlib.util.find_spec("urwid.display.multi") is None:
        raise ValueError(
            f"--terminal needs urwid.display.multi, which urwid {urwid.__version__} in "
            f"{os.path.dirname(urwid.__file__)} does not have. "
            "To use an urwid that has it, run the example with python from its environment, "
            "with uv run --active --script once that environment is activated, or with PYTHONPATH=<urwid checkout>"
        )
    if args.terminal and not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("--terminal needs the terminal on standard input and standard output, to read keys and draw")
    if args.terminal and sys.stderr.isatty():
        raise ValueError("--terminal needs standard error redirected away from the terminal, such as 2>server.log")

    tls = None
    if args.certfile is not None:
        tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(args.certfile, args.keyfile)

    try:
        address = ipaddress.ip_address(args.host)
    except ValueError:
        loopback = args.host == "localhost"
        unspecified = False
    else:
        loopback = address.is_loopback
        unspecified = address.is_unspecified
    if not loopback and tls is None:
        raise ValueError("listening on a non-loopback address needs --certfile and --keyfile")

    scheme = "https" if tls is not None else "http"
    if args.allowed_origin:
        given = args.allowed_origin
    elif unspecified:
        raise ValueError(f"listening on all addresses ({args.host}) needs --allowed-origin")
    else:
        host = f"[{args.host}]" if ":" in args.host else args.host
        given = [f"{scheme}://{host}:{args.port}", *([f"{scheme}://localhost:{args.port}"] if loopback else [])]
    origins = set()
    hosts = set()
    for origin in given:
        parts = urllib.parse.urlsplit(origin)
        if parts.scheme not in {"http", "https"} or not parts.hostname or origin != f"{parts.scheme}://{parts.netloc}":
            raise ValueError(f"an origin is a scheme and a host with an optional port, nothing else: {origin!r}")
        # browsers send the host in lowercase and leave out the default port of the scheme
        host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
        if parts.port is not None and parts.port != {"http": 80, "https": 443}[parts.scheme]:
            host = f"{host}:{parts.port}"
        origins.add(f"{parts.scheme}://{host}")
        hosts.add(host)

    # read or created last, so a run refused for another argument changes nothing
    token = load_token(token_file)
    return Config(
        host=args.host,
        port=args.port,
        allowed_origins=frozenset(origins),
        allowed_hosts=frozenset(hosts),
        user=args.user.encode("utf-8"),
        token=token,
        token_file=args.token_file,
        tls=tls,
        max_sessions=args.max_sessions,
        idle_timeout=args.idle_timeout,
        max_cols=args.max_cols,
        max_rows=args.max_rows,
        terminal=args.terminal,
    )


def content_security_policy(config: Config) -> str:
    """Return the policy that allows only the page's own files and its WebSocket."""
    sockets = " ".join(sorted(re.sub("^http", "ws", origin) for origin in config.allowed_origins))
    return (
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        f"connect-src 'self' {sockets}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )


def set_security_headers(handler: tornado.web.RequestHandler, config: Config) -> None:
    """Set the headers every response carries."""
    handler.clear_header("Server")
    handler.set_header("Content-Security-Policy", content_security_policy(config))
    handler.set_header("X-Content-Type-Options", "nosniff")
    handler.set_header("Referrer-Policy", "no-referrer")
    handler.set_header("X-Frame-Options", "DENY")
    handler.set_header("Cross-Origin-Opener-Policy", "same-origin")
    handler.set_header("Cross-Origin-Resource-Policy", "same-origin")
    handler.set_header("Cache-Control", "no-store")
    if config.tls is not None:
        handler.set_header("Strict-Transport-Security", "max-age=31536000")


def client_network(address: str) -> str:
    """Return the network a login limit applies to: the IPv4 address, or the /64 prefix of an IPv6 address.

    One host commonly holds a whole IPv6 /64, so a limit per IPv6 address could be avoided by changing address.
    """
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.IPv6Network((ip, 64), strict=False))
    return str(ip)


class LoginLimiter:
    """Refuse logins for a while after too many recent failures from one client network, or from all clients.

    A refused login is not checked against the token and does not count as a failure.
    So no more than ``MAX_FAILURES_TOTAL`` failures are ever kept.
    Behind a reverse proxy every request comes from the proxy, so the limit per client applies to all clients.
    """

    __slots__ = ("__weakref__", "_failures")

    def __init__(self) -> None:
        """Start with no failures."""
        # the time and the client network of each failed login within the window, oldest first
        self._failures: collections.deque[tuple[float, str]] = collections.deque()

    def retry_after(self, address: str) -> float:
        """Return the seconds until a login from *address* is checked again, or 0 when it is checked now."""
        now = time.monotonic()
        while self._failures and self._failures[0][0] <= now - FAILURE_WINDOW:
            self._failures.popleft()
        if len(self._failures) >= MAX_FAILURES_TOTAL:
            return self._failures[0][0] + FAILURE_WINDOW - now
        network = client_network(address)
        times = [failed_at for failed_at, failed_network in self._failures if failed_network == network]
        if len(times) >= MAX_FAILURES_PER_CLIENT:
            return times[len(times) - MAX_FAILURES_PER_CLIENT] + FAILURE_WINDOW - now
        return 0.0

    def record_failure(self, address: str) -> None:
        """Count a failed login from *address*."""
        self._failures.append((time.monotonic(), client_network(address)))


def reject_request(handler: tornado.web.RequestHandler, config: Config, limiter: LoginLimiter) -> bool:
    """Answer a request with an unknown ``Host`` or without the token, and return whether it was answered."""
    request = handler.request
    if request.host not in config.allowed_hosts:
        LOG.error("Refused a request for an unknown host from %s", request.remote_ip)
        handler.send_error(400)
        return True
    # requests without a known address share one limit
    address = request.remote_ip or ""
    if (wait := limiter.retry_after(address)) > 0:
        LOG.debug("Refused a login from %s during its login limit", request.remote_ip)
        handler.set_status(429)
        handler.set_header("Retry-After", str(math.ceil(wait)))
        handler.finish()
        return True

    authorization = request.headers.get("Authorization")
    scheme, _, encoded = (authorization or "").partition(" ")
    user = password = b""
    if scheme.lower() == "basic":
        # binascii.Error, and ValueError for a header that is not ASCII
        with suppress(ValueError):
            user, _, password = base64.b64decode(encoded, validate=True).partition(b":")
    # both compared, so the time taken does not tell which one was wrong
    user_matches = hmac.compare_digest(user, config.user)
    if hmac.compare_digest(password, config.token) and user_matches:
        return False

    # a request without credentials, such as the first one a browser sends, is not a guess
    if authorization is None:
        LOG.debug("Asked %s for credentials", request.remote_ip)
    else:
        LOG.error("Refused a login with a wrong user name or token from %s", request.remote_ip)
        limiter.record_failure(address)
        if limiter.retry_after(address) > 0:
            LOG.warning("Refusing logins from %s for %.0f seconds", request.remote_ip, FAILURE_WINDOW)
    handler.set_status(401)
    handler.set_header("WWW-Authenticate", 'Basic realm="urwid", charset="UTF-8"')
    handler.finish()
    return True


class PageHandler(tornado.web.RequestHandler):  # pylint: disable=abstract-method  # no streamed request body
    """Serve the page and the files it loads."""

    def __init__(
        self,
        application: tornado.web.Application,
        request: tornado.httputil.HTTPServerRequest,
        *,
        config: Config,
        limiter: LoginLimiter,
        files: dict[str, tuple[str, bytes]],
    ) -> None:
        """Serve *files*, by request path, under the settings in *config*."""
        self.config = config
        self.limiter = limiter
        self.files = files
        super().__init__(application, request)

    def set_default_headers(self) -> None:
        """Set the security headers."""
        set_security_headers(self, self.config)

    def prepare(self) -> None:
        """Refuse a request for an unknown host or without the token."""
        reject_request(self, self.config, self.limiter)

    def get(self, name: str) -> None:
        """Send the page or one of its files."""
        content_type, body = self.files[name]
        self.set_header("Content-Type", content_type)
        self.finish(body)


class Connection:
    """Transport of a :class:`~urwid.display.websocket.Screen` over a Tornado WebSocket."""

    __slots__ = ("__weakref__", "_closing", "_handler", "_pause_timer", "_paused", "_unwritten")

    def __init__(self, handler: SessionHandler) -> None:
        """Send through *handler*, whose screen this connection pauses and resumes."""
        self._handler = handler
        self._unwritten = 0
        # set once a page that does not read its updates is being disconnected
        self._closing = False
        # set while the screen keeps its frames because too many messages wait to be written
        self._paused = False
        # the timeout that closes the session when the screen stays paused, while it is paused
        self._pause_timer: object | None = None

    def send(self, text: str) -> None:
        """Hand *text* to Tornado, or close the session when the page does not read its updates.

        At ``PAUSE_UNWRITTEN_UPDATES`` messages not yet written, the screen keeps only its newest frame.
        """
        if self._closing:
            return
        if self._unwritten >= MAX_UNWRITTEN_UPDATES:
            self._disconnect()
            return
        try:
            written = self._handler.write_message(text)
        except tornado.websocket.WebSocketClosedError:
            return
        self._unwritten += 1
        written.add_done_callback(self._written)
        if not self._paused and self._unwritten >= PAUSE_UNWRITTEN_UPDATES:
            self._paused = True
            self._pause_timer = tornado.ioloop.IOLoop.current().call_later(MAX_PAUSED_SECONDS, self._paused_too_long)
            self._screen().pause_writing()

    def close(self) -> None:
        """Close the WebSocket."""
        self._handler.close()

    def _paused_too_long(self) -> None:
        """Close the session whose screen stayed paused for ``MAX_PAUSED_SECONDS``.

        A session whose WebSocket closed in the meantime is left as it is.
        """
        self._pause_timer = None
        if self._handler.ws_connection is not None:
            self._disconnect()

    def _disconnect(self) -> None:
        """Close the session of a page that does not read its updates."""
        self._closing = True
        LOG.warning("Closing a session whose page does not read its screen updates")
        self._handler.close(1008, "updates not read")

    def _screen(self) -> urwid_websocket.Screen:
        """Return the screen that sends through this connection.

        :raises RuntimeError: the handler has no screen, which it makes before anything is sent.
        """
        if (screen := self._handler.screen) is None:
            raise RuntimeError("the session sends before it has a screen")
        return screen

    def _written(self, written: asyncio.Future[None]) -> None:
        """Count one update as written, also when the connection closed before it was.

        At ``RESUME_UNWRITTEN_UPDATES`` messages not yet written, the screen sends its frames again.
        """
        self._unwritten -= 1
        if self._paused and self._unwritten <= RESUME_UNWRITTEN_UPDATES:
            self._paused = False
            if self._pause_timer is not None:
                tornado.ioloop.IOLoop.current().remove_timeout(self._pause_timer)
                self._pause_timer = None
            self._screen().resume_writing()
        if not written.cancelled():
            written.exception()  # a closed connection is reported by on_close


class SessionHandler(tornado.websocket.WebSocketHandler):  # pylint: disable=abstract-method  # no streamed body
    """One browser page, for as long as the WebSocket is open.

    It has a screen and a main loop of its own, or with ``--terminal`` a screen attached to the shared application.
    """

    def __init__(
        self,
        application: tornado.web.Application,
        request: tornado.httputil.HTTPServerRequest,
        *,
        config: Config,
        limiter: LoginLimiter,
        sessions: set[SessionHandler],
        shared: SharedApplication | None,
    ) -> None:
        """Handle one WebSocket under the settings in *config*, joining the open *sessions* once it opens.

        With *shared*, the page shows that application instead of an application of its own.
        """
        self.config = config
        self.limiter = limiter
        self.sessions = sessions
        self.shared = shared
        self.screen: urwid_websocket.Screen | None = None
        self.main_loop: urwid.MainLoop | None = None
        self.idle_timer: object | None = None
        super().__init__(application, request)

    def set_default_headers(self) -> None:
        """Set the security headers."""
        set_security_headers(self, self.config)

    def prepare(self) -> None:
        """Refuse a handshake for an unknown host or without the token."""
        reject_request(self, self.config, self.limiter)

    def check_origin(self, origin: str) -> bool:
        """Accept only a page served from an allowed origin."""
        if origin in self.config.allowed_origins:
            return True
        LOG.error("Refused a WebSocket from a page of another origin, from %s", self.request.remote_ip)
        return False

    def open(self, *args: str, **kwargs: str) -> None:
        """Start a session, or close the WebSocket when the session limit is reached."""
        if len(self.sessions) >= self.config.max_sessions:
            LOG.warning("Refused a session: %d sessions are open", len(self.sessions))
            self.close(1013, "too many sessions")
            return
        self.set_nodelay(True)
        self.sessions.add(self)
        if self.shared is not None:
            # the reports would change the one palette and focus line of every page
            self.screen = urwid_websocket.Screen(
                Connection(self),
                max_cols=self.config.max_cols,
                max_rows=self.config.max_rows,
            )
            self.shared.screen.attach(self.screen)
            self._reset_idle_timer()
            LOG.info("Page attached to the shared application, %d open", len(self.sessions))
            return
        self.screen = urwid_websocket.Screen(
            Connection(self),
            max_cols=self.config.max_cols,
            max_rows=self.config.max_rows,
            focus_reporting=True,
            color_scheme_reporting=True,
        )
        widget, focus_line = build_widget(self.screen)
        screen = self.screen

        def take_reports(keys: list[typing.Any], _raw: list[int]) -> list[typing.Any]:
            """Follow the color scheme and show the focus; pass every other input on."""
            for key in keys:
                match key:
                    case ("color scheme", scheme):
                        screen.register_palette(PALETTES[scheme], replace=True)
                    case "focus in" | "focus out":
                        focus_line.set_text(
                            f"The browser window has {'the' if key == 'focus in' else 'lost the'} focus."
                        )
            return [key for key in keys if key[:1] != ("color scheme",) and key not in {"focus in", "focus out"}]

        self.main_loop = urwid.MainLoop(
            widget,
            PALETTES["dark"],
            screen=self.screen,
            input_filter=take_reports,
            # the IOLoop is shared by every session, so an error here ends this session only
            event_loop=urwid.GuardedEventLoop(urwid.TornadoEventLoop(), self._on_application_error),
        )
        self.main_loop.start()
        self._reset_idle_timer()
        LOG.info("Session opened, %d open", len(self.sessions))

    def on_message(self, message: str | bytes) -> None:
        """Pass a message to the screen, and close the session when it is invalid."""
        if self.screen is None:
            return
        try:
            self.screen.feed(message)
        except urwid_websocket.InvalidMessageError as exc:
            LOG.error("Closing a session after an invalid message: %s", exc)  # noqa: TRY400  # the reason is the report
            self.close(1008, "invalid message")
            return
        self._reset_idle_timer()

    def on_close(self) -> None:
        """Stop the session's main loop, or detach its page from the shared application, also when called again."""
        io_loop = tornado.ioloop.IOLoop.current()
        if self.idle_timer is not None:
            io_loop.remove_timeout(self.idle_timer)
            self.idle_timer = None
        # a closed page stays attached and keeps its size until its owner detaches it
        if self.shared is not None and self.screen in self.shared.screen.screens:
            self.shared.screen.detach(self.screen)
        if self.main_loop is not None:
            self.main_loop.stop()
            self.main_loop = None
        if self in self.sessions:
            self.sessions.discard(self)
            LOG.info("Session closed, %d open", len(self.sessions))

    def _on_application_error(self, exc: Exception) -> None:
        """Close this session after its application raised *exc*."""
        if self.screen is None or self.screen.closed:
            return
        if isinstance(exc, urwid.ExitMainLoop):
            LOG.info("Session ended by its application")
        else:
            LOG.error("Closing a session after an error in its application", exc_info=exc)
        self.screen.close()

    def _reset_idle_timer(self) -> None:
        """Close the session when no input arrives for the idle timeout from now."""
        io_loop = tornado.ioloop.IOLoop.current()
        if self.idle_timer is not None:
            io_loop.remove_timeout(self.idle_timer)
        self.idle_timer = io_loop.call_later(self.config.idle_timeout, self.close, 1000, "idle timeout")


class Feedback(typing.Protocol):
    """The terminal features the buttons of the application use."""

    def set_title(self, title: str | None) -> None:
        """Show *title*, or the default title for ``None``."""

    def bell(self) -> None:
        """Ring the bell."""

    def notify(self, title: str, body: str = "") -> None:
        """Show a desktop notification."""

    def copy_to_clipboard(self, text: str) -> None:
        """Copy *text* to the clipboard."""

    def set_progress(self, state: typing.Any, *, percent: int = 0) -> None:
        """Show the progress of a task."""


class SharedApplication:
    """The one application of ``--terminal``, on this terminal and on every attached page."""

    __slots__ = ("__weakref__", "main_loop", "screen")

    def __init__(self, on_error: Callable[[Exception], object]) -> None:
        """Build it for the terminal; *on_error* gets :exc:`urwid.ExitMainLoop` and the errors of the application."""
        # imported here, so the mode without --terminal runs on an urwid without the multi-screen
        from urwid.display import multi  # pylint: disable=import-outside-toplevel

        self.screen = multi.Screen()
        self.screen.attach(urwid.display.raw.Screen())
        widget, _focus_line = build_widget(self.screen, shared=True)
        self.main_loop = urwid.MainLoop(
            widget,
            PALETTES["dark"],
            screen=self.screen,
            event_loop=urwid.GuardedEventLoop(urwid.TornadoEventLoop(), on_error),
        )


def build_widget(screen: Feedback, *, shared: bool = False) -> tuple[urwid.Widget, urwid.Text]:
    """Return the widget of one session, and the line that shows whether the browser window has the focus.

    With *shared*, it is the widget of the one application, and the title and the other features reach every screen.
    The name typed becomes the title of the browser tab.
    The buttons ring the bell, send a desktop notification, copy the name, and advance a progress bar.
    Selecting :guilabel:`Exit` raises :exc:`urwid.ExitMainLoop`, which ends this session only,
    or with *shared* the one application of every screen.
    """
    reply = urwid.Text("")
    focus_line = urwid.Text("")
    name = urwid.Edit("What is your name? ")
    progress = 0

    def on_name_change(edit: urwid.Edit, _old_text: str) -> None:
        reply.set_text(f"Nice to meet you, {edit.edit_text}." if edit.edit_text else "")
        screen.set_title(f"{edit.edit_text} - {TITLE}" if edit.edit_text else None)

    def on_progress(_button: urwid.Button) -> None:
        nonlocal progress
        progress = 0 if progress >= PROGRESS_FULL else progress + PROGRESS_STEP
        screen.set_progress("normal" if progress else None, percent=progress)

    def on_exit(_button: urwid.Button) -> typing.NoReturn:
        raise urwid.ExitMainLoop

    urwid.connect_signal(name, "postchange", on_name_change)
    actions: tuple[tuple[str, Callable[[urwid.Button], object]], ...] = (
        ("Bell", lambda _button: screen.bell()),
        ("Notify", lambda _button: screen.notify(TITLE, f"Hello, {name.edit_text or 'stranger'}.")),
        ("Copy name", lambda _button: screen.copy_to_clipboard(name.edit_text)),
        ("Progress", on_progress),
        ("Exit", on_exit),
    )
    buttons = [urwid.AttrMap(urwid.Button(label, on_press), "button", "button focus") for label, on_press in actions]
    body = urwid.ListBox(
        urwid.SimpleFocusListWalker([name, reply, urwid.Divider(), *buttons, urwid.Divider(), focus_line])
    )
    what = "this terminal and every browser tab show one application" if shared else "each browser tab is a session"
    header = urwid.AttrMap(urwid.Text(f"{TITLE}: {what}"), "header")
    return urwid.AttrMap(urwid.Frame(body, header=header), "body"), focus_line


def make_app(
    config: Config,
    sessions: set[SessionHandler],
    *,
    shared: SharedApplication | None = None,
) -> tornado.web.Application:
    """Return the application that serves the page, its files and the WebSocket."""
    limiter = LoginLimiter()
    files = {name: (static.content_type, static.read()) for name, static in urwid_websocket.STATIC_FILES.items()}
    page = urwid_websocket.html_page(TITLE, WEBSOCKET_PATH, max_cols=config.max_cols, max_rows=config.max_rows)
    files[""] = ("text/html; charset=utf-8", page.encode("utf-8"))
    file_pattern = "|".join(re.escape(name) for name in files)
    return tornado.web.Application(
        [
            (f"/({file_pattern})", PageHandler, {"config": config, "limiter": limiter, "files": files}),
            (
                f"/{re.escape(WEBSOCKET_PATH)}",
                SessionHandler,
                {"config": config, "limiter": limiter, "sessions": sessions, "shared": shared},
            ),
        ],
        websocket_max_message_size=MAX_MESSAGE_BYTES,
        websocket_ping_interval=PING_INTERVAL,
        websocket_ping_timeout=PING_TIMEOUT,
    )


async def serve(config: Config) -> int:
    """Serve until a signal, or the end of the shared application of ``--terminal``, then close every session.

    The signals are ``SIGINT``, ``SIGTERM`` and ``SIGHUP``; a cancellation ends it the same way.

    :returns: the process exit status: 0, or 1 when the server cannot listen on the address,
        for example because the port is in use, or when the shared application raised an exception.
    """
    sessions: set[SessionHandler] = set()
    stop = asyncio.Event()
    shared: SharedApplication | None = None
    failed = False
    try:
        if config.terminal:

            def end_shared(exc: Exception) -> None:
                nonlocal failed
                if not isinstance(exc, urwid.ExitMainLoop):
                    LOG.error("Stopping after an error in the shared application", exc_info=exc)
                    failed = True
                stop.set()

            shared = SharedApplication(end_shared)
        server = make_app(config, sessions, shared=shared).listen(config.port, config.host, ssl_options=config.tls)
    except OSError as exc:
        LOG.error("Cannot serve on %s port %d: %s", config.host, config.port, exc)  # noqa: TRY400  # no traceback needed
        if shared is not None:
            shared.main_loop.stop()
        return 1
    try:
        # Windows has no SIGHUP
        for signal_number in (signal.SIGINT, signal.SIGTERM, *([signal.SIGHUP] if hasattr(signal, "SIGHUP") else [])):
            # Windows has no signal handlers in asyncio: Ctrl+C cancels this coroutine there instead
            with suppress(NotImplementedError):
                asyncio.get_running_loop().add_signal_handler(signal_number, stop.set)

        password = config.token.decode("ascii") if config.token_file is None else f"the content of {config.token_file}"
        print(
            *(f"Open {origin}/" for origin in sorted(config.allowed_origins)),
            f"User name: {config.user.decode('utf-8')}",
            f"Password: {password}",
            sep="\n",
            flush=True,
        )
        if shared is not None:
            # after the addresses are printed: the application takes the terminal
            shared.main_loop.start()
        await stop.wait()
    finally:
        LOG.info("Stopping: closing %d sessions", len(sessions))
        server.stop()
        # close_all_connections() leaves a WebSocket open, and Tornado runs on_close() only once the page answers the
        # close, after the server has stopped: each session is closed and ended here
        for session in list(sessions):
            session.close(1001, "server stopping")
            session.on_close()
        await server.close_all_connections()
        if shared is not None:
            shared.main_loop.stop()
    return 1 if failed else 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the server and return the process exit status."""
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO)
    with contextlib.ExitStack() as stack:
        token_file = args.token_file
        if token_file is None:
            # created readable by its owner only, and removed with the token on exit
            directory = stack.enter_context(tempfile.TemporaryDirectory(prefix="urwid-websocket-"))
            token_file = pathlib.Path(directory, "token")
        try:
            config = build_config(args, token_file)
        except (ValueError, OSError) as exc:
            LOG.error("%s", exc)  # noqa: TRY400  # the message is the whole report; a traceback adds nothing
            return 2
        try:
            return asyncio.run(serve(config))
        except KeyboardInterrupt:
            # Ctrl+C where asyncio has no signal handlers, such as Windows: serve() has closed every session
            return 0


if __name__ == "__main__":
    sys.exit(main())
