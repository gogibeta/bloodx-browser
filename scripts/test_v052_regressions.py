#!/usr/bin/env python3
"""BloodX v0.54.0 proven-cause regression suite (zero BLOODX_* env vars).

Verifies v0.54.0 generic HTML5/Fetch-Metadata/watchdog fixes end-to-end against ./bin/bloodx:
  1. W3C Fetch Metadata §2.4 Sec-Fetch-User: ?1 on same-origin user navigations (form submit +
     repeat goto), omitted on JS-initiated hop-2; document.referrer matches wire Referer;
     HTML5 §4.10.21.3 submitter button (name=value) included in form query string.
  2. Zero-watchdog document.readyState initialization + adaptive watchdog keeps 15 inline scripts
     + loading -> interactive -> complete lifecycle fast and spec-correct.
  3. Adaptive watchdog (0.5ms -> 5ms) still terminates an infinite-loop script cleanly within budget.
  4. Version 0.54.0 doctor check.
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


def start_server(handler_cls):
    class Srv(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    srv = Srv(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


def mcp_call(proc, req_id, method, params):
    msg = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}) + "\n"
    proc.stdin.write(msg)
    proc.stdin.flush()
    line = proc.stdout.readline()
    assert line, f"EOF waiting for response to {method}"
    return json.loads(line)


def test_sec_fetch_user_referrer_and_submitter():
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append({
                "path": self.path,
                "sfs": self.headers.get("Sec-Fetch-Site", ""),
                "sfu": self.headers.get("Sec-Fetch-User", ""),
                "ref": self.headers.get("Referer", ""),
            })
            if self.path == "/":
                body = (
                    b"<!doctype html><html><head><title>Home</title></head><body>"
                    b"<form action='/search' method='GET'>"
                    b"<input id='q' name='q' value=''>"
                    b"<input id='go' type='submit' name='btnK' value='Go'>"
                    b"</form>"
                    b"<div id='ref'></div>"
                    b"<script>document.getElementById('ref').textContent='REF:' + document.referrer;</script>"
                    b"</body></html>"
                )
            elif self.path.startswith("/search"):
                body = (
                    b"<!doctype html><html><head><title>Search</title></head><body>"
                    b"<div id='ref'></div>"
                    b"<script>document.getElementById('ref').textContent='REF:' + document.referrer;</script>"
                    b"</body></html>"
                )
            elif self.path == "/hop1":
                body = (
                    b"<!doctype html><html><head><title>Hop1</title></head><body>"
                    b"<script>location.href='/hop2';</script>"
                    b"</body></html>"
                )
            elif self.path == "/hop2":
                body = (
                    b"<!doctype html><html><head><title>Hop2</title></head><body>"
                    b"<div id='ref'></div>"
                    b"<script>document.getElementById('ref').textContent='REF:' + document.referrer;</script>"
                    b"</body></html>"
                )
            else:
                body = b"<!doctype html><html><body>404</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    td = tempfile.mkdtemp(prefix="bx_v052_sfu_")
    try:
        env = {"PATH": "/usr/bin:/bin", "HOME": td}
        proc = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        try:
            mcp_call(proc, 1, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
            # 1) Direct goto homepage
            r1 = mcp_call(proc, 2, "tools/call", {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/"}})
            assert "result" in r1, r1
            # 2) Fill and click submit button (same-origin user-activated form submit)
            mcp_call(proc, 3, "tools/call", {"name": "fill", "arguments": {"selector": "#q", "value": "hello"}})
            mcp_call(proc, 4, "tools/call", {"name": "click", "arguments": {"selector": "#go"}})
            t2 = mcp_call(proc, 5, "tools/call", {"name": "text", "arguments": {}})
            txt2 = t2["result"]["content"][0]["text"]
            assert f"REF:http://127.0.0.1:{port}/" in txt2, f"document.referrer missing on form submit: {txt2!r}"
            # 3) Repeat goto same-origin -> JS hop1 -> hop2
            mcp_call(proc, 6, "tools/call", {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/hop1"}})
            t3 = mcp_call(proc, 7, "tools/call", {"name": "text", "arguments": {}})
            txt3 = t3["result"]["content"][0]["text"]
            assert f"REF:http://127.0.0.1:{port}/hop1" in txt3, f"document.referrer missing on JS hop2: {txt3!r}"
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)

        assert len(seen) == 4, f"expected 4 requests, got {seen}"
        # Req 0: direct /
        assert seen[0]["sfs"] == "none" and seen[0]["sfu"] == "?1" and seen[0]["ref"] == "", seen[0]
        # Req 1: form submit /search?q=hello&btnK=Go
        assert seen[1]["sfs"] == "same-origin", seen[1]
        assert seen[1]["sfu"] == "?1", f"Sec-Fetch-User dropped on form submit: {seen[1]}"
        assert seen[1]["ref"] == f"http://127.0.0.1:{port}/", seen[1]
        assert "q=hello" in seen[1]["path"] and "btnK=Go" in seen[1]["path"], f"submitter missing: {seen[1]}"
        # Req 2: repeat goto /hop1 (user-activated same-origin)
        assert seen[2]["sfs"] == "same-origin" and seen[2]["sfu"] == "?1", f"Sec-Fetch-User dropped on repeat goto: {seen[2]}"
        # Req 3: JS location.href /hop2 (NOT user-activated!)
        assert seen[3]["sfs"] == "same-origin" and seen[3]["sfu"] == "", f"Sec-Fetch-User should be omitted on JS hop: {seen[3]}"
        assert seen[3]["ref"] == f"http://127.0.0.1:{port}/hop1", seen[3]
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)
    print("PASS test_sec_fetch_user_referrer_and_submitter")


def test_fast_inline_scripts_adaptive_watchdog():
    scripts = "".join(f"<script>window.__c=(window.__c||0)+1;if(document.readyState==='loading')window.__ld=(window.__ld||0)+1;</script>" for _ in range(15))
    html = (
        "<!doctype html><html><head><title>FastScripts</title></head><body>"
        "<div id='out'>wait</div>"
        "<script>window.__ev=[];document.addEventListener('readystatechange',()=>window.__ev.push('rs:'+document.readyState));"
        "document.addEventListener('DOMContentLoaded',()=>window.__ev.push('dcl:'+document.readyState));"
        "window.addEventListener('load',()=>{window.__ev.push('load:'+document.readyState);"
        "document.getElementById('out').textContent='C='+window.__c+'|LD='+window.__ld+'|EV='+window.__ev.join(',');});</script>"
        + scripts
        + "</body></html>"
    ).encode()

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    td = tempfile.mkdtemp(prefix="bx_v052_fast_")
    try:
        t0 = time.monotonic()
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        dt_ms = (time.monotonic() - t0) * 1000
        assert r.returncode == 0, r.stderr
        assert "C=15|LD=15|EV=rs:interactive,dcl:interactive,rs:complete,load:complete" in r.stdout, r.stdout
        assert dt_ms < 1500, f"15 tiny inline scripts took too long: {dt_ms:.1f}ms"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)
    print(f"PASS test_fast_inline_scripts_adaptive_watchdog ({dt_ms:.1f}ms)")


def test_watchdog_still_terminates_infinite_loop():
    html = (
        b"<!doctype html><html><head><title>Loop</title></head><body>"
        b"<p>SAFE_CONTENT_VISIBLE</p>"
        b"<script>while(true){}</script>"
        b"</body></html>"
    )

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    td = tempfile.mkdtemp(prefix="bx_v052_wd_")
    try:
        t0 = time.monotonic()
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        dt_ms = (time.monotonic() - t0) * 1000
        assert r.returncode == 0, r.stderr
        assert "SAFE_CONTENT_VISIBLE" in r.stdout, r.stdout
        assert dt_ms < 8000, f"watchdog took too long: {dt_ms:.1f}ms"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)
    print(f"PASS test_watchdog_still_terminates_infinite_loop ({dt_ms:.1f}ms)")


def test_version_0520():
    td = tempfile.mkdtemp(prefix="bx_v052_ver_")
    try:
        r = subprocess.run(
            [BIN, "doctor"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        data = json.loads(r.stdout.strip().splitlines()[-1])
        assert data["ok"] is True and data["version"] == "0.54.0", data
    finally:
        shutil.rmtree(td, ignore_errors=True)
    print("PASS test_version_0520")


if __name__ == "__main__":
    tests = [
        test_sec_fetch_user_referrer_and_submitter,
        test_fast_inline_scripts_adaptive_watchdog,
        test_watchdog_still_terminates_infinite_loop,
        test_version_0520,
    ]
    for fn in tests:
        fn()
    print(f"v0.54.0 regressions: {len(tests)}/{len(tests)} PASS")
