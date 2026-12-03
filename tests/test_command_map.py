"""Tests of CommandMap: binding keys and looking up the keys of a command."""

from __future__ import annotations

import unittest

from urwid.command_map import Command, CommandMap


class CommandMapBindTest(unittest.TestCase):
    """Binding keys through CommandMap.bind."""

    def test_bind_new_command(self) -> None:
        """Bind every key given to a new command."""
        cm = CommandMap()
        cm.bind("quit", "q", "ctrl c")
        self.assertEqual("quit", cm["q"])
        self.assertEqual("quit", cm["ctrl c"])

    def test_bind_accepts_a_key_already_bound_to_the_same_command(self) -> None:
        """Accept a key bound to the same command, given as a string or as a Command."""
        cm = CommandMap()
        cm.bind("cursor up", "up", "k")
        cm.bind(Command.UP, "up")
        self.assertEqual(Command.UP, cm["up"])
        self.assertEqual("cursor up", cm["k"])

    def test_bind_rejects_a_key_bound_to_another_command(self) -> None:
        """Reject a key bound to a different command and leave the map unchanged."""
        cm = CommandMap()
        with self.assertRaisesRegex(ValueError, "'ctrl l' is already bound to 'redraw screen'"):
            cm.bind("quit", "q", "ctrl l")
        self.assertIsNone(cm["q"])
        self.assertEqual(Command.REDRAW_SCREEN, cm["ctrl l"])


class CommandMapBindReadlineTest(unittest.TestCase):
    """Binding the readline keys through CommandMap.bind_readline."""

    def test_bind_readline_on_default_map(self) -> None:
        """Bind every readline key and keep the defaults."""
        cm = CommandMap()
        cm.bind_readline()
        expected = {
            "ctrl a": Command.LINE_START,
            "ctrl e": Command.LINE_END,
            "meta b": Command.WORD_LEFT,
            "meta f": Command.WORD_RIGHT,
            "meta backspace": Command.DELETE_WORD_LEFT,
            "meta d": Command.DELETE_WORD_RIGHT,
            "ctrl u": Command.DELETE_TO_LINE_START,
            "ctrl k": Command.DELETE_TO_LINE_END,
            "ctrl w": Command.DELETE_SPACE_WORD_LEFT,
            "ctrl d": Command.DELETE_RIGHT,
            "ctrl _": Command.UNDO,
            "ctrl y": Command.YANK,
        }
        self.assertEqual({key: cm[key] for key in expected}, expected)
        self.assertEqual(dict(cm), {**CommandMap(), **expected})

    def test_bind_readline_conflict_leaves_map_unchanged(self) -> None:
        """Refuse a key taken by another command, early or late in the preset, and bind none of the keys."""
        for taken in ("ctrl a", "ctrl d"):
            with self.subTest(taken=taken):
                cm = CommandMap()
                cm[taken] = "quit"
                before = dict(cm)
                with self.assertRaisesRegex(ValueError, f"'{taken}' is already bound to 'quit'"):
                    cm.bind_readline()
                self.assertEqual(dict(cm), before)


class CommandMapKeysForTest(unittest.TestCase):
    """Looking up the keys of a command through CommandMap.keys_for."""

    def test_keys_for_default_commands(self) -> None:
        """Return every default key of a command, in binding order, for a string or a Command."""
        cm = CommandMap()
        for command in ("next selectable", Command.SELECT_NEXT):
            with self.subTest(command=command):
                self.assertEqual(("tab", "ctrl n"), cm.keys_for(command))

    def test_keys_for_unbound_command(self) -> None:
        """Return an empty tuple for a command no key is bound to."""
        cm = CommandMap()
        self.assertEqual((), cm.keys_for(Command.UNDO))
        self.assertEqual((), cm.keys_for("no such command"))

    def test_keys_for_follows_binding_order(self) -> None:
        """Return the keys in the map's iteration order as keys are rebound, removed and bound again.

        A rebound key keeps its place, a key bound again after removal moves to the end, and an unbound key is gone.
        """
        cm = CommandMap()
        cm.bind("quit", "q", "ctrl c", "f10")
        self.assertEqual(("q", "ctrl c", "f10"), cm.keys_for("quit"))

        cm["ctrl c"] = "copy"
        self.assertEqual(("q", "f10"), cm.keys_for("quit"))
        self.assertEqual(("ctrl c",), cm.keys_for("copy"))

        cm["ctrl c"] = "quit"
        self.assertEqual(("q", "ctrl c", "f10"), cm.keys_for("quit"))

        del cm["q"]
        cm["q"] = "quit"
        self.assertEqual(("ctrl c", "f10", "q"), cm.keys_for("quit"))

        cm["f10"] = None
        cm.clear_command("copy")
        self.assertEqual(("ctrl c", "q"), cm.keys_for("quit"))

        cm.clear_command("quit")
        self.assertEqual((), cm.keys_for("quit"))

    def test_keys_for_copied_map(self) -> None:
        """Look up the copy's own bindings, independent of the map it was copied from."""
        cm = CommandMap()
        cm.bind("quit", "q")
        copied = cm.copy()
        copied.bind("quit", "ctrl c")
        cm["q"] = None
        self.assertEqual(("q", "ctrl c"), copied.keys_for("quit"))
        self.assertEqual((), cm.keys_for("quit"))

    def test_keys_for_after_restore_defaults(self) -> None:
        """Drop the keys of a custom command once the defaults are restored."""
        cm = CommandMap()
        cm.bind("quit", "q")
        cm["enter"] = "quit"
        cm.restore_defaults()
        self.assertEqual((), cm.keys_for("quit"))
        self.assertEqual((" ", "enter"), cm.keys_for(Command.ACTIVATE))
