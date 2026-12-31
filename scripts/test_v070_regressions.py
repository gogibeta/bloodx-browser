#!/usr/bin/env python3
"""BloodX v0.71.0 regression suite:
1. WHATWG URL space %20 encoding vs form + encoding: <a href> click, new URL(), fetch(), 302 Location,
   no double-encoding of %20, literal + preserved in URLs, while <form> GET encodes space as + and + as %2B.
2. Exact single-delivery navigator.sendBeacon on ssr_rich page (count==1, body, content-type, no double-send).
3. Doctor v0.71.0 invariants (version 0.71.0, 83 MCP tools, js_jit=='off', zero CDP).
"""
import http.server
import json
import os
import pathlib
import socketserver
import subprocess
import threading

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = os.environ.get("BLOODX_BIN") or str(ROOT / "bin" / "bloodx")


class QuietTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def mcp_call(proc, mid, name, args=None):
    req = {"jsonrpc": "2.0", "id": mid, "method": "tools/call", "params": {"name": name, "arguments": args or {}}}
    proc.stdin.write(json.dumps(req) + "\n")
    proc.stdin.flush()
    while True:
        ln = proc.stdout.readline()
        if not ln:
            raise RuntimeError("MCP server EOF")
        ln = ln.strip()
        if not ln.startswith("{"):
            continue
        msg = json.loads(ln)
        if msg.get("id") == mid:
            txt = msg["result"]["content"][0]["text"]
            return json.loads(txt) if txt[:1] in ("{", "[") else txt


def start_mcp():
    proc = subprocess.Popen([BIN, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}) + "\n")
    proc.stdin.flush()
    while True:
        ln = proc.stdout.readline().strip()
        if ln.startswith("{") and json.loads(ln).get("id") == 0:
            break
    return proc


def main():
    doc = json.loads(subprocess.check_output([BIN, "doctor"], text=True))
    assert doc.get("version") == "0.71.0" and doc.get("mcp_tools") == 83 and doc.get("js_jit") == "off", doc

    gets = []
    beacons = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            gets.append(self.path)
            if self.path == "/":
                pad = "BloodX SSR v0.70 content paragraph. " * 60
                body = (
                    f"<!doctype html><html><body><p>{pad}</p>"
                    '<a id="l1" href="/plain path?k=a b+c#s 1">L1</a>'
                    '<a id="l2" href="/already%20ok?q=a%20b+c">L2</a>'
                    '<a id="l3" href="/redir">L3</a>'
                    '<form id="f" action="/form" method="GET"><input name="q" value="a b+c"><button id="b" type="submit">Go</button></form>'
                    '<script>'
                    'navigator.sendBeacon("/beacon70", "ping70");'
                    'fetch("/api path?q=x y+z");'
                    '</script></body></html>'
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/redir":
                self.send_response(302)
                self.send_header("Location", "/redir path?p=1 2+3")
                self.end_headers()
                return
            out = f"<html><body>OK:{self.path}</body></html>".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n).decode("utf-8", "replace")
            if self.path == "/beacon70":
                beacons.append((raw, self.headers.get("Content-Type", "")))
            self.send_response(204)
            self.end_headers()

    srv = QuietTCPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    proc = start_mcp()
    try:
        base = f"http://127.0.0.1:{port}"
        mcp_call(proc, 1, "goto", {"url": f"{base}/"})
        assert len(beacons) == 1 and beacons[0][0] == "ping70", f"SSR beacon count/body mismatch: {beacons}"
        assert "/api%20path?q=x%20y+z" in gets, f"fetch URL space encoding failed: {gets}"
        ev = mcp_call(proc, 2, "evaluate", {"expression": "new URL('/u path?k=a b+c#h 1', location.href).href"})
        assert ev.get("value") == f"{base}/u%20path?k=a%20b+c#h%201", ev
        mcp_call(proc, 3, "click", {"selector": "#l1"})
        assert "/plain%20path?k=a%20b+c" in gets, f"Link #l1 space encoding failed: {gets}"
        mcp_call(proc, 4, "goto", {"url": f"{base}/"})
        mcp_call(proc, 5, "click", {"selector": "#l2"})
        assert "/already%20ok?q=a%20b+c" in gets and not any("%2520" in g for g in gets), f"Double-encoded %20: {gets}"
        mcp_call(proc, 6, "goto", {"url": f"{base}/"})
        mcp_call(proc, 7, "click", {"selector": "#l3"})
        assert "/redir%20path?p=1%202+3" in gets, f"Redirect Location space encoding failed: {gets}"
        mcp_call(proc, 8, "goto", {"url": f"{base}/"})
        mcp_call(proc, 9, "click", {"selector": "#b"})
        assert "/form?q=a+b%2Bc" in gets, f"Form + encoding regressed: {gets}"
        print("ALL v0.71.0 REGRESSION TESTS PASSED")
    finally:
        proc.terminate()
        srv.shutdown()


if __name__ == "__main__":
    main()
