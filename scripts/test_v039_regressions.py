#!/usr/bin/env python3
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import http.server
import json
import os
import re
import shutil
import socketserver
import subprocess
import tempfile
import threading
import time

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def run_server(html_body: bytes):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_body)))
            self.end_headers()
            self.wfile.write(html_body)

        def log_message(self, *a):
            pass

    class Srv(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    srv = Srv(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


def fetch_json(html_body: bytes):
    srv, port = run_server(html_body)
    td = tempfile.mkdtemp(prefix="bloodx_v039_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        m = re.search(r"\{.*\}", r.stdout, re.S)
        assert m, f"no JSON in stdout: {r.stdout!r}"
        return json.loads(m.group(0))
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_1_performance_timeorigin_epoch_and_coarsened_now():
    html = b"""<!doctype html><html><body><pre id="out"></pre><script>
(() => {
  const N = 500;
  const s = new Array(N);
  for (let i = 0; i < N; i++) s[i] = performance.now();
  let zeros = 0, nonMono = 0, minPos = 1e9;
  for (let i = 1; i < N; i++) {
    const d = s[i] - s[i - 1];
    if (d === 0) zeros++;
    else if (d < 0) nonMono++;
    else if (d < minPos) minPos = d;
  }
  const nowEpoch = Date.now();
  const res = {
    timeOrigin: performance.timeOrigin,
    navStart: performance.timing.navigationStart,
    epochDiffMs: Math.abs(nowEpoch - performance.timeOrigin),
    zeros,
    nonMono,
    minPos: minPos === 1e9 ? 0 : Number(minPos.toFixed(4)),
  };
  document.getElementById("out").textContent = JSON.stringify(res);
})();
</script></body></html>"""
    d = fetch_json(html)
    assert d["timeOrigin"] > 1_700_000_000_000, f"timeOrigin not Unix epoch ms: {d}"
    assert d["navStart"] == d["timeOrigin"], f"navigationStart mismatch: {d}"
    assert d["epochDiffMs"] < 10_000, f"timeOrigin far from Date.now(): {d}"
    assert d["nonMono"] == 0, f"non-monotonic performance.now(): {d}"
    assert d["zeros"] > 0, f"synthetic per-poll bump still present (zeros=0): {d}"
    if d["minPos"] > 0:
        assert d["minPos"] >= 0.09, f"uncoarsened sub-100us step: {d}"


def test_2_native_function_tostring_returns_native_code():
    html = b"""<!doctype html><html><body><pre id="out"></pre><script>
(() => {
  const fts = Function.prototype.toString;
  const isNative = (fn) => typeof fn === "function" && /\\[native code\\]/.test(fts.call(fn));
  let nonFnThrew = false;
  try { fts.call(123); } catch (e) { nonFnThrew = e instanceof TypeError; }
  let ctorThrew = false;
  try { new fts(); } catch (e) { ctorThrew = e instanceof TypeError; }
  function userFn(a) { return a + 1; }
  const ifr = document.createElement("iframe");
  document.body.appendChild(ifr);
  const iw = ifr.contentWindow;
  const res = {
    perfNow: isNative(performance.now),
    setTimeout: isNative(window.setTimeout),
    clearTimeout: isNative(window.clearTimeout),
    fetch: isNative(window.fetch),
    fnToString: isNative(fts),
    ftsName: fts.name,
    ftsLen: fts.length,
    ftsHasProto: "prototype" in fts,
    nonFnThrew,
    ctorThrew,
    userFnPreserved: fts.call(userFn).includes("return a + 1"),
    iframeFnToStringNative: !!iw && /\\[native code\\]/.test(iw.Function.prototype.toString.call(iw.Function.prototype.toString)),
  };
  document.getElementById("out").textContent = JSON.stringify(res);
})();
</script></body></html>"""
    d = fetch_json(html)
    assert d["perfNow"] is True, d
    assert d["setTimeout"] is True, d
    assert d["clearTimeout"] is True, d
    assert d["fetch"] is True, d
    assert d["fnToString"] is True, d
    assert d["ftsName"] == "toString" and d["ftsLen"] == 0, d
    assert d["ftsHasProto"] is False and d["ctorThrew"] is True, d
    assert d["nonFnThrew"] is True, d
    assert d["userFnPreserved"] is True, d
    assert d["iframeFnToStringNative"] is True, d


def test_3_timer_drain_completes_64_step_async_chain():
    html = b"""<!doctype html><html><body><pre id="out">incomplete</pre><script>
(() => {
  let step = 0;
  function tick() {
    step++;
    if (step < 64) {
      setTimeout(tick, 0);
    } else {
      document.getElementById("out").textContent = JSON.stringify({ steps: step, done: true });
    }
  }
  setTimeout(tick, 0);
})();
</script></body></html>"""
    d = fetch_json(html)
    assert d["done"] is True and d["steps"] == 64, d


def test_4_version_0390():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True, text=True, timeout=10,
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["version"] == _V, data


if __name__ == "__main__":
    tests = [
        test_1_performance_timeorigin_epoch_and_coarsened_now,
        test_2_native_function_tostring_returns_native_code,
        test_3_timer_drain_completes_64_step_async_chain,
        test_4_version_0390,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.56.0 regressions: {len(tests)}/{len(tests)} PASS")
