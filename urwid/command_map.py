# Urwid CommandMap class
#    Copyright (C) 2004-2011  Ian Ward
#
#    This library is free software; you can redistribute it and/or
#    modify it under the terms of the GNU Lesser General Public
#    License as published by the Free Software Foundation; either
#    version 2.1 of the License, or (at your option) any later version.
#
#    This library is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
#    Lesser General Public License for more details.
#
#    You should have received a copy of the GNU Lesser General Public
#    License along with this library; if not, write to the Free Software
#    Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
#
# Urwid web site: https://urwid.org/

"""Mapping of keystrokes to the abstract commands that widgets act on."""

from __future__ import annotations

import enum
import re
import types
import typing
from collections.abc import MutableMapping

from urwid.display.escape import _KEY_MODIFIER_PREFIXES

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping
    from typing import Self


class Command(enum.StrEnum):
    """Abstract commands that a :class:`CommandMap` maps keystrokes to."""

    REDRAW_SCREEN = "redraw screen"
    UP = "cursor up"
    DOWN = "cursor down"
    LEFT = "cursor left"
    RIGHT = "cursor right"
    PAGE_UP = "cursor page up"
    PAGE_DOWN = "cursor page down"
    MAX_LEFT = "cursor max left"
    MAX_RIGHT = "cursor max right"
    ACTIVATE = "activate"
    MENU = "menu"
    SELECT_NEXT = "next selectable"
    SELECT_PREVIOUS = "prev selectable"
    WORD_LEFT = "cursor word left"
    WORD_RIGHT = "cursor word right"
    DELETE_WORD_LEFT = "delete word left"
    DELETE_WORD_RIGHT = "delete word right"
    DELETE_TO_LINE_START = "delete to start of line"
    DELETE_TO_LINE_END = "delete to end of line"
    LINE_START = "cursor line start"
    LINE_END = "cursor line end"
    DELETE_SPACE_WORD_LEFT = "delete space word left"
    DELETE_RIGHT = "delete char right"
    UNDO = "undo"
    REDO = "redo"
    YANK = "yank"
    COMPLETE_NEXT = "complete next"
    COMPLETE_PREVIOUS = "complete previous"
    TOGGLE_OVERWRITE = "toggle overwrite"
    NEXT_TAB = "next tab"
    PREVIOUS_TAB = "previous tab"


REDRAW_SCREEN: typing.Literal[Command.REDRAW_SCREEN] = Command.REDRAW_SCREEN
CURSOR_UP: typing.Literal[Command.UP] = Command.UP
CURSOR_DOWN: typing.Literal[Command.DOWN] = Command.DOWN
CURSOR_LEFT: typing.Literal[Command.LEFT] = Command.LEFT
CURSOR_RIGHT: typing.Literal[Command.RIGHT] = Command.RIGHT
CURSOR_PAGE_UP: typing.Literal[Command.PAGE_UP] = Command.PAGE_UP
CURSOR_PAGE_DOWN: typing.Literal[Command.PAGE_DOWN] = Command.PAGE_DOWN
CURSOR_MAX_LEFT: typing.Literal[Command.MAX_LEFT] = Command.MAX_LEFT
CURSOR_MAX_RIGHT: typing.Literal[Command.MAX_RIGHT] = Command.MAX_RIGHT
ACTIVATE: typing.Literal[Command.ACTIVATE] = Command.ACTIVATE


class CommandMap(MutableMapping[str, str | Command | None]):
    """
    dict-like object for looking up commands from keystrokes.

    Default values:

    :kbd:`tab`, :kbd:`ctrl n`
        ``'next selectable'``
    :kbd:`shift tab`, :kbd:`ctrl p`
        ``'prev selectable'``
    :kbd:`ctrl l`
        ``'redraw screen'``
    :kbd:`esc`
        ``'menu'``
    :kbd:`up`, :kbd:`down`, :kbd:`left`, :kbd:`right`
        ``'cursor up'``, ``'cursor down'``, ``'cursor left'``, ``'cursor right'``
    :kbd:`page up`, :kbd:`page down`
        ``'cursor page up'``, ``'cursor page down'``
    :kbd:`home`, :kbd:`end`
        ``'cursor max left'``, ``'cursor max right'``
    :kbd:`space`, :kbd:`enter`
        ``'activate'``

    Only containers created with ``select_navigation=True`` handle ``'next selectable'`` and
    ``'prev selectable'``, see :ref:`select-navigation`.

    :class:`Edit` also handles these readline-style commands, which no key is mapped to by default:
    ``'cursor word left'``, ``'cursor word right'``, ``'cursor line start'``, ``'cursor line end'``,
    ``'delete word left'``, ``'delete word right'``, ``'delete space word left'``, ``'delete char right'``,
    ``'delete to start of line'`` and ``'delete to end of line'``.
    A word is a run of letters, digits and underscores, and a line ends at a newline.
    :meth:`bind_readline` maps the usual readline keys to them.
    An :class:`Edit` with an undo history handles ``'undo'`` and ``'redo'``, see :attr:`Edit.undo_limit`.
    An :class:`Edit` with a kill buffer handles ``'yank'``, see :attr:`Edit.kill_buffer`.
    An :class:`Edit` with a text completer handles ``'complete next'`` and ``'complete previous'``, which no key is
    mapped to by default either; see :attr:`Edit.text_completer`.
    :class:`Edit` handles ``'toggle overwrite'``, which no key is mapped to by default, see :attr:`Edit.overwrite`;
    an application binds :kbd:`insert` to it.
    :class:`Tabs` handles ``'next tab'`` and ``'previous tab'``, and no key is mapped to them by default.

    * ``'delete word left'`` stops at punctuation, as readline's ``backward-kill-word`` (:kbd:`meta backspace`) does,
      except that an underscore is part of a word here.
    * ``'delete space word left'`` deletes back to the previous whitespace, as bash's :kbd:`ctrl w`
      (``unix-word-rubout``) does.
    * ``'cursor line start'``, ``'cursor line end'``, ``'delete to start of line'`` and ``'delete to end of line'``
      work on lines that end at a newline.
      ``'cursor max left'`` and ``'cursor max right'`` move to the edge of the screen row instead,
      so on a wrapped line they stop earlier.
    * ``'delete char right'`` deletes the character under the cursor, as :kbd:`delete` does.

    >>> cm = CommandMap()
    >>> cm.bind(Command.WORD_LEFT, "meta b")
    >>> cm.bind(Command.DELETE_TO_LINE_START, "ctrl u")
    >>> cm.bind(Command.COMPLETE_NEXT, "ctrl f")
    >>> cm.bind(Command.NEXT_TAB, "meta right")
    """

    def __iter__(self) -> Iterator[str]:
        """Iterate over the keystrokes currently mapped to a command."""
        return iter(self._command)

    def __len__(self) -> int:
        """Return the number of keystrokes currently mapped to a command."""
        return len(self._command)

    _command_defaults: typing.ClassVar[dict[str, str | Command]] = {
        "tab": Command.SELECT_NEXT,
        "ctrl n": Command.SELECT_NEXT,
        "shift tab": Command.SELECT_PREVIOUS,
        "ctrl p": Command.SELECT_PREVIOUS,
        "ctrl l": Command.REDRAW_SCREEN,
        "esc": Command.MENU,
        "up": Command.UP,
        "down": Command.DOWN,
        "left": Command.LEFT,
        "right": Command.RIGHT,
        "page up": Command.PAGE_UP,
        "page down": Command.PAGE_DOWN,
        "home": Command.MAX_LEFT,
        "end": Command.MAX_RIGHT,
        " ": Command.ACTIVATE,
        "enter": Command.ACTIVATE,
    }

    def __init__(self) -> None:
        """Initialize the command map with the class's default key-to-command bindings."""
        self._command = self._command_defaults.copy()
        # the text given for each command, untranslated, in the order the descriptions were first given
        self._descriptions: dict[str | Command, str] = {}

    def restore_defaults(self) -> None:
        """Reset the command map to the class's default key-to-command bindings.

        The descriptions are kept.
        """
        self._command = self._command_defaults.copy()

    def __getitem__(self, key: str) -> str | Command | None:
        """Return the command mapped to `key`, or None if unmapped."""
        return self._command.get(key, None)

    def __setitem__(self, key: str, command: str | Command | None) -> None:
        """Set command in the command map.

        :param key: keystroke
        :param command: command alias. If the alias is `None`, the command is removed from the map.
        """
        if command is None:
            if key in self._command:
                del self._command[key]
            return
        self._command[key] = command

    def __delitem__(self, key: str) -> None:
        """Remove the command mapping for `key`."""
        del self._command[key]

    def bind(self, command: str | Command, *keys: str, description: str | None = None) -> None:
        """Bind ``keys`` to ``command``, refusing a key that is already bound to a different command.

        A key already bound to ``command`` is accepted.
        Item assignment (``command_map[key] = command``) remains the way to rebind a key on purpose.
        A ``description`` is stored as :meth:`describe` stores it; ``None`` leaves the current one.

        >>> cm = CommandMap()
        >>> cm.bind("quit", "q", "ctrl c")
        >>> cm.bind("quit", "ctrl l")
        Traceback (most recent call last):
        ...
        ValueError: Key 'ctrl l' is already bound to 'redraw screen', cannot also bind it to 'quit'

        :param command: the command to bind.
        :param keys: keystrokes to bind to ``command``, added to those it already has.
        :param description: the text a help view shows for ``command``.
        :raises ValueError: a key in ``keys`` is already bound to a different command;
            the command map is left unchanged, its descriptions included.
        """
        for key in keys:
            bound = self._command.get(key)
            if bound is not None and bound != command:
                raise ValueError(
                    f"Key {key!r} is already bound to {str(bound)!r}, cannot also bind it to {str(command)!r}"
                )
        for key in keys:
            self._command[key] = command
        if description is not None:
            self.describe(command, description)

    def describe(self, command: str | Command, description: str | None) -> None:
        """Set the text a help view shows for ``command``, or remove it with ``None``.

        The text is stored as given and returned unchanged by :meth:`description` and :meth:`help_rows`.
        urwid never translates, joins, compares or sorts it,
        so it can be a gettext message id that the application translates when the help is drawn,
        or a key into a translation table of the application's own.
        See :ref:`command-descriptions`.

        >>> cm = CommandMap()
        >>> cm.describe("activate", "Press the button in focus")
        >>> cm.description("activate")
        'Press the button in focus'
        >>> cm.describe("activate", None)
        >>> cm.description("activate") is None
        True

        :param command: the command to describe, as a string or as a :class:`Command`.
        :param description: the text, or ``None`` to remove the description.
        """
        if description is None:
            self._descriptions.pop(command, None)
        else:
            self._descriptions[command] = description

    def description(self, command: str | Command) -> str | None:
        """Return the text given for ``command`` by :meth:`describe` or :meth:`bind`, or ``None``."""
        return self._descriptions.get(command)

    def help_rows(self) -> list[tuple[str | Command, tuple[str, ...], str]]:
        """Return a row for each described command that has a key bound to it.

        Each row is ``(command, keys, description)``:

        - ``command`` is the command as it was first described, so the application can leave out rows
          that do not apply where the help is shown.
        - ``keys`` is :meth:`keys_for` of the command, unchanged; :func:`key_label` turns a key into its label.
        - ``description`` is the text as it was given.

        The rows come in the order the descriptions were first given.
        A described command with no key bound is left out, so a help view built from the rows shows the keys bound now.

        >>> cm = CommandMap()
        >>> cm.bind("quit", "q", "ctrl q", description="Leave the program")
        >>> cm.describe("undo", "Undo the last change")
        >>> cm.help_rows()
        [('quit', ('q', 'ctrl q'), 'Leave the program')]

        :returns: one ``(command, keys, description)`` row per described command with at least one key.
        """
        rows = []
        for command, description in self._descriptions.items():
            if keys := self.keys_for(command):
                rows.append((command, keys, description))
        return rows

    def bind_readline(self) -> None:
        """Bind the readline editing keys to the commands :class:`Edit` handles.

        ======================================  ==================================================
        keys                                    commands
        ======================================  ==================================================
        :kbd:`ctrl a`, :kbd:`ctrl e`            ``'cursor line start'``, ``'cursor line end'``
        :kbd:`meta b`, :kbd:`meta f`            ``'cursor word left'``, ``'cursor word right'``
        :kbd:`meta backspace`, :kbd:`meta d`    ``'delete word left'``, ``'delete word right'``
        :kbd:`ctrl u`, :kbd:`ctrl k`            ``'delete to start of line'``, ``'delete to end of line'``
        :kbd:`ctrl w`                           ``'delete space word left'``
        :kbd:`ctrl d`                           ``'delete char right'``
        :kbd:`ctrl _`                           ``'undo'``
        :kbd:`ctrl y`                           ``'yank'``
        ======================================  ==================================================

        No other widget handles these commands, so the keys reach the containers above an :class:`Edit` unchanged,
        and the shared command map can take them.

        >>> cm = CommandMap()
        >>> cm.bind_readline()
        >>> cm["ctrl a"]
        <Command.LINE_START: 'cursor line start'>
        >>> cm["ctrl k"] = "kill"
        >>> cm.bind_readline()
        Traceback (most recent call last):
        ...
        ValueError: Key 'ctrl k' is already bound to 'kill', cannot also bind it to 'delete to end of line'

        :raises ValueError: one of the keys is already bound to a different command; the command map is left
            unchanged.
        """
        staged = self.copy()
        staged.bind(Command.LINE_START, "ctrl a")
        staged.bind(Command.LINE_END, "ctrl e")
        staged.bind(Command.WORD_LEFT, "meta b")
        staged.bind(Command.WORD_RIGHT, "meta f")
        staged.bind(Command.DELETE_WORD_LEFT, "meta backspace")
        staged.bind(Command.DELETE_WORD_RIGHT, "meta d")
        staged.bind(Command.DELETE_TO_LINE_START, "ctrl u")
        staged.bind(Command.DELETE_TO_LINE_END, "ctrl k")
        staged.bind(Command.DELETE_SPACE_WORD_LEFT, "ctrl w")
        staged.bind(Command.DELETE_RIGHT, "ctrl d")
        staged.bind(Command.UNDO, "ctrl _")
        staged.bind(Command.YANK, "ctrl y")
        self._command = staged._command  # pylint: disable=protected-access

    def keys_for(self, command: str | Command) -> tuple[str, ...]:
        """Return the keys bound to ``command``.

        The keys come in the order the map iterates them, which is the order they were first bound.
        A key rebound with item assignment keeps its place.
        A key removed and bound again moves to the end.
        A help screen or a footer can show these keys instead of restating the bindings by hand.

        >>> cm = CommandMap()
        >>> cm.keys_for("activate")
        (' ', 'enter')
        >>> cm.bind("quit", "q", "ctrl c")
        >>> cm.keys_for("quit")
        ('q', 'ctrl c')
        >>> cm.keys_for("undo")
        ()

        :param command: the command to look up, as a string or as a :class:`Command`.
        :returns: the keys bound to ``command``, or an empty tuple when no key is bound to it.
        """
        return tuple(key for key, bound in self._command.items() if bound == command)

    def clear_command(self, command: str | Command) -> None:
        """Remove every keystroke currently mapped to ``command``.

        Its description is kept, and :meth:`help_rows` leaves the command out until a key is bound to it again.
        """
        dk = [k for k, v in self._command.items() if v == command]
        for k in dk:
            del self._command[k]

    def copy(self) -> Self:
        """Return a new copy of this CommandMap, likely so we can modify it separate from a shared one.

        The copy has its own bindings and descriptions.
        """
        c = self.__class__()
        c._command = dict(self._command)  # pylint: disable=protected-access
        c._descriptions = dict(self._descriptions)  # pylint: disable=protected-access
        return c


command_map = CommandMap()  # shared command mappings

#: the English label of each modifier and named key, by urwid's key name; ``meta`` is labelled as the PC's Alt key
KEY_LABELS: typing.Final[Mapping[str, str]] = types.MappingProxyType(
    {
        "shift": "Shift",
        "meta": "Alt",
        "ctrl": "Ctrl",
        "super": "Super",
        "hyper": "Hyper",
        " ": "Space",
        "backspace": "Backspace",
        "tab": "Tab",
        "enter": "Enter",
        "esc": "Esc",
        "insert": "Insert",
        "delete": "Delete",
        "home": "Home",
        "end": "End",
        "page up": "Page Up",
        "page down": "Page Down",
        "up": "Up",
        "down": "Down",
        "left": "Left",
        "right": "Right",
        "caps lock": "Caps Lock",
        "scroll lock": "Scroll Lock",
        "num lock": "Num Lock",
        "print screen": "Print Screen",
        "pause": "Pause",
        "menu": "Menu",
        "media play": "Play",
        "media pause": "Pause Media",
        "media play pause": "Play/Pause",
        "media stop": "Stop",
        "media fast forward": "Fast Forward",
        "media rewind": "Rewind",
        "media track next": "Next Track",
        "media track previous": "Previous Track",
        "media record": "Record",
        "media reverse": "Reverse",
        "lower volume": "Volume Down",
        "raise volume": "Volume Up",
        "mute volume": "Mute",
        "left shift": "Left Shift",
        "left ctrl": "Left Ctrl",
        "left alt": "Left Alt",
        "left super": "Left Super",
        "left hyper": "Left Hyper",
        "left meta": "Left Meta",
        "right shift": "Right Shift",
        "right ctrl": "Right Ctrl",
        "right alt": "Right Alt",
        "right super": "Right Super",
        "right hyper": "Right Hyper",
        "right meta": "Right Meta",
        "iso level3 shift": "AltGr",
        "iso level5 shift": "Level 5 Shift",
    }
)

_FUNCTION_KEY: typing.Final = re.compile(r"f[1-9][0-9]?")


def key_label(key: str, *, translate: Callable[[str], str] | None = None, joiner: str = "+") -> str:
    """Return the label a person reads for urwid's key name ``key``.

    The modifiers come first, in the order urwid names them, then the key itself:

    - a modifier or a named key takes its label from :data:`KEY_LABELS`, passed through ``translate``;
    - a function key is shown in upper case;
    - a lower-case letter after a modifier is shown in upper case, unless its upper case is more than one letter;
    - an upper-case letter after a modifier other than Shift gets the Shift label;
    - any other single character is shown as it is, so ``n`` and ``N`` stay two keys;
    - a name urwid has no label for is shown as it is.

    >>> key_label("ctrl a")
    'Ctrl+A'
    >>> key_label("meta backspace")
    'Alt+Backspace'
    >>> key_label("shift page up", joiner="-")
    'Shift-Page Up'
    >>> key_label("N")
    'N'
    >>> key_label("ctrl a", translate={"Ctrl": "Strg"}.get)
    'Strg+A'

    :param key: a key name as urwid reports it, such as ``'ctrl a'`` or an item of :meth:`CommandMap.keys_for`.
    :param translate: called with each English label from :data:`KEY_LABELS` and returns the text to show.
        It is called every time, so a translation function that follows the current language gives labels in it.
    :param joiner: the text between a modifier and what follows it.
    :returns: the label, with ``joiner`` between its parts.
    """

    def label(name: str) -> str:
        english = KEY_LABELS[name]
        return english if translate is None else translate(english)

    modifiers: list[str] = []
    base = key
    for prefix, _modifier in _KEY_MODIFIER_PREFIXES:
        if base.startswith(prefix) and len(base) > len(prefix):
            modifiers.append(prefix[:-1])
            base = base[len(prefix) :]
    if base in KEY_LABELS:
        shown = label(base)
    elif _FUNCTION_KEY.fullmatch(base) or (modifiers and len(base) == 1 and base.islower() and len(base.upper()) == 1):
        shown = base.upper()
    elif modifiers and len(base) == 1 and base.isupper():
        if "shift" not in modifiers:
            modifiers.insert(0, "shift")
        shown = base
    else:
        shown = base
    return joiner.join([*(label(modifier) for modifier in modifiers), shown])
