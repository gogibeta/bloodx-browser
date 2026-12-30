#!/bin/sh
# BloodX Installer (source build or prebuilt binary install)
set -eu

VERSION="0.62.0"
PREFIX="${BLOODX_INSTALL_DIR:-$HOME/.local/bin}"

case "${1:-}" in
  --version|-v)
    echo "bloodx-installer $VERSION"
    exit 0
    ;;
  --help|-h)
    echo "Usage: install.sh [--version | --uninstall | --help]"
    echo "Installs bloodx to \$BLOODX_INSTALL_DIR (default: \$HOME/.local/bin)."
    exit 0
    ;;
  --uninstall)
    if [ -f "$PREFIX/bloodx" ]; then
      rm -f "$PREFIX/bloodx"
      echo "Uninstalled $PREFIX/bloodx"
    else
      echo "bloodx is not installed at $PREFIX/bloodx"
    fi
    exit 0
    ;;
esac

# CPU capability guard (#243): detect x86_64 AVX2 when running prebuilt x86-64-v3 binaries
if [ "$(uname -m)" = "x86_64" ] && [ -r /proc/cpuinfo ]; then
  if ! grep -qw avx2 /proc/cpuinfo; then
    echo "warning: CPU lacks AVX2 (x86-64-v3); building from source for this CPU is recommended." >&2
  fi
fi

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

echo "Installed bloodx $VERSION to $PREFIX/bloodx"
"$PREFIX/bloodx" doctor || true
