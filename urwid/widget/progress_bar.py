"""ProgressBar: a flow widget that displays a completion percentage."""

from __future__ import annotations

import functools
import math
import typing

from urwid.str_util import calc_text_pos
from urwid.util import get_encoding_mode, rle_subseg

from .constants import BAR_SYMBOLS, Align, Sizing, WrapMode
from .text import Text
from .widget import Widget

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Hashable

    from urwid.canvas import TextCanvas


class ProgressBar(Widget):
    """Flow widget that displays a completion percentage as a bar of Unicode block characters."""

    _sizing = frozenset([Sizing.FLOW])

    # pyrefly: ignore[unsupported-operation]  # a str enum member is a str
    eighths = BAR_SYMBOLS.HORISONTAL[:8]  # Full width line is made by style

    text_align = Align.CENTER

    def __init__(
        self,
        normal: Hashable,
        complete: Hashable,
        current: float = 0,
        done: int = 100,
        satt: Hashable = None,
    ) -> None:
        """Build the progress bar with the given display attributes and range.

        :param normal: display attribute for incomplete part of progress bar
        :param complete: display attribute for complete part of progress bar
        :param current: current progress
        :param done: progress amount at 100%
        :param satt: display attribute for smoothed part of bar where the
                     foreground of satt corresponds to the complete part and the
                     background corresponds to the normal part.
                     Smoothing requires UTF-8 encoding. If satt is ``None`` then no smoothing will be done.

        >>> from urwid import LineBox
        >>> pb = ProgressBar("a", "b")
        >>> pb
        <ProgressBar flow widget>
        >>> print(pb.get_text())
        0 %
        >>> pb.set_completion(34.42)
        >>> print(pb.get_text())
        34 %
        >>> class CustomProgressBar(ProgressBar):
        ...     def get_text(self):
        ...         return "Foobar"
        >>> cpb = CustomProgressBar("a", "b")
        >>> print(cpb.get_text())
        Foobar
        >>> for x in range(101):
        ...     cpb.set_completion(x)
        ...     s = cpb.render((10,))
        >>> cpb2 = CustomProgressBar("a", "b", satt="c")
        >>> for x in range(101):
        ...     cpb2.set_completion(x)
        ...     s = cpb2.render((10,))
        >>> pb = ProgressBar("a", "b", satt="c")
        >>> pb.set_completion(34.56)
        >>> print(LineBox(pb).render((20,)))
        ┌──────────────────┐
        │      ▏34 %       │
        └──────────────────┘
        """
        super().__init__()
        self._normal = normal
        self._complete = complete
        self._current = current
        self._done = done
        self._satt = satt
        # The label widget is built on first render rather than here, so that an unsupported
        # `text_align` keeps raising from `render` as it did when the widget was built per call.
        self._label: Text | None = None
        self._render_label: Callable[..., TextCanvas] | None = None

    def set_completion(self, current: float) -> None:
        """Set the current progress.

        A :class:`ProgressBar` is invalidated only when the value or its type changes.
        An instance of a subclass is invalidated on every call, since the subclass may draw from other state.

        :param current: current progress
        """
        self._set_attribute("_current", current)

    current = property(lambda self: self._current, set_completion)

    @property
    def done(self) -> int:
        """Return the progress amount that represents 100%."""
        return self._done

    @done.setter
    def done(self, done: int) -> None:
        """Set the progress amount that represents 100%.

        The bar is invalidated under the same rule as for :meth:`set_completion`.

        :param done: progress amount at 100%
        """
        self._set_attribute("_done", done)

    def _set_attribute(self, name: str, value: object) -> None:
        """Store ``value`` in the private attribute ``name`` and invalidate the bar.

        A :class:`ProgressBar` is not invalidated when the value and its type are unchanged.
        The type counts because equal values of different numeric types can round to different bar widths.
        An instance of a subclass is invalidated on every call, since the subclass may draw from other state.
        Such an instance may set a public attribute before :meth:`__init__` has stored the private one.
        """
        unchanged = (
            type(self) is ProgressBar  # pylint: disable=unidiomatic-typecheck  # subclasses are excluded on purpose
            and type(value) is type(getattr(self, name))
            and value == getattr(self, name)
        )
        setattr(self, name, value)
        if not unchanged:
            self._invalidate()

    @property
    def normal(self) -> Hashable:
        """Return the display attribute of the incomplete part of the bar."""
        return self._normal

    @normal.setter
    def normal(self, normal: Hashable) -> None:
        """Set the display attribute of the incomplete part of the bar."""
        self._set_attribute("_normal", normal)

    @property
    def complete(self) -> Hashable:
        """Return the display attribute of the complete part of the bar."""
        return self._complete

    @complete.setter
    def complete(self, complete: Hashable) -> None:
        """Set the display attribute of the complete part of the bar."""
        self._set_attribute("_complete", complete)

    @property
    def satt(self) -> Hashable:
        """Return the display attribute of the smoothed part of the bar, or ``None`` for no smoothing."""
        return self._satt

    @satt.setter
    def satt(self, satt: Hashable) -> None:
        """Set the display attribute of the smoothed part of the bar, or ``None`` for no smoothing."""
        self._set_attribute("_satt", satt)

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the number of rows the progress bar occupies, always 1."""
        return 1

    def _scaled_completion(self, scale: int) -> float:
        """Return the completed fraction of the bar multiplied by ``scale``, clamped to ``[0, scale]``.

        A ``done`` that is not positive, or a NaN result, counts as nothing completed.
        When ``current`` or ``done`` is too large for a float, the bar is complete if ``current`` exceeds ``done``.
        """
        completed: float = 0
        if self.done > 0:
            try:
                completed = self.current * scale / self.done
                # Scaling finite progress can overflow even while its fraction
                # is below one. Divide first only on that overflow path, so
                # ordinary values keep their existing rounding behavior.
                if math.isinf(completed) and 0 < self.current < self.done:
                    completed = (self.current / self.done) * scale
            except OverflowError:
                completed = scale if self.current > self.done else 0
        if math.isnan(completed):
            return 0
        return min(scale, max(0, completed))

    def get_text(self) -> str:
        """Return the progress bar percentage text.

        You can override this method to display custom text.
        """
        percent = int(self._scaled_completion(100))
        return f"{percent!s} %"

    def render(
        self,
        size: tuple[int],  # type: ignore[override]
        focus: bool = False,
    ) -> TextCanvas:
        """Render the progress bar."""
        # pylint: disable=protected-access
        (maxcol,) = size
        label, render_label = self._label, self._render_label
        if label is None or render_label is None:
            label = self._label = Text("", self.text_align, WrapMode.CLIP)
            # The label is rendered by `Text.render` without its cache wrapper, so the canvas is not finalized.
            # A canvas finalized for the label would make the bar's canvas depend on the label,
            # which is never cached, and `CanvasCache` would then store neither the bar nor any container holding it.
            render_label = self._render_label = functools.partial(
                Text.render.original_fn,  # type: ignore[attr-defined]  # pylint: disable=no-member
                label,
            )
        label.set_text(self.get_text())
        if label.align != self.text_align:
            label.set_align_mode(self.text_align)
        c = render_label((maxcol,))

        cf = self._scaled_completion(maxcol)
        completed_cols = int(cf)
        t = c._text[0]
        if t.isascii():
            completed_bytes = completed_cols
        else:
            completed_bytes, _ = calc_text_pos(t, 0, len(t), completed_cols)
        smoothing = 0
        if self.satt is not None and get_encoding_mode() == "utf8":
            smoothing = int((cf - completed_cols) * 8)
        if completed_bytes == smoothing == 0:
            c._attr = [[(self.normal, len(t))]]
        elif cf >= maxcol:
            c._attr = [[(self.complete, len(t))]]
        elif smoothing and completed_bytes < len(t) and t[completed_bytes] == 32:
            cenc = self.eighths[smoothing].encode("utf-8")
            c._text[0] = t[:completed_bytes] + cenc + t[completed_bytes + 1 :]
            a = []
            if completed_bytes > 0:
                a.append((self.complete, completed_bytes))
            a.append((self.satt, len(cenc)))
            if len(t) - completed_bytes - 1 > 0:
                a.append((self.normal, len(t) - completed_bytes - 1))
            c._attr = [a]
            c._cs = [
                [
                    *rle_subseg(c._cs[0], 0, completed_bytes),
                    (None, len(cenc)),
                    *rle_subseg(c._cs[0], completed_bytes + 1, len(t)),
                ]
            ]
        else:
            c._attr = [[(self.complete, completed_bytes), (self.normal, len(t) - completed_bytes)]]
        return c
