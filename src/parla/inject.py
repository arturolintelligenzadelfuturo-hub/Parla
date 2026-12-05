"""Deliver text to the focused window (X11 and Wayland on Linux).

Strategy (default "paste"): put the text on the clipboard, press the paste
shortcut with an external tool, then restore the old clipboard.
Clipboard + paste handles Italian/French accents on any keyboard layout,
which key-by-key typing through uinput cannot do reliably.

Key tools, only if the user installed them: ydotool -> xdotool (X11) -> wtype
(wlroots). Parlà itself never creates a virtual keyboard; without a tool the
daemon simply leaves the text on the clipboard.
"""

from __future__ import annotations

import time

from .platforms import current as _platform


class InjectError(RuntimeError):
    pass


# The clipboard and key tools are system-specific: see platforms/linux.py (and
# platforms/windows.py). These wrappers keep one place to call (and to replace in tests).

def session_type() -> str:
    return _platform().session_type()


def copy(text: str) -> None:
    _platform().copy(text)


def read_clipboard() -> str | None:
    return _platform().read_clipboard()


class Injector:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.keyboard = _platform().keyboard()
        self.last_text = ""

    def deliver(self, text: str) -> str:
        """Insert text into the focused window. Returns the method used."""
        out = self.cfg["output"]
        if out.get("trailing_space", True) and text and not text.endswith(("\n", " ")):
            text += " "
        self.last_text = text
        method = out["method"]
        if method == "clipboard":
            copy(text)
            return "clipboard"
        if method == "type":
            return self.keyboard.type_text(text)
        previous = read_clipboard() if out.get("restore_clipboard", True) else None
        copy(text)
        time.sleep(0.08)
        used = self.keyboard.press(out.get("paste_keys", "ctrl+v"))
        if previous is not None:
            time.sleep(0.35)  # let the target app read the clipboard first
            copy(previous)
        return used

    def paste_last(self) -> str:
        if not self.last_text:
            return "none"
        copy(self.last_text)
        return self.keyboard.press(self.cfg["output"].get("paste_keys", "ctrl+v"))
