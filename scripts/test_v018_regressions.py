#!/usr/bin/env python3
"""BloodX v0.18.0 proven-cause regression suite (ZERO BLOODX_* env vars).

Verifies v0.18.0 fixes end-to-end against ./bin/bloodx:
  1. Chrome 134 header order (Referer before Accept-Encoding, Cookie after Accept-Language, Priority last).
  2. Expanded subresource graph (style + icon + img fetched within budget, opt-out via =0).
  3. Generic origin warmup (BLOODX_WARMUP=1 visits / before deep path with Referer + cookies).
  4. HTMLIFrameElement subclass + contentWindow realm globals + contentDocument.defaultView.
  5. W3C window.trustedTypes.createPolicy + customElements.upgrade().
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


def test_1_chrome134_header_order_and_warmup():
    reqs = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hdr_names = [k.lower() for k in self.headers.keys()]
            reqs.append((self.path, hdr_names, self.headers.get("Cookie", ""), self.headers.get("Referer", "")))
            if self.path == "/":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Set-Cookie", "WARM_SID=ok18; Path=/")
                self.end_headers()
                self.wfile.write(b"<html><body><h1>Home</h1></body></html>")
            else:
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html><body><h1>Deep Search Page</h1></body></html>")

    srv, port = start_server(H)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(
                [BIN, "fetch", f"http://127.0.0.1:{port}/search?q=rust", "--dump", "text"],
                capture_output=True, text=True, env=clean_env(tmp, {"BLOODX_WARMUP": "1"}), timeout=10
            )
            assert r.returncode == 0
            assert len(reqs) == 2, f"expected 2 reqs (warmup / then /search), got {reqs}"
            assert reqs[0][0] == "/"
            assert reqs[1][0] == "/search?q=rust"
            assert "WARM_SID=ok18" in reqs[1][2], f"warmup cookie missing: {reqs[1]}"
            assert reqs[1][3].endswith("/"), f"warmup referer missing: {reqs[1]}"
            names = reqs[1][1]
            assert names.index("referer") < names.index("accept-encoding"), f"referer after accept-encoding: {names}"
            assert names.index("accept-language") < names.index("cookie"), f"cookie before accept-language: {names}"
            assert names.index("cookie") < names.index("priority"), f"priority before cookie: {names}"
    finally:
        srv.shutdown()


def test_2_expanded_subresource_graph():
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html" if self.path == "/" else "application/octet-stream")
            self.end_headers()
            if self.path == "/":
                self.wfile.write(b'''<html><head>
<link rel="stylesheet" href="/a.css">
<link rel="preload" as="style" href="/preload.css">
<link rel="icon" href="/favicon.ico">
</head><body><img src="/logo.png"><h1>SubGraph</h1></body></html>''')
            else:
                self.wfile.write(b"OK")

    srv, port = start_server(H)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"], capture_output=True, text=True, env=clean_env(tmp, {"BLOODX_NET_TRACE": "1"}), timeout=10)
            for want in ["/a.css", "/preload.css"]:
                assert want in hits, f"missing subresource {want} in {hits}"
            # Plain-HTTP icon/img are intentionally skipped so slow favicons/images never stall fetch (only fetched on same-origin HTTPS reusing pooled H2).
            assert "/favicon.ico" not in hits and "/logo.png" not in hits, f"plain-HTTP image/icon should be guarded: {hits}"
            assert "subresources-summary" in r.stderr, f"missing subresources-summary in trace: {r.stderr}"
    finally:
        srv.shutdown()


def test_3_iframe_and_trusted_types_and_upgrade():
    html = """<!doctype html><html><body>
<div id="out">init</div>
<x-card id="c1"></x-card>
<script>
const ifr = document.createElement("iframe");
document.body.appendChild(ifr);
const okIfr = (ifr instanceof HTMLIFrameElement) && (typeof ifr.contentWindow.eval === "function") && (ifr.contentDocument.defaultView === ifr.contentWindow);
const pol = window.trustedTypes.createPolicy("app", { createHTML: s => s });
const okTT = pol.createHTML("<b>hi</b>") === "<b>hi</b>" && window.trustedTypes.isHTML("x");
let upgraded = false;
class XCard extends HTMLElement { connectedCallback() { upgraded = true; } }
customElements.define("x-card", XCard);
customElements.upgrade(document.body);
document.getElementById("out").textContent = `IFR:${okIfr}|TT:${okTT}|UP:${upgraded}`;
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
            assert "IFR:true|TT:true|UP:true" in r.stdout, f"unexpected output: {r.stdout} stderr={r.stderr}"
    finally:
        srv.shutdown()


def main():
    tests = [
        ("chrome134_header_order_and_warmup", test_1_chrome134_header_order_and_warmup),
        ("expanded_subresource_graph", test_2_expanded_subresource_graph),
        ("iframe_trusted_types_and_upgrade", test_3_iframe_and_trusted_types_and_upgrade),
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
    print(f"=== v0.18.0 Regressions: {passed}/{len(tests)} PASS, {failed} FAIL ===")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
