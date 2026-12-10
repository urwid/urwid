"""Tests for :class:`urwid.GroupedListWalker` and :class:`urwid.RowGroup`."""

from __future__ import annotations

import sys
import typing
import unittest
import weakref

import urwid
from tests.util import collect_and_count_alive
from urwid.testing import click, press, render_text


def rows(*texts: str) -> list[urwid.Text]:
    """Return one ``Text`` row per text."""
    return [urwid.Text(text) for text in texts]


def text_of(walker: urwid.GroupedListWalker, position: tuple[urwid.RowGroup, int | None]) -> str:
    """Return the text of the row at *position*, or ``"<title>"`` for a header."""
    group, number = position
    widget = walker[position]
    if number is None:
        return f"<{group.header.title.text}>"  # type: ignore[attr-defined]
    return widget.text  # type: ignore[attr-defined]


class Recorder:
    """Records both signals of a walker, with the state seen inside each handler."""

    def __init__(self, walker: urwid.GroupedListWalker) -> None:
        """Connect to *walker*."""
        self.walker = walker
        #: ``("modified", focus position, visible count)`` or ``("dropped", group, count, len(group))``.
        self.calls: list[tuple[typing.Any, ...]] = []
        urwid.connect_signal(walker, "modified", self.modified)
        urwid.connect_signal(walker, "dropped", self.dropped)

    def modified(self, *args: object) -> None:
        """Record a ``"modified"`` signal; it must carry no argument."""
        if args:
            raise AssertionError(f"modified sent arguments {args!r}")
        self.calls.append(("modified", self.walker.get_focus()[1], len(self.walker)))

    def dropped(self, group: urwid.RowGroup, count: int) -> None:
        """Record a ``"dropped"`` signal."""
        self.calls.append(("dropped", group, count, len(group)))

    def names(self) -> list[str]:
        """Return the signal names in order, and forget them."""
        names = [call[0] for call in self.calls]
        self.calls.clear()
        return names


class RowGroupTest(unittest.TestCase):
    """The group as a container, and the walk protocol."""

    def test_container(self) -> None:
        """Length, iteration, row numbers that never restart, and ``clear``."""
        walker = urwid.GroupedListWalker(group_maxlen=2)
        group = walker.add_group("G", rows=rows("a", "b", "c"))
        self.assertEqual(2, len(group))
        self.assertEqual(["b", "c"], [row.text for row in group])  # type: ignore[attr-defined]
        self.assertEqual((1, 1, 2), (group.first, group.dropped, group.maxlen))
        group.clear()
        self.assertEqual((0, 3, 1), (len(group), group.first, group.dropped))
        group.append(urwid.Text("d"))
        group.expanded = True
        self.assertEqual([(group, None), (group, 3)], list(walker.positions()))

    def test_walk_matches_positions(self) -> None:
        """Walking with ``get_next`` and ``get_prev`` gives ``positions()`` in both directions."""
        walker = urwid.GroupedListWalker()
        walker.add_group("A", rows=rows("a0", "a1"), expanded=True)
        walker.add_group("B", rows=rows("b0"))
        walker.add_group("C", expanded=True)
        walker.add_group("D", rows=rows("d0"), expanded=True)
        forward = list(walker.positions())
        self.assertEqual(["<A>", "a0", "a1", "<B>", "<C>", "<D>", "d0"], [text_of(walker, p) for p in forward])
        self.assertEqual(len(forward), len(walker))
        walked = [forward[0]]
        while (step := walker.get_next(walked[-1]))[1] is not None:
            walked.append(step[1])
        self.assertEqual(forward, walked)
        back = [forward[-1]]
        while (step := walker.get_prev(back[-1]))[1] is not None:
            back.append(step[1])
        self.assertEqual(forward[::-1], back)
        self.assertEqual(forward[::-1], list(walker.positions(reverse=True)))

    def test_invalid_positions(self) -> None:
        """Hidden, dropped and foreign positions raise ``IndexError``."""
        walker = urwid.GroupedListWalker(group_maxlen=1)
        group = walker.add_group("G", rows=rows("a", "b"))
        other = urwid.GroupedListWalker().add_group("O")
        for position in ((group, 1), (group, 0), (other, None), ("x", None), None):
            with self.subTest(position=position):
                with self.assertRaises(IndexError):
                    walker[position]  # type: ignore[index]  # pylint: disable=pointless-statement
                with self.assertRaises(IndexError):
                    walker.set_focus(position)  # type: ignore[arg-type]
        group.expanded = True
        with self.assertRaises(IndexError):
            walker.set_focus((group, 0))
        walker.set_focus((group, 1))
        self.assertEqual((group, 1), walker.get_focus()[1])

    def test_row_validation(self) -> None:
        """A non-widget raises ``TypeError``, a box-only widget ``ValueError``; a failed batch changes nothing."""
        walker = urwid.GroupedListWalker()
        group = walker.add_group("G", rows=rows("a"), expanded=True)
        bad: dict[str, tuple[object, type[Exception]]] = {
            "not a widget": ("text", TypeError),
            "box only": (urwid.SolidFill("#"), ValueError),
        }
        for name, (row, error) in bad.items():
            with self.subTest(name):
                with self.assertRaises(error):
                    group.append(row)  # type: ignore[arg-type]
                with self.assertRaises(error):
                    group.extend([urwid.Text("ok"), row])  # type: ignore[list-item]
                with self.assertRaises(error):
                    walker.add_group("H", rows=[urwid.Text("ok"), row])  # type: ignore[list-item]
                self.assertEqual(1, len(group))
                self.assertEqual((group,), walker.groups)
                self.assertEqual(2, len(walker))

    def test_invalid_arguments(self) -> None:
        """Negative bounds and foreign groups are rejected."""
        for keyword in ("maxlen", "group_maxlen"):
            with self.subTest(keyword), self.assertRaises(ValueError):
                urwid.GroupedListWalker(**{keyword: -1})
        walker = urwid.GroupedListWalker()
        foreign = urwid.GroupedListWalker().add_group("F")
        with self.assertRaises(ValueError):
            walker.add_group("G", before=foreign)
        with self.assertRaises(ValueError):
            walker.remove_group(foreign)


class GroupOrderTest(unittest.TestCase):
    """Adding and removing groups."""

    def test_add_before_and_remove(self) -> None:
        """``before`` inserts in place; removing the focus group moves the focus to the next, previous or none."""
        walker = urwid.GroupedListWalker()
        a = walker.add_group("A")
        c = walker.add_group("C")
        b = walker.add_group("B", before=c)
        z = walker.add_group("Z", before=a)
        self.assertEqual((z, a, b, c), walker.groups)
        walker.set_focus((b, None))
        walker.remove_group(b)
        self.assertEqual((c, None), walker.get_focus()[1])
        walker.remove_group(c)
        self.assertEqual((a, None), walker.get_focus()[1])
        walker.remove_group(z)
        walker.remove_group(a)
        self.assertEqual((None, None), walker.get_focus())
        self.assertEqual(0, len(walker))
        self.assertEqual([], list(walker.positions()))

    def test_detached_group_keeps_working(self) -> None:
        """A removed group keeps its rows and bound and takes later rows without signals."""
        walker = urwid.GroupedListWalker(group_maxlen=2)
        group = walker.add_group("G", rows=rows("a"))
        walker.remove_group(group)
        recorder = Recorder(walker)
        group.extend(rows("b", "c"))
        group.expanded = True
        group.clear()
        group.append(urwid.Text("d"))
        self.assertEqual([], recorder.calls)
        self.assertEqual((1, 3, 1), (len(group), group.first, group.dropped))
        self.assertEqual(0, len(walker))


class BoundsTest(unittest.TestCase):
    """Total and per-group bounds."""

    def test_collapsed_groups_lose_rows_first(self) -> None:
        """The total bound drops from the earliest collapsed group with rows, then from the earliest expanded one."""
        walker = urwid.GroupedListWalker(maxlen=4)
        a = walker.add_group("A", rows=rows("a0", "a1"), expanded=True)
        b = walker.add_group("B", rows=rows("b0"))
        c = walker.add_group("C", rows=rows("c0"))
        recorder = Recorder(walker)
        a.append(urwid.Text("a2"))
        self.assertEqual([("dropped", b, 1, 0)], recorder.calls[1:])
        a.append(urwid.Text("a3"))
        self.assertEqual((4, 0, 0), (len(a), len(b), len(c)))
        self.assertEqual((0, 1, 1), (a.dropped, b.dropped, c.dropped))
        a.append(urwid.Text("a4"))
        self.assertEqual(([1, 2, 3, 4], 1), (list(range(a.first, a.first + len(a))), a.dropped))

    def test_destination_order(self) -> None:
        """Each case starts with the destination group empty."""
        # An earlier expanded destination loses the row before a later expanded group does.
        walker = urwid.GroupedListWalker(maxlen=1)
        early = walker.add_group("E", expanded=True)
        late = walker.add_group("L", rows=rows("l0"), expanded=True)
        early.append(urwid.Text("e0"))
        self.assertEqual((0, 1, 1), (len(early), len(late), early.dropped))
        # A later collapsed destination loses the row before an earlier expanded group does.
        walker = urwid.GroupedListWalker(maxlen=1)
        early = walker.add_group("E", rows=rows("e0"), expanded=True)
        late = walker.add_group("L")
        late.append(urwid.Text("l0"))
        self.assertEqual((1, 0, 1), (len(early), len(late), late.dropped))
        # A destination that gains a row and loses it again on every row of a batch ends empty.
        walker = urwid.GroupedListWalker(maxlen=2)
        walker.add_group("E", rows=rows("e0", "e1"), expanded=True)
        late = walker.add_group("L")
        recorder = Recorder(walker)
        late.extend(rows("l0", "l1", "l2"))
        self.assertEqual((0, 3), (len(late), late.dropped))
        self.assertEqual([("dropped", late, 3, 0)], recorder.calls)

    def test_batches_larger_than_the_bound(self) -> None:
        """``extend`` and ``add_group(rows=)`` larger than the bound keep the newest rows; two groups emptied."""
        walker = urwid.GroupedListWalker(maxlen=3)
        a = walker.add_group("A", rows=rows("a0"))
        b = walker.add_group("B", rows=rows("b0"))
        recorder = Recorder(walker)
        c = walker.add_group("C", rows=rows("c0", "c1", "c2", "c3", "c4"), expanded=True)
        self.assertEqual((0, 0, 3), (len(a), len(b), len(c)))
        self.assertEqual(["modified", "dropped", "dropped", "dropped"], recorder.names())
        self.assertEqual(["c2", "c3", "c4"], [row.text for row in c])  # type: ignore[attr-defined]
        c.extend(rows(*(f"x{i}" for i in range(10))))
        self.assertEqual(["x7", "x8", "x9"], [row.text for row in c])  # type: ignore[attr-defined]

    def test_zero_bound(self) -> None:
        """A bound of 0 keeps no row."""
        walker = urwid.GroupedListWalker(group_maxlen=0, follow_end=True)
        group = walker.add_group("G", expanded=True)
        group.append(urwid.Text("a"))
        self.assertEqual((0, 1), (len(group), group.dropped))
        self.assertEqual((group, None), walker.get_focus()[1])


class FocusTest(unittest.TestCase):
    """Focus and viewport guarantees."""

    def test_focus_stays_on_its_row(self) -> None:
        """Rows added, a group toggled, or a row dropped elsewhere leave the focus position and widget the same."""
        walker = urwid.GroupedListWalker(maxlen=6)
        a = walker.add_group("A", rows=rows("a0", "a1"))
        b = walker.add_group("B", rows=rows("b0", "b1"), expanded=True)
        lb = urwid.ListBox(walker)
        walker.set_focus((b, 1))
        widget = walker.get_focus()[0]
        size = (6, 4)
        self.assertEqual(["+ A", "- B", "b0", "b1"], render_text(lb, size, focus=True, strip=True))
        a.expanded = True
        a.extend(rows("a2", "a3"))
        self.assertEqual((widget, (b, 1)), walker.get_focus())
        # The list box keeps the focus row where it was on the screen and shows the rows above it from A.
        self.assertEqual(["a3", "- B", "b0", "b1"], render_text(lb, size, focus=True, strip=True))

    def test_dropped_focus_row(self) -> None:
        """The focused row dropped: the focus goes to the first row kept, or the header when none is left."""
        walker = urwid.GroupedListWalker(group_maxlen=2)
        group = walker.add_group("G", rows=rows("a", "b"), expanded=True)
        lb = urwid.ListBox(walker)
        walker.set_focus((group, 0))
        group.append(urwid.Text("c"))
        self.assertEqual((group, 1), walker.get_focus()[1])
        self.assertEqual(["- G", "b", "c"], render_text(lb, (4, 3), focus=True, strip=True))
        group.clear()
        self.assertEqual((group, None), walker.get_focus()[1])

    def test_collapse_moves_focus_to_header(self) -> None:
        """Collapsing the group that holds the focus moves it to the header; toggling keeps it there."""
        walker = urwid.GroupedListWalker()
        group = walker.add_group("G", rows=rows("a"), expanded=True)
        lb = urwid.ListBox(walker)
        walker.set_focus((group, 0))
        group.expanded = False
        self.assertEqual((group, None), walker.get_focus()[1])
        press(lb, (4, 3), "enter")
        self.assertTrue(group.expanded)
        self.assertEqual((group, None), walker.get_focus()[1])
        self.assertTrue(click(lb, (4, 3), 0, 0))
        self.assertFalse(group.expanded)

    def test_follow_end(self) -> None:
        """The case table of ``follow_end``."""
        size = (4, 3)
        # Focus on the last row of an expanded group: follows the new row.
        walker = urwid.GroupedListWalker(follow_end=True)
        group = walker.add_group("G", rows=rows("a"), expanded=True)
        lb = urwid.ListBox(walker)
        walker.set_focus((group, 0))
        group.extend(rows("b", "c", "d"))
        self.assertEqual((group, 3), walker.get_focus()[1])
        self.assertEqual(["b", "c", "d"], render_text(lb, size, focus=True, strip=True))
        # Focus not on the last row: stays.
        walker.set_focus((group, 1))
        group.append(urwid.Text("e"))
        self.assertEqual((group, 1), walker.get_focus()[1])
        # Focus on the header of an empty expanded group: follows; of an empty collapsed group: stays.
        empty = walker.add_group("E", expanded=True)
        walker.set_focus((empty, None))
        empty.append(urwid.Text("x"))
        self.assertEqual((empty, 0), walker.get_focus()[1])
        hidden = walker.add_group("H")
        walker.set_focus((hidden, None))
        hidden.append(urwid.Text("y"))
        self.assertEqual((hidden, None), walker.get_focus()[1])
        # Without follow_end the focus stays.
        walker.follow_end = False
        walker.set_focus((group, 4))
        group.append(urwid.Text("f"))
        self.assertEqual((group, 4), walker.get_focus()[1])

    def test_new_group_at_end_takes_focus(self) -> None:
        """With ``follow_end``, a group added at the end takes the focus from the last visible item."""
        walker = urwid.GroupedListWalker(follow_end=True)
        first = walker.add_group("A", expanded=True)
        self.assertEqual((first, None), walker.get_focus()[1])
        second = walker.add_group("B", rows=rows("b0", "b1"), expanded=True)
        self.assertEqual((second, 1), walker.get_focus()[1])
        third = walker.add_group("C", rows=rows("c0"))
        self.assertEqual((third, None), walker.get_focus()[1])
        walker.set_focus((first, None))
        walker.add_group("D")
        self.assertEqual((first, None), walker.get_focus()[1])


class MutationContractTest(unittest.TestCase):
    """Signal order and the state a handler sees."""

    def test_order_and_state(self) -> None:
        """``"modified"`` once, before ``"dropped"``; each handler sees the final state."""
        walker = urwid.GroupedListWalker(group_maxlen=2)
        group = walker.add_group("G", rows=rows("a", "b"), expanded=True)
        walker.set_focus((group, 0))
        recorder = Recorder(walker)
        group.extend(rows("c", "d"))
        self.assertEqual(
            [("modified", (group, 2), 3), ("dropped", group, 2, 2)],
            recorder.calls,
        )

    def test_each_call_kind(self) -> None:
        """Every kind of call sends one ``"modified"`` when something visible changed, and none otherwise."""
        walker = urwid.GroupedListWalker()
        recorder = Recorder(walker)
        group = walker.add_group("G")
        self.assertEqual(["modified"], recorder.names())
        group.append(urwid.Text("hidden"))
        self.assertEqual([], recorder.names())
        group.clear()
        self.assertEqual([], recorder.names())
        group.expanded = True
        self.assertEqual(["modified"], recorder.names())
        group.extend(rows("a", "b"))
        self.assertEqual(["modified"], recorder.names())
        group.clear()
        self.assertEqual(["modified"], recorder.names())
        walker.remove_group(group)
        self.assertEqual(["modified"], recorder.names())

    def test_dropped_handler_renders_new_rows(self) -> None:
        """A ``"dropped"`` handler that renders the list box after a visible drop gets the new rows."""
        walker = urwid.GroupedListWalker(group_maxlen=2)
        group = walker.add_group("G", rows=rows("a", "b"), expanded=True)
        lb = urwid.ListBox(walker)
        size = (4, 3)
        old = lb.render(size, focus=True)  # keep the canvas alive, as a screen showing it does
        seen: list[list[str]] = []
        urwid.connect_signal(walker, "dropped", lambda _g, _n: seen.append(render_text(lb, size, strip=True)))
        group.append(urwid.Text("c"))
        self.assertEqual([["- G", "b", "c"]], seen)
        self.assertIsNotNone(old)

    def test_hidden_drop_sets_cut_marker(self) -> None:
        """An append to a collapsed group at its bound sends ``"dropped"`` alone; the header marker is redrawn."""
        walker = urwid.GroupedListWalker(group_maxlen=1)
        group = walker.add_group("G", rows=rows("a"))
        lb = urwid.ListBox(walker)
        size = (12, 1)
        old = lb.render(size, focus=True)
        recorder = Recorder(walker)
        urwid.connect_signal(
            walker,
            "dropped",
            lambda g, _n: g.header.title.set_text(f"G ({g.dropped} cut)"),
        )
        group.append(urwid.Text("b"))
        self.assertEqual(["dropped"], recorder.names())
        self.assertEqual(["+ G (1 cut)"], render_text(lb, size, focus=True, strip=True))
        self.assertIsNotNone(old)


class ViewportCostTest(unittest.TestCase):
    """A box ``ListBox`` asks for a number of rows proportional to the view."""

    def test_rows_rendered_and_looked_up(self) -> None:
        """5000 rows in a 24-row view: row renders and walker lookups stay within a constant times 24."""
        counts = {"render": 0, "lookup": 0}

        class CountingText(urwid.Text):
            def render(self, size: tuple[int] | tuple[()], focus: bool = False) -> urwid.TextCanvas:
                counts["render"] += 1
                return super().render(size, focus)

        class CountingWalker(urwid.GroupedListWalker):
            def __getitem__(self, position: tuple[urwid.RowGroup, int | None]) -> urwid.Widget:
                counts["lookup"] += 1
                return super().__getitem__(position)

            def get_next(self, position: typing.Any) -> typing.Any:
                counts["lookup"] += 1
                return super().get_next(position)

            def get_prev(self, position: typing.Any) -> typing.Any:
                counts["lookup"] += 1
                return super().get_prev(position)

        walker = CountingWalker()
        group = walker.add_group("G", expanded=True)
        group.extend(CountingText(f"row {i}") for i in range(5000))
        lb = urwid.ListBox(walker)
        size = (20, 24)
        for focus in ((group, 0), (group, 2500), (group, 4999)):
            with self.subTest(focus=focus):
                walker.set_focus(focus)
                urwid.CanvasCache.clear()
                counts.update(render=0, lookup=0)
                lb.render(size, focus=True)
                self.assertLessEqual(counts["render"], 4 * 24)
                self.assertLessEqual(counts["lookup"], 4 * 24)


class PinnedRowTest(unittest.TestCase):
    """The pinned row: first under its header while expanded, outside the rows and the bounds."""

    def test_positions_and_walk(self) -> None:
        """The pinned row follows its header in ``positions()`` and in the walk, in both directions."""
        pinned = urwid.RowGroup.PINNED
        walker = urwid.GroupedListWalker()
        a = walker.add_group("A", rows=rows("a0"), pinned=urwid.Text("a pinned"), expanded=True)
        b = walker.add_group("B", pinned=urwid.Text("b pinned"), expanded=True)
        c = walker.add_group("C", rows=rows("c0"), pinned=urwid.Text("c pinned"))
        expected = [(a, None), (a, pinned), (a, 0), (b, None), (b, pinned), (c, None)]
        self.assertEqual(expected, list(walker.positions()))
        self.assertEqual(expected[::-1], list(walker.positions(reverse=True)))
        forward = [expected[0]]
        while True:
            try:
                forward.append(walker.next_position(forward[-1]))
            except IndexError:
                break
        self.assertEqual(expected, forward)
        backward = [expected[-1]]
        while True:
            try:
                backward.append(walker.prev_position(backward[-1]))
            except IndexError:
                break
        self.assertEqual(expected[::-1], backward)
        self.assertEqual(len(expected), len(walker))
        self.assertEqual("b pinned", walker[b, pinned].text)  # type: ignore[attr-defined]
        self.assertRaises(IndexError, walker.__getitem__, (c, pinned))
        lb = urwid.ListBox(walker)
        self.assertEqual(
            ["- A", "a pinned", "a0", "- B", "b pinned", "+ C"],
            render_text(lb, (10, 6), strip=True),
        )

    def test_bounds_leave_it(self) -> None:
        """The bounds, ``len``, iteration and ``clear`` count and drop rows only, never the pinned row."""
        walker = urwid.GroupedListWalker(maxlen=2, group_maxlen=1)
        group = walker.add_group("G", pinned=urwid.Text("summary"), expanded=True)
        other = walker.add_group("O", rows=rows("o0"))
        group.extend(rows("a", "b"))
        self.assertEqual((1, 1), (len(group), group.dropped))
        self.assertEqual(["b"], [row.text for row in group])  # type: ignore[attr-defined]
        self.assertEqual("summary", group.pinned.text)  # type: ignore[union-attr]
        self.assertEqual((1, 0), (len(other), other.dropped))
        walker.set_focus((group, urwid.RowGroup.PINNED))
        group.clear()
        self.assertEqual((group, urwid.RowGroup.PINNED), walker.get_focus()[1])
        self.assertEqual([(group, None), (group, urwid.RowGroup.PINNED), (other, None)], list(walker.positions()))

    def test_set_and_remove(self) -> None:
        """Setting and removing it changes what is shown, and a focus on a removed one moves to the header."""
        walker = urwid.GroupedListWalker()
        group = walker.add_group("G", rows=rows("a"), expanded=True)
        recorder = Recorder(walker)
        group.pinned = urwid.Text("summary")
        self.assertEqual(3, len(walker))
        walker.set_focus((group, urwid.RowGroup.PINNED))
        recorder.calls.clear()
        group.pinned = None
        self.assertEqual([("modified", (group, None), 2)], recorder.calls)
        group.expanded = False
        recorder.calls.clear()
        group.pinned = urwid.Text("hidden")
        self.assertEqual([], recorder.calls)
        group.expanded = True
        self.assertEqual(3, len(walker))
        group.expanded = False
        self.assertEqual(1, len(walker))
        detached = urwid.GroupedListWalker().add_group("D")
        detached.pinned = urwid.Text("alone")
        self.assertEqual("alone", detached.pinned.text)

    def test_refused(self) -> None:
        """A pinned row that is no widget, or has no flow sizing, is refused and nothing changes."""
        walker = urwid.GroupedListWalker()
        group = walker.add_group("G", expanded=True)
        for bad, error in (("text", TypeError), (urwid.SolidFill(), ValueError)):
            with self.subTest(bad=bad):
                with self.assertRaises(error):
                    group.pinned = bad  # type: ignore[assignment]
                with self.assertRaises(error):
                    walker.add_group("H", pinned=bad)  # type: ignore[arg-type]
        self.assertIsNone(group.pinned)
        self.assertEqual([group], list(walker.groups))
        self.assertEqual(1, len(walker))

    def test_follow_end_from_the_pinned_row(self) -> None:
        """With ``follow_end``, a focus on the pinned row of a group without rows follows the first row added."""
        walker = urwid.GroupedListWalker(follow_end=True)
        group = walker.add_group("G", pinned=urwid.Text("summary"), expanded=True)
        walker.set_focus((group, urwid.RowGroup.PINNED))
        group.append(urwid.Text("a"))
        self.assertEqual((group, 0), walker.get_focus()[1])
        # a group added at the end takes the focus from the last visible item, here the pinned row of the last group
        last = walker.add_group("L", pinned=urwid.Text("last"), expanded=True)
        walker.set_focus((last, urwid.RowGroup.PINNED))
        added = walker.add_group("N")
        self.assertEqual((added, None), walker.get_focus()[1])
        # a group with a pinned row and no rows takes the focus on its pinned row, and passes it on to the next one
        pinned_only = walker.add_group("P", pinned=urwid.Text("p"), expanded=True)
        self.assertEqual((pinned_only, urwid.RowGroup.PINNED), walker.get_focus()[1])
        after = walker.add_group("A")
        self.assertEqual((after, None), walker.get_focus()[1])

    def test_follow_end_keeps_the_pinned_row_when_no_row_stays(self) -> None:
        """A bound that drops every row added leaves a focus on the pinned row."""
        for bounds in ({"group_maxlen": 0}, {"maxlen": 0}):
            with self.subTest(bounds=bounds):
                walker = urwid.GroupedListWalker(follow_end=True, **bounds)
                group = walker.add_group("G", pinned=urwid.Text("summary"), expanded=True)
                walker.set_focus((group, urwid.RowGroup.PINNED))
                recorder = Recorder(walker)
                group.append(urwid.Text("x"))
                self.assertEqual((group, urwid.RowGroup.PINNED), walker.get_focus()[1])
                self.assertIn(("dropped", group, 1, 0), recorder.calls)

    def test_collapse_and_replace(self) -> None:
        """A collapse moves a focus on the pinned row to the header; a replacement keeps the focus and the count."""
        walker = urwid.GroupedListWalker()
        group = walker.add_group("G", rows=rows("a"), pinned=urwid.Text("one"), expanded=True)
        walker.set_focus((group, urwid.RowGroup.PINNED))
        recorder = Recorder(walker)
        group.pinned = urwid.Text("two")
        self.assertEqual([("modified", (group, urwid.RowGroup.PINNED), 3)], recorder.calls)
        self.assertEqual("two", walker.get_focus()[0].text)  # type: ignore[union-attr]
        group.expanded = False
        self.assertEqual(((group, None), 1), (walker.get_focus()[1], len(walker)))
        hidden = walker.add_group("H", pinned=urwid.Text("p"))
        self.assertEqual(2, len(walker))
        hidden.expanded = True
        self.assertEqual(3, len(walker))
        walker.remove_group(hidden)
        self.assertEqual(1, len(walker))


@unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting")
class LeakTest(unittest.TestCase):
    """Groups and headers do not keep the walker alive."""

    def test_walker_freed_while_groups_live(self) -> None:
        """A walker dropped while a group and its header are kept is freed."""
        walker = urwid.GroupedListWalker()
        group = walker.add_group("G", rows=rows("a"))
        ref = weakref.ref(walker)
        del walker
        self.assertEqual(0, collect_and_count_alive([ref]))
        group.expanded = True
        group.append(urwid.Text("b"))
        self.assertEqual(2, len(group))
