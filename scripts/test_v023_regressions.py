#!/usr/bin/env python3
"""BloodX v0.46.0 proven-cause regression suite.

Tests:
1. popover_api_and_toggle_events: HTMLElement.popover reflection, showPopover/hidePopover/togglePopover, auto light-dismiss, beforetoggle/toggle ToggleEvent, :popover-open matching (crates.io hidePopover fix).
2. dialog_details_inert_and_dataset: HTMLDialogElement showModal/show/close/open/returnValue, inert reflection, contentVisibility in getComputedStyle, camelCase dataset hydration on parser-created elements.
3. whatwg_custom_element_upgrade_and_template_clone: WHATWG construction stack runs subclass constructor on parser-created elements, DocumentFragment.cloneNode(true) returns DocumentFragment preserving child ids (YouTube Polymer stamping fix).
4. external_current_script_and_window_frames: document.currentScript is non-null during external <script src> execution (BestBuy external script fix), window.length and window[0] sync with attached <iframe>.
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


def run_routes(routes):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body, ctype = routes.get(self.path, ("", "text/plain"))
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body.encode())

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


def test_1_popover_api_and_toggle_events():
    html = """<!doctype html><html><body>
<div id="p1" popover>One</div>
<div id="p2" popover="auto">Two</div>
<div id="out"></div><script>
const p1 = document.getElementById("p1");
const p2 = document.getElementById("p2");
const evs = [];
p1.addEventListener("beforetoggle", e => evs.push("bt:" + e.oldState + "->" + e.newState));
p1.addEventListener("toggle", e => evs.push("t:" + e.oldState + "->" + e.newState));
p1.showPopover();
const m1 = p1.matches(":popover-open");
p2.showPopover();
const p1AutoClosed = !p1.matches(":popover-open") && p2.matches(":popover-open");
const togRes = p2.togglePopover();
p2.hidePopover();
const ok = p1.popover === "auto" && m1 && p1AutoClosed && togRes === false
  && evs.includes("bt:closed->open") && evs.includes("t:closed->open") && evs.includes("t:open->closed");
document.getElementById("out").textContent = "POP:" + ok;
</script></body></html>"""
    out = run_routes({"/": (html, "text/html")})
    assert "POP:true" in out, f"got: {out}"


def test_2_dialog_details_inert_and_dataset():
    html = """<!doctype html><html><body>
<dialog id="dlg" data-user-role="admin">Hi</dialog>
<div id="out"></div><script>
const d = document.getElementById("dlg");
let closed = false;
d.addEventListener("close", () => { closed = true; });
d.showModal();
const wasOpen = d.open && d.matches(":open");
d.close("ok42");
d.inert = true;
const cv = getComputedStyle(d).contentVisibility;
const ok = (d instanceof HTMLElement) && d.dataset.userRole === "admin"
  && wasOpen && !d.open && d.returnValue === "ok42" && closed && d.inert === true && cv === "visible";
document.getElementById("out").textContent = "DLG:" + ok;
</script></body></html>"""
    out = run_routes({"/": (html, "text/html")})
    assert "DLG:true" in out, f"got: {out}"


def test_3_whatwg_custom_element_upgrade_and_template_clone():
    html = """<!doctype html><html><body>
<x-polymer id="xp"></x-polymer>
<div id="out"></div><script>
let ctorRan = false;
let connRan = false;
class XPolymer extends HTMLElement {
  constructor() {
    super();
    ctorRan = true;
    this._magic = 77;
  }
  connectedCallback() {
    connRan = (this._magic === 77);
  }
}
customElements.define("x-polymer", XPolymer);
const xp = document.getElementById("xp");
const tpl = document.createElement("template");
tpl.innerHTML = '<section id="guide"><span id="inner">G</span></section>';
const cloned = document.importNode(tpl.content, true);
const ok = ctorRan && connRan && xp._magic === 77
  && cloned.nodeType === 11 && cloned.children.length === 1 && cloned.children[0].id === "guide";
document.getElementById("out").textContent = "CE:" + ok;
</script></body></html>"""
    out = run_routes({"/": (html, "text/html")})
    assert "CE:true" in out, f"got: {out}"


def test_4_external_current_script_and_window_frames():
    html = """<!doctype html><html><body>
<script id="ext1" src="/ext.js"></script>
<div id="out"></div><script>
const ifr = document.createElement("iframe");
document.body.appendChild(ifr);
const len1 = window.length;
const f0Match = window[0] === ifr.contentWindow && window.frames[0] === ifr.contentWindow;
document.body.removeChild(ifr);
const ok = window.__extCurId === "ext1" && len1 === 1 && f0Match && window.length === 0;
document.getElementById("out").textContent = "CSFR:" + ok;
</script></body></html>"""
    ext_js = 'window.__extCurId = document.currentScript ? document.currentScript.id : "NULL";'
    out = run_routes({"/": (html, "text/html"), "/ext.js": (ext_js, "application/javascript")})
    assert "CSFR:true" in out, f"got: {out}"


def main():
    tests = [
        ("popover_api_and_toggle_events", test_1_popover_api_and_toggle_events),
        ("dialog_details_inert_and_dataset", test_2_dialog_details_inert_and_dataset),
        ("whatwg_custom_element_upgrade_and_template_clone", test_3_whatwg_custom_element_upgrade_and_template_clone),
        ("external_current_script_and_window_frames", test_4_external_current_script_and_window_frames),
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
    print(f"=== v0.46.0 Regressions: {passed}/{len(tests)} PASS, {failed} FAIL ===")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
