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

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def run_server(handler_cls):
    class Srv(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    srv = Srv(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


def test_1_no_double_fire_window_onload_script_onload_and_message_channel():
    """window.onload, dynamic <script>.onload, and MessageChannel.onmessage must each fire ONCE."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/dyn.js":
                body = b"window.__dynRan = (window.__dynRan || 0) + 1;"
                ct = "application/javascript"
            else:
                body = b"""<!doctype html><html><body><pre id="out">pending</pre><script>
const counts = { winLoad: 0, scriptLoad: 0, mcMsg: 0 };
window.onload = function() { counts.winLoad++; };
const mc = new MessageChannel();
mc.port2.onmessage = function() { counts.mcMsg++; };
mc.port1.postMessage("ping");
const s = document.createElement("script");
s.src = "/dyn.js";
s.onload = function() {
  counts.scriptLoad++;
  setTimeout(() => {
    document.getElementById("out").textContent = JSON.stringify(counts);
  }, 20);
};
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
    td = tempfile.mkdtemp(prefix="bloodx_v044_t1_")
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
        assert d == {"winLoad": 1, "scriptLoad": 1, "mcMsg": 1}, f"double-fire detected: {d}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_2_900_step_message_channel_vm_loop_completes_without_512_truncation():
    """900-step MessageChannel async VM loop (v0.43 512-round truncation mode) must complete all 900 steps."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"""<!doctype html><html><body><pre id="out">pending</pre><script>
const mc = new MessageChannel();
let steps = 0;
let buf = "";
mc.port2.onmessage = function() {
  steps++;
  buf += "ab";
  if (steps < 900) {
    mc.port1.postMessage(steps);
  } else {
    document.getElementById("out").textContent = JSON.stringify({ steps, len: buf.length });
  }
};
mc.port1.postMessage(0);
</script></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v044_t2_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        m = re.search(r"\{.*\}", r.stdout, re.S)
        assert m, f"900-step MessageChannel VM truncated: {r.stdout!r}"
        d = json.loads(m.group(0))
        assert d == {"steps": 900, "len": 1800}, d
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_3_due_time_timer_ordering_respects_absolute_deadline():
    """Timer scheduled at t=0 with delay=15 (due=15) must run before timer scheduled at t=25 with delay=10 (due=35)."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"""<!doctype html><html><body><pre id="out">pending</pre><script>
const order = [];
setTimeout(() => {
  order.push("early_due_15");
  if (order.length === 2) document.getElementById("out").textContent = JSON.stringify({ order });
}, 15);
const t0 = performance.now();
while (performance.now() - t0 < 25) {}
setTimeout(() => {
  order.push("late_due_35");
  if (order.length === 2) document.getElementById("out").textContent = JSON.stringify({ order });
}, 10);
</script></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v044_t3_")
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
        assert d.get("order") == ["early_due_15", "late_due_35"], d
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0440():
    r = subprocess.run([BIN, "version"], capture_output=True, text=True, timeout=10)
    assert r.returncode == 0 and _V in r.stdout, (r.returncode, r.stdout)


def main():
    tests = [
        test_1_no_double_fire_window_onload_script_onload_and_message_channel,
        test_2_900_step_message_channel_vm_loop_completes_without_512_truncation,
        test_3_due_time_timer_ordering_respects_absolute_deadline,
        test_4_version_0440,
    ]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"ALL {len(tests)}/{len(tests)} v0.56.0 REGRESSION TESTS PASSED")


if __name__ == "__main__":
    main()
