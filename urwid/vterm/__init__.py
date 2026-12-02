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

"""Terminal emulator widget for a child process on a pty, or a program behind a transport."""

from __future__ import annotations

from urwid.ansi_parser import MAX_OSC_LENGTH
from urwid.canvas.term import (
    CHARSET_DEFAULT,
    CHARSET_UTF8,
    CSI_COMMANDS,
    ESC,
    ESC_B,
    CSIAlias,
    CSICommand,
    TermCanvas,
    TermCharset,
    TermModes,
)
from urwid.vterm._conpty import ConPtyTransport
from urwid.vterm._input import _ALTERNATE_SCROLL_KEYS as _ALTERNATE_SCROLL_KEYS
from urwid.vterm._input import _ALTERNATE_SCROLL_LINES as _ALTERNATE_SCROLL_LINES
from urwid.vterm._input import _FOCUS_REPORTS as _FOCUS_REPORTS
from urwid.vterm._input import _MOUSE_BUTTON_CODES as _MOUSE_BUTTON_CODES
from urwid.vterm._input import _MOUSE_COORDINATE_LIMITS as _MOUSE_COORDINATE_LIMITS
from urwid.vterm._input import _MOUSE_UNREPORTED_TRACKING_MODES as _MOUSE_UNREPORTED_TRACKING_MODES
from urwid.vterm._input import _MOUSE_WHEEL_BUTTONS as _MOUSE_WHEEL_BUTTONS
from urwid.vterm._input import _MOUSE_X10_BUTTONS as _MOUSE_X10_BUTTONS
from urwid.vterm._input import _PASTE_KEYS as _PASTE_KEYS
from urwid.vterm._input import _mouse_report as _mouse_report
from urwid.vterm._keys import _C1_KEYS as _C1_KEYS
from urwid.vterm._keys import _KITTY_CSI_U_KEYS as _KITTY_CSI_U_KEYS
from urwid.vterm._keys import _KITTY_KEYBOARD_REPORTING_FLAGS as _KITTY_KEYBOARD_REPORTING_FLAGS
from urwid.vterm._keys import _KITTY_KEYPAD_CODES as _KITTY_KEYPAD_CODES
from urwid.vterm._keys import _KITTY_LEGACY_KEYS as _KITTY_LEGACY_KEYS
from urwid.vterm._keys import _KITTY_LETTER_KEYS as _KITTY_LETTER_KEYS
from urwid.vterm._keys import _KITTY_MODIFIER_KEY_CODES as _KITTY_MODIFIER_KEY_CODES
from urwid.vterm._keys import _KITTY_TILDE_KEYS as _KITTY_TILDE_KEYS
from urwid.vterm._keys import _LEGACY_KEYS as _LEGACY_KEYS
from urwid.vterm._keys import _XTERM_KEY_MODIFIERS as _XTERM_KEY_MODIFIERS
from urwid.vterm._keys import _XTERM_LETTER_KEYS as _XTERM_LETTER_KEYS
from urwid.vterm._keys import _XTERM_SHIFTED_F_KEYS as _XTERM_SHIFTED_F_KEYS
from urwid.vterm._keys import _XTERM_SS3_KEYS as _XTERM_SS3_KEYS
from urwid.vterm._keys import _XTERM_TILDE_KEYS as _XTERM_TILDE_KEYS
from urwid.vterm._keys import KEY_TRANSLATIONS, KEY_TRANSLATIONS_DECCKM
from urwid.vterm._keys import _kitty_key_report as _kitty_key_report
from urwid.vterm._keys import _split_key_modifiers as _split_key_modifiers
from urwid.vterm._keys import _xterm_key_sequence as _xterm_key_sequence
from urwid.vterm._session import _UNSENT_INPUT_LIMIT as _UNSENT_INPUT_LIMIT
from urwid.vterm._session import _UNSENT_RETRY_DELAY as _UNSENT_RETRY_DELAY
from urwid.vterm._session import EOF
from urwid.vterm._transport import (
    InputClosedError,
    SessionClosedError,
    TerminalTransport,
    ThreadedTransport,
    TransportClosedError,
)
from urwid.vterm._widget import Terminal

# Re-exports of the urwid.canvas.term names, and of MAX_OSC_LENGTH, for callers that import them from urwid.vterm.
__all__ = (
    "CHARSET_DEFAULT",
    "CHARSET_UTF8",
    "CSI_COMMANDS",
    "EOF",
    "ESC",
    "ESC_B",
    "KEY_TRANSLATIONS",
    "KEY_TRANSLATIONS_DECCKM",
    "MAX_OSC_LENGTH",
    "CSIAlias",
    "CSICommand",
    "ConPtyTransport",
    "InputClosedError",
    "SessionClosedError",
    "TermCanvas",
    "TermCharset",
    "TermModes",
    "Terminal",
    "TerminalTransport",
    "ThreadedTransport",
    "TransportClosedError",
)
