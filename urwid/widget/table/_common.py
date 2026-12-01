"""The error of the table widgets, and the arrangement a :class:`Table` lays its rows out by."""

from __future__ import annotations

import typing

from ..widget import WidgetError


class TableError(WidgetError):
    """Table related errors."""


class _Arrangement(typing.NamedTuple):
    """How a table divides one size between its header, its rows, its footer and its scrollbar."""

    maxcol: int
    #: the width of the header, the footer and the rows: *maxcol* less the scrollbar while it is drawn
    content: int
    #: the rows of the header shown, 0 when it is dropped
    header_rows: int
    #: the rows of the footer shown, 0 when it is dropped
    footer_rows: int
    #: the rows of the body, or ``None`` for a flow size that shows every row
    body_rows: int | None
    bar: bool
    #: the width on screen; *maxcol* is wider by as much as the columns scroll past it
    screen: int
    #: the width of the header, the footer and the rows on screen: *content* unless the columns scroll
    visible: int
    #: the columns at the left of *content* kept in place while the others scroll, 0 when none are
    frozen: int
