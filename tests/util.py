from __future__ import annotations

import contextlib
import contextvars
import errno
import gc
import itertools
import os
import selectors
import threading
import typing
import unittest.mock

import urwid
import urwid.testing

if typing.TYPE_CHECKING:
    import weakref
    from collections.abc import Callable, Collection, Iterator


class SelectableText(urwid.Text):
    def selectable(self):
        return True

    def keypress(self, size, key):
        return key


class ParentMutatingText(SelectableText):
    """Selectable text that runs *callback* before returning a key unhandled or answering a cursor move."""

    def __init__(self, markup: str, callback: Callable[[], object], *, accept_cursor: bool = True) -> None:
        """Run *callback* on every keypress and cursor move, and answer cursor moves with *accept_cursor*."""
        super().__init__(markup)
        self.callback = callback
        self.accept_cursor = accept_cursor

    def keypress(self, size: tuple[int], key: str) -> str:
        """Run the callback, then return *key* unhandled."""
        self.callback()
        return super().keypress(size, key)

    def move_cursor_to_coords(self, _size: tuple[int], _col: int, _row: int) -> bool:
        """Run the callback, then report whether the cursor move is accepted."""
        self.callback()
        return self.accept_cursor


class NotAWidget:
    __slots__ = ("name", "symbol")

    def __init__(self, name: str, symbol: bytes) -> None:
        self.name = name
        self.symbol = symbol

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r}, symbol={self.symbol!r})"

    def selectable(self) -> bool:
        return False

    def pack(self, max_col_row: tuple[int, int] | tuple[int], focus: bool = False) -> tuple[int, int]:
        if len(max_col_row) == 2:
            return max_col_row
        return max_col_row[0], self.rows(max_col_row)

    def rows(self, max_col_row: tuple[int], focus: bool = False) -> int:
        return 1

    def render(self, max_col_row: tuple[int, int] | tuple[int], focus: bool = False) -> urwid.Canvas:
        maxcol = max_col_row[0]
        line = self.symbol * maxcol
        if len(max_col_row) == 1:
            return urwid.TextCanvas((line,), maxcol=maxcol)
        return urwid.TextCanvas((line,) * max_col_row[1], maxcol=maxcol)


class ImplementWidget:
    __slots__ = ("name", "symbol")

    def sizing(self) -> frozenset[urwid.Sizing]:
        return frozenset((urwid.BOX, urwid.FLOW))

    @property
    def base_widget(self) -> urwid.AbstractWidget:
        return self

    def __init__(self, name: str, symbol: bytes) -> None:
        self.name = name
        self.symbol = symbol

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r}, symbol={self.symbol!r})"

    def selectable(self) -> bool:
        return False

    @property
    def focus(self) -> None:
        return None

    def _invalidate(self) -> None:
        pass

    def rows(self, max_col_row: tuple[int], focus: bool = False) -> int:
        return 1

    def pack(self, size: typing.Any, focus: bool = False) -> tuple[int, int]:
        return self.rows(size, focus)

    def render(self, max_col_row: tuple[int, int] | tuple[int], focus: bool = False) -> urwid.Canvas:
        maxcol = max_col_row[0]
        line = self.symbol * maxcol
        if len(max_col_row) == 1:
            return urwid.TextCanvas((line,), maxcol=maxcol)
        return urwid.TextCanvas((line,) * max_col_row[1], maxcol=maxcol)

    def keypress(self, size: tuple[int, int] | tuple[int], key: str) -> str | None:
        return key

    def mouse_event(
        self,
        size: tuple[int, int] | tuple[int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        return False


class FocusHeightWidget(urwid.Widget):
    """Selectable BOX and FLOW widget whose height depends on focus.

    It is 2 rows tall out of focus and 5 rows in focus by default.
    It records the size each input and cursor method is called with.
    """

    _sizing = frozenset((urwid.BOX, urwid.FLOW))
    _selectable = True

    def __init__(
        self,
        *,
        unfocused_rows: int = 2,
        focused_rows: int = 5,
        cursor_row: int = 0,
    ) -> None:
        """Build the widget with no size recorded.

        :param unfocused_rows: the height out of focus.
        :param focused_rows: the height in focus.
        :param cursor_row: the row :meth:`get_cursor_coords` reports the cursor on.
        """
        super().__init__()
        self._unfocused_rows = unfocused_rows
        self._focused_rows = focused_rows
        self._cursor_row = cursor_row
        #: The size each input and cursor method was called with, as ``(method name, size)``.
        self.sizes: list[tuple[str, tuple[int] | tuple[int, int]]] = []

    def rows(self, size: tuple[int], focus: bool = False) -> int:
        """Return the height in focus or out of focus."""
        return self._focused_rows if focus else self._unfocused_rows

    def render(self, size: tuple[int] | tuple[int, int], focus: bool = False) -> urwid.TextCanvas:
        """Render rows of ``x``, as many as :meth:`rows` reports for a flow size.

        The canvas carries the cursor when the widget is in focus.
        """
        maxcol = size[0]
        maxrow = self.rows((maxcol,), focus) if len(size) == 1 else size[1]
        cursor = (0, self._cursor_row) if focus else None
        return urwid.TextCanvas([b"x" * maxcol for _ in range(maxrow)], cursor=cursor, maxcol=maxcol)

    def keypress(self, size: tuple[int] | tuple[int, int], key: str) -> str | None:
        """Record the size and return every key unhandled."""
        self.sizes.append(("keypress", size))
        return key

    def get_cursor_coords(self, size: tuple[int] | tuple[int, int]) -> tuple[int, int]:
        """Record the size and report the cursor in the first column of the cursor row."""
        self.sizes.append(("get_cursor_coords", size))
        return 0, self._cursor_row

    def mouse_event(
        self,
        size: tuple[int] | tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool:
        """Record the size and handle the event."""
        self.sizes.append(("mouse_event", size))
        return True


def collect_and_count_alive(refs: Collection[weakref.ReferenceType[typing.Any]]) -> int:
    """Collect garbage until a pass frees none of the objects behind *refs*, and return how many are alive.

    A tracing collector (PyPy) frees an object released by a weakref callback
    only in a pass after the one that ran the callback.
    Stopping after an unchanged pass takes at least two passes, so the callbacks of the last freeing pass have run.
    """
    before = None
    for _ in range(10):
        gc.collect()
        alive = sum(ref() is not None for ref in refs)
        if alive == before:
            break
        before = alive
    return alive


class Index:
    """Integer-like object whose ``__index__`` and ``__int__`` give different values."""

    def __init__(self, value: int) -> None:
        self.value = value

    def __index__(self) -> int:
        return self.value

    def __int__(self) -> int:
        return 1


class CountingIndex:
    """Integer-like object that counts how often ``__index__`` is called."""

    def __init__(self, value: int = 0) -> None:
        self.value = value
        self.calls = 0

    def __index__(self) -> int:
        self.calls += 1
        return self.value


class TtyRefusingSelector(selectors.SelectSelector):
    """Stand-in for ``KqueueSelector`` on macOS, which refuses to register a descriptor opened from ``/dev/tty``."""

    def register(self, fileobj: typing.Any, events: int, data: typing.Any = None) -> selectors.SelectorKey:
        """Refuse *fileobj* with ``EINVAL``."""
        raise OSError(errno.EINVAL, "Invalid argument")


def assert_attribute_redraws(
    test: unittest.TestCase,
    make: Callable[..., urwid.Widget],
    size: tuple[int] | tuple[int, int],
    name: str,
    value: typing.Any,
) -> None:
    """Assert that setting attribute *name* of a rendered widget redraws it as one built with that value.

    :param make: builds the widget; it is called with no arguments, and with ``name=value``.
    :param size: size to render at; with one dimension, ``rows()`` is compared as well.
    """
    widget = make()
    # The canvas cache holds canvases weakly: keep the old one alive, as a screen showing it does.
    old_canvas = widget.render(size)
    if len(size) == 1:
        widget.rows(size)
    setattr(widget, name, value)
    expected = make(**{name: value})
    expected_text = expected.render(size).text
    test.assertNotEqual(old_canvas.text, expected_text, f"{name}={value!r} does not change the canvas")
    test.assertEqual(expected_text, widget.render(size).text)
    # Pickles and copies carry the instance state: it keeps the attribute under its own name across releases.
    test.assertEqual(value, vars(widget)[name])
    if len(size) == 1:
        test.assertEqual(expected.rows(size), widget.rows(size))


def assert_redraws_after_child_change(
    test: unittest.TestCase,
    container: urwid.Widget,
    size: tuple[()] | tuple[int] | tuple[int, int],
    change: Callable[[], object],
    expected: tuple[bytes, ...],
    *,
    focus: bool = False,
    cached: bool = False,
) -> None:
    """Assert that a rendered *container* is drawn again after *change* changes one of its children.

    :param test: the test case that reports the failure; it also clears the canvas cache when it ends.
    :param container: the widget whose canvas has to be drawn again.
    :param size: size to render at.
    :param change: changes a child, without touching *container* itself.
    :param expected: the text of the canvas after the change.
    :param focus: whether *container* is rendered in focus.
    :param cached: also assert that the canvas cache holds the canvas of *container* before the change.
    """
    urwid.CanvasCache.clear()
    test.addCleanup(urwid.CanvasCache.clear)
    # The canvas cache holds canvases weakly: keep the old one alive, as a screen showing it does.
    old_canvas = container.render(size, focus)
    if cached:
        test.assertIs(old_canvas, urwid.CanvasCache.fetch(container, type(container), size, focus))
    change()
    test.assertIsNone(urwid.CanvasCache.fetch(container, type(container), size, focus))
    test.assertNotEqual(expected, tuple(old_canvas.text))
    test.assertEqual(expected, tuple(container.render(size, focus).text))


def mock_loop() -> unittest.mock.Mock:
    """Return a mock ``MainLoop`` whose ``set_alarm_in`` returns the handles ``"alarm 0"``, ``"alarm 1"``, ..."""
    loop = unittest.mock.Mock(spec=urwid.MainLoop)
    loop.set_alarm_in.side_effect = (f"alarm {n}" for n in itertools.count())
    return loop


def fire(loop: unittest.mock.Mock, call: int = -1) -> None:
    """Call the alarm callback of the *call*-th ``set_alarm_in`` call of *loop*, as the loop does when it fires."""
    _seconds, callback = loop.set_alarm_in.call_args_list[call].args
    callback(loop, None)


def external_loop(
    widget: urwid.Widget | None = None,
    event_loop: urwid.EventLoop | None = None,
    **kwargs: typing.Any,
) -> urwid.MainLoop:
    """Return a loop over a mock raw screen, which start() hooks into *event_loop* without a terminal."""
    screen = unittest.mock.Mock(spec=urwid.display.raw.Screen)
    screen.started = True
    screen.get_cols_rows.return_value = (10, 5)
    # it is on no terminal, so it has no signal keys, as a real screen with no tty reports
    screen.tty_signal_keys.return_value = None
    screen._tty_fileno.return_value = None
    return urwid.MainLoop(
        widget if widget is not None else urwid.SolidFill(),
        screen=screen,
        event_loop=event_loop if event_loop is not None else urwid.SelectEventLoop(),
        handle_mouse=False,
        **kwargs,
    )


def raised_in_copied_context(loop: urwid.MainLoop, function: Callable[[], object]) -> BaseException | None:
    """Run *function* on a new thread in a copy of an alarm's context, while *loop* runs; return what it raised.

    A free-threaded build starts every thread in such a copy, so the thread sees *loop* as the running loop.
    """
    raised: list[BaseException | None] = []

    def worker(context: contextvars.Context) -> None:
        try:
            context.run(function)
        except BaseException as exc:  # noqa: BLE001  # the caller asserts on what was raised
            raised.append(exc)
        else:
            raised.append(None)

    def alarm(_loop: urwid.MainLoop, _data: object) -> typing.NoReturn:
        thread = threading.Thread(target=worker, args=(contextvars.copy_context(),))
        thread.start()
        thread.join(5)
        raise urwid.ExitMainLoop

    loop.set_alarm_in(0, alarm)
    loop.run()
    return raised[0]


class GetHook(dict):  # type: ignore[type-arg]  # holds whatever the dict it stands in for holds
    """Dict that calls ``hook`` once, right after the next ``get()`` lookup."""

    def __init__(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Start with the items of ``dict(*args, **kwargs)`` and no hook set."""
        super().__init__(*args, **kwargs)
        self.hook: Callable[[], object] | None = None

    def get(self, *args: typing.Any) -> typing.Any:
        result = super().get(*args)
        hook, self.hook = self.hook, None
        if hook is not None:
            hook()
        return result


def interleave(
    first: Callable[[], object],
    second: Callable[[], object],
    arm: Callable[[Callable[[], None]], object],
) -> None:
    """Run *first* on a thread until it pauses, run *second* on another thread meanwhile, then let *first* go on.

    *arm* receives the pause and installs it where *first* reaches it once.
    *second* gets 0.2 seconds while *first* waits, or waits itself for a lock *first* holds.
    On a machine too slow to reach the race in that time the race is missed, and the test passes; it never fails then.
    Each thread is given 5 seconds, so a deadlock fails the test instead of hanging it.
    The threads are daemon threads, so one left waiting does not keep the test run from exiting.

    :raises AssertionError: *first* never paused, and raised nothing, or a thread did not end.
    :raises BaseException: what *first* or *second* raised, the one of *first* when both did.
    """
    paused, resume = threading.Event(), threading.Event()

    def pause() -> None:
        paused.set()
        resume.wait(5)

    arm(pause)
    raised: dict[str, BaseException] = {}

    def run(name: str, function: Callable[[], object]) -> None:
        try:
            function()
        except BaseException as exc:  # noqa: BLE001  # re-raised on the test's thread below
            raised[name] = exc

    threads = [
        threading.Thread(target=run, args=("first", first), daemon=True),
        threading.Thread(target=run, args=("second", second), daemon=True),
    ]
    threads[0].start()
    if not paused.wait(5):
        if "first" in raised:
            raise raised["first"]
        raise AssertionError("the first call never reached its pause")
    threads[1].start()
    threads[1].join(0.2)
    resume.set()
    for thread in threads:
        thread.join(5)
    if any(thread.is_alive() for thread in threads):
        raise AssertionError("a call did not end: the two threads wait for each other")
    for name in ("first", "second"):
        if name in raised:
            raise raised[name]


class StartRecordingScreen(urwid.testing.ScriptedScreen):
    """Unscripted screen that records the arguments of each :meth:`_start` and can fail the next one."""

    def __init__(self) -> None:
        super().__init__(inputs=None)
        self.start_calls: list[tuple[tuple[typing.Any, ...], dict[str, typing.Any]]] = []
        self.fail_next_start = False

    def _start(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Record the arguments, and raise :exc:`OSError` once when :attr:`fail_next_start` is set."""
        self.start_calls.append((args, kwargs))
        if self.fail_next_start:
            self.fail_next_start = False
            raise OSError("start failed")


class NonExternalLoopScreen(urwid.BaseScreen):
    """Screen with no ``hook_event_loop`` support, forcing :meth:`MainLoop._run_screen_event_loop`."""

    def __init__(self, cols_rows: tuple[int, int] = (10, 5)) -> None:
        super().__init__()
        self._cols_rows = cols_rows
        self.input_calls = 0
        self.timeouts: list[float | None] = []

    def get_cols_rows(self) -> tuple[int, int]:
        return self._cols_rows

    def draw_screen(self, size: tuple[int, int], canvas: typing.Any) -> None:
        pass

    def get_input(self, raw_keys: bool = False) -> tuple[list[typing.Any], list[int]]:
        self.input_calls += 1
        return [], []

    def set_input_timeouts(self, max_wait: float | None = None) -> None:
        self.timeouts.append(max_wait)


def _forbidden_process_call(*args: object) -> typing.NoReturn:
    """Fail a test that signals a process while the child of a terminal is mocked."""
    msg = f"process signalled with {args} while the child process is mocked"
    raise AssertionError(msg)


@contextlib.contextmanager
def pipe_terminal() -> Iterator[tuple[urwid.Terminal, int]]:
    """Yield a terminal whose pty master is the read end of a pipe, with the pipe's write end.

    No child process is started, the tty is not touched, and :meth:`urwid.Terminal.terminate` does nothing,
    so the pipe can be watched by a real selector.
    """
    from unittest import mock  # urwid.vterm, which the patches import, does not exist on Windows

    rd, wr = os.pipe()
    try:
        with (
            mock.patch("urwid.vterm._pty.start_child", return_value=(1 << 30, rd, None)),
            mock.patch("urwid.vterm._session.atexit"),
            mock.patch("urwid.vterm._pty.fcntl.ioctl", return_value=0),
            mock.patch("urwid.vterm._session.RealTerminal"),
            # terminate() is patched out, so a widget left focused would hold the keys in the shared holder
            mock.patch("urwid.vterm._session.SIGNAL_KEYS", urwid.vterm._session._SignalKeys()),
            mock.patch("urwid.vterm._pty.os.kill", side_effect=_forbidden_process_call),
            mock.patch("urwid.vterm._pty.os.killpg", side_effect=_forbidden_process_call),
            mock.patch("urwid.vterm._pty.signal.pthread_kill", side_effect=_forbidden_process_call),
            mock.patch.object(urwid.Terminal, "terminate"),
        ):
            yield urwid.Terminal(["/bin/false"]), wr
    finally:
        os.close(rd)
        os.close(wr)
