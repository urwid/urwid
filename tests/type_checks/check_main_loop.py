"""Type checker fixture for the running-loop lookup and the calls from other threads.

mypy and Pyrefly check this module; nothing in it runs.
"""

from __future__ import annotations

import typing

if typing.TYPE_CHECKING:
    from typing import assert_type

    import concurrent.futures

    import urwid

    def running_loop() -> None:
        """Type the running loop as a MainLoop, or None from the lookup that does not raise."""
        assert_type(urwid.get_running_loop(), urwid.MainLoop)
        assert_type(urwid.get_running_loop_or_none(), urwid.MainLoop | None)

    def submitted_call(loop: urwid.MainLoop) -> None:
        """Type the future of a submitted call by the callback's return type."""
        assert_type(loop.submit_from_thread(len, "text"), concurrent.futures.Future[int])
