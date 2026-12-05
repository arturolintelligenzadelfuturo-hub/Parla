"""Small face that tells you, while you speak, whether Parlà hears you well.

Moods:
  silent   - closed eyes, flat mouth: nothing reaches the microphone
  weak     - raised eyebrows, small "o": speak closer / louder
  good     - smile: clear voice, right volume
  loud     - wide eyes, open mouth: too loud, the microphone saturates
  thinking - eyes up: transcribing
  doubt    - one eyebrow up, crooked mouth: Whisper was not sure ("I may have
             misunderstood, check the text")

Drawn with Tk canvas lines in the logo's style (no emoji).
"""

from __future__ import annotations

MOODS = ("silent", "weak", "good", "loud", "thinking", "doubt")

COLOURS = {
    "silent": "#a1a1aa",
    "weak": "#f5a524",
    "good": "#20b8d8",     # the logo's turquoise
    "loud": "#ff4d5e",
    "thinking": "#d4d4d8",
    "doubt": "#f5a524",
}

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


INK = "#161618"        # features: the window background, cut into the coloured face
WHITE = "#f4f4f5"


def draw(cv, cx: float, cy: float, r: float, mood: str, tag: str) -> None:
    """(Re)draw the face centred on (cx, cy) with radius r; all items get ``tag``.

    Flat style: a disc in the mood's colour with the features cut in dark,
    like the logo's white-on-colour look. "" hides the face."""
    cv.delete(tag)
    if mood not in COLOURS:
        return
    c = COLOURS[mood]
    w = max(1.5, r * 0.16)                     # stroke of mouth and brows
    line = dict(fill=INK, width=w, capstyle="round", tags=tag)
    arc = dict(style="arc", outline=INK, width=w, tags=tag)
    cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=c, outline="", tags=tag)
    ex, ey = r * 0.36, cy - r * 0.18           # eye offset and height
    ew, eh = r * 0.13, r * 0.2                 # eye half-width / half-height (slightly tall)

    def eyes(dx=0.0, dy=0.0, scale=1.0):
        for sx in (-1, 1):
            x, y = cx + sx * ex + dx, ey + dy
            cv.create_oval(x - ew * scale, y - eh * scale, x + ew * scale, y + eh * scale,
                           fill=INK, outline="", tags=tag)

    if mood == "silent":                       # asleep: closed eyes, small calm mouth
        for sx in (-1, 1):
            x = cx + sx * ex
            cv.create_arc(x - r * 0.18, ey - r * 0.2, x + r * 0.18, ey + r * 0.12,
                          start=200, extent=140, **arc)
        cv.create_line(cx - r * 0.18, cy + r * 0.42, cx + r * 0.18, cy + r * 0.42, **line)
    elif mood == "weak":                       # "eh? speak up": raised brows, small round mouth
        eyes()
        for sx in (-1, 1):
            x = cx + sx * ex
            cv.create_arc(x - r * 0.2, ey - r * 0.52, x + r * 0.2, ey - r * 0.2,
                          start=30, extent=120, **arc)
        m = r * 0.14
        cv.create_oval(cx - m, cy + r * 0.42 - m, cx + m, cy + r * 0.42 + m, fill=INK, outline="", tags=tag)
    elif mood == "good":                       # happy: big smile
        eyes()
        cv.create_arc(cx - r * 0.52, cy - r * 0.42, cx + r * 0.52, cy + r * 0.62,
                      start=205, extent=130, **arc)
    elif mood == "loud":                       # startled: white eyes, wide-open mouth
        for sx in (-1, 1):
            x = cx + sx * ex
            o = r * 0.24
            cv.create_oval(x - o, ey - o, x + o, ey + o, fill=WHITE, outline="", tags=tag)
            p = r * 0.1
            cv.create_oval(x - p, ey - p, x + p, ey + p, fill=INK, outline="", tags=tag)
        cv.create_oval(cx - r * 0.24, cy + r * 0.2, cx + r * 0.24, cy + r * 0.66, fill=INK, outline="", tags=tag)
    elif mood == "thinking":                   # eyes up to the side, mouth pushed aside
        eyes(dx=r * 0.08, dy=-r * 0.1, scale=0.85)
        cv.create_line(cx - r * 0.05, cy + r * 0.42, cx + r * 0.3, cy + r * 0.38, **line)
    elif mood == "doubt":                      # one brow up, crooked mouth
        eyes()
        cv.create_line(cx - ex - r * 0.18, ey - r * 0.34, cx - ex + r * 0.18, ey - r * 0.34, **line)
        cv.create_line(cx + ex - r * 0.18, ey - r * 0.36, cx + ex + r * 0.16, ey - r * 0.52, **line)
        cv.create_line(cx - r * 0.34, cy + r * 0.46, cx + r * 0.34, cy + r * 0.32, **line)
