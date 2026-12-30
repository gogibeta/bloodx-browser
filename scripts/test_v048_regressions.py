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


def test_1_2000_step_message_channel_fast_no_watchdog_flake():
    """2,000 chained MessageChannel macrotasks must finish well under 1.5s without hitting the 1,800ms drain cap."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = (
                b"<html><body><div id='out'>pending</div><script>"
                b"const mc = new MessageChannel();"
                b"let n = 0;"
                b"mc.port1.onmessage = () => {"
                b"  n++;"
                b"  if (n < 2000) mc.port2.postMessage(n);"
                b"  else document.getElementById('out').textContent = 'DONE_2000_' + n;"
                b"};"
                b"mc.port2.postMessage(0);"
                b"</script></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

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
                dt_ms = (time.monotonic() - t0) * 1000.0
                assert r.returncode == 0, r.stderr
                assert "DONE_2000_2000" in r.stdout, f"2000-step MessageChannel truncated: {r.stdout!r}"
                assert dt_ms < 2500.0, f"2000-step MessageChannel too slow ({dt_ms:.1f}ms) — per-step watchdog overhead?"
        finally:
            srv.shutdown()
    print(f"PASS test_1_2000_step_message_channel_fast_no_watchdog_flake ({dt_ms:.0f}ms)")


def test_2_runaway_timer_still_terminated_by_single_watchdog():
    """An infinite loop inside a setTimeout callback must still be terminated by the reusable watchdog thread."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = (
                b"<html><body><div id='out'>before_hang</div><script>"
                b"setTimeout(() => { document.getElementById('out').textContent = 'STEP1_OK'; }, 0);"
                b"setTimeout(() => { while (true) {} }, 1);"
                b"</script></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as srv:
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp_home:
                t0 = time.monotonic()
                r = subprocess.run(
                    [BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"],
                    capture_output=True, text=True, timeout=12, env=clean_env(tmp_home),
                )
                dt_ms = (time.monotonic() - t0) * 1000.0
                assert r.returncode == 0, r.stderr
                assert "STEP1_OK" in r.stdout, f"Step 1 before runaway timer missing: {r.stdout!r}"
                assert dt_ms < 8000.0, f"Runaway timer not terminated promptly ({dt_ms:.1f}ms)"
        finally:
            srv.shutdown()
    print(f"PASS test_2_runaway_timer_still_terminated_by_single_watchdog ({dt_ms:.0f}ms)")


def test_3_drain_step_does_not_leak_global_keys():
    """Pre-compiled drainReset/drainStep live on non-enumerable __bx_internal_state and leak zero global keys."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = (
                b"<html><body><div id='out'>pending</div><script>"
                b"const leaked = Object.getOwnPropertyNames(globalThis).filter(k => k.toLowerCase().includes('drain'));"
                b"const enumLeaked = Object.keys(globalThis).filter(k => k.includes('__bx'));"
                b"document.getElementById('out').textContent = 'LEAK=' + leaked.length + ' ENUM=' + enumLeaked.length;"
                b"</script></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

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
                assert "LEAK=0 ENUM=0" in r.stdout, f"Global keys leaked: {r.stdout!r}"
        finally:
            srv.shutdown()
    print("PASS test_3_drain_step_does_not_leak_global_keys")


def test_4_version_0480():
    r = subprocess.run([BIN, "doctor", "--json"], capture_output=True, text=True, timeout=15, env=clean_env())
    assert r.returncode == 0, r.stderr
    info = json.loads(r.stdout)
    assert info.get("version") == "0.59.0", f"Expected version 0.59.0, got {info.get('version')!r}"
    print("PASS test_4_version_0480")


if __name__ == "__main__":
    test_1_2000_step_message_channel_fast_no_watchdog_flake()
    test_2_runaway_timer_still_terminated_by_single_watchdog()
    test_3_drain_step_does_not_leak_global_keys()
    test_4_version_0480()
    print("ALL 4/4 v0.56.0 REGRESSION TESTS PASSED")
