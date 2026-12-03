from __future__ import annotations

import sys
import threading
import time
import typing
import unittest
from unittest import mock

import urwid
from tests.vterm.test_threaded_transport import WAIT, read_until_eof, wait_for
from urwid.vterm import _conpty

if typing.TYPE_CHECKING:
    import ctypes
    from collections.abc import Callable, Sequence

#: the exit code of a console program ended by its pseudoconsole's close, STATUS_CONTROL_C_EXIT
CLOSED_EXIT_CODE = 0xC000013A
PSEUDO_CONSOLE = 7777


class FakeConsoleApi:
    """The functions of ``urwid.vterm._conpty_api``, simulating a pseudoconsole with one program.

    As measured on Windows build 26300: the output pipe ends only when the pseudoconsole is closed, also after the
    program exited, and the close ends a program that does not ignore ``CTRL_CLOSE_EVENT``.
    A cancel ends only a read in progress. Every wait fails the test after ``WAIT`` seconds instead of hanging.
    """

    def __init__(self, *, ignores_close: bool = False) -> None:
        self.ignores_close = ignores_close
        self.lock = threading.Condition()
        self.open_handles: set[int] = set()
        self._next_handle = 100
        self.events: dict[int, bool] = {}
        self.process: int | None = None
        self.exit: int | None = None
        self.terminated = False
        self.output = bytearray()
        self.output_ended = False
        self.reading: set[int] = set()
        self.cancelled: set[int] = set()
        self.input_closed = False
        self.written = bytearray()
        self.sizes: list[tuple[int, int]] = []
        self.pseudo_console_open = False
        self.pseudo_console_closes = 0
        self.started: tuple[str, str | None] | None = None
        self.create_process_error: OSError | None = None

    # the functions of the bindings

    def _new_handle(self) -> int:
        with self.lock:
            handle = self._next_handle
            self._next_handle += 1
            self.open_handles.add(handle)
            return handle

    def close_handle(self, handle: int) -> None:
        with self.lock:
            if handle not in self.open_handles:
                raise OSError(6, f"handle {handle} is not open")
            self.open_handles.remove(handle)
            self.events.pop(handle, None)

    def create_pipe(self) -> tuple[int, int]:
        return self._new_handle(), self._new_handle()

    def create_pseudo_console(self, width: int, height: int, input_handle: int, output_handle: int) -> int:
        assert {input_handle, output_handle} <= self.open_handles
        self.sizes.append((width, height))
        self.pseudo_console_open = True
        return PSEUDO_CONSOLE

    def resize_pseudo_console(self, pseudo_console: int, width: int, height: int) -> None:
        assert pseudo_console == PSEUDO_CONSOLE
        assert self.pseudo_console_open, "resized after the close"
        self.sizes.append((width, height))

    def close_pseudo_console(self, pseudo_console: int) -> None:
        assert pseudo_console == PSEUDO_CONSOLE
        with self.lock:
            self.pseudo_console_closes += 1
            self.pseudo_console_open = False
            if self.exit is None and not self.ignores_close:
                self.exit = CLOSED_EXIT_CODE
            self.output_ended = True
            self.input_closed = True
            self.lock.notify_all()

    def create_process(self, command_line: str, environment: str | None, pseudo_console: int) -> int:
        assert pseudo_console == PSEUDO_CONSOLE
        if self.create_process_error is not None:
            raise self.create_process_error
        self.started = (command_line, environment)
        self.process = self._new_handle()
        return self.process

    def read(self, handle: int, buffer: ctypes.Array[ctypes.c_char]) -> bytes:
        with self.lock:
            self.reading.add(handle)
            try:
                if not self.lock.wait_for(
                    lambda: self.output or self.output_ended or handle in self.cancelled,
                    WAIT,
                ):
                    raise AssertionError("read() waited without end")
            finally:
                self.reading.discard(handle)
            if handle in self.cancelled:
                self.cancelled.discard(handle)
                return b""
            data = bytes(self.output[: len(buffer)])
            del self.output[: len(data)]
            return data

    def write(self, handle: int, data: bytes) -> int:
        assert handle in self.open_handles
        with self.lock:
            if self.input_closed:
                raise BrokenPipeError(232, "the pipe is being closed")
            self.written += data
            return len(data)

    def cancel_io(self, handle: int) -> None:
        with self.lock:
            if handle in self.reading:
                self.cancelled.add(handle)
                self.lock.notify_all()

    def create_event(self) -> int:
        handle = self._new_handle()
        self.events[handle] = False
        return handle

    def set_event(self, event: int) -> None:
        with self.lock:
            if event not in self.events:
                raise OSError(6, f"event {event} is not open")
            self.events[event] = True
            self.lock.notify_all()

    def _signalled(self, handle: int) -> bool:
        if handle == self.process:
            return self.exit is not None
        return self.events[handle]

    def wait(self, handle: int, timeout: float | None) -> bool:
        with self.lock:
            return self.lock.wait_for(lambda: self._signalled(handle), WAIT if timeout is None else timeout)

    def wait_any(self, handles: Sequence[int]) -> int:
        with self.lock:
            if not self.lock.wait_for(lambda: any(self._signalled(handle) for handle in handles), WAIT):
                raise AssertionError("wait_any() waited without end")
            return next(index for index, handle in enumerate(handles) if self._signalled(handle))

    def exit_code(self, process: int) -> int:
        assert process == self.process
        assert self.exit is not None, "the exit code of a running program"
        return self.exit

    def terminate(self, process: int) -> None:
        assert process == self.process
        with self.lock:
            if self.exit is None:
                self.exit = 1
                self.terminated = True
            self.lock.notify_all()

    # what the program does

    def program_writes(self, data: bytes) -> None:
        with self.lock:
            self.output += data
            self.lock.notify_all()

    def program_exits(self, code: int) -> None:
        with self.lock:
            self.exit = code
            self.lock.notify_all()

    def output_ends(self) -> None:
        """End the output pipe while the program runs, as when the pseudoconsole fails."""
        with self.lock:
            self.output_ended = True
            self.lock.notify_all()


class ConPtyTransportTest(unittest.TestCase):
    """The ConPTY transport against a simulated pseudoconsole; ``test_conpty_windows`` runs the real one."""

    def transport(self, fake: FakeConsoleApi | None = None, **kwargs: typing.Any) -> urwid.ConPtyTransport:
        with mock.patch.object(_conpty, "_api", return_value=fake or FakeConsoleApi()):
            transport = urwid.ConPtyTransport(**kwargs)
        self.addCleanup(transport.close)
        return transport

    def started(self, fake: FakeConsoleApi, **kwargs: typing.Any) -> urwid.ConPtyTransport:
        transport = self.transport(fake, **kwargs)
        transport.start(80, 24)
        return transport

    def assert_released(self, fake: FakeConsoleApi, transport: urwid.ConPtyTransport) -> None:
        """Check that the session ended cleanly: one close of the pseudoconsole, and every handle closed."""
        transport.close()
        wait_for(lambda: not fake.open_handles, f"the handles {fake.open_handles} to be closed")
        # the close runs on a thread of its own, which close() does not wait for
        wait_for(lambda: fake.pseudo_console_closes > 0, "the pseudoconsole to be closed")
        self.assertEqual(1, fake.pseudo_console_closes)

    def test_output_then_status_then_end_of_file(self) -> None:
        """Pass the output on, and read end of file only once the exit status is set."""
        fake = FakeConsoleApi()
        transport = self.started(fake)
        fake.program_writes(b"last words")
        fake.program_exits(3)
        self.assertEqual(b"last words", read_until_eof(transport))
        self.assertEqual(3, transport.exit_status)
        self.assert_released(fake, transport)

    def test_output_ending_first_ends_the_program(self) -> None:
        """End the program when the output ends while it runs, and read end of file after its status."""
        for ignores_close, status in ((False, CLOSED_EXIT_CODE), (True, 1)):
            with self.subTest(ignores_close=ignores_close):
                fake = FakeConsoleApi(ignores_close=ignores_close)
                transport = self.started(fake)
                fake.output_ends()
                self.assertEqual(b"", read_until_eof(transport))
                self.assertEqual(status, transport.exit_status)
                self.assertEqual(ignores_close, fake.terminated)
                self.assert_released(fake, transport)

    def test_close_ends_the_program(self) -> None:
        """Close the pseudoconsole on close(), and end a program that ignores it by force, within the deadline."""
        for ignores_close, status in ((False, CLOSED_EXIT_CODE), (True, 1)):
            with self.subTest(ignores_close=ignores_close):
                fake = FakeConsoleApi(ignores_close=ignores_close)
                transport = self.started(fake)
                started = time.monotonic()
                transport.close()
                self.assertLess(time.monotonic() - started, 2.0)
                self.assertEqual(status, transport.exit_status)
                self.assertEqual(ignores_close, fake.terminated)
                self.assert_released(fake, transport)

    def test_pseudo_console_closed_once(self) -> None:
        """Close the pseudoconsole once when the program's exit and close() come in either order."""
        orders: dict[str, Callable[[FakeConsoleApi, urwid.ConPtyTransport], None]] = {
            "exit first": lambda fake, transport: (fake.program_exits(0), transport.close()),
            "close first": lambda fake, transport: (transport.close(), fake.program_exits(0)),
        }
        for name, run in orders.items():
            with self.subTest(name):
                fake = FakeConsoleApi()
                transport = self.started(fake)
                run(fake, transport)
                self.assert_released(fake, transport)

    def test_input_and_sizes_reach_the_pseudo_console(self) -> None:
        """Write the input to the pseudoconsole's input pipe and the sizes to the pseudoconsole."""
        fake = FakeConsoleApi()
        transport = self.started(fake)
        self.assertEqual([(80, 24)], fake.sizes)
        self.assertEqual(4, transport.write(b"dir\r"))
        transport.resize(100, 30)
        wait_for(lambda: fake.sizes == [(80, 24), (100, 30)], "the size")
        self.assertEqual(b"dir\r", bytes(fake.written))

    def test_input_after_the_pseudo_console_closed(self) -> None:
        """Raise InputClosedError once the pseudoconsole takes no more input."""
        fake = FakeConsoleApi()
        fake.input_closed = True
        transport = self.started(fake)
        transport.write(b"lost")

        def refused() -> bool:
            try:
                transport.write(b"x")
            except urwid.vterm.InputClosedError:
                return True
            return False

        wait_for(refused, "InputClosedError")

    def test_failed_start_releases_everything(self) -> None:
        """Release the pipes, the event and the pseudoconsole when the program cannot start, and raise the error."""
        fake = FakeConsoleApi()
        fake.create_process_error = FileNotFoundError(2, "no such program")
        transport = self.transport(fake)
        with self.assertRaises(FileNotFoundError):
            transport.start(80, 24)
        self.assertEqual(set(), fake.open_handles)
        self.assertEqual(1, fake.pseudo_console_closes)

    def test_failed_thread_start_releases_everything(self) -> None:
        """End the program and release every handle once when the coordinator thread cannot start."""
        fake = FakeConsoleApi()
        transport = self.transport(fake)
        with (
            mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("can't start new thread")),
            self.assertRaises(RuntimeError),
        ):
            transport.start(80, 24)
        self.assertIsNotNone(fake.exit, "the program still runs")
        self.assertEqual(1, fake.pseudo_console_closes)
        self.assertEqual(set(), fake.open_handles)
        # close() finds nothing left to close; a handle closed twice would raise in the fake
        transport.close()

    def test_closed_before_start(self) -> None:
        """Refuse to start after close(), creating nothing."""
        fake = FakeConsoleApi()
        transport = self.transport(fake)
        transport.close()
        with self.assertRaises(urwid.vterm.TransportClosedError):
            transport.start(80, 24)
        self.assertEqual(set(), fake.open_handles)

    def test_command_and_environment(self) -> None:
        """Start the command line and the environment block made of *command* and *env*."""
        fake = FakeConsoleApi()
        self.started(fake, command=["prog", "an argument"], env={"b": "2", "A": "1"})
        self.assertEqual(('prog "an argument"', "A=1\0b=2\0\0"), fake.started)

    @unittest.skipIf(sys.platform == "win32", "the pseudoconsole exists on Windows")
    def test_refused_outside_windows(self) -> None:
        """Raise NotImplementedError outside Windows."""
        with self.assertRaises(NotImplementedError):
            urwid.ConPtyTransport()


class CommandLineTest(unittest.TestCase):
    def test_command_line(self) -> None:
        """Quote each argument as the Microsoft C runtime splits a command line, and take a string as it is."""
        cases = (
            (["a", "b c", ""], 'a "b c" ""'),
            (['say "hi"'], '"say \\"hi\\""'),
            (["c:\\x y\\"], '"c:\\x y\\\\"'),
            (["a\\\\b"], "a\\\\b"),
            (['a\\"b'], '"a\\\\\\"b"'),
            ([b"bytes"], "bytes"),
            ("as it is", "as it is"),
        )
        for command, expected in cases:
            with self.subTest(command=command):
                self.assertEqual(expected, _conpty.command_line(command))

    def test_default_and_empty_command(self) -> None:
        """Run COMSPEC for no command, and refuse an empty one."""
        with mock.patch.dict("os.environ", {"COMSPEC": "C:\\cmd.exe"}):
            self.assertEqual("C:\\cmd.exe", _conpty.command_line(None))
        with self.assertRaises(ValueError):
            _conpty.command_line([])

    def test_environment_block(self) -> None:
        """Sort the variables by name regardless of case, end each with a NUL and the block with one more."""
        self.assertEqual("=C:=C:\\\0a=1\0B=2\0\0", _conpty.environment_block({"B": "2", "a": "1", "=C:": "C:\\"}))
        self.assertEqual("\0\0", _conpty.environment_block({}))
        for env in ({"": "x"}, {"A=B": "x"}, {"A": "x\0y"}):
            with self.subTest(env=env), self.assertRaises(ValueError):
                _conpty.environment_block(env)


class TerminalOnPseudoConsoleTest(unittest.TestCase):
    """A Terminal whose child runs on a pseudoconsole, with Windows simulated off Windows."""

    def test_terminal_type(self) -> None:
        """Default to the conpty type on a pseudoconsole, and refuse the linux type and a non-UTF-8 encoding there."""
        fake = FakeConsoleApi()
        with mock.patch.object(_conpty, "_api", return_value=fake):
            transport = urwid.ConPtyTransport()
        self.assertEqual("conpty", urwid.Terminal(transport=transport).term_type)
        self.assertEqual("xterm-256color", urwid.Terminal(transport=transport, term="xterm-256color").term_type)
        with self.assertRaises(ValueError):
            urwid.Terminal(transport=transport, term="linux")
        self.assertEqual("UTF8", urwid.Terminal(transport=transport, encoding="UTF8").encoding)
        # utf-8-sig would put a byte order mark before every key
        for encoding in ("cp1252", "utf-8-sig"):
            with self.subTest(encoding=encoding), self.assertRaises(ValueError):
                urwid.Terminal(transport=transport, encoding=encoding)
        with mock.patch("urwid.vterm._widget.sys.platform", "win32"):
            self.assertEqual("conpty", urwid.Terminal().term_type)
            with self.assertRaises(ValueError):
                urwid.Terminal(term="linux")
            with self.assertRaises(ValueError):
                urwid.Terminal(lambda: None)
            with self.assertRaises(ValueError):
                urwid.Terminal(encoding="cp1252")

    def test_child_starts_on_a_pseudo_console(self) -> None:
        """Start the command on a pseudoconsole, COMSPEC by default, and show its output."""
        fake = FakeConsoleApi()
        with mock.patch("urwid.vterm._widget.sys.platform", "win32"):
            term = urwid.Terminal(env={"COMSPEC": "cmd.exe"}, main_loop=mock.Mock(spec=urwid.SelectEventLoop))
        self.addCleanup(term.terminate)
        with (
            mock.patch("urwid.vterm._session.sys.platform", "win32"),
            mock.patch.object(_conpty, "_api", return_value=fake),
        ):
            term.spawn()
        self.assertEqual(("cmd.exe", "COMSPEC=cmd.exe\0\0"), fake.started)
        self.assertIsNone(term.pid)
        fake.program_writes(b"C:\\>")
        wait_for(lambda: not fake.output, "the output to be read")
        deadline = time.monotonic() + WAIT
        while b"C:\\>" not in term.render((20, 3)).text[0] and time.monotonic() < deadline:
            term.feed()
        self.assertEqual(b"C:\\>", term.render((20, 3)).text[0].rstrip())
        term.terminate()
        self.assertEqual(CLOSED_EXIT_CODE, term.exit_status)
        self.assertEqual(1, fake.pseudo_console_closes)
