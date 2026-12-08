"""TableRow: a row of cells laid out by a :class:`TableLayout`, and the rows a :class:`Table` builds."""

# The layout, its rows and their table keep one set of bookkeeping between them through their protected members.
# pylint: disable=protected-access

from __future__ import annotations

import collections
import typing
import weakref

from urwid.canvas import CompositeCanvas
from urwid.str_util import calc_width
from urwid.text_layout import line_width, trim_line

from ..attr_map import AttrMap, _attr_map_dict
from ..columns import Columns
from ..constants import Align, Sizing, WHSettings, WrapMode
from ..container import WidgetContainerMixin, _WeakCallback
from ..list_walker import SimpleFocusListWalker
from ..monitored_list import _trim_to_maxlen
from ..padding import Padding
from ..text import Text
from ..widget import Widget, WidgetWrap
from ._common import TableError

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Collection, Hashable, Iterable, Iterator, Sequence

    from urwid.canvas import Canvas
    from urwid.util import _TagMarkup

    from ..attr_map import _AttrMapLike
    from ..widget import AbstractWidget
    from ._layout import TableLayout
    from ._table import Table

    # A cell as a caller gives it: a widget, or text markup that becomes a text cell.
    _Cell: typing.TypeAlias = Widget | _TagMarkup


class _RowStore(typing.Protocol):
    """The rows of a table as its parts use them.

    The table keeps them itself, or a list walker gives them.
    Its truth value tells whether there is a row.
    """

    #: the table the rows are in, or ``None``
    _table: Callable[[], Table | None]

    def _focus_row(self) -> tuple[TableRow, int] | tuple[None, None]:
        """Return the row in focus and its position, or ``(None, None)`` without rows."""
        ...

    def _rows_for_height(self) -> Iterator[tuple[TableRow, bool]]:
        """Yield every row, each with whether it has the focus."""
        ...

    def _row_position(self, index: int) -> int:
        """Return the position of the row whose stored index is *index*."""
        ...

    def _known_rows(self) -> Iterable[TableRow]:
        """Return the rows whose canvases may depend on a setting of the table."""
        ...

    def _focus_settled(self) -> None:
        """Send the table's ``"focus changed"`` if the focus moved without the rows reporting it."""
        ...


class _TableText(Text):
    """Text cell made by a layout from text markup; changing its text re-measures its column."""

    def __init__(self, markup: _TagMarkup, align: Align, wrap: WrapMode) -> None:
        self._rows: weakref.WeakSet[TableRow] = weakref.WeakSet()
        super().__init__(markup, align, wrap)

    def _invalidate(self) -> None:
        super()._invalidate()
        for row in list(self._rows):
            row._cell_changed(self)


class _TableLabel(_TableText):
    """Header label made by a table, which keeps its sort mark in view when the column is too narrow for both.

    Its text is the label followed by the mark, so the label and the mark are measured together.
    """

    def __init__(self, markup: _TagMarkup, align: Align, wrap: WrapMode) -> None:
        self._label = markup
        self._mark = ""
        super().__init__(markup, align, wrap)

    def set_mark(self, mark: str) -> None:
        """Show *mark* after the label, or no mark for an empty string."""
        self._mark = mark
        self.set_text([self._label, mark] if mark else self._label)

    def get_line_translation(
        self,
        maxcol: int,
        ta: tuple[str | bytes, list[tuple[Hashable, int]]] | None = None,
    ) -> list[list[tuple[int, int, int | bytes] | tuple[int, int | None]]]:
        """Lay out the label and keep the sort mark in view.

        When the label and the mark do not fit together, the label is laid out in the room the mark leaves,
        and the mark follows its first line.
        A column too narrow for the mark alone cuts the mark as it cuts any text.
        """
        text, _attrib = self.get_text()
        mark_start = len(text) - len(self._mark)
        mark_width = calc_width(text, mark_start, len(text))
        if not self._mark or mark_width >= maxcol or self.pack((), False)[0] <= maxcol:
            return super().get_line_translation(maxcol, ta)
        room = maxcol - mark_width
        # a clipped line is laid out whole, for the canvas to cut: cut it to the room here
        lines = [
            trim_line(line, text, 0, room) if line_width(line) > room else line
            for line in self.layout.layout(text[:mark_start], room, self.align, self.wrap) or [[]]
        ]
        # the drawn width counts the leading shift of a right or center aligned line, which line_width() leaves out
        drawn = sum(segment[0] for segment in lines[0])
        first = [*lines[0], (room - drawn, None), (mark_width, mark_start, len(text))]
        return [first, *lines[1:]]


class _TableColumns(Columns):
    """Columns of one table row, laid out with the widths its layout shares between all its rows."""

    def __init__(self, layout: TableLayout, cells: Sequence[Widget], *, span: bool, column_attrs: bool) -> None:
        self._layout = layout
        self._span = span
        # the column index at each position of the contents; the layout's display order once _sync() ran
        self._display = layout._identity
        aligns = [column.align for column in layout.columns]
        if span:
            # the span cell takes the first column's align; a layout without columns still has a span cell
            aligns = aligns[:1] or [Align.LEFT]
        # a FIXED-only cell is shown at its own size, aligned as the column's text, and cut to a narrower column
        cells = [
            cell if Sizing.FLOW in cell.sizing() else Padding(cell, align, WHSettings.CLIP)
            for cell, align in zip(cells, aligns, strict=True)
        ]
        if column_attrs and not span:
            cells = [
                cell if attr is None else AttrMap(cell, attr) for cell, attr in zip(cells, layout._attrs, strict=True)
            ]
        super().__init__(
            [(WHSettings.WEIGHT, 1, cell) for cell in cells],
            dividechars=layout.dividechars,
        )

    def _sync(self) -> None:
        """Arrange the contents in the display order of the layout.

        The focus stays on the same column while the order shows it.
        It follows the column index, not the widget, since a row may hold one widget in two columns.
        A focused column the order hides passes the focus to the nearest visible shown column by index:
        a selectable cell first, the left one of two at the same distance.
        With no visible shown column, the focus stays where it is.
        """
        layout = self._layout
        display = layout._display
        if self._span or self._display is display:
            return
        old = self._display
        contents = self.contents
        focus = contents.focus
        by_column: list[typing.Any] = [None] * len(old)
        for position, item in enumerate(contents):
            by_column[old[position]] = item
        self._display = display
        contents[:] = [by_column[index] for index in display]
        if focus is None:
            return
        column = old[focus]
        if column not in layout._shown:
            nearest = sorted(
                (
                    index
                    for index in layout._order
                    if layout._kinds[index] != WHSettings.GIVEN or layout._amounts[index]
                ),
                key=lambda index: (not by_column[index][0].selectable(), abs(index - column), index),
            )
            if nearest:
                column = nearest[0]
        self.focus_position = display.index(column)

    def column_widths(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> list[int]:
        """Return the widths the layout allocates at the width in *size*, in display order.

        A full-width row gets all of it.
        """
        self._layout._record_rendered(self)
        if self._span:
            return [size[0]]
        self._sync()
        widths = self._layout.widths(size[0])
        return [widths[index] for index in self._display]

    def _select_candidates(self, *, reverse: bool, from_edge: bool) -> Iterator[int]:
        """Yield the selectable positions as :class:`Columns` does.

        A column out of :attr:`TableLayout.column_order` or of given width 0 is skipped.
        That holds also before a render at the current order has measured the widths.
        """
        self._sync()
        candidates = super()._select_candidates(reverse=reverse, from_edge=from_edge)
        if self._span:
            yield from candidates
            return
        layout = self._layout
        for position in candidates:
            index = self._display[position]
            if index in layout._shown and (layout._kinds[index] != WHSettings.GIVEN or layout._amounts[index]):
                yield position


class TableRow(WidgetWrap[_TableColumns], WidgetContainerMixin[int]):
    """One row of cells laid out by a :class:`TableLayout`.

    A row is selectable unless built with ``selectable=False``, whatever its cells,
    so a row of plain text can take the focus in a :class:`Table`.

    It is a container whose positions are the indexes of its cells.
    They stay the column indexes whatever :attr:`TableLayout.column_order` shows.
    A span row has one position.
    The widget at a position is the cell as the row lays it out: a cell that supports only FIXED sizing in a
    :class:`Padding` that aligns and cuts it, then in an :class:`AttrMap` when its column has an ``attr``.
    ``row[i]`` gives the cell's :attr:`base_widget`, as for any container.

    The attribute map applied to the row's canvas is, in this order:

    - :attr:`focus_attr`, or the table's ``focus_attr``, when the row renders in focus;
    - the result of the table's ``row_attr`` callable, when it returns something other than ``None``;
    - :attr:`attr`, or the table's ``attr``.

    The ``attr`` of a :class:`TableColumn` maps each cell of that column first,
    except in a span row, in the header of a :class:`Table` and in a footer the table built from cells.
    A row map given as a dict then also maps the cells' and the columns' attributes.
    The attribute a row map gives for ``None`` becomes the base layer under them.
    """

    #: whether the ``attr`` of each :class:`TableColumn` maps the cells of the row
    _column_attrs: typing.ClassVar[bool] = True
    # the class of the text cells made from text markup
    _text_cell: typing.ClassVar[type[_TableText]] = _TableText

    def __init__(
        self,
        layout: TableLayout,
        cells: Sequence[_Cell],
        *,
        data: typing.Any = None,
        attr: _AttrMapLike | None = None,
        focus_attr: _AttrMapLike | None = None,
        selectable: bool = True,
        span: bool = False,
    ) -> None:
        """Build the row and register it with *layout*.

        :param layout: the layout whose widths the row uses
        :param cells: one widget or text markup per column; a short row is padded with empty text cells.
            Text markup becomes a text cell with the column's ``align`` and ``wrap``.
            The sequence is copied.
        :param data: any object the caller keeps with the row, such as the record it shows
        :param attr: attribute map of the row, in any form :class:`AttrMap` takes
        :param focus_attr: attribute map of the row while it renders in focus
        :param selectable: whether the row takes the focus
        :param span: one cell drawn across every column, which the column widths do not measure
        :raises TableError: *cells* is a string rather than a sequence of cells, there are more cells than columns,
            a span row does not have exactly one cell,
            or a cell widget supports neither FLOW nor FIXED sizing.
        """
        if isinstance(cells, (str, bytes)):
            raise TableError(f"a row is a sequence of cells, not text: {cells!r}")
        columns = layout.columns
        if span:
            if len(cells) != 1:
                raise TableError(f"a span row has exactly one cell, not {len(cells)}")
        elif len(cells) > len(columns):
            raise TableError(f"{len(cells)} cells do not fit {len(columns)} columns")
        widgets: list[Widget] = []
        for index, cell in enumerate(cells):
            if isinstance(cell, Widget):
                if not cell.sizing() & {Sizing.FLOW, Sizing.FIXED}:
                    raise TableError(f"cell {index}: {cell!r} supports neither FLOW nor FIXED sizing")
                widgets.append(cell)
            else:
                column = columns[0] if span else columns[index]
                widgets.append(self._text_cell(cell, column.align, column.wrap))
        if not span:
            widgets.extend(self._text_cell("", column.align, column.wrap) for column in columns[len(widgets) :])

        self._layout = layout
        self._cells = tuple(widgets)
        self._span = span
        self.data = data
        self._attr = None if attr is None else _attr_map_dict(attr)
        self._focus_attr = None if focus_attr is None else _attr_map_dict(focus_attr)
        self._selectable = selectable
        # the position in the rows less their offset, so that removing rows at the top renumbers none
        self._index: int | None = None
        # the rows of the table the row is in, which also reach the table
        self._rows: weakref.ref[_RowStore] | None = None
        self._registered = False
        self._cell_widths: tuple[int | None, ...] = ()
        super().__init__(_TableColumns(layout, self._cells, span=span, column_attrs=self._column_attrs))
        self._measure()
        for cell in self._cells:
            if isinstance(cell, _TableText):
                cell._rows.add(self)
        layout._register(self)

    @property
    def layout(self) -> TableLayout:
        """The layout whose widths the row uses."""
        return self._layout

    @property
    def cells(self) -> tuple[Widget, ...]:
        """The cell widgets, including the text cells made from text markup."""
        return self._cells

    @property
    def span(self) -> bool:
        """Whether the row is one cell drawn across every column."""
        return self._span

    @property
    def index(self) -> int | None:
        """The position of the row in its table's rows, or ``None`` outside a table.

        In a table built with a list walker, it is the position the walker last gave the row at.
        """
        rows = None if self._rows is None else self._rows()
        return None if self._index is None or rows is None else rows._row_position(self._index)

    @property
    def attr(self) -> dict[Hashable, Hashable] | None:
        """Attribute map of the row, or ``None``; set in any form :class:`AttrMap` takes."""
        return None if self._attr is None else self._attr.copy()

    @attr.setter
    def attr(self, attr: _AttrMapLike | None) -> None:
        self._attr = None if attr is None else _attr_map_dict(attr)
        self._invalidate()

    @property
    def focus_attr(self) -> dict[Hashable, Hashable] | None:
        """Attribute map of the row while it renders in focus, or ``None``."""
        return None if self._focus_attr is None else self._focus_attr.copy()

    @focus_attr.setter
    def focus_attr(self, focus_attr: _AttrMapLike | None) -> None:
        self._focus_attr = None if focus_attr is None else _attr_map_dict(focus_attr)
        self._invalidate()

    @property
    def contents(self) -> tuple[tuple[AbstractWidget, None], ...]:
        """The ``(cell, None)`` pairs of the row, read-only, in the order of the columns."""
        self._w._sync()
        contents = self._w.contents
        if self._span:
            return tuple((cell, None) for cell, _options in contents)
        by_column: list[tuple[AbstractWidget, None]] = [(cell, None) for cell, _options in contents]
        for position, index in enumerate(self._w._display):
            by_column[index] = (contents[position][0], None)
        return tuple(by_column)

    @property
    def focus(self) -> AbstractWidget | None:
        """The cell in focus, or ``None`` when the layout has no columns."""
        return self._w.focus

    @property
    def focus_position(self) -> int:
        """The index of the cell in focus.

        :raises IndexError: the layout has no columns.
            The position set is not an index of a cell.
        """
        self._w._sync()
        position = self._w.focus_position
        return position if self._span else self._w._display[position]

    @focus_position.setter
    def focus_position(self, position: int) -> None:
        self._w._sync()
        display = self._w._display
        # any other value goes to Columns unchanged, which rejects it as it would without a column order
        if not self._span and isinstance(position, int) and 0 <= position < len(display):
            position = display.index(position)
        self._w.focus_position = position

    def __iter__(self) -> Iterator[int]:
        """Return the cell positions from first to last."""
        return iter(range(len(self._w.contents)))

    def __reversed__(self) -> Iterator[int]:
        """Return the cell positions from last to first."""
        return reversed(range(len(self._w.contents)))

    def options(self) -> None:
        """Return ``None``, the options half of every :attr:`contents` item."""

    def selectable(self) -> bool:
        """Return whether the row takes the focus, as set when it was built or by :meth:`set_selectable`."""
        return self._selectable

    def set_selectable(self, selectable: bool) -> None:
        """Set whether the row takes the focus."""
        self._selectable = selectable
        self._invalidate()

    def invalidate(self) -> None:
        """Draw the row again at the next render of its table.

        A row keeps its canvas until something it knows about changes.
        Call it after changing :attr:`data`, or the object it holds, when the table's ``row_attr`` reads it.

        >>> from urwid import Table, TableColumn
        >>> table = Table([TableColumn("A")], [["x"]], header=False, row_attr=lambda index, data: data)
        >>> shown = table.render((1, 1))
        >>> table.body[0].data = "red"
        >>> table.body[0].invalidate()
        >>> list(table.render((1, 1)).content())
        [[('red', None, b'x')]]
        """
        self._invalidate()

    def sizing(self) -> frozenset[Sizing]:
        """Return FLOW: a row is laid out at the width it is given."""
        return frozenset((Sizing.FLOW,))

    def _table(self) -> Table | None:
        """Return the table the row is in, or ``None``."""
        rows = None if self._rows is None else self._rows()
        return None if rows is None else rows._table()

    def _attr_map(self, focus: bool) -> dict[Hashable, Hashable] | None:
        """Return the attribute map to apply to a render, in the order the class describes."""
        table = self._table()
        if focus:
            focus_attr = self._focus_attr if self._focus_attr is not None or table is None else table._focus_attr
            if focus_attr is not None:
                return focus_attr
        if table is not None and table._row_attr is not None:
            computed = table._row_attr(typing.cast("int", self.index), self.data)
            if computed is not None:
                return _attr_map_dict(computed)
        return self._attr if self._attr is not None or table is None else table._attr

    def render(self, size: tuple[int], focus: bool = False) -> Canvas:  # type: ignore[override]
        """Render the cells and apply the row's attribute map."""
        canvas = self._w.render(size, focus=focus)
        if (attr_map := self._attr_map(focus)) is None:
            return canvas
        mapped = CompositeCanvas(canvas)
        mapped.fill_attr_apply(attr_map)
        return mapped

    def _measure(self) -> None:
        """Store the packed width of each cell that supports FIXED sizing, ``None`` for the others."""
        if self._span:
            self._cell_widths = (None,) * len(self._layout.columns)
            return
        self._cell_widths = tuple(
            cell.pack((), False)[0] if Sizing.FIXED in cell.sizing() else None for cell in self._cells
        )

    def _cell_changed(self, cell: _TableText) -> None:
        """Measure *cell* again after its text changed, and update its column when the row is registered."""
        if self._span:
            return
        new = cell.pack((), False)[0]
        for index, own in enumerate(self._cells):
            if own is not cell:
                continue
            old = self._cell_widths[index]
            if new == old:
                continue
            self._cell_widths = (*self._cell_widths[:index], new, *self._cell_widths[index + 1 :])
            if self._registered:
                self._layout._cell_width_changed(index, old, new)


class _TableEdgeRow(TableRow):
    """Header or footer row built by a table, which only the table's ``header_attr`` or ``footer_attr`` maps."""

    _column_attrs = False


class _TableHeaderRow(_TableEdgeRow):
    """Header row built by a table, whose focused cell a focus map can mark."""

    _text_cell = _TableLabel

    def __init__(
        self,
        layout: TableLayout,
        *,
        attr: _AttrMapLike | None,
        focus_map: dict[Hashable, Hashable] | None,
    ) -> None:
        """Build the row of the column labels; *focus_map* maps the cell that renders in focus."""
        super().__init__(layout, [column.label for column in layout.columns], attr=attr, selectable=False)
        if focus_map is not None:
            # each cell keeps its own options, which fit the AttrMap around it
            wrapped: list[typing.Any] = [
                (AttrMap(cell, None, focus_map), options) for cell, options in self._w.contents
            ]
            self._w.contents[:] = wrapped


# set_modified_callback raises by design, as in SimpleFocusListWalker
class _TableRows(SimpleFocusListWalker[TableRow]):  # pylint: disable=abstract-method
    """The rows of a table: plain sequences become rows of its layout, and every change is validated first."""

    def __init__(
        self,
        layout: TableLayout,
        rows: Iterable[Sequence[_Cell] | TableRow],
        *,
        maxlen: int | None = None,
    ) -> None:
        self._layout = layout
        self._maxlen = maxlen
        # added to each row's stored index to give its position; lowered when rows are removed at the top
        self._offset = 0
        self._table: Callable[[], Table | None] = lambda: None
        # (first changed position, rows removed, rows added) of the change being applied; None for a reordering
        self._change: tuple[int, tuple[TableRow, ...], tuple[TableRow, ...]] | None = None
        # only the last rows are converted, so the rows past maxlen are neither checked nor measured
        converted = [self._convert(row) for row in (rows if maxlen is None else collections.deque(rows, maxlen))]
        self._validate((0, 0, 1), converted)
        super().__init__(converted)
        # weakly, as a bound method of its own would keep the rows alive until the collector runs
        self.set_validate_contents_modified(_WeakCallback(self, type(self)._validate_modified))

    def _focus_row(self) -> tuple[TableRow, int] | tuple[None, None]:
        """Return the row in focus and its index, or ``(None, None)`` without rows."""
        if (focus := self.focus) is None:
            return None, None
        return self[focus], focus

    def _rows_for_height(self) -> Iterator[tuple[TableRow, bool]]:
        """Yield every row from the first, each with whether it has the focus."""
        focus = self.focus
        return ((row, index == focus) for index, row in enumerate(self))

    def _row_position(self, index: int) -> int:
        """Return the position of the row whose stored index is *index*."""
        return index + self._offset

    def _known_rows(self) -> Iterable[TableRow]:
        """Return every row."""
        return self

    def _focus_settled(self) -> None:
        """Do nothing: the focus moved callback reports every move."""

    def _convert(self, row: Sequence[_Cell] | TableRow) -> TableRow:
        """Return *row* as a row of the layout.

        :raises TableError: a sequence does not fit the columns.
        """
        if isinstance(row, TableRow):
            return row
        return self._layout.row(row)

    def _validate(self, indices: tuple[int, int, int], new_items: Collection[TableRow]) -> None:
        """Reject rows of another layout, the footer, and rows that would be in the table twice.

        :raises TableError: a row is of another layout, is the footer of the table, or would be in the table twice.
        """
        replaced = {id(self[index]) for index in range(*indices)}
        seen: set[int] = set()
        table = self._table()
        for row in new_items:
            if not isinstance(row, TableRow) or row.layout is not self._layout:
                raise TableError(f"{row!r} is not a row of this table's layout")
            if table is not None and row is table._footer:
                raise TableError(f"{row!r} is the footer of the table")
            if id(row) in seen or (row._rows is not None and row._rows() is self and id(row) not in replaced):
                raise TableError(f"{row!r} would be in the table twice")
            seen.add(id(row))

    def _validate_modified(self, indices: tuple[int, int, int], new_items: Collection[TableRow]) -> None:
        """Validate a change and record it for the table's ``"modified"`` handler."""
        self._validate(indices, new_items)
        changed = range(*indices)
        first = min(changed) if changed else indices[0]
        self._change = (first, tuple(self[index] for index in changed), tuple(new_items))

    def _modify(self, focus: typing.Any, change: typing.Any, /, *args: typing.Any, **kwargs: typing.Any) -> typing.Any:
        applied = self._change
        try:
            return super()._modify(focus, change, *args, **kwargs)
        finally:
            self._change = None
            # also when a callback raised: the change is applied by then, and the rows must not stay past maxlen
            if self._maxlen is not None:
                # Only a change that adds rows goes past maxlen, and every such change is recorded before it applies.
                _trim_to_maxlen(self, self._maxlen, None if applied is None else (applied[0], len(applied[2])))

    def append(self, item: Sequence[_Cell] | TableRow) -> None:
        """Append a row; a sequence becomes a row of the layout."""
        super().append(self._convert(item))

    def insert(self, index: typing.SupportsIndex, item: Sequence[_Cell] | TableRow) -> None:
        """Insert a row before *index*; a sequence becomes a row of the layout."""
        super().insert(index, self._convert(item))

    def extend(self, items: Iterable[Sequence[_Cell] | TableRow]) -> None:
        """Append rows; each sequence becomes a row of the layout."""
        super().extend([self._convert(item) for item in items])

    def __setitem__(self, i: typing.SupportsIndex | slice, y: typing.Any) -> None:
        """Replace rows; each sequence becomes a row of the layout."""
        if isinstance(i, slice):
            super().__setitem__(i, [self._convert(item) for item in y])
        else:
            super().__setitem__(i, self._convert(y))
