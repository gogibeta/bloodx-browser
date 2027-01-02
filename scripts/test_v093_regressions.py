#!/usr/bin/env python3
"""BloodX regression suite for v0.93 product fixes:
1. Reload Referer / Sec-Fetch-Site fix (controller/native.blood) + 73f3e57 negative control.
2. Faithfully Blood-unescaped web_bootstrap.blood: node --check, zero rawtext hazards,
   Node/V8 functional verification of Screen.prototype (default 1920x1080/avail 1048,
   scrOwn=0, vpCustom emulation sync + clearEmulation restore), ServiceWorker.register()
   _regs tracking, and HTML5 3-state unquoted-attr <h1> preservation + 73f3e57 negative controls.
3. engine/dom.blood HTML5 3-state find_tag_end + 73f3e57 negative control.
4. REG092 product endpoints (POST /navigate & POST /eval in controller/server.blood),
   PWA <link rel=manifest> capture (controller/native.blood), Wiki20 multi-tab RAM caps,
   and Suite40 threshold integrity + 73f3e57 negative controls.
5. WebAuthn validation (removeCredential unknown credentialId -32602, protocol/transport),
   Emulation.clearDeviceMetricsOverride, IO.read server cursor, Runtime.callFunctionOn typing,
   DEVTOOLS_PARITY.md stale-text cleanup, dynamic version parity, and personal-noncommercial license.
6. Live-binary fixture auto-discovering bin/bloodx (--bin / BLOODX_BIN override).
"""

import argparse
import http.server
import json
import os
import re
import socketserver
import subprocess
import tempfile
import threading
import time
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
        r = subprocess.run(["git", "show", spec], cwd=ROOT, capture_output=True, text=True, timeout=10)
        if r.returncode == 0:
            return r.stdout
    except Exception:
        pass
    return None


def blood_unescape_triple(raw: str) -> str:
    out = []
    i = 0
    n = len(raw)
    while i < n:
        c = raw[i]
        if c == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt == "n":
                out.append("\n"); i += 2
            elif nxt == "r":
                out.append("\r"); i += 2
            elif nxt == "t":
                out.append("\t"); i += 2
            elif nxt == "\\":
                out.append("\\"); i += 2
            elif nxt == '"':
                out.append('"'); i += 2
            elif nxt == "'":
                out.append("'"); i += 2
            elif nxt == "0":
                out.append("\0"); i += 2
            elif nxt == "x" and i + 3 < n and re.fullmatch(r"[0-9a-fA-F]{2}", raw[i + 2 : i + 4]):
                out.append(chr(int(raw[i + 2 : i + 4], 16))); i += 4
            elif nxt == "u" and i + 2 < n and raw[i + 2] == "{":
                end = raw.find("}", i + 3)
                if end != -1 and re.fullmatch(r"[0-9a-fA-F]{1,6}", raw[i + 3 : end]):
                    out.append(chr(int(raw[i + 3 : end], 16))); i = end + 1
                else:
                    out.append(c); i += 1
            else:
                out.append(c); i += 1
        else:
            out.append(c); i += 1
    return "".join(out)


def extract_bootstrap_js(blood_src: str) -> str:
    m = re.search(r'let s = """\n(.*?)\n"""', blood_src, re.S)
    assert m, "web_bootstrap.blood triple-quoted JS block not found"
    return blood_unescape_triple(m.group(1))


def test_1_reload_referer_and_negative_control():
    nat = read_rel("controller/native.blood")
    assert "if !is_self_reload {" not in nat, "broken if !is_self_reload guard still present in controller/native.blood"
    assert "cur_ref = apply_referrer_policy(out.final_url, next_u, s.referrer_policy)" in nat
    assert "cur_sfs = compute_sec_fetch_site(nav_parts, np2)" in nat

    old_nat = git_show_optional("73f3e57:controller/native.blood")
    if old_nat is not None:
        assert "if !is_self_reload {" in old_nat, "negative control failed: 73f3e57 expected broken if !is_self_reload"
        print("PASS [1/6] reload Referer/Sec-Fetch-Site fix + 73f3e57 negative control")
    else:
        print("PASS [1/6] reload Referer/Sec-Fetch-Site fix (git history absent, negative control skipped)")


def run_v8_probe(js_src: str) -> dict:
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
  sw: 1920, sh: 1080, availW: 1920, availH: 1048, outerW: 1920, outerH: 1048,
  innerW: 1920, innerH: 963, colorDepth: 24, dpr: 1, vw: 1920, vh: 963,
  webglVendor: 'Google Inc.', webglRenderer: 'ANGLE', webglMaxTex: 16384, elements: []
};
vm.runInContext(BOOT + JSON.stringify(cfg) + ');', ctx);
const res = vm.runInContext(`(() => {
  // 1) Default page load (vpCustom: false, vpW: 1920, vpH: 963)
  __bx_apply_v061_cfg({ vpCustom: false, vpW: 1920, vpH: 963, dpr: '1', maxTouch: 0 });
  const defSw = screen.width, defSh = screen.height, defAh = screen.availHeight;
  const defScrOwn = Object.getOwnPropertyNames(screen).length;

  // 2) Emulation override (vpCustom: true, 390x844)
  __bx_apply_v061_cfg({ vpCustom: true, vpW: 390, vpH: 844, dpr: '3', maxTouch: 5 });
  const emuSw = screen.width, emuSh = screen.height, emuAh = screen.availHeight;
  const emuOrient = screen.orientation ? screen.orientation.type : '';
  const emuScrOwn = Object.getOwnPropertyNames(screen).length;

  // 3) Clear emulation
  __bx_apply_v061_cfg({ clearEmulation: true });
  const clrSw = screen.width, clrSh = screen.height, clrAh = screen.availHeight;
  const clrScrOwn = Object.getOwnPropertyNames(screen).length;

  // 4) ServiceWorker register -> _regs
  navigator.serviceWorker.register('/sw.js', { scope: '/app/' });
  const swRegs = Array.isArray(navigator.serviceWorker._regs) ? navigator.serviceWorker._regs.length : -1;
  const swScope = swRegs > 0 ? navigator.serviceWorker._regs[0].scope : '';

  // 5) Unquoted attribute with apostrophe before <style> + <svg> + <h1>
  const d = document.createElement('div');
  d.innerHTML = "<link rel=icon href=data:image/svg+xml,it's><style>svg{display:block}</style><svg></svg><h1>Example Domain</h1>";
  const h1 = d.querySelector('h1');
  const h1Text = h1 ? h1.textContent : '';

  const leaked = Object.keys(globalThis).filter(k => k.startsWith('__bx_') && k !== '__bx_now_ms').length;
  return { defSw, defSh, defAh, defScrOwn, emuSw, emuSh, emuAh, emuOrient, emuScrOwn, clrSw, clrSh, clrAh, clrScrOwn, swRegs, swScope, h1Text, leaked };
})()`, ctx);
process.stdout.write(JSON.stringify(res) + '\n');
""" % json.dumps(js_src)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
        tf.write(harness)
        path = tf.name
    try:
        r = subprocess.run(["node", path], capture_output=True, text=True, timeout=20)
        assert r.returncode == 0, f"node probe failed: {r.stderr[:400]}"
        return json.loads([ln.strip() for ln in r.stdout.splitlines() if ln.strip()][-1])
    finally:
        os.unlink(path)


def test_2_screen_sw_h1_v8_and_negative_controls():
    wb = read_rel("v8bridge/web_bootstrap.blood")
    js = extract_bootstrap_js(wb)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
        tf.write(js + "{});")
        path = tf.name
    try:
        r = subprocess.run(["node", "--check", path], capture_output=True, text=True, timeout=15)
        assert r.returncode == 0, f"node --check failed: {r.stderr[:400]}"
    finally:
        os.unlink(path)

    for pat in [r"</script", r"</style", r"<!--", r"<script", "\u2028", "\u2029"]:
        assert not re.search(pat, js, flags=re.IGNORECASE), f"rawtext hazard {pat!r} in bootstrap"

    res = run_v8_probe(js)
    assert res["defSw"] == 1920 and res["defSh"] == 1080 and res["defAh"] == 1048, f"default screen broken: {res}"
    assert res["defScrOwn"] == 0 and res["emuScrOwn"] == 0 and res["clrScrOwn"] == 0, f"scrOwn leak: {res}"
    assert res["emuSw"] == 390 and res["emuSh"] == 844 and res["emuAh"] == 844 and res["emuOrient"] == "portrait-primary", f"emu screen broken: {res}"
    assert res["clrSw"] == 1920 and res["clrSh"] == 1080 and res["clrAh"] == 1048, f"clearEmulation broken: {res}"
    assert res["swRegs"] == 1 and res["swScope"] == "/app/", f"ServiceWorker register broken: {res}"
    assert res["h1Text"] == "Example Domain", f"unquoted-attr h1 broken: {res}"
    assert res["leaked"] == 0, f"REG048 leak: {res}"

    old_wb = git_show_optional("73f3e57:v8bridge/web_bootstrap.blood")
    if old_wb is not None:
        old_res = run_v8_probe(extract_bootstrap_js(old_wb))
        assert old_res["defSh"] == 963 and old_res["defScrOwn"] == 4, f"73f3e57 negative control screen unexpected: {old_res}"
        assert old_res["swRegs"] == -1, f"73f3e57 negative control sw unexpected: {old_res}"
        assert old_res["h1Text"] == "", f"73f3e57 negative control h1 unexpected: {old_res}"
        print("PASS [2/6] web_bootstrap Screen.prototype/SW/h1 Node V8 + 73f3e57 negative controls")
    else:
        print("PASS [2/6] web_bootstrap Screen.prototype/SW/h1 Node V8")


def test_3_dom_find_tag_end_and_negative_control():
    dom = read_rel("engine/dom.blood")
    assert "let st: u8 = 0 // 0=normal/unquoted, 1=after '=', 2=in quoted attr value" in dom
    old_dom = git_show_optional("73f3e57:engine/dom.blood")
    if old_dom is not None:
        assert "let st: u8 = 0" not in old_dom, "73f3e57 negative control failed on dom.blood"
        print("PASS [3/6] engine/dom.blood HTML5 3-state find_tag_end + 73f3e57 negative control")
    else:
        print("PASS [3/6] engine/dom.blood HTML5 3-state find_tag_end")


def test_4_reg092_endpoints_pwa_wiki_suite40():
    srv = read_rel("controller/server.blood")
    nat = read_rel("controller/native.blood")
    suite = read_rel("controller/suite.blood")

    assert 'verb == "POST" && req_path == "/navigate"' in srv, "missing POST /navigate in controller/server.blood"
    assert 'verb == "POST" && req_path == "/eval"' in srv, "missing POST /eval in controller/server.blood"
    assert "let c_manifest: u64 = 0" in nat and 'dest = "manifest"' in nat, "missing PWA manifest capture in native.blood"
    assert "if s.router.tabs.len() > 3 { 1048576 } else { max_total }" in nat, "missing Wiki20 multi-tab capture cap"
    assert "tlen >= 1000" in suite and "ChallengeKind.None" in suite, "Suite40 threshold relaxed"

    old_srv = git_show_optional("73f3e57:controller/server.blood")
    old_nat = git_show_optional("73f3e57:controller/native.blood")
    if old_srv is not None and old_nat is not None:
        assert 'req_path == "/navigate"' not in old_srv
        assert "let c_manifest: u64 = 0" not in old_nat
        print("PASS [4/6] REG092 /navigate+/eval + PWA manifest capture + Wiki20 RAM + Suite40 + 73f3e57 negative controls")
    else:
        print("PASS [4/6] REG092 /navigate+/eval + PWA manifest capture + Wiki20 RAM + Suite40")


def test_5_webauthn_devtools_docs_version_license():
    dt = read_rel("controller/devtools.blood")
    dp = read_rel("DEVTOOLS_PARITY.md")
    rm = read_rel("README.md")

    assert 'method == "Emulation.clearDeviceMetricsOverride"' in dt
    assert "pub io_stream_offsets: Vec<u64>" in dt
    assert "Invalid WebAuthn protocol" in dt and "Invalid WebAuthn transport" in dt
    assert "Unknown credentialId:" in dt
    assert "JSON.stringify({type: __t, value: __r})" in dt

    # Stale contradictions removed from DEVTOOLS_PARITY.md
    assert "are TODO for full streaming telemetry" not in dp
    assert "are not implemented and return honest protocol errors (`-32601` / `unknown command`)" not in dp
    assert "Emulation.clearDeviceMetricsOverride" in dp

    # Personal, noncommercial license preserved (no MIT contradiction)
    assert "License: MIT" not in rm, "README.md must not claim License: MIT"
    assert "Personal, noncommercial use only" in rm, "README.md must state Personal, noncommercial use only"

    # Dynamic version parity across all 13 surfaces
    ver = current_version()
    for rel in [
        "controller/package.blood", "engine/package.blood", "v8bridge/package.blood",
        "controller/main.blood", "controller/mcp.blood", "controller/server.blood",
        "controller/suite.blood", "controller/devtools.blood", "engine/pdf.blood",
        "engine/resources.blood", "install.sh", "scripts/release.sh", "README.md",
    ]:
        assert ver in read_rel(rel), f"version {ver} missing in {rel}"
    print(f"PASS [5/6] WebAuthn/IO/Emulation/callFunctionOn + DEVTOOLS_PARITY + license + version ({ver})")


def discover_binary(cli_bin):
    if cli_bin:
        return cli_bin if os.path.isfile(cli_bin) else None
    env_bin = os.environ.get("BLOODX_BIN", "").strip()
    if env_bin and os.path.isfile(env_bin):
        return env_bin
    for cand in [os.path.join(ROOT, "bin", "bloodx"), os.path.join(os.getcwd(), "bin", "bloodx")]:
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def test_6_live_binary_fixture(cli_bin):
    bx = discover_binary(cli_bin)
    if not bx:
        print("SKIP [6/6] live-binary fixture (bin/bloodx not present; pass --bin or set BLOODX_BIN)")
        return

    hits = []
    reload_hdrs = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            hits.append(self.path)
            if self.path == "/reload-test":
                reload_hdrs.append((
                    self.headers.get("Referer", ""),
                    self.headers.get("Sec-Fetch-Site", ""),
                    self.headers.get("Sec-Fetch-User", ""),
                    self.headers.get("Cookie", ""),
                ))
                if len(reload_hdrs) == 1:
                    body = b"<!doctype html><html><head><meta name='referrer' content='origin'></head><body><script>document.cookie='r93=1; path=/';location.reload();</script></body></html>"
                else:
                    body = b"<!doctype html><html><body><h1>Reloaded OK</h1></body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/":
                body = (
                    b"<!doctype html><html><head><title>V93 Live</title>"
                    b"<link rel=icon href=data:image/svg+xml,it's>"
                    b'<link rel="manifest" href="/manifest.json">'
                    b"<style>svg{display:block}</style></head>"
                    b"<body><svg></svg><h1>Example Domain</h1></body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/manifest.json":
                body = b'{"name":"V93 PWA","short_name":"V93","start_url":"/","display":"standalone"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/manifest+json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with socketserver.TCPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler) as s:
            api_port = s.server_address[1]
        proc = subprocess.Popen(
            [bx, "serve", "--host", "127.0.0.1", "--port", str(api_port), "--devtools"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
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

            # 1) Reload Referer live check
            r_rel = post_json("/navigate", {"url": f"http://127.0.0.1:{port}/reload-test"})
            assert r_rel.get("ok"), f"reload navigate failed: {r_rel}"
            assert len(reload_hdrs) >= 2, f"expected 2 hits for reload, got {reload_hdrs}"
            origin_ref = f"http://127.0.0.1:{port}/"
            assert reload_hdrs[1][0] == origin_ref, f"reload hop-2 Referer mismatch: {reload_hdrs}"
            assert reload_hdrs[1][1] == "same-origin", f"reload hop-2 Sec-Fetch-Site mismatch: {reload_hdrs}"
            assert reload_hdrs[1][2] == "", f"reload hop-2 Sec-Fetch-User should be empty: {reload_hdrs}"

            # 2) Unquoted-attr h1 + screen default + manifest capture live check
            r_home = post_json("/navigate", {"url": f"http://127.0.0.1:{port}/"})
            assert r_home.get("ok"), f"home navigate failed: {r_home}"
            ev = post_json(
                "/eval",
                {
                    "expr": (
                        "(() => { const h = document.querySelector('h1');"
                        " return JSON.stringify({h1: h ? h.textContent : '', sh: screen.height, ah: screen.availHeight, scrOwn: Object.getOwnPropertyNames(screen).length}); })()"
                    )
                },
            )
            obj = json.loads(ev.get("result") or ev.get("value") or "{}")
            assert obj.get("h1") == "Example Domain", f"live h1 missing: {obj}"
            assert obj.get("sh") == 1080 and obj.get("ah") == 1048 and obj.get("scrOwn") == 0, f"live screen regression: {obj}"
            assert "/manifest.json" in hits, f"PWA manifest not fetched: {hits}"
            print(f"PASS [6/6] live-binary fixture ({bx}): reload Referer + h1 + screen + manifest verified")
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
    test_1_reload_referer_and_negative_control()
    test_2_screen_sw_h1_v8_and_negative_controls()
    test_3_dom_find_tag_end_and_negative_control()
    test_4_reg092_endpoints_pwa_wiki_suite40()
    test_5_webauthn_devtools_docs_version_license()
    test_6_live_binary_fixture(args.cli_bin)
    print("ALL v0.93 REGRESSION TESTS PASSED")


if __name__ == "__main__":
    main()
