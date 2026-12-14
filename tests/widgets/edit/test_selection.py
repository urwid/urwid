from __future__ import annotations

import typing
import unittest

import urwid
import urwid.testing
from tests.widgets.edit.util import RI_S, RI_U
from urwid.command_map import Command


def drag(
    e: urwid.Edit,
    press: tuple[int, int],
    *moves: tuple[int, int],
    release: tuple[int, int] | None = None,
    release_button: int = 1,
    size: tuple[int] = (20,),
) -> None:
    """Send a button 1 press, drag reports and an optional release to *e*, each at a ``(col, row)``."""
    e.mouse_event(size, "mouse press", 1, *press, True)
    for move in moves:
        e.mouse_event(size, "mouse drag", 1, *move, True)
    if release is not None:
        e.mouse_event(size, "mouse release", release_button, *release, True)


def first_row(canv: urwid.Canvas) -> list[tuple[typing.Hashable, bytes]]:
    """Return the ``(attribute, text)`` runs of the first row of *canv*."""
    return [(attr, text) for attr, _cs, text in next(iter(canv.content()))]


def record_highlight(e: urwid.Edit) -> list[tuple[tuple[int, int] | None, tuple[int, int] | None]]:
    """Return a list that collects the ``(old, new)`` pairs of the "highlight" signals of *e*."""
    seen: list[tuple[tuple[int, int] | None, tuple[int, int] | None]] = []
    urwid.connect_signal(e, "highlight", lambda _w, old, new: seen.append((old, new)))
    return seen


class EditSelectionTest(unittest.TestCase):
    def test_setter_normalises(self) -> None:
        """The range is ordered, clipped, widened to clusters, and an empty one is None."""
        cases = (
            ("ordered", "hello world", (11, 6), (6, 11)),
            ("clipped", "hello", (-3, 99), (0, 5)),
            ("empty", "hello", (2, 2), None),
            ("empty after clipping", "hello", (7, 9), None),
            ("widened to a cluster", "aéb", (2, 3), (1, 3)),
            ("empty inside a cluster", "aéb", (2, 2), None),
            ("none", "hello", None, None),
        )
        for label, text, value, expected in cases:
            with self.subTest(case=label):
                e = urwid.Edit("", text)
                e.highlight = value
                self.assertEqual(e.highlight, expected)

    def test_setter_rejects_other_values(self) -> None:
        e = urwid.Edit("", "hello")
        for value, error in (((1, 2, 3), ValueError), (3, TypeError)):
            with self.subTest(value=value), self.assertRaises(error):
                e.highlight = value  # type: ignore[assignment]

    def test_signal(self) -> None:
        """ "highlight" is sent for each change of the range, by the setter and by every clear."""
        e = urwid.Edit("", "hello world", undo_limit=10)
        seen = record_highlight(e)
        steps = (
            ("set", lambda: setattr(e, "highlight", (0, 5)), [(None, (0, 5))]),
            ("same value", lambda: setattr(e, "highlight", (5, 0)), []),
            ("cursor move", lambda: e.set_edit_pos(1), [((0, 5), None)]),
            ("set again", lambda: setattr(e, "highlight", (6, 11)), [(None, (6, 11))]),
            ("typed over", lambda: e.keypress((20,), "X"), [((6, 11), None)]),
            ("nothing to clear", lambda: e.set_edit_text("new"), []),
        )
        for label, step, expected in steps:
            with self.subTest(step=label):
                seen.clear()
                step()
                self.assertEqual(seen, expected)

    def test_selected_text(self) -> None:
        e = urwid.Edit("", "hello world", mask="*")
        self.assertEqual(e.selected_text, "")
        e.highlight = (6, 11)
        self.assertEqual(e.selected_text, "world")
        self.assertEqual(urwid.Edit(b"", b"bytes").selected_text, b"")

    def test_copy_cut_and_replace(self) -> None:
        """Copy is selected_text, replace is insert_text(), delete is insert_text("")."""
        e = urwid.Edit("", "hello world")
        e.highlight = (0, 6)
        copied = e.selected_text
        e.insert_text("")
        self.assertEqual((copied, e.edit_text, e.edit_pos, e.highlight), ("hello ", "world", 0, None))
        e.highlight = (0, 5)
        e.insert_text("earth")
        self.assertEqual((e.edit_text, e.highlight), ("earth", None))

    def test_select_attr_draws_the_range(self) -> None:
        """The range is layered over the runs under it, with the bare attribute where there is none."""
        e = urwid.Edit(("cap", "> "), "ls -l", highlighter=lambda text: [("cmd", text[:2]), text[2:]])
        e.highlight = (1, 4)
        self.assertEqual(
            first_row(e.render((10,))),
            [("cap", b"> "), ("cmd", b"ls"), (None, b" -l   ")],
        )
        e.select_attr = "sel"
        self.assertEqual(
            first_row(e.render((10,))),
            [
                ("cap", b"> "),
                ("cmd", b"l"),
                (urwid.LayeredAttr("sel", "cmd"), b"s"),
                ("sel", b" -"),
                (None, b"l   "),
            ],
        )

    def test_select_attr_over_mask_and_not_over_placeholder(self) -> None:
        e = urwid.Edit("", "secret", mask="*", select_attr="sel", placeholder="hint")
        e.highlight = (0, 3)
        self.assertEqual(
            first_row(e.render((8,))),
            [("sel", b"***"), (None, b"***  ")],
        )
        e.set_edit_text("")
        self.assertEqual([attr for attr, _text in first_row(e.render((8,)))], [None])


class EditMouseSelectTest(unittest.TestCase):
    def test_drag_selects_both_end_characters(self) -> None:
        """A forward and a backward drag select the same range, with one signal at the release."""
        cases = (
            ("forward", (3, 0), (9, 0), 1),
            ("backward, X10 release", (9, 0), (3, 0), 0),
            ("press and release only", (3, 0), (9, 0), 1),
        )
        for label, press, release, button in cases:
            with self.subTest(case=label):
                e = urwid.Edit("> ", "hello world", allow_select=True)
                seen = record_highlight(e)
                moves = () if label == "press and release only" else ((5, 0), (7, 0))
                drag(e, press, *moves, release=release, release_button=button)
                self.assertEqual((seen, e.selected_text), ([(None, (1, 8))], "ello wo"))
                self.assertEqual(e.edit_pos, 7 if press < release else 1)

    def test_click_selects_nothing_and_clears(self) -> None:
        e = urwid.Edit("", "hello world", allow_select=True)
        drag(e, (1, 0), release=(4, 0))
        seen = record_highlight(e)
        drag(e, (6, 0), release=(6, 0))
        self.assertEqual((seen, e.highlight, e.edit_pos), ([((1, 5), None)], None, 6))

    def test_unfinished_drag_is_drawn_only(self) -> None:
        e = urwid.Edit("", "hello", allow_select=True, select_attr="sel")
        seen = record_highlight(e)
        drag(e, (1, 0), (3, 0))
        self.assertEqual((seen, e.highlight, e.edit_pos), ([], None, 3))
        self.assertEqual(
            first_row(e.render((10,), focus=True)),
            [(None, b"h"), ("sel", b"ell"), (None, b"o     ")],
        )

    def test_rows_and_line_ends(self) -> None:
        cases = (
            ("across rows", (1, 0), (0, 1), (1, 4)),
            ("row below the text", (0, 0), (1, 5), (0, 5)),
            ("row above the text", (1, 1), (0, -2), (0, 5)),
            ("right of a line", (0, 0), (10, 0), (0, 2)),
            ("right of the text", (0, 1), (10, 1), (3, 5)),
        )
        for label, press, release, expected in cases:
            with self.subTest(case=label):
                e = urwid.Edit("", "ab\ncd", multiline=True, allow_select=True)
                drag(e, press, release, release=release)
                self.assertEqual(e.highlight, expected)

    def test_wrapped_rows(self) -> None:
        e = urwid.Edit("", "one two three", allow_select=True)
        drag(e, (4, 0), release=(2, 1), size=(8,))
        self.assertEqual(e.selected_text, "two thr")

    def test_clusters(self) -> None:
        """A wide character released on its second cell, and a base with a combining mark, are selected whole."""
        cases = (
            ("wide", "a中b", (2, 0), "a中"),
            ("combining", "aé", (1, 0), "aé"),
            ("flag", f"a{RI_U}{RI_S}", (2, 0), f"a{RI_U}{RI_S}"),
        )
        for label, text, release, expected in cases:
            with self.subTest(case=label):
                e = urwid.Edit("", text, allow_select=True)
                drag(e, (0, 0), release=release)
                self.assertEqual(e.selected_text, expected)

    def test_clip_wrap_extends_as_the_view_scrolls(self) -> None:
        e = urwid.Edit("", "0123456789abcdef", wrap="clip", allow_select=True, edit_pos=0)
        e.render((5,), focus=True)
        drag(e, (1, 0), size=(5,))
        for _report in range(3):  # a report one column past the edge, as at the edge of the screen
            e.mouse_event((5,), "mouse drag", 1, 5, 0, True)
            e.render((5,), focus=True)
        e.mouse_event((5,), "mouse release", 1, 4, 0, True)
        self.assertEqual(e.selected_text, "1234567")

    def test_mask(self) -> None:
        e = urwid.Edit("", "secret", mask="*", allow_select=True)
        drag(e, (0, 0), release=(2, 0))
        self.assertEqual(e.selected_text, "sec")

    def test_drag_dropped_with_nothing_selected(self) -> None:
        """A key, a new text, a press and an unfocused render each drop an unfinished drag."""
        steps = (
            ("key", lambda e: e.keypress((20,), "X"), "heXllo"),
            ("new text", lambda e: e.set_edit_text("other"), "other"),
            ("unfocused render", lambda e: e.render((20,), focus=False), "hello"),
        )
        for label, step, text in steps:
            with self.subTest(case=label):
                e = urwid.Edit("", "hello", allow_select=True)
                seen = record_highlight(e)
                drag(e, (0, 0), (2, 0))
                step(e)
                e.mouse_event((20,), "mouse release", 0, 4, 0, True)
                self.assertEqual((seen, e.highlight, e.edit_text), ([], None, text))

    def test_press_starts_a_new_drag(self) -> None:
        e = urwid.Edit("", "hello world", allow_select=True)
        drag(e, (0, 0), (3, 0))
        drag(e, (6, 0), release=(10, 0))
        self.assertEqual(e.selected_text, "world")

    def test_focus_loss_drops_the_cached_range(self) -> None:
        e = urwid.Edit("", "hello", allow_select=True, select_attr="sel")
        drag(e, (0, 0), (2, 0))
        self.assertEqual([attr for attr, _text in first_row(e.render((10,), focus=True))], ["sel", None])
        e.render((10,), focus=False)
        self.assertEqual([attr for attr, _text in first_row(e.render((10,), focus=True))], [None])

    def test_release_over_a_sibling(self) -> None:
        """A drag released over another widget of a Pile selects nothing and keeps the range drawn."""
        e = urwid.Edit("", "hello", allow_select=True, select_attr="sel")
        other = urwid.Edit("", "other")
        pile = urwid.Pile([e, other])
        pile.mouse_event((10,), "mouse press", 1, 0, 0, True)
        pile.mouse_event((10,), "mouse drag", 1, 2, 0, True)
        pile.mouse_event((10,), "mouse drag", 1, 2, 1, True)
        pile.mouse_event((10,), "mouse release", 1, 2, 1, True)
        self.assertIs(pile.focus, e)
        self.assertIsNone(e.highlight)
        self.assertEqual(
            [attr for attr, _text in first_row(pile.render((10,), focus=True))],
            ["sel", None],
        )

    def test_drag_end_in_a_running_loop(self) -> None:
        """In a MainLoop, a drag released over a sibling, or ended by a stop or a pause of the loop, selects nothing."""
        cases = (
            ("released over the sibling", [("mouse release", 1, 2, 1)], None),
            ("released over the sibling, X10", [("mouse release", 0, 2, 1)], None),
            ("stopped, then released over the edit", [("mouse release", 1, 4, 0)], "stop"),
            ("paused, then released over the edit", [("mouse release", 1, 4, 0)], "pause"),
        )
        for label, events, interruption in cases:
            with self.subTest(case=label):
                e = urwid.Edit("", "hello", allow_select=True, select_attr="sel")
                pile = urwid.Pile([e, urwid.Edit("", "other")])
                seen = record_highlight(e)
                loop = urwid.MainLoop(urwid.Filler(pile, "top"), screen=urwid.testing.ScriptedScreen(size=(10, 3)))
                with loop.start():
                    loop.process_input([("mouse press", 1, 0, 0), ("mouse drag", 1, 2, 0), ("mouse drag", 1, 2, 1)])
                    if interruption == "stop":
                        loop.stop()
                        loop.start()
                    elif interruption == "pause":
                        with loop.paused():
                            pass
                    loop.process_input(events)
                self.assertEqual((seen, e.highlight, pile.focus), ([], None, e))
                self.assertEqual([attr for attr, _text in first_row(pile.render((10,), focus=True))], [None])

    def test_other_buttons_during_a_drag_in_a_running_loop(self) -> None:
        """A click of another button, or a wheel step reported as a press and a release of button 4, keeps the drag."""
        for other in (3, 4):
            with self.subTest(button=other):
                e = urwid.Edit("", "hello world", allow_select=True)
                loop = urwid.MainLoop(urwid.Filler(e, "top"), screen=urwid.testing.ScriptedScreen(size=(20, 2)))
                loop.process_input(
                    [
                        ("mouse press", 1, 0, 0),
                        ("mouse drag", 1, 3, 0),
                        ("mouse press", other, 3, 0),
                        ("mouse release", other, 3, 0),
                        ("mouse release", 1, 5, 0),
                    ]
                )
                self.assertEqual(e.selected_text, "hello ")

    def test_press_after_a_lost_release_in_a_running_loop(self) -> None:
        """A press that shows the release was lost ends the old drag before it starts a new one."""
        e = urwid.Edit("", "hello world", allow_select=True)
        loop = urwid.MainLoop(urwid.Filler(e, "top"), screen=urwid.testing.ScriptedScreen(size=(20, 2)))
        loop.process_input([("mouse press", 1, 0, 0), ("mouse drag", 1, 3, 0)])
        loop.process_input([("mouse press", 1, 6, 0), ("mouse release", 1, 10, 0)])
        self.assertEqual(e.selected_text, "world")

    def test_other_events_as_without_allow_select(self) -> None:
        """Other buttons, the wheel and a release with no drag behave as on a plain Edit."""
        events = (
            ("mouse press", 3, 2, 0),
            ("mouse press", 4, 2, 0),
            ("mouse drag", 1, 3, 0),
            ("mouse release", 1, 4, 0),
            ("mouse release", 0, 1, 0),
        )
        for event in events:
            with self.subTest(event=event):
                plain = urwid.Edit("", "hello world")
                selecting = urwid.Edit("", "hello world", allow_select=True)
                self.assertEqual(
                    selecting.mouse_event((20,), *event, True),
                    plain.mouse_event((20,), *event, True),
                )
                self.assertEqual((selecting.edit_pos, selecting.highlight), (plain.edit_pos, None))

    def test_default_is_off(self) -> None:
        e = urwid.Edit("", "hello world")
        drag(e, (1, 0), (3, 0), release=(5, 0))
        self.assertEqual((e.edit_pos, e.highlight, e.allow_select, e.select_attr), (5, None, False, None))


class EditKeyboardSelectTest(unittest.TestCase):
    size = (20,)

    def press(self, e: urwid.Edit, *keys: str) -> list[str | None]:
        return [e.keypress(self.size, key) for key in keys]

    def test_shift_keys_extend_from_the_cursor(self) -> None:
        """Each shift key moves the cursor and the free end of the range, which starts at the cursor."""
        cases = (
            ("right twice", 2, ("shift right", "shift right"), (2, 4), 4),
            ("left twice", 4, ("shift left", "shift left"), (2, 4), 2),
            ("back over the anchor", 2, ("shift right", "shift left", "shift left"), (1, 2), 1),
            ("max right", 2, ("shift end",), (2, 11), 11),
            ("max left", 4, ("shift home",), (0, 4), 0),
            ("down a row", 2, ("shift down",), (2, 14), 14),
            ("down and back up", 2, ("shift down", "shift up"), None, 2),
        )
        for label, start, keys, highlight, pos in cases:
            with self.subTest(case=label):
                e = urwid.Edit("", "hello world\nsecond line", multiline=True, allow_select=True, edit_pos=start)
                self.assertEqual(self.press(e, *keys), [None] * len(keys))
                self.assertEqual((e.highlight, e.edit_pos), (highlight, pos))

    def test_one_signal_per_key(self) -> None:
        e = urwid.Edit("", "hello world", allow_select=True, edit_pos=2)
        seen = record_highlight(e)
        self.press(e, "shift right", "shift right", "shift left", "shift left")
        self.assertEqual(seen, [(None, (2, 3)), ((2, 3), (2, 4)), ((2, 4), (2, 3)), ((2, 3), None)])

    def test_word_keys_follow_the_command_map(self) -> None:
        e = urwid.Edit("", "one two three", allow_select=True, edit_pos=0)
        e._command_map = e._command_map.copy()
        e._command_map["ctrl right"] = Command.WORD_RIGHT
        self.press(e, "shift ctrl right", "shift ctrl right")
        self.assertEqual(e.selected_text, "one two")

    def test_edge_returns_the_key_and_keeps_the_range(self) -> None:
        e = urwid.Edit("", "hello", allow_select=True, edit_pos=1)
        self.press(e, "shift left")
        seen = record_highlight(e)
        self.assertEqual(self.press(e, "shift left"), ["shift left"])
        self.assertEqual((e.highlight, e.edit_pos, seen), ((0, 1), 0, []))

    def test_left_and_right_collapse_to_the_range_ends(self) -> None:
        for key, pos in (("left", 2), ("right", 5)):
            with self.subTest(key=key):
                e = urwid.Edit("", "hello world", allow_select=True, edit_pos=2)
                self.press(e, "shift right", "shift right", "shift right")
                self.assertEqual(self.press(e, key), [None])
                self.assertEqual((e.edit_pos, e.highlight), (pos, None))

    def test_other_keys_clear_or_replace(self) -> None:
        """A cursor move clears the range, also one that cannot move, and typing or a delete key replaces it."""
        cases = (
            ("home", "hello world", 0),
            ("up", "hello world", 3),
            ("X", "heXlo world", 3),
            ("backspace", "helo world", 2),
            ("shift backspace", "helo world", 2),
        )
        for key, text, pos in cases:
            with self.subTest(key=key):
                e = urwid.Edit("", "hello world", allow_select=True, edit_pos=2)
                self.press(e, "shift right")
                e.keypress(self.size, key)
                self.assertEqual((e.edit_text, e.edit_pos, e.highlight), (text, pos, None))

    def test_extends_a_mouse_selection(self) -> None:
        """After a forward drag the cursor is on the last selected character, and stop is the free end."""
        cases = (
            ("shift right", (1, 5), 5, [(3, 4), (4, 5)]),
            ("shift left", (1, 3), 3, [(3, 4), (4, 3)]),
            ("shift end", (1, 11), 11, [(3, 4), (4, 11)]),
        )
        for key, highlight, pos, moves in cases:
            with self.subTest(key=key):
                e = urwid.Edit("", "hello world", allow_select=True)
                drag(e, (1, 0), release=(3, 0))
                self.assertEqual((e.highlight, e.edit_pos), ((1, 4), 3))
                seen: list[tuple[int, int]] = []
                urwid.connect_signal(e, "edit_pos", lambda _edit, old, new: seen.append((old, new)))
                self.press(e, key)
                self.assertEqual((e.highlight, e.edit_pos, seen), (highlight, pos, moves))

    def test_shift_keys_returned_without_allow_select_or_when_bound(self) -> None:
        e = urwid.Edit("", "hello world", edit_pos=2)
        keys = ("shift left", "shift right", "shift up", "shift home")
        self.assertEqual(self.press(e, *keys), list(keys))
        self.assertEqual((e.edit_pos, e.highlight), (2, None))
        e = urwid.Edit("", "hello world", allow_select=True, edit_pos=2)
        e._command_map = e._command_map.copy()
        e._command_map["shift left"] = Command.WORD_LEFT
        self.press(e, "shift left")
        self.assertEqual((e.edit_pos, e.highlight), (0, None))


if __name__ == "__main__":
    unittest.main()
