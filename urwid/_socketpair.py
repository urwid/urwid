# Urwid socket pair construction
#    Copyright (C) 2026  urwid contributors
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
"""Socket pairs that pass small writes on at once, for wake-ups, input and output between threads."""

from __future__ import annotations

import socket

__all__ = ("socketpair",)


def socketpair() -> tuple[socket.socket, socket.socket]:
    """Return a connected pair of sockets that pass a small write on at once.

    The pair is the one :func:`socket.socketpair` makes. Where the platform has no Unix domain sockets, as on
    Windows, that is two TCP sockets connected over loopback, and Nagle's algorithm holds a second small write back
    until the first is acknowledged. It is turned off on such a pair.

    :raises OSError: the pair could not be made or set up; nothing is left open.
    """
    pair = socket.socketpair()
    if pair[0].family in {socket.AF_INET, socket.AF_INET6}:
        try:
            for end in pair:
                end.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            for end in pair:
                end.close()
            raise
    return pair
