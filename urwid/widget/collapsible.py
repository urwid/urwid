# Copyright (C) 2026 Urwid developers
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


"""Collapsible: a title row over a body that the title shows and hides."""

from __future__ import annotations

import types
import typing

from urwid import signals
from urwid.canvas import CanvasCombine, CanvasJoin, CompositeCanvas, SolidCanvas
from urwid.command_map import Command
from urwid.str_util import calc_width
from urwid.util import is_mouse_press

from .attr_map import _attr_map_dict
from .constants import MouseButton, Sizing, WrapMode
from .container import WidgetContainerMixin, _apply_focus_request, _focus_request_scope
from .text import Text
from .treetools import TreeSymbols
from .widget import AbstractWidget, Widget, WidgetError

if typing.TYPE_CHECKING:
    from collections.abc import Hashable, Iterator, Mapping

    from urwid.canvas import Canvas
    from urwid.util import _TagMarkup

    from .attr_map import _AttrMapLike
    from .widget import AbstractFlowWidget

__all__ = ("Collapsible", "CollapsibleError", "CollapsibleTitle")

_Part = typing.Literal["title", "body"]


class CollapsibleError(WidgetError):
    """Collapsible related errors."""


def _check_indicators(indicators: tuple[str, str]) -> tuple[str, str]:
    """Return *indicators* after checking them.

    :raises CollapsibleError: *indicators* is not a pair of strings, or one of them takes no column.
    """
    if (
        not isinstance(indicators, tuple)
        or len(indicators) != 2
        or not all(isinstance(indicator, str) and calc_width(indicator, 0, len(indicator)) for indicator in indicators)
    ):
        raise CollapsibleError(f"indicators must be two strings of at least one column, not {indicators!r}")
    return indicators


def _title_widget(title: _TagMarkup | AbstractWidget) -> AbstractWidget:
    """Return *title* as a flow widget: a :class:`Text` for markup, the widget itself otherwise.

    :raises CollapsibleError: *title* is a widget that does not support flow sizing.
    """
    if isinstance(title, AbstractWidget):
        if Sizing.FLOW not in title.sizing():
            raise CollapsibleError(f"the title must be markup or a flow widget, not {title!r}")
        return title
    return Text(title)


class CollapsibleTitle(Widget):
    """A header row that shows and toggles an expanded state.

    The row draws an indicator of the state, one column of space, and the title.

    It is always selectable, and it toggles :attr:`expanded` on the ``'activate'`` command
    and on a press of mouse button 1 anywhere on its rows.
    It is the title row of :class:`Collapsible`, and it can be used on its own as a group header.

    The title content is rendered with the focus flag of the row, whether or not it is selectable.
    It gets no keys and no mouse events, and its cursor is never shown: the row's cursor is on the indicator.
    Its rows are the rows of the title content at the width left after the indicator and the space.
    When the row is too narrow for any title column, it shows the indicator alone, cut to the width.

    Sends ``"change"`` before :attr:`expanded` changes and ``"postchange"`` after it changed;
    none is sent when the value stays the same.
    Handlers receive this widget and the new value (``"change"``) or the old value (``"postchange"``).

    >>> title = CollapsibleTitle("Details")
    >>> title.render((10,)).text
    [b'+ Details ']
    >>> title.toggle()
    >>> title.render((10,)).text
    [b'- Details ']
    """

    signals: typing.ClassVar[list[str]] = ["change", "postchange"]

    #: The symbol table the default indicators come from; the triangles are its other usual pair.
    Symbols: typing.ClassVar[type[TreeSymbols]] = TreeSymbols

    _selectable = True
    _sizing = frozenset([Sizing.FLOW])

    def __init__(
        self,
        title: _TagMarkup | AbstractWidget,
        *,
        expanded: bool = False,
        indicators: tuple[str, str] = (TreeSymbols.PLUS, TreeSymbols.MINUS),
        attr_map: _AttrMapLike | None = None,
        focus_map: _AttrMapLike | None = None,
    ) -> None:
        """Build the title row.

        :param title: text markup, shown as :class:`Text`, or a flow widget.
        :param expanded: the initial state; set without signals.
        :param indicators: the indicator shown while collapsed and the one shown while expanded.
        :param attr_map: an attribute map over the whole row.
        :param focus_map: an attribute map over the whole row while it is in focus, applied instead of *attr_map*.
        :raises CollapsibleError: *title* is a widget without flow sizing, or *indicators* is not two strings.
        :raises TagMarkupException: *title* is not valid text markup.
        :raises AttrMapError: a key or a value of *attr_map* or *focus_map* is not hashable.
        """
        super().__init__()
        self._title = _title_widget(title)
        self._expanded = expanded
        self._indicators = _check_indicators(indicators)
        self._attr_map = None if attr_map is None else _attr_map_dict(attr_map)
        self._focus_map = None if focus_map is None else _attr_map_dict(focus_map)

    @property
    def title(self) -> AbstractWidget:
        """The title content widget.

        Setting it takes markup or a flow widget.

        :raises CollapsibleError: on set, the value is a widget without flow sizing.
        :raises TagMarkupException: on set, the value is not valid text markup.
        """
        return self._title

    @title.setter
    def title(self, title: _TagMarkup | AbstractWidget) -> None:
        self._title = _title_widget(title)
        self._invalidate()

    @property
    def expanded(self) -> bool:
        """Whether the body this row stands for is shown."""
        return self._expanded

    @expanded.setter
    def expanded(self, expanded: bool) -> None:
        if expanded == self._expanded:
            return
        self._emit("change", expanded)
        self._expanded = expanded
        self._invalidate()
        self._emit("postchange", not expanded)

    def toggle(self) -> None:
        """Invert :attr:`expanded`."""
        self.expanded = not self._expanded

    @property
    def indicators(self) -> tuple[str, str]:
        """The indicator shown while collapsed and the one shown while expanded.

        :raises CollapsibleError: on set, the value is not two strings of at least one column.
        """
        return self._indicators

    @indicators.setter
    def indicators(self, indicators: tuple[str, str]) -> None:
        self._indicators = _check_indicators(indicators)
        self._invalidate()

    @property
    def attr_map(self) -> dict[Hashable, Hashable] | None:
        """The attribute map over the whole row, or ``None``.

        :raises AttrMapError: on set, a key or a value is not hashable.
        """
        return None if self._attr_map is None else dict(self._attr_map)

    @attr_map.setter
    def attr_map(self, attr_map: _AttrMapLike | None) -> None:
        self._attr_map = None if attr_map is None else _attr_map_dict(attr_map)
        self._invalidate()

    @property
    def focus_map(self) -> dict[Hashable, Hashable] | None:
        """The attribute map over the whole row while it is in focus, or ``None``.

        :raises AttrMapError: on set, a key or a value is not hashable.
        """
        return None if self._focus_map is None else dict(self._focus_map)

    @focus_map.setter
    def focus_map(self, focus_map: _AttrMapLike | None) -> None:
        self._focus_map = None if focus_map is None else _attr_map_dict(focus_map)
        self._invalidate()

    def _layout(self, maxcol: int) -> tuple[int, int]:
        """Return the columns of the indicator part (indicator and space) and of the title at *maxcol*.

        The indicator part keeps its columns before the title gets any, so the title gets 0 below two columns
        more than the indicator.
        """
        indicator_cols = max(calc_width(indicator, 0, len(indicator)) for indicator in self._indicators) + 1
        if maxcol <= indicator_cols:
            return maxcol, 0
        return indicator_cols, maxcol - indicator_cols

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the rows of the title content at the width left for it.

        :returns: those rows, or 1 when no column is left for the title.
        """
        (maxcol,) = size
        _indicator_cols, title_cols = self._layout(maxcol)
        if title_cols == 0:
            return 1
        return typing.cast("AbstractFlowWidget", self._title).rows((title_cols,), focus)

    def render(self, size: tuple[int], focus: bool = False) -> CompositeCanvas:  # type: ignore[override]
        """Render the indicator, the space and the title.

        The cursor is on the indicator while the row is in focus.
        """
        (maxcol,) = size
        if maxcol == 0:
            return CompositeCanvas(SolidCanvas(" ", 0, 1))
        indicator_cols, title_cols = self._layout(maxcol)
        indicator = self._indicators[self._expanded]
        # The indicator is padded to the wider of the two, so the title does not move on a toggle.
        indicator_text = indicator + " " * (indicator_cols - calc_width(indicator, 0, len(indicator)))
        indicator_canvas = Text(indicator_text, wrap=WrapMode.CLIP).render((indicator_cols,))
        if title_cols == 0:
            canvas = CompositeCanvas(indicator_canvas)
        else:
            title_canvas = CompositeCanvas(self._title.render((title_cols,), focus))
            title_canvas.cursor = None
            rows = title_canvas.rows()
            left = CompositeCanvas(indicator_canvas)
            left.pad_trim_top_bottom(0, rows - 1)
            canvas = CanvasJoin([(left, None, False, indicator_cols), (title_canvas, None, False, title_cols)])
        if focus:
            canvas.cursor = (0, 0)
        attr_map = self._focus_map if focus and self._focus_map is not None else self._attr_map
        if attr_map:
            canvas.fill_attr_apply(attr_map)
        return canvas

    def get_cursor_coords(self, size: tuple[int]) -> tuple[int, int] | None:
        """Return the cursor position on the indicator.

        :returns: ``(0, 0)``, or ``None`` at zero width.
        """
        (maxcol,) = size
        if maxcol == 0:
            return None
        return 0, 0

    def keypress(self, size: tuple[int], key: str) -> str | None:  # type: ignore[override]
        """Toggle on the ``'activate'`` command and return every other key."""
        if self._command_map[key] == Command.ACTIVATE:
            self.toggle()
            return None
        return key

    def mouse_event(
        self,
        size: tuple[int],  # type: ignore[override]
        event: str,
        button: int,
        col: int,  # a press anywhere on the row toggles
        row: int,
        focus: bool,
    ) -> bool:
        """Toggle on a press of mouse button 1.

        :returns: whether the event toggled the row.
        """
        if is_mouse_press(event) and button == MouseButton.LEFT:
            self.toggle()
            return True
        return False


class _Geometry(typing.NamedTuple):
    """The layout of a :class:`Collapsible` at one size."""

    #: The size the title row is measured and rendered at.
    title_size: tuple[int]
    #: The rows of the title row as rendered, and the rows of it that are shown.
    title_rows: int
    title_shown: int
    #: The size the body is measured and rendered at, or ``None`` when it is not shown.
    body_size: tuple[int] | tuple[int, int] | None
    #: The body rows shown, and the first of its rows shown.
    body_shown: int
    body_offset: int
    #: The rows below the title that the body does not fill.
    blank: int
    #: The part that takes keys and shows the cursor at this size, or ``None`` when no part shows a row.
    active: _Part | None
    #: The focus flags the title and the body are measured and rendered with.
    title_focus: bool
    body_focus: bool


class Collapsible(Widget, WidgetContainerMixin[_Part]):
    """A title row over a body that is shown while the title is expanded.

    The positions are ``"title"``, holding the :class:`CollapsibleTitle` (:attr:`header`), and ``"body"``.
    The body object is kept while collapsed, so text typed into it survives a toggle.

    State and signals:

    - :attr:`expanded`, :meth:`toggle`, :attr:`indicators` and the maps are those of :attr:`header`.
    - Sends ``"change"`` and ``"postchange"`` when the header changes its state, by key, by click or by an
      assignment to either object. Handlers receive this container and the new or the old value.
    - A collapse moves the focus to the title before ``"postchange"`` is sent.
    - One header belongs to one container at a time; sharing a header between two containers is not supported.

    Sizing:

    - Collapsed, or expanded with a flow body: a flow widget of the title rows and the body rows.
    - Expanded with a box-only body: a box widget only; a flow size raises :exc:`CollapsibleError`.
      Wrap such a body in :class:`BoxAdapter`, or give the container a weighted option in its parent.
    - At a box size the title takes rows first and the body gets the rest.
      A flow-only body is shown from its top, or lower when that is needed to show its cursor.
      A collapsed container shows blank rows below the title.
    - A part takes keys and mouse events only while it shows at least one row.
      :attr:`focus_position` keeps the stored selection whatever the size.

    Keys: ``'cursor up'`` unhandled by the body moves the focus to the title, and ``'cursor down'`` on the title
    moves it to the body while the body is expanded, selectable and shown.

    .. important::
        In a :class:`ListBox` row, the title and a flow body keep one height for both focus flags:
        a height that changes with the focus can make the list box raise :exc:`ListBoxError` when the focus moves.
        As a row of a list walker that requires flow sizing, a box-only body is wrapped in a :class:`BoxAdapter`,
        because the container loses flow sizing while expanded.

    >>> c = Collapsible("Details", Text("body text"))
    >>> c.render((12,)).text
    [b'+ Details   ']
    >>> c.toggle()
    >>> c.render((12,)).text
    [b'- Details   ', b'body text   ']
    """

    signals: typing.ClassVar[list[str]] = ["change", "postchange"]

    #: The symbol table the default indicators come from.
    Symbols: typing.ClassVar[type[TreeSymbols]] = TreeSymbols

    _selectable = True

    def __init__(
        self,
        title: _TagMarkup | AbstractWidget,
        body: AbstractWidget,
        *,
        expanded: bool | None = None,
        indicators: tuple[str, str] | None = None,
        attr_map: _AttrMapLike | None = None,
        focus_map: _AttrMapLike | None = None,
    ) -> None:
        """Build the container.

        A :class:`CollapsibleTitle` given as *title* is used as it is: its state, indicators and maps are kept,
        and *expanded*, when given, is applied to it without signals.
        Any other *title* gets a new :class:`CollapsibleTitle`, collapsed unless *expanded* is true.

        :param title: a :class:`CollapsibleTitle`, text markup or a flow widget.
        :param body: the widget shown while expanded.
        :param expanded: the initial state, or ``None`` to keep the state of a given header (collapsed otherwise).
        :param indicators: the indicators of a new header; the default is the ``+`` and ``-`` pair.
        :param attr_map: the attribute map over the row of a new header.
        :param focus_map: the attribute map over the row of a new header while it is in focus.
        :raises ValueError: *title* is a :class:`CollapsibleTitle` and *indicators*, *attr_map* or *focus_map*
            is given; configure the header itself.
        :raises CollapsibleError: *title* is a widget without flow sizing, *body* is not a widget,
            or *indicators* is not two strings.
        :raises AttrMapError: a key or a value of *attr_map* or *focus_map* is not hashable.
        :raises TagMarkupException: *title* is not valid text markup.
        """
        super().__init__()
        self._body = self._check_body(body)
        if isinstance(title, CollapsibleTitle):
            if indicators is not None or attr_map is not None or focus_map is not None:
                raise ValueError("indicators, attr_map and focus_map configure a new header; set them on the header")
            header = title
            if expanded is not None and expanded != header.expanded:
                # The initial state is set without signals; the header's cached canvas shows the old one.
                header._expanded = expanded
                header._invalidate()
        else:
            header = CollapsibleTitle(
                title,
                expanded=bool(expanded),
                indicators=(TreeSymbols.PLUS, TreeSymbols.MINUS) if indicators is None else indicators,
                attr_map=attr_map,
                focus_map=focus_map,
            )
        self._focus_part: _Part = "title"
        self._header = header
        self._connect(header)

    @staticmethod
    def _check_body(body: AbstractWidget) -> AbstractWidget:
        """Return *body* after checking it.

        :raises CollapsibleError: *body* is not a widget.
        """
        if not isinstance(body, AbstractWidget):
            raise CollapsibleError(f"the body must be a widget, not {body!r}")
        return body

    def _connect(self, header: CollapsibleTitle) -> None:
        """Forward the signals of *header*, holding this container weakly."""
        self._signal_keys = (
            signals.connect_signal(header, "change", Collapsible._header_change, weak_args=(self,)),
            signals.connect_signal(header, "postchange", Collapsible._header_postchange, weak_args=(self,)),
        )

    def _header_change(self, _header: CollapsibleTitle, expanded: bool) -> None:
        """Resend the header's ``"change"`` as this container's."""
        self._emit("change", expanded)

    def _header_postchange(self, header: CollapsibleTitle, old: bool) -> None:
        """Resend the header's ``"postchange"``.

        A collapse moves the focus to the title first.
        """
        if not header.expanded:
            self._focus_part = "title"
        self._invalidate()
        self._emit("postchange", old)

    @property
    def header(self) -> CollapsibleTitle:
        """The title row.

        Setting it keeps the new header's state and sends no signal.
        A collapsed new header moves the focus to the title.

        :raises CollapsibleError: on set, the value is not a :class:`CollapsibleTitle`.
        """
        return self._header

    @header.setter
    def header(self, header: CollapsibleTitle) -> None:
        if not isinstance(header, CollapsibleTitle):
            raise CollapsibleError(f"the header must be a CollapsibleTitle, not {header!r}")
        for name, key in zip(("change", "postchange"), self._signal_keys, strict=True):
            signals.disconnect_signal_by_key(self._header, name, key)
        self._header = header
        self._connect(header)
        if not header.expanded:
            self._focus_part = "title"
        self._invalidate()

    @property
    def title(self) -> AbstractWidget:
        """The title content widget of :attr:`header`.

        Setting it takes markup or a flow widget.

        :raises CollapsibleError: on set, the value is a widget without flow sizing.
        :raises TagMarkupException: on set, the value is not valid text markup.
        """
        return self._header.title

    @title.setter
    def title(self, title: _TagMarkup | AbstractWidget) -> None:
        self._header.title = title

    @property
    def body(self) -> AbstractWidget:
        """The widget shown while expanded.

        :raises CollapsibleError: on set, the value is not a widget.
        """
        return self._body

    @body.setter
    def body(self, body: AbstractWidget) -> None:
        self._body = self._check_body(body)
        self._invalidate()

    @property
    def expanded(self) -> bool:
        """Whether the body is shown.

        It reads and sets :attr:`CollapsibleTitle.expanded` of :attr:`header`.
        """
        return self._header.expanded

    @expanded.setter
    def expanded(self, expanded: bool) -> None:
        self._header.expanded = expanded

    def toggle(self) -> None:
        """Invert :attr:`expanded`."""
        self._header.toggle()

    @property
    def indicators(self) -> tuple[str, str]:
        """The indicators of :attr:`header`.

        :raises CollapsibleError: on set, the value is not two strings of at least one column.
        """
        return self._header.indicators

    @indicators.setter
    def indicators(self, indicators: tuple[str, str]) -> None:
        self._header.indicators = indicators

    @property
    def attr_map(self) -> dict[Hashable, Hashable] | None:
        """The attribute map over the row of :attr:`header`.

        :raises AttrMapError: on set, a key or a value is not hashable.
        """
        return self._header.attr_map

    @attr_map.setter
    def attr_map(self, attr_map: _AttrMapLike | None) -> None:
        self._header.attr_map = attr_map

    @property
    def focus_map(self) -> dict[Hashable, Hashable] | None:
        """The attribute map over the row of :attr:`header` while it is in focus.

        :raises AttrMapError: on set, a key or a value is not hashable.
        """
        return self._header.focus_map

    @focus_map.setter
    def focus_map(self, focus_map: _AttrMapLike | None) -> None:
        self._header.focus_map = focus_map

    @property
    def contents(self) -> Mapping[_Part, tuple[AbstractWidget, None]]:
        """A read-only mapping of ``"title"`` to ``(header, None)`` and ``"body"`` to ``(body, None)``."""
        return types.MappingProxyType({"title": (self._header, None), "body": (self._body, None)})

    @property
    def focus_position(self) -> _Part:
        """The part in focus: ``"title"``, or ``"body"`` while expanded.

        :raises IndexError: on set, the value is not ``"title"`` or ``"body"``, or is ``"body"`` while collapsed.
        """
        return self._focus_part if self._header.expanded else "title"

    @focus_position.setter
    def focus_position(self, position: _Part) -> None:
        if not isinstance(position, str) or position not in {"title", "body"}:
            raise IndexError(f"focus position must be 'title' or 'body', not {position!r}")
        if position == "body" and not self._header.expanded:
            raise IndexError("the body cannot take the focus while collapsed")
        # Stored as the literal, so a str subclass that compares equal is not kept.
        self._focus_part = "body" if position == "body" else "title"
        self._invalidate()

    @property
    def focus(self) -> AbstractWidget:
        """The widget at :attr:`focus_position`."""
        return self._header if self.focus_position == "title" else self._body

    def __iter__(self) -> Iterator[_Part]:
        """Yield the positions from the top: ``"title"``, then ``"body"`` while expanded."""
        yield "title"
        if self._header.expanded:
            yield "body"

    def sizing(self) -> frozenset[Sizing]:
        """Return the sizing modes.

        :returns: BOX, and FLOW as well while collapsed or while the body supports flow sizing.
        """
        if not self._header.expanded or Sizing.FLOW in self._body.sizing():
            return frozenset((Sizing.BOX, Sizing.FLOW))
        return frozenset((Sizing.BOX,))

    def _geometry(self, size: tuple[int] | tuple[int, int], focus: bool) -> _Geometry:
        """Lay out the title and the body at *size*.

        Every method that measures, draws or routes input calls this, so they agree on what is shown.
        The part that takes input is measured with *focus* and the other part without it.
        A body with the logical focus that shows no row gives the focus flag to the title,
        which is then measured again with it, and the body stays hidden.

        :raises CollapsibleError: *size* is a flow size and the expanded body is box-only.
        """
        logical = self.focus_position
        if focus and logical == "body":
            geometry = self._layout(size, logical, title_focus=False, body_focus=True)
            if geometry.active == "body":
                return geometry
            geometry = self._layout(size, "title", title_focus=True, body_focus=False)
            # A title shorter in focus can leave rows for the body, which would then show without taking input.
            blank = size[1] - geometry.title_shown if len(size) == 2 else 0
            return geometry._replace(body_size=None, body_shown=0, body_offset=0, blank=blank)
        return self._layout(size, logical, title_focus=focus, body_focus=False)

    def _layout(
        self,
        size: tuple[int] | tuple[int, int],
        logical: _Part,
        *,
        title_focus: bool,
        body_focus: bool,
    ) -> _Geometry:
        """Lay out the title and the body at *size*, measuring each part with its given focus flag.

        :raises CollapsibleError: *size* is a flow size and the expanded body is box-only.
        """
        maxcol = size[0]
        title_size = (maxcol,)
        title_rows = self._header.rows(title_size, title_focus)
        expanded = self._header.expanded
        flags = (title_focus, body_focus)

        if len(size) == 1:
            body_size: tuple[int] | tuple[int, int] | None = None
            body_shown = 0
            if expanded:
                if Sizing.FLOW not in self._body.sizing():
                    raise CollapsibleError(
                        f"{self._body!r} is box-only: wrap it in a BoxAdapter, "
                        "or give the Collapsible a weighted option in its parent"
                    )
                body_size = title_size
                body_shown = typing.cast("AbstractFlowWidget", self._body).rows(title_size, body_focus)
            active = self._active(logical, title_rows, body_shown)
            return _Geometry(title_size, title_rows, title_rows, body_size, body_shown, 0, 0, active, *flags)

        maxrow = size[1]
        title_shown = min(title_rows, maxrow)
        left = maxrow - title_shown
        if not expanded or left == 0:
            active = self._active(logical, title_shown, 0)
            return _Geometry(title_size, title_rows, title_shown, None, 0, 0, left, active, *flags)
        if Sizing.BOX in self._body.sizing():
            active = self._active(logical, title_shown, left)
            return _Geometry(title_size, title_rows, title_shown, (maxcol, left), left, 0, 0, active, *flags)

        body_rows = typing.cast("AbstractFlowWidget", self._body).rows(title_size, body_focus)
        offset = 0
        if body_focus and body_rows > left and (coords := self._body_cursor(title_size)) is not None:
            offset = max(0, coords[1] - left + 1)
        body_shown = min(body_rows - offset, left)
        active = self._active(logical, title_shown, body_shown)
        blank = left - body_shown
        return _Geometry(title_size, title_rows, title_shown, title_size, body_shown, offset, blank, active, *flags)

    @staticmethod
    def _active(logical: _Part, title_shown: int, body_shown: int) -> _Part | None:
        """Return the part that takes input.

        It is the logical focus when that part shows a row.
        Otherwise it is the title when the title shows a row, and ``None`` when it does not.
        """
        if logical == "body" and body_shown > 0:
            return "body"
        return "title" if title_shown > 0 else None

    def _body_cursor(self, body_size: tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        """Return the cursor of the body at *body_size*, or ``None`` when it shows none."""
        if not self._body.selectable() or not hasattr(self._body, "get_cursor_coords"):
            return None
        return self._body.get_cursor_coords(body_size)  # type: ignore[no-any-return]

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the rows shown at *size*.

        They are the title rows, and the body rows as well while expanded.

        :raises CollapsibleError: the expanded body is box-only.
        """
        geometry = self._geometry(size, focus)
        return geometry.title_shown + geometry.body_shown

    def render(  # type: ignore[override]
        self,
        size: tuple[int] | tuple[int, int],
        focus: bool = False,
    ) -> CompositeCanvas:
        """Render the title over the body.

        A collapsed container at a box size shows blank rows below the title.

        :raises CollapsibleError: *size* is a flow size and the expanded body is box-only.
        """
        geometry = self._geometry(size, focus)
        maxcol = size[0]
        parts: list[tuple[Canvas, typing.Any, bool]] = []
        if geometry.title_shown:
            title = CompositeCanvas(self._header.render(geometry.title_size, geometry.title_focus))
            if geometry.title_shown < geometry.title_rows:
                title.pad_trim_top_bottom(0, geometry.title_shown - geometry.title_rows)
            parts.append((title, "title", geometry.active == "title"))
        if geometry.body_size is not None:
            body = CompositeCanvas(self._body.render(geometry.body_size, geometry.body_focus))
            if len(geometry.body_size) == 1:
                hidden_below = body.rows() - geometry.body_offset - geometry.body_shown
                body.pad_trim_top_bottom(-geometry.body_offset, -hidden_below)
            parts.append((body, "body", geometry.active == "body"))
        if geometry.blank:
            parts.append((SolidCanvas(" ", maxcol, geometry.blank), None, False))
        if not parts:
            return CompositeCanvas(SolidCanvas(" ", maxcol, 0))
        canvas = CanvasCombine(parts)
        if geometry.active is None or not focus:
            canvas.cursor = None
        return canvas

    def get_cursor_coords(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        """Return the cursor of the part that takes input at *size*, or ``None``.

        :raises CollapsibleError: *size* is a flow size and the expanded body is box-only.
        """
        geometry = self._geometry(size, True)
        if geometry.active == "title":
            return self._header.get_cursor_coords(geometry.title_size)
        if geometry.active is None or geometry.body_size is None:
            return None
        coords = self._body_cursor(geometry.body_size)
        if coords is None:
            return None
        col, row = coords
        row -= geometry.body_offset
        if not 0 <= row < geometry.body_shown:
            return None
        return col, row + geometry.title_shown

    def get_pref_col(self, size: tuple[int] | tuple[int, int]) -> int | str | None:
        """Return the preferred column of the body while it takes input.

        :raises CollapsibleError: *size* is a flow size and the expanded body is box-only.
        """
        geometry = self._geometry(size, True)
        if geometry.active != "body" or geometry.body_size is None or not hasattr(self._body, "get_pref_col"):
            return None
        return self._body.get_pref_col(geometry.body_size)  # type: ignore[no-any-return]

    def keypress(  # type: ignore[override]
        self,
        size: tuple[int] | tuple[int, int],
        key: str,
    ) -> str | None:
        """Pass *key* to the part that takes input.

        An unhandled ``'cursor up'`` or ``'cursor down'`` moves the focus between the parts.
        Which part takes input is decided by what each part shows at *size*.

        ::

            no part shows a row -> return key
            body takes input?
            +- yes: body not selectable -> return key
            |       body.keypress(); unhandled 'cursor up' -> focus the title
            |       anything else unhandled -> return it
            +- no:  header.keypress(); 'activate' toggles the state
                    unhandled 'cursor down', expanded, body selectable and shown -> focus the body
                    anything else unhandled -> return it

        :raises CollapsibleError: *size* is a flow size and the expanded body is box-only.
        """
        geometry = self._geometry(size, True)
        if geometry.active is None:
            return key
        if geometry.active == "body":
            assert geometry.body_size is not None  # noqa: S101  # the body is active only while it is laid out
            if not self._body.selectable():
                return key
            key_out = self._body.keypress(geometry.body_size, key)
            if key_out is not None and self._command_map[key_out] == Command.UP:
                self.focus_position = "title"
                return None
            return key_out

        key_out = self._header.keypress(geometry.title_size, key)
        if (
            key_out is not None
            and self._command_map[key_out] == Command.DOWN
            and self._header.expanded
            and self._body.selectable()
            and self._geometry(size, True).body_shown > 0
        ):
            self.focus_position = "body"
            return None
        return key_out

    def _part_at(self, geometry: _Geometry, row: int) -> tuple[_Part, int] | None:
        """Return the part shown on *row* and the row inside it.

        :returns: ``(part, row)``, or ``None`` for a blank or a missing row.
        """
        if 0 <= row < geometry.title_shown:
            return "title", row
        body_row = row - geometry.title_shown
        if geometry.body_size is not None and 0 <= body_row < geometry.body_shown:
            return "body", body_row + geometry.body_offset
        return None

    def mouse_event(
        self,
        size: tuple[int] | tuple[int, int],  # type: ignore[override]
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Pass the event to the part under it.

        A press of button 1 on a selectable part focuses it first.

        ::

            row on no shown part (blank rows, outside) -> False
            button 1 press and the part selectable -> focus the part
            part has no mouse_event() -> False
            part.mouse_event() at the row inside the part, focused when it is the focus part
            a focus request from the part -> focus the part, pass the request up
            -> what the part returned

        :raises CollapsibleError: *size* is a flow size and the expanded body is box-only.
        """
        geometry = self._geometry(size, focus)
        hit = self._part_at(geometry, row)
        if hit is None:
            return False
        part, part_row = hit
        widget: AbstractWidget = self._header if part == "title" else self._body
        part_size = geometry.title_size if part == "title" else geometry.body_size
        assert part_size is not None  # noqa: S101  # a part is hit only while it is laid out
        if is_mouse_press(event) and button == MouseButton.LEFT and widget.selectable():
            self.focus_position = part
        if not hasattr(widget, "mouse_event"):
            return False
        focus_before = self.focus_position
        with _focus_request_scope() as request:
            handled = widget.mouse_event(
                part_size,
                event,
                button,
                col,
                part_row,
                focus and self.focus_position == part,
            )
        if request.requested:
            _apply_focus_request(self, part, widget, focus_before)
        return handled

    def move_cursor_to_coords(self, size: tuple[int] | tuple[int, int], col: int | str, row: int) -> bool:
        """Focus the part shown on *row* and pass the move on to it.

        A parent :class:`Pile` or :class:`ListBox` enters at the title from above and at the body from below.

        ::

            row on no shown part -> False
            title -> focus the title, True
            body not selectable -> False
            body.move_cursor_to_coords() refuses -> False
            otherwise -> focus the body, True

        :raises CollapsibleError: *size* is a flow size and the expanded body is box-only.
        """
        geometry = self._geometry(size, True)
        hit = self._part_at(geometry, row)
        if hit is None:
            return False
        part, part_row = hit
        if part == "title":
            self.focus_position = "title"
            return True
        assert geometry.body_size is not None  # noqa: S101  # the body is hit only while it is laid out
        if not self._body.selectable():
            return False
        if (
            hasattr(self._body, "move_cursor_to_coords")
            and self._body.move_cursor_to_coords(geometry.body_size, col, part_row) is False
        ):
            return False
        self.focus_position = "body"
        return True
