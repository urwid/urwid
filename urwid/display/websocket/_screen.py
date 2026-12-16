"""The screen, its transport protocol and the page it draws into."""

from __future__ import annotations

import dataclasses
import html
import itertools
import json
import pathlib
import string
import types
import typing

from urwid.display import _browser
from urwid.display._browser import BrowserScreen, is_key_name
from urwid.display._browser._render import _MODIFIERS
from urwid.display.common import PixelMouseEvent
from urwid.display.escape import _checked_progress
from urwid.event_loop.abstract_loop import ExitMainLoop
from urwid.util import _WHEEL_BUTTONS

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from urwid.canvas import Canvas
    from urwid.display.escape._sequences import ProgressState
    from urwid.event_loop import EventLoop

__all__ = (
    "MAX_COLS",
    "MAX_MESSAGE_LENGTH",
    "MAX_PENDING_INPUT",
    "MAX_ROWS",
    "STATIC_FILES",
    "InvalidMessageError",
    "Screen",
    "StaticFile",
    "Transport",
    "html_page",
)

#: the default largest width, in columns: the largest an X10 mouse report can address in a terminal
MAX_COLS: typing.Final = 223
#: the default largest height, in rows, for the same reason
MAX_ROWS: typing.Final = 223
#: the longest message from the browser, in characters; a valid message is far shorter
MAX_MESSAGE_LENGTH: typing.Final = 256
#: the most keys and mouse events received and not yet handed to the main loop
MAX_PENDING_INPUT: typing.Final = 64

# the urwid.display package, which StaticFile.source names its files in
_ASSET_DIR: typing.Final = pathlib.Path(__file__).parent.parent
# the directory of the shared page script and style sheet, relative to it
_BROWSER_DIR: typing.Final = _browser.ASSET_DIR.relative_to(_ASSET_DIR).as_posix()

# the mouse events the page script sends, without modifiers
_MOUSE_EVENTS: typing.Final = frozenset({"mouse press", "mouse release", "mouse drag"})
# the button numbers the page script sends: left, middle, right, the four wheel directions and the two side buttons
_MOUSE_BUTTONS: typing.Final = range(1, 10)


# what feed() hands to the main loop: a key name, a mouse event, or a colour scheme report
_Input: typing.TypeAlias = (
    str | tuple[str, int, int, int] | tuple[typing.Literal["color scheme"], typing.Literal["dark", "light"]]
)


class InvalidMessageError(ValueError):
    """A message from the browser does not follow the protocol of the page script."""


class Transport(typing.Protocol):
    """The connection to one browser page, implemented by the adapter for its server library."""

    def send(self, text: str) -> None:
        """Send *text* to the page as one text message, without blocking.

        It may drop the text when the connection is already closing.
        It does not drop a frame while the connection stays open, since the next frame may refer to its rows.
        An adapter whose messages wait to be written calls :meth:`Screen.pause_writing` instead.
        """

    def close(self) -> None:
        """Close the connection.

        It does nothing when the connection is already closed or closing.
        """


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True)
class StaticFile:
    """A file the page loads from the directory it was served from."""

    content_type: str
    source: str  # the path of the file in the urwid.display package

    def read(self) -> bytes:
        """Return the content of the file."""
        return (_ASSET_DIR / self.source).read_bytes()


#: the files the page loads, by the name the page uses relative to its own URL
STATIC_FILES: typing.Final[Mapping[str, StaticFile]] = types.MappingProxyType(
    {
        "web.css": StaticFile("text/css; charset=utf-8", f"{_BROWSER_DIR}/common.css"),
        "websocket.css": StaticFile("text/css; charset=utf-8", "websocket/websocket.css"),
        "web_common.js": StaticFile("text/javascript; charset=utf-8", f"{_BROWSER_DIR}/common.js"),
        "websocket.js": StaticFile("text/javascript; charset=utf-8", "websocket/websocket.js"),
    }
)


def html_page(
    title: str,
    websocket_path: str,
    *,
    max_cols: int = MAX_COLS,
    max_rows: int = MAX_ROWS,
) -> str:
    """Return the HTML page that connects to a :class:`Screen`.

    The page has no inline script or style,
    so it works under a ``Content-Security-Policy`` that allows scripts and styles from ``'self'`` only.
    It loads the :data:`STATIC_FILES` by names relative to its own URL.
    It carries the largest screen size, so the page fits its screen area to the size the screen uses
    and does not report the mouse beyond it.

    >>> page = html_page("Demo & test", "ws")
    >>> "<title>Demo &amp; test</title>" in page
    True
    >>> 'data-websocket-path="ws"' in page
    True

    :param title: the application name shown in the title and above the screen; it is escaped.
    :param websocket_path: the URL of the WebSocket, relative to the page's URL; it is escaped.
    :param max_cols: the largest width; the same value as the screen's *max_cols*.
    :param max_rows: the largest height; the same value as the screen's *max_rows*.
    :raises ValueError: *max_cols* or *max_rows* is less than 1.
    """
    if max_cols < 1 or max_rows < 1:
        raise ValueError(f"largest screen size must be positive: {max_cols}x{max_rows}")
    return string.Template((_ASSET_DIR / "websocket" / "websocket.html").read_text("utf-8")).substitute(
        title=html.escape(title),
        websocket_path=html.escape(websocket_path),
        max_cols=max_cols,
        max_rows=max_rows,
    )


def _reject_constant(name: str) -> typing.NoReturn:
    """Reject the ``NaN`` and ``Infinity`` constants that :func:`json.loads` accepts by default.

    :raises ValueError: always.
    """
    raise ValueError(name)


class Screen(BrowserScreen):
    """Screen that draws into one browser page through a :class:`Transport`.

    It takes input only from :meth:`feed`, so it needs no file descriptor, and it runs on any event loop.
    Input reaches the main loop through an alarm of the event loop, which is what makes the main loop redraw.

    :exc:`~urwid.ExitMainLoop` raised by an input handler ends this session only: the screen closes its transport.
    Any other exception from an input handler or a redraw, and :exc:`~urwid.ExitMainLoop` from an alarm,
    stops the event loop,
    and with it every session it runs, unless the main loop runs on a :class:`~urwid.GuardedEventLoop`
    whose handler calls :meth:`close`.

    Call every method from the thread that runs the event loop.
    An adapter whose server library runs on another thread hands its calls over with the event loop's thread-safe call.

    .. important::
        Do not use :meth:`~urwid.MainLoop.paused` with this screen: there is no terminal to hand over.
    """

    def __init__(
        self,
        transport: Transport,
        *,
        cols: int = 80,
        rows: int = 24,
        max_cols: int = MAX_COLS,
        max_rows: int = MAX_ROWS,
        focus_reporting: bool = False,
        color_scheme_reporting: bool = False,
        mouse_pixels: bool = False,
    ) -> None:
        """Initialize an unstarted screen that sends through *transport*.

        :param transport: the connection to the page.
        :param cols: the width until the page reports its own; at most *max_cols* is used.
        :param rows: the height until the page reports its own; at most *max_rows* is used.
        :param max_cols: the largest width the page may report; pass the same value to :func:`html_page`.
        :param max_rows: the largest height the page may report; pass the same value to :func:`html_page`.
        :param focus_reporting: pass ``"focus in"`` and ``"focus out"`` to the main loop
            when the page's window gains or loses the keyboard focus.
        :param color_scheme_reporting: pass ``("color scheme", "dark")`` or ``("color scheme", "light")``
            to the main loop when the page connects and when the browser's colour scheme changes.
        :param mouse_pixels: pass mouse events as :class:`~urwid.display.PixelMouseEvent`,
            with the position of the pointer inside its cell in pixels.
        :raises ValueError: *cols*, *rows*, *max_cols* or *max_rows* is less than 1.
        """
        super().__init__()
        if cols < 1 or rows < 1 or max_cols < 1 or max_rows < 1:
            raise ValueError(f"screen sizes must be positive: {cols}x{rows}, at most {max_cols}x{max_rows}")
        self._transport = transport
        self._max_size = (max_cols, max_rows)
        self._size = (min(cols, max_cols), min(rows, max_rows))
        self._event_loop: EventLoop | None = None
        self._callback: Callable[[list[_Input], list[int]], typing.Any] | None = None
        # input checked by feed() and not yet handed to the main loop: key names, mouse events and colour scheme reports
        self._pending: list[_Input] = []
        # the size each queued "window resize" brings, in order
        self._resize_sizes: list[tuple[int, int]] = []
        # the size after the last "window resize" handed to the main loop
        self._delivered_size = self._size
        # while a batch is handed to the main loop: the size its input arrived at
        self._batch_size: tuple[int, int] | None = None
        # set by the main loop through set_mouse_tracking(); mouse messages are dropped while it is not
        self._mouse_tracking = False
        self._focus_reporting = focus_reporting
        self._color_scheme_reporting = color_scheme_reporting
        self._mouse_pixels = mouse_pixels
        # the width and height of a character cell in pixels, as the page reported them last
        self._cell_size: tuple[int, int] | None = None
        # the progress set_progress() asked for, shown while the screen runs
        self._progress: tuple[ProgressState, int] | None = None
        # the window title set_title() asked for, shown while the screen runs
        self._title: str | None = None
        # whether the page shows a title and a progress the screen sent, which a start without them removes
        self._title_shown = False
        self._progress_shown = False
        # the alarm that hands the pending input to the main loop, while one is scheduled
        self._delivery: typing.Any = None
        self._closed = False
        # set by pause_writing() and cleared by resume_writing(): frames are kept instead of sent
        self._writing_paused = False
        # the newest frame drawn while writing is paused, sent at the resume
        self._kept_frame: tuple[tuple[int, int], Canvas] | None = None
        # the title and the progress changed while writing is paused, sent at the resume
        self._title_due = False
        self._progress_due = False

    @property
    def closed(self) -> bool:
        """Return whether :meth:`close` has ended the session."""
        return self._closed

    @property
    def cell_size(self) -> tuple[int, int] | None:
        """Return the width and height of a character cell in pixels.

        It is None until the page reports them.
        The page reports them when it connects, and again when they change, such as when the page is zoomed.
        A browser lays out a cell in fractions of a pixel, and the page rounds them.
        """
        return self._cell_size

    def get_cols_rows(self) -> tuple[int, int]:
        """Return the size the page reported last, or the size given to the constructor.

        While queued input is handed to the main loop, it is the size that input arrived at instead,
        so the main loop lays out input that arrived before a later resize at the size the page had then.
        """
        if self._batch_size is not None:
            return self._batch_size
        return self._size

    def _start(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Send every row on the next draw, since the page may show rows the screen no longer knows.

        The page shows the title :meth:`set_title` and the progress :meth:`set_progress` asked for.
        """
        self.clear()
        if self._title is not None or self._title_shown:
            self._send_title()
        if self._progress is not None or self._progress_shown:
            self._send_progress()

    def _stop(self) -> None:
        """Drop the frame kept while writing is paused."""
        self._kept_frame = None

    def set_title(self, title: str | None) -> None:
        """Set the title of the page, which the browser shows in its tab or window.

        The title is shown while the screen runs.
        One set before :meth:`start` is shown when the screen starts.
        None gives the page back the title it was served with.
        The page also shows that title again once the connection closes.

        :param title: the title, or None.
        """
        self._title = title
        if self.started:
            self._send_title()

    def _send_title(self) -> None:
        """Ask the page to show the title :meth:`set_title` asked for, or its own title.

        While writing is paused, it is sent at the resume instead.
        """
        if self._writing_paused:
            self._title_due = True
            return
        self._title_due = False
        self._send({"type": "title", "title": self._title})
        self._title_shown = self._title is not None and not self._closed

    def bell(self) -> None:
        """Flash the screen area of the page, as a terminal's visual bell does.

        :raises RuntimeError: the screen is not running.
        """
        if not self.started:
            raise RuntimeError("Start the screen before ringing the bell")
        self._send({"type": "bell"})

    def notify(self, title: str, body: str = "") -> None:
        """Show a desktop notification with *title* and *body*, through the browser.

        The browser shows it only on a page served over HTTPS or from ``localhost``,
        and only with the user's permission.
        The page asks for the permission at the next key press or click after a notification,
        because a browser asks only after a user action.
        Then it shows the latest notification that waited for it.
        Without the permission nothing is shown.

        :param title: the title of the notification.
        :param body: its text, ``""`` for a notification with a title only.
        :raises RuntimeError: the screen is not running.
        """
        if not self.started:
            raise RuntimeError("Start the screen before sending a notification")
        self._send({"type": "notify", "title": title, "body": body})

    def copy_to_clipboard(self, text: str) -> None:
        """Copy *text* to the system clipboard through the browser.

        The browser copies it only on a page served over HTTPS or from ``localhost``,
        and only shortly after a key press or a click on the page, such as the one the application acts on.
        Otherwise nothing is copied.

        :raises RuntimeError: the screen is not running.
        """
        if not self.started:
            raise RuntimeError("Start the screen before copying to the clipboard")
        self._send({"type": "clipboard", "text": text})

    def set_progress(self, state: ProgressState | None, *, percent: int = 0) -> None:
        """Show the progress of a task as a bar in the page's status line.

        The progress is shown while the screen runs.
        One set before :meth:`start` is shown when the screen starts.
        The page removes it when the connection closes.

        :param state: ``"normal"``, ``"error"`` or ``"paused"`` with *percent*, ``"indeterminate"`` for a task whose
            progress is not known, or None to remove the progress.
        :param percent: how much of the task is done, from 0 to 100; ``"indeterminate"`` and None ignore it.
        :raises TypeError: *percent* is not an integer, for a state that takes it.
        :raises ValueError: *percent* is outside 0 to 100, for a state that takes it.
            Also raised when *state* is none of the states.
        """
        self._progress = _checked_progress(state, percent)
        if self.started:
            self._send_progress()

    def _send_progress(self) -> None:
        """Ask the page to show the progress :meth:`set_progress` asked for, or to remove it.

        While writing is paused, it is sent at the resume instead.
        """
        if self._writing_paused:
            self._progress_due = True
            return
        self._progress_due = False
        state, percent = (None, 0) if self._progress is None else self._progress
        self._send({"type": "progress", "state": state, "percent": percent})
        self._progress_shown = self._progress is not None and not self._closed

    def _send(self, command: dict[str, object]) -> None:
        """Send *command* to the page as a JSON object.

        Nothing is sent once the session is closed.
        """
        if self._closed:
            return
        self._transport.send(json.dumps(command))

    def set_mouse_tracking(self, enable: bool = True) -> None:
        """Pass the mouse events the page sends to the main loop, or drop them.

        The page sends them in either case, so it takes the mouse buttons for the application all the time.
        """
        self._mouse_tracking = enable

    def clear(self) -> None:
        """Force the screen to be completely repainted on the next call to draw_screen()."""
        self.last_screen = {}
        self.last_screen_width = 0

    def draw_screen(self, size: tuple[int, int], canvas: Canvas) -> None:
        """Send the rows of *canvas* that the page does not show yet.

        Nothing is sent once the session is closed.
        While writing is paused, *canvas* is kept instead, in place of the one kept before.

        :raises ValueError: *canvas* does not have the number of rows given by *size*.
        """
        if self._closed:
            return
        if self._writing_paused:
            # the check rendering makes, so a wrong canvas fails at the draw that gave it
            if canvas.rows() != size[1]:
                raise ValueError(size[1])
            self._kept_frame = (size, canvas)
            return
        self._transport.send("".join(self._render_rows(size, canvas)))

    def pause_writing(self) -> None:
        """Keep the frames instead of sending them, until :meth:`resume_writing`.

        An adapter calls it when the messages its library has not written yet pass a high mark.
        Only the newest frame is kept.
        A title or a progress set while paused is sent at the resume.
        The bell, a notification and a clipboard copy are still sent.
        A second call in a row does nothing.
        """
        self._writing_paused = True

    def resume_writing(self) -> None:
        """Send frames again, and what was held while paused.

        An adapter calls it when the messages its library has not written yet fall below a low mark.
        The title and the progress changed while paused are sent first.
        The kept frame is then rendered against what the page shows and sent at once.
        Nothing is sent for a screen that is stopped or closed.
        A second call in a row does nothing.

        :raises ValueError: the kept canvas no longer has the number of rows of its size.
        """
        self._writing_paused = False
        kept, self._kept_frame = self._kept_frame, None
        if not self.started or self._closed:
            return
        if self._title_due:
            self._send_title()
        if self._progress_due:
            self._send_progress()
        if kept is not None:
            self._transport.send("".join(self._render_rows(*kept)))

    def hook_event_loop(
        self,
        event_loop: EventLoop,
        callback: Callable[[list[_Input], list[int]], typing.Any],
    ) -> None:
        """Hand the input from :meth:`feed` to *callback* through alarms of *event_loop*.

        :param event_loop: the event loop the main loop runs on.
        :param callback: called with the key names, mouse events and colour scheme reports,
            and an empty list of raw key codes.
        """
        if self._event_loop is not None and self._delivery is not None:
            self._event_loop.remove_alarm(self._delivery)
        self._delivery = None
        self._event_loop = event_loop
        self._callback = callback
        if self._pending:
            self._delivery = event_loop.alarm(0, self._deliver)

    def unhook_event_loop(self, event_loop: EventLoop) -> None:
        """Stop handing input to the callback given to :meth:`hook_event_loop`.

        Input that has not been handed over yet waits for the next :meth:`hook_event_loop`.
        """
        if self._delivery is not None:
            event_loop.remove_alarm(self._delivery)
            self._delivery = None
        self._event_loop = None
        self._callback = None

    def feed(self, message: str | bytes) -> None:
        """Check one message from the page and queue the input it carries.

        A message is a JSON object of one of these forms, with no other keys:

        - ``{"type": "key", "key": <name>}``, where the name is an urwid key name the page script can send:
          a named key such as ``"page up"`` or ``"f5"``, or one character that is not a control character,
          after the modifiers ``"shift "``, ``"meta "`` and ``"ctrl "`` in that order.
        - ``{"type": "resize", "cols": <int>, "rows": <int>}`` with both sizes at least 1.
          A size above the screen's *max_cols* or *max_rows* is reduced to that limit.
          A resize right after one that still waits for the main loop replaces it.
        - ``{"type": "cell size", "width": <int>, "height": <int>}`` with both at least 1,
          sent when the page connects and when the size of a character cell changes; it sets :attr:`cell_size`.
        - ``{"type": "mouse", "event": <name>, "button": <int>, "col": <int>, "row": <int>}``,
          optionally with ``"x": <int>, "y": <int>``,
          where the name is ``"mouse press"``, ``"mouse release"`` or ``"mouse drag"``
          after the same modifiers as a key name,
          the button is 1 to 9 as :class:`~urwid.MouseButton` numbers them,
          the column and row are at least 0,
          and *x* and *y* are the pixels from the left and the top edge of the cell, at least 0;
          an offset beyond the cell size the page reported is moved to the cell's last pixel.
          A position outside the screen is moved to its nearest edge.
          It reaches the main loop as an ``(event, button, col, row)`` tuple,
          or as a :class:`~urwid.display.PixelMouseEvent` with *mouse_pixels* when the message has *x* and *y*,
          and is dropped while mouse tracking is off.
          A drag replaces a drag of the same button that still waits for the main loop,
          and a wheel press is dropped while ``MAX_PENDING_INPUT`` inputs wait,
          so a fast drag or wheel does not end the session.
        - ``{"type": "focus", "focused": <bool>}``, sent when the page's window gains or loses the keyboard focus.
          It reaches the main loop as ``"focus in"`` or ``"focus out"``, and is dropped without *focus_reporting*.
        - ``{"type": "color scheme", "scheme": <name>}``, where the name is ``"dark"`` or ``"light"``,
          sent when the page connects and when the browser's colour scheme changes.
          It reaches the main loop as a ``("color scheme", <name>)`` tuple,
          and is dropped without *color_scheme_reporting*.

        Messages that arrive after :meth:`close` are ignored.

        :param message: the content of one WebSocket message.
        :raises InvalidMessageError: the message is binary, longer than ``MAX_MESSAGE_LENGTH``,
            not of one of the forms above, or more than ``MAX_PENDING_INPUT`` inputs wait for the main loop.
        """
        if self._closed:
            return
        if not isinstance(message, str):
            raise InvalidMessageError("binary message")
        if len(message) > MAX_MESSAGE_LENGTH:
            raise InvalidMessageError(f"message longer than {MAX_MESSAGE_LENGTH} characters")
        try:
            data = json.loads(message, parse_constant=_reject_constant)
        except ValueError as exc:
            raise InvalidMessageError("message is not JSON") from exc

        match data:
            case {"type": "key", "key": str() as key} if len(data) == 2:
                if not is_key_name(key):
                    raise InvalidMessageError("unknown key name")
                self._queue(key)
            case {"type": "resize", "cols": int() as cols, "rows": int() as rows} if len(data) == 3:
                # bool is a subclass of int, and JSON true is no size
                if isinstance(cols, bool) or isinstance(rows, bool) or cols < 1 or rows < 1:
                    raise InvalidMessageError("screen size must be positive integers")
                max_cols, max_rows = self._max_size
                size = (min(cols, max_cols), min(rows, max_rows))
                if self._pending[-1:] == ["window resize"]:
                    # adjacent resizes the main loop has not seen are one, at the newer size
                    self._resize_sizes[-1] = size
                else:
                    self._queue("window resize")
                    self._resize_sizes.append(size)
                self._size = size
            case {"type": "cell size", "width": int() as width, "height": int() as height} if len(data) == 3:
                if isinstance(width, bool) or isinstance(height, bool) or width < 1 or height < 1:
                    raise InvalidMessageError("cell size must be positive integers")
                self._cell_size = (width, height)
            case {
                "type": "mouse",
                "event": str() as event,
                "button": int() as button,
                "col": int() as col,
                "row": int() as row,
            } if len(data) == 5 or (len(data) == 7 and "x" in data and "y" in data):
                name = event
                for modifier in _MODIFIERS:
                    name = name.removeprefix(modifier)
                if name not in _MOUSE_EVENTS:
                    raise InvalidMessageError("unknown mouse event")
                # bool is a subclass of int, and JSON true is no number
                if any(isinstance(value, bool) for value in (button, col, row)) or button not in _MOUSE_BUTTONS:
                    raise InvalidMessageError("mouse button must be an integer from 1 to 9")
                if col < 0 or row < 0:
                    raise InvalidMessageError("mouse position must be non-negative integers")
                offset = (data.get("x"), data.get("y"))
                if len(data) == 7 and not all(
                    isinstance(value, int) and not isinstance(value, bool) and value >= 0 for value in offset
                ):
                    raise InvalidMessageError("mouse pixel offset must be non-negative integers")
                if not self._mouse_tracking:
                    return
                cols, rows = self._size
                mouse: tuple[str, int, int, int] = (event, button, min(col, cols - 1), min(row, rows - 1))
                if self._mouse_pixels and len(data) == 7:
                    x, y = typing.cast("tuple[int, int]", offset)
                    # inside the cell, as on the raw display, whatever a page sent
                    if self._cell_size is not None:
                        x, y = min(x, self._cell_size[0] - 1), min(y, self._cell_size[1] - 1)
                    mouse = PixelMouseEvent(*mouse, pixel_offset=(x, y))
                # a queued key name never starts with the (event, button) pair
                if name == "mouse drag" and self._pending and self._pending[-1][:2] == (event, button):
                    self._pending[-1] = mouse
                # a browser reports many wheel steps a second while the wheel turns: those past the limit are dropped
                elif not (button in _WHEEL_BUTTONS and len(self._pending) >= MAX_PENDING_INPUT):
                    self._queue(mouse)
            case {"type": "focus", "focused": bool() as focused} if len(data) == 2:
                if self._focus_reporting:
                    self._queue("focus in" if focused else "focus out")
            case {"type": "color scheme", "scheme": "dark" | "light" as scheme} if len(data) == 2:
                if self._color_scheme_reporting:
                    self._queue(("color scheme", scheme))
            case _:
                raise InvalidMessageError("unknown message")

    def close(self) -> None:
        """End the session: drop the queued input, ignore further messages and close the transport."""
        if self._closed:
            return
        self._closed = True
        # the page is gone with the connection
        self._title_shown = False
        self._progress_shown = False
        self._kept_frame = None
        self._pending = []
        self._resize_sizes = []
        self._transport.close()

    def _queue(self, key: _Input) -> None:
        """Queue *key*, a key name, a mouse event or a colour scheme report, for the main loop.

        :raises InvalidMessageError: ``MAX_PENDING_INPUT`` inputs already wait for the main loop.
        """
        if len(self._pending) >= MAX_PENDING_INPUT:
            raise InvalidMessageError(f"more than {MAX_PENDING_INPUT} inputs wait for the main loop")
        self._pending.append(key)
        if self._event_loop is not None and self._delivery is None:
            self._delivery = self._event_loop.alarm(0, self._deliver)

    def _deliver(self) -> None:
        """Hand the queued input to the main loop, and close the session when a handler raises ExitMainLoop.

        The input is handed over in batches that end at each ``"window resize"``,
        since :meth:`get_cols_rows` returns the size each batch arrived at while it is handed over:
        the input after a resize is laid out at the new size only in a batch of its own.
        When a handler unhooks or hooks the screen again, the batches not handed over yet wait for the next hook.
        """
        self._delivery = None
        callback = self._callback
        if callback is None or not self._pending:
            return
        keys = self._pending
        sizes = self._resize_sizes
        self._pending = []
        self._resize_sizes = []
        batches: list[list[_Input]] = [[]]
        for key in keys:
            batches[-1].append(key)
            if key == "window resize":
                batches.append([])
        try:
            for index, batch in enumerate(batches):
                # a handler of an earlier batch may have closed the session
                if self._closed or not batch:
                    break
                if self._callback is not callback:
                    self._pending[:0] = itertools.chain.from_iterable(batches[index:])
                    self._resize_sizes[:0] = sizes
                    if self._event_loop is not None and self._delivery is None:
                        self._delivery = self._event_loop.alarm(0, self._deliver)
                    break
                self._batch_size = self._delivered_size
                callback(batch, [])
                if batch[-1] == "window resize":
                    self._delivered_size = sizes.pop(0)
        except ExitMainLoop:
            self.logger.debug("ExitMainLoop raised by an input handler: closing the session")
            self.close()
        except BaseException:
            # the batches after the one that raised are lost, so the size moves on to the newest
            self._delivered_size = self._size
            raise
        finally:
            self._batch_size = None
