"""Writes the desktop cleanup results the Android port must match (CleanupParityTest).

    python3 android/tools/make_cleanup_cases.py

Takes every phrase found in the desktop tests (tests/*.py) plus a few extra ones, cleans it with
src/parla/cleanup.py in each language and writes android/app/src/test/resources/cleanup_cases.tsv:
language, spoken punctuation (1/0), French spacing (1/0), input, expected output. Tabs, newlines
and backslashes are escaped as \\t \\n \\\\.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from parla.cleanup import clean  # noqa: E402

EXTRA = [
    "ciao ciao ciao a tutti", "molto molto bene", "nous nous sommes vus", "il il il cane",
    "questo è il punto", "a che punto siamo", "l'ultimo punto", "dell'ultimo punto", "ci vediamo domani punto",
    "c'est le point", "d'un point", "on se voit demain point", "that's the period", "see you tomorrow period",
    "puntini di sospensione e poi", "punto e virgola dopo", "nuovo paragrafo ciao", "aperte virgolette ciao chiuse virgolette",
    "simbolo due punti elenco", "point-virgule après", "points de suspension voilà", "deux-points liste",
    "retour à la ligne bonjour", "nouvelle ligne salut", "new paragraph hello new line world question mark",
    "hello comma world full stop", "ehm, allora, ehm, va bene", "euh, alors, bah, oui", "uhm okay so um yes",
    "  spazi   multipli   qui  ", "ciao.come stai", "Ça va?Oui", "« bonjour »", "Pourquoi ? Voilà : « oui »",
    "l’altro giorno", "aujourd’hui c’est bien", "ÉCOLE école", "Èèè città perché", "10:30 http://x.it",
    "pian piano arriviamo", "là là", "sì sì certo", "no no no", "très très bien", "via via",
    "punto", "virgola", "ehm", "", "   ", "a capo", "vai a capo", "punto a capo", "punto e a capo fine",
    "apri parentesi uno chiudi parentesi due", "ouvre la parenthèse un ferme la parenthèse deux",
    "point final", "point final à la ligne suite", "point à la ligne suite", "Grüße straße",
]


def phrases() -> list[str]:
    found: list[str] = []
    for path in sorted((ROOT / "tests").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                s = node.value
                if 2 <= len(s) <= 300 and " " in s and not s.startswith(("http", "/", "[")) and "\x00" not in s:
                    found.append(s)
    return list(dict.fromkeys(found + EXTRA))


def esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def main() -> None:
    rows = []
    for text in phrases():
        for lang in ("it", "fr", "qc", "en", "auto"):
            for spoken, spacing in ((True, True), (False, True), (True, False)):
                if (spoken, spacing) != (True, True) and lang not in ("it", "fr"):
                    continue
                out = clean(text, lang, spoken, spacing)
                rows.append("\t".join([lang, str(int(spoken)), str(int(spacing)), esc(text), esc(out)]))
    dest = ROOT / "android/app/src/test/resources/cleanup_cases.tsv"
    dest.write_text("\n".join(rows) + "\n", "utf-8")
    print(f"{len(rows)} cases -> {dest.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
