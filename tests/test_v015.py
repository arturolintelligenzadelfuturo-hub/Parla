"""0.15 "Reload": Parakeet engine (default), one-time move from Whisper small, new window."""
import hashlib
import importlib
import io
import sys
import tarfile
import wave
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


def wav_bytes(seconds=1.0):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x10\x00" * int(16000 * seconds))
    return buf.getvalue()


# ---------------------------------------------------------------- engine --

def test_parakeet_is_the_default_and_whisper_stays():
    c = config.defaults()
    assert c["stt"]["model"] == stt.PARAKEET and c["stt"]["reload"] == "0.15"
    assert isinstance(stt.make_backend(c, ""), stt.ParakeetBackend)
    c["stt"]["model"] = "small"
    assert isinstance(stt.make_backend(c, ""), stt.FasterWhisperBackend)
    assert daemon.MODELS[0] == stt.PARAKEET and "large-v3-turbo" in daemon.MODELS


def test_engine_lock_pins_sherpa_onnx():
    from parla import engine
    lock = engine.lock_text()
    assert "sherpa-onnx==" in lock and "faster-whisper==" in lock


def test_old_whisper_small_config_moves_to_parakeet_once(cfg, monkeypatch):
    saved = []
    monkeypatch.setattr(daemon.config, "save_value", lambda *a: saved.append(a))
    cfg["stt"].pop("reload")
    cfg["stt"]["model"] = "small"                       # 0.14 default, saved in the user file
    assert daemon.migrate_to_parakeet(cfg) is True
    assert cfg["stt"]["model"] == stt.PARAKEET
    assert ("stt", "model", stt.PARAKEET) in saved and ("stt", "reload", "0.15") in saved
    cfg["stt"]["model"] = "small"                       # chosen again later: stays
    assert daemon.migrate_to_parakeet(cfg) is False and cfg["stt"]["model"] == "small"


def test_a_deliberate_whisper_choice_is_kept(cfg, monkeypatch):
    monkeypatch.setattr(daemon.config, "save_value", lambda *a: None)
    cfg["stt"].pop("reload")
    cfg["stt"]["model"] = "large-v3-turbo"
    assert daemon.migrate_to_parakeet(cfg) is False and cfg["stt"]["model"] == "large-v3-turbo"


def test_tokens_become_words_and_sentences():
    tokens = [" Ciao", ",", " come", " st", "ai", "?", " Bene", "."]
    times = [0.0, 0.3, 0.6, 0.9, 1.0, 1.1, 3.0, 3.4]
    words = stt.tokens_to_words(tokens, times, end=3.8)
    assert [w[2] for w in words] == ["Ciao,", "come", "stai?", "Bene."]
    assert words[0][1] == 0.6 and words[-1][1] == 3.8
    segs = stt.words_to_segments(words)
    assert [s[2] for s in segs] == ["Ciao, come stai?", "Bene."]


def test_parakeet_transcribes_with_sherpa(cfg, monkeypatch, tmp_path):
    folder = tmp_path / "data" / "parla" / "models" / stt.PARAKEET_DIR
    folder.mkdir(parents=True)
    for f in stt.PARAKEET_FILES:
        (folder / f).write_bytes(b"x")
    made = {}

    class Stream:
        def accept_waveform(self, rate, samples):
            made["rate"], made["n"] = rate, len(samples)

        result = type("R", (), {"text": " Buongiorno  a tutti.", "tokens": [" Buongiorno", " a", " tutti", "."],
                                "timestamps": [0.0, 0.5, 0.7, 0.9]})()

    class Rec:
        @staticmethod
        def from_transducer(**kw):
            made["kw"] = kw
            return Rec()

        def create_stream(self):
            return Stream()

        def decode_stream(self, s):
            made["decoded"] = True

    monkeypatch.setitem(sys.modules, "sherpa_onnx", type("M", (), {"OfflineRecognizer": Rec}))
    b = stt.ParakeetBackend(threads=2)
    r = b.transcribe(wav_bytes(1.0), "it", words=True)
    assert r.text == "Buongiorno a tutti." and r.language == "it"
    assert made["rate"] == 16000 and made["n"] == 16000 and made["kw"]["model_type"] == "nemo_transducer"
    assert r.words[-1][2] == "tutti." and r.segments == [(0.0, 1.0, "Buongiorno a tutti.")]
    assert stt.ParakeetBackend().transcribe(wav_bytes(0.0), "fr").text == ""


def test_parakeet_download_checks_the_archive(tmp_path):
    src = tmp_path / "src" / stt.PARAKEET_DIR
    src.mkdir(parents=True)
    for f in stt.PARAKEET_FILES:
        (src / f).write_text(f)
    (src / "test_wavs").mkdir()
    (src / "test_wavs" / "fr.wav").write_text("skip me")
    archive = tmp_path / "m.tar.bz2"
    with tarfile.open(archive, "w:bz2") as tar:
        tar.add(src, arcname=stt.PARAKEET_DIR)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    root = tmp_path / "models"
    seen = []
    with pytest.raises(stt.STTError):
        stt.download_parakeet(root, url=archive.as_uri(), sha256="0" * 64)
    assert stt.parakeet_path(root) is None and not list(root.glob("*.part"))
    path = stt.download_parakeet(root, seen.append, url=archive.as_uri(), sha256=digest, size=archive.stat().st_size)
    assert path == stt.parakeet_path(root) and seen[-1] == 100 and seen == sorted(seen)
    assert not (path / "test_wavs").exists()


def test_prepare_engine_downloads_parakeet(cfg, monkeypatch):
    ctl = daemon.Controller(cfg)
    monkeypatch.setattr(daemon.engine, "is_installed", lambda: True)
    monkeypatch.setattr(daemon.engine, "must_restart_in_venv", lambda: False)
    calls = []

    def fake_download(root, on_progress):
        calls.append(root)
        on_progress(50)
        folder = root / stt.PARAKEET_DIR
        folder.mkdir(parents=True)
        for f in stt.PARAKEET_FILES:
            (folder / f).write_text("x")
    monkeypatch.setattr(daemon.stt, "download_parakeet", fake_download)
    ctl.backend.warm_up = lambda *a: None
    daemon._prepare_engine(ctl)
    assert ctl.engine == "ready" and len(calls) == 1
    daemon._prepare_engine(ctl)
    assert len(calls) == 1                      # downloaded once


# ---------------------------------------------------------------- window --

def make_app(monkeypatch, tmp_path):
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
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setitem(sys.modules, "tkinter", tk)
    monkeypatch.setitem(sys.modules, "tkinter.font", font)
    sys.modules.pop("parla.gui", None)
    gui = importlib.import_module("parla.gui")
    monkeypatch.setattr(gui, "spawn_background", lambda **k: True)
    monkeypatch.setattr(gui.threading, "Thread", mock.MagicMock())
    return gui, gui.App()


def test_wave_follows_the_voice():
    from parla import gui
    still = gui.wave_points(gui.WAVE_IDLE)
    assert still[0][1] == pytest.approx(gui.WAVE_Y, abs=0.5) and still[-1][1] == pytest.approx(gui.WAVE_Y, abs=0.5)
    deepest = max(still, key=lambda p: abs(p[1] - gui.WAVE_Y))
    assert abs(deepest[0] - gui.WAVE_CENTRE) < 4         # the logo's biggest swing, in the P
    assert gui.level_amplitude(0) < gui.level_amplitude(0.05) < gui.level_amplitude(0.12) == gui.level_amplitude(1)


def test_logo_button_dictates_or_records_by_mode(monkeypatch, tmp_path):
    gui, app = make_app(monkeypatch, tmp_path)
    sent = []
    app.run = lambda cmd, arg=None: sent.append((cmd, arg))
    assert app.mode == "dictate"
    app.press_logo()
    app.choose_mode("meeting")
    app.press_logo()
    assert sent == [("toggle", "clipboard"), ("meeting-toggle", "")]
    app.show_status({"version": gui.__version__, "state": "recording", "language": "it", "model": "parakeet-v3", "engine": "ready",
                     "level": 0.1, "face": "weak", "meeting": None})
    assert app._listen_colour() == gui.C["weak"]         # weak voice: yellow
    assert gui.MOOD_RING["silent"] == gui.MOOD_RING["loud"] == gui.C["rec"]   # nothing heard / bad audio: red
    app.choose_mode("dictate")                           # a dictation is already running: just the mode
    assert app.mode == "dictate" and not any(c.startswith("switch") for c, _ in sent)
    app.choose_mode("meeting")                           # dictating -> the dictation becomes the meeting
    assert sent[-1] == ("switch-meeting", "") and app.mode == "meeting" and app.flash
    app.show_status({"version": gui.__version__, "state": "meeting", "language": "it", "model": "parakeet-v3",
                     "engine": "ready", "meeting": "/tmp/n.md"})
    app.choose_mode("dictate")                           # meeting -> notes saved, dictation starts
    assert sent[-1] == ("switch-dictation", "clipboard") and app.mode == "dictate"
    app.choose_mode("meeting")
    app.show_status({"version": gui.__version__, "state": "idle", "language": "it", "model": "parakeet-v3", "engine": "ready",
                     "meeting": None, "last_text": "ok"})
    assert app.ring == ""


def test_six_controls_and_menu(monkeypatch, tmp_path):
    gui, app = make_app(monkeypatch, tmp_path)
    # language, ⋯, Dettatura|Riunione, logo, then Copia / Note / Vocabolario
    assert set(app.mode_btns) == {"dictate", "meeting"}
    menu = app.build_menu()
    labels = [c.kwargs.get("label") for c in menu.add_command.call_args_list]
    for key in ("settings", "doctor", "log", "help_menu"):
        assert gui.L(key, "it") in labels
    assert any("Aggiornamenti" in (lab or "") for lab in labels)
    assert any("caffè" in (lab or "") for lab in labels)
    sent = []
    app.run = lambda cmd, arg=None: sent.append((cmd, arg))
    app.choose_model("small")
    assert sent == [("model", "small")] and app.model_var.get() == "small"


def test_reload_images_present():
    Image = pytest.importorskip("PIL.Image")
    data = Path(__file__).resolve().parents[1] / "src/parla/data"
    from parla import gui
    assert Image.open(data / "logo-tasto.png").size == (gui.LOGO_PX, gui.LOGO_PX)
    assert Image.open(data / "badge-arturo.png").size == (gui.BADGE_PX, gui.BADGE_PX)
    assert Image.open(data / "crediti.png").width == 560


def test_raised_buttons_click_on_release_inside(monkeypatch, tmp_path):
    gui, app = make_app(monkeypatch, tmp_path)
    hits = []
    b = gui.CanvasButton(app, "action", 10, 10, 100, 40, lambda: hits.append(1), font=("Sans", 10))
    ev = type("E", (), {"x": 50, "y": 30})()
    out = type("E", (), {"x": 500, "y": 30})()
    b._press(ev)
    b._release(out)                      # dragged away: no click
    b._press(ev)
    b._release(ev)
    assert hits == [1]
    b.configure(text="Copia")
    assert b.winfo_height() == 40


def test_embossed_images_present():
    Image = pytest.importorskip("PIL.Image")
    ui = Path(__file__).resolve().parents[1] / "src/parla/data/ui"
    from parla import gui
    for kind, (w, h) in (("lang", (128, 36)), ("menu", (42, 36)), ("action", (140, 40))):
        for state in ("normal", "hover", "pressed"):
            assert Image.open(ui / f"btn-{kind}-{state}.png").size == (w + 2 * gui.UI_SHADOW, h + 2 * gui.UI_SHADOW)
    for name in ("accent", "weak", "rec", "muted", "line"):
        assert Image.open(ui / f"anello-{name}.png").size == (gui.LOGO_PX + 2 * gui.RING_PAD,) * 2
    assert Image.open(ui / "sfondo.png").size == (488, 640)


def test_service_from_before_the_update_is_restarted(monkeypatch, tmp_path):
    gui, app = make_app(monkeypatch, tmp_path)
    started = []
    monkeypatch.setattr(gui.threading, "Thread", lambda target, daemon: type("T", (), {"start": lambda s: started.append(target)})())
    app.show_status({"state": "idle", "language": "it", "model": "small", "engine": "ready"})   # 0.14: no version
    assert started == [app._restart_service] and app.status is None
    app.show_status({"version": gui.__version__, "state": "idle", "language": "it", "model": "parakeet-v3",
                     "engine": "downloading", "progress": 12, "engine_message": "Scarico"})
    assert len(started) == 1 and app.status["engine"] == "downloading"


# --- 0.15.0: the window does not cry "nothing heard" during a normal pause ---------------------

class _FakeRec:
    def __init__(self, mood="silent", level=0.0, out=0.0):
        self.mood, self.level, self.out = mood, level, out

    def voice(self):
        return self.mood

    def out_level(self):
        return self.out


def _controller_for_face():
    from parla import daemon
    c = daemon.Controller.__new__(daemon.Controller)
    c.state, c.recorder, c.meeting, c.doubt_at, c._quiet_since = "idle", None, None, 0.0, None
    return c


def test_meeting_silence_is_calm_at_first_then_warns(monkeypatch):
    from parla import daemon
    c = _controller_for_face()
    c.meeting = type("S", (), {"_recorder": _FakeRec("silent")})()
    now = [100.0]
    monkeypatch.setattr(daemon.time, "monotonic", lambda: now[0])
    assert c.face() == "listening"
    now[0] += daemon.MEETING_QUIET_GRACE - 1
    assert c.face() == "listening"
    now[0] += 2
    assert c.face() == "silent"
    c.meeting._recorder.mood = "good"          # you speak again: the clock starts over
    assert c.face() == "good"
    c.meeting._recorder.mood = "silent"
    assert c.face() == "listening"


def test_meeting_others_speaking_counts_as_good():
    c = _controller_for_face()
    c.meeting = type("S", (), {"_recorder": _FakeRec("silent", out=0.3)})()
    assert c.face() == "good"


def test_meeting_level_follows_you_or_the_call():
    c = _controller_for_face()
    c.meeting = type("S", (), {"_recorder": _FakeRec("good", level=0.1, out=0.4)})()
    assert c._level() == 0.4
    c.meeting._recorder.out = 0.0
    assert c._level() == 0.1


def test_dictation_short_pause_is_not_red(monkeypatch):
    from parla import daemon
    c = _controller_for_face()
    c.state, c.recorder = "recording", _FakeRec("silent", level=0.0)
    now = [5.0]
    monkeypatch.setattr(daemon.time, "monotonic", lambda: now[0])
    assert c.face() == "listening"
    now[0] += daemon.DICTATION_QUIET_GRACE + 0.5
    assert c.face() == "silent"


def test_listening_mood_is_blue():
    from parla import gui
    assert gui.MOOD_RING["listening"] == gui.C["accent"]


def test_mix_recorder_out_level():
    from parla import audio
    m = audio.MixRecorder.__new__(audio.MixRecorder)
    import threading
    m._lock = threading.Lock()
    mic = type("R", (), {"level": 0.9})()
    a = type("R", (), {"level": 0.2})()
    b = type("R", (), {"level": 0.5})()
    m.sources = {"mic": audio._Source("mic", mic), "a": audio._Source("a", a), "b": audio._Source("b", b)}
    assert m.out_level() == 0.5


# ---- independent review: soft speech in a long meeting chunk is not thrown away ----

def _tone(seconds: float, amp: float, rate: int = 16000) -> bytes:
    import array as _array
    import math as _math
    n = int(seconds * rate)
    return _array.array("h", (int(amp * 32767 * _math.sin(2 * _math.pi * 220 * i / rate))
                               for i in range(n))).tobytes()


def test_soft_speech_in_a_30s_chunk_is_not_silence():
    from parla import audio
    quiet = b"\0" * (16000 * 2 * 27)
    chunk = quiet + _tone(3, 0.015)          # 3 s of soft voice (yellow light) in 30 s
    assert audio.rms(chunk) < 0.006            # the old whole-chunk average called this silence
    assert not audio.is_silence(chunk)


def test_silence_and_a_single_click_stay_silence():
    from parla import audio
    assert audio.is_silence(b"")
    assert audio.is_silence(b"\0" * 32000)
    click = b"\0" * 16000 + _tone(0.05, 0.5) + b"\0" * 16000
    assert audio.is_silence(click)


def test_scattered_clicks_are_silence():
    from parla import audio
    gap = b"\0" * 32000
    assert audio.is_silence(gap + _tone(0.1, 0.5) + gap + _tone(0.1, 0.5) + gap + _tone(0.1, 0.5) + gap)


def test_short_loud_piece_is_not_silence():
    from parla import audio
    assert not audio.is_silence(_tone(0.2, 0.1))


# ---- independent review: Ollama / LAN server never go through an HTTP proxy ----

def test_local_hosts_are_recognised():
    from parla.cleanup import is_local_host
    for h in ("localhost", "127.0.0.1", "::1", "[::1]", "192.168.1.20", "10.0.0.5", "nas.local", "nas",
              "100.101.1.2"):
        assert is_local_host(h), h
    for h in ("api.openai.com", "8.8.8.8", "::ffff:8.8.8.8", "github.com", "", None):
        assert not is_local_host(h), h


def test_ollama_on_localhost_ignores_http_proxy(monkeypatch):
    import http.server
    import threading
    from parla import cleanup

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"models": [{"name": "llama3.2"}]}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    hits = []

    class Proxy(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(502)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    proxy = http.server.HTTPServer(("127.0.0.1", 0), Proxy)
    for s in (srv, proxy):
        threading.Thread(target=s.handle_request, daemon=True).start()
    for name in ("http_proxy", "HTTP_PROXY"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{proxy.server_port}")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    assert cleanup.ollama_models(f"http://127.0.0.1:{srv.server_port}", timeout=3) == ["llama3.2"]
    assert hits == []                     # the meeting text never reached the proxy
    srv.server_close()
    proxy.server_close()


# --- 0.15.0: steady texts under the button (no flicker) -----------------------------------------

def _gui_cls():
    from parla import gui
    for name in dir(gui):
        obj = getattr(gui, name)
        if isinstance(obj, type) and hasattr(obj, "_steady_mood"):
            return obj
    raise AssertionError("window class not found")


def test_mood_waits_before_changing(monkeypatch):
    from parla import gui
    w = _gui_cls().__new__(_gui_cls())
    now = [10.0]
    monkeypatch.setattr("time.monotonic", lambda: now[0])
    rec = {"state": "recording"}
    assert w._steady_mood(dict(rec, face="good")) == "good"
    now[0] += 0.2
    assert w._steady_mood(dict(rec, face="weak")) == "good"      # a blip is ignored
    now[0] += 0.2
    assert w._steady_mood(dict(rec, face="good")) == "good"
    for _ in range(6):                                           # weak for a while: shown
        now[0] += 0.3
        shown = w._steady_mood(dict(rec, face="weak"))
    assert shown == "weak"
    now[0] += gui.MOOD_SETTLE + 0.1                              # held at least MOOD_HOLD
    assert w._steady_mood(dict(rec, face="good")) == "weak"
    now[0] += gui.MOOD_HOLD
    assert w._steady_mood(dict(rec, face="good")) == "good"
    assert w._steady_mood({"state": "idle", "face": ""}) == ""   # not listening: at once


def test_status_label_stays_readable(monkeypatch):
    from parla import gui
    w = _gui_cls().__new__(_gui_cls())
    now = [0.0]
    monkeypatch.setattr("time.monotonic", lambda: now[0])
    assert w._steady_label("idle") == "idle"
    assert w._steady_label("recording") == "recording"           # starting is shown at once
    now[0] += 3
    assert w._steady_label("transcribing") == "transcribing"
    now[0] += 0.3
    assert w._steady_label("idle") == "transcribing"             # too quick to read: held
    now[0] += gui.LABEL_HOLD
    assert w._steady_label("idle") == "idle"


def test_one_writer_for_the_row_under_the_status():
    import inspect
    from parla import gui
    src = inspect.getsource(_gui_cls().show_status)
    assert 'live == "rec" and not self.flash' in src


# ---- comparison with 0.14.4: long dictations in pieces, confidence back ----

def test_long_audio_is_cut_at_quiet_points():
    import numpy as np
    rate = 16000
    t = np.arange(rate * 130) / rate
    x = (0.1 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)
    for q in (25.0, 52.0, 80.0, 111.0):            # short pauses
        x[int(q * rate):int((q + 0.3) * rate)] = 0
    cuts = stt.split_points(x, rate)
    assert cuts and all(abs(c / rate - q - 0.15) < 0.2 for c, q in zip(cuts, (25.0, 52.0, 80.0)))
    pieces = np.diff([0, *cuts, len(x)]) / rate
    assert pieces.max() <= stt.PIECE_SECONDS + stt.PIECE_MIN_SECONDS / 2 + 0.1


def test_short_audio_stays_one_piece():
    import numpy as np
    assert stt.split_points(np.zeros(16000 * 45, np.float32)) == []


def test_parakeet_confidence_scale():
    import math
    assert stt.parakeet_confidence([]) is None
    assert stt.parakeet_confidence([math.log(0.98)] * 5) > 0.85
    assert stt.parakeet_confidence([math.log(0.9)] * 5) == 0.5
    assert stt.parakeet_confidence([math.log(0.6)] * 5) == 0.0


# --- 0.15.0: no floating indicator any more (Giorgio: only the new window) ---------------------

def test_no_floating_indicator_left():
    import importlib.util
    import inspect
    from parla import cli, daemon, gui
    assert importlib.util.find_spec("parla.overlay") is None
    assert importlib.util.find_spec("parla.badge") is None
    for mod in (daemon, cli, gui):
        src = inspect.getsource(mod)
        assert "overlay" not in src and "from .badge" not in src and '["badge"]' not in src

# --- 0.15.0: Condividi in place of Vocabolario -------------------------------------------------

def test_share_email_opens_the_mail_program_with_the_notes(monkeypatch, tmp_path):
    from parla.platforms import linux
    monkeypatch.setattr(linux.shutil, "which", lambda name: "/usr/bin/" + name)
    doc = tmp_path / "riunione.pdf"
    doc.write_bytes(b"%PDF")
    cmd = linux.LinuxPlatform().share_email_command("Parlà: riunione", "• punto", doc)
    assert cmd[:2] == ["xdg-email", "--utf8"] and "--attach" in cmd and cmd[-1] == str(doc.resolve())
    assert "Parlà: riunione" in cmd and "• punto" in cmd
    monkeypatch.setattr(linux.shutil, "which", lambda name: None)
    assert linux.LinuxPlatform().share_email_command("s", "t", doc) is None


def test_share_button_replaces_vocabulary(monkeypatch, tmp_path):
    gui, app = make_app(monkeypatch, tmp_path)
    assert hasattr(app, "share_btn") and not hasattr(app, "vocab_btn")
    md = tmp_path / "2026-12-17_10-00-00_meeting.md"
    md.write_text("notes")
    (tmp_path / "2026-12-17_10-00-00_meeting.docx").write_bytes(b"x")
    app.box_file = str(md)
    app.status = {"state": "idle"}
    subject, _text, doc = app._share_item()
    assert doc.suffix == ".docx" and "2026-12-17" in subject


# --- 0.15.0: the wave of the P grows across the window while you speak ---------------------------
def test_wide_wave_grows_with_the_voice_and_goes_back_into_the_p():
    from parla import gui
    assert gui.LISTEN_STYLE == "onda-larga"
    quiet = gui.wide_wave_points(244, 200, 488, 0.0, 0.0)
    loud = gui.wide_wave_points(244, 200, 488, 1.0, 0.0)
    xs_q, xs_l = quiet[0::2], loud[0::2]
    half_p = (gui.WAVE_X[1] - gui.WAVE_X[0]) / 2 * gui.LOGO_PX / 512
    assert min(xs_q) >= 244 - half_p - 1 and max(xs_q) <= 244 + half_p + 1   # quiet: inside the P
    assert min(xs_l) == 0 and max(xs_l) >= 486                                # loud: the whole width
    assert max(abs(y - 200) for y in loud[1::2]) > max(abs(y - 200) for y in quiet[1::2])
    noise = gui.wide_wave_points(244, 200, 488, 0.1, 0.0)[0::2]                # room noise: still in the P
    assert max(noise) <= 244 + half_p + 1
    assert gui.mix("#000000", "#ffffff", 0.5) == "#808080"


def test_reload_stamp_beside_the_title():
    from PIL import Image
    from parla import gui
    img = Image.open(gui.DATA / "ui" / "reload.png")
    assert img.mode == "RGBA" and 60 <= img.width <= 110 and img.height <= 40
    src = (gui.Path(gui.__file__)).read_text(encoding="utf-8")
    assert 'self._ui["reload"]' in src


def test_name_is_parla_reload_everywhere_a_user_sees_it():
    from pathlib import Path
    from parla import APP_DISPLAY, APP_NAME
    root = Path(__file__).resolve().parents[1]
    assert APP_NAME == APP_DISPLAY == "Parlà Reload"
    assert "Name=Parlà Reload\n" in (root / "packaging/files/parla.desktop").read_text(encoding="utf-8")
    assert "Name=Parlà Reload (service)" in (root / "packaging/files/parla-autostart.desktop").read_text(encoding="utf-8")
