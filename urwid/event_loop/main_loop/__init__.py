# Urwid main loop code
#    Copyright (C) 2004-2012  Ian Ward
#    Copyright (C) 2008 Walter Mundt
#    Copyright (C) 2009 Andrew Psaltis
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


"""The main loop that connects a widget tree, a display module and an event loop."""

from __future__ import annotations

from ._common import _CANNOT_WATCH as _CANNOT_WATCH
from ._common import _MIN_POLL_INTERVAL as _MIN_POLL_INTERVAL
from ._common import _NOT_RUNNING as _NOT_RUNNING
from ._common import _THREAD_CALLS_PER_PASS as _THREAD_CALLS_PER_PASS
from ._common import IS_WINDOWS as IS_WINDOWS
from ._common import PIPE_BUFFER_READ_SIZE as PIPE_BUFFER_READ_SIZE
from ._common import CantUseExternalLoop, get_running_loop, get_running_loop_or_none
from ._common import _Activation as _Activation
from ._common import _get_running_loop_of_this_thread as _get_running_loop_of_this_thread
from ._common import _NoThreadCalls as _NoThreadCalls
from ._common import _refl as _refl
from ._common import _running as _running
from ._common import _test as _test
from ._common import _ThreadCall as _ThreadCall
from ._common import _ThreadCalls as _ThreadCalls
from ._main_loop import MainLoop

__all__ = ("CantUseExternalLoop", "MainLoop", "get_running_loop", "get_running_loop_or_none")
