"""Text cleanup tuned for Italian and French dictation.

Rule-based (instant, offline):
  * removes hesitation sounds (ehm, uhm / euh, heu, hum)
  * removes stutters ("il il" -> "il"), keeping legit French doubles ("nous nous")
  * turns spoken punctuation into symbols ("virgola", "point d'interrogation",
    "vai a capo", "à la ligne"...)
  * fixes spacing and capitalisation
  * applies French typography (thin no-break space before ; : ! ? and inside « »)

Optional LLM polishing through Ollama (local or LAN), with rule-based fallback.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

NNBSP = " "  # narrow no-break space used in French typography

FILLERS = {
    "it": ["ehm+", "uhm+", "ehh+", "ahm+", "mh+", "mm+h*", "hmm+"],
    "fr": ["euh+", "heu+", "hum+", "hmm+", "mm+h*", "ben euh"],
    "en": ["uh+", "um+", "erm+", "hmm+", "mm+h*"],
}

# Words that may legitimately appear twice in a row.
DOUBLE_OK = {"nous", "vous", "che", "là", "si", "sì", "no", "très", "molto", "pian", "piano", "via"}

# (spoken phrase regex, replacement). Longer phrases first. Kept conservative
# to avoid eating real words: e.g. bare "punto" only at the very end.
SPOKEN = {
    "it": [
        (r"punto\s+e\s+a\s+capo|punto\s+a\s+capo", ".\n"),
        (r"nuovo\s+paragrafo", "\n\n"),
        (r"vai\s+a\s+capo|nuova\s+riga|a\s+capo\s+riga", "\n"),
        (r"punto\s+e\s+virgola", ";"),
        (r"punto\s+interrogativo", "?"),
        (r"punto\s+esclamativo", "!"),
        (r"puntini\s+(?:di\s+)?sospensione", "…"),
        (r"(?:apri|aperta)\s+parentesi", " ("),
        (r"(?:chiudi|chiusa)\s+parentesi", ") "),
        (r"(?:apri|aperte)\s+virgolette", " «"),
        (r"(?:chiudi|chiuse)\s+virgolette", "» "),
        (r"simbolo\s+due\s+punti", ":"),
        (r"punto\s+fermo", "."),
        (r"virgola", ","),
    ],
    "fr": [
        (r"nouveau\s+paragraphe", "\n\n"),
        (r"point(?:\s+final)?\s*,?\s+(?:retour\s+)?à\s+la\s+ligne", ".\n"),
        (r"(?:retour\s+)?à\s+la\s+ligne|nouvelle\s+ligne", "\n"),
        (r"point[\s-]virgule", ";"),
        (r"point\s+d['’]\s?interrogation", "?"),
        (r"point\s+d['’]\s?exclamation", "!"),
        (r"points\s+de\s+suspension", "…"),
        (r"deux-points", ":"),
        (r"(?:ouvre[rz]?|ouvrez)\s+(?:la\s+)?parenthèse", " ("),
        (r"(?:ferme[rz]?|fermez)\s+(?:la\s+)?parenthèse", ") "),
        (r"(?:ouvre[rz]?|ouvrez)\s+(?:les\s+)?guillemets", " «"),
        (r"(?:ferme[rz]?|fermez)\s+(?:les\s+)?guillemets", "» "),
        (r"point\s+final", "."),
        (r"virgule", ","),
    ],
    "en": [
        (r"new\s+paragraph", "\n\n"),
        (r"new\s+line", "\n"),
        (r"question\s+mark", "?"),
        (r"exclamation\s+(?:mark|point)", "!"),
        (r"semicolon", ";"),
        (r"full\s+stop", "."),
        (r"comma", ","),
    ],
}

# Bare "punto"/"point"/"period" is only a command when it ends the dictation,
# and not when an article or similar comes before it: "questo è il punto",
# "c'est le point" and "that's the period" are real words, not a full stop.
TRAILING_POINT = {"it": r"punto", "fr": r"point", "en": r"period"}
NOT_BEFORE_POINT = {
    "it": ("il", "un", "al", "del", "nel", "sul", "dal", "col", "quel", "questo", "quello", "buon",
           "ogni", "stesso", "mio", "tuo", "suo", "nostro", "vostro", "loro", "che", "quale", "primo",
           "secondo", "ultimo", "terzo", "altro", "nuovo", "unico", "certo", "preciso", "esatto",
           "punto"),
    "fr": ("le", "un", "au", "du", "ce", "mon", "ton", "son", "notre", "votre", "leur", "quel", "chaque",
           "même", "premier", "dernier", "second", "deuxième", "troisième", "autre", "bon", "seul",
           "en", "à", "de", "point"),
    "en": ("the", "a", "that", "this", "each", "every", "trial", "time", "waiting", "grace", "first",
           "second", "last", "my", "your", "his", "her", "our", "their"),
}

_PUNCT_AROUND = r"[ \t,.;:]*"
_SPACE = r"[ \t]*"
_EATS_BEFORE = set(",.;:?!…)»")


def _remove_fillers(text: str, lang: str) -> str:
    words = FILLERS.get(lang, []) + (FILLERS["it"] + FILLERS["fr"] if lang == "auto" else [])
    if not words:
        return text
    pattern = re.compile(r"(?i)(?<![\w'’])(?:" + "|".join(words) + r")(?![\w'’])[,.…]*")
    return pattern.sub(" ", text)


def _remove_stutters(text: str) -> str:
    def repl(match: re.Match) -> str:
        word = match.group(1)
        return match.group(0) if word.lower() in DOUBLE_OK else word

    return re.sub(r"(?i)\b(\w+)(?:[\s,]+\1\b)+", repl, text)


def _spoken_punctuation(text: str, lang: str) -> str:
    langs = ["it", "fr"] if lang == "auto" else [lang]
    for code in langs:
        for phrase, symbol in SPOKEN.get(code, []):
            # Punctuation commands absorb the commas Whisper puts around them
            # ("Ciao, virgola, come"); opening brackets and newlines keep the
            # punctuation that precedes them.
            before = _PUNCT_AROUND if symbol.strip()[:1] in _EATS_BEFORE else _SPACE
            pattern = re.compile(before + r"(?<![\w])(?:" + phrase + r")(?![\w])" + _PUNCT_AROUND, re.I)
            text = pattern.sub(lambda _m, s=symbol: s + (" " if not s.endswith(("\n", " ")) else ""), text)
        trailing = TRAILING_POINT.get(code)
        if trailing:
            text = _trailing_point(text, trailing, NOT_BEFORE_POINT.get(code, ()))
    return text


def _trailing_point(text: str, word: str, not_after: tuple[str, ...]) -> str:
    """Spoken full stop at the very end ("ci vediamo domani punto"), unless the word before
    shows that "punto" is a noun ("questo è il punto", "a che punto")."""
    m = re.search(r"(?i)[\s,]*(?<![\w'’])" + word + r"[\s.,]*$", text)
    if not m:
        return text
    before = re.findall(r"[\w'’]+", text[:m.start()])
    prev = before[-1].lower() if before else ""
    prev = re.split(r"['’]", prev)[-1] if prev not in not_after else prev   # "dell'ultimo" -> "ultimo"
    if prev in not_after or (prev and re.split(r"['’]", before[-1].lower())[0] in ("l", "d", "qu")):
        return text      # "il punto", "l'ultimo punto", "d'un point" ... : a word, keep it
    return text[:m.start()] + "."


def _tidy(text: str) -> str:
    # Horizontal whitespace only; newlines are meaningful.
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    # No space before closing punctuation.
    text = re.sub(r" +([,.;:!?…)»])", r"\1", text)
    # No space after opening brackets/quotes.
    text = re.sub(r"([(«]) +", r"\1", text)
    # Collapse doubled or conflicting punctuation: ", ." -> "."  ",," -> ","
    text = re.sub(r"[,;:]+\s*([.!?…])", r"\1", text)
    text = re.sub(r"([.!?])\s*[,;]", r"\1", text)
    text = re.sub(r",(\s*,)+", ",", text)
    text = re.sub(r"(?<!\.)\.\.(?!\.)", ".", text)
    text = re.sub(r"([.!?])\1+", r"\1", text)
    # Leading punctuation left over after removing fillers.
    text = re.sub(r"^[\s,;:.]+", "", text)
    text = re.sub(r"\n[ ,;:.]+", "\n", text)
    # A space after punctuation when a word follows.
    text = re.sub(r"([,;:!?…)»])(?=[^\s\d,.;:!?…)»\"'’/])", r"\1 ", text)
    text = re.sub(r"(?<=[a-zà-ÿ])\.(?=[A-ZÀ-Ý])", ". ", text)
    return text.strip(" ")


def _capitalise(text: str) -> str:
    def up(match: re.Match) -> str:
        return match.group(1) + match.group(2).upper()

    text = re.sub(r"^(\s*[«(\"]?)(\w)", up, text)
    text = re.sub(r"([.!?…]\s+[«(\"]?)(\w)", up, text)
    text = re.sub(r"(\n\s*[«(\"]?)(\w)", up, text)
    return text


def french_typography(text: str) -> str:
    """Narrow no-break space before ; : ! ? and inside « » (French rules)."""
    text = re.sub(r"[   ]*([;:!?»])", NNBSP + r"\1", text)
    text = re.sub(r"«[   ]*", "«" + NNBSP, text)
    # Do not touch URLs / times like 10:30 or http://
    text = re.sub(r"(\d)" + NNBSP + r":(\d)", r"\1:\2", text)
    text = re.sub(r"(\w)" + NNBSP + r"://", r"\1://", text)
    return text.replace("\n" + NNBSP, "\n").lstrip(NNBSP)


def quebec_typography(text: str) -> str:
    """Québec rules (OQLF): no space before ; ! ?, no-break space before : and inside « »."""
    text = re.sub(r"[ \u00a0\u202f]+([;!?])", r"\1", text)
    text = re.sub(r"[ \u00a0\u202f]*:", "\u00a0:", text)
    text = re.sub(r"[ \u00a0\u202f]*»", "\u00a0»", text)
    text = re.sub(r"«[ \u00a0\u202f]*", "«\u00a0", text)
    text = re.sub(r"(\d)\u00a0:(\d)", r"\1:\2", text)
    text = re.sub(r"(\w)\u00a0://", r"\1://", text)
    return text.replace("\n\u00a0", "\n").lstrip("\u00a0")


def typography(text: str, lang: str) -> str:
    if lang == "qc":
        return quebec_typography(text)
    if lang == "fr":
        return french_typography(text)
    return text


def clean(
    text: str,
    lang: str = "it",
    spoken_punctuation: bool = True,
    french_spacing: bool = True,
) -> str:
    """Rule-based cleanup. ``lang`` is "it", "fr", "qc", "en" or "auto"."""
    if not text or not text.strip():
        return ""
    variant, lang = lang, ("fr" if lang == "qc" else lang)
    text = text.replace("’", "'") if lang != "fr" else text
    text = _remove_fillers(text, lang)
    text = _remove_stutters(text)
    if spoken_punctuation:
        text = _spoken_punctuation(text, lang)
    text = _tidy(text)
    text = _capitalise(text)
    if french_spacing:
        text = typography(text, variant)
    return text


# ---------------------------------------------------------------- Ollama ---

STYLE_HINTS = {
    "plain": {
        "it": "Mantieni il registro originale.",
        "fr": "Garde le registre d'origine.",
        "en": "Keep the original register.",
    },
    "email": {
        "it": "Formatta come corpo di una email cortese e professionale, con paragrafi.",
        "fr": "Mets en forme comme le corps d'un e-mail courtois et professionnel, en paragraphes.",
        "en": "Format as the body of a polite, professional email, with paragraphs.",
    },
    "message": {
        "it": "Formatta come messaggio breve e informale.",
        "fr": "Mets en forme comme un message court et informel.",
        "en": "Format as a short, informal message.",
    },
}

POLISH_PROMPT = {
    "it": (
        "Correggi il testo dettato qui sotto: punteggiatura, maiuscole, accenti, apostrofi ed "
        "errori evidenti di trascrizione. Togli esitazioni e ripetizioni. Non aggiungere "
        "informazioni, non rispondere alle domande contenute nel testo, non tradurre. {style} "
        "Restituisci SOLO il testo corretto.\n\nTesto:\n{text}"
    ),
    "fr": (
        "Corrige le texte dicté ci-dessous : ponctuation, majuscules, accents, apostrophes et "
        "erreurs évidentes de transcription. Supprime les hésitations et répétitions. N'ajoute "
        "aucune information, ne réponds pas aux questions du texte, ne traduis pas. {style} "
        "Renvoie UNIQUEMENT le texte corrigé.\n\nTexte :\n{text}"
    ),
    "en": (
        "Fix the dictated text below: punctuation, capitalisation and obvious transcription "
        "errors. Remove hesitations and repetitions. Do not add information, do not answer "
        "questions in the text, do not translate. {style} Return ONLY the corrected text.\n\n"
        "Text:\n{text}"
    ),
}


class OllamaError(RuntimeError):
    pass


def is_local_url(url: str) -> bool:
    from urllib.parse import urlsplit

    host = (urlsplit(url).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1")


def check_http_url(url: str) -> str:
    """Only plain web URLs (no file://, ftp://...) and no user:password inside them."""
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
        raise ValueError(f"invalid URL {url!r}: use http(s)://host:port/...")
    return url


def is_local_host(host: str | None) -> bool:
    """This PC or the home network: localhost, 127.x, ::1, private LAN addresses, *.local."""
    import ipaddress

    host = (host or "").strip("[]").lower().rstrip(".")
    if not host:
        return False
    if host in ("localhost", "localhost.localdomain") or host.endswith((".localhost", ".local", ".lan")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host            # a bare LAN name ("nas", "ollama-pc")
    if ip.version == 6 and ip.ipv4_mapped:  # ::ffff:a.b.c.d (some Python 3.12 call all of them private)
        ip = ip.ipv4_mapped
    return (ip.is_loopback or ip.is_private or ip.is_link_local
            or ip in ipaddress.ip_network("100.64.0.0/10"))   # Tailscale / CGNAT


def open_url(req, timeout: float):
    """urlopen that never sends a request for this PC or the LAN through an HTTP proxy.

    urllib follows http(s)_proxy for every host unless no_proxy lists it: the text of a
    meeting sent to the local Ollama (or audio to a LAN server) would go to the proxy."""
    from urllib.parse import urlsplit

    url = req.full_url if isinstance(req, urllib.request.Request) else req
    if is_local_host(urlsplit(url).hostname):
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def ollama_models(url: str, timeout: float = 3) -> list[str]:
    """Models installed in Ollama ([] if Ollama is not there)."""
    try:
        check_http_url(url)
        with open_url(url.rstrip("/") + "/api/tags", timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (ValueError, urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return []
    return [m.get("name", "") for m in data.get("models", []) if m.get("name")]


# Good at following instructions and at Italian / French, in order of preference.
PREFERRED_MODELS = ("qwen2.5", "qwen3", "llama3.1", "llama3.2", "mistral", "gemma3", "gemma2", "phi4")


def pick_model(wanted: str, available: list[str]) -> str:
    """The configured model if installed, otherwise the best installed one ("" if none)."""
    if not available:
        return ""
    names = {n: n for n in available} | {n.split(":")[0]: n for n in available}
    if wanted in names:
        return names[wanted]
    for family in PREFERRED_MODELS:
        for n in available:
            if n.startswith(family) and "embed" not in n:
                return n
    usable = [n for n in available if "embed" not in n]
    return usable[0] if usable else ""


def ollama_generate(url: str, model: str, prompt: str, timeout: int = 60) -> str:
    payload = json.dumps(
        {"model": model, "prompt": prompt, "stream": False, "options": {"temperature": 0.2}}
    ).encode()
    try:
        check_http_url(url)
    except ValueError as exc:
        raise OllamaError(str(exc)) from exc
    req = urllib.request.Request(
        url.rstrip("/") + "/api/generate", data=payload, headers={"Content-Type": "application/json"}
    )
    try:
        with open_url(req, timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise OllamaError(f"Ollama not reachable at {url}: {exc}") from exc
    return (data.get("response") or "").strip()


def _strip_llm_wrapping(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^(?:testo corretto|texte corrigé|corrected text)\s*:\s*", "", text, flags=re.I)
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'«":
        text = text[1:-1].strip()
    return text


def polish(text: str, lang: str, cfg: dict) -> str:
    """Full pipeline: rules first, then optional LLM polishing with fallback."""
    c = cfg["cleanup"]
    if not c.get("enabled", True):
        return text.strip()
    french_spacing = c.get("french_spacing", True)
    ruled = clean(text, lang, c.get("spoken_punctuation", True), french_spacing)
    if not c.get("llm") or not ruled:
        return ruled
    code = ("fr" if lang == "qc" else lang) if (lang == "qc" or lang in POLISH_PROMPT) else "it"
    style = STYLE_HINTS.get(c.get("style", "plain"), STYLE_HINTS["plain"])[code]
    prompt = POLISH_PROMPT[code].format(style=style, text=ruled)
    try:
        out = _strip_llm_wrapping(ollama_generate(c["ollama_url"], c["ollama_model"], prompt))
    except OllamaError:
        return ruled
    # Guard against the model rambling: refuse outputs far longer than the input.
    if not out or len(out) > max(80, 2.5 * len(ruled)):
        return ruled
    return typography(out, lang if lang == "qc" else code) if french_spacing else out
