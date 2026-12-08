# Urwid listbox class
#    Copyright (C) 2004-2012  Ian Ward
#
#    This library is free software; you can redistribute it and/or
#    modify it under the terms of the GNU Lesser General Public
#    License as published by the Free Software Foundation; either
#    version 2.1 of the License, or (at your option) any later version.
#
#    This library is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
#    Lesser General Public License for more details.
#
#    You should have received a copy of the GNU Lesser General Public
#    License along with this library; if not, write to the Free Software
#    Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
#
# Urwid web site: https://urwid.org/


"""Scroll position, sizing and rendering of :class:`ListBox`."""

from __future__ import annotations

import itertools
import operator
import typing
from collections.abc import Sized

from urwid.canvas import CanvasCombine, SolidCanvas

from ..list_walker import (
    EstimatedSized,
)
from ._common import ListBoxError
from ._focus import _ListBoxFocus

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable

    from urwid.canvas import Canvas, CompositeCanvas

    from ..widget import AbstractFlowWidget
    from ._common import VisibleInfo, VisibleInfoTopBottom

    _K = typing.TypeVar("_K")
else:
    _K = typing.TypeVar("_K")


# the selection hooks of SelectNavigationMixin are implemented by _ListBoxKeys
class _ListBoxScroll(_ListBoxFocus[_K]):  # pylint: disable=abstract-method
    """The scroll position, the sizing and the rendering of :class:`ListBox`."""

    _rendered_size: tuple[int, int]

    @property
    def __len__(self) -> Callable[[], int]:
        """
        Return the length of the body, when the body reports one.

        :raises AttributeError: the body is not :class:`Sized`.
        """
        if isinstance(self._body, Sized):
            return self._body.__len__
        raise AttributeError(f"{self._body.__class__.__name__} is not Sized")

    @property
    def __length_hint__(self) -> Callable[[], int]:  # pylint: disable=invalid-length-hint-returned
        """
        Return an estimated length of the body, when the body can provide one.

        :raises AttributeError: the body is neither :class:`Sized` nor implements ``__length_hint__``.
        """
        if isinstance(self._body, (Sized, EstimatedSized)):
            return lambda: operator.length_hint(self._body)
        raise AttributeError(f'{self._body.__class__.__name__} is not Sized and do not implement "__length_hint__"')

    def _selectable_in_view(
        self,
        size: tuple[int, int],
        widget: AbstractFlowWidget,
        position: _K,
        offset: int,
        *,
        forward: bool,
    ) -> tuple[AbstractFlowWidget, _K, int]:
        """Return the selectable widget in the view nearest to the edge *widget*.

        The first row of the edge widget is at *offset* in the view.
        The search walks down the view from it when *forward* is true, and up the view otherwise.

        :returns: the widget found, its position and the offset of its first row,
            or *widget*, *position* and *offset* when the view holds no selectable widget.
        """
        maxcol, maxrow = size
        # the row the next candidate starts at when walking down, or ends before when walking up
        edge = offset if forward else offset + widget.rows((maxcol,))
        for candidate, candidate_pos in itertools.chain(((widget, position),), self._walk_body(position, forward)):
            rows = candidate.rows((maxcol,))
            start = edge if forward else edge - rows
            if start >= maxrow or start + rows <= 0:
                break
            if rows and candidate.selectable():
                return candidate, candidate_pos, start
            edge = start + rows if forward else start
        return widget, position, offset

    def get_scrollpos(self, size: tuple[int, int] | None = None, focus: bool = False) -> int:
        """Return the current scrolling position."""
        self._check_support_scrolling()

        if not self._body:
            return 0

        if size is not None:
            self._rendered_size = size

        visible = typing.cast("VisibleInfo", self.calculate_visible(self._rendered_size, focus))

        start_row = visible.top.trim
        maxcol = self._rendered_size[0]

        if visible.top.fill:
            pos = visible.top.fill[-1].position
        else:
            pos = visible.middle.focus_pos

        for prev, _pos in self._walk_body(pos, forward=False):
            start_row += prev.rows((maxcol,))

        return start_row

    def set_scrollpos(self, position: typing.SupportsInt) -> None:
        """Scroll the view so that row *position* of the body is its first row.

        The view keeps the size of the last render, and *position* is limited to the rows that keep it filled.
        The focus stays where it is while at least one of its rows is in the new view.
        Otherwise it moves to the selectable widget in the view nearest to the edge the old focus left by:

        - the top edge, when the view moved down past the old focus;
        - the bottom edge, when the view moved up past it.

        When the view holds no selectable widget, the widget at that edge takes the focus, as with the cursor keys.

        When the focus widget shows a cursor, a render in focus still moves the view to keep the cursor visible.

        >>> from urwid import ListBox
        >>> from urwid import Text
        >>> listbox = ListBox([Text(str(number)) for number in range(10)])
        >>> canvas = listbox.render((5, 3))
        >>> listbox.set_scrollpos(4)
        >>> listbox.get_scrollpos(), listbox.focus_position
        (4, 4)
        >>> listbox.set_scrollpos(3)
        >>> listbox.get_scrollpos(), listbox.focus_position
        (3, 4)

        :raises ListBoxError: the body does not support the scrolling protocol, or it wraps around.
        """
        self._check_support_scrolling()
        maxcol, maxrow = self._rendered_size
        if maxrow <= 0:
            return  # no render yet
        # A pending focus placement would otherwise replace this one at the next render.
        if self.set_focus_pending or self.set_focus_valign_pending:
            self._set_focus_complete((maxcol, maxrow), focus=True)
        focus_widget, focus_pos = self._body.get_focus()
        if focus_widget is None:
            return  # an empty body

        top = max(0, min(int(position), self._body_rows(maxcol) - maxrow))
        bottom = top + maxrow  # the first row below the view
        focus_start = sum(widget.rows((maxcol,)) for widget, _pos in self._walk_body(focus_pos, forward=False))
        focus_end = focus_start + focus_widget.rows((maxcol,), focus=True)

        # a focus widget was returned, so its position is a body position
        target, start = typing.cast("_K", focus_pos), focus_start
        if focus_end <= top:
            start = focus_end
            for widget, walk_pos in self._walk_body(focus_pos, forward=True):
                rows = widget.rows((maxcol,))
                if start + rows > top:
                    _widget, target, start = self._selectable_in_view(
                        (maxcol, maxrow), widget, walk_pos, start - top, forward=True
                    )
                    start += top
                    break
                start += rows
        elif focus_start >= bottom:
            for widget, walk_pos in self._walk_body(focus_pos, forward=False):
                start -= widget.rows((maxcol,))
                if start < bottom:
                    _widget, target, start = self._selectable_in_view(
                        (maxcol, maxrow), widget, walk_pos, start - top, forward=False
                    )
                    start += top
                    break

        self.change_focus((maxcol, maxrow), target, start - top)

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the rows of all widgets in the body at the width in *size*.

        The focus widget is measured in focus and the others out of focus, as a render measures them,
        whatever *focus* is.
        A child whose row count depends on its focus breaks the box layout as well,
        which a render reports as a :exc:`ListBoxError`.

        >>> from urwid import ListBox
        >>> from urwid import Text
        >>> ListBox([Text("one two"), Text("three")]).rows((5,))
        3

        :raises ListBoxError: the body does not support the scrolling protocol, or it wraps around.
        """
        self._check_support_scrolling()
        return self._body_rows(size[0])

    def _body_rows(self, maxcol: int) -> int:
        """Return the rows of all widgets in the body at width *maxcol*, the focus widget measured in focus."""
        focus_widget, focus_pos = self._body.get_focus()
        if focus_widget is None:
            return 0

        rows = focus_widget.rows((maxcol,), True)
        for forward in (False, True):
            for widget, _pos in self._walk_body(focus_pos, forward=forward):
                rows += widget.rows((maxcol,))
        return rows

    def rows_max(self, size: tuple[int, int] | None = None, focus: bool = False) -> int:
        """Scrollable protocol for sized iterable and not wrapped around contents."""
        self._check_support_scrolling()

        if size is not None:
            self._rendered_size = size

        if size or not self._rows_max_cached:
            self._rows_max_cached = self._body_rows(self._rendered_size[0])

        return self._rows_max_cached

    def _box_size(self, size: tuple[int] | tuple[int, int], focus: bool) -> tuple[int, int]:
        """Return *size* as a box size, measuring the body for a flow size."""
        if len(size) == 1:
            return (size[0], self.rows((size[0],), focus))
        return size

    def require_relative_scroll(self, size: tuple[int, int], focus: bool = False) -> bool:
        """Widget require relative scroll due to performance limitations of real lines count calculation."""
        return isinstance(self._body, (Sized, EstimatedSized)) and (size[1] * 3 < operator.length_hint(self.body))

    def get_first_visible_pos(self, size: tuple[int, int], focus: bool = False) -> int:
        """Return the index of the first visible item.

        A body with a ``position_index(position)`` method gives it, see :ref:`list-walker-interface`.
        For any other body the positions above the view are walked, one call per position.

        :raises TypeError: the body's ``position_index`` returns no integer.
        """
        self._check_support_scrolling()

        if not self._body:
            return 0

        visible = typing.cast("VisibleInfo", self.calculate_visible(size, focus))
        if visible.top.fill:
            first_pos = visible.top.fill[-1].position
        else:
            first_pos = self.focus_position

        if position_index := getattr(self._body, "position_index", None):
            return operator.index(position_index(first_pos))
        return sum(1 for _ in self._walk_body(first_pos, forward=False))

    def get_visible_amount(self, size: tuple[int, int], focus: bool = False) -> int:
        """Return the number of items currently visible."""
        self._check_support_scrolling()

        if not self._body:
            return 1

        visible = typing.cast("VisibleInfo", self.calculate_visible(size, focus))
        return 1 + len(visible.top.fill) + len(visible.bottom.fill)

    def render(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        focus: bool = False,
    ) -> CompositeCanvas | SolidCanvas:
        """
        Render ListBox and return canvas.

        see :meth:`Widget.render` for details

        A flow *size* renders every widget of the body, with the rows :meth:`rows` reports.

        :raises ListBoxError: the rendered contents do not fit the reported rows, a child widget renders a different
            number of rows or cursor coordinates than it calculated, or the list walker returns a next position pointing
            at itself.
        """
        (maxcol, maxrow) = self._rendered_size = self._box_size(size, focus)

        middle, top, bottom = self.calculate_visible((maxcol, maxrow), focus=focus)
        if middle is None:
            return SolidCanvas(" ", maxcol, maxrow)

        _ignore, focus_widget, focus_pos, focus_rows, cursor = middle
        trim_top, fill_above = typing.cast("VisibleInfoTopBottom", top)
        trim_bottom, fill_below = typing.cast("VisibleInfoTopBottom", bottom)

        combinelist: list[tuple[Canvas, Hashable, bool]] = []
        rows = 0
        fill_above.reverse()  # fill_above is in bottom-up order
        for widget, w_pos, w_rows in fill_above:
            canvas = widget.render((maxcol,))
            if w_rows != canvas.rows():
                raise ListBoxError(
                    f"Widget {widget!r} at position {w_pos!r} "
                    f"within listbox calculated {w_rows:d} rows "
                    f"but rendered {canvas.rows():d}!"
                )
            rows += w_rows
            combinelist.append((canvas, w_pos, False))

        focus_canvas = focus_widget.render((maxcol,), focus=focus)
        if not focus:
            focus_canvas = self._mark_unfocused_focus(focus_canvas, self._unfocused_focus_map_for(focus_widget))

        if focus_canvas.rows() != focus_rows:
            raise ListBoxError(
                f"Focus Widget {focus_widget!r} at position {focus_pos!r} "
                f"within listbox calculated {focus_rows:d} rows "
                f"but rendered {focus_canvas.rows():d}!"
            )
        c_cursor = focus_canvas.cursor
        if cursor is not None and cursor != c_cursor:
            raise ListBoxError(
                f"Focus Widget {focus_widget!r} at position {focus_pos!r} "
                f"within listbox calculated cursor coords {cursor!r} "
                f"but rendered cursor coords {c_cursor!r}!"
            )

        rows += focus_rows
        combinelist.append((focus_canvas, focus_pos, True))

        for widget, w_pos, w_rows in fill_below:
            canvas = widget.render((maxcol,))
            if w_rows != canvas.rows():
                raise ListBoxError(
                    f"Widget {widget!r} at position {w_pos!r} "
                    f"within listbox calculated {w_rows:d} "
                    f"rows but rendered {canvas.rows():d}!"
                )
            rows += w_rows
            combinelist.append((canvas, w_pos, False))

        final_canvas = CanvasCombine(combinelist)

        if trim_top:
            final_canvas.trim(trim_top)
            rows -= trim_top
        if trim_bottom:
            final_canvas.trim_end(trim_bottom)
            rows -= trim_bottom

        if rows > maxrow:
            raise ListBoxError(
                f"Listbox contents too long!\nRender top={top!r}, middle={middle!r}, bottom={bottom!r}\n"
            )

        if rows < maxrow:
            if trim_bottom != 0:
                raise ListBoxError(
                    f"Listbox contents too short!\n"
                    f"Render top={top!r}, middle={middle!r}, bottom={bottom!r}\n"
                    f"Trim bottom={trim_bottom!r}"
                )

            bottom_pos = focus_pos
            if fill_below:
                bottom_pos = fill_below[-1][1]

            rendered_positions = [idx for _, idx, _ in combinelist]
            next_widget, next_pos = self._body.get_next(bottom_pos)
            while next_widget is not None and next_pos is not None and next_pos not in rendered_positions:
                if next_widget.rows((maxcol,), False):
                    raise ListBoxError(
                        f"Listbox contents too short!\n"
                        f"Render top={top!r}, middle={middle!r}, bottom={bottom!r}\n"
                        f"Not rendered not empty widgets available "
                        f"(first is {next_widget!r} with position {next_pos!r})"
                    )

                next_widget, next_next_pos = self._body.get_next(next_pos)
                if next_pos == next_next_pos:
                    raise ListBoxError(
                        f"Next position after {next_pos!r} is invalid (points to itself)\n"
                        f"Looks like bug with {self._body!r}"
                    )
                next_pos = next_next_pos

            final_canvas.pad_trim_top_bottom(0, maxrow - rows)

        return final_canvas

    def get_cursor_coords(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        """See :meth:`Widget.get_cursor_coords` for details."""
        (maxcol, maxrow) = self._box_size(size, True)

        middle, _top, _bottom = self.calculate_visible((maxcol, maxrow), True)
        if middle is None:
            return None

        offset_inset, _ignore1, _ignore2, _ignore3, cursor = middle
        if not cursor:
            return None

        x, y = cursor
        y += offset_inset
        if y < 0 or y >= maxrow:
            return None
        return (x, y)
