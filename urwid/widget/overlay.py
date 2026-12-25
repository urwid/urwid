"""Overlay: a container that draws one widget on top of another."""

from __future__ import annotations

import typing
import warnings
from collections.abc import MutableSequence
from typing import Literal

from urwid import _deprecation, signals
from urwid.canvas import CanvasOverlay, CompositeCanvas
from urwid.command_map import Command
from urwid.split_repr import remove_defaults
from urwid.util import is_mouse_press

from .constants import (
    RELATIVE_100,
    Align,
    MouseButton,
    Sizing,
    VAlign,
    WHSettings,
    normalize_align,
    normalize_height,
    normalize_valign,
    normalize_width,
    simplify_align,
    simplify_height,
    simplify_valign,
    simplify_width,
)
from .container import WidgetContainerListContentsMixin, WidgetContainerMixin
from .filler import calculate_top_bottom_filler
from .padding import calculate_left_right_padding
from .widget import AbstractBoxWidget, AbstractWidget, Widget, WidgetError, WidgetWarning, _InvalidatingAttribute

if typing.TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from .widget import AbstractFlowWidget


TopWidget = typing.TypeVar("TopWidget", bound=AbstractWidget)
BottomWidget = typing.TypeVar("BottomWidget", bound=AbstractBoxWidget)


class OverlayError(WidgetError):
    """Overlay specific errors."""


class OverlayWarning(WidgetWarning):
    """Overlay specific warnings."""


def _check_widget_subclass(widget: AbstractWidget) -> None:
    if not isinstance(widget, AbstractWidget):
        obj_class_path = f"{widget.__class__.__module__}.{widget.__class__.__name__}"
        _deprecation.warn(f"{obj_class_path} is not implementing Widget API.", since="2.4.0", removed_in="7.0")


class OverlayOptions(typing.NamedTuple):
    """Placement and sizing options for the top widget of an :class:`Overlay`."""

    align: Align | Literal[WHSettings.RELATIVE]
    align_amount: int | None
    width_type: WHSettings
    width_amount: int | None
    min_width: int | None
    left: int
    right: int
    valign_type: VAlign | Literal[WHSettings.RELATIVE]
    valign_amount: int | None
    height_type: WHSettings
    height_amount: int | None
    min_height: int | None
    top: int
    bottom: int


OverlayContentsItem = tuple[TopWidget | BottomWidget, OverlayOptions]


class _OverlayContents(MutableSequence[OverlayContentsItem[TopWidget, BottomWidget]]):
    """Two-item sequence view onto an Overlay's bottom and top entries, as :attr:`Overlay.contents` returns it."""

    __slots__ = ("__weakref__", "_overlay")

    def __init__(self, overlay: Overlay[TopWidget, BottomWidget]) -> None:
        """Hold the Overlay the view reads and writes."""
        self._overlay = overlay

    def __len__(self) -> int:
        """Return 2.

        An Overlay always holds exactly two children.
        """
        return 2

    def __getitem__(self, index: Literal[0, 1]) -> OverlayContentsItem[TopWidget, BottomWidget]:  # type: ignore[override]
        """Return the ``(widget, options)`` pair at *index*.

        :raises IndexError: *index* is neither ``0`` nor ``1``.
        """
        return self._overlay._contents__getitem__(index)

    def __setitem__(self, index: Literal[0, 1], value: typing.Any) -> None:  # type: ignore[override]
        """Replace the ``(widget, options)`` pair at *index*.

        :raises IndexError: *index* is neither ``0`` nor ``1``.
        :raises OverlayError: *value* is not a valid ``(widget, options)`` pair for *index*.
        """
        self._overlay._contents__setitem__(index, value)

    def __delitem__(self, index: int | slice) -> typing.NoReturn:
        """Refuse to remove an entry.

        :raises TypeError: always, since an Overlay always holds exactly two children.
        """
        raise TypeError("OverlayContents is fixed-sized sequence")

    def insert(self, index: int | slice, value: typing.Any) -> typing.NoReturn:
        """Refuse to add an entry.

        :raises TypeError: always, since an Overlay always holds exactly two children.
        """
        raise TypeError("OverlayContents is fixed-sized sequence")

    def __repr__(self) -> str:
        """Return the two entries and the Overlay."""
        return repr(f"<OverlayContents({[self[0], self[1]]})> for {self._overlay}")

    def __rich_repr__(self) -> Iterator[tuple[str | None, typing.Any] | typing.Any]:
        """Yield the two entries."""
        for val in self:
            yield None, val

    def __iter__(self) -> Iterator[OverlayContentsItem[TopWidget, BottomWidget]]:
        """Yield the bottom entry, then the top entry."""
        for idx in (0, 1):
            yield self[idx]


class Overlay(
    Widget,
    WidgetContainerMixin[Literal[0, 1]],
    WidgetContainerListContentsMixin[OverlayContentsItem[TopWidget, BottomWidget]],
    typing.Generic[TopWidget, BottomWidget],
):
    """Overlay contains two widgets and renders one on top of the other.

    Top widget can be Box, Flow or Fixed.
    Bottom widget should be Box.

    Sends ``"menu"`` when the top widget leaves a key for the ``menu`` command (:kbd:`esc` by default) unhandled.
    Its handlers receive the overlay.
    A handler returning ``True`` consumes the key.
    Otherwise :meth:`keypress` returns the key, as it does without a handler.

    Sends ``"click outside"`` on a press of mouse button 1, 2 or 3 outside the top widget.
    Its handlers receive the overlay.
    A handler returning ``True`` consumes the press.
    Otherwise :meth:`mouse_event` leaves the press unhandled, as it does without a handler.
    """

    signals: typing.ClassVar[list[str]] = ["menu", "click outside"]

    _selectable = True

    align_type: Align | Literal[WHSettings.RELATIVE]
    align_amount: int | None
    width_type: Literal[WHSettings.PACK, WHSettings.GIVEN, WHSettings.RELATIVE]
    width_amount: int | None
    valign_type: VAlign | Literal[WHSettings.RELATIVE]
    valign_amount: int | None
    height_type: Literal[WHSettings.PACK, WHSettings.GIVEN, WHSettings.RELATIVE]
    height_amount: int | None

    _DEFAULT_BOTTOM_OPTIONS = OverlayOptions(
        align=Align.LEFT,
        align_amount=None,
        width_type=WHSettings.RELATIVE,
        width_amount=100,
        min_width=None,
        left=0,
        right=0,
        valign_type=VAlign.TOP,
        valign_amount=None,
        height_type=WHSettings.RELATIVE,
        height_amount=100,
        min_height=None,
        top=0,
        bottom=0,
    )

    #: Number of columns of padding on the left of the top widget.
    left = _InvalidatingAttribute[int]()
    #: Number of columns of padding on the right of the top widget.
    right = _InvalidatingAttribute[int]()
    #: Number of rows of padding above the top widget.
    top = _InvalidatingAttribute[int]()
    #: Number of rows of padding below the top widget.
    bottom = _InvalidatingAttribute[int]()
    #: Minimum width of the top widget for a relative width, or ``None`` for no minimum.
    min_width = _InvalidatingAttribute[int | None]()
    #: Minimum height of the top widget for a relative height, or ``None`` for no minimum.
    min_height = _InvalidatingAttribute[int | None]()
    #: Render a ``'pack'`` top widget taller than the rows available as a box at those rows.
    shrink_to_fit = _InvalidatingAttribute[bool](default=False)

    def __init__(
        self,
        top_w: TopWidget,
        bottom_w: BottomWidget,
        align: (
            Literal["left", "center", "right"]
            | Align
            | tuple[Literal["relative", "fixed left", "fixed right", WHSettings.RELATIVE], int]
        ),
        width: Literal["pack", WHSettings.PACK] | int | tuple[Literal["relative", WHSettings.RELATIVE], int] | None,
        valign: (
            Literal["top", "middle", "bottom"]
            | VAlign
            | tuple[Literal["relative", "fixed top", "fixed bottom", WHSettings.RELATIVE], int]
        ),
        height: Literal["pack", WHSettings.PACK] | int | tuple[Literal["relative", WHSettings.RELATIVE], int] | None,
        min_width: int | None = None,
        min_height: int | None = None,
        left: int = 0,
        right: int = 0,
        top: int = 0,
        bottom: int = 0,
        *,
        shrink_to_fit: bool = False,
    ) -> None:
        """Build the widget overlaying *top_w* on *bottom_w*.

        :param top_w: a flow, box or fixed widget to overlay "on top".
        :param bottom_w: a box widget to appear "below" previous widget.
        :param align: alignment, one of ``'left'``, ``'center'``, ``'right'`` or
            (``'relative'``, *percentage* 0=left 100=right)
        :param width: width type, one of:

            ``'pack'``
              if *top_w* is a fixed widget
            *given width*
              integer number of columns wide
            (``'relative'``, *percentage of total width*)
              make *top_w* width related to container width
        :param valign: alignment mode, one of ``'top'``, ``'middle'``, ``'bottom'`` or
            (``'relative'``, *percentage* 0=top 100=bottom)
        :param height: one of:

            ``'pack'``
              if *top_w* is a flow or fixed widget
            *given height*
              integer number of rows high
            (``'relative'``, *percentage of total height*)
              make *top_w* height related to container height
        :param min_width: the minimum number of columns for *top_w* when width is not fixed.
        :param min_height: minimum number of rows for *top_w* when height is not fixed.
        :param left: a fixed number of columns to add on the left.
        :param right: a fixed number of columns to add on the right.
        :param top: a fixed number of rows to add on the top.
        :param bottom: a fixed number of rows to add on the bottom.
        :param shrink_to_fit: with a ``'pack'`` height, render a *top_w* taller than the rows available as a box at
            those rows, instead of cutting it off at the bottom.
            It applies only to a *top_w* that also supports ``'box'``, such as a :class:`LineBox` around a
            :class:`Table`.
            It has no effect for other heights or for a ``'pack'`` width.

        Overlay widgets behave similarly to :class:`Padding` and :class:`Filler`
        widgets when determining the size and position of *top_w*. *bottom_w* is
        always rendered the full size available "below" *top_w*.

        .. deprecated:: 2.4.0
            Passing a *top_w* or *bottom_w* that does not implement the Widget API is deprecated.
            Support will be removed in version 7.0.
        """
        super().__init__()

        self.top_w = top_w
        self.bottom_w = bottom_w
        self.shrink_to_fit = shrink_to_fit

        self.set_overlay_parameters(align, width, valign, height, min_width, min_height, left, right, top, bottom)

        _check_widget_subclass(top_w)
        _check_widget_subclass(bottom_w)

    @property
    def top_w(self) -> TopWidget:
        """Widget overlaid "on top" of `bottom_w`."""
        return self._top_w

    @top_w.setter
    def top_w(self, widget: TopWidget) -> None:
        """Replace the widget overlaid "on top" and invalidate the canvas rendered from the old one.

        Without the invalidation :class:`CanvasCache` keeps serving the canvas of the previous
        widget - together with every parent canvas built from it - so the replacement stays
        invisible until something else invalidates the overlay.
        """
        self._top_w = widget
        self._invalidate()

    @property
    def bottom_w(self) -> BottomWidget:
        """Widget appearing "below" `top_w`."""
        return self._bottom_w

    @bottom_w.setter
    def bottom_w(self, widget: BottomWidget) -> None:
        """Replace the widget appearing "below" and invalidate the canvas rendered from the old one.

        The counterpart of the `top_w` setter, and invalidating for the same reason: a plain
        assignment would leave :class:`CanvasCache` serving the canvas of the previous widget.
        """
        self._bottom_w = widget
        self._invalidate()

    def sizing(self) -> frozenset[Sizing]:
        """Actual widget sizing.

        :returns: Sizing information depends on the top widget sizing and sizing parameters.

        Rules:
        * BOX sizing is always supported provided by the bottom widget
        * FLOW sizing is supported if top widget has:
        * * PACK height type and FLOW supported by the TOP widget
        * * BOX supported by TOP widget AND height amount AND height type GIVEN of min_height
        * FIXED sizing is supported if top widget has:
        * * PACK width type and FIXED supported by the TOP widget
        * * width amount and GIVEN width or min_width AND:
        * * * FLOW supported by the TOP widget AND PACK height type
        * * * BOX supported by the TOP widget AND height_amount and GIVEN height or min height

        :warns OverlayWarning: the top widget does not support the sizing its width or height type needs.
        """
        sizing = {Sizing.BOX}
        top_sizing = self.top_w.sizing()
        if self.width_type == WHSettings.PACK:
            if Sizing.FIXED in top_sizing:
                sizing.add(Sizing.FIXED)
            else:
                warnings.warn(
                    f"Top widget {self.top_w} should support sizing {Sizing.FIXED.upper()} "
                    f"for width type {WHSettings.PACK.upper()}",
                    OverlayWarning,
                    stacklevel=3,
                )

        elif self.height_type == WHSettings.PACK:
            if Sizing.FLOW in top_sizing:
                sizing.add(Sizing.FLOW)

                if self.width_amount and (self.width_type == WHSettings.GIVEN or self.min_width):
                    sizing.add(Sizing.FIXED)
            else:
                warnings.warn(
                    f"Top widget {self.top_w} should support sizing {Sizing.FLOW.upper()} "
                    f"for height type {self.height_type.upper()}",
                    OverlayWarning,
                    stacklevel=3,
                )

        elif self.height_amount and (self.height_type == WHSettings.GIVEN or self.min_height):
            if Sizing.BOX in top_sizing:
                sizing.add(Sizing.FLOW)
                if self.width_amount and (self.width_type == WHSettings.GIVEN or self.min_width):
                    sizing.add(Sizing.FIXED)
            else:
                warnings.warn(
                    f"Top widget {self.top_w} should support sizing {Sizing.BOX.upper()} "
                    f"for height type {self.height_type.upper()}",
                    OverlayWarning,
                    stacklevel=3,
                )

        return frozenset(sizing)

    def pack(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int] = (),
        focus: bool = False,
    ) -> tuple[int, int]:
        """
        Return the size the widget would render as, for FIXED sizing.

        :raises OverlayError: a FIXED render is requested but the overlay parameters do not resolve to a fixed size.
        """
        if size:
            return super().pack(size, focus)

        extra_cols = self.left + self.right
        extra_rows = self.top + self.bottom

        if self.width_type == WHSettings.PACK:
            cols, rows = self.top_w.pack((), focus)
            return cols + extra_cols, rows + extra_rows

        if not self.width_amount:
            raise OverlayError(
                f"Requested FIXED render for {self.top_w} with "
                f"width_type={self.width_type.upper()}, "
                f"width_amount={self.width_amount!r}, "
                f"height_type={self.height_type.upper()}, "
                f"height_amount={self.height_amount!r}"
                f"min_width={self.min_width!r}, "
                f"min_height={self.min_height!r}"
            )

        if self.width_type == WHSettings.GIVEN:
            w_cols = self.width_amount
            cols = w_cols + extra_cols
        elif self.width_type == WHSettings.RELATIVE and self.min_width:
            w_cols = self.min_width
            cols = int(w_cols * 100 / self.width_amount + 0.5)
        else:
            raise OverlayError(
                f"Requested FIXED render for {self.top_w} with "
                f"width_type={self.width_type.upper()}, "
                f"width_amount={self.width_amount!r}, "
                f"height_type={self.height_type.upper()}, "
                f"height_amount={self.height_amount!r}"
                f"min_width={self.min_width!r}, "
                f"min_height={self.min_height!r}"
            )

        if self.height_type == WHSettings.PACK:
            return cols, typing.cast("AbstractFlowWidget", self.top_w).rows((w_cols,), focus) + extra_rows

        if not self.height_amount:
            raise OverlayError(
                f"Requested FIXED render for {self.top_w} with "
                f"width_type={self.width_type.upper()}, "
                f"width_amount={self.width_amount!r}, "
                f"height_type={self.height_type.upper()}, "
                f"height_amount={self.height_amount!r}"
                f"min_width={self.min_width!r}, "
                f"min_height={self.min_height!r}"
            )

        if self.height_type == WHSettings.GIVEN:
            return cols, self.height_amount + extra_rows

        if self.height_type == WHSettings.RELATIVE and self.min_height:
            return cols, int(self.min_height * 100 / self.height_amount + 0.5)

        raise OverlayError(
            f"Requested FIXED render for {self.top_w} with "
            f"width_type={self.width_type.upper()}, "
            f"width_amount={self.width_amount!r}, "
            f"height_type={self.height_type.upper()}, "
            f"height_amount={self.height_amount!r}"
            f"min_width={self.min_width!r}, "
            f"min_height={self.min_height!r}"
        )

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Widget rows amount for FLOW sizing.

        :raises OverlayError: the overlay parameters do not resolve to a row count for the given size.
        """
        extra_height = self.top + self.bottom

        if self.height_type == WHSettings.GIVEN:
            return typing.cast("int", self.height_amount) + extra_height
        if self.height_type == WHSettings.RELATIVE and self.min_height:
            return int(self.min_height * 100 / typing.cast("int", self.height_amount) + 0.5)

        if self.height_type == WHSettings.PACK and (
            self.width_type == WHSettings.RELATIVE or (self.width_type == WHSettings.GIVEN and self.width_amount)
        ):
            left, right = self._left_right_padding(size[0])
            return typing.cast("AbstractFlowWidget", self.top_w).rows((size[0] - left - right,), focus) + extra_height

        raise OverlayError(
            f"Requested rows for {self.top_w} with size {size!r}"
            f"width_type={self.width_type.upper()}, "
            f"width_amount={self.width_amount!r}, "
            f"height_type={self.height_type.upper()}, "
            f"height_amount={self.height_amount!r}"
            f"min_width={self.min_width!r}, "
            f"min_height={self.min_height!r}"
        )

    def _repr_attrs(self) -> dict[str, typing.Any]:
        attrs = {
            **super()._repr_attrs(),
            "top_w": self.top_w,
            "bottom_w": self.bottom_w,
            "align": self.align,
            "width": self.width,
            "valign": self.valign,
            "height": self.height,
            "min_width": self.min_width,
            "min_height": self.min_height,
            "left": self.left,
            "right": self.right,
            "top": self.top,
            "bottom": self.bottom,
            "shrink_to_fit": self.shrink_to_fit,
        }
        return remove_defaults(attrs, Overlay.__init__)

    def __rich_repr__(self) -> Iterator[tuple[str | None, typing.Any] | typing.Any]:
        """Yield this widget's constructor arguments for `rich`'s repr protocol.

        Each is a `(name, value)` pair, or `(name, value, default)` for one shown only when it is not the default.
        """
        yield "top", self.top_w
        yield "bottom", self.bottom_w
        yield "align", self.align
        yield "width", self.width
        yield "valign", self.valign
        yield "height", self.height
        yield "min_width", self.min_width
        yield "min_height", self.min_height
        yield "left", self.left
        yield "right", self.right
        yield "top", self.top
        yield "bottom", self.bottom
        yield "shrink_to_fit", self.shrink_to_fit, False

    @property
    def align(self) -> Align | tuple[Literal[WHSettings.RELATIVE], int]:
        """Return the simplified horizontal alignment of the top widget."""
        return simplify_align(self.align_type, self.align_amount)

    @property
    def width(
        self,
    ) -> (
        Literal[WHSettings.CLIP, WHSettings.PACK]
        | int
        | tuple[Literal[WHSettings.RELATIVE], int]
        | tuple[Literal[WHSettings.WEIGHT], int | float]
    ):
        """Return the simplified width of the top widget."""
        return simplify_width(self.width_type, self.width_amount)

    @property
    def valign(self) -> VAlign | tuple[Literal[WHSettings.RELATIVE], int]:
        """Return the simplified vertical alignment of the top widget."""
        return simplify_valign(self.valign_type, self.valign_amount)

    @property
    def height(
        self,
    ) -> (
        int
        | Literal[WHSettings.FLOW, WHSettings.PACK]
        | tuple[Literal[WHSettings.RELATIVE], int]
        | tuple[Literal[WHSettings.WEIGHT], int | float]
    ):
        """Return the simplified height of the top widget."""
        return simplify_height(self.height_type, self.height_amount)

    @staticmethod
    def options(
        align_type: Literal["left", "center", "right", "relative", WHSettings.RELATIVE] | Align,
        align_amount: int | None,
        width_type: Literal["clip", "pack", "relative", "given"] | WHSettings,
        width_amount: int | None,
        valign_type: Literal["top", "middle", "bottom", "relative", WHSettings.RELATIVE] | VAlign,
        valign_amount: int | None,
        height_type: Literal["flow", "pack", "relative", "given"] | WHSettings,
        height_amount: int | None,
        min_width: int | None = None,
        min_height: int | None = None,
        left: int = 0,
        right: int = 0,
        top: int = 0,
        bottom: int = 0,
    ) -> OverlayOptions:
        """
        Return a new options tuple for use in this Overlay's .contents mapping.

        This is the common container API to create options for replacing the
        top widget of this Overlay.  It is provided for completeness
        but is not necessarily the easiest way to change the overlay parameters.
        See also :meth:`.set_overlay_parameters`

        :raises ValueError: *align* or *valign* names an unknown alignment type.
        """
        if align_type in {Align.LEFT, Align.CENTER, Align.RIGHT}:
            align: Align | Literal[WHSettings.RELATIVE] = Align(align_type)
        elif align_type == WHSettings.RELATIVE:
            align = WHSettings.RELATIVE
        else:
            raise ValueError(f"Unknown alignment type {align_type!r}")

        if valign_type in {VAlign.TOP, VAlign.MIDDLE, VAlign.BOTTOM}:
            valign: VAlign | Literal[WHSettings.RELATIVE] = VAlign(valign_type)
        elif valign_type == WHSettings.RELATIVE:
            valign = WHSettings.RELATIVE
        else:
            raise ValueError(f"Unknown vertical alignment type {valign_type!r}")

        return OverlayOptions(
            align,
            align_amount,
            WHSettings(width_type),
            width_amount,
            min_width,
            left,
            right,
            valign,
            valign_amount,
            WHSettings(height_type),
            height_amount,
            min_height,
            top,
            bottom,
        )

    def set_overlay_parameters(
        self,
        align: (
            Literal["left", "center", "right"]
            | Align
            | tuple[Literal["relative", "fixed left", "fixed right", WHSettings.RELATIVE], int]
        ),
        width: (
            Literal["pack", WHSettings.PACK]
            | int
            | tuple[Literal["relative", "fixed left", "fixed right", WHSettings.RELATIVE], int]
            | None
        ),
        valign: (
            Literal["top", "middle", "bottom"]
            | VAlign
            | tuple[Literal["relative", "fixed top", "fixed bottom", WHSettings.RELATIVE], int]
        ),
        height: (
            Literal["pack", WHSettings.PACK]
            | int
            | tuple[Literal["relative", "fixed top", "fixed bottom", WHSettings.RELATIVE], int]
            | None
        ),
        min_width: int | None = None,
        min_height: int | None = None,
        left: int = 0,
        right: int = 0,
        top: int = 0,
        bottom: int = 0,
    ) -> None:
        """
        Adjust the overlay size and position parameters.

        See :class:`__init__() <Overlay>` for a description of the parameters.

        :raises OverlayError: *valign* is not a vertical alignment value.
        """
        # convert obsolete parameters 'fixed ...':
        normalized_align: Align | tuple[Literal["relative", WHSettings.RELATIVE], int]
        if isinstance(align, tuple):
            if align[0] == "fixed left":
                left = align[1]
                normalized_align = Align.LEFT
            elif align[0] == "fixed right":
                right = align[1]
                normalized_align = Align.RIGHT
            else:
                # 'fixed left'/'fixed right' handled above, so only the relative form remains.
                normalized_align = typing.cast("tuple[Literal['relative', WHSettings.RELATIVE], int]", align)
        else:
            normalized_align = Align(align)  # pylint: disable=redefined-variable-type  # declared union type

        normalized_width: int | Literal["pack", WHSettings.PACK] | tuple[Literal["relative", WHSettings.RELATIVE], int]
        if isinstance(width, tuple) and width[0] in {"fixed left", "fixed right"}:
            if width[0] == "fixed left":
                left = width[1]
            else:
                right = width[1]
            normalized_width = RELATIVE_100

        elif isinstance(width, tuple):
            # 'fixed left'/'fixed right' handled above, so only the relative form remains.
            normalized_width = typing.cast("tuple[Literal['relative', WHSettings.RELATIVE], int]", width)

        elif width is None:  # more obsolete values accepted
            normalized_width = WHSettings.PACK

        else:
            normalized_width = width

        normalized_valign: VAlign | tuple[Literal["relative", WHSettings.RELATIVE], int]
        if isinstance(valign, tuple):
            if valign[0] == "fixed top":
                top = valign[1]
                normalized_valign = VAlign.TOP
            elif valign[0] == "fixed bottom":
                bottom = valign[1]
                normalized_valign = VAlign.BOTTOM
            else:
                # 'fixed top'/'fixed bottom' handled above, so only the relative form remains.
                normalized_valign = typing.cast("tuple[Literal['relative', WHSettings.RELATIVE], int]", valign)

        elif not isinstance(valign, (VAlign, str)):
            raise OverlayError(f"invalid valign: {valign!r}")

        else:
            normalized_valign = VAlign(valign)  # pylint: disable=redefined-variable-type  # declared union type

        normalized_height: int | Literal["pack", WHSettings.PACK] | tuple[Literal["relative", WHSettings.RELATIVE], int]
        if isinstance(height, tuple) and height[0] in {"fixed top", "fixed bottom"}:
            if height[0] == "fixed bottom":
                bottom = height[1]
            else:
                top = height[1]
            normalized_height = RELATIVE_100

        elif isinstance(height, tuple):
            # 'fixed top'/'fixed bottom' handled above, so only the relative form remains.
            normalized_height = typing.cast("tuple[Literal['relative', WHSettings.RELATIVE], int]", height)

        elif height is None:  # more obsolete values accepted
            normalized_height = WHSettings.PACK

        else:
            normalized_height = height

        align_type, align_amount = normalize_align(normalized_align, OverlayError)
        width_type, width_amount = normalize_width(normalized_width, OverlayError)
        valign_type, valign_amount = normalize_valign(normalized_valign, OverlayError)
        height_type, height_amount = normalize_height(normalized_height, OverlayError)

        if height_type in {WHSettings.GIVEN, WHSettings.PACK}:
            min_height = None

        # use container API to set the parameters
        self.contents[1] = (
            self.top_w,
            self.options(
                align_type,
                align_amount,
                width_type,
                width_amount,
                valign_type,
                valign_amount,
                height_type,
                height_amount,
                min_width,
                min_height,
                left,
                right,
                top,
                bottom,
            ),
        )

    def selectable(self) -> bool:
        """Return selectable from top_w."""
        return self.top_w.selectable()

    def keypress(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        key: str,
    ) -> str | None:
        """Pass keypress to top_w.

        A ``menu`` command key the top widget returns is sent as ``"menu"``.

        :returns: ``None`` when the top widget or a ``"menu"`` handler handled the key,
            otherwise the key the top widget returned.
        """
        real_size = self.pack(size, True)
        unhandled = self.top_w.keypress(
            self.top_w_size(real_size, *self.calculate_padding_filler(real_size, True)),
            key,
        )
        if (
            unhandled is not None
            and self._command_map[unhandled] == Command.MENU
            and signals.emit_signal(self, "menu", self)
        ):
            return None
        return unhandled

    @property
    def focus(self) -> TopWidget:
        """Return the top widget, which always has the focus."""
        return self.top_w

    @property
    def focus_position(self) -> Literal[1]:
        """Return the top widget position (currently always 1)."""
        return 1

    @focus_position.setter  # type: ignore[override]
    def focus_position(self, position: Literal[1]) -> None:
        """
        Set the widget in focus.  Currently only position 1 is accepted.

        :param position: index of child widget to be made focus
        :raises IndexError: *position* is not ``1``.
        """
        if position != 1:
            raise IndexError(f"Overlay widget focus_position currently must always be set to 1, not {position}")

    @property
    def contents(self) -> MutableSequence[OverlayContentsItem[TopWidget, BottomWidget]]:
        """A list-like object holding the overlay's widgets and their options.

        It is similar to::

            [(bottom_w, bottom_options)),
             (top_w, top_options)]

        This object may be used to read or update top and bottom widgets and
        top widgets's options, but no widgets may be added or removed.

        `top_options` takes the form
        `(align_type, align_amount, width_type, width_amount, min_width, left,
        right, valign_type, valign_amount, height_type, height_amount,
        min_height, top, bottom)`

        bottom_options is always
        `('left', None, 'relative', 100, None, 0, 0,
        'top', None, 'relative', 100, None, 0, 0)`
        which means that bottom widget always covers the full area of the Overlay.
        writing a different value for `bottom_options` raises an
        :exc:`OverlayError`.
        """
        return _OverlayContents(self)

    @contents.setter
    def contents(self, new_contents: Sequence[OverlayContentsItem[TopWidget, BottomWidget]]) -> None:
        """
        Replace both children of this Overlay at once.

        :raises ValueError: *new_contents* does not hold exactly two items.
        """
        if len(new_contents) != 2:
            raise ValueError("Contents length for overlay should be only 2")
        self.contents[0] = new_contents[0]
        self.contents[1] = new_contents[1]

    def _contents__getitem__(
        self,
        index: Literal[0, 1],
    ) -> tuple[TopWidget | BottomWidget, OverlayOptions]:
        """
        Return the ``(widget, options)`` pair at *index*, for the container contents protocol.

        :raises IndexError: *index* is neither ``0`` nor ``1``.
        """
        if index == 0:
            return (self.bottom_w, self._DEFAULT_BOTTOM_OPTIONS)

        if index == 1:
            return (
                self.top_w,
                OverlayOptions(
                    self.align_type,
                    self.align_amount,
                    self.width_type,
                    self.width_amount,
                    self.min_width,
                    self.left,
                    self.right,
                    self.valign_type,
                    self.valign_amount,
                    self.height_type,
                    self.height_amount,
                    self.min_height,
                    self.top,
                    self.bottom,
                ),
            )
        raise IndexError(f"Overlay.contents has no position {index!r}")

    @typing.overload
    def _contents__setitem__(
        self,
        index: Literal[0],
        value: tuple[BottomWidget, OverlayOptions],
    ) -> None: ...

    @typing.overload
    def _contents__setitem__(
        self,
        index: Literal[1],
        value: tuple[TopWidget, OverlayOptions],
    ) -> None: ...

    def _contents__setitem__(
        self,
        index: Literal[0, 1],
        value: tuple[TopWidget | BottomWidget, OverlayOptions],
    ) -> None:
        """
        Replace the ``(widget, options)`` pair at *index*, for the container contents protocol.

        :raises OverlayError: *value* is not a ``(widget, options)`` pair, or the options are not valid for that
            position.
        :raises IndexError: *index* is neither ``0`` nor ``1``.
        """
        try:
            value_w, value_options = value
        except (ValueError, TypeError) as exc:
            raise OverlayError(f"added content invalid: {value!r}").with_traceback(exc.__traceback__) from exc
        if index == 0:
            if value_options != self._DEFAULT_BOTTOM_OPTIONS:
                raise OverlayError(f"bottom_options must be set to {self._DEFAULT_BOTTOM_OPTIONS!r}")
            self.bottom_w = value_w  # type: ignore[assignment]
        elif index == 1:
            try:
                (
                    align_type,
                    align_amount,
                    width_type,
                    width_amount,
                    min_width,
                    left,
                    right,
                    valign_type,
                    valign_amount,
                    height_type,
                    height_amount,
                    min_height,
                    top,
                    bottom,
                ) = value_options
            except (ValueError, TypeError) as exc:
                raise OverlayError(f"top_options is invalid: {value_options!r}").with_traceback(
                    exc.__traceback__
                ) from exc
            if WHSettings(width_type) not in {WHSettings.PACK, WHSettings.GIVEN, WHSettings.RELATIVE}:
                raise OverlayError(f"Overlay does not support width type {width_type!r}")
            if WHSettings(height_type) not in {WHSettings.PACK, WHSettings.GIVEN, WHSettings.RELATIVE}:
                raise OverlayError(f"Overlay does not support height type {height_type!r}")
            # normalize first, this is where errors are raised
            align_type, align_amount = normalize_align(simplify_align(align_type, align_amount), OverlayError)
            width_type, width_amount = normalize_width(
                simplify_width(width_type, width_amount),  # type: ignore[call-overload]  # broad WHSettings
                OverlayError,
            )
            valign_type, valign_amount = normalize_valign(simplify_valign(valign_type, valign_amount), OverlayError)
            height_type, height_amount = normalize_height(
                simplify_height(height_type, height_amount),  # type: ignore[call-overload]  # broad WHSettings
                OverlayError,
            )
            self.align_type = align_type
            self.align_amount = align_amount
            self.width_type = typing.cast(
                "Literal[WHSettings.PACK, WHSettings.GIVEN, WHSettings.RELATIVE]",
                width_type,
            )
            self.width_amount = width_amount
            self.valign_type = valign_type
            self.valign_amount = valign_amount
            self.height_type = height_type
            self.height_amount = height_amount
            self.left = left
            self.right = right
            self.top = top
            self.bottom = bottom
            self.min_width = min_width
            self.min_height = min_height
            self.top_w = value_w  # type: ignore[assignment]
        else:
            raise IndexError(f"Overlay.contents has no position {index!r}")
        self._invalidate()

    def get_cursor_coords(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
    ) -> tuple[int, int] | None:
        """Return cursor coords from top_w, if any."""
        if not hasattr(self.top_w, "get_cursor_coords"):
            return None
        real_size = self.pack(size, True)
        maxrow = real_size[1]
        left, right, top, bottom = self.calculate_padding_filler(real_size, True)
        top_w_size = self.top_w_size(real_size, left, right, top, bottom)
        coords: tuple[int, int] | None = self.top_w.get_cursor_coords(top_w_size)
        if coords is None:
            return None
        x, y = coords
        if len(top_w_size) == 2:
            y = min(y, top_w_size[1] - 1)
        if not 0 <= y + top < maxrow:  # clipped off, as on the canvas
            return None
        return x + left, y + top

    def calculate_padding_filler(
        self,
        size: tuple[int, int],
        focus: bool,
    ) -> tuple[int, int, int, int]:
        """Return (padding left, right, filler top, bottom).

        With :attr:`shrink_to_fit`, a ``'pack'`` height taller than the rows available is cut down to those rows.

        :raises OverlayError: the top widget is FIXED but reports no height.
        """
        (maxcol, maxrow) = size
        height = None
        if self.width_type == WHSettings.PACK:
            width, height = self.top_w.pack((), focus=focus)
            if not height:
                raise OverlayError("fixed widget must have a height")
            left, right = calculate_left_right_padding(
                maxcol,
                self.align_type,
                self.align_amount,
                WHSettings.CLIP,
                width,
                None,
                self.left,
                self.right,
            )
        else:
            left, right = self._left_right_padding(maxcol)

        if height:
            # top_w is a fixed widget
            top, bottom = calculate_top_bottom_filler(
                maxrow,
                self.valign_type,
                self.valign_amount,
                WHSettings.GIVEN,
                height,
                None,
                self.top,
                self.bottom,
            )
            if maxrow - top - bottom < height:
                bottom = maxrow - top - height
        elif self.height_type == WHSettings.PACK:
            # top_w is a flow widget: it will be rendered at the width left over by the horizontal padding,
            # so the row count has to be measured at that width and not at the full width of the overlay.
            height = typing.cast("AbstractFlowWidget", self.top_w).rows((maxcol - left - right,), focus=focus)
            if self.shrink_to_fit and Sizing.BOX in self.top_w.sizing():
                # A negative margin gives no extra rows: the fillers are never below zero for a capped height.
                height = min(height, max(0, maxrow - max(self.top, 0) - max(self.bottom, 0)))
            top, bottom = self._flow_top_bottom_filler(maxrow, height)
        else:
            top, bottom = calculate_top_bottom_filler(
                maxrow,
                self.valign_type,
                self.valign_amount,
                self.height_type,
                typing.cast("int", self.height_amount),
                self.min_height,
                self.top,
                self.bottom,
            )
        return left, right, top, bottom

    def _left_right_padding(self, maxcol: int) -> tuple[int, int]:
        """Return (padding left, right) for a top widget that is not FIXED."""
        return calculate_left_right_padding(
            maxcol,
            self.align_type,
            self.align_amount,
            typing.cast("Literal[WHSettings.GIVEN, WHSettings.RELATIVE]", self.width_type),
            typing.cast("int", self.width_amount),
            self.min_width,
            self.left,
            self.right,
        )

    def _flow_top_bottom_filler(self, maxrow: int, height: int) -> tuple[int, int]:
        """Return (filler top, bottom) for a flow top widget of *height* rows.

        A top widget taller than *maxrow* gets a negative bottom filler, so its last rows are clipped.
        """
        top, bottom = calculate_top_bottom_filler(
            maxrow,
            self.valign_type,
            self.valign_amount,
            WHSettings.GIVEN,
            height,
            None,
            self.top,
            self.bottom,
        )
        if height > maxrow:
            bottom = maxrow - height
        return top, bottom

    def top_w_size(
        self,
        size: tuple[int, int],
        left: int,
        right: int,
        top: int,
        bottom: int,
    ) -> tuple[()] | tuple[int] | tuple[int, int]:
        """Return the size to pass to top_w.

        A ``'pack'`` height gives a flow size.
        With :attr:`shrink_to_fit` it gives a box size of the rows between the fillers instead,
        when the top widget is taller than those rows in or out of focus.
        """
        if self.width_type == WHSettings.PACK:
            # top_w is a fixed widget
            return ()
        maxcol, maxrow = size
        cols = maxcol - left - right
        if self.height_type == WHSettings.PACK:
            available = max(0, maxrow - top - bottom)
            top_w = typing.cast("AbstractFlowWidget", self.top_w)
            # Both focus states: a box canvas has the rows it is given, so it matches the fillers of either one.
            if (
                self.shrink_to_fit
                and Sizing.BOX in top_w.sizing()
                and any(top_w.rows((cols,), focus) > available for focus in (False, True))
            ):
                return (cols, available)
            return (cols,)
        return (cols, maxrow - top - bottom)

    def render(self, size: tuple[()] | tuple[int] | tuple[int, int], focus: bool = False) -> CompositeCanvas:
        """Render top_w overlayed on bottom_w.

        The layout comes from :meth:`calculate_padding_filler` and :meth:`top_w_size`, overrides included.
        """
        real_size = self.pack(size, focus)
        cls = type(self)
        default_layout = (
            cls.calculate_padding_filler is Overlay.calculate_padding_filler and cls.top_w_size is Overlay.top_w_size
        )

        if (
            self.height_type == WHSettings.PACK
            and self.width_type != WHSettings.PACK
            and default_layout
            and not self.shrink_to_fit
            and Sizing.FLOW in self.top_w.sizing()
        ):
            # The height is read from the rendered canvas, since top_w.rows() would lay top_w out a second time
            # whenever its canvas is not cached.
            # A top_w that is not FLOW takes the other path, where its rows() call fails as it always has.
            maxcol, maxrow = real_size
            left, right = self._left_right_padding(maxcol)
            bottom_c = self.bottom_w.render(real_size)
            if not bottom_c.cols() or not bottom_c.rows():
                return CompositeCanvas(bottom_c)
            top_c = self.top_w.render((maxcol - left - right,), focus)
            top, bottom = self._flow_top_bottom_filler(maxrow, top_c.rows())
        else:
            left, right, top, bottom = self.calculate_padding_filler(real_size, focus)
            bottom_c = self.bottom_w.render(real_size)
            if not bottom_c.cols() or not bottom_c.rows():
                return CompositeCanvas(bottom_c)
            top_c = self.top_w.render(self.top_w_size(real_size, left, right, top, bottom), focus)

        top_c = CompositeCanvas(top_c)
        if left < 0 or right < 0:
            top_c.pad_trim_left_right(min(0, left), min(0, right))
        if top < 0 or bottom < 0:
            top_c.pad_trim_top_bottom(min(0, top), min(0, bottom))

        # Negative padding clips top_w instead of shifting it: the trimming above already removed the hidden part,
        # so what is left starts at the edge of the area available for the overlay.
        return CanvasOverlay(top_c, bottom_c, max(left, 0), max(top, 0))

    def mouse_event(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Pass event to top_w.

        A press of mouse button 1, 2 or 3 outside top_w is sent as ``"click outside"``.
        Any other event outside top_w is ignored.

        :returns: whether top_w or a ``"click outside"`` handler handled the event.
        """
        real_size = self.pack(size, focus)

        left, right, top, bottom = self.calculate_padding_filler(real_size, focus)
        maxcol, maxrow = real_size
        if col < left or col >= maxcol - right or row < top or row >= maxrow - bottom:
            return (
                button in {MouseButton.LEFT, MouseButton.MIDDLE, MouseButton.RIGHT}
                and is_mouse_press(event)
                and signals.emit_signal(self, "click outside", self)
            )

        if not hasattr(self.top_w, "mouse_event"):
            return False

        return self.top_w.mouse_event(
            self.top_w_size(real_size, left, right, top, bottom),
            event,
            button,
            col - left,
            row - top,
            focus,
        )
