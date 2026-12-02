from __future__ import annotations

import importlib.util
import selectors
import typing
import unittest
from unittest import mock

import urwid
from tests.vterm.test_threaded_transport import WAIT, Channel, wait_for


class WindowsTest(unittest.TestCase):
    """Test a Terminal without a pty, as on Windows.

    Off Windows the platform is simulated. The module imports nothing POSIX-only,
    so it can run on Windows once tests/vterm is collected there.
    """

    def test_pty_module_loads_without_the_posix_modules(self) -> None:
        """Load the pty module, as on Windows, with fcntl, pty and termios missing."""
        spec = importlib.util.spec_from_file_location("_pty_on_windows", urwid.vterm._pty.__file__)
        self.assertIsNotNone(spec)
        module = importlib.util.module_from_spec(typing.cast("typing.Any", spec))
        with (
            mock.patch("sys.platform", "win32"),
            mock.patch.dict("sys.modules", {"fcntl": None, "pty": None, "termios": None}),
        ):
            typing.cast("typing.Any", spec).loader.exec_module(module)
        self.assertTrue(issubclass(module.PtyTransport, urwid.TerminalTransport))

    def test_terminal_needs_a_transport_and_runs_over_one(self) -> None:
        """Refuse a Terminal without a transport, and run one over a threaded transport."""
        with mock.patch("urwid.vterm._widget.sys.platform", "win32"):
            with self.assertRaises(NotImplementedError):
                urwid.Terminal()
            transport = Channel()
            term = urwid.Terminal(transport=transport, main_loop=mock.create_autospec(urwid.EventLoop, instance=True))
            self.addCleanup(term.terminate)
            term.render((20, 3))
            transport.incoming.put(b"remote")
            with selectors.DefaultSelector() as selector:
                selector.register(transport.fileno(), selectors.EVENT_READ)
                self.assertTrue(selector.select(WAIT))
            term.feed()
            self.assertEqual(b"remote", term.render((20, 3)).text[0].rstrip())
            term.keypress((20, 3), "k")
            wait_for(lambda: b"k" in transport.sent, "the key sent")
