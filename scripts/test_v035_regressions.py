#!/usr/bin/env python3
"""BloodX v0.50.0 proven-cause regression suite (zero BLOODX_* env vars)."""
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


def read_pss_kb(pid):
    try:
        with open(f"/proc/{pid}/smaps_rollup", "r") as f:
            for line in f:
                if line.startswith("Pss:"):
                    return int(line.split()[1])
    except Exception:
        return -1
    return -1


def test_1_malloc_trim_reclaims_pss_after_large_nav():
    # ~1.3 MB HTML page with many elements to force glibc arena expansion, followed by tiny page
    big_items = "".join(f"<p>item-{i}-" + ("x" * 200) + "</p>" for i in range(6000))
    big_html = f"<!doctype html><html><head><title>Big</title></head><body>{big_items}</body></html>".encode("utf-8")
    tiny_html = b"<!doctype html><html><head><title>Tiny</title></head><body><h1>TINY_OK</h1></body></html>"

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = big_html if self.path == "/big" else tiny_html
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v035_t1_")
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
        r_big = rpc(2, "tools/call", {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/big"}})
        pss_big = read_pss_kb(p.pid)
        r_tiny = rpc(3, "tools/call", {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/tiny"}})
        pss_tiny = read_pss_kb(p.pid)
        p.terminate()
        p.wait(timeout=3)

        assert not r_big.get("error"), r_big
        assert not r_tiny.get("error"), r_tiny
        tiny_txt = r_tiny["result"]["content"][0]["text"]
        assert "Tiny" in tiny_txt or "tiny" in tiny_txt.lower(), tiny_txt
        if pss_big > 0 and pss_tiny > 0:
            assert pss_tiny <= pss_big, f"expected PSS not to grow after big->tiny trim: big={pss_big}KB tiny={pss_tiny}KB"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_2_esm_module_chain_preserves_hydration():
    files = {
        "/": (
            "text/html; charset=utf-8",
            "<!doctype html><html><body><div id='app'>loading</div>"
            "<script type='module' src='/entry.js'></script></body></html>",
        ),
        "/entry.js": (
            "application/javascript; charset=utf-8",
            "import { step1 } from '/mod1.js'; document.getElementById('app').textContent = step1();",
        ),
        "/mod1.js": (
            "application/javascript; charset=utf-8",
            "import { leaf } from '/mod2.js'; export function step1() { return 'ESM_' + leaf(); }",
        ),
        "/mod2.js": (
            "application/javascript; charset=utf-8",
            "export function leaf() { return 'CHAIN_HYDRATED_OK'; }",
        ),
    }

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in ("/mod1.js", "/mod2.js"):
                time.sleep(0.12)
            ct, body = files.get(self.path, ("text/plain", "not found"))
            raw = body.encode("utf-8")
            self.send_response(200 if self.path in files else 404)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v035_t2_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "ESM_CHAIN_HYDRATED_OK" in r.stdout, f"ESM chain did not hydrate: {r.stdout!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_3_non_esm_slow_drain_capped():
    # 12 sequential 450ms XHR/fetch hops = 5.4s uncapped; v0.50.0 non-ESM wall cap (3100ms) stops it early.
    html = (
        "<!doctype html><html><body><h1>FAST_SSR_BODY</h1><div id='cnt'>0</div>"
        "<script>"
        "function hop(n){ if(n>=12) return; fetch('/hop?n='+n).then(()=>{"
        "  document.getElementById('cnt').textContent = String(n+1); hop(n+1);"
        "}); }"
        "hop(0);"
        "</script></body></html>"
    ).encode("utf-8")

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/hop"):
                time.sleep(0.45)
                body = b"ok"
            else:
                body = html
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except BrokenPipeError:
                pass

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v035_t3_")
    try:
        t0 = time.time()
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        elapsed_ms = int((time.time() - t0) * 1000)
        assert r.returncode == 0, r.stderr
        assert "FAST_SSR_BODY" in r.stdout, f"missing SSR body: {r.stdout!r}"
        assert elapsed_ms < 4200, f"non-ESM slow drain exceeded cap: {elapsed_ms}ms"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0350():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True, text=True, timeout=10,
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["version"] == "0.50.0", data


if __name__ == "__main__":
    tests = [
        test_1_malloc_trim_reclaims_pss_after_large_nav,
        test_2_esm_module_chain_preserves_hydration,
        test_3_non_esm_slow_drain_capped,
        test_4_version_0350,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.50.0 regressions: {len(tests)}/{len(tests)} PASS")
