#!/usr/bin/env python3
"""BloodX v0.56.0 proven-cause regression suite (zero BLOODX_* env vars)."""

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


def test_1_ssr_rich_skips_blocking_beacons_and_long_timers():
    """SSR-rich pages (>=1500 chars) skip low-priority blocking beacons and speculative long timers."""
    beacon_hits = []
    ssr_para = "BloodX SSR content paragraph for median speed verification. " * 40  # >2300 chars

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/":
                body = (
                    f"<html><body><h1>SSR_OK_V46</h1><p>{ssr_para}</p>"
                    "<div id='late'>no_long</div>"
                    "<script>"
                    "navigator.sendBeacon('/slow_beacon', 'ping');"
                    "setTimeout(() => { document.getElementById('late').textContent = 'RAN_LONG'; }, 2000);"
                    "</script></body></html>"
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            beacon_hits.append(self.path)
            time.sleep(0.05)
            self.send_response(204)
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
                assert r.returncode == 0, r.stderr
                assert "SSR_OK_V46" in r.stdout, r.stdout[:200]
                assert "RAN_LONG" not in r.stdout, "long timer should not run on SSR-rich page"
                assert len(beacon_hits) == 1 and beacon_hits[0] == "/slow_beacon", f"expected single W3C sendBeacon delivery on SSR-rich page: {beacon_hits}"
                assert dt_ms < 800, f"SSR-rich page took too long: {dt_ms:.0f}ms"
        finally:
            srv.shutdown()
    print("PASS test_1_ssr_rich_skips_blocking_beacons_and_long_timers")


def test_2_form_submit_collects_post_submit_hidden_inputs_and_syncs_cookies():
    """HTML5 §4.10.21.3: submit listener hidden-input mutations + document.cookie sync before nav."""
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/":
                body = (
                    b"<html><body>"
                    b"<form id='f' action='/search' method='GET'>"
                    b"<input id='q' name='q' type='text' value=''>"
                    b"<input id='sei' name='sei' type='hidden' value='init'>"
                    b"<button type='submit'>Go</button>"
                    b"</form>"
                    b"<script>"
                    b"document.getElementById('f').addEventListener('submit', function() {"
                    b"  document.getElementById('sei').value = 'dynamic_tok_v46';"
                    b"  document.cookie = 'FORM_CK=from_submit; Path=/';"
                    b"});"
                    b"</script></body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path.startswith("/search"):
                seen.append((self.path, self.headers.get("Cookie", "")))
                body = f"<html><body>LANDED {self.path}</body></html>".encode()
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
                p = subprocess.Popen(
                    [BIN, "mcp"],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, env=clean_env(tmp_home),
                )
                cmds = [
                    ("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}),
                    ("tools/call", {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/"}}),
                    ("tools/call", {"name": "fill", "arguments": {"selector": "#q", "value": "rust"}}),
                    ("tools/call", {"name": "press_key", "arguments": {"key": "Enter", "selector": "#q"}}),
                ]
                for i, (method, params) in enumerate(cmds, 1):
                    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n")
                    p.stdin.flush()
                    _ = p.stdout.readline()
                p.stdin.close()
                p.wait(timeout=10)
                assert len(seen) == 1, f"expected 1 /search hit, got {seen}"
                path, ck = seen[0]
                assert "q=rust" in path, f"missing q=rust in {path}"
                assert "sei=dynamic_tok_v46" in path, f"submit-mutated hidden input missing: {path}"
                assert "FORM_CK=from_submit" in ck, f"submit-set cookie not synced: {ck!r}"
        finally:
            srv.shutdown()
    print("PASS test_2_form_submit_collects_post_submit_hidden_inputs_and_syncs_cookies")


def test_3_fast_fail_bot_wall_skips_v8_spin():
    """Hard fast_fail bot-walls (e.g. DataDome 403) stop immediately without spinning V8."""
    heavy_hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/":
                body = (
                    b"<html><head><script src='/heavy.js'></script></head>"
                    b"<body><p>Access blocked by DataDome</p>"
                    b"<iframe src='https://geo.captcha-delivery.com/captcha/'></iframe></body></html>"
                )
                self.send_response(403)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/heavy.js":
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
                assert len(heavy_hits) == 0, f"V8 fetched script on fast_fail bot wall: {heavy_hits}"
                assert dt_ms < 700, f"fast_fail bot wall took too long: {dt_ms:.0f}ms"
        finally:
            srv.shutdown()
    print("PASS test_3_fast_fail_bot_wall_skips_v8_spin")


def test_4_version_0460():
    r = subprocess.run([BIN, "doctor"], capture_output=True, text=True, timeout=15, env=clean_env())
    assert r.returncode == 0 and json.loads(r.stdout).get("version") == "0.73.0", r.stdout
    print("PASS test_4_version_0460")


if __name__ == "__main__":
    tests = [
        test_1_ssr_rich_skips_blocking_beacons_and_long_timers,
        test_2_form_submit_collects_post_submit_hidden_inputs_and_syncs_cookies,
        test_3_fast_fail_bot_wall_skips_v8_spin,
        test_4_version_0460,
    ]
    for fn in tests:
        fn()
    print(f"ALL {len(tests)}/{len(tests)} v0.56.0 REGRESSION TESTS PASSED")
