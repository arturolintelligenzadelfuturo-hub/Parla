"""Live dictation text: while you speak, every phrase is transcribed at the next pause and shown
in the window, instead of only after Stop (Giorgio, 18/12/2026).

The microphone audio is cut at a pause (PAUSE_S of quiet after MIN_VOICE_S of audio),
or at the quietest moment once a piece reaches MAX_PIECE_S. Each piece is transcribed in a
background thread and shown. At Stop the final text is still made from the whole recording, as
before (the most accurate: no word is lost at a cut). Same cutting rules as the Android app.
"""
from __future__ import annotations

import array
import logging
import threading
import time
from typing import Callable

from .audio import SAMPLE_WIDTH

log = logging.getLogger("parla.live")

MIN_VOICE_S = 2.0      # a piece is at least this long
PAUSE_S = 0.3          # quiet that ends a phrase (a breath between sentences)
MAX_PIECE_S = 10.0     # longer than this: cut at the quietest moment
WINDOW_S = 0.05        # loudness measured every 50 ms
POLL_S = 0.3


def _window_levels(pcm: bytes, rate: int) -> list[float]:
    win = max(1, int(rate * WINDOW_S))
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % SAMPLE_WIDTH])
    out = []
    for i in range(0, len(samples) - win + 1, win):
        seg = samples[i:i + win:2]
        out.append(sum(abs(s) for s in seg) / (len(seg) * 32768.0) if seg else 0.0)
    return out


def find_cut(pcm: bytes, rate: int, final: bool = False) -> int | None:
    """Byte offset where the next piece ends, or None to wait for more audio."""
    seconds = len(pcm) / (rate * SAMPLE_WIDTH)
    if seconds < MIN_VOICE_S:
        return None
    levels = _window_levels(pcm, rate)
    if not levels:
        return None
    ranked = sorted(levels)
    floor = ranked[len(ranked) // 10]                    # the quietest 10 %: room noise
    voice = ranked[len(ranked) * 4 // 5]                 # a normal word
    quiet = max(0.006, min(floor * 3, voice * 0.3))      # never as loud as a word
    need = max(1, round(PAUSE_S / WINDOW_S))
    first = round(MIN_VOICE_S / WINDOW_S)
    run = 0
    for i in range(first, len(levels)):
        run = run + 1 if levels[i] < quiet else 0
        if run >= need:
            mid = i - need // 2                          # cut in the middle of the pause
            return mid * int(rate * WINDOW_S) * SAMPLE_WIDTH
    if seconds >= MAX_PIECE_S:
        tail = levels[len(levels) // 2:]                 # quietest moment of the second half
        j = len(levels) // 2 + min(range(len(tail)), key=tail.__getitem__)
        return j * int(rate * WINDOW_S) * SAMPLE_WIDTH
    return None


class LiveDictation:
    """Transcribes the pieces of a dictation while it is being recorded.

    ``peek(offset)`` returns the audio recorded from byte ``offset`` on; ``transcribe(pcm)``
    returns the raw text of one piece (or "" for silence); ``polish(text)`` makes the text
    that is shown.
    """

    def __init__(self, peek: Callable[[int], bytes], rate: int, transcribe: Callable[[bytes], str],
                 polish: Callable[[str], str] = lambda s: s):
        self._peek, self.rate, self._transcribe, self._polish = peek, rate, transcribe, polish
        self.offset = 0                   # bytes already handed to the engine
        self.pieces: list[str] = []
        self.text = ""
        self._stop = threading.Event()
        self._failures = 0
        self._thread = threading.Thread(target=self._run, daemon=True, name="parla-live")

    def start(self) -> "LiveDictation":
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.wait(POLL_S):
            try:
                data = self._peek(self.offset)
                cut = find_cut(data, self.rate)
                if not cut:
                    continue
                piece = data[:cut]
                raw = self._transcribe(piece)
                if self._stop.is_set() and self._cancelled:
                    return
                self.offset += cut
                if raw:
                    self.pieces.append(raw)
                    self.text = self._polish(" ".join(self.pieces))
            except Exception as exc:          # the live text is a bonus: never break the dictation
                self._failures += 1
                log.warning("live text: %s", exc)
                if self._failures >= 3:       # the engine keeps failing: no live text this time
                    return
                time.sleep(1)

    _cancelled = False

    def finish(self, timeout: float | None = None) -> tuple[int, list[str]]:
        """Stop after the piece being transcribed; (bytes already done, their texts)."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout)
        return self.offset, list(self.pieces)

    def halt(self) -> None:
        """Recording stopped: take no more audio (the recorder may start a new dictation)."""
        self._stop.set()

    def cancel(self) -> None:
        self._cancelled = True
        self._stop.set()
