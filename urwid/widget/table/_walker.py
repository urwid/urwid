"""The rows of a :class:`Table` that a list walker gives."""

# The layout, its rows and their table keep one set of bookkeeping between them through their protected members.
# pylint: disable=protected-access

from __future__ import annotations

import operator
import typing
import weakref
from collections.abc import Sized

from urwid import signals

from ..list_walker import EstimatedSized, ListWalker
from ..listbox._common import _body_widget_at
from ._common import TableError
from ._row import TableRow

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator

    from ..list_walker import ScrollSupportingBody
    from ._layout import TableLayout
    from ._row import _RowStore
    from ._table import Table


class _WalkerRows(ListWalker[int, TableRow]):
    """The rows a list walker gives, between the walker and the list box of a table.

    It returns the walker's rows and positions unchanged, after checking each row and tying it to the table.
    It sends ``"modified"`` when the walker does.
    The positions are the walker's, typed ``int`` as the table's are; a walker may use any position objects,
    which the table compares by equality only.
    A walker with ``__len__`` or ``__length_hint__`` is wrapped by a subclass that has it,
    since a list box decides by the class whether it can draw a scroll bar.
    """

    def __init__(
        self,
        walker: ListWalker[typing.Any, TableRow],
        layout: TableLayout,
        *,
        select_navigation: bool,
    ) -> None:
        """Wrap *walker*, whose rows are rows of *layout*.

        Each row gets *select_navigation*.
        """
        self._walker = walker
        self._layout = layout
        self._select_navigation = select_navigation
        self._table: Callable[[], Table | None] = lambda: None
        self._ref: weakref.ref[_RowStore] = weakref.ref(self)
        # the rows returned so far that are still alive, for a change of the table's row_attr
        self._shown: weakref.WeakSet[TableRow] = weakref.WeakSet()
        # the focus position the table last reported, for "focus changed"
        self._focus: typing.Any = walker.get_focus()[1]
        # weakly, so the walker does not keep the table alive
        signals.connect_signal(walker, "modified", type(self)._walker_modified, weak_args=[self])

    @staticmethod
    def of(
        walker: ListWalker[typing.Any, TableRow],
        layout: TableLayout,
        *,
        select_navigation: bool,
        scrollbar: bool | None,
    ) -> _WalkerRows:
        """Return the rows of *walker*, of the class that gives its length if it has one.

        :param walker: the list walker of the table's rows
        :param layout: the layout the rows have to be of
        :param select_navigation: the table's *select_navigation*, given to each row
        :param scrollbar: the table's *scrollbar*, which needs a length
        :raises TableError: *walker* is not a list walker,
            or *scrollbar* is not ``False`` while *walker* has neither ``__len__`` nor ``__length_hint__``.
        """
        if not isinstance(walker, ListWalker):
            raise TableError(f"body must be a list walker, not {walker!r}")
        if isinstance(walker, Sized):
            return _SizedWalkerRows(walker, layout, select_navigation=select_navigation)
        if isinstance(walker, EstimatedSized):
            return _EstimatedWalkerRows(walker, layout, select_navigation=select_navigation)
        if scrollbar is not False:
            raise TableError("a scrollbar needs a body with __len__ or __length_hint__")
        return _WalkerRows(walker, layout, select_navigation=select_navigation)

    def _walker_modified(self) -> None:
        """Pass ``"modified"`` on, then report a focus the change moved."""
        self._modified()
        self._focus_settled()

    def _focus_settled(self) -> None:
        """Send ``"focus changed"`` from the table when the walker's focus position differs from the last one."""
        new = self._walker.get_focus()[1]
        old, self._focus = self._focus, new
        if old != new and (table := self._table()) is not None:
            table._focus_moved(old, new)

    def _checked(self, row: TableRow | None, position: typing.Any) -> tuple[TableRow, int] | tuple[None, None]:
        """Return *row* at *position* after checking it and tying it to the table.

        :returns: ``(None, None)`` when *row* is ``None``.
        :raises TableError: *row* is not a row of the table's layout, or is the footer of the table.
        """
        if row is None:
            return None, None
        if not isinstance(row, TableRow) or row.layout is not self._layout:
            raise TableError(f"the walker gave {row!r} at position {position!r}, not a row of this table's layout")
        table = self._table()
        if table is not None and row is table._footer:
            raise TableError(f"the walker gave the footer of the table at position {position!r}")
        if row._rows is not self._ref:
            row._rows = self._ref
            row._w.select_navigation = self._select_navigation
            if row not in self._layout._free_rows:
                # a row a table released, or one a collected table owned, counts in the widths only once registered
                self._layout._register(row)
            self._shown.add(row)
        if row._index != position:
            row._index = position
            if table is not None and table._row_attr is not None:
                # the row_attr result can depend on the position
                row._invalidate()
        return row, position

    def get_focus(self) -> tuple[TableRow, int] | tuple[None, None]:
        """Return the walker's row in focus and its position.

        :raises TableError: the row is not a row of the table's layout, or is the footer of the table.
        """
        return self._checked(*self._walker.get_focus())

    def set_focus(self, position: int) -> None:
        """Move the walker's focus to *position*."""
        typing.cast("ScrollSupportingBody[int]", self._walker).set_focus(position)

    def get_next(self, position: int) -> tuple[TableRow, int] | tuple[None, None]:
        """Return the walker's row after *position* and its position.

        :raises TableError: as :meth:`get_focus` does.
        """
        return self._checked(*self._walker.get_next(position))

    def get_prev(self, position: int) -> tuple[TableRow, int] | tuple[None, None]:
        """Return the walker's row before *position* and its position.

        :raises TableError: as :meth:`get_focus` does.
        """
        return self._checked(*self._walker.get_prev(position))

    def __getitem__(self, position: int) -> TableRow:
        """Return the walker's row at *position*, checked as :meth:`get_focus` checks it.

        A walker that cannot be indexed is stepped to *position* from a neighbour, with its focus left as it is.

        :raises IndexError: no row has *position*.
        :raises TableError: as :meth:`get_focus` does.
        """
        getitem = getattr(self._walker, "__getitem__", None)
        found = getitem(position) if getitem is not None else _body_widget_at(self, position)
        row, _position = self._checked(found, position)
        if row is None:
            raise IndexError(f"No Table row at position {position!r}")
        return row

    def __bool__(self) -> bool:
        """Return whether the walker has a row, by its own truth value when its class gives one."""
        if hasattr(type(self._walker), "__bool__") or hasattr(type(self._walker), "__len__"):
            return bool(self._walker)
        return self._walker.get_focus()[0] is not None

    @property
    def positions(self) -> Callable[..., Iterable[int]]:
        """The walker's ``positions()``.

        :raises AttributeError: the walker has none, so that a list box falls back as for such a walker.
        """
        # an AttributeError tells a list box that the walker has none
        return typing.cast("Callable[..., Iterable[int]]", typing.cast("typing.Any", self._walker).positions)

    @property
    def position_index(self) -> Callable[[int], int]:
        """The walker's ``position_index()``.

        :raises AttributeError: the walker has none.
        """
        # an AttributeError tells a list box that the walker has none
        return typing.cast("Callable[[int], int]", typing.cast("typing.Any", self._walker).position_index)

    @property
    def position_at_index(self) -> Callable[[int], int | None]:
        """The walker's ``position_at_index()``.

        :raises AttributeError: the walker has none.
        """
        # an AttributeError tells a list box that the walker has none
        return typing.cast("Callable[[int], int | None]", typing.cast("typing.Any", self._walker).position_at_index)

    @property
    def wrap_around(self) -> bool:
        """The walker's ``wrap_around``, false when it has none."""
        return bool(getattr(self._walker, "wrap_around", False))

    def _walk(self) -> Iterator[tuple[TableRow, int, bool]]:
        """Yield every row with its position and whether it has the focus.

        The focused row comes first, then the rows after it, then those before it.
        A walker that wraps around gives every row once.
        """
        focus_row, focus = self.get_focus()
        if focus_row is None or focus is None:
            return
        yield focus_row, focus, True
        for step, after in ((self.get_next, True), (self.get_prev, False)):
            position = focus
            while True:
                row, found = step(position)
                if row is None or found is None:
                    break
                if after and found == focus:
                    # the walker wrapped around to the focus, so it gave every row
                    return
                position = found
                yield row, found, False

    def _focus_row(self) -> tuple[TableRow, int] | tuple[None, None]:
        """Return the row in focus and its position, or ``(None, None)`` without rows."""
        return self.get_focus()

    def _rows_for_height(self) -> Iterator[tuple[TableRow, bool]]:
        """Yield every row from the focus outwards, each with whether it has the focus."""
        return ((row, focus) for row, _position, focus in self._walk())

    def _row_position(self, index: int) -> int:
        """Return *index*: a row stores the position the walker last gave it at."""
        return index

    def _known_rows(self) -> Iterable[TableRow]:
        """Return the rows given so far that are still alive."""
        return list(self._shown)


class _SizedWalkerRows(_WalkerRows):
    """The rows of a walker with ``__len__``."""

    def __len__(self) -> int:
        """Return the walker's length."""
        return len(typing.cast("typing.Sized", self._walker))


class _EstimatedWalkerRows(_WalkerRows):
    """The rows of a walker with ``__length_hint__`` and no ``__len__``."""

    def __length_hint__(self) -> int:
        """Return the walker's estimated length."""
        return operator.length_hint(self._walker)
