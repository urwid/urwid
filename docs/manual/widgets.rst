***********
  Widgets
***********

.. currentmodule:: urwid

.. _widget-layout:

Widget Layout
=============

Urwid uses widgets to divide up the available screen space. This makes it easy
to create a fluid interface that moves and changes with the user's terminal and
font size.

.. image:: images/widget_layout.png

The result of rendering a widget is a canvas suitable for displaying on the
screen. When we render the topmost widget:

1. The topmost widget *(a)* is rendered the full size of the screen
2. *(a)* renders *(b)* any size up to the full size of the screen
3. *(b)* renders *(c)*, *(d)* and *(e)* dividing its available screen columns
   between them
4. *(e)* renders *(f)* and *(g)* dividing its available screen rows between
   them
5. *(e)* combines the canvases from *(f)* and *(g)* and returns them
6. *(b)* combines the canvases from *(c)*, *(d)* and *(e)* and returns them
7. *(a)* possibly modifies the canvas from *(b)* and returns it

Widgets *(a)*, *(b)* and *(e)* are called container widgets because they
contain other widgets. Container widgets choose the size and position of their
contained widgets.

Container widgets must also keep track of which one of their contained widgets
is in focus. The focus is used when handling keyboard input. If in the above
example *(b)* 's focus widget is *(e)* and *(e)* 's focus widget is
*(f)* then keyboard input will be handled this way:

1. The keypress is passed to the topmost widget *(a)*
2. *(a)* passes the keypress to *(b)*
3. *(b)* passes the keypress to *(e)*, its focus widget
4. *(e)* passes the keypress to *(f)*, its focus widget
5. *(f)* either handles the keypress or returns it
6. *(e)* has an opportunity to handle the keypress if it was returned from
   *(f)*
7. *(b)* has an opportunity to handle the keypress if it was returned from
   *(e)*
8. *(a)* has an opportunity to handle the keypress if it was returned from
   *(b)*

Box, Flow and Fixed Widgets
===========================

The size of a widget is measured in screen columns and rows. Widgets that are
given an exact number of screen columns and rows are called box widgets. The
topmost widget is always a box widget.

Much of the information displayed in a console user interface is text and the
best way to display text is to have it flow from one screen row to the next.
Widgets like this that require a variable number of screen rows are called flow
widgets. Flow widgets are given a number of screen columns and can calculate
how many screen rows they need.

Occasionally it is also useful to have a widget that knows how many screen
columns and rows it requires, regardless of the space available. This is
called a fixed widget.

.. list-table:: How a Widget's Size is Determined
   :widths: 20 40 40
   :header-rows: 1

   * - sizing mode
     - width
     - height
   * - ``'box'``
     - container decides
     - container decides
   * - ``'flow'``
     - container decides
     - widget's :meth:`rows() <Widget.rows>` method
   * - ``'fixed'``
     - widget's :meth:`pack() <Widget.pack>` method
     - widget's :meth:`pack() <Widget.pack>` method

It is an Urwid convention to use the variables :attr:`maxcol` and
:attr:`maxrow` to store a widget's size. Box widgets require both of ``(maxcol,
maxrow)`` to be specified.

Flow widgets expect a single-element tuple ``(maxcol,)`` instead because they
calculate their :attr:`maxrow` based on the :attr:`maxcol` value.

Fixed widgets expect the value ``()`` to be passed in to functions that take
a size because they know their :attr:`maxcol` and :attr:`maxrow` values.

A widget may support more than one sizing mode, and :meth:`Widget.sizing`
returns the set of modes it supports.  The sizing modes of a decoration or
container widget depend on the widgets it contains and on its options.

A widget can also accept a size it does not report.  A :class:`ListBox`
renders at a flow size, but reports ``'flow'`` only with ``flow=True``; see
:ref:`listbox-contents`.  A :class:`Frame` renders at a flow size when its body
does, and reports ``'flow'`` only with ``flow=True`` as well.  See
:ref:`shrink_to_fit <shrink-to-fit>` for a dialog that takes the rows of its
content.

.. list-table:: Sizing Modes of the Included Widgets
   :widths: 45 55
   :header-rows: 1

   * - widget
     - sizing modes
   * - :class:`Text`, :class:`ANSIText`, :class:`TreeWidget`,
       :class:`SelectableIcon`, :class:`Button`, :class:`CheckBox`,
       :class:`RadioButton`, :class:`DropDown`, :class:`Spinner`
     - ``'flow'`` and ``'fixed'``
   * - :class:`ActionMenu`
     - ``'flow'`` and ``'fixed'`` with its label; the modes of the launcher
       widget when it is given one
   * - :class:`Edit` and its subclasses, :class:`Divider`,
       :class:`ProgressBar`, :class:`Notifications`
     - ``'flow'``
   * - :class:`BigText`
     - ``'fixed'``
   * - :class:`FileChooser`
     - ``'box'`` and ``'flow'``
   * - :class:`SolidFill`, :class:`BarGraph`, :class:`GraphVScale`,
       :class:`Terminal`, :class:`TerminalOutput`
     - ``'box'``
   * - :class:`AttrMap`, :class:`LineBox`, :class:`PopUpLauncher`,
       :class:`WidgetDisable`, :class:`WidgetPlaceholder`
     - the modes of the wrapped widget
   * - :class:`Padding`
     - the modes of the wrapped widget, and ``'fixed'`` as well when its width
       is a given number of columns; only ``'flow'`` when its width is
       ``'clip'``
   * - :class:`Filler`
     - ``'box'``, and ``'flow'`` as well when its height is ``'pack'`` or a
       given number of rows; see :ref:`shrink_to_fit <shrink-to-fit>` for a
       ``'pack'`` height taller than the rows available
   * - :class:`BoxAdapter`
     - ``'flow'``; the wrapped widget is a box widget
   * - :class:`Pile`, :class:`Columns`
     - depend on the widgets they contain and their options
   * - :class:`GridFlow`
     - ``'flow'`` and ``'fixed'``
   * - :class:`Table`
     - ``'box'`` and ``'flow'``, and ``'fixed'`` as well when no column is
       weighted
   * - :class:`Tabs`
     - ``'box'``, and ``'flow'`` as well when every body is a flow widget
   * - :class:`Collapsible`
     - ``'box'``, and ``'flow'`` as well while collapsed or while the body is
       a flow widget
   * - :class:`CollapsibleTitle`
     - ``'flow'``
   * - :class:`Overlay`
     - ``'box'``, and ``'flow'`` and ``'fixed'`` as well when the size and
       position options of the top widget allow it; see
       :ref:`shrink_to_fit <shrink-to-fit>` for a ``'pack'`` height taller
       than the rows available
   * - :class:`ListBox`, :class:`TreeListBox`
     - ``'box'``, and ``'flow'`` as well with ``flow=True`` when the list
       walker reports its length, or an estimate of it, and does not wrap
       around; see :ref:`listbox-contents`
   * - :class:`ScrollBar`
     - ``'box'``, and ``'flow'`` as well around a ``ListBox(..., flow=True)``
       or a ``Scrollable(..., flow=True)``
   * - :class:`Scrollable`
     - ``'box'``, and ``'flow'`` as well with ``flow=True`` around a flow
       widget; see `Scrollable Widget`_
   * - :class:`HorizontalScrollBar`
     - ``'box'``, and ``'flow'`` as well when the wrapped widget supports it
   * - :class:`Frame`
     - ``'box'``, and ``'flow'`` as well with ``flow=True`` when its body
       also supports ``'flow'``; it accepts a flow size whenever its body does
   * - :class:`OverlayStack`, :class:`PopUpTarget`
     - ``'box'``

.. _basic-grafic-widgets:

Included Widgets
================

:ref:`Widget class reference <widget-classes>`

.. image:: images/urwid_widgets_1.png

Basic widgets, controls and graphic widgets are the content with which users
interact. They may also be used as part of custom widgets you create.
Controls are the widgets a user operates to make a choice: :class:`Button`,
:class:`CheckBox`, :class:`RadioButton`, :class:`DropDown`,
:class:`ActionMenu` and :class:`FileChooser`.
The terminal widgets are box widgets that emulate a terminal.
:class:`Terminal` runs a child process and shows its output.
It emulates a VT420 as xterm does, and answers a device attributes query as
one with selective erase, horizontal scrolling, ANSI colour and rectangular
editing.  It starts at the VT420 level, and DECSCL selects the VT100, VT200,
VT300 or VT420 level, which RIS and DECSTR keep.  A control function xterm
takes only from some level on is taken from that level here too, except the
rectangular area operations, DECIC, DECDC, DECBI and DECFI, which work at every
level, and DECRQCRA and the tertiary device attributes query, which are
answered from the VT200 level on.

The child's output is read as UTF-8, or in urwid's encoding while it has not
selected UTF-8.  An encoding that switches character sets with escape
sequences, such as ISO-2022-JP, cannot be read: the parser takes those
sequences as its own, as a terminal does.  Such output is converted before it
reaches the widget, by a program such as luit for :class:`Terminal`, or by
decoding it and writing ``str`` to :class:`TerminalOutput`.

It differs from xterm, or adds to it, in these points:

* VT52 mode, 132 columns, the status line and printing are not implemented,
  and replies use 7-bit controls only.
* The child is given the terminal type of the ``term`` keyword as ``TERM``,
  ``linux`` by default.
* With ``term="linux"``, where the Linux console and xterm differ, it follows
  the Linux console, which ``TERM=linux`` describes:

  * Shift+Tab is sent as ``ESC Tab``.  F1 to F5 are sent as ``CSI [ A`` to
    ``CSI [ E`` while cursor key mode (DECCKM) is reset.
  * G1 starts as DEC Special Graphics.
  * SGR 11 and 12 select the IBM PC character set (CP437) and display control
    mode, SGR 10 ends both, and ``CSI 3 h`` turns display control mode on.
    In that mode NUL, BS, LF, FF, CR, SO, SI and ESC are still executed and
    the other C0 controls and DEL are drawn; inside an escape sequence a
    control acts as with the mode off.
  * SO turns display control mode on and SI turns it off.  Both, DECRC and
    SCORC end the IBM PC character set of SGR 11 and 12.
  * The palette sequence ``ESC ] P nrrggbb`` sets color ``n``, 0 to 15, and
    ``ESC ] R`` sets them all back; RIS keeps them.  The cells in those colors,
    and the underline colors of SGR 58, are drawn with the new values, the
    ones written before included, and the default foreground and background
    with colors 7 and 0, as 24-bit colors that the display converts to the
    colors it draws.  A control inside the sequence is executed, BEL included,
    and the sequence continues.
  * The cursor style ``CSI ? Ps c`` is read and not answered as a device
    attributes query.

  It does not follow the Linux console in these points:

  * While cursor key mode is set, F1 to F5 are sent as xterm sends them,
    ``ESC O P`` to ``ESC O S`` and ``CSI 15 ~``.
  * In display control mode the Linux console stops decoding UTF-8, runs an
    8-bit CSI (0x9B), and gives no cell to a control its font has no glyph for.
  * SGR 12 does not flip the high bit of each character as it does on the
    Linux console.
  * A bold color 0 to 7 given as ``38;5;n`` is drawn with palette color n,
    where the Linux console draws it with the bright color, 8 to 15, as the
    widget draws a bold color of SGR 30 to 37.
* With ``term="xterm-256color"`` it follows xterm in those points:

  * F1 to F4 are sent as ``ESC O P`` to ``ESC O S``, Home and End as
    ``CSI H`` and ``CSI F``, or ``ESC O H`` and ``ESC O F`` while cursor key
    mode is set, Shift+Tab as ``CSI Z``, and F13 to F24 as F1 to F12 with
    shift.  A cursor, editing or function key with shift, meta or
    ctrl is sent as ``CSI 1 ; m`` and its letter, or as ``CSI number ; m ~``,
    m being 1 plus 1 for shift, 2 for meta and 4 for ctrl.
  * G1 starts as ASCII.
  * SGR 10, 11 and 12 and ``CSI 3 h`` are ignored, SO and SI only select G1
    and G0, and ``ESC ] P`` and ``ESC ] R`` are read as any other OSC string,
    up to BEL or ST, and ignored.
  * OSC 4 sets palette colors 0 to 255, given in the ``rgb:r/g/b``,
    ``rgbi:r/g/b`` or ``#rgb`` form, and answers a query (``?``) with the color
    in xterm's reply, ended as the query was; OSC 104 sets the colors listed
    back, or all of them.  The cells in those colors are drawn with the new
    values as for the Linux palette sequence above, but the default foreground
    and background are no palette colors.  RIS and DECSTR set the palette back.
  * OSC 10, 11 and 12 set the default foreground, the default background and
    the cursor color, each further item setting the next color, and answer a
    query with the color set or, for the default colors, the outer terminal's
    when the screen reports it; OSC 110, 111 and 112 set them back.  The cells
    in the default colors are drawn with the colors set, and so is the cursor
    the widget draws after a DECSCUSR: an underline in the cursor color, or for
    a block or a bar the cell in the cursor color with its text in the color
    the cell's background is shown in.  Where the color would be the only
    difference from the cell, on a cell that is already underlined or for a
    block in the color of the cell's background, the cursor is drawn as
    without a color, since a display may not draw the color.  RIS and DECSTR
    keep them.
  * An ``rgb:`` or ``rgbi:`` color ignores anything after a ``/`` that follows
    its third component, so ``rgb:1/2/3/4`` is ``rgb:1/2/3``.

  It does not follow xterm in these points:

  * OSC 4, 10, 11 and 12 do not read X11 color names, such as ``orange``;
    such a color ends an OSC 4 sequence, as an invalid one does in xterm, and
    is skipped in the others.
  * An ``rgbi:`` intensity is encoded with the sRGB transfer function, where
    xterm uses the X display's calibration, so the colors differ, most in dark
    colors.  An intensity outside 0 to 1, an intensity written as a
    hexadecimal number, ``inf`` or ``nan``, and one followed by other text are
    not read.
  * A query of a default color neither the child nor the screen gave, of the
    cursor color before the child set it, and of the dynamic colors 13 to 19
    is not answered.
  * ``ESC ( U`` and ``ESC ( K`` still select the IBM PC character set and the
    Linux console's user map; xterm has no ``U`` set and reads ``K`` as the
    German national set.
* SGR reads the colors and the underline style given with sub-parameters, such
  as ``38:2::r:g:b`` and ``4:3``, SGR 21 as a double underline, and the
  underline color of SGR 58 and 59, which the display draws as
  :ref:`underline-styles` describes.
* After the child sets a cursor style with DECSCUSR, the widget draws the
  cursor cell itself, in reverse video for a block or a bar and underlined for
  an underline, instead of the display's cursor; under ``xterm-256color`` a
  cursor color set with OSC 12 is drawn as described above.
* XTVERSION is answered with urwid and its version, the XTWINOPS size reports
  in characters (18) and in pixels (14), the latter as unknown, and XTGETTCAP,
  in xterm's form, for the 256 colors of the palette and RGB colors, which the
  widget takes whatever the display draws.  xterm answers the XTWINOPS
  reports only when its window operations are allowed, and XTGETTCAP only when
  its termcap operations are allowed.
* Every color the child gives is kept as it gave it, a palette entry beside a
  24-bit color included, and the display converts it to the colors it draws,
  as :ref:`color-conversion` describes.
* DECRQM reports cursor blinking (12) and the urxvt mouse encoding (1015) as
  permanently reset, and Meta and Alt sending ESC (1036, 1039) as permanently
  set.
* A grapheme cluster, such as a character with combining accents, an emoji
  sequence or a flag, takes one cell, or two with an empty second half for a
  wide one, as urwid's own width calculation, the one the display uses,
  measures it.  A combining character joins the cell before the cursor also
  after the cursor was moved there, as a text editor joins a character to the
  text before it.  The widget does not report grapheme cluster mode (2027),
  because of two rules of its `specification
  <https://github.com/contour-terminal/terminal-unicode-core>`_ that it does
  not follow:

  * the mode joins only characters written one after another, not a character
    written after a cursor move;
  * the mode keeps a text variation selector (VS15) after a wide emoji in the
    emoji's cell without changing its width, while urwid's width calculation
    draws the pair one column wide, so the widget drops the selector to keep
    the cell's width.

:class:`TerminalOutput` shows output the application writes to it, such as
captured output, with no process behind it, and also works on Windows.  It
reads the output as :class:`Terminal` does, and takes the same ``term``
keyword for the terminal type the output was written for.  It draws the
palette colors the output redefines as 24-bit colors, which the screen it is
drawn on converts to the colors it draws.

A :class:`Terminal` shows a program it does not start itself, such as a
remote shell or a serial console, through a :class:`TerminalTransport` given
as ``transport``.  A transport has a descriptor the event loop watches, and
reads and writes without blocking; a child process on a pty is the transport
of a :class:`Terminal` built without one.  Windows has no pty: there the child
runs on a pseudoconsole, through a :class:`ConPtyTransport`, which writes the
control sequences of xterm and gives the ``"conpty"`` terminal type.  The
descriptor of a transport on Windows has to be a socket, the only kind the
event loop watches there.  A channel whose library only
blocks, such as a websocket or a serial line library, is written on
:class:`ThreadedTransport`: a subclass implements ``receive()`` and
``send()``, and ``send_size()`` for a peer that takes the terminal size, and
two threads keep the event loop from waiting on them.  With a
transport, ``term`` selects only the keys sent and the control functions read;
what the peer takes the terminal to be is the transport's business.  For
output with no input to send back, :class:`TerminalOutput` is the simpler
choice.

The color of a widget's title in the figures shows the sizing modes it
supports: blue for box, orange for flow and yellow for fixed.  A title in more
than one color supports each of those modes.  A mode a widget supports only
with some options is drawn the same way, such as ``'flow'`` for
``ListBox(..., flow=True)``.  In a decoration or container tile, the colors
inside the box show which sizing modes the wrapped widgets use.  The table in
`Box, Flow and Fixed Widgets`_ lists the exact sizing modes of each widget and
the conditions for each mode.

.. image:: images/urwid_widgets_2.png

.. _controls:

Controls
========

:class:`Button`, :class:`CheckBox` and :class:`RadioButton` send a signal
when the user activates them with :kbd:`enter`, :kbd:`space` or a mouse
click: ``'click'`` for a button and ``'change'`` for a check box or a radio
button.  A program presses a button with :meth:`Button.press`, changes a
check box with :meth:`CheckBox.toggle_state` and selects a radio button with
:meth:`RadioButton.toggle_state`; each sends the same signal as the keys and
the mouse.  :class:`GridFlow` arranges a group of them in equal-width cells,
or in cells as wide as each widget packs to with ``options('pack')``.
The ``selected_button`` property of a :class:`RadioButton` returns the selected
button of its group, or ``None`` when no button of the group is selected.

A :class:`Button` shows its label between ``<`` and ``>``.  The ``left`` and
``right`` keywords replace a bracket with other markup, such as ``"["``, and
markup with no text, such as ``""``, leaves the bracket out, so
``Button(label, left="", right="")`` is clickable plain text.  The cursor
rests on the first character of the label while the button is in focus;
``cursor_position=None`` hides it, as it does for a :class:`SelectableIcon`.

SelectableIcon Widgets
----------------------

:class:`SelectableIcon` is a :class:`Text` widget that takes the focus and
shows the cursor at a fixed position in its text while it is in focus:
``cursor_position``, the first character by default.  It is the part of
:class:`Button`, :class:`CheckBox` and :class:`RadioButton` that takes the
focus, and it can be used on its own as a row of a menu or of a
:class:`ListBox` that the user chooses by moving the focus to it::

    rows = [
        urwid.AttrMap(urwid.SelectableIcon(name), None, focus_map="reversed")
        for name in ("red", "green", "blue")
    ]
    listbox = urwid.ListBox(urwid.SimpleFocusListWalker(rows))

It handles no keys and no mouse events: it returns every key, so the
container or the application acts on :kbd:`enter`.  ``cursor_position=None``
shows no cursor, which makes it the same as ``Text(markup, selectable=True)``;
see `ListBox Focus and Scrolling`_.

DropDown Widgets
----------------

:class:`DropDown` shows the selected option of a list of options, followed by
an indicator.  :kbd:`enter`, :kbd:`space` or a mouse click opens a pop-up list
of all the options with the selected one in focus.  Activating an option in
the list selects it and closes the list, and :kbd:`esc` closes the list
without a change.  The list opens below the widget, or above it when it does
not fit below, and it shows at most ``max_visible_items`` options at once and
scrolls through the rest.  ``None`` in the options draws a separator line, and
the indexes given as ``disabled`` are options shown in the list, in the
attribute of ``disabled_map``, that cannot be chosen.  :kbd:`up`, :kbd:`down`,
:kbd:`home` and :kbd:`end` skip both, and :attr:`DropDown.selected` cannot
name either; it starts on the first option that can be chosen unless
``selected`` names another.  A drop-down with a single option that can be
chosen has nothing to choose, so it is read-only: it is not selectable, is
drawn in the attribute of ``disabled_map``, opens no list, and leaves the key
or the click to the widgets above it.
``DropDown(..., border=True)`` draws a box around the open list, in the
attribute of ``attr_map``, with the scroll bar outside the box when the list
scrolls; without it the list has no border.
The ``scrollbar_`` keyword arguments, such as ``scrollbar_side``,
``scrollbar_width``, ``scrollbar_thumb_char``, ``scrollbar_end_markers`` and
``scrollbar_attr``, are passed to the :class:`ScrollBar` of the open list.

The :attr:`DropDown.selected` property holds the index of the selected
option, and :attr:`DropDown.options` holds the markup of every option,
``None`` for a separator.
The ``'change'`` signal is sent with the new index before
:attr:`DropDown.selected` changes, so a callback still reads the previous
value from the widget:

::

    def on_change(drop_down: urwid.DropDown, new_index: int) -> None:
        status.set_text(["Selected: ", drop_down.options[new_index]])

    drop_down = urwid.DropDown(["Red", "Green", "Blue"], selected=1)
    urwid.connect_signal(drop_down, "change", on_change)

The ``'postchange'`` signal is sent with the previous index once
:attr:`DropDown.selected` and the label show the new option, so a callback
that reads the widget sees the new value.

The list is a pop-up, so :class:`DropDown` needs a :class:`PopUpTarget`;
see :class:`DropDown` for the requirement.

The tour.py_ example program shows two drop-down widgets.

.. _tour.py: https://github.com/urwid/urwid/blob/master/examples/tour.py

ActionMenu Widgets
------------------

:class:`ActionMenu` opens a list of actions, such as a context menu or the
menu behind a button.  Each entry of its item list is a :class:`MenuItem`,
markup for an item with that label, or ``None`` for a separator::

    def on_action(menu: urwid.ActionMenu, item: urwid.MenuItem, path: str) -> None:
        status.set_text(f"{item.value} {path}")

    menu = urwid.ActionMenu(
        "Actions",
        [
            urwid.MenuItem("(O)pen", "open", key="o"),
            urwid.MenuItem("Re(n)ame", "rename", enabled=False, key="n"),
            None,
            urwid.MenuItem("(S)end to", submenu=["Mail", "Printer"], key="s"),
        ],
        on_action=on_action,
        user_data="report.txt",
    )

The list opens below the launcher, or above it when it does not fit below.
:kbd:`up`, :kbd:`down`, :kbd:`home` and :kbd:`end` skip separators and
disabled items, and :kbd:`enter`, :kbd:`space`, a click or an item's ``key``
chooses an item.
The list then closes and the menu sends the ``'action'`` signal with the
chosen :class:`MenuItem`, after its ``'close'`` signal.  :kbd:`esc` or a
click outside closes the list without a choice.

- ``show_keys=True`` draws the keys in a column before the labels; without
  it the menu draws no key, and the label marks it, as ``"(O)pen"`` does.
- An item with a ``submenu`` opens its child list beside the row on
  :kbd:`enter`: a child of the top list on the side ``align`` prefers, a
  deeper one in the direction its parent list went, and either on the other
  side of its parent list near a screen edge.  The arrows follow where the child is
  drawn: the arrow back towards the parent closes only the child, as
  :kbd:`esc` does, and the other arrow on a submenu row opens a further
  child.  In the top list either arrow opens a child.
- ``pass_arrows_below=True`` is for a menu bar.  While the launcher has the
  focus, :kbd:`left` and :kbd:`right` on a row of the top list with no
  submenu then go to the widgets under the list.  When one of them takes
  the arrow, as a :class:`Columns` of menu launchers does by moving the
  focus, the list closes; otherwise it stays open and the arrow is returned
  unhandled.  A lone menu leaves it ``False`` and keeps the arrow in its
  list.
- ``align="right"`` lines up the right edges of the list and the launcher,
  for a menu at the right edge or a right-to-left interface.
- ``placement="center"`` opens the list in the middle of the
  :class:`PopUpTarget` rather than at the launcher's edge, for a chooser
  that belongs to the whole screen rather than to the launcher.
- ``border=False`` draws the list without its box.
- The ``scrollbar_`` keyword arguments are passed to the :class:`ScrollBar`
  of each list, as for :class:`DropDown`.

The launcher is a label with :attr:`ActionMenu.menu_indicator` after it, or
any widget given as ``launcher``, such as a row of a :class:`ListBox`.  The
keys in ``open_keys`` and a press of a button in ``open_buttons`` open the
list where ``placement`` says, and every other key and button goes to the
launcher.  A mouse opening also gives the row the focus through
:meth:`Widget.request_focus`.  :meth:`ActionMenu.open_at` opens the list
below a cell of the launcher, whatever ``placement`` says, so an
application's own mouse handler can open a context menu at the pointer.

A menu with no item that can be chosen opens nothing.  Its label launcher is
then not selectable and is drawn with ``disabled_map``; a launcher widget
keeps all its keys and buttons.

A :class:`MenuItem` cannot change.  An application that enables or disables
items as its state changes assigns new items to :attr:`ActionMenu.items`,
with copies made by :func:`dataclasses.replace`; an open list shows them at
once::

    menu.items = [
        item if item is None else dataclasses.replace(item, enabled=has_selection)
        for item in menu.items
    ]

.. important::
    The list is a pop-up, so :class:`ActionMenu` needs
    ``MainLoop(..., pop_ups=True)`` or another :class:`PopUpTarget` above it.

The tour.py_ example program shows an action menu with a submenu, and a
context menu that a paragraph opens at the pointer through
:meth:`ActionMenu.open_at`.

Edit Widgets
------------

:class:`Edit` handles the readline editing commands described in
:class:`CommandMap`: moving and deleting by word and to the line ends.  No key
is mapped to them by default.  :meth:`CommandMap.bind_readline` maps the usual
readline keys, such as :kbd:`ctrl a`, :kbd:`ctrl e`, :kbd:`ctrl w` and
:kbd:`meta b`, either on the shared ``urwid.command_map`` or on a copy that a
subclass sets as its ``_command_map``::

    class ReadlineEdit(urwid.Edit):
        _command_map = urwid.command_map.copy()
        _command_map.bind_readline()

An :class:`Edit` created with ``undo_limit`` keeps that many changes made by
keys, which the ``'undo'`` and ``'redo'`` commands take back and make again;
:meth:`CommandMap.bind_readline` maps :kbd:`ctrl _` to ``'undo'``.  Setting
the text from the application clears this history, so that a reused edit does
not bring back an earlier value; a change the application makes inside
``with edit.editing():`` is one step of the history instead.  An :class:`Edit` given a ``kill_buffer``
list puts the text the word and line delete commands remove into it, and the ``'yank'``
command (:kbd:`ctrl y` in the preset) inserts the newest entry; several edits
can share one list.

The tour.py_ example program shows such an edit.

An application that shows the cursor position of an :class:`Edit` connects to
its ``"edit_pos"`` signal, which every cursor move sends with the old and the new
position: keys, the mouse, a new text and the ``edit_pos`` property alike.

An :class:`Edit` colours its text by content in one of two ways.  A
``highlighter`` is a callable that gets the edit text and returns it as text
markup.  The edit calls it when it is drawn, at most once for each text and
validation, and only after the new text has been validated, so the highlighter
can read :attr:`Edit.validation` to colour an error::

    def highlight(text):
        return [("keyword", word) if word in KEYWORDS else word for word in re.split(r"(\W+)", text) if word]

    edit = urwid.Edit("> ", highlighter=highlight)

:attr:`Edit.edit_attrib` takes the attribute runs over the edit text directly,
for a lexer too slow to run on every key.  A change of the text clears them,
and a result that arrives later is applied only while the text is still the one
it was computed from::

    def lex_later(edit, old_text):
        text = edit.edit_text
        loop.set_alarm_in(0.3, lambda _loop, _data: apply_runs(edit, text))

    def apply_runs(edit, text):
        if edit.edit_text == text:
            edit.edit_attrib = slow_lexer(text)

    urwid.connect_signal(edit, "postchange", lex_later)

The comparison of the text is required.  A key typed before the alarm fires
changes the text again: runs for a longer text raise ``ValueError`` from the
alarm, and runs for another text of the same length colour the wrong
characters.  The alarm of the later key brings the right colours, except when
an ``"edit_pos"`` handler raises after the new text is stored, so that no
``"postchange"`` is sent for it.  A highlighter
and the runs colour parts of the text, so they cannot be combined with
``validation_attr`` or ``validation_focus_attr``, which colour the whole text.

An :class:`Edit` created with ``allow_select=True`` selects text with a drag
of the left mouse button: the character pressed and the character released on
are both selected, as in a terminal's own selection.  It also selects with the
keyboard, as text editors do: :kbd:`shift` with a key bound to a cursor command,
such as :kbd:`shift left`, :kbd:`shift down` or :kbd:`shift end`, moves the
cursor and extends the range from where the cursor was.  :kbd:`left` and
:kbd:`right` go to the start and the end of the range, and every other cursor
move clears it.  The edit returns a :kbd:`shift` key it does not select with,
and the ``CommandMap`` binding of a :kbd:`shift` key wins.  The range is
:attr:`Edit.highlight`, which typing and the delete keys replace or delete, and
:attr:`Edit.selected_text` is its text.  ``select_attr`` is the display
attribute it is drawn with, placed over the colours of a ``highlighter``.  The
``"highlight"`` signal is sent once the drag ends, not for each step of it,
and once for each :kbd:`shift` key::

    edit = urwid.Edit("> ", allow_select=True, select_attr="selected")
    urwid.connect_signal(edit, "highlight", lambda _edit, _old, new: status.set_text(str(new)))

Copy is :attr:`Edit.selected_text`, and :meth:`Edit.insert_text` replaces the
range; ``insert_text("")`` deletes it, inside :meth:`Edit.editing` for a cut
that :meth:`Edit.undo` takes back.  A drag released over another widget
selects nothing.  In a running :class:`MainLoop` the range it shows is dropped
at that release; without one it stays drawn until the edit loses focus, gets a
key, or is pressed again.  While the application has mouse
tracking on, the terminal's own selection needs its modifier key, usually
:kbd:`shift`.  The edit.py_ example program uses ``allow_select``.

A :class:`PathCompleter` is a ``text_completer`` for a path: :kbd:`tab`
completes the component around the cursor from the entries of its directory,
adding a separator after a directory, and cycles through the names when
several match.  Relative text is taken from its ``base_dir``::

    edit = urwid.Edit("File: ", text_completer=urwid.PathCompleter(base_dir=project_dir))

It lists through a :class:`~urwid.widget.DirectoryReader`, the same policy a
:class:`FileChooser` uses, so ``root_dir``, hidden entries and the kinds shown
are decided in one place.

File Chooser Widgets
--------------------

:class:`FileChooser` is a path field above a sortable :class:`Table` of one
directory, for an Open or Save As dialog.  The application puts it into a
dialog with its own buttons and calls :meth:`FileChooser.accept` from the OK
button; :kbd:`enter` in the field and the activation of a file row accept as
well::

    chooser = urwid.FileChooser(start_dir, must_exist=False, patterns=("*.txt",))

    def accepted(chooser, paths):
        if paths[0].exists():
            ask_overwrite(paths[0])
            return True  # veto: the dialog stays open until the answer
        save(paths[0])
        return False

    urwid.connect_signal(chooser, "accept", accepted)
    urwid.connect_signal(chooser, "refused", lambda chooser, path, reason: show_message(f"{path}: {reason}"))

The field and the list follow each other: moving in the list writes the path
of the focused row into the field, and typing focuses the row that matches and
shows a directory typed with its separator, without rewriting the text.
:kbd:`tab` completes the field and gives the focus to the list when nothing
completes.  In the list, :kbd:`enter` or :kbd:`right` enters a directory,
:kbd:`left` goes to the parent, and a printable key goes back to the field.
A line separates the field from the list, and ``field_attr`` gives the field
the look of an input box; ``divider=None`` leaves the line out.

A directory is entered, never accepted, unless it is the directory shown:
with ``select=urwid.FileKind.DIRECTORY`` the list starts with a ``.`` row, and
an empty field accepts the directory shown.  ``multiple=True`` adds a mark
column: :kbd:`insert` and :kbd:`space` mark the focused row, the marks are kept
across directories, and :attr:`FileChooser.selection` holds them.

``root_dir`` limits what is listed, completed and accepted to that directory,
judged on resolved paths, so a symbolic link or ``..`` does not lead out of it.
It is not a sandbox: an accepted path can be replaced before the application
opens it, so the application opens it as it would any path a user typed.

The edit.py_ example program is a file editor that shows the chooser working
together with other widgets:

* syntax highlighting of the text through the ``highlighter`` of
  :class:`Edit`, with tokens from pygments;
* Open and Save As dialogs built on the chooser, for browsing to the file;
* a dialog that vetoes ``"accept"`` to stay open while the program checks the
  choice, and a question before Save As replaces an existing file;
* a classic menu bar of :class:`ActionMenu` launchers, opened with
  :kbd:`meta f`, :kbd:`meta e` or :kbd:`f10`, with :kbd:`left` and
  :kbd:`right` moving between the open menus;
* text selected with a mouse drag and drawn with ``select_attr``, and Cut and
  Copy items, enabled while text is selected, that put it on the terminal's
  clipboard through :meth:`display.raw.Screen.copy_to_clipboard` on terminals
  that accept OSC 52 clipboard writes.

.. _edit.py: https://github.com/urwid/urwid/blob/master/examples/edit.py

.. _decoration-widgets:

Decoration Widgets
==================

Decoration widgets alter the appearance or position of a single other widget.
The widget they wrap is available as the
:attr:`original_widget <WidgetDecoration.original_widget>` property.
If you might be using more than one decoration widget you may use the
:attr:`base_widget <WidgetDecoration.base_widget>` property to access the
"most" original_widget.
:attr:`Widget.base_widget` points to ``self`` on all non-decoration widgets, so
it is safe to use in any situation.

.. _pop-up-widgets:

Pop-up Widgets
==============

A pop-up is a widget drawn on top of the other widgets on the screen, such as
a menu or the list of a :class:`DropDown`.  Two decoration widgets work
together to show it:

* :class:`PopUpLauncher` wraps the widget that opens the pop-up.  A subclass
  implements :meth:`PopUpLauncher.create_pop_up`, which returns the pop-up
  widget, and :meth:`PopUpLauncher.get_pop_up_parameters`, which returns its
  position and its size.
  Calling :meth:`PopUpLauncher.open_pop_up` and :meth:`PopUpLauncher.close_pop_up`
  opens and closes it, and ``PopUpLauncher(..., close_on_menu=True)`` also
  closes it when the pop-up leaves :kbd:`esc` unhandled.
  ``PopUpLauncher(..., close_on_click_outside=True)`` closes it on a mouse
  click outside the pop-up; that click does not reach the widget under it.
  A ``pass_key_below`` callback among the parameters may offer a key the
  pop-up leaves unhandled to the widgets under it, as :class:`ActionMenu`
  does with an arrow its list has no use for.
  ``PopUpLauncher(..., signal_open_close=True)`` sends the signals ``"open"``
  and ``"close"`` when the pop-up opens and closes, with the launcher as the
  only argument; repeated calls on an open or a closed launcher send nothing.
  :attr:`PopUpLauncher.pop_up_widget` is the open pop-up, and
  :attr:`PopUpLauncher.launcher_size` the size the launcher was last rendered
  at, which :meth:`PopUpLauncher.get_pop_up_parameters` can place the pop-up
  against.
* :class:`PopUpTarget` is a box widget that draws the open pop-up of a
  launcher inside it, and any pop-up opened from that pop-up, as an
  :class:`Overlay` over its own content.  A pop-up
  is shown only inside a :class:`PopUpTarget`.  ``MainLoop(..., pop_ups=True)``
  wraps the topmost widget in one, so a pop-up can use the whole screen.

Each size in the parameters is one of:

* a number of columns or rows;
* ``("relative", percentage)`` of the space from the pop-up's edge to the far
  edge of the :class:`PopUpTarget`;
* ``"pack"``, the size of the pop-up widget itself: the columns a fixed widget
  packs to, or the rows a flow widget takes at the pop-up width.  Such a
  widget needs no :class:`Filler` around it: a :class:`Pile` of
  :class:`Text` loses the rows that do not fit, and a ``ListBox(flow=True)``
  scrolls instead.

Each position is an offset from the launcher, or an alignment inside the whole
:class:`PopUpTarget`: ``"left"``, ``"center"`` or ``"right"`` for ``left``, and
``"top"``, ``"middle"`` or ``"bottom"`` for ``top``.  An alignment is applied
once the size is known, so a dialog sized with ``"pack"`` is centred with
``{"left": "center", "top": "middle", "overlay_width": 40,
"overlay_height": "pack"}``.

A pop-up that would extend past an edge of the :class:`PopUpTarget` is moved,
and shrunk when it is larger, to fit inside it.  When the parameters include
``anchor_height``, the number of launcher rows directly above the pop-up, the
pop-up is kept off those rows: it is placed below the launcher when it fits
there, above the launcher when it fits there, and otherwise on the side with
more rows, with its height clipped to that side.
``anchor_height`` needs ``top`` as a number of rows.
``anchor_width`` does the same for the columns of the launcher beside the
pop-up, and needs ``left`` as a number of columns: the column of the
launcher's edge that the pop-up touches.  With the default
``anchor_side="left"`` the launcher is the ``anchor_width`` columns before
``left`` and the pop-up opens to the right of it; with
``anchor_side="right"`` the launcher is the ``anchor_width`` columns from
``left`` on and the pop-up opens to the left of it.  Either way the pop-up
moves to the other side when it does not fit, and a submenu placed this way
next to its parent menu never covers it while one side has room.
A pop-up widget may itself be a :class:`PopUpLauncher` with its own pop-up open;
that pop-up is placed relative to the pop-up that opened it.

The calc.py_ example program has a :guilabel:`Theme` button that opens a pop-up, and
:class:`DropDown` (see :ref:`controls`) is a :class:`PopUpLauncher` whose
pop-up is its list of options.

.. _calc.py: https://github.com/urwid/urwid/blob/master/examples/calc.py

.. _special-widgets:

Special Widgets
===============

These decoration widgets change how the widget they wrap takes part in the
interface, not how it looks:

* :class:`WidgetDisable` disables interaction with the wrapped widget: while
  its ``disabled`` property is ``True`` (the default), it is never selectable,
  it is skipped by focus navigation, and it always renders the wrapped widget
  without focus.  Setting the property to ``False`` enables the wrapped widget
  again without replacing the decoration; a disabled look, such as an
  :class:`AttrMap` around it, is up to the application.
* :class:`WidgetPlaceholder` shows the widget stored in its
  ``original_widget`` property, and assigning a new widget to that property
  replaces the widget shown without modifying the container that holds the
  placeholder.  It is useful for an interface with several pages, or for
  showing and hiding a menu or a status bar.

.. _container-widgets:

Container Widgets
=================

Container widgets divide their available space between their child widgets.
This is how widget layouts are defined. When handling selectable widgets
container widgets also keep track of which of their child widgets is in focus.
Container widgets may be nested, so the actual widget in focus may be many
levels below the topmost widget.

Urwid's container widgets have a common API you can use, regardless of the
container type.  Backwards compatibility is still maintained for the old
container-specific ways of accessing and modifying contents, but this API
is now the preferred way of modifying and traversing containers.

::

  container.focus

is a read-only property that returns the widget in focus for this container.
Empty containers and non-container widgets (that inherit from Widget)
return ``None``.

::

  container.focus_position

is a read/write property that provides access to the position of the
container's widget in focus.  This will often be an integer value but may be
any object.
:class:`Columns`, :class:`Pile`, :class:`GridFlow`, :class:`Overlay` and
:class:`ListBox` with a :class:`SimpleListWalker` or :class:`SimpleFocusListWalker`
as its body use integer positions.  :class:`Frame` uses ``'body'``, ``'header'``
and ``'footer'``;  :class:`ListBox` with a custom list walker will use the
positions the list walker returns.
A :class:`Table` uses the index of a row, and a :class:`TableRow` the index of a cell.

Reading this value on an empty container or on any non-container widgets
(that inherit from Widget) raises an IndexError.  Writing to this property with
an invalid position will also raise an IndexError.  Writing a new value
automatically marks this widget to be redrawn and will be reflected in
``container.focus``.

::

  container.contents

is a read-only property (read/write in some cases) that provides access to a
mapping- or list-like object that contains the child widgets and the options
used for displaying those widgets in this container.  The mapping- or list-like
object always allows reading from positions with the usual ``__getitem__()``
method and may support assignment and deletion with ``__setitem__()`` and
``__delitem__()`` methods.  The values are ``(child widget, option)`` tuples.
When this object or its contents are modified the widget is automatically
flagged to be redrawn.

:class:`Columns`, :class:`Pile` and :class:`GridFlow` allow assigning an
iterable to ``container.contents`` to overwrite the values in
with the ones provided.

:class:`Columns`, :class:`Pile`, :class:`GridFlow` and :class:`Frame` support
``container.contents`` item assignment and deletion. :class:`Overlay` supports
item assignment only, because its two items are fixed.

::

  container.options(...)

is a method that returns options objects for use in items added to
``container.contents``.  The arguments are specific to the container type,
and generally match the ``__init__()`` arguments for the container.
The objects returned are currently tuples of strings and integers or ``None``
for containers without child widget options.  This method exists to allow
future versions of Urwid to add new options to existing containers.  Code
that expects the option tuples to remain the same size will fail when new
options are added, so defensive programming with options tuples is strongly
encouraged.

::

  container.__getitem__(x)
  # a.k.a.
  container[x]

is a short-cut method behaving identically to:
``container.contents[x][0].base_widget``.
Which means roughly "give me the child widget at position *x* and skip all
the decoration widgets wrapping it".  Decoration widgets include
:class:`Padding`, :class:`Filler`, :class:`AttrMap` etc.

::

  container.get_focus_path()

is a method that returns the focus position for this container *and* all child
containers along the path defined by their focus settings.  This list of
positions is the closest thing we have to the singular widget-in-focus in
other UI frameworks, because the ultimate widget in focus in Urwid depends
on the focus setting of all its parent container widgets.

::

  container.set_focus_path(p)

is a method that assigns to the focus_position property of each container
along the path given by the list of positions *p*.  It may be used to restore
focus to a widget as returned by a previous call to ``container.get_focus_path()``.

::

  container.get_focus_widgets()

is a method that returns the ``.focus`` values starting from this container
and proceeding along each child widget until reaching a leaf
(non-container) widget.

Note that the list does not contain the topmost container widget
(i.e., on which this method is called), but does include the
lowest leaf widget.

::

  container.__iter__()
  # typically
  for x in container: ...

  container.__reversed__()
  # a.k.a
  reversed(container)

are methods that allow iteration over the *positions* of this container.
Normally the order of the positions generated by __reversed__() will be the
opposite of __iter__().  The exception is the case of :class:`ListBox` with
certain custom list walkers, and the reason goes back to the original way list
walker interface was defined.  Note that a custom list walker might also generate
an unbounded number of positions, so care should be used with this interface and
:class:`ListBox`.

.. _select-navigation:

Moving the Focus with Tab
-------------------------

The default command map binds :kbd:`tab` and :kbd:`ctrl n` to the
``'next selectable'`` command and :kbd:`shift tab` and :kbd:`ctrl p` to the
``'prev selectable'`` command.  :class:`Pile`, :class:`Columns`,
:class:`Frame`, :class:`ListBox` and :class:`GridFlow` handle these commands
only when they are created with ``select_navigation=True`` (or have their
``select_navigation`` attribute set).  Otherwise the keys are returned
unhandled, so an application that handles :kbd:`tab` in its
``unhandled_input`` keeps working.

An opted-in container handles ``'next selectable'`` this way, and
``'prev selectable'`` the same way in the opposite direction:

#. The key goes to the child in focus first, like every other key.  A child
   that handles it keeps it: an :class:`Edit` created with ``allow_tab=True``
   inserts a tab, an :class:`Edit` with a ``text_completer`` completes its text when
   the completer returns something, and an opted-in child container moves its
   own focus.
#. When the child returns the key unhandled, the container moves its focus to
   the next selectable child and enters it (see below).  The following key
   presses go to that child until it returns the key unhandled again.
#. When there is no selectable child after the focus, the container moves its
   focus back to its first selectable child, enters it, and returns the key
   unhandled.  An opted-in parent then moves on to its own next child.  At the
   outermost opted-in container the same key press has already put the focus
   on its first selectable child, and the key still reaches
   ``unhandled_input``, which an application may use or ignore.

Each key press is decided from the answer of the child in focus and from the
current contents and focus of the container, so children added, removed or
changed between key presses are taken into account.

Entering a child means calling its ``enter_selectable(reverse=...)`` method,
when it has one.  An opted-in container starts at its first selectable child
(its last one, for ``'prev selectable'``) and enters that child in turn.
A container that is not opted in keeps its focus and is a single stop, the
same as a widget without the method, such as a :class:`ListBox` of records.
Decoration widgets such as :class:`Padding`, :class:`AttrMap` and
:class:`LineBox`, and :class:`WidgetWrap` subclasses, forward the method to
the widget they send keys to; a subclass that sends keys to another widget
overrides ``enter_selectable()`` to match.  :class:`WidgetDisable` is never
entered while it is disabled.  :class:`PopUpTarget` does not forward the method and keeps every
focus under it, because the widget that receives its keys is known only
after the pop-ups were laid out at the current size.

After a step or a reset, every opted-in container on the new focus path,
reached through containers and decorations that implement the method, is at
its first (last) selectable child.  Containers off the new focus path keep
their focus until they are entered.

``container.focus_first_selectable()`` and
``container.focus_last_selectable()`` move the focus to the first or last
selectable child and enter it, whether or not the container is opted in.
They return whether a selectable child exists.  :class:`ListBox` searches its
whole body, not only the visible rows.

A child of :class:`Pile`, :class:`Columns` or :class:`GridFlow` sized
``(GIVEN, 0)`` is not drawn, so neither these commands nor the arrow keys
move the focus to it.  A container whose only selectable children are sized
this way still reports itself as selectable to its parent.

Every focus change made by this navigation is an assignment to
``container.focus_position``, so a subclass that overrides the
``focus_position`` setter sees each one.  :class:`ListBox` places the new
focus like any undirected focus change: a visible widget stays where it is,
and a widget out of view is centred.

A custom container gets the same behaviour from :class:`SelectNavigationMixin`,
or from :class:`SelectNavigationListContentsMixin` when its positions are
indexes into a ``contents`` list; the mixin documentation lists what the
container has to provide.

``select_navigation=True`` on a :class:`ListBox` expects a finite body:
``get_next()`` and ``get_prev()`` of its list walker reach
``(None, None)`` in both directions.  A body without an end never returns
from the search.  A list walker created with
``wrap_around=True``, such as :class:`SimpleFocusListWalker`, is traversed
from the first to the last position of its ``positions()``, so the key is
returned at its end.  Another list walker that repeats a position is treated
as ending where the walk comes back to the focus: the search does not loop,
but the key is returned only when no other selectable widget is left.

.. _focus-request:

Asking for the Focus from a Mouse Event
---------------------------------------

:class:`Pile`, :class:`Columns`, :class:`ListBox` and :class:`Frame` move
their focus to the widget under the pointer on a press of mouse button 1
only.  A widget that wants the focus on another event, such as a context menu
opened by mouse button 3, calls :meth:`Widget.request_focus` inside its
``mouse_event()``::

    class Row(urwid.WidgetWrap):
        def mouse_event(self, size, event, button, col, row, focus):
            if button == urwid.MouseButton.RIGHT and urwid.util.is_mouse_press(event):
                self.request_focus()
                self.open_menu()
                return True
            return super().mouse_event(size, event, button, col, row, focus)

When the widget's ``mouse_event()`` returns, each container on the path, from
the innermost one out, moves its focus to the child the event went to and
passes the request to the container above it, so the whole path ends up in
focus.  :class:`Tabs` returns the focus from its bar to the body.  A container
whose child is not selectable passes the request on without moving its focus.
A handler that changed the container, so that the widget is no longer where it
was called, cancels the request, and a focus the handler set itself is kept.
The request is for the path of the current event, whichever widget makes the
call.  A :class:`ListBox` whose list walker keeps its widgets, such as
:class:`SimpleFocusListWalker`, checks that the same widget is still at its
position, because an insertion or a removal can move another widget there.
With a list walker that creates a new widget each time it is asked, it checks
that the walker still has the position, so such a walker's positions have to
keep naming the same rows: one that builds its widgets from an index into a
list that the handler inserts into or removes from can have the focus moved to
the row that took the index.
The request is part of the event: one made outside ``mouse_event()``, or from
a ``mouse_event()`` that raises an exception, has no effect.

.. _focus-changed-signal:

Reacting to Focus Changes
-------------------------

:class:`Pile`, :class:`Columns`, :class:`GridFlow` and :class:`Tabs` send the
``"focus changed"`` signal after their focus position changed: by a key, a
mouse click, the ``focus_position`` setter, or a change of ``contents`` that
moves the focus to another position.  Replacing the widget in focus at the
same position is not reported.  A handler receives the container, the old and
the new position; a position is ``None`` while the container is empty.  The
handler runs after the change, so the container already reports the new
focus::

    def on_focus_changed(pile, old_position, new_position):
        status.set_text(f"field {new_position}")

    urwid.connect_signal(pile, "focus changed", on_focus_changed)

The signal is sent once for a change of ``contents``, after the contents
list's modified callback.  Replacing the callback set with
``contents.set_focus_changed_callback()``, which runs before the change, does
not stop the signal.

:class:`Frame` sends the same signal after its focus part changed: by a key
with ``select_navigation``, a mouse click, the ``focus_position`` or
``focus_part`` setter, or the removal of the header or the footer in focus,
which moves the focus to the body.  Its positions are ``'header'``,
``'body'`` and ``'footer'``, never ``None``.  Replacing the widget of the part
in focus is not reported.

The positions of :class:`Tabs` are tab indexes.  Deleting the selected tab
when another tab follows it keeps the index, so the next tab becomes selected
without a signal.  Moving the bar cursor is not reported either: it does not
select a tab.

A handler that moves the focus again sends a new signal before the remaining
handlers of the first one run, so those see the second change first.  The
arguments of each signal, not the current ``focus_position``, describe the
change it reports.

A focus child is drawn with its focus attributes only while its container is
in focus.  To keep it marked when the focus moves to another part of the
screen, give :class:`Pile`, :class:`Columns`, :class:`ListBox` or
:class:`GridFlow` an ``unfocused_focus_attr``: while the container renders
without focus, it applies that attribute map to the focus child's canvas, in
any form :class:`AttrMap` takes.  :class:`Tabs` applies it to the label of the
selected tab, not to the body::

    listbox = urwid.ListBox(walker, unfocused_focus_attr={"item": "item selected"})

When the children carry their own :class:`AttrMap` focus maps, a fixed map
cannot follow each child's own look.  ``unfocused_focus_attr_func`` takes a
function instead: it is called with the focus child (the selected label of a
:class:`Tabs`, the :class:`TableRow` of a :class:`Table`) and returns a map in
any form :class:`AttrMap` takes, or ``None`` to fall back to
``unfocused_focus_attr``.  It runs when the container's canvas is drawn
afresh, so a result that depends on state outside the widgets needs the
container invalidated before it shows::

    def own_focus_map(child):
        if not isinstance(child, urwid.AttrMap) or child.focus_map is None:
            return None
        return {child.attr_map.get(key, key): value for key, value in child.focus_map.items()}

    pile = urwid.Pile(cells, unfocused_focus_attr_func=own_focus_map)

``focus_map`` is ``None`` for an :class:`AttrMap` without one, and an
attribute the normal map does not name passes through unchanged.  The mark is
applied to the attributes the normal map has already produced, so it
reproduces the focused look only while the normal map keeps apart the
attributes the focus map tells apart: with ``attr_map={"a": "plain", "b":
"plain"}`` and ``focus_map={"a": "one", "b": "two"}`` both parts are marked
``"two"``.


Pile Widgets
------------

:class:`Pile` widgets are used to combine multiple widgets by stacking them vertically.
A Pile can manage selectable widgets by keeping track
of which widget is in focus and it can handle moving the focus between widgets
when the user presses the *UP* and *DOWN* keys.
A Pile will also work well when used within a :class:`ListBox`.

A Pile is selectable only if its focus widget is selectable. If you create a
Pile containing one Text widget and one Edit widget the Pile will choose the
Edit widget as its default focus widget.


Columns Widgets
---------------

:class:`Columns` widgets may be used to arrange either flow widgets,
box widgets or fixed widgets horizontally into columns.
Columns widgets will manage selectable widgets by keeping track of which column is in focus and it can
handle moving the focus between columns when the user presses the *LEFT* and *RIGHT* keys.
Columns widgets also work well when used within a :class:`ListBox`.

Columns widgets are selectable only if the column in focus is selectable.
If a focus column is not specified the first selectable widget will be chosen as the
focus column.

The keys move the focus only to columns that are drawn.  A column 0 columns wide,
or one left out because the columns do not fit the width, is skipped, since the
user cannot see it.  A Columns wider than the screen therefore does not scroll to
its hidden columns when the focus moves; it shows them again once it is wide
enough.

When the columns do not fit, the columns after the focus column are left out
first, then the ones before it, starting from the left.  With
``shrink_pack=True`` a ``PACK`` column whose widget can render at any width,
such as a :class:`Text` label, narrows towards ``min_width`` before any column
is left out, as the ``PACK`` columns of a :class:`Table` do.  A narrowed text
wraps onto more rows.  See :attr:`Columns.shrink_pack`.


GridFlow Widgets
----------------

The :class:`GridFlow` widget is a fixed/flow widget designed for use
with :class:`Button`, :class:`CheckBox` and :class:`RadioButton` widgets.
It renders the widgets it contains ``cell_width`` wide, unless a cell's options
give it its own width, and it arranges them from left to right and top to bottom.

The GridFlow widget uses Pile, Columns, Padding and Divider widgets to build a
display widget that will handle the keyboard input and rendering. When the
GridFlow widget is resized it regenerates the display widget to accommodate the
new space.


Table Widgets
-------------

:class:`Table` lines up rows of cells between a header and an optional
footer that stay in place while the rows scroll.  Each :class:`TableColumn` gives its column a width:
``PACK`` for the widest cell, a number of screen columns, or
``(WEIGHT, weight)`` for a share of the room the other columns leave::

    table = urwid.Table(
        [
            urwid.TableColumn("Name"),
            urwid.TableColumn("Size", align=urwid.RIGHT),
            urwid.TableColumn("Note", width=(urwid.WEIGHT, 1), wrap=urwid.ELLIPSIS),
        ],
        [["urwid", "1.2M", "console user interface library"]],
        focus_attr="row focus",
        unfocused_focus_attr="row marked",
    )
    table.body.append(["tour.py", "18K", "the example program"])

A cell is a widget or text markup.  Markup becomes a text cell with the
column's ``align`` and ``wrap``; a widget keeps its own, so pass an aligned
widget where that matters.  A cell has to support ``'flow'`` or ``'fixed'``
sizing.  A cell that supports only ``'fixed'`` sizing, such as a
:class:`BigText`, is drawn at its own size, aligned as the column's ``align``
says, and cut to a narrower column; :attr:`TableRow.cells` and ``row[i]``
still give the cell itself.  Only a cell that supports ``'fixed'``
sizing is measured for a ``PACK`` column, so an :class:`Edit` column is best
given a number or a weight.

:attr:`Table.body` holds the rows.  A sequence of cells added to it becomes a
:class:`TableRow`, which carries a ``data`` object for the caller, its own
``attr`` and ``focus_attr``, and whether it is selectable.  Every row is
selectable unless built otherwise, so a row of plain text takes the focus.
A change that does not fit the columns raises :exc:`TableError` and leaves the
rows as they were.

A column's ``attr`` maps every cell of that column in the rows.
It does not map the header label, which takes ``header_attr`` only,
nor a footer built from cells, which takes ``footer_attr`` only,
and it does not map a span row.
The row's map applies over it: a dict ``attr`` or ``focus_attr`` of the row
also maps the column attributes, so a dict ``focus_attr`` gives each column
its own focus colour.

When the columns do not fit, the weighted columns are at their minimum
first, then the ``PACK`` columns shrink towards their ``min_width``, and as the
last resort a column is hidden.  A given width never shrinks, and neither does
a ``PACK`` column with ``min_width=urwid.PACK``: it stays as wide as its
widest measured cell and its label, so a column of numbers is hidden rather
than cut::

    urwid.TableColumn("Size", align=urwid.RIGHT, min_width=urwid.PACK)

The column hidden first is the one with the lowest ``priority``, the rightmost
of equal priorities first, so with every column at the default of 0 the
rightmost one goes first.
A negative priority hides a column of details before the others::

    urwid.TableColumn("Size", align=urwid.RIGHT, priority=-1)

A hidden column stays hidden at that width even when hiding another one later
leaves room for it.
A hidden column is skipped by the keyboard.

Where every column carries data the user needs, ``overflow="scroll"`` keeps
the columns at their natural widths and scrolls them sideways instead, with the
header, the rows and the footer moving together.  :kbd:`left` and :kbd:`right`
that a row leaves unhandled scroll by a column, and moving the focus to a
selectable cell scrolls it into view.  An edge with columns hidden past it
shows a marker on every row, as :class:`Tabs` does for its labels, and a click
on it scrolls a column towards that edge.  A notch of the horizontal mouse
wheel, or of the vertical wheel with :kbd:`shift`, scrolls by
``overflow_wheel_step`` columns, one by default.  Five columns in 11 screen
columns, at the start and scrolled by one column::

    Col0 Col1 >      <Col1 Col2>
    a00  a01  >      <a01  a02 >

The ``overflow_markers`` argument sets the markers, from
:class:`Table.Symbols <urwid.widget.constants.OverflowSymbols>`, the same set
as ``Tabs.Symbols``, or any text::

    table = urwid.Table(
        columns,
        rows,
        overflow="scroll",
        overflow_markers=(urwid.Table.Symbols.GUILLEMET_LEFT, urwid.Table.Symbols.GUILLEMET_RIGHT),
    )

``overflow_scrollbar=None`` draws a :class:`HorizontalScrollBar` under the
columns while they do not fit, and ``overflow_scrollbar=True`` always; the
overflow markers are not drawn while the bar is.  The bar takes a row, and
only while the table keeps a row of body beside it, so a table squeezed to its
header shows the markers again.  A drag on the thumb stops at the column
starts, at the last view, and every view width inside a column wider than the view.  The :class:`HorizontalScrollBar` parameters are passed with an
``overflow_scrollbar_`` prefix::

    table = urwid.Table(
        columns,
        rows,
        overflow="scroll",
        overflow_scrollbar=None,
        overflow_scrollbar_end_markers=(
            urwid.HorizontalScrollBar.Symbols.ARROW_TRIANGLE_LEFT,
            urwid.HorizontalScrollBar.Symbols.ARROW_TRIANGLE_RIGHT,
        ),
    )

    Col0 Col1 C
    a00  a01  a
    a10  a11  a
    ◀████     ▶

``frozen_columns=N`` keeps the first *N* shown columns, in the order of
:attr:`TableLayout.column_order`, in place at the left while the others
scroll, such as a name column of a wide table.  The left marker is drawn after
them, and a :class:`HorizontalScrollBar` covers only the columns that scroll.
A width at which the frozen columns leave no room for the others scrolls every
column, and with ``overflow="hide"`` the option has no effect.  Five columns
in 16 screen columns, with the first one frozen, at the start and scrolled by
one column::

    Col0 Col1 Col2 >      Col0 <Col2 Col3>
    a00  a01  a02  >      a00  <a02  a03 >

A column is named by its index in the list of columns, or by a ``key``.
A ``key`` is any hashable value except a number, which would read as an index.
A column without a ``key`` is also named by its label in lower case, while no
other column has the same label; :meth:`TableLayout.column_index` resolves
either form.  :attr:`TableLayout.column_order` shows, hides and reorders the
columns of a built table: it is the shown columns from left to right, and a
column left out is hidden, so a setting such as "the columns to show, in
order" maps onto it directly::

    table = urwid.Table(
        [
            urwid.TableColumn("Name"),
            urwid.TableColumn("Size", align=urwid.RIGHT),
            urwid.TableColumn("Last change", key="mtime"),
        ],
        rows,
    )
    table.layout.column_order = ("mtime", "name")  # Size hidden

The order changes only what is drawn and what the keys and the mouse reach.
The cells of a row, the cell positions, :meth:`TableLayout.widths`,
:attr:`Table.sort_column`, :attr:`Table.header_column` and the
``"header activated"`` signal keep using the index in the list of columns.
The focused row, the focused cell of each row, the scroll position and the
sort state are kept, and a hidden column can still be sorted by.
A row whose focused cell the order hides passes the focus to the nearest
shown cell by index, a selectable one first, so the keys keep reaching a cell
the user can see.

Cells are measured once, when their row is built.  A text cell the table
made measures itself again when its text changes.  A widget passed as a cell
whose width changes later needs :meth:`TableLayout.invalidate_widths`.

The table sends ``"focus changed"`` like the other containers, and
``"activate"`` with the focus position when the focused row leaves the
``activate`` command (:kbd:`enter` or :kbd:`space`) unhandled.  A handler
whose result is true consumes the key; otherwise the key is returned, as
:class:`Overlay` does for ``"menu"``.  Every handler runs, whatever the earlier
ones returned.  A mouse click moves the focus and reaches the cell, as in a
:class:`ListBox`.  The table also passes on the ``"edge reached"`` signal of
its rows, see :class:`ListBox`, so a table that loads its rows in batches adds
the next batch when it is sent with ``"bottom"``.  In a sortable table,
:kbd:`up` at the first row sends ``"top"`` before the header takes the focus.
A ``row_attr(index, data)`` callable colours rows by their position or their
data, for example in stripes; it runs each time a row is drawn.  A row is
drawn again when the rows change, but not when its data changes: call
:meth:`TableRow.invalidate` after changing the row's ``data``.  The
``unfocused_focus_attr`` map is applied over the row's own map, so its keys are
the attributes the row's map produces.

``footer=`` takes the cells of a row drawn below the rows, such as totals.
:attr:`Table.footer` can be set later to cells, to a :class:`TableRow` of
:attr:`Table.layout` with its own maps (a span row for a one-line summary),
or to ``None``.  The footer shares the column widths and never takes the
focus or a mouse click; neither does the header, unless the table is sortable.

A box size that does not fit the whole table can drop the header or the
footer: ``header_drop=N`` drops the header while keeping it would leave the
body fewer than ``N`` rows, and ``footer_drop`` does the same for the footer.
The part with the larger threshold is dropped first, so the two numbers also
set which part matters more; on equal thresholds the footer goes first.
Nothing is dropped while all the rows fit, and a flow size shows both parts.

In a flow size, ``max_rows`` limits the rows shown, and ``Table.pack(())``
gives the natural width, so a table can size a dialog by itself.

:meth:`Table.set_focus` takes ``coming_from=`` as :meth:`ListBox.set_focus`
does, so a jump scrolls as if the focus arrived from that edge.
``wheel="view"`` makes the mouse wheel scroll the rows instead of moving the
focus, as for a :class:`ListBox`; see `ListBox Focus and Scrolling`_.

``scrollbar=True`` draws a :class:`ScrollBar` beside the rows, and
``scrollbar=None`` draws it only when the rows do not fit.
The :class:`ScrollBar` parameters for its look, its side and its mouse
handling are passed with a ``scrollbar_`` prefix, such as
``scrollbar_thumb_char``, ``scrollbar_end_markers``, ``scrollbar_side`` and
``scrollbar_attr``, so a table's scrollbar can look like the other scrollbars
of an application.

:meth:`Table.sort` reorders the rows by the text of a column, given by its
index or its key, or by a ``key`` that receives each :class:`TableRow`, and
keeps the focus on the same row.  :attr:`Table.sort_column` and
:attr:`Table.sort_reverse` record the last
sort.  A table built with ``sortable=True`` also offers its header for sorting:

* A click on a column label, or :kbd:`enter` on the focused label, sends
  ``"header activated"`` with the column index.  The table does not sort by
  itself; the handler calls :meth:`Table.sort`, and toggles the direction with::

      table.sort(column, reverse=table.sort_column == column and not table.sort_reverse)

* :kbd:`up` at the first row focuses the header, :kbd:`left` and
  :kbd:`right` move over the labels, and :kbd:`down` goes back to the rows.
  :attr:`Table.header_column` reads and sets the focused label.
  The table remembers that label for the next :kbd:`up`;
  :meth:`Table.forget_header_column` starts over at the first visible label.
  ``header_focus_attr`` marks it while the table is in focus.
* The label of the sorted column carries a mark, ``" ^"`` or ``" v"`` by
  default; ``sort_marks=`` changes the two marks, and ``None`` draws none.

A table built without ``sortable=True`` keeps its header out of the focus and
returns :kbd:`up` at the first row to its parent, as other lists do.

:class:`urwid.widget.TableLayout`, the part that shares the widths, also
works without a table: rows built with :meth:`TableLayout.row` line up in a
:class:`Pile` or a :class:`ListBox` of their own, such as the label and value
columns of a form.


Tabs Widgets
------------

:class:`Tabs` shows a row of tab labels over the body of the selected tab.
It is built from ``(label, body)`` pairs, and the label is text markup or a
widget::

    tabs = urwid.Tabs(
        [
            ("Log", urwid.Text("12:00 started")),
            ("Settings", urwid.Edit("Name: ", "demo")),
            ("Help", urwid.Text("F1 for help")),
        ],
        selected=1,
        selected_map="tab selected",
    )

which renders 24 columns wide as::

    Log Settings Help
    Name: demo

The selected tab is the focus of the container: ``focus_position`` is its
index and ``focus`` its body.  Keys go to the body, and a mouse click on a
label selects its tab.  The ``'next tab'`` and ``'previous tab'`` commands
select the neighbour and wrap around at the ends.  No key is mapped to them
by default, since :kbd:`tab` already moves the focus between widgets in many
applications; bind them to the keys the application uses::

    from urwid.command_map import Command

    urwid.command_map.bind(Command.NEXT_TAB, "meta right")
    urwid.command_map.bind(Command.PREVIOUS_TAB, "meta left")

With two or more tabs the widget is selectable, so a parent container passes
it these commands even when no body takes keys.

With ``bar_selectable=True`` the label row can take the keyboard focus:
:kbd:`up`, when the body leaves it unhandled, moves the focus to the bar,
:kbd:`left` and :kbd:`right` move a bar cursor there, :kbd:`enter` selects
the tab under it and :kbd:`down` returns to the body.  With a single tab there
is nothing to switch to, so the bar never takes the focus and the tab
commands are returned to the widgets above.  ``bar_position="bottom"`` draws
the bar under the body, and the up and down keys swap their roles.  When the
labels do not fit, the bar centres the selected label, or the label under the
bar cursor while the bar has the focus.  An edge with labels hidden past it
shows ``<`` or ``>``, and a click on it selects the nearest hidden tab on that
side.  With five tabs in 12 columns, the first and then the third selected::

    one two thr>
    <wo three f>

The ``overflow_markers`` argument sets the markers, from
:class:`Tabs.Symbols <urwid.widget.constants.OverflowSymbols>` or any text::

    tabs = urwid.Tabs(
        pages,
        overflow_markers=(urwid.Tabs.Symbols.ARROW_TRIANGLE_LEFT, urwid.Tabs.Symbols.ARROW_TRIANGLE_RIGHT),
    )

``None`` draws no markers, and an empty string leaves that edge without one.

``attr_map`` applies to every label, ``selected_map`` to the selected one and
``focus_map`` to the label under the bar cursor.

Labels on a colored background read as a row of buttons.  The ``underline``
argument instead draws a line row between the labels and the body: its first
glyph across the width and its second one along the selected label, which
joins that label to its body.  The line takes ``attr_map``, and its part along
the selected label ``selected_map``, so a palette can leave the labels without
a background::

    tabs = urwid.Tabs(
        pages,
        underline=(urwid.Tabs.Symbols.LINE_LIGHT, urwid.Tabs.Symbols.LINE_HEAVY),
        attr_map="tab",
        selected_map="tab selected",
    )

which renders the second of three tabs 17 columns wide as::

    Log Settings Help
    ────━━━━━━━━─────
    Name: demo

``LINE_ASCII`` and ``LINE_ASCII_DOUBLE`` are also drawn on terminals without
UTF-8.  ``bar_position="bottom"`` puts the line above the labels.  A click on
the line acts as a click on the label row next to it, including on an overflow
marker.

:attr:`Tabs.contents` holds ``(body, label)`` pairs, body first as in the
other containers; :meth:`Tabs.options` turns markup into a label widget::

    tabs.contents.append((urwid.Text("new body"), urwid.Tabs.options("New")))
    del tabs.contents[0]

Removing the selected tab selects the next one, or the previous one when it
was the last.  The ``"focus changed"`` signal reports the index, see
:ref:`focus-changed-signal`, so an application that shows the selected tab
somewhere else also updates that display after its own changes of
``contents``.  ``examples/calc.py`` uses the signal to move the number shown
to the calculator of the selected tab.


Collapsible Widgets
-------------------

:class:`Collapsible` shows a title row over a body, and shows the body only
while the title is expanded.  The title is text markup or a flow widget::

    details = urwid.Collapsible("Details", urwid.Edit("Name: ", "demo"))

which renders 16 columns wide, collapsed and then expanded, as::

    + Details

    - Details
    Name: demo

:kbd:`enter` or a click on the title row toggles it.  The body is kept while
it is hidden, so text typed into it survives a toggle.  :kbd:`down` on the
title moves the focus into a selectable expanded body, and :kbd:`up` that the
body leaves unhandled moves it back.  A collapse moves the focus to the title.

The title row is a :class:`CollapsibleTitle`, available as
:attr:`Collapsible.header`.  It holds the state, the indicators and the
attribute maps, and the container reads them from it.  A ready
:class:`CollapsibleTitle` can be passed as the title; it is then used as it
is.  The ``"change"`` and ``"postchange"`` signals of the container are sent
whichever object is toggled.  The indicators default to ``+`` and ``-``, which
every terminal draws; ``CollapsibleTitle.Symbols`` has the triangles::

    details = urwid.Collapsible(
        "Details",
        body,
        indicators=(urwid.CollapsibleTitle.Symbols.TRIANGLE_RIGHT, urwid.CollapsibleTitle.Symbols.TRIANGLE_DOWN),
    )

The title row keeps its indicator before its title when it is narrow.  With
``w`` the width of the wider indicator:

.. list-table::
   :header-rows: 1

   * - Columns
     - Drawn
   * - 0
     - one empty row
   * - 1 to ``w``
     - the indicator, cut to the width
   * - ``w + 1``
     - the indicator and the space after it
   * - ``w + 2`` and more
     - the indicator, the space and the title in the columns left

Collapsed, or expanded with a flow body, the container is a flow widget of the
title rows and the body rows.  A box body makes it a box widget while it is
expanded: give it a weighted option in a :class:`Pile`, or wrap the body in a
:class:`BoxAdapter` of a fixed height.  A weighted option keeps the rows of the
body while it is collapsed; a ``"postchange"`` handler can switch the option to
``'pack'``::

    def follow(widget: urwid.Collapsible, _old: bool) -> None:
        option = pile.options("weight", 1) if widget.expanded else pile.options("pack")
        pile.contents[0] = (widget, option)

    urwid.connect_signal(details, "postchange", follow)

At a box size the title takes rows first.  A flow body taller than the rows
left is shown from its top, or lower when that is needed to show its cursor.
A part takes keys and mouse events only while it shows at least one row, but
``focus_position`` keeps the stored part, so a larger size gives the body its
input back.

In a :class:`ListBox` row, a title and a flow body keep one height whether
they are rendered in focus or not: a height that changes with the focus can
make the list box raise :exc:`ListBoxError` when the focus moves.  A body of
thousands of rows is better served by rows of the list itself than by one
:class:`Collapsible` row, since the list box renders the whole focus row.


Notifications Widgets
---------------------

:class:`Notifications` lists messages that disappear after a timeout, the
oldest at the top.  It is a flow widget, usually the footer of a
:class:`Frame`, and takes no rows while it is empty and has no ``default``
text::

    notifications = urwid.Notifications(
        severity_attr={urwid.Severity.WARNING: "warning", urwid.Severity.ERROR: "error"},
    )
    frame = urwid.Frame(body, footer=notifications)

    notifications.notify("saved")
    notifications.notify("disk almost full", severity=urwid.Severity.WARNING, timeout=None)

A message stays for ``timeout`` seconds, 5 unless the widget or the
:meth:`~Notifications.notify` call says otherwise, and ``timeout=None`` keeps
it until :meth:`~Notifications.dismiss` or :meth:`~Notifications.clear` takes
it down.  ``max_count=1`` turns the list into a status line, where each new
message replaces the last one, and ``default`` is the text shown while no
message is showing::

    status = urwid.Notifications(max_count=1, default="q: quit")

The alarm that dismisses a message is set on the ``loop`` given to the
widget, or else on the loop running when :meth:`~Notifications.notify` is
called (see :func:`get_running_loop`); a message with a timeout posted before
the loop runs needs ``loop=``.  Call the widget from the thread running the
loop only.  Another thread hands its message over with
:meth:`MainLoop.call_from_thread`.
``examples/notifications.py`` shows the widget as a footer.


Spinner Widgets
---------------

:class:`Spinner` is a :class:`Text` widget that shows its frames in turn
while some work runs, for work without a known total, where a
:class:`ProgressBar` has nothing to show.  It shows only the frame, so a
label goes into its own :class:`Text` next to it::

    spinner = urwid.Spinner(urwid.Spinner.Frames.BRAILLE)
    row = urwid.Columns([(urwid.PACK, spinner), urwid.Text("loading")], dividechars=1)

    spinner.start()  # when the work begins
    spinner.stop()  # when it ends, on every path

:meth:`~Spinner.start` sets an alarm that shows the next frame every
``interval`` seconds, on the ``loop`` given to the widget or else on the loop
running when :meth:`~Spinner.start` is called (see
:func:`get_running_loop`).  The frame is
chosen from the time elapsed since the start, so a late alarm skips frames
instead of slowing the spinner down.  :meth:`~Spinner.stop` removes the alarm
and shows the ``idle`` text, by default spaces as wide as a frame, so a
``PACK`` cell keeps its width.  Stop a spinner that leaves the screen: the
pending alarm keeps it alive.  An application with its own tick calls
:meth:`~Spinner.step` instead, which needs no loop.  Call the widget from the
thread running the loop only; another thread hands the call over with
:meth:`MainLoop.call_from_thread`.  ``examples/spinner.py`` shows every preset
of :class:`Spinner.Frames <urwid.widget.spinner.SpinnerFrames>`.


Overlay Widgets
---------------

The :class:`Overlay` widget is a box/flow/fixed widget that contains two other widgets.
The bottom widget is BOX rendered the full size of the Overlay widget
and the top widget is placed on top, obscuring an area of the bottom widget.
Widget sizing depends on the top widget sizing and sizing options.
This widget can be used to create effects such as overlapping "windows" or pop-up menus.

The Overlay widget always treats the top widget as the one in focus.
All keyboard input will be passed to the top widget.
When the top widget leaves a key for the ``menu`` command (:kbd:`esc` by default) unhandled,
the Overlay sends its ``"menu"`` signal with itself as the argument.
A handler that returns ``True`` consumes the key, which makes it the place to close a dialog on :kbd:`esc`.
A press of mouse button 1, 2 or 3 outside the top widget sends the ``"click outside"`` signal the same way,
and a handler that returns ``True`` consumes the press, for a dialog that closes on a click outside it.

If you want to use a flow widget for the bottom widget,
first wrap the flow widget with a :class:`Filler` widget.

.. _shrink-to-fit:

With a ``'pack'`` height, a top widget taller than the rows available is clipped at the bottom.
With ``shrink_to_fit=True``, a top widget that also supports ``'box'`` is rendered as a box at those rows instead,
and :class:`Filler` takes the same argument for its body.
A dialog around a :class:`Table`, or around a :class:`Pile` with a weighted ``ListBox(..., flow=True)`` item,
then takes the rows of its content, and scrolls the table or the list only when the screen is too short.
A ``Frame(..., flow=True)`` around such a list keeps its footer, such as a row of buttons, on a short screen:
with the body or the footer in focus, a :class:`Frame` trims its header first.
``trim_first='footer'`` trims the footer first instead while the body is in focus,
so a header, such as a path input above a list, keeps its rows longer than the footer does.
``min_body_rows`` gives the body that many rows right after the part in focus,
so optional controls in a header or footer do not take the whole screen.
The body takes these rows before a header or a footer that is not in focus,
so a screen with no more rows than that shows neither of them;
see :meth:`Frame.frame_top_bottom` for the order.
The top widget is measured in and out of focus on each layout.

The :class:`OverlayStack` widget is a box widget for dialogs that open on top of each other.
It holds a base widget, usually the application's :class:`Frame`, and a stack of open dialogs,
each one an Overlay over the one below, and it is meant to be the :attr:`MainLoop.widget`.
:meth:`OverlayStack.open` puts a widget on top with the Overlay layout options.
It takes ``shrink_to_fit`` as well, for a dialog taller than the screen.
Without a ``width`` or ``height``, a flow or box widget gets 80% of the width,
a flow widget is packed to its rows, a box widget that is not a flow widget gets 80% of the height,
and a widget that is fixed only is packed in both directions.
:meth:`OverlayStack.close` takes the top dialog down, or a given dialog and every dialog above it,
and passes a result to the dialog's ``on_close`` callback and to the ``"closed"`` signal.

With ``close_on_menu`` or ``close_on_click_outside``, a dialog also closes on a key for the ``menu`` command
(:kbd:`esc` by default) it leaves unhandled, or on a press outside it, with the result ``None``.
Both are defaults set on the stack that each :meth:`~OverlayStack.open` call can override,
for example to keep the first dialog of an application open.
Call the stack from the thread running the loop only;
another thread hands the call over with :meth:`MainLoop.call_from_thread`.
``examples/calc.py`` opens its help dialog in an :class:`OverlayStack`.


Scrollable Widgets
==================
Scrollable widgets can scroll long content which normally not fit into the screen resolution.
Scrolling is normally supported using keyboard positioning keys and mouse wheel.

For scrolling is expected to be used :class:`ScrollBar` which accept any BOX widget supporting scrollable api.

ScrollBar Widget
----------------
The :class:`ScrollBar` widget draw optional scrollbar on the right or left side of widget if scrolling is required
(widget not fit in the desired amount of rows).
With ``visible=True`` the scrollbar is drawn even when no scrolling is required,
so the wrapped widget keeps the same width whatever its content.
With ``visible=False`` it is never drawn: the wrapped widget gets the full width and still scrolls by keys and wheel.
With ``end_markers``, such as ``(ScrollBar.Symbols.ARROW_TRIANGLE_UP, ScrollBar.Symbols.ARROW_TRIANGLE_DOWN)``,
the first and the last scrollbar row hold markers
that scroll one step when clicked; a marker whose end of the content is visible is drawn with ``marker_dim_attr``.
A press on the thumb grabs it without scrolling, and a drag then moves the thumb by the rows the pointer moves.
A press on the trough moves the thumb top to that row, as far as the trough allows, and grabs the thumb there.
``wheel_step`` sets the rows a notch of the mouse wheel, or a click on an end marker, scrolls a widget
the scrollbar scrolls through ``set_scrollpos``, such as :class:`Scrollable`; a :class:`ListBox` scrolls itself on
the wheel.
``attr`` and ``thumb_attr`` set the display attributes of the bar and the thumb,
and ``focus_attr`` and ``thumb_focus_attr`` replace them when the scrollbar is rendered in focus.
The widget reports BOX sizing, and FLOW as well around a :class:`ListBox` with :attr:`ListBox.flow` set
or a :class:`Scrollable` with :attr:`Scrollable.flow` set,
also when it is wrapped in a decoration such as :class:`AttrMap`.
The wrapped widget must support BOX.
Around a :class:`ListBox` or a :class:`Scrollable` it also accepts a flow size: it then takes the rows of the content,
draws no scrollbar with ``visible=None``, and fills the scrollbar with the thumb with ``visible=True``.
In case of other widget types, they should be wrapped to support BOX sizing.

* :class:`Scrollable` make any FLOW or FIXED widget compatible with scrollable api.
* :class:`ListBox` can be used with :class:`ScrollBar` directly,
  all input outside the scrollbar and the mouse wheel over it are handled by :class:`ListBox` and it's widgets.
  By default a click or drag on the scrollbar does nothing.
  With ``scroll_by_focus=True`` a click or drag on the scrollbar scrolls the :class:`ListBox` by moving its focus
  to the widget at the top of the new view (at the end of the list the view may shift to fill the rows);
  the focus stays when the view does.
  It is off by default, because this focus change does not pass through the :class:`ListBox` input methods.
* :class:`ScrollBar` and :class:`Scrollable` always accept the input focus.
  With ``delegate_selectable=True`` they accept it only when the wrapped widget is selectable,
  so a container moves the focus past a :class:`ListBox` created with ``focus_when_empty=False`` while it is empty.
  It is off by default, because a wrapped widget that is not selectable then cannot be scrolled by keys.

Keyboard positioning keys and mouse wheel is used for scrolling if not handled by the wrapped widget.
Scrolling is done on per-line basis.

HorizontalScrollBar Widget
--------------------------
The :class:`HorizontalScrollBar` widget draws a scroll bar row under its wrapped widget, or over it with
``side="top"``, for a widget that scrolls its columns sideways.
``visible`` works as for :class:`ScrollBar`, and so do ``end_markers``, the display attributes and
``delegate_selectable``; its symbols are in ``HorizontalScrollBar.Symbols``.
A press on the thumb grabs it, a press on the trough jumps there, and a click on an end marker
is one notch of the horizontal mouse wheel for the wrapped widget.
:class:`Table` builds one itself with ``overflow_scrollbar=``; see `Table Widgets`_.

The wrapped widget supports the horizontal scroll protocol, :class:`~urwid.widget.scrollable.SupportsHorizontalScroll`:

* ``cols_max(size, focus=False)`` returns the content columns in total.
* ``hscroll_viewport(size, focus=False)`` returns the screen column at which the scrolling part starts, and its width.
* ``get_hscrollpos(size, focus=False)`` returns the first content column shown.
* ``set_hscrollpos(size, position, focus=False)``, optional, scrolls to a position, which the widget may move to
  a position it can show; the thumb and the trough take clicks and drags only when the widget has it.

*size* is the size the bar gives the widget, a flow or a box size, and each method answers from it and the
widget's current state, so the bar is right before the first render and right after a resize.
The widget may sit inside :class:`AttrMap` decorations, which keep its size and its columns.
Any other decoration, such as :class:`Padding` or :class:`LineBox`, goes outside the bar.

A :class:`Table` supports the protocol with ``overflow_markers=None``, or with ``overflow="hide"``, where it does
not scroll; its protocol methods raise :exc:`TableError` with markers configured while the columns scroll.
So a table wrapped from outside needs ``overflow_markers=None``, and ``overflow_scrollbar=False`` so that it draws
no second bar::

    table = urwid.Table(columns, rows, overflow="scroll", overflow_markers=None)
    widget = urwid.HorizontalScrollBar(table, side="top")

Scrollable Widget
-----------------
The :class:`Scrollable` widget is used to make  any FLOW or FIXED widget compatible with scrollable api by changing
target widget render and scrolling along full-size / columns defined sized widget.

Keyboard positioning keys and mouse wheel is used for scrolling if not handled by the wrapped widget.
A positioning key that would not move the view, such as :kbd:`Down` with the last row in view
or any of them while the whole content fits, is returned unhandled,
so that a container such as :class:`Pile` moves the focus to the next widget, as it does around a :class:`ListBox`.

A :class:`Scrollable` around a flow widget also accepts a flow size: it then shows all the rows of the wrapped widget.
By default it reports BOX sizing only, so containers lay it out as a box widget.
With ``flow=True`` it reports FLOW as well, and :class:`ScrollBar` around it does too.
A text that a container shows in full when the screen has room, and scrolls when it does not,
is then ``ScrollBar(Scrollable(Text(...), flow=True))``:
as a ``'pack'`` item of a :class:`Pile` it takes the rows of the text,
and as a weighted item it takes the rows left over and scrolls the text in them.
While it has the focus it takes the scrolling keys, also when the whole text is shown,
so :kbd:`Up` and :kbd:`Down` do not move the focus of the container past it.
``flow=True`` needs a flow widget: a fixed widget has no rows for a given number of columns.

A fixed widget wider than the view, such as a :class:`BigText`, also scrolls sideways.
:kbd:`Left` and :kbd:`Right` that the wrapped widget leaves unhandled scroll by a column,
and are returned at the end of the content, so that a :class:`Columns` moves the focus instead.
A notch of the horizontal mouse wheel, or of the vertical wheel with :kbd:`Shift`, scrolls by a column too.
Not every terminal passes :kbd:`Shift` with the wheel on to the application: xterm and the Linux console do not.
A cursor of the wrapped widget that moved is scrolled into view in both directions.
:class:`Scrollable` supports :class:`~urwid.widget.scrollable.SupportsHorizontalScroll`,
so ``HorizontalScrollBar(Scrollable(BigText(...)))`` draws a bar under it.
``ScrollBar(HorizontalScrollBar(Scrollable(...)))`` scrolls both ways:
the vertical bar spans the scrolled rows only, and the cell beside the horizontal bar row is left blank.
With ``visible=None`` each bar is drawn when the content overflows the room the other bar leaves.
A flow widget is rendered at the width of the view, so it never scrolls sideways.
With ``natural_width=True`` it is rendered at the width its ``pack(())`` reports, at least the view width,
so a :class:`Text` or an :class:`Edit` keeps its long lines and scrolls them sideways instead of wrapping them.
A flow widget that has no ``pack(())`` then raises :exc:`~urwid.widget.scrollable.ScrollableError`.
That includes a :class:`Pile` or a :class:`Columns` of :class:`Edit` widgets:
an :class:`Edit` is a flow widget only, so the container cannot measure it with ``pack(())``.
:meth:`Edit.pack` leaves a column for the cursor after the text, so the cursor at the end of the text has a cell.
Right-aligned text gets no such column, because it would be on the left of the text.
While the placeholder is drawn, :meth:`Edit.pack` measures it as well.
:kbd:`Page up` and :kbd:`page down` scroll the view by a page.
With ``page_keys="cursor"`` they move the cursor of a wrapped :class:`Edit` by a page instead, as a text editor does,
and the view moves with it, so the cursor keeps its row on the screen (see :attr:`Scrollable.page_keys`).

.. note::
    :class:`Scrollable` do not recognize if selectable wrapped widget part visible or not
    if wrapped widget do not draw cursor.
    This means, keyboard input maybe forwarded to the wrapped selectable widget even if it not visible.
    **Mouse input is not affected by this limitation** due to known column and raw of mouse event.


Comparing to the :class:`ListBox`,
:class:`Scrollable` handles fixed and flow widgets directly instead of using list of small widgets.
:class:`ListBox` should be used to scroll between widgets, which can be multiline by itself.

.. _scrollable-api:

Scrollable API
--------------
Widget pretending to be scrolled via :class:`ScrollBar` should subclass :class:`Widget`
and implement positioning API:

.. currentmodule:: Scrollable

.. py:method:: get_scrollpos(size=None, focus=False)

    Get scrolling position

    :param size: widget render size. If `size` is not given, the currently rendered number of rows is returned.
    :type size: tuple[int, int] | None
    :param focus: widget is focused
    :type focus: bool
    :return: the index of the first visible row.
    :rtype: int

.. py:method:: set_scrollpos(position: SupportsInt)

    **Optional** method for setting scrolling position.

    Method is called on mouse wheel scroll if it implemented and mouse event was not handled by widget.
    :class:`ScrollBar` does not call :meth:`ListBox.set_scrollpos`, so a :class:`ListBox` keeps scrolling by its focus
    there; a subclass that defines its own method is called.

    If `position` is positive it is interpreted as lines from the top.
    If `position` is negative it is interpreted as lines from the bottom.

.. py:method:: rows_max(size=None, focus=False)

    Get the total number of rows `widget` can render.

    :param size: widget render size. If `size` is not given, the currently rendered number of rows is returned.
    :type size: tuple[int, int] | None
    :param focus: widget is focused
    :type focus: bool
    :return: the number of rows for `size`
    :rtype: int

.. currentmodule:: urwid


.. _listbox-contents:

ListBox Contents
================

:class:`ListBox` is a box widget that contains flow widgets.
Its contents are displayed stacked vertically, and the
:class:`ListBox` allows the user to scroll through its content.
One of the flow widgets displayed in the :class:`ListBox` is its
focus widget.

A :class:`ListBox` also accepts a flow size.
At a flow size it shows all its widgets, and :meth:`ListBox.rows` returns the rows they take.
The whole body is measured, so this is meant for lists short enough for a dialog.
It needs a list walker that reports its length or an estimate of it, or a :class:`TreeWalker`,
and that does not wrap around.

By default a :class:`ListBox` reports BOX sizing only, so containers lay it out as a box widget.
With ``flow=True`` it reports FLOW as well, over a list walker that reports its length or an estimate of it
and does not wrap around; a :class:`TreeWalker` qualifies only when it reports its length.
A container can then give it the rows of all its widgets:

* A weighted ``ListBox(..., flow=True)`` item of a :class:`Pile` takes the rows of its widgets
  when the Pile is rendered at a flow size, and the rows left over when it is rendered at a box size.
  An item with a ``'pack'`` height is rendered at a flow size, so it shows every widget and does not scroll.
* In a :class:`Columns` it is a flow widget like a :class:`Text`,
  so a Columns of it and of columns that are flow widgets only is a flow widget too.
* :class:`BoxAdapter` remains the way to give a :class:`ListBox` a fixed number of rows.

See :ref:`shrink_to_fit <shrink-to-fit>` for a dialog that shrinks to the screen and scrolls its list.

ListBox Focus and Scrolling
---------------------------

The :class:`ListBox` is a box widget that contains flow widgets,
and a flow widget as well with ``flow=True`` (see :ref:`listbox-contents`).
Its contents are displayed stacked vertically, and the
:class:`ListBox` allows the user to scroll through its content.
One of the flow widgets displayed in the :class:`ListBox` is the
focus widget. The :class:`ListBox` passes key presses to the
focus widget to allow the user to interact with it. If the focus widget does
not handle a keypress then the :class:`ListBox` may handle the
keypress by scrolling and/or selecting another widget to become the focus
widget.

The :class:`ListBox` tries to do the most sensible thing when
scrolling and changing focus. When the widgets displayed are all
:class:`Text` widgets or other unselectable widgets then the
:class:`ListBox` will behave like a web browser does when the
user presses *UP*, *DOWN*, *PAGE UP* and *PAGE DOWN*: new text is immediately
scrolled in from the top or bottom. The :class:`ListBox` chooses
one of the visible widgets as its focus widget when scrolling. When scrolling
up the :class:`ListBox` chooses the topmost widget as the focus,
and when scrolling down the :class:`ListBox` chooses the
bottommost widget as the focus.

The :class:`ListBox` remembers the location of the widget in
focus as either an "offset" or an "inset". An offset is the number of rows
between the top of the :class:`ListBox` and the beginning of the
focus widget. An offset of zero corresponds to a widget with its top aligned
with the top of the :class:`ListBox`. An inset is the fraction
of rows of the focus widget that are "above" the top of the
:class:`ListBox` and not visible. The
:class:`ListBox` uses this method of remembering the focus
widget location so that when the :class:`ListBox` is resized the
text displayed will stay roughly aligned with the top of the
:class:`ListBox`.

When there are selectable widgets in the :class:`ListBox` the
focus will move between the selectable widgets, skipping the unselectable
widgets. The :class:`ListBox` will try to scroll all the rows of
a selectable widget into view so that the user can see the new focus widget in
its entirety. This behavior can be used to bring more than a single widget into
view by using composite widgets to combine a selectable widget with other
widgets that should be displayed at the same time.

A row of text that the user chooses by moving the focus to it can be created
with ``Text(markup, selectable=True)``.  It takes the focus but shows no
cursor and returns every key, so the :class:`ListBox` or the application
handles them; wrap it in an :class:`AttrMap` with a ``focus_map`` to mark the
row in focus.

A :class:`ListBox` accepts the input focus even when it is empty.  Created
with ``focus_when_empty=False`` it is not selectable while its body is empty,
so a container moves the focus past it; wrap it in a :class:`ScrollBar` with
``delegate_selectable=True`` to keep that behind a scrollbar.  While such a
ListBox is in focus and empty, its container passes the keys on to its own
parent instead.

At the first row a :class:`ListBox` returns :kbd:`up` unhandled, and at the
last row :kbd:`down`, so a parent :class:`Pile` moves the focus to the widget
above or below the list.  Created with ``edge="stop"`` it consumes those keys
and the focus stays in the list; the attribute :attr:`ListBox.edge` can be
changed later.  An empty ListBox returns the keys in both modes.

:kbd:`home` and :kbd:`end` move the focus to the first and the last widget of
the body, whether it is selectable or not.  Created with
``home_end="selectable"`` they move it to the first and the last selectable
widget instead, so a heading or a divider never takes the focus, and the
widgets before or after it stay in view as far as there is room for them.
A body without a selectable widget is handled as in the default mode, and the
attribute :attr:`ListBox.home_end` can be changed later.
:meth:`ListBox.scroll_to_selectable` does the same for a program, such as one
that binds its own keys to those moves.

A list that loads more rows on demand connects to the ``"edge reached"`` signal
of the ListBox.  It is sent with ``"top"`` or ``"bottom"`` when :kbd:`up`,
:kbd:`down`, :kbd:`page up`, :kbd:`page down` or a wheel notch asks the view to
move past that end of the list and nothing moves, in both ``edge`` modes.  The
end is already in view when it is sent, so a handler may extend the body.

:meth:`ListBox.set_scrollpos` scrolls the view so that a given row of the body
is its first row, as :meth:`Scrollable.set_scrollpos` does.  The view always
contains the focus widget, so the focus stays only while one of its rows is in
the new view.  Otherwise the selectable widget in the view nearest to the edge
the focus left by takes it: searched from the top when the view moved down past
the focus, and from the bottom when the view moved up.  When the view holds no
selectable widget, the widget at that edge takes the focus, as with *UP* and
*DOWN*.

By default each notch of the mouse wheel moves the focus one row, as *UP* and
*DOWN* do.
Created with ``wheel="view"``, the :class:`ListBox` scrolls its view one row
per notch instead, and moves the focus as :meth:`ListBox.set_scrollpos` does,
so the focus stays where it is until it would leave the view.
When the cursor of the selectable widget the focus would move to keeps the view
from moving one row, the widget at the edge takes the focus instead.
The attribute :attr:`ListBox.wheel` can be changed later.
When the cursor of the focus widget keeps the view from moving,
the notch moves the focus as in the default mode.
In both modes a notch at the end of the list is returned unhandled.


Dynamic ListBox with ListWalker
-------------------------------

While the :class:`ListBox` stores the location of its focus
widget, it does not directly store the actual focus widget or other contents of
the :class:`ListBox`. The storage of a
:class:`ListBox`'s content is delegated to a "List Walker"
object. If a list of widgets is passed to the :class:`ListBox`
constructor then it creates a :class:`SimpleListWalker` object
to manage the list.

When the :class:`ListBox` is `rendering a canvas`_ or `handling
input`_ it will:

.. _rendering a canvas: :meth:`ListBox.render`
.. _handling input: :meth:`ListBox.keypress`

1. Call the :meth:`get_focus` method of its list walker object. This method
   will return the focus widget and a position object.
2. Optionally call the :meth:`get_prev` method of its List Walker object one or
   more times, initially passing the focus position and then passing the new
   position returned on each successive call. This method will return the
   widget and position object "above" the position passed.
3. Optionally call the :meth:`get_next` method of its List Walker object one or
   more times, similarly, to collect widgets and position objects "below" the
   focus position.
4. Optionally call the :meth:`set_focus` method passing one of the position
   objects returned in the previous steps.

This is the only way the :class:`ListBox` accesses its contents,
and it will not store copies of any of the widgets or position objects beyond
the current rendering or input handling operation.

The :class:`SimpleListWalker` stores a list of widgets, and uses
integer indexes into this list as its position objects. It stores the focus
position as an integer, so if you insert a widget into the list above the focus
position then you need to remember to increment the focus position in the
:class:`SimpleListWalker` object or the contents of the
:class:`ListBox` will shift.

The :class:`FilteredListWalker` shows the widgets of another list walker that
pass a predicate, such as the rows matching a query typed into an
:class:`Edit`. Its positions are the indices of the source walker, so a position
from the view addresses the same widget in the source, and widgets are added or
removed through the source. The filter_list.py_ example program narrows a list as
a query is typed.

The :class:`GroupedListWalker` shows rows in groups, each under a
:class:`CollapsibleTitle` header that shows or hides the rows of its group.
Its positions are ``(group, row_number)`` for a row and ``(group, None)`` for a
header.  It guarantees that while a row exists, its position and the widget at
it do not change, so the focus stays on its row when rows are added, groups are
toggled or rows are dropped elsewhere.  It does not guarantee which rows are
visible: the list box lays the view out around the focus row, so expanding a
group above the focus can change the top visible row.  A total bound and a
per-group bound drop the oldest rows, rows of collapsed groups first, and
``follow_end`` keeps the focus on the newest row of the focused group.  The
thread_worker.py_ example program logs each run into a group of its own.

Choosing between the three ways to show and hide rows:

- :class:`Collapsible` holds one body in one widget.  It fits a :class:`Pile`
  or a few rows of a list box, but the list box renders the whole focus row, so
  it does not fit a body of thousands of rows.
- :class:`GroupedListWalker` holds the rows themselves, one level deep, so a
  collapsed group costs nothing and the list box renders only the rows in view.
  A :class:`~urwid.ScrollBar` around the list box still walks the positions
  before the view on each redraw, as it does for any list walker.
- :class:`TreeListBox` shows nested levels through a :class:`TreeWalker`.

A custom List Walker object may be passed to the
:class:`ListBox` constructor instead of a plain list of widgets.
List Walker objects must implement the :ref:`list-walker-interface`.

The fib.py_ example program demonstrates a custom list walker that doesn't
store any widgets. It uses a tuple of two successive Fibonacci numbers as its
position objects and it generates Text widgets to display the numbers on the
fly. The result is a :class:`ListBox` that can scroll through an
unending list of widgets.

The browse.py_ example program demonstrates a custom list walker that uses a
tuple of strings as position objects, one for the parent directory and one for
the file selected. The widgets are cached in a separate class that is accessed
using a dictionary indexed by parent directory names. This allows the
directories to be read only as required. The custom list walker also allows
directories to be hidden from view when they are "collapsed".

.. _fib.py: https://github.com/urwid/urwid/blob/master/examples/fib.py
.. _browse.py: https://github.com/urwid/urwid/blob/master/examples/browse.py
.. _filter_list.py: https://github.com/urwid/urwid/blob/master/examples/filter_list.py
.. _thread_worker.py: https://github.com/urwid/urwid/blob/master/examples/thread_worker.py


Setting the Focus
-----------------

The easiest way to change the current :class:`ListBox` focus is
to call the :meth:`ListBox.set_focus` method. This method doesn't
require that you know the :class:`ListBox`'s current dimensions
``(maxcol, maxrow)``. It will wait until the next call to either keypress or
render to complete setting the offset and inset values using the dimensions
passed to that method.

The position object passed to :meth:`set_focus` must be compatible with the
List Walker object that the :class:`ListBox` is using. For
:class:`SimpleListWalker` the position is the integer index of
the widget within the list.

The *coming_from* parameter should be set if you know that the old position is
"above" or "below" the previous position. When the
:class:`ListBox` completes setting the offset and inset values
it tries to find the old widget among the visible widgets. If the old widget is
still visible, if will try to avoid causing the :class:`ListBox`
contents to scroll up or down from its previous position. If the widget is not
visible, then the :class:`ListBox` will:

* Display the new focus at the bottom of the :class:`ListBox` if
  *coming_from* is "above".
* Display the new focus at the top of the :class:`ListBox` if
  *coming_from* is "below".
* Display the new focus in the middle of the :class:`ListBox` if
  coming_from is ``None``.

If you know exactly where you want to display the new focus widget within the
:class:`ListBox` you may call
:meth:`ListBox.set_focus_valign`.  This method lets you specify
the *top*, *bottom*, *middle*, a relative position or the exact number of rows
from the top or bottom of the :class:`ListBox`.

List Walkers
------------

:class:`ListBox` does not manage the widgets it displays
directly, instead it passes that task to a class called a "list walker". List
walkers keep track of the widget in focus and provide an opaque position object
that the :class:`ListBox` may use to iterate through widgets
above and below the focus widget.

A :class:`SimpleFocusListWalker`
is a list walker that behaves like a normal Python list. It may be used any
time you will be displaying a moderate number of widgets.
``SimpleFocusListWalker(widgets, focus=3)`` and
:class:`SimpleFocusDequeWalker` with the same keyword start with the focus on
that index instead of the first widget.  A :class:`ListBox` treats it as the
initial focus of its body: its first render draws the focus widget on the top
row, and moves the focus to the first selectable widget shown below it when the
focus widget is not selectable.  Setting :attr:`ListBox.focus_position` after
creating the ListBox does neither: the focus stays where it was set, below the
widgets before it when they fit in the view, and in the middle of the view
otherwise.

A log or a progress view that grows at the end can be created with
``SimpleFocusListWalker(..., follow_end=True)``, or with a bounded
:class:`SimpleFocusDequeWalker` and the same keyword.  While the focus is on
the last widget, appended widgets take the focus, so the :class:`ListBox`
keeps showing the newest one.  Once the user moves the focus up, appending
leaves it where it is.

If you need to display a large number of widgets you should implement your own
list walker that manages creating widgets as they are requested and destroying
them later to avoid excessive memory use.

List walkers may also be used to display tree or other structures within a
:class:`ListBox`. A number of the `example programs
<http://excess.org/urwid/examples.html>`_ demonstrate the use of custom list
walker classes.

.. seealso:: :class:`ListWalker base class reference <ListWalker>`


.. _list-walker-interface:

List Walker Interface
---------------------

List Walker API Version 1
~~~~~~~~~~~~~~~~~~~~~~~~~

This API will remain available and is still the least restrictive option fo the programmer.
Your class should subclass :class:`ListWalker`.
Whenever the focus or content changes you are responsible for calling :meth:`ListWalker._modified`.

.. currentmodule:: MyV1ListWalker

.. method:: get_focus()

   return a ``(widget, position)`` tuple or ``(None, None)`` if empty

.. method:: set_focus(position)

   set the focus and call ``self._modified()`` or raise an :exc:`IndexError`.

.. method:: get_next(position)

   return the ``(widget, position)`` tuple below *position* passed
   or ``(None, None)`` if there is none.

.. method:: get_prev(position)

   return the ``(widget, position)`` tuple above *position* passed
   or ``(None, None)`` if there is none.

List Walker API Version 2
~~~~~~~~~~~~~~~~~~~~~~~~~

This API is an attempt to remove some of the duplicate code that V1 requires for
many users.  List walker API V1 will be implemented automatically by
subclassing :class:`ListWalker` and implementing the V2 methods.
Whenever the focus or content changes you are responsible for
calling :meth:`ListWalker._modified`.

.. currentmodule:: MyV2ListWalker

.. method:: __getitem__(position)

   return widget at *position* or raise an :exc:`IndexError` or :exc:`KeyError`

.. method:: next_position(position)

   return the position below passed *position* or raise an :exc:`IndexError` or :exc:`KeyError`

.. method:: prev_position(position)

   return the position above passed *position* or raise an :exc:`IndexError` or :exc:`KeyError`

.. method:: set_focus(position)

   set the focus and call ``self._modified()`` or raise an :exc:`IndexError`.

.. attribute:: focus

   attribute or property containing the focus position, or define
   :meth:`MyV1ListWalker.get_focus` as above

List Walker Iteration
~~~~~~~~~~~~~~~~~~~~~

There is an optional iteration helper method that may be defined in any list walker.
When this is defined it will be used by :meth:`ListBox.__iter__` and
:meth:`ListBox.__reversed__`:

.. method:: positions(*, reverse=False)

   return a forward or reverse iterable of positions.
   :class:`ListBox` always passes *reverse* by keyword, so a custom walker may accept it
   either positionally or as keyword-only.

.. currentmodule:: urwid

Tree Widgets
------------

:class:`TreeListBox` shows a tree through a :class:`TreeWalker`.  Each node is
a :class:`TreeNode` or a :class:`ParentNode`, and its
:meth:`TreeNode.load_widget` creates the :class:`TreeWidget` that draws it.
The application never builds a tree widget itself, so a tree widget is
customised by overriding class attributes in a subclass, not by constructor
arguments::

    class FileWidget(urwid.TreeWidget):
        unexpanded_icon = urwid.SelectableIcon(urwid.TreeWidget.Symbols.TRIANGLE_RIGHT, 0)
        expanded_icon = urwid.SelectableIcon(urwid.TreeWidget.Symbols.TRIANGLE_DOWN, 0)
        leaf_icon = urwid.Text(urwid.TreeWidget.Symbols.BULLET)
        connector_lines = True
        line_attr = "tree line"

which renders 22 columns wide, with ``2/`` collapsed, as::

    ▼ /: root
    ├──▼ 1/: nested_1
    │  ├──• 1: child_11
    │  └──• 2: child_12
    └──▶ 2/: nested_2

The icons may be any widgets.  The icon column is as wide as the widest icon
of fixed size, and a click on any of its cells expands or collapses the node.
:attr:`TreeWidget.leaf_icon` is ``None`` by default, which leaves a leaf
without an icon column; with an icon set, the text of a leaf starts in the same
column as the text of a parent at the same depth.

With :attr:`TreeWidget.connector_lines` set, the indentation of each node
shows lines to its parent and to its siblings.  The glyphs are
``line_vertical``, ``line_tee``, ``line_corner`` and ``line_horizontal``, each
one column wide; ``line_tip`` ends the connector next to the icon.
``line_attr`` is the display attribute of the lines and ``line_tip_attr`` the
one of the tip.  A row too narrow for the indentation and one more column
leaves the lines out.  After the child keys of a node change, call
``get_child_keys(reload=True)`` on it, so the lines of the child that was last
and of the one that is now last are drawn again.  A subclass that builds its
own layout in :meth:`TreeWidget.get_indented_widget` places the widget from
:meth:`TreeWidget.get_lines_widget` at the start of the row, as a box column.

:class:`TreeWidget.Symbols <urwid.widget.treetools.TreeSymbols>` lists the
glyphs for icons and lines.  On a terminal without UTF-8 the ASCII ones are
drawn as they are and the light lines with the DEC special graphics character
set; every other glyph is drawn with its replacement from
:func:`set_ascii_fallbacks`, or as ``?``.  The defaults, ``+``, ``-`` and the
light lines, are drawn correctly on every terminal.

Custom Widgets
==============

Widgets in Urwid are easiest to create by extending other widgets. If you are
making a new type of widget that can use other widgets to display its content,
like a new type of button or control, then you should start by extending
:class:`WidgetWrap` and passing the display widget to its constructor.

The :class:`Widget` interface is described in detail in the
:class:`Widget base class reference <Widget>` and is useful if you're looking to modify
the behavior of an existing widget,
build a new widget class from scratch or just want a better understanding of
the library.

One Urwid design choice that stands out is that widgets typically have no
size. Widgets don't store their size on screen, and instead are
passed that information when they need it.

This choice has some advantages:

* widgets may be reused in different locations
* reused widgets only need to be rendered once per size displayed
* widgets don't need to know their parents
* less data to store and update
* no worrying about widgets that haven't received their size yet
* same widgets could be displayed at different sizes to different users
  simultaneously

It also has disadvantages:

* difficult to determine a widget's size on screen
* more parameters to parse
* duplicated size calculations across methods

For determining a widget's size on screen it is possible to look up the size(s)
it was rendered at in the :class:`CanvasCache`. There are plans
to address some of the duplicated size handling code in the container widgets
in a future Urwid release.

The same holds true for a widget's focus state, so that too is passed in to
functions that need it.


Modifying Existing Widgets
--------------------------

The easiest way to create a custom widget is to modify an existing widget.
This can be done by either subclassing the original widget or by wrapping it.
Subclassing is appropriate when you need to interact at a very low level with
the original widget, such as if you are creating a custom edit widget with
different behavior than the usual Edit widgets. If you are creating a custom
widget that doesn't need tight coupling with the original widget then
wrapping is more appropriate.

The :class:`WidgetWrap` class simplifies wrapping existing
widgets. You can create a custom widget simply by creating a subclass of
WidgetWrap and passing a widget into WidgetWrap's constructor.


This is an example of a custom widget that uses WidgetWrap:

.. literalinclude:: wmod.py
   :linenos:

The above code creates a group of RadioButtons and provides a method to
query the state of the buttons.


Widgets from Scratch
--------------------

Widgets must inherit from :class:`Widget`.
Box widgets must implement :meth:`Widget.selectable` and :meth:`Widget.render`
methods, and flow widgets must implement :meth:`Widget.selectable`,
:meth:`Widget.render` and :meth:`Widget.rows` methods.

The default :meth:`Widget.sizing` method returns a set of sizing modes supported
from ``self._sizing``, so we define ``_sizing`` attributes for our flow and
box widgets below.

.. literalinclude:: wanat.py
   :linenos:

The above code implements two widget classes. Pudding is a flow widget and
BoxPudding is a box widget. Pudding will render as much "Pudding" as will fit
in a single row, and BoxPudding will render as much "Pudding" as will fit into
the entire area given.

Note that the rows and render methods' focus parameter must have a default
value of False. Also note that for flow widgets the number of rows returned by
the rows method must match the number of rows rendered by the render method.

To improve the efficiency of your Urwid application you should be careful of
how long your ``rows()`` methods take to execute. The ``rows()`` methods may be called many
times as part of input handling and rendering operations. If you are using a
display widget that is time consuming to create you should consider caching it
to reduce its impact on performance.

It is possible to create a widget that will behave as either a flow widget or
box widget depending on what is required:

.. literalinclude:: wanat_multi.py
   :linenos:

MultiPudding will work in place of either Pudding or BoxPudding above. The
number of elements in the size tuple determines whether the containing widget
is expecting a flow widget or a box widget.


Selectable Widgets
------------------

Selectable widgets such as Edit and Button widgets allow the user to interact
with the application. A widget is selectable if its selectable method returns
True. Selectable widgets must implement the :meth:`Widget.keypress` method to
handle keyboard input.

.. literalinclude:: wsel.py

The SelectablePudding widget will display its contents in uppercase when it is
in focus, and it allows the user to "eat" the pudding by pressing each of the
letters *P*, *U*, *D*, *D*, *I*, *N* and *G* on the keyboard. When the user has
"eaten" all the pudding the widget will reset to its initial state.

Note that keys that are unhandled in the keypress method are returned so that
another widget may be able to handle them. This is a good convention to follow
unless you have a very good reason not to. In this case the *UP* and *DOWN*
keys are returned so that if this widget is in a
:class:`ListBox` the :class:`ListBox` will behave
as the user expects and change the focus or scroll the
:class:`ListBox`.


Widget Displaying the Cursor
----------------------------

Widgets that display the cursor must implement the
:meth:`Widget.get_cursor_coords` method.
Similar to the rows method for flow widgets, this method lets other widgets
make layout decisions without rendering the entire widget. The
:class:`ListBox` widget in particular uses get_cursor_coords to
make sure that the cursor is visible within its focus widget.

.. literalinclude:: wcur1.py
   :linenos:

CursorPudding will let the user move the cursor through the widget by pressing
*LEFT* and *RIGHT*. The cursor must only be added to the canvas when the widget
is in focus. The get_cursor_coords method must always return the same cursor
coordinates that render does.

A widget displaying a cursor may choose to implement :meth:`Widget.get_pref_col`.
This method
returns the preferred column for the cursor, and is called when the focus is
moving up or down off this widget.

Another optional method is :meth:`Widget.move_cursor_to_coords`. This method allows other
widgets to try to position the cursor within this widget. The
:class:`ListBox` widget uses :meth:`Widget.move_cursor_to_coords` when
changing focus and when the user pressed *PAGE UP* or *PAGE DOWN*. This method
must return ``True`` on success and ``False`` on failure. If the cursor may be
placed at any position within the row specified (not only at the exact column
specified) then this method must move the cursor to that position and return
``True``.

.. literalinclude:: wcur2.py
   :linenos:
   :lines: 7-


Widget Metaclass
================

The :class:`Widget` base class has a metaclass defined that uses :class:`MetaSignals`
to allow signals to be defined as a list of signal names
in a ``signals`` class attribute.  This is equivalent to calling
:func:`register_signal` with the class and list of signals and all those
defined in superclasses after the class definition.

.. seealso::

    :class:`Widget metaclass WidgetMeta <WidgetMeta>`
