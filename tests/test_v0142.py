"""v0.14.2: fewer misheard or mangled words in dictation."""
from parla import stt, vocab
from parla.cleanup import clean


def test_point_as_a_word_is_kept():
    assert clean("Questo è il punto", "it") == "Questo è il punto"
    assert clean("A che punto", "it") == "A che punto"
    assert clean("Parliamo dell'ultimo punto", "it") == "Parliamo dell'ultimo punto"
    assert clean("C'est le point", "fr").startswith("C'est le point")


def test_spoken_full_stop_still_works():
    assert clean("Ci vediamo domani punto", "it") == "Ci vediamo domani."
    assert clean("Ci vediamo domani, punto.", "it") == "Ci vediamo domani."
    assert clean("On se voit demain point", "fr") == "On se voit demain."


def test_vocabulary_not_in_prompt_when_hotwords(monkeypatch):
    seen = {}

    class Model:
        def transcribe(self, audio, **kw):
            seen.clear()
            seen.update(kw)
            return [], type("I", (), {"language": "it"})()

    b = stt.FasterWhisperBackend("small", "cpu", "int8", vocabulary="Okta, Jamf")
    b._model = Model()
    monkeypatch.setattr(b, "_hotwords", lambda: {"hotwords": "Okta  Jamf"})
    monkeypatch.setattr(stt, "wav_to_float32", lambda wav: [])
    b.transcribe(b"", "it")
    assert "Okta" not in seen["initial_prompt"] and seen["hotwords"] == "Okta  Jamf"
    assert seen["vad_parameters"] == stt.VAD_PARAMETERS

    monkeypatch.setattr(b, "_hotwords", lambda: {})
    b.transcribe(b"", "it")
    assert "Okta, Jamf" in seen["initial_prompt"] and "hotwords" not in seen


def test_old_vocabulary_template_is_replaced(tmp_path, monkeypatch):
    path = tmp_path / "vocabolario.txt"
    path.write_text(vocab.OLD_TEMPLATE, "utf-8")
    monkeypatch.setattr(vocab, "vocab_path", lambda: path)
    vocab.ensure_file()
    assert vocab.parse(path.read_text("utf-8")) == ([], [])


def test_edited_vocabulary_is_left_alone(tmp_path, monkeypatch):
    path = tmp_path / "vocabolario.txt"
    path.write_text(vocab.OLD_TEMPLATE + "Okta\n", "utf-8")
    monkeypatch.setattr(vocab, "vocab_path", lambda: path)
    vocab.ensure_file()
    assert "Okta" in vocab.parse(path.read_text("utf-8"))[0]
