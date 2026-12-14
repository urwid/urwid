.. _urwid-tutorial:

******************
  Urwid Tutorial
******************

.. currentmodule:: urwid

The tutorial builds up an application one step at a time.
Each section shows a complete program that runs as it is.
Save it to a file and start it with ``python``.
Every program after the first two draws with the dark Monokai colors.
The Display Attributes section writes its palette by hand, and the programs after it take the colors from a theme.


Minimal Application
-------------------

.. image:: minimal1.png
   :scale: 50%

This program displays the string ``Hello World`` in the top left corner of the screen,
and runs until it is interrupted with :kbd:`Ctrl+C`.

.. literalinclude:: minimal.py
   :linenos:

* The *txt* :class:`Text` widget formats blocks of text and wraps them to the next line when necessary.
  Widgets like this are called "flow widgets".
  They are given a number of columns, in this case the full screen width,
  and then flow to fill as many rows as necessary.

* The *fill* :class:`Filler` widget fills in blank lines above or below flow widgets,
  so that they can be displayed in a fixed number of rows.
  This Filler aligns our Text to the top of the screen and fills all the rows below it with blank lines.
  Widgets that are given both the number of columns and the number of rows to display in are called "box widgets".

* The :class:`MainLoop` class displays our widgets and accepts input from the user.
  The widget passed to :class:`MainLoop` is called the "topmost" widget.
  The topmost widget is used to render the whole screen, so it must be a box widget.
  The widgets in this program cannot handle any user input, so the only way to exit is to interrupt it with *^C*.


Global Input
------------

.. image:: input1.png
   :scale: 50%

.. image:: input2.png
   :scale: 50%

.. image:: input3.png
   :scale: 50%

.. image:: input4.png
   :scale: 50%

.. image:: input5.png
   :scale: 50%

This program first displays the string ``Hello World``, then displays each key pressed.
It exits when the user presses :kbd:`Q`.

.. literalinclude:: input.py
   :linenos:

* The :class:`MainLoop` class has an optional function parameter *unhandled_input*.
  This function is called once for each keypress that the displayed widgets do not handle.
  None of the widgets displayed here handle input,
  so every key the user presses is passed to the *show_or_exit* function.

* A key is a string such as ``'x'``, ``'enter'`` or ``'f5'``.
  A mouse click arrives as a tuple of the event, the button and the column and row of the click,
  such as ``('mouse press', 1, 4, 0)``.
  Click in the window to see one.
  :ref:`keyboard-input` lists the key names, and :ref:`mouse-input` the mouse events.

* Raising the :exc:`ExitMainLoop` exception exits cleanly from the :meth:`MainLoop.run` function
  when the user presses :kbd:`Q`.
  All other input is displayed by replacing the content of the current Text widget.


Display Attributes
------------------

.. image:: urwid_attr1.png
   :scale: 50%

.. image:: urwid_attr2.png
   :scale: 50%

.. image:: urwid_attr3.png
   :scale: 50%

.. image:: urwid_attr4.png
   :scale: 50%

This program displays the string ``Hello World`` in the center of the screen.
It uses different attributes for the text, for the space on either side of it, and for the space above and below it.
It exits when the user presses :kbd:`Q`.

The screenshots above show how these widgets react to being resized.

.. literalinclude:: urwid_attr.py
   :linenos:

* Display attributes are defined as part of a palette.
  A palette is a list of tuples containing:

    1. Name of the display attribute, typically a string
    2. Foreground color and settings for 16-color (normal) mode
    3. Background color for normal mode
    4. Settings for monochrome mode
    5. Foreground color and settings for 88, 256 and 24-bit color modes
    6. Background color for those modes

  Valid foreground, background and setting values are documented in :ref:`foreground-background`.

* The colors of this palette come from the dark Monokai color scheme,
  which is given as ``#rrggbb`` values in the last two fields.
  The display finds out from the terminal how many colors it has.
  On a 24-bit color terminal it draws each ``#rrggbb`` value as it is,
  and on a 256- or 88-color terminal it draws the nearest entry of the terminal's palette
  (see :ref:`color-conversion`).
  A terminal with 16 colors uses the second and third fields instead, and a monochrome terminal uses the fourth.
  The program therefore stays readable on every terminal.

* A :class:`Text` widget is created containing the string ``" Hello World "`` with display attribute ``'banner'``.
  The attribute of text in a Text widget is set with an (*attribute*, *text*) tuple instead of a plain text string.
  An attribute stays with its text when the text wraps,
  and several display attributes may be specified by combining tuples into a list.
  This format is called :ref:`text-markup`.

* An :class:`AttrMap` widget is created to wrap the text widget with display attribute ``'streak'``.
  :class:`AttrMap` widgets can map any display attribute to any other display attribute,
  but by default they set the display attribute of everything that does not already have one.
  The text already has an attribute,
  so only the areas around the text that are used for alignment get the new attribute.

* A second :class:`AttrMap` widget is created to wrap the
  :class:`Filler` widget with attribute ``'bg'``.

When you run this program, you can clearly see the separation of the text,
the alignment around the text, and the filler above and below the text.

The programs that follow differ from this one in two ways:

* A palette entry named ``None`` sets the attribute of everything that has no other one,
  so no :class:`AttrMap` is needed around the topmost widget to color the background.
* They take the high colors from the dark Monokai theme instead of writing ``#rrggbb`` values.
  In the last two fields, their palette entries name a role of the theme after an ``@``, such as
  ``"@background"``, ``"@panel"`` or ``"@cyan,bold"``.
  :meth:`THEME.palette() <display.theming.Theme.palette>` replaces each role with the color of the theme.
  The 16-color and monochrome fields stay as they are, so they are written out as in this program.
  The theme is a module of its own, :mod:`urwid.display.themes.monokai_dark`,
  and only the programs that import it load it.

.. seealso:: :ref:`using-display-attributes` and :ref:`themes`


Question and Answer
-------------------

.. image:: qa1.png
   :scale: 50%

.. image:: qa2.png
   :scale: 50%

.. image:: qa3.png
   :scale: 50%

This program asks for your name, then responds with ``Nice to meet you, (your name).``

.. literalinclude:: qa.py
   :linenos:

The :class:`Edit` widget is based on the :class:`Text` widget, but it accepts keyboard input.
The user can enter text, correct it, and move the cursor with the :kbd:`Home`, :kbd:`End` and arrow keys.
While the edit is empty, it shows its *placeholder*, a hint drawn in its own attribute.

* :func:`connect_signal` attaches *on_submit()* to the ``'submit'`` signal of the :class:`Edit`.
  The edit sends this signal with the entered text when the user presses :kbd:`Enter`.
* *on_submit()* replaces ``original_widget``, the child widget of the :class:`Filler`, with a :class:`Text` widget.
* Names containing Q can be entered into the :class:`Edit` widget without exiting the program,
  because :meth:`Edit.keypress` returns ``None`` to indicate that it has handled the key.
  See :meth:`Widget.keypress` for more information.
* :class:`Text` widgets do not handle keyboard input, so all input goes to the *unhandled_input* function *exit_on_q*.
  This lets the user exit the program.


Signal Handlers
---------------

.. image:: sig1.png
   :scale: 50%

.. image:: sig2.png
   :scale: 50%

.. image:: sig3.png
   :scale: 50%

.. image:: sig4.png
   :scale: 50%

This program asks for your name and responds with ``Nice to meet you, (your name)`` *while* you type it.
Press :kbd:`Down`, then :kbd:`Space` or :kbd:`Enter`, to exit.

.. literalinclude:: sig.py
   :linenos:

* An :class:`Edit` widget and a :class:`Text` reply widget are created, as in the previous example.
* The :func:`connect_signal` function attaches our *on_ask_change()* function
  to the ``'change'`` signal of our :class:`Edit` widget.
  Each time the content of the :class:`Edit` widget changes, *on_ask_change()* is called with the new content.
* The exit :class:`Button` gets *on_exit_clicked()* as its *on_press* argument,
  which is a shorter way to connect a function to its ``'click'`` signal.
* The button is wrapped in an :class:`AttrMap` with two attributes.
  The first is used normally, and the second while the button is in focus.
* A :class:`Button` is as wide as the space it is given.
  The :class:`Columns` around it uses the ``PACK`` option to give it only the width it needs.
* *on_ask_change()* updates the reply text as the user enters their name, and *on_exit_clicked()* exits.


Multiple Questions
------------------

.. image:: multiple1.png
   :scale: 50%

.. image:: multiple2.png
   :scale: 50%

.. image:: multiple3.png
   :scale: 50%

.. image:: multiple4.png
   :scale: 50%

This program asks for your name and responds with ``Nice to meet you, (your name)``.
Each submission adds a new question below the one you answered.
You can return to an earlier question and press :kbd:`Enter` to update its answer and insert another question.
Press :kbd:`Enter` on a blank answer to exit.

.. literalinclude:: multiple.py
   :linenos:

:class:`ListBox` widgets let you scroll vertically through a number of flow widgets.
A :class:`ListBox` handles the :kbd:`Up`, :kbd:`Down`, :kbd:`Page Up` and :kbd:`Page Down` keys
and changes the focus for you.
:ref:`listbox-contents` are managed by a "list walker".
:class:`SimpleFocusListWalker` behaves like a Python list of widgets and updates the focus position
when you insert or remove widgets.

* The *question()* function builds a :class:`Pile` widget with a single :class:`Edit` widget to start.
  It connects the ``'submit'`` signal of the edit with the pile as *user_data*,
  an extra argument that :func:`connect_signal` passes on to *on_submit()*.
  Each question then knows the pile its answer goes into, so no subclass of :class:`ListBox` is needed.
* For the response we treat :attr:`Pile.contents` like a list of (*widget*, *options*) tuples.
  Assigning a list of one tuple to *contents[1:]* creates the response, or replaces the one that is already there.
  :meth:`Pile.options` creates the default options.
* To add another question after the current one,
  we treat the :class:`SimpleFocusListWalker` like a normal list of widgets.
  *index()* finds the current question, and *insert()* adds the next one after it.
  :meth:`set_focus() <SimpleFocusListWalker.set_focus>` then moves the focus to it.
* A :class:`ScrollBar` decorates the :class:`ListBox`.
  It draws a scroll bar at the right edge once the questions no longer fit on the screen.


Forms
-----

.. image:: form1.png
   :scale: 50%

.. image:: form2.png
   :scale: 50%

.. image:: form3.png
   :scale: 50%

.. image:: form4.png
   :scale: 50%

.. image:: form5.png
   :scale: 50%

This program is a settings form for a service.
:kbd:`Tab` and :kbd:`Shift+Tab` move between the fields.
*Save* checks the values and reports the result, and :kbd:`Esc` or *Quit* exits.

.. literalinclude:: form.py
   :linenos:

* Each kind of input has its own widget:

  * :class:`Edit` for text, and :class:`IntEdit` for a number, which accepts digits only.
  * :class:`RadioButton` for one choice of a few.
    The buttons created with the same list form a group, and checking one unchecks the others.
  * :class:`DropDown` for one choice of a longer list, which it opens as a pop-up.
  * :class:`CheckBox` for a yes or no setting.
  * :class:`Button` for an action.

* A *validator* checks the text of an :class:`Edit` each time it changes.
  It returns ``None`` for a valid value and a string for an error.
  It can also return a :class:`ValidationMessage` with another :class:`Severity`,
  such as the warning that *check_port()* gives for a port below 1024.
  *validation_attr* and *validation_focus_attr* color the edit by the worst severity,
  so the user sees the problem while typing.
  *on_save()* reads :attr:`Edit.validation` and :attr:`Edit.severity` and refuses to save while there is an error.
* *field()* puts a label in front of each input in a :class:`Columns` row.
* ``select_navigation=True`` makes a container move its focus with :kbd:`Tab` and :kbd:`Shift+Tab`.
  The :class:`ListBox` moves between the rows.
  The rows, the :class:`Pile` of radio buttons and the :class:`Columns` of buttons are opted in too,
  so :kbd:`Tab` also visits each radio button and each button inside them.
  :ref:`select-navigation` describes the rules.
* :class:`Notifications` shows the result of *Save* below the form.
  With ``max_count=1`` it works as a status line.
  Each message replaces the previous one and disappears after a few seconds, and then the *default* text shows again.
  *severity_attr* colors each message by its severity.
* :class:`DropDown` opens its list as a pop-up, so the :class:`MainLoop` is created with ``pop_ups=True``.
* :class:`LineBox` draws the border and the title around the form,
  and :class:`Frame` keeps the status line at the bottom of the screen.


Simple Menu
-----------

.. image:: smenu1.png
   :scale: 50%

.. image:: smenu2.png
   :scale: 50%

.. image:: smenu3.png
   :scale: 50%

We can create a simple menu from a list of :class:`Button` widgets.
This program lets you choose an option, then repeats what you chose.

.. literalinclude:: smenu.py
   :linenos:

* *menu()* builds a :class:`ListBox` with a *title* and a sequence of :class:`Button` widgets.
  Each button calls *item_chosen()* when it is pressed, with the name of the item as *user_data*.
  The buttons are decorated with an :class:`AttrMap` that applies a display attribute when a button is in focus.
* *item_chosen()* replaces the displayed menu with text that shows the user's choice.
* *exit_program()* exits the program when the Ok button is pressed.
* The menu is drawn in a :class:`LineBox`,
  and an :class:`Overlay` places it over a :class:`SolidFill` as the background.
  The :class:`Overlay` is given a minimum width and height,
  but it expands to 60% of the available space if the user's terminal window is large enough.


Menu Bar and Dialogs
--------------------

.. image:: menu1.png
   :scale: 50%

.. image:: menu2.png
   :scale: 50%

.. image:: menu3.png
   :scale: 50%

.. image:: menu4.png
   :scale: 50%

.. image:: menu5.png
   :scale: 50%

Most programs need more actions than fit on one screen.
This program has a menu bar with three menus, submenus that open beside their parent,
a status line that repeats the last choice, and a dialog that asks before it quits.

.. literalinclude:: menu.py
   :linenos:

* :class:`ActionMenu` is a label that opens a list of actions.
  :kbd:`Enter`, :kbd:`Space` or a click opens it, :kbd:`Up` and :kbd:`Down` move through it, and :kbd:`Esc` closes it.
  Choosing an item closes the list and calls *on_action()* with the :class:`MenuItem` chosen.
* A :class:`MenuItem` has a *label*, a *value* the program reads in *on_action()*,
  and optionally a *key* that chooses it while the list is open.
  ``show_keys=True`` draws the keys in front of the labels.
  An item with ``enabled=False`` is drawn but cannot be chosen,
  and ``None`` between items draws a separator line.
* An item with a *submenu* opens a further list beside its own, and *on_action()* receives the item
  chosen from that list.
* The menu bar is a :class:`Columns` of :class:`ActionMenu` launchers.
  With ``pass_arrows_below=True``, the open menu passes unused :kbd:`Left` and :kbd:`Right` keys to the bar
  so it can switch menus.
  Submenus handle those keys first.
* The lists are pop-ups, so the :class:`MainLoop` is created with ``pop_ups=True``.
* :class:`Frame` places the menu bar above the body and the status line below it.
  ``focus_part="header"`` sends the keyboard input to the menu bar, since the body has nothing to select.
* :class:`OverlayStack` holds the frame and the dialogs opened over it.
  :meth:`OverlayStack.open` shows the quit dialog on top, and only the top dialog receives keys and clicks.
  *Cancel* calls :meth:`OverlayStack.close` to go back to the menu bar,
  and ``close_on_menu=True`` closes the dialog on :kbd:`Esc` as well.


Application Layout
------------------

.. image:: layout1.png
   :scale: 50%

.. image:: layout2.png
   :scale: 50%

.. image:: layout3.png
   :scale: 50%

This program is the outline of a monitoring tool: a title bar, a key help line,
and two pages that the user switches between.
On the Hosts page, press :kbd:`Up` from the first row to focus the sortable table header.
Press :kbd:`Up` again to reach the tab bar.
Use :kbd:`Left` and :kbd:`Right` to move between tabs and :kbd:`Enter` to select one.
:kbd:`Q` exits.

.. literalinclude:: layout.py
   :linenos:

* :class:`Frame` keeps the header at the top of the screen and the footer at the bottom,
  and gives the rest to its body.
* :class:`Tabs` shows one of several bodies under a row of labels.
  ``bar_selectable=True`` lets the keyboard reach the labels,
  and *underline* draws a line under them that joins the selected label to its body.
  A click on a label selects its page as well.
* :class:`Table` lays out rows of cells in columns of shared widths.
  Each :class:`TableColumn` gives the label and the width of a column.
  A column is as wide as its widest cell by default, or takes a share of the remaining width with ``WEIGHT``.
  A cell is text markup or a widget, so the state ``down`` is drawn with its own attribute.
  ``sortable=True`` lets the user sort the rows by a column from its label in the header.
* The log page is a :class:`ListBox` of :class:`Text` widgets in a :class:`ScrollBar`.
  When given a plain list of widgets, :class:`ListBox` wraps them in a :class:`SimpleListWalker`.


Background Work
---------------

.. image:: progress1.png
   :scale: 50%

.. image:: progress2.png
   :scale: 50%

A program that waits for slow work must keep drawing the screen and reading keys in the meantime.
This program shows a clock, and a progress bar for work that runs in a thread when *Start* is pressed.

.. literalinclude:: progress.py
   :linenos:

* *tick()* is an alarm callback. :meth:`MainLoop.set_alarm_in` calls it after the given number of seconds,
  and each call sets the next alarm, so the clock changes once a second.
* :class:`Spinner` draws its frames in turn while it is started, from alarms of its own.
* *Job.work()* runs in its own thread.
  Widgets may be changed only from the thread that runs the loop,
  so the thread hands each change over with :meth:`MainLoop.call_from_thread`.
  The loop runs the call soon after, on its own thread, and redraws the screen.
* :meth:`MainLoop.call_from_thread` raises :exc:`RuntimeError` once the loop has stopped,
  which ends the thread when the user quits during the work.
  After :meth:`MainLoop.run` returns, *Job.cancel()* tells the thread to stop and waits for it.
* *Job.running* is changed on the loop thread only, so *Start* cannot start a second thread
  while the calls of the first one are still waiting to run.

.. seealso:: :ref:`main-loop`


Adventure Game
--------------

.. image:: adventure1.png
   :scale: 50%

.. image:: adventure2.png
   :scale: 50%

.. image:: adventure3.png
   :scale: 50%

.. image:: adventure4.png
   :scale: 50%

We can use buttons to build a simple adventure game.
Instead of menus it has "places", and instead of submenus and parent menus it has "exits".
This example scrolls previous places off the top of the screen.
You can scroll back to view previous places, but you cannot interact with them.

.. literalinclude:: adventure.py
   :linenos:

* *action_button()* builds a :class:`Button` without the ``<`` and ``>`` around its label.
  Empty *left* and *right* markup leaves them out,
  and *cursor_position* puts the cursor on the ``>`` or ``*`` in front of the label.
* *Place* and *Thing* are :class:`WidgetWrap` widgets around such a button.
  :class:`WidgetWrap` shows the widget it wraps and hides it from the rest of the program,
  so *Thing.take_thing()* can replace its button with a :class:`Text` once the thing is taken.
* :class:`WidgetDisable` around the places already visited keeps them on the screen
  but no longer lets the user select them.

This example begins to separate the application logic from the widgets.
The *AdventureGame* class makes all the changes that happen during the game and manages the topmost widget,
but it is not a widget itself.
This pattern is worth following as your application grows.


Where to Go Next
----------------

* :ref:`example-programs` are larger programs, and the widget tour in ``examples/tour.py``
  shows most widgets of the library on one screen.
* :ref:`urwid-manual` explains the concepts behind the widgets, the main loop and the display modules.
