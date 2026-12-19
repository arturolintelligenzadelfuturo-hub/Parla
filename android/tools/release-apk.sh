#!/bin/sh
# Builds the signed release APK as dist/parla-android_<version>.apk, ready to attach to a GitHub release.
# Needs the release key (the same for every version, or phones refuse the update):
#   PARLA_KEYSTORE, PARLA_KEYSTORE_PASSWORD, PARLA_KEY_ALIAS (default parla), PARLA_KEY_PASSWORD
# Phones with Parlà find the new version by themselves (⋯ > Controlla aggiornamenti, or once a day).
set -eu
cd "$(dirname "$0")/.."
: "${PARLA_KEYSTORE:?set PARLA_KEYSTORE to the release keystore}"
: "${PARLA_KEYSTORE_PASSWORD:?set PARLA_KEYSTORE_PASSWORD}"
./gradlew -q testDebugUnitTest assembleRelease
VER=$(sed -n 's/.*versionName = "\(.*\)".*/\1/p' app/build.gradle.kts)
mkdir -p ../dist
OUT=../dist/parla-android_$VER.apk
cp app/build/outputs/apk/release/app-release.apk "$OUT"
"${ANDROID_HOME:-$HOME/Android/Sdk}"/build-tools/*/apksigner verify --print-certs "$OUT" | grep -i 'SHA-256' || true
sha256sum "$OUT"
