#!/usr/bin/env bash
# Debug build, or a signed release when KEYSTORE is set. Replaces the original suite's
# PowerShell-calling-bash scripts with one portable shell script.
#   scripts/build_apk.sh                       -> android/app/build/outputs/apk/debug/
#   KEYSTORE=... KS_ALIAS=... scripts/build_apk.sh release   (prompts for the password; never put it on the command line)
set -euo pipefail
cd "$(dirname "$0")/../android"
python3 -c "import sys; sys.exit(0)"   # fail early if python3 is missing (the docs site is regenerated first)
(cd .. && PYTHONPATH=src python3 -m docroute docs build >/dev/null && PYTHONPATH=src python3 -m docroute docs check)
if [ "${1:-debug}" = "release" ]; then
  : "${KEYSTORE:?set KEYSTORE}" ; : "${KS_ALIAS:?set KS_ALIAS}"
  ./gradlew :app:assembleRelease
  APK=$(ls app/build/outputs/apk/release/*-unsigned.apk app/build/outputs/apk/release/*.apk 2>/dev/null | head -1)
  BT="${ANDROID_HOME:?set ANDROID_HOME}/build-tools/$(ls "$ANDROID_HOME/build-tools" | sort -V | tail -1)"
  "$BT/zipalign" -f -P 16 4 "$APK" app/build/outputs/apk/release/aligned.apk   # -P 16: 16 KB page alignment for uncompressed .so
  "$BT/apksigner" sign --ks "$KEYSTORE" --ks-key-alias "$KS_ALIAS" --out app/build/outputs/apk/release/DocRoute-release.apk app/build/outputs/apk/release/aligned.apk
  "$BT/apksigner" verify app/build/outputs/apk/release/DocRoute-release.apk && echo "signed OK"
else
  ./gradlew :app:assembleDebug
fi
