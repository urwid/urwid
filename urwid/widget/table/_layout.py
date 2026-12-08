"""TableColumn and TableLayout: the columns of a table and the widths they share."""

# The layout, its rows and their table keep one set of bookkeeping between them through their protected members.
# pylint: disable=protected-access

from __future__ import annotations

import collections
import contextlib
import itertools
import math
import numbers
import typing
import weakref
from typing import Literal

from ..attr_map import AttrMapError, _attr_map_dict
from ..columns import _shrink_by_slack
from ..constants import Align, WHSettings, WrapMode
from ..container import _share_by_weight
from ..text import Text
from ._common import TableError
from ._row import TableRow, _TableColumns, _TableRows

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Iterable, Iterator, Mapping, Sequence

    from urwid.util import _TagMarkup

    from ..attr_map import _AttrMapLike
    from ._row import _Cell


# The number of maxcol values whose allocated widths a layout keeps:
# a table renders at one width, and a dialog asks for the natural width beside it.
_ALLOCATIONS_KEPT = 2


_TEXT_ALIGNS = frozenset((Align.LEFT, Align.CENTER, Align.RIGHT))


_TEXT_WRAPS = frozenset((WrapMode.SPACE, WrapMode.CLIP, WrapMode.ELLIPSIS))


class TableColumn(typing.NamedTuple):
    """Specification of one table column.

    The width is one of:

    - :attr:`WHSettings.PACK`: as wide as the widest cell that can be measured, and the label, up to *max_width*;
    - a number of screen columns, where 0 hides the column;
    - ``(WHSettings.WEIGHT, weight)``: a share of the room left by the other columns.

    *align* and *wrap* apply to the cells given as text; a cell given as a widget keeps its own.
    *attr* maps every cell of the column; :class:`TableRow` gives the order in which it and the row maps apply.
    *priority* decides which column a lack of room hides first, see :meth:`TableLayout.widths`.
    *key* names the column wherever a column index is accepted, see :meth:`TableLayout.column_index`.
    A :class:`TableLayout` validates the specification when it takes it.
    """

    #: Header text, drawn by :class:`Table` with ``header=True``.
    label: _TagMarkup = ""
    width: Literal[WHSettings.PACK] | int | tuple[Literal[WHSettings.WEIGHT], int | float] = WHSettings.PACK
    #: The narrowest a PACK or WEIGHT column becomes before the table hides a column instead.
    #: A PACK column whose cells and label are narrower keeps the width of its widest cell and label instead, unless
    #: it holds a cell that cannot be measured, which counts as this wide.
    #: :attr:`WHSettings.PACK`, for a PACK column only, keeps it as wide as its widest cell and its label.
    min_width: int | Literal[WHSettings.PACK] = 1
    align: Literal[Align.LEFT, Align.CENTER, Align.RIGHT] = Align.LEFT
    wrap: Literal[WrapMode.SPACE, WrapMode.CLIP, WrapMode.ELLIPSIS] = WrapMode.CLIP
    #: Attribute map of the column's cells; the header label, a footer built from cells and a span row do not use it.
    attr: _AttrMapLike | None = None
    #: Columns are hidden for lack of room in ascending order of this value; equal values go rightmost first.
    priority: int = 0
    #: A name accepted in place of the column's index: any hashable object except a number, unique in a layout.
    key: Hashable | None = None
    #: The widest a PACK column becomes, or ``None`` for no limit.
    #: A wider cell or label is cut or wrapped by *wrap*, as in a column narrowed for lack of room.
    max_width: int | None = None


class TableLayout:
    """Column widths shared by every row built through the layout, with or without a :class:`Table`.

    Cells are measured once, when their row is built.
    A text cell the layout made measures itself again when its text changes.
    Another widget whose width changed needs :meth:`invalidate_widths`.
    A PACK column follows its widest cell, so it narrows when that row goes, unless :attr:`keep_widest` is set.

    :attr:`column_order` shows, hides and reorders the columns.
    The cells of a row and every column index keep the order of :attr:`columns` whatever it is.

    >>> from urwid import Pile
    >>> layout = TableLayout([TableColumn(), TableColumn(align="right")])
    >>> pile = Pile([layout.row(["name", "1"]), layout.row(["n", "22"])])
    >>> [line.decode() for line in pile.render((10,)).text]
    ['name  1   ', 'n    22   ']
    """

    def __init__(self, columns: Sequence[TableColumn], *, dividechars: int = 1, keep_widest: bool = False) -> None:
        """Validate the column specifications.

        :param columns: one specification per column
        :param dividechars: blank screen columns between two visible columns
        :param keep_widest: see :attr:`keep_widest`
        :raises TableError: a specification or *dividechars* is invalid, or two columns have the same key;
            the message names the column index.
        """
        if not isinstance(dividechars, int) or isinstance(dividechars, bool) or dividechars < 0:
            raise TableError(f"dividechars must be an int >= 0, not {dividechars!r}")
        self._columns = tuple(columns)
        self._dividechars = dividechars
        self._keep_widest = keep_widest
        # per column: the kind of width, the given width or the weight, and the attribute map of its cells
        self._kinds: tuple[WHSettings, ...] = ()
        self._amounts: tuple[int | float, ...] = ()
        self._attrs: tuple[dict[Hashable, Hashable] | None, ...] = ()
        kinds: list[WHSettings] = []
        amounts: list[int | float] = []
        attrs: list[dict[Hashable, Hashable] | None] = []
        for index, column in enumerate(self._columns):
            kind, amount, attr_map = self._validate_column(index, column)
            kinds.append(kind)
            amounts.append(amount)
            attrs.append(attr_map)
        self._kinds = tuple(kinds)
        self._amounts = tuple(amounts)
        self._attrs = tuple(attrs)
        labels = [Text(column.label) for column in self._columns]
        self._label_widths = tuple(label.pack(())[0] for label in labels)
        self._key_index = self._keys(labels)
        # the shown columns left to right, and every column in the order a row arranges its cells:
        # the shown ones, then the hidden ones by index; a new tuple per change, so a row compares it by identity
        self._identity = tuple(range(len(self._columns)))
        self._order = self._identity
        self._display = self._identity
        self._shown = frozenset(self._identity)
        self._drop_sequence = self._drop_order()
        # the widest measured cell of each PACK column (0 for the other columns) over the registered rows
        self._pack_max = [0] * len(self._columns)
        # the number of registered rows, span rows aside, with a cell that cannot be measured in each PACK column
        self._pack_unmeasured = [0] * len(self._columns)
        self._natural = self._natural_from_maxima()
        # rows built through this layout and not in a table, with their count: a smaller len() means some were
        # collected, and the maxima are recomputed without them
        self._free_rows: weakref.WeakSet[TableRow] = weakref.WeakSet()
        self._free_count = 0
        # the rows of the table that owns this layout, set by the table
        self._owner_rows: weakref.ref[_TableRows] | None = None
        self._owner_changed: weakref.WeakMethod[Callable[[], None]] | None = None
        self._allocations: dict[int, tuple[int, ...]] = {}
        # the row columns laid out since the last width change: the only ones that can hold a canvas at the old widths
        self._rendered: weakref.WeakSet[_TableColumns] = weakref.WeakSet()

    @staticmethod
    def _validate_column(
        index: int,
        column: TableColumn,
    ) -> tuple[WHSettings, int | float, dict[Hashable, Hashable] | None]:
        """Return the kind of width of *column*, its given width or weight, and its attribute map as a dict.

        :raises TableError: *column* is not a valid specification.
        """
        if not isinstance(column, TableColumn):
            raise TableError(f"column {index}: a TableColumn is expected, not {column!r}")
        width = column.width
        if width == WHSettings.PACK:
            kind: WHSettings = WHSettings.PACK
            amount: int | float = 0
        elif isinstance(width, int) and not isinstance(width, bool):
            if width < 0:
                raise TableError(f"column {index}: a given width must be >= 0, not {width!r}")
            kind, amount = WHSettings.GIVEN, width
        elif isinstance(width, tuple) and len(width) == 2 and width[0] == WHSettings.WEIGHT:
            weight = width[1]
            if (
                not isinstance(weight, (int, float))
                or isinstance(weight, bool)
                or not math.isfinite(weight)
                or weight <= 0
            ):
                raise TableError(f"column {index}: a weight must be a finite number > 0, not {weight!r}")
            kind, amount = WHSettings.WEIGHT, weight
        else:
            raise TableError(f"column {index}: invalid width {width!r}")
        if (
            kind != WHSettings.GIVEN
            and not kind == column.min_width == WHSettings.PACK
            and (not isinstance(column.min_width, int) or isinstance(column.min_width, bool) or column.min_width < 1)
        ):
            raise TableError(
                f"column {index}: min_width must be an int >= 1, or PACK for a PACK width, not {column.min_width!r}"
            )
        if column.max_width is not None:
            if kind != WHSettings.PACK:
                raise TableError(f"column {index}: max_width needs a PACK width, not {width!r}")
            if not isinstance(column.max_width, int) or isinstance(column.max_width, bool) or column.max_width < 1:
                raise TableError(f"column {index}: max_width must be an int >= 1 or None, not {column.max_width!r}")
            if column.min_width == WHSettings.PACK:
                raise TableError(f"column {index}: min_width PACK keeps the widest cell, so it excludes max_width")
            if column.min_width > column.max_width:
                raise TableError(
                    f"column {index}: min_width {column.min_width!r} is above max_width {column.max_width!r}"
                )
        if not isinstance(column.priority, int) or isinstance(column.priority, bool):
            raise TableError(f"column {index}: priority must be an int, not {column.priority!r}")
        if column.align not in _TEXT_ALIGNS:
            raise TableError(f"column {index}: invalid align {column.align!r}")
        if column.wrap not in _TEXT_WRAPS:
            raise TableError(f"column {index}: invalid wrap {column.wrap!r}")
        try:
            attr_map = None if column.attr is None else _attr_map_dict(column.attr)
        except AttrMapError as exc:
            raise TableError(f"column {index}: invalid attr {column.attr!r}") from exc
        return kind, amount, attr_map

    def _keys(self, labels: Sequence[Text]) -> dict[Hashable, int]:
        """Return the column index of each explicit key and each generated key.

        A column without a key gets the text of its label, stripped and in lower case,
        unless that text is empty, is bytes, is an explicit key, or is the text of another such column.

        :raises TableError: an explicit key is a number or is not hashable, or two columns have the same one.
        """
        key_index: dict[Hashable, int] = {}
        for index, column in enumerate(self._columns):
            if column.key is None:
                continue
            # a number would read as an index: 1.0 == 1 and True == 1
            if isinstance(column.key, numbers.Number):
                raise TableError(f"column {index}: a key must not be a number, not {column.key!r}")
            try:
                other = key_index.setdefault(column.key, index)
            except TypeError as exc:
                raise TableError(f"column {index}: a key must be hashable, not {column.key!r}") from exc
            if other != index:
                raise TableError(f"column {index}: key {column.key!r} is already the key of column {other}")
        names = [
            label.text.strip().lower() if column.key is None and isinstance(label.text, str) else ""
            for column, label in zip(self._columns, labels, strict=True)
        ]
        counts = collections.Counter(names)
        for index, name in enumerate(names):
            if name and counts[name] == 1 and name not in key_index:
                key_index[name] = index
        return key_index

    @property
    def columns(self) -> tuple[TableColumn, ...]:
        """The column specifications."""
        return self._columns

    def column_index(self, column: int | Hashable) -> int:
        """Return the index of the column given by its index or its key.

        A column without a :attr:`TableColumn.key` is also found by the text of its label,
        stripped and in lower case, while no other column has that text or that key.

        >>> layout = TableLayout([TableColumn("Name"), TableColumn("Last change", key="mtime")])
        >>> layout.column_index("name"), layout.column_index("mtime"), layout.column_index(1)
        (0, 1, 1)

        :raises IndexError: *column* names no column: an ``int`` out of range, a ``bool``, or an unknown key.
        """
        if not isinstance(column, bool):
            if isinstance(column, int):
                if 0 <= column < len(self._columns):
                    return column
            else:
                with contextlib.suppress(KeyError, TypeError):
                    return self._key_index[column]
        raise IndexError(f"No Table column at index or key {column!r}")

    @property
    def column_order(self) -> tuple[int, ...]:
        """The indexes of the shown columns, left to right.

        By default it is every column, in the order of :attr:`columns`.
        Set it to an iterable of column indexes and keys, each column at most once.
        A column left out is hidden, and an empty order hides every column.
        A row whose focused cell the order hides passes the focus to the nearest visible shown cell by index,
        a selectable one first.
        Only what is drawn, and what the keys and the mouse reach, follows the order:
        the cells of a row, :meth:`widths` and every column index keep the order of :attr:`columns`.
        A lack of room hides the shown columns only, see :meth:`widths`.

        >>> layout = TableLayout([TableColumn("Name"), TableColumn("Size"), TableColumn("Note")])
        >>> layout.column_order = ("note", 0)
        >>> layout.column_order
        (2, 0)
        >>> [line.decode() for line in layout.row(["a", "1", "x"]).render((9,)).text]
        ['x    a   ']

        :raises IndexError: a value set names no column, see :meth:`column_index`.
        :raises TableError: the value set names a column twice, or is a string rather than an iterable of columns.
            A rejected value leaves the order unchanged.
        :raises TypeError: the value set is not iterable.
        """
        return self._order

    @column_order.setter
    def column_order(self, order: Iterable[int | Hashable]) -> None:
        if isinstance(order, (str, bytes)):
            raise TableError(f"column_order is an iterable of columns, not text: {order!r}")
        indexes = tuple(self.column_index(column) for column in order)
        shown = frozenset(indexes)
        if len(shown) != len(indexes):
            raise TableError(f"a column is named twice in the column order {indexes!r}")
        if indexes == self._order:
            return
        self._order = indexes
        self._shown = shown
        self._display = (*indexes, *(index for index in self._identity if index not in shown))
        self._drop_sequence = self._drop_order()
        self._layout_changed()
        # the focus moves off a hidden column by the order in force, not by the order a row was next drawn at
        for row in self._iter_rows():
            row._w._sync()

    def _drop_order(self) -> tuple[int, ...]:
        """Return the shown columns in the order a lack of room hides them.

        A column of given width 0 is never visible, so it is never in it.
        """
        place = {index: position for position, index in enumerate(self._order)}
        return tuple(
            sorted(
                (index for index in self._order if self._kinds[index] != WHSettings.GIVEN or self._amounts[index]),
                key=lambda index: (self._columns[index].priority, -place[index]),
            )
        )

    @property
    def keep_widest(self) -> bool:
        """Whether each PACK column stays as wide as the widest cell it held since the last :meth:`invalidate_widths`.

        A row that goes, or a cell that narrows, then leaves the column as it was.
        So the columns of a moving window of rows, such as a log, keep their places on screen.
        :meth:`invalidate_widths` measures the rows again and lets the columns narrow to their widest cell now.
        """
        return self._keep_widest

    @property
    def dividechars(self) -> int:
        """Blank screen columns between two visible columns."""
        return self._dividechars

    def row(
        self,
        cells: Sequence[_Cell],
        *,
        data: typing.Any = None,
        attr: _AttrMapLike | None = None,
        focus_attr: _AttrMapLike | None = None,
        selectable: bool = True,
        span: bool = False,
    ) -> TableRow:
        """Build a row of this layout; see :class:`TableRow` for the arguments.

        :raises TableError: the row does not fit the columns, see :class:`TableRow`.
        """
        return TableRow(
            self,
            cells,
            data=data,
            attr=attr,
            focus_attr=focus_attr,
            selectable=selectable,
            span=span,
        )

    def widths(self, maxcol: int) -> tuple[int, ...]:
        """Return the width of each column at *maxcol* screen columns.

        The widths and a divider between every two visible columns fit in *maxcol*.
        A width of 0 hides the column, as it does for a column out of :attr:`column_order`.
        The widths are in the order of :attr:`columns`.
        When the natural widths do not fit, the weighted columns are at their minimum first,
        then the PACK columns shrink in proportion to how far they are above their minimum,
        and as the last resort a visible column is hidden: the lowest :attr:`TableColumn.priority` first,
        the rightmost on screen of equal priorities first.
        The remaining columns are then laid out again from their natural widths.
        A hidden column stays hidden at that width even when hiding a later one leaves room for it.
        A given width never shrinks.

        :raises TableError: *maxcol* is negative.
        """
        if maxcol < 0:
            raise TableError(f"maxcol must be >= 0, not {maxcol!r}")
        self._check_collected()
        if (widths := self._allocations.pop(maxcol, None)) is None:
            widths = self._allocate(maxcol)
            if len(self._allocations) >= _ALLOCATIONS_KEPT:
                del self._allocations[next(iter(self._allocations))]
        self._allocations[maxcol] = widths
        return widths

    def natural_width(self) -> int:
        """Return the smallest width at which no column shrinks or is hidden.

        It is the sum of the natural widths of the shown columns and their dividers,
        where a weighted column counts at its minimum.
        """
        self._check_collected()
        visible = [
            self._natural[index]
            for index in self._order
            if self._kinds[index] != WHSettings.GIVEN or self._natural[index]
        ]
        return sum(visible) + self._dividechars * max(len(visible) - 1, 0)

    def _column_spans(self, maxcol: int) -> dict[int, tuple[int, int]]:
        """Return ``{index: (start, width)}`` of each visible column at *maxcol*, left to right."""
        spans: dict[int, tuple[int, int]] = {}
        start = 0
        widths = self.widths(maxcol)
        for index in self._order:
            if width := widths[index]:
                spans[index] = (start, width)
                start += width + self._dividechars
        return spans

    def invalidate_widths(self) -> None:
        """Measure every cell of every registered row again.

        Call it after a cell widget given by the caller changed its packed width.
        Text cells the layout made from text markup do not need it.
        With :attr:`keep_widest`, the widths of cells that are gone, and those given to :meth:`widen`, stop counting.
        """
        for row in self._iter_rows():
            row._measure()
        self._recompute_maxima(range(len(self._columns)), keep=False)
        self._update_natural()

    def widen(self, widths: Mapping[int | Hashable, int]) -> None:
        """Make PACK columns at least as wide as given.

        It is for widths the application knows without a row, such as the longest value its data holds,
        or the digits of the largest number a column can show.
        A column is named by its index or its key, see :meth:`column_index`.
        A width counts as a measured cell does, so a column already wider keeps its width,
        and a column with a :attr:`TableColumn.max_width` becomes no wider than that.
        A column named twice, by its index and its key, takes the larger width.
        It needs :attr:`keep_widest`.
        The widths last until :meth:`invalidate_widths`.

        >>> layout = TableLayout([TableColumn("PID", key="pid"), TableColumn("Command")], keep_widest=True)
        >>> layout.widen({"pid": 7})
        >>> layout.widths(30)
        (7, 7)

        :param widths: screen columns per column, each an int of at least 0
        :raises TableError: the layout does not keep the widest widths, a column is not PACK,
            or a width is not an int of at least 0.
        :raises IndexError: a column index or key names no column.
        """
        if not self._keep_widest:
            raise TableError("widen() needs a layout built with keep_widest=True")
        resolved: dict[int, int] = {}
        for column, width in widths.items():
            index = self.column_index(column)
            if self._kinds[index] != WHSettings.PACK:
                raise TableError(f"column {column!r} is not a PACK column")
            if not isinstance(width, int) or isinstance(width, bool) or width < 0:
                raise TableError(f"the width of column {column!r} must be an int >= 0, not {width!r}")
            resolved[index] = max(resolved.get(index, 0), width)
        for index, width in resolved.items():
            self._pack_max[index] = max(self._pack_max[index], width)
        self._update_natural()

    def _natural_from_maxima(self) -> tuple[int, ...]:
        """Return the natural width of each column from the measured maxima."""
        natural: list[int] = []
        for column, kind, amount, label, measured, unmeasured in zip(
            self._columns,
            self._kinds,
            self._amounts,
            self._label_widths,
            self._pack_max,
            self._pack_unmeasured,
            strict=True,
        ):
            if kind == WHSettings.GIVEN:
                natural.append(int(amount))
            elif kind == WHSettings.PACK:
                room = column.min_width if isinstance(column.min_width, int) and unmeasured else 1
                widest = max(room, label, measured)
                natural.append(widest if column.max_width is None else min(widest, column.max_width))
            else:
                # The layout accepts min_width PACK on a PACK column only.
                natural.append(typing.cast("int", column.min_width))
        return tuple(natural)

    def _allocate(self, maxcol: int) -> tuple[int, ...]:
        """Compute the widths at *maxcol*, as :meth:`widths` describes."""
        natural = self._natural
        kinds = self._kinds
        # the narrowest each PACK column shrinks to; a weighted column keeps its min_width in _grow()
        minimums = {
            index: min(column.min_width, natural[index]) if isinstance(column.min_width, int) else natural[index]
            for index, column in enumerate(self._columns)
            if kinds[index] == WHSettings.PACK
        }
        visible = [index for index in self._order if kinds[index] != WHSettings.GIVEN or natural[index]]
        drops = iter(self._drop_sequence)
        while visible:
            widths = [0] * len(natural)
            for index in visible:
                widths[index] = natural[index]
            reserved = sum(widths) + self._dividechars * (len(visible) - 1)
            if reserved <= maxcol:
                self._grow([index for index in visible if kinds[index] == WHSettings.WEIGHT], widths, maxcol - reserved)
                return tuple(widths)

            deficit = reserved - maxcol
            packed = {index: minimums[index] for index in visible if kinds[index] == WHSettings.PACK}
            if sum(widths[index] - minimum for index, minimum in packed.items()) >= deficit:
                _shrink_by_slack(widths, packed, deficit)
                return tuple(widths)

            # the last resort: a row wider than maxcol is the only alternative
            visible.remove(next(drops))
        return (0,) * len(natural)

    def _grow(self, weighted: list[int], widths: list[int], extra: int) -> None:
        """Share *extra* screen columns and the minimums of the *weighted* columns by weight, as Columns does."""
        if not weighted:
            return
        # The layout accepts min_width PACK on a PACK column only.
        minimums = {index: typing.cast("int", self._columns[index].min_width) for index in weighted}
        grow = extra + sum(minimums.values())
        shares = _share_by_weight(
            grow,
            sorted((self._amounts[index], index) for index in weighted),
            minimums=minimums,
            by_weight=True,
        )
        for index, width in shares.items():
            widths[index] = width
        # pinning to a minimum can leave the total above the room: take it back from the widest weighted columns
        excess = sum(shares.values()) - grow
        while excess > 0:
            widest = max((index for index in weighted if widths[index] > minimums[index]), key=lambda i: widths[i])
            widths[widest] -= 1
            excess -= 1

    def _iter_rows(self) -> Iterator[TableRow]:
        """Yield the registered rows: those built through the layout and still alive, and those of its table."""
        owner = None if self._owner_rows is None else self._owner_rows()
        return itertools.chain(list(self._free_rows), () if owner is None else owner)

    def _recompute_maxima(self, indices: Iterable[int], *, keep: bool = True) -> None:
        """Set the maxima of the PACK columns among *indices* from the stored widths, in one pass over the rows.

        :param keep: with :attr:`keep_widest`, never lower a maximum
        """
        columns = [index for index in indices if self._kinds[index] == WHSettings.PACK]
        if not columns:
            return
        maxima = dict.fromkeys(columns, 0)
        unmeasured = dict.fromkeys(columns, 0)
        for row in self._iter_rows():
            widths = row._cell_widths
            for index in columns:
                if (width := widths[index]) is None:
                    unmeasured[index] += not row._span
                elif width > maxima[index]:
                    maxima[index] = width
        for index, width in maxima.items():
            self._pack_max[index] = max(width, self._pack_max[index]) if keep and self._keep_widest else width
            self._pack_unmeasured[index] = unmeasured[index]

    def _update_natural(self) -> None:
        """Recompute the natural widths from the maxima, and drop what was laid out with them if they changed."""
        natural = self._natural_from_maxima()
        if natural == self._natural:
            return
        self._natural = natural
        self._layout_changed()

    def _layout_changed(self) -> None:
        """Drop the allocated widths and what was laid out with them.

        The table that owns the layout is told as well.
        """
        self._allocations.clear()
        rendered = list(self._rendered)
        self._rendered.clear()
        for columns in rendered:
            columns._invalidate()
        callback = None if self._owner_changed is None else self._owner_changed()
        if callback is not None:
            callback()

    def _check_collected(self) -> None:
        """Recompute the maxima when a row built through the layout was collected since the last check."""
        if len(self._free_rows) != self._free_count:
            self._free_count = len(self._free_rows)
            if self._keep_widest and not any(self._pack_unmeasured):
                # the maxima never fall, and no column counts an unmeasured cell, so the collection changes nothing
                return
            self._recompute_maxima(range(len(self._columns)))
            self._update_natural()

    def _record_rendered(self, columns: _TableColumns) -> None:
        """Remember that *columns* was laid out with the current widths."""
        self._rendered.add(columns)

    def _add_widths(self, row: TableRow) -> None:
        """Count the stored widths of a row that became registered."""
        for index, width in enumerate(row._cell_widths):
            if self._kinds[index] != WHSettings.PACK:
                continue
            if width is None:
                self._pack_unmeasured[index] += not row._span
            elif width > self._pack_max[index]:
                self._pack_max[index] = width
        self._update_natural()

    def _cell_width_changed(self, index: int, old: int | None, new: int | None) -> None:
        """Update the maximum of column *index* after a registered cell was measured again."""
        if self._kinds[index] != WHSettings.PACK:
            return
        if new is not None and new > self._pack_max[index]:
            self._pack_max[index] = new
        elif old is not None and old >= self._pack_max[index] and not self._keep_widest:
            self._recompute_maxima((index,))
        self._update_natural()

    def _register(self, row: TableRow) -> None:
        """Register a new row as built through the layout and not in a table."""
        self._check_collected()
        self._free_rows.add(row)
        self._free_count += 1
        row._registered = True
        self._add_widths(row)

    def _adopt(self, row: TableRow) -> None:
        """Count *row* as a row of the table that owns the layout."""
        if row._registered:
            self._check_collected()
            if row in self._free_rows:
                self._free_rows.discard(row)
                self._free_count -= 1
            return
        row._registered = True
        self._add_widths(row)

    def _release(self, rows: Iterable[TableRow]) -> None:
        """Stop counting *rows*, removed from the table that owns the layout, recomputing each column once."""
        affected: set[int] = set()
        for row in rows:
            row._registered = False
            if row._span:
                # a span row is neither measured nor counted
                continue
            for index, width in enumerate(row._cell_widths):
                # an unmeasured cell leaves the count of its column, a measured one may have been its maximum
                if width is None or (not self._keep_widest and width >= self._pack_max[index]):
                    affected.add(index)
        self._recompute_maxima(sorted(affected))
        self._update_natural()
