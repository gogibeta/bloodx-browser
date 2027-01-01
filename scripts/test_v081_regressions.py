#!/usr/bin/env python3
"""v081 regressions: RFC 6265 Expires/Max-Age epoch rotation, beacon drain/flush, Suite40 honesty."""
import http.server, json, os, re, socketserver, subprocess, sys, tempfile, threading
from pathlib import Path

R = Path(__file__).resolve().parent.parent
COOK = (R / "engine/cookies.blood").read_text(encoding="utf-8")
NAT = (R / "controller/native.blood").read_text(encoding="utf-8")
STE = (R / "controller/suite.blood").read_text(encoding="utf-8")
SH = (R / "scripts/run_all_tests.sh").read_text(encoding="utf-8")
_V = re.search(r'version:\s*"([^"]+)"', (R / "engine/package.blood").read_text(encoding="utf-8")).group(1)
BIN = R / "bin/bloodx"
P = F = S = 0

def ok(n, c, d=""):
  global P, F
  if c: P += 1; print(f"  PASS  {n}")
  else: F += 1; print(f"  FAIL  {n}" + (f" ({d})" if d else ""))

def sk(n, r):
  global S; S += 1; print(f"  SKIP  {n} ({r})")

def audit_v081(cook, nat, ste):
  errs = []
  if "pub expires_at: i64" not in cook: errs.append("missing expires_at")
  if "pub fn parse_http_date_epoch(" not in cook: errs.append("missing parse_http_date_epoch")
  if "pub fn jar_prune_expired(" not in cook: errs.append("missing jar_prune_expired")
  if "pub fn jar_ingest_set_cookie_at(" not in cook: errs.append("missing jar_ingest_set_cookie_at")
  if "yr < 2026" in cook: errs.append("hardcoded yr < 2026")
  if "fn now_epoch_sec() -> i64" not in nat: errs.append("missing now_epoch_sec")
  if "jar_ingest_set_cookie_at(" not in nat: errs.append("no jar_ingest_set_cookie_at calls")
  if "jar_prune_expired(" not in nat: errs.append("no jar_prune_expired calls")
  if "fn flush_pending_beacons(" not in nat: errs.append("missing flush_pending_beacons")
  if "beacon_reqs < 4 && cur_ms < 900" in nat: errs.append("legacy 900ms beacon cap")
  if "beacon_reqs < 8 && cur_ms < 2200" not in nat: errs.append("missing 2200ms beacon budget")
  if "&& engine.jar_has_persistent(s.cookie_jar)" in nat: errs.append("stale cookies.json persistence gate")
  if "tlen >= 1000 ||" not in ste: errs.append("Suite40 PASS criteria weakened")
  return errs

print("=== v081 source + negative-control guards ===")
errs = audit_v081(COOK, NAT, STE)
ok("v081_source_guards", not errs, str(errs))
neg_cases = [
  ("v080_yr2026", COOK + "\n// yr < 2026", NAT, STE),
  ("v080_beacon900", COOK, NAT.replace("beacon_reqs < 8 && cur_ms < 2200", "beacon_reqs < 4 && cur_ms < 900"), STE),
  ("v080_persist_gate", COOK, NAT + "\n// && engine.jar_has_persistent(s.cookie_jar)", STE),
  ("weak_suite_pass", COOK, NAT, STE.replace("tlen >= 1000 ||", "tlen >= 100 &&")),
]
bad_neg = [n for n, c, nt, st in neg_cases if not audit_v081(c, nt, st)]
ok("v081_negative_controls_all_fail_on_v080", not bad_neg, f"missed={bad_neg}")
ok("v081_registered_and_version", "test_v081_regressions.py" in SH and f'version: "{_V}"' in (R / "controller/package.blood").read_text(encoding="utf-8") and len(list((R / "scripts").glob("test_v*_regressions.py"))) == len(re.findall(r"test_v\d+_regressions\.py", SH)))

print("=== v081 local HTTP token-lifecycle fixture ===")
HITS = []
class _H(http.server.BaseHTTPRequestHandler):
  def log_message(self, *a): pass
  def do_GET(self):
    ck = self.headers.get("Cookie", "")
    HITS.append(("GET", self.path, ck))
    if self.path == "/":
      self.send_response(200); self.send_header("Content-Type", "text/html")
      self.send_header("Set-Cookie", "TOK=fresh1; Path=/; Max-Age=2")
      self.send_header("Set-Cookie", "OLD=dead0; Path=/; Expires=Wed, 01 Jan 2026 00:00:00 GMT")
      b = b"<html><body><script>navigator.sendBeacon('/b','p=1');</script><p>home</p></body></html>"
      self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    elif self.path.startswith("/search"):
      self.send_response(200); self.send_header("Content-Type", "text/html")
      b = f"<html><body><p>ck={ck}</p></body></html>".encode()
      self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    else:
      self.send_response(204); self.end_headers()
  def do_POST(self):
    n = int(self.headers.get("Content-Length", "0"))
    if n: self.rfile.read(n)
    HITS.append(("POST", self.path, self.headers.get("Cookie", "")))
    self.send_response(204); self.send_header("Set-Cookie", "BCN=ok1; Path=/; Max-Age=60"); self.end_headers()

srv = socketserver.TCPServer(("127.0.0.1", 0), _H)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
  if not BIN.exists():
    sk("v081_live_beacon_and_expiry", "bin/bloodx absent in sandbox")
  else:
    with tempfile.TemporaryDirectory() as td:
      env = dict(os.environ, BLOODX_PROFILE_DIR=td)
      r1 = subprocess.run([str(BIN), "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"], capture_output=True, text=True, timeout=20, env=env)
      r2 = subprocess.run([str(BIN), "fetch", f"http://127.0.0.1:{port}/search?q=1", "--dump", "text"], capture_output=True, text=True, timeout=20, env=env)
      cpath = Path(td) / "cookies.json"
      cs = cpath.read_text() if cpath.exists() else ""
      ok("v081_live_beacon_and_expiry", r1.returncode == 0 and r2.returncode == 0 and any(m == "POST" and p == "/b" for m, p, _ in HITS) and "OLD=dead0" not in r2.stdout and "BCN=ok1" in r2.stdout and "OLD" not in cs, f"hits={HITS} out={r2.stdout[:120]}")
finally:
  srv.shutdown(); srv.server_close()

print(f"RESULT: {P} passed, {F} failed, {S} skipped")
sys.exit(1 if F else 0)
