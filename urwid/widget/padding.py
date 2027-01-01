"""Padding: a decoration that adds blank columns to the left and right of a widget."""

from __future__ import annotations

import typing
import warnings

from urwid.canvas import CompositeCanvas, SolidCanvas
from urwid.split_repr import remove_defaults
from urwid.util import int_scale

from .constants import (
    RELATIVE_100,
    Align,
    Sizing,
    WHSettings,
    normalize_align,
    normalize_width,
    simplify_align,
    simplify_width,
)
from .widget import _InvalidatingAttribute
from .widget_decoration import WidgetDecoration, WidgetError, WidgetWarning

if typing.TYPE_CHECKING:
    from collections.abc import Iterator
    from typing import Literal

    from .widget import AbstractFlowWidget, AbstractWidget

WrappedWidget = typing.TypeVar("WrappedWidget", bound="AbstractWidget")


class PaddingError(WidgetError):
    """Padding related errors."""


class PaddingWarning(WidgetWarning):
    """Padding related warnings."""


class _PaddingRowsError(PaddingError, AttributeError):
    """The wrapped widget has no rows() for the FIXED pack of a GIVEN width.

    It is also an AttributeError, so a caller that catches AttributeError around pack() catches it.
    """


def _check_columns(name: str) -> typing.Callable[[int], None]:
    """Return a validator rejecting a column count that is not a non-negative integer."""

    def check(columns: int) -> None:
        if not isinstance(columns, int):
            raise TypeError(f"{name} must be an integer, got {columns!r}")
        if columns < 0:
            raise ValueError(f"{name} must not be negative, got {columns!r}")

    return check


def _check_min_width(min_width: int | None) -> None:
    """Reject a minimum width that is neither ``None`` nor a non-negative integer."""
    if min_width is not None:
        _check_columns("min_width")(min_width)


class Padding(WidgetDecoration[WrappedWidget], typing.Generic[WrappedWidget]):
    """Decoration that adds blank columns to the left and/or right of a wrapped widget."""

    #: Number of columns of padding on the left.
    left = _InvalidatingAttribute[int](validate=_check_columns("left"))
    #: Number of columns of padding on the right.
    right = _InvalidatingAttribute[int](validate=_check_columns("right"))
    #: Minimum width of the wrapped widget, or ``None`` for no minimum.
    min_width = _InvalidatingAttribute[int | None](validate=_check_min_width)

    def __init__(
        self,
        w: WrappedWidget,
        align: (
            Literal["left", "center", "right"]
            | Align
            | tuple[Literal["relative", WHSettings.RELATIVE, "fixed left", "fixed right"], int]
        ) = Align.LEFT,
        width: (
            int
            | Literal["pack", "clip", WHSettings.PACK, WHSettings.CLIP]
            | tuple[Literal["relative", WHSettings.RELATIVE, "fixed left", "fixed right"], int]
            | None
        ) = RELATIVE_100,
        min_width: int | None = None,
        left: int = 0,
        right: int = 0,
    ) -> None:
        r"""Build the widget, padding *w* on the left and/or right.

        :param w: a box, flow or fixed widget to pad on the left and/or right
            this widget is stored as self.original_widget

        :param align: one of: ``'left'``, ``'center'``, ``'right'``
            (``'relative'``, *percentage* 0=left 100=right)

        :param width: one of:

            *given width*
              integer number of columns for self.original_widget

            ``'pack'``
              try to pack self.original_widget to its ideal size

            (``'relative'``, *percentage of total width*)
              make width depend on the container's width

            ``'clip'``
              to enable clipping mode for a fixed widget

        :param min_width: the minimum number of columns for self.original_widget or ``None``.
            It widens a given, ``'pack'`` or relative width that is smaller, and does not apply to ``'clip'``.

        :param left: a fixed number of columns to pad on the left

        :param right: a fixed number of columns to pad on the right

        Clipping Mode: (width= ``'clip'``)
        In clipping mode this padding widget will behave as a flow
        widget and self.original_widget will be treated as a fixed widget.
        self.original_widget will be clipped to fit the available number of columns.
        For example if align is ``'left'`` then self.original_widget may be clipped on the right.

        Pack Mode: (width= ``'pack'``)
        In pack mode is supported FIXED operation if it is supported by the original widget.

        >>> from urwid import Divider, Text, BigText, FontRegistry
        >>> from urwid.util import set_temporary_encoding
        >>> size = (7,)
        >>> def pr(w):
        ...     with set_temporary_encoding("utf-8"):
        ...         for t in w.render(size).text:
        ...             print(f"|{t.decode('utf-8')}|")
        >>> pr(Padding(Text("Head"), ("relative", 20), "pack"))
        | Head  |
        >>> pr(Padding(Divider("-"), left=2, right=1))
        |  ---- |
        >>> pr(Padding(Divider("*"), "center", 3))
        |  ***  |
        >>> p = Padding(Text("1234"), "left", 2, None, 1, 1)
        >>> p
        <Padding fixed/flow widget <Text fixed/flow widget '1234'> left=1 right=1 width=2>
        >>> pr(p)  # align against left
        | 12    |
        | 34    |
        >>> p.align = "right"
        >>> pr(p)  # align against right
        |    12 |
        |    34 |
        >>> pr(Padding(Text("hi\nthere"), "right", "pack"))  # pack text first
        |  hi   |
        |  there|
        >>> pr(Padding(BigText("1,2,3", FontRegistry["Thin 3x3"]()), width="clip"))
        | ┐  ┌─┐|
        | │  ┌─┘|
        | ┴ ,└─ |
        """
        super().__init__(w)

        # convert obsolete parameters 'fixed left' and 'fixed right':
        normalized_align: (
            Literal["left", "center", "right"] | Align | tuple[Literal["relative", WHSettings.RELATIVE], int]
        )
        if isinstance(align, tuple) and align[0] in {"fixed left", "fixed right"}:
            if align[0] == "fixed left":
                left = align[1]
            else:
                right = align[1]
            normalized_align = Align.LEFT if align[0] == "fixed left" else Align.RIGHT
        elif isinstance(align, tuple):
            # 'fixed left'/'fixed right' handled above, so only the relative form remains.
            normalized_align = typing.cast("tuple[Literal['relative', WHSettings.RELATIVE], int]", align)
        else:
            normalized_align = align
        normalized_width: (
            int
            | Literal["pack", "clip", WHSettings.PACK, WHSettings.CLIP]
            | tuple[Literal["relative", WHSettings.RELATIVE], int]
        )
        if isinstance(width, tuple) and width[0] in {"fixed left", "fixed right"}:
            if width[0] == "fixed left":
                left = width[1]
            else:
                right = width[1]
            normalized_width = RELATIVE_100

        # convert old clipping mode width=None to width='clip'
        elif width is None:
            normalized_width = WHSettings.CLIP

        elif isinstance(width, tuple):
            # 'fixed left'/'fixed right' handled above, so only the relative form remains.
            normalized_width = typing.cast("tuple[Literal['relative', WHSettings.RELATIVE], int]", width)

        else:
            normalized_width = width

        self.left = left
        self.right = right
        self._align_type: Align | Literal[WHSettings.RELATIVE]
        self._align_amount: int | None
        self._width_type: Literal[WHSettings.CLIP, WHSettings.PACK, WHSettings.GIVEN, WHSettings.RELATIVE]
        self._width_amount: int | None

        self._align_type, self._align_amount = normalize_align(normalized_align, PaddingError)
        self._width_type, self._width_amount = normalize_width(normalized_width, PaddingError)
        self.min_width = min_width

    def sizing(self) -> frozenset[Sizing]:
        """Widget sizing.

        Rules:
        * width == CLIP: only FLOW is supported, and wrapped widget should support FIXED
        * width == GIVEN: FIXED is supported when the wrapped widget supports FLOW or FIXED
        * All other cases: use sizing of target widget

        :warns PaddingWarning: the width is GIVEN and the wrapped widget supports none of FLOW, BOX and FIXED sizing.
        """
        if self._width_type == WHSettings.CLIP:
            return frozenset((Sizing.FLOW,))

        sizing = set(self.original_widget.sizing())
        if self._width_type == WHSettings.GIVEN:
            if Sizing.FLOW in sizing:
                sizing.add(Sizing.FIXED)

            elif not sizing & {Sizing.BOX, Sizing.FIXED}:
                warnings.warn(
                    f"WHSettings.GIVEN expect BOX, FLOW or FIXED widget to be used, "
                    f"but received {self.original_widget}",
                    PaddingWarning,
                    stacklevel=3,
                )

        return frozenset(sizing)

    def _repr_attrs(self) -> dict[str, typing.Any]:
        attrs = {
            **super()._repr_attrs(),
            "align": self.align,
            "width": self.width,
            "left": self.left,
            "right": self.right,
            "min_width": self.min_width,
        }
        return remove_defaults(attrs, Padding.__init__)

    def __rich_repr__(self) -> Iterator[tuple[str | None, typing.Any] | typing.Any]:
        """Yield this widget's constructor arguments as `(name, value)` pairs, for `rich`'s repr protocol."""
        yield "w", self.original_widget
        yield "align", self.align
        yield "width", self.width
        yield "min_width", self.min_width
        yield "left", self.left
        yield "right", self.right

    @property
    def align(
        self,
    ) -> Literal["left", "center", "right"] | Align | tuple[Literal["relative", WHSettings.RELATIVE], int]:
        """Return the padding alignment setting."""
        return simplify_align(self._align_type, self._align_amount)

    @align.setter
    def align(
        self, align: Literal["left", "center", "right"] | Align | tuple[Literal["relative", WHSettings.RELATIVE], int]
    ) -> None:
        """Set the padding alignment."""
        self._align_type, self._align_amount = normalize_align(align, PaddingError)
        self._invalidate()

    @property
    def width(
        self,
    ) -> Literal[WHSettings.CLIP, WHSettings.PACK] | int | tuple[Literal[WHSettings.RELATIVE], int]:
        """Return the padding width."""
        return simplify_width(self._width_type, self._width_amount)

    @width.setter
    def width(
        self,
        width: (
            Literal["clip", "pack", WHSettings.CLIP, WHSettings.PACK]
            | int
            | tuple[Literal["relative", WHSettings.RELATIVE], int]
        ),
    ) -> None:
        """Set the padding width."""
        self._width_type, self._width_amount = normalize_width(width, PaddingError)
        self._invalidate()

    def pack(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int] = (),
        focus: bool = False,
    ) -> tuple[int, int]:
        """
        Return the size the widget would render as, for FIXED sizing.

        A GIVEN width over a FIXED widget that is not FLOW takes the given width, widened to ``min_width``,
        and the wrapped widget's rows.

        :raises PaddingError: this Padding uses ``CLIP``, which makes it FLOW-only.
            Its width type does not resolve to a fixed size.
            Its width is GIVEN and the wrapped widget supports neither FLOW nor FIXED and has no ``rows()``.
            This error is an :exc:`AttributeError` as well.
        :warns PaddingWarning: the wrapped widget does not support the sizing a FIXED pack needs:
            FLOW or FIXED for a GIVEN width, FIXED otherwise.
        """
        if size:
            return super().pack(size, focus)
        if self._width_type == WHSettings.CLIP:
            raise PaddingError("WHSettings.CLIP makes Padding FLOW-only widget")

        expand = self.left + self.right
        w_sizing = self.original_widget.sizing()

        if self._width_type == WHSettings.GIVEN:
            width_amount = max(typing.cast("int", self._width_amount), self.min_width or 1)
            if Sizing.FLOW not in w_sizing and Sizing.FIXED in w_sizing:
                _cols, rows = self.original_widget.pack((), focus)
                return width_amount + expand, rows

            if Sizing.FLOW not in w_sizing:
                warnings.warn(
                    f"WHSettings.GIVEN expect FLOW or FIXED widget to be used for FIXED pack/render, "
                    f"but received {self.original_widget}",
                    PaddingWarning,
                    stacklevel=3,
                )
                if not hasattr(self.original_widget, "rows"):
                    raise _PaddingRowsError(
                        f"WHSettings.GIVEN cannot pack {self.original_widget} to a fixed size: it has no rows()",
                        name="rows",
                        obj=self.original_widget,
                    )

            return (
                width_amount + expand,
                typing.cast("AbstractFlowWidget", self.original_widget).rows((width_amount,), focus),
            )

        if Sizing.FIXED not in w_sizing:
            warnings.warn(
                f"Padded widget should support FIXED sizing for FIXED render, but received {self.original_widget}",
                PaddingWarning,
                stacklevel=3,
            )
        width, height = self.original_widget.pack(self._original_fixed_render_size(focus=focus), focus)

        if self._width_type == WHSettings.PACK:
            return max(width, self.min_width or 1) + expand, height

        if self._width_type == WHSettings.RELATIVE:
            width_amount = typing.cast("int", self._width_amount)
            return max(int(width * 100 / width_amount + 0.5), self.min_width or 1) + expand, height

        raise PaddingError(f"Unexpected width type: {self._width_type.upper()})")

    def render(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool = False,
    ) -> CompositeCanvas:
        """
        Render the Padding and return the resulting canvas.

        :raises ValueError: the Padding is empty and no *size* was given.
        :warns PaddingWarning: the width is GIVEN and *size* is too narrow for that width widened to ``min_width``.
        """
        left, right = self.padding_values(size, focus)

        if self._width_type == WHSettings.CLIP:
            canv = self._original_widget.render((), focus)
        elif size:
            maxcol = size[0] - (left + right)
            if self._width_type == WHSettings.GIVEN and maxcol < (
                width_amount := max(typing.cast("int", self._width_amount), self.min_width or 0)
            ):
                warnings.warn(
                    f"{self}.render(size={size}, focus={focus}): too narrow size ({maxcol!r} < {width_amount!r})",
                    PaddingWarning,
                    stacklevel=3,
                )
            canv = self._original_widget.render((maxcol, *size[1:]), focus)
        else:
            canv = self._original_widget.render(self._original_fixed_render_size(focus=focus), focus)

        if canv.cols() == 0:
            if not size:
                raise ValueError(f"{self}.render(size={size}, focus={focus}): size is required for empty widget")

            canv = CompositeCanvas(SolidCanvas(" ", size[0], canv.rows()))
            canv.set_depends([self._original_widget])
            return canv

        canv = CompositeCanvas(canv)
        canv.set_depends([self._original_widget])
        if left != 0 or right != 0:
            canv.pad_trim_left_right(left, right)

        return canv

    def _original_fixed_render_size(self, *, focus: bool) -> tuple[()] | tuple[int]:
        """Return the size the original widget is rendered at when this Padding renders without a size.

        A widget that is not FIXED-only is rendered at a GIVEN width widened to ``min_width``.
        A FLOW widget under a ``'pack'`` width is rendered at ``min_width`` when that is wider than its own width.
        Any other widget is rendered at its own fixed size, and padding_values() pads or clips it.
        """
        w_sizing = self._original_widget.sizing()
        if self._width_type == WHSettings.GIVEN:
            if Sizing.FLOW in w_sizing or Sizing.FIXED not in w_sizing:
                return (max(typing.cast("int", self._width_amount), self.min_width or 0),)
            return ()
        if self._width_type == WHSettings.PACK and self.min_width is not None and Sizing.FLOW in w_sizing:
            width, _rows = self._original_widget.pack((), focus)
            if self.min_width > width:
                return (self.min_width,)
        return ()

    def padding_values(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        focus: bool,
    ) -> tuple[int, int]:
        """Return the number of columns to pad on the left and right.

        Override this method to define custom padding behaviour.

        :raises PaddingError: this Padding uses ``CLIP`` and no *size* was given.
        """
        if self._width_type == WHSettings.CLIP:
            if not size:
                raise PaddingError("WHSettings.CLIP makes Padding FLOW-only widget")

            width, _ignore = self._original_widget.pack((), focus=focus)
            return calculate_left_right_padding(
                size[0],
                self._align_type,
                self._align_amount,
                WHSettings.CLIP,
                width,
                None,
                self.left,
                self.right,
            )

        if self._width_type == WHSettings.PACK:
            if size:
                maxcol = size[0]
                maxwidth = max(maxcol - self.left - self.right, self.min_width or 0)
                (width, _ignore) = self._original_widget.pack((maxwidth,), focus=focus)
                width = max(width, self.min_width or 0)
            else:
                (width, _ignore) = self._original_widget.pack((), focus=focus)
                maxcol = max(width, self.min_width or 0) + self.left + self.right
                if Sizing.FLOW in self._original_widget.sizing():
                    # render() draws a FLOW widget at the widened width, so no padding is added for min_width.
                    width = maxcol - self.left - self.right

            return calculate_left_right_padding(
                maxcol,
                self._align_type,
                self._align_amount,
                WHSettings.GIVEN,
                width,
                self.min_width,
                self.left,
                self.right,
            )

        width_amount = typing.cast("int", self._width_amount)
        if self._width_type == WHSettings.GIVEN:
            width_amount = max(width_amount, self.min_width or 0)

        if size:
            maxcol = size[0]
        elif self._width_type == WHSettings.GIVEN:
            w_sizing = self._original_widget.sizing()
            if Sizing.FLOW not in w_sizing and Sizing.FIXED in w_sizing:
                # A FIXED widget keeps its own width, clipped or padded to the given width as for CLIP.
                width, _rows = self._original_widget.pack((), focus=focus)
                return calculate_left_right_padding(
                    max(typing.cast("int", self._width_amount), self.min_width or 1) + self.left + self.right,
                    self._align_type,
                    self._align_amount,
                    WHSettings.CLIP,
                    width,
                    None,
                    self.left,
                    self.right,
                )
            maxcol = width_amount + self.left + self.right
        else:
            maxcol = (
                max(
                    self._original_widget.pack((), focus=focus)[0] * 100 // typing.cast("int", self._width_amount),
                    self.min_width or 1,
                )
                + self.left
                + self.right
            )

        return calculate_left_right_padding(
            maxcol,
            self._align_type,
            self._align_amount,
            self._width_type,
            width_amount,
            self.min_width,
            self.left,
            self.right,
        )

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the rows needed for self.original_widget."""
        (maxcol,) = size
        left, right = self.padding_values(size, focus)
        if self._width_type == WHSettings.PACK:
            _pcols, prows = self._original_widget.pack((maxcol - left - right,), focus)
            return prows
        if self._width_type == WHSettings.CLIP:
            _fcols, frows = self._original_widget.pack((), focus)
            return frows
        return typing.cast("AbstractFlowWidget", self.original_widget).rows(
            (maxcol - left - right,),
            focus=focus,
        )

    def keypress(self, size: tuple[()] | tuple[int] | tuple[int, int], key: str) -> str | None:
        """Pass keypress to self._original_widget."""
        left, right = self.padding_values(size, True)
        if size:
            maxvals = (size[0] - left - right, *size[1:])
            return self._original_widget.keypress(maxvals, key)
        return self._original_widget.keypress(self._original_fixed_render_size(focus=True), key)

    def get_cursor_coords(self, size: tuple[()] | tuple[int] | tuple[int, int]) -> tuple[int, int] | None:
        """Return the (x,y) coordinates of cursor within self._original_widget."""
        if not hasattr(self._original_widget, "get_cursor_coords"):
            return None

        left, right = self.padding_values(size, True)
        if size:
            maxvals = (size[0] - left - right, *size[1:])
            if maxvals[0] == 0:
                return None
        else:
            maxvals = self._original_fixed_render_size(focus=True)

        if (coords := self._original_widget.get_cursor_coords(maxvals)) is not None:
            x, y = coords
            if size and not 0 <= x + left < size[0]:  # clipped off, as on the canvas
                return None
            return x + left, y

        return None

    def move_cursor_to_coords(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        x: int | Literal["left", "right", Align.LEFT, Align.RIGHT],
        y: int,
    ) -> bool:
        """Set the cursor position with (x,y) coordinates of self._original_widget.

        :returns: True if move succeeded, False otherwise.
        """
        if not hasattr(self._original_widget, "move_cursor_to_coords"):
            return True

        left, right = self.padding_values(size, True)
        if size:
            maxcol = size[0]
            maxvals = (maxcol - left - right, *size[1:])
        else:
            maxcol = self.pack((), True)[0]
            maxvals = self._original_fixed_render_size(focus=True)

        if isinstance(x, int):
            if x < left:
                x = left
            elif x >= maxcol - right:
                x = maxcol - right - 1
            x -= left

        return typing.cast("bool", self._original_widget.move_cursor_to_coords(maxvals, x, y))

    def mouse_event(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Send mouse event if position is within self._original_widget."""
        if not hasattr(self._original_widget, "mouse_event"):
            return False

        left, right = self.padding_values(size, focus)
        if size:
            maxcol = size[0]
            if col < left or col >= maxcol - right:
                return False
            maxvals = (maxcol - left - right, *size[1:])
        else:
            maxvals = self._original_fixed_render_size(focus=focus)

        return self._original_widget.mouse_event(maxvals, event, button, col - left, row, focus)

    def get_pref_col(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
    ) -> int | Literal["left", "right", Align.LEFT, Align.RIGHT] | None:
        """Return the preferred column from self._original_widget, or None."""
        if not hasattr(self._original_widget, "get_pref_col"):
            return None

        left, right = self.padding_values(size, True)
        if size:
            maxvals = (size[0] - left - right, *size[1:])
        else:
            maxvals = self._original_fixed_render_size(focus=True)

        x: int | Literal["left", "right", Align.LEFT, Align.RIGHT] | None = self._original_widget.get_pref_col(maxvals)
        if isinstance(x, int):
            return x + left
        return x


@typing.overload
def calculate_left_right_padding(
    maxcol: int,
    align_type: Literal["relative", WHSettings.RELATIVE],
    align_amount: int,
    width_type: Literal["fixed", "relative", "clip", "given", WHSettings.RELATIVE, WHSettings.CLIP, WHSettings.GIVEN],
    width_amount: int,
    min_width: int | None,
    left: int,
    right: int,
) -> tuple[int, int]: ...


@typing.overload
def calculate_left_right_padding(
    maxcol: int,
    align_type: Literal["relative", WHSettings.RELATIVE],
    align_amount: None,
    width_type: Literal["fixed", "relative", "clip", "given", WHSettings.RELATIVE, WHSettings.CLIP, WHSettings.GIVEN],
    width_amount: int,
    min_width: int | None,
    left: int,
    right: int,
) -> typing.NoReturn: ...


@typing.overload
def calculate_left_right_padding(
    maxcol: int,
    align_type: Literal["left", "center", "right"] | Align,
    align_amount: int | None,
    width_type: Literal["fixed", "relative", "clip", "given", WHSettings.RELATIVE, WHSettings.CLIP, WHSettings.GIVEN],
    width_amount: int,
    min_width: int | None,
    left: int,
    right: int,
) -> tuple[int, int]: ...


def calculate_left_right_padding(
    maxcol: int,
    align_type: Literal["left", "center", "right", "relative", WHSettings.RELATIVE] | Align,
    align_amount: int | None,
    width_type: Literal["fixed", "relative", "clip", "given", WHSettings.RELATIVE, WHSettings.CLIP, WHSettings.GIVEN],
    width_amount: int,
    min_width: int | None,
    left: int,
    right: int,
) -> tuple[int, int]:
    """Return the amount of padding (or clipping) on the left and right part of maxcol columns.

    :param maxcol: number of columns available
    :param align_type: 'left', 'center', 'right', 'relative'
    :param align_amount: a percentage when align_type=='relative'
    :param width_type: 'fixed', 'relative', 'clip'
    :param width_amount: a percentage when width_type=='relative' otherwise equal to the width of the widget
    :param min_width: a desired minimum width for the widget or None
    :param left: a fixed number of columns to pad on the left
    :param right: a fixed number of columns to pad on the right
    :raises TypeError: *align_type* is relative but no *align_amount* was given.

    >>> clrp = calculate_left_right_padding
    >>> clrp(15, "left", 0, "given", 10, None, 2, 0)
    (2, 3)
    >>> clrp(15, "relative", 0, "given", 10, None, 2, 0)
    (2, 3)
    >>> clrp(15, "relative", 100, "given", 10, None, 2, 0)
    (5, 0)
    >>> clrp(15, "center", 0, "given", 4, None, 2, 0)
    (6, 5)
    >>> clrp(15, "left", 0, "clip", 18, None, 0, 0)
    (0, -3)
    >>> clrp(15, "right", 0, "clip", 18, None, 0, -1)
    (-2, -1)
    >>> clrp(15, "center", 0, "given", 18, None, 2, 0)
    (0, 0)
    >>> clrp(20, "left", 0, "relative", 60, None, 0, 0)
    (0, 8)
    >>> clrp(20, "relative", 30, "relative", 60, None, 0, 0)
    (2, 6)
    >>> clrp(20, "relative", 30, "relative", 60, 14, 0, 0)
    (2, 4)
    """
    if align_type == WHSettings.RELATIVE and align_amount is None:
        raise TypeError("align_amount must be specified when align_type is relative")

    if width_type == WHSettings.RELATIVE:
        maxwidth = max(maxcol - left - right, 0)
        width = int(maxwidth * width_amount / 100 + 0.5)
        if min_width is not None:
            width = max(width, min_width)
    else:
        width = width_amount

    align: int = {  # type: ignore[assignment]  # we filtered not allowed None
        Align.LEFT: 0,
        Align.CENTER: 50,
        Align.RIGHT: 100,
    }.get(align_type, align_amount)  # type: ignore[arg-type]  # we filtered not allowed None

    # add the remainder of left/right the padding
    padding = maxcol - width - left - right
    right += int_scale(100 - align, 101, padding + 1)
    left = maxcol - width - right

    # reduce padding if we are clipping an edge
    if right < 0 < left:
        shift = min(left, -right)
        left -= shift
        right += shift
    elif left < 0 < right:
        shift = min(right, -left)
        right -= shift
        left += shift

    # only clip if width_type == 'clip'
    if width_type != WHSettings.CLIP and (left < 0 or right < 0):
        left = max(left, 0)
        right = max(right, 0)

    return left, right
