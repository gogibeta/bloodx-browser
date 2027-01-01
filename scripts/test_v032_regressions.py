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


def test_1_large_script_exec_separated_from_drain_budget():
    pad = "/*" + ("a" * 540000) + "*/\n"
    bundle_js = pad + (
        "var t0 = Date.now(); while (Date.now() - t0 < 120) {}\n"
        "fetch('/after-bundle').then(r => r.text()).then(t => {\n"
        "  document.getElementById('out').textContent = 'BUNDLE_OK:' + t;\n"
        "});\n"
    )
    html = (
        "<!doctype html><html><body><div id='out'>WAIT</div><script>\n"
        "var s = document.createElement('script'); s.src = '/big.js'; document.head.appendChild(s);\n"
        "</script></body></html>"
    )

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/big.js":
                body = bundle_js.encode("utf-8")
                ct = "application/javascript"
            elif self.path == "/after-bundle":
                body = b"STAMPED_AFTER_EXEC"
                ct = "text/plain"
            else:
                body = html.encode("utf-8")
                ct = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v032_big_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td, "BLOODX_JS_TRACE": "1"},
            capture_output=True, text=True, timeout=20,
        )
        assert r.returncode == 0, r.stderr
        assert "BUNDLE_OK:STAMPED_AFTER_EXEC" in r.stdout, f"post-bundle fetch did not stamp: {r.stdout!r}"
        assert "fetch_ms=" in r.stderr and "exec_ms=" in r.stderr, f"missing script timing trace: {r.stderr!r}"
        assert "script_exec_ms=" in r.stderr, f"missing script_exec_ms in drain-exit: {r.stderr!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_2_connected_callback_only_fires_when_connected():
    html = """<!doctype html><html><body><div id="out"></div><script>
let calls = [];
class TestWidget extends HTMLElement {
  connectedCallback() { calls.push(this.isConnected ? "conn" : "detached"); }
}
customElements.define("test-widget", TestWidget);
const det = document.createElement("div");
const w = document.createElement("test-widget");
det.appendChild(w);
const before = calls.join(",");
document.body.appendChild(det);
const after = calls.join(",");
document.getElementById("out").textContent = "BEFORE:" + before + "|AFTER:" + after;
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
    td = tempfile.mkdtemp(prefix="bloodx_v032_ce_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "BEFORE:|AFTER:conn" in r.stdout, f"unexpected connectedCallback firing: {r.stdout!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_3_wire_summary_present_and_well_formed():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"<html><body><h1>Wire Check</h1></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v032_wire_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td, "BLOODX_NET_TRACE": "1"},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        wire = [ln for ln in r.stderr.splitlines() if "[wire-summary]" in ln]
        assert wire and "streams=[" in wire[-1] and "next_sid=" in wire[-1], f"bad wire-summary: {r.stderr!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0320():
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
        test_1_large_script_exec_separated_from_drain_budget,
        test_2_connected_callback_only_fires_when_connected,
        test_3_wire_summary_present_and_well_formed,
        test_4_version_0320,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.56.0 regressions: {len(tests)}/{len(tests)} PASS")
