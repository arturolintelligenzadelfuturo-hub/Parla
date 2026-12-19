# Changelog

## 0.15.0 — 2026-12-17 "Reload"

Credits
- Credits: Parlà Reload stays free; clickable links to buy a ristretto on PayPal (https://www.paypal.com/paypalme/ArturoDelFuturo) and to the ARTURO Project Studio YouTube channel. Old saved paypal.me links open the new one.

Speech engine
- New default engine: **Parakeet TDT 0.6B v3** (NVIDIA, CC-BY-4.0) through sherpa-onnx, int8 on the CPU.
  It writes punctuation by itself and is much faster than Whisper on a computer without a graphics card
  (Italian and French test sentences: under one second). Downloaded once (about 490 MB), checked
  against its SHA-256, then offline.
- Whisper stays as the alternative: ⋯ menu > Precisione (Whisper veloce / bilanciata / massima).
- A config still on the old default (Whisper small) moves to Parakeet once; a later choice of Whisper is kept.
- The pinned engine list now includes sherpa-onnx 2.0.4: existing installs update the engine at first start.
- Parakeet takes no prompt: the vocabulary's automatic fixes ("wrong => right") still work, the names to
  recognise help only with Whisper. Parakeet recognises the language by itself.

Update
- After a package update the service of the previous version kept running (old engine, no Parakeet
  download): the package now stops it, and the window restarts a service from an older Parlà by itself.

Automatic updates
- Once a month Parlà looks at the GitHub releases. A newer version is downloaded for this Linux,
  checked against the SHA-256 the release publishes and installed, never during a dictation or a
  meeting. Debian/Ubuntu: silently, by a small root helper allowed by a polkit rule, which can only
  install the newest official parla-reload release and checks it itself. Fedora/Arch: when you press
  "Installa ora" (the system asks your password; the package is checked again as root just before).
- The Debian package is now called parla-reload (file parla-reload_<version>_all.deb): installing it
  replaces the old "parla" package. The command is still `parla`.
  Turn it off from the ⋯ menu (Aggiornamenti automatici) or with [updates] auto = false.

New window (variant B)
- Midnight-blue background, the cyan of the logo's wave as the only accent, "Parlà" at the top.
- Six controls in sight: language, ⋯ menu, Dettatura | Riunione, the big button, Copia, Note, Vocabolario.
- The big button is the Parlà logo. While you speak, the wave inside the P moves with your voice and a
  border lights up around it: cyan = clear voice, orange = weak, red = too loud.
- The ⋯ menu holds Impostazioni, Precisione, Copia ultima nota per AI, Diagnosi, Registro, Aiuto,
  Aggiornamenti and Offrimi un caffè.
- Dettatura ↔ Riunione can be switched while recording: a dictation becomes the start of a meeting
  (times count from when you started speaking); a meeting is saved and a dictation starts at once.
- Record works again right after Stop: dictations wait in a queue and their texts arrive in order.
- New Condividi button (Vocabolario moved to the ⋯ menu): email with the notes attached, copy the
  text or the file, show the file in its folder.
- Live text while you dictate: each phrase is transcribed at the next pause and appears in the
  box ("Sto scrivendo"); at Stop the final text is still made from the whole recording.
  `[general] live_text = false` turns it off.
- Meetings: the text appears about every 10 seconds instead of 30 (chunk_seconds 12; an old
  configuration with the former default 30 moves to 12).
- While you speak, the wave inside the P grows across the whole window width, blue when the voice
  arrives well, yellow when it is low, red when nothing is heard, and goes back into the P when you
  stop talking (replaces the bars around the logo).
- No floating indicators any more: the small one of 0.14 (wave with a little face) is gone and nothing
  appears outside the Parlà window while you dictate; the listening animation lives only in the window.
- While you record a meeting, the bars around the logo follow your voice and the call's audio; a pause
  is no longer an alarm: "Non sento niente" turns red only after 20 s of silence from you and the call
  (3 s when dictating).
- While the engine downloads or loads, the logo gives way to the percentage inside an orange ring that
  fills as it goes, with DOWNLOAD or CARICAMENTO under the number.
- At the bottom, the round ARTURO badge and "Powered by ARTURO Project Studio" open the credits;
  the credits show the whole ARTURO artwork without the image generator's mark.
- Raised look: rounded buttons that stand out of the window with a soft shadow and a lit top edge
  (lighter on hover, pressed in on click), the Dettatura | Riunione switch and the text box sunk into
  the window, the lit half of the switch sliding to the chosen mode, a shadow under the logo and a
  glowing border around it while it listens. Drawn as images (data/ui, tools/make_reload.py): no new
  dependency, still plain Tk.
- While listening, the P logo stays in the middle and bars all around it follow the rhythm of the voice,
  with the time under "Ti ascolto…". Colours: blue = voice ok, yellow = a bit low, red = nothing heard or
  bad audio.
- Credits and footer badge from the ARTURO Project Studio artwork, without the image generator's mark.
- App icon and button made from Giorgio's SVG logo (assets/, tools/make_reload.py).

## 0.14.4 — 2026-12-05
Same fix as 0.14.3, which was never published with packages (its automatic tests failed on Fedora):
the window message now says Python 3.13 is missing and gives the command for the distribution.

## 0.14.3 — 2026-12-05 (not released)
Fix: on a fresh Fedora the speech engine did not install ("uv could not prepare Python 3.13 …
Python downloads are set to 'never'"). Fedora's uv is configured never to download Python.
- If the distribution has its own Python 3.13 (Fedora: `python3.13`, openSUSE: `python313`),
  Parlà builds the speech engine with it: no download, no uv needed. The `.rpm` now recommends
  `python3.13`, so dnf installs it together with Parlà.
- Otherwise uv is allowed to download Python 3.13 for this one step, even when the system
  setting says "never".
- If both are impossible, the window says in one short line what to install
  (on Fedora: `sudo dnf install python3.13`); `parla doctor` gives the same command.
- The engine/error line in the window is cut to two lines: long messages no longer cover "LINGUA".

## 0.14.2 — 2026-12-05

Look
- The main window now says "Powered by ARTURO Project", in the gold of the ARTURO badge (bold; cyan on hover).
- Credits window: new ARTURO Project artwork, and a gold "Powered by ARTURO Project — L'intelligenza del futuro" line.

Dictation: fewer misheard or mangled words
- "punto" / "point" at the end is a full stop only as a command: "questo è il punto", "a che punto",
  "c'est le point" keep the word (they used to become "questo è il.").
- Personal vocabulary words go to Whisper once (hotwords), not twice (hotwords and prompt): doubled,
  they were written even where not said, e.g. the verb "parla" became "Parlà".
- The new vocabulary file no longer lists "Parlà" as an active word; an untouched old file is updated.
- Voice detection keeps more margin around speech (lower threshold, 0.5 s padding): first and last
  syllables of short dictations and words said softly are no longer cut.
- Noise reduction is gentler (it was removing parts of the voice) and a quiet or distant voice is
  brought to a steady level before transcription.
- The Italian prompt for Whisper no longer ends with "uno, due, tre" (it pushed numbers as words).
- Fixed a possible crash in the window (TclError name) while the text box updates.

Repository

- The GitHub repository is now `arturolintelligenzadelfuturo-hub/Parla`: the *Updates*
  button, README and package metadata use the new name.
- *Updates*: the release link is accepted whatever the letter case of the repository
  name, so the button opens the exact release page again instead of "latest".
- Release notes on GitHub now hold only the new version (from `release-notes/vX.Y.Z.md`, in
  Italian, French, Québec French and English, or else that version's CHANGELOG section) plus an
  install table, instead of the whole CHANGELOG (`tools/release_notes.sh`).
- Copyright holder and package maintainer: ARTURO Project; the Credits window reads
  "Ideata e realizzata da Giorgio Bella" and "© 2026 ARTURO Project". The ARTURO portrait is now
  `assets/arturo-ritratto.png`; old donation links are matched by hash.

## 0.14.1 — 2026-12-05
Fix: the speech engine did not install on Fedora and Arch when their Python is newer than 3.13
("pip install faster-whisper failed … ResolutionImpossible").
- The Arch package now depends on `uv`; the `.rpm` keeps recommending it (dnf installs it by default).
- If `uv` is still missing (package installed with `rpm -i`, other distributions), Parlà fetches
  its own copy of uv from PyPI into `~/.local/share/parla/uv-tool` on first start.
- A speech-engine folder left behind by 0.13/0.14 on the too-new system Python is rebuilt with uv
  automatically: no command to type, Parlà repairs itself on the next start.
- Parlà no longer falls back to the system Python when uv cannot prepare Python 3.13 (it could
  never work there): it shows the real reason instead, e.g. no internet on first start.
- If uv really cannot be found or fetched, the window shows a clear message in Italian, French
  or English with the exact command for the distribution (`sudo dnf install uv`, `sudo pacman -S uv`)
  instead of the pip error.

## 0.14.0 — 2026-12-05
Nothing changes for the user: this version prepares Parlà for Windows.
- New `parla/platforms/` layer: everything that depends on the operating system goes through
  one interface (`base.py`): paths, opening files, notifications and sounds, clipboard and
  paste keys, the audio recorder command and the list of outputs to record in meetings, the
  local connection between window and service, start at login, install hints.
- `platforms/linux.py` holds the Linux code that was spread across `inject.py`, `notify.py`,
  `audio.py`, `config.py`, `daemon.py` and `gui.py` (same behaviour as 0.13).
- `platforms/windows.py`: first part of the Windows version (paths in AppData, opening files,
  local connection over 127.0.0.1 with a random token, start at login in the registry).
  Clipboard, paste and audio come in 0.15.
- The control socket is created under a temporary name and renamed once it listens, so a
  window or command that sees it can always connect.
- A test makes sure no Linux tool name appears outside `platforms/` (and `distro.py`).

## 0.13.0 — 2026-12-05
- **Fedora and Arch Linux**: besides the `.deb` (Debian, Ubuntu, Mint), each release now has a
  `.rpm` for Fedora and a package for Arch Linux, plus an AUR recipe (`packaging/arch/PKGBUILD`).
  All packages install the same files, laid out by `packaging/install.sh`; the `.rpm` and Arch
  package are built with nfpm (`packaging/nfpm.yaml`), the `.deb` still with `build-deb.sh`.
- `parla doctor` and every "install X" message now recognise the distribution (Debian/Ubuntu,
  Fedora, Arch, openSUSE) and give the right command: `apt`, `dnf`, `pacman` or `zypper`.
- Speech engine on rolling distributions: if the system Python is newer than the one the engine
  was tested on (3.13) and `uv` is installed, the private venv is created by uv on Python 3.13;
  the window keeps using the system Python and Tk. Without uv, `parla doctor` says how to get it.
- The *Updates* button now checks the GitHub releases of `arturolintelligenzadelfuturo-hub/parla`.
- GitHub Actions: tests on Python 3.11–3.13 and inside Debian, Fedora and Arch containers;
  build of `.deb`, `.rpm` and Arch package; install test of each package with the distribution's
  own tool; Release with all three packages on `v*` tags. Workflows moved to `.github/`.

## 0.12.5 — 2026-12-04
- Credits: the city is no longer shown; only the author's name remains.
- Vocabulary examples and tests no longer use personal names or places (Montréal, Vancouver, Kubernetes instead).

## 0.12.4 — 2026-12-04
- Window background: plain black/grey gradient again (no badge).
- Bottom button rows moved up, so "Powered by ARTURO" no longer touches the coffee button.
- Credits window now holds what an About box usually shows: name, version and one-line
  description, author, © 2026, privacy note (no telemetry, everything local), licence, the
  open-source components with their licences, system info with a *Copy info* button for bug
  reports, and *Licenses*, coffee and *Close* buttons.

## 0.12.3 — 2026-12-04
- Window background: the full picture is gone; only the round ARTURO badge remains, very faint
  behind the text box, as a recognition mark.
- "Powered by ARTURO" at the bottom of the window: a click opens the **Credits** window with the
  ARTURO artwork, version, author (© 2026 ARTURO Project), licences, thanks to the open-source
  projects used, and the coffee button.

## 0.12.2 — 2026-12-04
- New window background: the ARTURO portrait with headphones and badge, Canadian maple leaf
  behind, very faint and fading out at the edges. Source image in `assets/arturo-ritratto.png`.
- "Offrimi un caffè" button now opens https://paypal.me/ArturoDelFuturo (an old link still saved in
  `config.toml` is replaced automatically).
- License notes: TWS is no longer listed; the ARTURO logo and artwork are ARTURO Project's
  property, all rights reserved, outside the MIT license.

## 0.12.1 — 2026-12-04
- New window background: the ARTURO knight with the "L'intelligenza del futuro" badge, very faint
  and fading out at the edges, in place of the TWS logo. Source image in `assets/arturo-cavaliere.png`.

## 0.12.0 — 2026-12-03
- Meetings, more accurate transcript: each 30 s chunk is transcribed **in one go** again (0.11 cut
  it into short pieces per speaker, and Whisper lost the context of the sentence). Whisper now gives
  the time of every word and each word goes to *Io* or *Altri* by its time; a single stray word is
  given back to the speaker around it.
- The end of what was just said is passed to Whisper with the next chunk: names and topic stay
  consistent.
- Invented text is dropped: segments Whisper itself marks as "probably not speech", and phrases
  looping three times or more ("ça va à l'hôpital, ça va à l'hôpital, ça va à l'hôpital").
- Fixed: someone talking for a whole chunk could be taken for background noise.
- Summary with Ollama: the configured model is used if installed, otherwise the best installed one
  (qwen2.5, llama3.x, mistral, gemma...); long meetings are summarised in parts and merged; the log
  says why Ollama was not used. Without Ollama the simple summary skips filler sentences
  ("c'est parti, c'est parti") and questions, and suggests installing Ollama.
- Notes also as a **Word document** (.docx) with the Parlà logo, date, duration, participants,
  summary, decisions, actions to tick and the transcript with coloured names — to read and correct
  in LibreOffice, Word or Google Docs — and as **PDF** (made by LibreOffice, if installed).
  *Apri note* opens the Word document. New settings `document`, `pdf`, `summary_timeout`.

## 0.11.1 — 2026-12-03
- The text box in the window now follows meetings. While recording it is titled *RIUNIONE IN CORSO*
  and shows the live transcript with Io / Altri (it scrolls along unless you scrolled up); while the
  summary is being prepared it says so; at the end it shows *ULTIMA RIUNIONE* with the summary,
  decisions and actions. After a new dictation it goes back to *ULTIMO TESTO*.
- When the box shows a meeting, the *Copia* button becomes **Apri note** and opens that meeting's
  notes file.

## 0.11.0 — 2026-12-03
- Meetings: the transcript now says who speaks. Your microphone and the call audio are kept as two
  separate tracks; every moment goes to the track with a voice in it, and each turn starts a new
  paragraph: **[time] Io:** … / **[time] Altri:** … (Moi/Autres in French, Me/Others in English).
  No voice recognition needed; everyone on the other side of the call is "Altri".
- Speakerphones (Jabra SPEAK): when your microphone also hears the other people, the moment goes to
  them, and short echo tails are merged into their turn. Each turn is transcribed once from the mix,
  so nothing is written twice.
- Same-speaker pieces are joined into one paragraph; the JSON notes have `speaker` and
  `speaker_name` for every segment; the summary (Ollama) knows who said what.
- New settings in `[meeting]`: `speaker_labels` (on), `name_me` / `name_others` to use real names.
- Window: *Registra riunione* is now the main button (bigger, on the left); *Detta* stays next to it.

## 0.10.3 — 2026-12-03
- New faces: flat coloured discs with the features cut in dark (sleepy, "eh?", big smile, startled,
  thinking, doubtful), easier to read at a glance.
- *Veloce* precision icon: a car instead of the footprints.

## 0.10.2 — 2026-12-03
- Meetings: the recording ran about twice as fast as real time (4.5 minutes of call gave ~9 minutes
  of audio, so the times in the notes ran ahead and the transcription lagged). The microphone is now
  the clock of the mix: audio is never produced faster than the mic delivers it.
- The speed of every audio output is measured in its first seconds; an output that arrives in stereo
  or at 48 kHz despite the 16 kHz mono request is converted, so the other person's voice is in step
  with yours. The log shows any correction ("x2, corrected").

## 0.10.1 — 2026-12-03
- Meetings: the other person's voice is recorded again when the call plays on headphones.
  Parlà used to record only the *default* output (`@DEFAULT_MONITOR@`); Telegram, Signal or Teams
  can play on another output (headphones chosen in the app, Bluetooth headset that becomes a new
  output when the call starts). Now every output is recorded and mixed with the microphone, new
  outputs are picked up every 3 seconds, and a silent or removed output never blocks the others.
- The log says which outputs were recorded and how loud each one got; *Diagnosi* lists them.

## 0.10.0 — 2026-12-03
- The sound wave follows the Parlà window: if you drag the window to the other screen while you
  dictate, the wave moves with it (the window position is also re-checked every poll, for window
  managers that send no event at the end of a drag).
- Little face next to the red light (and in the wave) that shows how your voice arrives:
  closed eyes = silence, raised eyebrows = too quiet, smile = clear, wide eyes = too loud / clipping.
  Drawn with Tk lines in the logo's colours, no emoji.
- After the transcription, Whisper's confidence is checked: when it is low the face looks doubtful and
  Parlà says "Potrei aver capito male: ricontrolla il testo". Threshold: `[stt] doubt_below` (0.5).

## 0.9.3 — 2026-12-03
- New subtitle under the title, in the logo's turquoise: "Dalla voce al testo, anche nelle riunioni" / "De la voix au texte, même en réunion".

## 0.9.2 — 2026-12-03
- Québec: the help button and the help window title now read "Comment ça marche ?", as in French.

## 0.9.1 — 2026-12-03
- Speech-engine versions pinned in `src/parla/data/engine-requirements.txt` (the versions tested on
  Debian 13 / Python 3.13). Dependabot watches this file and reports new versions and vulnerabilities.
- Engine updated together with the app: when a new Parlà version ships different pinned versions, the
  engine is updated at the next start, then the service restarts. Offline, the old engine keeps working
  and the update is retried later. If the exact versions cannot be installed (other Python/CPU), Parlà
  falls back to `faster-whisper>=1.1,<2`.
- *Updates* button (with the version number): asks GitHub for the latest release only when clicked and
  opens the download page. Nothing is downloaded or installed automatically, no data is sent.
- Offline bundles carry their own list of versions.

## 0.9.0 — 2026-12-03
- Removed the global F9 hotkey: dictation only from the *Dictate* button (or `parla toggle`).
  Parlà no longer reads `/dev/input`, creates no virtual keyboard, no longer adds the user to the
  `input` group and ships no udev rule. `python3-evdev` is no longer a dependency.
- If a desktop shortcut runs `parla toggle` and no key tool is installed, the text is left on the
  clipboard instead of failing.
- README: consent notice for meeting recordings, logo/trademark note.
- GitHub: CI tests, .deb build with SHA256SUMS, Dependabot.

## 0.8.1 — 2026-12-03
- `pulseaudio-utils` (parecord) is now always installed: meeting mode records call audio out of the box.
- Security: private permissions for notes, recordings, logs and config (umask 077, config 600);
  safe runtime directory; faster-whisper pinned to `<2`; safe extraction of offline bundles.
- Debian `copyright` file listing MIT and the Montserrat OFL; SECURITY.md.

## 0.8.0
- Black/grey theme, tube-letter title, "Offrimi un caffè ristretto" button, compact wave overlay.
