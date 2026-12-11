from __future__ import annotations

import sys
import tempfile
import unittest
from unittest import mock

from urwid.display.web import _screen as web

IS_WINDOWS = sys.platform == "win32"


def use_temporary_pipe_dir(test: unittest.TestCase) -> str:
    """Point the web display at a fresh temporary pipe_dir until `test` ends, and return its path."""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    patcher = mock.patch.object(web._prefs, "pipe_dir", tmp.name)
    patcher.start()
    test.addCleanup(patcher.stop)
    return tmp.name
