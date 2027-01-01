#!/usr/bin/env python3
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import http.server
import json
import os
import re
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
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


def test_1_pending_network_defers_delayed_deadline_timer():
    """Delayed deadline timers (>16ms) must not fire before pending <script src> completes."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/probe.js":
                time.sleep(0.03)
                body = b"clearTimeout(window.__deadlineId); document.getElementById('out').textContent = 'FULL_PROBE_OK';"
                ct = "application/javascript"
            else:
                body = b"""<!doctype html><html><body><div id="out">init</div><script>
window.__deadlineId = setTimeout(function() {
  document.getElementById('out').textContent = 'TRUNCATED_FALLBACK';
}, 250);
var s = document.createElement('script');
s.src = '/probe.js';
document.head.appendChild(s);
</script></body></html>"""
                ct = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v040_t1_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "FULL_PROBE_OK" in r.stdout, f"deadline timer fired before script: {r.stdout!r}"
        assert "TRUNCATED_FALLBACK" not in r.stdout, r.stdout
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_2_script_src_assigned_after_append_executes():
    """HTML5 prepare-a-script: assigning .src after appendChild must fetch and run the script."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/late.js":
                body = b"document.getElementById('out').textContent = 'LATE_SRC_OK';"
                ct = "application/javascript"
            else:
                body = b"""<!doctype html><html><body><div id="out">wait</div><script>
var s = document.createElement('script');
document.head.appendChild(s);
s.src = '/late.js';
</script></body></html>"""
                ct = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v040_t2_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "LATE_SRC_OK" in r.stdout, r.stdout
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_3_raf_bounded_and_no_error_page_referer_carryover():
    """Infinite rAF + 5s poll settles in <=4 frames; 429 error page does not leak Referer to next goto."""
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Referer", ""), self.headers.get("Sec-Fetch-Site", "")))
            if self.path == "/err429":
                body = b"<html><body>Too Many Requests</body></html>"
                self.send_response(429)
            elif self.path == "/after":
                body = b"""<!doctype html><html><body><pre id="out"></pre><script>
let frames = 0, longRan = 0;
function loop() { frames++; document.getElementById('out').textContent = JSON.stringify({frames, longRan}); requestAnimationFrame(loop); }
requestAnimationFrame(loop);
setTimeout(() => { longRan++; document.getElementById('out').textContent = JSON.stringify({frames, longRan}); }, 5000);
</script></body></html>"""
                self.send_response(200)
            else:
                body = b"<html><body>ok</body></html>"
                self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v040_t3_")
    try:
        p = subprocess.Popen(
            [BIN, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env={"PATH": "/usr/bin:/bin", "HOME": td}, text=True,
        )
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/err429"}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/after"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "text", "arguments": {}}},
        ]
        out, err = p.communicate("\n".join(json.dumps(m) for m in msgs) + "\n", timeout=15)
        assert p.returncode == 0, err
        assert len(seen) >= 2 and seen[1][0] == "/after", seen
        assert seen[1][1] == "", f"429 error page leaked Referer: {seen[1]}"
        assert seen[1][2] == "none", f"429 error page leaked Sec-Fetch-Site: {seen[1]}"
        last_line = [ln for ln in out.splitlines() if '"id":4' in ln][-1]
        txt = json.loads(last_line)["result"]["content"][0]["text"]
        m = re.search(r"\{.*\}", txt, re.S)
        assert m, txt
        d = json.loads(m.group(0))
        assert 1 <= d["frames"] <= 4, f"rAF spun unbounded: {d}"
        assert d["longRan"] == 0, f"5000ms timer should not fire synchronously: {d}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0400():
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
        test_1_pending_network_defers_delayed_deadline_timer,
        test_2_script_src_assigned_after_append_executes,
        test_3_raf_bounded_and_no_error_page_referer_carryover,
        test_4_version_0400,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.56.0 regressions: {len(tests)}/{len(tests)} PASS")
