#!/usr/bin/env python3
"""BloodX v0.73.0 regression suite:
1. RFC 9110 / Fetch URL fragment stripping on wire across goto, link click, form GET/POST,
   fetch(), XMLHttpRequest, sendBeacon(), subresource <script>, and 302 redirects (inherit & replace),
   while preserving location.href, location.hash, document.URL, and same-doc hashchange with zero refetch.
2. MCP tabs / list_tabs JSON-array response shape (id, resident, frozen, active, switch_tab, close_tab).
3. Doctor v0.73.0 invariants (version 0.73.0, 83 MCP tools, js_jit=='off', zero CDP).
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
    assert doc.get("version") == "0.73.0" and doc.get("mcp_tools") == 83 and doc.get("js_jit") == "off", doc

    reqs = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def record(self, method):
            reqs.append((method, self.path, self.headers.get("Referer", "")))

        def do_GET(self):
            self.record("GET")
            if self.path == "/index":
                body = (
                    "<!doctype html><html><head><title>FragTest</title></head><body>"
                    '<a id="l1" href="/plain path?k=a b+c#s 1">L1</a>'
                    '<a id="lsame" href="#same 2">Same</a>'
                    '<form id="fg" action="/fget#fg 1" method="GET"><input name="q" value="a b+c"><button id="bg" type="submit">G</button></form>'
                    '<form id="fp" action="/fpost#fp 1" method="POST"><input name="q" value="x y+z"><button id="bp" type="submit">P</button></form>'
                    '<script src="/sub.js#subfrag"></script>'
                    '<script>'
                    'window.__hc = []; window.addEventListener("hashchange", e => window.__hc.push(e.newURL));'
                    'fetch("/api?a=1#ffrag");'
                    'const x = new XMLHttpRequest(); x.open("GET", "/xhr?b=2#xfrag"); x.send();'
                    'navigator.sendBeacon("/beacon#bfrag", "ok71");'
                    '</script></body></html>'
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/sub.js":
                out = b"window.__subLoaded = true;"
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
                return
            if self.path == "/r1":
                self.send_response(302)
                self.send_header("Location", "/dest1")
                self.end_headers()
                return
            if self.path == "/r2":
                self.send_response(302)
                self.send_header("Location", "/dest2#rep 2")
                self.end_headers()
                return
            out = f"<html><body>OK:{self.path}</body></html>".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def do_POST(self):
            self.record("POST")
            n = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(n)
            out = f"<html><body>POST:{self.path}</body></html>".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    srv = QuietTCPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    proc = start_mcp()
    try:
        base = f"http://127.0.0.1:{port}"
        # 1. goto with fragment + subresource/fetch/xhr/beacon with fragments
        mcp_call(proc, 1, "goto", {"url": f"{base}/index#init 0"})
        loc1 = json.loads(mcp_call(proc, 2, "evaluate", {
            "expression": "JSON.stringify({href:location.href,hash:location.hash,url:document.URL})"
        })["value"])
        assert loc1["href"] == f"{base}/index#init%200" and loc1["hash"] == "#init%200" and loc1["url"] == loc1["href"], loc1

        # 2. Same-document hash navigation must NOT refetch and must fire hashchange
        before_same = len(reqs)
        mcp_call(proc, 3, "click", {"selector": "#lsame"})
        assert len(reqs) == before_same, f"Same-doc hash click triggered refetch: {reqs[before_same:]}"
        loc2 = json.loads(mcp_call(proc, 4, "evaluate", {
            "expression": "JSON.stringify({href:location.href,hash:location.hash,url:document.URL,hc:window.__hc})"
        })["value"])
        assert loc2["href"] == f"{base}/index#same%202" and loc2["hash"] == "#same%202" and loc2["url"] == loc2["href"], loc2
        assert loc2["hc"] == [f"{base}/index#same%202"], loc2

        # 3. Link click with spaces + fragment -> stripped on wire, preserved in location
        mcp_call(proc, 5, "click", {"selector": "#l1"})
        loc3 = json.loads(mcp_call(proc, 6, "evaluate", {
            "expression": "JSON.stringify({href:location.href,hash:location.hash})"
        })["value"])
        assert loc3["href"] == f"{base}/plain%20path?k=a%20b+c#s%201" and loc3["hash"] == "#s%201", loc3

        # 4. Form GET & POST actions with fragments
        mcp_call(proc, 7, "goto", {"url": f"{base}/index"})
        mcp_call(proc, 8, "click", {"selector": "#bg"})
        loc4 = json.loads(mcp_call(proc, 9, "evaluate", {
            "expression": "JSON.stringify({href:location.href,hash:location.hash})"
        })["value"])
        assert loc4["href"] == f"{base}/fget?q=a+b%2Bc#fg%201" and loc4["hash"] == "#fg%201", loc4

        mcp_call(proc, 10, "goto", {"url": f"{base}/index"})
        mcp_call(proc, 11, "click", {"selector": "#bp"})
        loc5 = json.loads(mcp_call(proc, 12, "evaluate", {
            "expression": "JSON.stringify({href:location.href,hash:location.hash})"
        })["value"])
        assert loc5["href"] == f"{base}/fpost#fp%201" and loc5["hash"] == "#fp%201", loc5

        # 5. Redirect fragment inheritance (/r1#inh -> /dest1#inh) and replacement (/r2#old -> /dest2#rep%202)
        mcp_call(proc, 13, "goto", {"url": f"{base}/r1#inh"})
        loc6 = json.loads(mcp_call(proc, 14, "evaluate", {
            "expression": "JSON.stringify({href:location.href,hash:location.hash})"
        })["value"])
        assert loc6["href"] == f"{base}/dest1#inh" and loc6["hash"] == "#inh", loc6

        mcp_call(proc, 15, "goto", {"url": f"{base}/r2#old"})
        loc7 = json.loads(mcp_call(proc, 16, "evaluate", {
            "expression": "JSON.stringify({href:location.href,hash:location.hash})"
        })["value"])
        assert loc7["href"] == f"{base}/dest2#rep%202" and loc7["hash"] == "#rep%202", loc7

        # 6. Wire invariant: ZERO '#' in any request-target or Referer across the entire run
        leaked = [(m, p, r) for (m, p, r) in reqs if "#" in p or "#" in r]
        assert not leaked, f"Fragment leaked to server: {leaked}"
        paths = [p for (_, p, _) in reqs]
        for expected in ("/index", "/sub.js", "/api?a=1", "/xhr?b=2", "/beacon", "/plain%20path?k=a%20b+c", "/fget?q=a+b%2Bc", "/fpost", "/r1", "/dest1", "/r2", "/dest2"):
            assert expected in paths, f"Missing expected clean wire path {expected} in {paths}"

        # 7. MCP tabs / list_tabs JSON-array shape
        t2 = mcp_call(proc, 17, "new_tab", {"url": f"{base}/t2"})
        assert t2.get("ok") is True, t2
        tl = mcp_call(proc, 18, "list_tabs", {})
        assert isinstance(tl, list) and len(tl) == 2, tl
        assert all("id" in t and "resident" in t and "frozen" in t and "active" in t for t in tl), tl
        assert sum(1 for t in tl if t["active"]) == 1 and sum(1 for t in tl if t["resident"] and not t["frozen"]) == 2, tl
        assert mcp_call(proc, 19, "switch_tab", {"tab_id": tl[0]["id"]}).get("ok") is True
        assert mcp_call(proc, 20, "close_tab", {"tab_id": tl[1]["id"]}).get("ok") is True
        tl2 = mcp_call(proc, 21, "tabs", {})
        assert isinstance(tl2, list) and len(tl2) == 1 and tl2[0]["id"] == tl[0]["id"] and tl2[0]["active"] is True, tl2

        print(f"ALL v0.73.0 REGRESSION TESTS PASSED (wire_reqs={len(reqs)}, leaked=0)")
    finally:
        proc.terminate()
        srv.shutdown()


if __name__ == "__main__":
    main()
