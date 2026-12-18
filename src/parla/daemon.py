"""Background service: record -> transcribe -> clean -> copy/insert.

Controlled by the window (`parla gui`) and by a Unix socket used by the CLI
(`parla toggle` can be bound to a desktop shortcut). Parlà never reads the
keyboard: there is no global hotkey and no access to /dev/input.
Only one instance runs per user; starting a second one exits quietly.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import audio, cleanup, config, engine, inject, stt
from .vocab import Vocabulary, ensure_file as ensure_vocab_file
from .i18n import lang_name, t
from .meeting import MeetingSession
from .face import is_doubtful
from .notify import beep, notify

log = logging.getLogger("parla")

LANG_CYCLE = ["it", "fr", "qc"]
DOUBT_SECONDS = 12          # how long the face stays doubtful after an unsure transcription
DICTATION_QUIET_GRACE = 3.0  # seconds of silence before "nothing heard, check the microphone"
MEETING_QUIET_GRACE = 20.0   # in a meeting you often just listen: warn only after a long silence
OTHERS_HEARD = 0.04          # output loudness (recorder level) that counts as the call speaking
MODELS = (stt.PARAKEET, "small", "medium", "large-v3-turbo")  # Automatica (Parakeet) / Whisper: Veloce / Bilanciata / Massima


def log_path() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    path = Path(base) / "parla"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path / "parla.log"


def migrate_to_parakeet(cfg: dict) -> bool:
    """0.15: move a config still on the old default (Whisper small) to Parakeet, once.

    The marker ``reload = "0.15"`` remembers it was done, so a later choice of Whisper stays."""
    st = cfg["stt"]
    if st.get("reload") or st.get("backend") != "faster-whisper":
        return False
    changed = st.get("model") == "small"
    if changed:
        st["model"] = stt.PARAKEET
    st["reload"] = "0.15"
    try:
        if changed:
            config.save_value("stt", "model", stt.PARAKEET)
        config.save_value("stt", "reload", "0.15")
    except OSError as exc:
        log.warning("cannot save the engine choice: %s", exc)
    return changed


class Controller:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.ui = cfg["general"]["ui_language"]
        self.language = cfg["general"]["language"]
        try:
            ensure_vocab_file()
        except OSError:
            pass
        self.vocab = Vocabulary()
        migrate_to_parakeet(cfg)
        self.backend = stt.make_backend(cfg, self._vocab_prompt())
        self.injector = inject.Injector(cfg)
        self.recorder: audio.Recorder | None = None
        self.meeting: MeetingSession | None = None
        self.last_kind = ""          # "dictation" or "meeting": what the window shows
        self.last_notes = ""         # path of the newest meeting notes
        self.last_notes_preview = "" # its summary (or transcript) for the window
        self._quiet_since: float | None = None   # when the microphone went silent (see face)
        self.state = "idle"
        self.engine = "ready"       # ready | installing | loading | error
        self.engine_message = ""
        self.last_text = ""
        self.last_error = ""
        self.progress: int | None = None   # model download 0..100, None when not downloading
        self.notice = ""                    # short feedback for the window (nothing heard...)
        self.notice_at = 0.0
        self.confidence: float | None = None  # Whisper's confidence in the last dictation
        self.doubt_at = 0.0                   # when Whisper was last unsure (face "doubt")
        self._engine_lock = threading.Lock()
        self._target = "focus"      # focus = paste in the active window; clipboard = only copy
        self._jobs: queue.Queue = queue.Queue()   # dictations waiting to be transcribed, in order
        self._jobs_worker: threading.Thread | None = None
        self._pending = 0                          # dictations stopped but not yet delivered
        self._lock = threading.Lock()
        self._stt_lock = threading.Lock()          # one transcription at a time (live text, queue)
        self._live = None                          # live.LiveDictation of the dictation being recorded
        self._live_shown = ""                      # its last text, shown until the final text arrives

    # ------------------------------------------------------------ helpers --
    def _vocab_prompt(self) -> str:
        return self.vocab.as_prompt(self.cfg["stt"].get("vocabulary", ""))

    def _refresh_vocab(self) -> None:
        """Pick up changes to vocabolario.txt without restarting."""
        self.backend.vocabulary = self._vocab_prompt()

    def _notify(self, text: str, urgency: str = "low") -> None:
        notify(text, self.cfg["general"].get("notifications", True), urgency)

    def _error(self, message: str) -> None:
        log.error(message)
        self.last_error = message
        self._notify(f"{t('error', self.ui)}: {message}", "normal")

    def _tell(self, key: str) -> None:
        """Feedback shown in the window and as a notification (not an error)."""
        self.notice, self.notice_at = t(key, self.ui), time.monotonic()
        log.info("notice: %s", key)
        self._notify(self.notice)

    @property
    def engine_busy(self) -> bool:
        return self.engine in ("installing", "downloading", "loading")

    def _get_recorder(self) -> audio.Recorder:
        if self.recorder is None:
            self.recorder = audio.Recorder(self.cfg["audio"]["recorder"], self.cfg["audio"]["sample_rate"])
        return self.recorder

    # ---------------------------------------------------------- dictation --
    def start_dictation(self, target: str = "focus") -> str:
        with self._lock:
            if self.meeting is not None:
                self._notify(t("busy_meeting", self.ui))
                return "meeting"
            # a new dictation may start while the previous one is still being transcribed:
            # the texts are delivered in order (Giorgio, 17/12/2026)
            if self.state not in ("idle", "transcribing"):
                return self.state
            if self.engine_busy:
                self._tell("engine_wait")
                return self.engine
            try:
                self._get_recorder().start()
            except audio.AudioError as exc:
                self._error(str(exc))
                return "error"
            self._target = target
            self._live = self._start_live()
            self.doubt_at = 0.0
            self._quiet_since = None
            self.state = "recording"
            self.last_error = ""
            log.info("dictation started (%s) with %s", target, (getattr(self.recorder, "cmd", None) or ["?"])[0])
        beep("start")
        self._notify(t("listening", self.ui) + f" ({self.language})")
        return "recording"

    def _start_live(self):
        """Transcribe the dictation phrase by phrase while it is recorded (see live.py)."""
        if (not self.cfg["general"].get("live_text", True) or not hasattr(self.recorder, "peek")
                or self.cfg["stt"].get("backend") == "server"):     # a remote engine: no audio sent twice
            return None
        from .live import LiveDictation
        rate = self.cfg["audio"]["sample_rate"]
        recorder = self.recorder

        def transcribe(pcm: bytes) -> str:
            if audio.is_silence(pcm):
                return ""
            return self._transcribe_raw(pcm).text

        def polish(text: str) -> str:      # rules only: the AI polish is for the final text
            lang = self.language if self.language != "auto" else "it"
            c = self.cfg["cleanup"]
            if not c.get("enabled", True):
                return text.strip()
            return self.vocab.apply(cleanup.clean(text, lang, c.get("spoken_punctuation", True),
                                                  c.get("french_spacing", True)))

        generation = getattr(recorder, "generation", None)
        return LiveDictation(lambda off: recorder.peek(off, generation) if generation is not None
                             else recorder.peek(off), rate, transcribe, polish).start()

    def _live_status(self) -> dict:
        """'live_text' for the window: the phrases so far while recording, the last preview
        while it is turned into the final text; no key at all when the live text is off."""
        live = self._live
        if live is not None and self.state == "recording":
            return {"live_text": live.text}
        if self.state == "transcribing" and self._live_shown:
            return {"live_text": self._live_shown}
        if self.state == "recording" and self.cfg["general"].get("live_text", True) \
                and self.cfg["stt"].get("backend") != "server":
            return {"live_text": ""}
        return {}

    def _drop_live(self) -> None:
        live, self._live = self._live, None
        if live is not None:
            live.cancel()

    def _transcribe_raw(self, pcm: bytes):
        """One piece of audio -> engine result (cleaned audio, one transcription at a time)."""
        rate = self.cfg["audio"]["sample_rate"]
        pcm = audio.prepare(pcm, rate, self.cfg)
        with self._stt_lock:
            return self.backend.transcribe(audio.pcm_to_wav(pcm, rate), self.language)

    def stop_dictation(self, cancel: bool = False) -> str:
        with self._lock:
            if self.state != "recording" or self.recorder is None:
                return self.state
            pcm = self.recorder.stop()
            live, self._live = self._live, None
            if live is not None:
                live.halt()
                self._live_shown = live.text     # stays in the window until the final text
            log.info("dictation stopped: %.1f s of audio, level %.4f",
                     audio.duration(pcm, self.cfg["audio"]["sample_rate"]), audio.rms(pcm))
            if cancel:
                if live is not None:
                    live.cancel()
                self.state = "transcribing" if self._pending else "idle"
                return "cancelled"
            self._queue_dictation(pcm, self._target, live)
        beep("stop")
        return "transcribing"

    def _queue_dictation(self, pcm: bytes, target: str, live=None) -> None:
        """Hand a recorded dictation to the transcription queue (lock held by the caller)."""
        self.state = "transcribing"
        self._pending += 1
        self._jobs.put((pcm, target, live))
        if self._jobs_worker is None or not self._jobs_worker.is_alive():
            self._jobs_worker = threading.Thread(target=self._work_jobs, daemon=True)
            self._jobs_worker.start()

    def _work_jobs(self) -> None:
        """Transcribe the dictations one after the other, in the order they were spoken."""
        while True:
            pcm, target, live = self._jobs.get()
            try:
                self._process(pcm, target, live)
            finally:
                with self._lock:
                    self._pending = max(0, self._pending - 1)
                    if self._pending == 0:
                        self._live_shown = ""
                        if self.state == "transcribing":
                            self.state = "idle"

    def toggle(self, target: str = "focus") -> str:
        return self.stop_dictation() if self.state == "recording" else self.start_dictation(target)

    def _process(self, pcm: bytes, target: str = "focus", live=None) -> None:
        rate = self.cfg["audio"]["sample_rate"]
        if live is not None:     # a preview only: the final text is made from all the audio
            live.finish(timeout=0)
        try:
            if not pcm:
                self._tell("no_audio")
                return
            if audio.duration(pcm, rate) < float(self.cfg["audio"].get("min_seconds", 0.4)):
                self._tell("too_short")
                return
            if audio.is_silence(pcm):
                self._tell("nothing_heard")
                return
            self._notify(t("transcribing", self.ui))
            self._refresh_vocab()
            # whole audio, as before the live text: the most accurate (a word cut at a pause is not lost)
            result = self._transcribe_raw(pcm)
            lang = self.language if self.language != "auto" else (result.language or "it")
            text = self.vocab.apply(cleanup.polish(result.text, lang, self.cfg))
            if not text:
                self._tell("nothing_heard")
                return
            self.last_text = text
            self._live_shown = ""
            self.last_kind = "dictation"
            self.confidence = result.confidence
            doubt = is_doubtful(result.confidence, float(self.cfg["stt"].get("doubt_below", 0.5)))
            log.info("confidence %s%s", result.confidence, " (doubtful)" if doubt else "")
            if target == "clipboard":
                inject.copy(text)
                method = "clipboard"
                self._notify(t("copied", self.ui))
            else:
                try:
                    method = self.injector.deliver(text)
                    self._notify(t("done", self.ui))
                except inject.InjectError as exc:
                    # No way to press Ctrl+V here (e.g. GNOME Wayland): leave it on the clipboard.
                    log.info("cannot paste automatically (%s): copied instead", exc)
                    inject.copy(text)
                    method = "clipboard"
                    self._notify(t("copied", self.ui))
            log.info("inserted %d chars via %s", len(text), method)
            if doubt:
                self.doubt_at = time.monotonic()
                self._tell("doubt")
        except (stt.STTError, inject.InjectError, audio.AudioError) as exc:
            self._error(str(exc))
        except Exception as exc:  # keep the daemon alive whatever happens
            log.exception("unexpected error")
            self._error(repr(exc))

    # ----------------------------------------------------------- language --
    def set_language(self, lang: str | None = None) -> str:
        if lang is None:
            idx = LANG_CYCLE.index(self.language) if self.language in LANG_CYCLE else -1
            lang = LANG_CYCLE[(idx + 1) % len(LANG_CYCLE)]
        if lang not in LANG_CYCLE + ["en", "auto"]:
            raise ValueError(f"language must be one of it, fr, qc, en, auto (got {lang!r})")
        self.language = lang
        self.cfg["general"]["language"] = lang
        try:
            config.save_value("general", "language", lang)  # remembered after restart
        except OSError as exc:
            log.warning("cannot save language: %s", exc)
        self._notify(t("language_set", self.ui, lang=lang_name(lang, self.ui)))
        return lang

    # -------------------------------------------------------------- model --
    def set_model(self, model: str) -> str:
        """Change engine/precision (parakeet-v3 / small / medium / large-v3-turbo); downloads it once if needed."""
        if model not in MODELS:
            raise ValueError(f"model must be one of {', '.join(MODELS)} (got {model!r})")
        if self.meeting or self.state != "idle":
            raise RuntimeError("busy")
        if self.engine_busy:
            raise RuntimeError(t("model_busy", self.ui))
        if model == self.cfg["stt"].get("model") and self.engine == "ready":
            return model
        self.cfg["stt"]["model"] = model
        self.engine = "loading"          # set now so a second click is refused at once
        try:
            config.save_value("stt", "model", model)
        except OSError as exc:
            log.warning("cannot save model: %s", exc)
        self.backend = stt.make_backend(self.cfg, self._vocab_prompt())
        threading.Thread(target=_prepare_engine, args=(self,), daemon=True).start()
        return model

    # ------------------------------------------------------------ meeting --
    def meeting_start(self, title: str = "") -> str:
        with self._lock:
            if self.meeting is not None:
                return str(self.meeting.path)
            if self.engine_busy:
                self._tell("engine_wait")
                return self.engine
            if self.state == "recording" and self.recorder:
                self.recorder.stop()
                self._drop_live()
            self._refresh_vocab()
            session = MeetingSession(self.cfg, self.backend, title, on_error=self._error, vocab=self.vocab)
            try:
                path = session.start()
            except audio.AudioError as exc:
                self._error(str(exc))
                return "error"
            self.meeting = session
            self.state = "meeting"
            self._quiet_since = None
        self._notify(t("meeting_started", self.ui, path=path), "normal")
        return str(path)

    def meeting_stop(self) -> str:
        with self._lock:
            session, self.meeting = self.meeting, None
        if session is None:
            return "no-meeting"
        self.state = "summarising"
        try:
            path = session.stop()
            self.last_notes = str(path)
            self.last_notes_preview = session.preview(final=True)
            self.last_kind = "meeting"
        finally:
            with self._lock:
                if self.state == "summarising":
                    self.state = "transcribing" if self._pending else "idle"
        self._notify(t("meeting_stopped", self.ui, path=path), "normal")
        return str(path)

    # ------------------------------------------------- switch while recording --
    def switch_to_meeting(self, title: str = "") -> str:
        """Dictation -> meeting without losing a word: what you said so far becomes the
        first seconds of the meeting (Giorgio, 17/12/2026)."""
        with self._lock:
            if self.meeting is not None:
                return str(self.meeting.path)
            if self.state != "recording" or self.recorder is None:
                return self.state
            pcm = self.recorder.stop()
            self._drop_live()                  # the meeting transcribes all of it again, with times
            self.state = "idle"
            self._refresh_vocab()
            session = MeetingSession(self.cfg, self.backend, title, on_error=self._error, vocab=self.vocab)
            try:
                path = session.start(lead_in=pcm)
            except Exception as exc:  # noqa: BLE001 - never lose what was said: transcribe it as a dictation
                log.warning("switch to a meeting failed (%s): the dictation is transcribed instead", exc)
                try:
                    session._queue.put(None)          # let its worker thread end
                except Exception:  # noqa: BLE001
                    pass
                self._error(str(exc))
                self._queue_dictation(pcm, self._target)
                return "error"
            self.meeting = session
            self.state = "meeting"
            self._quiet_since = None
        log.info("dictation switched to a meeting (%.1f s carried over)",
                 audio.duration(pcm, self.cfg["audio"]["sample_rate"]))
        self._notify(t("meeting_started", self.ui, path=path), "normal")
        return str(path)

    def switch_to_dictation(self, target: str = "clipboard") -> str:
        """Meeting -> dictation: the meeting is closed and its notes are written in the
        background, while the dictation starts at once."""
        with self._lock:
            session, self.meeting = self.meeting, None
            if session is None:
                return self.state
            self.state = "transcribing" if self._pending else "idle"
            try:
                session.stop_recording()
            except Exception:  # noqa: BLE001 - the notes are still finished below
                log.exception("meeting microphone did not stop cleanly")
        result = self.start_dictation(target)

        def finish():
            try:
                path = session.stop()
                self.last_notes = str(path)
                self.last_notes_preview = session.preview(final=True)
                self.last_kind = "meeting"
                self._notify(t("meeting_stopped", self.ui, path=path), "normal")
            except Exception:  # noqa: BLE001 - the dictation goes on whatever happens
                log.exception("meeting not finished after the switch")
        threading.Thread(target=finish, daemon=True).start()
        return result

    # ------------------------------------------------------------- status --
    def face(self) -> str:
        """Mood of the little face next to the red light and in the wave."""
        if self.state == "recording" and self.recorder:
            voice = getattr(self.recorder, "voice", None)
            return self._quiet_grace(voice() if voice else "good", DICTATION_QUIET_GRACE)
        if self.meeting is not None:
            rec = getattr(self.meeting, "_recorder", None)
            mood = rec.voice() if rec is not None and hasattr(rec, "voice") else "good"
            if mood == "silent" and self._others_level(rec) >= OTHERS_HEARD:
                mood = "good"        # you are listening to the others: the call arrives
            return self._quiet_grace(mood, MEETING_QUIET_GRACE)
        if self.state in ("transcribing", "summarising"):
            return "thinking"
        if self.doubt_at and time.monotonic() - self.doubt_at < DOUBT_SECONDS:
            return "doubt"
        return ""

    def _quiet_grace(self, mood: str, grace: float) -> str:
        """Silence turns red ("nothing heard, check the microphone") only when it lasts:
        a pause before you speak, or a meeting where you listen, is normal."""
        if mood != "silent":
            self._quiet_since = None
            return mood
        now = time.monotonic()
        if self._quiet_since is None:
            self._quiet_since = now
        return "listening" if now - self._quiet_since < grace else "silent"

    @staticmethod
    def _others_level(rec) -> float:
        out = getattr(rec, "out_level", None)
        try:
            return float(out()) if callable(out) else 0.0
        except Exception:      # never let the window break the recording
            return 0.0

    def _level(self) -> float:
        """Live loudness for the window: your voice while dictating; in a meeting, you or the call."""
        if self.state == "recording" and self.recorder:
            return round(float(self.recorder.level or 0.0), 3)
        if self.meeting is not None:
            rec = getattr(self.meeting, "_recorder", None)
            if rec is None:
                return 0.0
            try:
                mine = float(rec.level or 0.0)
            except Exception:
                mine = 0.0
            return round(max(mine, self._others_level(rec)), 3)
        return 0.0

    def _meeting_preview(self) -> str:
        session = self.meeting
        if session is None:
            return ""
        try:
            return session.preview()
        except Exception:      # never let the window break the recording
            return ""

    def status(self) -> dict:
        from . import __version__
        return {
            "version": __version__,      # the window restarts a service left over from an older Parlà
            "face": self.face(),
            "confidence": self.confidence,
            "state": self.state,
            "language": self.language,
            "model": self.cfg["stt"].get("model", ""),
            "level": self._level(),
            "backend": self.cfg["stt"]["backend"],
            "engine": self.engine,
            "engine_message": self.engine_message,
            "progress": self.progress,
            "notice": self.notice if time.monotonic() - self.notice_at < 8 else "",
            "meeting": str(self.meeting.path) if self.meeting else None,
            "meeting_live": self._meeting_preview(),
            "last_kind": self.last_kind,
            "last_notes": self.last_notes,
            "last_notes_preview": self.last_notes_preview,
            "last_text": self.last_text,
            **self._live_status(),
            "last_error": self.last_error,
            "notes_dir": str(config.notes_dir(self.cfg)),
            "queued": self._pending,                 # dictations still being transcribed
        }

    def handle(self, request: dict) -> dict:
        cmd = request.get("cmd")
        arg = request.get("arg")
        actions = {
            "toggle": lambda: self.toggle(arg or "focus"),
            "start": lambda: self.start_dictation(arg or "focus"),
            "stop": lambda: self.stop_dictation(),
            "cancel": lambda: self.stop_dictation(cancel=True),
            "lang": lambda: self.set_language(arg or None),
            "model": lambda: self.set_model(arg or ""),
            "meeting-start": lambda: self.meeting_start(arg or ""),
            "meeting-stop": lambda: self.meeting_stop(),
            "meeting-toggle": lambda: self.meeting_stop() if self.meeting else self.meeting_start(arg or ""),
            "switch-meeting": lambda: self.switch_to_meeting(arg or ""),
            "switch-dictation": lambda: self.switch_to_dictation(arg or "clipboard"),
            "paste-last": lambda: self.injector.paste_last(),
            "status": lambda: self.status(),
            "ping": lambda: "pong",
        }
        if cmd not in actions:
            return {"ok": False, "error": f"unknown command {cmd!r}"}
        try:
            return {"ok": True, "result": actions[cmd]()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------ socket --

def serve_socket(controller: Controller, path: Path, stop: threading.Event) -> None:
    from .platforms import current

    plat = current()
    srv = plat.ipc_listen(path)  # Unix socket on Linux (see platforms/)
    srv.settimeout(0.5)
    while not stop.is_set():
        try:
            conn, _ = srv.accept()
        except TimeoutError:
            continue
        threading.Thread(target=_serve_one, args=(controller, conn, srv), daemon=True).start()
    srv.close()
    plat.ipc_close(path)


def _serve_one(controller: Controller, conn: socket.socket, server: socket.socket | None = None) -> None:
    from .platforms import current

    with conn:
        conn.settimeout(5)
        try:
            data = current().ipc_receive(conn, server).decode("utf-8")
            request = json.loads(data or "{}")
            if not isinstance(request, dict) or not isinstance(request.get("cmd", ""), str):
                raise ValueError("bad request")
            reply = controller.handle(request)
        except Exception as exc:  # malformed request: answer, never kill the thread silently
            reply = {"ok": False, "error": str(exc)[:200]}
        try:
            conn.settimeout(None)  # meeting-stop may take a while (summary)
            conn.sendall(json.dumps(reply).encode("utf-8"))
        except OSError:
            pass


def send(cmd: str, arg: str | None = None, timeout: float = 600) -> dict:
    """Client side: send a command to the running daemon."""
    from .platforms import current

    sock = current().ipc_connect(config.socket_path(), timeout)
    with sock:
        sock.sendall(json.dumps({"cmd": cmd, "arg": arg}).encode("utf-8"))
        sock.shutdown(socket.SHUT_WR)
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
    return json.loads(b"".join(chunks).decode("utf-8"))


def is_running() -> bool:
    try:
        return send("ping", timeout=2).get("result") == "pong"
    except (ConnectionError, OSError, json.JSONDecodeError):
        return False


def restart_stale_service(wait: float = 8.0) -> bool:
    """Stop this user's service from an older Parlà (still running after a package update) and
    start the new one. Old services have no "quit" command: SIGTERM, which they all handle."""
    from .platforms import current
    current().stop_old_service()
    deadline = time.monotonic() + 5
    while is_running() and time.monotonic() < deadline:
        time.sleep(0.25)
    return spawn_background(wait)


def spawn_background(wait: float = 8.0) -> bool:
    """Start the daemon detached (used by the CLI and the window). True if it answers."""
    if is_running():
        return True
    from .platforms import parla_command

    cmd = parla_command() + ["daemon"]
    with open(log_path(), "ab") as out:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        time.sleep(0.25)
        if is_running():
            return True
    return False


# --------------------------------------------------------------------- run --

def _setup_logging() -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if not any(isinstance(h, logging.handlers.RotatingFileHandler) for h in root.handlers):
        fh = logging.handlers.RotatingFileHandler(log_path(), maxBytes=1_000_000, backupCount=2)
        fh.setFormatter(fmt)
        root.addHandler(fh)
    if sys.stderr and sys.stderr.isatty():
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)


def _prepare_engine(controller: Controller) -> None:
    """Make sure the local engine is installed and the model loaded (background).

    Runs one at a time: a second call waits for the first to finish."""
    if controller.cfg["stt"]["backend"] != "faster-whisper":
        controller.engine = "ready"
        return
    with controller._engine_lock:
        _prepare_engine_locked(controller)


def _download_if_needed(controller: Controller) -> None:
    """Download the chosen model with a visible percentage (only the first time)."""
    name = controller.cfg["stt"].get("model", "small")
    root = config.data_dir() / "models"
    parakeet = stt.is_parakeet(name)
    if (stt.parakeet_path(root) if parakeet else stt.cached_model_path(name, root)):
        return
    controller.engine = "downloading"
    controller.progress = 0
    controller.engine_message = t("engine_downloading", controller.ui, model=name)
    controller._notify(controller.engine_message, "normal")
    log.info("downloading model %s", name)

    def on_progress(pct: int) -> None:
        controller.progress = pct

    try:
        if parakeet:
            stt.download_parakeet(root, on_progress)
        else:
            stt.download_model(name, root, on_progress)
    finally:
        controller.progress = None
    log.info("model %s downloaded", name)


def _prepare_engine_locked(controller: Controller) -> None:
    try:
        if not engine.is_installed():
            controller.engine = "installing"
            controller.engine_message = t("engine_installing", controller.ui)
            controller._notify(controller.engine_message, "normal")
            engine.install(log.info)
        elif engine.needs_update():
            # A new Parlà version ships new pinned engine versions: install them, then restart.
            controller.engine = "installing"
            controller.engine_message = t("engine_updating", controller.ui)
            controller._notify(controller.engine_message, "normal")
            try:
                engine.update(log.info)
                log.info("restarting with the updated engine")
                os.kill(os.getpid(), signal.SIGUSR1)
                return
            except engine.EngineError as exc:  # e.g. offline: keep the engine that works
                log.warning("engine update postponed: %s", exc)
        if engine.must_restart_in_venv():
            try:
                import faster_whisper  # noqa: F401
            except ImportError:
                log.info("restarting inside the engine venv")
                os.kill(os.getpid(), signal.SIGUSR1)  # main thread re-execs
                return
        _download_if_needed(controller)
        controller.engine = "loading"
        controller.engine_message = t("engine_loading", controller.ui)
        controller._notify(controller.engine_message)
        controller.progress = 0

        def on_progress(pct: int) -> None:
            controller.progress = pct

        try:
            try:
                controller.backend.warm_up(on_progress)
            except TypeError:                    # backends without progress support
                controller.backend.warm_up()
        finally:
            controller.progress = None
        controller.engine, controller.engine_message = "ready", ""
        controller._notify(t("engine_ready", controller.ui))
        log.info("model loaded")
    except engine.EngineNeedsUv as exc:
        controller.engine = "error"
        controller.engine_message = t("engine_needs_uv", controller.ui, cmd=exc.hint)
        controller._error(controller.engine_message)
        log.error("%s", exc)
    except (engine.EngineError, stt.STTError, Exception) as exc:  # noqa: BLE001
        controller.engine = "error"
        controller.engine_message = str(exc)
        controller._error(str(exc))


def run(cfg: dict) -> int:
    _setup_logging()
    if is_running():
        log.info("already running")
        return 0
    controller = Controller(cfg)
    stop = threading.Event()
    reexec = threading.Event()

    def shutdown(*_):
        stop.set()

    def restart_in_venv(*_):
        reexec.set()
        stop.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGUSR1, restart_in_venv)

    sock_thread = threading.Thread(
        target=serve_socket, args=(controller, config.socket_path(), stop), daemon=True
    )
    sock_thread.start()
    threading.Thread(target=_prepare_engine, args=(controller,), daemon=True).start()

    controller._notify(t("ready", controller.ui))
    log.info("ready; socket %s; python %s", config.socket_path(), sys.executable)
    while not stop.wait(1):
        pass
    if controller.meeting is not None:
        controller.meeting_stop()
    controller.injector.keyboard.close()
    sock_thread.join(timeout=2)
    if reexec.is_set():
        engine.reexec_in_venv()
    return 0
