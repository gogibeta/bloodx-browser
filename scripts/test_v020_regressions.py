#!/usr/bin/env python3
"""BloodX v0.45.0 proven-cause regression suite.

Tests:
1. dom_exception_and_readable_stream: W3C DOMException + ReadableStream (LinkedIn ReferenceError fix).
2. coherent_match_media_and_layout_metrics: matchMedia(pointer/hover/min-width/orientation/color-scheme) + HTML/BODY clientWidth/Height match viewport.
3. scoped_query_selector_and_dom_token_list: Element.querySelectorAll scopes to subtree; DOMTokenList is iterable with toggle/replace/length/value.
4. speech_synthesis_perf_observer_offscreen_doc_write: speechSynthesis voices, PerformanceObserver, OffscreenCanvas, crossOriginIsolated, document.write.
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


def test_1_dom_exception_and_readable_stream():
    out = run_html("""<!doctype html><html><body><div id="out"></div><script>
const e = new DOMException("aborted", "AbortError");
const rs = new ReadableStream();
const ok = (e instanceof Error) && e.name === "AbortError" && e.code === 20 && DOMException.NOT_SUPPORTED_ERR === 9 && typeof rs.getReader === "function";
document.getElementById("out").textContent = "DE_RS:" + ok;
</script></body></html>""")
    assert "DE_RS:true" in out, f"got: {out}"


def test_2_coherent_match_media_and_layout_metrics():
    out = run_html("""<!doctype html><html><body><div id="out"></div><script>
const ok = matchMedia("(pointer: fine)").matches
  && matchMedia("(hover: hover)").matches
  && matchMedia("(min-width: 768px)").matches
  && !matchMedia("(max-width: 500px)").matches
  && matchMedia("(orientation: landscape)").matches
  && matchMedia("(prefers-color-scheme: dark)").matches
  && !matchMedia("(prefers-color-scheme: light)").matches
  && document.documentElement.clientWidth === window.innerWidth
  && document.body.offsetWidth === window.innerWidth;
document.getElementById("out").textContent = "MM_LAY:" + ok;
</script></body></html>""")
    assert "MM_LAY:true" in out, f"got: {out}"


def test_3_scoped_query_selector_and_dom_token_list():
    out = run_html("""<!doctype html><html><body>
<div id="a"><span class="x">A</span></div>
<div id="b"><span class="x">B1</span><span class="x">B2</span></div>
<div id="out"></div><script>
const a = document.getElementById("a");
const b = document.getElementById("b");
const dtl = new DOMTokenList();
dtl.add("foo", "bar");
dtl.toggle("baz");
dtl.replace("foo", "qux");
const arr = Array.from(dtl);
const ok = a.querySelectorAll(".x").length === 1 && b.querySelectorAll(".x").length === 2 && arr.length === 3 && dtl.contains("qux") && dtl.contains("baz");
document.getElementById("out").textContent = "QS_DTL:" + ok;
</script></body></html>""")
    assert "QS_DTL:true" in out, f"got: {out}"


def test_4_speech_perf_offscreen_doc_write():
    out = run_html("""<!doctype html><html><body><div id="out"></div><script>
const voices = window.speechSynthesis.getVoices();
const po = new PerformanceObserver(() => {});
const oc = new OffscreenCanvas(64, 64);
document.write("<p id='w'>WRITTEN_OK</p>");
const ok = voices.length >= 4 && typeof po.observe === "function" && oc.width === 64 && window.crossOriginIsolated === false;
document.getElementById("out").textContent = "APIS:" + ok;
</script></body></html>""")
    assert "APIS:true" in out and "WRITTEN_OK" in out, f"got: {out}"


def main():
    tests = [
        ("dom_exception_and_readable_stream", test_1_dom_exception_and_readable_stream),
        ("coherent_match_media_and_layout_metrics", test_2_coherent_match_media_and_layout_metrics),
        ("scoped_query_selector_and_dom_token_list", test_3_scoped_query_selector_and_dom_token_list),
        ("speech_perf_offscreen_doc_write", test_4_speech_perf_offscreen_doc_write),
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
    print(f"=== v0.45.0 Regressions: {passed}/{len(tests)} PASS, {failed} FAIL ===")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
