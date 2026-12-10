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


"""The suspend request a POSIX raw :class:`~urwid.display.raw.Screen` hands to the application's main thread."""

from __future__ import annotations

import enum
import signal
import threading
import time
import typing

if typing.TYPE_CHECKING:
    from collections.abc import Callable
    from types import TracebackType

__all__ = ("SuspendOutcome", "SuspendReply", "SuspendRequest")

# seconds the main thread has to claim a request before the screen takes the terminal back
DEADLINE: typing.Final = 5.0


class SuspendReply(enum.Enum):
    """What :meth:`~urwid.display.raw.Screen.request_suspend` did, and what its caller may do next."""

    #: The request is recorded; the next input read carries it out or drops it.
    RECORDED = "recorded"
    #: A request is already recorded, or the screen is stopped for one or restarting after it;
    #: this request is not recorded.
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
    #: The request ended without :meth:`SuspendRequest.stop_process`, or was cancelled before a claim.
    CANCELLED = "cancelled"
    #: The request was not claimed before its deadline.
    EXPIRED = "expired"


class _Phase(enum.Enum):
    PENDING = enum.auto()
    CLAIMED = enum.auto()
    ENDED = enum.auto()


class SuspendRequest:
    """One suspend, handed by the screen to the application, which claims it in its main thread.

    The screen makes the request after it stopped, and gives it to its ``suspend_dispatch`` callback.
    The main thread claims it with a ``with`` block, stops the process inside the block, and the block's end ends it.
    The screen restarts once the request has ended,
    unless the claiming block raised or called :meth:`keep_stopped`.
    An unclaimed request expires after a deadline, and the screen then restarts by itself.

    >>> request = SuspendRequest(deadline=float("inf"), wake=lambda: None)
    >>> with request as claimed:
    ...     claimed
    True
    >>> request.outcome
    <SuspendOutcome.CANCELLED: 'cancelled'>
    """

    __slots__ = (
        "__weakref__",
        "_callbacks",
        "_deadline",
        "_detached",
        "_keep_stopped",
        "_lock",
        "_outcome",
        "_phase",
        "_restart",
        "_stop_tried",
        "_wake",
    )

    def __init__(self, *, deadline: float, wake: Callable[[], object]) -> None:
        """Make a pending request.

        :param deadline: the :func:`time.monotonic` time after which a claim fails.
        :param wake: wakes the screen's thread when the request ends.
        """
        self._lock = threading.Lock()
        self._deadline = deadline
        self._wake = wake
        self._phase = _Phase.PENDING
        self._stop_tried = False
        self._keep_stopped = False
        self._restart = False
        self._detached = False
        self._callbacks: list[Callable[[SuspendRequest], object]] = []
        self._outcome: SuspendOutcome | None = None

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} {self._phase.name.lower()} outcome={self.outcome}>"

    @property
    def outcome(self) -> SuspendOutcome | None:
        """How the request ended.

        ``None`` while it is pending, and while it is claimed until :meth:`stop_process` ran.
        """
        return self._outcome

    def _end(self, outcome: SuspendOutcome, *, restart: bool) -> None:
        """End the request with *outcome*; the caller holds the lock."""
        self._phase = _Phase.ENDED
        self._outcome = outcome
        self._restart = restart

    def __enter__(self) -> bool:
        """Claim the request in the main thread.

        A request that finds its deadline passed expires here, and wakes the screen.

        :returns: ``True`` when this block claimed the request,
            ``False`` when the request has ended, expired or been cancelled.
        :raises RuntimeError: the caller is not the main thread, or the request is already claimed.
        """
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("A suspend request is claimed in the main thread.")
        with self._lock:
            if self._phase is _Phase.CLAIMED:
                raise RuntimeError("The suspend request is already claimed.")
            if self._phase is _Phase.ENDED:
                return False
            # read at the claim, under the lock: a late alarm cannot expire a claimed request
            if time.monotonic() < self._deadline:
                self._phase = _Phase.CLAIMED
                return True
            self._end(SuspendOutcome.EXPIRED, restart=True)
        self._wake()
        return False

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """End the claim, also when the block raised.

        The screen restarts only when the block raised nothing and did not call :meth:`keep_stopped`.
        The exit of a block that did not claim does nothing.
        """
        with self._lock:
            if self._phase is not _Phase.CLAIMED:
                return
            if not self._stop_tried:
                outcome = SuspendOutcome.CANCELLED
            elif self._outcome is None:
                # stop_process() was interrupted, by an exception from a signal handler, before it sent anything
                outcome = SuspendOutcome.FAILED
            else:
                outcome = self._outcome
            self._end(outcome, restart=exc_type is None and not self._keep_stopped)
            wake = not self._detached
        if wake:
            self._wake()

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
        with self._lock:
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

    def keep_stopped(self) -> None:
        """End the claim without a restart of the screen, for a block that handled a failure without raising.

        :raises RuntimeError: the request is not claimed.
        """
        with self._lock:
            if self._phase is not _Phase.CLAIMED:
                raise RuntimeError("keep_stopped() is called inside the with block that claimed the request.")
            self._keep_stopped = True

    def add_restart_callback(self, callback: Callable[[SuspendRequest], object]) -> None:
        """Have *callback* called with this request after the screen restarted, before input and drawing resume.

        The callbacks run in the screen's thread, in the order they were added.
        A callback that raises stops the screen again once the others ran.
        """
        with self._lock:
            self._callbacks.append(callback)

    # The screen's side.

    @property
    def _restart_allowed(self) -> bool | None:
        """Whether the screen restarts for this request; ``None`` while it has not ended."""
        with self._lock:
            return self._restart if self._phase is _Phase.ENDED else None

    @property
    def _claimed(self) -> bool:
        """Whether a block in the main thread holds the claim now."""
        with self._lock:
            return self._phase is _Phase.CLAIMED

    @property
    def _restart_callbacks(self) -> list[Callable[[SuspendRequest], object]]:
        """Return a copy of the restart callbacks, in the order they were added."""
        with self._lock:
            return self._callbacks.copy()

    def _expire(self) -> None:
        """End a pending request as expired, from the deadline alarm."""
        with self._lock:
            if self._phase is _Phase.PENDING:
                self._end(SuspendOutcome.EXPIRED, restart=True)

    def _cancel(self) -> bool:
        """End a pending request as cancelled.

        :returns: ``True`` if it was pending, ``False`` if it is claimed or has ended.
        """
        with self._lock:
            if self._phase is not _Phase.PENDING:
                return False
            self._end(SuspendOutcome.CANCELLED, restart=True)
            return True

    def _detach(self) -> None:
        """Make the end of a claimed request wake nothing, as the screen no longer waits for it."""
        with self._lock:
            self._detached = True
