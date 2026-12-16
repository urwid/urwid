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
"""Cancel the tasks left on an asyncio loop that an urwid event loop created."""

from __future__ import annotations

import asyncio
import typing

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Collection

__all__ = ("cancel_tasks", "run_then_clean_up")


def cancel_tasks(
    loop: asyncio.AbstractEventLoop,
    *,
    started: Collection[asyncio.Task[typing.Any]],
    on_failure: Callable[[asyncio.Task[typing.Any]], object],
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
    :param on_failure: the done callback that stops the event loop when one of them fails; it is removed from them.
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
    for task in started:
        task.remove_done_callback(on_failure)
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
    owned: asyncio.AbstractEventLoop | None,
    *,
    started: Collection[asyncio.Task[typing.Any]],
    on_failure: Callable[[asyncio.Task[typing.Any]], object],
    take_recorded: Callable[[], BaseException | None],
) -> None:
    """Call `run`, then cancel the tasks left on the asyncio loop the event loop created.

    The failure the run recorded is taken out before the cleanup, so nothing is left for the next run.
    An exception that leaves `run` or the cleanup, such as an interrupt, gets that failure at the end of its
    context chain.

    :param run: runs the event loop until it is asked to exit.
    :param owned: the asyncio loop the event loop created, or None when it was given one or found one running.
    :param started: as for :func:`cancel_tasks`.
    :param on_failure: as for :func:`cancel_tasks`.
    :param take_recorded: as for :func:`cancel_tasks`.
    :raises BaseException: the failure that stopped the run, once the cleanup is done.
    """
    exc: BaseException | None = None
    try:
        try:
            run()
        finally:
            exc = take_recorded()
            if owned is not None:
                cancel_tasks(owned, started=started, on_failure=on_failure, take_recorded=take_recorded)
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
