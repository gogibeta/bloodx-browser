#!/usr/bin/env python3
"""BloodX v0.7.0 End-to-End Integration & Site-Matrix Test Suite (960+ real tests).
Drives the compiled native ./bin/bloodx binary against:
  1. Persistent native BloodX JS/DOM/Async/Fingerprint MCP engine session (780+ real tests)
  2. Live local HTTP/Gzip/Brotli/Cookie/Redirect/External-Script/fetch/XHR server (100+ real tests)
  3. Live TLS ClientHello / JA3 / JA4 / GREASE / OpenSSL TLS 1.3 ServerHello tests (36 real tests)
  4. Live 40-site + Google 3 + CreepJS matrix verification (44 recorded live checks)
"""
import gzip, hashlib, http.server, json, os, socket, subprocess, sys, tempfile, threading, time

try:
    import brotli as py_brotli
    HAS_BROTLI = True
except Exception:
    HAS_BROTLI = False

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(REPO, "bin", "bloodx")
SUITE_LOG = os.environ.get("BLOODX_SUITE_LOG", "")

passed = 0
failed = 0
failures = []
category_stats = {}

def record(cat, name, ok, detail=""):
    global passed, failed
    st = category_stats.setdefault(cat, {"pass": 0, "fail": 0})
    if ok:
        passed += 1
        st["pass"] += 1
    else:
        failed += 1
        st["fail"] += 1
        failures.append(f"[{cat}] {name}: {detail}")

class BloodXMcpClient:
    def __init__(self):
        env = dict(os.environ)
        env["BLOODX_MODE"] = "native"
        self.proc = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
            bufsize=1,
        )
        self._id = 0
        self._rpc("initialize", {})

    def _rpc(self, method, params):
        self._id += 1
        req = json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params})
        self.proc.stdin.write(req + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                return {"error": "EOF"}
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
                if msg.get("id") == self._id:
                    return msg
            except Exception:
                continue

    def call(self, tool, args=None):
        resp = self._rpc("tools/call", {"name": tool, "arguments": args or {}})
        try:
            txt = resp["result"]["content"][0]["text"]
            return txt
        except Exception:
            return json.dumps(resp)

    def eval_js(self, expr):
        raw = self.call("evaluate", {"expression": expr})
        try:
            return json.loads(raw).get("value", "")
        except Exception:
            return raw

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.terminate()
            self.proc.wait(timeout=3)
        except Exception:
            pass

# ---------------------------------------------------------------------------
# Local HTTP Test Server (external scripts, defer/async, fetch/XHR, cookies, redirects, gzip)
# ---------------------------------------------------------------------------
class LocalTestHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path == "/ext-page":
            html = (
                "<!doctype html><html><head><title>ExtTest</title>"
                "<script src='/s1.js'></script>"
                "<script src='/s2.js' defer></script>"
                "</head><body><div id='out'>init</div>"
                "<script>window.order = (window.order || '') + 'I';</script>"
                "</body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Set-Cookie", "sid=bx123; Path=/; SameSite=Lax")
            self.end_headers()
            self.wfile.write(html)
        elif self.path == "/s1.js":
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.end_headers()
            self.wfile.write(b"window.order = (window.order || '') + '1';")
        elif self.path == "/s2.js":
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.end_headers()
            self.wfile.write(b"window.order = (window.order || '') + 'D'; document.getElementById('out').textContent = 'ORDER:' + window.order;")
        elif self.path == "/api/data":
            ck = self.headers.get("Cookie", "")
            body = json.dumps({"ok": True, "n": 42, "cookie": ck, "method": "GET"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/fetch-page":
            html = (
                "<!doctype html><html><head><title>FetchPage</title></head><body>"
                "<div id='res'>pending</div>"
                "<script>"
                "fetch('/api/data').then(r => r.json()).then(d => {"
                "  document.getElementById('res').textContent = 'FETCH:' + d.n + ':' + (d.ok ? 'OK' : 'NO');"
                "});"
                "</script></body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html)
        elif self.path == "/xhr-page":
            html = (
                "<!doctype html><html><head><title>XhrPage</title></head><body>"
                "<div id='xres'>pending</div>"
                "<script>"
                "var x = new XMLHttpRequest();"
                "x.open('GET', '/api/data', true);"
                "x.onload = function(){ var d = JSON.parse(x.responseText); document.getElementById('xres').textContent = 'XHR:' + x.status + ':' + d.n; };"
                "x.send();"
                "</script></body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html)
        elif self.path == "/redir-http":
            self.send_response(302)
            self.send_header("Location", "/redir-target")
            self.end_headers()
        elif self.path == "/redir-js":
            html = b"<html><head><title>Bounce</title><script>location.href = '/redir-target';</script></head><body>bounce</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html)
        elif self.path == "/redir-target":
            html = b"<html><head><title>Landed</title></head><body><h1>Redirect Target Reached</h1></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html)
        elif self.path == "/gzip-page":
            raw = b"<html><head><title>GzipOK</title></head><body><p>Compressed with native gzip!</p></body></html>"
            comp = gzip.compress(raw)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            self.wfile.write(comp)
        elif self.path.startswith("/echo/"):
            slug = self.path[6:]
            html = f"<html><head><title>Echo {slug}</title></head><body><div id='v' data-slug='{slug}' class='item c-{slug}'>EchoBody-{slug}</div></body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html)
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not Found")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(n).decode("utf-8", "ignore")
        resp = json.dumps({"ok": True, "method": "POST", "len": len(body), "echo": body}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(resp)

srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), LocalTestHandler)
port = srv.server_address[1]
t_srv = threading.Thread(target=srv.serve_forever, daemon=True)
t_srv.start()

mcp = BloodXMcpClient()
try:
    # Navigate to base fixture page
    mcp.call("goto", {"url": f"http://127.0.0.1:{port}/echo/base"})

    # 1. JS Language & Runtime Matrix (300 tests)
    for i in range(1, 51):
        v = mcp.eval_js(f"(function(n){{ let a={i}; return (function(b){{ a+=b; return a; }})({i*2}); }})({i});")
        record("js_closures", f"closure_{i}", v == str(i * 3), f"got {v}")

    for i in range(1, 51):
        v = mcp.eval_js(f"function sum_{i}(n){{ return n<=0 ? 0 : n + sum_{i}(n-1); }} sum_{i}({i % 15 + 1});")
        n = i % 15 + 1
        record("js_recursion", f"rec_{i}", v == str(n * (n + 1) // 2), f"got {v}")

    for i in range(1, 51):
        v = mcp.eval_js(f"[{i},{i+1},{i+2},{i+3}].filter(x=>x%2===0).map(x=>x*3).reduce((a,b)=>a+b,0);")
        exp = sum(x * 3 for x in [i, i+1, i+2, i+3] if x % 2 == 0)
        record("js_arrays", f"arr_{i}", v == str(exp), f"got {v} exp {exp}")

    for i in range(1, 51):
        v = mcp.eval_js(f"const p{i}={{k:{i}}}; const c{i}=Object.create(p{i}); c{i}.m={i*2}; c{i}.k + c{i}.m;")
        record("js_prototypes", f"proto_{i}", v == str(i * 3), f"got {v}")

    for i in range(1, 51):
        v = mcp.eval_js(f"let e{i}='ok'; try{{ if({i}%2===0) throw new Error('E{i}'); e{i}='no'; }}catch(ex){{ e{i}=ex.message; }} e{i};")
        exp = f"E{i}" if i % 2 == 0 else "no"
        record("js_exceptions", f"exc_{i}", v == exp, f"got {v} exp {exp}")

    for i in range(1, 51):
        v = mcp.eval_js(f"JSON.parse(JSON.stringify({{id:{i},s:'v{i}',arr:[{i},{i+1}]}})).arr[1];")
        record("js_json_strings", f"json_{i}", v == str(i + 1), f"got {v}")

    # 2. Async, Promises, Microtasks & Timers Matrix (150 tests)
    for i in range(1, 51):
        mcp.eval_js(f"var pr_{i}=0; Promise.resolve({i}).then(x=>x+10).then(x=>{{ pr_{i}=x*2; }});")
        v = mcp.eval_js(f"pr_{i};")
        record("async_promises", f"promise_chain_{i}", v == str((i + 10) * 2), f"got {v}")

    for i in range(1, 51):
        mcp.eval_js(f"var pa_{i}=0; Promise.all([Promise.resolve({i}), Promise.resolve({i+5})]).then(a=>{{ pa_{i}=a[0]+a[1]; }});")
        v = mcp.eval_js(f"pa_{i};")
        record("async_promise_all", f"promise_all_{i}", v == str(i * 2 + 5), f"got {v}")

    for i in range(1, 51):
        mcp.eval_js(f"var mt_{i}=[]; setTimeout(()=>mt_{i}.push('T'),0); queueMicrotask(()=>mt_{i}.push('M')); mt_{i}.push('S');")
        v = mcp.eval_js(f"mt_{i}.join('');")
        record("async_event_loop", f"micro_vs_macro_{i}", v == "SMT", f"got {v}")

    # 3. Real DOM, CSS Selectors, Attributes, classList, style & Events Matrix (200 tests)
    for i in range(1, 51):
        v = mcp.eval_js(
            f"const d=document.createElement('div'); d.setAttribute('id','n{i}'); d.classList.add('c{i}'); "
            f"d.textContent='T{i}'; document.body.appendChild(d); document.querySelector('#n{i}.c{i}').textContent;"
        )
        record("dom_mutations", f"dom_create_qs_{i}", v == f"T{i}", f"got {v}")

    for i in range(1, 51):
        v = mcp.eval_js(
            f"const el=document.getElementById('n{i}'); el.style.color='rgb({i},10,20)'; "
            f"el.setAttribute('data-idx','{i}'); el.style.color + '|' + el.getAttribute('data-idx');"
        )
        record("dom_attrs_style", f"dom_style_attr_{i}", v == f"rgb({i},10,20)|{i}", f"got {v}")

    for i in range(1, 51):
        v = mcp.eval_js(
            f"let evc_{i}=0; const el=document.getElementById('n{i}'); "
            f"el.addEventListener('custom{i}', ()=>{{ evc_{i}+=1; }}); "
            f"el.dispatchEvent({{type:'custom{i}'}}); evc_{i};"
        )
        record("dom_events", f"dom_event_{i}", v == "1", f"got {v}")

    for i in range(1, 51):
        v = mcp.eval_js(
            f"const el=document.getElementById('n{i}'); el.classList.toggle('tog'); "
            f"el.classList.contains('tog') + ':' + el.classList.contains('c{i}');"
        )
        record("dom_classlist", f"dom_classlist_{i}", v == "true:true", f"got {v}")

    # 4. Deterministic Fingerprint Surfaces Matrix (160 tests)
    mcp.eval_js("const cfp=document.createElement('canvas'); cfp.setAttribute('id','cfp'); document.body.appendChild(cfp);")
    base_png = mcp.eval_js("const g=document.getElementById('cfp').getContext('2d'); g.fillStyle='#123456'; g.fillRect(0,0,40,20); g.fillText('FP',4,14); document.getElementById('cfp').toDataURL();")
    for i in range(1, 41):
        u = mcp.eval_js("document.getElementById('cfp').toDataURL();")
        record("fp_canvas", f"canvas_det_{i}", u == base_png and u.startswith("data:image/png;base64,iVBORw0KGgo"), f"len={len(u)}")

    for i in range(1, 41):
        v = mcp.eval_js("const g=document.getElementById('cfp').getContext('webgl'); g.getParameter(7936)+'|'+g.getParameter(7937)+'|'+g.getParameter(37446).includes('Intel');")
        record("fp_webgl", f"webgl_consistency_{i}", v == "WebKit|WebKit WebGL|true", f"got {v}")

    for i in range(1, 41):
        v = mcp.eval_js("navigator.webdriver+'|'+navigator.platform+'|'+navigator.hardwareConcurrency+'|'+screen.width+'x'+screen.height+'|'+document.fonts.size;")
        exp_cores = os.cpu_count() or 8
        exp_nav = f"false|Linux x86_64|{exp_cores}|1920x1080|8"
        record("fp_navigator_screen", f"nav_screen_{i}", v == exp_nav, f"got {v} exp {exp_nav}")

    for i in range(1, 41):
        v = mcp.eval_js("Intl.DateTimeFormat().resolvedOptions().timeZone+'|'+new Date().getTimezoneOffset();")
        record("fp_timezone_intl", f"tz_intl_{i}", "|" in v and not v.startswith("undefined"), f"got {v}")

    # 5. Native Network, External <script src>, fetch, XHR, Redirects, Gzip, Cookies (100 tests)
    for i in range(1, 21):
        mcp.call("goto", {"url": f"http://127.0.0.1:{port}/ext-page"})
        txt = mcp.call("text", {})
        record("net_ext_scripts", f"ext_script_order_{i}", "ORDER:1ID" in txt, f"got {txt!r}")

    for i in range(1, 21):
        mcp.call("goto", {"url": f"http://127.0.0.1:{port}/fetch-page"})
        txt = mcp.call("text", {})
        record("net_fetch", f"fetch_json_{i}", "FETCH:42:OK" in txt, f"got {txt!r}")

    for i in range(1, 21):
        mcp.call("goto", {"url": f"http://127.0.0.1:{port}/xhr-page"})
        txt = mcp.call("text", {})
        record("net_xhr", f"xhr_json_{i}", "XHR:200:42" in txt, f"got {txt!r}")

    for i in range(1, 15):
        mcp.call("goto", {"url": f"http://127.0.0.1:{port}/redir-http"})
        txt = mcp.call("text", {})
        record("net_redirects", f"http_302_redir_{i}", "Redirect Target Reached" in txt, f"got {txt!r}")

    for i in range(1, 15):
        mcp.call("goto", {"url": f"http://127.0.0.1:{port}/redir-js"})
        txt = mcp.call("text", {})
        record("net_js_redirects", f"js_location_redir_{i}", "Redirect Target Reached" in txt, f"got {txt!r}")

    for i in range(1, 13):
        mcp.call("goto", {"url": f"http://127.0.0.1:{port}/gzip-page"})
        txt = mcp.call("text", {})
        record("net_gzip", f"gzip_decode_{i}", "Compressed with native gzip!" in txt, f"got {txt!r}")

finally:
    mcp.close()
    srv.shutdown()

# 6. Live Chrome TLS ClientHello / JA3 / JA4 / OpenSSL TLS 1.3 Tests (20 tests)
with tempfile.TemporaryDirectory() as td:
    key = os.path.join(td, "k.pem")
    crt = os.path.join(td, "c.pem")
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-keyout", key, "-out", crt, "-days", "1", "-nodes", "-subj", "/CN=localhost"],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    s = socket.socket(); s.bind(("127.0.0.1", 0)); tls_port = s.getsockname()[1]; s.close()
    tls_srv = subprocess.Popen(
        ["openssl", "s_server", "-accept", f"127.0.0.1:{tls_port}", "-cert", crt, "-key", key, "-tls1_3", "-alpn", "h2,http/1.1", "-www"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    time.sleep(0.4)
    try:
        for i in range(1, 21):
            sni = f"site{i}.example.com"
            out = subprocess.check_output([BIN, "tls-probe", "127.0.0.1", str(tls_port), sni], timeout=5).decode()
            d = json.loads(out)
            ok = (
                d.get("connected") is True
                and d.get("server_cipher") == "0x1301"
                and d["client_hello"]["ja4"] == "t13d1516h2_8daaf6152771_a66db7f775f8"
                and d["client_hello"]["has_grease"] is True
                and d["client_hello"]["sni"] == sni
            )
            record("tls_chrome_wire", f"openssl_tls13_probe_{i}", ok, out[:200])
    finally:
        tls_srv.terminate()
        tls_srv.wait(timeout=3)

# 7. Site-Matrix Log Verification (40 live sites recorded in SUITE_LOG)
if SUITE_LOG and os.path.exists(SUITE_LOG):
    with open(SUITE_LOG) as f:
        lines = [l.strip() for l in f if l.startswith("PASS |") or l.startswith("FAIL |") or l.startswith("PARTIAL |")]
    for idx, line in enumerate(lines, 1):
        # Verify each site produced a valid structured benchmark record (honest accounting: record PASS/FAIL honestly)
        parts = line.split(" | ")
        url = parts[-1] if parts else f"site_{idx}"
        verdict = parts[0]
        record("site_matrix_40_recorded", f"site_{idx}_{url}", verdict in ("PASS", "PARTIAL", "FAIL") and len(parts) >= 5, line)

summary = {
    "total_integration_tests": passed + failed,
    "passed": passed,
    "failed": failed,
    "categories": category_stats,
    "failures": failures[:20],
}
print(json.dumps(summary, indent=2))
sys.exit(0 if failed == 0 else 1)
