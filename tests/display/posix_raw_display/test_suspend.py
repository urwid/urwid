"""Suspend and resume of the POSIX raw screen handed to the application: the request, the replies and the pause."""

from __future__ import annotations

import collections
import os
import signal
import threading
import time
import typing
import unittest
from unittest import mock

import urwid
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

    def _request(self, *, deadline: float = float("inf")) -> tuple[SuspendRequest, list[None]]:
        wakes: list[None] = []
        return SuspendRequest(deadline=deadline, wake=lambda: wakes.append(None)), wakes

    def test_block_without_stop_process_ends_cancelled_and_allows_the_restart(self) -> None:
        request, wakes = self._request()

        with request as claimed:
            self.assertTrue(claimed)
            self.assertIsNone(request.outcome)

        self.assertEqual(SuspendOutcome.CANCELLED, request.outcome)
        self.assertTrue(request._restart_allowed)
        self.assertEqual([None], wakes)

    def test_claim_after_the_deadline_expires_the_request_and_wakes_the_screen(self) -> None:
        """A claim that finds the deadline passed expires the request itself, also with the alarm held back."""
        request, wakes = self._request(deadline=time.monotonic() - 1)

        with request as claimed:
            self.assertFalse(claimed)

        self.assertEqual(SuspendOutcome.EXPIRED, request.outcome)
        self.assertTrue(request._restart_allowed)
        self.assertEqual([None], wakes)

    def test_late_alarm_does_not_end_a_claimed_request(self) -> None:
        request, _wakes = self._request()

        with request:
            request._expire()
            self.assertIsNone(request._restart_allowed)

        self.assertEqual(SuspendOutcome.CANCELLED, request.outcome)

    def test_cancel_ends_a_pending_request_only(self) -> None:
        pending, _ = self._request()
        claimed, _ = self._request()

        self.assertTrue(pending._cancel())
        with claimed:
            self.assertFalse(claimed._cancel())
        with pending as entered:
            self.assertFalse(entered)

        self.assertEqual(SuspendOutcome.CANCELLED, pending.outcome)

    def test_entry_on_an_ended_request_gives_false_and_its_exit_changes_nothing(self) -> None:
        request, wakes = self._request()
        with request:
            pass

        with request as claimed:
            self.assertFalse(claimed)

        self.assertEqual(SuspendOutcome.CANCELLED, request.outcome)
        self.assertEqual([None], wakes)

    def test_nested_entry_raises_and_the_outer_block_keeps_the_claim(self) -> None:
        request, _wakes = self._request()

        with request:
            with self.assertRaises(RuntimeError), request:
                pass
            request.stop_process()

        self.assertEqual(SuspendOutcome.SIGNALLED, request.outcome)
        self.assertTrue(request._restart_allowed)

    def test_entry_outside_the_main_thread_raises_and_changes_nothing(self) -> None:
        request, _wakes = self._request()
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
        self.assertIsNone(request._restart_allowed)
        self.assertTrue(request._cancel())

    def test_stop_process_sends_sigtstp_with_the_default_action_and_puts_the_handler_back(self) -> None:
        handler = signal.getsignal(signal.SIGTSTP)
        request, _wakes = self._request()

        with request:
            request.stop_process()

        self.assertEqual([(signal.SIGTSTP, signal.SIG_DFL, None)], self.signals.stops)
        self.assertEqual(handler, signal.getsignal(signal.SIGTSTP))
        self.assertEqual(SuspendOutcome.SIGNALLED, request.outcome)

    def test_handler_raising_on_the_way_out_of_the_send_counts_as_sent(self) -> None:
        """pthread_kill() runs pending Python handlers before it returns, after the process was continued."""
        handler = signal.getsignal(signal.SIGTSTP)
        request, _wakes = self._request()

        with (
            mock.patch("signal.pthread_kill", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
            request,
        ):
            request.stop_process()

        self.assertEqual(SuspendOutcome.SIGNALLED, request.outcome)
        self.assertEqual(handler, signal.getsignal(signal.SIGTSTP))

    def test_stop_process_interrupted_before_it_sends_ends_the_claim_as_failed(self) -> None:
        """An exception from a signal handler right after stop_process() marked its attempt, before its try."""
        request, wakes = self._request()

        with self.assertRaises(KeyboardInterrupt), request:
            request._stop_tried = True  # what stop_process() did when the interrupt arrived
            raise KeyboardInterrupt

        self.assertEqual(SuspendOutcome.FAILED, request.outcome)
        self.assertFalse(request._restart_allowed)
        self.assertEqual([None], wakes)

    def test_second_stop_process_raises_and_sends_nothing(self) -> None:
        request, _wakes = self._request()

        with request:
            request.stop_process()
            with self.assertRaises(RuntimeError):
                request.stop_process()

        self.assertEqual(1, len(self.signals.stops))
        self.assertEqual(SuspendOutcome.SIGNALLED, request.outcome)

    def test_stop_process_outside_the_claim_raises(self) -> None:
        request, _wakes = self._request()

        with self.assertRaises(RuntimeError):
            request.stop_process()

        self.assertEqual([], self.signals.stops)
        self.assertIsNone(request.outcome)

    def test_stop_process_with_sigtstp_blocked_fails_without_a_stop(self) -> None:
        handler = signal.getsignal(signal.SIGTSTP)
        request, _wakes = self._request()
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTSTP})
        self.addCleanup(signal.pthread_sigmask, signal.SIG_UNBLOCK, {signal.SIGTSTP})

        with self.assertRaises(RuntimeError), request:
            request.stop_process()

        self.assertEqual([], self.signals.stops)
        self.assertEqual(handler, signal.getsignal(signal.SIGTSTP))
        self.assertEqual(SuspendOutcome.FAILED, request.outcome)
        self.assertFalse(request._restart_allowed)

    def test_stop_process_with_a_handler_python_cannot_put_back_fails(self) -> None:
        request, _wakes = self._request()

        with mock.patch("signal.getsignal", return_value=None), self.assertRaises(RuntimeError), request:
            request.stop_process()

        self.assertEqual([], self.signals.stops)
        self.assertEqual(SuspendOutcome.FAILED, request.outcome)

    def test_failed_send_puts_the_handler_back(self) -> None:
        handler = signal.getsignal(signal.SIGTSTP)
        request, _wakes = self._request()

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
        request, _wakes = self._request()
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
        self.assertFalse(request._restart_allowed)

    def test_keep_stopped_ends_the_claim_without_a_restart(self) -> None:
        request, _wakes = self._request()

        with request:
            request.stop_process()
            request.keep_stopped()

        self.assertEqual(SuspendOutcome.SIGNALLED, request.outcome)
        self.assertFalse(request._restart_allowed)
        with self.assertRaises(RuntimeError):
            request.keep_stopped()


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestRequestSuspendReplies(_SuspendTestCase):
    """The reply of request_suspend() comes from one published snapshot of the screen's state."""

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

    def test_inline_form_is_not_expired_by_a_slow_stop(self) -> None:
        screen = self.make_started_screen()
        screen.set_input_timeouts(max_wait=0)

        screen.request_suspend()
        with mock.patch.object(_posix_raw_display, "DEADLINE", -1.0):
            screen.get_input()

        self.assertEqual([(signal.SIGTSTP, signal.SIG_DFL, False)], self.signals.stops)
        self.assertTrue(screen.started)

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

    def test_request_without_a_form_is_dropped_before_the_stop(self) -> None:
        """No dispatcher off the main thread, and a dispatcher under get_input(): the screen keeps running."""
        dispatched: list[SuspendRequest] = []
        for options, in_thread in (({}, True), ({"suspend_dispatch": dispatched.append}, False)):
            with self.subTest(options=options, in_thread=in_thread):
                screen = self.make_started_screen(**options)
                screen.request_suspend()
                stops: list[bool] = []
                with (
                    mock.patch.object(screen, "stop", side_effect=lambda: stops.append(True)),
                    self.assertLogs(screen.logger, "WARNING"),
                ):
                    if in_thread:
                        thread = threading.Thread(target=screen.get_available_raw_input)
                        thread.start()
                        thread.join(10)
                    else:
                        screen.set_input_timeouts(max_wait=0)
                        screen.get_input()

                self.assertEqual([], stops)
                self.assertTrue(screen.started)
                self.assertEqual([], dispatched)
                self.assertEqual([], self.signals.stops)

    def test_handler_left_by_the_stop_without_a_form_restarts_at_once(self) -> None:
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


class _PausedLoop:
    """A MainLoop on a SelectEventLoop in the test's thread, with the watch callbacks called by the test."""

    def __init__(self, test: _SuspendTestCase, screen: Screen) -> None:
        self.screen = screen
        self.event_loop = urwid.SelectEventLoop()
        self.keys: list[str] = []
        self.filtered: list[list[typing.Any]] = []

        def input_filter(keys: list[typing.Any], _raw: list[int]) -> list[typing.Any]:
            self.filtered.append(keys)
            return keys

        self.loop = urwid.MainLoop(
            urwid.SolidFill(),
            screen=screen,
            event_loop=self.event_loop,
            handle_mouse=False,
            unhandled_input=self.keys.append,
            input_filter=input_filter,
        )
        self.loop.start()
        self.stopped = False
        test.addCleanup(self.stop)
        # pylint: disable-next=protected-access  # the loop's own wake-up descriptor
        self.thread_calls = self.loop._thread_calls.reader.fileno()

    def stop(self) -> None:
        if not self.stopped:
            self.stopped = True
            self.loop.stop()

    def watched(self) -> set[int]:
        """Return the descriptors the event loop watches, apart from the loop's own thread calls."""
        return set(self.event_loop._watch_files) - {self.thread_calls}

    def wake_watch(self) -> None:
        """Call what the event loop calls when the screen's wake-up socket is readable."""
        self.event_loop._watch_files[self.screen._resize_pipe_rd.fileno()]()

    def input_watch(self) -> None:
        """Call what the event loop calls when the terminal input is readable."""
        self.event_loop._watch_files[self.screen._input_fileno()]()

    def deadline_alarm(self) -> typing.Callable[[], typing.Any] | None:
        for _when, _seq, callback in self.event_loop._alarms:
            if getattr(callback, "func", None) == self.screen._on_suspend_deadline:
                return callback
        return None


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestDispatchAndPause(_SuspendTestCase):
    """The dispatch form: the request goes to suspend_dispatch and the loop runs on the control watch."""

    def _paused(
        self,
        dispatch: typing.Callable[[SuspendRequest], object] | None = None,
        *,
        loops: list[_PausedLoop] | None = None,
    ) -> tuple[_PausedLoop, collections.deque[SuspendRequest]]:
        """Run a loop, type two keys and request a suspend, which the read of those keys hands over.

        :param loops: gets the loop before the read, for a dispatcher that looks at it.
        """
        pending: collections.deque[SuspendRequest] = collections.deque()
        screen = self.make_started_screen(suspend_dispatch=dispatch or pending.append)
        run = _PausedLoop(self, screen)
        if loops is not None:
            loops.append(run)
        os.write(self.write_fd, b"ab")
        self.assertEqual(SuspendReply.RECORDED, screen.request_suspend())
        run.input_watch()
        return run, pending

    def test_pause_then_claim_restarts_with_the_keys_of_the_starting_read(self) -> None:
        order: list[str] = []
        pending: collections.deque[SuspendRequest] = collections.deque()
        loops: list[_PausedLoop] = []

        def dispatch(request: SuspendRequest) -> None:
            order.append(f"dispatched, started={loops[0].screen.started}")
            request.add_restart_callback(lambda _request: order.append(f"policy, watched={sorted(loops[0].watched())}"))
            pending.append(request)

        run, _unused = self._paused(dispatch, loops=loops)
        screen = run.screen
        wake_fd = screen._resize_pipe_rd.fileno()

        # during the pause
        self.assertIs(_State.PAUSED, screen._lifecycle.state)
        self.assertEqual({wake_fd}, run.watched())
        self.assertIsNotNone(run.deadline_alarm())
        self.assertEqual(SuspendReply.ALREADY_SUSPENDING, screen.request_suspend())
        written = len(self.writes)
        run.loop.draw_screen()
        self.assertEqual(written, len(self.writes))
        screen.notify_resize()
        run.wake_watch()
        self.assertEqual([], run.keys)
        self.assertEqual([], run.filtered)

        request = pending.popleft()
        with request as claimed:
            self.assertTrue(claimed)
            request.stop_process()
        self.assertEqual(SuspendOutcome.SIGNALLED, request.outcome)
        self.assertIs(_State.PAUSED, screen._lifecycle.state)
        run.wake_watch()

        self.assertIs(_State.ACTIVE, screen._lifecycle.state)
        self.assertTrue(screen.started)
        self.assertIsNone(run.deadline_alarm())
        self.assertEqual(["dispatched, started=False", f"policy, watched={[wake_fd]}"], order)
        self.assertIn(screen._input_fileno(), run.watched())
        run.input_watch()
        self.assertEqual(["a", "b", "window resize"], [key for keys in run.filtered for key in keys])
        self.assertEqual([(signal.SIGTSTP, signal.SIG_DFL, False)], self.signals.stops)

    def test_unclaimed_request_expires_and_the_screen_comes_back(self) -> None:
        run, pending = self._paused()
        alarm = run.deadline_alarm()
        self.assertIsNotNone(alarm)

        alarm()

        self.assertIs(_State.ACTIVE, run.screen._lifecycle.state)
        request = pending.popleft()
        with request as claimed:
            self.assertFalse(claimed)
        self.assertEqual(SuspendOutcome.EXPIRED, request.outcome)
        self.assertEqual([], self.signals.stops)

    def test_block_that_does_not_allow_the_restart_leaves_the_screen_stopped(self) -> None:
        """keep_stopped(), an exception from the block, and a failed handler restore; an error caught in it restarts."""

        def keep_stopped(request: SuspendRequest) -> None:
            request.stop_process()
            request.keep_stopped()

        def raise_after_the_stop(request: SuspendRequest) -> None:
            try:
                request.stop_process()
            finally:
                raise OSError("redirect_descriptors failed")

        def caught(request: SuspendRequest) -> None:
            try:
                raise OSError("handled")
            except OSError:
                request.stop_process()

        for block, restarts in ((keep_stopped, False), (raise_after_the_stop, False), (caught, True)):
            with self.subTest(block=block.__name__):
                callbacks: list[SuspendRequest] = []
                run, pending = self._paused()
                request = pending.popleft()
                request.add_restart_callback(callbacks.append)

                try:
                    with request:
                        block(request)
                except OSError:
                    pass
                run.wake_watch()

                self.assertEqual(restarts, run.screen.started)
                self.assertEqual([request] if restarts else [], callbacks)
                if restarts:
                    continue
                self.assertIs(_State.INACTIVE, run.screen._lifecycle.state)
                self.assertEqual(set(), run.watched())
                ran: list[bool] = []
                run.loop.set_alarm_in(0, lambda *_args: ran.append(True))
                # the first pass of a loop that did something only goes idle
                for _pass in range(3):
                    run.event_loop._loop()
                self.assertEqual([True], ran)
                run.screen.start()
                self.assertTrue(run.screen.started)

    def test_failed_handler_restore_leaves_the_screen_stopped(self) -> None:
        signal.signal(signal.SIGTSTP, lambda _signum, _frame: None)
        run, pending = self._paused()
        request = pending.popleft()
        real_signal = signal.signal

        def refuse_restore(signum: int, handler: typing.Any) -> typing.Any:
            if signum == signal.SIGTSTP and handler is not signal.SIG_DFL:
                raise OSError("restore refused")
            return real_signal(signum, handler)

        with mock.patch("signal.signal", side_effect=refuse_restore), self.assertRaises(OSError), request:
            request.stop_process()
        run.wake_watch()

        self.assertEqual(SuspendOutcome.RESTORE_FAILED, request.outcome)
        self.assertFalse(run.screen.started)
        self.assertIs(_State.INACTIVE, run.screen._lifecycle.state)

    def test_shutdown_while_the_main_thread_holds_the_claim(self) -> None:
        run, pending = self._paused()
        request = pending.popleft()
        callbacks: list[SuspendRequest] = []
        request.add_restart_callback(callbacks.append)
        self.assertTrue(request.__enter__())

        run.stop()

        self.assertFalse(run.screen.started)
        self.assertIs(_State.INACTIVE, run.screen._lifecycle.state)
        with self.assertRaises(RuntimeError):
            run.screen.start()
        request.__exit__(None, None, None)
        with self.assertRaises(BlockingIOError):
            run.screen._resize_pipe_rd.recv(16)
        self.assertEqual(SuspendOutcome.CANCELLED, request.outcome)
        self.assertEqual([], callbacks)
        run.screen.start()
        self.assertTrue(run.screen.started)

    def test_shutdown_while_pending_cancels_the_request(self) -> None:
        run, pending = self._paused()

        run.stop()

        request = pending.popleft()
        with request as claimed:
            self.assertFalse(claimed)
        self.assertEqual(SuspendOutcome.CANCELLED, request.outcome)
        self.assertFalse(run.screen.started)

    def test_start_while_pending_cancels_and_starts(self) -> None:
        run, pending = self._paused()

        run.screen.start()

        self.assertTrue(run.screen.started)
        self.assertIs(_State.ACTIVE, run.screen._lifecycle.state)
        self.assertEqual(SuspendOutcome.CANCELLED, pending.popleft().outcome)

    def test_start_refuses_a_claim_made_while_it_cancels(self) -> None:
        """The main thread claims between start()'s look at the request and its cancel: the screen stays stopped."""
        run, pending = self._paused()
        request = pending.popleft()
        real_cancel = SuspendRequest._cancel

        def claimed_first(cancelled: SuspendRequest) -> bool:
            self.assertTrue(cancelled.__enter__())
            return real_cancel(cancelled)

        with (
            mock.patch.object(SuspendRequest, "_cancel", autospec=True, side_effect=claimed_first),
            self.assertRaises(RuntimeError),
        ):
            run.screen.start()

        self.assertFalse(run.screen.started)
        request.__exit__(None, None, None)

    def test_restart_callback_that_stops_ends_the_way_back(self) -> None:
        for stopper in ("screen", "loop"):
            with self.subTest(stopper=stopper):
                run, pending = self._paused()
                request = pending.popleft()
                later: list[SuspendRequest] = []
                request.add_restart_callback(lambda _r: run.screen.stop() if stopper == "screen" else run.stop())
                request.add_restart_callback(later.append)
                with request:
                    request.stop_process()

                run.wake_watch()

                self.assertEqual([], later)
                self.assertFalse(run.screen.started)
                self.assertIs(_State.INACTIVE, run.screen._lifecycle.state)
                self.assertNotIn(run.screen._input_fileno(), run.watched())

    def test_restart_callback_that_raises_stops_the_screen_after_the_others(self) -> None:
        run, pending = self._paused()
        request = pending.popleft()
        later: list[SuspendRequest] = []
        request.add_restart_callback(lambda _r: (_ for _ in ()).throw(ValueError("policy failed")))
        request.add_restart_callback(later.append)
        with request:
            request.stop_process()

        with self.assertRaisesRegex(ValueError, "policy failed"):
            run.wake_watch()

        self.assertEqual([request], later)
        self.assertFalse(run.screen.started)
        self.assertIs(_State.INACTIVE, run.screen._lifecycle.state)

    def test_dispatcher_that_raises_before_the_claim_lets_the_loop_go_on(self) -> None:
        def dispatch(_request: SuspendRequest) -> None:
            raise ValueError("dispatch failed")

        pending: collections.deque[SuspendRequest] = collections.deque()
        screen = self.make_started_screen(suspend_dispatch=lambda request: (pending.append(request), dispatch(request)))
        run = _PausedLoop(self, screen)
        os.write(self.write_fd, b"ab")
        screen.request_suspend()

        with self.assertLogs(screen.logger, "ERROR"):
            run.input_watch()

        self.assertTrue(screen.started)
        self.assertEqual(SuspendOutcome.CANCELLED, pending.popleft().outcome)
        os.write(self.write_fd, b"c")
        run.input_watch()
        self.assertEqual(["a", "b", "window resize", "c"], [key for keys in run.filtered for key in keys])

    def test_dispatcher_that_raises_after_the_claim_waits_for_the_claim(self) -> None:
        claims: list[SuspendRequest] = []

        def dispatch(request: SuspendRequest) -> None:
            request.__enter__()
            claims.append(request)
            raise ValueError("wake-up write failed")

        screen = self.make_started_screen(suspend_dispatch=dispatch)
        run = _PausedLoop(self, screen)
        screen.request_suspend()
        with self.assertLogs(screen.logger, "ERROR"):
            run.input_watch()
        self.assertIs(_State.PAUSED, screen._lifecycle.state)

        request = claims.pop()
        request.stop_process()
        request.__exit__(None, None, None)
        run.wake_watch()

        self.assertTrue(screen.started)
        os.write(self.write_fd, b"c")
        run.input_watch()
        self.assertIn("c", [key for keys in run.filtered for key in keys])

    def test_dispatcher_that_raises_exit_main_loop_lets_the_request_go(self) -> None:
        pending: collections.deque[SuspendRequest] = collections.deque()

        def dispatch(request: SuspendRequest) -> None:
            pending.append(request)
            raise urwid.ExitMainLoop

        screen = self.make_started_screen(suspend_dispatch=dispatch)
        run = _PausedLoop(self, screen)
        screen.request_suspend()

        with self.assertRaises(urwid.ExitMainLoop):
            run.input_watch()

        self.assertIs(_State.INACTIVE, screen._lifecycle.state)
        self.assertEqual(SuspendOutcome.CANCELLED, pending.popleft().outcome)

    def test_request_recorded_while_main_loop_starts_is_dispatched(self) -> None:
        """MainLoop.start() starts the screen before it hooks the input, so the request waits for the first read."""
        pending: collections.deque[SuspendRequest] = collections.deque()
        screen = self.make_started_screen(suspend_dispatch=pending.append)
        screen.stop()
        replies: list[SuspendReply] = []

        with mock.patch.object(
            screen, "_detect_terminal_modes", side_effect=lambda: replies.append(screen.request_suspend())
        ):
            run = _PausedLoop(self, screen)
        run.wake_watch()

        self.assertEqual([SuspendReply.RECORDED], replies)
        self.assertEqual(1, len(pending))
        self.assertIs(_State.PAUSED, screen._lifecycle.state)
