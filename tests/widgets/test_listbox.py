from __future__ import annotations

import dataclasses
import typing
import unittest
import warnings
import weakref
from unittest import mock

import urwid
import urwid.testing
from tests.util import FocusHeightWidget, SelectableText, collect_and_count_alive

if typing.TYPE_CHECKING:
    from collections.abc import Callable

    from urwid.widget import AbstractFlowWidget


class ListBoxCalculateVisibleTest(unittest.TestCase):
    def cvtest(
        self,
        desc: str,
        body,
        focus: int,
        offset_rows: int,
        inset_fraction,
        exp_offset_inset: int,
        exp_cur: tuple[int, int] | None,
    ) -> None:
        with self.subTest(desc):
            lbox = urwid.ListBox(urwid.SimpleListWalker(body))
            lbox.body.set_focus(focus)
            lbox.offset_rows = offset_rows
            lbox.inset_fraction = inset_fraction

            middle, top, bottom = lbox.calculate_visible((4, 5), focus=1)
            offset_inset, focus_widget, focus_pos, _ign, cursor = middle

            if cursor is not None:
                x, y = cursor
                y += offset_inset
                cursor = x, y

            self.assertEqual(exp_offset_inset, offset_inset)
            self.assertEqual(exp_cur, cursor)

    def test1_simple(self):
        T = urwid.Text

        l = [T(""), T(""), T("\n"), T("\n\n"), T("\n"), T(""), T("")]

        self.cvtest(
            "simple top position",
            l,
            3,
            0,
            (0, 1),
            0,
            None,
        )

        self.cvtest(
            "simple middle position",
            l,
            3,
            1,
            (0, 1),
            1,
            None,
        )

        self.cvtest(
            "simple bottom position",
            l,
            3,
            2,
            (0, 1),
            2,
            None,
        )

        self.cvtest(
            "straddle top edge",
            l,
            3,
            0,
            (1, 2),
            -1,
            None,
        )

        self.cvtest(
            "straddle bottom edge",
            l,
            3,
            4,
            (0, 1),
            4,
            None,
        )

        self.cvtest(
            "off bottom edge",
            l,
            3,
            5,
            (0, 1),
            4,
            None,
        )

        self.cvtest(
            "way off bottom edge",
            l,
            3,
            100,
            (0, 1),
            4,
            None,
        )

        self.cvtest(
            "gap at top",
            l,
            0,
            2,
            (0, 1),
            0,
            None,
        )

        self.cvtest(
            "gap at top and off bottom edge",
            l,
            2,
            5,
            (0, 1),
            2,
            None,
        )

        self.cvtest(
            "gap at bottom",
            l,
            6,
            1,
            (0, 1),
            4,
            None,
        )

        self.cvtest(
            "gap at bottom and straddling top edge",
            l,
            4,
            0,
            (1, 2),
            1,
            None,
        )

        self.cvtest(
            "gap at bottom cannot completely fill",
            [T(""), T(""), T("")],
            1,
            0,
            (0, 1),
            1,
            None,
        )

        self.cvtest(
            "gap at top and bottom",
            [T(""), T(""), T("")],
            1,
            2,
            (0, 1),
            1,
            None,
        )

    def test2_cursor(self):
        T, E = urwid.Text, urwid.Edit

        l1 = [T(""), T(""), T("\n"), E("", "\n\nX"), T("\n"), T(""), T("")]
        l2 = [T(""), T(""), T("\n"), E("", "YY\n\n"), T("\n"), T(""), T("")]

        l2[3].set_edit_pos(2)

        self.cvtest(
            "plain cursor in view",
            l1,
            3,
            1,
            (0, 1),
            1,
            (1, 3),
        )

        self.cvtest(
            "cursor off top",
            l2,
            3,
            0,
            (1, 3),
            0,
            (2, 0),
        )

        self.cvtest(
            "cursor further off top",
            l2,
            3,
            0,
            (2, 3),
            0,
            (2, 0),
        )

        self.cvtest(
            "cursor off bottom",
            l1,
            3,
            3,
            (0, 1),
            2,
            (1, 4),
        )

        self.cvtest(
            "cursor way off bottom",
            l1,
            3,
            100,
            (0, 1),
            2,
            (1, 4),
        )

    def test_sized(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(str(num)) for num in range(5)]))
        self.assertEqual(5, len(lbox))

    def test_not_sized(self):
        class TestWalker(urwid.ListWalker):
            @property
            def contents(self):
                return self

            @staticmethod
            def next_position(position: int) -> tuple[urwid.Text, int]:
                return urwid.Text(str(position)), position

            @staticmethod
            def prev_position(position: int) -> tuple[urwid.Text, int]:
                return urwid.Text(str(position)), position

        lbox = urwid.ListBox(TestWalker())
        with self.assertRaises(AttributeError) as exc:
            len(lbox)

        self.assertEqual(f"{TestWalker.__name__} is not Sized", str(exc.exception))


class ListBoxChangeFocusTest(unittest.TestCase):
    def cftest(
        self,
        desc: str,
        body,
        pos: int,
        offset_inset: int,
        coming_from,
        cursor: tuple[int, int] | None,
        snap_rows,
        exp_offset_rows: int,
        exp_inset_fraction,
        exp_cur: tuple[int, int] | None,
    ):
        with self.subTest(desc):
            lbox = urwid.ListBox(urwid.SimpleListWalker(body))

            lbox.change_focus((4, 5), pos, offset_inset, coming_from, cursor, snap_rows)

            exp = exp_offset_rows, exp_inset_fraction
            act = lbox.offset_rows, lbox.inset_fraction

            cursor = None
            focus_widget, focus_pos = lbox.body.get_focus()
            if focus_widget.selectable():
                if hasattr(focus_widget, "get_cursor_coords"):
                    cursor = focus_widget.get_cursor_coords((4,))

            self.assertEqual(exp, act)
            self.assertEqual(exp_cur, cursor)

    def test1unselectable(self):
        T = urwid.Text
        l = [T("\n"), T("\n\n"), T("\n\n"), T("\n\n"), T("\n")]

        self.cftest(
            "simple unselectable",
            l,
            2,
            0,
            None,
            None,
            None,
            0,
            (0, 1),
            None,
        )

        self.cftest(
            "unselectable",
            l,
            2,
            1,
            None,
            None,
            None,
            1,
            (0, 1),
            None,
        )

        self.cftest(
            "unselectable off top",
            l,
            2,
            -2,
            None,
            None,
            None,
            0,
            (2, 3),
            None,
        )

        self.cftest(
            "unselectable off bottom",
            l,
            3,
            2,
            None,
            None,
            None,
            2,
            (0, 1),
            None,
        )

    def test2selectable(self):
        T, S = urwid.Text, SelectableText
        l = [T("\n"), T("\n\n"), S("\n\n"), T("\n\n"), T("\n")]

        self.cftest(
            "simple selectable",
            l,
            2,
            0,
            None,
            None,
            None,
            0,
            (0, 1),
            None,
        )

        self.cftest(
            "selectable",
            l,
            2,
            1,
            None,
            None,
            None,
            1,
            (0, 1),
            None,
        )

        self.cftest(
            "selectable at top",
            l,
            2,
            0,
            "below",
            None,
            None,
            0,
            (0, 1),
            None,
        )

        self.cftest(
            "selectable at bottom",
            l,
            2,
            2,
            "above",
            None,
            None,
            2,
            (0, 1),
            None,
        )

        self.cftest(
            "selectable off top snap",
            l,
            2,
            -1,
            "below",
            None,
            None,
            0,
            (0, 1),
            None,
        )

        self.cftest(
            "selectable off bottom snap",
            l,
            2,
            3,
            "above",
            None,
            None,
            2,
            (0, 1),
            None,
        )

        self.cftest(
            "selectable off top no snap",
            l,
            2,
            -1,
            "above",
            None,
            None,
            0,
            (1, 3),
            None,
        )

        self.cftest(
            "selectable off bottom no snap",
            l,
            2,
            3,
            "below",
            None,
            None,
            3,
            (0, 1),
            None,
        )

    def test3large_selectable(self):
        T, S = urwid.Text, SelectableText
        l = [T("\n"), S("\n\n\n\n\n\n"), T("\n")]
        self.cftest(
            "large selectable no snap",
            l,
            1,
            -1,
            None,
            None,
            None,
            0,
            (1, 7),
            None,
        )

        self.cftest(
            "large selectable snap up",
            l,
            1,
            -2,
            "below",
            None,
            None,
            0,
            (0, 1),
            None,
        )

        self.cftest(
            "large selectable snap up2",
            l,
            1,
            -2,
            "below",
            None,
            2,
            0,
            (0, 1),
            None,
        )

        self.cftest(
            "large selectable almost snap up",
            l,
            1,
            -2,
            "below",
            None,
            1,
            0,
            (2, 7),
            None,
        )

        self.cftest(
            "large selectable snap down",
            l,
            1,
            0,
            "above",
            None,
            None,
            0,
            (2, 7),
            None,
        )

        self.cftest(
            "large selectable snap down2",
            l,
            1,
            0,
            "above",
            None,
            2,
            0,
            (2, 7),
            None,
        )

        self.cftest(
            "large selectable almost snap down",
            l,
            1,
            0,
            "above",
            None,
            1,
            0,
            (0, 1),
            None,
        )

        m = [T("\n\n\n\n"), S("\n\n\n\n\n"), T("\n\n\n\n")]
        self.cftest(
            "large selectable outside view down",
            m,
            1,
            4,
            "above",
            None,
            None,
            0,
            (0, 1),
            None,
        )

        self.cftest(
            "large selectable outside view up",
            m,
            1,
            -5,
            "below",
            None,
            None,
            0,
            (1, 6),
            None,
        )

    def test4cursor(self):
        T, E = urwid.Text, urwid.Edit
        # ...

    def test5set_focus_valign(self):
        T, E = urwid.Text, urwid.Edit
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([T(""), T("")]))
        lbox.set_focus_valign("middle")
        # TODO: actually test the result


class ListBoxRenderTest(unittest.TestCase):
    def ltest(
        self,
        desc: str,
        body,
        focus: int,
        offset_inset_rows: int,
        exp_text: list[bytes],
        exp_cur: tuple[int, int] | None,
    ) -> None:
        with self.subTest(desc):
            exp_text = [t.encode("iso8859-1") for t in exp_text]
            lbox = urwid.ListBox(urwid.SimpleListWalker(body))
            lbox.body.set_focus(focus)
            lbox.shift_focus((4, 10), offset_inset_rows)
            canvas = lbox.render((4, 5), focus=1)

            self.assertEqual(exp_text, canvas.text)
            self.assertEqual(exp_cur, canvas.cursor)

    def test1_simple(self):
        T = urwid.Text

        self.ltest(
            "simple one text item render",
            [T("1\n2")],
            0,
            0,
            ["1   ", "2   ", "    ", "    ", "    "],
            None,
        )

        self.ltest(
            "simple multi text item render off bottom",
            [T("1"), T("2"), T("3\n4"), T("5"), T("6")],
            2,
            2,
            ["1   ", "2   ", "3   ", "4   ", "5   "],
            None,
        )

        self.ltest(
            "simple multi text item render off top",
            [T("1"), T("2"), T("3\n4"), T("5"), T("6")],
            2,
            1,
            ["2   ", "3   ", "4   ", "5   ", "6   "],
            None,
        )

    def test2_trim(self):
        T = urwid.Text

        self.ltest(
            "trim unfocused bottom",
            [T("1\n2"), T("3\n4"), T("5\n6")],
            1,
            2,
            ["1   ", "2   ", "3   ", "4   ", "5   "],
            None,
        )

        self.ltest(
            "trim unfocused top",
            [T("1\n2"), T("3\n4"), T("5\n6")],
            1,
            1,
            ["2   ", "3   ", "4   ", "5   ", "6   "],
            None,
        )

        self.ltest(
            "trim none full focus",
            [T("1\n2\n3\n4\n5")],
            0,
            0,
            ["1   ", "2   ", "3   ", "4   ", "5   "],
            None,
        )

        self.ltest(
            "trim focus bottom",
            [T("1\n2\n3\n4\n5\n6")],
            0,
            0,
            ["1   ", "2   ", "3   ", "4   ", "5   "],
            None,
        )

        self.ltest(
            "trim focus top",
            [T("1\n2\n3\n4\n5\n6")],
            0,
            -1,
            ["2   ", "3   ", "4   ", "5   ", "6   "],
            None,
        )

        self.ltest(
            "trim focus top and bottom",
            [T("1\n2\n3\n4\n5\n6\n7")],
            0,
            -1,
            ["2   ", "3   ", "4   ", "5   ", "6   "],
            None,
        )

    def test3_shift(self):
        T, E = urwid.Text, urwid.Edit

        self.ltest(
            "shift up one fit",
            [T("1\n2"), T("3"), T("4"), T("5"), T("6")],
            4,
            5,
            ["2   ", "3   ", "4   ", "5   ", "6   "],
            None,
        )

        e = E("", "ab\nc", 1)
        e.set_edit_pos(2)
        self.ltest(
            "shift down one cursor over edge",
            [e, T("3"), T("4"), T("5\n6")],
            0,
            -1,
            ["ab  ", "c   ", "3   ", "4   ", "5   "],
            (2, 0),
        )

        self.ltest(
            "shift up one cursor over edge",
            [T("1\n2"), T("3"), T("4"), E("", "d\ne")],
            3,
            4,
            ["2   ", "3   ", "4   ", "d   ", "e   "],
            (1, 4),
        )

        self.ltest(
            "shift none cursor top focus over edge",
            [E("", "ab\n"), T("3"), T("4"), T("5\n6")],
            0,
            -1,
            ["    ", "3   ", "4   ", "5   ", "6   "],
            (0, 0),
        )

        e = E("", "abc\nd")
        e.set_edit_pos(3)
        self.ltest(
            "shift none cursor bottom focus over edge",
            [T("1\n2"), T("3"), T("4"), e],
            3,
            4,
            ["1   ", "2   ", "3   ", "4   ", "abc "],
            (3, 4),
        )

    def test4_really_large_contents(self):
        T, E = urwid.Text, urwid.Edit
        self.ltest(
            "really large edit",
            [T("hello" * 100)],
            0,
            0,
            ["hell", "ohel", "lohe", "lloh", "ello"],
            None,
        )

        self.ltest(
            "really large edit",
            [E("", "hello" * 100)],
            0,
            0,
            ["hell", "ohel", "lohe", "lloh", "ello"],
            (3, 4),
        )

    def test_squish(self):
        urwid.testing.check_box_sizing(urwid.ListBox(urwid.SimpleListWalker([])))
        urwid.testing.check_box_sizing(urwid.ListBox(urwid.SimpleListWalker([urwid.Text("hello")])))

    def test_squish_with_pending_focus(self) -> None:
        """A focus change waits through a render with no rows and is made at the next render that has rows."""
        cases = (
            ("focus_position", lambda lbox: setattr(lbox, "focus_position", 15), ["14", "15", "16", "17"]),
            ("set_focus_valign", lambda lbox: lbox.set_focus_valign("bottom"), ["2", "3", "4", "5"]),
            ("scroll_to_bottom", lambda lbox: lbox.scroll_to_bottom(), ["16", "17", "18", "19"]),
        )
        for label, change, expected in cases:
            with self.subTest(label):
                walker = urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(20)])
                walker.set_focus(5)
                lbox = urwid.ListBox(walker)
                self.assertEqual(["5", "6", "7", "8"], urwid.testing.render_text(lbox, (4, 4), focus=True, strip=True))
                change(lbox)
                self.assertEqual([], urwid.testing.render_text(lbox, (4, 0), focus=True))
                self.assertEqual(expected, urwid.testing.render_text(lbox, (4, 4), focus=True, strip=True))

    def test_keypress_without_rows(self) -> None:
        """A ListBox with no rows shows nothing, so it returns every key unhandled."""
        edit = urwid.Edit("", "edit")
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([edit, urwid.Edit("", "next")]))
        keys = ("x", "down", "page down", "end")
        self.assertEqual(list(keys), urwid.testing.press(lbox, (4, 0), *keys))
        self.assertEqual("edit", edit.edit_text)
        self.assertEqual(0, lbox.focus_position)


class ListBoxKeypressTest(unittest.TestCase):
    def ktest(
        self,
        desc: str,
        key,
        body,
        focus: int,
        offset_inset: int,
        exp_focus: int,
        exp_offset_inset: int,
        exp_cur: tuple[int, int] | None,
        lbox=None,
    ) -> tuple[str | None, urwid.ListBox]:

        if lbox is None:
            lbox = urwid.ListBox(urwid.SimpleListWalker(body))
            lbox.body.set_focus(focus)
            lbox.shift_focus((4, 10), offset_inset)

        ret_key = lbox.keypress((4, 5), key)
        middle, top, bottom = lbox.calculate_visible((4, 5), focus=1)
        offset_inset, focus_widget, focus_pos, _ign, cursor = middle

        if cursor is not None:
            x, y = cursor
            y += offset_inset
            cursor = x, y

        exp = exp_focus, exp_offset_inset
        act = focus_pos, offset_inset
        self.assertEqual(exp, act)
        self.assertEqual(exp_cur, cursor)
        return ret_key, lbox

    def test1_up(self):
        T, S, E = urwid.Text, SelectableText, urwid.Edit

        self.ktest(
            "direct selectable both visible",
            "up",
            [S(""), S("")],
            1,
            1,
            0,
            0,
            None,
        )

        self.ktest(
            "selectable skip one all visible",
            "up",
            [S(""), T(""), S("")],
            2,
            2,
            0,
            0,
            None,
        )

        key, lbox = self.ktest(
            "nothing above no scroll",
            "up",
            [S("")],
            0,
            0,
            0,
            0,
            None,
        )
        self.assertEqual("up", key)

        key, lbox = self.ktest(
            "unselectable above no scroll",
            "up",
            [T(""), T(""), S("")],
            2,
            2,
            2,
            2,
            None,
        )
        self.assertEqual("up", key)

        self.ktest(
            "unselectable above scroll 1",
            "up",
            [T(""), S(""), T("\n\n\n")],
            1,
            0,
            1,
            1,
            None,
        )

        self.ktest(
            "selectable above scroll 1",
            "up",
            [S(""), S(""), T("\n\n\n")],
            1,
            0,
            0,
            0,
            None,
        )

        self.ktest(
            "selectable above too far",
            "up",
            [S(""), T(""), S(""), T("\n\n\n")],
            2,
            0,
            2,
            1,
            None,
        )

        self.ktest(
            "selectable above skip 1 scroll 1",
            "up",
            [S(""), T(""), S(""), T("\n\n\n")],
            2,
            1,
            0,
            0,
            None,
        )

        self.ktest(
            "tall selectable above scroll 2",
            "up",
            [S(""), S("\n"), S(""), T("\n\n\n")],
            2,
            0,
            1,
            0,
            None,
        )

        self.ktest(
            "very tall selectable above scroll 5",
            "up",
            [S(""), S("\n\n\n\n"), S(""), T("\n\n\n\n")],
            2,
            0,
            1,
            0,
            None,
        )

        self.ktest(
            "very tall selected scroll within 1",
            "up",
            [S(""), S("\n\n\n\n\n")],
            1,
            -1,
            1,
            0,
            None,
        )

        self.ktest(
            "edit above pass cursor",
            "up",
            [E("", "abc"), E("", "de")],
            1,
            1,
            0,
            0,
            (2, 0),
        )

        key, lbox = self.ktest(
            "edit too far above pass cursor A",
            "up",
            [E("", "abc"), T("\n\n\n\n"), E("", "de")],
            2,
            4,
            1,
            0,
            None,
        )

        self.ktest(
            "edit too far above pass cursor B",
            "up",
            None,
            None,
            None,
            0,
            0,
            (2, 0),
            lbox,
        )

        self.ktest(
            "within focus cursor made not visible",
            "up",
            [T("\n\n\n"), E("hi\n", "ab")],
            1,
            3,
            0,
            0,
            None,
        )

        self.ktest(
            "within focus cursor made not visible (2)",
            "up",
            [T("\n\n\n\n"), E("hi\n", "ab")],
            1,
            3,
            0,
            -1,
            None,
        )

        self.ktest(
            "force focus unselectable",
            "up",
            [T("\n\n\n\n"), S("")],
            1,
            4,
            0,
            0,
            None,
        )

        self.ktest(
            "pathological cursor widget",
            "up",
            [T("\n"), E("\n\n\n\n\n", "a")],
            1,
            4,
            0,
            -1,
            None,
        )

        self.ktest(
            "unselectable to unselectable",
            "up",
            [T(""), T(""), T(""), T(""), T(""), T(""), T("")],
            2,
            0,
            1,
            0,
            None,
        )

        self.ktest(
            "unselectable over edge to same",
            "up",
            [T(""), T("12\n34"), T(""), T(""), T(""), T("")],
            1,
            -1,
            1,
            0,
            None,
        )

        key, lbox = self.ktest(
            "edit short between pass cursor A",
            "up",
            [E("", "abcd"), E("", "a"), E("", "def")],
            2,
            2,
            1,
            1,
            (1, 1),
        )

        self.ktest(
            "edit short between pass cursor B",
            "up",
            None,
            None,
            None,
            0,
            0,
            (3, 0),
            lbox,
        )

        e = E("", "\n\n\n\n\n")
        e.set_edit_pos(1)
        key, lbox = self.ktest(
            "edit cursor force scroll",
            "up",
            [e],
            0,
            -1,
            0,
            0,
            (0, 0),
        )
        self.assertEqual(0, lbox.inset_fraction[0])

    def test2_down(self):
        T, S, E = urwid.Text, SelectableText, urwid.Edit

        self.ktest(
            "direct selectable both visible",
            "down",
            [S(""), S("")],
            0,
            0,
            1,
            1,
            None,
        )

        self.ktest(
            "selectable skip one all visible",
            "down",
            [S(""), T(""), S("")],
            0,
            0,
            2,
            2,
            None,
        )

        key, lbox = self.ktest(
            "nothing below no scroll",
            "down",
            [S("")],
            0,
            0,
            0,
            0,
            None,
        )
        self.assertEqual("down", key)

        key, lbox = self.ktest(
            "unselectable below no scroll",
            "down",
            [S(""), T(""), T("")],
            0,
            0,
            0,
            0,
            None,
        )
        self.assertEqual("down", key)

        self.ktest(
            "unselectable below scroll 1",
            "down",
            [T("\n\n\n"), S(""), T("")],
            1,
            4,
            1,
            3,
            None,
        )

        self.ktest(
            "selectable below scroll 1",
            "down",
            [T("\n\n\n"), S(""), S("")],
            1,
            4,
            2,
            4,
            None,
        )

        self.ktest(
            "selectable below too far",
            "down",
            [T("\n\n\n"), S(""), T(""), S("")],
            1,
            4,
            1,
            3,
            None,
        )

        self.ktest(
            "selectable below skip 1 scroll 1",
            "down",
            [T("\n\n\n"), S(""), T(""), S("")],
            1,
            3,
            3,
            4,
            None,
        )

        self.ktest(
            "tall selectable below scroll 2",
            "down",
            [T("\n\n\n"), S(""), S("\n"), S("")],
            1,
            4,
            2,
            3,
            None,
        )

        self.ktest(
            "very tall selectable below scroll 5",
            "down",
            [T("\n\n\n\n"), S(""), S("\n\n\n\n"), S("")],
            1,
            4,
            2,
            0,
            None,
        )

        self.ktest(
            "very tall selected scroll within 1",
            "down",
            [S("\n\n\n\n\n"), S("")],
            0,
            0,
            0,
            -1,
            None,
        )

        self.ktest(
            "edit below pass cursor",
            "down",
            [E("", "de"), E("", "abc")],
            0,
            0,
            1,
            1,
            (2, 1),
        )

        key, lbox = self.ktest(
            "edit too far below pass cursor A",
            "down",
            [E("", "de"), T("\n\n\n\n"), E("", "abc")],
            0,
            0,
            1,
            0,
            None,
        )

        self.ktest(
            "edit too far below pass cursor B",
            "down",
            None,
            None,
            None,
            2,
            4,
            (2, 4),
            lbox,
        )

        odd_e = E("", "hi\nab")
        odd_e.set_edit_pos(2)
        # disble cursor movement in odd_e object
        odd_e.move_cursor_to_coords = lambda s, c, xy: 0
        self.ktest(
            "within focus cursor made not visible",
            "down",
            [odd_e, T("\n\n\n\n")],
            0,
            0,
            1,
            1,
            None,
        )

        self.ktest(
            "within focus cursor made not visible (2)",
            "down",
            [
                odd_e,
                T("\n\n\n\n"),
            ],
            0,
            0,
            1,
            1,
            None,
        )

        self.ktest(
            "force focus unselectable",
            "down",
            [S(""), T("\n\n\n\n")],
            0,
            0,
            1,
            0,
            None,
        )

        odd_e.set_edit_text("hi\n\n\n\n\n")
        self.ktest(
            "pathological cursor widget",
            "down",
            [odd_e, T("\n")],
            0,
            0,
            1,
            4,
            None,
        )

        self.ktest(
            "unselectable to unselectable",
            "down",
            [T(""), T(""), T(""), T(""), T(""), T(""), T("")],
            4,
            4,
            5,
            4,
            None,
        )

        self.ktest(
            "unselectable over edge to same",
            "down",
            [T(""), T(""), T(""), T(""), T("12\n34"), T("")],
            4,
            4,
            4,
            3,
            None,
        )

        key, lbox = self.ktest(
            "edit short between pass cursor A",
            "down",
            [E("", "abc"), E("", "a"), E("", "defg")],
            0,
            0,
            1,
            1,
            (1, 1),
        )

        self.ktest(
            "edit short between pass cursor B",
            "down",
            None,
            None,
            None,
            2,
            2,
            (3, 2),
            lbox,
        )

        e = E("", "\n\n\n\n\n")
        e.set_edit_pos(4)
        key, lbox = self.ktest(
            "edit cursor force scroll",
            "down",
            [e],
            0,
            0,
            0,
            -1,
            (0, 4),
        )
        self.assertEqual(1, lbox.inset_fraction[0])

    def test3_page_up(self):
        T, S, E = urwid.Text, SelectableText, urwid.Edit

        self.ktest(
            "unselectable aligned to aligned",
            "page up",
            [T(""), T("\n"), T("\n\n"), T(""), T("\n"), T("\n\n")],
            3,
            0,
            1,
            0,
            None,
        )

        self.ktest(
            "unselectable unaligned to aligned",
            "page up",
            [T(""), T("\n"), T("\n"), T("\n"), T("\n"), T("\n\n")],
            3,
            -1,
            1,
            0,
            None,
        )

        self.ktest(
            "selectable to unselectable",
            "page up",
            [T(""), T("\n"), T("\n"), T("\n"), S("\n"), T("\n\n")],
            4,
            1,
            1,
            -1,
            None,
        )

        self.ktest(
            "selectable to cut off selectable",
            "page up",
            [S("\n\n"), T("\n"), T("\n"), S("\n"), T("\n\n")],
            3,
            1,
            0,
            -1,
            None,
        )

        self.ktest(
            "seletable to selectable",
            "page up",
            [T("\n\n"), S("\n"), T("\n"), S("\n"), T("\n\n")],
            3,
            1,
            1,
            1,
            None,
        )

        self.ktest(
            "within very long selectable",
            "page up",
            [S(""), S("\n\n\n\n\n\n\n\n"), T("\n")],
            1,
            -6,
            1,
            -1,
            None,
        )

        e = E("", "\n\nab\n\n\n\n\ncd\n")
        e.set_edit_pos(11)
        self.ktest(
            "within very long cursor widget",
            "page up",
            [S(""), e, T("\n")],
            1,
            -6,
            1,
            -2,
            (2, 0),
        )

        self.ktest(
            "pathological cursor widget",
            "page up",
            [T(""), E("\n\n\n\n\n\n\n\n", "ab"), T("")],
            1,
            -5,
            0,
            0,
            None,
        )

        e = E("", "\nab\n\n\n\n\ncd\n")
        e.set_edit_pos(10)
        self.ktest(
            "very long cursor widget snap",
            "page up",
            [T(""), e, T("\n")],
            1,
            -5,
            1,
            0,
            (2, 1),
        )

        self.ktest(
            "slight scroll selectable",
            "page up",
            [T("\n"), S("\n"), T(""), S(""), T("\n\n\n"), S("")],
            5,
            4,
            3,
            0,
            None,
        )

        self.ktest(
            "scroll into snap region",
            "page up",
            [T("\n"), S("\n"), T(""), T(""), T("\n\n\n"), S("")],
            5,
            4,
            1,
            0,
            None,
        )

        self.ktest(
            "mid scroll short",
            "page up",
            [T("\n"), T(""), T(""), S(""), T(""), T("\n"), S(""), T("\n")],
            6,
            2,
            3,
            1,
            None,
        )

        self.ktest(
            "mid scroll long",
            "page up",
            [T("\n"), S(""), T(""), S(""), T(""), T("\n"), S(""), T("\n")],
            6,
            2,
            1,
            0,
            None,
        )

        self.ktest(
            "mid scroll perfect",
            "page up",
            [T("\n"), S(""), S(""), S(""), T(""), T("\n"), S(""), T("\n")],
            6,
            2,
            2,
            0,
            None,
        )

        self.ktest(
            "cursor move up fail short",
            "page up",
            [T("\n"), T("\n"), E("", "\nab"), T(""), T("")],
            2,
            1,
            2,
            4,
            (0, 4),
        )

        self.ktest(
            "cursor force fail short",
            "page up",
            [T("\n"), T("\n"), E("\n", "ab"), T(""), T("")],
            2,
            1,
            0,
            0,
            None,
        )

        odd_e = E("", "hi\nab")
        odd_e.set_edit_pos(2)
        # disble cursor movement in odd_e object
        odd_e.move_cursor_to_coords = lambda s, c, xy: 0
        self.ktest(
            "cursor force fail long",
            "page up",
            [odd_e, T("\n"), T("\n"), T("\n"), S(""), T("\n")],
            4,
            2,
            1,
            -1,
            None,
        )

        self.ktest(
            "prefer not cut off",
            "page up",
            [S("\n"), T("\n"), S(""), T("\n\n"), S(""), T("\n")],
            4,
            2,
            2,
            1,
            None,
        )

        self.ktest(
            "allow cut off",
            "page up",
            [S("\n"), T("\n"), T(""), T("\n\n"), S(""), T("\n")],
            4,
            2,
            0,
            -1,
            None,
        )

        self.ktest(
            "at top fail",
            "page up",
            [T("\n\n"), T("\n"), T("\n\n\n")],
            0,
            0,
            0,
            0,
            None,
        )

        self.ktest(
            "all visible fail",
            "page up",
            [T("a"), T("\n")],
            0,
            0,
            0,
            0,
            None,
        )

        self.ktest(
            "current ok fail",
            "page up",
            [T("\n\n"), S("hi")],
            1,
            3,
            1,
            3,
            None,
        )

        self.ktest(
            "all visible choose top selectable",
            "page up",
            [T(""), S("a"), S("b"), S("c")],
            3,
            3,
            1,
            1,
            None,
        )

        self.ktest(
            "bring in edge choose top",
            "page up",
            [S("b"), T("-"), S("-"), T("c"), S("d"), T("-")],
            4,
            3,
            0,
            0,
            None,
        )

        self.ktest(
            "bring in edge choose top selectable",
            "page up",
            [T("b"), S("-"), S("-"), T("c"), S("d"), T("-")],
            4,
            3,
            1,
            1,
            None,
        )

    def test4_page_down(self):
        T, S, E = urwid.Text, SelectableText, urwid.Edit

        self.ktest(
            "unselectable aligned to aligned",
            "page down",
            [T("\n\n"), T("\n"), T(""), T("\n\n"), T("\n"), T("")],
            2,
            4,
            4,
            3,
            None,
        )

        self.ktest(
            "unselectable unaligned to aligned",
            "page down",
            [T("\n\n"), T("\n"), T("\n"), T("\n"), T("\n"), T("")],
            2,
            4,
            4,
            3,
            None,
        )

        self.ktest(
            "selectable to unselectable",
            "page down",
            [T("\n\n"), S("\n"), T("\n"), T("\n"), T("\n"), T("")],
            1,
            2,
            4,
            4,
            None,
        )

        self.ktest(
            "selectable to cut off selectable",
            "page down",
            [T("\n\n"), S("\n"), T("\n"), T("\n"), S("\n\n")],
            1,
            2,
            4,
            3,
            None,
        )

        self.ktest(
            "seletable to selectable",
            "page down",
            [T("\n\n"), S("\n"), T("\n"), S("\n"), T("\n\n")],
            1,
            1,
            3,
            2,
            None,
        )

        self.ktest(
            "within very long selectable",
            "page down",
            [T("\n"), S("\n\n\n\n\n\n\n\n"), S("")],
            1,
            2,
            1,
            -3,
            None,
        )

        e = E("", "\nab\n\n\n\n\ncd\n\n")
        e.set_edit_pos(2)
        self.ktest(
            "within very long cursor widget",
            "page down",
            [T("\n"), e, S("")],
            1,
            2,
            1,
            -2,
            (1, 4),
        )

        odd_e = E("", "ab\n\n\n\n\n\n\n\n\n")
        odd_e.set_edit_pos(1)
        # disble cursor movement in odd_e object
        odd_e.move_cursor_to_coords = lambda s, c, xy: 0
        self.ktest(
            "pathological cursor widget",
            "page down",
            [T(""), odd_e, T("")],
            1,
            1,
            2,
            4,
            None,
        )

        e = E("", "\nab\n\n\n\n\ncd\n")
        e.set_edit_pos(2)
        self.ktest(
            "very long cursor widget snap",
            "page down",
            [T("\n"), e, T("")],
            1,
            2,
            1,
            -3,
            (1, 3),
        )

        self.ktest(
            "slight scroll selectable",
            "page down",
            [S(""), T("\n\n\n"), S(""), T(""), S("\n"), T("\n")],
            0,
            0,
            2,
            4,
            None,
        )

        self.ktest(
            "scroll into snap region",
            "page down",
            [S(""), T("\n\n\n"), T(""), T(""), S("\n"), T("\n")],
            0,
            0,
            4,
            3,
            None,
        )

        self.ktest(
            "mid scroll short",
            "page down",
            [T("\n"), S(""), T("\n"), T(""), S(""), T(""), T(""), T("\n")],
            1,
            2,
            4,
            3,
            None,
        )

        self.ktest(
            "mid scroll long",
            "page down",
            [T("\n"), S(""), T("\n"), T(""), S(""), T(""), S(""), T("\n")],
            1,
            2,
            6,
            4,
            None,
        )

        self.ktest(
            "mid scroll perfect",
            "page down",
            [T("\n"), S(""), T("\n"), T(""), S(""), S(""), S(""), T("\n")],
            1,
            2,
            5,
            4,
            None,
        )

        e = E("", "hi\nab")
        e.set_edit_pos(1)
        self.ktest(
            "cursor move up fail short",
            "page down",
            [T(""), T(""), e, T("\n"), T("\n")],
            2,
            1,
            2,
            -1,
            (1, 0),
        )

        odd_e = E("", "hi\nab")
        odd_e.set_edit_pos(1)
        # disble cursor movement in odd_e object
        odd_e.move_cursor_to_coords = lambda s, c, xy: 0
        self.ktest(
            "cursor force fail short",
            "page down",
            [T(""), T(""), odd_e, T("\n"), T("\n")],
            2,
            2,
            4,
            3,
            None,
        )

        self.ktest(
            "cursor force fail long",
            "page down",
            [T("\n"), S(""), T("\n"), T("\n"), T("\n"), E("hi\n", "ab")],
            1,
            2,
            4,
            4,
            None,
        )

        self.ktest(
            "prefer not cut off",
            "page down",
            [T("\n"), S(""), T("\n\n"), S(""), T("\n"), S("\n")],
            1,
            2,
            3,
            3,
            None,
        )

        self.ktest(
            "allow cut off",
            "page down",
            [T("\n"), S(""), T("\n\n"), T(""), T("\n"), S("\n")],
            1,
            2,
            5,
            4,
            None,
        )

        self.ktest(
            "at bottom fail",
            "page down",
            [T("\n\n"), T("\n"), T("\n\n\n")],
            2,
            1,
            2,
            1,
            None,
        )

        self.ktest(
            "all visible fail",
            "page down",
            [T("a"), T("\n")],
            1,
            1,
            1,
            1,
            None,
        )

        self.ktest(
            "current ok fail",
            "page down",
            [S("hi"), T("\n\n")],
            0,
            0,
            0,
            0,
            None,
        )

        self.ktest(
            "all visible choose last selectable",
            "page down",
            [S("a"), S("b"), S("c"), T("")],
            0,
            0,
            2,
            2,
            None,
        )

        self.ktest(
            "bring in edge choose last",
            "page down",
            [T("-"), S("d"), T("c"), S("-"), T("-"), S("b")],
            1,
            1,
            5,
            4,
            None,
        )

        self.ktest(
            "bring in edge choose last selectable",
            "page down",
            [T("-"), S("d"), T("c"), S("-"), S("-"), T("b")],
            1,
            1,
            4,
            3,
            None,
        )


class ZeroHeightContentsTest(unittest.TestCase):
    def test_listbox_pile(self):
        lb = urwid.ListBox(urwid.SimpleListWalker([urwid.Pile([])]))
        size = (2, 5)
        canvas = lb.render(size, focus=True)
        self.assertEqual([b"  ", b"  ", b"  ", b"  ", b"  "], canvas.text)

    def test_listbox_text_pile_page_down(self):
        lb = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("above"), urwid.Pile([])]))
        size = (7, 5)
        lb.keypress(size, "page down")
        self.assertEqual(lb.focus_position, 0)
        lb.keypress(size, "page down")  # second one caused ListBox failure
        self.assertEqual(lb.focus_position, 0)
        canvas = lb.render(size, focus=True)
        self.assertEqual([b"above  ", b"       ", b"       ", b"       ", b"       "], canvas.text)

    def test_listbox_text_pile_page_up(self):
        lb = urwid.ListBox(urwid.SimpleListWalker([urwid.Pile([]), urwid.Text("below")]))
        size = (7, 5)
        lb.set_focus(1)
        lb.keypress(size, "page up")
        self.assertEqual(lb.focus_position, 1)
        lb.keypress(size, "page up")  # second one caused pile failure
        self.assertEqual(lb.focus_position, 1)
        canvas = lb.render(size, focus=True)
        self.assertEqual([b"below  ", b"       ", b"       ", b"       ", b"       "], canvas.text)

    def test_listbox_text_pile_down(self):
        sp = urwid.Pile([])
        sp.selectable = lambda: True  # abuse our Pile
        lb = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("above"), sp]))
        size = (7, 5)
        lb.keypress(size, "down")
        self.assertEqual(lb.focus_position, 0)
        lb.keypress(size, "down")
        self.assertEqual(lb.focus_position, 0)
        canvas = lb.render(size, focus=True)
        self.assertEqual([b"above  ", b"       ", b"       ", b"       ", b"       "], canvas.text)

    def test_listbox_text_pile_up(self):
        sp = urwid.Pile([])
        sp.selectable = lambda: True  # abuse our Pile
        lb = urwid.ListBox(urwid.SimpleListWalker([sp, urwid.Text("below")]))
        size = (7, 5)
        lb.set_focus(1)
        lb.keypress(size, "up")
        self.assertEqual(lb.focus_position, 1)
        lb.keypress(size, "up")
        self.assertEqual(lb.focus_position, 1)
        canvas = lb.render(size, focus=True)
        self.assertEqual([b"below  ", b"       ", b"       ", b"       ", b"       "], canvas.text)

    def test_listbox_all_zero_rows_keys(self) -> None:
        """Keys over a body with no visible rows leave the ListBox in a state it can render."""
        size = (2, 5)
        for key, expected_focus in (("page up", 2), ("page down", 2), ("up", 2), ("down", 2), ("home", 0), ("end", 4)):
            with self.subTest(key=key):
                lb = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Pile([]) for _ in range(5)]))
                lb.focus_position = 2
                lb.keypress(size, key)
                self.assertEqual([b"  "] * 5, lb.render(size, focus=True).text)
                self.assertEqual(expected_focus, lb.focus_position)


class PageDownAboveTopTest(unittest.TestCase):
    def test_page_down_does_not_raise(self):
        # Two-row rows so the four-item list does not fit the viewport at once.
        lb = urwid.ListBox(
            urwid.SimpleListWalker(
                [
                    urwid.Text("a0\nb0"),
                    SelectableText("a1\nb1"),
                    urwid.Text("a2\nb2"),
                    urwid.Text("a3\nb3"),
                ]
            )
        )
        size = (7, 4)
        lb.set_focus(0)
        lb.render(size, focus=True)
        lb.keypress(size, "page down")  # used to raise ListBoxError
        self.assertEqual(lb.focus_position, 3)
        canvas = lb.render(size, focus=True)
        self.assertEqual([b"a2     ", b"b2     ", b"a3     ", b"b3     "], canvas.text)
        # a second page down at the bottom is a no-op, not a crash
        lb.keypress(size, "page down")
        self.assertEqual(lb.focus_position, 3)


class ListBoxMirroredKeysTest(unittest.TestCase):
    """Up and page up act on a body as down and page down act on the same body upside down."""

    def test_reaches_widget_that_grows_in_focus(self) -> None:
        """A widget 0 rows high out of focus is reached when it scrolls in from outside the view."""
        size = (10, 3)
        # (key, the lines of the text between the start and the target, start position, target position)
        for key, gap, start, target in (
            ("down", "a\nb\nc\nd\ne", 0, 2),
            ("up", "a\nb\nc\nd\ne", 3, 1),
            ("page down", "a\nb\nc", 0, 2),
            ("page up", "a\nb\nc", 3, 1),
        ):
            with self.subTest(key=key):
                body = [
                    urwid.Button("x"),
                    urwid.Text(gap),
                    FocusHeightWidget(unfocused_rows=0, focused_rows=1),
                    urwid.Text("end"),
                ]
                if start:
                    body.reverse()
                lb = urwid.ListBox(urwid.SimpleFocusListWalker(body))
                lb.focus_position = start
                visited = []
                for _ in range(len(body) * 3):
                    lb.render(size, focus=True)
                    if lb.keypress(size, key) is not None:
                        break
                    visited.append(lb.focus_position)
                self.assertIn(target, visited)

    def test_cursor_fallback_passes_over_zero_height_widget(self) -> None:
        """A cursor that keeps the focus from scrolling moves the focus past a 0-height widget, not onto it."""
        size = (8, 1)
        for key, body, start, inset, expected in (
            (
                "up",
                [SelectableText("3a"), urwid.Pile([]), FocusHeightWidget(focused_rows=4, cursor_row=2)],
                2,
                -2,
                0,
            ),
            (
                "down",
                [FocusHeightWidget(focused_rows=4, cursor_row=1), urwid.Pile([]), SelectableText("3a")],
                0,
                -1,
                2,
            ),
        ):
            with self.subTest(key=key):
                lb = urwid.ListBox(urwid.SimpleFocusListWalker(body))
                lb.change_focus(size, start, inset)
                lb.render(size, focus=True)
                self.assertIsNone(lb.keypress(size, key))
                self.assertEqual(expected, lb.focus_position)
                self.assertEqual([b"3a      "], lb.render(size, focus=True).text)

    def test_cursor_fallback_stops_at_focus_on_wrapping_body(self) -> None:
        """A wrapping body that leads back to the focus past 0-height widgets leaves the view where it is."""
        size = (10, 6)
        for key, cursor_row, shift in (("up", 6, -1), ("down", 3, -4)):
            with self.subTest(key=key):
                body = [
                    FocusHeightWidget(unfocused_rows=10, focused_rows=10, cursor_row=cursor_row),
                    FocusHeightWidget(unfocused_rows=2, focused_rows=0),
                ]
                lb = urwid.ListBox(urwid.SimpleFocusListWalker(body, wrap_around=True))
                lb.render(size, focus=True)
                lb.shift_focus(size, shift)
                before = lb.get_focus_offset_inset(size)
                self.assertIsNone(lb.keypress(size, key))
                self.assertEqual(0, lb.focus_position)
                self.assertEqual(before, lb.get_focus_offset_inset(size))

    def test_page_up_keeps_focus_offset_in_view(self) -> None:
        """Page up onto a widget below the new view stores the row it is drawn on, as page down does above it."""
        size = (8, 6)
        lb = urwid.ListBox(
            urwid.SimpleFocusListWalker(
                [
                    SelectableText("0a\n0b\n0c\n0d"),
                    urwid.Text("1a\n1b\n1c"),
                    urwid.Text("2a\n2b\n2c"),
                    SelectableText("3a"),
                    urwid.Text("4a\n4b"),
                ]
            )
        )
        lb.change_focus(size, 4, 0)
        lb.render(size, focus=True)
        lb.keypress(size, "page up")
        self.assertEqual(3, lb.focus_position)
        self.assertEqual((5, 0), lb.get_focus_offset_inset(size))
        self.assertEqual(5, lb.calculate_visible(size, focus=True).middle.offset)


class ListBoxSetBodyTest(unittest.TestCase):
    def test_signal_connected(self):
        lb = urwid.ListBox([])
        lb.body = urwid.SimpleListWalker([])
        self.assertEqual(
            lb.body._urwid_signals["modified"][0][1],
            urwid.ListBox._invalidate,
            "outdated canvas cache reuse after ListWalker's contents modified",
        )


def _flow_body() -> list[urwid.Widget]:
    """Return widgets of different heights at width 5, the last two selectable."""
    return [urwid.Text("one two"), urwid.Divider(), urwid.CheckBox("x"), urwid.Edit("", "abc def")]


class ListBoxFlowSizeTest(unittest.TestCase):
    """A ListBox rendered at a flow size shows all its widgets; its sizing is BOX unless flow is set."""

    def test_sizing_stays_box(self) -> None:
        """Containers keep laying a ListBox out as a box widget."""
        self.assertEqual(frozenset((urwid.BOX,)), urwid.ListBox(_flow_body()).sizing())

    def test_sizing_follows_flow_and_the_body(self) -> None:
        """With flow set, FLOW is reported only over a body that reports its length and does not wrap around."""
        box_flow = frozenset((urwid.BOX, urwid.FLOW))
        box = frozenset((urwid.BOX,))
        for walker_class in (urwid.SimpleListWalker, urwid.SimpleFocusListWalker, urwid.SimpleFocusDequeWalker):
            with self.subTest(walker=walker_class.__name__):
                self.assertEqual(box_flow, urwid.ListBox(walker_class([urwid.Text("a")]), flow=True).sizing())

        wrapping = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")], wrap_around=True), flow=True)
        self.assertEqual(box, wrapping.sizing())
        wrapping.body.wrap_around = False
        self.assertEqual(box_flow, wrapping.sizing())
        replaced = urwid.ListBox([urwid.Text("a")], flow=True)
        replaced.body = urwid.SimpleListWalker([urwid.Text("a")], wrap_around=True)
        self.assertEqual(box, replaced.sizing())

        with self.assertWarns(DeprecationWarning):
            duck = urwid.ListBox(DuckTypedWalker([urwid.Text("a")]), flow=True)
        self.assertEqual(box, duck.sizing())
        duck.body = urwid.SimpleListWalker([urwid.Text("a")])
        self.assertEqual(box_flow, duck.sizing())
        sized = urwid.ListBox([urwid.Text("a")], flow=True)
        with self.assertWarns(DeprecationWarning):
            sized.body = DuckTypedWalker([urwid.Text("a")])
        self.assertEqual(box, sized.sizing())

    def test_flow_attribute(self) -> None:
        """Setting flow changes the sizing a parent Pile reports and redraws it at a flow size."""
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(f"item{i}") for i in range(3)]))
        pile = urwid.Pile([("weight", 1, lbox), ("pack", urwid.Text("end"))])
        self.assertEqual(["item0 ", "end   "], urwid.testing.render_text(pile, (6, 2)))
        self.assertNotIn(urwid.FLOW, pile.sizing())
        lbox.flow = True
        self.assertIn(urwid.FLOW, pile.sizing())
        self.assertEqual(["item0 ", "item1 ", "item2 ", "end   "], urwid.testing.render_text(pile, (6,)))
        self.assertIs(True, vars(lbox)["flow"])

    def test_in_flow_columns(self) -> None:
        """In a Columns rendered at a flow size, a ListBox with flow set takes the rows of its widgets."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text(f"item{i}") for i in range(4)]), flow=True)
        columns = urwid.Columns([lbox, urwid.Text("a\nb")])
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            self.assertEqual(
                ["item0 a     ", "item1 b     ", "item2       ", "item3       "],
                urwid.testing.render_text(columns, (12,)),
            )

    def test_check_flow_sizing(self) -> None:
        """A flow render has the rows that rows() reports, and the cursor that get_cursor_coords() reports.

        With flow set, every sizing mode renders the size it reports.
        """
        for widgets in ([], [urwid.Text("hello")], [urwid.Text("hello"), urwid.Edit("> ", "ab")]):
            with self.subTest(count=len(widgets)):
                urwid.testing.check_flow_sizing(urwid.ListBox(urwid.SimpleListWalker(widgets)))
                urwid.testing.check_sizing(urwid.ListBox(urwid.SimpleListWalker(widgets), flow=True), cols=10)

    def test_rows(self) -> None:
        """The rows are those of all widgets, whatever the focus position and the focus flag."""
        widgets = _flow_body()
        expected = sum(widget.rows((5,)) for widget in widgets)
        lbox = urwid.ListBox(urwid.SimpleListWalker(widgets))
        for position in range(len(widgets)):
            for focus in (False, True):
                with self.subTest(position=position, focus=focus):
                    lbox.focus_position = position
                    self.assertEqual(expected, lbox.rows((5,), focus))
        self.assertEqual(0, urwid.ListBox([]).rows((5,)))

    def test_rows_wrapping_body(self) -> None:
        """A body that wraps around has no flow rows."""
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")], wrap_around=True))
        with self.assertRaises(urwid.ListBoxError):
            lbox.rows((5,))

    def test_render_equals_box_render(self) -> None:
        """A flow render equals the box render at the flow rows."""
        for position in (0, 3):
            with self.subTest(position=position):
                lbox = urwid.ListBox(urwid.SimpleListWalker(_flow_body()))
                lbox.focus_position = position
                rows = lbox.rows((5,), True)
                flow_text = urwid.testing.render_text(lbox, (5,), focus=True)
                self.assertEqual(rows, len(flow_text))
                self.assertEqual(urwid.testing.render_text(lbox, (5, rows), focus=True), flow_text)

    def test_input_at_a_flow_size(self) -> None:
        """Keys, clicks and the cursor work at a flow size."""
        lbox = urwid.ListBox(urwid.SimpleListWalker(_flow_body()))
        lbox.render((10,), focus=True)
        self.assertEqual(2, lbox.focus_position)  # the first selectable widget

        self.assertEqual([], urwid.testing.press(lbox, (10,), "down"))
        self.assertEqual(3, lbox.focus_position)
        canvas = lbox.render((10,), focus=True)
        self.assertEqual(canvas.cursor, lbox.get_cursor_coords((10,)))

        checkbox = lbox.body[2]
        self.assertTrue(urwid.testing.click(lbox, (10,), 0, 2))
        self.assertEqual(2, lbox.focus_position)
        self.assertTrue(checkbox.state)

    def test_tree_list_box_keys_at_a_flow_size(self) -> None:
        """TreeListBox moves the focus to the parent at a flow size.

        With flow set, it reports FLOW only over a TreeWalker that reports its length,
        since a TreeWalker can generate children without end.
        """

        class Leaf(urwid.TreeNode):
            """Leaf node shown as a TreeWidget."""

            def load_widget(self) -> urwid.TreeWidget:
                return urwid.TreeWidget(self)

            def get_display_text(self) -> str:
                """Return the label of the node."""
                return "leaf"

        class Root(urwid.ParentNode):
            """Root node with one leaf."""

            def load_widget(self) -> urwid.TreeWidget:
                return urwid.TreeWidget(self)

            def get_display_text(self) -> str:
                """Return the label of the node."""
                return "root"

            def load_child_keys(self) -> list[int]:
                return [0]

            def load_child_node(self, key: int) -> Leaf:
                return Leaf(None, parent=self, key=key, depth=1)

        class SizedTreeWalker(urwid.TreeWalker):
            """TreeWalker that reports the length of a tree known to be finite."""

            def __len__(self) -> int:
                return 2

        root = Root(None)
        tree = urwid.TreeListBox(urwid.TreeWalker(root))
        self.assertEqual(len(urwid.testing.render_text(tree, (10,))), tree.rows((10,)))
        tree.focus_position = root.get_child_node(0)
        self.assertEqual([], urwid.testing.press(tree, (10,), "left"))
        self.assertIs(root, tree.focus_position)

        self.assertEqual(frozenset((urwid.BOX,)), urwid.TreeListBox(urwid.TreeWalker(root), flow=True).sizing())
        sized = urwid.TreeListBox(SizedTreeWalker(root), flow=True)
        self.assertEqual(frozenset((urwid.BOX, urwid.FLOW)), sized.sizing())
        urwid.testing.check_sizing(sized, cols=10)


class ListBoxConsumerApiTest(unittest.TestCase):
    def test_simple_list_walker_clear_and_append(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Text("old")])
        listbox = urwid.ListBox(walker)

        walker.clear()
        walker.append(urwid.AttrMap(urwid.Text("new"), None))

        self.assertEqual(1, len(listbox))
        self.assertEqual(0, listbox.focus_position)
        self.assertEqual("new", listbox.focus.original_widget.text)

    def test_set_focus_and_len(self) -> None:
        items = [urwid.Text(str(idx)) for idx in range(3)]
        listbox = urwid.ListBox(urwid.SimpleListWalker(items))

        listbox.set_focus(2)
        self.assertEqual(2, listbox.focus_position)
        self.assertIs(items[2], listbox.focus)
        self.assertEqual(3, len(listbox))
        self.assertEqual([items[2]], listbox.get_focus_widgets())

    def test_focus_position_setter_calls_overridden_set_focus(self) -> None:
        calls: list[int] = []

        class RecordingListBox(urwid.ListBox):
            def set_focus(self, position, coming_from=None):
                calls.append(position)
                super().set_focus(position, coming_from)

        listbox = RecordingListBox(urwid.SimpleFocusListWalker([urwid.Text(str(idx)) for idx in range(3)]))
        listbox.focus_position = 1
        listbox.keypress((10, 3), "end")
        self.assertEqual([1, 2], calls)
        self.assertEqual(2, listbox.focus_position)


class DuckTypedWalker:
    """Minimal duck-typed ListWalker-like object (not a ListWalker subclass)."""

    def __init__(self, widgets):
        self._widgets = widgets
        self._focus = 0

    def get_focus(self):
        if not self._widgets:
            return None, None
        return self._widgets[self._focus], self._focus

    def get_next(self, position):
        pos = position + 1
        if pos >= len(self._widgets):
            return None, None
        return self._widgets[pos], pos

    def get_prev(self, position):
        pos = position - 1
        if pos < 0:
            return None, None
        return self._widgets[pos], pos

    def set_focus(self, position):
        self._focus = position


class V1ProtocolWalker(urwid.ListWalker):
    """ListWalker subclass without a ``__getitem__()``, to exercise the v1 contents protocol."""

    def __init__(self, widgets):
        self._widgets = widgets
        self.focus = 0

    def get_focus(self):
        if not self._widgets:
            return None, None
        return self._widgets[self.focus], self.focus

    def get_next(self, position):
        pos = position + 1
        if pos >= len(self._widgets):
            return None, None
        return self._widgets[pos], pos

    def get_prev(self, position):
        pos = position - 1
        if pos < 0:
            return None, None
        return self._widgets[pos], pos

    def set_focus(self, position):
        self.focus = position
        self._modified()


class EmptyNoPositionsWalker(urwid.ListWalker):
    """ListWalker subclass without positions() that can also be empty.

    urwid.TreeWalker always has a focus node and cannot represent "no widgets",
    so it cannot be used for this specific empty-body case.
    """

    def get_focus(self):
        return None, None


class ListBoxInitAndBodySetterTest(unittest.TestCase):
    def test_init_duck_typed_body_warns(self):
        widgets = [urwid.Text("a"), urwid.Text("b")]
        walker = DuckTypedWalker(widgets)
        with self.assertWarns(DeprecationWarning):
            lbox = urwid.ListBox(walker)
        self.assertIs(lbox.body, walker)
        # non-ListWalker body has no "modified" signal, so caching is disabled
        canvas = lbox.render((4, 2), focus=True)
        self.assertEqual([b"a   ", b"b   "], canvas.text)

    def test_body_setter_duck_typed_warns(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        walker = DuckTypedWalker([urwid.Text("x")])
        with self.assertWarns(DeprecationWarning):
            lbox.body = walker
        self.assertIs(lbox.body, walker)

    def test_body_setter_plain_iterable(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        lbox.body = [urwid.Text("x"), urwid.Text("y")]
        self.assertIsInstance(lbox.body, urwid.SimpleListWalker)
        self.assertEqual(2, len(lbox.body))

    def test_length_hint_sized(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(str(i)) for i in range(3)]))
        self.assertEqual(3, lbox.__length_hint__())

    def test_length_hint_not_sized(self):
        class TestWalker(urwid.ListWalker):
            @property
            def contents(self):
                return self

            @staticmethod
            def next_position(position: int) -> tuple[urwid.Text, int]:
                return urwid.Text(str(position)), position

            @staticmethod
            def prev_position(position: int) -> tuple[urwid.Text, int]:
                return urwid.Text(str(position)), position

        lbox = urwid.ListBox(TestWalker())
        with self.assertRaises(AttributeError):
            lbox.__length_hint__


class ListBoxScrollProtocolTest(unittest.TestCase):
    def test_check_support_scrolling_missing_methods(self):
        class NoGetPrevWalker:
            def __init__(self, widgets):
                self._widgets = widgets
                self._focus = 0

            def get_focus(self):
                return self._widgets[self._focus], self._focus

            def get_next(self, position):
                return None, None

            def set_focus(self, position):
                self._focus = position

        with self.assertWarns(DeprecationWarning):
            lbox = urwid.ListBox(NoGetPrevWalker([urwid.Text("a")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.rows_max()

    def test_check_support_scrolling_not_sized(self):
        with self.assertWarns(DeprecationWarning):
            lbox = urwid.ListBox(DuckTypedWalker([urwid.Text("a")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.get_scrollpos()

    def test_check_support_scrolling_wrap_around(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a"), urwid.Text("b")], wrap_around=True))
        with self.assertRaises(urwid.ListBoxError):
            lbox.get_first_visible_pos((4, 5))

    def test_check_support_scrolling_wraps_without_flag(self):
        """A walker that wraps around without a ``wrap_around`` attribute is refused instead of walked forever."""

        class WrappingWalker(urwid.ListWalker):
            """Wrap around with unhashable positions, and fail the test instead of hanging."""

            def __init__(self, widgets: list[urwid.Text]) -> None:
                self._widgets = widgets
                self._focus = 0
                self.steps = 0

            def __len__(self) -> int:
                return len(self._widgets)

            def _step(self, position: list[int], step: int) -> tuple[urwid.Text, list[int]]:
                self.steps += 1
                if self.steps > 1000:
                    raise AssertionError("ListBox walks the wrapped body forever")
                index = (position[0] + step) % len(self._widgets)
                return self._widgets[index], [index]

            def get_focus(self) -> tuple[urwid.Text, list[int]]:
                return self._widgets[self._focus], [self._focus]

            def set_focus(self, position: list[int]) -> None:
                self._focus = position[0]
                self._modified()

            def get_next(self, position: list[int]) -> tuple[urwid.Text, list[int]]:
                return self._step(position, 1)

            def get_prev(self, position: list[int]) -> tuple[urwid.Text, list[int]]:
                return self._step(position, -1)

        size = (4, 5)
        for name, call in (
            ("rows_max", lambda lbox: lbox.rows_max(size)),
            ("get_scrollpos", lambda lbox: lbox.get_scrollpos(size)),
            ("set_scrollpos", lambda lbox: (lbox.render(size), lbox.set_scrollpos(0))),
            ("get_first_visible_pos", lambda lbox: lbox.get_first_visible_pos(size)),
            ("ScrollBar.render", lambda lbox: urwid.ScrollBar(lbox).render((5, 5))),
        ):
            with self.subTest(name):
                lbox = urwid.ListBox(WrappingWalker([urwid.Text(str(i)) for i in range(20)]))
                with self.assertRaises(urwid.ListBoxError):
                    call(lbox)

    def test_scroll_protocol_empty_body(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertEqual(0, lbox.get_scrollpos((4, 5)))
        self.assertEqual(0, lbox.get_first_visible_pos((4, 5)))
        self.assertEqual(1, lbox.get_visible_amount((4, 5)))

    def test_set_scrollpos(self) -> None:
        """The view starts at the requested row, and the focus stays while any of its rows is in view."""
        size = (5, 3)
        # Rows: items 0-4 one row each (rows 0-4), item 5 three rows (rows 5-7), items 6-9 one row each (rows 8-11).
        texts = [*map(str, range(5)), "5a\n5b\n5c", *map(str, range(6, 10))]
        for start_focus, position, expected_top, expected_focus in (
            (0, 0, 0, 0),  # nothing moves
            (0, 1, 1, 1),  # the focus left above: the first widget in view takes it
            (0, 4, 4, 4),
            (0, 6, 6, 5),  # the first widget in view is cut by one row
            (0, 100, 9, 7),  # limited to the last full view
            (5, 7, 7, 5),  # the last row of the focus is still in view
            (9, 7, 7, 7),  # the focus left below: the last widget in view takes it
            (9, 2, 2, 4),
            (9, -5, 0, 2),
        ):
            with self.subTest(start_focus=start_focus, position=position):
                lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(text) for text in texts]))
                lbox.set_focus(start_focus)
                lbox.render(size)
                lbox.set_scrollpos(position)
                self.assertEqual(expected_focus, lbox.focus_position)
                canvas = lbox.render(size)
                self.assertEqual(expected_top, lbox.get_scrollpos(size))
                self.assertEqual(
                    tuple(row.ljust(size[0]) for row in "\n".join(texts).splitlines()[expected_top : expected_top + 3]),
                    canvas.decoded_text,
                )

    def test_set_scrollpos_selectable(self) -> None:
        """A focus that leaves the view goes to the selectable widget nearest the edge it left by."""
        size = (5, 3)
        # Items 0, 1, 5 and 9 are selectable, the others are not; each item takes one row.
        selectable = {0, 1, 5, 9}
        for start_focus, position, expected_focus in (
            (0, 3, 5),  # the focus left above: the first selectable widget from the top of the view
            (0, 2, 2),  # no selectable widget in the view: the first widget in it
            (9, 0, 1),  # the focus left below: the first selectable widget from the bottom of the view
            (9, 4, 5),
        ):
            with self.subTest(start_focus=start_focus, position=position):
                lbox = urwid.ListBox(
                    urwid.SimpleListWalker(
                        [SelectableText(str(i)) if i in selectable else urwid.Text(str(i)) for i in range(10)]
                    )
                )
                lbox.set_focus(start_focus)
                lbox.render(size)
                lbox.set_scrollpos(position)
                lbox.render(size)
                self.assertEqual((position, expected_focus), (lbox.get_scrollpos(size), lbox.focus_position))

    def test_set_scrollpos_after_pending_focus(self) -> None:
        """A focus placement still pending from before does not move the view away from the requested row."""
        size = (5, 3)
        for name, pending, position in (
            ("set_focus", lambda lbox: lbox.set_focus(6, coming_from="above"), 5),
            ("valign middle", lambda lbox: lbox.set_focus_valign("middle"), 10),
            ("valign bottom", lambda lbox: lbox.set_focus_valign("bottom"), 5),
        ):
            with self.subTest(name):
                lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(str(i)) for i in range(20)]))
                lbox.render(size)
                pending(lbox)
                lbox.set_scrollpos(position)
                lbox.render(size)
                self.assertEqual(position, lbox.get_scrollpos(size))

    def test_set_scrollpos_without_scrolling(self) -> None:
        """A body that fits, an empty body, or a ListBox not rendered yet keeps its view and its focus."""
        for texts, render in ((["0", "1"], True), ([], True), ([str(i) for i in range(10)], False)):
            with self.subTest(texts=texts, render=render):
                lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(text) for text in texts]))
                if texts:
                    lbox.set_focus(1)
                if render:
                    lbox.render((5, 3))
                lbox.set_scrollpos(5)
                if texts:
                    self.assertEqual(1, lbox.focus_position)
                self.assertEqual(0, lbox.get_scrollpos((5, 3)))

    def test_scroll_protocol_focus_at_top(self):
        # focus at position 0 means nothing is above it, so top.fill is empty
        # and get_scrollpos()/get_first_visible_pos() fall back to focus_pos.
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        size = (4, 5)
        self.assertEqual(0, lbox.get_scrollpos(size))
        self.assertEqual(0, lbox.get_first_visible_pos(size))

    def test_rows_max_no_focus(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertEqual(0, lbox.rows_max((4, 5)))

    def test_rows_max_reset_when_body_changes(self) -> None:
        """A walker modification or a new body is reflected by the next ``rows_max()`` without a size."""
        walker = urwid.SimpleListWalker([urwid.Text("a"), urwid.Text("b")])
        lbox = urwid.ListBox(walker)
        self.assertEqual(2, lbox.rows_max((5, 3)))

        walker.append(urwid.Text("c"))
        self.assertEqual(3, lbox.rows_max())

        lbox.body = urwid.SimpleListWalker([urwid.Text("d")])
        self.assertEqual(1, lbox.rows_max())

    def test_rows_max_ignores_an_overridden_rows(self) -> None:
        """A subclass that defines its own rows() keeps the scroll measurement of the body."""

        class ShortListBox(urwid.ListBox):
            """ListBox that reports at most 3 rows as a flow widget."""

            _sizing = frozenset((urwid.BOX, urwid.FLOW))

            def rows(self, size: tuple[int], focus: bool = False) -> int:
                return min(len(self.body), 3)

        lbox = ShortListBox(urwid.SimpleListWalker([urwid.Text(str(i)) for i in range(10)]))
        self.assertEqual(10, lbox.rows_max((10, 3)))

    def test_rows_max_measures_the_focus_widget_in_focus(self) -> None:
        """The focus widget is measured in focus and the others out of focus, whatever the focus argument is."""

        class FocusHeightText(SelectableText):
            """Selectable Text that is one row taller in focus."""

            def rows(self, size: tuple[int], focus: bool = False) -> int:
                return super().rows(size, focus) + focus

        lbox = urwid.ListBox(urwid.SimpleListWalker([FocusHeightText("a") for _ in range(3)]))
        for focus in (False, True):
            with self.subTest(focus=focus):
                self.assertEqual(4, lbox.rows_max((5, 3), focus))

    def test_scroll_protocol(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.set_focus(10)
        size = (4, 5)

        pos = lbox.get_scrollpos(size)
        self.assertIsInstance(pos, int)

        rows = lbox.rows_max(size)
        self.assertIsInstance(rows, int)
        # second call without size hits the cached branch
        self.assertEqual(rows, lbox.rows_max())

        first_visible = lbox.get_first_visible_pos(size)
        self.assertIsInstance(first_visible, int)

        visible_amount = lbox.get_visible_amount(size)
        self.assertGreaterEqual(visible_amount, 1)

        self.assertFalse(lbox.require_relative_scroll((4, 10)))
        big_lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(str(i)) for i in range(100)]))
        self.assertTrue(big_lbox.require_relative_scroll((4, 2)))


class ListBoxRenderEmptyTest(unittest.TestCase):
    def test_render_empty_listbox(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        canvas = lbox.render((4, 5))
        self.assertEqual([b"    "] * 5, canvas.text)

    def test_render_row_count_mismatch(self):
        class BadRowsText(urwid.Text):
            def rows(self, size, focus=False):
                return super().rows(size, focus) + 1

        lbox = urwid.ListBox(urwid.SimpleListWalker([BadRowsText("a"), urwid.Text("b")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)

    def test_render_fill_above_row_count_mismatch(self):
        class BadRowsText(urwid.Text):
            def rows(self, size, focus=False):
                return super().rows(size, focus) + 1

        lbox = urwid.ListBox(urwid.SimpleListWalker([BadRowsText("a"), urwid.Text("b")]))
        lbox.set_focus(1)
        lbox.shift_focus((4, 10), 1)
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)

    def test_render_fill_below_row_count_mismatch(self):
        class BadRowsText(urwid.Text):
            def rows(self, size, focus=False):
                return super().rows(size, focus) + 1

        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a"), BadRowsText("b")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)

    def test_render_cursor_mismatch(self):
        class LyingCursorEdit(urwid.Edit):
            def render(self, size, focus=False):
                canvas = super().render(size, focus)
                if focus:
                    canvas = urwid.CompositeCanvas(canvas)
                    canvas.cursor = (0, 0)
                return canvas

        e = LyingCursorEdit("", "ab")
        lbox = urwid.ListBox(urwid.SimpleListWalker([e]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)

    def test_render_too_short_extra_widget(self):
        class FlakyNextWalker(urwid.ListWalker):
            """A ListWalker that claims there is nothing below the focus while calculate_visible() is filling the view.

            It then reveals a real, non-empty widget when render() double-checks afterwards --
            this simulates a buggy/inconsistent ListWalker implementation.
            """

            def __init__(self, widgets):
                self._widgets = widgets
                self.focus = 0
                self._calls = 0

            def get_focus(self):
                return self._widgets[self.focus], self.focus

            def get_next(self, position):
                self._calls += 1
                if self._calls <= 2:
                    return None, None
                pos = position + 1
                if pos >= len(self._widgets):
                    return None, None
                return self._widgets[pos], pos

            def get_prev(self, position):
                if position <= 0:
                    return None, None
                return self._widgets[position - 1], position - 1

            def set_focus(self, position):
                self.focus = position

        lbox = urwid.ListBox(FlakyNextWalker([urwid.Text("a"), urwid.Text("b")]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)

    def test_render_infinite_next_position_guard(self):
        class LoopingWalker(urwid.ListWalker):
            """Like FlakyNextWalker above,
            it claims there is nothing below the focus while calculate_visible() fills the view.

            On every subsequent call it keeps reporting the very same zero-row widget/position pair --
            simulating a buggy next_position() that never advances.
            """

            def __init__(self, widgets):
                self._widgets = widgets
                self.focus = 0
                self._calls = 0

            def get_focus(self):
                return self._widgets[self.focus], self.focus

            def get_next(self, position):
                self._calls += 1
                if self._calls <= 2:
                    return None, None
                return self._widgets[-1], len(self._widgets) - 1

            def get_prev(self, position):
                if position <= 0:
                    return None, None
                return self._widgets[position - 1], position - 1

            def set_focus(self, position):
                self.focus = position

        zero_rows = urwid.Pile([])
        zero_rows.selectable = lambda: False
        lbox = urwid.ListBox(LoopingWalker([urwid.Text("a"), zero_rows]))
        with self.assertRaises(urwid.ListBoxError):
            lbox.render((4, 5), focus=True)


class ListBoxFocusWhenEmptyTest(unittest.TestCase):
    """``focus_when_empty`` decides whether an empty ListBox is selectable."""

    def test_default_selectable_when_empty(self):
        """By default an empty ListBox accepts the focus, as before."""
        self.assertTrue(urwid.ListBox(urwid.SimpleFocusListWalker([])).selectable())

    def test_selectable_follows_body(self):
        """With ``focus_when_empty=False`` the result follows the body as rows come and go."""
        walker = urwid.SimpleFocusListWalker([])
        lbox = urwid.ListBox(walker, focus_when_empty=False)
        self.assertFalse(lbox.selectable())
        walker.append(urwid.Text("a"))
        self.assertTrue(lbox.selectable())
        walker.clear()
        self.assertFalse(lbox.selectable())

    def test_instance_selectable_flag_wins(self):
        """An instance that sets ``_selectable`` to False stays unselectable with rows."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text("a")]), focus_when_empty=False)
        lbox._selectable = False
        self.assertFalse(lbox.selectable())

    def test_container_skips_empty_listbox(self):
        """A Pile focuses the next selectable child instead of the empty ListBox."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([]), focus_when_empty=False)
        edit = urwid.Edit()
        pile = urwid.Pile([(3, lbox), edit])
        self.assertIs(edit, pile.focus)

    def test_keys_move_focus_past_empty_listbox(self):
        """Down moves the Pile focus over an empty ListBox, also inside ``ScrollBar(delegate_selectable=True)``."""
        for wrap in (lambda w: w, lambda w: urwid.ScrollBar(w, delegate_selectable=True)):
            with self.subTest(wrap=wrap):
                lbox = urwid.ListBox(urwid.SimpleFocusListWalker([]), focus_when_empty=False)
                first, last = urwid.Edit(), urwid.Edit()
                pile = urwid.Pile([first, (3, wrap(lbox)), last])
                self.assertIsNone(pile.keypress((10,), "down"))
                self.assertIs(last, pile.focus)


class ListBoxEdgeModeTest(unittest.TestCase):
    """``edge`` decides whether Up at the first row and Down at the last row leave the list."""

    def test_keys_at_ends(self):
        """With "return" the Pile moves the focus out of the list; with "stop" it stays on the end row."""
        cases = (
            ("return", "up", 0, 0),
            ("return", "down", 2, 2),
            ("stop", "up", 0, 1),
            ("stop", "down", 2, 1),
        )
        for edge, key, row, pile_focus in cases:
            with self.subTest(edge=edge, key=key):
                walker = urwid.SimpleFocusListWalker([SelectableText(c) for c in "abc"])
                walker.set_focus(row)
                lbox = urwid.ListBox(walker, edge=edge)
                pile = urwid.Pile([urwid.Edit(), (3, lbox), urwid.Edit()])
                pile.focus_position = 1
                self.assertIsNone(pile.keypress((10,), key))
                self.assertEqual(pile_focus, pile.focus_position)
                self.assertEqual(row, lbox.focus_position)

    def test_keys_inside_list_move_focus(self):
        """With "stop" Up and Down still move the focus between rows."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([SelectableText(c) for c in "abc"]), edge="stop")
        self.assertIsNone(lbox.keypress((10, 3), "down"))
        self.assertEqual(1, lbox.focus_position)
        self.assertIsNone(lbox.keypress((10, 3), "up"))
        self.assertEqual(0, lbox.focus_position)

    def test_empty_returns_key(self):
        """An empty list box returns Up and Down also with "stop"."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([]), edge="stop")
        for key in ("up", "down"):
            with self.subTest(key=key):
                self.assertEqual(key, lbox.keypress((10, 3), key))

    def test_setter(self):
        """The mode can be changed after creation, and an unknown value is refused."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([SelectableText("a")]))
        self.assertEqual("return", lbox.edge)
        self.assertEqual("up", lbox.keypress((10, 3), "up"))
        lbox.edge = "stop"
        self.assertIsNone(lbox.keypress((10, 3), "up"))
        with self.assertRaises(ValueError):
            lbox.edge = "wrap"  # type: ignore[assignment]
        self.assertEqual("stop", lbox.edge)
        with self.assertRaises(ValueError):
            urwid.ListBox([], edge="wrap")  # type: ignore[arg-type]


class ListBoxHomeEndModeTest(unittest.TestCase):
    """``home_end`` and ``scroll_to_selectable()`` focus the first or last selectable widget, with what is beyond it."""

    size = (6, 4)

    @staticmethod
    def _body() -> list[urwid.Widget]:
        """Return a heading, a divider, rows "b0" to "b7" and a footer; positions 0, 1 and 10 are not selectable."""
        return [
            urwid.Text("head"),
            urwid.Divider("-"),
            *(SelectableText(f"b{i}") for i in range(8)),
            urwid.Text("foot"),
        ]

    def _rows(self, lbox: urwid.ListBox) -> list[str]:
        """Return the rows of `lbox` rendered in focus at the test size, without trailing spaces."""
        return [line.decode().rstrip() for line in lbox.render(self.size, focus=True).text]

    def test_keys(self) -> None:
        """Home and End reach the end widgets with "any" and the end selectable widgets with "selectable"."""
        cases = (
            ("any", "home", 0, ["head", "------", "b0", "b1"]),
            ("any", "end", 10, ["b5", "b6", "b7", "foot"]),
            ("selectable", "home", 2, ["head", "------", "b0", "b1"]),
            ("selectable", "end", 9, ["b5", "b6", "b7", "foot"]),
        )
        for walker_cls in (urwid.SimpleFocusListWalker, urwid.SimpleFocusDequeWalker, V1ProtocolWalker):
            for home_end, key, position, rows in cases:
                if walker_cls is V1ProtocolWalker and home_end == "any":
                    continue  # scroll_to_top() needs positions(), see test_keypress_max_left_no_positions
                with self.subTest(walker=walker_cls.__name__, home_end=home_end, key=key):
                    lbox = urwid.ListBox(walker_cls(self._body()), home_end=home_end)
                    lbox.focus_position = 5
                    self._rows(lbox)
                    self.assertIsNone(lbox.keypress(self.size, key))
                    self.assertEqual(position, lbox.focus_position)
                    self.assertEqual(rows, self._rows(lbox))

    def test_placement(self) -> None:
        """The widgets beyond the new focus fill only the rows the view has left next to it."""
        tall = urwid.Text("\n".join("abcde"))
        cases = (
            ("heading taller than the room", [tall, SelectableText("x")], "top", 1, ["d", "e", "x"]),
            ("footer taller than the room", [SelectableText("x"), tall], "bottom", 0, ["x", "a", "b"]),
            (
                "focus taller than the view",
                [urwid.Text("h"), SelectableText("\n".join("pqrs"))],
                "top",
                1,
                ["p", "q", "r"],
            ),
            (
                "focus taller than the view",
                [SelectableText("\n".join("pqrs")), urwid.Text("f")],
                "bottom",
                0,
                ["p", "q", "r"],
            ),
            ("nothing beyond", [SelectableText("x"), urwid.Text("t")], "top", 0, ["x", "t", ""]),
        )
        for label, body, end, position, rows in cases:
            with self.subTest(label, end=end):
                lbox = urwid.ListBox(urwid.SimpleFocusListWalker(body))
                lbox.focus_position = len(body) - 1 if end == "top" else 0
                lbox.render((6, 3), focus=True)
                self.assertTrue(lbox.scroll_to_selectable((6, 3), end))
                self.assertEqual(position, lbox.focus_position)
                self.assertEqual(rows, [line.decode().rstrip() for line in lbox.render((6, 3), focus=True).text])

    def test_pending_focus_is_replaced(self) -> None:
        """A focus or an alignment set before the call does not replace the placement at the next render."""
        for label, prepare in (
            ("focus_position", lambda lbox: setattr(lbox, "focus_position", 9)),
            ("set_focus_valign", lambda lbox: lbox.set_focus_valign("top")),
        ):
            with self.subTest(label):
                lbox = urwid.ListBox(urwid.SimpleFocusListWalker(self._body()))
                lbox.focus_position = 6
                self._rows(lbox)
                prepare(lbox)
                self.assertTrue(lbox.scroll_to_selectable(self.size, "top"))
                self.assertEqual(["head", "------", "b0", "b1"], self._rows(lbox))
                self.assertEqual(2, lbox.focus_position)

    def test_wrap_around_walker(self) -> None:
        """A walker created with ``wrap_around`` is searched from its first or its last position."""
        for walker_cls in (urwid.SimpleFocusListWalker, urwid.SimpleFocusDequeWalker):
            with self.subTest(walker=walker_cls.__name__):
                lbox = urwid.ListBox(walker_cls(self._body(), wrap_around=True))
                lbox.focus_position = 5
                self._rows(lbox)
                self.assertTrue(lbox.scroll_to_selectable(self.size, "bottom"))
                self.assertEqual(9, lbox.focus_position)
                self.assertEqual(["b5", "b6", "b7", "foot"], self._rows(lbox))
                self.assertTrue(lbox.scroll_to_selectable(self.size, "top"))
                self.assertEqual(2, lbox.focus_position)
                self.assertEqual(["head", "------", "b0", "b1"], self._rows(lbox))

    def test_no_selectable_widget(self) -> None:
        """Without a selectable widget the method changes nothing, and the keys move to the end widgets."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Text(str(i)) for i in range(8)]), home_end="selectable")
        lbox.focus_position = 3
        before = self._rows(lbox)
        self.assertFalse(lbox.scroll_to_selectable(self.size, "top"))
        self.assertFalse(lbox.scroll_to_selectable(self.size, "bottom"))
        self.assertEqual(3, lbox.focus_position)
        self.assertEqual(before, self._rows(lbox))
        self.assertIsNone(lbox.keypress(self.size, "end"))
        self.assertEqual(7, lbox.focus_position)
        self.assertIsNone(lbox.keypress(self.size, "home"))
        self.assertEqual(0, lbox.focus_position)
        empty = urwid.ListBox(urwid.SimpleFocusListWalker([]), home_end="selectable")
        self.assertFalse(empty.scroll_to_selectable(self.size, "top"))

    def test_invalid_values(self) -> None:
        """The mode can be changed after creation, and an unknown mode or end is refused."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker(self._body()))
        self.assertEqual("any", lbox.home_end)
        lbox.home_end = "selectable"
        self.assertEqual("selectable", lbox.home_end)
        with self.assertRaises(ValueError):
            lbox.home_end = "first"  # type: ignore[assignment]
        self.assertEqual("selectable", lbox.home_end)
        with self.assertRaises(ValueError):
            urwid.ListBox([], home_end="first")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            lbox.scroll_to_selectable(self.size, "middle")  # type: ignore[arg-type]


class ListBoxEdgeReachedTest(unittest.TestCase):
    """``"edge reached"`` is sent when a key or a wheel notch moves nothing at an end of the list."""

    SIZE = (5, 3)

    def make(
        self, *, edge: typing.Literal["return", "stop"] = "return", wheel: typing.Literal["focus", "view"] = "focus"
    ) -> tuple[urwid.ListBox, list[str]]:
        lbox = urwid.ListBox(
            urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(10)]),
            edge=edge,
            wheel=wheel,
        )
        ends: list[str] = []
        urwid.connect_signal(lbox, "edge reached", lambda _widget, end: ends.append(end))
        lbox.render(self.SIZE, focus=True)
        return lbox, ends

    def go_to(self, lbox: urwid.ListBox, ends: list[str], end: typing.Literal["top", "bottom"]) -> None:
        """Move the view to *end* with page keys, then forget the signals sent on the way."""
        key = "page up" if end == "top" else "page down"
        for _ in range(10):
            lbox.keypress(self.SIZE, key)
            lbox.render(self.SIZE, focus=True)
        ends.clear()

    def test_keys(self) -> None:
        """Up, down, page up and page down at an end send the end in both modes.

        The end is reached by page keys, or by setting the focus position from the other end,
        which leaves the stored offset of the view different from the drawn one.
        """
        for edge in ("return", "stop"):
            for key, end in (("up", "top"), ("down", "bottom"), ("page up", "top"), ("page down", "bottom")):
                for reached_by in ("keys", "focus_position"):
                    with self.subTest(edge=edge, key=key, reached_by=reached_by):
                        lbox, ends = self.make(edge=edge)
                        if reached_by == "keys":
                            self.go_to(lbox, ends, end)
                        else:
                            self.go_to(lbox, ends, "bottom" if end == "top" else "top")
                            lbox.focus_position = 0 if end == "top" else 9
                            lbox.render(self.SIZE, focus=True)
                        lbox.keypress(self.SIZE, key)
                        self.assertEqual([end], ends)

    def test_keys_that_move(self) -> None:
        """A key that moves the view sends nothing, including the page key that reaches the end."""
        lbox, ends = self.make()
        # Each page key moves the view two rows, the last one only one row.
        for key in ("down", "down", "page down", "page down", "page down", "up", "page up", "page up"):
            lbox.keypress(self.SIZE, key)
            lbox.render(self.SIZE, focus=True)
        self.assertEqual([], ends)

    def test_wheel(self) -> None:
        """A wheel notch at an end sends the end in both wheel modes, and a notch that moves nothing else sends none."""
        for wheel in ("focus", "view"):
            for button, start, end in ((4, 0, "top"), (5, 9, "bottom")):
                with self.subTest(wheel=wheel, button=button):
                    lbox, ends = self.make(wheel=wheel)
                    lbox.focus_position = start
                    lbox.render(self.SIZE, focus=True)
                    self.assertFalse(lbox.mouse_event(self.SIZE, "mouse press", button, 0, 0, focus=True))
                    self.assertEqual([end], ends)
            with self.subTest(wheel=wheel, notch="inside"):
                lbox, ends = self.make(wheel=wheel)
                lbox.focus_position = 5
                lbox.render(self.SIZE, focus=True)
                self.assertTrue(lbox.mouse_event(self.SIZE, "mouse press", 5, 0, 0, focus=True))
                self.assertEqual([], ends)

    def test_empty(self) -> None:
        """An empty list box sends no signal."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([]))
        ends: list[str] = []
        urwid.connect_signal(lbox, "edge reached", lambda _widget, end: ends.append(end))
        self.assertEqual("up", lbox.keypress(self.SIZE, "up"))
        self.assertEqual([], ends)


class ListBoxWheelModeTest(unittest.TestCase):
    """``wheel`` decides whether a wheel notch moves the focus or scrolls the view."""

    def test_wheel_notches(self) -> None:
        """Each notch scrolls one row in "view" mode and moves the focus one row in "focus" mode."""
        size = (5, 3)
        # Each notch: button, then the expected result, first visible row and focus position after it.
        cases: tuple[tuple[typing.Literal["focus", "view"], tuple[tuple[int, bool, int, int], ...]], ...] = (
            ("focus", ((5, True, 0, 2), (5, True, 1, 3))),
            # The focus stays while visible, then the first or last widget in view takes it.
            ("view", ((5, True, 1, 1), (5, True, 2, 2), (4, True, 1, 2), (4, True, 0, 2), (4, False, 0, 2))),
        )
        for wheel, notches in cases:
            with self.subTest(wheel=wheel):
                walker = urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(10)])
                lbox = urwid.ListBox(walker, wheel=wheel)
                lbox.focus_position = 1
                lbox.render(size, focus=True)
                for button, handled, top, focus_position in notches:
                    self.assertIs(handled, lbox.mouse_event(size, "mouse press", button, 0, 0, focus=True))
                    lbox.render(size, focus=True)
                    self.assertEqual((top, focus_position), (lbox.get_scrollpos(size), lbox.focus_position))

    def test_view_selectable(self) -> None:
        """A notch that scrolls the focus out of view hands it to the nearest selectable widget in the view."""
        size = (5, 3)
        # Items 0, 1, 5 and 9 are selectable, the others are not; each item takes one row.
        selectable = {0, 1, 5, 9}
        walker = urwid.SimpleFocusListWalker(
            [SelectableText(str(i)) if i in selectable else urwid.Text(str(i)) for i in range(10)]
        )
        lbox = urwid.ListBox(walker, wheel="view")
        lbox.render(size, focus=True)
        # Each notch: button, then the expected first visible row and focus position after it.
        # Rows 2-4 hold no selectable widget, so the widget at the edge takes the focus there.
        for button, top, focus_position in ((5, 1, 1), (5, 2, 2), (5, 3, 5), (4, 2, 4), (4, 1, 1)):
            self.assertTrue(lbox.mouse_event(size, "mouse press", button, 0, 0, focus=True))
            lbox.render(size, focus=True)
            self.assertEqual((top, focus_position), (lbox.get_scrollpos(size), lbox.focus_position))

    def test_view_selectable_with_cursor_out_of_view(self) -> None:
        """A selectable widget whose cursor would move the view leaves the focus to the widget at the edge.

        The preferred cursor column stays the one the notch found, not the one of the widget that was passed over.
        """
        size = (5, 3)
        # Item 2 has its cursor in column 0; item 5 is a three-row Edit with its cursor at the end of its last row.
        walker = urwid.SimpleFocusListWalker(
            [
                *map(urwid.Text, "01"),
                urwid.Edit("", "ab", edit_pos=0),
                *map(urwid.Text, "34"),
                urwid.Edit("", "5a\n5b\n5c", multiline=True),
                *map(urwid.Text, "6789"),
            ]
        )
        lbox = urwid.ListBox(walker, wheel="view")
        lbox.render(size, focus=True)
        lbox.change_focus(size, 2, 0)
        lbox.render(size, focus=True)
        self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
        lbox.render(size, focus=True)
        self.assertEqual((3, 3, 0), (lbox.get_scrollpos(size, focus=True), lbox.focus_position, lbox.pref_col))

    def test_view_moves_focus_once(self) -> None:
        """A notch moves the focus of the body at most once, whichever candidates it passes over."""
        size = (10, 3)
        # The Edit is the candidate twice, and its cursor on its last row keeps it out of a one-row scroll each time.
        edit = urwid.Edit("", "l1\nl2\nl3\nl4", multiline=True)
        walker = urwid.SimpleFocusListWalker([SelectableText("a"), edit, SelectableText("c")])
        moves: list[tuple[int | None, int | None]] = []
        walker.set_focus_moved_callback(lambda old, new: moves.append((old, new)))
        lbox = urwid.ListBox(walker, wheel="view")
        lbox.render(size, focus=True)
        self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
        self.assertEqual([(0, 1)], moves)

    def test_view_returns_wheel_at_the_end(self) -> None:
        """At the last row a further notch down is returned unhandled, so a parent can use it."""
        size = (5, 3)
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(5)]), wheel="view")
        lbox.render(size, focus=True)
        self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
        self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
        self.assertFalse(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
        self.assertEqual(2, lbox.get_scrollpos(size))

    def test_view_with_cursor(self) -> None:
        """A cursor that holds the view moves the focus instead; out of focus the cursor does not hold the view."""
        size = (10, 3)
        # Each Edit takes rows 0-3 of its own, with the cursor on its first row.
        for focus, expected in (
            (True, [(4, 1), (8, 2)]),
            (False, [(1, 0), (2, 0), (3, 0)]),
        ):
            with self.subTest(focus=focus):
                walker = urwid.SimpleFocusListWalker([urwid.Edit("", "a\nb\nc\nd", edit_pos=0) for _ in range(3)])
                lbox = urwid.ListBox(walker, wheel="view")
                lbox.render(size, focus=focus)
                for top, focus_position in expected:
                    self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=focus))
                    lbox.render(size, focus=focus)
                    self.assertEqual((top, focus_position), (lbox.get_scrollpos(size, focus), lbox.focus_position))

    def test_view_falls_back_like_focus(self) -> None:
        """When the view cannot land one row on, the notch does exactly what it does in "focus" mode."""

        def cursor_rows() -> list[AbstractFlowWidget]:
            return [urwid.Edit("", "a"), urwid.Edit("", "0\n1\n2\n3", multiline=True, edit_pos=0), urwid.Edit("", "c")]

        cases: tuple[tuple[str, Callable[[], list[AbstractFlowWidget]], tuple[int, int], int, int, int], ...] = (
            # name, body, size, focus position, its row in the view, button
            ("cursor on the next widget", cursor_rows, (5, 3), 2, 2, 4),
            ("no rows below the end", lambda: [*map(urwid.Text, "abc"), urwid.Pile([])], (5, 2), 1, 0, 5),
            ("no rows above the end", lambda: [urwid.Pile([]), *map(urwid.Text, "abc")], (5, 2), 2, 1, 4),
        )
        for name, body, size, position, row, button in cases:
            results = []
            wheels: tuple[typing.Literal["focus", "view"], ...] = ("focus", "view")
            for wheel in wheels:
                lbox = urwid.ListBox(urwid.SimpleFocusListWalker(body()), wheel=wheel)
                lbox.render(size, focus=True)
                lbox.change_focus(size, position, row)
                lbox.render(size, focus=True)
                handled = lbox.mouse_event(size, "mouse press", button, 0, 0, focus=True)
                lbox.render(size, focus=True)
                results.append((handled, lbox.get_scrollpos(size, focus=True), lbox.focus_position))
            with self.subTest(name):
                self.assertEqual(results[0], results[1])

    def test_view_measures_only_rows_near_the_view(self) -> None:
        """A notch in the middle of a long body visits only positions near the view, however long the body is."""
        size = (5, 3)
        walker = urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(10_000)])
        walker.set_focus(5_000)
        lbox = urwid.ListBox(walker, wheel="view")
        lbox.render(size, focus=True)
        with (
            mock.patch.object(walker, "get_next", wraps=walker.get_next) as get_next,
            mock.patch.object(walker, "get_prev", wraps=walker.get_prev) as get_prev,
        ):
            for button in (5, 5, 4):
                get_next.reset_mock()
                get_prev.reset_mock()
                self.assertTrue(lbox.mouse_event(size, "mouse press", button, 0, 0, focus=True))
                self.assertLess(get_next.call_count + get_prev.call_count, 50)

    def test_view_wrap_around(self) -> None:
        """A body without ends, which the scrolling protocol refuses, still scrolls one row per notch."""
        size = (5, 3)
        walker = urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(5)], wrap_around=True)
        lbox = urwid.ListBox(walker, wheel="view")
        lbox.render(size, focus=True)
        for first_row in ("1", "2", "3", "4", "0"):
            self.assertTrue(lbox.mouse_event(size, "mouse press", 5, 0, 0, focus=True))
            self.assertEqual(first_row, lbox.render(size, focus=True).decoded_text[0].strip())

    def test_view_through_scrollbar(self) -> None:
        """A notch over the scrollbar reaches the list box, which scrolls its view."""
        size = (6, 3)
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([SelectableText(str(i)) for i in range(10)]), wheel="view")
        widget = urwid.ScrollBar(lbox)
        widget.render(size, focus=True)
        self.assertTrue(widget.mouse_event(size, "mouse press", 5, 5, 0, focus=True))
        widget.render(size, focus=True)
        self.assertEqual((1, 1), (lbox.get_scrollpos(), lbox.focus_position))

    def test_setter(self) -> None:
        """The mode can be changed after creation, and an unknown value is refused."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([SelectableText("a")]))
        self.assertEqual("focus", lbox.wheel)
        lbox.wheel = "view"
        self.assertEqual("view", lbox.wheel)
        with self.assertRaises(ValueError):
            lbox.wheel = "page"  # type: ignore[assignment]
        self.assertEqual("view", lbox.wheel)


class ListBoxCalculateVisibleEdgeTest(unittest.TestCase):
    def test_calculate_visible_empty(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertEqual((None, None, None), lbox.calculate_visible((4, 5)))

    def test_calculate_visible_skips_zero_height_above(self):
        body = urwid.SimpleListWalker([urwid.Pile([]), urwid.Text("a")])
        lbox = urwid.ListBox(body)
        lbox.body.set_focus(1)
        lbox.offset_rows = 1
        lbox.inset_fraction = (0, 1)
        middle, top, bottom = lbox.calculate_visible((4, 5))
        self.assertIsNotNone(middle)

    def test_calculate_visible_fill_from_top_partial(self):
        text = "\n".join(str(i) for i in range(8))
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(text)]))
        lbox.set_focus_pending = None
        lbox.shift_focus((4, 10), -6)
        canvas = lbox.render((4, 5), focus=True)
        self.assertEqual(5, canvas.rows())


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


class ListBoxContentsTest(unittest.TestCase):
    def test_getitem_len_repr(self):
        items = [urwid.Text(str(i)) for i in range(3)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        contents = lbox.contents

        self.assertEqual(3, len(contents))
        widget, options = contents[1]
        self.assertIs(items[1], widget)
        self.assertIsNone(options)
        self.assertIn("ListBoxContents", repr(contents))

        with self.assertRaises(KeyError):
            contents[100]

    def test_getitem_v1_protocol(self):
        widgets = [urwid.Text(str(i)) for i in range(3)]
        lbox = urwid.ListBox(V1ProtocolWalker(widgets))
        contents = lbox.contents

        self.assertEqual((widgets[1], None), contents[1])
        self.assertIs(widgets[1], lbox[1])
        self.assertEqual(0, lbox.body.focus)

        with self.assertRaises(KeyError):
            contents[100]

    def test_getitem_no_set_focus(self):
        class NoGetItemNoSetFocus(urwid.ListWalker):
            def get_focus(self):
                return urwid.Text("a"), 0

        lbox = urwid.ListBox(NoGetItemNoSetFocus())
        with self.assertRaises(TypeError):
            _ = lbox.contents[0]

    def test_options(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        self.assertIsNone(lbox.options())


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


class ListBoxKeypressEdgeTest(unittest.TestCase):
    def test_keypress_empty_listbox(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertEqual("up", lbox.keypress((4, 5), "up"))

    def test_keypress_unhandled_key(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("a")]))
        self.assertEqual("x", lbox.keypress((4, 5), "x"))

    def test_keypress_page_up_middle_none(self):
        class FlakyEmptyWalker(urwid.ListWalker):
            def __init__(self, widget):
                self._widget = widget
                self._calls = 0

            def get_focus(self):
                self._calls += 1
                if self._calls <= 3:
                    return self._widget, 0
                return None, None

            def get_next(self, position):
                return None, None

            def get_prev(self, position):
                return None, None

            def set_focus(self, position):
                pass

        lbox = urwid.ListBox(FlakyEmptyWalker(urwid.Text("a")))
        self.assertEqual("page up", lbox.keypress((4, 5), "page up"))

    def test_keypress_page_down_middle_none(self):
        class FlakyEmptyWalker(urwid.ListWalker):
            def __init__(self, widget):
                self._widget = widget
                self._calls = 0

            def get_focus(self):
                self._calls += 1
                if self._calls <= 3:
                    return self._widget, 0
                return None, None

            def get_next(self, position):
                return None, None

            def get_prev(self, position):
                return None, None

            def set_focus(self, position):
                pass

        lbox = urwid.ListBox(FlakyEmptyWalker(urwid.Text("a")))
        self.assertEqual("page down", lbox.keypress((4, 5), "page down"))

    def test_page_up_all_visible_selectable_at_top(self):
        body = [SelectableText("a"), SelectableText("b"), SelectableText("c")]
        lbox = urwid.ListBox(urwid.SimpleListWalker(body))
        lbox.set_focus(2)
        lbox.keypress((4, 5), "page up")  # must not raise

    def test_page_down_all_visible_selectable_at_bottom(self):
        body = [SelectableText("a"), SelectableText("b"), SelectableText("c")]
        lbox = urwid.ListBox(urwid.SimpleListWalker(body))
        lbox.keypress((4, 5), "page down")  # must not raise

    def test_page_up_zero_row_selectable(self):
        zero = urwid.Pile([])
        zero.selectable = lambda: True
        body = [zero, urwid.Text("\n"), urwid.Text("\n"), SelectableText("\n\n")]
        lbox = urwid.ListBox(urwid.SimpleListWalker(body))
        lbox.set_focus(3)
        lbox.shift_focus((4, 10), 3)
        lbox.keypress((4, 5), "page up")  # must not raise

    def test_page_down_zero_row_selectable(self):
        zero = urwid.Pile([])
        zero.selectable = lambda: True
        body = [SelectableText("\n\n"), urwid.Text("\n"), urwid.Text("\n"), zero]
        lbox = urwid.ListBox(urwid.SimpleListWalker(body))
        lbox.shift_focus((4, 10), 0)
        lbox.keypress((4, 5), "page down")  # must not raise

    def test_keypress_home_end(self):
        """Home and End, and scroll_to_top() and scroll_to_bottom(), focus an end row although it is not selectable."""
        size = (4, 5)
        for how in ("key", "method"):
            with self.subTest(how=how):
                items = [urwid.Text(str(i)) for i in range(10)]
                lbox = urwid.ListBox(urwid.SimpleListWalker(items))
                lbox.set_focus(5)
                if how == "key":
                    lbox.keypress(size, "home")
                else:
                    lbox.scroll_to_top()
                self.assertEqual(0, lbox.focus_position)
                self.assertEqual(b"0   ", lbox.render(size).text[0])
                if how == "key":
                    lbox.keypress(size, "end")
                else:
                    lbox.scroll_to_bottom()
                self.assertEqual(9, lbox.focus_position)
                self.assertEqual(b"9   ", lbox.render(size).text[-1])

    def test_scroll_to_ends_empty_body(self):
        """scroll_to_top() and scroll_to_bottom() leave an empty body as it is."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([]))
        lbox.scroll_to_top()
        lbox.scroll_to_bottom()
        self.assertEqual([b"    "] * 5, lbox.render((4, 5)).text)

    def test_keypress_max_left_no_positions(self):
        lbox = urwid.ListBox(V1ProtocolWalker([urwid.Text(str(i)) for i in range(4)]))
        with self.assertRaises(TypeError):
            lbox.keypress((20, 5), "home")
        with self.assertRaises(TypeError):
            lbox.scroll_to_top()

    def test_keypress_max_right_no_positions(self):
        lbox = urwid.ListBox(V1ProtocolWalker([urwid.Text(str(i)) for i in range(4)]))
        with self.assertRaises(TypeError):
            lbox.keypress((20, 5), "end")
        with self.assertRaises(TypeError):
            lbox.scroll_to_bottom()

    def test_keypress_up_middle_none(self):
        class FlakyEmptyWalker(urwid.ListWalker):
            def __init__(self, widget):
                self._widget = widget
                self._calls = 0

            def get_focus(self):
                self._calls += 1
                if self._calls <= 3:
                    return self._widget, 0
                return None, None

            def get_next(self, position):
                return None, None

            def get_prev(self, position):
                return None, None

            def set_focus(self, position):
                pass

        lbox = urwid.ListBox(FlakyEmptyWalker(urwid.Text("a")))
        self.assertEqual("up", lbox.keypress((4, 5), "up"))

    def test_keypress_down_middle_none(self):
        class FlakyEmptyWalker(urwid.ListWalker):
            def __init__(self, widget):
                self._widget = widget
                self._calls = 0

            def get_focus(self):
                self._calls += 1
                if self._calls <= 3:
                    return self._widget, 0
                return None, None

            def get_next(self, position):
                return None, None

            def get_prev(self, position):
                return None, None

            def set_focus(self, position):
                pass

        lbox = urwid.ListBox(FlakyEmptyWalker(urwid.Text("a")))
        self.assertEqual("down", lbox.keypress((4, 5), "down"))


class NoMouseEventWidget:
    """A minimal flow widget that does not implement Widget's mouse_event API."""

    _sizing = frozenset([urwid.Sizing.FLOW])

    def __init__(self, text="x"):
        self._text = text

    def selectable(self):
        return False

    def rows(self, size, focus=False):
        return 1

    def render(self, size, focus=False):
        return urwid.Text(self._text).render(size, focus)


class ListBoxMouseEventTest(unittest.TestCase):
    def test_mouse_event_empty(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertFalse(lbox.mouse_event((4, 5), "mouse press", 1, 0, 0, True))

    def test_mouse_event_click_changes_focus(self):
        items = [SelectableText(str(i)) for i in range(5)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.mouse_event((4, 5), "mouse press", 1, 0, 2, True)
        self.assertEqual(2, lbox.focus_position)

    def test_mouse_event_no_row_match(self):
        items = [urwid.Text("a")]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        result = lbox.mouse_event((4, 5), "mouse press", 1, 0, 4, True)
        self.assertFalse(result)

    def test_mouse_event_widget_without_mouse_event(self):
        w = NoMouseEventWidget()
        lbox = urwid.ListBox(urwid.SimpleListWalker([w]))
        with self.assertWarns(DeprecationWarning):
            result = lbox.mouse_event((4, 5), "mouse press", 1, 0, 0, True)
        self.assertFalse(result)

    def test_mouse_event_scroll_up(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.set_focus(10)
        lbox.render((4, 5), focus=True)
        handled = lbox.mouse_event((4, 5), "mouse press", 4, 0, 0, True)
        self.assertTrue(handled)

    def test_mouse_event_scroll_down(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.render((4, 5), focus=True)
        handled = lbox.mouse_event((4, 5), "mouse press", 5, 0, 0, True)
        self.assertTrue(handled)

    def test_mouse_event_release_no_scroll(self):
        items = [urwid.Text(str(i)) for i in range(5)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        result = lbox.mouse_event((4, 5), "mouse release", 1, 0, 0, True)
        self.assertFalse(result)

    def test_mouse_event_widget_handles_click(self):
        cb = urwid.CheckBox("opt")
        lbox = urwid.ListBox(urwid.SimpleListWalker([cb]))
        handled = lbox.mouse_event((10, 5), "mouse press", 1, 2, 0, True)
        self.assertTrue(handled)
        self.assertTrue(cb.state)


class ListBoxEndsVisibleTest(unittest.TestCase):
    def test_ends_visible_empty(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([]))
        self.assertEqual(["top", "bottom"], lbox.ends_visible((4, 5)))

    def test_ends_visible_both(self):
        items = [urwid.Text(str(i)) for i in range(3)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertIn("top", result)
        self.assertIn("bottom", result)

    def test_ends_visible_top_only(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertIn("top", result)
        self.assertNotIn("bottom", result)

    def test_ends_visible_bottom_only(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.set_focus(19)
        lbox.render((4, 5), focus=True)
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertIn("bottom", result)
        self.assertNotIn("top", result)

    def test_ends_visible_neither(self):
        items = [urwid.Text(str(i)) for i in range(20)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        lbox.set_focus(10)
        lbox.render((4, 5), focus=True)
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertEqual([], result)

    def test_ends_visible_trim_bottom_nonzero(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("1\n2\n3\n4\n5\n6")]))
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertNotIn("bottom", result)

    def test_ends_visible_trim_top_nonzero(self):
        lbox = urwid.ListBox(urwid.SimpleListWalker([urwid.Text("1\n2\n3\n4\n5\n6")]))
        lbox.shift_focus((4, 10), -1)
        result = lbox.ends_visible((4, 5), focus=True)
        self.assertNotIn("top", result)


class ListBoxIterTest(unittest.TestCase):
    def test_iter_with_positions(self):
        items = [urwid.Text(str(i)) for i in range(5)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        self.assertEqual(list(range(5)), list(iter(lbox)))

    def test_reversed_with_positions(self):
        items = [urwid.Text(str(i)) for i in range(5)]
        lbox = urwid.ListBox(urwid.SimpleListWalker(items))
        self.assertEqual(list(range(4, -1, -1)), list(reversed(lbox)))

    def test_iter_without_positions(self):
        walker = V1ProtocolWalker([urwid.Text(str(i)) for i in range(5)])
        walker.focus = 2
        lbox = urwid.ListBox(walker)
        self.assertEqual([2, 3, 4, 1, 0], list(iter(lbox)))

    def test_reversed_without_positions(self):
        walker = V1ProtocolWalker([urwid.Text(str(i)) for i in range(5)])
        walker.focus = 2
        lbox = urwid.ListBox(walker)
        self.assertEqual([1, 0, 2, 3, 4], list(reversed(lbox)))

    def test_iter_empty_without_positions(self):
        lbox = urwid.ListBox(EmptyNoPositionsWalker())
        self.assertEqual([], list(iter(lbox)))
        self.assertEqual([], list(reversed(lbox)))


class ListBoxWrapAroundRenderTest(unittest.TestCase):
    """A wrapping walker must not repeat its contents to fill a tall listbox (#464)."""

    @staticmethod
    def _rows(walker, size: tuple[int, int]) -> list[str]:
        return urwid.testing.render_text(urwid.ListBox(walker), size, focus=True, strip=True)

    def test_short_list_is_shown_once(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Text(t) for t in ("a", "b", "c")], wrap_around=True)
        self.assertEqual(["a", "b", "c", "", ""], self._rows(walker, (4, 5)))

    def test_short_focus_list_is_shown_once(self) -> None:
        walker = urwid.SimpleFocusListWalker([urwid.Text(t) for t in ("a", "b", "c")], wrap_around=True)
        self.assertEqual(["a", "b", "c", "", ""], self._rows(walker, (4, 5)))

    def test_focus_in_middle_is_shown_once(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Text(t) for t in ("a", "b", "c")], wrap_around=True)
        walker.set_focus(1)
        self.assertEqual(["b", "c", "a", "", ""], self._rows(walker, (4, 5)))

    def test_long_list_still_fills_the_screen(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Text(t) for t in "abcdefgh"], wrap_around=True)
        self.assertEqual(["a", "b", "c"], self._rows(walker, (4, 3)))

    def test_keyboard_focus_still_wraps(self) -> None:
        walker = urwid.SimpleFocusListWalker([urwid.Button(t) for t in ("a", "b", "c")], wrap_around=True)
        listbox = urwid.ListBox(walker)
        listbox.render((8, 5), focus=True)
        listbox.keypress((8, 5), "up")
        self.assertEqual(2, walker.focus)
        self.assertEqual(3, sum(bool(line.strip()) for line in listbox.render((8, 5), focus=True).text))
        listbox.keypress((8, 5), "down")
        self.assertEqual(0, walker.focus)

    def test_zero_height_items_do_not_loop(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Pile([]), urwid.Text("a")], wrap_around=True)
        self.assertEqual(["a", "", "", "", ""], self._rows(walker, (4, 5)))

    def test_collecting_above_focus_does_not_repeat_items(self) -> None:
        walker = urwid.SimpleListWalker([urwid.Text(t) for t in ("a", "b", "c")], wrap_around=True)
        listbox = urwid.ListBox(walker)
        listbox.render((4, 5), focus=True)
        listbox.shift_focus((4, 5), 4)
        rows = [line.decode().rstrip() for line in listbox.render((4, 5), focus=True).text]
        self.assertEqual(["b", "c", "a", "", ""], rows)


class CountingPosition:
    """Walker position that counts equality comparisons made against it."""

    eq_calls: typing.ClassVar[int] = 0

    def __init__(self, index: int) -> None:
        """Create the position at *index* in the walker."""
        self.index = index

    def __hash__(self) -> int:
        """Hash by index, so distinct positions do not collide in a set."""
        return hash(self.index)

    def __eq__(self, other: object) -> bool:
        """Compare by index and count the call."""
        CountingPosition.eq_calls += 1
        return isinstance(other, CountingPosition) and self.index == other.index


class CappedWrappingWalker(urwid.ListWalker):
    """Wrapping ListWalker without positions() that raises instead of letting a caller walk it forever."""

    def __init__(
        self,
        widgets: list[urwid.Widget],
        positions: list[object] | None = None,
        max_steps: int = 1000,
    ) -> None:
        """Wrap *widgets*, keyed by *positions* (indexes by default), allowing *max_steps* moves in total.

        Positions are looked up by identity, so they need not be hashable and are never compared here.
        """
        self._widgets: list[urwid.Widget] = widgets
        self._positions: list[object] = positions if positions is not None else list(range(len(widgets)))
        self._index: dict[int, int] = {id(pos): i for i, pos in enumerate(self._positions)}
        self._focus: int = 0
        self._steps_left: int = max_steps

    def _step(self, position: object, delta: int) -> tuple[urwid.Widget, object]:
        self._steps_left -= 1
        if self._steps_left < 0:
            raise AssertionError("ListBox walked the wrapping body without end")
        i = (self._index[id(position)] + delta) % len(self._widgets)
        return self._widgets[i], self._positions[i]

    def get_focus(self) -> tuple[urwid.Widget, object]:
        """Return the focus widget and its position."""
        return self._widgets[self._focus], self._positions[self._focus]

    def get_next(self, position: object) -> tuple[urwid.Widget, object]:
        """Return the widget after *position*, wrapping to the first."""
        return self._step(position, 1)

    def get_prev(self, position: object) -> tuple[urwid.Widget, object]:
        """Return the widget before *position*, wrapping to the last."""
        return self._step(position, -1)

    def set_focus(self, position: object) -> None:
        """Move the focus to *position*."""
        self._focus = self._index[id(position)]
        self._modified()


@dataclasses.dataclass
class UnhashablePosition:
    """Walker position that supports ``==`` only, as a non-frozen dataclass does."""

    index: int


def make_positions(count: int, kind: str) -> list[object]:
    """Return *count* walker positions of *kind*: ``hashable``, ``unhashable``, or ``mixed`` (hashable first)."""
    if kind == "hashable":
        return list(range(count))
    if kind == "unhashable":
        return [UnhashablePosition(i) for i in range(count)]
    return [UnhashablePosition(i) if i % 2 else i for i in range(count)]


class ListBoxWrapAroundZeroRowsTest(unittest.TestCase):
    """Walking a wrapping body of 0-height widgets ends."""

    size = (4, 5)

    kinds = ("hashable", "unhashable")

    def _listbox(self, kind: str) -> urwid.ListBox:
        return urwid.ListBox(CappedWrappingWalker([urwid.Pile([]) for _ in range(5)], make_positions(5, kind)))

    def test_keys_do_not_loop(self) -> None:
        """Scrolling keys stop once a cycle of the body adds no rows, and keep the focus."""
        for kind in self.kinds:
            for key, expected in (("up", "up"), ("down", "down"), ("page up", None), ("page down", None)):
                with self.subTest(kind=kind, key=key):
                    listbox = self._listbox(kind)
                    focus = listbox.focus_position
                    self.assertEqual(expected, listbox.keypress(self.size, key))
                    self.assertEqual(focus, listbox.focus_position)
                    self.assertEqual([b"    "] * 5, listbox.render(self.size, focus=True).text)

    def test_page_keys_keep_the_only_row(self) -> None:
        """Page keys keep the focus on the one widget with rows instead of moving it to a 0-height one."""
        for kind in self.kinds:
            for shape, focus_index in (("TZZ", 0), ("ZZT", 2)):
                for key in ("page up", "page down"):
                    with self.subTest(kind=kind, shape=shape, key=key):
                        widgets = [urwid.Text("t") if c == "T" else urwid.Pile([]) for c in shape]
                        positions = make_positions(len(widgets), kind)
                        walker = CappedWrappingWalker(widgets, positions)
                        walker.set_focus(positions[focus_index])
                        listbox = urwid.ListBox(walker)
                        self.assertIsNone(listbox.keypress(self.size, key))
                        self.assertEqual(positions[focus_index], listbox.focus_position)
                        self.assertEqual([b"t   ", *[b"    "] * 4], listbox.render(self.size, focus=True).text)

    def test_calculate_visible_is_linear(self) -> None:
        """Checking for repeated positions does not compare each one against every earlier one."""
        count = 300
        positions = [CountingPosition(i) for i in range(count + 1)]
        walker = CappedWrappingWalker(
            [*(urwid.Pile([]) for _ in range(count)), urwid.Text("a")],
            positions,
            max_steps=10 * count,
        )
        walker.set_focus(positions[-1])
        listbox = urwid.ListBox(walker)
        listbox.shift_focus(self.size, 4)
        CountingPosition.eq_calls = 0
        listbox.calculate_visible(self.size)
        self.assertLess(CountingPosition.eq_calls, count)


class ListBoxUnhashablePositionsTest(unittest.TestCase):
    """Positions that only support ``==`` work wherever hashable ones do."""

    size = (4, 5)
    keys = ("down", "down", "page down", "up", "page up", "up", "up", "page up", "page down")

    def _trace(self, texts: str, kind: str) -> list[list[str]]:
        walker = CappedWrappingWalker([SelectableText(t) for t in texts], make_positions(len(texts), kind))
        listbox = urwid.ListBox(walker)
        trace = [urwid.testing.render_text(listbox, self.size, focus=True)]
        for key in self.keys:
            listbox.keypress(self.size, key)
            trace.append(urwid.testing.render_text(listbox, self.size, focus=True))
        return trace

    def test_same_as_integer_positions(self) -> None:
        """Rendering and scrolling give the same rows as with integer positions, for tall and short bodies."""
        for texts in ("abcdefgh", "ab"):
            expected = self._trace(texts, "hashable")
            for kind in ("unhashable", "mixed"):
                with self.subTest(texts=texts, kind=kind):
                    self.assertEqual(expected, self._trace(texts, kind))


class ListBoxBodySignalTest(unittest.TestCase):
    """A ListBox does not keep itself alive through its body's "modified" signal."""

    def test_dropped_listboxes_are_collected(self) -> None:
        """A ListBox over a long-lived walker is collected, and its handler removed with it."""
        walker = urwid.SimpleFocusListWalker([urwid.Text("a")])
        refs = [weakref.ref(urwid.ListBox(walker)) for _ in range(10)]
        self.assertEqual(0, collect_and_count_alive(refs))
        self.assertEqual((), vars(walker)["_urwid_signals"]["modified"])

    def test_body_replacement_disconnects(self) -> None:
        """Replacing the body disconnects the handler from the old one."""
        old = urwid.SimpleFocusListWalker([urwid.Text("a")])
        new = urwid.SimpleFocusListWalker([urwid.Text("b")])
        listbox = urwid.ListBox(old)
        listbox.body = new
        self.assertEqual((), vars(old)["_urwid_signals"]["modified"])
        self.assertEqual(1, len(vars(new)["_urwid_signals"]["modified"]))

    def test_live_listbox_is_invalidated(self) -> None:
        """A change to the walker invalidates the cached canvas of a live ListBox."""
        walker = urwid.SimpleFocusListWalker([urwid.Text("a")])
        listbox = urwid.ListBox(walker)
        self.assertEqual([b"a   ", b"    "], listbox.render((4, 2)).text)
        walker.append(urwid.Text("b"))
        self.assertEqual([b"a   ", b"b   "], listbox.render((4, 2)).text)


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
