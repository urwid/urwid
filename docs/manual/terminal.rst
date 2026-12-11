.. _terminal-widgets:

********************
  Terminal Widgets
********************

.. currentmodule:: urwid

Terminal and TerminalOutput
===========================

The terminal widgets are box widgets that emulate a terminal.
:class:`Terminal` runs a child process and shows its output.
Its default conformance level is VT420, with behavior modeled on xterm.
It answers a device attributes query as a terminal with selective erase, horizontal scrolling, ANSI color and
rectangular editing.
DECSCL selects the VT100, VT200, VT300 or VT420 level. RIS and DECSTR keep the selected level.
Left and right margins, the rectangular checksum report (DECRQCRA) and tertiary device attributes (DA3)
are available only at the VT420 level.
Rectangular editing commands DECFRA, DECERA, DECSERA, DECCRA, DECCARA, DECRARA and DECSACE,
and column editing commands DECIC, DECDC, DECBI and DECFI, work at every level.

The child's output is read as UTF-8, or in urwid's encoding while the child has not selected UTF-8.
An encoding that switches character sets with escape sequences, such as ISO-2022-JP, cannot be read.
The parser takes those sequences as its own, as a terminal does.
Such output has to be converted before it reaches the widget.
For :class:`Terminal`, a program such as luit converts it.
For :class:`TerminalOutput`, the application decodes it and writes ``str``.

It differs from xterm, or adds to it, in these points:

* VT52 mode, 132 columns, the status line and printing are not implemented,
  and replies use 7-bit controls only.
* The child is given the terminal type of the ``term`` keyword as ``TERM``,
  ``linux`` by default.


Linux Console Behavior
----------------------

With ``term="linux"``, the widget uses the following Linux console conventions:

* Shift+Tab is sent as ``ESC Tab``.
  F1 to F5 are sent as ``CSI [ A`` to ``CSI [ E`` while cursor key mode (DECCKM) is reset.
* G1 starts as DEC Special Graphics.
* SGR 11 and 12 select the IBM PC character set (CP437) and display control mode.
  SGR 10 ends both, and ``CSI 3 h`` turns display control mode on.
  In that mode NUL, BS, LF, FF, CR, SO, SI and ESC are still executed, and the other C0 controls and DEL are
  drawn.
  Inside an escape sequence, a control acts as it does with the mode off.
* SO turns display control mode on and SI turns it off.
  SO, SI, DECRC and SCORC all end the IBM PC character set of SGR 11 and 12.
* The palette sequence ``ESC ] P nrrggbb`` sets color ``n``, 0 to 15, and ``ESC ] R`` sets all of them back.
  RIS keeps them.
  The cells in those colors and the underline colors of SGR 58 are drawn with the new values, including the
  cells written before the change.
  The default foreground and background are drawn with colors 7 and 0.
  All of these are drawn as 24-bit colors that the display converts to the colors it draws.
  A control inside the sequence is executed, BEL included, and the sequence continues.
* The cursor style ``CSI ? Ps c`` is read and not answered as a device
  attributes query.

The widget differs from the Linux console in the following details:

* While cursor key mode is set, F1 to F5 are sent as xterm sends them,
  ``ESC O P`` to ``ESC O S`` and ``CSI 15 ~``.
* In display control mode the Linux console stops decoding UTF-8, runs an
  8-bit CSI (0x9B), and gives no cell to a control its font has no glyph for.
* SGR 12 does not flip the high bit of each character as it does on the
  Linux console.
* A bold color 0 to 7 given as ``38;5;n`` is drawn with palette color n,
  where the Linux console draws it with the bright color, 8 to 15, as the
  widget draws a bold color of SGR 30 to 37.


xterm Behavior
--------------

With ``term="xterm-256color"``, the widget uses the following xterm conventions:

* Keys are sent as xterm sends them:

  * F1 to F4 as ``ESC O P`` to ``ESC O S``.
  * Home and End as ``CSI H`` and ``CSI F``, or as ``ESC O H`` and ``ESC O F`` while cursor key mode is set.
  * Shift+Tab as ``CSI Z``.
  * F13 to F24 as F1 to F12 with shift.
  * A cursor, editing or function key with shift, meta or ctrl as ``CSI 1 ; m`` and its letter, or as
    ``CSI number ; m ~``, where m is 1 plus 1 for shift, 2 for meta and 4 for ctrl.
* G1 starts as ASCII.
* SGR 10, 11 and 12 and ``CSI 3 h`` are ignored, and SO and SI only select G1 and G0.
  ``ESC ] P`` and ``ESC ] R`` are read as any other OSC string, up to BEL or ST, and ignored.
* OSC 4 sets palette colors 0 to 255, given in the ``rgb:r/g/b``, ``rgbi:r/g/b`` or ``#rgb`` form.
  It answers a query (``?``) with the color in xterm's reply, ended as the query was.
  OSC 104 sets the listed colors back, or all of them.
  The cells in those colors are drawn with the new values, as for the Linux palette sequence above, but the
  default foreground and background are not palette colors.
  RIS and DECSTR set the palette back.
* OSC 10 to 19 set xterm's dynamic colors: the default foreground and background, the cursor color, and the
  pointer, Tektronix and highlight colors.
  Each further item in the sequence sets the next color.
  A query is answered with the color that was set.
  Before that, it is answered with the outer terminal's default background for 11, 14, 16 and 19, and its
  default foreground for the others, when the screen reports them.
  OSC 110 to 119 set the colors back.
  The widget draws the default colors and the cursor color.
  It keeps the others only to answer them.
* The cells in the default colors are drawn with the colors set.
  So is the cursor that the widget draws after a DECSCUSR:

  * An underline cursor is drawn in the cursor color.
  * A block or a bar cursor is drawn as the cell in the cursor color, with its text in the color the cell's
    background is shown in.

  Where the color would be the only difference from the cell, the cursor is drawn without a color, since a
  display may not draw the color.
  This is the case on a cell that is already underlined, and for a block in the color of the cell's background.
  RIS and DECSTR keep these colors.
* An ``rgb:`` or ``rgbi:`` color ignores anything after a ``/`` that follows
  its third component, so ``rgb:1/2/3/4`` is ``rgb:1/2/3``.

The widget differs from xterm in the following details:

* OSC 4 and OSC 10 to 19 do not read X11 color names, such as ``orange``.
  Such a color ends an OSC 4 sequence, as an invalid color does in xterm, and is skipped in the others.
* An ``rgbi:`` intensity is encoded with the sRGB transfer function, where xterm uses the X display's
  calibration.
  The colors therefore differ, most of all in dark colors.
  An intensity outside 0 to 1, an intensity written as a hexadecimal number, ``inf`` or ``nan``, and an
  intensity followed by other text are not read.
* A query of a dynamic color that neither the child nor the screen gave is not answered.
* ``ESC ( U`` and ``ESC ( K`` still select the IBM PC character set and the Linux console's user map.
  xterm has no ``U`` set and reads ``K`` as the German national set.


Features Shared by Both Modes
-----------------------------

* SGR reads the colors and the underline style given with sub-parameters, such as ``38:2::r:g:b`` and ``4:3``.
  It reads SGR 21 as a double underline, and reads the underline color of SGR 58 and 59.
  The display draws these as :ref:`underline-styles` describes.
* SGR 53 and 55 turn overline on and off, and a DECRQSS query of the rendition reports it.
* Cells in the default colors are drawn in the terminal's own default colors, the outer terminal's unless the child
  set them.
  An :class:`AttrMap` around the widget and the application's palette entry for ``None`` do not change their colors.
  So a query of the default colors answers the colors drawn.
* The cursor style a child sets with DECSCUSR becomes the shape of the widget's cursor, which the raw display draws
  (:attr:`Canvas.cursor_shape`).
  A style of 0 asks for the display's own default shape.
  The curses, web and LCD displays, and the raw display on the Linux console, fbterm and ``dumb``, draw their usual
  cursor.
* Under ``xterm-256color``, while the child has also set a cursor color with OSC 12, the widget draws the cursor cell
  itself instead of using the display's cursor, since a display does not take the color.
  It draws the cursor in that color as described above, and a block or a bar in reverse video, or an underline
  underlined, where the color would not stand out.
* These queries are answered:

  * XTVERSION, with urwid and its version.
  * The XTWINOPS size reports in characters (18) and in pixels (14), the latter as unknown.
  * XTGETTCAP, in xterm's form, for the 256 colors of the palette and for RGB colors, which the widget accepts
    whatever the display draws.

  xterm answers the XTWINOPS reports only when its window operations are allowed, and XTGETTCAP only when its
  termcap operations are allowed.
* Every color the child gives is kept as the child gave it, including a palette entry next to a 24-bit color.
  The display converts it to the colors it draws, as :ref:`color-conversion` describes.
* DECRQM reports cursor blinking (12) and the urxvt mouse encoding (1015) as permanently reset, and Meta and Alt
  sending ESC (1036, 1039) as permanently set.
* A grapheme cluster, such as a character with combining accents, an emoji sequence or a flag, takes one cell.
  A wide cluster takes two cells, with an empty second half.
  The width is measured by urwid's own width calculation, the one the display uses.
  A combining character joins the cell before the cursor even after the cursor was moved there, as a text editor
  joins a character to the text before it.
  The widget does not report grapheme cluster mode (2027), because it does not follow two rules of the mode's
  `specification <https://github.com/contour-terminal/terminal-unicode-core>`_:

  * The mode joins only characters written one after another, not a character written after a cursor move.
  * The mode keeps a text variation selector (VS15) after a wide emoji in the emoji's cell without changing its
    width.
    urwid's width calculation draws the pair one column wide, so the widget drops the selector to keep the cell's
    width.


Signals
-------

:class:`Terminal` passes on what the child asks of the terminal it runs in as signals,
which the application connects with :func:`connect_signal`.
The widget does not change the terminal the screen draws on itself.

* ``"beep"``: the child wrote BEL.
  The display's ``bell()`` rings the bell of the terminal the screen draws on::

      urwid.connect_signal(term, "beep", lambda _widget: screen.bell())

* ``"progress"`` takes the progress of a task the child set with ConEmu's OSC 9;4, as the arguments of
  :meth:`display.raw.Screen.set_progress`: the state, ``None`` when the child removed the progress, and the percent::

      urwid.connect_signal(term, "progress", lambda _widget, state, percent: screen.set_progress(state, percent=percent))

* ``"title"`` takes the window title the child set.
* ``"leds"`` takes the keyboard LED state the child set with DECLL: ``"clear"``, ``"scroll_lock"``,
  ``"num_lock"`` or ``"caps_lock"``.
* ``"resize"`` takes the new size, as ``(columns, rows)``.
* ``"closed"``: the child's session ended.


Showing Output Without a Child Process
======================================

:class:`TerminalOutput` shows output that the application writes to it, such as captured output, with no process
behind it.
It also works on Windows.
It reads the output as :class:`Terminal` does, and takes the same ``term`` keyword for the terminal type the
output was written for.
It draws the palette colors that the output redefines as 24-bit colors, which the screen it is drawn on converts
to the colors it draws.


Connecting a Transport
======================

A :class:`Terminal` shows a program that it does not start itself, such as a remote shell or a serial console,
through a :class:`TerminalTransport` given as ``transport``.

* A transport has a descriptor that the event loop watches, and it reads and writes without blocking.
* A :class:`Terminal` built without a transport uses a child process on a pty as its transport.
* Windows has no pty.
  There the child runs on a pseudoconsole, through a :class:`ConPtyTransport`, which writes the control sequences
  of xterm and gives the ``"conpty"`` terminal type.
  The descriptor of a transport on Windows has to be a socket, because that is the only kind the event loop
  watches there.
* A channel whose library only blocks, such as a websocket or a serial line library, is written on
  :class:`ThreadedTransport`.
  A subclass implements ``receive()`` and ``send()``, and also ``send_size()`` for a peer that takes the terminal
  size.
  Two threads keep the event loop from waiting on them.

With a transport, ``term`` selects only the keys sent and the control functions read.
What the peer takes the terminal to be is up to the transport.
For output with no input to send back, :class:`TerminalOutput` is the simpler choice.

.. _terminal-keys:

Keys Sent to the Child
======================

A :class:`Terminal` widget implements the kitty keyboard protocol for its child.
The child can query, push, pop and set the protocol's flags.
The main screen and the alternate screen each keep their own stack of flags.
While the child has *disambiguate escape codes* or *report all keys as escape codes* set, the Terminal sends keys
as the protocol reports them, so ``'ctrl enter'`` and ``'super a'`` reach the child as they were pressed.
With *report alternate keys*, an upper case letter carries its shifted key.
With *report associated text*, a key that types text carries that text.
urwid reports key presses only, so the child gets no repeat or release events even with *report event types* set.
The keypad keys are sent as the main keys, because urwid gives them the names of the main keys.
Pasted text is sent as text.

Without these flags, the Terminal passes ENTER, TAB, BACKSPACE and ESC with modifiers, and CTRL with SPACE, /,
? or ~, to its child as a legacy terminal sends them under the ``linux`` terminal type.
It does the same for ``xterm-256color``, except for Shift+TAB, which is sent as ``CSI Z``.
So ``'ctrl enter'`` arrives as ENTER.
It returns the other keys that have no legacy encoding, such as ``'super a'``.

.. _terminal-win32-input:

win32-input-mode on Windows
---------------------------

A Windows pseudoconsole sets win32-input-mode (DEC private mode 9001) when it starts.
Under the ``"conpty"`` terminal type the Terminal then sends keys as Windows console input records,
``CSI Vk ; Sc ; Uc ; Kd ; Cs ; Rc _``, so a console program reads them with the virtual key, the scan code and the
modifiers a Windows keyboard gives:

* The named keys are sent as records with any modifiers: ENTER, TAB, BACKSPACE, ESC, the cursor and editing keys,
  F1 to F24, the lock keys, PRINT SCREEN, PAUSE, MENU, the media and volume keys, and the left and right SHIFT, CTRL
  and ALT keys.
  So ``'shift enter'``, ``'ctrl backspace'`` and ``'ctrl f3'`` reach the program as they were pressed.
* A letter, a digit or SPACE is sent as records only with modifiers the legacy keys cannot carry, such as
  ``'ctrl 1'`` or ``'shift ctrl a'``.
* Text, CTRL or META with a letter, pasted text, and mouse, focus and query reports are sent as without the mode;
  the pseudoconsole turns text into key events with the keyboard layout of the host.
* Each key is sent as a key press record followed by a key release record, because urwid reports no key releases.
  The repeat count is always 1.
* The kitty keyboard protocol takes precedence while the child has set its flags, as in Windows Terminal.
* RIS ends the mode and DECSTR keeps it.
  The other terminal types do not recognise the mode, and DECRQM reports it as not recognised under them.
* ``term="xterm-256color"`` keeps xterm's keys for a child on a pseudoconsole.

Known gaps:

* CTRL with punctuation that has no control character, such as ``'ctrl .'``, is not sent, because the virtual key of
  a punctuation key depends on the keyboard layout.
  CTRL with ``@``, ``[``, ``\``, ``]``, ``^`` or ``_`` is sent as its control character.
* CTRL or SHIFT with a letter outside ASCII, such as CTRL with a Cyrillic letter, is not sent.
  META with such a letter is sent as ESC and the letter.
* ``super`` and ``hyper`` have no bit in a record, so such keys are not sent, as without the mode.
* The keypad keys are sent as the main keys, because urwid gives them the names of the main keys, and Alt with
  keypad digits cannot be sent.
* The records follow Microsoft's documentation of virtual keys and scan codes.
  The scan codes of the letters and digits are those of their place on the US layout.
