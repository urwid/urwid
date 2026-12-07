.. _text-layout:

***************
  Text Layout
***************

.. currentmodule:: urwid

Mapping a text string to screen coordinates within a widget is called text layout.
The :class:`Text` widget's default layout class aligns text to the left, center or right.
It can wrap text on space characters or at any location, or clip text that is off the edge, optionally inserting
an ellipsis character.

::

    Text("Showing some different alignment modes", align=...)

    align='left' (default)
    +----------------+   +------------------------+
    |Showing some    |   |Showing some different  |
    |different       |   |alignment modes         |
    |alignment modes |   +------------------------+
    +----------------+

    align='center'
    +----------------+   +------------------------+
    |  Showing some  |   | Showing some different |
    |    different   |   |     alignment modes    |
    | alignment modes|   +------------------------+
    +----------------+

    align='right'
    +----------------+   +------------------------+
    |    Showing some|   |  Showing some different|
    |       different|   |         alignment modes|
    | alignment modes|   +------------------------+
    +----------------+

::

    Text("Showing some different wrapping modes\nnewline", wrap=...)

    wrap='space' (default)
    +----------------+   +------------------------+
    |Showing some    |   |Showing some different  |
    |different       |   |wrapping modes          |
    |wrapping modes  |   |newline                 |
    |newline         |   +------------------------+
    +----------------+

    wrap='any'
    +----------------+   +------------------------+
    |Showing some dif|   |Showing some different w|
    |ferent wrapping |   |rapping modes           |
    |modes           |   |newline                 |
    |newline         |   +------------------------+
    +----------------+

    wrap='clip'
    +----------------+   +------------------------+
    |Showing some dif|   |Showing some different w|
    |newline         |   |newline                 |
    +----------------+   +------------------------+

    wrap='ellipsis'
    +----------------+   +------------------------+
    |Showing some di…|   |Showing some different …|
    |newline         |   |newline                 |
    +----------------+   +------------------------+

If the default layout is enough for your application, the rest of this section can be skipped.

.. seealso::
   :class:`Text widget reference <Text>`


.. _character-widths:

Character Widths
================

A layout counts screen columns, not characters.
Urwid measures the columns of each character with the wcwidth_ library:

* Most characters take one column.
* East Asian wide characters and most emoji take two columns.
* Combining marks, zero-width characters such as U+200B ZERO WIDTH SPACE, and control characters take no columns.

A grapheme cluster, such as a letter with its combining marks or an emoji sequence joined with
U+200D ZERO WIDTH JOINER, is measured as one unit.
The layout never breaks a line inside a cluster, and the cursor of an :class:`Edit` widget steps over it in one move.

``urwid.calc_width(text, start, end)`` returns the columns of ``text[start:end]``.
``urwid.calc_text_pos(text, start, end, pref_col)`` returns the offset of the last cluster boundary at or before
column ``pref_col``, counted from ``start``, together with the column of that offset.
A custom layout uses both to fit text into a line:

>>> import urwid
>>> urwid.calc_width("漢字", 0, 2)
4
>>> urwid.calc_width("e\u0301", 0, 2)
1
>>> urwid.calc_text_pos("漢字abc", 0, 5, 3)
(1, 2)

Column 3 falls inside the second wide character, so the position stops before it, at column 2.
Byte strings are measured by the rules of the encoding, as :ref:`text-encodings` describes.

.. _wcwidth: https://pypi.org/project/wcwidth/

Tab Characters
==============

:class:`StandardTextLayout` moves a tab character to the next tab stop, as a word processor does.
Tab stops count rendered screen columns from the start of each displayed line, so a wide character counts
as two columns. The explicit ``tab_stops`` come first, then stops repeat every ``tab_stop_every`` columns
(8 by default). With ``tab_stop_every=0`` a tab past the last explicit stop takes no columns::

    layout = urwid.StandardTextLayout(tab_stops=(12, 20), tab_stop_every=4)
    text = urwid.Text("name\tvalue\tcomment", layout=layout)

A tab stays one character of the text, so the cursor of an :class:`Edit` widget steps over it in one move.
A tab that would reach past the line end is cut there, and in the ``space`` wrap mode a tab is a break
opportunity, like a space.

With the layout above, the text is rendered like this::

    name        value   comment
    0----5---10---15---20---25

Custom Text Layouts
===================

A :class:`Text` widget created without a ``layout`` argument uses the shared
:class:`StandardTextLayout` instance ``urwid.text_layout.default_layout``.
A :class:`Text` widget uses a different layout when one is passed as ``layout``.
To change the default, replace ``urwid.text_layout.default_layout`` before the widgets are created.
:attr:`Text.layout` is read-only and returns the layout of one widget.

A custom text layout class should extend the
:class:`TextLayout` base class and return text layout
structures from its ``layout()`` method.
:class:`Text` also asks the layout whether it supports an alignment and a wrap mode,
through ``supports_align_mode()`` and ``supports_wrap_mode()``.
The base class accepts every mode, so a layout that does not support one overrides them.

.. seealso::
   :class:`TextLayout reference <TextLayout>`


Text Layout Structures
======================

::

    "This is how a string of text might be displayed"
    0----5---10---15---20---25---30---35---40---45--

    0----5---10---15---+   right_aligned_text_layout = [
    |     This is how a|     [(5, None), (13, 0, 13), (0, 13)],
    |    string of text|     [(4, None), (14, 14, 28), (0, 28)],
    |might be displayed|     [(18, 29, 47), (0, 47)]
    +------------------+   ]

The mapping from a text string to where that text will be displayed in the
widget is expressed as a text layout structure.

Text layout structures are used both for rendering :class:`Text`
widgets and for mapping ``(x, y)`` positions within a widget back to the
corresponding offsets in the text. The latter is used when moving the cursor in
:class:`Edit` widgets up and down or by clicking with the mouse.

A text layout structure is a list of one or more line layouts. Each line layout
corresponds to a row of text in the widget, starting from its top.

A line layout is a list of zero or more of the following tuples, each describing text to be displayed from left
to right:

A. (*column width*, *starting text offset*, *ending text offset*)
B. (*column width of space characters to insert*, *text offset* or ``None``)
C. (*column width*, *text offset*, *new text to insert*)

Tuple A displays a segment of text from the :class:`Text` widget.
Column width is explicitly specified because some characters within the text
may be zero width or double width.

Tuple B inserts any number of space characters.
When those characters correspond to an offset within the text, the tuple can give that offset.
:class:`StandardTextLayout` ends a line with a tuple B of width 0
that records the text offset where the line ends,
so that a cursor after the last character of the line maps back to the text.
A line that wraps inside a word or at a tab has no such tuple, because the next line starts at that offset.

Tuple C inserts arbitrary text.
It can be used to hyphenate split words, or for any other effect that A and B do not cover.
:class:`StandardTextLayout` uses it for the ellipsis of the ``ellipsis`` wrap mode and for tab characters, which
it displays as spaces up to the next tab stop.
The inserted text is given as bytes in the display encoding, such as ``b'\xe2\x80\xa6'`` for the ellipsis.

.. seealso::
   :class:`TextLayout reference <TextLayout>`,
   :class:`StandardTextLayout reference <StandardTextLayout>`

.. _layout-to-canvas:

From Layout to Canvas
=====================

:meth:`Text.render` draws the widget in these steps:

#. :meth:`Text.get_text` gives the text and its attribute runs.
#. The width is the ``maxcol`` of the size, or the width :meth:`Text.pack` gives when the widget is rendered as a
   fixed widget.
#. :meth:`Text.get_line_translation` returns the text layout structure for that width.
   It calls the layout's ``layout()`` method with the widget's alignment and wrap mode.
   The widget keeps the result until its text, alignment, wrap mode or layout changes, or another width is asked for.
#. ``urwid.canvas.apply_text_layout`` builds a :class:`TextCanvas` with one row per line layout.

The canvas row is built from the line layout this way:

* The line is first cut to the width.
* Tuple A copies the text, encoded for the display, with the attributes of that range of the text.
  Control characters that the layout measured as zero columns are left out.
* Tuple B draws spaces in the attribute of the text at its offset.
  With an offset of ``None`` or ``0`` it draws them in the default attribute.
* Tuple C draws its text in the attribute of the text at its offset.
* The rest of the row up to the width is filled with spaces in the default attribute.

>>> import urwid
>>> text = urwid.Text([("title", "Hi"), " there"])
>>> text.get_line_translation(5)
[[(2, 0, 2), (0, 2)], [(5, 3, 8), (0, 8)]]
>>> text.render((5,)).text
[b'Hi   ', b'there']

``urwid.LayoutSegment`` reads one tuple of a line layout into the fields ``sc`` (the column width), ``offs``,
``end`` and ``text``.
A field that the tuple does not have is ``None``.
It raises :exc:`ValueError` or :exc:`TypeError` for a tuple that is not one of the three forms, such as a tuple A
of width 0, so code that builds or reads line layouts can check them with it:

>>> seg = urwid.LayoutSegment((1, 13, b"\xe2\x80\xa6"))
>>> seg.sc, seg.offs, seg.end, seg.text
(1, 13, None, b'\xe2\x80\xa6')
