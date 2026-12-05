# Sicurezza e privacy / Sécurité et vie privée / Security

## Cosa fa Parlà con i tuoi dati
- L'audio viene trascritto **sul tuo PC** (faster-whisper). Nulla esce dal computer, salvo:
  - il **primo avvio**, che scarica il motore (PyPI, `faster-whisper>=1.1,<2`) e i modelli (Hugging Face, Systran) via HTTPS;
  - se scegli tu il backend `server` o la rifinitura con Ollama: l'audio o il testo vanno all'indirizzo che hai configurato.
    Se quell'indirizzo è `http://` su un'altra macchina, il traffico **non è cifrato**: usa la tua LAN o `https://`.
- Nessuna telemetria, nessuna statistica. Parlà non scarica né installa mai una nuova versione di sé stesso.
- Il pulsante *Aggiornamenti* interroga `api.github.com` solo quando lo premi, e apre la pagina della release nel browser.
- Il motore vocale usa versioni bloccate (`engine-requirements.txt`); una nuova versione di Parlà lo aggiorna a
  quelle versioni dal PyPI ufficiale, via HTTPS.
- Il pulsante del caffè apre PayPal nel browser solo quando lo premi.

## Nessun accesso alla tastiera
Dalla versione 0.9.0 Parlà non legge la tastiera (`/dev/input`), non crea tastiere virtuali e non
chiede il gruppo `input`. Si detta solo con il pulsante della finestra (o `parla toggle`): il testo
va negli appunti e lo incolli tu.

Se avevi installato una versione fino alla 0.8.x, l'installer aveva aggiunto il tuo utente al gruppo
`input`. Toglilo con `sudo gpasswd -d $USER input`, poi esci e rientra.

## File privati
Note, trascrizioni, registrazioni, log e configurazione sono creati leggibili solo dal tuo utente (umask 077).
La chiave API eventuale sta in `~/.config/parla/config.toml` (permessi 600).

## Segnalare una vulnerabilità
Non aprire una issue pubblica: usa "Report a vulnerability" (GitHub Security Advisories) del repository.
