"""ctypes bindings for the Windows console API used by the Windows raw display."""

from __future__ import annotations

import enum
import typing
from ctypes import POINTER, WINFUNCTYPE, Structure, Union, windll
from ctypes.wintypes import BOOL, CHAR, DWORD, HANDLE, LPCWSTR, LPDWORD, LPWSTR, SHORT, UINT, WCHAR, WORD

# https://docs.microsoft.com/de-de/windows/console/getstdhandle
STD_INPUT_HANDLE = -10
STD_OUTPUT_HANDLE = -11


class ConsoleInputMode(enum.IntFlag):
    """The modes of a console input handle, for GetConsoleMode and SetConsoleMode.

    The names and values are the Windows SDK's; see
    https://learn.microsoft.com/en-us/windows/console/setconsolemode.
    A new console has all of them on except ENABLE_WINDOW_INPUT and ENABLE_VIRTUAL_TERMINAL_INPUT.
    Clear one with ``mode & ~int(flag)``: ``~flag`` keeps only the flags listed here, and drops any other bit.
    """

    #: Ctrl+C is a signal, not a key in the input buffer
    ENABLE_PROCESSED_INPUT = 0x0001
    #: ReadFile and ReadConsole return only at a carriage return
    ENABLE_LINE_INPUT = 0x0002
    #: ReadFile and ReadConsole echo what they read to the screen buffer
    ENABLE_ECHO_INPUT = 0x0004
    #: screen buffer size changes are reported in the input buffer
    ENABLE_WINDOW_INPUT = 0x0008
    #: mouse movement and buttons are reported in the input buffer
    ENABLE_MOUSE_INPUT = 0x0010
    #: typed text is inserted at the cursor instead of overwriting
    ENABLE_INSERT_MODE = 0x0020
    #: the mouse selects and edits text; set and cleared only together with ENABLE_EXTENDED_FLAGS
    ENABLE_QUICK_EDIT_MODE = 0x0040
    #: marks a SetConsoleMode call that sets or clears ENABLE_QUICK_EDIT_MODE or ENABLE_INSERT_MODE
    ENABLE_EXTENDED_FLAGS = 0x0080
    #: not documented by Microsoft; defined only in the SDK headers
    ENABLE_AUTO_POSITION = 0x0100
    #: user input arrives as virtual terminal sequences
    ENABLE_VIRTUAL_TERMINAL_INPUT = 0x0200


class ConsoleOutputMode(enum.IntFlag):
    """The modes of a console screen buffer handle, for GetConsoleMode and SetConsoleMode.

    The names and values are the Windows SDK's; see
    https://learn.microsoft.com/en-us/windows/console/setconsolemode.
    A new screen buffer has ENABLE_PROCESSED_OUTPUT and ENABLE_WRAP_AT_EOL_OUTPUT on.
    """

    #: control characters written are acted on
    ENABLE_PROCESSED_OUTPUT = 0x0001
    #: the cursor moves to the next row at the end of a row
    ENABLE_WRAP_AT_EOL_OUTPUT = 0x0002
    #: virtual terminal sequences written are acted on
    ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
    #: a write at the last column waits for the next character before it wraps, as a terminal does
    DISABLE_NEWLINE_AUTO_RETURN = 0x0008
    #: the grid and reverse video character attributes work in every code page, not only the DBCS ones
    ENABLE_LVB_GRID_WORLDWIDE = 0x0010


class COORD(Structure):
    """https://docs.microsoft.com/en-us/windows/console/coord-str."""

    _fields_: typing.ClassVar[list[tuple[str, type[SHORT]]]] = [
        ("X", SHORT),
        ("Y", SHORT),
    ]


class SMALL_RECT(Structure):
    """https://docs.microsoft.com/en-us/windows/console/small-rect-str."""

    _fields_: typing.ClassVar[list[tuple[str, type[SHORT]]]] = [
        ("Left", SHORT),
        ("Top", SHORT),
        ("Right", SHORT),
        ("Bottom", SHORT),
    ]


class CONSOLE_SCREEN_BUFFER_INFO(Structure):
    """https://docs.microsoft.com/en-us/windows/console/console-screen-buffer-info-str."""

    _fields_: typing.ClassVar[list[tuple[str, type[COORD]] | tuple[str, type[WORD]] | tuple[str, type[SMALL_RECT]]]] = [
        ("dwSize", COORD),
        ("dwCursorPosition", COORD),
        ("wAttributes", WORD),
        ("srWindow", SMALL_RECT),
        ("dwMaximumWindowSize", COORD),
    ]


class uChar(Union):
    """https://docs.microsoft.com/en-us/windows/console/key-event-record-str."""

    _fields_: typing.ClassVar[list[tuple[str, type[CHAR]] | tuple[str, type[WCHAR]]]] = [
        ("AsciiChar", CHAR),
        ("UnicodeChar", WCHAR),
    ]


class KEY_EVENT_RECORD(Structure):
    """https://docs.microsoft.com/en-us/windows/console/key-event-record-str."""

    _fields_: typing.ClassVar[
        list[tuple[str, type[BOOL]] | tuple[str, type[WORD]] | tuple[str, type[uChar]] | tuple[str, type[DWORD]]]
    ] = [
        ("bKeyDown", BOOL),
        ("wRepeatCount", WORD),
        ("wVirtualKeyCode", WORD),
        ("wVirtualScanCode", WORD),
        ("uChar", uChar),
        ("dwControlKeyState", DWORD),
    ]


class MOUSE_EVENT_RECORD(Structure):
    """https://docs.microsoft.com/en-us/windows/console/mouse-event-record-str."""

    _fields_: typing.ClassVar[list[tuple[str, type[COORD]] | tuple[str, type[DWORD]]]] = [
        ("dwMousePosition", COORD),
        ("dwButtonState", DWORD),
        ("dwControlKeyState", DWORD),
        ("dwEventFlags", DWORD),
    ]


class MouseButtonState(enum.IntFlag):
    """https://learn.microsoft.com/en-us/windows/console/mouse-event-record-str."""

    FROM_LEFT_1ST_BUTTON_PRESSED = 0x0001
    RIGHTMOST_BUTTON_PRESSED = 0x0002
    FROM_LEFT_2ND_BUTTON_PRESSED = 0x0004
    FROM_LEFT_3RD_BUTTON_PRESSED = 0x0008
    FROM_LEFT_4TH_BUTTON_PRESSED = 0x0010


class MouseEventFlags(enum.IntFlag):
    """https://learn.microsoft.com/en-us/windows/console/mouse-event-record-str."""

    BUTTON_PRESSED = 0x0000  # Default action, used in examples, but not in official enum
    MOUSE_MOVED = 0x0001
    DOUBLE_CLICK = 0x0002
    MOUSE_WHEELED = 0x0004
    MOUSE_HWHEELED = 0x0008


class WINDOW_BUFFER_SIZE_RECORD(Structure):
    """https://docs.microsoft.com/en-us/windows/console/window-buffer-size-record-str."""

    _fields_: typing.ClassVar[list[tuple[str, type[COORD]]]] = [("dwSize", COORD)]


class MENU_EVENT_RECORD(Structure):
    """https://docs.microsoft.com/en-us/windows/console/menu-event-record-str."""

    _fields_: typing.ClassVar[list[tuple[str, type[UINT]]]] = [("dwCommandId", UINT)]


class FOCUS_EVENT_RECORD(Structure):
    """https://docs.microsoft.com/en-us/windows/console/focus-event-record-str."""

    _fields_: typing.ClassVar[list[tuple[str, type[BOOL]]]] = [("bSetFocus", BOOL)]


class Event(Union):
    """https://docs.microsoft.com/en-us/windows/console/input-record-str."""

    _fields_: typing.ClassVar[
        list[
            tuple[str, type[KEY_EVENT_RECORD]]
            | tuple[str, type[MOUSE_EVENT_RECORD]]
            | tuple[str, type[WINDOW_BUFFER_SIZE_RECORD]]
            | tuple[str, type[MENU_EVENT_RECORD]]
            | tuple[str, type[FOCUS_EVENT_RECORD]]
        ]
    ] = [
        ("KeyEvent", KEY_EVENT_RECORD),
        ("MouseEvent", MOUSE_EVENT_RECORD),
        ("WindowBufferSizeEvent", WINDOW_BUFFER_SIZE_RECORD),
        ("MenuEvent", MENU_EVENT_RECORD),
        ("FocusEvent", FOCUS_EVENT_RECORD),
    ]


class INPUT_RECORD(Structure):
    """https://docs.microsoft.com/en-us/windows/console/input-record-str."""

    _fields_: typing.ClassVar[list[tuple[str, type[WORD]] | tuple[str, type[Event]]]] = [
        ("EventType", WORD),
        ("Event", Event),
    ]


class EventType(enum.IntFlag):
    """Windows console `INPUT_RECORD` event type flags."""

    KEY_EVENT = 0x0001
    MOUSE_EVENT = 0x0002
    WINDOW_BUFFER_SIZE_EVENT = 0x0004
    MENU_EVENT = 0x0008
    FOCUS_EVENT = 0x0010


# https://learn.microsoft.com/en-us/windows/win32/inputdev/virtual-key-codes
VK_MENU = 0x12  # the Alt key

# https://docs.microsoft.com/de-de/windows/console/getstdhandle
GetStdHandle = windll.kernel32.GetStdHandle
GetStdHandle.argtypes = [DWORD]
GetStdHandle.restype = HANDLE

# https://docs.microsoft.com/de-de/windows/console/getconsolemode
GetConsoleMode = windll.kernel32.GetConsoleMode
GetConsoleMode.argtypes = [HANDLE, LPDWORD]
GetConsoleMode.restype = BOOL

# https://docs.microsoft.com/de-de/windows/console/setconsolemode
SetConsoleMode = windll.kernel32.SetConsoleMode
SetConsoleMode.argtypes = [HANDLE, DWORD]
SetConsoleMode.restype = BOOL

# https://docs.microsoft.com/de-de/windows/console/readconsoleinput
ReadConsoleInputW = windll.kernel32.ReadConsoleInputW
ReadConsoleInputW.argtypes = [HANDLE, POINTER(INPUT_RECORD), DWORD, LPDWORD]
ReadConsoleInputW.restype = BOOL

# https://learn.microsoft.com/en-us/windows/console/getnumberofconsoleinputevents
GetNumberOfConsoleInputEvents = windll.kernel32.GetNumberOfConsoleInputEvents
GetNumberOfConsoleInputEvents.argtypes = [HANDLE, LPDWORD]
GetNumberOfConsoleInputEvents.restype = BOOL

# https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-waitforsingleobject
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
WaitForSingleObject = windll.kernel32.WaitForSingleObject
WaitForSingleObject.argtypes = [HANDLE, DWORD]
WaitForSingleObject.restype = DWORD

# https://docs.microsoft.com/en-us/windows/console/getconsolescreenbufferinfo
GetConsoleScreenBufferInfo = windll.kernel32.GetConsoleScreenBufferInfo
GetConsoleScreenBufferInfo.argtypes = [HANDLE, POINTER(CONSOLE_SCREEN_BUFFER_INFO)]
GetConsoleScreenBufferInfo.restype = BOOL


class ConsoleControlEvent(enum.IntEnum):
    """The events a console control handler is called with.

    See https://learn.microsoft.com/en-us/windows/console/handlerroutine.
    """

    CTRL_C_EVENT = 0
    CTRL_BREAK_EVENT = 1
    CTRL_CLOSE_EVENT = 2
    CTRL_LOGOFF_EVENT = 5
    CTRL_SHUTDOWN_EVENT = 6


# https://learn.microsoft.com/en-us/windows/console/handlerroutine
PHANDLER_ROUTINE = WINFUNCTYPE(BOOL, DWORD)

# https://learn.microsoft.com/en-us/windows/console/setconsolectrlhandler
SetConsoleCtrlHandler = windll.kernel32.SetConsoleCtrlHandler
SetConsoleCtrlHandler.argtypes = [PHANDLER_ROUTINE, BOOL]
SetConsoleCtrlHandler.restype = BOOL

# https://learn.microsoft.com/en-us/windows/console/getconsoletitle
GetConsoleTitleW = windll.kernel32.GetConsoleTitleW
GetConsoleTitleW.argtypes = [LPWSTR, DWORD]
GetConsoleTitleW.restype = DWORD

# https://learn.microsoft.com/en-us/windows/console/setconsoletitle
SetConsoleTitleW = windll.kernel32.SetConsoleTitleW
SetConsoleTitleW.argtypes = [LPCWSTR]
SetConsoleTitleW.restype = BOOL
