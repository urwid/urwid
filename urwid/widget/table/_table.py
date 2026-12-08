"""Table: rows of cells under a header, with column widths shared by all rows."""

# The layout, its rows and their table keep one set of bookkeeping between them through their protected members.
# pylint: disable=protected-access

from __future__ import annotations

import contextlib
import typing
import weakref
from typing import Literal

from urwid import signals

from .. import _overflow
from ..attr_map import AttrMapError, _attr_map_dict
from ..constants import OverflowSymbols, Sizing
from ..container import _WeakCallback
from ..listbox import ListBox
from ..scrollable import ScrollBar, _both_scrollbar_arguments, _BothScrollBarOptions
from ._common import TableError
from ._input import _TableInput
from ._layout import TableColumn, TableLayout
from ._row import TableRow, _TableEdgeRow, _TableHeaderRow, _TableRows
from ._scroll_bar import _TableScrollBar
from ._walker import _WalkerRows

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Iterable, Iterator, Sequence

    from ..attr_map import _AttrMapLike
    from ..container import _UnfocusedFocusAttrFunc
    from ..list_walker import ListBoxContentsProto, ListWalker
    from ._row import _Cell, _RowStore


class Table(_TableInput):
    """Rows of cells in columns of shared widths, between a fixed header and footer, and with a focused row.

    The rows scroll in a :class:`ListBox`.
    The header stays on top and the footer stays at the bottom.
    Neither takes the focus, except the header of a sortable table.
    It is a container whose positions are the indexes of the rows in :attr:`body`.
    The header and the footer are not in it.
    A focus path goes on through the focused :class:`TableRow` to its focused cell.
    It is a box and flow widget, and a fixed widget as well when no column is weighted.

    A box size that does not fit the whole table drops the header or the footer by *header_drop* and *footer_drop*.
    A part with a threshold is dropped while keeping it leaves the body fewer rows than the threshold.
    The part with the larger threshold is dropped first; on equal thresholds the footer goes first.
    A part that is kept but does not fit is cut at the bottom.
    The header keeps its rows first, so the footer is cut first.

    Sends ``"focus changed"`` after :attr:`focus_position` changed, also through a change of :attr:`body`,
    with the old and the new position, which is ``None`` while the table is empty.
    A row replaced in place at the focus sends nothing.
    Sends ``"activate"`` with the focus position when the focused row leaves the ``activate`` command
    (:kbd:`enter` and :kbd:`space` by default) unhandled.
    A handler whose result is true consumes the key; otherwise the key is returned, as :class:`Overlay` does for
    ``"menu"``. Every handler runs, whatever the earlier ones returned.
    A mouse click moves the focus and reaches the cell only.
    Sends ``"edge reached"`` with ``"top"`` or ``"bottom"`` when its rows send it, see :class:`ListBox`,
    so that a handler can add rows at that end, such as the next batch of a list loaded in parts.
    In a sortable table, :kbd:`up` at the first row sends ``"top"`` before the header takes the focus.

    :meth:`sort` reorders the rows by a column or a key and records :attr:`sort_column` and :attr:`sort_reverse`.

    A table built with ``body=walker`` shows the rows a list walker gives instead of keeping them in :attr:`body`,
    see :ref:`table-walker`:

    - The walker's widgets are :class:`TableRow` objects of :attr:`layout`; build them with :meth:`TableLayout.row`,
      and pass the :class:`TableLayout` as *columns* so they can be built before the table.
      A widget that is not one raises :exc:`TableError` when the table first asks for it.
    - :attr:`focus_position`, the positions of ``"focus changed"`` and ``"activate"``, :attr:`TableRow.index`
      and the index given to *row_attr* are the walker's positions.
    - ``"focus changed"`` is sent when the walker's focus position differs after the walker's ``"modified"``,
      or after a key or a mouse event the table took.
    - The application changes and sorts the rows through its walker:
      :attr:`body` and :meth:`sort` raise :exc:`TableError`, and :meth:`mark_sorted` draws the sort mark.
    - The scroll bar needs a walker with ``__len__`` or ``__length_hint__``, and :kbd:`home` and :kbd:`end`
      need ``positions()``, as in a :class:`ListBox`.
    - A flow size without *max_rows* asks the walker for every row.

    A width too narrow for the columns hides some of them, see :meth:`TableLayout.widths`.
    With ``overflow="scroll"`` the columns keep their natural widths and scroll sideways instead,
    the header, the rows and the footer together, while the scrollbar stays in place:

    - :kbd:`left` and :kbd:`right` that the focused row leaves unhandled scroll by a column,
      or by the width on screen when a column is wider;
      at the end of the columns they are returned.
    - A focused cell that is selectable, and the focused header label, are scrolled into view when the focus moves.
    - Each edge with columns hidden past it shows a marker of :attr:`overflow_markers` on every row.
      A click with button 1 on it scrolls towards that edge, as the horizontal mouse wheel does.
    - :attr:`overflow_scrollbar` draws a :class:`HorizontalScrollBar` under the columns in place of the markers.
    - :attr:`frozen_columns` keeps columns at the left in place, such as a name column of a wide table.
    - The table supports :class:`SupportsHorizontalScroll` with ``overflow_markers=None`` or ``overflow="hide"``,
      see :meth:`cols_max`.

    A table built with ``sortable=True`` also offers its header for sorting:

    - It sends ``"header activated"`` with the column index for a click with button 1 on a header label,
      and for the ``activate`` command on the focused header label.
      The result of the handlers is used as for ``"activate"``.
      The table does not sort by itself: a handler calls :meth:`sort`.
    - :kbd:`up` at the first row focuses the header, see :attr:`header_column`.
      :kbd:`left` and :kbd:`right` move over the visible labels.
      :kbd:`down`, and :kbd:`tab` with *select_navigation*, go back to the rows.
      Every other key is returned, so :kbd:`up` and :kbd:`shift tab` leave the table.
    - The label of the sorted column carries a mark from *sort_marks*.
      A column too narrow for the label and the mark cuts or wraps the label before the mark.
      A column too narrow for the mark alone cuts the mark.

    A parent that moves its own focus away and back without the entry hook :meth:`enter_selectable`
    finds the header focus as it left it.
    """

    signals: typing.ClassVar[list[str]] = ["focus changed", "activate", "header activated", "edge reached"]

    Symbols: typing.ClassVar[type[OverflowSymbols]] = OverflowSymbols

    def __init__(
        self,
        columns: Sequence[TableColumn] | TableLayout,
        rows: Iterable[Sequence[_Cell] | TableRow] = (),
        *,
        body: ListWalker[typing.Any, TableRow] | None = None,
        header: bool = True,
        header_attr: _AttrMapLike | None = None,
        footer: Sequence[_Cell] | None = None,
        footer_attr: _AttrMapLike | None = None,
        header_drop: int | None = None,
        footer_drop: int | None = None,
        dividechars: int | None = None,
        attr: _AttrMapLike | None = None,
        focus_attr: _AttrMapLike | None = None,
        unfocused_focus_attr: _AttrMapLike | None = None,
        unfocused_focus_attr_func: Callable[[TableRow], _AttrMapLike | None] | None = None,
        max_rows: int | None = None,
        maxlen: int | None = None,
        keep_widest: bool | None = None,
        row_attr: Callable[[int, typing.Any], _AttrMapLike | None] | None = None,
        select_navigation: bool = False,
        wheel: Literal["focus", "view"] = "focus",
        home_end: Literal["any", "selectable"] = "any",
        scrollbar: bool | None = False,
        sortable: bool = False,
        sort_marks: tuple[str, str] | None = (" ^", " v"),
        header_focus_attr: _AttrMapLike | None = None,
        overflow: Literal["hide", "scroll"] = "hide",
        overflow_markers: tuple[str, str] | None = (
            OverflowSymbols.ARROW_ASCII_LEFT,
            OverflowSymbols.ARROW_ASCII_RIGHT,
        ),
        overflow_wheel_step: int = 1,
        overflow_scrollbar: bool | None = False,
        frozen_columns: int = 0,
        **scrollbar_options: typing.Unpack[_BothScrollBarOptions],
    ) -> None:
        """Create the table.

        :param columns: one specification per column; their number is the number of cells of every row.
            A :class:`TableLayout` is used as the table's :attr:`layout`, so rows can be built before the table.
        :param rows: the initial rows, as :class:`TableRow` objects of :attr:`layout` or sequences of cells
        :param body: a list walker whose widgets are :class:`TableRow` objects of :attr:`layout`, shown in place of
            *rows*; see :ref:`table-walker`
        :param header: draw the column labels above the rows
        :param header_attr: attribute map of the header
        :param footer: the cells of a row drawn below the rows, see :attr:`footer`; ``None`` draws no footer
        :param footer_attr: attribute map of a footer built from cells
        :param header_drop: in a box size whose rows do not all fit, drop the header while keeping it
            leaves the body fewer rows than this; ``None`` never drops it
        :param footer_drop: the same threshold for the footer
        :param dividechars: blank screen columns between two visible columns; ``None`` gives 1
        :param attr: attribute map of a row without its own :attr:`TableRow.attr`
        :param focus_attr: attribute map of the focused row without its own :attr:`TableRow.focus_attr`
        :param unfocused_focus_attr: attribute map applied to the focused row while the table renders without
            focus, over the row's own map, as :attr:`ListBox.unfocused_focus_attr` does
        :param unfocused_focus_attr_func: function that gives that map for the focused row,
            instead of *unfocused_focus_attr*; see :attr:`unfocused_focus_attr_func`
        :param max_rows: the most rows of body a flow size shows; ``None`` shows every row
        :param maxlen: the most rows :attr:`body` keeps, see :attr:`maxlen`; ``None`` keeps every row
        :param keep_widest: keep each PACK column as wide as its widest cell so far,
            see :attr:`TableLayout.keep_widest`; ``None`` keeps them with *body* and not with *rows*
        :param row_attr: ``row_attr(index, data)`` called each time a row renders, see :attr:`row_attr`
        :param select_navigation: let the ``'next selectable'`` and ``'prev selectable'`` commands
            (:kbd:`tab` and :kbd:`shift tab`) move across the cells and then to the next or previous row
        :param wheel: what a notch of the mouse wheel moves; see :attr:`wheel`
        :param home_end: what :kbd:`home` and :kbd:`end` move the focus to; see :attr:`home_end`
        :param scrollbar: ``True`` draws a scrollbar beside the rows, ``None`` only when the rows do not fit,
            ``False`` never; while it is on, its column counts in the natural width
        :param sortable: offer the header for sorting, see the class description; needs *header*
        :param sort_marks: the suffixes of the sorted column's label, ascending first, such as
            ``(ScrollBar.Symbols.ARROW_TRIANGLE_UP, ScrollBar.Symbols.ARROW_TRIANGLE_DOWN)``;
            ``None`` draws no mark. Drawn only while *sortable* is set.
        :param header_focus_attr: attribute map of the focused header label, in any form :class:`AttrMap` takes;
            used only while *sortable* is set
        :param overflow: what a width too narrow for the columns does: ``"hide"`` shrinks and hides columns,
            ``"scroll"`` scrolls them; see :attr:`overflow`
        :param overflow_markers: text drawn on every row at an edge past which scrolled columns are hidden,
            such as ``(Table.Symbols.ARROW_TRIANGLE_LEFT, Table.Symbols.ARROW_TRIANGLE_RIGHT)``;
            ``None`` draws none, and an empty string draws none on that side
        :param overflow_wheel_step: columns that a notch of the horizontal mouse wheel,
            or of the vertical wheel with :kbd:`shift`, scrolls the columns by while they scroll
        :param overflow_scrollbar: draw a :class:`HorizontalScrollBar` for the scrolling columns, in place of the
            overflow markers: ``True`` always, ``None`` only while the columns do not fit, ``False`` never;
            see :attr:`overflow_scrollbar`
        :param frozen_columns: how many columns at the left stay in place while the others scroll;
            see :attr:`frozen_columns`
        :param scrollbar_options: the :class:`ScrollBar` parameters with a ``scrollbar_`` prefix,
            such as ``scrollbar_thumb_char``, ``scrollbar_end_markers``, ``scrollbar_side`` and ``scrollbar_attr``,
            ignored while *scrollbar* is ``False``;
            and the :class:`HorizontalScrollBar` parameters with an ``overflow_scrollbar_`` prefix,
            such as ``overflow_scrollbar_side`` and ``overflow_scrollbar_end_markers``,
            ignored while *overflow_scrollbar* is ``False``
        :raises TableError: a column specification, *dividechars*, *max_rows*, *maxlen*, a drop threshold, a row,
            the footer, *sort_marks*, *header_focus_attr* or *frozen_columns* is invalid.
            *sortable* is set without *header*.
            *body* is not a list walker, or comes with *rows* or *maxlen*,
            or *scrollbar* is not ``False`` while *body* has neither ``__len__`` nor ``__length_hint__``.
            *columns* is a layout of another table, or comes with *dividechars* or *keep_widest*.
        :raises TypeError: a keyword argument is neither a parameter of the table nor one of *scrollbar_options*,
            also while *scrollbar* is ``False``.
        :raises ValueError: :class:`ScrollBar` rejects the value of a ``scrollbar_`` parameter,
            or :class:`HorizontalScrollBar` the value of an ``overflow_scrollbar_`` parameter.
            Also when *home_end* is neither ``"any"`` nor ``"selectable"``,
            when *overflow* is neither ``"hide"`` nor ``"scroll"``,
            when *overflow_markers* is not ``None`` or a pair of one-line strings,
            or when *overflow_wheel_step* is below 1.
        """
        overflow = self._valid_overflow(overflow)
        overflow_markers = _overflow.valid_markers(overflow_markers)
        frozen_columns = self._valid_frozen_columns(frozen_columns)
        bar_options, hbar_options = _both_scrollbar_arguments("Table", scrollbar_options)
        if overflow_wheel_step < 1:
            raise ValueError(f"overflow_wheel_step must be at least 1, not {overflow_wheel_step!r}")
        if max_rows is not None and (not isinstance(max_rows, int) or isinstance(max_rows, bool) or max_rows < 0):
            raise TableError(f"max_rows must be None or an int >= 0, not {max_rows!r}")
        if maxlen is not None and (not isinstance(maxlen, int) or isinstance(maxlen, bool) or maxlen < 0):
            raise TableError(f"maxlen must be None or an int >= 0, not {maxlen!r}")
        for name, threshold in (("header_drop", header_drop), ("footer_drop", footer_drop)):
            if threshold is not None and (
                not isinstance(threshold, int) or isinstance(threshold, bool) or threshold < 1
            ):
                raise TableError(f"{name} must be None or an int >= 1, not {threshold!r}")
        if sortable and not header:
            raise TableError("a sortable table needs a header")
        # any rows given, even none, mean the caller expects a table that owns its rows
        if body is not None and (not isinstance(rows, tuple) or rows or maxlen is not None):
            raise TableError("a table with body takes neither rows nor maxlen: they are the walker's")
        layout = self._layout_for(columns, dividechars=dividechars, keep_widest=keep_widest, walker=body is not None)
        match sort_marks:
            case None | tuple((str(), str())):
                pass
            case _:
                raise TableError(f"sort_marks must be None or a tuple of two str, not {sort_marks!r}")
        try:
            header_focus_map = None if header_focus_attr is None else _attr_map_dict(header_focus_attr)
        except AttrMapError as exc:
            raise TableError(f"invalid header_focus_attr {header_focus_attr!r}") from exc
        super().__init__()
        # the horizontal scroll bar, built by the overflow_scrollbar setter at the end
        self._hbar: _TableScrollBar | None = None
        self._layout = layout
        self._sortable = sortable
        self._header = (
            _TableHeaderRow(self._layout, attr=header_attr, focus_map=header_focus_map if sortable else None)
            if header
            else None
        )
        self._sort_marks = sort_marks
        self._sort_column: int | None = None
        self._sort_reverse = False
        # whether the header has the focus, and the column it was last given; see header_column
        self._header_focused = False
        self._header_column: int | None = None
        self._footer: TableRow | None = None
        self._footer_attr = footer_attr
        self.footer = footer
        self._header_drop = header_drop
        self._footer_drop = footer_drop
        self._attr = None if attr is None else _attr_map_dict(attr)
        self._focus_attr = None if focus_attr is None else _attr_map_dict(focus_attr)
        self._row_attr = row_attr
        self._max_rows = max_rows
        self._scrollbar = scrollbar
        self._select_navigation = select_navigation
        self._overflow = overflow
        self._overflow_markers = overflow_markers
        self._overflow_wheel_step = overflow_wheel_step
        self._frozen_columns = frozen_columns
        # the first column of the scrolling columns shown, and the cell or label last scrolled into view
        self._scroll_offset = 0
        self._scroll_target: Hashable = None

        store: _TableRows | _WalkerRows = (
            self._own_rows(rows, maxlen=maxlen, select_navigation=select_navigation)
            if body is None
            else _WalkerRows.of(body, self._layout, select_navigation=select_navigation, scrollbar=scrollbar)
        )
        store._table = weakref.ref(self)
        self._rows = store
        self._layout._owner_changed = weakref.WeakMethod(self._widths_changed)

        self._listbox: ListBox[int] = ListBox(
            store,
            select_navigation=select_navigation,
            unfocused_focus_attr=unfocused_focus_attr,
            # see the unfocused_focus_attr_func setter
            unfocused_focus_attr_func=typing.cast("_UnfocusedFocusAttrFunc | None", unfocused_focus_attr_func),
            focus_when_empty=False,
            wheel=wheel,
            home_end=home_end,
        )
        self._bar = ScrollBar(self._listbox, visible=True, **bar_options) if scrollbar is not False else None
        signals.connect_signal(self._listbox, "edge reached", Table._edge_reached, weak_args=[self])
        if isinstance(store, _TableRows):
            signals.connect_signal(store, "modified", type(self)._rows_modified, weak_args=[self])
            # connected last, so that filling the rows during construction sends no signal
            store.set_focus_moved_callback(_WeakCallback(self, type(self)._focus_moved))
        else:
            signals.connect_signal(store, "modified", type(self)._walker_modified, weak_args=[self])
        self._hbar_options = hbar_options
        self._overflow_scrollbar: bool | None = False
        self.overflow_scrollbar = overflow_scrollbar

    @staticmethod
    def _layout_for(
        columns: Sequence[TableColumn] | TableLayout,
        *,
        dividechars: int | None,
        keep_widest: bool | None,
        walker: bool,
    ) -> TableLayout:
        """Return *columns* when it is a layout, otherwise a new layout of them.

        :param walker: the table is built with a list walker, so *keep_widest* ``None`` means ``True``
        :raises TableError: *columns* is a layout given with *dividechars* or *keep_widest*,
            or the layout of another table; or, as :class:`TableLayout` raises it, a column or *dividechars* is invalid.
        """
        if not isinstance(columns, TableLayout):
            return TableLayout(
                columns,
                dividechars=1 if dividechars is None else dividechars,
                keep_widest=walker if keep_widest is None else keep_widest,
            )
        if dividechars is not None or keep_widest is not None:
            raise TableError("dividechars and keep_widest are given to the TableLayout, not to the table")
        if columns._owner_changed is not None and columns._owner_changed() is not None:
            raise TableError("the layout is the layout of another table")
        return columns

    def _own_rows(
        self,
        rows: Iterable[Sequence[_Cell] | TableRow],
        *,
        maxlen: int | None,
        select_navigation: bool,
    ) -> _TableRows:
        """Return the rows the table keeps itself, made of *rows* and adopted by its layout.

        :raises TableError: *rows* holds a row that does not fit the layout, see :class:`_TableRows`.
        """
        table_rows = _TableRows(self._layout, rows, maxlen=maxlen)
        self._layout._owner_rows = weakref.ref(table_rows)
        rows_ref: weakref.ref[_RowStore] = weakref.ref(table_rows)
        for index, row in enumerate(table_rows):
            self._layout._adopt(row)
            row._index = index
            row._rows = rows_ref
            row._w.select_navigation = select_navigation
        return table_rows

    def _focus_moved(self, old: int | None, new: int | None) -> None:
        self._emit("focus changed", old, new)

    def _walker_modified(self) -> None:
        """Redraw after the list walker of :attr:`body` changed."""
        if not self._rows:
            self._header_focused = False
        self._invalidate()

    def _edge_reached(self, _listbox: ListBox[int], end: Literal["top", "bottom"]) -> None:
        """Send ``"edge reached"`` from the table for *end*, sent by the rows."""
        self._emit("edge reached", end)

    @property
    def overflow_scrollbar(self) -> bool | None:
        """When a :class:`HorizontalScrollBar` is drawn for the scrolling columns, in place of the overflow markers.

        ``True`` always, ``None`` only while the columns do not fit, ``False`` never.
        It has no effect while :attr:`overflow` is ``"hide"``.
        The bar takes a row under or over the table, and only while the table keeps a row of body beside it.
        Where it is not drawn, the overflow markers are.

        :raises ValueError: :class:`HorizontalScrollBar` rejects an ``overflow_scrollbar_`` option of the table.
        """
        return self._overflow_scrollbar

    @overflow_scrollbar.setter
    def overflow_scrollbar(self, overflow_scrollbar: bool | None) -> None:
        hbar = (
            None
            if overflow_scrollbar is False
            else _TableScrollBar(
                self,
                visible=overflow_scrollbar,
                **self._hbar_options,
            )
        )
        self._overflow_scrollbar = overflow_scrollbar
        self._hbar = hbar
        self._invalidate()

    @property
    def body(self) -> _TableRows:
        """The rows of the table, below the header.

        A sequence of cells added to it becomes a :class:`TableRow` of :attr:`layout`, so ``body[i]`` is that row.
        A change is validated before it is applied, and a :exc:`TableError` leaves the rows unchanged.
        Replace every row with ``table.body[:] = rows``.

        :raises TableError: the table was built with a list walker as *body*, which the application changes instead.
        """
        if not isinstance(self._rows, _TableRows):
            raise TableError("a table built with a list walker as body has no list of rows: change the walker")
        return self._rows

    @property
    def footer(self) -> TableRow | None:
        """The row below the rows, such as totals or a summary, or ``None``.

        It shares the column widths, and its cells count in the PACK widths.
        Set it to a sequence of cells, which becomes a row mapped by ``footer_attr`` alone,
        to a :class:`TableRow` of :attr:`layout`, which keeps its own maps and may be a span row, or to ``None``.
        A text cell of the footer re-measures its column when its text changes, as in any row.

        :raises TableError: a row is of another layout or is in :attr:`body`, or the cells do not fit the columns.
        """
        return self._footer

    @footer.setter
    def footer(self, footer: Sequence[_Cell] | TableRow | None) -> None:
        if isinstance(footer, TableRow):
            if footer.layout is not self._layout:
                raise TableError(f"{footer!r} is not a row of this table's layout")
            if footer._rows is not None:
                raise TableError(f"{footer!r} is in the body of a table")
            if not footer._registered:
                # a row removed from the body is released, and its cells count in the widths again only once registered
                self._layout._register(footer)
            self._footer = footer
        elif footer is None:
            self._footer = None
        else:
            self._footer = _TableEdgeRow(self._layout, footer, attr=self._footer_attr, selectable=False)
        self._invalidate()

    @property
    def row_attr(self) -> Callable[[int, typing.Any], _AttrMapLike | None] | None:
        """``row_attr(index, data)``, called each time a row renders, or ``None``.

        A result other than ``None`` is the row's attribute map, in any form :class:`AttrMap` takes,
        over :attr:`TableRow.attr`. A focused row with a focus map uses that instead.
        A change of the rows calls it again for the rows from the changed position on.
        A row's :attr:`TableRow.data` changed or replaced is seen after :meth:`TableRow.invalidate`.
        """
        return self._row_attr

    @row_attr.setter
    def row_attr(self, row_attr: Callable[[int, typing.Any], _AttrMapLike | None] | None) -> None:
        self._row_attr = row_attr
        for row in self._rows._known_rows():
            row._invalidate()
        self._invalidate()

    @property
    def max_rows(self) -> int | None:
        """The most rows of body a flow size shows; ``None`` shows every row."""
        return self._max_rows

    @property
    def maxlen(self) -> int | None:
        """The most rows :attr:`body` keeps, as ``collections.deque`` does.

        ``None`` keeps every row; it is always ``None`` in a table built with a list walker.
        A change that leaves more rows removes the rows past it at the end of :attr:`body` farther from the change.
        Of two ends as far, it is the top.
        So :meth:`~list.append` and :meth:`~list.extend` remove the first rows,
        and an insert at position 0 removes the last ones.
        The removal is a change of its own, after the one that added the rows.
        A table built with more rows keeps the last ones, and does not check or measure the others.
        Together with ``body.follow_end = True`` the table shows the newest rows of a log.

        >>> from urwid import Table, TableColumn
        >>> table = Table([TableColumn("n")], [["1"], ["2"]], maxlen=2, header=False)
        >>> table.body.append(["3"])
        >>> [line.decode() for line in table.render((3,)).text]
        ['2  ', '3  ']
        """
        return self._rows._maxlen if isinstance(self._rows, _TableRows) else None

    @property
    def unfocused_focus_attr(self) -> dict[Hashable, Hashable] | None:
        """Attribute map applied to the focused row while the table renders without focus, see :class:`ListBox`."""
        return self._listbox.unfocused_focus_attr

    @unfocused_focus_attr.setter
    def unfocused_focus_attr(self, attr_map: _AttrMapLike | None) -> None:
        self._listbox.unfocused_focus_attr = attr_map

    @property
    def unfocused_focus_attr_func(self) -> Callable[[TableRow], _AttrMapLike | None] | None:
        """Function that gives :attr:`unfocused_focus_attr` for the focused row.

        It is called with the :class:`TableRow`, and its map is applied over the row's own map.
        See :attr:`ListBox.unfocused_focus_attr_func`.
        """
        return typing.cast("Callable[[TableRow], _AttrMapLike | None] | None", self._listbox.unfocused_focus_attr_func)

    @unfocused_focus_attr_func.setter
    def unfocused_focus_attr_func(self, func: Callable[[TableRow], _AttrMapLike | None] | None) -> None:
        # the list box holds TableRows only, so a function of a TableRow is called with one
        self._listbox.unfocused_focus_attr_func = typing.cast("_UnfocusedFocusAttrFunc | None", func)

    @property
    def wheel(self) -> Literal["focus", "view"]:
        """What a notch of the mouse wheel over the rows moves, see :attr:`ListBox.wheel`."""
        return self._listbox.wheel

    @wheel.setter
    def wheel(self, wheel: Literal["focus", "view"]) -> None:
        """Set what a notch of the mouse wheel moves.

        :raises ValueError: *wheel* is neither ``"focus"`` nor ``"view"``.
        """
        self._listbox.wheel = wheel

    @property
    def home_end(self) -> Literal["any", "selectable"]:
        """What :kbd:`home` and :kbd:`end` move the focus to among the rows, see :attr:`ListBox.home_end`."""
        return self._listbox.home_end

    @home_end.setter
    def home_end(self, home_end: Literal["any", "selectable"]) -> None:
        """Set what :kbd:`home` and :kbd:`end` move the focus to.

        :raises ValueError: *home_end* is neither ``"any"`` nor ``"selectable"``.
        """
        self._listbox.home_end = home_end

    @property
    def contents(self) -> ListBoxContentsProto[int]:
        """The ``(row, None)`` pairs of :attr:`body`, read-only, as :attr:`ListBox.contents` gives them."""
        return self._listbox.contents

    def __iter__(self) -> Iterator[int]:
        """Return the row positions from first to last."""
        return iter(self._listbox)

    def __reversed__(self) -> Iterator[int]:
        """Return the row positions from last to first."""
        return reversed(self._listbox)

    def options(self) -> None:
        """Return ``None``, the options half of every :attr:`contents` item."""

    @property
    def focus(self) -> TableRow | None:
        """The row in focus, or ``None`` when the table is empty."""
        return self._rows._focus_row()[0]

    @property
    def focus_position(self) -> int:
        """The index of the row in focus, or its position in the list walker of a table built with one.

        :raises IndexError: the table is empty, or the position set is not an index of a row.
        """
        if (position := self._rows._focus_row()[1]) is None:
            raise IndexError("No focus_position, Table is empty")
        return position

    @focus_position.setter
    def focus_position(self, position: int) -> None:
        self.set_focus(position)

    def set_focus(self, position: int, coming_from: Literal["above", "below"] | None = None) -> None:
        """Focus the row at *position*, as :meth:`ListBox.set_focus` does.

        A row on screen from the old focus is brought just into view.
        Without *coming_from*:

        - a row on screen keeps its cursor and nested focus;
        - a row off screen is centred and keeps its nested focus.

        With *coming_from*:

        - a row on screen takes the cursor from that edge, at the preferred column;
        - a row off screen is placed at that edge and keeps its nested focus.

        The focus leaves the header of a sortable table.

        :param position: the index of the row, or a position of the list walker of a table built with one
        :param coming_from: ``"above"`` or ``"below"`` when the old focus is on that side of the new one
        :raises IndexError: *position* is not an index of a row, the table is empty,
            or the list walker raises it for *position*.
        :raises ListBoxError: *coming_from* is not ``"above"``, ``"below"`` or ``None``.
        """
        if not isinstance(self._rows, _TableRows):
            header_focused = self._header_focused
            old = self._rows._focus_row()[1]
            self._end_header_focus()
            returned = False
            try:
                self._listbox.set_focus(position, coming_from)
                returned = True
            finally:
                # A walker that rejected the position without moving its focus leaves the header its focus,
                # and one that moved and then raised still reports the move.
                # A walker that also fails these calls keeps the error it raised first.
                if not returned:
                    with contextlib.suppress(Exception):
                        if header_focused and self._rows._focus_row()[1] == old:
                            self._header_focused = True
                            self._invalidate()
                        self._rows._focus_settled()
            self._rows._focus_settled()
            return
        if not isinstance(position, int) or not 0 <= position < len(self._rows):
            raise IndexError(f"No Table row at position {position!r}")
        self._end_header_focus()
        self._listbox.set_focus(position, coming_from)

    def selectable(self) -> bool:
        """Return whether the table has a row to focus."""
        return self._listbox.selectable()

    def enter_selectable(self, *, reverse: bool = False) -> None:
        """Start at the first selectable cell of the first selectable row, or at the last one when *reverse* is set.

        It is the entry hook a parent container calls.
        It moves the focus within the rows only when the table was built with ``select_navigation``,
        see :ref:`select-navigation`.
        It always takes the focus off the header of a sortable table.

        :param reverse: start at the last selectable cell of the last selectable row instead.
        """
        self._end_header_focus()
        self._listbox.enter_selectable(reverse=reverse)
        self._rows._focus_settled()

    def sizing(self) -> frozenset[Sizing]:
        """Return BOX and FLOW, and FIXED as well when no column is weighted.

        A weighted column counts also while :attr:`TableLayout.column_order` hides it.
        """
        if any(isinstance(column.width, tuple) for column in self._layout.columns):
            return frozenset((Sizing.BOX, Sizing.FLOW))
        return frozenset((Sizing.BOX, Sizing.FLOW, Sizing.FIXED))
