"""Type checker fixture for the display modules that urwid.display imports lazily.

mypy and Pyrefly check this module; nothing in it runs.
"""

from __future__ import annotations

import typing

if typing.TYPE_CHECKING:
    from typing import assert_type

    import urwid

    class Recording(urwid.display.multi.Screen):
        """Subclass a lazily imported screen through the package attribute."""

        def draw_screen(self, size: tuple[int, int], canvas: urwid.Canvas) -> None:
            """Draw the frame on the attached screens, then erase it."""
            super().draw_screen(size, canvas)
            self.erase_frame()

    def modules() -> None:
        """Type the classes of the lazily imported modules, named through urwid.display."""
        assert_type(Recording().screens, tuple[urwid.display.BaseScreen, ...])
        assert_type(urwid.display.multi.Screen(), urwid.display.multi.Screen)
        assert_type(urwid.display.html_fragment.screenshot_collect(), list[str])
        # every public name of the LCD module is deprecated, and Pyrefly reports each use
        simulator = urwid.display.lcd.KeyRepeatSimulator  # pyrefly: ignore[deprecated]
        assert_type(simulator, type[urwid.display.lcd.KeyRepeatSimulator])  # pyrefly: ignore[deprecated]
        assert_type(urwid.display.web.Screen, type[urwid.display.web.Screen])
        assert_type(urwid.display.websocket.Screen, type[urwid.display.websocket.Screen])
        assert_type(urwid.display.curses.Screen, type[urwid.display.curses.Screen])
