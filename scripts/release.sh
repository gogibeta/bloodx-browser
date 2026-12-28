#!/bin/sh
# BloodX Release Builder & Packager (Linux x86_64)
set -eu

VERSION="${1:-0.4.1}"
ARCH="$(uname -m)"
OS="$(uname -s | tr '[:upper:]' '[:lower:]')"
OUT_DIR="${OUT_DIR:-./dist}"
mkdir -p "$OUT_DIR" ./bin

CC_BIN="${BLOOD_CC:-clang-19}"
if ! command -v "$CC_BIN" >/dev/null 2>&1; then
  CC_BIN="clang"
fi

echo "==> Checking & testing BloodX $VERSION ($OS-$ARCH) with BLOOD_CC=$CC_BIN"
BLOOD_CC="$CC_BIN" blood check --all-errors
BLOOD_CC="$CC_BIN" blood test
BLOOD_CC="$CC_BIN" blood build controller -o ./bin/bloodx
python3 tests/test_bloodx_static.py

ARCHIVE="$OUT_DIR/bloodx-v${VERSION}-${OS}-${ARCH}.tar.gz"
tar -czf "$ARCHIVE" bin/bloodx install.sh scripts/launch-cdp-fallback.sh README.md
sha256sum "$ARCHIVE" > "${ARCHIVE}.sha256"
echo "==> Packaged: $ARCHIVE"
cat "${ARCHIVE}.sha256"
