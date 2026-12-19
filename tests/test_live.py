"""Live dictation text: pieces cut at pauses, transcribed while recording, joined at Stop."""
import array
import math
import time

from parla import live

RATE = 16000


def tone(seconds, amp=8000):
    n = int(seconds * RATE)
    return array.array("h", (int(amp * math.sin(2 * math.pi * 220 * i / RATE)) for i in range(n))).tobytes()


def quiet(seconds):
    return b"\x00\x00" * int(seconds * RATE)


def test_cut_at_a_pause_after_two_seconds():
    pcm = tone(3) + quiet(0.6) + tone(2)
    cut = live.find_cut(pcm, RATE)
    assert cut is not None and 3 * RATE * 2 <= cut <= 3.6 * RATE * 2
    assert live.find_cut(tone(1) + quiet(0.6) + tone(0.5), RATE) is None     # too short yet
    assert live.find_cut(tone(5), RATE) is None                              # still talking
    long_cut = live.find_cut(tone(11), RATE)                                 # 10 s without a pause
    assert long_cut is not None and long_cut % 2 == 0 and long_cut >= 5 * RATE * 2


def test_pieces_are_transcribed_while_recording_and_joined():
    audio = tone(2.5) + quiet(0.6) + tone(2.5) + quiet(0.6) + tone(1)
    said = iter(["Ciao.", "Come stai?"])
    calls = []

    def transcribe(pcm):
        calls.append(len(pcm))
        return next(said, "")

    lv = live.LiveDictation(lambda off: audio[off:], RATE, transcribe, polish=str.upper).start()
    for _ in range(60):
        if len(lv.pieces) >= 2:
            break
        time.sleep(0.1)
    done, pieces = lv.finish()
    assert pieces == ["Ciao.", "Come stai?"] and lv.text == "CIAO. COME STAI?"
    assert 0 < done < len(audio) and sum(calls) == done


def test_cancelled_live_text_stops():
    lv = live.LiveDictation(lambda off: b"", RATE, lambda pcm: "x").start()
    lv.cancel()
    assert lv.finish() == (0, [])
