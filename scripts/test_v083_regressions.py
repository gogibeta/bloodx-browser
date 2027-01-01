#!/usr/bin/env python3
"""v083 regressions: beacon drain-to-quiescence, non-blocking hasNet, allow_long 2200ms, Suite40 honesty."""
import http.server, os, re, socketserver, subprocess, sys, tempfile, threading
from pathlib import Path

R = Path(__file__).resolve().parent.parent
NAT = (R / "controller/native.blood").read_text(encoding="utf-8")
WB = (R / "v8bridge/web_bootstrap.blood").read_text(encoding="utf-8")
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

def audit_v083(nat, wb, ste):
 errs = []
 if 'r.method !== "__BEACON_POST__" && r.method !== "__BEACON_GET__"' not in wb: errs.append("beacons block hasNet timers")
 if "if pass >= 4 || sent >= 16 || (std.perf.now_ns() - f_t0) / 1_000_000 > 1200" not in nat or "if pass_sent == 0 { break }" not in nat: errs.append("flush_pending_beacons not drain-to-quiescence")
 if "sent >= 4 || (std.perf.now_ns() - f_t0) / 1_000_000 > 400" in nat: errs.append("legacy 4-beacon/400ms cap present")
 if "beacon_reqs < 16 && cur_ms < drain_cap_ms" not in nat or "beacon_reqs < 16 && elapsed_ms < eff_cap" not in nat: errs.append("missing quiescence beacon cap in drain_network")
 if "!ssr_rich && pre_el < 2200" not in nat or "!ssr_rich && mid_el < 2200" not in nat: errs.append("allow_long threshold not raised to 2200ms")
 if "fire_pagehide_and_flush(mut s, out.final_url)" not in nat: errs.append("direct/form js_hop pagehide flush missing")
 if "tlen >= 1000 ||" not in ste or "ChallengeKind.None" not in ste: errs.append("Suite40 PASS criteria weakened")
 return errs

print("=== v083 source + negative-control guards ===")
errs = audit_v083(NAT, WB, STE)
ok("v083_source_guards", not errs, str(errs))
neg_cases = [
 ("v082_beacon_blocks_hasnet", NAT, WB.replace(' && r.method !== "__BEACON_POST__" && r.method !== "__BEACON_GET__"', ""), STE),
 ("v082_fpb_4cap_400ms", NAT.replace("if pass_sent == 0 { break }", "if sent >= 4 || (std.perf.now_ns() - f_t0) / 1_000_000 > 400 { break }"), WB, STE),
 ("v082_beacon_round8_cap", NAT.replace("beacon_reqs < 16 && cur_ms < drain_cap_ms", "beacon_reqs < 8 && cur_ms < 2200 && round < 8"), WB, STE),
 ("v082_allow_long_1600", NAT.replace("!ssr_rich && pre_el < 2200", "!ssr_rich && pre_el < 1600"), WB, STE),
 ("weak_suite_pass", NAT, WB, STE.replace("tlen >= 1000 ||", "tlen >= 100 ||")),
]
bad_neg = [n for n, nt, wb_s, st in neg_cases if not audit_v083(nt, wb_s, st)]
ok("v083_negative_controls_all_fail_on_v082", not bad_neg, f"missed={bad_neg}")
disk_regs = len(list((R / "scripts").glob("test_v*_regressions.py")))
sh_regs = len(re.findall(r"test_v\d+_regressions\.py", SH))
ok("v083_registered_and_version", "test_v083_regressions.py" in SH and f'version: "{_V}"' in (R / "controller/package.blood").read_text(encoding="utf-8") and disk_regs == sh_regs, f"disk={disk_regs} sh={sh_regs}")

print("=== v083 local HTTP quiescence (>4 beacons) determinism fixture ===")
SEQ = []
class _H(http.server.BaseHTTPRequestHandler):
 def log_message(self, *a): pass
 def do_GET(self):
  ck = self.headers.get("Cookie", "")
  SEQ.append(("GET", self.path, ck))
  if self.path == "/q":
   if "B6=1" in ck and "SG=1" in ck:
    b = b"<html><body><p>QUIESCENT_SERP_OK</p></body></html>"
   else:
    b = b"<html><body><script>window.addEventListener('pagehide',()=>{for(let i=1;i<=6;i++)navigator.sendBeacon('/b/'+i,'i='+i);});document.cookie='SG=1; Path=/';location.reload();</script></body></html>"
   self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
  else:
   self.send_response(204); self.end_headers()
 def do_POST(self):
  n = int(self.headers.get("Content-Length", "0"))
  if n: self.rfile.read(n)
  SEQ.append(("POST", self.path, self.headers.get("Cookie", "")))
  self.send_response(204)
  if self.path == "/b/6": self.send_header("Set-Cookie", "B6=1; Path=/; Max-Age=60")
  self.end_headers()

srv = socketserver.TCPServer(("127.0.0.1", 0), _H)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
 if not BIN.exists():
  sk("v083_live_quiescence_6_beacons", "bin/bloodx absent in sandbox")
 else:
  with tempfile.TemporaryDirectory() as td:
   env = dict(os.environ, BLOODX_PROFILE_DIR=td)
   r = subprocess.run([str(BIN), "fetch", f"http://127.0.0.1:{port}/q", "--dump", "text"], capture_output=True, text=True, timeout=20, env=env)
   b6_i = next((i for i, (m, p, _) in enumerate(SEQ) if m == "POST" and p == "/b/6"), -1)
   ok("v083_live_quiescence_6_beacons", r.returncode == 0 and "QUIESCENT_SERP_OK" in r.stdout and b6_i > 0 and any(i > b6_i and p == "/q" and "B6=1" in ck for i, (m, p, ck) in enumerate(SEQ)), f"seq={SEQ} out={r.stdout[:120]}")
finally:
 srv.shutdown(); srv.server_close()

print(f"RESULT: {P} passed, {F} failed, {S} skipped")
sys.exit(1 if F else 0)
