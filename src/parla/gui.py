"""Parlà window, 0.15 "Reload": black, linear, six controls in sight.

Variant B chosen by Giorgio: midnight-blue background, the cyan of the logo's wave as the
only accent, the word "Parlà" at the top, the language and a ⋯ menu beside it,
a Dettatura | Riunione selector and one big button, which is the Parlà logo
itself. While you speak, the wave inside the logo's P moves with your voice and
a cyan border lights up around it (orange when the voice is weak, red when it is
too loud). Below: the last text and three buttons (Copia, Note, Condividi); Vocabolario is in the ⋯ menu.
Everything else is in the ⋯ menu. At the bottom, the round ARTURO badge and
"Powered by ARTURO Project Studio" open the credits.

The window talks to the background service through its socket and starts it if
needed. Actions run in worker threads; Tk is only touched from the main thread.
"""

from __future__ import annotations

import hashlib
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import APP_NAME, __version__, config
from .daemon import log_path, restart_stale_service, send, spawn_background
from .vocab import ensure_file as ensure_vocab_file

DATA = Path(__file__).resolve().parent / "data"

LABELS = {
    "subtitle": {"it": "Dalla voce al testo, anche nelle riunioni", "fr": "De la voix au texte, même en réunion",
                 "en": "From voice to text, in meetings too"},
    "starting": {"it": "Avvio del servizio…", "fr": "Démarrage du service…", "en": "Starting the service…"},
    "offline": {"it": "Servizio non attivo — premi Diagnosi", "fr": "Service arrêté — clique sur Diagnostic",
                "en": "Service not running — click Diagnostics"},
    "idle": {"it": "Pronto", "fr": "Prêt", "en": "Ready"},
    "recording": {"it": "Ti ascolto…", "fr": "Je t'écoute…", "en": "Listening…"},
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
    "share": {"it": "Condividi", "fr": "Partager", "en": "Share"},
    "tip_share": {"it": "Manda il riassunto della riunione (o l'ultimo testo) per email, oppure copialo.",
                  "fr": "Envoie le résumé de la réunion (ou le dernier texte) par e-mail, ou copie-le.",
                  "en": "Send the meeting summary (or the last text) by email, or copy it."},
    "share_email": {"it": "Invia per email…", "fr": "Envoyer par e-mail…", "en": "Send by email…"},
    "share_copy_text": {"it": "Copia il testo", "fr": "Copier le texte", "en": "Copy the text"},
    "share_copy_file": {"it": "Copia il file (da incollare in chat o in una cartella)",
                        "fr": "Copier le fichier (à coller dans une discussion ou un dossier)",
                        "en": "Copy the file (to paste into a chat or a folder)"},
    "share_folder": {"it": "Mostra il file nella cartella", "fr": "Montrer le fichier dans le dossier",
                     "en": "Show the file in its folder"},
    "share_nothing": {"it": "Niente da condividere: detta o registra una riunione prima",
                      "fr": "Rien à partager : dicte ou enregistre une réunion d'abord",
                      "en": "Nothing to share yet: dictate or record a meeting first"},
    "share_no_mail": {"it": "Nessun programma di posta: ho copiato il testo, incollalo dove vuoi",
                      "fr": "Pas de logiciel de messagerie : j'ai copié le texte, colle-le où tu veux",
                      "en": "No mail program: the text is copied, paste it anywhere"},
    "share_copied_file": {"it": "File copiato: incollalo con Ctrl+V", "fr": "Fichier copié : colle-le avec Ctrl+V",
                          "en": "File copied: paste it with Ctrl+V"},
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
    "tip_coffee": {"it": "Ti piace Parlà Reload? Offrimi un caffè con PayPal: aiuta a mantenerlo gratuito e open source.",
                   "fr": "Parlà Reload te plaît ? Offre-moi un café avec PayPal : ça aide à le garder gratuit et open source.",
                   "en": "Like Parlà Reload? Buy me a coffee via PayPal: it helps keep it free and open source."},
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
    "live_wait": {"it": "In ascolto… le frasi compaiono qui ogni 10 secondi circa.",
                  "fr": "À l'écoute… les phrases s'affichent ici toutes les 10 secondes environ.",
                  "en": "Listening… sentences appear here about every 10 seconds."},
    "live_dictation": {"it": "In ascolto… il testo compare qui a ogni pausa.",
                       "fr": "À l'écoute… le texte s'affiche ici à chaque pause.",
                       "en": "Listening… the text appears here at each pause."},
    "box_now": {"it": "STO SCRIVENDO", "fr": "J'ÉCRIS", "en": "WRITING"},
    "summarising_box": {"it": "Sto preparando il riassunto…", "fr": "Je prépare le résumé…",
                        "en": "Preparing the summary…"},
    "meeting_empty": {"it": "Nessuna frase riconosciuta in questa riunione (audio troppo basso o muto, "
                            "oppure il motore vocale ha dato un errore). Le note sono comunque salvate.",
                      "fr": "Aucune phrase reconnue dans cette réunion (son trop faible ou coupé, "
                            "ou erreur du moteur vocal). Les notes sont quand même enregistrées.",
                      "en": "No sentence recognised in this meeting (audio too low or muted, "
                            "or a speech engine error). The notes are saved anyway."},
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
    "tip_updates": {"it": "Controlla su GitHub se c'è una versione nuova (da solo una volta al mese, se attivo; nessun dato tuo inviato).",
                    "fr": "Vérifie sur GitHub s'il y a une nouvelle version (tout seul une fois par mois, si activé ; aucune donnée envoyée).",
                    "en": "Check GitHub for a newer version (once a month by itself, if on; none of your data is sent)."},
    "upd_checking": {"it": "Controllo…", "fr": "Vérification…", "en": "Checking…"},
    "upd_available": {"it": "C'è Parlà Reload {v}: menu ⋯ > Aggiornamenti", "fr": "Parlà Reload {v} est sortie : menu ⋯ > Mises à jour",
                      "en": "Parlà Reload {v} is out: ⋯ menu > Updates"},
    "upd_auto": {"it": "Aggiornamenti automatici", "fr": "Mises à jour automatiques", "en": "Automatic updates"},
    "upd_downloading": {"it": "Scarico Parlà Reload {v}…", "fr": "Je télécharge Parlà Reload {v}…", "en": "Downloading Parlà Reload {v}…"},
    "upd_ready_title": {"it": "Parlà Reload {v} è pronta", "fr": "Parlà Reload {v} est prête", "en": "Parlà Reload {v} is ready"},
    "upd_ready_body": {"it": "La nuova versione è scaricata e controllata (SHA-256).\nInstallarla adesso? Il sistema ti chiederà la password.",
                       "fr": "La nouvelle version est téléchargée et vérifiée (SHA-256).\nL'installer maintenant ? Le système te demandera le mot de passe.",
                       "en": "The new version is downloaded and checked (SHA-256).\nInstall it now? The system will ask for your password."},
    "upd_install": {"it": "Installa ora", "fr": "Installer", "en": "Install now"},
    "upd_later": {"it": "Più tardi", "fr": "Plus tard", "en": "Later"},
    "upd_skip": {"it": "Salta questa versione", "fr": "Ignorer cette version", "en": "Skip this version"},
    "upd_installing": {"it": "Installo l'aggiornamento…", "fr": "J'installe la mise à jour…", "en": "Installing the update…"},
    "upd_done": {"it": "Aggiornata a {v}: riavvio Parlà…", "fr": "Mise à jour {v} faite : je relance Parlà…",
                 "en": "Updated to {v}: restarting Parlà…"},
    "upd_failed": {"it": "Installazione non riuscita: puoi farla dal terminale con: {cmd}",
                   "fr": "Installation impossible : fais-la dans le terminal avec : {cmd}",
                   "en": "Install failed: in a terminal, run: {cmd}"},
    "upd_none": {"it": "Hai già l'ultima versione ({v})", "fr": "Tu as déjà la dernière version ({v})",
                 "en": "You have the latest version ({v})"},
    "upd_new": {"it": "Nuova versione {v}: apro la pagina per scaricarla", "fr": "Nouvelle version {v} : j'ouvre la page de téléchargement",
                "en": "New version {v}: opening the download page"},
    "upd_norepo": {"it": "Il repository GitHub non è ancora pubblicato", "fr": "Le dépôt GitHub n'est pas encore publié",
                   "en": "The GitHub repository is not published yet"},
    "upd_error": {"it": "Controllo non riuscito: {e}", "fr": "Vérification impossible : {e}",
                  "en": "Could not check: {e}"},
    "engine": {"it": "Motore vocale", "fr": "Moteur vocal", "en": "Speech engine"},
    "powered": {"it": "Powered by ARTURO Project Studio", "fr": "Powered by ARTURO Project Studio",
                "en": "Powered by ARTURO Project Studio"},
    "credits": {"it": "Crediti", "fr": "Crédits", "en": "Credits"},
    "close": {"it": "Chiudi", "fr": "Fermer", "en": "Close"},
    "credits_tagline": {"it": "Dettatura vocale e note dei meeting per Linux. Tutto gira sul tuo computer.",
                        "fr": "Dictée vocale et notes de réunion pour Linux. Tout tourne sur ton ordinateur.",
                        "en": "Voice dictation and meeting notes for Linux. Everything runs on your computer."},
    "credits_by": {"it": "Ideata e realizzata da Giorgio Bella",
                   "fr": "Conçue et réalisée par Giorgio Bella",
                   "en": "Designed and built by Giorgio Bella"},
    "credits_copyright": {"it": "© 2026 ARTURO Project Studio.", "fr": "© 2026 ARTURO Project Studio.",
                          "en": "© 2026 ARTURO Project Studio."},
    "credits_powered": {"it": "Powered by ARTURO Project Studio — L'intelligenza del futuro.",
                        "fr": "Powered by ARTURO Project Studio — L'intelligenza del futuro.",
                        "en": "Powered by ARTURO Project Studio — L'intelligenza del futuro."},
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
        "it": "Codice: licenza MIT, libero e open source. Logo e grafica ARTURO Project Studio: "
              "proprietà personale di Giorgio Bella, tutti i diritti riservati, fuori dalla licenza MIT; "
              "non si possono copiare, riusare né cedere. Modello vocale Parakeet TDT 0.6B v3 di NVIDIA, "
              "licenza CC-BY-4.0.",
        "fr": "Code : licence MIT, libre et open source. Logo et visuel ARTURO Project Studio : "
              "propriété personnelle de Giorgio Bella, tous droits réservés, hors licence MIT ; ils ne peuvent "
              "être ni copiés, ni réutilisés, ni cédés. Modèle vocal Parakeet TDT 0.6B v3 de NVIDIA, "
              "licence CC-BY-4.0.",
        "en": "Code: MIT license, free and open source. ARTURO Project Studio logo and artwork: "
              "personal property of Giorgio Bella, all rights reserved, outside the MIT license; they may not "
              "be copied, reused or transferred. Parakeet TDT 0.6B v3 speech model by NVIDIA, CC-BY-4.0."},
    "credits_thanks_h": {"it": "Componenti open source", "fr": "Composants open source",
                         "en": "Open-source components"},
    "credits_support_h": {"it": "Parlà Reload è gratis", "fr": "Parlà Reload est gratuit",
                          "en": "Parlà Reload is free"},
    "credits_coffee_link": {"it": "☕ Offrimi un caffè ristretto (PayPal)",
                            "fr": "☕ Offre-moi un café serré (PayPal)",
                            "en": "☕ Buy me a ristretto (PayPal)"},
    "credits_youtube_link": {"it": "▶ Il canale YouTube di ARTURO Project Studio",
                             "fr": "▶ La chaîne YouTube d'ARTURO Project Studio",
                             "en": "▶ ARTURO Project Studio on YouTube"},
    "credits_system_h": {"it": "Sistema", "fr": "Système", "en": "System"},
    "licenses_btn": {"it": "Licenze", "fr": "Licences", "en": "Licenses"},
    "copy_info": {"it": "Copia info", "fr": "Copier les infos", "en": "Copy info"},
    "copied_info": {"it": "Info copiate: incollale nella segnalazione del problema.",
                    "fr": "Infos copiées : colle-les dans ton signalement.",
                    "en": "Info copied: paste it into your bug report."},
    # 0.15 "Reload" window
    "pct_downloading": {"it": "DOWNLOAD", "fr": "TÉLÉCHARGEMENT", "en": "DOWNLOAD"},
    "pct_loading": {"it": "CARICAMENTO", "fr": "CHARGEMENT", "en": "LOADING"},
    "press_stop": {"it": "premi per fermare", "fr": "clique pour arrêter", "en": "click to stop"},
    "mode_dictate": {"it": "Dettatura", "fr": "Dictée", "en": "Dictation"},
    "mode_meeting": {"it": "Riunione", "fr": "Réunion", "en": "Meeting"},
    "hint_dictate": {"it": "Premi il logo, parla, premi di nuovo: il testo va negli appunti (Ctrl+V).",
                     "fr": "Clique sur le logo, parle, clique à nouveau : le texte va dans le presse-papiers (Ctrl+V).",
                     "en": "Click the logo, speak, click again: the text goes to the clipboard (Ctrl+V)."},
    "hint_dictate_rec": {"it": "Premi il logo per fermare e copiare il testo.",
                         "fr": "Clique sur le logo pour arrêter et copier le texte.",
                         "en": "Click the logo to stop and copy the text."},
    "hint_meeting": {"it": "Premi il logo per registrare la riunione.",
                     "fr": "Clique sur le logo pour enregistrer la réunion.",
                     "en": "Click the logo to record the meeting."},
    "hint_meeting_rec": {"it": "Premi il logo per terminare e salvare le note.",
                         "fr": "Clique sur le logo pour terminer et enregistrer les notes.",
                         "en": "Click the logo to stop and save the notes."},
    "switched_meeting": {"it": "Passo a Riunione: quello che hai detto finora è l'inizio della riunione",
                         "fr": "Je passe en Réunion : ce que tu as dit devient le début de la réunion",
                         "en": "Switched to Meeting: what you said so far starts the meeting"},
    "switched_dictation": {"it": "Passo a Dettatura: salvo le note della riunione",
                           "fr": "Je passe en Dictée : j'enregistre les notes de la réunion",
                           "en": "Switched to Dictation: saving the meeting notes"},
    "mode_busy": {"it": "Prima ferma la registrazione in corso", "fr": "Arrête d'abord l'enregistrement en cours",
                  "en": "Stop the current recording first"},
    "mood_silent": {"it": "Non sento niente: controlla il microfono", "fr": "Je n'entends rien : vérifie le micro",
                    "en": "I hear nothing: check the microphone"},
    "mood_weak": {"it": "Voce debole: avvicinati al microfono", "fr": "Voix faible : rapproche-toi du micro",
                  "en": "Weak voice: move closer to the microphone"},
    "mood_loud": {"it": "Troppo forte: allontanati un po' dal microfono", "fr": "Trop fort : éloigne-toi un peu du micro",
                  "en": "Too loud: move a bit away from the microphone"},
    "mood_doubt": {"it": "Forse ho capito male: ricontrolla il testo", "fr": "J'ai peut-être mal compris : relis le texte",
                   "en": "I may have misheard: check the text"},
    "notes_short": {"it": "Note", "fr": "Notes", "en": "Notes"},
    "menu_precision": {"it": "Precisione", "fr": "Précision", "en": "Accuracy"},
    "engine_auto": {"it": "Automatica (Parakeet)", "fr": "Automatique (Parakeet)", "en": "Automatic (Parakeet)"},
    "engine_small": {"it": "Whisper veloce (small)", "fr": "Whisper rapide (small)", "en": "Whisper fast (small)"},
    "engine_medium": {"it": "Whisper bilanciata (medium)", "fr": "Whisper équilibrée (medium)",
                      "en": "Whisper balanced (medium)"},
    "engine_max": {"it": "Whisper massima (large-v3-turbo)", "fr": "Whisper maximale (large-v3-turbo)",
                   "en": "Whisper maximum (large-v3-turbo)"},
    "help_menu": {"it": "Aiuto", "fr": "Aide", "en": "Help"},
    "tip_menu": {"it": "Altre funzioni: impostazioni, precisione, diagnosi, registro, aiuto, aggiornamenti.",
                 "fr": "Autres fonctions : réglages, précision, diagnostic, journal, aide, mises à jour.",
                 "en": "More: settings, accuracy, diagnostics, log, help, updates."},
    "tip_logo": {"it": "Premi per cominciare, premi di nuovo per fermare.",
                 "fr": "Clique pour commencer, clique à nouveau pour arrêter.",
                 "en": "Click to start, click again to stop."},
    "tip_mode": {"it": "Dettatura: testo negli appunti. Riunione: note complete con riassunto.",
                 "fr": "Dictée : texte dans le presse-papiers. Réunion : notes complètes avec résumé.",
                 "en": "Dictation: text to the clipboard. Meeting: full notes with a summary."},
}

# Open-source components shown in the credits: (name, licence)
COMPONENTS = (
    ("Parakeet TDT 0.6B v3 (NVIDIA)", "CC-BY-4.0"), ("sherpa-onnx", "Apache-2.0"),
    ("faster-whisper", "MIT"), ("CTranslate2", "MIT"), ("OpenAI Whisper models", "MIT"),
    ("ONNX Runtime", "MIT"), ("FFmpeg", "LGPL"), ("Hugging Face Hub", "Apache-2.0"),
    ("Python & Tk", "PSF / BSD"), ("Montserrat font", "SIL OFL 1.1"),
)
DOC_DIR = Path("/usr/share/doc/parla")

C = {   # variant B
    "bg": "#0a1020", "panel": "#141c30", "line": "#2a3754", "ink": "#f4f4f5", "muted": "#9fb0cf",
    "accent": "#40d2e3", "accent_ink": "#0e0e10", "hover": "#1c2640", "well": "#0d1424",
    "rec": "#ff4d5e", "weak": "#f7c948", "progress": "#ff9f1c", "gold": "#e0b04a",
    "arturo": "#e0b04a",   # golden ARTURO writing
}
# Border around the logo while it listens, by how the voice arrives (see face.classify_voice)
# Giorgio: blue = the voice arrives well, yellow = a bit low, red = nothing heard or bad audio
MOOD_RING = {"good": C["accent"], "weak": C["weak"], "loud": C["rec"], "silent": C["rec"],
             "listening": C["accent"],    # quiet for a moment: normal, not an alarm yet
             "thinking": C["muted"], "doubt": C["weak"], "": C["accent"]}
# How the window looks while it listens (preview variants; see _draw_listen):
#   "cerchio" - mockup A: a coloured disc with two rings that pulse, bars below that follow the voice
#   "logo"    - the logo stays, its wave moves, glowing border, bars below
#   "radiale" - a disc with the time inside and bars all around it, like a round equaliser
#   "logo-radiale" - the P logo stays, bars all around it follow the voice
#   "onda-larga" - Giorgio's choice (18/12/2026): the wave inside the P grows across the whole
#                  width while you speak, coloured by the voice (blue/yellow/red), and goes back
#                  into the P when you stop talking
LISTEN_STYLE = os.environ.get("PARLA_LISTEN_STYLE", "onda-larga")
MOOD_SETTLE = 0.7   # a new voice mood must last this long before the window shows it
MOOD_HOLD = 1.5     # ...and the shown one stays at least this long
LABEL_HOLD = 1.0    # the status line ("Trascrivo…", "Pronto") stays at least this long
AUTO_UPDATE_FIRST_MS = 30_000        # first automatic update check, after the window settled
AUTO_UPDATE_EVERY_MS = 3600_000      # then look every hour whether the monthly check is due
LOGO_BARS = 76            # bars around the logo (logo-radiale)
LOGO_BAR_GAP = 9          # space between the logo's edge and the bars
LOGO_BAR_MAX = 20         # longest bar, px


def rounded_square_path(cx: float, cy: float, half: float, radius: float, n: int):
    """n points evenly spaced along a rounded square, each with its outward direction."""
    straight = 2 * (half - radius)
    arc = math.pi * radius / 2
    total = 4 * (straight + arc)
    out = []
    for i in range(n):
        d = total * i / n
        side, d = divmod(d, straight + arc)
        if d < straight:                        # flat part of a side
            t = -half + radius + d
            px, py, nx, ny = t, -half, 0.0, -1.0
        else:                                   # rounded corner
            a = -math.pi / 2 + (d - straight) / radius
            px, py = half - radius + radius * math.cos(a), -half + radius + radius * math.sin(a)
            nx, ny = math.cos(a), math.sin(a)
        for _ in range(int(side)):             # rotate 90° clockwise per side
            px, py, nx, ny = -py, px, -ny, nx
        out.append((cx + px, cy + py, nx, ny))
    return out
BARS = 21                 # bars under the button
RADIAL_BARS = 56
QC_BLUE = "#003da5"
MINI_FLAGS = {
    "it": (("#009246", 1 / 3), ("#ffffff", 1 / 3), ("#ce2b37", 1 / 3)),
    "fr": (("#0055a4", 1 / 3), ("#ffffff", 1 / 3), ("#ef4135", 1 / 3)),
    "qc": ((QC_BLUE, 0.45), ("#ffffff", 0.10), (QC_BLUE, 0.45)),
}
LANGUAGES = (("it", "Italiano"), ("fr", "Français"), ("qc", "Québec"))
# Engines in the ⋯ menu > Precisione: (model, label)
PRECISION = (("parakeet-v3", "engine_auto"), ("small", "engine_small"), ("medium", "engine_medium"),
             ("large-v3-turbo", "engine_max"))
DONATE_URL = "https://www.paypal.com/paypalme/ArturoDelFuturo"
YOUTUBE_URL = "https://www.youtube.com/@ArturoProjectStudio/videos"

# The logo button (data/logo-tasto.png, made by tools/make_reload.py from assets/parla-logo-senza-onda.svg)
LOGO_PX = 176
BADGE_PX = 30
# The wave of assets/parla-logo.svg, in the logo's 512 px space: flat ends, a burst in the middle.
WAVE_X = (150, 385)
WAVE_Y = 213
WAVE_CENTRE = 262.0       # the deepest dip of the logo's wave
WAVE_SPREAD = 38.0        # width of the burst (bell curve)
WAVE_PERIOD = 32.0
WAVE_IDLE = 57.0          # amplitude of the still logo
# Glow layers (width in logo px, colour already blended on the dark logo background)
WAVE_LAYERS = ((13, "#1f525a"), (7, "#33b5c6"), (3.5, "#c9f8ff"))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# sha256 of old "buy me a coffee" links that may still be saved in a config.toml; they are
# replaced by DONATE_URL. Kept as hashes so no personal handle appears in the code.
OLD_DONATE_HASHES = {"31d375d81f95ab55c4c54d9a3d47915ae1f44d2a6d0f5fa3369ae37a62c3f1f8",
                     "b2aab31747ca1d8bcc6c08b86af2d5f1329ee1b5c19eaf59380e21b2018363dd"}  # old paypal.me short form
W = 440          # content width in px
PAD = 24         # inner margin


def wave_points(amplitude: float, phase: float = 0.0, step: int = 3) -> list[tuple[float, float]]:
    """Points of the logo's wave (512 px space) for a given amplitude and phase."""
    pts = []
    for x in range(WAVE_X[0], WAVE_X[1] + 1, step):
        env = math.exp(-((x - WAVE_CENTRE) / WAVE_SPREAD) ** 2)
        wave = -math.cos(2 * math.pi * (x - WAVE_CENTRE) / WAVE_PERIOD + phase)   # dip at the centre
        pts.append((float(x), WAVE_Y + amplitude * env * wave))
    return pts


def wide_wave_points(cx: float, cy: float, width: float, v: float, phase: float,
                     step: int = 5) -> list[float]:
    """The logo's wave, grown by the voice level v (0..1): a narrow burst inside the P when
    quiet, a wave across the whole window width (0..width) when the voice is strong."""
    v = min(1.0, max(0.0, v))
    v = max(0.0, (v - 0.12) / 0.88)          # room noise and pauses: the wave stays inside the P
    scale = LOGO_PX / 512
    spread = WAVE_SPREAD * scale + (width / 2) * v ** 0.8       # bell width
    amp = (6 + 38 * v)                                          # height in window px
    period = WAVE_PERIOD * scale * (1 + spread / 60)
    reach = max((WAVE_X[1] - WAVE_X[0]) / 2 * scale, 2.2 * spread)   # quiet: only as wide as the P's wave
    pts: list[float] = []
    x = max(0.0, cx - reach)
    end = min(width, cx + reach)
    xs = []
    while x < end:
        xs.append(x)
        x += step
    xs.append(end)                                              # always up to the edge
    for x in xs:
        env = math.exp(-((x - cx) / spread) ** 2)
        pts += [x, cy - amp * env * -math.cos(2 * math.pi * (x - cx) / period + phase)]   # as the logo
    return pts


def mix(colour: str, other: str, share: float) -> str:
    """``colour`` moved ``share`` of the way towards ``other`` (both #rrggbb)."""
    try:
        a = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    except (ValueError, TypeError):
        return colour
    return "#" + "".join(f"{round(x + (y - x) * share):02x}" for x, y in zip(a, b))


def level_amplitude(level: float) -> float:
    """Microphone level (RMS 0..1) -> wave amplitude in logo px: lively for normal speech."""
    return 10.0 + 56.0 * min(1.0, max(0.0, level) / 0.12)


def L(label_id: str, ui: str, /, **kw) -> str:
    text = LABELS[label_id].get(ui) or LABELS[label_id]["en"]
    return text.format(**kw) if kw else text


def share_email_command(subject: str, text: str, doc: Path | None) -> list[str] | None:
    from .platforms import current
    return current().share_email_command(subject, text, doc)


def copy_file_to_clipboard(path: Path) -> bool:
    from .platforms import current
    return current().copy_file(path)


def show_in_folder(path: Path) -> None:
    from .platforms import current
    current().show_in_folder(path)


def installed_from_package() -> bool:
    """True when this Parlà came from the .deb/.rpm/Arch package (not a source checkout)."""
    here = Path(__file__).resolve()
    return str(here).startswith(("/usr/lib/", "/usr/share/", "/opt/"))


def log_line(text: str) -> None:
    """One line in Parlà's log (the window has no logger of its own)."""
    try:
        with open(log_path(), "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} INFO window: {text}\n")
    except OSError:
        pass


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
   Scegli Dettatura, premi il logo Parlà, parla, poi premi di nuovo il logo.
   Mentre parli l'onda dentro la P si muove. Il testo, già ripulito e con la
   punteggiatura, è negli appunti: incollalo dove vuoi con Ctrl+V
   (nei terminali Ctrl+Maiusc+V). "Copia" lo ricopia quando vuoi.

2. Punteggiatura a voce
   "virgola", "punto interrogativo", "punto esclamativo", "vai a capo",
   "nuovo paragrafo", "apri/chiudi parentesi". "punto" alla fine della frase.

3. Registrare una riunione
   Scegli Riunione e premi il logo quando la riunione comincia (dopo essere entrato
   nella call); premilo di nuovo quando finisce. Le note (data, ora, trascrizione,
   riassunto, decisioni, azioni) vanno in Documenti/Parla. "Note" apre la cartella;
   nel menu ⋯ "Copia ultima nota per AI" le prepara per ChatGPT o Claude.

4. Lingua e motore
   In alto scegli Italiano, Français o Québec. Il motore predefinito è Parakeet
   (menu ⋯ > Precisione > Automatica): veloce e preciso anche senza scheda grafica.
   Whisper resta disponibile nello stesso menu. Ogni modello si scarica una volta,
   poi tutto funziona offline.

5. Vocabolario
   Correzioni automatiche come "parla piano => Parlà", una per riga. Vale subito.
   (I nomi da riconoscere aiutano solo con Whisper.)

6. Il bordo intorno al logo
   Azzurro = ti sento bene, arancione = voce debole (avvicinati),
   rosso = troppo forte. Il rumore di fondo viene ridotto automaticamente.

7. Problemi?  Menu ⋯ > Diagnosi.
"""),
    "fr": ("Comment ça marche", """1. Dicter
   Choisissez Dictée, cliquez sur le logo Parlà, parlez, puis cliquez à nouveau sur le logo.
   Pendant que vous parlez, l'onde dans le P bouge. Le texte, nettoyé et ponctué, est dans
   le presse-papiers : collez-le avec Ctrl+V (dans un terminal Ctrl+Maj+V).
   « Copier » le recopie quand vous voulez.

2. Ponctuation à la voix
   « virgule », « point d'interrogation », « point d'exclamation », « à la ligne »,
   « nouveau paragraphe », « ouvrez/fermez la parenthèse ». « point » en fin de phrase.

3. Enregistrer une réunion
   Choisissez Réunion et cliquez sur le logo quand la réunion commence (une fois dans
   l'appel) ; cliquez à nouveau à la fin. Les notes (date, heure, transcription, résumé,
   décisions, actions) sont dans Documents/Parla. « Notes » ouvre le dossier ; dans le
   menu ⋯, « Copier la dernière note pour l'IA » les prépare pour ChatGPT ou Claude.

4. Langue et moteur
   En haut, choisissez Italiano, Français ou Québec. Le moteur par défaut est Parakeet
   (menu ⋯ > Précision > Automatique) : rapide et précis même sans carte graphique.
   Whisper reste disponible dans le même menu. Chaque modèle se télécharge une fois,
   puis tout fonctionne hors ligne.

5. Vocabulaire
   Corrections automatiques comme « parla piano => Parlà », une par ligne. Effet immédiat.
   (Les noms à reconnaître n'aident qu'avec Whisper.)

6. Le contour du logo
   Bleu = je vous entends bien, orange = voix faible (rapprochez-vous),
   rouge = trop fort. Le bruit de fond est réduit automatiquement.

7. Un problème ?  Menu ⋯ > Diagnostic.
"""),
    "qc": ("Comment ça marche", """1. Dicter
   Choisis Dictée, clique sur le logo Parlà, parle, pis clique encore sur le logo.
   Pendant que tu parles, l'onde dans le P bouge. Ton texte, ponctué pis nettoyé,
   est dans le presse-papiers : colle-le avec Ctrl+V dans ton courriel ou ton clavardage.

2. Ponctuation à la voix
   « virgule », « point d'interrogation », « point d'exclamation », « à la ligne »,
   « nouveau paragraphe ». Ponctuation à la québécoise : pas d'espace avant ? et !

3. Enregistrer une réunion
   Choisis Réunion pis clique sur le logo quand la rencontre commence (une fois dans
   l'appel Teams ou Zoom) ; clique encore à la fin. Les notes sont dans Documents/Parla.
   « Notes » ouvre le dossier.

4. Langue pis moteur
   Choisis Québec en haut. Le moteur par défaut est Parakeet (menu ⋯ > Précision >
   Automatique) : vite pis précis, même sans carte graphique. Whisper est encore là
   dans le même menu. Chaque modèle se télécharge une fois, après ça marche sans Internet.

5. Vocabulaire
   Des corrections automatiques comme « parla piano => Parlà », une par ligne.
   Ça marche tout de suite.

6. Le contour du logo
   Bleu = je t'entends ben, orange = voix faible (approche-toi), rouge = trop fort.
   Le bruit ambiant est réduit automatiquement.

7. Un pépin ?  Menu ⋯ > Diagnostic.
"""),
}


# The engine/error line has room for two lines: longer messages (full details are in the
# log and in "parla doctor") are cut so they never overlap.
SHORT_LINE_MAX = 110


def short_line(text: str, limit: int = SHORT_LINE_MAX) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def rounded_rect(cv, x1, y1, x2, y2, r, **kw):
    """Rounded rectangle as a smooth polygon (Tk has none)."""
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
           x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(*pts, smooth=True, **kw)


UI_SHADOW = 8      # margin of the embossed images around their body (tools/make_reload.SHADOW)
RING_PAD = 16      # margin of the glowing ring images around the logo (tools/make_reload.RING_PAD)


class CanvasButton:
    """A raised button drawn on the canvas: embossed image (normal / hover / pressed) + text.

    It answers the few widget calls the window uses (configure, bind, after, winfo_*), so
    tooltips and menus treat it like a Tk widget."""

    def __init__(self, app, kind: str, x: int, y: int, w: int, h: int, command, font, fg: str | None = None):
        cv = self.cv = app.cv
        self.x, self.y, self.w, self.h = x, y, w, h
        self.command = command
        self.tag = f"btn_{kind}_{x}_{y}"
        self.images = {state: app._ui.get(f"btn-{kind}-{state}") for state in ("normal", "hover", "pressed")}
        if self.images["normal"] is not None:
            self.body = cv.create_image(x - UI_SHADOW, y - UI_SHADOW, image=self.images["normal"], anchor="nw",
                                        tags=(self.tag,))
        else:
            self.body = rounded_rect(cv, x, y, x + w, y + h, 11, fill=C["panel"], outline=C["line"],
                                     tags=(self.tag,))
        self.label = cv.create_text(x + w // 2, y + h // 2, text="", font=font, fill=fg or C["ink"],
                                    tags=(self.tag,))
        self._down = False
        cv.tag_bind(self.tag, "<Enter>", lambda _e: (self._look("pressed" if self._down else "hover"),
                                                     cv.configure(cursor="hand2")), add="+")
        cv.tag_bind(self.tag, "<Leave>", lambda _e: (self._look("normal"), cv.configure(cursor="")), add="+")
        cv.tag_bind(self.tag, "<ButtonPress-1>", self._press, add="+")
        cv.tag_bind(self.tag, "<ButtonRelease-1>", self._release, add="+")

    def _look(self, state: str) -> None:
        image = self.images.get(state)
        if image is not None:
            self.cv.itemconfigure(self.body, image=image)
        else:
            self.cv.itemconfigure(self.body, fill=C["hover"] if state == "hover" else C["panel"])

    def _press(self, _e=None) -> None:
        self._down = True
        self._look("pressed")
        self.cv.move(self.label, 0, 1)

    def _release(self, event=None) -> None:
        if not self._down:
            return
        self._down = False
        self.cv.move(self.label, 0, -1)
        inside = True
        if event is not None:
            try:
                inside = self.x <= event.x <= self.x + self.w and self.y <= event.y <= self.y + self.h
            except TypeError:
                inside = True
        self._look("hover" if inside else "normal")
        if inside:
            self.command()

    # widget-like API ---------------------------------------------------------------
    def configure(self, text=None, font=None, fg=None, **_ignored) -> None:
        opts = {k: v for k, v in (("text", text), ("font", font), ("fill", fg)) if v is not None}
        if opts:
            self.cv.itemconfigure(self.label, **opts)

    config = configure

    def bind(self, sequence, func, add=None):
        return self.cv.tag_bind(self.tag, sequence, func, add="+" if add else None)

    def after(self, *args):
        return self.cv.after(*args)

    def after_cancel(self, job) -> None:
        self.cv.after_cancel(job)

    def winfo_rootx(self):
        return self.cv.winfo_rootx() + self.x

    def winfo_rooty(self):
        return self.cv.winfo_rooty() + self.y

    def winfo_height(self) -> int:
        return self.h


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
        self.box_file = ""   # notes file of the meeting shown in the box ("" = a dictation)
        self.mode = "dictate"          # what the logo button does: dictate | meeting
        self.amp = WAVE_IDLE           # current wave amplitude (logo px), eased towards the target
        self.phase = 0.0
        self.ring = ""                 # colour of the border around the logo ("" = hidden)
        self._anim_job = None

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
        self.f_title = tkfont.Font(root, family=brand, size=24, weight="bold")
        self.f_body = (sans, 10)
        self.f_small = (sans, 9)
        self.f_caps = (brand, 8, "bold")
        self.f_status = (sans, 14, "bold")
        self.f_btn = (sans, 10, "bold")

        cw, ch = W + 2 * PAD, 640
        self.cw = cw
        cv = self.cv = tk.Canvas(root, width=cw, height=ch, bg=C["bg"], highlightthickness=0, bd=0)
        cv.pack()
        x0 = PAD

        # Background: black with a faint light from the top (data/ui/sfondo.png)
        self._ui = self._load_ui()
        if "sfondo" in self._ui:
            cv.create_image(0, 0, image=self._ui["sfondo"], anchor="nw")

        # 1-2. Top: "Parlà", language, ⋯ -----------------------------------------------
        title = cv.create_text(x0, 18, anchor="nw", text="Parlà", font=self.f_title, fill=C["ink"])
        if "reload" in self._ui:     # the red "RELOAD" stamp right after the word (Giorgio, 18/12/2026)
            box = cv.bbox(title) or (x0, 18, x0 + 92, 56)
            cv.create_image(box[2] + 8, (box[1] + box[3]) // 2 + 3, image=self._ui["reload"], anchor="w")
        self.menu_btn = CanvasButton(self, "menu", x0 + W - 42, 18, 42, 36, self.show_menu,
                                     font=(sans, 14, "bold"))
        self.menu_btn.configure(text="⋯")
        self.lang_btn = CanvasButton(self, "lang", x0 + W - 42 - 10 - 128, 18, 128, 36,
                                     self.show_language_menu, font=self.f_btn)
        self.lang_flag = [cv.create_rectangle(0, 0, 0, 0, width=0) for _ in range(3)]
        lang = self.cfg["general"]["language"]
        self.lang_var = tk.StringVar(value=lang)
        self._tip(self.lang_btn, "lang")
        self._tip(self.menu_btn, "menu")

        # 3. Dettatura | Riunione: a sunken track with a lit, raised half ----------------
        sx, sy = x0, 74
        if "well-switch" in self._ui:
            cv.create_image(sx - UI_SHADOW, sy - UI_SHADOW, image=self._ui["well-switch"], anchor="nw")
        else:
            rounded_rect(cv, sx, sy, sx + W, sy + 42, 13, fill=C["panel"], outline=C["line"])
        self.switch_xy = (sx + 4, sy + 4)
        half = (W - 8) // 2
        self.switch_half = half
        self.thumb = (cv.create_image(sx + 4 - UI_SHADOW, sy + 4 - UI_SHADOW, image=self._ui["switch-on"],
                                      anchor="nw") if "switch-on" in self._ui
                      else rounded_rect(cv, sx + 4, sy + 4, sx + 4 + half, sy + 38, 10, fill=C["accent"],
                                        outline=""))
        self.mode_btns = {}
        for i, key in enumerate(("dictate", "meeting")):
            tag = f"mode_{key}"
            hit = cv.create_rectangle(sx + 4 + i * half, sy + 4, sx + 4 + (i + 1) * half, sy + 38,
                                      fill="", outline="", tags=(tag,))
            self.mode_btns[key] = cv.create_text(sx + 4 + i * half + half // 2, sy + 21, font=self.f_btn,
                                                 fill=C["muted"], tags=(tag,))
            cv.tag_bind(tag, "<Button-1>", lambda _e, k=key: self.choose_mode(k))
            cv.tag_bind(tag, "<Enter>", lambda _e: cv.configure(cursor="hand2"))
            cv.tag_bind(tag, "<Leave>", lambda _e: cv.configure(cursor=""))
            del hit

        # 4. The big button: the logo, with its wave drawn live --------------------------
        lx, ly = cw // 2 - LOGO_PX // 2, 134
        self.logo_box = (lx, ly)
        self._logo_shadow = None
        if "logo-ombra" in self._ui:          # soft shadow: the logo stands out of the window
            self._logo_shadow = cv.create_image(lx - 2 * UI_SHADOW, ly - 2 * UI_SHADOW,
                                                image=self._ui["logo-ombra"], anchor="nw")
        self.ring_item = cv.create_image(lx - RING_PAD, ly - RING_PAD, anchor="nw", state="hidden",
                                         tags=("logo",))
        logo = DATA / "logo-tasto.png"
        if logo.exists():
            try:
                self._logo = tk.PhotoImage(file=str(logo))
                self.logo_item = cv.create_image(lx, ly, image=self._logo, anchor="nw", tags=("logo",))
            except tk.TclError:
                pass
        s = LOGO_PX / 512
        self.wave_items = [cv.create_line(0, 0, 1, 1, fill=colour, width=max(1.0, w * s), smooth=True,
                                          capstyle="round", joinstyle="round", tags=("logo", "wave"))
                           for w, colour in WAVE_LAYERS]
        self._draw_wave()
        cv.tag_bind("logo", "<ButtonPress-1>", lambda _e: cv.move("logo", 0, 2))      # pressed in
        cv.tag_bind("logo", "<ButtonRelease-1>", lambda _e: (cv.move("logo", 0, -2), self.press_logo()))
        cv.tag_bind("logo", "<Enter>", lambda _e: cv.configure(cursor="hand2"))
        cv.tag_bind("logo", "<Leave>", lambda _e: cv.configure(cursor=""))

        # Status under the button ---------------------------------------------------------
        self.status_item = cv.create_text(cw // 2, 336, anchor="n", font=self.f_status, fill=C["ink"])
        self.engine_item = cv.create_text(cw // 2, 363, anchor="n", font=self.f_small, fill=C["muted"],
                                          width=W, justify="center")
        # Percentage while a model is downloaded or loaded (hidden otherwise)
        # Download / loading: an orange ring that fills up around the percentage, where the logo is
        pcx, pcy = cw // 2, ly + LOGO_PX // 2
        r = 70
        self.pct_items = [
            cv.create_oval(pcx - r - 9, pcy - r - 9, pcx + r + 9, pcy + r + 9, fill=C["well"], outline="",
                           state="hidden"),
            cv.create_oval(pcx - r, pcy - r, pcx + r, pcy + r, outline=self._dim(C["progress"], 0.22), width=10,
                           state="hidden"),
            cv.create_arc(pcx - r, pcy - r, pcx + r, pcy + r, start=90, extent=0, style="arc",
                          outline=self._dim(C["progress"], 0.45), width=16, state="hidden"),   # soft glow
            cv.create_arc(pcx - r, pcy - r, pcx + r, pcy + r, start=90, extent=0, style="arc",
                          outline=C["progress"], width=10, state="hidden"),
        ]
        self.pct_item = cv.create_text(pcx, pcy - 4, anchor="center", font=(brand, 30, "bold"), fill=C["ink"],
                                       state="hidden")
        self.pct_sub = cv.create_text(pcx, pcy + 26, anchor="center", font=self.f_caps, fill=C["progress"],
                                      state="hidden")
        self._pct_shown = False

        # While listening: disc, rings, bars (hidden until a recording starts) -----------------
        self.listen_centre = (cw // 2, ly + LOGO_PX // 2)
        self.levels = [0.0] * BARS          # newest in the middle, older ones towards the sides
        self.level = 0.0
        self.rec_started = 0.0
        self._listen_items(cw)

        # 5. Last text, in a sunken panel -------------------------------------------------
        self.last_title = cv.create_text(x0 + 2, 396, anchor="nw", font=self.f_caps, fill=C["muted"])
        self.box_items = [self.last_title]
        if "well-text" in self._ui:
            self.box_items.append(cv.create_image(x0 - UI_SHADOW, 414 - UI_SHADOW, image=self._ui["well-text"],
                                                  anchor="nw"))
        self.text = tk.Text(cv, height=5, wrap="word", relief="flat", bg=C["well"], fg=C["ink"],
                            insertbackground=C["ink"], font=(sans, 11), padx=6, pady=4,
                            highlightthickness=0, bd=0)
        self.box_items.append(cv.create_window(x0 + 8, 420, window=self.text, anchor="nw", width=W - 16, height=100))
        self.text.configure(state="disabled")

        # 6. Copia, Note, Condividi: raised buttons (Vocabolario moved to the ⋯ menu) ---------
        gap = 10
        bw = (W - 2 * gap) // 3
        self.copy_btn, self.notes_btn, self.share_btn = (
            CanvasButton(self, "action", x0 + i * (bw + gap), 544, bw, 40, cmd, font=self.f_btn)
            for i, cmd in enumerate((self.copy_last, self.open_notes, self.show_share)))
        for b, key in ((self.copy_btn, "copy"), (self.notes_btn, "notes"), (self.share_btn, "share")):
            self._tip(b, key)

        # Footer: round ARTURO badge + "Powered by ARTURO Project Studio" -> credits ---------
        badge = DATA / "badge-arturo.png"
        self.powered_item = cv.create_text(cw // 2 + (BADGE_PX + 8) // 2, ch - 26, anchor="center",
                                           font=(sans, 8, "bold"), fill=C["arturo"], text=L("powered", "it"),
                                           tags=("powered",))
        if badge.exists():
            try:
                self._badge = tk.PhotoImage(file=str(badge))
                text_w = self.tkfont.Font(root, family=sans, size=8, weight="bold").measure(L("powered", "it"))
                bx = cw // 2 - (int(text_w) + BADGE_PX + 8) // 2
                cv.create_image(bx, ch - 26, image=self._badge, anchor="w", tags=("powered",))
            except (tk.TclError, TypeError, ValueError):
                pass
        cv.tag_bind("powered", "<Button-1>", lambda _e: self.show_credits())
        cv.tag_bind("powered", "<Enter>", lambda _e: (cv.itemconfigure(self.powered_item, fill=C["accent"]),
                                                      cv.configure(cursor="hand2")))
        cv.tag_bind("powered", "<Leave>", lambda _e: (cv.itemconfigure(self.powered_item, fill=C["arturo"]),
                                                      cv.configure(cursor="")))
        cup = DATA / "tazzina.png"
        self._cup = None
        if cup.exists():
            try:
                self._cup = tk.PhotoImage(file=str(cup))
            except tk.TclError:
                pass

        self.model = self.cfg["stt"].get("model", "parakeet-v3")
        self.model_var = tk.StringVar(value=self.model)
        self.relabel()
        root.protocol("WM_DELETE_WINDOW", self.close)
        threading.Thread(target=self._ensure_service, daemon=True).start()
        root.after(300, self.poll)
        root.after(AUTO_UPDATE_FIRST_MS, self._auto_update_tick)

    def _load_ui(self) -> dict:
        """The embossed images of data/ui (tools/make_reload.py); {} when missing (flat look)."""
        images = {}
        folder = DATA / "ui"
        for path in sorted(folder.glob("*.png")) if folder.is_dir() else ():
            try:
                images[path.stem] = self.tk.PhotoImage(file=str(path))
            except self.tk.TclError:
                pass
        return images

    def _place_thumb(self) -> None:
        """Slide the lit half of the switch under the chosen mode (a short animation)."""
        x = self.switch_xy[0]
        goal = x + (self.switch_half if self.mode == "meeting" else 0)
        cur = getattr(self, "thumb_x", x)
        d = goal - cur
        step = d if abs(d) < 2 else round(d * 0.45)
        if step:
            self.cv.move(self.thumb, step, 0)
            self.thumb_x = cur + step
            self.root.after(16, self._place_thumb)

    # ------------------------------------------------------------ logo wave --
    def _draw_wave(self) -> None:
        lx, ly = self.logo_box
        s = LOGO_PX / 512
        flat = [v for x, y in wave_points(self.amp, self.phase) for v in (lx + x * s, ly + y * s)]
        for item in self.wave_items:
            self.cv.coords(item, *flat)

    def _live(self) -> str:
        """"rec" while dictating or recording a meeting, "busy" while transcribing, "" idle."""
        st = self.status or {}
        if st.get("state") == "recording" or st.get("meeting"):
            return "rec"
        if st.get("state") in ("transcribing", "summarising"):
            return "busy"
        return ""

    def _animate(self) -> None:
        """About 25 frames a second while Parlà listens; the still logo otherwise."""
        self._anim_job = None
        live = self._live()
        st = self.status or {}
        if live == "rec":
            level = float(st.get("level") or 0.0)
            if st.get("meeting") and not level:    # older service or nobody speaking: a calm breathing wave
                target = 30.0 + 12.0 * math.sin(self.phase / 3)
            else:
                target = level_amplitude(level)
            speed = 0.55
        elif live == "busy":
            target, speed = 16.0, 0.25
        else:
            target, speed = WAVE_IDLE, 0.0
        self.amp += (target - self.amp) * 0.35
        self.phase = (self.phase + speed) % (2 * math.pi * 1000)
        self._show_listen(live == "rec")
        if live == "rec":
            self._draw_listen()
            st_now = self.status or {}
            if st_now and not self.flash and not (st_now.get("engine") != "ready" and st_now.get("engine_message")):
                self._set(self.engine_item, self._timer_line(st_now))
        if not live and abs(self.amp - WAVE_IDLE) < 0.5:
            self.amp, self.phase = WAVE_IDLE, 0.0
            self._draw_wave()
            return                                       # still: no timer until the next recording
        if not (live == "rec" and LISTEN_STYLE == "onda-larga"):
            self._draw_wave()
        self._anim_job = self.root.after(40, self._animate)

    # ------------------------------------------------------------- listening --
    def _listen_items(self, cw: int) -> None:
        """Create the listening view once, hidden: disc + rings (or radial bars) and the bars below."""
        cv = self.cv
        cx, cy = self.listen_centre
        t = ("listen", "logo")              # a click on it stops, like on the logo
        self.rings = [cv.create_oval(cx, cy, cx, cy, outline="", width=w, state="hidden", tags=t)
                      for w in (1, 3)]
        self.disc = cv.create_oval(cx - 56, cy - 56, cx + 56, cy + 56, fill="", outline="", state="hidden", tags=t)
        self.disc_glow = cv.create_oval(cx - 60, cy - 60, cx + 60, cy + 60, fill="", outline="", width=6,
                                        state="hidden", tags=t)
        cv.tag_raise(self.disc)
        self.disc_time = cv.create_text(cx, cy, text="", font=(self.f_status[0], 20, "bold"), fill=C["bg"],
                                        state="hidden", tags=t)
        n_radial = LOGO_BARS if LISTEN_STYLE == "logo-radiale" else RADIAL_BARS
        self.radial = [cv.create_line(cx, cy, cx, cy, fill="", width=3, capstyle="round", state="hidden", tags=t)
                       for _ in range(n_radial)]
        self.logo_path = rounded_square_path(cx, cy, LOGO_PX / 2 - 11 + LOGO_BAR_GAP, 34 + LOGO_BAR_GAP, LOGO_BARS)
        gap = 13
        x = cw // 2 - gap * (BARS - 1) // 2
        self.bars = [cv.create_line(x + i * gap, 460, x + i * gap, 460, fill="", width=5, capstyle="round",
                                    state="hidden", tags=("listen",)) for i in range(BARS)]

    def _listen_colour(self) -> str:
        return MOOD_RING.get((self.status or {}).get("face") or "", C["accent"])

    def _show_listen(self, on: bool) -> None:
        """Switch between the still window and the listening view."""
        if on == getattr(self, "_listening", False):
            return
        self._listening = on
        style = LISTEN_STYLE
        meeting = bool((self.status or {}).get("meeting"))
        cv = self.cv
        hide_logo = on and style in ("cerchio", "radiale")
        for item in cv.find_withtag("logo") if hasattr(cv, "find_withtag") else ():
            if item not in self._listen_set():
                cv.itemconfigure(item, state="hidden" if hide_logo else "normal")
        if hide_logo:
            cv.itemconfigure(self.ring_item, state="hidden")
        if self._logo_shadow is not None:
            cv.itemconfigure(self._logo_shadow, state="hidden" if hide_logo else "normal")
        show = "normal" if on else "hidden"
        for item in self.rings + [self.disc, self.disc_glow]:
            cv.itemconfigure(item, state=show if style in ("cerchio", "radiale") else "hidden")
        cv.itemconfigure(self.disc_time, state=show if style == "radiale" else "hidden")
        for item in self.radial:
            cv.itemconfigure(item, state=show if style in ("radiale", "logo-radiale") else "hidden")
        bars = on and not meeting and style in ("cerchio", "logo")
        for item in self.bars:
            cv.itemconfigure(item, state="normal" if bars else "hidden")
        for item in self.box_items:            # the bars take the place of the last text
            cv.itemconfigure(item, state="hidden" if bars else "normal")
        if style == "onda-larga":
            self._wide_colour = None
            for item, (w, colour) in zip(self.wave_items, WAVE_LAYERS):
                if on:      # across the window it is no button: a click beside the P never stops
                    cv.dtag(item, "logo")
                    cv.tag_raise(item)
                else:       # the logo's own wave again: its colours, and a click on it presses the P
                    cv.addtag_withtag("logo", item)
                    cv.itemconfigure(item, fill=colour, width=max(1.0, w * LOGO_PX / 512))
        if on:
            import time
            self.rec_started = time.monotonic()
            self.levels = [0.0] * BARS

    def _listen_set(self) -> set:
        return set(self.rings + [self.disc, self.disc_glow, self.disc_time] + self.radial)

    def _draw_listen(self) -> None:
        """One frame of the listening view: everything follows the voice level."""
        import random
        import time

        cv = self.cv
        st = self.status or {}
        raw = float(st.get("level") or 0.0)
        if st.get("meeting") and not raw and LISTEN_STYLE != "onda-larga":   # calm breathing
            raw = 0.03 + 0.02 * math.sin(self.phase / 2)
        target = min(1.0, raw / 0.12)
        self.level += (target - self.level) * (0.6 if target > self.level else 0.3)   # quick up, slower down
        v = self.level
        colour = self._listen_colour()
        dim = self._dim(colour, 0.45)
        cx, cy = self.listen_centre
        # bars: the newest value enters in the middle and moves outwards on both sides
        new = min(1.0, v ** 1.2 * random.uniform(0.35, 1.15)) if v > 0.03 else 0.0
        half = BARS // 2
        side = self.levels[half + 1:] if len(self.levels) > half else []
        side = [new] + side[:-1]
        self.levels = list(reversed(side)) + [new] + side
        for item, lv in zip(self.bars, self.levels):
            x = cv.coords(item)[0] if hasattr(cv.coords(item), "__getitem__") else 0
            h = 3 + 34 * lv
            cv.coords(item, x, 460 - h, x, 460 + h)
            cv.itemconfigure(item, fill=colour)
        style = LISTEN_STYLE
        if style == "onda-larga":
            lx, ly = self.logo_box
            wy = ly + WAVE_Y * LOGO_PX / 512
            wx = lx + WAVE_CENTRE * LOGO_PX / 512
            pts = wide_wave_points(wx, wy, float(max(self.cv.winfo_width(), 2 * cx)), v, self.phase)
            for item in self.wave_items:
                cv.coords(item, *pts)
            if colour != getattr(self, "_wide_colour", None):
                self._wide_colour = colour
                shades = ((self._dim(colour, 0.35), 9), (colour, 3.5), (mix(colour, "#ffffff", 0.75), 1.5))
                for item, (shade, width) in zip(self.wave_items, shades):
                    cv.itemconfigure(item, fill=shade, width=width)
        elif style == "logo-radiale":
            n = len(self.radial)
            for i, (item, (px, py, nx, ny)) in enumerate(zip(self.radial, self.logo_path)):
                a = 2 * math.pi * i / n
                wobble = 0.5 + 0.5 * math.sin(3 * a + self.phase * 1.7) * math.sin(5 * a - self.phase)
                ln = 3 + LOGO_BAR_MAX * v * (0.3 + 0.7 * abs(wobble)) * random.uniform(0.75, 1.0)
                cv.coords(item, px, py, px + nx * ln, py + ny * ln)
                cv.itemconfigure(item, fill=colour if ln > 7 else dim)
        elif style in ("cerchio", "radiale"):
            r_disc = 50 + 8 * v
            cv.coords(self.disc, cx - r_disc, cy - r_disc, cx + r_disc, cy + r_disc)
            cv.itemconfigure(self.disc, fill=colour if style == "cerchio" else self._dim(colour, 0.9))
            cv.coords(self.disc_glow, cx - r_disc - 4, cy - r_disc - 4, cx + r_disc + 4, cy + r_disc + 4)
            cv.itemconfigure(self.disc_glow, outline=self._dim(colour, 0.25))
            if style == "cerchio":
                for item, (base, grow, share) in zip(self.rings, ((86, 22, 0.35), (68, 12, 1.0))):
                    r = base + grow * v
                    cv.coords(item, cx - r, cy - r, cx + r, cy + r)
                    cv.itemconfigure(item, outline=colour if share == 1.0 else self._dim(colour, share))
            else:
                for item in self.rings:
                    cv.itemconfigure(item, outline="")
                secs = int(time.monotonic() - self.rec_started)
                cv.itemconfigure(self.disc_time, text=f"{secs // 60}:{secs % 60:02d}")
                for i, item in enumerate(self.radial):
                    a = 2 * math.pi * i / RADIAL_BARS
                    wobble = 0.5 + 0.5 * math.sin(3 * a + self.phase * 1.7) * math.sin(5 * a - self.phase)
                    ln = 6 + 34 * v * (0.35 + 0.65 * abs(wobble)) * random.uniform(0.8, 1.0)
                    r0 = 64
                    cv.coords(item, cx + r0 * math.cos(a), cy + r0 * math.sin(a),
                              cx + (r0 + ln) * math.cos(a), cy + (r0 + ln) * math.sin(a))
                    cv.itemconfigure(item, fill=colour if ln > 14 else dim)

    def _timer_line(self, st: dict) -> str:
        """'0:07 · premi per fermare', or the time with what is wrong with the voice."""
        import time

        ui = self.ui
        secs = int(time.monotonic() - self.rec_started) if self.rec_started else 0
        mood = st.get("face") or ""
        tail = L("mood_" + mood, ui) if mood in ("silent", "weak", "loud") else L("press_stop", ui)
        return f"{secs // 60}:{secs % 60:02d} · {tail}"

    def _start_animation(self) -> None:
        if self._anim_job is None:
            self._anim_job = self.root.after(40, self._animate)

    def _set_ring(self, colour: str) -> None:
        """Bright border around the logo while it listens ("" hides it)."""
        if colour == self.ring:
            return
        self.ring = colour
        name = next((k for k, v in C.items() if v == colour and f"anello-{k}" in self._ui), "")
        if not colour or not name:
            self.cv.itemconfigure(self.ring_item, state="hidden")
            return
        self.cv.itemconfigure(self.ring_item, image=self._ui[f"anello-{name}"], state="normal")

    @staticmethod
    def _dim(colour: str, share: float = 0.35) -> str:
        """``colour`` blended at ``share`` on the window background (Tk has no transparency)."""
        try:
            fg = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
            bg = [int(C["bg"][i:i + 2], 16) for i in (1, 3, 5)]
        except (ValueError, TypeError):
            return colour
        return "#" + "".join(f"{round(b + (f - b) * share):02x}" for f, b in zip(fg, bg))

    def press_logo(self) -> None:
        if self.mode == "meeting":
            self.run("meeting-toggle", "")
        else:
            self.run("toggle", "clipboard")

    def choose_mode(self, mode: str) -> None:
        """Dettatura | Riunione. While recording it switches without losing audio:
        a dictation becomes the start of a meeting; a meeting is saved and a dictation starts."""
        if mode == self.mode:
            return
        st = self.status or {}
        if st.get("state") in ("transcribing", "summarising"):
            self._flash(L("mode_busy", self.ui), 4000)
            return
        if st.get("state") == "recording" and not st.get("meeting") and mode == "meeting":
            self.run("switch-meeting", "")
            self._flash(L("switched_meeting", self.ui), 5000)
        elif st.get("meeting") and mode == "dictate":
            self.run("switch-dictation", "clipboard")
            self._flash(L("switched_dictation", self.ui), 5000)
        self.mode = mode
        self._mode_set_at = time.monotonic()
        self.relabel()

    # ---------------------------------------------------------------- menus --
    def _menu(self):
        return self.tk.Menu(self.root, tearoff=0, bg=C["panel"], fg=C["ink"], bd=0, relief="flat",
                            activebackground=C["accent"], activeforeground=C["accent_ink"],
                            selectcolor=C["accent"], font=self.f_body)

    def _popup(self, menu, widget) -> None:
        try:
            menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height() + 2)
        finally:
            try:
                menu.grab_release()
            except self.tk.TclError:
                pass

    def show_language_menu(self) -> None:
        menu = self._menu()
        for code, label in LANGUAGES:
            menu.add_radiobutton(label=label, value=code, variable=self.lang_var,
                                 command=lambda c=code: self.choose_language(c))
        self._popup(menu, self.lang_btn)

    def build_menu(self):
        """The ⋯ menu: everything that is not needed every day."""
        ui = self.ui
        menu = self._menu()
        menu.add_command(label=L("settings", ui), command=lambda: open_path(config.ensure_user_config()))
        prec = self._menu()
        for model, key in PRECISION:
            prec.add_radiobutton(label=L(key, ui), value=model, variable=self.model_var,
                                 command=lambda m=model: self.choose_model(m))
        menu.add_cascade(label=L("menu_precision", ui), menu=prec)
        menu.add_command(label=L("vocab", ui), command=self.open_vocab)
        menu.add_command(label=L("copy_notes", ui), command=self.copy_last_notes)
        menu.add_separator()
        menu.add_command(label=L("doctor", ui), command=self.doctor)
        menu.add_command(label=L("log", ui), command=lambda: open_path(log_path()))
        menu.add_command(label=L("help_menu", ui), command=self.show_help)
        menu.add_command(label=f"{L('updates', ui)} · v{__version__}", command=self.check_updates)
        from . import updates
        self.auto_upd_var = self.tk.BooleanVar(value=updates.auto_enabled(self.cfg))
        menu.add_checkbutton(label=L("upd_auto", ui), variable=self.auto_upd_var, command=self.toggle_auto_updates)
        menu.add_separator()
        menu.add_command(label=L("coffee", ui), command=self.donate, foreground=C["gold"],
                         **({"image": self._cup, "compound": "left"} if self._cup is not None else {}))
        return menu

    def show_menu(self) -> None:
        self._popup(self.build_menu(), self.menu_btn)

    def close(self) -> None:
        self.root.destroy()

    def _show_progress(self, pct, kind: str = "") -> None:
        """The percentage inside an orange ring that fills up, in place of the logo (Giorgio's choice)."""
        cv = self.cv
        on = pct is not None
        if on != self._pct_shown:
            self._pct_shown = on
            for item in cv.find_withtag("logo") if hasattr(cv, "find_withtag") else ():
                if item not in self._listen_set():
                    cv.itemconfigure(item, state="hidden" if on else "normal")
            if not on:
                cv.itemconfigure(self.ring_item, state="hidden")
                self.ring = ""
            if self._logo_shadow is not None:
                cv.itemconfigure(self._logo_shadow, state="hidden" if on else "normal")
            for item in self.pct_items + [self.pct_item, self.pct_sub]:
                cv.itemconfigure(item, state="normal" if on else "hidden")
        if not on:
            return
        pct = max(0, min(100, int(pct)))
        extent = -359.9 * pct / 100          # clockwise from the top
        for item in self.pct_items[2:]:
            cv.itemconfigure(item, extent=extent)
        cv.itemconfigure(self.pct_item, text=f"{pct}%")
        cv.itemconfigure(self.pct_sub, text=L("pct_" + kind, self.ui) if kind in ("downloading", "loading") else "")

    def choose_model(self, model: str) -> None:
        if model == self.model:
            return
        st = self.status or {}
        if st.get("engine") in ("installing", "downloading", "loading"):
            self._flash(L("model_wait", self.ui))
            self.model_var.set(self.model)
            return
        self.model = model
        self.model_var.set(model)
        self.relabel()
        self.run("model", model)

    def _flash(self, text: str, ms: int = 6000) -> None:
        """Short message under the status (errors, please-wait...)."""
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
            win = tk.Toplevel(self.root)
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

    def _button(self, parent, command, small=False, accent=False):
        tk = self.tk
        bg, fg = C["panel"], (C["gold"] if accent else C["ink"])
        b = tk.Label(parent, font=self.f_small if small else self.f_btn, bg=bg, fg=fg, cursor="hand2",
                     padx=10, pady=5 if small else 8, highlightthickness=1, highlightbackground=C["line"])
        b.bind("<Enter>", lambda _e: b.configure(bg=C["hover"], highlightbackground=C["accent"]))
        b.bind("<Leave>", lambda _e: b.configure(bg=bg, highlightbackground=C["line"]))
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
        lang = self.lang_var.get()
        self.lang_btn.configure(text=f"{dict(LANGUAGES).get(lang, lang)}  ▾")
        # thin flag under the language button
        x, y = PAD + W - 42 - 10 - 128 + 12, 50
        for item, (colour, share) in zip(self.lang_flag, MINI_FLAGS.get(lang, ())):
            w = round(104 * share)
            cv.coords(item, x, y, x + w, y + 2)
            cv.itemconfigure(item, fill=colour)
            x += w
        for key, item in self.mode_btns.items():
            active = key == self.mode
            cv.itemconfigure(item, text=L("mode_" + key, ui), fill=C["accent_ink"] if active else C["muted"])
        self._place_thumb()
        cv.itemconfigure(self.last_title, text=L("last", ui))
        self.copy_btn.configure(text=L("open_notes_file" if self.box_file else "copy", ui))
        self.notes_btn.configure(text=L("notes_short", ui))
        self.share_btn.configure(text=L("share", ui))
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

    def _restart_service(self) -> None:
        self.results.put(("started", restart_stale_service()))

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
            if kind == "status":
                self.show_status(value)
            elif kind == "error":
                self._flash(f"{L('engine', self.ui)}: {value}")
            elif isinstance(value, dict) and not value.get("ok", True):
                self._flash(str(value.get("error") or "?"))
        if not self.busy:
            self.busy = True
            threading.Thread(target=self._fetch_status, daemon=True).start()
        self.root.after(150 if self._live() == "rec" else 700, self.poll)   # the wave follows the voice

    def _steady_mood(self, st: dict) -> str:
        """The voice mood the window shows changes only when the new one lasts (MOOD_SETTLE s)
        and the old one has been on screen for a while (MOOD_HOLD s): no blinking colours or texts."""
        import time

        raw = st.get("face") or ""
        now = time.monotonic()
        live = st.get("state") == "recording" or bool(st.get("meeting"))
        shown = getattr(self, "_mood_shown", None)
        if not live or shown is None or raw in ("thinking", "doubt"):
            self._mood_shown, self._mood_since, self._mood_cand, self._mood_cand_since = raw, now, raw, now
            return raw
        if raw != self._mood_cand:
            self._mood_cand, self._mood_cand_since = raw, now
        if (raw != shown and now - self._mood_cand_since >= MOOD_SETTLE
                and now - self._mood_since >= MOOD_HOLD):
            self._mood_shown, self._mood_since = raw, now
        return self._mood_shown

    def _steady_label(self, label: str) -> str:
        """A status line stays at least LABEL_HOLD s, so a quick "Trascrivo…" is readable;
        starting to listen is shown at once."""
        import time

        now = time.monotonic()
        shown = getattr(self, "_label_shown", None)
        if (shown is not None and label != shown and label not in ("recording", "meeting")
                and now - self._label_since < LABEL_HOLD):
            if not getattr(self, "_label_job", None) and hasattr(self, "root"):
                def again():
                    self._label_job = None
                    if self.status is not None:
                        self.show_status(self.status, refresh_only=True)
                self._label_job = self.root.after(int((LABEL_HOLD - (now - self._label_since)) * 1000) + 20, again)
            return shown
        if label != shown:
            self._label_shown, self._label_since = label, now
        return label

    def _hint(self, st: dict) -> str:
        """Line under the status: what to do now, or how the voice arrives."""
        ui = self.ui
        mood = st.get("face") or ""
        if st.get("state") == "recording" and mood in ("silent", "weak", "loud"):
            return L("mood_" + mood, ui)
        if mood == "doubt" and st.get("state") == "idle":
            return L("mood_doubt", ui)
        if self.mode == "meeting":
            return L("hint_meeting_rec" if st.get("meeting") else "hint_meeting", ui)
        return L("hint_dictate_rec" if st.get("state") == "recording" else "hint_dictate", ui)

    def show_status(self, st: dict | None, refresh_only: bool = False) -> None:
        ui = self.ui
        if (st is not None and not refresh_only and st.get("version") != __version__
                and not st.get("meeting") and st.get("state", "idle") == "idle"
                and not getattr(self, "_restarting", False)):
            # The service still running is from the Parlà before the update: restart it once,
            # so the new engine (Parakeet) is installed and downloaded with its percentage.
            self._restarting = True
            self._set(self.status_item, L("starting", ui), C["ink"])
            threading.Thread(target=self._restart_service, daemon=True).start()
            return
        if st is not None and not refresh_only:
            st = dict(st, face=self._steady_mood(st))
        if not refresh_only:
            self.status = st
        if st is None:
            self._set(self.status_item, L("offline" if self.status is None and not refresh_only else "starting", ui)
                      if not refresh_only else L("starting", ui), C["rec"] if not refresh_only else C["ink"])
            self._set(self.engine_item, self.flash or "")
            self._set_ring("")
            self._show_progress(None)
            return
        state = st.get("state", "idle")
        recent = time.monotonic() - getattr(self, "_mode_set_at", 0.0) < 2.0   # a switch on its way
        if st.get("meeting") and self.mode != "meeting" and not recent:      # a meeting started from elsewhere
            self.mode = "meeting"
            self.relabel()
            return
        if (state == "recording" and not st.get("meeting") and self.mode == "meeting"
                and not recent):                                              # dictation started from elsewhere
            self.mode = "dictate"
            self.relabel()
            return
        label = self._steady_label("meeting" if st.get("meeting") and state == "idle" else state)
        self._set(self.status_item, L(label, ui) if label in LABELS else label,
                  MOOD_RING.get(st.get("face") or "", C["accent"]) if label in ("recording", "meeting")
                  else C["ink"])
        live = self._live()
        self._set_ring(MOOD_RING.get(st.get("face") or "", C["accent"])
                       if live == "rec" and LISTEN_STYLE == "logo"
                       else (C["line"] if live == "busy" else ""))
        if live:
            self._start_animation()
        msg = st.get("engine_message") or ""
        self._show_progress(st.get("progress") if st.get("engine") in ("downloading", "loading") else None,
                            st.get("engine") or "")
        if st.get("engine") != "ready" and msg:
            self._set(self.engine_item, short_line(f"{L('engine', ui)}: {msg}"))
        elif live == "rec" and not self.flash:
            pass                # while it listens, the timer line (see _animate) owns this row: no flicker
        elif self.flash:
            self._set(self.engine_item, self.flash)
        elif st.get("notice"):
            self._set(self.engine_item, st["notice"])
        elif st.get("last_error") and state == "idle":
            self._set(self.engine_item, short_line(st["last_error"]))
        else:
            self._set(self.engine_item, self._hint(st))
        if st.get("model") in dict(PRECISION) and st["model"] != self.model:
            self.model = st["model"]
            self.model_var.set(self.model)
        if st.get("language") in dict(LANGUAGES) and st["language"] != self.lang_var.get():
            self.lang_var.set(st["language"])
            self.relabel()
            return
        self._fill_box(st)

    def _set(self, item, text: str, colour: str | None = None) -> None:
        self.cv.itemconfigure(item, text=text)
        if colour:
            self.cv.itemconfigure(item, fill=colour)

    def _clipboard(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    # ------------------------------------------------------------- share --
    def _share_item(self) -> tuple[str, str, Path | None]:
        """(subject, text, file) of what the box shows: the meeting notes or the last text."""
        text = self.text.get("1.0", "end-1c").strip()
        if self.box_file and not (self.status or {}).get("meeting"):
            md = Path(self.box_file)
            files = [md.with_suffix(s) for s in (".pdf", ".docx")] + [md]
            doc = next((f for f in files if f.exists()), None)
            subject = f"{APP_NAME}: " + md.stem.replace("_", " ")
            return subject, text, doc
        return APP_NAME, text, None

    def show_share(self) -> None:
        subject, text, doc = self._share_item()
        if not text and doc is None:
            self._flash(L("share_nothing", self.ui), 4000)
            return
        ui = self.ui
        menu = self._menu()
        menu.add_command(label=L("share_email", ui), command=lambda: self.share_email(subject, text, doc))
        if text:
            menu.add_command(label=L("share_copy_text", ui), command=lambda: (self._clipboard(text),
                                                                             self._flash(L("copied", ui), 3000)))
        if doc is not None:
            menu.add_command(label=L("share_copy_file", ui), command=lambda: self.share_copy_file(doc))
            menu.add_command(label=L("share_folder", ui),
                             command=lambda: threading.Thread(target=show_in_folder, args=(doc,), daemon=True).start())
        self._popup(menu, self.share_btn)

    def share_email(self, subject: str, text: str, doc: Path | None) -> None:
        """The user's mail program, with the text in the message and the notes attached."""
        cmd = share_email_command(subject, text, doc)
        if cmd is None:
            if text:
                self._clipboard(text)
            self._flash(L("share_no_mail", self.ui), 6000)
            return
        try:
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            if text:
                self._clipboard(text)
            self._flash(L("share_no_mail", self.ui), 6000)

    def share_copy_file(self, doc: Path) -> None:
        """Put the file itself on the clipboard (file managers, Telegram, WhatsApp web... paste it)."""
        if copy_file_to_clipboard(doc):
            self._flash(L("share_copied_file", self.ui), 4000)
        else:
            self._clipboard(str(doc))
            self._flash(L("share_copied_file", self.ui), 4000)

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
        elif state in ("recording", "transcribing") and "live_text" in st:   # live dictation text
            title, file = L("box_now", ui), ""
            text = st.get("live_text") or L("live_dictation", ui)
        elif st.get("last_kind") == "meeting" and st.get("last_notes"):
            title, file = L("box_meeting", ui), st["last_notes"]
            text = st.get("last_notes_preview") or L("meeting_empty", ui)
        else:
            title, file, text = L("last", ui), "", st.get("last_text") or ""
        self.cv.itemconfigure(self.last_title, text=title)
        if file != self.box_file:
            self.box_file = file
            self.copy_btn.configure(text=L("open_notes_file" if file else "copy", ui))
        if text != self.text.get("1.0", "end-1c"):
            try:
                at_end = float(self.text.yview()[1]) >= 0.99
            except (TypeError, ValueError, IndexError, self.tk.TclError):
                at_end = True
            self.text.configure(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("1.0", text)
            self.text.configure(state="disabled")
            if (st.get("meeting") or state == "recording") and at_end:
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

    # ------------------------------------------------------------ updates --
    def toggle_auto_updates(self) -> None:
        on = bool(self.auto_upd_var.get())
        self.cfg.setdefault("updates", {})["auto"] = on
        try:
            config.save_value("updates", "auto", "true" if on else "false")
        except OSError:
            pass

    def _auto_update_tick(self) -> None:
        """Every hour: if automatic updates are on and a month has passed, look for a new release."""
        from . import updates

        self.root.after(AUTO_UPDATE_EVERY_MS, self._auto_update_tick)
        if updates.auto_enabled(self.cfg) and updates.due(updates.load_state()):
            self.check_updates(manual=False)

    def check_updates(self, manual: bool = True) -> None:
        """Ask GitHub for the latest release; a newer one is downloaded, checked and offered."""
        from . import distro, update_helper, updates

        if getattr(self, "_upd_busy", False):
            return
        self._upd_busy = True
        if manual:
            self._flash(L("upd_checking", self.ui), 8000)

        def say(msg, ms=6000):
            self.root.after(0, lambda: self._flash(msg, ms))

        def work():
            try:
                rel = updates.release()
                updates.save_state(last_check=time.time())
                version = rel["version"]
                if not updates.is_newer(version):
                    if manual:
                        say(L("upd_none", self.ui, v=__version__))
                    return
                if not manual and updates.load_state().get("skipped") == version:
                    return
                fam = distro.family()
                if not installed_from_package() or updates.package_name(version, fam) is None:
                    # from source / a Linux without a package: tell, and open the page only on a click
                    if manual:
                        say(L("upd_new", self.ui, v=version))
                        self.root.after(0, lambda: open_path(rel["url"]))
                    elif updates.load_state().get("told") != version:
                        updates.save_state(told=version)
                        say(L("upd_available", self.ui, v=version), 12000)
                    return
                if not manual and fam == distro.DEBIAN and update_helper.available():
                    # Debian: installed silently by the root helper, which downloads and checks it itself
                    self.root.after(0, lambda: self._silent_update(version))
                    return
                if manual:
                    say(L("upd_downloading", self.ui, v=version), 15000)
                path = updates.download(rel, fam)
                sha = hashlib.sha256(path.read_bytes()).hexdigest()    # the file just checked
                self.root.after(0, lambda: self._offer_update(version, path, fam, sha))
            except updates.UpdateError as exc:
                if manual:
                    say(L("upd_norepo", self.ui) if str(exc) == "no repository configured"
                        else L("upd_error", self.ui, e=str(exc)[:80]))
                else:
                    log_line(f"automatic update check: {exc}")
            except Exception as exc:  # noqa: BLE001 - never leave "Downloading…" on screen
                log_line(f"update check failed: {exc!r}")
                if manual:
                    say(L("upd_error", self.ui, e=str(exc)[:80]))
            finally:
                self._upd_busy = False
        threading.Thread(target=work, daemon=True).start()

    def _offer_update(self, version: str, path, fam: str, sha: str, retry: bool = False) -> None:
        """Ask before installing; never in the middle of a dictation or a meeting."""
        from . import updates

        if getattr(self, "_upd_waiting", False) and not retry:
            return                                   # already waiting for the end of a recording
        if self._live():
            self._upd_waiting = True
            self.root.after(60_000, lambda: self._offer_update(version, path, fam, sha, retry=True))
            return
        self._upd_waiting = False
        if getattr(self, "_upd_win", None) is not None:
            self._upd_win.lift()
            return
        tk, ui = self.tk, self.ui
        win = self._upd_win = tk.Toplevel(self.root, bg=C["bg"])
        win.title(APP_NAME)
        win.transient(self.root)
        win.resizable(False, False)
        tk.Label(win, text=L("upd_ready_title", ui, v=version), bg=C["bg"], fg=C["ink"],
                 font=self.f_status).pack(padx=24, pady=(20, 6))
        tk.Label(win, text=L("upd_ready_body", ui), bg=C["bg"], fg=C["muted"], justify="center",
                 font=self.f_small).pack(padx=24, pady=(0, 14))
        row = tk.Frame(win, bg=C["bg"])
        row.pack(padx=20, pady=(0, 18))

        def close():
            self._upd_win = None
            win.destroy()

        def install():
            close()
            self._install_update(version, path, fam, sha)

        def skip():
            updates.save_state(skipped=version)
            close()

        for key, cmd, accent in (("upd_install", install, True), ("upd_later", close, False),
                                 ("upd_skip", skip, False)):
            tk.Button(row, text=L(key, ui), command=cmd, relief="flat", bd=0, padx=14, pady=6,
                      bg=C["accent"] if accent else C["panel"], fg=C["bg"] if accent else C["ink"],
                      activebackground=C["accent"] if accent else C["line"],
                      activeforeground=C["bg"] if accent else C["ink"],
                      highlightthickness=0).pack(side="left", padx=5)
        win.protocol("WM_DELETE_WINDOW", close)
        try:                                   # centred over the Parlà window
            win.update_idletasks()
            x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_reqwidth()) // 2
            y = self.root.winfo_rooty() + 140
            win.geometry(f"+{max(0, x)}+{max(0, y)}")
            win.lift()
        except tk.TclError:
            pass

    def _install_update(self, version: str, path, fam: str, sha: str) -> None:
        from . import updates

        self._flash(L("upd_installing", self.ui), 120_000)

        try:
            by_hand = "sudo " + " ".join(updates.installer(fam) + [str(path)])
        except updates.UpdateError:
            by_hand = str(path)

        def work():
            ok = False
            try:
                cmd = updates.install_command(path, fam, sha)
                if shutil.which("pkexec"):
                    ok = subprocess.run(cmd, stdin=subprocess.DEVNULL, check=False).returncode == 0
            except (OSError, updates.UpdateError) as exc:
                log_line(f"update install: {exc}")
            if ok:
                self.root.after(0, lambda: self._restart_after_update(version))
            else:
                self.root.after(0, lambda: self._flash(L("upd_failed", self.ui, cmd=by_hand), 20_000))
        threading.Thread(target=work, daemon=True).start()

    def _silent_update(self, version: str, retry: bool = False) -> None:
        """Debian: install the new release without asking (Giorgio, 18/12/2026), never in the
        middle of a dictation or a meeting; the root helper fetches and checks it itself."""
        from . import update_helper

        if getattr(self, "_upd_waiting", False) and not retry:
            return
        if self._live() or getattr(self, "_upd_busy", False):
            self._upd_waiting = True
            self.root.after(60_000, lambda: self._silent_update(version, retry=True))
            return
        self._upd_waiting = False
        self._upd_busy = True

        def work():
            code, err = -1, ""
            try:
                done = subprocess.run(["pkexec", update_helper.HELPER], stdin=subprocess.DEVNULL,
                                      capture_output=True, text=True, check=False)
                code, err = done.returncode, done.stderr.strip()[:300]
            except OSError as exc:
                err = str(exc)
            finally:
                self._upd_busy = False
            if code == 0:
                self.root.after(0, lambda: self._restart_after_update(version))
            elif code not in (update_helper.NOTHING_NEW, update_helper.TOO_SOON):
                log_line(f"silent update failed ({code}): {err}")
                self.root.after(0, lambda: self._flash(L("upd_available", self.ui, v=version), 12000))
        threading.Thread(target=work, daemon=True).start()

    def _restart_after_update(self, version: str) -> None:
        """The package stopped the old service; start the new window (and with it the service)."""
        from .platforms import parla_command

        if self._live():          # a recording started meanwhile: restart when it is over
            self.root.after(30_000, lambda: self._restart_after_update(version))
            return
        self._flash(L("upd_done", self.ui, v=version), 5000)
        cmd = parla_command() + ["gui"]
        try:
            subprocess.Popen(["sh", "-c", 'sleep 2; exec "$@"', "parla-restart"] + cmd,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError:
            return
        self.root.after(800, self.close)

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
            self.root.after(0, lambda: (box.delete("1.0", "end"), box.insert("1.0", out.stdout + out.stderr)))
        threading.Thread(target=work, daemon=True).start()

    def show_help(self) -> None:
        tk = self.tk
        lang = self.lang_var.get() if self.lang_var.get() in HELP else ("fr" if self.ui == "fr" else "it")
        title, body = HELP[lang]
        win = tk.Toplevel(self.root)
        win.title(f"{APP_NAME} — {title}")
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
        box = tk.Text(win, width=88, height=34, wrap="word", relief="flat", bg=C["bg"], fg=C["ink"],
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
        pad = {"padx": 20, "anchor": "w"}
        art = DATA / "crediti.png"
        if art.exists():
            try:
                self._credits_img = tk.PhotoImage(file=str(art))
                tk.Label(win, image=self._credits_img, bg=C["bg"], bd=0).pack(padx=20, pady=(20, 10))
            except tk.TclError:
                pass

        def text(value, colour=C["muted"], font=None, top=2):
            tk.Label(win, text=value, font=font or self.f_small, bg=C["bg"], fg=colour, justify="left",
                     wraplength=560).pack(pady=(top, 0), **pad)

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
        head("credits_support_h")

        def link(key, action):
            lbl = tk.Label(win, text=L(key, ui), font=(self.f_small[0], 10, "underline"), bg=C["bg"],
                           fg=C["accent"], cursor="hand2", justify="left")
            lbl.pack(pady=(2, 0), **pad)
            lbl.bind("<Button-1>", lambda _e: action())

        link("credits_coffee_link", self.donate)
        link("credits_youtube_link", lambda: open_path(YOUTUBE_URL))
        head("credits_system_h")
        info = self.system_info()
        text(info)

        row = tk.Frame(win, bg=C["bg"])
        row.pack(fill="x", padx=20, pady=16)
        coffee = self._button(row, small=True, command=self.donate, accent=True)
        coffee.configure(text=L("coffee", ui))
        if self._cup is not None:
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
