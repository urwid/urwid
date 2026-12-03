"""ctypes bindings for the Windows pseudoconsole (ConPTY), as the plain functions :mod:`urwid.vterm._conpty` calls.

Windows only: importing it elsewhere fails, since ``ctypes.WinDLL`` exists on Windows only, and so does importing it
before Windows 10 1809, whose kernel32 has no pseudoconsole functions.
Every function raises :exc:`OSError` with the Win32 error code when the call fails, unless it says otherwise.
"""

from __future__ import annotations

import ctypes
import typing
from ctypes import wintypes

if typing.TYPE_CHECKING:
    from collections.abc import Sequence

# use_last_error keeps each thread's error from being overwritten by another thread's call before it is read
_KERNEL32: typing.Final = ctypes.WinDLL("kernel32", use_last_error=True)

ERROR_BROKEN_PIPE: typing.Final = 109
ERROR_NO_DATA: typing.Final = 232
ERROR_OPERATION_ABORTED: typing.Final = 995
#: the errors of a read or write on a pipe whose other end is closed, or of one cancelled by :func:`cancel_io`
_PIPE_ENDED: typing.Final = frozenset((ERROR_BROKEN_PIPE, ERROR_NO_DATA, ERROR_OPERATION_ABORTED))

_WAIT_OBJECT_0: typing.Final = 0x00000000
_WAIT_TIMEOUT: typing.Final = 0x00000102
_INFINITE: typing.Final = 0xFFFFFFFF
_PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE: typing.Final = 0x00020016
_EXTENDED_STARTUPINFO_PRESENT: typing.Final = 0x00080000
_CREATE_UNICODE_ENVIRONMENT: typing.Final = 0x00000400
_STARTF_USESTDHANDLES: typing.Final = 0x00000100

_HRESULT = ctypes.c_long
_HPCON = ctypes.c_void_p


class _COORD(ctypes.Structure):
    """https://learn.microsoft.com/en-us/windows/console/coord-str."""

    _fields_: typing.ClassVar = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]


class _STARTUPINFOW(ctypes.Structure):
    """https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/ns-processthreadsapi-startupinfow."""

    _fields_: typing.ClassVar = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class _STARTUPINFOEXW(ctypes.Structure):
    """https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-startupinfoexw."""

    _fields_: typing.ClassVar = [("StartupInfo", _STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]


class _PROCESS_INFORMATION(ctypes.Structure):  # the Win32 name
    """The handles and ids of a new process.

    https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/ns-processthreadsapi-process_information
    """

    _fields_: typing.ClassVar = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


def _function(name: str, restype: typing.Any, *argtypes: typing.Any) -> typing.Any:
    """Return the kernel32 function *name* with its prototype set."""
    function = getattr(_KERNEL32, name)
    function.restype = restype
    function.argtypes = argtypes
    return function


_LPHANDLE = ctypes.POINTER(wintypes.HANDLE)
_LPDWORD = ctypes.POINTER(wintypes.DWORD)

_CreatePipe = _function("CreatePipe", wintypes.BOOL, _LPHANDLE, _LPHANDLE, ctypes.c_void_p, wintypes.DWORD)
_CreatePseudoConsole = _function(
    "CreatePseudoConsole",
    _HRESULT,
    _COORD,
    wintypes.HANDLE,
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.POINTER(_HPCON),
)
_ResizePseudoConsole = _function("ResizePseudoConsole", _HRESULT, _HPCON, _COORD)
_ClosePseudoConsole = _function("ClosePseudoConsole", None, _HPCON)
_InitializeProcThreadAttributeList = _function(
    "InitializeProcThreadAttributeList",
    wintypes.BOOL,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.POINTER(ctypes.c_size_t),
)
_UpdateProcThreadAttribute = _function(
    "UpdateProcThreadAttribute",
    wintypes.BOOL,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_size_t,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.c_void_p,
    ctypes.c_void_p,
)
_DeleteProcThreadAttributeList = _function("DeleteProcThreadAttributeList", None, ctypes.c_void_p)
_CreateProcessW = _function(
    "CreateProcessW",
    wintypes.BOOL,
    wintypes.LPCWSTR,
    wintypes.LPWSTR,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.BOOL,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.LPCWSTR,
    ctypes.POINTER(_STARTUPINFOW),
    ctypes.POINTER(_PROCESS_INFORMATION),
)
_ReadFile = _function(
    "ReadFile",
    wintypes.BOOL,
    wintypes.HANDLE,
    ctypes.c_void_p,
    wintypes.DWORD,
    _LPDWORD,
    ctypes.c_void_p,
)
_WriteFile = _function(
    "WriteFile",
    wintypes.BOOL,
    wintypes.HANDLE,
    ctypes.c_char_p,
    wintypes.DWORD,
    _LPDWORD,
    ctypes.c_void_p,
)
_CancelIoEx = _function("CancelIoEx", wintypes.BOOL, wintypes.HANDLE, ctypes.c_void_p)
_CloseHandle = _function("CloseHandle", wintypes.BOOL, wintypes.HANDLE)
_CreateEventW = _function(
    "CreateEventW",
    wintypes.HANDLE,
    ctypes.c_void_p,
    wintypes.BOOL,
    wintypes.BOOL,
    wintypes.LPCWSTR,
)
_SetEvent = _function("SetEvent", wintypes.BOOL, wintypes.HANDLE)
_WaitForSingleObject = _function("WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
_WaitForMultipleObjects = _function(
    "WaitForMultipleObjects",
    wintypes.DWORD,
    wintypes.DWORD,
    _LPHANDLE,
    wintypes.BOOL,
    wintypes.DWORD,
)
_GetExitCodeProcess = _function("GetExitCodeProcess", wintypes.BOOL, wintypes.HANDLE, _LPDWORD)
_TerminateProcess = _function("TerminateProcess", wintypes.BOOL, wintypes.HANDLE, wintypes.UINT)


def _error() -> OSError:
    """Return the :exc:`OSError` of the calling thread's last Win32 error."""
    return typing.cast("OSError", ctypes.WinError(ctypes.get_last_error()))


def _hresult_error(function: str, result: int) -> OSError:
    """Return the :exc:`OSError` of *function* failing with the HRESULT *result*."""
    return OSError(f"{function} failed with HRESULT {result & 0xFFFFFFFF:#010x}")


def _utf16_buffer(text: str) -> ctypes.Array[ctypes.c_char]:
    """Return *text* as a NUL-terminated UTF-16 string in a buffer of its own.

    Encoded here rather than by :func:`ctypes.create_unicode_buffer`, which on PyPy keeps only the low 16 bits of a
    character outside the BMP instead of writing its surrogate pair (seen on Windows PyPy 3.11).
    """
    # surrogatepass: a Windows string may hold an unpaired surrogate, which os.environ keeps as one
    data = text.encode("utf-16-le", "surrogatepass") + b"\0\0"
    return ctypes.create_string_buffer(data, len(data))


def _milliseconds(timeout: float | None) -> int:
    """Return *timeout* seconds as the milliseconds of a Win32 wait, ``None`` waiting without end."""
    return _INFINITE if timeout is None else max(0, min(int(timeout * 1000), _INFINITE - 1))


def close_handle(handle: int) -> None:
    """Close *handle*."""
    if not _CloseHandle(handle):
        raise _error()


def create_pipe() -> tuple[int, int]:
    """Create an anonymous pipe and return its read and its write handle."""
    read_end, write_end = wintypes.HANDLE(), wintypes.HANDLE()
    if not _CreatePipe(ctypes.byref(read_end), ctypes.byref(write_end), None, 0):
        raise _error()
    return typing.cast("int", read_end.value), typing.cast("int", write_end.value)


def create_pseudo_console(width: int, height: int, input_handle: int, output_handle: int) -> int:
    """Create a pseudoconsole of *width* by *height* that reads *input_handle* and writes *output_handle*.

    The pseudoconsole holds its own duplicates of the two handles, so the caller closes its own after
    :func:`create_process`.

    :returns: the pseudoconsole handle, which :func:`close_pseudo_console` releases.
    """
    handle = _HPCON()
    result = _CreatePseudoConsole(_COORD(width, height), input_handle, output_handle, 0, ctypes.byref(handle))
    if result != 0:
        raise _hresult_error("CreatePseudoConsole", result)
    return typing.cast("int", handle.value)


def resize_pseudo_console(pseudo_console: int, width: int, height: int) -> None:
    """Make *pseudo_console* *width* by *height* characters."""
    result = _ResizePseudoConsole(pseudo_console, _COORD(width, height))
    if result != 0:
        raise _hresult_error("ResizePseudoConsole", result)


def close_pseudo_console(pseudo_console: int) -> None:
    """Close *pseudo_console*, which sends ``CTRL_CLOSE_EVENT`` to its clients.

    Before Windows build 26100 it returns only once the clients are gone and the output pipe is drained or closed.
    It frees the handle: a second call on the same handle corrupts the process heap.
    """
    _ClosePseudoConsole(pseudo_console)


def create_process(command_line: str, environment: str | None, pseudo_console: int) -> int:
    """Start *command_line* attached to *pseudo_console*, with *environment* as its environment block.

    :param command_line: the program and its arguments, as one string.
    :param pseudo_console: the handle :func:`create_pseudo_console` returned.
    :param environment: the block of ``NAME=value`` strings, each ended by a NUL and the block by one more,
        or ``None`` for this process's environment.
    :returns: the process handle.
    """
    size = ctypes.c_size_t(0)
    # fails by design: it reports the size the list needs
    _InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
    attributes_buffer = ctypes.create_string_buffer(size.value)
    attributes = ctypes.cast(attributes_buffer, ctypes.c_void_p)
    if not _InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size)):
        raise _error()
    try:
        # the attribute's value is the pseudoconsole handle itself, not a pointer to it
        if not _UpdateProcThreadAttribute(
            attributes,
            0,
            _PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE,
            pseudo_console,
            ctypes.sizeof(_HPCON),
            None,
            None,
        ):
            raise _error()
        startup = _STARTUPINFOEXW(
            # Null standard handles: without them a child of a process whose output is redirected writes to that
            # redirection instead of to the pseudoconsole.
            _STARTUPINFOW(cb=ctypes.sizeof(_STARTUPINFOEXW), dwFlags=_STARTF_USESTDHANDLES),
            attributes,
        )
        information = _PROCESS_INFORMATION()
        # CreateProcessW may write into the command line, so it gets a buffer of its own
        command_buffer = _utf16_buffer(command_line)
        flags = _EXTENDED_STARTUPINFO_PRESENT
        environment_buffer = None
        if environment is not None:
            flags |= _CREATE_UNICODE_ENVIRONMENT
            environment_buffer = _utf16_buffer(environment)
        if not _CreateProcessW(
            None,
            ctypes.cast(command_buffer, wintypes.LPWSTR),
            None,
            None,
            False,
            flags,
            environment_buffer,
            None,
            ctypes.cast(ctypes.byref(startup), ctypes.POINTER(_STARTUPINFOW)),
            ctypes.byref(information),
        ):
            raise _error()
    finally:
        _DeleteProcThreadAttributeList(attributes)
    _CloseHandle(information.hThread)
    return typing.cast("int", information.hProcess)


def read(handle: int, buffer: ctypes.Array[ctypes.c_char]) -> bytes:
    """Read what arrived on the pipe *handle*, blocking, into *buffer*.

    :returns: the bytes read, ``b""`` when the pipe ended or the read was cancelled by :func:`cancel_io`.
    """
    count = wintypes.DWORD(0)
    if _ReadFile(handle, buffer, len(buffer), ctypes.byref(count), None):
        return ctypes.string_at(buffer, count.value)
    error = ctypes.get_last_error()
    if error in _PIPE_ENDED:
        return b""
    raise ctypes.WinError(error)


def write(handle: int, data: bytes) -> int:
    """Write *data* to the pipe *handle*, blocking, and return how many bytes were written.

    :raises BrokenPipeError: the pipe ended, or the write was cancelled by :func:`cancel_io`.
    :raises OSError: the write failed otherwise.
    """
    count = wintypes.DWORD(0)
    if _WriteFile(handle, data, len(data), ctypes.byref(count), None):
        return count.value
    error = ctypes.get_last_error()
    if error in _PIPE_ENDED:
        raise BrokenPipeError(error, "the pseudoconsole takes no more input")
    raise ctypes.WinError(error)


def cancel_io(handle: int) -> None:
    """Cancel the reads and writes on *handle* of every thread, which then end as described for each; no error."""
    _CancelIoEx(handle, None)


def create_event() -> int:
    """Return a new manual-reset event handle, not set."""
    handle = _CreateEventW(None, True, False, None)
    if not handle:
        raise _error()
    return typing.cast("int", handle)


def set_event(event: int) -> None:
    """Set *event*."""
    if not _SetEvent(event):
        raise _error()


def wait(handle: int, timeout: float | None) -> bool:
    """Wait up to *timeout* seconds, or without end for ``None``, for *handle*; return whether it was signalled."""
    result = _WaitForSingleObject(handle, _milliseconds(timeout))
    if result == _WAIT_OBJECT_0:
        return True
    if result == _WAIT_TIMEOUT:
        return False
    raise _error()


def wait_any(handles: Sequence[int]) -> int:
    """Wait without end until one of *handles* is signalled, and return the index of the first one that is."""
    array = (wintypes.HANDLE * len(handles))(*handles)
    result = _WaitForMultipleObjects(len(handles), array, False, _INFINITE)
    if _WAIT_OBJECT_0 <= result < _WAIT_OBJECT_0 + len(handles):
        return typing.cast("int", result - _WAIT_OBJECT_0)
    raise _error()


def exit_code(process: int) -> int:
    """Return the exit code of the ended *process*, as :attr:`subprocess.Popen.returncode` has it on Windows."""
    code = wintypes.DWORD(0)
    if not _GetExitCodeProcess(process, ctypes.byref(code)):
        raise _error()
    return code.value


def terminate(process: int) -> None:
    """End *process* with exit code 1; a process that already ended is no error."""
    _TerminateProcess(process, 1)
