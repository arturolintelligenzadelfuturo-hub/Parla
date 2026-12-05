import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from parla import audio, config, daemon, stt


@pytest.fixture
def fake_server():
    received = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received["body"] = body
            received["auth"] = self.headers.get("Authorization")
            payload = json.dumps({"text": " ehm ciao virgola Montréal punto", "language": "italian"})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(payload.encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/v1/audio/transcriptions", received
    srv.shutdown()


def test_server_backend_multipart(fake_server):
    url, received = fake_server
    be = stt.ServerBackend(url, "small", api_key="k", vocabulary="Vancouver, NUC")
    res = be.transcribe(audio.pcm_to_wav(b"\0\0" * 1600, 16000), "it")
    assert res.language == "it"
    assert res.text == "ehm ciao virgola Montréal punto"
    body = received["body"]
    assert b'name="language"\r\n\r\nit' in body
    assert b"Vancouver, NUC" in body and b"RIFF" in body
    assert received["auth"] == "Bearer k"


def test_server_backend_unreachable():
    be = stt.ServerBackend("http://127.0.0.1:9/v1/audio/transcriptions", "small")
    with pytest.raises(stt.STTError):
        be.transcribe(b"RIFF", "fr")


def test_config_validation(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[general]\nlanguage = "fr"\n')
    assert config.load(p)["general"]["language"] == "fr"
    assert config.load(p)["stt"]["backend"] == "faster-whisper"  # default kept
    p.write_text('[output]\nmethod = "telepathy"\n')
    with pytest.raises(config.ConfigError):
        config.load(p)


class FakeRecorder:
    def __init__(self, pcm):
        self.pcm, self.running = pcm, False

    def start(self):
        self.running = True

    def stop(self):
        self.running = False
        return self.pcm


def test_controller_end_to_end(fake_server, tmp_path, monkeypatch):
    url, _ = fake_server
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    delivered = []
    monkeypatch.setattr("parla.inject.copy", lambda text: delivered.append(text))
    monkeypatch.setattr("parla.inject.read_clipboard", lambda: None)
    cfg = config.defaults()
    cfg["general"]["notifications"] = False
    cfg["stt"]["backend"] = "server"
    cfg["stt"]["server_url"] = url
    cfg["output"]["method"] = "clipboard"
    monkeypatch.setattr(audio, "recorder_command", lambda *a, **k: ["true"])
    ctl = daemon.Controller(cfg)
    loud = (b"\x00\x40\x00\xc0") * 16000  # 2 s of loud square wave
    ctl.recorder = FakeRecorder(loud)

    # Drive it through the Unix socket like the CLI does.
    stop = threading.Event()
    t = threading.Thread(target=daemon.serve_socket, args=(ctl, config.socket_path(), stop), daemon=True)
    t.start()
    for _ in range(50):
        if config.socket_path().exists():
            break
        threading.Event().wait(0.02)
    assert daemon.send("start")["result"] == "recording"
    assert daemon.send("toggle")["result"] == "transcribing"
    for _ in range(100):
        if ctl.state == "idle":
            break
        threading.Event().wait(0.02)
    assert delivered == ["Ciao, Montréal. "]
    assert daemon.send("lang", "fr")["result"] == "fr"
    assert daemon.send("lang")["result"] == "qc"  # cycles fr -> qc
    assert daemon.send("status")["result"]["language"] == "qc"
    assert daemon.send("bogus")["ok"] is False
    assert daemon.send("ping")["result"] == "pong"
    st = daemon.send("status")["result"]
    assert st["last_text"] == "Ciao, Montréal." and st["engine"] == "ready"
    daemon.send("lang", "it")
    # Button in the window: text only goes to the clipboard, no Ctrl+V.
    pressed = []
    monkeypatch.setattr(ctl.injector.keyboard, "press", lambda combo: pressed.append(combo))
    assert daemon.send("toggle", "clipboard")["result"] == "recording"
    daemon.send("toggle")
    for _ in range(100):
        if ctl.state == "idle":
            break
        threading.Event().wait(0.02)
    assert delivered[-1] == "Ciao, Montréal." and pressed == []
    stop.set()
    t.join(timeout=3)


def test_controller_ignores_short_and_silent(tmp_path, monkeypatch):
    monkeypatch.setattr(audio, "recorder_command", lambda *a, **k: ["true"])
    cfg = config.defaults()
    cfg["general"]["notifications"] = False
    ctl = daemon.Controller(cfg)
    called = []
    ctl.backend.transcribe = lambda *a: called.append(1)
    ctl._process(b"\0\0" * 1000)        # too short
    ctl._process(b"\0\0" * 32000)       # silence
    assert called == [] and ctl.state == "idle"


def test_save_value_keeps_comments(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.ensure_user_config()
    config.save_value("general", "language", "fr")
    config.save_value("output", "paste_keys", "ctrl+shift+v")
    text = path.read_text()
    assert '# Parlà - configuration' in text
    cfg = config.load()
    assert cfg["general"]["language"] == "fr" and cfg["output"]["paste_keys"] == "ctrl+shift+v"
    assert cfg["stt"]["backend"] == "faster-whisper"
    # A minimal config without the section gets it appended.
    path.write_text('[stt]\nbackend = "server"\n')
    config.save_value("general", "language", "it")
    assert config.load()["general"]["language"] == "it"


def test_faster_whisper_gets_numpy_not_file():
    np = pytest.importorskip("numpy")
    seen = {}

    class Model:
        def transcribe(self, audio_in, **kw):
            seen["audio"] = audio_in
            class Seg: text = " ciao"
            class Info: language = "it"
            return iter([Seg()]), Info()

    be = stt.FasterWhisperBackend("small", "cpu", "int8")
    be._model = Model()
    pcm = (b"\x00\x40" * 16000)  # 1 s, 16 kHz
    assert be.transcribe(audio.pcm_to_wav(pcm, 16000), "it").text == "ciao"
    arr = seen["audio"]
    assert isinstance(arr, np.ndarray) and arr.dtype == np.float32 and len(arr) == 16000
    assert abs(float(arr[0]) - 0.5) < 1e-6
    # 48 kHz input is resampled to 16 kHz
    assert len(stt.wav_to_float32(audio.pcm_to_wav(b"\0\0" * 48000, 48000))) == 16000


def test_controller_model_and_vocabulary(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setattr(daemon, "_prepare_engine", lambda controller: None)
    cfg = config.defaults()
    cfg["general"]["notifications"] = False
    ctl = daemon.Controller(cfg)
    vocab_file = tmp_path / "cfg" / "parla" / "vocabolario.txt"
    assert vocab_file.exists()                       # template created on first start
    vocab_file.write_text("Montréal\nparla piano => Parlà\n", "utf-8")
    ctl._refresh_vocab()
    assert "Montréal" in ctl.backend.vocabulary
    assert ctl.handle({"cmd": "model", "arg": "large-v3-turbo"}) == {"ok": True, "result": "large-v3-turbo"}
    assert ctl.backend.model_name == "large-v3-turbo" and "Parlà" in ctl.backend.vocabulary
    assert 'model = "large-v3-turbo"' in (tmp_path / "cfg" / "parla" / "config.toml").read_text("utf-8")
    assert ctl.handle({"cmd": "model", "arg": "enorme"})["ok"] is False
    assert ctl.status()["model"] == "large-v3-turbo"
