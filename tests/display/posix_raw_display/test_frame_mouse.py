"""Mouse events of the POSIX raw screen in the normal buffer, put on frame rows by a cursor position report."""

from __future__ import annotations

import errno
import typing
import unittest
from unittest import mock

from tests.display.posix_raw_display.util import IS_WINDOWS, make_screen, normal_buffer_screen
from tests.display.raw_display.util import LineTerminal, draw_letters
from urwid.display import escape

if typing.TYPE_CHECKING:
    from urwid.display._posix_raw_display import Screen

HEIGHT: typing.Final = 10


def click(row: int) -> str:
    """Return the SGR report of a left button press on terminal *row*, counted from 1.

    The column is the row's number as well, so the item it decodes to tells which terminal row it came from.
    """
    return f"{escape.CSI}<0;{row};{row}M"


def press(frame_row: int, row: int) -> tuple[str, int, int, int]:
    """Return the input item of :func:`click` on terminal *row* (from 1) when that row is *frame_row* (from 0)."""
    return ("mouse press", 1, row - 1, frame_row)


def presses(first: int, count: int) -> list[tuple[str, int, int, int]]:
    """Return the input items of clicks on the *count* rows of a frame whose first row is terminal row *first*."""
    return [press(frame_row, first + frame_row) for frame_row in range(count)]


ALL_ROWS: typing.Final = "".join(click(row) for row in range(1, HEIGHT + 1))


@unittest.skipIf(IS_WINDOWS, "_posix_raw_display is not importable on Windows (no fcntl/termios/tty)")
class TestFrameMouse(unittest.TestCase):
    """The frame's first row is learned from a cursor position report, and mouse rows are counted from it."""

    def _screen(self, terminal: LineTerminal, **options: typing.Any) -> Screen:
        """Start a screen in the normal buffer on *terminal*, with mouse tracking, as a real terminal once started.

        :param terminal: the terminal model the screen writes to.
        :param options: the keyword arguments of the Screen constructor.
        """
        s = normal_buffer_screen(self, terminal, **options)
        s.set_mouse_tracking()
        self.enterContext(mock.patch.object(s, "_is_real_terminal", return_value=True))
        return s

    @staticmethod
    def _keys(screen: Screen, data: str) -> list[typing.Any]:
        """Return the input items *screen* decodes from *data*."""
        keys, _raw = screen.parse_input(None, None, [*data.encode()])
        return keys

    def test_click_on_each_frame_row_reaches_that_row(self) -> None:
        """A click on each row of the frame reaches that frame row, wherever the frame starts.

        Clicks above and below the frame are dropped, and the screen's own reply is not passed on,
        also when it comes from the terminal's first row, where columns 1 to 16 would read as F3 with modifiers.
        """
        for shell_lines in (0, 4):
            with self.subTest(shell_lines=shell_lines):
                terminal = LineTerminal([f"shell {n}" for n in range(shell_lines)], HEIGHT, 20)
                s = self._screen(terminal)
                draw_letters(s, "abc", 20, HEIGHT)
                self.assertEqual([f"{escape.CSI}{shell_lines + 3};17R"], terminal.replies)

                keys = self._keys(s, terminal.replies[0] + ALL_ROWS)

                self.assertEqual(presses(shell_lines + 1, 3), keys)
                self.assertEqual(["aaaaaaaaaaaaaaaaaaaa", "b" * 20, "c" * 20], terminal.text[shell_lines:][:3])

    def test_mouse_events_before_the_reply_are_dropped(self) -> None:
        """A mouse event before the reply cannot be put on a frame row, and is dropped; one after it is not.

        A release is passed on, on the frame's first row, since it ends a press or a drag the application tracks.
        """
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        draw_letters(s, "abc", 20, HEIGHT)

        self.assertEqual([("mouse release", 1, 1, 0)], self._keys(s, click(2) + f"{escape.CSI}<0;2;2m"))
        self.assertEqual([press(0, 2)], self._keys(s, terminal.replies[0] + click(2)))

    def test_a_resize_makes_the_row_unknown_from_its_place_in_the_input(self) -> None:
        """A resize moves the frame, so mouse events after it wait for the next reply.

        A size report among the input counts from its place; a resize the screen was told of by a signal counts for
        the whole input read with it.
        """
        for told in ("in the input", "by a signal"):
            with self.subTest(told):
                terminal = LineTerminal(["shell"], HEIGHT, 20)
                s = self._screen(terminal, in_band_resize=True)
                draw_letters(s, "abc", 20, HEIGHT)
                self._keys(s, terminal.replies[0])
                if told == "in the input":
                    data = click(2) + escape.window_size_report(20, HEIGHT - 1) + click(2)
                    expected = [press(0, 2), "window resize"]
                else:
                    s.notify_resize()
                    data = click(2)
                    expected = ["window resize"]

                self.assertEqual(expected, self._keys(s, data))

    def test_a_late_reply_is_taken_and_the_terminal_asked_again(self) -> None:
        """A reply after the request counted as lost is still taken, not passed on, and the screen asks again."""
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        now = [100.0]
        self.enterContext(mock.patch("time.monotonic", side_effect=lambda: now[0]))
        draw_letters(s, "abc", 20, HEIGHT)
        now[0] += 2.5
        s.screen_buf = None
        draw_letters(s, "abc", 20, HEIGHT)

        self.assertEqual([], self._keys(s, terminal.replies[0] + click(2)))
        self.assertEqual([press(0, 2)], self._keys(s, terminal.replies[1] + click(2)))

    def test_other_cursor_position_reports_are_passed_on(self) -> None:
        """A report the screen did not ask for, or from another column, goes to the application."""
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        draw_letters(s, "abc", 20, HEIGHT)

        keys = self._keys(s, f"{escape.CSI}5;12R" + terminal.replies[0] + f"{escape.CSI}7;9R")

        self.assertEqual([("cursor position", 11, 4), ("cursor position", 8, 6)], keys)

    def test_f3_with_super_is_a_key_while_a_request_is_awaited(self) -> None:
        """Pass F3 with the super modifier on as a key, without setting the frame's first row from it.

        Its report has the form of a cursor position report from the first row, in a column the screen does not ask
        from.
        """
        terminal = LineTerminal([], HEIGHT, 20)
        s = self._screen(terminal)
        draw_letters(s, "abc", 20, HEIGHT)

        self.assertEqual(["shift meta super f3"], self._keys(s, f"{escape.CSI}1;12R" + click(1)))
        self.assertEqual(presses(1, 3), self._keys(s, terminal.replies[0] + ALL_ROWS))

    def test_origin_follows_a_frame_that_scrolls_the_terminal(self) -> None:
        """A frame that grows past the terminal's last row scrolls it, and the frame's first row moves up with it.

        This holds when the frame grows after the reply, and when it grows while the reply is still on its way.
        """
        for grows in ("after the reply", "before the reply"):
            with self.subTest(grows):
                terminal = LineTerminal([f"shell {n}" for n in range(8)], HEIGHT, 20)
                s = self._screen(terminal)
                draw_letters(s, "a", 20, HEIGHT)
                if grows == "after the reply":
                    self._keys(s, terminal.replies[0])
                draw_letters(s, "abcd", 20, HEIGHT)
                reply = terminal.replies[0] if grows == "before the reply" else ""

                keys = self._keys(s, reply + ALL_ROWS)

                # the frame of four rows starts on terminal row 7 after scrolling two rows
                self.assertEqual("aaaaaaaaaaaaaaaaaaaa", terminal.text[6])
                self.assertEqual(presses(7, 4), keys)

    def test_origin_after_a_width_change_is_the_first_row(self) -> None:
        """After a width change the frame starts on the terminal's first row, and an awaited reply is ignored."""
        for replied in (True, False):
            with self.subTest(replied=replied):
                terminal = LineTerminal(["shell 1", "shell 2"], HEIGHT, 20)
                s = self._screen(terminal)
                draw_letters(s, "abc", 20, HEIGHT)
                if replied:
                    self._keys(s, terminal.replies[0])
                terminal.resize(12, rewrap=True)
                draw_letters(s, "abc", 12, HEIGHT)
                stale = "" if replied else terminal.replies[0]

                keys = self._keys(s, stale + ALL_ROWS)

                self.assertEqual(["a" * 12, "b" * 12, "c" * 12], terminal.text[:3])
                self.assertEqual(presses(1, 3), keys)
                self.assertEqual(1, len(terminal.replies))

    def test_lines_printed_above_make_the_row_unknown(self) -> None:
        """Lines printed above the frame move it down, so mouse events wait for the reply to the next request.

        A reply on its way while the lines are printed describes the frame before them, and is taken and ignored.
        """
        for replied in (True, False):
            with self.subTest(replied=replied):
                terminal = LineTerminal(["shell"], HEIGHT, 20)
                s = self._screen(terminal)
                draw_letters(s, "abc", 20, HEIGHT)
                if replied:
                    self._keys(s, terminal.replies[0])

                s.print_above("x\ny")

                self.assertEqual([], self._keys(s, ("" if replied else terminal.replies[0]) + ALL_ROWS))
                draw_letters(s, "abc", 20, HEIGHT)
                self.assertEqual(["shell", "x", "y", "a" * 20], terminal.text[:4])
                self.assertEqual(presses(4, 3), self._keys(s, terminal.replies[1] + ALL_ROWS))

    def test_a_restart_asks_again(self) -> None:
        """A start forgets the frame's first row, so mouse events wait for the reply to the next request."""
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        draw_letters(s, "abc", 20, HEIGHT)
        self._keys(s, terminal.replies[0])
        s.erase_frame()
        s.stop()
        terminal.write("printed\r\n")
        s.start()
        draw_letters(s, "abc", 20, HEIGHT)

        self.assertEqual([], self._keys(s, click(3)))
        self.assertEqual([press(0, 3)], self._keys(s, terminal.replies[1] + click(3)))

    def test_no_request_on_a_terminal_narrower_than_17_columns(self) -> None:
        """A reply from column 1 to 16 of the first row would read as a key, so a narrow terminal is not asked."""
        terminal = LineTerminal(["shell"], HEIGHT, 16)
        s = self._screen(terminal)
        draw_letters(s, "abc", 16, HEIGHT)

        self.assertEqual([], terminal.replies)
        self.assertEqual([], self._keys(s, click(2)))

    def test_the_alternate_screen_keeps_the_terminal_rows(self) -> None:
        """On the alternate screen the frame starts on the first row, so nothing is asked and nothing is moved."""
        written: list[str] = []
        s = make_screen()
        s.write = written.append
        s.flush = lambda: None
        s.start()
        self.addCleanup(s.stop)
        s.set_mouse_tracking()
        self.enterContext(mock.patch.object(s, "_is_real_terminal", return_value=True))
        draw_letters(s, "abc", 20, HEIGHT)

        self.assertNotIn(escape.REPORT_CURSOR_POSITION, "".join(written))
        self.assertEqual([press(4, 5)], self._keys(s, click(5)))

    def test_a_height_change_asks_again(self) -> None:
        """A terminal made taller or shorter moved the frame by rows the screen does not know, so it asks again."""
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        draw_letters(s, "abc", 20, HEIGHT)
        self._keys(s, terminal.replies[0])
        terminal.screen.append([" "] * 20)
        terminal.styled.append([False] * 20)
        draw_letters(s, "abc", 20, HEIGHT + 1)

        self.assertEqual([], self._keys(s, click(2)))
        self.assertEqual(f"{escape.CSI}2;18R", terminal.replies[1])
        self.assertEqual([press(0, 2)], self._keys(s, terminal.replies[1] + click(2)))

    def test_a_reply_from_before_a_restart_is_ignored(self) -> None:
        """A reply the stop did not discard answers the earlier run's request, and neither sets the row nor goes on."""
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        draw_letters(s, "abc", 20, HEIGHT)
        s.erase_frame()
        s.stop()
        terminal.write("printed\r\n")
        s.start()
        draw_letters(s, "abc", 20, HEIGHT)

        self.assertEqual([], self._keys(s, terminal.replies[0] + click(3)))
        self.assertEqual([press(0, 3)], self._keys(s, terminal.replies[1] + click(3)))

    def test_a_reply_from_before_a_restart_on_the_alternate_screen_is_taken(self) -> None:
        """A reply to an earlier normal-buffer run's request is not passed on in a run on the alternate screen."""
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        draw_letters(s, "abc", 20, HEIGHT)
        s.stop()
        s.start(alternate_buffer=True)

        self.assertEqual([press(4, 5)], self._keys(s, terminal.replies[0] + click(5)))

    def test_lost_requests_are_asked_again_three_times(self) -> None:
        """A request with no reply within two seconds is lost; after three lost in a row the screen stops asking.

        A request is lost also when lines printed above the frame made its reply useless before its time was up,
        so a terminal that never answers is not asked for the whole run by a program that prints often.
        """
        for printing in (False, True):
            with self.subTest(printing=printing):
                terminal = LineTerminal(["shell"], HEIGHT, 20)
                s = self._screen(terminal)
                now = [100.0]
                self.enterContext(mock.patch("time.monotonic", side_effect=lambda now=now: now[0]))
                for _ in range(6):
                    draw_letters(s, "abc", 20, HEIGHT)
                    s.screen_buf = None
                    now[0] += 0.5
                    if printing:
                        s.print_above("printed")
                    now[0] += 2.0

                # the reply's column names its request
                self.assertEqual(["17R", "18R", "19R"], [reply.rsplit(";", 1)[1] for reply in terminal.replies])

    def test_a_late_reply_after_lost_requests_asks_again(self) -> None:
        """Ask again after three lost requests once a late reply shows that the terminal answers.

        The requests are kept past their usual time while the screen asks no more, so the reply is still taken.
        """
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        now = [100.0]
        self.enterContext(mock.patch("time.monotonic", side_effect=lambda: now[0]))
        for _ in range(4):
            draw_letters(s, "abc", 20, HEIGHT)
            s.screen_buf = None
            now[0] += 2.5
        self.assertEqual(3, len(terminal.replies))

        # drawing on past the usual time a request is kept keeps the requests, still without asking
        now[0] += 30.0
        draw_letters(s, "abc", 20, HEIGHT)
        s.screen_buf = None
        self.assertEqual(3, len(terminal.replies))

        self.assertEqual([], self._keys(s, terminal.replies[0]))
        draw_letters(s, "abc", 20, HEIGHT)

        self.assertEqual(4, len(terminal.replies))

    def test_an_awaited_request_kept_while_not_asking_counts_as_lost(self) -> None:
        """Count a request awaited when the screen stopped asking as lost, and do not trust its reply later.

        Lines printed above make the third request stale, so a fourth one is sent and still awaited when the third
        counts as lost and the screen stops asking.
        """
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        now = [100.0]
        self.enterContext(mock.patch("time.monotonic", side_effect=lambda: now[0]))
        for step in (2.5, 2.5, 0.5):
            draw_letters(s, "abc", 20, HEIGHT)
            s.screen_buf = None
            now[0] += step
        s.print_above("printed")
        draw_letters(s, "abc", 20, HEIGHT)
        s.screen_buf = None
        now[0] += 1.6
        draw_letters(s, "abc", 20, HEIGHT)
        s.screen_buf = None
        self.assertEqual(4, len(terminal.replies))

        now[0] += 40.0
        draw_letters(s, "abc", 20, HEIGHT)

        # the reply comes from the fourth request's column on the first row
        self.assertEqual([], self._keys(s, f"{escape.CSI}1;20R" + click(1)))

    def test_requests_in_interrupted_writes_are_not_lost(self) -> None:
        """Do not count a request whose draw write was interrupted as lost: it may not have reached the terminal.

        The terminal is wide enough for the five requests to take a column each.
        """
        terminal = LineTerminal(["shell"], HEIGHT, 24)
        s = self._screen(terminal)
        now = [100.0]
        self.enterContext(mock.patch("time.monotonic", side_effect=lambda: now[0]))

        def interrupted(data: str) -> None:
            terminal.write(data)
            if escape.REPORT_CURSOR_POSITION in data:
                raise InterruptedError(errno.EINTR, "Interrupted system call")

        with mock.patch.object(s, "write", side_effect=interrupted):
            for _ in range(5):
                draw_letters(s, "abc", 24, HEIGHT)
                now[0] += 2.5

        self.assertEqual(5, len(terminal.replies))

    def test_a_request_of_an_earlier_run_is_not_lost_to_this_one(self) -> None:
        """Do not count a request left unanswered at a stop as lost in the next run.

        The stop and the start discard a reply that has arrived, and another program can read one meanwhile.
        So the terminal is asked three more times in the new run.
        """
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        now = [100.0]
        self.enterContext(mock.patch("time.monotonic", side_effect=lambda: now[0]))
        draw_letters(s, "abc", 20, HEIGHT)
        s.stop()
        s.start()
        for _ in range(5):
            now[0] += 2.5
            draw_letters(s, "abc", 20, HEIGHT)
            s.screen_buf = None

        # the reply's column names its request
        self.assertEqual(["17R", "18R", "19R", "20R"], [reply.rsplit(";", 1)[1] for reply in terminal.replies])

    def test_a_request_in_a_failed_write_is_not_trusted(self) -> None:
        """A write interrupted part way may have sent the request, so its reply is ignored and a new one is sent."""
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)

        def interrupted(data: str) -> None:
            terminal.write(data)
            if escape.REPORT_CURSOR_POSITION in data:
                raise InterruptedError(4, "Interrupted system call")

        with mock.patch.object(s, "write", side_effect=interrupted):
            draw_letters(s, "abc", 20, HEIGHT)
        draw_letters(s, "abc", 20, HEIGHT)

        # the interrupted frame reached the terminal whole, so the next one starts below it, on row 4
        self.assertEqual([], self._keys(s, terminal.replies[0] + click(4)))
        self.assertEqual([press(0, 4)], self._keys(s, terminal.replies[1] + click(4)))

        # a known row is not trusted after a write that failed either: the frame may have scrolled the terminal
        with mock.patch.object(s, "write", side_effect=InterruptedError(4, "Interrupted system call")):
            s.screen_buf = None
            draw_letters(s, "abc", 20, HEIGHT)
        self.assertEqual([], self._keys(s, click(4)))

    def test_a_failed_erase_makes_the_row_unknown(self) -> None:
        """Forget the frame's first row after an erase that failed.

        Part of the erase may have reached the terminal, so mouse events wait for the reply to the next frame's request.
        """
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        draw_letters(s, "abc", 20, HEIGHT)
        self._keys(s, terminal.replies[0])

        with (
            mock.patch.object(s, "write", side_effect=OSError(errno.ENOSPC, "No space left on device")),
            self.assertRaises(OSError),
        ):
            s.erase_frame()

        self.assertEqual([], self._keys(s, click(2)))
        # nothing reached this terminal model, so the next frame is drawn on the same rows and learns them again
        s.screen_buf = None
        draw_letters(s, "abc", 20, HEIGHT)
        self.assertEqual([press(0, 2)], self._keys(s, terminal.replies[1] + click(2)))

    def test_no_request_without_mouse_tracking(self) -> None:
        """An application that does not track the mouse gets no reply it does not need."""
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        s.set_mouse_tracking(False)
        draw_letters(s, "abc", 20, HEIGHT)

        self.assertEqual([], terminal.replies)

    def test_the_request_comes_before_the_cursor_is_shown(self) -> None:
        """The cursor is not shown in the column the request is sent from, and ends where the canvas puts it."""
        terminal = LineTerminal(["shell"], HEIGHT, 20)
        s = self._screen(terminal)
        written: list[str] = []
        s.write = lambda data: (written.append(data), terminal.write(data))  # type: ignore[method-assign,func-returns-value]

        draw_letters(s, "abc", 20, HEIGHT, cursor=True)

        frame = "".join(written)
        self.assertLess(frame.index(escape.REPORT_CURSOR_POSITION), frame.index(escape.SHOW_CURSOR))
        self.assertEqual((1, 1), (terminal.row, terminal.col))
        self.assertEqual([f"{escape.CSI}4;17R"], terminal.replies)
