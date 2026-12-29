#!/usr/bin/env python3
"""BloodX v0.51.0 proven-cause regression suite.

Verifies v0.51.0 fixes end-to-end against ./bin/bloodx (zero BLOODX_* env):
  1. Real SSR #text + #comment + Element sibling projection without comment starvation (>300 comments before elements).
  2. Chrome-accurate RFC 6265 Google-shaped cookie jar: creation-time order within equal path, longer path first, in-place rotation, and expiry deletion.
  3. Non-duplicated text serialization when real #text children exist on projected elements.
  4. Version 0.51.0 doctor check.
"""
import http.server
import json
import tempfile
import os
import socketserver
import subprocess
import threading
import time

BIN = os.path.abspath("bin/bloodx")


def run_server(handler_cls):
    srv = socketserver.TCPServer(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def run_html(html):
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
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
            capture_output=True,
            text=True,
            timeout=15,
        )
        return r.returncode, r.stdout, r.stderr
    finally:
        srv.shutdown()
        srv.server_close()


def test_1_ssr_text_and_comment_no_starvation():
    # 300 leading comments must NOT starve subsequent non-interactive elements or real #text nodes
    comments = "".join(f"<!--c{i}-->" for i in range(300))
    html = f"""<!doctype html><html><body>{comments}<div id="wrap"><!--[-->Hello<span>Mid</span>World<!--]--></div><div id="out"></div><script>
const w = document.getElementById("wrap");
const sig = Array.from(w.childNodes).map(n => n.nodeType + ":" + (n.nodeType === 1 ? n.tagName : n.data.trim()));
document.getElementById("out").textContent = "SSR:" + sig.join("|");
</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0 and "SSR:8:[|3:Hello|1:SPAN|3:World|8:]" in out, f"rc={rc} out={out!r} err={err!r}"


def test_2_google_shaped_cookie_jar_chrome_order_and_rotation():
    seen = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/hop1":
                self.send_response(302)
                self.send_header("Set-Cookie", "__Secure-STRP=s1; Path=/")
                self.send_header("Set-Cookie", "SEARCH_SAMESITE=CgQI; Path=/")
                self.send_header("Set-Cookie", "AEC=a1; Path=/")
                self.send_header("Set-Cookie", "NID=n1; Path=/")
                self.send_header("Set-Cookie", "SG_SS=g1; Path=/search")
                self.send_header("Location", "/hop2")
                self.end_headers()
            elif self.path == "/hop2":
                # Rotate AEC in-place (must keep creation order!) and expire NID
                self.send_response(302)
                self.send_header("Set-Cookie", "AEC=a2; Path=/")
                self.send_header("Set-Cookie", "NID=; Path=/; Max-Age=0")
                self.send_header("Location", "/search/final")
                self.end_headers()
            else:
                seen["cookie"] = self.headers.get("Cookie", "")
                body = f"<html><body>DONE:{seen['cookie']}</body></html>".encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v028_ck_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/hop1", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True,
            text=True,
            timeout=15,
        )
        ck = seen.get("cookie", "")
        assert r.returncode == 0, r.stderr
        # Longer path (/search) first, then creation-time order with AEC rotated in-place, NID deleted
        expected = "SG_SS=g1; __Secure-STRP=s1; SEARCH_SAMESITE=CgQI; AEC=a2"
        assert ck == expected, f"expected {expected!r}, got {ck!r}"
    finally:
        srv.shutdown()
        srv.server_close()
        import shutil; shutil.rmtree(td, ignore_errors=True)


def test_3_no_duplicate_text_on_projected_text_nodes():
    html = """<!doctype html><html><body><p id="p1">UNIQUE_TOKEN_42</p><script>document.body.setAttribute("data-ok","1");</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0 and out.count("UNIQUE_TOKEN_42") == 1, f"duplicated or missing text: {out!r}"


def test_4_version_0280():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert r.returncode == 0 and json.loads(r.stdout).get("version") == "0.51.0", r.stdout


def main():
    tests = [
        ("v028_1_ssr_text_and_comment_no_starvation", test_1_ssr_text_and_comment_no_starvation),
        ("v028_2_google_shaped_cookie_jar_chrome_order_and_rotation", test_2_google_shaped_cookie_jar_chrome_order_and_rotation),
        ("v028_3_no_duplicate_text_on_projected_text_nodes", test_3_no_duplicate_text_on_projected_text_nodes),
        ("v028_4_version_0280", test_4_version_0280),
    ]
    passed = 0
    for name, fn in tests:
        t0 = time.monotonic()
        fn()
        dt = int((time.monotonic() - t0) * 1000)
        print(f"PASS {name} ({dt}ms)")
        passed += 1
    print(f"=== v0.51.0 Regressions: {passed}/{len(tests)} PASS, 0 FAIL ===")


if __name__ == "__main__":
    main()
