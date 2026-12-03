from __future__ import annotations

import os
import selectors
import sys
import time
import unittest

import urwid
from tests.vterm.test_threaded_transport import WAIT, read_until_eof


@unittest.skipUnless(sys.platform == "win32", "the pseudoconsole exists on Windows only")
class ConPtyWindowsTest(unittest.TestCase):
    """The ConPTY transport with real programs; ``test_conpty`` covers the order of events in a simulation."""

    @classmethod
    def setUpClass(cls) -> None:
        # closing a pseudoconsole changed in build 26100, so a result means something only with the build
        print(f"Windows build {sys.getwindowsversion().build}")  # noqa: T201

    def started(self, code: str, env: dict[str, str] | None = None) -> urwid.ConPtyTransport:
        transport = urwid.ConPtyTransport([sys.executable, "-c", code], env)
        transport.start(80, 24)
        self.addCleanup(transport.close)
        return transport

    def read_until(self, transport: urwid.ConPtyTransport, needle: bytes) -> bytes:
        """Read the output until it holds *needle*, and return it."""
        received = bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(transport.fileno(), selectors.EVENT_READ)
            deadline = time.monotonic() + WAIT
            while needle not in received:
                if time.monotonic() > deadline:
                    raise AssertionError(f"no {needle!r} in {bytes(received)!r}")
                selector.select(WAIT)
                received += transport.read() or b""
        return bytes(received)

    def test_output_and_exit_status(self) -> None:
        """Pass on all the output a program writes before it exits, then end of file, with its exit status."""
        transport = self.started("print('\\n'.join(f'line {n}' for n in range(500))); raise SystemExit(3)")
        self.assertIn(b"line 499", read_until_eof(transport))
        self.assertEqual(3, transport.exit_status)

    @unittest.skipUnless(
        sys.implementation.name == "cpython",
        "the child, this interpreter, has to write through WriteConsoleW: PyPy writes bytes in the console code page",
    )
    def test_unicode_output(self) -> None:
        """Pass on the UTF-8 the pseudoconsole writes for text outside ASCII."""
        transport = self.started("print('\\u2500\\u00e9')")
        self.assertIn("\u2500\u00e9".encode(), read_until_eof(transport))

    def test_environment(self) -> None:
        """Give the program the environment, a character outside the BMP included."""
        env = {**os.environ, "URWID_CONPTY_TEST": "x\U0001f600y"}
        # PyPy reads a character outside the BMP from its environment as an uncombined surrogate pair
        transport = self.started(
            "import os; value = os.environ['URWID_CONPTY_TEST']; "
            "print(ascii(value.encode('utf-16-le', 'surrogatepass').decode('utf-16-le')))",
            env,
        )
        self.assertIn(b"'x\\U0001f600y'", read_until_eof(transport))

    def test_input_and_resize(self) -> None:
        """Send input to the program and resize the pseudoconsole while it runs."""
        transport = self.started("import shutil; input(); print('size', *shutil.get_terminal_size())")
        transport.resize(100, 30)
        self.assertEqual(1, transport.write(b"\r"))
        self.assertIn(b"size 100 30", read_until_eof(transport))
        self.assertEqual(0, transport.exit_status)

    def test_close_ends_a_running_program(self) -> None:
        """End a program that does not exit by itself within the close deadline, and keep its status."""
        transport = self.started("import time; print('ready'); time.sleep(60)")
        self.read_until(transport, b"ready")
        started = time.monotonic()
        transport.close()
        self.assertLess(time.monotonic() - started, 3.0)
        self.assertIsNotNone(transport.exit_status)
