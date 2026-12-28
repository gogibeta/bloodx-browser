#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"

echo "=== [1/3] Pure-Blood Unit Tests (ulimit -s 65536; blood test) ==="
ulimit -s 65536; blood test

echo "=== [2/3] Native Integration, Network, Fingerprint, TLS & Site-Matrix Tests ==="
if [ ! -x ./bin/bloodx ]; then
  (cd controller && blood build --release -o ../bin/bloodx)
fi
python3 tests/run_integration_matrix.py

echo "=== [3/3] MCP 78/78 Smoke Suite (stdio + multi-session HTTP) ==="
python3 scripts/test_mcp_78.py
