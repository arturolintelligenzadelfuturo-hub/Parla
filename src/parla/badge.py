"""The Parlà logo with its radial bars, floating, while you dictate with the window hidden.

Giorgio (17/12/2026): the only listening indicator is the P logo with the bars around it
that follow the voice (blue = fine, yellow = a bit low, red = nothing heard / too loud).
When you dictate with the keyboard shortcut and the Parlà window is closed or minimised,
this shows the very same logo and bars at the bottom of the screen. It is a borderless
window that never takes the keyboard focus, so the text still goes into the program you
are writing in. While the Parlà window is on screen it stays hidden (no duplicate).

Started by the background service when a dictation starts; it closes by itself when the
text has been delivered.
"""

from __future__ import annotations

import math
import random
import sys
import time
from pathlib import Path

from . import config
from .daemon import send

SIZE = 252                   # square card around the 176 px logo and its bars
SHOW_AFTER_MS = 250          # a quick tap does not flash it
TICK_MS = 40
WINDOW_FRESH_S = 5.0         # the window refreshes its file at least every 0.7 s


def window_file() -> Path:
    """Written by the Parlà window while it is on screen (not minimised)."""
    return config.runtime_dir() / "window.visible"


def window_on_screen() -> bool:
    try:
        return time.time() - window_file().stat().st_mtime <= WINDOW_FRESH_S
    except OSError:
        return False


def place(screen_w: int, screen_h: int, size: int = SIZE, margin: int = 70) -> tuple[int, int]:
    """Bottom centre of the (first) screen; two screens side by side count as two."""
    width = screen_w // 2 if screen_w / max(1, screen_h) > 2.4 else screen_w
    return (width - size) // 2, screen_h - size - margin


def bar_colour(mood: str) -> str:
    from .gui import MOOD_RING, C
    return MOOD_RING.get(mood or "", C["accent"])


class Badge:
    def __init__(self):
        import tkinter as tk

        from . import gui

        self.gui = gui
        self.root = root = tk.Tk(className="parla-badge")
        root.withdraw()
        root.overrideredirect(True)                  # no title bar, never takes the focus
        root.attributes("-topmost", True)
        try:
            root.attributes("-type", "notification")
        except tk.TclError:
            pass
        x, y = place(root.winfo_screenwidth(), root.winfo_screenheight())
        root.geometry(f"{SIZE}x{SIZE}+{x}+{y}")
        C = gui.C
        self.cv = cv = tk.Canvas(root, width=SIZE, height=SIZE, bg=C["bg"], highlightthickness=1,
                                 highlightbackground=C["line"])
        cv.pack()
        c = SIZE / 2
        lx = ly = c - gui.LOGO_PX / 2
        self.logo_box = (lx, ly)
        self._logo = None
        logo = gui.DATA / "logo-tasto.png"
        try:
            self._logo = tk.PhotoImage(file=str(logo))
            cv.create_image(lx, ly, image=self._logo, anchor="nw")
        except tk.TclError:
            cv.create_rectangle(lx, ly, lx + gui.LOGO_PX, ly + gui.LOGO_PX, fill="#1b1b1f", outline="")
        s = gui.LOGO_PX / 512
        self.wave_items = [cv.create_line(0, 0, 1, 1, fill=colour, width=max(1.0, w * s), smooth=True,
                                          capstyle="round", joinstyle="round")
                           for w, colour in gui.WAVE_LAYERS]
        half = gui.LOGO_PX / 2 - 11 + gui.LOGO_BAR_GAP
        self.path = gui.rounded_square_path(c, c, half, 34 + gui.LOGO_BAR_GAP, gui.LOGO_BARS)
        self.bars = [cv.create_line(px, py, px, py, width=3, capstyle="round") for px, py, _nx, _ny in self.path]
        self.amp, self.level, self.phase = gui.WAVE_IDLE, 0.0, 0.0
        self.state, self.mood, self.misses = "recording", "", 0
        self.shown = False
        self._on = None
        root.after(SHOW_AFTER_MS, self._start)
        root.after(0, self.tick)

    # -- visibility: only while the Parlà window is not on screen --
    def _start(self) -> None:
        if self.state == "recording":
            self.shown = True
            self._visible(not window_on_screen())

    def _visible(self, on: bool) -> None:
        if on == self._on:
            return
        self._on = on
        if on:
            self.root.deiconify()
            self.root.attributes("-topmost", True)
        else:
            self.root.withdraw()

    def poll(self) -> None:
        try:
            st = send("status", timeout=1).get("result") or {}
            self.misses = 0
        except (ConnectionError, OSError, ValueError):
            self.misses += 1
            st = {"state": "recording" if self.misses < 20 else "idle"}
        self.state = st.get("state", "idle")
        self.level = float(st.get("level") or 0.0)
        self.mood = st.get("face") or ""

    def tick(self) -> None:
        try:
            self.poll()
            if self.state not in ("recording", "transcribing") or (not self.shown and self.state != "recording"):
                self.root.destroy()
                return
            if self.shown and int(self.phase * 10) % 5 == 0:
                self._visible(not window_on_screen())
            self.draw()
        except Exception:  # noqa: BLE001 - a drawing hiccup must never leave it on screen for ever
            self.misses += 1
            if self.misses > 20:
                self.root.destroy()
                return
        self.root.after(TICK_MS, self.tick)

    def draw(self) -> None:
        gui, cv = self.gui, self.cv
        recording = self.state == "recording"
        target = gui.level_amplitude(self.level) if recording else 16.0
        self.amp += (target - self.amp) * 0.35
        self.phase = (self.phase + (0.55 if recording else 0.25)) % (2 * math.pi * 1000)
        lx, ly = self.logo_box
        s = gui.LOGO_PX / 512
        flat = [v for x, y in gui.wave_points(self.amp, self.phase) for v in (lx + x * s, ly + y * s)]
        for item in self.wave_items:
            cv.coords(item, *flat)
        v = min(1.0, self.level / 0.12) if recording else 0.0
        colour = bar_colour(self.mood) if recording else gui.C["muted"]
        dim = gui.App._dim(colour, 0.45)
        n = len(self.bars)
        for i, (item, (px, py, nx, ny)) in enumerate(zip(self.bars, self.path)):
            a = 2 * math.pi * i / n
            wobble = 0.5 + 0.5 * math.sin(3 * a + self.phase * 1.7) * math.sin(5 * a - self.phase)
            ln = 3 + gui.LOGO_BAR_MAX * v * (0.3 + 0.7 * abs(wobble)) * random.uniform(0.75, 1.0)
            cv.coords(item, px, py, px + nx * ln, py + ny * ln)
            cv.itemconfigure(item, fill=colour if ln > 7 else dim)


def main() -> int:
    try:
        import tkinter  # noqa: F401
    except ImportError:
        from .distro import install_hint
        print("The listening logo needs tkinter: " + install_hint("tk"), file=sys.stderr)
        return 1
    Badge().root.mainloop()
    return 0
