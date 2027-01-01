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


def test_1_raf_never_dropped_across_multi_round_imports():
    """CreepJS/YouTube pattern: >4 rAF Promises across multiple network rounds must ALL resolve."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/step/"):
                body = json.dumps({"step": self.path.split("/")[-1]}).encode()
                ct = "application/json"
            else:
                body = b"""<!doctype html><html><body><pre id="out">pending</pre><script>
(async () => {
  const nextFrame = () => new Promise(r => requestAnimationFrame(r));
  let rafs = 0;
  for (let i = 1; i <= 6; i++) {
    await fetch('/step/' + i).then(r => r.json());
    await nextFrame(); rafs++;
    await nextFrame(); rafs++;
  }
  document.getElementById('out').textContent = JSON.stringify({ done: true, rafs });
})();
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
    td = tempfile.mkdtemp(prefix="bloodx_v041_t1_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        m = re.search(r"\{.*\}", r.stdout, re.S)
        assert m, f"rAF chain hung (v0.40 regression): {r.stdout!r}"
        d = json.loads(m.group(0))
        assert d.get("done") is True and d.get("rafs") == 12, d
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_2_deferred_raf_runs_after_network_settle():
    """Excess rAF queued while network is pending must be deferred (not deleted) and run after settle."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/ping":
                body = b"ok"
                ct = "text/plain"
            else:
                body = b"""<!doctype html><html><body><pre id="out">0</pre><script>
let ran = 0;
fetch('/ping');
requestAnimationFrame(() => { ran++; });
requestAnimationFrame(() => { ran++; });
requestAnimationFrame(() => { ran++; document.getElementById('out').textContent = 'RAF_ALL_' + ran; });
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
    td = tempfile.mkdtemp(prefix="bloodx_v041_t2_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "RAF_ALL_3" in r.stdout, f"3rd rAF was dropped instead of deferred: {r.stdout!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_3_160_step_async_chain_and_400ms_timer_complete():
    """160-step setTimeout(0) chain + 400ms settle timer complete to genuine quiescence."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"""<!doctype html><html><body><pre id="out">wait</pre><script>
let n = 0;
function step() {
  n++;
  if (n < 160) setTimeout(step, 0);
  else setTimeout(() => { document.getElementById('out').textContent = 'QUIESCENT_' + n; }, 400);
}
setTimeout(step, 0);
</script></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v041_t3_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "QUIESCENT_160" in r.stdout, r.stdout
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0410():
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
        test_1_raf_never_dropped_across_multi_round_imports,
        test_2_deferred_raf_runs_after_network_settle,
        test_3_160_step_async_chain_and_400ms_timer_complete,
        test_4_version_0410,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.56.0 regressions: {len(tests)}/{len(tests)} PASS")
