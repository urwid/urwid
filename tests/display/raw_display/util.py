from __future__ import annotations

import re
import typing
from unittest import mock

import urwid
from urwid.display import escape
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


class LineTerminal:
    """Terminal model that follows the cursor and the text of the normal buffer, for the rows a frame lands on.

    It executes CR, LF (scrolling at the last row), BS, CUU, CUD, CUF, EL and printable characters.
    Attributes, modes, queries and character set shifts are skipped.

    :param rows: the rows of the terminal; the cursor starts in the first column of the first empty row.
    :param cols: the columns of the terminal.
    :param reverse_wrap: a BS in the first column moves to the last column of the row above, as kitty does.
    """

    _CSI = re.compile(r"\x1b\[([0-9;:?>=<]*)([ -/]*)([@-~])")
    _STRING = re.compile(r"\x1b[\]P_^].*?(?:\x07|\x1b\\)", re.DOTALL)

    def __init__(self, rows: list[str], height: int, cols: int, *, reverse_wrap: bool = False) -> None:
        self.cols = cols
        self.screen = [list(row.ljust(cols)) for row in rows] + [[" "] * cols for _ in range(height - len(rows))]
        self.row = len(rows)
        self.col = 0
        self.reverse_wrap = reverse_wrap

    def write(self, data: str) -> None:
        """Execute *data*.

        :raises ValueError: *data* holds an escape sequence the model does not know.
        """
        pos = 0
        while pos < len(data):
            char = data[pos]
            if char == "\x1b":
                pos = self._escape(data, pos)
                continue
            if char == "\r":
                self.col = 0
            elif char == "\n":
                self.row += 1
                if self.row == len(self.screen):
                    self.screen = [*self.screen[1:], [" "] * self.cols]
                    self.row -= 1
            elif char == "\b":
                if self.col:
                    self.col -= 1
                elif self.reverse_wrap and self.row:
                    self.row -= 1
                    self.col = self.cols - 1
            elif char >= " " and self.col < self.cols:
                self.screen[self.row][self.col] = char
                self.col += 1
            pos += 1

    def _escape(self, data: str, pos: int) -> int:
        """Execute the escape sequence at *pos* and return the position after it.

        Skipped: strings (OSC, DCS, APC, PM), character set designations, SGR, private and query sequences
        (a parameter starting with ``?``, ``>``, ``=`` or ``<``, or an intermediate byte), and window operations.

        :raises ValueError: the sequence is none of those and none the model executes.
        """
        if match := self._STRING.match(data, pos):
            return match.end()
        if match := self._CSI.match(data, pos):
            params, intermediate, final = match.groups()
            count = int(params) if params.isdigit() else 1
            if intermediate or params.startswith(("?", ">", "=", "<")) or final in {"m", "t"}:
                return match.end()
            if final == "A":
                self.row = max(0, self.row - count)
            elif final == "B":
                self.row = min(len(self.screen) - 1, self.row + count)
            elif final == "C":
                self.col = min(self.cols - 1, self.col + count)
            elif final == "K" and params in {"", "0"}:
                self.screen[self.row][self.col :] = [" "] * (self.cols - self.col)
            else:
                raise ValueError(f"unknown control sequence {match.group()!r}")
            return match.end()
        if data[pos + 1 : pos + 2] in {"(", ")"}:
            return pos + 3
        raise ValueError(f"unknown escape sequence {data[pos : pos + 8]!r}")

    @property
    def text(self) -> list[str]:
        """Return the rows of the screen, without trailing spaces."""
        return ["".join(row).rstrip() for row in self.screen]


def normal_buffer_runs(screen: urwid.display.raw.Screen, terminal: LineTerminal) -> list[str]:
    """Run *screen* twice in the normal buffer on *terminal*, which is 10 columns wide.

    Each run draws a frame of three text rows and a blank fourth row, changes only its first row,
    then only its third row with the cursor in column 2 of the blank row, and stops.
    A line is printed between the runs.

    :returns: the rows the terminal is expected to show, ending with the cursor's row.
    """
    screen.write = terminal.write
    screen.flush = lambda: None
    for run in ("A", "B"):
        screen.start(alternate_buffer=False)
        screen.maxrow = len(terminal.screen)
        for texts, focus in (
            ((f"{run}1", f"{run}2", f"{run}3"), False),
            ((f"{run}1x", f"{run}2", f"{run}3"), False),
            ((f"{run}1x", f"{run}2", f"{run}3x"), True),
        ):
            pile = urwid.Pile([*(urwid.Text(text) for text in texts), urwid.Padding(urwid.Edit(), left=2)])
            pile.focus_position = 3
            canvas = pile.render((10,), focus=focus)
            screen.draw_screen((10, 4), canvas)
        screen.stop()
        if run == "A":
            terminal.write("printed\r\n")
    return ["A1x", "A2", "A3x", "", "printed", "B1x", "B2", "B3x", "", ""]


# per case: its label, the alternate_buffer the screen is made with, the arguments of its starts,
# and whether each start switched
BUFFER_CHOICES: typing.Final = (
    ("default", True, ({},), (True,)),
    ("setting alone", False, ({},), (False,)),
    ("argument over the setting", False, ({"alternate_buffer": True}, {}), (True, True)),
    ("argument over the default", True, ({"alternate_buffer": False}, {}), (False, False)),
    (
        "later argument replaces the earlier",
        False,
        ({"alternate_buffer": True}, {"alternate_buffer": False}),
        (True, False),
    ),
    (
        "None goes back to the setting",
        False,
        ({"alternate_buffer": True}, {"alternate_buffer": None}, {}),
        (True, False, False),
    ),
)


def started_buffers(screen: urwid.display.raw.Screen, starts: tuple[dict[str, bool | None], ...]) -> tuple[bool, ...]:
    """Start and stop *screen* once per entry of *starts*, which holds the keyword arguments of each start.

    :returns: per start, whether it switched to the alternate screen.
    :raises AssertionError: a start switched but draws relative to the cursor, or the reverse.
    """
    written: list[str] = []
    screen.write = written.append
    screen.flush = lambda: None
    switched = []
    for kwargs in starts:
        written.clear()
        screen.start(**kwargs)
        switched.append(escape.PrivateMode.ALTERNATE_SCREEN_BUFFER.enable_seq in "".join(written))
        if switched[-1] != (screen._rows_used is None):
            raise AssertionError(f"switched={switched[-1]} with _rows_used={screen._rows_used}")
        screen.stop()
    return tuple(switched)
