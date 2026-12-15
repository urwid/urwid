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


class _Track(typing.Protocol):
    """The thumb geometry of one axis of a scroll bar, in cells of the bar."""

    @property
    def track_start(self) -> int:
        """Cell of the bar at which the track starts, after the start marker."""
        ...

    @property
    def thumb_offset(self) -> int:
        """Trough cells of the track before the thumb."""
        ...

    @property
    def thumb_length(self) -> int:
        """Cells of the thumb."""
        ...

    @property
    def thumb_travel(self) -> int:
        """Track cells the thumb does not cover, which are the cells it can move by."""
        ...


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
    Events outside the widget never reach it.
    While a main loop runs, a release there still ends the press,
    through :meth:`MainLoop.subscribe_mouse_release <urwid.MainLoop.subscribe_mouse_release>`.
    Without a running loop, the next press starts over.
    """

    __slots__ = ("__weakref__", "grab", "last_cell", "on_bar", "on_marker", "press")

    def __init__(self) -> None:
        self.on_bar: bool | None = None  # None while no press is held
        self.on_marker = False
        self.press: object | None = None  # identifies the held press for the release callback
        # Set by thumb_target() on a press of the thumb or the track, and read while that press is held:
        self.grab = 0  # cells from the start of the thumb to the pressed cell
        self.last_cell = 0  # bar cell of the press, or of the last drag the thumb was moved for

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
        :param on_marker: the event is on a cell of the bar that never moves the thumb, such as an end marker.
        :returns: whether the event goes to the bar, whether to an end marker,
            and whether it was routed by its press: a drag or a release.
        """
        if button in _WHEEL_BUTTONS:
            return on_bar, False, False
        follows_press = False
        if is_mouse_press(event):
            self.on_bar, self.on_marker = on_bar, on_marker
            self.press = press = object()
            # urwid.event_loop imports urwid.widget, so it cannot be imported at module scope here
            from urwid.event_loop.main_loop import _get_running_loop_of_this_thread

            if (loop := _get_running_loop_of_this_thread()) is not None:
                loop.subscribe_mouse_release(self._end_press, press)
        elif "drag" in event or "release" in event:
            on_bar, on_marker, follows_press = bool(self.on_bar), self.on_marker, True
        else:
            on_marker = False
        if "release" in event:
            self.on_bar, self.on_marker, self.press = None, False, None
        return on_bar, on_marker, follows_press

    def _end_press(self, press: object, _key: tuple[str, int, int, int] | None) -> None:
        """End the press *press* names.

        The loop calls it once the drag of that press ends: by a release, by the next press of its button,
        or by a stop or a pause of the loop.
        A press this tracker saw the release of, or one a later press replaced, is left alone.
        """
        if press is self.press:
            self.on_bar, self.on_marker, self.press = None, False, None

    def thumb_target(self, event: str, cell: int, track: _Track) -> int | None:
        """Return the thumb offset to scroll to for a mouse event of button 1 at bar *cell*, or ``None`` for none.

        A press on the thumb records where in the thumb it was pressed and scrolls nothing.
        A press on the trough moves the thumb start to *cell*, as far as the track allows,
        and grabs the thumb where it is then under *cell*.
        A drag or a release puts the thumb so that the grabbed cell is at *cell*, as far as the track allows.
        It scrolls nothing at the cell of the last move, so a pointer that has not moved scrolls nothing,
        although the position drawn at a thumb cell does not map back to itself.
        It scrolls nothing either when the thumb would stay where it is drawn.

        :returns: an offset in the track, beyond the travel for a press past the end of it.
        """
        place = cell - track.track_start
        if is_mouse_press(event):
            self.last_cell = cell
            self.grab = place - track.thumb_offset
            if 0 <= self.grab < track.thumb_length:
                return None
            self.grab = place - min(place, track.thumb_travel)
            return place
        if cell == self.last_cell:
            return None
        self.last_cell = cell
        offset = min(max(place - self.grab, 0), track.thumb_travel)
        return None if offset == track.thumb_offset else offset
