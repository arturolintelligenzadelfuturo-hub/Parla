"""0.11.0: who speaks in a call (Io / Altri), meeting as the main button."""

import array
import json
from datetime import datetime

from parla import audio, config, meeting, speakers
from parla.stt import Backend, Result

RATE = 16000


def tone(seconds, amp=8000):
    n = int(seconds * RATE)
    return array.array("h", (amp if (i // 20) % 2 else -amp for i in range(n))).tobytes()


def silence(seconds):
    return b"\0\0" * int(seconds * RATE)


def noise(seconds, amp=60):
    n = int(seconds * RATE)
    return array.array("h", ((i * 7919) % (2 * amp) - amp for i in range(n))).tobytes()


# ------------------------------------------------------------- speakers ---

def test_turns_follow_the_track_with_a_voice():
    # 0-3 s I speak, 3-6 s they speak, 6-8 s I speak again
    mic = tone(3) + silence(3) + tone(2)
    out = silence(3) + tone(3) + silence(2)
    t = speakers.turns(mic, out, RATE)
    assert [x.speaker for x in t] == [speakers.ME, speakers.OTHERS, speakers.ME]
    assert abs(t[1].start - 3.0) < 0.15 and abs(t[2].start - 6.0) < 0.15


def test_echo_in_the_microphone_goes_to_the_others():
    # speakerphone: while they talk, my mic hears them too (weaker)
    mic = tone(3) + tone(3, amp=2500) + silence(1)
    out = silence(3) + tone(3) + silence(1)
    t = speakers.turns(mic, out, RATE)
    assert [x.speaker for x in t] == [speakers.ME, speakers.OTHERS]


def test_short_echo_tail_is_merged():
    # 0.3 s of room echo in my mic right after they stop: not a turn of mine
    mic = silence(3) + tone(0.3, amp=3000) + silence(2)
    out = tone(3) + silence(2.3)
    t = speakers.turns(mic, out, RATE)
    assert [x.speaker for x in t] == [speakers.OTHERS]


def test_background_noise_in_the_mic_is_not_a_voice():
    mic = noise(6, amp=400)                 # fan / keyboard hum
    out = silence(2) + tone(4)
    t = speakers.turns(mic, out, RATE)
    assert [x.speaker for x in t] == [speakers.OTHERS]


def test_silence_has_no_turns():
    assert speakers.turns(silence(3), silence(3), RATE) == []


def test_turns_cover_the_whole_chunk():
    mic = tone(2) + silence(4)
    out = silence(2) + tone(2) + silence(2)
    t = speakers.turns(mic, out, RATE)
    assert t[0].start == 0 and abs(t[-1].end - 6.0) < 0.15
    assert all(a.end == b.start for a, b in zip(t, t[1:]))


# -------------------------------------------------------- MixRecorder ---

def test_mix_recorder_hands_over_both_tracks():
    got = []
    rec = audio.MixRecorder("parecord", RATE, 1.0, lambda c: None, monitors=lambda: [],
                            on_tracks=lambda m, a, b: got.append((m, a, b)))
    mic = audio._Source("mic", None, factor=1)
    out = audio._Source("sink.monitor", None, factor=1)
    rec.sources = {"mic": mic, "sink.monitor": out}
    mic.buf.extend(tone(1.2))
    out.buf.extend(silence(1.2))
    import time as _t
    mic.last = out.last = _t.monotonic()
    rec._time = _t.monotonic
    with rec._lock:
        rec._drain()
    assert len(got) == 1
    mix, m, o = got[0]
    assert len(mix) == len(m) == len(o) == RATE * 2
    assert m == mix and o == silence(1)


# --------------------------------------------------------- session ------

class FakeBackend(Backend):
    """Says 'mic' or 'call' depending on which tone is in the audio."""

    def __init__(self):
        self.calls = 0

    def transcribe(self, wav, language):
        self.calls += 1
        pcm = wav[44:]
        a = array.array("h")
        a.frombytes(pcm[: len(pcm) - len(pcm) % 2])
        loud = max((abs(x) for x in a), default=0)
        return Result(text="Ciao da me." if loud > 6000 else "Buongiorno da loro.", language="it")


def make_cfg(tmp_path):
    cfg = config.load()
    cfg["meeting"]["notes_dir"] = str(tmp_path)
    cfg["meeting"]["summary"] = False
    cfg["audio"]["denoise"] = False
    cfg["general"]["language"] = "it"
    return cfg


def test_session_labels_who_speaks(tmp_path):
    cfg = make_cfg(tmp_path)
    s = meeting.MeetingSession(cfg, FakeBackend(), "prova")
    s.started = datetime(2026, 12, 3, 12, 0, 0)
    mic = tone(3, amp=9000) + silence(3)
    out = silence(3) + tone(3, amp=4000)
    mix = audio.mix(mic, out)
    s._worker.start()
    s._on_tracks(mix, mic, out)
    got = s._tracks.feed(b"", b"", b"", final=True)
    if got:
        s._enqueue(got[0], got[1:])
    s._queue.put(None)
    s._worker.join()
    path = s.finish(6.0)
    md = path.read_text("utf-8")
    assert "**[2026-12-03 12:00:00] Io:** Ciao da me." in md
    assert "Altri:** Buongiorno da loro." in md
    data = json.loads(path.with_suffix(".json").read_text("utf-8"))
    order = [x["speaker"] for x in data["segments"]]
    assert [w for i, w in enumerate(order) if i == 0 or order[i - 1] != w] == ["me", "others"]


def test_custom_names(tmp_path):
    cfg = make_cfg(tmp_path)
    cfg["meeting"]["name_me"] = "Marco"
    segs = [meeting.Segment(0, "Ciao.", speakers.ME), meeting.Segment(4, "Salve.", speakers.OTHERS)]
    md = meeting.render_notes("t", datetime(2026, 1, 1), 8, "it", segs, None, cfg)
    assert "Marco:** Ciao." in md and "Altri:** Salve." in md


def test_french_labels():
    segs = [meeting.Segment(0, "Bonjour.", speakers.ME), meeting.Segment(4, "Salut.", speakers.OTHERS)]
    md = meeting.render_notes("t", datetime(2026, 1, 1), 8, "fr", segs, None)
    assert "Moi:** Bonjour." in md and "Autres:** Salut." in md


def test_same_speaker_pieces_become_one_paragraph():
    segs = [meeting.Segment(0, "Prima frase.", speakers.OTHERS),
            meeting.Segment(30, "Seconda frase.", speakers.OTHERS),
            meeting.Segment(40, "Ok.", speakers.ME)]
    merged = meeting.merge_turns(segs)
    assert [m.text for m in merged] == ["Prima frase. Seconda frase.", "Ok."]


def test_unlabelled_notes_keep_the_old_format():
    segs = [meeting.Segment(0, "Ciao.")]
    md = meeting.render_notes("t", datetime(2026, 1, 1, 9), 8, "it", segs, None)
    assert "[2026-01-01 09:00:00] Ciao." in md and "**" not in md.split("## Trascrizione")[1]


def test_summary_prompt_says_who_speaks():
    segs = [meeting.Segment(0, "Mando il file.", speakers.ME)]
    assert "Io: Mando il file." in meeting.transcript_text(segs, "it")


def test_track_chunker_keeps_tracks_aligned():
    tc = meeting.TrackChunker(RATE)
    mic = tone(4) + silence(0.5) + tone(3)
    out = silence(4.5) + tone(3)
    mix = audio.mix(mic, out)
    got = tc.feed(mix, mic, out)
    assert got and len(got[0]) == len(got[1]) == len(got[2])
    rest = tc.feed(b"", b"", b"", final=True)
    assert got[1] + rest[1] == mic and got[2] + rest[2] == out


# ------------------------------------------------ 0.11.1: notes in the window ---

def test_preview_live_shows_who_speaks():
    segs = [meeting.Segment(0, "Ciao.", speakers.ME), meeting.Segment(5, "Salve.", speakers.OTHERS)]
    text = meeting.preview_text(segs, "it")
    assert text == "[00:00:00] Io: Ciao.\n\n[00:00:05] Altri: Salve."


def test_preview_keeps_the_newest_part():
    segs = [meeting.Segment(i * 10, f"Frase numero {i}.", speakers.ME if i % 2 else speakers.OTHERS)
            for i in range(200)]
    text = meeting.preview_text(segs, "it", max_chars=300)
    assert text.startswith("…") and "Frase numero 199." in text and len(text) < 400


def test_preview_final_shows_the_summary():
    summ = meeting.Summary(["Parlato del budget."], ["Si compra il NAS."], ["Marco manda il preventivo."])
    text = meeting.preview_text([], "it", summary=summ)
    assert "• Parlato del budget." in text and "DECISIONI" in text and "☐ Marco manda il preventivo." in text


def test_status_reports_the_last_meeting(tmp_path):
    from parla import daemon
    cfg = make_cfg(tmp_path)
    ctl = daemon.Controller(cfg)
    st = ctl.status()
    assert st["meeting_live"] == "" and st["last_kind"] == "" and st["last_notes"] == ""
    s = meeting.MeetingSession(cfg, FakeBackend(), "prova")
    s.segments.append(meeting.Segment(0, "Ciao.", speakers.ME))
    ctl.meeting = s
    assert ctl.status()["meeting_live"] == "[00:00:00] Io: Ciao."


def test_window_box_follows_the_meeting(monkeypatch, tmp_path):
    import importlib
    import sys
    from unittest import mock
    tk = mock.MagicMock()
    font = mock.MagicMock()
    font.Font.return_value.measure.return_value = 20
    font.families.return_value = ["Montserrat"]
    tk.font = font

    class Var:
        def __init__(self, value=None):
            self.v = value

        def get(self):
            return self.v

        def set(self, v):
            self.v = v
    tk.StringVar = Var
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setitem(sys.modules, "tkinter", tk)
    monkeypatch.setitem(sys.modules, "tkinter.font", font)
    sys.modules.pop("parla.gui", None)
    gui = importlib.import_module("parla.gui")
    monkeypatch.setattr(gui, "spawn_background", lambda **k: True)
    monkeypatch.setattr(gui.threading, "Thread", mock.MagicMock())
    opened = []
    monkeypatch.setattr(gui, "open_path", lambda p: opened.append(str(p)))
    app = gui.App()
    base = {"version": gui.__version__, "state": "meeting", "language": "it", "model": "small", "engine": "ready",
            "last_text": "dettato", "last_error": "", "notice": "", "meeting": "/n/live.md",
            "meeting_live": "[00:00:00] Io: Ciao.", "last_kind": "", "last_notes": ""}
    app.show_status(dict(base))
    assert app.box_file == "/n/live.md"
    titles = [c.kwargs.get("text") for c in app.cv.itemconfigure.call_args_list]
    assert "RIUNIONE IN CORSO" in titles
    app.copy_last()
    assert opened == ["/n/live.md"]
    app.show_status(dict(base, state="idle", meeting=None, last_kind="meeting",
                         last_notes="/n/fatta.md", last_notes_preview="• Riassunto."))
    assert app.box_file == "/n/fatta.md"
    app.show_status(dict(base, state="idle", meeting=None, last_kind="dictation",
                         last_notes="/n/fatta.md"))
    assert app.box_file == ""


# ------------------------------------------------------------- 0.12.0 ---

def test_words_are_given_to_who_said_them():
    # 0-3 s I speak, 3-6 s they speak
    mic = tone(3) + silence(3)
    out = silence(3) + tone(3)
    words = [(0.2, 0.6, " Tu"), (0.7, 1.1, " rentres"), (1.2, 2.5, " demain ?"),
             (3.2, 3.6, " Oui,"), (3.7, 4.4, " lundi"), (4.5, 5.5, " matin.")]
    got = speakers.assign_words(words, mic, out, RATE)
    assert got == [(0.2, "me", "Tu rentres demain ?"), (3.2, "others", "Oui, lundi matin.")]


def test_a_single_stray_word_stays_with_the_speaker_around_it():
    mic = tone(6)
    out = silence(2) + tone(0.3) + silence(3.7)        # a click on their side
    words = [(0.5, 1.5, " Je"), (1.6, 2.2, " pense"), (2.0, 2.3, " que"), (3.0, 4.0, " oui.")]
    got = speakers.assign_words(words, mic, out, RATE)
    assert [g[1] for g in got] == ["me"]


def test_repeated_phrases_are_collapsed():
    c = meeting.collapse_repeats
    assert c("Ça va à l'hôpital, ça va à l'hôpital, ça va à l'hôpital. Bon.") == "Ça va à l'hôpital. Bon."
    assert c("Oh, c'est ça, c'est ça, c'est ça, c'est ça.") == "Oh, c'est ça."
    assert c("c'est ça, c'est ça") == "c'est ça, c'est ça"            # a natural double stays


def test_hallucinated_segments_are_dropped():
    from parla import stt
    assert stt.is_hallucination({"no_speech_prob": 0.9, "avg_logprob": -1.2})
    assert stt.is_hallucination({"compression_ratio": 3.1, "avg_logprob": -0.2})
    assert not stt.is_hallucination({"no_speech_prob": 0.1, "avg_logprob": -0.3, "compression_ratio": 1.4})
    raw = json.dumps({"text": "x", "segments": [
        {"start": 0, "end": 2, "text": " Bonjour.", "avg_logprob": -0.2, "no_speech_prob": 0.05},
        {"start": 2, "end": 4, "text": " Sous-titres réalisés par la communauté.", "avg_logprob": -1.3,
         "no_speech_prob": 0.9}]})
    assert stt.ServerBackend.parse_response(raw).text == "Bonjour."


def test_context_is_added_to_the_prompt():
    from parla import stt
    p = stt.with_context("Trascrizione in italiano.", "abc " + "parola " * 60 + "fine")
    assert p.startswith("Trascrizione in italiano.") and p.endswith("fine") and len(p) < 260


class WordBackend(Backend):
    """Whisper with word times; remembers what it was given."""

    def __init__(self):
        self.seen = []

    def transcribe(self, wav, language, context="", words=False):
        self.seen.append((context, words))
        return Result(text="Ciao da me. Buongiorno da loro.", language="it",
                      words=[(0.1, 0.5, " Ciao"), (0.6, 1.0, " da"), (1.1, 2.5, " me."),
                             (3.1, 3.8, " Buongiorno"), (3.9, 4.3, " da"), (4.4, 5.5, " loro.")])


def test_session_transcribes_the_whole_chunk_once(tmp_path):
    cfg = make_cfg(tmp_path)
    cfg["meeting"]["document"] = False
    be = WordBackend()
    s = meeting.MeetingSession(cfg, be, "prova")
    mic = tone(3, amp=9000) + silence(3)
    out = silence(3) + tone(3, amp=4000)
    segs = s._process(0.0, audio.mix(mic, out), (mic, out))
    assert len(be.seen) == 1 and be.seen[0][1] is True           # one call, with word times
    assert [(x.speaker, x.text) for x in segs] == [("me", "Ciao da me."), ("others", "Buongiorno da loro.")]
    s.segments.extend(segs)
    s._process(6.0, audio.mix(mic, out), (mic, out))
    assert "Buongiorno da loro." in be.seen[1][0]                 # the next chunk gets the context


def test_old_engines_without_extra_arguments_still_work(tmp_path):
    cfg = make_cfg(tmp_path)
    s = meeting.MeetingSession(cfg, FakeBackend(), "prova")
    mic = tone(3, amp=9000) + silence(3)
    out = silence(3) + tone(3, amp=4000)
    segs = s._process(0.0, audio.mix(mic, out), (mic, out))
    assert [x.speaker for x in segs] == ["me", "others"]


def test_pick_model():
    from parla import cleanup
    assert cleanup.pick_model("llama3.2", ["llama3.2:latest", "qwen2.5:7b"]) == "llama3.2:latest"
    assert cleanup.pick_model("llama3.2", ["nomic-embed-text:latest", "qwen2.5:7b"]) == "qwen2.5:7b"
    assert cleanup.pick_model("llama3.2", ["nomic-embed-text:latest"]) == ""
    assert cleanup.pick_model("llama3.2", []) == ""


def test_summary_without_ollama_is_simple_but_clean(monkeypatch):
    from parla import cleanup
    monkeypatch.setattr(cleanup, "ollama_models", lambda url, timeout=3: [])
    cfg = config.defaults()
    segs = [meeting.Segment(0, "C'est parti, c'est parti. Oh, c'est ça, c'est ça."),
            meeting.Segment(5, "Le projet de reconditionnement des ordinateurs portables avance bien cette semaine."),
            meeting.Segment(9, "Il faut envoyer le devis au client avant vendredi prochain.")]
    summ = meeting.summarise(segs, "fr", cfg)
    assert summ.generated_by == "extractive"
    assert not any("parti" in s for s in summ.summary)
    assert summ.actions == ["Il faut envoyer le devis au client avant vendredi prochain."]


def test_long_meetings_are_summarised_in_parts(monkeypatch):
    from parla import cleanup
    calls = []
    monkeypatch.setattr(cleanup, "ollama_models", lambda url, timeout=3: ["qwen2.5:7b"])
    monkeypatch.setattr(cleanup, "ollama_generate", lambda url, model, prompt, timeout=60: calls.append(model)
                        or '{"summary": ["Punto %d."], "decisions": [], "actions": ["Fare X."]}' % len(calls))
    cfg = config.defaults()
    segs = [meeting.Segment(i * 10, "Frase abbastanza lunga per riempire la trascrizione " * 3) for i in range(200)]
    summ = meeting.summarise(segs, "it", cfg)
    assert len(calls) > 1 and calls[0] == "qwen2.5:7b"
    assert summ.actions == ["Fare X."] and len(summ.summary) == len(calls)
    assert summ.generated_by == "ollama (qwen2.5:7b)"


def test_word_document(tmp_path):
    import zipfile
    from xml.dom import minidom
    from parla import docx_notes
    segs = [meeting.Segment(0, "Bonjour & bienvenue <tous>.", speakers.ME),
            meeting.Segment(5, "Merci.", speakers.OTHERS)]
    summ = meeting.Summary(["Point."], [], ["Envoyer le devis."], "extractive")
    p = docx_notes.build_docx(tmp_path / "n.docx", "Réunion", datetime(2026, 12, 3, 13, 0), 65, "fr",
                              segs, summ, lambda w, c: meeting.speaker_name(w, c), meeting.merge_turns)
    with zipfile.ZipFile(p) as z:
        names = set(z.namelist())
        assert {"word/document.xml", "word/styles.xml", "[Content_Types].xml", "word/media/logo.png"} <= names
        for n in names:
            if n.endswith(".xml") or n.endswith(".rels"):
                minidom.parseString(z.read(n))                    # every part is valid XML
        doc = z.read("word/document.xml").decode()
    assert "Bonjour &amp; bienvenue &lt;tous&gt;." in doc and "Autres" in doc and "Envoyer le devis." in doc


def test_meeting_end_writes_the_word_document(tmp_path, monkeypatch):
    from parla import docx_notes
    monkeypatch.setattr(docx_notes, "to_pdf", lambda p, timeout=120: None)
    cfg = make_cfg(tmp_path)
    s = meeting.MeetingSession(cfg, FakeBackend(), "prova")
    s.segments.append(meeting.Segment(0, "Ciao.", speakers.ME))
    path = s.finish(5)
    assert path.with_suffix(".docx").exists() and path.exists() and path.with_suffix(".json").exists()
