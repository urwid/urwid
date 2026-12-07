#!/usr/bin/env python3
#
# Urwid example: a Terminal widget running a remote shell over SSH with Paramiko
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
#     "paramiko>=5.1.0",
#     "urwid>=5.3.0",
# ]
# ///
"""Run a shell on a remote host over SSH in a Terminal widget, with Paramiko as the SSH client.

The script is a client only: it starts no SSH server, and needs a host that runs one.
It connects to ``[user@]host`` the way the ``ssh`` command would, on a worker thread while the application shows
"Connecting", and asks every question in a dialog:

- The host's entry in :file:`~/.ssh/config` supplies the host name, the port, the user and the identity files.
- The host key is checked against :file:`~/.ssh/known_hosts` and :file:`/etc/ssh/ssh_known_hosts`.
  An unknown key is shown with its fingerprint, and the connection goes on only after :guilabel:`Yes`.
  The accepted key is trusted for this run only, and is not written to :file:`~/.ssh/known_hosts`.
  A key that differs from the known one ends the connection.
- Authentication uses the methods the server offers, in the order ``ssh`` uses them:

  - the keys of the SSH agent, then the identity files of the configuration,
    or without them :file:`~/.ssh/id_rsa`, :file:`~/.ssh/id_ecdsa` and :file:`~/.ssh/id_ed25519`;
    an encrypted key asks for its passphrase;
  - keyboard-interactive, each prompt of the server in a dialog;
  - the password.

  The prompts and the password get three attempts each.
  A server that asks for a second step after a key gets it the same way.

The worker thread hands each question to the event loop with :meth:`urwid.MainLoop.call_from_thread`,
and waits for the answer.
The shell is started before the terminal is shown, so a server that refuses it gives an error dialog.
The remote pseudo-terminal follows the widget's size, in order with the input.
The end of the shell ends the application.
:kbd:`Q` ends it as well before the first question, and in the error dialog.

The script writes no files.
Like ``ssh``, it exits with the exit status of the remote shell, or with status 255 when the shell sent none,
for example when a signal ended it.
It exits with status 1 when the connection or the authentication fails, the host key is refused,
or the application ends before the shell starts, and with status 2 when an option is invalid.
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import itertools
import logging
import pathlib
import queue
import socket
import sys
import threading
import typing

import paramiko
import paramiko.auth_strategy

import urwid
import urwid.vterm

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator, Sequence

LOG: typing.Final = logging.getLogger("terminal_ssh")

TITLE: typing.Final = "SSH"
# the terminal type the remote programs see, and the one the widget emulates
TERM_TYPE: typing.Final = "xterm-256color"
# the size the shell starts with; the terminal sends its own size right after it starts
START_COLUMNS: typing.Final = 80
START_ROWS: typing.Final = 24
SSH_PORT: typing.Final = 22
MAX_PORT: typing.Final = 65535
# the exit status when the remote shell reported none, as ssh uses it
NO_STATUS: typing.Final = 255
# the exit status when no shell ran
FAILED: typing.Final = 1
# how long the connection may take to answer, in seconds
CONNECT_TIMEOUT: typing.Final = 15.0
# how long one step of the authentication may take, a dialog included; the server's own limit usually comes first
AUTH_TIMEOUT: typing.Final = 300.0
# how many answers to the prompts, or passwords, are tried before the connection fails, as ssh does
ATTEMPTS: typing.Final = 3
# the most bytes taken from the channel at once
CHUNK: typing.Final = 4096
# the width of the dialogs, in percent of the window
DIALOG_WIDTH: typing.Final = 70
BUTTON_WIDTH: typing.Final = 10
USER_CONFIG: typing.Final = pathlib.Path("~/.ssh/config")
KNOWN_HOSTS: typing.Final = (pathlib.Path("~/.ssh/known_hosts"), pathlib.Path("/etc/ssh/ssh_known_hosts"))
# the keys ssh tries when the configuration names none, in its order, limited to the types Paramiko reads
DEFAULT_KEYS: typing.Final = tuple(pathlib.Path("~/.ssh", name) for name in ("id_rsa", "id_ecdsa", "id_ed25519"))

# a dialog builder: takes the function that answers the question, and returns the dialog
DialogBuilder: typing.TypeAlias = "Callable[[Callable[[str | None], None]], urwid.Widget]"


class HostKeyRefusedError(paramiko.SSHException):
    """The user did not accept an unknown host key."""


class SubmitEdit(urwid.Edit):
    """An edit field that hands its text on when :kbd:`Enter` is pressed."""

    def __init__(self, caption: str, *, masked: bool, on_submit: Callable[[str], None]) -> None:
        """Show *caption* before the field, hide the text when *masked*, and call *on_submit* on :kbd:`Enter`."""
        super().__init__(caption, mask="*" if masked else None)
        self.on_submit = on_submit

    def keypress(self, size: tuple[int], key: str) -> str | None:  # type: ignore[override]
        """Submit the text on :kbd:`Enter`, and edit it on any other key."""
        if key == "enter":
            self.on_submit(self.edit_text)
            return None
        return super().keypress(size, key)


def buttons(*labels: tuple[str, Callable[[urwid.Button], None]], focus: int = 0) -> urwid.GridFlow:
    """Return a centred row of buttons, each a label and the function its press calls."""
    return urwid.GridFlow(
        list(itertools.starmap(urwid.Button, labels)),
        BUTTON_WIDTH,
        2,
        0,
        urwid.CENTER,
        focus=focus,
    )


def host_key_dialog(hostname: str, key: paramiko.PKey, answer: Callable[[str | None], None]) -> urwid.Widget:
    """Return the dialog asking whether to trust *key* of *hostname*.

    :guilabel:`No` has the focus.
    """
    return urwid.Pile(
        [
            urwid.Text(
                f"The authenticity of host {hostname!r} can't be established.\n"
                f"{key.get_name()} key fingerprint is {key.fingerprint}.\n\n"
                "Are you sure you want to continue connecting?"
            ),
            urwid.Divider(),
            buttons(("Yes", lambda _button: answer("yes")), ("No", lambda _button: answer(None)), focus=1),
        ]
    )


def text_dialog(prompt: str, answer: Callable[[str | None], None], *, masked: bool, note: str) -> urwid.Widget:
    """Return the dialog asking for a text, with *note* above the field and *prompt* before it."""
    field = SubmitEdit(prompt, masked=masked, on_submit=answer)
    return urwid.Pile(
        [
            *([urwid.Text(note), urwid.Divider()] if note else []),
            field,
            urwid.Divider(),
            buttons(("OK", lambda _button: answer(field.edit_text)), ("Cancel", lambda _button: answer(None))),
        ]
    )


class Session:
    """The application: the "Connecting" screen, the dialogs, and the terminal once the shell runs.

    The worker thread calls :meth:`connect`; it and Paramiko's own thread call :meth:`ask` and :meth:`ask_text`.
    Every other method runs on the event loop thread.
    """

    __slots__ = (
        "__weakref__",
        "_answers",
        "_cancelled",
        "_lock",
        "base",
        "body",
        "client",
        "destination",
        "loop",
        "quit_on_q",
        "status",
        "term",
    )

    def __init__(self, destination: str) -> None:
        """Show "Connecting" to *destination* until the shell starts."""
        self.destination = destination
        self.base: urwid.Widget = urwid.Filler(urwid.Text(f"Connecting to {destination}...", align=urwid.CENTER))
        self.body: urwid.WidgetPlaceholder[urwid.Widget] = urwid.WidgetPlaceholder(self.base)
        self.loop = urwid.MainLoop(urwid.LineBox(self.body, title=f"{TITLE}: {destination}"), unhandled_input=self.quit)
        # the process exit status, set when the application ends
        self.status = FAILED
        self.term: urwid.Terminal | None = None
        # set by the worker thread once the shell runs, and closed by main() after the loop
        self.client: paramiko.SSHClient | None = None
        # Q ends the application only where it cannot be a typed-ahead character of an answer
        self.quit_on_q = True
        # the answer to the open question; None for no answer or cancelled
        self._answers: queue.SimpleQueue[str | None] = queue.SimpleQueue()
        self._cancelled = False
        self._lock = threading.Lock()

    def connect(self, port: int | None) -> None:
        """Connect, authenticate and start the shell, asking the user through dialogs.

        The terminal, or the error dialog, is shown afterwards.
        """
        client: paramiko.SSHClient | None = None
        try:
            client = open_client(self.destination, port=port, session=self)
            channel = open_shell(client)
        except Exception as exc:  # noqa: BLE001  # shown to the user: Paramiko also raises bare Exception subclasses
            if client is not None:
                client.close()
            self.post(self.show_error, f"Cannot connect to {self.destination}: {exc}")
            return
        with self._lock:
            if self._cancelled:
                client.close()
                return
            self.client = client
        self.post(self.show_terminal, channel)

    def post(self, callback: Callable[..., object], *args: object) -> None:
        """Run *callback* on the loop thread; nothing happens when the application has ended."""
        with contextlib.suppress(RuntimeError):
            self.loop.call_from_thread(callback, *args)

    def ask(self, build: DialogBuilder) -> str | None:
        """Show the dialog *build* makes, and return its answer.

        :returns: the answer, or ``None`` when the user gave none or the application has ended.
        """
        with self._lock:
            if self._cancelled:
                return None
        try:
            self.loop.call_from_thread(self.open_dialog, build)
        except RuntimeError:
            return None
        return self._answers.get()

    def ask_text(self, prompt: str, *, masked: bool = True, note: str = "") -> str | None:
        """Ask for a text with *prompt*.

        :returns: the text, or ``None`` when the user cancelled or the application has ended.
        """
        return self.ask(lambda answer: text_dialog(prompt, answer, masked=masked, note=note))

    def cancel(self) -> None:
        """Answer an open question with ``None`` and refuse the next ones, once the application has ended."""
        with self._lock:
            self._cancelled = True
        self._answers.put(None)

    def open_dialog(self, build: DialogBuilder) -> None:
        """Show the dialog *build* makes over the current screen."""
        self.quit_on_q = False
        self.body.original_widget = urwid.Overlay(
            urwid.LineBox(build(self.answer)),
            self.base,
            align=urwid.CENTER,
            width=(urwid.RELATIVE, DIALOG_WIDTH),
            valign=urwid.MIDDLE,
            height=urwid.PACK,
        )

    def answer(self, value: str | None) -> None:
        """Close the dialog and hand *value* to the waiting thread."""
        self.body.original_widget = self.base
        self._answers.put(value)

    def show_error(self, message: str) -> None:
        """Show *message* in a dialog.

        :guilabel:`OK` ends the application.
        """

        def end(_button: urwid.Button) -> typing.NoReturn:
            raise urwid.ExitMainLoop

        self.open_dialog(lambda _answer: urwid.Pile([urwid.Text(message), urwid.Divider(), buttons(("OK", end))]))
        self.quit_on_q = True

    def show_terminal(self, channel: paramiko.Channel) -> None:
        """Replace the "Connecting" screen with a terminal showing the shell on *channel*."""
        term = urwid.Terminal(transport=SshTransport(channel), main_loop=self.loop, term=TERM_TYPE)
        urwid.connect_signal(term, "title", self.show_title)
        urwid.connect_signal(term, "closed", self.end)
        self.quit_on_q = False
        self.term = self.base = term
        self.body.original_widget = term

    def show_title(self, _widget: urwid.Terminal, text: str) -> None:
        """Show the title the remote shell set on the frame."""
        frame = self.loop.widget
        if isinstance(frame, urwid.LineBox):
            frame.set_title(text)

    def end(self, term: urwid.Terminal) -> typing.NoReturn:
        """End the application with the exit status of the shell in *term*."""
        self.status = NO_STATUS if term.exit_status is None else term.exit_status
        raise urwid.ExitMainLoop

    def quit(self, key: str | tuple[str, int, int, int]) -> None:
        """End the application on :kbd:`Q` that no widget took, before the first question and in the error dialog."""
        if self.quit_on_q and key in {"q", "Q"}:
            raise urwid.ExitMainLoop


class DialogPolicy(paramiko.MissingHostKeyPolicy):
    """Ask the user in a dialog whether to trust a host key that no known hosts file lists."""

    def __init__(self, session: Session) -> None:
        """Ask through *session*."""
        self.session = session

    def missing_host_key(self, client: paramiko.SSHClient, hostname: str, key: paramiko.PKey) -> None:
        """Trust *key* for *hostname* for this run after :guilabel:`Yes`.

        :raises HostKeyRefusedError: the user did not choose :guilabel:`Yes`.
        """
        if self.session.ask(lambda answer: host_key_dialog(hostname, key, answer)) != "yes":
            raise HostKeyRefusedError(f"Host key verification failed for {hostname}")
        client.get_host_keys().add(hostname, key.get_name(), key)


class DialogAuthStrategy(paramiko.auth_strategy.AuthStrategy):
    """Authenticate with the methods the server offers, in the order ssh uses, asking the user in dialogs.

    :meth:`authenticate` runs on the worker thread, and the keyboard-interactive prompts on Paramiko's own thread.
    """

    def __init__(
        self,
        ssh_config: paramiko.SSHConfig,
        *,
        username: str,
        hostname: str,
        identity_files: Sequence[pathlib.Path],
        session: Session,
    ) -> None:
        """Authenticate *username* at *hostname*, trying *identity_files* after the agent's keys."""
        super().__init__(ssh_config)
        self.username = username
        self.hostname = hostname
        self.identity_files = identity_files
        self.session = session
        # set by the prompt handler when the user cancelled, so the refused answers are not tried again
        self.no_answer = False
        # set while the prompt handler waits for the user, on Paramiko's thread
        self.prompting = False

    def get_sources(self) -> Generator[paramiko.auth_strategy.AuthSource]:
        """Yield the agent's keys, then the identity files that can be read, asking for a passphrase where needed."""
        agent: paramiko.Agent | None = None
        try:
            try:
                agent = paramiko.Agent()
                agent_keys = agent.get_keys()
            except (OSError, paramiko.SSHException):
                # a stale agent socket, or on Windows an agent pipe that cannot be listed:
                # ssh goes on without the agent as well
                LOG.debug("The SSH agent cannot be used", exc_info=True)
                agent_keys = ()
            for agent_key in agent_keys:
                yield paramiko.auth_strategy.InMemoryPrivateKey(self.username, agent_key)
            for path in self.identity_files:
                if path.is_file() and (key := self.read_identity(path)) is not None:
                    yield paramiko.auth_strategy.InMemoryPrivateKey(self.username, key)
        finally:
            if agent is not None:
                agent.close()

    def read_identity(self, path: pathlib.Path) -> paramiko.PKey | None:
        """Return the private key in *path*, asking for its passphrase up to :data:`ATTEMPTS` times.

        :returns: the key, or ``None`` when Paramiko cannot read it or the user gave no right passphrase.
        """
        try:
            return load_key(path, None)
        except paramiko.PasswordRequiredException:
            pass
        note = ""
        for _ in range(ATTEMPTS):
            passphrase = self.session.ask_text(f"Passphrase for key {path}: ", note=note)
            if passphrase is None:
                return None
            if (key := load_key(path, passphrase)) is not None:
                return key
            note = "Bad passphrase, try again."
        return None

    def authenticate(self, transport: paramiko.Transport) -> list[paramiko.auth_strategy.SourceResult]:
        """Authenticate on *transport*, one method at a time, until the server needs no further step.

        :returns: an empty list; what was tried is not recorded.
        :raises paramiko.AuthenticationException: no method the server offers succeeded,
            or the user gave no answer.
        """
        try:
            # refused with the list of the methods the server offers; accepted by a server that needs none
            allowed = transport.auth_none(self.username)
        except paramiko.BadAuthenticationType as exc:
            allowed = exc.allowed_types
        with contextlib.closing(self.get_sources()) as keys:
            while allowed:
                if "publickey" in allowed and (remaining := try_keys(transport, keys)) is not None:
                    allowed = remaining
                elif "keyboard-interactive" in allowed:
                    allowed = self.answer_prompts(transport)
                elif "password" in allowed:
                    allowed = self.send_password(transport)
                else:
                    raise paramiko.AuthenticationException(f"Permission denied ({','.join(allowed)})")
        return paramiko.auth_strategy.AuthResult(strategy=self)

    def answer_prompts(self, transport: paramiko.Transport) -> list[str]:
        """Answer the server's keyboard-interactive prompts in dialogs.

        :returns: the methods the server still needs, empty when authenticated.
        :raises paramiko.AuthenticationException: the user gave no answer, the time ran out with a dialog open,
            the connection closed, or :data:`ATTEMPTS` were refused.
        """
        refused: paramiko.AuthenticationException | None = None
        for _ in range(ATTEMPTS):
            self.no_answer = False
            try:
                remaining = transport.auth_interactive(self.username, self.prompt)
            except paramiko.BadAuthenticationType as exc:
                # the server no longer offers keyboard-interactive
                return exc.allowed_types
            except paramiko.AuthenticationException as exc:
                if self.no_answer:
                    raise paramiko.AuthenticationException("No answer given") from exc
                # a new request while a dialog of the last one is open would get that dialog's answer
                if self.prompting or not transport.is_active():
                    raise
                refused = exc
                continue
            if self.no_answer:
                # a server that takes empty answers must not log in a user who cancelled
                raise paramiko.AuthenticationException("No answer given")
            return remaining
        raise paramiko.AuthenticationException(f"Permission denied after {ATTEMPTS} attempts") from refused

    def prompt(self, title: str, instructions: str, prompts: list[tuple[str, bool]]) -> list[str]:
        """Ask each of *prompts*, a text and whether the answer is shown, with *title* and *instructions* above it.

        A cancelled prompt answers it and the rest with empty texts, which the server refuses.
        """
        note = "\n".join(part for part in (title, instructions) if part)
        answers = []
        self.prompting = True
        try:
            for text, shown in prompts:
                answer = None if self.no_answer else self.session.ask_text(text, masked=not shown, note=note)
                if answer is None:
                    self.no_answer = True
                answers.append(answer or "")
        finally:
            self.prompting = False
        return answers

    def send_password(self, transport: paramiko.Transport) -> list[str]:
        """Send the password the user types in a dialog.

        :returns: the methods the server still needs, empty when authenticated.
        :raises paramiko.AuthenticationException: the user gave no password, the connection closed,
            or :data:`ATTEMPTS` were refused.
        """
        refused: paramiko.AuthenticationException | None = None
        for _ in range(ATTEMPTS):
            password = self.session.ask_text(f"{self.username}@{self.hostname}'s password: ")
            if password is None:
                raise paramiko.AuthenticationException("No password given")
            try:
                # keyboard-interactive is tried on its own before this, when the server offers it
                return transport.auth_password(self.username, password, fallback=False)
            except paramiko.BadAuthenticationType as exc:
                # the server no longer offers the password
                return exc.allowed_types
            except paramiko.AuthenticationException as exc:
                if not transport.is_active():
                    raise
                refused = exc
        raise paramiko.AuthenticationException(f"Permission denied after {ATTEMPTS} passwords") from refused


def load_key(path: pathlib.Path, passphrase: str | None) -> paramiko.PKey | None:
    """Return the private key in *path*, decrypted with *passphrase*.

    Each key type is tried in turn, as Paramiko's own client does:
    :meth:`paramiko.PKey.from_path` raises :exc:`TypeError` for an encrypted key in the PEM format.

    :returns: the key, or ``None`` when Paramiko cannot read it or *passphrase* does not decrypt it.
    :raises paramiko.PasswordRequiredException: the key is encrypted and *passphrase* is ``None``.
    """
    for key_type in (paramiko.RSAKey, paramiko.ECDSAKey, paramiko.Ed25519Key):
        try:
            return key_type.from_private_key_file(str(path), passphrase)
        except paramiko.PasswordRequiredException:
            raise
        except (OSError, ValueError, paramiko.SSHException):
            # not a key of this type
            continue
    return None


def try_keys(transport: paramiko.Transport, keys: Iterator[paramiko.auth_strategy.AuthSource]) -> list[str] | None:
    """Try the next of *keys* on *transport* until one is accepted.

    :returns: the methods the server still needs after the accepted key, empty when authenticated,
        or ``None`` when no key is left.
    :raises paramiko.SSHException: the connection closed.
    """
    for key in keys:
        try:
            return key.authenticate(transport)
        except paramiko.SSHException:
            if not transport.is_active():
                raise
    return None


class SshTransport(urwid.ThreadedTransport):
    """Show a shell that already runs on a channel of an authenticated SSH connection.

    The terminal's size reaches the remote pseudo-terminal through :meth:`send_size` on the writer thread,
    in order with the input, so a size request that waits for a key exchange does not hold up the event loop.
    """

    __slots__ = ("channel", "exit_status")

    def __init__(self, channel: paramiko.Channel) -> None:
        """Show the shell on *channel*, which has a pseudo-terminal."""
        super().__init__()
        self.channel = channel
        self.exit_status: int | None = None

    def receive(self) -> bytes:
        """Return the next output of the shell, or ``b""`` when it ended."""
        data = self.channel.recv(CHUNK)
        if not data:
            # the status can follow the end of file; a closed channel ends the wait, and -1 means none was sent
            status = self.channel.recv_exit_status()
            self.exit_status = None if status < 0 else status
        return data

    def send(self, data: bytes) -> None:
        """Send all of *data* to the shell.

        :raises InputClosedError: the channel or the connection is closed;
            the output that arrived before it is still read to the end.
        :raises SessionClosedError: the connection failed with the channel still open, as on a key-exchange timeout.
        """
        try:
            self.channel.sendall(data)
        # Paramiko raises EOFError for a socket error its own thread has not seen yet
        except (EOFError, OSError) as exc:
            raise urwid.vterm.InputClosedError from exc
        except paramiko.SSHException as exc:
            raise urwid.vterm.SessionClosedError from exc

    def send_size(self, width: int, height: int) -> None:
        """Change the size of the remote pseudo-terminal."""
        # Paramiko refuses a size once the shell's end of file arrived, before the reader passed on the output
        # ahead of it, and after a key-exchange timeout; the reader or the next input then ends the session
        with contextlib.suppress(EOFError, OSError, paramiko.SSHException):
            self.channel.resize_pty(width=width, height=height)

    def disconnect(self) -> None:
        """Shut the connection's socket down, which wakes both threads and Paramiko's own.

        Closing the channel instead would wait for Paramiko's send lock, which a writer blocked in a send holds,
        and this runs on the event loop thread.
        The session is over, so the connection ends with it; the caller still closes the client.
        """
        # open_client() connects without a proxy, so the connection runs on a socket
        sock = typing.cast("socket.socket", self.channel.get_transport().sock)
        # a connection that already failed has nothing left to shut down
        with contextlib.suppress(OSError):
            sock.shutdown(socket.SHUT_RDWR)


def port_number(text: str) -> int:
    """Return *text* as a TCP port number.

    :raises argparse.ArgumentTypeError: *text* is not a number from 1 to 65535.
    """
    try:
        number = int(text)
    except ValueError:
        number = 0
    if not 0 < number <= MAX_PORT:
        raise argparse.ArgumentTypeError(f"not a port number from 1 to {MAX_PORT}: {text!r}")
    return number


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line, exiting with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument(
        "destination",
        help="[user@]host, or a Host entry of ~/.ssh/config",
    )
    parser.add_argument(
        "-p",
        "--port",
        type=port_number,
        help="port to connect to (default: from ~/.ssh/config, or 22)",
    )
    return parser.parse_args(argv)


def open_client(destination: str, *, port: int | None, session: Session) -> paramiko.SSHClient:
    """Return a client connected to *destination* and authenticated, set up from the user's SSH configuration.

    :param destination: ``[user@]host``, where *host* may name a ``Host`` entry of :file:`~/.ssh/config`.
    :param port: the port, overriding the configuration.
    :param session: the application that asks the user about the host key and the authentication.
    :raises paramiko.SSHException: the host key was refused, or the authentication failed.
    :raises OSError: the host cannot be reached.
    :raises ValueError: the port in :file:`~/.ssh/config` is not a number.
    """
    user, _, host = destination.rpartition("@")
    config_path = USER_CONFIG.expanduser()
    config = paramiko.SSHConfig.from_path(str(config_path)) if config_path.is_file() else paramiko.SSHConfig()
    options = config.lookup(host)
    hostname = options.get("hostname", host)
    username = user or options.get("user") or getpass.getuser()
    identity_files = [pathlib.Path(name).expanduser() for name in options.get("identityfile", [])]
    strategy = DialogAuthStrategy(
        config,
        username=username,
        hostname=hostname,
        identity_files=identity_files or [path.expanduser() for path in DEFAULT_KEYS],
        session=session,
    )

    client = paramiko.SSHClient()
    with contextlib.ExitStack() as undo:
        undo.callback(client.close)
        for known_hosts in KNOWN_HOSTS:
            if known_hosts.expanduser().is_file():
                client.load_system_host_keys(str(known_hosts.expanduser()))
        client.set_missing_host_key_policy(DialogPolicy(session))
        client.connect(
            hostname,
            port=port if port is not None else int(options.get("port", SSH_PORT)),
            username=username,
            timeout=CONNECT_TIMEOUT,
            auth_timeout=AUTH_TIMEOUT,
            auth_strategy=strategy,
        )
        undo.pop_all()
    return client


def open_shell(client: paramiko.SSHClient) -> paramiko.Channel:
    """Start a shell on a remote pseudo-terminal of *client*, and return its channel.

    :raises paramiko.SSHException: the connection closed, or the server refused the session or the shell.
    """
    transport = client.get_transport()
    if transport is None:
        raise paramiko.SSHException("The SSH connection is closed")
    channel = transport.open_session()
    with contextlib.ExitStack() as undo:
        undo.callback(channel.close)
        channel.get_pty(term=TERM_TYPE, width=START_COLUMNS, height=START_ROWS)
        channel.invoke_shell()
        undo.pop_all()
    return channel


def main(argv: Sequence[str] | None = None) -> int:
    """Run the application, and return the exit status of the remote shell."""
    args = parse_args(argv)
    # Paramiko logs from its own thread, and without a handler Python prints its records over the screen;
    # on Windows it logs an error for the socket disconnect() shut down. Its failures reach the user as exceptions.
    logging.getLogger("paramiko").addHandler(logging.NullHandler())
    session = Session(args.destination)
    worker = threading.Thread(target=session.connect, args=(args.port,), name="SSH connection", daemon=True)
    # started once the loop runs, since call_from_thread() takes no calls before
    session.loop.set_alarm_in(0, lambda _loop, _data: worker.start())
    try:
        session.loop.run()
    finally:
        session.cancel()
        if session.term is not None:
            session.term.terminate()
        if session.client is not None:
            session.client.close()
    return session.status


if __name__ == "__main__":
    sys.exit(main())
