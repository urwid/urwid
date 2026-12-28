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

    It executes CR, LF (scrolling at the last row into :attr:`history`), BS, CUU, CUD, CUF, CUP, EL, ED, SGR
    and printable characters, and answers a cursor position request (``CSI 6 n``) into :attr:`replies`.
    Each cell records whether it was written or erased with attributes other than the default ones.
    Modes, queries and character set shifts are skipped.

    :param rows: the text of the terminal's first rows; the cursor starts in the first column of the row below them.
    :param height: the number of rows of the terminal.
    :param cols: the columns of the terminal.
    :param reverse_wrap: a BS in the first column moves to the last column of the row above, as kitty does.
    :param scroll_on_clear: an ED from the first column of the first row copies the rows down to the last one with text
        into the history, as tmux does.
    """

    _CSI = re.compile(r"\x1b\[([0-9;:?>=<]*)([ -/]*)([@-~])")
    _STRING = re.compile(r"\x1b[\]P_^].*?(?:\x07|\x1b\\)", re.DOTALL)
    # SGR parameters after which the attributes are the default ones
    _DEFAULT_SGR: typing.Final = frozenset(("", "0", "39", "49"))

    def __init__(
        self,
        rows: list[str],
        height: int,
        cols: int,
        *,
        reverse_wrap: bool = False,
        scroll_on_clear: bool = False,
    ) -> None:
        self.cols = cols
        self.screen = [list(row.ljust(cols)) for row in rows] + [[" "] * cols for _ in range(height - len(rows))]
        # per cell, whether it was written or erased with attributes other than the default ones
        self.styled = [[False] * cols for _ in range(height)]
        # the rows scrolled off the top, oldest first, without trailing spaces
        self.history: list[str] = []
        self.row = len(rows)
        self.col = 0
        self.reverse_wrap = reverse_wrap
        self.scroll_on_clear = scroll_on_clear
        self.style = False
        # the replies the terminal sent, in the order of the requests
        self.replies: list[str] = []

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
                    self.history.append("".join(self.screen[0]).rstrip())
                    self.screen = [*self.screen[1:], [" "] * self.cols]
                    self.styled = [*self.styled[1:], [False] * self.cols]
                    self.row -= 1
            elif char == "\b":
                if self.col:
                    self.col -= 1
                elif self.reverse_wrap and self.row:
                    self.row -= 1
                    self.col = self.cols - 1
            elif char >= " " and self.col < self.cols:
                self.screen[self.row][self.col] = char
                self.styled[self.row][self.col] = self.style
                self.col += 1
            pos += 1

    def _escape(self, data: str, pos: int) -> int:
        """Execute the escape sequence at *pos* and return the position after it.

        Skipped: strings (OSC, DCS, APC, PM), character set designations, private and query sequences
        (a parameter starting with ``?``, ``>``, ``=`` or ``<``, or an intermediate byte), the device attributes
        query, and window operations.

        :raises ValueError: the sequence is none of those and none the model executes.
        """
        if match := self._STRING.match(data, pos):
            return match.end()
        if match := self._CSI.match(data, pos):
            params, intermediate, final = match.groups()
            count = int(params) if params.isdigit() else 1
            if intermediate or params.startswith(("?", ">", "=", "<")) or final in {"c", "t"}:
                return match.end()
            if final == "m":
                self.style = not set(params.replace(":", ";").split(";")) <= self._DEFAULT_SGR
            elif final == "A":
                self.row = max(0, self.row - count)
            elif final == "B":
                self.row = min(len(self.screen) - 1, self.row + count)
            elif final == "C":
                self.col = min(self.cols - 1, self.col + count)
            elif final == "H":
                row, _, col = params.partition(";")
                self.row = min(len(self.screen), max(int(row or 1), 1)) - 1
                self.col = min(self.cols, max(int(col or 1), 1)) - 1
            elif final == "n" and params == "6":
                self.replies.append(f"\x1b[{self.row + 1};{self.col + 1}R")
            elif final in {"J", "K"} and params in {"", "0"}:
                if final == "J" and self.scroll_on_clear and not self.row and not self.col:
                    text = "\n".join(self.text).rstrip("\n")
                    self.history += text.split("\n") if text else []
                self.screen[self.row][self.col :] = [" "] * (self.cols - self.col)
                self.styled[self.row][self.col :] = [self.style] * (self.cols - self.col)
                # ED goes on to the rows below
                for row in range(self.row + 1, len(self.screen) if final == "J" else 0):
                    self.screen[row] = [" "] * self.cols
                    self.styled[row] = [self.style] * self.cols
            else:
                raise ValueError(f"unknown control sequence {match.group()!r}")
            return match.end()
        if data[pos + 1 : pos + 2] in {"(", ")"}:
            return pos + 3
        raise ValueError(f"unknown escape sequence {data[pos : pos + 8]!r}")

    def resize(self, cols: int, *, rewrap: bool) -> None:
        """Change the width to *cols*.

        With *rewrap*, as kitty, tmux and VTE do, each row is a line that is wrapped again at the new width:
        the rows above the cursor that no longer fit move into the history, and the cursor stays on its screen row
        while its text can.
        Without it, as xterm does, each row is cut or padded to the new width.
        Styles are dropped either way.
        """
        height = len(self.screen)
        if rewrap:
            rows: list[str] = []
            cursor = 0
            for number, cells in enumerate(self.screen):
                text = "".join(cells).rstrip()
                if number == self.row:
                    cursor = len(rows) + min(self.col, max(len(text) - 1, 0)) // cols
                rows += [text[start : start + cols] for start in range(0, len(text), cols)] or [""]
            top = max(cursor - self.row, 0)
            self.history += rows[:top]
            visible = (rows[top:] + [""] * height)[:height]
            self.row = cursor - top
        else:
            visible = ["".join(cells)[:cols] for cells in self.screen]
        self.cols = cols
        self.col = min(self.col, cols - 1)
        self.screen = [list(text.ljust(cols)[:cols]) for text in visible]
        self.styled = [[False] * cols for _ in range(height)]

    @property
    def text(self) -> list[str]:
        """Return the rows of the screen, without trailing spaces."""
        return ["".join(row).rstrip() for row in self.screen]

    @property
    def styled_rows(self) -> list[int]:
        """Return the screen rows that have a cell written or erased with attributes other than the default ones."""
        return [number for number, cells in enumerate(self.styled) if any(cells)]


def draw_letters(
    screen: urwid.display.raw.Screen,
    letters: str,
    cols: int,
    rows: int,
    *,
    cursor: bool = False,
) -> None:
    """Draw one row per letter of *letters* on the started *screen*, at the top of a frame.

    :param screen: the screen to draw on.
    :param letters: one letter per row.
    :param cols: the width of the frame, and how many times each letter is repeated.
    :param rows: the height of the frame.
    :param cursor: show the cursor in the second column of the first row.
    """
    pile = urwid.Pile([urwid.Text(letter * cols) for letter in letters])
    canvas = urwid.Filler(pile, "top").render((cols, rows))
    if cursor:
        canvas = urwid.CompositeCanvas(canvas)
        canvas.cursor = (1, 0)
    screen.draw_screen((cols, rows), canvas)


def normal_buffer_runs(screen: urwid.display.raw.Screen, terminal: LineTerminal) -> list[str]:
    """Run *screen* twice in the normal buffer on *terminal*, which is 10 columns wide.

    Each run draws a frame of four text rows, then shorter ones: three text rows and a blank fourth row.
    The first run changes only the first row, then only the third with the cursor in column 2 of the blank row,
    and stops.
    The second run changes the first and the third row in the frame that erases the fourth, and stops after it.
    A line is printed between the runs.

    :returns: the rows the terminal is expected to show, ending with the cursor's row.
    """
    screen.write = terminal.write
    screen.flush = lambda: None
    for run in ("A", "B"):
        screen.start(alternate_buffer=False)
        screen.maxrow = len(terminal.screen)
        frames = [((f"{run}1", f"{run}2", f"{run}3", f"{run}4"), False)]
        if run == "A":
            frames += [((f"{run}1x", f"{run}2", f"{run}3"), False), ((f"{run}1x", f"{run}2", f"{run}3x"), True)]
        else:
            frames += [((f"{run}1x", f"{run}2", f"{run}3x"), False)]
        for texts, focus in frames:
            rows: list[urwid.Widget] = [urwid.Text(text) for text in texts]
            pile = urwid.Pile([*rows, urwid.Padding(urwid.Edit(), left=2)][:4])
            pile.focus_position = 3
            canvas = pile.render((10,), focus=focus)
            screen.draw_screen((10, 4), canvas)
        screen.stop()
        if run == "A":
            terminal.write("printed\r\n")
    return ["A1x", "A2", "A3x", "", "printed", "B1x", "B2", "B3x", ""]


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
