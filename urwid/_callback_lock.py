# Urwid lock shared by the weak reference callbacks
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
"""The one lock of the indexes that weak reference callbacks change: the canvas cache and the signal handlers.

A weak reference callback runs on whichever thread frees the object, also inside a section that holds a lock.
With one lock per index, a thread holding one index's lock could run the other index's callback,
while another thread does the reverse, and each would wait for the other.
One re-entrant lock cannot be taken in two orders.
"""

from __future__ import annotations

import threading
import typing

LOCK: typing.Final = threading.RLock()
