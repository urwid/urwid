.. _main-loop:

*************
  Main Loop
*************

.. currentmodule:: urwid

The :class:`MainLoop` class ties together a :ref:`display
module <display-modules>`, a set of widgets and an :ref:`event loop
<event-loops>`. It handles passing input from the display module to the
widgets, rendering the widgets and passing the rendered canvas to the display
module to be drawn.

You may filter the user's input before it is passed to the widgets with your
own code by using :meth:`MainLoop.input_filter`, or have
special code to handle input not handled by the widgets by using
:func:`MainLoop.unhandled_input`.

You may set alarms to create timed events using
:meth:`MainLoop.set_alarm_at` or
:meth:`MainLoop.set_alarm_in`. These methods automatically add
a call to :func:`MainLoop.draw_screen` after calling your
callback. :meth:`MainLoop.remove_alarm` may be used to remove
alarms.

When the main loop is running, any code that raises an
:exc:`ExitMainLoop` exception will cause the loop to
exit cleanly. If any other exception reaches the main loop code, it will shut
down the screen to avoid leaving the terminal in an unusual state then re-raise
the exception for normal handling.

Using :class:`MainLoop` is highly recommended, but if it does
not fit the needs of your application you may choose to use your own code
instead. There are no dependencies on :class:`MainLoop` in
other parts of Urwid.

Widgets Displayed
=================

The topmost widget displayed by :class:`MainLoop` must be
passed as the first parameter to the constructor. If you want to change the
topmost widget while running, you can assign a new widget to the
:class:`MainLoop` object's
:attr:`MainLoop.widget` attribute. This is useful for
applications that have a number of different modes or views.

The displayed widgets will be handling user input, so it is better to extend
the widgets that are displayed with your application-specific input handling so
that the application's behaviour changes when the widgets change. If all your
custom input handling is done from :meth:`MainLoop.unhandled_input`,
it will be difficult to extend as your application gets more complicated.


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

Dragging the edge of a terminal window resizes it many times a second, so the
function is called once the size stopped changing for ``resize_delay`` seconds,
0.1 by default, with the size reached then.
A size that changed while :meth:`MainLoop.paused` handed the terminal to another
program is reported the same way, once the screen has been drawn before the pause.
It runs on the loop's thread like an alarm callback, and the loop handles no input
while it runs: work that takes longer, such as asking another program for its
size, goes to a thread that hands its result back with
:meth:`MainLoop.call_from_thread`, described below.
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

:func:`get_running_loop` raises :exc:`RuntimeError` when no loop is running;
:func:`get_running_loop_or_none` returns ``None`` instead.

A loop is the running loop:

* in the thread and the asyncio or Trio task that called :meth:`MainLoop.run` or
  :meth:`MainLoop.start`, until :meth:`MainLoop.stop`;
* inside every alarm, watched file, watched pipe, input and render call the loop
  makes, whichever task or context the event loop runs it in;
* inside :meth:`MainLoop.draw_screen` and :meth:`MainLoop.process_input` called
  by hand, also before the loop is started;
* in everything that copies one of those contexts: a task made with
  :func:`asyncio.create_task`, :func:`asyncio.to_thread`,
  :meth:`contextvars.Context.run` on a copy from :func:`contextvars.copy_context`.

A thread that does not copy the context sees the loop only if its context came
from the loop's thread: a plain :class:`threading.Thread` and a function submitted
to an executor run in the worker thread's own context, which is empty unless the
interpreter gives each new thread a copy of its creator's context.
Capture the loop on the loop's thread and pass it in, or submit
``contextvars.copy_context().run(function)``.

Once :meth:`MainLoop.stop` ran, no context sees the loop any more, including the
ones copied while it was running, and no context keeps it alive.
Callbacks the loop registered on an event loop it does not own, such as its watched
files on an asyncio loop that goes on running, still refer to it until they are removed.
:meth:`MainLoop.stop` removes only its own hooks: alarms and watches the application set
through the loop stay.
Code that sets them can remove them in a :meth:`MainLoop.subscribe_stop` callback, as the
:class:`Terminal` widget does with its watch.
A callback the stopped loop left on an event loop it does not own sees no running
loop either.

Being able to find the loop from another thread does not make it safe to use from
there: change widgets and the screen only from the thread running the event loop,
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
The call runs on the loop's thread like an alarm callback: the screen is redrawn
afterwards, :exc:`ExitMainLoop` raised by it stops the loop, and any other
exception is logged.
Calls run in the order they were made, and a call made after the loop stopped
raises :exc:`RuntimeError`.
With a screen that has no event loop support, such as the curses screen, a call,
like a :meth:`MainLoop.request_redraw` draw, waits for the next input or alarm
unless the loop polls: see
:ref:`screens-without-event-loop-support`.
It is safe to call from a signal handler as well.

A worker that needs what the call returns, or has to wait until the call has run,
uses :meth:`MainLoop.submit_from_thread` instead.
It returns a :class:`concurrent.futures.Future`::

    def work(loop: urwid.MainLoop) -> None:
        name = loop.submit_from_thread(name_edit.get_edit_text).result(timeout=10)
        upload(name)

The future resolves with the callback's result, or with the exception it raised,
which is then not logged.
It is cancelled when the loop stops before the call ran, so a waiting worker
gets :exc:`concurrent.futures.CancelledError` instead of waiting forever.
Never wait for the future on the loop's thread: the call runs on that thread, so
the wait does not end.

A worker that produces a stream of small updates, such as the lines of a log,
does not make one call per line: each call costs a pass of the event loop.
It collects the lines and asks for one drain while none is pending::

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


.. _loop-off-main-thread:

A Loop Off the Main Thread
--------------------------

Only the main thread can install a signal handler.
The raw screen installs two as it starts: for ``SIGWINCH``, which reports a resize, and for ``SIGTSTP``,
which restores the terminal before the process is suspended.
In any other thread its :meth:`~urwid.display.raw.Screen.start` therefore raises :exc:`ValueError`,
before it writes anything to the terminal.

An application that keeps the main thread for its own work makes the screen with
``install_signal_handlers=False`` and handles both signals itself.
The screen then starts in any thread.
The application's ``SIGWINCH`` handler, installed in the main thread, tells the screen that the size may have
changed with :meth:`~urwid.display.raw.Screen.notify_resize`, which is safe to call from a signal handler::

    screen = urwid.display.raw.Screen(install_signal_handlers=False)
    signal.signal(signal.SIGWINCH, lambda _signum, _frame: screen.notify_resize())
    loop = urwid.MainLoop(widget, screen=screen)
    threading.Thread(target=loop.run).start()

Without the screen's ``SIGTSTP`` handler, an outside ``SIGTSTP`` stops the process with the terminal still in the
screen's modes.
Such an application installs its own ``SIGTSTP`` handler, which asks the screen for the suspend,
as described in :ref:`suspend-off-main-thread`,
or turns the terminal's suspend key off (:meth:`~urwid.display.raw.Screen.tty_signal_keys`),
so that Ctrl+Z arrives as a key.

Overriding :meth:`~urwid.display.raw.Screen.signal_init` and
:meth:`~urwid.display.raw.Screen.signal_restore` to do nothing has the same effect.


.. _suspend-off-main-thread:

Suspend Off the Main Thread
---------------------------

Only the main thread can stop the process with ``SIGTSTP`` safely,
since only it can change the signal's disposition, and only it knows whether its own work is at a point where
the process may stop.
A screen without its own ``SIGTSTP`` handler therefore hands the suspend to the application.

:meth:`~urwid.display.raw.Screen.request_suspend` asks for a suspend.
It is safe to call from any thread and from a signal handler, and it only records the request.
Its :class:`~urwid.display.raw.SuspendReply` says what the caller may do:
``CHANGING_TERMINAL`` means that the screen is setting the terminal up or restoring it,
so the caller must not stop the process now,
and ``NOT_RUNNING`` means that the screen does not hold the terminal.

The next input read carries the request out:

- With the screen's own ``SIGTSTP`` handler installed, the screen stops, sends ``SIGTSTP`` to the process with
  the disposition from before its start, and starts again.
- Without it, and with no ``suspend_dispatch``, an input read in the main thread stops the screen, stops the
  process and starts the screen again when the process continues.
  When the stop fails, the screen stays stopped and the error leaves the read.
- With ``suspend_dispatch``, the screen stops and calls it in the screen's thread with a
  :class:`~urwid.display.raw.SuspendRequest`.
  The loop then goes on without the screen: alarms and :meth:`~urwid.MainLoop.call_from_thread` run, but no input
  is read, no resize is reported and nothing is drawn.
- Without the handler and with no way to hand it over, such as a read in another thread without
  ``suspend_dispatch``, the request is dropped with a warning.

The main thread claims the request with a ``with`` block at a point where its own work may stop,
puts the terminal back as the process found it, and stops the process with
:meth:`~urwid.display.raw.SuspendRequest.stop_process`, which returns once the process is continued.
The screen starts again once the block ends, runs the restart callbacks, and draws the whole screen.
A block that raises, or calls :meth:`~urwid.display.raw.SuspendRequest.keep_stopped`, leaves the screen stopped,
so it does not draw on a terminal that was not given back whole.
The loop keeps running without input; the application takes the terminal back once it is whole by calling the
screen's :meth:`~urwid.display.raw.Screen.start` in the loop's thread, for example through
:meth:`~urwid.MainLoop.call_from_thread`.
A request that is not claimed within five seconds expires, and the screen takes the terminal back by itself::

    pending: collections.deque[urwid.display.raw.SuspendRequest] = collections.deque()

    wake_r, wake_w = os.pipe()  # the main thread's blocking waits select on wake_r
    os.set_blocking(wake_r, False)
    os.set_blocking(wake_w, False)


    def dispatch(request: urwid.display.raw.SuspendRequest) -> None:  # screen's thread; must not block
        request.add_restart_callback(apply_tty_key_policy)
        pending.append(request)
        with contextlib.suppress(BlockingIOError):  # a full pipe already holds a wake-up
            os.write(wake_w, b"\0")


    screen = urwid.display.raw.Screen(install_signal_handlers=False, suspend_dispatch=dispatch)
    signal.signal(signal.SIGTSTP, lambda _signum, _frame: screen.request_suspend())


    def at_safe_point() -> None:  # main thread, between operations
        with contextlib.suppress(BlockingIOError):  # drained before the deque is read: a later request writes again
            while os.read(wake_r, 4096):
                pass
        while pending:
            request = pending.popleft()
            with request as claimed:
                if claimed:
                    try:
                        put_descriptors_back()  # inside the block: a partial restore is undone too
                        request.stop_process()
                    finally:
                        redirect_descriptors()

Nothing is claimed in a signal handler, because a handler interrupts the main thread in the middle of an
operation; a :class:`collections.deque` is used rather than :class:`queue.Queue`, whose lock the interrupted
thread may hold.
A handler that only sets a flag does not end a blocking call, which Python retries, so the main thread's blocking
waits include the wake-up descriptor when the process has to stop promptly.
A key binding can ask for the suspend too: with the suspend key turned off, Ctrl+Z arrives as ``'ctrl z'``,
and the application's ``unhandled_input`` calls :meth:`~urwid.display.raw.Screen.request_suspend` for it.


Log Records From Any Thread
---------------------------

:mod:`urwid.log_handler` has two :class:`logging.Handler` classes that show log
records in widgets and make that hand-over themselves.
:class:`~urwid.log_handler.ListWalkerHandler` appends each record as a row to a
list walker, and :class:`~urwid.log_handler.NotificationsHandler` posts it to
:class:`Notifications` with the record's :class:`Severity`.
A record is formatted on the thread that logs it and shown on the loop's thread::

    walker = urwid.SimpleFocusDequeWalker([], maxlen=1000, follow_end=True)
    loop = urwid.MainLoop(urwid.ListBox(walker))
    handler = urwid.log_handler.ListWalkerHandler(walker, loop=loop)
    logging.getLogger().addHandler(handler)

    with loop.start():
        handler.resume()
        loop.event_loop.run()

Records logged while the loop does not run are held, up to ``max_pending``, the
oldest dropped first.
They are shown after :meth:`~urwid.log_handler.ListWalkerHandler.resume`, which
the application calls once at the start of each run: :meth:`MainLoop.stop`
drops the call that would have shown them.
``loop.set_alarm_in(0, lambda _loop, _data: handler.resume())`` before
:meth:`MainLoop.run` does the same, but an error it raises is only logged.

Both handlers need :meth:`MainLoop.call_from_thread`, so an event loop that can
watch files.
On one that cannot, such as :class:`AsyncioEventLoop` on asyncio's
``ProactorEventLoop``, the default on Windows, ``resume()`` raises
:exc:`RuntimeError` and the held records are never shown.

A widget callback that stops the loop, or reads the widget, calls
:meth:`~urwid.log_handler.ListWalkerHandler.flush` first, so the widget shows
every record logged before the call.
On any other thread ``flush()`` does nothing.

``close()``, which :func:`logging.shutdown` also calls, drops the held records
without touching the widget.

Each handler rejects the records of the ``urwid`` logger and its children with
its ``urwid_filter``.
urwid logs at ``DEBUG`` on each redraw and each alarm it sets, so a handler that
showed those records would log again on every record it shows, without end.
To show urwid's own warnings, raise the handler's level and then remove the
filter::

    handler.setLevel(logging.INFO)
    handler.removeFilter(handler.urwid_filter)


.. _event-loops:

Event Loops
===========

Urwid's event loop classes handle waiting for things for the
:class:`MainLoop`. The different event loops allow you to
integrate with Asyncio_, Trio_, Twisted_, Glib_, Tornado_, ZMQ_ libraries,
or use a simple ``selectors``-based loop.
Event loop classes abstract the particulars of waiting for input and
calling functions as a result of timeouts.

You will typically only have a single event loop in your application, even if
you have more than one :class:`MainLoop` running.

You can add your own files to watch to your event loop, with the
:meth:`watch_file() <SelectEventLoop.watch_file>` method.
Using this interface gives you the special handling
of :exc:`ExitMainLoop` and other exceptions when using Glib_, Twisted_ or
Tornado_ callbacks.

.. _Asyncio: https://docs.python.org/3/library/asyncio.html
.. _Trio: https://trio.readthedocs.io/
.. _Twisted: http://twistedmatrix.com/trac/
.. _Glib: http://developer.gnome.org/glib/stable/
.. _Tornado: http://www.tornadoweb.org/
.. _ZMQ: https://pyzmq.readthedocs.io/en/latest/

``SelectEventLoop``
-------------------

This event loop is based on the ``selectors`` module. This is the default
event loop created if none is passed to :class:`MainLoop`.

::

    # same as urwid.MainLoop(widget, event_loop=urwid.SelectEventLoop())
    loop = urwid.MainLoop(widget)

.. seealso::

  :class:`SelectEventLoop reference <SelectEventLoop>`

``AsyncioEventLoop``
--------------------

This event loop integrates with the asyncio module in Python.

::

    evl = urwid.AsyncioEventLoop()  # the running asyncio loop, or a new SelectorEventLoop of its own
    loop = urwid.MainLoop(widget, event_loop=evl)

.. note::

    In case of multithreading or multiprocessing usage required, do not use executor directly!
    Use instead method :meth:`run_in_executor` of :class:`AsyncioEventLoop`,
    which forward API of the same method from asyncio Event Loop run_in_executor_.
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

    For input handling, selectors based logic is used.
    Under Windows OS only `SelectorEventLoop`_ is supported.

.. note:: `uvloop` event loop is not supported officially.

.. _run_in_executor: https://docs.python.org/3/library/asyncio-eventloop.html#asyncio.loop.run_in_executor
.. _SelectorEventLoop: https://docs.python.org/3/library/asyncio-eventloop.html?highlight=selectoreventloop#asyncio.SelectorEventLoop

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

This event loop uses Twisted's reactor. It has been set up to emulate
:class:`SelectEventLoop`'s behaviour and will start the
reactor and stop it on an error. This is not the standard way of using
Twisted's reactor, so you may need to modify this behaviour for your
application.

::

    loop = urwid.MainLoop(widget, event_loop=urwid.TwistedEventLoop())

.. note::

    In case of threading usage required, please use twisted deferToThread_ method. It supports callbacks if needed.
    Executors from `concurrent.futures` are not supported.

.. _deferToThread: https://docs.twisted.org/en/stable/core/howto/threading.html#getting-results

.. seealso::

  :class:`TwistedEventLoop reference <TwistedEventLoop>`

``GLibEventLoop``
-----------------

.. deprecated:: 4.1.7
    This API will be removed in version 6.0.

This event loop uses GLib's event loop. This is useful if you are building an
application that depends on DBus events, but don't want to base your
application on Twisted.

::

    loop = urwid.MainLoop(widget, event_loop=urwid.GLibEventLoop())

.. seealso::

  :class:`GLibEventLoop reference <GLibEventLoop>`

``TornadoEventLoop``
--------------------

This event loop integrates with Tornado.

::

    from tornado.ioloop import IOLoop
    evl = urwid.TornadoEventLoop(IOLoop())
    loop = urwid.MainLoop(widget, event_loop=evl)

.. note::

    In case of multithreading or multiprocessing usage required, do not use executor directly!
    Use instead method :meth:`run_in_executor` of :class:`TornadoEventLoop`,
    which forward API of the same method from `tornado.ioloop.IOLoop` (and internally use asyncio run_in_executor_).
    A worker running there hands its results to the widgets with :meth:`MainLoop.call_from_thread`.

.. seealso::

  :class:`TornadoEventLoop reference <TornadoEventLoop>`

``ZMQEventLoop``
----------------

This event loop integrates with 0MQ.

::

    evl = urwid.ZMQEventLoop()
    loop = urwid.MainLoop(widget, event_loop=evl)

.. seealso::

  :class:`ZMQEventLoop reference <ZMQEventLoop>`
