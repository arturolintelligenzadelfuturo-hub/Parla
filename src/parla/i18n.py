"""User-facing messages in Italian, French and English.

"qc" is Québec French: same messages and speech model as French, with
Québec typography and vocabulary hints.
"""


def base_lang(code: str | None) -> str | None:
    """Language used for texts and speech model: Québec French -> French."""
    return "fr" if code == "qc" else code

MESSAGES = {
    "listening": {"it": "Ti ascolto…", "fr": "Je t'écoute…", "en": "Listening…"},
    "transcribing": {"it": "Trascrivo…", "fr": "Je transcris…", "en": "Transcribing…"},
    "done": {"it": "Testo inserito", "fr": "Texte inséré", "en": "Text inserted"},
    "too_short": {
        "it": "Registrazione troppo breve",
        "fr": "Enregistrement trop court",
        "en": "Recording too short",
    },
    "doubt": {
        "it": "Potrei aver capito male: ricontrolla il testo",
        "fr": "J'ai peut-être mal compris : vérifie le texte",
        "en": "I may have misheard: please check the text",
    },
    "nothing_heard": {"it": "Non ho sentito niente", "fr": "Je n'ai rien entendu", "en": "Nothing heard"},
    "copied": {"it": "Testo copiato negli appunti", "fr": "Texte copié dans le presse-papiers",
               "en": "Text copied to the clipboard"},
    "engine_wait": {
        "it": "Il motore vocale si sta preparando, un attimo…",
        "fr": "Le moteur vocal se prépare, un instant…",
        "en": "The speech engine is getting ready, one moment…",
    },
    "engine_updating": {
        "it": "Aggiorno il motore vocale alla nuova versione di Parlà Reload…",
        "fr": "Je mets à jour le moteur vocal pour la nouvelle version de Parlà Reload…",
        "en": "Updating the speech engine for the new Parlà Reload version…",
    },
    "engine_needs_uv": {
        "it": "Al motore vocale manca Python 3.13 su questo sistema. Apri un terminale, esegui: {cmd} — poi riavvia Parlà Reload.",
        "fr": "Il manque Python 3.13 au moteur vocal sur ce système. Ouvre un terminal, lance : {cmd} — puis redémarre Parlà Reload.",
        "en": "The speech engine needs Python 3.13 on this system. Open a terminal, run: {cmd} — then restart Parlà Reload.",
    },
    "engine_installing": {
        "it": "Primo avvio: installo il motore vocale (qualche minuto)…",
        "fr": "Premier démarrage : j'installe le moteur vocal (quelques minutes)…",
        "en": "First start: installing the speech engine (a few minutes)…",
    },
    "engine_loading": {
        "it": "Carico il modello vocale in memoria…",
        "fr": "Je charge le modèle vocal en mémoire…",
        "en": "Loading the speech model into memory…",
    },
    "engine_downloading": {
        "it": "Scarico il modello {model} (una volta sola)",
        "fr": "Je télécharge le modèle {model} (une seule fois)",
        "en": "Downloading the {model} model (only once)",
    },
    "model_busy": {
        "it": "Attendi: sto ancora preparando il modello precedente",
        "fr": "Patiente : je prépare encore le modèle précédent",
        "en": "Please wait: still preparing the previous model",
    },
    "no_audio": {
        "it": "Nessun audio dal microfono: controlla il microfono in Impostazioni > Audio",
        "fr": "Aucun son du micro : vérifie le micro dans Paramètres > Son",
        "en": "No audio from the microphone: check it in Settings > Sound",
    },
    "engine_ready": {"it": "Motore vocale pronto", "fr": "Moteur vocal prêt", "en": "Speech engine ready"},
    "not_running": {
        "it": "Parlà Reload non è riuscito ad avviarsi: apri Parlà Reload dal menu e premi Diagnosi",
        "fr": "Parlà Reload n'a pas pu démarrer : ouvre Parlà Reload depuis le menu et clique sur Diagnostic",
        "en": "Parlà Reload could not start: open Parlà Reload from the menu and click Diagnostics",
    },
    "error": {"it": "Errore", "fr": "Erreur", "en": "Error"},
    "language_set": {
        "it": "Lingua di dettatura: {lang}",
        "fr": "Langue de dictée : {lang}",
        "en": "Dictation language: {lang}",
    },
    "meeting_started": {
        "it": "Meeting in registrazione — note in {path}",
        "fr": "Réunion en cours d'enregistrement — notes dans {path}",
        "en": "Meeting recording — notes in {path}",
    },
    "meeting_stopped": {
        "it": "Meeting terminato — note salvate in {path}",
        "fr": "Réunion terminée — notes enregistrées dans {path}",
        "en": "Meeting finished — notes saved in {path}",
    },
    "busy_meeting": {
        "it": "C'è un meeting in corso: fermalo prima di dettare",
        "fr": "Une réunion est en cours : arrête-la avant de dicter",
        "en": "A meeting is running: stop it before dictating",
    },
    "ready": {
        "it": "Parlà Reload è pronto",
        "fr": "Parlà Reload est prêt",
        "en": "Parlà Reload is ready",
    },
}

LANG_NAMES = {
    "it": {"it": "italiano", "fr": "italien", "en": "Italian"},
    "fr": {"it": "francese", "fr": "français", "en": "French"},
    "qc": {"it": "francese del Québec", "fr": "français du Québec", "en": "Québec French"},
    "en": {"it": "inglese", "fr": "anglais", "en": "English"},
    "auto": {"it": "automatica", "fr": "automatique", "en": "automatic"},
}

# Headings used in meeting notes, in the language of the meeting.
NOTES = {
    "title": {"it": "Note del meeting", "fr": "Notes de réunion", "en": "Meeting notes"},
    "date": {"it": "Data", "fr": "Date", "en": "Date"},
    "duration": {"it": "Durata", "fr": "Durée", "en": "Duration"},
    "language": {"it": "Lingua", "fr": "Langue", "en": "Language"},
    "summary": {"it": "Riassunto", "fr": "Résumé", "en": "Summary"},
    "decisions": {"it": "Decisioni", "fr": "Décisions", "en": "Decisions"},
    "actions": {"it": "Azioni da fare", "fr": "Actions à mener", "en": "Action items"},
    "transcript": {"it": "Trascrizione", "fr": "Transcription", "en": "Transcript"},
    "none": {"it": "Nessuna rilevata", "fr": "Aucune détectée", "en": "None detected"},
    "me": {"it": "Io", "fr": "Moi", "en": "Me"},
    "others": {"it": "Altri", "fr": "Autres", "en": "Others"},
    "auto_summary_note": {
        "it": "_Riassunto semplice automatico. Per un riassunto vero, con decisioni e azioni ben scritte, installa Ollama (ollama.com): Parlà lo usa da solo._",
        "fr": "_Résumé simple automatique. Pour un vrai résumé, avec décisions et actions bien rédigées, installe Ollama (ollama.com) : Parlà l'utilise tout seul._",
        "en": "_Simple automatic summary. For a real summary with well-written decisions and actions, install Ollama (ollama.com): Parlà uses it by itself._",
    },
}


def t(msg_id: str, ui: str, /, **kwargs) -> str:
    table = MESSAGES[msg_id]
    text = table.get(base_lang(ui)) or table["en"]
    return text.format(**kwargs) if kwargs else text


def notes_t(key: str, lang: str) -> str:
    table = NOTES[key]
    return table.get(base_lang(lang)) or table["en"]


def lang_name(code: str, ui_lang: str) -> str:
    return LANG_NAMES.get(code, {}).get(ui_lang, code)
