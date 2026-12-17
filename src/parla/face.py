"""How the voice arrives while you speak (silent / weak / good / loud), and whether the
engine was unsure of a transcription ("doubt"). The window colours its bars with it:
blue = fine, yellow = a bit low, red = nothing heard or too loud."""

from __future__ import annotations

MOODS = ("silent", "weak", "good", "loud", "thinking", "doubt")

# Thresholds on the RMS level (0..1) of the loudest block in the last ~0.9 s.
SILENT_BELOW = 0.006      # same as audio.is_silence
WEAK_BELOW = 0.02         # about -34 dBFS
CLIP_PEAK = 0.98          # a sample at 98 % of full scale counts as clipping


def classify_voice(blocks) -> str:
    """blocks: recent (rms, peak) pairs, both 0..1. Returns silent/weak/good/loud.

    The loudest recent block counts, so the short pauses between words do
    not make the face fall asleep."""
    blocks = list(blocks)
    if not blocks:
        return "silent"
    if sum(1 for _r, p in blocks if p >= CLIP_PEAK) >= 2:
        return "loud"
    best = max(r for r, _p in blocks)
    if best < SILENT_BELOW:
        return "silent"
    if best < WEAK_BELOW:
        return "weak"
    return "good"


def is_doubtful(confidence: float | None, threshold: float = 0.5) -> bool:
    """True when Whisper's confidence (0..1) is low. None = not known."""
    return confidence is not None and confidence < threshold
