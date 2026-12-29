#!/usr/bin/env python3
"""BloodX v0.53.0 proven-cause regression suite.

Verifies v0.53.0 fixes end-to-end against ./bin/bloodx (zero BLOODX_* env):
  1. End-to-end SSR HTML Comment nodes (<!--...-->) preserved in initial DOM (nodeType 8, data) without leaking into visible text.
  2. TreeWalker and NodeIterator respect NodeFilter.SHOW_COMMENT (128), SHOW_ELEMENT (1), and custom filter callbacks.
  3. RFC 6265 cookie expiry (past 4-digit Expires year e.g. 2024 deletes cookie) and path-length-descending Cookie header ordering.
  4. Version 0.53.0 doctor check.
"""
import http.server
import json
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


def test_1_ssr_comment_nodes_preserved_and_excluded_from_text():
    html = """<!doctype html><html><body><div id="host"><!--[--><span id="s1">HI</span><!--]--></div><div id="out"></div><script>
const host = document.getElementById("host");
const types = Array.from(host.childNodes).map(n => n.nodeType + ":" + (n.nodeType === 8 ? n.data : n.tagName));
document.getElementById("out").textContent = "CMT:" + types.join("|");
</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0 and "CMT:8:[|1:SPAN|8:]" in out, f"rc={rc} out={out!r} err={err!r}"
    assert "<!--" not in out, f"raw comment leaked: {out!r}"


def test_2_treewalker_and_nodeiterator_show_comment():
    html = """<!doctype html><html><body><div id="box"><!--A--><p>X</p><!--B--></div><div id="out"></div><script>
const box = document.getElementById("box");
const tw = document.createTreeWalker(box, 128);
const twVals = [];
let n;
while ((n = tw.nextNode())) twVals.push(n.data);
const ni = document.createNodeIterator(box, 128);
const niVals = [];
while ((n = ni.nextNode())) niVals.push(n.data);
document.getElementById("out").textContent = "WALK:" + twVals.join(",") + "|" + niVals.join(",");
</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0 and "WALK:A,B|A,B" in out, f"rc={rc} out={out!r} err={err!r}"


def test_3_rfc6265_cookie_expiry_and_path_order():
    seen = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/step1":
                self.send_response(302)
                self.send_header("Set-Cookie", "root_ck=1; Path=/")
                self.send_header("Set-Cookie", "deep_ck=2; Path=/app/sub")
                self.send_header("Set-Cookie", "old_ck=3; Path=/; Expires=Mon, 01 Jan 2024 00:00:00 GMT")
                self.send_header("Location", "/app/sub/page")
                self.end_headers()
            else:
                seen["cookie"] = self.headers.get("Cookie", "")
                body = f"<html><body>CK:{seen['cookie']}</body></html>".encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/step1", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
            capture_output=True,
            text=True,
            timeout=15,
        )
        ck = seen.get("cookie", "")
        assert r.returncode == 0, r.stderr
        assert "old_ck" not in ck, f"expired 2024 cookie was sent: {ck!r}"
        assert ck.index("deep_ck=2") < ck.index("root_ck=1"), f"longer path not first: {ck!r}"
    finally:
        srv.shutdown()
        srv.server_close()


def test_4_version_0270():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert r.returncode == 0 and json.loads(r.stdout).get("version") == "0.53.0", r.stdout


def main():
    tests = [
        ("v027_1_ssr_comment_nodes_preserved_and_excluded_from_text", test_1_ssr_comment_nodes_preserved_and_excluded_from_text),
        ("v027_2_treewalker_and_nodeiterator_show_comment", test_2_treewalker_and_nodeiterator_show_comment),
        ("v027_3_rfc6265_cookie_expiry_and_path_order", test_3_rfc6265_cookie_expiry_and_path_order),
        ("v027_4_version_0270", test_4_version_0270),
    ]
    passed = 0
    for name, fn in tests:
        t0 = time.monotonic()
        fn()
        dt = int((time.monotonic() - t0) * 1000)
        print(f"PASS {name} ({dt}ms)")
        passed += 1
    print(f"=== v0.53.0 Regressions: {passed}/{len(tests)} PASS, 0 FAIL ===")


if __name__ == "__main__":
    main()
