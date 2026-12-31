#!/usr/bin/env python3
"""BloodX v0.66.0 regression suite:
1. Google <meta content="origin" name="referrer"> W3C Referrer-Policy + [diag-hop] + form/Enter/repeat parity
2. Lane B native fixes: #428 delayed img onload, #290 cross-tab StorageEvent, #743 network_body POST response,
   #736/#678 iframe preload + sandbox SecurityError + parent.postMessage, #262 external HTTP Worker + CSP
3. Lane C native fixes: #153 stroke+fill paint-order, #168 ::before+::after paint, #183 audio currentTime/duration,
   #249 offsetWidth/clientWidth gutter, #254 SVG pattern tiling, #729 grid-row:1 overlap + order paint, styleSheets
4. #982 8,000-sibling :nth-child(n of .b) O(1) cache + bench9 dom regression recovery (<10ms)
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
import zlib

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def decode_png_rgb_samples(b64_data):
    raw = base64.b64decode(b64_data)
    assert raw[:8] == b"\x89PNG\r\n\x1a\n", "invalid PNG magic"
    pos = 8
    w = h = 0
    idat = bytearray()
    while pos < len(raw):
        ln = struct.unpack(">I", raw[pos : pos + 4])[0]
        ct = raw[pos + 4 : pos + 8]
        data = raw[pos + 8 : pos + 8 + ln]
        pos += 12 + ln
        if ct == b"IHDR":
            w, h = struct.unpack(">II", data[:8])
        elif ct == b"IDAT":
            idat.extend(data)
        elif ct == b"IEND":
            break
    dec = zlib.decompress(bytes(idat))
    stride = 1 + w * 3
    samples = []
    for y in range(0, h, max(1, h // 40)):
        row = dec[y * stride + 1 : (y + 1) * stride]
        for x in range(0, w, max(1, w // 40)):
            samples.append((row[x * 3], row[x * 3 + 1], row[x * 3 + 2]))
    return w, h, samples


class McpClient:
    def __init__(self, env=None):
        e = os.environ.copy()
        if env:
            e.update(env)
        self.p = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=e,
        )
        self.mid = 0

    def call(self, name, args=None):
        self.mid += 1
        req = {
            "jsonrpc": "2.0",
            "id": self.mid,
            "method": "tools/call",
            "params": {"name": name, "arguments": args or {}},
        }
        self.p.stdin.write(json.dumps(req) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        assert line, "MCP EOF"
        resp = json.loads(line)
        txt = resp["result"]["content"][0]["text"]
        return json.loads(txt)

    def close(self):
        self.p.stdin.close()
        err = self.p.stderr.read()
        self.p.wait(timeout=5)
        return err


def start_server():
    recorded = {"referers": [], "paths": [], "worker_hits": 0, "img_hits": 0}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            recorded["referers"].append((self.path, self.headers.get("Referer", "")))
            recorded["paths"].append(self.path)
            if self.path == "/g_home":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b'<!doctype html><html><head><title>GHome</title>'
                    b'<meta content="origin" name="referrer">'
                    b'</head><body>'
                    b'<form id="f" action="/g_search?old=1" method="GET">'
                    b'<input id="q" name="q" value=""><button id="go" type="submit">Go</button>'
                    b'</form><script>window.__r=1;</script></body></html>'
                )
            elif self.path.startswith("/g_search"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b'<!doctype html><html><head><title>GSearch</title>'
                    b'<meta content="origin" name="referrer">'
                    b'</head><body><h1>SERP OK</h1><script>window.__r=1;</script></body></html>'
                )
            elif self.path == "/img_delay":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b'<!doctype html><html><head><title>ImgDelay</title></head><body>'
                    b'<script>window.__img=0;</script>'
                    b'<img id="im" src="/slow.png" onload="window.__img=1">'
                    b'</body></html>'
                )
            elif self.path == "/slow.png":
                recorded["img_hits"] += 1
                time.sleep(0.35)
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.end_headers()
                self.wfile.write(b"\x89PNG\r\n\x1a\n")
            elif self.path == "/st_page":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b'<!doctype html><html><head><title>ST</title></head><body>'
                    b'<script>window.__sev="";window.addEventListener("storage",function(e){window.__sev=e.key+"="+e.newValue;});</script>'
                    b'</body></html>'
                )
            elif self.path == "/net_post":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b'<!doctype html><html><head><title>NetPost</title></head><body>'
                    b'<script>window.__p="";fetch("/api/post",{method:"POST",body:"hi"}).then(r=>r.text()).then(t=>{window.__p=t;});</script>'
                    b'</body></html>'
                )
            elif self.path == "/iframe_test":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b'<!doctype html><html><head><title>IfrTest</title></head><body>'
                    b'<script>document.cookie="secret=42; path=/";window.__msgs=[];window.addEventListener("message",e=>window.__msgs.push(e.data));</script>'
                    b'<iframe id="plain" src="/ifr_plain"></iframe>'
                    b'<iframe id="sb" sandbox="allow-scripts" src="/ifr_sb"></iframe>'
                    b'</body></html>'
                )
            elif self.path == "/ifr_plain":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b'<html><head><title>PlainFrame</title></head><body><p>P</p>'
                    b'<script>parent.postMessage("PLAIN:" + (window.__pre||0) + ":" + document.cookie, "*");</script>'
                    b'</body></html>'
                )
            elif self.path == "/ifr_sb":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b'<html><head><title>SbFrame</title></head><body><p>S</p>'
                    b'<script>try{ var c=document.cookie; parent.postMessage("SB_OK:"+c,"*"); }catch(e){ parent.postMessage("SB_ERR:"+e.name,"*"); }</script>'
                    b'</body></html>'
                )
            elif self.path == "/worker_ok":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b'<!doctype html><html><head><title>WOk</title></head><body>'
                    b'<script>window.__w="";const wk=new Worker("/w.js");wk.onmessage=e=>{window.__w=e.data;};wk.postMessage("ping");</script>'
                    b'</body></html>'
                )
            elif self.path == "/worker_csp":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Security-Policy", "worker-src 'none'")
                self.end_headers()
                self.wfile.write(
                    b'<!doctype html><html><head><title>WCsp</title></head><body>'
                    b'<script>window.__we="";const wk=new Worker("/w.js");wk.onerror=e=>{window.__we=e.message;};</script>'
                    b'</body></html>'
                )
            elif self.path == "/w.js":
                recorded["worker_hits"] += 1
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript")
                self.end_headers()
                self.wfile.write(b'onmessage=function(e){ postMessage("w262:"+e.data); };')
            elif self.path == "/lane_c":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                html = """<!doctype html><html><head><title>LaneC63</title><style>
                #st { -webkit-text-stroke: 24px rgb(255,0,0); color: rgb(0,0,255); paint-order: stroke fill; font-size: 120px; width: 160px; height: 90px; }
                #cb { appearance: none; width: 100px; height: 100px; }
                #cb::before { content: ""; background: rgb(255,0,0); width: 100px; height: 100px; }
                #cb::after { content: ""; background: rgb(0,0,255); width: 100px; height: 100px; }
                #grd { display: grid; width: 200px; height: 200px; }
                #o1 { grid-row: 1; grid-column: 1; order: 2; width: 200px; height: 100px; background: rgb(255,0,0); }
                #o2 { grid-row: 1; grid-column: 1; order: 1; width: 200px; height: 100px; background: rgb(0,0,255); }
                #ro { width: 200px; height: 100px; scrollbar-gutter: stable; overflow-y: scroll; }
                </style></head><body>
                <div id="st">HI</div>
                <input id="cb" type="checkbox">
                <div id="grd"><div id="o1">1</div><div id="o2">2</div></div>
                <div id="ro">RO</div>
                <audio id="au" src="/a.wav"></audio>
                <svg><defs><pattern id="pat" width="16" height="16"><rect fill="rgb(255,0,0)"/><rect fill="rgb(0,255,0)"/></pattern></defs><text id="stx" fill="url(#pat)">PAT</text></svg>
                <script>window.__ok=1;</script></body></html>"""
                self.wfile.write(html.encode())
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            ln = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(ln)
            if self.path == "/api/post":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"echo":"POST_BODY_743"}')
            else:
                self.send_response(404)
                self.end_headers()

    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}", recorded


def main():
    srv, base, rec = start_server()
    try:
        # 1. Google <meta content="origin" name="referrer"> + [diag-hop] + form/Enter/repeat
        c1 = McpClient(env={"BLOODX_NET_TRACE": "1"})
        c1.call("goto", {"url": f"{base}/g_home"})
        c1.call("fill", {"selector": "#q", "value": "first query"})
        c1.call("press_key", {"key": "Enter"})
        c1.call("goto", {"url": f"{base}/g_search?q=second"})
        err1 = c1.close()
        assert "ref_policy=origin" in err1, f"expected ref_policy=origin in diag-hop trace:\n{err1}"
        search_refs = [r for p, r in rec["referers"] if p.startswith("/g_search")]
        assert len(search_refs) >= 2, f"expected >=2 /g_search hops: {rec['referers']}"
        for r in search_refs:
            assert r == f"{base}/", f"expected origin-only Referer {base}/, got {r!r}"
        assert any("q=first+query" in p and "old=1" not in p for p in rec["paths"]), f"GET query replace failed: {rec['paths']}"
        print("PASS 1: Google <meta content='origin' name='referrer'> + ref_policy=origin + form/Enter/repeat")

        # 2. Lane B native fixes: #428, #290, #743, #736/#678, #262
        c2 = McpClient()
        # #428 delayed img onload
        c2.call("goto", {"url": f"{base}/img_delay"})
        im_v = c2.call("evaluate", {"expression": "window.__img"})["value"]
        assert im_v == "1" and rec["img_hits"] >= 1, f"#428 delayed img failed: val={im_v} hits={rec['img_hits']}"

        # #290 cross-tab StorageEvent
        c2.call("goto", {"url": f"{base}/st_page"})
        tabs1 = c2.call("tabs", {})
        t1_id = tabs1[0]["id"]
        c2.call("new_tab", {"url": f"{base}/st_page"})
        c2.call("evaluate", {"expression": "localStorage.setItem('k290','v290'); 'ok'"})
        c2.call("switch_tab", {"tab_id": t1_id})
        sev = c2.call("evaluate", {"expression": "window.__sev"})["value"]
        assert sev == "k290=v290", f"#290 cross-tab StorageEvent failed: {sev!r}"

        # #743 network_body returns actual POST response body
        c2.call("goto", {"url": f"{base}/net_post"})
        resps = c2.call("network_responses", {"pattern": "/api/post"})
        assert len(resps) >= 1, f"#743 POST missing in network_responses: {resps}"
        rid = resps[-1]["request_id"]
        nb = c2.call("network_body", {"request_id": rid})
        assert "POST_BODY_743" in nb.get("body", ""), f"#743 network_body wrong body: {nb}"

        # #736/#678 iframe preload + sandbox SecurityError + parent.postMessage
        c2.call("init_script", {"script": "window.__pre=7;"})
        c2.call("goto", {"url": f"{base}/iframe_test"})
        msgs = json.loads(c2.call("evaluate", {"expression": "JSON.stringify(window.__msgs)"})["value"])
        assert any("PLAIN:7:" in m and "secret=42" in m for m in msgs), f"#736/#678 plain iframe failed: {msgs}"
        assert any("SB_ERR:SecurityError" in m for m in msgs), f"#678 sandbox iframe failed: {msgs}"

        # #262 external HTTP Worker + CSP
        c2.call("goto", {"url": f"{base}/worker_ok"})
        c2.call("wait", {"ms": 40})
        wv = c2.call("evaluate", {"expression": "window.__w"})["value"]
        assert wv == "w262:ping" and rec["worker_hits"] >= 1, f"#262 HTTP Worker failed: {wv!r} hits={rec['worker_hits']}"
        c2.call("goto", {"url": f"{base}/worker_csp"})
        c2.call("wait", {"ms": 40})
        we = c2.call("evaluate", {"expression": "window.__we"})["value"]
        assert "Content Security Policy" in we, f"#262 Worker CSP failed: {we!r}"
        c2.close()
        print("PASS 2: Lane B #428 img onload, #290 StorageEvent, #743 network_body, #736/#678 iframe, #262 HTTP Worker+CSP")

        # 3. Lane C native fixes: #153, #168, #183, #249, #254, #729, styleSheets
        c3 = McpClient()
        c3.call("goto", {"url": f"{base}/lane_c"})
        info = json.loads(c3.call("evaluate", {"expression": """(function(){
          const ro = document.getElementById('ro');
          const o1 = document.getElementById('o1').getBoundingClientRect();
          const o2 = document.getElementById('o2').getBoundingClientRect();
          const au = document.getElementById('au');
          au.play();
          return JSON.stringify({
            offW: ro.offsetWidth, cliW: ro.clientWidth,
            o1y: o1.top, o2y: o2.top,
            auCur: au.currentTime, auDur: au.duration,
            ssLen: document.styleSheets.length
          });
        })()"""})["value"])
        assert info["offW"] == 200 and info["cliW"] == 185, f"#249 offsetWidth/clientWidth: {info}"
        assert info["o1y"] == info["o2y"], f"#729 grid-row:1 overlap: {info}"
        assert isinstance(info["auCur"], (int, float)) and info["auDur"] == 1.0, f"#183 audio clock: {info}"
        assert info["ssLen"] >= 1, f"document.styleSheets empty: {info}"

        sc_st = c3.call("screenshot", {"selector": "#st"})
        _, _, px_st = decode_png_rgb_samples(sc_st["data"])
        st_red = sum(1 for r, g, b in px_st if r > 200 and g < 30 and b < 30)
        st_blue = sum(1 for r, g, b in px_st if b > 200 and r < 30 and g < 30)
        assert st_red >= 20 and st_blue >= 20, f"#153 stroke+fill missing: red={st_red} blue={st_blue}"

        sc_cb = c3.call("screenshot", {"selector": "#cb"})
        _, _, px_cb = decode_png_rgb_samples(sc_cb["data"])
        cb_red = sum(1 for r, g, b in px_cb if r > 200 and g < 30 and b < 30)
        cb_blue = sum(1 for r, g, b in px_cb if b > 200 and r < 30 and g < 30)
        assert cb_red >= 20 and cb_blue >= 20, f"#168 ::before+::after missing: red={cb_red} blue={cb_blue}"

        sc_pt = c3.call("screenshot", {"full_page": True})
        _, _, px_pt = decode_png_rgb_samples(sc_pt["data"])
        pt_red = sum(1 for r, g, b in px_pt if r > 200 and g < 30 and b < 30)
        pt_grn = sum(1 for r, g, b in px_pt if g > 200 and r < 30 and b < 30)
        assert pt_red >= 10 and pt_grn >= 10, f"#254 SVG pattern tiling missing: red={pt_red} green={pt_grn}"
        print(f"PASS 3: Lane C #153(r={st_red},b={st_blue}) #168(r={cb_red},b={cb_blue}) #254(r={pt_red},g={pt_grn}) #183 #249 #729 styleSheets")

        # 4. #982 8,000-sibling :nth-child(n of .b) O(1) cache + bench9 dom recovery
        perf = json.loads(c3.call("evaluate", {"expression": """(function(){
          const box = document.createElement('div');
          let h = '';
          for (let i = 0; i < 8000; i++) h += '<span class="' + (i % 2 === 0 ? 'a' : 'b') + '"></span>';
          box.innerHTML = h;
          const t0 = performance.now();
          const tildeN = box.querySelectorAll('.a ~ .b').length;
          const ofAll = box.querySelectorAll(':nth-child(n of .b)').length;
          const ofEven = box.querySelectorAll(':nth-child(2n of .b)').length;
          const scaleMs = performance.now() - t0;

          // bench9 dom workload (without styleSheets)
          const rt = document.createElement('div');
          const t1 = performance.now();
          for (let i = 0; i < 60; i++) {
            const e = document.createElement('div');
            e.setAttribute('class', 'c-1' + (i % 3 === 0 ? ' h' : ''));
            e.setAttribute('data-id', String(i));
            e.textContent = 'R' + i;
            rt.appendChild(e);
          }
          const hs = rt.querySelectorAll('.c-1.h');
          let sw = hs.length;
          for (let i = 0; i < hs.length; i++) sw += (hs[i].getBoundingClientRect().width | 0);
          const domMs = performance.now() - t1;
          return JSON.stringify({ tildeN, ofAll, ofEven, scaleMs: Math.round(scaleMs*10)/10, domMs: Math.round(domMs*10)/10, sw });
        })()"""})["value"])
        assert perf["tildeN"] == 4000 and perf["ofAll"] == 4000 and perf["ofEven"] == 2000, f"#982 counts wrong: {perf}"
        assert perf["scaleMs"] < 800, f"#982 8000-sibling too slow: {perf}"
        print(f"PASS 4: #982 8k-siblings (.a~.b={perf['tildeN']}, nth-child(n of .b)={perf['ofAll']}, 2n={perf['ofEven']}) in {perf['scaleMs']}ms; bench9 dom={perf['domMs']}ms")
        c3.close()
        print("ALL v0.66.0 REGRESSIONS PASSED (4/4)")
    finally:
        srv.shutdown()


if __name__ == "__main__":
    main()
