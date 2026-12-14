"""Regression tests for the "finale by Fable" audit fixes (P1 ... P19)."""
import array
import glob
import os
import subprocess
import sys
import threading
import time

import pytest

from parla import audio, config, meeting, stt

RATE = 16000


def loud(seconds=2, amp=8000):
    return array.array("h", [amp, -amp] * int(RATE * seconds)).tobytes()


def make_cfg(tmp_path, **meeting_opts):
    cfg = config.defaults()
    cfg["meeting"]["notes_dir"] = str(tmp_path / "notes")
    cfg["meeting"].update(meeting_opts)
    return cfg


# ---- P1: unexpected backend exceptions must not kill the meeting worker ----

class BoomOnce(stt.Backend):
    def __init__(self):
        self.calls = 0

    def transcribe(self, wav, language, context="", words=False):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("CTranslate2 failure")
        return stt.Result("hello world")


def test_p1_worker_survives_unexpected_backend_exception(tmp_path):
    errs = []
    backend = BoomOnce()
    s = meeting.MeetingSession(make_cfg(tmp_path), backend, "t", on_error=errs.append)
    s._worker.start()
    for _ in range(3):
        s._enqueue(loud())
    time.sleep(0.5)
    assert s._worker.is_alive()
    assert any("CTranslate2" in e for e in errs)
    s._queue.put(None)
    s._worker.join(timeout=3)
    assert backend.calls == 3
    assert len(s.segments) == 2


# ---- P4: a failing recorder must not leak the worker thread or files ----

def test_p4_failed_start_cleans_up(tmp_path, monkeypatch):
    class BadRec:
        def __init__(self, *a, **k):
            pass

        def start(self):
            raise audio.AudioError("no microphone")

    monkeypatch.setattr(audio, "Recorder", BadRec)
    cfg = make_cfg(tmp_path, keep_audio=True, source="mic")
    n0 = threading.active_count()
    s = meeting.MeetingSession(cfg, stt.Backend(), "t")
    with pytest.raises(audio.AudioError):
        s.start()
    time.sleep(0.2)
    assert threading.active_count() == n0
    assert glob.glob(str(tmp_path / "notes" / "*")) == []
    assert s._wav is None


# ---- P8: an on_chunk exception must not kill the reader thread ----

def test_p8_reader_survives_callback_error(monkeypatch):
    monkeypatch.setattr(audio, "recorder_command", lambda *a, **k: ["true"])
    got = []

    def cb(chunk):
        got.append(chunk)
        if len(got) == 1:
            raise ValueError("callback bug")

    rec = audio.Recorder("auto", RATE, 0.01, cb)
    rec.cmd = [sys.executable, "-c",
               "import sys,time\nfor i in range(5):\n sys.stdout.buffer.write(b'\\x01\\x02'*400);"
               "sys.stdout.buffer.flush();time.sleep(0.05)"]
    rec.start()
    rec._thread.join(timeout=5)
    rec._proc.wait(timeout=5)
    assert len(got) >= 2


# ---- P3: clipboard tool failures must raise, not report "copied" ----

def _linux_with_tool(monkeypatch, tmp_path, script):
    from parla.platforms import linux
    tool = tmp_path / "faketool"
    tool.write_text(script)
    tool.chmod(0o755)
    monkeypatch.setattr(linux, "clipboard_cmds", lambda: ([str(tool)], None))
    return linux.LinuxPlatform()


def test_p3_copy_raises_when_tool_fails(monkeypatch, tmp_path):
    from parla.inject import InjectError
    plat = _linux_with_tool(monkeypatch, tmp_path, "#!/bin/sh\ncat >/dev/null\nexit 1\n")
    with pytest.raises(InjectError):
        plat.copy("ciao")


def test_p3_copy_raises_when_tool_dies_before_reading(monkeypatch, tmp_path):
    from parla.inject import InjectError
    plat = _linux_with_tool(monkeypatch, tmp_path, "#!/bin/sh\nexit 3\n")
    with pytest.raises(InjectError):
        plat.copy("x" * 1_000_000)      # bigger than the pipe buffer: write hits a broken pipe


def test_p3_copy_ok_when_tool_succeeds_or_keeps_serving(monkeypatch, tmp_path):
    plat = _linux_with_tool(monkeypatch, tmp_path, "#!/bin/sh\ncat >/dev/null\nexit 0\n")
    plat.copy("ciao")
    plat = _linux_with_tool(monkeypatch, tmp_path, "#!/bin/sh\ncat >/dev/null\nsleep 3\n")
    plat.copy("ciao")                   # still running after the wait = forked selection server


# ---- P2: two daemons must not steal each other's socket ----

def test_p2_second_listener_refused_and_first_keeps_socket(tmp_path):
    from parla.platforms.linux import LinuxPlatform
    addr = tmp_path / "control.sock"
    first, second = LinuxPlatform(), LinuxPlatform()
    srv1 = first.ipc_listen(addr)
    ino = os.stat(addr).st_ino
    with pytest.raises(OSError, match="already running"):
        second.ipc_listen(addr)
    assert os.stat(addr).st_ino == ino
    second.ipc_close(addr)                  # not the owner: must not delete the socket
    assert addr.exists()
    srv1.close()
    first.ipc_close(addr)
    assert not addr.exists()
    # after a clean shutdown a new daemon can start
    srv3 = second.ipc_listen(addr)
    srv3.close()
    second.ipc_close(addr)


def test_p2_run_refuses_cleanly_when_locked(tmp_path, monkeypatch):
    from parla import daemon
    from parla.platforms.linux import LinuxPlatform
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    holder = LinuxPlatform()
    srv = holder.ipc_listen(config.socket_path())
    monkeypatch.setattr(daemon, "is_running", lambda: False)    # the race: ping saw nothing yet
    try:
        assert daemon.run(config.defaults()) == 1
    finally:
        srv.close()
        holder.ipc_close(config.socket_path())


# ---- P5: an unusable notes_dir must not make status() fail ----

def test_p5_status_survives_bad_notes_dir(tmp_path):
    from parla import daemon
    blocker = tmp_path / "file"
    blocker.write_text("x")
    cfg = config.defaults()
    cfg["general"]["notifications"] = False
    cfg["meeting"]["notes_dir"] = str(blocker / "sub")      # a file in the way: mkdir fails
    ctl = daemon.Controller(cfg)
    st = ctl.status()
    assert st["state"] == "idle"
    assert st["notes_dir"] is None


# ---- P10: finishing a dictation must not reset a meeting that started meanwhile ----

def test_p10_process_keeps_meeting_state(monkeypatch):
    from parla import daemon
    cfg = config.defaults()
    cfg["general"]["notifications"] = False
    ctl = daemon.Controller(cfg)
    ctl.state = "transcribing"
    ctl.meeting = object()          # a meeting was started in the meantime
    ctl.state = "meeting"
    ctl._process(b"")               # "no audio" path, then the finally block
    assert ctl.state == "meeting"
    ctl.meeting = None
    ctl.state = "transcribing"
    ctl._process(b"")
    assert ctl.state == "idle"


# ---- P18: no hard dependency on signal.SIGUSR1 (missing on Windows) ----

def test_p18_sigusr1_guarded(monkeypatch):
    import importlib
    import signal
    from parla import daemon
    monkeypatch.delattr(signal, "SIGUSR1")
    try:
        mod = importlib.reload(daemon)
        assert mod.RESTART_SIGNAL is None
        assert mod.request_restart() is False       # nothing to send: no AttributeError
    finally:
        monkeypatch.undo()
        importlib.reload(daemon)


# ---- P6: cleanup must keep units, URLs and e-mail addresses ----

@pytest.mark.parametrize("lang", ["it", "fr", "en", "auto"])
def test_p6_mm_unit_survives(lang):
    from parla import cleanup
    out = cleanup.clean("un tubo da 20 mm di diametro", lang)
    assert "20 mm" in out


@pytest.mark.parametrize("lang", ["it", "fr", "en"])
def test_p6_real_fillers_still_removed(lang):
    from parla import cleanup
    assert cleanup.clean("allora mmmh vediamo", lang) == "Allora vediamo"
    assert "mmm" not in cleanup.clean("ok mmmm va bene", lang)


@pytest.mark.parametrize("lang", ["it", "fr", "qc", "en"])
def test_p6_urls_and_emails_untouched(lang):
    from parla import cleanup
    for token in ("http://x.com/?q=ciao", "https://example.org/a.B/c?x=1&y=Z", "www.Example.com/Path?Q=1",
                  "info@Example.Com"):
        out = cleanup.clean("vai su " + token + " subito", lang)
        assert token in out, (lang, out)
    out = cleanup.clean("scrivi a info@Example.Com. Grazie", "en")
    assert "info@Example.Com." in out and out.endswith("Grazie")


def test_p6_english_legit_doubles():
    from parla import cleanup
    assert cleanup.clean("i know that that is true", "en") == "I know that that is true"
    assert cleanup.clean("she had had enough", "en") == "She had had enough"


# ---- P9: vocabulary replacement is literal; '#' only starts a comment after whitespace ----

def test_p9_backslash_in_replacement():
    from parla import vocab
    v = vocab.Vocabulary.__new__(vocab.Vocabulary)
    v.fixes = [("foo", "C:\\Users\\me"), ("bar", "\\1 x")]
    v.refresh = lambda: None
    assert v.apply("say foo and bar") == "say C:\\Users\\me and \\1 x"


def test_p9_hash_inside_word_is_kept():
    from parla import vocab
    words, fixes = vocab.parse("C# => c sharp\nF#\n# a comment\nword # trailing comment\n  # indented\n")
    assert fixes == [("C#", "c sharp")]
    assert words == ["c sharp", "F#", "word"]


# ---- P11: a broken config.toml gives a clear one-line error ----

def test_p11_broken_toml_is_config_error(tmp_path):
    bad = tmp_path / "config.toml"
    bad.write_text("[general\nlanguage = \n")
    with pytest.raises(config.ConfigError) as exc:
        config.load(bad)
    assert str(bad) in str(exc.value)


def test_p11_cli_prints_one_line(tmp_path, monkeypatch, capsys):
    from parla import cli
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    bad = config.config_path()
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("[general\nlanguage = \n")
    assert cli.main(["daemon"]) == 1
    err = capsys.readouterr().err.strip()
    assert err.startswith("config error:") and "\n" not in err


# ---- P12: Québec French uses the French texts ----

def test_p12_qc_falls_back_to_french():
    from parla import gui, i18n
    assert i18n.lang_name("fr", "qc") == i18n.lang_name("fr", "fr")
    assert i18n.lang_name("it", "qc") == i18n.lang_name("it", "fr")
    key = next(k for k, v in gui.LABELS.items() if v.get("fr") and v["fr"] != v["en"] and "{" not in v["fr"])
    assert gui.L(key, "qc") == gui.LABELS[key]["fr"]
    assert gui.L(key, "fr") == gui.LABELS[key]["fr"]


# ---- P13: the API key must not follow a redirect to another host ----

def _serve(handler_cls):
    import socketserver
    srv = socketserver.TCPServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_p13_authorization_not_sent_to_other_host():
    import http.server
    seen = {}

    class Target(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen["auth"] = self.headers.get("Authorization")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"text":"ok"}')

        do_POST = do_GET

        def log_message(self, *a):
            pass

    target = _serve(Target)

    class Redirector(Target):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(302)
            self.send_header("Location", "http://localhost:%d/x" % target.server_address[1])
            self.end_headers()

    first = _serve(Redirector)
    try:
        be = stt.ServerBackend("http://127.0.0.1:%d/v1/audio/transcriptions" % first.server_address[1],
                               "m", api_key="SECRET-KEY")
        with pytest.raises(stt.STTError):
            be.transcribe(b"RIFF", "it")
        assert "auth" not in seen
    finally:
        first.shutdown()
        target.shutdown()


def test_p13_same_host_redirect_still_works():
    import http.server

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path.endswith("/old"):
                self.send_response(302)
                self.send_header("Location", "/v1/new")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"text":"ciao"}')

        do_GET = do_POST        # urllib follows a 302 of a POST with a GET

        def log_message(self, *a):
            pass

    srv = _serve(H)
    try:
        be = stt.ServerBackend("http://127.0.0.1:%d/v1/old" % srv.server_address[1], "m", api_key="K")
        assert be.transcribe(b"RIFF", "it").text == "ciao"
    finally:
        srv.shutdown()


# ---- P14: a web page (captive portal) is not dictated text; updates survive odd JSON ----

def test_p14_html_response_is_an_error():
    with pytest.raises(stt.STTError):
        stt.ServerBackend.parse_response("<!DOCTYPE html><html><body>Please log in</body></html>")
    with pytest.raises(stt.STTError):
        stt.ServerBackend.parse_response("  <html><head></head></html>")
    with pytest.raises(stt.STTError):
        stt.ServerBackend.parse_response("[1, 2]")
    assert stt.ServerBackend.parse_response("ciao a tutti\n").text == "ciao a tutti"
    assert stt.ServerBackend.parse_response('{"text": "ok"}').text == "ok"


def test_p14_updates_latest_non_dict_json(monkeypatch):
    from parla import updates

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            return b"[1, 2, 3]"

    monkeypatch.setattr(updates.urllib.request, "urlopen", lambda req, timeout: Resp())
    with pytest.raises(updates.UpdateError):
        updates.latest("a/b")


# ---- P7 / P15 / P16: packaging and documentation ----

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]


def test_p7_pkgbuild_robust_and_honest():
    text = (ROOT / "packaging/arch/PKGBUILD").read_text()
    assert "|| echo" not in text
    assert text.count('cd "$srcdir"/[Pp]arla-"$pkgver"') == 2
    assert 'cd "$pkgname-$pkgver"' not in text


def test_p15_readme_has_no_tray_icon_instruction():
    text = (ROOT / "README.md").read_text()
    assert "right-click the Parl" not in text


def test_p16_prerm_does_not_fall_back_to_root():
    path = ROOT / "packaging/debian/prerm"
    text = path.read_text()
    assert "echo root" not in text
    assert "SUDO_USER" in text
    assert subprocess.run(["sh", "-n", str(path)]).returncode == 0


# ---- P19: worker threads hand Tk work to the main thread through the queue ----

def test_p19_poll_runs_queued_calls_and_survives_their_errors():
    import queue
    from parla import gui

    class Stub:
        results = queue.Queue()
        busy = True
        status = None

        class root:
            @staticmethod
            def after(ms, fn):
                pass

        def _write_position(self):
            pass

        poll = None

    stub, ran = Stub(), []
    stub.results.put(("call", lambda: 1 / 0))
    stub.results.put(("call", lambda: ran.append("ok")))
    gui.App.poll(stub)
    assert ran == ["ok"]


def test_p19_no_tk_call_from_worker_threads():
    import inspect
    from parla import gui
    assert "root.after(0" not in inspect.getsource(gui)
