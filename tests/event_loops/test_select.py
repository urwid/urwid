from __future__ import annotations

import errno
import gc
import selectors
import unittest
from unittest import mock

import urwid
from tests.event_loops.util import (
    AlarmFairnessTestMixin,
    ClosingSocketPair,
    EventLoopTestMixin,
    MainLoopTestMixin,
    StaleReadyWatchTestMixin,
)
from tests.util import TtyRefusingSelector


class SelectEventLoopTest(
    unittest.TestCase,
    EventLoopTestMixin,
    StaleReadyWatchTestMixin,
    AlarmFairnessTestMixin,
    MainLoopTestMixin,
):
    nested_run_refused = False

    def setUp(self):
        self.evl = urwid.SelectEventLoop()

    def _poll_once(self) -> None:
        """Run one iteration of the loop."""
        self.evl._loop()

    def test_watch_registered_with_a_file_object_is_called(self):
        """A watch registered with an object that has fileno() is found again when its descriptor is ready."""
        called = []
        with ClosingSocketPair() as (rd, wr):
            self.evl.watch_file(rd, lambda: called.append("ready"))
            wr.send(b"x")

            self._poll_once()

        self.assertEqual(["ready"], called)

    def test_watch_refused_by_the_default_selector_is_called(self):
        """A watch the default selector refuses with EINVAL, as kqueue on macOS refuses /dev/tty, is still called.

        The refused selector is closed, so the fallback on every pass leaks no descriptor.
        """
        gc.collect()  # see TtyRefusingSelector
        called = []
        with (
            ClosingSocketPair() as (rd, wr),
            mock.patch.object(selectors, "DefaultSelector", TtyRefusingSelector),
            mock.patch.object(
                TtyRefusingSelector,
                "close",
                autospec=True,
                side_effect=selectors.SelectSelector.close,
            ) as refused_close,
        ):
            self.evl.watch_file(rd.fileno(), lambda: called.append("ready"))
            wr.send(b"x")

            self._poll_once()

        self.assertEqual(["ready"], called)
        refused_close.assert_called_once()

    def test_watch_refused_with_another_error_is_raised(self):
        """Only EINVAL selects the fallback: any other error from registering a watch propagates."""
        refused = mock.Mock(side_effect=OSError(errno.EBADF, "Bad file descriptor"))
        with ClosingSocketPair() as (rd, _wr), mock.patch.object(selectors.DefaultSelector, "register", refused):
            self.evl.watch_file(rd.fileno(), lambda: None)

            with self.assertRaises(OSError) as ctx:
                self._poll_once()

        self.assertEqual(errno.EBADF, ctx.exception.errno)
