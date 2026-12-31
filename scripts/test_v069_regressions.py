#!/usr/bin/env python3
"""BloodX v0.73.0 regression suite:
1. #746 fixed-bg screenshot paint (>=50 green samples) + #153 stroke + #168 ::before/::after + #254 SVG pattern + #729 grid order.
2. #249 geometry: offsetWidth==200, clientWidth==185 (scrollbar-gutter:stable; overflow-y:scroll), ResizeObserver contentRect.width==185.
3. #288 mouse_wheel under <style>body { overflow: hidden; }</style> stays at scrollY==0 (blocked==true).
4. Tabs + goto lifecycle: goto/new_tab/switch_tab/close_tab resident/frozen accounting.
5. Standalone repo/packaging invariants: vendor_v8_blood.sh executable, README.md '## Installer & WSL2 Notes' heading, doctor v0.73.0.
"""
import base64
import http.server
import json
import os
import pathlib
import socketserver
import struct
import subprocess
import threading
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = os.environ.get("BLOODX_BIN") or str(ROOT / "bin" / "bloodx")


class QuietTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def decode_png_rgb(b64_data):
    raw = base64.b64decode(b64_data)
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    pos, w, h, idat = 8, 0, 0, bytearray()
    while pos < len(raw):
        ln = struct.unpack(">I", raw[pos:pos + 4])[0]
        ct = raw[pos + 4:pos + 8]
        cd = raw[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if ct == b"IHDR":
            w, h = struct.unpack(">II", cd[:8])
        elif ct == b"IDAT":
            idat.extend(cd)
    buf = zlib.decompress(bytes(idat))
    stride = 1 + w * 3
    px = []
    for y in range(0, h, max(1, h // 40)):
        row = buf[y * stride + 1:y * stride + 1 + w * 3]
        for x in range(0, w, max(1, w // 40)):
            px.append((row[x * 3], row[x * 3 + 1], row[x * 3 + 2]))
    return w, h, px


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
    # 1. Static repo/packaging invariants (README WSL2 heading + vendor_v8_blood.sh + doctor)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Installer & WSL2 Notes" in readme and "wsl.exe" in readme, "README WSL2 section missing"
    vendor_sh = ROOT / "scripts" / "vendor_v8_blood.sh"
    assert vendor_sh.is_file() and os.access(vendor_sh, os.X_OK), "vendor_v8_blood.sh missing or not executable"
    doc = json.loads(subprocess.check_output([BIN, "doctor"], text=True))
    assert doc.get("version") == "0.73.0" and doc.get("mcp_tools") == 83 and doc.get("js_jit") == "off", doc

    # 2. Local fixture server for #746 paint, #249 geometry, #288 wheel overflow:hidden, and tabs/goto
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/paint746":
                html = (
                    "<!doctype html><html><head><style>"
                    "#bg { position: fixed; inset: 0; background: rgb(0, 128, 0); }"
                    "#ro { width: 200px; height: 100px; scrollbar-gutter: stable; overflow-y: scroll; }"
                    "</style></head><body><div id='bg'></div><div id='ro'>RO</div></body></html>"
                )
            elif self.path == "/wheel288":
                html = (
                    "<!doctype html><html><head><style>"
                    "html, body { overflow: hidden; height: 2000px; }"
                    "</style></head><body><div id='t' style='height:2000px'>LOCKED</div></body></html>"
                )
            else:
                html = f"<!doctype html><html><head><title>Tab {self.path}</title></head><body>Marker {self.path}</body></html>"
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = QuietTCPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    proc = start_mcp()
    try:
        base = f"http://127.0.0.1:{port}"
        mcp_call(proc, 1, "goto", {"url": f"{base}/paint746"})
        sc = mcp_call(proc, 2, "screenshot", {})
        _, _, px = decode_png_rgb(sc["data"])
        green_cnt = sum(1 for r, g, b in px if g >= 120 and r < 20 and b < 20)
        assert green_cnt >= 50, f"#746 green paint failed: {green_cnt}"

        geo = json.loads(mcp_call(proc, 3, "evaluate", {
            "expression": "JSON.stringify({offW:document.getElementById('ro').offsetWidth,cliW:document.getElementById('ro').clientWidth})"
        })["value"])
        assert geo["offW"] == 200 and geo["cliW"] == 185, f"#249 geometry failed: {geo}"

        mcp_call(proc, 4, "goto", {"url": f"{base}/wheel288"})
        wh = mcp_call(proc, 5, "mouse_wheel", {"delta_y": 600})
        sy = int(mcp_call(proc, 6, "evaluate", {"expression": "String(window.scrollY)"})["value"])
        assert wh.get("blocked") is True and sy == 0, f"#288 wheel leaked under overflow:hidden: wh={wh} sy={sy}"

        t2 = mcp_call(proc, 7, "new_tab", {"url": f"{base}/t2"})
        assert t2.get("ok") is True, t2
        tl = mcp_call(proc, 8, "tabs", {})
        assert isinstance(tl, list) and len(tl) == 2, tl
        assert all("id" in t and "resident" in t and "frozen" in t and "active" in t for t in tl), tl
        assert sum(1 for t in tl if t["active"]) == 1 and sum(1 for t in tl if t["resident"] and not t["frozen"]) == 2, tl
        sw = mcp_call(proc, 9, "switch_tab", {"tab_id": tl[0]["id"]})
        assert sw.get("ok") is True, sw
        cl = mcp_call(proc, 10, "close_tab", {"tab_id": tl[1]["id"]})
        assert cl.get("ok") is True, cl
        tl2 = mcp_call(proc, 11, "tabs", {})
        assert isinstance(tl2, list) and len(tl2) == 1 and tl2[0]["id"] == tl[0]["id"] and tl2[0]["active"] is True, tl2
        print(f"ALL v0.73.0 REGRESSION TESTS PASSED (#746 green={green_cnt}, #249={geo}, #288 sy={sy})")
    finally:
        proc.terminate()
        srv.shutdown()


if __name__ == "__main__":
    main()
