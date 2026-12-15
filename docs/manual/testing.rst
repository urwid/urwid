.. _testing:

*********************
  Testing Widgets
*********************

.. currentmodule:: urwid.testing

A widget renders to a canvas and handles keys and mouse events through plain method calls, so a test needs no
terminal.
The :mod:`urwid.testing` module collects the helpers that such tests would otherwise each write again.
It is not imported by ``urwid``, so the examples below start with::

    >>> from urwid.testing import (
    ...     ScriptedScreen,
    ...     VirtualClockEventLoop,
    ...     attrs_for_text,
    ...     check_attribute_redraw,
    ...     check_redraw,
    ...     check_sizing,
    ...     collect_and_count_alive,
    ...     press,
    ...     render_runs,
    ...     render_text,
    ... )

Every check raises :exc:`AssertionError` with a message that names the call and the mismatch, and the module
imports no test framework, so the helpers work with ``unittest``, pytest or any other runner.

Rendering
=========

:func:`render_text` renders a widget and returns its rows as text, and :func:`render_runs` returns each row as
``(attr, text)`` runs::

    >>> from urwid import Text
    >>> render_text(Text("ab cd"), (3,))
    ['ab ', 'cd ']
    >>> render_runs(Text([("bold", "Hi"), "!"]), (3,))
    [[('bold', 'Hi'), (None, '!')]]

:func:`attrs_for_text` returns the attributes of the runs that contain a text, to check how one label is drawn
without spelling out the whole row::

    >>> attrs_for_text(Text([("bold", "Hi"), "!"]), (3,), "Hi")
    frozenset({'bold'})

:func:`resolve_attr` and :func:`resolve_runs` show the colors a screen with a given palette draws those attributes
with.

:func:`urwid.display.canvas_to_ansi` writes a rendered canvas as ANSI text in the colors a screen draws it with, with a
``colors`` argument to choose the number of colors.
The text can be compared with what :func:`urwid.ansi_parser.parse_ansi_text` reads back, or printed in a real
terminal to look at.

Sizing checks
=============

:func:`check_sizing` renders a widget at the degenerate and full sizes of each of its sizing modes, with focus off
and on, and checks that the canvas has the size the widget promised and a cursor inside it::

    >>> from urwid import Pile
    >>> check_sizing(Pile([Text("x")]))

The checks empty the canvas cache before every case, so they belong in tests, not in a running application.

Redraw checks
=============

A widget's canvas stays in the canvas cache until the widget calls ``_invalidate()``, so a change that forgets the
call leaves the old canvas on the screen.
:func:`check_redraw` renders a widget, makes a change, and checks that the cached canvas is gone and the next render
shows the expected rows.
The change may be to the widget itself or to one of its children, which reaches a container through the cache's
dependencies::

    >>> text = Text("a")
    >>> check_redraw(Pile([text]), (3,), lambda: text.set_text("b"), ["b  "])

:func:`check_attribute_redraw` sets one attribute of a rendered widget and checks that it then draws, and for a flow
size measures, as a widget built with that value.
It returns the widget, for checks of its own state::

    >>> from urwid import SolidFill
    >>> check_attribute_redraw(SolidFill, (2, 1), "fill_char", "y").fill_char
    'y'

Both empty the canvas cache before and after the check, so they belong in tests as well.

Leak checks
===========

A widget connected to signals or callbacks can be kept alive by them after the application drops it.
:func:`collect_and_count_alive` collects garbage until a pass frees nothing more, and counts the objects behind a
list of weak references that are still alive.
It repeats the collection because PyPy frees an object a weak reference callback released only in a later pass::

    >>> import weakref
    >>> refs = [weakref.ref(Text("dropped"))]
    >>> collect_and_count_alive(refs)
    0

Input
=====

:func:`press` sends keys and returns the ones the widget did not handle.
:func:`click` sends one mouse event with named arguments::

    >>> from urwid import Edit
    >>> press(Edit("> "), (10,), "a", "b", "esc")
    ['esc']

Pop-ups
========

A pop-up is drawn, and receives keys and mouse events, only inside a :class:`~urwid.PopUpTarget`
(see :ref:`pop-up-widgets`). A test wraps the widget in one itself and passes the wrapper to the helpers, so no main
loop is needed.
:attr:`~urwid.PopUpTarget.placements` then gives the position and size each open pop-up was drawn at::

    >>> from urwid import Filler, PopUpLauncher, PopUpTarget
    >>> class Launcher(PopUpLauncher):
    ...     def create_pop_up(self):
    ...         return Filler(Edit("> "))
    ...
    ...     def get_pop_up_parameters(self):
    ...         return {"left": 0, "top": 1, "overlay_width": 10, "overlay_height": 1}
    >>> launcher = Launcher(Text("launcher"))
    >>> target = PopUpTarget(Filler(launcher, valign="top"))
    >>> launcher.open_pop_up()
    >>> press(target, (20, 3), "a", "b")
    []
    >>> render_text(target, (20, 3), focus=True, strip=True)
    ['launcher', '> ab', '']
    >>> [(left, top, width, height) for _widget, left, top, width, height in target.placements]
    [(0, 1, 10, 1)]

Whole applications
==================

:class:`ScriptedScreen` stands in for the terminal of a :class:`~urwid.MainLoop`. It returns a fixed screen size,
feeds scripted batches of input, stops the loop once they are used up, and records every distinct frame drawn::

    >>> from urwid import MainLoop
    >>> screen = ScriptedScreen(size=(6, 1), inputs=[["a", "b"], ["backspace"]])
    >>> MainLoop(Filler(Edit("> ")), screen=screen).run()
    >>> screen.last_text
    ['> a   ']

Alarms
======

:class:`VirtualClockEventLoop` runs the alarms of a :class:`~urwid.MainLoop` on a clock of its own.
:meth:`~VirtualClockEventLoop.advance` moves that clock ahead and fires every alarm that comes due on the way,
so a widget that expires, blinks or polls is tested without waiting for it::

    >>> from urwid import Notifications, SolidFill
    >>> event_loop = VirtualClockEventLoop()
    >>> loop = MainLoop(SolidFill(), screen=ScriptedScreen(), event_loop=event_loop)
    >>> notifications = Notifications(loop=loop, timeout=5)
    >>> _ = notifications.notify("saved")
    >>> event_loop.advance(5)
    >>> notifications.notifications
    ()

When a test needs the state after everything an application has scheduled, rather than at a chosen time,
:meth:`~VirtualClockEventLoop.run_until_idle` fires the alarms until none is pending and returns with the clock at the
last one.
Its ``pause`` argument watches the files for that many seconds of real time before each jump of the clock,
so a worker thread polled by an alarm can hand back its result through :meth:`~urwid.MainLoop.call_from_thread`.

:meth:`~urwid.MainLoop.call_from_thread` needs a started loop, and a scripted screen ends a started loop once its
input is used up. ``ScriptedScreen(inputs=None)`` is unscripted: it feeds no input and never ends the loop, so a
loop started with :meth:`~urwid.MainLoop.start` keeps serving alarms, watched files and calls from other threads
under :meth:`~VirtualClockEventLoop.run_until_idle`, while the screen records the frames drawn::

    >>> import threading
    >>> event_loop = VirtualClockEventLoop()
    >>> text = Text("")
    >>> screen = ScriptedScreen(size=(5, 1), inputs=None)
    >>> loop = MainLoop(Filler(text), screen=screen, event_loop=event_loop)
    >>> with loop.start():
    ...     worker = threading.Thread(target=loop.call_from_thread, args=(text.set_text, "done"))
    ...     worker.start()
    ...     worker.join()
    ...     _ = loop.set_alarm_in(1, lambda *_: text.set_text("later"))
    ...     event_loop.run_until_idle(pause=0.01)
    >>> [frame.decoded_text for frame in screen.canvases]
    [('done ',), ('later',)]

The clock belongs to the loop.
A widget that reads ``time.monotonic`` itself, such as :class:`~urwid.Spinner` choosing its frame,
does not see it move.

An application that runs its :class:`~urwid.MainLoop` on :class:`~urwid.AsyncioEventLoop` uses
:class:`VirtualClockAsyncioLoop` instead: an :mod:`asyncio` event loop whose clock jumps to the next timer, so the
alarms, :func:`asyncio.sleep` and :func:`asyncio.timeout` run without real delays.
Pass it as the loop factory of :class:`asyncio.Runner`::

    >>> import asyncio
    >>> from urwid.testing import VirtualClockAsyncioLoop
    >>> from urwid import AsyncioEventLoop
    >>> async def main() -> str:
    ...     text = Text("")
    ...     loop = MainLoop(Filler(text), screen=ScriptedScreen(inputs=None), event_loop=AsyncioEventLoop())
    ...     with loop.start():
    ...         _ = loop.set_alarm_in(60, lambda *_: text.set_text("a minute later"))
    ...         await asyncio.sleep(60)
    ...     return text.text
    >>> with asyncio.Runner(loop_factory=VirtualClockAsyncioLoop) as runner:
    ...     runner.run(main())
    'a minute later'

With no timer scheduled the loop waits for its files in real time, so a call from another thread, such as
:func:`asyncio.run_coroutine_threadsafe` or :meth:`~urwid.MainLoop.call_from_thread`, wakes it.
With ``pause``, the loop watches its files for that many seconds of real time before each jump of the clock, so a
thread can answer before a timer that is due later.
Each run of the loop raises :exc:`TimeoutError` after its ``timeout`` of real time, so a test that would wait forever
fails instead.

To keep the frames as HTML for documentation instead, use :class:`urwid.display.html_fragment.HtmlGenerator`.
