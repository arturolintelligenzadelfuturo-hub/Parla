"""Linux (X11 and Wayland; Debian, Ubuntu, Fedora, Arch, openSUSE...).

Everything here uses ordinary desktop tools started as separate programs:
parecord/pactl (PulseAudio or PipeWire), wl-clipboard/xclip/xsel, notify-send,
xdg-open, and optional key tools (ydotool, xdotool, wtype). Parlà never reads
/dev/input and never creates a virtual keyboard itself.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
from pathlib import Path

from .base import Keyboard, Platform


def _inject_error(msg: str) -> Exception:
    from ..inject import InjectError
    return InjectError(msg)


def _audio_error(msg: str) -> Exception:
    from ..audio import AudioError
    return AudioError(msg)


# --------------------------------------------------------------- keyboard ---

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
            raise _inject_error(f"Unknown key {part!r} in {combo!r}")
        keys.append(KEY_NAMES[part])
    return keys


def session_type() -> str:
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "unknown"


class LinuxKeyboard(Keyboard):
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
        raise _inject_error("no key tool (ydotool / xdotool / wtype): text left on the clipboard")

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
        raise _inject_error("No typing tool available: use output.method = \"paste\"")


# -------------------------------------------------------------- clipboard ---

def clipboard_cmds() -> tuple[list[str] | None, list[str] | None]:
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


SOUNDS = {
    "start": "/usr/share/sounds/freedesktop/stereo/message-new-instant.oga",
    "stop": "/usr/share/sounds/freedesktop/stereo/message.oga",
}


class LinuxPlatform(Platform):
    name = "linux"

    def __init__(self) -> None:
        self._last_notification: str | None = None

    # ------------------------------------------------------------- paths ---
    def config_home(self) -> Path:
        return Path(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"))

    def data_home(self) -> Path:
        return Path(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"))

    def runtime_home(self) -> Path:
        base = os.environ.get("XDG_RUNTIME_DIR")
        if base:
            return Path(base)
        from .. import APP_ID
        path = Path(f"/tmp/{APP_ID}-{os.getuid()}")
        os.makedirs(path, mode=0o700, exist_ok=True)
        return path

    def documents_dir(self) -> Path:
        if shutil.which("xdg-user-dir"):
            try:
                out = subprocess.run(
                    ["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True, timeout=2
                ).stdout.strip()
                if out and out != os.path.expanduser("~"):
                    return Path(out)
            except (OSError, subprocess.SubprocessError):
                pass
        return Path.home() / "Documents"

    def venv_python(self, venv: Path) -> Path:
        return venv / "bin" / "python3"

    def launcher(self) -> list[str] | None:
        return ["/usr/bin/parla"] if os.path.exists("/usr/bin/parla") else None

    # ----------------------------------------------------------- desktop ---
    def session_type(self) -> str:
        return session_type()

    # -- sharing (Condividi) --
    def share_email_command(self, subject: str, text: str, doc: Path | None) -> list[str] | None:
        """xdg-email opens the mail program with the message ready; Parlà sends nothing."""
        if not shutil.which("xdg-email"):
            return None
        cmd = ["xdg-email", "--utf8", "--subject", subject, "--body", (text or "")[:6000]]
        if doc is not None and Path(doc).exists():
            cmd += ["--attach", str(Path(doc).resolve())]
        return cmd

    def copy_file(self, path: Path) -> bool:
        """Copy a file so it can be pasted in a file manager or a chat."""
        uri = Path(path).resolve().as_uri()
        tries = []
        if os.environ.get("WAYLAND_DISPLAY"):
            tries.append((["wl-copy", "--type", "text/uri-list"], uri + "\n"))
        tries += [(["xclip", "-selection", "clipboard", "-t", "x-special/gnome-copied-files"], "copy\n" + uri),
                  (["xclip", "-selection", "clipboard", "-t", "text/uri-list"], uri + "\n")]
        for cmd, data in tries:
            if not shutil.which(cmd[0]):
                continue
            try:
                proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, start_new_session=True)
                proc.stdin.write(data.encode())
                proc.stdin.close()             # the tool stays in the background to serve the paste
                try:
                    if proc.wait(timeout=0.3) != 0:
                        continue               # failed at once (no display...): try the next tool
                except subprocess.TimeoutExpired:
                    pass                       # still serving the clipboard: fine
                return True
            except OSError:
                continue
        return False

    def show_in_folder(self, path: Path) -> None:
        """The file manager on the file's folder, with the file selected when it can."""
        p = Path(path).resolve()
        try:
            r = subprocess.run(["dbus-send", "--session", "--dest=org.freedesktop.FileManager1",
                                "--type=method_call", "/org/freedesktop/FileManager1",
                                "org.freedesktop.FileManager1.ShowItems", f"array:string:{p.as_uri()}", "string:"],
                               capture_output=True, timeout=3, check=False)
            if r.returncode == 0:
                return
        except (OSError, subprocess.SubprocessError):
            pass
        self.open_path(p.parent)

    def stop_old_service(self) -> None:
        """SIGTERM to this user's `parla daemon` (every version handles it and exits cleanly)."""
        subprocess.run(["pkill", "-TERM", "-U", str(os.getuid()), "-f", "--", "-m parla daemon"],
                       capture_output=True)

    def open_path(self, path: Path | str) -> None:
        try:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def notify(self, title: str, body: str, urgency: str = "low", replace: bool = True) -> None:
        if not shutil.which("notify-send"):
            return
        cmd = ["notify-send", "-a", title, "-u", urgency, "-i", "audio-input-microphone", "-p"]
        if replace and self._last_notification:
            cmd += ["-r", self._last_notification]
        cmd += [title, body]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
            if out.returncode == 0 and out.stdout.strip().isdigit():
                self._last_notification = out.stdout.strip()
            elif out.returncode != 0:
                # Older libnotify without --print-id / --replace-id.
                subprocess.run(["notify-send", "-a", title, "-u", urgency, title, body], timeout=2)
        except (OSError, subprocess.SubprocessError):
            pass

    def notifier_tool(self) -> str | None:
        return "notify-send" if shutil.which("notify-send") else None

    def beep(self, kind: str) -> None:
        path = SOUNDS.get(kind)
        player = shutil.which("pw-play") or shutil.which("paplay")
        if not path or not player:
            return
        try:
            subprocess.Popen([player, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    # ------------------------------------------------- clipboard and keys ---
    def clipboard_tool(self) -> str | None:
        cmd, _ = clipboard_cmds()
        return cmd[0] if cmd else None

    def copy(self, text: str) -> None:
        cmd, _ = clipboard_cmds()
        if not cmd:
            raise _inject_error("No clipboard tool found: " + self.install_hint("clipboard"))
        # wl-copy / xclip fork to serve the selection; don't wait for them to exit.
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert proc.stdin
        proc.stdin.write(text.encode("utf-8"))
        proc.stdin.close()
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            pass

    def read_clipboard(self) -> str | None:
        _, cmd = clipboard_cmds()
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

    def keyboard(self) -> Keyboard:
        return LinuxKeyboard()

    # ------------------------------------------------------------- audio ---
    def recorder_command(self, recorder: str, rate: int, device: str = "") -> list[str]:
        from ..audio import SYSTEM_AUDIO

        commands = {
            "parecord": ["parecord", "--raw", "--format=s16le", f"--rate={rate}", "--channels=1"]
            + ([f"--device={device}"] if device else []),
            "arecord": ["arecord", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(rate), "-c", "1"]
            + (["-D", device] if device else []) + ["-"],
            "pw-record": ["pw-record", "--format", "s16", "--rate", str(rate), "--channels", "1"]
            + (["--target", device] if device else []) + ["-"],
        }
        if device == SYSTEM_AUDIO or device.endswith(".monitor"):
            # Only PulseAudio's protocol (also served by pipewire-pulse) knows this alias.
            if not shutil.which("parecord"):
                raise _audio_error("Recording system audio needs parecord: " + self.install_hint("pulse"))
            return commands["parecord"]
        if recorder == "auto":
            for name in ("parecord", "arecord", "pw-record"):
                if shutil.which(name):
                    return commands[name]
            raise _audio_error("No recorder found: " + self.install_hint("recorder"))
        if recorder not in commands:
            raise _audio_error(f"Unknown recorder {recorder!r}")
        if not shutil.which(recorder):
            raise _audio_error(f"Recorder {recorder!r} is not installed")
        return commands[recorder]

    def system_audio_sources(self) -> list[str]:
        """Monitor sources of every audio output (speakers, headphones, Bluetooth, HDMI...).

        Calls often do not play on the *default* output: Telegram, Signal or Teams
        can be set to the headphones while the default is the speakers, and a
        Bluetooth headset becomes a new output when the call starts (hands-free
        profile). Listening to all of them catches the other person anyway.
        Falls back to the default monitor when pactl is not available."""
        from ..audio import SYSTEM_AUDIO, parse_sinks

        if not shutil.which("pactl"):
            return [SYSTEM_AUDIO]
        try:
            out = subprocess.run(["pactl", "list", "short", "sinks"], capture_output=True, text=True,
                                 timeout=3).stdout
        except (OSError, subprocess.SubprocessError):
            return [SYSTEM_AUDIO]
        names = parse_sinks(out)
        return [f"{n}.monitor" for n in names] or [SYSTEM_AUDIO]

    # --------------------------------------------------------------- IPC ---
    def ipc_listen(self, address: Path) -> socket.socket:
        # Bind under a temporary name and rename once listening: whoever sees the
        # socket file can connect to it straight away (no "connection refused" race).
        tmp = address.with_name(address.name + ".new")
        tmp.unlink(missing_ok=True)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(tmp))
        os.chmod(tmp, 0o600)
        srv.listen(8)
        os.replace(tmp, address)
        return srv

    def ipc_connect(self, address: Path, timeout: float) -> socket.socket:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            sock.connect(str(address))
        except (FileNotFoundError, ConnectionRefusedError) as exc:
            sock.close()
            raise ConnectionError("Parlà is not running") from exc
        return sock

    def ipc_close(self, address: Path) -> None:
        address.unlink(missing_ok=True)

    # ---------------------------------------------------------- autostart ---
    # The package installs /etc/xdg/autostart/parla.desktop; a user turns it off with a
    # copy in ~/.config/autostart that says Hidden=true (XDG Autostart specification).
    SYSTEM_AUTOSTART = Path("/etc/xdg/autostart/parla.desktop")

    def _user_autostart(self) -> Path:
        return self.config_home() / "autostart" / "parla.desktop"

    def autostart_enabled(self) -> bool:
        user = self._user_autostart()
        if user.exists():
            text = user.read_text("utf-8", "replace").lower()
            return "hidden=true" not in text.replace(" ", "")
        return self.SYSTEM_AUTOSTART.exists()

    def set_autostart(self, enabled: bool) -> None:
        user = self._user_autostart()
        if enabled:
            if self.SYSTEM_AUTOSTART.exists():
                user.unlink(missing_ok=True)
                return
            body = "[Desktop Entry]\nType=Application\nName=Parlà\nExec=parla daemon\nNoDisplay=true\n"
        else:
            body = "[Desktop Entry]\nType=Application\nName=Parlà\nExec=parla daemon\nHidden=true\n"
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_text(body, "utf-8")

    # ------------------------------------------------------------ install ---
    def install_hint(self, feature: str) -> str:
        from .. import distro
        return distro.install_hint(feature)
