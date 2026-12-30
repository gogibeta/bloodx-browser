#!/usr/bin/env python3
"""BloodX v0.56.0 proven-cause regression suite (zero BLOODX_* env vars).

Verifies v0.56.0 generic HTML5/Web-API fixes end-to-end against ./bin/bloodx:
  1. location.reload() executes same-URL reload with updated cookies (bounded to
     prevent infinite reload loops) + XMLHttpRequest Content-Type & addEventListener("load").
  2. Cold-RTT / slow-TTFB main document does not starve post-load JS event-loop
     and network drain budgets (js_t0 isolation parity between fresh and warm).
  3. Heavy (>512KB) dynamic script bundle execution credit + eff_cap script gate
     preserves post-bundle hydration round.
  4. Version 0.56.0 doctor check.
"""
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def run_bloodx(args, timeout=25):
    td = tempfile.mkdtemp(prefix="bx_v049_")
    try:
        env = {"PATH": "/usr/bin:/bin", "HOME": td}
        return subprocess.run([BIN] + args, env=env, capture_output=True, text=True, timeout=timeout)
    finally:
        shutil.rmtree(td, ignore_errors=True)


def start_server(handler_cls):
    class Srv(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    srv = Srv(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def test_location_reload_and_xhr_events():
    state = {"main_gets": 0, "verify_ct": "", "inf_gets": 0}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/interstitial":
                state["main_gets"] += 1
                ck = self.headers.get("Cookie", "")
                if "verified=1" in ck:
                    body = b"<!doctype html><html><head><title>Verified</title></head><body><main>RELOAD_VERIFIED_OK</main></body></html>"
                else:
                    body = b"""<!doctype html><html><head><title>Checking</title></head><body>
<iframe src=""></iframe>
<script>
const x = new XMLHttpRequest();
x.open("POST", "/_sec/verify");
x.setRequestHeader("Content-Type", "application/json");
x.addEventListener("load", () => {
  if (x.status === 200 && x.responseText === '{"ok":true}') {
    location.reload();
  }
});
x.send('{"step":1}');
</script></body></html>"""
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/infinite-reload":
                state["inf_gets"] += 1
                body = b"<!doctype html><html><body><p>LOOP_GUARD_OK</p><script>location.reload();</script></body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            if self.path == "/_sec/verify":
                n = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(n) if n > 0 else b""
                state["verify_ct"] = self.headers.get("Content-Type", "")
                body = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Set-Cookie", "verified=1; Path=/")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    try:
        r = run_bloodx(["fetch", f"http://127.0.0.1:{port}/interstitial", "--dump", "text"])
        assert r.returncode == 0, f"rc={r.returncode} err={r.stderr}"
        assert "RELOAD_VERIFIED_OK" in r.stdout, f"reload did not complete: out={r.stdout!r} state={state}"
        assert state["main_gets"] == 2, f"expected 2 GETs, got {state['main_gets']}"
        assert "application/json" in state["verify_ct"].lower(), f"XHR Content-Type lost: {state['verify_ct']!r}"

        r2 = run_bloodx(["fetch", f"http://127.0.0.1:{port}/infinite-reload", "--dump", "text"])
        assert r2.returncode == 0, f"inf reload rc={r2.returncode}"
        assert "LOOP_GUARD_OK" in r2.stdout, r2.stdout
        assert state["inf_gets"] <= 3, f"infinite reload not bounded: {state['inf_gets']} GETs"
    finally:
        srv.shutdown()
        srv.server_close()


def test_cold_ttfb_drain_isolation():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                # Simulate 1.2s cold DNS+TCP+TLS+TTFB before HTML arrives
                time.sleep(1.2)
                body = b"""<!doctype html><html><body><div id="out">pending</div><script>
setTimeout(() => {
  fetch("/api/step1").then(r => r.text()).then(t => {
    const s = document.createElement("script");
    s.src = "/dyn.js?v=" + t;
    document.body.appendChild(s);
  });
}, 1200);
</script></body></html>"""
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/api/step1":
                body = b"49"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path.startswith("/dyn.js"):
                body = b'document.getElementById("out").textContent = "COLD_RTT_PARITY_OK";'
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    try:
        r = run_bloodx(["fetch", f"http://127.0.0.1:{port}/", "--dump", "text"])
        assert r.returncode == 0, f"rc={r.returncode} err={r.stderr}"
        assert "COLD_RTT_PARITY_OK" in r.stdout, f"cold TTFB starved drain: out={r.stdout!r}"
    finally:
        srv.shutdown()
        srv.server_close()


def test_heavy_bundle_exec_credit():
    # >512KB dynamic bundle that runs JS work and then triggers a follow-up script hydration
    pad = b"//" + (b"a" * 560000) + b"\n"
    heavy_js = pad + b"""
let acc = 0;
for (let i = 0; i < 1500000; i++) acc = (acc + i) | 0;
window.__heavyAcc = acc;
const s2 = document.createElement("script");
s2.src = "/late.js";
document.body.appendChild(s2);
"""

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                body = b"""<!doctype html><html><body><div id="app">shell</div><script>
const s = document.createElement("script");
s.src = "/heavy.js";
document.body.appendChild(s);
</script></body></html>"""
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/heavy.js":
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript")
                self.send_header("Content-Length", str(len(heavy_js)))
                self.end_headers()
                self.wfile.write(heavy_js)
            elif self.path == "/late.js":
                body = b'document.getElementById("app").textContent = "HYDRATED_AFTER_HEAVY_BUNDLE";'
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    try:
        r = run_bloodx(["fetch", f"http://127.0.0.1:{port}/", "--dump", "text"])
        assert r.returncode == 0, f"rc={r.returncode} err={r.stderr}"
        assert "HYDRATED_AFTER_HEAVY_BUNDLE" in r.stdout, f"heavy bundle hydration failed: out={r.stdout!r}"
    finally:
        srv.shutdown()
        srv.server_close()


def test_version_049_doctor():
    r = run_bloodx(["doctor"])
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["ok"] is True and data["version"] == "0.61.0", data


def main():
    tests = [
        test_location_reload_and_xhr_events,
        test_cold_ttfb_drain_isolation,
        test_heavy_bundle_exec_credit,
        test_version_049_doctor,
    ]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"v0.56.0 regressions: {len(tests)}/{len(tests)} PASS")


if __name__ == "__main__":
    main()
