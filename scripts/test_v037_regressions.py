#!/usr/bin/env python3
"""BloodX v0.54.0 proven-cause regression suite (zero BLOODX_* env vars)."""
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
    class Srv(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    srv = Srv(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def test_1_subresources_loaded_after_slow_main_document():
    # Main HTML takes 260ms (> old 180ms t0 bug); local sub_t0 budget must still fetch CSS + icon!
    hits = []
    html = (
        "<!doctype html><html><head>"
        "<link rel='stylesheet' href='/app.css'>"
        "<link rel='icon' href='/fav.ico'>"
        "</head><body><h1>SUBRES_SLOW_MAIN_OK</h1></body></html>"
    ).encode("utf-8")

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            if self.path == "/":
                time.sleep(0.26)
                ct, body = "text/html; charset=utf-8", html
            elif self.path == "/app.css":
                ct, body = "text/css", b"body { color: black; }"
            else:
                ct, body = "image/x-icon", b"\x00\x00\x01\x00"
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v037_t1_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td, "BLOODX_NET_TRACE": "1"},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "/app.css" in hits, f"CSS not fetched after 260ms main doc: {hits}"
        assert "html_subres=1" in r.stderr or "html_subres=2" in r.stderr, r.stderr
        assert "drain_reqs=0" in r.stderr, r.stderr
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_2_wire_summary_counts_drain_reqs_and_html_subres():
    html = (
        "<!doctype html><html><head><link rel='stylesheet' href='/s.css'></head>"
        "<body><h1>COUNT_OK</h1><script>fetch('/api/data');</script></body></html>"
    ).encode("utf-8")

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/s.css":
                ct, body = "text/css", b"h1{margin:0}"
            elif self.path == "/api/data":
                ct, body = "application/json", b'{"ok":true}'
            else:
                ct, body = "text/html; charset=utf-8", html
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v037_t2_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td, "BLOODX_NET_TRACE": "1"},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "subresources=2" in r.stderr and "html_subres=1" in r.stderr and "drain_reqs=1" in r.stderr, r.stderr
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_3_subresources_opt_out_still_works():
    hits = []
    html = b"<!doctype html><html><head><link rel='stylesheet' href='/skip.css'></head><body>OPT_OUT</body></html>"

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v037_t3_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td, "BLOODX_SUBRESOURCES": "0", "BLOODX_NET_TRACE": "1"},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "/skip.css" not in hits, hits
        assert "html_subres=0" in r.stderr, r.stderr
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0370():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True, text=True, timeout=10,
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["version"] == "0.54.0", data


if __name__ == "__main__":
    tests = [
        test_1_subresources_loaded_after_slow_main_document,
        test_2_wire_summary_counts_drain_reqs_and_html_subres,
        test_3_subresources_opt_out_still_works,
        test_4_version_0370,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.54.0 regressions: {len(tests)}/{len(tests)} PASS")
