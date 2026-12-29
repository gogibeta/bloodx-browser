#!/usr/bin/env python3
"""BloodX v0.46.0 proven-cause regression suite (zero BLOODX_* env vars)."""

import http.server
import json
import os
import socketserver
import subprocess
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = str(ROOT / "bin" / "bloodx")


def clean_env(home_dir: str | None = None) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("BLOODX_")}
    if home_dir is not None:
        env["HOME"] = home_dir
    return env


def test_1_session_cookies_not_persisted_across_process_restarts():
    """RFC 6265 §5.3: persistent cookies survive cookies.json; session-only cookies do not."""
    seen_cookies = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/set":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Set-Cookie", "NID=persist_val; Path=/; Max-Age=3600")
                self.send_header("Set-Cookie", "SG_SS=ephemeral_val; Path=/")
                body = b"<html><body>cookies set</body></html>"
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/check":
                seen_cookies.append(self.headers.get("Cookie", ""))
                body = b"<html><body>checked</body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as srv:
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as tmp_home:
                env = clean_env(tmp_home)
                r1 = subprocess.run(
                    [BIN, "fetch", f"http://127.0.0.1:{port}/set", "--dump", "text"],
                    capture_output=True, text=True, timeout=15, env=env,
                )
                assert r1.returncode == 0, r1.stderr

                ck_file = Path(tmp_home) / ".cache" / "bloodx" / "profile" / "cookies.json"
                assert ck_file.exists(), f"cookies.json missing at {ck_file}"
                saved = json.loads(ck_file.read_text())
                names = {c["name"] for c in saved}
                assert "NID" in names, f"persistent cookie NID missing from cookies.json: {names}"
                assert "SG_SS" not in names, f"session cookie SG_SS leaked into cookies.json: {names}"

                r2 = subprocess.run(
                    [BIN, "fetch", f"http://127.0.0.1:{port}/check", "--dump", "text"],
                    capture_output=True, text=True, timeout=15, env=env,
                )
                assert r2.returncode == 0, r2.stderr
                assert len(seen_cookies) == 1, seen_cookies
                assert "NID=persist_val" in seen_cookies[0], f"NID not replayed: {seen_cookies[0]!r}"
                assert "SG_SS=ephemeral_val" not in seen_cookies[0], f"SG_SS replayed across restart: {seen_cookies[0]!r}"
        finally:
            srv.shutdown()
    print("PASS test_1_session_cookies_not_persisted_across_process_restarts")


def test_2_http_redirect_preserves_referer_and_sec_fetch_site():
    """Fetch §4.4: 3xx same-origin redirect on direct nav preserves empty Referer and Sec-Fetch-Site: none."""
    captured = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/start":
                self.send_response(302)
                self.send_header("Location", "/dest")
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif self.path == "/dest":
                captured["referer"] = self.headers.get("Referer", "")
                captured["sec_fetch_site"] = self.headers.get("Sec-Fetch-Site", "")
                body = b"<html><body>redirect landed</body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as srv:
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as tmp_home:
                r = subprocess.run(
                    [BIN, "fetch", f"http://127.0.0.1:{port}/start", "--dump", "text"],
                    capture_output=True, text=True, timeout=15, env=clean_env(tmp_home),
                )
                assert r.returncode == 0, r.stderr
                assert captured.get("referer") == "", f"3xx overwrote Referer: {captured!r}"
                assert captured.get("sec_fetch_site") == "none", f"3xx overwrote Sec-Fetch-Site: {captured!r}"
        finally:
            srv.shutdown()
    print("PASS test_2_http_redirect_preserves_referer_and_sec_fetch_site")


def test_3_slow_ttfb_does_not_starve_async_script_budget():
    """Cold RTT / slow TTFB (>1.5s) must not starve JS <script async> execution budget."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/slow":
                time.sleep(1.55)
                body = (
                    b"<html><head><script async src='/async.js'></script></head>"
                    b"<body><div id='out'>pending</div></body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/async.js":
                body = b"document.getElementById('out').textContent = 'ASYNC_COMPLETED_AFTER_SLOW_TTFB';"
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as srv:
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as tmp_home:
                r = subprocess.run(
                    [BIN, "fetch", f"http://127.0.0.1:{port}/slow", "--dump", "text"],
                    capture_output=True, text=True, timeout=15, env=clean_env(tmp_home),
                )
                assert r.returncode == 0, r.stderr
                assert "ASYNC_COMPLETED_AFTER_SLOW_TTFB" in r.stdout, f"async script starved: {r.stdout!r}"
        finally:
            srv.shutdown()
    print("PASS test_3_slow_ttfb_does_not_starve_async_script_budget")


def test_4_version_0450():
    r = subprocess.run([BIN, "doctor"], capture_output=True, text=True, timeout=15, env=clean_env())
    assert r.returncode == 0 and json.loads(r.stdout).get("version") == "0.46.0", r.stdout
    print("PASS test_4_version_0450")


if __name__ == "__main__":
    tests = [
        test_1_session_cookies_not_persisted_across_process_restarts,
        test_2_http_redirect_preserves_referer_and_sec_fetch_site,
        test_3_slow_ttfb_does_not_starve_async_script_budget,
        test_4_version_0450,
    ]
    for fn in tests:
        fn()
    print(f"ALL {len(tests)}/{len(tests)} v0.46.0 REGRESSION TESTS PASSED")
