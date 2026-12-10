"""Tests for :class:`urwid.RecordListWalker`."""

from __future__ import annotations

import dataclasses
import gc
import sys
import typing
import unittest
import weakref

import urwid
from tests.util import collect_and_count_alive
from urwid.testing import press, render_text
from urwid.widget import TableColumn, TableLayout

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Iterable


@dataclasses.dataclass
class Item:
    """A record: an item with a count, keyed by its name."""

    name: str
    count: int = 0


def items(*names: str) -> list[Item]:
    """Return a new record for each of *names*."""
    return [Item(name) for name in names]


class Factory:
    """A widget factory that counts the widgets it builds."""

    def __init__(self) -> None:
        """Start with no widget built."""
        self.built: list[str] = []

    def __call__(self, item: Item) -> urwid.Text:
        """Return a ``Text`` showing *item*."""
        self.built.append(item.name)
        return urwid.Text(f"{item.name} {item.count}")


def make(
    names: Iterable[str] = ("a", "b", "c", "d"),
    **kwargs: typing.Any,
) -> tuple[urwid.RecordListWalker[Item, urwid.Text], Factory]:
    """Return a walker over records named *names*, keyed by name, and its factory."""
    factory = Factory()
    kwargs.setdefault("key", lambda item: item.name)
    return urwid.RecordListWalker(items(*names), factory, **kwargs), factory


def names(walker: urwid.RecordListWalker[Item, typing.Any]) -> list[str]:
    """Return the names of the records of *walker*."""
    return [item.name for item in walker.records]


def count_modified(walker: urwid.RecordListWalker[typing.Any, typing.Any]) -> list[int | None]:
    """Return the list the focus is appended to per ``"modified"`` signal of *walker*."""
    seen: list[int | None] = []
    urwid.connect_signal(walker, "modified", lambda: seen.append(walker.get_focus()[1]))
    return seen


class ConstructionTest(unittest.TestCase):
    """The arguments and the initial state."""

    def test_initial_focus(self) -> None:
        """The focus starts on the first record, or on the last one with follow_end."""
        self.assertEqual(0, make()[0].get_focus()[1])
        self.assertEqual(3, make(follow_end=True)[0].get_focus()[1])
        self.assertEqual((None, None), make(())[0].get_focus())

    def test_maxlen_keeps_the_last_records(self) -> None:
        """With maxlen, only the last records are kept, and only their keys are checked."""
        walker, _factory = make(("a", "a", "b", "c"), maxlen=2)
        self.assertEqual(["b", "c"], names(walker))

    def test_duplicate_keys(self) -> None:
        """Two records with one key, or one object twice without a key, are refused."""
        with self.assertRaises(urwid.ListWalkerError):
            make(("a", "b", "a"))
        record = Item("a")
        with self.assertRaises(urwid.ListWalkerError):
            urwid.RecordListWalker([record, record], urwid.Text)
        urwid.RecordListWalker(items("a", "a"), lambda item: urwid.Text(item.name))

    def test_invalid_arguments(self) -> None:
        """The cache and maxlen arguments must be ints of at least 0."""
        for keyword, value in (("cache", -1), ("cache", 1.5), ("cache", True), ("maxlen", -1), ("maxlen", "2")):
            with self.subTest(keyword=keyword, value=value), self.assertRaises(ValueError):
                make(**{keyword: value})


class InterfaceTest(unittest.TestCase):
    """The list walker interface over integer positions."""

    def test_positions(self) -> None:
        """Positions are the indexes of the records."""
        walker, _factory = make()
        self.assertEqual(4, len(walker))
        self.assertEqual([0, 1, 2, 3], list(walker.positions()))
        self.assertEqual([3, 2, 1, 0], list(walker.positions(reverse=True)))
        self.assertEqual(2, walker.position_index(2))
        self.assertEqual("c 0", walker[2].text)
        for position in (-1, 4):
            with self.subTest(position=position), self.assertRaises(IndexError):
                walker[position]

    def test_next_and_prev(self) -> None:
        """get_next and get_prev stop at the ends, or wrap around with wrap_around."""
        walker, _factory = make(("a", "b"))
        self.assertEqual((None, None), walker.get_prev(0))
        self.assertEqual((None, None), walker.get_next(1))
        self.assertEqual(1, walker.get_next(0)[1])
        walker.wrap_around = True
        self.assertEqual(1, walker.get_prev(0)[1])
        self.assertEqual(0, walker.get_next(1)[1])
        empty, _factory = make((), wrap_around=True)
        self.assertEqual((None, None), empty.get_next(0))
        self.assertEqual((None, None), empty.get_prev(0))

    def test_set_focus(self) -> None:
        """set_focus moves the focus and sends "modified"; a position out of range is refused."""
        walker, _factory = make()
        seen = count_modified(walker)
        walker.set_focus(2)
        self.assertEqual([2], seen)
        with self.assertRaises(IndexError):
            walker.set_focus(4)

    def test_focus_key(self) -> None:
        """focus_key reads and sets the focus by key; position() finds a key."""
        walker, _factory = make()
        self.assertEqual("a", walker.focus_key)
        walker.focus_key = "c"
        self.assertEqual(2, walker.get_focus()[1])
        self.assertEqual(3, walker.position("d"))
        with self.assertRaises(KeyError):
            walker.position("x")
        with self.assertRaises(KeyError):
            walker.focus_key = "x"
        with self.assertRaises(IndexError):
            _ = make(())[0].focus_key

    def test_identity_keys(self) -> None:
        """Without key, a record is its own key, compared by identity."""
        records = items("a", "b")
        walker = urwid.RecordListWalker(records, urwid.Text)
        self.assertIs(records[0], walker.focus_key)
        walker.focus_key = records[1]
        self.assertEqual(1, walker.position(records[1]))
        with self.assertRaises(KeyError):
            walker.position(Item("b"))

    def test_records_callbacks_are_the_walkers(self) -> None:
        """The records refuse callbacks of their own, which the walker would not call."""
        walker, _factory = make()
        with self.assertRaises(NotImplementedError):
            walker.records.set_modified_callback(lambda: None)
        with self.assertRaises(NotImplementedError):
            walker.records.set_validate_contents_modified(lambda _indices, _items: None)


class ValidationTest(unittest.TestCase):
    """Each change is checked before it applies."""

    def test_rejected_changes(self) -> None:
        """A change that gives two records one key raises and leaves the records and the focus as they were."""
        changes = {
            "append": lambda records: records.append(Item("b")),
            "insert": lambda records: records.insert(0, Item("c")),
            "extend": lambda records: records.extend(items("x", "x")),
            "item": lambda records: records.__setitem__(0, Item("b")),
            "slice": lambda records: records.__setitem__(slice(0, 1), items("x", "b")),
            "multiply": lambda records: records.__imul__(2),
        }
        for name, change in changes.items():
            with self.subTest(name):
                walker, _factory = make()
                walker.set_focus(2)
                seen = count_modified(walker)
                with self.assertRaises(urwid.ListWalkerError):
                    change(walker.records)
                self.assertEqual(["a", "b", "c", "d"], names(walker))
                self.assertEqual(2, walker.get_focus()[1])
                self.assertEqual([], seen)
                walker.records.append(Item("e"))
                self.assertEqual(4, walker.position("e"))

    def test_accepted_changes(self) -> None:
        """A key may be replaced in place, or move in the same change."""
        walker, _factory = make()
        walker.records[0] = Item("a", 1)
        walker.records[0:2] = items("b", "a")
        walker.records[::2] = items("c", "x")
        del walker.records[1]
        self.assertEqual(["c", "x", "d"], names(walker))
        self.assertEqual(1, walker.position("x"))
        with self.assertRaises(KeyError):
            walker.position("a")


class NegativeStepTest(unittest.TestCase):
    """Extended slices with a negative step."""

    def test_negative_steps(self) -> None:
        """A slice that steps backwards to index 0 is checked and applied like any other change."""
        walker, _factory = make(("a", "b", "c", "d", "e"))
        walker.records[::-1] = list(walker.records)
        self.assertEqual(["e", "d", "c", "b", "a"], names(walker))
        del walker.records[2::-1]
        self.assertEqual(["b", "a"], names(walker))
        walker.records.append(Item("e"))
        self.assertEqual(2, walker.position("e"))
        with self.assertRaises(KeyError):
            walker.position("c")


class FocusTest(unittest.TestCase):
    """The focus follows the record, then its key, then its position."""

    def test_focus_rule(self) -> None:
        """Each change moves the focus to the position of the design's rule."""
        cases: list[tuple[str, int, typing.Any, int]] = [
            ("insert above follows the object", 1, lambda r: r.insert(0, Item("x")), 2),
            ("replacement follows the key", 1, lambda r: r.__setitem__(slice(None), items("d", "c", "b", "a")), 2),
            ("replacement of the focus", 2, lambda r: r.__setitem__(2, Item("c", 5)), 2),
            ("key gone keeps the position", 1, lambda r: r.__setitem__(slice(None), items("x", "y", "z")), 1),
            ("key gone, limited", 2, lambda r: r.__setitem__(slice(None), items("x", "y")), 1),
            (
                "key gone at the last position",
                3,
                lambda r: r.__setitem__(slice(None), items("w", "x", "y", "z", "v")),
                4,
            ),
            ("deleted at the last position", 3, lambda r: r.__delitem__(3), 2),
            ("deleted in the middle", 1, lambda r: r.__delitem__(slice(0, 3)), 0),
            ("deleted range keeps the position", 1, lambda r: r.__delitem__(slice(1, 3)), 1),
            ("emptied", 1, lambda r: r.clear(), 0),
        ]
        for name, before, change, after in cases:
            with self.subTest(name):
                walker, _factory = make()
                walker.set_focus(before)
                change(walker.records)
                if walker.records:
                    self.assertEqual(after, walker.get_focus()[1])
                else:
                    self.assertEqual((None, None), walker.get_focus())

    def test_removed_focus_moves_to_the_next_record(self) -> None:
        """When a part of the records goes with the focused key, the record after them takes the focus."""
        cases: list[tuple[str, int, typing.Any]] = [
            ("deleted", 3, lambda r: r.__delitem__(slice(2, 5))),
            ("replaced", 4, lambda r: r.__setitem__(slice(2, 5), [Item("x")])),
        ]
        for name, before, change in cases:
            with self.subTest(name):
                walker, _factory = make([str(number) for number in range(10)])
                walker.set_focus(before)
                change(walker.records)
                self.assertEqual("5", walker.focus_key)

    def test_without_key_new_objects_keep_the_position(self) -> None:
        """Without key, records replaced by new objects keep the focus at its position."""
        walker = urwid.RecordListWalker(items("a", "b", "c"), lambda item: urwid.Text(item.name))
        walker.set_focus(1)
        walker.records[:] = items("c", "b", "a", "z")
        self.assertEqual(1, walker.get_focus()[1])

    def test_filling_an_empty_walker(self) -> None:
        """Records added to an empty walker take the focus at the first one, or the last one with follow_end."""
        walker, _factory = make(())
        walker.records[:] = items("a", "b", "c")
        self.assertEqual(0, walker.get_focus()[1])
        log, _factory = make((), follow_end=True)
        log.records.extend(items("a", "b", "c"))
        self.assertEqual(2, log.get_focus()[1])
        log.records.append(Item("d"))
        self.assertEqual(3, log.get_focus()[1])

    def test_sort_keeps_the_record(self) -> None:
        """sort() keeps the focus on its record and builds no widget again."""
        walker, factory = make(("b", "d", "a", "c"))
        walker.set_focus(1)
        walker.get_focus()
        built = len(factory.built)
        seen = count_modified(walker)
        walker.sort(key=lambda item: item.name, reverse=True)
        self.assertEqual(["d", "c", "b", "a"], names(walker))
        self.assertEqual("d", walker.focus_key)
        self.assertEqual([0], seen)
        walker.get_focus()
        self.assertEqual(built, len(factory.built))


class ModifiedTest(unittest.TestCase):
    """One "modified" per change, after the focus is settled."""

    def test_one_signal_per_change(self) -> None:
        """Each change sends one "modified", whose handler sees the new focus."""
        walker, _factory = make(maxlen=4)
        walker.set_focus(1)
        seen = count_modified(walker)
        walker.records.insert(0, Item("x"))
        walker.records[:] = items("d", "c", "b", "a")
        walker.records.append(Item("y"))
        walker.refresh("y")
        walker.refresh()
        self.assertEqual([2, 2, 1, 1, 1], seen)

    def test_maxlen_trim(self) -> None:
        """With maxlen, an append drops the first records and an insert at the top the last ones."""
        walker, _factory = make(("a", "b", "c"), maxlen=3, follow_end=True)
        walker.records.append(Item("d"))
        self.assertEqual(["b", "c", "d"], names(walker))
        self.assertEqual("d", walker.focus_key)
        walker.records.insert(0, Item("x"))
        self.assertEqual(["x", "b", "c"], names(walker))
        self.assertEqual("c", walker.focus_key)
        walker.records.extend(items("y", "z", "v", "w"))
        self.assertEqual(["z", "v", "w"], names(walker))
        self.assertEqual(0, walker.position("z"))

    def test_maxlen_raising_handler(self) -> None:
        """A "modified" handler that raises does not leave more records than maxlen."""
        walker, _factory = make(("a", "b"), maxlen=2)

        def fail() -> None:
            raise RuntimeError("handler")

        urwid.connect_signal(walker, "modified", fail)
        with self.assertRaises(RuntimeError):
            walker.records.append(Item("c"))
        self.assertEqual(["b", "c"], names(walker))


class CacheTest(unittest.TestCase):
    """Widgets are built when asked for and kept by key."""

    def test_reuse_and_rebuild(self) -> None:
        """A widget is reused while its record is the same object, and built again otherwise."""
        walker, factory = make()
        first = walker[1]
        self.assertIs(first, walker[1])
        self.assertEqual(["b"], factory.built)
        walker.records[1] = Item("b", 3)
        self.assertEqual("b 3", walker[1].text)
        self.assertEqual(["b", "b"], factory.built)

    def test_widgets_come_back_with_their_records(self) -> None:
        """A filter and its removal reuse the widgets of the records that return."""
        walker, factory = make()
        every = list(walker.records)
        widgets = [walker[position] for position in walker.positions()]
        walker.records[:] = [item for item in every if item.name != "b"]
        walker.records[:] = every
        self.assertEqual(widgets, [walker[position] for position in walker.positions()])
        self.assertEqual(["a", "b", "c", "d"], factory.built)

    def test_refresh(self) -> None:
        """refresh(key) builds those widgets again; refresh() builds every widget again."""
        walker, factory = make()
        for position in walker.positions():
            walker[position]
        walker.records[2].count = 7
        walker.refresh("c")
        self.assertEqual("c 7", walker[2].text)
        walker[1]
        self.assertEqual(["a", "b", "c", "d", "c"], factory.built)
        walker.refresh()
        walker[0]
        walker[3]
        self.assertEqual(["a", "b", "c", "d", "c", "a", "d"], factory.built)

    def test_refresh_unknown_key(self) -> None:
        """A key no record has is refused, and nothing is refreshed."""
        walker, factory = make()
        walker[0]
        seen = count_modified(walker)
        with self.assertRaises(KeyError):
            walker.refresh("a", "x")
        walker[0]
        self.assertEqual(["a"], factory.built)
        self.assertEqual([], seen)

    def test_least_recently_used_goes_first(self) -> None:
        """Past the cache size the least recently used widget is dropped, but never the one in focus."""
        walker, factory = make(("a", "b", "c", "d", "e"), cache=2)
        walker[0]
        walker[1]
        walker[2]
        walker[3]
        self.assertEqual(["a", "b", "c", "d"], factory.built)
        walker[0]
        self.assertEqual(["a", "b", "c", "d"], factory.built)
        walker[1]
        self.assertEqual(["a", "b", "c", "d", "b"], factory.built)
        walker.set_focus(4)
        focused = walker.get_focus()[0]
        for position in range(4):
            walker[position]
        self.assertIs(focused, walker.get_focus()[0])

    def test_four_views(self) -> None:
        """A cache smaller than four views does not build the rows of a list box at every render."""
        for cache in (0, 64):
            with self.subTest(cache=cache):
                walker, factory = make([f"r{number}" for number in range(100)], cache=cache)
                scrolled = urwid.ScrollBar(urwid.ListBox(walker))
                scrolled.render((20, 40), focus=True)
                built = len(factory.built)
                self.assertEqual(100, built)
                scrolled.render((20, 40), focus=True)
                press(scrolled, (20, 40), "page down", "page down")
                scrolled.render((20, 40), focus=True)
                self.assertEqual(built, len(factory.built))

    def test_one_long_measurement_expires(self) -> None:
        """A render that measures every record raises the cache limit only until a few renders have not done it."""
        walker, _factory = make([str(number) for number in range(1000)], cache=0)
        listbox = urwid.ListBox(walker)
        self.assertEqual(1000, listbox.rows((20,)))
        for width in range(20, 60):
            listbox.render((width, 10), focus=True)
        walker.records[:] = items(*(f"new{number}" for number in range(1000)))
        listbox.render((20, 10), focus=True)
        self.assertLess(len(walker._cache), 100)

    def test_stale_entry_keeps_its_record(self) -> None:
        """A widget waiting to be built again keeps its record, so without key no new record takes its ``id()``."""
        records = items("a")
        walker = urwid.RecordListWalker(records, lambda item: urwid.Text(item.name))
        walker[0]
        walker.refresh()
        ref = weakref.ref(records[0])
        walker.records.clear()
        records.clear()
        gc.collect()
        self.assertIsNotNone(ref())

    def test_container_keeps_its_focus(self) -> None:
        """A container widget built again for the same key takes the focus position of the one it replaces."""
        layout = TableLayout([TableColumn("name"), TableColumn("load")])

        def row(item: Item) -> urwid.TableRow:
            return layout.row([urwid.Edit(edit_text=item.name), urwid.Edit(edit_text=str(item.count))], data=item)

        walker = urwid.RecordListWalker(items("a", "b"), row, key=lambda item: item.name)
        walker[0].focus_position = 1
        walker.refresh("a")
        self.assertEqual(1, walker[0].focus_position)
        walker.records[0] = Item("a", 9)
        self.assertEqual(1, walker[0].focus_position)
        self.assertEqual(0, walker[1].focus_position)


class ListBoxTest(unittest.TestCase):
    """The walker in a list box."""

    def test_plain_list_box(self) -> None:
        """A list box shows the records, moves the focus, and follows the focused key through a replacement."""
        walker = urwid.RecordListWalker(
            items("a", "b", "c", "d"),
            lambda item: urwid.SelectableIcon(item.name),
            key=lambda item: item.name,
        )
        listbox = urwid.ListBox(walker)
        self.assertEqual(["a", "b", "c"], render_text(listbox, (5, 3), strip=True))
        press(listbox, (5, 3), "down", "down")
        self.assertEqual("c", walker.focus_key)
        walker.records[:] = items("x", "c", "a")
        self.assertEqual(1, listbox.focus_position)
        self.assertEqual(["x", "c", "a"], render_text(listbox, (5, 3), strip=True))

    def test_table_rows(self) -> None:
        """Rows built through a table layout share their widths in a list box."""
        layout = TableLayout([TableColumn("name"), TableColumn("n", align="right")], dividechars=1)

        def row(item: Item) -> urwid.TableRow:
            return layout.row([item.name, str(item.count)], data=item)

        walker = urwid.RecordListWalker([Item("apricot", 7), Item("fig", 12)], row, key=lambda item: item.name)
        listbox = urwid.ListBox(walker)
        self.assertEqual(["apricot  7", "fig     12"], render_text(listbox, (10, 2), strip=True))
        walker.records.append(Item("long-item-name", 1))
        press(listbox, (40, 3), "end")
        self.assertEqual("long-item-name", walker.focus_key)
        self.assertIs(walker.records[2], walker[2].data)


class Source:
    """A lazy source of the numbers 0 to *size* - 1, where a number is its own index, counting the loads."""

    def __init__(self, size: int) -> None:
        """Hold the numbers below *size*."""
        self.numbers = list(range(size))
        self.loads = 0

    def load(self, anchor: int | None, count: int, *, before: bool) -> list[int]:
        """Return up to *count* numbers after *anchor*, or before it."""
        self.loads += 1
        if anchor is None:
            anchor = len(self.numbers) if before else -1
        if before:
            return self.numbers[max(0, anchor - count) : anchor]
        return self.numbers[anchor + 1 : anchor + 1 + count]


def lazy(source: Source, **kwargs: typing.Any) -> urwid.RecordListWalker[int, urwid.SelectableIcon]:
    """Return a walker over *source* that loads 16 numbers at a time and keeps at most 64."""
    kwargs.setdefault("maxlen", 64)
    return urwid.RecordListWalker(
        (),
        lambda number: urwid.SelectableIcon(str(number)),
        key=lambda number: number,
        load=source.load,
        chunk=16,
        **kwargs,
    )


def shown(widget: urwid.Widget, size: tuple[int, int]) -> list[int]:
    """Return the numbers *widget* shows at *size*."""
    return [int(line.split()[0]) for line in render_text(widget, size, focus=True) if line.strip()]


class LazySourceTest(unittest.TestCase):
    """Records loaded from a source as they are reached."""

    def test_arguments(self) -> None:
        """A window smaller than two chunks, wrapping around, and an estimate without a source are refused."""
        source = Source(10)
        cases = {
            "small window": {"load": source.load, "chunk": 8, "maxlen": 15},
            "wrap around": {"load": source.load, "wrap_around": True},
            "estimate without load": {"estimate": lambda number: (number, 10)},
            "locate without estimate": {"load": source.load, "locate": lambda index: index},
            "no chunk": {"load": source.load, "chunk": 0},
        }
        for name, kwargs in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                urwid.RecordListWalker((), urwid.Text, **kwargs)

    def test_nothing_is_read_before_it_is_shown(self) -> None:
        """The source is first read when the walker is shown, from its end with follow_end."""
        source = Source(100)
        walker = lazy(source)
        self.assertEqual(0, source.loads)
        self.assertEqual(0, walker.get_focus()[1])
        self.assertEqual(list(range(16)), list(walker.records))
        log = lazy(Source(100), follow_end=True)
        self.assertEqual(15, log.get_focus()[1])
        self.assertEqual(99, log.focus_key)

    def test_empty_source(self) -> None:
        """An empty source is read once and shows nothing."""
        source = Source(0)
        walker = lazy(source)
        self.assertFalse(walker)
        self.assertEqual((None, None), walker.get_focus())
        self.assertEqual([], list(walker.positions()))
        self.assertEqual(1, source.loads)

    def test_positions_read_the_source(self) -> None:
        """Iterating the positions reads the whole source from either end; no position lies past its end."""
        walker = lazy(Source(40))
        self.assertEqual(list(range(40)), [int(walker[position].text) for position in walker.positions()])
        with self.assertRaises(IndexError):
            walker.position_index(40)
        log = lazy(Source(40))
        backwards = list(log.positions(reverse=True))
        self.assertEqual(list(range(39, -1, -1)), [int(log[position].text) for position in backwards])
        self.assertLess(backwards[-1], 0)

    def test_paging_through_the_source(self) -> None:
        """Paging down and up shows consecutive records while at most maxlen of them are loaded."""
        source = Source(10_000)
        walker = lazy(source)
        listbox = urwid.ListBox(walker)
        size = (8, 10)
        previous = shown(listbox, size)
        for key in ["page down"] * 300 + ["page up"] * 150:
            press(listbox, size, key)
            numbers = shown(listbox, size)
            self.assertEqual(list(range(numbers[0], numbers[0] + 10)), numbers)
            self.assertLessEqual(len(walker.records), 64)
            previous = numbers
        self.assertEqual(list(range(1500, 1510)), previous)
        self.assertLess(source.loads, 300)

    def test_end_and_home(self) -> None:
        """End and Home load the last and the first records of the source, and paging up reads backwards."""
        source = Source(10_000)
        walker = lazy(source)
        listbox = urwid.ListBox(walker)
        size = (8, 10)
        press(listbox, size, "end")
        self.assertEqual(list(range(9990, 10_000)), shown(listbox, size))
        self.assertLessEqual(len(walker.records), 64)
        press(listbox, size, *["page up"] * 20)
        numbers = shown(listbox, size)
        self.assertEqual(list(range(numbers[0], numbers[0] + 10)), numbers)
        self.assertLess(numbers[0], 9990 - 150)
        self.assertLess(walker.get_focus()[1], 0)
        press(listbox, size, "home")
        self.assertEqual(list(range(10)), shown(listbox, size))
        self.assertLess(source.loads, 40)

    def test_loading_keeps_the_positions(self) -> None:
        """A load that drops records keeps the position of every record still loaded, and sends no "modified"."""
        walker = lazy(Source(1000))
        walker.set_focus(40)
        seen = count_modified(walker)
        before = {number: walker.position(number) for number in walker.records}
        while walker.records[0] < 100:
            walker.get_next(walker.position(walker.records[-1]))
        self.assertEqual([], seen)
        for number, position in before.items():
            if number in walker.records:
                self.assertEqual(position, walker.position(number))
        self.assertEqual(walker.position(walker.records[0]), walker.records[0])

    def test_load_at(self) -> None:
        """load_at() shows a record in the middle of the source, and the records around it load as they are shown."""
        source = Source(10_000)
        walker = lazy(source)
        listbox = urwid.ListBox(walker)
        size = (8, 10)
        shown(listbox, size)
        seen = count_modified(walker)
        walker.load_at(5000)
        self.assertEqual(1, len(seen))
        self.assertEqual([5000], list(walker.records))
        self.assertEqual(5000, walker.focus_key)
        listbox.set_focus_valign("middle")
        numbers = shown(listbox, size)
        self.assertEqual(list(range(numbers[0], numbers[0] + 10)), numbers)
        self.assertIn(5000, numbers)
        self.assertGreater(5000, numbers[0])
        press(listbox, size, "home")
        self.assertEqual(list(range(10)), shown(listbox, size))
        with self.assertRaises(urwid.ListWalkerError):
            make()[0].load_at(Item("a"))

    def test_scrolling_keeps_the_focus(self) -> None:
        """Records loaded as the list box scrolls leave the focus where it is, also with follow_end."""
        walker = lazy(Source(100), follow_end=True)
        self.assertEqual(0, next(iter(walker.positions())))
        walker.set_focus(15)
        walker.get_next(15)
        self.assertEqual(32, len(walker.records))
        self.assertEqual(15, walker.focus_key)

    def test_window_smaller_than_the_view(self) -> None:
        """A load keeps the focus and the records on screen, also when maxlen is smaller than the view."""
        for follow_end, key, focus in ((False, "page down", 0), (True, "page up", 99)):
            with self.subTest(follow_end=follow_end):
                walker = urwid.RecordListWalker(
                    (),
                    lambda number: urwid.SelectableIcon(str(number)),
                    key=lambda number: number,
                    load=Source(100).load,
                    chunk=2,
                    maxlen=4,
                    follow_end=follow_end,
                )
                listbox = urwid.ListBox(walker)
                size = (6, 10)
                shown(listbox, size)
                self.assertEqual(focus, walker.focus_key)
                for _ in range(30):
                    press(listbox, size, key)
                    numbers = shown(listbox, size)
                    self.assertEqual(list(range(numbers[0], numbers[0] + 10)), numbers)
                    self.assertLessEqual(len(walker.records), 4 + 2 * size[1])
                kept = len(walker.records)
                walker.sort(key=lambda number: -number)
                self.assertEqual(kept, len(walker.records))

    def test_walk_outside_a_render(self) -> None:
        """A long walk of get_next() outside a render keeps at most maxlen and two typical renders."""
        walker = lazy(Source(10_000))
        listbox = urwid.ListBox(walker)
        size = (8, 10)
        for _ in range(3):
            press(listbox, size, "page down")
            shown(listbox, size)
        position = walker.get_focus()[1]
        for _ in range(3000):
            position = walker.get_next(position)[1]
        self.assertLessEqual(len(walker.records), 64 + 2 * 2 * size[1])

    def test_load_more(self) -> None:
        """When the source grows, load_more() adds the new records at the end, which the focus follows."""
        source = Source(100)
        walker = lazy(source, follow_end=True)
        listbox = urwid.ListBox(walker)
        size = (8, 10)
        shown(listbox, size)
        source.numbers.extend(range(100, 150))
        self.assertTrue(walker.load_more())
        self.assertEqual(list(range(140, 150)), shown(listbox, size))
        self.assertFalse(walker.load_more())
        press(listbox, size, *["page up"] * 10)
        top = shown(listbox, size)
        source.numbers.append(150)
        walker.load_more()
        self.assertEqual(top, shown(listbox, size))
        with self.assertRaises(urwid.ListWalkerError):
            make()[0].load_more()

    def test_failing_focus_callback_keeps_the_load(self) -> None:
        """A load whose focus moved callback raises keeps the positions, the ends and the "modified" it gives."""

        def fail(*_focus: object) -> None:
            msg = "callback"
            raise RuntimeError(msg)

        def grow(walker: urwid.RecordListWalker[int, urwid.SelectableIcon], source: Source) -> None:
            source.numbers.append(10_000)
            walker.load_more()

        walker_type: typing.TypeAlias = urwid.RecordListWalker[int, urwid.SelectableIcon]
        # the walker set up, the change, the focus and its position after it, and the "modified" the change sends
        cases: dict[
            str, tuple[Callable[[walker_type], object], Callable[[walker_type, Source], object], int, int, int]
        ] = {
            "load before": (
                lambda walker: walker.load_at(5000),
                lambda walker, _source: walker.set_focus(-5),
                5000,
                0,
                0,
            ),
            "load at": (
                lambda walker: walker.set_focus(10),
                lambda walker, _source: walker.load_at(5000),
                5000,
                0,
                1,
            ),
            "load more": (
                lambda walker: walker.get_focus(),
                grow,
                10_000,
                16,
                1,
            ),
        }
        for name, (prepare, change, focus, focus_position, modified) in cases.items():
            with self.subTest(name):
                source = Source(10_000)
                walker = lazy(source, follow_end=name == "load more")
                prepare(walker)
                seen = count_modified(walker)
                walker.records.set_focus_moved_callback(fail)
                with self.assertRaises(RuntimeError):
                    change(walker, source)
                walker.records.set_focus_moved_callback(lambda *_focus: None)
                self.assertEqual(modified, len(seen))
                self.assertEqual(focus, walker.focus_key)
                self.assertEqual(focus_position, walker.get_focus()[1])
                self.assertEqual(focus_position - 1, walker.get_prev(focus_position)[1])
                self.assertEqual(str(focus - 1), walker[focus_position - 1].text)

    def test_load_inside_a_callback_keeps_the_positions(self) -> None:
        """A load made by a "modified" handler or a focus moved callback during load_at() keeps positions and ends."""
        with self.subTest("modified handler"):
            source = Source(10_000)
            walker = lazy(source)
            walker.get_focus()

            def load_next() -> None:
                position = walker.get_focus()[1]
                if position is not None:
                    walker.get_next(position)

            urwid.connect_signal(walker, "modified", load_next)
            walker.load_at(9990)
            self.assertEqual(9999, walker.records[-1])
            source.numbers.append(10_000)
            self.assertTrue(walker.load_more())

        # the position each focus moved callback reads, which loads the records after or before the focus
        for name, reached, number in (("callback after", 1, 8001), ("callback before", -3, 7997)):
            with self.subTest(name):
                walker = lazy(Source(10_000))
                walker.load_at(5000)
                walker.set_focus(-5)
                walker.records.set_focus_moved_callback(lambda *_focus, w=walker, at=reached: w[at])
                walker.load_at(8000)
                walker.records.set_focus_moved_callback(lambda *_focus: None)
                self.assertEqual(0, walker.position(8000))
                self.assertEqual(str(number), walker[reached].text)
                self.assertEqual(-1, walker.get_prev(0)[1])

    def test_load_after_inside_a_load_before(self) -> None:
        """A load after the records, made by a focus moved callback of a load before them, sends no "modified"."""
        walker = lazy(Source(10_000))
        listbox = urwid.ListBox(walker)
        walker.load_at(5000)
        for position in range(64):
            walker.set_focus(position)
        for _ in range(6):
            render_text(listbox, (8, 20))
        seen = count_modified(walker)
        calls: list[None] = []

        def load_after(*_focus: object) -> None:
            if not calls:
                calls.append(None)
                self.assertIsNotNone(walker.get_next(walker.position(walker.records[-1]))[0])

        walker.records.set_focus_moved_callback(load_after)
        self.assertEqual("4999", walker[-1].text)
        walker.records.set_focus_moved_callback(lambda *_focus: None)
        self.assertTrue(calls)
        self.assertEqual([], seen)
        self.assertEqual(5063, walker.focus_key)
        self.assertEqual(63, walker.position(5063))

    def test_load_inside_a_load_keeps_the_kept_records(self) -> None:
        """A load made by a focus moved callback of another load leaves that load the records it keeps."""
        walker = lazy(Source(10_000))
        listbox = urwid.ListBox(walker)
        walker.load_at(5000)
        for position in range(64):
            walker.set_focus(position)
        for _ in range(6):
            render_text(listbox, (8, 20))
        for position in range(64, 80):
            walker.set_focus(position)
        walker.set_focus(walker.position(walker.records[-1]))
        focus = walker.focus_key
        loaded: list[None] = []

        def load_last(*_focus: object) -> None:
            if not loaded:
                loaded.append(None)
                self.assertIsNotNone(walker.get_next(walker.position(walker.records[-1]))[0])

        walker.records.set_focus_moved_callback(load_last)
        self.assertIsNotNone(walker.get_prev(walker.position(walker.records[0]))[0])
        walker.records.set_focus_moved_callback(lambda *_focus: None)
        self.assertTrue(loaded)
        self.assertEqual(focus, walker.focus_key)

    def test_load_at_inside_a_load(self) -> None:
        """load_at(), called by a focus moved callback of a load, sends its "modified"."""
        walker = lazy(Source(10_000))
        walker.load_at(5000)
        walker.set_focus(9)
        seen = count_modified(walker)
        replaced: list[None] = []

        def load_at(*_focus: object) -> None:
            if not replaced:
                replaced.append(None)
                walker.load_at(8000)

        walker.records.set_focus_moved_callback(load_at)
        self.assertEqual("7999", walker[-1].text)
        walker.records.set_focus_moved_callback(lambda *_focus: None)
        self.assertEqual(1, len(seen))
        self.assertEqual(0, walker.position(8000))

    def test_trim_keeps_the_positions(self) -> None:
        """The records a trim to maxlen drops move no position, also for a focus moved callback that runs in it."""

        def fail(*_focus: object) -> None:
            msg = "callback"
            raise RuntimeError(msg)

        for name, raises in (("callback raises", True), ("callback reads", False)):
            with self.subTest(name):
                walker = lazy(Source(10_000))
                for position in range(64):
                    walker.set_focus(position)
                walker.get_focus()
                read: list[str] = []
                walker.records.set_focus_moved_callback(
                    fail if raises else lambda *_focus, w=walker, texts=read: texts.append(w[40].text),
                )
                if raises:
                    with self.assertRaises(RuntimeError):
                        walker.get_next(83)
                else:
                    self.assertEqual("84", walker[84].text)
                walker.records.set_focus_moved_callback(lambda *_focus: None)
                self.assertGreater(walker.records[0], 0)
                self.assertEqual(63, walker.position(63))
                self.assertEqual(["40", "10"], [walker[40].text, walker[10].text])
                self.assertEqual(set() if raises else {"40"}, set(read))

    def test_failed_load_keeps_the_ends(self) -> None:
        """A load the walker refuses for a duplicate key changes nothing, and leaves the source to be read again."""

        class Overlapping(Source):
            """A source whose first read of the kind given repeats a record."""

            def __init__(self, *, before: bool, anchored: bool) -> None:
                """Hold the numbers below 20, repeating one in the first read *before* an anchor, or from an end."""
                super().__init__(20)
                self.overlap: tuple[bool, bool] | None = (before, anchored)

            def load(self, anchor: int | None, count: int, *, before: bool) -> list[int]:
                """Return the numbers after or before *anchor*, the first read of the kind given with a repeat."""
                numbers = super().load(anchor, count, before=before)
                if self.overlap == (before, anchor is not None):
                    self.overlap = None
                    return [*numbers, numbers[0] if anchor is None else anchor]
                return numbers

        with self.subTest("load after"):
            walker = lazy(Overlapping(before=False, anchored=True))
            walker.get_focus()
            with self.assertRaises(urwid.ListWalkerError):
                walker.get_next(15)
            self.assertEqual(16, walker.get_next(15)[1])
            self.assertEqual(19, walker.records[-1])

        with self.subTest("load before"):
            walker = lazy(Overlapping(before=True, anchored=True))
            walker.load_at(10)
            with self.assertRaises(urwid.ListWalkerError):
                walker.get_prev(0)
            self.assertEqual(-1, walker.get_prev(0)[1])
            self.assertEqual(0, walker.records[0])

        with self.subTest("jump to the end"):
            walker = lazy(Overlapping(before=True, anchored=False))
            walker.get_focus()
            seen = count_modified(walker)
            with self.assertRaises(urwid.ListWalkerError):
                list(walker.positions(reverse=True))
            self.assertEqual([], seen)
            self.assertEqual(list(range(16)), list(walker.records))
            self.assertEqual(
                list(range(19, -1, -1)), [int(walker[position].text) for position in walker.positions(reverse=True)]
            )

    def test_position_at_index(self) -> None:
        """position_at_index() is the reverse of position_index(), and None where only walking could tell."""
        records, _factory = make()
        self.assertEqual([0, 2, 3, 0], [records.position_at_index(index) for index in (0, 2, 9, -1)])
        self.assertIsNone(make(())[0].position_at_index(0))
        source = Source(1000)
        located = lazy(source, estimate=lambda number: (number, 1000), locate=lambda index: min(max(index, 0), 999))
        located.get_focus()
        loads = source.loads
        position = located.position_at_index(700)
        self.assertEqual(700, located.records[position - located.position(located.records[0])])
        self.assertEqual(loads, source.loads)
        self.assertEqual(700, located.position_index(position))
        empty = lazy(Source(0), estimate=lambda number: (number, 1), locate=lambda index: None)
        self.assertIsNone(empty.position_at_index(3))
        unlocated = lazy(Source(1000), estimate=lambda number: (number, 1000))
        unlocated.get_focus()
        self.assertIsNone(unlocated.position_at_index(700))
        windowed = lazy(Source(1000))
        self.assertEqual(40, windowed.records[windowed.position_at_index(40)])
        self.assertEqual(
            999, windowed.records[windowed.position_at_index(5000) - windowed.position(windowed.records[0])]
        )

    def test_scroll_bar_click(self) -> None:
        """With locate, a click on the scroll bar shows the place at once instead of reading up to it."""
        source = Source(100_000)
        walker = lazy(
            source,
            estimate=lambda number: (number, 100_000),
            locate=lambda index: min(max(index, 0), 99_999),
        )
        scrolled = urwid.ScrollBar(urwid.ListBox(walker), scroll_by_focus=True)
        size = (10, 10)
        scrolled.render(size, focus=True)
        loads = source.loads
        scrolled.mouse_event(size, "mouse press", 1, 9, 5, True)
        scrolled.mouse_event(size, "mouse release", 0, 9, 5, True)
        numbers = shown(scrolled, size)
        self.assertGreater(numbers[0], 40_000)
        self.assertEqual(list(range(numbers[0], numbers[0] + 10)), numbers)
        self.assertLess(source.loads - loads, 5)

    def test_scroll_bar(self) -> None:
        """A scroll bar takes the length and the index from estimate, and the loaded records without it."""
        source = Source(10_000)
        walker = lazy(source, estimate=lambda number: (number, 10_000))
        scrolled = urwid.ScrollBar(urwid.ListBox(walker))
        size = (10, 10)
        press(scrolled, size, "end")
        self.assertEqual(10_000, len(walker))
        self.assertEqual(9999, walker.position_index(walker.get_focus()[1]))
        rows = render_text(scrolled, size, focus=True)
        self.assertEqual("9999", rows[-1].split()[0])
        self.assertLess(source.loads, 10)
        plain = lazy(Source(10_000))
        plain.get_focus()
        self.assertEqual(16, len(plain))


class LeakTest(unittest.TestCase):
    """The records do not keep the walker alive."""

    def test_walker_is_freed(self) -> None:
        """A dropped walker is collected, and its records keep working as a list."""
        walker, _factory = make(maxlen=4)
        records = walker.records
        ref = weakref.ref(walker)
        del walker
        self.assertEqual(0, collect_and_count_alive([ref]))
        records.append(Item("e"))
        self.assertEqual(["b", "c", "d", "e"], [item.name for item in records])

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting freeing at once")
    def test_walker_is_freed_without_a_collector_run(self) -> None:
        """A dropped walker that built widgets is freed by reference counting alone."""
        walker, _factory = make(maxlen=8)
        listbox = urwid.ListBox(walker)
        listbox.render((5, 3))
        ref = weakref.ref(walker)
        records_ref: weakref.ReferenceType[typing.Any] = weakref.ref(walker.records)
        was_enabled = gc.isenabled()
        gc.disable()
        try:
            del walker, listbox
            self.assertIsNone(ref())
            self.assertIsNone(records_ref())
        finally:
            if was_enabled:
                gc.enable()
