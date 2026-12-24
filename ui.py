"""
Small set of modern-looking Tk widgets (card, button, switch, text field).

Tk has no rounded shapes or anti-aliasing, so shapes are drawn with Pillow and
text is left to Tk, which keeps it crisp. Sizes are in 96-dpi pixels; px() scales.
"""
from __future__ import annotations
import ctypes
import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, Optional
from PIL import Image, ImageDraw, ImageTk

# Dark roast palette, built around the amber of the logo
BG, CARD, RAISED, HOVER = "#171412", "#25201c", "#352d28", "#433933"
TEXT, MUTED             = "#f6f0ea", "#ab9e94"
ACCENT, ACCENT_HOVER    = "#f2a65a", "#f7b979"
ON_ACCENT, ERROR        = "#241505", "#ff8f80"

_SS = 4                     # supersampling factor for smooth edges
_scale = 1.0
_fonts: dict = {}
_images: dict = {}


def enable_dpi_awareness() -> None:
    """Call before creating the Tk root, or Windows stretches the window and blurs it."""
    global _scale
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)
        _scale = ctypes.WinDLL("user32").GetDpiForSystem() / 96
    except (OSError, AttributeError):
        pass                # older Windows: stay at 96 dpi


def px(n: float) -> int:
    return round(n * _scale)


def font(size: int, semibold: bool = False) -> tkfont.Font:
    key = (size, semibold)
    if key not in _fonts:
        _fonts[key] = tkfont.Font(family="Segoe UI Semibold" if semibold else "Segoe UI", size=-px(size))
    return _fonts[key]


def label(parent: tk.Misc, text: str = "", size: int = 13, color: str = TEXT,
          semibold: bool = False, **kw) -> tk.Label:
    return tk.Label(parent, text=text, font=font(size, semibold), bg=parent["bg"], fg=color,
                    bd=0, padx=0, pady=0, anchor="w", justify="left", **kw)


def _rounded(w: int, h: int, r: int, fill: str, bg: str, outline: str = "") -> ImageTk.PhotoImage:
    key = (w, h, r, fill, bg, outline)
    if key not in _images:
        img = Image.new("RGB", (w * _SS, h * _SS), bg)
        ImageDraw.Draw(img).rounded_rectangle(
            [0, 0, w * _SS - 1, h * _SS - 1], radius=r * _SS, fill=fill,
            outline=outline or None, width=px(2) * _SS if outline else 0)
        _images[key] = ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))
    return _images[key]


class Card(tk.Frame):
    """Rounded panel. Put content in .body."""

    def __init__(self, parent: tk.Misc, pad: int = 16):
        super().__init__(parent, bg=parent["bg"])
        self._bg = tk.Label(self, bd=0, bg=parent["bg"])
        self._bg.place(x=0, y=0, relwidth=1, relheight=1)
        self.body = tk.Frame(self, bg=CARD)
        self.body.pack(fill="both", expand=True, padx=px(pad), pady=px(pad))
        self.bind("<Configure>", self._redraw)

    def _redraw(self, e) -> None:
        if e.width > 1 and e.height > 1:
            self._bg.config(image=_rounded(e.width, e.height, px(12), CARD, self["bg"]))


class _Control(tk.Canvas):
    """Shared hover / press / keyboard-focus handling."""

    def __init__(self, parent: tk.Misc, width: int, height: int, command: Callable[[], None]):
        super().__init__(parent, width=width, height=height, bg=parent["bg"],
                         highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self._command, self._hover = command, False
        self.bind("<Enter>",           lambda _: self._set_hover(True))
        self.bind("<Leave>",           lambda _: self._set_hover(False))
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>",         lambda _: self._draw())
        self.bind("<FocusOut>",        lambda _: self._draw())
        self.bind("<Configure>",       lambda _: self._draw())
        for key in ("<space>", "<Return>"):
            self.bind(key, self._on_activate_key)

    def _set_hover(self, on: bool) -> None:
        self._hover = on
        self._draw()

    def _on_release(self, e) -> None:
        if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self._command()

    def _on_activate_key(self, _):
        self._command()
        return "break"

    def _size(self) -> tuple[int, int]:
        w, h = self.winfo_width(), self.winfo_height()
        return (w, h) if w > 1 else (int(self["width"]), int(self["height"]))

    def _focused(self) -> bool:
        return self.focus_get() is self if self.winfo_exists() else False

    def _draw(self) -> None:
        raise NotImplementedError


class Button(_Control):
    """kind: 'primary' (amber), 'normal', or 'quiet' (no fill until hovered)."""

    def __init__(self, parent: tk.Misc, text: str, command: Callable[[], None], kind: str = "normal",
                 height: int = 34, size: int = 13, min_width: int = 0, pad: int = 14):
        self._text, self._kind, self._font = text, kind, font(size, kind == "primary")
        self._pad = px(pad)
        super().__init__(parent, max(px(min_width), self._font.measure(text) + 2 * self._pad), px(height), command)
        self._draw()

    def set(self, text: Optional[str] = None, kind: Optional[str] = None) -> None:
        if (text or self._text, kind or self._kind) == (self._text, self._kind):
            return
        self._text, self._kind = text or self._text, kind or self._kind
        self._draw()

    def _draw(self) -> None:
        w, h = self._size()
        fill, hover, fg = {
            "primary": (ACCENT, ACCENT_HOVER, ON_ACCENT),
            "normal":  (RAISED, HOVER, TEXT),
            "quiet":   (self["bg"], RAISED, MUTED),
        }[self._kind]
        ring = TEXT if self._focused() else ""
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=_rounded(w, h, px(8), hover if self._hover else fill, self["bg"], ring))
        self.create_text(w // 2, h // 2, text=self._text, font=self._font, fill=fg)


class Switch(_Control):
    """On/off switch. command(new_value) runs when the user flips it."""

    def __init__(self, parent: tk.Misc, value: bool, command: Callable[[bool], None]):
        self.value = value
        super().__init__(parent, px(42), px(24), lambda: self._flip(command))
        self._draw()

    def _flip(self, command: Callable[[bool], None]) -> None:
        self.set(not self.value)
        command(self.value)

    def set(self, value: bool) -> None:
        if value != self.value:
            self.value = value
            self._draw()

    def _draw(self) -> None:
        w, h = self._size()
        track = (ACCENT_HOVER if self._hover else ACCENT) if self.value else (HOVER if self._hover else RAISED)
        gap  = px(4)
        knob = h - 2 * gap
        x    = w - gap - knob if self.value else gap
        self.delete("all")
        self.create_image(0, 0, anchor="nw",
                          image=_rounded(w, h, h // 2, track, self["bg"], TEXT if self._focused() else ""))
        self.create_image(x, gap, anchor="nw",
                          image=_rounded(knob, knob, knob // 2, ON_ACCENT if self.value else MUTED, track))


class Field(tk.Frame):
    """Rounded single-line text field. Enter runs `command`."""

    def __init__(self, parent: tk.Misc, command: Callable[[], None], width: int = 0, justify: str = "left"):
        super().__init__(parent, bg=parent["bg"], height=px(34), width=px(width) if width else px(60))
        self.pack_propagate(False)
        self._bg = tk.Label(self, bd=0, bg=parent["bg"])
        self._bg.place(x=0, y=0, relwidth=1, relheight=1)
        self.entry = tk.Entry(self, font=font(13), bg=RAISED, fg=TEXT, insertbackground=TEXT, justify=justify,
                              selectbackground=ACCENT, selectforeground=ON_ACCENT, relief="flat", bd=0,
                              highlightthickness=0)
        self.entry.pack(fill="both", expand=True, padx=px(10), pady=px(6))
        self.entry.bind("<Return>", lambda _: command())
        for ev in ("<FocusIn>", "<FocusOut>"):
            self.entry.bind(ev, lambda _: self._redraw())
        self.bind("<Configure>", lambda _: self._redraw())

    def get(self) -> str:
        return self.entry.get().strip()

    def set(self, text: str) -> None:
        self.entry.delete(0, "end")
        self.entry.insert(0, text)

    def _redraw(self) -> None:
        w, h = self.winfo_width(), self.winfo_height()
        if w > 1 and h > 1:
            ring = ACCENT if self.focus_get() is self.entry else ""
            self._bg.config(image=_rounded(w, h, px(8), RAISED, self["bg"], ring))


def style_window(win: tk.Misc, rounded: bool = False) -> None:
    """Match the title bar to the app (Windows 10 2004+ / 11; ignored elsewhere)."""
    win.update_idletasks()
    hwnd = ctypes.c_void_p(int(win.wm_frame(), 16))
    dwm = ctypes.WinDLL("dwmapi")
    r, g, b = (int(BG[i:i + 2], 16) for i in (1, 3, 5))
    attrs = {20: 1, 35: r | g << 8 | b << 16}       # dark mode, caption colour
    if rounded:
        attrs[33] = 2                               # rounded corners on borderless windows
    for attr, val in attrs.items():
        dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(ctypes.c_int(val)), 4)
