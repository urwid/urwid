"""Tests of the examples/thread_worker.py runs: each run logs into a group of its own and detaches its handler."""

from __future__ import annotations

import importlib.util
import pathlib
import sys
import typing
import unittest

import urwid
import urwid.log_handler
from urwid.testing import ScriptedScreen, VirtualClockEventLoop

if typing.TYPE_CHECKING:
    import types

EXAMPLE: typing.Final = pathlib.Path(__file__).resolve().parent.parent / "thread_worker.py"


def load_example() -> types.ModuleType:
    """Import examples/thread_worker.py by its path, without running it."""
    spec = importlib.util.spec_from_file_location("thread_worker_example", EXAMPLE)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {EXAMPLE}")
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up in sys.modules while it is built.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


thread_worker = load_example()


class TestRuns(unittest.TestCase):
    """Two runs, with the worker function called directly on the loop thread and no real thread."""

    def setUp(self) -> None:
        """Start the example's loop on a scripted screen and a virtual clock."""
        self.event_loop = VirtualClockEventLoop()
        self.app = thread_worker.App(screen=ScriptedScreen(inputs=None), event_loop=self.event_loop, delay=0)
        self.app.loop.start()
        self.addCleanup(self.stop_loop)

    def stop_loop(self) -> None:
        """Stop the example's loop unless the test stopped it."""
        running = urwid.get_running_loop_or_none()
        if running is not None and running is self.app.loop:
            running.stop()

    def test_each_group_holds_its_own_records(self) -> None:
        """Each group holds exactly the records of its run, the last one included, and the handlers are detached."""
        runs = []
        for _ in range(2):
            run = self.app.begin_run()
            self.app.compute(run)
            self.event_loop.advance(0)
            runs.append(run)
        expected = []
        total = 0
        for step in range(1, thread_worker.STEPS + 1):
            total += step * step
            expected.append(f"step {step} of {thread_worker.STEPS}: total {total}")
        for run in runs:
            with self.subTest(run=run.number):
                self.assertEqual(expected, [row.text for row in run.group])
                self.assertNotIn(run.handler, run.logger.handlers)
                self.assertFalse(run.group.expanded)
                self.assertFalse(run.spinner.running)
        self.assertEqual(tuple(run.group for run in runs), self.app.walker.groups)
        self.assertIsNone(self.app.active)
        self.assertEqual("Done: the sum of squares is 2870.", self.app.status.text)

    def test_records_queued_at_the_finish_are_shown(self) -> None:
        """Records still queued when the run finishes are shown before its handler is closed."""
        run = self.app.begin_run()
        # More records than one hand-over shows, and fewer than the group keeps.
        steps = 3 * urwid.log_handler._ENTRIES_PER_DRAIN  # pylint: disable=protected-access
        for step in range(steps):
            run.logger.info("record %d", step)
        self.app.finish(run, 0)
        self.assertEqual([f"record {step}" for step in range(steps)], [row.text for row in run.group])
        self.assertNotIn(run.handler, run.logger.handlers)
