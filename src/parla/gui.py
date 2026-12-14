"""Parlà window: dark, minimal, labels in the chosen language.

Theme from the app icon: black with a grey gradient, white and grey
buttons, cyan accents, the title "PARLÀ" in the logo's white tube letters,
a three-line grey frame,
a thin flag under each language button, a small icon under each precision
button (car, scales, lightning), the percentage while a model is
downloaded or loaded, and a recording light next to each main button.
The window writes its position to the runtime folder so the sound-wave
overlay can appear just below it (and not between two screens).
Everything is drawn on one canvas so the faint brand logo shows through
behind the texts. The window talks
to the background service through its socket and starts it if needed.
Actions run in worker threads; Tk is only touched from the main thread.
"""

from __future__ import annotations

import hashlib
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

from . import APP_NAME, __version__, config, face
from .daemon import log_path, send, spawn_background
from .vocab import ensure_file as ensure_vocab_file

DATA = Path(__file__).resolve().parent / "data"

LABELS = {
    "subtitle": {"it": "Dalla voce al testo, anche nelle riunioni", "fr": "De la voix au texte, même en réunion",
                 "en": "From voice to text, in meetings too"},
    "starting": {"it": "Avvio del servizio…", "fr": "Démarrage du service…", "en": "Starting the service…"},
    "offline": {"it": "Servizio non attivo — premi Diagnosi", "fr": "Service arrêté — clique sur Diagnostic",
                "en": "Service not running — click Diagnostics"},
    "idle": {"it": "Pronto", "fr": "Prêt", "en": "Ready"},
    "recording": {"it": "In ascolto…", "fr": "À l'écoute…", "en": "Listening…"},
    "transcribing": {"it": "Trascrizione…", "fr": "Transcription…", "en": "Transcribing…"},
    "meeting": {"it": "Meeting in registrazione", "fr": "Réunion en cours d'enregistrement",
                "en": "Recording meeting"},
    "summarising": {"it": "Preparazione del riassunto…", "fr": "Préparation du résumé…",
                    "en": "Writing the summary…"},
    "language": {"it": "LINGUA", "fr": "LANGUE", "en": "LANGUAGE"},
    "precision": {"it": "PRECISIONE", "fr": "PRÉCISION", "en": "ACCURACY"},
    "fast": {"it": "Veloce", "fr": "Rapide", "en": "Fast"},
    "balanced": {"it": "Bilanciata", "fr": "Équilibrée", "en": "Balanced"},
    "max": {"it": "Massima", "fr": "Maximale", "en": "Maximum"},
    "tip_precision": {
        "it": "Veloce = modello small (rapido). Bilanciata = medium. Massima = large-v3-turbo (più preciso, più lento sul processore).\nIl modello si scarica una volta sola, poi funziona offline.",
        "fr": "Rapide = modèle small. Équilibrée = medium. Maximale = large-v3-turbo (plus précis, plus lent sur le processeur).\nLe modèle se télécharge une seule fois, puis tout marche hors ligne.",
        "en": "Fast = small model. Balanced = medium. Maximum = large-v3-turbo (more accurate, slower on CPU).\nDownloaded once, then works offline."},
    "vocab": {"it": "Vocabolario", "fr": "Vocabulaire", "en": "Vocabulary"},
    "tip_vocab": {
        "it": "Nomi e termini che usi spesso (uno per riga) e correzioni automatiche \"sbagliato => corretto\".\nSi applica subito, senza riavviare.",
        "fr": "Noms et termes que tu utilises souvent (un par ligne) et corrections automatiques « faux => correct ».\nEffet immédiat, sans redémarrer.",
        "en": "Names and terms you use often (one per line) and automatic fixes \"wrong => right\".\nApplied immediately."},
    "help_btn": {"it": "Come funziona?", "fr": "Comment ça marche ?", "qc": "Comment ça marche ?",
                 "en": "How does it work?"},
    "model_wait": {"it": "Attendi: sto ancora preparando il modello", "fr": "Patiente : je prépare encore le modèle",
                   "en": "Please wait: the model is still being prepared"},
    "coffee": {"it": "Offrimi un caffè ristretto · PayPal", "fr": "Offre-moi un café serré · PayPal",
               "en": "Buy me a ristretto · PayPal"},
    "tip_coffee": {"it": "Ti piace Parlà? Offrimi un caffè con PayPal: aiuta a mantenerlo gratuito e open source.",
                   "fr": "Parlà te plaît ? Offre-moi un café avec PayPal : ça aide à le garder gratuit et open source.",
                   "en": "Like Parlà? Buy me a coffee via PayPal: it helps keep it free and open source."},
    "tip_led": {"it": "Spia: rossa lampeggiante = sto registrando, arancione = sto elaborando, grigia = fermo.",
                "fr": "Voyant : rouge clignotant = j'enregistre, orange = je traite, gris = à l'arrêt.",
                "en": "Light: blinking red = recording, orange = processing, grey = idle."},
    "dictate": {"it": "Detta", "fr": "Dicter", "en": "Dictate"},
    "stop_dictate": {"it": "Ferma e copia", "fr": "Arrêter et copier", "en": "Stop and copy"},
    "meeting_start": {"it": "Registra riunione", "fr": "Enregistrer la réunion", "en": "Record meeting"},
    "meeting_stop": {"it": "Termina e salva note", "fr": "Terminer et enregistrer les notes",
                     "en": "Stop and save notes"},
    # Tooltips (shown after 2 s on hover)
    "tip_dictate": {
        "it": "Premi, parla, premi di nuovo: il testo trascritto viene copiato negli appunti.\nPoi incollalo dove vuoi con Ctrl+V.",
        "fr": "Clique, parle, clique à nouveau : le texte transcrit est copié dans le presse-papiers.\nColle-le ensuite où tu veux avec Ctrl+V.",
        "en": "Click, speak, click again: the transcript is copied to the clipboard.\nThen paste it anywhere with Ctrl+V."},
    "tip_meeting": {
        "it": "Registra un'intera riunione (microfono + audio della call: Meet, Zoom, Teams).\nAlla fine salva le note con data, ora, trascrizione divisa tra Io e Altri, riassunto, decisioni e azioni.",
        "fr": "Enregistre toute une réunion (micro + son de l'appel : Meet, Zoom, Teams).\nÀ la fin, enregistre les notes avec date, heure, transcription séparée entre Moi et Autres, résumé, décisions et actions.",
        "en": "Records a whole meeting (microphone + call audio: Meet, Zoom, Teams).\nAt the end it saves notes with date, time, transcript split between Me and Others, summary, decisions and actions."},
    "tip_lang": {"it": "Lingua in cui parli. Cambia anche la lingua della finestra.\nQuébec: francese con vocabolario e punteggiatura del Québec.",
                 "fr": "Langue dans laquelle tu parles. Change aussi la langue de la fenêtre.\nQuébec : français avec vocabulaire et ponctuation du Québec.",
                 "en": "The language you speak. Also changes the window language."},
    "tip_copy": {"it": "Copia l'ultimo testo dettato negli appunti.",
                 "fr": "Copie le dernier texte dicté dans le presse-papiers.",
                 "en": "Copy the last dictated text to the clipboard."},
    "tip_copy_notes": {"it": "Copia le note dell'ultima riunione, pronte da incollare in ChatGPT, Claude o altre AI.",
                       "fr": "Copie les notes de la dernière réunion, prêtes à coller dans ChatGPT, Claude ou une autre IA.",
                       "en": "Copy the last meeting notes, ready to paste into ChatGPT, Claude or another AI."},
    "tip_notes": {"it": "Apre la cartella con tutte le note (Markdown + JSON, nominate per data e ora).",
                  "fr": "Ouvre le dossier de toutes les notes (Markdown + JSON, nommées par date et heure).",
                  "en": "Open the folder with all notes (Markdown + JSON, named by date and time)."},
    "tip_settings": {"it": "Apre il file di configurazione (motore vocale, cartella note…).",
                     "fr": "Ouvre le fichier de configuration (moteur vocal, dossier des notes…).",
                     "en": "Open the settings file (speech engine, notes folder…)."},
    "tip_doctor": {"it": "Controlla microfono, permessi, motore vocale e servizio, e dice cosa sistemare.",
                   "fr": "Vérifie micro, permissions, moteur vocal et service, et indique quoi corriger.",
                   "en": "Checks microphone, permissions, speech engine and service, and tells you what to fix."},
    "tip_help": {"it": "Guida rapida nella lingua scelta.", "fr": "Guide rapide dans la langue choisie.",
                 "en": "Quick guide in Italian and French."},
    "tip_log": {"it": "Apre il registro tecnico del servizio (utile per segnalare un problema).",
                "fr": "Ouvre le journal technique du service (utile pour signaler un problème).",
                "en": "Open the service's technical log (useful to report a problem)."},
    "button_hint": {"it": "Pulsante: clicca Detta, parla, poi clicca Ferma e copia → incolla con Ctrl+V.",
                    "fr": "Bouton : clique sur Dicter, parle, puis sur Arrêter et copier → colle avec Ctrl+V.",
                    "en": "Button: click Dictate, speak, then Stop and copy → paste with Ctrl+V."},
    "last": {"it": "ULTIMO TESTO", "fr": "DERNIER TEXTE", "en": "LAST TEXT"},
    "box_live": {"it": "RIUNIONE IN CORSO", "fr": "RÉUNION EN COURS", "en": "MEETING IN PROGRESS"},
    "box_meeting": {"it": "ULTIMA RIUNIONE", "fr": "DERNIÈRE RÉUNION", "en": "LAST MEETING"},
    "live_wait": {"it": "In ascolto… le frasi compaiono qui ogni 30 secondi circa.",
                  "fr": "À l'écoute… les phrases s'affichent ici toutes les 30 secondes environ.",
                  "en": "Listening… sentences appear here about every 30 seconds."},
    "summarising_box": {"it": "Sto preparando il riassunto…", "fr": "Je prépare le résumé…",
                        "en": "Preparing the summary…"},
    "open_notes_file": {"it": "Apri note", "fr": "Ouvrir les notes", "en": "Open notes"},
    "copy": {"it": "Copia", "fr": "Copier", "en": "Copy"},
    "copy_notes": {"it": "Copia ultima nota per AI", "fr": "Copier la dernière note pour l'IA",
                   "en": "Copy last notes for AI"},
    "copied_notes": {"it": "Nota copiata: {name}", "fr": "Note copiée : {name}", "en": "Notes copied: {name}"},
    "no_notes": {"it": "Nessuna nota ancora", "fr": "Aucune note pour l'instant", "en": "No notes yet"},
    "notes": {"it": "Cartella note", "fr": "Dossier des notes", "en": "Notes folder"},
    "settings": {"it": "Impostazioni", "fr": "Réglages", "en": "Settings"},
    "doctor": {"it": "Diagnosi", "fr": "Diagnostic", "en": "Diagnostics"},
    "log": {"it": "Log", "fr": "Journal", "en": "Log"},
    "updates": {"it": "Aggiornamenti", "fr": "Mises à jour", "en": "Updates"},
    "tip_updates": {"it": "Controlla su GitHub se c'è una versione nuova (solo quando premi, nessun dato inviato).",
                    "fr": "Vérifie sur GitHub s'il y a une nouvelle version (seulement quand tu cliques, aucune donnée envoyée).",
                    "en": "Check GitHub for a newer version (only when you click, no data sent)."},
    "upd_checking": {"it": "Controllo…", "fr": "Vérification…", "en": "Checking…"},
    "upd_none": {"it": "Hai già l'ultima versione ({v})", "fr": "Tu as déjà la dernière version ({v})",
                 "en": "You have the latest version ({v})"},
    "upd_new": {"it": "Nuova versione {v}: apro la pagina per scaricarla", "fr": "Nouvelle version {v} : j'ouvre la page de téléchargement",
                "en": "New version {v}: opening the download page"},
    "upd_norepo": {"it": "Il repository GitHub non è ancora pubblicato", "fr": "Le dépôt GitHub n'est pas encore publié",
                   "en": "The GitHub repository is not published yet"},
    "upd_error": {"it": "Controllo non riuscito: {e}", "fr": "Vérification impossible : {e}",
                  "en": "Could not check: {e}"},
    "engine": {"it": "Motore vocale", "fr": "Moteur vocal", "en": "Speech engine"},
    "powered": {"it": "Powered by ARTURO Project", "fr": "Powered by ARTURO Project",
                "en": "Powered by ARTURO Project"},
    "credits": {"it": "Crediti", "fr": "Crédits", "en": "Credits"},
    "close": {"it": "Chiudi", "fr": "Fermer", "en": "Close"},
    "credits_tagline": {"it": "Dettatura vocale e note dei meeting per Linux. Tutto gira sul tuo computer.",
                        "fr": "Dictée vocale et notes de réunion pour Linux. Tout tourne sur ton ordinateur.",
                        "en": "Voice dictation and meeting notes for Linux. Everything runs on your computer."},
    "credits_by": {"it": "Ideata e realizzata da Giorgio Bella",
                   "fr": "Conçue et réalisée par Giorgio Bella",
                   "en": "Designed and built by Giorgio Bella"},
    "credits_copyright": {"it": "© 2026 ARTURO Project.", "fr": "© 2026 ARTURO Project.", "en": "© 2026 ARTURO Project."},
    "credits_powered": {"it": "Powered by ARTURO Project — L'intelligenza del futuro.",
                        "fr": "Powered by ARTURO Project — L'intelligenza del futuro.",
                        "en": "Powered by ARTURO Project — L'intelligenza del futuro."},
    "credits_privacy_h": {"it": "Privacy", "fr": "Confidentialité", "en": "Privacy"},
    "credits_privacy": {
        "it": "Nessuna telemetria e nessun account. Audio, testi e note restano sul tuo computer; "
              "internet serve solo per scaricare il motore vocale e i modelli.",
        "fr": "Aucune télémétrie, aucun compte. L'audio, les textes et les notes restent sur ton ordinateur ; "
              "internet sert seulement à télécharger le moteur vocal et les modèles.",
        "en": "No telemetry, no account. Audio, text and notes stay on your computer; "
              "the internet is only used to download the speech engine and models."},
    "credits_license_h": {"it": "Licenza", "fr": "Licence", "en": "License"},
    "credits_license": {
        "it": "Codice: licenza MIT, libero e open source. Logo e grafica ARTURO: proprietà personale di "
              "ARTURO Project, tutti i diritti riservati; non si possono copiare, riusare né cedere.",
        "fr": "Code : licence MIT, libre et open source. Logo et visuel ARTURO : propriété personnelle de "
              "ARTURO Project, tous droits réservés ; ils ne peuvent être ni copiés, ni réutilisés, ni cédés.",
        "en": "Code: MIT license, free and open source. ARTURO logo and artwork: personal property of "
              "ARTURO Project, all rights reserved; they may not be copied, reused or transferred."},
    "credits_thanks_h": {"it": "Componenti open source", "fr": "Composants open source",
                         "en": "Open-source components"},
    "credits_system_h": {"it": "Sistema", "fr": "Système", "en": "System"},
    "licenses_btn": {"it": "Licenze", "fr": "Licences", "en": "Licenses"},
    "copy_info": {"it": "Copia info", "fr": "Copier les infos", "en": "Copy info"},
    "copied_info": {"it": "Info copiate: incollale nella segnalazione del problema.",
                    "fr": "Infos copiées : colle-les dans ton signalement.",
                    "en": "Info copied: paste it into your bug report."},
}

# Open-source components shown in the credits: (name, licence)
COMPONENTS = (
    ("faster-whisper", "MIT"), ("CTranslate2", "MIT"), ("OpenAI Whisper models", "MIT"),
    ("PyAV / FFmpeg", "BSD / LGPL"), ("ONNX Runtime (Silero VAD)", "MIT"), ("Hugging Face Hub", "Apache-2.0"),
    ("Python & Tk", "PSF / BSD"), ("Montserrat font", "SIL OFL 1.1"),
)
DOC_DIR = Path("/usr/share/doc/parla")

C = {   # colours of the app icon (tools/make_brand.py draws the background and the logo)
    "bg": "#161618", "panel": "#1c1c1f", "line": "#3a3a40", "ink": "#f4f4f5", "muted": "#a1a1aa",
    "rec": "#ff4d5e", "btn": "#232327", "btn_hover": "#303036", "primary": "#f4f4f5", "primary_ink": "#0b0b0c",
    "accent": "#46ebff", "gold": "#ffc94d",
    "arturo": "#e0b04a",   # golden brain of the ARTURO Project badge
}
FR_FLAG = ("#0055a4", "#ffffff", "#ef4135")
IT_FLAG = ("#009246", "#ffffff", "#ce2b37")
QC_BLUE = "#003da5"
# Window frame: three lines like a flag, outer to inner, in the app's own accents
FRAME = ("#5a5a62", "#2e2e33", "#46ebff")      # light grey, dark grey, cyan line inside (the wave)
STRIPE_PX = 3
# Mini flag under each language button: (colour, share of the width)
MINI_FLAGS = {
    "it": ((IT_FLAG[0], 1 / 3), (IT_FLAG[1], 1 / 3), (IT_FLAG[2], 1 / 3)),
    "fr": ((FR_FLAG[0], 1 / 3), (FR_FLAG[1], 1 / 3), (FR_FLAG[2], 1 / 3)),
    "qc": ((QC_BLUE, 0.45), ("#ffffff", 0.10), (QC_BLUE, 0.45)),   # fleurdelisé: blue, white cross
}
# Icons under the precision buttons, in a 32x24 px box: (kind, points, smooth).
# kind: line | fill (polygon) | fillsmooth (rounded polygon) | dot (filled circle, radius) | eye (hole)
#       hole (polygon cut out in the background colour) | holedot (circle cut out, radius)
PREC_ICONS = {
    "fast": [   # car, side view
        ("fill", [(1, 18), (1, 14.5), (3, 12.5), (9, 11.2), (12.5, 6.5), (14, 5.8), (22, 5.8),
                        (23.5, 6.5), (26.5, 10.8), (30, 12), (31, 14), (31, 18)], False),
        ("hole", [(14.4, 7.6), (18.6, 7.6), (18.6, 10.9), (11.3, 10.9)], False),        # windows
        ("hole", [(20.2, 7.6), (22, 7.6), (24.6, 10.9), (20.2, 10.9)], False),
        ("holedot", [(8.5, 18.5)], 4.6), ("dot", [(8.5, 18.5)], 3.4), ("eye", [(8.5, 18.5)], 0),   # wheels
        ("holedot", [(24, 18.5)], 4.6), ("dot", [(24, 18.5)], 3.4), ("eye", [(24, 18.5)], 0),
    ],
    "balanced": [   # scales
        ("line", [(10, 23), (22, 23)], False),
        ("line", [(16, 23), (16, 3)], False),
        ("line", [(5, 5), (27, 5)], False),
        ("line", [(5, 5), (2, 14)], False), ("line", [(5, 5), (8, 14)], False),
        ("line", [(27, 5), (24, 14)], False), ("line", [(27, 5), (30, 14)], False),
        ("line", [(1, 14), (3, 17), (7, 17), (9, 14), (1, 14)], False),
        ("line", [(23, 14), (25, 17), (29, 17), (31, 14), (23, 14)], False),
    ],
    "max": [   # lightning bolt
        ("fill", [(19, 0), (8, 13), (15, 13), (12, 24), (24, 9), (17, 9), (21, 0)], False),
    ],
}
LANGUAGES = (("it", "Italiano"), ("fr", "Français"), ("qc", "Québec"))
PRECISION = (("small", "fast"), ("medium", "balanced"), ("large-v3-turbo", "max"))
LED = {"off": "#3f3f46", "rec": "#ff3b30", "rec_dim": "#5c1714", "busy": "#f5a524"}
DONATE_URL = "https://paypal.me/ArturoDelFuturo"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# sha256 of old "buy me a coffee" links that may still be saved in a config.toml; they are
# replaced by DONATE_URL. Kept as hashes so no personal handle appears in the code.
OLD_DONATE_HASHES = {"31d375d81f95ab55c4c54d9a3d47915ae1f44d2a6d0f5fa3369ae37a62c3f1f8"}
W = 500          # content width in px
PAD = 26         # inner margin


def window_file() -> Path:
    """Where the window position is written for the overlay."""
    return config.runtime_dir() / "window.pos"


def L(label_id: str, ui: str, /, **kw) -> str:
    table = LABELS[label_id]
    text = table.get(ui) or table.get("fr" if ui == "qc" else ui) or table["en"]
    return text.format(**kw) if kw else text


def open_path(path: Path | str) -> None:
    from .platforms import current
    current().open_path(path)


def pick_font(tkfont, root, candidates: list[str], fallback: str) -> str:
    try:
        available = set(tkfont.families(root))
    except Exception:
        return fallback
    for name in candidates:
        if name in available:
            return name
    return fallback


HELP = {
    "it": ("Come funziona", """1. Dettare
   Premi Detta, parla, poi premi Ferma e copia.
   Il testo, già ripulito e con la punteggiatura, è negli appunti:
   incollalo dove vuoi con Ctrl+V (nei terminali Ctrl+Maiusc+V).

2. Punteggiatura a voce
   "virgola", "punto interrogativo", "punto esclamativo", "vai a capo",
   "nuovo paragrafo", "apri/chiudi parentesi". "punto" alla fine della frase.

3. Registrare una riunione
   Premi "Registra riunione" quando la riunione comincia (dopo essere entrato nella call)
   e "Termina e salva note" quando finisce. Le note (data, ora, trascrizione, riassunto,
   decisioni, azioni) vanno in Documenti/Parla, in Markdown e JSON.
   "Copia ultima nota per AI" le mette negli appunti, pronte per ChatGPT o Claude.

4. Lingua e precisione
   Scegli Italiano, Français o Québec. Precisione: Veloce, Bilanciata o Massima
   (più precisa ma più lenta). Ogni modello si scarica una volta, poi tutto è offline.

5. Vocabolario
   Aggiungi nomi e termini che usi spesso, uno per riga, e correzioni automatiche
   come "parla piano => Parlà". Vale subito.

6. Spie
   Rossa lampeggiante = registra, arancione = elabora, grigia = ferma.
   La faccina accanto alla spia ti dice come arriva la voce: occhi chiusi = silenzio,
   sopracciglia alzate = troppo piano (avvicinati), sorriso = chiara, occhi sgranati =
   troppo forte. Se resta perplessa dopo la trascrizione, ricontrolla il testo.
   Il rumore di fondo viene ridotto automaticamente prima della trascrizione.

7. Problemi?  Premi Diagnosi.
"""),
    "fr": ("Comment ça marche", """1. Dicter
   Cliquez sur Dicter, parlez, puis sur Arrêter et copier.
   Le texte, nettoyé et ponctué, est dans le presse-papiers :
   collez-le où vous voulez avec Ctrl+V (dans un terminal Ctrl+Maj+V).

2. Ponctuation à la voix
   « virgule », « point d'interrogation », « point d'exclamation », « à la ligne »,
   « nouveau paragraphe », « ouvrez/fermez la parenthèse ». « point » en fin de phrase.

3. Enregistrer une réunion
   Cliquez sur « Enregistrer la réunion » quand la réunion commence (une fois dans l'appel)
   et sur « Terminer et enregistrer les notes » à la fin. Les notes (date, heure,
   transcription, résumé, décisions, actions) sont dans Documents/Parla, en Markdown et JSON.
   « Copier la dernière note pour l'IA » les met dans le presse-papiers.

4. Langue et précision
   Choisissez Italiano, Français ou Québec. Précision : Rapide, Équilibrée ou Maximale
   (plus précise mais plus lente). Chaque modèle se télécharge une fois, puis tout
   fonctionne hors ligne.

5. Vocabulaire
   Ajoutez les noms et termes que vous utilisez souvent, un par ligne, et des corrections
   automatiques comme « parla piano => Parlà ». Effet immédiat.

6. Voyants
   Rouge clignotant = enregistrement, orange = traitement, gris = à l'arrêt.
   Le petit visage à côté du voyant montre comment arrive la voix : yeux fermés = silence,
   sourcils levés = trop faible (rapprochez-vous), sourire = claire, yeux écarquillés =
   trop fort. S'il reste perplexe après la transcription, relisez le texte.
   Le bruit de fond est réduit automatiquement avant la transcription.

7. Un problème ?  Cliquez sur Diagnostic.
"""),
    "qc": ("Comment ça marche", """1. Dicter
   Clique sur Dicter, parle, pis clique sur Arrêter et copier.
   Ton texte, ponctué pis nettoyé, est dans le presse-papiers :
   colle-le avec Ctrl+V dans ton courriel ou ton clavardage.

2. Ponctuation à la voix
   « virgule », « point d'interrogation », « point d'exclamation », « à la ligne »,
   « nouveau paragraphe ». Ponctuation à la québécoise : pas d'espace avant ? et !

3. Enregistrer une réunion
   Clique sur « Enregistrer la réunion » quand la rencontre commence (une fois dans
   l'appel Teams ou Zoom) pis sur « Terminer et enregistrer les notes » à la fin.
   Les notes (date, heure, transcription, résumé, décisions, actions) sont dans
   Documents/Parla. « Copier la dernière note pour l'IA » les met dans le presse-papiers.

4. Langue pis précision
   Choisis Québec : Parlà s'attend à ton accent pis à tes mots (courriel, fin de semaine,
   magasiner…). Précision : Rapide, Équilibrée ou Maximale (plus précise, plus lente).
   Chaque modèle se télécharge une fois, après ça marche sans Internet.

5. Vocabulaire
   Ajoute tes noms pis tes termes, un par ligne, pis des corrections automatiques
   comme « parla piano => Parlà ». Ça marche tout de suite.

6. Voyants
   Rouge qui clignote = ça enregistre, orange = ça travaille, gris = arrêté.
   Le p'tit bonhomme à côté du voyant te dit comment ta voix arrive : yeux fermés = rien,
   sourcils levés = trop faible (approche-toi), sourire = parfait, gros yeux = trop fort.
   S'il a l'air perplexe après, relis ton texte.
   Le bruit ambiant est réduit automatiquement.

7. Un pépin ?  Clique sur Diagnostic.
"""),
}



# The engine/error line has room for two lines above "LINGUA": longer messages
# (full details are in the log and in "parla doctor") are cut so they never overlap.
SHORT_LINE_MAX = 110


def short_line(text: str, limit: int = SHORT_LINE_MAX) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"

class App:
    def __init__(self):
        import tkinter as tk
        from tkinter import font as tkfont

        self.tk = tk
        self.tkfont = tkfont
        try:
            self.cfg = config.load()
        except Exception:
            self.cfg = config.defaults()
        self.results: queue.Queue = queue.Queue()
        self.status: dict | None = None
        self.busy = False
        self.flash = ""
        self.blink = False
        self.led_state = {"dictate": "off", "meeting": "off"}
        self.box_file = ""   # notes file of the meeting shown in the box ("" = a dictation)

        root = self.root = tk.Tk(className="parla")
        root.title(APP_NAME)
        root.configure(bg=C["bg"])
        root.resizable(False, False)
        icon = Path("/usr/share/icons/hicolor/128x128/apps/parla.png")
        if not icon.exists():
            icon = DATA / "parla-128.png"
        if icon.exists():
            self._icon = tk.PhotoImage(file=str(icon))
            root.iconphoto(True, self._icon)  # taskbar only, not inside the window

        sans = pick_font(tkfont, root, ["Inter", "Cantarell", "Noto Sans", "DejaVu Sans"], "Sans")
        brand = pick_font(tkfont, root, ["Montserrat", "Montserrat Bold"], sans)
        self.f_title = tkfont.Font(root, family=brand, size=30, weight="bold")
        self.f_body = (sans, 10)
        self.f_small = (sans, 9)
        self.f_caps = (brand, 8, "bold")
        self.f_status = (sans, 12, "bold")
        self.f_btn = (sans, 11, "bold")

        # One frame of three lines around the whole window ---------------------
        holder = root
        for colour in FRAME:
            band = tk.Frame(holder, bg=colour)
            band.pack(padx=0 if holder is root else STRIPE_PX, pady=0 if holder is root else STRIPE_PX)
            holder = band
        inner = tk.Frame(holder, bg=C["bg"])
        inner.pack(padx=STRIPE_PX, pady=STRIPE_PX)

        dy = 22          # room for the precision icons
        cw, ch = W + 2 * PAD, 676 + dy
        cv = self.cv = tk.Canvas(inner, width=cw, height=ch, bg=C["bg"], highlightthickness=0, bd=0)
        cv.pack()

        # Background: plain icon gradient (pre-drawn, same size as the canvas)
        background = DATA / "sfondo.png"
        if background.exists():
            try:
                self._background = tk.PhotoImage(file=str(background))
                cv.create_image(0, 0, image=self._background, anchor="nw")
            except tk.TclError:
                pass

        x0 = PAD
        # Header: spaced brand title, subtitle, app logo on the right ----------
        self._draw_title(x0, 20)
        self.subtitle = cv.create_text(x0 + 2, 66, anchor="nw", font=self.f_small, fill=C["accent"])  # logo turquoise
        logo_file = DATA / "parla-128.png"
        if logo_file.exists():
            try:
                self._logo = tk.PhotoImage(file=str(logo_file)).subsample(2)  # 64 px
                cv.create_image(x0 + W, 18, image=self._logo, anchor="ne")
            except tk.TclError:
                pass

        self.status_item = cv.create_text(x0, 100, anchor="nw", font=self.f_status, fill=C["ink"])
        self.engine_item = cv.create_text(x0, 124, anchor="nw", font=self.f_small, fill=C["muted"], width=W - 60)
        # Percentage while a model is downloaded or loaded (hidden otherwise)
        self.pct_item = cv.create_text(x0 + W, 104, anchor="ne", font=(brand, 22, "bold"), fill=C["accent"],
                                       state="hidden")

        # Language: three buttons, each with its mini flag underneath ------------
        self.lang_title = cv.create_text(x0, 162, anchor="nw", font=self.f_caps, fill=C["muted"])
        lang = self.cfg["general"]["language"]
        self.lang_var = tk.StringVar(value=lang)
        self.lang_buttons = {}
        gap = 10
        bw = (W - 2 * gap) // 3
        for i, (code, label) in enumerate(LANGUAGES):
            x = x0 + i * (bw + gap)
            b = tk.Label(cv, text=label, font=self.f_body, cursor="hand2", bg=C["btn"], fg=C["muted"],
                         highlightthickness=1, highlightbackground=C["line"])
            cv.create_window(x, 180, window=b, anchor="nw", width=bw, height=32)
            fx = x
            for colour, share in MINI_FLAGS[code]:
                w = round(bw * share)
                cv.create_rectangle(fx, 215, min(fx + w, x + bw), 219, fill=colour, width=0)
                fx += w
            b.bind("<Button-1>", lambda _e, c=code: self.choose_language(c))
            self.lang_buttons[code] = b
            self._tip(b, "lang")

        # Precision: three models -------------------------------------------------
        self.prec_title = cv.create_text(x0, 230, anchor="nw", font=self.f_caps, fill=C["muted"])
        self.prec_buttons = {}
        self.prec_icons = {}
        for i, (model, key) in enumerate(PRECISION):
            x = x0 + i * (bw + gap)
            b = tk.Label(cv, font=self.f_body, cursor="hand2", bg=C["btn"], fg=C["muted"],
                         highlightthickness=1, highlightbackground=C["line"])
            cv.create_window(x, 248, window=b, anchor="nw", width=bw, height=30)
            b.bind("<Button-1>", lambda _e, m=model: self.choose_model(m))
            self.prec_buttons[model] = (b, key)
            self.prec_icons[model] = self._draw_icon(PREC_ICONS[key], x + bw // 2, 284)
            self._tip(b, "precision")
        self.model = self.cfg["stt"].get("model", "small")

        # Main buttons, each with a recording light on its left ------------------
        # and, next to the light, the little face that shows how your voice arrives
        led_r, led_gap, gap2 = 6, 5, 18
        face_r, face_gap = 10, 7
        side = 2 * led_r + led_gap + 2 * face_r + face_gap
        mbw = (W - gap2 - 2 * side) // 2
        self.leds = {}
        self.faces = {}
        x = x0
        # Meeting is the main button (bigger, on the left); dictation sits next to it.
        meet_w = int((2 * mbw) * 0.58)
        widths = {"meeting": meet_w, "dictate": 2 * mbw - meet_w}
        for key in ("meeting", "dictate"):
            cy = 310 + dy + 23
            led = cv.create_oval(x, cy - led_r, x + 2 * led_r, cy + led_r, fill=LED["off"], outline="")
            self.leds[key] = led
            self.faces[key] = (x + 2 * led_r + led_gap + face_r, cy, face_r, "")
            bx = x + side
            if key == "dictate":
                self.dict_btn = self._button(cv, command=lambda: self.run("toggle", "clipboard"))
                btn = self.dict_btn
            else:
                self.meet_btn = self._button(cv, primary=True, command=lambda: self.run("meeting-toggle", ""))
                btn = self.meet_btn
            cv.create_window(bx, 310 + dy, window=btn, anchor="nw", width=widths[key], height=46)
            x = bx + widths[key] + gap2

        self.hint_item = cv.create_text(x0, 368 + dy, anchor="nw", font=self.f_small, fill=C["muted"], width=W)

        self.last_title = cv.create_text(x0, 414 + dy, anchor="nw", font=self.f_caps, fill=C["muted"])
        self.text = tk.Text(cv, height=5, wrap="word", relief="flat", bg=C["panel"], fg=C["ink"],
                            insertbackground=C["ink"], font=(sans, 11), padx=10, pady=8,
                            highlightthickness=1, highlightbackground=C["line"])
        cv.create_window(x0, 432 + dy, window=self.text, anchor="nw", width=W, height=100)
        self.text.configure(state="disabled")

        # Small buttons: three rows, placed after measuring their text ---------
        self.copy_btn = self._button(cv, small=True, command=self.copy_last)
        self.copy_notes_btn = self._button(cv, small=True, command=self.copy_last_notes)
        self.log_btn = self._button(cv, small=True, command=lambda: open_path(log_path()))
        self.doctor_btn = self._button(cv, small=True, command=self.doctor)
        self.notes_btn = self._button(cv, small=True, command=self.open_notes)
        self.settings_btn = self._button(cv, small=True, command=lambda: open_path(config.ensure_user_config()))
        self.help_btn = self._button(cv, small=True, command=self.show_help)
        self.vocab_btn = self._button(cv, small=True, command=self.open_vocab)
        self.coffee_btn = self._button(cv, small=True, command=self.donate, accent=True)
        self.update_btn = self._button(cv, small=True, command=self.check_updates)
        cup = DATA / "tazzina.png"
        if cup.exists():
            try:
                self._cup = tk.PhotoImage(file=str(cup))
                self.coffee_btn.configure(image=self._cup, compound="left")
            except tk.TclError:
                pass
        self.rows = [
            (542 + dy, [self.copy_btn, self.copy_notes_btn], [self.doctor_btn, self.log_btn]),
            (574 + dy, [self.notes_btn, self.settings_btn, self.vocab_btn], [self.help_btn]),
            (608 + dy, [self.coffee_btn], [self.update_btn]),
        ]
        self.row_windows = {}
        for y, left, right in self.rows:
            for b in left + right:
                self.row_windows[b] = cv.create_window(x0, y, window=b, anchor="nw")

        for widget, key in ((self.dict_btn, "dictate"), (self.meet_btn, "meeting"), (self.copy_btn, "copy"),
                            (self.copy_notes_btn, "copy_notes"), (self.log_btn, "log"),
                            (self.doctor_btn, "doctor"), (self.notes_btn, "notes"),
                            (self.settings_btn, "settings"), (self.help_btn, "help"),
                            (self.coffee_btn, "coffee"), (self.vocab_btn, "vocab"),
                            (self.update_btn, "updates")):
            self._tip(widget, key)
        # "Powered by ARTURO Project" at the bottom, in the badge's gold: opens the credits
        self.powered_item = cv.create_text(cw // 2, ch - 11, anchor="center", font=(self.f_small[0], 8, "bold"),
                                           fill=C["arturo"], text=L("powered", "it"))
        cv.tag_bind(self.powered_item, "<Button-1>", lambda _e: self.show_credits())
        cv.tag_bind(self.powered_item, "<Enter>", lambda _e: (cv.itemconfigure(self.powered_item, fill=C["accent"]),
                                                              cv.configure(cursor="hand2")))
        cv.tag_bind(self.powered_item, "<Leave>", lambda _e: (cv.itemconfigure(self.powered_item, fill=C["arturo"]),
                                                              cv.configure(cursor="")))
        self.relabel()
        root.bind("<Configure>", self._remember_position, add="+")
        root.protocol("WM_DELETE_WINDOW", self.close)
        threading.Thread(target=self._ensure_service, daemon=True).start()
        root.after(300, self.poll)
        root.after(500, self._blink)

    def _draw_title(self, x: int, y: int) -> None:
        """Brand title "PARLÀ" in the logo's white tube letters (data/titolo.png).

        Falls back to spaced Montserrat text if the image cannot be loaded."""
        title = DATA / "titolo.png"
        if title.exists():
            try:
                left, bottom = (int(v) for v in (DATA / "titolo.txt").read_text().split())
            except (OSError, ValueError):
                left, bottom = 0, 44
            try:
                self._title = self.tk.PhotoImage(file=str(title))
                baseline = y + 38                      # letters' bottom edge, above the subtitle
                self.cv.create_image(x - left, baseline - bottom, image=self._title, anchor="nw")
                return
            except self.tk.TclError:
                pass
        tracking = round(self.f_title.measure("M") * 0.28)
        for ch in "PARLÀ":
            self.cv.create_text(x, y, text=ch, anchor="nw", font=self.f_title, fill=C["ink"])
            x += self.f_title.measure(ch) + tracking

    def _draw_icon(self, shapes, cx: int, top: int) -> list[tuple[int, str]]:
        """Draw a 32x24 icon centred on ``cx``; returns (item, kind) pairs for recolouring."""
        cv, ox = self.cv, cx - 16
        items = []
        for kind, pts, smooth in shapes:
            flat = [v for x, y in pts for v in (ox + x, top + y)]
            if kind in ("eye", "dot", "holedot"):
                x, y = flat
                r = smooth if kind in ("dot", "holedot") else 1
                fill = C["muted"] if kind == "dot" else C["bg"]
                items.append((cv.create_oval(x - r, y - r, x + r, y + r, fill=fill, outline=""), kind))
            elif kind == "hole":
                items.append((cv.create_polygon(*flat, fill=C["bg"], outline=""), kind))
            elif kind == "line":
                items.append((cv.create_line(*flat, fill=C["muted"], width=2, capstyle="round",
                                             joinstyle="round", smooth=smooth), kind))
            else:
                items.append((cv.create_polygon(*flat, fill=C["muted"], outline="", smooth=smooth), kind))
        return items

    def _remember_position(self, _event=None) -> None:
        """Tell the overlay where the window is (it shows up just below it)."""
        if getattr(self, "_pos_job", None):
            return

        def write():
            self._pos_job = None
            self._write_position()
        self._pos_job = self.root.after(150, write)

    def _write_position(self) -> None:
        """Write the window geometry when it changed (also checked every poll, because
        some window managers do not send an event at the end of a drag)."""
        r = self.root
        try:
            pos = f"{r.winfo_rootx()} {r.winfo_rooty()} {r.winfo_width()} {r.winfo_height()}\n"
            if pos != getattr(self, "_last_pos", None):
                window_file().write_text(pos)
                self._last_pos = pos
        except (OSError, self.tk.TclError):
            pass

    def close(self) -> None:
        try:
            window_file().unlink(missing_ok=True)
        except OSError:
            pass
        self.root.destroy()

    def _show_progress(self, pct) -> None:
        if pct is None:
            self.cv.itemconfigure(self.pct_item, state="hidden")
            return
        pct = max(0, min(100, int(pct)))
        self.cv.itemconfigure(self.pct_item, text=f"{pct}%", state="normal")

    def _layout_rows(self) -> None:
        self.root.update_idletasks()
        gap = 6
        for y, left, right in self.rows:
            x = PAD
            for b in left:
                self.cv.coords(self.row_windows[b], x, y)
                x += b.winfo_reqwidth() + gap
            x = PAD + W
            for b in reversed(right):
                x -= b.winfo_reqwidth()
                self.cv.coords(self.row_windows[b], x, y)
                x -= gap

    def _blink(self) -> None:
        self.blink = not self.blink
        for key, led in self.leds.items():
            state = self.led_state[key]
            colour = LED["busy"] if state == "busy" else LED["off"]
            if state == "rec":
                colour = LED["rec"] if self.blink else LED["rec_dim"]
            self.cv.itemconfigure(led, fill=colour)
        self.root.after(500, self._blink)

    def choose_model(self, model: str) -> None:
        if model == self.model:
            return
        st = self.status or {}
        if st.get("engine") in ("installing", "downloading", "loading"):
            self._flash(L("model_wait", self.ui))
            return
        self.model = model
        self.relabel()
        self.run("model", model)

    def _flash(self, text: str, ms: int = 6000) -> None:
        """Short message on the engine line (errors, please-wait...)."""
        self.flash = text
        self._set(self.engine_item, text)

        def clear(expected=text):
            if self.flash == expected:
                self.flash = ""
        self.root.after(ms, clear)

    def open_vocab(self) -> None:
        try:
            open_path(ensure_vocab_file())
        except OSError:
            pass

    def donate(self) -> None:
        url = str(self.cfg["general"].get("donate_url") or DONATE_URL).strip()
        if _sha256(url.rstrip("/")) in OLD_DONATE_HASHES or not url.startswith("https://"):
            url = DONATE_URL
        open_path(url)

    # ----------------------------------------------------------- widgets --
    def _tip(self, widget, key: str, delay_ms: int = 2000) -> None:
        """Show a localised tooltip after hovering for ``delay_ms``."""
        tk = self.tk
        state = {"job": None, "win": None}

        def show():
            state["job"] = None
            x = widget.winfo_rootx() + 10
            y = widget.winfo_rooty() + widget.winfo_height() + 6
            win = tk.Toplevel(widget)
            win.wm_overrideredirect(True)
            win.wm_geometry(f"+{x}+{y}")
            tk.Label(win, text=L("tip_" + key, self.ui), font=self.f_small, bg=C["panel"], fg=C["ink"],
                     justify="left", wraplength=360, padx=10, pady=7,
                     highlightthickness=1, highlightbackground=C["line"]).pack()
            state["win"] = win

        def enter(_e):
            if state["job"] is None and state["win"] is None:
                state["job"] = widget.after(delay_ms, show)

        def leave(_e):
            if state["job"] is not None:
                widget.after_cancel(state["job"])
                state["job"] = None
            if state["win"] is not None:
                state["win"].destroy()
                state["win"] = None

        widget.bind("<Enter>", enter, add="+")
        widget.bind("<Leave>", leave, add="+")
        widget.bind("<Button-1>", leave, add="+")

    def _button(self, parent, command, primary=False, small=False, accent=False):
        tk = self.tk
        bg, fg = (C["primary"], C["primary_ink"]) if primary else (C["btn"], C["ink"])
        if accent:
            fg = C["gold"]
        b = tk.Label(parent, font=self.f_small if small else self.f_btn, bg=bg, fg=fg, cursor="hand2",
                     padx=10 if small else 14, pady=5 if small else 12,
                     highlightthickness=0 if primary else 1, highlightbackground=C["line"])
        hover = "#d4d4d8" if primary else C["btn_hover"]
        b.bind("<Enter>", lambda _e: b.configure(bg=hover))
        b.bind("<Leave>", lambda _e: b.configure(bg=bg))
        b.bind("<Button-1>", lambda _e: command())
        return b

    @property
    def ui(self) -> str:
        """Labels follow the chosen dictation language (Auto -> configured UI language)."""
        lang = self.lang_var.get()
        if lang == "qc":
            return "fr"
        return lang if lang in ("it", "fr") else self.cfg["general"]["ui_language"]

    def relabel(self) -> None:
        ui = self.ui
        cv = self.cv
        cv.itemconfigure(self.subtitle, text=L("subtitle", ui))
        cv.itemconfigure(self.lang_title, text=L("language", ui))
        cv.itemconfigure(self.last_title, text=L("last", ui))
        for widget, key in ((self.copy_btn, "open_notes_file" if self.box_file else "copy"),
                            (self.copy_notes_btn, "copy_notes"), (self.log_btn, "log"), (self.doctor_btn, "doctor"),
                            (self.notes_btn, "notes"), (self.settings_btn, "settings"),
                            (self.coffee_btn, "coffee"), (self.vocab_btn, "vocab")):
            widget.configure(text=L(key, ui))
        self.update_btn.configure(text=f"{L('updates', ui)} · v{__version__}")
        lang = self.lang_var.get()
        self.help_btn.configure(text=LABELS["help_btn"].get(lang) or L("help_btn", ui))
        cv.itemconfigure(self.prec_title, text=L("precision", ui))
        for model, (b, key) in self.prec_buttons.items():
            active = model == self.model
            b.configure(text=L(key, ui), fg=C["primary_ink"] if active else C["muted"],
                        bg=C["primary"] if active else C["btn"])
            for item, kind in self.prec_icons.get(model, ()):
                if kind not in ("eye", "hole", "holedot"):
                    cv.itemconfigure(item, fill=C["ink"] if active else C["muted"])
        self._layout_rows()
        for code, b in self.lang_buttons.items():
            active = code == self.lang_var.get()
            b.configure(fg=C["primary_ink"] if active else C["muted"], bg=C["primary"] if active else C["btn"])
        self.show_status(self.status, refresh_only=True)

    def choose_language(self, code: str) -> None:
        self.lang_var.set(code)
        self.relabel()
        self.run("lang", code)

    # -------------------------------------------------------------- worker --
    def _ensure_service(self) -> None:
        self.results.put(("started", spawn_background(wait=10)))

    def run(self, cmd: str, arg: str | None = None) -> None:
        def work():
            try:
                self.results.put((cmd, send(cmd, arg)))
            except (ConnectionError, OSError) as exc:
                self.results.put(("error", str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def _fetch_status(self) -> None:
        try:
            self.results.put(("status", send("status", timeout=3).get("result")))
        except (ConnectionError, OSError, ValueError):
            self.results.put(("status", None))
        finally:
            self.busy = False

    # ------------------------------------------------------------------ UI --
    def poll(self) -> None:
        while True:
            try:
                kind, value = self.results.get_nowait()
            except queue.Empty:
                break
            if kind == "call":      # a Tk action requested by a worker thread
                try:
                    value()
                except Exception:   # e.g. the diagnostics window was closed meanwhile
                    pass
            elif kind == "status":
                self.show_status(value)
            elif kind == "error":
                self._flash(f"{L('engine', self.ui)}: {value}")
            elif isinstance(value, dict) and not value.get("ok", True):
                self._flash(str(value.get("error") or "?"))
        if not self.busy:
            self.busy = True
            threading.Thread(target=self._fetch_status, daemon=True).start()
        self._write_position()
        st = self.status or {}
        live = st.get("state") == "recording" or bool(st.get("meeting"))
        self.root.after(250 if live else 700, self.poll)   # the face reacts quickly while you speak

    def show_status(self, st: dict | None, refresh_only: bool = False) -> None:
        ui = self.ui
        if not refresh_only:
            self.status = st
        if st is None:
            self._set(self.status_item, L("offline" if self.status is None and not refresh_only else "starting", ui)
                      if not refresh_only else L("starting", ui), C["rec"] if not refresh_only else C["ink"])
            self.dict_btn.configure(text=L("dictate", ui))
            self.meet_btn.configure(text=L("meeting_start", ui))
            self._set(self.hint_item, L("button_hint", ui))
            self.led_state.update(dictate="off", meeting="off")
            self._set_face("dictate", "")
            self._set_face("meeting", "")
            self._show_progress(None)
            return
        state = st.get("state", "idle")
        self._set(self.status_item, L(state, ui) if state in LABELS else state,
                  C["rec"] if state in ("recording", "meeting") else C["ink"])
        self.led_state["dictate"] = {"recording": "rec", "transcribing": "busy"}.get(state, "off")
        self.led_state["meeting"] = ("busy" if state == "summarising"
                                     else "rec" if st.get("meeting") else "off")
        mood = st.get("face") or ""
        meeting_on = bool(st.get("meeting")) or state == "summarising"
        self._set_face("meeting", mood if meeting_on else "")
        self._set_face("dictate", "" if meeting_on else mood)
        msg = st.get("engine_message") or ""
        self._show_progress(st.get("progress") if st.get("engine") in ("downloading", "loading") else None)
        if st.get("engine") != "ready" and msg:
            self._set(self.engine_item, short_line(f"{L('engine', ui)}: {msg}"))
        elif self.flash:
            self._set(self.engine_item, self.flash)
        elif st.get("notice"):
            self._set(self.engine_item, st["notice"])
        else:
            self._set(self.engine_item, short_line(st["last_error"]) if st.get("last_error") else "")
        if st.get("model") in self.prec_buttons and st["model"] != self.model:
            self.model = st["model"]
            self.relabel()
            return
        if st.get("language") in self.lang_buttons and st["language"] != self.lang_var.get():
            self.lang_var.set(st["language"])
            self.relabel()
            return
        self.dict_btn.configure(text=L("stop_dictate" if state == "recording" else "dictate", ui))
        self.meet_btn.configure(text=L("meeting_stop" if st.get("meeting") else "meeting_start", ui))
        self._set(self.hint_item, L("button_hint", ui))
        self._fill_box(st)

    def _set_face(self, key: str, mood: str) -> None:
        """Redraw the face next to a light only when its mood changes ("" hides it)."""
        cx, cy, r, current = self.faces[key]
        if mood == current:
            return
        self.faces[key] = (cx, cy, r, mood)
        face.draw(self.cv, cx, cy, r, mood, f"face_{key}")

    def _set(self, item, text: str, colour: str | None = None) -> None:
        self.cv.itemconfigure(item, text=text)
        if colour:
            self.cv.itemconfigure(item, fill=colour)

    def _clipboard(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def copy_last(self) -> None:
        if self.box_file:
            # the box shows a meeting: the button opens its notes, as a Word document when ready
            md = Path(self.box_file)
            doc = md.with_suffix(".docx")
            open_path(doc if doc.exists() else md)
            return
        text = self.text.get("1.0", "end-1c")
        if text:
            self._clipboard(text)

    def _fill_box(self, st: dict) -> None:
        """The box shows the live meeting, the last meeting's summary or the last dictation."""
        ui = self.ui
        state = st.get("state", "idle")
        if st.get("meeting"):
            title, file = L("box_live", ui), st["meeting"]
            text = st.get("meeting_live") or L("live_wait", ui)
        elif state == "summarising":
            title, file, text = L("box_live", ui), "", L("summarising_box", ui)
        elif st.get("last_kind") == "meeting" and st.get("last_notes"):
            title, file = L("box_meeting", ui), st["last_notes"]
            text = st.get("last_notes_preview") or ""
        else:
            title, file, text = L("last", ui), "", st.get("last_text") or ""
        self.cv.itemconfigure(self.last_title, text=title)
        if file != self.box_file:
            self.box_file = file
            self.copy_btn.configure(text=L("open_notes_file" if file else "copy", ui))
            self._layout_rows()
        if text != self.text.get("1.0", "end-1c"):
            try:
                at_end = float(self.text.yview()[1]) >= 0.99
            except (TypeError, ValueError, IndexError, self.tk.TclError):
                at_end = True
            self.text.configure(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("1.0", text)
            self.text.configure(state="disabled")
            if st.get("meeting") and at_end:
                self.text.see("end")     # follow the conversation, unless you scrolled up

    def notes_folder(self) -> Path:
        return Path((self.status or {}).get("notes_dir") or config.notes_dir(self.cfg))

    def copy_last_notes(self) -> None:
        """Copy the newest meeting notes (Markdown with front matter) to paste into an AI."""
        notes = sorted(self.notes_folder().glob("*.md"), key=lambda p: p.stat().st_mtime)
        if not notes:
            self._flash(L("no_notes", self.ui), 4000)
        else:
            self._clipboard(notes[-1].read_text("utf-8"))
            self._flash(L("copied_notes", self.ui, name=notes[-1].name), 4000)

    def open_notes(self) -> None:
        open_path(self.notes_folder())

    def check_updates(self) -> None:
        from . import updates

        self._flash(L("upd_checking", self.ui), 8000)

        def work():
            try:
                newer, version, url = updates.check()
                msg = L("upd_new" if newer else "upd_none", self.ui, v=version if newer else __version__)
            except updates.UpdateError as exc:
                newer, url = False, ""
                msg = (L("upd_norepo", self.ui) if str(exc) == "no repository configured"
                       else L("upd_error", self.ui, e=str(exc)[:80]))
            self.results.put(("call", lambda: (self._flash(msg, 6000), open_path(url) if newer else None)))
        threading.Thread(target=work, daemon=True).start()

    def doctor(self) -> None:
        tk = self.tk
        win = tk.Toplevel(self.root, bg=C["bg"])
        win.title(f"{APP_NAME} — {L('doctor', self.ui)}")
        box = tk.Text(win, width=90, height=28, wrap="word", font=("Monospace", 10), bg=C["panel"],
                      fg=C["ink"], relief="flat", padx=10, pady=8)
        box.pack(fill="both", expand=True)
        box.insert("1.0", "…")

        def work():
            from .platforms import parla_command
            out = subprocess.run(parla_command() + ["doctor"], capture_output=True, text=True)
            self.results.put(("call", lambda: (box.delete("1.0", "end"), box.insert("1.0", out.stdout + out.stderr))))
        threading.Thread(target=work, daemon=True).start()

    def show_help(self) -> None:
        tk = self.tk
        lang = self.lang_var.get() if self.lang_var.get() in HELP else ("fr" if self.ui == "fr" else "it")
        title, body = HELP[lang]
        win = tk.Toplevel(self.root)
        win.title(f"Parlà — {title}")
        win.configure(bg=C["bg"])
        head = tk.Canvas(win, width=560, height=46, bg=C["bg"], highlightthickness=0)
        head.pack(fill="x", padx=22, pady=(18, 0))
        if lang == "qc":                               # fleurdelisé: blue with a white cross
            head.create_rectangle(0, 10, 30, 30, fill=QC_BLUE, width=0)
            head.create_rectangle(13, 10, 17, 30, fill="#ffffff", width=0)
            head.create_rectangle(0, 18, 30, 22, fill="#ffffff", width=0)
        else:                                          # drawn: emoji flags are unreliable in Tk
            x = 0
            for colour, share in MINI_FLAGS[lang]:
                w = round(30 * share)
                head.create_rectangle(x, 10, x + w, 30, fill=colour, width=0)
                x += w
        head.create_text(44, 20, text=title, anchor="w", font=(self.f_title.actual("family"), 16, "bold"),
                         fill=C["ink"])
        box = tk.Text(win, width=88, height=30, wrap="word", relief="flat", bg=C["bg"], fg=C["ink"],
                      font=self.f_body, padx=22, pady=10, highlightthickness=0)
        box.pack(fill="both", expand=True)
        box.insert("1.0", body)
        box.configure(state="disabled")

    def system_info(self) -> str:
        """One line for bug reports: versions, distribution, session, model."""
        distro = ""
        try:
            for line in Path("/etc/os-release").read_text("utf-8").splitlines():
                if line.startswith("PRETTY_NAME="):
                    distro = line.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
        session = os.environ.get("XDG_SESSION_TYPE", "?")
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "?")
        model = self.cfg.get("stt", {}).get("model", "?")
        return (f"{APP_NAME} {__version__} · Python {sys.version.split()[0]} · {distro or sys.platform} · "
                f"{desktop}/{session} · model {model}")

    def show_credits(self) -> None:
        """Credits / About window, with what an About box usually holds."""
        tk, ui = self.tk, self.ui
        if getattr(self, "_credits_win", None) is not None and self._credits_win.winfo_exists():
            self._credits_win.lift()
            return
        win = self._credits_win = tk.Toplevel(self.root, bg=C["bg"])
        win.title(f"{APP_NAME} — {L('credits', ui)}")
        win.resizable(False, False)
        pad = {"padx": 18, "anchor": "w"}
        art = DATA / "crediti.png"
        if art.exists():
            try:
                self._credits_img = tk.PhotoImage(file=str(art))
                tk.Label(win, image=self._credits_img, bg=C["bg"], bd=0).pack(padx=18, pady=(18, 8))
            except tk.TclError:
                pass

        def text(value, colour=C["muted"], font=None, top=2):
            tk.Label(win, text=value, font=font or self.f_small, bg=C["bg"], fg=colour, justify="left",
                     wraplength=540).pack(pady=(top, 0), **pad)

        def head(key):
            text(L(key, ui), C["ink"], (self.f_small[0], 9, "bold"), top=10)

        text(f"{APP_NAME} {__version__}", C["ink"], (self.f_small[0], 14, "bold"), top=0)
        text(L("credits_tagline", ui), C["ink"])
        text(L("credits_by", ui), C["accent"], top=6)
        text(L("credits_copyright", ui))
        text(L("credits_powered", ui), C["arturo"], (self.f_small[0], 9, "bold"))
        head("credits_privacy_h")
        text(L("credits_privacy", ui))
        head("credits_license_h")
        text(L("credits_license", ui))
        head("credits_thanks_h")
        grid = tk.Frame(win, bg=C["bg"])
        grid.pack(pady=(2, 0), **pad)
        for i, (name, licence) in enumerate(COMPONENTS):
            r, c = divmod(i, 2)
            tk.Label(grid, text=f"{name} — {licence}", font=self.f_small, bg=C["bg"], fg=C["muted"]
                     ).grid(row=r, column=c, sticky="w", padx=(0, 24))
        head("credits_system_h")
        info = self.system_info()
        text(info)

        row = tk.Frame(win, bg=C["bg"])
        row.pack(fill="x", padx=18, pady=14)
        coffee = self._button(row, small=True, command=self.donate, accent=True)
        coffee.configure(text=L("coffee", ui))
        if getattr(self, "_cup", None) is not None:
            coffee.configure(image=self._cup, compound="left")
        coffee.pack(side="left")
        close = self._button(row, small=True, command=win.destroy)
        close.configure(text=L("close", ui))
        close.pack(side="right")
        lic = DOC_DIR / "copyright"
        licenses = self._button(row, small=True,
                                command=lambda: open_path(lic if lic.exists() else DOC_DIR))
        licenses.configure(text=L("licenses_btn", ui))
        licenses.pack(side="right", padx=6)

        def copy():
            self._clipboard(info)
            self._flash(L("copied_info", ui))
        copy_btn = self._button(row, small=True, command=copy)
        copy_btn.configure(text=L("copy_info", ui))
        copy_btn.pack(side="right")

    def mainloop(self) -> None:
        self.root.mainloop()


def main() -> int:
    try:
        import tkinter  # noqa: F401
    except ImportError:
        from .distro import install_hint
        print("The window needs tkinter: " + install_hint("tk"), file=sys.stderr)
        return 1
    App().mainloop()
    return 0
