package ca.arturo.parla

/** Words of the app in Italian, French and English (as on the desktop, src/parla/i18n.py). */
object I18n {
    /** Language used for texts: Québec French -> French. */
    fun base(code: String): String = if (code == "qc") "fr" else code

    private val M: Map<String, Map<String, String>> = mapOf(
        "ready" to tr("Pronto", "Prêt", "Ready"),
        "hint_dictation" to tr(
            "Premi il logo, parla, premi di nuovo: il testo va negli appunti.",
            "Touche le logo, parle, touche encore : le texte va dans le presse-papiers.",
            "Tap the logo, speak, tap again: the text goes to the clipboard."),
        "hint_meeting" to tr(
            "Premi il logo per registrare la riunione dal microfono, di nuovo per fermarla.",
            "Touche le logo pour enregistrer la réunion au micro, encore pour l'arrêter.",
            "Tap the logo to record the meeting from the microphone, again to stop."),
        "listening" to tr("Ti ascolto…", "Je t'écoute…", "Listening…"),
        "transcribing" to tr("Trascrivo…", "Je transcris…", "Transcribing…"),
        "copied" to tr("Testo copiato negli appunti", "Texte copié dans le presse-papiers", "Text copied to the clipboard"),
        "too_short" to tr("Registrazione troppo breve", "Enregistrement trop court", "Recording too short"),
        "nothing_heard" to tr("Non ho sentito niente", "Je n'ai rien entendu", "Nothing heard"),
        "no_mic" to tr(
            "Parlà ha bisogno del microfono: consentilo nelle impostazioni del telefono.",
            "Parlà a besoin du micro : autorise-le dans les réglages du téléphone.",
            "Parlà needs the microphone: allow it in the phone settings."),
        "mic_busy" to tr(
            "Il microfono è occupato da un'altra app.",
            "Le micro est occupé par une autre app.",
            "The microphone is busy in another app."),
        "model_missing" to tr(
            "Serve il modello vocale Parakeet (490 MB, una volta sola). Usa il Wi-Fi.",
            "Il faut le modèle vocal Parakeet (490 Mo, une seule fois). Utilise le Wi-Fi.",
            "Parlà needs the Parakeet speech model (490 MB, only once). Use Wi-Fi."),
        "download" to tr("Scarica il modello", "Télécharger le modèle", "Download the model"),
        "downloading" to tr("Scarico il modello Parakeet… {pct}%", "Je télécharge le modèle Parakeet… {pct} %", "Downloading the Parakeet model… {pct}%"),
        "downloading_plain" to tr("Scarico il modello Parakeet…", "Je télécharge le modèle Parakeet…", "Downloading the Parakeet model…"),
        "unpacking" to tr("Preparo il modello…", "Je prépare le modèle…", "Preparing the model…"),
        "download_failed" to tr("Download non riuscito: {err}", "Échec du téléchargement : {err}", "Download failed: {err}"),
        "download_net" to tr(
            "Non riesco a raggiungere internet: controlla il Wi-Fi e riprova.",
            "Je n'arrive pas à joindre internet : vérifie le Wi-Fi et réessaie.",
            "Cannot reach the internet: check the Wi-Fi and try again."),
        "update_available" to tr("È disponibile Parlà {ver}.", "Parlà {ver} est disponible.", "Parlà {ver} is available."),
        "update_button" to tr("Aggiorna", "Mettre à jour", "Update"),
        "update_downloading" to tr("Scarico l'aggiornamento…", "Je télécharge la mise à jour…", "Downloading the update…"),
        "update_confirm" to tr("Conferma l'installazione nella finestra di Android.", "Confirme l'installation dans la fenêtre d'Android.", "Confirm the install in Android's window."),
        "update_failed" to tr("Aggiornamento non riuscito: {err}", "Échec de la mise à jour : {err}", "Update failed: {err}"),
        "update_none" to tr("Hai già l'ultima versione ({ver}).", "Tu as déjà la dernière version ({ver}).", "You already have the latest version ({ver})."),
        "update_check" to tr("Controlla aggiornamenti", "Vérifier les mises à jour", "Check for updates"),
        "update_auto" to tr("Aggiornamenti automatici", "Mises à jour automatiques", "Automatic updates"),
        "update_allow" to tr(
            "Per aggiornarsi, Parlà deve poter installare app: consentilo nella schermata che si apre, poi premi di nuovo Aggiorna.",
            "Pour se mettre à jour, Parlà doit pouvoir installer des apps : autorise-le dans l'écran qui s'ouvre, puis touche encore Mettre à jour.",
            "To update itself, Parlà must be allowed to install apps: allow it on the screen that opens, then tap Update again."),
        "update_test_build" to tr(
            "Questa è una versione di prova con un'altra firma: disinstallala e installa l'APK della release una volta, poi gli aggiornamenti arrivano da soli.",
            "Ceci est une version d'essai avec une autre signature : désinstalle-la et installe une fois l'APK de la release, puis les mises à jour arrivent toutes seules.",
            "This is a test build with another signature: uninstall it and install the release APK once, then updates come by themselves."),
        "update_bad_hash" to tr(
            "il file scaricato è rovinato o diverso da quello pubblicato.",
            "le fichier téléchargé est abîmé ou différent de celui publié.",
            "the downloaded file is damaged or not the one published."),
        "update_bad_file" to tr("il file non è un aggiornamento di Parlà.", "le fichier n'est pas une mise à jour de Parlà.", "the file is not a Parlà update."),
        "update_not_newer" to tr("la versione pubblicata non è più nuova di questa.", "la version publiée n'est pas plus récente que celle-ci.", "the published version is not newer than this one."),
        "update_bad_sig" to tr(
            "il file non è firmato con la chiave di Parlà, quindi non lo installo.",
            "le fichier n'est pas signé avec la clé de Parlà, je ne l'installe donc pas.",
            "the file is not signed with Parlà's key, so it is not installed."),
        "update_install_failed" to tr("Android non ha installato l'aggiornamento.", "Android n'a pas installé la mise à jour.", "Android did not install the update."),
        "update_server" to tr("GitHub non ha dato il file: riprova più tardi.", "GitHub n'a pas donné le fichier : réessaie plus tard.", "GitHub did not give the file: try again later."),
        "update_generic" to tr("qualcosa è andato storto, riprova più tardi.", "quelque chose s'est mal passé, réessaie plus tard.", "something went wrong, try again later."),
        "update_install" to tr("Installa", "Installer", "Install"),
        "update_after_meeting" to tr(
            "L'aggiornamento è pronto: te lo faccio installare quando la riunione è finita.",
            "La mise à jour est prête : je te la fais installer quand la réunion est finie.",
            "The update is ready: you can install it when the meeting is over."),
        "update_tap_confirm" to tr("Tocca per installare l'aggiornamento di Parlà.", "Touche pour installer la mise à jour de Parlà.", "Tap to install the Parlà update."),
        "update_busy" to tr(
            "Aggiorna quando la riunione o lo scaricamento del modello sono finiti.",
            "Mets à jour quand la réunion ou le téléchargement du modèle sont terminés.",
            "Update once the meeting or the model download has finished."),
        "loading" to tr("Carico il modello vocale in memoria…", "Je charge le modèle vocal en mémoire…", "Loading the speech model into memory…"),
        "engine_ready" to tr("Motore vocale pronto", "Moteur vocal prêt", "Speech engine ready"),
        "engine_error" to tr("Il motore vocale non parte: {err}", "Le moteur vocal ne démarre pas : {err}", "The speech engine does not start: {err}"),
        "dictation" to tr("Dettatura", "Dictée", "Dictation"),
        "meeting" to tr("Riunione", "Réunion", "Meeting"),
        "last_text" to tr("ULTIMO TESTO", "DERNIER TEXTE", "LAST TEXT"),
        "transcript" to tr("TRASCRIZIONE", "TRANSCRIPTION", "TRANSCRIPT"),
        "copy" to tr("Copia", "Copier", "Copy"),
        "share" to tr("Condividi", "Partager", "Share"),
        "notes" to tr("Note", "Notes", "Notes"),
        "vocabulary" to tr("Vocabolario", "Vocabulaire", "Vocabulary"),
        "save" to tr("Salva", "Enregistrer", "Save"),
        "cancel" to tr("Annulla", "Annuler", "Cancel"),
        "close" to tr("Chiudi", "Fermer", "Close"),
        "meeting_rec" to tr("Riunione in registrazione · {time}", "Réunion en cours · {time}", "Meeting recording · {time}"),
        "meeting_saved" to tr("Note salvate: {name}", "Notes enregistrées : {name}", "Notes saved: {name}"),
        "meeting_note" to tr(
            "Android non lascia registrare l'audio delle chiamate: Parlà sente solo il microfono.",
            "Android ne permet pas d'enregistrer l'audio des appels : Parlà n'entend que le micro.",
            "Android does not allow recording call audio: Parlà only hears the microphone."),
        "no_notes" to tr("Ancora nessuna nota", "Pas encore de notes", "No notes yet"),
        "keyboard" to tr("Tastiera Parlà", "Clavier Parlà", "Parlà keyboard"),
        "keyboard_setup" to tr(
            "Per dettare in ogni app attiva la tastiera Parlà: Impostazioni > Sistema > Tastiere.",
            "Pour dicter dans toutes les apps, active le clavier Parlà : Réglages > Système > Claviers.",
            "To dictate in any app, turn on the Parlà keyboard: Settings > System > Keyboards."),
        "keyboard_open" to tr("Attiva la tastiera", "Activer le clavier", "Turn on the keyboard"),
        "keyboard_switch" to tr("Scegli tastiera", "Choisir le clavier", "Pick keyboard"),
        "field_changed" to tr(
            "Testo non inserito: il campo è cambiato. Lo trovi nell'app Parlà.",
            "Texte non inséré : le champ a changé. Tu le retrouves dans l'app Parlà.",
            "Text not inserted: the field changed. You will find it in the Parlà app."),
        "field_changed_private" to tr(
            "Testo non inserito: il campo è cambiato.",
            "Texte non inséré : le champ a changé.",
            "Text not inserted: the field changed."),
        "keyboard_hint" to tr("Tocca il logo e parla", "Touche le logo et parle", "Tap the logo and speak"),
        "keyboard_open_app" to tr(
            "Apri Parlà una volta per consentire il microfono e scaricare il modello.",
            "Ouvre Parlà une fois pour autoriser le micro et télécharger le modèle.",
            "Open Parlà once to allow the microphone and download the model."),
        "ui_language" to tr("Lingua dell'app", "Langue de l'app", "App language"),
        "about" to tr("Informazioni", "À propos", "About"),
        "about_text" to tr(
            "Parlà per Android {ver}\nDettatura vocale offline: la voce resta sul telefono.\n\nMotore: Parakeet TDT 0.6B v3 (NVIDIA, CC-BY-4.0) con sherpa-onnx (Apache-2.0).",
            "Parlà pour Android {ver}\nDictée vocale hors ligne : la voix reste sur le téléphone.\n\nMoteur : Parakeet TDT 0.6B v3 (NVIDIA, CC-BY-4.0) avec sherpa-onnx (Apache-2.0).",
            "Parlà for Android {ver}\nOffline voice dictation: your voice stays on the phone.\n\nEngine: Parakeet TDT 0.6B v3 (NVIDIA, CC-BY-4.0) with sherpa-onnx (Apache-2.0)."),
        "tap_to_stop" to tr("premi per fermare", "touche pour arrêter", "tap to stop"),
        "voice_weak" to tr("parla un po' più forte", "parle un peu plus fort", "speak a little louder"),
        "voice_silent" to tr("non ti sento", "je ne t'entends pas", "I can't hear you"),
        "voice_loud" to tr("audio distorto: allontanati un po'", "son saturé : éloigne-toi un peu", "distorted audio: move back a little"),
        "credits" to tr("Crediti", "Crédits", "Credits"),
        "donate" to tr("Offrimi un caffè", "Offre-moi un café", "Buy me a coffee"),
        "notes_title" to tr("Note del meeting", "Notes de réunion", "Meeting notes"),
        "date" to tr("Data", "Date", "Date"),
        "duration" to tr("Durata", "Durée", "Duration"),
        "language" to tr("Lingua", "Langue", "Language"),
        "summary" to tr("Riassunto", "Résumé", "Summary"),
        "decisions" to tr("Decisioni", "Décisions", "Decisions"),
        "actions" to tr("Azioni da fare", "Actions à mener", "Action items"),
        "none" to tr("Nessuna rilevata", "Aucune détectée", "None detected"),
        "auto_summary_note" to tr(
            "_Riassunto semplice automatico, fatto sul telefono senza internet._",
            "_Résumé simple automatique, fait sur le téléphone sans internet._",
            "_Simple automatic summary, made on the phone without internet._"),
        "error" to tr("Errore", "Erreur", "Error"),
    )

    val LANGUAGES = listOf("it" to "Italiano", "fr" to "Français", "qc" to "Québec", "en" to "English")

    private fun tr(it: String, fr: String, en: String) = mapOf("it" to it, "fr" to fr, "en" to en)

    fun t(id: String, ui: String, vararg args: Pair<String, Any>): String {
        val table = M[id] ?: return id
        var text = table[base(ui)] ?: table.getValue("en")
        for ((k, v) in args) text = text.replace("{$k}", v.toString())
        return text
    }
}
