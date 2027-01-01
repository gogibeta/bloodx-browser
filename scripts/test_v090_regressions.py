#!/usr/bin/env python3
"""BloodX regression suite for REG048 enumerable leak, REG075 H2 mux 16/16,
DOM fragment <style> rawtext + innerHTML/outerHTML serialization, plain-HTTP
unquoted/shortcut/apple-touch-icon fetching, WebDriver invalid argument/selector
validation, and Wiki20 RAM / Suite40 speed fixes."""

import http.server
import json
import os
import re
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_rel(rel: str) -> str:
    with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as f:
        return f.read()


def test_1_reg048_non_enumerable_emulation_global():
    wb = read_rel("v8bridge/web_bootstrap.blood")
    assert 'Object.defineProperty(globalThis, "__bx_set_emulation_locale_tz"' in wb, (
        "__bx_set_emulation_locale_tz must be defined via Object.defineProperty"
    )
    assert "enumerable: false" in wb[wb.index("__bx_set_emulation_locale_tz"):wb.index("__bx_set_emulation_locale_tz") + 650], (
        "__bx_set_emulation_locale_tz must have enumerable: false"
    )
    # Negative control: no plain enumerable globalThis.__bx_* = assignments
    bad = re.findall(r"globalThis\.__bx_[a-zA-Z0-9_]+\s*=(?!=)", wb)
    assert not bad, f"Found enumerable globalThis.__bx_* assignment(s): {bad}"
    print("PASS test_1_reg048_non_enumerable_emulation_global")


def test_2_reg075_https_mux_and_http_text_only_preservation():
    mn = read_rel("controller/main.blood")
    nat = read_rel("controller/native.blood")
    assert 's.text_only_fetch = dump_fmt != "html"' in mn, (
        "CLI fetch must keep text_only_fetch for plain-HTTP non-html dumps (REG015/018)"
    )
    assert 'if engine.ascii_lower(url).starts_with("https://") { s.text_only_fetch = false }' in mn, (
        "CLI HTTPS fetch must clear text_only_fetch so REG075 H2 mux fetches hero4.png (16/16)"
    )
    assert "is_icon && c_icon == 0 && !s.text_only_fetch" in nat, (
        "icon subresource must stay gated on !s.text_only_fetch"
    )
    assert '!s.text_only_fetch && (tag_low.starts_with("img ")' in nat, (
        "img subresource must stay gated on !s.text_only_fetch"
    )
    assert '!s.text_only_fetch && (tag_low.starts_with("video ")' in nat, (
        "video poster subresource must stay gated on !s.text_only_fetch"
    )
    print("PASS test_2_reg075_https_mux_and_http_text_only_preservation")


def test_3_dom_fragment_style_rawtext_and_html_serialization():
    wb = read_rel("v8bridge/web_bootstrap.blood")
    assert 'upTag === "STYLE" || upTag === "SCRIPT"' in wb, (
        "__parseHtmlFragment must handle STYLE and SCRIPT as rawtext"
    )
    assert ('const closeNeedle = upTag === "STYLE" ? ("<" + "/style") : ("<" + "/script");' in wb), (
        "__parseHtmlFragment must scan for closing rawtext tag case-insensitively"
    )
    assert 'const ser = (n) => {' in wb, (
        "Element.innerHTML must serialize hydrated childNodes as real HTML markup"
    )
    assert 'return "<" + tg + at + ">" + this.innerHTML + "</" + tg + ">";' in wb, (
        "Element.outerHTML must serialize real tag markup"
    )
    print("PASS test_3_dom_fragment_style_rawtext_and_html_serialization")


def test_4_http_icon_unquoted_and_shortcut_variants():
    nat = read_rel("controller/native.blood")
    assert "if b <= 32 || b == 62 || b == 34 || b == 39 { break }" in nat, (
        "extract_tag_attr must stop unquoted values on whitespace, '>', or quotes"
    )
    assert 'let rel_val = engine.ascii_lower(extract_tag_attr(tag_raw, "rel"))' in nat, (
        "native_fetch_subresources must extract rel attribute cleanly for unquoted/quoted forms"
    )
    for tok in ('rel_val == "icon"', 'rel_val == "shortcut icon"', 'rel_val == "apple-touch-icon"'):
        assert tok in nat, f"Missing icon rel variant check: {tok}"
    print("PASS test_4_http_icon_unquoted_and_shortcut_variants")


def test_5_wd_invalid_argument_and_selector_validation():
    dt = read_rel("controller/devtools.blood")
    assert 'let has_str_val = try { let _ = bcur.field("value")?.as_str()?; true } catch { _ => false }' in dt, (
        "WD /element must check that value is present and a string"
    )
    assert "Missing or non-string locator value" in dt, (
        "Missing/non-string value must return 400 invalid argument"
    )
    assert "fn is_invalid_wd_selector(using_v: str, val_v: str) -> bool" in dt, (
        "is_invalid_wd_selector helper must exist"
    )
    assert "if in_q != 0 || sq != 0 || pr != 0 { return true }" in dt, (
        "is_invalid_wd_selector must reject unbalanced brackets/parens/quotes (e.g. h1[)"
    )
    assert "if is_invalid_wd_selector(using_v, val_v)" in dt, (
        "WD /element must invoke is_invalid_wd_selector"
    )
    print("PASS test_5_wd_invalid_argument_and_selector_validation")


def test_6_wiki20_ram_and_suite40_speed_hygiene():
    nat = read_rel("controller/native.blood")
    assert 'let cdn_host = ""' in nat, "cross-host CDN must be capped to 1 distinct host per page"
    assert 'cdn_host.is_empty() || rp.host == cdn_host' in nat, "CDN host cap check missing"
    assert "let dec_body = decode_http_body(r.body, r.content_encoding)" in nat, (
        "H2 subresource loop must decode response body once, not twice"
    )
    assert "s.module_cache_urls = []\n    s.module_cache_bodies = []\n    s.native_page = np.page" in nat, (
        "native_navigate must clear module_cache_urls/bodies after navigation"
    )
    assert "native_dispose_v8_session(mut s)\n    s.captured_resources = []\n    s.net_body_urls = []\n    s.net_body_vals = []" in nat, (
        "unfreeze_and_restore_tab must clear captured_resources and net_body buffers"
    )
    assert "let max_total: u64 = 2097152" in nat, "captured_resources max_total should stay bounded at 2 MiB"
    assert "if cache.len() < 64 {" in nat, "etag_cache should be capped at 64 entries"
    # Negative control: duplicate <script src> pre-fetch removed from native_fetch_subresources
    assert 'page_parts.scheme == "https" && (tag_low.starts_with("script ")' not in nat, (
        "duplicate <script src> pre-fetch in native_fetch_subresources must be removed"
    )
    print("PASS test_6_wiki20_ram_and_suite40_speed_hygiene")


def test_7_version_consistency_and_suite40_threshold_intact():
    pkg = read_rel("controller/package.blood")
    m = re.search(r'version:\s*"(\d+\.\d+\.\d+)"', pkg)
    assert m, "controller/package.blood version not found"
    ver = m.group(1)
    for rel in (
        "engine/package.blood",
        "v8bridge/package.blood",
        "controller/main.blood",
        "controller/mcp.blood",
        "controller/native.blood",
        "controller/server.blood",
        "controller/suite.blood",
        "controller/devtools.blood",
        "engine/pdf.blood",
        "engine/resources.blood",
        "install.sh",
    ):
        txt = read_rel(rel)
        assert ver in txt, f"Version mismatch in {rel} (expected {ver})"
    suite = read_rel("controller/suite.blood")
    assert "1000" in suite and "ChallengeKind.None" in suite, (
        "Suite40 pass criteria must remain intact"
    )
    print("PASS test_7_version_consistency_and_suite40_threshold_intact")


def test_8_optional_live_binary_wd_and_http_icon():
    bx = os.environ.get("BLOODX_BIN", "") or os.path.join(ROOT, "bin", "bloodx")
    if not os.path.isfile(bx):
        print(f"SKIP test_8_optional_live_binary_wd_and_http_icon (binary absent at {bx})")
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
                    b"<link rel='apple-touch-icon' href=/apple-icon.png>"
                    b"<style>@media (width < 600px){body{color:red}} svg{display:block}</style>"
                    b"</head><body><div><h1>Live90Title</h1><p>Body text</p></div>"
                    b"<script>const d=document.createElement('div');d.innerHTML='<style>@media (width < 500px){p{margin:0}} svg{display:block}</style><h2>AfterStyle</h2>';document.body.appendChild(d);</script>"
                    b"</body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path in ("/favicon.ico", "/apple-icon.png"):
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
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()

    wd_port = port + 1 if port < 65000 else port - 1
    proc = subprocess.Popen(
        [bx, "webdriver", "--webdriver-port", str(wd_port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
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
                f"{base}{path}",
                data=data,
                method=method,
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
        assert st == 200, f"url nav failed: {st}"

        assert "/favicon.ico" in hits, f"unquoted rel=icon not fetched: {hits}"
        
        st, ej = req("POST", f"/session/{sid}/element", {"using": "css selector", "value": "h1"})
        assert st == 200, f"h1 lookup failed: {st} {ej}"

        st, ej2 = req("POST", f"/session/{sid}/element", {"using": "css selector", "value": "h2"})
        assert st == 200, f"h2 after JS innerHTML <style> lookup failed: {st} {ej2}"

        st, bad1 = req("POST", f"/session/{sid}/element", {"using": "css selector", "value": "h1["})
        assert st == 400 and bad1["value"]["error"] == "invalid selector", f"h1[ must be 400 invalid selector: {st} {bad1}"

        st, bad2 = req("POST", f"/session/{sid}/element", {"using": "css selector"})
        assert st == 400 and bad2["value"]["error"] == "invalid argument", f"missing value must be 400 invalid argument: {st} {bad2}"

        st, bad3 = req("POST", f"/session/{sid}/element", {"using": "css selector", "value": 123})
        assert st == 400 and bad3["value"]["error"] == "invalid argument", f"non-string value must be 400 invalid argument: {st} {bad3}"

        req("DELETE", f"/session/{sid}")
        print("PASS test_8_optional_live_binary_wd_and_http_icon")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        httpd.shutdown()


def main():
    tests = [
        test_1_reg048_non_enumerable_emulation_global,
        test_2_reg075_https_mux_and_http_text_only_preservation,
        test_3_dom_fragment_style_rawtext_and_html_serialization,
        test_4_http_icon_unquoted_and_shortcut_variants,
        test_5_wd_invalid_argument_and_selector_validation,
        test_6_wiki20_ram_and_suite40_speed_hygiene,
        test_7_version_consistency_and_suite40_threshold_intact,
        test_8_optional_live_binary_wd_and_http_icon,
    ]
    for fn in tests:
        fn()
    print(f"ALL {len(tests)}/{len(tests)} v090 REGRESSION CHECKS PASSED")


if __name__ == "__main__":
    main()
