"""Speech-to-text backends with a common interface.

Every backend implements ``transcribe(wav: bytes, language: str) -> Result``
where ``language`` is "it", "fr", "en" or "auto".

Local engines: Parakeet TDT 0.6B v3 (NVIDIA, 25 European languages, via sherpa-onnx,
the default since 0.15) and Whisper (faster-whisper), kept as the alternative.
"""

from __future__ import annotations

import threading
from pathlib import Path

import io
import json
import os
import shutil
import subprocess
import tempfile
import urllib.error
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
        from .cleanup import check_http_url, open_url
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
            with open_url(req, self.timeout) as resp:
                raw = resp.read().decode("utf-8")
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
            return Result(text=raw.strip())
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


# ------------------------------------------------------------ Parakeet --
# Parakeet TDT 0.6B v3 (CC-BY-4.0), int8 ONNX export published by the sherpa-onnx project.
# The archive is pinned by its SHA-256: a changed or damaged download is refused.
PARAKEET = "parakeet-v3"
PARAKEET_DIR = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
PARAKEET_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
                + PARAKEET_DIR + ".tar.bz2")
PARAKEET_SHA256 = "a2bc508667e1016024d4a335627c1f3d866a0b9e70a2279fed299b18e756e3d1"
PARAKEET_BYTES = 488_251_891
PARAKEET_FILES = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")


def is_parakeet(model: str) -> bool:
    return model == PARAKEET


def parakeet_path(root: Path) -> Path | None:
    """Folder of the downloaded Parakeet model, None when it is missing or incomplete."""
    folder = root / PARAKEET_DIR
    return folder if all((folder / f).is_file() for f in PARAKEET_FILES) else None


def download_parakeet(root: Path, on_progress=lambda pct: None, url: str = PARAKEET_URL,
                      sha256: str = PARAKEET_SHA256, size: int = PARAKEET_BYTES) -> Path:
    """Download and unpack Parakeet into ``root``; report 0..100 (download 0..90, unpack 90..100)."""
    import hashlib
    import tarfile

    root.mkdir(parents=True, exist_ok=True)
    part = root / (PARAKEET_DIR + ".tar.bz2.part")
    digest = hashlib.sha256()
    done = 0
    try:
        with urllib.request.urlopen(url, timeout=60) as resp, open(part, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0) or size
            while chunk := resp.read(1 << 20):
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                on_progress(min(90, int(90 * done / max(1, total))))
        if sha256 and digest.hexdigest() != sha256:
            raise STTError("Parakeet download is damaged or changed (checksum mismatch): try again")
        on_progress(91)
        with tarfile.open(part, "r:bz2") as tar:
            members = [m for m in tar.getmembers()
                       if m.isfile() and m.name.startswith(PARAKEET_DIR + "/")
                       and "/test_wavs/" not in m.name and ".." not in m.name.split("/")]
            if hasattr(tarfile, "data_filter"):
                tar.extractall(root, members=members, filter="data")
            else:  # pragma: no cover - Python without PEP 706
                tar.extractall(root, members=members)
    except (urllib.error.URLError, TimeoutError, OSError, tarfile.TarError) as exc:
        raise STTError(f"cannot download the Parakeet model: {exc}") from exc
    finally:
        part.unlink(missing_ok=True)
    path = parakeet_path(root)
    if path is None:
        raise STTError("the Parakeet model archive is incomplete")
    on_progress(100)
    return path


def tokens_to_words(tokens, timestamps, end: float) -> list[tuple[float, float, str]]:
    """Join sherpa-onnx BPE tokens (a word starts with a space) into (start, end, word)."""
    words: list[list] = []
    for tok, ts in zip(tokens, timestamps):
        if not tok:
            continue
        if tok.startswith(" ") or not words:
            words.append([float(ts), float(ts), tok.strip()])
        else:
            words[-1][2] += tok
        words[-1][1] = float(ts)
    for i, w in enumerate(words):         # a word lasts until the next one starts
        w[1] = words[i + 1][0] if i + 1 < len(words) else max(w[1], end)
    return [(s, e, t) for s, e, t in words if t]


def words_to_segments(words, max_gap: float = 1.2, max_len: float = 20.0) -> list[tuple[float, float, str]]:
    """Group words into sentence-like spans: split on . ? ! or on a pause."""
    segs: list[tuple[float, float, str]] = []
    cur: list[tuple[float, float, str]] = []
    for w in words:
        if cur and (w[0] - cur[-1][1] > max_gap or w[1] - cur[0][0] > max_len):
            segs.append((cur[0][0], cur[-1][1], " ".join(x[2] for x in cur)))
            cur = []
        cur.append(w)
        if w[2][-1:] in ".?!":
            segs.append((cur[0][0], cur[-1][1], " ".join(x[2] for x in cur)))
            cur = []
    if cur:
        segs.append((cur[0][0], cur[-1][1], " ".join(x[2] for x in cur)))
    return segs


# Parakeet looks at the whole recording at once: memory and time grow much faster than the
# length (a 5-minute dictation took 4 GB). Longer audio is cut at quiet points into pieces
# of 20-30 s (the last one up to 40 s), as Whisper does with its 30-second windows.
PIECE_SECONDS = 30.0
PIECE_MIN_SECONDS = 20.0


def split_points(samples, rate: int = 16000, piece: float = PIECE_SECONDS,
                 shortest: float = PIECE_MIN_SECONDS, window: float = 0.1) -> list[int]:
    """Sample offsets where long audio is cut: the quietest 0.1 s between ``shortest`` and
    ``piece`` seconds after the previous cut. [] when the audio fits in one piece."""
    import numpy as np

    n, size, low, win = len(samples), int(piece * rate), int(shortest * rate), int(window * rate)
    if n <= size + low:          # up to ~50 s: one piece (no cut in the middle of a sentence)
        return []
    cuts, start = [], 0
    while n - start > size + low // 2:
        seg = np.asarray(samples[start + low:start + size], dtype=np.float32)
        frames = len(seg) // win
        energy = (seg[:frames * win].reshape(frames, win) ** 2).sum(axis=1)
        cut = start + low + int(energy.argmin()) * win + win // 2
        cuts.append(cut)
        start = cut
    return cuts


def parakeet_confidence(log_probs) -> float | None:
    """0..1 from Parakeet's token log-probabilities, on the scale of Whisper's confidence.

    The mean token probability is about 0.97 on clear speech and 0.55-0.83 when words are
    wrong (FLEURS test, with noise); 0.9 maps to 0.5, the "doubt" threshold of the face."""
    import math

    lp = [float(x) for x in (log_probs or [])]
    if not lp:
        return None
    mean = math.exp(sum(lp) / len(lp))
    return round(min(1.0, max(0.0, (mean - 0.8) / 0.2)), 3)


class ParakeetBackend(Backend):
    """Local transcription with Parakeet TDT 0.6B v3 through sherpa-onnx, on the CPU.

    Parakeet recognises the language by itself and takes no prompt: the personal
    vocabulary works through its automatic fixes ("wrong => right"), applied after."""

    def __init__(self, threads: int = 0, vocabulary: str = ""):
        self.model_name = PARAKEET
        self.threads = threads or max(1, min(8, (os.cpu_count() or 2)))
        self.vocabulary = vocabulary
        self._rec = None
        self._lock = threading.Lock()

    def _load(self):
        if self._rec is None:
            try:
                import sherpa_onnx
            except ImportError as exc:
                raise STTError("sherpa-onnx is not installed. Run: parla setup-local") from exc
            from .config import data_dir

            folder = parakeet_path(data_dir() / "models")
            if folder is None:              # the window downloads it first; the CLI gets here
                folder = download_parakeet(data_dir() / "models")
            self._rec = sherpa_onnx.OfflineRecognizer.from_transducer(
                encoder=str(folder / "encoder.int8.onnx"), decoder=str(folder / "decoder.int8.onnx"),
                joiner=str(folder / "joiner.int8.onnx"), tokens=str(folder / "tokens.txt"),
                model_type="nemo_transducer", num_threads=self.threads, decoding_method="greedy_search")
        return self._rec

    def warm_up(self, on_progress=None) -> None:
        if self._rec is None and on_progress is not None:
            from .config import data_dir
            folder = parakeet_path(data_dir() / "models")
            if folder:
                read_with_progress(folder, on_progress)
        self._load()
        if on_progress is not None:
            on_progress(100)

    def transcribe(self, wav: bytes, language: str, context: str = "", words: bool = False) -> Result:
        rec = self._load()
        samples = wav_to_float32(wav)
        if not len(samples):
            return Result(text="", language=None if language == "auto" else language)
        bounds = [0, *split_points(samples), len(samples)]
        texts, word_list, log_probs = [], [], []
        for a, b in zip(bounds, bounds[1:]):
            with self._lock:               # one stream at a time per recognizer
                stream = rec.create_stream()
                stream.accept_waveform(16000, samples[a:b])
                rec.decode_stream(stream)
                res = stream.result
            texts.append(" ".join((res.text or "").split()))
            off = a / 16000
            word_list += [(s + off, e + off, w) for s, e, w in tokens_to_words(
                list(getattr(res, "tokens", []) or []), list(getattr(res, "timestamps", []) or []),
                (b - a) / 16000)]
            log_probs += list(getattr(res, "ys_log_probs", []) or [])
        text = " ".join(t for t in texts if t)
        end = len(samples) / 16000
        segs = words_to_segments(word_list) if word_list else ([(0.0, end, text)] if text else [])
        return Result(text=text, language=None if language == "auto" else language,
                      confidence=parakeet_confidence(log_probs),
                      words=word_list if words else None, segments=segs)


def make_backend(cfg: dict, vocabulary: str | None = None) -> Backend:
    stt = cfg["stt"]
    vocab = stt.get("vocabulary", "") if vocabulary is None else vocabulary
    if stt["backend"] == "faster-whisper":
        if is_parakeet(stt.get("model", "")):
            return ParakeetBackend(int(stt.get("threads", 0) or 0), vocab)
        return FasterWhisperBackend(stt["model"], stt["device"], stt["compute_type"], vocab)
    if stt["backend"] == "server":
        return ServerBackend(stt["server_url"], stt["server_model"], stt.get("api_key", ""), vocab)
    return WhisperCppBackend(stt["whisper_cpp_bin"], stt["whisper_cpp_model"], vocab)
