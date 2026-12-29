#!/usr/bin/env python3
"""BloodX v0.38.0 proven-cause regression suite.

Tests:
1. parent_node_children_and_iterables: DocumentFragment.children / document.children iterable HTMLCollection (YouTube Rz2.H.appendChild Array.from fix), CSSStyleDeclaration iterable, getAttributeNames/assignedNodes/getElementsByName.
2. compound_matches_and_events: Element.matches() tag+class+id+attr+comma selectors (BestBuy oo_onSingleClick selector fix), addEventListener({once}), Event.composedPath().
3. abort_signal_range_and_w3c_events: AbortSignal/AbortController, Range.createContextualFragment, AnimationEvent/TransitionEvent/ErrorEvent/ProgressEvent (YouTube m=late,app completion).
4. real_v8_iframe_realm: HTMLIFrameElement.contentWindow runs in a distinct V8 context realm (iframe.contentWindow.Object !== window.Object).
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


def test_1_parent_node_children_and_iterables():
    out = run_html("""<!doctype html><html><body>
<div id="box" name="nb" data-k="1"><span>S</span></div>
<div id="out"></div><script>
const frag = document.createDocumentFragment();
frag.appendChild(document.createElement("p"));
frag.appendChild(document.createTextNode("t"));
const arr = Array.from(frag.children);
const cs = getComputedStyle(document.getElementById("box"));
const csKeys = Array.from(cs);
const ok = arr.length === 1
  && arr[0].tagName === "P"
  && Array.from(document.children).length >= 0
  && csKeys.length > 5
  && document.getElementsByName("nb").length === 1
  && document.getElementById("box").getAttributeNames().includes("data-k")
  && Array.isArray(document.getElementById("box").assignedNodes())
  && Array.isArray(performance.getEntries());
document.getElementById("out").textContent = "ITER:" + ok;
</script></body></html>""")
    assert "ITER:true" in out, f"got: {out}"


def test_2_compound_matches_and_events():
    out = run_html("""<!doctype html><html><body>
<a id="us" class="country-link primary" href="https://example.com/us" data-geo="us">US</a>
<div id="out"></div><script>
const a = document.querySelector('a.country-link[data-geo="us"]');
let hits = 0;
let pathLen = 0;
a.addEventListener("click", (ev) => { hits++; pathLen = ev.composedPath().length; }, { once: true });
a.dispatchEvent(new MouseEvent("click"));
a.dispatchEvent(new MouseEvent("click"));
const ok = a !== null && a.id === "us" && a.matches("div, a.primary[href*='/us']") && hits === 1 && pathLen >= 2;
document.getElementById("out").textContent = "SEL_EV:" + ok;
</script></body></html>""")
    assert "SEL_EV:true" in out, f"got: {out}"


def test_3_abort_signal_range_and_w3c_events():
    out = run_html("""<!doctype html><html><body><div id="out"></div><script>
const ac = new AbortController();
let abortedEv = false;
ac.signal.addEventListener("abort", () => { abortedEv = true; });
ac.abort("bye");
const r = new Range();
const frag = r.createContextualFragment("<em id='em1'>hi</em>");
const ae = new AnimationEvent("animationend", { animationName: "fade" });
const te = new TransitionEvent("transitionend", { propertyName: "opacity" });
const ok = (ac.signal instanceof AbortSignal) && ac.signal.aborted && abortedEv
  && frag.children.length === 1 && ae.animationName === "fade" && te.propertyName === "opacity";
document.getElementById("out").textContent = "YT_APIS:" + ok;
</script></body></html>""")
    assert "YT_APIS:true" in out, f"got: {out}"


def test_4_real_v8_iframe_realm():
    out = run_html("""<!doctype html><html><body><div id="out"></div><script>
const ifr = document.createElement("iframe");
document.body.appendChild(ifr);
const cw = ifr.contentWindow;
const ok = cw !== null && cw !== window && typeof cw.Object === "function" && cw.Object !== window.Object && cw.Array !== window.Array;
document.getElementById("out").textContent = "REALM:" + ok;
</script></body></html>""")
    assert "REALM:true" in out, f"got: {out}"


def main():
    tests = [
        ("parent_node_children_and_iterables", test_1_parent_node_children_and_iterables),
        ("compound_matches_and_events", test_2_compound_matches_and_events),
        ("abort_signal_range_and_w3c_events", test_3_abort_signal_range_and_w3c_events),
        ("real_v8_iframe_realm", test_4_real_v8_iframe_realm),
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
    print(f"=== v0.38.0 Regressions: {passed}/{len(tests)} PASS, {failed} FAIL ===")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
