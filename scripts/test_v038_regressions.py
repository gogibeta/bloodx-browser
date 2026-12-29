#!/usr/bin/env python3
"""BloodX v0.47.0 proven-cause regression suite (zero BLOODX_* env vars by default)."""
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


def test_1_subresources_skip_script_bodies_malformed_urls_and_dedup():
    hits = []
    html = (
        "<!doctype html><html><head>"
        "<link rel='stylesheet' href='/a.css'>"
        "<link rel='stylesheet' href='/a.css'>"
        "<link rel='stylesheet' href='/b.css'>"
        "<link rel='stylesheet' href='/c.css'>"
        "<script>var s = '<img src=\"/bad/\";><link rel=\"stylesheet\" href=\"/from_js.css\">';</script>"
        "</head><body><h1>SUB_CLEAN_OK</h1></body></html>"
    ).encode("utf-8")

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            ct = "text/html; charset=utf-8" if self.path == "/" else "text/css"
            body = html if self.path == "/" else b"body{}"
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v038_t1_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td, "BLOODX_NET_TRACE": "1"},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert hits.count("/a.css") == 1, f"duplicate /a.css fetch: {hits}"
        assert "/b.css" in hits, f"missing /b.css: {hits}"
        assert "/c.css" not in hits, f"exceeded cap=2: {hits}"
        assert "/from_js.css" not in hits, f"parsed inside <script>: {hits}"
        assert not any("/bad/" in h for h in hits), f"fetched malformed URL: {hits}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_2_e2_sgss_diagnostic_logs_len_gen_and_age():
    tok = "X" * 1234

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/hop2"):
                body = b"<html><body><h1>HOP2_OK</h1></body></html>"
            else:
                body = (
                    "<!doctype html><html><body><script>"
                    f"document.cookie = 'SG_SS={tok}; path=/';"
                    "location.href = '/hop2';"
                    "</script></body></html>"
                ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v038_t2_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td, "BLOODX_NET_TRACE": "1"},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "HOP2_OK" in r.stdout, r.stdout
        assert "[diag-sgss] hop=1 sg_ss_len=1234 " in r.stderr, f"missing [diag-sgss]: {r.stderr!r}"
        assert "sg_ss_len=1234 " in r.stderr and "sg_ss_gen_ms=" in r.stderr and "sg_ss_age_ms=" in r.stderr, r.stderr
        assert tok not in r.stderr, "SG_SS cookie value leaked into stderr!"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_3_e3_honest_ua_opt_in_does_not_affect_default():
    seen_ua = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen_ua.append(self.headers.get("User-Agent", ""))
            body = b"<html><body>UA_OK</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v038_t3_")
    try:
        r1 = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"], env={"PATH": "/usr/bin:/bin", "HOME": td}, capture_output=True, text=True, timeout=15)
        r2 = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"], env={"PATH": "/usr/bin:/bin", "HOME": td, "BLOODX_HONEST_UA": "1"}, capture_output=True, text=True, timeout=15)
        assert r1.returncode == 0 and r2.returncode == 0
        assert "Chrome/" in seen_ua[0], f"default UA altered: {seen_ua[0]!r}"
        assert "BloodX/0.47.0" in seen_ua[1] and "Chrome/" not in seen_ua[1], f"honest UA not applied: {seen_ua[1]!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0380():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True, text=True, timeout=10,
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["version"] == "0.47.0", data


if __name__ == "__main__":
    tests = [
        test_1_subresources_skip_script_bodies_malformed_urls_and_dedup,
        test_2_e2_sgss_diagnostic_logs_len_gen_and_age,
        test_3_e3_honest_ua_opt_in_does_not_affect_default,
        test_4_version_0380,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.47.0 regressions: {len(tests)}/{len(tests)} PASS")
