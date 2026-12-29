#!/usr/bin/env python3
"""BloodX v0.41.0 proven-cause regression suite.

Tests:
1. document_collections_and_script_attrs: document.scripts/links/images/forms/styleSheets/all return HTMLCollection with length/indexOf/item; script src & nonce hydrated.
2. window_name_and_element_string_refs: window.name/status/origin/length/isSecureContext & Element.src/href/nonce never undefined (BestBuy indexOf + Amazon length fixes).
3. computed_style_and_block_flow_layout: getComputedStyle returns plausible CSS defaults; non-rendered tags have 0x0 rect; inline tags scale with text length.
4. classlist_fonts_and_recursive_ce_upgrade: Element.classList iterable with length/replace; document.fonts.load(); customElements.upgrade recurses into children with observedAttributes.
"""

import http.server
import os
import socketserver
import subprocess
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin", "bloodx")


def clean_env(tmp_home):
    return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp_home}


def run_html(html):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html.encode())

    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(
                [BIN, "fetch", f"http://127.0.0.1:{port}/", "--dump", "text"],
                capture_output=True, text=True, env=clean_env(tmp), timeout=10
            )
            return r.stdout
    finally:
        srv.shutdown()


def test_1_document_collections_and_script_attrs():
    out = run_html("""<!doctype html><html><body>
<a id="lnk" href="/home">Home</a><form id="frm"></form><img id="im" src="/a.png">
<div id="out"></div>
<script nonce="abc123">
const ok = document.scripts.length >= 1
  && document.scripts.indexOf(document.currentScript) >= 0
  && document.currentScript.nonce === "abc123"
  && document.links.length >= 1
  && document.images.length >= 1
  && document.forms.length >= 1
  && Array.isArray(document.styleSheets)
  && document.all.length >= 4
  && document.defaultView === window
  && document.activeElement === document.body;
document.getElementById("out").textContent = "COLS:" + ok;
</script></body></html>""")
    assert "COLS:true" in out, f"got: {out}"


def test_2_window_name_and_element_string_refs():
    out = run_html("""<!doctype html><html><body><div id="d"></div><div id="out"></div><script>
const d = document.getElementById("d");
const ok = typeof window.name === "string"
  && window.name.indexOf("missing") === -1
  && typeof window.status === "string"
  && window.length === 0
  && typeof window.origin === "string" && window.origin.startsWith("http")
  && d.src.indexOf("x") === -1
  && d.href.indexOf("x") === -1
  && d.nonce.indexOf("x") === -1;
document.getElementById("out").textContent = "WIN_STR:" + ok;
</script></body></html>""")
    assert "WIN_STR:true" in out, f"got: {out}"


def test_3_computed_style_and_block_flow_layout():
    out = run_html("""<!doctype html><html><body>
<span id="sp">Hello BloodX World</span>
<div id="box">Block</div>
<div id="out"></div><script>
const sp = document.getElementById("sp");
const box = document.getElementById("box");
const csBox = getComputedStyle(box);
const csSp = getComputedStyle(sp);
const csHead = getComputedStyle(document.head);
const rHead = document.head.getBoundingClientRect();
const rSp = sp.getBoundingClientRect();
const ok = csBox.display === "block"
  && csSp.display === "inline"
  && csHead.display === "none"
  && csBox.visibility === "visible"
  && csBox.fontSize === "16px"
  && csBox.getPropertyValue("font-size") === "16px"
  && rHead.width === 0 && rHead.height === 0
  && rSp.width > 100 && rSp.height === 19;
document.getElementById("out").textContent = "CSS_LAY:" + ok;
</script></body></html>""")
    assert "CSS_LAY:true" in out, f"got: {out}"


def test_4_classlist_fonts_and_recursive_ce_upgrade():
    out = run_html("""<!doctype html><html><body>
<div id="host"><x-leaf data-v="ok"></x-leaf></div>
<div id="out"></div><script>
const host = document.getElementById("host");
host.classList.add("a", "b");
host.classList.replace("a", "c");
const clArr = Array.from(host.classList);
const seen = [];
const frag = document.createElement("div");
const leaf2 = document.createElement("x-leaf");
leaf2.setAttribute("data-v", "deep");
frag.appendChild(leaf2);
class XLeaf extends HTMLElement {
  static get observedAttributes() { return ["data-v"]; }
  attributeChangedCallback(k, o, n) { seen.push(k + "=" + n); }
}
customElements.define("x-leaf", XLeaf);
customElements.upgrade(frag);
const ok = host.classList.length === 2
  && clArr.join(",") === "c,b"
  && seen.includes("data-v=ok")
  && seen.includes("data-v=deep")
  && typeof document.fonts.load === "function"
  && Array.isArray(Intl.NumberFormat.supportedLocalesOf(["en-US"]))
  && Array.isArray(document.adoptedStyleSheets)
  && typeof CSSStyleSheet === "function";
document.getElementById("out").textContent = "CL_CE:" + ok;
</script></body></html>""")
    assert "CL_CE:true" in out, f"got: {out}"


def main():
    tests = [
        ("document_collections_and_script_attrs", test_1_document_collections_and_script_attrs),
        ("window_name_and_element_string_refs", test_2_window_name_and_element_string_refs),
        ("computed_style_and_block_flow_layout", test_3_computed_style_and_block_flow_layout),
        ("classlist_fonts_and_recursive_ce_upgrade", test_4_classlist_fonts_and_recursive_ce_upgrade),
    ]
    passed = 0
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
            passed += 1
        except Exception as e:
            print(f"FAIL {name}: {e}")
            failed += 1
    print(f"=== v0.41.0 Regressions: {passed}/{len(tests)} PASS, {failed} FAIL ===")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
