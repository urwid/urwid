from __future__ import annotations

import functools
import os
import sys
import typing
import weakref
from unittest import mock

# `_posix_raw_display` (and `fcntl`/`termios`) is not importable on Windows at all, so importing
# it unconditionally at module level would crash collection there under both pytest and plain
# `python -m unittest` -- the latter has no `allow_module_level` skip mechanism and lets a
# module-level `unittest.SkipTest` propagate as an import error instead of a skip. Every test
# class of this package is decorated with `@unittest.skipIf(IS_WINDOWS, ...)`, which both runners honour
# without needing the module to import successfully first.
IS_WINDOWS = sys.platform == "win32"

if not IS_WINDOWS:
    from urwid.display._posix_raw_display import Screen

if typing.TYPE_CHECKING:
    import unittest

    from tests.display.raw_display.util import LineTerminal


def make_screen(
    input_fd: int | None = None,
    *,
    screen_class: type[Screen] | None = None,
    **options: typing.Any,
) -> Screen:
    """Build a Screen, or a *screen_class*, over a pipe (or /dev/null) so tests never touch a real tty.

    *options* are the keyword arguments of the Screen constructor.

    *screen_class* defaults to None rather than Screen, which does not exist where this module is imported on Windows.
    """
    if input_fd is None:
        input_fd, write_fd = os.pipe()
        os.close(write_fd)
    if screen_class is None:
        screen_class = Screen
    input_file = os.fdopen(input_fd, "rb", buffering=0)
    output_file = open(os.devnull, "w")  # noqa: SIM115  # closed with the screen
    screen = screen_class(input=input_file, output=output_file, **options)
    # The Screen never closes files it was given, so they are closed as soon as the test drops the screen.
    weakref.finalize(screen, input_file.close)
    weakref.finalize(screen, output_file.close)
    return screen


def send_mode_queries(screen: Screen) -> None:
    """Send the DECRQM queries as on a terminal, so the replies a test feeds answer them."""
    with mock.patch.object(screen, "_is_real_terminal", return_value=True):
        screen._detect_terminal_modes()


def normal_buffer_screen(case: unittest.TestCase, terminal: LineTerminal, **options: typing.Any) -> Screen:
    """Start a screen in the normal buffer that writes to *terminal* and reads its size from it.

    The screen is stopped when *case* ends.

    :param case: the test the screen belongs to.
    :param terminal: the terminal model the screen writes to.
    :param options: the keyword arguments of the Screen constructor.
    """
    s = make_screen(**options)
    s.write = terminal.write
    s.flush = lambda: None
    size = functools.partial(lambda model: (model.cols, len(model.screen)), terminal)
    case.enterContext(mock.patch.object(s, "_system_cols_rows", side_effect=size))
    s.start(alternate_buffer=False)
    case.addCleanup(s.stop)
    return s
