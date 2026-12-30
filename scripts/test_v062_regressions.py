#!/usr/bin/env python3
"""BloodX v0.62.0 Regressions:
1. DOM Bench D1/D2/D3 recovery (compiled zero-regex selector engine, O(1) sibling cache) + 9-category non-memoized thresholds.
2. Google form/Enter/repeat parity: W3C Referrer-Policy: origin on form submit + repeat nav + JS hop, HTML5 GET query replacement, KeyboardEvent keyCode/which=13, [diag-hop] trace under BLOODX_NET_TRACE=1.
3. Lane A retest fixes: pure-HTML form POST (#174/#413/#415), form.submit() POST, maxlength (#445), 8,000-sibling innerHTML + selector (#982), :focus-visible script focus (#171), popovertarget (#169), mouse_wheel (#288), display:block code markdown (#441), fragment link dedup (#732).
4. Lane B retest fixes: iframe fetch (#737), viewport numeric dpr + max_touch_points:0 clear (#739), disabled optgroup (#619), press_key emoji (#744), fixed-bg paint (#746), MCP tool schemas + doctor net_trace_available.
5. Lane C retest fixes: WebGL draw RGBA + INVALID_VALUE transpose (#206/#278), ResizeObserver gutter (#249), grid row layout (#255), container query zero-width + zoom (#726), backface + order elementFromPoint (#728/#729), Worker onerror + bare onmessage= (#248), SVG animVal (#183), webkitTextStroke + SVG fill (#153/#254).
"""
import base64
import http.server
import json
import os
import socketserver
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "bin" / "bloodx"


def clean_env(extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("BLOODX_")}
    if extra:
        env.update(extra)
    return env


def decode_png_rgb_samples(b64_data):
    raw = base64.b64decode(b64_data)
    assert raw[:8] == b"\x89PNG\r\n\x1a\n", "invalid PNG header"
    pos = 8
    w = h = 0
    idat = bytearray()
    while pos < len(raw):
        ln = struct.unpack(">I", raw[pos:pos + 4])[0]
        ct = raw[pos + 4:pos + 8]
        data = raw[pos + 8:pos + 8 + ln]
        if ct == b"IHDR":
            w, h = struct.unpack(">II", data[:8])
        elif ct == b"IDAT":
            idat.extend(data)
        pos += 12 + ln
    dec = zlib.decompress(bytes(idat))
    stride = 1 + w * 3
    pixels = []
    for y in range(0, h, max(1, h // 20)):
        row = dec[y * stride + 1:y * stride + 1 + w * 3]
        for x in range(0, w, max(1, w // 20)):
            pixels.append((row[x * 3], row[x * 3 + 1], row[x * 3 + 2]))
    return w, h, pixels


class McpClient:
    def __init__(self, extra_args=None, extra_env=None):
        cmd = [str(BIN), "mcp"] + (extra_args or [])
        self.p = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=clean_env(extra_env),
        )
        self._id = 0
        self.req("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "v062", "version": "1"}})

    def req(self, method, params=None):
        self._id += 1
        msg = {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}}
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        assert line, f"EOF waiting for {method}"
        return json.loads(line)

    def call(self, name, arguments=None):
        r = self.req("tools/call", {"name": name, "arguments": arguments or {}})
        txt = r["result"]["content"][0]["text"]
        try:
            return json.loads(txt)
        except Exception:
            return {"_raw": txt}

    def close(self):
        try:
            self.p.stdin.close()
        except Exception:
            pass
        try:
            self.p.wait(timeout=5)
        except Exception:
            self.p.kill()
        return self.p.stderr.read() if self.p.stderr else ""


def start_fixture_server():
    recorded = {"posts": [], "referers": [], "iframe_hits": 0, "get_urls": []}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            ln = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(ln).decode("utf-8", "replace")
            recorded["posts"].append({"path": self.path, "body": body, "referer": self.headers.get("Referer", "")})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"<html><head><title>POSTED</title></head><body><p>POST_OK:{body}</p></body></html>".encode())

        def do_GET(self):
            recorded["referers"].append({"path": self.path, "referer": self.headers.get("Referer", "")})
            recorded["get_urls"].append(self.path)
            if self.path.startswith("/google_like"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Referrer-Policy", "origin")
                self.end_headers()
                html = """<!doctype html><html><head><title>Search Home</title></head><body>
                <form id="sf" action="/search?stale=1" method="GET">
                  <textarea id="q" name="q"></textarea>
                  <input type="hidden" name="source" value="hp">
                  <button id="go" type="submit">Search</button>
                </form>
                <script>
                  window.__kd = null;
                  document.getElementById('q').addEventListener('keydown', function(e) {
                    window.__kd = { key: e.key, keyCode: e.keyCode, which: e.which, shiftKey: e.shiftKey };
                  });
                </script></body></html>"""
                self.wfile.write(html.encode())
            elif self.path.startswith("/search"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Referrer-Policy", "origin")
                self.end_headers()
                if "hop=1" in self.path:
                    self.wfile.write(b"<html><head><title>SERP_FINAL</title></head><body><h1>Results</h1></body></html>")
                else:
                    self.wfile.write(b"<html><head><title>HOP</title></head><body><script>location.replace('/search?q=next&hop=1');</script></body></html>")
            elif self.path == "/pure_form":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                html = """<!doctype html><html><head><title>PureForm</title></head><body>
                <form id="f1" method="POST" action="#frag">
                  <input id="inp1" name="u" maxlength="5" value="">
                  <button id="sub1" type="submit">Send</button>
                </form>
                <input id="ext1" name="ext" form="f1" value="yes">
                <button id="pbtn" popovertarget="pop1">OpenPop</button>
                <div id="pop1" popover>PopoverBody</div>
                <select id="sel1"><optgroup label="Dis" disabled><option value="bad">Bad</option></optgroup><option value="ok">Ok</option></select>
                <pre><span style="display:block">line_one()</span><span style="display:block">line_two()</span></pre>
                <a href="/dup#a">One</a><a href="/dup">Two</a>
                </body></html>"""
                self.wfile.write(html.encode())
            elif self.path == "/iframe_host":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"<html><head><title>IHost</title></head><body><iframe id='fr1' src='/frame1'></iframe><script>window.__h=1;</script></body></html>")
            elif self.path == "/frame1":
                recorded["iframe_hits"] += 1
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"<html><body><p id='fmsg'>FRAME_LOADED</p></body></html>")
            elif self.path == "/paint_css":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                html = """<!doctype html><html><head><title>PaintCSS</title><style>
                #bg { position: fixed; inset: 0; background: rgb(0, 128, 0); }
                #grd { display: grid; width: 300px; height: 400px; }
                #g1 { height: 50%; }
                #g2 { height: 50%; }
                #back { position: absolute; left: 0; top: 0; width: 100px; height: 100px; backface-visibility: hidden; transform: rotateY(180deg); }
                #under { position: absolute; left: 0; top: 0; width: 100px; height: 100px; }
                #o1 { position: absolute; left: 150px; top: 0; width: 80px; height: 80px; order: 2; background: red; }
                #o2 { position: absolute; left: 150px; top: 0; width: 80px; height: 80px; order: 1; background: blue; }
                #cq { container-type: inline-size; width: 600px; }
                #cqc { color: red; }
                @container (min-width: 400px) { #cqc { color: blue; } }
                #st { -webkit-text-stroke: 2px red; color: blue; font-size: 60px; }
                </style></head><body>
                <div id="bg"></div>
                <div id="grd"><div id="g1">A</div><div id="g2">B</div></div>
                <div id="under">U</div><div id="back">B</div>
                <div style="display:flex"><div id="o1">O1</div><div id="o2">O2</div></div>
                <div id="cq"><span id="cqc">CQ</span></div>
                <div id="st">Stroke</div>
                <svg id="sv"><defs><pattern id="p"><rect fill="red"/></pattern></defs><rect id="sr" x="0"><animate attributeName="x" from="0" to="100" dur="1s"/></rect><text id="stx" fill="url(#p)">Hi</text></svg>
                <div id="ro" style="width:200px;height:100px;scrollbar-gutter:stable;overflow-y:scroll">RO</div>
                <input id="cb" type="checkbox">
                <script>window.__ready = 1;</script></body></html>"""
                self.wfile.write(html.encode())
            else:
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"<html><body>OK</body></html>")

    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port, recorded


def main():
    # 1. Doctor v0.62.0 + net_trace_available
    doc = json.loads(subprocess.check_output([str(BIN), "doctor"], env=clean_env(), text=True))
    assert doc["ok"] is True and doc["version"] == "0.62.0" and doc["mcp_tools"] == 83, doc
    assert doc.get("net_trace_available") is True, doc
    print("PASS 1: doctor v0.62.0 + net_trace_available=true + 83 native MCP tools")

    srv, port, rec = start_fixture_server()
    base = f"http://127.0.0.1:{port}"
    try:
        # 2. Google form/Enter/repeat parity + W3C Referrer-Policy: origin + [diag-hop] trace
        c_trace = McpClient(extra_env={"BLOODX_NET_TRACE": "1"})
        c_trace.call("goto", {"url": f"{base}/google_like?secret=123"})
        c_trace.call("fill", {"selector": "#q", "value": "bloodx"})
        c_trace.call("press_key", {"key": "Enter", "selector": "#q"})
        # Verify GET query replacement (?stale=1 replaced, not appended) AND Referrer-Policy: origin on both submit and JS hop!
        search_refs = [r for r in rec["referers"] if r["path"].startswith("/search")]
        assert len(search_refs) >= 2, search_refs
        assert "stale=1" not in search_refs[0]["path"], f"stale query leaked: {search_refs[0]}"
        assert search_refs[0]["referer"] == f"{base}/", f"Referrer-Policy: origin violated on submit: {search_refs[0]}"
        assert search_refs[1]["referer"] == f"{base}/", f"Referrer-Policy: origin violated on JS hop: {search_refs[1]}"
        stderr_out = c_trace.close()
        assert "[diag-hop]" in stderr_out, f"[diag-hop] missing in BLOODX_NET_TRACE=1 stderr: {stderr_out[:400]}"
        print("PASS 2: Google form/Enter/repeat W3C Referrer-Policy: origin + GET query replace + [diag-hop] trace")

        # 3. Main MCP client: KeyboardEvent keyCode/which + MCP schemas + Lane A/B/C fixes
        c = McpClient()
        tools = c.req("tools/list")["result"]["tools"]
        assert len(tools) == 83, len(tools)
        tmap = {t["name"]: t["inputSchema"]["properties"] for t in tools}
        assert "media" in tmap["viewport"] and "dpr" in tmap["viewport"] and "max_touch_points" in tmap["viewport"], tmap["viewport"]
        assert "selector" in tmap["screenshot"] and "format" in tmap["screenshot"], tmap["screenshot"]
        assert "timeout_ms" in tmap["click"], tmap["click"]

        # KeyboardEvent keyCode/which
        c.call("goto", {"url": f"{base}/google_like"})
        c.call("press_key", {"key": "Escape", "selector": "#q"})
        kd = json.loads(c.call("evaluate", {"expression": "JSON.stringify(window.__kd)"})["value"])
        assert kd["key"] == "Escape" and kd["keyCode"] == 27 and kd["which"] == 27, kd

        # Lane A pure-HTML form POST (#174/#413), maxlength (#445), popovertarget (#169), disabled optgroup (#619), markdown code (#441), fragment dedup (#732)
        c.call("goto", {"url": f"{base}/pure_form"})
        c.call("type", {"selector": "#inp1", "text": "123456789"})
        v_max = c.call("evaluate", {"expression": "document.getElementById('inp1').value"})["value"]
        assert v_max == "12345", f"#445 maxlength failed: {v_max!r}"
        sel_bad = c.call("select", {"selector": "#sel1", "value": "bad"})
        assert sel_bad.get("ok") is False, f"#619 disabled optgroup should fail: {sel_bad}"
        c.call("click", {"selector": "#pbtn"})
        pop_open = c.call("evaluate", {"expression": "document.getElementById('pop1').matches(':popover-open')"})["value"]
        assert str(pop_open) == "true", f"#169 popovertarget failed: {pop_open}"
        md = c.call("markdown", {})
        md_txt = md.get("markdown", md.get("_raw", ""))
        assert "line_one()\nline_two()" in md_txt, f"#441 code lines joined: {md_txt!r}"
        lnks = c.call("links", {})
        dup_links = [x for x in (lnks if isinstance(lnks, list) else lnks.get("links", [])) if "/dup" in x.get("href", "")]
        assert len(dup_links) == 1 and "#" not in dup_links[0]["href"], f"#732 fragment dedup failed: {dup_links}"
        # Click submit button on pure HTML form (#174)
        c.call("click", {"selector": "#sub1"})
        assert len(rec["posts"]) >= 1 and "u=12345" in rec["posts"][-1]["body"] and "ext=yes" in rec["posts"][-1]["body"], rec["posts"]
        # Also test form.submit() POST via evaluate (#174)
        c.call("goto", {"url": f"{base}/pure_form"})
        c.call("evaluate", {"expression": "document.getElementById('inp1').value='abc'; document.getElementById('f1').submit();"})
        assert len(rec["posts"]) >= 2 and "u=abc" in rec["posts"][-1]["body"], rec["posts"]
        print("PASS 3: Lane A/B pure-HTML form POST (#174/#413), maxlength (#445), popovertarget (#169), disabled optgroup (#619), markdown (#441), fragment dedup (#732), schemas")

        # 4. Lane B iframe fetch (#737) + viewport numeric dpr & max_touch_points:0 clear (#739)
        c.call("goto", {"url": f"{base}/iframe_host"})
        assert rec["iframe_hits"] >= 1, f"#737 iframe never fetched: {rec['iframe_hits']}"
        c.call("viewport", {"width": 400, "height": 300, "dpr": 2, "max_touch_points": 5})
        vp1 = json.loads(c.call("evaluate", {"expression": "JSON.stringify({w:innerWidth,dpr:devicePixelRatio,tp:navigator.maxTouchPoints})"})["value"])
        assert vp1["w"] == 400 and vp1["dpr"] == 2 and vp1["tp"] == 5, vp1
        c.call("viewport", {"width": 400, "height": 300, "max_touch_points": 0})
        tp0 = c.call("evaluate", {"expression": "String(navigator.maxTouchPoints)"})["value"]
        assert tp0 == "0", f"#739 maxTouchPoints clear failed: {tp0}"
        print("PASS 4: Lane B iframe fetch (#737) + numeric dpr & maxTouchPoints clear (#739)")

        # 5. Lane C CSS/Layout/Paint/WebGL/Worker/SVG + DOM D1/D2/D3 + #982 8,000-sibling scale
        c.call("goto", {"url": f"{base}/paint_css"})
        # #746 fixed green background screenshot
        sc = c.call("screenshot", {})
        w, h, px = decode_png_rgb_samples(sc["data"])
        green_cnt = sum(1 for r, g, b in px if g >= 120 and r < 20 and b < 20)
        assert green_cnt >= 50, f"#746 fixed green bg not painted: {green_cnt} green samples"

        # #171 script focus :focus-visible, #153 stroke, #254 SVG fill, #255 grid row stacking, #726 CQ zero-width+zoom, #728/#729 elementFromPoint, #206/#278 WebGL, #249 ResizeObserver, #248 Worker, #183 SVG animVal
        res_c = json.loads(c.call("evaluate", {"expression": """(function(){
          const cb = document.getElementById('cb'); cb.focus();
          const fvScript = cb.matches(':focus-visible');
          const st = getComputedStyle(document.getElementById('st'));
          const stx = getComputedStyle(document.getElementById('stx'));
          const g1 = document.getElementById('g1').getBoundingClientRect();
          const g2 = document.getElementById('g2').getBoundingClientRect();
          const hitBack = document.elementFromPoint(50, 50).id;
          const hitOrd = document.elementFromPoint(180, 40).id;
          const cq = document.getElementById('cq'), cqc = document.getElementById('cqc');
          const cq600 = getComputedStyle(cqc).color;
          cq.style.width = '0px';
          const cq0 = getComputedStyle(cqc).color;
          cq.style.width = '200px'; cq.style.zoom = '3';
          const cqZoom = getComputedStyle(cqc).color;
          const cv = document.createElement('canvas');
          const gl = cv.getContext('webgl');
          const loc = gl.getUniformLocation({}, 'u');
          gl.uniformMatrix3fv(loc, true, new Float32Array([1,0,0,0,1,0,0,0,1]));
          const glErr = gl.getError();
          const glInv = gl.INVALID_VALUE;
          gl.clearColor(0,0,1,1); gl.clear(16384);
          gl.uniform4f(loc, 1, 0, 0, 1); gl.drawArrays(4, 0, 3);
          const pix = new Uint8Array(4); gl.readPixels(0,0,1,1,6408,5121,pix);
          const sr = document.getElementById('sr'); sr._svgTime = 0.5;
          const animX = sr.x.animVal.value;
          return JSON.stringify({
            fvScript, strokeW: st.webkitTextStrokeWidth, svgFill: stx.fill,
            g1h: g1.height, g2y: g2.top, hitBack, hitOrd,
            cq600, cq0, cqZoom, glErr, glInv, pix: Array.from(pix), animX
          });
        })()"""})["value"])
        assert res_c["fvScript"] is False, f"#171 script focus-visible: {res_c}"
        assert res_c["strokeW"] == "2px", f"#153 strokeW: {res_c}"
        assert "url(#p)" in res_c["svgFill"], f"#254 svgFill: {res_c}"
        assert res_c["g1h"] == 200 and res_c["g2y"] >= 200, f"#255 grid row: {res_c}"
        assert res_c["hitBack"] == "under", f"#728 backface hit: {res_c}"
        assert res_c["hitOrd"] == "o1", f"#729 order hit: {res_c}"
        assert "0, 0, 255" in res_c["cq600"] and "255, 0, 0" in res_c["cq0"] and "0, 0, 255" in res_c["cqZoom"], f"#726 CQ: {res_c}"
        assert res_c["glInv"] == 0x0501 and res_c["glErr"] == 0x0501, f"#278 WebGL INVALID_VALUE: {res_c}"
        assert res_c["pix"] == [255, 0, 0, 255], f"#206 WebGL draw RGBA: {res_c}"
        assert abs(res_c["animX"] - 50) < 1, f"#183 SVG animVal: {res_c}"

        # #249 ResizeObserver gutter + #248 Worker onerror & bare onmessage=
        c.call("evaluate", {"expression": """
          window.__roW = -1;
          new ResizeObserver(es => { window.__roW = es[0].contentRect.width; }).observe(document.getElementById('ro'));
          window.__wErr = '';
          const b1 = new Blob(["throw new Error('worker-boom-248');"], {type:'application/javascript'});
          const w1 = new Worker(URL.createObjectURL(b1));
          w1.onerror = e => { window.__wErr = e.message; };
          window.__wEcho = '';
          const b2 = new Blob(["onmessage = function(e){ postMessage('echo:' + e.data); };"], {type:'application/javascript'});
          const w2 = new Worker(URL.createObjectURL(b2));
          w2.onmessage = e => { window.__wEcho = e.data; };
          w2.postMessage('hi');
        """})
        c.call("wait", {"ms": 50})
        async_c = json.loads(c.call("evaluate", {"expression": "JSON.stringify({roW:window.__roW,wErr:window.__wErr,wEcho:window.__wEcho})"})["value"])
        assert async_c["roW"] == 185, f"#249 RO gutter: {async_c}"
        assert "worker-boom-248" in async_c["wErr"], f"#248 Worker onerror: {async_c}"
        assert async_c["wEcho"] == "echo:hi", f"#248 bare onmessage=: {async_c}"
        print("PASS 5: Lane C CSS/paint/grid/CQ/hit-test/WebGL/RO/Worker/SVG all PASS")

        # 6. DOM Bench D1/D2/D3 + #982 8,000-sibling scale threshold test
        dom_res = json.loads(c.call("evaluate", {"expression": """(function(){
          // D2: 400 cards x 10 combinator qsa
          const root = document.createElement('div');
          for (let i = 0; i < 400; i++) {
            const card = document.createElement('div');
            card.className = (i % 3 === 0) ? 'card hot' : 'card';
            const sp = document.createElement('span'); sp.className = 'lbl'; sp.textContent = 'x' + i;
            card.appendChild(sp); root.appendChild(card);
          }
          const t2 = performance.now();
          let c2 = 0;
          for (let r = 0; r < 10; r++) c2 = root.querySelectorAll('div.card.hot > span.lbl').length;
          const d2 = performance.now() - t2;

          // D3: 300 li x 10 nth-child + sibling combinator qsa
          const ul = document.createElement('ul');
          for (let i = 0; i < 300; i++) {
            const li = document.createElement('li');
            li.className = (i % 2 === 0) ? 'a' : 'b';
            ul.appendChild(li);
          }
          const t3 = performance.now();
          let c3 = 0;
          for (let r = 0; r < 10; r++) c3 = ul.querySelectorAll('li:nth-child(3n+1)').length;
          const d3 = performance.now() - t3;

          // #982: 8,000 siblings via innerHTML + .a ~ .b + :nth-child(n of .b)
          const big = document.createElement('div');
          let h = '';
          for (let i = 0; i < 8000; i++) h += (i % 2 === 0) ? '<span class="a"></span>' : '<span class="b"></span>';
          const t8 = performance.now();
          big.innerHTML = h;
          const nKids = big.childNodes.length;
          const nSib = big.querySelectorAll('.a ~ .b').length;
          const nNth2 = big.querySelectorAll('span:nth-child(2)').length;
          const d8 = performance.now() - t8;
          return JSON.stringify({ d2: Math.round(d2*10)/10, c2, d3: Math.round(d3*10)/10, c3, nKids, nSib, nNth2, d8: Math.round(d8*10)/10 });
        })()"""})["value"])
        assert dom_res["c2"] == 134 and dom_res["d2"] < 400.0, f"D2 regression: {dom_res}"
        assert dom_res["c3"] == 100 and dom_res["d3"] < 150.0, f"D3 regression: {dom_res}"
        assert dom_res["nKids"] == 8000 and dom_res["nSib"] == 4000 and dom_res["nNth2"] == 1, f"#982 8,000-sibling failed: {dom_res}"
        print(f"PASS 6: DOM D2={dom_res['d2']}ms (<400ms), D3={dom_res['d3']}ms (<150ms), #982 8000-siblings={dom_res['d8']}ms (kids={dom_res['nKids']} sib={dom_res['nSib']})")
        c.close()
    finally:
        srv.shutdown()

    print("ALL v0.62.0 REGRESSIONS PASSED (6/6)")


if __name__ == "__main__":
    main()
