"""
Cat mode: swallow every key press system-wide while the mouse keeps working.

Uses a low-level keyboard hook on its own thread. Windows never routes
Ctrl+Alt+Del, or typing on the lock screen and UAC prompts, through such hooks,
so those keep working by design.
"""
from __future__ import annotations
import ctypes
import threading
import time
from ctypes import wintypes
from typing import Callable, Iterable

WH_KEYBOARD_LL = 13
WM_TIMER, WM_QUIT = 0x0113, 0x0012
LLKHF_UP = 0x80
REHOOK_MS = 5000

UNLOCK_WORD    = "unlock"
UNLOCK_MAX_GAP = 3.0        # seconds allowed between letters

_user32   = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


_HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

_user32.SetWindowsHookExW.argtypes   = [ctypes.c_int, _HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
_user32.SetWindowsHookExW.restype    = wintypes.HHOOK
_user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
_user32.CallNextHookEx.argtypes      = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
_user32.CallNextHookEx.restype       = ctypes.c_ssize_t
_user32.GetAsyncKeyState.argtypes    = [ctypes.c_int]
_user32.GetAsyncKeyState.restype     = ctypes.c_short
_user32.GetMessageW.argtypes         = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
_user32.PeekMessageW.argtypes        = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
_user32.PostThreadMessageW.argtypes  = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.SetTimer.argtypes            = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
_user32.SetTimer.restype             = ctypes.c_size_t
_user32.KillTimer.argtypes           = [wintypes.HWND, ctypes.c_size_t]
_kernel32.GetModuleHandleW.argtypes  = [wintypes.LPCWSTR]
_kernel32.GetModuleHandleW.restype   = wintypes.HMODULE


class KeyFilter:
    """Decides what happens to each key event while the keyboard is locked."""

    def __init__(self, held: Iterable[int] = (), clock: Callable[[], float] = time.monotonic):
        # Keys already down when the lock started. Their release must get through,
        # otherwise Windows believes e.g. Ctrl is held for as long as we run.
        self._held  = set(held)
        self._clock = clock
        self._typed = ""
        self._last  = 0.0

    def handle(self, vk: int, is_up: bool) -> tuple[bool, bool]:
        """-> (block this event, unlock word was just completed)"""
        if is_up:
            if vk in self._held:
                self._held.discard(vk)
                return False, False
            return True, False
        now = self._clock()
        if now - self._last > UNLOCK_MAX_GAP:
            self._typed = ""
        self._last  = now
        self._typed = (self._typed + (chr(vk).lower() if 0x41 <= vk <= 0x5A else " "))[-len(UNLOCK_WORD):]
        return True, self._typed == UNLOCK_WORD


class KeyboardLock:
    """start()/stop() the lock. on_unlock_word is called from the hook thread."""

    def __init__(self, on_unlock_word: Callable[[], None]):
        self._on_unlock_word = on_unlock_word
        self._thread: threading.Thread | None = None
        self._tid = 0

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        """Lock the keyboard. False if Windows refused the hook."""
        if self.active:
            return True
        ready, result = threading.Event(), []
        self._thread = threading.Thread(target=self._run, args=(ready, result), daemon=True, name="cat-mode")
        self._thread.start()
        ready.wait(3)
        return bool(result and result[0])

    def stop(self) -> None:
        t = self._thread
        if t is not None and t.is_alive():
            _user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            t.join(2)
        self._thread = None

    def _run(self, ready: threading.Event, result: list) -> None:
        msg = wintypes.MSG()
        _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)      # create the message queue
        self._tid = _kernel32.GetCurrentThreadId()
        keys = KeyFilter(vk for vk in range(1, 256) if _user32.GetAsyncKeyState(vk) & 0x8000)

        def on_key(code, wparam, lparam):
            if code == 0:
                ev = ctypes.cast(lparam, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
                block, unlock = keys.handle(ev.vkCode, bool(ev.flags & LLKHF_UP))
                if unlock:
                    self._on_unlock_word()
                if block:
                    return 1
            return _user32.CallNextHookEx(None, code, wparam, lparam)

        proc = _HOOKPROC(on_key)                                     # keep a reference: ctypes callbacks are GC'd
        module = _kernel32.GetModuleHandleW(None)
        hook = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, proc, module, 0)
        result.append(bool(hook))
        ready.set()
        if not hook:
            return
        # Windows silently drops a hook that ever responds too slowly, which would
        # leave the keyboard live while we claim it is locked. Renew it regularly.
        timer = _user32.SetTimer(None, 0, REHOOK_MS, None)
        try:
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_TIMER:
                    fresh = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, proc, module, 0)
                    if fresh:
                        _user32.UnhookWindowsHookEx(hook)
                        hook = fresh
        finally:
            _user32.KillTimer(None, timer)
            _user32.UnhookWindowsHookEx(hook)
