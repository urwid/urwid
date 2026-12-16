Display Modules
===============

.. currentmodule:: urwid

.. autoclass:: BaseScreen

.. autoclass:: urwid.display.PaletteEntrySpecs

.. autoclass:: urwid.display.PixelMouseEvent

RAW display
-----------

.. module:: urwid.display.raw

.. autoclass:: Screen

   .. automethod:: set_terminal_properties
   .. autoproperty:: terminal_properties
   .. autoproperty:: terminal_default_colors
   .. autoproperty:: cell_size
   .. automethod:: modify_terminal_palette
   .. automethod:: reset_default_terminal_palette
   .. automethod:: set_title
   .. automethod:: copy_to_clipboard
   .. automethod:: set_progress
   .. automethod:: set_cursor_shape
   .. automethod:: bell
   .. automethod:: notify
   .. automethod:: notify_resize
   .. automethod:: tty_signal_keys

The terminal the screen draws for, as :class:`urwid.display.TerminalProperties` (see `ANSI text`_):

.. autofunction:: detect_terminal_properties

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
    :members: terminal_properties

WEB display
-----------

.. module:: urwid.display.web

.. autoclass:: Screen
    :members: set_cursor_shape, terminal_properties

.. autodata:: MAX_LINE_LENGTH

.. autodata:: MAX_INITIAL_READ

WebSocket display
-----------------

.. module:: urwid.display.websocket

.. autoclass:: Screen
    :members: feed, close, closed, set_title, set_cursor_shape, bell, notify, copy_to_clipboard, set_progress,
        cell_size, terminal_properties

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

Several screens
---------------

.. module:: urwid.display.multi

.. autoclass:: Screen
    :members: screens, attach, detach, view_origin, screen_failed, get_cols_rows, draw_screen, erase_frame,
        terminal_default_colors, set_title, set_progress, bell, notify, copy_to_clipboard, notify_resize,
        tty_signal_keys
    :inherited-members: BaseScreen

ANSI text
---------

.. currentmodule:: urwid.display

The properties of the terminal the text is written for:

.. autoclass:: TerminalProperties
   :members:

.. autofunction:: attr_spec_to_sgr

.. autofunction:: markup_to_ansi

.. autofunction:: canvas_to_ansi

HTML text
---------

.. autofunction:: canvas_to_html

SVG image
---------

.. autofunction:: canvas_to_svg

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

Themes
------

.. automodule:: urwid.display.theming
   :no-members:

.. autodata:: PACKAGE

.. autodata:: COLOR_ROLES

.. autodata:: ROLES

.. autodata:: ROLE_PREFIX

.. autodata:: SYNTAX_ROLES

.. autodata:: DEFAULT_SYNTAX_ROLES
   :no-value:

.. autodata:: SYNTAX
   :no-value:

.. autodata:: PaletteEntry

.. autoclass:: Theme
   :members: name, colors, basic, syntax, syntax_roles, extra_roles, extra_colors, extend, color, palette,
      syntax_palette, token_attr

.. autoclass:: BasicColors

.. autoclass:: SyntaxStyle

.. autoclass:: Highlighter
   :special-members: __call__

.. autoclass:: Lexer
   :members:

.. autofunction:: available

.. autofunction:: load

The themes urwid ships:

.. module:: urwid.display.themes.catppuccin_mocha

.. autodata:: THEME
   :no-value:

.. module:: urwid.display.themes.catppuccin_latte

.. autodata:: THEME
   :no-value:

.. module:: urwid.display.themes.monokai_dark

.. autodata:: THEME
   :no-value:

.. module:: urwid.display.themes.monokai_light

.. autodata:: THEME
   :no-value:

.. module:: urwid.display.themes.linux

.. autodata:: THEME
   :no-value:
