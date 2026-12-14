"""Personal vocabulary: names and terms to recognise, plus automatic fixes.

File: ~/.config/parla/vocabolario.txt (created on first use), plain text:

    # comment
    Montréal                <- a word or name Whisper should expect
    Kubernetes
    parla piano => Parlà    <- whatever is heard on the left becomes the right

Words feed Whisper's prompt and hotwords; fixes run after the transcription.
Everything stays on this computer.
"""

from __future__ import annotations

import re
from pathlib import Path

from .config import config_dir

TEMPLATE = """# Parlà — vocabolario personale / vocabulaire personnel
#
# 🇮🇹 Una parola o un nome per riga: Parlà li riconoscerà meglio.
#     "sbagliato => corretto" corregge automaticamente il testo dettato.
# 🇫🇷 Un mot ou un nom par ligne : Parlà les reconnaîtra mieux.
#     « faux => correct » corrige automatiquement le texte dicté.
#
# Esempi / Exemples (togli il # per attivarli / enlève le # pour les activer):
# Vancouver
# Okta
# Jamf
# parla piano => Parlà
"""

# Up to 0.14.1 the new file listed "Parlà" as an active word: Whisper then wrote "Parlà"
# instead of the very common verb "parla". Such an untouched file is replaced.
OLD_TEMPLATE = TEMPLATE.rstrip("\n") + "\n\nParlà\n"


def vocab_path() -> Path:
    return config_dir() / "vocabolario.txt"


def ensure_file() -> Path:
    path = vocab_path()
    try:
        if path.exists() and path.read_text("utf-8") == OLD_TEMPLATE:
            path.write_text(TEMPLATE, "utf-8")
    except OSError:
        pass
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(TEMPLATE, "utf-8")
    return path


def parse(text: str) -> tuple[list[str], list[tuple[str, str]]]:
    words: list[str] = []
    fixes: list[tuple[str, str]] = []
    for raw in text.splitlines():
        # "#" starts a comment at the line start or after a space, not inside a word ("C#")
        line = re.split(r"(?:^|\s)#", raw, maxsplit=1)[0].strip()
        if not line:
            continue
        if "=>" in line:
            wrong, right = (part.strip() for part in line.split("=>", 1))
            if wrong and right:
                fixes.append((wrong, right))
                words.append(right)
        else:
            words.append(line)
    return list(dict.fromkeys(words)), fixes


class Vocabulary:
    """Reloads the file automatically when it changes."""

    def __init__(self, path: Path | None = None):
        self.path = path or vocab_path()
        self._mtime = None
        self.words: list[str] = []
        self.fixes: list[tuple[str, str]] = []

    def refresh(self) -> None:
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            self.words, self.fixes, self._mtime = [], [], None
            return
        if mtime != self._mtime:
            self.words, self.fixes = parse(self.path.read_text("utf-8"))
            self._mtime = mtime

    def as_prompt(self, extra: str = "") -> str:
        self.refresh()
        items = [w.strip() for w in extra.split(",") if w.strip()] + self.words
        return ", ".join(dict.fromkeys(items))

    def apply(self, text: str) -> str:
        self.refresh()
        for wrong, right in self.fixes:
            text = re.sub(r"(?i)(?<!\w)" + re.escape(wrong) + r"(?!\w)", lambda _m, r=right: r, text)
        return text
