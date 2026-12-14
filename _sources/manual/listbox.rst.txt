.. _lists-and-scrolling:

***********************
  Lists and Scrolling
***********************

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
The whole body is measured, so a flow size is meant for lists short enough for a dialog.
It needs a list walker that the ListBox can measure, as :ref:`listbox-measuring` describes.

By default a :class:`ListBox` reports BOX sizing only, so containers lay it out as a box widget.
With ``flow=True`` it reports FLOW as well, under the same conditions on the list walker,
except that a :class:`TreeWalker` qualifies only when it reports its length.
A container can then give it the rows of all its widgets:

* A weighted ``ListBox(..., flow=True)`` item of a :class:`Pile` takes the rows of its widgets
  when the Pile is rendered at a flow size, and the rows left over when it is rendered at a box size.
  An item with a ``'pack'`` height is rendered at a flow size, so it shows every widget and does not scroll.
* In a :class:`Columns` it is a flow widget like a :class:`Text`,
  so a Columns of it and of columns that are flow widgets only is a flow widget too.
* :class:`BoxAdapter` remains the way to give a :class:`ListBox` a fixed number of rows.

See :ref:`shrink_to_fit <shrink-to-fit>` for a dialog that shrinks to the screen and scrolls its list.

.. _listbox-focus-scrolling:

ListBox Focus and Scrolling
---------------------------

The :class:`ListBox` passes key presses to the focus widget so that the user can interact with it.
If the focus widget does not handle a key press, the :class:`ListBox` may handle it by scrolling,
by moving the focus to another widget, or both.

.. _listbox-keys:

The :class:`ListBox` looks each key up in its command map, ``urwid.command_map`` by default,
and acts on the command it finds.
A key bound to one of these commands in the command map moves the list in the same way.
The default bindings are:

.. list-table::
   :header-rows: 1
   :widths: 20 25 55

   * - Key
     - Command
     - Action of the :class:`ListBox`
   * - :kbd:`Up`
     - ``'cursor up'``
     - Move the focus to the selectable widget above, or scroll up one row.
   * - :kbd:`Down`
     - ``'cursor down'``
     - Move the focus to the selectable widget below, or scroll down one row.
   * - :kbd:`Page Up`
     - ``'cursor page up'``
     - Scroll up by the height of the :class:`ListBox` and move the focus to a widget in the new view.
   * - :kbd:`Page Down`
     - ``'cursor page down'``
     - Scroll down by the height of the :class:`ListBox` and move the focus to a widget in the new view.
   * - :kbd:`Home`
     - ``'cursor max left'``
     - Move the focus to the first widget, see :attr:`ListBox.home_end` below.
   * - :kbd:`End`
     - ``'cursor max right'``
     - Move the focus to the last widget, see :attr:`ListBox.home_end` below.

Created with ``select_navigation=True``, the :class:`ListBox` also handles the ``'next selectable'``
and ``'prev selectable'`` commands, see :ref:`select-navigation`.
The focus widget gets every key first, so an :class:`Edit` in focus keeps :kbd:`Home` and :kbd:`End` for itself.

The :class:`ListBox` tries to do the most sensible thing when scrolling and changing the focus.
When the widgets displayed are all :class:`Text` widgets or other unselectable widgets,
the :class:`ListBox` behaves like a web browser when the user presses
:kbd:`Up`, :kbd:`Down`, :kbd:`Page Up` and :kbd:`Page Down`,
and scrolls new text in immediately from the top or the bottom.
The :class:`ListBox` chooses one of the visible widgets as its focus widget when scrolling.
When scrolling up it chooses the topmost widget as the focus,
and when scrolling down it chooses the bottommost widget.

The :class:`ListBox` remembers the location of the widget in focus as either an "offset" or an "inset".
An offset is the number of rows between the top of the :class:`ListBox` and the beginning of the focus widget.
An offset of zero means that the top of the widget is aligned with the top of the :class:`ListBox`.
An inset is the fraction of rows of the focus widget that are "above" the top of the :class:`ListBox` and not visible.
The :class:`ListBox` remembers the location of the focus widget this way so that, when the :class:`ListBox` is resized,
the text displayed stays roughly aligned with the top of the :class:`ListBox`.

When there are selectable widgets in the :class:`ListBox`, the focus moves between the selectable widgets
and skips the unselectable ones.
The :class:`ListBox` tries to scroll all the rows of a selectable widget into view,
so that the user can see the whole new focus widget.
This behavior can bring more than one widget into view,
when a composite widget combines a selectable widget with other widgets that should be displayed at the same time.

A row of text that the user chooses by moving the focus to it can be created with ``Text(markup, selectable=True)``.
It takes the focus but shows no cursor and returns every key, so the :class:`ListBox` or the application handles them.
Wrap it in an :class:`AttrMap` with a ``focus_map`` to mark the row in focus.

A :class:`ListBox` accepts the input focus even when it is empty.
Created with ``focus_when_empty=False``, it is not selectable while its body is empty,
so a container moves the focus past it.
To keep this behavior behind a scrollbar, wrap it in a :class:`ScrollBar` with ``delegate_selectable=True``.
While such a ListBox is in focus and empty, its container passes the keys on to its own parent instead.

At the first row a :class:`ListBox` returns :kbd:`up` unhandled, and at the last row it returns :kbd:`down`,
so a parent :class:`Pile` moves the focus to the widget above or below the list.
Created with ``edge="stop"``, it consumes those keys and the focus stays in the list.
The attribute :attr:`ListBox.edge` can be changed later.
An empty ListBox returns the keys in both modes.

:kbd:`home` and :kbd:`end` move the focus to the first and the last widget of the body, whether it is selectable or not.
When the ListBox is created with ``home_end="selectable"``,
they move the focus to the first and the last selectable widget instead,
so a heading or a divider never takes the focus,
and the widgets before or after it stay in view as far as there is room for them.
A body without a selectable widget is handled as in the default mode.
The attribute :attr:`ListBox.home_end` can be changed later.
:meth:`ListBox.scroll_to_selectable` does the same for a program, such as one that binds its own keys to those moves.

A list that loads more rows on demand connects to the ``"edge reached"`` signal of the ListBox.
The signal is sent with ``"top"`` or ``"bottom"``
when :kbd:`up`, :kbd:`down`, :kbd:`page up`, :kbd:`page down` or a wheel notch asks the view to move past that end
of the list and nothing moves, in both ``edge`` modes.
The end is already in view when the signal is sent, so a handler may extend the body.

:meth:`ListBox.set_scrollpos` scrolls the view so that a given row of the body is its first row,
as :meth:`Scrollable.set_scrollpos` does.
The view always contains the focus widget, so the focus stays only while one of its rows is in the new view.
Otherwise the focus goes to the selectable widget in the view that is nearest to the edge the focus left by.
The search starts from the top when the view moved down past the focus, and from the bottom when the view moved up.
When the view holds no selectable widget, the widget at that edge takes the focus, as with :kbd:`Up` and :kbd:`Down`.

By default each notch of the mouse wheel moves the focus one row, as :kbd:`Up` and :kbd:`Down` do.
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

While the :class:`ListBox` stores the location of its focus widget,
it does not directly store the focus widget itself or the other contents of the :class:`ListBox`.
The :class:`ListBox` delegates the storage of its content to a "list walker" object.
If a list of widgets is passed to the :class:`ListBox` constructor,
it creates a :class:`SimpleListWalker` object to manage the list.

When the :class:`ListBox` renders a canvas (:meth:`ListBox.render`) or handles input (:meth:`ListBox.keypress`),
it does the following:

1. Call the :meth:`~MyV1ListWalker.get_focus` method of its list walker object.
   This method returns the focus widget and a position object.
2. Optionally call the :meth:`~MyV1ListWalker.get_prev` method of its list walker object one or more times,
   passing the focus position first and then the position returned by each previous call.
   This method returns the widget and the position object "above" the position passed.
3. Optionally call the :meth:`~MyV1ListWalker.get_next` method of its list walker object one or more times
   in the same way, to collect widgets and position objects "below" the focus position.
4. Optionally call the :meth:`~MyV1ListWalker.set_focus` method,
   passing one of the position objects returned in the previous steps.

Rendering and input handling reach the contents only this way.
Other parts of the :class:`ListBox` API use more of the walker when it has it:
``ListBox.contents[position]`` calls the walker's ``__getitem__``,
iterating over the :class:`ListBox` uses the walker's ``positions()``,
and a flow size and a :class:`ScrollBar` need a walker that :ref:`can be measured <listbox-measuring>`.
The :class:`ListBox` does not keep copies of any widget or position object
beyond the current rendering or input handling operation.

The :class:`SimpleListWalker` stores a list of widgets and uses integer indexes into this list as its position objects.
It stores the focus position as an integer, so if you insert a widget into the list above the focus position,
you need to increment the focus position in the :class:`SimpleListWalker` object,
or the contents of the :class:`ListBox` will shift.

The :class:`FilteredListWalker` shows the widgets of another list walker that pass a predicate,
such as the rows matching a query typed into an :class:`Edit`.
Its positions are the indices of the source walker, so a position from the view addresses the same widget in the source,
and widgets are added or removed through the source.
The filter_list.py_ example program narrows a list as a query is typed.

The :class:`GroupedListWalker` shows rows in groups,
each under a :class:`CollapsibleTitle` header that shows or hides the rows of its group.
Its positions are ``(group, row_number)`` for a row and ``(group, None)`` for a header.
It guarantees that while a row exists, its position and the widget at it do not change,
so the focus stays on its row when rows are added, groups are toggled or rows are dropped elsewhere.
It does not guarantee which rows are visible.
The list box lays the view out around the focus row,
so expanding a group above the focus can change the top visible row.
A total bound and a per-group bound drop the oldest rows, rows of collapsed groups first,
and ``follow_end`` keeps the focus on the newest row of the focused group.
A group can also show a pinned row first under its header, such as a summary or a table of its own,
at the position ``(group, RowGroup.PINNED)``; the bounds never drop it.
The thread_worker.py_ example program logs each run into a group of its own.

There are three ways to show and hide rows:

- :class:`Collapsible` holds one body in one widget.
  It fits a :class:`Pile` or a few rows of a list box,
  but the list box renders the whole focus row, so it does not fit a body of thousands of rows.
- :class:`GroupedListWalker` holds the rows themselves, one level deep,
  so a collapsed group costs nothing and the list box renders only the rows in view.
  A :class:`~urwid.ScrollBar` around the list box still walks the positions before the view on each redraw,
  as it does for any list walker.
- :class:`TreeListBox` shows nested levels through a :class:`TreeWalker`.

The :class:`RecordListWalker` holds records, plain data such as dictionaries or data classes,
and builds the widget of a record only when the :class:`ListBox` asks for its position.
Each record has a key, so the focus stays on the same record when the records are replaced by new objects,
sorted or filtered, see :ref:`record-list-walker`.

A custom list walker object may be passed to the :class:`ListBox` constructor instead of a plain list of widgets.
List walker objects must implement the :ref:`list-walker-interface`.

The fib.py_ example program demonstrates a custom list walker that does not store any widgets.
It uses a tuple of two successive Fibonacci numbers as its position objects,
and it creates Text widgets to display the numbers only when they are needed.
The result is a :class:`ListBox` that can scroll through an unending list of widgets.

The browse.py_ example program demonstrates a custom list walker that uses a tuple of strings as position objects,
one for the parent directory and one for the file selected.
The widgets are cached in a separate class that is accessed through a dictionary indexed by parent directory names.
This allows the directories to be read only when they are needed.
The custom list walker also allows directories to be hidden from view when they are "collapsed".

.. _fib.py: https://github.com/urwid/urwid/blob/master/examples/fib.py
.. _less.py: https://github.com/urwid/urwid/blob/master/examples/less.py
.. _browse.py: https://github.com/urwid/urwid/blob/master/examples/browse.py
.. _filter_list.py: https://github.com/urwid/urwid/blob/master/examples/filter_list.py
.. _thread_worker.py: https://github.com/urwid/urwid/blob/master/examples/thread_worker.py


Setting the Focus
-----------------

The easiest way to change the current :class:`ListBox` focus is to call the :meth:`ListBox.set_focus` method.
This method does not require that you know the current dimensions ``(maxcol, maxrow)`` of the :class:`ListBox`.
It waits until the next call to either keypress or render to finish setting the offset and inset values,
using the dimensions passed to that method.

The position passed to :meth:`~ListBox.set_focus` must be compatible with the list walker
that the :class:`ListBox` uses.
For :class:`SimpleListWalker` the position is the integer index of the widget within the list.

Set the *coming_from* parameter when you know whether the previous focus position is "above" or "below" the new one.
When the :class:`ListBox` finishes setting the offset and inset values,
it tries to find the old widget among the visible widgets.
If the old widget is still visible, the :class:`ListBox` tries not to scroll its contents up or down
from their previous position.
If the widget is not visible, the :class:`ListBox` displays the new focus as follows:

* At the bottom of the :class:`ListBox` if *coming_from* is "above".
* At the top of the :class:`ListBox` if *coming_from* is "below".
* In the middle of the :class:`ListBox` if *coming_from* is ``None``.

If you know exactly where you want to display the new focus widget within the :class:`ListBox`,
call :meth:`ListBox.set_focus_valign`.
This method lets you specify the *top*, *bottom*, *middle*, a relative position,
or the exact number of rows from the top or bottom of the :class:`ListBox`.

List Walkers
------------

:class:`ListBox` does not manage the widgets it displays directly.
Instead, it passes that task to a class called a "list walker".
List walkers keep track of the widget in focus and provide an opaque position object
that the :class:`ListBox` may use to iterate through the widgets above and below the focus widget.

A :class:`SimpleFocusListWalker` is a list walker that behaves like a normal Python list.
It is suitable whenever you display a moderate number of widgets.
``SimpleFocusListWalker(widgets, focus=3)``, and :class:`SimpleFocusDequeWalker` with the same keyword,
start with the focus on that index instead of the first widget.
A :class:`ListBox` treats it as the initial focus of its body.
Its first render draws the focus widget on the top row,
and moves the focus to the first selectable widget shown below it when the focus widget is not selectable.
Setting :attr:`ListBox.focus_position` after creating the ListBox does neither.
The focus stays where it was set, below the widgets before it when they fit in the view,
and in the middle of the view otherwise.

A log or a progress view that grows at the end can be created with ``SimpleFocusListWalker(..., follow_end=True)``,
or with a bounded :class:`SimpleFocusDequeWalker` and the same keyword.
While the focus is on the last widget, appended widgets take the focus,
so the :class:`ListBox` keeps showing the newest one.
Once the user moves the focus up, appending leaves the focus where it is.

To display a large number of widgets, implement your own list walker that creates widgets as they are requested
and discards them later, to avoid excessive memory use.

List walkers may also display a tree or other structures within a :class:`ListBox`.
Several of the `example programs <https://github.com/urwid/urwid/tree/master/examples>`_
demonstrate custom list walker classes.

.. seealso:: :class:`ListWalker base class reference <ListWalker>`

.. _list-walker-classes:

Choosing a List Walker
~~~~~~~~~~~~~~~~~~~~~~

Urwid provides these list walkers:

.. list-table::
   :header-rows: 1
   :widths: 22 26 36 16

   * - Walker
     - Storage and positions
     - Focus when widgets are added or removed
     - Options
   * - :class:`SimpleListWalker`
     - A list, with integer indexes as positions.
     - The focus is an index that does not move,
       so the focus widget changes when widgets are added or removed before it.
       A focus past the end moves to the last widget.
     - ``wrap_around``
   * - :class:`SimpleFocusListWalker`
     - A list, with integer indexes as positions.
     - The focus stays on its widget.
       When the focus widget is removed, the widget after it takes the focus,
       or the last widget when none follows.
     - ``wrap_around``, ``focus``, ``follow_end``
   * - :class:`SimpleDequeWalker`
     - A ``collections.deque``, with integer indexes as positions.
       ``maxlen`` drops the widgets at the other end when the deque is full.
     - As :class:`SimpleListWalker`.
     - ``wrap_around``, ``maxlen``
   * - :class:`SimpleFocusDequeWalker`
     - As :class:`SimpleDequeWalker`.
     - As :class:`SimpleFocusListWalker`.
       When ``maxlen`` drops the focus widget, the widget that is then at that end takes the focus.
     - ``wrap_around``, ``maxlen``, ``focus``, ``follow_end``
   * - :class:`FilteredListWalker`
     - A view of a list or deque walker, with the indexes of that walker as positions.
     - The focus stays on its widget while the widget passes the predicate.
     - ``wrap_around``, ``predicate``
   * - :class:`GroupedListWalker`
     - Groups of rows, with ``(group, row_number)`` and ``(group, None)`` as positions.
     - The focus stays on its row.
     - ``maxlen``, ``group_maxlen``, ``follow_end``
   * - :class:`RecordListWalker`
     - A list of records, with integer indexes as positions.
       A widget is built for a record when its position is asked for.
     - The focus stays on its record, and on its key when the record is replaced.
       When the key is gone, the focus moves as in :class:`SimpleFocusListWalker`.
     - ``wrap_around``, ``maxlen``, ``follow_end``, ``key``, ``cache``, ``load``, ``chunk``, ``estimate``,
       ``locate``
   * - :class:`TreeWalker`
     - A tree of :class:`TreeNode` objects, with the nodes as positions.
     - The focus is a node.
     -

A deque walker reads a widget by index in linear time, so it suits a bounded log rather than a long list.
:class:`SimpleListWalker` and :class:`SimpleDequeWalker` suit a list that does not change while it is shown,
or a program that sets the focus itself after each change.
For a list that changes, :class:`SimpleFocusListWalker` keeps the user on the same widget:

>>> import urwid
>>> walker = urwid.SimpleFocusListWalker(["a", "b", "c", "d"], focus=2)
>>> walker.insert(0, "z")
>>> walker
SimpleFocusListWalker(['z', 'a', 'b', 'c', 'd'], focus=3)
>>> del walker[3]
>>> walker
SimpleFocusListWalker(['z', 'a', 'b', 'd'], focus=3)

.. _record-list-walker:

Records with a Key
~~~~~~~~~~~~~~~~~~

A :class:`RecordListWalker` keeps the records, not the widgets.
It takes the records, a function that builds the widget of one record, and a function that returns its key:

>>> import urwid
>>> fruit = [{"name": "apple", "price": 3}, {"name": "pear", "price": 4}]
>>> walker = urwid.RecordListWalker(
...     fruit,
...     lambda item: urwid.Text(f"{item['name']} {item['price']}"),
...     key=lambda item: item["name"],
... )
>>> listbox = urwid.ListBox(walker)
>>> walker.focus_key = "pear"

The key is a hashable value that is unique among the records and does not change while the record is in the walker,
such as a product code or a file path.
Without ``key`` a record is identified by the object itself.

The widgets are views of the records, and the walker drops a widget at any time while it is off screen.
So what the user changes in a widget, such as the state of a check box,
is written to the record, or to application state by key, by the widget itself,
for example in a ``"postchange"`` handler.
Only the widget in focus is never dropped.

The records are a list the walker owns, :attr:`RecordListWalker.records`.
The program changes them with the usual list operations,
and the :class:`ListBox` shows the change after the walker's ``"modified"`` signal, sent once per change:

>>> walker.records[:] = [{"name": "apricot", "price": 5}, *({**item, "price": 2} for item in fruit)]
>>> walker.get_focus()[1], walker.focus_key
(2, 'pear')
>>> walker.records.sort(key=lambda item: item["name"], reverse=True)
>>> walker.get_focus()[1]
0

- A change that would give two records one key raises :exc:`ListWalkerError` and changes nothing.
- A filter is a change of the records: ``walker.records[:] = [record for record in every_record if ...]``.
  The widgets of the records that come back are taken from the cache.
- The focus stays on its record object, and on its key when the record is replaced by a new object with that key.
  When the key is gone, the last position keeps the focus when it had it.
  Otherwise a removal of some records gives the focus to the record after them, or the last record,
  and a replacement of every record keeps the focus at its position, limited to the new length.
- ``maxlen`` and ``follow_end`` make a log view, as :class:`SimpleFocusListWalker` and :class:`~urwid.widget.Table` do.
- Changes come from the loop thread.
  Data from another thread arrives through :meth:`MainLoop.call_from_thread`.

The widgets are kept in a cache by key, at most ``cache`` of them, and the least recently used one goes first.
The walker keeps at least four times the widgets a recent render asked for,
so a body that a :class:`ScrollBar` measures whole is not built again at each render.
A render that measures a long body once, such as a flow size, raises that floor until a few renders have not done it.
A cached widget is used again only while the record at its key is the same object:

- A record replaced by a new object gets a new widget when it is next shown.
- :meth:`RecordListWalker.refresh` with keys builds the widgets of records changed in place again;
  without keys it builds every widget again, for a widget that depends on something outside its record.
- A container widget built again takes the focus position of the widget it replaces,
  so a table row keeps the cell that had the focus.

A widget the function builds can be any widget.
Rows built with :meth:`~urwid.widget.TableLayout.row` share their column widths in a plain :class:`ListBox`,
and a :class:`Table` shows them under a header, see :ref:`table-walker`.

A source too large to read at once, such as a log file of several gigabytes, is read as it is shown.
``load(anchor, count, before=False)`` returns up to ``count`` records after the record ``anchor``,
and with ``before=True`` the records before it.
``anchor`` is ``None`` for the first records of the source, or its last ones with ``before=True``,
and fewer than ``count`` records mean that end is reached.
A record of a log file can carry the offset its line starts at, which is where the next read starts:

>>> lines = ["first line", "second line", "third line", "fourth line"]
>>> def load(anchor, count, *, before):
...     start = (len(lines) if before else -1) if anchor is None else anchor[0]
...     if before:
...         numbers = range(max(0, start - count), start)
...     else:
...         numbers = range(start + 1, min(start + 1 + count, len(lines)))
...     return [(number, lines[number]) for number in numbers]
>>> log = urwid.RecordListWalker(
...     (),
...     lambda record: urwid.Text(record[1]),
...     key=lambda record: record[0],
...     load=load,
...     chunk=2,
...     maxlen=4,
...     follow_end=True,
... )
>>> log.get_focus()[0].text, log.focus_key
('fourth line', 3)
>>> lines.append("fifth line")
>>> log.load_more(), log.get_focus()[0].text
(True, 'fifth line')

- Nothing is read before the walker is shown, and with ``follow_end`` the source is first read from its end.
- :attr:`RecordListWalker.records` holds the records loaded so far.
  Moving past either end of them loads ``chunk`` records there,
  and ``maxlen``, at least twice ``chunk``, drops the records at the other end.
  A load keeps the record in focus and the records on screen,
  so the loaded records can pass ``maxlen`` by two views.
  The walker learns the height of the view from recent renders,
  so after the list box grows taller, the focus can move during the next renders.
- :kbd:`Home` and :kbd:`End` load the first or the last records of the source in place of the loaded ones,
  and :meth:`RecordListWalker.load_at` loads the records around one record of the source,
  such as a line found by its number.
- A position counts from the first record loaded, so a load never moves a record still loaded,
  and the positions of records loaded before it are negative.
- :meth:`RecordListWalker.load_more` loads the records the source added at its end,
  when the loaded records reach it, and the focus follows them with ``follow_end``.
- ``load`` runs on the loop thread while the list box renders, so it suits a local file.
  A source across the network delivers its records through :meth:`MainLoop.call_from_thread` instead.
- A :class:`ScrollBar` needs ``estimate(record)``, which returns the estimated index of the record in the source
  and the estimated number of records, for a file from its size and the average length of the lines read.
  ``locate(index)``, the reverse, returns the record at an estimated index,
  so a click on a :class:`ScrollBar` with ``scroll_by_focus=True`` shows that place at once.
  Without ``locate``, the click moves through the source one record at a time and reads everything up to that place.
  Without ``estimate``, the scroll bar measures every record of the source, and its first render loads them all.

The less.py_ example program pages through a text file this way.
Each line is keyed by the offset it starts at in the file, which is known whichever way the file is read,
and a line number followed by ``g`` reads the file up to that line and shows it with ``load_at()``.
Its scroll bar estimates a line's number from the average length of the lines read so far,
so on a file of uneven lines a click lands near the place rather than on an exact line.

.. _monitored-list:

Monitored Lists
~~~~~~~~~~~~~~~

The list and deque walkers are built on lists that report their own changes.
``urwid.MonitoredList`` is a ``list`` that calls a callback after every change made in place,
such as ``append``, ``extend``, ``insert``, ``pop``, ``sort``, item and slice assignment, and ``del``.
The callback takes no arguments and is set with ``set_modified_callback(callback)``.
An operation that returns a new list, such as ``+``, leaves the list unchanged and calls nothing.

>>> import urwid
>>> items = urwid.MonitoredList([1, 2])
>>> items.set_modified_callback(lambda: print("modified"))
>>> items.append(3)
modified
>>> items + [4]
[1, 2, 3, 4]

``urwid.MonitoredFocusList`` adds a focus index, ``focus``, which follows its item as described for
:class:`SimpleFocusListWalker` above, and is ``None`` while the list is empty.
It takes three more callbacks:

* ``set_focus_changed_callback(callback)`` calls ``callback(new_focus)`` before the focus index changes.
* ``set_focus_moved_callback(callback)`` calls ``callback(old_focus, new_focus)`` after the focus index changed.
* ``set_validate_contents_modified(callback)`` calls ``callback(indices, new_items)`` before a change.
  The callback may raise an exception to reject the change, or return the index of the new focus.

``urwid.MonitoredDeque`` and ``urwid.MonitoredFocusDeque`` are the ``collections.deque`` versions of the two.
The ``contents`` of :class:`Pile`, :class:`Columns` and :class:`GridFlow` are a ``MonitoredFocusList``.

Each walker is built on one of them:

* :class:`SimpleListWalker` on ``MonitoredList``.
* :class:`SimpleFocusListWalker` on ``MonitoredFocusList``.
* :class:`SimpleDequeWalker` on ``MonitoredDeque``.
* :class:`SimpleFocusDequeWalker` on ``MonitoredFocusDeque``.

A walker reports its changes with the ``"modified"`` signal instead of the callback,
and its ``set_modified_callback`` raises :exc:`NotImplementedError`.
The :class:`ListBox` connects to that signal itself.
A program that wants to know about changes connects to it too::

    urwid.connect_signal(walker, "modified", on_modified)

.. _wrap-around:

Wrapping Around
~~~~~~~~~~~~~~~

:class:`SimpleListWalker`, :class:`SimpleFocusListWalker`, :class:`SimpleDequeWalker`,
:class:`SimpleFocusDequeWalker`, :class:`FilteredListWalker` and :class:`RecordListWalker` take ``wrap_around=True``,
and have a ``wrap_around`` attribute that can be changed later.
With it, the position after the last widget is the first widget, and the position before the first is the last.
In a :class:`ListBox` this changes the keys:

* :kbd:`Up` and :kbd:`Page Up` at the top of the list continue at the bottom,
  and :kbd:`Down` and :kbd:`Page Down` at the bottom continue at the top.
* A :class:`ListBox` with a non-empty body never returns these keys and never sends the ``"edge reached"`` signal,
  so a parent :class:`Pile` does not move the focus past the list and ``edge`` has no effect.
* :kbd:`Home` and :kbd:`End` still move the focus to the first and the last widget.

A list that wraps around has no first row,
so the features that measure the body do not work with it, see :ref:`listbox-measuring`.

.. _listbox-measuring:

Measuring the Body
~~~~~~~~~~~~~~~~~~

Rendering and handling keys reach only the widgets around the focus.
These features of a :class:`ListBox` measure the whole body:

* A flow size, :meth:`ListBox.rows` and ``flow=True``, see :ref:`listbox-contents`.
* :meth:`ListBox.get_scrollpos`, :meth:`ListBox.set_scrollpos` and :meth:`ListBox.rows_max`.
* A :class:`ScrollBar` around the :class:`ListBox`.

They need a list walker that meets both conditions:

* It reports its length with ``__len__``, or an estimate of it with ``__length_hint__`` (:pep:`424`),
  or it is a :class:`TreeWalker`.
  A walker that does neither could generate widgets without end, as the fib.py_ example does.
* It does not wrap around.

Otherwise these methods, and the render of the :class:`ScrollBar`, raise :exc:`ListBoxError`.
``flow=True`` raises nothing and reports BOX sizing only.
Every list walker in the table above meets the first condition.

A :class:`ScrollBar` sizes its thumb in one of two ways:

* When the walker reports a length that is more than three times the rows of the :class:`ListBox`,
  the thumb is measured in widgets.
  The :class:`ListBox` reports the index of its first visible widget and the number of visible widgets
  through :class:`~urwid.widget.scrollable.SupportsRelativeScroll`, a part of the :ref:`scrolling API <scrollable-api>`,
  and the thumb takes their share of the length.
  A widget of several rows counts as one, and an estimated length gives an estimated thumb.
* Otherwise the thumb is measured in rows.
  The :class:`ListBox` measures every widget of the body on each render, so this suits a short list.
  A :class:`TreeWalker` that reports no length is always measured in rows.

Measured in widgets, the thumb needs the number of widgets above the view.
A walker with :meth:`~MyV2ListWalker.position_index` gives that number directly,
as the list and deque walkers, :class:`FilteredListWalker` and :class:`RecordListWalker` do.
For any other walker the :class:`ListBox` walks the positions above the view on each render,
one call per position, which a long lazy walker should avoid.


.. _list-walker-interface:

List Walker Interface
---------------------

List Walker API Version 1
~~~~~~~~~~~~~~~~~~~~~~~~~

This API remains available and is still the least restrictive option for the programmer.
Your class must subclass :class:`ListWalker`.
A body with ``get_focus`` that is not a :class:`ListWalker` is deprecated and stops working in version 7.0.
Call ``self._modified()`` whenever the focus or the content changes.

.. currentmodule:: MyV1ListWalker

.. method:: get_focus()

   Return a ``(widget, position)`` tuple, or ``(None, None)`` if the walker is empty.

.. method:: set_focus(position)

   Set the focus and call ``self._modified()``, or raise an :exc:`IndexError`.

.. method:: get_next(position)

   Return the ``(widget, position)`` tuple below the *position* passed,
   or ``(None, None)`` if there is none.

.. method:: get_prev(position)

   Return the ``(widget, position)`` tuple above the *position* passed,
   or ``(None, None)`` if there is none.

List Walker API Version 2
~~~~~~~~~~~~~~~~~~~~~~~~~

This API removes some of the code that V1 makes many users duplicate.
Subclassing :class:`~urwid.ListWalker` and implementing the V2 methods provides the V1 API automatically.
Call ``self._modified()`` whenever the focus or the content changes.

.. currentmodule:: MyV2ListWalker

.. method:: __getitem__(position)

   Return the widget at *position*, or raise an :exc:`IndexError` or :exc:`KeyError`.

.. method:: next_position(position)

   Return the position below the *position* passed, or raise an :exc:`IndexError` or :exc:`KeyError`.

.. method:: prev_position(position)

   Return the position above the *position* passed, or raise an :exc:`IndexError` or :exc:`KeyError`.

.. method:: set_focus(position)

   Set the focus and call ``self._modified()``, or raise an :exc:`IndexError`.

.. attribute:: focus

   An attribute or property that holds the focus position.
   Alternatively, define :meth:`MyV1ListWalker.get_focus` as above.

List Walker Iteration
~~~~~~~~~~~~~~~~~~~~~

Any list walker may define an optional iteration helper method.
When it is defined, ``iter(list_box)`` and ``reversed(list_box)`` use it:

.. method:: positions(*, reverse=False)

   Return a forward or reverse iterable of positions.
   :class:`~urwid.ListBox` always passes *reverse* by keyword, so a custom walker may accept it
   either positionally or as keyword-only.
   :kbd:`home` and :kbd:`end` in a :class:`~urwid.ListBox` need it.

A list walker may also define optional methods that a :class:`ScrollBar` uses:

.. method:: position_index(position)

   Return the number of positions before *position*.
   For positions that are indexes from 0, it is *position* itself.

.. method:: position_at_index(index)

   Return the position that has *index* positions before it, the reverse of :meth:`position_index`.
   For an index past either end, return the nearest position.
   Return ``None`` when the walker cannot tell without walking.
   On a list long enough for the scroll bar to count widgets rather than rows,
   a click or a drag on a :class:`ScrollBar` with ``scroll_by_focus=True`` then moves to that position at once.
   Without the method, or with ``None``, the scroll bar walks from the top of the view to the position,
   one call of ``get_next()`` or ``get_prev()`` per position.

.. currentmodule:: urwid

Tree Widgets
------------

:class:`TreeListBox` shows a tree through a :class:`TreeWalker`.
Each node is a :class:`TreeNode` or a :class:`ParentNode`,
and its :meth:`TreeNode.load_widget` creates the :class:`TreeWidget` that draws it.
The application never builds a tree widget itself,
so a tree widget is customized by overriding class attributes in a subclass, not by constructor arguments::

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

The icons may be any widgets.
The icon column is as wide as the widest icon of fixed size,
and a click on any of its cells expands or collapses the node.
:attr:`TreeWidget.leaf_icon` is ``None`` by default, which leaves a leaf without an icon column.
With an icon set, the text of a leaf starts in the same column as the text of a parent at the same depth.

With :attr:`TreeWidget.connector_lines` set, the indentation of each node shows lines to its parent and to its siblings.
The glyphs are ``line_vertical``, ``line_tee``, ``line_corner`` and ``line_horizontal``, each one column wide.
``line_tip`` ends the connector next to the icon.
``line_attr`` is the display attribute of the lines, and ``line_tip_attr`` is the display attribute of the tip.
A row too narrow for the indentation plus one more column leaves the lines out.
After the child keys of a node change, call ``get_child_keys(reload=True)`` on the node,
so that the lines of the child that was last and of the child that is last now are drawn again.
A subclass that builds its own layout in :meth:`TreeWidget.get_indented_widget`
places the widget from :meth:`TreeWidget.get_lines_widget` at the start of the row, as a box column.

:class:`TreeWidget.Symbols <urwid.widget.treetools.TreeSymbols>` lists the glyphs for icons and lines.
On a terminal without UTF-8, the ASCII glyphs are drawn as they are,
and the light lines are drawn with the DEC special graphics character set.
Every other glyph is drawn with its replacement from :func:`set_ascii_fallbacks`, or as ``?``.
The defaults, ``+``, ``-`` and the light lines, are drawn correctly on every terminal.


Scrollable Widgets
==================
Scrollable widgets scroll content that does not fit on the screen, with the positioning keys and the mouse wheel.

:class:`ScrollBar` draws a scrollbar beside any box widget that supports the :ref:`scrolling API <scrollable-api>`.

ScrollBar Widget
----------------
The :class:`ScrollBar` widget draws a scrollbar on the right or left side of a widget when scrolling is required,
that is, when the widget does not fit in the rows it is given.
With ``visible=True`` the scrollbar is drawn even when no scrolling is required,
so the wrapped widget keeps the same width whatever its content.
With ``visible=False`` it is never drawn,
and the wrapped widget gets the full width and still scrolls by keys and wheel.
With ``end_markers``, such as ``(ScrollBar.Symbols.ARROW_TRIANGLE_UP, ScrollBar.Symbols.ARROW_TRIANGLE_DOWN)``,
the first and the last row of the scrollbar hold markers that scroll one step when clicked.
A marker whose end of the content is visible is drawn with ``marker_dim_attr``.
A press on the thumb grabs it without scrolling, and a drag then moves the thumb by the rows the pointer moves.
A press on the trough moves the top of the thumb to that row, as far as the trough allows, and grabs the thumb there.
``wheel_step`` sets the rows that a notch of the mouse wheel, or a click on an end marker, scrolls
for a widget that the scrollbar scrolls through ``set_scrollpos``, such as :class:`Scrollable`.
A :class:`ListBox` scrolls itself on the wheel.
``attr`` and ``thumb_attr`` set the display attributes of the bar and the thumb,
and ``focus_attr`` and ``thumb_focus_attr`` replace them when the scrollbar is rendered in focus.
The widget reports BOX sizing.
It reports FLOW as well around a :class:`ListBox` with :attr:`ListBox.flow` set
or a :class:`Scrollable` with :attr:`Scrollable.flow` set, even when that widget is wrapped in a decoration such as
:class:`AttrMap`.
The wrapped widget must support BOX.
Around a :class:`ListBox` or a :class:`Scrollable`, the scrollbar also accepts a flow size.
It then takes the rows of the content, draws no scrollbar with ``visible=None``,
and fills the scrollbar with the thumb with ``visible=True``.
Widgets of other types should be wrapped so that they support BOX sizing.

* :class:`Scrollable` makes any flow or fixed widget support the scrolling API.
* :class:`ListBox` can be used with :class:`ScrollBar` directly,
  with a list walker that :ref:`can be measured <listbox-measuring>`.
  All input outside the scrollbar, and the mouse wheel over it, are handled by the :class:`ListBox` and its widgets.
  By default a click or drag on the scrollbar does nothing.
  With ``scroll_by_focus=True``, a click or drag on the scrollbar scrolls the :class:`ListBox` by moving its focus
  to the widget at the top of the new view (at the end of the list the view may shift to fill the rows).
  The focus stays when the view does.
  ``scroll_by_focus`` is off by default, because this focus change does not pass through the input methods of the
  :class:`ListBox`.
* :class:`ScrollBar` and :class:`Scrollable` always accept the input focus.
  With ``delegate_selectable=True`` they accept it only when the wrapped widget is selectable,
  so a container moves the focus past a :class:`ListBox` created with ``focus_when_empty=False`` while it is empty.
  ``delegate_selectable`` is off by default, because a wrapped widget that is not selectable then cannot be scrolled by
  keys.

The positioning keys and the mouse wheel scroll the view when the wrapped widget does not handle them.
Scrolling is done line by line.

HorizontalScrollBar Widget
--------------------------
The :class:`HorizontalScrollBar` widget draws a scrollbar row under its wrapped widget,
or over it with ``side="top"``, for a widget that scrolls its columns sideways.
``visible`` works as for :class:`ScrollBar`, and so do ``end_markers``, the display attributes and
``delegate_selectable``.
Its symbols are in ``HorizontalScrollBar.Symbols``.
A press on the thumb grabs it, a press on the trough moves the thumb there,
and a click on an end marker acts as one notch of the horizontal mouse wheel for the wrapped widget.
:class:`Table` builds one itself with ``overflow_scrollbar=``, see :ref:`Table Widgets <table-widgets>`.

The wrapped widget supports the horizontal scroll protocol, :class:`~urwid.widget.scrollable.SupportsHorizontalScroll`:

* ``cols_max(size, focus=False)`` returns the content columns in total.
* ``hscroll_viewport(size, focus=False)`` returns the screen column at which the scrolling part starts, and its width.
* ``get_hscrollpos(size, focus=False)`` returns the first content column shown.
* ``set_hscrollpos(size, position, focus=False)`` is optional and scrolls to a position.
  The widget may move it to a position it can show.
  The thumb and the trough take clicks and drags only when the widget has this method.

*size* is the size the bar gives the widget, a flow or a box size.
Each method answers from it and from the current state of the widget,
so the bar is correct before the first render and right after a resize.
The widget may sit inside :class:`AttrMap` decorations, which keep its size and its columns.
Any other decoration, such as :class:`Padding` or :class:`LineBox`, goes outside the bar.

A :class:`Table` supports the protocol with ``overflow_markers=None``,
or with ``overflow="hide"``, where it does not scroll.
While the columns scroll with markers configured, its protocol methods raise :exc:`TableError`.
So a table wrapped from outside needs ``overflow_markers=None``,
and ``overflow_scrollbar=False`` so that it draws no second bar::

    table = urwid.Table(columns, rows, overflow="scroll", overflow_markers=None)
    widget = urwid.HorizontalScrollBar(table, side="top")

.. _scrollable-widget:

Scrollable Widget
-----------------
The :class:`Scrollable` widget makes any flow or fixed widget support the scrolling API.
It renders the wrapped widget at its full size and shows the part that fits in the view.

The positioning keys and the mouse wheel scroll the view when the wrapped widget does not handle them.
A positioning key that would not move the view, such as :kbd:`Down` with the last row in view
or any of them while the whole content fits, is returned unhandled,
so that a container such as :class:`Pile` moves the focus to the next widget, as it does around a :class:`ListBox`.

A :class:`Scrollable` around a flow widget also accepts a flow size, and then shows all the rows of the wrapped widget.
By default it reports BOX sizing only, so containers lay it out as a box widget.
With ``flow=True`` it reports FLOW as well, and a :class:`ScrollBar` around it does too.
For a text that a container shows in full when the screen has room, and scrolls when it does not,
use ``ScrollBar(Scrollable(Text(...), flow=True))``.
As a ``'pack'`` item of a :class:`Pile` it takes the rows of the text,
and as a weighted item it takes the rows left over and scrolls the text in them.
While it has the focus it takes the scrolling keys, even when the whole text is shown,
so :kbd:`Up` and :kbd:`Down` do not move the focus of the container past it.
``flow=True`` needs a flow widget, because a fixed widget has no rows for a given number of columns.

A fixed widget wider than the view, such as a :class:`BigText`, also scrolls sideways.
:kbd:`Left` and :kbd:`Right` that the wrapped widget leaves unhandled scroll by a column,
and are returned at the end of the content, so that a :class:`Columns` moves the focus instead.
A notch of the horizontal mouse wheel, or of the vertical wheel with :kbd:`Shift`, scrolls by a column too.
Not every terminal passes :kbd:`Shift` with the wheel on to the application.
xterm and the Linux console do not.
When the cursor of the wrapped widget moves, or the view changes size, the cursor is scrolled into view in both directions.
:class:`Scrollable` supports :class:`~urwid.widget.scrollable.SupportsHorizontalScroll`,
so ``HorizontalScrollBar(Scrollable(BigText(...)))`` draws a bar under it.
``ScrollBar(HorizontalScrollBar(Scrollable(...)))`` scrolls both ways.
The vertical bar spans only the scrolled rows, and the cell beside the horizontal bar row is left blank.
With ``visible=None`` each bar is drawn when the content overflows the room the other bar leaves.
A flow widget is rendered at the width of the view, so it never scrolls sideways.
With ``natural_width=True`` it is rendered at the width its ``pack(())`` reports, at least the view width,
so a :class:`Text` or an :class:`Edit` keeps its long lines and scrolls them sideways instead of wrapping them.
A flow widget that has no ``pack(())`` then raises :exc:`~urwid.widget.scrollable.ScrollableError`.
This includes a :class:`Pile` or a :class:`Columns` of :class:`Edit` widgets,
because an :class:`Edit` is a flow widget only and the container cannot measure it with ``pack(())``.
:meth:`Edit.pack` leaves a column for the cursor after the text, so the cursor at the end of the text has a cell.
Right-aligned text gets no such column, because it would be on the left of the text.
While the placeholder is drawn, :meth:`Edit.pack` measures it as well.
:kbd:`Page Up` and :kbd:`Page Down` scroll the view by a page.
With ``page_keys="cursor"`` they move the cursor of a wrapped :class:`Edit` by a page instead, as a text editor does,
and the view moves with it, so the cursor keeps its row on the screen (see :attr:`Scrollable.page_keys`).

.. note::
    :class:`Scrollable` cannot tell whether the selectable part of the wrapped widget is visible
    when the wrapped widget draws no cursor.
    Keyboard input may therefore reach the wrapped selectable widget while that part is scrolled out of view.
    **Mouse input is not affected by this limitation**, because a mouse event carries its column and row.


Compared with the :class:`ListBox`,
:class:`Scrollable` handles fixed and flow widgets directly instead of using a list of small widgets.
Use a :class:`ListBox` to scroll between widgets, each of which may span several rows.

.. _scrollable-api:

Scrollable API
--------------
A box widget scrolled by :class:`ScrollBar` implements the positioning API below,
the :class:`~urwid.widget.scrollable.SupportsScroll` protocol.
It does not have to subclass a particular class.
A widget that tracks its position in items rather than in rows, as :class:`ListBox` does,
implements :class:`~urwid.widget.scrollable.SupportsRelativeScroll` instead:
``require_relative_scroll``, ``get_first_visible_pos`` and ``get_visible_amount``.

.. currentmodule:: Scrollable

.. py:method:: get_scrollpos(size=None, focus=False)

    Get the scrolling position.

    :param size: widget render size
    :type size: tuple[int, int]
    :param focus: widget is focused
    :type focus: bool
    :return: the index of the first visible row.
    :rtype: int

.. py:method:: set_scrollpos(position: SupportsInt)

    **Optional** method that sets the scrolling position.

    The method is called on a mouse wheel scroll if it is implemented and the widget did not handle the mouse event.
    A :class:`~urwid.ListBox` normally scrolls by moving its focus.
    If a subclass overrides :meth:`urwid.ListBox.set_scrollpos`, :class:`~urwid.ScrollBar` calls that override.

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
