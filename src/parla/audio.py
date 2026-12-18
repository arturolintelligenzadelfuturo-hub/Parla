"""Microphone capture through standard command-line recorders.

Using parecord / arecord / pw-record keeps the .deb free of compiled Python
dependencies and works on PipeWire, PulseAudio and plain ALSA systems.
All recorders stream raw 16-bit mono PCM to stdout; we buffer it here.
"""

from __future__ import annotations

import array
import collections
import io
import math
import shutil
import subprocess
import threading
import wave
from typing import Callable


SAMPLE_WIDTH = 2  # bytes, s16le
CHANNELS = 1


class AudioError(RuntimeError):
    pass


# Special device meaning "what the speakers play" (the other people in a call).
SYSTEM_AUDIO = "@DEFAULT_MONITOR@"


def recorder_command(recorder: str, rate: int, device: str = "") -> list[str]:
    """Return the command that streams raw s16le mono PCM to stdout (see platforms/)."""
    from .platforms import current
    return current().recorder_command(recorder, rate, device)


# Gentle on purpose: strong noise reduction also removes parts of the voice and Whisper then
# mishears words. dynaudnorm raises a quiet or distant voice to a steady level.
DENOISE_FILTER = "highpass=f=80,afftdn=nr=6:nf=-40,lowpass=f=7600,dynaudnorm=f=250:g=15:p=0.9:m=8"


def denoise(pcm: bytes, rate: int, filt: str = DENOISE_FILTER) -> bytes:
    """Reduce background noise with ffmpeg's built-in filters (offline).

    Returns the input unchanged if ffmpeg is missing or fails, so dictation
    never breaks because of the filter.
    """
    import subprocess

    if not pcm or not shutil.which("ffmpeg"):
        return pcm
    fmt = ["-f", "s16le", "-ar", str(rate), "-ac", "1"]
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", *fmt, "-i", "pipe:0",
           "-af", filt, *fmt, "pipe:1"]
    try:
        proc = subprocess.run(cmd, input=pcm, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return pcm
    out = proc.stdout
    if proc.returncode != 0 or abs(len(out) - len(pcm)) > rate * SAMPLE_WIDTH // 2:
        return pcm
    return out


def prepare(pcm: bytes, rate: int, cfg: dict) -> bytes:
    """Audio clean-up applied before transcription."""
    return denoise(pcm, rate) if cfg.get("audio", {}).get("denoise", True) else pcm


def pcm_to_wav(pcm: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(CHANNELS)
        wav.setsampwidth(SAMPLE_WIDTH)
        wav.setframerate(rate)
        wav.writeframes(pcm)
    return buf.getvalue()


def duration(pcm: bytes, rate: int) -> float:
    return len(pcm) / (rate * SAMPLE_WIDTH * CHANNELS)


def rms(pcm: bytes) -> float:
    """Root-mean-square level in the range 0..1."""
    if len(pcm) < 2:
        return 0.0
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    if not samples:
        return 0.0
    total = sum(s * s for s in samples[:: max(1, len(samples) // 8000)])
    count = len(samples[:: max(1, len(samples) // 8000)])
    return math.sqrt(total / count) / 32768.0


def peak(pcm: bytes) -> float:
    """Highest absolute sample, 0..1 (1.0 = full scale, i.e. clipping)."""
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    if not samples:
        return 0.0
    return max(max(samples), -min(samples)) / 32768.0


VOICE_FRAME_BYTES = 4096     # ~0.13 s at 16 kHz: the block the face (face.classify_voice) looks at
VOICE_MIN_FRAMES = 3         # ~0.4 s in a row above the threshold counts as something said


def is_silence(pcm: bytes, threshold: float = 0.006) -> bool:
    """True when nothing in ``pcm`` is loud enough to be speech.

    Judged on short frames, as the face does, not on the average of the whole piece:
    a 30 s meeting chunk where you speak softly for a few seconds has a low average
    and was thrown away (the notes, and the "last meeting" box, stayed empty)."""
    frames = [pcm[i:i + VOICE_FRAME_BYTES] for i in range(0, len(pcm), VOICE_FRAME_BYTES)]
    frames = [f for f in frames if len(f) >= 2]
    if not frames:
        return True
    need = min(VOICE_MIN_FRAMES, len(frames))
    run = 0
    for f in frames:                 # in a row: a few clicks or a cough are not speech
        run = run + 1 if rms(f) >= threshold else 0
        if run >= need:
            return False
    return True


class Recorder:
    """Records from the microphone until stop() is called.

    If ``on_chunk`` is given, it is called with each block of
    ``chunk_seconds`` of PCM while recording (used by meeting mode); in that
    mode audio is not kept in memory and stop() returns b"".
    """

    def __init__(
        self,
        recorder: str = "auto",
        rate: int = 16000,
        chunk_seconds: float | None = None,
        on_chunk: Callable[[bytes], None] | None = None,
        device: str = "",
    ):
        self.rate = rate
        self.cmd = recorder_command(recorder, rate, device)
        self.chunk_bytes = int(chunk_seconds * rate * SAMPLE_WIDTH) if chunk_seconds else 0
        self.on_chunk = on_chunk
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._buffer = bytearray()
        self._pending = bytearray()
        self._lock = threading.Lock()
        self.level = 0.0          # live loudness 0..1, for the bars around the logo
        self.history: collections.deque = collections.deque(maxlen=7)   # (rms, peak) of ~0.9 s
        self.generation = 0

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def voice(self) -> str:
        """How the voice sounds right now: silent / weak / good / loud (for the face)."""
        from .face import classify_voice
        return classify_voice(list(self.history))

    def start(self) -> None:
        if self.running:
            return
        self._buffer.clear()
        self._pending.clear()
        self.history.clear()
        self.generation += 1      # a new recording: readers of the previous one see nothing more
        try:
            self._proc = subprocess.Popen(
                self.cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0
            )
        except OSError as exc:
            raise AudioError(f"Cannot start {self.cmd[0]}: {exc}") from exc
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def _reader(self) -> None:
        assert self._proc and self._proc.stdout
        stream = self._proc.stdout
        while True:
            data = stream.read(4096)
            if not data:
                break
            block = data[: len(data) - len(data) % SAMPLE_WIDTH]
            level = rms(block)
            self.level = min(1.0, level * 6)
            self.history.append((level, peak(block)))
            with self._lock:
                if not self.chunk_bytes:
                    self._buffer.extend(data)
                if self.chunk_bytes and self.on_chunk:
                    self._pending.extend(data)
                    if len(self._pending) >= self.chunk_bytes:
                        chunk = bytes(self._pending)
                        self._pending.clear()
                    else:
                        chunk = None
                else:
                    chunk = None
            if chunk is not None:
                self.on_chunk(chunk)

    def peek(self, offset: int = 0, generation: int | None = None) -> bytes:
        """The audio recorded so far from byte ``offset`` on (dictation mode), for the live text;
        b"" once a newer recording started than ``generation``."""
        with self._lock:
            if generation is not None and generation != self.generation:
                return b""
            return bytes(self._buffer[offset:])

    def stop(self) -> bytes:
        """Stop recording and return all captured PCM.

        In chunked mode the last partial chunk is also delivered to on_chunk.
        """
        if self._proc is None:
            return b""
        self._proc.terminate()
        try:
            self._proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self._proc.kill()
        if self._thread:
            self._thread.join(timeout=2)
        self._proc = None
        with self._lock:
            pcm = bytes(self._buffer)
            tail = bytes(self._pending)
            self._pending.clear()
        if tail and self.on_chunk:
            self.on_chunk(tail)
        return pcm


def mix(a: bytes, b: bytes) -> bytes:
    """Mix two s16le mono streams of equal length (clipped sum)."""
    n = min(len(a), len(b)) // 2
    sa, sb = array.array("h"), array.array("h")
    sa.frombytes(a[: n * 2])
    sb.frombytes(b[: n * 2])
    out = array.array("h", (max(-32768, min(32767, x + y)) for x, y in zip(sa, sb)))
    return out.tobytes()


def list_sink_monitors() -> list[str]:
    """Every audio output to record for "the other people in the call" (see platforms/)."""
    from .platforms import current
    return current().system_audio_sources()


def parse_sinks(text: str) -> list[str]:
    """Sink names from `pactl list short sinks` (index, name, driver, format, state)."""
    names = []
    for line in text.splitlines():
        parts = line.split("\t") if "\t" in line else line.split()
        if len(parts) >= 2 and parts[0].strip().isdigit():
            names.append(parts[1].strip())
    return names


def mix_many(blocks: list[bytes]) -> bytes:
    """Mix several s16le mono blocks of the same length (clipped sum)."""
    blocks = [b for b in blocks if b]
    if not blocks:
        return b""
    if len(blocks) == 1:
        return blocks[0]
    arrays = []
    for b in blocks:
        a = array.array("h")
        a.frombytes(b[: len(b) - len(b) % 2])
        arrays.append(a)
    n = min(len(a) for a in arrays)
    out = array.array("h", (max(-32768, min(32767, sum(v))) for v in zip(*(a[:n] for a in arrays))))
    return out.tobytes()


def downsample(pcm: bytes, k: int) -> bytes:
    """Average every k samples: stereo read as mono (k=2) or 48 kHz instead of 16 kHz (k=3)."""
    if k <= 1:
        return pcm
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) - len(pcm) % (2 * k)])
    return array.array("h", (sum(a[i:i + k]) // k for i in range(0, len(a), k))).tobytes()


def rate_factor(nbytes: int, seconds: float, rate: int) -> int:
    """How many times faster than expected a stream arrives (1, 2, 3 or 6).

    Some systems hand parecord's monitor stream over in stereo or at the
    output's own rate despite --channels=1 --rate=16000: read as 16 kHz mono
    it would be twice (or more) too long, out of step with the microphone."""
    if seconds <= 0:
        return 1
    r = nbytes / (seconds * rate * SAMPLE_WIDTH)
    for k in (2, 3, 6):
        if abs(r - k) / k < 0.2:
            return k
    return 1


class _Source:
    def __init__(self, name: str, recorder: "Recorder", factor: int | None = None):
        self.name = name
        self.recorder = recorder
        self.buf = bytearray()   # 16 kHz mono, ready to mix
        self.raw = bytearray()   # data waiting for the speed check / a whole group of samples
        self.factor = factor     # None until measured (outputs); the microphone is the clock: 1
        self.first = 0.0         # monotonic time of the first data
        self.nbytes = 0
        self.last = 0.0          # monotonic time of the last data
        self.loudest = 0.0       # highest RMS seen, for the log
        self.dropped = 0         # bytes thrown away because the output ran ahead


class MixRecorder:
    """Records the microphone + every audio output together (online meetings).

    Each output's monitor is recorded by its own parecord. The microphone is
    the clock: audio is never produced faster than it arrives from the mic,
    so the timestamps in the notes match the real time. The speed of every
    output is measured in its first seconds and corrected if it arrives in
    stereo or at 48 kHz. An output counts as *live* while it keeps sending
    data; one that goes quiet or disappears (suspended sink, headset
    unplugged) never blocks the others.
    Every few seconds new outputs are picked up (Bluetooth headset switching
    to call mode, headphones plugged in during the call).
    """

    LIVE_SECONDS = 1.0
    MEASURE_SECONDS = 2.5      # how long an output's speed is measured before it is mixed
    MAX_BACKLOG_SECONDS = 3.0  # an output further ahead than this loses its oldest audio

    def __init__(self, recorder: str, rate: int, chunk_seconds: float,
                 on_chunk: Callable[[bytes], None], block_seconds: float = 0.1,
                 mic: bool = True, rescan_seconds: float = 3.0,
                 monitors: Callable[[], list[str]] = list_sink_monitors,
                 on_tracks: Callable[[bytes, bytes, bytes], None] | None = None):
        import time

        self._time = time.monotonic
        self.recorder = recorder
        self.rate = rate
        self.on_chunk = on_chunk
        self.chunk_bytes = int(chunk_seconds * rate * SAMPLE_WIDTH)
        self.block = block_seconds
        self.use_mic = mic
        self.rescan = rescan_seconds
        self.monitors = monitors
        self.sources: dict[str, _Source] = {}
        self._pending = bytearray()
        # the same audio split in two: your microphone / everything the outputs played
        self._pending_mic = bytearray()
        self._pending_out = bytearray()
        # when set, it gets (mix, microphone, outputs) instead of on_chunk(mix)
        self.on_tracks = on_tracks
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.mic: Recorder | None = None
        self.notes: list[str] = []      # corrections made, for the log

    # -- sources --
    def _add(self, name: str, device: str) -> None:
        def cb(data: bytes, _name=name):
            with self._lock:
                src = self.sources.get(_name)
                if src is None:
                    return
                now = self._time()
                if not src.first:
                    src.first = now
                src.nbytes += len(data)
                src.last = now
                if src.factor is None:
                    src.raw.extend(data)
                    if now - src.first >= self.MEASURE_SECONDS:
                        src.factor = rate_factor(src.nbytes, now - src.first, self.rate)
                        if src.factor != 1:
                            self.notes.append(f"{_name}: arrives x{src.factor}, corrected")
                else:
                    src.raw.extend(data)
                if src.factor is not None:
                    whole = len(src.raw) - len(src.raw) % (SAMPLE_WIDTH * src.factor)
                    if whole:
                        part = downsample(bytes(src.raw[:whole]), src.factor)
                        del src.raw[:whole]
                        src.buf.extend(part)
                        src.loudest = max(src.loudest, rms(part))
                self._drain()

        rec_kind = self.recorder if not device else "parecord"
        rec = Recorder(rec_kind, self.rate, self.block, cb, device=device)
        with self._lock:
            src = _Source(name, rec, factor=1 if name == "mic" else None)
            src.last = self._time()       # a moment of grace while it starts
            self.sources[name] = src
        try:
            rec.start()
        except AudioError:
            with self._lock:
                self.sources.pop(name, None)
            if name == "mic":
                raise
            return
        if name == "mic":
            self.mic = rec

    def _scan(self) -> None:
        wanted = set(self.monitors())
        current = {n for n in self.sources if n != "mic"}
        for name in sorted(wanted - current):
            self._add(name, name)
        for name in current - wanted:          # output removed (headset unplugged...)
            src = self.sources.get(name)
            if src:
                src.recorder.stop()
                src.last = 0.0                 # no longer live: its leftover is flushed

    @property
    def system_sources(self) -> list[str]:
        return [n for n in self.sources if n != "mic"]

    # -- mixing --
    def _drain(self, final: bool = False) -> None:
        """Mix what every live source has in common (lock held)."""
        if not self.sources:
            return
        now = self._time()
        mic = self.sources.get("mic")
        mic_on = mic is not None and (mic.recorder is None or mic.recorder.running)

        def ready(s: _Source) -> bool:
            if s is mic:
                return mic_on
            return now - s.last < self.LIVE_SECONDS

        live = [s for s in self.sources.values() if ready(s)]
        if final:
            # the end of the meeting is where the microphone stopped
            n = len(mic.buf) if mic is not None and mic.buf else max(len(s.buf) for s in self.sources.values())
        elif live:
            n = min(len(s.buf) for s in live)
        else:
            n = max(len(s.buf) for s in self.sources.values())   # everyone stopped: flush
        n -= n % 2
        if n:
            mic_block, out_blocks = b"", []
            for s in self.sources.values():
                part = bytes(s.buf[:n])
                del s.buf[:n]
                if part:
                    part += b"\0" * (n - len(part))
                    if s is mic:
                        mic_block = part
                    else:
                        out_blocks.append(part)
            silence = b"\0" * n
            self._pending.extend(mix_many([mic_block] + out_blocks) or silence)
            self._pending_mic.extend(mic_block or silence)
            self._pending_out.extend(mix_many(out_blocks) or silence)
        if mic_on:
            # an output running ahead of the microphone would drift: keep at most a few seconds
            cap = int(self.MAX_BACKLOG_SECONDS * self.rate * SAMPLE_WIDTH)
            for s in self.sources.values():
                if s is not mic and len(s.buf) > cap:
                    extra = len(s.buf) - cap
                    extra -= extra % 2
                    del s.buf[:extra]
                    s.dropped += extra
        while len(self._pending) >= self.chunk_bytes:
            self._emit(self.chunk_bytes)

    def _emit(self, size: int) -> None:
        """Hand ``size`` bytes of the mix (and of both tracks) to the callback."""
        chunk = bytes(self._pending[:size])
        mic = bytes(self._pending_mic[:size])
        out = bytes(self._pending_out[:size])
        del self._pending[:size], self._pending_mic[:size], self._pending_out[:size]
        if not chunk:
            return
        if self.on_tracks:
            self.on_tracks(chunk, mic, out)
        elif self.on_chunk:
            self.on_chunk(chunk)

    def _housekeeping(self) -> None:
        next_scan = self._time() + self.rescan
        while not self._stop.wait(0.5):
            if self._time() >= next_scan:
                next_scan = self._time() + self.rescan
                try:
                    self._scan()
                except Exception:   # never let a rescan kill the recording
                    pass
            with self._lock:
                self._drain()

    # -- public --
    @property
    def level(self) -> float:
        return self.mic.level if self.mic else 0.0

    def out_level(self) -> float:
        """Loudness of the other people in the call (the loudest audio output), 0..1."""
        with self._lock:
            recs = [s.recorder for n, s in self.sources.items() if n != "mic" and s.recorder is not None]
        return max((float(getattr(r, "level", 0.0) or 0.0) for r in recs), default=0.0)

    def voice(self) -> str:
        """The face follows your microphone, not the other people in the call."""
        return self.mic.voice() if self.mic else "good"

    def start(self) -> None:
        if self.use_mic:
            self._add("mic", "")
        self._scan()
        if not self.system_sources and not self.use_mic:
            raise AudioError("No audio output to record: is pulseaudio-utils installed?")
        self._thread = threading.Thread(target=self._housekeeping, daemon=True)
        self._thread.start()

    def stop(self) -> bytes:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        for s in list(self.sources.values()):
            s.recorder.stop()
        with self._lock:
            now = self._time()
            for src in self.sources.values():       # very short meeting: speed not measured yet
                if src.factor is None:
                    src.factor = rate_factor(src.nbytes, now - src.first, self.rate) if src.first else 1
                    whole = len(src.raw) - len(src.raw) % (SAMPLE_WIDTH * src.factor)
                    src.buf.extend(downsample(bytes(src.raw[:whole]), src.factor))
                    src.raw.clear()
            self._drain(final=True)
            self._emit(len(self._pending))
        return b""

    def report(self) -> str:
        """One line for the log: which sources were recorded and how loud they got."""
        parts = []
        for s in self.sources.values():
            extra = f", x{s.factor}" if s.factor and s.factor != 1 else ""
            if s.dropped:
                extra += f", dropped {s.dropped / (self.rate * SAMPLE_WIDTH):.1f} s"
            parts.append(f"{s.name} (max {s.loudest:.3f}{extra})")
        return ", ".join(parts) + (f" | {'; '.join(self.notes)}" if self.notes else "")
