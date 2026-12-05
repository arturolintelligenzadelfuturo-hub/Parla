"""v0.14: the operating-system layer (parla.platforms)."""

import json
import socket
import threading
from pathlib import Path

import pytest

from parla import config, daemon, engine, inject, notify, platforms
from parla.platforms.base import Keyboard, Platform
from parla.platforms.linux import LinuxPlatform
from parla.platforms.windows import WindowsPlatform

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _fresh_platform():
    platforms.reset()
    yield
    platforms.reset()


def test_linux_is_chosen_here():
    assert platforms._make("linux").name == "linux"
    assert platforms._make("win32").name == "windows"
    assert isinstance(platforms.current(), LinuxPlatform)


def test_system_tools_are_only_named_in_platforms():
    """Everything system-specific lives in platforms/: the rest is the same on every OS."""
    words = ("xdg-open", "notify-send", "wl-copy", "xclip", "AF_UNIX", "/usr/bin/parla", "xdg-user-dir",
             "import grp", "os.getuid")
    for path in (ROOT / "src" / "parla").glob("*.py"):
        if path.name == "distro.py":
            continue  # the catalogue of Linux package names, used by platforms/linux.py
        text = path.read_text("utf-8")
        for word in words:
            if path.name == "config.py" and word == "os.getuid":
                continue  # ownership check of the /tmp fallback folder, guarded by os.name
            assert word not in text, f"{word} in {path.name}"


# ------------------------------------------------------------ fake system ---

class FakeKeyboard(Keyboard):
    def __init__(self):
        self.pressed = []

    def press(self, combo):
        self.pressed.append(combo)
        return "fake"


class FakePlatform(Platform):
    name = "fake"

    def __init__(self, tmp):
        self.tmp = tmp
        self.clip = None
        self.kb = FakeKeyboard()
        self.notes = []
        self.opened = []

    def config_home(self):
        return self.tmp / "cfg"

    def data_home(self):
        return self.tmp / "data"

    def runtime_home(self):
        return self.tmp / "run"

    def session_type(self):
        return "fake"

    def copy(self, text):
        self.clip = text

    def read_clipboard(self):
        return self.clip

    def keyboard(self):
        return self.kb

    def notify(self, title, body, urgency="low", replace=True):
        self.notes.append(body)

    def open_path(self, path):
        self.opened.append(str(path))

    def venv_python(self, venv):
        return venv / "py"


def test_the_app_uses_whatever_platform_it_is_given(tmp_path):
    fake = FakePlatform(tmp_path)
    platforms.reset(fake)
    assert config.config_dir() == tmp_path / "cfg" / "parla"
    assert engine.venv_python() == tmp_path / "data" / "parla" / "venv" / "py"
    inj = inject.Injector({"output": {"method": "paste", "restore_clipboard": False}})
    assert inj.deliver("ciao") == "fake"
    assert fake.clip == "ciao " and fake.kb.pressed == ["ctrl+v"]
    notify.notify("pronto")
    assert fake.notes == ["pronto"]
    from parla import gui
    gui.open_path("/x")
    assert fake.opened == ["/x"]


def test_notify_never_raises(tmp_path):
    class Broken(FakePlatform):
        def notify(self, *a, **k):
            raise RuntimeError("boom")

        def beep(self, kind):
            raise RuntimeError("boom")
    platforms.reset(Broken(tmp_path))
    notify.notify("x")
    notify.beep("start")


def test_parla_command_falls_back_to_python(tmp_path):
    platforms.reset(FakePlatform(tmp_path))
    cmd = platforms.parla_command()
    assert cmd[1:] == ["-P", "-m", "parla"]


# ---------------------------------------------------------------- windows ---

def test_windows_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "me"))
    win = WindowsPlatform()
    assert win.config_home() == tmp_path / "Roaming"
    assert win.data_home() == tmp_path / "Local"
    assert win.documents_dir() == tmp_path / "me" / "Documents"
    assert win.venv_python(Path("v")) == Path("v") / "Scripts" / "python.exe"
    assert win.runtime_home().is_dir()


def test_windows_missing_parts_say_so():
    win = WindowsPlatform()
    with pytest.raises(platforms.PlatformError, match="0.15"):
        win.copy("x")
    with pytest.raises(platforms.PlatformError, match="0.15"):
        win.recorder_command("auto", 16000)


class EchoController:
    def handle(self, request):
        return {"ok": True, "result": request}


@pytest.mark.parametrize("plat_cls", [LinuxPlatform, WindowsPlatform])
def test_ipc_round_trip(tmp_path, monkeypatch, plat_cls):
    """The service and the window talk the same way over the Unix socket and the Windows TCP+token."""
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    platforms.reset(plat_cls())
    stop = threading.Event()
    path = config.socket_path()
    t = threading.Thread(target=daemon.serve_socket, args=(EchoController(), path, stop), daemon=True)
    t.start()
    try:
        for _ in range(100):
            if path.exists():
                break
            threading.Event().wait(0.02)
        reply = daemon.send("status", "x", timeout=5)
        assert reply == {"ok": True, "result": {"cmd": "status", "arg": "x"}}
    finally:
        stop.set()
        t.join(3)
    assert not path.exists()
    with pytest.raises(ConnectionError):
        daemon.send("status", timeout=1)


def test_windows_ipc_refuses_a_wrong_token(tmp_path):
    win = WindowsPlatform()
    address = tmp_path / "control"
    srv = win.ipc_listen(address)
    port = int(address.read_text().split()[0])
    try:
        cli = socket.create_connection(("127.0.0.1", port), timeout=2)
        cli.sendall(b"wrong\n" + json.dumps({"cmd": "status"}).encode())
        cli.shutdown(socket.SHUT_WR)
        conn, _ = srv.accept()
        with conn, cli:
            with pytest.raises(platforms.PlatformError):
                win.ipc_receive(conn, srv)
    finally:
        srv.close()


# ---------------------------------------------------------------- autostart ---

def test_linux_autostart_can_be_turned_off_and_on(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    lin = LinuxPlatform()
    monkeypatch.setattr(LinuxPlatform, "SYSTEM_AUTOSTART", tmp_path / "system.desktop")
    (tmp_path / "system.desktop").write_text("[Desktop Entry]\n")
    assert lin.autostart_enabled()
    lin.set_autostart(False)
    assert not lin.autostart_enabled()
    assert "Hidden=true" in (tmp_path / "autostart" / "parla.desktop").read_text()
    lin.set_autostart(True)
    assert lin.autostart_enabled()
    assert not (tmp_path / "autostart" / "parla.desktop").exists()


def test_linux_keyboard_parses_combos():
    from parla.platforms.linux import parse_combo
    assert parse_combo("ctrl+shift+v") == ["KEY_LEFTCTRL", "KEY_LEFTSHIFT", "KEY_V"]
    with pytest.raises(inject.InjectError):
        parse_combo("ctrl+q")
