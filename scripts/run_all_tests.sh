#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"

echo "=== [1/2] Pure-Blood Unit Tests (ulimit -s 65536; blood test) ==="
ulimit -s 65536; blood test

echo "=== [2/2] Native Integration, Network, Fingerprint, TLS & Site-Matrix Tests ==="
if [ ! -x ./bin/bloodx ]; then
  blood build controller -o bin/bloodx
fi
python3 tests/run_integration_matrix.py
