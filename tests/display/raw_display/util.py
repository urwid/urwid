from __future__ import annotations

import typing
from unittest import mock

import urwid
from urwid.display._raw_display_base import _screen as raw_screen


def draw(screen: urwid.display.raw.Screen, canvas: urwid.Canvas, *, windows: bool = False) -> str:
    """Draw *canvas* on the started *screen* and return what is written to the terminal.

    The output depends on the platform only in how the last cell of the screen is inserted,
    so *windows* selects that form and the result is the same on every operating system.
    """
    written: list[str] = []
    screen.write = written.append
    screen.flush = lambda: None
    screen._started = True
    with mock.patch.object(raw_screen, "IS_WINDOWS", windows):
        screen.draw_screen((canvas.cols(), canvas.rows()), canvas)
    return "".join(written)


def runs_canvas(
    rows: list[list[tuple[typing.Hashable, typing.Literal["0", "U"] | None, bytes]]],
    cols: int,
) -> urwid.TextCanvas:
    """Return a canvas of *cols* columns made of (attribute, charset, bytes) runs, without measuring their width."""
    return urwid.TextCanvas(
        [b"".join(run for _attr, _cs, run in row) for row in rows],
        [[(attr, len(run)) for attr, _cs, run in row] for row in rows],
        [[(cs, len(run)) for _attr, cs, run in row] for row in rows],
        maxcol=cols,
        check_width=False,
    )
