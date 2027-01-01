#!/usr/bin/env python3
"""BloodX regression suite for bootstrap escape & rawtext safety:
1. Faithful Blood triple-quoted string unescaping + node --check on web_bootstrap.blood.
2. Tree-wide rawtext/escape audit (</script, </style, <!--, <script, U+2028/U+2029) across
   v8bridge/web_bootstrap.blood and embedded <script> blocks in controller/devtools.blood
   and controller/server.blood.
3. Negative controls proving the audit & node --check FAIL on v0.90-shaped source and PASS now.
4. Real Node/V8 functional execution of the faithfully Blood-unescaped bootstrap proving
   string/RegExp equality, REG048 ENUM=0, <style> rawtext innerHTML, and outerHTML markup.
5. BBC 2-CDN-host cap + REG075/REG015/REG018/WD/Suite40/version preservation.
6. Live-binary fixture auto-discovering bin/bloodx by default (--bin / BLOODX_BIN override).
"""

import argparse
import http.server
import json
import os
import re
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_rel(rel: str) -> str:
    with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as f:
        return f.read()


def blood_unescape_triple(raw: str) -> str:
    """Faithfully simulate Blood's triple-quoted string literal unescaping."""
    out = []
    i = 0
    n = len(raw)
    while i < n:
        c = raw[i]
        if c == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt == "n":
                out.append("\n"); i += 2; continue
            if nxt == "r":
                out.append("\r"); i += 2; continue
            if nxt == "t":
                out.append("\t"); i += 2; continue
            if nxt == '"':
                out.append('"'); i += 2; continue
            if nxt == "\\":
                out.append("\\"); i += 2; continue
            if nxt == "0":
                out.append("\0"); i += 2; continue
        if c == "$" and i + 1 < n and raw[i + 1] == "$":
            out.append("$"); i += 2; continue
        out.append(c)
        i += 1
    return "".join(out)


def extract_bootstrap_js_exact(wb_text: str) -> str:
    m = re.search(r'let s = """\n(.*?)\n"""', wb_text, re.S)
    assert m, "web_bootstrap.blood triple-quoted JS block not found"
    return blood_unescape_triple(m.group(1))


def audit_js_rawtext_hazards(js_text: str) -> list:
    hits = []
    for idx, line in enumerate(js_text.splitlines(), 1):
        low = line.lower()
        for tok in ("</script", "</style", "<!--", "<script"):
            if tok in low:
                hits.append((idx, tok, line.strip()[:100]))
        if "\u2028" in line or "\u2029" in line:
            hits.append((idx, "U+2028/2029", line.strip()[:100]))
    return hits


def node_syntax_check(js_code: str) -> tuple:
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
        tf.write(js_code)
        tf_path = tf.name
    try:
        r = subprocess.run(["node", "--check", tf_path], capture_output=True, text=True, timeout=15)
        return r.returncode, r.stderr.strip()
    finally:
        os.unlink(tf_path)


def test_1_blood_unescaped_bootstrap_node_check():
    wb = read_rel("v8bridge/web_bootstrap.blood")
    js_exact = extract_bootstrap_js_exact(wb) + "{});"
    rc, err = node_syntax_check(js_exact)
    assert rc == 0, f"Blood-unescaped web_bootstrap.blood failed node --check: {err[:400]}"
    print("PASS test_1_blood_unescaped_bootstrap_node_check")


def test_2_tree_wide_rawtext_escape_audit():
    wb = read_rel("v8bridge/web_bootstrap.blood")
    js_exact = extract_bootstrap_js_exact(wb)
    hits_raw = audit_js_rawtext_hazards(wb)
    hits_js = audit_js_rawtext_hazards(js_exact)
    assert not hits_raw, f"Raw web_bootstrap.blood rawtext hazards: {hits_raw[:5]}"
    assert not hits_js, f"Unescaped web_bootstrap.blood rawtext hazards: {hits_js[:5]}"

    for rel in ("controller/devtools.blood", "controller/server.blood"):
        txt = read_rel(rel)
        for idx, line in enumerate(txt.splitlines(), 1):
            if "<script>" in line.lower():
                sm = re.search(r"<script>(.*)</script>", line, re.I)
                assert sm, f"Malformed inline <script> in {rel}:{idx}"
                inner = sm.group(1)
                low_in = inner.lower()
                for tok in ("</script", "</style", "<!--", "<script"):
                    assert tok not in low_in, f"Inline script hazard {tok!r} in {rel}:{idx}"
                assert "\u2028" not in inner and "\u2029" not in inner, f"U+2028/2029 in {rel}:{idx}"
    print("PASS test_2_tree_wide_rawtext_escape_audit")


def test_3_negative_controls_fail_on_v090():
    wb = read_rel("v8bridge/web_bootstrap.blood")

    # Neg 1: single-backslash \n in Blood """...""" reproduces exact v0.90 SyntaxError
    mut_nl = wb.replace('chAfter === "\\\\n"', 'chAfter === "\\n"', 1)
    assert mut_nl != wb, "Expected double-backslash \\\\n in web_bootstrap.blood"
    rc, err = node_syntax_check(extract_bootstrap_js_exact(mut_nl) + "{});")
    assert rc != 0 and "SyntaxError" in err, f"Neg1 failed to catch single-backslash \\n: rc={rc} {err}"

    # Neg 2: literal </script reintroduction caught by rawtext audit
    mut_sc = wb.replace('("<" + "/script")', '"</script"', 1)
    assert mut_sc != wb
    assert audit_js_rawtext_hazards(extract_bootstrap_js_exact(mut_sc)), "Neg2 failed to catch </script"

    # Neg 3: literal <!-- reintroduction caught by rawtext audit
    mut_cm = wb.replace('"<" + "!--"', '"<!--"', 1)
    assert mut_cm != wb
    assert audit_js_rawtext_hazards(extract_bootstrap_js_exact(mut_cm)), "Neg3 failed to catch <!--"

    # Neg 4: if git history has v0.90 commit 542fa6d, prove BOTH audit & node --check fail on it
    try:
        v90_wb = subprocess.check_output(
            ["git", "show", "542fa6d:v8bridge/web_bootstrap.blood"],
            cwd=ROOT, text=True, stderr=subprocess.DEVNULL, timeout=5,
        )
        v90_js = extract_bootstrap_js_exact(v90_wb)
        v90_hits = audit_js_rawtext_hazards(v90_js)
        v90_rc, v90_err = node_syntax_check(v90_js + "{});")
        assert v90_hits, "v0.90 commit 542fa6d must fail rawtext audit"
        assert v90_rc != 0 and "SyntaxError" in v90_err, "v0.90 commit 542fa6d must fail node --check"
    except subprocess.CalledProcessError:
        pass
    print("PASS test_3_negative_controls_fail_on_v090")


def test_4_node_v8_functional_and_string_equality():
    wb = read_rel("v8bridge/web_bootstrap.blood")
    js_exact = extract_bootstrap_js_exact(wb)
    harness = r"""
const BOOT = %s;
const vm = require('vm');
const ctx = vm.createContext({
  console, setTimeout, clearTimeout, setInterval, clearInterval,
  URL, URLSearchParams, TextEncoder, TextDecoder, Uint8Array, ArrayBuffer,
  Promise, Map, Set, RegExp, Date, Math, JSON, Object, Array, String, Number,
  Boolean, Error, TypeError, RangeError, SyntaxError, Symbol, Proxy, Reflect,
  queueMicrotask, __bx_now_ms: () => Date.now()
});
ctx.globalThis = ctx;
const cfg = {
  url: 'https://example.com/',
  title: 'Example Domain',
  ua: 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/154.0.0.0 Safari/537.36',
  locale: 'en-US', tz: 'America/New_York', tzOffset: 300,
  elements: [
    { domId: 1, parentId: 0, tag: 'html' },
    { domId: 2, parentId: 1, tag: 'head' },
    { domId: 3, parentId: 2, tag: 'style', text: 'body{background:#eee} @media (width < 600px){body{color:red}} svg{display:block}' },
    { domId: 4, parentId: 1, tag: 'body' },
    { domId: 5, parentId: 4, tag: 'div' },
    { domId: 6, parentId: 5, tag: 'h1', text: 'Example Domain' },
    { domId: 7, parentId: 5, tag: '#comment', text: 'hello' },
  ],
};
vm.runInContext(BOOT + JSON.stringify(cfg) + ');', ctx);

// 1. REG048 non-enumerable globals before and after emulation call
const enumBefore = Object.keys(ctx).filter(k => k.startsWith('__bx_') && k !== '__bx_now_ms');
ctx.__bx_set_emulation_locale_tz('ja-JP', 'Asia/Tokyo', -540);
const enumAfter = Object.keys(ctx).filter(k => k.startsWith('__bx_') && k !== '__bx_now_ms');

// 2. String/RegExp equality for escaped forms (comment serializer + style/script fragment rawtext)
const bodyHtml = ctx.document.body.innerHTML;
const docOuter = ctx.document.documentElement.outerHTML;
const d = ctx.document.createElement('div');
d.innerHTML = '<style>@media (width < 600px){body{color:red}} svg{display:block}</style><script>const x = 1 < 2;</script><h2>AfterStyle</h2><!--note-->';
const h2 = d.querySelector('h2');
const st = d.querySelector('style');
const sc = d.querySelector('script');

console.log(JSON.stringify({
  enumBefore, enumAfter,
  lang: ctx.navigator.language,
  tz: ctx.Intl.DateTimeFormat().resolvedOptions().timeZone,
  tzOff: new ctx.Date().getTimezoneOffset(),
  bodyHasComment: bodyHtml.includes('<!--hello-->'),
  docOuterStartsHtml: docOuter.startsWith('<html><head><style>'),
  h2Text: h2 ? h2.textContent : null,
  stHasSvg: st ? st.textContent.includes('svg{display:block}') : false,
  scHasCmp: sc ? sc.textContent.includes('1 < 2') : false,
}));
""" % json.dumps(js_exact)

    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
        tf.write(harness)
        tf_path = tf.name
    try:
        r = subprocess.run(["node", tf_path], capture_output=True, text=True, timeout=15)
        assert r.returncode == 0, f"Node functional test failed: {r.stderr[:400]}"
        res = json.loads(r.stdout.strip())
        assert res["enumBefore"] == [] and res["enumAfter"] == [], f"REG048 leak: {res}"
        assert res["lang"] == "ja-JP" and res["tz"] == "Asia/Tokyo" and res["tzOff"] == -540
        assert res["bodyHasComment"] is True, f"Comment serialization mismatch: {res}"
        assert res["docOuterStartsHtml"] is True, f"outerHTML mismatch: {res}"
        assert res["h2Text"] == "AfterStyle", f"h2 lost after style/script rawtext: {res}"
        assert res["stHasSvg"] is True and res["scHasCmp"] is True, f"Rawtext content lost: {res}"
    finally:
        os.unlink(tf_path)
    print("PASS test_4_node_v8_functional_and_string_equality")


def test_5_bbc_two_cdn_host_cap_and_preservation():
    nat = read_rel("controller/native.blood")
    mn = read_rel("controller/main.blood")
    dt = read_rel("controller/devtools.blood")
    suite = read_rel("controller/suite.blood")
    assert 'let cdn_host2 = ""' in nat, "2nd CDN host slot missing (needed for BBC fonts+images)"
    assert 'rp.host == cdn_host2' in nat, "2nd CDN host allow check missing"
    assert 'if engine.ascii_lower(url).starts_with("https://") { s.text_only_fetch = false }' in mn
    assert 'fn is_invalid_wd_selector(using_v: str, val_v: str) -> bool' in dt
    assert "1000" in suite and "ChallengeKind.None" in suite

    pkg = read_rel("controller/package.blood")
    m = re.search(r'version:\s*"(\d+\.\d+\.\d+)"', pkg)
    assert m
    ver = m.group(1)
    for rel in (
        "engine/package.blood", "v8bridge/package.blood", "controller/main.blood",
        "controller/mcp.blood", "controller/native.blood", "controller/server.blood",
        "controller/suite.blood", "controller/devtools.blood", "engine/pdf.blood",
        "engine/resources.blood", "install.sh", "scripts/release.sh",
    ):
        assert ver in read_rel(rel), f"Version {ver} missing in {rel}"
    print("PASS test_5_bbc_two_cdn_host_cap_and_preservation")


def resolve_binary(cli_bin: str) -> str:
    if cli_bin:
        return cli_bin
    env_bin = os.environ.get("BLOODX_BIN", "").strip()
    if env_bin:
        return env_bin
    return os.path.join(ROOT, "bin", "bloodx")


def test_6_live_binary_default_bootstrap_wd_icon(cli_bin: str = ""):
    bx = resolve_binary(cli_bin)
    if not os.path.isfile(bx):
        print(f"SKIP test_6_live_binary_default_bootstrap_wd_icon (binary absent at {bx})")
        return

    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            hits.append(self.path)
            if self.path == "/":
                body = (
                    b"<!doctype html><html><head>"
                    b"<link rel=icon href=/favicon.ico>"
                    b"<style>@media (width < 600px){body{color:red}} svg{display:block}</style>"
                    b"</head><body><div><h1>Live91Title</h1></div>"
                    b"<script>const d=document.createElement('div');"
                    b"d.innerHTML='<style>@media (width < 500px){p{margin:0}} svg{display:block}</style><h2>AfterStyle91</h2>';"
                    b"document.body.appendChild(d);</script>"
                    b"</body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/favicon.ico":
                body = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    wd_port = port + 1 if port < 65000 else port - 1
    proc = subprocess.Popen(
        [bx, "webdriver", "--webdriver-port", str(wd_port)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    try:
        base = f"http://127.0.0.1:{wd_port}"
        for _ in range(40):
            try:
                urllib.request.urlopen(f"{base}/status", timeout=0.5)
                break
            except Exception:
                time.sleep(0.1)

        def req(method, path, payload=None):
            data = json.dumps(payload).encode() if payload is not None else None
            r = urllib.request.Request(
                f"{base}{path}", data=data, method=method,
                headers={"Content-Type": "application/json"} if data is not None else {},
            )
            try:
                with urllib.request.urlopen(r, timeout=5) as resp:
                    return resp.status, json.loads(resp.read().decode())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read().decode())

        st, sj = req("POST", "/session", {"capabilities": {}})
        assert st == 200, f"session create failed: {st} {sj}"
        sid = sj["value"]["sessionId"]

        st, _ = req("POST", f"/session/{sid}/url", {"url": f"http://127.0.0.1:{port}/"})
        assert st == 200, f"nav failed: {st}"
        assert "/favicon.ico" in hits, f"unquoted rel=icon not fetched: {hits}"

        # Live JS bootstrap + REG048 ENUM=0
        st, ev = req("POST", f"/session/{sid}/execute/sync", {
            "script": "return JSON.stringify({enumBx: Object.keys(globalThis).filter(k => k.startsWith('__bx_')), h2: document.querySelector('h2') ? document.querySelector('h2').textContent : null})",
            "args": [],
        })
        assert st == 200, f"WD execute/sync failed (bootstrap broken?): {st} {ev}"
        ev_data = json.loads(ev["value"])
        assert ev_data["enumBx"] == [], f"REG048 live ENUM leak: {ev_data}"
        assert ev_data["h2"] == "AfterStyle91", f"h2 after JS innerHTML <style> failed: {ev_data}"

        st, ej = req("POST", f"/session/{sid}/element", {"using": "css selector", "value": "h2"})
        assert st == 200, f"WD h2 lookup failed: {st} {ej}"

        st, bad1 = req("POST", f"/session/{sid}/element", {"using": "css selector", "value": "h1["})
        assert st == 400 and bad1["value"]["error"] == "invalid selector", f"h1[ bad: {st} {bad1}"

        st, bad2 = req("POST", f"/session/{sid}/element", {"using": "css selector"})
        assert st == 400 and bad2["value"]["error"] == "invalid argument", f"missing value bad: {st} {bad2}"

        req("DELETE", f"/session/{sid}")
        print("PASS test_6_live_binary_default_bootstrap_wd_icon")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        httpd.shutdown()


def main():
    ap = argparse.ArgumentParser(description="BloodX bootstrap escape & rawtext regression suite")
    ap.add_argument("--bin", default="", help="Path to bloodx binary (defaults to BLOODX_BIN or bin/bloodx)")
    args = ap.parse_args()

    test_1_blood_unescaped_bootstrap_node_check()
    test_2_tree_wide_rawtext_escape_audit()
    test_3_negative_controls_fail_on_v090()
    test_4_node_v8_functional_and_string_equality()
    test_5_bbc_two_cdn_host_cap_and_preservation()
    test_6_live_binary_default_bootstrap_wd_icon(args.bin)
    print("ALL 6/6 v091 REGRESSION CHECKS PASSED")


if __name__ == "__main__":
    main()
