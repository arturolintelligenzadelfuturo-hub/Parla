"""Meeting mode: live timestamped transcript in Markdown, then a summary.

While recording, audio is cut into chunks at the quietest moment near the
chunk boundary (so words are not split), transcribed in a worker thread and
appended to the notes file - you can open it and follow along live.
On stop, a summary with decisions and action items is added (Ollama if
reachable, otherwise an offline extractive summary).
"""

from __future__ import annotations

import array
import inspect
import json
import logging
import queue
import re
import shutil
import subprocess
import threading
import time
import wave
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import audio, cleanup, config, distro, speakers
from .i18n import base_lang, notes_t
from .stt import Backend, STTError

log = logging.getLogger("parla")

SAMPLE_WIDTH = audio.SAMPLE_WIDTH


# -------------------------------------------------------- chunk splitting ---

def quietest_cut(pcm: bytes, rate: int, search_fraction: float = 0.3, window_ms: int = 100) -> int:
    """Byte offset of the quietest window in the last part of ``pcm``."""
    total = len(pcm) // SAMPLE_WIDTH
    win = max(1, rate * window_ms // 1000)
    start = int(total * (1 - search_fraction))
    if total - start < win * 2:
        return len(pcm) - len(pcm) % SAMPLE_WIDTH
    samples = array.array("h")
    samples.frombytes(pcm[: total * SAMPLE_WIDTH])
    best_pos, best_energy = total, None
    step = win // 2 or 1
    for pos in range(start, total - win + 1, step):
        seg = samples[pos : pos + win : 4]
        energy = sum(abs(s) for s in seg)
        if best_energy is None or energy < best_energy:
            best_energy, best_pos = energy, pos + win // 2
    return best_pos * SAMPLE_WIDTH


class Chunker:
    """Re-cuts fixed-size chunks at quiet points, carrying the remainder over."""

    def __init__(self, rate: int):
        self.rate = rate
        self.carry = b""
        self.last_cut = 0

    def feed(self, pcm: bytes, final: bool = False) -> bytes | None:
        data = self.carry + pcm
        if final:
            self.carry = b""
            self.last_cut = len(data)
            return data or None
        cut = quietest_cut(data, self.rate)
        self.carry = data[cut:]
        self.last_cut = cut
        return data[:cut] or None


class TrackChunker:
    """Cuts the mix and its two tracks (microphone / outputs) at the same point."""

    def __init__(self, rate: int):
        self.mix = Chunker(rate)
        self.mic = b""
        self.out = b""

    def feed(self, mix: bytes, mic: bytes, out: bytes, final: bool = False):
        piece = self.mix.feed(mix, final)
        mic, out = self.mic + mic, self.out + out
        cut = self.mix.last_cut
        self.mic, self.out = mic[cut:], out[cut:]
        if not piece:
            return None
        return piece, mic[:cut], out[:cut]


def call_backend(backend: Backend, wav: bytes, language: str, **extra):
    """Pass ``context`` / ``words`` only to engines that accept them."""
    try:
        params = inspect.signature(backend.transcribe).parameters
    except (TypeError, ValueError):
        params = {}
    return backend.transcribe(wav, language, **{k: v for k, v in extra.items() if k in params})


def collapse_repeats(text: str, times: int = 3) -> str:
    """'Ça va à l'hôpital, ça va à l'hôpital, ça va à l'hôpital.' -> said once.

    Whisper sometimes loops on a phrase; a group of 1-8 words repeated ``times`` times or
    more in a row is kept once. Natural doubles ("c'est ça, c'est ça") are left alone."""
    tokens = text.split()
    norm = [re.sub(r"[^\w'’-]", "", t.lower()) for t in tokens]
    out, i = [], 0
    while i < len(tokens):
        done = False
        for n in range(1, 9):
            unit = norm[i:i + n]
            if len(unit) < n or not any(unit):
                break
            k = 1
            while norm[i + k * n:i + (k + 1) * n] == unit:
                k += 1
            if k >= times:
                once = tokens[i:i + n]                         # the first one, with the
                once[-1] = tokens[i + k * n - 1]               # punctuation of the last
                out.extend(once)
                i += k * n
                done = True
                break
        if not done:
            out.append(tokens[i])
            i += 1
    return " ".join(out)


# ---------------------------------------------------------------- notes ---

def fmt_ts(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


@dataclass
class Segment:
    start: float
    text: str
    speaker: str | None = None   # speakers.ME / speakers.OTHERS; None = not known


def speaker_name(speaker: str | None, lang: str, cfg: dict | None = None) -> str:
    """'Io' / 'Altri' (or the names chosen in the settings)."""
    if not speaker:
        return ""
    m = (cfg or {}).get("meeting", {})
    custom = m.get("name_me" if speaker == speakers.ME else "name_others", "")
    return custom.strip() or notes_t("me" if speaker == speakers.ME else "others", lang)


def transcript_text(segments: list[Segment], lang: str, cfg: dict | None = None) -> str:
    """Transcript for the summary prompt, with who said what."""
    lines = []
    for s in segments:
        who = speaker_name(s.speaker, lang, cfg)
        lines.append(f"[{fmt_ts(s.start)}] {who + ': ' if who else ''}{s.text}")
    return "\n".join(lines)


def merge_turns(segments: list[Segment], max_gap: float = 90.0) -> list[Segment]:
    """Join consecutive pieces of the same speaker into one paragraph."""
    out: list[Segment] = []
    for s in segments:
        if (out and s.speaker and out[-1].speaker == s.speaker
                and s.start - out[-1].start <= max_gap):
            out[-1] = Segment(out[-1].start, f"{out[-1].text} {s.text}", s.speaker)
        else:
            out.append(Segment(s.start, s.text, s.speaker))
    return out


@dataclass
class Summary:
    summary: list[str] = field(default_factory=list)
    decisions: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    generated_by: str = "extractive"


STOPWORDS = {
    "it": set(
        "il lo la i gli le un uno una di a da in con su per tra fra e ed o ma che chi non si "
        "è sono era sei ho hai ha abbiamo avete hanno mi ti ci vi del della dei delle al alla ai "
        "alle nel nella nei col come anche più poi quindi però questo questa quello quella cosa "
        "allora già ancora molto tutto tutti fare fatto essere stato sì no ok va bene".split()
    ),
    "fr": set(
        "le la les un une des de du d l à au aux en et ou mais que qui ne pas se ce c est sont "
        "était ai as a avons avez ont je tu il elle on nous vous ils elles me te leur dans sur "
        "pour par avec plus donc alors aussi très tout tous cette ces cela ça fait faire être "
        "été oui non bon voilà bien".split()
    ),
    "en": set(
        "the a an of to in on for and or but that this it is are was were be been have has had "
        "i you he she we they with as at by from so then just very all ok yes no".split()
    ),
}

ACTION_PATTERNS = {
    "it": r"\b(dobbiamo|devo|devi|deve|dovete|devono|bisogna|occorre|serve che|entro|"
          r"si occupa|me ne occupo|te ne occupi|se ne occupa|mando|manda|mandare|"
          r"preparo|prepara|prossimo passo|da fare|scadenza|ricordati|ricordiamoci)\b",
    "fr": r"\b(il faut|on doit|nous devons|je dois|tu dois|il doit|elle doit|vous devez|"
          r"d'ici|avant le|je m'en occupe|s'en occupe|t'en occupes|va envoyer|j'envoie|"
          r"envoyer|préparer|prochaine étape|à faire|échéance|n'oublie pas|deadline)\b",
    "en": r"\b(we need to|i need to|needs to|must|will send|by (monday|tuesday|wednesday|"
          r"thursday|friday|next week|tomorrow)|next step|to do|action item|deadline|i'll)\b",
}

DECISION_PATTERNS = {
    "it": r"\b(abbiamo deciso|decidiamo|si è deciso|è deciso|deciso di|siamo d'accordo|"
          r"approvato|confermato|scegliamo|andiamo con|la decisione)\b",
    "fr": r"\b(on a décidé|nous avons décidé|c'est décidé|décidé de|on est d'accord|"
          r"validé|approuvé|confirmé|on part sur|on choisit|la décision)\b",
    "en": r"\b(we decided|decided to|agreed|approved|confirmed|we'll go with|the decision)\b",
}


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?…])\s+|\n+", text)
    return [p.strip() for p in parts if len(p.strip()) > 3]


def extractive_summary(segments: list[Segment], lang: str, max_points: int = 5) -> Summary:
    code = lang if lang in STOPWORDS else "it"
    sentences = list(dict.fromkeys(s for seg in segments for s in split_sentences(seg.text)))
    stop = STOPWORDS[code]
    words = [w for s in sentences for w in re.findall(r"[\wà-ÿ']+", s.lower()) if w not in stop and len(w) > 2]
    freq = Counter(words)
    def meaningful(sent: str) -> bool:
        """Not filler: enough content words, not the same few words over and over."""
        toks = [w for w in re.findall(r"[\wà-ÿ']+", sent.lower()) if w not in stop and len(w) > 2]
        return len(toks) >= 4 and len(set(toks)) / len(toks) >= 0.7 and len(sent) <= 280

    sentences = [s for s in sentences if meaningful(s)]
    scored = []
    for idx, sent in enumerate(sentences):
        toks = [w for w in re.findall(r"[\wà-ÿ']+", sent.lower()) if w not in stop and len(w) > 2]
        score = sum(freq[t] for t in toks) / (len(toks) ** 0.7)
        scored.append((score, idx, sent))
    best = sorted(scored, reverse=True)[:max_points]
    summary = [s for _, _, s in sorted(best, key=lambda x: x[1])]
    act_re = re.compile(ACTION_PATTERNS[code], re.I)
    dec_re = re.compile(DECISION_PATTERNS[code], re.I)
    actions = [s for s in sentences if act_re.search(s) and not s.rstrip().endswith("?")][:10]
    decisions = [s for s in sentences if dec_re.search(s) and s not in actions][:10]
    return Summary(summary, decisions, actions, "extractive")


LLM_SUMMARY_PROMPT = {
    "it": (
        "Sei un assistente che redige verbali di riunione. Leggi la trascrizione e rispondi SOLO "
        "con un oggetto JSON con le chiavi \"summary\" (3-6 frasi brevi), \"decisions\" (decisioni "
        "prese) e \"actions\" (azioni da fare, con responsabile e scadenza se citati). Ogni valore "
        "è una lista di stringhe in italiano. Ogni riga può indicare chi parla (Io = chi ha registrato, Altri = gli interlocutori). Non inventare nulla.\n\nTrascrizione:\n{text}"
    ),
    "fr": (
        "Tu es un assistant qui rédige des comptes rendus de réunion. Lis la transcription et "
        "réponds UNIQUEMENT avec un objet JSON ayant les clés \"summary\" (3 à 6 phrases courtes), "
        "\"decisions\" (décisions prises) et \"actions\" (actions à mener, avec responsable et "
        "échéance si mentionnés). Chaque valeur est une liste de chaînes en français. Chaque ligne peut "
        "indiquer qui parle (« Moi » = la personne qui enregistre, « Autres » = les interlocuteurs). "
        "N'invente rien.\n\nTranscription :\n{text}"
    ),
    "en": (
        "You write meeting minutes. Read the transcript and reply ONLY with a JSON object with "
        "keys \"summary\" (3-6 short sentences), \"decisions\" and \"actions\" (with owner and "
        "deadline if mentioned). Each value is a list of strings in English. Lines may say who speaks (Me = the person recording, Others = the other participants). Invent nothing.\n\n"
        "Transcript:\n{text}"
    ),
}


def parse_llm_json(raw: str) -> Summary | None:
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None

    def as_list(value) -> list[str]:
        if isinstance(value, str):
            return [value] if value.strip() else []
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        return []

    return Summary(as_list(data.get("summary")), as_list(data.get("decisions")),
                   as_list(data.get("actions")), "ollama")


PART_CHARS = 10000   # a part of a long meeting that fits a small model's context


def split_parts(text: str, size: int = PART_CHARS) -> list[str]:
    parts, cur = [], ""
    for line in text.splitlines(keepends=True):
        if cur and len(cur) + len(line) > size:
            parts.append(cur)
            cur = ""
        cur += line
    return parts + [cur] if cur.strip() else parts


def _dedupe(items: list[str], limit: int) -> list[str]:
    seen, out = set(), []
    for it in items:
        key = re.sub(r"\W+", " ", it.lower()).strip()
        if key and key not in seen:
            seen.add(key)
            out.append(it)
    return out[:limit]


def summarise(segments: list[Segment], lang: str, cfg: dict) -> Summary:
    lang = base_lang(lang)
    code = lang if lang in LLM_SUMMARY_PROMPT else "it"
    text = transcript_text(segments, lang, cfg)
    if not text.strip():
        return Summary()
    c = cfg["cleanup"]
    url = c.get("ollama_url", "")
    if not (c.get("llm") or cleanup.is_local_url(url)):
        # The transcript never leaves the computer unless the user enabled the LLM.
        return extractive_summary(segments, code)
    model = cleanup.pick_model(c.get("ollama_model", ""), cleanup.ollama_models(url))
    if not model:
        log.info("summary: Ollama not found at %s (or no model installed): simple summary", url)
        return extractive_summary(segments, code)
    if model.split(":")[0] != c.get("ollama_model", "").split(":")[0]:
        log.info("summary: model %r not installed, using %r", c.get("ollama_model"), model)
    timeout = int(cfg["meeting"].get("summary_timeout", 900))
    found: list[Summary] = []
    for part in split_parts(text):      # long meetings: one summary per part, then merged
        try:
            raw = cleanup.ollama_generate(url, model, LLM_SUMMARY_PROMPT[code].format(text=part),
                                          timeout=timeout)
        except cleanup.OllamaError as exc:
            log.warning("summary: Ollama failed (%s): simple summary", exc)
            return extractive_summary(segments, code)
        parsed = parse_llm_json(raw)
        if parsed:
            found.append(parsed)
    if not any(p.summary or p.actions or p.decisions for p in found):
        log.warning("summary: Ollama gave no usable answer: simple summary")
        return extractive_summary(segments, code)
    return Summary(_dedupe([x for p in found for x in p.summary], 8),
                   _dedupe([x for p in found for x in p.decisions], 12),
                   _dedupe([x for p in found for x in p.actions], 15), f"ollama ({model})")


def preview_text(segments: list[Segment], lang: str, cfg: dict | None = None,
                 summary: Summary | None = None, max_chars: int = 2500) -> str:
    """Short text for the Parlà window: the live transcript, or the summary at the end."""
    code = base_lang(lang) if base_lang(lang) in ("it", "fr", "en") else "it"
    if summary is not None and (summary.summary or summary.actions or summary.decisions):
        parts = [f"• {s}" for s in summary.summary]
        if summary.decisions:
            parts += ["", notes_t("decisions", code).upper()] + [f"• {s}" for s in summary.decisions]
        if summary.actions:
            parts += ["", notes_t("actions", code).upper()] + [f"☐ {s}" for s in summary.actions]
        return "\n".join(parts).strip()
    lines = []
    for s in merge_turns(segments):
        who = speaker_name(s.speaker, code, cfg)
        lines.append(f"[{fmt_ts(s.start)}] {who + ': ' if who else ''}{s.text}")
    text = "\n\n".join(lines)
    if len(text) > max_chars:                       # keep the newest part
        text = "…" + text[-max_chars:].split("\n", 1)[-1]
    return text


def _yaml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)  # JSON strings are valid YAML


def render_notes(title: str, started: datetime, duration_s: float, lang: str,
                 segments: list[Segment], summary: Summary | None, cfg: dict | None = None) -> str:
    """Markdown with YAML front matter: easy to read and to feed to an AI."""
    code = base_lang(lang) if base_lang(lang) in ("it", "fr", "en") else "it"
    ended = started + timedelta(seconds=duration_s)
    lines = [
        "---",
        f"title: {_yaml_str(title)}",
        f"date: {started:%Y-%m-%d}",
        f"start: {started.isoformat(timespec='seconds')}",
        f"end: {ended.isoformat(timespec='seconds')}",
        f"duration: \"{fmt_ts(duration_s)}\"",
        f"language: {'fr-CA' if lang == 'qc' else lang}",
        "source: Parlà",
        f"summary_method: {summary.generated_by if summary else 'pending'}",
        "---",
        "",
        f"# {title}",
        "",
        f"**{notes_t('date', code)}:** {started:%Y-%m-%d %H:%M:%S} → {ended:%H:%M:%S} "
        f"({notes_t('duration', code).lower()} {fmt_ts(duration_s)})",
        "",
    ]
    if summary is not None:
        none = f"_{notes_t('none', code)}_"
        lines += [f"## {notes_t('summary', code)}", ""]
        if summary.generated_by == "extractive":
            lines += [notes_t("auto_summary_note", code), ""]
        lines += [f"- {s}" for s in summary.summary] or [none]
        lines += ["", f"## {notes_t('decisions', code)}", ""]
        lines += [f"- {s}" for s in summary.decisions] or [none]
        lines += ["", f"## {notes_t('actions', code)}", ""]
        lines += [f"- [ ] {s}" for s in summary.actions] or [none]
        lines += [""]
    lines += [f"## {notes_t('transcript', code)}", ""]
    for s in merge_turns(segments):
        when = f"{started + timedelta(seconds=s.start):%Y-%m-%d %H:%M:%S}"
        if s.speaker:
            # one paragraph per turn: easy to see who said what
            lines += [f"**[{when}] {speaker_name(s.speaker, code, cfg)}:** {s.text}", ""]
        else:
            lines.append(f"[{when}] {s.text}")
    return "\n".join(lines).rstrip() + "\n"


def notes_json(title: str, started: datetime, duration_s: float, lang: str,
               segments: list[Segment], summary: Summary | None, cfg: dict | None = None) -> str:
    code = base_lang(lang) if base_lang(lang) in ("it", "fr", "en") else "it"
    ended = started + timedelta(seconds=duration_s)
    data = {
        "title": title,
        "start": started.isoformat(timespec="seconds"),
        "end": ended.isoformat(timespec="seconds"),
        "duration_seconds": round(duration_s),
        "language": "fr-CA" if lang == "qc" else lang,
        "source": "Parlà",
        "summary": summary.summary if summary else [],
        "decisions": summary.decisions if summary else [],
        "actions": summary.actions if summary else [],
        "segments": [
            {"time": (started + timedelta(seconds=s.start)).isoformat(timespec="seconds"),
             "offset_seconds": round(s.start, 1),
             **({"speaker": s.speaker, "speaker_name": speaker_name(s.speaker, code, cfg)}
                if s.speaker else {}),
             "text": s.text}
            for s in segments
        ],
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


# --------------------------------------------------------------- session ---

class MeetingSession:
    def __init__(self, cfg: dict, backend: Backend, title: str = "", on_error=None, vocab=None):
        self.cfg = cfg
        self.vocab = vocab
        self.backend = backend
        self.rate = cfg["audio"]["sample_rate"]
        self.lang = cfg["general"]["language"]
        self.detected_lang: str | None = None
        self.started = datetime.now()
        code = self.lang if self.lang in ("it", "fr", "qc", "en") else cfg["general"]["ui_language"]
        self.title = title or f"{notes_t('title', code)} — {self.started:%d/%m/%Y %H:%M}"
        slug = re.sub(r"[^\w-]+", "-", title.lower()).strip("-") if title else "meeting"
        self.path = config.notes_dir(cfg) / f"{self.started:%Y-%m-%d_%H-%M-%S}_{slug}.md"
        self.segments: list[Segment] = []
        self.on_error = on_error
        self._queue: queue.Queue = queue.Queue()
        self._chunker = Chunker(self.rate)
        self._tracks = TrackChunker(self.rate)
        self.labels = bool(cfg["meeting"].get("speaker_labels", True))
        self.summary: Summary | None = None
        self._offset = 0.0  # seconds of audio already queued
        self._recorder = None
        self._wav: wave.Wave_write | None = None
        self._worker = threading.Thread(target=self._work, daemon=True)
        self._t0 = 0.0
        self._lock = threading.Lock()

    # Audio side ------------------------------------------------------------
    def _on_chunk(self, pcm: bytes) -> None:
        if self._wav is not None:
            self._wav.writeframes(pcm)
        piece = self._chunker.feed(pcm)
        if piece:
            self._enqueue(piece)

    def _on_tracks(self, mix: bytes, mic: bytes, out: bytes) -> None:
        if self._wav is not None:
            self._wav.writeframes(mix)
        got = self._tracks.feed(mix, mic, out)
        if got:
            self._enqueue(got[0], got[1:])

    def _enqueue(self, piece: bytes, tracks: tuple[bytes, bytes] | None = None) -> None:
        start = self._offset
        self._offset += audio.duration(piece, self.rate)
        self._queue.put((start, piece, tracks))

    def start(self, lead_in: bytes = b"") -> Path:
        """Start recording. ``lead_in``: audio already recorded (a dictation switched to a
        meeting): it becomes the first seconds of the meeting."""
        a = self.cfg["audio"]
        m = self.cfg["meeting"]
        if lead_in:
            # the meeting began when the dictation did: times, title and file name from there
            lead_s = audio.duration(lead_in, self.rate)
            old = self.started
            self.started = old - timedelta(seconds=lead_s)
            self.title = self.title.replace(f"{old:%d/%m/%Y %H:%M}", f"{self.started:%d/%m/%Y %H:%M}")
            self.path = self.path.with_name(self.path.name.replace(f"{old:%Y-%m-%d_%H-%M-%S}",
                                                                   f"{self.started:%Y-%m-%d_%H-%M-%S}", 1))
        chunk = float(m.get("chunk_seconds", 12))
        if chunk == 30:          # the old default (until 0.15): the text now comes every ~10 s
            chunk = 12.0
        source = m.get("source", "both")
        if source in ("both", "system") and shutil.which("parecord"):
            # microphone + every audio output (headphones, speakers, Bluetooth...)
            split = self.labels and source == "both"
            self._recorder = audio.MixRecorder(a["recorder"], self.rate, chunk, self._on_chunk,
                                               mic=source == "both",
                                               on_tracks=self._on_tracks if split else None)
        else:
            if source != "mic":
                log.warning("parecord missing: only the microphone is recorded (%s)", distro.install_hint("pulse"))
            self._recorder = audio.Recorder(a["recorder"], self.rate, chunk, self._on_chunk)
        if m.get("keep_audio"):
            self._wav = wave.open(str(self.path.with_suffix(".wav")), "wb")
            self._wav.setnchannels(1)
            self._wav.setsampwidth(SAMPLE_WIDTH)
            self._wav.setframerate(self.rate)
        self._write_live()
        self._worker.start()
        lead = audio.duration(lead_in, self.rate) if lead_in else 0.0
        self._t0 = time.monotonic() - lead
        if lead_in:
            if self._wav is not None:
                self._wav.writeframes(lead_in)
            self._enqueue(lead_in)
        self._recorder.start()
        if isinstance(self._recorder, audio.MixRecorder):
            log.info("meeting: recording microphone=%s, outputs=%s", self._recorder.use_mic,
                     ", ".join(self._recorder.system_sources) or "none")
        return self.path

    def stop_recording(self) -> float:
        """Stop the microphone and queue what is left (quick); returns the meeting length.
        The transcription and the summary are finished by stop()."""
        if getattr(self, "_stopped_at", None) is not None:
            return self._stopped_at
        if self._recorder:
            self._recorder.stop()
            if isinstance(self._recorder, audio.MixRecorder):
                log.info("meeting audio: %s", self._recorder.report())
        tail = self._chunker.feed(b"", final=True)
        if tail:
            self._enqueue(tail)
        got = self._tracks.feed(b"", b"", b"", final=True)
        if got:
            self._enqueue(got[0], got[1:])
        self._stopped_at = time.monotonic() - self._t0
        return self._stopped_at

    def stop(self) -> Path:
        duration = self.stop_recording()
        self._queue.put(None)
        self._worker.join()
        if self._wav is not None:
            self._wav.close()
        return self.finish(duration)

    def finish(self, duration_s: float) -> Path:
        lang = self.lang if self.lang != "auto" else (self.detected_lang or "it")
        summary = summarise(self.segments, lang, self.cfg) if self.cfg["meeting"].get("summary", True) else None
        self.summary = summary
        args = (self.title, self.started, duration_s, lang, self.segments, summary, self.cfg)
        self.path.write_text(render_notes(*args), "utf-8")
        self.path.with_suffix(".json").write_text(notes_json(*args), "utf-8")
        self.write_documents(duration_s, lang, summary)
        return self.path

    def write_documents(self, duration_s: float, lang: str, summary) -> None:
        """Word document with the logo (to read and correct) and its PDF (to keep or send).
        A problem here never costs the notes: the .md and .json are already saved."""
        m = self.cfg["meeting"]
        if not m.get("document", True) or not self.segments:
            return
        from . import docx_notes
        try:
            docx = docx_notes.build_docx(
                self.path.with_suffix(".docx"), self.title, self.started, duration_s, lang,
                list(self.segments), summary, lambda who, code: speaker_name(who, code, self.cfg),
                merge_turns)
        except Exception as exc:                      # pragma: no cover - logged, never fatal
            log.warning("meeting document not created: %s", exc)
            return
        if m.get("pdf", True) and docx_notes.to_pdf(docx) is None:
            log.info("meeting: no PDF (LibreOffice not installed?)")

    # Transcription side ----------------------------------------------------
    def _work(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                break
            start, pcm, tracks = item
            if audio.is_silence(pcm):
                continue
            new = self._process(start, pcm, tracks)
            if new:
                with self._lock:
                    self.segments.extend(new)
                self._write_live()

    def _process(self, start: float, pcm: bytes, tracks) -> list[Segment]:
        """Transcribe one chunk. With the two tracks, the whole chunk is transcribed at once
        (Whisper keeps the context of the sentence) and every word is given to you or to
        the others by its time. Engines without word times fall back to one call per turn."""
        if tracks is None:
            text = self._text(self._transcribe(pcm))
            return [Segment(start, text)] if text else []
        result = self._transcribe(pcm, words=True)
        if result is None:
            return []
        if result.words:
            groups = speakers.assign_words(result.words, tracks[0], tracks[1], self.rate)
        elif result.segments:
            groups = speakers.assign_words(result.segments, tracks[0], tracks[1], self.rate, min_words=1)
        else:
            groups = []
            for t in speakers.turns(tracks[0], tracks[1], self.rate):
                part = speakers.slice_pcm(pcm, self.rate, t.start, t.end)
                text = self._text(self._transcribe(part)) if not audio.is_silence(part) else ""
                if text:
                    groups.append((t.start, t.speaker, text))
            return [Segment(start + off, text, who) for off, who, text in groups]
        out = []
        for off, who, raw in groups:
            text = self._text(raw, result.language)
            if text:
                out.append(Segment(start + off, text, who))
        return out

    def _transcribe(self, pcm: bytes, words: bool = False):
        if not pcm or audio.is_silence(pcm):
            return None
        try:
            pcm = audio.prepare(pcm, self.rate, self.cfg)
            result = call_backend(self.backend, audio.pcm_to_wav(pcm, self.rate), self.lang,
                                  context=self._context(), words=words)
        except STTError as exc:
            if self.on_error:
                self.on_error(str(exc))
            return None
        if result.language and not self.detected_lang:
            self.detected_lang = result.language
        return result

    def _context(self) -> str:
        with self._lock:
            return " ".join(s.text for s in self.segments[-3:])

    def _text(self, result_or_text, language: str | None = None) -> str:
        if result_or_text is None:
            return ""
        if isinstance(result_or_text, str):
            raw = result_or_text
        else:
            raw, language = result_or_text.text, result_or_text.language
        lang = self.lang if self.lang != "auto" else (language or "it")
        text = cleanup.clean(collapse_repeats(raw), lang, spoken_punctuation=False,
                             french_spacing=self.cfg["cleanup"].get("french_spacing", True))
        if text and self.vocab is not None:
            text = self.vocab.apply(text)
        return text

    def preview(self, final: bool = False) -> str:
        """What the window shows: live transcript while recording, summary when done."""
        lang = self.lang if self.lang != "auto" else (self.detected_lang or "it")
        with self._lock:
            segs = list(self.segments)
        return preview_text(segs, lang, self.cfg, self.summary if final else None)

    def _write_live(self) -> None:
        lang = self.lang if self.lang != "auto" else (self.detected_lang or "it")
        with self._lock:
            content = render_notes(self.title, self.started, self._offset, lang, list(self.segments), None,
                                   self.cfg)
        self.path.write_text(content, "utf-8")


# ------------------------------------------------------------ from a file ---

def decode_file(path: Path, rate: int) -> bytes:
    """Decode any audio/video file to raw s16le mono PCM with ffmpeg."""
    if not shutil.which("ffmpeg"):
        raise audio.AudioError("ffmpeg is needed to read audio files (" + distro.install_hint("ffmpeg") + ")")
    proc = subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-protocol_whitelist", "file,pipe",
         "-i", "file:" + str(Path(path).resolve()), "-ac", "1", "-ar", str(rate),
         "-f", "s16le", "-"],
        capture_output=True,
    )
    if proc.returncode != 0:
        raise audio.AudioError(proc.stderr.decode("utf-8", "replace").strip()[:300])
    return proc.stdout


def notes_from_file(cfg: dict, backend: Backend, path: Path, title: str = "") -> Path:
    """Transcribe a recorded meeting (mp3, m4a, mp4, webm, wav...) into notes."""
    rate = cfg["audio"]["sample_rate"]
    pcm = decode_file(path, rate)
    session = MeetingSession(cfg, backend, title or path.stem)
    duration_s = audio.duration(pcm, rate)
    # The file's modification time is when the recording ended.
    session.started = datetime.fromtimestamp(path.stat().st_mtime) - timedelta(seconds=duration_s)
    session.path = session.path.with_name(f"{session.started:%Y-%m-%d_%H-%M-%S}_{session.path.name.split('_', 2)[-1]}")
    chunk_s = float(cfg["meeting"].get("chunk_seconds", 12))
    chunk_bytes = int((12.0 if chunk_s == 30 else chunk_s) * rate * SAMPLE_WIDTH)   # 30: the old default
    session._worker.start()
    for i in range(0, len(pcm), chunk_bytes):
        last = i + chunk_bytes >= len(pcm)
        piece = session._chunker.feed(pcm[i : i + chunk_bytes], final=last)
        if piece:
            session._enqueue(piece)
    session._queue.put(None)
    session._worker.join()
    return session.finish(duration_s)
