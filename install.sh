#!/bin/sh
# BloodX Installer (source build or prebuilt binary install)
set -eu

PREFIX="${BLOODX_INSTALL_DIR:-$HOME/.local/bin}"
mkdir -p "$PREFIX"

if [ -f "./bin/bloodx" ]; then
  cp "./bin/bloodx" "$PREFIX/bloodx"
  chmod +x "$PREFIX/bloodx"
elif command -v blood >/dev/null 2>&1 && [ -f "./workspace.blood" ]; then
  CC_BIN="${BLOOD_CC:-clang-19}"
  if ! command -v "$CC_BIN" >/dev/null 2>&1; then
    CC_BIN="clang"
  fi
  if [ ! -d "./deps/v8-blood/src" ]; then sh ./scripts/vendor_v8_blood.sh; fi
  mkdir -p ./bin
  BLOOD_CC="$CC_BIN" blood build controller -o ./bin/bloodx
  cp "./bin/bloodx" "$PREFIX/bloodx"
  chmod +x "$PREFIX/bloodx"
else
  echo "error: run from a BloodX release archive (with ./bin/bloodx) or a source checkout with 'blood' installed." >&2
  exit 1
fi

echo "Installed bloodx to $PREFIX/bloodx"
"$PREFIX/bloodx" doctor || true
