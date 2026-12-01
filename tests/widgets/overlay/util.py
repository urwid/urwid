from __future__ import annotations

import typing
import unittest

import urwid
import urwid.testing


def make_table_dialog(num_rows: int, **kwargs: typing.Any) -> urwid.Overlay[urwid.LineBox, urwid.SolidFill]:
    """Return a 6 column wide, top aligned bordered table of *num_rows* rows over ``#``, with a PACK height.

    A table supports both FLOW and BOX sizing, and scrolls at a box size.
    """
    table = urwid.Table([urwid.TableColumn()], [[f"r{i}"] for i in range(num_rows)], header=False)
    return urwid.Overlay(urwid.LineBox(table), urwid.SolidFill("#"), urwid.LEFT, 6, urwid.TOP, urwid.PACK, **kwargs)


class OverlayTestBase(unittest.TestCase):
    @staticmethod
    def make_list_dialog(**kwargs: typing.Any) -> tuple[urwid.Overlay, urwid.ListBox]:
        """Return a dialog of six buttons in a ListBox with flow set, above an OK button, and the ListBox."""
        lbox = urwid.ListBox(urwid.SimpleFocusListWalker([urwid.Button(f"b{i}") for i in range(6)]), flow=True)
        body = urwid.Pile([("weight", 1, urwid.ScrollBar(lbox)), ("pack", urwid.Button("ok"))])
        overlay = urwid.Overlay(
            urwid.LineBox(body),
            urwid.SolidFill("#"),
            urwid.CENTER,
            12,
            urwid.MIDDLE,
            urwid.PACK,
            **kwargs,
        )
        return overlay, lbox
