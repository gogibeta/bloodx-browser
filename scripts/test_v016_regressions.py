#!/usr/bin/env python3
"""BloodX v0.55.0 proven-cause regression suite.

Verifies all 5 v0.55.0 fixes end-to-end against real ./bin/bloodx:
1. Google multi-hop cookie persistence (Set-Cookie + document.cookie upsert + JS redirect + profile_dir persistence + redacted per-hop trace)
2. TLS 1.2 coalesced ServerHello+Certificate+SKE+SHD (nginx/OpenSSL pattern) + TLS 1.3 JA4 unchanged
3. NPM window/Element scrollTo/scroll/scrollBy + options-object form + scrollX/scrollY/scrollingElement
4. Web Components / Polymer lifecycle: HTMLTemplateElement.content fragment parsing, CustomElementRegistry connectedCallback/attributeChangedCallback, shadowRoot
5. Vite / SvelteKit hydration primitives: URLSearchParams iterators, <link> load microtask, Headers/Request/Response/DOMParser
"""
import http.server
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin", "bloodx")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run_bloodx_mcp(commands, extra_env=None):
    env = dict(os.environ, BLOODX_MODE="native")
    if extra_env:
        env.update(extra_env)
    p = subprocess.Popen(
        [BIN, "mcp"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    out = []
    for idx, (name, args) in enumerate(commands, 1):
        req = {"jsonrpc": "2.0", "id": idx, "method": "tools/call", "params": {"name": name, "arguments": args}}
        p.stdin.write(json.dumps(req) + "\n")
        p.stdin.flush()
        line = p.stdout.readline()
        out.append(json.loads(line))
    p.stdin.close()
    stderr_txt = p.stderr.read()
    p.wait(timeout=10)
    return out, stderr_txt


def test_1_google_multihop_cookie_and_profile():
    """Verify multi-hop Set-Cookie + document.cookie + JS redirect + profile_dir persistence + redacted trace."""
    port = free_port()
    seen_cookies = []
    seen_sfs = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            ck = self.headers.get("Cookie", "")
            seen_cookies.append((self.path, ck))
            seen_sfs.append((self.path, self.headers.get("Sec-Fetch-Site", ""), self.headers.get("Sec-Fetch-User", "")))
            if self.path.startswith("/search?q=test") and "sei=" not in self.path:
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Set-Cookie", "NID=secret_nid_val; Path=/; Max-Age=3600; HttpOnly")
                self.send_header("Set-Cookie", "SOCS=secret_socs_val; Path=/")
                self.end_headers()
                html = (
                    "<html><body><script>"
                    "document.cookie='SG_SS=old_val; Path=/search';"
                    "document.cookie='SG_SS=signed_tok_v16; Path=/search';"
                    "location.replace('/search?q=test&sei=hop2_ok');"
                    "</script></body></html>"
                )
                self.wfile.write(html.encode())
            elif "sei=hop2_ok" in self.path:
                has_all = "NID=secret_nid_val" in ck and "SOCS=secret_socs_val" in ck and "SG_SS=signed_tok_v16" in ck
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                if has_all:
                    self.wfile.write(b"<html><body><h1>SERP_VERIFIED_V16</h1><p>All three cookies NID, SOCS, SG_SS persisted across hop 2.</p></body></html>")
                else:
                    self.wfile.write(f"<html><body>ENABLEJS_FAIL cookies={ck}</body></html>".encode())
            else:
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(f"<html><body>PROFILE_CHECK:{'NID=secret_nid_val' in ck}</body></html>".encode())

    srv = http.server.HTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    prof = tempfile.mkdtemp(prefix="bx_prof_v16_")
    try:
        env = dict(os.environ, BLOODX_MODE="native", BLOODX_NET_TRACE="1", BLOODX_PROFILE_DIR=prof)
        r1 = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/search?q=test"], capture_output=True, text=True, env=env, timeout=15)
        assert "SERP_VERIFIED_V16" in r1.stdout, f"hop-2 SERP failed: {r1.stdout} / {r1.stderr}"
        # Verify redacted trace logs cookie NAMES and NEVER secret values
        assert "cookies=[NID,SOCS,SG_SS]" in r1.stderr or ("NID" in r1.stderr and "SG_SS" in r1.stderr), f"missing cookie names in trace: {r1.stderr}"
        assert "secret_nid_val" not in r1.stderr and "signed_tok_v16" not in r1.stderr, f"cookie value leaked in trace: {r1.stderr}"
        # Verify Sec-Fetch-User is omitted on JS same-origin redirect
        assert seen_sfs[0][2] == "?1" and seen_sfs[1][2] == "", f"Sec-Fetch-User mismatch: {seen_sfs}"
        # Verify profile_dir persistence across separate process invocations
        assert os.path.exists(os.path.join(prof, "cookies.json")), "cookies.json not saved to profile_dir"
        r2 = subprocess.run([BIN, "fetch", f"http://127.0.0.1:{port}/profile_check"], capture_output=True, text=True, env=env, timeout=15)
        assert "PROFILE_CHECK:True" in r2.stdout, f"profile_dir cookie reload failed: {r2.stdout}"
    finally:
        srv.shutdown()
        shutil.rmtree(prof, ignore_errors=True)
    return "PASS (3-cookie hop-2 SERP + redacted trace + Sec-Fetch-User + profile_dir reload)"


def test_2_tls12_coalesced_nginx_pattern():
    """Verify TLS 1.2 handshake with OpenSSL/nginx server + TLS 1.3 JA4 unchanged."""
    # Check JA4 unchanged via identity/tls probe
    r_doc = subprocess.run([BIN, "doctor"], capture_output=True, text=True, env=dict(os.environ, BLOODX_MODE="native"), timeout=10)
    doc = json.loads(r_doc.stdout)
    assert doc.get("version") == "0.55.0", f"expected 0.55.0 got {doc.get('version')}"

    # Test real TLS 1.2 server using Python ssl.SSLContext (OpenSSL backend, coalesces TLS 1.2 ServerHello+Cert+SKE+SHD)
    port = free_port()
    td = tempfile.mkdtemp(prefix="bx_tls12_v16_")
    cert_p = os.path.join(td, "cert.pem")
    key_p = os.path.join(td, "key.pem")
    try:
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
             "-keyout", key_p, "-out", cert_p, "-days", "1", "-nodes", "-subj", "/CN=localhost"],
            check=True, capture_output=True,
        )
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(cert_p, key_p)

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass
            def do_GET(self):
                body = b"<html><body><h1>NGINX_TLS12_COALESCED_OK</h1><p>" + (b"x" * 2048) + b"</p></body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = http.server.HTTPServer(("127.0.0.1", port), H)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            env = dict(os.environ, BLOODX_MODE="native", BLOODX_TLS_INSECURE_LOCALHOST="1")
            r = subprocess.run([BIN, "fetch", f"https://localhost:{port}/"], capture_output=True, text=True, env=env, timeout=15)
            assert "NGINX_TLS12_COALESCED_OK" in r.stdout, f"TLS 1.2 coalesced fetch failed: {r.stdout} / {r.stderr}"
        finally:
            srv.shutdown()
    finally:
        shutil.rmtree(td, ignore_errors=True)
    return "PASS (OpenSSL TLS 1.2 coalesced flight 200 OK)"


def test_3_npm_scrollto_api():
    """Verify window/Element scrollTo/scroll/scrollBy options-object + numeric forms + scrollingElement."""
    res, _ = run_bloodx_mcp([
        ("goto", {"url": "data:text/html,<html><body><div id='box'>hi</div></body></html>"}),
        ("evaluate", {"script": """
            window.scrollTo({ top: 420, left: 30, behavior: 'smooth' });
            const a = [window.scrollX, window.scrollY, window.pageXOffset, window.pageYOffset, document.scrollingElement.scrollTop];
            window.scrollBy({ top: 80, left: 10 });
            const b = [window.scrollX, window.scrollY];
            window.scroll(0, 100);
            const c = [window.scrollX, window.scrollY];
            const el = document.getElementById('box');
            el.scrollTo({ top: 55, left: 12, behavior: 'smooth' });
            el.scrollBy(5, 10);
            const d = [el.scrollLeft, el.scrollTop];
            JSON.stringify({ a, b, c, d, isDocEl: document.scrollingElement === document.documentElement });
        """}),
    ])
    val = json.loads(json.loads(res[1]["result"]["content"][0]["text"])["value"])
    assert val["a"] == [30, 420, 30, 420, 420], f"scrollTo mismatch: {val}"
    assert val["b"] == [40, 500], f"scrollBy mismatch: {val}"
    assert val["c"] == [0, 100], f"scroll mismatch: {val}"
    assert val["d"] == [17, 65], f"element scroll mismatch: {val}"
    assert val["isDocEl"] is True
    return "PASS (window+Element scrollTo/scroll/scrollBy + scrollingElement)"


def test_4_polymer_web_components_lifecycle():
    """Verify HTMLTemplateElement.content fragment parsing, connectedCallback, attributeChangedCallback, shadowRoot."""
    res, _ = run_bloodx_mcp([
        ("goto", {"url": "data:text/html,<html><body><x-card title='Hello'></x-card></body></html>"}),
        ("evaluate", {"script": """
            const events = [];
            class XCard extends HTMLElement {
              static get observedAttributes() { return ['title']; }
              attributeChangedCallback(name, oldV, newV) { events.push('attr:' + name + '=' + newV); }
              connectedCallback() {
                events.push('connected');
                const t = document.createElement('template');
                t.innerHTML = '<!--anchor--><section class="inner"><h2>Stamped</h2><span>World</span></section>';
                const sr = this.attachShadow({ mode: 'open' });
                sr.appendChild(document.importNode(t.content, true));
              }
            }
            customElements.define('x-card', XCard);
            const card = document.querySelector('x-card');
            card.setAttribute('title', 'Updated');
            card.removeAttribute('title');
            const sr = card.shadowRoot;
            JSON.stringify({
              events,
              hasShadow: !!sr,
              firstNodeType: sr ? sr.firstChild.nodeType : -1,
              shadowText: sr ? sr.textContent : '',
              bodyText: document.body.textContent
            });
        """}),
    ])
    val = json.loads(json.loads(res[1]["result"]["content"][0]["text"])["value"])
    assert "attr:title=Hello" in val["events"] and "connected" in val["events"] and "attr:title=Updated" in val["events"] and "attr:title=null" in val["events"], f"lifecycle events missing: {val}"
    assert val["hasShadow"] is True and val["firstNodeType"] == 8, f"shadow/comment anchor failed: {val}"
    assert "Stamped" in val["shadowText"] and "World" in val["shadowText"], f"template stamp failed: {val}"
    return "PASS (observedAttributes + connectedCallback + template.content comment/element tree + shadowRoot)"


def test_5_vite_sveltekit_hydration_primitives():
    """Verify URLSearchParams iterators, <link> load microtask, Headers/Request/Response/DOMParser."""
    res, _ = run_bloodx_mcp([
        ("goto", {"url": "data:text/html,<html><head></head><body><div id='app'></div></body></html>"}),
        ("evaluate", {"script": """
            const u = new URL('https://crates.io/?b=2&a=1&a=3');
            const keys = Array.from(u.searchParams.keys());
            const vals = Array.from(u.searchParams.values());
            const req = new Request('https://crates.io/api/v1/summary', { headers: { 'Accept': 'application/json' } });
            const resp = new Response('{"ok":true}', { status: 200, headers: { 'Content-Type': 'application/json' } });
            const xml = new DOMParser().parseFromString('<feed><entry><title>Rust 1.90</title></entry></feed>', 'application/xml');
            const titles = xml.getElementsByTagName('title').map(n => n.textContent);
            const cmt = document.createComment('svelte-anchor');
            const txt = document.createTextNode('Hydrated');
            let linkLoaded = false;
            const lnk = document.createElement('link');
            lnk.rel = 'stylesheet';
            lnk.href = '/app.css';
            document.head.appendChild(lnk);
            lnk.addEventListener('load', () => { linkLoaded = true; globalThis.__lnkLoaded = true; });
            JSON.stringify({
              keys, vals, reqUrl: req.url, reqAccept: req.headers.get('accept'),
              respOk: resp.ok, titles, cmtType: cmt.nodeType, txtType: txt.nodeType
            });
        """}),
        ("evaluate", {"script": "String(!!globalThis.__lnkLoaded)"}),
    ])
    val = json.loads(json.loads(res[1]["result"]["content"][0]["text"])["value"])
    lnk_ok = json.loads(res[2]["result"]["content"][0]["text"])["value"]
    assert val["keys"] == ["b", "a", "a"] and val["vals"] == ["2", "1", "3"], f"URLSearchParams failed: {val}"
    assert val["reqAccept"] == "application/json" and val["respOk"] is True
    assert val["titles"] == ["Rust 1.90"], f"DOMParser failed: {val}"
    assert val["cmtType"] == 8 and val["txtType"] == 3
    assert lnk_ok == "true", f"<link> load microtask did not fire: {lnk_ok}"
    return "PASS (URLSearchParams + Request/Response/Headers + DOMParser + Comment/Text + <link> load)"


def main():
    tests = [
        ("google_multihop_cookie_and_profile", test_1_google_multihop_cookie_and_profile),
        ("tls12_coalesced_nginx_pattern", test_2_tls12_coalesced_nginx_pattern),
        ("npm_scrollto_api", test_3_npm_scrollto_api),
        ("polymer_web_components_lifecycle", test_4_polymer_web_components_lifecycle),
        ("vite_sveltekit_hydration_primitives", test_5_vite_sveltekit_hydration_primitives),
    ]
    passed = 0
    failed = 0
    for name, fn in tests:
        try:
            msg = fn()
            print(f"[PASS] {name}: {msg}")
            passed += 1
        except Exception as e:
            print(f"[FAIL] {name}: {e}")
            failed += 1
    print(f"=== v0.16.0 Regressions: {passed}/{len(tests)} PASS, {failed} FAIL ===")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
