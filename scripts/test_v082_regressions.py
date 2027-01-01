#!/usr/bin/env python3
import http.server, os, re, socketserver, subprocess, sys, tempfile, threading
from pathlib import Path
R = Path(__file__).resolve().parent.parent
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
def audit_v082(nat, ste):
  errs = []
  if "fn fire_pagehide_and_flush(" not in nat: errs.append("missing fire_pagehide_and_flush")
  if nat.count("fire_pagehide_and_flush(mut s,") < 5: errs.append("missing pagehide calls across nav/js_hop/POST")
  if "if !ssr_rich { flush_pending_beacons(" in nat: errs.append("ssr_rich gate still blocks flush_pending_beacons")
  if nat.count("flush_pending_beacons(mut s, mut sess,") < 5: errs.append("missing flush_pending_beacons in click/type/fill/press_key")
  if "fire_pagehide_and_flush(mut s, out.final_url)\n                let is_self_reload" not in nat: errs.append("missing js_hop reload pagehide flush")
  if "let wout = native_fetch_with_ref(mut s, root_u" in nat: errs.append("warmup still raw fetch without V8/beacons")
  if "tlen >= 1000 ||" not in ste or "ChallengeKind.None" not in ste: errs.append("Suite40 PASS criteria weakened")
  return errs
print("=== v082 source + negative-control guards ===")
errs = audit_v082(NAT, STE)
ok("v082_source_guards", not errs, str(errs))
neg_cases = [
  ("v081_no_pagehide_helper", NAT.replace("fn fire_pagehide_and_flush(", "fn legacy_x("), STE),
  ("v081_ssr_rich_beacon_gate", NAT.replace("    flush_pending_beacons(mut s, mut sess, page_url, adj_hop_t0)", "    if !ssr_rich { flush_pending_beacons(mut s, mut sess, page_url, adj_hop_t0) }"), STE),
  ("v081_no_jhop_pagehide", NAT.replace("fire_pagehide_and_flush(mut s, out.final_url)\n                let is_self_reload", "let is_self_reload"), STE),
  ("v081_warmup_raw_fetch", NAT + "\n// let wout = native_fetch_with_ref(mut s, root_u", STE),
  ("weak_suite_pass", NAT, STE.replace("tlen >= 1000 ||", "tlen >= 100 ||")),
]
bad_neg = [n for n, nt, st in neg_cases if not audit_v082(nt, st)]
ok("v082_negative_controls_all_fail_on_v081", not bad_neg, f"missed={bad_neg}")
disk_regs = len(list((R / "scripts").glob("test_v*_regressions.py")))
sh_regs = len(re.findall(r"test_v\d+_regressions\.py", SH))
ok("v082_registered_and_version", "test_v082_regressions.py" in SH and f'version: "{_V}"' in (R / "controller/package.blood").read_text(encoding="utf-8") and disk_regs == sh_regs, f"disk={disk_regs} sh={sh_regs}")
print("=== v082 local HTTP first-vs-repeat sequence fixture ===")
SEQ = []
class _H(http.server.BaseHTTPRequestHandler):
  def log_message(self, *a): pass
  def do_GET(self):
    ck = self.headers.get("Cookie", "")
    SEQ.append(("GET", self.path, ck))
    if self.path == "/guard":
      if "PH=1" in ck and "SG=1" in ck:
        b = b"<html><body><p>SERP_OK</p></body></html>"
      else:
        b = b"<html><body><script>window.addEventListener('pagehide',()=>{navigator.sendBeacon('/ph','1');});document.cookie='SG=1; Path=/';location.reload();</script></body></html>"
      self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    elif self.path == "/form":
      b = b"<html><body><form action='/search' method='GET'><input name='q' value='hi'><button id='go' type='submit'>Go</button></form><script>document.querySelector('form').addEventListener('submit',()=>{navigator.sendBeacon('/ph','f=1');});</script></body></html>"
      self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    elif self.path.startswith("/search"):
      b = f"<html><body><p>ck={ck}</p></body></html>".encode()
      self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    else:
      self.send_response(204); self.end_headers()
  def do_POST(self):
    n = int(self.headers.get("Content-Length", "0"))
    if n: self.rfile.read(n)
    SEQ.append(("POST", self.path, self.headers.get("Cookie", "")))
    self.send_response(204); self.send_header("Set-Cookie", "PH=1; Path=/; Max-Age=60"); self.end_headers()
srv = socketserver.TCPServer(("127.0.0.1", 0), _H)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
  if not BIN.exists():
    sk("v082_live_first_hop_pagehide_and_beacon", "bin/bloodx absent in sandbox")
  else:
    with tempfile.TemporaryDirectory() as td:
      env = dict(os.environ, BLOODX_PROFILE_DIR=td)
      r = subprocess.run([str(BIN), "fetch", f"http://127.0.0.1:{port}/guard", "--dump", "text"], capture_output=True, text=True, timeout=20, env=env)
      ph_i = next((i for i, (m, p, _) in enumerate(SEQ) if m == "POST" and p == "/ph"), -1)
      ok("v082_live_first_hop_pagehide_and_beacon", r.returncode == 0 and "SERP_OK" in r.stdout and ph_i > 0 and any(i > ph_i and p == "/guard" and "PH=1" in ck for i, (m, p, ck) in enumerate(SEQ)), f"seq={SEQ} out={r.stdout[:120]}")
finally:
  srv.shutdown(); srv.server_close()
print(f"RESULT: {P} passed, {F} failed, {S} skipped")
sys.exit(1 if F else 0)
