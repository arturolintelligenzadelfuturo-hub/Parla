"""Speech-to-text backends with a common interface.

Every backend implements ``transcribe(wav: bytes, language: str) -> Result``
where ``language`` is "it", "fr", "en" or "auto".
"""

from __future__ import annotations

import threading
from pathlib import Path

import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass

# A short prompt in the target language nudges Whisper towards correct
# punctuation, accents and apostrophes ("l'ho", "c'est", "perché", "déjà").
LANGUAGE_PROMPTS = {
    "it": "Ciao, com'è andata? Bene, grazie. Perché no? Allora ci sentiamo più tardi, è già tutto pronto.",
    "fr": "Bonjour, ça va ? Très bien, merci. C'est déjà prêt, n'est-ce pas ? Voilà la liste.",
    "qc": "Bonjour, ça va bien? Oui, merci. Je t'envoie un courriel cet après-midi. On se voit en fin de semaine.",
    "en": "Hello, how are you? Fine, thanks. Here's the list: one, two, three.",
}


def whisper_lang(language: str) -> str:
    """Whisper has no separate Québec French: it is French with its own prompt."""
    return "fr" if language == "qc" else language


class STTError(RuntimeError):
    pass


@dataclass
class Result:
    text: str
    language: str | None = None
    confidence: float | None = None   # 0..1 from Whisper's log-probabilities; None = unknown
    # (start, end, text) in seconds; filled when the engine can give them (meetings)
    words: list[tuple[float, float, str]] | None = None
    segments: list[tuple[float, float, str]] | None = None


def _get(seg, key, default=None):
    return seg.get(key, default) if isinstance(seg, dict) else getattr(seg, key, default)


def is_hallucination(seg) -> bool:
    """Whisper segments that are most likely not speech: invented text on noise or silence,
    or the same few words repeated over and over."""
    try:
        nsp = float(_get(seg, "no_speech_prob", 0) or 0)
        lp = float(_get(seg, "avg_logprob", 0) or 0)
        cr = float(_get(seg, "compression_ratio", 0) or 0)
    except (TypeError, ValueError):
        return False
    return (nsp > 0.6 and lp < -0.8) or cr > 2.4 or lp < -1.6


def with_context(prompt: str, context: str, limit: int = 220) -> str:
    """Whisper prompt + the end of what was said just before (meetings): it keeps names and
    the topic consistent from one chunk to the next."""
    context = " ".join(context.split())[-limit:]
    if context and " " in context:
        context = context.split(" ", 1)[1]      # do not start in the middle of a word
    return " ".join(p for p in (prompt, context) if p).strip()


def segments_confidence(segments) -> float | None:
    """Average confidence of Whisper segments, weighted by their length.

    Each segment has ``avg_logprob`` (mean log-probability of its words) and
    ``no_speech_prob``; exp(avg_logprob) is the typical probability of a word,
    lowered when Whisper thinks the segment may not be speech at all.
    Works with faster-whisper objects and with verbose_json dicts."""
    import math

    total = weight = 0.0
    for seg in segments:
        get = seg.get if isinstance(seg, dict) else (lambda k, d=None, _s=seg: getattr(_s, k, d))
        lp = get("avg_logprob")
        if lp is None:
            continue
        try:
            start, end = float(get("start", 0) or 0), float(get("end", 0) or 0)
            conf = math.exp(min(0.0, float(lp)))
            nsp = float(get("no_speech_prob", 0) or 0)
        except (TypeError, ValueError):
            continue
        if nsp > 0.6:
            conf *= 1 - nsp
        w = max(0.1, end - start)
        total += conf * w
        weight += w
    return round(total / weight, 3) if weight else None


def build_prompt(language: str, vocabulary: str = "") -> str:
    prompt = LANGUAGE_PROMPTS.get(language, "")
    vocab = ", ".join(w.strip() for w in vocabulary.split(",") if w.strip())
    if vocab:
        prompt = f"{prompt} {vocab}.".strip()
    return prompt


# Voice detection before Whisper: the defaults cut the first and last syllable of a short
# dictation and drop words said softly. Lower threshold, more margin around speech.
VAD_PARAMETERS = {"threshold": 0.35, "min_silence_duration_ms": 700, "speech_pad_ms": 500}


class Backend:
    def transcribe(self, wav: bytes, language: str) -> Result:  # pragma: no cover - interface
        raise NotImplementedError


def wav_to_float32(wav: bytes):
    """16-bit PCM WAV bytes -> mono float32 numpy array in [-1, 1] at 16 kHz."""
    import wave

    import numpy as np

    with wave.open(io.BytesIO(wav), "rb") as w:
        if w.getsampwidth() != 2:
            raise STTError("only 16-bit WAV is supported")
        channels, rate = w.getnchannels(), w.getframerate()
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != 16000 and len(samples):
        # Linear resampling is enough for speech recognition.
        n = int(len(samples) * 16000 / rate)
        samples = np.interp(np.linspace(0, len(samples) - 1, n), np.arange(len(samples)), samples)
    return samples.astype(np.float32)


# Download sizes (bytes) used when the Hub cannot be asked; only for the percentage.
EXPECTED_BYTES = {"small": 484_000_000, "medium": 1_530_000_000, "large-v3-turbo": 1_620_000_000}
MODEL_FILES = ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*")


def model_repo(name: str) -> str:
    try:
        from faster_whisper.utils import _MODELS
        return _MODELS.get(name, name)
    except Exception:  # noqa: BLE001
        return {"small": "Systran/faster-whisper-small", "medium": "Systran/faster-whisper-medium",
                "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo"}.get(name, name)


def cached_model_path(name: str, root: Path) -> str | None:
    """Local folder of an already downloaded model, without touching the network."""
    if Path(name).is_dir():
        return name
    try:
        from faster_whisper.utils import download_model
        return download_model(name, local_files_only=True, cache_dir=str(root))
    except Exception:  # noqa: BLE001 - not cached (or faster-whisper missing)
        return None


def _dir_bytes(path: Path) -> int:
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file() and not p.is_symlink():
                total += p.stat().st_size
        except OSError:
            pass
    return total


def _expected_bytes(name: str, repo: str) -> int:
    try:
        import fnmatch

        from huggingface_hub import HfApi
        info = HfApi().model_info(repo, files_metadata=True, timeout=10)
        size = sum(s.size or 0 for s in info.siblings
                   if any(fnmatch.fnmatch(s.rfilename, pat) for pat in MODEL_FILES))
        if size > 0:
            return size
    except Exception:  # noqa: BLE001
        pass
    return EXPECTED_BYTES.get(name, 1_000_000_000)


def download_model(name: str, root: Path, on_progress=lambda pct: None) -> str:
    """Download a Whisper model into ``root`` and report 0..100 while it arrives."""
    from faster_whisper.utils import download_model as fw_download

    repo = model_repo(name)
    folder = root / ("models--" + repo.replace("/", "--"))
    before = _dir_bytes(folder) if folder.exists() else 0
    total = max(1, _expected_bytes(name, repo))
    done = threading.Event()

    def watch():
        while not done.wait(0.5):
            now = _dir_bytes(folder) if folder.exists() else 0
            on_progress(min(99, int(100 * max(now, before) / total)))

    threading.Thread(target=watch, daemon=True).start()
    try:
        path = fw_download(name, cache_dir=str(root))
    finally:
        done.set()
    on_progress(100)
    return path


def read_with_progress(folder: Path, on_progress, chunk: int = 8 << 20) -> None:
    """Read the model files once (into the disk cache) reporting 0..95 %; loading is then quick."""
    files = [p for p in folder.iterdir() if p.is_file()]
    total = max(1, sum(p.stat().st_size for p in files))
    done = 0
    for p in files:
        with open(p, "rb") as fh:
            while data := fh.read(chunk):
                done += len(data)
                on_progress(min(95, int(95 * done / total)))


class FasterWhisperBackend(Backend):
    """Local transcription with faster-whisper (CTranslate2)."""

    def __init__(self, model: str, device: str, compute_type: str, vocabulary: str = ""):
        self.model_name = model
        self.device = device
        self.compute_type = compute_type
        self.vocabulary = vocabulary
        self._model = None

    def _load(self):
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise STTError(
                    "faster-whisper is not installed. Run: parla setup-local"
                ) from exc
            from .config import data_dir

            root = data_dir() / "models"
            self._model = WhisperModel(
                cached_model_path(self.model_name, root) or self.model_name,  # offline when cached
                device=self.device,
                compute_type=self.compute_type,
                download_root=str(root),
            )
        return self._model

    def warm_up(self, on_progress=None) -> None:
        """Load the model; with ``on_progress`` report 0..100 while its files are read from disk."""
        if self._model is None and on_progress is not None:
            from .config import data_dir
            path = cached_model_path(self.model_name, data_dir() / "models")
            if path:
                read_with_progress(Path(path), on_progress)
        self._load()
        if on_progress is not None:
            on_progress(100)

    def _hotwords(self) -> dict:
        """Names from the personal vocabulary (faster-whisper >= 1.0.2 only)."""
        if not self.vocabulary:
            return {}
        try:
            import inspect

            from faster_whisper import WhisperModel
            if "hotwords" not in inspect.signature(WhisperModel.transcribe).parameters:
                return {}
        except (ImportError, ValueError, TypeError):
            return {}
        return {"hotwords": self.vocabulary.replace(",", " ")}

    def transcribe(self, wav: bytes, language: str, context: str = "", words: bool = False) -> Result:
        model = self._load()
        lang = None if language == "auto" else whisper_lang(language)
        hotwords = self._hotwords()
        # Pass decoded samples, not a file: faster-whisper would otherwise decode
        # with PyAV, whose API changed (e.g. "metadata_errors" removed in PyAV 14)
        # and breaks with the version some distributions ship.
        segments, info = model.transcribe(
            wav_to_float32(wav),
            language=lang,
            beam_size=5,
            vad_filter=True,
            vad_parameters=VAD_PARAMETERS,
            # The personal words go either in the hotwords or in the prompt, not in both:
            # twice over, Whisper writes them even where they were not said
            # (e.g. the verb "parla" turned into the name "Parlà").
            initial_prompt=with_context(build_prompt(language if language != "auto" else "",
                                                     "" if hotwords else self.vocabulary),
                                        context) or None,
            condition_on_previous_text=False,
            word_timestamps=words,
            **hotwords,
        )
        segments = [seg for seg in segments if not is_hallucination(seg)]
        text = " ".join(seg.text.strip() for seg in segments).strip()
        word_list = None
        if words:
            word_list = [(float(w.start), float(w.end), w.word)
                         for seg in segments for w in (getattr(seg, "words", None) or [])]
        return Result(text=text, language=getattr(info, "language", lang),
                      confidence=segments_confidence(segments), words=word_list,
                      segments=[(float(_get(seg, "start", 0) or 0), float(_get(seg, "end", 0) or 0),
                                 seg.text.strip()) for seg in segments])


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects only within the same host: the API key must not leave the server
    the user configured."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old = urllib.parse.urlsplit(req.full_url)
        new = urllib.parse.urlsplit(urllib.parse.urljoin(req.full_url, newurl))
        if (new.scheme, new.netloc.lower()) != (old.scheme, old.netloc.lower()):
            return None         # urllib then raises HTTPError for the redirect
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_SameHostRedirect)


class ServerBackend(Backend):
    """OpenAI-compatible /v1/audio/transcriptions endpoint.

    Works with faster-whisper-server / speaches, whisper.cpp's server,
    LocalAI, or a cloud API. Ideal for running the model on a LAN machine.
    """

    def __init__(self, url: str, model: str, api_key: str = "", vocabulary: str = "", timeout: int = 120):
        self.url = url
        self.model = model
        self.api_key = api_key or os.environ.get("PARLA_API_KEY", "")
        self.vocabulary = vocabulary
        self.timeout = timeout

    @staticmethod
    def _multipart(fields: dict[str, str], wav: bytes) -> tuple[bytes, str]:
        boundary = uuid.uuid4().hex
        parts: list[bytes] = []
        for name, value in fields.items():
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
            )
        parts.append(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
                "Content-Type: audio/wav\r\n\r\n"
            ).encode()
            + wav
            + b"\r\n"
        )
        parts.append(f"--{boundary}--\r\n".encode())
        return b"".join(parts), f"multipart/form-data; boundary={boundary}"

    def transcribe(self, wav: bytes, language: str, context: str = "", words: bool = False) -> Result:
        fields = {"model": self.model, "response_format": "verbose_json", "temperature": "0"}
        if words:
            fields["timestamp_granularities[]"] = "word"
        if language != "auto":
            fields["language"] = whisper_lang(language)
        prompt = with_context(build_prompt(language if language != "auto" else "", self.vocabulary), context)
        if prompt:
            fields["prompt"] = prompt
        from .cleanup import check_http_url
        try:
            check_http_url(self.url)
        except ValueError as exc:
            raise STTError(str(exc)) from exc
        body, ctype = self._multipart(fields, wav)
        req = urllib.request.Request(self.url, data=body, method="POST")
        req.add_header("Content-Type", ctype)
        if self.api_key:
            req.add_header("Authorization", f"Bearer {self.api_key}")
        try:
            with _OPENER.open(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                ctype = resp.headers.get_content_type() if resp.headers else ""
            if ctype == "text/html":
                raise STTError(f"{self.url} answered with a web page, not a transcription "
                               "(captive portal or wrong address?)")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise STTError(f"Server error {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise STTError(f"Cannot reach transcription server {self.url}: {exc}") from exc
        return self.parse_response(raw)

    @staticmethod
    def parse_response(raw: str) -> Result:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            if re.match(r"\s*<(?:!doctype|html|head|body)\b", raw, re.I):
                raise STTError("the server answered with a web page, not a transcription "
                               "(captive portal or wrong address?)") from None
            return Result(text=raw.strip())
        if not isinstance(data, dict):
            raise STTError("unexpected answer from the transcription server")
        lang = data.get("language")
        # Some servers return full names ("italian"); normalise to ISO codes.
        names = {"italian": "it", "french": "fr", "english": "en"}
        if isinstance(lang, str):
            lang = names.get(lang.lower(), lang.lower())
        segs = data.get("segments")
        if not isinstance(segs, list):
            return Result(text=(data.get("text") or "").strip(), language=lang)
        kept = [s for s in segs if isinstance(s, dict) and not is_hallucination(s)]
        text = " ".join(str(s.get("text", "")).strip() for s in kept).strip() if segs else ""
        words = None
        raw_words = data.get("words") or [w for s in kept for w in (s.get("words") or [])]
        if raw_words:
            try:
                words = [(float(w["start"]), float(w["end"]), str(w.get("word", ""))) for w in raw_words]
            except (KeyError, TypeError, ValueError):
                words = None
        try:
            spans = [(float(s.get("start", 0)), float(s.get("end", 0)), str(s.get("text", "")).strip())
                     for s in kept]
        except (TypeError, ValueError):
            spans = None
        return Result(text=text if segs else (data.get("text") or "").strip(), language=lang, confidence=segments_confidence(kept), words=words, segments=spans)


class WhisperCppBackend(Backend):
    """whisper.cpp command-line binary (whisper-cli)."""

    def __init__(self, binary: str, model_path: str, vocabulary: str = ""):
        self.binary = binary
        self.model_path = os.path.expanduser(model_path)
        self.vocabulary = vocabulary

    def transcribe(self, wav: bytes, language: str) -> Result:
        if not shutil.which(self.binary):
            raise STTError(f"whisper.cpp binary {self.binary!r} not found")
        if not os.path.exists(self.model_path):
            raise STTError(f"whisper.cpp model not found: {self.model_path}")
        with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
            tmp.write(wav)
            tmp.flush()
            cmd = [self.binary, "-m", self.model_path, "-f", tmp.name, "-nt", "-np",
                   "-l", whisper_lang(language)]
            prompt = build_prompt(language if language != "auto" else "", self.vocabulary)
            if prompt:
                cmd += ["--prompt", prompt]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if proc.returncode != 0:
            raise STTError(f"whisper.cpp failed: {proc.stderr.strip()[:300]}")
        text = " ".join(line.strip() for line in proc.stdout.splitlines() if line.strip())
        return Result(text=text, language=None if language == "auto" else language)


def make_backend(cfg: dict, vocabulary: str | None = None) -> Backend:
    stt = cfg["stt"]
    vocab = stt.get("vocabulary", "") if vocabulary is None else vocabulary
    if stt["backend"] == "faster-whisper":
        return FasterWhisperBackend(stt["model"], stt["device"], stt["compute_type"], vocab)
    if stt["backend"] == "server":
        return ServerBackend(stt["server_url"], stt["server_model"], stt.get("api_key", ""), vocab)
    return WhisperCppBackend(stt["whisper_cpp_bin"], stt["whisper_cpp_model"], vocab)
