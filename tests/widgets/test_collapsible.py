"""Tests for :class:`urwid.Collapsible` and :class:`urwid.CollapsibleTitle`."""

from __future__ import annotations

import sys
import typing
import unittest
import warnings
import weakref

import urwid
from tests.util import FocusHeightWidget, assert_redraws_after_child_change, collect_and_count_alive
from urwid import util
from urwid.testing import check_sizing, click, press, render_text

TRIANGLES = (urwid.CollapsibleTitle.Symbols.TRIANGLE_RIGHT, urwid.CollapsibleTitle.Symbols.TRIANGLE_DOWN)


class RecordingTitle(urwid.Text):
    """Text that records the focus flag it is measured and rendered with, and every key and click it gets."""

    def __init__(self, markup: str, *, selectable: bool = False) -> None:
        """Build the text with empty records."""
        super().__init__(markup)
        self._is_selectable = selectable
        #: ``(method name, focus)`` per call of :meth:`rows` and :meth:`render`.
        self.flags: list[tuple[str, bool]] = []
        #: Every key and mouse event received.
        self.received: list[object] = []

    def selectable(self) -> bool:
        """Return the selectability given at construction."""
        return self._is_selectable

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Record the focus flag."""
        self.flags.append(("rows", focus))
        return super().rows(size, focus)

    def render(self, size: tuple[int] | tuple[()], focus: bool = False) -> urwid.TextCanvas:
        """Record the focus flag and render with a cursor in focus, which the title row must hide."""
        self.flags.append(("render", focus))
        canvas = urwid.CompositeCanvas(super().render(size, focus))
        if focus:
            canvas.cursor = (size[0] - 1, 0)
        return canvas

    def keypress(self, size: tuple[int], key: str) -> str:
        """Record the key."""
        self.received.append(key)
        return key

    def mouse_event(self, *args: object) -> bool:
        """Record the event."""
        self.received.append(args)
        return True


class RecordingEdit(urwid.Edit):
    """Edit that records every key and mouse event it gets."""

    def __init__(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Build the edit with an empty record."""
        super().__init__(*args, **kwargs)
        self.received: list[object] = []

    def keypress(self, size: tuple[int], key: str) -> str | None:
        """Record the key and pass it on."""
        self.received.append(key)
        return super().keypress(size, key)

    def mouse_event(self, size: tuple[int], event: str, button: int, col: int, row: int, focus: bool) -> bool:
        """Record the event and pass it on."""
        self.received.append((event, row))
        return bool(super().mouse_event(size, event, button, col, row, focus))


def record(widget: urwid.Widget) -> list[tuple[str, object, bool, bool, str | None]]:
    """Return the list both signals of *widget* append to.

    Each entry is the signal name, the receiver, the value sent, the state seen in the handler,
    and the focus position seen in the handler for a :class:`urwid.Collapsible`.
    """
    seen: list[tuple[str, object, bool, bool, str | None]] = []

    def handler(name: str) -> typing.Callable[[urwid.Widget, bool], None]:
        def on_signal(receiver: urwid.Widget, value: bool) -> None:
            position = receiver.focus_position if isinstance(receiver, urwid.Collapsible) else None
            seen.append((name, receiver, value, receiver.expanded, position))  # type: ignore[attr-defined]

        return on_signal

    urwid.connect_signal(widget, "change", handler("change"))
    urwid.connect_signal(widget, "postchange", handler("postchange"))
    return seen


class CollapsibleTitleTest(unittest.TestCase):
    """The header row on its own."""

    def test_construction_and_validation(self) -> None:
        """Markup becomes ``Text``, a flow widget is kept, and invalid values are rejected."""
        title = urwid.CollapsibleTitle("Log")
        self.assertIsInstance(title.title, urwid.Text)
        self.assertFalse(title.expanded)
        self.assertTrue(title.selectable())
        self.assertEqual(frozenset((urwid.FLOW,)), title.sizing())
        self.assertEqual(("+", "-"), title.indicators)
        widget = urwid.Text("W")
        title.title = widget
        self.assertIs(widget, title.title)
        with self.assertRaises(urwid.CollapsibleError):
            title.title = urwid.SolidFill("#")
        for indicators in (("+",), ("+", ""), ("+", 1), ["+", "-"]):
            with self.subTest(indicators=indicators), self.assertRaises(urwid.CollapsibleError):
                urwid.CollapsibleTitle("x", indicators=indicators)  # type: ignore[arg-type]
        with self.assertRaises(urwid.AttrMapError):
            urwid.CollapsibleTitle("x", attr_map={"a": []})

    def test_signals(self) -> None:
        """``"change"`` comes before the state changes and ``"postchange"`` after; a no-op set sends nothing."""
        title = urwid.CollapsibleTitle("x", expanded=True)
        seen = record(title)
        title.expanded = True
        self.assertEqual([], seen)
        title.toggle()
        self.assertEqual(
            [("change", title, False, True, None), ("postchange", title, True, False, None)],
            seen,
        )

    def test_keys_and_mouse(self) -> None:
        """Activate and a button 1 press toggle; other keys and buttons are returned."""
        title = urwid.CollapsibleTitle("x")
        self.assertEqual(["+", "-", "right", "left"], press(title, (5,), "enter", "+", "-", "right", "left"))
        self.assertTrue(title.expanded)
        self.assertFalse(click(title, (5,), 3, 0, button=urwid.MouseButton.RIGHT))
        self.assertFalse(click(title, (5,), 3, 0, event="mouse release"))
        self.assertTrue(title.expanded)
        self.assertTrue(click(title, (5,), 4, 0))
        self.assertFalse(title.expanded)

    def test_narrow_widths(self) -> None:
        """The indicator survives before the title; the cursor matches the canvas at every width."""
        cases = {
            "one column": (("+", "-"), ["", "+", "+ ", "+ T", "+ T "]),
            "two columns": (("[+]", "[-]"), ["", "[", "[+", "[+]", "[+] ", "[+] T", "[+] T "]),
        }
        for name, (indicators, expected) in cases.items():
            for selectable in (False, True):
                title = urwid.CollapsibleTitle(RecordingTitle("T", selectable=selectable), indicators=indicators)
                for maxcol, text in enumerate(expected):
                    with self.subTest(name, selectable=selectable, maxcol=maxcol):
                        canvas = title.render((maxcol,), focus=True)
                        self.assertEqual([text], [row.decode() for row in canvas.text])
                        self.assertEqual(1, title.rows((maxcol,), True))
                        cursor = None if maxcol == 0 else (0, 0)
                        self.assertEqual(cursor, canvas.cursor)
                        self.assertEqual(cursor, title.get_cursor_coords((maxcol,)))

    def test_title_gets_row_focus_and_no_input(self) -> None:
        """The title content is measured and rendered with the row's focus flag and gets no keys or clicks."""
        content = RecordingTitle("Title text")
        title = urwid.CollapsibleTitle(content)
        for focus in (False, True):
            content.flags.clear()
            title.rows((6,), focus)
            title.render((6,), focus)
            self.assertEqual([("rows", focus), ("render", focus)], content.flags)
        self.assertEqual(["+ Titl", "  e   ", "  text"], render_text(title, (6,), focus=True))
        self.assertEqual(3, title.rows((6,)))
        press(title, (6,), "x", "enter")
        click(title, (6,), 3, 1)
        self.assertEqual([], content.received)

    def test_maps_cover_the_row(self) -> None:
        """``attr_map`` and ``focus_map`` apply over the indicator, the space and the title."""
        title = urwid.CollapsibleTitle("ab", attr_map="normal", focus_map="focused")
        for focus, attr in ((False, "normal"), (True, "focused")):
            with self.subTest(focus=focus):
                (row,) = title.render((4,), focus).content()
                self.assertEqual({attr}, {run[0] for run in row})
                self.assertEqual(b"+ ab", b"".join(run[2] for run in row))
        title.focus_map = None
        (row,) = title.render((4,), True).content()
        self.assertEqual({"normal"}, {run[0] for run in row})

    def test_setters_redraw(self) -> None:
        """Each setter invalidates the canvas."""
        title = urwid.CollapsibleTitle("ab")
        for change, expected in (
            (lambda: setattr(title, "indicators", ("<", "v")), (b"< ab",)),
            (lambda: setattr(title, "title", "cd"), (b"< cd",)),
            (title.toggle, (b"v cd",)),
        ):
            assert_redraws_after_child_change(self, title, (4,), change, expected)

    def test_ascii_target_encoding(self) -> None:
        """``+`` and ``-`` stay as they are; the triangles go through the ASCII fallback table."""
        old_fallbacks = urwid.get_ascii_fallbacks()
        self.addCleanup(urwid.set_ascii_fallbacks, old_fallbacks)
        urwid.set_ascii_fallbacks({TRIANGLES[0]: ">", TRIANGLES[1]: "v"})
        with util.set_temporary_encoding("ascii"):
            self.assertEqual([b"+ x"], urwid.CollapsibleTitle("x").render((3,)).text)
            self.assertEqual([b"> x"], urwid.CollapsibleTitle("x", indicators=TRIANGLES).render((3,)).text)


class CollapsibleConstructionTest(unittest.TestCase):
    """Header ownership and the container API."""

    def test_new_header(self) -> None:
        """Markup or a flow widget gets a new header, collapsed by default."""
        body = urwid.Text("body")
        c = urwid.Collapsible("T", body, indicators=TRIANGLES, attr_map="a", focus_map="f")
        self.assertIsInstance(c.header, urwid.CollapsibleTitle)
        self.assertIs(c.header.title, c.title)
        self.assertIs(body, c.body)
        self.assertFalse(c.expanded)
        self.assertEqual(TRIANGLES, c.indicators)
        self.assertEqual({None: "a"}, c.attr_map)
        self.assertEqual({None: "f"}, c.focus_map)
        self.assertTrue(urwid.Collapsible("T", body, expanded=True).expanded)
        self.assertEqual(
            {"title": (c.header, None), "body": (body, None)},
            dict(c.contents),
        )
        with self.assertRaises(TypeError):
            c.contents["body"] = (body, None)  # type: ignore[index]
        self.assertIs(c.header, c["title"])
        self.assertIs(body, c["body"])

    def test_ready_header(self) -> None:
        """A given header keeps its state and maps; ``expanded`` overrides without signals."""
        header = urwid.CollapsibleTitle("T", expanded=True, indicators=TRIANGLES, attr_map="a")
        seen = record(header)
        c = urwid.Collapsible(header, urwid.Text("b"))
        self.assertIs(header, c.header)
        self.assertTrue(c.expanded)
        self.assertEqual(TRIANGLES, c.indicators)
        urwid.CanvasCache.clear()
        self.addCleanup(urwid.CanvasCache.clear)
        cached = header.render((4,))  # held, as a screen holds the canvas it shows
        c = urwid.Collapsible(header, urwid.Text("b"), expanded=False)
        self.assertFalse(header.expanded)
        self.assertEqual([], seen)
        self.assertEqual([f"{TRIANGLES[0]} T "], render_text(c, (4,)))
        self.assertIsNotNone(cached)
        with self.assertRaises(urwid.CollapsibleError):
            urwid.Collapsible(header, "not a widget", expanded=True)  # type: ignore[arg-type]
        self.assertFalse(header.expanded)
        for keyword in ("indicators", "attr_map", "focus_map"):
            value = TRIANGLES if keyword == "indicators" else "x"
            with self.subTest(keyword), self.assertRaises(ValueError):
                urwid.Collapsible(urwid.CollapsibleTitle("T"), urwid.Text("b"), **{keyword: value})

    def test_invalid_parts(self) -> None:
        """A non-widget body, a box title and a non-header ``header`` are rejected."""
        with self.assertRaises(urwid.CollapsibleError):
            urwid.Collapsible("T", "body")  # type: ignore[arg-type]
        with self.assertRaises(urwid.CollapsibleError):
            urwid.Collapsible(urwid.SolidFill("#"), urwid.Text("b"))
        c = urwid.Collapsible("T", urwid.Text("b"))
        with self.assertRaises(urwid.CollapsibleError):
            c.body = "x"  # type: ignore[assignment]
        with self.assertRaises(urwid.CollapsibleError):
            c.header = urwid.Text("x")  # type: ignore[assignment]

    def test_focus_position(self) -> None:
        """The body takes the focus only while expanded; expanding keeps the focus on the title."""
        c = urwid.Collapsible("T", urwid.Edit())
        self.assertEqual("title", c.focus_position)
        self.assertEqual(["title"], list(c))
        with self.assertRaises(IndexError):
            c.focus_position = "body"
        for invalid in ("x", 0, None):
            with self.subTest(invalid=invalid), self.assertRaises(IndexError):
                c.focus_position = invalid  # type: ignore[assignment]
        c.toggle()
        self.assertEqual("title", c.focus_position)
        self.assertEqual(["title", "body"], list(c))
        c.focus_position = "body"
        self.assertIs(c.body, c.focus)
        self.assertEqual(["body"], c.get_focus_path())
        c.toggle()
        self.assertEqual("title", c.focus_position)
        self.assertIs(c.header, c.focus)
        self.assertEqual(["title"], c.get_focus_path())


class CollapsibleSignalTest(unittest.TestCase):
    """One state, two signal sources."""

    def test_every_route_sends_both_signals(self) -> None:
        """Toggling through the container, the header, a key or a click sends the container's signals."""
        # The route and the focus position seen by the "change" handler: a key and a click reach the title,
        # which has the focus then; the other two routes toggle with the focus left in the body.
        routes: dict[str, tuple[typing.Callable[[urwid.Collapsible], object], str]] = {
            "container": (lambda c: c.toggle(), "body"),
            "header": (lambda c: setattr(c.header, "expanded", False), "body"),
            "key": (lambda c: c.keypress((10,), "enter"), "title"),
            "click": (lambda c: click(c, (10,), 5, 0), "title"),
        }
        for name, (route, position_in_change) in routes.items():
            with self.subTest(name):
                c = urwid.Collapsible("T", urwid.Edit(), expanded=True)
                c.focus_position = "title" if name == "key" else "body"
                seen = record(c)
                route(c)
                self.assertEqual(
                    [
                        ("change", c, False, True, position_in_change),
                        ("postchange", c, True, False, "title"),
                    ],
                    seen,
                )

    def test_handler_connected_before_the_container(self) -> None:
        """A header handler connected earlier never sees a collapsed container with the focus in its body."""
        header = urwid.CollapsibleTitle("T", expanded=True)
        holder: list[urwid.Collapsible] = []
        positions: list[str] = []
        urwid.connect_signal(header, "postchange", lambda _h, _old: positions.append(holder[0].focus_position))
        c = urwid.Collapsible(header, urwid.Edit())
        holder.append(c)
        c.focus_position = "body"
        header.toggle()
        self.assertEqual(["title"], positions)

    def test_header_replacement(self) -> None:
        """A new header keeps its state, sends nothing, and the old one is disconnected."""
        old = urwid.CollapsibleTitle("Old", expanded=True)
        c = urwid.Collapsible(old, urwid.Edit())
        c.focus_position = "body"
        seen = record(c)
        new = urwid.CollapsibleTitle("New", expanded=False)
        c.header = new
        self.assertEqual([], seen)
        self.assertFalse(c.expanded)
        self.assertEqual("title", c.focus_position)
        self.assertEqual(["+ New"], render_text(c, (5,)))
        old.toggle()
        self.assertEqual([], seen)
        self.assertFalse(c.expanded)
        self.assertEqual(["+ New"], render_text(c, (5,)))
        new.toggle()
        self.assertEqual(["change", "postchange"], [entry[0] for entry in seen])


class CollapsibleSizingTest(unittest.TestCase):
    """The sizing table."""

    def test_flow(self) -> None:
        """Collapsed: the title rows; expanded with a flow body: title and body rows."""
        c = urwid.Collapsible("Title", urwid.Text("one\ntwo"))
        self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), c.sizing())
        self.assertEqual(["+ Title"], render_text(c, (7,)))
        c.toggle()
        self.assertEqual(3, c.rows((7,)))
        self.assertEqual(["- Title", "one    ", "two    "], render_text(c, (7,)))
        check_sizing(c, cols=7, rows=4)

    def test_box_only_body(self) -> None:
        """A box-only body: box sizing alone while expanded, and a flow size raises."""
        c = urwid.Collapsible("T", urwid.SolidFill("#"))
        check_sizing(c, cols=4, rows=3)
        self.assertEqual(["+ T ", "    ", "    "], render_text(c, (4, 3)))
        c.toggle()
        self.assertEqual(frozenset((urwid.BOX,)), c.sizing())
        self.assertEqual(["- T ", "####", "####"], render_text(c, (4, 3)))
        with self.assertRaisesRegex(urwid.CollapsibleError, "BoxAdapter"):
            c.rows((4,))
        check_sizing(c, cols=4, rows=3)

    def test_flow_body_in_box(self) -> None:
        """A flow-only body at a box size is padded or clipped to the rows left."""
        c = urwid.Collapsible("T", urwid.Text("a\nb\nc"), expanded=True)
        self.assertEqual(["- T", "a  ", "b  ", "c  ", "   "], render_text(c, (3, 5)))
        self.assertEqual(["- T", "a  "], render_text(c, (3, 2)))
        check_sizing(c, cols=3, rows=2)

    def test_rows_match_render_for_both_focus_flags(self) -> None:
        """``rows()`` equals the rendered rows for both flags, with a title and a body whose height follows focus."""
        for position in ("title", "body"):
            for focus in (False, True):
                with self.subTest(position=position, focus=focus):
                    title = urwid.CollapsibleTitle(FocusHeightWidget(unfocused_rows=1, focused_rows=2))
                    c = urwid.Collapsible(title, FocusHeightWidget(), expanded=True)
                    c.focus_position = position
                    self.assertEqual(c.rows((8,), focus), c.render((8,), focus).rows())

    def test_each_part_drawn_with_its_own_flag(self) -> None:
        """The part that takes input is drawn with the focus flag and the other part without it."""
        for position in ("title", "body"):
            with self.subTest(position=position):
                title, body = RecordingTitle("T"), RecordingTitle("body", selectable=True)
                c = urwid.Collapsible(title, body, expanded=True)
                c.focus_position = position
                c.render((10,), focus=True)
                self.assertEqual(position == "title", title.flags[-1][1])
                self.assertEqual(position == "body", body.flags[-1][1])

    def test_body_hidden_when_title_takes_the_focus_flag(self) -> None:
        """A title shorter in focus does not leave a body row shown that takes no input."""
        title = urwid.CollapsibleTitle(FocusHeightWidget(unfocused_rows=2, focused_rows=1))
        body = FocusHeightWidget()
        c = urwid.Collapsible(title, body, expanded=True)
        c.focus_position = "body"
        size = (10, 2)
        self.assertEqual(["- xxxxxxxx", "          "], render_text(c, size, focus=True))
        self.assertEqual(["down", "x"], press(c, size, "down", "x"))
        self.assertEqual([], [name for name, _size in body.sizes if name == "keypress"])

    def test_title_takes_focus_flag_from_a_hidden_body(self) -> None:
        """A body with the logical focus that shows no row: the title is measured and drawn with the focus flag."""
        recording = RecordingTitle("T")
        for size, body in (
            ((10, 1), urwid.Edit("", "x")),
            ((10,), FocusHeightWidget(unfocused_rows=0, focused_rows=0)),
        ):
            with self.subTest(size=size):
                title = urwid.CollapsibleTitle(FocusHeightWidget(unfocused_rows=1, focused_rows=2))
                c = urwid.Collapsible(title, body, expanded=True)
                c.focus_position = "body"
                canvas = c.render(size, focus=True)
                if len(size) == 1:
                    self.assertEqual(c.rows(size, True), canvas.rows())
                self.assertEqual((0, 0), canvas.cursor)
        c = urwid.Collapsible(recording, urwid.Edit("", "x"), expanded=True)
        c.focus_position = "body"
        recording.flags.clear()
        c.render((10, 1), focus=True)
        # The first layout measures the title without focus, finds the body hidden, and measures it again.
        self.assertEqual([("rows", True), ("render", True)], recording.flags[-2:])
        recording.flags.clear()
        c.render((10, 3), focus=True)
        self.assertEqual([("rows", False), ("render", False)], recording.flags)


class CollapsibleClippingTest(unittest.TestCase):
    """A box size that hides part of the widget."""

    def test_short_box_follows_the_cursor(self) -> None:
        """A multiline edit in a short box: the window moves down with the cursor and back."""
        edit = urwid.Edit("", "1\n2\n3\n4", multiline=True)
        edit.set_edit_pos(0)
        c = urwid.Collapsible("T", edit, expanded=True)
        c.focus_position = "body"
        size = (3, 3)
        self.assertEqual(["- T", "1  ", "2  "], render_text(c, size, focus=True))
        press(c, size, "down", "down")
        self.assertEqual(["- T", "2  ", "3  "], render_text(c, size, focus=True))
        self.assertEqual((0, 2), c.get_cursor_coords(size))
        self.assertEqual((0, 2), c.render(size, focus=True).cursor)
        press(c, size, "down")
        self.assertEqual(["- T", "3  ", "4  "], render_text(c, size, focus=True))
        # The window is computed from the cursor on each call, so it goes back to the top once the cursor fits.
        press(c, size, "up", "up")
        self.assertEqual(["- T", "1  ", "2  "], render_text(c, size, focus=True))
        self.assertEqual((0, 2), c.get_cursor_coords(size))
        press(c, size, "down", "down", "down")
        click(c, size, 0, 1)
        self.assertEqual(2, edit.get_cursor_coords((3,))[1])

    def test_title_takes_every_row(self) -> None:
        """The body shows no row: it gets nothing, and ``cursor down`` is returned."""
        body = RecordingEdit("", "x")
        c = urwid.Collapsible("Long title", body, expanded=True)
        size = (5, 2)
        self.assertEqual(["- Lon", "  g t"], render_text(c, size))
        self.assertEqual(["down"], press(c, size, "down"))
        c.focus_position = "body"
        self.assertEqual(["a"], press(c, size, "a"))
        self.assertEqual((0, 0), c.get_cursor_coords(size))
        self.assertEqual([], body.received)
        self.assertEqual(["body"], c.get_focus_path())
        title_rows = c.header.rows((5,))
        self.assertEqual((1, title_rows), c.get_cursor_coords((5, title_rows + 1)))
        press(c, (5, title_rows + 1), "b")
        self.assertEqual(["b"], body.received)

    def test_zero_rows(self) -> None:
        """At zero rows nothing is drawn and nothing takes input, whichever part has the logical focus."""
        for position in ("title", "body"):
            with self.subTest(position=position):
                title = RecordingTitle("T", selectable=True)
                body = RecordingEdit("", "x")
                c = urwid.Collapsible(title, body, expanded=True)
                c.focus_position = position
                canvas = c.render((4, 0), focus=True)
                self.assertEqual(0, canvas.rows())
                self.assertIsNone(canvas.cursor)
                self.assertIsNone(c.get_cursor_coords((4, 0)))
                self.assertEqual(["enter", "a", "down", "up"], press(c, (4, 0), "enter", "a", "down", "up"))
                self.assertFalse(click(c, (4, 0), 0, 0))
                self.assertTrue(c.expanded)
                self.assertEqual([], title.received)
                self.assertEqual([], body.received)

    def test_cursor_agrees_across_resize(self) -> None:
        """The rendered cursor, ``get_cursor_coords()`` and a click on the cursor cell agree before and after."""
        edit = urwid.Edit("", "1\n2\n3\n4\n5", multiline=True)
        c = urwid.Collapsible("T", edit, expanded=True)
        c.focus_position = "body"
        path = c.get_focus_path()
        for size in ((3, 3), (3, 8), (3, 1), (3, 4)):
            with self.subTest(size=size):
                cursor = c.render(size, focus=True).cursor
                self.assertEqual(cursor, c.get_cursor_coords(size))
                # A click on the title would toggle it, so only a cursor in the body is clicked.
                if cursor is not None and cursor[1] > 0:
                    before = edit.edit_pos
                    click(c, size, *cursor)
                    self.assertEqual(before, edit.edit_pos)
                self.assertEqual(path, c.get_focus_path())


class CollapsibleInputTest(unittest.TestCase):
    """Keys, mouse and cursor entry."""

    def test_up_and_down(self) -> None:
        """``cursor down`` enters a selectable shown body, ``cursor up`` unhandled by the body leaves it."""
        c = urwid.Collapsible("T", urwid.Edit("", "a"), expanded=True)
        self.assertEqual([], press(c, (5,), "down"))
        self.assertEqual("body", c.focus_position)
        self.assertEqual(["down"], press(c, (5,), "down"))
        self.assertEqual([], press(c, (5,), "up"))
        self.assertEqual("title", c.focus_position)
        self.assertEqual(["up"], press(c, (5,), "up"))
        c.body = urwid.Text("not selectable")
        self.assertEqual(["down"], press(c, (5,), "down"))
        c.toggle()
        c.body = urwid.Edit()
        self.assertEqual(["down"], press(c, (5,), "down"))

    def test_click_focuses_the_part(self) -> None:
        """A click on the body focuses it, a click on blank rows is not handled."""
        c = urwid.Collapsible("T", urwid.Edit("", "abc"), expanded=True)
        self.assertTrue(click(c, (5,), 1, 1))
        self.assertEqual("body", c.focus_position)
        self.assertTrue(c.expanded)
        c.toggle()
        self.assertFalse(click(c, (5, 3), 1, 2))
        self.assertFalse(c.expanded)

    def test_entry_from_parents(self) -> None:
        """A ``ListBox`` enters at the title from above and at the body from below."""
        top = urwid.Edit("", "top")
        c = urwid.Collapsible("T", urwid.Edit("", "b1\nb2", multiline=True), expanded=True)
        bottom = urwid.Edit("", "bottom")
        lb = urwid.ListBox(urwid.SimpleFocusListWalker([top, c, bottom]))
        size = (8, 6)
        lb.render(size, focus=True)
        press(lb, size, "down")
        self.assertEqual((1, "title"), (lb.focus_position, c.focus_position))
        press(lb, size, "down", "down", "down")
        self.assertEqual(2, lb.focus_position)
        press(lb, size, "up")
        self.assertEqual((1, "body"), (lb.focus_position, c.focus_position))
        pile = urwid.Pile([urwid.Edit("", "top"), c])
        c.focus_position = "title"
        self.assertTrue(pile.move_cursor_to_coords((8,), 0, 2))
        self.assertEqual((1, "body"), (pile.focus_position, c.focus_position))


class CollapsibleParentsTest(unittest.TestCase):
    """The container inside a ``ListBox`` and a weighted ``Pile``."""

    def test_listbox_toggles_focus_row(self) -> None:
        """Toggling the focus row at the top, at the bottom and with a body taller than the view."""
        rows = [urwid.Collapsible(f"G{n}", urwid.Text("\n".join(f"r{n}{i}" for i in range(6)))) for n in range(3)]
        lb = urwid.ListBox(urwid.SimpleFocusListWalker(rows))
        size = (6, 4)
        self.assertEqual(["+ G0", "+ G1", "+ G2", ""], render_text(lb, size, focus=True, strip=True))
        press(lb, size, "enter")
        self.assertEqual(["- G0", "r00", "r01", "r02"], render_text(lb, size, focus=True, strip=True))
        press(lb, size, "enter")
        lb.focus_position = 2
        press(lb, size, "enter")
        self.assertEqual(["+ G0", "+ G1", "- G2", "r20"], render_text(lb, size, focus=True, strip=True))
        press(lb, size, "enter")
        lb.focus_position = 1
        press(lb, size, "enter")
        self.assertEqual(["+ G0", "- G1", "r10", "r11"], render_text(lb, size, focus=True, strip=True))
        press(lb, size, "enter")
        self.assertEqual(["+ G0", "+ G1", "+ G2", ""], render_text(lb, size, focus=True, strip=True))

    def test_weighted_pile_with_box_body(self) -> None:
        """A box body in a weighted ``Pile``; a ``"postchange"`` handler switches the option to ``"pack"``."""
        c = urwid.Collapsible("T", urwid.SolidFill("#"), expanded=True)
        pile = urwid.Pile([("weight", 1, c), ("pack", urwid.Text("end"))])

        def follow(widget: urwid.Collapsible, _old: bool) -> None:
            option = pile.options("weight", 1) if widget.expanded else pile.options("pack")
            pile.contents[0] = (widget, option)

        urwid.connect_signal(c, "postchange", follow)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            self.assertEqual(["- T", "###", "###", "end"], render_text(pile, (3, 4)))
            c.toggle()
            self.assertEqual(["+ T", "end", "   ", "   "], render_text(pile, (3, 4)))
            c.toggle()
            self.assertEqual(["- T", "###", "###", "end"], render_text(pile, (3, 4)))

    def test_child_change_redraws(self) -> None:
        """A change of the body or of the title content redraws the container."""
        body = urwid.Text("one")
        c = urwid.Collapsible("T", body, expanded=True)
        assert_redraws_after_child_change(self, c, (5,), lambda: body.set_text("two"), (b"- T  ", b"two  "))
        assert_redraws_after_child_change(
            self,
            c,
            (5,),
            lambda: c.title.set_text("U"),  # type: ignore[attr-defined]
            (b"- U  ", b"two  "),
        )
        assert_redraws_after_child_change(self, c, (5,), c.toggle, (b"+ U  ",))


@unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting")
class CollapsibleLeakTest(unittest.TestCase):
    """The header does not keep its container alive."""

    def test_container_freed_while_header_lives(self) -> None:
        """A container dropped while its header is kept is freed, and a later toggle of the header does nothing."""
        header = urwid.CollapsibleTitle("T")
        ref = weakref.ref(urwid.Collapsible(header, urwid.Text("b")))
        self.assertEqual(0, collect_and_count_alive([ref]))
        header.toggle()
        self.assertTrue(header.expanded)
