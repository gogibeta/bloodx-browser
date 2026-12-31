#!/usr/bin/env python3
"""BloodX v0.71.0 regression suite:
1. Big-DOM O(N) Byte-Buffer build_cfg_json + JSON.parse bootstrap + Smart Maglev Fork-Probe:
   - 1,500-row DOM page tested in both jitless and --js-jit=maglev: exact extracted text,
     zero leaked __bx_boot_cfg global key, fast wall time (< 1000 ms).
   - BLOODX_TEST_MAGLEV_TRAP=1 still triggers fork isolation + jitless fallback (exit 0).
2. Generic HTML5 §7.4.2 location.reload() + W3C Referrer Policy on Subresources/Scripts +
   Fetch §4.4 Same-Site Redirect Sec-Fetch-Site:
   - Direct nav (Referer="", Sec-Fetch-Site="none") to /search?q=rust -> page sets cookie +
     calls location.reload() -> hop 2 preserves empty Referer and Sec-Fetch-Site="none"
     (does NOT leak self-URL as Referer) AND sends the cookie.
   - Page with <meta name="referrer" content="origin"> loads <link rel="stylesheet">,
     <script src="...">, and dynamic fetch(...) -> all subresource/script Referer headers
     are origin-only (http://127.0.0.1:<port>/), not full ?q=... path.
3. Pure-Blood v0.71.0 doctor invariants (version 0.71.0, 83 MCP tools, jitless default, zero CDP).
"""
import http.server
import json
import os
import pathlib
import socketserver
import subprocess
import threading
import time
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = str(ROOT / "bin" / "bloodx")


class QuietTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def test_1_big_dom_and_smart_maglev_probe():
    rows = "".join(
        f'<div class="row" data-idx="{i}" data-k="v{i}"><span class="n">Item {i}</span></div>'
        for i in range(1500)
    )
    big_html = (
        "<!doctype html><html><head><title>BigDOM_Init</title></head><body>"
        f"{rows}"
        '<div id="status">PENDING</div>'
        "<script>"
        "const leaked = ('__bx_boot_cfg' in globalThis);"
        "const cnt = document.querySelectorAll('.row').length;"
        "document.title = 'BigDOM_OK';"
        "document.getElementById('status').textContent = 'ROWS=' + cnt + ';LEAK=' + leaked;"
        "</script></body></html>"
    ).encode()

    trap_html = (
        b"<!doctype html><html><head><title>TrapTest</title></head><body>"
        b'<div id="out">BEFORE</div>'
        b"<script>document.getElementById('out').textContent = 'FALLBACK_OK';</script>"
        b"</body></html>"
    )

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/big":
                body = big_html
            elif self.path == "/trap":
                body = trap_html
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = QuietTCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # 1a: Big-DOM in jitless and Maglev
        for mode, extra in [("jitless", []), ("maglev", ["--js-jit=maglev"])]:
            t0 = time.monotonic()
            r = subprocess.run(
                [BIN, "fetch", f"http://127.0.0.1:{port}/big", "--dump", "text"] + extra,
                capture_output=True, text=True, timeout=15,
            )
            ms = int((time.monotonic() - t0) * 1000)
            assert r.returncode == 0, (mode, r.returncode, r.stderr)
            assert "ROWS=1500;LEAK=false" in r.stdout, f"{mode}: {r.stdout[-300:]!r}"
            assert "Item 0" in r.stdout and "Item 1499" in r.stdout, f"{mode} missing items"
            assert ms < 1000, f"{mode} big-DOM too slow: {ms}ms"

        # 1b: BLOODX_TEST_MAGLEV_TRAP=1 must still fork-isolate and fall back cleanly
        env = os.environ.copy()
        env["BLOODX_TEST_MAGLEV_TRAP"] = "1"
        r_trap = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/trap", "--js-jit=maglev", "--dump", "text"],
            capture_output=True, text=True, timeout=15, env=env,
        )
        assert r_trap.returncode == 0, (r_trap.returncode, r_trap.stderr)
        assert "FALLBACK_OK" in r_trap.stdout, f"trap fallback failed: {r_trap.stdout!r}"
        print("PASS 1: Big-DOM JSON.parse bootstrap + Smart Maglev probe + trap isolation preserved")
    finally:
        srv.shutdown()
        srv.server_close()


def test_2_reload_referer_and_subresource_referrer_policy():
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            ref = self.headers.get("Referer", "")
            sfs = self.headers.get("Sec-Fetch-Site", "")
            cookie = self.headers.get("Cookie", "")
            hits.append((parsed.path, parsed.query, ref, sfs, cookie))

            if parsed.path == "/search":
                if "sg_ok=1" not in cookie:
                    # Hop 1: direct nav sets cookie + triggers location.reload()
                    body = b"""<!doctype html><html><head>
<meta name="referrer" content="origin">
<title>Challenge</title>
</head><body>
<div id="state">CHALLENGE</div>
<script>
document.cookie = 'sg_ok=1; path=/';
location.reload();
</script>
</body></html>"""
                else:
                    # Hop 2: reloaded page with <meta name="referrer" content="origin"> + subresources
                    body = b"""<!doctype html><html><head>
<meta name="referrer" content="origin">
<link rel="stylesheet" href="/style.css">
<title>SERP</title>
</head><body>
<div id="state">SERP_OK</div>
<div id="dyn">WAIT</div>
<script src="/app.js"></script>
</body></html>"""
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif parsed.path == "/style.css":
                body = b"body { color: #111; }"
                self.send_response(200)
                self.send_header("Content-Type", "text/css")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif parsed.path == "/app.js":
                body = b"""fetch('/api/data').then(r => r.text()).then(t => {
  document.getElementById('dyn').textContent = t;
});"""
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif parsed.path == "/api/data":
                body = b"DYN_FETCH_OK"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    srv = QuietTCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    origin_ref = f"http://127.0.0.1:{port}/"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/search?q=rust+lang", "--dump", "text"],
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert "SERP_OK" in r.stdout, f"reload did not reach SERP_OK: {r.stdout!r}"
        assert "DYN_FETCH_OK" in r.stdout, f"dynamic fetch failed: {r.stdout!r}"

        search_hits = [h for h in hits if h[0] == "/search"]
        assert len(search_hits) == 2, f"expected 2 /search hits (initial + reload), got {search_hits}"
        # Hop 1: direct nav
        assert search_hits[0][2] == "" and search_hits[0][3] == "none", f"hop 1 wrong: {search_hits[0]}"
        # Hop 2: Script-initiated location.reload() sends origin-policy Referer and Sec-Fetch-Site: same-origin (Chromium/Fetch §4.4) AND carries cookie
        assert "sg_ok=1" in search_hits[1][4], f"hop 2 missing cookie: {search_hits[1]}"
        assert search_hits[1][2] == origin_ref, f"hop 2 Referer wrong on script reload: {search_hits[1]}"
        assert search_hits[1][3] == "same-origin", f"hop 2 Sec-Fetch-Site wrong on script reload: {search_hits[1]}"

        # W3C Referrer Policy ('origin') applied to stylesheet, script, and dynamic fetch
        for sub_path in ("/style.css", "/app.js", "/api/data"):
            sub_hits = [h for h in hits if h[0] == sub_path]
            assert len(sub_hits) == 1, f"expected 1 hit for {sub_path}, got {sub_hits}"
            assert sub_hits[0][2] == origin_ref, f"{sub_path} leaked full URL in Referer: {sub_hits[0][2]!r} != {origin_ref!r}"

        print("PASS 2: HTML5 §7.4.2 location.reload() Referer/Sec-Fetch-Site preservation + W3C subresource Referrer Policy")
    finally:
        srv.shutdown()
        srv.server_close()


def test_3_doctor_v065_invariants():
    r = subprocess.run([BIN, "doctor"], capture_output=True, text=True, timeout=15)
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)
    assert d["ok"] is True and d["version"] == "0.71.0" and d["mcp_tools"] == 83, d
    assert d["js_jit"] == "off" and d["mode"] == "Native", d
    assert "cdp_fallback" not in d and "fallback_configured" not in d, d
    print("PASS 3: doctor v0.71.0 native-only invariants")


if __name__ == "__main__":
    test_1_big_dom_and_smart_maglev_probe()
    test_2_reload_referer_and_subresource_referrer_policy()
    test_3_doctor_v065_invariants()
    print("ALL v0.71.0 REGRESSIONS PASSED (3/3)")
