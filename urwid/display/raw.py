# Urwid raw display module
#    Copyright (C) 2004-2009  Ian Ward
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


"""Direct terminal UI implementation."""

from __future__ import annotations

import sys

from ._raw_display_base import TerminalProperties, detect_terminal_properties

__all__ = ["Screen", "TerminalProperties", "detect_terminal_properties"]

if sys.platform == "win32":
    from ._win32_raw_display import Screen

else:
    from ._posix_raw_display import Screen

    # pylint: disable-next=unused-import  # re-exported through the __all__ extended below, which pylint does not follow
    from ._posix_suspend import SuspendOutcome, SuspendReply, SuspendRequest

    __all__ += ["SuspendOutcome", "SuspendReply", "SuspendRequest"]
