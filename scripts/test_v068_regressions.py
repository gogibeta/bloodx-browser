#!/usr/bin/env python3
"""BloodX v0.73.0 regressions: WHATWG form serializer, multi-select, [form] tree order, image xy, cross-port same-site, ssr_rich beacon, doctor."""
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
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP server EOF")
        line = line.strip()
        if not line.startswith("{"):
            continue
        msg = json.loads(line)
        if msg.get("id") == mid:
            txt = msg["result"]["content"][0]["text"]
            return json.loads(txt) if txt.startswith("{") else txt


def start_mcp():
    proc = subprocess.Popen(
        [BIN, "mcp"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}) + "\n")
    proc.stdin.flush()
    while True:
        ln = proc.stdout.readline().strip()
        if ln.startswith("{") and json.loads(ln).get("id") == 0:
            break
    return proc


def test_1_serializer_multiselect_tree_order_image_xy():
    log = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/":
                body = (
                    '<!doctype html><html><body>'
                    '<input form="f1" name="ext" value="ext68">'
                    '<form id="f1" action="/get" method="GET">'
                    '<input name="a" value="1">'
                    '<input id="q" name="q" value="plum tart + (100%) ~!\'*_.- caf\u00e9">'
                    '<textarea name="ta">L1\nL2\r\nL3\rL4</textarea>'
                    '<input name="ev" value="">'
                    '<input name="" value="onlyval">'
                    '<select name="sel" multiple>'
                    '<option value="s1" selected>S1</option>'
                    '<option value="s2">S2</option>'
                    '<option value="s3" selected>S3</option>'
                    '<optgroup disabled><option value="s4" selected>S4</option></optgroup>'
                    '<option value="s5" selected disabled>S5</option>'
                    '</select>'
                    '<input type="image" id="imgdrop" name="imgdrop" src="/x.png">'
                    '<button id="btn" type="submit" name="btn" value="Go68">Go</button>'
                    '</form>'
                    '<input form="f1" name="tail" value="tail68">'
                    '<form id="fp" action="/post" method="POST">'
                    '<input name="pq" value="plum pie + (ok)~">'
                    '<button id="pbtn" type="submit">Post</button>'
                    '</form>'
                    '<form id="fi" action="/img" method="GET">'
                    '<input name="iq" value="imgv">'
                    '<input type="image" id="im" name="im" src="/x.png">'
                    '</form>'
                    '<form id="fu" action="/imgu" method="GET">'
                    '<input type="image" id="imu" src="/x.png">'
                    '</form>'
                    '<a id="lnk" href="/plain path?k=a b">Link</a>'
                    '</body></html>'
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            log.append(("GET", self.path))
            out = f"<html><body>OK:{self.path}</body></html>".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n).decode("utf-8", "replace")
            log.append(("POST", self.path, raw))
            out = b"<html><body>POST_OK</body></html>"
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
        mcp_call(proc, 1, "goto", {"url": f"{base}/"})
        ev = mcp_call(proc, 2, "evaluate", {"expression": (
            "JSON.stringify({"
            "usp:new URLSearchParams([['a','b c+~!*\\'()'],['','v']]).toString(),"
            "els:Array.from(document.getElementById('f1').elements).map(e=>e.name||'')"
            "})"
        )})
        ev_d = json.loads(ev.get("value", ev.get("result", "{}")))
        assert ev_d["usp"] == "a=b+c%2B%7E%21*%27%28%29&=v", f"URLSearchParams mismatch: {ev_d['usp']}"
        assert ev_d["els"][0] == "ext" and ev_d["els"][-1] == "tail", f"form.elements order: {ev_d['els']}"
        mcp_call(proc, 3, "click", {"selector": "#btn"})
        got_get = [r[1] for r in log if r[0] == "GET" and r[1].startswith("/get?")]
        assert got_get, f"GET submit missing: {log}"
        exp_get = (
            "/get?ext=ext68&a=1"
            "&q=plum+tart+%2B+%28100%25%29+%7E%21%27*_.-+caf%C3%A9"
            "&ta=L1%0D%0AL2%0D%0AL3%0D%0AL4"
            "&ev=&sel=s1&sel=s3&btn=Go68&tail=tail68"
        )
        assert got_get[-1] == exp_get, f"GET mismatch:\n got={got_get[-1]}\n exp={exp_get}"
        mcp_call(proc, 4, "goto", {"url": f"{base}/"})
        mcp_call(proc, 5, "press_key", {"selector": "#q", "key": "Enter"})
        got_ent = [r[1] for r in log if r[0] == "GET" and r[1].startswith("/get?")][-1]
        assert "imgdrop" not in got_ent and "btn=Go68" in got_ent, f"Enter leaked imgdrop: {got_ent}"
        mcp_call(proc, 6, "goto", {"url": f"{base}/"})
        mcp_call(proc, 7, "click", {"selector": "#pbtn"})
        got_post = [r[2] for r in log if r[0] == "POST" and r[1] == "/post"]
        assert got_post and got_post[-1] == "pq=plum+pie+%2B+%28ok%29%7E", f"POST body: {got_post}"
        mcp_call(proc, 8, "goto", {"url": f"{base}/"})
        mcp_call(proc, 9, "click", {"selector": "#im", "x": 14, "y": 9})
        got_im = [r[1] for r in log if r[0] == "GET" and r[1].startswith("/img?")]
        assert got_im and got_im[-1] == "/img?iq=imgv&im.x=14&im.y=9", f"Named image xy: {got_im}"
        mcp_call(proc, 10, "goto", {"url": f"{base}/"})
        mcp_call(proc, 11, "click", {"selector": "#imu", "x": 7, "y": 3})
        got_imu = [r[1] for r in log if r[0] == "GET" and r[1].startswith("/imgu?")]
        assert got_imu and got_imu[-1] == "/imgu?x=7&y=3", f"Unnamed image xy: {got_imu}"
        mcp_call(proc, 12, "goto", {"url": f"{base}/"})
        mcp_call(proc, 13, "click", {"selector": "#lnk"})
        got_lnk = [r[1] for r in log if r[0] == "GET" and r[1].startswith("/plain")]
        assert got_lnk and "%20" in got_lnk[-1] and "+" not in got_lnk[-1], f"Link altered: {got_lnk}"
        print("[PASS] test_1_serializer_multiselect_tree_order_image_xy")
    finally:
        proc.terminate()
        srv.shutdown()


def test_2_cross_port_same_site_and_ssr_beacon():
    log2 = []
    beacons = []

    class H2(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            log2.append(("GET", self.path, dict(self.headers)))
            out = b"<html><body>P2_GET</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(n)
            log2.append(("POST", self.path, dict(self.headers)))
            out = b"<html><body>P2_POST</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    srv2 = QuietTCPServer(("127.0.0.1", 0), H2)
    p2 = srv2.server_address[1]
    threading.Thread(target=srv2.serve_forever, daemon=True).start()

    class H1(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/redir":
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{p2}/from_redir")
                self.end_headers()
                return
            pad = "BloodX SSR content paragraph. " * 70  # >= 1500 chars -> ssr_rich
            body = (
                f'<!doctype html><html><body><p>{pad}</p>'
                f'<form id="cp" action="http://127.0.0.1:{p2}/cp" method="POST">'
                f'<input name="k" value="v"><button id="cpbtn" type="submit">CP</button></form>'
                f'<form id="ch" action="http://localhost:{p2}/ch" method="POST">'
                f'<input name="k" value="v"><button id="chbtn" type="submit">CH</button></form>'
                f'<a id="rlnk" href="/redir">Redir</a>'
                f'<script>navigator.sendBeacon("/beacon", "ssr_ok_68");</script>'
                f'</body></html>'
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Set-Cookie", "sid=cp68; Path=/")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n).decode("utf-8", "replace")
            if self.path == "/beacon":
                beacons.append(raw)
            self.send_response(204)
            self.end_headers()

    srv1 = QuietTCPServer(("127.0.0.1", 0), H1)
    p1 = srv1.server_address[1]
    threading.Thread(target=srv1.serve_forever, daemon=True).start()
    proc = start_mcp()
    try:
        mcp_call(proc, 1, "goto", {"url": f"http://127.0.0.1:{p1}/"})
        assert beacons and beacons[-1] == "ssr_ok_68", f"Non-submit ssr_rich beacon missing: {beacons}"
        mcp_call(proc, 2, "click", {"selector": "#cpbtn"})
        cp_req = [h for m, p, h in log2 if m == "POST" and p == "/cp"][-1]
        low = {k.lower(): v for k, v in cp_req.items()}
        assert low.get("sec-fetch-site") == "same-site", f"cross-port Sec-Fetch-Site: {low}"
        assert low.get("origin") == f"http://127.0.0.1:{p1}", f"cross-port Origin: {low}"
        assert low.get("referer") == f"http://127.0.0.1:{p1}/", f"cross-port Referer: {low}"
        assert "sid=cp68" in low.get("cookie", ""), f"cross-port cookie missing: {low}"
        mcp_call(proc, 3, "goto", {"url": f"http://127.0.0.1:{p1}/"})
        mcp_call(proc, 4, "click", {"selector": "#rlnk"})
        rd_req = [h for m, p, h in log2 if m == "GET" and p == "/from_redir"][-1]
        rd_low = {k.lower(): v for k, v in rd_req.items()}
        assert rd_low.get("sec-fetch-site") == "same-site", f"cross-port redirect SFS: {rd_low}"
        mcp_call(proc, 5, "goto", {"url": f"http://127.0.0.1:{p1}/"})
        mcp_call(proc, 6, "click", {"selector": "#chbtn"})
        ch_req = [h for m, p, h in log2 if m == "POST" and p == "/ch"][-1]
        ch_low = {k.lower(): v for k, v in ch_req.items()}
        assert ch_low.get("sec-fetch-site") == "cross-site", f"cross-host SFS: {ch_low}"
        assert "sid=cp68" not in ch_low.get("cookie", ""), f"cross-host leaked cookie: {ch_low}"
        print("[PASS] test_2_cross_port_same_site_and_ssr_beacon")
    finally:
        proc.terminate()
        srv1.shutdown()
        srv2.shutdown()


def test_3_doctor_v068_invariants():
    out = subprocess.check_output([BIN, "doctor"], text=True)
    doc = json.loads(out)
    assert doc.get("version") == "0.73.0", f"version: {doc.get('version')}"
    assert doc.get("mcp_tools") == 83, f"mcp_tools: {doc.get('mcp_tools')}"
    assert doc.get("js_jit") == "off", f"js_jit_default: {doc.get('js_jit_default')}"
    assert "cdp" not in out.lower(), "CDP string found in doctor output"
    print("[PASS] test_3_doctor_v068_invariants")


if __name__ == "__main__":
    test_1_serializer_multiselect_tree_order_image_xy()
    test_2_cross_port_same_site_and_ssr_beacon()
    test_3_doctor_v068_invariants()
    print("ALL v0.73.0 REGRESSION TESTS PASSED")
