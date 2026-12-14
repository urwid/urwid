from __future__ import annotations

import contextlib
import typing
import unittest

import urwid
import urwid.testing
from urwid.command_map import Command
from urwid.numedit import FloatEdit, NumEdit

if typing.TYPE_CHECKING:
    from collections.abc import Generator


READLINE_MAP = urwid.CommandMap()
READLINE_MAP.bind_readline()


def readline_edit(cls: type[urwid.Edit] = urwid.Edit, *args: typing.Any, **kwargs: typing.Any) -> urwid.Edit:
    """Return an edit of *cls* that takes the readline keys."""
    e = cls(*args, **kwargs)
    e._command_map = READLINE_MAP
    return e


def type_keys(e: urwid.Edit, *keys: str) -> None:
    """Send each key to *e* at a width of 20 columns."""
    for key in keys:
        e.keypress((20,), key)


class NoXEdit(urwid.Edit):
    """Edit whose set_edit_text override refuses text containing an x before changing anything."""

    def set_edit_text(self, text: str, *, edit_pos: int | None = None) -> None:
        if "x" in text:
            raise ValueError(text)
        super().set_edit_text(text, edit_pos=edit_pos)


class UpperAfterKeypressEdit(urwid.Edit):
    """Edit that changes the text after the base keypress returns, outside the editing transaction."""

    def keypress(self, size: tuple[int], key: str) -> str | None:  # type: ignore[override]
        unhandled = super().keypress(size, key)
        self.set_edit_text(self.edit_text.upper())
        return unhandled


class EditUndoTest(unittest.TestCase):
    def history(self, e: urwid.Edit) -> tuple[list[tuple[str | bytes, int]], list[tuple[str | bytes, int]]]:
        return list(e._undo_stack), list(e._redo_stack)

    def test_off_by_default(self) -> None:
        """Without a limit nothing is recorded, and the commands return their key."""
        cm = urwid.CommandMap()
        cm.bind(Command.UNDO, "ctrl _")
        cm.bind(Command.REDO, "meta _")
        e = urwid.Edit()
        e._command_map = cm
        type_keys(e, "a", "b")
        self.assertEqual(e.undo_limit, 0)
        self.assertFalse(e.undo())
        self.assertEqual(e.keypress((20,), "ctrl _"), "ctrl _")
        self.assertEqual(e.keypress((20,), "meta _"), "meta _")
        self.assertEqual(e.edit_text, "ab")

    def test_limit_raised_from_zero(self) -> None:
        """Typing after the limit is raised from 0 is a step of its own, not the continuation of an unrecorded run."""
        e = urwid.Edit()
        type_keys(e, "a", "b")
        e.undo_limit = 10
        type_keys(e, "c")
        self.assertTrue(e.undo())
        self.assertEqual(e.edit_text, "ab")

    def test_undo_key_restores_leading_zeros(self) -> None:
        """Undo and redo by key in IntEdit and NumEdit restore the text as it was shown, leading zeros included."""
        for e in (readline_edit(urwid.IntEdit, "", "007"), readline_edit(NumEdit, "0123456789", "", "007")):
            with self.subTest(cls=type(e).__name__):
                e.undo_limit = 10
                type_keys(e, "1")
                self.assertEqual(e.edit_text, "71")
                type_keys(e, "ctrl _")
                self.assertEqual(e.edit_text, "007")
                self.assertEqual(len(e._redo_stack), 1)

    def test_runs_merge_into_one_step(self) -> None:
        """A run of typed characters, of backspace or of delete is one step; a change of kind starts a new one.

        Shift+Backspace, which a keyboard protocol reports apart from Backspace, is Backspace.
        """
        e = urwid.Edit(undo_limit=10)
        type_keys(e, "a", "b", "c", "d", "backspace", "shift backspace", "e", "home", "delete", "delete")
        self.assertEqual((e.edit_text, e.edit_pos), ("e", 0))
        expected = [("abe", 0), ("ab", 2), ("abcd", 4), ("", 0)]
        for text, pos in expected:
            self.assertTrue(e.undo())
            self.assertEqual((e.edit_text, e.edit_pos), (text, pos))
        self.assertFalse(e.undo())

    def test_cursor_move_ends_a_run(self) -> None:
        """Typing after a cursor move, by key, by mouse or programmatically, is a new step."""
        for move in ("key", "mouse", "set_edit_pos"):
            with self.subTest(move=move):
                e = urwid.Edit(undo_limit=10)
                type_keys(e, "a", "b")
                if move == "key":
                    type_keys(e, "left")
                elif move == "mouse":
                    e.mouse_event((20,), "mouse press", 1, 1, 0, True)
                else:
                    e.set_edit_pos(1)
                type_keys(e, "c")
                e.undo()
                self.assertEqual(e.edit_text, "ab")
                self.assertTrue(e.undo())
                self.assertEqual(e.edit_text, "")

    def test_other_key_ends_a_run(self) -> None:
        """An unhandled key between two typed characters ends the run."""
        e = urwid.Edit(undo_limit=10)
        type_keys(e, "a", "f1", "b")
        e.undo()
        self.assertEqual(e.edit_text, "a")

    def test_undo_redo_round_trip(self) -> None:
        """Redo makes each undone step again, and a new change clears the redo history."""
        e = urwid.Edit(undo_limit=10)
        type_keys(e, "a", "b", " ", "left", "c")
        self.assertEqual(e.edit_text, "abc ")
        self.assertTrue(e.undo())
        self.assertTrue(e.undo())
        self.assertEqual((e.edit_text, e.edit_pos), ("", 0))
        self.assertTrue(e.redo())
        self.assertEqual((e.edit_text, e.edit_pos), ("ab ", 2))
        self.assertTrue(e.redo())
        self.assertEqual((e.edit_text, e.edit_pos), ("abc ", 3))
        self.assertFalse(e.redo())
        e.undo()
        type_keys(e, "d")
        self.assertFalse(e.redo())
        self.assertEqual(e.edit_text, "abd ")

    def test_commands(self) -> None:
        """The undo and redo commands call undo() and redo(), and return the key when nothing is left."""
        cm = urwid.CommandMap()
        cm.bind_readline()
        cm.bind(Command.REDO, "meta _")
        e = urwid.Edit(undo_limit=10)
        e._command_map = cm
        type_keys(e, "a", "b", "ctrl w")
        self.assertIsNone(e.keypress((20,), "ctrl _"))
        self.assertEqual(e.edit_text, "ab")
        self.assertIsNone(e.keypress((20,), "ctrl _"))
        self.assertEqual(e.keypress((20,), "ctrl _"), "ctrl _")
        self.assertIsNone(e.keypress((20,), "meta _"))
        self.assertEqual(e.edit_text, "ab")
        self.assertEqual(self.history(e), ([("", 0)], [("", 0)]))

    def test_limit(self) -> None:
        """The limit keeps the newest steps; lowering it drops the oldest, 0 clears, a negative value raises."""
        e = urwid.Edit(undo_limit=2)
        type_keys(e, "a", "left", "b", "left", "c")
        self.assertEqual([text for text, _pos in e._undo_stack], ["a", "ba"])
        e.undo_limit = 1
        self.assertEqual([text for text, _pos in e._undo_stack], ["ba"])
        e.undo()
        self.assertEqual(self.history(e), ([], [("cba", 1)]))
        e.undo_limit = 0
        self.assertEqual(self.history(e), ([], []))
        with self.assertRaisesRegex(ValueError, "must not be negative"):
            e.undo_limit = -1
        with self.assertRaisesRegex(ValueError, "must not be negative"):
            urwid.Edit(undo_limit=-1)

    def test_change_from_elsewhere_clears_history(self) -> None:
        """set_edit_text() and insert_text() from the application clear both histories; set_edit_pos() does not."""
        for change in ("set_edit_text", "same text", "insert_text"):
            with self.subTest(change=change):
                e = urwid.Edit(undo_limit=10)
                type_keys(e, "a", "b", "left", "c")
                e.undo()
                e.set_edit_pos(0)
                self.assertNotEqual(self.history(e), ([], []))
                if change == "set_edit_text":
                    e.set_edit_text("other")
                elif change == "same text":
                    e.set_edit_text(e.edit_text)
                else:
                    e.insert_text("x")
                self.assertEqual(self.history(e), ([], []))
                self.assertFalse(e.undo())

    def test_editing_records_one_step(self) -> None:
        """A cut made inside editing() is one step that undo() and redo() take back and make again."""
        e = urwid.Edit("", "", undo_limit=10)
        type_keys(e, *"hello world")
        e.highlight = (5, 11)
        with e.editing():
            e.insert_text("")
            e.insert_text("!")
        self.assertEqual((e.edit_text, e.edit_pos), ("hello!", 6))
        self.assertTrue(e.undo())
        self.assertEqual((e.edit_text, e.edit_pos), ("hello world", 11))
        self.assertTrue(e.redo())
        self.assertEqual(e.edit_text, "hello!")
        self.assertTrue(e.undo())
        self.assertTrue(e.undo())
        self.assertEqual(e.edit_text, "")

    def test_editing_override_and_protected_name(self) -> None:
        """A key enters an override of editing(), and the protected _editing() still records one step."""
        entered: list[str] = []

        class LoggingEdit(urwid.Edit):
            """An Edit that records each editing transaction."""

            @contextlib.contextmanager
            def editing(self) -> Generator[None]:
                entered.append(self.edit_text)
                with super().editing():
                    yield

        e = LoggingEdit("", "", undo_limit=10)
        e.keypress((20,), "a")
        self.assertEqual(entered, [""])
        with e._editing():
            e.insert_text("b")
        self.assertEqual((entered, e.edit_text), (["", "a"], "ab"))
        self.assertTrue(e.undo())
        self.assertEqual(e.edit_text, "a")

    def test_editing_without_a_change_records_nothing(self) -> None:
        e = urwid.Edit("", "", undo_limit=10)
        type_keys(e, "a")
        with e.editing():
            e.set_edit_pos(0)
        self.assertEqual(self.history(e), ([("", 0)], []))

    def test_submit_and_cancel_handler(self) -> None:
        """A submit or cancel handler that clears the field clears the history, masked or not.

        A handler that does not clear it keeps the history.
        """
        for signal, key, mask, clear in (
            ("submit", "enter", None, True),
            ("submit", "enter", "*", True),
            ("submit", "enter", "", True),
            ("submit", "enter", None, False),
            ("cancel", "esc", None, True),
            ("cancel", "esc", None, False),
        ):
            with self.subTest(signal=signal, mask=mask, clear=clear):
                e = urwid.Edit(undo_limit=10, mask=mask)
                if clear:
                    urwid.connect_signal(e, signal, lambda edit, _text: edit.set_edit_text(""))
                type_keys(e, "s", "e", "c", key)
                if clear:
                    self.assertEqual(e.edit_text, "")
                    self.assertEqual(self.history(e), ([], []))
                else:
                    self.assertEqual(self.history(e), ([("", 0)], []))

    def test_change_signal_handler_belongs_to_the_step(self) -> None:
        """A postchange handler that changes the text during a key is part of the key's step."""
        e = urwid.Edit(undo_limit=10)

        def strip_spaces(edit: urwid.Edit, _old: str) -> None:
            if edit.edit_text != edit.edit_text.strip():
                edit.set_edit_text(edit.edit_text.strip())

        urwid.connect_signal(e, "postchange", strip_spaces)
        type_keys(e, "a", " ")
        self.assertEqual(e.edit_text, "a")
        self.assertEqual(self.history(e), ([("", 0)], []))

    def test_override_raising_keeps_history(self) -> None:
        """A set_edit_text override that raises before changing the text leaves the history as it was."""
        e = NoXEdit(undo_limit=10)
        type_keys(e, "a")
        e._undo_stack.append(("x", 1))  # a state recorded before the override started refusing it
        before = self.history(e)
        with self.assertRaises(ValueError):
            e.undo()
        self.assertEqual(self.history(e), before)
        self.assertEqual(e.edit_text, "a")

    def test_postchange_raising_moves_the_step(self) -> None:
        """A postchange handler that raises after the text is restored still moves the step to the other history."""
        e = urwid.Edit(undo_limit=10)
        type_keys(e, "a", "b")
        raising = True

        def fail(_edit: urwid.Edit, _old: str) -> None:
            if raising:
                raise RuntimeError("postchange")

        urwid.connect_signal(e, "postchange", fail)
        with self.assertRaises(RuntimeError):
            e.undo()
        self.assertEqual(e.edit_text, "")
        self.assertEqual(self.history(e), ([], [("ab", 2)]))
        raising = False
        self.assertTrue(e.redo())
        self.assertEqual(e.edit_text, "ab")

    def test_max_length_lowered(self) -> None:
        """A step longer than max_length is not restored and stays in the history."""
        e = urwid.Edit(undo_limit=10, edit_text="abcd")
        type_keys(e, "backspace", "backspace")
        e.max_length = 3
        self.assertFalse(e.undo())
        self.assertEqual(self.history(e), ([("abcd", 4)], []))

    def test_change_after_super_keypress_clears(self) -> None:
        """A subclass that changes the text after the base keypress returns clears the history."""
        e = UpperAfterKeypressEdit(undo_limit=10)
        type_keys(e, "a")
        self.assertEqual(e.edit_text, "A")
        self.assertEqual(self.history(e), ([], []))

    def test_completion_steps(self) -> None:
        """Each completion step is one step, and undo is not a completion key."""
        e = urwid.Edit("", "al", undo_limit=10, text_completer=lambda text, pos: [("alpha", 5), ("alpine", 6)])
        type_keys(e, "tab", "tab")
        self.assertEqual(e.edit_text, "alpine")
        e.undo()
        self.assertEqual(e.edit_text, "alpha")
        self.assertIsNone(e.completion_cycle)

    def test_bytes(self) -> None:
        e = urwid.Edit(b"", undo_limit=10)
        type_keys(e, "a", "b", "backspace")
        e.undo()
        self.assertEqual(e.edit_text, b"ab")
        e.undo()
        self.assertEqual(e.edit_text, b"")

    def test_int_edit_strip_belongs_to_the_digit(self) -> None:
        """IntEdit keeps its history, and the leading-zero strip is undone with the digit that caused it."""
        e = urwid.IntEdit("", 0)
        e.undo_limit = 10
        type_keys(e, "5", "1")
        self.assertEqual(e.edit_text, "51")
        self.assertTrue(e.undo())
        self.assertEqual((e.edit_text, e.edit_pos), ("0", 1))
        self.assertTrue(e.redo())
        self.assertEqual((e.edit_text, e.edit_pos), ("51", 2))
        type_keys(e, "home", "delete")
        self.assertEqual(e.edit_text, "1")
        self.assertTrue(e.undo())
        self.assertEqual((e.edit_text, e.edit_pos), ("51", 0))

    def test_num_edit_trim_belongs_to_the_digit(self) -> None:
        """NumEdit keeps its history, and the trim is undone with the key that caused it."""
        e = NumEdit("0123456789", "", "5002")
        e.undo_limit = 10
        type_keys(e, "home", "delete")
        self.assertEqual(e.edit_text, "002")
        type_keys(e, "end")
        self.assertEqual(e.edit_text, "2")
        self.assertEqual(self.history(e), ([("5002", 0), ("002", 0)], []))
        type_keys(e, "3")
        for text in ("2", "002", "5002"):
            e.undo()
            self.assertEqual(e.edit_text, text)


class EditKillBufferTest(unittest.TestCase):
    def test_chain_joins_in_the_direction_of_the_delete(self) -> None:
        """Backward kills put their text before the entry, forward kills after it, as in readline."""
        cases = (
            ("one two three", 13, ("ctrl w", "ctrl w"), ["two three"]),
            ("one two three", 0, ("meta d", "meta d"), ["one two"]),
            ("one two three", 4, ("ctrl k", "ctrl u"), ["one two three"]),
            ("one two three", 7, ("meta backspace", "meta d"), ["two three"]),
        )
        for text, pos, keys, expected in cases:
            with self.subTest(keys=keys):
                kills: list[str | bytes] = []
                e = readline_edit(urwid.Edit, "", text, edit_pos=pos, kill_buffer=kills)
                type_keys(e, *keys)
                self.assertEqual(kills, expected)

    def test_chain_breaks(self) -> None:
        """Any other key, a mouse event or a change from elsewhere starts a new entry."""
        for interruption in ("left", "x", "unhandled", "mouse", "set_edit_text"):
            with self.subTest(interruption=interruption):
                kills: list[str | bytes] = []
                e = readline_edit(urwid.Edit, "", "aa bb cc dd", kill_buffer=kills)
                type_keys(e, "ctrl w")
                if interruption == "mouse":
                    e.mouse_event((20,), "mouse press", 4, 20, 0, True)
                elif interruption == "set_edit_text":
                    e.set_edit_text("aa bb cc ")
                elif interruption == "unhandled":
                    self.assertEqual(e.keypress((20,), "f1"), "f1")
                else:
                    type_keys(e, interruption, "backspace" if interruption == "x" else "right")
                type_keys(e, "ctrl w")
                self.assertEqual(kills, ["dd", "cc "])

    def test_shared_buffer(self) -> None:
        """Kills from two edits sharing a list never join each other's entries, with or without a mouse event."""
        for click in (True, False):
            with self.subTest(click=click):
                kills: list[str | bytes] = []
                a = readline_edit(urwid.Edit, "", "a1 a2 a3", kill_buffer=kills)
                b = readline_edit(urwid.Edit, "", "b1 b2", kill_buffer=kills)
                type_keys(a, "ctrl w")
                if click:
                    b.mouse_event((20,), "mouse press", 1, 19, 0, True)
                type_keys(b, "ctrl w")
                if click:
                    a.mouse_event((20,), "mouse press", 1, 19, 0, True)
                type_keys(a, "ctrl w")
                self.assertEqual(kills, ["a3", "b2", "a2 "])

    def test_application_change_of_the_list_starts_a_new_entry(self) -> None:
        kills: list[str | bytes] = []
        e = readline_edit(urwid.Edit, "", "aa bb cc", kill_buffer=kills)
        type_keys(e, "ctrl w")
        kills.append("pasted")
        type_keys(e, "ctrl w")
        self.assertEqual(kills, ["cc", "pasted", "bb "])
        kills[-1] = "replaced"
        type_keys(e, "ctrl w")
        self.assertEqual(kills, ["cc", "pasted", "replaced", "aa "])

    def test_assigning_the_list_ends_the_chain(self) -> None:
        kills: list[str | bytes] = ["old"]
        e = readline_edit(urwid.Edit, "", "aa bb", kill_buffer=kills)
        type_keys(e, "ctrl w")
        e.kill_buffer = kills
        type_keys(e, "ctrl w")
        self.assertEqual(kills, ["old", "bb", "aa "])

    def test_masked_edit_kills_nothing(self) -> None:
        """A masked edit, also with an empty mask, puts nothing into a list other widgets may read."""
        for mask in ("*", ""):
            with self.subTest(mask=mask):
                kills: list[str | bytes] = []
                e = readline_edit(urwid.Edit, "", "secret", mask=mask, kill_buffer=kills)
                type_keys(e, "ctrl u")
                self.assertEqual((e.edit_text, kills), ("", []))

    def test_backspace_and_delete_do_not_kill(self) -> None:
        kills: list[str | bytes] = []
        e = readline_edit(urwid.Edit, "", "abc", edit_pos=1, kill_buffer=kills)
        type_keys(e, "backspace", "delete", "ctrl d")
        self.assertEqual((e.edit_text, kills), ("", []))

    def test_yank(self) -> None:
        """Yank inserts the newest entry at the cursor, replacing the highlight, and returns the key with nothing."""
        for kills in (None, []):
            with self.subTest(kills=kills):
                e = readline_edit(urwid.Edit, "", "ab", kill_buffer=kills)
                self.assertEqual(e.keypress((20,), "ctrl y"), "ctrl y")
        e = readline_edit(urwid.Edit, "", "ab", edit_pos=1, kill_buffer=["old", "new"])
        self.assertIsNone(e.keypress((20,), "ctrl y"))
        self.assertEqual((e.edit_text, e.edit_pos), ("anewb", 4))
        e.highlight = (0, 1)
        type_keys(e, "ctrl y")
        self.assertEqual(e.edit_text, "newnewb")

    def test_yank_refused(self) -> None:
        """A yank whose result the keys could not type inserts nothing and returns the key."""
        cases = (
            ("max_length", readline_edit(urwid.Edit, "", "abc", max_length=4), "xy", None),
            ("newline", readline_edit(urwid.Edit, "", "abc"), "x\ny", None),
            ("newline, multiline", readline_edit(urwid.Edit, "", "abc", multiline=True), "x\ny", "abcx\ny"),
            ("tab", readline_edit(urwid.Edit, "", "abc"), "x\ty", None),
            ("tab, allow_tab", readline_edit(urwid.Edit, "", "abc", allow_tab=True), "x\ty", "abcx\ty"),
            ("control", readline_edit(urwid.Edit, "", "abc"), "x\x07", None),
            ("IntEdit letters", readline_edit(urwid.IntEdit, "", 12), "3a", None),
            ("IntEdit digits", readline_edit(urwid.IntEdit, "", 12), "34", "1234"),
            ("NumEdit sign inside", readline_edit(NumEdit, "0123456789", "", "1", allow_negative=True), "-2", None),
            ("NumEdit hex", readline_edit(NumEdit, "0123456789ABCDEF", "", "1"), "fF", "1fF"),
            ("FloatEdit second separator", readline_edit(FloatEdit, "", "1.5"), ".2", None),
            ("bytes from non-ASCII str", readline_edit(urwid.Edit, b"", b"abc"), "\u00e9", None),
            ("str from bytes", readline_edit(urwid.Edit, "", "abc"), b"de", "abcde"),
        )
        for name, e, entry, expected in cases:
            with self.subTest(name=name):
                before = e.edit_text
                e.kill_buffer = [entry]
                result = e.keypress((20,), "ctrl y")
                self.assertEqual(result, None if expected is not None else "ctrl y")
                self.assertEqual(e.edit_text, before if expected is None else expected)

    def test_yank_over_highlighted_separator(self) -> None:
        """FloatEdit judges the result after the highlight is replaced, so its separator may come back."""
        e = readline_edit(FloatEdit, "", "2.0")
        e.kill_buffer = ["1.5"]
        e.highlight = (0, 3)
        self.assertIsNone(e.keypress((20,), "ctrl y"))
        self.assertEqual(e.edit_text, "1.5")

    def test_bytes(self) -> None:
        kills: list[str | bytes] = []
        e = readline_edit(urwid.Edit, b"", "x \u00e9t\u00e9".encode(), kill_buffer=kills)
        type_keys(e, "ctrl w", "ctrl y", "ctrl y")
        self.assertEqual(kills, ["\u00e9t\u00e9".encode()])
        self.assertEqual(e.edit_text, "x \u00e9t\u00e9\u00e9t\u00e9".encode())

    def test_yank_is_one_undo_step(self) -> None:
        kills: list[str | bytes] = []
        e = readline_edit(urwid.Edit, "", "one two", kill_buffer=kills, undo_limit=10)
        type_keys(e, "ctrl w", "ctrl w", "ctrl y")
        self.assertEqual(e.edit_text, "one two")
        for text in ("", "one ", "one two"):
            e.undo()
            self.assertEqual(e.edit_text, text)


if __name__ == "__main__":
    unittest.main()
