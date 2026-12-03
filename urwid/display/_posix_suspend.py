# Copyright (C) 2026 Urwid developers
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


"""The suspend request a POSIX raw :class:`~urwid.display.raw.Screen` carries out in the main thread."""

from __future__ import annotations

import enum
import signal
import threading
import typing

if typing.TYPE_CHECKING:
    from types import TracebackType

__all__ = ("SuspendOutcome", "SuspendReply", "SuspendRequest")


class SuspendReply(enum.Enum):
    """What :meth:`~urwid.display.raw.Screen.request_suspend` did, and what its caller may do next."""

    #: The request is recorded; the next input read carries it out or drops it.
    RECORDED = "recorded"
    #: A request is already recorded, or the screen is stopped for one; this request is not recorded.
    ALREADY_SUSPENDING = "already suspending"
    #: The screen is setting the terminal up or restoring it; the caller must not stop the process now.
    CHANGING_TERMINAL = "changing terminal"
    #: The screen is not running and does not hold the terminal; the caller decides itself.
    NOT_RUNNING = "not running"


class SuspendOutcome(enum.Enum):
    """How a :class:`SuspendRequest` ended."""

    #: The stop signal was sent with the default action, and the previous handler is back.
    #: Whether the process stopped is not known: the system discards the stop in an orphaned process group.
    SIGNALLED = "signalled"
    #: The stop signal was sent, and putting the previous handler back raised.
    RESTORE_FAILED = "restore failed"
    #: Nothing was sent, and the disposition is as it was.
    FAILED = "failed"
    #: The request ended without :meth:`SuspendRequest.stop_process`.
    CANCELLED = "cancelled"


class _Phase(enum.Enum):
    PENDING = enum.auto()
    CLAIMED = enum.auto()
    ENDED = enum.auto()


class SuspendRequest:
    """One suspend, claimed in the main thread with a ``with`` block that stops the process inside it.

    The block's end ends the request.

    >>> request = SuspendRequest()
    >>> with request as claimed:
    ...     claimed
    True
    >>> request.outcome
    <SuspendOutcome.CANCELLED: 'cancelled'>
    """

    __slots__ = ("__weakref__", "_outcome", "_phase", "_stop_tried")

    def __init__(self) -> None:
        """Make a pending request."""
        self._phase = _Phase.PENDING
        self._stop_tried = False
        self._outcome: SuspendOutcome | None = None

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} {self._phase.name.lower()} outcome={self.outcome}>"

    @property
    def outcome(self) -> SuspendOutcome | None:
        """How the request ended.

        ``None`` while it is pending, and while it is claimed until :meth:`stop_process` ran.
        """
        return self._outcome

    def __enter__(self) -> bool:
        """Claim the request in the main thread.

        :returns: ``True`` when this block claimed the request, ``False`` when the request has ended.
        :raises RuntimeError: the caller is not the main thread, or the request is already claimed.
        """
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("A suspend request is claimed in the main thread.")
        if self._phase is _Phase.CLAIMED:
            raise RuntimeError("The suspend request is already claimed.")
        if self._phase is _Phase.ENDED:
            return False
        self._phase = _Phase.CLAIMED
        return True

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """End the claim, also when the block raised; the exit of a block that did not claim does nothing."""
        if self._phase is not _Phase.CLAIMED:
            return
        if not self._stop_tried:
            self._outcome = SuspendOutcome.CANCELLED
        self._phase = _Phase.ENDED

    def stop_process(self) -> None:
        """Stop the process with ``SIGTSTP`` and its default action, and put the previous handler back.

        It returns once the process is continued.
        It runs once per claim, inside the block that claimed the request.

        Preconditions, checked in this order:

        - the request is claimed, and this is the first call;
        - the caller is the main thread;
        - ``SIGTSTP`` is not blocked in the caller's signal mask;
        - the previous ``SIGTSTP`` handler is known to Python, so it can be put back.

        :raises RuntimeError: a precondition does not hold; nothing is sent.
            After the first one, the outcome is :attr:`SuspendOutcome.FAILED`.
        :raises OSError: setting the default disposition or sending the signal failed, with the outcome
            :attr:`SuspendOutcome.FAILED`.
        :raises BaseException: what putting the previous handler back raised, with the outcome
            :attr:`SuspendOutcome.RESTORE_FAILED`.
        """
        if self._phase is not _Phase.CLAIMED or self._stop_tried:
            raise RuntimeError("stop_process() runs once, inside the with block that claimed the request.")
        self._stop_tried = True
        sent = restoring = False
        try:
            if threading.current_thread() is not threading.main_thread():
                raise RuntimeError("stop_process() runs in the main thread.")
            if signal.SIGTSTP in signal.pthread_sigmask(signal.SIG_BLOCK, ()):
                raise RuntimeError("SIGTSTP is blocked in the main thread.")
            previous = signal.getsignal(signal.SIGTSTP)
            if previous is None:
                raise RuntimeError("The SIGTSTP handler was not installed from Python and cannot be put back.")
            signal.signal(signal.SIGTSTP, signal.SIG_DFL)
            try:
                # SIGSTOP would also stop a process in an orphaned process group, which nobody continues
                signal.pthread_kill(threading.get_ident(), signal.SIGTSTP)
            except OSError:
                raise
            except BaseException:
                # a Python handler run on the way out of the call raised: the signal was sent
                sent = True
                raise
            else:
                sent = True
            finally:
                restoring = True
                signal.signal(signal.SIGTSTP, previous)
                restoring = False
        finally:
            # a failed restore wins: the disposition the caller relies on is then unknown
            self._outcome = (
                SuspendOutcome.RESTORE_FAILED
                if restoring
                else SuspendOutcome.SIGNALLED
                if sent
                else SuspendOutcome.FAILED
            )
