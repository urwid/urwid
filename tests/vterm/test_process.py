from __future__ import annotations

import errno
import fcntl
import gc
import itertools
import os
import pty
import signal
import struct
import sys
import termios
import typing
import unittest
import weakref
from unittest import mock

import urwid
import urwid.ansi_parser
import urwid.vterm
from tests.util import NonExternalLoopScreen, pipe_terminal
from tests.vterm.util import FAKE_MASTER_FD, IS_WINDOWS, TermTestBase, forbidden

IS_CPYTHON = sys.implementation.name == "cpython"


class _ChildExit(BaseException):
    """Raised by the patched ``os._exit``, so the forked-child branch ends without ending the test process."""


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
                    mock.patch("urwid.vterm.time.monotonic", side_effect=itertools.count(step=0.05)),
                    mock.patch("urwid.vterm.time.sleep"),
                ):
                    self.term.terminate()
                self.assertEqual(self.pty.signals_sent, sent)
                self.assertEqual(self.pty.reaped, reaped)
                self.assertEqual(self.term.exit_status, exit_status)
                self.assertTrue(self.pty.closed)

    def test_exit_status_is_set_before_closed(self) -> None:
        """Give a ``"closed"`` handler the exit status of the child whose output ended."""
        seen: list[int | None] = []
        urwid.connect_signal(self.term, "closed", lambda _widget: seen.append(self.term.exit_status))
        self.assertIsNone(self.term.exit_status)
        self.pty.exited = True
        self.pty.wait_status = 1 << 8
        self.term.feed()
        self.assertEqual(seen, [1])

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
        typing.cast("mock.Mock", urwid.vterm.fcntl.fcntl).assert_not_called()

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
        """A loop started a second time gets a new watch, and the one of its first start is removed."""
        term = self._default_terminal()
        loop, event_loop = self._loop_on()
        for _ in range(2):
            with loop.start():
                term.render(self.termsize)
                term.render(self.termsize)

        self.assertEqual(2, len(self._pty_watches(event_loop)))
        self.assertEqual(1, len(self._pty_removals(event_loop)))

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
        """Mark a terminal that never spawned its child as terminated without touching any process."""
        term = urwid.Terminal(["/bin/false"])
        term.terminate()
        self.assertTrue(term.terminated)
        self.assertEqual(self.pty.signals_sent, [])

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
        """Exit the forked child with status 127 when the command cannot be run, instead of returning to the caller."""
        term = urwid.Terminal(["/nonexistent"])
        with (
            mock.patch("urwid.vterm.pty.fork", return_value=(0, FAKE_MASTER_FD)),
            mock.patch("urwid.vterm.os.execvpe", side_effect=FileNotFoundError(errno.ENOENT, "No such file")),
            mock.patch("urwid.vterm.os._exit", side_effect=_ChildExit) as exit_,
            mock.patch("urwid.vterm.os.write") as write,
            self.assertRaises(_ChildExit),
        ):
            term.spawn()
        exit_.assert_called_once_with(127)
        write.assert_called_once_with(2, b"/nonexistent: No such file\r\n")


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
        term.master = master
        with (
            mock.patch.object(term, "spawn"),
            mock.patch("urwid.vterm.os.kill", side_effect=forbidden("os.kill")),
            mock.patch("urwid.vterm.os.killpg", side_effect=forbidden("os.killpg")),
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
