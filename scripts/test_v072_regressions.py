#!/usr/bin/env python3
"""BloodX v0.73.0 regression suite:
1. WHATWG HTML §7.4.2.3 + W3C Referrer Policy §8.3: script location.reload() uses
   activeDocument as sourceDocument (applying Referrer-Policy + stripping fragments)
   while sending JS-set cookies (e.g. token cookie) on the reload request.
2. Async submit handler (event.preventDefault() -> fetch() + document.cookie + hidden
   field mutation -> form.submit()) drains network & cookies before submitting both
   GET and POST forms with WHATWG application/x-www-form-urlencoded (+ / %2B) encoding.
3. Fast-path URL normalization & fragment stripping parity + doctor v0.73.0 invariants.
"""
import http.server
import json
import os
import pathlib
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
    proc = subprocess.Popen([BIN, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}) + "\n")
    proc.stdin.flush()
    while True:
        ln = proc.stdout.readline().strip()
        if ln.startswith("{") and json.loads(ln).get("id") == 0:
            break
    return proc


def main():
    doc = json.loads(subprocess.check_output([BIN, "doctor"], text=True))
    assert doc.get("version") == "0.73.0" and doc.get("mcp_tools") == 83 and doc.get("js_jit") == "off", doc

    reqs = []
    posts = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            ref = self.headers.get("Referer", "")
            ck = self.headers.get("Cookie", "")
            reqs.append(("GET", self.path, ref, ck))
            if self.path.startswith("/reload_direct"):
                if "TOK=ready123" in ck:
                    body = f"<html><head><title>DIRECT_OK</title></head><body><p>DIRECT_RELOAD_PASS ref={ref}</p></body></html>"
                else:
                    body = "<html><head><title>CH</title></head><body><script>document.cookie='TOK=ready123; path=/';location.reload();</script></body></html>"
            elif self.path == "/home":
                body = (
                    "<html><head><title>HOME</title></head><body>"
                    "<form id='sf' action='/reload_from_form' method='get'>"
                    "<input id='q' name='q' value=''>"
                    "<button id='go' type='submit'>Go</button>"
                    "</form></body></html>"
                )
            elif self.path.startswith("/reload_from_form"):
                if "TOK2=form456" in ck:
                    body = f"<html><head><title>FORM_RELOAD_OK</title></head><body><p>FORM_RELOAD_PASS ref={ref}</p></body></html>"
                else:
                    body = "<html><head><title>CH2</title></head><body><script>document.cookie='TOK2=form456; path=/';location.reload();</script></body></html>"
            elif self.path == "/async_post_form":
                body = (
                    "<html><head><title>ASYNC_POST</title></head><body>"
                    "<form id='pf' action='/post_sink#done' method='post'>"
                    "<input id='msg' name='msg' value=''>"
                    "<input id='tok' type='hidden' name='tok' value='init'>"
                    "<button id='sub' type='submit'>Send</button>"
                    "</form><script>"
                    "document.getElementById('pf').addEventListener('submit', function(e){"
                    "  e.preventDefault();"
                    "  fetch('/mint_token').then(r=>r.text()).then(t=>{"
                    "    document.getElementById('tok').value = t;"
                    "    document.cookie = 'ASYNC_CK=' + t + '; path=/';"
                    "    document.getElementById('pf').submit();"
                    "  });"
                    "});"
                    "</script></body></html>"
                )
            elif self.path == "/mint_token":
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"tok+72 ok")
                return
            else:
                body = "<html><head><title>404</title></head><body>nf</body></html>"
            raw = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0"))
            data = self.rfile.read(n).decode("utf-8", "replace")
            ref = self.headers.get("Referer", "")
            ck = self.headers.get("Cookie", "")
            reqs.append(("POST", self.path, ref, ck))
            posts.append((self.path, data, ref, ck))
            raw = b"<html><head><title>POST_OK</title></head><body><p>ASYNC_POST_DONE</p></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    srv = QuietTCPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    proc = start_mcp()
    mid = 1
    try:
        # 1. Direct nav + script location.reload(): hop 0 empty Referer; hop 1 activeDocument Referer (default policy)
        r1 = mcp_call(proc, mid, "goto", {"url": f"{base}/reload_direct?q=alpha+beta"}); mid += 1
        assert r1.get("ok") is True, r1
        t1 = mcp_call(proc, mid, "evaluate", {"expression": "document.title"}); mid += 1
        assert t1.get("value") == "DIRECT_OK", t1
        direct_hits = [x for x in reqs if x[1].startswith("/reload_direct")]
        assert len(direct_hits) == 2, direct_hits
        assert direct_hits[0][2] == "", f"initial direct nav had Referer: {direct_hits[0]}"
        assert direct_hits[1][2] == f"{base}/reload_direct?q=alpha+beta", f"script reload Referer mismatch: {direct_hits[1]}"
        assert "TOK=ready123" in direct_hits[1][3], f"reload missing JS cookie: {direct_hits[1]}"

        # 2. Form submit + script location.reload(): hop 0 Referer=/home; hop 1 activeDocument Referer (default policy)
        r2 = mcp_call(proc, mid, "goto", {"url": f"{base}/home"}); mid += 1
        assert r2.get("ok") is True, r2
        _ = mcp_call(proc, mid, "fill", {"selector": "#q", "value": "hello world+1"}); mid += 1
        r3 = mcp_call(proc, mid, "click", {"selector": "#go"}); mid += 1
        assert r3.get("ok") is True, r3
        t3 = mcp_call(proc, mid, "evaluate", {"expression": "document.title"}); mid += 1
        assert t3.get("value") == "FORM_RELOAD_OK", t3
        form_hits = [x for x in reqs if x[1].startswith("/reload_from_form")]
        assert len(form_hits) == 2, form_hits
        assert form_hits[0][1] == "/reload_from_form?q=hello+world%2B1", form_hits[0]
        assert form_hits[0][2] == f"{base}/home", form_hits[0]
        assert form_hits[1][2] == f"{base}/reload_from_form?q=hello+world%2B1", f"form script reload Referer mismatch: {form_hits[1]}"
        assert "TOK2=form456" in form_hits[1][3], form_hits[1]

        # 3. Async preventDefault -> fetch -> cookie + hidden field -> form.submit() POST
        r4 = mcp_call(proc, mid, "goto", {"url": f"{base}/async_post_form"}); mid += 1
        assert r4.get("ok") is True, r4
        _ = mcp_call(proc, mid, "fill", {"selector": "#msg", "value": "a b+c"}); mid += 1
        r5 = mcp_call(proc, mid, "click", {"selector": "#sub"}); mid += 1
        assert r5.get("ok") is True, r5
        assert len(posts) == 1, f"expected 1 async POST, got {posts}"
        p_path, p_body, p_ref, p_ck = posts[0]
        assert p_path == "/post_sink" and "#" not in p_path, posts[0]
        assert p_body == "msg=a+b%2Bc&tok=tok%2B72+ok", f"bad async POST body: {p_body!r}"
        assert "ASYNC_CK=tok+72 ok" in p_ck or "ASYNC_CK=tok" in p_ck, f"missing async cookie: {p_ck!r}"
        assert p_ref == f"{base}/async_post_form", posts[0]

        # Verify zero fragments leaked across all recorded requests
        leaked = [x for x in reqs if "#" in x[1] or "#" in x[2]]
        assert not leaked, f"fragment leaked: {leaked}"
        print(f"ALL v0.73.0 REGRESSION TESTS PASSED (reqs={len(reqs)}, posts={len(posts)}, leaked=0)")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        srv.shutdown()


if __name__ == "__main__":
    main()
