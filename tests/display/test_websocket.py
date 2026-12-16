"""Tests for the WebSocket display, through a fake transport and a fake event loop."""

from __future__ import annotations

import json
import re
import threading
import typing
import unittest
from unittest import mock

import urwid
from urwid import testing
from urwid.display import multi, websocket

if typing.TYPE_CHECKING:
    from collections.abc import Callable


class FakeTransport:
    """Records what a screen sends and whether it closed the connection."""

    def __init__(self) -> None:
        """Start with nothing sent and the connection open."""
        self.sent: list[str] = []
        self.close_count = 0

    def send(self, text: str) -> None:
        """Record *text* as sent."""
        self.sent.append(text)

    def close(self) -> None:
        """Count one close."""
        self.close_count += 1


class FakeEventLoop:
    """Event loop that runs its alarms and idle callbacks only when the test asks."""

    def __init__(self) -> None:
        """Start with nothing scheduled."""
        self.alarms: dict[int, Callable[[], typing.Any]] = {}
        self.idle: dict[int, Callable[[], typing.Any]] = {}
        self.files: dict[int, Callable[[], typing.Any]] = {}
        self._handle = 0

    def _next(self) -> int:
        self._handle += 1
        return self._handle

    def alarm(self, seconds: float, callback: Callable[[], typing.Any]) -> int:
        """Schedule *callback* for the next :meth:`run_pending`, whatever *seconds* is."""
        handle = self._next()
        self.alarms[handle] = callback
        return handle

    def remove_alarm(self, handle: int) -> bool:
        """Cancel an alarm and return whether it was pending."""
        return self.alarms.pop(handle, None) is not None

    def enter_idle(self, callback: Callable[[], typing.Any]) -> int:
        """Run *callback* at the end of every :meth:`run_pending`."""
        handle = self._next()
        self.idle[handle] = callback
        return handle

    def remove_enter_idle(self, handle: int) -> bool:
        """Remove an idle callback and return whether it was registered."""
        return self.idle.pop(handle, None) is not None

    def watch_file(self, fd: int, callback: Callable[[], typing.Any]) -> int:
        """Record a watch that never fires."""
        handle = self._next()
        self.files[handle] = callback
        return handle

    def remove_watch_file(self, handle: int) -> bool:
        """Remove a watch and return whether it was registered."""
        return self.files.pop(handle, None) is not None

    def run_pending(self) -> None:
        """Run the due alarms, then the idle callbacks, the way an event loop iteration does."""
        alarms, self.alarms = self.alarms, {}
        for callback in alarms.values():
            callback()
        for callback in list(self.idle.values()):
            callback()


def key(name: str) -> str:
    """Return the message the page sends for the key *name*."""
    return json.dumps({"type": "key", "key": name})


def resize(cols: object, rows: object) -> str:
    """Return the message the page sends for a window of *cols* by *rows*."""
    return json.dumps({"type": "resize", "cols": cols, "rows": rows})


def mouse(event: object, button: object = 1, col: object = 0, row: object = 0) -> str:
    """Return the message the page sends for the mouse *event* of *button* at *col*, *row*."""
    return json.dumps({"type": "mouse", "event": event, "button": button, "col": col, "row": row})


class FeedTest(unittest.TestCase):
    """Checking and queueing the messages from the page."""

    def setUp(self) -> None:
        """Create an unstarted screen with the default size."""
        self.transport = FakeTransport()
        self.screen = websocket.Screen(self.transport)

    def test_accepts_the_keys_the_page_script_sends(self) -> None:
        """Every key name the page script can send is queued as it is."""
        # a no-break space (macOS Option+Space) and a private-use character (the Apple logo) are typed keys too
        names = [
            "a",
            "A",
            " ",
            "é",
            "\u00a0",
            "meta \u00a0",
            "\uf8ff",
            "enter",
            "page up",
            "f12",
            "ctrl a",
            "ctrl  ",
            "shift meta ctrl tab",
        ]
        for name in names:
            self.screen.feed(key(name))
        self.assertEqual(names, self.screen._pending)

    def test_resize_sets_the_size_and_queues_a_window_resize(self) -> None:
        """A resize message changes the size and queues the key the main loop redraws on."""
        self.screen.feed(resize(100, 30))
        self.assertEqual((100, 30), self.screen.get_cols_rows())
        self.assertEqual(["window resize"], self.screen._pending)

    def test_resize_is_limited_to_the_maximum_size(self) -> None:
        """A size above the limits is reduced to them."""
        self.screen.feed(resize(10**50, 10**6))
        self.assertEqual((websocket.MAX_COLS, websocket.MAX_ROWS), self.screen.get_cols_rows())

    def test_rejects_invalid_messages(self) -> None:
        """A message outside the protocol raises and changes nothing."""
        invalid = {
            "binary": b'{"type": "key", "key": "a"}',
            "too long": json.dumps({"type": "key", "key": "a", "pad": "x" * websocket.MAX_MESSAGE_LENGTH}),
            "not JSON": "a",
            "NaN": '{"type": "resize", "cols": NaN, "rows": 1}',
            "array": '["key", "a"]',
            "unknown type": json.dumps({"type": "paste", "text": "a"}),
            "extra key": json.dumps({"type": "key", "key": "a", "repeat": 2}),
            "missing key": json.dumps({"type": "key"}),
            "key not a string": json.dumps({"type": "key", "key": 1}),
            "unknown key name": key("rm -rf"),
            "two characters": key("ab"),
            "control character": key("\x1b"),
            "lone surrogate": '{"type": "key", "key": "\\ud800"}',
            "modifier only": key("ctrl "),
            "modifiers out of order": key("ctrl shift a"),
            "empty key": key(""),
            "boolean size": resize(True, 3),
            "zero size": resize(0, 3),
            "negative size": resize(5, -1),
            "fractional size": resize(80.5, 24),
            "string size": resize("80", 24),
            "unknown mouse event": mouse("mouse move"),
            "mouse modifiers out of order": mouse("ctrl shift mouse press"),
            "mouse event without mouse": mouse("press"),
            "mouse button zero": mouse("mouse press", button=0),
            "mouse button too high": mouse("mouse press", button=10),
            "boolean mouse button": mouse("mouse press", button=True),
            "negative mouse column": mouse("mouse press", col=-1),
            "fractional mouse row": mouse("mouse press", row=0.5),
            "mouse extra key": json.dumps(
                {"type": "mouse", "event": "mouse press", "button": 1, "col": 0, "row": 0, "x": 1}
            ),
            "mouse missing row": json.dumps({"type": "mouse", "event": "mouse press", "button": 1, "col": 0}),
            "focus not a boolean": json.dumps({"type": "focus", "focused": 1}),
            "focus extra key": json.dumps({"type": "focus", "focused": True, "x": 1}),
            "unknown color scheme": json.dumps({"type": "color scheme", "scheme": "sepia"}),
            "color scheme missing scheme": json.dumps({"type": "color scheme"}),
            "zero cell width": json.dumps({"type": "cell size", "width": 0, "height": 16}),
            "boolean cell height": json.dumps({"type": "cell size", "width": 8, "height": True}),
            "fractional cell width": json.dumps({"type": "cell size", "width": 7.5, "height": 16}),
            "mouse x without y": json.dumps(
                {"type": "mouse", "event": "mouse press", "button": 1, "col": 0, "row": 0, "x": 1, "z": 2}
            ),
            "negative mouse x": json.dumps(
                {"type": "mouse", "event": "mouse press", "button": 1, "col": 0, "row": 0, "x": -1, "y": 0}
            ),
            "boolean mouse y": json.dumps(
                {"type": "mouse", "event": "mouse press", "button": 1, "col": 0, "row": 0, "x": 0, "y": True}
            ),
        }
        for label, message in invalid.items():
            with self.subTest(label), self.assertRaises(websocket.InvalidMessageError):
                self.screen.feed(message)
        self.assertEqual([], self.screen._pending)
        self.assertEqual((80, 24), self.screen.get_cols_rows())

    def test_focus_and_color_scheme_reports_are_queued_when_asked_for(self) -> None:
        """A screen asked for the reports queues them as the raw display reports them."""
        screen = websocket.Screen(self.transport, focus_reporting=True, color_scheme_reporting=True)
        for message in (
            {"type": "focus", "focused": False},
            {"type": "focus", "focused": True},
            {"type": "color scheme", "scheme": "dark"},
            {"type": "color scheme", "scheme": "light"},
        ):
            screen.feed(json.dumps(message))
        self.assertEqual(
            ["focus out", "focus in", ("color scheme", "dark"), ("color scheme", "light")],
            screen._pending,
        )

    def test_focus_and_color_scheme_reports_are_dropped_by_default(self) -> None:
        """The page sends the reports to every screen, and a screen that did not ask for them drops them."""
        self.screen.feed(json.dumps({"type": "focus", "focused": True}))
        self.screen.feed(json.dumps({"type": "color scheme", "scheme": "dark"}))
        self.assertEqual([], self.screen._pending)

    def test_cell_size_is_the_last_one_the_page_reported(self) -> None:
        """The cell size is unknown until the page reports it, and follows each report without a window resize."""
        self.assertIsNone(self.screen.cell_size)
        self.screen.feed(json.dumps({"type": "cell size", "width": 8, "height": 17}))
        self.screen.feed(json.dumps({"type": "cell size", "width": 10, "height": 21}))
        self.assertEqual((10, 21), self.screen.cell_size)
        self.assertEqual([], self.screen._pending)

    def test_mouse_pixel_offset_reaches_the_main_loop_with_mouse_pixels(self) -> None:
        """With mouse_pixels the offset is on the event; without it, or without an offset, the event is a 4-tuple."""
        with_offset = json.dumps(
            {"type": "mouse", "event": "mouse press", "button": 1, "col": 3, "row": 2, "x": 4, "y": 7}
        )
        for mouse_pixels, message, pixel_offset in (
            (True, with_offset, (4, 7)),
            (True, mouse("mouse press", col=3, row=2), None),
            (False, with_offset, None),
        ):
            with self.subTest(mouse_pixels=mouse_pixels, message=message):
                screen = websocket.Screen(self.transport, mouse_pixels=mouse_pixels)
                screen.set_mouse_tracking()
                screen.feed(message)
                (event,) = screen._pending
                self.assertEqual(("mouse press", 1, 3, 2), event)
                self.assertEqual(pixel_offset, getattr(event, "pixel_offset", None))

    def test_mouse_pixel_offset_stays_inside_the_reported_cell(self) -> None:
        """An offset beyond the cell size the page reported is moved to the cell's last pixel."""
        screen = websocket.Screen(self.transport, mouse_pixels=True)
        screen.set_mouse_tracking()
        screen.feed(json.dumps({"type": "cell size", "width": 8, "height": 16}))
        screen.feed(
            json.dumps({"type": "mouse", "event": "mouse press", "button": 1, "col": 0, "row": 0, "x": 100, "y": 5})
        )
        (event,) = screen._pending
        self.assertEqual((7, 5), event.pixel_offset)

    def test_mouse_events_are_queued_while_tracking(self) -> None:
        """Every mouse event the page script can send reaches the main loop as urwid's mouse tuple."""
        self.screen.set_mouse_tracking()
        messages = [
            ("mouse press", 1, 0, 0),
            ("mouse drag", 1, 5, 2),
            ("mouse release", 1, 79, 23),
            ("shift meta ctrl mouse press", 3, 10, 1),
            ("meta mouse press", 4, 2, 2),
            ("mouse press", 9, 3, 3),
        ]
        for message in messages:
            self.screen.feed(mouse(*message))
        self.assertEqual(messages, self.screen._pending)

    def test_mouse_position_outside_the_screen_is_moved_to_its_edge(self) -> None:
        """A drag or release past the right or bottom edge is reported at that edge."""
        self.screen.set_mouse_tracking()
        self.screen.feed(mouse("mouse drag", col=10**30, row=24))
        self.assertEqual([("mouse drag", 1, 79, 23)], self.screen._pending)

    def test_mouse_events_are_dropped_without_tracking(self) -> None:
        """Valid mouse messages are dropped until the main loop asks for mouse input, and after it stops asking."""
        self.screen.feed(mouse("mouse press"))
        self.assertEqual([], self.screen._pending)

        self.screen.set_mouse_tracking()
        self.screen.set_mouse_tracking(False)
        self.screen.feed(mouse("mouse release"))
        self.assertEqual([], self.screen._pending)

    def test_drag_replaces_a_waiting_drag_of_the_same_button(self) -> None:
        """Only the newest position of a drag waits for the main loop; other input keeps its place."""
        self.screen.set_mouse_tracking()
        self.screen.feed(mouse("mouse press", col=1))
        self.screen.feed(mouse("mouse drag", col=2))
        self.screen.feed(mouse("mouse drag", col=3))
        self.screen.feed(mouse("mouse drag", button=3, col=4))
        self.screen.feed(mouse("shift mouse drag", button=3, col=5))
        self.assertEqual(
            [
                ("mouse press", 1, 1, 0),
                ("mouse drag", 1, 3, 0),
                ("mouse drag", 3, 4, 0),
                ("shift mouse drag", 3, 5, 0),
            ],
            self.screen._pending,
        )

    def test_wheel_is_dropped_when_the_pending_limit_is_reached(self) -> None:
        """A fast wheel does not end the session, but a flood of other input still does."""
        self.screen.set_mouse_tracking()
        for _ in range(websocket.MAX_PENDING_INPUT):
            self.screen.feed(mouse("mouse press", button=5))
        self.screen.feed(mouse("mouse press", button=4))
        self.assertEqual([("mouse press", 5, 0, 0)] * websocket.MAX_PENDING_INPUT, self.screen._pending)
        with self.assertRaises(websocket.InvalidMessageError):
            self.screen.feed(mouse("mouse press", button=1))

    def test_input_is_delivered_in_batches_ending_at_each_resize(self) -> None:
        """The main loop lays out input after a resize at the new size, since a batch ends at the resize."""
        event_loop = FakeEventLoop()
        batches: list[list[str | tuple[str, int, int, int]]] = []
        self.screen.hook_event_loop(event_loop, lambda keys, _raw: batches.append(keys))
        self.screen.feed(key("a"))
        self.screen.feed(resize(100, 30))
        self.screen.feed(key("b"))
        self.screen.feed(resize(90, 30))
        event_loop.run_pending()
        self.assertEqual([["a", "window resize"], ["b", "window resize"]], batches)

    def test_adjacent_resizes_are_one_at_the_newer_size(self) -> None:
        """Merge a resize into the one before it while the main loop has not been handed that one.

        Input between them keeps both.
        """
        event_loop = FakeEventLoop()
        batches: list[tuple[list[str | tuple[str, int, int, int]], tuple[int, int]]] = []
        self.screen.hook_event_loop(event_loop, lambda keys, _raw: batches.append((keys, self.screen.get_cols_rows())))
        self.screen.feed(resize(100, 40))
        self.screen.feed(resize(90, 30))
        self.screen.feed(key("a"))
        self.screen.feed(resize(70, 20))
        self.screen.feed(resize(60, 20))
        event_loop.run_pending()
        self.assertEqual([(["window resize"], (80, 24)), (["a", "window resize"], (90, 30))], batches)
        self.assertEqual((60, 20), self.screen.get_cols_rows())

    def test_each_batch_is_laid_out_at_the_size_it_arrived_at(self) -> None:
        """Input that arrived between two resizes is handed over while the screen reports the size between them."""
        event_loop = FakeEventLoop()
        batches: list[tuple[list[str | tuple[str, int, int, int]], tuple[int, int]]] = []
        self.screen.hook_event_loop(event_loop, lambda keys, _raw: batches.append((keys, self.screen.get_cols_rows())))
        self.screen.set_mouse_tracking()
        self.screen.feed(resize(100, 40))
        self.screen.feed(mouse("mouse press", col=90, row=30))
        self.screen.feed(resize(50, 20))
        self.assertEqual((50, 20), self.screen.get_cols_rows())
        event_loop.run_pending()
        self.assertEqual(
            [
                (["window resize"], (80, 24)),
                ([("mouse press", 1, 90, 30), "window resize"], (100, 40)),
            ],
            batches,
        )
        self.assertEqual((50, 20), self.screen.get_cols_rows())

    def test_input_after_an_unhook_waits_for_the_next_hook(self) -> None:
        """A handler that unhooks the screen keeps the batches not handed over yet for the next hook."""
        event_loop = FakeEventLoop()
        first: list[list[str | tuple[str, int, int, int]]] = []
        second: list[list[str | tuple[str, int, int, int]]] = []

        def unhook_on_input(keys: list[str | tuple[str, int, int, int]], _raw: list[int]) -> None:
            first.append(keys)
            self.screen.unhook_event_loop(event_loop)

        self.screen.hook_event_loop(event_loop, unhook_on_input)
        self.screen.feed(key("a"))
        self.screen.feed(resize(100, 30))
        self.screen.feed(key("b"))
        event_loop.run_pending()
        self.screen.hook_event_loop(event_loop, lambda keys, _raw: second.append(keys))
        event_loop.run_pending()
        self.assertEqual([["a", "window resize"]], first)
        self.assertEqual([["b"]], second)

    def test_rejects_input_beyond_the_pending_limit(self) -> None:
        """A page that floods the screen with input is refused."""
        for _ in range(websocket.MAX_PENDING_INPUT):
            self.screen.feed(key("a"))
        with self.assertRaises(websocket.InvalidMessageError):
            self.screen.feed(key("a"))

    def test_ignores_messages_after_close(self) -> None:
        """A closed session takes no input and closes its transport once."""
        self.screen.close()
        self.screen.close()
        self.screen.feed("not even JSON")
        self.assertEqual([], self.screen._pending)
        self.assertEqual(1, self.transport.close_count)
        self.assertTrue(self.screen.closed)

    def test_size_given_to_the_constructor_must_be_positive(self) -> None:
        """The initial size and the largest size are checked."""
        for label, options in {"cols": {"cols": 0}, "max_cols": {"max_cols": 0}, "max_rows": {"max_rows": -1}}.items():
            with self.subTest(label), self.assertRaises(ValueError):
                websocket.Screen(self.transport, **options)

    def test_largest_size_can_be_set_for_a_tall_or_wide_screen(self) -> None:
        """A screen built with its own largest size limits the initial size, resizes and mouse positions to it."""
        screen = websocket.Screen(FakeTransport(), cols=80, rows=24, max_cols=40, max_rows=400)
        self.assertEqual((40, 24), screen.get_cols_rows())
        screen.feed(resize(500, 300))
        self.assertEqual((40, 300), screen.get_cols_rows())
        screen.set_mouse_tracking()
        screen.feed(mouse("mouse drag", col=60, row=350))
        self.assertEqual(["window resize", ("mouse drag", 1, 39, 299)], screen._pending)


class DrawTest(unittest.TestCase):
    """The rows sent to the page."""

    def setUp(self) -> None:
        """Start a screen of 5 by 2 characters."""
        self.transport = FakeTransport()
        self.screen = websocket.Screen(self.transport, cols=5, rows=2)
        self.screen.register_palette_entry("link", "light blue", "black")
        self.screen.start()
        self.addCleanup(self.screen.stop)

    def test_sends_rows_then_references_to_unchanged_rows(self) -> None:
        """An unchanged row is sent as a reference to the row the page shows."""
        canvas = urwid.Text("ab\ncd").render((5,))
        self.screen.draw_screen((5, 2), canvas)
        self.screen.draw_screen((5, 2), canvas)
        style = "color:#000000;background-color:#e5e5e5"
        self.assertEqual(
            [f"{style}\x01ab   \n\n{style}\x01cd   \n\n", "<0\n<1\n"],
            self.transport.sent,
        )

    def test_clear_and_restart_send_every_row_again(self) -> None:
        """clear() and a restart make the next draw send every row."""
        canvas = urwid.Text("ab").render((5,))
        self.screen.draw_screen((5, 1), canvas)
        self.screen.clear()
        self.screen.draw_screen((5, 1), canvas)
        self.screen.stop()
        self.screen.start()
        self.screen.draw_screen((5, 1), canvas)
        self.assertEqual(3, len(self.transport.sent))
        self.assertEqual(1, len(set(self.transport.sent)))
        self.assertNotIn("<", self.transport.sent[0])

    def test_link_with_an_unsafe_scheme_is_sent_as_text(self) -> None:
        """Only a link with a scheme a browser may follow reaches the page."""
        unsafe = urwid.AttrSpec("default", "default", hyperlink=urwid.Hyperlink("javascript:alert(1)"))
        safe = urwid.AttrSpec("default", "default", hyperlink=urwid.Hyperlink("https://urwid.org"))
        canvas = urwid.Text([(unsafe, "x"), (safe, "y")]).render((5,))
        self.screen.draw_screen((5, 1), canvas)
        self.assertNotIn("javascript", self.transport.sent[0])
        self.assertIn("\x01https://urwid.org\x01y", self.transport.sent[0])

    def test_control_characters_do_not_reach_the_page(self) -> None:
        """A control character in a canvas cannot forge a field separator."""
        # a canvas, since a Text widget already leaves control characters out
        self.screen.draw_screen((5, 1), urwid.TextCanvas([b"a\x01b  "]))
        self.assertIn("\x01a?b", self.transport.sent[0])
        self.assertEqual(1, self.transport.sent[0].count("\x01"))

    def test_draws_nothing_after_close(self) -> None:
        """A closed session sends nothing."""
        self.screen.close()
        self.screen.draw_screen((5, 1), urwid.Text("ab").render((5,)))
        self.screen.set_title("x")
        self.assertEqual([], self.transport.sent)

    def test_cursor_is_drawn_in_the_canvas_shape_or_the_screen_default(self) -> None:
        """The canvas shape wins, the screen's shape is the default, and a new shape sends the row again."""
        canvas = urwid.CompositeCanvas(urwid.Text("ab").render((5,)))
        canvas.cursor = (1, 0)
        self.screen.draw_screen((5, 1), canvas)
        self.screen.set_cursor_shape("bar")
        self.screen.draw_screen((5, 1), canvas)
        canvas.cursor_shape = "underline"
        self.screen.draw_screen((5, 1), canvas)
        self.screen.draw_screen((5, 1), canvas)
        block, bar, underline, unchanged = self.transport.sent
        self.assertNotIn("box-shadow", block)
        self.assertIn("box-shadow:inset 2px 0 ", bar)
        self.assertIn("box-shadow:inset 0 -2px ", underline)
        self.assertEqual("<0\n", unchanged)

    def test_set_cursor_shape_rejects_an_unknown_shape(self) -> None:
        """Only the canvas cursor shapes are accepted."""
        with self.assertRaises(ValueError):
            self.screen.set_cursor_shape("beam")  # type: ignore[arg-type]


class FlowControlTest(unittest.TestCase):
    """pause_writing() and resume_writing(), which an adapter calls as its unwritten messages rise and fall."""

    def setUp(self) -> None:
        """Start a screen of 5 by 2 characters."""
        self.transport = FakeTransport()
        self.screen = websocket.Screen(self.transport, cols=5, rows=2)
        self.screen.start()
        self.addCleanup(self.screen.stop)

    def test_one_frame_at_the_resume_for_the_frames_drawn_while_paused(self) -> None:
        """Send at the resume the frame of a screen that drew only the first and the last frame.

        Nothing is sent while paused.
        """
        first, last = urwid.Text("ab\ncd").render((5,)), urwid.Text("ab\nxy").render((5,))
        self.screen.draw_screen((5, 2), first)
        self.screen.pause_writing()
        for text in ("12\n34", "56\n78", "ab\n00"):
            self.screen.draw_screen((5, 2), urwid.Text(text).render((5,)))
        self.screen.draw_screen((5, 2), last)
        self.assertEqual(1, len(self.transport.sent))

        self.screen.resume_writing()

        unpaused = FakeTransport()
        reference = websocket.Screen(unpaused, cols=5, rows=2)
        with reference.start():
            reference.draw_screen((5, 2), first)
            reference.draw_screen((5, 2), last)
        self.assertEqual(unpaused.sent, self.transport.sent)
        self.assertTrue(self.transport.sent[1].startswith("<0\n"))

    def test_calls_in_a_row(self) -> None:
        """A second pause or resume in a row changes nothing, and a draw after the resume is sent at once."""
        self.screen.pause_writing()
        self.screen.pause_writing()
        self.screen.draw_screen((5, 2), urwid.Text("ab\ncd").render((5,)))
        self.screen.resume_writing()
        self.assertEqual(1, len(self.transport.sent))
        # a second resume finds nothing kept, and a second pause before it left the screen paused only once
        self.screen.resume_writing()
        self.assertEqual(1, len(self.transport.sent))

        self.screen.draw_screen((5, 2), urwid.Text("ef\ngh").render((5,)))
        self.assertEqual(2, len(self.transport.sent))

    def test_a_paused_draw_checks_the_rows(self) -> None:
        """A canvas without the rows of its size fails at the draw that gives it, as when the screen sends."""
        self.screen.pause_writing()
        with self.assertRaises(ValueError):
            self.screen.draw_screen((5, 3), urwid.Text("ab\ncd").render((5,)))

    def test_resize_and_clear_while_paused(self) -> None:
        """Send at the resume the newest frame in full, after a resize or a clear()."""
        for name in ("resize", "clear"):
            with self.subTest(name):
                self.transport.sent.clear()
                self.screen.clear()
                self.screen.draw_screen((5, 2), urwid.Text("ab\ncd").render((5,)))
                self.screen.pause_writing()
                if name == "clear":
                    self.screen.clear()
                    self.screen.draw_screen((5, 2), urwid.Text("ab\ncd").render((5,)))
                else:
                    self.screen.draw_screen((5, 1), urwid.Text("ab").render((5,)))
                    self.screen.draw_screen((7, 2), urwid.Text("ab\ncd").render((7,)))
                self.screen.resume_writing()

                resumed = self.transport.sent[-1]
                self.assertNotIn("<", resumed)
                self.assertEqual(2, resumed.count("\n\n"))
                self.assertIn("\x01ab     \n" if name == "resize" else "\x01ab   \n", resumed)

    def test_stop_close_and_restart_while_paused(self) -> None:
        """Drop the kept frame at a stop or a close, and stay paused through a restart."""
        for name in ("stop", "close", "restart", "restart without a draw"):
            with self.subTest(name):
                transport = FakeTransport()
                screen = websocket.Screen(transport, cols=5, rows=2)
                screen.start()
                self.addCleanup(screen.stop)
                screen.pause_writing()
                screen.draw_screen((5, 2), urwid.Text("ab\ncd").render((5,)))
                screen.set_title("held")
                if name == "close":
                    screen.close()
                else:
                    screen.stop()
                if name.startswith("restart"):
                    screen.start()
                if name == "restart":
                    screen.draw_screen((5, 2), urwid.Text("ef\ngh").render((5,)))
                    self.assertEqual([], transport.sent)
                screen.resume_writing()

                frames = [text for text in transport.sent if not text.startswith("{")]
                self.assertEqual(1 if name == "restart" else 0, len(frames))
                self.assertTrue(all("ef" in frame for frame in frames))
                if name in {"stop", "close"}:
                    # neither the kept frame nor the title held for the resume reaches a page that is gone
                    self.assertEqual([], transport.sent)

    def test_title_and_progress_wait_for_the_resume(self) -> None:
        """Send the title and the progress set while paused once at the resume, before the frame.

        A bell is sent while paused.
        """
        self.screen.pause_writing()
        self.screen.set_title("one")
        self.screen.set_title("two")
        self.screen.set_progress("normal", percent=10)
        self.screen.set_progress("normal", percent=50)
        self.screen.bell()
        self.screen.draw_screen((5, 2), urwid.Text("ab\ncd").render((5,)))
        self.assertEqual(['{"type": "bell"}'], self.transport.sent)

        self.screen.resume_writing()

        self.assertEqual(
            [
                {"type": "bell"},
                {"type": "title", "title": "two"},
                {"type": "progress", "state": "normal", "percent": 50},
            ],
            [json.loads(text) for text in self.transport.sent[:3]],
        )
        self.assertEqual(4, len(self.transport.sent))
        self.assertFalse(self.transport.sent[3].startswith("{"))

    def test_a_paused_page_under_a_multi_screen(self) -> None:
        """The other screens of a multi-screen are drawn at every frame while one page is paused."""
        page = websocket.Screen(FakeTransport(), cols=5, rows=2)
        other = testing.ScriptedScreen(size=(5, 2), inputs=None)
        screen = multi.Screen()
        screen.attach(page)
        screen.attach(other)
        with screen.start():
            page.pause_writing()
            for text in ("ab\ncd", "ef\ngh"):
                screen.draw_screen((5, 2), urwid.Text(text).render((5,)))
            self.assertEqual(["ef   ", "gh   "], other.last_text)
            self.assertEqual(2, other.draw_count)


class TitleTest(unittest.TestCase):
    """The title the page shows."""

    def setUp(self) -> None:
        """Create an unstarted screen."""
        self.transport = FakeTransport()
        self.screen = websocket.Screen(self.transport)

    def sent_titles(self) -> list[str | None]:
        """Return the titles the screen asked the page for, in order."""
        return [json.loads(text)["title"] for text in self.transport.sent if text.startswith("{")]

    def test_title_set_before_start_is_shown_at_start(self) -> None:
        """A title waits for the start, and the stop sends nothing, since the connection may be closed by then."""
        self.screen.set_title("<b>tab</b>")
        self.assertEqual([], self.transport.sent)
        self.screen.start()
        self.screen.stop()
        self.assertEqual(['{"type": "title", "title": "<b>tab</b>"}'], self.transport.sent)

    def test_title_set_while_running_is_shown_at_once(self) -> None:
        """A change while the screen runs reaches the page, and None gives the page its own title back."""
        self.screen.start()
        self.screen.set_title("a")
        self.screen.set_title(None)
        self.screen.stop()
        self.assertEqual(["a", None], self.sent_titles())

    def test_no_title_is_sent_without_one(self) -> None:
        """A screen that never set a title sends no title message."""
        self.screen.start()
        self.screen.stop()
        self.assertEqual([], self.transport.sent)


class CommandTest(unittest.TestCase):
    """The bell, notifications, the clipboard and the progress, which the screen asks the page for."""

    def setUp(self) -> None:
        """Create an unstarted screen."""
        self.transport = FakeTransport()
        self.screen = websocket.Screen(self.transport)

    def sent(self) -> list[dict[str, object]]:
        """Return the commands the screen sent to the page, in order."""
        return [json.loads(text) for text in self.transport.sent if text.startswith("{")]

    def test_bell_notify_and_clipboard_need_a_running_screen(self) -> None:
        """Each raises before the start, as on the raw display, and is sent while the screen runs."""
        calls = (
            (self.screen.bell, (), {"type": "bell"}),
            (self.screen.notify, ("Build", "done"), {"type": "notify", "title": "Build", "body": "done"}),
            (self.screen.copy_to_clipboard, ("a\nb",), {"type": "clipboard", "text": "a\nb"}),
        )
        for method, args, _command in calls:
            with self.subTest(method.__name__), self.assertRaises(RuntimeError):
                method(*args)
        self.screen.start()
        for method, args, _command in calls:
            method(*args)
        self.assertEqual([command for _method, _args, command in calls], self.sent())

    def test_notify_has_an_empty_body_by_default(self) -> None:
        """A notification with a title only sends an empty body."""
        self.screen.start()
        self.screen.notify("Done")
        self.assertEqual([{"type": "notify", "title": "Done", "body": ""}], self.sent())

    def test_progress_set_before_start_is_shown_at_start(self) -> None:
        """A progress waits for the start; changes while running are sent at once, None removes it."""
        self.screen.set_progress("normal", percent=40)
        self.assertEqual([], self.transport.sent)
        self.screen.start()
        self.screen.set_progress("indeterminate", percent=70)
        self.screen.set_progress(None)
        self.screen.stop()
        self.assertEqual(
            [
                {"type": "progress", "state": "normal", "percent": 40},
                {"type": "progress", "state": "indeterminate", "percent": 0},
                {"type": "progress", "state": None, "percent": 0},
            ],
            self.sent(),
        )

    def test_restart_removes_what_was_removed_while_stopped(self) -> None:
        """A title and a progress removed while the screen was stopped are removed on the page at the next start."""
        self.screen.start()
        self.screen.set_title("a")
        self.screen.set_progress("normal", percent=50)
        self.screen.stop()
        self.screen.set_title(None)
        self.screen.set_progress(None)
        self.screen.start()
        self.screen.stop()
        self.screen.start()
        self.assertEqual(
            [
                {"type": "title", "title": "a"},
                {"type": "progress", "state": "normal", "percent": 50},
                {"type": "title", "title": None},
                {"type": "progress", "state": None, "percent": 0},
            ],
            self.sent(),
        )

    def test_progress_arguments_are_checked(self) -> None:
        """A wrong state or percent raises as on the raw display, and nothing is sent."""
        self.screen.start()
        for args, kwargs, error in (
            (("busy",), {}, ValueError),
            (("normal",), {"percent": 101}, ValueError),
            (("error",), {"percent": -1}, ValueError),
            (("paused",), {"percent": 0.5}, TypeError),
        ):
            with self.subTest(args=args, kwargs=kwargs), self.assertRaises(error):
                self.screen.set_progress(*args, **kwargs)
        self.assertEqual([], self.transport.sent)

    def test_commands_are_not_sent_after_close(self) -> None:
        """A closed session sends nothing to the page."""
        self.screen.start()
        self.screen.close()
        self.screen.bell()
        self.screen.notify("x")
        self.screen.copy_to_clipboard("x")
        self.screen.set_progress("normal", percent=1)
        self.assertEqual([], self.transport.sent)


class SessionsTest(unittest.TestCase):
    """Several sessions, each a screen and a main loop, on one event loop."""

    def setUp(self) -> None:
        """Start two sessions with an Edit each, each closing on an error of its own, and draw them once."""
        self.event_loop = FakeEventLoop()
        self.sessions: list[tuple[FakeTransport, websocket.Screen, urwid.Edit, urwid.MainLoop]] = []
        self.errors: list[tuple[int, Exception]] = []
        for number in range(2):
            transport = FakeTransport()
            screen = websocket.Screen(transport, cols=20, rows=1)
            edit = urwid.Edit()

            def on_error(exc: Exception, number: int = number, screen: websocket.Screen = screen) -> None:
                self.errors.append((number, exc))
                screen.close()

            guarded = urwid.GuardedEventLoop(self.event_loop, on_error)
            loop = urwid.MainLoop(urwid.Filler(edit), screen=screen, event_loop=guarded)
            loop.start()
            self.addCleanup(loop.stop)
            self.sessions.append((transport, screen, edit, loop))
        self.event_loop.run_pending()

    def test_input_reaches_only_its_own_session(self) -> None:
        """Keys fed to one screen reach only that session's widgets."""
        first_transport, first_screen, first_edit, _ = self.sessions[0]
        second_transport, _, second_edit, _ = self.sessions[1]
        first_transport.sent.clear()
        second_transport.sent.clear()

        first_screen.feed(key("h"))
        first_screen.feed(key("i"))
        self.event_loop.run_pending()

        self.assertEqual("hi", first_edit.edit_text)
        self.assertEqual("", second_edit.edit_text)
        self.assertEqual(1, len(first_transport.sent))
        self.assertIn("hi", first_transport.sent[0])
        # the second session's rows are unchanged, so its redraw only refers to them
        self.assertEqual(["<0\n"], second_transport.sent)

    def test_mouse_press_reaches_the_widget_under_it(self) -> None:
        """The main loop turns mouse tracking on, and a click places the cursor of the Edit under it."""
        _, screen, edit, _ = self.sessions[0]
        screen.feed(key("h"))
        screen.feed(key("i"))
        self.event_loop.run_pending()
        screen.feed(mouse("mouse press", col=0, row=0))
        self.event_loop.run_pending()
        self.assertEqual(0, edit.edit_pos)

    def test_resize_redraws_at_the_new_size(self) -> None:
        """A resize message makes the main loop redraw at the new size."""
        transport, screen, _, _ = self.sessions[0]
        transport.sent.clear()
        screen.feed(resize(10, 3))
        self.event_loop.run_pending()
        self.assertEqual(3, transport.sent[-1].count("\n\n"))

    def test_exit_main_loop_closes_only_its_own_session(self) -> None:
        """ExitMainLoop from an input handler closes its own session, and the other one goes on."""
        first_transport, first_screen, _, first_loop = self.sessions[0]
        second_transport, second_screen, _, _ = self.sessions[1]

        def quit_on_q(pressed: str | tuple[str, int, int, int]) -> None:
            if pressed == "esc":
                raise urwid.ExitMainLoop

        first_loop._unhandled_input = quit_on_q
        first_screen.feed(key("esc"))
        self.event_loop.run_pending()

        self.assertEqual(1, first_transport.close_count)
        self.assertTrue(first_screen.closed)
        self.assertEqual(0, second_transport.close_count)
        second_screen.feed(key("x"))
        self.event_loop.run_pending()
        self.assertIn("x", second_transport.sent[-1])

    def test_exit_main_loop_from_an_alarm_closes_only_its_own_session(self) -> None:
        """ExitMainLoop raised by one application's alarm closes that session, and the other one goes on.

        MainLoop logs any other exception from an alarm itself, so ExitMainLoop is the one that reaches the loop.
        """
        first_transport, first_screen, _, first_loop = self.sessions[0]
        second_transport, second_screen, second_edit, _ = self.sessions[1]

        def stop(_loop: urwid.MainLoop, _data: object) -> None:
            raise urwid.ExitMainLoop

        first_loop.set_alarm_in(1, stop)
        self.event_loop.run_pending()

        self.assertEqual([0], [number for number, _error in self.errors])
        self.assertIsInstance(self.errors[0][1], urwid.ExitMainLoop)
        self.assertEqual(1, first_transport.close_count)
        self.assertTrue(first_screen.closed)
        self.assertFalse(second_screen.closed)
        second_screen.feed(key("y"))
        self.event_loop.run_pending()
        self.assertEqual("y", second_edit.edit_text)
        self.assertIn("y", second_transport.sent[-1])

    def test_render_error_closes_only_its_own_session(self) -> None:
        """An exception while one application redraws closes that session, and the other one still redraws."""
        _, first_screen, _, first_loop = self.sessions[0]
        second_transport, second_screen, _, _ = self.sessions[1]
        first_loop.widget = urwid.Filler(urwid.Text("x"))
        error = RuntimeError("render")
        with mock.patch.object(urwid.Text, "render", side_effect=error):
            first_screen.feed(key("a"))
            second_screen.feed(key("b"))
            self.event_loop.run_pending()

        self.assertEqual(0, self.errors[0][0])
        self.assertIs(error, self.errors[0][1])
        self.assertTrue(first_screen.closed)
        self.assertFalse(second_screen.closed)
        self.assertIn("b", second_transport.sent[-1])

    def test_input_waits_while_the_screen_is_unhooked(self) -> None:
        """Input fed while the main loop is stopped is handled once it starts again."""
        _transport, screen, edit, loop = self.sessions[0]
        loop.stop()
        screen.feed(key("z"))
        self.event_loop.run_pending()
        self.assertEqual("", edit.edit_text)

        loop.start()
        self.event_loop.run_pending()
        self.assertEqual("z", edit.edit_text)


class SharedSelectLoopTest(unittest.TestCase):
    """Two guarded sessions on one real event loop, where call_from_thread wakes the loop through a socket."""

    def test_exit_main_loop_from_call_from_thread_closes_only_its_own_session(self) -> None:
        """ExitMainLoop raised by a call from another thread reaches the session's handler, and the loop goes on."""
        event_loop = urwid.SelectEventLoop()
        errors: list[tuple[int, str]] = []
        screens: list[websocket.Screen] = []
        loops: list[urwid.MainLoop] = []
        for number in range(2):
            screen = websocket.Screen(FakeTransport(), cols=20, rows=1)

            def on_error(exc: Exception, number: int = number, screen: websocket.Screen = screen) -> None:
                errors.append((number, type(exc).__name__))
                screen.close()

            loop = urwid.MainLoop(
                urwid.Filler(urwid.Text("")),
                screen=screen,
                event_loop=urwid.GuardedEventLoop(event_loop, on_error),
            )
            loop.start()
            self.addCleanup(loop.stop)
            screens.append(screen)
            loops.append(loop)

        ran: list[int] = []

        def stop_session() -> None:
            ran.append(0)
            raise urwid.ExitMainLoop

        def from_thread() -> None:
            loops[0].call_from_thread(stop_session)
            loops[1].call_from_thread(ran.append, 1)

        def end_run() -> None:
            raise urwid.ExitMainLoop

        thread = threading.Thread(target=from_thread)
        thread.start()
        thread.join(timeout=5)
        # registered on the unguarded loop, so it ends the run; it also ends the test if a call never arrives
        event_loop.alarm(0.2, end_run)
        event_loop.run()

        self.assertEqual([0, 1], sorted(ran))
        self.assertEqual([(0, "ExitMainLoop")], errors)
        self.assertTrue(screens[0].closed)
        self.assertFalse(screens[1].closed)


class PageTest(unittest.TestCase):
    """The page and the files it loads."""

    def test_page_escapes_its_arguments_and_has_no_inline_code(self) -> None:
        """The page escapes the title and the WebSocket path and carries no inline script or style."""
        page = websocket.html_page('<script>"', '"><script>')
        self.assertNotIn("<script>", page.replace("<script src=", ""))
        self.assertNotIn("style=", page)
        self.assertIsNone(re.search(r"\son\w+\s*=", page, re.IGNORECASE))
        self.assertIn("&lt;script&gt;&quot;", page)

    def test_page_carries_the_size_limits(self) -> None:
        """The page fits its screen area to the largest size the screen uses."""
        page = websocket.html_page("t", "ws")
        self.assertIn(f'data-max-cols="{websocket.MAX_COLS}"', page)
        self.assertIn(f'data-max-rows="{websocket.MAX_ROWS}"', page)
        page = websocket.html_page("t", "ws", max_cols=40, max_rows=400)
        self.assertIn('data-max-cols="40" data-max-rows="400"', page)
        with self.assertRaises(ValueError):
            websocket.html_page("t", "ws", max_cols=0)

    def test_page_loads_exactly_the_static_files(self) -> None:
        """The page names every static file, and every static file exists."""
        page = websocket.html_page("t", "ws")
        for name, static in websocket.STATIC_FILES.items():
            with self.subTest(name):
                self.assertIn(f'"{name}"', page)
                self.assertTrue(static.read())

    def test_page_script_has_no_dynamic_code(self) -> None:
        """The page script builds no code or markup from strings."""
        for name in ("web_common.js", "websocket.js"):
            source = websocket.STATIC_FILES[name].read().decode("utf-8")
            for construct in ("eval(", "innerHTML", "outerHTML", "document.write", "new Function", "setAttribute("):
                with self.subTest(name=name, construct=construct):
                    self.assertNotIn(construct, source)
