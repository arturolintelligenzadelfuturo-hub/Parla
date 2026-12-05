"""Deliver text to the focused window on X11 and Wayland.

Strategy (default "paste"): put the text on the clipboard, press the paste
shortcut with an external tool, then restore the old clipboard.
Clipboard + paste handles Italian/French accents on any keyboard layout,
which key-by-key typing through uinput cannot do reliably.

Key tools, only if the user installed them: ydotool -> xdotool (X11) -> wtype
(wlroots). Parlà itself never creates a virtual keyboard; without a tool the
daemon simply leaves the text on the clipboard.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time


class InjectError(RuntimeError):
    pass


def session_type() -> str:
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "unknown"


# ------------------------------------------------------------- clipboard ---

def _clipboard_cmds() -> tuple[list[str] | None, list[str] | None]:
    """Return (copy_cmd, paste_cmd) for the current session."""
    if session_type() == "wayland" and shutil.which("wl-copy"):
        return ["wl-copy", "--type", "text/plain;charset=utf-8"], ["wl-paste", "--no-newline"]
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard", "-in"], ["xclip", "-selection", "clipboard", "-out"]
    if shutil.which("xsel"):
        return ["xsel", "--clipboard", "--input"], ["xsel", "--clipboard", "--output"]
    if shutil.which("wl-copy"):
        return ["wl-copy"], ["wl-paste", "--no-newline"]
    return None, None


def copy(text: str) -> None:
    cmd, _ = _clipboard_cmds()
    if not cmd:
        raise InjectError("No clipboard tool found: install wl-clipboard (Wayland) or xclip (X11)")
    # wl-copy / xclip fork to serve the selection; don't wait for them to exit.
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert proc.stdin
    proc.stdin.write(text.encode("utf-8"))
    proc.stdin.close()
    try:
        proc.wait(timeout=1.5)
    except subprocess.TimeoutExpired:
        pass


def read_clipboard() -> str | None:
    _, cmd = _clipboard_cmds()
    if not cmd:
        return None
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=1.5)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    try:
        return out.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None  # binary content (e.g. an image): don't try to restore it


# ------------------------------------------------------- virtual keyboard ---

KEY_NAMES = {
    "ctrl": "KEY_LEFTCTRL", "shift": "KEY_LEFTSHIFT", "alt": "KEY_LEFTALT", "super": "KEY_LEFTMETA",
    "v": "KEY_V", "insert": "KEY_INSERT", "enter": "KEY_ENTER",
}
# Linux input event codes, used for ydotool.
KEY_CODES = {"KEY_LEFTCTRL": 29, "KEY_LEFTSHIFT": 42, "KEY_LEFTALT": 56, "KEY_LEFTMETA": 125,
             "KEY_V": 47, "KEY_INSERT": 110, "KEY_ENTER": 28}


def parse_combo(combo: str) -> list[str]:
    keys = []
    for part in combo.lower().replace(" ", "").split("+"):
        if part not in KEY_NAMES:
            raise InjectError(f"Unknown key {part!r} in {combo!r}")
        keys.append(KEY_NAMES[part])
    return keys


class Keyboard:
    """Sends key combos, choosing the best available mechanism."""

    def press(self, combo: str) -> str:
        keys = parse_combo(combo)
        if shutil.which("ydotool"):
            seq = [f"{KEY_CODES[k]}:1" for k in keys] + [f"{KEY_CODES[k]}:0" for k in reversed(keys)]
            if subprocess.run(["ydotool", "key", *seq], capture_output=True).returncode == 0:
                return "ydotool"
        if session_type() == "x11" and shutil.which("xdotool"):
            subprocess.run(["xdotool", "key", "--clearmodifiers", combo.lower()], check=False)
            return "xdotool"
        if shutil.which("wtype"):
            args = []
            mods = [k for k in combo.lower().split("+")[:-1]]
            for m in mods:
                args += ["-M", m]
            args += ["-k", combo.lower().split("+")[-1]]
            for m in reversed(mods):
                args += ["-m", m]
            if subprocess.run(["wtype", *args], capture_output=True).returncode == 0:
                return "wtype"
        raise InjectError("no key tool (ydotool / xdotool / wtype): text left on the clipboard")

    def type_text(self, text: str) -> str:
        if session_type() == "x11" and shutil.which("xdotool"):
            subprocess.run(["xdotool", "type", "--clearmodifiers", "--delay", "4", "--", text], check=False)
            return "xdotool"
        if shutil.which("wtype"):
            if subprocess.run(["wtype", "--", text], capture_output=True).returncode == 0:
                return "wtype"
        if shutil.which("ydotool"):
            subprocess.run(["ydotool", "type", "--", text], check=False)
            return "ydotool"
        raise InjectError("No typing tool available: use output.method = \"paste\"")

    def close(self) -> None:
        pass


class Injector:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.keyboard = Keyboard()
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
