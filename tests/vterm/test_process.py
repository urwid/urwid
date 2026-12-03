from __future__ import annotations

import contextlib
import errno
import gc
import itertools
import os
import signal
import struct
import sys
import threading
import typing
import unittest
import weakref
from unittest import mock

import urwid
import urwid.ansi_parser
import urwid.vterm
from tests.util import NonExternalLoopScreen, external_loop, pipe_terminal
from tests.vterm.util import FAKE_MASTER_FD, FAKE_PID, IS_WINDOWS, TermTestBase, forbidden

try:
    import fcntl
    import pty
    import termios
except ImportError:  # Windows, where the tests that use them skip themselves
    fcntl = pty = termios = None  # type: ignore[assignment]

if typing.TYPE_CHECKING:
    from collections.abc import Callable

IS_CPYTHON = sys.implementation.name == "cpython"


class _ChildExit(BaseException):
    """Raised by the patched ``os._exit``, so the forked-child branch ends without ending the test process."""


class _HandlerError(BaseException):
    """Stand for an exception from a Python signal handler the child inherited.

    It is none of the exceptions fork_child() reports as a failed start.
    """


class TermProcessTest(TermTestBase):
    def test_terminate_reaps_the_child(self) -> None:
        """Send the next signal only while the child runs, never wait for it without a timeout, and keep its status.

        A child that may not be signalled gets only the hangup from closing the master.
        """
        for label, child, sent, reaped, exit_status in (
            (
                "child exiting on SIGTERM",
                {"exit_signal": signal.SIGTERM},
                [signal.SIGHUP, signal.SIGCONT, signal.SIGINT, signal.SIGTERM],
                True,
                -signal.SIGTERM,
            ),
            (
                "child ending only on SIGKILL",
                {"exit_signal": signal.SIGUSR1},
                [signal.SIGHUP, signal.SIGCONT, signal.SIGINT, signal.SIGTERM, signal.SIGKILL],
                True,
                -signal.SIGKILL,
            ),
            ("child exited with status 3", {"exited": True, "wait_status": 3 << 8}, [signal.SIGHUP], True, 3),
            ("child reaped by someone else already", {"reaped": True}, [], True, None),
            ("child reaped as soon as it exits", {"reaped_on_exit": True}, [signal.SIGHUP], True, None),
            ("setuid child exiting on the hangup", {"signals_allowed": False}, [], True, -signal.SIGHUP),
            (
                "setuid child ignoring the hangup",
                {"signals_allowed": False, "exit_signal": signal.SIGTERM},
                [],
                False,
                None,
            ),
        ):
            with self.subTest(label):
                self.restart()
                for name, value in child.items():
                    setattr(self.pty, name, value)
                with (
                    mock.patch("urwid.vterm._pty.time.monotonic", side_effect=itertools.count(step=0.05)),
                    mock.patch("urwid.vterm._pty.time.sleep"),
                    # the reaper thread is only for a child that SIGKILL does not end in time
                    mock.patch("urwid.vterm._pty.threading.Thread", side_effect=forbidden("threading.Thread")),
                ):
                    self.term.terminate()
                self.assertEqual(self.pty.signals_sent, sent)
                self.assertEqual(self.pty.reaped, reaped)
                self.assertEqual(self.term.exit_status, exit_status)
                self.assertTrue(self.pty.closed)

    def test_child_surviving_sigkill_is_reaped_by_a_thread(self) -> None:
        """Return from terminate() when SIGKILL does not end the child in time, and reap it in a daemon thread.

        The thread sets the exit status when the child exits, and takes a child reaped elsewhere as gone.
        It does not keep the widget alive while it waits.
        """
        real_thread = threading.Thread
        for label, wait_result, exit_status, free_widget in (
            ("child exiting later", (FAKE_PID, signal.SIGKILL), -signal.SIGKILL, False),
            ("child reaped elsewhere", ChildProcessError(errno.ECHILD, "No child processes"), None, False),
            ("widget freed while the thread waits", (FAKE_PID, signal.SIGKILL), None, True),
        ):
            if free_widget and not IS_CPYTHON:
                continue  # relies on reference counting to free the terminal at once
            with self.subTest(label):
                self.restart()
                exited = threading.Event()
                threads: list[threading.Thread] = []

                def waitpid(_pid: int, options: int, result: object = wait_result) -> tuple[int, int]:
                    if options & os.WNOHANG:
                        return 0, 0
                    if not exited.wait(5):
                        msg = "the blocking wait was not released"
                        raise AssertionError(msg)
                    if isinstance(result, BaseException):
                        raise result
                    return typing.cast("tuple[int, int]", result)

                def thread(*, target: Callable[[], object], name: str, daemon: bool) -> threading.Thread:
                    threads.append(real_thread(target=target, name=name, daemon=daemon))
                    return threads[-1]

                with (
                    mock.patch("urwid.vterm._pty.os.waitpid", side_effect=waitpid),
                    mock.patch("urwid.vterm._pty.time.monotonic", side_effect=itertools.count(step=0.05)),
                    mock.patch("urwid.vterm._pty.time.sleep"),
                    mock.patch("urwid.vterm._pty.threading.Thread", side_effect=thread),
                    mock.patch("threading.excepthook") as excepthook,
                ):
                    self.term.terminate()
                    self.assertEqual(self.pty.signals_sent[-1], signal.SIGKILL)
                    self.assertTrue(self.pty.closed)
                    self.assertIsNone(self.term.exit_status)
                    self.assertEqual(1, len(threads))
                    self.assertTrue(threads[0].daemon)
                    if free_widget:
                        ref = weakref.ref(self.term)
                        self.event_loop.reset_mock()  # its record of watch_file() holds the terminal's feed()
                        self.term = urwid.Terminal(["/bin/false"], main_loop=self.event_loop)
                        gc.collect()
                        self.assertIsNone(ref())
                    exited.set()
                    threads[0].join(5)

                self.assertFalse(threads[0].is_alive())
                excepthook.assert_not_called()
                if not free_widget:
                    self.assertEqual(self.term.exit_status, exit_status)

    def test_failed_start_is_undone(self) -> None:
        """Undo a start that fails at any step, from a focused render or from a key, and raise the error of that step.

        A start that fails in the transport, before or after the child starts, leaves the widget not started,
        and the next render starts it.
        A failure after the start ends the child without a ``"closed"`` signal, and the widget renders as terminated.
        An error of the cleanup is logged instead of raised.
        """
        failure = OSError(errno.EIO, "injected failure")

        def close_failing(fd: int) -> None:
            self.pty.close(fd)
            raise OSError(errno.EBADF, "injected failure of close")

        def watch_failing() -> contextlib.AbstractContextManager[object]:
            return mock.patch.object(self.event_loop, "watch_file", side_effect=failure)

        for label, patches, child_started, logged in (
            ("start", lambda: [mock.patch("urwid.vterm._pty.start_child", side_effect=failure)], False, False),
            (
                "master made non-blocking",
                lambda: [mock.patch("urwid.vterm._pty.fcntl.fcntl", side_effect=failure)],
                False,
                False,
            ),
            ("canvas", lambda: [mock.patch("urwid.vterm._view.TermCanvas", side_effect=failure)], True, False),
            ("watch", lambda: [watch_failing()], True, False),
            (
                "watch, then the resize of the rollback",
                lambda: [watch_failing(), mock.patch("urwid.vterm._pty.fcntl.ioctl", side_effect=failure)],
                True,
                True,
            ),
            (
                "watch, then closing the master in the rollback",
                lambda: [watch_failing(), mock.patch("urwid.vterm._pty.os.close", side_effect=close_failing)],
                True,
                True,
            ),
        ):
            for entry in ("focused render", "key"):
                with self.subTest(step=label, entry=entry):
                    self.restart(soft=True)
                    self.event_loop.reset_mock()
                    closed = mock.Mock()
                    urwid.connect_signal(self.term, "closed", closed)
                    signal_keys = self.tty.signal_keys
                    with contextlib.ExitStack() as stack:
                        for patch in patches():
                            stack.enter_context(patch)
                        if logged:
                            stack.enter_context(self.assertLogs("urwid.vterm._widget.Terminal", "ERROR"))
                        else:
                            stack.enter_context(self.assertNoLogs("urwid.vterm._widget.Terminal"))
                        raised = stack.enter_context(self.assertRaises(OSError))
                        if entry == "key":
                            self.term.keypress(self.termsize, "x")
                        else:
                            self.term.render(self.termsize, focus=True)

                    self.assertIs(raised.exception, failure)
                    self.assertEqual(self.tty.signal_keys, signal_keys)
                    self.assertIsNone(self.term._watch_loop)
                    self.assertEqual(self.term.terminated, child_started)
                    if child_started:
                        self.assertTrue(self.pty.closed)
                        self.assertTrue(self.pty.reaped)
                        canvas = self.term.render(self.termsize, focus=True)
                        self.assertEqual((canvas.cols(), canvas.rows()), self.termsize)
                        self.event_loop.watch_file.assert_not_called()
                    else:
                        self.assertIsNone(self.term.pid)
                        self.assertFalse(self.term.has_focus)
                        # a child the transport started before the failure is ended and reaped
                        self.assertEqual(label != "start", self.pty.reaped)
                        self.pty.reset()
                        self.term.render(self.termsize, focus=True)
                        self.assertEqual(self.term.pid, FAKE_PID)
                        self.event_loop.watch_file.assert_called_once_with(FAKE_MASTER_FD, self.term.feed)
                    closed.assert_not_called()

    def test_exit_status_is_set_before_closed(self) -> None:
        """Give a ``"closed"`` handler the exit status of the child whose output ended."""
        seen: list[int | None] = []
        urwid.connect_signal(self.term, "closed", lambda _widget: seen.append(self.term.exit_status))
        self.assertIsNone(self.term.exit_status)
        self.pty.exited = True
        self.pty.wait_status = 1 << 8
        self.term.feed()
        self.assertEqual(seen, [1])

    def test_terminate_resizes_through_the_hook_before_signalling(self) -> None:
        """Resize to zero through ``set_termsize``, which a subclass may override, before the first signal."""
        events: list[tuple[object, ...]] = []

        def kill(pid: int, sig: int) -> None:
            events.append(("signal", sig))
            self.pty.kill(pid, sig)

        with (
            mock.patch.object(self.term, "set_termsize", side_effect=lambda *size: events.append(("resize", *size))),
            mock.patch("urwid.vterm._pty.os.kill", side_effect=kill),
        ):
            self.term.terminate()
        self.assertEqual([("resize", 0, 0), ("signal", signal.SIGHUP)], events)

    def test_terminate_removes_the_watch_by_its_handle(self) -> None:
        """Remove the pty watch by the handle watch_file() returned, once.

        On tornado and trio that handle is not the descriptor.
        """
        loop = mock.create_autospec(urwid.EventLoop, instance=True)
        loop.watch_file.return_value = handle = object()
        term = urwid.Terminal(["/bin/false"], main_loop=loop)
        term.render(self.termsize)
        loop.watch_file.assert_called_once_with(FAKE_MASTER_FD, term.feed)
        term.terminate()
        term.remove_watch()
        loop.remove_watch_file.assert_called_once_with(handle)
        self.assertTrue(self.pty.closed)

    def test_terminate_goes_on_after_a_failing_cleanup_step(self) -> None:
        """End the child and close the master when removing the retry alarm or the watch raises, and log the error.

        A watch the loop still holds afterwards reads nothing from the closed master, and is removed when it fires.
        """
        for step in ("retry alarm", "watch"):
            with self.subTest(step):
                self.pty.reset()
                loop = mock.create_autospec(urwid.EventLoop, instance=True)
                term = urwid.Terminal(["/bin/false"], main_loop=loop)
                term.render(self.termsize)
                closed = mock.Mock()
                urwid.connect_signal(term, "closed", closed)
                if step == "retry alarm":
                    term._unsent_retry = (loop, object())
                    loop.remove_alarm.side_effect = RuntimeError("injected failure")
                else:
                    loop.remove_watch_file.side_effect = RuntimeError("injected failure")
                with self.assertLogs("urwid.vterm._widget.Terminal", "ERROR"):
                    term.terminate()

                self.assertTrue(self.pty.closed)
                self.assertTrue(self.pty.reaped)
                self.assertEqual([signal.SIGHUP], self.pty.signals_sent)
                loop.remove_watch_file.side_effect = None
                with mock.patch("urwid.vterm._pty.os.read", side_effect=forbidden("os.read")):
                    term.feed()
                    term.feed()
                closed.assert_not_called()
                self.assertIsNone(term._watch_loop)
                self.assertEqual(1 if step == "retry alarm" else 2, loop.remove_watch_file.call_count)

    def test_default_reads_the_pty_on_render_while_no_loop_runs(self) -> None:
        """Without ``main_loop=`` and with no loop running, each render shows the child's output."""
        term = self._default_terminal()
        lines = []
        for chunk in (b"one", b" two"):
            self.pty.to_widget.extend(chunk)
            lines.append(term.render(self.termsize).text[0].rstrip())

        self.assertEqual([b"one", b"one two"], lines)
        self.assertIsNone(term.main_loop)
        self.assertIsNone(term._watch_loop)
        # the reads cannot wait: the master is non-blocking from the start on
        self.assertTrue(self.pty.nonblocking)

    def test_default_watches_on_the_running_loop(self) -> None:
        """Without ``main_loop=``, a render under a started loop watches the pty there, until terminate()."""
        term = self._default_terminal()
        loop, event_loop = self._loop_on()
        event_loop.watch_file.return_value = handle = object()
        with loop.start():
            term.render(self.termsize)
            fd, callback = event_loop.watch_file.call_args.args
            self.pty.to_widget.extend(b"x")
            callback()
            term.terminate()

        self.assertEqual(FAKE_MASTER_FD, fd)
        self.assertEqual(b"x", term.term.text[0].rstrip())
        self.assertEqual([mock.call(handle)], self._pty_removals(event_loop))

    def test_default_follows_the_loop_it_is_rendered_under(self) -> None:
        """Without ``main_loop=``, the watch moves to each loop rendered under, and is dropped outside them."""
        term = self._default_terminal()
        loop_a, event_loop_a = self._loop_on()
        loop_b, event_loop_b = self._loop_on()
        event_loop_a.watch_file.return_value = handle_a = object()

        term.render(self.termsize)
        event_loop_a.watch_file.assert_not_called()
        with loop_a.start():
            term.render(self.termsize)
        self.assertEqual(1, len(self._pty_watches(event_loop_a)))
        self.pty.to_widget.extend(b"read")
        self.assertEqual(b"read", term.render(self.termsize).text[0].rstrip())
        self.assertEqual([mock.call(handle_a)], self._pty_removals(event_loop_a))
        with loop_b.start():
            term.render(self.termsize)
        self.assertEqual(1, len(self._pty_watches(event_loop_b)))
        self.assertEqual(1, len(self._pty_watches(event_loop_a)))

    def test_default_watches_again_on_each_start_of_one_loop(self) -> None:
        """A loop started a second time gets a new watch, and each stop removes the watch of its start."""
        term = self._default_terminal()
        loop, event_loop = self._loop_on()
        for _ in range(2):
            with loop.start():
                term.render(self.termsize)
                term.render(self.termsize)

        self.assertEqual(2, len(self._pty_watches(event_loop)))
        self.assertEqual(2, len(self._pty_removals(event_loop)))

    def test_explicit_main_loop_keeps_the_watch_across_its_stops(self) -> None:
        """With a :class:`MainLoop` as ``main_loop=``, the watch set at the spawn stays across stops and restarts.

        A terminal that is not rendered after a restart, such as one on a tab not shown, is still read.
        """
        loop, event_loop = self._loop_on()
        term = urwid.Terminal(["/bin/false"], main_loop=loop)
        self.addCleanup(term.terminate)

        for _ in range(2):
            with loop.start():
                term.render(self.termsize)

        self.assertEqual(1, len(self._pty_watches(event_loop)))
        self.assertEqual([], self._pty_removals(event_loop))
        self.assertIs(loop, term._watch_loop)

    def test_default_watch_ends_with_the_loop_on_an_event_loop_that_goes_on(self) -> None:
        """Without ``main_loop=``, the stop removes the watch, so the event loop reads the pty no more.

        The event loop outlives the stopped loop, as an application-owned one does,
        and its watch would keep the stopped loop reachable.
        """
        term = self._default_terminal()
        event_loop = urwid.SelectEventLoop()
        loop = external_loop(event_loop=event_loop)
        with loop.start():
            term.render(self.termsize)
            self.assertIn(FAKE_MASTER_FD, event_loop._watch_files)

        self.assertNotIn(FAKE_MASTER_FD, event_loop._watch_files)
        self.assertIsNone(term._watch_loop)

    def test_explicit_main_loop_never_moves_the_watch(self) -> None:
        """With ``main_loop=``, the watch set at the spawn stays there, whichever loop the terminal is rendered under."""
        explicit = mock.create_autospec(urwid.EventLoop, instance=True)
        term = urwid.Terminal(["/bin/false"], main_loop=explicit)
        self.addCleanup(term.terminate)
        loop_a, event_loop_a = self._loop_on()

        term.render(self.termsize)
        with loop_a.start():
            term.render(self.termsize)
        term.render(self.termsize)

        explicit.watch_file.assert_called_once_with(FAKE_MASTER_FD, term.feed)
        explicit.remove_watch_file.assert_not_called()
        self.assertEqual([], self._pty_watches(event_loop_a))

    def test_draw_by_hand_before_start_reads_the_pty(self) -> None:
        """Draws of a loop that is not started read the pty on each render; starting it sets the watch once."""
        term = self._default_terminal()
        loop, event_loop = self._loop_on(term)
        for chunk in (b"a", b"b", b"c"):
            self.pty.to_widget.extend(chunk)
            loop.draw_screen()
            self.assertEqual(b"", bytes(self.pty.to_widget))
        event_loop.watch_file.assert_not_called()

        with loop.start():
            loop.draw_screen()
            loop.draw_screen()
        self.assertEqual(1, len(self._pty_watches(event_loop)))

    def test_explicit_main_loop_watches_from_a_key_before_any_render(self) -> None:
        """With ``main_loop=``, a key pressed before the first render spawns the child and sets the watch once."""
        explicit = mock.create_autospec(urwid.EventLoop, instance=True)
        term = urwid.Terminal(["/bin/false"], main_loop=explicit)
        self.addCleanup(term.terminate)

        term.keypress(self.termsize, "x")
        explicit.watch_file.assert_called_once_with(FAKE_MASTER_FD, term.feed)
        term.render(self.termsize)
        explicit.watch_file.assert_called_once()

    def test_terminate_before_spawn(self) -> None:
        """Mark a terminal that never spawned its child as terminated without touching any process.

        It renders blank, since it has no canvas.
        """
        term = urwid.Terminal(["/bin/false"])
        term.terminate()
        self.assertTrue(term.terminated)
        self.assertEqual(self.pty.signals_sent, [])
        self.assertEqual([b"       "] * 3, term.render((7, 3)).text)

    @unittest.skipUnless(IS_CPYTHON, "relies on reference counting to free the terminal at once")
    def test_terminated_terminal_is_freed(self) -> None:
        """Drop the at-exit hook on terminate, so it no longer keeps the terminal alive."""
        term = urwid.Terminal(["/bin/false"])
        term.render(self.termsize)
        self.assertIn(term.terminate, self.atexit.hooks)
        term.terminate()
        ref = weakref.ref(term)
        del term
        gc.collect()
        self.assertIsNone(ref())

    def test_failed_exec_exits_the_child(self) -> None:
        """Exit the forked child with status 127 when the command cannot be run, instead of returning to the caller.

        A command is forked only where start_child() cannot start it, as in a frozen application.
        """
        term = urwid.Terminal(["/nonexistent"])
        with (
            mock.patch("urwid.vterm._pty.start_child", return_value=None),
            mock.patch("urwid.vterm._pty.pty.fork", return_value=(0, FAKE_MASTER_FD)),
            # fork_child() resets the child's signals, which here would be this process's
            mock.patch("urwid.vterm._pty.signal.signal"),
            mock.patch("urwid.vterm._pty.os.execvpe", side_effect=FileNotFoundError(errno.ENOENT, "No such file")),
            mock.patch("urwid.vterm._pty.os._exit", side_effect=_ChildExit) as exit_,
            mock.patch("urwid.vterm._pty.os.write") as write,
            self.assertRaises(_ChildExit),
        ):
            term.spawn()
        exit_.assert_called_once_with(127)
        write.assert_called_once_with(2, b"/nonexistent: No such file\r\n")

    def test_command_starts_with_the_signals_python_ignores_at_their_defaults(self) -> None:
        """Set SIGPIPE and SIGXFSZ back to their default actions before a forked command runs.

        A command is forked only where start_child() cannot start it, as in a frozen application.
        Python ignores both, and a command inherits what Python ignores.
        ``yes | head -n 1`` then reports a broken pipe.
        A callable keeps Python's settings.
        A command still runs when the reset fails.
        Any other exception, such as one from a signal handler, still ends the child with 127.
        """
        reset = [
            mock.call.signal(signal.SIGPIPE, signal.SIG_DFL),
            mock.call.signal(signal.SIGXFSZ, signal.SIG_DFL),
        ]
        run = mock.call.execvpe("/bin/true", ["/bin/true"], mock.ANY)
        for label, command, signal_effect, expected_calls in (
            ("command", ["/bin/true"], None, [*reset, run]),
            ("callable", lambda: None, None, []),
            ("reset refused", ["/bin/true"], ValueError("refused"), [reset[0], run]),
            ("exception from a signal handler", ["/bin/true"], _HandlerError, [reset[0]]),
        ):
            with self.subTest(label):
                order = mock.Mock()
                order.signal.side_effect = signal_effect
                term = urwid.Terminal(command)
                with (
                    mock.patch("urwid.vterm._pty.start_child", return_value=None),
                    mock.patch("urwid.vterm._pty.pty.fork", return_value=(0, FAKE_MASTER_FD)),
                    mock.patch("urwid.vterm._pty.signal.signal", order.signal),
                    mock.patch("urwid.vterm._pty.os.execvpe", order.execvpe),
                    mock.patch("urwid.vterm._pty.os._exit", side_effect=_ChildExit) as exit_,
                    self.assertRaises(_ChildExit),
                ):
                    term.spawn()

                self.assertEqual(expected_calls, order.mock_calls)
                exit_.assert_called_once_with(0 if callable(command) else 127)


@unittest.skipIf(IS_WINDOWS, "Terminal is not supported under windows")
class TermWindowSizeTest(unittest.TestCase):
    """Check the size on a real pty pair, with no child process started."""

    def test_child_side_reads_the_rendered_size(self) -> None:
        """Report each rendered size on the child's side of the pty.

        A child process reads the size there after the kernel sends it SIGWINCH.
        """
        master, child_side = pty.openpty()
        self.addCleanup(os.close, child_side)
        self.addCleanup(os.close, master)
        term = urwid.Terminal(["/bin/false"])
        with self.assertWarns(PendingDeprecationWarning):
            term.master = master
        with (
            mock.patch.object(term, "spawn"),
            mock.patch("urwid.vterm._pty.os.kill", side_effect=forbidden("os.kill")),
            mock.patch("urwid.vterm._pty.os.killpg", side_effect=forbidden("os.killpg")),
        ):
            for width, height in ((80, 24), (132, 43)):
                term.render((width, height))
                rows, cols, _xpixel, _ypixel = struct.unpack(
                    "HHHH",
                    fcntl.ioctl(child_side, termios.TIOCGWINSZ, bytes(8)),
                )
                self.assertEqual((cols, rows), (width, height))


@unittest.skipIf(IS_WINDOWS, "Terminal is not supported under windows")
class TermScreenEventLoopTest(unittest.TestCase):
    """A terminal on the loop of a screen without event loop support, reading a real pipe."""

    def test_pty_is_watched_by_the_screen_driven_loop(self) -> None:
        """Child output reaches the canvas through the watch, and render() does not read the pty meanwhile."""
        with pipe_terminal() as (term, child_out):

            def check(loop: urwid.MainLoop, attempt: int) -> None:
                if b"hi" in term.term.text[0] or attempt > 100:
                    raise urwid.ExitMainLoop
                loop.set_alarm_in(0.02, check, attempt + 1)

            loop = urwid.MainLoop(term, screen=NonExternalLoopScreen((20, 3)), handle_mouse=False)
            loop.set_alarm_in(0, lambda *_args: os.write(child_out, b"hi"))
            loop.set_alarm_in(0, check, 0)
            with mock.patch.object(term, "wait_and_feed", wraps=term.wait_and_feed) as wait_and_feed:
                loop.run()

        self.assertEqual(b"hi", term.term.text[0].rstrip())
        wait_and_feed.assert_not_called()


if __name__ == "__main__":
    unittest.main()
