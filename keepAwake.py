"""
Windows power control: keep the PC (and optionally the screens) awake, and blank
the screens on demand.

Awake requests use PowerCreateRequest rather than SetThreadExecutionState. The
latter is tracked per thread, so with two threads setting it, turning something
off in one left the other's request in force. A power request is one handle for
the whole process and takes effect immediately.
"""
from __future__ import annotations
import ctypes
import sys
import threading
import uuid
from ctypes import wintypes
from typing import Optional

WM_SYSCOMMAND   = 0x0112
SC_MONITORPOWER = 0xF170
MONITOR_OFF     = 2

_REQUEST_DISPLAY, _REQUEST_SYSTEM = 0, 1
_INVALID_HANDLE = ctypes.c_void_p(-1).value

_is_win = sys.platform.startswith("win")

if _is_win:
    # Private library handles: ctypes.windll is shared, so argtypes set on it
    # would clash with the ones pystray sets.
    _user32   = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _powrprof = ctypes.WinDLL("powrprof")

    class _REASON_CONTEXT(ctypes.Structure):
        # The real struct ends in a union; the simple string is its first member
        # and the padding covers the larger one.
        _fields_ = [("Version", wintypes.ULONG), ("Flags", wintypes.DWORD),
                    ("SimpleReasonString", wintypes.LPWSTR), ("_pad", ctypes.c_void_p * 2)]

    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    class _POWER_STATUS(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                    ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                    ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD)]

    _kernel32.PowerCreateRequest.argtypes = [ctypes.POINTER(_REASON_CONTEXT)]
    _kernel32.PowerCreateRequest.restype  = wintypes.HANDLE
    for _fn in (_kernel32.PowerSetRequest, _kernel32.PowerClearRequest):
        _fn.argtypes = [wintypes.HANDLE, ctypes.c_int]
        _fn.restype  = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.LocalFree.argtypes   = [ctypes.c_void_p]
    _kernel32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(_POWER_STATUS)]

    _user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.DefWindowProcW.restype  = ctypes.c_ssize_t
    _user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
    _user32.GetLastInputInfo.restype  = wintypes.BOOL

    _powrprof.PowerGetActiveScheme.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    for _fn in (_powrprof.PowerReadACValueIndex, _powrprof.PowerReadDCValueIndex):
        _fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p,
                        ctypes.POINTER(wintypes.DWORD)]


class AwakeRequest:
    """Holds this process's keep-awake requests. set() is idempotent."""

    def __init__(self, reason: str):
        self._lock   = threading.Lock()
        self._active = {_REQUEST_SYSTEM: False, _REQUEST_DISPLAY: False}
        ctx = _REASON_CONTEXT(Version=0, Flags=1, SimpleReasonString=reason)
        self._handle = _kernel32.PowerCreateRequest(ctypes.byref(ctx))
        if not self._handle or self._handle == _INVALID_HANDLE:
            self._handle = None
            raise ctypes.WinError(ctypes.get_last_error())

    def set(self, system: bool, display: bool) -> None:
        """Keep the PC awake (system) and/or the screens lit (display)."""
        with self._lock:
            if self._handle is None:
                return
            for kind, want in ((_REQUEST_SYSTEM, system), (_REQUEST_DISPLAY, display)):
                if want == self._active[kind]:
                    continue
                fn = _kernel32.PowerSetRequest if want else _kernel32.PowerClearRequest
                if not fn(self._handle, kind):
                    raise ctypes.WinError(ctypes.get_last_error())
                self._active[kind] = want

    def close(self) -> None:
        """Release everything; normal sleep behaviour returns."""
        with self._lock:
            if self._handle is not None:
                _kernel32.CloseHandle(self._handle)
                self._handle = None


def turn_off_display(hwnd: int) -> None:
    """
    Turn all screens off now; any mouse move or key press wakes them.
    Call from the thread that owns `hwnd`.

    Handled by our own window only. Broadcasting it asks every open window to
    turn the screens off, so one slow app could blank them again after they had
    been woken, and a hung app would freeze the caller.
    """
    _user32.DefWindowProcW(hwnd, WM_SYSCOMMAND, SC_MONITORPOWER, MONITOR_OFF)


def last_input_tick() -> int:
    """Tick count (ms since boot) of the last keyboard/mouse input."""
    info = _LASTINPUTINFO(cbSize=ctypes.sizeof(_LASTINPUTINFO))
    return int(info.dwTime) if _user32.GetLastInputInfo(ctypes.byref(info)) else 0


def display_timeout_seconds() -> Optional[int]:
    """Windows' own "turn off my screen after" setting. 0 = never, None = unknown."""
    sub_video  = uuid.UUID("7516b95f-f776-4464-8c53-06167f40cc99").bytes_le
    video_idle = uuid.UUID("3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e").bytes_le
    scheme = ctypes.c_void_p()
    if _powrprof.PowerGetActiveScheme(None, ctypes.byref(scheme)) != 0:
        return None
    try:
        status = _POWER_STATUS()
        on_battery = bool(_kernel32.GetSystemPowerStatus(ctypes.byref(status))) and status.ACLineStatus == 0
        read  = _powrprof.PowerReadDCValueIndex if on_battery else _powrprof.PowerReadACValueIndex
        value = wintypes.DWORD()
        return int(value.value) if read(None, scheme, sub_video, video_idle, ctypes.byref(value)) == 0 else None
    finally:
        _kernel32.LocalFree(scheme)
