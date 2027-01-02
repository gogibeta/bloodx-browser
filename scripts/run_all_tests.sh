#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"

echo "=== [1/4] Pure-Blood Unit Tests (ulimit -s 65536; blood test) ==="
ulimit -s 65536; blood test

echo "=== [2/4] Native Integration, Network, Fingerprint, TLS & Site-Matrix Tests ==="
if [ ! -x ./bin/bloodx ]; then
  (cd controller && blood build --release -o ../bin/bloodx)
fi
python3 tests/run_integration_matrix.py

echo "=== [3/4] MCP 78/78 Smoke Suite (stdio + multi-session HTTP) ==="
python3 scripts/test_mcp_78.py

echo "=== [4/4] v0.15-v0.17 Proven-Cause Regressions (Zero-Env Defaults, Subresources, SearchGuard Cookies, TLS1.2, Polymer, Svelte5/Vite) ==="
python3 scripts/test_v015_regressions.py
python3 scripts/test_v016_regressions.py
python3 scripts/test_v017_regressions.py
python3 scripts/test_v018_regressions.py
python3 scripts/test_v019_regressions.py
python3 scripts/test_v020_regressions.py
python3 scripts/test_v021_regressions.py
python3 scripts/test_v022_regressions.py
python3 scripts/test_v023_regressions.py
python3 scripts/test_v024_regressions.py
python3 scripts/test_v025_regressions.py
python3 scripts/test_v026_regressions.py
python3 scripts/test_v027_regressions.py
python3 scripts/test_v028_regressions.py
python3 scripts/test_v029_regressions.py
python3 scripts/test_v030_regressions.py
python3 scripts/test_v031_regressions.py
python3 scripts/test_v032_regressions.py
python3 scripts/test_v033_regressions.py
python3 scripts/test_v034_regressions.py
python3 scripts/test_v035_regressions.py
python3 scripts/test_v036_regressions.py
python3 scripts/test_v037_regressions.py
python3 scripts/test_v038_regressions.py
python3 scripts/test_v039_regressions.py
python3 scripts/test_v040_regressions.py
python3 scripts/test_v041_regressions.py
python3 scripts/test_v042_regressions.py
python3 scripts/test_v043_regressions.py
python3 scripts/test_v044_regressions.py
python3 scripts/test_v045_regressions.py
python3 scripts/test_v046_regressions.py
python3 scripts/test_v047_regressions.py
python3 scripts/test_v048_regressions.py

python3 scripts/test_v049_regressions.py

python3 scripts/test_v050_regressions.py

python3 scripts/test_v051_regressions.py

python3 scripts/test_v052_regressions.py

python3 scripts/test_v053_regressions.py
python3 scripts/test_v054_regressions.py
python3 scripts/test_v055_regressions.py
python3 scripts/test_v056_regressions.py
python3 scripts/test_v057_regressions.py
python3 scripts/test_v058_regressions.py
python3 scripts/test_v059_regressions.py
python3 scripts/test_v060_regressions.py
python3 scripts/test_v061_regressions.py
python3 scripts/test_v062_regressions.py
python3 scripts/test_v063_regressions.py
python3 scripts/test_v064_regressions.py
python3 scripts/test_v065_regressions.py
python3 scripts/test_v066_regressions.py
python3 scripts/test_v067_regressions.py
python3 scripts/test_v068_regressions.py
python3 scripts/test_v069_regressions.py
python3 scripts/test_v070_regressions.py
python3 scripts/test_v071_regressions.py
python3 scripts/test_v072_regressions.py
python3 scripts/test_v073_regressions.py
python3 scripts/test_v074_regressions.py
python3 scripts/test_v075_regressions.py
python3 scripts/test_v076_regressions.py
python3 scripts/test_v077_regressions.py
python3 scripts/test_v078_regressions.py
python3 scripts/test_v079_regressions.py
python3 scripts/test_v080_regressions.py
python3 scripts/test_v081_regressions.py
python3 scripts/test_v082_regressions.py
python3 scripts/test_v083_regressions.py
python3 scripts/test_v084_regressions.py
python3 scripts/test_v085_regressions.py
python3 scripts/test_v086_regressions.py
python3 scripts/test_v087_regressions.py
python3 scripts/test_v088_regressions.py
python3 scripts/test_v089_regressions.py
python3 scripts/test_v090_regressions.py
python3 scripts/test_v091_regressions.py
python3 scripts/test_v092_regressions.py
python3 scripts/test_v093_regressions.py
