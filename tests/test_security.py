import io
import os
import stat
import tarfile

import pytest

from parla import config, engine


def test_config_file_is_private(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.ensure_user_config()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_runtime_dir_refuses_foreign_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    d = config.runtime_dir()
    assert stat.S_IMODE(d.stat().st_mode) == 0o700


def test_runtime_dir_fixes_open_permissions(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    (tmp_path / "parla").mkdir(mode=0o777)
    os.chmod(tmp_path / "parla", 0o777)
    d = config.runtime_dir()
    assert stat.S_IMODE(d.stat().st_mode) == 0o700


def _tar_with(name: str, kind=tarfile.REGTYPE) -> io.BytesIO:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo(name)
        info.type = kind
        if kind == tarfile.SYMTYPE:
            info.linkname = "/etc/passwd"
        data = b"x"
        info.size = len(data) if kind == tarfile.REGTYPE else 0
        tar.addfile(info, io.BytesIO(data) if kind == tarfile.REGTYPE else None)
    buf.seek(0)
    return buf


@pytest.mark.parametrize("old_python", [False, True])
@pytest.mark.parametrize("name,kind", [("../evil", tarfile.REGTYPE), ("link", tarfile.SYMTYPE)])
def test_bundle_extraction_rejects_unsafe_entries(tmp_path, monkeypatch, name, kind, old_python):
    if old_python:  # Python without tarfile filters: the manual checks must do the job
        monkeypatch.delattr(tarfile, "data_filter", raising=False)
    with tarfile.open(fileobj=_tar_with(name, kind)) as tar:
        with pytest.raises(Exception):
            engine._safe_extract(tar, str(tmp_path))
    assert not (tmp_path.parent / "evil").exists()


def test_faster_whisper_is_pinned():
    assert "<2" in engine.FASTER_WHISPER


def test_bundle_absolute_path_stays_inside(tmp_path):
    dest = tmp_path / "out"
    dest.mkdir()
    with tarfile.open(fileobj=_tar_with("/abs_parla_test")) as tar:
        try:
            engine._safe_extract(tar, str(dest))
        except Exception:
            pass
    assert not os.path.exists("/abs_parla_test")


def test_no_keyboard_access_left():
    """F9 was removed: nothing in Parlà may open /dev/input or create a virtual keyboard."""
    import pathlib
    src = pathlib.Path(__file__).resolve().parent.parent / "src" / "parla"
    assert not (src / "hotkey.py").exists()
    for f in src.glob("*.py"):
        text = f.read_text("utf-8")
        assert "UInput(" not in text and "evdev.InputDevice" not in text, f.name


def test_paste_failure_falls_back_to_clipboard(monkeypatch):
    from parla import audio, daemon, inject

    monkeypatch.setattr(audio, "recorder_command", lambda *a, **k: ["true"])
    cfg = config.defaults()
    cfg["general"]["notifications"] = False
    cfg["audio"]["denoise"] = False
    ctl = daemon.Controller(cfg)
    ctl._target = "focus"
    ctl.backend.transcribe = lambda *a: __import__("parla.stt", fromlist=["Result"]).Result(text="ciao")

    def no_keys(text):
        raise inject.InjectError("no key tool")
    copied = []
    monkeypatch.setattr(ctl.injector, "deliver", no_keys)
    monkeypatch.setattr(inject, "copy", lambda text: copied.append(text))
    monkeypatch.setattr(audio, "is_silence", lambda pcm: False)
    ctl._process(b"\x10\x20" * 32000)
    assert copied and copied[0].startswith("Ciao") and ctl.state == "idle"


# ---------------------------------------------------------------- 0.9.1 ---

def test_engine_lock_is_pinned_and_shipped():
    lines = [l for l in engine.lock_text().splitlines() if l.strip() and not l.startswith("#")]
    assert lines and all("==" in l for l in lines)
    assert any(l.startswith("faster-whisper==1.") for l in lines)
    assert len(engine.lock_id()) == 16


def test_engine_needs_update_follows_stamp(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert engine.needs_update() is False               # no engine yet: install, not update
    py = engine.venv_python()
    py.parent.mkdir(parents=True)
    py.write_text("")
    assert engine.needs_update() is True                # engine from Parlà <= 0.9.0 (no stamp)
    engine.stamp_path().write_text(engine.lock_id() + "\n")
    assert engine.needs_update() is False
    engine.stamp_path().write_text("0000000000000000\n")
    assert engine.needs_update() is True                # new Parlà with other versions


def test_engine_update_never_installs_unpinned_versions(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    engine.venv_python().parent.mkdir(parents=True)
    calls = []

    class P:
        def __init__(self, rc):
            self.returncode, self.stderr, self.stdout = rc, "no wheel", ""

    def fake(args):
        calls.append(args)
        return P(1 if "-r" in args else 0)
    monkeypatch.setattr(engine, "_pip_install", fake)
    with pytest.raises(engine.EngineError):
        engine.update(lambda m: None)
    assert len(calls) == 1 and calls[0][0] == "-r"       # only the pinned list, no "latest" retry
    assert not engine.stamp_path().exists()


def test_engine_update_failure_keeps_old_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    engine.venv_python().parent.mkdir(parents=True)

    class P:
        returncode, stderr, stdout = 1, "offline", ""
    monkeypatch.setattr(engine, "_pip_install", lambda args: P())
    with pytest.raises(engine.EngineError):
        engine.update(lambda m: None)
    assert not engine.stamp_path().exists()             # retried at the next start


def test_update_check(monkeypatch):
    from parla import updates
    import json as _json

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    seen = {}

    def fake_open(req, timeout):
        seen["url"] = req.full_url
        return Resp(_json.dumps({"tag_name": "v9.0.0",
                                 "html_url": "https://evil.example/x"}).encode())
    monkeypatch.setattr(updates.urllib.request, "urlopen", fake_open)
    newer, version, url = updates.check("someone/parla")
    assert newer and version == "9.0.0"
    assert seen["url"] == "https://api.github.com/repos/someone/parla/releases/latest"
    assert url == "https://github.com/someone/parla/releases/latest"   # foreign link ignored
    assert updates.GITHUB_REPO == "arturolintelligenzadelfuturo-hub/Parla"
    monkeypatch.setattr(updates, "GITHUB_REPO", "")
    with pytest.raises(updates.UpdateError):
        updates.check("")                                # no repository configured
    with pytest.raises(updates.UpdateError):
        updates.latest("../../evil")
    assert updates.parse_version("0.10.0") > updates.parse_version("0.9.1")


@pytest.mark.parametrize("fails", [False, True])
def test_daemon_updates_engine_then_restarts(monkeypatch, fails):
    from parla import audio, daemon

    monkeypatch.setattr(audio, "recorder_command", lambda *a, **k: ["true"])
    cfg = config.defaults()
    cfg["general"]["notifications"] = False
    ctl = daemon.Controller(cfg)
    monkeypatch.setattr(engine, "is_installed", lambda: True)
    monkeypatch.setattr(engine, "needs_update", lambda: True)
    updated, killed, loaded = [], [], []

    def upd(log):
        updated.append(1)
        if fails:
            raise engine.EngineError("offline")
    monkeypatch.setattr(engine, "update", upd)
    monkeypatch.setattr(daemon.os, "kill", lambda pid, sig: killed.append(sig))
    monkeypatch.setattr(engine, "in_venv", lambda: True)
    monkeypatch.setattr(daemon, "_download_if_needed", lambda c: loaded.append(1))
    monkeypatch.setattr(ctl.backend, "load", lambda *a, **k: None, raising=False)
    daemon._prepare_engine_locked(ctl)
    assert updated == [1]
    if fails:
        assert killed == [] and loaded == [1]           # old engine keeps working
    else:
        assert killed and loaded == []                  # restart into the updated engine


# ------------------------------------------------------ reviewer fixes ---

def test_launcher_ignores_current_folder():
    import pathlib
    text = (pathlib.Path(__file__).resolve().parent.parent / "packaging/files/parla").read_text()
    assert '-P -m parla' in text and "HF_HUB_DISABLE_TELEMETRY=1" in text


def test_meeting_summary_stays_local(monkeypatch):
    from parla import cleanup, meeting

    sent = []
    monkeypatch.setattr(cleanup, "ollama_generate", lambda *a, **k: sent.append(a[0]) or "{}")
    monkeypatch.setattr(cleanup, "ollama_models", lambda url, timeout=3: ["llama3.2:latest"])
    cfg = config.defaults()
    cfg["cleanup"]["llm"] = False
    cfg["cleanup"]["ollama_url"] = "http://server.lan:11434"
    segs = [meeting.Segment(0.0, "Abbiamo deciso di partire lunedì.")]
    meeting.summarise(segs, "it", cfg)
    assert sent == []                                   # remote Ollama, LLM off: nothing sent
    cfg["cleanup"]["ollama_url"] = "http://localhost:11434"
    meeting.summarise(segs, "it", cfg)
    assert sent == ["http://localhost:11434"]


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://x/y", "http://user:pw@host/", "nohost"])
def test_only_http_urls(url):
    from parla import cleanup, stt

    with pytest.raises(cleanup.OllamaError):
        cleanup.ollama_generate(url, "m", "p")
    with pytest.raises(stt.STTError):
        stt.ServerBackend(url, "m").transcribe(b"RIFF", "it")


def test_socket_rejects_malformed_requests(monkeypatch):
    from parla import audio, daemon

    monkeypatch.setattr(audio, "recorder_command", lambda *a, **k: ["true"])
    cfg = config.defaults()
    cfg["general"]["notifications"] = False
    ctl = daemon.Controller(cfg)
    for payload in (b"[1,2]", b'{"cmd": ["x"]}', b"\xff\xfe"):
        class Conn:
            out = b""
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def settimeout(self, t): pass
            def recv(self, n): return payload
            def sendall(self, data): Conn.out = data
        c = Conn()
        daemon._serve_one(ctl, c)
        assert b'"ok": false' in Conn.out
