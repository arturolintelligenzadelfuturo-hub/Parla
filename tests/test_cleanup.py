import pytest

from parla.cleanup import NNBSP, clean, french_typography, polish
from parla import config


@pytest.mark.parametrize("raw, expected", [
    ("ehm allora il il punto è che virgola domani andiamo al mare punto",
     "Allora il punto è che, domani andiamo al mare."),
    ("Ciao, virgola, come stai punto interrogativo vai a capo ehm tutto bene punto esclamativo",
     "Ciao, come stai?\nTutto bene!"),
    ("primo punto a capo secondo", "Primo.\nSecondo"),
    ("apri parentesi nota bene chiudi parentesi", "(Nota bene)"),
    # Must NOT be treated as commands:
    ("il progetto è a capo del team", "Il progetto è a capo del team"),
    ("ho fatto due punti in partita.", "Ho fatto due punti in partita."),
    ("il punto è chiaro", "Il punto è chiaro"),
    ("uhm, ehm,", ""),
])
def test_italian(raw, expected):
    assert clean(raw, "it") == expected


@pytest.mark.parametrize("raw, expected", [
    ("euh bonjour virgule ça va point d'interrogation à la ligne nous nous sommes vus hier point",
     f"Bonjour, ça va{NNBSP}?\nNous nous sommes vus hier."),
    ("heu le le point important c'est le budget point final", "Le point important c'est le budget."),
    ("Il est 10:30, le site est https://bellawellness.ca", "Il est 10:30, le site est https://bellawellness.ca"),
    ("ouvrez les guillemets super fermez les guillemets", f"«{NNBSP}Super{NNBSP}»"),
    ("attention point d'exclamation", f"Attention{NNBSP}!"),
])
def test_french(raw, expected):
    assert clean(raw, "fr") == expected


def test_french_spacing_can_be_disabled():
    assert clean("ça va point d'interrogation", "fr", french_spacing=False) == "Ça va?"


def test_french_typography_idempotent():
    once = french_typography("Pourquoi ? Voilà : « oui »")
    assert french_typography(once) == once


def test_spoken_punctuation_disabled_keeps_words():
    assert clean("ciao virgola tutto bene", "it", spoken_punctuation=False) == "Ciao virgola tutto bene"


def test_polish_without_llm_and_disabled():
    cfg = config.defaults()
    assert polish("ehm ciao virgola Giorgio", "it", cfg) == "Ciao, Giorgio"
    cfg["cleanup"]["enabled"] = False
    assert polish("  ehm ciao ", "it", cfg) == "ehm ciao"


def test_polish_falls_back_when_ollama_unreachable():
    cfg = config.defaults()
    cfg["cleanup"]["llm"] = True
    cfg["cleanup"]["ollama_url"] = "http://127.0.0.1:9"  # nothing listens here
    assert polish("ciao virgola mondo", "it", cfg) == "Ciao, mondo"


# ------------------------------------------------------------ Québec ---

def test_quebec_typography_rules():
    from parla.cleanup import clean
    out = clean("est-ce que ça marche ? oui ! voici la liste : un, deux", "qc")
    assert "marche?" in out and "Oui!" in out
    assert "liste :" in out
    assert " " not in out


def test_quebec_keeps_times_and_urls():
    from parla.cleanup import clean
    out = clean("rendez-vous à 10:30 sur https://exemple.ca", "qc")
    assert "10:30" in out and "https://" in out


def test_quebec_uses_french_spoken_punctuation():
    from parla.cleanup import clean
    assert clean("allô virgule ça va point d'interrogation", "qc").startswith("Allô, ça va?")


def test_quebec_speech_language_is_french():
    from parla.stt import build_prompt, whisper_lang
    assert whisper_lang("qc") == "fr" and whisper_lang("it") == "it"
    assert "courriel" in build_prompt("qc")


def test_quebec_meeting_notes_in_french():
    from datetime import datetime
    from parla.meeting import Segment, render_notes
    md = render_notes("Réunion", datetime(2026, 12, 2, 10, 0), 60, "qc", [Segment(0, "Bonjour.")], None)
    assert "language: fr-CA" in md and "## Transcription" in md
