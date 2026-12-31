#!/usr/bin/env python3
"""BloodX v0.66.0 regression suite:
1. Deterministic offline CreepJS dual-mode Worker realm isolation + non-blocking background fetch timers
   (DedicatedWorkerGlobalScope/WorkerGlobalScope, shadowed window/document, SharedWorker separation,
   and __WORKER__/__IMG__ excluded from main-thread timer deferral).
2. HTML5 §4.10.18.5 / §4.10.21.3 form entry-list parity (disabled fieldset except first legend,
   disabled attribute, non-submitter input[type=image], JS submit-time token mutation, GET query replacement,
   click + Enter + repeat) + Fetch §4.4 redirect Referrer-Policy preservation across 3xx hops.
3. Pure-Blood v0.66.0 doctor invariants (version 0.66.0, 83 MCP tools, jitless default, zero CDP).
"""
import http.server
import json
import os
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


def test_1_creepjs_worker_realm_and_timers():
    app_hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/" or self.path == "/index.html":
                body = b"""<!doctype html><html><head><title>CreepRepro</title></head><body>
<div id="fingerprint-data">FP ID: Computing...</div>
<script src="/app.js"></script>
</body></html>"""
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/app.js":
                app_hits.append(self.path)
                body = b"""const IS_WORKER = !self.document && !!self.WorkerGlobalScope;
if (IS_WORKER) {
  self.postMessage({
    workerOk: true,
    hasDoc: typeof document,
    hasWin: typeof window,
    isDed: self instanceof self.DedicatedWorkerGlobalScope
  });
} else {
  const w = new Worker('/app.js');
  const sw = new SharedWorker('/app.js');
  let workerDone = false;
  w.onmessage = (e) => {
    workerDone = true;
    document.getElementById('fingerprint-data').textContent =
      'FP_DONE_WORKER_OK:' + JSON.stringify(e.data) + ':swPort=' + Boolean(sw && sw.port);
  };
  setTimeout(() => {
    if (!workerDone) {
      document.getElementById('fingerprint-data').textContent = 'FP_DONE_TIMEOUT_FALLBACK';
    }
  }, 400);
}
"""
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/slow_worker_page":
                body = b"""<!doctype html><html><body>
<div id="out">PENDING</div>
<script>
const w = new Worker('/slow_worker.js');
const img = new Image();
img.src = '/slow_img.png';
setTimeout(() => { document.getElementById('out').textContent = 'TIMER_FIRED_DESPITE_BG_FETCH'; }, 80);
</script>
</body></html>"""
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path in ("/slow_worker.js", "/slow_img.png"):
                time.sleep(0.25)
                body = b"self.postMessage('late');" if self.path.endswith(".js") else b"\x89PNG\r\n\x1a\n"
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript" if self.path.endswith(".js") else "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    srv = QuietTCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        r = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"], capture_output=True, text=True, timeout=20)
        assert r.returncode == 0, (r.returncode, r.stderr)
        out = r.stdout
        assert "FP_DONE_WORKER_OK:" in out, f"dual-mode worker failed: {out!r}"
        assert '"workerOk":true' in out, out
        assert '"hasDoc":"undefined"' in out, out
        assert '"hasWin":"undefined"' in out, out
        assert '"isDed":true' in out, out
        assert ":swPort=true" in out, out
        # 1 fetch for <script src="/app.js"> + 1 fetch for new Worker('/app.js') = 2 (no recursive storm, no SharedWorker duplicate)
        assert len(app_hits) == 2, f"expected 2 /app.js fetches (script + 1 worker), got {len(app_hits)}"

        r2 = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/slow_worker_page", "--dump", "text"], capture_output=True, text=True, timeout=20)
        assert r2.returncode == 0, (r2.returncode, r2.stderr)
        assert "TIMER_FIRED_DESPITE_BG_FETCH" in r2.stdout, f"delayed timer blocked by bg worker/img: {r2.stdout!r}"
        print(f"PASS 1: CreepJS dual-mode Worker realm isolation + non-blocking bg timers (app_hits={len(app_hits)})")
    finally:
        srv.shutdown()
        srv.server_close()


def test_2_html5_form_and_redirect_referrer():
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
            ref = self.headers.get("Referer", "")
            hits.append((parsed.path, parsed.query, ref))
            if parsed.path == "/":
                body = b"""<!doctype html><html><head>
<meta content="origin" name="referrer">
<title>SearchHome</title>
</head><body>
<form id="sf" action="/search?stale=9" method="GET">
  <input type="hidden" name="ei" value="tok_ei_1">
  <input type="hidden" name="ved" value="tok_ved_1">
  <input type="hidden" name="iflsig" value="tok_sig_1">
  <textarea id="qbox" name="q"></textarea>
  <fieldset disabled>
    <legend><input type="hidden" name="in_first_legend" value="keep_me"></legend>
    <input type="hidden" name="in_disabled_fs" value="drop_me">
  </fieldset>
  <input type="hidden" name="disabled_attr" value="drop_attr" disabled>
  <input type="image" name="img_btn" value="drop_img">
  <button type="submit" id="go" name="btnK" value="Search">Go</button>
</form>
<script>
document.getElementById('sf').addEventListener('submit', function(e) {
  if (!this.querySelector('input[name="js_tok"]')) {
    var inp = document.createElement('input');
    inp.type = 'hidden';
    inp.name = 'js_tok';
    inp.value = 'added_on_submit';
    this.appendChild(inp);
  }
});
</script>
</body></html>"""
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif parsed.path == "/search":
                # 302 redirect WITHOUT a Referrer-Policy header: Fetch §4.4 must carry initiating 'origin' policy!
                self.send_response(302)
                self.send_header("Location", "/result?from=search&q=" + urllib.parse.quote(qs.get("q", [""])[0]))
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif parsed.path == "/result":
                qval = qs.get("q", [""])[0]
                body = f"<!doctype html><html><head><title>Result</title></head><body>RESULT_PAGE:{qval}</body></html>".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    srv = QuietTCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    origin_ref = f"http://127.0.0.1:{port}/"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    proc = subprocess.Popen([BIN, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        # Arm A: Form fill + submit button click
        mcp_call(proc, 1, "goto", {"url": origin_ref})
        mcp_call(proc, 2, "fill", {"selector": "#qbox", "value": "rust lang"})
        mcp_call(proc, 3, "click", {"selector": "#go"})
        txt = mcp_call(proc, 4, "extract", {})
        assert "RESULT_PAGE:rust lang" in str(txt), txt

        search_hits = [h for h in hits if h[0] == "/search"]
        result_hits = [h for h in hits if h[0] == "/result"]
        assert len(search_hits) == 1 and len(result_hits) == 1, hits
        q1 = urllib.parse.parse_qs(search_hits[0][1])
        assert q1.get("ei") == ["tok_ei_1"], q1
        assert q1.get("ved") == ["tok_ved_1"], q1
        assert q1.get("iflsig") == ["tok_sig_1"], q1
        assert q1.get("q") == ["rust lang"], q1
        assert q1.get("in_first_legend") == ["keep_me"], q1
        assert q1.get("js_tok") == ["added_on_submit"], q1
        assert q1.get("btnK") == ["Search"], q1
        assert "stale" not in q1, f"stale query not replaced: {q1}"
        assert "in_disabled_fs" not in q1, f"disabled fieldset control leaked: {q1}"
        assert "disabled_attr" not in q1, f"disabled attr control leaked: {q1}"
        assert "img_btn" not in q1, f"non-submitter image input leaked: {q1}"
        assert search_hits[0][2] == origin_ref, f"search hop referer wrong: {search_hits[0][2]!r}"
        assert result_hits[0][2] == origin_ref, f"302 redirect hop referer leaked path: {result_hits[0][2]!r}"

        # Arm B: Repeat navigation + Enter implicit submit
        hits.clear()
        mcp_call(proc, 5, "goto", {"url": origin_ref})
        mcp_call(proc, 6, "fill", {"selector": "#qbox", "value": "blood lang"})
        mcp_call(proc, 7, "press_key", {"key": "Enter", "selector": "#qbox"})
        txt2 = mcp_call(proc, 8, "extract", {})
        assert "RESULT_PAGE:blood lang" in str(txt2), txt2
        sh2 = [h for h in hits if h[0] == "/search"]
        rh2 = [h for h in hits if h[0] == "/result"]
        assert len(sh2) == 1 and len(rh2) == 1, hits
        q2 = urllib.parse.parse_qs(sh2[0][1])
        assert q2.get("ei") == ["tok_ei_1"] and q2.get("js_tok") == ["added_on_submit"] and "in_disabled_fs" not in q2, q2
        assert sh2[0][2] == origin_ref and rh2[0][2] == origin_ref, (sh2, rh2)

        print("PASS 2: HTML5 form entry-list parity (fieldset/disabled/image/tokens/click+Enter+repeat) + Fetch §4.4 redirect Referrer-Policy")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        srv.shutdown()
        srv.server_close()


def test_3_doctor_v064_invariants():
    r = subprocess.run([BIN, "doctor"], capture_output=True, text=True, timeout=15)
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)
    assert d["ok"] is True and d["version"] == "0.66.0" and d["mcp_tools"] == 83, d
    assert d["js_jit"] == "off" and d["mode"] == "Native", d
    assert "cdp_fallback" not in d and "fallback_configured" not in d, d
    print("PASS 3: doctor v0.66.0 native-only invariants")


if __name__ == "__main__":
    test_1_creepjs_worker_realm_and_timers()
    test_2_html5_form_and_redirect_referrer()
    test_3_doctor_v064_invariants()
    print("ALL v0.66.0 REGRESSIONS PASSED (3/3)")
