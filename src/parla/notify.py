"""Desktop notifications and audio cues (best effort, never fatal).

The system-specific part (the Linux notification and sound tools) lives in platforms/.
"""

from __future__ import annotations

from . import APP_DISPLAY as APP_NAME
from .platforms import current as _platform


def notify(body: str, enabled: bool = True, urgency: str = "low", replace: bool = True) -> None:
    """Show a notification; consecutive status updates replace each other."""
    if not enabled:
        return
    try:
        _platform().notify(APP_NAME, body, urgency=urgency, replace=replace)
    except Exception:
        pass


def beep(kind: str) -> None:
    try:
        _platform().beep(kind)
    except Exception:
        pass
