.. vim: set fileencoding=utf-8:

.. _user-input:

**************
  User Input
**************

.. currentmodule:: urwid

All input from the user is parsed by a display module and returned as a list.
The raw screen returns this list from ``get_input()`` or passes it to the callback
registered with :meth:`hook_event_loop() <display.raw.Screen.hook_event_loop>`, which :class:`MainLoop` uses.
Window resize events are also included in the user input.

The :class:`MainLoop` class takes this input and passes each item to the widget methods
:meth:`keypress() <Widget.keypress>` or :meth:`mouse_event() <Widget.mouse_event>`.
Functions passed to the :class:`MainLoop` constructor can filter the input, removing or altering it, before it is
passed to the widgets, and can catch input that no widget handled.
If the window was resized, :class:`MainLoop` queries the new display size and updates the screen.

There may be more than one keystroke or mouse event processed at a time, and
each is sent as a separate item in the list.

A terminal's reply to a cursor position query (``CSI 6 n``) is returned as a
``("cursor position", x, y)`` item, where ``(0, 0)`` is the top left of the
screen.
The raw screen sends this query itself in the terminal's normal buffer, to put mouse events on the frame's rows
(see :ref:`raw-screen-buffer`), and takes its own replies: those from the column, 17 or a later one,
that one of its queries was sent from.
Every other reply is returned, except one from the first 16 columns of the first row:
it has the form of F3 with modifiers, ``CSI 1 ; m R``, and is returned as that key.
An application that sends it takes the reply in its input filter.
:class:`MainLoop` passes the item to no widget and skips it.

.. _input-dispatch:

How Input Reaches the Widgets
=============================

:meth:`MainLoop.process_input` handles each item of the input in turn:

* A key goes to the :meth:`keypress() <Widget.keypress>` method of the topmost widget only when the topmost
  widget's :meth:`Widget.selectable` returns ``True``.
  Otherwise every key goes straight to :meth:`MainLoop.unhandled_input`.
* The topmost widget passes the key down its focus chain, as :ref:`architecture` describes,
  and returns it when no widget used it.
* A returned key that the shared ``urwid.command_map`` maps to ``'redraw screen'``, :kbd:`Ctrl+L` by default,
  makes the screen repaint all of itself on the next draw.
  Any other returned key goes to :meth:`MainLoop.unhandled_input`.
* A mouse event goes to the topmost widget whether or not it is selectable, as :ref:`mouse-routing` describes.
  An event that no widget handled goes to :meth:`MainLoop.unhandled_input` as its tuple.
* A ``'window resize'`` goes to no widget and not to :meth:`MainLoop.unhandled_input`.

An ``unhandled_input`` function therefore receives the mouse event tuples and the special keys that no widget used,
such as ``'focus in'`` and ``'begin paste'`` (see :ref:`paste-and-focus`), along with the keys the user typed.
It returns ``True`` for the input it handled, and ignores the rest.

.. _keyboard-input:

Keyboard Input
==============

A user's terminal does not send every keystroke to the program, and which keys it sends varies from terminal to
terminal.
Urwid reports every key that is sent.

============= =================
Key pressed   Input returned
============= =================
H             ``'h'``
SHIFT+H       ``'H'``
SPACE         ``' '``
ENTER         ``'enter'``
UP            ``'up'``
PAGE DOWN     ``'page down'``
F5            ``'f5'``
SHIFT+F5      ``'shift f5'``
CTRL+SHIFT+F5 ``'shift ctrl f5'``
ALT+J         ``'meta j'``
============= =================

A control sequence that Urwid does not recognize is returned as a single key holding the characters after
``ESC [``, so that its characters are not received as typed text.
For example, ``ESC [ 1;2X`` returns ``'<csi 1;2X>'``.

Non-ASCII characters are returned as strings, whatever the :ref:`text encoding <text-encodings>`.
Input in a non-UTF-8 encoding is decoded with that encoding.
A byte that is not a character of a non-UTF-8 encoding is returned as the Latin-1 character with the same value.
These are returned as their value in angle brackets, so that they are not received as typed text:

* A byte that is not valid UTF-8, such as ``'<255>'``.
* A C1 control character, U+0080 to U+009F, in any encoding, such as ``'<155>'``.

=========== ==============
Key pressed Input returned
=========== ==============
é           ``'é'``
Ж           ``'Ж'``
カ          ``'カ'``
=========== ==============


.. _modifier-key-names:

Modifier Keys
-------------

A key pressed with modifiers is named by the key's name after one word per modifier, separated by spaces.
The modifier words always come in this order, whatever order the user pressed the modifiers in:

#. ``shift``
#. ``meta``
#. ``ctrl``
#. ``super``
#. ``hyper``

``meta`` stands for both the Alt key and the Meta key.
In the legacy encodings a terminal sends Alt with a key as ``ESC`` followed by the key.
The kitty keyboard protocol reports Alt and Meta as separate modifiers, but Urwid names both ``meta`` there too,
so an application cannot tell them apart.
``super`` and ``hyper`` arrive only with the kitty keyboard protocol, as :ref:`extended-keys` describes.

Examples of composed names:

* ``'meta x'`` for :kbd:`Alt+X`.
* ``'meta ctrl a'`` for :kbd:`Ctrl+Alt+A`.
* ``'shift meta home'`` for :kbd:`Shift+Alt+Home`.
* ``'shift meta ctrl up'`` for :kbd:`Ctrl+Alt+Shift+Up`.
* ``'ctrl super a'`` for :kbd:`Super+Ctrl+A` with the kitty keyboard protocol.

An application that compares keys writes the modifier words in this order, since ``'ctrl meta a'`` never arrives.


.. _extended-keys:

Extended Keys
-------------

In the legacy encodings several keys send the same bytes: CTRL+I is TAB,
CTRL+M and CTRL+ENTER are ENTER, CTRL+[ is ESC. Terminals that implement the
`kitty keyboard protocol <https://sw.kovidgoyal.net/kitty/keyboard-protocol/>`_
or xterm's *modifyOtherKeys* can report these keys apart. The raw display turns
this on when it is created with ``extended_keys=True``::

    screen = urwid.display.raw.Screen(extended_keys=True)

The screen then asks the terminal for both protocols and turns on the one the
terminal answers for, preferring the kitty keyboard protocol.
It does not wait for the answer.
Keys typed before the answer arrives are reported as they are without either protocol.
The state the terminal had is restored when the screen stops.
Which protocols the terminal supports is kept in ``screen.modes.kitty_keyboard`` and
``screen.modes.modify_other_keys``.

=============== ====================== ===================
Key pressed     Legacy input           Extended input
=============== ====================== ===================
CTRL+I          ``'tab'``              ``'ctrl i'``
CTRL+M          ``'enter'``            ``'ctrl m'``
CTRL+ENTER      ``'enter'``            ``'ctrl enter'``
SHIFT+ENTER     ``'enter'``            ``'shift enter'``
CTRL+SHIFT+TAB  ``'shift tab'``        ``'shift ctrl tab'``
CTRL+/          ``'ctrl _'``           ``'ctrl /'``
CTRL+SHIFT+A    ``'ctrl a'``           ``'ctrl A'``
ALT+SHIFT+A     ``'meta A'``           ``'meta A'``
=============== ====================== ===================

A shifted letter or symbol is named by the character it types, as the legacy
encodings name it. The kitty keyboard protocol also reports the *super* and
*hyper* modifiers, as the ``'super '`` and ``'hyper '`` prefixes, and its ESC key
arrives without the short wait an escape sequence needs.

.. note::

   With either protocol on, the terminal sends CTRL+C, CTRL+Z and CTRL+\\ as ``'ctrl c'``, ``'ctrl z'`` and
   ``'ctrl \'`` keys, so they do not raise ``SIGINT``, suspend the program or raise ``SIGQUIT``.
   An application that turns on extended keys handles these keys itself.
   For ``'ctrl z'`` it calls the raw screen's ``request_suspend()``, as :ref:`suspend-off-main-thread` describes.

The keys a :class:`Terminal` widget sends to its child are described in :ref:`terminal-keys`.


.. _flow-control-keys:

Flow Control Keys
-----------------

By default the tty treats CTRL+S and CTRL+Q as XOFF and XON.
CTRL+S stops the terminal output until CTRL+Q resumes it, and the application never receives either key.
To receive them as ``'ctrl s'`` and ``'ctrl q'``, unmap them from flow control with the screen's
``tty_signal_keys()`` method before the main loop starts, and put the old settings back once it ends::

    screen = urwid.display.raw.Screen()
    loop = urwid.MainLoop(widget, screen=screen)
    old_keys = screen.tty_signal_keys(start="undefined", stop="undefined")
    try:
        loop.run()
    finally:
        if old_keys:
            screen.tty_signal_keys(*old_keys)

CTRL+V, CTRL+O and CTRL+Y need no such call.
The raw and curses displays turn the ``IEXTEN`` line discipline extensions off themselves, as the
:class:`~urwid.display.raw.Screen` documentation describes.

The screen does not undo the change when it stops, which is what the
``finally`` block is for. A shell such as bash puts its own tty settings back
when CTRL+Z suspends the program, so after a resume CTRL+S and CTRL+Q are flow
control again, unless the keys were set with ``keep=True``: the screen then sets
them again each time it starts, the restart after a resume included, until a call
with ``keep=False`` sets the keys it names and stops keeping them.
A change made while the screen runs is undone by its stop, since each start saves
the keys the terminal has then.
``tty_signal_keys()`` returns ``None`` when the input is not a tty. Passing
``intr``, ``quit`` and ``susp`` as ``"undefined"`` too stops CTRL+C, CTRL+\\
and CTRL+Z from raising signals, as ``examples/input_test.py`` does.


.. _paste-and-focus:

Bracketed Paste and Focus Reports
---------------------------------

The raw display turns on two terminal modes by default:

* Bracketed paste (DEC private mode 2004).
  The terminal sends a ``'begin paste'`` key before text the user pastes and an ``'end paste'`` key after it.
  The pasted text itself arrives as ordinary keys between them, with a line break as ``'enter'``.
* Focus reporting (DEC private mode 1004).
  The terminal sends a ``'focus in'`` key when its window gets the keyboard focus and a ``'focus out'`` key when
  the window loses it.

With the default ``bracketed_paste_mode=None`` and ``focus_reporting=None``, the screen asks the terminal with a
DECRQM query whether it supports each mode, and turns the mode on when the terminal answers that it does.
It does not wait for the answer.
A terminal that does not answer never sends these keys.
The screen turns both modes off when it stops.
The curses display does not turn on either mode.
The WebSocket display reports focus changes of the browser window with ``focus_reporting=True``,
see :ref:`websocket-display`.

These keys reach the widgets in the focus chain like any other key.
Of the widgets that come with Urwid, only :class:`Terminal` handles them:

* It sends ``'focus in'`` and ``'focus out'`` to its child program when the child turned focus reporting on,
  and returns them otherwise.
* It takes ``'begin paste'`` and ``'end paste'`` itself, and sends them to the child when the child turned
  bracketed paste on.

Every other widget returns them, so they reach :meth:`MainLoop.unhandled_input`.
An ``unhandled_input`` function that acts on single characters, such as ``'q'`` to quit, either ignores the keys
between ``'begin paste'`` and ``'end paste'`` or turns bracketed paste off,
so that pasted text that no widget takes does not run its commands::

    class App:
        def __init__(self):
            self.pasting = False

        def unhandled_input(self, key):
            if key in {"begin paste", "end paste"}:
                self.pasting = key == "begin paste"
                return True
            if self.pasting or key in {"focus in", "focus out"}:
                return True
            if key == "q":
                raise urwid.ExitMainLoop()
            return False

An application can also use the keys:
``'focus out'`` to pause an animation, or ``'begin paste'`` and ``'end paste'`` to insert a paste as one change.

To turn either mode off, or to turn it on without asking the terminal, pass ``False`` or ``True``::

    screen = urwid.display.raw.Screen(bracketed_paste_mode=False, focus_reporting=False)

With bracketed paste off, a paste arrives as typed keys with nothing to mark it.


.. _key-bindings:

Key Bindings
------------

The widgets that come with Urwid compare most keys through a :class:`CommandMap` rather than by name.
A command is a string, such as ``'cursor up'`` or ``'activate'``, that names what the widget does.
A widget looks the key up in its command map and acts on the command the key maps to.
For example, :class:`Button` emits ``'click'`` for any key that maps to ``'activate'``,
which are :kbd:`Space` and :kbd:`Enter` by default.

``urwid.command_map`` is one :class:`CommandMap` that every widget shares.
:class:`Widget` sets it as the class attribute ``_command_map``, which the widgets look keys up in.
The default bindings are listed in the :class:`CommandMap` reference.

To change a key for the whole application, change the shared map before the main loop starts.
Item assignment binds a key, replacing the command it had, and assigning ``None`` removes the key's binding::

    from urwid.command_map import Command

    urwid.command_map["ctrl f"] = Command.PAGE_DOWN
    urwid.command_map["ctrl b"] = Command.PAGE_UP
    urwid.command_map["esc"] = None

:meth:`CommandMap.bind` binds keys to a command too, but raises :exc:`ValueError` for a key that is already bound
to another command, so it does not take a key away from another command by mistake.

To change a key for one widget class only, give the class its own copy of the map::

    class VimListBox(urwid.ListBox):
        _command_map = urwid.command_map.copy()
        _command_map["k"] = Command.UP
        _command_map["j"] = Command.DOWN

The copy is taken when the class is defined, so later changes to the shared map do not reach it.
The class's own map applies to the keys that the class itself handles.
The widgets inside a :class:`ListBox` look keys up in their own maps, and the :class:`ListBox` gets only the keys
they return.

:class:`Edit` inserts a printable character before it looks the key up,
so a printable key such as ``'j'`` bound to a command still types the character while an :class:`Edit` has the
focus.
Bind such commands to keys with ``ctrl`` or ``meta``, or to keys that no widget in the focus chain types.

An application can bind keys to its own commands and look them up in its ``unhandled_input``.
:meth:`CommandMap.keys_for` returns the keys bound to a command, which a help screen or a footer can show:

>>> import urwid
>>> cm = urwid.CommandMap()
>>> cm.bind("quit", "q", "ctrl q")
>>> cm["ctrl q"]
'quit'
>>> cm.keys_for("quit")
('q', 'ctrl q')
>>> cm.keys_for("activate")
(' ', 'enter')

The standard commands are the members of the ``urwid.command_map.Command`` enumeration.
It is a string enumeration, so a member compares equal to its string.

.. list-table::
   :header-rows: 1

   * - Commands
     - Handled by
   * - ``'cursor up'``, ``'cursor down'``, ``'cursor left'``, ``'cursor right'``,
       ``'cursor page up'``, ``'cursor page down'``, ``'cursor max left'``, ``'cursor max right'``
     - Containers, :class:`ListBox` and :class:`Edit`.
   * - ``'activate'``
     - :class:`Button`, :class:`CheckBox`, :class:`RadioButton` and other controls.
       :kbd:`Enter` in an :class:`Edit` emits ``'submit'``.
   * - ``'menu'``
     - :class:`Edit`, which emits ``'cancel'``.
       :class:`Overlay`, which emits ``'menu'``.
       A :class:`PopUpLauncher` created with ``close_on_menu=True``, which closes its pop-up.
   * - ``'next selectable'``, ``'prev selectable'``
     - Containers created with ``select_navigation=True``, see :ref:`select-navigation`.
   * - ``'redraw screen'``
     - :class:`MainLoop`.
   * - The readline editing commands, ``'undo'``, ``'redo'``, ``'yank'``, ``'complete next'``,
       ``'complete previous'``, ``'toggle overwrite'``
     - :class:`Edit`, see :class:`CommandMap`.
   * - ``'next tab'``, ``'previous tab'``
     - :class:`Tabs`.

No key is bound to the editing commands or the tab commands by default.
An application that wants :kbd:`insert` to switch an :class:`Edit` between inserting and overwriting
binds it with ``command_map.bind(Command.TOGGLE_OVERWRITE, "insert")``; it is left unbound
because many applications use :kbd:`insert` for an action of their own.
:meth:`CommandMap.bind_readline` binds the usual readline keys to the editing commands.

.. _command-descriptions:

Help Text and Key Labels
~~~~~~~~~~~~~~~~~~~~~~~~

A command can carry a description, the text a help view shows for it.
:meth:`CommandMap.bind` takes it as ``description``,
and :meth:`CommandMap.describe` gives it to a command whose keys are bound elsewhere, such as a default command.
:meth:`CommandMap.help_rows` returns ``(command, keys, description)`` for each described command that has a key,
in the order the descriptions were first given.
:func:`key_label` turns a key name into the label people write:

>>> from urwid.command_map import Command
>>> cm = urwid.CommandMap()
>>> cm.bind("quit", "q", "ctrl q", description="Leave the program")
>>> cm.describe(Command.ACTIVATE, "Press the button in focus")
>>> for command, keys, description in cm.help_rows():
...     print(", ".join(urwid.key_label(key) for key in keys), "-", description)
q, Ctrl+Q - Leave the program
Space, Enter - Press the button in focus

A help view built this way lists the keys bound when it is drawn, so a key the application rebinds shows correctly,
and a command with no key is left out.
The command is in each row so that the application can leave out rows that do not apply on the current screen.

Urwid stores a description as it was given.
It never translates, joins, compares, sorts or measures it, and it adds no text of its own to a row,
so the application translates the help when it draws it.
With gettext, a description is marked for the extraction tool when it is bound and translated when the help is
drawn, as the gettext documentation describes for deferred translations::

    def N_(text: str) -> str:
        """Mark text for the extraction tool; it is translated when the help is drawn."""
        return text

    keys = urwid.command_map.copy()
    keys.bind("quit", "q", "ctrl q", description=N_("Leave the program"))

    def help_lines() -> list[tuple[str, str]]:
        return [
            (", ".join(urwid.key_label(key, translate=_) for key in bound), _(description))
            for _command, bound, description in keys.help_rows()
        ]

``xgettext -kN_`` and ``pybabel extract -k N_`` find the descriptions marked this way.
Another mechanism works the same way: a description can be a message key, such as ``"help-quit"``,
that the application looks up when it draws the row.

The language can change while the program runs, for example when its first screen asks for one.
The command map holds the untranslated text and ``help_lines()`` translates it each time it is called,
so after the application installs the new catalogue the next help is drawn in the new language.
Nothing in Urwid has to be rebuilt.

:func:`key_label` passes each English label it takes from :data:`KEY_LABELS` (``Ctrl``, ``Alt``, ``Page Up``)
to ``translate``; letters, digits and function keys are not passed to it.
The extraction tool does not read Urwid's source,
so an application that translates the key labels adds the values of :data:`KEY_LABELS` to its own catalogue.
``translate`` is also the place to show :kbd:`meta` as ``Meta`` instead of ``Alt``,
and ``joiner`` sets the text between the parts, ``+`` by default.

Lay the rows out by their width on the screen, which ``urwid.calc_width()`` measures, not by ``len()``:
a translation can hold wide characters.


.. _in-band-resize:

Window Resize
=============

A resize of the terminal is reported as a ``'window resize'`` item in the input,
after the keys typed before it. The application reads the new size with the
screen's ``get_cols_rows()`` method, which :class:`MainLoop` does for it.

The raw display learns about a resize from the ``SIGWINCH`` signal,
and also from the resize notifications of DEC private mode 2048, on terminals
that implement it, such as kitty, foot, ghostty, iTerm2 and contour. Such a
terminal sends the new size in the input stream itself, so the resize keeps its
exact place among the keys. The notifications also arrive over a connection that
carries no ``SIGWINCH`` and no size of the terminal device: a serial console,
telnet, or a raw socket. On Windows the console reports every resize in its
place among the keys without the mode. A resize made while the screen was
stopped, as while an external program used the terminal, is reported when the
screen starts again. On a terminal, except on Windows, the start that finds
such a resize asks for a status report (``CSI 5 n``), and the resize is reported
where the reply is among the keys. Input the terminal sent before the start,
such as a click still on its way over a slow connection, then comes before the
resize. The reply is not passed on. Without a reply within two seconds the
resize is reported before the next input.

The screen asks the terminal whether it supports the mode, and turns the mode on
when the terminal answers that it does. It does not wait for the answer. The raw
display keeps the answer in ``screen.modes.in_band_resize``. To skip the
question and force the mode on or off, pass ``in_band_resize``::

    screen = urwid.display.raw.Screen(in_band_resize=False)

``'window resize'`` and ``get_cols_rows()`` are the same for the application in
either case. A notification of the size the screen already has is not reported
again. Successive resizes with no input between them are one ``'window resize'``,
also over several reads, while the application has neither read the size nor
drawn a frame since the first. A screen whose ``get_cols_rows()`` is replaced,
as by a subclass, gets every resize. After a notification, ``get_cols_rows()``
returns the size it carried until the next ``SIGWINCH``, which makes the size of
the terminal device current again. The mode is turned off when the screen stops.

The curses display turns the mode on only when it is created with
``in_band_resize=True``, without asking the terminal.
Use it only with a terminal that supports the mode.
The mode stays on while ncurses suspends the program with CTRL+Z, so a terminal resized during the suspension
sends the notifications to the shell.

.. note::

   A program that writes its own sequence to reset the terminal after a crash
   adds ``ESC [ ? 2048 l`` to it, so the terminal stops sending the
   notifications to the shell.


.. _mouse-input:

Mouse Input
===========

Mouse input is sent as a (*event*, *button*, *x*, *y*) tuple.
*event* is a string describing the event.
If the *SHIFT*, *ALT* or *CTRL* keys are held when a mouse event is sent, *event* may be prefixed by
``'shift '``, ``'meta '`` or ``'ctrl '``.
*button* is a number, named by :class:`MouseButton`.
*x* and *y* are character coordinates starting from ``(0, 0)`` at the top-left of the screen.

Many terminals support the right mouse button and modifier keys poorly, and some users do not have a middle mouse
button, so an application should not rely on them.

The side buttons (8 and 9) reach the application only in some terminals:

* VTE-based terminals such as GNOME Terminal report them.
* Konsole does not.
* The terminal of an IDE such as PyCharm uses them for its own navigation and does not pass them on.

Offer another way to do what they do.

.. _mouse-routing:

Where Mouse Events Go
---------------------

A mouse event goes by its position, not by the focus:

* :class:`MainLoop` passes it to the :meth:`mouse_event() <Widget.mouse_event>` method of the topmost widget,
  with ``focus=True``.
* Each container passes it to the child under the pointer, with *col* and *row* relative to the child's top-left
  corner.
  The child gets ``focus=True`` only when it is the container's focus and the container itself got
  ``focus=True``.
* An :class:`Overlay` passes it only to its top widget.
* ``mouse_event()`` returns ``True`` when the widget handled the event, and a container returns what its child
  returned.
  An event that the topmost widget does not handle goes to :meth:`MainLoop.unhandled_input`.

Handling a press does not give a widget the focus, and a widget that does not handle a press can still get it.
The container decides the focus.
:class:`Pile`, :class:`Columns`, :class:`ListBox` and :class:`Frame` move their focus to a selectable child under
the pointer on a press of mouse button 1, before they pass the event to the child.
A press of another button moves no focus, unless the widget asks for it, as :ref:`focus-request` describes.
A widget that is not selectable never gets the focus from a click.

``'mouse press'`` Events
------------------------

A mouse button was pressed.

=============== =========================== ===========================================
`button` number :class:`MouseButton` member Mouse button
=============== =========================== ===========================================
1               ``LEFT``                    Left button
2               ``MIDDLE``                  Middle button
3               ``RIGHT``                   Right button
4               ``WHEEL_UP``                Scroll wheel up [#wheel]_
5               ``WHEEL_DOWN``              Scroll wheel down [#wheel]_
6               ``WHEEL_LEFT``              Scroll wheel left [#wheel]_
7               ``WHEEL_RIGHT``             Scroll wheel right [#wheel]_
8               ``BACK``                    Back, the first side button [#side]_
9               ``FORWARD``                 Forward, the second side button [#side]_
=============== =========================== ===========================================

Buttons 10 and 11 have no name: ``MouseButton(10)`` returns a member named
``BUTTON_10``.

Which buttons arrive depends on the screen:

* the raw screen (:mod:`urwid.display.raw`) decodes 1 to 11 from the
  terminal's mouse reports;
* the curses screen delivers 1 to 5, the buttons Python's ``curses``
  defines;
* GPM, the Linux console mouse, delivers 1 to 3 to the raw screen when the
  screen reads from a Linux virtual console and ``TERM`` names it:

  * input opened through ``/dev/tty`` or ``/dev/console`` counts as the
    console behind it;
  * input through a pseudo-terminal gets no GPM events, even when the session
    runs on a console, as under ``sudo`` with ``use_pty`` or under
    ``script``;

* the FreeBSD console, with ``moused`` running (FreeBSD has no GPM):

  * ``vt(4)``:

    * in a graphics mode it sends X10 reports of 1 to 3 to both screens;
    * in VGA text mode it sends no mouse input;
    * a wheel step arrives as ``'mouse release'`` events of button 0;
    * a middle click also pastes the console's selection as typed input;
    * a column or row past 94 is left out of the report, so both screens
      drop a click there, except:

      * a middle click while the console has a selection, whose pasted text
        follows the report at once: both screens read its first bytes as the
        missing coordinate and report a ``'mouse press'`` of 2 at a wrong
        position, and the rest of the paste arrives as typed input;

  * ``syscons(4)`` sends X10 reports of 1 to 5 to the raw screen, and follows
    each press of 4 or 5 with ``'mouse release'`` events of button 0;
  * for the curses screen on ``syscons(4)``, ncurses takes 1 to 3 from the
    ``sysmouse(4)`` interface, with the released button in each release;
* the WebSocket screen (:mod:`urwid.display.websocket`) delivers 1 to 9: the
  three main buttons, the four wheel directions and the two side buttons the
  browser reports.

A terminal reports buttons 4 to 7 by adding 64 to the code of buttons 1 to 4,
and buttons 8 to 11 by adding 128, as described in the "Mouse Tracking"
section of `XTerm Control Sequences
<https://invisible-island.net/xterm/ctlseqs/ctlseqs.html>`_.

Without mouse tracking, as with ``handle_mouse=False``, a terminal in
alternate scroll mode (DEC private mode 1007) sends the wheel on the
alternate screen as ``'up'`` and ``'down'`` keys, so a list box still scrolls
with it. Many terminals turn the mode on themselves, and the raw screen leaves
it as it is.
To choose the mode, pass ``alternate_scroll``.
The screen sets the mode when it starts.
When it stops, it sets back the state the terminal reported, or leaves the mode as set when the terminal reported
none::

    screen = urwid.display.raw.Screen(alternate_scroll=True)

.. [#wheel] A terminal sends no release event for the wheel. The curses screen
   may send a release of 4 or 5, and the FreeBSD console sends releases of
   button 0.
.. [#side] The conventional meaning of buttons 8 and 9 under X11 and libinput,
   which a user's device mapping can change.

``'mouse release'`` Events
--------------------------

A mouse button was released. *button* names the released button in an SGR
mouse report (``ESC [ < ... m``), on the curses screen, from GPM and on the
WebSocket screen.
A terminal that sends X10 mouse reports (``ESC [ M ...``) does not say which
button was released, and *button* is then 0, :attr:`MouseButton.UNKNOWN`.

``'mouse drag'`` Events
-----------------------

Few terminals send these events.
Where the user's terminal does, they track the mouse being dragged from one character cell to the next across the
screen.
The *x* or *y* coordinate, or both, can be one position off the screen when the user drags the mouse to the edge.

A drag and its release go to the widget under the pointer, not to the one the
press went to, so a widget that follows a drag does not see a release over
another widget. A widget that has to know when its drag ends calls
:meth:`MainLoop.subscribe_mouse_release` from its ``mouse_event`` for the
press. The callback is called once: after the release is dispatched, before the
next press when the terminal did not report the release, or with ``None`` when
the loop stops or is paused and at :meth:`MainLoop.end_mouse_drag`.
Under a :class:`display.multi.Screen`, every unfinished drag ends with ``None``
when an attached screen a drag may have started on stops or is detached.
The widget tells a release over itself from one
elsewhere by whether its own ``mouse_event`` received it.
Only a press or a release of the button that started the drag ends it, so a click of another button or a wheel
step does not.
A wheel step starts no drag: :meth:`MainLoop.subscribe_mouse_release` returns ``False`` for its press,
since a terminal reports no release for the wheel.
A release of button 0 ends every drag, since it does not say which button was released.
In X10 mouse reports, such a release includes the release of a second button.
On the FreeBSD console, it includes the release sent after a wheel step.

An :class:`Edit` ignores a drag or a release that comes without a press of
button 1 on it, so a press made over another widget does not move its cursor.
The curses screen receives no drag reports from a terminal, only the press and
the release. :class:`Edit` with ``allow_select=True`` selects from the press
and the release alone in that case.

.. _mouse-pixels:

Mouse Position in Pixels
------------------------

Some terminals can report the mouse position in pixels instead of character cells (DEC private mode 1016).
xterm and kitty do; VTE-based terminals, Konsole, Alacritty and urxvt do not.
The raw display uses the mode when it is created with ``mouse_pixels=True``::

    screen = urwid.display.raw.Screen(mouse_pixels=True)

The screen asks the terminal whether it supports the mode, and turns it on with mouse tracking where it does.
It needs the size of a character cell in pixels to turn the positions back into cells,
so it keeps the mode off while :attr:`~urwid.display.raw.Screen.cell_size` is ``None``.
Widgets still get cells.
Each mouse event the terminal reports in pixels arrives as a :class:`~urwid.display.PixelMouseEvent`:
the same (*event*, *button*, *x*, *y*) tuple, with a ``pixel_offset`` attribute that gives the position of the
pointer inside the cell, ``(0, 0)`` at its top-left corner.
:meth:`MainLoop.input_filter` and :meth:`MainLoop.unhandled_input` see it; ``mouse_event()`` gets the cell only.
A mouse report the terminal sent before it turned the mode on carries a cell, and stays a plain tuple.

With the mode on, xterm and kitty report a drag at each pixel, where they otherwise report it at each cell.
xterm counts its pixels from 1, as it counts its cells, and kitty 0.45 from 0.
The screen follows xterm, so in kitty the offset is one pixel left of and above the pointer.
``examples/input_test.py --mouse-pixels`` shows the offset of each such event, and its position on the screen.

The WebSocket display takes the same ``mouse_pixels=True``.
The page measures the pointer itself, so every mouse event carries its offset, and the cell size is the page's,
see :ref:`websocket-display`.

The cell size comes from the size of the terminal device where it has pixels, as in xterm, kitty, Konsole,
Alacritty and urxvt.
Where it has none, as in VTE-based terminals and on Windows, the screen asks the terminal for the size of its text
area in pixels (``CSI 14 t``) after it starts and after each resize, and divides it by the columns and rows.
Not every terminal answers: xterm does only when its ``allowWindowOps`` resource allows it, and screen never does.
