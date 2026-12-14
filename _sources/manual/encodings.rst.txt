.. vim: set fileencoding=utf-8:

.. _text-encodings:

***********************
  Encodings Supported
***********************

.. currentmodule:: urwid

Urwid has a single global setting for text encoding, set from the configured locale when urwid is imported.
The :func:`set_encoding` function changes the setting, and :func:`urwid.util.get_encoding` reads it.
For example:

::

    urwid.set_encoding("UTF-8")

Urwid handles encodings in two distinct modes, Unicode and Pass-through.
The mode corresponds to using Unicode strings (:class:`str`) or byte strings (:class:`bytes`) in your widgets.
Unicode strings are recommended.
Byte strings are only useful when the output screen encoding does not map to Unicode code points.

::

    txt_a = urwid.Text("El Niño")
    txt_b = urwid.Text(b"\xf5\xa1")  # EUC-JP char in user-defined area

``txt_a`` is a Unicode string, and it is encoded automatically when it is displayed (Unicode mode).

``txt_b`` is made from bytes.
They are **assumed** to be in the encoding the user expects, and are passed through as they are
(Pass-through mode).
If the encodings differ, the user sees "mojibake", unreadable characters, on the screen.

.. _unicode-support:

Unicode Support
===============

The text layout wraps and displays wide, zero-width and combining characters by their screen columns, as
:ref:`character-widths` describes.
Right-to-left text is not supported.

Widgets can use any valid Unicode character that the global encoding can represent, and also these common DEC
graphic characters:

::

    \u00A3 (£), \u00B0 (°), \u00B1 (±), \u00B7 (·), \u03C0 (π),
    \u2260 (≠), \u2264 (≤), \u2265 (≥), \u23ba (⎺), \u23bb (⎻),
    \u23bc (⎼), \u23bd (⎽), \u2500 (─), \u2502 (│), \u250c (┌),
    \u2510 (┐), \u2514 (└), \u2518 (┘), \u251c (├), \u2524 (┤),
    \u252c (┬), \u2534 (┴), \u253c (┼), \u2592 (▒), \u25c6 (◆),
    \u2409 (␉), \u240a (␊), \u240b (␋), \u240c (␌), \u240d (␍),
    \u2424 (␤), \u25ae (▮)

With a non-UTF-8 encoding, these characters are sent with the alternate character set sequences that some
terminals support.
This also applies to the UTF-8 output of a program running in a :class:`Terminal` widget, and to the text shown
by a :class:`TerminalOutput`.

Any other character that a non-UTF-8 encoding cannot represent is sent as
``?``. :func:`urwid.set_ascii_fallbacks` sets a replacement for such
characters, for example for the Linux console or a serial console:

::

    urwid.set_ascii_fallbacks({
        "\N{BULLET}": "*",
        "\N{FULL BLOCK}": "\N{BOX DRAWINGS LIGHT VERTICAL}",
    })

Each key is a single character one column wide.
Each replacement is a single printable ASCII character or one of the DEC graphic characters above.
Text layout is measured before the replacement is applied, so a combining or wide character is rejected as a key,
because its replacement would not occupy the same columns.
The DEC graphic characters are translated first, so a replacement for one of them is never used.
The table is not used with UTF-8.
Byte text markup uses only the printable ASCII replacements, since byte text cannot carry the DEC graphic
characters.

Pass-through Support
====================

Supported encodings for pass-through mode:

* UTF-8 (narrow and wide characters)
* single-byte encodings, such as ISO-8859-\*, KOI8-R or CP1251
* EUC-JP (JISX 0208 only)
* EUC-KR
* EUC-CN (also called CN-GB)
* EUC-TW (CNS 11643 plane 1 only)
* GB2312
* GBK
* BIG5
* UHC

In pass-through mode, Urwid still has to calculate character widths.
For UTF-8, the widths are those of the decoded characters, as :ref:`character-widths` describes.
For every encoding that is neither UTF-8 nor one of the multi-byte encodings in the list above, every byte is
taken to be a character one column wide.
For the remaining supported encodings, any byte with the high bit set is taken to be half of a character two
columns wide.

The additional planes in EUC are not supported.

Future Work
===========

Text encoding should be a setting of each screen (display module), not a global setting.
Urwid should be able to support different encodings on different screens at the same time.
This may need changes to the signatures of many widget methods, because the encoding would have to be passed
along with the size and the focus.
