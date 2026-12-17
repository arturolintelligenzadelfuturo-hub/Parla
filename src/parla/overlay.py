"""Small floating indicator shown while dictating with the Parlà window closed or minimised.

Started by the background service when recording begins. When the Parlà window is on
screen it stays hidden: the window already shows everything (logo, bars, colours) and two
indicators would be a duplicate. When you dictate with the window minimised (keyboard
shortcut into another program) it appears at the bottom of the screen under the mouse
pointer, in the 0.15 look: midnight blue, the logo's wave in the colour of how your voice
arrives (blue = fine, yellow = a bit low, red = nothing heard / too loud), grey while it
transcribes. It appears only after a short delay, so a quick tap does not flash it.
"""

from __future__ import annotations

import math
import re
import subprocess
import sys
from pathlib import Path

from .daemon import send

W, H = 172, 30                               # small and compact
BG, BORDER = "#0a1020", "#2a3754"           # midnight blue, like the 0.15 window
# glow, middle, core of the wave, by how the voice arrives (same colours as the window)
MOOD_WAVE = {
    "good": ("#123b52", "#40d2e3", "#d6fbff"),
    "weak": ("#4a3c12", "#f7c948", "#fff3c4"),
    "bad": ("#4a1620", "#ff4d5e", "#ffd6da"),
}
WAVE = MOOD_WAVE["good"]
BUSY = ("#2a3754", "#9fb0cf", "#e6ecf8")     # grey-blue while transcribing
DOT_ON, DOT_OFF = "#ff4d5e", "#3a1a22"
SHOW_AFTER_MS = 250
TICK_MS = 40
POINTS = 44
FOLLOW_EVERY = 5          # ticks (~0.2 s) between checks of where the Parlà window is
DOUBT_LINGER_MS = 3000    # keep the yellow "not sure" dot this long after the text arrives


# ---------------------------------------------------------------- position --
def parse_monitors(text: str) -> list[tuple[int, int, int, int, bool]]:
    """Monitors from `xrandr --listmonitors`: (x, y, width, height, primary)."""
    mons = []
    for line in text.splitlines():
        m = re.search(r"(\d+)/\d+x(\d+)/\d+\+(-?\d+)\+(-?\d+)", line)
        if m:
            w, h, x, y = (int(v) for v in m.groups())
            mons.append((x, y, w, h, "*" in line.split()[1] if len(line.split()) > 1 else False))
    return mons


def monitors(screen_w: int, screen_h: int) -> list[tuple[int, int, int, int, bool]]:
    try:
        out = subprocess.run(["xrandr", "--listmonitors"], capture_output=True, text=True, timeout=2).stdout
        mons = parse_monitors(out)
        if mons:
            return mons
    except (OSError, subprocess.SubprocessError):
        pass
    if screen_w / max(1, screen_h) > 2.4:          # most likely two screens side by side
        half = screen_w // 2
        return [(0, 0, half, screen_h, True), (half, 0, screen_w - half, screen_h, False)]
    return [(0, 0, screen_w, screen_h, True)]


def _monitor_at(mons, px: int, py: int):
    for m in mons:
        x, y, w, h, _ = m
        if x <= px < x + w and y <= py < y + h:
            return m
    return None


def overlay_position(window, mons, pointer, w: int = W, h: int = H, gap: int = 14) -> tuple[int, int]:
    """Top-left corner for the overlay.

    window: (x, y, width, height) of the Parlà window or None.
    mons: list of (x, y, width, height, primary). pointer: (x, y)."""
    if window:
        wx, wy, ww, wh = window
        mon = _monitor_at(mons, wx + ww // 2, wy + wh // 2) or _monitor_at(mons, wx, wy)
        x, y = wx + (ww - w) // 2, wy + wh + gap
        if mon:
            mx, my, mw, mh, _ = mon
            if y + h > my + mh:                     # no room below: inside the bottom of the window
                y = min(wy + wh, my + mh) - h - gap
            x = max(mx, min(x, mx + mw - w))
            y = max(my, y)
        return x, y
    mon = (_monitor_at(mons, *pointer) if pointer else None) \
        or next((m for m in mons if m[4]), None) or (mons[0] if mons else (0, 0, 1920, 1080, True))
    mx, my, mw, mh, _ = mon
    return mx + (mw - w) // 2, my + mh - h - 80


WINDOW_FRESH_S = 5.0     # the window refreshes its file at least every 0.7 s; older = closed or crashed


def read_window_file() -> tuple[int, int, int, int] | None:
    """Where the Parlà window is, or None when it is closed, minimised or gone (stale file)."""
    import time

    from .gui import window_file   # imports nothing graphical
    try:
        path = Path(window_file())
        if time.time() - path.stat().st_mtime > WINDOW_FRESH_S:
            return None
        x, y, w, h = (int(v) for v in path.read_text().split())
        return (x, y, w, h) if w > 50 and h > 50 else None
    except (OSError, ValueError):
        return None


# ----------------------------------------------------------------- overlay --
class Overlay:
    def __init__(self):
        import tkinter as tk

        self.root = root = tk.Tk(className="parla-overlay")
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        try:
            root.attributes("-type", "notification")
        except tk.TclError:
            pass
        try:
            pointer = root.winfo_pointerxy()
        except tk.TclError:
            pointer = None
        self.mons = monitors(root.winfo_screenwidth(), root.winfo_screenheight())
        self.window = read_window_file()
        self.pos = overlay_position(self.window, self.mons, pointer)
        root.geometry(f"{W}x{H}+{self.pos[0]}+{self.pos[1]}")
        self.cv = cv = tk.Canvas(root, width=W, height=H, bg=BG, highlightthickness=1,
                                 highlightbackground=BORDER)
        cv.pack()
        self.dot = cv.create_oval(9, H // 2 - 3, 15, H // 2 + 3, fill=DOT_ON, outline="")
        flat = [0, 0] * POINTS
        self.lines = [cv.create_line(*flat, fill=c, width=wd, smooth=True, capstyle="round")
                      for c, wd in zip(WAVE, (5, 2.5, 1))]
        self.mood = "good"
        self.linger = 0
        self.amp = 0.0
        self.level = 0.0
        self.phase = 0.0
        self.state = "recording"
        self.t = 0
        self.shown = False
        self.misses = 0
        root.after(SHOW_AFTER_MS, self.show)
        root.after(0, self.tick)

    def show(self) -> None:
        if self.state == "recording":
            self.shown = True
            self._visible(read_window_file() is None)

    def _visible(self, on: bool) -> None:
        """On screen only while the Parlà window is not (no duplicate indicator)."""
        if on == getattr(self, "_on", None):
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
        self.face_mood = st.get("face") or ""

    def follow(self) -> None:
        """Hide while the Parlà window is on screen; otherwise stay at the bottom of the screen."""
        win = read_window_file()
        if self.shown:
            self._visible(win is None)
        if win is not None or self.window is None:
            self.window = win
            return
        self.window = None
        try:
            self.mons = monitors(self.root.winfo_screenwidth(), self.root.winfo_screenheight())
            pointer = self.root.winfo_pointerxy()
        except Exception:      # noqa: BLE001 - keep the old place
            return
        pos = overlay_position(None, self.mons, pointer)
        if pos != self.pos:
            self.pos = pos
            self.root.geometry(f"+{pos[0]}+{pos[1]}")

    def tick(self) -> None:
        self.poll()
        active = self.state in ("recording", "transcribing")
        if not active and self.shown and self.face_mood == "doubt" and self.linger < DOUBT_LINGER_MS:
            # the text has arrived but the engine was unsure: a yellow dot for a moment
            self.linger += TICK_MS
            self.cv.itemconfigure(self.dot, fill=MOOD_WAVE["weak"][1])
            self.amp += (0.05 - self.amp) * 0.35
            for item, colour in zip(self.lines, BUSY):
                self.cv.coords(item, *wave_points(self.amp, self.phase))
                self.cv.itemconfigure(item, fill=colour)
            self.root.after(TICK_MS, self.tick)
            return
        if not active or (not self.shown and self.state != "recording"):
            self.root.destroy()
            return
        self.t += 1
        if self.t % FOLLOW_EVERY == 0:
            self.follow()
        recording = self.state == "recording"
        colours = MOOD_WAVE[mood_group(self.face_mood)] if recording else BUSY
        self.cv.itemconfigure(self.dot, fill=(DOT_ON if (self.t // 12) % 2 == 0 else DOT_OFF)
                              if recording else BUSY[1])
        target = (0.08 + 0.92 * min(1.0, self.level * 1.4)) if recording else 0.25
        self.amp += (target - self.amp) * 0.35
        self.phase += 0.45 if recording else 0.25
        for item, colour in zip(self.lines, colours):
            self.cv.coords(item, *wave_points(self.amp, self.phase))
            self.cv.itemconfigure(item, fill=colour)
        self.root.after(TICK_MS, self.tick)


def mood_group(mood: str) -> str:
    """Giorgio's colours: blue = the voice arrives well, yellow = a bit low,
    red = nothing heard (for a while) or too loud. A short pause stays blue."""
    if mood == "weak":
        return "weak"
    if mood in ("silent", "loud"):
        return "bad"
    return "good"


def wave_points(amp: float, phase: float, x0: int = 26, x1: int = W - 10, cy: int = H // 2) -> list[float]:
    """Sine wave with a bell-shaped envelope, like the one in the logo."""
    pts = []
    top = (H // 2 - 4) * amp
    for i in range(POINTS):
        t = i / (POINTS - 1)
        env = math.exp(-((t - 0.5) / 0.28) ** 2)
        y = cy - top * env * math.sin(t * 2 * math.pi * 3 + phase)
        pts += [x0 + t * (x1 - x0), y]
    return pts


def main() -> int:
    try:
        import tkinter  # noqa: F401
    except ImportError:
        from .distro import install_hint
        print("The overlay needs tkinter: " + install_hint("tk"), file=sys.stderr)
        return 1
    Overlay().root.mainloop()
    return 0
