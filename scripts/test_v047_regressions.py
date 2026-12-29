#!/usr/bin/env python3
"""BloodX v0.50.0 proven-cause regression suite (zero BLOODX_* env vars)."""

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


def test_1_awswaf_js_challenge_executes_and_reloads():
    """AwsWaf JS challenge pages must still execute V8 (not pre-V8 fast-fail) and resolve."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/":
                body = (
                    b"<html><head><title>Challenge</title></head><body>"
                    b"<div id='awswaf-challenge'>Loading...</div>"
                    b"<script>"
                    b"document.cookie = 'aws-waf-token=ok47; Path=/';"
                    b"location.replace('/product');"
                    b"</script></body></html>"
                )
                self.send_response(202)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/product":
                ck = self.headers.get("Cookie", "")
                if "aws-waf-token=ok47" in ck:
                    body = b"<html><body><h1>AMAZON_RESTORED_V47</h1><p>Full store content loaded after JS challenge.</p></body></html>"
                else:
                    body = f"<html><body>MISSING_TOKEN ck={ck}</body></html>".encode()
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
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp_home:
                r = subprocess.run(
                    [BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"],
                    capture_output=True, text=True, timeout=15, env=clean_env(tmp_home),
                )
                assert r.returncode == 0, r.stderr
                assert "AMAZON_RESTORED_V47" in r.stdout, f"AwsWaf JS challenge did not execute: {r.stdout!r}"
        finally:
            srv.shutdown()
    print("PASS test_1_awswaf_js_challenge_executes_and_reloads")


def test_2_beacon_only_drain_round_resumes_paused_timers():
    """Beacon-only drain rounds must resume event-loop timers paused by hasNet==true."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/":
                body = (
                    b"<html><body><div id='out'>pending</div><script>"
                    b"let step = 0;"
                    b"function tick() {"
                    b"  step++;"
                    b"  const img = new Image(); img.src = '/gen_204?s=' + step;"
                    b"  if (step < 4) { setTimeout(tick, 35); }"
                    b"  else { document.getElementById('out').textContent = 'ALL_4_BEACON_PAUSED_TIMERS_COMPLETED'; }"
                    b"}"
                    b"tick();"
                    b"</script></body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path.startswith("/gen_204"):
                self.send_response(204)
                self.end_headers()
            else:
                self.send_response(404)
                self.end_headers()

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as srv:
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp_home:
                r = subprocess.run(
                    [BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"],
                    capture_output=True, text=True, timeout=15, env=clean_env(tmp_home),
                )
                assert r.returncode == 0, r.stderr
                assert "ALL_4_BEACON_PAUSED_TIMERS_COMPLETED" in r.stdout, f"timers stranded after beacon round: {r.stdout!r}"
        finally:
            srv.shutdown()
    print("PASS test_2_beacon_only_drain_round_resumes_paused_timers")


def test_3_native_only_akamai_wall_fast_fails_without_v8_spin():
    """In NativeOnly mode, Akamai 'Pardon Our Interruption' stops cleanly without spinning V8."""
    heavy_hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/":
                body = (
                    b"<html><head><title>Pardon Our Interruption...</title>"
                    b"<script src='/akamai_heavy.js'></script></head>"
                    b"<body><p>Pardon Our Interruption. As you were browsing something made us think you were a bot.</p></body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/akamai_heavy.js":
                heavy_hits.append(self.path)
                time.sleep(2.5)
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript")
                self.end_headers()
                self.wfile.write(b"console.log('should not run');")
            else:
                self.send_response(404)
                self.end_headers()

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as srv:
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp_home:
                t0 = time.monotonic()
                r = subprocess.run(
                    [BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"],
                    capture_output=True, text=True, timeout=15, env=clean_env(tmp_home),
                )
                dt_ms = (time.monotonic() - t0) * 1000
                assert len(heavy_hits) == 0, f"V8 fetched script on Akamai wall: {heavy_hits}"
                assert dt_ms < 700, f"Akamai wall spun too long: {dt_ms:.0f}ms"
        finally:
            srv.shutdown()
    print("PASS test_3_native_only_akamai_wall_fast_fails_without_v8_spin")


def test_4_version_0470():
    r = subprocess.run([BIN, "doctor"], capture_output=True, text=True, timeout=15, env=clean_env())
    assert r.returncode == 0 and json.loads(r.stdout).get("version") == "0.50.0", r.stdout
    print("PASS test_4_version_0470")


if __name__ == "__main__":
    tests = [
        test_1_awswaf_js_challenge_executes_and_reloads,
        test_2_beacon_only_drain_round_resumes_paused_timers,
        test_3_native_only_akamai_wall_fast_fails_without_v8_spin,
        test_4_version_0470,
    ]
    for fn in tests:
        fn()
    print(f"ALL {len(tests)}/{len(tests)} v0.50.0 REGRESSION TESTS PASSED")
