#!/usr/bin/env python3
"""BloodX v0.40.0 Google SearchGuard Diagnostic Experiment Harness (E1, E2, E3, E7, E8).

Zero speculative scoring changes: purely diagnostic instrumentation and controlled A/B
experiments derived from report.md (2026-12-29):
  - E1: Interleaved ABBA BloodX vs reference engine (e.g. stock Moli) with E2 SG_SS logging
  - E2: Extract sg_ss_len, sg_ss_gen_ms, sg_ss_age_ms, hops, subresources, outcome per attempt
  - E3: Interleaved Chrome-claiming (default env -i) vs truthful UA (BLOODX_HONEST_UA=1)
  - E7: Own-page JS API surface inventory (all BotGuard/SearchGuard probes + iframe pristinity)
  - E8: Own-page timing distribution (n=1000 performance.now deltas, setTimeout(0/1/4), Date drift, hot-loop)
"""
import argparse
import http.server
import json
import os
import re
import shutil
import socketserver
import statistics
import subprocess
import sys
import tempfile
import threading
import time

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def start_local_server(html_body: bytes):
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


E7_HTML = b"""<!doctype html><html><head><title>E7 Surface Probe</title></head><body><pre id="out">wait</pre><script>
(() => {
  const safe = (fn) => { try { return fn(); } catch (e) { return "ERR:" + String(e); } };
  const isNative = (fn) => safe(() => typeof fn === "function" && /\\[native code\\]/.test(Function.prototype.toString.call(fn)));
  const ifr = document.createElement("iframe");
  document.body.appendChild(ifr);
  const iw = ifr.contentWindow;
  const res = {
    ua: navigator.userAgent,
    platform: navigator.platform,
    webdriver: navigator.webdriver,
    hardwareConcurrency: navigator.hardwareConcurrency,
    deviceMemory: "deviceMemory" in navigator ? navigator.deviceMemory : null,
    maxTouchPoints: navigator.maxTouchPoints,
    languages: safe(() => Array.from(navigator.languages || [])),
    pluginsLen: safe(() => navigator.plugins ? navigator.plugins.length : -1),
    mimeTypesLen: safe(() => navigator.mimeTypes ? navigator.mimeTypes.length : -1),
    hasConnection: "connection" in navigator,
    hasUserAgentData: "userAgentData" in navigator,
    uaDataBrands: safe(() => navigator.userAgentData ? navigator.userAgentData.brands : null),
    hasChromeObj: typeof window.chrome !== "undefined",
    chromeKeys: safe(() => window.chrome ? Object.keys(window.chrome) : []),
    hasTrustedTypes: typeof window.trustedTypes !== "undefined",
    hasPerfMemory: !!(window.performance && window.performance.memory),
    perfEntriesCount: safe(() => performance.getEntriesByType ? performance.getEntriesByType("navigation").length : -1),
    hasRequestIdleCallback: typeof window.requestIdleCallback === "function",
    isSecureContext: window.isSecureContext,
    historyLength: window.history ? window.history.length : -1,
    screen: { w: screen.width, h: screen.height, aw: screen.availWidth, ah: screen.availHeight, dpr: window.devicePixelRatio },
    win: { iw: window.innerWidth, ih: window.innerHeight, ow: window.outerWidth, oh: window.outerHeight },
    docState: { hidden: document.hidden, readyState: document.readyState, hasFocus: safe(() => document.hasFocus()) },
    hasPermissions: !!(navigator.permissions && typeof navigator.permissions.query === "function"),
    hasMediaDevices: !!(navigator.mediaDevices && typeof navigator.mediaDevices.enumerateDevices === "function"),
    hasStorageEstimate: !!(navigator.storage && typeof navigator.storage.estimate === "function"),
    nativeToString: {
      perfNow: isNative(performance.now),
      setTimeout: isNative(window.setTimeout),
      fnToString: isNative(Function.prototype.toString),
    },
    iframeRealm: {
      created: !!iw,
      distinctWindow: !!iw && iw !== window,
      hasOwnPerfNow: !!iw && typeof iw.performance?.now === "function",
      fnToStringNative: !!iw && isNative(iw.Function?.prototype?.toString),
    }
  };
  document.getElementById("out").textContent = JSON.stringify(res, null, 2);
})();
</script></body></html>"""


E8_HTML = b"""<!doctype html><html><head><title>E8 Timing Probe</title></head><body><pre id="out">wait</pre><script>
(() => {
  const N = 1000;
  const samples = new Array(N);
  for (let i = 0; i < N; i++) samples[i] = performance.now();
  const deltas = [];
  let zeros = 0, nonMono = 0;
  for (let i = 1; i < N; i++) {
    const d = samples[i] - samples[i - 1];
    if (d === 0) zeros++;
    if (d < 0) nonMono++;
    if (d > 0) deltas.push(d);
  }
  deltas.sort((a, b) => a - b);
  const pct = (arr, p) => arr.length ? arr[Math.min(arr.length - 1, Math.floor(arr.length * p))] : 0;

  // Hot-loop warmup curve (5 chunks of 50k iterations to inspect JIT vs jitless curve)
  const loopMs = [];
  let acc = 0;
  for (let c = 0; c < 5; c++) {
    const t0 = performance.now();
    for (let j = 0; j < 50000; j++) acc = (acc + (j * 31 ^ (j >>> 3))) | 0;
    loopMs.push(Number((performance.now() - t0).toFixed(3)));
  }

  // Date.now vs performance.now rate coherence
  const d0 = Date.now(), p0 = performance.now();
  let sink = acc;
  for (let j = 0; j < 100000; j++) sink = (sink + j) | 0;
  const dDt = Date.now() - d0;
  const pDt = Number((performance.now() - p0).toFixed(3));

  // setTimeout(0/1/4) actual delays
  const timerObs = {};
  const runTimer = (delay, next) => {
    const t0 = performance.now();
    setTimeout(() => {
      timerObs["t" + delay] = Number((performance.now() - t0).toFixed(3));
      next();
    }, delay);
  };
  runTimer(0, () => runTimer(1, () => runTimer(4, () => {
    const out = {
      samples: N,
      timeOrigin: performance.timeOrigin,
      perfNow: {
        zeros,
        nonMonotonic: nonMono,
        nonzeroCount: deltas.length,
        minPosMs: deltas.length ? Number(deltas[0].toFixed(4)) : 0,
        p50PosMs: Number(pct(deltas, 0.5).toFixed(4)),
        p95PosMs: Number(pct(deltas, 0.95).toFixed(4)),
        maxPosMs: deltas.length ? Number(deltas[deltas.length - 1].toFixed(4)) : 0,
      },
      hotLoop5x50kMs: loopMs,
      dateVsPerfMs: { dateDeltaMs: dDt, perfDeltaMs: pDt, sinkGuard: sink & 1 },
      setTimeoutMs: timerObs,
    };
    document.getElementById("out").textContent = JSON.stringify(out, null, 2);
  })));
})();
</script></body></html>"""


def run_own_page(html_body: bytes, honest_ua: bool = False):
    srv, port = start_local_server(html_body)
    td = tempfile.mkdtemp(prefix="bloodx_diag_")
    try:
        env = {"PATH": "/usr/bin:/bin", "HOME": td}
        if honest_ua:
            env["BLOODX_HONEST_UA"] = "1"
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env=env, capture_output=True, text=True, timeout=20,
        )
        m = re.search(r"\{.*\}", r.stdout, re.S)
        if not m:
            raise RuntimeError(f"failed to parse JSON from output: {r.stdout[:400]!r} stderr={r.stderr[:200]!r}")
        return json.loads(m.group(0))
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def parse_wire_metrics(stderr_text: str):
    out = {}
    for key in ("status", "hops", "js_hops", "subresources", "html_subres", "drain_reqs", "sg_ss_len", "sg_ss_gen_ms", "sg_ss_age_ms", "elapsed_ms"):
        m = re.search(rf"{key}=(\d+)", stderr_text)
        if m:
            out[key] = int(m.group(1))
    m_ck = re.search(r"cookies_sent=\[([^\]]*)\]", stderr_text)
    if m_ck:
        out["cookies_sent"] = [c for c in m_ck.group(1).split(",") if c]
    return out


def run_google_attempt(query: str, arm: str, profile_dir: str, honest_ua: bool = False, ref_cmd: str = ""):
    env = {"PATH": "/usr/bin:/bin", "HOME": profile_dir, "BLOODX_NET_TRACE": "1"}
    if honest_ua:
        env["BLOODX_HONEST_UA"] = "1"
    url = f"https://www.google.com/search?q={query}"
    t0 = time.time()
    if arm == "ref" and ref_cmd:
        cmd = ref_cmd.replace("{URL}", url)
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=45)
        txt = r.stdout
        verdict = "sorry" if ("/sorry" in txt or "unusual traffic" in txt.lower()) else ("serp" if len(txt) > 3000 else "other")
        return {"arm": "ref", "query": query, "bytes": len(txt), "elapsed_ms": int((time.time() - t0) * 1000), "verdict": verdict}
    r = subprocess.run([BIN, "fetch", url, "--text"], env=env, capture_output=True, text=True, timeout=45)
    txt = r.stdout
    verdict = "sorry" if ("/sorry" in r.stderr or "unusual traffic" in txt.lower()) else ("serp" if len(txt) > 3000 else "other")
    metrics = parse_wire_metrics(r.stderr)
    return {"arm": arm, "query": query, "bytes": len(txt), "verdict": verdict, **metrics}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", choices=["e1", "e3", "e7", "e8"], required=True)
    ap.add_argument("--n", type=int, default=4, help="Attempts per arm for E1/E3")
    ap.add_argument("--interval-s", type=float, default=60.0, help="Spacing between queries in seconds")
    ap.add_argument("--ref-cmd", default="", help="Reference engine command template with {URL} for E1")
    ap.add_argument("--honest-ua", action="store_true", help="Run E7 with BLOODX_HONEST_UA=1")
    ap.add_argument("--out", default="", help="Optional path to write JSON report")
    args = ap.parse_args()

    if args.exp == "e7":
        res = run_own_page(E7_HTML, honest_ua=args.honest_ua)
    elif args.exp == "e8":
        res = run_own_page(E8_HTML)
    elif args.exp in ("e1", "e3"):
        queries = ["rust+programming+language", "linux+kernel+release", "weather+san+diego", "sqlite+fts5+docs", "python+asyncio+tutorial", "http2+hpack+rfc"]
        # ABBA interleaved schedule
        pattern = ["A", "B", "B", "A"]
        rows = []
        for idx in range(args.n * 2):
            slot = pattern[idx % 4]
            q = queries[idx % len(queries)]
            td = tempfile.mkdtemp(prefix=f"bx_{args.exp}_{idx}_")
            try:
                if args.exp == "e1":
                    row = run_google_attempt(q, "bloodx" if slot == "A" else "ref", td, ref_cmd=args.ref_cmd)
                else:
                    row = run_google_attempt(q, "chrome_ua" if slot == "A" else "honest_ua", td, honest_ua=(slot == "B"))
                rows.append(row)
                print(json.dumps(row), flush=True)
                if idx + 1 < args.n * 2 and args.interval_s > 0:
                    time.sleep(args.interval_s)
            finally:
                shutil.rmtree(td, ignore_errors=True)
        res = {"experiment": args.exp, "rows": rows}

    txt = json.dumps(res, indent=2)
    if args.out:
        with open(args.out, "w") as f:
            f.write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    main()
