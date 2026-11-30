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


"""Line and page moves of :class:`ListBox`: what up, down, page up and page down do."""

from __future__ import annotations

import typing

from ._common import _SeenPositions
from ._scroll import _ListBoxScroll

if typing.TYPE_CHECKING:
    from typing import Literal

    from ._common import VisibleInfoMiddle

    _K = typing.TypeVar("_K")
else:
    _K = typing.TypeVar("_K")


# the selection hooks of SelectNavigationMixin are implemented by _ListBoxKeys
class _ListBoxMoves(_ListBoxScroll[_K]):  # pylint: disable=abstract-method
    """The line and page moves of :class:`ListBox`."""

    def _keypress_up(self, size: tuple[int, int]) -> bool | None:
        """Move the focus to the selectable widget above, or scroll the view up one row.

        :returns: true when the list box shows nothing or no more widgets can be scrolled into view.
        """
        return self._move_line(size, down=False)

    def _keypress_down(self, size: tuple[int, int]) -> bool | None:
        """Move the focus to the selectable widget below, or scroll the view down one row.

        :returns: true when the list box shows nothing or no more widgets can be scrolled into view.
        """
        return self._move_line(size, down=True)

    def _keypress_page_up(self, size: tuple[int, int]) -> bool | None:
        """Scroll the view up one page and move the focus into it.

        :returns: true when the list box shows nothing.
        """
        return self._move_page(size, down=False)

    def _keypress_page_down(self, size: tuple[int, int]) -> bool | None:
        """Scroll the view down one page and move the focus into it.

        :returns: true when the list box shows nothing.
        """
        return self._move_page(size, down=True)

    def _move_line(self, size: tuple[int, int], *, down: bool) -> bool | None:
        """Move the focus to the next selectable widget, or scroll the view one row.

        The move goes down when *down* is true, and up otherwise.
        A candidate for the focus is judged by its focused height, and the widgets passed over by their unfocused one.

        :returns: true when the list box shows nothing or no more widgets can be scrolled into view.
        """
        (maxcol, maxrow) = size
        coming_from: Literal["above", "below"] = "above" if down else "below"
        adjacent = self._body.get_next if down else self._body.get_prev

        middle, top, bottom = self.calculate_visible((maxcol, maxrow), True)
        ahead = bottom if down else top
        if middle is None or ahead is None:
            return True

        focus_row_offset, focus_widget, focus_pos, focus_rows, cursor = middle  # pylint: disable=unpacking-non-sequence
        _trim, fill = ahead

        # edge: the row the next widget in the direction of travel starts at (down) or ends before (up)
        edge = focus_row_offset + focus_rows if down else focus_row_offset
        rows = focus_rows

        # look for a selectable widget in view
        pos = focus_pos
        widget = None
        for widget, pos, rows in fill:
            # moving up, a candidate keeps its bottom row when its focused height differs
            if widget.selectable() and (focused_rows := widget.rows((maxcol,), True)):
                # this one will do
                self.change_focus((maxcol, maxrow), pos, edge if down else edge - focused_rows, coming_from)
                return None
            edge += rows if down else -rows

        # at this point we must scroll
        edge += -1 if down else 1
        self._invalidate()

        # A wrapping body of 0-height widgets returns to a position without moving edge: stop there.
        scrolled = _SeenPositions()
        while (edge < maxrow) if down else (edge > 0):
            # need to scroll in another candidate widget
            widget, pos = adjacent(pos)
            if widget is None or (pos, edge) in scrolled:
                # cannot scroll any further
                return True  # keypress not handled
            scrolled.add((pos, edge))
            rows = widget.rows((maxcol,))
            if widget.selectable() and (focused_rows := widget.rows((maxcol,), True)):
                # this one will do
                self.change_focus(
                    (maxcol, maxrow),
                    typing.cast("_K", pos),
                    edge if down else edge - focused_rows,
                    coming_from,
                )
                return None
            edge += rows if down else -rows

        # the first row of the last widget scrolled in, or of the focus when none was
        last_top = edge - rows if down else edge
        if not focus_widget.selectable() or (
            (focus_row_offset + focus_rows - 1 <= 0) if down else (focus_row_offset + 1 >= maxrow)
        ):
            # just take the last one if the focus is not selectable
            # or if the focus has moved out of view
            if widget is None:
                self.shift_focus((maxcol, maxrow), last_top)
                return None
            # pyrefly: ignore[bad-argument-type]  # pos is not None when widget is not None
            self.change_focus((maxcol, maxrow), pos, last_top, coming_from)
            return None

        # check if cursor will stop scroll from taking effect
        if cursor is not None:
            _x, y = cursor
            if (y + focus_row_offset - 1 < 0) if down else (y + focus_row_offset + 1 >= maxrow):
                # cursor position is a problem,
                # choose another focus
                if widget is None:
                    # try harder to get the adjacent widget, passing over the ones that are 0 rows high in focus
                    # A wrapping body leads back to the focus: stop there.
                    seen = _SeenPositions()
                    seen.add(pos)
                    rows = 0
                    while not rows:
                        widget, pos = adjacent(pos)
                        if widget is None or pos in seen:
                            return None  # can't do anything
                        seen.add(pos)
                        rows = widget.rows((maxcol,), True)
                    row_offset = edge if down else edge - rows
                else:
                    row_offset = last_top

                if down and row_offset >= maxrow:
                    # must scroll further than 1 line
                    row_offset = maxrow - 1
                elif not down and -row_offset >= rows:
                    # must scroll further than 1 line
                    row_offset = -(rows - 1)

                self.change_focus(
                    (maxcol, maxrow),
                    # pyrefly: ignore[bad-argument-type]  # pos is not None when widget is not None
                    pos,
                    row_offset,
                    coming_from,
                )
                return None

        # if all else fails, just shift the current focus.
        self.shift_focus((maxcol, maxrow), focus_row_offset + (-1 if down else 1))
        return None

    def _move_page(self, size: tuple[int, int], *, down: bool) -> bool | None:
        """Scroll the view one page and move the focus to a selectable widget in it.

        The view scrolls down when *down* is true, and up otherwise.

        :returns: true when the list box shows nothing.
        """
        (maxcol, maxrow) = size
        coming_from: Literal["above", "below"] = "above" if down else "below"
        adjacent = self._body.get_next if down else self._body.get_prev
        # the sign of the direction of travel along the rows
        step = 1 if down else -1

        middle, top, bottom = self.calculate_visible((maxcol, maxrow), True)
        ahead = bottom if down else top
        if middle is None or ahead is None:
            return True

        row_offset, focus_widget, focus_pos, focus_rows, cursor = middle  # pylint: disable=unpacking-non-sequence
        _trim, fill = ahead

        # edge is the number of rows from the top row of the focus to the bottom of the view (down),
        # or from the top of the view to the top row of the focus, negative when it is above the view (up)
        edge = maxrow - row_offset if down else row_offset

        # scroll_from_row is (first match)
        # 1. the edge if focus is not selectable
        # 2. row containing cursor (+ 1 down) if focus has a cursor
        # 3. the far side of the focus widget (its bottom down, its top up) if it is visible
        # 4. the edge otherwise
        if not focus_widget.selectable():
            scroll_from_row = edge
        elif cursor is not None:
            _x, y = cursor
            scroll_from_row = y + 1 if down else -y
        elif edge >= (focus_rows if down else 0):
            scroll_from_row = focus_rows if down else 0
        else:
            scroll_from_row = edge

        # snap_rows is maximum extra rows to scroll when
        # snapping to new a focus
        snap_rows = edge - scroll_from_row

        # move row_offset to the new desired value (1 "page" down or up)
        row_offset = -scroll_from_row if down else scroll_from_row + maxrow

        # not used below:
        del scroll_from_row, edge

        # gather potential target widgets and add current focus
        t = [(row_offset, focus_widget, focus_pos, focus_rows)]
        pos = focus_pos
        # row_offset now follows the side of the gathered widgets in the direction of travel
        if down:
            row_offset += focus_rows
        # include widgets from calculate_visible(..)
        for widget, pos, rows in fill:
            start = row_offset if down else row_offset - rows
            t.append((start, widget, pos, rows))
            row_offset = start + rows if down else start
        # add newly visible ones, including within snap_rows
        snap_region_start = len(t)
        # A wrapping body of 0-height widgets returns to a position without moving row_offset: stop there.
        scrolled = _SeenPositions()
        while (row_offset < maxrow + snap_rows) if down else (row_offset > -snap_rows):
            new_widget, pos = adjacent(pos)
            if new_widget is None or (pos, row_offset) in scrolled:
                break
            scrolled.add((pos, row_offset))
            rows = new_widget.rows((maxcol,))
            start = row_offset if down else row_offset - rows
            t.append((start, new_widget, pos, rows))
            row_offset = start + rows if down else start
            # determine if the next one puts this one into the snap region
            if (row_offset < maxrow) if down else (row_offset > 0):
                snap_region_start += 1

        # if we can't fill the view we need to adjust the row offsets
        row_offset, _w, _p, rows = t[-1]
        adjust = max(0, maxrow - (row_offset + rows)) if down else min(0, -row_offset)
        if adjust:
            t = [(ro + adjust, w, p, r) for (ro, w, p, r) in t]

        # if focus_widget (first in t) is off edge, remove it
        row_offset, _w, _p, rows = t[0]
        if (row_offset + rows <= 0) if down else (row_offset >= maxrow):
            del t[0]
            snap_region_start -= 1

        # we'll need this soon
        self.update_pref_col_from_focus((maxcol, maxrow))

        # choose the farthest selectable and (newly) visible widget
        # search within snap_rows then visible region
        search_order = list(range(snap_region_start, len(t))) + list(range(snap_region_start - 1, -1, -1))
        bad_choices = []
        cut_off_selectable_chosen = 0
        for i in search_order:
            row_offset, widget, pos, rows = t[i]
            if not widget.selectable():
                continue

            focused_rows = widget.rows((maxcol,), True)
            if not focused_rows:  # never focus a widget that is 0 rows high in focus
                continue
            if not down:
                # moving up, a candidate keeps its bottom row when its focused height differs
                row_offset += rows - focused_rows
            rows = focused_rows

            # try selecting this widget
            pref_row = min(maxrow - row_offset - 1, rows - 1) if down else max(0, -row_offset)

            # if completely within snap region, adjust row_offset
            if row_offset >= maxrow:
                self.change_focus(
                    (maxcol, maxrow),
                    pos,
                    maxrow - 1,
                    coming_from,
                    (self.pref_col, 0),
                    snap_rows + maxrow - row_offset - 1,
                )
            elif row_offset + rows <= 0:
                self.change_focus(
                    (maxcol, maxrow),
                    pos,
                    -(rows - 1),
                    coming_from,
                    (self.pref_col, rows - 1),
                    snap_rows - ((-row_offset) - (rows - 1)),
                )
            else:
                self.change_focus(
                    (maxcol, maxrow),
                    pos,
                    row_offset,
                    coming_from,
                    (self.pref_col, pref_row),
                    snap_rows,
                )

            # find out where that actually puts us
            middle, _top, _bottom = self.calculate_visible((maxcol, maxrow), True)
            act_middle = typing.cast("VisibleInfoMiddle", middle)
            act_row_offset, _ign1, _ign2, _ign3, _ign4 = act_middle  # pylint: disable=unpacking-non-sequence

            # discard chosen widget if it will reduce scroll amount
            # because of a fixed cursor (absolute last resort)
            if step * (row_offset - act_row_offset) > snap_rows:
                bad_choices.append(i)
                continue
            if step * (act_row_offset - row_offset) > 0:
                bad_choices.append(i)
                continue

            # also discard if cut off by the edge of the view (second last resort)
            if (act_row_offset + rows > maxrow) if down else (act_row_offset < 0):
                bad_choices.append(i)
                cut_off_selectable_chosen = 1
                continue

            return None

        # anything selectable is better than what follows:
        if cut_off_selectable_chosen:
            return None

        # if still none found choose the farthest widget
        good_choices = [j for j in search_order if j not in bad_choices]
        for i in good_choices + search_order:
            row_offset, widget, pos, rows = t[i]
            if pos == focus_pos:
                continue

            focused_rows = widget.rows((maxcol,), True)
            if not focused_rows:  # never focus a widget that is 0 rows high in focus
                continue
            if not down:
                # moving up, a candidate keeps its bottom row when its focused height differs
                row_offset += rows - focused_rows
            rows = focused_rows

            # if completely within snap region, adjust row_offset
            if row_offset >= maxrow:
                snap_rows -= snap_rows + maxrow - row_offset - 1 if down else row_offset - (maxrow - 1)
                row_offset = maxrow - 1
            elif row_offset + rows <= 0:
                snap_rows -= (-row_offset) - (rows - 1)
                row_offset = -(rows - 1)

            self.change_focus((maxcol, maxrow), pos, row_offset, coming_from, None, snap_rows)
            return None

        # no choices available, just shift current one
        # Moving down, the bottom fill puts a trailing 0-height widget at row maxrow, below the last row:
        # use the last row.
        self.shift_focus((maxcol, maxrow), min(maxrow - 1, max(1 - focus_rows, row_offset) if down else row_offset))

        # final check for pathological case where we may fall short
        middle, _top, _bottom = self.calculate_visible((maxcol, maxrow), True)
        act_middle = typing.cast("VisibleInfoMiddle", middle)
        act_row_offset, _act_w, pos, _act_rows, _act_cursor = act_middle  # pylint: disable=unpacking-non-sequence
        if step * (act_row_offset - row_offset) <= 0:
            # no problem
            return None

        # fell short, try to select anything else in the direction of travel
        if not t:
            return None
        _last_offset, _last_w, pos, _last_rows = t[-1]
        # the body is read again: the focus changes above may have run code that replaced it
        new_widget, pos = self._body.get_next(pos) if down else self._body.get_prev(pos)
        if new_widget is None:
            # no dice, we're stuck here
            return None
        # bring in only one row if possible
        rows = new_widget.rows((maxcol,), True)
        if not rows:  # never focus a 0-height widget
            return None
        self.change_focus(
            (maxcol, maxrow),
            typing.cast("_K", pos),
            maxrow - 1 if down else -(rows - 1),
            coming_from,
            (self.pref_col, 0 if down else rows - 1),
            0,
        )
        return None
