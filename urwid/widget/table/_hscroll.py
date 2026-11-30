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

        :raises TableError: the columns scroll with overflow markers configured.
        """
        return self._cols_max(self._protocol_size(size, focus))

    def hscroll_viewport(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool = False,
    ) -> tuple[int, int]:
        """Return the screen column at which the columns start, after a scrollbar on the left, and their width.

        :raises TableError: as :meth:`cols_max` does.
        """
        return self._hscroll_viewport(self._protocol_size(size, focus))

    def get_hscrollpos(self, size: tuple[()] | tuple[int] | tuple[int, int], focus: bool = False) -> int:
        """Return the first content column shown at *size*, the focused cell scrolled into view as a render would.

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
        """Return the columns of the content at *size*."""
        return self._arrange(size).content

    def _hscroll_viewport(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int]:
        """Return the screen column the columns start at in *size*, and their width on screen."""
        arrangement = self._arrange(size)
        return self._scrollbar_lead(arrangement), arrangement.visible

    def _get_hscrollpos(self, size: tuple[int] | tuple[int, int]) -> int:
        """Return the first content column shown at *size* without overflow markers."""
        arrangement = self._arrange(size)
        if arrangement.visible < 1 or (view := self._view(arrangement, None)[0]) is None:
            return 0
        return view.offset

    def _set_hscrollpos(self, size: tuple[int] | tuple[int, int], position: int) -> None:
        """Scroll the columns at *size*, without overflow markers, to the stop nearest to *position*.

        An empty view, or columns that fit, keep the stored position.
        """
        arrangement = self._arrange(size)
        width = arrangement.visible
        if width < 1:
            return
        view, target = self._view(arrangement, None)
        if view is None:
            return
        last = arrangement.content - width
        spans = sorted(self._layout._column_spans(arrangement.content).values())
        stops = {last}
        for index, (start, span) in enumerate(spans):
            end = spans[index + 1][0] if index + 1 < len(spans) else arrangement.content
            # a column wider than the view stops each view width, so a drag reaches all of it
            stops.update(stop for stop in range(start, min(end, last + 1), width if span > width else end))
        position = min(max(position, 0), last)
        offset = min(stops, key=lambda stop: (abs(stop - position), stop))
        if (offset, target) != (self._scroll_offset, self._scroll_target):
            self._scroll_offset = offset
            self._scroll_target = target
            self._invalidate()
