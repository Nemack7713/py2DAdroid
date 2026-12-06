#!/usr/bin/env bash
# adb install (silent install is not possible without device owner / MDM / root).
set -euo pipefail
APK="${1:-$(dirname "$0")/../android/app/build/outputs/apk/debug/app-debug.apk}"
adb devices | grep -q 'device$' || { echo "no authorised device (enable USB/wireless debugging)"; exit 1; }
adb install -r "$APK"
adb shell getconf PAGE_SIZE   # 4096 or 16384; informational
