#!/usr/bin/env python3
"""BloodX regression suite:
1. H2 mux collection source guards + live local H2 fixture --self-test (v0.74 cap=2 FAIL vs v0.75 2x8=16 PASS).
2. Live local H2 mux fixture against compiled bloodx binary (16 mixed css/js/font/img subresources,
   max concurrent streams == 8, batch histogram, priority order, zero duplicates, cookie/header parity,
   wall-time vs sequential baseline).
3. Interleaved A/B Suite40 harness (--self-test + per-build isolated HOME guard).
4. Version single-source-of-truth + README alignment + preservation guards.
"""
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import os
import subprocess
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
BIN = os.environ.get("BLOODX_BIN", str(ROOT / "bin" / "bloodx"))
def test_1_mux_collection_source_and_selftest():
  nat = (ROOT / "controller" / "native.blood").read_text()
  tls = (ROOT / "controller" / "tls_chrome.blood").read_text()
  suite = (ROOT / "controller" / "suite.blood").read_text()
  assert "if cand_urls.len() >= 2 { continue }" not in nat, "v0.74 cap=2 bottleneck still present"
  assert "cand_urls.len() >= 16 && mod_preloads.len() >= 16" in nat, "collection cap=16 missing"
  assert "cand_prios" in nat and "ord_urls" in nat, "priority partitioning missing"
  assert 'dest = "font"; mode = "cors"; prio = 2' in nat, "font CORS preload missing"
  assert "stream_done" in nat and "ccnt = if crem > 8 { 8 } else { crem }" in nat, "chunked 8-stream dispatch missing"
  assert "parsed[k] = false" in tls and "sts[k] = 0" in tls, "RST_STREAM mid-body reset guard missing"
  assert "h2_pool_close(mut s.h2_conn)" in suite, "suite H2 FD cleanup missing"
  assert ("round < 4" in nat or "round < 8" in nat) and "eff_probe_ck" in nat, "v0.74+ beacon/probe cookie parity missing"
  proc = subprocess.run(
    [sys.executable, str(ROOT / "scripts" / "h2_mux_fixture.py"), "--self-test"],
    capture_output=True, text=True, timeout=30,
  )
  assert proc.returncode == 0 and "H2_MUX_FIXTURE_SELFTEST_PASS" in proc.stdout, (
    f"h2_mux_fixture --self-test failed: rc={proc.returncode} out={proc.stdout} err={proc.stderr}"
  )
  print("PASS test_1_mux_collection_source_and_selftest")
def test_2_live_h2_mux_fixture():
  if not os.path.isfile(BIN):
    raise AssertionError(f"compiled bloodx binary missing at {BIN}")
  proc = subprocess.run(
    [sys.executable, str(ROOT / "scripts" / "h2_mux_fixture.py"), "--bin", BIN],
    capture_output=True, text=True, timeout=45,
  )
  assert proc.returncode == 0 and "H2_MUX_FIXTURE_LIVE_PASS" in proc.stdout, (
    f"live H2 mux fixture failed: rc={proc.returncode} out={proc.stdout} err={proc.stderr}"
  )
  print("PASS test_2_live_h2_mux_fixture", proc.stdout.strip())
def test_3_interleaved_harness_home_isolation():
  harness = (ROOT / "scripts" / "bench_interleaved_suite.py").read_text()
  assert "TemporaryDirectory" in harness and "HOME" in harness, "per-build HOME isolation missing"
  proc = subprocess.run(
    [sys.executable, str(ROOT / "scripts" / "bench_interleaved_suite.py"), "--self-test"],
    capture_output=True, text=True, timeout=15,
  )
  assert proc.returncode == 0 and "INTERLEAVED_HARNESS_SELFTEST_PASS" in proc.stdout, (
    f"interleaved harness self-test failed: {proc.stdout} {proc.stderr}"
  )
  print("PASS test_3_interleaved_harness_home_isolation")
def test_4_version_and_readme_alignment():
  inst = (ROOT / "install.sh").read_text()
  readme = (ROOT / "README.md").read_text()
  assert f'VERSION="{_V}"' in inst, f"install.sh version != {_V}"
  assert _V in readme, f"README missing {_V}"
  assert "WSL" in readme and "--uninstall" in readme, "README missing WSL/Uninstall sections"
  suite = (ROOT / "controller" / "suite.blood").read_text()
  assert "tlen >= 1000" in suite and "ChallengeKind.None" in suite, "Suite40 PASS criteria altered"
  print("PASS test_4_version_and_readme_alignment")
def main():
  test_1_mux_collection_source_and_selftest()
  test_2_live_h2_mux_fixture()
  test_3_interleaved_harness_home_isolation()
  test_4_version_and_readme_alignment()
  print("ALL current REGRESSIONS PASSED (4/4)")
if __name__ == "__main__":
  main()
