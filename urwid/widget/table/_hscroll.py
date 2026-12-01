"""Overflow options and the horizontal scrolling protocol of :class:`Table`."""

# The layout, its rows and their table keep one set of bookkeeping between them through their protected members.
# pylint: disable=protected-access

from __future__ import annotations

from .. import _overflow
from ._arrange import _TableArrange
from ._common import TableError


# render is implemented by _TableInput
class _TableHorizontalScroll(_TableArrange):  # pylint: disable=abstract-method
    """The overflow options and the horizontal scrolling protocol of :class:`Table`."""

    _overflow_markers: tuple[str, str] | None

    @staticmethod
    def _valid_frozen_columns(frozen_columns: int) -> int:
        """Return *frozen_columns* unchanged.

        :raises TableError: it is not an int >= 0.
        """
        if not isinstance(frozen_columns, int) or isinstance(frozen_columns, bool) or frozen_columns < 0:
            raise TableError(f"frozen_columns must be an int >= 0, not {frozen_columns!r}")
        return frozen_columns

    @property
    def frozen_columns(self) -> int:
        """How many columns at the left stay in place while the others scroll.

        They are the first shown columns in :attr:`TableLayout.column_order`, with the divider after them.
        It has no effect while :attr:`overflow` is ``"hide"``, and none while the frozen columns are every shown
        column or leave no screen column to the others: then every column scrolls.
        A cell that spans columns is cut at the edge of the frozen columns: its part over them stays in place.

        :raises TableError: the value set is not an int >= 0.
        """
        return self._frozen_columns

    @frozen_columns.setter
    def frozen_columns(self, frozen_columns: int) -> None:
        self._frozen_columns = self._valid_frozen_columns(frozen_columns)
        self._invalidate()

    @property
    def overflow_markers(self) -> tuple[str, str] | None:
        """The text drawn on every row at the left and the right edge past which scrolled columns are hidden.

        ``None`` draws none, and an empty string draws none on that side.

        :raises ValueError: the value set is not ``None`` or a pair of one-line strings.
        """
        return self._overflow_markers

    @overflow_markers.setter
    def overflow_markers(self, overflow_markers: tuple[str, str] | None) -> None:
        self._overflow_markers = _overflow.valid_markers(overflow_markers)
        self._invalidate()

    def _protocol_size(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool,
    ) -> tuple[int] | tuple[int, int]:
        """Return the size the columns get within *size*: less the horizontal bar row while that is drawn.

        :raises TableError: the columns scroll with overflow markers configured.
        """
        if self._overflow == "scroll" and self._overflow_markers is not None:
            raise TableError(
                "the horizontal scroll protocol of a table needs overflow_markers=None while the columns scroll"
            )
        if (drawn := self._drawn_hbar(size, focus)) is not None:
            return drawn[2].ow_size
        return size or (self._natural_width(),)

    def cols_max(self, size: tuple[()] | tuple[int] | tuple[int, int], focus: bool = False) -> int:
        """Return the columns of the table content at *size*, as :class:`SupportsHorizontalScroll` describes.

        It equals the width on screen while the columns fit, and always with ``overflow="hide"``.
        With ``overflow="scroll"`` the table needs ``overflow_markers=None`` for this,
        so that what it reports is what it draws.
        A :class:`HorizontalScrollBar` put around the table from outside also needs ``overflow_scrollbar=False``,
        or the table draws a second bar.
        While :attr:`frozen_columns` keeps columns in place, the content, the view and the positions of this
        protocol cover only the columns that scroll.

        :raises TableError: the columns scroll with overflow markers configured.
        """
        return self._cols_max(self._protocol_size(size, focus))

    def hscroll_viewport(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool = False,
    ) -> tuple[int, int]:
        """Return the screen column at which the scrolling columns start, and their width on screen.

        The scrolling columns start after a scrollbar on the left and after the frozen columns.

        :raises TableError: as :meth:`cols_max` does.
        """
        return self._hscroll_viewport(self._protocol_size(size, focus))

    def get_hscrollpos(self, size: tuple[()] | tuple[int] | tuple[int, int], focus: bool = False) -> int:
        """Return the first scrolling column shown at *size*, the focused cell scrolled into view as a render would.

        It counts from the first column that scrolls, after the frozen columns.

        :raises TableError: as :meth:`cols_max` does.
        """
        return self._get_hscrollpos(self._protocol_size(size, focus))

    def set_hscrollpos(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        position: int,
        focus: bool = False,
    ) -> None:
        """Scroll the columns to the stop nearest to *position*, the lower one of two equally near.

        The stops are the column starts, the start of the last view, and inside a column wider than the view,
        each multiple of the view width from its start.
        A focus change before the call is taken as shown, so the next render keeps the position.

        :raises TableError: as :meth:`cols_max` does.
        """
        self._set_hscrollpos(self._protocol_size(size, focus), position)

    def _cols_max(self, size: tuple[int] | tuple[int, int]) -> int:
        """Return the columns of the content at *size* that scroll."""
        arrangement = self._arrange(size)
        return arrangement.content - arrangement.frozen

    def _hscroll_viewport(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int]:
        """Return the screen column the scrolling columns start at in *size*, and their width on screen."""
        arrangement = self._arrange(size)
        frozen = arrangement.frozen
        return self._scrollbar_lead(arrangement) + frozen, arrangement.visible - frozen

    def _get_hscrollpos(self, size: tuple[int] | tuple[int, int]) -> int:
        """Return the first scrolling column shown at *size* without overflow markers."""
        arrangement = self._arrange(size)
        if arrangement.visible < 1 or (view := self._view(arrangement, None)[0]) is None:
            return 0
        return view.offset - arrangement.frozen

    def _set_hscrollpos(self, size: tuple[int] | tuple[int, int], position: int) -> None:
        """Scroll the columns at *size*, without overflow markers, to the stop nearest to *position*.

        An empty view, or columns that fit, keep the stored position.
        """
        arrangement = self._arrange(size)
        frozen = arrangement.frozen
        width = arrangement.visible - frozen
        if width < 1:
            return
        view, target = self._view(arrangement, None)
        if view is None:
            return
        last = arrangement.content - width
        spans = sorted(span for span in self._layout._column_spans(arrangement.content).values() if span[0] >= frozen)
        stops = {last}
        for index, (start, span) in enumerate(spans):
            end = spans[index + 1][0] if index + 1 < len(spans) else arrangement.content
            # a column wider than the view stops each view width, so a drag reaches all of it
            stops.update(stop for stop in range(start, min(end, last + 1), width if span > width else end))
        # the stops count in columns of the content, the position from the first scrolling column
        position = min(max(position + frozen, frozen), last)
        offset = min(stops, key=lambda stop: (abs(stop - position), stop))
        if (offset, target) != (self._scroll_offset, self._scroll_target):
            self._scroll_offset = offset
            self._scroll_target = target
            self._invalidate()
