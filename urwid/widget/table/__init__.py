"""Table: rows of cells whose columns share widths, between a fixed header and footer."""

from __future__ import annotations

# Released versions made _scrollbar_arguments and _ScrollBarOptions importable from here, so those imports work.
from ..scrollable import _scrollbar_arguments as _scrollbar_arguments
from ..scrollable import _ScrollBarOptions as _ScrollBarOptions
from ._common import TableError
from ._common import _Arrangement as _Arrangement
from ._layout import _ALLOCATIONS_KEPT as _ALLOCATIONS_KEPT
from ._layout import _TEXT_ALIGNS as _TEXT_ALIGNS
from ._layout import _TEXT_WRAPS as _TEXT_WRAPS
from ._layout import TableColumn, TableLayout
from ._row import TableRow
from ._row import _TableColumns as _TableColumns
from ._row import _TableEdgeRow as _TableEdgeRow
from ._row import _TableHeaderRow as _TableHeaderRow
from ._row import _TableRows as _TableRows
from ._row import _TableText as _TableText
from ._table import Table

__all__ = ("Table", "TableColumn", "TableError", "TableLayout", "TableRow")
