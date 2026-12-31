#!/usr/bin/env python3
"""BloodX v0.66.0 regression suite:
1. Google Token / Reload / Form / Enter / Repeat + JS fetch()/sendBeacon() Fetch-Metadata & Client Hints:
   - Direct nav (ref="", sfs="none", sfu="?1") -> JS fetch() POST & GET + sendBeacon() emit
     sec-ch-ua, Sec-Fetch-Site: same-origin, Sec-Fetch-Mode: cors/no-cors, Sec-Fetch-Dest: empty,
     Origin on POST, origin-only Referer -> script-initiated location.reload() Hop 2 carries cookie
     + Referer: origin + Sec-Fetch-Site: same-origin + NO Sec-Fetch-User (Chromium/Fetch §4.4).
   - Form click + Enter + repeat preserve all hidden + JS-injected query tokens
     (q, ei, ved, iflsig, sca_esv, source), origin Referer, Sec-Fetch-Site: same-origin, and cookies.
2. p95 Tail: HTML5 §4.6.7.12 <link rel="modulepreload"> + ES module resolution without duplicate fetches.
3. Pure-Blood v0.66.0 doctor invariants (version 0.66.0, 83 MCP tools, jitless default, zero CDP).
"""
import http.server
import json
import pathlib
import socketserver
import subprocess
import threading
import time
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = str(ROOT / "bin" / "bloodx")


class QuietTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def mcp_call(proc, mid, name, args=None):
    req = {"jsonrpc": "2.0", "id": mid, "method": "tools/call", "params": {"name": name, "arguments": args or {}}}
    proc.stdin.write(json.dumps(req) + "\n")
    proc.stdin.flush()
    while True:
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP server EOF")
        line = line.strip()
        if not line.startswith("{"):
            continue
        msg = json.loads(line)
        if msg.get("id") == mid:
            txt = msg["result"]["content"][0]["text"]
            return json.loads(txt) if txt.startswith("{") else txt


def test_1_google_token_reload_and_fetch_metadata():
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _record(self, method):
            parsed = urllib.parse.urlparse(self.path)
            hdrs = {k.lower(): v for k, v in self.headers.items()}
            hits.append((method, parsed.path, parsed.query, hdrs))
            return parsed, hdrs

        def do_POST(self):
            cl = int(self.headers.get("Content-Length", "0") or "0")
            if cl > 0:
                self.rfile.read(cl)
            parsed, _ = self._record("POST")
            body = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed, hdrs = self._record("GET")
            qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
            ck = hdrs.get("cookie", "")
            if parsed.path == "/":
                body = b"""<!doctype html><html><head>
<meta content="origin" name="referrer">
<title>Home</title></head><body>
<form id="f" action="/search" method="GET">
  <input type="hidden" name="source" value="hp">
  <input type="hidden" name="ei" value="ei_tok_1">
  <input type="hidden" name="iflsig" value="sig_tok_1">
  <input type="hidden" name="sca_esv" value="esv_tok_1">
  <textarea id="q" name="q"></textarea>
  <button id="go" type="submit" name="btnK" value="Search">Go</button>
</form>
<script>
document.getElementById('f').addEventListener('submit', function() {
  if (!this.querySelector('input[name="ved"]')) {
    var i = document.createElement('input');
    i.type = 'hidden'; i.name = 'ved'; i.value = 'ved_tok_1';
    this.appendChild(i);
  }
});
</script>
</body></html>"""
            elif parsed.path == "/search":
                if "SG_SS=" not in ck:
                    body = b"""<!doctype html><html><head>
<meta content="origin" name="referrer">
<title>Challenge</title></head><body>
<div id="st">SG_WAIT</div>
<script>
navigator.sendBeacon('/log/ping', 'p=1');
fetch('/api/signal', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{"v":1}' })
  .then(r => r.json())
  .then(() => {
    document.cookie = 'SG_SS=valid_token_payload_1440; path=/';
    location.reload();
  });
</script></body></html>"""
                else:
                    qval = qs.get("q", [""])[0]
                    body = f"<!doctype html><html><head><title>SERP</title></head><body>SERP_RESULT:{qval}</body></html>".encode()
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = QuietTCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    origin_ref = f"http://127.0.0.1:{port}/"
    origin_hdr = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    proc = subprocess.Popen([BIN, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        # Arm A: Fresh direct nav -> fetch POST + sendBeacon + location.reload()
        r = subprocess.run([BIN, "fetch", f"{origin_hdr}/search?q=rust+lang", "--dump", "text"], capture_output=True, text=True, timeout=15)
        assert r.returncode == 0 and "SERP_RESULT:rust lang" in r.stdout, (r.returncode, r.stdout, r.stderr)
        sh = [h for h in hits if h[1] == "/search"]
        assert len(sh) == 2, sh
        # Hop 0 direct: ref="", sfs="none", sfu="?1"
        assert sh[0][3].get("referer", "") == "" and sh[0][3].get("sec-fetch-site") == "none" and sh[0][3].get("sec-fetch-user") == "?1", sh[0]
        # Hop 1 script-initiated reload: ref=origin, sfs="same-origin", NO sfu, cookie carried
        assert "SG_SS=valid_token_payload_1440" in sh[1][3].get("cookie", ""), sh[1]
        assert sh[1][3].get("referer") == origin_ref and sh[1][3].get("sec-fetch-site") == "same-origin" and "sec-fetch-user" not in sh[1][3], sh[1]
        # JS fetch() POST & sendBeacon() must emit Chrome Client Hints + Fetch Metadata + Origin
        api = [h for h in hits if h[1] == "/api/signal"]
        assert len(api) == 1, api
        ah = api[0][3]
        assert "sec-ch-ua" in ah and ah.get("sec-fetch-site") == "same-origin" and ah.get("sec-fetch-mode") == "cors" and ah.get("sec-fetch-dest") == "empty", ah
        assert ah.get("origin") == origin_hdr and ah.get("referer") == origin_ref, ah
        bcn = [h for h in hits if h[1] == "/log/ping"]
        assert len(bcn) == 1, bcn
        bh = bcn[0][3]
        assert "sec-ch-ua" in bh and bh.get("sec-fetch-site") == "same-origin" and bh.get("sec-fetch-mode") == "no-cors" and bh.get("sec-fetch-dest") == "empty", bh
        assert bh.get("origin") == origin_hdr and bh.get("referer") == origin_ref, bh

        # Arm B: Form fill + click -> Enter -> repeat
        hits.clear()
        mcp_call(proc, 1, "goto", {"url": origin_ref})
        mcp_call(proc, 2, "fill", {"selector": "#q", "value": "blood lang"})
        mcp_call(proc, 3, "click", {"selector": "#go"})
        txt = mcp_call(proc, 4, "extract", {})
        assert "SERP_RESULT:blood lang" in str(txt), txt
        sh_f = [h for h in hits if h[1] == "/search"]
        assert len(sh_f) == 2, sh_f
        qf = urllib.parse.parse_qs(sh_f[0][2])
        for k, v in [("q", "blood lang"), ("source", "hp"), ("ei", "ei_tok_1"), ("iflsig", "sig_tok_1"), ("sca_esv", "esv_tok_1"), ("ved", "ved_tok_1"), ("btnK", "Search")]:
            assert qf.get(k) == [v], (k, qf)
        assert sh_f[0][3].get("referer") == origin_ref and sh_f[0][3].get("sec-fetch-site") == "same-origin", sh_f[0]

        # Arm C: Repeat + Enter implicit submit (cookie already present -> 1 hop SERP)
        hits.clear()
        mcp_call(proc, 5, "goto", {"url": origin_ref})
        mcp_call(proc, 6, "fill", {"selector": "#q", "value": "zig lang"})
        mcp_call(proc, 7, "press_key", {"key": "Enter", "selector": "#q"})
        txt2 = mcp_call(proc, 8, "extract", {})
        assert "SERP_RESULT:zig lang" in str(txt2), txt2
        sh_e = [h for h in hits if h[1] == "/search"]
        assert len(sh_e) == 1, sh_e
        qe = urllib.parse.parse_qs(sh_e[0][2])
        assert qe.get("q") == ["zig lang"] and qe.get("ei") == ["ei_tok_1"] and qe.get("ved") == ["ved_tok_1"], qe
        assert "SG_SS=valid_token_payload_1440" in sh_e[0][3].get("cookie", ""), sh_e[0]

        print("PASS 1: Google token/reload/form/Enter/repeat + JS fetch()/sendBeacon() Client Hints & Fetch Metadata")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        srv.shutdown()
        srv.server_close()


def test_2_modulepreload_and_esm_wave():
    mod_hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/":
                links = "\n".join(f'<link rel="modulepreload" href="/m{i}.js">' for i in range(6))
                body = (
                    f"<!doctype html><html><head>{links}<title>ModWave</title></head><body>"
                    '<div id="out">WAIT</div>'
                    '<script type="module">'
                    'Promise.all([import("/m0.js"),import("/m1.js"),import("/m2.js"),import("/m3.js"),import("/m4.js"),import("/m5.js")])'
                    '.then(ms => { document.getElementById("out").textContent = "MODS=" + ms.map(m => m.v).join(","); });'
                    "</script></body></html>"
                ).encode()
                ct = "text/html"
            elif self.path.startswith("/m") and self.path.endswith(".js"):
                mod_hits.append(self.path)
                idx = self.path[2:-3]
                body = f"export const v = {idx};".encode()
                ct = "application/javascript"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = QuietTCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        r = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"], capture_output=True, text=True, timeout=15)
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert "MODS=0,1,2,3,4,5" in r.stdout, r.stdout
        assert len(mod_hits) == 6, f"expected 6 module fetches, got {len(mod_hits)}"
        print(f"PASS 2: HTML5 modulepreload + 6-module ES wave resolved cleanly (hits={len(mod_hits)})")
    finally:
        srv.shutdown()
        srv.server_close()


def test_3_doctor_v066_invariants():
    r = subprocess.run([BIN, "doctor"], capture_output=True, text=True, timeout=15)
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)
    assert d["ok"] is True and d["version"] == "0.66.0" and d["mcp_tools"] == 83, d
    assert d["js_jit"] == "off" and d["mode"] == "Native", d
    assert "cdp_fallback" not in d and "fallback_configured" not in d, d
    print("PASS 3: doctor v0.66.0 native-only invariants")


if __name__ == "__main__":
    test_1_google_token_reload_and_fetch_metadata()
    test_2_modulepreload_and_esm_wave()
    test_3_doctor_v066_invariants()
    print("ALL v0.66.0 REGRESSIONS PASSED (3/3)")
