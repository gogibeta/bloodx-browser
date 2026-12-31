#!/usr/bin/env python3
"""BloodX v0.65.0 Regressions: Lane B (50 closed issues) + Servo/Moli Google parity."""
import base64
import http.server
import json
import os
import socketserver
import struct
import subprocess
import threading
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = str(ROOT / "bin" / "bloodx")


class LaneBHandler(http.server.BaseHTTPRequestHandler):
    seen_referers = []
    seen_proxy_reqs = []

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        ref = self.headers.get("Referer", "")
        self.seen_referers.append((self.path, ref))
        # Handle HTTP proxy absolute-URI requests (GET http://127.0.0.1:.../proxy-target)
        if self.path.startswith("http://"):
            self.seen_proxy_reqs.append((self.path, self.headers.get("Proxy-Authorization", "")))
            body = b"<html><head><title>Proxied OK</title></head><body>PROXIED_BODY_OK</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/nav":
            body = b"<html><head><title>NavPage</title></head><body><h1 id='h'>Hello Nav</h1><p>Body text here</p></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/csp-block":
            body = b"<html><head><title>CSP</title></head><body><div id='out'>safe</div><script>document.getElementById('out').textContent='PWNED';</script></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Security-Policy", "script-src 'none'; worker-src 'none'")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/csp-redir":
            self.send_response(302)
            self.send_header("Location", "/csp-dest")
            self.send_header("Content-Security-Policy", "script-src 'none'")
            self.end_headers()
            return

        if self.path == "/csp-dest":
            body = b"<html><head><title>CSPDest</title></head><body><div id='out'>ok</div><script>document.getElementById('out').textContent='RAN';</script></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/referrer-meta":
            body = b'<html><head><meta name="referrer" content="no-referrer"><title>RefMeta</title></head><body><a id="lnk" href="/ref-dest">go</a><a id="nr" rel="noreferrer" href="/ref-dest2">go2</a></body></html>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path in ("/ref-dest", "/ref-dest2"):
            body = f"<html><head><title>RefDest</title></head><body>REF={ref}</body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/api/data":
            body = b'{"hello":"world","n":42}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", "srv_ck=from_api; Path=/")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/fetch-page":
            body = b"""<html><head><title>FetchPage</title></head><body>
            <div id="res">loading</div>
            <script>fetch('/api/data').then(r=>r.text()).then(t=>{document.getElementById('res').textContent=t;});</script>
            </body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/forms":
            body = b"""<html><head><title>Forms</title></head><body>
            <input id="inp" type="text" value="">
            <select id="sel">
              <option value="a">A</option>
              <optgroup label="DisabledGroup" disabled>
                <option value="b">B</option>
              </optgroup>
              <option value="c" disabled>C</option>
              <option value="d">D</option>
            </select>
            <div id="box" style="width:100px;height:40px;transform:translate(50px, 25px);">Box</div>
            <button id="delayed_btn" style="display:none">Delayed</button>
            <script>setTimeout(()=>{const el=document.createElement('button');el.id='late_btn';el.textContent='Late';document.body.appendChild(el);}, 120);</script>
            </body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/iframe-host":
            body = b"""<html><head><title>HostTitle</title></head><body>
            <iframe id="f1" srcdoc="<title>ChildTitle</title><body><p>ChildBody</p></body>"></iframe>
            <iframe id="f2" sandbox="allow-scripts" srcdoc="<script>try{document.cookie='x=1';parent.postMessage('LEAK','*');}catch(e){parent.postMessage('BLOCKED:'+e.name,'*');}</script>"></iframe>
            <div id="msg"></div>
            <script>
              window.__msgs=[];
              window.addEventListener('message', e=>{ window.__msgs.push(e.data); document.getElementById('msg').textContent = window.__msgs.join(','); });
              // Trigger srcdoc load
              const _d1 = document.getElementById('f1').contentDocument;
              const _d2 = document.getElementById('f2').contentDocument;
              window.__f1_title = _d1 ? _d1.title : 'none';
            </script>
            </body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/paint":
            body = b"""<html><head><title>Paint</title></head>
            <body style="background-color:#ff0000;height:2000px;margin:0;">
              <div id="hdr" style="position:fixed;top:0;left:0;width:400px;height:60px;background-color:#0000ff;">Fixed</div>
              <div id="card" style="position:absolute;top:100px;left:20px;width:120px;height:80px;background-color:#00ff00;">GreenCard</div>
            </body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/storage":
            body = b"""<html><head><title>Storage</title></head><body>
            <div id="s" style="height:2000px;">Storage</div>
            </body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_response(404)
        self.end_headers()


class McpClient:
    def __init__(self, extra_env=None):
        env = os.environ.copy()
        for k in list(env.keys()):
            if k.startswith("BLOODX_"):
                del env[k]
        if extra_env:
            env.update(extra_env)
        self.proc = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        self._id = 0
        self.rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})

    def rpc(self, method, params):
        self._id += 1
        req = {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params}
        self.proc.stdin.write(json.dumps(req) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        assert line, f"EOF on {method}: stderr={self.proc.stderr.read()}"
        return json.loads(line)

    def call(self, name, args=None):
        r = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        txt = r["result"]["content"][0]["text"]
        return json.loads(txt)

    def close(self):
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        self.proc.terminate()
        self.proc.wait(timeout=5)


def png_dims_and_pixel(b64_str, px=0, py=0):
    raw = base64.b64decode(b64_str)
    assert raw[:8] == b"\x89PNG\r\n\x1a\n", "Not a PNG"
    w, h = struct.unpack(">II", raw[16:24])
    # Collect IDAT chunks
    pos = 8
    idat = bytearray()
    while pos < len(raw):
        ln = struct.unpack(">I", raw[pos:pos+4])[0]
        ctype = raw[pos+4:pos+8]
        if ctype == b"IDAT":
            idat.extend(raw[pos+8:pos+8+ln])
        pos += 12 + ln
    dec = zlib.decompress(bytes(idat))
    stride = 1 + w * 3
    row = dec[py * stride + 1 : (py + 1) * stride]
    return w, h, (row[px*3], row[px*3+1], row[px*3+2])


def main():
    httpd = socketserver.TCPServer(("127.0.0.1", 0), LaneBHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"

    mcp = McpClient()
    try:
        # 1. #150 PerformanceNavigationTiming non-zero + #664 extract returns text + Servo window.navigation
        r = mcp.call("goto", {"url": f"{base}/nav"})
        assert r["ok"], r
        ev = mcp.call("eval", {"script": "JSON.stringify({nav: performance.getEntriesByType('navigation')[0].duration, loadEnd: performance.timing.loadEventEnd, hasNavApi: typeof window.navigation === 'object' && typeof window.navigation.currentEntry === 'object'})"})
        d = json.loads(ev["value"])
        assert d["nav"] > 0 and d["loadEnd"] > 0 and d["hasNavApi"], d
        ex = mcp.call("extract", {})
        assert ex["ok"] and "Hello Nav" in ex.get("text", ""), ex
        print("PASS 1: #150 navigation timing, #664 extract text, Servo window.navigation")

        # 2. #690 CSP script-src 'none' + #262 Worker CSP + #669 WebAssembly CSP + #263 document.domain PSL
        r = mcp.call("goto", {"url": f"{base}/csp-block"})
        assert r["ok"], r
        ev = mcp.call("eval", {"script": """(async()=>{
          const out = document.getElementById('out').textContent;
          let domErr = '';
          try { document.domain = 'co.uk'; } catch(e) { domErr = e.name; }
          let wasmErr = '';
          try { await WebAssembly.compile(new Uint8Array([0,97,115,109,1,0,0,0])); } catch(e) { wasmErr = String(e); }
          let wErr = false;
          const b = URL.createObjectURL(new Blob(['postMessage(1)'],{type:'text/javascript'}));
          const wk = new Worker(b);
          await new Promise(res => { wk.onerror = () => { wErr = true; res(); }; setTimeout(res, 30); });
          return JSON.stringify({out, domErr, wasmBlocked: wasmErr.length > 0, workerBlocked: wErr});
        })()"""})
        # Note: eval is sync unless awaited; run sync checks directly
        ev2 = mcp.call("eval", {"script": """(()=>{
          const out = document.getElementById('out').textContent;
          let domErr = '';
          try { document.domain = 'co.uk'; } catch(e) { domErr = e.name; }
          let domIpErr = '';
          try { document.domain = '127.0.0.1'; } catch(e) { domIpErr = e.name; }
          let wasmErr = '';
          try { new WebAssembly.Module(new Uint8Array([0,97,115,109,1,0,0,0])); } catch(e) { wasmErr = String(e); }
          const b = URL.createObjectURL(new Blob(['postMessage(1)'],{type:'text/javascript'}));
          const wk = new Worker(b);
          return JSON.stringify({out, domErr, domIpErr, wasmBlocked: wasmErr.length > 0, workerTerm: wk._terminated === true});
        })()"""})
        d2 = json.loads(ev2["value"])
        assert d2["out"] == "safe" and d2["domErr"] == "SecurityError" and d2["domIpErr"] == "SecurityError" and d2["wasmBlocked"] and d2["workerTerm"], d2
        # Also redirect CSP preservation (#690)
        r_red = mcp.call("goto", {"url": f"{base}/csp-redir"})
        assert r_red["ok"], r_red
        ev_red = mcp.call("eval", {"script": "document.getElementById('out').textContent"})
        assert ev_red["value"] == "ok", ev_red
        print("PASS 2: #690 CSP (+redirect), #262 Worker CSP, #669 WASM CSP, #263 document.domain PSL")

        # 3. #700 Referrer-Policy meta no-referrer & rel=noreferrer
        LaneBHandler.seen_referers.clear()
        mcp.call("goto", {"url": f"{base}/referrer-meta"})
        mcp.call("click", {"selector": "#lnk"})
        ref1 = [r for p, r in LaneBHandler.seen_referers if p == "/ref-dest"]
        assert ref1 and ref1[-1] == "", f"expected empty referer, got {ref1}"
        mcp.call("goto", {"url": f"{base}/referrer-meta"})
        mcp.call("click", {"selector": "#nr"})
        ref2 = [r for p, r in LaneBHandler.seen_referers if p == "/ref-dest2"]
        assert ref2 and ref2[-1] == "", f"expected empty noreferrer, got {ref2}"
        print("PASS 3: #700 Referrer-Policy meta + rel=noreferrer")

        # 4. #743 network_body + network_responses + Servo cookieGen sync
        mcp.call("goto", {"url": f"{base}/fetch-page"})
        nb = mcp.call("network_body", {"url": "/api/data"})
        assert nb["ok"] and '"hello":"world"' in nb.get("body", ""), nb
        nr = mcp.call("network_responses", {})
        assert (isinstance(nr, list) and len(nr) >= 1) or (isinstance(nr, dict) and nr.get("ok") and (nr.get("count", 0) >= 1 or len(nr.get("responses", [])) >= 1)), nr
        cg = mcp.call("eval", {"script": "JSON.stringify({gen: globalThis.__bx_internal_state.cookieGen, ck: document.cookie})"})
        cgd = json.loads(cg["value"])
        assert cgd["gen"] >= 1 and "srv_ck=from_api" in cgd["ck"], cgd
        print("PASS 4: #743 network_body/responses + Servo DocumentCookieFacade cookieGen")

        # 5. #619 disabled optgroup, #744 emoji press_key, #502/#739 viewport/transform/matchMedia, #432 wait timeout, #958 action timeout_ms
        mcp.call("goto", {"url": f"{base}/forms"})
        sel_bad = mcp.call("select", {"selector": "#sel", "value": "b"})
        assert sel_bad["ok"] is False and sel_bad.get("error") == "OPTION_DISABLED", sel_bad
        sel_ok = mcp.call("select", {"selector": "#sel", "value": "d"})
        assert sel_ok["ok"] is True and (sel_ok.get("value") == "d" or sel_ok.get("outcome", {}).get("value") == "d"), sel_ok
        mcp.call("click", {"selector": "#inp"})
        mcp.call("press_key", {"key": "😀"})
        iv = mcp.call("eval", {"script": "document.getElementById('inp').value"})
        assert iv["value"] == "😀", iv
        # Transform bounding rect (#502)
        br = mcp.call("eval", {"script": "JSON.stringify(document.getElementById('box').getBoundingClientRect())"})
        brd = json.loads(br["value"])
        assert brd["left"] == 50 and brd["top"] == 25, brd
        # Viewport & media/color-scheme emulation + clearing (#502, #739)
        mcp.call("viewport", {"width": 640, "height": 480, "device_scale_factor": "2", "max_touch_points": 5, "media": "print", "color_scheme": "light"})
        vp1 = json.loads(mcp.call("eval", {"script": "JSON.stringify({w:innerWidth,h:innerHeight,dpr:devicePixelRatio,tp:navigator.maxTouchPoints,pr:matchMedia('print').matches,lt:matchMedia('(prefers-color-scheme: light)').matches})"})["value"])
        assert vp1 == {"w": 640, "h": 480, "dpr": 2, "tp": 5, "pr": True, "lt": True}, vp1
        mcp.call("viewport", {"width": 1024, "height": 768, "media": "", "color_scheme": ""})
        vp2 = json.loads(mcp.call("eval", {"script": "JSON.stringify({w:innerWidth,pr:matchMedia('print').matches,lt:matchMedia('(prefers-color-scheme: light)').matches})"})["value"])
        assert vp2 == {"w": 1024, "pr": False, "lt": False}, vp2
        # #432 wait timeout returns ok:false + WAIT_TIMEOUT
        wt = mcp.call("wait", {"selector": "#never_exists", "timeout_ms": 120})
        assert wt["ok"] is False and wt.get("error") == "WAIT_TIMEOUT", wt
        # #958 action timeout_ms polling waits for delayed element
        mcp.call("goto", {"url": f"{base}/forms"})
        clk_late = mcp.call("click", {"selector": "#late_btn", "timeout_ms": 1000})
        assert clk_late["ok"] is True, clk_late
        print("PASS 5: #619 disabled optgroup, #744 emoji press_key, #502/#739 viewport/media/transform, #432 wait, #958 action timeout")

        # 6. #678/#736/#737 iframe isolation, sandbox SecurityError + allow-scripts postMessage, hash-only goto
        mcp.call("goto", {"url": f"{base}/iframe-host"})
        ifd = json.loads(mcp.call("eval", {"script": "JSON.stringify({hostTitle: document.title, f1Title: window.__f1_title, msgs: window.__msgs})"})["value"])
        assert ifd["hostTitle"] == "HostTitle" and ifd["f1Title"] == "ChildTitle" and any("BLOCKED:SecurityError" in m for m in ifd["msgs"]), ifd
        # Hash-only navigation preserves iframe state without reload (#737)
        mcp.call("eval", {"script": "window.__keepMarker = 777;"})
        hg = mcp.call("goto", {"url": f"{base}/iframe-host#sec2"})
        assert hg["ok"] and hg.get("hash_only") is True, hg
        mk = mcp.call("eval", {"script": "JSON.stringify({m: window.__keepMarker, h: location.hash})"})
        assert json.loads(mk["value"]) == {"m": 777, "h": "#sec2"}, mk
        print("PASS 6: #678/#736/#737 iframe isolated title, sandbox SecurityError, hash-only goto")

        # 7. #251 scroll preservation on reload, #276 IndexedDB + Blob persistence across reload, #290/#412 cross-tab localStorage
        mcp.call("goto", {"url": f"{base}/storage"})
        mcp.call("eval", {"script": "window.scrollTo(0, 320); localStorage.setItem('k1', 'v1'); const req = indexedDB.open('db1', 1); req.onupgradeneeded = e => e.target.result.createObjectStore('st'); req.onsuccess = e => { const tx = e.target.result.transaction('st','readwrite'); tx.objectStore('st').put(new Blob(['blob-ok'],{type:'text/plain'}), 'b1'); };"})
        time.sleep(0.05)
        mcp.call("reload", {})
        sd = json.loads(mcp.call("eval", {"script": "JSON.stringify({sy: window.scrollY, ls: localStorage.getItem('k1')})"})["value"])
        assert sd["sy"] == 320 and sd["ls"] == "v1", sd
        # Verify IDB blob persisted after reload
        mcp.call("eval", {"script": "const r = indexedDB.open('db1', 1); r.onsuccess = e => { const g = e.target.result.transaction('st').objectStore('st').get('b1'); g.onsuccess = () => { window.__blobRes = g.result ? (g.result._bytes ? new TextDecoder().decode(g.result._bytes) : (g.result._text || 'blob')) : 'missing'; }; };"})
        time.sleep(0.05)
        br_idb = mcp.call("eval", {"script": "String(window.__blobRes || 'missing')"})
        assert br_idb["value"] == "blob-ok", br_idb
        # Cross-tab localStorage (#290, #412)
        t2 = mcp.call("new_tab", {"url": f"{base}/storage"})
        assert t2["ok"], t2
        ls2 = mcp.call("eval", {"script": "localStorage.getItem('k1')"})
        assert ls2["value"] == "v1", ls2
        print("PASS 7: #251 reload scroll, #276 IndexedDB+Blob reload, #290/#412 cross-tab localStorage")

        # 8. #307/#414/#733/#746/#824 pure-Blood CSS PNG screenshots (colors, viewport, full_page, fixed, crop, bad format)
        mcp.call("viewport", {"width": 400, "height": 300})
        mcp.call("goto", {"url": f"{base}/paint"})
        bad_fmt = mcp.call("screenshot", {"format": "jpeg"})
        assert bad_fmt["ok"] is False and bad_fmt.get("error") == "UNSUPPORTED_FORMAT", bad_fmt
        sc1 = mcp.call("screenshot", {})
        assert sc1["ok"] and sc1["width"] == 400 and sc1["height"] == 300, sc1
        w1, h1, px_fixed = png_dims_and_pixel(sc1["data"], 10, 10)
        _, _, px_card = png_dims_and_pixel(sc1["data"], 30, 110)
        _, _, px_bg = png_dims_and_pixel(sc1["data"], 350, 250)
        assert (w1, h1) == (400, 300), (w1, h1)
        assert px_fixed == (0, 0, 255), f"expected blue fixed header, got {px_fixed}"
        assert px_card == (0, 255, 0), f"expected green card, got {px_card}"
        assert px_bg == (255, 0, 0), f"expected red body bg, got {px_bg}"
        # Full page (#414, #824)
        sc_full = mcp.call("screenshot", {"full_page": True})
        assert sc_full["ok"] and sc_full["height"] >= 2000, sc_full
        # Selector crop (#307, #746)
        sc_crop = mcp.call("screenshot", {"selector": "#card"})
        assert sc_crop["ok"] and sc_crop["width"] == 120 and sc_crop["height"] == 80, sc_crop
        cw, ch, cpx = png_dims_and_pixel(sc_crop["data"], 10, 10)
        assert (cw, ch) == (120, 80) and cpx == (0, 255, 0), (cw, ch, cpx)
        print("PASS 8: #307/#414/#733/#746/#824 pure-Blood CSS PNG screenshots (RGB, viewport, full_page, fixed, crop, format error)")

        # 9. #22/#308 honest DNS error
        dns_bad = mcp.call("goto", {"url": "http://nonexistent-host-v061.invalid/"})
        assert dns_bad["ok"] is False and ("DNS" in str(dns_bad) or "NATIVE_FETCH" in str(dns_bad) or "NATIVE_HTTP" in str(dns_bad)), dns_bad
        print("PASS 9: #22/#308 honest DNS failure reporting")
    finally:
        mcp.close()

    # 10. #205 direct:// + #503 proxy password containing '='
    mcp_p = McpClient(extra_env={"BLOODX_PROXY": f"http://user:p=a=ss@127.0.0.1:{port}"})
    try:
        rp = mcp_p.call("goto", {"url": "http://example.test/proxy-target"})
        assert rp["ok"] and "Proxied OK" in rp.get("title", ""), rp
        assert LaneBHandler.seen_proxy_reqs, "Proxy request not observed"
        auth = LaneBHandler.seen_proxy_reqs[-1][1]
        assert auth.startswith("Basic "), auth
        decoded = base64.b64decode(auth.split(" ", 1)[1]).decode()
        assert decoded == "user:p=a=ss", f"password with '=' corrupted: {decoded!r}"
        print("PASS 10: #503 HTTP proxy + '=' in password auth")
    finally:
        mcp_p.close()

    mcp_d = McpClient(extra_env={"BLOODX_PROXY": "direct://"})
    try:
        rd = mcp_d.call("goto", {"url": f"{base}/nav"})
        assert rd["ok"] and "NavPage" in rd.get("title", ""), rd
        print("PASS 11: #205 direct:// proxy bypass")
    finally:
        mcp_d.close()

    httpd.shutdown()
    print("ALL v0.65.0 LANE B + SERVO PARITY REGRESSIONS PASSED (11/11)")


if __name__ == "__main__":
    main()
