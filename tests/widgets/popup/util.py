from __future__ import annotations

import typing

import urwid


class AnchoredLauncher(urwid.PopUpLauncher[urwid.Text]):
    """A one-row launcher whose pop-up is anchored to it by default, so PopUpTarget keeps the pop-up off its row."""

    def __init__(
        self,
        pop_up_height: int | tuple[str, float] | str,
        *,
        pop_up_width: int | tuple[str, float] | str = 3,
        pop_up: urwid.Widget | None = None,
        anchor_height: int | None = 1,
        anchor_width: int | None = None,
        anchor_side: str | None = None,
        left: int | str = 0,
        top: int | str = 1,
        close_on_click_outside: bool = False,
        label: str = "L",
        on_anchor_side: typing.Callable[[str], None] | None = None,
        margin: tuple[int, int] | None = None,
    ) -> None:
        super().__init__(urwid.Text(label), close_on_click_outside=close_on_click_outside)
        self.margin = margin
        self.pop_up_height = pop_up_height
        self.pop_up_width = pop_up_width
        self.pop_up = pop_up
        self.anchor_height = anchor_height
        self.anchor_width = anchor_width
        self.anchor_side = anchor_side
        self.on_anchor_side = on_anchor_side
        self.left = left
        self.top = top

    def create_pop_up(self) -> urwid.Widget:
        return urwid.SolidFill("p") if self.pop_up is None else self.pop_up

    def get_pop_up_parameters(self) -> dict:
        parameters = {
            "left": self.left,
            "top": self.top,
            "overlay_width": self.pop_up_width,
            "overlay_height": self.pop_up_height,
        }
        if self.anchor_height is not None:
            parameters["anchor_height"] = self.anchor_height
        if self.anchor_width is not None:
            parameters["anchor_width"] = self.anchor_width
        if self.anchor_side is not None:
            parameters["anchor_side"] = self.anchor_side
        if self.on_anchor_side is not None:
            parameters["on_anchor_side"] = self.on_anchor_side
        if self.margin is not None:
            parameters["margin"] = self.margin
        return parameters
