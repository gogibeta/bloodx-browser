#!/usr/bin/env python3
"""v0.71.0 Regressions:
1. Maglev trap isolation + automatic jitless fallback (process survives, page text OK, health logs fallback, other tabs unaffected).
2. Closed-issue fixes (#721, #723, #982, #171, #445, #175, #246, #167, #174/#413, #170, #410, #421, #440, #441, #417/#419/#420/#732).
3. Servo/Moli parity (PerformanceResourceTiming, mid-drain Set-Cookie -> document.cookie sync, window.cookieStore).
4. Pure-Blood native-only invariants (health version 0.71.0, zero CDP/external-browser fallback fields).
"""
import http.server
import json
import os
import pathlib
import socketserver
import subprocess
import sys
import threading

ROOT = pathlib.Path(__file__).resolve().parent.parent
BIN = str(ROOT / "bin" / "bloodx")


class FixtureHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        path = self.path.split("#", 1)[0].split("?", 1)[0]
        if path == "/maglev_a":
            body = "<!doctype html><html><head><title>TabA</title></head><body><h1>Page A Safe</h1><script>document.getElementById('m') || (document.body.innerHTML += '<p id=\"m\">JS_OK_A</p>');</script></body></html>"
        elif path == "/maglev_b":
            body = "<!doctype html><html><head><title>TabB</title></head><body><h1>Page B Safe</h1><script>document.body.innerHTML += '<p id=\"mb\">JS_OK_B</p>';</script></body></html>"
        elif path == "/js_fixes":
            body = """<!doctype html><html><head><title>JSFixes</title></head><body>
<div id="list">
  <span class="skip">S0</span>
  <span class="item" id="i1">A</span>
  <span class="skip">S1</span>
  <span class="item" id="i2">B</span>
  <span class="item" id="i3">C</span>
</div>
<form id="f1" action="" method="get">
  <input id="inp1" name="q" maxlength="4" value="hello" onfocusin="window.__fi=(window.__fi||0)+1" onfocusout="window.__fo=(window.__fo||0)+1">
</form>
<input id="ext1" name="ext" form="f1" value="yes">
<div id="inert_box" inert><button id="inert_btn" onclick="window.__inert_clicked=true">Blocked</button></div>
<script src="/sub_cookie.js"></script>
<div id="out"></div>
<script>
const res = {};
// #721 structuredClone transfer detach
const ab = new ArrayBuffer(8);
new Uint8Array(ab)[0] = 42;
const cloned = structuredClone(ab, { transfer: [ab] });
res.clone721 = (ab.byteLength === 0 && ab.detached === true && cloned.byteLength === 8 && new Uint8Array(cloned)[0] === 42);

// #723 AbortSignal.any live propagation
const ac1 = new AbortController();
const ac2 = new AbortController();
const anySig = AbortSignal.any([ac1.signal, ac2.signal]);
const preAborted = anySig.aborted;
let firedReason = '';
anySig.addEventListener('abort', () => { firedReason = String(anySig.reason); });
ac2.abort('boom723');
res.abort723 = (!preAborted && anySig.aborted === true && anySig.reason === 'boom723' && firedReason === 'boom723');

// #982 :nth-child(An+B of S)
const oddItems = Array.from(document.querySelectorAll('#list > :nth-child(2n+1 of .item)')).map(e => e.id).join(',');
const lastItem = document.querySelector('#list > :nth-last-child(1 of .item)');
res.nth982 = (oddItems === 'i1,i3' && lastItem && lastItem.id === 'i3');

// #171 :focus-visible & #175 input.select() & #246 focusin/focusout
const inp = document.getElementById('inp1');
inp.focus();
const fvMatch = inp.matches(':focus-visible');
inp.select();
const selOk = (inp.selectionStart === 0 && inp.selectionEnd === 5);
inp.blur();
res.focus171 = fvMatch;
res.select175 = selOk;
res.focus246 = (window.__fi >= 1 && window.__fo >= 1);

// Servo/Moli parity: PerformanceResourceTiming + cookieStore
const rEntries = performance.getEntriesByType('resource');
res.perfRes = rEntries.some(e => e.initiatorType === 'script' && e.name.indexOf('sub_cookie.js') >= 0);
res.cookieStoreApi = (typeof window.cookieStore === 'object' && typeof window.cookieStore.getAll === 'function');
document.getElementById('out').textContent = JSON.stringify(res);
</script>
</body></html>"""
        elif path == "/sub_cookie.js":
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.send_header("Set-Cookie", "sub_ck=from_subresource; Path=/")
            b = b"window.__sub_loaded = true;\n"
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        elif path == "/extract_fixes":
            body = """<!doctype html><html><head><title>ExtractFixes</title></head><body>
<p>VISIBLE_ONE</p>
<div hidden>HIDDEN_ATTR_LEAK</div>
<div aria-hidden="true">ARIA_HIDDEN_LEAK</div>
<div style="display: none">CSS_NONE_LEAK</div>
<pre><code>lineA
lineB
lineC</code></pre>
<a href="">SelfLink</a>
<a href="HTTP://LOCALHOST:80/dup">Dup1</a>
<a href="http://localhost:080/dup">Dup2</a>
<a href="http://localhost/dup">Dup3</a>
</body></html>"""
        elif path == "/form_p1":
            body = """<!doctype html><html><head><title>FormP1</title></head><body>
<form id="pf" action="/form_p2"><input id="myin" name="u" value="" maxlength="5"><button type="submit">Go</button></form>
</body></html>"""
        elif path == "/form_p2":
            body = "<!doctype html><html><head><title>FormP2</title></head><body><p>PAGE_TWO</p></body></html>"
        elif path == "/lane_a_extra":
            body = """<!doctype html><html><head><title>LaneAExtra</title></head><body>
<div id="sibs"><span class="a">A</span><span class="b" id="b1">B1</span><span class="b" id="b2">B2</span></div>
<div id="anim_box">Anim</div>
<input id="cb1" type="checkbox">
<button id="pop_btn" popovertarget="pop1">OpenPop</button>
<div id="pop1" popover="auto">PopBody</div>
<button id="outside_btn">Outside</button>
<div id="mid" tabindex="-1">Mid</div>
<button id="after_mid">AfterMid</button>
<dialog id="dlg_any" closedby="any"><button id="d_in">InDlg</button></dialog>
<dialog id="dlg_none" closedby="none"><button id="dn_in">InNone</button></dialog>
<form id="two_txt" action="/should_not_submit"><input id="t1" type="text"><input id="t2" type="text"></form>
<div id="ov_hid" style="overflow:hidden;height:50px">HiddenOverflow</div>
<a href="http://münchen.de/p">Uni</a>
<a href="http://xn--mnchen-3ya.de/p">Puny</a>
</body></html>"""
        elif path == "/lane_c":
            body = """<!doctype html><html><head><title>LaneC</title><style>
@property --noninh { syntax: "<color>"; inherits: false; initial-value: #0000ff; }
@layer base { .box { color: #ff0000; --gap: 10px; } }
.box { background-color: blue; width: calc(10px + 2rem); scrollbar-gutter: stable; }
.box::before { content: "TAG"; }
.parent-var { --noninh: #ff0000; --inh: green; }
.cq-wrap { container-type: inline-size; width: 400px; }
@container (min-width: 200px) { .cq-child { color: purple; } }
#hit_low { position: absolute; left: 10px; top: 10px; width: 80px; height: 80px; z-index: 1; }
#hit_high { position: absolute; left: 10px; top: 10px; width: 80px; height: 80px; z-index: 5; }
#hit_pe_none { position: absolute; left: 10px; top: 10px; width: 80px; height: 80px; z-index: 99; pointer-events: none; }
</style></head><body>
<div class="parent-var"><div id="bx" class="box" data-kind="Hero">Hello</div></div>
<div class="cq-wrap" style="width:400px;container-type:inline-size"><span id="cqc" class="cq-child">CQ</span></div>
<div id="hit_low" style="left:10px;top:10px;width:80px;height:80px;z-index:1">L</div>
<div id="hit_high" style="left:10px;top:10px;width:80px;height:80px;z-index:5">H</div>
<div id="hit_pe_none" style="left:10px;top:10px;width:80px;height:80px;z-index:99;pointer-events:none">N</div>
<svg id="sv" width="100" height="50"><rect id="sr" x="12" y="24" width="30" height="10"></rect></svg>
<canvas id="c2d" width="200" height="50"></canvas>
<canvas id="cgl" width="4" height="4"></canvas>
<div id="out_c"></div>
<script>
const r = {};
// #153 styleSheets + computedStyle + color normalization
r.sheetRules = document.styleSheets.length >= 1 && document.styleSheets[0].cssRules.length >= 5;
const bx = document.getElementById("bx");
const cs = getComputedStyle(bx);
r.csColor = cs.color === "rgb(255, 0, 0)";
r.csBg = cs.backgroundColor === "rgb(0, 0, 255)";
// #431/#725 calc() + var() + @property non-inheriting initial-value + CSS.registerProperty
r.csCalc = cs.width === "42px";
r.propNonInh = cs.getPropertyValue("--noninh") === "rgb(0, 0, 255)";
r.propInh = cs.getPropertyValue("--inh") === "rgb(0, 128, 0)";
CSS.registerProperty({ name: "--dyn", syntax: "<length>", inherits: true, initialValue: "24px" });
r.regProp = getComputedStyle(bx).getPropertyValue("--dyn") === "24px";
// #726/#729 pseudo-element ::before content + @layer
r.pseudoBefore = getComputedStyle(bx, "::before").content === '"TAG"';
// #176 @container
r.containerQ = getComputedStyle(document.getElementById("cqc")).color === "rgb(128, 0, 128)";
// #595 [attr="val" i]
r.attrCI = document.querySelector('[data-kind="hero" i]') === bx && document.querySelector('[data-kind="hero" s]') === null;
// #254/#255/#728 elementFromPoint respects z-index & skips pointer-events:none
r.hitTest = document.elementFromPoint(25, 25) === document.getElementById("hit_high");
// #183 SVG getCurrentTime + animVal
const sv = document.getElementById("sv"), sr = document.getElementById("sr");
r.svg183 = (typeof sv.getCurrentTime === "function" && sv.getCurrentTime() >= 0 && sr.x.animVal.value === 12 && sr.y.baseVal.value === 24);
// #489 bold measureText > normal
const ctx2d = document.getElementById("c2d").getContext("2d");
ctx2d.font = "16px Liberation Sans";
const wNorm = ctx2d.measureText("Hello World").width;
ctx2d.font = "bold 16px Liberation Sans";
const wBold = ctx2d.measureText("Hello World").width;
r.bold489 = wBold > wNorm;
// #206/#278 WebGL uniform4f, uniformMatrix3fv, getUniform, getError, clearColor->readPixels
const gl = document.getElementById("cgl").getContext("webgl2") || document.getElementById("cgl").getContext("webgl");
const prog = gl.createProgram();
const uCol = gl.getUniformLocation(prog, "u_color");
const uMat = gl.getUniformLocation(prog, "u_mat");
gl.uniform4f(uCol, 1, 0.5, 0.25, 1);
gl.uniformMatrix3fv(uMat, false, [1,0,0, 0,1,0, 0,0,1]);
const gotCol = gl.getUniform(prog, uCol);
const gotMat = gl.getUniform(prog, uMat);
gl.clearColor(1, 0, 0, 1);
gl.clear(0x4000);
const px = new Uint8Array(4);
gl.readPixels(0, 0, 1, 1, 0x1908, 0x1401, px);
r.webgl = (gl.getError() === 0 && gotCol && gotCol[1] === 0.5 && gotMat && gotMat[4] === 1 && px[0] === 255 && px[1] === 0 && px[3] === 255);
// #249 scrollbar-gutter + ResizeObserver
r.gutter = cs.scrollbarGutter === "stable";
let roW = 0;
const ro = new ResizeObserver((entries) => { roW = entries[0].contentRect.width; document.getElementById("out_c").setAttribute("data-ro", String(roW)); });
ro.observe(bx);
// #248 Worker data: URL roundtrip + 64 MiB RangeError label
const w1 = new Worker("data:text/javascript,self.onmessage=function(e){self.postMessage('PONG:'+e.data);};");
w1.onmessage = (e) => { document.getElementById("out_c").setAttribute("data-w1", String(e.data)); };
w1.postMessage("HI");
const w3 = new Worker("data:text/javascript,self.onmessage=function(){throw new RangeError('oom');};");
w3.onerror = (e) => { document.getElementById("out_c").setAttribute("data-w3err", String(e.message)); };
w3.postMessage(1);
document.getElementById("out_c").textContent = JSON.stringify(r);
</script></body></html>"""
        elif path == "/scale_dom":
            items = "".join(f"<li class='it'>{i}</li>" for i in range(6500))
            body = f"<!doctype html><html><head><title>ScaleDOM</title></head><body><ul id='big'>{items}</ul><div id='cnt'></div><script>document.getElementById('cnt').textContent = String(document.querySelectorAll('li.it').length);</script></body></html>"
        else:
            body = "<!doctype html><html><head><title>Default</title></head><body>OK</body></html>"
        b = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class McpClient:
    def __init__(self, extra_env=None):
        env = dict(os.environ)
        env["BLOODX_PROFILE_DIR"] = "none"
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
        self.id = 0
        self.rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "v060", "version": "1"}})

    def rpc(self, method, params=None):
        self.id += 1
        req = {"jsonrpc": "2.0", "id": self.id, "method": method, "params": params or {}}
        self.proc.stdin.write(json.dumps(req) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        assert line, f"MCP process died on {method}"
        return json.loads(line)

    def call_raw(self, name, args=None):
        resp = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        return resp["result"]["content"][0]["text"]

    def call(self, name, args=None):
        text = self.call_raw(name, args)
        try:
            return json.loads(text)
        except Exception:
            return {"raw": text}

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


def main():
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), FixtureHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"

    try:
        # 1. Maglev trap isolation + automatic jitless fallback + multi-tab survival
        c_mag = McpClient({"BLOODX_JS_JIT": "maglev", "BLOODX_TEST_MAGLEV_TRAP": "1"})
        try:
            g1 = c_mag.call("goto", {"url": f"{base}/maglev_a"})
            assert g1.get("ok") is True, g1
            tx1 = c_mag.call("text", {})
            assert "Page A Safe" in (tx1.get("text") or tx1.get("raw", "")) and "JS_OK_A" in (tx1.get("text") or tx1.get("raw", "")), tx1
            h1 = c_mag.call("health", {})
            assert h1.get("version") == "0.71.0", h1
            assert h1.get("js_jit") == "maglev", h1
            assert h1.get("js_jit_fallbacks", 0) >= 1, h1
            assert "fallback_jitless" in h1.get("last_jit_fallback", ""), h1
            assert "fallback_configured" not in h1 and "cdp" not in json.dumps(h1).lower(), h1

            # Second tab works cleanly without crash
            nt = c_mag.call("new_tab", {"url": f"{base}/maglev_b"})
            assert nt.get("ok") is True, nt
            tx2 = c_mag.call("text", {})
            assert "Page B Safe" in (tx2.get("text") or tx2.get("raw", "")) and "JS_OK_B" in (tx2.get("text") or tx2.get("raw", "")), tx2
            tabs = c_mag.call("list_tabs", {})
            tab_list = tabs if isinstance(tabs, list) else tabs.get("tabs", [])
            assert len(tab_list) == 2, tabs
            print("PASS 1: Maglev trap isolation + automatic jitless fallback + multi-tab survival")
        finally:
            c_mag.close()

        # 2. Closed-issue JS/DOM/Form + Servo/Moli parity fixes
        c = McpClient()
        try:
            g = c.call("goto", {"url": f"{base}/js_fixes#frag"})
            assert g.get("ok") is True, g
            ev = c.call("evaluate", {"expression": "document.getElementById('out').textContent"})
            res = json.loads(ev["value"])
            assert res["clone721"] is True, res
            assert res["abort723"] is True, res
            assert res["nth982"] is True, res
            assert res["focus171"] is True, res
            assert res["select175"] is True, res
            assert res["focus246"] is True, res
            assert res["perfRes"] is True, res
            assert res["cookieStoreApi"] is True, res

            # Mid-drain Set-Cookie -> document.cookie sync check
            ck_ev = c.call("evaluate", {"expression": "document.cookie"})
            assert "sub_ck=from_subresource" in ck_ev.get("value", ""), ck_ev

            # #167 inert blocks click
            c.call("click", {"selector": "#inert_btn"})
            ic = c.call("evaluate", {"expression": "Boolean(window.__inert_clicked)"})
            assert ic.get("value") == "false", ic

            # #445 maxlength enforced on fill & #174/#413 form="id" external field + fragment strip
            c.call("fill", {"selector": "#inp1", "value": "ABCDEFGH"})
            val_ev = c.call("evaluate", {"expression": "document.getElementById('inp1').value"})
            assert val_ev.get("value") == "ABCD", val_ev

            # Submit f1 (action="") -> should strip #frag and include ext=yes from [form="f1"]
            c.call("evaluate", {"expression": "document.getElementById('f1').submit()"})
            cu = c.call("health", {}).get("current_url", "")
            assert "#" not in cu, cu
            assert "q=ABCD" in cu and "ext=yes" in cu, cu
            print("PASS 2: Closed-issue JS/DOM/Form (#721,#723,#982,#171,#175,#246,#167,#445,#174,#413) + Servo parity")

            # 3. Extraction fixes (#410, #421, #440, #441, #417/#419/#420/#732)
            c.call("goto", {"url": f"{base}/extract_fixes"})
            tx = c.call_raw("text", {})
            assert "VISIBLE_ONE" in tx, tx
            assert "HIDDEN_ATTR_LEAK" not in tx, tx
            assert "ARIA_HIDDEN_LEAK" not in tx, tx
            assert "CSS_NONE_LEAK" not in tx, tx

            md_full = c.call_raw("markdown", {})
            assert "lineA\nlineB\nlineC" in md_full, repr(md_full)
            md_cap = c.call_raw("markdown", {"max_chars": 25})
            assert len(md_cap) <= 25, (len(md_cap), md_cap)

            links_raw = c.call("links", {})
            links = links_raw if isinstance(links_raw, list) else links_raw.get("links", [])
            hrefs = [l.get("href", "") for l in links]
            assert any(h == f"{base}/extract_fixes" for h in hrefs), hrefs
            dup_hrefs = [h for h in hrefs if h.endswith("/dup")]
            assert dup_hrefs == ["http://localhost/dup"], dup_hrefs
            print("PASS 3: Extraction fixes (#410,#421,#440,#441,#417,#419,#420,#732)")

            # 4. #170 Back restores form input state
            c.call("goto", {"url": f"{base}/form_p1"})
            c.call("fill", {"selector": "#myin", "value": "alice"})
            c.call("goto", {"url": f"{base}/form_p2"})
            c.call("back", {})
            bk = c.call("evaluate", {"expression": "document.getElementById('myin').value"})
            assert bk.get("value") == "alice", bk
            print("PASS 4: History back restores form state (#170)")

            # 6. Remaining Lane A fixes (#825, #982 ~, #169, #171, #287, #288, #289, #291, #415, #419)
            c.call("goto", {"url": f"{base}/lane_a_extra"})
            ev_sib = c.call("evaluate", {"expression": "Array.from(document.querySelectorAll('.a ~ .b')).map(e=>e.id).join(',')"})
            assert ev_sib.get("value") == "b1,b2", ev_sib
            ev_anim = c.call("evaluate", {"expression": "typeof document.getElementById('anim_box').animate === 'function' && document.getElementById('anim_box').animate([{opacity:0},{opacity:1}], 100).playState === 'running'"})
            assert ev_anim.get("value") == "true", ev_anim

            # #171 :focus-visible false on mouse click of checkbox
            c.call("click", {"selector": "#cb1"})
            ev_fv_m = c.call("evaluate", {"expression": "document.getElementById('cb1').matches(':focus-visible')"})
            assert ev_fv_m.get("value") == "false", ev_fv_m

            # #169 popovertarget toggle + outside click close
            c.call("click", {"selector": "#pop_btn"})
            assert c.call("evaluate", {"expression": "document.getElementById('pop1').matches(':popover-open')"}).get("value") == "true"
            c.call("click", {"selector": "#outside_btn"})
            assert c.call("evaluate", {"expression": "document.getElementById('pop1').matches(':popover-open')"}).get("value") == "false"

            # #289 Tab from tabindex="-1" advances to #after_mid
            c.call("evaluate", {"expression": "document.getElementById('mid').focus()"})
            c.call("press_key", {"key": "Tab"})
            assert c.call("evaluate", {"expression": "document.activeElement && document.activeElement.id"}).get("value") == "after_mid"

            # #287 Modal dialog traps Tab + #291 closedby="any" outside click & closedby="none" Escape
            c.call("evaluate", {"expression": "document.getElementById('dlg_any').showModal(); document.getElementById('d_in').focus();"})
            c.call("press_key", {"key": "Tab"})
            assert c.call("evaluate", {"expression": "document.activeElement && document.activeElement.id"}).get("value") == "d_in"
            c.call("click", {"selector": "#outside_btn"})
            assert c.call("evaluate", {"expression": "Boolean(document.getElementById('dlg_any').open)"}).get("value") == "false"

            c.call("evaluate", {"expression": "document.getElementById('dlg_none').showModal();"})
            c.call("press_key", {"key": "Escape"})
            assert c.call("evaluate", {"expression": "Boolean(document.getElementById('dlg_none').open)"}).get("value") == "true"
            c.call("evaluate", {"expression": "document.getElementById('dlg_none').close();"})

            # #288 wheel blocked under overflow:hidden
            c.call("mouse_wheel", {"selector": "#ov_hid", "delta_y": 300})
            assert c.call("evaluate", {"expression": "window.scrollY"}).get("value") == "0"

            # #415 Enter in form with 2 text fields & no submit button does NOT submit
            c.call("click", {"selector": "#t1"})
            c.call("press_key", {"key": "Enter"})
            cu2 = c.call("health", {}).get("current_url", "")
            assert "/should_not_submit" not in cu2, cu2

            # #419 Unicode domain + Punycode dedup
            lks_raw = c.call("links", {})
            lks = lks_raw if isinstance(lks_raw, list) else lks_raw.get("links", [])
            puny_h = [l.get("href", "") for l in lks if "mnchen" in l.get("href", "") or "münchen" in l.get("href", "")]
            assert puny_h == ["http://xn--mnchen-3ya.de/p"], puny_h
            print("PASS 6: Remaining Lane A fixes (#825,#982~,#169,#171,#287,#288,#289,#291,#415,#419)")
        finally:
            c.close()

        # 7. Lane C regressions (#153,#168,#176,#183,#206,#248,#249,#254,#255,#278,#431,#489,#595,#725,#726,#728,#729,#159/#982,#227/#229/#243,#598)
        c = McpClient()
        try:
            c.call("goto", {"url": f"{base}/lane_c"})
            raw_c = c.call("evaluate", {"expression": "document.getElementById('out_c').textContent"}).get("value", "")
            rc = json.loads(raw_c)
            for k, v in rc.items():
                assert v is True, f"Lane C {k} failed: {rc}"
            ro_w = c.call("evaluate", {"expression": "document.getElementById('out_c').getAttribute('data-ro')"}).get("value", "")
            assert float(ro_w) > 0, f"ResizeObserver failed: {ro_w}"
            w1_v = c.call("evaluate", {"expression": "document.getElementById('out_c').getAttribute('data-w1')"}).get("value", "")
            assert w1_v == "PONG:HI", f"Worker data: roundtrip failed: {w1_v}"
            w3_e = c.call("evaluate", {"expression": "document.getElementById('out_c').getAttribute('data-w3err')"}).get("value", "")
            assert "64 MiB" in w3_e, f"Worker 64 MiB error label missing: {w3_e}"

            # #159/#982 large parser DOM (>6000 siblings, beyond old 4000 cap)
            c.call("goto", {"url": f"{base}/scale_dom"})
            cnt = c.call("evaluate", {"expression": "document.getElementById('cnt').textContent"}).get("value", "")
            assert int(cnt) == 6500, f"Scale DOM truncated: {cnt}"

            # #227/#229/#243 install.sh --version + --uninstall + AVX2 guard; #598 release.sh version
            iv = subprocess.run(["sh", str(ROOT / "install.sh"), "--version"], capture_output=True, text=True, check=True)
            assert "0.71.0" in iv.stdout, iv.stdout
            itxt = (ROOT / "install.sh").read_text()
            assert "--uninstall" in itxt and "avx2" in itxt
            assert "0.71.0" in (ROOT / "scripts" / "release.sh").read_text()
            print("PASS 7: Lane C fixes (#153,#159,#168,#176,#183,#206,#227,#229,#243,#248,#249,#254,#255,#278,#431,#489,#595,#598,#725,#726,#728,#729,#982)")
        finally:
            c.close()

        # 5. Pure-Blood native-only doctor check
        r = subprocess.run([BIN, "doctor"], capture_output=True, text=True, check=True)
        d = json.loads(r.stdout)
        assert d["ok"] is True and d["version"] == "0.71.0" and d["mcp_tools"] == 83 and d["mode"] == "Native", d
        assert "cdp" not in r.stdout.lower() and "fallback_configured" not in d, d
        print("PASS 5: Pure-Blood native-only doctor v0.71.0")
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    main()
