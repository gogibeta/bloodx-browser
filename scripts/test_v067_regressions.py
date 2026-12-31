#!/usr/bin/env python3
"""BloodX v0.73.0 regression suite:
1. HTML5 §4.10.21.2/3 Form Submission, Token-Script Drain, Child-Span Click, Enter Implicit Submit,
   Pre-Submit Beacon/Cookie Flush, and POST Chrome Nav Headers:
   - Homepage serves <form action="/search" method="GET"> with hidden tokens (source, ei, iflsig),
     <fieldset disabled> trap (excluded) + first <legend> control (included), async focus/input
     JS listener that injects/updates hidden sca_esv via Promise microtask + queues
     navigator.sendBeacon("/gen_204", ...) and document.cookie on submit, and a submit button
     <button type="submit" name="btnK" value="Search"><span>Search</span></button>.
   - Verifies child-<span> click activation, tree-order entry list (hidden + q + submitter in exact
     DOM order), async input-handler token drain before submit, sendBeacon flush before navigation,
     cookie sync, Referer/Sec-Fetch-Site: same-origin/Sec-Fetch-User: ?1, Enter implicit submit
     (skipping disabled fieldset buttons), and POST form Chrome nav headers (Origin, sec-ch-ua*,
     Sec-Fetch-Mode: navigate, Sec-Fetch-Dest: document, Sec-Fetch-User: ?1).
2. p95 Tail: External <script src="..."> batching preserves exact HTML5 sync-before-defer order
   across 6 external scripts with zero skipped scripts.
3. Pure-Blood v0.73.0 doctor invariants (version 0.73.0, 83 MCP tools, jitless default, zero CDP).
"""
import http.server
import json
import pathlib
import socketserver
import subprocess
import threading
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


def start_mcp():
    proc = subprocess.Popen(
        [BIN, "mcp"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}) + "\n")
    proc.stdin.flush()
    while True:
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP init EOF")
        if line.strip().startswith("{"):
            break
    return proc


def test_1_form_token_drain_click_enter_and_post_headers():
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _rec(self, method, body=""):
            p = urllib.parse.urlsplit(self.path)
            hdrs = {k.lower(): v for k, v in self.headers.items()}
            seen.append((method, p.path, p.query, hdrs, body))
            return p

        def do_POST(self):
            ln = int(self.headers.get("Content-Length") or "0")
            body = self.rfile.read(ln).decode("utf-8", "replace") if ln > 0 else ""
            p = self._rec("POST", body)
            if p.path == "/gen_204":
                self.send_response(204)
                self.end_headers()
                return
            if p.path == "/post_search":
                out = f"<html><body><h1>POST_OK</h1><p>{body}</p></body></html>".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
                return
            self.send_response(404)
            self.end_headers()

        def do_GET(self):
            p = self._rec("GET")
            if p.path == "/":
                html = """<!doctype html><html><head><meta name="referrer" content="origin"></head><body>
                <form id="f1" action="/search?stale=1" method="GET">
                  <input type="hidden" name="source" value="hp">
                  <input type="hidden" name="ei" value="ei_v067">
                  <input id="q" name="q" type="text" value="">
                  <fieldset disabled>
                    <legend><input type="hidden" name="leg" value="keep"></legend>
                    <input type="hidden" name="dis" value="drop">
                    <button type="submit" name="badBtn" value="no">No</button>
                  </fieldset>
                  <button id="subBtn" type="submit" name="btnK" value="Go"><span id="subSpan">Search</span></button>
                  <input type="hidden" name="iflsig" value="sig_v067">
                  <input id="sca" type="hidden" name="sca_esv" value="pending">
                </form>
                <form id="f2" action="/post_search" method="POST">
                  <input id="pq" name="pq" type="text" value="hello world">
                  <button id="pbtn" type="submit" name="pb" value="1">Post</button>
                </form>
                <script>
                  const q = document.getElementById('q');
                  q.addEventListener('input', () => {
                    Promise.resolve().then(() => {
                      document.getElementById('sca').value = 'drained_tok_v067';
                      document.cookie = 'form_ck=ready_v067; path=/';
                    });
                  });
                  document.getElementById('f1').addEventListener('submit', () => {
                    navigator.sendBeacon('/gen_204', 'ev=submit_v067');
                  });
                </script>
                </body></html>""".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Set-Cookie", "NID=home_v067; Path=/")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return
            if p.path == "/search":
                out = f"<html><body><h1>SERP_OK</h1><p>{p.query}</p></body></html>".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
                return
            self.send_response(404)
            self.end_headers()

    srv = QuietTCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    proc = start_mcp()
    try:
        base = f"http://127.0.0.1:{port}"
        mcp_call(proc, 1, "goto", {"url": base + "/"})
        mcp_call(proc, 2, "fill", {"selector": "#q", "value": "rust lang"})
        # Click child <span> inside <button type="submit">
        r_clk = mcp_call(proc, 3, "click", {"selector": "#subSpan"})
        assert r_clk.get("ok") and r_clk.get("navigated"), r_clk

        searches = [x for x in seen if x[0] == "GET" and x[1] == "/search"]
        beacons = [x for x in seen if x[0] == "POST" and x[1] == "/gen_204"]
        assert len(searches) == 1, seen
        assert len(beacons) >= 1 and "submit_v067" in beacons[0][4], beacons
        q_str = searches[0][2]
        # Exact tree order: source -> ei -> q -> leg -> btnK -> iflsig -> sca_esv (no stale=1, no dis, no badBtn)
        expected_q = "source=hp&ei=ei_v067&q=rust+lang&leg=keep&btnK=Go&iflsig=sig_v067&sca_esv=drained_tok_v067"
        assert q_str == expected_q, f"query mismatch:\n got: {q_str}\n exp: {expected_q}"
        sh = searches[0][3]
        assert sh.get("referer") == base + "/", sh
        assert sh.get("sec-fetch-site") == "same-origin", sh
        assert sh.get("sec-fetch-user") == "?1", sh
        assert "NID=home_v067" in sh.get("cookie", "") and "form_ck=ready_v067" in sh.get("cookie", ""), sh

        # Enter implicit submit must skip disabled fieldset button and pick #subBtn
        seen.clear()
        mcp_call(proc, 4, "goto", {"url": base + "/"})
        mcp_call(proc, 5, "fill", {"selector": "#q", "value": "weather tokyo"})
        r_ent = mcp_call(proc, 6, "press_key", {"selector": "#q", "key": "Enter"})
        assert r_ent.get("ok") and r_ent.get("navigated"), r_ent
        searches2 = [x for x in seen if x[0] == "GET" and x[1] == "/search"]
        assert len(searches2) == 1, seen
        exp_ent = "source=hp&ei=ei_v067&q=weather+tokyo&leg=keep&btnK=Go&iflsig=sig_v067&sca_esv=drained_tok_v067"
        assert searches2[0][2] == exp_ent, f"enter mismatch: {searches2[0][2]}"

        # POST form submission must send Chrome nav headers (Origin, sec-ch-ua, Sec-Fetch-Mode: navigate, Sec-Fetch-Dest: document, Sec-Fetch-User: ?1)
        seen.clear()
        mcp_call(proc, 7, "goto", {"url": base + "/"})
        r_post = mcp_call(proc, 8, "click", {"selector": "#pbtn"})
        assert r_post.get("ok") and r_post.get("navigated"), r_post
        posts = [x for x in seen if x[0] == "POST" and x[1] == "/post_search"]
        assert len(posts) == 1, seen
        ph = posts[0][3]
        assert ph.get("origin") == base, ph
        assert ph.get("sec-fetch-site") == "same-origin", ph
        assert ph.get("sec-fetch-mode") == "navigate", ph
        assert ph.get("sec-fetch-dest") == "document", ph
        assert ph.get("sec-fetch-user") == "?1", ph
        assert "sec-ch-ua" in ph, ph
        assert posts[0][4] == "pq=hello+world&pb=1", posts[0][4]
        print("PASS test_1_form_token_drain_click_enter_and_post_headers")
    finally:
        proc.terminate()
        srv.shutdown()


def test_2_external_script_order_and_zero_skip():
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            p = urllib.parse.urlsplit(self.path).path
            hits.append(p)
            if p == "/":
                html = """<!doctype html><html><head>
                  <script src="/s1.js"></script>
                  <script src="/s2.js" defer></script>
                  <script src="/s3.js"></script>
                  <script src="/s4.js" defer></script>
                  <script src="/s5.js"></script>
                  <script src="/s6.js" defer></script>
                </head><body><div id="out"></div></body></html>""".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return
            if p.startswith("/s") and p.endswith(".js"):
                tag = p[1:-3]
                body = f"window.__ord=(window.__ord||[]);window.__ord.push('{tag}');document.getElementById('out').textContent=window.__ord.join(',');".encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

    srv = QuietTCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        out = subprocess.check_output([BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"], text=True, timeout=20)
        assert "s1,s3,s5,s2,s4,s6" in out, f"bad script order: {out!r} hits={hits}"
        assert len([h for h in hits if h.startswith("/s")]) == 6, hits
        print("PASS test_2_external_script_order_and_zero_skip")
    finally:
        srv.shutdown()


def test_3_v067_doctor_invariants():
    d = json.loads(subprocess.check_output([BIN, "doctor"], text=True, timeout=15))
    assert d.get("version") == "0.73.0", d
    assert d.get("js_jit") == "off", d
    assert d.get("js_jit_wx") is True, d
    assert d.get("mcp_tools") == 83, d
    assert "cdp_fallback" not in d and "fallback_configured" not in d, d
    print("PASS test_3_v067_doctor_invariants")


if __name__ == "__main__":
    test_1_form_token_drain_click_enter_and_post_headers()
    test_2_external_script_order_and_zero_skip()
    test_3_v067_doctor_invariants()
    print("ALL v0.73.0 REGRESSION TESTS PASSED")
