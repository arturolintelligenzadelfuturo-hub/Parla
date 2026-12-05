import array
import math
import random
import shutil

import pytest

from parla import audio
from parla.vocab import Vocabulary, parse


def test_parse_words_and_fixes():
    words, fixes = parse("# commento\nMontréal\n\nparla piano => Parlà\nOkta  # inline\n")
    assert words == ["Montréal", "Parlà", "Okta"]
    assert fixes == [("parla piano", "Parlà")]


def test_vocabulary_applies_fixes_and_reloads(tmp_path):
    f = tmp_path / "vocabolario.txt"
    f.write_text("parla piano => Parlà\n", "utf-8")
    v = Vocabulary(f)
    assert v.apply("Uso Parla Piano ogni giorno.") == "Uso Parlà ogni giorno."
    assert v.as_prompt("Jamf") == "Jamf, Parlà"
    f.write_text("vancuver => Vancouver\n", "utf-8")
    import os
    os.utime(f, (1, 1))  # force a different mtime
    assert v.apply("Vivo a vancuver.") == "Vivo a Vancouver."


def test_vocabulary_missing_file_is_harmless(tmp_path):
    v = Vocabulary(tmp_path / "none.txt")
    assert v.apply("ciao") == "ciao" and v.as_prompt() == ""


def _tone_with_noise(rate=16000, seconds=1.0):
    rnd = random.Random(1)
    samples = array.array("h", (
        int(8000 * math.sin(2 * math.pi * 220 * i / rate) + rnd.randint(-1500, 1500))
        for i in range(int(rate * seconds))))
    return samples.tobytes()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_denoise_keeps_length_and_changes_audio():
    pcm = _tone_with_noise()
    out = audio.denoise(pcm, 16000)
    assert abs(len(out) - len(pcm)) <= 16000 and out != pcm


def test_denoise_without_ffmpeg_returns_input(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    pcm = _tone_with_noise(seconds=0.1)
    assert audio.denoise(pcm, 16000) == pcm


def test_prepare_respects_config(monkeypatch):
    called = []
    monkeypatch.setattr(audio, "denoise", lambda pcm, rate: called.append(1) or pcm)
    audio.prepare(b"\0\0", 16000, {"audio": {"denoise": False}})
    assert called == []
    audio.prepare(b"\0\0", 16000, {"audio": {"denoise": True}})
    assert called == [1]
