"""The raw screen and :class:`urwid.MainLoop` run in a thread other than the main thread, on a pseudo-terminal."""

from __future__ import annotations

import os
import signal
import threading
import typing
import unittest

import urwid
from tests.display.posix_raw_display.util import IS_WINDOWS

if not IS_WINDOWS:
    import fcntl
    import pty
    import struct
    import termios

    from urwid.display._posix_raw_display import Screen

# seconds a test waits for the loop thread before it fails, so a regression fails the run instead of hanging it
_TIMEOUT = 10.0


class _Pty:
    """A pseudo-terminal: the screen reads and writes its slave end, a thread collects what reaches the master end."""

    def __init__(self, test: unittest.TestCase, cols: int, rows: int) -> None:
        self.master, slave = pty.openpty()
        self.set_size(cols, rows, fd=slave)
        self.input = os.fdopen(slave, "rb", buffering=0)
        self.output = os.fdopen(os.dup(slave), "w", encoding="utf-8")
        self._written = bytearray()
        self._collector = threading.Thread(target=self._collect, daemon=True)
        self._collector.start()
        test.addCleanup(self.close)

    def _collect(self) -> None:
        """Read the master end until every slave descriptor is closed, so the screen's writes never block."""
        while True:
            try:
                chunk = os.read(self.master, 4096)
            except OSError:  # EIO once the slave end is closed
                return
            if not chunk:
                return
            self._written.extend(chunk)

    def set_size(self, cols: int, rows: int, *, fd: int | None = None) -> None:
        """Set the size the terminal reports, as a terminal emulator does when its window is resized."""
        fcntl.ioctl(self.master if fd is None else fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def type_keys(self, keys: bytes) -> None:
        """Send *keys* as typed on the terminal."""
        os.write(self.master, keys)

    def written(self) -> bytes:
        """Return everything the screen wrote, once the slave end is closed."""
        self.input.close()
        self.output.close()
        self._collector.join(_TIMEOUT)
        return bytes(self._written)

    def close(self) -> None:
        for file in (self.input, self.output):
            file.close()
        self._collector.join(_TIMEOUT)
        os.close(self.master)


class _ThreadedRun:
    """A :class:`urwid.MainLoop` run in its own thread, recording the keys it does not handle."""

    def __init__(self, test: unittest.TestCase, screen: Screen) -> None:
        self.keys: list[str] = []
        self.sizes: list[tuple[int, int]] = []
        # notified when a key or a size is recorded
        self._recorded = threading.Condition()
        self.started = threading.Event()
        self.error: BaseException | None = None
        self._test = test
        self.loop = urwid.MainLoop(
            urwid.SolidFill(),
            screen=screen,
            handle_mouse=False,
            unhandled_input=lambda key: self._record(self.keys, key),
            resized=lambda size: self._record(self.sizes, size),
            resize_delay=0,
        )
        self.loop.set_alarm_in(0, lambda *_args: self.started.set())
        # a guard: the loop ends on its own when a test never gets to end it
        self.loop.set_alarm_in(_TIMEOUT, self._exit)
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _record(self, records: list[typing.Any], record: object) -> None:
        with self._recorded:
            records.append(record)
            self._recorded.notify_all()

    def wait_for(self, predicate: typing.Callable[[], bool]) -> None:
        """Wait until *predicate* is true of the recorded keys and sizes."""
        with self._recorded:
            self._test.assertTrue(self._recorded.wait_for(predicate, _TIMEOUT), "the loop did not get there")

    @staticmethod
    def _exit(*_args: object) -> typing.NoReturn:
        raise urwid.ExitMainLoop

    def _run(self) -> None:
        try:
            self.loop.run()
        except BaseException as exc:  # noqa: BLE001  # reported by finish() in the test's thread
            self.error = exc
            self.started.set()

    def start(self) -> None:
        """Run the loop in its thread and wait until it has started."""
        self.thread.start()
        self._test.assertTrue(self.started.wait(_TIMEOUT), "the loop did not start")
        if self.error is not None:
            raise self.error

    def finish(self) -> None:
        """End the loop from the test's thread and wait for its thread to end."""
        self.loop.call_from_thread(self._exit)
        self.thread.join(_TIMEOUT)
        self._test.assertFalse(self.thread.is_alive(), "the loop did not stop")
        if self.error is not None:
            raise self.error


class _NoSignalHandlersScreen(Screen if not IS_WINDOWS else object):  # type: ignore[misc]
    """A screen that installs no signal handler, through the overrides the methods document for threaded use."""

    def signal_init(self) -> None:
        """Install nothing: the application handles the signals in its main thread."""

    def signal_restore(self) -> None:
        """Restore nothing: :meth:`signal_init` installed nothing."""


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestOffMainThread(unittest.TestCase):
    """A raw screen started in a thread other than the main thread."""

    def setUp(self) -> None:
        """Check after each test that the signal handlers of the process are the ones it had before."""
        handlers = {signum: signal.getsignal(signum) for signum in (signal.SIGWINCH, signal.SIGTSTP)}
        self.addCleanup(lambda: self.assertEqual(handlers, {s: signal.getsignal(s) for s in handlers}))

    def test_overridden_signal_methods_run_the_loop_off_the_main_thread(self) -> None:
        """A screen whose signal_init() and signal_restore() do nothing runs a MainLoop in another thread.

        Keys typed on the terminal arrive, and call_from_thread() reaches the loop from the main thread.
        """
        terminal = _Pty(self, 20, 5)
        run = _ThreadedRun(self, _NoSignalHandlersScreen(input=terminal.input, output=terminal.output))

        run.start()
        terminal.type_keys(b"xy")
        run.wait_for(lambda: run.keys == ["x", "y"])
        run.finish()

        self.assertEqual(["x", "y"], run.keys)

    def test_start_off_the_main_thread_fails_before_writing(self) -> None:
        """Without the keyword, a start in another thread raises ValueError and leaves the terminal as it was."""
        terminal = _Pty(self, 20, 5)
        screen = Screen(input=terminal.input, output=terminal.output)
        settings = termios.tcgetattr(terminal.input.fileno())
        errors: list[BaseException] = []

        def start() -> None:
            try:
                screen.start()
            except BaseException as exc:  # noqa: BLE001  # checked in the test's thread
                errors.append(exc)

        thread = threading.Thread(target=start)
        thread.start()
        thread.join(_TIMEOUT)

        self.assertEqual([ValueError], [type(error) for error in errors])
        self.assertFalse(screen.started)
        self.assertEqual(settings, termios.tcgetattr(terminal.input.fileno()))
        self.assertEqual(b"", terminal.written())

    def test_screen_without_signal_handlers_runs_off_the_main_thread_and_follows_resizes(self) -> None:
        """With install_signal_handlers=False the loop runs in another thread, and notify_resize() reports a resize."""
        terminal = _Pty(self, 20, 5)
        screen = Screen(input=terminal.input, output=terminal.output, install_signal_handlers=False)
        run = _ThreadedRun(self, screen)

        run.start()
        terminal.type_keys(b"x")
        run.wait_for(lambda: run.keys == ["x"])
        terminal.set_size(30, 7)
        screen.notify_resize()
        run.wait_for(lambda: run.sizes == [(30, 7)])
        run.finish()
