"""Windows 10/11 — skeleton for v0.15.

Done here: paths, opening files, the venv layout, local IPC, start at login.
Still to write for v0.15 (each method below raises PlatformError until then):
- clipboard and Ctrl+V: Win32 clipboard API + SendInput (ctypes, no extra package)
- audio: a small capture helper (`python -m parla.wincapture`) that streams the
  microphone, or the WASAPI loopback of the speakers for meetings, as raw PCM on
  stdout, so audio.Recorder stays the same on every system
- notifications: Windows toast; sounds: winsound
"""

from __future__ import annotations

import os
import secrets
import socket
import sys
from pathlib import Path

from .base import Platform, PlatformError

_TODO = "not available on Windows yet (planned for Parlà 0.15)"


class _ServerSocket(socket.socket):
    """Listening socket that remembers the token clients must send first."""
    parla_token = ""


class WindowsPlatform(Platform):
    name = "windows"

    # ------------------------------------------------------------- paths ---
    def config_home(self) -> Path:
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")

    def data_home(self) -> Path:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")

    def runtime_home(self) -> Path:
        path = self.data_home() / "Temp"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def documents_dir(self) -> Path:
        return Path(os.environ.get("USERPROFILE") or Path.home()) / "Documents"

    def venv_python(self, venv: Path) -> Path:
        return venv / "Scripts" / "python.exe"

    def launcher(self) -> list[str] | None:
        return None  # the installer will add parla.exe; until then: python -m parla

    # ----------------------------------------------------------- desktop ---
    def session_type(self) -> str:
        return "windows"

    def open_path(self, path: Path | str) -> None:
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]  # Windows only
        except (OSError, AttributeError):
            pass

    # notify() and beep(): the base class does nothing, which is acceptable until 0.15.

    # ------------------------------------------------- clipboard and keys ---
    def clipboard_tool(self) -> str | None:
        return None

    def copy(self, text: str) -> None:
        raise PlatformError("clipboard " + _TODO)

    def read_clipboard(self) -> str | None:
        return None

    # ------------------------------------------------------------- audio ---
    def recorder_command(self, recorder: str, rate: int, device: str = "") -> list[str]:
        raise PlatformError("recording " + _TODO)

    def system_audio_sources(self) -> list[str]:
        return []

    # --------------------------------------------------------------- IPC ---
    # No AF_UNIX for us on Windows: TCP on 127.0.0.1, random port. The port and a
    # random token are written to `address` (in the user's private AppData folder);
    # the service only answers requests that start with that token.
    def ipc_listen(self, address: Path) -> socket.socket:
        srv = _ServerSocket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(8)
        token = secrets.token_hex(16)
        address.write_text(f"{srv.getsockname()[1]} {token}\n", "utf-8")
        srv.parla_token = token
        return srv

    def ipc_connect(self, address: Path, timeout: float) -> socket.socket:
        try:
            port, token = address.read_text("utf-8").split()
            sock = socket.create_connection(("127.0.0.1", int(port)), timeout=timeout)
        except (OSError, ValueError) as exc:
            raise ConnectionError("Parlà is not running") from exc
        sock.sendall(token.encode("ascii") + b"\n")
        return sock

    def ipc_receive(self, conn: socket.socket, server: socket.socket) -> bytes:
        import hmac

        data = b""
        while b"\n" not in data and len(data) < 65536:
            chunk = conn.recv(65536)
            if not chunk:
                break
            data += chunk
        token, _, rest = data.partition(b"\n")
        expected = getattr(server, "parla_token", "").encode("ascii")
        if not expected or not hmac.compare_digest(token.strip(), expected):
            raise PlatformError("bad token")
        while len(rest) < 65536:  # the client shuts down its side after the request
            chunk = conn.recv(65536)
            if not chunk:
                break
            rest += chunk
        return rest

    def ipc_close(self, address: Path) -> None:
        address.unlink(missing_ok=True)

    # ---------------------------------------------------------- autostart ---
    RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

    def _autostart_command(self) -> str:
        return f'"{sys.executable}" -m parla daemon'

    def autostart_enabled(self) -> bool:
        try:
            import winreg  # type: ignore[import-not-found]
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.RUN_KEY) as key:
                winreg.QueryValueEx(key, "Parla")
            return True
        except (ImportError, OSError):
            return False

    def set_autostart(self, enabled: bool) -> None:
        import winreg  # type: ignore[import-not-found]
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, "Parla", 0, winreg.REG_SZ, self._autostart_command())
            else:
                try:
                    winreg.DeleteValue(key, "Parla")
                except OSError:
                    pass

    # ------------------------------------------------------------ install ---
    def install_hint(self, feature: str) -> str:
        return "reinstall Parlà (the Windows installer includes everything)"
