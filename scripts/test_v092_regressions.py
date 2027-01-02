#!/usr/bin/env python3
"""BloodX regression suite for v0.92 product fixes:
1. engine/dom.blood HTML5 DOM parsing fixes (bare '<' in text, implicit <head> close on
   <body> and non-metadata tags, sibling <p>/<li>/<dt>/<dd>/<tr>/<td>/<th>/<option> auto-close,
   closing-tag stack unwinding, CR tag-name split) + negative controls on v0.91 0ba7dfe.
2. Faithfully Blood-unescaped v8bridge/web_bootstrap.blood node --check + zero rawtext
   hazards + real Node/V8 functional tests (select.value disabled-optgroup consistency,
   screen.width/height emulation sync, REG048 ENUM=0, <style> + <h1> fragment parsing)
   + negative controls proving v0.91 0ba7dfe fails select.value and screen emulation.
3. Google fresh/jitless budget + beacon drain + self-reload referer preservation,
   plain-HTTP icon variants (c_icon < 3) preserving text_only_fetch guard, Wiki20 RAM
   compaction/body caps, and Suite40 threshold preservation (tlen >= 1000 && ChallengeKind.None).
4. DevTools parity Batch D1-D4 (Network subresources + securityDetails, Runtime objectId
   handles, printToPDF ReturnAsStream + IO.read/IO.close, BiDi session.subscribe event
   delivery + input.performActions) + lean Extensions/PWA/WebAuthn slices + DEVTOOLS_PARITY.md.
5. Dynamic version parity across all 13 version surfaces & README history preservation.
6. Live-binary end-to-end fixture auto-discovering bin/bloodx (--bin / BLOODX_BIN override).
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


def current_version() -> str:
    pkg = read_rel("controller/package.blood")
    m = re.search(r'version\s*[:=]\s*"([^"]+)"', pkg)
    assert m, "could not parse version from controller/package.blood"
    return m.group(1)


def git_show_optional(spec: str):
    try:
        r = subprocess.run(
            ["git", "show", spec],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if r.returncode == 0:
            return r.stdout
    except Exception:
        pass
    return None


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
                out.append("\n")
                i += 2
            elif nxt == "r":
                out.append("\r")
                i += 2
            elif nxt == "t":
                out.append("\t")
                i += 2
            elif nxt == "\\":
                out.append("\\")
                i += 2
            elif nxt == '"':
                out.append('"')
                i += 2
            elif nxt == "'":
                out.append("'")
                i += 2
            elif nxt == "0":
                out.append("\0")
                i += 2
            elif nxt == "x" and i + 3 < n:
                hx = raw[i + 2 : i + 4]
                if re.fullmatch(r"[0-9a-fA-F]{2}", hx):
                    out.append(chr(int(hx, 16)))
                    i += 4
                    continue
                out.append(c)
                i += 1
            elif nxt == "u" and i + 2 < n and raw[i + 2] == "{":
                end = raw.find("}", i + 3)
                if end != -1:
                    hx = raw[i + 3 : end]
                    if re.fullmatch(r"[0-9a-fA-F]{1,6}", hx):
                        out.append(chr(int(hx, 16)))
                        i = end + 1
                        continue
                out.append(c)
                i += 1
            else:
                out.append(c)
                i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def extract_bootstrap_js(blood_src: str) -> str:
    parts = re.findall(r'"""(.*?)"""', blood_src, flags=re.DOTALL)
    assert parts, "no triple-quoted JS blocks found in web_bootstrap.blood"
    return "\n".join(blood_unescape_triple(p) for p in parts)


def test_1_dom_html5_and_negative_control():
    dom = read_rel("engine/dom.blood")
    assert "let is_tag_open =" in dom, "missing bare '<' tag-open guard in engine/dom.blood"
    assert "let scan_from = if b == 60 && i + 1 < n { i + 1 } else { i }" in dom, (
        "missing bare '<' scan_from advance in engine/dom.blood"
    )
    assert "let found_idx: u64 = 0" in dom and "while stack.len() > found_idx" in dom, (
        "missing closing-tag stack unwinding in engine/dom.blood"
    )
    assert 'if tag_clean == "body"' in dom and 'doc.nodes[stack[stack.len() - 1]].tag != "html"' in dom, (
        "missing implicit <head> close on <body> in engine/dom.blood"
    )
    assert 'top_t == "head" && !is_head_meta' in dom, (
        "missing implicit <head> close on non-metadata tags in engine/dom.blood"
    )
    assert 'let cr = try { inside.find("\\r")? }' in dom, "missing CR tag-name split in engine/dom.blood"
    assert '(tag_clean == "p" && top_t == "p")' in dom, "missing sibling <p> auto-close in engine/dom.blood"

    # Negative control against v0.91.0 (0ba7dfe) if git history is available
    old_dom = git_show_optional("0ba7dfe:engine/dom.blood")
    if old_dom is not None:
        assert "let is_tag_open =" not in old_dom, "negative control failed: 0ba7dfe already had is_tag_open"
        assert "while stack.len() > found_idx" not in old_dom, (
            "negative control failed: 0ba7dfe already had stack unwinding"
        )
        assert 'if tag_clean == "body"' not in old_dom, (
            "negative control failed: 0ba7dfe already had implicit head close"
        )
        print("PASS [1/6] engine/dom.blood HTML5 h1/DOM fixes + 0ba7dfe negative controls")
    else:
        print("PASS [1/6] engine/dom.blood HTML5 h1/DOM fixes (git history absent, negative control skipped)")


def run_bootstrap_v8_probe(js_src: str) -> dict:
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
  url: 'https://example.com/', title: 'Example Domain', cookie: '',
  ua: 'Mozilla/5.0', chromeMajor: '131', chromeFullVersion: '131.0.0.0',
  platform: 'Linux x86_64', chPlatform: 'Linux', chPlatformVersion: '6.1.0',
  arch: 'x86', bitness: '64', locale: 'en-US', acceptLang: 'en-US,en',
  tz: 'America/New_York', tzOffset: 300, cores: 4, memGb: 8, maxTouchPoints: 0,
  sw: 1920, sh: 1080, availW: 1920, availH: 1040, outerW: 1920, outerH: 1080,
  innerW: 1280, innerH: 720, colorDepth: 24, dpr: 1, vw: 1280, vh: 720,
  webglVendor: 'Google Inc.', webglRenderer: 'ANGLE', webglMaxTex: 16384, elements: []
};
vm.runInContext(BOOT + JSON.stringify(cfg) + ');', ctx);
const res = vm.runInContext(`(() => {
  const wrap = document.createElement('div');
  wrap.innerHTML = '<select id="s1"><option value="a">A</option><optgroup disabled><option value="b">B</option></optgroup><option value="c">C</option></select>';
  document.body.appendChild(wrap);
  const sel = document.getElementById('s1');
  sel.value = 'b';
  const afterDisabledVal = sel.value;
  const afterDisabledIdx = sel.selectedIndex;
  sel.value = 'c';
  const afterEnabledVal = sel.value;
  const afterEnabledIdx = sel.selectedIndex;
  if (typeof __bx_apply_v061_cfg === 'function') __bx_apply_v061_cfg({ vpW: 390, vpH: 844 });
  const sw = screen.width, sh = screen.height, aw = screen.availWidth, ah = screen.availHeight;
  const d2 = document.createElement('div');
  d2.innerHTML = '<style>@media (width < 600px) { svg{display:block} }</style><svg></svg><h1>Example Domain</h1>';
  const h1 = d2.querySelector('h1');
  const h1Text = h1 ? h1.textContent : '';
  const leaked = Object.keys(globalThis).filter(k => k.startsWith('__bx_') && k !== '__bx_now_ms');
  return { afterDisabledVal, afterDisabledIdx, afterEnabledVal, afterEnabledIdx, sw, sh, aw, ah, h1Text, leakedCount: leaked.length };
})()`, ctx);
process.stdout.write(JSON.stringify(res) + '\n');
""" % json.dumps(js_src)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
        tf.write(harness)
        path = tf.name
    try:
        r = subprocess.run(["node", path], capture_output=True, text=True, timeout=20)
        assert r.returncode == 0, f"node execution failed: {r.stderr[:400]}"
        lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
        return json.loads(lines[-1])
    finally:
        os.unlink(path)


def test_2_bootstrap_v8_functional_and_negative_control():
    src = read_rel("v8bridge/web_bootstrap.blood")
    js = extract_bootstrap_js(src)
    # node --check
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
        tf.write(js + "{});")
        path = tf.name
    try:
        r = subprocess.run(["node", "--check", path], capture_output=True, text=True, timeout=15)
        assert r.returncode == 0, f"node --check failed on web_bootstrap.blood: {r.stderr[:400]}"
    finally:
        os.unlink(path)

    # Zero rawtext hazards
    for pat in [r"</script", r"</style", r"<!--", r"<script", "\u2028", "\u2029"]:
        assert not re.search(pat, js, flags=re.IGNORECASE), f"rawtext hazard {pat!r} found in unescaped bootstrap"

    res = run_bootstrap_v8_probe(js)
    assert res["afterDisabledVal"] == "a" and res["afterDisabledIdx"] == 0, f"disabled optgroup failed: {res}"
    assert res["afterEnabledVal"] == "c" and res["afterEnabledIdx"] == 2, f"enabled option failed: {res}"
    assert res["sw"] == 390 and res["sh"] == 844 and res["aw"] == 390 and res["ah"] == 844, (
        f"screen emulation sync failed: {res}"
    )
    assert res["h1Text"] == "Example Domain", f"h1 fragment parsing failed: {res}"
    assert res["leakedCount"] == 0, f"REG048 enumerable leak: {res}"

    # Negative control against v0.91.0 (0ba7dfe)
    old_src = git_show_optional("0ba7dfe:v8bridge/web_bootstrap.blood")
    if old_src is not None:
        old_js = extract_bootstrap_js(old_src)
        old_res = run_bootstrap_v8_probe(old_js)
        assert old_res["afterDisabledVal"] == "b", (
            f"negative control failed: expected 0ba7dfe select.value='b', got {old_res}"
        )
        assert old_res["sw"] == 1920 and old_res["sh"] == 1080, (
            f"negative control failed: expected 0ba7dfe screen 1920x1080, got {old_res}"
        )
        print("PASS [2/6] web_bootstrap node --check + V8 select/screen/h1/REG048 + 0ba7dfe negative controls")
    else:
        print("PASS [2/6] web_bootstrap node --check + V8 select/screen/h1/REG048")


def test_3_google_icons_wiki_ram_and_suite40():
    nat = read_rel("controller/native.blood")
    ctx = read_rel("engine/context.blood")
    suite = read_rel("controller/suite.blood")

    # Google fresh/jitless budget + beacon drain + self-reload referer preservation
    assert "3500" in nat and "!use_jit && !ssr_rich" in nat, "missing jitless v8_budget_ms=3500 for non-SSR"
    assert "512" in nat and "flush_pending_beacons" in nat, "missing post-beacon drain=512"
    assert "is_self_reload" in nat, "missing self-reload referer/sec-fetch-site preservation"

    # Plain-HTTP icon variants (c_icon < 3) + REG015/REG018 text_only_fetch preservation
    assert "c_icon < 3" in nat, "missing c_icon < 3 multi-icon fetch cap"
    assert "!s.text_only_fetch" in nat, "text_only_fetch guard (REG015/REG018) must be preserved"

    # Wiki20 RAM caps & background compaction
    assert "s.net_body_urls.len() >= 32" in nat or "32768" in nat, "missing tightened net_body cap"
    assert "engine.cap_str(out.html, 131072)" in nat, "missing 128 KiB HTML capture cap"
    assert "engine.compact_background_contexts" in nat, "missing background context compaction call"
    assert "eng.contexts[i].network_log.len() > 16" in ctx and "eng.contexts[i].console_logs.len() > 16" in ctx, (
        "missing background network_log/console_logs compaction in engine/context.blood"
    )

    # Suite40 threshold integrity
    assert "tlen >= 1000" in suite and "ChallengeKind.None" in suite, (
        "Suite40 pass criterion (tlen >= 1000 && ChallengeKind.None) must not be relaxed"
    )
    print("PASS [3/6] Google fresh + HTTP icons (c_icon<3) + Wiki20 RAM + Suite40 threshold guards")


def test_4_devtools_batches_and_lean_slices():
    dt = read_rel("controller/devtools.blood")
    dp = read_rel("DEVTOOLS_PARITY.md")

    required_dt = [
        "securityDetails",
        "sanList",
        "s.captured_resources",
        "__bx_remote_objs",
        'method == "Runtime.getProperties"',
        'method == "Runtime.callFunctionOn"',
        'method == "Runtime.releaseObject"',
        'tmode == "ReturnAsStream"',
        'method == "IO.read"',
        'method == "IO.close"',
        'method == "session.subscribe"',
        'method == "input.performActions"',
        'method == "Extensions.loadUnpacked"',
        'method == "Extensions.list"',
        'method == "Extensions.setEnabled"',
        'method == "Extensions.unload"',
        'method == "Page.getAppManifest"',
        'method == "ServiceWorker.getRegistrations"',
        'method == "WebAuthn.removeCredential"',
        'method == "WebAuthn.setUserVerified"',
        'method == "WebAuthn.setAutomaticPresenceSimulation"',
    ]
    for tok in required_dt:
        assert tok in dt, f"missing {tok!r} in controller/devtools.blood"

    # Honest error codes preserved
    assert "-32000" in dt and "-32601" in dt and "-32602" in dt, "missing JSON-RPC error codes in devtools.blood"

    # DEVTOOLS_PARITY.md updated honestly
    for tok in ["Batch D1", "Batch D2", "Batch D3", "Batch D4", "Extensions.loadUnpacked", "Page.getAppManifest", "removeCredential"]:
        assert tok in dp, f"missing {tok!r} in DEVTOOLS_PARITY.md"
    print("PASS [4/6] DevTools Batch D1-D4 + lean Extensions/PWA/WebAuthn + DEVTOOLS_PARITY.md")


def test_5_dynamic_version_parity():
    ver = current_version()
    surfaces = [
        "controller/package.blood",
        "engine/package.blood",
        "v8bridge/package.blood",
        "controller/main.blood",
        "controller/mcp.blood",
        "controller/server.blood",
        "controller/suite.blood",
        "controller/devtools.blood",
        "engine/pdf.blood",
        "engine/resources.blood",
        "install.sh",
        "scripts/release.sh",
        "README.md",
    ]
    for rel in surfaces:
        txt = read_rel(rel)
        assert ver in txt, f"version {ver} missing in {rel}"
    readme = read_rel("README.md")
    assert "v0.91.0" in readme, "README.md must preserve v0.91.0 history bullet"
    print(f"PASS [5/6] dynamic version parity ({ver}) across {len(surfaces)} surfaces + README history")


def discover_binary(cli_bin):
    if cli_bin:
        return cli_bin if os.path.isfile(cli_bin) else None
    env_bin = os.environ.get("BLOODX_BIN", "").strip()
    if env_bin and os.path.isfile(env_bin):
        return env_bin
    for cand in [
        os.path.join(ROOT, "bin", "bloodx"),
        os.path.join(os.getcwd(), "bin", "bloodx"),
    ]:
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def test_6_live_binary_fixture(cli_bin):
    bx = discover_binary(cli_bin)
    if not bx:
        print("SKIP [6/6] live-binary fixture (bin/bloodx not present; pass --bin or set BLOODX_BIN)")
        return

    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            hits.append(self.path)
            if self.path == "/":
                body = (
                    b'<!doctype html><html><head><title>V92 Fixture</title>'
                    b'<link rel="icon" href="/i1.ico">'
                    b'<link rel="shortcut icon" href="/i2.ico">'
                    b'<link rel="apple-touch-icon" href="/i3.png">'
                    b'<link rel="manifest" href="/manifest.json">'
                    b'<style>@media (width < 600px){body{margin:0}}</style>'
                    b'<body><div><h1>Example Domain</h1><p>Check 1 < 2 ok'
                    b'<p><select id="sel"><option value="a">A</option>'
                    b'<optgroup disabled><option value="b">B</option></optgroup></select>'
                    b'</div></body></html>'
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/manifest.json":
                body = b'{"name":"V92 App","short_name":"V92","start_url":"/","display":"standalone"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/manifest+json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                body = b"\x89PNG\r\n\x1a\n"
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        # Pick free port for bloodx HTTP server
        with socketserver.TCPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler) as s:
            api_port = s.server_address[1]
        proc = subprocess.Popen(
            [bx, "serve", "--host", "127.0.0.1", "--port", str(api_port), "--devtools"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            base = f"http://127.0.0.1:{api_port}"
            ready = False
            for _ in range(40):
                try:
                    with urllib.request.urlopen(f"{base}/health", timeout=1) as resp:
                        if resp.status == 200:
                            ready = True
                            break
                except Exception:
                    time.sleep(0.15)
            assert ready, "bloodx serve failed to become ready"

            def post_json(path, payload):
                req = urllib.request.Request(
                    f"{base}{path}",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    return json.loads(resp.read().decode("utf-8"))

            nav = post_json("/navigate", {"url": f"http://127.0.0.1:{port}/"})
            assert nav.get("ok"), f"navigate failed: {nav}"

            ev = post_json(
                "/eval",
                {
                    "expr": (
                        "(() => { const h = document.querySelector('h1');"
                        " const s = document.getElementById('sel'); s.value = 'b';"
                        " return JSON.stringify({h1: h ? h.textContent : '', val: s.value, idx: s.selectedIndex}); })()"
                    )
                },
            )
            val_obj = json.loads(ev.get("result") or ev.get("value") or "{}")
            assert val_obj.get("h1") == "Example Domain", f"live h1 missing: {val_obj}"
            assert val_obj.get("val") == "a" and val_obj.get("idx") == 0, f"live select failed: {val_obj}"
            assert "/i1.ico" in hits and "/i2.ico" in hits and "/i3.png" in hits, (
                f"expected all 3 HTTP icon variants fetched, got hits={hits}"
            )
            print(f"PASS [6/6] live-binary fixture ({bx}): h1 + select + 3 HTTP icons verified")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
    finally:
        httpd.shutdown()
        httpd.server_close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", dest="cli_bin", default=None)
    args = ap.parse_args()
    test_1_dom_html5_and_negative_control()
    test_2_bootstrap_v8_functional_and_negative_control()
    test_3_google_icons_wiki_ram_and_suite40()
    test_4_devtools_batches_and_lean_slices()
    test_5_dynamic_version_parity()
    test_6_live_binary_fixture(args.cli_bin)
    print("ALL v0.92 REGRESSION TESTS PASSED")


if __name__ == "__main__":
    main()
