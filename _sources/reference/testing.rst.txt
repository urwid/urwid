Testing Helpers
===============

.. module:: urwid.testing

Rendering
---------

.. autofunction:: render_text

.. autofunction:: render_runs

.. autofunction:: attrs_for_text

.. autofunction:: resolve_attr

.. autofunction:: resolve_runs

Sizing checks
-------------

.. autofunction:: check_sizing

.. autofunction:: check_box_sizing

.. autofunction:: check_flow_sizing

.. autofunction:: check_fixed_sizing

Redraw checks
-------------

.. autofunction:: check_redraw

.. autofunction:: check_attribute_redraw

Leak checks
-----------

.. autofunction:: collect_and_count_alive

Input
-----

.. autofunction:: press

.. autofunction:: click

Harness screen
--------------

.. autoclass:: ScriptedScreen
   :members: last_text, get_cols_rows, draw_screen, get_input, hook_event_loop, unhook_event_loop

Virtual clock
-------------

.. autoclass:: VirtualClockEventLoop
   :members: now, advance, run_until_idle, run

.. autoclass:: VirtualClockAsyncioLoop
   :members: time, run_forever
