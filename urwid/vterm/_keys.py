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

"""The bytes the terminal widget sends to the child for a key, as xterm or the Linux console sends them."""

from __future__ import annotations

import types
import typing

from urwid.canvas.term import ESC
from urwid.display.escape import (
    _C1_CONTROLS,
    _CSI_LETTER_KEYS,
    _CSI_TILDE_KEYS,
    _CSI_U_KEYS,
    _KEY_MODIFIER_PREFIXES,
    _MODIFY_OTHER_KEYS_NUMBER,
    _TILDE_KEY_NUMBERS,
    CSI,
    KeyModifier,
    KittyKeyboardFlag,
)

KEY_TRANSLATIONS = {
    "enter": "\r",
    "backspace": chr(127),
    "tab": "\t",
    "esc": ESC,
    **{key: f"{CSI}{final:c}" for final, key in _CSI_LETTER_KEYS.items() if key in {"up", "down", "right", "left"}},
    **{
        key: f"{CSI}{_TILDE_KEY_NUMBERS[key]:d}~" for key in ("home", "insert", "delete", "end", "page up", "page down")
    },
    "begin paste": f"{CSI}200~",
    "end paste": f"{CSI}201~",
    # F1 to F5 as the linux terminal type the child is given sends them
    **{f"f{number:d}": f"{CSI}[{letter}" for number, letter in enumerate("ABCDE", start=1)},
    **{f"f{number:d}": f"{CSI}{_TILDE_KEY_NUMBERS[f'f{number:d}']:d}~" for number in range(6, 21)},
    "shift tab": f"{ESC}\t",  # kcbt of the linux terminal type the child is given
}

#: the legacy key that a key name only the keyboard protocols report (see ``extended_keys`` of the raw display)
#: collapses to in a legacy terminal, as the kitty keyboard protocol's legacy encoding sends it: Enter and Esc lose
#: shift and ctrl, Tab and Backspace lose shift, ctrl Backspace is ctrl H, and ctrl maps Space, "/", "?" and "~" to
#: NUL, US, DEL and RS. The digits are left out, because urwid names the keypad keys with them, and ctrl with the
#: keypad's middle key is "ctrl 5" too.
_LEGACY_KEYS: typing.Final = {
    "shift enter": "enter",
    "ctrl enter": "enter",
    "shift ctrl enter": "enter",
    "ctrl tab": "tab",
    "shift ctrl tab": "shift tab",
    "shift backspace": "backspace",
    "ctrl backspace": "ctrl h",
    "shift ctrl backspace": "ctrl h",
    "shift esc": "esc",
    "ctrl esc": "esc",
    "shift ctrl esc": "esc",
    "ctrl  ": "ctrl @",
    "ctrl /": "ctrl _",
    # without the shifted key in the report, as from a terminal that does not report alternate keys
    "shift ctrl /": "ctrl _",
    "ctrl ?": "backspace",
    "ctrl ~": "ctrl ^",
}

KEY_TRANSLATIONS_DECCKM = {
    "up": f"{ESC}OA",
    "down": f"{ESC}OB",
    "right": f"{ESC}OC",
    "left": f"{ESC}OD",
    "f1": f"{ESC}OP",
    "f2": f"{ESC}OQ",
    "f3": f"{ESC}OR",
    "f4": f"{ESC}OS",
    "f5": f"{CSI}{_TILDE_KEY_NUMBERS['f5']:d}~",
}

#: the flags whose key reports differ from the legacy keys; event types and alternate keys alone change no key press
_KITTY_KEYBOARD_REPORTING_FLAGS: typing.Final = KittyKeyboardFlag.DISAMBIGUATE | KittyKeyboardFlag.ALL_KEYS
#: the keypad keys' codes in a CSI u report, from 0 to the middle key; urwid names these keys as the main keys
_KITTY_KEYPAD_CODES: typing.Final = range(57399, 57428)
#: the CSI u codes of Caps Lock, Scroll Lock, Num Lock and the modifier keys, which are reported only with all keys as
#: escape codes
_KITTY_MODIFIER_KEY_CODES: typing.Final = frozenset((*range(57358, 57361), *range(57441, 57455)))
#: the C1 control character of each key name the input decoder gives it, which the child receives
_C1_KEYS: typing.Final = {f"<{code:d}>": chr(code) for code in _C1_CONTROLS}
#: the key of each CSI 1 ; modifiers letter report, by urwid name; "5" is left out, since it is also the digit key
_KITTY_LETTER_KEYS: typing.Final = {name: chr(final) for final, name in _CSI_LETTER_KEYS.items() if name != "5"}
#: the key of each CSI number ~ report, by urwid name: the editing keys, F3 and F5 to F12; F13 and above are CSI u keys
_KITTY_TILDE_KEYS: typing.Final = {
    name: number for number, name in _CSI_TILDE_KEYS.items() if number <= 24 and name not in _KITTY_LETTER_KEYS
}
#: the final byte of each key xterm sends as CSI or SS3 and a letter: the cursor keys, Home, End and F1 to F4; F3 is
#: one too, where a report to urwid leaves it out
_XTERM_LETTER_KEYS: typing.Final = types.MappingProxyType(_KITTY_LETTER_KEYS | {"f3": "R"})
#: the keys xterm sends as SS3 and a letter without modifiers whatever cursor key mode (DECCKM) is: F1 to F4
_XTERM_SS3_KEYS: typing.Final = frozenset(("f1", "f2", "f3", "f4"))
#: the number of each key xterm sends as CSI number ~: the editing keys and F5 to F12
_XTERM_TILDE_KEYS: typing.Final = types.MappingProxyType(
    {
        key: _TILDE_KEY_NUMBERS[key]
        for key in ("insert", "delete", "page up", "page down", *(f"f{number:d}" for number in range(5, 13)))
    }
)
#: F13 to F24, which xterm-256color describes as F1 to F12 with shift, by the key xterm sends them as
_XTERM_SHIFTED_F_KEYS: typing.Final = types.MappingProxyType(
    {f"f{number + 12:d}": f"f{number:d}" for number in range(1, 13)}
)
#: the modifiers xterm reports in a cursor, editing or function key
_XTERM_KEY_MODIFIERS: typing.Final = KeyModifier.SHIFT | KeyModifier.ALT | KeyModifier.CTRL

#: the code of each named key in a modifyOtherKeys report; Backspace is 8 with ctrl, as in xterm
_MODIFY_OTHER_KEYS_CODES: typing.Final = types.MappingProxyType({"enter": 13, "tab": 9, "backspace": 127, "esc": 27})
#: the modified keys xterm sends in their legacy form at every modifyOtherKeys level
_MODIFY_OTHER_KEYS_LEGACY: typing.Final = frozenset(("shift tab", "ctrl backspace"))
#: the keys modifyOtherKeys level 1 reports although they have a legacy form, which loses the modifier
_MODIFY_OTHER_KEYS_LEVEL_1: typing.Final = frozenset(("shift enter", "ctrl enter", "shift ctrl enter", "ctrl tab"))

#: the code of each key a CSI u report names by a code that is not its text, by urwid name; Backspace is 127
_KITTY_CSI_U_KEYS: typing.Final = {
    name: code for code, name in _CSI_U_KEYS.items() if code != 8 and code not in _KITTY_KEYPAD_CODES
}
#: the keys the kitty keyboard protocol sends as legacy keys without modifiers, unless all keys are escape codes
_KITTY_LEGACY_KEYS: typing.Final = frozenset(("enter", "tab", "backspace"))


def _split_key_modifiers(key: str) -> tuple[str, int]:
    """Return the key name *key* without its modifier prefixes, and the modifier bits a terminal reports for them.

    urwid's "meta" is the modifier a terminal sends Alt as, so it gives the ALT bit alone.
    """
    name = key
    modifiers = 0
    for prefix, bits in _KEY_MODIFIER_PREFIXES:
        if name.startswith(prefix) and len(name) > len(prefix):
            name = name.removeprefix(prefix)
            modifiers |= bits & ~KeyModifier.META
    return name, modifiers


def _modify_other_keys_report(key: str) -> str | None:
    r"""Return what xterm sends for *key* while modifyOtherKeys is set, or ``None`` when it sends the legacy form.

    A text key, Enter, Tab, Backspace or Esc with shift, meta or ctrl is sent as ``CSI 27 ; m ; code ~``,
    m being 1 plus the modifier bits and *code* the character the key types without ctrl.
    An upper case letter is reported with shift, by its own code.
    Shift+Tab and Ctrl+Backspace keep their legacy form, as in xterm.

    >>> _modify_other_keys_report("ctrl enter")
    '\x1b[27;5;13~'
    >>> _modify_other_keys_report("meta A")
    '\x1b[27;4;65~'
    >>> _modify_other_keys_report("a") is None
    True
    """
    if key in _MODIFY_OTHER_KEYS_LEGACY:
        return None
    name, modifiers = _split_key_modifiers(key)
    if modifiers & ~_XTERM_KEY_MODIFIERS:
        return None
    if name in _MODIFY_OTHER_KEYS_CODES:
        code = 8 if name == "backspace" and modifiers & KeyModifier.CTRL else _MODIFY_OTHER_KEYS_CODES[name]
    elif len(name) == 1 and name.isprintable():
        code = ord(name)
        if name.lower() != name and name.lower().upper() == name:
            modifiers |= KeyModifier.SHIFT
    else:
        return None
    return f"{CSI}{_MODIFY_OTHER_KEYS_NUMBER:d};{modifiers + 1:d};{code:d}~" if modifiers else None


def _xterm_key_sequence(key: str, *, cursor_keys_application: bool) -> str | None:
    """Return what xterm sends for the cursor, editing or function key *key*, or ``None`` for any other key.

    Without modifiers, F1 to F4 are sent as SS3 and a letter, and so are the cursor keys, Home and End while
    *cursor_keys_application* (DECCKM) is set; the other keys are sent as CSI and a letter or as CSI number ~.
    With shift, meta or ctrl, the key is sent as ``CSI 1 ; m letter`` or ``CSI number ; m ~``, m being 1 plus the
    modifier bits; Shift+Tab is sent as ``CSI Z``, and F13 to F24 as F1 to F12 with shift.
    A key with any other modifier has no form.
    """
    name, modifiers = _split_key_modifiers(key)
    if name == "tab" and modifiers == KeyModifier.SHIFT:
        return f"{CSI}Z"
    if name in _XTERM_SHIFTED_F_KEYS and not modifiers & KeyModifier.SHIFT:
        name = _XTERM_SHIFTED_F_KEYS[name]
        modifiers |= KeyModifier.SHIFT
    if modifiers & ~_XTERM_KEY_MODIFIERS:
        return None

    if name in _XTERM_LETTER_KEYS:
        final = _XTERM_LETTER_KEYS[name]
        if modifiers:
            return f"{CSI}1;{modifiers + 1:d}{final}"
        if cursor_keys_application or name in _XTERM_SS3_KEYS:
            return f"{ESC}O{final}"
        return f"{CSI}{final}"
    if name in _XTERM_TILDE_KEYS:
        number = _XTERM_TILDE_KEYS[name]
        return f"{CSI}{number:d};{modifiers + 1:d}~" if modifiers else f"{CSI}{number:d}~"
    return None


def _kitty_key_report(key: str, flags: int) -> str | None:
    """Return what a terminal sends for *key* in the kitty keyboard protocol, or ``None`` when it sends nothing.

    - Unless all keys are escape codes, a text key whose name has no modifiers is sent as its text.
    - Unless all keys are escape codes, Enter, Tab and Backspace without modifiers are sent as the legacy keys.
    - An upper case letter is reported as the lower case key with shift. With alternate keys, the report adds the
      upper case letter as the shifted key.
    - Another shifted symbol is reported as the symbol, since the key that types it depends on the keyboard layout.
    - The keypad keys are sent as the main keys, since urwid names them alike.

    :param key: the urwid key name.
    :param flags: the keyboard flags in effect, with disambiguate or all keys set.
    """
    name, modifiers = _split_key_modifiers(key)
    all_keys = flags & KittyKeyboardFlag.ALL_KEYS

    if name in _KITTY_LETTER_KEYS:
        final = _KITTY_LETTER_KEYS[name]
        return f"{CSI}1;{modifiers + 1:d}{final}" if modifiers else f"{CSI}{final}"
    if name in _KITTY_TILDE_KEYS:
        number = _KITTY_TILDE_KEYS[name]
        return f"{CSI}{number:d};{modifiers + 1:d}~" if modifiers else f"{CSI}{number:d}~"

    text = ""
    if name in _KITTY_CSI_U_KEYS:
        code = _KITTY_CSI_U_KEYS[name]
        if not (modifiers or all_keys) and name in _KITTY_LEGACY_KEYS:
            return KEY_TRANSLATIONS[name]
        if code in _KITTY_MODIFIER_KEY_CODES and not all_keys:
            return None
        key_field = f"{code:d}"
    elif len(name) == 1 and name.isprintable():
        if not (modifiers or all_keys):
            return name
        if not modifiers:
            # the text the key types, which a name with a modifier does not give
            text = name
        if len(lower := name.lower()) == 1 and lower != name and lower.upper() == name:
            # an upper case letter, typed with shift
            modifiers |= KeyModifier.SHIFT
            key_field = f"{ord(lower):d}"
            if flags & KittyKeyboardFlag.ALTERNATE_KEYS:
                key_field += f":{ord(name):d}"
        else:
            key_field = f"{ord(name):d}"
    else:
        return None

    modifiers_field = f"{modifiers + 1:d}" if modifiers else ""
    if text and flags & KittyKeyboardFlag.ASSOCIATED_TEXT:
        return f"{CSI}{key_field};{modifiers_field};{ord(text):d}u"
    if modifiers:
        return f"{CSI}{key_field};{modifiers_field}u"
    return f"{CSI}{key_field}u"
