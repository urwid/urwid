# Urwid asyncio task cleanup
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
"""Handle the tasks of an asyncio based urwid event loop: their failures, and the cleanup of a loop it created."""

from __future__ import annotations

import asyncio
import typing

from .abstract_loop import ExitMainLoop

if typing.TYPE_CHECKING:
    from collections.abc import Callable, MutableSet

__all__ = ("cancel_tasks", "run_and_raise", "take_failure")


def take_failure(
    started: MutableSet[asyncio.Task[typing.Any]],
    task: asyncio.Task[typing.Any],
) -> BaseException | None:
    """Take the finished `task` out of `started` and return its failure.

    :returns: the task's exception;
        None when it was cancelled, ended without one, or was taken out of `started` before.
    """
    if task not in started:
        return None
    started.discard(task)
    return None if task.cancelled() else task.exception()


def cancel_tasks(loop: asyncio.AbstractEventLoop, *, started: MutableSet[asyncio.Task[typing.Any]]) -> None:
    """Cancel the tasks of `loop` and run it until they are done.

    This is what :meth:`asyncio.Runner.close` does before it closes its loop.
    `loop` must not run, and no other asyncio loop may run in this thread.

    A done callback can stop the loop before every task is done, so the loop is run again until they are.
    A task that ends with an exception other than its cancellation is passed to the loop's exception handler.

    :param loop: the asyncio loop to clean up.
    :param started: the tasks the event loop started for its ``async def`` callbacks.
        It is emptied first, so that their done callbacks leave their failures to the loop's exception handler.
    """
    started.clear()
    if not (tasks := asyncio.all_tasks(loop)):
        return
    for task in tasks:
        task.cancel()
    finished = asyncio.gather(*tasks, return_exceptions=True)
    # The callback runs one iteration after the tasks finish, possibly after run_forever() raised,
    # as when an interrupt left the tasks to finish later: it reports then, but stops only this cleanup.
    cleaning = True

    def finish(_finished: asyncio.Future[list[typing.Any]]) -> None:
        for task in tasks:
            if task.cancelled() or (exc := task.exception()) is None:
                continue
            loop.call_exception_handler(
                {
                    "message": "unhandled exception in a task cancelled when the urwid event loop was finalized",
                    "exception": exc,
                    "task": task,
                }
            )
        if cleaning:
            loop.stop()

    finished.add_done_callback(finish)
    try:
        while not finished.done():
            loop.run_forever()
    finally:
        cleaning = False


def run_and_raise(
    run: Callable[[], object],
    loop: asyncio.AbstractEventLoop,
    *,
    started: MutableSet[asyncio.Task[typing.Any]],
    take_recorded: Callable[[], BaseException | None],
) -> None:
    """Call `run`, then raise the failure that stopped it.

    Steps, once `run` returns or raises:

    - The failure the run recorded is taken out, so nothing is left for the next run.
    - A task in `started` that finished in the iteration the run stopped in still has its done callback queued:
      it is taken out of `started`, and its failure is raised by this run as if the callback had run.
      A second failure goes to the loop's exception handler.

    An exception that leaves `run`, such as an interrupt, gets the failure at the end of its context chain.

    :param run: runs the event loop until it is asked to exit.
    :param loop: the asyncio loop the event loop runs on.
    :param started: the tasks the event loop started for its ``async def`` callbacks;
        their done callback skips a task that is no longer in it.
    :param take_recorded: returns the failure the event loop recorded since it was last called, and forgets it.
    :raises BaseException: the failure that stopped the run.
    """
    exc: BaseException | None = None
    try:
        try:
            run()
        finally:
            exc = take_recorded()
            for task in [task for task in started if task.done()]:
                failure = take_failure(started, task)
                # An interrupt such as KeyboardInterrupt leaves run_forever() itself.
                if not isinstance(failure, Exception) or isinstance(failure, ExitMainLoop):
                    continue
                if exc is None:
                    exc = failure
                else:
                    loop.call_exception_handler(
                        {
                            "message": "an exception in a callback task that ended as the run stopped",
                            "exception": failure,
                        }
                    )
    except BaseException as interrupt:
        if exc is not None:
            # At the end of the chain: a second interrupt already has the first one as its context.
            last: BaseException = interrupt
            seen = {id(interrupt)}
            while (context := last.__context__) is not None and context is not exc and id(context) not in seen:
                seen.add(id(context))
                last = context
            if context is None:
                last.__context__ = exc
        raise
    if exc is not None:
        raise exc.with_traceback(exc.__traceback__)
