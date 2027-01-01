"""
Caffeinated (Win) — keep your Windows PC awake.
Main window + system tray. Settings persist between sessions.

All state lives on the Tk thread. The tray, hotkey, keyboard-hook and phone-remote
threads only ever hand work over with root.after().
"""
from __future__ import annotations
import ctypes, json, os, re, socket, sys, threading, time, winreg
from ctypes import wintypes
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Callable, Optional
import tkinter as tk
import pystray
from pystray import MenuItem as Item
from PIL import ImageTk

import ui
from catmode import KeyboardLock, UNLOCK_WORD
from hotkeys import HotkeyThread, parse_combo, is_valid_key, vk_to_key, format_combo, format_key
from keepAwake import (AwakeRequest, DisplayWatcher, turn_off_display, turn_on_display,
                       display_timeout_seconds, shut_down)
from logo import make_logo, make_cat
from qr import qr_image
from remote import PORT, RemoteServer, lan_address, new_token
from ui import px, label, Button, Card, Field, Switch

APP_NAME    = "Caffeinated (Win)"
VERSION     = "1.4.0"
APP_REG_KEY = "CaffeinatedWin"          # same value name the installer writes
CONFIG_DIR  = Path(os.environ.get("APPDATA", Path.home())) / "caffeinated-windows"
CONFIG_FILE = CONFIG_DIR / "settings.json"

CONTENT_W       = 360
MAX_MINUTES     = 1440
MAX_PRESETS     = 5
SHUTDOWN_DELAY  = 30                     # seconds in which a shutdown can be cancelled
DEFAULT_TIMERS  = [30, 60, 120]
HOTKEY_ACTIONS  = [("toggle", "Start / stop"), ("display_off", "Turn screens off"),
                   ("cat_mode", "Cat mode"), ("quit", "Quit")]
DEFAULT_LEADER  = "ctrl+/"
DEFAULT_HOTKEYS = {"quit": "q", "display_off": "a", "toggle": "s", "cat_mode": "c"}


# ── Settings ────────────────────────────────────────────────────────────────

def _load_hotkeys(raw) -> dict[str, str]:
    """Keep every valid saved key; fill only the gaps, without reusing a taken key."""
    raw, keys = raw if isinstance(raw, dict) else {}, {}
    for name in DEFAULT_HOTKEYS:
        k = raw.get(name)
        if isinstance(k, str) and is_valid_key(k) and k.strip().lower() not in keys.values():
            keys[name] = k.strip().lower()
    for name, default in DEFAULT_HOTKEYS.items():
        if name not in keys:
            keys[name] = next(k for k in default + "abcdefghijklmnopqrstuvwxyz" if k not in keys.values())
    return keys


@dataclass
class Settings:
    auto_start:      bool      = False
    keep_display_on: bool      = False
    custom_timers:   list[int] = field(default_factory=lambda: list(DEFAULT_TIMERS))
    hotkey_leader:   str       = DEFAULT_LEADER      # global chord prefix; "" disables
    hotkeys:         dict      = field(default_factory=lambda: dict(DEFAULT_HOTKEYS))
    remote_on:       bool      = False
    remote_token:    str       = field(default_factory=new_token)    # secret part of the phone's link

    def save(self) -> None:
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CONFIG_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
            tmp.replace(CONFIG_FILE)
        except OSError:
            pass

    @classmethod
    def load(cls) -> "Settings":
        try:
            d = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            timers = [int(t) for t in d.get("custom_timers", [])
                      if isinstance(t, (int, float)) and 1 <= t <= MAX_MINUTES]
            leader = d.get("hotkey_leader", DEFAULT_LEADER)
            if not isinstance(leader, str) or (leader and parse_combo(leader) is None):
                leader = DEFAULT_LEADER
            token = d.get("remote_token")
            if not isinstance(token, str) or not re.fullmatch(r"[\w-]{22}", token, re.ASCII):
                token = new_token()
            return cls(
                auto_start      = bool(d.get("auto_start", False)),
                keep_display_on = bool(d.get("keep_display_on", False)),
                custom_timers   = timers[:MAX_PRESETS] or list(DEFAULT_TIMERS),
                hotkey_leader   = leader,
                hotkeys         = _load_hotkeys(d.get("hotkeys")),
                remote_on       = bool(d.get("remote_on", False)),
                remote_token    = token,
            )
        except (OSError, ValueError, TypeError, AttributeError):
            return cls()


# ── Windows integration ─────────────────────────────────────────────────────

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _launch_command() -> str:
    exe = Path(sys.executable)
    if getattr(sys, "frozen", False):
        return f'"{exe}"'
    pythonw = exe.with_name("pythonw.exe")
    return f'"{pythonw if pythonw.exists() else exe}" "{Path(__file__).resolve()}"'


def boot_startup_enabled() -> bool:
    """The registry is the only record, as the installer can set this too."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
            return bool(winreg.QueryValueEx(k, APP_REG_KEY)[0])
    except OSError:
        return False


def set_boot_startup(enabled: bool) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, APP_REG_KEY, 0, winreg.REG_SZ, _launch_command())
            else:
                winreg.DeleteValue(k, APP_REG_KEY)
    except OSError:
        pass


_user32   = ctypes.WinDLL("user32")
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CreateEventW.restype  = wintypes.HANDLE
_kernel32.SetEvent.argtypes     = [wintypes.HANDLE]
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_user32.GetForegroundWindow.restype    = wintypes.HWND
_user32.SetForegroundWindow.argtypes   = [wintypes.HWND]


class SingleInstance:
    """Launching the app again brings up the running copy instead of a second one."""

    def __init__(self):
        self._event = _kernel32.CreateEventW(None, False, False, f"Local\\{APP_REG_KEY}.show")
        self.is_first = ctypes.get_last_error() != 183          # ERROR_ALREADY_EXISTS

    def notify_first(self) -> None:
        _kernel32.SetEvent(self._event)

    def watch(self, on_launch: Callable[[], None]) -> None:
        def loop():
            while _kernel32.WaitForSingleObject(self._event, 0xFFFFFFFF) == 0:
                on_launch()
        threading.Thread(target=loop, daemon=True, name="single-instance").start()


def pointer_work_area(x: int, y: int) -> tuple[int, int, int, int]:
    """Usable rectangle (left, top, right, bottom) of the screen containing x, y."""
    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    _user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    _user32.MonitorFromPoint.restype  = wintypes.HMONITOR
    _user32.GetMonitorInfoW.argtypes  = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
    mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    _user32.GetMonitorInfoW(_user32.MonitorFromPoint(wintypes.POINT(x, y), 2), ctypes.byref(mi))
    return mi.rcWork.left, mi.rcWork.top, mi.rcWork.right, mi.rcWork.bottom


# ── Small helpers ───────────────────────────────────────────────────────────

# Tk event.state modifier bits (Windows)
TK_SHIFT, TK_CTRL, TK_ALT = 0x0001, 0x0004, 0x20000


def _event_key(event) -> Optional[str]:
    """Tk key event → normalised key string ('q', '/', 'f5') or None if unsupported.
    Uses the Windows virtual-key code so Ctrl+K gives 'k', not a control char."""
    key = vk_to_key(int(event.keycode)) if event.keycode else None
    if key is None:
        ch = event.char
        if len(ch) == 1 and ch.isprintable() and not ch.isspace():
            key = ch.lower()
    return key


def format_clock(seconds: int) -> str:
    mm, ss = divmod(seconds, 60)
    hh, mm = divmod(mm, 60)
    return f"{hh}:{mm:02d}:{ss:02d}" if hh else f"{mm}:{ss:02d}"


def format_minutes(m: int) -> str:
    """Compact label for a preset: 45m, 2h, 1h30."""
    h, rest = divmod(m, 60)
    return f"{m}m" if not h else f"{h}h{rest:02d}" if rest else f"{h}h"


def parse_minutes(text: str) -> Optional[int]:
    return int(text) if text.isascii() and text.isdigit() and 1 <= int(text) <= MAX_MINUTES else None


# ── App ─────────────────────────────────────────────────────────────────────

class CaffeinatedApp:
    def __init__(self, instance: SingleInstance):
        self.settings = Settings.load()
        self.enabled  = False
        self.minutes:   Optional[int]   = None    # chosen duration; None = until stopped
        self.timer_end: Optional[float] = None
        # Set while the screens were turned off on purpose: the keep-screens-on
        # request is dropped until they come back on, else it would light them again.
        self._blanked    = False
        self._screens_on: Optional[bool] = None   # as reported by Windows; None = unknown
        self._blank_jobs: list[str] = []          # pending root.after ids
        self._capturing:  Optional[str] = None    # hotkey row waiting for a key
        self._prev_window = None                  # had focus before cat mode
        self._shutdown_at: Optional[float] = None # time.monotonic() of a pending shutdown
        self._shutdown_job: Optional[str] = None  # its root.after id
        self._shutdown_from_phone = False

        self._instance = instance
        self._awake    = AwakeRequest("Caffeinated is keeping this PC awake")
        self._keyboard = KeyboardLock(on_unlock_word=lambda: self._post(self._set_cat_mode, False))
        self._hotkeys  = HotkeyThread(
            # While a new shortcut is being recorded nothing is registered, so the
            # current prefix can be pressed again instead of being swallowed.
            get_bindings=lambda: ("" if self._capturing else self.settings.hotkey_leader, dict(self.settings.hotkeys)),
            on_action=lambda name: self._post(self._run_action, name),
            on_status=lambda msg: self._post(self._hk_status.config, text=msg or ""),
        )
        self._remote = RemoteServer(
            get_token=lambda: self.settings.remote_token,
            get_state=lambda: self._call(self._remote_state),
            run=self._remote_run,
        )
        self._build_window()
        self._build_tray()

    def _post(self, fn: Callable, *args, **kw) -> None:
        """Run fn on the Tk thread. Safe to call from any thread."""
        try:
            self.root.after(0, lambda: fn(*args, **kw))
        except (RuntimeError, tk.TclError):
            pass                                  # shutting down

    def _call(self, fn: Callable[[], Any]) -> Any:
        """Run fn on the Tk thread and wait for its result. Not for use on that thread."""
        done, result = threading.Event(), []
        def run():
            result.append(fn())
            done.set()
        self._post(run)
        if not done.wait(3):
            raise TimeoutError
        return result[0]

    # ── Window ─────────────────────────────────────────────────────────────

    def _build_window(self) -> None:
        ui.enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(APP_NAME)
        self.root.configure(bg=ui.BG)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.root.withdraw)

        photos = [ImageTk.PhotoImage(make_logo(s)) for s in (16, 32, 48, 64, 128, 256)]
        self.root.iconphoto(True, *photos)
        self._photos = {"icon": photos,
                        "logo": ImageTk.PhotoImage(make_logo(px(28))),
                        "cat":  ImageTk.PhotoImage(make_cat(px(40)))}

        holder = tk.Frame(self.root, bg=ui.BG)
        holder.pack(padx=px(16), pady=px(16))
        holder.columnconfigure(0, minsize=px(CONTENT_W))
        self._pages = {"main": self._build_main(holder), "settings": self._build_settings(holder),
                       "phone": self._build_phone(holder)}
        for page in self._pages.values():
            page.grid(row=0, column=0, sticky="nsew")
        self._show_page("main")

        self._overlay, _ = self._build_bar("Keyboard locked", f"No mouse? Type “{UNLOCK_WORD}”.",
                                           "Unlock", lambda: self._set_cat_mode(False))
        self._shutdown_bar, self._shutdown_note = self._build_bar(
            "Shutting down", "", "Cancel", self._cancel_shutdown, image="logo")
        self.root.bind_all("<KeyPress>", self._on_keypress)
        self._refresh()

        ui.style_window(self.root)
        w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        x = (self.root.winfo_screenwidth() - w) // 2
        y = (self.root.winfo_screenheight() - h) // 2
        self.root.geometry(f"+{x}+{max(0, y - px(20))}")
        self.root.deiconify()

    def _show_page(self, name: str) -> None:
        self._end_capture()
        for n, page in self._pages.items():
            (page.grid if n == name else page.grid_remove)()
        # hold the size of the larger page, so switching never resizes the window
        self.root.update_idletasks()
        holder, pages = self._pages[name].master, self._pages.values()
        holder.rowconfigure(0, minsize=max(p.winfo_reqheight() for p in pages))
        holder.columnconfigure(0, minsize=max(px(CONTENT_W), *(p.winfo_reqwidth() for p in pages)))
        if name == "settings":
            self._show_presets()
        self.root.focus_set()

    def _build_main(self, parent: tk.Misc) -> tk.Frame:
        page = tk.Frame(parent, bg=ui.BG)

        head = tk.Frame(page, bg=ui.BG); head.pack(fill="x", pady=(0, px(14)))
        tk.Label(head, image=self._photos["logo"], bg=ui.BG, bd=0).pack(side="left")
        label(head, "Caffeinated", 16, semibold=True).pack(side="left", padx=px(10))
        Button(head, "Settings", lambda: self._show_page("settings"), "quiet", height=30, pad=10).pack(side="right")
        Button(head, "Phone", lambda: self._show_page("phone"), "quiet", height=30, pad=10).pack(side="right")

        # Keep awake
        card = Card(page); card.pack(fill="x"); b = card.body
        self._status = label(b, size=13, color=ui.MUTED); self._status.pack(fill="x")
        self._clock  = label(b, size=44, semibold=True);  self._clock.pack(fill="x", pady=(px(2), px(14)))
        self._toggle = Button(b, "Keep awake", lambda: self._set_enabled(not self.enabled), "primary", height=48, size=14)
        self._toggle.pack(fill="x")
        self._presets = tk.Frame(b, bg=ui.CARD); self._presets.pack(fill="x", pady=(px(12), 0))
        self._build_presets()
        row = tk.Frame(b, bg=ui.CARD); row.pack(fill="x", pady=(px(8), 0))
        self._custom = Field(row, self._start_custom, width=64); self._custom.pack(side="left")
        label(row, "minutes", color=ui.MUTED).pack(side="left", padx=px(10))
        Button(row, "Start timer", self._start_custom).pack(side="right")
        self._error = label(b, size=12, color=ui.ERROR, wraplength=px(CONTENT_W - 32))

        # Screens
        card = Card(page); card.pack(fill="x", pady=(px(14), 0)); b = card.body
        self._display_switch, self._display_note = self._switch_row(
            b, "Keep screens on", self.settings.keep_display_on, self._set_keep_display, note=" ")
        Button(b, "Turn screens off now", self._turn_screens_off).pack(fill="x", pady=(px(12), 0))

        # Cat mode
        card = Card(page); card.pack(fill="x", pady=(px(14), 0)); b = card.body
        tk.Label(b, image=self._photos["cat"], bg=ui.CARD, bd=0).pack(side="left")
        self._cat_btn = Button(b, "Turn on", lambda: self._set_cat_mode(not self._keyboard.active), min_width=84)
        self._cat_btn.pack(side="right")
        text = tk.Frame(b, bg=ui.CARD); text.pack(side="left", fill="x", expand=True, padx=px(12))
        label(text, "Cat mode", 14, semibold=True).pack(fill="x")
        label(text, "Locks the keyboard, not the mouse", 12, ui.MUTED).pack(fill="x")

        # Shut down
        card = Card(page); card.pack(fill="x", pady=(px(14), 0)); b = card.body
        self._off_btn = Button(b, "Shut down", self._toggle_shutdown, min_width=84)
        self._off_btn.pack(side="right")
        text = tk.Frame(b, bg=ui.CARD); text.pack(side="left", fill="x", expand=True)
        label(text, "Shut down", 14, semibold=True).pack(fill="x")
        self._off_note = label(text, "", 12, ui.MUTED); self._off_note.pack(fill="x")
        return page

    def _build_presets(self) -> None:
        for w in self._presets.winfo_children():
            w.destroy()
        self._chips: dict[Optional[int], Button] = {}
        options = [(None, "No limit")] + [(m, format_minutes(m)) for m in self.settings.custom_timers]
        for i, (mins, text) in enumerate(options):
            chip = Button(self._presets, text, lambda m=mins: self._start(m), size=12, height=32, pad=6)
            chip.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else px(6), 0))
            self._presets.columnconfigure(i, weight=1)
            self._chips[mins] = chip

    def _switch_row(self, parent, title: str, value: bool, command, note: str = "", top: int = 0):
        row = tk.Frame(parent, bg=ui.CARD); row.pack(fill="x", pady=(px(top), 0))
        switch = Switch(row, value, command); switch.pack(side="right")
        text = tk.Frame(row, bg=ui.CARD); text.pack(side="left", fill="x", expand=True)
        label(text, title, 14, semibold=bool(note)).pack(fill="x")
        note_lbl = label(text, note, 12, ui.MUTED)
        if note:
            note_lbl.pack(fill="x")
        return switch, note_lbl

    def _build_settings(self, parent: tk.Misc) -> tk.Frame:
        page = tk.Frame(parent, bg=ui.BG)

        head = tk.Frame(page, bg=ui.BG); head.pack(fill="x", pady=(0, px(14)))
        Button(head, "← Back", lambda: self._show_page("main"), "quiet", height=30, pad=10).pack(side="left")
        label(head, "Settings", 16, semibold=True).pack(side="left", padx=px(8))
        label(head, f"v{VERSION}", 12, ui.MUTED).pack(side="right")

        card = Card(page); card.pack(fill="x"); b = card.body
        self._switch_row(b, "Open when Windows starts", boot_startup_enabled(), set_boot_startup)
        self._switch_row(b, "Keep awake as soon as it opens", self.settings.auto_start, self._set_auto_start, top=14)

        card = Card(page); card.pack(fill="x", pady=(px(10), 0)); b = card.body
        label(b, "Timer buttons", 14, semibold=True).pack(fill="x")
        self._preset_note = label(b, "", 12); self._preset_note.pack(fill="x")
        row = tk.Frame(b, bg=ui.CARD); row.pack(fill="x", pady=(px(10), 0))
        Button(row, "Save", self._save_presets).pack(side="right", padx=(px(8), 0))
        self._preset_field = Field(row, self._save_presets); self._preset_field.pack(side="left", fill="x", expand=True)
        self._show_presets()

        card = Card(page); card.pack(fill="x", pady=(px(10), 0)); b = card.body
        label(b, "Shortcuts", 14, semibold=True).pack(fill="x")
        label(b, "From any app, press the prefix, then the key. While this window is in front, "
                 "the key works on its own.", 12, ui.MUTED, wraplength=px(CONTENT_W - 32)).pack(fill="x", pady=(0, px(8)))
        self._hk_btns: dict[str, Button] = {}
        for name, text in [("leader", "Prefix")] + HOTKEY_ACTIONS:
            r = tk.Frame(b, bg=ui.CARD); r.pack(fill="x", pady=(px(6), 0))
            label(r, text).pack(side="left")
            btn = Button(r, "", lambda n=name: self._begin_capture(n), height=30, min_width=120)
            btn.pack(side="right")
            self._hk_btns[name] = btn
        self._hk_status = label(b, "", 12, ui.ERROR, wraplength=px(CONTENT_W - 32))
        self._hk_status.pack(fill="x", pady=(px(8), 0))
        self._show_hotkeys()
        return page

    def _build_phone(self, parent: tk.Misc) -> tk.Frame:
        page = tk.Frame(parent, bg=ui.BG)

        head = tk.Frame(page, bg=ui.BG); head.pack(fill="x", pady=(0, px(14)))
        Button(head, "← Back", lambda: self._show_page("main"), "quiet", height=30, pad=10).pack(side="left")
        label(head, "Phone remote", 16, semibold=True).pack(side="left", padx=px(8))

        card = Card(page); card.pack(fill="x"); b = card.body
        self._remote_switch, self._remote_note = self._switch_row(
            b, "Control this PC from your phone", self.settings.remote_on, self._set_remote, note=" ")
        self._remote_error = label(b, "", 12, ui.ERROR, wraplength=px(CONTENT_W - 32))

        self._pair_card = Card(page); b = self._pair_card.body
        self._qr_lbl, self._qr_url = tk.Label(b, bg=ui.CARD, bd=0), None
        self._qr_lbl.pack(pady=(0, px(12)))
        for step in ("1.  Put your phone on the same network as this PC.",
                     "2.  Scan the code with its camera and open the link.",
                     "3.  Add the page to your home screen."):
            label(b, step).pack(fill="x", pady=(0, px(4)))
        label(b, "Page won't load? Allow Caffeinated in Windows Firewall. Stopped working later? Scan again, as "
                 "this PC's address may have changed.", 12, ui.MUTED, wraplength=px(CONTENT_W - 32)
              ).pack(fill="x", pady=(px(6), px(12)))
        Button(b, "Disconnect all phones", self._reset_remote).pack(fill="x")
        label(b, "Makes a new code. The old link stops working.", 12, ui.MUTED).pack(fill="x", pady=(px(6), 0))
        return page

    def _build_bar(self, title: str, note: str, button: str, command: Callable[[], None],
                   image: str = "cat") -> tuple[tk.Toplevel, tk.Label]:
        """A hidden always-on-top bar with one button. -> (window, note label)"""
        win = tk.Toplevel(self.root, bg=ui.CARD)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        box = tk.Frame(win, bg=ui.CARD); box.pack(padx=px(16), pady=px(14))
        tk.Label(box, image=self._photos[image], bg=ui.CARD, bd=0).pack(side="left")
        text = tk.Frame(box, bg=ui.CARD); text.pack(side="left", padx=px(14))
        label(text, title, 14, semibold=True).pack(fill="x")
        note_lbl = label(text, note, 12, ui.MUTED); note_lbl.pack(fill="x")
        Button(box, button, command, "primary", height=38).pack(side="left")

        # drag anywhere but the button
        def grab(e): self._grab = (e.x_root - win.winfo_x(), e.y_root - win.winfo_y())
        def drag(e): win.geometry(f"+{e.x_root - self._grab[0]}+{e.y_root - self._grab[1]}")
        for w in (win, box, text, *text.winfo_children(), box.winfo_children()[0]):
            w.bind("<ButtonPress-1>", grab)
            w.bind("<B1-Motion>", drag)
        return win, note_lbl

    # ── Keep awake ─────────────────────────────────────────────────────────

    def _start(self, minutes: Optional[int]) -> None:
        self.enabled   = True
        self.minutes   = minutes
        self.timer_end = None if minutes is None else time.time() + minutes * 60
        self._apply()

    def _set_enabled(self, enabled: bool) -> None:
        if enabled:
            self._start(None)
        else:
            self.enabled, self.minutes, self.timer_end = False, None, None
            self._apply()

    def _start_custom(self) -> None:
        mins = parse_minutes(self._custom.get())
        if mins is None:
            self._show_error(f"Enter a whole number of minutes from 1 to {MAX_MINUTES}.")
            return
        self._custom.set("")
        self.root.focus_set()
        self._start(mins)

    def _apply(self) -> None:
        """Push the current state to Windows, then to the window and tray."""
        self._show_error("")
        try:
            self._awake.set(system=self.enabled,
                            display=self.enabled and self.settings.keep_display_on and not self._blanked)
        except OSError as e:
            self._show_error(f"Windows refused the request: {e.strerror or e}")
        self._refresh()

    def _show_error(self, msg: str) -> None:
        self._error.config(text=msg)
        if msg:
            self._error.pack(fill="x", pady=(px(8), 0))
        else:
            self._error.pack_forget()

    def _tick(self) -> None:
        if self.enabled and self.timer_end is not None and time.time() >= self.timer_end:
            self._set_enabled(False)
            # a tray notice, not a dialog: a dialog would sit there blocking the app
            self._tray.notify("Your PC can go to sleep again.", "Timer finished")
        self._refresh()
        self.root.after(1000, self._tick)

    # ── Screens ────────────────────────────────────────────────────────────

    def _set_keep_display(self, on: bool) -> None:
        self.settings.keep_display_on = on
        self.settings.save()
        self._cancel_blank()
        self._apply()

    def _cancel_blank(self) -> None:
        for job in self._blank_jobs:
            self.root.after_cancel(job)
        self._blank_jobs, self._blanked = [], False

    def _turn_screens_off(self) -> None:
        self._cancel_blank()
        self._blanked = True
        self._apply()
        # Wait for the click or key press that got us here to finish, or its release
        # wakes the screens.
        hwnd = int(self.root.wm_frame(), 16)
        self._blank_jobs = [self.root.after(800, lambda: turn_off_display(hwnd)),
                            self.root.after(6000, self._check_blanked)]

    def _turn_screens_on(self) -> None:
        self._cancel_blank()
        turn_on_display()
        self._apply()

    def _check_blanked(self) -> None:
        if self._blanked and self._screens_on:    # still on, and never went off in between
            self._cancel_blank()
            self._apply()
            self._show_error("Windows didn't turn the screens off.")

    def _on_screens_changed(self, on: bool) -> None:
        came_on, self._screens_on = on and self._screens_on is False, on
        if came_on and self._blanked:             # the user is back
            self._cancel_blank()
            self._apply()

    # ── Cat mode ───────────────────────────────────────────────────────────

    def _set_cat_mode(self, on: bool) -> None:
        if on == self._keyboard.active:
            return
        if on:
            self._end_capture()
            if not self._keyboard.start():
                self._keyboard.stop()
                self._show_error("Windows didn't allow the keyboard to be locked.")
                return
            self._prev_window = _user32.GetForegroundWindow()
            self._show_bar(self._overlay)
            # Take focus: Windows doesn't let us filter keys aimed at an admin window
            self._overlay.focus_force()
        else:
            self._keyboard.stop()
            self._overlay.withdraw()
            if self._prev_window:
                _user32.SetForegroundWindow(self._prev_window)
        self._refresh()
        self._tray.icon = make_cat(64) if on else make_logo(64)

    def _show_bar(self, win: tk.Toplevel, offset: int = 24) -> None:
        win.update_idletasks()
        left, top, right, _ = pointer_work_area(*win.winfo_pointerxy())
        win.geometry(f"+{left + (right - left - win.winfo_reqwidth()) // 2}+{top + px(offset)}")
        win.deiconify()
        ui.style_window(win, rounded=True)
        win.lift()

    # ── Shut down ──────────────────────────────────────────────────────────

    def _toggle_shutdown(self) -> None:
        if self._shutdown_at is None:
            self._begin_shutdown()
        else:
            self._cancel_shutdown()

    def _begin_shutdown(self, from_phone: bool = False) -> None:
        if self._shutdown_at is None:             # a second request doesn't restart the countdown
            self._shutdown_at = time.monotonic() + SHUTDOWN_DELAY
            self._shutdown_from_phone = from_phone
            self._show_bar(self._shutdown_bar, offset=120)      # clear of the cat mode bar
            self._shutdown_tick()

    def _cancel_shutdown(self) -> None:
        self._shutdown_at = None                  # the next tick sees this and stops
        self._shutdown_bar.withdraw()
        self._show_shutdown()

    def _show_shutdown(self) -> None:
        left = self._shutdown_left()
        self._off_btn.set("Shut down" if left is None else "Cancel", "normal" if left is None else "primary")
        if left is None:
            self._off_note.config(text=f"Gives you {SHUTDOWN_DELAY} seconds to cancel")
            return
        when = f"In {left} second{'' if left == 1 else 's'}"
        self._off_note.config(text=when)
        self._shutdown_note.config(text=when + (", asked for from your phone" if self._shutdown_from_phone else ""))

    def _shutdown_left(self) -> Optional[int]:
        return None if self._shutdown_at is None else max(0, int(self._shutdown_at - time.monotonic() + 0.999))

    def _shutdown_tick(self) -> None:
        if self._shutdown_job is not None:
            self.root.after_cancel(self._shutdown_job)
            self._shutdown_job = None
        left = self._shutdown_left()
        if left is None:
            return
        if left > 0:
            self._show_shutdown()
            self._shutdown_job = self.root.after(250, self._shutdown_tick)
            return
        overdue = time.monotonic() - self._shutdown_at
        self._cancel_shutdown()
        if overdue > 5:                           # the PC slept through the countdown; it's in use again
            return
        try:
            shut_down()
        except OSError as e:
            self._show_error(f"Windows didn't shut down: {e}")
            self._open()

    # ── Phone remote ───────────────────────────────────────────────────────

    def _set_remote(self, on: bool) -> None:
        self.settings.remote_on = on
        self.settings.save()
        self._apply_remote()

    def _apply_remote(self) -> None:
        error = ""
        if self.settings.remote_on:
            try:
                self._remote.start()
            except OSError:
                error = f"Another program is using port {PORT}, which the remote needs. Close it, then try again."
        else:
            self._remote.stop()
        self._remote_error.config(text=error)
        if error:
            self._remote_error.pack(fill="x", pady=(px(8), 0))
        else:
            self._remote_error.pack_forget()
        self._refresh_remote()

    def _reset_remote(self) -> None:
        self.settings.remote_token = new_token()
        self.settings.save()
        self._remote.last_seen = None
        self._refresh_remote()

    def _refresh_remote(self) -> None:
        on, ip = self._remote.active, lan_address() if self._remote.active else None
        self._remote_switch.set(on)
        seen = self._remote.last_seen
        self._remote_note.config(text="Off, nothing can connect" if not on
                                 else "This PC isn't on a network" if ip is None
                                 else "Phone connected" if seen and time.monotonic() - seen < 10
                                 else "Ready for your phone")
        url = f"http://{ip}:{PORT}/r/{self.settings.remote_token}/" if ip else None
        if url == self._qr_url:
            return
        self._qr_url = url
        if url:
            self._photos["qr"] = ImageTk.PhotoImage(qr_image(url, px(210)))
            self._qr_lbl.config(image=self._photos["qr"])
            self._pair_card.pack(fill="x", pady=(px(10), 0))
        else:
            self._pair_card.pack_forget()

    def _remote_state(self) -> dict:
        return {"pc": socket.gethostname(), "awake": self.enabled, "minutes": self.minutes, "left": self._remaining(),
                "screens": None if self._screens_on is None else "on" if self._screens_on else "off",
                "cat": self._keyboard.active, "presets": self.settings.custom_timers,
                "shutdown": self._shutdown_left()}

    def _remote_run(self, action: str, value: object) -> bool:
        """Called from a server thread with untrusted input: accept only known actions."""
        if action == "awake" and (value is None or type(value) is int and 1 <= value <= MAX_MINUTES):
            job = lambda: self._start(value)
        elif action == "cat" and type(value) is bool:
            job = lambda: self._set_cat_mode(value)
        elif action in ("stop", "screens_off", "screens_on", "shutdown", "cancel_shutdown") and value is None:
            job = {"stop": lambda: self._set_enabled(False), "screens_off": self._turn_screens_off,
                   "screens_on": self._turn_screens_on, "shutdown": lambda: self._begin_shutdown(from_phone=True),
                   "cancel_shutdown": self._cancel_shutdown}[action]
        else:
            return False
        self._call(job)
        return True

    # ── Shortcuts ──────────────────────────────────────────────────────────

    def _run_action(self, name: str) -> None:
        {"quit":        self._quit,
         "display_off": self._turn_screens_off,
         "toggle":      lambda: self._set_enabled(not self.enabled),
         "cat_mode":    lambda: self._set_cat_mode(True)}[name]()

    def _on_keypress(self, event):
        """Plain action keys while the window is focused (no prefix needed)."""
        if self._capturing is not None:
            return self._on_capture_key(event)
        if isinstance(event.widget, tk.Entry) or event.state & (TK_CTRL | TK_ALT):
            return None
        key = _event_key(event)
        for name, k in self.settings.hotkeys.items():
            if k == key:
                self._run_action(name)
                return "break"
        return None

    def _show_hotkeys(self) -> None:
        leader = self.settings.hotkey_leader
        self._hk_btns["leader"].set(format_combo(leader) if leader else "None", "normal")
        for name, _ in HOTKEY_ACTIONS:
            self._hk_btns[name].set(format_key(self.settings.hotkeys[name]), "normal")

    def _begin_capture(self, name: str) -> None:
        self._end_capture()
        self._capturing = name
        self._hotkeys.rebind()
        self._hk_btns[name].set("Press a key…", "primary")
        self.root.focus_set()

    def _end_capture(self, error: str = "") -> None:
        if self._capturing is None:
            return
        self._capturing = None
        self._show_hotkeys()
        self._hotkeys.rebind()
        if error:                                 # after the rebind has cleared the line
            self.root.after(150, lambda: self._hk_status.config(text=error))

    def _on_capture_key(self, event):
        name = self._capturing
        if event.keysym in ("Control_L", "Control_R", "Alt_L", "Alt_R", "Shift_L", "Shift_R", "Win_L", "Win_R"):
            return "break"                        # wait for the non-modifier key
        key, error = _event_key(event), ""
        if event.keysym == "Escape":
            pass
        elif key is None:
            error = "Use a letter, digit, punctuation key or F1–F12."
        elif name == "leader":
            mods = [m for flag, m in ((TK_CTRL, "ctrl"), (TK_ALT, "alt"), (TK_SHIFT, "shift")) if event.state & flag]
            if mods:
                self.settings.hotkey_leader = "+".join(mods + [key])
            else:
                error = "The prefix needs Ctrl, Alt or Shift, or that key would stop working in every app."
        elif any(k == key and n != name for n, k in self.settings.hotkeys.items()):
            error = f"{format_key(key)} is already used by another shortcut."
        else:
            self.settings.hotkeys[name] = key
        self.settings.save()
        self._end_capture(error)
        return "break"

    # ── Settings page ──────────────────────────────────────────────────────

    def _set_auto_start(self, on: bool) -> None:
        self.settings.auto_start = on
        self.settings.save()

    def _show_presets(self, note: str = "", color: str = ui.MUTED) -> None:
        self._preset_note.config(text=note or f"Up to {MAX_PRESETS}, in minutes, separated by commas", fg=color)
        if color == ui.MUTED:
            self._preset_field.set(", ".join(map(str, self.settings.custom_timers)))

    def _save_presets(self) -> None:
        parts  = [p for p in re.split(r"[,;\s]+", self._preset_field.get()) if p]
        timers = list(dict.fromkeys(parse_minutes(p) for p in parts))
        if not timers or None in timers or len(timers) > MAX_PRESETS:
            self._show_presets(f"Enter 1 to {MAX_PRESETS} whole numbers, each up to {MAX_MINUTES}", ui.ERROR)
            return
        self.settings.custom_timers = timers
        self.settings.save()
        self._build_presets()
        self._refresh()
        self._show_presets("Saved")
        self.root.focus_set()

    # ── Refresh ────────────────────────────────────────────────────────────

    def _remaining(self) -> Optional[int]:
        return None if self.timer_end is None else max(0, int(self.timer_end - time.time() + 0.999))

    def _refresh(self) -> None:
        """Make the window and tray match the state. Cheap; runs every second."""
        on, left = self.enabled, self._remaining()
        self._status.config(text="Keeping your PC awake" if on else "Your PC can sleep as usual",
                            fg=ui.ACCENT if on else ui.MUTED)
        self._clock.config(text="Off" if not on else "On" if left is None else format_clock(left))
        self._toggle.set("Stop" if on else "Keep awake", "normal" if on else "primary")
        for mins, chip in self._chips.items():
            chip.set(kind="primary" if on and mins == self.minutes else "normal")
        self._display_switch.set(self.settings.keep_display_on)
        self._display_note.config(text=self._screens_note())
        self._cat_btn.set("Turn off" if self._keyboard.active else "Turn on")
        self._show_shutdown()
        self._refresh_remote()
        self._refresh_tray(left)

    def _screens_note(self) -> str:
        if self.settings.keep_display_on:
            return "Screens stay lit while your PC is kept awake" if self.enabled else "Applies once you press Keep awake"
        secs = display_timeout_seconds()
        if secs is None:
            return "Windows decides when they turn off"
        if secs == 0:
            return "Windows is set to never turn them off"
        n, unit = (secs // 60, "minute") if secs >= 60 else (secs, "second")
        return f"Windows turns them off after {n} idle {unit}{'' if n == 1 else 's'}"

    # ── Tray ───────────────────────────────────────────────────────────────

    def _build_tray(self) -> None:
        def on_ui(fn: Callable, *args):
            return lambda *_: self._post(fn, *args)
        self._tray_state = None
        self._tray = pystray.Icon(
            name=APP_NAME, icon=make_logo(64), title=APP_NAME,
            menu=pystray.Menu(
                Item("Open", on_ui(self._open), default=True),
                Item("Keep awake", on_ui(lambda: self._set_enabled(not self.enabled)), checked=lambda _: self.enabled),
                Item("Keep screens on", on_ui(lambda: self._set_keep_display(not self.settings.keep_display_on)),
                     checked=lambda _: self.settings.keep_display_on),
                Item("Turn screens off now", on_ui(self._turn_screens_off)),
                Item("Cat mode", on_ui(lambda: self._set_cat_mode(not self._keyboard.active)),
                     checked=lambda _: self._keyboard.active),
                pystray.Menu.SEPARATOR,
                Item("Quit", on_ui(self._quit)),
            ),
        )

    def _refresh_tray(self, left: Optional[int]) -> None:
        if not hasattr(self, "_tray"):
            return                                # first refresh, tray not built yet
        mins  = None if left is None else (left + 59) // 60
        state = (self.enabled, mins, self.settings.keep_display_on, self._keyboard.active)
        if state == self._tray_state:
            return
        self._tray_state = state
        text = "Off" if not self.enabled else "Keeping awake" if mins is None else f"Keeping awake, {mins} min left"
        self._tray.title = f"{APP_NAME}\n{text}" + ("\nKeyboard locked" if self._keyboard.active else "")
        self._tray.update_menu()

    def _open(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    # ── Lifecycle ──────────────────────────────────────────────────────────

    def _quit(self) -> None:
        self._remote.stop()
        self._keyboard.stop()
        self._hotkeys.stop()
        self._awake.close()
        self._tray.stop()
        self.root.destroy()

    def _on_started(self) -> None:
        # These threads call back into Tk, which only works once mainloop is running
        self._tray_thread = threading.Thread(target=self._tray.run, daemon=True, name="tray")
        self._tray_thread.start()
        self._hotkeys.start()
        self._instance.watch(lambda: self._post(self._open))
        self._watcher = DisplayWatcher(lambda on: self._post(self._on_screens_changed, on))
        self._apply_remote()
        if self.settings.auto_start:
            self._start(None)
        self._tick()

    def run(self) -> None:
        self.root.after(0, self._on_started)
        self.root.mainloop()
        self._tray_thread.join(2)                 # let it remove the tray icon


def main() -> None:
    instance = SingleInstance()
    if instance.is_first:
        CaffeinatedApp(instance).run()
    else:
        instance.notify_first()


if __name__ == "__main__":
    main()
