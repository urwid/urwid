from __future__ import annotations

import typing
import unittest

import urwid

PACK = urwid.PACK
WEIGHT = urwid.WEIGHT
Column = urwid.TableColumn


class CountingText(urwid.Text):
    """Text that counts its ``pack()`` calls."""

    def __init__(self, markup: str) -> None:
        """Create the text with a zero call count."""
        super().__init__(markup)
        self.packs = 0

    def pack(self, size=None, focus=False):
        """Count the call and pack as Text does."""
        self.packs += 1
        return super().pack(size, focus)


class TableTestBase(unittest.TestCase):
    """Tests of the Table widget."""

    columns: typing.ClassVar[list[urwid.TableColumn]] = [Column("Name"), Column("N", align=urwid.RIGHT)]

    def make(self, rows: int = 3, **kwargs: typing.Any) -> urwid.Table:
        """Return a two-column table of *rows* rows."""
        return urwid.Table(self.columns, [[f"r{i}", str(i)] for i in range(rows)], **kwargs)

    def make_unsorted(self, **kwargs: typing.Any) -> urwid.Table:
        """Return a sortable two-column table whose rows are not in order of either column."""
        return urwid.Table(
            self.columns,
            [["b", "2"], ["a", "10"], ["c", "1"]],
            **{"sortable": True, **kwargs},
        )

    @staticmethod
    def names(table: urwid.Table) -> list[str]:
        """Return the text of the first cell of each row."""
        return [typing.cast("urwid.Text", row.cells[0]).text for row in table.body]

    @staticmethod
    def labels(table: urwid.Table) -> list[str]:
        """Return the text of each header label."""
        header = table._header
        assert header is not None
        return [typing.cast("urwid.Text", cell).text for cell in header.cells]
