#!/usr/bin/env python3
"""BloodX deterministic interleaved A/B Suite40 median harness.

Alternates build execution order across rounds (Round 0: A->B, Round 1: B->A, ...)
on the identical 40-site matrix so live network/CDN drift cancels symmetrically.
Reports per-round medians/p95/PSS, per-site paired deltas (B - A), median-of-medians,
nonparametric 95% confidence interval for the median paired delta, sign counts,
and top movers. Supports --self-test for deterministic offline verification.
"""
import argparse
import json
import math
import re
import statistics
import subprocess
import os
import sys
import tempfile
SITE_RE = re.compile(
  r"^(PASS|PARTIAL|FAIL)\s+\|\s+path=(\S+)\s+\|\s+text=(\d+)\s+\|\s+(\d+)ms\s+\|\s+challenge=(\S+)\s+\|\s+(\S+)$"
)
SUM_RE = re.compile(
  r"^SUMMARY:\s+pass=(\d+)\s+partial=(\d+)\s+fail=(\d+)\s+total=(\d+)\s+native=(\d+)\s+median_ms=(\d+)\s+p95_ms=(\d+)\s+ctrl_pss_kb=(\d+)$"
)
def parse_suite_output(text):
  sites = {}
  summary = {}
  for ln in text.splitlines():
    ln = ln.strip()
    m = SITE_RE.match(ln)
    if m:
      sites[m.group(6)] = {
        "verdict": m.group(1),
        "path": m.group(2),
        "text": int(m.group(3)),
        "ms": int(m.group(4)),
        "challenge": m.group(5),
      }
      continue
    sm = SUM_RE.match(ln)
    if sm:
      summary = {
        "pass": int(sm.group(1)),
        "partial": int(sm.group(2)),
        "fail": int(sm.group(3)),
        "total": int(sm.group(4)),
        "native": int(sm.group(5)),
        "median_ms": int(sm.group(6)),
        "p95_ms": int(sm.group(7)),
        "ctrl_pss_kb": int(sm.group(8)),
      }
  return sites, summary
def median_ci_95(values):
  """Exact order-statistic 95% CI for the median (normal approx for n >= 6)."""
  xs = sorted(values)
  n = len(xs)
  if n == 0:
    return (0.0, 0.0, 0.0)
  med = float(statistics.median(xs))
  if n < 6:
    return (med, float(xs[0]), float(xs[-1]))
  half = 1.96 * math.sqrt(n) / 2.0
  lo_i = max(0, int(math.floor(n / 2.0 - half)) - 1)
  hi_i = min(n - 1, int(math.ceil(n / 2.0 + half)) - 1)
  return (med, float(xs[lo_i]), float(xs[hi_i]))
def analyze_rounds(rounds_a, rounds_b, label_a="A", label_b="B"):
  all_urls = sorted(set().union(*(r[0].keys() for r in rounds_a), *(r[0].keys() for r in rounds_b)))
  paired_site_deltas = {}
  for u in all_urls:
    ds = []
    for (sa, _), (sb, _) in zip(rounds_a, rounds_b):
      if u in sa and u in sb:
        ds.append(sb[u]["ms"] - sa[u]["ms"])
    if ds:
      paired_site_deltas[u] = float(statistics.median(ds))
  delta_vals = list(paired_site_deltas.values())
  med_delta, ci_lo, ci_hi = median_ci_95(delta_vals)
  faster_b = sum(1 for d in delta_vals if d < 0)
  slower_b = sum(1 for d in delta_vals if d > 0)
  tied = sum(1 for d in delta_vals if d == 0)
  meds_a = [s.get("median_ms", 0) for _, s in rounds_a]
  meds_b = [s.get("median_ms", 0) for _, s in rounds_b]
  movers = sorted(paired_site_deltas.items(), key=lambda kv: abs(kv[1]), reverse=True)[:5]
  return {
    "label_a": label_a,
    "label_b": label_b,
    "rounds": len(rounds_a),
    "sites_paired": len(delta_vals),
    "median_of_medians_a_ms": float(statistics.median(meds_a)) if meds_a else 0.0,
    "median_of_medians_b_ms": float(statistics.median(meds_b)) if meds_b else 0.0,
    "paired_delta_median_ms": med_delta,
    "paired_delta_ci95_ms": [ci_lo, ci_hi],
    "b_faster_sites": faster_b,
    "b_slower_sites": slower_b,
    "tied_sites": tied,
    "top_movers": [{"url": u, "delta_ms": d} for u, d in movers],
    "round_summaries_a": [s for _, s in rounds_a],
    "round_summaries_b": [s for _, s in rounds_b],
  }
def run_one(bin_path, sites_n, mode, home_dir=None):
  cmd = [bin_path, "suite", str(sites_n)]
  if mode == "maglev":
    cmd.append("--js-jit=maglev")
  env = dict(os.environ)
  if home_dir:
    env["HOME"] = home_dir
  proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=300)
  if proc.returncode != 0:
    raise RuntimeError(f"{bin_path} exited {proc.returncode}: {proc.stderr[:300]}")
  return parse_suite_output(proc.stdout)
def self_test():
  rounds_a, rounds_b = [], []
  order_log = []
  for r in range(3):
    drift = [0, 80, -40][r]
    order = ("A", "B") if r % 2 == 0 else ("B", "A")
    order_log.append(order)
    lines_a, lines_b = [], []
    for i in range(10):
      base = 200 + i * 25 + drift
      ms_a = base
      ms_b = base - 20
      lines_a.append(f"PASS | path=native | text=2000 | {ms_a}ms | challenge=\"None\" | https://site{i}.test/")
      lines_b.append(f"PASS | path=native | text=2000 | {ms_b}ms | challenge=\"None\" | https://site{i}.test/")
    lines_a.append(f"SUMMARY: pass=10 partial=0 fail=0 total=10 native=10 median_ms={325+drift} p95_ms={425+drift} ctrl_pss_kb=22000")
    lines_b.append(f"SUMMARY: pass=10 partial=0 fail=0 total=10 native=10 median_ms={305+drift} p95_ms={405+drift} ctrl_pss_kb=22000")
    rounds_a.append(parse_suite_output("\n".join(lines_a)))
    rounds_b.append(parse_suite_output("\n".join(lines_b)))
  rep = analyze_rounds(rounds_a, rounds_b, "vA", "vB")
  assert order_log == [("A", "B"), ("B", "A"), ("A", "B")], order_log
  assert rep["sites_paired"] == 10 and rep["paired_delta_median_ms"] == -20.0, rep
  assert rep["paired_delta_ci95_ms"] == [-20.0, -20.0] and rep["b_faster_sites"] == 10, rep
  print("INTERLEAVED_HARNESS_SELFTEST_PASS", json.dumps(rep))
def main():
  ap = argparse.ArgumentParser(description="Deterministic interleaved A/B Suite40 median harness")
  ap.add_argument("--a", help="Path to baseline bloodx binary (A)")
  ap.add_argument("--b", help="Path to candidate bloodx binary (B)")
  ap.add_argument("--label-a", default="A")
  ap.add_argument("--label-b", default="B")
  ap.add_argument("--rounds", type=int, default=3)
  ap.add_argument("--sites", type=int, default=40)
  ap.add_argument("--mode", choices=["jitless", "maglev"], default="jitless")
  ap.add_argument("--json-out", default="")
  ap.add_argument("--self-test", action="store_true")
  args = ap.parse_args()
  if args.self_test:
    self_test()
    return
  if not args.a or not args.b:
    ap.error("--a and --b are required unless --self-test is set")
  rounds_a, rounds_b = [], []
  with tempfile.TemporaryDirectory(prefix="bx_ab_home_") as tmp_home:
    home_a = os.path.join(tmp_home, "home_a")
    home_b = os.path.join(tmp_home, "home_b")
    os.makedirs(home_a, exist_ok=True)
    os.makedirs(home_b, exist_ok=True)
    for r in range(args.rounds):
      if r % 2 == 0:
        print(f"[round {r+1}/{args.rounds}] {args.label_a} -> {args.label_b}", flush=True)
        ra = run_one(args.a, args.sites, args.mode, home_a)
        rb = run_one(args.b, args.sites, args.mode, home_b)
      else:
        print(f"[round {r+1}/{args.rounds}] {args.label_b} -> {args.label_a}", flush=True)
        rb = run_one(args.b, args.sites, args.mode, home_b)
        ra = run_one(args.a, args.sites, args.mode, home_a)
      rounds_a.append(ra)
      rounds_b.append(rb)
      print(f"  {args.label_a}: med={ra[1].get('median_ms')}ms p95={ra[1].get('p95_ms')}ms pass={ra[1].get('pass')}", flush=True)
      print(f"  {args.label_b}: med={rb[1].get('median_ms')}ms p95={rb[1].get('p95_ms')}ms pass={rb[1].get('pass')}", flush=True)
  rep = analyze_rounds(rounds_a, rounds_b, args.label_a, args.label_b)
  out_s = json.dumps(rep, indent=2)
  print(out_s)
  if args.json_out:
    with open(args.json_out, "w") as f:
      f.write(out_s + "\n")
if __name__ == "__main__":
  main()
