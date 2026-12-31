#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
bash "$ROOT/ci-build.sh" "${1:?path to pinned clean Termux checkout}"
bash "$ROOT/sign-release.sh" "$ROOT/out/Termux-Integrated-V4-arm64-unsigned.apk"
