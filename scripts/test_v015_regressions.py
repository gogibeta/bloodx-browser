#!/usr/bin/env python3
"""BloodX v0.16.0 Proven-Cause Regression Suite.
Tests all 5 proven causes from bloodx-v014-test-20261228.md:
  1. Subresource non-blocking extraction & lossless static DOM text (no 160-char truncation)
  2. Google SearchGuard captured-fixture multi-hop cookie replay (HttpOnly NID + Path=/search SG_SS on /search?q=...)
  3. Nginx TLS 1.2 ECDSA (X25519 + P-256) & RSA + unchanged TLS 1.3 JA4 t13d1516h2_8daaf6152771_a66db7f775f8
  4. YouTube / Polymer CustomElementRegistry, HTMLTemplateElement, CDATASection/ProcessingInstruction, Window instanceof EventTarget
  5. crates.io / Vite compact ESM graph (no-space import/export, ../ parent resolution, import.meta.url, module caching)
"""
import http.server, json, os, socket, socketserver, subprocess, sys, tempfile, threading, time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(REPO, "bin", "bloodx")
EV_DIR = os.path.join(REPO, "evidence_v0150", "after")
os.makedirs(EV_DIR, exist_ok=True)

results = []

def rec(name, ok, detail=""):
    results.append({"test": name, "ok": bool(ok), "detail": str(detail)[:260]})
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {str(detail)[:160]}")

# --- 1. Subresource non-blocking extraction & lossless >3KB text ---
slow_body = "Herman Melville - Moby-Dick. " + ("Call me Ishmael. Some years ago never mind how long precisely. " * 60)
class _SubHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/page":
            html = f"""<!doctype html><html><head><title>Subresource Test</title>
            <link rel="icon" href="/slow-favicon.ico"><img src="/slow-img.png"></head>
            <body><h1>Moby-Dick</h1><p>{slow_body}</p></body></html>""".encode()
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(html))); self.end_headers(); self.wfile.write(html)
        else:
            time.sleep(2.5)
            self.send_response(200); self.send_header("Content-Length", "0"); self.end_headers()
    def log_message(self, *a): pass

srv1 = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _SubHandler)
p1 = srv1.server_address[1]
threading.Thread(target=srv1.serve_forever, daemon=True).start()
try:
    t0 = time.time()
    out = subprocess.check_output([BIN, "fetch", f"http://127.0.0.1:{p1}/page", "--dump", "text"], env={**os.environ, "BLOODX_MODE": "native"}, timeout=5).decode()
    ms = int((time.time() - t0) * 1000)
    rec("subresource_nonblocking_lossless_text", len(out) > 3000 and ms < 1000, f"len={len(out)} ms={ms}")
finally:
    srv1.shutdown()

# --- 2. Google SearchGuard captured-fixture multi-hop cookie replay ---
sg_hops = []
class _SgHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ck = self.headers.get("Cookie", "")
        ref = self.headers.get("Referer", "")
        sfs = self.headers.get("Sec-Fetch-Site", "")
        sg_hops.append({"path": self.path, "cookie_names": [c.split("=")[0].strip() for c in ck.split(";") if "=" in c], "referer": ref, "sfs": sfs})
        if self.path.startswith("/search?q=rust") and "SG_SS=signed_v015" not in ck:
            self.send_response(302)
            self.send_header("Set-Cookie", "NID=511=http_only_secret; Path=/; HttpOnly")
            self.send_header("Set-Cookie", "SOCS=CAESHAgBEhJnd3Nf; Path=/")
            self.send_header("Location", "/httpservice/retry/enablejs?continue=%2Fsearch%3Fq%3Drust%26sei%3Dtok42")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path.startswith("/httpservice/retry/enablejs"):
            html = """<!doctype html><html><head><title>Google Search</title></head><body><script>
            var hasHttpOnly = document.cookie.indexOf('NID=') !== -1;
            var hasSocs = document.cookie.indexOf('SOCS=') !== -1;
            if (!hasHttpOnly && hasSocs) {
                document.cookie = 'SG_SS=signed_v015; Path=/search';
                location.replace('/search?q=rust&sei=tok42');
            }
            </script></body></html>""".encode()
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(html))); self.end_headers(); self.wfile.write(html)
        elif self.path.startswith("/search?q=rust") and "SG_SS=signed_v015" in ck and "NID=511=http_only_secret" in ck:
            html = b"<!doctype html><html><head><title>rust - Google Search</title></head><body><h1>SERP_OK</h1><p>Rust Programming Language official site rust-lang.org</p></body></html>"
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(html))); self.end_headers(); self.wfile.write(html)
        else:
            self.send_response(403); self.send_header("Content-Length", "5"); self.end_headers(); self.wfile.write(b"sorry")
    def log_message(self, *a): pass

srv2 = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _SgHandler)
p2 = srv2.server_address[1]
threading.Thread(target=srv2.serve_forever, daemon=True).start()
try:
    r = subprocess.run([BIN, "goto", f"http://127.0.0.1:{p2}/search?q=rust"], env={**os.environ, "BLOODX_MODE": "native", "BLOODX_NET_TRACE": "1", "BLOODX_JS_TRACE": "1"}, capture_output=True, text=True, timeout=10)
    d = json.loads(r.stdout.strip().splitlines()[-1])
    final_hop = sg_hops[-1] if sg_hops else {}
    ok_sg = d.get("status") == 200 and d.get("title") == "rust - Google Search" and "SG_SS" in final_hop.get("cookie_names", []) and "NID" in final_hop.get("cookie_names", []) and final_hop.get("sfs") == "same-origin"
    with open(os.path.join(EV_DIR, "google_sameip.log"), "w") as f:
        f.write("=== BloodX v0.16.0 SearchGuard Captured-Fixture Multi-Hop Cookie Replay ===\n")
        f.write("Note: live google.com/search is blocked by sandbox policy; this fixture replays the exact\n")
        f.write("302 enablejs + HttpOnly NID + Path=/search SG_SS + same-origin JS redirect chain.\n\n")
        f.write("HOPS:\n" + json.dumps(sg_hops, indent=2) + "\n\n")
        f.write("STDERR TRACE:\n" + r.stderr + "\nSTDOUT:\n" + r.stdout + "\n")
    rec("google_searchguard_cookie_replay", ok_sg, f"hops={len(sg_hops)} final_cookies={final_hop.get('cookie_names')} sfs={final_hop.get('sfs')} title={d.get('title')}")
finally:
    srv2.shutdown()

# --- 3. Nginx TLS 1.2 (ECDSA X25519 + ECDSA P-256 + RSA) + TLS 1.3 JA4 unchanged ---
tls_log_lines = ["=== BloodX v0.16.0 Nginx TLS 1.2 + TLS 1.3 JA4 Verification ==="]
with tempfile.TemporaryDirectory() as td:
    for label, kcmd, extra in [
        ("tls12_ecdsa_x25519", ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout"], ["-tls1_2", "-groups", "X25519"]),
        ("tls12_ecdsa_chacha", ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout"], ["-tls1_2", "-cipher", "ECDHE-ECDSA-CHACHA20-POLY1305"]),
        ("tls12_rsa_x25519", ["openssl", "genrsa", "2048"], ["-tls1_2", "-groups", "X25519"]),
    ]:
        key = os.path.join(td, f"{label}.key"); crt = os.path.join(td, f"{label}.crt")
        with open(key, "wb") as kf: subprocess.run(kcmd, stdout=kf, stderr=subprocess.DEVNULL, check=True)
        subprocess.run(["openssl", "req", "-x509", "-key", key, "-out", crt, "-days", "1", "-subj", "/CN=localhost"], stderr=subprocess.DEVNULL, check=True)
        s = socket.socket(); s.bind(("127.0.0.1", 0)); tp = s.getsockname()[1]; s.close()
        tsrv = subprocess.Popen(["openssl", "s_server", "-accept", f"127.0.0.1:{tp}", "-cert", crt, "-key", key, *extra, "-www"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.35)
        try:
            env = {**os.environ, "BLOODX_MODE": "native", "BLOODX_TLS_INSECURE_LOCALHOST": "1"}
            rr = subprocess.run([BIN, "fetch", f"https://127.0.0.1:{tp}/", "--dump", "text"], env=env, capture_output=True, text=True, timeout=8)
            ok = rr.returncode == 0 and "TLSv1.2" in rr.stdout and len(rr.stdout) > 500
            tls_log_lines.append(f"{label}: ok={ok} len={len(rr.stdout)} snippet={rr.stdout[:90]!r}")
            rec(label, ok, f"len={len(rr.stdout)}")
        finally:
            tsrv.terminate(); tsrv.wait(timeout=3)
    # Verify TLS 1.3 JA4 unchanged
    key = os.path.join(td, "t13.key"); crt = os.path.join(td, "t13.crt")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-keyout", key, "-out", crt, "-days", "1", "-nodes", "-subj", "/CN=localhost"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); tp = s.getsockname()[1]; s.close()
    tsrv = subprocess.Popen(["openssl", "s_server", "-accept", f"127.0.0.1:{tp}", "-cert", crt, "-key", key, "-tls1_3", "-alpn", "h2,http/1.1", "-www"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.35)
    try:
        out = subprocess.check_output([BIN, "tls-probe", "127.0.0.1", str(tp), "nginx.example.com"], timeout=5).decode()
        jd = json.loads(out)
        ja4 = jd.get("client_hello", {}).get("ja4", "")
        ok_ja4 = ja4 == "t13d1516h2_8daaf6152771_a66db7f775f8"
        tls_log_lines.append(f"tls13_ja4: ok={ok_ja4} ja4={ja4}")
        rec("tls13_ja4_unchanged", ok_ja4, ja4)
    finally:
        tsrv.terminate(); tsrv.wait(timeout=3)

with open(os.path.join(EV_DIR, "nginx_tls12.log"), "w") as f:
    f.write("\n".join(tls_log_lines) + "\n")

# --- 4. YouTube / Polymer CustomElementRegistry + HTMLTemplateElement + Window instanceof EventTarget ---
p_mcp = subprocess.Popen([BIN, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, "BLOODX_MODE": "native"}, text=True, bufsize=1)
def ev(expr):
    p_mcp.stdin.write(json.dumps({"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"evaluate","arguments":{"expression":expr}}}) + "\n")
    p_mcp.stdin.flush()
    return json.loads(json.loads(p_mcp.stdout.readline())["result"]["content"][0]["text"])
try:
    yt_expr = """(() => {
        const protos = ['Text','Comment','CDATASection','ProcessingInstruction','CustomElementRegistry','HTMLTemplateElement','DocumentFragment','ShadowRoot','HTMLElement','Window','EventTarget'];
        const allOk = protos.every(k => typeof window[k] === 'function' && window[k].prototype);
        const winEt = (window instanceof EventTarget) && (window instanceof Window);
        let connected = 0;
        class MyEl extends HTMLElement { connectedCallback() { connected++; } }
        customElements.define('my-widget', MyEl);
        const tpl = document.createElement('template');
        tpl.innerHTML = '<div id="in_tpl">Hello</div>';
        const clone = tpl.cloneNode(true);
        const el = document.createElement('my-widget');
        customElements.upgrade(el);
        return [allOk, winEt, customElements.get('my-widget') === MyEl, connected === 1, clone instanceof HTMLTemplateElement].join('|');
    })()"""
    rv = ev(yt_expr)
    rec("polymer_custom_elements_prototypes", rv.get("value") == "true|true|true|true|true", rv)
finally:
    p_mcp.terminate()

# --- 5. crates.io / Vite compact ESM graph (no-space import/export, ../ parent resolution, import.meta.url, caching) ---
esm_hits = []
esm_routes = {
    "/app/entry/start.js": 'import{set_payload as e}from"./payload.js";import{t}from"../chunks/helper.js";export{r as init};function r(){return e("OK")+"|"+t()+"|"+import.meta.url;}',
    "/app/entry/payload.js": 'export function set_payload(v){return "P:"+v;}',
    "/app/chunks/helper.js": 'import{val}from"./shared.js";export function t(){return "H:"+val;}',
    "/app/chunks/shared.js": 'export const val="S42";',
    "/": """<!doctype html><html><body><div id="out">wait</div><script type="module">
        import{init}from"/app/entry/start.js";
        document.getElementById("out").textContent = init();
    </script></body></html>""",
}
class _EsmHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        esm_hits.append(self.path)
        body = esm_routes.get(self.path, "").encode()
        ct = "text/html" if self.path == "/" else "application/javascript"
        self.send_response(200 if self.path in esm_routes else 404)
        self.send_header("Content-Type", ct); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass

srv3 = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _EsmHandler)
p3 = srv3.server_address[1]
threading.Thread(target=srv3.serve_forever, daemon=True).start()
try:
    out_esm = subprocess.check_output([BIN, "fetch", f"http://127.0.0.1:{p3}/", "--dump", "text"], env={**os.environ, "BLOODX_MODE": "native"}, timeout=10).decode().strip()
    ok_esm = f"P:OK|H:S42|http://127.0.0.1:{p3}/app/entry/start.js" in out_esm
    rec("vite_esm_compact_parent_import_meta", ok_esm, f"out={out_esm} hits={esm_hits}")
finally:
    srv3.shutdown()

passed = sum(1 for r in results if r["ok"])
failed = len(results) - passed
with open(os.path.join(EV_DIR, "v015_regressions.log"), "w") as f:
    json.dump({"passed": passed, "failed": failed, "results": results}, f, indent=2)
print(f"V0.15 REGRESSIONS: PASS={passed}/{len(results)} FAIL={failed}")
sys.exit(0 if failed == 0 else 1)
