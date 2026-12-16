.. _custom-widgets:

******************
  Custom Widgets
******************

.. currentmodule:: urwid

The easiest way to create a widget in Urwid is to extend another widget.
A new type of widget that uses other widgets to display its content, such as a new type of button or control,
starts by extending :class:`WidgetWrap` and passing the display widget to its constructor.

The :class:`Widget` interface is described in detail in the
:class:`Widget base class reference <Widget>`.
Read it to change the behavior of an existing widget, to build a new widget class from scratch,
or to understand the library better.

Urwid widgets typically have no size.
A widget does not store its size on screen.
Instead, it is passed that information when it needs it.

This choice has some advantages:

* widgets can be reused in different locations
* reused widgets only need to be rendered once per size displayed
* widgets don't need to know their parents
* there is less data to store and update
* there are no widgets that have not received their size yet
* the same widgets can be displayed at different sizes to different users
  simultaneously

It also has disadvantages:

* a widget's size on screen is difficult to determine
* methods take more parameters
* methods repeat the same size calculations

To find the size a widget was rendered at, :attr:`Widget.cached_size` reads it from the
:ref:`canvas cache <canvas-cache>`, while that canvas is still cached.

A widget does not store its focus state either, so the focus state is also passed to the methods that need it.


Modifying Existing Widgets
--------------------------

The easiest way to create a custom widget is to modify an existing widget,
either by subclassing it or by wrapping it.
Subclass the original widget when you need to interact with it at a very low level,
such as for a custom edit widget that behaves differently from the usual Edit widgets.
Wrap it when the custom widget does not need tight coupling with the original widget.

The :class:`WidgetWrap` class simplifies wrapping existing widgets.
To create a custom widget, subclass WidgetWrap and pass a widget to WidgetWrap's constructor.


This is an example of a custom widget that uses WidgetWrap:

.. literalinclude:: wmod.py
   :linenos:

The code above creates a group of RadioButtons and provides a method to
query the state of the buttons.


Widgets from Scratch
--------------------

Widgets must inherit from :class:`Widget`.
Box widgets must implement the :meth:`Widget.render` method,
and flow widgets must implement :meth:`Widget.render` and :meth:`Widget.rows`.
:meth:`Widget.selectable` returns ``self._selectable``, ``False`` by default,
so a widget overrides it or sets ``_selectable`` only when it takes keys.

The default :meth:`Widget.sizing` method returns the set of sizing modes in ``self._sizing``,
so the flow and box widgets below define a ``_sizing`` attribute.

.. literalinclude:: wanat.py
   :linenos:

The code above implements two widget classes.
Pudding is a flow widget, and BoxPudding is a box widget.
Pudding renders as much "Pudding" as fits in a single row,
and BoxPudding renders as much "Pudding" as fits into the entire area given.

The focus parameter of the rows and render methods must have a default value of False.
For flow widgets, the number of rows returned by the rows method must match the number of rows
rendered by the render method.

The ``rows()`` methods may be called many times during input handling and rendering,
so keep them fast to keep the application responsive.
If a display widget takes a long time to create, consider caching it.

A widget can behave as either a flow widget or a box widget, depending on what is required:

.. literalinclude:: wanat_multi.py
   :linenos:

MultiPudding works in place of either Pudding or BoxPudding above.
The number of elements in the size tuple tells it whether the containing widget
expects a flow widget or a box widget.


Selectable Widgets
------------------

Selectable widgets, such as Edit and Button widgets, let the user interact with the application.
A widget is selectable if its selectable method returns True.
Selectable widgets must implement the :meth:`Widget.keypress` method to handle keyboard input.

.. literalinclude:: wsel.py

The SelectablePudding widget displays its contents in uppercase when it is in focus.
The user "eats" the pudding by pressing each of the letters
:kbd:`P`, :kbd:`U`, :kbd:`D`, :kbd:`D`, :kbd:`I`, :kbd:`N` and :kbd:`G` on the keyboard.
When the user has "eaten" all the pudding, the widget resets to its initial state.

The keypress method returns the keys it does not handle, so that another widget can handle them.
Follow this convention unless you have a strong reason not to.
In this case the widget returns :kbd:`Up` and :kbd:`Down`,
so that a :class:`ListBox` containing it behaves as the user expects
and changes the focus or scrolls.


.. _custom-widgets-cursor:

Widget Displaying the Cursor
----------------------------

Widgets that display the cursor must implement the
:meth:`Widget.get_cursor_coords` method.
Like the rows method of flow widgets, this method lets other widgets
make layout decisions without rendering the entire widget.
In particular, the :class:`ListBox` widget uses get_cursor_coords to
make sure that the cursor is visible within its focus widget.

.. literalinclude:: wcur1.py
   :linenos:

CursorPudding lets the user move the cursor through the widget by pressing :kbd:`Left` and :kbd:`Right`.
The cursor must only be added to the canvas when the widget is in focus.
The get_cursor_coords method must always return the same cursor coordinates that render does.

A widget can give its cursor a shape, such as a bar while it inserts text and a block while it overwrites it,
by setting :attr:`Canvas.cursor_shape` after the cursor, to one of :data:`urwid.canvas.CURSOR_SHAPES`.
Containers keep the shape with the cursor, and the raw display and the web displays draw it.
Without a shape the cursor takes the one :meth:`display.raw.Screen.set_cursor_shape` sets, or the terminal's own.
On the web displays it takes the one their ``set_cursor_shape()`` sets, or a steady block.
:class:`Edit` does this while a key can switch it between inserting and overwriting, see :attr:`Edit.overwrite`.

A widget displaying a cursor may implement :meth:`Widget.get_pref_col`.
This method returns the preferred column for the cursor,
and is called when the focus moves up or down off this widget.

Another optional method is :meth:`Widget.move_cursor_to_coords`.
It lets other widgets try to position the cursor within this widget.
The :class:`ListBox` widget calls :meth:`Widget.move_cursor_to_coords` when it changes the focus
and when the user presses :kbd:`Page Up` or :kbd:`Page Down`.
This method must return ``True`` on success and ``False`` on failure.
If the cursor may be placed at any position within the specified row, not only at the exact column specified,
then this method must move the cursor to that position and return ``True``.

.. literalinclude:: wcur2.py
   :linenos:
   :lines: 7-


.. _custom-widgets-focus-area:

The Area of the Focused Widget
------------------------------

A canvas records where the focused widget is drawn, as :attr:`Canvas.focus_area`.
A widget needs no code for this, and a widget without a cursor gets an area as well.
A program can use the area to show or scroll to the focused part of a view that does not fit the screen.

When a selectable widget is rendered in focus, the canvas it returns records the widget's own area,
unless a widget inside it recorded one already.
The area is therefore the one of the innermost selectable widget in focus.
This includes a widget whose class sets ``ignore_focus``, such as ``Text(markup, selectable=True)``.
For a :class:`Button` it is the label, without the ``<`` and ``>`` around it.
A selectable container whose focus widget is not selectable, such as a :class:`ListBox` of :class:`Text` rows,
gives its own area.

Containers move the area with the canvas it came from, as they move the cursor.
A trim cuts the area to the part left on the canvas, and :attr:`Canvas.focus_area` is ``None``
when nothing of it is left.


Widget Metaclass
----------------

The :class:`Widget` base class has a metaclass that uses :class:`MetaSignals`,
so a class can define its signals as a list of signal names in a ``signals`` class attribute.
This is equivalent to calling :func:`register_signal` after the class definition,
with the class and the list of its signals and those defined in its superclasses.

The metaclass also wraps the methods each widget class defines:

- :meth:`Widget.render` stores the canvas it returns in the :class:`CanvasCache`,
  and :meth:`Widget.rows` is answered from the cache when a canvas of that size is there.
  A class with ``no_cache`` lists the methods that are not cached.
  ``ignore_focus = True`` makes the cache treat the focused and unfocused renders as the same.
- :meth:`Widget.render`, :meth:`Widget.rows`, :meth:`Widget.pack`, :meth:`Widget.keypress` and
  :meth:`Widget.mouse_event` check that the size they are given matches the widget's sizing,
  and raise :exc:`WidgetSizingError` for a size the widget does not support.

.. seealso::

    :class:`Widget metaclass WidgetMeta <WidgetMeta>`
