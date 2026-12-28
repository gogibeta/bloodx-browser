#!/usr/bin/env python3
"""BloodX v0.19.0 proven-cause regression suite.

Tests:
1. dynamic_script_src_loading: dynamically inserted <script src="..."> fetches, executes, and fires onload.
2. web_share_and_content_index: W3C navigator.share/canShare + ContentIndex + ServiceWorkerRegistration.prototype.index.
3. subresource_preload_script_no_double_fetch: <link rel="preload" as="script"> is not double-fetched while CSS/style preload are fetched cleanly.
"""

import http.server
import os
import socketserver
import subprocess
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin", "bloodx")


def clean_env(tmp_home, extra=None):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp_home}
    if extra:
        env.update(extra)
    return env


def start_server(handler_cls):
    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def test_1_dynamic_script_src_loading():
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            if self.path == "/":
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"""<!doctype html><html><body>
<div id="out">init</div>
<script>
const s = document.createElement("script");
s.src = "/dyn-chunk.js";
s.onload = () => {
  document.getElementById("out").textContent = (window.__DYN_OK || "no") + "|LOADED";
};
document.head.appendChild(s);
</script></body></html>""")
            elif self.path == "/dyn-chunk.js":
                self.send_header("Content-Type", "application/javascript")
                self.end_headers()
                self.wfile.write(b"window.__DYN_OK = 'CHUNK_RAN';")
            else:
                self.end_headers()

    srv, port = start_server(H)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(
                [BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"],
                capture_output=True, text=True, env=clean_env(tmp), timeout=10
            )
            assert r.returncode == 0, f"rc={r.returncode} stderr={r.stderr}"
            assert "/dyn-chunk.js" in hits, f"dynamic script not fetched: {hits}"
            assert "CHUNK_RAN|LOADED" in r.stdout, f"unexpected output: {r.stdout}"
    finally:
        srv.shutdown()


def test_2_web_share_and_content_index():
    html = """<!doctype html><html><body>
<div id="out">init</div>
<script>
const hasShare = typeof navigator.share === "function" && typeof navigator.canShare === "function" && navigator.canShare({ title: "t", url: "https://example.com" }) === true;
const hasCI = typeof window.ContentIndex === "function" && typeof ServiceWorkerRegistration === "function" && ("index" in ServiceWorkerRegistration.prototype);
document.getElementById("out").textContent = `SHARE:${hasShare}|CI:${hasCI}`;
</script></body></html>"""

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html.encode())

    srv, port = start_server(H)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(
                [BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"],
                capture_output=True, text=True, env=clean_env(tmp), timeout=10
            )
            assert "SHARE:true|CI:true" in r.stdout, f"unexpected output: {r.stdout} stderr={r.stderr}"
    finally:
        srv.shutdown()


def test_3_subresource_preload_script_no_double_fetch():
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            if self.path == "/":
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"""<html><head>
<link rel="preload" as="script" href="/huge.js">
<link rel="preload" as="style" href="/p.css">
<link rel="stylesheet" href="/a.css">
</head><body><h1>Fast</h1><script src="/huge.js"></script></body></html>""")
            else:
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"/* ok */")

    srv, port = start_server(H)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                [BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"],
                capture_output=True, text=True, env=clean_env(tmp), timeout=10
            )
            assert "/a.css" in hits and "/p.css" in hits, f"missing css subresources: {hits}"
            assert hits.count("/huge.js") == 1, f"expected /huge.js fetched once (by V8, not preloaded twice), got {hits}"
    finally:
        srv.shutdown()


def main():
    tests = [
        ("dynamic_script_src_loading", test_1_dynamic_script_src_loading),
        ("web_share_and_content_index", test_2_web_share_and_content_index),
        ("subresource_preload_script_no_double_fetch", test_3_subresource_preload_script_no_double_fetch),
    ]
    passed = 0
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
            passed += 1
        except Exception as e:
            print(f"FAIL {name}: {e}")
            failed += 1
    print(f"=== v0.19.0 Regressions: {passed}/{len(tests)} PASS, {failed} FAIL ===")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
