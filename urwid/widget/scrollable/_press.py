# Copyright (C) 2024 Urwid developers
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
#
# Copyright (C) 2017-2024 rndusr (https://github.com/rndusr)
# Re-licensed from gpl-3.0 with author permission.
# Permission comment link: https://github.com/markqvist/NomadNet/pull/46#issuecomment-1892712616

"""Where the press of a scroll bar went, so that its drag and release follow it."""

from __future__ import annotations

import typing

from urwid.util import is_mouse_press

from ..constants import MouseButton

# Mouse wheel buttons, vertical and horizontal: they send no release, so they never start or follow a drag.
_WHEEL_BUTTONS: typing.Final = frozenset(
    (
        MouseButton.WHEEL_UP,
        MouseButton.WHEEL_DOWN,
        MouseButton.WHEEL_LEFT,
        MouseButton.WHEEL_RIGHT,
    )
)


class _PressTracker:
    """Track where the last unreleased press on a scroll bar widget went.

    It records whether the press went to the bar, and whether to an end marker of the bar.
    Events outside the widget never reach it, so a release there is not seen; the next press starts over.
    """

    __slots__ = ("__weakref__", "grab", "last_cell", "on_bar", "on_marker")

    def __init__(self) -> None:
        self.on_bar: bool | None = None  # None while no press is held
        self.on_marker = False
        # Set by the bar on a press of its thumb or its track, and read while that press is held:
        self.grab = 0  # cells from the start of the thumb to the pressed cell
        self.last_cell = 0  # bar cell of the press, or of the last drag the bar moved the thumb for

    def route(self, event: str, button: int, on_bar: bool, on_marker: bool) -> tuple[bool, bool, bool]:
        """Return where a mouse event goes, given where it is.

        A press goes where it is and is recorded.
        A drag or a release goes where its press went, and a release ends the press.
        A drag or a release whose press was not seen here goes off the bar.
        Wheel buttons send no release, so they are routed where they are and never end a press.
        A wheel event, and any event other than a press, a drag or a release, goes to no end marker.

        :param event: the mouse event name, such as ``'mouse press'``.
        :param button: the mouse button of the event.
        :param on_bar: the event is on the bar.
        :param on_marker: the event is on an end marker of the bar.
        :returns: whether the event goes to the bar, whether to an end marker,
            and whether it was routed by its press: a drag or a release.
        """
        if button in _WHEEL_BUTTONS:
            return on_bar, False, False
        follows_press = False
        if is_mouse_press(event):
            self.on_bar, self.on_marker = on_bar, on_marker
        elif "drag" in event or "release" in event:
            on_bar, on_marker, follows_press = bool(self.on_bar), self.on_marker, True
        else:
            on_marker = False
        if "release" in event:
            self.on_bar, self.on_marker = None, False
        return on_bar, on_marker, follows_press
