"""Who is speaking in a call: you (microphone) or the others (audio outputs).

In meeting mode the microphone and the audio outputs are recorded as
separate tracks. Every 100 ms frame goes to whichever track has a voice in
it. No voice recognition is needed, and it works with any number of people
on the other side (they are all "the others").

Echo: with a speakerphone (Jabra SPEAK) the microphone also hears the
others. Their track is the clean digital signal, so when both tracks are
active at the same moment the frame goes to the others. A short "you" burst
right after they stop (room echo) is shorter than ``MIN_TURN`` and is merged
into their turn.

Each turn is then transcribed once from the mixed audio, so nothing is
written twice, even with echo.
"""

from __future__ import annotations

import array
from dataclasses import dataclass

from .audio import SAMPLE_WIDTH

ME, OTHERS = "me", "others"

FRAME_SECONDS = 0.1
MIN_TURN = 1.0          # seconds; shorter turns are merged into their neighbours
MIC_FLOOR = 0.008       # minimum RMS for the microphone to count as a voice
OUT_FLOOR = 0.004       # same for the outputs (digital signal: very quiet when nobody talks)
NOISE_FACTOR = 3.0      # a voice is this many times louder than the track's background noise
MIC_CAP = 0.03          # ...but a level this high is always a voice (someone talking the whole chunk
OUT_CAP = 0.02          #    would otherwise look like "background noise" to the percentile)


@dataclass
class Turn:
    start: float        # seconds from the start of the chunk
    end: float
    speaker: str        # ME or OTHERS


def frame_rms(pcm: bytes, rate: int, frame_seconds: float = FRAME_SECONDS) -> list[float]:
    """RMS level (0..1) of each frame."""
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) - len(pcm) % SAMPLE_WIDTH])
    step = max(1, int(rate * frame_seconds))
    out = []
    for i in range(0, len(a), step):
        seg = a[i : i + step : 2]          # every other sample is plenty for a level
        if not seg:
            break
        out.append((sum(s * s for s in seg) / len(seg)) ** 0.5 / 32768.0)
    return out


def threshold(levels: list[float], floor: float, cap: float) -> float:
    """Voice threshold for a track: above its background noise, never below ``floor``,
    never above ``cap``."""
    if not levels:
        return floor
    quiet = sorted(levels)[len(levels) // 5]   # 20th percentile ≈ background noise
    return max(floor, min(cap, quiet * NOISE_FACTOR))


def label_frames(mic: list[float], out: list[float]) -> list[str | None]:
    """ME / OTHERS / None (silence) for every frame."""
    n = max(len(mic), len(out))
    mic = mic + [0.0] * (n - len(mic))
    out = out + [0.0] * (n - len(out))
    t_mic, t_out = threshold(mic, MIC_FLOOR, MIC_CAP), threshold(out, OUT_FLOOR, OUT_CAP)
    labels: list[str | None] = []
    for m, o in zip(mic, out):
        if o >= t_out:
            labels.append(OTHERS)          # their voice wins: it may be echoing in your mic
        elif m >= t_mic:
            labels.append(ME)
        else:
            labels.append(None)
    return labels


def to_turns(labels: list[str | None], frame_seconds: float = FRAME_SECONDS,
             min_turn: float = MIN_TURN) -> list[Turn]:
    """Group frames into turns. Silence belongs to whoever spoke last."""
    if not labels:
        return []
    first = next((l for l in labels if l), None)
    if first is None:
        return []
    filled, current = [], first
    for l in labels:
        current = l or current
        filled.append(current)
    runs: list[list] = []                  # [start_frame, end_frame, speaker, voiced frames]
    for i, (l, raw) in enumerate(zip(filled, labels)):
        if runs and runs[-1][2] == l:
            runs[-1][1] = i + 1
        else:
            runs.append([i, i + 1, l, 0])
        if raw:
            runs[-1][3] += 1
    min_frames = max(1, round(min_turn / frame_seconds))
    # a turn with less than min_turn of actual voice (echo tail, a cough, "mh")
    # is merged into the previous turn (or the next one at the very start)
    changed = True
    while changed and len(runs) > 1:
        changed = False
        for i, r in enumerate(runs):
            if r[3] < min_frames:
                if i > 0:
                    runs[i - 1][1] = r[1]
                    runs[i - 1][3] += r[3]
                else:
                    runs[1][0] = r[0]
                    runs[1][3] += r[3]
                runs.pop(i)
                changed = True
                break
        merged = []                        # neighbours that are now the same speaker
        for r in runs:
            if merged and merged[-1][2] == r[2]:
                merged[-1][1] = r[1]
                merged[-1][3] += r[3]
            else:
                merged.append(r)
        runs = merged
    return [Turn(a * frame_seconds, b * frame_seconds, s) for a, b, s, _ in runs]


def turns(mic_pcm: bytes, out_pcm: bytes, rate: int) -> list[Turn]:
    return to_turns(label_frames(frame_rms(mic_pcm, rate), frame_rms(out_pcm, rate)))


def slice_pcm(pcm: bytes, rate: int, start: float, end: float) -> bytes:
    a = int(start * rate) * SAMPLE_WIDTH
    b = int(end * rate) * SAMPLE_WIDTH
    return pcm[a:b]


# ------------------------------------------------------- word by word ---

def frame_labels(mic_pcm: bytes, out_pcm: bytes, rate: int) -> list[str | None]:
    return label_frames(frame_rms(mic_pcm, rate), frame_rms(out_pcm, rate))


def speaker_at(labels: list[str | None], turns_: list[Turn], start: float, end: float,
               frame_seconds: float = FRAME_SECONDS) -> str | None:
    """Who said the word between ``start`` and ``end``: the track with a voice in those
    frames; if both are quiet there, the turn it falls in."""
    a = max(0, int(start / frame_seconds))
    b = max(a + 1, int(end / frame_seconds + 0.999))
    votes = [l for l in labels[a:b] if l]
    if votes:
        others = votes.count(OTHERS)
        return OTHERS if others >= len(votes) - others else ME
    mid = (start + end) / 2
    for t in turns_:
        if t.start <= mid < t.end:
            return t.speaker
    return turns_[-1].speaker if turns_ else None


def assign_words(words: list[tuple[float, float, str]], mic_pcm: bytes, out_pcm: bytes,
                 rate: int, min_words: int = 2) -> list[tuple[float, str, str]]:
    """Group Whisper's words into (start, speaker, text) pieces, one per change of speaker.

    A single isolated word flipping to the other side (a breath, an echo) is given back
    to the speaker around it; a real interjection ("oui", "d'accord") of two words or more
    stays with whoever said it."""
    if not words:
        return []
    labels = frame_labels(mic_pcm, out_pcm, rate)
    turns_ = to_turns(labels, min_turn=0.6)
    who = [speaker_at(labels, turns_, s, e) for s, e, _ in words]
    # smooth short flips surrounded by the same speaker
    for i in range(1, len(who) - 1):
        j = i
        while j < len(who) and who[j] == who[i]:
            j += 1
        run = j - i
        if run < min_words and j < len(who) and who[i - 1] == who[j] and who[i] != who[i - 1]:
            for k in range(i, j):
                who[k] = who[i - 1]
    pieces: list[list] = []
    for (s, _e, w), sp in zip(words, who):
        w = w if w[:1].isspace() else " " + w      # some servers give words without spaces
        if pieces and pieces[-1][1] == sp:
            pieces[-1][2] += w
        else:
            pieces.append([s, sp, w])
    return [(s, sp, " ".join(t.split())) for s, sp, t in pieces if t.strip()]
