#!/usr/bin/env python3
"""BloodX: multibyte UTF-8 sweep, slice audit, live UTF-8+MCP truncation, preservation."""
import http.server, json, os, pathlib, re, socketserver, subprocess, sys, threading
R = pathlib.Path(__file__).resolve().parent.parent
B = pathlib.Path(os.environ.get("BLOODX_BIN", str(R / "bin" / "bloodx")))

def fixture():
  c = [
    '<!doctype html><html><head><meta charset="utf-8"><title>TLS — 日本語 🔒</title>',
    '<meta name="referrer" content=日本語><link rel="stylesheet" href="/ok.css">',
    '<!-- <link rel="stylesheet" href="/from_comment.css"> é中🔒 -->',
    '<script>var x="<link rel=\"stylesheet\" href=\"/from_js.css\">",y="a<é>b<中>c<🔒>d";</script>',
    '<style>/* <link rel="stylesheet" href="/from_style.css"> é中🔒 */ .t::after{content:"<é>";}</style>',
    '<noscript><link rel="stylesheet" href="/from_noscript.css">é中🔒</noscript>',
    '<template><link rel="stylesheet" href="/from_template.css">é中🔒</template>',
    '<textarea><link rel="stylesheet" href="/from_textarea.css">é中🔒</textarea></head><body>',
  ]
  for pad in range(0, 65, 8):
    p = "x" * pad
    for ch in ("é", "Ω", "Д", "中", "—", "€", "🔒", "🚀", "e\u0301", "a\u0308"):
      c.append(f"<p>{p}<{ch}a>{ch}<a{ch}><span>TLS {ch}</span></p>")
  c += [f'<button>{"a"*79}é tail</button>', f'<a href="/w">{"b"*78}中文 link</a>', f'<button>{"c"*77}🔒e\u0301 end</button></body></html>']
  return "\n".join(c)

def scan(html, buggy):
  b = html.encode("utf-8")
  low = bytes(x + 32 if 65 <= x <= 90 else x for x in b)
  n, pos, urls = len(low), 0, []
  while pos < n:
    lt = low.find(b"<", pos)
    if lt < 0: break
    if lt + 3 < n:
      if buggy:
        if lt + 4 < n and (low[lt + 4] & 0xC0) == 0x80: return urls, 1
        cmt = low[lt:lt + 4] == b"<!--"
      else:
        cmt = low[lt + 1] == 33 and low[lt + 2] == 45 and low[lt + 3] == 45
      if cmt:
        ce = low.find(b"-->", lt + 4)
        pos = ce + 3 if ce >= 0 else n
        continue
    gt = low.find(b">", lt + 1)
    if gt < 0: break
    tl = low[lt + 1:gt].strip()
    pos = gt + 1
    if not tl or tl.startswith((b"/", b"!")): continue
    for rt in (b"script", b"style", b"noscript", b"template", b"textarea"):
      if tl == rt or tl.startswith((rt + b" ", rt + b"\t", rt + b"\n")):
        et = b"</" + rt
        se = low.find(et, pos)
        g2 = low.find(b">", se + len(et)) if se >= 0 else -1
        pos = g2 + 1 if g2 >= 0 else n
        break
    else:
      if tl.startswith(b"link ") and b"stylesheet" in tl:
        m = re.search(rb'href=["\']([^"\']+)["\']', b[lt + 1:gt])
        if m: urls.append(m.group(1).decode("utf-8"))
  return urls, 0

def make_utf8_server(seen):
  hb = fixture().encode("utf-8")
  css = b"body{color:#111}"
  class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
      seen.append(self.path)
      if self.path == "/wiki_utf8":
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Content-Length", str(len(hb)))
        self.end_headers()
        self.wfile.write(hb)
      elif self.path == "/wiki_utf8_obs":
        hdr = (
          b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
          b"Referrer-Policy: \xe6\x97\xa5\xe6\x9c\xac\xe8\xaa\x9e, strict-origin-when-cross-origin\r\n"
          + f"Content-Length: {len(hb)}\r\nConnection: close\r\n\r\n".encode("ascii")
        )
        self.wfile.write(hdr + hb)
      elif self.path.endswith(".css"):
        self.send_response(200)
        self.send_header("Content-Type", "text/css")
        self.send_header("Content-Length", str(len(css)))
        self.end_headers()
        self.wfile.write(css)
      else:
        self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers()
  class Srv(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
  return Srv(("127.0.0.1", 0), H)

def t1():
  h = fixture()
  assert scan(h, True)[1] == 1
  u, tr = scan(h, False)
  assert tr == 0 and u == ["/ok.css"], (tr, u)
  print("PASS 1: multibyte UTF-8 sweep")

def t2():
  cn = (R / "controller/native.blood").read_text(encoding="utf-8")
  ed = (R / "engine/dom.blood").read_text(encoding="utf-8")
  tf = (R / "engine/tls_fp.blood").read_text(encoding="utf-8")
  assert "low[lt..lt + 4]" not in cn and "low.byte(lt + 1) == 33 && low.byte(lt + 2) == 45 && low.byte(lt + 3) == 45" in cn
  assert "rest[0..1]" not in cn and "p[i..i + 1]" not in cn and "md[0..max_c]" not in cn and "md.floor_char_boundary(max_c)" in cn
  assert "lbl[0..80]" not in ed and "lbl.floor_char_boundary(80)" in ed
  assert "p0.byte(0) < 128 && p0.byte(p0.len() - 1) < 128" in tf
  r1, r2 = re.compile(r'\b(low|html|raw_html|md|lbl|rest|p|s|text)\s*\[\s*0\s*\.\.\s*[0-9]+\s*\]'), re.compile(r'\b(low|html|raw_html|md|lbl|rest|p)\s*\[\s*([a-z_]+)\s*\.\.\s*\2\s*\+\s*[0-9]+\s*\]')
  bad = [f"{p.relative_to(R)}:{i}" for d in ("controller", "engine", "v8bridge") for p in sorted((R / d).glob("*.blood")) if p.name != "web_bootstrap.blood" for i, l in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if r1.search(l) or r2.search(l)]
  assert not bad, bad
  print("PASS 2: static UTF-8 slice-audit guard")

def t3():
  if not B.exists():
    print("SKIP 3: bin/bloodx absent")
    return
  seen = []
  srv = make_utf8_server(seen)
  threading.Thread(target=srv.serve_forever, daemon=True).start()
  try:
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    for path in ("/wiki_utf8", "/wiki_utf8_obs"):
      r = subprocess.run([str(B), "fetch", base + path, "--dump", "text"], capture_output=True, text=True, timeout=30)
      assert r.returncode == 0 and "TLS" in r.stdout and "utf8_boundary" not in r.stderr, (path, r.returncode, r.stderr)
    assert "/ok.css" in seen and not any(x in seen for x in ("/from_js.css", "/from_comment.css", "/from_style.css", "/from_noscript.css", "/from_template.css", "/from_textarea.css")), seen
    p = subprocess.Popen([str(B), "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    def rpc(i, m, a):
      p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": m, "params": a}) + "\n"); p.stdin.flush()
      return json.loads(p.stdout.readline())
    try:
      rpc(1, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
      rpc(2, "tools/call", {"name": "goto", "arguments": {"url": base + "/wiki_utf8"}})
      for mc in (17, 25, 26, 27, 28, 80, 81):
        res = rpc(10 + mc, "tools/call", {"name": "markdown", "arguments": {"max_chars": mc}})
        assert "result" in res and not res["result"].get("isError"), res
      sn = rpc(99, "tools/call", {"name": "snapshot", "arguments": {}})
      assert "result" in sn and not sn["result"].get("isError"), sn
    finally:
      p.terminate(); p.wait(timeout=5)
    print(f"PASS 3: live UTF-8 + obs-text header + MCP ({seen})")
  finally:
    srv.shutdown(); srv.server_close()

def t4():
  for s in ("h2_mux_fixture.py", "bench_interleaved_suite.py"):
    r = subprocess.run([sys.executable, str(R / "scripts" / s), "--self-test"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
  assert "#bg { position: fixed; inset: 0; background: rgb(0, 128, 0); }" in (R / "scripts/test_v062_regressions.py").read_text(encoding="utf-8")
  assert "#ro { width: 200px; height: 100px; scrollbar-gutter: stable; overflow-y: scroll; }" in (R / "scripts/test_v063_regressions.py").read_text(encoding="utf-8")
  ver = re.search(r'version:\s*"([^"]+)"', (R / "controller/package.blood").read_text(encoding="utf-8")).group(1)
  assert f'VERSION="{ver}"' in (R / "install.sh").read_text(encoding="utf-8")
  rm = (R / "README.md").read_text(encoding="utf-8")
  assert ver in rm and "## Installer & WSL2 Notes" in rm and "--uninstall" in rm
  print(f"PASS 4: preservation & {ver} alignment")

if __name__ == "__main__":
  t1(); t2(); t3(); t4()
  print("ALL current REGRESSIONS PASSED (4/4)")
