#!/usr/bin/env python3
"""BloodX v0.55.0 proven-cause regression suite (zero BLOODX_* env vars)."""
import http.server
import json
import os
import re
import shutil
import socketserver
import subprocess
import tempfile
import threading

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def run_server(handler_cls):
    class Srv(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    srv = Srv(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


def test_1_html5_microtask_checkpoint_between_macrotasks():
    """HTML5 §8.1.7.3: microtask checkpoint + nested delay=0 task MUST run before delay=50 finalize."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"""<!doctype html><html><body><pre id="out">pending</pre><script>
const order = [];
setTimeout(() => {
  order.push('t0');
  Promise.resolve().then(() => {
    order.push('micro1');
    setTimeout(() => { order.push('t0_nested'); }, 0);
  });
}, 0);
setTimeout(() => {
  order.push('t50_finalize');
  document.getElementById('out').textContent = JSON.stringify({ order });
}, 50);
</script></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v043_t1_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        m = re.search(r"\{.*\}", r.stdout, re.S)
        assert m, r.stdout
        d = json.loads(m.group(0))
        assert d.get("order") == ["t0", "micro1", "t0_nested", "t50_finalize"], d
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_2_request_submit_bubbles_to_document_and_fires_onsubmit():
    """form.requestSubmit() must bubble submit to document/window and run form.onsubmit."""
    seen_paths = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen_paths.append(self.path)
            if self.path.startswith("/search"):
                body = f"<!doctype html><html><body><pre>DONE:{self.path}</pre></body></html>".encode()
            else:
                body = b"""<!doctype html><html><body>
<form id="f" action="/search" method="GET"><input name="q" value="rust"></form>
<script>
const f = document.getElementById('f');
f.onsubmit = function() {
  const h = document.createElement('input');
  h.type = 'hidden'; h.name = 'from_onsubmit'; h.value = '1';
  f.appendChild(h);
};
document.addEventListener('submit', function(ev) {
  const h = document.createElement('input');
  h.type = 'hidden'; h.name = 'from_doc_bubble'; h.value = '2';
  ev.target.appendChild(h);
});
setTimeout(() => f.requestSubmit(), 10);
</script></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v043_t2_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "from_onsubmit=1" in r.stdout and "from_doc_bubble=2" in r.stdout, (r.stdout, seen_paths)
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_3_no_duplicate_headers_on_script_subresource():
    """External <script src> must not emit duplicate User-Agent, Accept, Accept-Language, or Cookie."""
    hdr_counts = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/app.js":
                for k in ("user-agent", "accept", "accept-language", "accept-encoding", "cookie"):
                    hdr_counts[k] = len(self.headers.get_all(k) or [])
                body = b"document.getElementById('out').textContent = 'NO_DUP_OK';"
                ct = "application/javascript"
            else:
                body = b'<!doctype html><html><body><div id="out">wait</div><script src="/app.js"></script></body></html>'
                ct = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ct)
            if self.path == "/":
                self.send_header("Set-Cookie", "sid=abc123; Path=/")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v043_t3_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "NO_DUP_OK" in r.stdout, r.stdout
        for k, cnt in hdr_counts.items():
            assert cnt <= 1, f"duplicate header {k}: {cnt} ({hdr_counts})"
        assert hdr_counts.get("user-agent") == 1 and hdr_counts.get("cookie") == 1, hdr_counts
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_mid_network_drain_does_not_cascade_long_timers():
    """SSR-rich page with network fetches must not fire deferred 3000ms analytics timers mid-network."""
    analytics_hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api":
                body = b'{"ok":true}'
                ct = "application/json"
            elif self.path == "/late_analytics":
                analytics_hits.append(self.path)
                body = b"ok"
                ct = "text/plain"
            else:
                filler = ("Rich SSR article body content. " * 70).encode()
                body = b"<!doctype html><html><body><article>" + filler + b"""</article><script>
fetch('/api').then(() => {
  setTimeout(() => { fetch('/late_analytics'); }, 3000);
});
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
    td = tempfile.mkdtemp(prefix="bloodx_v043_t4_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert len(analytics_hits) == 0, f"deferred 3000ms analytics timer fired on SSR-rich page: {analytics_hits}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def main():
    tests = [
        test_1_html5_microtask_checkpoint_between_macrotasks,
        test_2_request_submit_bubbles_to_document_and_fires_onsubmit,
        test_3_no_duplicate_headers_on_script_subresource,
        test_4_mid_network_drain_does_not_cascade_long_timers,
    ]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"ALL {len(tests)}/{len(tests)} v0.55.0 REGRESSION TESTS PASSED")


if __name__ == "__main__":
    main()
