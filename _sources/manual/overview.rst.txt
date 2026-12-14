Library Overview
================

.. currentmodule:: urwid

Urwid is a console user interface library for `Python`_. Urwid offers an
alternative to using Python's curses module directly and handles many of the
difficult and tedious tasks for you.

.. _Python: https://www.python.org/

.. image:: images/architecture.png
   :alt: Architecture diagram: the terminal, the display module, the main loop, the event loop and the widget tree
         with its canvas cache. The architecture chapter describes each call between them.

Each Urwid component is loosely coupled and designed to be extended by the
user. :ref:`architecture` shows how the components work together:
how input reaches the widgets, how widgets are sized, and how a change reaches the screen.

:ref:`Display modules <display-modules>` accept :ref:`user input <user-input>`
and convert escape sequences to lists of keystrokes and mouse events.
They also draw the screen contents and convert the attributes used in rendered canvases
to the colors that appear on screen.

The included widgets are simple building blocks and examples that try not to
impose a particular style of interface.
It may be helpful to think of Urwid as a console widget construction set
rather than a finished UI library like GTK or Qt.
The :class:`Widget base class <Widget>` describes the widget interface,
and :ref:`widget layout <widget-layout>` describes how widgets are nested and arranged on the screen.

Most of what any console user interface displays is text.
Urwid supports a number of :ref:`text encodings <text-encodings>`
and comes with a configurable :ref:`text layout <text-layout>`
that handles most of the common alignment and wrapping modes.
If you need more flexibility, you can write your own text layout classes.

Urwid supports a range of common :ref:`display attributes <display-attributes>`,
including 24-bit and 256-color foreground and background settings, bold,
underline and standout settings for displaying text. Not all of these are
supported by all terminals, so Urwid helps you write applications that support
different color modes depending on what the user's terminal supports and what
they choose to enable.

Besides the basic building blocks, Urwid includes more advanced widgets:

- :class:`Table` for tabular data, and :class:`Tabs` and :class:`Collapsible` to show one part of a screen at a
  time.
- :class:`ActionMenu`, :class:`DropDown`, :class:`PopUpLauncher` and :class:`OverlayStack` for menus, pop-ups and
  dialogs.
- :class:`Scrollable` with :class:`ScrollBar` and :class:`HorizontalScrollBar` for content larger than the screen.
- :class:`FileChooser` to pick a file, :class:`Notifications` for messages, and :class:`Spinner` for activity.
- :class:`Terminal` to run another program inside a widget.

:class:`CheckBox`, :class:`RadioButton` and :class:`Button` symbols can be
customized, and text may contain tab characters aligned to configurable tab stops.

:class:`ListBox` is one of Urwid's most capable widgets.
You control the :ref:`listbox contents <listbox-contents>`
with a built-in list walker class or with one you write yourself.
This makes it suitable for scrolling through long lists, and for lists with nesting, folding and similar features.

Widgets render to canvases, which the :ref:`canvas cache <canvas-cache>` keeps
while they are on screen and until the widget changes, so redrawing the screen
after a change renders only what changed.

Urwid's :ref:`main loop <main-loop>` simplifies handling input and updating the screen.
It runs on one of :ref:`the event loops <event-loops>`, which are Urwid's own loop and the asyncio, Trio, Twisted,
Tornado, ZMQ and deprecated GLib loops, so an application can run Urwid next to its other work.
Work done in other threads is handed to the loop's thread with :meth:`MainLoop.call_from_thread`.

:ref:`Themes <themes>` give an application named color sets, and
:ref:`testing` shows how to test widgets and whole applications without a terminal.
