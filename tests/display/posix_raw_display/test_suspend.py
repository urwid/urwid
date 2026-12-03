"""Suspend and resume of the POSIX raw screen carried out in the main thread: the request, the replies and the paths."""

from __future__ import annotations

import os
import signal
import threading
import typing
import unittest
from unittest import mock

from tests.display.posix_raw_display.util import IS_WINDOWS, make_screen

if not IS_WINDOWS:
    from urwid.display import _posix_raw_display
    from urwid.display._posix_raw_display import Screen
    from urwid.display._posix_suspend import SuspendOutcome, SuspendReply, SuspendRequest

# the suspend states the tests look at; private to the screen
if not IS_WINDOWS:
    _State = _posix_raw_display._State  # pylint: disable=protected-access


class _ProcessSignals:
    """Patch the calls that send a signal to the process, and record what the stop would have seen."""

    def __init__(self, test: unittest.TestCase, screen: Screen | None = None) -> None:
        self.screen = screen
        # (signal, SIGTSTP disposition at the call, screen started at the call)
        self.stops: list[tuple[int, object, bool | None]] = []
        for target in ("signal.pthread_kill", "os.kill", "os.killpg"):
            patcher = mock.patch(target, side_effect=self._record)
            patcher.start()
            test.addCleanup(patcher.stop)

    def _record(self, _target: int, signum: int) -> None:
        started = None if self.screen is None else self.screen.started
        self.stops.append((signum, signal.getsignal(signal.SIGTSTP), started))


class _SuspendTestCase(unittest.TestCase):
    """Restore the SIGTSTP and SIGWINCH handlers after each test, and keep every stop signal from the process."""

    def setUp(self) -> None:
        handlers = {signum: signal.getsignal(signum) for signum in (signal.SIGWINCH, signal.SIGTSTP)}

        def restore() -> None:
            for signum, handler in handlers.items():
                signal.signal(signum, handler)

        self.addCleanup(restore)
        self.signals = _ProcessSignals(self)

    def make_started_screen(self, screen_class: type[Screen] | None = None, **options: typing.Any) -> Screen:
        """Start a screen over a pipe whose write end the test types into; nothing it writes is kept."""
        read_fd, self.write_fd = os.pipe()
        self.addCleanup(os.close, self.write_fd)
        options.setdefault("install_signal_handlers", False)
        screen = make_screen(read_fd, screen_class=screen_class, **options)
        self.writes: list[str] = []
        screen.write = self.writes.append
        screen.flush = lambda: None
        self.signals.screen = screen
        screen.start()
        self.addCleanup(screen.stop)
        return screen


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestSuspendRequest(_SuspendTestCase):
    """The state machine of one request: claim, expiry, cancellation and end."""

    def test_block_without_stop_process_ends_cancelled(self) -> None:
        request = SuspendRequest()

        with request as claimed:
            self.assertTrue(claimed)
            self.assertIsNone(request.outcome)

        self.assertEqual(SuspendOutcome.CANCELLED, request.outcome)

    def test_entry_on_an_ended_request_gives_false_and_its_exit_changes_nothing(self) -> None:
        request = SuspendRequest()
        with request:
            pass

        with request as claimed:
            self.assertFalse(claimed)

        self.assertEqual(SuspendOutcome.CANCELLED, request.outcome)

    def test_nested_entry_raises_and_the_outer_block_keeps_the_claim(self) -> None:
        request = SuspendRequest()

        with request:
            with self.assertRaises(RuntimeError), request:
                pass
            request.stop_process()

        self.assertEqual(SuspendOutcome.SIGNALLED, request.outcome)

    def test_entry_outside_the_main_thread_raises_and_changes_nothing(self) -> None:
        request = SuspendRequest()
        errors: list[BaseException] = []

        def claim() -> None:
            try:
                with request:
                    pass
            except BaseException as exc:  # noqa: BLE001  # checked in the test's thread
                errors.append(exc)

        thread = threading.Thread(target=claim)
        thread.start()
        thread.join(10)

        self.assertEqual([RuntimeError], [type(error) for error in errors])
        with request as claimed:
            self.assertTrue(claimed)

    def test_stop_process_sends_sigtstp_with_the_default_action_and_puts_the_handler_back(self) -> None:
        handler = signal.getsignal(signal.SIGTSTP)
        request = SuspendRequest()

        with request:
            request.stop_process()

        self.assertEqual([(signal.SIGTSTP, signal.SIG_DFL, None)], self.signals.stops)
        self.assertEqual(handler, signal.getsignal(signal.SIGTSTP))
        self.assertEqual(SuspendOutcome.SIGNALLED, request.outcome)

    def test_handler_raising_on_the_way_out_of_the_send_counts_as_sent(self) -> None:
        """pthread_kill() runs pending Python handlers before it returns, after the process was continued."""
        handler = signal.getsignal(signal.SIGTSTP)
        request = SuspendRequest()

        with (
            mock.patch("signal.pthread_kill", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
            request,
        ):
            request.stop_process()

        self.assertEqual(SuspendOutcome.SIGNALLED, request.outcome)
        self.assertEqual(handler, signal.getsignal(signal.SIGTSTP))

    def test_second_stop_process_raises_and_sends_nothing(self) -> None:
        request = SuspendRequest()

        with request:
            request.stop_process()
            with self.assertRaises(RuntimeError):
                request.stop_process()

        self.assertEqual(1, len(self.signals.stops))
        self.assertEqual(SuspendOutcome.SIGNALLED, request.outcome)

    def test_stop_process_outside_the_claim_raises(self) -> None:
        request = SuspendRequest()

        with self.assertRaises(RuntimeError):
            request.stop_process()

        self.assertEqual([], self.signals.stops)
        self.assertIsNone(request.outcome)

    def test_stop_process_with_sigtstp_blocked_fails_without_a_stop(self) -> None:
        handler = signal.getsignal(signal.SIGTSTP)
        request = SuspendRequest()
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTSTP})
        self.addCleanup(signal.pthread_sigmask, signal.SIG_UNBLOCK, {signal.SIGTSTP})

        with self.assertRaises(RuntimeError), request:
            request.stop_process()

        self.assertEqual([], self.signals.stops)
        self.assertEqual(handler, signal.getsignal(signal.SIGTSTP))
        self.assertEqual(SuspendOutcome.FAILED, request.outcome)

    def test_stop_process_with_a_handler_python_cannot_put_back_fails(self) -> None:
        request = SuspendRequest()

        with mock.patch("signal.getsignal", return_value=None), self.assertRaises(RuntimeError), request:
            request.stop_process()

        self.assertEqual([], self.signals.stops)
        self.assertEqual(SuspendOutcome.FAILED, request.outcome)

    def test_failed_send_puts_the_handler_back(self) -> None:
        handler = signal.getsignal(signal.SIGTSTP)
        request = SuspendRequest()

        with (
            mock.patch("signal.pthread_kill", side_effect=OSError("refused")),
            self.assertRaisesRegex(OSError, "refused"),
            request,
        ):
            request.stop_process()

        self.assertEqual(handler, signal.getsignal(signal.SIGTSTP))
        self.assertEqual(SuspendOutcome.FAILED, request.outcome)

    def test_failed_restore_of_the_handler_is_restore_failed(self) -> None:
        signal.signal(signal.SIGTSTP, lambda _signum, _frame: None)
        request = SuspendRequest()
        real_signal = signal.signal

        def refuse_restore(signum: int, handler: typing.Any) -> typing.Any:
            if handler is signal.SIG_DFL:
                return real_signal(signum, handler)
            raise OSError("restore refused")

        with (
            mock.patch("signal.signal", side_effect=refuse_restore),
            self.assertRaisesRegex(OSError, "restore refused"),
            request,
        ):
            request.stop_process()

        self.assertEqual(1, len(self.signals.stops))
        self.assertEqual(SuspendOutcome.RESTORE_FAILED, request.outcome)

    def test_reply_of_a_screen_that_is_not_started(self) -> None:
        self.assertEqual(SuspendReply.NOT_RUNNING, make_screen().request_suspend())

    def test_reply_while_running_records_once(self) -> None:
        screen = self.make_started_screen()

        self.assertEqual(SuspendReply.RECORDED, screen.request_suspend())
        self.assertEqual(SuspendReply.ALREADY_SUSPENDING, screen.request_suspend())

    def test_replies_while_the_terminal_changes(self) -> None:
        """Inside signal_init() and _restore_terminal() the screen is started, and the reply is CHANGING_TERMINAL."""
        screen = self.make_started_screen()
        replies: list[tuple[SuspendReply, bool]] = []

        def record() -> None:
            replies.append((screen.request_suspend(), screen.started))

        screen.stop()
        with mock.patch.object(screen, "signal_init", side_effect=record):
            screen.start()
        with mock.patch.object(screen, "clear", side_effect=record):
            screen.stop()

        self.assertEqual([(SuspendReply.CHANGING_TERMINAL, True), (SuspendReply.CHANGING_TERMINAL, True)], replies)

    def test_failed_stop_keeps_the_terminal_marked_as_changing_until_a_stop_finishes(self) -> None:
        """The screen stays started after a failed stop, and a request must not stop the process meanwhile."""
        screen = self.make_started_screen()

        with (
            mock.patch.object(screen, "signal_restore", side_effect=OSError("restore failed")),
            self.assertRaises(OSError),
        ):
            screen.stop()

        self.assertTrue(screen.started)
        self.assertEqual(SuspendReply.CHANGING_TERMINAL, screen.request_suspend())
        screen.stop()
        self.assertEqual(SuspendReply.NOT_RUNNING, screen.request_suspend())

    def test_failed_start_whose_undo_fails_is_not_running(self) -> None:
        screen = self.make_started_screen()
        screen.stop()

        with (
            mock.patch.object(screen, "_detect_terminal_modes", side_effect=ValueError("start failed")),
            mock.patch.object(screen, "signal_restore", side_effect=OSError("undo failed")),
            self.assertRaises(OSError),
        ):
            screen.start()

        self.assertFalse(screen.started)
        self.assertEqual(SuspendReply.NOT_RUNNING, screen.request_suspend())

    def test_request_while_starting_is_recorded_for_this_run(self) -> None:
        screen = self.make_started_screen()
        replies: list[SuspendReply] = []
        screen.stop()

        with mock.patch.object(
            screen, "_detect_terminal_modes", side_effect=lambda: replies.append(screen.request_suspend())
        ):
            screen.start()

        self.assertEqual([SuspendReply.RECORDED], replies)
        self.assertEqual(SuspendReply.ALREADY_SUSPENDING, screen.request_suspend())

    def test_request_on_the_record_of_an_ended_run_suspends_nothing(self) -> None:
        """A caller delayed past a stop and a restart sets the flag on the old record, which nothing reads."""
        screen = self.make_started_screen()
        old_run = screen._lifecycle.run
        screen.stop()
        screen.start()

        old_run.suspend_requested = True
        screen.get_available_raw_input()

        self.assertEqual([], self.signals.stops)
        self.assertTrue(screen.started)
        self.assertEqual(SuspendReply.RECORDED, screen.request_suspend())

    def test_request_of_the_new_run_is_carried_out_once(self) -> None:
        screen = self.make_started_screen()
        old_run = screen._lifecycle.run
        screen.stop()
        screen.start()

        screen.request_suspend()
        old_run.suspend_requested = True
        screen.get_available_raw_input()
        screen.get_available_raw_input()

        self.assertEqual([(signal.SIGTSTP, signal.SIG_DFL, False)], self.signals.stops)


class _EmptySignalMethodsScreen(Screen if not IS_WINDOWS else object):  # type: ignore[misc]
    """A screen whose signal methods install and restore nothing, as the documentation suggests for threads."""

    def signal_init(self) -> None:
        """Install nothing."""

    def signal_restore(self) -> None:
        """Restore nothing."""


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestSuspendPaths(_SuspendTestCase):
    """Which path and which form a suspend takes, decided in the input read that carries it out."""

    def test_chained_application_handler_keeps_the_legacy_path(self) -> None:
        before_start = signal.getsignal(signal.SIGTSTP)
        screen = self.make_started_screen(install_signal_handlers=True)
        screen_handler = signal.getsignal(signal.SIGTSTP)

        def chained(signum: int, frame: object) -> None:
            screen_handler(signum, frame)

        signal.signal(signal.SIGTSTP, chained)

        signal.getsignal(signal.SIGTSTP)(signal.SIGTSTP, None)
        screen.get_available_raw_input()

        # the stop restored the disposition from before the screen started
        self.assertEqual([(signal.SIGTSTP, before_start, False)], self.signals.stops)
        self.assertTrue(screen.started)

    def test_request_during_the_legacy_suspend_is_already_suspending(self) -> None:
        """While the process is stopped by the screen's own path, a request is not told the terminal is free."""
        screen = self.make_started_screen(install_signal_handlers=True)
        replies: list[SuspendReply] = []
        screen.request_suspend()

        with mock.patch("os.kill", side_effect=lambda _pid, _signum: replies.append(screen.request_suspend())):
            screen.get_available_raw_input()

        self.assertEqual([SuspendReply.ALREADY_SUSPENDING], replies)
        self.assertTrue(screen.started)

    def test_inline_form_suspends_in_get_input_and_reads_from_the_restarted_screen(self) -> None:
        """Without signal handlers and a dispatcher, a get_input() in the main thread claims and stops the process."""
        for screen_class, options in (
            (Screen, {"install_signal_handlers": False}),
            (_EmptySignalMethodsScreen, {}),
        ):
            with self.subTest(screen_class=screen_class.__name__):
                self.signals.stops.clear()
                screen = self.make_started_screen(screen_class, **options)
                screen.set_input_timeouts(max_wait=0)
                handler = signal.getsignal(signal.SIGTSTP)

                self.assertEqual(SuspendReply.RECORDED, screen.request_suspend())
                keys = screen.get_input()
                os.write(self.write_fd, b"x")
                later_keys = screen.get_input()

                self.assertEqual([(signal.SIGTSTP, signal.SIG_DFL, False)], self.signals.stops)
                self.assertEqual(handler, signal.getsignal(signal.SIGTSTP))
                self.assertEqual(["window resize"], keys)
                self.assertEqual(["x"], later_keys)
                self.assertIs(_State.ACTIVE, screen._lifecycle.state)

    def test_inline_form_whose_handler_restore_fails_leaves_the_screen_stopped(self) -> None:
        signal.signal(signal.SIGTSTP, lambda _signum, _frame: None)
        screen = self.make_started_screen()
        screen.set_input_timeouts(max_wait=0)
        real_signal = signal.signal

        def refuse_restore(signum: int, handler: typing.Any) -> typing.Any:
            if signum == signal.SIGTSTP and handler is not signal.SIG_DFL:
                raise OSError("restore refused")
            return real_signal(signum, handler)

        screen.request_suspend()
        with (
            mock.patch("signal.signal", side_effect=refuse_restore),
            self.assertRaisesRegex(OSError, "restore refused"),
        ):
            screen.get_input()

        self.assertFalse(screen.started)
        self.assertIs(_State.INACTIVE, screen._lifecycle.state)
        self.assertEqual(SuspendReply.NOT_RUNNING, screen.request_suspend())
        screen.start()
        self.assertTrue(screen.started)

    def test_request_read_off_the_main_thread_is_dropped_before_the_stop(self) -> None:
        screen = self.make_started_screen()
        screen.request_suspend()
        stops: list[bool] = []

        with (
            mock.patch.object(screen, "stop", side_effect=lambda: stops.append(True)),
            self.assertLogs(screen.logger, "WARNING"),
        ):
            thread = threading.Thread(target=screen.get_available_raw_input)
            thread.start()
            thread.join(10)

        self.assertEqual([], stops)
        self.assertTrue(screen.started)
        self.assertEqual([], self.signals.stops)

    def test_handler_left_by_the_stop_off_the_main_thread_restarts_at_once(self) -> None:
        """The application installed the base handlers itself, so the hand-off path is known only after stop()."""
        screen = self.make_started_screen(_EmptySignalMethodsScreen, install_signal_handlers=True)
        Screen.signal_init(screen)
        self.addCleanup(Screen.signal_restore, screen)
        screen.request_suspend()
        stops: list[bool] = []
        real_stop = screen.stop

        def stop() -> None:
            stops.append(True)
            real_stop()

        with mock.patch.object(screen, "stop", side_effect=stop), self.assertLogs(screen.logger, "WARNING"):
            thread = threading.Thread(target=screen.get_available_raw_input)
            thread.start()
            thread.join(10)

        self.assertEqual([True], stops)
        self.assertTrue(screen.started)
        self.assertEqual([], self.signals.stops)
