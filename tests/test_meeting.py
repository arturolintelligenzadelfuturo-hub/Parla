import array
import shutil
import subprocess

import pytest

from parla import audio, config, meeting
from parla.stt import Backend, Result

RATE = 16000


def tone(seconds, amp=8000):
    n = int(seconds * RATE)
    return array.array("h", (amp if (i // 20) % 2 else -amp for i in range(n))).tobytes()


def silence(seconds):
    return b"\0\0" * int(seconds * RATE)


def test_quietest_cut_lands_in_silence():
    pcm = tone(7) + silence(0.5) + tone(2.5)
    cut = meeting.quietest_cut(pcm, RATE) / 2 / RATE
    assert 7.0 <= cut <= 7.5


def test_chunker_preserves_all_audio():
    ch = meeting.Chunker(RATE)
    data = tone(3) + silence(0.3) + tone(3) + silence(0.3) + tone(3)
    out = b""
    for i in range(0, len(data), RATE * 2 * 4):
        out += ch.feed(data[i:i + RATE * 2 * 4]) or b""
    out += ch.feed(b"", final=True) or b""
    assert out == data


def test_extractive_summary_italian():
    segs = [
        meeting.Segment(0, "Oggi parliamo del budget del progetto laptop. Il budget del progetto è limitato."),
        meeting.Segment(30, "Abbiamo deciso di usare Debian su tutti i laptop."),
        meeting.Segment(60, "Giorgio deve mandare il preventivo entro venerdì. Va bene."),
    ]
    s = meeting.extractive_summary(segs, "it")
    assert any("Debian" in d for d in s.decisions)
    assert any("preventivo" in a for a in s.actions)
    assert s.summary


def test_extractive_summary_french():
    segs = [
        meeting.Segment(0, "On a décidé de lancer le programme en janvier."),
        meeting.Segment(10, "Il faut envoyer la brochure avant le quinze. Le programme dure onze jours."),
    ]
    s = meeting.extractive_summary(segs, "fr")
    assert any("janvier" in d for d in s.decisions)
    assert any("brochure" in a for a in s.actions)


def test_parse_llm_json_tolerates_wrapping():
    raw = 'Ecco il verbale:\n```json\n{"summary": ["Punto uno"], "decisions": "Si fa", "actions": []}\n```'
    s = meeting.parse_llm_json(raw)
    assert s.summary == ["Punto uno"] and s.decisions == ["Si fa"] and s.actions == []
    assert meeting.parse_llm_json("niente json") is None


def test_render_notes_french_headings():
    from datetime import datetime
    md = meeting.render_notes("Réunion", datetime(2026, 12, 2, 15, 0), 75, "fr",
                              [meeting.Segment(61, "Bonjour à tous.")], meeting.Summary())
    assert "## Résumé" in md and "## Transcription" in md
    assert "[2026-12-02 15:01:01] Bonjour à tous." in md
    assert md.startswith("---\ntitle: \"Réunion\"\ndate: 2026-12-02\nstart: 2026-12-02T15:00:00\nend: 2026-12-02T15:01:15")
    assert "Aucune détectée" in md


class FakeBackend(Backend):
    def __init__(self):
        self.calls = 0

    def transcribe(self, wav, language):
        self.calls += 1
        return Result(f"ehm frase numero {self.calls} del meeting", "it")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_notes_from_file(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    src = tmp_path / "riunione.wav"
    # 9 s tone, 1 s silence, 9 s tone -> with 10 s chunks we expect two segments.
    with open(src, "wb") as fh:
        fh.write(audio.pcm_to_wav(tone(9) + silence(1) + tone(9), RATE))
    cfg = config.defaults()
    cfg["meeting"]["notes_dir"] = str(tmp_path / "notes")
    cfg["meeting"]["chunk_seconds"] = 10
    cfg["cleanup"]["ollama_url"] = "http://127.0.0.1:9"
    backend = FakeBackend()
    out = meeting.notes_from_file(cfg, backend, src, "Riunione di prova")
    text = out.read_text()
    assert out.parent == tmp_path / "notes"
    assert "# Riunione di prova" in text
    assert "## Riassunto" in text and "## Trascrizione" in text
    assert "Frase numero 1 del meeting" in text  # cleaned: filler removed, capitalised
    assert backend.calls == 2
    assert text.startswith("---\ntitle: \"Riunione di prova\"")
    import json, re
    assert re.search(r"^\[\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\] Frase numero 1", text, re.M)
    data = json.loads(out.with_suffix(".json").read_text())
    assert data["title"] == "Riunione di prova" and len(data["segments"]) == 2
    assert data["segments"][0]["text"] == "Frase numero 1 del meeting"
    assert re.match(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d_riunione-di-prova\.md", out.name)
