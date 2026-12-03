Display Modules
===============

.. currentmodule:: urwid

.. autoclass:: BaseScreen

.. autoclass:: urwid.display.PaletteEntrySpecs

RAW display
-----------

.. module:: urwid.display.raw

.. autoclass:: Screen

On POSIX systems, the suspend that the screen hands to the application (see :ref:`suspend-off-main-thread`):

.. autoclass:: SuspendRequest
   :members: stop_process, keep_stopped, add_restart_callback, outcome
   :special-members: __enter__, __exit__

.. autoclass:: SuspendReply
   :members:
   :undoc-members:

.. autoclass:: SuspendOutcome
   :members:
   :undoc-members:

Curses display
--------------

.. module:: urwid.display.curses

.. autoclass:: Screen

WEB display
-----------

.. module:: urwid.display.web

.. autoclass:: Screen

.. autodata:: MAX_LINE_LENGTH

.. autodata:: MAX_INITIAL_READ

WebSocket display
-----------------

.. module:: urwid.display.websocket

.. autoclass:: Screen
    :members: feed, close, closed

.. autoclass:: Transport
    :members:

.. autoexception:: InvalidMessageError

.. autofunction:: html_page

.. autodata:: STATIC_FILES
    :no-value:

.. autoclass:: StaticFile
    :members:

.. autodata:: MAX_COLS

.. autodata:: MAX_ROWS

.. autodata:: MAX_MESSAGE_LENGTH

.. autodata:: MAX_PENDING_INPUT

HTML fragment
-------------

.. module:: urwid.display.html_fragment

.. autoclass:: HtmlGenerator

.. autofunction:: screenshot_init

.. autofunction:: screenshot_collect

LCD display
-----------

.. module:: urwid.display.lcd

.. autoclass:: LCDScreen

.. autoclass:: CFLCDScreen

.. autoclass:: CF635Screen

.. autoclass:: KeyRepeatSimulator
