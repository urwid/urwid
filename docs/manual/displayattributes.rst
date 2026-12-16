.. _display-attributes:

**********************
  Display Attributes
**********************

.. currentmodule:: urwid

Urwid supports a number of common display attributes in monochrome, 16-color,
88-color, 256-color, and 24-bit (true color) modes.

An application can support as many of these modes as it likes.
Command line arguments or other controls that switch modes let the interface stay usable on terminals with fewer
colors.

A palette set up with :class:`MainLoop`, or directly on your screen instance, can specify attributes for
16-color, monochrome and high color modes.
You can then switch between these modes with
:meth:`screen.set_terminal_properties() <display.raw.Screen.set_terminal_properties>`,
where ``screen`` is your screen instance or :attr:`MainLoop.screen`.
The same method turns on terminal hyperlinks with ``hyperlinks=True`` (see :ref:`hyperlinks`).

The raw display starts with the number of colors that ``TERM``, its terminfo entry and the environment give.
As it starts, it asks the terminal for its own capabilities (XTGETTCAP) and its version (XTVERSION).
A reply can raise the number of colors and turn on the underline styles, and the screen is then drawn again.
``RGB`` counts when it has no value, or a value that names the bits per component, such as ``8``.
xterm answers ``-1`` when it keeps colors in its palette.

The screen then asks once how the terminal stores a 24-bit background.
It does so after the terminal has reported that it switched to the alternate screen and has answered those queries,
and after a frame was drawn.
The screen sets a 24-bit background, asks for the rendition (DECRQSS), and writes the rendition of its last frame
again.
A terminal that keeps the 24-bit value draws 24-bit colors, and a terminal that keeps a 256-color palette entry draws
256 colors.
Any other answer is no evidence.
The number of colors is decided by the first of these that gives one:

#. The application, with :meth:`screen.set_terminal_properties() <display.raw.Screen.set_terminal_properties>` or by
   assigning ``screen.colors``.
#. ``NO_COLOR``, ``CLICOLOR=0``, ``FORCE_COLOR`` or ``CLICOLOR_FORCE`` in the environment.
#. The answer to the rendition question, which may also lower a number of colors that the guesses below gave.
#. The capability and version replies, which only raise the number.
   The version replies of Konsole, tmux and xterm.js (the VS Code terminal) mean 24-bit colors, which tmux converts
   for the terminal around it.
#. ``TERM`` and its terminfo entry, and on Windows 10 the console's version.

Variables that name a terminal, such as ``COLORTERM``, ``WT_SESSION`` or ``TERM_PROGRAM``, are not read.
A terminal or multiplexer started inside another one inherits them, and they then describe the wrong terminal.
A terminal that draws 24-bit colors and answers none of the queries gets 256 colors.
``FORCE_COLOR=3`` gives it 24-bit colors.

With those queries, the screen also asks for the terminal's default foreground and background colors (OSC 10 and
OSC 11).
:attr:`display.raw.Screen.terminal_default_colors` then holds them, and the :class:`Terminal` widget answers its
child's queries of the same colors with them.
Like the other queries, they are not sent on the Linux console, nor when the application set both the number of
colors and the underline styles.
Each color scheme report (see :ref:`color-scheme`) makes the screen ask for them, also in that case.

.. seealso::
   :meth:`register_palette() reference <BaseScreen.register_palette>`

.. _using-display-attributes:

Using Display Attributes
========================

Once you have defined a palette, you can use its display attribute names anywhere that expects a display attribute.
When no display attribute is defined, ``None`` is used as the default display attribute.

``None`` will typically be rendered with the terminal's default foreground and
background colors.

You can also specify an exact foreground and background using an
:class:`AttrSpec` instance instead of a display attribute name.
Every display urwid provides draws any :class:`AttrSpec`.
A color the display does not have is drawn as the nearest one it has, as :ref:`color-conversion` describes, so a
24-bit :class:`AttrSpec` can be used on any of them.
:ref:`attribute-resolution` describes how a name or an :class:`AttrSpec` becomes the colors on the screen.

.. _text-markup:

Text Markup
-----------

A :class:`Text` widget can specify which display attributes each part of the
text will use with the format defined in :class:`Text class reference <Text>`.
Some examples:

::

    Text("a simple string with default attribute")

The string and the space around it use the ``None`` default display attribute, which usually appears in the
terminal's default foreground and background.

::

    Text(('attr1', "a string in display attribute attr1"))

The string appears with the foreground and background specified in the display module's palette for ``'attr1'``.
The space around the text, before and after it, appears with the default display attribute.

::

    Text(["a simple string ", ('attr1', "ending with attr1")])

The first three words have the default display attribute and the last three words have
display attribute ``'attr1'``.

::

    Text([('attr1', "start in attr1 "), ('attr2', "end in attr2")])

The first three words have display attribute ``'attr1'`` and the last three words have
display attribute ``'attr2'``.

::

    Text(('attr1', ["nesting example ", ('attr2', "inside"), " outside"]))

When markup is nested, the inner attribute is placed over the outer one. Here ``"inside"``
has attribute ``'attr2'`` and all the rest of the text has attribute
``'attr1'``. A color that ``'attr2'`` leaves to ``'inherit'`` is taken from ``'attr1'``
(see :ref:`inherit-foreground-background`). :meth:`Text.get_text` returns such a run as
``LayeredAttr('attr2', 'attr1')``.


Assigning Display Attributes with AttrMap
-----------------------------------------

To assign a display attribute to a whole widget, or to change one or more display attributes to other display
attributes, wrap the widget in an :class:`AttrMap` widget.
:class:`Text` widgets have no way to specify a display attribute for the whitespace that alignment and wrapping
leave around the text, so :class:`AttrMap` is used for it.
Some examples:

::

    AttrMap(Text("hello"), 'attr1')

The whole :class:`Text` widget has display attribute ``'attr1'``, including the whitespace around the ``"hello"``
text.

::

    AttrMap(Text(('attr1', "hello")), 'attr2')

The ``"hello"`` text appears with display attribute ``'attr1'``, and all surrounding whitespace appears with
display attribute ``'attr2'``.

::

    AttrMap(Text([('attr1', "hello"), " world"]), {'attr1': 'attr2'})

The :class:`AttrMap` widget applies display attribute ``'attr2'`` to all parts of the :class:`Text` widget that
use ``'attr1'``.
As a result, the ``"hello"`` text appears with display attribute ``'attr2'``, and all other text and whitespace
appears in the default display attribute.

The attributes of the wrapped widget are placed over the attribute :class:`AttrMap` gives to
``None``, so a color they leave to ``'inherit'`` is taken from it:

::

    AttrMap(Pile([Text(('red_fg', "error")), Text("plain")]), 'panel_bg')

With ``('red_fg', 'dark red', 'inherit')`` and ``('panel_bg', 'inherit', 'dark blue')`` in the
palette, ``"error"`` is dark red and all other text and whitespace is in the default foreground,
everything on dark blue.


:class:`AttrMap` can also change display attributes differently when they are in focus.
This can be used to highlight the focused widget or widgets.
To do this, set the ``focus_map`` parameter when creating the :class:`AttrMap` widget.

.. _attribute-resolution:

From Attribute to Screen Colors
-------------------------------

Each row of a canvas is a list of runs of text, and each run has a display attribute.
The attribute is a palette name, an :class:`AttrSpec`, ``None``, or a :class:`LayeredAttr` that lists the
attributes of nested markup and of the :class:`AttrMap` widgets around the text.
A display draws a run in three steps:

#. It chooses one field of every palette entry for its number of colors.
   The raw display uses the 16-color field with 16 colors, the monochrome field with 1 color, and the high-color
   fields with 88, 256 and 24-bit colors (see :ref:`setting-a-palette`).
   The curses display uses the 16-color field when the terminal has color, and the monochrome field when it has not.
#. It starts from the ``None`` entry and places each attribute of the run over it, outermost first, as
   :ref:`inherit-foreground-background` describes.
   A name contributes the chosen field of its palette entry.
   An :class:`AttrSpec` in the markup contributes itself, whatever the number of colors.
#. It converts the result to the colors it draws, as :ref:`color-conversion` describes.

A name that is not in the palette is drawn in the terminal's default colors, without settings.
It also hides the attributes around it, the ``None`` entry included.
The screen logs such a name at the ``DEBUG`` level.
:meth:`BaseScreen.resolve_attr` performs the first two steps, for a custom display module.

The same attributes can be written as ANSI text without a screen, for output printed outside the interface, such as
a command-line mode of the same program:

* :func:`~urwid.display.attr_spec_to_sgr` writes the SGR sequence of one :class:`AttrSpec`,
  converted to the colors of a terminal.
* :func:`~urwid.display.markup_to_ansi` writes text markup,
  with the palette given as a mapping of names to :class:`AttrSpec`, or with the palette of a screen.
* :func:`~urwid.display.canvas_to_ansi` writes the rows of a rendered canvas as lines, with the palette of a screen.

Each takes the terminal as a :class:`~urwid.display.TerminalProperties`, which
:func:`~urwid.display.raw.detect_terminal_properties` reads from ``TERM`` and the environment by default.
To write text as a screen draws it, pass that screen's own ``terminal_properties``.
The raw, curses, web and WebSocket screens have one, which describes what the screen draws.
For the curses screen it is the closest a terminal comes to its color pairs.

::

    >>> import urwid
    >>> palette = {"error": urwid.AttrSpec("dark red,bold", "default")}
    >>> print(urwid.display.markup_to_ansi(["status: ", ("error", "failed")], palette=palette))  # doctest: +SKIP

:mod:`urwid.ansi_parser` and :class:`ANSIText` read such text back.


.. _setting-a-palette:

Setting a Palette
=================

The :class:`MainLoop` constructor takes a *palette* parameter that it passes
to the :meth:`register_palette() <BaseScreen.register_palette>` method of your display module.

A palette is a list of :ref:`display attribute <display-attributes>` names and foreground and background settings.
Display modules can run in monochrome, normal or high color modes, and a palette can set different foregrounds and
backgrounds for each mode.
For example:

::

    loop = MainLoop(widget, palette=[
        ('headings', 'white,underline', 'black', 'bold,underline'), # bold text in monochrome mode
        ('body_text', 'dark cyan', 'light gray'),
        ('buttons', 'yellow', 'dark green', 'standout'),
        ('section_text', 'body_text'), # alias to body_text
        ])

The length of an entry decides what its fields mean:

* ``(name, other_name)`` copies the entry ``other_name``, which is registered before it, earlier in the list or by an
  earlier call.
  The copy is taken at registration, so a later change to ``other_name`` does not change ``name``.
* ``(name, foreground, background)`` gives the 16-color colors.
  The other modes take their values from these fields, as the list below describes.
* ``(name, foreground, background, mono)`` adds the monochrome settings.
* ``(name, foreground, background, mono, foreground_high, background_high)`` adds the colors for 88, 256 and 24-bit
  colors.
  Either high-color field can be ``None``.

Any other length, a 5-tuple included, raises ``urwid.ScreenError``, and the entries before it stay registered.
The fields hold these values:

* ``name`` is any hashable value.
  ``None`` names the default attribute, which every screen registers when it is created.
  Text without an attribute is drawn in it, and every other attribute is placed over it.
* ``foreground`` is a color and settings separated by commas, such as ``'yellow,bold'``.
* ``background`` is a color without settings.
* ``mono`` is settings only, such as ``'bold,underline'``, because monochrome mode draws the terminal's default
  colors.
  A color in it raises ``urwid.AttrSpecError``.
  Without it, or with ``None``, the entry has no settings in monochrome mode.
  The settings in ``foreground`` are not copied to it.
* ``foreground_high`` and ``background_high`` take any color form, the high colors included.
  Without them, or with ``None``, ``foreground`` and ``background`` are used.
  When either of them names a palette entry above 15, such as ``'h100'``, 88-color mode uses the 16-color fields,
  because the numbers above 15 name different colors in the 88-color palette.

A value is a string, not an :class:`AttrSpec`.
An :class:`AttrSpec` is placed in text markup directly instead (see :ref:`attribute-resolution`).

The sections below describe the foreground and background settings.

.. _themes:

Themes
------

A theme gives a color to each of a fixed set of roles, such as ``"background"``, ``"panel"`` or ``"cyan"``
(see :data:`~urwid.display.theming.COLOR_ROLES`).
Each of the three surfaces has a text role of its own:
``"text"`` on ``"background"``, ``"panel_text"`` on ``"panel"`` and ``"selection_text"`` on ``"selection"``,
so a theme can draw dark text on a light panel over a dark background.
A palette entry can name roles in its high-color fields instead of colors, each written after an ``@``,
such as ``"@panel"`` or ``"@cyan,bold"``,
and :meth:`Theme.palette() <urwid.display.theming.Theme.palette>` replaces them with the colors of the theme.
No color starts with ``@``, so a role is never read as a color, and a color such as ``"yellow"`` stays that color
(see :data:`~urwid.display.theming.ROLE_PREFIX`).
The 16-color and monochrome fields are written out, as in any palette entry,
so one list of entries draws the program in every theme::

    from urwid.display.themes import monokai_dark

    palette = monokai_dark.THEME.palette([
        ('body', 'light gray', 'black', '', '@text', '@background'),
        ('status', 'black', 'dark green', 'standout', '@background,bold', '@green'),
    ])

A program that needs roles of its own, such as the request methods of an HTTP tool or the nicknames of a chat,
adds them with :meth:`Theme.extend() <urwid.display.theming.Theme.extend>`.
Each extra role takes the colors of a built-in role, unless the program gives it a color of its own,
so every theme draws the program::

    from urwid.display import theming

    theme = theming.load(name).extend({'hint': 'comment', 'alert': 'red'}, colors={'alert': '#ff5f5f'})
    palette = theme.palette([
        ('alert', 'light red', 'black', 'bold', '@alert,bold', '@background'),
    ])

Each theme is a module of its own in the namespace package ``urwid.display.themes``,
and ``import urwid`` loads none of them.
A program imports the theme it uses, or loads one by its module name with
:func:`~urwid.display.theming.load`, for example from a configuration file.
:func:`~urwid.display.theming.available` lists the names without importing any theme.

urwid ships these themes:

* ``catppuccin_mocha`` and ``catppuccin_latte``: the dark and the light flavor of the Catppuccin color scheme,
  with the code colors of its style guide.
* ``monokai_dark``: the colors of the Monokai color scheme by Wimer Hazenberg.
* ``monokai_light``: a light theme derived from it.
* ``linux``: the 16 basic colors only, such as the Linux console has.
  A theme without high colors puts the 16-color fields of each palette entry in its high-color fields,
  so the program draws with the terminal's own 16 colors on every terminal.

Another distribution adds a theme by installing a module, ``urwid/display/themes/<name>.py``,
with a :class:`~urwid.display.theming.Theme` named ``THEME``, and no ``__init__.py`` in that directory.
:func:`~urwid.display.theming.available` then lists it and :func:`~urwid.display.theming.load` loads it.
The distribution is installed where urwid is, such as the same virtual environment,
because the package directory of urwid is where the theme modules are looked for.

A theme also styles syntax tokens.
:data:`~urwid.display.theming.SYNTAX` maps the ``pygments`` token types to syntax roles,
such as ``"keyword"``, ``"string"`` or ``"function"`` (see :data:`~urwid.display.theming.SYNTAX_ROLES`).
A syntax role takes the colors of a color role, named in
:attr:`Theme.syntax_roles <urwid.display.theming.Theme.syntax_roles>`, unless the theme gives it colors of its own.
A syntax role that the theme gives neither colors nor a color role takes the color role of
:data:`~urwid.display.theming.DEFAULT_SYNTAX_ROLES`:
keywords, tags and preprocessor lines blue, strings green, constants and escapes orange, and the rest text.
So a theme of a program that shows no code gives the color roles only.
The Monokai and Catppuccin themes name the color roles of their own code colors.
A theme with its own code colors therefore changes the colors of those roles, not the token table.
A syntax role that takes the color of ``"text"``, such as ``"punctuation"`` in Monokai,
follows the surface the code is on, as a token styled ``"@text"`` does.
:meth:`Theme.syntax_palette() <urwid.display.theming.Theme.syntax_palette>` returns a palette entry
for each token type it styles, named by the ``pygments`` token type tuple, such as ``("Literal", "String")``,
and :class:`~urwid.display.theming.Highlighter` colors the text of an :class:`Edit` with a ``pygments`` lexer
in those entries::

    from pygments.lexers import PythonLexer
    from urwid.display import theming
    from urwid.display.themes import monokai_dark

    palette = [*monokai_dark.THEME.palette(entries), *monokai_dark.THEME.syntax_palette()]
    edit = urwid.Edit(multiline=True, highlighter=theming.Highlighter(PythonLexer(), monokai_dark.THEME))

A token type that the theme does not style takes the style of its nearest parent,
so every ``pygments`` token type is drawn in a style of the theme or as plain text.
The themes do not import ``pygments`` themselves.

.. _color-scheme:

Following the Terminal's Color Scheme
-------------------------------------

A terminal can tell whether its colors are dark or light, and report when they change, for example when the
desktop switches between a dark and a light style (DEC private mode 2031).
With ``color_scheme_reporting``, the raw display turns the mode on and asks for the current scheme as it starts.
Each report arrives in the input as ``('color scheme', 'dark')`` or ``('color scheme', 'light')``.
No widget handles it, so the application takes it in its :meth:`MainLoop.input_filter`,
for example to switch between a dark theme and a light one::

    import urwid
    from urwid.display.themes import monokai_dark, monokai_light

    ENTRIES = [
        ('body', 'light gray', 'black', '', '@text', '@background'),
        ('status', 'black', 'dark green', 'standout', '@background,bold', '@green'),
    ]
    PALETTES = {
        'dark': monokai_dark.THEME.palette(ENTRIES),
        'light': monokai_light.THEME.palette(ENTRIES),
    }
    screen = urwid.display.raw.Screen(color_scheme_reporting=None)

    def follow_color_scheme(keys, raw):
        for key in keys:
            match key:
                case ('color scheme', scheme):
                    screen.register_palette(PALETTES[scheme], replace=True)
        return [key for key in keys if key[:1] != ('color scheme',)]

    body = urwid.AttrMap(urwid.Filler(urwid.Text('Hello')), 'body')
    loop = urwid.MainLoop(body, PALETTES['dark'], screen=screen, input_filter=follow_color_scheme)

``None`` turns the mode on only once the terminal reported that it supports it, and ``True`` turns it on without
asking.
The mode stays off by default, because a report is an input item that code written for key names and mouse events
does not expect.
Each report also makes the screen ask for the terminal's default colors, see :ref:`display-attributes`.
The ps.py example program follows the color scheme this way.
The WebSocket display reports the browser's color scheme the same way with ``color_scheme_reporting=True``,
when the page connects and when the scheme changes; see :ref:`websocket-display`.
Of the terminals checked, kitty, VTE (GNOME Terminal) and tmux, when the terminal around it reports, support the mode;
xterm, Konsole, Alacritty and urxvt do not.

.. _foreground-background:

Foreground and Background Settings
==================================

.. list-table::
   :header-rows: 1
   :widths: 23 15 10 10 15

   * - Supported by Terminal
     - xterm / gnome-term
     - rxvt
     - linux console
     - others
   * - :ref:`16 standard foreground colors <16-standard-foreground>`
     - YES
     - YES
     - YES
     - very widely supported
   * - :ref:`8 standard background colors <8-standard-background>`
     - YES
     - YES
     - YES
     - very widely supported
   * - :ref:`default foreground/background <default-foreground-background>`
     - YES
     - YES
     - YES
     - widely supported
   * - :ref:`bold, underline, standout <bold-underline-standout>`
     - YES
     - YES
     - standout
     - widely supported
   * - :ref:`italics <bold-underline-standout>`
     - YES
     - YES
     - NO
     - widely supported
   * - :ref:`blink <bold-underline-standout>`
     - YES/NO
     - NO
     - NO
     - some support
   * - :ref:`strikethrough <bold-underline-standout>`
     - YES
     - NO
     - NO
     - some support
   * - :ref:`faint <bold-underline-standout>`
     - YES
     - NO
     - NO
     - some support
   * - :ref:`overline <bold-underline-standout>`
     - gnome-term only
     - NO
     - NO
     - Konsole, xterm.js, tmux
   * - :ref:`underline styles and color <underline-styles>`
     - gnome-term only
     - NO
     - NO
     - kitty, Konsole, VTE
   * - :ref:`"bright" background colors <bright-background>`
     - YES
     - urxvt
     -
     - some support
   * - :ref:`256-color foreground/background <256-foreground-background>`
     - YES
     -
     -
     - some support
   * - :ref:`88-color foreground/background <88-foreground-background>`
     - w/palette setting
     - urxvt
     -
     - limited support
   * - :ref:`RGB palette setting <rgb-palette-setting>`
     - YES
     -
     -
     - limited support


.. _16-standard-foreground:

16 Standard Foreground Colors
-----------------------------

* ``'black'``
* ``'dark red'``
* ``'dark green'``
* ``'brown'``
* ``'dark blue'``
* ``'dark magenta'``
* ``'dark cyan'``
* ``'light gray'``
* ``'dark gray'``
* ``'light red'``
* ``'light green'``
* ``'yellow'``
* ``'light blue'``
* ``'light magenta'``
* ``'light cyan'``
* ``'white'``

.. _8-standard-background:

8 Standard Background Colors
----------------------------

* ``'black'``
* ``'dark red'``
* ``'dark green'``
* ``'brown'``
* ``'dark blue'``
* ``'dark magenta'``
* ``'dark cyan'``
* ``'light gray'``

.. _default-foreground-background:

Default Foreground and Background
---------------------------------

* ``'default'`` (or simply ``''``)

``'default'`` can be specified as a foreground or background to use a terminal's default color.
For terminals with transparent backgrounds, ``'default'`` is the only way to show the transparent background.
There is no way to tell what the default colors are, so use the default foreground and background together, not
with other colors, to keep good contrast.

.. _inherit-foreground-background:

Inherited Foreground and Background
-----------------------------------

* ``'inherit'``

``'inherit'`` can be specified as a foreground or background color, also with settings such as
``'inherit,bold'``, to take that color from the enclosing display attribute.
The enclosing attribute is the attribute of the outer markup, or the attribute that an :class:`AttrMap` around the
widget gives to ``None``.
With nothing enclosing it, the color comes from the ``None`` palette entry.
So registering ``(None, 'default', 'dark magenta')`` gives every attribute with an ``'inherit'`` background a dark
magenta background.
A color is resolved separately for each run of text, so the text after a run with its own background shows the
enclosing background again.

This lets a few foreground-only and background-only palette entries replace an entry for every
combination of them. To highlight the focused row of a list whose text uses many foreground
colors, give those entries an ``'inherit'`` background and wrap each row:

::

    palette = [
        ('method', 'light green', 'inherit'),
        ('size', 'brown', 'inherit'),
        ('focus_bg', 'inherit', 'dark blue'),
    ]
    row = AttrMap(Columns([Text(('method', "GET")), Text(('size', "1k"))]), None, focus_map='focus_bg')

When an attribute inherits a color, a setting (``'bold'``, ``'underline'``, ...) that it does not mention is taken
from the enclosing attribute.
``'no-'`` turns such a setting off.
For example, with ``('plain', 'inherit,no-bold', 'inherit')`` inside a bold attribute, the text is not bold.
An attribute that sets both colors, including ``'default'`` and ``''``, hides the enclosing attribute completely,
settings included.
Attributes are combined from the outermost inward, so each one keeps what all of the attributes around it set.
:class:`ANSIText` turns an SGR reset such as ``ESC[24m`` into ``'no-underline'``, so the reset also applies to the
enclosing attribute.
It keeps bold apart from the color.
For example, ``ESC[1;31m`` is ``'dark red,bold'``, which the raw display draws in light red where the terminal
shows bold text in bright colors.

A change to a palette entry shows on the next :meth:`MainLoop.draw_screen`, and neither the widgets nor the screen
have to be redrawn for it.
The raw and web displays compare each drawn row by its resolved colors and write again only the rows whose colors
changed.
The curses display writes every row on each draw.

To switch to another theme, ``screen.register_palette(theme, replace=True)`` registers the new
entries and removes the ones the theme does not name, keeping the screen's ``None`` entry unless
the theme sets it. :attr:`BaseScreen.palette` is a read-only view of the registered entries.

:meth:`AttrSpec.layered_over` combines two specifications.
Canvases record the enclosing attributes as a :class:`LayeredAttr`.
A custom display module turns any canvas attribute into an :class:`AttrSpec` with :meth:`BaseScreen.resolve_attr`
instead of reading the palette itself.
An :class:`AttrMap` can replace a :class:`LayeredAttr` as a whole by using it as a key.

Code written for earlier releases sees these differences, also with palettes that never use
``'inherit'``:

* Nested markup and attributes inside an :class:`AttrMap` appear as :class:`LayeredAttr` in
  :meth:`Text.get_text` and in canvas content, where they used to be the innermost name.
* A display module that reads ``self._palette`` itself shows layered attributes in default colors.
  It has to call :meth:`BaseScreen.resolve_attr` instead.
* An attribute an :class:`AttrMap` maps to ``None`` shows the map's ``None`` attribute.
* :meth:`AttrSpec.copy_modified` without ``colors`` keeps the 88-color or true-color mode of the
  specification, and uses 256 colors otherwise, instead of the fewest colors it needs.
  A color it is not given keeps its kind and number.
* :meth:`AttrSpec.layered_over` without ``colors``, and :meth:`BaseScreen.resolve_attr` at every index but 2, keep
  the kind of each color for layers of different color modes, where they used to convert every color to the larger
  mode.
* ``repr()`` of a true color :class:`AttrSpec` names ``colors=16777216``.
* :class:`ANSIText`, :class:`Terminal` and :class:`TerminalOutput` keep a palette entry beside a 24-bit color as an
  entry.

.. _bold-underline-standout:

Bold, Underline, Standout
-------------------------

* ``'bold'``
* ``'underline'``
* ``'standout'``
* ``'blink'``
* ``'italics'``
* ``'strikethrough'``
* ``'faint'``
* ``'overline'``

These settings can be added to foreground colors with commas, for example
``'light gray,underline,bold,strikethrough'``.
``'no-'`` in front of one turns it off over an enclosing attribute (see :ref:`inherit-foreground-background`).

In monochrome mode, combinations of these are the only values that can be used.

Many terminals turn foreground colors into their bright versions when bold is used.
For example, ``'dark blue,bold'`` might look the same as ``'light blue'``.
Some terminals also display bright colors in a bold font even when bold is not specified.
To prevent this, try setting ``bright_is_bold=False`` with :meth:`display.raw.Screen.set_terminal_properties`,
but not every terminal supports it.

``'standout'`` is usually displayed as the foreground and background colors reversed.

``'overline'`` draws a line above the text (SGR 53).
The curses display has no attribute for it and draws the text without the line.

.. _underline-styles:

Underline Styles and Color
--------------------------

* ``'double underline'``
* ``'curly underline'``
* ``'dotted underline'``
* ``'dashed underline'``

Each of these settings is an underline in that style, used in place of ``'underline'``, for example
``'yellow,curly underline'``.
``'no-underline'`` turns any of them off.

The underline has a color of its own, given to :class:`AttrSpec` as ``underline_color`` in any form that a
background color takes.
``'default'`` draws it in the text color.
Without an underline color, the color of the enclosing attribute is taken::

    AttrSpec("default,curly underline", "default", underline_color="light red")

The raw display draws the styles and the color where the terminal supports them.
Elsewhere it draws a single underline in the text color.
It finds the support in the terminal's terminfo entry (``Smulx`` or ``Setulc``), or in the terminal's replies to its
capability and version queries.
The version replies of VTE, Konsole, iTerm2, WezTerm, Ghostty, foot, mintty, Rio and xterm.js (the VS Code
terminal) are known.
It does not read the variables that name these terminals, such as ``VTE_VERSION``,
because a terminal started from inside another one inherits them.
``underline_styles`` given to :class:`display.raw.Screen` or :meth:`display.raw.Screen.set_terminal_properties`
turns them on or off.
The web displays draw them as the text decoration's style and color.
The curses display draws a single underline.

.. _hyperlinks:

Hyperlinks
----------

Text can be drawn as a terminal hyperlink (OSC 8), which the user opens by clicking it.
A link is not part of a palette entry.
It belongs to a run of text, so it is an :class:`AttrSpec` with the ``hyperlink`` keyword.
Its colors default to ``'inherit'``, so it can be placed inside any other display attribute:

::

    Text([("bold", (AttrSpec(hyperlink="https://urwid.org"), "urwid"))])

The text keeps the colors and settings of ``"bold"`` and gains the link.
An attribute without a link takes the link of the attribute around it, and :data:`NO_HYPERLINK` turns it off.
For example, ``AttrSpec(hyperlink=NO_HYPERLINK)`` inside a link is drawn unlinked.
:class:`Hyperlink` also takes an ``id``, which makes the terminal highlight several separate runs as one link.
A string given as ``hyperlink`` is the URI of a link without an id.
Here both runs share one id, so the terminal highlights them together as one link:

::

    manual = Hyperlink("https://urwid.org/manual/", id="manual")
    Text([(AttrSpec(hyperlink=manual), "the manual"), " and its ", (AttrSpec(hyperlink=manual), "index")])

The id holds no ``:`` or ``;``, and a link with an empty URI takes no id.
A URI or id outside printable ASCII is refused, so a link cannot write other escape sequences to the terminal.

:class:`ANSIText`, :class:`Terminal` and :class:`TerminalOutput` turn the OSC 8 sequences in their input into such
attributes.
SGR sequences, ``ESC[0m`` included, leave the link in place, as they do in a terminal.
An OSC 8 sequence urwid refuses ends the current link, so the text after it does not point at the previous target.

The raw display draws links only after
:meth:`screen.set_terminal_properties(hyperlinks=True) <display.raw.Screen.set_terminal_properties>`.
No terminal query for OSC 8 support exists, and a terminal without it may show the link sequences as text,
so an application turns links on when it knows its terminal supports them.
These terminals support OSC 8:

* VTE 0.50 and later (GNOME Terminal, Tilix and others)
* iTerm2 3.1 and later
* kitty 0.19 and later
* WezTerm
* foot 1.7 and later
* Alacritty 0.11 and later
* Windows Terminal 1.4 and later
* Konsole, when turned on in its settings
* Ghostty
* mintty 2.9.7 and later
* the VS Code terminal 1.72 and later
* tmux 3.4 and later, with ``set -as terminal-features "*:hyperlinks"``

GNU screen does not support it.

The curses and LCD displays draw linked text without the link.
The HTML screenshot and web displays turn a link into an ``<a>`` element when its scheme is
``http``, ``https``, ``mailto``, ``sftp`` or ``file``, and draw any other link as plain text,
since a scheme such as ``javascript`` would run script in the page.

An application can also write OSC 8 bytes itself, in a canvas run with the ``"U"`` character set.
The raw display writes such a run unchanged.
The link it opens belongs to the application, which also closes it.
urwid's own links wrap only the runs whose attribute has a link, and the next such run after a ``"U"`` run
opens its link again.

.. _bright-background:

"Bright" Background Colors
--------------------------

.. warning::
   Terminal support for bright background colors is inconsistent, so avoid them where possible.
   In a high-color mode, try the high-color versions ``'h8'``, ``'h9'``, ``'h10'``, ..., ``'h15'`` instead.

* ``'dark gray'``
* ``'light red'``
* ``'light green'``
* ``'yellow'``
* ``'light blue'``
* ``'light magenta'``
* ``'light cyan'``
* ``'white'``


.. _24-bit-foreground-background:

24-Bit Foreground and Background Colors
------------------------------------------

In 24-bit color mode, any hex color code of the form #rrggbb can be used to specify a precise RGB value for
foreground and background colors.
Support for 24-bit color mode varies widely among terminal programs.
Terminal multiplexers such as tmux and screen can also break 24-bit color mode unless they are configured for it.

In 24-bit mode, ``'h0'`` to ``'h255'`` are entries of the 256-color palette, kept as entries.
The raw display writes ``38;5;n`` for them, so a terminal whose theme redefines an entry draws the redefined color.
A cube or gray shortcut such as ``'#f00'`` or ``'g50'`` is a 24-bit color in this mode.

.. seealso::
   The palette_test.py_ example program

.. _palette_test.py: https://github.com/urwid/urwid/blob/master/examples/palette_test.py

.. _color-conversion:

Colors the Display Does Not Have
--------------------------------

An :class:`AttrSpec` keeps the kind of each of its colors, the foreground, the background and the underline color:
a basic color, an entry of the 88- or the 256-color palette, or a 24-bit color.
One specification may hold several kinds, such as a palette entry beside a 24-bit background, and combining display
attributes (see :ref:`inherit-foreground-background`) keeps each color's kind.
An 88-color entry above 15 that is combined with a color of another mode becomes its RGB value.

Each display converts the colors once, as it draws them:

* A display without colors draws the default colors.
* The basic colors, and the palette entries 0 to 15, which the terminal theme defines, keep their number wherever the
  display has them.
  The curses display, which draws 8 colors, draws 8 to 15 as 0 to 7.
* A palette entry above 15 that the display has is kept.
  An 88-color entry on a display of 256 or 24-bit colors is drawn as its own color: the nearest 256-color entry, or
  its RGB value.
* Any other color is drawn as the nearest color the display has, by the distance of the red, green and blue values:
  among the basic colors on a display of 16 colors, among the first 8 on curses, and among the entries above 15 of the
  palette of an 88- or 256-color display.
* The web and HTML displays draw every color as it is.

The settings and the hyperlink are never changed.

.. _high-colors:

.. _256-foreground-background:

256-Color Foreground and Background Colors
------------------------------------------

In 256-color mode you have the 16 basic colors, a 6 * 6 * 6 color cube and a gray
scale with 24 entries (white and black not included).

The color cube is weighted towards the brighter colors, with RGB points at ``0``,
``0x5f``, ``0x87``, ``0xaf``, ``0xd7`` and ``0xff``.
The hex characters ``'0'``, ``'6'``, ``'8'``, ``'a'``, ``'d'`` and
``'f'`` are used as short forms for these values.

High colors may be specified by their index ``'h0'``, ..., ``'h255'`` or with the
shortcuts for the color cube ``'#000'``, ``'#006'``, ``'#008'``, ..., ``'#fff'`` or
gray scale entries ``'g0'`` (black from color cube), ``'g3'``, ``'g7'``, ...
``'g100'`` (white from color cube).
A 24-bit color ``'#rrggbb'`` is the entry above 15 nearest to it, by the distance of its red, green and blue
values.

.. seealso::
   The palette_test.py_ example program

.. _88-foreground-background:

88-Color Foreground and Background Colors
-----------------------------------------

In 88-color mode you have the 16 basic colors, a 4 * 4 * 4 color cube and a gray
scale with 8 entries (white and black not included).

The color cube is weighted towards the brighter colors, with RGB points at ``0``,
``0x8b``, ``0xcd``, and ``0xff``. The hex characters ``'0'``, ``'8'``, ``'c'``
and ``'f'`` are used as short forms for these values.

High colors may be specified by their index ``'h0'``, ..., ``'h87'`` or with the
shortcuts for the color cube ``'#000'``, ``'#008'``, ``'#00c'``, ..., ``'#fff'`` or
gray scale entries ``'g0'`` (black from color cube), ``'g18'``, ``'g36'``, ...
``'g100'`` (white from color cube).
A 24-bit color ``'#rrggbb'`` is the entry above 15 nearest to it, by the distance of its red, green and blue
values.

.. seealso::
   The palette_test.py_ example program


.. _rgb-palette-setting:

RGB Palette Setting
-------------------

A few terminals can customize the terminal palette's RGB values with
:meth:`display.raw.Screen.modify_terminal_palette`.
There is no automatic way to tell whether a user's terminal supports this, so an application should not rely on it.

Most terminals take the xterm OSC 4 sequence, which is sent once per 16 entries, since some terminals drop a long
sequence whole.
On the Linux console (``TERM=linux`` and its variants), the console's own sequence is used instead.
It covers only the 16 basic colors, so entries 16-255 are skipped there.
Check which terminal is in use (``Screen.term``) before relying on a modified palette.
The modified entries are reset to the terminal's default when the screen stops.
The Linux console resets all 16 entries, and fbterm, which has no reset sequence, keeps them.

:meth:`display.raw.Screen.reset_default_terminal_palette` is used to
reset the palette in the ``palette_test.py`` example program when switching modes.


Recommended Combinations
========================

Neutral Backgrounds
-------------------

.. image:: safe_combinations1.png
   :scale: 50%
   :alt: Screenshot of safe_combinations.py.
         Each recommended foreground color is written as its own name on the neutral backgrounds black, light gray,
         dark blue and dark cyan.
         The BG_FGS list in safe_combinations.py names every combination shown.

Choose fairly neutral colors with medium contrast for most of your application.
Use one background as the default for text, another for edit boxes and a third for selected edit boxes.

Foreground colors shown here in bold text appear as bold text on many terminals.
Bold fonts are often more difficult to read, so use those foreground colors sparingly.

Bright Backgrounds
------------------

.. image:: bright_combinations1.png
   :scale: 50%
   :alt: Screenshot of bright_combinations.py.
         Each recommended foreground color is written as its own name on the backgrounds dark red, dark green,
         brown and dark magenta.
         The BG_FGS list in bright_combinations.py names every combination shown.

Use bright colors to draw attention to small areas with important
information. They are good for buttons and selected widgets (other than
edit boxes).
