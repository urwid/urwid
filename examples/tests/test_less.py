"""Tests of the examples/less.py pager: lazy reading, going to a line and its keys."""

from __future__ import annotations

import importlib.util
import io
import pathlib
import sys
import typing
import unittest

import urwid

if typing.TYPE_CHECKING:
    import types

EXAMPLE: typing.Final = pathlib.Path(__file__).resolve().parent.parent / "less.py"
SIZE: typing.Final = (40, 5)


def load_example() -> types.ModuleType:
    """Import examples/less.py by its path, without running it."""
    spec = importlib.util.spec_from_file_location("less_example", EXAMPLE)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {EXAMPLE}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


less = load_example()


def numbered(count: int) -> bytes:
    """Return a file of *count* lines, "line 1" to "line <count>"."""
    return "".join(f"line {number}\n" for number in range(1, count + 1)).encode()


def pager(data: bytes) -> typing.Any:
    """Return a pager over the file *data*."""
    return less.Pager(less.LineSource(io.BytesIO(data)), "sample.txt")


def screen(shown: typing.Any) -> list[str]:
    """Return the rows of the pager as drawn at SIZE, the lines without the scroll bar column and the status line."""
    *lines, status = (row.decode() for row in shown.frame.render(SIZE).text)
    return [*(line[:-1] for line in lines), status]


def press(shown: typing.Any, *keys: str) -> None:
    """Send *keys* to the pager as the main loop does, the list box first."""
    for key in keys:
        if shown.frame.keypress(SIZE, key) is not None:
            shown.unhandled_input(key)


class TestLineSource(unittest.TestCase):
    """The source reads lines after or before a line, and finds a line by its number."""

    def setUp(self) -> None:
        """Read backwards in blocks of 7 bytes, so lines cross the blocks."""
        block = less.LineSource.BLOCK
        less.LineSource.BLOCK = 7
        self.addCleanup(setattr, less.LineSource, "BLOCK", block)

    def test_both_directions_agree(self) -> None:
        """Reading forward, backward from the end, and backward in small steps gives the same lines."""
        cases: tuple[tuple[str, bytes, list[str]], ...] = (
            ("empty file", b"", []),
            ("no final newline", b"a\nb", ["a", "b"]),
            ("empty lines", b"\n\n\n", ["", "", ""]),
            ("line ends", b"one\r\ntwo\nlonger than a block\nlast", ["one", "two", "longer than a block", "last"]),
            ("tabs and bad bytes", b"a\tb\n\xff\n", ["a       b", "\N{REPLACEMENT CHARACTER}"]),
        )
        for name, data, texts in cases:
            with self.subTest(name):
                source = less.LineSource(io.BytesIO(data))
                forward = source.load(None, 100, before=False)
                self.assertEqual(texts, [line.text for line in forward])
                self.assertEqual(forward, source.load(None, 100, before=True))
                stepped = forward[-1:]
                while stepped and (earlier := source.load(stepped[0], 2, before=True)):
                    stepped[:0] = earlier
                self.assertEqual(forward, stepped)

    def test_line(self) -> None:
        """A line number finds its line, capped at the last line."""
        for name, data, number, expected in (
            ("first line", b"a\nb\nc\n", 1, "a"),
            ("a middle line", b"a\nb\nc\n", 2, "b"),
            ("past the end", b"a\nb\nc\n", 10, "c"),
            ("zero", b"a\nb\n", 0, "a"),
        ):
            with self.subTest(name):
                line = less.LineSource(io.BytesIO(data)).line(number)
                self.assertEqual(expected, None if line is None else line.text)
        self.assertIsNone(less.LineSource(io.BytesIO(b"")).line(5))

    def test_locate(self) -> None:
        """An estimated line number finds a whole line at or after its offset, and the last line past the end."""
        source = less.LineSource(io.BytesIO(b"aaaa\nbbbb\ncccc\ndddd\n"))
        source.load(None, 4, before=False)
        for index, expected in ((0, "aaaa"), (1, "bbbb"), (3, "dddd"), (10, "dddd"), (-2, "aaaa")):
            with self.subTest(index=index):
                line = source.locate(index)
                self.assertEqual(expected, None if line is None else line.text)
        self.assertEqual((2, 4), source.estimate(source.line(3)))
        uneven = less.LineSource(io.BytesIO(b"a\n" + b"b" * 40 + b"\nc\n"))
        uneven.load(None, 3, before=False)
        # the average line is 15 bytes long, so index 1 falls inside the long line, and the next whole line is shown
        self.assertEqual(["a", "c", "c"], [uneven.locate(index).text for index in (0, 1, 2)])
        self.assertIsNone(less.LineSource(io.BytesIO(b"")).locate(0))


class TestPagerReading(unittest.TestCase):
    """The pager reads the file in chunks as it is shown, and keeps a bounded number of lines."""

    def test_reads_only_the_lines_shown(self) -> None:
        """At most one chunk is read before the first render, and one chunk after it.

        On Python 3.11 an ``isinstance`` check against a protocol reads ``ListBox.focus``, which reads the first chunk.
        """
        shown = pager(numbered(10_000))
        self.assertLessEqual(len(shown.walker.records), less.CHUNK)
        self.assertEqual(["line 1", "line 2", "line 3", "line 4"], [row.rstrip() for row in screen(shown)[:4]])
        self.assertEqual(less.CHUNK, len(shown.walker.records))

    def test_paging_keeps_a_bounded_number_of_lines(self) -> None:
        """Paging through a long file shows consecutive lines and keeps at most MAXLEN of them."""
        shown = pager(numbered(10_000))
        for _ in range(2000):
            press(shown, "page down")
            rows = [row.rstrip() for row in screen(shown)[:4]]
            first = int(rows[0].split()[1])
            self.assertEqual([f"line {number}" for number in range(first, first + 4)], rows)
            self.assertLessEqual(len(shown.walker.records), less.MAXLEN)
        self.assertGreater(first, 7000)

    def test_scroll_bar_click_jumps(self) -> None:
        """A click on the scroll bar shows that place in the file without reading the file up to it."""
        data = numbered(100_000)
        file = io.BytesIO(data)
        shown = less.Pager(less.LineSource(file), "sample.txt")
        screen(shown)
        reads = 0
        read = file.read
        readline = file.readline

        def counted_read(size: int | None = -1, /) -> bytes:
            nonlocal reads
            chunk = read(size)
            reads += len(chunk)
            return chunk

        def counted_readline(size: int | None = -1, /) -> bytes:
            nonlocal reads
            chunk = readline(size)
            reads += len(chunk)
            return chunk

        # count the bytes the click reads, whichever way the source reads them
        file.read = counted_read  # type: ignore[method-assign]
        file.readline = counted_readline  # type: ignore[method-assign]
        bar = SIZE[0] - 1
        self.assertTrue(shown.frame.mouse_event(SIZE, "mouse press", 1, bar, 2, True))
        shown.frame.mouse_event(SIZE, "mouse release", 0, bar, 2, True)
        rows = screen(shown)[:4]
        first = int(rows[0].split()[1])
        self.assertGreater(first, 40_000)
        self.assertEqual([f"line {number}" for number in range(first, first + 4)], [row.rstrip() for row in rows])
        self.assertLess(reads, len(data) // 20)


class TestPagerKeys(unittest.TestCase):
    """Keys the list box leaves to the pager."""

    def setUp(self) -> None:
        """Make a pager over 100 numbered lines."""
        self.shown = pager(numbered(100))

    def test_number_and_g_show_the_line_at_the_top(self) -> None:
        """The typed number shows in the status line, and g puts that line at the top."""
        press(self.shown, "4", "2")
        self.assertIn("42g", screen(self.shown)[-1])
        press(self.shown, "g")
        self.assertEqual("line 42", screen(self.shown)[0].rstrip())
        self.assertNotIn("42g", screen(self.shown)[-1])
        press(self.shown, "up")
        self.assertEqual("line 41", screen(self.shown)[0].rstrip())

    def test_g_alone_goes_to_the_first_line(self) -> None:
        """Without a number, g goes to the first line."""
        press(self.shown, "5", "0", "g", "g")
        self.assertEqual("line 1", screen(self.shown)[0].rstrip())

    def test_esc_forgets_the_number(self) -> None:
        """Esc drops the typed number, so a later g goes to the first line."""
        press(self.shown, "5", "0", "g", "7", "esc", "g")
        self.assertEqual("line 1", screen(self.shown)[0].rstrip())

    def test_number_is_capped(self) -> None:
        """Digits past the cap are ignored, so a long paste still goes to a line: here past the end, to the last one."""
        press(self.shown, *"9" * 5000)
        self.assertEqual("9" * less.MAX_DIGITS, self.shown.number)
        press(self.shown, "g")
        self.assertEqual("line 100", screen(self.shown)[-2].rstrip())

    def test_home_and_end(self) -> None:
        """End reads the last lines from the end of the file; home goes back to the first line."""
        shown = pager(numbered(10_000))
        screen(shown)
        press(shown, "end")
        self.assertEqual("line 10000", screen(shown)[-2].rstrip())
        self.assertEqual(less.CHUNK, len(shown.walker.records))
        press(shown, "page up")
        self.assertEqual("line 9993", screen(shown)[0].rstrip())
        press(shown, "home")
        self.assertEqual("line 1", screen(shown)[0].rstrip())

    def test_g_on_an_empty_file(self) -> None:
        """G, home and end on an empty file leave the empty screen as it is."""
        shown = pager(b"")
        press(shown, "5", "g")
        self.assertEqual("", screen(shown)[0].strip())
        self.assertEqual("", shown.number)
        press(shown, "end", "home")
        self.assertEqual("", screen(shown)[0].strip())

    def test_q_quits(self) -> None:
        """The q key leaves the main loop."""
        with self.assertRaises(urwid.ExitMainLoop):
            self.shown.unhandled_input("q")

    def test_other_input_is_left_alone(self) -> None:
        """Other keys and mouse events are not handled and leave the number alone."""
        for key in ("x", "meta 5", "\N{SUPERSCRIPT TWO}", ("mouse press", 1, 0, 0)):
            with self.subTest(key):
                self.assertIsNone(self.shown.unhandled_input(key))
                self.assertEqual("", self.shown.number)


if __name__ == "__main__":
    unittest.main()
