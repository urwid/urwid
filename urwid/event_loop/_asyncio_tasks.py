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
"""Handle the tasks an asyncio based urwid event loop leaves behind when its run ends."""

from __future__ import annotations

import asyncio
import typing

from .abstract_loop import ExitMainLoop

if typing.TYPE_CHECKING:
    from collections.abc import Callable, MutableSet

__all__ = ("cancel_tasks", "run_then_clean_up", "take_failure")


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


def cancel_tasks(
    loop: asyncio.AbstractEventLoop,
    *,
    started: MutableSet[asyncio.Task[typing.Any]],
    take_recorded: Callable[[], BaseException | None],
) -> None:
    """Cancel the tasks of `loop` and run it until they are done.

    This is what :func:`asyncio.run` does before it returns.
    Nothing is done while `loop` runs, or while another asyncio loop runs in this thread:
    the tasks then belong to that run.
    The loop stays open, so it can be run again.

    A done callback can stop the loop before every task is done, so the loop is run again until they are.
    A task that ends with an exception other than its cancellation is passed to the loop's exception handler.
    So is a failure the event loop records while the tasks finish, such as one of a callback that comes due then.

    :param loop: the asyncio loop to clean up.
    :param started: the tasks the event loop started for its ``async def`` callbacks.
        It is emptied once the cleanup starts, so their failures go to the loop's exception handler.
    :param take_recorded: returns the failure the event loop recorded since it was last called, and forgets it.
    """
    if loop.is_running():
        return
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        tasks = asyncio.all_tasks(loop)
    else:
        return
    started.clear()
    if not tasks:
        return
    for task in tasks:
        task.cancel()
    finished = asyncio.gather(*tasks, return_exceptions=True)
    # The callback runs one iteration after the tasks finish, possibly after run_forever() returned or raised,
    # as when an interrupt left the tasks to finish in a later run: it reports then, but stops only this cleanup.
    cleaning = True

    def finish(_finished: asyncio.Future[list[typing.Any]]) -> None:
        for task in tasks:
            if task.cancelled() or (exc := task.exception()) is None:
                continue
            loop.call_exception_handler(
                {
                    "message": "unhandled exception in a task cancelled when the urwid event loop stopped",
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
        if (late := take_recorded()) is not None:
            loop.call_exception_handler(
                {"message": "an exception raised while the tasks left by the run were cancelled", "exception": late}
            )


def run_then_clean_up(
    run: Callable[[], object],
    loop: asyncio.AbstractEventLoop,
    *,
    owned: bool,
    started: MutableSet[asyncio.Task[typing.Any]],
    take_recorded: Callable[[], BaseException | None],
) -> None:
    """Call `run`, then handle the tasks the run left behind.

    Steps, once `run` returns or raises:

    - The failure the run recorded is taken out, so nothing is left for the next run.
    - A task in `started` that finished in the iteration the run stopped in still has its done callback queued:
      it is taken out of `started`, and its failure is raised by this run as if the callback had run.
    - On a loop the event loop created, the tasks left are cancelled by :func:`cancel_tasks`.

    An exception that leaves `run` or the cleanup, such as an interrupt, gets the failure at the end of its
    context chain.

    :param run: runs the event loop until it is asked to exit.
    :param loop: the asyncio loop the event loop runs on.
    :param owned: the event loop created `loop`.
    :param started: the tasks the event loop started for its ``async def`` callbacks;
        their done callback skips a task that is no longer in it.
    :param take_recorded: as for :func:`cancel_tasks`.
    :raises BaseException: the failure that stopped the run, once the cleanup is done.
    """
    exc: BaseException | None = None
    try:
        try:
            run()
        finally:
            exc = take_recorded()
            for task in [task for task in started if task.done()]:
                failure = take_failure(started, task)
                if failure is None or isinstance(failure, ExitMainLoop):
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
            if owned:
                cancel_tasks(loop, started=started, take_recorded=take_recorded)
    except BaseException as interrupt:
        if exc is not None:
            # At the end of the chain: a second interrupt already has the first one as its context.
            last: BaseException = interrupt
            while last.__context__ is not None and last.__context__ is not exc:
                last = last.__context__
            last.__context__ = exc
        raise
    if exc is not None:
        raise exc.with_traceback(exc.__traceback__)
