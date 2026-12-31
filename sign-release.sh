#!/usr/bin/env bash
# Sign on a private trusted machine, never on the public CI runner.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
APK="$(realpath "${1:?path to verified unsigned ARM64 APK}")"
OUT="${2:-$ROOT/Termux-Integrated-V4.apk}"
: "${ANDROID_BUILD_TOOLS:?directory containing zipalign, aapt and apksigner}"
: "${KEYSTORE:?own private signing keystore}"
: "${KEY_ALIAS:?private key alias}"
: "${KEYSTORE_PASSWORD:?set locally}"
: "${KEY_PASSWORD:?set locally}"
python3 "$ROOT/verify-apk.py" "$APK" "$ANDROID_BUILD_TOOLS/aapt"
if "$ANDROID_BUILD_TOOLS/apksigner" verify "$APK" >/dev/null 2>&1; then
  echo "Expected unsigned APK"; exit 1
fi
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
"$ANDROID_BUILD_TOOLS/zipalign" -f -p 4 "$APK" "$TMP/aligned.apk"
"$ANDROID_BUILD_TOOLS/apksigner" sign --ks "$KEYSTORE" --ks-key-alias "$KEY_ALIAS" \
  --ks-pass env:KEYSTORE_PASSWORD --key-pass env:KEY_PASSWORD \
  --out "$OUT" "$TMP/aligned.apk"
"$ANDROID_BUILD_TOOLS/apksigner" verify --verbose --print-certs "$OUT"
python3 "$ROOT/verify-apk.py" "$OUT" "$ANDROID_BUILD_TOOLS/aapt"
sha256sum "$OUT"
