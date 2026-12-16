"""Tests for the signal keys of the terminals attached to the multi-screen."""

from __future__ import annotations

import typing
from unittest import mock

import urwid
from tests.display.test_multi import MultiScreenCase, Tolerant, scripted
from urwid.display import multi
from urwid.display.common import RealTerminal
from urwid.testing import ScriptedScreen

#: ^C, ^\, ^Q, ^S and ^Z, the keys a terminal starts with here
_DEFAULT_KEYS: typing.Final = (3, 28, 17, 19, 26)
_OFF: typing.Final = ("undefined",) * 5


class KeysScreen(ScriptedScreen, RealTerminal):
    """A scripted screen on an in-memory terminal whose signal keys it reads and sets as a real terminal does."""

    def __init__(self) -> None:
        """Start with the default keys."""
        super().__init__(size=(20, 5), inputs=None)
        self.keys = list(_DEFAULT_KEYS)
        # every call fails, as on a terminal that is gone
        self.fail = False
        # it is on no tty: a call reads nothing and changes nothing, and only a keep is recorded
        self.no_tty = False

    def tty_signal_keys(  # type: ignore[override]
        self,
        intr: typing.Literal["undefined"] | int | bytes | None = None,
        quit: typing.Literal["undefined"] | int | bytes | None = None,  # noqa: A002  # the name the real method has
        start: typing.Literal["undefined"] | int | bytes | None = None,
        stop: typing.Literal["undefined"] | int | bytes | None = None,
        susp: typing.Literal["undefined"] | int | bytes | None = None,
        fileno: int | None = None,
        *,
        keep: bool | None = None,
    ) -> tuple[int, ...] | None:
        """Read and set the keys in memory, keeping them as the real method does."""
        given: tuple[typing.Literal["undefined"] | int | bytes | None, ...] = (intr, quit, start, stop, susp)
        with self._signal_keys_lock:
            if self._kept_while_stopped(given, keep):  # type: ignore[arg-type]
                given, keep = (None,) * 5, None
            if self.fail:
                raise OSError("the terminal is gone")
            if self.no_tty:
                if keep is not None:
                    self._keep_signal_keys(given, keep)  # type: ignore[arg-type]
                return None
            old = tuple(self.keys)
            for index, key in enumerate(given):
                if key is not None:
                    self.keys[index] = 0 if key == "undefined" else typing.cast("int", key)
            if keep is not None:
                self._keep_signal_keys(given, keep)  # type: ignore[arg-type]
            return old

    def _start(self, *args: typing.Any, **kwargs: typing.Any) -> None:
        """Save the keys and set the kept ones, as a raw screen does."""
        super()._start(*args, **kwargs)
        self._start_signal_keys()

    def _stop(self) -> None:
        """Put the saved keys back, as a raw screen does."""
        self._stop_signal_keys()
        super()._stop()


class MultiScreenSignalKeysTest(MultiScreenCase):
    """multi.Screen.tty_signal_keys() reaches every attached terminal, and keeps the keys for later ones."""

    def test_keys_reach_every_terminal_at_any_depth(self) -> None:
        """A read returns the keys of each started terminal, and a change reaches the nested ones too."""
        inner = multi.Screen()
        nested = KeysScreen()
        inner.attach(nested)
        screen = multi.Screen()
        first, stopped = KeysScreen(), KeysScreen()
        screen.attach(first)
        screen.attach(scripted(20, 5))
        screen.attach(inner)
        self.started(screen)
        screen.attach(stopped)
        stopped.stop()

        self.assertEqual({first: _DEFAULT_KEYS, nested: _DEFAULT_KEYS}, screen.tty_signal_keys())
        self.assertEqual({first: _DEFAULT_KEYS, nested: _DEFAULT_KEYS}, screen.tty_signal_keys("undefined"))
        self.assertEqual([[0, *_DEFAULT_KEYS[1:]]] * 2, [first.keys, nested.keys])
        # a call without keep leaves a stopped terminal as it is
        self.assertEqual(list(_DEFAULT_KEYS), stopped.keys)

    def test_kept_keys_reach_screens_attached_later(self) -> None:
        """Kept keys reach a screen attached later, also to a nested multi-screen, and are set again at each start."""
        inner = multi.Screen()
        screen = multi.Screen()
        screen.attach(inner)
        self.started(screen)
        screen.tty_signal_keys(*_OFF, keep=True)

        later, nested_later = KeysScreen(), KeysScreen()
        screen.attach(later)
        inner.attach(nested_later)
        self.assertEqual([[0] * 5] * 2, [later.keys, nested_later.keys])
        # its owner stops it and starts it again, as around handing it to another program
        later.stop()
        self.assertEqual(list(_DEFAULT_KEYS), later.keys)
        later.start()
        self.assertEqual([0] * 5, later.keys)

    def test_release_and_detach_give_the_keys_back(self) -> None:
        """keep=False with no keys gives each terminal its keys back, and so does a detach."""
        for how in ("release", "detach"):
            with self.subTest(how):
                inner = multi.Screen()
                nested = KeysScreen()
                inner.attach(nested)
                screen = multi.Screen()
                first = KeysScreen()
                screen.attach(first)
                screen.attach(inner)
                self.started(screen)
                screen.tty_signal_keys("undefined", keep=True)
                screen.tty_signal_keys(susp="undefined", keep=True)
                self.assertEqual([[0, 28, 17, 19, 0]] * 2, [first.keys, nested.keys])

                if how == "release":
                    screen.tty_signal_keys(keep=False)
                else:
                    screen.detach(first)
                    screen.detach(inner)
                self.assertEqual([list(_DEFAULT_KEYS)] * 2, [first.keys, nested.keys])
                # nothing stays kept for a start
                first.stop()
                first.start()
                self.assertEqual(list(_DEFAULT_KEYS), first.keys)

    def test_every_terminal_gets_the_call_before_a_failure(self) -> None:
        """Every terminal gets the call first; one failure is raised as it is, several as a group."""
        for failing, raised in ((1, OSError), (2, ExceptionGroup)):
            with self.subTest(failing=failing):
                screen = multi.Screen()
                good = KeysScreen()
                failing_screens = [KeysScreen() for _ in range(failing)]
                for each in (*failing_screens, good):
                    screen.attach(each)
                self.started(screen)
                for each in failing_screens:
                    each.fail = True

                with self.assertRaises(raised):
                    screen.tty_signal_keys("undefined")
                self.assertEqual(0, good.keys[0])
                # the terminals are back, for the stop at the cleanup
                for each in failing_screens:
                    each.fail = False


class SignalKeysReleaseTest(MultiScreenCase):
    """What the multi-screen and a Terminal widget give back, when they release the keys or fail."""

    def test_a_partial_release_keeps_the_other_keys_recorded(self) -> None:
        """keep=False with some keys releases those, and a later full release still releases the others."""
        screen = multi.Screen()
        terminal = KeysScreen()
        screen.attach(terminal)
        self.started(screen)
        screen.tty_signal_keys("undefined", susp="undefined", keep=True)

        screen.tty_signal_keys(intr=3, keep=False)
        screen.tty_signal_keys(keep=False)

        self.assertEqual(list(_DEFAULT_KEYS), terminal.keys)
        self.assertEqual((None,) * 5, terminal._kept_signal_keys)  # pylint: disable=protected-access

    def test_a_release_on_no_tty_releases_the_keep(self) -> None:
        """A terminal on no tty stops keeping the keys at a release, so a later start on a tty keeps none."""
        for how in ("release", "detach"):
            with self.subTest(how):
                screen = multi.Screen()
                terminal = KeysScreen()
                terminal.no_tty = True
                screen.attach(terminal)
                self.started(screen)
                screen.tty_signal_keys(*_OFF, keep=True)
                self.assertEqual(_OFF, terminal._kept_signal_keys)  # pylint: disable=protected-access

                if how == "release":
                    screen.tty_signal_keys(keep=False)
                else:
                    screen.detach(terminal)
                self.assertEqual((None,) * 5, terminal._kept_signal_keys)  # pylint: disable=protected-access

    def test_a_failed_read_still_releases_the_keep(self) -> None:
        """A release on a terminal whose tty cannot be read still stops keeping the keys and forgets the terminal."""
        screen = multi.Screen()
        terminal = KeysScreen()
        screen.attach(terminal)
        self.started(screen)
        screen.tty_signal_keys(*_OFF, keep=True)
        terminal.fail = True

        with self.assertRaises(OSError):
            screen.tty_signal_keys(keep=False)
        terminal.fail = False

        self.assertEqual((None,) * 5, terminal._kept_signal_keys)  # pylint: disable=protected-access
        self.assertEqual({}, screen._kept_through)  # pylint: disable=protected-access

    def test_a_failed_take_leaves_a_held_take(self) -> None:
        """A second widget's take that fails leaves the first widget's take, so a restart still turns the keys off."""
        terminal = KeysScreen()
        terminal.start()
        self.addCleanup(terminal.stop)
        first, second = self._widget(), self._widget()
        self.registry.take(first, terminal)
        self.addCleanup(self.registry.give_back, first)

        terminal.fail = True
        with self.assertRaises(OSError):
            self.registry.take(second, terminal)
        terminal.fail = False
        terminal.stop()
        terminal.start()

        self.assertEqual([0] * 5, terminal.keys)

    def test_a_detach_stops_the_screen_when_the_release_fails(self) -> None:
        """A screen whose keys cannot be given back is still stopped, and the release's failure is raised."""
        screen = multi.Screen()
        terminal = KeysScreen()
        screen.attach(terminal)
        self.started(screen)
        screen.tty_signal_keys(*_OFF, keep=True)

        with (
            mock.patch.object(terminal, "_release_kept_signal_keys", side_effect=OSError("release failed")),
            self.assertRaises(OSError),
        ):
            screen.detach(terminal)
        self.assertFalse(terminal.started)

    def test_an_attach_whose_kept_keys_fail_goes_to_screen_failed(self) -> None:
        """A screen whose kept keys cannot be set goes to screen_failed(), attached as the other failures are."""
        screen = Tolerant()
        screen.attach(KeysScreen())
        self.started(screen)
        screen.tty_signal_keys(*_OFF, keep=True)
        failing = KeysScreen()
        failing.fail = True

        screen.attach(failing)

        self.assertEqual([failing], [failed for failed, _exc in screen.failed])
        self.assertNotIn(failing, screen.screens)

    def test_a_keep_while_a_widget_has_the_keys_releases_to_the_keys_of_the_start(self) -> None:
        """A keep made while a Terminal widget has the keys gives back the keys of the start, not the widget's."""
        screen = multi.Screen()
        terminal = KeysScreen()
        screen.attach(terminal)
        self.started(screen)
        widget = self._widget()

        self.registry.take(widget, terminal)
        screen.tty_signal_keys(intr=3, keep=True)
        self.registry.give_back(widget)
        self.assertEqual([3, *_DEFAULT_KEYS[1:]], terminal.keys)
        screen.tty_signal_keys(keep=False)

        self.assertEqual(list(_DEFAULT_KEYS), terminal.keys)

    def test_a_release_while_a_widget_has_the_keys_leaves_them_off(self) -> None:
        """A release while a Terminal widget has the keys leaves them off; the widget gives back the start's keys."""
        screen = multi.Screen()
        terminal = KeysScreen()
        screen.attach(terminal)
        self.started(screen)
        screen.tty_signal_keys("undefined", keep=True)
        widget = self._widget()

        self.registry.take(widget, terminal)
        screen.tty_signal_keys(keep=False)
        self.assertEqual([0] * 5, terminal.keys)
        self.registry.give_back(widget)

        self.assertEqual(list(_DEFAULT_KEYS), terminal.keys)

    def test_keeps_between_two_widget_takes_stay(self) -> None:
        """A keep the application made between two widgets' takes stays after both give the keys back."""
        terminal = KeysScreen()
        terminal.start()
        self.addCleanup(terminal.stop)
        first, second = self._widget(), self._widget()

        self.registry.take(first, terminal)
        terminal.tty_signal_keys("undefined", keep=True)
        self.registry.take(second, terminal)
        self.registry.give_back(first)
        self.registry.give_back(second)

        self.assertEqual([0, *_DEFAULT_KEYS[1:]], terminal.keys)
        kept = terminal._kept_signal_keys  # pylint: disable=protected-access
        self.assertEqual(("undefined", None, None, None, None), kept)

    def _widget(self) -> urwid.Terminal:
        """Return a Terminal widget over a mock transport, which takes and gives back keys in the tests."""
        widget = urwid.Terminal(transport=mock.create_autospec(urwid.TerminalTransport, instance=True))
        self.addCleanup(widget.terminate)
        return widget

    @property
    def registry(self) -> typing.Any:
        """Return the Terminal widgets' registry of signal keys."""
        return urwid.vterm._session.SIGNAL_KEYS  # pylint: disable=protected-access

    def test_a_terminal_widget_giving_the_keys_back_leaves_the_application_s_keep(self) -> None:
        """Keys the application kept off while a Terminal widget had them stay off after the widget gives them back."""
        terminal = KeysScreen()
        terminal.start()
        self.addCleanup(terminal.stop)
        widget = self._widget()

        self.registry.take(widget, terminal)
        terminal.tty_signal_keys("undefined", keep=True)
        self.registry.give_back(widget)

        self.assertEqual([0, *_DEFAULT_KEYS[1:]], terminal.keys)
        kept = terminal._kept_signal_keys  # pylint: disable=protected-access
        self.assertEqual(("undefined", None, None, None, None), kept)
