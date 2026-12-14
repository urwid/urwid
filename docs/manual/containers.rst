.. _container-widgets:

*********************
  Container Widgets
*********************

.. currentmodule:: urwid

Container widgets divide their available space between their child widgets.
This is how widget layouts are defined.
Container widgets that hold selectable widgets also keep track of which child widget is in focus.
Container widgets may be nested, so the widget in focus may be many levels below the topmost widget.

Urwid's container widgets share a common API, whatever the container type.

::

  container.focus

is a property that returns the widget in focus for this container.
Empty containers and non-container widgets (that inherit from Widget)
return ``None``.
The focus is changed through ``container.focus_position``.
:class:`Pile`, :class:`Columns` and :class:`GridFlow` also take a child widget, or its position,
written to ``container.focus``,
so an application focuses a child by the widget it keeps instead of counting its position::

    >>> import urwid
    >>> tabs = urwid.Text("tabs")
    >>> columns = urwid.Columns([urwid.Edit(), urwid.Edit(), tabs])
    >>> columns.focus = tabs
    >>> columns.focus_position
    2

::

  container.focus_position

is a read/write property that holds the position of the container's widget in focus.
The position is often an integer, but it may be any object.
:class:`Columns`, :class:`Pile`, :class:`GridFlow`, :class:`Overlay` and
:class:`ListBox` with a :class:`SimpleListWalker` or :class:`SimpleFocusListWalker` as its body use integer positions.
:class:`Frame` uses ``'body'``, ``'header'`` and ``'footer'``.
A :class:`ListBox` with a custom list walker uses the positions the list walker returns.
A :class:`Table` uses the index of a row, and a :class:`TableRow` the index of a cell.

Reading this value on an empty container or on a non-container widget (that inherits from Widget) raises an IndexError.
Writing an invalid position to this property also raises an IndexError.
Writing a new value marks the widget to be redrawn, and ``container.focus`` reflects the change.

The positions that each container accepts are the following:

* :class:`Pile`, :class:`Columns` and :class:`GridFlow` take an index from 0 to ``len(container.contents) - 1``.
  A negative index raises :exc:`IndexError` instead of counting from the end.
* :class:`Overlay` holds the bottom widget at position 0 and the top widget at position 1.
  Its focus is always the top widget, so it reads as 1, and writing any other value raises :exc:`IndexError`.
* :class:`Frame` takes ``'header'``, ``'body'`` or ``'footer'``.
  Writing ``'header'`` or ``'footer'`` to a frame without that part raises :exc:`IndexError`,
  and so does any other value (see :ref:`frame-widgets`).

The error names the position that was refused::

    >>> import urwid
    >>> pile = urwid.Pile([urwid.Edit(), urwid.Edit()])
    >>> pile.focus_position = 1
    >>> pile.focus_position = 2
    Traceback (most recent call last):
    ...
    IndexError: No Pile child widget at position 2

::

  container.contents

is a read-only property (read/write in some cases) that gives access to a mapping- or list-like object.
The object holds the child widgets and the options used to display them in this container.
It always allows reading from positions with the usual ``__getitem__()`` method,
and it may support assignment and deletion with the ``__setitem__()`` and ``__delitem__()`` methods.
The values are ``(child widget, option)`` tuples.
When this object or its contents are modified, the widget is flagged to be redrawn automatically.

:class:`Columns`, :class:`Pile` and :class:`GridFlow` allow assigning an iterable to ``container.contents``
to replace its values with the ones provided.

:class:`Columns`, :class:`Pile`, :class:`GridFlow` and :class:`Frame` support
``container.contents`` item assignment and deletion. :class:`Overlay` supports
item assignment only, because its two items are fixed.

::

  container.options(...)

is a method that returns option objects for items added to ``container.contents``.
The arguments are specific to the container type, and generally match the ``__init__()`` arguments of the container.
The objects returned are tuples that start with a ``WHSettings`` member,
such as ``(WHSettings.WEIGHT, 1)`` for a :class:`Pile`,
or ``None`` for containers without child widget options.
Their length differs between container types.
A :class:`Columns` option also says whether the child is treated as a box widget.

::

  container.__getitem__(x)
  # a.k.a.
  container[x]

is a shortcut that behaves the same as ``container.contents[x][0].base_widget``.
It returns the child widget at position *x* without the decoration widgets that wrap it.
Decoration widgets include :class:`Padding`, :class:`Filler`, :class:`AttrMap` and others.

::

  container.get_focus_path()

is a method that returns the focus position of this container *and* of all child containers
along the path defined by their focus settings.
This list of positions is the closest Urwid equivalent of the single widget in focus in other UI frameworks,
because the widget that finally has the focus in Urwid depends on the focus settings of all its parent containers.

::

  container.set_focus_path(p)

is a method that assigns to the ``focus_position`` property of each container
along the path given by the list of positions *p*.
It can restore the focus to a widget, given the list returned by an earlier call to ``container.get_focus_path()``.

::

  container.get_focus_widgets()

is a method that returns the ``.focus`` values starting from this container
and proceeding along each child widget until reaching a leaf
(non-container) widget.

The list does not contain the topmost container widget (the one the method is called on),
but it does contain the lowest leaf widget.

::

  container.__iter__()
  # typically
  for x in container: ...

  container.__reversed__()
  # a.k.a
  reversed(container)

are methods that iterate over the *positions* of this container.
Normally ``__reversed__()`` generates the positions in the opposite order of ``__iter__()``.
The exception is a :class:`ListBox` with certain custom list walkers,
because of the way the list walker interface was originally defined.
A custom list walker may also generate an unbounded number of positions,
so take care when using this interface with a :class:`ListBox`.

.. _container-sizing-options:

Sizing Options of Pile and Columns Children
-------------------------------------------

The constructors of :class:`Pile` and :class:`Columns` take a list of children.
Each item is a widget, or a tuple that gives the widget a height in a Pile or a width in a Columns:

``widget``
    The same as ``('weight', 1, widget)``.
    This is the default.
``('pack', widget)``
    The child takes the size that its content needs.
    A Pile asks a flow widget for its rows, and a fixed widget for its size.
    A Columns asks the widget for its width with :meth:`Widget.pack`.
``('weight', n, widget)``
    The child gets a share of the space that the ``'pack'`` and ``'given'`` children leave, in proportion to *n*.
    *n* is a finite int or float of at least 0.
``(n, widget)`` or ``('given', n, widget)``
    The child gets exactly *n* rows in a Pile, or *n* screen columns in a Columns.
    *n* is an int of at least 0.

The names in these tuples are the values of :data:`PACK`, :data:`WEIGHT` and :data:`GIVEN`,
so ``(urwid.WEIGHT, 2, widget)`` is the same item as ``('weight', 2, widget)``.
``'flow'`` and ``'fixed'`` are accepted as older names of ``'pack'`` and ``'given'``.
Any other name, or an amount out of range, raises :exc:`PileError` or :exc:`ColumnsError`.

The constructor stores each item in ``container.contents`` as a ``(widget, options)`` pair.
The options tuple starts with the ``WHSettings`` member and the amount, and ``container.options()``
builds the same tuple for a child added later::

    >>> import urwid
    >>> pile = urwid.Pile([urwid.Text("a"), ("pack", urwid.Text("b"))])
    >>> [options for _widget, options in pile.contents]
    [(<WHSettings.WEIGHT: 'weight'>, 1), (<WHSettings.PACK: 'pack'>, None)]
    >>> pile.contents.append((urwid.SolidFill("-"), pile.options("given", 2)))

What an option does depends on whether the container itself is rendered as a box widget or as a flow widget.
:ref:`pile-widgets` and :ref:`columns-widgets` describe both cases, and how the space is shared when it is too small.
A container reports the sizing that its children and their options allow from :meth:`Widget.sizing`,
so a parent container lays it out as a box widget or as a flow widget from that answer.
For example, a Pile of :class:`Text` widgets with the default weight is a flow widget, not a box widget.

.. _select-navigation:

Moving the Focus with Tab
-------------------------

The default command map binds :kbd:`tab` and :kbd:`ctrl n` to the ``'next selectable'`` command,
and :kbd:`shift tab` and :kbd:`ctrl p` to the ``'prev selectable'`` command.
:class:`Pile`, :class:`Columns`, :class:`Frame`, :class:`ListBox` and :class:`GridFlow` handle these commands
only when they are created with ``select_navigation=True`` (or have their ``select_navigation`` attribute set).
Otherwise the keys are returned unhandled, so an application that handles :kbd:`tab` in its ``unhandled_input``
keeps working.

An opted-in container handles ``'next selectable'`` as follows,
and ``'prev selectable'`` the same way in the opposite direction:

#. The key goes to the child in focus first, like every other key.
   A child that handles the key keeps it.
   For example, an :class:`Edit` created with ``allow_tab=True`` inserts a tab,
   an :class:`Edit` with a ``text_completer`` completes its text when the completer returns something,
   and an opted-in child container moves its own focus.
#. When the child returns the key unhandled, the container moves its focus to the next selectable child
   and enters it (see below).
   The following key presses go to that child until it returns the key unhandled again.
#. When there is no selectable child after the focus, the container moves its focus back to its first selectable child,
   enters it, and returns the key unhandled.
   An opted-in parent then moves on to its own next child.
   At the outermost opted-in container, the same key press has already put the focus on its first selectable child,
   and the key still reaches ``unhandled_input``, which an application may use or ignore.

Each key press is decided from the answer of the child in focus and from the
current contents and focus of the container, so children added, removed or
changed between key presses are taken into account.

Entering a child means calling its ``enter_selectable(reverse=...)`` method, when it has one.
An opted-in container starts at its first selectable child (its last one, for ``'prev selectable'``)
and enters that child in turn.
A container that is not opted in keeps its focus and is a single stop, the same as a widget without the method,
such as a :class:`ListBox` of records.
Decoration widgets such as :class:`Padding`, :class:`AttrMap` and :class:`LineBox`, and :class:`WidgetWrap` subclasses,
forward the method to the widget they send keys to.
A subclass that sends keys to another widget overrides ``enter_selectable()`` to match.
:class:`WidgetDisable` is never entered while it is disabled.
:class:`PopUpTarget` does not forward the method and keeps every focus under it,
because the widget that receives its keys is known only after the pop-ups have been laid out at the current size.

After a step or a reset, every opted-in container on the new focus path,
reached through containers and decorations that implement the method, is at its first (last) selectable child.
Containers off the new focus path keep their focus until they are entered.

``container.focus_first_selectable()`` and ``container.focus_last_selectable()``
move the focus to the first or last selectable child and enter it, whether or not the container is opted in.
They return whether a selectable child exists.
:class:`ListBox` searches its whole body, not only the visible rows.

A child of :class:`Pile`, :class:`Columns` or :class:`GridFlow` sized ``(GIVEN, 0)`` is not drawn,
so neither these commands nor the arrow keys move the focus to it.
A container whose only selectable children are sized this way still reports itself as selectable to its parent.

Every focus change made by this navigation is an assignment to ``container.focus_position``,
so a subclass that overrides the ``focus_position`` setter sees each one.
:class:`ListBox` places the new focus like any undirected focus change.
A visible widget stays where it is, and a widget out of view is centered.

A custom container gets the same behavior from :class:`SelectNavigationMixin`,
or from :class:`SelectNavigationListContentsMixin` when its positions are indexes into a ``contents`` list.
The mixin documentation lists what the container has to provide.

``select_navigation=True`` on a :class:`ListBox` expects a finite body,
in which ``get_next()`` and ``get_prev()`` of its list walker reach ``(None, None)`` in both directions.
A body without an end never returns from the search.
A list walker created with ``wrap_around=True``, such as ``SimpleFocusListWalker(items, wrap_around=True)``,
is traversed from the first to the last position of its ``positions()``, so the key is returned at its end.
Any other list walker that repeats a position is treated as ending where the walk comes back to the focus.
The search does not loop, but the key is returned only when no other selectable widget is left.

.. _focus-request:

Asking for the Focus from a Mouse Event
---------------------------------------

:class:`Pile`, :class:`Columns`, :class:`ListBox` and :class:`Frame` move their focus to the widget under the pointer
on a press of mouse button 1 only.
A widget that wants the focus on another event, such as a context menu opened by mouse button 3,
calls :meth:`Widget.request_focus` inside its ``mouse_event()``::

    class Row(urwid.WidgetWrap):
        def mouse_event(self, size, event, button, col, row, focus):
            if button == urwid.MouseButton.RIGHT and urwid.util.is_mouse_press(event):
                self.request_focus()
                self.open_menu()
                return True
            return super().mouse_event(size, event, button, col, row, focus)

When the widget's ``mouse_event()`` returns, each container on the path, from the innermost one out,
moves its focus to the child the event went to and passes the request to the container above it,
so the whole path ends up in focus.
:class:`Tabs` returns the focus from its bar to the body.
A container whose child is not selectable passes the request on without moving its focus.
A handler that changed the container, so that the widget is no longer where it was at the time of the call,
cancels the request, and a focus that the handler set itself is kept.
The request is for the path of the current event, whichever widget makes the call.
A :class:`ListBox` whose list walker keeps its widgets, such as :class:`SimpleFocusListWalker`,
checks that the same widget is still at its position, because an insertion or a removal can move another widget there.
With a list walker that creates a new widget each time it is asked,
the :class:`ListBox` checks that the walker still has the position.
The positions of such a walker therefore have to keep naming the same rows.
If the walker builds its widgets from an index into a list, and the handler inserts into or removes from that list,
the focus can move to the row that took the index.
The request is part of the event.
A request made outside ``mouse_event()``, or from a ``mouse_event()`` that raises an exception, has no effect.

.. _focus-changed-signal:

Reacting to Focus Changes
-------------------------

:class:`Pile`, :class:`Columns`, :class:`GridFlow` and :class:`Tabs` send the ``"focus changed"`` signal
after their focus position changes.
The change can come from a key, a mouse click, the ``focus_position`` setter,
or a change of ``contents`` that moves the focus to another position.
Replacing the widget in focus at the same position is not reported.
A handler receives the container, the old position and the new position.
A position is ``None`` while the container is empty.
The handler runs after the change, so the container already reports the new focus::

    def on_focus_changed(pile, old_position, new_position):
        status.set_text(f"field {new_position}")

    urwid.connect_signal(pile, "focus changed", on_focus_changed)

The signal is sent once for a change of ``contents``, after the modified callback of the contents list.
Replacing the callback set with ``contents.set_focus_changed_callback()``, which runs before the change,
does not stop the signal.

:class:`Frame` sends the same signal after its focus part changes.
The change can come from a key with ``select_navigation``, a mouse click,
the ``focus_position`` or ``focus_part`` setter,
or the removal of the header or the footer in focus, which moves the focus to the body.
Its positions are ``'header'``, ``'body'`` and ``'footer'``, never ``None``.
Replacing the widget of the part in focus is not reported.

The positions of :class:`Tabs` are tab indexes.
Deleting the selected tab when another tab follows it keeps the index,
so the next tab becomes selected without a signal.
Moving the bar cursor is not reported either, because it does not select a tab.

A handler that moves the focus again sends a new signal before the remaining handlers of the first one run,
so those handlers see the second change first.
The arguments of each signal, not the current ``focus_position``, describe the change it reports.

A focus child is drawn with its focus attributes only while its container is in focus.
To keep it marked when the focus moves to another part of the screen,
give :class:`Pile`, :class:`Columns`, :class:`ListBox` or :class:`GridFlow` an ``unfocused_focus_attr``.
While the container renders without focus, it applies that attribute map to the canvas of the focus child.
The map may be in any form that :class:`AttrMap` takes.
:class:`Tabs` applies it to the label of the selected tab, not to the body::

    listbox = urwid.ListBox(walker, unfocused_focus_attr={"item": "item selected"})

When the children carry their own :class:`AttrMap` focus maps, a fixed map cannot follow the look of each child.
``unfocused_focus_attr_func`` takes a function instead.
The function is called with the focus child
(the selected label of a :class:`Tabs`, the :class:`TableRow` of a :class:`Table`),
and it returns a map in any form :class:`AttrMap` takes, or ``None`` to fall back to ``unfocused_focus_attr``.
The function runs when the canvas of the container is drawn anew,
so a result that depends on state outside the widgets needs the container invalidated before it shows::

    def own_focus_map(child):
        if not isinstance(child, urwid.AttrMap) or child.focus_map is None:
            return None
        return {child.attr_map.get(key, key): value for key, value in child.focus_map.items()}

    pile = urwid.Pile(cells, unfocused_focus_attr_func=own_focus_map)

``focus_map`` is ``None`` for an :class:`AttrMap` without one,
and an attribute that the normal map does not name passes through unchanged.
The mark is applied to the attributes that the normal map has already produced.
It therefore reproduces the focused look only while the normal map keeps apart
the attributes that the focus map tells apart.
For example, with ``attr_map={"a": "plain", "b": "plain"}`` and ``focus_map={"a": "one", "b": "two"}``,
both parts are marked ``"two"``.


.. _pile-widgets:

Pile Widgets
------------

:class:`Pile` widgets combine multiple widgets by stacking them vertically.
A Pile keeps track of which of its widgets is in focus,
and it moves the focus between them when the user presses :kbd:`Up` and :kbd:`Down`.
A Pile also works well inside a :class:`ListBox`.

A Pile is selectable if any of its widgets is selectable.
If you create a Pile that contains one Text widget and one Edit widget,
the Pile chooses the Edit widget as its default focus widget.
``focus_item`` chooses another one, by index or as the widget itself.
Without it, the Pile skips rows of height or weight 0 unless no other row is selectable,
and with no selectable row the focus is at position 0.
An index out of range raises :exc:`IndexError`, and a widget that is not in the list raises :exc:`ValueError`.

The options of the children (see :ref:`container-sizing-options`) act differently in a box Pile and in a flow Pile.
In a box Pile, rendered at ``(maxcol, maxrow)``:

* A ``'pack'`` row takes the rows its widget asks for.
* A ``'given'`` row takes its *n* rows and renders its widget as a box widget.
* The ``'weight'`` rows share the rows that are left, in proportion to their weights,
  and render their widgets as box widgets.
  A flow widget such as :class:`Text` with the default weight therefore raises an error when a box Pile renders it.
  Give it ``'pack'``, or wrap it in a :class:`Filler`.
* A row of weight 0 gets no rows and is not drawn.

::

    >>> import urwid
    >>> pile = urwid.Pile(
    ...     [
    ...         ("pack", urwid.Text("head")),
    ...         urwid.SolidFill("a"),
    ...         ("weight", 2, urwid.SolidFill("b")),
    ...         (2, urwid.SolidFill("c")),
    ...     ]
    ... )
    >>> pile.render((4, 8)).text
    [b'head', b'aaaa', b'aaaa', b'bbbb', b'bbbb', b'bbbb', b'cccc', b'cccc']

In a flow Pile, rendered at ``(maxcol,)``, a weighted row is laid out as a ``'pack'`` row and the weight is ignored.
A ``'given'`` row still takes its *n* rows as a box widget::

    >>> pile = urwid.Pile([urwid.Text("one"), ("pack", urwid.Text("two words")), (2, urwid.SolidFill("-"))])
    >>> pile.render((5,)).text
    [b'one  ', b'two  ', b'words', b'-----', b'-----']

The weighted rows of a box Pile share what is left after the ``'pack'`` and ``'given'`` rows.
Each share is rounded half up, and the shares add up to the rows left when every weight is an int.
When the ``'pack'`` and ``'given'`` rows leave no row for a focus row that is weighted,
the Pile hides ``'pack'`` and ``'given'`` rows from both ends towards the focus row, alternating between them,
until a row is free.
The weighted focus row then gets at least one row, taken from the nearest weighted row that has one.
When the focus row is not weighted, the rows that do not fit are cut off at the bottom.
Here the :class:`Edit` in focus keeps its row, and the first and the last rows are hidden::

    >>> pile = urwid.Pile(
    ...     [
    ...         ("pack", urwid.Text("h1")),
    ...         ("pack", urwid.Text("h2")),
    ...         urwid.Filler(urwid.Edit("", "ed")),
    ...         ("pack", urwid.Text("f1")),
    ...         (2, urwid.SolidFill("c")),
    ...     ]
    ... )
    >>> pile.render((4, 3)).text
    [b'h2  ', b'ed  ', b'f1  ']


.. _columns-widgets:

Columns Widgets
---------------

:class:`Columns` widgets arrange flow widgets, box widgets or fixed widgets horizontally into columns.
A Columns widget keeps track of which column is in focus,
and it moves the focus between columns when the user presses :kbd:`Left` and :kbd:`Right`.
Columns widgets also work well inside a :class:`ListBox`.

Columns widgets are selectable if any of their columns is selectable.
If no focus column is given, the first selectable widget becomes the focus column.
``focus_column`` gives it by index or as the widget itself.
Without it, the Columns skips columns of width 0, and of weight 0 when ``min_width`` is 0,
unless no other column is selectable.
An index out of range raises :exc:`IndexError`, and a widget that is not in the list raises :exc:`ValueError`.

The widths come from the options of the children (see :ref:`container-sizing-options`) and from these arguments:

``dividechars``
    The number of blank screen columns between two drawn columns.
    It is 0 by default, and no divider is drawn next to a hidden column or after the last one.
``min_width``
    The smallest width of a weighted column, 1 by default.
    A column of weight 0 gets exactly this width.
``box_columns``
    The indexes of the columns rendered as box widgets when the Columns is rendered as a flow widget.
    ``container.options()`` sets the same flag with ``box_widget=True``.

The ``'given'`` and ``'pack'`` columns take their widths first, and each weighted column takes ``min_width``.
The weighted columns then share the screen columns that are left, in proportion to their weights::

    >>> import urwid
    >>> columns = urwid.Columns(
    ...     [
    ...         ("pack", urwid.Text("OK")),
    ...         urwid.Text("abc"),
    ...         ("weight", 2, urwid.Text("def")),
    ...         (3, urwid.Text("ghi")),
    ...     ],
    ...     dividechars=1,
    ... )
    >>> columns.column_widths((20,))
    [2, 4, 8, 3]
    >>> columns.render((20,)).text
    [b'OK abc  def      ghi']

A larger ``min_width`` leaves out the columns that cannot get it, by the rules below::

    >>> urwid.Columns([urwid.Text("ab"), urwid.Text("cd"), urwid.Text("ef")], min_width=3).render((7,)).text
    [b'ab  cd ']

A Columns rendered as a flow widget, at ``(maxcol,)``, is as tall as its tallest column outside ``box_columns``.
Each column in ``box_columns`` is rendered as a box widget at that height.
A column whose widget supports only box sizing is rendered the same way,
but a ``ColumnsWarning`` is issued when it is not listed in ``box_columns``.
Listing it also lets the Columns report flow sizing, so a parent container can lay it out as a flow widget::

    >>> columns = urwid.Columns([urwid.Text("one two"), urwid.SolidFill("|"), urwid.Text("x")], box_columns=[1])
    >>> columns.render((9,)).text
    [b'one|||x  ', b'two|||   ']

A Columns rendered as a box widget, at ``(maxcol, maxrow)``, renders each column that supports box sizing at the
full height and ignores ``box_columns``.
A column whose widget supports only flow sizing is rendered at the rows it needs, and the rows below it stay blank.

The keys move the focus only to columns that are drawn.
A column of width 0, or one left out because the columns do not fit the width, is skipped,
since the user cannot see it.
A Columns wider than the screen therefore does not scroll to its hidden columns when the focus moves.
It shows them again once it is wide enough.

When the columns do not fit, the columns after the focus column are left out first,
then the ones before it, starting from the left.
With ``shrink_pack=True``, a ``PACK`` column whose widget can render at any width, such as a :class:`Text` label,
narrows towards ``min_width`` before any column is left out, as the ``PACK`` columns of a :class:`Table` do.
A narrowed text wraps onto more rows.
See :attr:`Columns.shrink_pack`.


GridFlow Widgets
----------------

The :class:`GridFlow` widget is a fixed/flow widget designed for use with :class:`Button`, :class:`CheckBox`
and :class:`RadioButton` widgets.
It renders the widgets it contains ``cell_width`` wide, unless the options of a cell give it its own width,
and it arranges them from left to right and top to bottom.

The GridFlow widget uses Pile, Columns, Padding and Divider widgets to build a display widget
that handles the keyboard input and rendering.
When the GridFlow widget is resized, it builds the display widget again to fit the new space.

The constructor takes the layout of the grid:

``cell_width``
    The width of each cell, which ``container.contents`` stores as ``('given', cell_width)``.
    ``container.options('pack')`` makes a cell as wide as its widget packs to,
    and ``container.options('given', n)`` gives a cell its own width.
    Setting :attr:`GridFlow.cell_width` gives every cell the new width, the ``'pack'`` cells included.
``h_sep``
    The number of blank screen columns between two cells of a row.
``v_sep``
    The number of blank rows between two rows of cells.
``align``
    The horizontal alignment of each row of cells: ``'left'``, ``'center'``, ``'right'``,
    or ``('relative', percentage)`` with 0 for left and 100 for right.
``focus``
    The cell in focus, by index or as the widget itself.
    Without it, the first selectable cell takes the focus.
    A value that names no cell puts the focus on the first cell, without an error.

::

    >>> import urwid
    >>> grid = urwid.GridFlow([urwid.Text(label) for label in ("one", "two", "three", "four")], 5, 2, 1, "center")
    >>> grid.render((17,)).text
    [b'  one    two     ', b'                 ', b'  three  four    ']


.. _frame-widgets:

Frame Widgets
-------------

:class:`Frame` places an optional header above a body and an optional footer below it.
The parts are sized as follows:

* The body is a box widget.
  It gets the rows that the header and the footer leave.
* The header and the footer are flow widgets, rendered at the full width with the rows they ask for.
  ``None`` leaves a part out.
* On a screen too short for all of them, the header and the footer are trimmed.
  The order, and the ``min_body_rows`` and ``trim_first`` arguments that change it,
  are described with :ref:`shrink_to_fit <shrink-to-fit>`.
* With ``flow=True`` and a body that supports flow sizing, the Frame is a flow widget as well,
  and every part takes all of its rows.

``focus_part`` in the constructor chooses the part in focus, ``'body'`` by default.
It takes ``'header'``, ``'body'`` or ``'footer'``, or the widget of one of the parts.
Any other value raises :exc:`ValueError`.

After construction, ``container.focus_position`` and :attr:`Frame.focus_part` read and set the same value.
They differ when setting it:

* ``focus_position`` raises :exc:`IndexError` for a value that is not a part name,
  and for ``'header'`` or ``'footer'`` when the Frame has no such part.
* ``focus_part`` does not check that the Frame has the part.
  :attr:`Frame.focus` is ``None`` while it names a part the Frame does not have.

Setting :attr:`Frame.header` or :attr:`Frame.footer` to ``None`` while that part is in focus moves the focus to the
body.
``container.contents`` maps ``'body'``, ``'header'`` and ``'footer'`` to ``(widget, None)`` for the parts the Frame
has, and deleting ``'header'`` or ``'footer'`` from it removes that part.
Iterating over the Frame gives the parts it has from the top down.

Every key goes to the part in focus, and only when that part is selectable.
The Frame returns the keys that the part leaves unhandled.
Without ``select_navigation``, a key never moves its focus to another part.
This is the difference from a :class:`Pile` of the same three widgets, which moves its focus on :kbd:`Up` and
:kbd:`Down`.
The focus moves between parts when the application sets ``focus_position``,
on a press of mouse button 1 on a selectable part,
and with ``select_navigation=True`` on :kbd:`Tab` and :kbd:`Shift+Tab` (see :ref:`select-navigation`)::

    >>> import urwid
    >>> frame = urwid.Frame(
    ...     urwid.ListBox([urwid.Edit("", "body text")]),
    ...     header=urwid.Text("Title"),
    ...     footer=urwid.Edit("> "),
    ... )
    >>> frame.render((10, 4)).text
    [b'Title     ', b'body text ', b'          ', b'>         ']
    >>> frame.keypress((10, 4), "down")
    'down'
    >>> frame.focus_position = "footer"
    >>> frame.keypress((10, 4), "x")
    >>> frame.footer.edit_text
    'x'
    >>> list(frame)
    ['header', 'body', 'footer']

The Frame sends ``"focus changed"`` when its focus part changes, see :ref:`focus-changed-signal`.


.. _table-widgets:

Table Widgets
-------------

:class:`Table` lines up rows of cells between a header and an optional footer that stay in place while the rows scroll.
Each :class:`TableColumn` gives its column a width, which is ``PACK`` for the widest cell, a number of screen columns,
or ``(WEIGHT, weight)`` for a share of the room the other columns leave::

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

A cell is a widget or text markup.
Markup becomes a text cell with the ``align`` and ``wrap`` of the column.
A widget keeps its own alignment and wrapping, so pass an aligned widget where that matters.
A cell has to support ``'flow'`` or ``'fixed'`` sizing.
A cell that supports only ``'fixed'`` sizing, such as a :class:`BigText`, is drawn at its own size,
aligned as the ``align`` of the column says, and cut to fit a narrower column.
:attr:`TableRow.cells` and ``row[i]`` still return the cell itself.
Only a cell that supports ``'fixed'`` sizing is measured for a ``PACK`` column,
so an :class:`Edit` column is best given a number or a weight.

:attr:`Table.body` holds the rows.
A sequence of cells added to it becomes a :class:`TableRow`.
A row carries a ``data`` object for the caller, its own ``attr`` and ``focus_attr``, and whether it is selectable.
Every row is selectable unless built otherwise, so a row of plain text takes the focus.
A change that does not fit the columns raises :exc:`TableError` and leaves the rows as they were.

A column's ``attr`` maps every cell of that column in the rows.
It does not map the header label, which takes ``header_attr`` only,
nor a footer built from cells, which takes ``footer_attr`` only,
and it does not map a span row.
The row's map applies over it.
A dict ``attr`` or ``focus_attr`` of the row also maps the column attributes,
so a dict ``focus_attr`` gives each column its own focus color.

When the columns do not fit, the weighted columns shrink to their minimum first,
then the ``PACK`` columns shrink towards their ``min_width``, and as the last resort a column is hidden.
A column with a given width never shrinks.
Neither does a ``PACK`` column with ``min_width=urwid.PACK``,
which stays as wide as its widest measured cell and its label, so a column of numbers is hidden rather than cut::

    urwid.TableColumn("Size", align=urwid.RIGHT, min_width=urwid.PACK)

The column hidden first is the one with the lowest ``priority``, and among equal priorities the rightmost one,
so with every column at the default priority of 0 the rightmost column is hidden first.
A negative priority hides a column of details before the others::

    urwid.TableColumn("Size", align=urwid.RIGHT, priority=-1)

A hidden column stays hidden at that width even when hiding another column later leaves room for it.
The keyboard skips a hidden column.

A ``PACK`` column with ``max_width`` is never wider than that, even when there is room,
so one long value does not take the room of the other columns.
A longer cell or label is cut or wrapped by the column's ``wrap``::

    urwid.TableColumn("Name", max_width=40, wrap=urwid.ELLIPSIS)

Where every column carries data the user needs, ``overflow="scroll"`` keeps the columns at their natural widths
and scrolls them sideways instead, with the header, the rows and the footer moving together.
:kbd:`left` and :kbd:`right` that a row leaves unhandled scroll by a column,
and moving the focus to a selectable cell scrolls it into view.
An edge with columns hidden past it shows a marker on every row, as :class:`Tabs` does for its labels,
and a click on the marker scrolls a column towards that edge.
A notch of the horizontal mouse wheel, or of the vertical wheel with :kbd:`shift`,
scrolls by ``overflow_wheel_step`` columns, one by default.
Five columns in 11 screen columns, at the start and scrolled by one column::

    Col0 Col1 >      <Col1 Col2>
    a00  a01  >      <a01  a02 >

The ``overflow_markers`` argument sets the markers, from :class:`Table.Symbols <urwid.widget.constants.OverflowSymbols>`
(the same set as ``Tabs.Symbols``) or any text::

    table = urwid.Table(
        columns,
        rows,
        overflow="scroll",
        overflow_markers=(urwid.Table.Symbols.GUILLEMET_LEFT, urwid.Table.Symbols.GUILLEMET_RIGHT),
    )

``overflow_scrollbar=None`` draws a :class:`HorizontalScrollBar` under the columns while they do not fit,
and ``overflow_scrollbar=True`` draws it always.
The overflow markers are not drawn while the bar is.
The bar takes a row, and only while the table keeps a row of body beside it,
so a table reduced to its header shows the markers again.
A drag on the thumb stops at the start of each column, at the last view,
and at every view width inside a column wider than the view.
The :class:`HorizontalScrollBar` parameters are passed with an ``overflow_scrollbar_`` prefix::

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

``frozen_columns=N`` keeps the first *N* shown columns, in the order of :attr:`~urwid.widget.TableLayout.column_order`,
in place at the left while the others scroll, such as the name column of a wide table.
The left marker is drawn after them, and a :class:`HorizontalScrollBar` covers only the columns that scroll.
At a width where the frozen columns leave no room for the others, every column scrolls.
With ``overflow="hide"`` the option has no effect.
Five columns in 16 screen columns, with the first one frozen, at the start and scrolled by one column::

    Col0 Col1 Col2 >      Col0 <Col2 Col3>
    a00  a01  a02  >      a00  <a02  a03 >

A column is named by its index in the list of columns, or by a ``key``.
A ``key`` is any hashable value except a number, which would read as an index.
A column without a ``key`` is also named by its label in lower case, as long as no other column has the same label.
:meth:`~urwid.widget.TableLayout.column_index` resolves either form.
:attr:`~urwid.widget.TableLayout.column_order` shows, hides and reorders the columns of a built table.
It lists the shown columns from left to right, and a column left out of it is hidden,
so a setting such as "the columns to show, in order" maps onto it directly::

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
The cells of a row, the cell positions, :meth:`~urwid.widget.TableLayout.widths`,
:attr:`Table.sort_column`, :attr:`Table.header_column` and the
``"header activated"`` signal keep using the index in the list of columns.
The focused row, the focused cell of each row, the scroll position and the
sort state are kept, and a hidden column can still be sorted by.
A row whose focused cell the order hides passes the focus to the nearest
shown cell by index, a selectable one first, so the keys keep reaching a cell
the user can see.

Cells are measured once, when their row is built.
A text cell that the table made measures itself again when its text changes.
A widget passed as a cell whose width changes later needs :meth:`~urwid.widget.TableLayout.invalidate_widths`.

A table that only ever grows, such as a log of structured records or a view of metrics, keeps a moving window
of rows with ``maxlen``, as ``collections.deque`` does.
Rows added past it remove as many rows at the end of :attr:`Table.body` farther from where they were added:
an append removes the first rows, and an insert at position 0 removes the last ones.
``body.follow_end = True`` keeps the focus on the newest row while the focus is on the last row.
A ``PACK`` column normally follows its widest cell, so it narrows when the row holding that cell leaves the window,
and every column to its right moves.
``keep_widest=True`` keeps each ``PACK`` column as wide as its widest cell so far,
until :meth:`~urwid.widget.TableLayout.invalidate_widths` measures the rows again.
With it, :meth:`~urwid.widget.TableLayout.widen` gives a column a width the application knows without a row,
such as the longest value its data holds or the digits of the largest number the column shows::

    log = urwid.Table(
        [
            urwid.TableColumn("Time"),
            urwid.TableColumn("Level"),
            urwid.TableColumn("Message", width=(urwid.WEIGHT, 1)),
        ],
        maxlen=1000,
        keep_widest=True,
    )
    log.body.follow_end = True
    log.layout.widen({0: 8, 1: 7})  # "12:00:01" and "WARNING"
    log.body.append(["12:00:01", "INFO", "service started"])

The table sends ``"focus changed"`` like the other containers.
It sends ``"activate"`` with the focus position when the focused row leaves the ``activate`` command
(:kbd:`enter` or :kbd:`space`) unhandled.
A handler whose result is true consumes the key.
Otherwise the key is returned, as :class:`Overlay` does for ``"menu"``.
Every handler runs, whatever the earlier ones returned.
A mouse click moves the focus and reaches the cell, as in a :class:`ListBox`.
The table also passes on the ``"edge reached"`` signal of its rows (see :class:`ListBox`),
so a table that loads its rows in batches adds the next batch when the signal is sent with ``"bottom"``.
In a sortable table, :kbd:`up` at the first row sends ``"top"`` before the header takes the focus.
A ``row_attr(index, data)`` callable colors rows by their position or their data, for example in stripes.
It runs each time a row is drawn.
A row is drawn again when the rows change, but not when its data changes,
so call :meth:`TableRow.invalidate` after changing the ``data`` of the row.
The ``unfocused_focus_attr`` map is applied over the row's own map,
so its keys are the attributes the row's map produces.

``footer=`` takes the cells of a row drawn below the rows, such as totals.
:attr:`Table.footer` can be set later to cells, to a :class:`TableRow` of :attr:`Table.layout` with its own maps
(a span row for a one-line summary), or to ``None``.
The footer shares the column widths and never takes the focus or a mouse click.
Neither does the header, unless the table is sortable.

A box size that does not fit the whole table can drop the header or the footer.
``header_drop=N`` drops the header while keeping it would leave the body fewer than ``N`` rows,
and ``footer_drop`` does the same for the footer.
The part with the larger threshold is dropped first, so the two numbers also set which part matters more.
With equal thresholds the footer is dropped first.
Nothing is dropped while all the rows fit, and a flow size shows both parts.

In a flow size, ``max_rows`` limits the rows shown, and ``Table.pack(())``
gives the natural width, so a table can size a dialog by itself.

:meth:`Table.set_focus` takes ``coming_from=`` as :meth:`ListBox.set_focus` does,
so a jump scrolls as if the focus arrived from that edge.
``wheel="view"`` makes the mouse wheel scroll the rows instead of moving the focus, as for a :class:`ListBox`.
See :ref:`ListBox Focus and Scrolling <listbox-focus-scrolling>`.

``scrollbar=True`` draws a :class:`ScrollBar` beside the rows, and
``scrollbar=None`` draws it only when the rows do not fit.
The :class:`ScrollBar` parameters for its look, its side and its mouse
handling are passed with a ``scrollbar_`` prefix, such as
``scrollbar_thumb_char``, ``scrollbar_end_markers``, ``scrollbar_side`` and
``scrollbar_attr``, so a table's scrollbar can look like the other scrollbars
of an application.

:meth:`Table.sort` reorders the rows by the text of a column, given by its index or its key,
or by a ``key`` that receives each :class:`TableRow`, and it keeps the focus on the same row.
:attr:`Table.sort_column` and :attr:`Table.sort_reverse` record the last sort.
A table built with ``sortable=True`` also offers its header for sorting:

* A click on a column label, or :kbd:`enter` on the focused label, sends ``"header activated"`` with the column index.
  The table does not sort by itself.
  The handler calls :meth:`Table.sort`, and toggles the direction with::

      table.sort(column, reverse=table.sort_column == column and not table.sort_reverse)

* :kbd:`up` at the first row focuses the header, :kbd:`left` and :kbd:`right` move over the labels,
  and :kbd:`down` goes back to the rows.
  :attr:`Table.header_column` reads and sets the focused label.
  The table remembers that label for the next :kbd:`up`.
  :meth:`Table.forget_header_column` starts over at the first visible label.
  ``header_focus_attr`` marks the focused label while the table is in focus.
* The label of the sorted column carries a mark, ``" ^"`` or ``" v"`` by default.
  ``sort_marks=`` changes the two marks, and ``None`` draws none.
  In a column too narrow for both, such as one with ``max_width``, the label is cut or wrapped and the mark stays.
  An application that sorts its own data before building the rows shows the mark with
  :meth:`Table.mark_sorted`, which records the column and the direction without moving a row.

A table built without ``sortable=True`` keeps its header out of the focus and
returns :kbd:`up` at the first row to its parent, as other lists do.

:class:`urwid.widget.TableLayout`, the part that shares the widths, also
works without a table: rows built with :meth:`~urwid.widget.TableLayout.row` line up in a
:class:`Pile` or a :class:`ListBox` of their own, such as the label and value
columns of a form.

.. _table-walker:

Rows from a List Walker
~~~~~~~~~~~~~~~~~~~~~~~

``Table(layout, body=walker)`` shows the rows a list walker gives, in place of the rows the table keeps itself.
It is the form for data that changes as a whole, such as a view refreshed by a timer,
and for data too long to build a row per record.
The walker returns a :class:`TableRow` of the table's layout for each position.
A :class:`RecordListWalker` builds the row of a record only when the table shows it, see :ref:`record-list-walker`.
The rows are built before the table exists, so the :class:`~urwid.widget.TableLayout` is made first
and passed as the columns; its ``dividechars`` and ``keep_widest`` are then given to the layout, not to the table:

>>> from urwid.widget import TableLayout
>>> layout = TableLayout(
...     [urwid.TableColumn("Name", key="name"), urwid.TableColumn("Price", key="price")],
...     keep_widest=True,
... )
>>> fruit = [{"name": "pear", "price": 4}, {"name": "apple", "price": 3}]
>>> walker = urwid.RecordListWalker(
...     fruit,
...     lambda item: layout.row([item["name"], str(item["price"])], data=item),
...     key=lambda item: item["name"],
... )
>>> table = urwid.Table(layout, body=walker, sortable=True)
>>> walker.sort(key=lambda item: item["name"])
>>> table.mark_sorted("name")
>>> [line.decode() for line in table.render((14,)).text]
['Name ^ Price  ', 'apple  3      ', 'pear   4      ']

What changes with a walker:

- The application keeps its walker and changes the rows through it.
  :attr:`Table.body` and :meth:`Table.sort` raise :exc:`TableError`.
  A header handler sorts the walker and calls :meth:`Table.mark_sorted` to draw the mark.
- :attr:`Table.focus_position`, the positions of ``"focus changed"`` and ``"activate"``,
  :attr:`TableRow.index` and the index given to ``row_attr`` are the walker's positions.
  With a :class:`RecordListWalker` they are indexes of its records, and the focus by key is its ``focus_key``.
- ``"focus changed"`` is sent when the walker's focus position differs after the walker's ``"modified"``,
  or after a key or a mouse event the table took.
  So replacing the records keeps the focus on its record and reports its new position.
- ``keep_widest`` is on by default, since a ``PACK`` column is measured only from the rows built so far.
  Without it the columns change width while the rows scroll.
  A width known from the data is declared with :meth:`~urwid.widget.TableLayout.widen`,
  which costs one pass over the values instead of a row per record.
- A widget that is not a row of the layout raises :exc:`TableError` when the table first asks for it.
- The scroll bar needs a walker with ``__len__`` or ``__length_hint__``,
  and :kbd:`home` and :kbd:`end` need its ``positions()``, as in a :class:`ListBox`.
  A ``scrollbar`` other than ``False`` over a walker without a length raises :exc:`TableError`.
- A flow size shows every row, so it asks the walker for every row.
  Give ``max_rows``, or a box size, for long data.
- ``maxlen`` is the walker's: a :class:`RecordListWalker` takes it, and :attr:`Table.maxlen` is ``None``.

A live table refreshed by a timer replaces the records on each poll.
The new records are new objects, and the focus stays on the record with the same key::

    layout = TableLayout(
        [
            urwid.TableColumn("PID", key="pid", align=urwid.RIGHT),
            urwid.TableColumn("Command", key="command", width=(urwid.WEIGHT, 1)),
            urwid.TableColumn("CPU", key="cpu", align=urwid.RIGHT),
        ],
        keep_widest=True,
    )
    layout.widen({"pid": 7, "cpu": 6})
    processes = urwid.RecordListWalker(
        (),
        lambda process: layout.row([str(process.pid), process.command, f"{process.cpu:.1f}%"], data=process),
        key=lambda process: process.pid,
    )
    table = urwid.Table(layout, body=processes, sortable=True, scrollbar=True)

    def poll(loop, _data):
        processes.records[:] = read_processes()
        processes.sort(key=lambda process: process.cpu, reverse=True)
        table.mark_sorted("cpu", reverse=True)
        loop.set_alarm_in(1.5, poll)

A row is a view of its record that the walker may drop and build again,
so what the user changes in a row is kept by key, outside the row.
A check list keeps the checked keys in a set, and the factory draws each check box from it::

    checked: set[str] = set()

    def toggle(name: str) -> None:
        checked.symmetric_difference_update({name})

    def row(package: Package) -> urwid.TableRow:
        box = urwid.CheckBox(package.name, state=package.name in checked)
        urwid.connect_signal(box, "postchange", lambda _box, _old: toggle(package.name))
        return layout.row([box, package.version], data=package, selectable=not package.locked)

    packages = urwid.RecordListWalker(all_packages, row, key=lambda package: package.name)
    table = urwid.Table(layout, body=packages)

When a record changes in place, ``packages.refresh(name)`` draws its row again.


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

The selected tab is the focus of the container.
``focus_position`` is its index, and ``focus`` is its body.
Keys go to the body, and a mouse click on a label selects its tab.
The ``'next tab'`` and ``'previous tab'`` commands select the neighboring tab and wrap around at the ends.
No key is mapped to them by default, since :kbd:`tab` already moves the focus between widgets in many applications.
Bind them to the keys the application uses::

    from urwid.command_map import Command

    urwid.command_map.bind(Command.NEXT_TAB, "meta right")
    urwid.command_map.bind(Command.PREVIOUS_TAB, "meta left")

With two or more tabs the widget is selectable, so a parent container passes
it these commands even when no body takes keys.

With ``bar_selectable=True`` the label row can take the keyboard focus.
:kbd:`up` that the body leaves unhandled moves the focus to the bar,
:kbd:`left` and :kbd:`right` move a bar cursor there, :kbd:`enter` selects the tab under it,
and :kbd:`down` returns to the body.
With a single tab there is nothing to switch to, so the bar never takes the focus,
and the tab commands are returned to the widgets above.
``bar_position="bottom"`` draws the bar under the body, and :kbd:`up` and :kbd:`down` swap their roles.
When the labels do not fit, the bar centers the selected label,
or the label under the bar cursor while the bar has the focus.
An edge with labels hidden past it shows ``<`` or ``>``, and a click on it selects the nearest hidden tab on that side.
With five tabs in 12 columns, the first and then the third selected::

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

Labels on a colored background read as a row of buttons.
The ``underline`` argument instead draws a line row between the labels and the body.
The line uses its first glyph across the width,
and its second glyph along the selected label, which joins that label to its body.
The line takes ``attr_map``, and its part along the selected label takes ``selected_map``,
so a palette can leave the labels without a background::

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

``LINE_ASCII`` and ``LINE_ASCII_DOUBLE`` are also drawn on terminals without UTF-8.
``bar_position="bottom"`` puts the line above the labels.
A click on the line acts as a click on the label row next to it, including on an overflow marker.

:attr:`Tabs.contents` holds ``(body, label)`` pairs, body first as in the other containers.
:meth:`Tabs.options` turns markup into a label widget::

    tabs.contents.append((urwid.Text("new body"), urwid.Tabs.options("New")))
    del tabs.contents[0]

Removing the selected tab selects the next one, or the previous one when it was the last.
The ``"focus changed"`` signal reports the index (see :ref:`focus-changed-signal`),
so an application that shows the selected tab somewhere else also updates that display after its own changes of
``contents``.
``examples/calc.py`` uses the signal to move the number shown to the calculator of the selected tab.


Collapsible Widgets
-------------------

:class:`Collapsible` shows a title row over a body, and shows the body only while the title is expanded.
The title is text markup or a flow widget::

    details = urwid.Collapsible("Details", urwid.Edit("Name: ", "demo"))

which renders 16 columns wide, collapsed and then expanded, as::

    + Details

    - Details
    Name: demo

:kbd:`enter` or a click on the title row toggles it.
The body is kept while it is hidden, so text typed into it is kept across a toggle.
:kbd:`down` on the title moves the focus into a selectable expanded body,
and :kbd:`up` that the body leaves unhandled moves it back.
A collapse moves the focus to the title.

The title row is a :class:`CollapsibleTitle`, available as :attr:`Collapsible.header`.
It holds the state, the indicators and the attribute maps, and the container reads them from it.
A :class:`CollapsibleTitle` built in advance can be passed as the title, and it is then used as it is.
The container sends its ``"change"`` and ``"postchange"`` signals whichever object is toggled.
The indicators default to ``+`` and ``-``, which every terminal draws.
``CollapsibleTitle.Symbols`` has the triangles::

    details = urwid.Collapsible(
        "Details",
        body,
        indicators=(urwid.CollapsibleTitle.Symbols.TRIANGLE_RIGHT, urwid.CollapsibleTitle.Symbols.TRIANGLE_DOWN),
    )

The title row keeps its indicator before its title when it is narrow.
With ``w`` as the width of the wider indicator, the title row draws the following:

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

Collapsed, or expanded with a flow body, the container is a flow widget of the title rows and the body rows.
A box body makes it a box widget while it is expanded.
Give it a weighted option in a :class:`Pile`, or wrap the body in a :class:`BoxAdapter` of a fixed height.
A weighted option keeps the rows of the body while it is collapsed.
A ``"postchange"`` handler can switch the option to ``'pack'``::

    def follow(widget: urwid.Collapsible, _old: bool) -> None:
        option = pile.options("weight", 1) if widget.expanded else pile.options("pack")
        pile.contents[0] = (widget, option)

    urwid.connect_signal(details, "postchange", follow)

At a box size the title takes rows first.
A flow body taller than the remaining rows is shown from its top, or lower when that is needed to show its cursor.
A part takes keys and mouse events only while it shows at least one row,
but ``focus_position`` keeps the stored part, so a larger size gives the body its input back.

In a :class:`ListBox` row, a title and a flow body keep one height whether they are rendered in focus or not.
A height that changes with the focus can make the list box raise :exc:`ListBoxError` when the focus moves.
For a body of thousands of rows, use rows of the list itself rather than one :class:`Collapsible` row,
since the list box renders the whole focus row.


Overlay Widgets
---------------

The :class:`Overlay` widget is a box/flow/fixed widget that contains two other widgets.
The bottom widget is rendered as a box at the full size of the Overlay widget,
and the top widget is placed on top of it, covering an area of the bottom widget.
The sizing of the Overlay depends on the sizing of the top widget and on the sizing options.
This widget can create effects such as overlapping "windows" or pop-up menus.

The Overlay widget always treats the top widget as the one in focus.
All keyboard input is passed to the top widget.
When the top widget leaves a key for the ``menu`` command (:kbd:`esc` by default) unhandled,
the Overlay sends its ``"menu"`` signal with itself as the argument.
A handler that returns ``True`` consumes the key, which makes it the place to close a dialog on :kbd:`esc`.
A press of mouse button 1, 2 or 3 outside the top widget sends the ``"click outside"`` signal the same way,
and a handler that returns ``True`` consumes the press, for a dialog that closes on a click outside it.

To use a flow widget as the bottom widget, wrap it in a :class:`Filler` widget first.

.. _shrink-to-fit:

With a ``'pack'`` height, a top widget taller than the available rows is cut off at the bottom.
With ``shrink_to_fit=True``, a top widget that also supports ``'box'`` is rendered as a box at those rows instead,
and :class:`Filler` takes the same argument for its body.
A dialog around a :class:`Table`, or around a :class:`Pile` with a weighted ``ListBox(..., flow=True)`` item,
then takes the rows of its content, and scrolls the table or the list only when the screen is too short.
A ``Frame(..., flow=True)`` around such a list keeps its footer, such as a row of buttons, on a short screen,
because with the body or the footer in focus a :class:`Frame` trims its header first.
``trim_first='footer'`` trims the footer first instead while the body is in focus,
so a header, such as a path input above a list, keeps its rows longer than the footer does.
``min_body_rows`` gives the body that many rows right after the part in focus,
so optional controls in a header or footer do not take the whole screen.
The body takes these rows before a header or a footer that is not in focus,
so a screen with no more rows than that shows neither of them.
See :meth:`Frame.frame_top_bottom` for the order.
The top widget is measured in and out of focus on each layout.

The :class:`OverlayStack` widget is a box widget for dialogs that open on top of each other.
It holds a base widget, usually the application's :class:`Frame`, and a stack of open dialogs,
each one an Overlay over the one below, and it is meant to be the :attr:`MainLoop.widget`.
:meth:`OverlayStack.open` puts a widget on top with the Overlay layout options.
It takes ``shrink_to_fit`` as well, for a dialog taller than the screen.
Without a ``width`` or ``height``:

* A flow or box widget gets 80% of the width.
* A flow widget is packed to its rows.
* A box widget that is not a flow widget gets 80% of the height.
* A widget that is only fixed is packed in both directions.

:meth:`OverlayStack.close` closes the top dialog, or a given dialog and every dialog above it,
and passes a result to the dialog's ``on_close`` callback and to the ``"closed"`` signal.

With ``close_on_menu`` or ``close_on_click_outside``, a dialog also closes on a key for the ``menu`` command
(:kbd:`esc` by default) it leaves unhandled, or on a press outside it, with the result ``None``.
Both are defaults set on the stack that each :meth:`~OverlayStack.open` call can override,
for example to keep the first dialog of an application open.
Call the stack only from the thread that runs the loop.
Another thread passes the call to that thread with :meth:`MainLoop.call_from_thread`.
``examples/calc.py`` opens its help dialog in an :class:`OverlayStack`.
