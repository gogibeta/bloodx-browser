#!/usr/bin/env python3
"""BloodX v0.51.0 proven-cause regression suite (zero BLOODX_* env vars).

Verifies v0.51.0 generic network/drain/session semantics end-to-end against ./bin/bloodx:
  1. Repeat-session multi-hop navigation preserves and replays accrued trust cookies
     (e.g. AEC/NID + JS-written token cookie) across sequential queries in one session.
  2. SSR-rich pages (>=1500 chars) bound trailing analytics/telemetry drain to 900ms
     anchored to hop_t0 without losing SSR content.
  3. TCP connect failure on refused port fails fast without hanging (2-attempt
     multi-A connect retry remains cleanly bounded).
  4. Version 0.51.0 doctor check.
"""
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


def run_bloodx(args, timeout=25):
    td = tempfile.mkdtemp(prefix="bx_v050_")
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


def test_repeat_session_trust_cookie_accrual():
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            ck = self.headers.get("Cookie", "")
            seen.append((self.path, ck))
            if self.path == "/search?q=first":
                body = b"""<!doctype html><html><head><title>Challenge</title></head><body><script>
document.cookie = "TOK=full_token_value; path=/";
location.replace("/search?q=first&hop=2");
</script></body></html>"""
                self.send_response(200)
                self.send_header("Set-Cookie", "AEC=trust_v1; Path=/; Max-Age=3600")
            elif self.path == "/search?q=first&hop=2":
                assert "TOK=full_token_value" in ck and "AEC=trust_v1" in ck, f"missing cookies on hop2: {ck!r}"
                body = b"<!doctype html><html><head><title>SERP1</title></head><body><main>SERP_ONE_OK</main></body></html>"
                self.send_response(200)
            elif self.path == "/search?q=second":
                if "AEC=trust_v1" in ck:
                    body = b"<!doctype html><html><head><title>SERP2</title></head><body><main>REPEAT_TRUST_OK</main></body></html>"
                else:
                    body = b"<!doctype html><html><head><title>Sorry</title></head><body><main>SORRY_NO_TRUST</main></body></html>"
                self.send_response(200)
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    td = tempfile.mkdtemp(prefix="bx_v050_rep_")
    try:
        p = subprocess.Popen(
            [BIN, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env={"PATH": "/usr/bin:/bin", "HOME": td}, text=True,
        )
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/search?q=first"}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/search?q=second"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "text", "arguments": {}}},
        ]
        out, err = p.communicate("\n".join(json.dumps(m) for m in msgs) + "\n", timeout=20)
        assert p.returncode == 0, err
        assert "REPEAT_TRUST_OK" in out, f"repeat trust cookie not replayed: seen={seen} out={out[-400:]!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_ssr_rich_drain_bounded():
    filler = "Server rendered article content paragraph for SSR rich threshold verification. " * 28

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                body = (
                    "<!doctype html><html><body><article>SSR_RICH_MARKER "
                    + filler
                    + "</article><script>"
                    "fetch('/slow/1').then(()=>fetch('/slow/2')).then(()=>fetch('/slow/3')).then(()=>fetch('/slow/4'));"
                    "</script></body></html>"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path.startswith("/slow/"):
                time.sleep(0.55)
                body = b"ok"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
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
        t0 = time.monotonic()
        r = run_bloodx(["fetch", f"http://127.0.0.1:{port}/", "--dump", "text"])
        dt_ms = (time.monotonic() - t0) * 1000
        assert r.returncode == 0, r.stderr
        assert "SSR_RICH_MARKER" in r.stdout, r.stdout[:200]
        assert dt_ms < 2200, f"SSR-rich trailing drain was not bounded: {dt_ms:.0f}ms"
    finally:
        srv.shutdown()
        srv.server_close()


def test_connect_refused_fast_fail():
    t0 = time.monotonic()
    r = run_bloodx(["fetch", "https://127.0.0.1:1/", "--dump", "json"])
    dt_ms = (time.monotonic() - t0) * 1000
    combined = r.stdout + r.stderr
    assert r.returncode != 0 or "CHROME_TLS_CONNECT" in combined or '"ok":false' in combined or r.stdout.strip() == "", combined[:200]
    assert dt_ms < 2500, f"refused connect took too long: {dt_ms:.0f}ms"


def test_version_050_doctor():
    r = run_bloodx(["doctor"])
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["ok"] is True and data["version"] == "0.51.0", data


def main():
    tests = [
        test_repeat_session_trust_cookie_accrual,
        test_ssr_rich_drain_bounded,
        test_connect_refused_fast_fail,
        test_version_050_doctor,
    ]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"v0.51.0 regressions: {len(tests)}/{len(tests)} PASS")


if __name__ == "__main__":
    main()
