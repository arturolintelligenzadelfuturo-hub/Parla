"""The interface every operating system implements (see __init__.py)."""

from __future__ import annotations

import socket
from pathlib import Path


class PlatformError(RuntimeError):
    pass


class Keyboard:
    """Presses key combos / types text in the focused window (optional tools)."""

    def press(self, combo: str) -> str:
        raise NotImplementedError

    def type_text(self, text: str) -> str:
        raise NotImplementedError

    def close(self) -> None:
        pass


class Platform:
    name = "base"

    # ------------------------------------------------------------- paths ---
    def config_home(self) -> Path:
        """Folder that holds Parlà's config folder (~/.config on Linux)."""
        raise NotImplementedError

    def data_home(self) -> Path:
        """Folder that holds Parlà's data folder: engine venv, models, logs."""
        raise NotImplementedError

    def runtime_home(self) -> Path:
        """Private per-user folder for the control endpoint and window position."""
        raise NotImplementedError

    def documents_dir(self) -> Path:
        return Path.home() / "Documents"

    def venv_python(self, venv: Path) -> Path:
        """Python executable inside a venv."""
        raise NotImplementedError

    def launcher(self) -> list[str] | None:
        """Installed command that starts Parlà (None: run this Python with -m parla)."""
        return None

    # ----------------------------------------------------------- desktop ---
    def session_type(self) -> str:
        raise NotImplementedError

    def open_path(self, path: Path | str) -> None:
        raise NotImplementedError

    def notify(self, title: str, body: str, urgency: str = "low", replace: bool = True) -> None:
        """Best effort, never raises."""

    def beep(self, kind: str) -> None:
        """Best effort, never raises."""

    def notifier_tool(self) -> str | None:
        """Name of the notification tool, None if missing, "" if nothing to check (doctor)."""
        return ""

    # ------------------------------------------------- clipboard and keys ---
    def clipboard_tool(self) -> str | None:
        """Name of the clipboard mechanism, None if there is none (for `parla doctor`)."""
        raise NotImplementedError

    def copy(self, text: str) -> None:
        raise NotImplementedError

    def read_clipboard(self) -> str | None:
        raise NotImplementedError

    def keyboard(self) -> Keyboard:
        return Keyboard()

    # ------------------------------------------------------------- audio ---
    def recorder_command(self, recorder: str, rate: int, device: str = "") -> list[str]:
        """Command that writes raw s16le mono PCM at `rate` to stdout until killed.

        `device` is "" (default microphone), audio.SYSTEM_AUDIO (what the speakers play)
        or a name from system_audio_sources(). On systems without such tools the
        platform ships its own small capture helper and returns the command for it.
        """
        raise NotImplementedError

    def system_audio_sources(self) -> list[str]:
        """Devices to record for "the other people in the call": every audio output."""
        raise NotImplementedError

    # --------------------------------------------------------------- IPC ---
    def ipc_listen(self, address: Path) -> socket.socket:
        """Bound, listening stream socket reachable only by this user."""
        raise NotImplementedError

    def ipc_connect(self, address: Path, timeout: float) -> socket.socket:
        """Connected socket; ConnectionError when the service is not running."""
        raise NotImplementedError

    def ipc_receive(self, conn: socket.socket, server: socket.socket) -> bytes:
        """Read one request sent by a client of ipc_connect()."""
        return conn.recv(65536)

    # -- sharing notes and texts (the Condividi button) --
    def share_email_command(self, subject: str, text: str, doc: Path | None) -> list[str] | None:
        """Command that opens the user's mail program with the message ready, or None."""
        return None

    def copy_file(self, path: Path) -> bool:
        """Put a file (not its text) on the clipboard; False when not possible."""
        return False

    def show_in_folder(self, path: Path) -> None:
        self.open_path(Path(path).parent)

    def stop_old_service(self) -> None:
        """Ask this user's running Parlà service to exit (SIGTERM-like). Default: nothing."""

    def ipc_close(self, address: Path) -> None:
        """Clean up after ipc_listen's socket is closed."""

    # ---------------------------------------------------------- autostart ---
    def autostart_enabled(self) -> bool:
        raise NotImplementedError

    def set_autostart(self, enabled: bool) -> None:
        raise NotImplementedError

    # ------------------------------------------------------------ install ---
    def install_hint(self, feature: str) -> str:
        """How to install what `feature` needs (see distro.PACKAGES for the features)."""
        return ""
