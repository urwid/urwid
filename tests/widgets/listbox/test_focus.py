from __future__ import annotations

import unittest

import urwid
import urwid.testing
from tests.util import FocusHeightWidget, SelectableText
from tests.widgets.listbox.util import (
    CappedWrappingWalker,
    V1ProtocolWalker,
    make_positions,
)


class CountingWalker(V1ProtocolWalker):
    """V1 walker that records the positions it was asked to step from."""

    def __init__(self, widgets):
        """Wrap *widgets* with an empty record of steps."""
        super().__init__(widgets)
        self.steps: list[int] = []

    def get_next(self, position):
        """Record *position* and return the widget after it."""
        self.steps.append(position)
        return super().get_next(position)

    def get_prev(self, position):
        """Record *position* and return the widget before it."""
        self.steps.append(position)
        return super().get_prev(position)


class PositionOnlyListBox(urwid.ListBox):
    """ListBox whose ``set_focus`` takes only a position, as some applications override it."""

    def set_focus(self, position):
        """Set the focus without accepting ``coming_from``."""
        super().set_focus(position)


class ListBoxGetCursorCoordsTest(unittest.TestCase):
    def test_empty(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertIsNone(lbox.get_cursor_coords((4, 5)))

    def test_no_cursor(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        self.assertIsNone(lbox.get_cursor_coords((4, 5)))

    def test_with_cursor(self):
        e = urwid.Edit("", "ab")
        lbox = urwid.ListBox(urwid.SimpleListWalker([e]))
        self.assertEqual((2, 0), lbox.get_cursor_coords((4, 5)))

    def test_cursor_kept_in_view_by_offset_adjustment(self):
        # calculate_visible() actively re-adjusts the offset/inset so a visible
        # cursor always lands within the rendered rows; get_cursor_coords()'s own
        # out-of-range guard (`y < 0 or y >= maxrow`) is therefore not reachable
        # through this path and is left uncovered as a defensive check.
        e = urwid.Edit("", "ab")
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("\n\n\n\n\n"), e]))
        lbox.set_focus(1)
        lbox.shift_focus((4, 20), 10)
        x, y = lbox.get_cursor_coords((4, 5))
        self.assertTrue(0 <= y < 5)


class ListBoxSetFocusErrorsTest(unittest.TestCase):
    def test_invalid_coming_from(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.set_focus(0, "sideways")

    def test_no_set_focus_method(self):
        class NoSetFocusWalker(urwid.ListWalker):
            def get_focus(self):
                return urwid.Text("a"), 0

        lbox = urwid.ListBox(NoSetFocusWalker())
        with self.assertRaises(TypeError):
            lbox.set_focus(0)

    def test_empty_listbox(self):
        class EmptyWalker(urwid.ListWalker):
            def get_focus(self):
                return None, None

            def set_focus(self, position):
                pass

        lbox = urwid.ListBox(EmptyWalker())
        with self.assertRaises(IndexError):
            lbox.set_focus(0)

    def test_rejected_position_keeps_pending_move(self) -> None:
        """A position the body rejects leaves a move set before it to be finished as without the rejected call."""

        def listbox() -> urwid.ListBox:
            lbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text(f"n{index}") for index in range(30)]))
            urwid.testing.render_text(lbox, (5, 5))
            lbox.set_focus(3)
            return lbox

        expected = urwid.testing.render_text(listbox(), (5, 5))
        lbox = listbox()
        with self.assertRaises(IndexError):
            lbox.set_focus(99)
        self.assertEqual(expected, urwid.testing.render_text(lbox, (5, 5)))
        self.assertEqual(3, lbox.focus_position)

    def test_body_that_moves_then_raises_keeps_the_move(self) -> None:
        """A body that moves its focus and then raises leaves the move to be finished as a plain set_focus does."""

        def fail(*_positions: object) -> None:
            raise RuntimeError("callback")

        walkers = (
            ("list", urwid.SimpleFocusListWalker, lambda walker: walker),
            ("deque", urwid.SimpleFocusDequeWalker, lambda walker: walker),
            ("records", lambda widgets: urwid.RecordListWalker(widgets, lambda widget: widget), lambda w: w.records),
        )
        for name, make, focus_list in walkers:
            with self.subTest(walker=name):
                plain = urwid.ListBox(make([urwid.Text(f"n{index}") for index in range(30)]))
                lbox = urwid.ListBox(make([urwid.Text(f"n{index}") for index in range(30)]))
                # kept, so the canvas cache holds the first render whenever the garbage collector runs
                _canvases = (plain.render((5, 5)), lbox.render((5, 5)))
                plain.set_focus(20)
                focus_list(lbox.body).set_focus_moved_callback(fail)
                with self.assertRaises(RuntimeError):
                    lbox.set_focus(20)
                self.assertEqual(urwid.testing.render_text(plain, (5, 5)), urwid.testing.render_text(lbox, (5, 5)))

                # a focus changed callback raises before the move, which leaves nothing to redraw
                signals: list[None] = []
                urwid.connect_signal(lbox.body, "modified", signals.append, user_args=[None])
                focus_list(lbox.body).set_focus_changed_callback(fail)
                with self.assertRaises(RuntimeError):
                    lbox.body.set_focus(5)
                self.assertEqual(([], 20), (signals, lbox.focus_position))

    def test_failing_check_keeps_the_body_error(self) -> None:
        """A body whose get_focus fails after its set_focus raised still reports the error set_focus raised."""

        class BrokenWalker(V1ProtocolWalker):
            """A walker whose set_focus breaks it and raises, so its get_focus raises from then on."""

            broken = False

            def set_focus(self, position: int) -> None:
                """Break the walker and raise."""
                self.broken = True
                raise IndexError(position)

            def get_focus(self) -> tuple[urwid.Widget, int] | tuple[None, None]:
                """Raise once broken."""
                if self.broken:
                    raise RuntimeError("broken")
                return super().get_focus()

        lbox = urwid.ListBox(BrokenWalker([urwid.Text("a"), urwid.Text("b")]))
        with self.assertRaises(IndexError):
            lbox.set_focus(1)

    def test_focus_position_empty(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        with self.assertRaises(IndexError):
            _ = lbox.focus_position

    def test_focus_and_focus_position(self):
        lb = urwid.ListBox(urwid.SimpleFocusListWalker([]))
        self.assertEqual(lb.focus, None)
        self.assertRaises(IndexError, lambda: getattr(lb, "focus_position"))
        self.assertRaises(IndexError, lambda: setattr(lb, "focus_position", None))
        self.assertRaises(IndexError, lambda: setattr(lb, "focus_position", 0))

        t1 = urwid.Text("one")
        t2 = urwid.Text("two")
        lb = urwid.ListBox(urwid.SimpleListWalker([t1, t2]))
        self.assertEqual(lb.focus, t1)
        self.assertEqual(lb.focus_position, 0)
        lb.focus_position = 1
        self.assertEqual(lb.focus, t2)
        self.assertEqual(lb.focus_position, 1)
        lb.focus_position = 0
        self.assertRaises(IndexError, lambda: setattr(lb, "focus_position", -1))
        self.assertRaises(IndexError, lambda: setattr(lb, "focus_position", 2))


class ListBoxSetFocusValignTest(unittest.TestCase):
    def test_set_focus_valign_middle(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(str(i)) for i in range(5)]))
        lbox.set_focus_valign("middle")
        lbox.render((4, 5), focus=True)
        self.assertIsInstance(lbox.offset_rows, int)

    def test_set_focus_valign_empty(self):
        walker = urwid.SimpleListWalker([urwid.Text("a")])
        lbox = urwid.ListBox(walker)
        lbox.render((4, 5), focus=True)  # resolve the initial "first selectable" pending
        walker.clear()
        lbox.set_focus_valign("middle")
        lbox.render((4, 5), focus=True)  # must not raise; body is now empty

    def test_focus_taller_than_view(self) -> None:
        """A focus row taller than the view shows its last rows at the bottom and its first rows otherwise."""
        tall = "\n".join(f"l{i}" for i in range(10))
        size = (4, 3)
        cases = (
            ("valign top", lambda lbox: lbox.set_focus_valign("top"), ["l0", "l1", "l2"]),
            ("valign middle", lambda lbox: lbox.set_focus_valign("middle"), ["l0", "l1", "l2"]),
            ("valign relative", lambda lbox: lbox.set_focus_valign(("relative", 75)), ["l0", "l1", "l2"]),
            ("valign bottom", lambda lbox: lbox.set_focus_valign("bottom"), ["l7", "l8", "l9"]),
            ("scroll_to_bottom", lambda lbox: lbox.scroll_to_bottom(), ["l7", "l8", "l9"]),
            ("end", lambda lbox: lbox.keypress(size, "end"), ["l7", "l8", "l9"]),
        )
        for label, align, rows in cases:
            with self.subTest(label):
                lbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text("a"), urwid.Text(tall)]))
                lbox.render(size, focus=True)
                lbox.focus_position = 1
                align(lbox)
                self.assertEqual(rows, [line.decode().rstrip() for line in lbox.render(size, focus=True).text])

    def test_focus_taller_than_view_measured_in_focus(self) -> None:
        """At the bottom, a focus row is measured in focus, also when the view is queried out of focus."""
        size = (5, 5)
        lboxes = {}
        for label, widget in (
            ("taller out of focus", FocusHeightWidget(unfocused_rows=10, focused_rows=3)),
            ("taller in focus", FocusHeightWidget(unfocused_rows=6, focused_rows=8, cursor_row=7)),
        ):
            lbox = lboxes[label] = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text("x"), widget]))
            lbox.focus_position = 1
            lbox.set_focus_valign("bottom")
        # Measured out of focus, the 3-row widget looked 10 rows tall and got an offset its 3 rows reject.
        self.assertEqual(["top", "bottom"], lboxes["taller out of focus"].ends_visible(size))
        lboxes["taller in focus"].ends_visible(size)
        self.assertEqual((0, 3), lboxes["taller in focus"].get_focus_offset_inset(size))

    def test_focus_taller_than_view_keeps_cursor_in_view(self) -> None:
        """At the bottom, a focus row shows the rows from its cursor down, and moving the cursor keeps the view."""
        size = (4, 3)
        placements = (
            ("valign bottom", lambda lbox: lbox.set_focus_valign("bottom")),
            (
                "valign bottom completed out of focus",
                lambda lbox: (lbox.set_focus_valign("bottom"), lbox.ends_visible(size)),
            ),
            ("selectable end", lambda lbox: lbox.scroll_to_selectable(size, "bottom")),
        )
        cursors = (
            ("cursor on the first row", 0, ["l0", "l1", "l2"], 0),
            ("cursor in the middle", 15, ["l5", "l6", "l7"], 5),
            ("cursor on the last row", 27, ["l7", "l8", "l9"], 7),
        )
        for placement, place in placements:
            for label, edit_pos, rows, inset in cursors:
                with self.subTest(placement, cursor=label):
                    edit = urwid.Edit("", "\n".join(f"l{i}" for i in range(10)), multiline=True)
                    lbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text("h"), edit]))
                    lbox.render(size, focus=True)
                    lbox.focus_position = 1
                    edit.set_edit_pos(edit_pos)
                    place(lbox)
                    canvas = lbox.render(size, focus=True)
                    self.assertEqual(rows, [line.decode().rstrip() for line in canvas.text])
                    self.assertEqual((0, inset), lbox.get_focus_offset_inset(size))
                    lbox.keypress(size, "down")
                    self.assertEqual(rows, [line.decode().rstrip() for line in lbox.render(size, focus=True).text])


class ListBoxFirstSelectableTest(unittest.TestCase):
    def test_focus_already_selectable(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([SelectableText("a"), urwid.Text("b")]))
        lbox.render((4, 5), focus=True)
        self.assertEqual(0, lbox.focus_position)

    def test_picks_later_selectable_widget(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a"), SelectableText("b"), urwid.Text("c")]))
        lbox.render((4, 5), focus=True)
        self.assertEqual(1, lbox.focus_position)

    def test_no_set_focus_method(self):
        class NoSetFocusWalker(urwid.ListWalker):
            def __init__(self, widgets):
                self._widgets = widgets

            def get_focus(self):
                return self._widgets[0], 0

            def get_next(self, position):
                pos = position + 1
                if pos >= len(self._widgets):
                    return None, None
                return self._widgets[pos], pos

            def get_prev(self, position):
                return None, None

        lbox = urwid.ListBox(NoSetFocusWalker([urwid.Text("a"), urwid.Text("b")]))
        with self.assertRaises(TypeError):
            lbox.render((4, 5), focus=True)


class ListBoxSetFocusCompleteTest(unittest.TestCase):
    def test_explicit_nested_focus_survives_render(self) -> None:
        for use_focus_path in (False, True):
            for target_position, child_position in ((2, 2), (0, 0)):
                with self.subTest(focus_path=use_focus_path, target=target_position):
                    first = urwid.Pile([urwid.Edit(edit_text="first") for _ in range(3)])
                    last = urwid.Pile([urwid.Edit(edit_text="last") for _ in range(3)])
                    lbox = urwid.ListBox(urwid.SimpleListWalker([first, urwid.Divider(), last]))
                    size = (20, 10)
                    lbox.render(size, focus=True)
                    if target_position == 0:
                        lbox.focus_position = 2
                        lbox.render(size, focus=True)

                    if use_focus_path:
                        lbox.set_focus_path([target_position, child_position])
                    else:
                        lbox.focus_position = target_position
                        lbox.focus.focus_position = child_position
                    lbox.focus.focus.edit_pos = 1

                    lbox.render(size, focus=True)

                    self.assertEqual([target_position, child_position], lbox.get_focus_path())
                    self.assertEqual(1, lbox.focus.focus.edit_pos)

    def test_nested_focus_with_clipping_wrappers_and_cursorless_children(self) -> None:
        for size in ((20, 5), (20, 10)):
            for with_cursor in (False, True):
                for target_position in (0, 2):
                    with self.subTest(size=size, cursor=with_cursor, target=target_position):

                        def make_pile():
                            children = [
                                urwid.Edit(edit_text="abc") if with_cursor else SelectableText("abc") for _ in range(3)
                            ]
                            return urwid.Pile(children)

                        first, last = make_pile(), make_pile()
                        lbox = urwid.ListBox(
                            urwid.SimpleListWalker(
                                [urwid.AttrMap(first, None), urwid.Divider(), urwid.Padding(last, width=18)]
                            )
                        )
                        lbox.render(size, focus=True)
                        if target_position == 0:
                            lbox.focus_position = 2
                            lbox.render(size, focus=True)
                        target = first if target_position == 0 else last
                        lbox.focus_position = target_position
                        target.focus_position = 1
                        for _ in range(2):
                            lbox.render(size, focus=True)
                            self.assertEqual(1, target.focus_position)

    def test_undirected_focus_preserves_plain_edit_cursor(self) -> None:
        first = urwid.Edit(edit_text="abcdef", edit_pos=5)
        target = urwid.Edit(edit_text="uvwxyz", edit_pos=2)
        lbox = urwid.ListBox(urwid.SimpleListWalker([first, target]))
        lbox.render((20, 5), focus=True)
        lbox.focus_position = 1
        lbox.render((20, 5), focus=True)
        self.assertEqual(2, target.edit_pos)

    def test_tall_target_keeps_its_cursor_visible(self) -> None:
        target = urwid.Edit(edit_text="\n".join(str(i) for i in range(8)), edit_pos=12)
        lbox = urwid.ListBox(urwid.SimpleListWalker([SelectableText("prefix\nprefix"), target]))
        size = (20, 5)
        lbox.render(size, focus=True)
        lbox.focus_position = 1
        canvas = lbox.render(size, focus=True)
        self.assertEqual(12, target.edit_pos)
        self.assertIsNotNone(canvas.cursor)
        self.assertGreaterEqual(canvas.cursor[1], 0)
        self.assertLess(canvas.cursor[1], size[1])

    def test_undirected_focus_still_snaps_cursorless_widgets_into_view(self) -> None:
        for at_bottom, expected in ((True, (3, 0)), (False, (0, 0))):
            with self.subTest(bottom=at_bottom):
                lbox = urwid.ListBox(urwid.SimpleListWalker([SelectableText(f"{i}\n{i}") for i in range(4)]))
                size = (20, 5)
                if not at_bottom:
                    lbox.set_focus(3, "above")
                lbox.render(size, focus=True)
                lbox.focus_position = 2 if at_bottom else 1
                canvas = lbox.render(size, focus=True)
                self.assertEqual(expected, lbox.get_focus_offset_inset(size))
                text = [line.strip() for line in canvas.text]
                self.assertEqual(2, text.count(b"2" if at_bottom else b"1"))

    def test_directed_focus_still_moves_to_nearest_edge(self) -> None:
        for position, direction, expected in ((2, "above", 0), (0, "below", 2)):
            with self.subTest(direction=direction):
                first = urwid.Pile([urwid.Edit(edit_text="first") for _ in range(3)])
                last = urwid.Pile([urwid.Edit(edit_text="last") for _ in range(3)])
                lbox = urwid.ListBox(urwid.SimpleListWalker([first, urwid.Divider(), last]))
                size = (20, 10)
                lbox.render(size, focus=True)
                if position == 0:
                    lbox.set_focus(2, "above")
                    lbox.render(size, focus=True)
                target = first if position == 0 else last
                target.focus_position = 1
                lbox.set_focus(position, direction)
                lbox.render(size, focus=True)
                self.assertEqual(expected, target.focus_position)

    def test_focus_completion_preserves_change_focus_override_signature(self) -> None:
        class CustomListBox(urwid.ListBox):
            def change_focus(
                self, size, position, offset_inset=0, coming_from=None, cursor_coords=None, snap_rows=None
            ):
                return super().change_focus(size, position, offset_inset, coming_from, cursor_coords, snap_rows)

        for direction in (None, "above", "below"):
            with self.subTest(direction=direction):
                lbox = CustomListBox(urwid.SimpleListWalker([urwid.Edit(edit_text=str(i)) for i in range(3)]))
                size = (20, 5)
                lbox.render(size, focus=True)
                lbox.set_focus(2, direction)
                lbox.render(size, focus=True)
                self.assertEqual(2, lbox.focus_position)

    def test_type_error_when_body_loses_set_focus(self):
        class FlakyWalker(urwid.ListWalker):
            def __init__(self, widgets):
                self._widgets = widgets
                self.focus = 0
                self.set_focus = self._do_set_focus

            def get_focus(self):
                return self._widgets[self.focus], self.focus

            def _do_set_focus(self, position):
                self.focus = position
                self._modified()

        walker = FlakyWalker([urwid.Text("a"), urwid.Text("b"), urwid.Text("c")])
        lbox = urwid.ListBox(walker)
        lbox.set_focus(1)
        del walker.set_focus
        with self.assertRaises(TypeError):
            lbox.render((4, 5), focus=True)

    def test_middle_none_after_restore(self):
        class ShrinkingWalker(urwid.ListWalker):
            def __init__(self, widgets):
                self._widgets = widgets
                self.focus = 0

            def get_focus(self):
                if 0 <= self.focus < len(self._widgets):
                    return self._widgets[self.focus], self.focus
                return None, None

            def set_focus(self, position):
                self.focus = position
                self._modified()

        walker = ShrinkingWalker([urwid.Text("a"), urwid.Text("b"), urwid.Text("c")])
        lbox = urwid.ListBox(walker)
        lbox.set_focus(2)
        walker._widgets = []
        lbox.render((4, 5), focus=True)  # must not raise

    def test_completion_reports_one_focus_move(self) -> None:
        """Completing a ``set_focus()`` on the next render does not move the body's focus back and forth."""
        cases = (
            ("visible below", 0, 3, None),
            ("visible above", 25, 23, None),
            ("not visible", 0, 20, None),
            ("coming from above", 0, 3, "above"),
            ("coming from below", 25, 23, "below"),
        )
        for label, start, target, coming_from in cases:
            with self.subTest(label):
                walker = urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(50)])
                lbox = urwid.ListBox(walker)
                lbox.focus_position = start
                lbox.render((10, 5), focus=True)
                moves: list[tuple[int | None, int | None]] = []
                walker.set_focus_moved_callback(lambda old, new: moves.append((old, new)))

                lbox.set_focus(target, coming_from)
                lbox.render((10, 5), focus=True)

                self.assertEqual([(start, target)], moves)
                self.assertEqual(target, lbox.focus_position)

    def test_body_emptied_before_render(self) -> None:
        """A focus change pending on a body emptied before the render leaves a blank canvas."""
        walker = urwid.SimpleListWalker([SelectableText("a"), SelectableText("b")])
        lbox = urwid.ListBox(walker)
        lbox.render((4, 5), focus=True)
        lbox.set_focus(1)
        walker.clear()
        canvas = lbox.render((4, 5), focus=True)
        self.assertEqual([b"    "] * 5, canvas.text)

    def test_body_truncated_before_render(self) -> None:
        """A focus change pending on a body truncated past the old focus places the new focus by ``coming_from``.

        The result is the one the same change gives on a body that was not truncated.
        """
        for walker_class in (urwid.SimpleListWalker, urwid.SimpleFocusListWalker):
            with self.subTest(walker=walker_class.__name__):
                walker = walker_class([SelectableText(str(i)) for i in range(20)])
                lbox = urwid.ListBox(walker)
                lbox.set_focus(15, coming_from="above")
                lbox.render((4, 5), focus=True)
                lbox.set_focus(5, coming_from="below")
                del walker[10:]
                canvas = lbox.render((4, 5), focus=True)
                self.assertEqual(5, lbox.focus_position)
                self.assertEqual([b"5   ", b"6   ", b"7   ", b"8   ", b"9   "], canvas.text)

    def test_body_rejecting_the_lost_old_focus(self) -> None:
        """A body raising ``KeyError`` for the removed old focus position places the new focus by ``coming_from``."""

        class KeyedWalker(urwid.ListWalker):
            def __init__(self, keys: str) -> None:
                self.keys = list(keys)
                self.focus = self.keys[0]

            def _index(self, key: str) -> int:
                if key not in self.keys:
                    raise KeyError(key)
                return self.keys.index(key)

            def get_focus(self) -> tuple[urwid.Widget, str]:
                return SelectableText(self.focus), self.focus

            def set_focus(self, key: str) -> None:
                self._index(key)
                self.focus = key
                self._modified()

            def get_next(self, key: str) -> tuple[urwid.Widget, str] | tuple[None, None]:
                index = self._index(key) + 1
                if index == len(self.keys):
                    return None, None
                return SelectableText(self.keys[index]), self.keys[index]

            def get_prev(self, key: str) -> tuple[urwid.Widget, str] | tuple[None, None]:
                index = self._index(key) - 1
                if index < 0:
                    return None, None
                return SelectableText(self.keys[index]), self.keys[index]

        walker = KeyedWalker("abcdefgh")
        lbox = urwid.ListBox(walker)
        lbox.render((4, 4), focus=True)
        lbox.set_focus("c", coming_from="above")
        walker.keys.remove("a")

        canvas = lbox.render((4, 4), focus=True)

        self.assertEqual("c", lbox.focus_position)
        self.assertEqual([b"b   ", b"c   ", b"d   ", b"e   "], canvas.text)

    def test_completion_does_not_signal_the_old_focus(self) -> None:
        """A "modified" signal handler never sees the old focus while a ``set_focus()`` is completed."""
        walker = urwid.SimpleListWalker([SelectableText(str(i)) for i in range(3)])
        lbox = urwid.ListBox(walker)
        lbox.render((4, 5), focus=True)
        lbox.set_focus(2)
        seen: list[int] = []
        urwid.connect_signal(walker, "modified", lambda: seen.append(walker.focus))

        lbox.render((4, 5), focus=True)

        self.assertNotIn(0, seen)
        self.assertEqual(2, lbox.focus_position)

    def test_coming_from_scroll_down_then_up(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.set_focus(10)
        lbox.render((4, 5), focus=True)
        lbox.set_focus(8, "above")
        lbox.render((4, 5), focus=True)
        self.assertEqual(8, lbox.focus_position)

    def test_coming_from_scroll_visible_below(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.render((4, 5), focus=True)
        lbox.set_focus(3, "below")
        lbox.render((4, 5), focus=True)
        self.assertEqual(3, lbox.focus_position)

    def test_far_jump_no_coming_from(self):
        items = [urwid.Text(str(i)) for i in range(50)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.render((4, 5), focus=True)
        lbox.set_focus(40)
        lbox.render((4, 5), focus=True)
        self.assertEqual(40, lbox.focus_position)

    def test_far_jump_coming_from_above(self):
        items = [urwid.Text(str(i)) for i in range(50)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.render((4, 5), focus=True)
        lbox.set_focus(40, "above")
        lbox.render((4, 5), focus=True)
        self.assertEqual(40, lbox.focus_position)

    def test_coming_from_moves_nested_focus(self):
        """Without coming_from a visible target keeps its nested focus; with it the cursor comes in from the edge."""
        for coming_from, expected_column in ((None, 1), ("above", 0)):
            with self.subTest(coming_from=coming_from):
                rows = [
                    urwid.Columns([urwid.SelectableIcon(f"a{i}", 0), urwid.SelectableIcon(f"b{i}", 0)])
                    for i in range(10)
                ]
                lbox = urwid.ListBox(urwid.SimpleFocusListWalker(rows))
                rows[3].focus_position = 1
                lbox.render((10, 5), focus=True)
                lbox.set_focus(3, coming_from)
                lbox.render((10, 5), focus=True)
                self.assertEqual(3, lbox.focus_position)
                self.assertEqual(expected_column, rows[3].focus_position)

    def test_far_jump_coming_from_below(self):
        items = [urwid.Text(str(i)) for i in range(50)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.render((4, 5), focus=True)
        lbox.set_focus(40, "below")
        lbox.render((4, 5), focus=True)
        self.assertEqual(40, lbox.focus_position)


class ListBoxShiftFocusErrorsTest(unittest.TestCase):
    def test_offset_too_large(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.shift_focus((4, 5), 5)

    def test_negative_offset_too_large(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.shift_focus((4, 5), -1)


class ListBoxUpdatePrefColTest(unittest.TestCase):
    def test_empty_listbox(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        lbox.update_pref_col_from_focus((4, 5))
        self.assertEqual("left", lbox.pref_col)

    def test_from_cursor_coords_only(self):
        class CoordsOnlyWidget(urwid.Text):
            def get_cursor_coords(self, size):
                return (2, 0)

        lbox = urwid.ListBox(urwid.SimpleListWalker([CoordsOnlyWidget("hi")]))
        lbox.update_pref_col_from_focus((4, 5))
        self.assertEqual(2, lbox.pref_col)


class ListBoxChangeFocusErrorsTest(unittest.TestCase):
    def test_no_set_focus(self):
        class NoSetFocus(urwid.ListWalker):
            def get_focus(self):
                return urwid.Text("a"), 0

        lbox = urwid.ListBox(NoSetFocus())
        with self.assertRaises(TypeError):
            lbox.change_focus((4, 5), 0)

    def test_invalid_offset_inset(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a"), urwid.Text("b")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.change_focus((4, 5), 1, offset_inset=-5)

    def test_cursor_row_unspecified_no_coming_from(self):
        e = urwid.Edit("", "hello")
        lbox = urwid.ListBox(urwid.SimpleListWalker([e]))
        with self.assertRaises(ValueError):
            lbox.change_focus((4, 5), 0, cursor_coords=(2,))

    def test_cursor_row_out_of_range(self):
        e = urwid.Edit("", "hello")
        lbox = urwid.ListBox(urwid.SimpleListWalker([e]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.change_focus((4, 5), 0, cursor_coords=(2, 99))

    def test_cursor_coords_no_coming_from(self):
        e = urwid.Edit("", "hello")
        lbox = urwid.ListBox(urwid.SimpleListWalker([e]))
        lbox.change_focus((4, 5), 0, cursor_coords=(2, 0))
        self.assertEqual((2, 0), e.get_cursor_coords((4,)))


class ListBoxGetFocusOffsetInsetErrorsTest(unittest.TestCase):
    def test_invalid_inset_fraction(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        lbox.offset_rows = 0
        lbox.inset_fraction = (5, 3)
        with self.assertRaises(urwid.ListBoxError):
            lbox.get_focus_offset_inset((4, 5))


class ListBoxMakeCursorVisibleTest(unittest.TestCase):
    def test_empty(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        lbox.make_cursor_visible((4, 5))  # must not raise

    def test_not_selectable(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        lbox.make_cursor_visible((4, 5))  # must not raise

    def test_no_get_cursor_coords(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([SelectableText("a")]))
        lbox.make_cursor_visible((4, 5))  # must not raise

    def test_cursor_none(self):
        class CursorNoneWidget(SelectableText):
            def get_cursor_coords(self, size):
                return None

        lbox = urwid.ListBox(urwid.SimpleListWalker([CursorNoneWidget("a")]))
        lbox.make_cursor_visible((4, 5))  # must not raise

    def test_already_visible(self):
        e = urwid.Edit("", "ab")
        lbox = urwid.ListBox(urwid.SimpleListWalker([e]))
        lbox.make_cursor_visible((4, 5))
        self.assertEqual(0, lbox.offset_rows)


class ListBoxSelectNavigationTest(unittest.TestCase):
    """``select_navigation`` moves the focus on unhandled ``'next selectable'``/``'prev selectable'``."""

    size = (5, 3)

    def _widgets(self) -> list[urwid.Widget]:
        return [SelectableText("a"), urwid.Text("-"), SelectableText("b"), urwid.Text("-"), SelectableText("c")]

    def _assert_traversal(self, listbox: urwid.ListBox, positions: list[object]) -> None:
        self.assertIsNone(listbox.keypress(self.size, "tab"))
        self.assertEqual(positions[2], listbox.focus_position)
        self.assertIsNone(listbox.keypress(self.size, "tab"))
        self.assertEqual(positions[4], listbox.focus_position)
        self.assertEqual("tab", listbox.keypress(self.size, "tab"))
        self.assertEqual(positions[0], listbox.focus_position)
        self.assertEqual("shift tab", listbox.keypress(self.size, "shift tab"))
        self.assertEqual(positions[4], listbox.focus_position)
        self.assertIsNone(listbox.keypress(self.size, "shift tab"))
        self.assertEqual(positions[2], listbox.focus_position)

    def test_off_by_default(self) -> None:
        """Without the flag the key is returned and the entry hook keeps the focus."""
        listbox = urwid.ListBox(self._widgets())
        self.assertEqual("tab", listbox.keypress(self.size, "tab"))
        self.assertEqual(0, listbox.focus_position)
        listbox.focus_position = 2
        listbox.enter_selectable()
        self.assertEqual(2, listbox.focus_position)

    def test_traversal(self) -> None:
        """Steps skip non-selectable widgets, also with positions that only support ``==`` and without positions()."""
        positions = list(range(5))
        self._assert_traversal(urwid.ListBox(self._widgets(), select_navigation=True), positions)
        self._assert_traversal(urwid.ListBox(V1ProtocolWalker(self._widgets()), select_navigation=True), positions)
        for kind in ("unhashable", "mixed"):
            with self.subTest(kind=kind):
                positions = make_positions(5, kind)
                walker = CappedWrappingWalker(self._widgets(), positions)
                # A wrapping walker stands for the finite one here: each step stops at the position it started from.
                listbox = PositionOnlyListBox(walker, select_navigation=True)
                self.assertIsNone(listbox.keypress(self.size, "tab"))
                self.assertEqual(positions[2], listbox.focus_position)
                self.assertIsNone(listbox.keypress(self.size, "shift tab"))
                self.assertEqual(positions[0], listbox.focus_position)

    def test_cyclic_walker_returns_key(self) -> None:
        """A walker that repeats a position ends the search instead of looping."""
        listbox = urwid.ListBox(CappedWrappingWalker([SelectableText("a"), urwid.Text("-")]), select_navigation=True)
        self.assertEqual("tab", listbox.keypress(self.size, "tab"))
        self.assertEqual(0, listbox.focus_position)

    def test_wrap_around_walker_ends_at_its_edges(self) -> None:
        """A walker created with ``wrap_around`` is traversed from its first to its last position."""
        for walker_cls in (
            urwid.SimpleListWalker,
            urwid.SimpleFocusListWalker,
            urwid.SimpleDequeWalker,
            urwid.SimpleFocusDequeWalker,
        ):
            with self.subTest(walker=walker_cls.__name__):
                listbox = urwid.ListBox(walker_cls(self._widgets(), wrap_around=True), select_navigation=True)
                self._assert_traversal(listbox, list(range(5)))
                listbox.focus_position = 2
                self.assertTrue(listbox.focus_first_selectable())
                self.assertEqual(0, listbox.focus_position)
                self.assertTrue(listbox.focus_last_selectable())
                self.assertEqual(4, listbox.focus_position)

    def test_lazy_walk(self) -> None:
        """A step reads the body only up to the next selectable widget."""
        walker = CountingWalker([SelectableText("a"), urwid.Text("-"), SelectableText("b"), *self._widgets()])
        listbox = urwid.ListBox(walker, select_navigation=True)
        listbox.render(self.size, focus=True)
        walker.steps.clear()
        self.assertIsNone(listbox.keypress(self.size, "tab"))
        self.assertEqual(2, listbox.focus_position)
        self.assertEqual([0, 1], walker.steps)

    def test_contents_changed_between_presses(self) -> None:
        """An appended selectable is reached, and a removal continues from the new focus."""
        walker = urwid.SimpleFocusListWalker(self._widgets())
        listbox = urwid.ListBox(walker, select_navigation=True)
        listbox.focus_position = 4
        walker.append(SelectableText("d"))
        self.assertIsNone(listbox.keypress(self.size, "tab"))
        self.assertEqual(5, listbox.focus_position)
        del walker[3:]
        self.assertEqual(2, listbox.focus_position)
        self.assertEqual("tab", listbox.keypress(self.size, "tab"))
        self.assertEqual(0, listbox.focus_position)

    def test_child_keeps_handled_key(self) -> None:
        """A child that handles the key keeps it."""
        listbox = urwid.ListBox([urwid.Edit(allow_tab=True), SelectableText("b")], select_navigation=True)
        self.assertIsNone(listbox.keypress(self.size, "tab"))
        self.assertEqual(0, listbox.focus_position)

    def test_off_screen_target_is_centred(self) -> None:
        """A step to a widget out of view centres it."""
        widgets = [SelectableText("a"), *(urwid.Text(str(i)) for i in range(8)), SelectableText("b"), urwid.Text("8")]
        listbox = urwid.ListBox(widgets, select_navigation=True)
        listbox.render(self.size, focus=True)
        self.assertIsNone(listbox.keypress(self.size, "tab"))
        self.assertEqual([b"7    ", b"b    ", b"8    "], listbox.render(self.size, focus=True).text)
        self.assertEqual("tab", listbox.keypress(self.size, "tab"))
        self.assertEqual([b"a    ", b"0    ", b"1    "], listbox.render(self.size, focus=True).text)

    def test_set_focus_with_position_only(self) -> None:
        """A subclass whose ``set_focus`` takes only a position is supported."""
        listbox = PositionOnlyListBox(self._widgets(), select_navigation=True)
        self._assert_traversal(listbox, list(range(5)))


class ListBoxFocusNextMatchTest(unittest.TestCase):
    """``focus_next_match()`` moves the focus to the next widget a predicate accepts."""

    words = ("a1", "b", "a2", "b", "a3")

    @staticmethod
    def _is_a(widget: urwid.Widget) -> bool:
        return widget.text.startswith("a")

    def _listbox(self, focus: int) -> urwid.ListBox:
        listbox = urwid.ListBox([urwid.Text(word) for word in self.words])
        listbox.focus_position = focus
        return listbox

    def test_search(self) -> None:
        """Each direction finds the nearest match, wrapping only when asked, and the focus is the last candidate."""
        for focus, reverse, wrap, expected in (
            (0, False, True, 2),
            (2, True, True, 0),
            (4, False, True, 0),
            (0, True, True, 4),
            (4, False, False, None),
            (0, True, False, None),
        ):
            with self.subTest(focus=focus, reverse=reverse, wrap=wrap):
                listbox = self._listbox(focus)
                self.assertEqual(expected, listbox.focus_next_match(self._is_a, reverse=reverse, wrap=wrap))
                self.assertEqual(focus if expected is None else expected, listbox.focus_position)

    def test_single_match_is_the_focus(self) -> None:
        """A wrapped search finds the focus when it is the only match; an unwrapped one does not."""
        listbox = self._listbox(1)
        focused = listbox.focus
        self.assertEqual(1, listbox.focus_next_match(lambda widget: widget is focused))
        self.assertIsNone(listbox.focus_next_match(lambda widget: widget is focused, wrap=False))
        self.assertIsNone(listbox.focus_next_match(lambda widget: False))
        self.assertEqual(1, listbox.focus_position)

    def test_empty_body(self) -> None:
        """An empty body has nothing to match."""
        self.assertIsNone(urwid.ListBox(urwid.SimpleFocusListWalker([])).focus_next_match(self._is_a))

    def test_reads_up_to_the_match(self) -> None:
        """The body is walked from the focus and the walk stops at the match."""
        walker = CountingWalker([urwid.Text(word) for word in self.words])
        listbox = urwid.ListBox(walker)
        self.assertEqual(2, listbox.focus_next_match(self._is_a))
        self.assertEqual([0, 1], walker.steps)

    def test_wrapping_bodies(self) -> None:
        """A ``wrap_around`` walker and a walker that wraps without saying so are each searched once."""
        widgets = [urwid.Text(word) for word in self.words]
        listbox = urwid.ListBox(urwid.SimpleFocusListWalker(widgets, wrap_around=True))
        listbox.focus_position = 4
        self.assertIsNone(listbox.focus_next_match(self._is_a, wrap=False))
        self.assertEqual(0, listbox.focus_next_match(self._is_a))
        for reverse, expected in ((False, 2), (True, 4)):
            with self.subTest(reverse=reverse):
                listbox = PositionOnlyListBox(CappedWrappingWalker(widgets))
                self.assertEqual(expected, listbox.focus_next_match(self._is_a, reverse=reverse))
                self.assertIsNone(listbox.focus_next_match(lambda widget: False))
