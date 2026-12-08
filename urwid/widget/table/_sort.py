"""Sorting and the header columns of :class:`Table`."""

# The layout, its rows and their table keep one set of bookkeeping between them through their protected members.
# pylint: disable=protected-access

from __future__ import annotations

import typing

from ..text import Text
from ._common import TableError
from ._hscroll import _TableHorizontalScroll
from ._row import _TableRows

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable

    from _typeshed import SupportsRichComparison

    from ._layout import TableLayout
    from ._row import TableRow, _TableLabel


# render is implemented by _TableInput
class _TableSort(_TableHorizontalScroll):  # pylint: disable=abstract-method
    """Sorting and the header columns of :class:`Table`."""

    _sortable: bool
    _sort_marks: tuple[str, str] | None
    _sort_column: int | None
    _sort_reverse: bool

    @property
    def layout(self) -> TableLayout:
        """The layout of the columns, which builds and measures the rows."""
        return self._layout

    @property
    def sortable(self) -> bool:
        """Whether the header is offered for sorting, as set when the table was built."""
        return self._sortable

    @property
    def sort_column(self) -> int | None:
        """The index of the column given to the last :meth:`sort` or :meth:`mark_sorted`, or ``None``."""
        return self._sort_column

    @property
    def sort_reverse(self) -> bool:
        """The *reverse* given to the last :meth:`sort` or :meth:`mark_sorted`."""
        return self._sort_reverse

    @typing.overload
    def sort(self, column: int | Hashable, *, key: None = None, reverse: bool = False) -> None: ...

    @typing.overload
    def sort(
        self,
        column: int | Hashable | None = None,
        *,
        key: Callable[[TableRow], SupportsRichComparison],
        reverse: bool = False,
    ) -> None: ...

    def sort(
        self,
        column: int | Hashable | None = None,
        *,
        key: Callable[[TableRow], SupportsRichComparison] | None = None,
        reverse: bool = False,
    ) -> None:
        """Sort the rows, keeping the focus on the same row.

        Without *key*, the rows are ordered by the text of their cell in *column*, compared as strings,
        so a numeric column needs a *key*.
        With *key* and *column*, *column* only says which label carries the mark of a sortable table.
        The new order is computed before anything changes, so an exception from it leaves the table as it was.
        A ``"modified"`` or ``"focus changed"`` handler already sees the new :attr:`sort_column` and mark.
        The rows are not sorted again when they change later: call :meth:`sort` again.

        A handler toggles the direction with
        ``table.sort(column, reverse=table.sort_column == column and not table.sort_reverse)``.

        >>> from urwid import Table, TableColumn
        >>> table = Table([TableColumn("Name")], [["b"], ["a"]], sortable=True)
        >>> table.sort(0)
        >>> [row.cells[0].text for row in table.body]
        ['a', 'b']

        :param column: the column to sort by, as its index or its key (see :meth:`TableLayout.column_index`),
            or ``None`` with *key*; a column hidden by :attr:`TableLayout.column_order` sorts as well
        :param key: ``key(row)`` with the :class:`TableRow`, as :meth:`list.sort` takes it
        :param reverse: sort in descending order
        :raises TableError: neither *column* nor *key* is given.
            Without *key*, a row is a span row or its cell in *column* is not a :class:`Text`.
            The table was built with a list walker, which only the application can sort.
        :raises IndexError: *column* names no column.
        """
        if column is not None:
            column = self._layout.column_index(column)
        if key is None:
            if column is None:
                raise TableError("sort() needs a column or a key")
            key = self._text_key(column)
        if not isinstance(rows := self._rows, _TableRows):
            raise TableError("a table built with a list walker is sorted by its walker, then marked by mark_sorted()")
        ordered = sorted(rows, key=key, reverse=reverse)
        self.mark_sorted(column, reverse=reverse)
        rank = {id(row): position for position, row in enumerate(ordered)}
        rows.sort(key=lambda row: rank[id(row)])

    def mark_sorted(self, column: int | Hashable | None, *, reverse: bool = False) -> None:
        """Record the order the rows are in without moving any row.

        It is for rows the application sorted itself, which :meth:`sort` would only sort again,
        and for the list walker of a table built with one, which :meth:`sort` cannot sort.
        It sets :attr:`sort_column` and :attr:`sort_reverse` as :meth:`sort` does.
        A sortable table with a header and *sort_marks* shows the mark on the label of *column*.

        >>> from urwid import Table, TableColumn
        >>> table = Table([TableColumn("Name"), TableColumn("Size")], [["a", "2"], ["b", "1"]], sortable=True)
        >>> table.mark_sorted("name", reverse=True)
        >>> table.sort_column, table.sort_reverse
        (0, True)
        >>> [line.decode() for line in table.render((12,)).text]
        ['Name v Size ', 'a      2    ', 'b      1    ']

        :param column: the column the rows are sorted by, as its index or its key
            (see :meth:`TableLayout.column_index`), or ``None`` to clear the mark
        :param reverse: the rows are in descending order
        :raises IndexError: *column* names no column.
        """
        if column is not None:
            column = self._layout.column_index(column)
        previous = self._sort_column
        self._sort_column = column
        self._sort_reverse = reverse
        if self._sortable and self._header is not None and self._sort_marks is not None:
            if previous is not None and previous != column:
                typing.cast("_TableLabel", self._header.cells[previous]).set_mark("")
            if column is not None:
                mark = self._sort_marks[1] if reverse else self._sort_marks[0]
                typing.cast("_TableLabel", self._header.cells[column]).set_mark(mark)

    @staticmethod
    def _text_key(column: int) -> Callable[[TableRow], str | bytes]:
        """Return a sort key giving the text of the cell in *column*.

        The key raises :exc:`TableError` for a span row and for a cell that is not a :class:`Text`.
        """

        def key(row: TableRow) -> str | bytes:
            cell = None if row.span else row.cells[column].base_widget
            if not isinstance(cell, Text):
                raise TableError(f"row {row.index}: column {column} has no text to sort by; pass a key to sort()")
            return cell.text

        return key

    @property
    def header_column(self) -> int | None:
        """The header column that has the focus, or ``None`` while the rows have it.

        Set a column index or key to focus the header there, or ``None`` to give the focus back to the rows.
        A size or a :attr:`TableLayout.column_order` that hides the column shows the focus
        on the nearest visible column on its left on screen, or on its right when none is on the left.
        A column out of the order counts as right of the last one.
        A size that drops the header, or hides every column, leaves the focus with the rows while it lasts.

        :raises TableError: the table is not sortable, or it has no rows.
        :raises IndexError: the value set names no column (see :meth:`TableLayout.column_index`),
            the column is not in :attr:`TableLayout.column_order`, or it has a given width of 0.
        """
        return self._header_column if self._header_focused else None

    @header_column.setter
    def header_column(self, column: int | Hashable | None) -> None:
        if not self._sortable:
            raise TableError("only a sortable table focuses its header")
        if column is None:
            self._header_focused = False
            self._invalidate()
            return
        if not self._rows:
            raise TableError("an empty table cannot focus its header")
        index = self._layout.column_index(column)
        if index not in self._layout._shown or self._layout.columns[index].width == 0:
            raise IndexError(f"No visible Table column at index or key {column!r}")
        self._header_column = index
        self._header_focused = True
        self._invalidate()

    def forget_header_column(self) -> None:
        """Forget the header label that :kbd:`up` returns to.

        The focus goes back to the rows, and :kbd:`up` at the first row focuses the first visible label again,
        as in a new table.
        Setting :attr:`header_column` to ``None`` only gives the focus back and keeps the label.
        """
        self._header_column = None
        self._header_focused = False
        self._invalidate()
