#!/usr/bin/env python3
"""BloodX v0.56.0 proven-cause regression suite (zero BLOODX_* env vars except diag test).

Verifies v0.56.0 generic HTML5/Web-API fixes end-to-end against ./bin/bloodx:
  1. HTML5 document.readyState lifecycle: 'loading' during inline script parse ->
     'interactive' + readystatechange -> DOMContentLoaded -> 'complete' + readystatechange -> load.
  2. XMLHttpRequest single-fire semantics: onreadystatechange, onload, and
     addEventListener('load') each fire exactly once (no double-fire).
  3. Redacted [diag-sgss] token-length/gen-time telemetry logs length/timing without
     ever printing the SG_SS cookie value.
  4. Version 0.56.0 doctor check.
"""
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def run_bloodx(args, extra_env=None, timeout=25):
    td = tempfile.mkdtemp(prefix="bx_v051_")
    try:
        env = {"PATH": "/usr/bin:/bin", "HOME": td}
        if extra_env:
            env.update(extra_env)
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


def test_html5_readystate_lifecycle_order():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"""<!doctype html><html><body><pre id="out"></pre><script>
const seq = ["inline:" + document.readyState];
document.addEventListener("readystatechange", () => seq.push("rc:" + document.readyState));
document.addEventListener("DOMContentLoaded", () => seq.push("dcl:" + document.readyState));
window.addEventListener("load", () => {
  seq.push("load:" + document.readyState);
  document.getElementById("out").textContent = JSON.stringify(seq);
});
</script></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    try:
        r = run_bloodx(["fetch", f"http://127.0.0.1:{port}/", "--dump", "text"])
        assert r.returncode == 0, r.stderr
        expected = '["inline:loading","rc:interactive","dcl:interactive","rc:complete","load:complete"]'
        assert expected in r.stdout, f"unexpected readyState sequence: {r.stdout!r}"
    finally:
        srv.shutdown()
        srv.server_close()


def test_xhr_no_double_fire():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                body = b"""<!doctype html><html><body><pre id="out">wait</pre><script>
let rsc = 0, ol = 0, al = 0, le = 0;
const x = new XMLHttpRequest();
x.open("GET", "/data");
x.onreadystatechange = () => { if (x.readyState === 4) rsc++; };
x.onload = () => { ol++; };
x.addEventListener("load", () => { al++; });
x.addEventListener("loadend", () => {
  le++;
  document.getElementById("out").textContent = JSON.stringify({rsc, ol, al, le, txt: x.responseText});
});
x.send();
</script></body></html>"""
                ct = "text/html"
            elif self.path == "/data":
                body = b"hello"
                ct = "text/plain"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    try:
        r = run_bloodx(["fetch", f"http://127.0.0.1:{port}/", "--dump", "text"])
        assert r.returncode == 0, r.stderr
        assert '{"rsc":1,"ol":1,"al":1,"le":1,"txt":"hello"}' in r.stdout, f"XHR fired wrong count: {r.stdout!r}"
    finally:
        srv.shutdown()
        srv.server_close()


def test_diag_sgss_redacted_token_length():
    secret_val = "SECRET_TOKEN_" + ("x" * 1435)

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/hop1":
                body = (
                    '<!doctype html><html><body><script>'
                    f'document.cookie="SG_SS={secret_val}; path=/";'
                    'location.replace("/hop2");'
                    '</script></body></html>'
                ).encode("utf-8")
            elif self.path == "/hop2":
                body = b"<!doctype html><html><body><main>HOP2_OK</main></body></html>"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    try:
        r = run_bloodx(["fetch", f"http://127.0.0.1:{port}/hop1", "--dump", "text"], extra_env={"BLOODX_NET_TRACE": "1"})
        assert r.returncode == 0, r.stderr
        assert "HOP2_OK" in r.stdout, r.stdout
        assert f"sg_ss_len={len(secret_val)}" in r.stderr, r.stderr
        assert "SECRET_TOKEN_" not in r.stderr and "SECRET_TOKEN_" not in r.stdout, "SG_SS value leaked!"
    finally:
        srv.shutdown()
        srv.server_close()


def test_version_051_doctor():
    r = run_bloodx(["doctor"])
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["ok"] is True and data["version"] == "0.65.0", data


def main():
    tests = [
        test_html5_readystate_lifecycle_order,
        test_xhr_no_double_fire,
        test_diag_sgss_redacted_token_length,
        test_version_051_doctor,
    ]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"v0.56.0 regressions: {len(tests)}/{len(tests)} PASS")


if __name__ == "__main__":
    main()
