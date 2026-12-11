from __future__ import annotations

import asyncio
import json
import os
import pathlib
import selectors
import sys
import tempfile
import time
import unittest

import urwid
from tests.vterm.test_threaded_transport import WAIT, read_until_eof
from urwid.vterm._keys import KEY_TRANSLATIONS, _xterm_key_sequence
from urwid.vterm._win32_keys import _win32_key_records

#: a child that reads console input records with no VT input mode, so the pseudoconsole translates what it is sent,
#: and writes each key record to the file named by its argument, until it reads "q"; its first line says it is ready
_KEY_RECORD_DUMP = """
import ctypes, json, sys
from ctypes import wintypes

class KeyEvent(ctypes.Structure):
    _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD), ("vk", wintypes.WORD), ("scan", wintypes.WORD),
                ("char", wintypes.WCHAR), ("state", wintypes.DWORD)]

class InputRecord(ctypes.Structure):
    _fields_ = [("type", wintypes.WORD), ("key", KeyEvent)]

kernel32 = ctypes.windll.kernel32
handle = kernel32.GetStdHandle(-10)
kernel32.SetConsoleMode(handle, 0)
print("ready", flush=True)
record, read, events = InputRecord(), wintypes.DWORD(), []
while kernel32.ReadConsoleInputW(handle, ctypes.byref(record), 1, ctypes.byref(read)):
    if record.type != 1:
        continue
    key = record.key
    if key.char == "q":
        break
    # the modifier and enhanced-key bits; the lock bits follow the host's keyboard
    events.append([key.vk, key.scan, ord(key.char), int(bool(key.down)), key.state & 0x11F])
with open(sys.argv[1], "w", encoding="ascii") as dump:
    json.dump(events, dump)
"""


@unittest.skipUnless(sys.platform == "win32", "the pseudoconsole exists on Windows only")
class ConPtyWindowsTest(unittest.TestCase):
    """The ConPTY transport with real programs; ``test_conpty`` covers the order of events in a simulation."""

    @classmethod
    def setUpClass(cls) -> None:
        # closing a pseudoconsole changed in build 26100, so a result means something only with the build
        print(f"Windows build {sys.getwindowsversion().build}")  # noqa: T201

    def started(
        self,
        code: str,
        env: dict[str, str] | None = None,
        *,
        args: tuple[str, ...] = (),
    ) -> urwid.ConPtyTransport:
        transport = urwid.ConPtyTransport([sys.executable, "-c", code, *args], env)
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

    def test_terminal_on_event_loops(self) -> None:
        """Run a program in a Terminal watched by each event loop that can watch the transport, and read it to the end.

        The transport's descriptor is a socket. The default asyncio loop on Windows, the proactor, cannot watch one,
        so the asyncio case runs on a selector loop.
        """

        def select_loop() -> urwid.EventLoop:
            return urwid.SelectEventLoop()

        def asyncio_selector_loop() -> urwid.EventLoop:
            loop = asyncio.SelectorEventLoop()
            self.addCleanup(loop.close)
            return urwid.AsyncioEventLoop(loop=loop)

        def closed(_term: urwid.Terminal) -> None:
            raise urwid.ExitMainLoop

        def no_end(*_args: object) -> None:
            raise AssertionError("the program's output did not end")

        for make_loop in (select_loop, asyncio_selector_loop):
            with self.subTest(event_loop=make_loop.__name__):
                event_loop = make_loop()
                term = urwid.Terminal(
                    [sys.executable, "-c", "print('\\n'.join(f'line {n}' for n in range(200)))"],
                    main_loop=event_loop,
                )
                self.addCleanup(term.terminate)
                urwid.connect_signal(term, "closed", closed)
                term.render((80, 24))
                guard = event_loop.alarm(WAIT, no_end)
                event_loop.run()
                event_loop.remove_alarm(guard)
                self.assertTrue(term.terminated)
                rows = [row.decode().rstrip() for row in term.render((80, 24)).text]
                self.assertIn("line 199", rows)

    def test_win32_input_records_match_the_xterm_keys(self) -> None:
        """Give a program the same key records for a key sent as win32 input records as for its xterm form.

        The pseudoconsole's own translation of the xterm form is the reference for the keys xterm can carry.
        The xterm forms go first, because after the first record the pseudoconsole reads CSI 1 ; m R as a cursor
        position report rather than as F3.
        """
        keys = (
            "up",
            "ctrl home",
            "shift end",
            "page down",
            "delete",
            "f1",
            "meta f4",
            "shift f5",
            "ctrl f12",
            "enter",
            "tab",
        )
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        dump = pathlib.Path(directory.name) / "records.json"
        transport = self.started(_KEY_RECORD_DUMP, args=(str(dump),))
        self.read_until(transport, b"ready")
        for key in keys:
            transport.write((_xterm_key_sequence(key, cursor_keys_application=False) or KEY_TRANSLATIONS[key]).encode())
        for key in keys:
            transport.write(_win32_key_records(key, None).encode())  # type: ignore[union-attr]
        transport.write(b"q")
        read_until_eof(transport)
        # the pseudoconsole wraps a modified key of the xterm form in presses of Shift, Ctrl and Alt of its own
        events = [event for event in json.loads(dump.read_text(encoding="ascii")) if event[0] not in {0x10, 0x11, 0x12}]
        self.assertEqual(len(events), 4 * len(keys), events)
        self.assertEqual(events[: 2 * len(keys)], events[2 * len(keys) :])
