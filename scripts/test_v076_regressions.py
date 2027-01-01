#!/usr/bin/env python3
"""BloodX regression suite:
1. WHATWG HTML 13.2.5.6/13.2.5.2/13.2.5.42 rawtext/comment skip in native_fetch_subresources
   (REG038 /from_js.css fix + <style>/<noscript>/<template>/<textarea>/<!-- --> skip +
   pre-V8 token/beacon order protection).
2. REG062 (#746 #bg) & REG063 (#249 #ro) CSS ID selector integrity guard.
3. Live H2 mux 16/16 2x8 batch histogram preservation guard (h2_mux_fixture --self-test).
4. Single-source-of-truth version + README + PASS-criteria alignment.
"""
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import http.server
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
BIN = os.environ.get("BLOODX_BIN", str(ROOT / "bin" / "bloodx"))
def check_rawtext_source_guards(nat_src=None):
  nat = nat_src if nat_src is not None else (ROOT / "controller" / "native.blood").read_text()
  assert "low[lt..lt + 4]" not in nat, "unsafe UTF-8 slice low[lt..lt + 4] reintroduced in native_fetch_subresources"
  assert "low.byte(lt + 1) == 33 && low.byte(lt + 2) == 45 && low.byte(lt + 3) == 45" in nat, "missing UTF-8-safe byte-wise <!-- comment guard in native_fetch_subresources"
  for tok in ('"-->"', '"</script"', '"</style"', '"</noscript"', '"</template"', '"</textarea"'):
    assert tok in nat, f"missing rawtext/comment skip token {tok} in native_fetch_subresources"
  v38 = (ROOT / "scripts" / "test_v038_regressions.py").read_text()
  assert 'assert "/c.css" in hits' in v38, "REG038 stale cap=2 assertion still present"
  assert 'assert "/from_js.css" not in hits' in v38, "REG038 script-body guard missing"
def test_1_rawtext_skip_and_token_order():
  check_rawtext_source_guards()
  if not os.path.isfile(BIN):
    raise AssertionError(f"compiled bloodx binary missing at {BIN}")
  hits = []
  html = (
    "<!doctype html><html><head>"
    "<!-- <link rel='stylesheet' href='/from_comment.css'> -->"
    "<link rel='stylesheet' href='/a.css'>"
    "<link rel='stylesheet' href='/a.css'>"
    "<link rel='stylesheet' href='/b.css'>"
    "<link rel='stylesheet' href='/c.css'>"
    "<style>/* <link rel='stylesheet' href='/from_style.css'> */ body{color:#111}</style>"
    "<noscript><link rel='stylesheet' href='/from_noscript.css'><img src='/from_noscript.png'></noscript>"
    "<template><link rel='stylesheet' href='/from_template.css'></template>"
    "<textarea><link rel='stylesheet' href='/from_textarea.css'></textarea>"
    "<script>var s='<img src=\"/bad/\"><link rel=\"stylesheet\" href=\"/from_js.css\">';"
    "navigator.sendBeacon('/tok_beacon','tok=v076');</script>"
    "</head><body><h1>RAWTEXT_SKIP_OK</h1></body></html>"
  ).encode("utf-8")
  class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
      hits.append(("GET", self.path))
      body = html if self.path == "/" else b"body{}"
      ct = "text/html; charset=utf-8" if self.path == "/" else "text/css"
      self.send_response(200)
      self.send_header("Content-Type", ct)
      self.send_header("Content-Length", str(len(body)))
      self.end_headers()
      self.wfile.write(body)
    def do_POST(self):
      ln = int(self.headers.get("Content-Length", "0"))
      _ = self.rfile.read(ln)
      hits.append(("POST", self.path))
      self.send_response(204)
      self.end_headers()
    def log_message(self, *a):
      pass
  class Srv(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
  srv = Srv(("127.0.0.1", 0), H)
  port = srv.server_address[1]
  threading.Thread(target=srv.serve_forever, daemon=True).start()
  td = tempfile.mkdtemp(prefix="bx_v076_t1_")
  try:
    r = subprocess.run(
      [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
      env={"PATH": "/usr/bin:/bin", "HOME": td},
      capture_output=True, text=True, timeout=15,
    )
    assert r.returncode == 0, r.stderr
    paths = [p for _, p in hits]
    assert paths.count("/a.css") == 1 and "/b.css" in paths and "/c.css" in paths, hits
    for bad in ("/from_js.css", "/from_comment.css", "/from_style.css", "/from_noscript.css",
          "/from_noscript.png", "/from_template.css", "/from_textarea.css", "/bad/"):
      assert bad not in paths, f"rawtext/comment leak fetched {bad}: {hits}"
    assert ("POST", "/tok_beacon") in hits, f"sendBeacon token missing: {hits}"
  finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(td, ignore_errors=True)
  print("PASS test_1_rawtext_skip_and_token_order")
def test_2_reg062_reg063_css_rules_intact():
  s62 = (ROOT / "scripts" / "test_v062_regressions.py").read_text()
  s63 = (ROOT / "scripts" / "test_v063_regressions.py").read_text()
  assert "#bg { position: fixed; inset: 0; background: rgb(0, 128, 0); }" in s62, "REG062 #bg CSS missing"
  assert "#ro { width: 200px; height: 100px; scrollbar-gutter: stable; overflow-y: scroll; }" in s63, "REG063 #ro CSS missing"
  print("PASS test_2_reg062_reg063_css_rules_intact")
def test_3_mux_16_preservation():
  proc = subprocess.run(
    [sys.executable, str(ROOT / "scripts" / "h2_mux_fixture.py"), "--self-test"],
    capture_output=True, text=True, timeout=30,
  )
  assert proc.returncode == 0 and "H2_MUX_FIXTURE_SELFTEST_PASS" in proc.stdout, (proc.stdout, proc.stderr)
  print("PASS test_3_mux_16_preservation")
def test_4_version_076_and_readme(inst_src=None, readme_src=None):
  import re
  pkg = (ROOT / "controller" / "package.blood").read_text()
  m = re.search(r'version:\s*"([^"]+)"', pkg)
  assert m, "canonical version missing in controller/package.blood"
  ver = m.group(1)
  inst = inst_src if inst_src is not None else (ROOT / "install.sh").read_text()
  readme = readme_src if readme_src is not None else (ROOT / "README.md").read_text()
  suite = (ROOT / "controller" / "suite.blood").read_text()
  assert f'VERSION="{ver}"' in inst, f"install.sh version != {ver}"
  assert ver in readme and "WSL" in readme and "--uninstall" in readme, f"README alignment failed for {ver}"
  assert "tlen >= 1000" in suite and "ChallengeKind.None" in suite, "Suite40 PASS criteria altered"
  print(f"PASS test_4_version_076_and_readme ({ver})")
def main():
  test_1_rawtext_skip_and_token_order()
  test_2_reg062_reg063_css_rules_intact()
  test_3_mux_16_preservation()
  test_4_version_076_and_readme()
  print("ALL current REGRESSIONS PASSED (4/4)")
if __name__ == "__main__":
  main()
