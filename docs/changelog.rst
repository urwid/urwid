
Changelog
---------

Urwid 5.4.0
============

2026-12-17

New features 🗹
+++++++++++++++

Display multiplexer
^^^^^^^^^^^^^^^^^^^
* Add ``urwid.display.multi.Screen``, which shows one main loop, with one widget tree and one focus, on several screens at once, such as the terminal the application started in and browser pages. Screens attach and detach while the loop runs. The view has the smallest size of the started screens: a larger screen shows a fill around it, a smaller one the part ``view_origin()`` chooses. The input of all screens reaches the main loop in the order it arrives, and ``screen_failed()`` decides what a failing screen does, so one broken terminal does not end the loop for the others. ``examples/websocket_tornado.py --terminal`` runs one application in its terminal and in every connected page by @penguinolog in https://github.com/urwid/urwid/pull/1909 and https://github.com/urwid/urwid/pull/1918
* ``attach(ignore_size=True)`` attaches a screen that never changes the view's size, and ``attach(read_only=True)`` one that shows the view and gives no input, as the ``ignore-size`` and ``read-only`` clients of tmux do. A multi-screen can be attached to another one, and a screen is attached to one multi-screen at a time by @penguinolog in https://github.com/urwid/urwid/pull/1915 and https://github.com/urwid/urwid/pull/1916
* The title, progress, bell, notifications, clipboard, ``notify_resize()``, ``erase_frame()`` and ``terminal_default_colors`` reach the attached screens by @penguinolog in https://github.com/urwid/urwid/pull/1911 and https://github.com/urwid/urwid/pull/1913
* A focused ``Terminal`` widget takes the signal keys of every attached terminal, also of one that attaches later, and ``multi.Screen.tty_signal_keys()`` reads and sets them for the application by @penguinolog in https://github.com/urwid/urwid/pull/1912, https://github.com/urwid/urwid/pull/1914 and https://github.com/urwid/urwid/pull/1919
* Add ``MainLoop.end_mouse_drag()`` and the ``MOUSE_DRAG_INTERRUPTED`` signal, which end a drag when the screen it started on stops or detaches by @penguinolog in https://github.com/urwid/urwid/pull/1918

Displays
^^^^^^^^
* Add ``terminal_properties`` to the raw, curses, web and WebSocket screens: the ``TerminalProperties`` to write ANSI text with, so it looks as the screen draws it. ``TerminalProperties`` is exported from ``urwid.display`` by @penguinolog in https://github.com/urwid/urwid/pull/1905
* Add ``urwid.display.canvas_to_svg()``, which draws a rendered canvas as an SVG image of terminal cells, with box-drawing characters drawn as shapes. The documentation screenshots are taken with it, without X by @penguinolog in https://github.com/urwid/urwid/pull/1910
* Add ``pause_writing()`` and ``resume_writing()`` to the WebSocket screen, so a slow page gets fewer frames instead of a growing queue by @penguinolog in https://github.com/urwid/urwid/pull/1917

Canvases and the ``Terminal`` widget
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
* Add ``Canvas.focus_area``, the area of the focused selectable widget, also for widgets without a cursor by @penguinolog in https://github.com/urwid/urwid/pull/1903
* The ``Terminal`` widget sends keys in xterm's modifyOtherKeys form, levels 1 and 2, to a child that asks for it, so ``ctrl enter`` no longer arrives as Enter by @penguinolog in https://github.com/urwid/urwid/pull/1919
* Add ``Terminal(cursor_shapes="report")``, which leaves the cells as written and reports the child's cursor shape through ``Canvas.cursor_shape`` by @penguinolog in https://github.com/urwid/urwid/pull/1910

Event loops
^^^^^^^^^^^
* Add ``EventLoop.close()``. ``AsyncioEventLoop`` and ``TornadoEventLoop`` clean up an asyncio loop urwid created when and on the thread the application chooses by @penguinolog in https://github.com/urwid/urwid/pull/1908

Deprecations ⚡
+++++++++++++++
* ``MainLoop._end_mouse_drag()``, use ``end_mouse_drag()``, and ``RealTerminal._restore_kept_signal_keys()``, which will be removed in 6.0 by @penguinolog in https://github.com/urwid/urwid/pull/1918 and https://github.com/urwid/urwid/pull/1919

Bug fixes 🕷
++++++++++++
* A mouse wheel step starts no drag: ``subscribe_mouse_release()`` returns ``False`` while a wheel press is dispatched, since a terminal reports no release for it by @penguinolog in https://github.com/urwid/urwid/pull/1918
* ``AsyncioEventLoop`` and ``TornadoEventLoop``: a callback that fails outside urwid's run, on a loop the application passed in, goes to the loop's exception handler instead of stopping the application's loop, and ``ExitMainLoop`` is ignored there. A callback task that fails as ``run()`` stops fails that run instead of the next one. ``TornadoEventLoop`` cancels the pending tasks of a loop it created before closing it by @penguinolog in https://github.com/urwid/urwid/pull/1907 and https://github.com/urwid/urwid/pull/1908
* Web displays: assigning ``colors`` changes the colours drawn, and faint dims the text instead of the cell background by @penguinolog in https://github.com/urwid/urwid/pull/1905
* Raw display: a text area size reply of 0 by 0 pixels, as urwid's ``Terminal`` sends, is no longer delivered as an unknown key by @penguinolog in https://github.com/urwid/urwid/pull/1910
* ``Terminal.wait_and_feed()`` returns at once after the session ended instead of raising by @penguinolog in https://github.com/urwid/urwid/pull/1910
* A fixed widget that returns the shared ``blank_canvas`` from ``render()`` raises ``CanvasError`` instead of breaking the next render by @penguinolog in https://github.com/urwid/urwid/pull/1903
* ``FloatEdit``: a ``bool`` default raises ``ValueError``, and a negative default needs ``allow_negative=True``, as in ``IntegerEdit`` by @dylanpulver in https://github.com/urwid/urwid/pull/1904
* ``AnsiParser(one_line=True)`` and ``ANSIText(one_line=True)``: a bare ``\r`` moves to column 0 of the same line, as on a terminal, instead of ending the line, so progress output shows its final state by @penguinolog in https://github.com/urwid/urwid/pull/1920
* ``ANSIText`` and the ``Terminal`` widget: a 256-colour or 24-bit colour that a later SGR parameter replaces no longer decides how the colours left are read. A basic colour stays basic beside a 256-colour one, bold brightens a basic foreground again, and the ``Terminal`` widget reports such an attribute to DECRQSS as it was set by @dylanpulver in https://github.com/urwid/urwid/pull/1921
* ``Terminal`` widget: a foreground SGR 90-97 set stays bright when bold ends or a palette colour follows, and bold brightens SGR 30-37 beside a 256-colour or 24-bit background or underline colour, as in xterm by @penguinolog in https://github.com/urwid/urwid/pull/1922
* ``raw.Screen.notify()`` inside tmux: the notification goes through tmux passthrough, which tmux forwards while its ``allow-passthrough`` option is on, when the terminal's version reply or, without a reply, ``TERM`` names tmux by @penguinolog in https://github.com/urwid/urwid/pull/1924

Urwid 5.3.1
============

2026-12-15

New features 🗹
+++++++++++++++
* Add ``urwid.testing.check_redraw()``, ``check_attribute_redraw()`` and ``collect_and_count_alive()``, the redraw and leak checks of urwid's own tests, for testing an application's widgets by @penguinolog in https://github.com/urwid/urwid/pull/1893

Bug fixes 🕷
++++++++++++
* Resizes on the raw screen are reported once and in the order they happened. Successive resizes with no input between them are one window resize again, also on the curses and WebSocket screens, and one ``notify_resize()`` from another thread is one resize. A resize goes after a lone Esc or a cut-short escape sequence typed before it, and on Windows after the keys typed before a start. An Esc typed right before the reply to a start's status request is reported as ``esc`` instead of ``meta status ok``. A wake-up of the event loop no longer delays the decoding of a kept Esc by @penguinolog in https://github.com/urwid/urwid/pull/1890, https://github.com/urwid/urwid/pull/1895, https://github.com/urwid/urwid/pull/1896, https://github.com/urwid/urwid/pull/1897 and https://github.com/urwid/urwid/pull/1900
* Widget trees and loops on different threads no longer interfere. ``set_encoding()`` does not make a render on another thread draw ``?``, and ``Spinner``, ``Notifications``, ``Edit`` and ``Scrollable`` use only the loop the calling thread runs. ``Terminal.terminate()`` and ``PtyTransport.close()`` are safe to call from any thread, and the canvas cache and signals cannot deadlock. A garbage collection on another thread no longer waits for the jobs of an ``AsyncioEventLoop`` urwid created by @penguinolog in https://github.com/urwid/urwid/pull/1891 and https://github.com/urwid/urwid/pull/1899
* ``IntegerEdit`` and ``FloatEdit``: a text with a sign or a separator and no digit yet, such as ``-`` or ``.``, has no value, as an empty text has, instead of raising by @waw666waw666 in https://github.com/urwid/urwid/pull/1880
* ``Font`` draws its glyphs anew after ``set_encoding()`` or ``set_ascii_fallbacks()`` instead of keeping the ones drawn before by @penguinolog in https://github.com/urwid/urwid/pull/1898

Urwid 5.3.0
============

2026-12-14

Breaking Changes ⚠
++++++++++++++++++
* ``TermCanvas.content()`` yields the terminal's default cells as ``AttrSpec("default", "default")`` instead of ``None``, so an ``AttrMap`` or a ``None`` palette entry around a ``Terminal`` or ``TerminalOutput`` no longer recolours them by @penguinolog in https://github.com/urwid/urwid/pull/1837
* The web displays: the page script and the server have to come from the same release, ``StaticFile.source`` is a path relative to ``urwid.display``, and a ``web`` module constant assigned through the package no longer reaches the screen by @penguinolog in https://github.com/urwid/urwid/pull/1877

New features 🗹
+++++++++++++++

Themes
^^^^^^
* Add ``urwid.display.theming`` and ``urwid.display.themes``: palettes written with roles (``"@panel"``, ``"@red,bold"``) instead of colours, and ``Theme.syntax_palette()`` with ``Highlighter`` to colour pygments tokens in an ``Edit``. Monokai dark and light, Catppuccin Mocha and Latte and a 16-colour Linux theme ship with urwid. Each theme loads only when asked for, and another distribution can add its own by @penguinolog in https://github.com/urwid/urwid/pull/1824 and https://github.com/urwid/urwid/pull/1871
* A theme gives 18 colour roles, and a syntax role it leaves out takes a neutral default. ``Theme.extend()`` adds roles of the program's own, such as the request methods of an HTTP tool by @penguinolog in https://github.com/urwid/urwid/pull/1886

Raw display
^^^^^^^^^^^
* Draw below the shell prompt: ``raw.Screen(alternate_buffer=False)`` keeps every start in the normal buffer, ``print_above()`` writes lines that scroll into the terminal's history above the frame, ``erase_frame()`` and ``erase_on_exit=True`` remove the frame, and ``MainLoop.pause()``, ``paused()`` and the suspend erase it before handing the terminal over by @penguinolog in https://github.com/urwid/urwid/pull/1860, https://github.com/urwid/urwid/pull/1863 and https://github.com/urwid/urwid/pull/1864
* Add overline (``'overline'``), ``Screen.bell()`` on the raw and curses screens, task progress in the tab or taskbar with ``set_progress()``, the cursor shape with ``Canvas.cursor_shape`` and ``set_cursor_shape()``, and ``Screen(color_scheme_reporting=True)`` for the terminal's dark or light scheme. Fixes https://github.com/urwid/urwid/issues/203 by @penguinolog in https://github.com/urwid/urwid/pull/1873
* Add ``raw.Screen.cell_size`` and ``Screen(mouse_pixels=True)``, which delivers mouse events as ``PixelMouseEvent`` with the pointer's offset inside its cell by @penguinolog in https://github.com/urwid/urwid/pull/1874
* Add ``raw.Screen.notify()``: a desktop notification through kitty's OSC 99, iTerm2's OSC 9 or OSC 777 by @penguinolog in https://github.com/urwid/urwid/pull/1876
* Run a raw screen off the main thread: ``Screen(install_signal_handlers=False)``, ``notify_resize()`` for the application's own SIGWINCH handler, ``request_suspend()`` and ``Screen(suspend_dispatch=...)`` to suspend from a loop thread, and ``stop_sequence()`` with the bytes a stop would write by @penguinolog in https://github.com/urwid/urwid/pull/1794, https://github.com/urwid/urwid/pull/1814 and https://github.com/urwid/urwid/pull/1850
* ``tty_signal_keys(keep=True)`` keeps the signal keys it sets and sets them again after every start, such as after a suspend by @penguinolog in https://github.com/urwid/urwid/pull/1854
* ``register_palette()`` takes an entry read from ``palette`` back, and ``remove_palette_entry()`` removes one entry by @penguinolog in https://github.com/urwid/urwid/pull/1851

Writing markup and canvases
^^^^^^^^^^^^^^^^^^^^^^^^^^^
* Add ``urwid.display.attr_spec_to_sgr()``, ``markup_to_ansi()``, ``canvas_to_ansi()`` and ``canvas_to_html()`` to write markup and rendered canvases as ANSI text or HTML without a screen, with fbterm's own colours on fbterm. ``TerminalProperties`` and ``detect_terminal_properties()`` are exported from ``urwid.display.raw`` by @penguinolog in https://github.com/urwid/urwid/pull/1834

Web displays
^^^^^^^^^^^^
* Draw ``Canvas.cursor_shape`` in both web displays. The WebSocket display sets the page title, reports focus and the colour scheme, rings the bell, shows notifications and progress, copies to the clipboard, and reports the cell size and pixel mouse positions by @penguinolog in https://github.com/urwid/urwid/pull/1877 and https://github.com/urwid/urwid/pull/1878

``Terminal`` widget
^^^^^^^^^^^^^^^^^^^
* Add ``Terminal(transport=...)`` to show a program that is not on a pty, through ``TerminalTransport``. ``ThreadedTransport`` runs a blocking channel such as a websocket, a serial line or SSH on two threads, with ``send_size()`` in order with the keys. See ``examples/terminal_tcp.py`` and ``examples/terminal_ssh.py`` by @penguinolog in https://github.com/urwid/urwid/pull/1788, https://github.com/urwid/urwid/pull/1790 and https://github.com/urwid/urwid/pull/1791
* Run ``Terminal`` on Windows: without a transport it starts its command on a pseudoconsole (``ConPtyTransport``, terminal type ``"conpty"``), sends keys as win32 input records, and a focused ``Terminal`` gets Ctrl+C by @penguinolog in https://github.com/urwid/urwid/pull/1792, https://github.com/urwid/urwid/pull/1802 and https://github.com/urwid/urwid/pull/1833
* Add ``Terminal.exit_status``, ``scrollback=``, ``grab_keys=``, the ``scroll_on_output`` property, and the ``"progress"`` signal by @penguinolog in https://github.com/urwid/urwid/pull/1768, https://github.com/urwid/urwid/pull/1793, https://github.com/urwid/urwid/pull/1796 and https://github.com/urwid/urwid/pull/1873
* Start a command with ``os.posix_spawn`` on a small helper instead of running Python in a forked child, so threads of the application cannot leave a lock held in the child by @penguinolog in https://github.com/urwid/urwid/pull/1809
* Keep xterm's dynamic colours OSC 13 to 19, and answer a query of an unset one with the display's default colours by @penguinolog in https://github.com/urwid/urwid/pull/1837

Text editing
^^^^^^^^^^^^
* Add ``Edit(highlighter=...)``, ``Edit.edit_attrib`` and ``rehighlight()`` to colour the edit text by its content by @penguinolog in https://github.com/urwid/urwid/pull/1745
* Select text in an ``Edit`` with the mouse and with Shift and the cursor keys: ``allow_select``, the ``highlight`` property and signal, ``selected_text``, ``select_attr`` and ``editing()`` for one undo step by @penguinolog in https://github.com/urwid/urwid/pull/1759, https://github.com/urwid/urwid/pull/1762 and https://github.com/urwid/urwid/pull/1780
* Add ``Edit(overwrite=...)`` and the ``"overwrite"`` signal. ``Command.TOGGLE_OVERWRITE`` switches the mode and is unbound by default. The cursor is a block while overwriting by @penguinolog in https://github.com/urwid/urwid/pull/1887
* Add the ``"edit_pos"`` signal, sent for every cursor move, and the ``Edit.mask`` property by @penguinolog in https://github.com/urwid/urwid/pull/1742 and https://github.com/urwid/urwid/pull/1862

Files
^^^^^
* Add ``FileChooser``, a path field joined to a list of one directory for Open and Save As dialogs, and ``PathCompleter`` with ``DirectoryReader`` to complete paths in an ``Edit``. On Windows the other drives are listed at a drive root by @penguinolog in https://github.com/urwid/urwid/pull/1747, https://github.com/urwid/urwid/pull/1748 and https://github.com/urwid/urwid/pull/1885

``Table``
^^^^^^^^^
* Scroll the columns sideways with ``Table(overflow="scroll")``, keep leading columns in place with ``frozen_columns=``, and draw a ``HorizontalScrollBar`` with ``overflow_scrollbar=``. Shift with the wheel scrolls the columns by @penguinolog in https://github.com/urwid/urwid/pull/1764, https://github.com/urwid/urwid/pull/1770, https://github.com/urwid/urwid/pull/1771 and https://github.com/urwid/urwid/pull/1782
* Take rows from a list walker with ``Table(layout, body=walker)``, so a ``RecordListWalker`` builds a row only for the records on screen by @penguinolog in https://github.com/urwid/urwid/pull/1844
* Keep a moving window of rows with ``Table(maxlen=)`` and ``body.follow_end``, columns that do not shrink with ``keep_widest=True``, and widths known in advance with ``TableLayout.widen()`` by @penguinolog in https://github.com/urwid/urwid/pull/1838 and https://github.com/urwid/urwid/pull/1841
* Add ``TableColumn(max_width=)``, ``Table.mark_sorted()`` for data the application sorts itself, ``TableRow.invalidate()``, and cells that support FIXED sizing only, such as ``BigText`` by @penguinolog in https://github.com/urwid/urwid/pull/1763, https://github.com/urwid/urwid/pull/1783 and https://github.com/urwid/urwid/pull/1842

Scrolling
^^^^^^^^^
* Add ``HorizontalScrollBar`` and the ``SupportsHorizontalScroll`` protocol. ``Scrollable`` scrolls a FIXED widget wider than the view sideways, and ``ScrollBar`` leaves a blank corner beside a horizontal bar by @penguinolog in https://github.com/urwid/urwid/pull/1771, https://github.com/urwid/urwid/pull/1778 and https://github.com/urwid/urwid/pull/1779
* Add ``Scrollable(flow=True)``, ``Scrollable(natural_width=True)`` for long lines that scroll instead of wrapping, and ``Scrollable(page_keys="cursor")`` by @penguinolog in https://github.com/urwid/urwid/pull/1757, https://github.com/urwid/urwid/pull/1781 and https://github.com/urwid/urwid/pull/1823
* ``ScrollBar`` gets ``wheel_step=``, and a press on its thumb grabs it where it was pressed instead of scrolling by @penguinolog in https://github.com/urwid/urwid/pull/1770

Lists and collapsible widgets
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
* Add ``RecordListWalker``: records with a key, a widget built only for the positions on screen, and lazy loading of a large source in a bounded window by @penguinolog in https://github.com/urwid/urwid/pull/1843
* Add ``Collapsible`` and ``CollapsibleTitle``: a title row over a body it shows and hides by @penguinolog in https://github.com/urwid/urwid/pull/1810
* Add ``GroupedListWalker``: rows in groups under collapsible headers, with bounds per group and over all groups and a pinned row per group by @penguinolog in https://github.com/urwid/urwid/pull/1811 and https://github.com/urwid/urwid/pull/1865
* A list walker may define ``position_index()`` and ``position_at_index()``, so a scroll bar places its thumb and jumps in a long list without walking it by @penguinolog in https://github.com/urwid/urwid/pull/1839 and https://github.com/urwid/urwid/pull/1843

Command map
^^^^^^^^^^^
* Add ``CommandMap.keys_for()`` and command descriptions with ``bind(description=)``, ``describe()`` and ``help_rows()``, so a help view lists the keys bound now. ``key_label()`` and ``KEY_LABELS`` turn key names into labels such as ``Ctrl+A``. urwid never translates a description, so gettext and other mechanisms work, also after a language change by @penguinolog in https://github.com/urwid/urwid/pull/1803 and https://github.com/urwid/urwid/pull/1888

Other widgets
^^^^^^^^^^^^^
* ``ActionMenu.items`` can be assigned to enable or disable items by @penguinolog in https://github.com/urwid/urwid/pull/1758
* ``Columns.focus`` and ``GridFlow.focus`` take a child widget or a position, as ``Pile.focus`` does by @penguinolog in https://github.com/urwid/urwid/pull/1887
* Add ``Widget.cached_size``, the size the widget was last rendered at by @penguinolog in https://github.com/urwid/urwid/pull/1840
* Add ``Text.get_markup()`` and ``urwid.util.rle_segments()`` by @penguinolog in https://github.com/urwid/urwid/pull/1753
* Add ``Button.press()``, which keys and the mouse go through by @penguinolog in https://github.com/urwid/urwid/pull/1801

Event loops
^^^^^^^^^^^
* Add ``MainLoop.request_redraw()`` and ``MainLoop.submit_from_thread()``, which returns a ``concurrent.futures.Future`` by @penguinolog in https://github.com/urwid/urwid/pull/1800
* Add ``MainLoop.pause()``, which hands the terminal over without holding the event loop's thread by @penguinolog in https://github.com/urwid/urwid/pull/1853
* Add ``MainLoop.subscribe_stop()`` and ``MainLoop.subscribe_mouse_release()`` by @penguinolog in https://github.com/urwid/urwid/pull/1762 and https://github.com/urwid/urwid/pull/1794
* Add ``urwid.testing.VirtualClockAsyncioLoop``, an asyncio loop on a virtual clock for tests by @penguinolog in https://github.com/urwid/urwid/pull/1847

Deprecations ⚡
+++++++++++++++
* Setting ``automove_cursor_on_scroll`` on the widget wrapped by ``Scrollable``, which will be removed in 7.0 by @penguinolog in https://github.com/urwid/urwid/pull/1766
* ``Terminal._reap_child()`` and overriding ``Terminal._send()``, which will be removed in 6.0, and assigning ``Terminal.pid`` or ``Terminal.master``, which will be removed in 8.0. Give the widget a transport instead by @penguinolog in https://github.com/urwid/urwid/pull/1787 and https://github.com/urwid/urwid/pull/1788

Bug fixes 🕷
++++++++++++

Displays
^^^^^^^^
* Raw screen in the normal buffer: draw frames below the printed lines, leave the cursor below the frame at the stop, draw coloured blank rows, redraw after a width change, and route mouse events to the frame's rows by @penguinolog in https://github.com/urwid/urwid/pull/1859, https://github.com/urwid/urwid/pull/1861 and https://github.com/urwid/urwid/pull/1866
* Report a resize made while the raw screen was stopped, in its place among the input, and restart on the buffer the screen started with after a suspend. ``BaseScreen.start()`` without arguments repeats the arguments of the last start, so ``start(False)``, ``stop()``, ``start()`` stays in the normal buffer by @penguinolog in https://github.com/urwid/urwid/pull/1808, https://github.com/urwid/urwid/pull/1813, https://github.com/urwid/urwid/pull/1857 and https://github.com/urwid/urwid/pull/1868
* Map a ``#rrggbb`` colour in 256- and 88-colour mode to the nearest palette entry instead of the entry named by the high 4 bits of each channel (``#a6e22e`` is now entry 148, not 154), and raise ``AttrSpecError`` for a seven-character colour that is not six hex digits by @penguinolog in https://github.com/urwid/urwid/pull/1818
* Restore the Windows console when Ctrl+Break ends the process by @penguinolog in https://github.com/urwid/urwid/pull/1797
* Send the terminal palette in short OSC 4 sequences, which terminals with a limit on string length apply by @penguinolog in https://github.com/urwid/urwid/pull/1819
* Draw the mono field of a palette entry on a curses screen without colour by @penguinolog in https://github.com/urwid/urwid/pull/1829
* Read F3 with the super modifier as a key instead of a cursor position report by @penguinolog in https://github.com/urwid/urwid/pull/1872
* Keep decoded keys when an event loop or a callback is false in a boolean context, remove an alarm handle of ``0``, and send Windows socket pairs and console input without delay by @penguinolog in https://github.com/urwid/urwid/pull/1801 and https://github.com/urwid/urwid/pull/1804
* Keep the attribute of a space a text layout inserts at offset 0 by @penguinolog in https://github.com/urwid/urwid/pull/1830

``Terminal`` widget
^^^^^^^^^^^^^^^^^^^
* Undo a failed start, and wait at most one second for a killed child by @penguinolog in https://github.com/urwid/urwid/pull/1786
* Give the child a new size after the input typed before the resize by @penguinolog in https://github.com/urwid/urwid/pull/1789
* Give a command the default SIGPIPE and SIGXFSZ handling by @penguinolog in https://github.com/urwid/urwid/pull/1808
* Turn off the signal keys of the screen's own terminal, also in the raw ``Screen.tty_signal_keys()`` without a file descriptor, which acted on ``sys.stdin`` before. Keep one set of signal keys for all focused ``Terminal`` widgets, and remove the watch of a ``Terminal`` without ``main_loop=`` when the loop stops by @penguinolog in https://github.com/urwid/urwid/pull/1792, https://github.com/urwid/urwid/pull/1794 and https://github.com/urwid/urwid/pull/1796
* Answer DECRQCRA and the tertiary device attributes at the VT420 level only, as xterm does by @penguinolog in https://github.com/urwid/urwid/pull/1825

Widgets
^^^^^^^
* ``Edit``: a subclass that overrides ``set_edit_pos()`` sees every cursor move, a validator result for a replaced text is discarded, Shift+Backspace deletes, and ``Edit.pack()`` reserves a column for the cursor by @penguinolog in https://github.com/urwid/urwid/pull/1742, https://github.com/urwid/urwid/pull/1743, https://github.com/urwid/urwid/pull/1781 and https://github.com/urwid/urwid/pull/1884
* ``ListBox``: Up, Down, Page Up and Page Down mirror each other, and a focus row taller than the view shows its end at the bottom by @penguinolog in https://github.com/urwid/urwid/pull/1773 and https://github.com/urwid/urwid/pull/1806
* ``Scrollable`` follows the cursor of the wrapped widget, also after a resize, and returns a scrolling key that would not move the view, as ``ListBox`` does at its ends, so the container around it moves the focus. A wrapped widget with a cursor, or a selectable one that fits the view, gets the keys first by @penguinolog in https://github.com/urwid/urwid/pull/1765, https://github.com/urwid/urwid/pull/1767, https://github.com/urwid/urwid/pull/1845 and https://github.com/urwid/urwid/pull/1848
* ``Scrollable`` and ``ScrollBar``: a click on content that fits reaches the right row, and a press released over another widget ends by @penguinolog in https://github.com/urwid/urwid/pull/1757 and https://github.com/urwid/urwid/pull/1836
* ``Table``: no scroll bar for rows that fit without it, and the header focus kept after a refused ``set_focus()`` by @penguinolog in https://github.com/urwid/urwid/pull/1844 and https://github.com/urwid/urwid/pull/1846
* ``Padding`` applies ``min_width`` to ``'pack'`` and given widths when rendering by @penguinolog in https://github.com/urwid/urwid/pull/1831
* ``Columns.options()`` and ``Pile.options()`` reject what the contents reject, and empty ``GridFlow`` and ``Columns`` answer the cursor methods by @penguinolog in https://github.com/urwid/urwid/pull/1756 and https://github.com/urwid/urwid/pull/1777
* ``Button`` and ``CheckBox`` connect a callback that is false in a boolean context by @penguinolog in https://github.com/urwid/urwid/pull/1801
* ``ActionMenu`` and ``DropDown``: an empty indicator takes no column, and the launcher keeps its focus colours while its list is open by @penguinolog in https://github.com/urwid/urwid/pull/1746 and https://github.com/urwid/urwid/pull/1751
* Keep the focus of a copied deque walker by @dylanpulver in https://github.com/urwid/urwid/pull/1821
* Keep the list walkers consistent when a focus callback raises by @penguinolog in https://github.com/urwid/urwid/pull/1858
* Redraw ``BarGraph`` and ``GraphVScale`` after their display settings change by @charan-rathore in https://github.com/urwid/urwid/pull/1775

Event loops
^^^^^^^^^^^
* Close the ``watch_pipe`` read end when the callback raises at end of file by @penguinolog in https://github.com/urwid/urwid/pull/1826
* ``TornadoEventLoop`` closes the asyncio loop it created by @penguinolog in https://github.com/urwid/urwid/pull/1870
* ``MainLoop.resized()`` reports one resize once when both ``paused()`` and the screen report it by @penguinolog in https://github.com/urwid/urwid/pull/1808

Optimizations 🛠
+++++++++++++++
* Place the scroll bar thumb of a long list without walking it: 0.4 ms instead of 60 ms per render at row 500,000 of a 1,000,000-row list by @penguinolog in https://github.com/urwid/urwid/pull/1839
* Cache ``ProgressBar`` and the containers holding it again, and skip the redraw for an unchanged value by @penguinolog in https://github.com/urwid/urwid/pull/1805
* Append to a full ``Table(maxlen=)`` window without renumbering the rows, and render a ``ScrollBar`` frame whose content fits about twice as fast by @penguinolog in https://github.com/urwid/urwid/pull/1841 and https://github.com/urwid/urwid/pull/1848

Refactoring 🔧
+++++++++++++++
* Split ``Edit``, ``Scrollable``, ``ListBox``, ``Table``, ``MainLoop`` and ``urwid.vterm`` into packages of private modules. Every name stays importable from its old path, the classes report their new modules in ``__module__``, and the ``Terminal`` logger is now ``urwid.vterm._widget`` by @penguinolog in https://github.com/urwid/urwid/pull/1744, https://github.com/urwid/urwid/pull/1769, https://github.com/urwid/urwid/pull/1774, https://github.com/urwid/urwid/pull/1776, https://github.com/urwid/urwid/pull/1787 and https://github.com/urwid/urwid/pull/1795

Documentation 🕮
++++++++++++++++
* Rework the tutorial and the manual, with a new architecture chapter, and figures with a plain SVG source by @penguinolog in https://github.com/urwid/urwid/pull/1749, https://github.com/urwid/urwid/pull/1827 and https://github.com/urwid/urwid/pull/1832
* Rewrite ``examples/edit.py`` as a menu-driven editor with file dialogs, selection, highlighting, themes and a key help, and add ``month_calendar.py``, ``ps.py``, ``inline_tasks.py`` and ``normal_buffer.py`` by @penguinolog in https://github.com/urwid/urwid/pull/1750, https://github.com/urwid/urwid/pull/1760, https://github.com/urwid/urwid/pull/1783, https://github.com/urwid/urwid/pull/1844 and https://github.com/urwid/urwid/pull/1869
* The tour shows a table that scrolls sideways, ``input_test.py --mouse-pixels`` shows pixel positions, and ``browse.py`` works below a Windows drive or share root by @penguinolog in https://github.com/urwid/urwid/pull/1772, https://github.com/urwid/urwid/pull/1875 and https://github.com/urwid/urwid/pull/1879

**Full Changelog**: https://github.com/urwid/urwid/compare/5.2.1...5.3.0

Urwid 5.2.1
============

2026-11-25

New features 🗹
+++++++++++++++
* Add ``GridFlow.options("pack")``: a cell as wide as its widget packs to, at most the width of the grid, so a row of labels or check boxes needs no width measured by hand. A ``'pack'`` cell holding a FLOW-only widget limits the grid to FLOW by @penguinolog in https://github.com/urwid/urwid/pull/1739
* ``flush()`` of ``ListWalkerHandler`` and ``NotificationsHandler`` shows the queued records at once when called on the loop thread, so a callback that stops the loop or reads the widget sees the records logged just before it; on any other thread it does nothing by @penguinolog in https://github.com/urwid/urwid/pull/1731
* Add ``launcher_attr_map``, ``launcher_focus_map`` and ``launcher_disabled_map`` to ``DropDown`` and ``ActionMenu`` to style the launcher alone by @penguinolog in https://github.com/urwid/urwid/pull/1733

Bug fixes 🕷
++++++++++++

Displays
^^^^^^^^
* Do not read the environment variables that name a terminal (``COLORTERM``, ``VTE_VERSION``, ``KONSOLE_VERSION``, ``TERM_PROGRAM``, ``LC_TERMINAL``, ``WT_SESSION``, ``ConEmu*`` and similar): a terminal or multiplexer started inside another one inherits them, so rxvt or GNU screen started from VTE, VS Code or Windows Terminal was sent 24-bit colours and underline styles it does not draw. The startup guess comes from TERM, terminfo, the Windows version and ``NO_COLOR``, ``FORCE_COLOR`` and ``CLICOLOR``; the terminal's own XTGETTCAP, XTVERSION and colour probe replies raise it. The XTVERSION replies of tmux and xterm.js mean 24-bit colours by @penguinolog in https://github.com/urwid/urwid/pull/1734
* End a raw screen stop on a hung-up terminal as a full stop, so a later start no longer writes the reset sequences of the ended run or keeps the kitty keyboard protocol off by @penguinolog in https://github.com/urwid/urwid/pull/1735

Terminal widget
^^^^^^^^^^^^^^^
* End an XTGETTCAP reply with a semicolon only where xterm does, after a name it does not answer, and take LS2, LS3, SS2, SS3, the locking shifts to GR, DECRQM for ANSI modes, the page in DECXCPR, DECRQPSR, DECRSPS, DECRQUPSS and DECRQDE from the conformance levels xterm takes them from by @penguinolog in https://github.com/urwid/urwid/pull/1735

Widgets
^^^^^^^
* Draw the ``DropDown`` and ``ActionMenu`` launcher with ``attr_map``, or ``focus_map`` while focused; a read-only launcher is drawn with ``disabled_map`` alone by @penguinolog in https://github.com/urwid/urwid/pull/1733
* Keep the ``GridFlow`` cursor column inside the focus cell when moving up and down, as a ``Pile`` of ``Columns`` does, instead of jumping to the centre of a cell without its own ``get_pref_col()`` by @penguinolog in https://github.com/urwid/urwid/pull/1738
* Reuse the cached ``GridFlow`` display widget, which was rebuilt on every call except at the width laid out by the constructor by @penguinolog in https://github.com/urwid/urwid/pull/1736
* A ``GridFlow`` cell 0 columns wide adds no divider to its row and opens no empty row, so right-aligned and centred rows are no longer shifted and ``pack(())`` is no longer too wide by @penguinolog in https://github.com/urwid/urwid/pull/1740

Documentation 🕮
++++++++++++++++
* List only the ``Terminal`` widget as unsupported on Windows, document ``TermCanvas``, ``TermCharset`` and ``TermModes`` in the reference, and say that output in an encoding that switches character sets with escape sequences, such as ISO-2022-JP, has to be converted before it reaches the terminal widgets by @penguinolog in https://github.com/urwid/urwid/pull/1732 and https://github.com/urwid/urwid/pull/1735

**Full Changelog**: https://github.com/urwid/urwid/compare/5.2.0...5.2.1

Urwid 5.2.0
============

2026-11-24

Major features 🗹
+++++++++++++++++

Displays
^^^^^^^^
* Draw every ``AttrSpec`` on every display: a colour keeps its kind (basic, 88- or 256-colour entry, RGB) through layering and ``copy_modified()``, and each display converts the result once to the colours it draws. The raw display no longer writes a 24-bit colour to a terminal that cannot draw it or an 88-colour entry as the 256-colour entry of that number, curses draws the nearest of its 8 colours instead of the default pair, and the HTML and web displays keep every colour by @penguinolog in https://github.com/urwid/urwid/pull/1728
* Add underline styles and underline colours: ``AttrSpec`` takes ``'double underline'``, ``'curly underline'``, ``'dotted underline'``, ``'dashed underline'`` and ``underline_color=``; the raw display writes SGR 4:n and SGR 58 where the terminal draws them (``Screen(underline_styles=None)`` detects it from terminfo and the terminal's version variables), the web displays draw them as text decoration, and curses draws a single underline, requested in https://github.com/urwid/urwid/issues/976 by @penguinolog in https://github.com/urwid/urwid/pull/1706 and https://github.com/urwid/urwid/pull/1726
* Learn the terminal's capabilities from the terminal itself: at start the raw display asks for XTGETTCAP (``colors``, ``RGB``, ``Tc``, ``Smulx``, ``Setulc``), XTVERSION and the default colours (OSC 10 and 11, kept in ``Screen.terminal_default_colors``), and confirms the colour depth with a DECRQSS rendition probe. A reply only raises what TERM, terminfo and the environment gave, and never overrides the application, ``NO_COLOR``, ``CLICOLOR`` or ``FORCE_COLOR`` by @penguinolog in https://github.com/urwid/urwid/pull/1726 and https://github.com/urwid/urwid/pull/1728
* Add ``Screen(alternate_scroll=...)`` for DEC private mode 1007, where the mouse wheel on the alternate screen arrives as cursor keys; stop restores the state the terminal reported by @penguinolog in https://github.com/urwid/urwid/pull/1706
* Keep the raw ``Screen`` terminal settings in one frozen ``TerminalProperties``, with a new ``hyperlinks`` field; the attributes of the same names still read and replace its fields by @penguinolog in https://github.com/urwid/urwid/pull/1706

Terminal widget and ``TerminalOutput``
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
* Add ``TerminalOutput``: a terminal widget fed by the application through ``write()``, with no child process, for captured output, recordings and generated text with colours and cursor control, also on Windows; see ``examples/terminal_output.py``. Fixes https://github.com/urwid/urwid/issues/1120 by @penguinolog in https://github.com/urwid/urwid/pull/1664 and https://github.com/urwid/urwid/pull/1680
* Move ``TermCanvas`` out of ``urwid.vterm``: ``urwid`` exports ``TermCanvas``, ``TermCharset`` and ``TermModes`` on every platform, while ``Terminal`` stays POSIX-only by @penguinolog in https://github.com/urwid/urwid/pull/1661
* Emulate a VT420 as xterm does, measured against xterm 407, with DECSCL selecting levels 61 to 64. The manual lists the remaining differences from xterm by @penguinolog in https://github.com/urwid/urwid/pull/1689, https://github.com/urwid/urwid/pull/1691 and https://github.com/urwid/urwid/pull/1718

  * VT220: G2 and G3 with LS2/LS3 and SS2/SS3, DECSTR, DECRQSS, DECRQM for the ANSI modes, DECNKM and DECBKM by @penguinolog in https://github.com/urwid/urwid/pull/1689
  * VT320: DECRQPSR with DECCIR and DECTABSR, DECRSPS, DECRQUPSS, 96-character sets, the DEC DSR forms and DECXCPR by @penguinolog in https://github.com/urwid/urwid/pull/1690, https://github.com/urwid/urwid/pull/1691 and https://github.com/urwid/urwid/pull/1697
  * VT420: left and right margins (DECLRMM, DECSLRM), the rectangle operations DECFRA, DECERA, DECCRA, DECCARA, DECRARA and DECSACE, the column operations DECIC, DECDC, DECBI and DECFI, DECRQCRA with xterm's checksum, DECRQDE, and SL and SR by @penguinolog in https://github.com/urwid/urwid/pull/1691, https://github.com/urwid/urwid/pull/1693, https://github.com/urwid/urwid/pull/1695 and https://github.com/urwid/urwid/pull/1718
  * Protected characters: DECSCA, SPA and EPA, with the selective erases DECSED, DECSEL and DECSERA by @penguinolog in https://github.com/urwid/urwid/pull/1694 and https://github.com/urwid/urwid/pull/1696
  * SU and SD, REP, CHT and CBT, XTVERSION, XTWINOPS 14 and 18, and XTGETTCAP by @penguinolog in https://github.com/urwid/urwid/pull/1697 and https://github.com/urwid/urwid/pull/1706

* Give wide characters two cells and grapheme clusters their own cell, measured with urwid's width calculation, so the rest of the row is no longer drawn shifted by @penguinolog in https://github.com/urwid/urwid/pull/1696 and https://github.com/urwid/urwid/pull/1698
* Draw the DECSCUSR cursor shape in the widget, in the OSC 12 cursor colour where the child sets one by @penguinolog in https://github.com/urwid/urwid/pull/1691 and https://github.com/urwid/urwid/pull/1727
* Add ``Terminal(term="xterm-256color")`` and ``TerminalOutput(term=...)``: the child gets xterm's keys and parsing rules, OSC 4, 10 to 12 and 104, 110 to 112 colours, and ``rgbi:`` colour specifications; the default ``term="linux"`` takes the Linux console palette sequences. Queries of the default colours are answered with the outer terminal's by @penguinolog in https://github.com/urwid/urwid/pull/1725, https://github.com/urwid/urwid/pull/1726 and https://github.com/urwid/urwid/pull/1727
* Send focus changes (mode 1004) and the mouse wheel as cursor keys (mode 1007) to the child, and add ``Terminal(pass_signal_keys=False)`` to leave the signal keys of the outer terminal alone by @penguinolog in https://github.com/urwid/urwid/pull/1706
* Add ``scroll_on_output`` to ``Terminal`` and ``TermCanvas``: by default output returns a scrolled-back view to the bottom, as xterm does; ``False`` keeps the view on the lines it shows by @penguinolog in https://github.com/urwid/urwid/pull/1663
* ``AnsiParser`` and ``ANSIText`` count columns in screen cells, read SGR colon sub-parameters, underline styles and colours, and take HPA, HPR, CHT, CBT, DECFI and REP; ``parse_sgr_parameters()`` and ``split_sgr_parameters()`` are public by @penguinolog in https://github.com/urwid/urwid/pull/1705, https://github.com/urwid/urwid/pull/1706, https://github.com/urwid/urwid/pull/1713 and https://github.com/urwid/urwid/pull/1717
* Rework ``examples/terminal.py`` with ``--display raw|curses|websocket`` and ``--term`` by @penguinolog in https://github.com/urwid/urwid/pull/1706 and https://github.com/urwid/urwid/pull/1728

``ActionMenu``
^^^^^^^^^^^^^^
* Add ``ActionMenu`` and ``MenuItem``: a pop-up list of actions opened from a label or any widget, with separators, disabled items, accelerator keys, a key column, submenus beside their row, a box and a scroll bar; choosing an item sends ``"action"`` by @penguinolog in https://github.com/urwid/urwid/pull/1675
* Add ``ActionMenu(placement="center")``, ``ActionMenu(pass_arrows_below=True)`` for a menu bar, ``ActionMenu.open_at()`` for a context menu, and ``scrollbar_`` options for ``ActionMenu`` and ``DropDown`` by @penguinolog in https://github.com/urwid/urwid/pull/1678, https://github.com/urwid/urwid/pull/1702 and https://github.com/urwid/urwid/pull/1704
* Add ``DropDown(border=True)``, separators (``None`` in ``options``) and ``DropDown(disabled=..., disabled_map=...)``; a read-only drop-down is drawn with ``disabled_map`` by @penguinolog in https://github.com/urwid/urwid/pull/1675 and https://github.com/urwid/urwid/pull/1681
* Add the pop-up parts the menu is built from: ``PopUpLauncher(signal_open_close=True)`` with ``"open"`` and ``"close"`` signals, the horizontal anchor ``anchor_width`` and ``anchor_side``, and ``Widget.request_focus()`` to move the focus from any mouse event by @penguinolog in https://github.com/urwid/urwid/pull/1674

``Table``
^^^^^^^^^
* Make ``Table`` and ``TableRow`` containers: focus paths go through the focused row to its cell, and ``table[row][cell]`` gives the cell by @penguinolog in https://github.com/urwid/urwid/pull/1651
* Add a sortable header: ``Table(sortable=True)``, ``Table.sort()``, the ``"header activated"`` signal, ``sort_marks``, ``header_focus_attr``, ``header_column`` and ``forget_header_column()`` by @penguinolog in https://github.com/urwid/urwid/pull/1683 and https://github.com/urwid/urwid/pull/1723
* Add ``TableColumn.priority`` for the order columns are hidden in, ``TableColumn.key`` and ``TableLayout.column_order`` to show, hide and reorder columns of a built table, and ``TableColumn(min_width=WHSettings.PACK)`` to keep a column whole by @penguinolog in https://github.com/urwid/urwid/pull/1684, https://github.com/urwid/urwid/pull/1685 and https://github.com/urwid/urwid/pull/1723
* Send ``"edge reached"`` from ``Table``, and add ``Table(home_end=...)`` by @penguinolog in https://github.com/urwid/urwid/pull/1688 and https://github.com/urwid/urwid/pull/1721

Breaking Changes ⚠
++++++++++++++++++
* Return a C1 control character read from input as its value in angle brackets, such as ``'<133>'``, instead of the raw character that ``Edit`` took as typed text; ``Terminal`` still passes it to its child by @penguinolog in https://github.com/urwid/urwid/pull/1699
* ``urwid.vterm`` no longer has the names it only imported (``AttrSpec``, ``Canvas``, ``util`` and others); a star import gives its new ``__all__`` by @penguinolog in https://github.com/urwid/urwid/pull/1661
* The ``Terminal`` widget answers device attribute queries as a VT420 instead of a VT102, so a child program may use more of the terminal by @penguinolog in https://github.com/urwid/urwid/pull/1689, https://github.com/urwid/urwid/pull/1691 and https://github.com/urwid/urwid/pull/1718
* The raw ``Screen`` terminal properties cannot be deleted, so ``mock.patch.object()`` cannot patch them by @penguinolog in https://github.com/urwid/urwid/pull/1706

New features 🗹
+++++++++++++++
* Add ``MainLoop(resized=..., resize_delay=0.1)`` and ``MainLoop.resized()``: one report once the size settles, also after ``MainLoop.paused()`` by @penguinolog in https://github.com/urwid/urwid/pull/1671
* Add ``ListWalkerHandler`` and ``NotificationsHandler`` in ``urwid.log_handler`` to show log records in a list or in ``Notifications``, and ``Severity.DEBUG`` and ``Severity.CRITICAL`` by @penguinolog in https://github.com/urwid/urwid/pull/1720
* Add the ``"edge reached"`` signal to ``ListBox`` for a list that loads rows on demand by @penguinolog in https://github.com/urwid/urwid/pull/1660
* Add ``ListBox(home_end="selectable")`` and ``ListBox.scroll_to_selectable()``, and ``focus=`` to ``SimpleFocusListWalker`` and ``SimpleFocusDequeWalker`` by @penguinolog in https://github.com/urwid/urwid/pull/1703
* Add ``Columns(shrink_pack=True)`` to narrow ``'pack'`` columns before a column is dropped by @penguinolog in https://github.com/urwid/urwid/pull/1659
* Add ``BarGraph(keep="last")`` to show the newest bars that fit by @penguinolog in https://github.com/urwid/urwid/pull/1676
* Accept ``("relative", n)`` and ``"pack"`` pop-up sizes and aligned positions, and add a pop-up ``margin=`` and ``PopUpTarget.placements``; an invalid size raises ``CanvasError`` by @penguinolog in https://github.com/urwid/urwid/pull/1652 and https://github.com/urwid/urwid/pull/1721
* Validate ``MonitoredFocusDeque`` changes as ``MonitoredFocusList`` changes are, and add ``replace()`` to both by @penguinolog in https://github.com/urwid/urwid/pull/1672

Bug fixes 🕷
++++++++++++

Terminal widget and ``ANSIText``
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
* Decode the child's output as UTF-8 under the ``"utf-8"`` encoding name a UTF-8 locale gives; before, each byte of a non-ASCII character took its own cell by @penguinolog in https://github.com/urwid/urwid/pull/1662
* Drop C1 controls written in UTF-8 instead of sending them to the host terminal, where U+009B became CSI in an ISO-8859 encoding; drop invalid UTF-8, including a lone 0x9B, as xterm does, and refuse an OSC title or link with invalid UTF-8 by @penguinolog in https://github.com/urwid/urwid/pull/1662, https://github.com/urwid/urwid/pull/1680, https://github.com/urwid/urwid/pull/1697 and https://github.com/urwid/urwid/pull/1700
* Write keys, mouse reports and replies to the child without blocking the event loop; a child that sent queries without reading its input stopped the application by @penguinolog in https://github.com/urwid/urwid/pull/1724
* Keep the cursor on its line, the main screen behind the alternate one, and a scrolled-back view on its lines when the screen is resized; keep lines scrolled off a region below the top row out of the scrollback; report no cursor where none is drawn by @penguinolog in https://github.com/urwid/urwid/pull/1663 and https://github.com/urwid/urwid/pull/1666
* Discard DCS, SOS, PM and APC strings instead of drawing them, read ESC sequences with intermediate bytes whole, and ignore DEL between ESC and the backslash of ST, in ``Terminal`` and ``ANSIText`` by @penguinolog in https://github.com/urwid/urwid/pull/1689 and https://github.com/urwid/urwid/pull/1710
* Read SGR colour arguments correctly: ``38;5;11`` no longer switches to the IBM PC character set and ``58;5;196`` no longer turns on blink; ``ANSIText`` skips a private ``CSI ? Pm m`` by @penguinolog in https://github.com/urwid/urwid/pull/1705
* Match xterm in cursor reports in origin mode and in DECSC/DECRC and SCOSC/SCORC, draw erased cells with the colours only, keep a pending wrap on HT, end it on ICH and DCH, move the cursor to the first column on IL and DL, erase the whole screen with ED 0 and ED 1 in origin mode, keep the saved cursor's character sets when a set is designated after DECSC, and draw a decoded character whose byte is 0x9B as a cell by @penguinolog in https://github.com/urwid/urwid/pull/1663, https://github.com/urwid/urwid/pull/1689, https://github.com/urwid/urwid/pull/1690, https://github.com/urwid/urwid/pull/1692, https://github.com/urwid/urwid/pull/1694, https://github.com/urwid/urwid/pull/1705 and https://github.com/urwid/urwid/pull/1718
* Answer DECRQM for the private modes the widget recognises or keeps permanently reset or set, such as 12, 1015, 1036 and 1039, instead of reporting them unknown by @penguinolog in https://github.com/urwid/urwid/pull/1697 and https://github.com/urwid/urwid/pull/1705
* Follow the Linux console in display control mode, in SO and SI, in DECRC and inside the palette sequence, so ncurses programs such as whiptail and mc draw their lines under ``TERM=linux`` by @penguinolog in https://github.com/urwid/urwid/pull/1724
* ``ANSIText``: a tab moves the cursor instead of writing spaces over the text, a horizontal move with a private marker is skipped, C1 controls are dropped from the text, and the padding limit no longer depends on how the input was split into ``feed()`` calls by @penguinolog in https://github.com/urwid/urwid/pull/1709 and https://github.com/urwid/urwid/pull/1717

Displays
^^^^^^^^
* Undo a failed screen start and leave the screen stopped; on Windows a failed ``SetConsoleMode`` was followed by escape sequences printed as text, and the console modes are now restored with their results checked by @penguinolog in https://github.com/urwid/urwid/pull/1680 and https://github.com/urwid/urwid/pull/1729
* Keep a sequence cut short at the end of the input, such as a lone Esc, for the next ``get_input()`` call, so it arrives on the raw screen; bound the resize throttle by ``max_wait``, and use the ``max_wait`` set last by @penguinolog in https://github.com/urwid/urwid/pull/1669
* Read a Primary DA reply with an empty parameter, as kitty sends it; before, the reply arrived as a key and kitty's keyboard protocol was not detected by @penguinolog in https://github.com/urwid/urwid/pull/1728
* Repaint when a raw ``Screen`` terminal property such as ``colors`` is assigned by @penguinolog in https://github.com/urwid/urwid/pull/1728
* Take the terminal's bottom row again when a stopped raw screen restarts after a resize by @penguinolog in https://github.com/urwid/urwid/pull/1729
* Read the terminal size as unsigned, so a size above 32767 is not negative by @penguinolog in https://github.com/urwid/urwid/pull/1670
* Compare TERM names for fbterm, ansi and vt100 without regard to case by @penguinolog in https://github.com/urwid/urwid/pull/1680
* Accept every Python name for UTF-8 in ``set_encoding()``, such as ``"utf_8"`` and ``"cp65001"`` by @penguinolog in https://github.com/urwid/urwid/pull/1667
* Name colour 0 of the 88-colour mode (``"h0"``), and correct the RGB value of 256-colour entry 245 by @penguinolog in https://github.com/urwid/urwid/pull/1705 and https://github.com/urwid/urwid/pull/1724
* Blink only the text on the web displays, and define the blink animation in an HTML fragment by @penguinolog in https://github.com/urwid/urwid/pull/1705 and https://github.com/urwid/urwid/pull/1729

Web display
^^^^^^^^^^^
* Never block on a keystroke request: answer 404 for an input pipe with no reader or a screen that exits during the request, 429 for a full pipe, which the page retries, and 413 for a body that would not be written whole by @penguinolog in https://github.com/urwid/urwid/pull/1673 and https://github.com/urwid/urwid/pull/1729
* Give the daemon descriptors 0 to 2, and resolve a relative ``pipe_dir`` by @penguinolog in https://github.com/urwid/urwid/pull/1729

Widgets and containers
^^^^^^^^^^^^^^^^^^^^^^
* Accept relative pop-up sizes again, which raised ``TypeError`` since 4.0.12, and map ``Filler`` clicks to the rows shown after a cursor trim by @penguinolog in https://github.com/urwid/urwid/pull/1652
* Match a pop-up anchor height to its own pop-up, so a pop-up without an anchor is not placed by another one's by @penguinolog in https://github.com/urwid/urwid/pull/1674
* Enter a ``Table`` at its first or last selectable cell from a parent with select navigation by @penguinolog in https://github.com/urwid/urwid/pull/1651
* An ``int`` ``min_width`` no longer widens a ``Table`` PACK column wider than its cells by @penguinolog in https://github.com/urwid/urwid/pull/1723
* Lay out a ``GridFlow`` fixed size by each cell's own width by @penguinolog in https://github.com/urwid/urwid/pull/1668
* Keep the ``LineBox`` title attribute in ``set_title()`` by @penguinolog in https://github.com/urwid/urwid/pull/1657
* Focus the last item when extending an empty ``MonitoredFocusDeque`` or ``SimpleFocusDequeWalker``, as the list versions do by @penguinolog in https://github.com/urwid/urwid/pull/1672
* Raise ``ValueError`` instead of ``OverflowError`` for a ``Notifications`` timeout too large for a float by @penguinolog in https://github.com/urwid/urwid/pull/1680

Event loops
^^^^^^^^^^^
* Refuse a nested ``MainLoop.run()`` on loops that cannot nest before it stops the outer run, and raise from ``call_from_thread()`` only for a call that was dropped by @penguinolog in https://github.com/urwid/urwid/pull/1658
* Track alarms that fired or were cancelled natively in the GLib, Tornado and Trio loops, and remove Trio alarms and watches before the loop starts by @charan-rathore in https://github.com/urwid/urwid/pull/1653 and https://github.com/urwid/urwid/pull/1677, and @penguinolog in https://github.com/urwid/urwid/pull/1655 and https://github.com/urwid/urwid/pull/1656

Optimizations 🛠
+++++++++++++++
* Run ``AnsiParser`` and the ``Terminal`` widget on one shared escape-sequence state machine: ``parse_ansi_text()`` takes about 25% less time on program output, ``TermCanvas.addstr()`` 14% to 37% less by @penguinolog in https://github.com/urwid/urwid/pull/1711 and https://github.com/urwid/urwid/pull/1712

Refactoring 🔧
+++++++++++++++
* Split ``canvas``, ``ansi_parser``, ``display.escape``, ``display.common`` and the raw display base into packages of private modules; every released name stays importable from its old path, and the classes report their new modules in ``__module__`` by @penguinolog in https://github.com/urwid/urwid/pull/1707 and https://github.com/urwid/urwid/pull/1708

Documentation 🕮
++++++++++++++++
* Document where the ``Terminal`` widget follows xterm and the Linux console and where it differs, how it joins grapheme clusters, and testing pop-ups through a ``PopUpTarget`` by @penguinolog in https://github.com/urwid/urwid/pull/1706, https://github.com/urwid/urwid/pull/1718, https://github.com/urwid/urwid/pull/1721 and https://github.com/urwid/urwid/pull/1724
* Document the per-call cost of the ``rle_*`` helpers and correct what the window size report limit prevents by @penguinolog in https://github.com/urwid/urwid/pull/1670 and https://github.com/urwid/urwid/pull/1680

**Full Changelog**: https://github.com/urwid/urwid/compare/5.1.3...5.2.0

Urwid 5.1.3
============

2026-11-12

Breaking Changes ⚠
++++++++++++++++++
* Drop the experimental GraalPy support: the GraalPy 3.12 and 3.13 test environments, the classifier and the documentation entries are removed, and the workarounds for GraalPy are removed from the library. A failure that only GraalPy shows is no longer treated as a bug by @penguinolog in https://github.com/urwid/urwid/pull/1648

New features 🗹
+++++++++++++++
* Add ``MonitoredFocusDeque.set_focus_moved_callback()``, so ``MonitoredFocusDeque`` and ``SimpleFocusDequeWalker`` report a focus change as ``MonitoredFocusList`` does by @penguinolog in https://github.com/urwid/urwid/pull/1633
* Add the ``"postchange"`` signal to ``DropDown``: it is sent with the previous index once ``selected`` and the label show the new option, while ``"change"`` is still sent before the selection changes by @penguinolog in https://github.com/urwid/urwid/pull/1634
* Support in-band resize notifications (DEC private mode 2048): a resize keeps its place among the keys and reaches the program over links that carry no ``SIGWINCH``, such as a serial console or telnet. Add ``in_band_resize`` to the raw and curses ``Screen``, accept the mode and answer ``DECRQM`` in the ``Terminal`` widget, and report a Windows console resize in order with the input by @penguinolog in https://github.com/urwid/urwid/pull/1643

Deprecations ⚡
+++++++++++++++
* Deprecate ``TermCanvas.reverse_video()`` with ``PendingDeprecationWarning``, for removal in 8.0. DECSCNM is now a flag applied when the content is drawn instead of a rewrite of every cell, so a child program that toggles the mode no longer stalls the event loop by @penguinolog in https://github.com/urwid/urwid/pull/1641

Bug fixes 🕷
++++++++++++
* Notify list consumers when a sort that fails part-way has already changed the order of the items by @charan-rathore in https://github.com/urwid/urwid/pull/1636
* Start the gpm helper only when the raw screen reads a virtual console (``/dev/tty1`` to ``/dev/tty63``, also through ``/dev/tty`` or ``/dev/console``); on a pseudo-terminal it no longer takes over the mouse of the host's console by @penguinolog in https://github.com/urwid/urwid/pull/1644
* Read CGI web display requests by ``CONTENT_LENGTH`` instead of until the end of input, which could block forever; answer ``400 Bad Request`` to a request that cannot be decoded or whose length is invalid or over the limit by @penguinolog in https://github.com/urwid/urwid/pull/1645
* Stop terminal reports that no input filter took from raising ``TypeError`` in ``MainLoop.process_input()``; the curses display drops terminal query replies by @penguinolog in https://github.com/urwid/urwid/pull/1647
* Report a window resize after the input typed before it, so that input is no longer handled at the new layout by @penguinolog in https://github.com/urwid/urwid/pull/1640
* Bound and validate CGI web display keyboard input: drop lines longer than ``MAX_LINE_LENGTH`` and lines that are not key names, send whole column counts from the page, and keep client text out of the debug log by @penguinolog in https://github.com/urwid/urwid/pull/1642

Optimizations 🛠
+++++++++++++++
* Decode terminal input in linear time: decoding a 64 KiB burst took seconds and now takes milliseconds (about 92% to 99.8% less time), reported by lanjianchun by @penguinolog in https://github.com/urwid/urwid/pull/1640
* Speed up cursor seeks in ASCII text (``calc_string_text_pos()``), about 99% less time by @dexhunter in https://github.com/urwid/urwid/pull/1639
* Decompose nested tag markup in linear time: markup 800 levels deep takes about 90% less time by @penguinolog in https://github.com/urwid/urwid/pull/1646

Documentation 🕮
++++++++++++++++
* Document the CGI web display limits in the reference and ``SECURITY.md``, and where the Linux console mouse reaches the raw screen by @penguinolog in https://github.com/urwid/urwid/pull/1642, https://github.com/urwid/urwid/pull/1644 and https://github.com/urwid/urwid/pull/1645

**Full Changelog**: https://github.com/urwid/urwid/compare/5.1.2...5.1.3

Urwid 5.1.2
============

2026-11-11

New features 🗹
+++++++++++++++
* Add ``CheckBox.Symbols.MIDDLE_DOT``, ``FISHEYE`` and ``CIRCLED_SLASH`` by @penguinolog in https://github.com/urwid/urwid/pull/1631

Bug fixes 🕷
++++++++++++
* Handle mouse input on the FreeBSD console: the curses screen no longer stops on a ``KEY_MOUSE`` with no matching event, and the raw screen drops an X10 mouse report that vt(4) cuts short instead of reading the next report as its coordinate by @penguinolog in https://github.com/urwid/urwid/pull/1630
* Stop ``AsyncioEventLoop`` from retaining alarms cancelled natively with ``handle.cancel()``; ``remove_alarm()`` returns ``False`` for such an alarm by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1458, adopted by @charan-rathore in https://github.com/urwid/urwid/pull/1628

Documentation 🕮
++++++++++++++++
* Document when ``CheckBox`` and ``RadioButton`` send ``change`` and ``postchange``, what each passes, and the order of signals when a ``RadioButton`` selection moves by @maruixin-kls in https://github.com/urwid/urwid/pull/1291
* List what each FreeBSD console delivers as mouse input by @penguinolog in https://github.com/urwid/urwid/pull/1630
* Name the default Linux console fonts in the coverage notes of the widget symbol sets by @penguinolog in https://github.com/urwid/urwid/pull/1631

New Contributors
++++++++++++++++
* @maruixin-kls made their first contribution in https://github.com/urwid/urwid/pull/1291


**Full Changelog**: https://github.com/urwid/urwid/compare/5.1.1...5.1.2

Urwid 5.1.1
============

2026-11-10

Breaking Changes ⚠
++++++++++++++++++
* ``CheckBox(checked_symbol=...)`` is keyword-only: passing it as the sixth positional argument raises ``TypeError`` by @penguinolog in https://github.com/urwid/urwid/pull/1603
* The WebSocket display allows up to 223 columns and 223 rows by default, up from 200 columns and 100 rows; pass ``max_cols`` and ``max_rows`` to keep the old limits by @penguinolog in https://github.com/urwid/urwid/pull/1608

New features 🗹
+++++++++++++++

Layout and sizing
^^^^^^^^^^^^^^^^^
* Add ``shrink_to_fit=True`` to ``Overlay``, ``Filler`` and ``OverlayStack.open()``: a ``'pack'`` top widget or body taller than the screen that also supports BOX sizing is rendered as a box at the rows available instead of being cut off at the bottom, so a dialog keeps its border and buttons by @penguinolog in https://github.com/urwid/urwid/pull/1624
* Add ``ListBox(flow=True)``: the list reports FLOW sizing over a body that knows its length, so a dialog takes the rows of its content and scrolls only when the screen is too short by @penguinolog in https://github.com/urwid/urwid/pull/1625
* Accept a flow size in ``Frame`` when its body does, and add ``Frame(flow=True)`` to report FLOW sizing over such a body by @penguinolog in https://github.com/urwid/urwid/pull/1626
* Add ``Frame(min_body_rows=..., trim_first=...)`` to choose which part of a ``Frame`` keeps its rows on a short screen by @penguinolog in https://github.com/urwid/urwid/pull/1627
* Raise ``WidgetSizingError`` naming the widget, the size and the sizing modes it supports when a widget gets a size it cannot handle, instead of an unrelated ``ValueError`` or ``AttributeError`` from deep inside urwid; it subclasses the exception it replaces by @penguinolog in https://github.com/urwid/urwid/pull/1612

Widgets
^^^^^^^
* Add ``ListBox.set_scrollpos()`` to scroll the view to an exact row, and ``wheel="view"`` for ``ListBox``, ``TreeListBox`` and ``Table``, where the mouse wheel scrolls the view rather than moving the focus by @penguinolog in https://github.com/urwid/urwid/pull/1616
* Add ``Table(footer=...)`` for a row below the body, and ``header_drop`` / ``footer_drop`` thresholds that give the body room on a short screen by @penguinolog in https://github.com/urwid/urwid/pull/1609
* Add ``Table.set_focus(position, coming_from=...)``, and ``unfocused_focus_attr_func=`` to compute the unfocused focus attribute per child in ``Pile``, ``Columns``, ``GridFlow``, ``ListBox``, ``Tabs`` and ``Table`` by @penguinolog in https://github.com/urwid/urwid/pull/1615
* Pass ``ScrollBar`` options to ``Table`` as ``scrollbar_<name>`` keywords by @penguinolog in https://github.com/urwid/urwid/pull/1601
* Add ``unchecked_symbol=`` and ``mixed_symbol=`` to ``CheckBox``, all three symbol keywords to ``RadioButton``, ``CheckBox.Symbols`` with common state marks, and more ``ScrollBar`` symbols by @penguinolog in https://github.com/urwid/urwid/pull/1603

Displays
^^^^^^^^
* Add mouse input to the WebSocket display, and ``max_cols`` / ``max_rows`` to its ``Screen()`` and ``html_page()`` by @penguinolog in https://github.com/urwid/urwid/pull/1608

Testing helpers
^^^^^^^^^^^^^^^
* Add ``urwid.testing.VirtualClockEventLoop``, whose alarms fire on a clock the test advances, and ``urwid.testing.attrs_for_text()`` by @penguinolog in https://github.com/urwid/urwid/pull/1620
* Add ``VirtualClockEventLoop.run_until_idle()`` to run every pending alarm and readable watched file and then return by @penguinolog in https://github.com/urwid/urwid/pull/1621
* Add ``ScriptedScreen(inputs=None)``, a screen that feeds no input and keeps a started loop running for ``run_until_idle()`` by @penguinolog in https://github.com/urwid/urwid/pull/1622

Bug fixes 🕷
++++++++++++
* Return Enter and Space from ``Table`` to the enclosing widget unless an ``"activate"`` handler returns a true value; a handler that returns ``None`` no longer consumes the key by @penguinolog in https://github.com/urwid/urwid/pull/1614
* Pass keys to the ``Frame`` body when the header and footer fill the ``Frame`` but ``render()`` still shows a body row by @penguinolog in https://github.com/urwid/urwid/pull/1626
* Draw every line of a ``TextCanvas`` whose ``attr`` or ``cs`` list is shorter than ``text``, such as ``attr=[]``; such lines were counted by ``rows()`` but left out of ``content()`` by @penguinolog in https://github.com/urwid/urwid/pull/1611
* Free a dropped ``Pile``, ``Columns``, ``GridFlow``, ``Tabs`` or ``Table`` without waiting for the cyclic garbage collector by @penguinolog in https://github.com/urwid/urwid/pull/1613

Documentation 🕮
++++++++++++++++
* Remove Python 2 leftovers and correct manual and reference statements that no longer matched the code by @penguinolog in https://github.com/urwid/urwid/pull/1604
* List which members of each widget symbol set the default console fonts display by @penguinolog in https://github.com/urwid/urwid/pull/1610
* Document the ``TextCanvas`` attribute and character set runs, and show the source of each example program by @penguinolog in https://github.com/urwid/urwid/pull/1611


**Full Changelog**: https://github.com/urwid/urwid/compare/5.1.0...5.1.1

Urwid 5.1.0
============

2026-11-06

Security fixes 🛡
+++++++++++++++++
* Keep web display sessions private to their user: the session id was the name of a FIFO in the shared ``pipe_dir``, so any local user could list it, type into another user's application and read its screen. Session files now live in a ``0700`` directory per user under hashed names, the daemon runs with ``umask 077``, and ``max_clients`` counts only the user's own sessions (GHSA-xm5p-pwm6-5w65) by @penguinolog in https://github.com/urwid/urwid/security/advisories/GHSA-xm5p-pwm6-5w65
* Keep control characters of a ``Terminal`` child off the host terminal: a child that selected the IBM PC character set could run OSC 52, OSC 2 or CSI commands on the host terminal through a UTF-8 encoded C1 control; also see "Bug fixes" below: Harden the displays against hostile input and failed start or stop by @penguinolog in https://github.com/urwid/urwid/pull/1599
* Stop buffering an over-long DECRPM reply from terminal input, which grew memory without limit and took quadratic time, and apply a DECRPM reply only as the answer to a query the raw display sent, so pasted text shaped like a reply cannot switch terminal modes by @penguinolog in https://github.com/urwid/urwid/pull/1599

Major features 🗹
+++++++++++++++++
* Add ``Table``: a fixed header over a scrolling body of rows whose columns share their widths, with ``TableColumn`` (packed, given or weighted width, per-column attribute map), ``TableRow`` and ``TableLayout`` for shared widths outside a ``Table`` by @penguinolog in https://github.com/urwid/urwid/pull/1550 and https://github.com/urwid/urwid/pull/1559
* Add ``Tabs``: a row of tab labels over the selected tab's body, with overflow markers, an optional underline row, the ``Command.NEXT_TAB`` and ``Command.PREVIOUS_TAB`` commands and the ``"focus changed"`` signal by @penguinolog in https://github.com/urwid/urwid/pull/1566 and https://github.com/urwid/urwid/pull/1594
* Add ``Edit(placeholder=...)``, whole-value validation (``validator=``, ``Severity``, ``ValidationMessage``, the ``"validation"`` signal) and completion (``text_completer=``, the ``"completion_cycle"`` signal) by @penguinolog in https://github.com/urwid/urwid/pull/1561
* Add readline editing commands and ``CommandMap.bind_readline()``, ``Edit(undo_limit=...)`` with undo and redo, and ``Edit(kill_buffer=...)`` with yank by @penguinolog in https://github.com/urwid/urwid/pull/1565
* Keep the focus child marked while a container is unfocused: ``Pile``, ``Columns``, ``ListBox`` and ``GridFlow`` take ``unfocused_focus_attr=`` by @penguinolog in https://github.com/urwid/urwid/pull/1549
* Add ``get_running_loop()`` and ``get_running_loop_or_none()`` for the ``MainLoop`` of the current thread and task; a ``Terminal`` built without ``main_loop=`` watches its pty on the running loop and shows the child's output by @penguinolog in https://github.com/urwid/urwid/pull/1569

New features 🗹
+++++++++++++++
* Add ``MainLoop.call_from_thread()`` to run a callback on the loop thread from another thread or a signal handler, and ``MainLoop(poll_interval=...)`` for screens without event loop support, such as curses by @penguinolog in https://github.com/urwid/urwid/pull/1573
* Add a WebSocket display, ``urwid.display.websocket.Screen``, that any HTTP server library can drive, ``GuardedEventLoop`` to keep one application's error off a shared event loop, and ``examples/websocket_tornado.py`` by @penguinolog in https://github.com/urwid/urwid/pull/1597
* Add ``OverlayStack``: nested dialogs over a base widget, optionally closed on Esc or a click outside by @penguinolog in https://github.com/urwid/urwid/pull/1592
* Add ``FilteredListWalker``: a read-only filtered view over a list or deque walker by @penguinolog in https://github.com/urwid/urwid/pull/1593
* Add ``Notifications``: timed messages for a footer or a status line by @penguinolog in https://github.com/urwid/urwid/pull/1572
* Add ``Spinner``: an activity indicator for work without a total by @penguinolog in https://github.com/urwid/urwid/pull/1585
* Send ``"menu"`` from ``Overlay`` when its top widget leaves Esc unhandled by @penguinolog in https://github.com/urwid/urwid/pull/1547
* Close pop-ups and ``Overlay`` dialogs on a click outside them: the ``Overlay`` signal ``"click outside"`` and ``PopUpLauncher(close_on_click_outside=True)``, which ``DropDown`` turns on by @penguinolog in https://github.com/urwid/urwid/pull/1570
* Send ``"focus changed"`` from ``Frame`` by @penguinolog in https://github.com/urwid/urwid/pull/1563
* Add ``RadioButton.selected_button`` by @penguinolog in https://github.com/urwid/urwid/pull/1562
* Add the ``Edit`` signal ``"cancel"``, sent on the menu key (Esc) by @penguinolog in https://github.com/urwid/urwid/pull/1582
* Add ``ListBox(edge="stop")``: Up and Down stop at the ends of the list instead of leaving it by @penguinolog in https://github.com/urwid/urwid/pull/1583
* Add ``TreeWidget.Symbols`` (``TreeSymbols``), tree icons of any width, ``TreeWidget.leaf_icon`` and connector lines by @penguinolog in https://github.com/urwid/urwid/pull/1571
* Add ``MouseButton``: named mouse buttons, including the horizontal wheel and the back and forward buttons by @penguinolog in https://github.com/urwid/urwid/pull/1579
* Add ``Screen.set_title()`` for the terminal window title; the raw display restores the previous title on stop by @penguinolog in https://github.com/urwid/urwid/pull/1578
* Add ``Screen.copy_to_clipboard()`` over OSC 52 by @penguinolog in https://github.com/urwid/urwid/pull/1580
* Add ``InputClosedError``, a ``RuntimeError`` the raw display raises when its input reaches end of file by @penguinolog in https://github.com/urwid/urwid/pull/1581
* Add ``BaseScreen.palette``, a read-only view of the registered palette, and ``register_palette(..., replace=True)`` by @penguinolog in https://github.com/urwid/urwid/pull/1588
* Add hex digits, brackets and math signs to the BigText fonts by @penguinolog in https://github.com/urwid/urwid/pull/1591

Deprecations ⚡
+++++++++++++++
* Deprecate the LCD display module, ``urwid.display.lcd``, for removal in 6.0 by @penguinolog in https://github.com/urwid/urwid/pull/1587

Bug fixes 🕷
++++++++++++

Containers and layout
^^^^^^^^^^^^^^^^^^^^^
* Hide zero-height ``Pile`` rows from the cursor and keys by @charan-rathore in https://github.com/urwid/urwid/pull/1543
* Skip hidden ``Pile`` rows and ``Columns`` columns in focus moves by @penguinolog in https://github.com/urwid/urwid/pull/1545
* Move the ``Columns`` focus only to columns the last layout drew: a ``Columns`` wider than the screen no longer scrolls to a hidden column by keys by @penguinolog in https://github.com/urwid/urwid/pull/1550
* Keep weighted ``Pile`` row heights the same for every focus position, and redraw a container when a child it did not draw changes size by @penguinolog in https://github.com/urwid/urwid/pull/1564
* Redraw widgets when a layout attribute is assigned, such as ``Padding.left`` or ``Overlay.top`` by @penguinolog in https://github.com/urwid/urwid/pull/1546
* Measure a flow-sized ``Overlay`` top widget at the width it is rendered at, so its last rows are no longer cut off; render a fixed-only widget in a given-width ``Padding`` by @penguinolog in https://github.com/urwid/urwid/pull/1596
* Pack and render a fixed-only widget in ``LineBox`` by @penguinolog in https://github.com/urwid/urwid/pull/1590
* Cut a ``LineBox`` title wider than the box with an ellipsis by @penguinolog in https://github.com/urwid/urwid/pull/1548

Widgets, lists and walkers
^^^^^^^^^^^^^^^^^^^^^^^^^^
* Report one focus move when ``ListBox`` completes ``set_focus()`` by @penguinolog in https://github.com/urwid/urwid/pull/1544
* Do not fail when a ``ListBox`` with no rows is drawn or gets a key by @nk-batman21 in https://github.com/urwid/urwid/pull/1552
* Notify after partially extending a monitored deque by @charan-rathore in https://github.com/urwid/urwid/pull/1553
* Draw ``ScrollBar`` end markers only from 4 rows by @penguinolog in https://github.com/urwid/urwid/pull/1558
* Make a ``DropDown`` with a single option read-only by @penguinolog in https://github.com/urwid/urwid/pull/1560
* Clear the group when a ``RadioButton`` is created selected by @penguinolog in https://github.com/urwid/urwid/pull/1577
* Fix ``BarGraph`` rows for interleaved segments of adjacent bars, which raised ``BarGraphError`` or drew the wrong colours by @rahul05ranjan in https://github.com/urwid/urwid/pull/1538

Displays and terminals
^^^^^^^^^^^^^^^^^^^^^^
* Clear ``IEXTEN`` and ``FLUSHO`` in the raw and curses displays, so ctrl v, ctrl o and ctrl y reach the application on macOS and the BSDs by @penguinolog in https://github.com/urwid/urwid/pull/1589
* Keep the closed-input error when the terminal hangs up by @penguinolog in https://github.com/urwid/urwid/pull/1576
* Restore the terminal when a display start or stop fails, stop the curses input spinning once the terminal is gone, keep curses mouse positions past column or row 222, and decode curses mouse events on PyPy; also see "Security fixes" above by @penguinolog in https://github.com/urwid/urwid/pull/1599
* Remove the ``Terminal`` pty watch by its handle, which left the watch registered on tornado and raised ``AttributeError`` on trio by @penguinolog in https://github.com/urwid/urwid/pull/1568
* Run ``watch_file()`` and ``watch_pipe()`` callbacks in the main loop of a screen without event loop support, such as curses by @penguinolog in https://github.com/urwid/urwid/pull/1569
* Let the CF635 LCD screen run under ``MainLoop`` again by @penguinolog in https://github.com/urwid/urwid/pull/1575
* Free an ``Overlay``, ``Frame`` or ``ListBox`` without a cycle collection after its ``contents`` was read, and close only the owned loop when an ``AsyncioEventLoop`` is finalised while another asyncio loop runs by @penguinolog in https://github.com/urwid/urwid/pull/1592

Performance 🛠
++++++++++++++
* Speed up ``Pile`` and ``Columns`` sizing loops (up to 19% less time for ``Pile.rows`` and ``keypress``) by @penguinolog in https://github.com/urwid/urwid/pull/1595
* Speed up ``Pile`` sizing with 0-high rows (27% less time) by @dexhunter in https://github.com/urwid/urwid/pull/1574
* Speed up ``Overlay`` rendering (up to 14% less time for nested dialogs) by @penguinolog in https://github.com/urwid/urwid/pull/1596

Documentation 🕮
++++++++++++++++
* Rebuild the calc example: two tabs, big digits and themes; it replaces ``examples/pop_up.py`` by @penguinolog in https://github.com/urwid/urwid/pull/1598

New Contributors
++++++++++++++++
* @rahul05ranjan made their first contribution in https://github.com/urwid/urwid/pull/1538
* @dexhunter made their first contribution in https://github.com/urwid/urwid/pull/1574


**Full Changelog**: https://github.com/urwid/urwid/compare/5.0.1...5.1.0

Urwid 5.0.1
============

2026-10-29

Bug fixes 🕷
++++++++++++
* Draw false pop-up widgets and fix delegate stub returns by @penguinolog in https://github.com/urwid/urwid/pull/1530
* Move the Edit cursor through set_edit_pos() on up, down, home, end and clicks by @nk-batman21 in https://github.com/urwid/urwid/pull/1531
* Report the wrapped widget's cursor from ScrollBar by @penguinolog in https://github.com/urwid/urwid/pull/1533
* Keep the Edit cursor on grapheme cluster boundaries by @penguinolog in https://github.com/urwid/urwid/pull/1534
* fix: preserve numeric IntegerEdit defaults in non-decimal bases by @charan-rathore in https://github.com/urwid/urwid/pull/1532
* Scroll a decorated widget from ScrollBar by @penguinolog in https://github.com/urwid/urwid/pull/1535
* Tighten IntegerEdit default validation by @penguinolog in https://github.com/urwid/urwid/pull/1536
* Hide zero-width Columns columns from layout, cursor and keys by @penguinolog in https://github.com/urwid/urwid/pull/1540
* Decode unknown CSI keys, versioned Linux console names, palette types by @penguinolog in https://github.com/urwid/urwid/pull/1541


**Full Changelog**: https://github.com/urwid/urwid/compare/5.0.0...5.0.1

Urwid 5.0.0
============

2026-10-28

Breaking Changes ⚠
++++++++++++++++++
* Drop Python 3.9 and 3.10: urwid requires Python 3.11 or newer by @penguinolog in https://github.com/urwid/urwid/pull/1401
* Allow display attributes to inherit colors and settings: canvas content and ``Text.get_text()`` carry ``LayeredAttr`` for nested attributes, custom screens have to call ``BaseScreen.resolve_attr()`` instead of reading the palette, and an attribute an ``AttrMap`` maps to ``None`` shows the map's ``None`` attribute by @penguinolog in https://github.com/urwid/urwid/pull/1409
* 🗹 ``AttrSpec`` foreground and background default to ``'inherit'``; also a new feature, see "Major features" below: Draw OSC 8 hyperlinks from display attributes by @penguinolog in https://github.com/urwid/urwid/pull/1415
* Drop code planned for removal in 5.0: the ``Columns``, ``Pile``, ``GridFlow``, ``Frame`` and ``ListBox`` ``get_focus``/``set_focus`` methods and 1.1-era list attributes, the ``Frame`` header/body/footer getters and setters, ``ListBox.contents()`` called as a method, ``content_delta``, ``shards_delta``, ``shard_cviews_delta``, ``BaseScreen.run_wrapper``, ``font.add_font``, ``WidgetWrap._set_w``, ``AttrWrap.w`` and ``Filler.body``; ``MonitoredDeque.insert()`` with an index without ``__index__`` raises ``TypeError`` by @penguinolog in https://github.com/urwid/urwid/pull/1402
* ⚡ Remove the ``vterm`` escape compatibility constants and plain-tuple ``CSI_COMMANDS`` entries, return ``WHSettings`` members from ``Pile.options()`` for ``'given'`` and ``'weight'``, and require ``typing_extensions`` on Python older than 3.13; also see "Deprecations" below: Unify deprecation warnings and removal versions by @penguinolog in https://github.com/urwid/urwid/pull/1421
* Stop re-exporting unrelated names from ``urwid.graphics`` by @penguinolog in https://github.com/urwid/urwid/pull/1163
* 🗹 ``ANSIText`` keeps bold as a setting of its own: ``ESC[1;31m`` is ``'dark red,bold'``, no longer ``'light red,bold'``; also a new feature, see "New features" below: Read the raw display's attributes back in ANSIText by @penguinolog in https://github.com/urwid/urwid/pull/1502
* 🗹 The raw display can detect more colors than before: the ``colors`` capability of the terminfo entry raises the count (``mintty``, ``vscode`` and others from 16 to 256); also a new feature, see "New features" below: Read colour depth from terminfo in the raw display by @penguinolog in https://github.com/urwid/urwid/pull/1464
* 🗹 Pickles of ``MonitoredList`` written at protocol 2 or higher no longer load in older urwid releases; also a new feature, see "New features" below: Make focus lists and list walkers picklable by @penguinolog in https://github.com/urwid/urwid/pull/1469
* 🕷 ``Terminal`` returns a key with no ``TERM=linux`` form (``shift up``, ``meta f5``, ``focus in``) unhandled instead of typing its name into the child; also bug fixes, see "Bug fixes" below by @luantaraschi in https://github.com/urwid/urwid/pull/1473 and by @penguinolog in https://github.com/urwid/urwid/pull/1498
* Drop GraalPy 3.11 (GraalPy 24): its ``os`` module has no ``O_NOFOLLOW`` and its ASCII and Latin-1 codecs ignore registered error handlers. GraalPy 3.12 stays experimental, and GraalPy 3.13 is listed as experimental too by @penguinolog in https://github.com/urwid/urwid/pull/1510

Major features 🗹
+++++++++++++++++
* ⚠ Draw OSC 8 hyperlinks from display attributes (``Hyperlink``, ``AttrSpec(hyperlink=...)``, ``set_terminal_properties(hyperlinks=True)``); see "Breaking Changes" above by @penguinolog in https://github.com/urwid/urwid/pull/1415
* Parse OSC 8 hyperlinks in ANSIText and Terminal by @penguinolog in https://github.com/urwid/urwid/pull/1419
* Report extended keys via the kitty and modifyOtherKeys protocols: ``Screen(extended_keys=True)`` tells ``ctrl i`` from ``tab`` and ``ctrl enter`` from ``enter``, and adds the ``super`` and ``hyper`` modifiers by @penguinolog in https://github.com/urwid/urwid/pull/1504
* Alternate screen and kitty keyboard protocol in Terminal by @penguinolog in https://github.com/urwid/urwid/pull/1505
* Forward mouse events to the Terminal child by @penguinolog in https://github.com/urwid/urwid/pull/1501
* Add DropDown choice widget and anchored pop-up placement by @penguinolog in https://github.com/urwid/urwid/pull/1471
* Add ``urwid.testing``: render widgets to text and attribute runs, check their sizing, feed keys and mouse events, and run a ``MainLoop`` on ``ScriptedScreen`` without a terminal by @penguinolog in https://github.com/urwid/urwid/pull/1481
* Add ``MainLoop.paused()`` to run another program, such as ``$EDITOR``, in the terminal by @penguinolog in https://github.com/urwid/urwid/pull/1485
* Add tree navigation helpers and keyword-only walker positions by @penguinolog in https://github.com/urwid/urwid/pull/1451
* Add opt-in Tab navigation to standard containers: ``Pile``, ``Columns``, ``Frame``, ``ListBox`` and ``GridFlow`` created with ``select_navigation=True`` move the focus on ``tab``, ``shift tab``, ``ctrl n`` and ``ctrl p``; ``SelectNavigationMixin`` and ``SelectNavigationListContentsMixin`` give other containers the same behaviour by @penguinolog in https://github.com/urwid/urwid/pull/1478

New features 🗹
+++++++++++++++
* Add ScrollBar visible option and fix scrollbar mouse handling by @penguinolog in https://github.com/urwid/urwid/pull/1462
* Add ScrollBar end markers and attributes by @penguinolog in https://github.com/urwid/urwid/pull/1470
* Render ListBox and ScrollBar at a flow size by @penguinolog in https://github.com/urwid/urwid/pull/1488
* ⚠ Read colour depth from terminfo in the raw display, and add ``detect_term_colors()``; see "Breaking Changes" above by @penguinolog in https://github.com/urwid/urwid/pull/1464 and in https://github.com/urwid/urwid/pull/1466
* ⚠ Make focus lists and list walkers picklable; see "Breaking Changes" above by @penguinolog in https://github.com/urwid/urwid/pull/1469
* Add ``set_ascii_fallbacks()`` for characters the encoding rejects by @penguinolog in https://github.com/urwid/urwid/pull/1479
* Add ``CommandMap.bind()`` that refuses a key bound twice by @penguinolog in https://github.com/urwid/urwid/pull/1472
* Accept plain foreground canvases in CanvasOverlay by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1428
* Name DEC private modes and act on DECRQM replies by @penguinolog in https://github.com/urwid/urwid/pull/1500
* ⚠ Read the raw display's attributes back in ANSIText; see "Breaking Changes" above by @penguinolog in https://github.com/urwid/urwid/pull/1502
* Add PopUpLauncher ``close_on_menu``, ``pop_up_widget`` and ``launcher_size`` by @penguinolog in https://github.com/urwid/urwid/pull/1513
* Add ``ListBox.scroll_to_top()``, ``scroll_to_bottom()`` and ``focus_next_match()`` by @penguinolog in https://github.com/urwid/urwid/pull/1514
* Add ``Edit.set_edit_text(..., edit_pos=...)``, the ``Edit`` signal ``"submit"`` and readline editing commands for ``Edit`` by @penguinolog in https://github.com/urwid/urwid/pull/1515
* Add ``follow_end`` to ``SimpleFocusListWalker``, ``SimpleFocusDequeWalker``, ``MonitoredFocusList`` and ``MonitoredFocusDeque`` by @penguinolog in https://github.com/urwid/urwid/pull/1516
* Add ``Text(..., selectable=True)``, ``SelectableIcon(cursor_position=None)`` and ``Button`` ``left``, ``right`` and ``cursor_position`` by @penguinolog in https://github.com/urwid/urwid/pull/1517
* Add ``WidgetDisable(..., disabled=False)`` and a settable ``WidgetDisable.disabled`` property by @penguinolog in https://github.com/urwid/urwid/pull/1518
* ``LineBox`` titles accept text markup: ``LineBox(w, title=[("key", "F1"), " Help"])`` and ``set_title()`` by @penguinolog in https://github.com/urwid/urwid/pull/1519
* Add ``ListBox(..., focus_when_empty=False)``, so an empty list does not take the focus, and an opt-in ``delegate_selectable`` that makes ``ScrollBar`` and ``Scrollable`` report the wrapped widget's ``selectable()`` by @penguinolog in https://github.com/urwid/urwid/pull/1520
* Add the ``Thin5x4Font`` BigText font, letters for ``HalfBlock6x5Font`` and ``HalfBlockHeavy6x5Font``, and the missing ASCII punctuation for every BigText font that has letters by @penguinolog in https://github.com/urwid/urwid/pull/1521
* Add ``Edit(..., max_length=None)`` and a settable ``Edit.max_length`` property: a key that would go over it is returned unhandled, and longer text from the constructor, ``set_edit_text()`` or ``insert_text()``, or a limit below the current text, raises ``ValueError`` by @penguinolog in https://github.com/urwid/urwid/pull/1524
* Add the ``"focus changed"`` signal to ``Pile``, ``Columns`` and ``GridFlow``, sent with the old and the new focus position after the focus moved, and ``MonitoredFocusList.set_focus_moved_callback()`` by @penguinolog in https://github.com/urwid/urwid/pull/1528

Deprecations ⚡
+++++++++++++++
* ⚠ Unify deprecation warnings and removal versions: every deprecation names its removal release, and APIs still used by pudb, mitmproxy, khal, zulip-terminal and others are postponed to 7.0; also removes APIs, see "Breaking Changes" above by @penguinolog in https://github.com/urwid/urwid/pull/1421
* Deprecate a positional ``reverse`` in ``positions()`` of the ``Simple*ListWalker`` and ``Simple*DequeWalker`` classes (removal in 8.0) by @penguinolog in https://github.com/urwid/urwid/pull/1451
* Deprecate the private ``_MOUSE_*_FLAG`` constants in favour of ``MouseBit`` (removal in 6.0) by @penguinolog in https://github.com/urwid/urwid/pull/1500

Bug fixes 🕷
++++++++++++

Text layout and canvas rendering
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
* Do not crash on a zero-width line with clip or ellipsis wrap by @luantaraschi in https://github.com/urwid/urwid/pull/1403
* Do not crash on zero-width text before a break in wrap modes by @penguinolog in https://github.com/urwid/urwid/pull/1404
* Fix ``shard_tail`` gap errors from canvas shards of no rows by @penguinolog in https://github.com/urwid/urwid/pull/1483
* Fix the ListBox ``rows_max`` cache and overlays of rowless canvases by @penguinolog in https://github.com/urwid/urwid/pull/1486
* Keep mixed-width characters in place on the last screen row by @nk-batman21 in https://github.com/urwid/urwid/pull/1506
* Keep zero-width runs and raw sequences intact on the last row by @penguinolog in https://github.com/urwid/urwid/pull/1511

Raw and curses displays
^^^^^^^^^^^^^^^^^^^^^^^
* Fix terminal input after stop and Linux console palette by @penguinolog in https://github.com/urwid/urwid/pull/1463
* Keep mouse tracking across a screen stop and restart by @penguinolog in https://github.com/urwid/urwid/pull/1484
* Fix the swapped 80x24 fallback size in raw displays by @penguinolog in https://github.com/urwid/urwid/pull/1491
* Use and track the visible Windows console window size by @penguinolog in https://github.com/urwid/urwid/pull/1492
* Fix BytesWarning when restoring tty signal keys by @luantaraschi in https://github.com/urwid/urwid/pull/1448
* Fix bytes/str leftovers and typing in displays and event loops by @penguinolog in https://github.com/urwid/urwid/pull/1456
* Fix curses input waits longer than 25.5 seconds by @hengweiyv in https://github.com/urwid/urwid/pull/1394

Escape sequences and key decoding
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
* Fix escape sequence handling in Terminal, ANSIText and raw display by @penguinolog in https://github.com/urwid/urwid/pull/1497
* Strip whole CSI sequences with sub-parameters or intermediate bytes by @nk-batman21 in https://github.com/urwid/urwid/pull/1496
* Decode st Insert and Delete key sequences by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1423
* Decode modified Insert and the remaining xterm keypad keys by @penguinolog in https://github.com/urwid/urwid/pull/1499

Terminal widget
^^^^^^^^^^^^^^^
* Fix vterm hangs, crashes and leaks by @penguinolog in https://github.com/urwid/urwid/pull/1406
* ⚠ Send ESC before the key for meta keys in Terminal; see "Breaking Changes" above by @luantaraschi in https://github.com/urwid/urwid/pull/1473
* ⚠ Send Terminal keys as ``TERM=linux`` defines them; see "Breaking Changes" above by @penguinolog in https://github.com/urwid/urwid/pull/1498
* Cancel a pending wrap when the Terminal cursor moves by @ybai08 in https://github.com/urwid/urwid/pull/1474
* Do not scroll the Terminal region when wrapping below it by @ybai08 in https://github.com/urwid/urwid/pull/1475
* Fix Terminal keypress before the first render by @penguinolog in https://github.com/urwid/urwid/pull/1490

Event loops
^^^^^^^^^^^
* Skip closing an already closed asyncio loop in ``__del__`` by @penguinolog in https://github.com/urwid/urwid/pull/1417
* Log and survive exceptions raised by alarm callbacks by @charan-rathore in https://github.com/urwid/urwid/pull/1418
* Run expired select alarms while input stays readable by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1424
* Run expired ZMQ alarms while input stays readable by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1427
* Fix event loop callback races and idle handling by @penguinolog in https://github.com/urwid/urwid/pull/1461
* Wait for input on a descriptor opened from ``/dev/tty`` on macOS, which ``kqueue`` refuses with ``EINVAL``, in ``SelectEventLoop`` and the raw display by falling back to ``select()`` by @penguinolog in https://github.com/urwid/urwid/pull/1522

Containers, lists and walkers
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
* Use the index protocol in monitored containers by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1441
* Preserve deque walker bounds when copying by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1446
* Preserve focused object identity when sorting by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1454
* Notify after partially extending a list by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1460
* Preserve focus for empty forward slices by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1455
* Preserve nested focus after undirected ListBox jumps by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1425
* Return Tab at the ends of a ``wrap_around`` walker in ListBox by @penguinolog in https://github.com/urwid/urwid/pull/1495
* Keep the correct parent during offscreen tree navigation by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1431
* Fix Columns cursor and positions for hidden columns by @penguinolog in https://github.com/urwid/urwid/pull/1467
* Stop ``base_widget`` at mock objects by @penguinolog in https://github.com/urwid/urwid/pull/1468
* Pickle widgets with protocols 0 and 1 on GraalPy, which built them from ``typing.Generic`` and failed by @penguinolog in https://github.com/urwid/urwid/pull/1510
* Report a ``GridFlow`` mouse event as handled only when a cell handled it or the focus moved, so a parent ``ListBox`` scrolls on the wheel over it; a click on empty space now reaches ``unhandled_input``, as for ``Pile`` and ``Columns`` by @penguinolog in https://github.com/urwid/urwid/pull/1526
* Fix the errors that precise widget typing exposed: ``Frame`` and ``Overlay`` ``get_cursor_coords()`` and ``get_focus_path()`` no longer crash on a missing focus part or a top widget without a cursor, ``Columns.pack(())`` raises ``ColumnsError``, an unknown ``focus_column`` raises ``ValueError``, ``TreeListBox.focus_end()`` and ``Filler.move_cursor_to_coords()`` no longer use the column count as the row count, ``Overlay`` rejects ``clip`` and ``weight`` widths and ``flow`` and ``weight`` heights, and ``Pile`` and ``Columns`` reject a float ``'given'`` amount by @penguinolog in https://github.com/urwid/urwid/pull/1443
* Skip a child sized ``(GIVEN, 0)``, which is not drawn, when the arrow keys or Tab move the focus in ``Pile``, ``Columns`` and ``GridFlow`` by @penguinolog in https://github.com/urwid/urwid/pull/1526

ScrollBar
^^^^^^^^^
* Fix ScrollBar keypress before the first render by @penguinolog in https://github.com/urwid/urwid/pull/1465
* Render ScrollBar with no rows at a size of no rows by @penguinolog in https://github.com/urwid/urwid/pull/1482

Edit widget
^^^^^^^^^^^
* Move the ``Edit`` cursor before ``"postchange"`` is sent for an editing key, through ``set_edit_pos()`` so that an override still sees every move by @penguinolog in https://github.com/urwid/urwid/pull/1523
* Scroll a focused ``Edit`` with ``wrap="ellipsis"`` to the cursor: the row with the cursor is clipped and the other rows keep their ellipsis by @penguinolog in https://github.com/urwid/urwid/pull/1523

Numeric edit widgets
^^^^^^^^^^^^^^^^^^^^
* Accept negative string defaults in IntegerEdit by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1436
* Apply FloatEdit separators to default values by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1434
* Fix FloatEdit exponent defaults and long-value quantization by @charan-rathore in https://github.com/urwid/urwid/pull/1447
* Refuse a second decimal separator in FloatEdit by @nk-batman21 in https://github.com/urwid/urwid/pull/1493
* Keep a lone zero in numeric edit widgets by @nk-batman21 in https://github.com/urwid/urwid/pull/1487
* Trim leading zeros after the minus sign in NumEdit by @penguinolog in https://github.com/urwid/urwid/pull/1489
* Send ``IntEdit`` change signals at most once per key: not again for the leading zeros it removes, and not at all when the text stays the same by @penguinolog in https://github.com/urwid/urwid/pull/1523

Progress bar
^^^^^^^^^^^^
* Preserve Unicode labels in progress bars by @IlyaKhalafi in https://github.com/urwid/urwid/pull/1432
* Fix early completion for very large finite progress values by @charan-rathore in https://github.com/urwid/urwid/pull/1507

BigText fonts
^^^^^^^^^^^^^
* Draw ``0``, ``S``, ``I`` and ``|`` of the BigText fonts apart from ``O``, ``5`` and ``l``, which they matched, and slope the Half Block 5x4 backtick the right way by @penguinolog in https://github.com/urwid/urwid/pull/1521

Other displays and utilities
^^^^^^^^^^^^^^^^^^^^^^^^^^^^
* Send the web display's "polling child" update as UTF-8 bytes, which ``socket.sendall()`` requires, watch the LCD serial port by its ``fileno()``, and stop ``split_repr`` from recursing in subclasses by @penguinolog in https://github.com/urwid/urwid/pull/1410

Documentation 🕮
++++++++++++++++
* Complete the parameter, return, exception and warning fields in docstrings by @penguinolog in https://github.com/urwid/urwid/pull/1494
* Forward the mouse to the child in the terminal demo by @penguinolog in https://github.com/urwid/urwid/pull/1503
* Document receiving Ctrl+S and Ctrl+Q as keys through ``tty_signal_keys(start="undefined", stop="undefined")`` by @penguinolog in https://github.com/urwid/urwid/pull/1293

Refactoring 🛠
++++++++++++++
* Cover all refurb warnings by @penguinolog in https://github.com/urwid/urwid/pull/1185

New Contributors
++++++++++++++++
* @hengweiyv made their first contribution in https://github.com/urwid/urwid/pull/1394
* @IlyaKhalafi made their first contribution in https://github.com/urwid/urwid/pull/1424
* @ybai08 made their first contribution in https://github.com/urwid/urwid/pull/1474
* @nk-batman21 made their first contribution in https://github.com/urwid/urwid/pull/1487


**Full Changelog**: https://github.com/urwid/urwid/compare/4.2.5...5.0.0

Urwid 4.2.5
============

2026-10-05

Deprecations ⚡
+++++++++++++++
* Deprecate non-integer index in deque insert(): ``MonitoredDeque.insert()`` and ``MonitoredFocusDeque.insert()`` warn on an index without ``__index__`` (a float, a ``Decimal``, a numeric string); from version 5.0 such an index raises ``TypeError``, as ``collections.deque.insert()`` does by @penguinolog in https://github.com/urwid/urwid/pull/1399
* ⚡🕷 Deprecate the unused ``_sigcont_handler`` (removal in 5.0); also a bug fix, see "Major bug fixes" below: Do terminal signal work in the input loop, not in handlers by @penguinolog in https://github.com/urwid/urwid/pull/1369

Security fixes 🛡
+++++++++++++++++
* Replace C1 control characters (U+0080-U+009F) in raw display output, so displayed text cannot inject terminal escape sequences such as OSC 52 clipboard writes by @penguinolog in https://github.com/urwid/urwid/pull/1367
* Stop crafted terminal input (a paste with about 1000 ESC bytes, malformed mouse reports, an ESC before a terminal report) from crashing the input parser and ending the main loop by @penguinolog in https://github.com/urwid/urwid/pull/1368
* Read terminal input at most 64 KiB per wake-up, so a fast producer cannot grow memory without bound; also fix ``ValueError`` from ``select()`` on descriptors numbered 1024 or higher by @penguinolog in https://github.com/urwid/urwid/pull/1373
* Limit the memory and time ``ANSIText`` spends on untrusted output (cursor moves, padding, long CSI and OSC sequences); out-of-range SGR colours are ignored instead of raising by @penguinolog in https://github.com/urwid/urwid/pull/1382
* Lay out long text in linear time instead of quadratic time (80000 characters without spaces: 5.4 s -> 65 ms); also fix wrong attribute runs in markup that mixes ``str`` and ``bytes`` by @penguinolog in https://github.com/urwid/urwid/pull/1386
* Stop a masked ``Edit`` from exposing its text in ``repr()`` and in ``ValueError``; refuse control characters as input; stop ``IntEdit`` from accepting more digits than ``int()`` can convert by @penguinolog in https://github.com/urwid/urwid/pull/1387
* Handle very deep and cyclic trees: no ``RecursionError`` on deep trees, ``TreeWidgetError`` instead of an endless loop on a cycle, faster sibling lookup (up to 98% less time), and cached nodes of removed keys are freed by @penguinolog in https://github.com/urwid/urwid/pull/1389
* End an OSC string at an ESC that does not start the terminator, so the text after it can no longer end up in the window title by @penguinolog in https://github.com/urwid/urwid/pull/1392
* Keep zero-width control characters and escape sequences out of drawn text, so untrusted text no longer overflows its column and overwrites the next widget by @penguinolog in https://github.com/urwid/urwid/pull/1398

Major bug fixes 🕷
++++++++++++++++++
* ⚡ Do terminal signal work in the input loop, not in the signal handlers: suspend (SIGTSTP) and resize (SIGWINCH) no longer change the screen and terminal mode at an arbitrary point of a running draw; also deprecates the unused ``_sigcont_handler``, see "Deprecations" by @penguinolog in https://github.com/urwid/urwid/pull/1369
* Fix ``ZMQEventLoop.watch_file()`` with a ZMQ socket (raised ``KeyError``), and remove a watch by either the object or its descriptor number by @penguinolog in https://github.com/urwid/urwid/pull/1371
* Stop ``draw_screen`` from spinning at full CPU forever after the terminal can no longer be written to (hangup, broken pipe) by @penguinolog in https://github.com/urwid/urwid/pull/1375
* Restore the asyncio loop's exception handler after ``run()``, so an unrelated task exception no longer stops the application's own loop by @penguinolog in https://github.com/urwid/urwid/pull/1376
* Fix the Windows console reader: characters outside the BMP no longer end the reader and lose all later input, failed reads no longer spin, and stopping the screen no longer waits up to 5 s by @penguinolog in https://github.com/urwid/urwid/pull/1379
* Fix ``watch_pipe``: no second read task on a pipe that is still readable, no double close of a descriptor that may belong to another file, and no full-CPU spin at end of file (the callback gets ``b""`` once and the watch is removed) by @penguinolog in https://github.com/urwid/urwid/pull/1380
* Fix ``ListBox`` repeating items when a wrapping walker is shorter than the available height (issue #464) by @charan-rathore in https://github.com/urwid/urwid/pull/1381
* Fix ``ListBox`` hangs and slowdowns with many 0-height widgets (up to 98% less time), scrolling keys that never ended on wrapping bodies, ``ListBoxError`` from page up, page down and end, and ``ListBox`` objects kept alive by their walker by @penguinolog in https://github.com/urwid/urwid/pull/1383
* Free widgets that were dropped from the canvas cache: wrappers rebuilt around a cached child (for example ``GridFlow`` display widgets on each focus change) were never freed by @penguinolog in https://github.com/urwid/urwid/pull/1393

Corner case fixes 🕸
++++++++++++++++++++
These problems need an unusual setup, an error path, or input from outside the normal range of values.

* Skip a ready descriptor whose watch was removed or replaced by an earlier callback in the same pass, in ``SelectEventLoop`` and ``ZMQEventLoop`` by @penguinolog in https://github.com/urwid/urwid/pull/1370
* Clean up ``MainLoop`` when its event loop or ``start()`` fails: remove the idle callback and watches, and restore the terminal mode and screen buffer by @penguinolog in https://github.com/urwid/urwid/pull/1374
* Free a dropped raw display screen at once, without waiting for the cyclic garbage collector by @penguinolog in https://github.com/urwid/urwid/pull/1377
* Stop the gpm helper with a timeout (kill it if it does not exit) and tell the event loop when it starts or stops by @penguinolog in https://github.com/urwid/urwid/pull/1378
* Reject infinite, NaN and over-large widths and weights in ``Columns``, and fix overflow errors from widely different weights by @penguinolog in https://github.com/urwid/urwid/pull/1384
* Reject infinite, NaN and over-large sizes in ``Pile``, and fix overflow errors from large or widely different weights by @penguinolog in https://github.com/urwid/urwid/pull/1385
* Draw ``ProgressBar`` correctly when ``current`` or ``done`` is negative, zero, NaN, infinite or too large for a float by @penguinolog in https://github.com/urwid/urwid/pull/1388
* Keep ``BarGraph`` and ``GraphVScale`` rendering when ``top`` is zero or NaN, or a value, line or label is NaN, infinite or too large by @penguinolog in https://github.com/urwid/urwid/pull/1390
* Free signal classes created at run time, and keep a weak-argument handler disconnected when a callback interrupts ``connect`` or ``disconnect_by_key`` by @penguinolog in https://github.com/urwid/urwid/pull/1391
* Handle contents changed by a widget callback while a container or a focus list is working (``GridFlow``, ``Pile``, ``Columns``, ``MonitoredFocusList``, ``MonitoredFocusDeque``, ``RadioButton``), instead of continuing with stale indexes by @penguinolog in https://github.com/urwid/urwid/pull/1397
* ``TrioEventLoop``: an exception from an idle callback now ends ``run()``, and ``ExitMainLoop`` from one stops the loop, as with the other event loops; Trio used to log it and stop running idle callbacks by @penguinolog in https://github.com/urwid/urwid/pull/1399

Documentation 🕮
++++++++++++++++
* Document that MainLoop.draw_screen belongs to the loop thread by @penguinolog in https://github.com/urwid/urwid/pull/1372

New Contributors
++++++++++++++++
* @charan-rathore made their first contribution in https://github.com/urwid/urwid/pull/1381


**Full Changelog**: https://github.com/urwid/urwid/compare/4.2.4...4.2.5

Urwid 4.2.4
============

2026-10-01

Bug fixes 🕷
++++++++++++
* Fix Text.pack() wrapping a line after a tab stop by @penguinolog in https://github.com/urwid/urwid/pull/1364
* Fix ListBox focus restore on a shrunk body by @penguinolog in https://github.com/urwid/urwid/pull/1365


**Full Changelog**: https://github.com/urwid/urwid/compare/4.2.3...4.2.4

Urwid 4.2.3
============

2026-09-30

Bug fixes 🕷
++++++++++++
* Fix Pile, Columns and GridFlow selectable flag caching by @penguinolog in https://github.com/urwid/urwid/pull/1362


**Full Changelog**: https://github.com/urwid/urwid/compare/4.2.2...4.2.3

Urwid 4.2.2
============

2026-09-30

Bug fixes 🕷
++++++++++++
* Fix Edit wrapping on full len by @penguinolog in https://github.com/urwid/urwid/pull/1356

Refactoring 🛠
++++++++++++++
* Simplify `AttrMap` setters to accept parameters like constructor does by @penguinolog in https://github.com/urwid/urwid/pull/1357
* Type palette names as Hashable and the optional fields as Optional by @penguinolog in https://github.com/urwid/urwid/pull/1358
* Fix attributes defined outside of init by @penguinolog in https://github.com/urwid/urwid/pull/1359


**Full Changelog**: https://github.com/urwid/urwid/compare/4.2.1...4.2.2

Urwid 4.2.1
============

2026-09-29

Bug fixes 🕷
++++++++++++
* Fix: Empty `Text` render fail and 0 is valid tab size by @penguinolog in https://github.com/urwid/urwid/pull/1354


**Full Changelog**: https://github.com/urwid/urwid/compare/4.2.0...4.2.1

Urwid 4.2.0
============

2026-09-29

New features 🗹
+++++++++++++++
* Handle tabs by StandardTextLayout by @penguinolog in https://github.com/urwid/urwid/pull/1349
* HTML fragment can use all colours and styles like web display by @penguinolog in https://github.com/urwid/urwid/pull/1350

Deprecations ⚡
+++++++++++++++
* Deprecate monkeypatch of displays by HtmlGenerator by @penguinolog in https://github.com/urwid/urwid/pull/1352
* Deprecate GLibEventLoop by @penguinolog in https://github.com/urwid/urwid/pull/1340

Documentation 🕮
++++++++++++++++
* Add minimal docstrings to all classes by @penguinolog in https://github.com/urwid/urwid/pull/1346
* Add minimal docstrings to all public methods by @penguinolog in https://github.com/urwid/urwid/pull/1347
* Add last docstrings to class initialisers by @penguinolog in https://github.com/urwid/urwid/pull/1348


**Full Changelog**: https://github.com/urwid/urwid/compare/4.1.7...4.2.0

Urwid 4.1.7
============

2026-09-23

Bug fixes 🕷
++++++++++++
* Make Text's line translation cache safe for concurrent readers by @penguinolog in https://github.com/urwid/urwid/pull/1338


**Full Changelog**: https://github.com/urwid/urwid/compare/4.1.6...4.1.7

Urwid 4.1.6
============

2026-09-23

New features 🗹
+++++++++++++++
* Implement synchronised output by @penguinolog in https://github.com/urwid/urwid/pull/1333

Bug fixes 🕷
++++++++++++
* Preserve focus when deleting negative-step slices by @jakezwang in https://github.com/urwid/urwid/pull/1329

Documentation 🕮
++++++++++++++++
* Fix screenshot generation and re-generate screenshots by @penguinolog in https://github.com/urwid/urwid/pull/1326
* Switch screenshots generation to 2x size and no antialiasing by @penguinolog in https://github.com/urwid/urwid/pull/1327

Refactoring 🛠
++++++++++++++
* Optimise signals emit path by @penguinolog in https://github.com/urwid/urwid/pull/1331

New Contributors
++++++++++++++++
* @jakezwang made their first contribution in https://github.com/urwid/urwid/pull/1329


**Full Changelog**: https://github.com/urwid/urwid/compare/4.1.5...4.1.6

Urwid 4.1.5
============

2026-09-18

New features 🗹
+++++++++++++++
* Support async callbacks set via MainLoop if backend support by @penguinolog in https://github.com/urwid/urwid/pull/1314
* Support async callbacks in ZMQEventLoop, make ZMQEventLoop async by @penguinolog in https://github.com/urwid/urwid/pull/1315
* Add full palette and AttrSpec support for WEB display by @penguinolog in https://github.com/urwid/urwid/pull/1316
* Add capital letters to thin 4x3 font by @penguinolog in https://github.com/urwid/urwid/pull/1323

Deprecations ⚡
+++++++++++++++
* Announce removal of old display import aliases by @penguinolog in https://github.com/urwid/urwid/pull/1312

Bug fixes 🕷
++++++++++++
* Fix screen redraw on window resize for curses display by @penguinolog in https://github.com/urwid/urwid/pull/1317
* Implement nested popups support by @penguinolog in https://github.com/urwid/urwid/pull/1320

Refactoring 🛠
++++++++++++++
* Optimise code and extend test coverage for Canvas classes by @penguinolog in https://github.com/urwid/urwid/pull/1313
* Optimise BarGraph logic by @penguinolog in https://github.com/urwid/urwid/pull/1321


**Full Changelog**: https://github.com/urwid/urwid/compare/4.1.4...4.1.5

Urwid 4.1.4
============

2026-09-17

New features 🗹
+++++++++++++++
* Support async callbacks in AsyncioEventLoop by @penguinolog in https://github.com/urwid/urwid/pull/1299
* Support async callbacks in TornadoEventLoop by @penguinolog in https://github.com/urwid/urwid/pull/1300

Deprecations ⚡
+++++++++++++++
* Clarify deprecation warnings by @penguinolog in https://github.com/urwid/urwid/pull/1310

Bug fixes 🕷
++++++++++++
* Fix: close file descriptors on stop / exception by @penguinolog in https://github.com/urwid/urwid/pull/1297
* Fix `Frame.contents.iter()` / `len(Frame.contents)` by @penguinolog in https://github.com/urwid/urwid/pull/1303
* Fix "CanvasError: Canvas text is wider than the maxcol specified" by @penguinolog in https://github.com/urwid/urwid/pull/1302
* Fix overlay top widget setting via contents by @penguinolog in https://github.com/urwid/urwid/pull/1307

Documentation 🕮
++++++++++++++++
* Strip redundant type explanation from docstrings by @penguinolog in https://github.com/urwid/urwid/pull/1301

Refactoring 🛠
++++++++++++++
* Refactoring: get rid of oneliner / one-use local helpers by @penguinolog in https://github.com/urwid/urwid/pull/1298


**Full Changelog**: https://github.com/urwid/urwid/compare/4.1.3...4.1.4

Urwid 4.1.3
============

2026-09-11

Bug fixes 🕷
++++++++++++
* Fix: Overlay top widget or bottom widget replace should trigger invalidation by @penguinolog in https://github.com/urwid/urwid/pull/1294

Documentation 🕮
++++++++++++++++
* Documentation: force theme override to fix readability on wide screen by @penguinolog in https://github.com/urwid/urwid/pull/1288

Refactoring 🛠
++++++++++++++
* Speed up the widget render hot paths by @penguinolog in https://github.com/urwid/urwid/pull/1290

**Full Changelog**: https://github.com/urwid/urwid/compare/4.1.2...4.1.3

Urwid 4.1.2
============

2026-09-07

Bug fixes 🕷
++++++++++++
* Restore terminal palette if was modified by @penguinolog in https://github.com/urwid/urwid/pull/1278
* Handle issue with shard calculation inconsistency with shard_tail by @penguinolog in https://github.com/urwid/urwid/pull/1280

Documentation 🕮
++++++++++++++++
* Documentation: fix typo in widget classes doc by @penguinolog in https://github.com/urwid/urwid/pull/1277
* Fix docstring for "draw_string" by @penguinolog in https://github.com/urwid/urwid/pull/1279
* Documentation: fix docstrings to follow PEP257 by @penguinolog in https://github.com/urwid/urwid/pull/1285
* Documentation: mass-add `raises` to docstrings by @penguinolog in https://github.com/urwid/urwid/pull/1286

**Full Changelog**: https://github.com/urwid/urwid/compare/4.1.1...4.1.2

Urwid 4.1.1
============

2026-09-03

Bug fixes 🕷
++++++++++++
* Fix `SIGTSTP` handler for POSIX RAW display and explain behaviour by @penguinolog in https://github.com/urwid/urwid/pull/1271
* Fix regression in treetools: handle wrapped widgets inside TreeWidget by @penguinolog in https://github.com/urwid/urwid/pull/1274
* Stop CanvasCache._deps growing without bound by @afonsojanu in https://github.com/urwid/urwid/pull/1255

New Contributors
++++++++++++++++
* @afonsojanu made their first contribution in https://github.com/urwid/urwid/pull/1255

**Full Changelog**: https://github.com/urwid/urwid/compare/4.1.0...4.1.1

Urwid 4.1.0
============

2026-09-02

New features 🗹
+++++++++++++++
* Feat: detect terminal properties not only for basic xterm by @penguinolog in https://github.com/urwid/urwid/pull/1258
* feat: extend faint text support to vterm and displays by @penguinolog in https://github.com/urwid/urwid/pull/1263
* Feat: implement deque support for ListBox and `ANSIText` widget by @penguinolog in https://github.com/urwid/urwid/pull/1265
  `ANSIText` is a `Text` like widget containing parsed `ANSI` text including color/style information and basic flags
  as `bel`/`leds`/`title`.

Bug fixes 🕷
++++++++++++
* Count the real ellipsis width in trimmed layout segments by @dylanpulver in https://github.com/urwid/urwid/pull/1261

Documentation 🕮
++++++++++++++++
* Typing: fix ListBox typing protocol by @penguinolog in https://github.com/urwid/urwid/pull/1253

Other Changes
+++++++++++++
* Tests: add missing tests for common use-cases by @penguinolog in https://github.com/urwid/urwid/pull/1257
* Tests: extend canvas and event loop tests coverage by @penguinolog in https://github.com/urwid/urwid/pull/1259
* Tests: fix windows side by @penguinolog in https://github.com/urwid/urwid/pull/1260

New Contributors
++++++++++++++++
* @dylanpulver made their first contribution in https://github.com/urwid/urwid/pull/1261

**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.13...4.1.0

Urwid 4.0.13
============

2026-08-25

New features 🗹
+++++++++++++++
* Display attributes: add faint text support by @ChrisJr404 in https://github.com/urwid/urwid/pull/1249

Bug fixes 🕷
++++++++++++
* Fix sizing related issues by @penguinolog in https://github.com/urwid/urwid/pull/1250

New Contributors
++++++++++++++++
* @ChrisJr404 made their first contribution in https://github.com/urwid/urwid/pull/1249

**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.12...4.0.13

Urwid 4.0.12
============

2026-08-25

Bug fixes 🕷
++++++++++++
* Text layout: do not crash when a wide character is clipped on both sides by @luantaraschi in https://github.com/urwid/urwid/pull/1241
* Fix web display init by @penguinolog in https://github.com/urwid/urwid/pull/1243

**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.11...4.0.12

Urwid 4.0.11
============

2026-08-19

Bug fixes 🕷
++++++++++++
* Raw display: do not crash on a last row of a single wide grapheme by @luantaraschi in https://github.com/urwid/urwid/pull/1229
* ScrollBar: decide the scrollbar hitbox before the event is passed on by @luantaraschi in https://github.com/urwid/urwid/pull/1234
* GridFlow: keep the focus a callback set during keypress or mouse event by @luantaraschi in https://github.com/urwid/urwid/pull/1230

Documentation 🕮
++++++++++++++++
* Typing: annotate ListBox by @penguinolog in https://github.com/urwid/urwid/pull/1236

Refactoring 🛠
++++++++++++++
* Refactoring: stop with monkey-patching `Padding` in `GridFlow` by @penguinolog in https://github.com/urwid/urwid/pull/1231

New Contributors
++++++++++++++++
* @luantaraschi made their first contribution in https://github.com/urwid/urwid/pull/1229

**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.10...4.0.11

Urwid 4.0.10
============

2026-08-17

Bug fixes 🕷
++++++++++++
* Web display: handle invalid input with "window resize" by @penguinolog in https://github.com/urwid/urwid/pull/1220

Documentation 🕮
++++++++++++++++
* Typing: annotate bar_graph by @penguinolog in https://github.com/urwid/urwid/pull/1221
* typing: handle internal mypy warnings by @penguinolog in https://github.com/urwid/urwid/pull/1224
* typing: fix monitored list errors by @penguinolog in https://github.com/urwid/urwid/pull/1225
* typing: fix part of listbox errors by @penguinolog in https://github.com/urwid/urwid/pull/1226

Other Changes
+++++++++++++
* typing: early guard `ListWalker` API in `ListBox` calls by @penguinolog in https://github.com/urwid/urwid/pull/1227


**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.9...4.0.10

Urwid 4.0.9
===========

2026-08-14

Documentation 🕮
++++++++++++++++
* Typing: fix `WidgetContainerListContentsMixin` typing by @penguinolog in https://github.com/urwid/urwid/pull/1210
* Typing: simplify internal annotations by @penguinolog in https://github.com/urwid/urwid/pull/1211
* Typing: explicit annotate enum literals for widget constants by @penguinolog in https://github.com/urwid/urwid/pull/1218

Refactoring 🛠
++++++++++++++
* Refactoring: get rid of monkeypatching in monitored_list by @penguinolog in https://github.com/urwid/urwid/pull/1213


**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.8...4.0.9

Urwid 4.0.8
===========

2026-07-26

Bug fixes 🕷
++++++++++++
* Fix MRO for SimpleFocusListWalker: wrong order causes delayed invalidate by @penguinolog in https://github.com/urwid/urwid/pull/1204


**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.7...4.0.8

Urwid 4.0.7
===========

2026-07-24

Bug fixes 🕷
++++++++++++
* Fix encoding handling by web display by @penguinolog in https://github.com/urwid/urwid/pull/1201

Documentation 🕮
++++++++++++++++
* Typing: annotate `MainLoop` and `signals` by @penguinolog in https://github.com/urwid/urwid/pull/1199
* Typing: fix `ListBox` expected widget API by @penguinolog in https://github.com/urwid/urwid/pull/1200
* Typing: partial annotation for `treetools` by @penguinolog in https://github.com/urwid/urwid/pull/1197


**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.6...4.0.7

Urwid 4.0.6
===========

2026-07-23

Implemented protocol base classes `AbstractWidget` and internal `AbstractBoxWidget`, `AbstractFlowWidget` and `AbstractFixedWidget` for protocol based typing.
All classes implementing `AbstractWidget` are considered valid widget (as all required APIs available).
Container widgets as `Columns`, `Pile`, `GridFlow`, `Frame`, `Overlay` and `Padding` now declare expected APIs from widgets depends on sizing parameter in `__init__`.

Bug fixes 🕷
++++++++++++
* Fix web display broken by token_urlsafe session ids by @2018302345 in https://github.com/urwid/urwid/pull/1195

Documentation 🕮
++++++++++++++++
* Typing: fix scrollable module annotations by @penguinolog in https://github.com/urwid/urwid/pull/1194
* Typing: introduce `AbstractWidget` abstract base class/protocol by @penguinolog in https://github.com/urwid/urwid/pull/1196


New Contributors
++++++++++++++++
* @2018302345 made their first contribution in https://github.com/urwid/urwid/pull/1195

**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.5...4.0.6

Urwid 4.0.5
===========

2026-07-20

New features 🗹
+++++++++++++++
* Copy signal handlers before emission by @Sanjays2402 in https://github.com/urwid/urwid/pull/1187
* Implement `_scrollbar_layout` and left click handling for `Scrollable` by @penguinolog in https://github.com/urwid/urwid/pull/1192

Bug fixes 🕷
++++++++++++
* Fix rle_product for zero-len elements by @penguinolog in https://github.com/urwid/urwid/pull/1191

Documentation 🕮
++++++++++++++++
* typing: fix `Filler` typing annotations by @penguinolog in https://github.com/urwid/urwid/pull/1183
* typing: extend widget_decoration module typing coverage by @penguinolog in https://github.com/urwid/urwid/pull/1184
* Typing: annotate and fix attr_map by @penguinolog in https://github.com/urwid/urwid/pull/1186

Refactoring 🛠
++++++++++++++
* Migrate `Edit` widget to use `WidgetWrap` as base class and update methods by @penguinolog in https://github.com/urwid/urwid/pull/1180

New Contributors
++++++++++++++++
* @Sanjays2402 made their first contribution in https://github.com/urwid/urwid/pull/1187

**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.4...4.0.5

Urwid 4.0.4
===========

2026-07-13

New features 🗹
+++++++++++++++
* urwid.Colmns: re-calculate column_widths only if pack widgets changed by @penguinolog in https://github.com/urwid/urwid/pull/1178

Bug fixes 🕷
++++++++++++
* Fix IndexError in decompose_tagmarkup when a nested sublist is empty by @gaoflow in https://github.com/urwid/urwid/pull/1172

Documentation 🕮
++++++++++++++++
* Typing: partially annotate examples and fix annotations by @penguinolog in https://github.com/urwid/urwid/pull/1173
* urwid.WidgetContainerMixin: return use protocol base class by @penguinolog in https://github.com/urwid/urwid/pull/1181

New Contributors
++++++++++++++++
* @gaoflow made their first contribution in https://github.com/urwid/urwid/pull/1172

**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.3...4.0.4

Urwid 4.0.3
===========

2026-06-25

Deprecations ⚡
+++++++++++++++
* Deprecate `content_delta` as unused by @penguinolog in https://github.com/urwid/urwid/pull/1151

Bug fixes 🕷
++++++++++++
* Fix `shard_body_row`: falsy content_iter raises ValueError by @penguinolog in https://github.com/urwid/urwid/pull/1162

Documentation 🕮
++++++++++++++++
* Mass typing annotations fixes.

**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.2...4.0.3

Urwid 4.0.2
===========

2026-06-02

New features 🗹
+++++++++++++++
* Initial typing support for urwid package by @penguinolog in https://github.com/urwid/urwid/pull/1144

Bug fixes 🕷
++++++++++++
* Fix ListBoxError in _keypress_page_down when snapping to a widget above the top by @neutralinsomniac in https://github.com/urwid/urwid/pull/1133
* Fix lazy_import of display modules if __package__ is not defined by @penguinolog in https://github.com/urwid/urwid/pull/1136

Documentation 🕮
++++++++++++++++
* Adjust typing for `urwid.display` and `urwid.event_loop` by @penguinolog in https://github.com/urwid/urwid/pull/1138
* Typing: extend typing information for `urwid.display` by @penguinolog in https://github.com/urwid/urwid/pull/1139
* Typing: adjust event loop types by @penguinolog in https://github.com/urwid/urwid/pull/1140
* Typing: adjust types for vterm, numedit and graphics by @penguinolog in https://github.com/urwid/urwid/pull/1141
* Typing: adjust types for `urwid.widget` by @penguinolog in https://github.com/urwid/urwid/pull/1142

Refactoring 🛠
++++++++++++++
* Feat: refactor `urwid.widget.scrollable` by @penguinolog in https://github.com/urwid/urwid/pull/1143

Other Changes
+++++++++++++
* Web display: tighten security by using more complex identifiers by @penguinolog in https://github.com/urwid/urwid/pull/1137

New Contributors
++++++++++++++++
* @neutralinsomniac made their first contribution in https://github.com/urwid/urwid/pull/1133

**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.1...4.0.2

Urwid 4.0.1
===========

2026-05-26

Bug fixes 🕷
++++++++++++
* fix three return type annotations by @evgunter in https://github.com/urwid/urwid/pull/1121
* Web display: use secure random session identifiers by @penguinolog in https://github.com/urwid/urwid/pull/1128

Other Changes
+++++++++++++
* Add SECURITY.md by @jrwe in https://github.com/urwid/urwid/pull/1123

New Contributors
++++++++++++++++
* @evgunter made their first contribution in https://github.com/urwid/urwid/pull/1121
* @jrwe made their first contribution in https://github.com/urwid/urwid/pull/1123

**Full Changelog**: https://github.com/urwid/urwid/compare/4.0.0...4.0.1

Urwid 4.0.0
===========

2026-03-30

Breaking Changes ⚠
++++++++++++++++++
* Deprecation: Remove deprecated protected  methods for version 4 by @penguinolog in https://github.com/urwid/urwid/pull/1078
* Deprecation: Remove deprecated public methods announced to be removed in v4 by @penguinolog in https://github.com/urwid/urwid/pull/1085
* Deprecation: Remove deprecated `Filler.get_body` and `Filler.set_body` by @penguinolog in https://github.com/urwid/urwid/pull/1117

Deprecations ⚡
+++++++++++++++
* Deprecation: announce deadline for deprecated APIs by @penguinolog in https://github.com/urwid/urwid/pull/1118

Bug fixes 🕷
++++++++++++
* stdin handling for closed state by @wilkpio in https://github.com/urwid/urwid/pull/1112

New Contributors
++++++++++++++++
* @wilkpio made their first contribution in https://github.com/urwid/urwid/pull/1112

**Full Changelog**: https://github.com/urwid/urwid/compare/3.0.5...4.0.0

Urwid 3.0.5
===========

2026-02-02

Deprecations ⚡
+++++++++++++++
* Un-deprecate `user_arg` for signals by @penguinolog in https://github.com/urwid/urwid/pull/1092

Bug fixes 🕷
++++++++++++
* Fix terminal scroll TypeError by @penguinolog in https://github.com/urwid/urwid/pull/1098
* Bugfix some kinds of emojis with grapheme boundry support by @jquast in https://github.com/urwid/urwid/pull/1100
* Fix: Text.pack line splitting not match Text.render by @penguinolog in https://github.com/urwid/urwid/pull/1099

New Contributors
++++++++++++++++
* @jquast made their first contribution in https://github.com/urwid/urwid/pull/1100

**Full Changelog**: https://github.com/urwid/urwid/compare/3.0.4...3.0.5

Urwid 3.0.4
===========

2025-12-01

Deprecations ⚡
+++++++++++++++
* Fix CheckBox DeprecationWarning: Use user_args instead of user_arg by @sawdmn in https://github.com/urwid/urwid/pull/1079

Other Changes
+++++++++++++
* Refactoring: use official python way for lazy imports by @penguinolog in https://github.com/urwid/urwid/pull/1077

New Contributors
++++++++++++++++
* @sawdmn made their first contribution in https://github.com/urwid/urwid/pull/1079

**Full Changelog**: https://github.com/urwid/urwid/compare/3.0.3...3.0.4

Urwid 3.0.3
===========

2025-09-15

Bug fixes 🕷
++++++++++++
* Python 3.14: fix buffer overflow on terminal size request by @meeuw in https://github.com/urwid/urwid/pull/1027
* Add guard against empty list on focus complete. by @gryf in https://github.com/urwid/urwid/pull/1047

Documentation 🕮
++++++++++++++++
* Add extra code type annotations by @penguinolog in https://github.com/urwid/urwid/pull/1037
* Mark Windows support limitation: win10+ only by @penguinolog in https://github.com/urwid/urwid/pull/1038

Other Changes
+++++++++++++
* Maintenance: fix devcontainer to support actual requirements without pinning by @penguinolog in https://github.com/urwid/urwid/pull/1035

New Contributors
++++++++++++++++
* @meeuw made their first contribution in https://github.com/urwid/urwid/pull/1027
* @gryf made their first contribution in https://github.com/urwid/urwid/pull/1047

Urwid 3.0.2
===========

2025-05-07

Bug fixes 🕷
++++++++++++
* Bugfix: Corner case: Scrollbar render for only 1 row height by @penguinolog in https://github.com/urwid/urwid/pull/1021

Urwid 3.0.1
===========

2025-05-07

Bug fixes 🕷
++++++++++++
* Packaging: drop setup.py and adjust requirements by @penguinolog in https://github.com/urwid/urwid/pull/1018
  Not updated `setup.py` lead to wrong metadata and mark of release 3.0.0 as Python 3.7 compatible.
  Since urwid is distribluted in the pre-packaged format (wheel),
  missing `setup.py` will not affect old toolchain users except special cases (manually enforced sdist usage).
* Python 3.14 compatibility: adjust `AsyncioEventLoop` by @penguinolog in https://github.com/urwid/urwid/pull/1019

Urwid 3.0.0
===========

2025-05-06

Breaking Changes ⚠
++++++++++++++++++
* Drop deprecated `__super` property by @penguinolog in https://github.com/urwid/urwid/pull/956
* Drop deprecated `FlowWidget`, `BoxWidget` and `FixedWidget` widgets by @penguinolog in https://github.com/urwid/urwid/pull/955
* Remove deprecated protected getter methods from the `Canvas` and `AttrSpec` by @penguinolog in https://github.com/urwid/urwid/pull/958
* Remove support for the `bytes` based fonts by @penguinolog in https://github.com/urwid/urwid/pull/961
* Remove deprecated `TermScroller` by @penguinolog in https://github.com/urwid/urwid/pull/960
* Remove deprecated protected getter methods from the decoration widgets by @penguinolog in https://github.com/urwid/urwid/pull/959
* Remove deprecated protected getter methods from the container widgets by @penguinolog in https://github.com/urwid/urwid/pull/957
* Remove deprecated protected setters in the decoration widgets by @penguinolog in https://github.com/urwid/urwid/pull/968
* Remove deprecated protected methods from the container widgets by @penguinolog in https://github.com/urwid/urwid/pull/970
* Remove deprecated protected method `_set_done` from the `ProgressBar` by @penguinolog in https://github.com/urwid/urwid/pull/971

New features 🗹
+++++++++++++++
* API Extension: make `CommandMap` `MutableMapping` by @penguinolog in https://github.com/urwid/urwid/pull/969
* Make sizing computation much faster for nested containers by @ogayot in https://github.com/urwid/urwid/pull/991
* `MetaSignals` subclass `ABCMeta` by @penguinolog in https://github.com/urwid/urwid/pull/962

Deprecations ⚡
+++++++++++++++
* `MetaSuper` should be the last base for classes by @penguinolog in https://github.com/urwid/urwid/pull/972
* Announce deprecated API removal versions by @penguinolog in https://github.com/urwid/urwid/pull/999

Bug fixes 🕷
++++++++++++
* Fix handling of WEIGHT selectable items in the `Pile` by @penguinolog in https://github.com/urwid/urwid/pull/1006

Refactoring 🛠
++++++++++++++
* Refactoring: micro optimizations of iterable items reconstruction by @penguinolog in https://github.com/urwid/urwid/pull/1009

New Contributors
++++++++++++++++
* @ogayot made their first contribution in https://github.com/urwid/urwid/pull/991

Urwid 2.6.16
============

2024-10-15

New features 🗹
+++++++++++++++
* Feature: Add focus reporting support by @aclindsa in https://github.com/urwid/urwid/pull/929
* Add 16-color support by @luca-script in https://github.com/urwid/urwid/pull/939

Bug fixes 🕷
++++++++++++
* Disable mouse tracking and discard input when exiting the main loop by @george-prekas-deshaw in https://github.com/urwid/urwid/pull/932
* Windows: use Unicode input directly by @penguinolog in https://github.com/urwid/urwid/pull/943

Refactoring 🛠
++++++++++++++
* Type annotations: fix typing issues by @penguinolog in https://github.com/urwid/urwid/pull/941

New Contributors
++++++++++++++++
* @george-prekas-deshaw made their first contribution in https://github.com/urwid/urwid/pull/932
* @aclindsa made their first contribution in https://github.com/urwid/urwid/pull/929
* @luca-script made their first contribution in https://github.com/urwid/urwid/pull/939

Urwid 2.6.15
============

2024-07-03

Bug fixes 🕷
++++++++++++
* Fix `ListBox.rows_max` calculation for empty container by @penguinolog in https://github.com/urwid/urwid/pull/910

Urwid 2.6.14
============

2024-06-12

Bug fixes 🕷
++++++++++++
* GridFlow fixes for empty container by @penguinolog in https://github.com/urwid/urwid/pull/901
* Fix ScrollBar mouse_event handling with ListBox by @skimmmer in https://github.com/urwid/urwid/pull/905

Other Changes
+++++++++++++
* Test requirements: exceptiongroups -> exceptiongroup by @penguinolog in https://github.com/urwid/urwid/pull/897

New Contributors
++++++++++++++++
* @skimmmer made their first contribution in https://github.com/urwid/urwid/pull/905

Urwid 2.6.13
============

2024-06-07

Bug fixes 🕷
++++++++++++
* Adopt `ExceptionGroup` handling without an external library in python 3.11+ by @penguinolog in https://github.com/urwid/urwid/pull/894
* Fix browse example by @penguinolog in https://github.com/urwid/urwid/pull/895

Other Changes
+++++++++++++
* Maintenance: update ruff and fix warnings by @penguinolog in https://github.com/urwid/urwid/pull/891

Urwid 2.6.12
============

2024-05-14

Bug fixes 🕷
++++++++++++
* Prevent a possible infinite loop in WidgetDecoration.base_widget by @rsekman in https://github.com/urwid/urwid/pull/880
* ScrollBar will check wrapped widgets for SupportsScroll (Fixes #878) by @rsekman in https://github.com/urwid/urwid/pull/879

New Contributors
++++++++++++++++
* @rsekman made their first contribution in https://github.com/urwid/urwid/pull/880

Urwid 2.6.11
============

2024-04-22

Bug fixes 🕷
++++++++++++
* Fix `Widget.rows` annotation by @penguinolog in https://github.com/urwid/urwid/pull/874

Documentation 🕮
++++++++++++++++
* Do not use deprecated positioning in the code and examples by @penguinolog in https://github.com/urwid/urwid/pull/869
* Docs: partial update of screenshots by @penguinolog in https://github.com/urwid/urwid/pull/873

Urwid 2.6.10
============

2024-03-25

New features 🗹
+++++++++++++++
* `ScrollBar`: fully support `__length_hint__` if not `Sized` by @penguinolog in https://github.com/urwid/urwid/pull/863

Other Changes
+++++++++++++
* Support PEP424 API as marker for limited size of ListBox body by @penguinolog in https://github.com/urwid/urwid/pull/861

Urwid 2.6.9
===========

2024-03-13

New features 🗹
+++++++++++++++
* Support relative scroll for `ListBox` by @penguinolog in https://github.com/urwid/urwid/pull/858
  Absolute scrolling calculation is resource-hungry and can cause serious issues on the long lists.
  This change also rework calculation allowing to use `ScrollBar` with `TreeList` (users should prevent infinite load cycle on lazy-load self).

Bug fixes 🕷
++++++++++++
* Support `<shift>` key reading for sgrmouse by @penguinolog in https://github.com/urwid/urwid/pull/859
  Historically <shift> key reading was not implemented due to `<shift><click>` for buttons 1-3 is handled by the most GUI terminal emulators itself.
* Fix regression in `TreeWidget`: original widget can be overridden by @penguinolog in https://github.com/urwid/urwid/pull/860

Urwid 2.6.8
===========

2024-03-04

Bug fixes 🕷
++++++++++++
* Fix regression: Overlay not accepted relative positioning by @penguinolog in https://github.com/urwid/urwid/pull/854

Urwid 2.6.7
===========

2024-02-28

Bug fixes 🕷
++++++++++++
* Fix `MainLoop.watch_pipe` regression for the callback outcome not `False` by @penguinolog in https://github.com/urwid/urwid/pull/848

Refactoring 🛠
++++++++++++++
* Refactor: fix static check warning for not using `min` in `GridFlow.generate_display_widget` by @penguinolog in https://github.com/urwid/urwid/pull/849

Urwid 2.6.6
===========

2024-02-27

Bug fixes 🕷
++++++++++++
* Fix Columns sizing and pack behavior by @penguinolog in https://github.com/urwid/urwid/pull/846

Other Changes
+++++++++++++
* Extend `__repr__` and `rich` repr for the sized containers by @penguinolog in https://github.com/urwid/urwid/pull/844

Urwid 2.6.5
===========

2024-02-26

Bug fixes 🕷
++++++++++++
* Allow `wcwidth` to select unicode version by @penguinolog in https://github.com/urwid/urwid/pull/840
* `TreeWidget`: do not use deprecated API in `update_expanded_icon` by @penguinolog in https://github.com/urwid/urwid/pull/832

Refactoring 🛠
++++++++++++++
* Refactoring: move `monitored_list` module to the `widgets` package by @penguinolog in https://github.com/urwid/urwid/pull/833
* Refactoring: move `listbox` & `treetools` modules to the `widgets` by @penguinolog in https://github.com/urwid/urwid/pull/834
* Use dataclass for symbols constants by @penguinolog in https://github.com/urwid/urwid/pull/842
* Special case: in case of `Columns`/`Pile` empty - use fallback sizing by @penguinolog in https://github.com/urwid/urwid/pull/843

Other Changes
+++++++++++++
* Tests: Extend Tree tests: basic keys + nested behavior by @penguinolog in https://github.com/urwid/urwid/pull/831

Urwid 2.6.4
===========

2024-02-21

Bug fixes 🕷
++++++++++++
* Fix regression from 2.6.1: `ListBox` used for tree implementation. by @penguinolog in https://github.com/urwid/urwid/pull/829

Urwid 2.6.3
===========

2024-02-21

Bug fixes 🕷
++++++++++++
* Fix regression from 2.6.2: weight can be `float` by @penguinolog in https://github.com/urwid/urwid/pull/827

Urwid 2.6.2
===========

2024-02-20

New features 🗹
+++++++++++++++
* Feature: support `Widget` instance as `Frame` focus part in constructor by @penguinolog in https://github.com/urwid/urwid/pull/820
* Feature: `EventLoop.run_in_executor` should accept `**kwargs` by @penguinolog in https://github.com/urwid/urwid/pull/822
* Feature: extend validation for `Columns` and `Pile` by @penguinolog in https://github.com/urwid/urwid/pull/825

Bug fixes 🕷
++++++++++++
* Fix: nonstandard display typing issues by @penguinolog in https://github.com/urwid/urwid/pull/818
* Fix: Text pack for `layout` without `pack` by @penguinolog in https://github.com/urwid/urwid/pull/819
* Fix: `ListBox` render crash if empty elements in tail by @penguinolog in https://github.com/urwid/urwid/pull/824

Urwid 2.6.1
===========

2024-02-16

Bug fixes 🕷
++++++++++++
* Fix a scenario with ellipsis wrap not fit in screen columns by @penguinolog in https://github.com/urwid/urwid/pull/813

Urwid 2.6.0
===========

2024-02-16

Compiled C extension is not used anymore.
+++++++++++++++++++++++++++++++++++++++++
It became a blocker for the future correct Unicode support and caused pain for some of end users building package separately.

Bug fixes 🕷
++++++++++++
* Fix regression in the `LineBox._w`: should be a property by @penguinolog in https://github.com/urwid/urwid/pull/804
* Fix ellipsis encoding in the text layout by @penguinolog in https://github.com/urwid/urwid/pull/809
* Fix ListBox `MAX_LEFT`/`MAX_RIGHT` report for `keypress` as unhandled by @penguinolog in https://github.com/urwid/urwid/pull/810

Other Changes
+++++++++++++
* remove .DS_Store by @penguinolog in https://github.com/urwid/urwid/pull/808

Urwid 2.5.3
===========

2024-02-12

Bug fixes 🕷
++++++++++++
* Fix render regression: khal Padding width > size by @penguinolog in https://github.com/urwid/urwid/pull/798

Other Changes
+++++++++++++
* Update unicode table to the version 15.1.0 by @penguinolog in https://github.com/urwid/urwid/pull/744

Urwid 2.5.2
===========

2024-02-09

Bug fixes 🕷
++++++++++++
* Fix Windows last line: use ICH * INSERT COLS by @penguinolog in https://github.com/urwid/urwid/pull/792

Refactoring 🛠
++++++++++++++
* Typing: annotate text_layout and extend `Text`/`Edit` by @penguinolog in https://github.com/urwid/urwid/pull/793
* Fix incorrect `TextCanvas` typing by @penguinolog in https://github.com/urwid/urwid/pull/794

Other Changes
+++++++++++++
* RAW UTF-8 terminal: SI/SO/IBMPC_ON/IBMPC_OFF skip by @penguinolog in https://github.com/urwid/urwid/pull/787
* Unicode: use "target encoding" while transcoding for output by @penguinolog in https://github.com/urwid/urwid/pull/782

Urwid 2.5.1
===========

2024-02-01

New features 🗹
+++++++++++++++
* Columns special case: FIXED pack with not enough info by @penguinolog in https://github.com/urwid/urwid/pull/779

Bug fixes 🕷
++++++++++++
* Windows and WSL: SI/SO/IBMPC_ON/IBMPC_OFF skip by @penguinolog in https://github.com/urwid/urwid/pull/785

Documentation 🕮
++++++++++++++++
* Documentation: add Gitter badge to the README.rst by @penguinolog in https://github.com/urwid/urwid/pull/776

Refactoring 🛠
++++++++++++++
* Extend Command enum and update `Columns` & `Pile` by @penguinolog in https://github.com/urwid/urwid/pull/778
* Fix double `Widget` inheritance in the `LineBox` by @penguinolog in https://github.com/urwid/urwid/pull/780
* Optimization: RAW display block read by @penguinolog in https://github.com/urwid/urwid/pull/783
* Typing: correct annotations for `Canvas.content` by @penguinolog in https://github.com/urwid/urwid/pull/784

Other Changes
+++++++++++++
* Typing: Make `WidgetWrap` and `WidgetDecoration` `Generic` by @penguinolog in https://github.com/urwid/urwid/pull/777

Urwid 2.5.0
===========

2024-01-29

New features 🗹
+++++++++++++++
* Long awaited `Scrollable` and `ScrollBar` made by @rndusr with fixes from @markqvist was added to the urwid.
* Add support `ScrollBar` to the `ListBox` widget.
  While scrolling is done by the `ListBox` itself (as before), the `ScrollBar` can display progress.
* Added common decoration symbols to the widget constants (`BOX_SYMBOLS`, `BAR_SYMBOLS`, `SHADE_SYMBOLS`)
  and exposed in several widgets via `Symbols` enum on the class level: `Divider`, `LineBox` and `ScrollBar`.

Documentation 🕮
++++++++++++++++
* Update examples: reduce amount of deprecated parameters by @penguinolog in https://github.com/urwid/urwid/pull/769

Urwid 2.4.6
===========

2024-01-22

Bug fixes 🕷
++++++++++++
* Special case: Columns PACK item not fit as FIXED and support FLOW by @penguinolog in https://github.com/urwid/urwid/pull/763

Urwid 2.4.5
===========

2024-01-22

Bug fixes 🕷
++++++++++++
* Special case: allow not subclassed incomplete widgets in `Columns`/`Pile` by @penguinolog in https://github.com/urwid/urwid/pull/757
* Fix: columns rendered with a non-first Selectable widget should not skip other items by @penguinolog in https://github.com/urwid/urwid/pull/761

Documentation 🕮
++++++++++++++++
* Documentation: get rid of deprecated code, typing by @penguinolog in https://github.com/urwid/urwid/pull/755

Refactoring 🛠
++++++++++++++
* Deduplicate code in `frame` module by @penguinolog in https://github.com/urwid/urwid/pull/759
* Extend typing annotations by @penguinolog in https://github.com/urwid/urwid/pull/760

Urwid 2.4.4
===========

2024-01-18

Bug fixes 🕷
++++++++++++
* Fix regression: Columns render incorrect BOX/FLOW widgets height by @penguinolog in https://github.com/urwid/urwid/pull/754

Urwid 2.4.3
===========

2024-01-17

New features 🗹
+++++++++++++++
* Feature: `Overlay` typing and proper repr by @penguinolog in https://github.com/urwid/urwid/pull/741
* Feature: support proper `repr` and `str` for `Canvas` by @penguinolog in https://github.com/urwid/urwid/pull/740
* Feature: Support FIXED and FLOW operations for `Overlay` depends on options by @penguinolog in https://github.com/urwid/urwid/pull/743
* Feature: `Columns` accept focus widget as "focus_column" by @penguinolog in https://github.com/urwid/urwid/pull/747
* Feature: `Filler` can act as FLOW widget by @penguinolog in https://github.com/urwid/urwid/pull/749
* Feature: allow explicit focus in `GridFlow` constructor by @penguinolog in https://github.com/urwid/urwid/pull/752

Bug fixes 🕷
++++++++++++
* `Columns` support correct BOX render only if ALL BOX by @penguinolog in https://github.com/urwid/urwid/pull/746
* `LineBox`: make side only if side elements present, fix pack by @penguinolog in https://github.com/urwid/urwid/pull/748
* Update source package manifest to include `_web.js` and `_web.css` by @Hook25 in https://github.com/urwid/urwid/pull/750
* Fix `ListBox.contents`: it should return final entity by @penguinolog in https://github.com/urwid/urwid/pull/751

Documentation 🕮
++++++++++++++++
* original artwork for widgets diagram by @wardi in https://github.com/urwid/urwid/pull/739

New Contributors
++++++++++++++++
* @Hook25 made their first contribution in https://github.com/urwid/urwid/pull/750

Urwid 2.4.2
===========

2024-01-11

New features 🗹
+++++++++++++++
* Feature: support FIXED-only widgets and FIXED rendering for Columns by @penguinolog in https://github.com/urwid/urwid/pull/731
* Feature: Support FIXED-only widgets and FIXED rendering for PILE by @penguinolog in https://github.com/urwid/urwid/pull/733
* FIX Padding: support FIXED render mode by @penguinolog in https://github.com/urwid/urwid/pull/734, https://github.com/urwid/urwid/pull/735, https://github.com/urwid/urwid/pull/737
* Feature: support FIXED render type for GridFLow by @penguinolog in https://github.com/urwid/urwid/pull/738

Now it possible to quick check incomplete widgets prototypes without size counting like:

  >>> import urwid
  >>> grid = urwid.GridFlow(
     ...:             (urwid.Button(tag, align=urwid.CENTER) for tag in ("OK", "Cancel", "Help")),
     ...:             cell_width=10,
     ...:             h_sep=1,
     ...:             v_sep=1,
     ...:             align=urwid.CENTER,
     ...:         )
  >>> body = urwid.Pile(
     ...:             (
     ...:                 (urwid.Text("Window content text here and it should not touch line", align=urwid.CENTER)),
     ...:                 (urwid.PACK, grid),
     ...:             )
     ...:         )
  >>> widget = urwid.LineBox(
     ...:             urwid.Pile(
     ...:                 (
     ...:                     urwid.Text("Some window", align=urwid.CENTER),
     ...:                     urwid.Divider("─"),
     ...:                     urwid.Padding(body, width=urwid.PACK, left=1, right=1),
     ...:                 )
     ...:             )
     ...:         )
  >>> print(b"\n".join(widget.render(()).text).decode("utf-8"))
  ┌───────────────────────────────────────────────────────┐
  │                      Some window                      │
  │───────────────────────────────────────────────────────│
  │ Window content text here and it should not touch line │
  │           <   OK   > < Cancel > <  Help  >            │
  └───────────────────────────────────────────────────────┘

  >>> widget.pack(())
  (57, 6)

Bug fixes 🕷
++++++++++++
* BUG: Columns with GIVEN width == 0 should not count in rows by @penguinolog in https://github.com/urwid/urwid/pull/736

Refactoring 🛠
++++++++++++++
* Remove unused deprecated "test_suite" directive from setup.py by @penguinolog in https://github.com/urwid/urwid/pull/729

Urwid 2.4.1
===========

2024-01-03

Bug fixes 🕷
++++++++++++
* Fix Regressions in 2.4.0 by @penguinolog in https://github.com/urwid/urwid/pull/727

Urwid 2.4.0
===========

2024-01-03

New features 🗹
+++++++++++++++
* Basic **Windows OS** support in RAW and Curses display.
* * Fully functional RAW display support. Thanks to @mhils (initial RAW display)
* * Limited Curses support due to windows-curses limitation (mouse support limited). Thanks to @asmith-kepler (windows-curses monkeypatch)
* * UTF-8 only
* * Force `SelectorEventLoop` for asyncio under Windows if event loop is not set by @penguinolog in https://github.com/urwid/urwid/pull/715
* Feature: switch from `select.select` to `selectors` by @penguinolog in https://github.com/urwid/urwid/pull/691
* Feature: support FIXED render mode for Text by @penguinolog in https://github.com/urwid/urwid/pull/610
* Feature: extend functional keys handling with key modifiers by @penguinolog in https://github.com/urwid/urwid/pull/705
* Add `run_in_executor` helper to the event loop by @penguinolog in https://github.com/urwid/urwid/pull/712
* Feature: Add internal logging for behavioral debug by @penguinolog in https://github.com/urwid/urwid/pull/708
* * Feature: Use module path + class name for loggers and init once by @penguinolog in https://github.com/urwid/urwid/pull/720
* Feature: Implement `keypress` and `mouse_event` default handlers by @penguinolog in https://github.com/urwid/urwid/pull/721
* * Not subclassing `Widget` base class during custom widget implementation will produce `DeprecationWarning`

Deprecations ⚡
+++++++++++++++
* Refactor: join display modules in package by @penguinolog in https://github.com/urwid/urwid/pull/655
* * Backward-compatible. Main display modules import will not produce `DeprecationWarning`.

Documentation 🕮
++++++++++++++++
* Fix #186 - `disconnect_by_key` should be exposed and use correct name by @penguinolog in https://github.com/urwid/urwid/pull/688
* Extend input_test example for better debug capabilities by @penguinolog in https://github.com/urwid/urwid/pull/713
* * Support alternative event loops and debug logging.

Refactoring 🛠
++++++++++++++
* Refactoring: remove dead code from Raw display by @penguinolog in https://github.com/urwid/urwid/pull/707

Urwid 2.3.4
===========

2023-12-05

New features 🗹
+++++++++++++++
* Replace deprecated use of MultiError with exceptiongroup by @DRMacIver in https://github.com/urwid/urwid/pull/679
* Declare extension use Py_LIMITED_API explicit also in setup.py by @penguinolog in https://github.com/urwid/urwid/pull/686

Bug fixes 🕷
++++++++++++
* use Hashable for signal identifier types by @ju1ius in https://github.com/urwid/urwid/pull/669
* Fix #674 : old versions of setuptools_scm support by @penguinolog in https://github.com/urwid/urwid/pull/675
* Fix WSL support: filter-out SI/SO in case of WSL by @penguinolog in https://github.com/urwid/urwid/pull/656

Documentation 🕮
++++++++++++++++
* fixed typo by @vindolin in https://github.com/urwid/urwid/pull/676

Refactoring 🛠
++++++++++++++
* Maintenance: apply `refurb` fixes and tighten ruff by @penguinolog in https://github.com/urwid/urwid/pull/671
* Fix exception re-raise in trio event loop by @penguinolog in https://github.com/urwid/urwid/pull/683

Other Changes
+++++++++++++
* Maintenance: Tests: Use explicit encoding for tests by @penguinolog in https://github.com/urwid/urwid/pull/685

New Contributors
++++++++++++++++
* @ju1ius made their first contribution in https://github.com/urwid/urwid/pull/669
* @vindolin made their first contribution in https://github.com/urwid/urwid/pull/676
* @DRMacIver made their first contribution in https://github.com/urwid/urwid/pull/679

Urwid 2.2.3
===========

2023-10-19

New features 🗹
+++++++++++++++
* Expose `widget` and `event_loop` packages by @penguinolog in https://github.com/urwid/urwid/pull/646
* Introduce optional dependencies for package by @penguinolog in https://github.com/urwid/urwid/pull/650

Deprecations ⚡
+++++++++++++++
* Refactoring numedit: PEP8 arguments, allow negative, type casts by @penguinolog in https://github.com/urwid/urwid/pull/636
  USE PEP8 compliant arguments and deprecate old one
  Allow cast IntEdit to int and FloatEdit to float
  Allow negative values without changing default behavior

Bug fixes 🕷
++++++++++++
* Fix import from deprecated internal module by @penguinolog in https://github.com/urwid/urwid/pull/645
* Fix deprecated `_set_focus` method usage by @penguinolog in https://github.com/urwid/urwid/pull/662

Documentation 🕮
++++++++++++++++
* Documentation: Sphinx can build gh-pages ready by @penguinolog in https://github.com/urwid/urwid/pull/643
* Documentation: generate changelog from GH releases by @penguinolog in https://github.com/urwid/urwid/pull/648
* Documentation: Use static default text in BigText demo by @penguinolog in https://github.com/urwid/urwid/pull/651
* Documentation Remove unneeded closing tags in TOC by @penguinolog in https://github.com/urwid/urwid/pull/652
* Fix tutorial: rename `attr` to `urwid_attr` by @penguinolog in https://github.com/urwid/urwid/pull/653
* Documentation: TrioEventLoop is missed by @penguinolog in https://github.com/urwid/urwid/pull/642

Refactoring 🛠
++++++++++++++
* Refactoring: Force automated import sorting for all code by @penguinolog in https://github.com/urwid/urwid/pull/637
* Refactoring: Force automated black formatting by @penguinolog in https://github.com/urwid/urwid/pull/638
* Refactoring: Force `ruff` static checker for project by @penguinolog in https://github.com/urwid/urwid/pull/639
* Refactor: fixup usage of contextlib.suppress() by @ulidtko in https://github.com/urwid/urwid/pull/640

Urwid 2.2.2
===========

2023-09-25

New features 🗹
+++++++++++++++
* Feature: Support pack() for CheckBox/RadioButton/Button by @penguinolog in https://github.com/urwid/urwid/pull/621

Deprecations ⚡
+++++++++++++++
* Mark `AttrWrap` as `PendingDeprecation` by @penguinolog in https://github.com/urwid/urwid/pull/619

Bug fixes 🕷
++++++++++++
* Fix font in case Font.data is `str` by @penguinolog in https://github.com/urwid/urwid/pull/618

Documentation 🕮
++++++++++++++++
* Enforce examples code-style by @penguinolog in https://github.com/urwid/urwid/pull/620
* Documentation: do not use `FlowWidget` as base class in examples by @penguinolog in https://github.com/urwid/urwid/pull/623
* README: suggest python3-urwid for debian/ubuntu by @chronitis in https://github.com/urwid/urwid/pull/444

Refactoring 🛠
++++++++++++++
* Packaging: stop tests distribution as part of package by @penguinolog in https://github.com/urwid/urwid/pull/622

New Contributors
++++++++++++++++
* @chronitis made their first contribution in https://github.com/urwid/urwid/pull/444

Urwid 2.2.1
===========

2023-09-22

Bug fixes 🕷
++++++++++++
* Fix: deep TextEnum was improperly resolved by @penguinolog in https://github.com/urwid/urwid/pull/609

Documentation 🕮
++++++++++++++++
* Documentation: mention correct python versions by @penguinolog in https://github.com/urwid/urwid/pull/608
* Documentation: add stripped changelog for 2.2.0 by @penguinolog in https://github.com/urwid/urwid/pull/612

Refactoring 🛠
++++++++++++++
* Refactoring: use `super()` calls if possible by @penguinolog in https://github.com/urwid/urwid/pull/611
* Typing: Extend wimp typing annotations by @penguinolog in https://github.com/urwid/urwid/pull/604

Urwid 2.2.0
===========

2023-09-21

Compatibility
+++++++++++++
* Fix #583: python 3.12 compatibility by @penguinolog in https://github.com/urwid/urwid/pull/598
* Python 37+ migration, Python < 3.7 support dropped by @penguinolog in https://github.com/urwid/urwid/pull/522
* make tests compatible with Python 3.11 by @dotlambda in https://github.com/urwid/urwid/pull/517
* Deprecate legacy property creation by @penguinolog in https://github.com/urwid/urwid/pull/533
* Deprecate `__super` hack by @penguinolog in https://github.com/urwid/urwid/pull/538
* [BREAKING CHANGE] Fixes: #90 Remove idle emulation from asyncio event loop by @penguinolog in https://github.com/urwid/urwid/pull/541

New features 🗹
+++++++++++++++
* ZMQ event loop by @waveform80 in https://github.com/urwid/urwid/pull/362
* Add two fonts based on Unicode 13 2x3 TRS-80/Teletext mosaic characters by @rbanffy in https://github.com/urwid/urwid/pull/434
* Adds 256 color and truecolor support to vterm. Fixes #457 by @danschwarz in https://github.com/urwid/urwid/pull/559
* Vterm now emits 'resize' signal upon terminal resize by @danschwarz in https://github.com/urwid/urwid/pull/584
* vterm.py: Adds support for bracketed paste mode. Fixes #452 by @danschwarz in https://github.com/urwid/urwid/pull/594
* Pass SelectableIcon `align` and `wrap` arguments to parent by @penguinolog in https://github.com/urwid/urwid/pull/599

Bug fixes 🕷
++++++++++++
* fix: restore normal screen on ctrl-z by @proskur1n in https://github.com/urwid/urwid/pull/477
* Reconnect the 'modified' signal after setting a new ListBox.body by @exquo in https://github.com/urwid/urwid/pull/474
* Allow signal handling interoperability with raw display by @AnonymouX47 in https://github.com/urwid/urwid/pull/557
* Fix alternate/normal screen buffer switch for raw display by @AnonymouX47 in https://github.com/urwid/urwid/pull/556
* Fix text layout for `align="center", wrap="clip"` when `maxcol` == `line_width - 1` by @AnonymouX47 in https://github.com/urwid/urwid/pull/543
* Fix assertion failure when string contains SO but not SI by @mfncooper in https://github.com/urwid/urwid/pull/489
* Fix empty markup handling by @penguinolog in https://github.com/urwid/urwid/pull/536
* Resolve #499 and add tests by @djyotta in https://github.com/urwid/urwid/pull/500
* vterm: Fixed OSC 0,2 to set widget title properly (decode bytestring) by @danschwarz in https://github.com/urwid/urwid/pull/561
* vterm: Fixed a crash bug with DECALN command by @danschwarz in https://github.com/urwid/urwid/pull/560
* Fix #443 : export ELLIPSIS constant by @penguinolog in https://github.com/urwid/urwid/pull/527
* Fix: #445 - add `__len__` to listbox with validation if body `Sized` by @penguinolog in https://github.com/urwid/urwid/pull/534
* Fix old_str_util.decode_one : support bytes and str as arguments by @penguinolog in https://github.com/urwid/urwid/pull/531
* Use `locale.getpreferredencoding(False)` if possible (most systems) by @penguinolog in https://github.com/urwid/urwid/pull/528
* Fix `TextCanvas` `CanvasError("Attribute extends beyond text...")` by @penguinolog in https://github.com/urwid/urwid/pull/555
* Fix merging attributes while decomposing tag markup by @mandre in https://github.com/urwid/urwid/pull/507
* fix: use trio.lowlevel instead of trio.hazmat with Trio >= 0.15 by @ntamas in https://github.com/urwid/urwid/pull/439
* Fix TypeError in signals module on weak object finalize by GC by @rvtpro in https://github.com/urwid/urwid/pull/503
* Include _resize_pipe_rd in fd_list for _wait_for_input_ready for raw_display by @inducer in https://github.com/urwid/urwid/pull/453
* container: fix duplicate text by @vapier in https://github.com/urwid/urwid/pull/490
* Provide 80x24 fallback for ansi and vt100 by @roadriverrail in https://github.com/urwid/urwid/pull/465

Refactoring 🛠
++++++++++++++
* Use == instead of "is" for equality testing by @naglis in https://github.com/urwid/urwid/pull/431
* Split event loop in several modules by @penguinolog in https://github.com/urwid/urwid/pull/537
* Drop some compat for python < 2.6 by @dlax in https://github.com/urwid/urwid/pull/409
* Annotate types in simple cases and use isinstance (& protocol) based type checking by @penguinolog in https://github.com/urwid/urwid/pull/529
* Add type annotations and optimize `urwid.font` by @penguinolog in https://github.com/urwid/urwid/pull/540
* Related #583: Cleanup C helper from python2-only code by @penguinolog in https://github.com/urwid/urwid/pull/597
* Optimize `vterm`: adopt data types and add annotations. Fix tests by @penguinolog in https://github.com/urwid/urwid/pull/547
* Split widget and introduce base enums by @penguinolog in https://github.com/urwid/urwid/pull/595

Documentation 🕮
++++++++++++++++
* Use non deprecated template by @jspricke in https://github.com/urwid/urwid/pull/424
* Mention asyncio event loop compatibility in readme by @johtso in https://github.com/urwid/urwid/pull/463
* Fix documentation of TrioEventLoop.run_async() by @ntamas in https://github.com/urwid/urwid/pull/438
* Fix column label typo in tour example by @devfull in https://github.com/urwid/urwid/pull/473
* Update index.rst by @adbenitez in https://github.com/urwid/urwid/pull/504
* fix typo by @doctorcolossus in https://github.com/urwid/urwid/pull/493
* Update README.rst by @yhh2021 in https://github.com/urwid/urwid/pull/481
* docs: fix simple typo, incompatable -> incompatible by @timgates42 in https://github.com/urwid/urwid/pull/446
* Fixed twisted example: use `implementer` decorator instead of deprecated `implements`. by @penguinolog in https://github.com/urwid/urwid/pull/591
* examples/terminal.py can run against older versions of Urwid again by @danschwarz in https://github.com/urwid/urwid/pull/596
* fix: update links to examples by @geier in https://github.com/urwid/urwid/pull/577

Other Changes
+++++++++++++
* Test fixes by @penguinolog in https://github.com/urwid/urwid/pull/524
* Fix input handling and extra type annotations by @penguinolog in https://github.com/urwid/urwid/pull/530
* Fix regression: `Pile()` focus_item can be Widget -> need to set property `focus` in constructor by @penguinolog in https://github.com/urwid/urwid/pull/535
* Fix incorrect type cast in vterm (`apply_mapping` should return `bytes`) by @penguinolog in https://github.com/urwid/urwid/pull/545
* Return original code to the deprecated getters and setters by @penguinolog in https://github.com/urwid/urwid/pull/549
* Fix CheckBox default state validation and initialization by @penguinolog in https://github.com/urwid/urwid/pull/553

New Contributors
++++++++++++++++
* @johtso made their first contribution in https://github.com/urwid/urwid/pull/463
* @devfull made their first contribution in https://github.com/urwid/urwid/pull/473
* @adbenitez made their first contribution in https://github.com/urwid/urwid/pull/504
* @doctorcolossus made their first contribution in https://github.com/urwid/urwid/pull/493
* @yhh2021 made their first contribution in https://github.com/urwid/urwid/pull/481
* @dotlambda made their first contribution in https://github.com/urwid/urwid/pull/517
* @rvtpro made their first contribution in https://github.com/urwid/urwid/pull/503
* @vapier made their first contribution in https://github.com/urwid/urwid/pull/490
* @proskur1n made their first contribution in https://github.com/urwid/urwid/pull/477
* @naglis made their first contribution in https://github.com/urwid/urwid/pull/431
* @dlax made their first contribution in https://github.com/urwid/urwid/pull/409
* @mandre made their first contribution in https://github.com/urwid/urwid/pull/507
* @timgates42 made their first contribution in https://github.com/urwid/urwid/pull/446
* @djyotta made their first contribution in https://github.com/urwid/urwid/pull/500
* @penguinolog made their first contribution in https://github.com/urwid/urwid/pull/523
* @exquo made their first contribution in https://github.com/urwid/urwid/pull/474
* @roadriverrail made their first contribution in https://github.com/urwid/urwid/pull/465
* @rbanffy made their first contribution in https://github.com/urwid/urwid/pull/434
* @mfncooper made their first contribution in https://github.com/urwid/urwid/pull/489
* @AnonymouX47 made their first contribution in https://github.com/urwid/urwid/pull/543
* @danschwarz made their first contribution in https://github.com/urwid/urwid/pull/559
* @dependabot made their first contribution in https://github.com/urwid/urwid/pull/570

Urwid 2.1.2
===========

2020-09-26

 * Add pack method to LineBox. Fixes: #346 (by Miguel de Dios)

 * Add a test to check the linebox.pack is good. (by Miguel de Dios)

 * Add bin/release.sh script to partially automate releases. (by Tony Cebzanov)

 * Add workaround for #386 (by Tony Cebzanov)

 * Fix curses_display python3 ord() (by Ya-Liang Chang (Allen))

 * Fix bumping to dev version in release.sh script (by Tony Cebzanov)

 * Fix focus_end on a collapsed tree (by Anonymous Maarten)

 * Fix crash with "ellipsis" clipping for py2 tour.py works with py2 now Typo in
   tour.py (by akorb)

 * Ignore resetting to invalid locale (Closes: #377) (by Jochen Sprickerhof)

 * Use ord2 for python2/3 compatibility (by Ya-Liang Chang (Allen))


Urwid 2.1.1
===========

2020-07-26

 * Add TrioEventLoop.run_async(), removed nursery constructor arg (#392) (by
   Tamás Nepusz)

 * Add py38 to Travis tests (by Andrey Semakin)

 * Add popular IDEs folders to .gitignore (by Andrey Semakin)

 * Add wrap_around kwarg to SimpleListWalkers (by Krzysztof Królczyk)

 * Change documentation on Terminal (by James Johnson)

 * Remove debug documentation change test (by James Johnson)

 * Remove support for py34 (by Andrey Semakin)

 * Remove invalid escape sequence (by Andrey Lebedev)

 * Fix GridFlow keypress handling when v_sep is 0 (by Aurelien Grenotton)

 * Fix Terminal in ListBox (#382) (by James Johnson)

 * Fix Crash on `fg`, SIGCONT (after Ctrl-Z, SIGSTOP, SIGTSTP) (by goncalopp)

 * Fix 256-color mode on some terminals. Addresses #404. (by Tony Cebzanov)

 * vterm: reduce __init__ boilerplate (by max ulidtko)

 * vterm: errno 5 is not EOF. (by max ulidtko)

 * Terminal: use UTF-8 by default. (by max ulidtko)

 * Instance of Terminal has no __super attr -- thanks pylint! (by max ulidtko)

 * Do not call wait_readable with a closed fd in TrioEventLoop (by Michael
   Hudson-Doyle)

 * Make options a static method where applicable (by Philip Matura)

 * Set up Travis to run py38, speed up build (by Andrey Semakin)

 * Use comparison with a string instead of "is" test with a literal (by Andrej
   Shadura)


Urwid 2.1.0
===========

2019-11-13

 * Add support for Python 3.7 and 3.8, drop support for Python 3.3

 * Add 24-bit (true color) support. (by Tony Cebzanov)

 * Add TrioEventLoop (by Tamas Nepusz)

 * Add support for input encoding in Terminal widget (by Tamas Nepusz)

 * Add ability to specify LineBox title attribute (by Tom Pickering)

 * Add custom checkbox symbol (by Krzysztof Królczyk)

 * Add installation instruction to README (by Patryk Niedźwiedziński)

 * Remove PollingListWalker class (by Heiko Noordhof)

 * Change SelectableIcon default cursor_position to 0. (by Werner Beroux)

 * Extended numerical editing: integers and floats (by hootnot)

 * Re-raise coroutine exceptions in AsyncioEventLoop properly (by nocarryr)

 * Fixed locale issue (by Andrew Dunai)

 * Gate SIGWINCH behind GLib 2.54+ (by Nick Chavez)

 * Remove method Text._calc_line_translation() (by rndusr)

 * Fix colon in HalfBlock5x4Font (by Alex Ozer)

 * Don't use deprecated inspect.getargspec() with python3 (by rndusr)

 * Fix issue "Non-integer division in bargraph when using set_bar_width(1)"
   (by Carlos Jenkins)

 * Fix misleading indentation in Screen._stop() (by Akos Kiss)

 * Fix crash on click-Esc & Esc-click (by Maxim Ivanov)

 * Use 'TimerHandle.cancelled()' if available (by Mohamed Seleem)

 * Break rather than raising exception on shard calculation bug. (by Tony
   Cebzanov)

 * Increase _idle_emulation_delay. (by Tony Cebzanov)

 * Fix EOF detection for the Terminal widget on Python 3 (by Tamas Nepusz)

 * Fix the asyncio example, and make the raw Screen work without real files (by
   Eevee)

 * Unbreak python ./examples/treesample HOME END keys. (by Dimitri John Ledkov)

 * Urwid.util: Fix bug in rle_append_beginning_modify (by BkPHcgQL3V)

 * Fix AttributeError on mouse click (by mbarkhau)

 * Fix ProgressBar smoothing on Python 3.x (by Tamas Nepusz)

 * Fix asyncio event loop test on py3.4 (by Maxim Ivanov)

 * Handle case where MainLoop._topmost_widget does not implement mouse_event (by
   Rasmus Bondesson)

 * Implement `ellipsis` wrapping mode for StandardTextLayout (by Philip Matura)

 * Fix .pack call in Columns.column_widths (by Philip Matura)

 * Use ._selectable member for Edit widget (by Philip Matura)

 * Fix use of ignore_focus, for widgets inheriting from Text (by Philip Matura)

 * Remove some special handling for TreeListBox (by Philip Matura)

 * Make Columns and Pile selectable when any child widget is (by Philip Matura)

 * Implement get_cursor_coords for Frame widget (by Philip Matura)

 * Fix Frame mouse_event when footer is trimmed (by Philip Matura)

 * Fix Python 3.8 SyntaxWarning: 'str' object is not callable (by Anders Kaseorg)

 * README: Use SVG build status badge (by Olle Jonsson)


Urwid 2.0.1
===========

2018-01-21

 * #275: Late fix for proper exception reraising from within main loop
   (by Andrew Dunai & Adam Sampson)

Urwid 2.0.0
===========

2018-01-17

 * Full Python 2.x/3.x support (by Andrew Dunai)

 * Proper handling & customization of OS signals by GLib event loop
   (by Federico T)

 * vterm: Fix handling of NUL characters (by aszlig)

 * Add 256-color support for fbterm (by Benjamin Yates)

 * Italics support (by Ian D. Scott)

 * Store envron's TERM value as a Screen attribute (by Benjamin Yates)

 * Replaced hashbangs to use proper Python binary (by Douglas La Rocca)

 * Post-change signal for Edit, CheckBox and RadioButton widgets
   (by Toshio Kuratomi)

 * ListBox.body update (by Random User)

 * SimpleListWalker is now default when setting ListBox.body (by Random User)

 * #246, #234: SelectEventLoop alarm improvements (by Dave Jones)

 * #211: Title align & borderless sides for LineBox (by Toshio Kuratomi)

 * Support for 'home' and 'end' keys in ListBox (by Random User)

 * Various code cleanups (by Jordan Speicher, Marin Atanasov Nikolov)

 * CI fixes (by Marlox, Ian Ward, Anatoly Techtonik, Tony Cebzanov &
   Ondřej Súkup)

 * Example fixes (by Kenneth Nielsen)

 * Documentation fixes (by anatoly techtonik, Marcin Kurczewski, mobyte0,
   Christian Geier & xndcn)

 * Code cleanup & typo fixes (by Jakub Wilk & Boris Feld)

 * Integration of tox for easier Python cross-version testing (by Andrew Dunai)

 * Test fixes (by Michael Hudson-Doyle, Mike Gilbert & Andrew Dunai)

 * Correct error messages in Decoration (by Marcin Kurczewski)

 * #141: Fix for StandardTextLayout.calculate_text_segments
   (by Grzegorz Aksamit)

 * #221: Fix for raw display should release file descriptors (by Alain Leufroy)

 * #261: Fix issues with unicode characters in ProgressBar (by Andrew Dunai)

 * Fix for 'page up' and 'page down' in ListBox when having focusable children
   (by Random User)

 * Fixes for examples compatibility with Python 3 (by Lars Kellogg-Stedman)

 * Fix default screen size on raw display (by Andreas Klöckner)

 * Fix underlining for padded text (by Random User)

 * Fix for terminal widget crash with Python 3 (by Sjc1000)

 * Fix for string formatting error (by Jakub Wilk)

 * Fix for iterator in WidgetContainerListContentsMixin (by Marlox)

 * Fix for missing `modified` signal in SimpleFocusListWalker
   (by Michael Hansen)

 * Dropped Python 3.2 support

 * Test coverage is now collected

Urwid 1.3.1
===========

2015-11-01

 * Fix for screen not getting reset on exception regression
   (by Rian Hunter)

 * AttrSpec objects are now comparable (by Random User)

 * MonitoredList now has a clear method if list has a clear method
   (by neumond)

 * Fix for BarGraph hlines sort order (by Heiko Noordhof)

 * Fix for final output not appearing on exit with some terminals
   now that extra newline was removed (by Jared Winborne)

 * Fix for a resizing bug in raw_display (by Esteban null)

Urwid 1.3.0
===========

2014-10-17

 * New AsyncioEventLoop for Python 3.4, Python 3.x with asyncio
   package or Python 2 with trollius package (by Alex Munroe,
   Jonas Wielicki, with earlier work by Kelketek Rritaa)

 * Screen classes now call back to MainLoop using event loop alarms
   instead of passing timeout values to MainLoop (by Alex Munroe)

 * Add support for bright backgrounds on linux console
   (by Russell Warren)

 * Allow custom sorting of MonitoredList (by Tony Cebzanov)

 * Fix support for negative indexes with MonitoredFocusList
   (by Heiko Noordhof)

 * Documentation fixes (by Ismail, Matthew Mosesohn)

 * SelectableIcon using cursor_position=0 by default instead of 1.

Urwid 1.2.2
===========

2014-10-05

 * Fix for a serious raw_display performance regression
   (by Anton Khirnov)

 * Fix for high color palette detection (by extempo)

 * Small changes to enable windows support (by Jeanpierre Devin)


Urwid 1.2.1
===========

2014-04-04

 * Fix false failures of event loop tests

 * Remove extra newline generated on exit of raw_display

 * Documentation fixes (by Paul Ivanov)


Urwid 1.2.0
===========

2014-02-09

 * Add support for PyPy, drop support for Python 2.4, 2.5

 * Signals now support using weakly referenced arguments to help
   avoid leaking objects when a signal consumer is no longer
   referenced (by Matthijs Kooijman)

 * Add TornadoEventLoop class (by Alexander Glyzov)

 * Update GlibEventLoop to use python-gi for Python3 compatibility
   (by Israel Garcia)

 * Automate testing with Python 2.6, 2.7, 3.2, 3.3 and PyPy using
   travis-ci

 * New container method get_focus_widgets() (by Matthijs Kooijman)

 * Add support for double and triple click mouse events
   (by Igor Kotrasiński)

 * Allow disabling and re-enabling of mouse tracking
   (by Jim Garrison)

 * Create section in docs for example program screenshots generated
   as images like the tutorial examples

 * Add suggested basic color combination images to manual

 * Fall back to 80x24 if screen size detection fails

 * Fix screen.stop(), screen.start() disabling mouse events

 * Fix to make GridFlow v_sep argument behave as documented

 * Fix for registering high palette entries in the form "hX" where
   X > 15 so that basic colors are applied in 88-color mode

 * Fix for raw_display clear-right escape not working with
   standout attribute on some terminals

 * Fix for Terminal widget select loop: retry when interrupted


Urwid 1.1.2
===========

2013-12-30

 * Move to urwid.org and use sphinx docs for generating whole site,
   move changelog to docs/changelog.rst

 * Fix encoding exceptions when unicode used on non-UTF-8 terminal

 * Fix for suspend and resume applications with ^Z

 * Fix for tmux and screen missing colors on right bug

 * Fix Pile zero-weighted items and mouse_event when empty

 * Fix Terminal select() not retrying when interrupted by signal

 * Fix for Padding.align and width change not invalidating


Urwid 1.1.1
===========

2012-11-15

 * Fix for Pile not changing focus on mouse events

 * Fix for Overlay.get_cursor_coords()


Urwid 1.1.0
===========

2012-10-23

 * New common container API: focus, focus_position, contents,
   options(), get_focus_path(), set_focus_path(), __getitem__,
   __iter__(), __reversed__() implemented across all included
   container widgets

   A full description doesn't fit here, see the Container Widgets
   section in the manual for details

 * New Sphinx-based documentation now included in source:
   Tutorial rewritten, manual revised and new reference based
   on updated docstrings (by Marco Giusti, Patrick Totzke)

 * New list walker SimpleFocusListWalker like SimpleListWalker but
   updates focus position as items are inserted or removed

 * New decoration widget WidgetDisable to disable interaction
   with the widgets it wraps

 * SelectableIcon selectable text widget used by button widgets is
   now documented (available since 0.9.9)

 * Columns widget now tries to keep column in focus visible, hiding
   columns on the left when necessary

 * Padding widget now defaults to ('relative', 100) instead of
   'pack' so that left and right parameters are more useful and more
   child widgets are supported

 * New list walker "API Version 2" that is simpler for many list
   walker uses; "API Version 1" will still continue to be supported

 * List walkers may now allow iteration from the absolute top or
   bottom of the list if they provide a positions() method

 * raw_display now erases to the end of the line with EL escape
   sequence to improve copy+paste behavior for some terminals

 * Filler now has top and bottom parameters like Padding's left and
   right parameters and accepts 'pack' instead of None as a height
   value for widgets that calculate their own number of rows

 * Pile and Columns now accepts 'pack' instead of 'flow' for widgets
   that calculate their own number of rows or columns

 * Pile and Columns now accept 'given' instead of 'fixed' for
   cases where the number of rows or columns are specified by the
   container options

 * Pile and Columns widgets now accept any iterable to their
   __init__() methods

 * Widget now has a default focus_position property that raises
   an IndexError when read to be consistent with new common container
   API

 * GridFlow now supports multiple cell widths within the same widget

 * BoxWidget, FlowWidget and FixedWidget are deprecated, instead
   use the sizing() function or _sizing attribute to specify the
   supported sizing modes for your custom widgets

 * Some new shift+arrow and numpad input sequences from RXVT and
   xterm are now recognized

 * Fix for alarms when used with a screen event loop (e.g.
   curses_display)

 * Fix for raw_display when terminal width is 1 column

 * Fixes for a Columns.get_cursor_coords() regression and a
   SelectableIcon.get_cursor_coords() bug

 * Fixes for incorrect handling of box columns in a number of
   Columns methods when that column is selectable

 * Fix for Terminal widget input handling with Python 3


Urwid 1.0.3
===========

2012-11-15

 * Fix for alarms when used with a screen event loop (e.g.
   curses_display)

 * Fix for Overlay.get_cursor_coords()


Urwid 1.0.2
===========

2012-07-13

 * Fix for bug when entering Unicode text into Edit widget with
   bytes caption

 * Fix a regression when not running in UTF-8 mode

 * Fix for a MainLoop.remove_watch_pipe() bug

 * Fix for a bug when packing empty Edit widgets

 * Fix for a ListBox "contents too long" error with very large
   Edit widgets

 * Prevent ListBoxes from selecting 0-height selectable widgets
   when moving up or down

 * Fix a number of bugs caused by 0-height widgets in a ListBox


Urwid 1.0.1
===========

2011-11-28

 * Fix for Terminal widget in BSD/OSX

 * Fix for a Filler mouse_event() position bug

 * Fix support for mouse positions up to x=255, y=255

 * Fixes for a number of string encoding issues under Python 3

 * Fix for a LineBox border __init__() parameters

 * Fix input of UTF-8 in tour.py example by converting captions
   to unicode

 * Fix tutorial examples' use of TextCanvas and switch to using
   unicode literals

 * Prevent raw_display from calling tcseattr() or tcgetattr() on
   non-ttys

 * Disable curses_display external event loop support: screen resizing
   and gpm events are not properly supported

 * Mark PollingListWalker as deprecated


Urwid 1.0.0
===========

2011-09-22

 * New support for Python 3.2 from the same 2.x code base,
   requires distribute instead of setuptools (by Kirk McDonald,
   Wendell, Marien Zwart) everything except TwistedEventLoop and
   GLibEventLoop is supported

 * New experimental Terminal widget with xterm emulation and
   terminal.py example program (by aszlig)

 * Edit widget now supports a mask (for passwords), has an
   insert_text_result() method for full-field validation and
   normalizes input text to Unicode or bytes based on the caption
   type used

 * New TreeWidget, TreeNode, ParentNode, TreeWalker
   and TreeListBox classes for lazy expanding/collapsing tree
   views factored out of browse.py example program, with new
   treesample.py example program (by Rob Lanphier)

 * MainLoop now calls draw_screen() just before going idle, so extra
   calls to draw_screen() in user code may now be removed

 * New MainLoop.watch_pipe() method for subprocess or threaded
   communication with the process/thread updating the UI, and new
   subproc.py example demonstrating its use

 * New PopUpLauncher and PopUpTarget widgets and MainLoop option
   for creating pop-ups and drop-downs, and new pop_up.py example
   program

 * New twisted_serve_ssh.py example (by Ali Afshar) that serves
   multiple displays over ssh from the same application using
   Twisted and the TwistedEventLoop

 * ListBox now includes a get_cursor_coords() method, allowing
   nested ListBox widgets

 * Columns widget contents may now be marked to always be treated
   as flow widgets for mixing flow and box widgets more easily

 * New lcd_display module with support for CF635 USB LCD panel and
   lcd_cf635.py example program with menus, slider controls and a custom
   font

 * Shared command_map instance is now stored as Widget._command_map
   class attribute and may be overridden in subclasses or individual
   widgets for more control over special keystrokes

 * Overlay widget parameters may now be adjusted after creation with
   set_overlay_parameters() method

 * New WidgetPlaceholder widget useful for swapping widgets without
   having to manipulate a container widget's contents

 * LineBox widgets may now include title text

 * ProgressBar text content and alignment may now be overridden

 * Use reactor.stop() in TwistedEventLoop and document that Twisted's
   reactor is not designed to be stopped then restarted

 * curses_display now supports AttrSpec and external event loops
   (Twisted or GLib) just like raw_display

 * raw_display and curses_display now support the IBMPC character
   set (currently only used by Terminal widget)

 * Fix for a gpm_mev bug preventing user input when on the console

 * Fix for leaks of None objects in str_util extension

 * Fix for WidgetWrap and AttrMap not working with fixed widgets

 * Fix for a lock up when attempting to wrap text containing wide
   characters into a single character column


Urwid 0.9.9.2
=============

2011-07-13

 * Fix for an Overlay get_cursor_coords(), and Text top-widget bug

 * Fix for a Padding rows() bug when used with width=PACK

 * Fix for a bug with large flow widgets used in an Overlay

 * Fix for a gpm_mev bug

 * Fix for Pile and GraphVScale when rendered with no contents

 * Fix for a Python 2.3 incompatibility (0.9.9 is the last release
   to claim support Python 2.3)


Urwid 0.9.9.1
=============

2010-01-25

 * Fix for ListBox snapping to selectable widgets taller than the
   ListBox itself

 * raw_display switching to alternate buffer now works properly with
   Terminal.app

 * Fix for BoxAdapter backwards incompatibility introduced in 0.9.9

 * Fix for a doctest failure under powerpc

 * Fix for systems with gpm_mev installed but not running gpm


Urwid 0.9.9
===========

2009-11-15

 * New support for 256 and 88 color terminals with raw_display
   and html_fragment display modules

 * New palette_test example program to demonstrate high color
   modes

 * New AttrSpec class for specifying specific colors instead of
   using attributes defined in the screen's palette

 * New MainLoop class ties together widgets, user input, screen
   display and one of a number of new event loops, removing the
   need for tedious, error-prone boilerplate code

 * New GLibEventLoop allows running Urwid applications with GLib
   (makes D-Bus integration easier)

 * New TwistedEventLoop allows running Urwid with a Twisted reactor

 * Added new docstrings and doctests to many widget classes

 * New AttrMap widget supports mapping any attribute to any other
   attribute, replaces AttrWrap widget

 * New WidgetDecoration base class for AttrMap, BoxAdapter, Padding,
   Filler and LineBox widgets creates a common method for accessing
   and updating their contained widgets

 * New left and right values may be specified in Padding widgets

 * New command_map for specifying which keys cause actions such as
   clicking Button widgets and scrolling ListBox widgets

 * New tty_signal_keys() method of raw_display.Screen and
   curses_display.Screen allows changing or disabling the keys used
   to send signals to the application

 * Added helpful __repr__ for many widget classes

 * Updated all example programs to use MainLoop class

 * Updated tutorial with MainLoop usage and improved examples

 * Renamed WidgetWrap.w to _w, indicating its intended use as a way
   to implement a widget with other widgets, not necessarily as
   a container for other widgets

 * Replaced all tabs with 4 spaces, code is now more aerodynamic
   (and PEP 8 compliant)

 * Added saving of stdin and stdout in raw_display module allowing
   the originals to be redirected

 * Updated BigText widget's HalfBlock5x4Font

 * Fixed graph example CPU usage when animation is stopped

 * Fixed a memory leak related to objects listening for signals

 * Fixed a Popen3 deprecation warning


Urwid 0.9.8.4
=============

2009-03-13

 * Fixed incompatibilities with Python 2.6 (by Friedrich Weber)

 * Fixed a SimpleListWalker with emptied list bug (found by Walter
   Mundt)

 * Fixed a curses_display stop()/start() bug (found by Christian
   Scharkus)

 * Fixed an is_wide_character() segfault on bad input data bug
   (by Andrew Psaltis)

 * Fixed a CanvasCache with render() used in both a widget and its
   superclass bug (found by Andrew Psaltis)

 * Fixed a ListBox.ends_visible() on empty list bug (found by Marc
   Hartstein)

 * Fixed a tutorial example bug (found by Kurtis D. Rader)

 * Fixed an Overlay.keypress() bug (found by Andreas Klöckner)

 * Fixed setuptools configuration (by Andreas Klöckner)


Urwid 0.9.8.3
=============

2008-07-14

 * Fixed a canvas cache memory leak affecting 0.9.8, 0.9.8.1 and
   0.9.8.2 (found by John Goodfellow)

 * Fixed a canvas fill_attr() bug (found by Joern Koerner)


Urwid 0.9.8.2
=============

2008-05-19

 * Fixed incompatibilities with Python 2.3

 * Fixed Pile cursor pref_col bug, WidgetWrap rows caching bug, Button
   mouse_event with no callback bug, Filler body bug triggered by the
   tutorial and a LineBox lline parameter typo.


Urwid 0.9.8.1
=============

2007-06-21

 * Fixed a Filler render() bug, a raw_display start()/stop() bug and a
   number of problems triggered by very small terminal window sizes.


Urwid 0.9.8
===========

2007-03-23

 * Rendering is now significantly faster.

 * New Widget base class for all widgets. It includes automatic caching
   of rows() and render() methods. It also adds a new __super attribute
   for accessing methods in superclasses.

   Widgets must now call self._invalidate() to notify the cache when
   their content has changed.

   To disable caching in a widget set the class variable no_cache to a
   list that includes the string "render".

 * Canvas classes have been reorganized: Canvas has been renamed to
   TextCanvas and Canvas is now the base class for all canvases. New
   canvas classes include BlankCanvas, SolidCanvas and CompositeCanvas.

 * External event loops may now be used with the raw_display module. The
   new methods get_input_descriptors() and get_input_nonblocking()
   should be used instead of get_input() to allow input processing
   without blocking.

 * The Columns, Pile and ListBox widgets now choose their first
   selectable child widget as the focus widget by default.

 * New ListWalker base class for list walker classes.

 * New Signals class that will be used to improve the existing event
   callbacks. Currently it is used for ListWalker objects to notify
   their ListBox when their content has changed.

 * SimpleListWalker now behaves as a list and supports all list
   operations. This class now detects when changes are made to the list
   and notifies the ListBox object. New code should use this class to
   wrap lists of widgets before passing them to the ListBox
   constructor.

 * New PollingListWalker class is now the default list walker that is
   used when passing a simple list to the ListBox constructor. This
   class is intended for backwards compatibility only. When this class
   is used the ListBox object is unable to cache its render() method.

 * The curses_display module can now draw in the lower-right corner of
   the screen.

 * All display modules now have start() and stop() methods that may be
   used instead of calling run_wrapper().

 * The raw_display module now uses an alternate buffer so that the
   original screen can be restored on exit. The old behaviour is
   available by setting the alternate_buffer parameter of start() or
   run_wrapper() to False.

 * Many internal string processing functions have been rewritten in C to
   improve their performance.

 * Compatible with Python >= 2.2. Python 2.1 is no longer supported.


Urwid 0.9.7.2
=============

2007-01-03

 * Improved performance in UTF-8 mode when ASCII text is used.

 * Fixed a UTF-8 input bug.

 * Added a clear() function to the display modules to force the
   screen to be repainted on the next draw_screen() call.


Urwid 0.9.7.1
=============

2006-10-03

 * Fixed bugs in Padding and Overlay widgets introduced in 0.9.7.


Urwid 0.9.7
===========

2006-10-01

 * Added initial support for fixed widgets - widgets that have a fixed
   size on screen. Fixed widgets expect a size parameter equal to ().
   Fixed widgets must implement the pack(..) function to return their
   size.

 * New BigText class that draws text with fonts made of grids of
   character cells. BigText is a fixed widget and doesn't do any
   alignment or wrapping. It is intended for banners and number readouts
   that need to stand out on the screen.

   Fonts: Thin3x3Font, Thin4x3Font, Thin6x6Font (full ascii)

   UTF-8 only fonts: HalfBlock5x4Font, HalfBlock6x5Font,
   HalfBlockHeavy6x5Font, HalfBlock7x7Font (full ascii)

   New function get_all_fonts() may be used to get a list of the
   available fonts.

 * New example program bigtext.py demonstrates use of BigText.

 * Padding class now has a clipping mode that pads or clips fixed
   widgets to make them behave as flow widgets.

 * Overlay class can now accept a fixed widget as the widget to display
   "on top".

 * New Canvas functions: pad_trim() and pad_trim_left_right().

 * Fixed a bug in Filler.get_cursor_coords() that causes a crash if the
   contained widget's get_cursor_coords() function returns None.

 * Fixed a bug in Text.pack() that caused an infinite loop when the text
   contained a newline. This function is not currently used by Urwid.

 * Edit.__init__() now calls set_edit_text() to initialize its text.

 * Overlay.calculate_padding_filler() and Padding.padding_values() now
   include focus parameters.


Urwid 0.9.6
===========

2006-08-22

 * Fixed Unicode conversion and locale issues when using Urwid with
   Python < 2.4. The graph.py example program should now work properly
   with older versions of Python.

 * The docgen_tutorial.py script can now write out the tutorial example
   programs as individual files.

 * Updated reference documentation table of contents to show which
   widgets are flow and/or box widgets.

 * Columns.set_focus(..) will now accept an integer or a widget as its
   parameter.

 * Added detection for rxvt's HOME and END escape sequences.

 * Added support for setuptools (improved distutils).


Urwid 0.9.5
===========

2006-06-14

 * Some Unicode characters are now converted to use the G1 alternate
   character set with DEC special and line drawing characters. These
   Unicode characters should now "just work" in almost all terminals and
   encodings.

   When Urwid is run with the UTF-8 encoding the characters are left as
   UTF-8 and not converted.

   The characters converted are:

   \u00A3 (£), \u00B0 (°), \u00B1 (±), \u00B7 (·), \u03C0 (π),
   \u2260 (≠), \u2264 (≤), \u2265 (≥), \u23ba (⎺), \u23bb (⎻),
   \u23bc (⎼), \u23bd (⎽), \u2500 (─), \u2502 (│), \u250c (┌),
   \u2510 (┐), \u2514 (└), \u2518 (┘), \u251c (├), \u2524 (┤),
   \u252c (┬), \u2534 (┴), \u253c (┼), \u2592 (▒), \u25c6 (◆)

 * New SolidFill class for filling an area with a single character.

 * New LineBox class for wrapping widgets in a box made of line- drawing
   characters. May be used as a box widget or a flow widget.

 * New example program graph.py demonstrates use of BarGraph, LineBox,
   ProgressBar and SolidFill.

 * Pile class may now be used as a box widget and contain a mix of box
   and flow widgets.

 * Columns class may now contain a mix of box and flow widgets. The box
   widgets will take their height from the maximum height of the flow
   widgets.

 * Improved the smoothness of resizing with raw_display module. The
   module will now try to stop updating the screen when a resize event
   occurs during the update.

 * The Edit and IntEdit classes now use their set_edit_text() and
   set_edit_pos() functions when handling keypresses, so those functions
   may be overridden to catch text modification.

 * The set_state() functions in the CheckBox and RadioButton classes now
   have a do_callback parameter that determines if the callback function
   registered will be called.

 * Fixed a newly introduced incompatibility with python < 2.3.

 * Fixed a missing symbol in curses_display when python is linked
   against libcurses.

 * Fixed mouse handling bugs in the Frame and Overlay classes.

 * Fixed a Padding bug when the left or right has no padding.


Urwid 0.9.4
===========

2006-05-30

 * Enabled mouse handling across the Urwid library.

   Added a new mouse_event() method to the Widget interface definition
   and to the following widgets: Edit, CheckBox, RadioButton, Button,
   GridFlow, Padding, Filler, Overlay, Frame, Pile, Columns, BoxAdapter
   and ListBox.

   Updated example programs browse.py, calc.py, dialog.py, edit.py and
   tour.py to support mouse input.

 * Released the files used to generate the reference and tutorial
   documentation: docgen_reference.py, docgen_tutorial.py and
   tmpl_tutorial.html. The "docgen" scripts write the documentation to
   stdout. docgen_tutorial.py requires the Templayer HTML templating
   library to run: http://excess.org/templayer/

 * Improved Widget and List Walker interface documentation.

 * Fixed a bug in the handling of invalid UTF-8 data. All invalid
   characters are now replaced with '?' characters when displayed.


Urwid 0.9.3
===========

2006-05-14

 * Improved mouse reporting.

   The raw_display module now detects gpm mouse events by reading
   /usr/bin/mev output. The curses_display module already supports gpm
   directly.

   Mouse drag events are now reported by raw_display in terminals that
   provide button event tracking and on the console with gpm. Note that
   gpm may report coordinates off the screen if the user drags the mouse
   off the edge.

   Button release events now report which button was released if that
   information is available, currently only on the console with gpm.

 * Added display of raw keycodes to the input_test.py example program.

 * Fixed a text layout bug affecting clipped text with blank lines, and
   another related to wrapped text starting with a space character.

 * Fixed a Frame.keypress() bug that caused it to call keypress on
   unselectable widgets.


Urwid 0.9.2
===========

2006-03-18

 * Preliminary mouse support was added to the raw_display and
   curses_display modules. A new Screen.set_mouse_tracking() method was
   added to enable mouse tracking. Mouse events are returned alongside
   keystrokes from the Screen.get_input() method.

   The widget interface does not yet include mouse handling. This will
   be addressed in the next release.

 * A new convenience function is_mouse_event() was added to help in
   separating mouse events from keystrokes.

 * Added a new example program input_test.py. This program displays the
   keyboard and mouse input it receives. It may be run as a CGI script
   or from the command line. On the command line it defaults to using
   the curses_display module, use input_test.py raw to use the
   raw_display module instead.

 * Fixed an Edit.render() bug that caused it to render the cursor in a
   different location than that reported by Edit.get_cursor_coords() in
   some circumstances.

 * Fixed a bug preventing use of UTF-8 characters with Divider widgets.


Urwid 0.9.1
===========

2006-03-06

 * BarGraph and ProgressBar can now display data more accurately by
   using the UTF-8 vertical and horizontal eighth characters. This
   behavior will be enabled when the UTF-8 encoding is detected and
   "smoothed" attributes are passed to the BarGraph or ProgressBar
   constructors.

 * New get_encoding_mode() function to determine how Urwid will treat
   raw string data.

 * New raw_display.signal_init() and raw_display.signal_restore()
   methods that may be overridden by threaded applications that need to
   call signal.signal() from their main thread.

 * Fixed a bug that prevented the use of UTF-8 strings in text markup.

 * Removed some forgotten asserts that broke 8-bit and CJK input.


Urwid 0.9.0
===========

2006-02-18

 * New support for UTF-8 encoding including input, display and editing
   of narrow and wide (CJK) characters.

   Preliminary combining (zero-width) character support is included, but
   full support will require terminal behavior detection.

   Right-to-Left input and display are not implemented.

 * New raw_display module that handles console display without relying
   on external libraries. This module was written as a work around for
   the lack of UTF-8 support in the standard version of ncurses.

   Eliminates "dead corner" in the bottom right of the screen.

   Avoids use of bold text in xterm and gnome-terminal for improved
   text legibility.

 * Fixed Overlay bug related to UTF-8 handling.

 * Fixed Edit.move_cursor_to_coords(..) bug related to wide characters
   in UTF-8 encoding.


Urwid 0.9.0-pre3
================

2006-02-13

 * Fixed Canvas attribute padding bug related to -pre1 changes.


Urwid 0.9.0-pre2
================

2006-02-10

 * Replaced the custom align and wrap modes in example program calc.py
   with a new layout class.

 * Fixed Overlay class call to Canvas.overlay() broken by -pre1 changes.

 * Fixed Padding bug related to Canvas -pre1 changes.


Urwid 0.9.0-pre1
================

2006-02-08

 * New support for UTF-8 encoding. Unicode strings may be used and will
   be converted to the current encoding when output. Regular strings in
   the current encoding may still be used.

   PLEASE NOTE: There are issues related to displaying UTF-8 characters
   with the curses_display module that have not yet been resolved.

 * New set_encoding() function replaces util.set_double_byte_encoding().

 * New supports_unicode() function to query if unicode strings with
   characters outside the ascii range may be used with the current
   encoding.

 * New TextLayout and StandardTextLayout classes to perform text
   wrapping and alignment. Text widgets now have a layout parameter to
   allow use of custom TextLayout objects.

 * New layout structure replaces line translation structure. Layout
   structure now allows arbitrary reordering/positioning of text
   segments, inclusion of UTF-8 characters and insertion of text not
   found in the original text string.

 * Removed util.register_align_mode() and util.register_wrap_mode().
   Their functionality has been replaced by the new layout classes.


Urwid 0.8.10
============

2005-11-27

 * Expanded tutorial to cover advanced ListBox usage, custom widget
   classes and the Pile, BoxAdapter, Columns, GridFlow and Overlay
   classes.

 * Added escape sequence for "shift tab" to curses_display.

 * Added ListBox.set_focus_valign() to allow positioning of the focus
   widget within the ListBox.

 * Added WidgetWrap class for extending existing widgets without
   inheriting their complete namespace.

 * Fixed web_display/mozilla breakage from 0.8.9. Fixed crash on invalid
   locale setting. Fixed ListBox slide-back bug. Fixed improper space
   trimming in calculate_alignment(). Fixed browse.py example program
   rows bug. Fixed sum definition, use of long ints for python2.1. Fixed
   warnings with python2.1. Fixed Padding.get_pref_col() bug. Fixed
   Overlay splitting CJK characters bug.


Urwid 0.8.9
===========

2005-10-21

 * New Overlay class for drawing widgets that obscure parts of other
   widgets. May be used for drop down menus, combo boxes, overlapping
   "windows", caption text etc.

 * New BarGraph, GraphVScale and ProgressBar classes for graphical
   display of data in Urwid applications.

 * New method for configuring keyboard input timeouts and delays:
   curses_display.Screen.set_input_timeouts().

 * Fixed a ListBox.set_focus() bug.


Urwid 0.8.8
===========

2005-06-13

 * New web_display module that emulates a console display within a web
   browser window. Application must be run as a CGI script under Apache.

   Supports font/window resizing, keepalive for long-lived connections,
   limiting maximum concurrent connections, polling and connected update
   methods. Tested with Mozilla Firefox and Internet Explorer.

 * New BoxAdapter class for using box widgets in places that usually
   expect flow widgets.

 * New curses_display input handling with better ESC key detection and
   broader escape code support.

 * Shortened resize timeout on gradual resize to improve responsiveness.


Urwid 0.8.7
===========

2005-05-21

 * New widget classes: Button, RadioButton, CheckBox.

 * New layout widget classes: Padding, GridFlow.

 * New dialog.py example program that behaves like dialog(1) command.

 * Pile widgets now support selectable items, focus changing with up and
   down keys and setting the cursor position.

 * Frame widgets now support selectable items in the header and footer.

 * Columns widgets now support fixed width and relative width columns, a
   minimum width for all columns, selectable items within columns
   containing flow widgets (already supported for box widgets), focus
   changing with left and right keys and setting the cursor position.

 * Filler widgets may now wrap box widgets and have more alignment options.

 * Updated tour.py example program to show new widget types and
   features.

 * Avoid hogging cpu on gradual window resize and fix for slow resize
   with cygwin's broken curses implementation.

 * Fixed minor CJK problem and curs_set() crash under MacOSX and Cygwin.

 * Fixed crash when deleting cells in calc.py example program.


Urwid 0.8.6
===========

2005-01-03

 * Improved support for CJK double-byte encodings: BIG5, UHC, GBK,
   GB2312, CN-GB, EUC-KR, EUC-CN, EUC-JP (JISX 0208 only) and EUC-TW
   (CNS 11643 plain 1 only)

 * Added support for ncurses' use_default_colors() function to
   curses_display module (Python >= 2.4).

   register_palette() and register_palette_entry() now accept "default"
   as foreground and/or background. If the terminal's default attributes
   cannot be detected black on light gray will be used to accommodate
   terminals with always-black cursors.

   "default" is now the default for text with no attributes. This means
   that areas with no attributes will change from light grey on black
   (curses default) to black on light gray or the terminal's default.

 * Modified examples to not use black as background of Edit widgets.

 * Fixed curses_display curs_set() call so that cursor is hidden when
   widget in focus has no cursor position.


Urwid 0.8.5
===========

2004-12-15

 * New tutorial covering basic operation of: curses_display.Screen,
   Canvas, Text, FlowWidget, Filler, BoxWidget, AttrWrap, Edit, ListBox
   and Frame classes

 * New widget class: Filler

 * New ListBox functions: get_focus(), set_focus()

 * Debian packages for Python 2.4.

 * Fixed curses_display bug affecting text with no attributes.


Urwid 0.8.4
===========

2004-11-20

 * Improved support for Cyrillic and other simple 8-bit encodings.

 * Added new functions to simplify taking screenshots:
   html_fragment.screenshot_init() and
   html_fragment.screenshot_collect()

 * Improved urwid/curses_display.py input debugging

 * Fixed cursor in screenshots of CJK text. Fixed "end" key in Edit
   boxes with CJK text.


Urwid 0.8.3
===========

2004-11-15

 * Added support for CJK double-byte encodings.

   Word wrapping mode "space" will wrap on edges of double width
   characters. Wrapping and clipping will not split double width
   characters.

   curses_display.Screen.get_input() may now return double width
   characters. Text and Edit classes will work with a mix of regular and
   double width characters.

 * Use new method Edit.set_edit_text() instead of Edit.update_text().

 * Minor improvements to edit.py example program.


Urwid 0.8.2
===========

2004-11-08

 * Re-released under GNU Lesser General Public License.


Urwid 0.8.1
===========

2004-10-29

 * Added support for monochrome terminals. see
   curses_display.Screen.register_palette_entry() and example programs.
   set TERM=xterm-mono to test programs in monochrome mode.

 * Added unit testing code test_urwid.py to the examples.

 * Can now run urwid/curses_display.py to test your terminal's input and
   colour rendering.

 * Fixed an OSX browse.py compatibility issue. Added some OSX keycodes.


Urwid 0.8.0
===========

2004-10-17

 * Initial Release
