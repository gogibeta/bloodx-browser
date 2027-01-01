#!/usr/bin/env python3
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import http.server
import json
import os
import shutil
import socket
import socketserver
import subprocess
import tempfile
import threading
import time

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def run_server(handler_cls):
    class Srv(socketserver.TCPServer):
        allow_reuse_address = True

    srv = Srv(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def run_html(html, extra_env=None):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v030_")
    try:
        env = {"PATH": "/usr/bin:/bin", "HOME": td}
        if extra_env:
            env.update(extra_env)
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        return r.returncode, r.stdout, r.stderr
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_1_strip_comments_style_script_from_fragment_and_innerhtml():
    html = """<!doctype html><html><body>
<div id="host"></div>
<script>
const tpl = document.createElement("template");
tpl.innerHTML = '<!--css-build:shady--><!--css_build_scope:x-app--><style>.x{color:red}</style><script>var secret=1;<' + '/script><p>Real Visible Title</p>';
const host = document.getElementById("host");
host.appendChild(document.importNode(tpl.content, true));
</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0, err
    assert "Real Visible Title" in out, f"missing visible text: {out!r}"
    assert "css-build:shady" not in out, f"HTML comment leaked into text: {out!r}"
    assert "color:red" not in out, f"<style> CSS leaked into text: {out!r}"
    assert "var secret=1" not in out, f"<script> JS leaked into text: {out!r}"


def test_2_wire_summary_exact_fields():
    html = """<!doctype html><html><body><h1>Wire Telemetry v0.30</h1></body></html>"""
    rc, out, err = run_html(html, extra_env={"BLOODX_NET_TRACE": "1"})
    assert rc == 0, err
    wire = [ln for ln in err.splitlines() if "[wire-summary]" in ln]
    assert wire, f"missing [wire-summary]: {err!r}"
    ln = wire[-1]
    for tok in ("hops=1", "js_hops=1", "reused=", "streams=[", "next_sid=", "psk=", "tickets_saved="):
        assert tok in ln, f"missing {tok!r} in {ln!r}"


def test_3_tls13_psk_session_resumption_openssl():
    if shutil.which("openssl") is None:
        return
    td = tempfile.mkdtemp(prefix="bloodx_v030_psk_")
    srv = None
    try:
        cert = os.path.join(td, "cert.pem")
        key = os.path.join(td, "key.pem")
        subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "ec",
                "-pkeyopt", "ec_paramgen_curve:prime256v1",
                "-keyout", key, "-out", cert, "-days", "1", "-nodes",
                "-subj", "/CN=127.0.0.1",
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        with open(os.path.join(td, "index.html"), "w") as f:
            f.write("<html><body><h1>PSK Resumption OK</h1></body></html>")
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        srv = subprocess.Popen(
            [
                "openssl", "s_server", "-accept", f"127.0.0.1:{port}",
                "-cert", cert, "-key", key, "-tls1_3", "-WWW", "-num_tickets", "2",
            ],
            cwd=td, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        time.sleep(0.4)
        prof = os.path.join(td, "home")
        os.makedirs(prof, exist_ok=True)
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": prof,
            "BLOODX_NET_TRACE": "1",
            "BLOODX_TLS_INSECURE_LOCALHOST": "1",
        }
        r1 = subprocess.run(
            [BIN, "fetch", f"https://127.0.0.1:{port}/index.html", "--text"],
            env=env, capture_output=True, text=True, timeout=15,
        )
        assert r1.returncode == 0, r1.stderr
        assert "PSK Resumption OK" in r1.stdout, r1.stdout
        w1 = [ln for ln in r1.stderr.splitlines() if "[wire-summary]" in ln]
        assert w1 and "psk=none" in w1[-1] and "tickets_saved=0" not in w1[-1], f"run1 wire: {w1}"
        tkt_file = os.path.join(prof, ".cache", "bloodx", "profile", "tls_tickets.tsv")
        assert os.path.exists(tkt_file) and os.path.getsize(tkt_file) > 50, "tls_tickets.tsv not saved"

        r2 = subprocess.run(
            [BIN, "fetch", f"https://127.0.0.1:{port}/index.html", "--text"],
            env=env, capture_output=True, text=True, timeout=15,
        )
        assert r2.returncode == 0, r2.stderr
        assert "PSK Resumption OK" in r2.stdout, r2.stdout
        w2 = [ln for ln in r2.stderr.splitlines() if "[wire-summary]" in ln]
        assert w2 and "psk=resumed" in w2[-1], f"run2 did not resume PSK: {w2}"
    finally:
        if srv is not None:
            srv.terminate()
            try:
                srv.communicate(timeout=3)
            except Exception:
                srv.kill()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0300():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["version"] == _V, data


if __name__ == "__main__":
    tests = [
        test_1_strip_comments_style_script_from_fragment_and_innerhtml,
        test_2_wire_summary_exact_fields,
        test_3_tls13_psk_session_resumption_openssl,
        test_4_version_0300,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.56.0 regressions: {len(tests)}/{len(tests)} PASS")
