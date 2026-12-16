.. _display-modules:

*******************
  Display Modules
*******************

.. currentmodule:: urwid

Urwid's display modules provide a layer of abstraction for drawing to the screen and reading user input.
Which display module you choose depends on how you plan to use Urwid.

.. image:: images/display_modules.png
   :alt: Display modules figure.
         display.raw reads a POSIX tty or the Windows console and draws on a console or terminal.
         display.curses works through the curses library and draws on a console or terminal.
         display.websocket works through a WebSocket connection of the application's server and draws in a web
         browser.
         display.web runs as a CGI script under Apache and draws in a web browser.
         display.html_fragment takes simulated input and draws HTML text.
         display.lcd, which is deprecated, works through a serial port and draws on a Crystalfontz LCD.

You typically select a display module by passing it to the :class:`MainLoop` constructor:

::

    loop = MainLoop(widget, ..., screen=urwid.display.curses.Screen())

If you do not specify a display module, the main loop uses :class:`display.raw.Screen` by default:

::

    # These are the same
    loop = MainLoop(widget, ...)
    loop = MainLoop(widget, ..., screen=urwid.display.raw.Screen())

Raw and Curses Display Modules
==============================

Urwid has two display modules for displaying to terminals or the console.

The raw display module implements :class:`display.raw.Screen` in Python without external dependencies.
The screen sends and interprets terminal escape sequences directly.
:class:`MainLoop` uses it by default.

The :class:`display.curses.Screen` class uses the curses or ncurses library
provided by the operating system. The library does some optimization of screen
updates and uses terminfo to adjust to the user's terminal.

The (n)curses library disables colors when it detects a monochrome terminal,
so give a separate set of attributes for monochrome mode when registering a palette with
:class:`display.curses.Screen`.
The curses screen draws the 8 basic colors, and draws a bright color as its dark counterpart.
See :ref:`setting-a-palette`.

The curses screen takes one constructor option, ``in_band_resize``, which is ``False`` by default.
With ``in_band_resize=True`` the screen turns on the resize notifications that the terminal sends in the input
(DEC private mode 2048) and takes the size from them as well as from the resizes curses reports,
as described in :ref:`in-band-resize`.
The screen does not ask the terminal whether it supports the mode, so pass ``True`` only for a terminal known to
support it.
The screen turns the mode on only when both standard input and the curses output are terminals,
and never on Windows.
The mode stays on while ncurses suspends the program, so a terminal resized then sends the notifications to the
shell.

This table summarizes the differences between the two modules:

============================== =========== ==============
..                             raw display curses display
============================== =========== ==============
optimized C code               no          YES
compatible with any terminal   no          YES [1]_
UTF-8 support                  YES         YES [2]_
bright foreground without bold YES [3]_    no
88-/256-/24-bit color support  YES         no
mouse dragging support         YES         no
external event loop support    YES         no
OSC 8 hyperlinks               YES [4]_    no
window title                   YES [5]_    no
clipboard copy (OSC 52)        YES [6]_    no
in-band resize (mode 2048)     YES [7]_    YES [8]_
alternate scroll (mode 1007)   YES [9]_    no
underline styles and color     YES [10]_   no
bell                           YES [11]_   YES [11]_
task progress (OSC 9;4)        YES [12]_   no
cursor shape (DECSCUSR)        YES [13]_   no
desktop notification           YES [14]_   no
============================== =========== ==============

.. [1] if the terminfo entry exists and the TERM environment variable is set
       correctly
.. [2] if Python is linked against the wide version of ncurses
.. [3] when ``TERM`` names a terminal that draws bright colors without bold, such as xterm, a VTE-based
       terminal, Konsole, kitty or Windows Terminal, or after ``set_terminal_properties(bright_is_bold=False)``
.. [4] after ``set_terminal_properties(hyperlinks=True)``, see :ref:`hyperlinks`
.. [5] with :meth:`display.raw.Screen.set_title`.
       The previous title comes back when the screen stops, on terminals with a title stack and on the Windows console.
.. [6] with :meth:`display.raw.Screen.copy_to_clipboard`, on terminals that support OSC 52
.. [7] on terminals that support it, see :ref:`in-band-resize`
.. [8] with ``in_band_resize=True``, see :ref:`in-band-resize`
.. [9] with ``alternate_scroll=True`` or ``False``, see :ref:`mouse-input`;
       left to the terminal by default
.. [10] on terminals that draw them, see :ref:`underline-styles`
.. [11] with ``bell()`` while the screen runs; the terminal decides whether it sounds or flashes
.. [12] with :meth:`display.raw.Screen.set_progress`, on terminals that show OSC 9;4 in the tab or the taskbar,
       such as Windows Terminal
.. [13] with :attr:`Canvas.cursor_shape` or :meth:`display.raw.Screen.set_cursor_shape`, see
       :ref:`the custom widgets section <custom-widgets-cursor>`
.. [14] with :meth:`display.raw.Screen.notify`, on terminals that show OSC 99, OSC 9 or OSC 777 notifications,
        such as kitty and Konsole


.. _raw-screen-options:

Raw Screen Options
------------------

The :class:`display.raw.Screen` constructor takes these arguments.
The first five can be passed by position, the rest by keyword only.

- ``input`` is the terminal input, ``sys.stdin`` by default.
  It is any object with a ``fileno()`` method, and the screen reads that descriptor directly.
- ``output`` is the terminal output, ``sys.stdout`` by default.
  It is any object with ``write(str)`` and ``flush()`` methods.
  The screen reads the terminal size from its descriptor, when it has one.
- ``bracketed_paste_mode`` turns on bracketed paste.
  The terminal then sends pasted text between a ``'begin paste'`` key and an ``'end paste'`` key.
- ``focus_reporting`` turns on focus reporting.
  The terminal then sends a ``'focus in'`` key and a ``'focus out'`` key when its window gains or loses focus.
  See :ref:`paste-and-focus` for both modes.
- ``extended_keys`` reports the keys that the legacy key encodings cannot tell apart, such as ``'ctrl enter'``,
  through the keyboard protocol the terminal supports.
  It is ``False`` by default.
  See :ref:`extended-keys`.
- ``in_band_resize`` takes the terminal size from the resize notifications that the terminal sends in the input
  (DEC private mode 2048) as well as from ``SIGWINCH``.
  See :ref:`in-band-resize`.
- ``alternate_scroll`` sets whether the terminal sends the mouse wheel as cursor up and down keys
  (DEC private mode 1007).
  ``None``, the default, leaves the terminal's own setting.
  ``True`` or ``False`` sets the mode when the screen starts, and the screen sets back the state the terminal
  reported when it stops.
  See :ref:`mouse-input`.
- ``underline_styles`` draws the underline styles and underline colors of the display attributes.
  ``None``, the default, decides by the terminfo entry of ``TERM`` and by the terminal's replies to its queries.
  ``True`` or ``False`` forces the choice.
  See :ref:`underline-styles`.
- ``alternate_buffer`` decides whether the screen draws on the terminal's alternate screen.
  It is ``True`` by default.
  See :ref:`raw-screen-buffer`.
- ``erase_on_exit`` erases the last frame drawn in the normal buffer when the screen stops.
  It is ``False`` by default.
  See :ref:`raw-screen-buffer`.
- ``install_signal_handlers`` decides whether the screen installs its ``SIGWINCH`` and ``SIGTSTP`` handlers.
  It is ``True`` by default.
  See :ref:`loop-off-main-thread`.
- ``suspend_dispatch`` is called with a suspend that the application carries out in its main thread.
  It exists on POSIX systems only.
  See :ref:`suspend-off-main-thread`.
- ``color_scheme_reporting`` reports whether the terminal's colors are dark or light (DEC private mode 2031).
  It is ``False`` by default.
  See :ref:`color-scheme`.

``bracketed_paste_mode``, ``focus_reporting`` and ``in_band_resize`` are ``None`` by default,
and ``color_scheme_reporting`` can be ``None`` too.
``None`` asks the terminal with a DECRQM query when the screen starts, and turns the mode on once the terminal
reports that it supports the mode.
``True`` or ``False`` sets the mode without asking.
On POSIX, ``in_band_resize=None`` stays off on the iTerm2 releases that send the notifications without their final
byte.
The screen sends the queries only when the input is a terminal.

The screen can run on a terminal other than the one on standard input and output,
such as a second terminal window or a pseudo-terminal the application opened.
The input is opened in binary mode without buffering, and the output in text mode::

    tty_in = open("/dev/pts/3", "rb", buffering=0)
    tty_out = open("/dev/pts/3", "w", encoding="utf-8")
    screen = urwid.display.raw.Screen(input=tty_in, output=tty_out)
    loop = urwid.MainLoop(widget, screen=screen)

The kernel sends ``SIGWINCH`` only to the foreground process group of the terminal whose size changed.
A screen on a terminal that is not the process's controlling terminal therefore learns of a resize
from the in-band resize notifications, on a terminal that sends them,
or from a call to :meth:`~urwid.display.raw.Screen.notify_resize`.


.. _raw-screen-buffer:

The Alternate Screen and the Normal Buffer
------------------------------------------

By default the raw screen draws on the terminal's alternate screen, which the stop leaves again,
so what was printed before the start is shown unchanged after it.
A terminal without an alternate screen ignores the switch to it, and the frames are drawn over its normal screen.
What was printed before the start is then not shown again after the stop.
When the input is a terminal, the screen asks the terminal at each start whether it has an alternate screen.
Once the terminal reported that it has none, later starts skip the switch.

A screen made with ``alternate_buffer=False`` draws in the terminal's normal buffer instead::

    screen = urwid.display.raw.Screen(alternate_buffer=False)
    loop = urwid.MainLoop(widget, screen=screen)

The frames start on the row the cursor is on at the start, below what was printed before, and scroll the terminal
when they reach past its last row.
A frame ends at its last row that shows something: text, a background color other than the default one,
or the cursor.
Blank rows in the default attributes below that row are not drawn, and the rows a shorter frame gives up are erased.
The stop leaves the cursor in the first column below the frame, so what is printed after it follows the frame.
A screen made with ``erase_on_exit=True`` erases the frame when it stops instead, and leaves the cursor on its first row,
so nothing of the interface is left on the terminal.
:meth:`MainLoop.paused`, :meth:`MainLoop.pause` and the suspend on ctrl z erase the frame either way, through
:meth:`~urwid.display.raw.Screen.erase_frame`:
the other program's output then follows what was printed before the start, and the frame is drawn again below it.
An application that stops and starts the screen itself calls :meth:`~urwid.display.raw.Screen.erase_frame` before
the stop for the same result.
A frame taller than the terminal has scrolled its first rows into the history, and no erase reaches them.
After a width change that no frame has been drawn at yet, the erase scrolls the visible rows into the history
instead, as a frame does after a width change, described below.

:meth:`~urwid.display.raw.Screen.print_above` writes text markup as lines above the frame, such as a log of what
the application has done, in the screen's palette::

    loop.screen.print_above(["finished: ", ("name", "build")])

It erases the frame, writes the lines where the frame started, and the next draw draws the frame below them.
As later output pushes them up, the lines scroll into the terminal's history and stay there after the stop.
Control characters other than tab and line feed are written as ``?``.
On the alternate screen it writes nothing, since that screen has no history.
Text printed with :func:`print` while the screen runs is not moved above the frame and lands inside it.

Some terminals, such as kitty, tmux and VTE, wrap the rows already on the screen again when the window's width changes,
which moves the frame's rows.
So after a width change the screen scrolls every visible row into the terminal's history
and draws the next frame from the first row.
The earlier frame stays in the history above it.

The terminal reports the mouse on its own rows, counted from its first row, while the frame starts lower.
So while mouse tracking is on, once a frame is written, the screen asks the terminal for the cursor position
(``CSI 6 n``) and learns the terminal row of the frame's first row from the reply.
Mouse events then arrive on the frame's rows, as on the alternate screen.

- A mouse event above or below the frame is dropped, except a release, which is moved onto the frame's nearest row
  because it ends a press or a drag.
- Until the reply is in, mouse events are dropped, and a release arrives on the frame's first row.
  A request with no reply within two seconds is sent again, and after three of them the screen stops asking until
  the next start, or until a late reply shows that the terminal answers.
  A terminal that does not answer gives no mouse events.
- The screen asks from the 17th column or a later one, a column per request, so the column of a reply tells which
  request it answers. A reply from the first 16 columns of the terminal's first row has the form of F3 with
  modifiers. On a terminal narrower than 17 columns the screen does not ask.
- The screen keeps the frame's row current when frames scroll the terminal.
  A resize moves the frame, so mouse events from the resize on wait for the next frame: after a width change it
  starts on the first row, and after a change of the height alone the screen asks again.
  It also asks again after a restart, and after lines are printed above the frame.
- A mouse event made while a frame scrolls the terminal can be read after that frame, and then lands on a row the
  scroll moved.

:meth:`~urwid.display.raw.Screen.start` takes the same choice as its one argument.
The buffer of a start is, in this order:

1. the ``alternate_buffer`` argument of this start;
2. the argument of the last start that was given one;
3. the setting the screen was made with.

So a screen stopped and started again, as :meth:`MainLoop.paused` and :meth:`MainLoop.pause` do,
stays in the buffer it was started in.
``start(alternate_buffer=None)`` goes back to the setting.


.. _raw-screen-inline:

Drawing Below the Shell Prompt
------------------------------

A screen in the normal buffer can take only the rows its interface needs, below what the shell printed before it,
as a progress display does.
Put the content at the top of a :class:`Filler`::

    body = urwid.Filler(urwid.Pile(rows), valign=urwid.TOP)
    screen = urwid.display.raw.Screen(alternate_buffer=False)
    loop = urwid.MainLoop(body, palette, screen=screen)

The application is given the whole terminal size, as on the alternate screen,
and the frame ends at the content's last row, as :ref:`raw-screen-buffer` describes,
together with the lines printed above the frame, the stop, the width changes and the mouse.

Content that fills every row gives a frame as tall as the terminal.
Such a frame behaves like a full-screen application drawn in the normal buffer:
the earlier output scrolls into the history, and each frame replaces the visible screen.

Two programs in :ref:`example-programs` show this in a terminal and are meant for checking it by hand:

- ``inline_tasks.py`` draws a list of tasks with progress bars below the shell prompt.
  It prints each finished task above the frame, finishes a task when its skip button is clicked,
  and leaves the last frame on the terminal when it exits.
- ``normal_buffer.py`` fills the terminal, and shows each input event with the frame row it reached.
  It hands the terminal over with the screen paused, prints a line above the frame,
  and suspends on :kbd:`ctrl z` on POSIX systems.

Limits besides those in :ref:`raw-screen-buffer`:

- A stop after a width change and before the next frame, without ``erase_on_exit``, moves the cursor down by
  the rows the earlier frame had, so that frame stays visible.
  A terminal that wrapped those rows again at the new width can leave the shell's prompt a few rows away from
  where the frame now ends.
- tmux copies a screen that is erased whole into its history, while its option ``scroll-on-clear`` is on,
  which is its default.
  A frame that starts on the first row, as a frame as tall as the terminal and every frame after a width change do,
  is erased whole: before :meth:`~urwid.display.raw.Screen.print_above`, at a hand-over, and at the stop with
  ``erase_on_exit``. A copy of the frame then stays in tmux's history.
- The normal buffer was checked in xterm, kitty, Alacritty, tmux, VTE, Konsole, xterm.js and the Linux console.
  It was not checked on the Windows screen or in the terminals of macOS.


.. _raw-screen-windows:

The Raw Screen on Windows
-------------------------

On Windows, :mod:`urwid.display.raw` exports a Windows implementation under the same name,
:class:`display.raw.Screen`, and :class:`MainLoop` uses it by default.
It draws with the same escape sequences as on POSIX, and these parts differ:

- ``input`` is a socket, not a file.
  With the default ``None`` the screen creates a socket pair, and a thread reads the console input and writes it into
  that socket.
  The thread writes a console resize into the socket as an in-band resize notification, in order with the keys.
  A socket that the caller passes gets no console input and no resizes from the screen.
- ``in_band_resize`` is accepted and has no effect, because the console reports each resize itself.
- The screen installs no signal handlers and starts in any thread.
  ``install_signal_handlers`` decides instead whether it registers a console control handler.
  When :kbd:`Ctrl+Break`, or a :kbd:`Ctrl+C` that the application left to Windows, ends the process,
  that handler restores the console first.
- The constructor has no ``suspend_dispatch``.
  The screen has no :meth:`~urwid.display.raw.Screen.request_suspend`, and :mod:`urwid.display.raw` does not export
  the suspend classes.
- The screen reads the size of the console window only when ``output`` is ``sys.stdout``.
  For any other output it uses 80 columns by 24 rows.

When standard input and standard output are both console handles, :meth:`~urwid.display.raw.Screen.start` turns on
virtual terminal processing for the output and virtual terminal input for the input
(``ENABLE_VIRTUAL_TERMINAL_PROCESSING`` and ``ENABLE_VIRTUAL_TERMINAL_INPUT``),
and :meth:`~urwid.display.raw.Screen.stop` sets back the modes it found.
On a console that refuses the output mode, ``start()`` raises :exc:`RuntimeError` before it writes any escape
sequence, since such a console prints the sequences as text.
When the standard handles are not consoles, for example when they are redirected, the screen changes no console
mode and writes the escape sequences as they are.

:meth:`MainLoop.watch_pipe` does not exist on Windows.
Another thread hands work to the loop with :meth:`MainLoop.call_from_thread`.
For asyncio on Windows, see :ref:`event-loops`.


.. _loop-off-main-thread:

A Loop Off the Main Thread
--------------------------

Only the main thread can install a signal handler.
The raw screen installs two as it starts: one for ``SIGWINCH``, which reports a resize,
and one for ``SIGTSTP``, which restores the terminal before the process is suspended.
In any other thread its :meth:`~urwid.display.raw.Screen.start` therefore raises :exc:`ValueError`,
before it writes anything to the terminal.

An application that keeps the main thread for its own work makes the screen with
``install_signal_handlers=False`` and handles both signals itself.
The screen then starts in any thread.
The application's ``SIGWINCH`` handler, installed in the main thread, tells the screen that the size may have
changed with :meth:`~urwid.display.raw.Screen.notify_resize`, which is safe to call from a signal handler::

    screen = urwid.display.raw.Screen(install_signal_handlers=False)
    signal.signal(signal.SIGWINCH, lambda _signum, _frame: screen.notify_resize())
    loop = urwid.MainLoop(widget, screen=screen)
    threading.Thread(target=loop.run).start()

Without the screen's ``SIGTSTP`` handler, an outside ``SIGTSTP`` stops the process with the terminal still in the
screen's modes.
Such an application installs its own ``SIGTSTP`` handler, which asks the screen for the suspend,
as described in :ref:`suspend-off-main-thread`,
or turns the terminal's suspend key off (:meth:`~urwid.display.raw.Screen.tty_signal_keys`),
so that Ctrl+Z arrives as a key.

Overriding :meth:`~urwid.display.raw.Screen.signal_init` and
:meth:`~urwid.display.raw.Screen.signal_restore` to do nothing has the same effect.

An application that gives up waiting for the loop's thread, for example one that hangs in a callback,
cannot stop the screen from its own thread, since the screen belongs to the loop's thread.
:meth:`~urwid.display.raw.Screen.stop_sequence` returns the escape sequences the screen's stop would write,
without writing them or changing the screen, so the application writes them to the terminal itself and restores
the terminal settings it saved before the screen started.
It writes through a descriptor of its own that does not block, since the loop's thread can hold the lock of
``sys.stdout`` or wait in a write to a terminal that stopped reading::

    saved = termios.tcgetattr(sys.stdin.fileno())
    ...
    thread.join(timeout=5)
    if thread.is_alive():
        termios.tcsetattr(sys.stdin.fileno(), termios.TCSANOW, saved)
        fd = os.open("/dev/tty", os.O_WRONLY | os.O_NONBLOCK | os.O_NOCTTY)
        try:
            os.write(fd, screen.stop_sequence().encode())
        except BlockingIOError:
            pass  # the terminal takes nothing, so it keeps the screen's modes
        finally:
            os.close(fd)


.. _suspend-off-main-thread:

Suspend Off the Main Thread
---------------------------

The suspend API in this section exists on POSIX systems only.
:mod:`urwid.display.raw` does not export it on Windows.

Only the main thread can stop the process with ``SIGTSTP`` safely,
since only it can change the signal's disposition, and only it knows whether its own work is at a point where
the process may stop.
A screen without its own ``SIGTSTP`` handler therefore hands the suspend to the application.

:meth:`~urwid.display.raw.Screen.request_suspend` asks for a suspend.
It is safe to call from any thread and from a signal handler, and it only records the request.
Its :class:`~urwid.display.raw.SuspendReply` says what the caller may do:

- ``CHANGING_TERMINAL`` means that the screen is setting the terminal up or restoring it,
  so the caller must not stop the process now.
- ``NOT_RUNNING`` means that the screen does not hold the terminal.

The next input read carries the request out:

- With the screen's own ``SIGTSTP`` handler installed, the screen stops, sends ``SIGTSTP`` to the process with
  the disposition from before its start, and starts again.
- Without it, and with no ``suspend_dispatch``, an input read in the main thread stops the screen, stops the
  process and starts the screen again when the process continues.
  When the stop fails, the screen stays stopped and the error leaves the read.
- With ``suspend_dispatch``, the screen stops and calls it in the screen's thread with a
  :class:`~urwid.display.raw.SuspendRequest`.
  The loop then goes on without the screen: alarms and :meth:`~urwid.MainLoop.call_from_thread` run, but no input
  is read, no resize is reported and nothing is drawn.
- Without the handler and with no way to hand it over, such as a read in another thread without
  ``suspend_dispatch``, the request is dropped with a warning.

The main thread claims the request with a ``with`` block at a point where its own work may stop,
puts the terminal back as the process found it, and stops the process with
:meth:`~urwid.display.raw.SuspendRequest.stop_process`, which returns once the process is continued.
The screen starts again once the block ends, runs the restart callbacks, and draws the whole screen.
A block that raises, or calls :meth:`~urwid.display.raw.SuspendRequest.keep_stopped`, leaves the screen stopped,
so it does not draw on a terminal that was not given back whole.
The loop keeps running without input.
The application takes the terminal back once it is whole by calling the screen's
:meth:`~urwid.display.raw.Screen.start` in the loop's thread, for example through
:meth:`~urwid.MainLoop.call_from_thread`.
A request that is not claimed within five seconds expires, and the screen takes the terminal back by itself::

    pending: collections.deque[urwid.display.raw.SuspendRequest] = collections.deque()

    wake_r, wake_w = os.pipe()  # the main thread's blocking waits select on wake_r
    os.set_blocking(wake_r, False)
    os.set_blocking(wake_w, False)


    def dispatch(request: urwid.display.raw.SuspendRequest) -> None:  # screen's thread; must not block
        request.add_restart_callback(apply_tty_key_policy)
        pending.append(request)
        with contextlib.suppress(BlockingIOError):  # a full pipe already holds a wake-up
            os.write(wake_w, b"\0")


    screen = urwid.display.raw.Screen(install_signal_handlers=False, suspend_dispatch=dispatch)
    signal.signal(signal.SIGTSTP, lambda _signum, _frame: screen.request_suspend())


    def at_safe_point() -> None:  # main thread, between operations
        with contextlib.suppress(BlockingIOError):  # drained before the deque is read: a later request writes again
            while os.read(wake_r, 4096):
                pass
        while pending:
            request = pending.popleft()
            with request as claimed:
                if claimed:
                    try:
                        put_descriptors_back()  # inside the block: a partial restore is undone too
                        request.stop_process()
                    finally:
                        redirect_descriptors()

Nothing is claimed in a signal handler, because a handler interrupts the main thread in the middle of an
operation.
The example uses ``collections.deque`` to avoid taking a ``queue.Queue`` lock the interrupted thread may hold.
A handler that only sets a flag does not end a blocking call, which Python retries, so the main thread's blocking
waits include the wake-up descriptor when the process has to stop promptly.
A key binding can ask for the suspend too: with the suspend key turned off, Ctrl+Z arrives as ``'ctrl z'``,
and the application's ``unhandled_input`` calls :meth:`~urwid.display.raw.Screen.request_suspend` for it.


Other Display Modules
=====================

.. _websocket-display:

WebSocket Display Module ``display.websocket``
----------------------------------------------

The :mod:`urwid.display.websocket` module draws your application into a web
browser page over a WebSocket.
It does not depend on an HTTP or WebSocket library.
Instead, a small adapter written for the server library you use connects one
:class:`display.websocket.Screen` to each WebSocket connection.

* The adapter serves the page from :func:`display.websocket.html_page` and the
  files in :data:`display.websocket.STATIC_FILES`.
* For each connection it creates a screen with a :class:`display.websocket.Transport`
  that sends text messages over that connection, and a :class:`MainLoop` on the
  event loop the server library runs on. It calls :meth:`MainLoop.start` instead of
  :meth:`MainLoop.run`, because the server library runs the event loop.
* It gives each main loop the shared event loop wrapped in a :class:`GuardedEventLoop`
  whose handler closes that session's screen. Without the wrapper, an exception in one
  session stops the event loop, and with it every session.
* It passes every message from the browser to :meth:`display.websocket.Screen.feed`
  and closes the connection when that raises
  :exc:`display.websocket.InvalidMessageError`.
* It calls :meth:`MainLoop.stop` when the connection closes.
* It counts the messages its library has not written yet.
  At a high mark it calls :meth:`display.websocket.Screen.pause_writing`,
  and at a low mark :meth:`display.websocket.Screen.resume_writing`.
  While paused, the screen keeps only its newest frame.
  At the resume it sends that frame, built against what the page shows.
  A slow page or a burst of draws then gives fewer frames instead of a growing queue.
  The title and the progress wait for the resume as well.
  The bell, a notification and a clipboard copy are sent at once.

The screen is at most :data:`display.websocket.MAX_COLS` columns by
:data:`display.websocket.MAX_ROWS` rows, 223 each by default, the largest size
an X10 mouse report can address in a terminal. A page in a larger window
uses that size and leaves the rest of the window empty. For a taller or wider
screen, give the same ``max_cols`` and ``max_rows`` to the
:class:`display.websocket.Screen` and to :func:`display.websocket.html_page`.

Every session is a live connection.
There are no files, pipes or session tokens on the server.
The screen accepts only the messages its page script sends: a known key name, a window size, a cell size,
a mouse event, a focus change or a color scheme, in a message of limited length.
:exc:`ExitMainLoop` raised by an input handler ends only the session it was raised in.

The page reports mouse presses, releases and drags on the screen, and the scroll
wheel, as the :ref:`mouse events <mouse-input>` of the other screens. It takes the
mouse buttons on the screen area for the application, so text there cannot be
selected with the mouse, and the right button does not open the browser's menu.
The wheel turned with :kbd:`Ctrl` held is left to the browser, which zooms the
page with it.

The screen takes these terminal features over to the page:

* :meth:`display.websocket.Screen.set_title` sets the title of the page, which the browser shows in its tab.
  The page shows its own title again when the connection closes.
* The cursor is drawn in the shape :attr:`Canvas.cursor_shape` or :meth:`display.websocket.Screen.set_cursor_shape`
  gives it, see :ref:`the custom widgets section <custom-widgets-cursor>`.
* With ``focus_reporting=True`` the screen sends ``'focus in'`` and ``'focus out'`` when the browser window gains
  or loses the keyboard focus, as the raw display does, see :ref:`paste-and-focus`.
* With ``color_scheme_reporting=True`` the screen sends ``('color scheme', 'dark')`` or
  ``('color scheme', 'light')`` from the browser's ``prefers-color-scheme`` setting when the page connects and when
  the setting changes, as the raw display does, see :ref:`color-scheme`.
* :meth:`display.websocket.Screen.bell` flashes the screen area of the page, as a terminal's visual bell does.
* :meth:`display.websocket.Screen.notify` shows a desktop notification through the browser.
  The browser shows it only on a page served over HTTPS or from ``localhost``, and only with the user's
  permission, which the page asks for at the next key press or click after a notification.
  Then it shows the latest notification that waited for the permission.
* :meth:`display.websocket.Screen.copy_to_clipboard` copies text to the system clipboard.
  The browser copies only on a page served over HTTPS or from ``localhost``, shortly after a key press or a click.
* :meth:`display.websocket.Screen.set_progress` shows the progress of a task as a bar in the page's status line,
  with the states of the raw display's progress.
* :attr:`display.websocket.Screen.cell_size` is the size of a character cell in pixels, which the page reports.
  With ``mouse_pixels=True`` each mouse event arrives as a :class:`~urwid.display.PixelMouseEvent`,
  with the position of the pointer inside its cell, see :ref:`mouse-pixels`.

The focus and color scheme reports and the pixel offsets are off by default,
because code written for key names and plain mouse events does not expect them.
The websocket_tornado.py_ example below uses the title, the reports, the bell, notifications, the clipboard and
the progress.

The page has no inline script or style, so it works under a strict ``Content-Security-Policy``.
The screen itself does no access control.
The adapter checks the ``Origin`` of each WebSocket handshake, limits the message size and the number of sessions,
and authenticates users.
It does so on a loopback address as well, because every user of the host can reach that address.

The websocket_tornado.py_ example is such an adapter for Tornado, with these checks
in place, a limit on failed logins, and a :class:`GuardedEventLoop` per session.

.. warning::
    The example shows how to connect the screen to a server library.
    It is not a production server.
    Its TLS support only loads a given certificate and key, and it was not tested against real clients.
    Whoever builds a production service is responsible for its TLS, which covers:

    - the certificates and their renewal
    - the protocol versions and ciphers
    - usually, a reverse proxy or load balancer that terminates TLS

    The same holds for authentication beyond the single shared token of the example.

.. _websocket_tornado.py: https://github.com/urwid/urwid/blob/master/examples/websocket_tornado.py


.. _multi-display:

Several Screens at Once ``display.multi``
-----------------------------------------

A :class:`MainLoop` has one screen.
:class:`display.multi.Screen` is a screen that draws the same view on every screen attached to it,
so one application can be shown in a terminal and in browser pages at once.
There is one widget tree and one focus, and any attached screen can give input.

.. code-block:: python

    screen = urwid.display.multi.Screen()
    screen.attach(urwid.display.raw.Screen())
    loop = urwid.MainLoop(widget, palette, screen=screen)
    # later, for each WebSocket connection:
    screen.attach(urwid.display.websocket.Screen(transport))

* Screens attach and detach while the main loop runs.
  A screen is attached to one multi-screen at a time, nested ones included,
  and an attach that would put a multi-screen inside itself is refused.
  A screen that attaches gets the palette, is started, and is drawn with the current frame at once.
* The view has the smallest number of columns and of rows of the attached screens that are started.
  A screen that reports 0 columns or 0 rows, such as a terminal without a window size, is left out and not drawn.
  Once it reports a size, it counts again and is drawn from the next frame on.
  A larger screen shows the view at the top left and middle dots in the rest, as tmux does.
  The dot is ``.`` where the target encoding has no middle dot, and the ``fill`` argument sets another character.
* A screen attached with ``attach(screen, ignore_size=True)`` never changes the view's size,
  as a tmux client with ``ignore-size``.
  A viewer next to an operator's terminal then does not shrink the view.
  It is drawn and read like any other screen.
  Its own resize only changes how it is drawn.
* A screen attached with ``attach(screen, read_only=True)`` only watches, as a tmux client with ``read-only``.
  It is drawn like any other screen.
  Its own resize counts.
  Its keys, mouse events and raw key codes are dropped.
  Its mouse tracking is switched off, so a watcher's terminal keeps its own text selection.
  The two flags are independent: a watcher that must not change the view's size gets both.
  While a focused :class:`Terminal` holds the signal keys of the attached terminals, it holds a watcher's too.
  Otherwise the signal keys of a watcher's terminal are the caller's set-up.
* An attached screen that its owner stops, for example to hand that terminal to another program,
  is left out until it is started again. The other screens go on.
  When a mouse drag may have started on that screen, every unfinished drag ends, as at :meth:`MainLoop.paused`:
  each :meth:`MainLoop.subscribe_mouse_release` callback is called with ``None``.
  An application that hands over a screen whose input does not pass through the multi-screen
  calls :meth:`MainLoop.end_mouse_drag` itself.
  While no screen that sets the view's size is started with a size, the view keeps the size it had,
  so the view is not laid out again at another size.
* An attached multi-screen sets the view's size with the size its own screens set.
  While none of them sets a size, it is left out of the view's size and is drawn at the view's size.
  A subclass that overrides :meth:`~display.multi.Screen.get_cols_rows` sets the size that method returns.
* :meth:`MainLoop.paused` and :meth:`MainLoop.pause` erase the frame of each started screen
  that draws in the normal buffer, as they do for such a screen alone, before they stop them all.
* The input of all screens reaches the main loop in the order it arrives.
  A mouse event is read in the part of the view the screen shows,
  and :exc:`ExitMainLoop` raised for a key of any screen ends the main loop.
* The main loop learns of a resize when the view's size changes, and only then:
  a larger screen that grows, or a screen that attaches without shrinking the view, does not make it lay out again.
  The resize comes before the input that follows it, so that input is handled at the new size.
  A mouse event that follows it is dropped, as on the raw display, because it was aimed at a frame of the old size.
* A focused :class:`Terminal` widget turns off the signal keys, such as :kbd:`Ctrl+C`,
  of every started attached terminal, since the input of any of them reaches it,
  and gives them back when it loses the focus.
  While it has the focus, a terminal that attaches or starts gives its keys up as soon as the multi-screen learns of it:
  at once for the raw display, which tells of its start, and at the next frame for a screen that does not.
  One that detaches gets back what its application kept, so it keeps its keys when it starts again alone.
* :meth:`~display.multi.Screen.tty_signal_keys` reads and sets the signal keys of every attached terminal,
  also inside an attached multi-screen. With ``keep=True`` the keys are kept for the screens attached later as well.
  A terminal that detaches, and each one at ``keep=False`` with no keys, stops keeping them
  and gets back the keys it had when it started.
  A call without *keep* leaves a stopped terminal alone, since another program may own it then.
  Keys the application keeps while a focused :class:`Terminal` has them stay kept when the widget gives them back.
* The multi-screen sends ``STARTED_SCREENS_CHANGED`` after each attach and detach,
  and when the set of its started attached screens changes, also inside an attached multi-screen.
* The terminal features that are no part of the view reach every attached screen that has them:
  :meth:`~display.multi.Screen.set_title` and :meth:`~display.multi.Screen.set_progress` also reach a stopped screen
  and a screen that attaches later, while :meth:`~display.multi.Screen.bell`,
  :meth:`~display.multi.Screen.notify` and :meth:`~display.multi.Screen.copy_to_clipboard` reach the started ones.
  A screen that fails one of them is logged, and the others go on.
* :meth:`~display.multi.Screen.notify_resize` tells every attached screen that has it of a resize,
  from any thread or from a ``SIGWINCH`` handler.
* A :class:`Terminal` widget's child that asks for the default colors gets those of the first attached terminal
  that knows them, see :attr:`~display.multi.Screen.terminal_default_colors`.
  Another attached terminal may draw other defaults.
* A screen can attach when it takes its input through ``hook_event_loop()``:
  the raw display, the WebSocket display and :class:`urwid.testing.ScriptedScreen`.
  The curses display cannot.
* A WebSocket screen whose connection closed stays attached and keeps its size,
  so the code that owns the connection detaches it when the connection closes.

A subclass changes the behaviour through its documented extension points:
:meth:`~display.multi.Screen.view_origin` chooses the part of the view a smaller screen shows,
:meth:`~display.multi.Screen.screen_failed` decides what happens when an attached screen fails,
also in its own input callbacks and when it gives its size,
and overriding :meth:`~display.multi.Screen.get_cols_rows` sets another view size.

The websocket_tornado.py_ example attaches the terminal too when it is started with ``--terminal``.


CGI Web Display Module ``display.web``
--------------------------------------

The :mod:`urwid.display.web` module lets you run your application as a CGI
script under Apache instead of running it in a terminal.

This module is a proof of concept. There are security and responsiveness issues
that need to be resolved before this module is recommended for production use.

The tour.py_ example program shows how to use this module.

.. _tour.py: https://github.com/urwid/urwid/blob/master/examples/tour.py


Screenshot Display Module ``html_fragment``
-------------------------------------------

Screenshots of Urwid interfaces can be rendered in plain HTML.
The :class:`display.html_fragment.HtmlGenerator` display module does this by simulating user input
and capturing the screen as fragments of HTML each time :meth:`display.html_fragment.HtmlGenerator.draw_screen`
is called.

These fragments can be included in HTML documents.
They render properly in any browser that uses a monospaced font for text in ``<pre>`` tags.
The text of an HTML screenshot is searchable and selectable in a web browser,
and the screenshot shrinks and grows when the user changes the browser's text size.
:func:`display.canvas_to_html` writes one rendered canvas the same way, without simulated input.

An SVG Image of a Canvas
------------------------

:func:`display.canvas_to_svg` writes one rendered canvas as an SVG image, laid out as a terminal lays it out:

* Every character is placed in its own cell, and a wide character takes two.
  A single character is squeezed or stretched to its cells,
  so a glyph from a wider fallback font does not overlap the next one.
* The box-drawing characters and the block elements are drawn as shapes, so borders and bars join between rows
  whatever the font.
* Colors and text attributes are resolved as for :func:`display.canvas_to_html`,
  and the terminal's default colors are arguments.

The fonts are named, not included: the program that draws the SVG needs fonts with every character it shows,
or draws an empty box for the characters none of them has.

The screenshots in this documentation are made this way.
``docs/tools/screenshots.py`` runs each example program in a :class:`Terminal` widget,
sends it the keys of its ``.keys`` script, writes the screen with :func:`display.canvas_to_svg`,
and draws it with resvg, which loads only the fonts the tool names and reports any character none of them has.


LCD Display Module ``display.lcd``
----------------------------------

.. deprecated:: 5.1.0
    The LCD display module will be removed in version 6.0, with no replacement.

Almost any device that displays characters in a grid can be used as a screen.
The :mod:`urwid.display.lcd` module has some base classes for simple LCD character display devices,
and a complete implementation, :class:`display.lcd.CF635Screen`, for Crystalfontz 635 USB displays with six buttons.

The lcd_cf635.py_ example program shows how to use this module.

.. _lcd_cf635.py: https://github.com/urwid/urwid/blob/master/examples/lcd_cf635.py

.. seealso:: `Urwid on a Crystalfontz 635 LCD <http://excess.org/article/2010/03/urwid-crystalfontz-635-lcd/>`_


.. _writing-display-modules:

Writing a Display Module
========================

A display module is a subclass of :class:`BaseScreen`.
It overrides the methods below, and :class:`MainLoop` calls them as described for each:

- :meth:`~BaseScreen.draw_screen` draws a canvas of the given size.
  It is the only abstract method.
  :class:`MainLoop` calls it with the size and the canvas of the topmost widget each time it draws.
- :meth:`~BaseScreen.get_cols_rows` returns the screen size as ``(columns, rows)``, 80 by 24 by default.
  :class:`MainLoop` calls it before the first draw and after each ``'window resize'`` in the input.
  A screen reports a resize by passing ``'window resize'`` among its keys.
- ``_start()`` and ``_stop()`` set the screen up and tear it down.
  A subclass overrides these, not :meth:`~BaseScreen.start` and :meth:`~BaseScreen.stop`, which keep
  :attr:`~BaseScreen.started` up to date and call ``_stop()`` when ``_start()`` raises.
  :class:`MainLoop` starts the screen when it starts, stops it when it stops, and stops and starts it around
  :meth:`MainLoop.paused`.
- ``hook_event_loop(event_loop, callback)`` registers watches on the event loop, which call ``callback`` with the
  list of keys and the list of raw input codes whenever input arrives.
  ``unhook_event_loop(event_loop)`` removes them.
  :class:`MainLoop` calls both when it starts and stops, and again each time the screen emits the
  ``INPUT_DESCRIPTORS_CHANGED`` signal.
- :meth:`~BaseScreen.set_mouse_tracking` turns mouse input on or off, and does nothing by default.
  :class:`MainLoop` calls it after each start when ``handle_mouse`` is ``True``.
- :meth:`~BaseScreen.clear` makes the next draw repaint the whole screen, and does nothing by default.
  :class:`MainLoop` calls it for the ``'redraw screen'`` command and after :meth:`MainLoop.paused`.

The palette methods, :meth:`~BaseScreen.register_palette`, :meth:`~BaseScreen.register_palette_entry`
and :meth:`~BaseScreen.remove_palette_entry`,
and the attribute lookup with :meth:`~BaseScreen.resolve_attr` are inherited.
:class:`MainLoop` passes its ``palette`` argument to :meth:`~BaseScreen.register_palette`.

A screen without ``hook_event_loop()`` cannot share an event loop.
:class:`MainLoop` then reads its input in a loop of its own, through ``set_input_timeouts(max_wait)`` and
``get_input(True)``, which returns the keys and the raw codes.
Passing ``event_loop`` to :class:`MainLoop` together with such a screen raises :exc:`NotImplementedError`.
See :ref:`screens-without-event-loop-support`.
:meth:`display.raw.Screen.get_input_descriptors` is a helper that the raw screen's own
:meth:`~display.raw.Screen.hook_event_loop` uses, and :class:`MainLoop` does not call it.

A screen that draws on a terminal reached in another way can subclass :class:`display.raw.Screen` instead.
The twisted_serve_ssh.py_ example does this for an SSH session.
It overrides :meth:`~display.raw.Screen.get_cols_rows`, :meth:`~display.raw.Screen.draw_screen` and
:meth:`~display.raw.Screen.hook_event_loop`, and passes the bytes it receives to the inherited ``parse_input()``,
which decodes them into keys.

A minimal screen that keeps the text of the last canvas, with its input passed in by the caller:

>>> import urwid
>>> class TextScreen(urwid.BaseScreen):
...     def __init__(self, size):
...         super().__init__()
...         self.size = size
...         self.lines = []
...         self.callback = None
...
...     def get_cols_rows(self):
...         return self.size
...
...     def draw_screen(self, size, canvas):
...         self.lines = [line.decode() for line in canvas.text]
...
...     def hook_event_loop(self, event_loop, callback):
...         self.callback = callback
...
...     def unhook_event_loop(self, event_loop):
...         self.callback = None
...
...     def feed(self, keys):
...         self.callback(keys, [])
>>> screen = TextScreen((10, 1))
>>> loop = urwid.MainLoop(urwid.Filler(urwid.Edit("> ")), screen=screen)
>>> _ = loop.start()
>>> screen.feed(["h", "i"])
>>> loop.draw_screen()
>>> screen.lines
['> hi      ']
>>> loop.stop()
>>> screen.started
False

.. _twisted_serve_ssh.py: https://github.com/urwid/urwid/blob/master/examples/twisted_serve_ssh.py
