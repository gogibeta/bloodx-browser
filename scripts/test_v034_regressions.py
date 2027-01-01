#!/usr/bin/env python3
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
import time

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def run_server(handler_cls):
    class Srv(socketserver.TCPServer):
        allow_reuse_address = True

    srv = Srv(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def test_1_form_reflected_props_and_request_submit_validation():
    html = """<!doctype html><html><body><div id="out"></div>
<form id="f1" action="/search" method="GET">
  <input id="q" name="q" value="rust" required>
  <button id="b_ok" type="submit" formaction="/alt">Go</button>
  <button id="b_bad" type="button">No</button>
</form>
<button id="b_out" type="submit">Outside</button>
<script>
const f = document.getElementById("f1");
const res = [];
res.push(f.action.endsWith("/search") ? "act:ok" : "act:" + f.action);
res.push("m:" + f.method);
try { f.requestSubmit(document.getElementById("b_bad")); res.push("bad:noerr"); }
catch (e) { res.push("bad:" + e.name); }
try { f.requestSubmit(document.getElementById("b_out")); res.push("out:noerr"); }
catch (e) { res.push("out:" + e.name); }
let evSub = null;
f.addEventListener("submit", (e) => { evSub = e.submitter ? e.submitter.id : "null"; e.preventDefault(); });
f.requestSubmit(document.getElementById("b_ok"));
res.push("ev:" + evSub);
document.getElementById("out").textContent = res.join("|");
</script></body></html>"""

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v034_t1_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "act:ok|m:get|bad:TypeError|out:NotFoundError|ev:b_ok" in r.stdout, f"unexpected: {r.stdout!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_2_mcp_evaluate_navurl_and_same_origin_referer():
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Referer", ""), self.headers.get("Sec-Fetch-Site", "")))
            if self.path.startswith("/search"):
                body = f"<html><head><title>Search OK</title></head><body><h1>SERP:{self.path}</h1></body></html>".encode()
            else:
                body = (
                    "<!doctype html><html><head><title>Home</title></head><body>"
                    "<form id='sf' action='/search' method='GET'>"
                    "<textarea name='q'></textarea>"
                    "<input type='hidden' name='src' value='hp'>"
                    "</form></body></html>"
                ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v034_t2_")
    try:
        p = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env={"PATH": "/usr/bin:/bin", "HOME": td},
        )
        def rpc(i, m, pr):
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": m, "params": pr}) + "\n")
            p.stdin.flush()
            return json.loads(p.stdout.readline())

        rpc(1, "initialize", {})
        rpc(2, "tools/call", {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/"}})
        ev = rpc(3, "tools/call", {
            "name": "evaluate",
            "arguments": {"expression": "(() => { document.querySelector('textarea[name=\"q\"]').value = 'bloodx'; document.getElementById('sf').requestSubmit(); return 'go'; })()"},
        })
        p.terminate()
        p.wait(timeout=3)
        payload = json.loads(ev["result"]["content"][0]["text"])
        assert payload.get("ok") is True, payload
        assert payload.get("navigated") is True, payload
        assert f"/search?q=bloodx&src=hp" in payload.get("url", ""), payload
        assert len(seen) >= 2, seen
        assert seen[1][0] == "/search?q=bloodx&src=hp", seen
        assert seen[1][1] == f"http://127.0.0.1:{port}/", f"missing same-origin Referer: {seen}"
        assert seen[1][2] == "same-origin", f"missing same-origin SFS: {seen}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_3_submit_bypasses_event_while_request_submit_fires_it():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/direct"):
                body = b"<html><body>DIRECT_SUBMIT_OK</body></html>"
            else:
                body = (
                    "<!doctype html><html><body>"
                    "<form id='f' action='/direct' method='GET'><input name='a' value='1'></form>"
                    "<script>"
                    "let fired = false;"
                    "const f = document.getElementById('f');"
                    "f.addEventListener('submit', (e) => { fired = true; e.preventDefault(); });"
                    "f.submit();"
                    "</script></body></html>"
                ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v034_t3_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "DIRECT_SUBMIT_OK" in r.stdout, f"form.submit() was blocked by submit listener: {r.stdout!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0340():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True, text=True, timeout=10,
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["version"] == _V, data


if __name__ == "__main__":
    tests = [
        test_1_form_reflected_props_and_request_submit_validation,
        test_2_mcp_evaluate_navurl_and_same_origin_referer,
        test_3_submit_bypasses_event_while_request_submit_fires_it,
        test_4_version_0340,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.56.0 regressions: {len(tests)}/{len(tests)} PASS")
