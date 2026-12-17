"""Operating-system layer: everything Parlà needs from the system goes through here.

The rest of the code (dictation, cleanup, meetings, window) is the same everywhere;
only these pieces change between systems:

- paths: config, data, private runtime folder, documents, the engine venv's Python
- desktop: open a file/folder, notifications and sounds, session type
- clipboard and paste/typing keys
- audio: the command that streams microphone / system audio as raw PCM, the list of outputs
- local IPC between the window/CLI and the background service
- start at login
- how to install a missing piece

`current()` returns the implementation for this computer: LinuxPlatform today,
WindowsPlatform from v0.15 (see windows.py for what is still missing).
"""

from __future__ import annotations

import sys

from .base import Platform, PlatformError

__all__ = ["Platform", "PlatformError", "current", "parla_command", "reset"]

_current: Platform | None = None


def _make(name: str) -> Platform:
    if name.startswith("win"):
        from .windows import WindowsPlatform
        return WindowsPlatform()
    from .linux import LinuxPlatform
    return LinuxPlatform()


def current() -> Platform:
    global _current
    if _current is None:
        _current = _make(sys.platform)
    return _current


def parla_command() -> list[str]:
    """How to start another Parlà process (service, listening logo, doctor) on this system."""
    launcher = current().launcher()
    return list(launcher) if launcher else [sys.executable, "-P", "-m", "parla"]


def reset(platform: Platform | None = None) -> None:
    """Replace (tests) or forget the cached platform."""
    global _current
    _current = platform
