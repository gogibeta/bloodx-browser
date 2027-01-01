#!/usr/bin/env python3
"""BloodX regression suite:
1. Deterministic interleaved A/B Suite40 median harness self-test (alternating order,
   per-site paired deltas, median-of-medians, 95% CI).
2. Direct-vs-form token/header/cookie parity + round-2 sendBeacon preservation on cold
   direct nav (dynamic script -> fetch -> round-2 sendBeacon Set-Cookie -> location.reload()
   with WHATWG HTML §7.4.2.3 Referer + Sec-Fetch-Site: same-origin, zero fragment leak).
3. Sites-36 PASS-criteria integrity + suite H2 pooled-FD cleanup guard (h2_pool_close).
4. Single-source-of-truth version alignment + README/install guard.
"""
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import http.server
import json
import os
import pathlib
import re
import socketserver
import subprocess
import threading
ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = os.environ.get("BLOODX_BIN") or str(ROOT / "bin" / "bloodx")
class QuietTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
  allow_reuse_address = True
  daemon_threads = True
def mcp_call(proc, mid, name, args=None):
  req = {"jsonrpc": "2.0", "id": mid, "method": "tools/call", "params": {"name": name, "arguments": args or {}}}
  proc.stdin.write(json.dumps(req) + "\n")
  proc.stdin.flush()
  while True:
    ln = proc.stdout.readline()
    if not ln:
      raise RuntimeError("MCP server EOF")
    ln = ln.strip()
    if not ln.startswith("{"):
      continue
    msg = json.loads(ln)
    if msg.get("id") == mid:
      txt = msg["result"]["content"][0]["text"]
      return json.loads(txt) if txt[:1] in ("{", "[") else txt
def start_mcp():
  proc = subprocess.Popen(
    [BIN, "mcp"],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    text=True,
  )
  proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}) + "\n")
  proc.stdin.flush()
  while True:
    ln = proc.stdout.readline().strip()
    if ln.startswith("{") and json.loads(ln).get("id") == 0:
      break
  return proc
def test_1_interleaved_ab_harness():
  r = subprocess.run(
    ["python3", str(ROOT / "scripts/bench_interleaved_suite.py"), "--self-test"],
    capture_output=True, text=True, check=True, timeout=15,
  )
  assert "INTERLEAVED_HARNESS_SELFTEST_PASS" in r.stdout, r.stdout
  print("PASS 1: interleaved A/B Suite40 harness self-test")
def test_2_direct_vs_form_round2_beacon_and_headers():
  hits = []
  class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
      pass
    def _hdrs(self):
      return {k.lower(): v for k, v in self.headers.items()}
    def do_GET(self):
      h = self._hdrs()
      ck = h.get("cookie", "")
      hits.append(("GET", self.path, h))
      extra = []
      if self.path.startswith("/direct_tok"):
        if "TOK_DIR=1" in ck and "BCN_R2=ok" in ck:
          body = "<html><head><title>DIRECT_TOK_OK</title></head><body>SERP_DIRECT_OK</body></html>"
        else:
          body = (
            "<html><head><meta name='referrer' content='origin'><title>CH</title></head><body>"
            "<script>var s=document.createElement('script');s.src='/stage1.js';document.head.appendChild(s);</script>"
            "</body></html>"
          )
      elif self.path == "/stage1.js":
        body = (
          "fetch('/stage2').then(r=>r.text()).then(()=>{"
          "navigator.sendBeacon('/bcn_r2','sig=1');"
          "document.cookie='TOK_DIR=1; path=/';"
          "location.reload();"
          "});"
        )
      elif self.path == "/stage2":
        body = "ok2"
      elif self.path == "/form_home":
        body = (
          "<html><head><title>HOME</title></head><body>"
          "<form id='f' action='/direct_tok' method='get'>"
          "<input id='q' name='q' value=''>"
          "<button id='go' type='submit'>Go</button>"
          "</form></body></html>"
        )
      else:
        body = "<html><body>404</body></html>"
      raw = body.encode("utf-8")
      self.send_response(200)
      ct = "application/javascript" if self.path.endswith(".js") else "text/html; charset=utf-8"
      self.send_header("Content-Type", ct)
      for k, v in extra:
        self.send_header(k, v)
      self.send_header("Content-Length", str(len(raw)))
      self.end_headers()
      self.wfile.write(raw)
    def do_POST(self):
      n = int(self.headers.get("Content-Length", "0"))
      _ = self.rfile.read(n)
      h = self._hdrs()
      hits.append(("POST", self.path, h))
      self.send_response(204)
      if self.path == "/bcn_r2":
        self.send_header("Set-Cookie", "BCN_R2=ok; Path=/")
      self.end_headers()
  srv = QuietTCPServer(("127.0.0.1", 0), H)
  port = srv.server_address[1]
  threading.Thread(target=srv.serve_forever, daemon=True).start()
  base = f"http://127.0.0.1:{port}"
  origin_ref = f"{base}/"
  proc = start_mcp()
  mid = 1
  try:
    r1 = mcp_call(proc, mid, "goto", {"url": f"{base}/direct_tok?q=rust+lang#frag"}); mid += 1
    assert r1.get("ok") is True, r1
    t1 = mcp_call(proc, mid, "evaluate", {"expression": "document.title"}); mid += 1
    assert t1.get("value") == "DIRECT_TOK_OK", (t1, hits)
    bcn = [x for x in hits if x[1] == "/bcn_r2"]
    assert len(bcn) == 1 and bcn[0][0] == "POST", f"round-2 beacon dropped: {hits}"
    dh = [x for x in hits if x[1].startswith("/direct_tok")]
    assert len(dh) == 2, dh
    assert dh[0][2].get("referer", "") == "" and dh[0][2].get("sec-fetch-site") == "none", dh[0]
    assert dh[1][2].get("referer") == origin_ref and dh[1][2].get("sec-fetch-site") == "same-origin", dh[1]
    assert "BCN_R2=ok" in dh[1][2].get("cookie", "") and "TOK_DIR=1" in dh[1][2].get("cookie", ""), dh[1]
    hits.clear()
    proc2 = start_mcp()
    try:
      mcp_call(proc2, 1, "goto", {"url": f"{base}/form_home"})
      mcp_call(proc2, 2, "fill", {"selector": "#q", "value": "rust lang"})
      mcp_call(proc2, 3, "click", {"selector": "#go"})
      t2 = mcp_call(proc2, 4, "evaluate", {"expression": "document.title"})
      assert t2.get("value") == "DIRECT_TOK_OK", (t2, hits)
      fh = [x for x in hits if x[1].startswith("/direct_tok")]
      assert len(fh) == 2, fh
      assert fh[0][2].get("referer") == f"{base}/form_home" and fh[0][2].get("sec-fetch-site") == "same-origin", fh[0]
      assert fh[1][2].get("referer") == origin_ref and fh[1][2].get("sec-fetch-site") == "same-origin", fh[1]
    finally:
      proc2.terminate()
      proc2.wait(timeout=3)
    leaked = [x for x in hits if "#" in x[1] or "#" in x[2].get("referer", "")]
    assert not leaked, leaked
    print("PASS 2: direct-vs-form round-2 beacon/token/header parity")
  finally:
    proc.terminate()
    proc.wait(timeout=3)
    srv.shutdown()
    srv.server_close()
def test_3_sites36_and_h2_pool_guards():
  suite_src = (ROOT / "controller/suite.blood").read_text()
  assert "tlen >= 1000" in suite_src and "ChallengeKind.None" in suite_src, "PASS criteria altered"
  assert "h2_pool_close(mut s.h2_conn)" in suite_src, "missing h2_pool_close before clearing h2_conn"
  native_src = (ROOT / "controller/native.blood").read_text()
  assert "cand_urls.len() >= 16" in native_src and "ccnt = if crem > 8 { 8 } else { crem }" in native_src, "missing generic 2..8 subresource H2 mux batching"
  print("PASS 3: sites-36 PASS-criteria & H2 FD-cleanup/mux guards")
def test_4_version_and_readme_alignment():
  ver_m = re.search(r'version:\s*"([0-9]+\.[0-9]+\.[0-9]+)"', (ROOT / "controller/package.blood").read_text())
  assert ver_m and ver_m.group(1) == _V
  iv = subprocess.run(["sh", str(ROOT / "install.sh"), "--version"], capture_output=True, text=True, check=True)
  assert iv.stdout.strip() == f"bloodx-installer {_V}", iv.stdout
  doc = json.loads(subprocess.check_output([BIN, "doctor"], text=True))
  assert doc.get("version") == _V and doc.get("mcp_tools") == 83 and doc.get("js_jit") == "off", doc
  readme = (ROOT / "README.md").read_text()
  assert "## Installer & WSL2 Notes" in readme and f"prints the installer version (`{_V}`)" in readme
  regs = sorted((ROOT / "scripts").glob("test_v0*_regressions.py"))
  excl = len([p for p in regs if p.name != "test_v043_regressions.py"])
  max_m = max(int(p.name[6:9]) for p in regs)
  assert f"v0.15–v0.{max_m}" in readme and f"`{excl}` files" in readme
  print("PASS 4: single-source-of-truth & README guard")
if __name__ == "__main__":
  test_1_interleaved_ab_harness()
  test_2_direct_vs_form_round2_beacon_and_headers()
  test_3_sites36_and_h2_pool_guards()
  test_4_version_and_readme_alignment()
  print("ALL current REGRESSION TESTS PASSED")
