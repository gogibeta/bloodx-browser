#!/usr/bin/env python3
"""BloodX v0.39.0 proven-cause regression suite.

Verifies v0.39.0 fixes end-to-end against ./bin/bloodx (zero BLOODX_* env):
  1. Disconnected HTMLIFrameElement returns null contentWindow/contentDocument (WHATWG HTML 4.8.5 -> CreepJS hasIframeProxy=false), while connected iframe returns distinct per-realm Window.
  2. Polymer template parsing (class$=, quote-aware '>', HTMLTemplateElement.cloneNode(true) live _content) + <style> excluded from DocumentFragment appendChild text.
  3. Node.prototype.insertBefore(DocumentFragment) triggers connectedCallback and indexes subtree IDs.
  4. Version 0.39.0 + drain-exit telemetry (deferred_dropped field).
"""
import http.server
import json
import os
import socketserver
import subprocess
import sys
import threading
import time

BIN = os.path.abspath("bin/bloodx")


def run_html(html, extra_env=None):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = socketserver.TCPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        env = {"PATH": "/usr/bin:/bin", "HOME": "/tmp"}
        if extra_env:
            env.update(extra_env)
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        return r.returncode, r.stdout, r.stderr
    finally:
        srv.shutdown()
        srv.server_close()


def test_1_disconnected_iframe_null_and_connected_realm():
    html = """<!doctype html><html><body><div id="out"></div><script>
const det = document.createElement("iframe");
det.srcdoc = "test";
const detWinNull = det.contentWindow === null;
const detDocNull = det.contentDocument === null;
document.body.appendChild(det);
const connWinOk = det.contentWindow !== null && det.contentWindow.self === det.contentWindow;
const connRealmOk = det.contentWindow.HTMLElement !== HTMLElement;
document.getElementById("out").textContent = "IFR:" + [detWinNull, detDocNull, connWinOk, connRealmOk].join(",");
</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0 and "IFR:true,true,true,true" in out, f"rc={rc} out={out!r} err={err!r}"


def test_2_polymer_template_attr_clone_and_style_strip():
    html = """<!doctype html><html><body><div id="host"></div><div id="out"></div><script>
const tpl = document.createElement("template");
tpl.innerHTML = '<style>css-build:shady{color:red}</style><div class$="[[cls]]" title="a > b"><tp-yt-app-drawer id="guide">GUIDE_OK</tp-yt-app-drawer></div>';
const cloned = tpl.cloneNode(true);
const frag = document.importNode(cloned.content, true);
const host = document.getElementById("host");
host.appendChild(frag);
const g = document.getElementById("guide");
const div = host.querySelector("div");
const ok = !!g && g.id === "guide" && div && div.getAttribute("class$") === "[[cls]]" && div.getAttribute("title") === "a > b";
document.getElementById("out").textContent = "TPL:" + ok;
</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0 and "TPL:true" in out and "GUIDE_OK" in out, f"rc={rc} out={out!r}"
    assert "css-build:shady" not in out, f"style leaked into text: {out!r}"


def test_3_insertbefore_fragment_connect_and_ids():
    html = """<!doctype html><html><body><div id="box"><span id="anchor">A</span></div><div id="out"></div><script>
let connected = 0;
class XItem extends HTMLElement { connectedCallback() { connected++; } }
customElements.define("x-item", XItem);
const frag = document.createDocumentFragment();
const el = document.createElement("x-item");
el.id = "ins1";
frag.appendChild(el);
const box = document.getElementById("box");
box.insertBefore(frag, document.getElementById("anchor"));
const ok = connected === 1 && document.getElementById("ins1") === el;
document.getElementById("out").textContent = "INS:" + ok;
</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0 and "INS:true" in out, f"rc={rc} out={out!r} err={err!r}"


def test_4_version_0260_and_drain_exit_telemetry():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert r.returncode == 0 and json.loads(r.stdout).get("version") == "0.39.0", r.stdout
    rc, out, err = run_html("<!doctype html><html><body><script>document.title='ok';</script><p>hi</p></body></html>", {"BLOODX_JS_TRACE": "1"})
    assert rc == 0 and "drain-exit reason=" in err and "deferred_dropped=" in err, f"err={err!r}"


def main():
    tests = [
        ("v026_1_disconnected_iframe_null_and_connected_realm", test_1_disconnected_iframe_null_and_connected_realm),
        ("v026_2_polymer_template_attr_clone_and_style_strip", test_2_polymer_template_attr_clone_and_style_strip),
        ("v026_3_insertbefore_fragment_connect_and_ids", test_3_insertbefore_fragment_connect_and_ids),
        ("v026_4_version_0260_and_drain_exit_telemetry", test_4_version_0260_and_drain_exit_telemetry),
    ]
    passed = 0
    for name, fn in tests:
        t0 = time.monotonic()
        fn()
        dt = int((time.monotonic() - t0) * 1000)
        print(f"PASS {name} ({dt}ms)")
        passed += 1
    print(f"=== v0.39.0 Regressions: {passed}/{len(tests)} PASS, 0 FAIL ===")


if __name__ == "__main__":
    main()
