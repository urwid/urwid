"""Tests of CommandMap: binding keys, looking up the keys of a command, descriptions, and key labels."""

from __future__ import annotations

import typing
import unittest

from urwid.command_map import KEY_LABELS, Command, CommandMap, key_label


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


class _OpaqueText(str):
    """A description that fails on every operation except being stored and returned.

    ``str.join`` reads a str subclass without calling any of its methods, so the identity checks of the tests that use
    it are what show a description is not joined: urwid returns the very object it was given.
    """

    __slots__ = ()

    def _refuse(self, *args: object, **kwargs: object) -> typing.NoReturn:
        message = f"urwid used a description: {args!r} {kwargs!r}"
        raise AssertionError(message)

    __len__ = __eq__ = __ne__ = __lt__ = __le__ = __gt__ = __ge__ = __hash__ = _refuse
    __add__ = __radd__ = __mod__ = __format__ = __str__ = __iter__ = __contains__ = _refuse
    format = join = lower = upper = strip = encode = _refuse


class CommandMapDescriptionTest(unittest.TestCase):
    """Descriptions given through CommandMap.bind and CommandMap.describe, and the rows of CommandMap.help_rows."""

    def test_bind_and_describe_store_the_description(self) -> None:
        """Store a description given at bind() or through describe(), for a string or a Command."""
        cm = CommandMap()
        cm.bind("quit", "q", description="Leave")
        cm.describe(Command.ACTIVATE, "Press")
        self.assertEqual("Leave", cm.description("quit"))
        self.assertEqual("Press", cm.description("activate"))
        self.assertIsNone(cm.description(Command.UNDO))

    def test_bind_without_description_keeps_it(self) -> None:
        """Keep the description when bind() adds a key without one, and replace it when bind() gives a new one."""
        cm = CommandMap()
        cm.bind("quit", "q", description="Leave")
        cm.bind("quit", "ctrl q")
        self.assertEqual("Leave", cm.description("quit"))
        cm.bind("quit", description="Exit")
        self.assertEqual("Exit", cm.description("quit"))

    def test_refused_bind_leaves_the_description(self) -> None:
        """Leave the description unchanged when bind() refuses a key."""
        cm = CommandMap()
        with self.assertRaises(ValueError):
            cm.bind("quit", "q", "ctrl l", description="Leave")
        self.assertIsNone(cm.description("quit"))
        cm.describe("quit", "Leave")
        with self.assertRaises(ValueError):
            cm.bind("quit", "ctrl l", description="Exit")
        self.assertEqual("Leave", cm.description("quit"))

    def test_describe_none_removes_it(self) -> None:
        """Remove a description with None, including one that was never given."""
        cm = CommandMap()
        cm.bind("quit", "q", description="Leave")
        cm.describe("quit", None)
        cm.describe("never described", None)
        self.assertIsNone(cm.description("quit"))
        self.assertEqual([], cm.help_rows())

    def test_help_rows_order_and_keys(self) -> None:
        """List described commands with keys, in the order first described, with the keys bound now."""
        cm = CommandMap()
        cm.bind("quit", "q", "ctrl q", description="Leave")
        cm.describe(Command.ACTIVATE, "Press")
        cm.describe("undo", "Undo")
        cm.describe("quit", "Exit")
        cm["ctrl q"] = None
        self.assertEqual(
            [("quit", ("q",), "Exit"), (Command.ACTIVATE, (" ", "enter"), "Press")],
            cm.help_rows(),
        )

    def test_descriptions_across_copy_restore_and_clear(self) -> None:
        """Copy the descriptions on their own, and keep them through restore_defaults() and clear_command()."""
        cm = CommandMap()
        cm.bind("quit", "q", description="Leave")
        copied = cm.copy()
        copied.describe("quit", "Exit")
        self.assertEqual("Leave", cm.description("quit"))

        cm.clear_command("quit")
        self.assertEqual("Leave", cm.description("quit"))
        self.assertEqual([], cm.help_rows())
        cm.bind("quit", "ctrl q")
        self.assertEqual([("quit", ("ctrl q",), "Leave")], cm.help_rows())

        cm.restore_defaults()
        self.assertEqual("Leave", cm.description("quit"))
        self.assertEqual([("quit", ("q",), "Exit")], copied.help_rows())

    def test_bind_readline_keeps_descriptions(self) -> None:
        """Keep the descriptions when bind_readline() adds its keys."""
        cm = CommandMap()
        cm.describe(Command.LINE_START, "Start of line")
        cm.bind_readline()
        self.assertEqual([(Command.LINE_START, ("ctrl a",), "Start of line")], cm.help_rows())

    def test_description_is_returned_untouched(self) -> None:
        """Return the very object given, without measuring, comparing, sorting or formatting it."""
        cm = CommandMap()
        text = _OpaqueText("Leave")
        cm.bind("quit", "q", description=text)
        cm.describe("activate", _OpaqueText("Press"))
        self.assertIs(text, cm.description("quit"))
        rows = cm.help_rows()
        self.assertIs(text, rows[0][2])
        self.assertIs(text, cm.copy().help_rows()[0][2])

    def test_help_translated_when_drawn(self) -> None:
        """Draw the same help in two languages from one map, with no call into the map between the two."""
        cm = CommandMap()
        cm.bind("quit", "q", "ctrl q", description="Leave the program")
        cm.bind("save", "meta s", description="Save the file")
        catalogues = {
            "en": {},
            "de": {"Leave the program": "Programm beenden", "Save the file": "Datei speichern", "Ctrl": "Strg"},
        }
        language = ["en"]

        def translate(text: str) -> str:
            return catalogues[language[0]].get(text, text)

        def draw() -> list[tuple[str, str]]:
            return [
                (", ".join(key_label(key, translate=translate) for key in keys), translate(text))
                for _command, keys, text in cm.help_rows()
            ]

        english = draw()
        language[0] = "de"
        german = draw()
        self.assertEqual([("q, Ctrl+Q", "Leave the program"), ("Alt+S", "Save the file")], english)
        self.assertEqual([("q, Strg+Q", "Programm beenden"), ("Alt+S", "Datei speichern")], german)


class KeyLabelTest(unittest.TestCase):
    """Labels of key names through key_label."""

    def test_labels(self) -> None:
        """Label modifiers, named keys, function keys and characters as people write them."""
        cases = {
            "ctrl a": "Ctrl+A",
            "meta backspace": "Alt+Backspace",
            "shift page up": "Shift+Page Up",
            "shift meta ctrl x": "Shift+Alt+Ctrl+X",
            "super hyper f12": "Super+Hyper+F12",
            "f5": "F5",
            " ": "Space",
            "meta  ": "Alt+Space",
            "ctrl _": "Ctrl+_",
            "meta A": "Shift+Alt+A",
            "ctrl \N{LATIN SMALL LETTER E WITH ACUTE}": "Ctrl+\N{LATIN CAPITAL LETTER E WITH ACUTE}",
            "ctrl \N{LATIN CAPITAL LETTER E WITH ACUTE}": "Shift+Ctrl+\N{LATIN CAPITAL LETTER E WITH ACUTE}",
            "meta \N{LATIN SMALL LETTER SHARP S}": "Alt+\N{LATIN SMALL LETTER SHARP S}",
            "ctrl \N{LATIN CAPITAL LETTER D WITH SMALL LETTER Z WITH CARON}": (
                "Ctrl+\N{LATIN CAPITAL LETTER D WITH SMALL LETTER Z WITH CARON}"
            ),
            "n": "n",
            "N": "N",
            "/": "/",
            "media play pause": "Play/Pause",
            "no such key": "no such key",
            "meta ": "meta ",
        }
        for key, expected in cases.items():
            with self.subTest(key=key):
                self.assertEqual(expected, key_label(key))

    def test_joiner(self) -> None:
        """Put the joiner between every part and nowhere else."""
        self.assertEqual("Shift - Page Up", key_label("shift page up", joiner=" - "))
        self.assertEqual("Page Up", key_label("page up", joiner="-"))

    def test_translate_receives_only_table_labels(self) -> None:
        """Pass each English label from KEY_LABELS to translate, and never a letter or a function key."""
        seen: list[str] = []

        def translate(text: str) -> str:
            seen.append(text)
            return text.upper()

        self.assertEqual("ALT+CTRL+F1", key_label("meta ctrl f1", translate=translate))
        self.assertEqual("SHIFT+X", key_label("shift x", translate=translate))
        self.assertEqual("q", key_label("q", translate=translate))
        self.assertEqual(["Alt", "Ctrl", "Shift"], seen)
        self.assertTrue(set(seen) <= set(KEY_LABELS.values()))

    def test_table_is_read_only(self) -> None:
        """Refuse a change to the shared table."""
        with self.assertRaises(TypeError):
            KEY_LABELS["meta"] = "Meta"  # type: ignore[index]
