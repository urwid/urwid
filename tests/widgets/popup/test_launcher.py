from __future__ import annotations

import pickle
import typing
import unittest

import urwid
from tests.widgets.popup.util import AnchoredLauncher
from urwid.command_map import Command


class ThingWithAPopUp(urwid.PopUpLauncher[urwid.SolidFill]):
    def __init__(
        self,
        *,
        close_on_menu: bool = False,
        close_on_click_outside: bool = False,
        signal_open_close: bool = False,
    ) -> None:
        super().__init__(
            urwid.SolidFill("x"),
            close_on_menu=close_on_menu,
            close_on_click_outside=close_on_click_outside,
            signal_open_close=signal_open_close,
        )
        self.launcher_sizes_seen: list[tuple[int, int] | None] = []

    def create_pop_up(self) -> urwid.Filler[urwid.Edit]:
        return urwid.Filler(urwid.Edit("", "pop up contents"))

    def get_pop_up_parameters(self) -> dict:
        self.launcher_sizes_seen.append(self.launcher_size)
        return {"left": 1, "top": 1, "overlay_width": 10, "overlay_height": 3}


class PassingPopUp(ThingWithAPopUp):
    """Selectable launcher that offers every key its pop-up leaves unhandled to the widgets under the pop-up."""

    def __init__(self) -> None:
        super().__init__(close_on_menu=True)
        # Each key offered below the pop-up, with what the widgets there returned.
        self.passed: list[tuple[str, str | None]] = []

    def selectable(self) -> bool:
        return True

    def get_pop_up_parameters(self) -> dict:
        return {**super().get_pop_up_parameters(), "pass_key_below": self._pass_key_below}

    def _pass_key_below(self, key: str, send_below: typing.Callable[[str], str | None]) -> str | None:
        unhandled = send_below(key)
        self.passed.append((key, unhandled))
        return unhandled


class EmptyListPopUp(urwid.PopUpLauncher[urwid.SolidFill]):
    """Launcher whose pop-up is an empty container, which is false because its length is 0."""

    def __init__(self) -> None:
        super().__init__(urwid.SolidFill("x"))

    def create_pop_up(self) -> urwid.ListBox:
        return urwid.ListBox(urwid.SimpleFocusListWalker([]))

    def get_pop_up_parameters(self) -> dict:
        return {"left": 1, "top": 1, "overlay_width": 10, "overlay_height": 3}


class LauncherWithOwnCloseSignal(ThingWithAPopUp):
    """Launcher that declares a "close" signal of its own and sends it after closing, as downstream launchers do."""

    signals: typing.ClassVar[list[str]] = ["close", "closed"]

    def close_pop_up(self) -> None:
        super().close_pop_up()
        self._emit("closed")


class PilePopUpLauncher(urwid.PopUpLauncher[urwid.Filler[urwid.Pile]]):
    """Launcher over an opted-in Pile, whose pop-up is another opted-in Pile."""

    def __init__(self) -> None:
        """Create both Piles and wrap the background one."""
        self.background = urwid.Pile([urwid.Button("a"), urwid.Button("b")], select_navigation=True)
        self.pop_up = urwid.Pile([urwid.Button("p"), urwid.Button("q")], select_navigation=True)
        super().__init__(urwid.Filler(self.background, valign="top"))

    def create_pop_up(self) -> urwid.Filler[urwid.Pile]:
        """Return the pop-up Pile, aligned to the top."""
        return urwid.Filler(self.pop_up, valign="top")

    def get_pop_up_parameters(self) -> dict:
        """Place the pop-up below the background buttons."""
        return {"left": 0, "top": 2, "overlay_width": 8, "overlay_height": 2}


class PopUpLauncherTest(unittest.TestCase):
    def test_open_close(self) -> None:
        launcher = ThingWithAPopUp()
        self.assertIsNone(launcher._pop_up_widget)

        launcher.open_pop_up()
        self.assertIsInstance(launcher._pop_up_widget, urwid.Filler)

        launcher.close_pop_up()
        self.assertIsNone(launcher._pop_up_widget)

    def test_pop_up_widget(self) -> None:
        """The open pop-up widget is readable, and None while the pop-up is closed."""
        launcher = ThingWithAPopUp()
        self.assertIsNone(launcher.pop_up_widget)

        launcher.open_pop_up()
        self.assertIsInstance(launcher.pop_up_widget, urwid.Filler)
        self.assertIs(launcher.pop_up_widget, launcher._pop_up_widget)

        launcher.close_pop_up()
        self.assertIsNone(launcher.pop_up_widget)

    def test_launcher_size(self) -> None:
        """The launcher size is that of the last render, set before the pop-up parameters are read."""
        launcher = ThingWithAPopUp()
        self.assertIsNone(launcher.launcher_size)

        launcher.render((4, 2))
        self.assertEqual((4, 2), launcher.launcher_size)

        # The size of this render is already set when the pop-up parameters are asked for.
        launcher.open_pop_up()
        launcher.render((6, 3))
        self.assertEqual([(6, 3)], launcher.launcher_sizes_seen)

    def test_render_without_pop_up(self) -> None:
        launcher = ThingWithAPopUp()
        canv = launcher.render((4, 2))
        self.assertEqual(canv.get_pop_up(), None)

    def test_render_with_pop_up(self) -> None:
        launcher = ThingWithAPopUp()
        launcher.open_pop_up()
        canv = launcher.render((4, 2))
        pop_up = canv.get_pop_up()
        self.assertIsNotNone(pop_up)
        left, top, (widget, overlay_width, overlay_height) = pop_up
        self.assertEqual((left, top), (1, 1))
        self.assertEqual((overlay_width, overlay_height), (10, 3))
        self.assertIs(widget, launcher._pop_up_widget)

    def test_render_with_empty_container_pop_up(self) -> None:
        """An open pop-up is attached to the canvas even when the widget itself is false."""
        launcher = EmptyListPopUp()
        launcher.open_pop_up()
        self.assertFalse(launcher.pop_up_widget)
        pop_up = launcher.render((4, 2)).get_pop_up()
        self.assertIsNotNone(pop_up)
        self.assertIs(pop_up[2][0], launcher.pop_up_widget)


class PopUpTargetTest(unittest.TestCase):
    def test_render_without_pop_up(self) -> None:
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        canv = target.render((10, 5))
        self.assertEqual(b"".join(canv.text), b"x" * 10 * 5)
        self.assertIs(target._current_widget, launcher)
        self.assertEqual(target._pop_up_levels, [])

    def test_render_with_pop_up_creates_overlay(self) -> None:
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        launcher.open_pop_up()

        target.render((10, 5))
        self.assertIsInstance(target._current_widget, urwid.Overlay)
        self.assertEqual([w for w, _overlay in target._pop_up_levels], [launcher._pop_up_widget])

        # Render again with the same pop-up widget open: hits the
        # set_overlay_parameters() branch instead of creating a new Overlay.
        overlay = target._current_widget
        target.render((10, 5))
        self.assertIs(target._current_widget, overlay)

    def test_render_pop_up_closed_reverts_to_original(self) -> None:
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        launcher.open_pop_up()
        target.render((10, 5))
        self.assertIsInstance(target._current_widget, urwid.Overlay)

        launcher.close_pop_up()
        target.render((10, 5))
        self.assertIs(target._current_widget, launcher)
        self.assertEqual(target._pop_up_levels, [])

    def test_get_cursor_coords_no_support(self) -> None:
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        with self.assertRaises(TypeError):
            target.get_cursor_coords((10, 5))

    def test_get_cursor_coords_with_pop_up(self) -> None:
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        launcher.open_pop_up()
        # Overlay delegates get_cursor_coords to its top widget when it has focus.
        self.assertIsInstance(target.get_cursor_coords((10, 5)), tuple)

    def test_get_pref_col_no_support(self) -> None:
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        with self.assertRaises(TypeError):
            target.get_pref_col((10, 5))

    def test_get_pref_col_with_pop_up_still_unsupported(self) -> None:
        # Overlay itself has no get_pref_col method, so opening a pop-up
        # does not change the outcome.
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        launcher.open_pop_up()
        with self.assertRaises(TypeError):
            target.get_pref_col((10, 5))

    def test_move_cursor_to_coords_no_support(self) -> None:
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        with self.assertRaises(TypeError):
            target.move_cursor_to_coords((10, 5), 0, 0)

    def test_move_cursor_to_coords_with_pop_up_still_unsupported(self) -> None:
        # Overlay itself has no move_cursor_to_coords method, so opening a
        # pop-up does not change the outcome.
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        launcher.open_pop_up()
        with self.assertRaises(TypeError):
            target.move_cursor_to_coords((10, 5), 0, 0)

    def test_menu_key_closes_pop_up(self) -> None:
        """With close_on_menu, a menu key the pop-up leaves unhandled closes it."""
        for description, close_on_menu, key, expected, still_open in (
            ("off by default: esc is returned unhandled", False, "esc", "esc", True),
            ("on: esc closes the pop-up", True, "esc", None, False),
            ("on: other unhandled keys are returned", True, "f1", "f1", True),
            ("on: keys the pop-up handles do not close it", True, "x", None, True),
        ):
            with self.subTest(description):
                launcher = ThingWithAPopUp(close_on_menu=close_on_menu)
                target = urwid.PopUpTarget(launcher)
                launcher.open_pop_up()

                self.assertEqual(expected, target.keypress((10, 5), key))
                self.assertEqual(still_open, launcher.pop_up_widget is not None)

    def test_pass_key_below(self) -> None:
        """A key the pop-up leaves unhandled goes to pass_key_below, which can send it to the widgets under the pop-up."""
        launcher = PassingPopUp()
        columns = urwid.Columns([launcher, urwid.Filler(urwid.Edit())])
        target = urwid.PopUpTarget(columns)
        launcher.open_pop_up()

        # The pop-up's Edit takes "x"; it is not offered below.
        self.assertIsNone(target.keypress((20, 5), "x"))
        # Its cursor is at the end, so "right" is offered below, and the Columns moves the focus.
        self.assertIsNone(target.keypress((20, 5), "right"))
        self.assertEqual(1, columns.focus_position)
        self.assertEqual("f1", target.keypress((20, 5), "f1"))
        self.assertEqual([("right", None), ("f1", "f1")], launcher.passed)
        self.assertIsNotNone(launcher.pop_up_widget)
        # on_unhandled_key runs first: the esc it handles by closing the pop-up is not offered below.
        self.assertIsNone(target.keypress((20, 5), "esc"))
        self.assertEqual([("right", None), ("f1", "f1")], launcher.passed)
        self.assertIsNone(launcher.pop_up_widget)

    def test_menu_key_follows_the_launcher_command_map(self) -> None:
        """The menu key is looked up in the launcher's command map."""
        launcher = ThingWithAPopUp(close_on_menu=True)
        launcher._command_map = launcher._command_map.copy()
        del launcher._command_map["esc"]
        launcher._command_map["f10"] = Command.MENU
        target = urwid.PopUpTarget(launcher)
        launcher.open_pop_up()

        self.assertEqual("esc", target.keypress((10, 5), "esc"))
        self.assertIsNotNone(launcher.pop_up_widget)
        self.assertIsNone(target.keypress((10, 5), "f10"))
        self.assertIsNone(launcher.pop_up_widget)

    def test_click_outside_closes_pop_up(self) -> None:
        """With close_on_click_outside, a button 1-3 press outside the pop-up closes it and is handled."""
        # The pop-up covers columns 1-10 and rows 1-3 of the 20x6 target.
        for description, close_on_click_outside, event, button, col, row, expected, still_open in (
            ("off by default: the press is not handled", False, "mouse press", 1, 0, 0, False, True),
            ("on: button 1 above the pop-up", True, "mouse press", 1, 0, 0, True, False),
            ("on: button 3 below the pop-up", True, "mouse press", 3, 15, 5, True, False),
            ("on: a press inside goes to the pop-up", True, "mouse press", 1, 2, 2, True, True),
            ("on: the wheel does not close it", True, "mouse press", 4, 0, 0, False, True),
            ("on: a release does not close it", True, "mouse release", 0, 0, 0, False, True),
            ("on: a drag does not close it", True, "mouse drag", 1, 0, 0, False, True),
        ):
            with self.subTest(description):
                launcher = ThingWithAPopUp(close_on_click_outside=close_on_click_outside)
                target = urwid.PopUpTarget(launcher)
                launcher.open_pop_up()

                self.assertEqual(expected, bool(target.mouse_event((20, 6), event, button, col, row, True)))
                self.assertEqual(still_open, launcher.pop_up_widget is not None)

    def test_placements_follow_a_mouse_event(self) -> None:
        """A mouse event places the open pop-up without a render, and a later call drops a pop-up closed meanwhile."""
        launcher = AnchoredLauncher(2, pop_up_width=4, anchor_height=None, close_on_click_outside=True)
        target = urwid.PopUpTarget(urwid.Filler(launcher, valign="top"))
        launcher.open_pop_up()
        self.assertFalse(target.mouse_event((8, 5), "mouse press", 1, 1, 1, focus=True))
        self.assertEqual([(0, 1, 4, 2)], [placement[1:] for placement in target.placements])
        self.assertTrue(target.mouse_event((8, 5), "mouse press", 1, 7, 4, focus=True))
        self.assertIsNone(launcher.pop_up_widget)
        # placed at the start of the call that closed it
        self.assertEqual([(0, 1, 4, 2)], [placement[1:] for placement in target.placements])
        target.mouse_event((8, 5), "mouse release", 1, 7, 4, focus=True)
        self.assertEqual((), target.placements)

    def test_open_pop_up_pickles(self) -> None:
        """Pickle a target whose open pop-up closes on an outside click."""
        launcher = ThingWithAPopUp(close_on_click_outside=True)
        target = urwid.PopUpTarget(launcher)
        launcher.open_pop_up()
        target.render((20, 6))

        self.assertIsInstance(pickle.dumps(target), bytes)

    def test_keypress(self) -> None:
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        self.assertEqual(target.keypress((10, 5), "q"), "q")

    def test_mouse_event(self) -> None:
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        result = target.mouse_event((10, 5), "mouse press", 1, 0, 0, True)
        self.assertFalse(result)

    def test_pack(self) -> None:
        launcher = ThingWithAPopUp()
        target = urwid.PopUpTarget(launcher)
        self.assertEqual(target.pack((10, 5)), (10, 5))


class OpenCloseSignalTest(unittest.TestCase):
    @staticmethod
    def record(
        launcher: urwid.PopUpLauncher,
        names: tuple[str, ...] = ("open", "close"),
    ) -> list[tuple[str, urwid.Widget]]:
        """Connect a recorder to the signals `names` of `launcher` and return the list it fills."""
        sent: list[tuple[str, urwid.Widget]] = []
        for name in names:
            urwid.connect_signal(launcher, name, lambda w, name=name: sent.append((name, w)))
        return sent

    def test_signals_on_state_change_only(self) -> None:
        """Repeated calls send balanced pairs: "open" only from closed, "close" only from open."""
        launcher = ThingWithAPopUp(signal_open_close=True)
        sent = self.record(launcher)

        launcher.close_pop_up()
        launcher.open_pop_up()
        launcher.open_pop_up()
        launcher.close_pop_up()
        launcher.close_pop_up()

        self.assertEqual([("open", launcher), ("close", launcher)], sent)

    def test_reopening_creates_a_new_pop_up(self) -> None:
        """A second open_pop_up() on an open launcher still calls create_pop_up(), without a second "open"."""
        launcher = ThingWithAPopUp(signal_open_close=True)
        sent = self.record(launcher)
        launcher.open_pop_up()
        first = launcher.pop_up_widget
        launcher.open_pop_up()

        self.assertIsNot(first, launcher.pop_up_widget)
        self.assertEqual([("open", launcher)], sent)

    def test_every_way_of_closing_sends_close(self) -> None:
        for description, close in (
            ("call", lambda target, launcher: launcher.close_pop_up()),
            ("menu key", lambda target, launcher: target.keypress((20, 6), "esc")),
            ("click outside", lambda target, launcher: target.mouse_event((20, 6), "mouse press", 1, 0, 0, True)),
        ):
            with self.subTest(description):
                launcher = ThingWithAPopUp(close_on_menu=True, close_on_click_outside=True, signal_open_close=True)
                target = urwid.PopUpTarget(launcher)
                sent = self.record(launcher)
                launcher.open_pop_up()
                target.render((20, 6))

                close(target, launcher)

                self.assertIsNone(launcher.pop_up_widget)
                self.assertEqual([("open", launcher), ("close", launcher)], sent)

    def test_nothing_sent_when_off(self) -> None:
        launcher = ThingWithAPopUp()
        sent = self.record(launcher)
        launcher.open_pop_up()
        launcher.close_pop_up()
        self.assertEqual([], sent)

    def test_subclass_with_its_own_close_signal(self) -> None:
        """A subclass declaring "close" itself keeps it; with the keyword off it receives no extra "close"."""
        self.assertEqual({"close", "closed", "open"}, set(LauncherWithOwnCloseSignal.signals))
        for signal_open_close, expected in (
            (False, [("closed", None)]),
            (True, [("close", None), ("closed", None)]),
        ):
            with self.subTest(signal_open_close=signal_open_close):
                launcher = LauncherWithOwnCloseSignal(signal_open_close=signal_open_close)
                sent = self.record(launcher, ("close", "closed"))
                launcher.open_pop_up()
                launcher.close_pop_up()
                # "close" comes before the subclass's own follow-up signal.
                self.assertEqual(expected, [(name, None) for name, _ in sent])

    def test_open_launcher_with_signals_pickles(self) -> None:
        launcher = ThingWithAPopUp(signal_open_close=True)
        launcher.open_pop_up()
        restored = pickle.loads(pickle.dumps(launcher))
        sent = self.record(restored)
        restored.close_pop_up()
        self.assertEqual([("close", restored)], sent)


class PopUpTargetSelectNavigationTest(unittest.TestCase):
    """PopUpTarget is one stop: entering it keeps every focus under it."""

    size = (8, 5)

    def test_entry_keeps_focus(self) -> None:
        """No focus under the target changes on entry, whatever state the pop-up is in."""
        launcher = PilePopUpLauncher()
        target = urwid.PopUpTarget(launcher)
        launcher.background.focus_position = 1
        launcher.pop_up.focus_position = 1

        steps = (
            ("no pop-up", lambda: None),
            ("opened, not rendered", launcher.open_pop_up),
            ("open and rendered", lambda: target.render(self.size, focus=True)),
            ("closed, not rendered", launcher.close_pop_up),
        )
        for description, step in steps:
            with self.subTest(description):
                step()
                target.enter_selectable()
                target.enter_selectable(reverse=True)
                self.assertEqual(1, launcher.background.focus_position)
                self.assertEqual(1, launcher.pop_up.focus_position)

    def test_keys_traverse_open_pop_up(self) -> None:
        """Keys still reach the opted-in Pile of the open pop-up."""
        launcher = PilePopUpLauncher()
        target = urwid.PopUpTarget(launcher)
        launcher.open_pop_up()
        target.render(self.size, focus=True)
        self.assertIsNone(target.keypress(self.size, "tab"))
        self.assertEqual(1, launcher.pop_up.focus_position)
        self.assertEqual("tab", target.keypress(self.size, "tab"))
        self.assertEqual(0, launcher.pop_up.focus_position)
        self.assertEqual(0, launcher.background.focus_position)


if __name__ == "__main__":
    unittest.main()
