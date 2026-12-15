"""The raw screen and :class:`urwid.MainLoop` run in a thread other than the main thread, on a pseudo-terminal."""

from __future__ import annotations

import collections
import contextlib
import os
import selectors
import signal
import threading
import typing
import unittest
from unittest import mock

import urwid
from tests.display.posix_raw_display.util import IS_WINDOWS

if not IS_WINDOWS:
    import fcntl
    import pty
    import struct
    import termios

    from urwid.display._posix_raw_display import Screen
    from urwid.display._posix_suspend import SuspendOutcome, SuspendRequest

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

    def __init__(
        self,
        test: unittest.TestCase,
        screen: Screen,
        *,
        event_loop: urwid.EventLoop | None = None,
        suspend_key: str | None = None,
    ) -> None:
        """Make the loop; it runs once :meth:`start` is called.

        :param event_loop: the event loop to run on; the default one of :class:`urwid.MainLoop` when None.
        :param suspend_key: a key bound to :meth:`Screen.request_suspend`, as an application binds Ctrl+Z.
        """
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
            unhandled_input=lambda key: (
                screen.request_suspend() if key == suspend_key else self._record(self.keys, key)
            ),
            resized=lambda size: self._record(self.sizes, size),
            resize_delay=0,
            event_loop=event_loop,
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


class _FakeEngine:
    """The main thread of an application whose loop runs in another thread: it claims suspends at its safe points.

    It follows the example of the documentation: the dispatcher publishes the request, then wakes the main thread
    through a pipe its waits select on; the main thread drains the pipe, claims, puts the terminal back, stops the
    process and redirects again.
    """

    def __init__(self, test: unittest.TestCase, order: list[object]) -> None:
        self.order = order
        self.pending: collections.deque[SuspendRequest] = collections.deque()
        self.outcomes: list[SuspendOutcome | None] = []
        self.wake_r, self.wake_w = os.pipe()
        for fd in (self.wake_r, self.wake_w):
            os.set_blocking(fd, False)
            test.addCleanup(os.close, fd)
        self.screen: Screen | None = None

    def dispatch(self, request: SuspendRequest) -> None:
        """Run in the loop's thread, with the screen stopped."""
        if self.screen is None:
            raise RuntimeError("The engine has a screen.")
        self.order.append(("screen stopped", self.screen.started))
        request.add_restart_callback(self.apply_tty_key_policy)
        self.pending.append(request)
        with contextlib.suppress(BlockingIOError):
            os.write(self.wake_w, b"\0")

    def apply_tty_key_policy(self, _request: object = None) -> None:
        """Turn the suspend key off, so Ctrl+Z arrives as a key; also run as a restart callback."""
        if self.screen is None:
            raise RuntimeError("The engine has a screen.")
        self.screen.tty_signal_keys(susp="undefined")
        self.order.append(("key policy applied", self.screen.started))

    def wait_and_claim(self) -> None:
        """Wait for a wake-up as a blocking wait of the engine does, then claim at the safe point."""
        with selectors.DefaultSelector() as selector:
            selector.register(self.wake_r, selectors.EVENT_READ)
            ready = selector.select(_TIMEOUT)
        if not ready:
            raise AssertionError("no suspend was dispatched")
        with contextlib.suppress(BlockingIOError):
            while os.read(self.wake_r, 4096):
                pass
        while self.pending:
            request = self.pending.popleft()
            with request as claimed:
                if claimed:
                    try:
                        self.order.append("descriptors back")
                        request.stop_process()
                        self.order.append(("handler back", signal.getsignal(signal.SIGTSTP) == self.handler))
                    finally:
                        self.order.append("descriptors redirected")
            self.outcomes.append(request.outcome)

    def handler(self, _signum: int, _frame: object) -> None:
        """The application's SIGTSTP handler: only a request to the screen."""
        if self.screen is not None:
            self.screen.request_suspend()


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestSuspendOffMainThread(unittest.TestCase):
    """A suspend of a loop that runs in another thread, handed to an application's main thread to claim."""

    def setUp(self) -> None:
        handlers = {signum: signal.getsignal(signum) for signum in (signal.SIGWINCH, signal.SIGTSTP)}

        def restore() -> None:
            for signum, handler in handlers.items():
                signal.signal(signum, handler)

        self.addCleanup(restore)
        self.order: list[object] = []
        for target in ("os.kill", "os.killpg"):
            patcher = mock.patch(target)
            self.addCleanup(patcher.stop)
            patcher.start()
        patcher = mock.patch("signal.pthread_kill", side_effect=self._record_stop)
        self.addCleanup(patcher.stop)
        patcher.start()

    def _record_stop(self, _thread: int, signum: int) -> None:
        self.order.append(("stop", signum, signal.getsignal(signal.SIGTSTP)))

    def _event_loops(self) -> list[tuple[str, typing.Callable[[], urwid.EventLoop]]]:
        def asyncio_loop() -> urwid.EventLoop:
            import asyncio  # pylint: disable=import-outside-toplevel  # only this case needs it

            loop = asyncio.new_event_loop()
            self.addCleanup(loop.close)
            return urwid.AsyncioEventLoop(loop=loop)

        return [("select", urwid.SelectEventLoop), ("asyncio", asyncio_loop)]

    def test_suspend_is_claimed_in_the_main_thread_and_the_loop_comes_back(self) -> None:
        """The request comes from the application's SIGTSTP handler, or from a Ctrl+Z binding under the key policy.

        Recorded order: screen stopped, descriptors back, the stop with the default disposition, handler back,
        descriptors redirected, key policy applied on the started screen; then the resize after the restart,
        and a key typed after it.
        """
        for loop_name, make_loop in self._event_loops():
            for trigger in ("signal", "ctrl z"):
                with self.subTest(loop=loop_name, trigger=trigger):
                    self.order.clear()
                    self._run_suspend(make_loop(), trigger)

    def _run_suspend(self, event_loop: urwid.EventLoop, trigger: str) -> None:
        terminal = _Pty(self, 20, 5)
        operator_susp = termios.tcgetattr(terminal.input.fileno())[6][termios.VSUSP]
        engine = _FakeEngine(self, self.order)
        screen = Screen(
            input=terminal.input,
            output=terminal.output,
            install_signal_handlers=False,
            suspend_dispatch=engine.dispatch,
        )
        engine.screen = screen
        signal.signal(signal.SIGTSTP, engine.handler)
        run = _ThreadedRun(self, screen, event_loop=event_loop, suspend_key="ctrl z")

        run.start()
        engine.apply_tty_key_policy()
        self.order.clear()
        # the loop reads keys before the suspend
        terminal.type_keys(b"ab")
        run.wait_for(lambda: run.keys == ["a", "b"])
        if trigger == "signal":
            signal.raise_signal(signal.SIGTSTP)
        else:
            terminal.type_keys(b"\x1a")
        engine.wait_and_claim()
        run.wait_for(lambda: len(run.sizes) == 1)
        policy_susp = termios.tcgetattr(terminal.input.fileno())[6][termios.VSUSP]
        terminal.type_keys(b"c")
        run.wait_for(lambda: run.keys == ["a", "b", "c"])
        run.finish()

        self.assertEqual(
            [
                ("screen stopped", False),
                "descriptors back",
                ("stop", signal.SIGTSTP, signal.SIG_DFL),
                ("handler back", True),
                "descriptors redirected",
                ("key policy applied", True),
            ],
            self.order,
        )
        self.assertEqual([SuspendOutcome.SIGNALLED], engine.outcomes)
        self.assertIn(policy_susp, (0, b"\x00"))
        self.assertEqual(operator_susp, termios.tcgetattr(terminal.input.fileno())[6][termios.VSUSP])
