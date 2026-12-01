from __future__ import annotations

import contextlib
import socket
import typing

import urwid
import urwid.testing
from tests.util import NonExternalLoopScreen

if typing.TYPE_CHECKING:
    from types import TracebackType


class ClosingScreenIO(typing.ContextManager[tuple[socket.socket, typing.TextIO]]):
    """Socket backed input/output for a raw `Screen` detached from any real terminal.

    The raw display reads bytes from its input socket and writes text to its output stream,
    so the input end is handed over as a socket and the output end as a text stream.
    Both ends are sockets since a socket descriptor can not be wrapped by `os.fdopen` on Windows.
    """

    __slots__ = ("_closing",)

    def __init__(self) -> None:
        self._closing: list[typing.IO[typing.Any] | socket.socket] = []

    def __enter__(self) -> tuple[socket.socket, typing.TextIO]:
        screen_input, feed_input = socket.socketpair()
        collect_output, screen_output = socket.socketpair()
        output_stream = screen_output.makefile("w", encoding="utf-8")
        self._closing = [output_stream, screen_input, feed_input, collect_output, screen_output]
        return screen_input, output_stream

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Close everything explicit without waiting for garbage collected."""
        for closing in self._closing:
            with contextlib.suppress(OSError):
                closing.close()
        self._closing = []


def stop_screen_cb(*_args, **_kwargs) -> typing.NoReturn:
    raise urwid.ExitMainLoop


@contextlib.contextmanager
def dummy_raw_main_loop(
    widget: urwid.Widget | None = None,
    **kwargs: typing.Any,
) -> typing.Iterator[urwid.MainLoop]:
    """MainLoop bound to socket-backed raw Screen IO (no real TTY)."""
    with ClosingScreenIO() as (screen_input, screen_output):
        yield urwid.MainLoop(
            widget if widget is not None else urwid.SolidFill(),
            screen=urwid.display.raw.Screen(input=screen_input, output=screen_output),
            handle_mouse=False,
            **kwargs,
        )


class ScriptedInputScreen(NonExternalLoopScreen):
    """Screen returning a scripted sequence of get_input() results, then empty."""

    def __init__(
        self,
        responses: list[tuple[list[typing.Any], list[int]]],
        cols_rows: tuple[int, int] = (10, 5),
    ) -> None:
        super().__init__(cols_rows)
        self._responses = list(responses)

    def get_input(self, raw_keys: bool = False) -> tuple[list[typing.Any], list[int]]:
        self.input_calls += 1
        if self._responses:
            return self._responses.pop(0)
        return [], []


class LimitedInputScreen(ScriptedInputScreen):
    """Scripted screen that fails a test reading input after the script, instead of letting it wait forever."""

    def get_input(self, raw_keys: bool = False) -> tuple[list[typing.Any], list[int]]:
        """Return the next scripted input, or empty input up to a limit.

        :raises AssertionError: input was read 20 times and the script is used up.
        """
        if not self._responses and self.input_calls >= 20:
            raise AssertionError("still waiting for input")
        return super().get_input(raw_keys)


class RecordingWidget:
    """Duck-typed widget recording keypress/mouse calls with a scripted response."""

    def __init__(
        self,
        selectable: bool = True,
        keypress_return: str | None = None,
        mouse_return: bool = True,
    ) -> None:
        self._selectable = selectable
        self._keypress_return = keypress_return
        self._mouse_return = mouse_return
        self.keypress_calls: list[str] = []
        self.keypress_sizes: list[tuple[int, int]] = []
        self.mouse_calls: list[tuple[str, int, int, int]] = []

    def selectable(self) -> bool:
        return self._selectable

    def keypress(self, size: tuple[int, int], key: str) -> str | None:
        self.keypress_calls.append(key)
        self.keypress_sizes.append(size)
        return self._keypress_return

    def mouse_event(self, size: tuple[int, int], event: str, button: int, col: int, row: int, focus: bool) -> bool:
        self.mouse_calls.append((event, button, col, row))
        return self._mouse_return
