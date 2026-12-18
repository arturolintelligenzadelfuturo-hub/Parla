"""Checks for 0.5.3: model download with percentage, one model at a time,
feedback when nothing is heard, window smoke test."""
import importlib
import sys
import threading
import time
import types
from pathlib import Path
from unittest import mock

import pytest

from parla import audio, config, daemon, stt


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(audio, "recorder_command", lambda *a, **k: ["true"])
    c = config.defaults()
    c["general"]["notifications"] = False
    return c


def fake_faster_whisper(monkeypatch, root_holder, sizes=(300, 300, 400), cached=False):
    """faster_whisper.utils.download_model that writes files in steps."""
    utils = types.ModuleType("faster_whisper.utils")
    utils._MODELS = {"large-v3-turbo": "org/large"}
    state = {"cached": cached, "calls": 0}

    def download_model(name, local_files_only=False, cache_dir=None, **_):
        folder = Path(cache_dir) / "models--org--large"
        if local_files_only:
            if state["cached"]:
                return str(folder)
            raise FileNotFoundError(name)
        state["calls"] += 1
        folder.mkdir(parents=True, exist_ok=True)
        for i, size in enumerate(sizes):
            (folder / f"part{i}").write_bytes(b"x" * size)
            time.sleep(0.6)
        state["cached"] = True
        return str(folder)

    utils.download_model = download_model
    pkg = types.ModuleType("faster_whisper")
    pkg.utils = utils
    monkeypatch.setitem(sys.modules, "faster_whisper", pkg)
    monkeypatch.setitem(sys.modules, "faster_whisper.utils", utils)
    monkeypatch.setattr(stt, "_expected_bytes", lambda name, repo: sum(sizes))
    return state


def test_download_reports_percentage(tmp_path, monkeypatch):
    state = fake_faster_whisper(monkeypatch, None)
    seen = []
    assert stt.cached_model_path("large-v3-turbo", tmp_path) is None
    stt.download_model("large-v3-turbo", tmp_path, seen.append)
    assert seen[-1] == 100 and any(0 < p < 100 for p in seen)
    assert seen == sorted(seen)
    assert stt.cached_model_path("large-v3-turbo", tmp_path) and state["calls"] == 1


def test_prepare_engine_downloads_then_ready(cfg, monkeypatch):
    state = fake_faster_whisper(monkeypatch, None)
    cfg["stt"]["model"] = "large-v3-turbo"
    ctl = daemon.Controller(cfg)
    monkeypatch.setattr(daemon.engine, "is_installed", lambda: True)
    monkeypatch.setattr(daemon.engine, "in_venv", lambda: True)
    ctl.backend.warm_up = lambda: None
    progress = []
    th = threading.Thread(target=daemon._prepare_engine, args=(ctl,))
    th.start()
    while th.is_alive():
        st = ctl.status()
        if st["engine"] == "downloading" and st["progress"] is not None:
            progress.append(st["progress"])
        time.sleep(0.05)
    assert progress and ctl.engine == "ready" and ctl.status()["progress"] is None
    assert state["calls"] == 1
    # Second time: already cached, no new download
    daemon._prepare_engine(ctl)
    assert state["calls"] == 1


def test_set_model_refused_while_preparing(cfg, monkeypatch):
    ctl = daemon.Controller(cfg)
    started = []
    monkeypatch.setattr(daemon, "_prepare_engine", lambda c: started.append(1))
    monkeypatch.setattr(daemon.config, "save_value", lambda *a: None)
    assert ctl.set_model("large-v3-turbo") == "large-v3-turbo"
    assert ctl.engine == "loading" and started == [1]
    with pytest.raises(RuntimeError):
        ctl.set_model("medium")                 # second click while loading
    reply = ctl.handle({"cmd": "model", "arg": "medium"})
    assert reply["ok"] is False and reply["error"]
    ctl.engine = "ready"
    assert ctl.set_model("large-v3-turbo") == "large-v3-turbo" and started == [1]   # same model: no-op
    with pytest.raises(ValueError):
        ctl.set_model("huge")


def test_dictation_feedback_is_visible(cfg):
    ctl = daemon.Controller(cfg)
    ctl._process(b"")
    assert ctl.status()["notice"] and ctl.state == "idle"
    ctl._process(b"\0\0" * 1000)
    assert "breve" in ctl.status()["notice"] or "short" in ctl.status()["notice"]
    ctl._process(b"\0\0" * 32000)
    assert ctl.status()["notice"]
    ctl.engine = "downloading"
    assert ctl.start_dictation("clipboard") == "downloading"
    assert ctl.meeting_start() == "downloading"


def test_window_smoke(cfg, monkeypatch):
    """Build the window with a fake Tk and drive the new parts."""
    tk = mock.MagicMock()
    font = mock.MagicMock()
    font.Font.return_value.measure.return_value = 20
    font.families.return_value = ["Montserrat"]
    tk.font = font

    class Var:
        def __init__(self, value=None):
            self.v = value

        def get(self):
            return self.v

        def set(self, v):
            self.v = v
    tk.StringVar = Var
    monkeypatch.setitem(sys.modules, "tkinter", tk)
    monkeypatch.setitem(sys.modules, "tkinter.font", font)
    gui = importlib.import_module("parla.gui")
    monkeypatch.setattr(gui, "spawn_background", lambda **k: True)
    monkeypatch.setattr(gui.threading, "Thread", mock.MagicMock())
    app = gui.App()
    # 0.15: the precision moved into the ⋯ menu, Parakeet first ("Automatica")
    assert [m for m, _ in gui.PRECISION] == ["parakeet-v3", "small", "medium", "large-v3-turbo"]
    st = {"version": gui.__version__, "state": "idle", "language": "it", "model": "large-v3-turbo", "engine": "downloading",
          "engine_message": "Scarico il modello large-v3-turbo", "progress": 42,
          "last_text": "", "last_error": "", "meeting": None, "notice": ""}
    app.show_status(st)
    pct_calls = [c for c in app.cv.itemconfigure.call_args_list if c.kwargs.get("text") == "42%"]
    assert pct_calls
    sent = []
    app.run = lambda cmd, arg=None: sent.append((cmd, arg))
    app.choose_model("small")                 # refused while downloading
    assert sent == [] and app.flash
    st.update(engine="ready", progress=None)
    app.flash = ""
    app.show_status(st)
    app.choose_model("small")
    assert sent == [("model", "small")]
    for key in ("it", "fr", "qc"):
        assert gui.LABELS["help_btn"][key].endswith("?")


def test_brand_assets_present():
    """Icon, title P and background exist with the sizes the window expects."""
    Image = pytest.importorskip("PIL.Image")
    data = Path(__file__).resolve().parents[1] / "src/parla/data"
    assert Image.open(data / "sfondo.png").size == (552, 698)
    p = Image.open(data / "titolo.png")
    assert p.mode == "RGBA" and 30 < p.height < 70 and p.width > 150
    assert Image.open(data / "parla-128.png").size == (128, 128)


def test_credits_and_donate_link(cfg, monkeypatch):
    """0.12.2: 'Powered by ARTURO' opens the credits; an old PayPal link is replaced."""
    tk = mock.MagicMock()
    font = mock.MagicMock()
    font.Font.return_value.measure.return_value = 20
    font.families.return_value = ["Montserrat"]
    tk.font = font

    class Var:
        def __init__(self, value=None):
            self.v = value

        def get(self):
            return self.v

        def set(self, v):
            self.v = v
    tk.StringVar = Var
    monkeypatch.setitem(sys.modules, "tkinter", tk)
    monkeypatch.setitem(sys.modules, "tkinter.font", font)
    gui = importlib.import_module("parla.gui")
    monkeypatch.setattr(gui, "spawn_background", lambda **k: True)
    monkeypatch.setattr(gui.threading, "Thread", mock.MagicMock())
    app = gui.App()
    app._credits_win = None
    app.show_credits()
    assert (gui.DATA / "crediti.png").exists()
    opened = []
    monkeypatch.setattr(gui, "open_path", opened.append)
    real_hashes = set(gui.OLD_DONATE_HASHES)
    monkeypatch.setattr(gui, "OLD_DONATE_HASHES", {gui._sha256("https://paypal.me/OldHandle")})
    app.cfg["general"]["donate_url"] = "https://paypal.me/OldHandle"
    app.donate()
    assert opened == ["https://www.paypal.com/paypalme/ArturoDelFuturo"]
    for lang in ("it", "fr", "en"):
        assert "2026" in gui.L("credits_copyright", lang) and "ARTURO" in gui.L("credits_license", lang)
    assert "Parl" in app.system_info() and len(gui.COMPONENTS) >= 6
    # Giorgio 18/12: free app; the credits link the PayPal coffee and the YouTube channel (IT/FR)
    texts = [c.kwargs.get("text") for c in tk.Label.call_args_list]
    for lang in ("it", "fr"):
        assert "PayPal" in gui.L("credits_coffee_link", lang) and "YouTube" in gui.L("credits_youtube_link", lang)
    assert gui.L("credits_coffee_link", app.ui) in texts and gui.L("credits_youtube_link", app.ui) in texts
    opened.clear()
    for c in tk.Label.return_value.bind.call_args_list:
        if c.args and c.args[0] == "<Button-1>":
            c.args[1](None)
    assert "https://www.paypal.com/paypalme/ArturoDelFuturo" in opened
    assert "https://www.youtube.com/@ArturoProjectStudio/videos" in opened
    monkeypatch.setattr(gui, "OLD_DONATE_HASHES", real_hashes)  # the short paypal.me form -> new link
    opened.clear()
    app.cfg["general"]["donate_url"] = "https://paypal.me/ArturoDelFuturo"
    app.donate()
    assert opened == ["https://www.paypal.com/paypalme/ArturoDelFuturo"]

