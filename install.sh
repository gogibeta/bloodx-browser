#!/bin/sh
# BloodX Browser installer — Linux x86-64.
# Clones or updates the source, builds bin/bloodx, links it into
# ~/.local/bin, and verifies with `bloodx doctor`. Re-run to update.
set -eu

REPO="https://github.com/gogibeta/bloodx-browser.git"
SRC="${BLOODX_SRC:-$HOME/.local/share/bloodx-browser}"
BIN_DIR="${BLOODX_BIN_DIR:-$HOME/.local/bin}"

fail() { echo "bloodx install: $1" >&2; exit 1; }

[ "$(uname -s)" = "Linux" ] || fail "Linux only for now (got $(uname -s))"
[ "$(uname -m)" = "x86_64" ] || fail "x86-64 only for now (got $(uname -m))"
command -v git >/dev/null 2>&1 || fail "git not found — install git first"
command -v blood >/dev/null 2>&1 || fail "Blood toolchain not found — install Blood v0.0.25 from https://blood-lang.org first"
command -v clang-19 >/dev/null 2>&1 || fail "clang-19 not found — install clang-19 and lld-19 first"

if [ -d "$SRC/.git" ]; then
  echo "Updating $SRC"
  git -C "$SRC" pull --ff-only
else
  echo "Cloning $REPO"
  mkdir -p "$(dirname "$SRC")"
  git clone "$REPO" "$SRC"
fi

cd "$SRC"
mkdir -p bin "$BIN_DIR"
echo "Building bin/bloodx"
BLOOD_CC=clang-19 blood build controller -o bin/bloodx
ln -sf "$SRC/bin/bloodx" "$BIN_DIR/bloodx"

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "Note: $BIN_DIR is not on your PATH — add it, then open a new terminal." ;;
esac

echo "Verifying"
"$BIN_DIR/bloodx" doctor
echo "Done. Try: bloodx goto https://example.com"
