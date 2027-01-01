#!/usr/bin/env python3
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import http.server
import json
import os
import socketserver
import subprocess
import tempfile
import threading
import time

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def run_server(handler_cls):
    class Srv(socketserver.TCPServer):
        allow_reuse_address = True

    srv = Srv(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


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

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v029_")
    try:
        env = {"PATH": "/usr/bin:/bin", "HOME": td}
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
        import shutil
        shutil.rmtree(td, ignore_errors=True)


def test_1_custom_element_subtree_upgrade_in_shadow_template():
    html = """<!doctype html><html><body>
<div id="out">WAIT</div>
<x-app id="app"></x-app>
<script>
const events = [];
class XGuide extends HTMLElement {
  connectedCallback() { events.push("guide_conn:" + this.id); }
}
customElements.define("x-guide", XGuide);

class XApp extends HTMLElement {
  connectedCallback() {
    const sr = this.attachShadow({ mode: "open" });
    const tpl = document.createElement("template");
    tpl.innerHTML = '<div id="wrap"><x-guide id="guide">G</x-guide><x-late id="late">L</x-late></div>';
    sr.appendChild(document.importNode(tpl.content, true));
    const g = sr.getElementById("guide");
    const ni = g && g.attributes && g.attributes.getNamedItem ? g.attributes.getNamedItem("id") : null; events.push("found_guide:" + (g ? g.tagName : "NONE") + ":attr=" + (ni ? ni.value : "NONE"));
  }
}
customElements.define("x-app", XApp);

class XLate extends HTMLElement {
  connectedCallback() { events.push("late_conn:" + this.id); }
}
customElements.define("x-late", XLate);
document.getElementById("out").textContent = events.join("|");
</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0, err
    assert "guide_conn:guide" in out, f"nested custom element not upgraded/connected: {out!r}"
    assert "found_guide:X-GUIDE:attr=guide" in out, f"shadowRoot.getElementById('guide') failed: {out!r}"
    assert "late_conn:late" in out, f"late customElements.define failed on template child: {out!r}"


def test_2_skip_v8_when_no_runnable_scripts():
    filler = " ".join(f"word{i}" for i in range(180))
    html = f"""<!doctype html><html><head>
<script type="application/ld+json">{{"@context":"https://schema.org"}}</script>
<script src="https://www.googletagmanager.com/gtag/js"></script>
</head><body><main><h1>Static Page</h1><p>{filler}</p></main></body></html>"""
    rc, out, err = run_html(html, extra_env={"BLOODX_JS_TRACE": "1"})
    assert rc == 0, err
    assert "Static Page" in out, out
    assert "[v8blood-trace] drain-exit" not in err, f"V8 should have been skipped when no scripts are runnable: {err!r}"


def test_3_wire_summary_net_trace():
    html = """<!doctype html><html><body><h1>Wire Check</h1></body></html>"""
    rc, out, err = run_html(html, extra_env={"BLOODX_NET_TRACE": "1"})
    assert rc == 0, err
    assert "[wire-summary]" in err, f"missing [wire-summary] in net trace: {err!r}"
    assert "hops=1" in err and "subresources=0" in err, f"unexpected wire-summary: {err!r}"


def test_4_version_0290():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert r.returncode == 0 and json.loads(r.stdout).get("version") == _V, r.stdout


def main():
    tests = [
        ("v029_1_custom_element_subtree_upgrade_in_shadow_template", test_1_custom_element_subtree_upgrade_in_shadow_template),
        ("v029_2_skip_v8_when_no_runnable_scripts", test_2_skip_v8_when_no_runnable_scripts),
        ("v029_3_wire_summary_net_trace", test_3_wire_summary_net_trace),
        ("v029_4_version_0290", test_4_version_0290),
    ]
    passed = 0
    for name, fn in tests:
        t0 = time.monotonic()
        fn()
        dt = int((time.monotonic() - t0) * 1000)
        print(f"PASS {name} ({dt}ms)")
        passed += 1
    print(f"=== v0.56.0 Regressions: {passed}/{len(tests)} PASS, 0 FAIL ===")


if __name__ == "__main__":
    main()
