# Urwid terminal emulation widget
#    Copyright (C) 2010  aszlig
#    Copyright (C) 2011  Ian Ward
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

"""The keys the terminal widget sends to a Windows pseudoconsole as console input records (win32-input-mode).

A record is ``CSI Vk ; Sc ; Uc ; Kd ; Cs ; Rc _``: the virtual key, the scan code, the character, 1 for a key press
and 0 for a release, the control key state, and the repeat count, which is 1 when left out.
The format is Microsoft's, from the Windows Terminal specification "Improved keyboard handling in Conpty".
"""

from __future__ import annotations

import enum
import types
import typing

from urwid.display.escape import CSI, KeyModifier
from urwid.vterm._keys import _split_key_modifiers


class ControlKeyState(enum.IntFlag):
    """The bits of ``dwControlKeyState`` in a Windows ``KEY_EVENT_RECORD`` that the records carry."""

    RIGHT_ALT_PRESSED = 0x0001
    LEFT_ALT_PRESSED = 0x0002
    RIGHT_CTRL_PRESSED = 0x0004
    LEFT_CTRL_PRESSED = 0x0008
    SHIFT_PRESSED = 0x0010
    # the key has the E0 prefix in scan code set 1: the cursor and editing keys, right Ctrl and Alt, and similar
    ENHANCED_KEY = 0x0100


class _Win32Key(typing.NamedTuple):
    """The fields a key's records carry whatever the modifiers are."""

    virtual_key: int
    scan_code: int
    #: the character of the key without modifiers, 0 for none
    char: int = 0
    #: the control key state the key adds: the enhanced-key bit, and the key's own bit for a modifier key
    state: ControlKeyState = ControlKeyState(0)


_ENHANCED: typing.Final = ControlKeyState.ENHANCED_KEY

#: the keys that are sent as records whatever their modifiers, by urwid name: virtual key from Microsoft's
#: "Virtual-Key Codes", scan code set 1 without its E0 prefix, which the enhanced-key bit stands for
_NAMED_KEYS: typing.Final[types.MappingProxyType[str, _Win32Key]] = types.MappingProxyType(
    {
        "enter": _Win32Key(0x0D, 0x1C, 0x0D),
        "tab": _Win32Key(0x09, 0x0F, 0x09),
        "backspace": _Win32Key(0x08, 0x0E, 0x08),
        "esc": _Win32Key(0x1B, 0x01, 0x1B),
        "up": _Win32Key(0x26, 0x48, state=_ENHANCED),
        "down": _Win32Key(0x28, 0x50, state=_ENHANCED),
        "left": _Win32Key(0x25, 0x4B, state=_ENHANCED),
        "right": _Win32Key(0x27, 0x4D, state=_ENHANCED),
        "home": _Win32Key(0x24, 0x47, state=_ENHANCED),
        "end": _Win32Key(0x23, 0x4F, state=_ENHANCED),
        "page up": _Win32Key(0x21, 0x49, state=_ENHANCED),
        "page down": _Win32Key(0x22, 0x51, state=_ENHANCED),
        "insert": _Win32Key(0x2D, 0x52, state=_ENHANCED),
        "delete": _Win32Key(0x2E, 0x53, state=_ENHANCED),
        # F1 to F10 are scan codes 0x3B to 0x44, F11 and F12 0x57 and 0x58, F13 to F23 0x64 to 0x6E, and F24 0x76
        **{
            f"f{number:d}": _Win32Key(0x6F + number, scan_code)
            for number, scan_code in enumerate(
                (*range(0x3B, 0x45), 0x57, 0x58, *range(0x64, 0x6F), 0x76),
                start=1,
            )
        },
        "caps lock": _Win32Key(0x14, 0x3A),
        "num lock": _Win32Key(0x90, 0x45, state=_ENHANCED),
        "scroll lock": _Win32Key(0x91, 0x46),
        "print screen": _Win32Key(0x2C, 0x37, state=_ENHANCED),
        "pause": _Win32Key(0x13, 0x45),
        "menu": _Win32Key(0x5D, 0x5D, state=_ENHANCED),
        "media track next": _Win32Key(0xB0, 0x19, state=_ENHANCED),
        "media track previous": _Win32Key(0xB1, 0x10, state=_ENHANCED),
        "media stop": _Win32Key(0xB2, 0x24, state=_ENHANCED),
        "media play pause": _Win32Key(0xB3, 0x22, state=_ENHANCED),
        "mute volume": _Win32Key(0xAD, 0x20, state=_ENHANCED),
        "lower volume": _Win32Key(0xAE, 0x2E, state=_ENHANCED),
        "raise volume": _Win32Key(0xAF, 0x30, state=_ENHANCED),
        # a console reports the modifier keys by the virtual keys that do not tell left from right
        "left shift": _Win32Key(0x10, 0x2A, state=ControlKeyState.SHIFT_PRESSED),
        "right shift": _Win32Key(0x10, 0x36, state=ControlKeyState.SHIFT_PRESSED),
        "left ctrl": _Win32Key(0x11, 0x1D, state=ControlKeyState.LEFT_CTRL_PRESSED),
        "right ctrl": _Win32Key(0x11, 0x1D, state=ControlKeyState.RIGHT_CTRL_PRESSED | _ENHANCED),
        "left alt": _Win32Key(0x12, 0x38, state=ControlKeyState.LEFT_ALT_PRESSED),
        "right alt": _Win32Key(0x12, 0x38, state=ControlKeyState.RIGHT_ALT_PRESSED | _ENHANCED),
    }
)

#: the keys that type text, sent as records only with modifiers the legacy keys cannot carry, by urwid name in lower
#: case: the letters and digits, whose virtual key is their ASCII code on every keyboard layout, with the scan code of
#: their place on the US layout, and Space
_TEXT_KEYS: typing.Final[types.MappingProxyType[str, _Win32Key]] = types.MappingProxyType(
    {
        **{
            letter: _Win32Key(ord(letter.upper()), scan_code, ord(letter))
            for row, first in (("qwertyuiop", 0x10), ("asdfghjkl", 0x1E), ("zxcvbnm", 0x2C))
            for scan_code, letter in enumerate(row, start=first)
        },
        **{
            digit: _Win32Key(ord(digit), scan_code, ord(digit)) for scan_code, digit in enumerate("1234567890", start=2)
        },
        " ": _Win32Key(0x20, 0x39, 0x20),
    }
)

#: the character a named key gives with ctrl where it differs from the one without, as the US layout gives it: Enter
#: gives LF, Backspace DEL, and Tab none; with shift and ctrl together no named key gives a character
_CTRL_CHARS: typing.Final = types.MappingProxyType({"enter": 0x0A, "backspace": 0x7F, "tab": 0})
#: the character a digit gives with shift and ctrl on the US layout: 6 gives RS, the others none
_SHIFT_CTRL_DIGIT_CHARS: typing.Final = types.MappingProxyType({"6": 0x1E})

_CTRL_KEYS_PRESSED: typing.Final = ControlKeyState.LEFT_CTRL_PRESSED | ControlKeyState.RIGHT_CTRL_PRESSED
_ALT_KEYS_PRESSED: typing.Final = ControlKeyState.LEFT_ALT_PRESSED | ControlKeyState.RIGHT_ALT_PRESSED
#: the control key state of each modifier urwid names, and the bits of the keys that give that modifier; Ctrl and Alt
#: are the left ones, as on a keyboard without the right ones, unless the key itself is the right one
_MODIFIER_STATES: typing.Final = (
    (KeyModifier.SHIFT, ControlKeyState.SHIFT_PRESSED, ControlKeyState.SHIFT_PRESSED),
    (KeyModifier.CTRL, ControlKeyState.LEFT_CTRL_PRESSED, _CTRL_KEYS_PRESSED),
    (KeyModifier.ALT, ControlKeyState.LEFT_ALT_PRESSED, _ALT_KEYS_PRESSED),
)
#: the modifiers a record can carry
_RECORD_MODIFIERS: typing.Final = KeyModifier.SHIFT | KeyModifier.CTRL | KeyModifier.ALT


def _win32_key_records(key: str, legacy: str | None) -> str | None:
    """Return what the child receives for *key* while the pseudoconsole has win32-input-mode set.

    A named key is sent as a key press record and a key release record, whatever its modifiers.
    A letter, a digit or Space is sent as such a pair only with modifiers *legacy* has no form for, such as
    ``'ctrl 1'`` or ``'shift ctrl a'``.
    Every other key, and a key with ``super`` or ``hyper``, which a record has no bit for, is sent as *legacy*:
    the pseudoconsole reads plain text and control characters in this mode too.

    :param key: the urwid key name.
    :param legacy: what the child receives for *key* as a legacy key, ``None`` for nothing.
    """
    name, modifiers = _split_key_modifiers(key)
    if modifiers & ~_RECORD_MODIFIERS:
        return legacy

    if name in _NAMED_KEYS:
        row = _NAMED_KEYS[name]
        if modifiers & KeyModifier.CTRL and modifiers & KeyModifier.SHIFT:
            char = 0
        elif modifiers & KeyModifier.CTRL:
            char = _CTRL_CHARS.get(name, row.char)
        else:
            char = row.char
    elif legacy is None and modifiers and name.isascii() and name.lower() in _TEXT_KEYS:
        row = _TEXT_KEYS[name.lower()]
        if name.isupper():
            modifiers |= KeyModifier.SHIFT
        if modifiers & KeyModifier.CTRL and name.isalpha():
            # ctrl with a letter gives its C0 control character
            char = row.virtual_key - 0x40
        elif modifiers & KeyModifier.CTRL and modifiers & KeyModifier.SHIFT:
            char = _SHIFT_CTRL_DIGIT_CHARS.get(name, 0)
        elif modifiers & KeyModifier.CTRL:
            # ctrl with a digit or Space gives none
            char = 0
        elif modifiers & KeyModifier.SHIFT and name.isdigit():
            # shift with a digit types a symbol that depends on the keyboard layout
            char = 0
        elif modifiers & KeyModifier.SHIFT:
            char = ord(name.upper())
        else:
            char = row.char
    else:
        return legacy

    state = row.state
    for modifier, bit, key_bits in _MODIFIER_STATES:
        # the right Ctrl or Alt key gives its modifier with its own bit, not the left key's
        if modifiers & modifier and not row.state & key_bits:
            state |= bit
    # a modifier key's own bit is set while it is down, so its release clears it
    released_state = state & ~(row.state & ~_ENHANCED)
    fields = f"{row.virtual_key:d};{row.scan_code:d};{char:d}"
    return f"{CSI}{fields};1;{state:d}_{CSI}{fields};0;{released_state:d}_"
