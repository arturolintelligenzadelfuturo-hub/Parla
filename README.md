<p align="center"><img src="packaging/files/icons/parla-128.png" width="96" alt="Parlà"></p>

# Parlà

🇮🇹 **Dettatura vocale e note delle riunioni per Linux, in italiano e francese.**<br>
🇫🇷 **Dictée vocale et notes de réunion pour Linux, en italien et en français.**<br>
⚜️ **Avec le français du Québec.**

🇮🇹 *Il nome:* **Parlà** nasce dalla fusione di **Parla** (italiano, "parla!") e **Voilà** (francese, "ecco!"): l'italiano con l'accento francese, come le due lingue dell'app.<br>
🇫🇷 *Le nom :* **Parlà** est la fusion de **Parla** (italien, « parle ! ») et de **Voilà** : l'italien avec l'accent français, comme les deux langues de l'appli.

[🇮🇹 Italiano](#-italiano) · [🇫🇷 Français](#-français) · [⚜️ Québec](#️-français-du-québec) · [🇬🇧 English](#-english)

<table>
<tr>
<td align="center"><img src="docs/screenshots/01-italiano.png" width="300" alt="Parlà in italiano"><br><sub>🇮🇹 Scegli la lingua e premi Detta</sub></td>
<td align="center"><img src="docs/screenshots/02-francais.png" width="300" alt="Parlà en français"><br><sub>🇫🇷 Choisis la langue et clique sur Dicter<br>🇬🇧 Pick the language and press Dictate</sub></td>
</tr>
</table>

## 🇮🇹 Italiano

Premi *Detta*, parla, premi *Ferma e copia*: il testo, già ripulito e con la punteggiatura, è negli appunti,
pronto da incollare con Ctrl+V in qualsiasi programma (X11 e Wayland: GNOME, KDE, Sway, Hyprland…).
Con *Registra riunione* Parlà registra il microfono **e l'audio della chiamata** (Meet, Zoom, Teams…) e scrive
le note con l'ora, chi parla (**Io** / **Altri**), un riassunto, le decisioni e le cose da fare.

- 🔒 **Privato**: la trascrizione gira sul tuo computer (faster-whisper) o su un server della tua rete. Niente cloud, niente abbonamento, nessuna telemetria.
- ⌨️ **Nessun accesso alla tastiera** e nessun permesso speciale: il testo passa dagli appunti e gli accenti funzionano con qualsiasi tastiera.
- 🗣️ **Punteggiatura a voce**: *virgola, punto interrogativo, vai a capo, nuovo paragrafo, apri parentesi…*
- 🧹 Toglie *ehm, uhm* e le ripetizioni.
- 🎯 **Precisione** a scelta (*Veloce*, *Bilanciata*, *Massima*) e un **vocabolario** personale per nomi e termini.

### Installazione

Apri l'[ultima versione](https://github.com/arturolintelligenzadelfuturo-hub/Parla/releases/latest), scarica da
**Assets** il file per la tua distribuzione e installalo dal terminale, nella cartella dove l'hai scaricato:

| Distribuzione | File | Comando |
|---|---|---|
| Debian, Ubuntu, Mint | `parla_<versione>_all.deb` | `sudo apt install ./parla_<versione>_all.deb` |
| Fedora | `parla-<versione>-1.noarch.rpm` | `sudo dnf install ./parla-<versione>-1.noarch.rpm` |
| Arch, Manjaro, EndeavourOS | `parla-<versione>-1-any.pkg.tar.zst` | `sudo pacman -S uv && sudo pacman -U ./parla-<versione>-1-any.pkg.tar.zst` |

Poi apri **Parlà** dal menu. Al primo avvio scarica il motore vocale (serve internet una volta, qualche minuto).
Se qualcosa non va, `parla doctor` ti dice cosa manca e il comando per installarlo.

### Uso

| Cosa | Come |
|---|---|
| Dettare | *Detta* → parla → *Ferma e copia* → Ctrl+V dove vuoi il testo |
| Dettare con una scorciatoia | assegna `parla toggle` a un tasto nelle impostazioni della tastiera del desktop |
| Cambiare lingua | pulsanti nella finestra, oppure `parla lang it` / `fr` / `qc` |
| Riunione | *Registra riunione*, oppure `parla meeting start "Titolo"` … `parla meeting stop`; le note vanno in *Documenti/Parla* |
| Note da una registrazione | `parla transcribe chiamata.m4a --notes` |
| Controllo del sistema | `parla doctor` |

Punteggiatura a voce: *virgola* `,` · *punto* (alla fine) / *punto fermo* `.` · *punto interrogativo* `?` ·
*punto esclamativo* `!` · *punto e virgola* `;` · *simbolo due punti* `:` · *vai a capo* / *nuova riga* ·
*punto a capo* · *nuovo paragrafo* · *apri / chiudi parentesi* · *apri / chiudi virgolette* `« »`.
Le frasi normali come *"il punto è che…"* o *"è a capo del team"* restano come sono.

**Prima di registrare una riunione avvisa gli altri e chiedi il consenso:** le leggi sulla registrazione
cambiano da paese a paese e da provincia a provincia.

## 🇫🇷 Français

Clique sur *Dicter*, parle, clique sur *Arrêter et copier* : le texte, déjà nettoyé et ponctué, est dans le
presse-papiers, prêt à coller avec Ctrl+V dans n'importe quel logiciel (X11 et Wayland : GNOME, KDE, Sway, Hyprland…).
Avec *Enregistrer la réunion*, Parlà enregistre le micro **et le son de l'appel** (Meet, Zoom, Teams…) et rédige
les notes avec l'heure, qui parle, un résumé, les décisions et les actions à faire.

- 🔒 **Privé** : la transcription se fait sur ton ordinateur (faster-whisper) ou sur un serveur de ton réseau. Pas de cloud, pas d'abonnement, aucune télémétrie.
- ⌨️ **Aucun accès au clavier** ni permission spéciale : le texte passe par le presse-papiers et les accents fonctionnent avec n'importe quel clavier.
- 🗣️ **Ponctuation à la voix** : *virgule, point d'interrogation, à la ligne, nouveau paragraphe, ouvrez la parenthèse…*
- 🧹 Enlève les *euh, heu* et les répétitions ; typographie française (`ça va ?` avec l'espace fine insécable).
- 🎯 **Précision** au choix (*Rapide*, *Équilibrée*, *Maximale*) et un **vocabulaire** personnel pour les noms et les termes.

### Installation

Ouvre la [dernière version](https://github.com/arturolintelligenzadelfuturo-hub/Parla/releases/latest), télécharge
dans **Assets** le fichier de ta distribution et installe-le depuis le terminal, dans le dossier du téléchargement :

| Distribution | Fichier | Commande |
|---|---|---|
| Debian, Ubuntu, Mint | `parla_<version>_all.deb` | `sudo apt install ./parla_<version>_all.deb` |
| Fedora | `parla-<version>-1.noarch.rpm` | `sudo dnf install ./parla-<version>-1.noarch.rpm` |
| Arch, Manjaro, EndeavourOS | `parla-<version>-1-any.pkg.tar.zst` | `sudo pacman -S uv && sudo pacman -U ./parla-<version>-1-any.pkg.tar.zst` |

Ensuite, ouvre **Parlà** depuis le menu. Au premier démarrage, le moteur vocal est téléchargé (internet une seule
fois, quelques minutes). En cas de souci, `parla doctor` indique ce qui manque et la commande pour l'installer.

### Utilisation

| Quoi | Comment |
|---|---|
| Dicter | *Dicter* → parle → *Arrêter et copier* → Ctrl+V là où tu veux le texte |
| Dicter avec un raccourci | associe `parla toggle` à une touche dans les réglages clavier du bureau |
| Changer de langue | boutons de la fenêtre, ou `parla lang fr` / `qc` / `it` |
| Réunion | *Enregistrer la réunion*, ou `parla meeting start "Titre"` … `parla meeting stop` ; les notes vont dans *Documents/Parla* |
| Notes à partir d'un enregistrement | `parla transcribe appel.m4a --notes -l fr` |
| Vérifier le système | `parla doctor` |

Ponctuation à la voix : *virgule* `,` · *point* (à la fin) / *point final* `.` · *point d'interrogation* `?` ·
*point d'exclamation* `!` · *point-virgule* `;` · *deux-points* `:` · *à la ligne* / *nouvelle ligne* ·
*point à la ligne* · *nouveau paragraphe* · *ouvrez / fermez la parenthèse* · *ouvrez / fermez les guillemets* `« »`.

**Avant d'enregistrer une réunion, préviens les autres et demande leur accord :** les lois sur l'enregistrement
varient selon les pays et les provinces.

## ⚜️ Français du Québec

Parlà parle aussi québécois. Dans la fenêtre, choisis ⚜️ (ou tape `parla lang qc`) :

- Parlà s'attend à ton accent pis à tes mots (courriel, fin de semaine, magasiner…) et les reconnaît mieux;
- la **ponctuation suit l'OQLF** : pas d'espace avant `? ! ;`, une espace insécable avant `:` et à l'intérieur des guillemets `« »`;
- tout roule sur ton ordinateur : rien ne part sur Internet, pas d'abonnement.

Pour l'installation, l'utilisation et la ponctuation à la voix, c'est comme dans la section
[Français](#-français) juste au-dessus. Si un mot revient souvent mal écrit, ajoute-le avec le bouton
**Vocabulaire** : un mot par ligne, ou une correction `mal écrit => bien écrit`.

## 🇬🇧 English

**Voice dictation and meeting notes for Linux (Debian, Ubuntu, Fedora, Arch) — tuned for Italian and French.**

*Parlà* is Italian "parla" (*speak!*) wearing a French accent, like *voilà*.

Click *Dictate*, speak, click *Stop and copy*: the cleaned-up text is on the clipboard,
ready to paste with Ctrl+V in any application, on X11 and Wayland (GNOME, KDE, Sway, Hyprland…).
Parlà never reads your keyboard and needs no special permissions.
Start a meeting and get a live, timestamped Markdown transcript with a summary,
decisions and action items at the end.

- 🇮🇹 🇫🇷 ⚜️ Italian, French and Québec French (Québec vocabulary hints and OQLF punctuation); switch in the window or with `parla lang qc`. English and auto-detection remain available from the command line.
- 🔴 Recording lights next to *Dictate* and *Record meeting*: blinking red = recording, orange = processing
- 🗣️ Spoken punctuation: *virgola, punto interrogativo, vai a capo* / *virgule, point d'interrogation, à la ligne*
- 🧹 Removes *ehm, uhm / euh, heu* and stutters; French typography (`ça va ?` with a narrow no-break space)
- 📝 Meeting mode: microphone **+ call audio** (Meet, Zoom, Teams), notes in `~/Documents/Parla`
- 🗣️ Who speaks: the transcript is split into turns, **Io** (your microphone) / **Altri** (the call)
- 🔒 Private: transcription on your computer (faster-whisper / whisper.cpp) or on a server in your LAN;
  optional polishing and summaries with a local [Ollama](https://ollama.com) model
- 📦 One package (`.deb`, `.rpm` or Arch), no compiled Python dependencies, no root daemon, no keyboard access

### Install

Download the package for your distribution from the
[latest release](https://github.com/arturolintelligenzadelfuturo-hub/Parla/releases/latest),
then install it with your system's own tool, which also pulls the dependencies:

| Distribution | Package | Command |
|---|---|---|
| Debian 12+, Ubuntu 24.04+, Mint | `parla_<version>_all.deb` | `sudo apt install ./parla_<version>_all.deb` |
| Fedora 41+ | `parla-<version>-1.noarch.rpm` | `sudo dnf install ./parla-<version>-1.noarch.rpm` |
| Arch Linux, Manjaro, EndeavourOS | `parla-<version>-1-any.pkg.tar.zst` | `sudo pacman -U ./parla-<version>-1-any.pkg.tar.zst` |

On Arch you can also build it from the recipe in `packaging/arch/PKGBUILD` (AUR).
On Fedora and Arch, installing `uv` too is recommended (`sudo dnf install uv` / `sudo pacman -S uv`):
when the system Python is newer than the one the speech engine was tested on, Parlà uses uv to
run the engine on the tested Python.

Open **Parlà** from the applications menu. The window shows the status, the
language, a *Dictate* and a *Meeting* button, and a **Diagnostics** button
that checks everything and tells you what to fix (`parla doctor` in a terminal).

The background service starts with every desktop session (XDG autostart:
GNOME, KDE, Xfce, Cinnamon, MATE…) and also on demand from the window or any
`parla` command. Logs: `~/.local/state/parla/parla.log`.

**First start:** Parlà installs its offline speech engine (faster-whisper) in
`~/.local/share/parla/venv` and downloads the model (~500 MB, `small`).
This needs internet once and takes a few minutes; the window shows progress.

Where transcription runs:

| Option | Setting (`parla config --edit`) | Good for |
|---|---|---|
| **Local** (default, offline) | `[stt] backend = "faster-whisper"`, `model = "small"` | any laptop; `small` ≈ real-time on 4 CPU cores |
| **LAN server** | `backend = "server"`, `server_url = "http://nuc.local:8000/v1/audio/transcriptions"` | light laptops + one stronger machine (e.g. a home-lab NUC with GPU) |
| whisper.cpp | `backend = "whisper-cpp"` | if you already built whisper.cpp |

A LAN server can be any OpenAI-compatible transcription endpoint, for example
[speaches](https://github.com/speaches-ai/speaches):
`docker run -d -p 8000:8000 ghcr.io/speaches-ai/speaches:latest-cpu`

## Use

| Action | How |
|---|---|
| Dictate | *Dictate* button → speak → *Stop and copy* → Ctrl+V where you want the text |
| Dictate from a desktop shortcut | bind `parla toggle` in your desktop's keyboard settings (text goes to the clipboard, or is pasted if `ydotool`/`xdotool` is installed) |
| Change language | buttons in the window, or `parla lang it\|fr\|qc\|en\|auto` |
| Paste the last dictation again | `parla paste-last` |
| Meeting | `parla meeting start "Weekly"` … `parla meeting stop` (or the *Meeting* button / right-click the Parlà icon) |
| Notes from a recording | `parla transcribe call.m4a --notes -l fr` |
| Plain transcription of a file | `parla transcribe memo.ogg` |
| Settings | `parla config --edit` (`~/.config/parla/config.toml`) |

### Spoken commands

| Italiano | Français | Result |
|---|---|---|
| virgola | virgule | `,` |
| punto *(at the end)* / punto fermo | point *(at the end)* / point final | `.` |
| punto interrogativo | point d'interrogation | `?` |
| punto esclamativo | point d'exclamation | `!` |
| punto e virgola | point-virgule | `;` |
| simbolo due punti | deux-points | `:` |
| vai a capo / nuova riga | à la ligne / nouvelle ligne | new line |
| punto a capo | point à la ligne | `.` + new line |
| nuovo paragrafo | nouveau paragraphe | blank line |
| apri / chiudi parentesi | ouvrez / fermez la parenthèse | `( )` |
| apri / chiudi virgolette | ouvrez / fermez les guillemets | `« »` |

Phrases that are also ordinary speech are deliberately conservative:
*"il punto è che…"* or *"è a capo del team"* are left untouched.

## How it works

```
Dictate button ─► parecord ─► STT backend ─► cleanup (rules → Ollama) ─► clipboard
                                  │
            faster-whisper │ LAN server │ whisper.cpp
```

- **No keyboard access**: Parlà does not read `/dev/input` and creates no virtual keyboard.
  The text goes to the clipboard; accents work on any keyboard layout.
- **Meeting audio**: microphone + the monitor of *every* audio output (speakers, headphones,
  Bluetooth, HDMI), so Teams, Signal, Telegram, Zoom or Meet work without per-app setup, even
  when the call plays on headphones that are not the default output. Outputs that appear during
  the call (a Bluetooth headset switching to call mode) are picked up within a few seconds.
- **Meetings** are cut into ~30 s chunks *at the quietest moment* so words aren't split,
  transcribed in the background and appended live to the Markdown file.

## Develop

```sh
python3 -m pytest          # tests (no audio hardware needed)
./build-deb.sh             # -> dist/parla_<version>_all.deb
# .rpm and Arch package (needs nfpm; GitHub Actions builds all three on every push):
sh packaging/install.sh build/root
PARLA_VERSION=<version> nfpm package -f packaging/nfpm.yaml -p rpm -t dist/
PARLA_VERSION=<version> nfpm package -f packaging/nfpm.yaml -p archlinux -t dist/
PYTHONPATH=src python3 -m parla daemon
```

Layout: `src/parla/` (`audio`, `stt`, `cleanup`, `inject`, `meeting`,
`daemon`, `cli`), `src/parla/platforms/` (everything that depends on the operating system:
`linux.py`, `windows.py` in progress), `packaging/`, `tests/`.

## Roadmap

- Windows 10/11 version (dictation first, then meetings and an installer)
- Tray icon with recording indicator
- Telling the other participants apart by voice (today they are all "Altri")
- Web version (browser dictation + meeting notes) sharing the same server
- Per-application profiles (terminal = raw text, mail = email style)

## Updates / Aggiornamenti

| What | Who updates it |
|---|---|
| System packages (python3, ffmpeg, pulseaudio-utils, xclip…) | Debian/Ubuntu with `apt upgrade` (automatic if `unattended-upgrades` is on) |
| Speech engine in `~/.local/share/parla/venv` | Parlà itself: each new version pins tested versions (`src/parla/data/engine-requirements.txt`) and updates the engine at the next start |
| Parlà | You: the *Updates* button in the window tells you when a new release is on GitHub |
| Whisper models | Never needed: they are data, not code |

## Sicurezza e privacy / Security

Tutto gira in locale, nessuna telemetria, nessun accesso alla tastiera. Dettagli e come segnalare una vulnerabilità: [SECURITY.md](SECURITY.md).

## Recording meetings: ask first / Registrare riunioni: chiedi prima

Parlà records the other people in a call. Tell them before you start, and ask for their
consent: laws on recording conversations differ between countries, states and provinces,
and many workplaces have their own rules. You are responsible for how you use recordings
and transcripts.

Parlà registra anche le altre persone della chiamata. Avvisale e chiedi il consenso prima di
iniziare: le leggi sulla registrazione cambiano da paese a paese.

Parlà enregistre aussi les autres personnes de l'appel. Préviens-les et demande leur accord
avant de commencer : les lois sur l'enregistrement varient selon les pays et les provinces.

## License

MIT for the code (see [LICENSE](LICENSE)).

The ARTURO logo ("AIRTURO – L'intelligenza del futuro") and the ARTURO artwork (`assets/arturo-badge.png`, `assets/arturo-avatar.jpg`,
`assets/arturo-ritratto.png`, `src/parla/data/crediti.png`) are the property of
ARTURO Project, © 2026, all rights reserved. They are **not** covered by the MIT license and may not be
copied, reused, modified, sold or transferred, in Parlà forks or anywhere else, without written
permission from ARTURO Project. Forks must remove them and use their own name, logo and artwork.

## Accuracy, vocabulary, noise

- **Precision** buttons in the window: *Veloce* (`small`), *Bilanciata* (`medium`), *Massima* (`large-v3-turbo`).
  Each model is downloaded once into `~/.local/share/parla/models`, then everything runs offline.
- **Vocabulary** button: `~/.config/parla/vocabolario.txt`, one name or term per line, plus fixes
  `wrong => right`. Words are passed to Whisper as prompt/hotwords; fixes run after transcription.
- **Noise reduction**: ffmpeg's built-in filters (`highpass`, `afftdn`, `lowpass`) clean the audio before
  transcription. Turn off with `[audio] denoise = false`.

## Offline install on another PC

Everything runs locally and for free. Only the first start downloads the speech engine and model.
For a PC without internet (same distribution and Python version):

```
parla offline-bundle ~/Desktop          # on a connected PC where Parlà already works
sudo apt install ./parla_*.deb          # on the offline PC
parla offline-install parla-offline-py311.tar.gz
```

## ☕ Support

🇮🇹 Parlà è gratis e open source. [Se vuoi, offrimi un caffè ristretto](https://www.paypal.com/paypalme/ArturoDelFuturo) ☕<br>
🇫🇷 Parlà est gratuit et open source. [Si vous voulez, offrez-moi un café ristretto](https://www.paypal.com/paypalme/ArturoDelFuturo) ☕<br>
🇬🇧 Parlà is free and open source. [If you like, buy me a ristretto](https://www.paypal.com/paypalme/ArturoDelFuturo) ☕

[arturoprojectstudio.com](https://arturoprojectstudio.com) · [YouTube](https://www.youtube.com/@ArturoProjectStudio/videos)

The window title uses Montserrat Bold (SIL Open Font License 1.1), shipped in the package.
