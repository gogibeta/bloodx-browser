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


def test_1_promise_race_3000ms_and_4000ms_fallback_settles():
    """Exact live CreepJS failure mode: Promise.all over Promise.race([pending, setTimeout(3000/4000)])."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"""<!doctype html><html><body><pre id="out">Computing...</pre><script>
(async () => {
  const order = [];
  const p1 = Promise.race([
    new Promise(() => {}),
    new Promise(r => setTimeout(() => { order.push(3000); r('fb3000'); }, 3000)),
  ]);
  const p2 = Promise.race([
    new Promise(() => {}),
    new Promise(r => setTimeout(() => { order.push(4000); r('fb4000'); }, 4000)),
  ]);
  const res = await Promise.all([p1, p2]);
  document.getElementById('out').textContent = JSON.stringify({ settled: true, res, order });
})();
</script></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v042_t1_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        m = re.search(r"\{.*\}", r.stdout, re.S)
        assert m, f"Promise.race 3000/4000ms fallback hung: {r.stdout!r}"
        d = json.loads(m.group(0))
        assert d.get("settled") is True, d
        assert d.get("res") == ["fb3000", "fb4000"], d
        assert d.get("order") == [3000, 4000], d
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_2_long_timer_self_reschedule_bounded():
    """Repeating no-op 3000ms polling loop must stop cleanly without spinning."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"""<!doctype html><html><body><pre id="out">init</pre><script>
let ticks = 0;
function poll() {
  ticks++;
  setTimeout(poll, 3000);
}
setTimeout(poll, 3000);
setTimeout(() => { document.getElementById('out').textContent = 'READY_' + ticks; }, 50);
</script></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v042_t2_")
    try:
        t0 = time.monotonic()
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        dt = time.monotonic() - t0
        assert r.returncode == 0, r.stderr
        assert "READY_" in r.stdout, r.stdout
        assert dt < 5.0, f"repeating long timer spun: {dt:.2f}s"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_3_script_subresource_headers_include_sec_fetch_and_accept_language():
    """External <script src> fetches must send standard Sec-Fetch-* and Accept-Language headers."""
    seen = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/app.js":
                seen["dest"] = self.headers.get("Sec-Fetch-Dest", "")
                seen["mode"] = self.headers.get("Sec-Fetch-Mode", "")
                seen["site"] = self.headers.get("Sec-Fetch-Site", "")
                seen["lang"] = self.headers.get("Accept-Language", "")
                body = b"document.getElementById('out').textContent = 'SCRIPT_OK';"
                ct = "application/javascript"
            else:
                body = b'<!doctype html><html><body><div id="out">wait</div><script src="/app.js"></script></body></html>'
                ct = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v042_t3_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "SCRIPT_OK" in r.stdout, r.stdout
        assert seen.get("dest") == "script", seen
        assert seen.get("mode") == "no-cors", seen
        assert seen.get("site") == "same-origin", seen
        assert seen.get("lang"), seen
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0420():
    r = subprocess.run([BIN, "version"], capture_output=True, text=True, timeout=10)
    assert r.returncode == 0 and _V in r.stdout, (r.returncode, r.stdout)


def main():
    tests = [
        test_1_promise_race_3000ms_and_4000ms_fallback_settles,
        test_2_long_timer_self_reschedule_bounded,
        test_3_script_subresource_headers_include_sec_fetch_and_accept_language,
        test_4_version_0420,
    ]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"ALL {len(tests)}/{len(tests)} v0.56.0 REGRESSION TESTS PASSED")


if __name__ == "__main__":
    main()
