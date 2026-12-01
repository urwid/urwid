from __future__ import annotations

import signal
import unittest

import urwid
from tests.event_loops.util import IS_WINDOWS, ClosingSocketPair, EventLoopTestMixin

try:
    import gi.repository
except ImportError:
    GLIB_AVAILABLE = False
else:
    GLIB_AVAILABLE = True


@unittest.skip("Unstable test: race conditions happens")
@unittest.skipUnless(GLIB_AVAILABLE, "GLIB unavailable")
class GLibEventLoopTest(unittest.TestCase, EventLoopTestMixin):
    def setUp(self):
        self.evl = urwid.GLibEventLoop()

    def test_error(self):
        evl = self.evl
        evl.alarm(0, lambda: 1 / 0)  # Simulate error in event loop
        self.assertRaises(ZeroDivisionError, evl.run)


@unittest.skipUnless(GLIB_AVAILABLE, "GLIB unavailable")
class GLibWithoutRunningLoopTest(unittest.TestCase):
    """Alarm, idle callback and watch handling, exercised without running the GLib main loop."""

    # pylint: disable=protected-access  # the loop's state is read and driven directly instead of by a running loop

    def setUp(self) -> None:
        """Create the event loop under test."""
        self.evl = urwid.GLibEventLoop()

    def test_idle_callback_may_change_the_idle_callbacks(self) -> None:
        """An idle callback that removes itself and adds another does not break the idle pass."""
        evl = self.evl
        out: list[str] = []
        handles: list[int] = []

        def once() -> None:
            out.append("once")
            evl.remove_enter_idle(handles[0])
            handles.append(evl.enter_idle(lambda: out.append("waiting")))

        handles.append(evl.enter_idle(once))
        evl._glib_idle_callback()
        evl._glib_idle_callback()
        self.assertEqual(["once", "waiting"], out)

    def test_watch_file_twice_replaces_the_watch(self) -> None:
        """A second watch on one descriptor removes the first watch's GLib source."""
        from gi.repository import GLib

        with ClosingSocketPair() as (rd, _wr):
            self.evl.watch_file(rd.fileno(), lambda: None)
            first_source = self.evl._watch_files[rd.fileno()]
            handle = self.evl.watch_file(rd.fileno(), lambda: None)
            try:
                self.assertIsNone(GLib.MainContext.default().find_source_by_id(first_source))
            finally:
                self.evl.remove_watch_file(handle)

    def dispatch_ready_sources(self) -> None:
        """Run the GLib sources that are ready now, as one pass of a running loop would."""
        from gi.repository import GLib

        context = GLib.MainContext.default()
        for _ in range(100):  # Bounded, so a source that stays ready fails the test instead of hanging it.
            if not context.pending():
                return
            context.iteration(False)
        self.fail("GLib sources stayed ready")

    def test_fired_alarm_is_not_pending(self) -> None:
        """An alarm that fired is neither tracked nor removable, also from its own callback."""
        evl = self.evl
        out: list[bool] = []
        handle = evl.alarm(0, lambda: out.append(evl.remove_alarm(handle)))
        self.dispatch_ready_sources()
        self.assertEqual([False], out)
        self.assertFalse(evl.remove_alarm(handle))
        self.assertEqual(set(), evl._alarms)

    def test_remove_pending_alarm(self) -> None:
        """Removing a pending alarm destroys its source and succeeds only once."""
        from gi.repository import GLib

        handle = self.evl.alarm(3600, lambda: None)
        self.assertTrue(self.evl.remove_alarm(handle))
        self.assertIsNone(GLib.MainContext.default().find_source_by_id(handle[0]))
        self.assertFalse(self.evl.remove_alarm(handle))

    def test_remove_alarm_removed_by_glib(self) -> None:
        """An alarm whose source was removed with GLib.source_remove() is no longer pending."""
        from gi.repository import GLib

        handle = self.evl.alarm(3600, lambda: None)
        GLib.source_remove(handle[0])
        self.assertFalse(self.evl.remove_alarm(handle))

    def test_idle_callback_error_keeps_idle_scheduling(self) -> None:
        """An idle callback that raises does not leave idle scheduling switched off."""
        evl = self.evl
        evl.enter_idle(lambda: 1 / 0)
        self.assertRaises(ZeroDivisionError, evl._glib_idle_callback)
        self.assertFalse(evl._glib_idle_enabled)


@unittest.skipUnless(GLIB_AVAILABLE, "GLIB unavailable")
@unittest.skipIf(IS_WINDOWS, "GLib.unix_signal_add is POSIX-only")
class GLibSignalHandlerTest(unittest.TestCase):
    def test_invalid_handler_is_rejected_and_keeps_the_previous_one(self) -> None:
        """Reject a handler that is neither callable nor SIG_IGN/SIG_DFL at once, as `signal.signal()` does."""
        evl = urwid.GLibEventLoop()
        evl.set_signal_handler(signal.SIGUSR1, signal.SIG_IGN)
        self.addCleanup(evl.set_signal_handler, signal.SIGUSR1, signal.SIG_DFL)
        source = evl._signal_handlers[signal.SIGUSR1]

        with self.assertRaises(TypeError):
            evl.set_signal_handler(signal.SIGUSR1, 5)

        self.assertEqual(source, evl._signal_handlers[signal.SIGUSR1])
