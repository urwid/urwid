from __future__ import annotations

import errno
import os
import signal
import threading
import types
import unittest
from unittest import mock

from tests.vterm.util import FAKE_MASTER_FD, FAKE_PID, IS_WINDOWS, TermTestBase, forbidden
from urwid.vterm import _pty

try:
    import fcntl
    import termios

    from urwid.vterm import _ctty
except ImportError:  # Windows, where the tests that use them skip themselves
    fcntl = termios = _ctty = None  # type: ignore[assignment]

MASTER, CHILD_SIDE = 101, 102
PIPE_READ, PIPE_WRITE = 103, 104
PYTHON = "/usr/bin/python3"
# PyPy has no posix_spawn() and no constant for its file actions; start_child() forks there
DUP2 = getattr(os, "POSIX_SPAWN_DUP2", 1)
TERMINAL_SIGNALS = sorted(int(s) for s in _ctty.TERMINAL_SIGNALS) if _ctty is not None else []


@unittest.skipIf(IS_WINDOWS, "Windows has no pty")
class StartChildTest(unittest.TestCase):
    """start_child() starts a command on a new pty through the helper, with no code of this process in the child."""

    def start(
        self,
        command: object,
        env: dict[str, str],
        *,
        executable: str = PYTHON,
        frozen: bool = False,
        helper_exists: bool = True,
        has_posix_spawn: bool = True,
        blocked: frozenset[int] = frozenset(),
        pty_fds: tuple[int, int] = (MASTER, CHILD_SIDE),
        pipe_fds: tuple[int, int] = (PIPE_READ, PIPE_WRITE),
        calls: mock.Mock | None = None,
        **effects: BaseException,
    ) -> tuple[tuple[int, int, int] | None, mock.Mock]:
        """Call start_child() with the system calls mocked, and return its result and the calls in their order.

        *calls* records the calls, also when start_child() raises; *effects* are the exceptions the named calls raise.
        A descriptor moved off those the child gets becomes 105, then 106.
        """
        calls = calls or mock.Mock()
        calls.openpty.return_value = pty_fds
        calls.pipe.return_value = pipe_fds
        calls.ioctl.return_value = 0
        calls.fcntl.side_effect = [105, 106]
        calls.pthread_sigmask.return_value = set(blocked)
        calls.posix_spawn.return_value = 4242
        for name, effect in effects.items():
            getattr(calls, name).side_effect = effect
        # _pty's own view of os, so the real module stays as it is for every other thread
        os_names = dict(
            vars(os),
            path=types.SimpleNamespace(isfile=lambda _path: helper_exists),
            openpty=calls.openpty,
            pipe=calls.pipe,
            set_blocking=calls.set_blocking,
            close=calls.close,
            fork=mock.Mock(side_effect=AssertionError("forked")),
        )
        if has_posix_spawn:
            os_names.update(posix_spawn=calls.posix_spawn, POSIX_SPAWN_DUP2=DUP2)
        else:
            os_names.pop("posix_spawn", None)
        with (
            mock.patch.object(_pty, "os", types.SimpleNamespace(**os_names)),
            mock.patch.object(_pty.sys, "executable", executable),
            mock.patch.object(_pty.sys, "frozen", frozen, create=True),
            mock.patch("urwid.vterm._pty.fcntl.ioctl", calls.ioctl),
            mock.patch("urwid.vterm._pty.fcntl.fcntl", calls.fcntl),
            mock.patch("urwid.vterm._pty.signal.pthread_sigmask", calls.pthread_sigmask),
            mock.patch("urwid.vterm._pty.pty.fork", side_effect=AssertionError("forked")),
        ):
            return _pty.start_child(command, env, 100, 30), calls  # type: ignore[arg-type]

    def test_start_runs_the_helper(self) -> None:
        """Run the helper with the command, the caller's LC_CTYPE and the pty as the standard streams.

        The terminal's signals this process does not block already are blocked for the helper, and listed for it.
        The helper gets the write end of a pipe as descriptor 3; this process keeps the read end, non-blocking.
        The size is set before the child starts, and this process keeps only the master and the read end.
        """
        terminal = TERMINAL_SIGNALS
        for label, env, blocked, lc_ctype, listed in (
            ("no LC_CTYPE", {"TERM": "xterm"}, frozenset(), "-", terminal),
            ("LC_CTYPE set", {"TERM": "xterm", "LC_CTYPE": "C"}, frozenset(), "=C", terminal),
            (
                "SIGINT blocked already",
                {"TERM": "xterm"},
                frozenset({signal.SIGINT, signal.SIGUSR1}),
                "-",
                [s for s in terminal if s != signal.SIGINT],
            ),
        ):
            with self.subTest(label):
                started, calls = self.start(["vi", "notes"], env, blocked=blocked)

                self.assertEqual((4242, MASTER, PIPE_READ), started)
                marker = ",".join(str(s) for s in listed)
                spawn = mock.call.posix_spawn(
                    PYTHON,
                    [PYTHON, "-I", "-S", _pty._CTTY_HELPER, lc_ctype, marker, "vi", "notes"],
                    env,
                    file_actions=[*[(DUP2, CHILD_SIDE, fd) for fd in (0, 1, 2)], (DUP2, PIPE_WRITE, 3)],
                    setsigmask=set(blocked) | set(listed),
                )
                names = [name for name, _args, _kwargs in calls.mock_calls]
                self.assertIn(spawn, calls.mock_calls)
                self.assertIn(mock.call.set_blocking(PIPE_READ, False), calls.mock_calls)
                self.assertLess(names.index("ioctl"), names.index("posix_spawn"))
                self.assertCountEqual(
                    [mock.call.close(CHILD_SIDE), mock.call.close(PIPE_WRITE)],
                    [c for c in calls.mock_calls if c[0] == "close"],
                )

    def test_child_fds_are_moved_above_those_the_child_gets(self) -> None:
        """Move a child end that got descriptor 0 to 3 above them, so no dup2() overwrites it or keeps close-on-exec."""
        started, calls = self.start(["vi"], {}, pty_fds=(MASTER, 1), pipe_fds=(PIPE_READ, 3))

        self.assertEqual((4242, MASTER, PIPE_READ), started)
        self.assertEqual(
            [mock.call.fcntl(1, fcntl.F_DUPFD_CLOEXEC, 4), mock.call.fcntl(3, fcntl.F_DUPFD_CLOEXEC, 4)],
            calls.fcntl.call_args_list,
        )
        self.assertEqual(
            [*[(DUP2, 105, fd) for fd in (0, 1, 2)], (DUP2, 106, 3)],
            calls.posix_spawn.call_args.kwargs["file_actions"],
        )
        self.assertCountEqual(
            [mock.call.close(fd) for fd in (1, 3, 105, 106)],
            [c for c in calls.mock_calls if c[0] == "close"],
        )

    def test_nothing_started_where_the_helper_cannot_run_the_command(self) -> None:
        """Start nothing where the helper cannot run or cannot take the command; fork_child() then reports it."""
        refused = OSError(errno.E2BIG, "Argument list too long")
        for label, command, options, opened in (
            ("frozen application", ["vi"], {"frozen": True}, False),
            ("no interpreter", ["vi"], {"executable": ""}, False),
            ("helper not a file, as in a zip import", ["vi"], {"helper_exists": False}, False),
            ("no posix_spawn(), as on PyPy", ["vi"], {"has_posix_spawn": False}, False),
            ("command given as a string", "vi notes", {}, False),
            ("argument with a NUL", ["vi", "a\0b"], {"posix_spawn": ValueError("embedded null byte")}, True),
            ("argument that is no path", ["vi", 3], {"posix_spawn": TypeError("expected str")}, True),
            ("interpreter not started", ["vi"], {"posix_spawn": refused}, True),
        ):
            with self.subTest(label):
                result, calls = self.start(command, {}, **options)  # type: ignore[arg-type]

                self.assertIsNone(result)
                self.assertEqual(opened, calls.openpty.called)
                self.assertCountEqual(
                    [mock.call.close(fd) for fd in (MASTER, CHILD_SIDE, PIPE_READ, PIPE_WRITE) if opened],
                    [c for c in calls.mock_calls if c[0] == "close"],
                )

    def test_failed_setup_closes_everything_opened(self) -> None:
        """Close both sides of the pty and both ends of the pipe, and raise, when the setup fails."""
        failure = OSError(errno.EIO, "refused")
        for label, pty_fds, failing, closed in (
            ("size", (MASTER, CHILD_SIDE), "ioctl", [MASTER, CHILD_SIDE, PIPE_READ, PIPE_WRITE]),
            ("move off a standard stream", (MASTER, 1), "fcntl", [MASTER, 1, PIPE_READ, PIPE_WRITE]),
            ("pipe", (MASTER, CHILD_SIDE), "pipe", [MASTER, CHILD_SIDE]),
        ):
            with self.subTest(label):
                calls = mock.Mock()
                with self.assertRaises(OSError) as raised:
                    self.start(["vi"], {}, pty_fds=pty_fds, calls=calls, **{failing: failure})

                self.assertIs(failure, raised.exception)
                self.assertCountEqual(
                    [mock.call.close(fd) for fd in closed],
                    [c for c in calls.mock_calls if c[0] == "close"],
                )


@unittest.skipIf(IS_WINDOWS, "Windows has no pty")
class PtyTransportStartTest(unittest.TestCase):
    """PtyTransport starts a command without fork() and forks only for a callable or what start_child() leaves."""

    def test_start_forks_only_where_start_child_does_not_start(self) -> None:
        """Start a command through start_child(), and fork for a callable or when start_child() returns None.

        A command starts with pty.fork and os.fork failing, so no code of this process runs in its child.
        """
        for label, command, started, forked in (
            ("command list", ["vi"], (4242, MASTER, PIPE_READ), False),
            ("callable", lambda: None, None, True),
            ("command start_child() leaves", ["vi"], None, True),
        ):
            with self.subTest(label):
                transport = _pty.PtyTransport(command, {"TERM": "xterm"})
                fork = mock.Mock(return_value=(4343, MASTER)) if forked else mock.Mock(side_effect=AssertionError)
                with (
                    mock.patch("urwid.vterm._pty.start_child", return_value=started) as start_child,
                    mock.patch("urwid.vterm._pty.pty.fork", fork),
                    mock.patch("urwid.vterm._pty.os.fork", side_effect=AssertionError("forked")),
                    mock.patch("urwid.vterm._pty.fcntl.fcntl", return_value=0),
                    mock.patch("urwid.vterm._pty.fcntl.ioctl", return_value=0) as ioctl,
                    # the pids are made up: a failure that ends the child must not signal a real process
                    mock.patch("urwid.vterm._pty.os.kill", side_effect=forbidden("os.kill")),
                    mock.patch("urwid.vterm._pty.os.killpg", side_effect=forbidden("os.killpg")),
                    mock.patch("urwid.vterm._pty.signal.pthread_kill", side_effect=forbidden("signal.pthread_kill")),
                ):
                    transport.start(100, 30)

                self.assertEqual(4343 if forked else 4242, transport.pid)
                self.assertEqual(MASTER, transport.master)
                self.assertEqual(None if forked else PIPE_READ, transport._hold and transport._hold[0])
                self.assertEqual(not callable(command), start_child.called)
                # start_child() sets the size before its child starts; a forked child gets it right after the fork
                self.assertEqual(forked, ioctl.called)

    def test_failed_start_closes_the_pipe_and_ends_the_child(self) -> None:
        """Close the pipe from start_child() and end its child when the start fails after it."""
        transport = _pty.PtyTransport(["vi"], {"TERM": "xterm"})
        failure = OSError(errno.EBADF, "refused")
        close = mock.Mock()
        with (
            mock.patch("urwid.vterm._pty.start_child", return_value=(4242, MASTER, PIPE_READ)),
            mock.patch("urwid.vterm._pty.fcntl.fcntl", side_effect=failure),
            # _pty's own view of os, so the real module stays as it is for every other thread
            mock.patch.object(_pty, "os", types.SimpleNamespace(**dict(vars(os), close=close))),
            mock.patch("urwid.vterm._pty.end_child") as end_child,
            self.assertRaises(OSError),
        ):
            transport.start(100, 30)

        close.assert_called_once_with(PIPE_READ)
        end_child.assert_called_once_with(4242, MASTER, mock.ANY)
        self.assertIsNone(transport.pid)


@unittest.skipIf(IS_WINDOWS, "Windows has no pty")
class PtyTransportWriteTest(unittest.TestCase):
    """PtyTransport holds input back until the child has taken the pty."""

    def test_write_waits_for_the_child_to_take_the_pty(self) -> None:
        """Take nothing until the pipe from start_child() reaches end of file or the wait's limit passes.

        Then the pipe is closed, and input is written from then on.
        """
        for label, reads, times, taken in (
            ("pipe ends", [BlockingIOError(), b""], [10.0], [0, 3, 3]),
            ("limit passes", [BlockingIOError(), BlockingIOError()], [10.0, 12.0], [0, 3, 3]),
        ):
            with self.subTest(label):
                transport = _pty.PtyTransport(["vi"], {})
                transport.pid, transport.master, transport._hold = 4242, MASTER, (PIPE_READ, 12.0)
                read, close = mock.Mock(side_effect=reads), mock.Mock()
                with (
                    # _pty's own views of os and time, so the real modules stay as they are for every other thread
                    mock.patch.object(_pty, "os", types.SimpleNamespace(**dict(vars(os), read=read, close=close))),
                    mock.patch.object(_pty, "time", types.SimpleNamespace(monotonic=mock.Mock(side_effect=times))),
                    mock.patch("urwid.vterm._pty.write", side_effect=lambda _fd, data: len(data)) as write,
                ):
                    self.assertEqual(taken, [transport.write(b"abc") for _ in range(3)])

                self.assertEqual([mock.call(PIPE_READ, 1)] * 2, read.call_args_list)
                close.assert_called_once_with(PIPE_READ)
                self.assertEqual([mock.call(MASTER, b"abc")] * 2, write.call_args_list)
                self.assertIsNone(transport._hold)

    def test_close_closes_the_pipe_still_waited_on(self) -> None:
        """Close the pipe from start_child() with the transport when the child never took the pty."""
        transport = _pty.PtyTransport(["vi"], {})
        transport._hold = (PIPE_READ, 12.0)
        close = mock.Mock()
        with mock.patch.object(_pty, "os", types.SimpleNamespace(**dict(vars(os), close=close))):
            transport.close()

        close.assert_called_once_with(PIPE_READ)
        self.assertIsNone(transport._hold)

    def test_close_waits_for_a_write_on_another_thread(self) -> None:
        """Close the master only once a write running on another thread has returned, and write nothing after."""
        transport = _pty.PtyTransport(["vi"], {})
        transport.pid, transport.master = 4242, MASTER
        writing, release = threading.Event(), threading.Event()
        events: list[str] = []

        def slow_write(_master: int, data: bytes) -> int:
            writing.set()
            release.wait(5)
            events.append("write returned")
            return len(data)

        with (
            mock.patch.object(_pty, "_CLOSE_WAIT", 30.0),
            mock.patch.object(_pty, "write", side_effect=slow_write) as write,
            mock.patch.object(_pty, "end_child", side_effect=lambda *_args, **_kwargs: events.append("closed")),
        ):
            writer = threading.Thread(target=transport.write, args=(b"abc",))
            writer.start()
            self.assertTrue(writing.wait(5))
            closer = threading.Thread(target=transport.close)
            closer.start()
            # the closer waits for the write here, or has closed the master under it
            closer.join(0.2)
            release.set()
            writer.join(5)
            closer.join(5)
            self.assertEqual(["write returned", "closed"], events)
            with self.assertRaises(_pty.SessionClosedError):
                transport.write(b"x")

        write.assert_called_once_with(MASTER, b"abc")


@unittest.skipIf(IS_WINDOWS, "Windows has no pty")
class HeldInputTest(TermTestBase):
    """A Terminal keeps the input typed while its child takes the pty, and sends it in order afterwards."""

    def test_input_typed_while_held_is_written_in_order(self) -> None:
        """Keep keys typed before the child closes its end of the pipe, then write them before later keys."""
        read_end, write_end = os.pipe()
        os.set_blocking(read_end, False)
        child_end_open = [True]

        def close_child_end() -> None:
            """Close the write end once: as the child does when it has taken the pty, or at the test's end."""
            if child_end_open:
                child_end_open.clear()
                os.close(write_end)

        self.addCleanup(close_child_end)
        with (
            mock.patch("urwid.vterm._pty.start_child", return_value=(FAKE_PID, FAKE_MASTER_FD, read_end)),
            # no deadline within the test, however slow the machine
            mock.patch("urwid.vterm._pty._HOLD_LIMIT", 3600.0),
        ):
            self.restart()

            for key in ("a", "b"):
                self.term.keypress(self.termsize, key)
            self.assertEqual(b"", bytes(self.pty.from_widget))

            close_child_end()  # the child has taken the pty
            self.term.keypress(self.termsize, "c")

        self.assertEqual(b"abc", bytes(self.pty.from_widget))


@unittest.skipIf(IS_WINDOWS, "Windows has no pty")
class CttyHelperTest(unittest.TestCase):
    """The helper takes the controlling terminal and replaces itself with the command."""

    def run_main(
        self,
        argv: list[str] | None,
        *,
        ignored: frozenset[int] = frozenset(),
        **effects: BaseException,
    ) -> tuple[int, mock.Mock, dict[str, str]]:
        """Run the helper's main() with its system calls mocked; return its result, the calls, and the environment.

        *ignored* are the signals ignored when the helper started; *effects* the exceptions the named calls raise.
        """
        calls = mock.Mock()
        calls.getsignal.side_effect = lambda s: signal.SIG_IGN if s in ignored else signal.SIG_DFL
        for name, effect in effects.items():
            getattr(calls, name).side_effect = effect
        environ = {"LC_CTYPE": "C.UTF-8", "TERM": "xterm"}
        with (
            mock.patch("urwid.vterm._ctty.signal.signal", calls.signal),
            mock.patch("urwid.vterm._ctty.signal.getsignal", calls.getsignal),
            mock.patch("urwid.vterm._ctty.signal.pthread_sigmask", calls.pthread_sigmask),
            mock.patch("urwid.vterm._ctty.os.setsid", calls.setsid),
            mock.patch("urwid.vterm._ctty.fcntl.ioctl", calls.ioctl),
            mock.patch("urwid.vterm._ctty.os.execvp", calls.execvp),
            # descriptor 3 of the test process is not the helper's pipe end
            mock.patch("urwid.vterm._ctty.os.close", calls.close),
            mock.patch("urwid.vterm._ctty.os.write", calls.write),
            mock.patch.dict("urwid.vterm._ctty.os.environ", environ, clear=True),
            mock.patch.object(_ctty.sys, "argv", ["_ctty.py", "-", "-", "vi", "notes"]),
        ):
            status = _ctty.main(argv)
            return status, calls, dict(_ctty.os.environ)

    def test_main(self) -> None:
        """Restore the caller's LC_CTYPE and signals, take the terminal in a session of its own, then run the command.

        A signal pending from the caller's terminal is discarded before it is unblocked.
        A failure is reported on standard error with status 127.
        """
        sigint, sigtstp = int(signal.SIGINT), int(signal.SIGTSTP)
        python_defaults = [
            mock.call.signal(signal.SIGPIPE, signal.SIG_DFL),
            mock.call.signal(signal.SIGXFSZ, signal.SIG_DFL),
        ]

        def started(*blocked: int, ignored: frozenset[int] = frozenset()) -> list[mock._Call]:
            """Return the calls up to the exec, for the signals *blocked* by the caller."""
            return [
                *python_defaults,
                *[mock.call.getsignal(n) for n in TERMINAL_SIGNALS],
                mock.call.setsid(),
                *[
                    call
                    for number in TERMINAL_SIGNALS
                    for call in (
                        mock.call.signal(number, signal.SIG_IGN),
                        *([] if number in ignored else [mock.call.signal(number, signal.SIG_DFL)]),
                    )
                ],
                mock.call.pthread_sigmask(signal.SIG_UNBLOCK, frozenset(blocked)),
                mock.call.ioctl(0, termios.TIOCSCTTY, 0),
            ]

        took = mock.call.close(_ctty.PTY_TAKEN_FD)

        run = mock.call.execvp("vi", ("vi", "notes"))
        refused = b"urwid-terminal: the pty cannot be the controlling terminal: Operation not permitted\r\n"
        for label, argv, options, expected_calls, lc_ctype in (
            ("caller had no LC_CTYPE", ["-", "-", "vi", "notes"], {}, [*started(), took, run], None),
            ("caller had LC_CTYPE", ["=C", "-", "vi", "notes"], {}, [*started(), took, run], "C"),
            ("arguments of the process", None, {}, [*started(), took, run], None),
            (
                "terminal signals blocked by the caller",
                ["-", f"{sigint},{sigtstp}", "vi", "notes"],
                {},
                [*started(sigint, sigtstp), took, run],
                None,
            ),
            (
                "a listed signal ignored by the caller",
                ["-", f"{sigint},{sigtstp}", "vi", "notes"],
                {"ignored": frozenset({sigtstp})},
                [*started(sigint, sigtstp, ignored=frozenset({sigtstp})), took, run],
                None,
            ),
            (
                "SIGINT ignored by the caller",
                ["-", "-", "vi", "notes"],
                {"ignored": frozenset({sigint})},
                [*started(ignored=frozenset({sigint})), took, run],
                None,
            ),
            (
                "command not found",
                ["-", "-", "vi", "notes"],
                {"execvp": OSError(errno.ENOENT, "No such file or directory")},
                [*started(), took, run, mock.call.write(2, b"vi: No such file or directory\r\n")],
                None,
            ),
            (
                "terminal refused",
                ["-", "-", "vi", "notes"],
                {"ioctl": OSError(errno.EPERM, "Operation not permitted")},
                [*started(), mock.call.write(2, refused)],
                None,
            ),
            (
                "standard error gone",
                ["-", "-", "vi", "notes"],
                {"execvp": OSError(errno.ENOENT, "No such file"), "write": OSError(errno.EIO, "gone")},
                [*started(), took, run, mock.call.write(2, b"vi: No such file\r\n")],
                None,
            ),
            (
                "malformed LC_CTYPE marker",
                ["C", "-", "vi"],
                {},
                [mock.call.write(2, b"urwid-terminal: not a LC_CTYPE marker: C\r\n")],
                "C.UTF-8",
            ),
            ("no command", ["-", "-"], {}, [], "C.UTF-8"),
        ):
            with self.subTest(label):
                status, calls, environ = self.run_main(argv, **options)  # type: ignore[arg-type]

                self.assertEqual(expected_calls, calls.mock_calls)
                self.assertEqual(_ctty.NOT_STARTED, status)
                self.assertEqual(lc_ctype, environ.get("LC_CTYPE"))


if __name__ == "__main__":
    unittest.main()
