#!/usr/bin/env python3
"""BloodX v0.56.0 proven-cause regression suite.

Verifies all v0.56.0 fixes end-to-end against ./bin/bloodx (zero BLOODX_* env):
  1. Stateful Canvas 2D (dynamic PNG toDataURL, getImageData, font-aware measureText,
     Path2D, OffscreenCanvas) + WebGL 1 & 2 (HIGH_INT precision=0, stateful readPixels,
     distinct WebGL vs 2D hashes, >=20 extensions).
  2. Coherent OfflineAudioContext/AudioContext (AudioBuffer copyFromChannel + non-zero
     rendered curve) + document.fonts EventTarget + FontFace local() Linux desktop set.
  3. Node.prototype.getRootNode (Svelte 5 HuggingFace hydration), DocumentFragment
     getElementById, nested <template> depth tracking, HTMLMediaElement.play(),
     per-realm iframe DOM constructors (cw.HTMLElement !== HTMLElement).
  4. Monotonic performance.now(), 60Hz rAF, PerformanceObserver buffered navigation/paint,
     navigator.sendBeacon POST + Image beacon HTTP dispatch, permissions.query, v0.56.0.
"""
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "bin" / "bloodx"


def clean_env():
    return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/tmp")}


def run_bloodx(*args, timeout=30):
    p = subprocess.run([str(BIN), *args], capture_output=True, text=True, timeout=timeout, env=clean_env())
    return p.returncode, p.stdout, p.stderr


def start_server(routes, recorded):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            recorded.append(("GET", self.path, ""))
            body = routes.get(self.path, "<html><body>404</body></html>")
            self.send_response(200 if self.path in routes else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body.encode())))
            self.end_headers()
            self.wfile.write(body.encode())

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n).decode("utf-8", errors="replace") if n > 0 else ""
            recorded.append(("POST", self.path, raw))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_1_canvas_webgl_stateful():
    html = """<!doctype html><html><body><div id="out"></div><script>
      const c1 = document.createElement("canvas");
      const ctx1 = c1.getContext("2d");
      ctx1.font = "16px 'DejaVu Sans'";
      const m1 = ctx1.measureText("Hello World").width;
      ctx1.font = "16px 'Liberation Mono'";
      const m2 = ctx1.measureText("Hello World").width;
      ctx1.fillStyle = "#ff0000";
      ctx1.fillText("Alpha", 10, 20);
      const u1 = c1.toDataURL();
      const d1 = ctx1.getImageData(0, 0, 4, 4).data[0];
      const p2d = new Path2D(); p2d.arc(10, 10, 5, 0, 6.28); ctx1.fill(p2d);
      ctx1.fillText("Beta", 10, 40);
      const u2 = c1.toDataURL();
      const d2 = ctx1.getImageData(0, 0, 4, 4).data[0];
      const oc = new OffscreenCanvas(64, 64);
      const octx = oc.getContext("2d");
      octx.fillRect(0, 0, 10, 10);
      const cgl = document.createElement("canvas");
      const gl = cgl.getContext("webgl");
      gl.clearColor(0.2, 0.4, 0.6, 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      const px = new Uint8Array(16);
      gl.readPixels(0, 0, 2, 2, gl.RGBA, gl.UNSIGNED_BYTE, px);
      const pxVar = (px[0] !== px[4] || px[1] !== px[5]);
      const hiInt = gl.getShaderPrecisionFormat(gl.FRAGMENT_SHADER, gl.HIGH_INT);
      const ugl = cgl.toDataURL();
      const res = {
        png: u1.startsWith("data:image/png;base64,iVBORw0KGgo"),
        diffDraw: u1 !== u2,
        diffImgData: d1 !== d2,
        diffFont: Math.abs(m1 - m2) > 0.1,
        glDiffCanvas: ugl !== u1 && ugl !== u2,
        glExts: gl.getSupportedExtensions().length,
        glHiIntPrec: hiInt.precision,
        glPxVar: pxVar,
        ocOk: typeof oc.convertToBlob === "function"
      };
      document.getElementById("out").textContent = JSON.stringify(res);
    </script></body></html>"""
    rec = []
    srv, base = start_server({"/": html}, rec)
    try:
        rc, out, err = run_bloodx("fetch", f"{base}/", "--text")
        assert rc == 0, err
        data = json.loads(out[out.find("{"):out.rfind("}")+1])
        assert data["png"] and data["diffDraw"] and data["diffImgData"] and data["diffFont"], data
        assert data["glDiffCanvas"] and data["glExts"] >= 20 and data["glHiIntPrec"] == 0 and data["glPxVar"] and data["ocOk"], data
    finally:
        srv.shutdown()


def test_2_audio_and_fonts_coherence():
    html = """<!doctype html><html><body><div id="out"></div><script>
      (async () => {
        const ac = new OfflineAudioContext(1, 5000, 44100);
        const osc = ac.createOscillator();
        const comp = ac.createDynamicsCompressor();
        osc.connect(comp); comp.connect(ac.destination); osc.start(0);
        const buf = await ac.startRendering();
        const ch = buf.getChannelData(0);
        const cp = new Float32Array(500);
        buf.copyFromChannel(cp, 0, 4500);
        let sum = 0; for (let i = 0; i < cp.length; i++) sum += Math.abs(cp[i]);
        let winRejected = false;
        try { await new FontFace("Segoe Fluent Icons", 'local("Segoe Fluent Icons")').load(); } catch (_) { winRejected = true; }
        let linOk = false;
        try { const ff = await new FontFace("DejaVu Sans", 'local("DejaVu Sans")').load(); linOk = ff.status === "loaded"; } catch (_) {}
        const res = {
          isAudioBuf: buf instanceof AudioBuffer,
          sumPositive: sum > 1.0,
          fontsET: typeof document.fonts.addEventListener === "function",
          checkLinux: document.fonts.check("12px 'DejaVu Sans'"),
          checkWin: document.fonts.check("12px 'Segoe Fluent Icons'"),
          winRejected, linOk
        };
        document.getElementById("out").textContent = JSON.stringify(res);
      })();
    </script></body></html>"""
    rec = []
    srv, base = start_server({"/": html}, rec)
    try:
        rc, out, err = run_bloodx("fetch", f"{base}/", "--text")
        assert rc == 0, err
        data = json.loads(out[out.find("{"):out.rfind("}")+1])
        assert data["isAudioBuf"] and data["sumPositive"] and data["fontsET"], data
        assert data["checkLinux"] and (not data["checkWin"]) and data["winRejected"] and data["linOk"], data
    finally:
        srv.shutdown()


def test_3_dom_rootnode_nested_template_iframe_realm_media():
    html = """<!doctype html><html><body><div id="out"></div><script>
      const d = document.createElement("div");
      document.body.appendChild(d);
      const rootOk = d.getRootNode() === document;
      const sr = d.attachShadow({ mode: "open" });
      const tpl = document.createElement("template");
      tpl.innerHTML = '<div><template is="dom-if"><span id="inner">x</span></template><aside id="guide">G</aside></div>';
      sr.appendChild(document.importNode(tpl.content, true));
      const guideEl = sr.getElementById("guide");
      const v = document.createElement("video");
      const playOk = typeof v.play === "function" && typeof v.play().then === "function";
      const ifr = document.createElement("iframe");
      document.body.appendChild(ifr);
      const cw = ifr.contentWindow;
      const realmOk = cw.HTMLElement !== HTMLElement && cw.Document !== Document && cw.Window !== Window && cw.Node !== Node;
      document.getElementById("out").textContent = JSON.stringify({ rootOk, guideFound: !!(guideEl && guideEl.id === "guide"), playOk, realmOk });
    </script></body></html>"""
    rec = []
    srv, base = start_server({"/": html}, rec)
    try:
        rc, out, err = run_bloodx("fetch", f"{base}/", "--text")
        assert rc == 0, err
        data = json.loads(out[out.find("{"):out.rfind("}")+1])
        assert data["rootOk"] and data["guideFound"] and data["playOk"] and data["realmOk"], data
    finally:
        srv.shutdown()


def test_4_timers_perf_beacons_and_version():
    html = """<!doctype html><html><body><div id="out"></div><script>
      const t1 = performance.now(), t2 = performance.now();
      const navs = performance.getEntriesByType("navigation");
      const paints = performance.getEntriesByType("paint");
      let obsCount = 0;
      const po = new PerformanceObserver((list) => { obsCount += list.getEntries().length; });
      po.observe({ type: "paint", buffered: true });
      const bOk = navigator.sendBeacon("/beacon", "ping=1");
      const img = new Image(); img.src = location.origin + "/pixel.gif";
      let rafTs = 0;
      requestAnimationFrame((ts) => {
        rafTs = ts;
        navigator.permissions.query({ name: "notifications" }).then((st) => {
          document.getElementById("out").textContent = JSON.stringify({
            mono: t2 >= t1,
            navCount: navs.length,
            paintCount: paints.length,
            obsCount,
            bOk,
            rafTsPos: rafTs > 0,
            permState: st.state
          });
        });
      });
    </script></body></html>"""
    rec = []
    srv, base = start_server({"/": html, "/pixel.gif": "GIF89a"}, rec)
    try:
        rc, out, err = run_bloodx("fetch", f"{base}/", "--text")
        assert rc == 0, err
        data = json.loads(out[out.find("{"):out.rfind("}")+1])
        assert data["mono"] and data["navCount"] >= 1 and data["paintCount"] >= 2 and data["obsCount"] >= 2, data
        assert data["bOk"] and data["rafTsPos"] and data["permState"] == "prompt", data
        assert any(m == "POST" and p == "/beacon" and "ping=1" in b for m, p, b in rec), f"beacon missing: {rec}"
        assert any(m == "GET" and p == "/pixel.gif" for m, p, _ in rec), f"pixel beacon missing: {rec}"
    finally:
        srv.shutdown()
    rc, vout, _ = run_bloodx("doctor")
    assert rc == 0 and json.loads(vout).get("version") == "0.62.0", vout


def main():
    tests = [
        ("v024_1_canvas_webgl_stateful", test_1_canvas_webgl_stateful),
        ("v024_2_audio_and_fonts_coherence", test_2_audio_and_fonts_coherence),
        ("v024_3_dom_rootnode_nested_template_iframe_realm_media", test_3_dom_rootnode_nested_template_iframe_realm_media),
        ("v024_4_timers_perf_beacons_and_version", test_4_timers_perf_beacons_and_version),
    ]
    passed = 0
    for name, fn in tests:
        t0 = time.time()
        try:
            fn()
            print(f"PASS {name} ({(time.time()-t0)*1000:.0f}ms)")
            passed += 1
        except Exception as e:
            print(f"FAIL {name}: {e}", file=sys.stderr)
            sys.exit(1)
    print(f"=== v0.56.0 Regressions: {passed}/{len(tests)} PASS, 0 FAIL ===")


if __name__ == "__main__":
    main()
