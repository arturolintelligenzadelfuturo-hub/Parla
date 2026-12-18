# Parlà Reload per Android

🇮🇹 La dettatura di Parlà sul telefono, **offline**: la voce resta sul telefono.<br>
🇫🇷 La dictée de Parlà sur le téléphone, **hors ligne** : la voix reste sur le téléphone.

- **Dettatura**: premi il logo, parla, premi di nuovo. Il testo va negli appunti e nel riquadro "Ultimo testo".
- **Tastiera Parlà Reload**: attivala in Impostazioni > Sistema > Tastiere, poi detta in qualsiasi app (WhatsApp, Gmail, note…).
- **Riunione**: registra dal microfono e trascrive a pezzi di 4-12 secondi, tagliati alle pause; alla fine salva le note (Markdown) da copiare o condividere.
  Android non permette alle app di registrare l'audio delle chiamate: si sente solo il microfono.
- **Colori mentre ascolta**: blu = la voce arriva bene, giallo = un po' bassa, rosso = non sente niente o l'audio è distorto.
- Stesse regole del desktop: pulizia del testo (ehm, punteggiatura detta, tipografia francese e del Québec) e
  vocabolario personale (`sbagliato => corretto`, lo stesso file `vocabolario.txt` del computer).

- **Aggiornamenti**: una volta al giorno (e da ⋯ > Controlla aggiornamenti) l'app guarda le release su GitHub. Se c'è
  `parla-android_<versione>.apk` più nuovo, propone **Aggiorna**: lo scarica, controlla lo SHA-256 pubblicato da GitHub,
  che sia la stessa app con versione più alta e firmata con la chiave di Parlà (certificato fissato in `Updater.kt`),
  poi Android chiede la conferma. Si spegne da ⋯ > Aggiornamenti automatici. Le versioni di prova (firma di debug)
  non si aggiornano: va installato una volta l'APK della release.

Motore: **Parakeet TDT 0.6B v3** (NVIDIA, CC-BY-4.0) con **sherpa-onnx** (Apache-2.0), lo stesso modello int8 del desktop.
Al primo avvio l'app scarica il modello (490 MB, una volta sola, controllato con SHA-256). Servono circa 1 GB di RAM libera
e un telefono a 64 bit (arm64).

## Build

Serve il JDK 17+ e l'Android SDK (platform 35):

```sh
cd android
./gradlew testDebugUnitTest assembleDebug        # APK: app/build/outputs/apk/debug/app-debug.apk
./gradlew assembleDebug -Pemulator               # anche x86_64, per l'emulatore su PC
```

### Release firmata

Tutte le versioni devono essere firmate con **la stessa chiave**, altrimenti Android rifiuta l'aggiornamento.
La chiave non sta nel repository: si passa con le variabili `PARLA_KEYSTORE`, `PARLA_KEYSTORE_PASSWORD`,
`PARLA_KEY_ALIAS` (predefinito `parla`) e `PARLA_KEY_PASSWORD`.

```sh
sh android/tools/release-apk.sh      # -> dist/parla-android_<versione>.apk, da allegare alla release
```

Con i segreti `PARLA_KEYSTORE_B64` (il keystore in base64) e `PARLA_KEYSTORE_PASSWORD` nel repository, la CI lo
allega da sola a ogni release. Per una nuova versione: alzare `versionCode` e `versionName` in `app/build.gradle.kts`.

La libreria sherpa-onnx (`.aar`) viene scaricata dalla build e verificata con SHA-256 (vedi `app/build.gradle.kts`).

## Prove

- `CleanupParityTest`: la pulizia del testo deve dare esattamente il risultato del desktop su 2.610 casi
  (`tools/make_cleanup_cases.py` li rigenera da `src/parla/cleanup.py` e dalle frasi dei test Python).
- `EngineDeviceTest` (sul telefono o nell'emulatore, `./gradlew connectedDebugAndroidTest`): gli stessi casi con il motore
  regex di Android, e una trascrizione vera di `files/test.wav` se il modello è installato.

Le immagini (`res/drawable-nodpi`, `res/mipmap-*`) si rifanno dai loghi in `assets/` con `tools/make_android_assets.py`.
