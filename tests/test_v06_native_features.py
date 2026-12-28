#!/usr/bin/env python3
"""BloodX v0.6.0 Native Engine End-to-End Verification Suite (Zero Chromium)."""
import base64
import gzip
import http.server
import json
import os
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = str(ROOT / "bin" / "bloodx")

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = ""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS {name}" + (f" ({detail})" if detail else ""))
    else:
        FAIL += 1
        print(f"FAIL {name}" + (f" ({detail})" if detail else ""))


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def verify_png(raw: bytes):
    assert raw[:8] == b"\x89PNG\r\n\x1a\n", "bad PNG signature"
    assert raw[12:16] == b"IHDR", "missing IHDR"
    w, h = struct.unpack(">II", raw[16:24])
    # Collect IDAT chunks and verify zlib decompression
    pos = 8
    idat = bytearray()
    while pos < len(raw):
        clen = struct.unpack(">I", raw[pos:pos + 4])[0]
        ctype = raw[pos + 4:pos + 8]
        cdata = raw[pos + 8:pos + 8 + clen]
        if ctype == b"IDAT":
            idat.extend(cdata)
        pos += 12 + clen
    raw_scan = zlib.decompress(bytes(idat))
    return w, h, len(raw_scan)


class LocalTestHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        if self.path == "/gzip":
            html = ("<html><head><title>Native Gzip OK</title></head><body>"
                    "<h1>Gzipped Page</h1>" + "<p>BloodX RFC1952 native gunzip verified.</p>" * 12
                    + "</body></html>").encode("utf-8")
            gz = gzip.compress(html)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(gz)))
            self.end_headers()
            self.wfile.write(gz)
        elif self.path == "/chunked":
            chunks = [b"<html><head><title>Chunked OK</title></head>", b"<body><p>BloodX chunked decode verified.</p></body></html>"]
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for c in chunks:
                self.wfile.write(f"{len(c):x}\r\n".encode() + c + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")
        elif self.path == "/redir-start":
            self.send_response(302)
            self.send_header("Set-Cookie", "bx_redir=verified123; Path=/")
            self.send_header("Location", "/redir-end")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/redir-end":
            ck = self.headers.get("Cookie", "")
            body = f"<html><head><title>Redirect OK</title></head><body><p>Cookie={ck}</p></body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/agent-start":
            body = b'<html><head><title>Agent Home</title></head><body><h1>Portal</h1><a href="/agent-pricing">Pricing Details</a><a href="/about">About</a></body></html>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/agent-pricing":
            body = b'<html><head><title>Pricing Details</title></head><body><h1>Pricing</h1><p>Enterprise plan is 49 USD per month.</p></body></html>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            body = b"<html><head><title>Local Root</title></head><body><p>OK</p></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


def run_mcp_stdio(calls):
    inp = "\n".join(json.dumps(c) for c in calls) + "\n"
    p = subprocess.run([BIN, "mcp"], input=inp, text=True, capture_output=True, timeout=20)
    lines = [l for l in p.stdout.strip().splitlines() if l.strip()]
    return [json.loads(l) for l in lines]


def main():
    # Start local HTTP server
    hport = free_port()
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", hport), LocalTestHandler)
    t_http = threading.Thread(target=httpd.serve_forever, daemon=True)
    t_http.start()

    # 1. Native Gzip, Chunked, Redirect + Set-Cookie round-trip
    out_gz = subprocess.run([BIN, "goto", f"http://127.0.0.1:{hport}/gzip"], text=True, capture_output=True, timeout=10)
    j_gz = json.loads(out_gz.stdout.strip())
    check("native_http_gzip_decode", j_gz.get("ok") and j_gz.get("title") == "Native Gzip OK" and j_gz.get("path") == "native", f"title={j_gz.get('title')}")

    out_ch = subprocess.run([BIN, "goto", f"http://127.0.0.1:{hport}/chunked"], text=True, capture_output=True, timeout=10)
    j_ch = json.loads(out_ch.stdout.strip())
    check("native_http_chunked_decode", j_ch.get("ok") and (j_ch.get("title") or j_ch.get("native_result", {}).get("title")) == "Chunked OK", f"title={j_ch.get('title')}")

    out_rd = subprocess.run([BIN, "goto", f"http://127.0.0.1:{hport}/redir-start"], text=True, capture_output=True, timeout=10)
    j_rd = json.loads(out_rd.stdout.strip())
    check("native_http_redirect_302", j_rd.get("ok") and (j_rd.get("title") or j_rd.get("native_result", {}).get("title")) == "Redirect OK", f"title={j_rd.get('title')}")

    # 2. Live real HTTPS with valid CA chain + TLS self-signed cert rejection test
    out_https = subprocess.run([BIN, "goto", "https://example.com"], text=True, capture_output=True, timeout=15)
    j_https = json.loads(out_https.stdout.strip())
    check("native_live_https_valid_cert", j_https.get("ok") and j_https.get("status") == 200 and j_https.get("path") == "native", f"ms={j_https.get('elapsed_ms')}")

    # Spin up local self-signed HTTPS server to verify cert validation rejects untrusted cert
    with tempfile.TemporaryDirectory() as td:
        cert = os.path.join(td, "c.pem")
        key = os.path.join(td, "k.pem")
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048",
            "-keyout", key, "-out", cert, "-days", "1", "-nodes",
            "-subj", "/CN=127.0.0.1"
        ], capture_output=True, check=True)
        sport = free_port()
        httpsd = http.server.ThreadingHTTPServer(("127.0.0.1", sport), LocalTestHandler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile=cert, keyfile=key)
        httpsd.socket = ctx.wrap_socket(httpsd.socket, server_side=True)
        threading.Thread(target=httpsd.serve_forever, daemon=True).start()
        out_bad = subprocess.run([BIN, "goto", f"https://127.0.0.1:{sport}/"], text=True, capture_output=True, timeout=10)
        j_bad = json.loads(out_bad.stdout.strip())
        # Must NOT succeed with 200 OK on untrusted self-signed cert
        err_blob = json.dumps(j_bad)
        check("native_tls_rejects_self_signed_cert", "NATIVE_TLS_CERT_OR_HANDSHAKE_ERROR" in err_blob or j_bad.get("status", 0) != 200, f"resp={err_blob[:120]}")
        httpsd.shutdown()

    # 3. Native JS + WebGL 1/2 Software Rasterizer + Composited PNG Screenshot
    resps = run_mcp_stdio([
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": "data:text/html,<html><head><title>WebGL Test</title></head><body><canvas id='c'></canvas><p>Native WebGL</p></body></html>"}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "eval", "arguments": {"expression": "canvas.getContext('webgl2'); gl.clearColor(0.05, 0.08, 0.14, 1.0); gl.clear(16384); gl.bufferData([0,0.8,0,1,0,0, -0.8,-0.8,0,0,1,0, 0.8,-0.8,0,0,0,1]); gl.drawArrays('TRIANGLES', 0, 3); gl.getParameter('RENDERER')"}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "eval", "arguments": {"expression": "gl.readPixels(80, 60)"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "eval", "arguments": {"expression": "canvas.toDataURL()"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "screenshot", "arguments": {}}},
    ])
    r2 = json.loads(resps[1]["result"]["content"][0]["text"])
    r3 = json.loads(resps[2]["result"]["content"][0]["text"])
    r4 = json.loads(resps[3]["result"]["content"][0]["text"])
    r5 = json.loads(resps[4]["result"]["content"][0]["text"])
    check("native_webgl_renderer_param", "BloodX Software Rasterizer" in r2.get("value", ""), f"renderer={r2.get('result')}")
    px = json.loads(r3.get("value", "[0,0,0,0]"))
    check("native_webgl_triangle_raster_readpixels", sum(px[:3]) > 150 and px[3] == 255, f"center_rgba={px}")
    durl = r4.get("value", "")
    gl_png = base64.b64decode(durl.split(",", 1)[1]) if durl.startswith("data:image/png;base64,") else b""
    gw, gh, gbytes = verify_png(gl_png) if gl_png else (0, 0, 0)
    check("native_webgl_canvas_toDataURL_png", gw == 160 and gh == 120 and gbytes > 0, f"{gw}x{gh}")
    sc_png = base64.b64decode(r5.get("data", "")) if r5.get("data") else b""
    sw, sh, sbytes = verify_png(sc_png) if sc_png else (0, 0, 0)
    check("native_screenshot_composited_with_webgl", sw == 480 and sh == 300 and sbytes > 0, f"{sw}x{sh}")

    # 4. Headed Live-View UI + Binary PNG Endpoint + HTTP Multi-Session MCP Isolation
    mport = free_port()
    srv = subprocess.Popen([BIN, "serve", "--port", str(mport)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        time.sleep(0.4)
        base = f"http://127.0.0.1:{mport}"
        # Health
        hj = json.loads(urllib.request.urlopen(f"{base}/health", timeout=5).read().decode())
        check("http_mcp_health_v060", hj.get("ok") and hj.get("version") == "0.6.0" and hj.get("mcp_tools") == 78, f"v={hj.get('version')}")
        # Live-view HTML
        lv = urllib.request.urlopen(f"{base}/live", timeout=5).read().decode()
        check("headed_live_view_ui_html", "BloodX Live View" in lv and "/api/screenshot.png" in lv and "WebGL Demo" in lv)
        # Trigger WebGL demo via POST /api/action
        req_act = urllib.request.Request(f"{base}/api/action", data=json.dumps({"action": "webgl_demo"}).encode(), headers={"Content-Type": "application/json"})
        aj = json.loads(urllib.request.urlopen(req_act, timeout=5).read().decode())
        check("headed_live_view_action_webgl_demo", aj.get("ok") and "BloodX Software Rasterizer" in aj.get("value", ""))
        # Fetch binary PNG screenshot directly from /api/screenshot.png
        raw_png = urllib.request.urlopen(f"{base}/api/screenshot.png", timeout=5).read()
        lw, lh, _ = verify_png(raw_png)
        check("headed_live_view_binary_png", lw == 480 and lh == 300, f"{lw}x{lh} ({len(raw_png)} bytes)")

        # Multi-session isolation: Session A vs Session B
        def mcp_post(payload, sid=None):
            hdrs = {"Content-Type": "application/json"}
            if sid:
                hdrs["Mcp-Session-Id"] = sid
            req = urllib.request.Request(f"{base}/mcp", data=json.dumps(payload).encode(), headers=hdrs)
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.loads(r.read().decode()), r.headers.get("Mcp-Session-Id")

        _, sid_a = mcp_post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        _, sid_b = mcp_post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        check("http_mcp_distinct_sessions", bool(sid_a and sid_b and sid_a != sid_b), f"{sid_a} vs {sid_b}")

        mcp_post({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": "data:text/html,<title>SessionA</title><body>Alpha</body>"}}}, sid_a)
        mcp_post({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": "data:text/html,<title>SessionB</title><body>Beta</body>"}}}, sid_b)

        ra, _ = mcp_post({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "text", "arguments": {}}}, sid_a)
        rb, _ = mcp_post({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "text", "arguments": {}}}, sid_b)
        ta = ra["result"]["content"][0]["text"]
        tb = rb["result"]["content"][0]["text"]
        check("http_mcp_session_isolation", "Alpha" in ta and "Beta" in tb and "Beta" not in ta and "Alpha" not in tb, f"A={sid_a}, B={sid_b}")

        # DELETE session A
        req_del = urllib.request.Request(f"{base}/mcp", method="DELETE", headers={"Mcp-Session-Id": sid_a})
        dj = json.loads(urllib.request.urlopen(req_del, timeout=5).read().decode())
        check("http_mcp_delete_session", dj.get("ok") and dj.get("closed") == sid_a)
    finally:
        srv.terminate()
        srv.wait(timeout=5)

    # 5. Multi-step Autonomous Agent Loop + Challenge Halt (No Solver)
    resps_ag = run_mcp_stdio([
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "agent_task", "arguments": {"task": "find pricing details", "url": f"http://127.0.0.1:{hport}/agent-start", "max_steps": 5}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "agent_task", "arguments": {"task": "read protected page", "url": "data:text/html,<title>Just a moment...</title><body>cf-turnstile verify you are human</body>", "max_steps": 5}}},
    ])
    ag1 = json.loads(resps_ag[0]["result"]["content"][0]["text"])
    ag2 = json.loads(resps_ag[1]["result"]["content"][0]["text"])
    check("autonomous_agent_multi_step_follow", ag1.get("ok") and ag1.get("goal_met") and ag1.get("steps_taken", 0) >= 2 and "49 USD" in ag1.get("summary", ""), f"steps={ag1.get('steps_taken')} final={ag1.get('final_url')}")
    check("autonomous_agent_halts_on_challenge_no_solver", ag2.get("halted_reason") == "challenge_detected_no_solver" and ag2.get("solver_used") is False, f"halted={ag2.get('halted_reason')}")

    httpd.shutdown()
    print(f"\nSUMMARY: {PASS}/{PASS + FAIL} passed, {FAIL} failed")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
