from __future__ import annotations

import concurrent.futures
import gc
import sys
import typing
import unittest.mock
import weakref

import urwid
import urwid.testing
from tests.main_loop.util import LimitedInputScreen, RecordingWidget


class SubscribingWidget(RecordingWidget):
    """Widget logging each event it receives and each drag end, subscribing on each press of button 1.

    A press with a modifier subscribes too.
    """

    def __init__(self, *, mouse_return: bool = True) -> None:
        super().__init__(selectable=False, mouse_return=mouse_return)
        self.log: list[tuple[str, tuple[str, int, int, int] | None]] = []
        self.subscribed: list[bool] = []

    def mouse_event(self, size: tuple[int, int], event: str, button: int, col: int, row: int, focus: bool) -> bool:
        self.log.append(("dispatch", (event, button, col, row)))
        if event.endswith("mouse press") and button == 1:
            self.subscribed.append(urwid.get_running_loop().subscribe_mouse_release(self.ended, "drag"))
        return self._mouse_return

    def ended(self, label: str, key: tuple[str, int, int, int] | None) -> None:
        self.log.append((f"{label} ended", key))


def subscribing_loop(
    widget: SubscribingWidget | None = None,
    **kwargs: typing.Any,
) -> tuple[urwid.MainLoop, SubscribingWidget]:
    """Return a loop on a scripted screen of 20x3 around *widget*, or a new :class:`SubscribingWidget`."""
    widget = widget or SubscribingWidget()
    loop = urwid.MainLoop(
        typing.cast("urwid.Widget", widget),
        screen=urwid.testing.ScriptedScreen(size=(20, 3)),
        **kwargs,
    )
    return loop, widget


PRESS = ("mouse press", 1, 2, 0)
RELEASE = ("mouse release", 1, 5, 1)


class MainLoopMouseReleaseTest(unittest.TestCase):
    """MainLoop.subscribe_mouse_release() reports the end of a drag once, around the dispatch of the ending event."""

    def test_release_is_dispatched_before_the_callbacks(self) -> None:
        """A release of the button that started the drag, or one that names no button, ends it."""
        for button in (1, 0):
            with self.subTest(release_button=button):
                loop, widget = subscribing_loop()
                release = ("mouse release", button, 5, 1)
                loop.process_input([PRESS, release])
                self.assertEqual(
                    [("dispatch", PRESS), ("dispatch", release), ("drag ended", release)],
                    widget.log,
                )
                self.assertEqual([True], widget.subscribed)

    def test_press_after_a_lost_release_calls_the_callbacks_first(self) -> None:
        """A press of the button that started the drag ends it before its dispatch.

        Other buttons do not end it: a click of a second button, a side button, or a wheel step,
        which the curses screen may report as a press and a release of the wheel button.
        """
        loop, widget = subscribing_loop()
        others = [
            ("mouse press", 4, 9, 0),
            ("mouse release", 4, 9, 0),
            ("mouse press", 3, 8, 0),
            ("mouse release", 3, 8, 0),
            ("mouse press", 8, 8, 0),
            ("mouse release", 8, 8, 0),
        ]
        second = ("ctrl mouse press", 1, 7, 0)
        loop.process_input([PRESS, *others, second])
        self.assertEqual(
            [
                ("dispatch", PRESS),
                *(("dispatch", other) for other in others),
                ("drag ended", second),
                ("dispatch", second),
            ],
            widget.log,
        )

    def test_a_wheel_step_starts_no_drag(self) -> None:
        """A press of a wheel button refuses a subscription, and a press of a side button takes one."""

        class EveryPress(SubscribingWidget):
            """A widget subscribing on a press of any button."""

            def mouse_event(
                self,
                size: tuple[int, int],
                event: str,
                button: int,
                col: int,
                row: int,
                focus: bool,
            ) -> bool:
                if event.endswith("mouse press"):
                    self.subscribed.append(urwid.get_running_loop().subscribe_mouse_release(self.ended, "drag"))
                return True

        loop, widget = subscribing_loop(EveryPress())
        loop.process_input([("mouse press", button, 2, 0) for button in (4, 5, 6, 7, 8)])
        self.assertEqual([False, False, False, False, True], widget.subscribed)

    def test_each_event_ends_only_the_drag_subscribed_before_it(self) -> None:
        loop, widget = subscribing_loop()
        first_release, second_press = ("mouse release", 1, 3, 2), ("mouse press", 1, 4, 0)
        loop.process_input([PRESS, first_release, second_press, RELEASE])
        self.assertEqual(
            [
                ("dispatch", PRESS),
                ("dispatch", first_release),
                ("drag ended", first_release),
                ("dispatch", second_press),
                ("dispatch", RELEASE),
                ("drag ended", RELEASE),
            ],
            widget.log,
        )

    def test_subscribe_only_while_a_press_is_dispatched(self) -> None:
        """A subscription is taken from the dispatch of a press, its unhandled input included, and nowhere else."""
        results: dict[str, bool] = {}

        def unhandled(key: str | tuple[str, int, int, int]) -> bool:
            if isinstance(key, str):
                results["key dispatched inside the press"] = loop.subscribe_mouse_release(lambda _key: None)
                return True
            results[f"unhandled {key[0]}"] = loop.subscribe_mouse_release(lambda _key: None)
            if key[0] == "mouse press":
                loop.process_input(["f2"])
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                    other_thread = executor.submit(loop.subscribe_mouse_release, lambda _key: None)
                    results["another thread"] = other_thread.result(timeout=5)
            return True

        def ended(_label: str, key: tuple[str, int, int, int] | None) -> None:
            results["from a callback"] = loop.subscribe_mouse_release(lambda _key: None)

        loop, widget = subscribing_loop(SubscribingWidget(mouse_return=False), unhandled_input=unhandled)
        widget.ended = ended  # type: ignore[method-assign]
        results["outside process_input"] = loop.subscribe_mouse_release(lambda _key: None)
        loop.process_input([PRESS, ("mouse drag", 1, 3, 0), RELEASE])
        self.assertEqual(
            {
                "outside process_input": False,
                "unhandled mouse press": True,
                "key dispatched inside the press": False,
                "another thread": False,
                "unhandled mouse drag": False,
                "unhandled mouse release": False,
                "from a callback": False,
            },
            results,
        )

    def test_stop_ends_the_drag_with_none(self) -> None:
        loop, widget = subscribing_loop()
        with loop.start():
            loop.process_input([PRESS])
        self.assertEqual([("dispatch", PRESS), ("drag ended", None)], widget.log)
        with loop.start():
            loop.process_input([RELEASE])
        self.assertEqual([("dispatch", PRESS), ("drag ended", None), ("dispatch", RELEASE)], widget.log)

    def test_stop_finishes_when_a_callback_raises(self) -> None:
        """The loop stops, and every callback is called with None although an earlier one raised."""
        later: list[tuple[str, int, int, int] | None] = []

        def unhandled(_key: tuple[str, int, int, int]) -> bool:
            loop.subscribe_mouse_release(later.append)
            return True

        def ended(_label: str, _key: tuple[str, int, int, int] | None) -> None:
            raise ZeroDivisionError

        loop, widget = subscribing_loop(SubscribingWidget(mouse_return=False), unhandled_input=unhandled)
        widget.ended = ended  # type: ignore[method-assign]
        loop.start()
        loop.process_input([PRESS])
        with self.assertRaises(ZeroDivisionError):
            loop.stop()
        self.assertIsNone(urwid.get_running_loop_or_none())
        self.assertEqual([None], later)
        with loop.start():
            pass
        self.assertEqual([None], later)

    def test_stop_raises_the_first_callback_error_and_logs_the_rest(self) -> None:
        calls: list[str] = []

        def raising(name: str, error: type[Exception]) -> typing.Callable[[object], None]:
            def ended(_key: object) -> None:
                calls.append(name)
                raise error(name)

            return ended

        def unhandled(_key: tuple[str, int, int, int]) -> bool:
            loop.subscribe_mouse_release(raising("first", ValueError))
            loop.subscribe_mouse_release(raising("second", KeyError))
            loop.subscribe_mouse_release(calls.append)
            return True

        loop, _widget = subscribing_loop(SubscribingWidget(mouse_return=False), unhandled_input=unhandled)
        loop.start()
        loop.process_input([PRESS])
        with self.assertLogs(loop.logger, "ERROR") as logs, self.assertRaisesRegex(ValueError, "first"):
            loop.stop()
        self.assertEqual(["first", "second", None], calls)
        self.assertEqual(1, len(logs.records))
        self.assertIsInstance(logs.records[0].exc_info[1], KeyError)

    def test_stop_in_a_nested_dispatch_ends_subscribing_for_the_outer_press(self) -> None:
        results: list[bool] = []

        def unhandled(key: str | tuple[str, int, int, int]) -> bool:
            if key == "f2":
                loop.stop()
            else:
                loop.process_input(["f2"])
                results.append(loop.subscribe_mouse_release(lambda _key: None))
            return True

        loop, _widget = subscribing_loop(SubscribingWidget(mouse_return=False), unhandled_input=unhandled)
        loop.start()
        loop.process_input([PRESS])
        self.assertEqual(([False], []), (results, loop._mouse_release_subscriptions))

    def test_end_of_run_on_a_screen_without_an_external_loop(self) -> None:
        """A screen that runs its own input loop, as the curses screen does, ends the drag when the run ends."""
        calls: list[tuple[str, int, int, int] | None] = []

        def unhandled(key: str | tuple[str, int, int, int]) -> bool:
            if key == "quit":
                raise urwid.ExitMainLoop
            loop.subscribe_mouse_release(calls.append)
            return True

        screen = LimitedInputScreen([([PRESS], []), (["quit"], [])])
        loop = urwid.MainLoop(urwid.SolidFill(), screen=screen, unhandled_input=unhandled)
        loop.run()
        self.assertEqual([None], calls)
        self.assertEqual([], loop._mouse_release_subscriptions)

    def test_paused_ends_the_drag_with_none(self) -> None:
        """The drag ends on entry to the block, and a release after it calls nothing."""
        loop, widget = subscribing_loop()
        with loop.start():
            loop.process_input([PRESS])
            with loop.paused():
                self.assertEqual([("dispatch", PRESS), ("drag ended", None)], widget.log)
            loop.process_input([RELEASE])
        self.assertEqual([("dispatch", PRESS), ("drag ended", None), ("dispatch", RELEASE)], widget.log)

    def test_end_mouse_drag_ends_the_drag_with_none(self) -> None:
        """end_mouse_drag() ends the drag while the loop runs on, and a release after it calls nothing."""
        loop, widget = subscribing_loop()
        with loop.start():
            loop.process_input([PRESS])
            loop.end_mouse_drag()
            self.assertEqual([("dispatch", PRESS), ("drag ended", None)], widget.log)
            loop.process_input([RELEASE])
        self.assertEqual([("dispatch", PRESS), ("drag ended", None), ("dispatch", RELEASE)], widget.log)

    def test_the_protected_name_warns_and_ends_the_drag(self) -> None:
        """_end_mouse_drag() warns that it is deprecated and ends the drag as end_mouse_drag() does."""
        loop, widget = subscribing_loop()
        with loop.start():
            loop.process_input([PRESS])
            with self.assertWarnsRegex(DeprecationWarning, "end_mouse_drag"):
                loop._end_mouse_drag()  # pylint: disable=protected-access  # the deprecated name under test
        self.assertEqual([("dispatch", PRESS), ("drag ended", None)], widget.log)

    def test_stop_inside_a_press_dispatch_ends_subscribing(self) -> None:
        results: list[bool] = []

        def unhandled(_key: tuple[str, int, int, int]) -> bool:
            loop.stop()
            results.append(loop.subscribe_mouse_release(lambda _key: None))
            return True

        loop, _widget = subscribing_loop(SubscribingWidget(mouse_return=False), unhandled_input=unhandled)
        loop.start()
        loop.process_input([PRESS])
        self.assertEqual(([False], []), (results, loop._mouse_release_subscriptions))

    def test_method_of_an_object_without_weak_references_is_held_strongly(self) -> None:
        calls: list[tuple[str, int, int, int] | None] = []

        class Slotted:
            __slots__ = ()

            def ended(self, key: tuple[str, int, int, int] | None) -> None:
                calls.append(key)

        try:
            weakref.ref(Slotted())
        except TypeError:
            pass
        else:
            self.skipTest("this interpreter, such as PyPy, weakly references every object")

        def unhandled(key: tuple[str, int, int, int]) -> bool:
            if key[0] == "mouse press":
                self.assertTrue(loop.subscribe_mouse_release(Slotted().ended))
            return True

        loop, _widget = subscribing_loop(SubscribingWidget(mouse_return=False), unhandled_input=unhandled)
        loop.process_input([PRESS, RELEASE])
        self.assertEqual([RELEASE], calls)

    def test_raising_dispatch_or_callback_keeps_the_rest_subscribed(self) -> None:
        """When the release dispatch or a callback raises, the callbacks not called yet wait for the next end."""
        cases = (
            ("release dispatch", ["first", "second"]),
            ("first callback", ["second"]),
        )
        for failing, expected in cases:
            with self.subTest(failing=failing):
                calls: list[str] = []
                fail = [True]

                def first(_key: tuple[str, int, int, int] | None) -> None:
                    if failing == "first callback" and fail and fail.pop():
                        raise ZeroDivisionError
                    calls.append("first")

                def unhandled(key: tuple[str, int, int, int]) -> bool:
                    if key[0] == "mouse press":
                        loop.subscribe_mouse_release(first)
                        loop.subscribe_mouse_release(lambda _key: calls.append("second"))
                    elif failing == "release dispatch" and fail and fail.pop():
                        raise ZeroDivisionError
                    return True

                loop, _widget = subscribing_loop(SubscribingWidget(mouse_return=False), unhandled_input=unhandled)
                loop.process_input([PRESS])
                with self.assertRaises(ZeroDivisionError):
                    loop.process_input([RELEASE])
                self.assertEqual([], calls)
                loop.process_input([RELEASE])
                self.assertEqual(expected, calls)

    def test_input_filter_drop_does_not_end_the_drag(self) -> None:
        loop, widget = subscribing_loop(input_filter=lambda keys, _raw: [k for k in keys if k[0] != "mouse release"])
        with loop.start():
            loop._update([PRESS], [])
            loop._update([RELEASE], [])
            self.assertEqual([("dispatch", PRESS)], widget.log)

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting freeing the listener")
    def test_bound_method_is_held_weakly_and_a_function_strongly(self) -> None:
        calls: list[str] = []

        class Listener:
            def ended(self, _key: tuple[str, int, int, int] | None) -> None:
                calls.append("method")

        listeners = [Listener()]
        ref = weakref.ref(listeners[0])

        def unhandled(key: tuple[str, int, int, int]) -> bool:
            if key[0] == "mouse press":
                loop.subscribe_mouse_release(listeners[0].ended)
                loop.subscribe_mouse_release(lambda _key: calls.append("function"))
            return True

        loop, _widget = subscribing_loop(SubscribingWidget(mouse_return=False), unhandled_input=unhandled)
        loop.process_input([PRESS])
        listeners.clear()
        gc.collect()
        self.assertIsNone(ref())
        loop.process_input([RELEASE])
        self.assertEqual(["function"], calls)
