.. _example-programs:

********************
  Example Programs
********************

.. currentmodule:: urwid

These example programs may be found in the `examples directory
<https://github.com/urwid/urwid/tree/master/examples>`_ of the Urwid repository.

tour.py
-------

Source: :doc:`code/tour`

.. image:: tour1.png
   :scale: 50%
.. image:: tour2.png
   :scale: 50%
.. image:: tour3.png
   :scale: 50%

Show how many of the standard widgets may be arranged
on the screen, including a DropDown with its list open


graph.py
--------

Source: :doc:`code/graph`

.. image:: graph2.png
   :scale: 50%

Demonstrate BarGraph widget and alarms used for animation


edit.py
-------

Source: :doc:`code/edit`

.. image:: edit1.png
   :scale: 50%
.. image:: edit2.png
   :scale: 50%
.. image:: edit3.png
   :scale: 50%
.. image:: edit4.png
   :scale: 50%

A file editor with syntax highlighting through the highlighter of Edit, Open and Save As dialogs built on
FileChooser that veto ``"accept"`` to stay open while the choice is checked, a question before Save As replaces a
file, and a classic menu bar of ActionMenu launchers whose Theme menu redraws the editor, highlighting included,
in any theme of ``urwid.display.themes``.
A mouse drag selects text and draws the selection; Cut and Copy put it on the terminal's clipboard,
on terminals that accept OSC 52 clipboard writes, and Delete removes it.
The text has the readline editing keys, and Insert switches to overwriting (``Edit.overwrite``),
with the cursor drawn as a block instead of a bar.
Help, Keys lists the keys with their descriptions, read from the command map of the text (``CommandMap.help_rows()``)
and labelled with ``urwid.key_label()``, in a dialog that scrolls when the terminal is short.


month_calendar.py
-----------------

Source: :doc:`code/month_calendar`

.. image:: month_calendar1.png
   :scale: 50%
.. image:: month_calendar2.png
   :scale: 50%

The current month as a Table of BigText dates, with the week numbers in a frozen first column, today and the past
days in their own colours, and a clock, a check box and an Exit button beside it.  On a terminal smaller than 78 by
20 the table scrolls.  The first weekday, the week numbers and the names follow the locale when ``babel`` is
installed.


less.py
-------

Source: :doc:`code/less`

.. image:: less1.png
   :scale: 50%
.. image:: less2.png
   :scale: 50%

A pager over a ``RecordListWalker`` that reads a text file in chunks as it is shown and keeps a bounded number of
lines, so even a huge file opens at once and paging through it uses little memory; a line number followed by ``g``
goes to that line, and a click on the scroll bar goes to that place in the file without reading up to it


ps.py
-----

Source: :doc:`code/ps`

The processes of the current user, read once with ``psutil`` when the program starts, in a ``Table`` over a
``RecordListWalker`` that builds a row only for the processes on screen; the arrow keys, the page keys, Home, End,
the mouse wheel and the scroll bar scroll, a click on a column label sorts by it, and ``q``, ``Q`` or Esc quit.
It is drawn in the dark Monokai theme, or the light one while the terminal reports light colors.
It runs on Linux, the BSDs, macOS and Windows.


browse.py
---------

Source: :doc:`code/browse`

.. image:: browse2.png
   :scale: 50%

A lazy directory browser with file selection, tree-view, custom widgets
and list walker


subproc.py
----------

Source: :doc:`code/subproc`

.. image:: subproc1.png
   :scale: 50%
.. image:: subproc2.png
   :scale: 50%

Monitor and display results from a subprocess


calc.py
-------

Source: :doc:`code/calc`

.. image:: calc3.png
   :scale: 50%
.. image:: calc4.png
   :scale: 50%
.. image:: calc5.png
   :scale: 50%
.. image:: calc6.png
   :scale: 50%

A calculator with a decimal and a programmer tab over one display of big
digits, which carries the number shown to the selected tab. It takes numeric
keypad input, and has a menu bar like the editor's, whose Theme menu redraws it
in any theme of ``urwid.display.themes``, and a help dialog. The calculator logic is plain Python, kept apart
from the user interface in the same file


notifications.py
----------------

Source: :doc:`code/notifications`

Messages of each severity in the footer of a window, each one dismissed after
five seconds, and a message that stays until it is dismissed


spinner.py
----------

Source: :doc:`code/spinner`

A spinner for every frame preset, started, stopped, stepped and sped up together


terminal_output.py
------------------

Source: :doc:`code/terminal_output`

A chart drawn with 256-color and true-color escape sequences, drawn again for each new size, with the earlier
charts in the scrollback


terminal_tcp.py
---------------

Source: :doc:`code/terminal_tcp`

A Terminal widget connected to a local TCP echo server instead of a program on a pseudo-terminal; it runs on
Windows too


terminal_ssh.py
---------------

Source: :doc:`code/terminal_ssh`

A shell on a remote host in a Terminal widget, over SSH with Paramiko; the example is a client and needs a host that
runs an SSH server, and it runs on Windows too


external_editor.py
------------------

Source: :doc:`code/external_editor`

Hand the terminal to an external editor and show the text written in it


inline_tasks.py
---------------

Source: :doc:`code/inline_tasks`

.. image:: inline_tasks1.png
   :scale: 50%
.. image:: inline_tasks2.png
   :scale: 50%

Tasks with progress bars drawn below the shell prompt in the terminal's normal buffer: the frame grows and shrinks
with its content, each finished task is printed above it into the terminal's history, a click on a task's skip button
finishes it, and the last frame stays on the terminal after the exit.
See :ref:`raw-screen-inline`.


normal_buffer.py
----------------

Source: :doc:`code/normal_buffer`

An application that fills the terminal, drawn in the normal buffer instead of the alternate screen, for checking by
hand a width change, the mouse on the frame's rows, a pause of the screen, a line printed above the frame, and the
suspend.
See :ref:`raw-screen-inline`.


thread_worker.py
----------------

Source: :doc:`code/thread_worker`

Run a slow computation on a worker thread and show its progress, its log and its result


palette_test.py
---------------

Source: :doc:`code/palette_test`

.. image:: palette_test2.png
   :scale: 50%

Show available colors in various screen modes


bigtext.py
----------

Source: :doc:`code/bigtext`

.. image:: bigtext2.png
   :scale: 50%
.. image:: bigtext3.png
   :scale: 50%

demonstrate the BigText widget

.. toctree::
   :hidden:

   code/tour
   code/graph
   code/edit
   code/month_calendar
   code/less
   code/ps
   code/browse
   code/subproc
   code/calc
   code/notifications
   code/spinner
   code/terminal_output
   code/terminal_tcp
   code/terminal_ssh
   code/external_editor
   code/inline_tasks
   code/normal_buffer
   code/thread_worker
   code/palette_test
   code/bigtext
