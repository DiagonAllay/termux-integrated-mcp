#!/usr/bin/env bash
# CI compiles only; no signing secrets or paid services.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
SRC="$(cd "${1:?clean Termux v0.118.3 checkout}" && pwd)"
: "${ANDROID_HOME:?Android SDK required}"
PIN=5b657c6adf4304e5198951ce815fe0205dcac29c
[[ "$(git -C "$SRC" rev-parse HEAD)" == "$PIN" ]] || { echo "Upstream commit mismatch"; exit 1; }
python3 "$ROOT/tests/test_gateway_pair_client.py"
python3 "$ROOT/tests/test_dashboard.py"
python3 "$ROOT/tests/test_gateway_recovery.py"
SCOPE_TEST_TMP="$(mktemp -d)"
trap 'rm -rf "$SCOPE_TEST_TMP"' EXIT
javac -d "$SCOPE_TEST_TMP" "$ROOT/overlay/app/src/main/java/com/termux/app/mca/McaAppScope.java" "$ROOT/tests/McaAppScopeTest.java"
java -cp "$SCOPE_TEST_TMP" com.termux.app.mca.McaAppScopeTest
javac -d "$SCOPE_TEST_TMP" "$ROOT/overlay/app/src/main/java/com/termux/app/mca/McaConfiguration.java" "$ROOT/tests/McaConfigurationTest.java"
java -cp "$SCOPE_TEST_TMP" com.termux.app.mca.McaConfigurationTest
python3 "$ROOT/apply-overlay.py" "$SRC"
# Retain upstream release config and naming. Request ABI splits; only publish ARM64.
cd "$SRC"
TERMUX_SPLIT_APKS_FOR_RELEASE_BUILDS=1 TERMUX_APP_VERSION_NAME=0.118.3-mca.4.9.8 \
  ./gradlew --no-daemon --console=plain :app:assembleRelease
APK="$SRC/app/build/outputs/apk/release/termux-app_release_arm64-v8a.apk"
test -f "$APK"
# Upstream explicitly renames the APK without the -unsigned suffix.
mkdir -p "$ROOT/out"
OUT="$ROOT/out/Termux-Integrated-V4-arm64-unsigned.apk"
cp "$APK" "$OUT"
# Bound artifact size; never upload multiple APKs or caches.
[[ $(stat -c '%s' "$OUT") -le 157286400 ]] || { echo "Artifact size exceeds 150 MiB bound"; exit 1; }
TOOLS="$ANDROID_HOME/build-tools/34.0.0"
# A public CI runner must never use the public upstream debug signing key.
if "$TOOLS/apksigner" verify "$OUT" >/dev/null 2>&1; then
  echo "Unexpected signed artifact. Refusing distribution from CI."; exit 1
fi
cd "$ROOT"
{
  echo "Upstream Termux source: $PIN"
  echo "Integration revision: $(git rev-parse HEAD)"
  echo "APK: unsigned ARM64 build"
  python3 verify-apk.py "$OUT" "$TOOLS/aapt"
  "$TOOLS/aapt" dump badging "$OUT"
} > out/BUILD-EVIDENCE.txt
(cd out && sha256sum Termux-Integrated-V4-arm64-unsigned.apk > SHA256SUMS)
cat out/SHA256SUMS
