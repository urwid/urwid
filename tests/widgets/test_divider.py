from __future__ import annotations

import typing
import unittest

import urwid
from tests.util import assert_attribute_redraws
from urwid.util import get_encoding


class DividerTest(unittest.TestCase):
    def test_layout_attributes_invalidate(self) -> None:
        """Setting a layout attribute of a rendered ``Divider`` redraws it and updates its rows."""

        def make(**kwargs: typing.Any) -> urwid.Divider:
            return urwid.Divider(**{"div_char": "-", **kwargs})

        for name, value in (("div_char", "="), ("top", 1), ("bottom", 2)):
            with self.subTest(name):
                assert_attribute_redraws(self, make, (3,), name, value)

    def setUp(self) -> None:
        self.old_encoding = get_encoding()
        urwid.set_encoding("utf-8")

    def tearDown(self) -> None:
        urwid.set_encoding(self.old_encoding)

    def test_default_and_div_char(self) -> None:
        blank = urwid.Divider()
        dashed = urwid.Divider("-")

        self.assertEqual(frozenset((urwid.FLOW,)), blank.sizing())
        self.assertEqual(1, blank.rows((10,)))
        self.assertEqual([b"          "], blank.render((10,)).text)
        self.assertEqual([b"-----"], dashed.render((5,)).text)

    def test_symbols_and_vertical_padding(self) -> None:
        divider = urwid.Divider(div_char=urwid.Divider.Symbols.LIGHT_HL, top=1, bottom=1)

        self.assertEqual("─", urwid.Divider.Symbols.LIGHT_HL)
        self.assertEqual(3, divider.rows((4,)))
        self.assertEqual(
            ["    ", "────", "    "],
            [line.decode("utf-8") for line in divider.render((4,)).text],
        )

    def test_negative_top_bottom_rejected(self) -> None:
        for kwargs in ({"top": -1}, {"bottom": -1}, {"top": -1, "bottom": -2}):
            with self.subTest(kwargs), self.assertRaisesRegex(ValueError, "must not be negative"):
                urwid.Divider("-", **kwargs)
