***********
  Widgets
***********

.. currentmodule:: urwid

The manual also covers :ref:`container widgets <container-widgets>`, :ref:`lists and scrolling <lists-and-scrolling>`,
and :ref:`writing custom widgets <custom-widgets>`.

.. _widget-layout:

Widget Layout
=============

Urwid uses widgets to divide up the available screen space.
This makes it easy to create an interface that adapts to the size of the user's terminal and font.

.. image:: images/widget_layout.png
   :alt: Widget layout figure.
         The topmost widget (a) contains the inner widget (b), at depth 1.
         Widget (b) places the widgets (c), (d) and (e) side by side, at depth 2.
         Widget (e) places the widget (f) above the widget (g), at depth 3.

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
is in focus. The focus is used when handling keyboard input.
If, in the example above, the focus widget of *(b)* is *(e)* and the focus widget of *(e)* is *(f)*,
keyboard input is handled this way:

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

Urwid uses ``maxcol`` and ``maxrow`` for the available columns and rows.
Box widgets receive ``(maxcol, maxrow)``.
Flow widgets receive ``(maxcol,)`` and calculate the height from the width.
Fixed widgets receive ``()`` and determine both dimensions themselves.

A widget may support more than one sizing mode, and :meth:`Widget.sizing` returns the set of modes it supports.
The sizing modes of a decoration or container widget depend on the widgets it contains and on its options.

A widget can also accept a size it does not report.
A :class:`ListBox` renders at a flow size, but reports ``'flow'`` only with ``flow=True``.
See :ref:`listbox-contents`.
A :class:`Frame` renders at a flow size when its body does, and also reports ``'flow'`` only with ``flow=True``.
See :ref:`shrink_to_fit <shrink-to-fit>` for a dialog that takes the rows of its content.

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
       widget; see :ref:`Scrollable Widget <scrollable-widget>`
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
   :alt: Catalog of the content widgets.
         The color of each title shows the sizing modes the widget supports, as the table in Box, Flow and Fixed Widgets
         lists them.
         Basic widgets:
         Text shows content wrapped or clipped to the available width, with attributes.
         Edit is user-editable text with an optional caption.
         SolidFill repeats one character over its area.
         Divider is a horizontal line with space above and below it.
         Notifications shows messages from the oldest to the newest and removes each one after its timeout.
         Controls:
         Button, CheckBox and RadioButton.
         DropDown shows a value and opens a list of options.
         ActionMenu opens a menu, and a submenu opens beside it.
         SelectableIcon is a selectable row with a cursor.
         FileChooser has a file name field above a directory listing with name and size columns.
         Graphic widgets:
         BarGraph draws vertical bars.
         GraphVScale draws labels beside a graph.
         ProgressBar draws a bar and a percentage.
         BigText draws large characters from a font.
         Spinner shows its frames in turn while work runs.
         Terminal widgets:
         Terminal shows the output of a child process.
         TerminalOutput shows output the application writes, with no process.

Basic widgets, controls and graphic widgets are the content with which users
interact. They may also be used as part of custom widgets you create.
Controls are the widgets a user operates to make a choice: :class:`Button`,
:class:`CheckBox`, :class:`RadioButton`, :class:`DropDown`,
:class:`ActionMenu` and :class:`FileChooser`.
The terminal widgets, :class:`Terminal` and :class:`TerminalOutput`, run another program
or show the output of one.
:ref:`terminal-widgets` describes them.

In the figures, the color of a widget's title shows the sizing modes it supports.
Blue stands for box, orange for flow and yellow for fixed.
A widget whose title has more than one color supports each of those modes.
A mode that a widget supports only with some options is drawn the same way,
such as ``'flow'`` for ``ListBox(..., flow=True)``.
In a decoration or container tile, the colors inside the box show which sizing modes the wrapped widgets use.
The table in `Box, Flow and Fixed Widgets`_ lists the exact sizing modes of each widget
and the conditions for each mode.

.. image:: images/urwid_widgets_2.png
   :alt: Catalog of the decoration, container, scroll, pop-up and special widgets.
         The color of each title shows the sizing modes the widget supports.
         Decoration widgets wrap one original_widget:
         Padding adds space at its sides.
         Filler adds space above and below it.
         AttrMap draws it with its attributes possibly altered.
         BoxAdapter gives a box widget a flow size.
         LineBox draws a border around it.
         Container widgets:
         Columns places contents[0], contents[1] and more side by side.
         Pile places contents[0], contents[1] and more above each other.
         Frame has an optional header, a body and an optional footer.
         ListBox scrolls through body[0], body[1] and more.
         GridFlow places cells[0], cells[1] and more in the rows of a grid.
         Overlay draws top_w over bottom_w.
         OverlayStack draws levels[0], levels[1] and more over a base.
         Table has a header row above its body rows.
         Tabs has a row of labels above the body of the selected tab.
         Collapsible has a header row above a body that is shown while it is expanded.
         Scroll widgets:
         ScrollBar draws an optional scrollbar beside a widget that supports scrolling.
         HorizontalScrollBar draws an optional scrollbar row below a widget that scrolls sideways.
         Scrollable makes its original_widget scrollable.
         Pop-up widgets:
         PopUpLauncher wraps an original_widget and opens a pop-up on request.
         PopUpTarget draws pop-ups, as an Overlay, over its original_widget.
         Special widgets:
         WidgetDisable makes its original_widget never selectable.
         WidgetPlaceholder holds an original_widget that can be replaced at run time.

The examples in this chapter render widgets with :func:`~urwid.testing.render_text`
and :func:`~urwid.testing.render_runs`, which return the rows of a canvas as strings (see :ref:`testing`).

.. _text-widgets:

Text Widgets
------------

:class:`Text` shows text markup.
It is a flow widget that wraps its text to the columns it is given,
and a fixed widget as wide as its longest line.
The markup is a string, an ``(attribute, markup)`` pair or a list of markup, as :ref:`text-markup` describes:

    >>> import urwid
    >>> from urwid.testing import render_runs, render_text
    >>> text = urwid.Text([("title", "Hello"), ", world"])
    >>> render_runs(text, (14,))
    [[('title', 'Hello'), (None, ', world  ')]]
    >>> text.text
    'Hello, world'
    >>> text.attrib
    [('title', 5)]
    >>> text.pack()
    (12, 1)

:meth:`Text.set_text` replaces the markup.
:attr:`Text.text` and :attr:`Text.attrib` are read-only, and :meth:`Text.get_markup` returns the markup again.
A newline in the text starts a new line.

``align`` places each line at ``'left'`` (the default), ``'center'`` or ``'right'``.
``wrap`` decides what happens to a line wider than the columns:

- ``'space'``, the default, breaks the line at spaces.
  A word longer than the columns is broken where it reaches the edge.
- ``'any'`` breaks the line at any character.
- ``'clip'`` cuts the line at the edge.
- ``'ellipsis'`` cuts the line and ends it with ``…``, or with ``...`` in an encoding that has no ellipsis character.

::

    >>> render_text(urwid.Text("one two three", align="center"), (9,))
    [' one two ', '  three  ']
    >>> render_text(urwid.Text("one two three", wrap="any"), (9,))
    ['one two t', 'hree     ']
    >>> render_text(urwid.Text("one two three", wrap="clip"), (9,))
    ['one two t']

The ``align`` and ``wrap`` properties change the modes later.
A mode that the text layout does not support raises :exc:`TextError`.
:ref:`text-layout` describes how the layout breaks lines, and how to replace it.

Divider Widgets
---------------

:class:`Divider` is a flow widget that repeats one character across a row.
``top`` and ``bottom`` add blank rows above and below it.
The default character is a space, so ``Divider()`` is an empty row between the widgets of a :class:`Pile`:

    >>> render_text(urwid.Divider("-", top=1), (6,))
    ['      ', '------']

``Divider.Symbols`` holds the usual line characters, such as ``Divider.Symbols.LIGHT_HL``.
The ``div_char``, ``top`` and ``bottom`` attributes can be changed after the widget is created.

SolidFill Widgets
-----------------

:class:`SolidFill` is a box widget that fills its whole area with one character, a space by default.
It is the background behind an :class:`Overlay` and the filler in an empty :class:`Frame` body:

    >>> render_text(urwid.SolidFill("."), (4, 2))
    ['....', '....']

``SolidFill.Symbols`` holds the shade characters, such as ``SolidFill.Symbols.LITE_SHADE``.
The ``fill_char`` attribute can be changed after the widget is created.

BigText Widgets
---------------

:class:`BigText` draws text markup in a large font, several rows high.
The font is an instance of one of the font classes in the ``urwid`` package, such as ``urwid.Thin3x3Font``::

    big = urwid.BigText("42", urwid.Thin3x3Font())
    big.pack()  # (6, 3)

which renders as::

      ┐┌─┐
    └─┼┌─┘
      ┴└─

:func:`get_all_fonts` returns a ``(name, class)`` pair for each font.
The fonts differ in height and in the characters they have.
Each one has the digits, and some have no lowercase letters.
A character that the font has no glyph for is left out.
``font.characters()`` returns the characters a font has.
Most fonts draw with block or box drawing characters,
and a font whose ``utf8_required`` attribute is true needs a UTF-8 terminal.

The attribute of each part of the markup is applied to the glyphs of its characters.
:meth:`BigText.set_text` and :meth:`BigText.set_font` change the text and the font.

:class:`BigText` supports only ``'fixed'`` sizing.
``Padding(big, width="clip")`` makes it a flow widget that is clipped to the columns available,
and a :class:`Filler` around that makes it a box widget.
The bigtext.py_ example program shows every font.

.. _bigtext.py: https://github.com/urwid/urwid/blob/master/examples/bigtext.py

ProgressBar Widgets
-------------------

:class:`ProgressBar` is a flow widget, one row high, that shows how much of a task is done.
``ProgressBar(normal, complete, current=0, done=100)`` draws the bar in the ``normal`` attribute,
and the part from the left edge to ``current / done`` of its width in the ``complete`` attribute.
The percentage is drawn over the middle of the bar:

    >>> bar = urwid.ProgressBar("normal", "complete", current=30, done=60)
    >>> render_runs(bar, (10,))
    [[('complete', '   50'), ('normal', ' %   ')]]

:meth:`ProgressBar.set_completion`, or an assignment to ``current``, moves the bar.
:attr:`ProgressBar.done` changes the amount that counts as complete.
A value below zero draws an empty bar, and a value above ``done`` draws a full one.

A ``satt`` attribute draws the column where the bar ends with a block character of one to seven eighths of a column,
so the bar moves in steps smaller than a column.
The block is drawn in the foreground, so the foreground of ``satt`` is the color of the complete part,
and its background is the color of the normal part.
The smoothing needs UTF-8, and without it the bar moves by whole columns.
A column covered by the percentage text is not smoothed.
A subclass shows another label by overriding :meth:`ProgressBar.get_text`,
and places it with the ``text_align`` class attribute.

BarGraph and GraphVScale Widgets
--------------------------------

:class:`BarGraph` is a box widget that draws vertical bars.
The attribute list names the background first, then the attribute of each segment of a bar.
:meth:`BarGraph.set_data` takes the bars, the value at the top of the graph,
and optionally the values where horizontal lines are drawn.
Each bar is a list of segment values, from the top segment down.
:class:`GraphVScale` is a box widget that draws labels at the heights of the same values,
for a column beside the graph::

    graph = urwid.BarGraph(["bg", "bar"], hatt=["line", "bar line"])
    graph.set_data([[30], [80], [55]], 100, hlines=[50])
    scale = urwid.GraphVScale([(50, "50")], 100)
    row = urwid.Columns([(3, scale), graph])

The bars are stretched across the columns of the graph.
:meth:`BarGraph.set_bar_width` gives each bar a fixed width instead.
When the bars do not fit, :attr:`BarGraph.keep` decides whether the first or the last ones are shown.
``hatt`` gives the attributes of the horizontal lines, over the background and over each segment.
``satt`` gives attributes for the cell shared by two segments, which is then drawn with eighth blocks in UTF-8.
Overriding ``get_data()`` in a subclass to supply the data is deprecated.
Call :meth:`BarGraph.set_data` instead, so that the rendered canvas can be cached.
The graph.py_ example program shows an animated graph with a scale.

.. _graph.py: https://github.com/urwid/urwid/blob/master/examples/graph.py

Notifications Widgets
---------------------

:class:`Notifications` lists messages that disappear after a timeout, with the oldest at the top.
It is a flow widget, usually the footer of a :class:`Frame`.
It takes no rows while it is empty and has no ``default`` text::

    notifications = urwid.Notifications(
        severity_attr={urwid.Severity.WARNING: "warning", urwid.Severity.ERROR: "error"},
    )
    frame = urwid.Frame(body, footer=notifications)

    notifications.notify("saved")
    notifications.notify("disk almost full", severity=urwid.Severity.WARNING, timeout=None)

A message stays for ``timeout`` seconds.
The default is 5 seconds, unless the widget or the :meth:`~Notifications.notify` call sets another value.
``timeout=None`` keeps the message until :meth:`~Notifications.dismiss` or :meth:`~Notifications.clear` removes it.
``max_count=1`` turns the list into a status line, where each new message replaces the last one.
``default`` is the text shown while there is no message::

    status = urwid.Notifications(max_count=1, default="q: quit")

The alarm that dismisses a message is set on the ``loop`` given to the widget,
or else on the loop the calling thread runs when :meth:`~Notifications.notify` is called.
A thread that only copied the loop's context, such as one from ``asyncio.to_thread``, does not count.
A message with a timeout posted before the loop runs needs ``loop=``.
Call the widget only from the thread running the loop.
Another thread hands its message over with :meth:`MainLoop.call_from_thread`.
``examples/notifications.py`` shows the widget as a footer.


Spinner Widgets
---------------

:class:`Spinner` is a :class:`Text` widget that shows its frames in turn while some work runs.
It is for work without a known total, where a :class:`ProgressBar` has nothing to show.
It shows only the frame, so a label goes into its own :class:`Text` next to it::

    spinner = urwid.Spinner(urwid.Spinner.Frames.BRAILLE)
    row = urwid.Columns([(urwid.PACK, spinner), urwid.Text("loading")], dividechars=1)

    spinner.start()  # when the work begins
    spinner.stop()  # when it ends, on every path

:meth:`~Spinner.start` sets an alarm that shows the next frame every ``interval`` seconds.
The alarm is set on the ``loop`` given to the widget,
or else on the loop the calling thread runs when :meth:`~Spinner.start` is called.
A thread that only copied the loop's context, such as one from ``asyncio.to_thread``, does not count.
The frame is chosen from the time elapsed since the start,
so a late alarm skips frames instead of slowing the spinner down.
:meth:`~Spinner.stop` removes the alarm and shows the ``idle`` text.
By default this text is spaces as wide as a frame, so a ``PACK`` cell keeps its width.
Stop a spinner that leaves the screen, because the pending alarm keeps it alive.
An application with its own tick calls :meth:`~Spinner.step` instead, which needs no loop.
Call the widget only from the thread running the loop.
Another thread hands the call over with :meth:`MainLoop.call_from_thread`.
``examples/spinner.py`` shows every preset of :class:`Spinner.Frames <urwid.widget.spinner.SpinnerFrames>`.


.. _controls:

Controls
========

:class:`Button`, :class:`CheckBox` and :class:`RadioButton` send a signal
when the user activates them with :kbd:`enter`, :kbd:`space` or a mouse click.
A button sends ``'click'``, and a check box or a radio button sends ``'change'``.
A program presses a button with :meth:`Button.press`, changes a check box with :meth:`CheckBox.toggle_state`
and selects a radio button with :meth:`RadioButton.toggle_state`.
Each of these sends the same signal as the keys and the mouse.
:class:`GridFlow` arranges a group of them in equal-width cells,
or in cells as wide as each widget packs to with ``options('pack')``.

A signal callback gets the widget as its first argument.
The ``user_data`` given to :func:`connect_signal`, or to the widget with its callback, is passed after the signal's
own arguments.
All three are flow widgets, and fixed widgets as wide as the label with its brackets or its mark.
They take ``'activate'`` from the command map, :kbd:`enter` and :kbd:`space` by default, and return every other key.

Button Widgets
--------------

A :class:`Button` shows its label between ``<`` and ``>``:

    >>> render_text(urwid.Button("OK"), (8,))
    ['< OK   >']

It sends ``'click'`` with no further arguments.
``on_press`` and ``user_data`` connect one callback when the button is created::

    def save(button: urwid.Button, path: str) -> None:
        write_file(path)

    button = urwid.Button("Save", on_press=save, user_data="notes.txt")

The keys, a press of the left mouse button and the program all go through :meth:`Button.press`,
which sends the signal.
A subclass overrides :meth:`Button.press` to change what a press does.
:meth:`Button.set_label` replaces the label markup, and :attr:`Button.label` returns its text.
``align`` and ``wrap`` lay out the label as they do for a :class:`Text`.

The ``left`` and ``right`` keywords replace a bracket with other markup, such as ``"["``.
Markup with no text, such as ``""``, leaves the bracket out,
so ``Button(label, left="", right="")`` is clickable plain text.
The cursor rests on the first character of the label while the button is in focus.
``cursor_position=None`` hides it, as it does for a :class:`SelectableIcon`.

CheckBox Widgets
----------------

A :class:`CheckBox` has the state ``True``, ``False`` or ``"mixed"``, shown as ``[X]``, ``[ ]`` or ``[#]``
before its label.
Activating it moves to the next state, from ``False`` to ``True`` and back to ``False``.
With ``has_mixed=True`` the cycle goes through ``"mixed"`` after ``True``,
for a box that stands for a group of options that are partly set:

    >>> box = urwid.CheckBox("Bold", has_mixed=True)
    >>> for _ in range(3):
    ...     box.toggle_state()
    ...     print(render_text(box, (10,)), box.state)
    ['[X] Bold  '] True
    ['[#] Bold  '] mixed
    ['[ ] Bold  '] False

:attr:`CheckBox.state` reads the state, and :meth:`CheckBox.set_state` or an assignment to it sets it.
The program can set ``"mixed"`` even without ``has_mixed``, which only decides whether the user reaches it.
A state that is not one of the three raises ``ValueError`` from the constructor
and ``CheckBoxError`` from :meth:`CheckBox.set_state`.
``set_state(state, do_callback=False)`` sets the state without sending signals.

A change of the state sends two signals, and setting the state it already has sends none:

- ``'change'`` is sent before the state changes, with the new state.
  :attr:`CheckBox.state` still holds the old one.
- ``'postchange'`` is sent after the state changes, with the old state.
  :attr:`CheckBox.state` holds the new one.

``on_state_change`` and ``user_data`` connect one ``'change'`` callback when the box is created.
``checked_symbol``, ``unchecked_symbol`` and ``mixed_symbol`` replace the character between the brackets.
``CheckBox.Symbols`` holds common choices, such as ``CheckBox.Symbols.CHECK_MARK``.

RadioButton Widgets
-------------------

A :class:`RadioButton` is a check box that belongs to a group, in which one button at a time is selected.
The group is a list that the application creates, and each button appends itself to it.
The default state ``"first True"`` selects the first button added to an empty group:

    >>> group = []
    >>> small = urwid.RadioButton(group, "Small")
    >>> large = urwid.RadioButton(group, "Large")
    >>> render_text(urwid.Pile(group), (10,))
    ['(X) Small ', '( ) Large ']
    >>> large.set_state(True)
    >>> [button.state for button in group]
    [False, True]
    >>> small.selected_button.label
    'Large'

Activating a button selects it, and activating a selected button changes nothing,
so the user cannot clear the selection.
The program can, with ``set_state(False)``, and a group whose buttons are all created with ``state=False``
starts with no selection.
The ``selected_button`` property returns the selected button of the group, or ``None`` when no button is selected.

A button sends ``'change'`` and ``'postchange'`` as a :class:`CheckBox` does.
Selecting a button sends its own signals first.
Then the button that was selected before is cleared and sends its signals.
A ``'change'`` callback connected to every button of a group therefore runs twice for one choice,
and the callback checks the new state to tell the two calls apart.

SelectableIcon Widgets
----------------------

:class:`SelectableIcon` is a :class:`Text` widget that takes the focus.
While it is in focus, it shows the cursor at a fixed position in its text, ``cursor_position``,
which is the first character by default.
It is the part of :class:`Button`, :class:`CheckBox` and :class:`RadioButton` that takes the focus.
It can also be used on its own as a row of a menu or of a :class:`ListBox`
that the user chooses by moving the focus to it::

    rows = [
        urwid.AttrMap(urwid.SelectableIcon(name), None, focus_map="reversed")
        for name in ("red", "green", "blue")
    ]
    listbox = urwid.ListBox(urwid.SimpleFocusListWalker(rows))

It handles no keys and no mouse events.
It returns every key, so the container or the application acts on :kbd:`enter`.
``cursor_position=None`` shows no cursor, which makes it the same as ``Text(markup, selectable=True)``.
See :ref:`ListBox Focus and Scrolling <listbox-focus-scrolling>`.

DropDown Widgets
----------------

:class:`DropDown` shows the selected option of a list of options, followed by an indicator.
:kbd:`enter`, :kbd:`space` or a mouse click opens a pop-up list of all the options, with the selected one in focus.
Activating an option in the list selects it and closes the list.
:kbd:`esc` closes the list without a change.
The list opens below the widget, or above it when it does not fit below.
It shows at most ``max_visible_items`` options at once and scrolls through the rest.

- ``None`` in the options draws a separator line.
- The indexes given as ``disabled`` are options that cannot be chosen.
  They are shown in the list in the attribute of ``disabled_map``.
- :kbd:`up`, :kbd:`down`, :kbd:`home` and :kbd:`end` skip separators and disabled options,
  and :attr:`DropDown.selected` cannot name either of them.
  It starts on the first option that can be chosen, unless ``selected`` names another.

A drop-down with a single option that can be chosen has nothing to choose, so it is read-only.
It is not selectable, is drawn in the attribute of ``disabled_map``, opens no list,
and leaves the key or the click to the widgets above it.
``DropDown(..., border=True)`` draws a box around the open list, in the attribute of ``attr_map``.
When the list scrolls, the scroll bar is outside the box.
Without ``border=True`` the list has no border.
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

The list is a pop-up, so :class:`DropDown` needs a :class:`PopUpTarget`.
See :class:`DropDown` for the requirement.

The tour.py_ example program shows two drop-down widgets.

.. _tour.py: https://github.com/urwid/urwid/blob/master/examples/tour.py

ActionMenu Widgets
------------------

:class:`ActionMenu` opens a list of actions, such as a context menu or the menu behind a button.
Each entry of its item list is a :class:`MenuItem`, markup for an item with that label,
or ``None`` for a separator::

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
chosen :class:`MenuItem`, after its ``'close'`` signal.
:kbd:`esc` or a click outside closes the list without a choice.

- ``show_keys=True`` draws the keys in a column before the labels.
  Without it the menu draws no key, and the label marks it, as ``"(O)pen"`` does.
- An item with a ``submenu`` opens its child list beside the row on :kbd:`enter`.

  - A child of the top list opens on the side that ``align`` prefers.
  - A deeper child opens in the direction its parent list went.
  - Near a screen edge, either kind opens on the other side of its parent list.

  The arrows follow where the child is drawn.
  The arrow back towards the parent closes only the child, as :kbd:`esc` does,
  and the other arrow on a submenu row opens a further child.
  In the top list either arrow opens a child.
- ``pass_arrows_below=True`` is for a menu bar.
  While the launcher has the focus, :kbd:`left` and :kbd:`right` on a row of the top list with no submenu
  then go to the widgets under the list.
  When one of them takes the arrow, as a :class:`Columns` of menu launchers does by moving the focus,
  the list closes.
  Otherwise the list stays open and the arrow is returned unhandled.
  A lone menu leaves it ``False`` and keeps the arrow in its list.
- ``align="right"`` lines up the right edges of the list and the launcher,
  for a menu at the right edge or a right-to-left interface.
- ``placement="center"`` opens the list in the middle of the
  :class:`PopUpTarget` rather than at the launcher's edge, for a chooser
  that belongs to the whole screen rather than to the launcher.
- ``border=False`` draws the list without its box.
- The ``scrollbar_`` keyword arguments are passed to the :class:`ScrollBar`
  of each list, as for :class:`DropDown`.

The launcher is a label with :attr:`ActionMenu.menu_indicator` after it,
or any widget given as ``launcher``, such as a row of a :class:`ListBox`.
The keys in ``open_keys`` and a press of a button in ``open_buttons`` open the list where ``placement`` says.
Every other key and button goes to the launcher.
When the mouse opens the list, the row also gets the focus through :meth:`Widget.request_focus`.
:meth:`ActionMenu.open_at` opens the list below a cell of the launcher, whatever ``placement`` says,
so an application's own mouse handler can open a context menu at the pointer.

A menu with no item that can be chosen opens nothing.
Its label launcher is then not selectable and is drawn with ``disabled_map``.
A launcher widget keeps all its keys and buttons.

A :class:`MenuItem` is immutable.
An application that enables or disables items as its state changes
assigns new items to :attr:`ActionMenu.items`, with copies made by ``dataclasses.replace``.
An open list shows them at once::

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

.. _edit-widgets:

Edit Widgets
------------

:class:`Edit` is a flow widget for text that the user types, after an optional caption.
The caption is text markup that is drawn before the text and cannot be edited.
:attr:`Edit.edit_text` holds the text, and :attr:`Edit.edit_pos` holds the cursor position,
as an offset into the text:

    >>> name = urwid.Edit("Name: ", "Ann")
    >>> render_text(name, (12,))
    ['Name: Ann   ']
    >>> name.edit_pos
    3
    >>> name.keypress((12,), "y")
    >>> name.edit_text, name.edit_pos
    ('Anny', 4)

- The cursor starts at the end of the text, unless ``edit_pos`` is given.
  A position outside the text is clipped to it.
- :meth:`Edit.set_edit_text`, or an assignment to :attr:`Edit.edit_text`, replaces the text.
  The cursor keeps its position, clipped to the new text, unless the call gives ``edit_pos``.
- :meth:`Edit.insert_text` inserts text at the cursor and moves the cursor after it.
- :meth:`Edit.set_caption` replaces the caption, and :attr:`Edit.caption` returns its text.

A printable character typed while the edit is in focus is inserted at the cursor.
The cursor keys, :kbd:`Home`, :kbd:`End`, :kbd:`Backspace` and :kbd:`Delete` move the cursor and delete text.
The edit returns every key it does not use, so the container can move the focus with it.
These options change what the keys do:

- ``multiline=True`` makes :kbd:`Enter` insert a newline.
  Without it, :kbd:`Enter` sends ``'submit'`` with the text and is returned to the container.
- ``allow_tab=True`` makes :kbd:`Tab` insert a tab.
  With the default ``expand_tabs=True`` the tab is inserted as spaces up to the next tab stop,
  and with ``expand_tabs=False`` as a tab character.
  Without ``allow_tab`` the key is returned, so a container can move the focus with it.
- ``mask`` is a character drawn in place of each character of the text, for a password.
  :attr:`Edit.edit_text` still holds the typed text, :attr:`Edit.mask` gives the mask, and setting it or
  :meth:`Edit.set_mask` changes or removes it.
- ``max_length`` is the longest text allowed, counted in characters.
  A key that would make the text longer inserts nothing and is returned.
  :meth:`Edit.set_edit_text` and :meth:`Edit.insert_text` raise ``ValueError`` for a longer text instead.
- A key mapped to ``'menu'`` in the command map, :kbd:`Esc` by default, sends ``'cancel'`` with the text
  and is returned.

::

    >>> pin = urwid.Edit("PIN: ", mask="*", max_length=4)
    >>> for key in "12345":
    ...     pin.keypress((10,), key)
    '5'
    >>> render_text(pin, (10,))
    ['PIN: **** ']
    >>> pin.edit_text
    '1234'

``align`` and ``wrap`` lay out the caption and the text together, as they do for a :class:`Text`.
A right-aligned edit suits a number:

    >>> render_text(urwid.Edit("$ ", "12.5", align="right"), (10,))
    ['    $ 12.5']

A ``placeholder`` is markup drawn after the caption while the text is empty, such as a hint of what to type.
It is not part of the text, and :attr:`Edit.edit_text` stays empty:

    >>> host = urwid.Edit("Host: ", placeholder=("hint", "localhost"))
    >>> render_runs(host, (16,))
    [[(None, 'Host: '), ('hint', 'localhost'), (None, ' ')]]

A placeholder that needs more rows than the empty edit is cut to those rows,
so that the height does not change on the first key.
``placeholder_grow=True`` adds the rows instead, and the default ``None`` adds them for a multiline edit only.

An edit sends these signals about its text, with the edit as the first argument:

- ``'change'`` is sent with the new text before the text changes, so :attr:`Edit.edit_text` still holds the old one.
  The callback cannot change the text, because the new text is stored after it returns.
- ``'postchange'`` is sent with the old text after the text changes.
  The callback can change the text, which sends both signals again,
  so it checks that it does not change the text it has already changed.
- ``'submit'`` and ``'cancel'`` are sent with the text, as described above.
- ``'validation'`` is sent with the old and the new :attr:`Edit.validation`, as described below.

Every call of :meth:`Edit.set_edit_text` sends ``'change'`` and ``'postchange'``,
also when the new text equals the old one.
A key that changes the text goes through :meth:`Edit.set_edit_text` too.

A ``validator`` checks the whole text after each change.
It is a callable that gets the text and returns:

- ``None`` or an empty iterable when the text is valid.
- A string, which is an error message.
- A :class:`ValidationMessage`, a pair of a :class:`Severity` and a message.
- An iterable of :class:`ValidationMessage`.

The result is :attr:`Edit.validation`, a tuple of :class:`ValidationMessage`,
and :attr:`Edit.severity` is the worst :class:`Severity` in it, or ``None`` when it is empty.
The severities are, from the mildest, ``DEBUG``, ``INFO``, ``WARNING``, ``ERROR`` and ``CRITICAL``.
``DEBUG`` is 0, so a test for a missing severity uses ``is None``.
The validator runs after ``'postchange'``, when it is assigned, and when :meth:`Edit.validate` is called,
which is for a check that depends on something besides the text.
It does not refuse keys, and it does not stop ``'submit'``.
The application reads :attr:`Edit.validation` to refuse a value.

``validation_attr`` maps each severity to the attribute the whole edit, caption included, is drawn with,
and ``validation_focus_attr`` does the same while the edit is in focus.
A severity with no entry draws the edit with its own attributes:

    >>> def check_port(text):
    ...     if not text.isdecimal():
    ...         return "not a number"
    ...     if int(text) < 1024:
    ...         return urwid.ValidationMessage(urwid.Severity.WARNING, "needs root")
    ...     return None
    >>> port = urwid.Edit(
    ...     "Port: ",
    ...     "80",
    ...     validator=check_port,
    ...     validation_attr={urwid.Severity.ERROR: "error", urwid.Severity.WARNING: "warning"},
    ... )
    >>> port.validation
    (ValidationMessage(severity=<Severity.WARNING: 2>, message='needs root'),)
    >>> render_runs(port, (10,))
    [[('warning', 'Port: 80  ')]]
    >>> port.set_edit_text("8080")
    >>> port.validation, port.severity
    ((), None)

A :class:`Notifications` widget can show the messages, since it takes the same :class:`Severity`.

:class:`IntEdit` accepts only the digits 0 to 9.
After each key it removes the leading zeros before the cursor, and keeps a single ``0``.
:meth:`IntEdit.value` returns the text as an ``int``, or 0 when it is empty:

    >>> count = urwid.IntEdit("Count: ", 42)
    >>> count.keypress((20,), "x")
    'x'
    >>> count.value()
    42

The number of digits is limited to what ``sys.get_int_max_str_digits()`` allows.
:class:`~urwid.numedit.IntegerEdit` and :class:`~urwid.numedit.FloatEdit` in ``urwid.numedit``
add other bases, negative numbers and decimal fractions.

:class:`Edit` handles the readline editing commands described in :class:`CommandMap`,
which move and delete by word and to the line ends.
No key is mapped to them by default.
:meth:`CommandMap.bind_readline` maps the usual readline keys,
such as :kbd:`ctrl a`, :kbd:`ctrl e`, :kbd:`ctrl w` and :kbd:`meta b`.
It maps them either on the shared ``urwid.command_map``
or on a copy that a subclass sets as its ``_command_map``::

    class ReadlineEdit(urwid.Edit):
        _command_map = urwid.command_map.copy()
        _command_map.bind_readline()

An :class:`Edit` created with ``undo_limit`` keeps that many changes made by keys.
The ``'undo'`` command takes them back, and the ``'redo'`` command makes them again.
:meth:`CommandMap.bind_readline` maps :kbd:`ctrl _` to ``'undo'``.
Setting the text from the application clears this history, so that a reused edit does not bring back an earlier value.
A change that the application makes inside ``with edit.editing():`` is one step of the history instead.

An :class:`Edit` given a ``kill_buffer`` list puts into it the text that the word and line delete commands remove.
The ``'yank'`` command (:kbd:`ctrl y` in the preset) inserts the newest entry.
Several edits can share one list.

The tour.py_ example program shows such an edit.

An :class:`Edit` overwrites while :attr:`Edit.overwrite` is set: text typed replaces the characters after the cursor
instead of moving them along, up to the end of the line.
A line break, a combining mark and the text that ``'yank'`` brings back are still inserted,
and a selection is replaced as it is.
An edit at its ``max_length`` can still be typed over.
The focused edit draws a block cursor while overwriting, in a terminal that draws cursor shapes.
While inserting it draws a bar cursor when a key can switch the mode,
and keeps the shape of :meth:`display.raw.Screen.set_cursor_shape` or the terminal's own otherwise.
It sends ``"overwrite"`` when the mode changes, for a status line that shows it.
The ``'toggle overwrite'`` command switches the mode.
No key is mapped to it by default, because many applications use :kbd:`insert` for an action of their own;
an application that wants :kbd:`insert` binds it::

    from urwid.command_map import Command

    keys = urwid.command_map.copy()
    keys.bind_readline()
    keys.bind(Command.TOGGLE_OVERWRITE, "insert")
    edit._command_map = keys

The edit.py_ example program sets such a map on its text, with a status line that shows "OVR",
and lists the keys in :menuselection:`Help --> Keys`.

An application that shows the cursor position of an :class:`Edit` connects to its ``"edit_pos"`` signal.
Every cursor move sends this signal with the old and the new position,
whether it comes from keys, the mouse, a new text or the ``edit_pos`` property.

An :class:`Edit` colors its text by content in one of two ways.
A ``highlighter`` is a callable that gets the edit text and returns it as text markup.
The edit calls it when it is drawn, at most once for each text and validation,
and only after the new text has been validated.
The highlighter can therefore read :attr:`Edit.validation` to color an error::

    def highlight(text):
        return [("keyword", word) if word in KEYWORDS else word for word in re.split(r"(\W+)", text) if word]

    edit = urwid.Edit("> ", highlighter=highlight)

The other way is :attr:`Edit.edit_attrib`, which takes the attribute runs over the edit text directly.
It is for a lexer too slow to run on every key.
A change of the text clears the runs,
and a result that arrives later is applied only while the text is still the one it was computed from::

    def lex_later(edit, old_text):
        text = edit.edit_text
        loop.set_alarm_in(0.3, lambda _loop, _data: apply_runs(edit, text))

    def apply_runs(edit, text):
        if edit.edit_text == text:
            edit.edit_attrib = slow_lexer(text)

    urwid.connect_signal(edit, "postchange", lex_later)

The comparison of the text is required, because a key typed before the alarm fires changes the text again.
Runs for a longer text raise ``ValueError`` from the alarm,
and runs for another text of the same length color the wrong characters.
The alarm of the later key brings the right colors.
The exception is an ``"edit_pos"`` handler that raises after the new text is stored,
so that no ``"postchange"`` is sent for it.
A highlighter and the runs color parts of the text,
so they cannot be combined with ``validation_attr`` or ``validation_focus_attr``, which color the whole text.

An :class:`Edit` created with ``allow_select=True`` selects text with a drag of the left mouse button.
The character pressed and the character released on are both selected, as in a terminal's own selection.
It also selects with the keyboard, as text editors do.
:kbd:`shift` with a key bound to a cursor command, such as :kbd:`shift left`, :kbd:`shift down` or :kbd:`shift end`,
moves the cursor and extends the range from where the cursor was.
:kbd:`left` and :kbd:`right` go to the start and the end of the range, and every other cursor move clears it.
The edit returns a :kbd:`shift` key it does not select with, and the ``CommandMap`` binding of a :kbd:`shift` key wins.

- The range is :attr:`Edit.highlight`, which typing and the delete keys replace or delete.
- :attr:`Edit.selected_text` is the text of the range.
- ``select_attr`` is the display attribute the range is drawn with, placed over the colors of a ``highlighter``.
- The ``"highlight"`` signal is sent once the drag ends, not for each step of it,
  and once for each :kbd:`shift` key.

::

    edit = urwid.Edit("> ", allow_select=True, select_attr="selected")
    urwid.connect_signal(edit, "highlight", lambda _edit, _old, new: status.set_text(str(new)))

To copy, read :attr:`Edit.selected_text`.
:meth:`Edit.insert_text` replaces the range, and ``insert_text("")`` deletes it.
Call it inside :meth:`Edit.editing` for a cut that :meth:`Edit.undo` takes back.
A drag released over another widget selects nothing.
In a running :class:`MainLoop` the range that the drag shows is dropped at that release.
Without a running loop, the range stays drawn until the edit loses focus, gets a key, or is pressed again.
While the application has mouse tracking on, the terminal's own selection needs its modifier key,
usually :kbd:`shift`.
The edit.py_ example program uses ``allow_select``.

A :class:`PathCompleter` is a ``text_completer`` for a path.
:kbd:`tab` completes the component around the cursor from the entries of its directory,
and adds a separator after a directory.
When several names match, :kbd:`tab` cycles through them.
Relative text is taken from its ``base_dir``::

    edit = urwid.Edit("File: ", text_completer=urwid.PathCompleter(base_dir=project_dir))

It lists entries through a :class:`~urwid.widget.DirectoryReader`, the same policy a :class:`FileChooser` uses,
so ``root_dir``, hidden entries and the kinds shown are decided in one place.

File Chooser Widgets
--------------------

:class:`FileChooser` is a path field above a sortable :class:`Table` of one directory,
for an Open or Save As dialog.
The application puts it into a dialog with its own buttons and calls :meth:`FileChooser.accept` from the OK button.
:kbd:`enter` in the field and the activation of a file row accept as well::

    chooser = urwid.FileChooser(start_dir, must_exist=False, patterns=("*.txt",))

    def accepted(chooser, paths):
        if paths[0].exists():
            ask_overwrite(paths[0])
            return True  # veto: the dialog stays open until the answer
        save(paths[0])
        return False

    urwid.connect_signal(chooser, "accept", accepted)
    urwid.connect_signal(chooser, "refused", lambda chooser, path, reason: show_message(f"{path}: {reason}"))

The field and the list follow each other.
Moving in the list writes the path of the focused row into the field.
Typing focuses the row that matches, and shows a directory typed with its separator, without rewriting the text.
:kbd:`tab` completes the field, and gives the focus to the list when nothing completes.
In the list, :kbd:`enter` or :kbd:`right` enters a directory, :kbd:`left` goes to the parent,
and a printable key goes back to the field.
On Windows, a drive root lists the other drives first, so :kbd:`enter` on ``D:\`` changes the drive.
A drive or a network share can also be typed into the field, such as ``D:\`` or ``\\server\share\``.
A line separates the field from the list, and ``field_attr`` gives the field the look of an input box.
``divider=None`` leaves the line out.

A directory is entered, never accepted, unless it is the directory shown.
With ``select=urwid.FileKind.DIRECTORY`` the list starts with a ``.`` row,
and an empty field accepts the directory shown.
``multiple=True`` adds a mark column.
:kbd:`insert` and :kbd:`space` mark the focused row, the marks are kept across directories,
and :attr:`FileChooser.selection` holds them.

``root_dir`` limits what is listed, completed and accepted to that directory.
The limit is checked on resolved paths, so a symbolic link or ``..`` does not lead out of it.
It is not a sandbox, because an accepted path can be replaced before the application opens it.
The application therefore opens it as it would open any path a user typed.

The edit.py_ example program is a file editor that shows the chooser working
together with other widgets:

* syntax highlighting of the text through the ``highlighter`` of
  :class:`Edit`, with tokens from pygments
* Open and Save As dialogs built on the chooser, for browsing to the file
* a dialog that vetoes ``"accept"`` to stay open while the program checks the
  choice, and a question before Save As replaces an existing file
* a classic menu bar of :class:`ActionMenu` launchers, opened with
  :kbd:`meta f`, :kbd:`meta e` or :kbd:`f10`, with :kbd:`left` and
  :kbd:`right` moving between the open menus
* text selected with a mouse drag and drawn with ``select_attr``
* Cut and Copy items, enabled while text is selected, that put the text on the terminal's clipboard
  through :meth:`display.raw.Screen.copy_to_clipboard`, on terminals that accept OSC 52 clipboard writes

.. _edit.py: https://github.com/urwid/urwid/blob/master/examples/edit.py

.. _decoration-widgets:

Decoration Widgets
==================

Decoration widgets alter the appearance or position of a single other widget.
The widget they wrap is available as the
:attr:`original_widget <WidgetDecoration.original_widget>` property.
When several decoration widgets are nested, the
:attr:`base_widget <WidgetDecoration.base_widget>` property gives the innermost original_widget.
:attr:`Widget.base_widget` points to ``self`` on all non-decoration widgets,
so it is safe to use on any widget.

.. _padding-widgets:

Padding Widgets
---------------

:class:`Padding` places a widget in fewer columns than it is given, with blank columns at its sides.
``width`` decides how many columns the widget gets:

- A number is that many columns.
- ``'pack'`` is the width the widget packs to:
  its own width for a fixed widget, and the width of the longest line for a :class:`Text`.
- ``("relative", percentage)`` is that percentage of the columns, after ``left`` and ``right`` are taken off.
  This is the default, at 100 percent.
- ``'clip'`` renders a fixed widget at its own width and cuts off what does not fit.
  The :class:`Padding` is then a flow widget.

``align`` places the widget in the remaining columns at ``'left'`` (the default), ``'center'`` or ``'right'``,
or at ``("relative", percentage)``, where 0 is the left edge and 100 the right edge.
``left`` and ``right`` are columns of padding that are always added on that side:

    >>> render_text(urwid.Padding(urwid.Text("Hi"), align="center", width=6), (10,))
    ['  Hi      ']
    >>> render_text(urwid.Padding(urwid.Text("Hi"), align="right", width="pack"), (10,))
    ['        Hi']
    >>> render_text(urwid.Padding(urwid.Text("Hi"), left=2, right=2), (10,))
    ['  Hi      ']

``min_width`` is the smallest number of columns the widget gets, whichever ``width`` is used except ``'clip'``.
A relative width shrinks no further than it, and a number or ``'pack'`` below it is raised to it:

    >>> render_text(urwid.Padding(urwid.Divider("-"), width=("relative", 50)), (10,))
    ['-----     ']
    >>> render_text(urwid.Padding(urwid.Divider("-"), width=("relative", 50), min_width=8), (10,))
    ['--------  ']
    >>> render_text(urwid.Padding(urwid.Text("Hi", align="right"), width="pack", min_width=5), (10,))
    ['   Hi     ']

A widget that gets more columns than are available is given the available columns,
A ``'clip'`` widget aligned left is cut on the right, one aligned right is cut on the left,
and a centered one is cut on both sides.
The ``align``, ``width``, ``left``, ``right`` and ``min_width`` attributes can be changed after the widget is created.
A :class:`Padding` supports the sizing modes of the widget it wraps,
and ``'fixed'`` as well for a flow widget with a width given in columns.

.. _filler-widgets:

Filler Widgets
--------------

:class:`Filler` is a box widget that places a widget in fewer rows than it is given, with blank rows above and below.
Its most common use is to give a flow widget a box size,
such as a :class:`Text` as the topmost widget or as the body of a :class:`Frame`.
``height`` decides how many rows the widget gets:

- ``'pack'``, the default, is the number of rows a flow widget needs at the given width.
- A number is that many rows of a box widget.
- ``("relative", percentage)`` is that percentage of the rows of a box widget, after ``top`` and ``bottom``
  are taken off.
  ``min_height`` is the smallest number of rows it shrinks to.

``valign`` places the widget at ``'top'``, ``'middle'`` (the default) or ``'bottom'``,
or at ``("relative", percentage)``, where 0 is the top and 100 the bottom.
``top`` and ``bottom`` are rows of padding that are always added on that side:

    >>> render_text(urwid.Filler(urwid.Text("Hi")), (4, 3))
    ['    ', 'Hi  ', '    ']
    >>> render_text(urwid.Filler(urwid.Text("Hi"), valign="top", top=1), (4, 3))
    ['    ', 'Hi  ', '    ']
    >>> render_text(urwid.Filler(urwid.SolidFill("x"), height=("relative", 50), min_height=3), (4, 4))
    ['xxxx', 'xxxx', 'xxxx', '    ']

A flow widget that needs more rows than are available is cut at the bottom.
When it has a cursor below the cut, its top rows are cut instead, so that the cursor stays visible.
``shrink_to_fit=True`` renders it as a box widget at the available rows instead,
when it supports that, see :ref:`shrink_to_fit <shrink-to-fit>`.
With a ``'pack'`` height or a height in rows, the :class:`Filler` is a flow widget as well,
whose rows are those of the widget plus ``top`` and ``bottom``.

AttrMap Widgets
---------------

:class:`AttrMap` draws a widget with its display attributes changed.
``attr_map`` is either one attribute, for every part of the widget without an attribute of its own,
or a dictionary from the widget's attributes to new ones, where the key ``None`` stands for the parts without one.
``focus_map`` is used instead while the widget is in focus, which highlights the focused row of a list:

    >>> button = urwid.AttrMap(urwid.Text("OK"), "button", focus_map="button focus")
    >>> render_runs(button, (4,))
    [[('button', 'OK  ')]]
    >>> render_runs(button, (4,), focus=True)
    [[('button focus', 'OK  ')]]

:meth:`AttrMap.set_attr_map` and :meth:`AttrMap.set_focus_map` replace the maps.
:ref:`using-display-attributes` describes the attributes,
and :ref:`attribute-resolution` how an attribute mapped over another one is drawn.

LineBox Widgets
---------------

:class:`LineBox` draws a line around a widget, with an optional title in the top line.
``title`` is text markup, ``title_align`` places it at ``'left'``, ``'center'`` (the default) or ``'right'``,
and ``title_attr`` is its attribute.
A title wider than the top line is cut with an ellipsis, and :meth:`LineBox.set_title` replaces it.
The box adds two columns and two rows to the widget, and supports the sizing modes of the widget it wraps.

The lines are drawn with light box-drawing characters.
The keywords ``tlcorner``, ``tline``, ``trcorner``, ``lline``, ``rline``, ``blcorner``, ``bline`` and ``brcorner``
replace the corners and the lines, each with one character:

    >>> box = urwid.LineBox(
    ...     urwid.Text("body"),
    ...     title="T",
    ...     tlcorner="+",
    ...     tline="-",
    ...     trcorner="+",
    ...     lline="|",
    ...     rline="|",
    ...     blcorner="+",
    ...     bline="-",
    ...     brcorner="+",
    ... )
    >>> render_text(box, ())
    ['+- T +', '|body|', '+----+']

``LineBox.Symbols`` holds the box-drawing characters in the sets ``LIGHT``, ``HEAVY`` and ``DOUBLE``,
such as ``LineBox.Symbols.DOUBLE.TOP_LEFT``.
An empty string leaves out a corner, and a side whose line is an empty string is left out completely,
so that boxes next to each other can share a line.
A title needs the top line.

BoxAdapter Widgets
------------------

:class:`BoxAdapter` gives a box widget a fixed number of rows, which makes it a flow widget.
It puts a box widget, such as a :class:`ListBox`, among the flow widgets of a :class:`Pile` or a :class:`ListBox`:

    >>> rows = urwid.ListBox(urwid.SimpleListWalker([urwid.Text(name) for name in ("a", "b", "c")]))
    >>> render_text(urwid.Pile([urwid.Text("top"), urwid.BoxAdapter(rows, 2)]), (5,))
    ['top  ', 'a    ', 'b    ']

``BoxAdapter(widget, height)`` raises :exc:`BoxAdapterError` for a widget that does not support ``'box'``,
and the ``height`` attribute can be changed after the widget is created.

.. _pop-up-widgets:

Pop-up Widgets
==============

A pop-up is a widget drawn on top of the other widgets on the screen,
such as a menu or the list of a :class:`DropDown`.
Two decoration widgets work together to show it:

* :class:`PopUpLauncher` wraps the widget that opens the pop-up.

  * A subclass implements :meth:`PopUpLauncher.create_pop_up`, which returns the pop-up widget,
    and :meth:`PopUpLauncher.get_pop_up_parameters`, which returns its position and its size.
  * :meth:`PopUpLauncher.open_pop_up` and :meth:`PopUpLauncher.close_pop_up` open and close the pop-up.
  * ``PopUpLauncher(..., close_on_menu=True)`` also closes it when the pop-up leaves :kbd:`esc` unhandled.
  * ``PopUpLauncher(..., close_on_click_outside=True)`` closes it on a mouse click outside the pop-up.
    That click does not reach the widget under it.
  * A ``pass_key_below`` callback among the parameters may offer a key that the pop-up leaves unhandled
    to the widgets under it.
    :class:`ActionMenu` does this with an arrow that its list does not use.
  * ``PopUpLauncher(..., signal_open_close=True)`` sends the signals ``"open"`` and ``"close"``
    when the pop-up opens and closes, with the launcher as the only argument.
    Repeated calls on an open or a closed launcher send nothing.
  * :attr:`PopUpLauncher.pop_up_widget` is the open pop-up.
  * :attr:`PopUpLauncher.launcher_size` is the size the launcher was last rendered at.
    :meth:`PopUpLauncher.get_pop_up_parameters` can place the pop-up relative to it.

* :class:`PopUpTarget` is a box widget that draws the open pop-up of a launcher inside it,
  and any pop-up opened from that pop-up, as an :class:`Overlay` over its own content.
  A pop-up is shown only inside a :class:`PopUpTarget`.
  ``MainLoop(..., pop_ups=True)`` wraps the topmost widget in one, so a pop-up can use the whole screen.

Each size in the parameters is one of:

* a number of columns or rows
* ``("relative", percentage)`` of the space from the pop-up's edge to the far
  edge of the :class:`PopUpTarget`
* ``"pack"``, the size of the pop-up widget itself.
  This is the number of columns a fixed widget packs to, or the number of rows a flow widget takes at the pop-up width.
  Such a widget needs no :class:`Filler` around it.
  A :class:`Pile` of :class:`Text` loses the rows that do not fit, and a ``ListBox(flow=True)`` scrolls instead.

Each position is an offset from the launcher, or an alignment inside the whole :class:`PopUpTarget`.
The alignments are ``"left"``, ``"center"`` or ``"right"`` for ``left``,
and ``"top"``, ``"middle"`` or ``"bottom"`` for ``top``.
An alignment is applied once the size is known, so a dialog sized with ``"pack"`` is centered with
``{"left": "center", "top": "middle", "overlay_width": 40, "overlay_height": "pack"}``.

A pop-up that would extend past an edge of the :class:`PopUpTarget` is moved to fit inside it,
and shrunk when it is larger.
The parameters can include ``anchor_height``, the number of launcher rows directly above the pop-up.
The pop-up is then kept off those rows:

- It is placed below the launcher when it fits there.
- Otherwise it is placed above the launcher when it fits there.
- Otherwise it is placed on the side with more rows, with its height clipped to that side.

``anchor_height`` needs ``top`` as a number of rows.

``anchor_width`` does the same for the columns of the launcher beside the pop-up.
It needs ``left`` as a number of columns, the column of the launcher's edge that the pop-up touches.

- With the default ``anchor_side="left"``, the launcher is the ``anchor_width`` columns before ``left``,
  and the pop-up opens to the right of it.
- With ``anchor_side="right"``, the launcher is the ``anchor_width`` columns from ``left`` on,
  and the pop-up opens to the left of it.

Either way, the pop-up moves to the other side when it does not fit.
A submenu placed this way next to its parent menu never covers the parent while one side has room.
A pop-up widget may itself be a :class:`PopUpLauncher` with its own pop-up open.
That pop-up is placed relative to the pop-up that opened it.

The calc.py_ example program has a :guilabel:`Theme` button that opens a pop-up, and
:class:`DropDown` (see :ref:`controls`) is a :class:`PopUpLauncher` whose
pop-up is its list of options.

.. _calc.py: https://github.com/urwid/urwid/blob/master/examples/calc.py

.. _special-widgets:

Special Widgets
===============

These decoration widgets change how the widget they wrap takes part in the
interface, not how it looks:

* :class:`WidgetDisable` disables interaction with the wrapped widget.
  While its ``disabled`` property is ``True`` (the default), it is never selectable,
  it is skipped by focus navigation, and it always renders the wrapped widget without focus.
  Setting the property to ``False`` enables the wrapped widget again without replacing the decoration.
  A disabled look, such as an :class:`AttrMap` around it, is up to the application.
* :class:`WidgetPlaceholder` shows the widget stored in its ``original_widget`` property.
  Assigning a new widget to that property replaces the widget shown
  without modifying the container that holds the placeholder.
  It is useful for an interface with several pages, or for showing and hiding a menu or a status bar.
