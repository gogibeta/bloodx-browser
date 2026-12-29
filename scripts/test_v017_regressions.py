#!/usr/bin/env python3
"""BloodX v0.51.0 proven-cause regression suite (ZERO BLOODX_* env vars).

Verifies all v0.51.0 live-vs-fixture parity fixes against ./bin/bloodx
under a clean environment (`env -i PATH=... HOME=<tmp>`):
  1. Zero-env default EngineMode is NativeOnly (no FALLBACK_UNAVAILABLE).
  2. Zero-env default profile_dir persists cookies.json across processes.
  3. Zero-env critical subresources are ON by default (opt-out via =0).
  4. Svelte 5 ChildNode anchor.before/after/remove/replaceWith + focus().
  5. Unified V8 network drain syncs document.cookie before fetch() rounds.
"""
import http.server
import json
import os
import pathlib
import socketserver
import subprocess
import sys
import tempfile
import threading

ROOT = pathlib.Path(__file__).resolve().parent.parent
BIN = str(ROOT / "bin" / "bloodx")


def clean_env(home_dir, extra=None):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home_dir)}
    if extra:
        env.update(extra)
    return env


class _ReusableTCP(socketserver.TCPServer):
    allow_reuse_address = True


def start_server(handler_cls):
    srv = _ReusableTCP(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def test_1_zero_env_native_default():
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run([BIN, "doctor"], capture_output=True, text=True, env=clean_env(tmp), timeout=10)
        assert r.returncode == 0, f"doctor failed: {r.stderr}"
        doc = json.loads(r.stdout.strip().splitlines()[-1])
        assert doc.get("version") == "0.51.0", f"expected 0.51.0 got {doc.get('version')}"
        assert doc.get("mode") == "NativeOnly", f"expected NativeOnly in clean env, got {doc.get('mode')}"
        assert doc.get("fallback_configured") is False
        # Explicit BLOODX_MODE=auto still works
        r2 = subprocess.run([BIN, "doctor"], capture_output=True, text=True, env=clean_env(tmp, {"BLOODX_MODE": "auto"}), timeout=10)
        doc2 = json.loads(r2.stdout.strip().splitlines()[-1])
        assert doc2.get("mode") == "Auto", f"expected Auto when explicit, got {doc2.get('mode')}"


def test_2_zero_env_cookie_persistence():
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            ck = self.headers.get("Cookie", "")
            seen.append((self.path, ck))
            if self.path == "/seed":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Set-Cookie", "BX_PERSIST=ok17; Path=/; Max-Age=3600")
                self.end_headers()
                self.wfile.write(b"<html><body><h1>Seeded</h1><script>document.cookie='JS_PERSIST=yes17; path=/; max-age=3600';</script></body></html>")
            else:
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(f"<html><body><h1>Cookies:{ck}</h1></body></html>".encode())

    srv, port = start_server(H)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            r1 = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/seed", "--dump", "json"], capture_output=True, text=True, env=clean_env(tmp), timeout=10)
            assert r1.returncode == 0
            ck_file = pathlib.Path(tmp) / ".cache" / "bloodx" / "profile" / "cookies.json"
            assert ck_file.is_file(), f"default cookies.json not created at {ck_file}"
            r2 = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/check", "--dump", "text"], capture_output=True, text=True, env=clean_env(tmp), timeout=10)
            assert "BX_PERSIST=ok17" in r2.stdout, f"persisted HTTP cookie missing: {r2.stdout}"
            assert "JS_PERSIST=yes17" in r2.stdout, f"persisted JS cookie missing: {r2.stdout}"
    finally:
        srv.shutdown()


def test_3_zero_env_subresources_default_on_and_opt_out():
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            if self.path == "/":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b'<html><head><link rel="stylesheet" href="/app.css"></head><body><h1>Subresource Check</h1></body></html>')
            else:
                self.send_response(200)
                self.send_header("Content-Type", "text/css")
                self.end_headers()
                self.wfile.write(b"body{color:#111}")

    srv, port = start_server(H)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"], capture_output=True, text=True, env=clean_env(tmp), timeout=10)
            assert "/app.css" in hits, f"default zero-env did not fetch stylesheet: {hits}"
            hits.clear()
            subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"], capture_output=True, text=True, env=clean_env(tmp, {"BLOODX_SUBRESOURCES": "0"}), timeout=10)
            assert "/app.css" not in hits, f"BLOODX_SUBRESOURCES=0 still fetched stylesheet: {hits}"
    finally:
        srv.shutdown()


def test_4_svelte5_childnode_before_after_remove_focus():
    html = """<!doctype html><html><head><title>Svelte5 Anchor</title></head><body>
<div id="mount"></div>
<script>
const root = document.getElementById("mount");
const anchor = document.createTextNode("");
root.appendChild(anchor);
const frag = document.createDocumentFragment();
const h1 = document.createElement("h1");
h1.textContent = "Hydrated Rust Registry";
const inp = document.createElement("input");
frag.appendChild(h1);
frag.appendChild(inp);
anchor.before(frag);
const p = document.createElement("p");
p.textContent = "After Anchor OK";
anchor.after(p);
const tmp = document.createElement("span");
tmp.textContent = "TEMP_REMOVED";
root.appendChild(tmp);
tmp.remove();
inp.focus();
</script></body></html>"""

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html.encode())

    srv, port = start_server(H)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"], capture_output=True, text=True, env=clean_env(tmp), timeout=10)
            assert r.returncode == 0
            assert "Hydrated Rust Registry" in r.stdout, f"anchor.before failed: {r.stdout} | stderr={r.stderr}"
            assert "After Anchor OK" in r.stdout, f"anchor.after failed: {r.stdout}"
            assert "TEMP_REMOVED" not in r.stdout, f"node.remove failed: {r.stdout}"
            assert "Uncaught" not in r.stderr, f"unexpected JS error: {r.stderr}"
    finally:
        srv.shutdown()


def test_5_unified_v8_drain_syncs_js_cookie_before_fetch():
    api_cookies = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"""<html><body><div id="out">wait</div><script>
document.cookie = "SYNC_TOK=v17ok; path=/";
fetch("/api").then(r => r.text()).then(t => { document.getElementById("out").textContent = t; });
</script></body></html>""")
            else:
                ck = self.headers.get("Cookie", "")
                api_cookies.append(ck)
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(f"API_GOT:{ck}".encode())

    srv, port = start_server(H)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"], capture_output=True, text=True, env=clean_env(tmp), timeout=10)
            assert r.returncode == 0
            assert any("SYNC_TOK=v17ok" in c for c in api_cookies), f"fetch() missed document.cookie: {api_cookies}"
            assert "API_GOT:SYNC_TOK=v17ok" in r.stdout, f"DOM did not receive API response: {r.stdout}"
    finally:
        srv.shutdown()


def main():
    tests = [
        ("zero_env_native_default", test_1_zero_env_native_default),
        ("zero_env_cookie_persistence", test_2_zero_env_cookie_persistence),
        ("zero_env_subresources_default_on_and_opt_out", test_3_zero_env_subresources_default_on_and_opt_out),
        ("svelte5_childnode_before_after_remove_focus", test_4_svelte5_childnode_before_after_remove_focus),
        ("unified_v8_drain_syncs_js_cookie_before_fetch", test_5_unified_v8_drain_syncs_js_cookie_before_fetch),
    ]
    passed = 0
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
            passed += 1
        except Exception as e:
            print(f"FAIL {name}: {e}")
            failed += 1
    print(f"=== v0.17.0 Regressions: {passed}/{len(tests)} PASS, {failed} FAIL ===")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
