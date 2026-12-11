"""
Twisted integration for Urwid.

This module allows you to serve Urwid applications remotely over ssh.

The idea is that the server listens as an SSH server, and each connection is
routed by Twisted to urwid, and the urwid UI is routed back to the console.
The concept was a bit of a head-bender for me, but really we are just sending
escape codes and the what-not back to the console over the shell that ssh has
created. This is the same service as provided by the UI components in
twisted.conch.insults.window, except urwid has more features, and seems more
mature.

This module is not highly configurable, and the API is not great, so
don't worry about just using it as an example and copy-pasting.

Process
-------


TODO:
- better gpm tracking: there is no place for os.Popen in a Twisted app I
  think.

Copyright: 2010, Ali Afshar <aafshar@gmail.com>
License:   MIT <https://www.opensource.org/licenses/mit-license.php>

Portions Copyright: 2010, Ian Ward <ian@excess.org>
Licence:   LGPL <https://opensource.org/licenses/lgpl-2.1.php>
"""

from __future__ import annotations

import typing

from cryptography.hazmat.primitives.asymmetric import ed25519
from twisted.application.internet import TCPServer
from twisted.application.service import Application
from twisted.conch.insults.insults import ServerProtocol, TerminalProtocol
from twisted.conch.interfaces import IConchUser, ISession
from twisted.conch.manhole_ssh import (
    ConchFactory,
    TerminalRealm,
    TerminalSession,
    TerminalSessionTransport,
    TerminalUser,
)
from twisted.conch.ssh import keys
from twisted.cred.portal import Portal
from twisted.python.components import Adapter, Componentized
from zope.interface import Attribute, Interface, implementer  # type: ignore[import-untyped]

import urwid
from urwid.display import escape
from urwid.display.raw import Screen

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from twisted.cred.checkers import ICredentialsChecker
    from twisted.internet.protocol import ProcessProtocol

    # Mirrors the private urwid.display._raw_display_base.Screen._DecodedInput alias, which isn't exported.
    _DecodedInput = list[
        str
        | tuple[str, int, int, int]
        | tuple[typing.Literal["cursor position"], int, int]
        | tuple[typing.Literal["color scheme"], typing.Literal["dark", "light"]]
    ]

    # Matches the (unexported) palette parameter type of urwid.MainLoop.__init__.
    _Palette = Iterable[
        tuple[str, str] | tuple[str, str, str] | tuple[str, str, str, str] | tuple[str, str, str, str, str, str]
    ]


class IUrwidUi(Interface):  # pylint: disable=inherit-non-class  # zope.interface declares interfaces this way
    """Toplevel urwid widget."""

    toplevel = Attribute("Urwid Toplevel Widget")
    palette = Attribute("Urwid Palette")
    screen = Attribute("Urwid Screen")
    loop = Attribute("Urwid Main Loop")

    # zope.interface methods declare no `self`; mypy doesn't understand the Interface metaclass and would otherwise
    # demand an annotated `self`, which would misrepresent this as a real, callable method.
    def create_urwid_toplevel():  # type: ignore[no-untyped-def]  # pylint: disable=no-method-argument
        """Create a toplevel widget."""

    def create_urwid_mainloop():  # type: ignore[no-untyped-def]  # pylint: disable=no-method-argument
        """Create the urwid main loop."""


class IUrwidMind(Interface):  # pylint: disable=inherit-non-class  # zope.interface declares interfaces this way
    """Interface for the adapter that drives an urwid UI over a Twisted terminal protocol."""

    ui = Attribute("")
    terminalProtocol = Attribute("")
    terminal = Attribute("")
    checkers = Attribute("")
    avatar = Attribute("The avatar")

    # zope.interface methods declare no `self`, as above
    def push(data):  # type: ignore[no-untyped-def]  # pylint: disable=no-self-argument
        """Push data."""

    def draw():  # type: ignore[no-untyped-def]  # pylint: disable=no-method-argument
        """Refresh the UI."""


class UrwidUi:
    """Base class building the toplevel widget, palette, screen and main loop for a :class:`UrwidMind`."""

    def __init__(self, urwid_mind: UrwidMind) -> None:
        """Build and run the toplevel widget, palette, screen and main loop for `urwid_mind`.

        :raises RuntimeError: `urwid_mind` has no terminal protocol attached yet.
        """
        self.mind = urwid_mind
        if self.mind.terminalProtocol is None:
            msg = "the UI is built by set_terminalProtocol(), once a terminal protocol is attached"
            raise RuntimeError(msg)
        self.toplevel: urwid.Widget = self.create_urwid_toplevel()
        self.palette: _Palette = self.create_urwid_palette()
        self.screen: TwistedScreen = TwistedScreen(self.mind.terminalProtocol)
        self.loop: urwid.MainLoop = self.create_urwid_mainloop()

    def create_urwid_toplevel(self) -> urwid.Widget:
        """Build the toplevel widget for the UI.

        :raises NotImplementedError: always; subclasses must override this.
        """
        raise NotImplementedError

    def create_urwid_palette(self) -> _Palette:
        """Return the palette for the UI; subclasses may override this."""
        return ()

    def create_urwid_mainloop(self) -> urwid.MainLoop:
        """Create, run and return the urwid main loop driving the toplevel widget."""
        evl = urwid.TwistedEventLoop(manage_reactor=False)
        loop = urwid.MainLoop(
            self.toplevel,
            screen=self.screen,
            event_loop=evl,
            unhandled_input=self.mind.unhandled_key,
            palette=self.palette,
        )
        self.screen.loop = loop
        loop.run()
        return loop


class UnhandledKeyHandler:
    """Dispatch an unhandled urwid key to a ``key_<name>`` method, if one exists."""

    def __init__(self, mind: UrwidMind) -> None:
        """Initialize dispatching unhandled keys to `mind`."""
        self.mind = mind

    def push(self, key: str | tuple[str, int, int, int]) -> None:
        """Dispatch ``key`` to its ``key_<name>`` handler method, if any."""
        if isinstance(key, tuple):
            return None

        f = getattr(self, f"key_{key.replace(' ', '_')}", None)
        if f is None:
            return None

        return f(key)  # type: ignore[no-any-return]

    def key_ctrl_c(self, key: str) -> None:
        """Close the connection when the operator presses Ctrl-C.

        :raises RuntimeError: the UI is not built yet, because ``set_terminalProtocol()`` has not run.
        """
        if self.mind.ui is None or self.mind.terminal is None:
            msg = "the UI is only available after set_terminalProtocol() has run"
            raise RuntimeError(msg)
        self.mind.ui.screen.end_session()
        self.mind.terminal.loseConnection()


@implementer(IUrwidMind)
class UrwidMind(Adapter):
    """Adapt a Twisted conch avatar to drive an urwid UI over its terminal protocol."""

    cred_checkers: typing.ClassVar[list[ICredentialsChecker]] = []
    ui: UrwidUi | None = None

    #: the UI class a subclass builds for each session
    ui_factory: typing.ClassVar[type[UrwidUi]]
    unhandled_key_factory = UnhandledKeyHandler

    def __init__(self, original: Componentized) -> None:
        """Adapt the avatar *original*; the terminal is attached later by :meth:`set_terminalProtocol`."""
        super().__init__(original)
        self.terminalProtocol: UrwidTerminalProtocol | None = None
        # the server protocol that terminalProtocol writes to
        self.terminal: ServerProtocol | None = None
        self.unhandled_key_handler = self.unhandled_key_factory(self)
        self.unhandled_key = self.unhandled_key_handler.push

    @property
    def avatar(self) -> IConchUser:
        """Return the adapted object as an :class:`IConchUser`."""
        return IConchUser(self.original)

    def set_terminalProtocol(self, terminalProtocol: UrwidTerminalProtocol) -> None:
        """Attach the terminal protocol driving this mind, and build its UI.

        :raises RuntimeError: the subclass did not set ``ui_factory``.
        """
        self.terminalProtocol = terminalProtocol
        self.terminal = terminalProtocol.terminal
        try:
            ui_factory = self.ui_factory
        except AttributeError:
            msg = "ui_factory must be set by a subclass"
            raise RuntimeError(msg) from None
        self.ui = ui_factory(self)

    def push(self, data: bytes) -> None:
        """Push data received from the terminal protocol into the UI screen.

        :raises RuntimeError: the UI is not built yet, because :meth:`set_terminalProtocol` has not run.
        """
        if self.ui is None:
            msg = "the UI is only available after set_terminalProtocol() has run"
            raise RuntimeError(msg)
        self.ui.screen.push(data)

    def draw(self) -> None:
        """Refresh the UI.

        :raises RuntimeError: the UI is not built yet, because :meth:`set_terminalProtocol` has not run.
        """
        if self.ui is None:
            msg = "the UI is only available after set_terminalProtocol() has run"
            raise RuntimeError(msg)
        self.ui.loop.draw_screen()


class TwistedScreen(Screen):
    """A Urwid screen which knows about the Twisted terminal protocol that is driving it.

    A Urwid screen is responsible for:

    1. Input
    2. Output

    Input is achieved in normal urwid by passing a list of available readable
    file descriptors to the event loop for polling/selecting etc. In the
    Twisted situation, this is not necessary because Twisted polls the input
    descriptors itself. Urwid allows this by being driven using the main loop
    instance's `process_input` method which is triggered on Twisted protocol's
    standard `dataReceived` method.
    """

    loop: urwid.MainLoop

    def __init__(self, terminalProtocol: UrwidTerminalProtocol) -> None:
        """Initialize driven by `terminalProtocol`, already started since Twisted supplies its own input."""
        # We will need these later
        self.terminalProtocol = terminalProtocol
        self.terminal = terminalProtocol.terminal
        self._data: list[int] = []
        # both set by hook_event_loop() when the main loop starts
        self._urwid_callback: Callable[[_DecodedInput, list[int]], typing.Any] | None = None
        self._evl: urwid.EventLoop | None = None
        super().__init__()
        self.colors = 16
        self.bright_is_bold = True
        self.register_palette_entry(None, "black", "white")
        # Don't need to wait for anything to start
        self._started = True

    def start_session(self) -> None:
        """Turn on the terminal modes this screen uses, once the connection is open.

        The client's terminal then reports each resize in the input, in order with the keys, where it supports
        mode 2048; any other terminal ignores the request, and the SSH window-change request still reports it.
        """
        self._set_in_band_resize(True)

    def end_session(self) -> None:
        """Turn off the terminal modes this screen turned on, before the connection closes."""
        self._set_in_band_resize(False)

    def window_changed(self) -> None:
        """Take the size from the SSH window-change request, which is newer than the size reported in the input."""
        self._reported_cols_rows = None

    # Urwid Screen API

    def get_cols_rows(self) -> tuple[int, int]:
        """Get the size of the terminal as (cols, rows).

        The size the terminal last reported in the input is returned until the next SSH window-change request.
        """
        if self._reported_cols_rows is not None:
            size = self._reported_cols_rows
        else:
            size = self.terminalProtocol.width, self.terminalProtocol.height
        self._last_cols_rows = size
        return size

    def draw_screen(self, size: tuple[int, int], canvas: urwid.Canvas) -> None:
        """Render a canvas to the terminal.

        The canvas contains all the information required to render the Urwid
        UI. The content method returns a list of rows as (attr, cs, text)
        tuples. This very simple implementation iterates each row and simply
        writes it out.
        """
        (_maxcol, _maxrow) = size
        # self.terminal.eraseDisplay()
        lasta = None
        for i, row in enumerate(canvas.content()):
            self.terminal.cursorPosition(0, i)
            for attr, _cs, raw_text in row:
                text = raw_text.decode(urwid.util.get_encoding())
                if attr != lasta:
                    text = f"{self._attr_to_escape(attr)}{text}"
                lasta = attr
                # if cs or attr:
                #    print(cs, attr)
                self.write(text)
        cursor = canvas.get_cursor()
        if cursor is not None:
            self.terminal.cursorPosition(*cursor)

    # XXX from base screen
    def set_mouse_tracking(self, enable: bool = True) -> None:
        """Enable (or disable) mouse tracking.

        After calling this function get_input will include mouse click events along with keystrokes.

        :param enable: whether to enable or disable mouse tracking.
        """
        if enable:
            self.write(escape.MOUSE_TRACKING_ON)
        else:
            self.write(escape.MOUSE_TRACKING_OFF)

    # twisted handles polling, so we don't need the loop to do it, we just
    # push what we get to the loop from dataReceived.
    def hook_event_loop(
        self,
        event_loop: urwid.EventLoop,
        callback: Callable[[_DecodedInput, list[int]], typing.Any],
    ) -> None:
        """Record the event loop and callback; Twisted delivers input through :meth:`push` instead of polling."""
        self._urwid_callback = callback
        self._evl = event_loop

    def unhook_event_loop(self, event_loop: urwid.EventLoop) -> None:
        """Do nothing; Twisted's own polling means there are no hooks to remove."""

    def get_input(self, raw_keys: bool = False) -> _DecodedInput:  # type: ignore[override]
        """Return no input; it isn't clear whether or when the base class actually calls this method.

        The base class overloads this method to return a ``(keys, raw)`` tuple when ``raw_keys`` is True; Twisted
        never uses that path here, so only the ``raw_keys=False`` shape is implemented.

        :param raw_keys: unused; see above.
        """
        return []

    def get_available_raw_input(self) -> list[int]:
        """Return and clear the raw input codes buffered by :meth:`push`."""
        data = self._data
        self._data = []
        return data

    # Twisted driven
    def push(self, data: bytes) -> None:
        """Receive data from Twisted and push it into the urwid main loop.

        We must here:

        1. filter the input data against urwid's input filter.
        2. Calculate escapes and other clever things using urwid's
        `escape.decode_input`.
        3. Pass the calculated keys as a list to the Urwid main loop.
        4. Redraw the screen

        .. note::
            *data* is as large as the peer sends.
            It is decoded in time linear in its size, but the transport should still bound how much one read returns.
        """
        if self._evl is None or self._urwid_callback is None:
            msg = "input arrived before the main loop started"
            raise RuntimeError(msg)
        self._data = list(data)
        self.parse_input(self._evl, self._urwid_callback, self.get_available_raw_input())
        self.loop.draw_screen()

    # Convenience
    def write(self, data: str) -> None:
        """Write *data* to the terminal."""
        self.terminal.write(data)

    # Private
    def _attrspec_to_escape(self, a: urwid.AttrSpec) -> str:
        r"""Convert AttrSpec instance a to an escape sequence for the terminal.

        >>> s = Screen()
        >>> s.set_terminal_properties(colors=256)
        >>> a2e = s._attrspec_to_escape
        >>> a2e(s.AttrSpec("brown", "dark green"))
        '\\x1b[0;33;42m'
        >>> a2e(s.AttrSpec("#fea,underline", "#d0d"))
        '\\x1b[0;38;5;229;4;48;5;164m'
        """
        if a.foreground_high:
            fg = f"38;5;{a.foreground_number:d}"
        elif a.foreground_basic:
            if a.foreground_number > 7:
                if self.bright_is_bold:
                    fg = f"1;{a.foreground_number - 8 + 30:d}"
                else:
                    fg = f"{a.foreground_number - 8 + 90:d}"
            else:
                fg = f"{a.foreground_number + 30:d}"
        else:
            fg = "39"
        st = "1;" * a.bold + "4;" * a.underline + "7;" * a.standout
        if a.background_high:
            bg = f"48;5;{a.background_number:d}"
        elif a.background_basic:
            if a.background_number > 7:
                # this doesn't work on most terminals
                bg = f"{a.background_number - 8 + 100:d}"
            else:
                bg = f"{a.background_number + 40:d}"
        else:
            bg = "49"
        return f"{escape.ESC}[0;{fg};{st}{bg}m"


class UrwidTerminalProtocol(TerminalProtocol):
    """A terminal protocol that knows to proxy input and receive output from Urwid.

    This integrates with the TwistedScreen in a 1:1.
    """

    def __init__(self, urwid_mind: UrwidMind) -> None:
        """Initialize with `urwid_mind` and a default 80x24 terminal size."""
        self.urwid_mind = urwid_mind
        self.width = 80
        self.height = 24

    def connectionMade(self) -> None:
        """Attach this protocol to its mind and size the terminal once the connection opens."""
        self.urwid_mind.set_terminalProtocol(self)
        if self.urwid_mind.ui is None:
            msg = "set_terminalProtocol() did not build the UI"
            raise RuntimeError(msg)
        self.urwid_mind.ui.screen.start_session()
        self.terminalSize(self.width, self.height)

    def terminalSize(self, width: int, height: int) -> None:
        """Resize the terminal.

        :raises RuntimeError: the UI is not built yet, because ``set_terminalProtocol()`` has not run.
        """
        self.width = width
        self.height = height
        if self.urwid_mind.ui is None:
            msg = "the UI is only available after set_terminalProtocol() has run"
            raise RuntimeError(msg)
        self.urwid_mind.ui.screen.window_changed()
        self.urwid_mind.ui.loop.screen_size = None
        self.terminal.eraseDisplay()
        self.urwid_mind.draw()

    def dataReceived(self, data: bytes) -> None:
        """Received data from the connection.

        This overrides the default implementation which parses and passes to
        the keyReceived method. We don't do that here, and must not do that so
        that Urwid can get the right juice (which includes things like mouse
        tracking).

        Instead we just pass the data to the screen instance's dataReceived,
        which handles the proxying to Urwid.
        """
        self.urwid_mind.push(data)


# getHost and getPeer belong to the transport, as for ServerProtocol itself
class UrwidServerProtocol(ServerProtocol):  # pylint: disable=abstract-method
    """A conch server protocol that proxies input straight to the terminal protocol."""

    def dataReceived(self, data: bytes) -> None:
        """Forward received *data* straight to the connected terminal protocol.

        :raises RuntimeError: no terminal protocol is connected.
        """
        if self.terminalProtocol is None:
            msg = "dataReceived needs a connected terminal protocol"
            raise RuntimeError(msg)
        self.terminalProtocol.dataReceived(data)


class UrwidUser(TerminalUser):
    """A terminal user that remembers its avatarId.

    The default implementation doesn't.
    """

    def __init__(self, original: Componentized, avatarId: bytes) -> None:
        """Initialize remembering `avatarId`, unlike the base implementation."""
        super().__init__(original, avatarId)
        self.avatarId = avatarId


class UrwidTerminalSession(TerminalSession):
    """A terminal session that remembers the avatar and chained protocol for later use.

    Also implements the methods for a changed window size and the end of the input, which the base class leaves
    unimplemented.

    Note: This implementation assumes that each SSH connection will only
    request a single shell, which is not an entirely safe assumption, but is
    by far the most common case.
    """

    def __init__(self, original: Componentized) -> None:
        """Adapt the avatar *original*; the protocol is chained when the shell opens."""
        super().__init__(original)
        self.chained_protocol: UrwidServerProtocol | None = None

    def openShell(self, proto: ProcessProtocol) -> None:
        """Open a shell."""
        self.chained_protocol = UrwidServerProtocol(UrwidTerminalProtocol, IUrwidMind(self.original))
        TerminalSessionTransport(proto, self.chained_protocol, IConchUser(self.original), self.width, self.height)

    def windowChanged(self, newWindowSize: tuple[int, int, int, int]) -> None:
        """Handle the window size changing.

        :raises RuntimeError: no terminal protocol is connected.
        """
        (h, w, _x, _y) = newWindowSize
        if self.chained_protocol is None or self.chained_protocol.terminalProtocol is None:
            msg = "terminalSize needs a connected terminal protocol"
            raise RuntimeError(msg)
        self.chained_protocol.terminalProtocol.terminalSize(w, h)

    def eofReceived(self) -> None:
        """Close the session once the client sends no more input."""
        if self.chained_protocol is not None:
            self.chained_protocol.loseConnection()


class UrwidRealm(TerminalRealm):
    """Custom terminal realm class-configured to use our custom Terminal User Terminal Session."""

    def __init__(self, mind_factory: type[UrwidMind]) -> None:
        """Initialize with `mind_factory` used to build the `UrwidMind` for each avatar."""
        super().__init__()
        self.mind_factory = mind_factory

    def _getAvatar(self, avatarId: bytes) -> UrwidUser:
        comp = Componentized()
        user = UrwidUser(comp, avatarId)
        comp.setComponent(IConchUser, user)
        sess = UrwidTerminalSession(comp)
        comp.setComponent(ISession, sess)
        mind = self.mind_factory(comp)
        comp.setComponent(IUrwidMind, mind)
        return user

    def requestAvatar(
        self, avatarId: bytes, mind: object, *interfaces: type
    ) -> tuple[type, UrwidUser, Callable[[], None]]:
        """Build the avatar for ``avatarId``, implementing ``portal.IRealm``.

        :param avatarId: the id of the authenticated user
        :param mind: the client object given by the login request; it is not used
        :param interfaces: the interfaces the avatar is requested to support; only :class:`IConchUser` is offered.
        :returns: the interface, the avatar, and a logout callable that does nothing.
        :raises NotImplementedError: if :class:`IConchUser` isn't among ``interfaces``.
        """
        for i in interfaces:
            if i is IConchUser:
                return (IConchUser, self._getAvatar(avatarId), lambda: None)
        raise NotImplementedError


def create_server_factory(urwid_mind_factory: type[UrwidMind]) -> ConchFactory:
    """Create a server factory with a portal that uses a realm.

    The realm serves a given urwid widget against the checkers provided.
    """
    rlm = UrwidRealm(urwid_mind_factory)
    # zope.interface lacks type stubs, so @implementer-declared interfaces (here, portal.IRealm on TerminalRealm)
    # aren't visible to mypy; UrwidRealm genuinely implements IRealm at runtime.
    ptl = Portal(rlm, urwid_mind_factory.cred_checkers)  # type: ignore[arg-type]
    factory = ConchFactory(ptl)
    # ConchFactory has no host key: generate one for this process, so the example keeps no key file
    host_key = keys.Key(ed25519.Ed25519PrivateKey.generate())
    factory.publicKeys = {b"ssh-ed25519": host_key.public()}
    # twisted annotates privateKeys as holding bytes, but SSHFactory reads Key objects from it
    factory.privateKeys = {b"ssh-ed25519": host_key}  # type: ignore[dict-item]
    return factory


def create_service(urwid_mind_factory: type[UrwidMind], port: int, *args: typing.Any, **kw: typing.Any) -> TCPServer:
    """Create a service for use in tac-ish situations."""
    f = create_server_factory(urwid_mind_factory)
    return TCPServer(port, f, *args, **kw)


def create_application(
    application_name: str, urwid_mind_factory: type[UrwidMind], port: int, *args: typing.Any, **kw: typing.Any
) -> Componentized:
    """Create an application suitable for tac file."""
    application: Componentized = Application(application_name)
    svc = create_service(urwid_mind_factory, port, *args, **kw)
    svc.setServiceParent(application)
    return application
