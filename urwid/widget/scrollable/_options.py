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

"""Scroll bar sides, and the options of a widget that builds its own :class:`ScrollBar` or horizontal bar."""

from __future__ import annotations

import typing

if typing.TYPE_CHECKING:
    from collections.abc import Hashable, Mapping
    from typing import Literal


# Scrollbar positions
SCROLLBAR_LEFT: typing.Final = "left"
SCROLLBAR_RIGHT: typing.Final = "right"


class _ScrollBarOptions(typing.TypedDict, total=False):
    """The :class:`ScrollBar` parameters, prefixed with ``scrollbar_``, of a widget that builds its own scroll bar.

    ``visible`` and ``delegate_selectable`` are left out:
    the widget decides when its scroll bar is drawn, and whether it is selectable.
    ``wheel_step`` is left out because these widgets wrap a :class:`ListBox`, which scrolls itself on the wheel.
    """

    scrollbar_thumb_char: str
    scrollbar_trough_char: str
    scrollbar_side: Literal["left", "right"]
    scrollbar_width: int
    scrollbar_scroll_by_focus: bool
    scrollbar_end_markers: tuple[str, str] | None
    scrollbar_attr: Hashable
    scrollbar_focus_attr: Hashable
    scrollbar_thumb_attr: Hashable
    scrollbar_thumb_focus_attr: Hashable
    scrollbar_marker_dim_attr: Hashable


_SCROLLBAR_OPTIONS: typing.Final = frozenset(_ScrollBarOptions.__optional_keys__)


def _scrollbar_arguments(owner: str, options: Mapping[str, typing.Any]) -> dict[str, typing.Any]:
    """Return the :class:`ScrollBar` keyword arguments of the ``scrollbar_`` keyword arguments `options`.

    :param owner: name of the class that took `options`, for the error message.
    :raises TypeError: a key of `options` is not a key of :class:`_ScrollBarOptions`.
    """
    arguments: dict[str, typing.Any] = {}
    for name, value in options.items():
        if name not in _SCROLLBAR_OPTIONS:
            raise TypeError(f"{owner}() got an unexpected keyword argument {name!r}")
        arguments[name.removeprefix("scrollbar_")] = value
    return arguments


class _HorizontalScrollBarOptions(typing.TypedDict, total=False):
    """The :class:`HorizontalScrollBar` parameters, prefixed with ``overflow_scrollbar_``, of a widget that builds one.

    ``visible`` and ``delegate_selectable`` are left out, as for :class:`_ScrollBarOptions`.
    """

    overflow_scrollbar_thumb_char: str
    overflow_scrollbar_trough_char: str
    overflow_scrollbar_side: Literal["top", "bottom"]
    overflow_scrollbar_end_markers: tuple[str, str] | None
    overflow_scrollbar_attr: Hashable
    overflow_scrollbar_focus_attr: Hashable
    overflow_scrollbar_thumb_attr: Hashable
    overflow_scrollbar_thumb_focus_attr: Hashable
    overflow_scrollbar_marker_dim_attr: Hashable


class _BothScrollBarOptions(_ScrollBarOptions, _HorizontalScrollBarOptions, total=False):
    """The options of a widget that builds a :class:`ScrollBar` and a :class:`HorizontalScrollBar`."""


_HORIZONTAL_SCROLLBAR_OPTIONS: typing.Final = frozenset(_HorizontalScrollBarOptions.__optional_keys__)


def _both_scrollbar_arguments(
    owner: str,
    options: Mapping[str, typing.Any],
) -> tuple[dict[str, typing.Any], dict[str, typing.Any]]:
    """Return the :class:`ScrollBar` and the :class:`HorizontalScrollBar` keyword arguments of `options`.

    :param owner: name of the class that took `options`, for the error message.
    :raises TypeError: a key of `options` is not a key of :class:`_BothScrollBarOptions`.
    """
    horizontal = {
        name.removeprefix("overflow_scrollbar_"): value
        for name, value in options.items()
        if name in _HORIZONTAL_SCROLLBAR_OPTIONS
    }
    rest = {name: value for name, value in options.items() if name not in _HORIZONTAL_SCROLLBAR_OPTIONS}
    return _scrollbar_arguments(owner, rest), horizontal
