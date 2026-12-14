.. _architecture:

****************
  Architecture
****************

.. currentmodule:: urwid

This chapter shows how the parts of Urwid work together:
how a key the user presses reaches a widget, and how a change to a widget reaches the screen.
The chapters after it describe each part in detail.

Components
==========

.. image:: images/architecture.png
   :alt: Architecture diagram.
         The terminal sends input bytes to the display module.
         The display module sends key names and mouse events to the main loop.
         The main loop calls keypress(size, key), mouse_event(...) and render(size, focus) on the topmost widget
         of the widget tree.
         The widget tree returns an unhandled key, or a rendered canvas, to the main loop.
         The widgets keep their canvases in the canvas cache, by widget, size and focus, until _invalidate().
         The main loop calls draw_screen(size, canvas) on the display module,
         and the display module writes escape sequences to the terminal.
         The event loop tells the display module that input is ready.
         It runs the main loop's alarms, watched files and calls from other threads,
         and tells the main loop when it goes idle.

The :ref:`display module <display-modules>` owns the terminal.
It sets the terminal up, turns the bytes it reads into key names and mouse events,
and turns a rendered canvas into the escape sequences that draw it.
It also holds the palette, which says how each display attribute name is drawn.

The :ref:`event loop <event-loops>` waits for something to do:
input on the screen's descriptors, an alarm, a watched file, or a call handed over from another thread.
Urwid has its own :class:`SelectEventLoop` and wraps asyncio, Trio, Twisted, Tornado, ZMQ and the deprecated GLib loop,
so an application can run Urwid next to other work on the same loop.

The :ref:`main loop <main-loop>` connects the two to the widgets.
It hands input to the topmost widget, calls :meth:`MainLoop.unhandled_input` with what the widgets did not handle,
and draws the screen when the event loop goes idle and the screen is started.

The :doc:`widgets <widgets>` form a tree.
The main loop knows only the topmost widget.
Each container widget knows its children and passes input and sizes down to them.

One Pass Through the Loop
=========================

Each time the screen has input, the main loop does the following, in the event loop's thread:

1. The screen reads the available bytes and decodes them into a list of keys:
   key names such as ``'a'``, ``'ctrl x'`` or ``'page down'``, and mouse events such as
   ``('mouse press', 1, 10, 3)`` (see :ref:`user-input`).
   A change of the terminal size arrives as the key ``'window resize'``.
2. :meth:`MainLoop.input_filter` gets the whole list and returns the list to process.
3. :meth:`MainLoop.process_input` handles each key in turn:

   - ``'window resize'`` makes the loop read the screen size again before the next key.
   - A key name goes to ``keypress(size, key)`` of the topmost widget, if that widget is selectable.
   - A mouse event goes to ``mouse_event(size, event, button, col, row, focus=True)`` of the topmost widget.
   - Unhandled input goes to :meth:`MainLoop.unhandled_input`.
     An unhandled :kbd:`Ctrl+L` is the default exception.
     It clears the screen so the next draw repaints it.
   - Cursor position reports are skipped here.
     An input filter can read them before dispatch.

4. When the event loop is about to wait again, it calls :meth:`MainLoop.entering_idle`,
   which calls :meth:`MainLoop.draw_screen`:
   the topmost widget renders a canvas with ``render(size, focus=True)``,
   and the screen draws it with ``draw_screen(size, canvas)``.

The same draw follows an alarm, a watched file and a :meth:`MainLoop.call_from_thread` call,
so a callback changes widgets and does not draw anything itself.
A change made from code that the event loop does not run as one of these callbacks,
such as an asyncio task, calls :meth:`MainLoop.request_redraw` to be drawn.

The widgets can reuse their previous canvases (see `Canvases and the Cache`_ below).
The raw display skips a draw when it receives the same canvas at the same size, with no pending update.
When it receives a new canvas, it can skip rows that match the previous frame.

Sizes
=====

A widget does not store its size.
Its parent passes the size to every call that needs it: ``render()``, ``keypress()``, ``mouse_event()`` and
``rows()``.
The same widget can therefore be shown at two sizes at once, and a resize needs no notification.

A size has one of three forms, and each widget supports one or more of them (:meth:`Widget.sizing`):

======  ====================  ========================================================
Sizing  Size given            Who chooses the size
======  ====================  ========================================================
Box     ``(maxcol, maxrow)``  The parent chooses the width and height.
Flow    ``(maxcol,)``         The parent chooses the width. The widget returns
                              the height from ``rows((maxcol,))``.
Fixed   ``()``                The widget returns both dimensions from ``pack(())``.
======  ====================  ========================================================

The screen size is a box size, so the topmost widget must support box sizing.
Containers turn the size they get into sizes for their children:
:class:`Pile` gives each flow child the full width and asks how many rows it takes,
and shares the rows that are left between its weighted children.
:class:`Columns` divides the available width among its children.
:class:`Filler` lets a flow widget fill a box size,
and :class:`BoxAdapter` lets a box widget take a flow size with a fixed height.
A widget given a size of a form it does not support raises :exc:`WidgetSizingError`.
:ref:`widget-layout` lists the sizing of every widget.

Input Goes Down the Focus Chain
===============================

Each container has a focus position, and the chain of focused children from the topmost widget down
leads to the widget that gets the keys.

``keypress(size, key)`` returns ``None`` when the widget handled the key, and the key otherwise.
A container first passes the key to its focused child,
and acts on the key only when the child returns it.
For example, :class:`Pile` moves the focus on an unhandled :kbd:`Down`.
A key that comes back from the topmost widget goes to :meth:`MainLoop.unhandled_input`.
Keys are compared through the :class:`CommandMap`, so that a widget asks for the command ``'cursor down'``
rather than for one key name.

A mouse event is routed by its position rather than by the focus.
A container passes it to the child under the pointer, with the coordinates relative to that child.
An :class:`Overlay` passes it only to its top widget,
and turns a press outside that widget into the ``'click outside'`` signal.
``mouse_event()`` returns ``True`` when the event was handled.

Keys reach the topmost widget only if its :meth:`Widget.selectable` returns ``True``,
and containers move the focus by keys or by a click only to selectable children.
A :class:`Pile` or a :class:`Columns` is selectable when any of its children is.

Canvases and the Cache
======================

``render(size, focus)`` returns a canvas:
the text of each row, and for each part of a row the display attribute it is drawn with.
A container builds its canvas from its children's canvases, which it references rather than copies.

By default, the :ref:`canvas cache <canvas-cache>` stores rendered canvases by widget, size and focus.
The cache holds weak references, so a canvas stays there while the canvas the screen shows still contains it.
A widget renders again when it calls ``self._invalidate()``, which removes its canvas
and every canvas built from it, up to the topmost widget.
It also renders again when no cached canvas exists for that size and focus.
A widget whose content changes calls ``_invalidate()``.
The widgets Urwid provides do so in their setters.
Other widgets can reuse their cached canvases if their size and focus stay the same.

Display Attributes and the Palette
==================================

A canvas usually carries attribute names, not colors.
:class:`Text` markup such as ``("error", "File not found")`` puts the name ``'error'`` on that text,
and :class:`AttrMap` replaces names, for example to draw the focused widget differently.

The screen looks each name up in its palette,
given as the ``palette`` argument of :class:`MainLoop` or registered with :meth:`BaseScreen.register_palette`.
A palette entry gives the name an :class:`AttrSpec` for each number of colors the terminal may have
(monochrome, 16, 88, 256 and 24-bit),
and the screen uses the one for the terminal it draws on and writes its escape sequence.
A :ref:`theme <themes>` builds palette entries from color roles, so that an application can switch themes.
:ref:`display-attributes` describes the palette entries and the color forms.

Signals
=======

Widgets report events through :doc:`signals </reference/signals>` rather than by calling the application directly.
For example, a :class:`Button` emits ``'click'``, and an :class:`Edit` emits ``'change'``.
The application connects a callback with :func:`connect_signal`.
A callback runs in the middle of input handling, so it changes widgets and leaves the drawing to the loop.

Threads
=======

Widgets and the screen belong to the thread that runs the event loop,
and they are not safe to use from any other thread.
Another thread hands its work over with :meth:`MainLoop.call_from_thread`,
which runs the call in the loop's thread and draws the screen after it.
:ref:`main-loop` describes the threading API and running Urwid inside another event loop.
