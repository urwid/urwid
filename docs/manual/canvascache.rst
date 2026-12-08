.. _canvas-cache:

****************
  Canvas Cache
****************

.. currentmodule:: urwid

Each time an Urwid application redraws the screen, typically only part of the screen needs to be updated.
A canvas cache stores visible, unchanged canvases,
so that not all of the visible widgets need to be rendered for each update.

The :class:`Widget` base class uses a metaclass to capture the canvas objects returned when :meth:`Widget.render`
is called, and returns them the next time :meth:`Widget.render` is called with the same parameters.
The :meth:`Widget._invalidate` method removes the cached canvases of the widget,
so that changes to the widget are visible the next time the screen is redrawn.

The metaclass does the same for the :meth:`Widget.rows` method of flow widgets.
If a canvas for that widget with the same parameters is cached,
the rows of that canvas are returned instead of calling the widget's own :meth:`Widget.rows` method.

Composite Canvases
==================

When container and decoration widgets are rendered, they collect the canvases
returned by their children and arrange them into a composite canvas. Composite
canvases are nested to form a tree with the topmost widget's :meth:`Widget.render`
method returning the root of the tree. That canvas is sent to the display
module to be rendered on the screen.

Composite canvases reference the content and layout of their children,
which reduces the number of copies needed to build them.
When a call to :meth:`Widget._invalidate` removes a canvas from the cache,
every canvas built from it, up to the topmost canvas, is removed from the cache as well,
so those widgets are rendered again on the next screen update.
This cascading removal happens only once per update, because the canvas is then no longer in the cache,
so a batch of changes to visible widgets is efficient.
This matters when the user's input arrives faster than the screen is updated.
Urwid handles all the pending input first and then updates the screen with the final result,
so the delay between the input and the screen does not keep growing.

Cache Lifetime
==============

The canvas cache holds weak references to the canvases, not the canvases themselves.
A canvas must have a strong reference somewhere else for the cache to work.
For this reason, Urwid's display modules store the topmost canvas that is currently displayed.
All canvases that are visible on the screen remain in the cache, and the others are garbage collected.

:meth:`Widget.cached_size` reads the size of a widget's canvas from the cache, without keeping a size of its own.
It is ``None`` whenever nothing holds a canvas of the widget; its documentation lists when that happens.
A handler of a key or a timer that reads it before changing anything gets the size the widget has on the screen.

Future Work
===========

An updating method that invalidates regions of the display without redrawing parent widgets would be more efficient
for the common case of a single change on the screen that does not affect the screen layout.
If you want to help with this or other display optimizations, open an issue on
`GitHub <https://github.com/urwid/urwid/issues>`_.
