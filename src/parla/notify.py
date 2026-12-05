"""Desktop notifications and audio cues (best effort, never fatal)."""

from __future__ import annotations

import shutil
import subprocess

from . import APP_DISPLAY as APP_NAME

_last_id: str | None = None


def notify(body: str, enabled: bool = True, urgency: str = "low", replace: bool = True) -> None:
    """Show a notification; consecutive status updates replace each other."""
    global _last_id
    if not enabled or not shutil.which("notify-send"):
        return
    cmd = ["notify-send", "-a", APP_NAME, "-u", urgency, "-i", "audio-input-microphone", "-p"]
    if replace and _last_id:
        cmd += ["-r", _last_id]
    cmd += [APP_NAME, body]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
        if out.returncode == 0 and out.stdout.strip().isdigit():
            _last_id = out.stdout.strip()
        elif out.returncode != 0 and "-p" in cmd:
            # Older libnotify without --print-id / --replace-id.
            subprocess.run(["notify-send", "-a", APP_NAME, "-u", urgency, APP_NAME, body], timeout=2)
    except (OSError, subprocess.SubprocessError):
        pass


SOUNDS = {
    "start": "/usr/share/sounds/freedesktop/stereo/message-new-instant.oga",
    "stop": "/usr/share/sounds/freedesktop/stereo/message.oga",
}


def beep(kind: str) -> None:
    path = SOUNDS.get(kind)
    player = shutil.which("pw-play") or shutil.which("paplay")
    if not path or not player:
        return
    try:
        subprocess.Popen([player, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass
