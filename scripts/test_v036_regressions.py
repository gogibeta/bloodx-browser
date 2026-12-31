#!/usr/bin/env python3
"""BloodX v0.56.0 proven-cause regression suite (zero BLOODX_* env vars)."""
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


def test_1_classic_script_active_chain_completes():
    # Classic (non-ESM, module_reqs=0) multi-hop critical fetch chain >= 8 requests across >= 3 rounds
    html = (
        "<!doctype html><html><body><div id='out'>loading</div>"
        "<script>"
        "function step(n){"
        "  if(n>=10){ document.getElementById('out').textContent='CLASSIC_CHAIN_OK_'+n; return; }"
        "  fetch('/c?n='+n).then(()=>step(n+1));"
        "}"
        "step(0);"
        "</script></body></html>"
    ).encode("utf-8")

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/c?"):
                time.sleep(0.06)
                body = b"ok"
            else:
                body = html
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v036_t1_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "CLASSIC_CHAIN_OK_10" in r.stdout, f"classic chain cut early: {r.stdout!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_2_ssr_rich_preserves_content_and_exits_under_cap():
    body_text = " ".join(f"section_{i}_content_block" for i in range(180))
    html = (
        f"<!doctype html><html><body><h1>SSR_RICH_OK</h1><p>{body_text}</p>"
        "<script>fetch('/beacon').catch(()=>{});</script></body></html>"
    ).encode("utf-8")

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/beacon":
                time.sleep(0.05)
                body = b"ok"
            else:
                body = html
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v036_t2_")
    try:
        t0 = time.time()
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        elapsed_ms = int((time.time() - t0) * 1000)
        assert r.returncode == 0, r.stderr
        assert "SSR_RICH_OK" in r.stdout, r.stdout
        assert elapsed_ms < 3000, f"ssr_rich exceeded cap: {elapsed_ms}ms"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_3_drain_exit_trace_includes_module_field():
    html = b"<!doctype html><html><body><h1>TRACE_OK</h1><script>fetch('/ping');</script></body></html>"

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"pong" if self.path == "/ping" else html
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v036_t3_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td, "BLOODX_JS_TRACE": "1"},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "drain-exit " in r.stderr and "module=" in r.stderr, f"missing module= in trace: {r.stderr!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0360():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True, text=True, timeout=10,
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["version"] == "0.65.0", data


if __name__ == "__main__":
    tests = [
        test_1_classic_script_active_chain_completes,
        test_2_ssr_rich_preserves_content_and_exits_under_cap,
        test_3_drain_exit_trace_includes_module_field,
        test_4_version_0360,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.56.0 regressions: {len(tests)}/{len(tests)} PASS")
