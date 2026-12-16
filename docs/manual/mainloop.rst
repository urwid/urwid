.. _main-loop:

*************
  Main Loop
*************

.. currentmodule:: urwid

The :class:`MainLoop` class ties together a :ref:`display
module <display-modules>`, a set of widgets and an :ref:`event loop
<event-loops>`.
It passes input from the display module to the widgets, renders the widgets,
and passes the rendered canvas to the display module to be drawn.

Your own code can filter the user's input before it reaches the widgets with :meth:`MainLoop.input_filter`,
and handle the input that the widgets did not handle with :meth:`MainLoop.unhandled_input`.

Alarms set with :meth:`MainLoop.set_alarm_at` or :meth:`MainLoop.set_alarm_in` create timed events,
and :meth:`MainLoop.remove_alarm` removes them.
The screen is drawn by :meth:`MainLoop.entering_idle` when the event loop goes idle,
after input, an alarm or a watched file has been handled,
so changes made in those callbacks are shown without a call to :meth:`MainLoop.draw_screen`.

While the main loop is running, an :exc:`ExitMainLoop` exception raised by any code makes the loop exit cleanly.
An exception raised by an alarm callback, by a :meth:`MainLoop.call_from_thread` call
or by the screen resize callback is logged, and the loop goes on.
Any other exception that reaches the main loop code, such as one raised while handling input,
shuts down the screen to avoid leaving the terminal in an unusual state, and is then re-raised
for normal handling.

Using :class:`MainLoop` is recommended.
If it does not fit the needs of your application, you can use your own code instead.
No other part of Urwid depends on :class:`MainLoop`.

Widgets Displayed
=================

The topmost widget displayed by :class:`MainLoop` must be passed as the first parameter to the constructor.
To change the topmost widget while the loop runs, assign a new widget to the :attr:`MainLoop.widget` attribute.
This is useful for applications that have several modes or views.

The displayed widgets handle user input, so put your application-specific input handling into those widgets.
The application's behavior then changes when the widgets change.
If all your custom input handling is done in :meth:`MainLoop.unhandled_input`,
it becomes difficult to extend as your application grows.


.. _drawing-the-screen:

Drawing the Screen
==================

:meth:`MainLoop.draw_screen` renders the topmost widget at the screen size, in focus,
and passes the canvas to the screen to be shown.
It renders and paints on every call, whether or not a widget has changed.

:meth:`MainLoop.entering_idle` is the callback :meth:`MainLoop.start` registers with the event loop.
The event loop calls it after it has run one or more callbacks and before it waits again.
Those callbacks are input, alarms, watched files and pipes, and :meth:`MainLoop.call_from_thread` calls.
:meth:`MainLoop.entering_idle` calls :meth:`MainLoop.draw_screen` when the screen is started, and does nothing
otherwise.
:meth:`MainLoop.start` also sets an alarm for it with no delay, which draws the first screen.

An application does not call :meth:`MainLoop.entering_idle` itself.
It calls :meth:`MainLoop.draw_screen` in these cases:

- It changed widgets from code that the loop does not run as one of its callbacks, and the change has to be shown
  before that code goes on.
  When the change only has to be shown soon, :meth:`MainLoop.request_redraw` is the better choice,
  because the requests made close together share one draw.
- It fed input with :meth:`MainLoop.process_input` without running the loop, such as in a test,
  and needs the frame that input produces.

Call :meth:`MainLoop.draw_screen` only from the thread that runs the event loop.


.. _simulating-input:

Simulating Input
================

:meth:`MainLoop.process_input` passes a list of keys and mouse event tuples to the topmost widget,
as if the user had typed them.
A key that no widget handles goes to :meth:`MainLoop.unhandled_input`.
It returns ``True`` when a widget or :meth:`MainLoop.unhandled_input` handled at least one of them, and ``False``
otherwise.
The list does not pass through :meth:`MainLoop.input_filter`, and the screen is not drawn.
The loop does not have to be started, so a test can drive a :class:`MainLoop` on a screen that records the frames,
such as :class:`~urwid.testing.ScriptedScreen`::

    >>> import urwid
    >>> from urwid.testing import ScriptedScreen
    >>> edit = urwid.Edit("> ")
    >>> loop = urwid.MainLoop(urwid.Filler(edit), screen=ScriptedScreen(size=(10, 1)))
    >>> loop.process_input(["h", "i"])
    True
    >>> edit.edit_text
    'hi'
    >>> loop.process_input(["f1"])
    False
    >>> loop.draw_screen()
    >>> loop.screen.last_text
    ['> hi      ']

A ``"window resize"`` item in the list makes the keys after it be handled at the size the screen reports then.
:ref:`testing` describes the testing helpers.


.. _watching-files:

Watching Files and Pipes
========================

:meth:`MainLoop.watch_file` calls a function each time a file descriptor has data to read::

    handle = loop.watch_file(sock.fileno(), on_data)
    ...
    loop.remove_watch_file(handle)

The function takes no arguments and runs on the thread that runs the event loop.
It reads the data, because the event loop calls it again on its next pass while the descriptor stays readable.
The screen is drawn after it returns.
:meth:`MainLoop.remove_watch_file` returns ``True`` when the watch existed, and ``False`` otherwise.
An exception the function raises is not caught by :class:`MainLoop`, unlike one an alarm callback raises.

On POSIX systems, :meth:`MainLoop.watch_pipe` creates a pipe, watches its read end and returns its write end.
A subprocess that writes to that descriptor makes the loop call the function with the bytes it read::

    def show_output(data: bytes) -> None:
        output.set_text(output.text + data.decode(errors="replace"))

    write_fd = loop.watch_pipe(show_output)
    process = subprocess.Popen(["make"], stdout=write_fd, close_fds=True)
    os.close(write_fd)  # the subprocess has its own copy

The function runs on the loop's thread, and the screen is drawn after it returns.
Each call gets at most 4096 bytes, so a long write arrives in several calls, and short writes can arrive in one.
What the function returns or raises decides whether the watch stays:

- ``False`` removes the watch and closes the read end.
- Any other value, ``None`` included, keeps the watch.
- When every write end has been closed, the function gets ``b""`` once, and the watch is removed whatever it
  returns.
- An exception the function raises is not caught by :class:`MainLoop`.
  The watch stays when the function raised on data, and is removed, with the read end closed, when it raised on
  the final ``b""``.

The application closes the write end itself with ``os.close``.
:meth:`MainLoop.remove_watch_pipe` takes the write end, removes the watch and closes the read end, but not the
write end.
It returns ``False`` when there is no such watch.
A thread hands work to the loop with :meth:`MainLoop.call_from_thread` rather than with a pipe.
On Windows, :class:`MainLoop` has neither :meth:`MainLoop.watch_pipe` nor :meth:`MainLoop.remove_watch_pipe`.

With the curses screen, watched files and pipes are checked only at certain times,
as :ref:`screens-without-event-loop-support` describes.
Some event loops also accept an ``async def`` function for a watch, as :ref:`async-callbacks` describes.


Reacting to a Resize
====================

The widgets render at the screen size by themselves, so most applications need
nothing when the terminal is resized.
An application that lays itself out by the size, such as one that chooses which
columns to show by the width, passes ``resized`` and gets the new size::

    def choose_columns(size: tuple[int, int]) -> None:
        cols, _rows = size
        table.set_columns(ALL_COLUMNS if cols >= 100 else NARROW_COLUMNS)

    loop = urwid.MainLoop(table, resized=choose_columns)
    choose_columns(loop.screen.get_cols_rows())  # the size it starts at

Dragging the edge of a terminal window resizes it many times a second,
so the function is called once the size has stopped changing for ``resize_delay`` seconds, 0.1 by default,
with the size reached then.
A size that changed while :meth:`MainLoop.paused` or :meth:`MainLoop.pause` handed
the terminal to another program is reported the same way, once the screen has been drawn before the pause.
The function runs on the loop's thread like an alarm callback, and the loop handles no input while it runs.
Work that takes longer, such as asking another program for its size,
goes to a thread that hands its result back with :meth:`MainLoop.call_from_thread`, described below.
A subclass of :class:`MainLoop` may override :meth:`MainLoop.resized` instead.


Running Another Program in the Terminal
=======================================

An application can hand the terminal to another program for a while, such as an
editor on a temporary file, a pager or a shell, with the
:meth:`MainLoop.paused` context manager::

    editor = shlex.split(os.environ.get("EDITOR", "")) or ["vi"]  # "vim -f", "code --wait" carry arguments
    with loop.paused():
        subprocess.run([*editor, path], check=False)

The screen is stopped for the block and started again afterwards, with the mouse
tracking restored and the whole screen redrawn at the terminal's current size.
The block holds the event loop until it ends, so no input, alarm or watched file
is handled while the other program owns the terminal.

:meth:`MainLoop.pause` does the same in two calls, without holding the event loop:
it stops the screen and returns the function that takes the terminal back.
Alarms, watched files and :meth:`MainLoop.call_from_thread` calls are served in
between, so the terminal can go to another thread, such as a debugger, while the
loop keeps serving its other channels. A screen that runs its own input loop, such
as the curses display, is refused: only :meth:`MainLoop.paused` can hold that loop::

    resume = loop.pause()
    ...  # another thread owns the terminal; the loop's thread goes on
    resume()  # on the loop's thread, once the other thread is done


.. _event-loops:

Event Loops
===========

Urwid's event loop classes do the waiting for :class:`MainLoop`.
With the different event loops, an application can integrate with the Asyncio_, Trio_, Twisted_, Glib_, Tornado_
and ZMQ_ libraries, or use a simple ``selectors``-based loop.
The event loop classes hide the details of waiting for input and of calling functions when a timeout expires.

You will typically only have a single event loop in your application, even if
you have more than one :class:`MainLoop` running.

You can add your own files for the event loop to watch with the :meth:`watch_file() <SelectEventLoop.watch_file>`
method.
Through this interface, :exc:`ExitMainLoop` and other exceptions get the same special handling with every event loop
below.

.. _Asyncio: https://docs.python.org/3/library/asyncio.html
.. _Trio: https://trio.readthedocs.io/
.. _Twisted: https://twisted.org/
.. _Glib: https://docs.gtk.org/glib/
.. _Tornado: https://www.tornadoweb.org/
.. _ZMQ: https://pyzmq.readthedocs.io/en/latest/

``SelectEventLoop``
-------------------

This event loop is based on the ``selectors`` module.
It is the default event loop, created when none is passed to :class:`MainLoop`.

::

    # same as urwid.MainLoop(widget, event_loop=urwid.SelectEventLoop())
    loop = urwid.MainLoop(widget)

.. seealso::

  :class:`SelectEventLoop reference <SelectEventLoop>`

``AsyncioEventLoop``
--------------------

This event loop integrates with Python's asyncio module.

::

    evl = urwid.AsyncioEventLoop()  # the running asyncio loop, or a new SelectorEventLoop of its own
    loop = urwid.MainLoop(widget, event_loop=evl)

A loop of its own is closed when the ``AsyncioEventLoop`` is finalized.
On the thread that ran it last, its pending tasks are cancelled first, as :meth:`asyncio.Runner.close` does.
:meth:`~AsyncioEventLoop.run` returning leaves the tasks of any loop alone,
and a loop that was passed in, or found running, is left to its owner.
An application that is done with the event loop calls :meth:`~AsyncioEventLoop.close`
to get the same cleanup at once, on the thread it calls it on.

.. note::

    Run blocking work in a thread or a process with :meth:`AsyncioEventLoop.run_in_executor`,
    which forwards to asyncio's run_in_executor_ on the loop urwid uses.
    A worker running there hands its results to the widgets with :meth:`MainLoop.call_from_thread`.

The screen is drawn when asyncio goes back to idle after a callback that urwid registered: an alarm,
a watched file, input, or a :meth:`MainLoop.call_from_thread` call.
A widget changed anywhere else is not drawn until one of those runs.
That covers a callback given to asyncio directly, such as one from ``call_soon_threadsafe()``,
and a coroutine that changes widgets after an ``await``.
Such code calls :meth:`MainLoop.request_redraw` after its changes::

    async def show_status(loop: urwid.MainLoop) -> None:
        reply = await fetch_status()
        status.set_text(reply)
        loop.request_redraw()

The requests made before the loop takes the first of them usually share one draw, so calling it
after every change costs about as much as calling it once.

.. warning::

    Input handling uses ``selectors``-based logic.
    On Windows, only `SelectorEventLoop`_ is supported.
    ``asyncio.run()`` starts a ``ProactorEventLoop`` there by default,
    so pass ``loop_factory=asyncio.SelectorEventLoop`` to it.

.. note:: The `uvloop` event loop is not officially supported.

.. _run_in_executor: https://docs.python.org/3/library/asyncio-eventloop.html#asyncio.loop.run_in_executor
.. _SelectorEventLoop:
   https://docs.python.org/3/library/asyncio-eventloop.html#asyncio.SelectorEventLoop

.. seealso::

  :class:`AsyncioEventLoop reference <AsyncioEventLoop>`

``TrioEventLoop``
-----------------

This event loop integrates with Trio. :meth:`~TrioEventLoop.alarm`,
:meth:`~TrioEventLoop.watch_file` and :meth:`~TrioEventLoop.enter_idle` also
accept an ``async def`` callback, which runs as a task in the loop's nursery.

::

    loop = urwid.MainLoop(widget, event_loop=urwid.TrioEventLoop())

Inside a Trio program that is already running, start the loop with
:meth:`~TrioEventLoop.run_async`::

    async with trio.open_nursery() as nursery:
        event_loop = urwid.TrioEventLoop()
        loop = urwid.MainLoop(widget, event_loop=event_loop)
        with loop.start():
            await event_loop.run_async()
        nursery.cancel_scope.cancel()

A task that changes widgets after an ``await`` calls :meth:`MainLoop.request_redraw`, as described
for ``AsyncioEventLoop`` above.

.. note::

    :meth:`~TrioEventLoop.run_in_executor` is not supported.
    Run blocking calls with ``trio.to_thread.run_sync`` instead.
    A worker thread hands its results to the widgets with :meth:`MainLoop.call_from_thread`.

.. seealso::

  :class:`TrioEventLoop reference <TrioEventLoop>`

``TwistedEventLoop``
--------------------

This event loop uses Twisted's reactor.
It emulates the behavior of :class:`SelectEventLoop`, so it starts the reactor and stops it on an error.
This is not the standard way of using Twisted's reactor.
An application that runs the reactor itself passes ``manage_reactor=False`` and starts and stops the reactor on its
own.

::

    loop = urwid.MainLoop(widget, event_loop=urwid.TwistedEventLoop())

.. note::

    To run work in a thread, use Twisted's deferToThread_ method, which supports callbacks.
    Executors from `concurrent.futures` are not supported.

.. _deferToThread: https://docs.twisted.org/en/stable/core/howto/threading.html#getting-results

.. seealso::

  :class:`TwistedEventLoop reference <TwistedEventLoop>`

``GLibEventLoop``
-----------------

.. deprecated:: 4.1.7
    This API will be removed in version 6.0.

This event loop uses GLib's event loop.
It is useful for an application that depends on DBus events.

::

    loop = urwid.MainLoop(widget, event_loop=urwid.GLibEventLoop())

.. seealso::

  :class:`GLibEventLoop reference <GLibEventLoop>`

``TornadoEventLoop``
--------------------

This event loop integrates with Tornado.

::

    evl = urwid.TornadoEventLoop()  # uses Tornado's current IOLoop, or the one passed in
    loop = urwid.MainLoop(widget, event_loop=evl)

Outside a running asyncio loop and without an IOLoop passed in, it creates an asyncio loop of its own.
That loop is closed when the ``TornadoEventLoop`` is finalized on the thread that created it.
Its pending tasks are cancelled first, as :meth:`asyncio.Runner.close` does.
:meth:`~TornadoEventLoop.close`, called on that thread, does the same at once.

.. note::

    Run blocking work in a thread or a process with :meth:`TornadoEventLoop.run_in_executor`,
    which forwards to the same method of `tornado.ioloop.IOLoop` (asyncio's run_in_executor_ underneath).
    A worker running there hands its results to the widgets with :meth:`MainLoop.call_from_thread`.

.. seealso::

  :class:`TornadoEventLoop reference <TornadoEventLoop>`

``ZMQEventLoop``
----------------

This event loop integrates with 0MQ.

::

    evl = urwid.ZMQEventLoop()
    loop = urwid.MainLoop(widget, event_loop=evl)

:meth:`ZMQEventLoop.watch_queue` calls a function when a 0MQ socket is ready.
:class:`MainLoop` has no method for it, so the application calls it on the event loop::

    sock = zmq.Context.instance().socket(zmq.PULL)
    sock.bind("inproc://status")

    def on_message() -> None:
        while sock.poll(0):  # every message that is queued
            status.set_text(sock.recv_string())

    handle = evl.watch_queue(sock, on_message)

The function takes no arguments, and the screen is drawn after it returns.
The ``flags`` argument selects the condition:

- ``zmq.POLLIN``, the default, waits for a message to read.
- ``zmq.POLLOUT`` waits until the socket can send.

:meth:`~ZMQEventLoop.watch_queue` returns the socket as the handle for :meth:`~ZMQEventLoop.remove_watch_queue`,
and raises :exc:`ValueError` for a socket that is already watched.
:meth:`~ZMQEventLoop.watch_file` given a 0MQ socket sets the same watch, but replaces the function of a watched
socket instead of raising.

.. seealso::

  :class:`ZMQEventLoop reference <ZMQEventLoop>`

.. _async-callbacks:

``async def`` Callbacks
-----------------------

:meth:`MainLoop.set_alarm_in`, :meth:`MainLoop.set_alarm_at`, :meth:`MainLoop.watch_file` and
:meth:`MainLoop.watch_pipe` accept an ``async def`` function when the event loop supports one.
:class:`AsyncioEventLoop`, :class:`TornadoEventLoop` and :class:`ZMQEventLoop` start it as an asyncio task,
and :class:`TrioEventLoop` starts it as a task in its nursery.
:class:`SelectEventLoop`, :class:`TwistedEventLoop` and :class:`GLibEventLoop` call it as a plain function,
which only creates a coroutine that never runs.
The curses screen does the same, because :class:`MainLoop` calls its callbacks itself.

::

    async def refresh(loop: urwid.MainLoop, _data: object) -> None:
        status.set_text(await fetch_status())
        loop.request_redraw()
        loop.set_alarm_in(10, refresh)

    loop.set_alarm_in(0, refresh)

The rules of plain callbacks hold, with these differences:

- The screen is drawn after the task has started, not after it has finished.
  A task that changes widgets after an ``await`` calls :meth:`MainLoop.request_redraw`.
- An exception in an alarm task is logged, and :exc:`ExitMainLoop` stops a loop run by :meth:`MainLoop.run`,
  the same as for a plain alarm callback.
- The event loop can start a second watch task for the same data before the first one has read it.
  A task for :meth:`MainLoop.watch_file` therefore reads from a non-blocking descriptor
  and returns when the read raises :exc:`BlockingIOError`.
  :meth:`MainLoop.watch_pipe` does this by itself.
- A :meth:`MainLoop.watch_pipe` task's result is awaited, and ``False`` removes the watch as before.
  When the pipe is closed, the watch is removed before the task gets ``b""``.

.. _external-event-loop:

Running Inside an Event Loop the Application Runs
-------------------------------------------------

:meth:`MainLoop.run` calls :meth:`MainLoop.start`, runs the event loop until :exc:`ExitMainLoop`, and calls
:meth:`MainLoop.stop`.
An application that runs the event loop itself, such as an asyncio program, calls the two methods instead.

:meth:`MainLoop.start` does the following:

- It starts the screen, and turns on mouse tracking when ``handle_mouse`` is set.
- It registers the screen's input, the :meth:`MainLoop.call_from_thread` channel and
  :meth:`MainLoop.entering_idle` with the event loop, and sets an alarm that draws the first screen.
- It makes the loop the running loop, as :func:`get_running_loop` returns it.

It returns a context manager that calls :meth:`MainLoop.stop` at the end of its block.
It raises ``urwid.event_loop.main_loop.CantUseExternalLoop`` for a screen that cannot hand its input to an event loop,
such as the curses screen, which needs :meth:`MainLoop.run`.

:meth:`MainLoop.stop` ends an unfinished mouse drag, removes what :meth:`MainLoop.start` registered,
stops the screen, and stops being the running loop.
Alarms and watches that the application set through the loop stay on the event loop.
:meth:`MainLoop.subscribe_stop` registers a function that the next stop calls, after all of that,
and is the place to remove them.
It returns a handle for :meth:`MainLoop.unsubscribe_stop`.
The functions are called in the order they were subscribed, also when one of them raises.
A bound method is held through a weak reference, so a subscription does not keep its object alive.

When the application runs the event loop, the special handling of :exc:`ExitMainLoop` that :meth:`MainLoop.run`
gives is missing.
On asyncio, an exception raised by a callback goes to asyncio's exception handler, which logs it, and the loop goes
on.
The application ends the user interface with its own signal, such as an ``asyncio.Event``::

    async def main() -> None:
        done = asyncio.Event()

        def on_key(key: str | tuple[str, int, int, int]) -> None:
            if key in {"q", "Q"}:
                done.set()

        loop = urwid.MainLoop(widget, unhandled_input=on_key, event_loop=urwid.AsyncioEventLoop())
        with loop.start():
            await done.wait()

    asyncio.run(main())

:class:`AsyncioEventLoop` created inside a coroutine uses the asyncio loop that runs it.
The Trio example under ``TrioEventLoop`` above follows the same pattern.

``GuardedEventLoop``
--------------------

:class:`GuardedEventLoop` wraps another event loop and passes the exceptions of its callbacks to a handler,
instead of letting them stop the event loop.
It is for several :class:`MainLoop` objects that share one event loop, such as one per connection of a server,
so an error in one of them does not end the others::

    def on_error(exc: Exception) -> None:
        session.close()  # this session ends, the server goes on

    loop = urwid.MainLoop(widget, screen=screen, event_loop=urwid.GuardedEventLoop(shared_loop, on_error))

Every callback registered through the wrapper is guarded, such as input handling, redraws and watched files.
:class:`MainLoop` logs the exceptions of alarm callbacks itself, so from an alarm only :exc:`ExitMainLoop` reaches
the handler.
The handler receives every :exc:`Exception`, :exc:`ExitMainLoop` included, and decides what ends.
:exc:`KeyboardInterrupt` and other exceptions that are not an :exc:`Exception` are not caught.
An exception the handler raises goes to the wrapped event loop.
An ``async def`` callback stays one, so the wrapped loop still starts it as a task.
:attr:`GuardedEventLoop.loop` is the wrapped event loop.
The WebSocket display in :doc:`displaymodules` uses one wrapper per session.

.. seealso::

  :class:`GuardedEventLoop reference <GuardedEventLoop>`

Writing an Event Loop
---------------------

An event loop for another library subclasses ``urwid.EventLoop`` and implements these methods:

- ``alarm(seconds, callback)`` calls ``callback()`` after *seconds* and returns a handle.
  ``remove_alarm(handle)`` cancels it and returns whether it was pending.
- ``watch_file(fd, callback)`` calls ``callback()`` each time *fd* is readable and returns a handle.
  ``remove_watch_file(handle)`` removes the watch and returns whether it existed.
- ``enter_idle(callback)`` registers a function that is called each time the loop has run callbacks and is about
  to wait again, and returns a handle.
  ``remove_enter_idle(handle)`` removes it and returns whether it existed.
  :class:`MainLoop` draws the screen from this function, so a loop that never calls it never draws.
- ``run()`` runs the loop until a callback raises.
  It returns when the exception is :exc:`ExitMainLoop`, and raises any other.

The callbacks take no arguments.
Two methods have a default:

- ``run_in_executor(executor, func, *args)`` raises :exc:`NotImplementedError`.
- ``set_signal_handler(signum, handler)`` calls ``signal.signal``.
  The raw screen sets its signal handlers through it,
  so a loop that has to install them its own way overrides it.

The loops in ``urwid/event_loop/`` are the examples to follow.
:class:`SelectEventLoop` is the shortest.

Reaching the Running Loop
=========================

A widget or a callback finds the loop it runs under with
:func:`get_running_loop`, instead of being handed the loop by the application::

    class Clock(urwid.Text):
        def start(self) -> None:
            urwid.get_running_loop().set_alarm_in(1, self._tick)

        def _tick(self, loop: urwid.MainLoop, _data: object) -> None:
            self.set_text(time.strftime("%H:%M:%S"))
            loop.set_alarm_in(1, self._tick)

:func:`get_running_loop` raises :exc:`RuntimeError` when no loop is running.
:func:`get_running_loop_or_none` returns ``None`` instead.

A loop is the running loop:

* in the thread and the asyncio or Trio task that called :meth:`MainLoop.run` or
  :meth:`MainLoop.start`, until :meth:`MainLoop.stop`;
* inside every alarm, watched file, watched pipe, input and render call the loop
  makes, whichever task or context the event loop runs it in;
* inside :meth:`MainLoop.draw_screen` and :meth:`MainLoop.process_input` called
  by hand, also before the loop is started;
* in everything that copies one of those contexts: a task made with
  ``asyncio.create_task``, ``asyncio.to_thread``,
  ``contextvars.Context.run`` on a copy from ``contextvars.copy_context``.

A thread that does not copy the context sees the loop only if its context came from the loop's thread.
A plain ``threading.Thread`` and a function submitted to an executor run in the worker thread's own context,
which is empty unless the interpreter gives each new thread a copy of its creator's context.
Capture the loop on the loop's thread and pass it in, or submit
``contextvars.copy_context().run(function)``.

After :meth:`MainLoop.stop` has run, no context sees the loop any more, including the ones copied while it was
running, and no context keeps it alive.
Callbacks the loop registered on an event loop it does not own, such as its watched
files on an asyncio loop that goes on running, still refer to it until they are removed.
:meth:`MainLoop.stop` removes only its own hooks.
Alarms and watches that the application set through the loop stay.
Code that sets them can remove them in a :meth:`MainLoop.subscribe_stop` callback, as the
:class:`Terminal` widget does with its watch.
A callback the stopped loop left on an event loop it does not own sees no running
loop either.

Being able to find the loop from another thread does not make it safe to use from there.
Change widgets and the screen only from the thread running the event loop,
and hand the work over with :meth:`MainLoop.call_from_thread`, described below.
Explicit arguments remain the way to give a loop to code that runs outside it.


Work From Another Thread
========================

Widgets and the screen belong to the thread running the event loop.
A worker thread hands its results to that thread with
:meth:`MainLoop.call_from_thread`, which queues a call and wakes the loop::

    def work(loop: urwid.MainLoop) -> None:
        result = slow_computation()
        loop.call_from_thread(status.set_text, f"Result: {result}")

    def start(_button: urwid.Button) -> None:
        threading.Thread(target=work, args=(urwid.get_running_loop(),), daemon=True).start()

The loop is captured on the loop's thread, in the button handler, and passed to
the worker, because a plain thread does not see the running loop.
The call runs on the loop's thread like an alarm callback:

- The screen is redrawn afterwards.
- :exc:`ExitMainLoop` raised by the call stops the loop.
- Any other exception is logged.

Calls run in the order they were made, and a call made after the loop has stopped raises :exc:`RuntimeError`.
With a screen that has no event loop support, such as the curses screen,
a call waits for the next input or alarm, like a :meth:`MainLoop.request_redraw` draw, unless the loop polls
(see :ref:`screens-without-event-loop-support`).
:meth:`MainLoop.call_from_thread` is safe to call from a signal handler as well.

A worker that needs what the call returns, or has to wait until the call has run,
uses :meth:`MainLoop.submit_from_thread` instead.
It returns a ``concurrent.futures.Future``::

    def work(loop: urwid.MainLoop) -> None:
        name = loop.submit_from_thread(name_edit.get_edit_text).result(timeout=10)
        upload(name)

The future resolves with the callback's result, or with the exception it raised,
which is then not logged.
It is cancelled when the loop stops before the call has run, so a waiting worker
gets ``concurrent.futures.CancelledError`` instead of waiting forever.
Do not wait for the future on the loop's thread.
The call runs on that thread, so the wait would never end.

A worker that produces a stream of small updates, such as the lines of a log, does not make one call per line,
because each call costs a pass of the event loop.
It collects the lines and requests a drain only when none is pending::

    lines: collections.deque[str] = collections.deque(maxlen=1000)
    drain_pending = threading.Event()

    def drain() -> None:
        drain_pending.clear()
        while lines:
            log.body.append(urwid.Text(lines.popleft()))

    def on_line(line: str) -> None:  # on the worker thread
        lines.append(line)
        if not drain_pending.is_set():
            drain_pending.set()
            loop.call_from_thread(drain)

``examples/thread_worker.py`` shows a worker reporting its progress and its result.

The loop itself can run in a thread other than the main thread.
The raw screen then cannot install its signal handlers,
and :ref:`loop-off-main-thread` describes what the application does instead.


.. _screens-without-event-loop-support:

Screens Without Event Loop Support
----------------------------------

The curses screen and the CGI screen :mod:`urwid.display.web` read their input themselves and cannot hand their
descriptors to an event loop, so :class:`MainLoop` drives them with a loop of its
own that waits in the screen's ``get_input()``.
Files watched with :meth:`MainLoop.watch_file`, and calls made with
:meth:`MainLoop.call_from_thread`, are handled when that wait ends.

The curses screen waits until a key arrives (a window resize counts as one) or the
next alarm is due, so a worker's update can wait until the user presses a key.
Pass ``poll_interval`` to split the wait into polls,
so that watched files and calls are handled within that many seconds::

    loop = urwid.MainLoop(widget, screen=urwid.display.curses.Screen(), poll_interval=0.5)

Each poll wakes the process, which costs CPU time and power while the application is
idle, so set it only when something has to reach the screen without input, and
choose the longest interval the application can accept. The shortest is 0.1 seconds,
since the curses screen waits in tenths of a second.
An application with an alarm that fires regularly, such as a clock, gets the same
effect from that alarm.
On Windows the curses screen cannot stop waiting before a key arrives, so
``poll_interval`` has no effect there.

The web screen ends its wait every 0.5 seconds by itself, so it needs no
``poll_interval``, and a shorter one does not make it check sooner.

The raw display, the default, needs none of this.
It waits on all its descriptors and the watched files at once.


Log Records From Any Thread
---------------------------

:mod:`urwid.log_handler` has two ``logging.Handler`` classes that show log
records in widgets and make that hand-over themselves.
:class:`~urwid.log_handler.ListWalkerHandler` appends each record as a row to a
list walker, and :class:`~urwid.log_handler.NotificationsHandler` posts it to
:class:`Notifications` with the record's :class:`Severity`.
A record is formatted on the thread that logs it and shown on the loop's thread::

    import urwid.log_handler

    walker = urwid.SimpleFocusDequeWalker([], maxlen=1000, follow_end=True)
    loop = urwid.MainLoop(urwid.ListBox(walker))
    handler = urwid.log_handler.ListWalkerHandler(walker, loop=loop)
    logging.getLogger().addHandler(handler)

    with loop.start():
        handler.resume()
        loop.event_loop.run()

Records logged while the loop is not running are held, up to ``max_pending`` records,
and the oldest are dropped first.
They are shown after :meth:`~urwid.log_handler.ListWalkerHandler.resume`.
The application calls it once at the start of each run, because :meth:`MainLoop.stop` drops the call that would
have shown them.
``loop.set_alarm_in(0, lambda _loop, _data: handler.resume())`` before
:meth:`MainLoop.run` does the same, but an error it raises is only logged.

Both handlers need :meth:`MainLoop.call_from_thread`, and therefore an event loop that can watch files.
On one that cannot, such as :class:`AsyncioEventLoop` on asyncio's
``ProactorEventLoop``, the default on Windows, ``resume()`` raises
:exc:`RuntimeError` and the held records are never shown.

A widget callback that stops the loop, or reads the widget, calls
:meth:`~urwid.log_handler.ListWalkerHandler.flush` first, so the widget shows
every record logged before the call.
On any other thread ``flush()`` does nothing.

``close()``, which ``logging.shutdown`` also calls, drops the held records
without touching the widget.

Each handler rejects the records of the ``urwid`` logger and its children with
its ``urwid_filter``.
Urwid logs at ``DEBUG`` on each redraw and each alarm it sets,
so a handler that showed those records would log a new record for every record it shows, and never stop.
To show urwid's own warnings, raise the handler's level and then remove the
filter::

    handler.setLevel(logging.INFO)
    handler.removeFilter(handler.urwid_filter)
