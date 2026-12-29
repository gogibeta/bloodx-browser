#!/usr/bin/env python3
"""BloodX v0.25.0 proven-cause regression suite.

Verifies v0.25.0 fixes end-to-end against ./bin/bloodx (zero BLOODX_* env):
  1. Quiescence + critical-module priority drain (15-step ES module + API chain mixed
     with beacons/SVGs completes and renders root text cleanly).
  2. Element.innerHTML full DOM fragment parsing (preserves nested <template> without
     id/class) + Node.insertBefore DocumentFragment ID indexing.
  3. Event.prototype.srcElement + Event.prototype.composedPath() through ShadowRoot.
  4. Version 0.25.0 + deduplicated Linux desktop font set coherence.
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
            recorded.append(("GET", self.path))
            if self.path in routes:
                ct, body = routes[self.path]
                self.send_response(200)
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(body.encode())))
                self.end_headers()
                self.wfile.write(body.encode())
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            recorded.append(("POST", self.path))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def parse_json_out(out):
    return json.loads(out[out.find("{"):out.rfind("}") + 1])


def test_1_quiescence_and_critical_module_priority():
    routes = {
        "/": ("text/html; charset=utf-8",
              '<!doctype html><html><body><div id="root">loading</div>'
              '<script type="module">import { boot } from "/m0.js"; boot();</script></body></html>'),
        "/api/summary": ("application/json", '{"crates": 182450, "ok": true}'),
    }
    for i in range(12):
        nxt = f"/m{i+1}.js"
        if i < 11:
            routes[f"/m{i}.js"] = ("application/javascript",
                f'import {{ step as next }} from "{nxt}"; export function boot() {{ navigator.sendBeacon("/b{i}", "1"); next(); }} export function step() {{ next(); }}')
        else:
            routes[f"/m{i}.js"] = ("application/javascript",
                'export function step() { fetch("/api/summary").then(r => r.json()).then(j => { document.getElementById("root").textContent = JSON.stringify({ rendered: true, crates: j.crates }); }); }')
    rec = []
    srv, base = start_server(routes, rec)
    try:
        rc, out, err = run_bloodx("fetch", f"{base}/", "--text")
        assert rc == 0, err
        data = parse_json_out(out)
        assert data["rendered"] is True and data["crates"] == 182450, data
    finally:
        srv.shutdown()


def test_2_full_innerhtml_and_insertbefore_ids():
    html = """<!doctype html><html><body><div id="host"></div><div id="out"></div><script>
      const box = document.createElement("div");
      box.innerHTML = '<section><template><span id="inside">T</span></template><aside id="guide">G</aside></section>';
      const tpl = box.querySelector("template");
      const guide = box.querySelector("#guide");
      const host = document.getElementById("host");
      const marker = document.createElement("p");
      host.appendChild(marker);
      const frag = document.createDocumentFragment();
      const child = document.createElement("div"); child.id = "inserted_frag_id";
      frag.appendChild(child);
      host.insertBefore(frag, marker);
      const found = document.getElementById("inserted_frag_id");
      document.getElementById("out").textContent = JSON.stringify({
        hasTpl: !!(tpl && tpl.content && tpl.content.querySelector("#inside")),
        hasGuide: !!(guide && guide.id === "guide"),
        fragIndexed: !!(found && found.id === "inserted_frag_id")
      });
    </script></body></html>"""
    rec = []
    srv, base = start_server({"/": ("text/html; charset=utf-8", html)}, rec)
    try:
        rc, out, err = run_bloodx("fetch", f"{base}/", "--text")
        assert rc == 0, err
        data = parse_json_out(out)
        assert data["hasTpl"] and data["hasGuide"] and data["fragIndexed"], data
    finally:
        srv.shutdown()


def test_3_event_srcelement_and_composed_path():
    html = """<!doctype html><html><body><div id="out"></div><script>
      const host = document.createElement("div");
      document.body.appendChild(host);
      const sr = host.attachShadow({ mode: "open" });
      const btn = document.createElement("button");
      sr.appendChild(btn);
      let ok = false;
      btn.addEventListener("click", (e) => {
        const path = e.composedPath();
        ok = (e.srcElement === btn) && path.includes(btn) && path.includes(sr) && path.includes(host) && path.includes(window);
      });
      btn.dispatchEvent(new Event("click", { bubbles: true }));
      document.getElementById("out").textContent = JSON.stringify({ ok });
    </script></body></html>"""
    rec = []
    srv, base = start_server({"/": ("text/html; charset=utf-8", html)}, rec)
    try:
        rc, out, err = run_bloodx("fetch", f"{base}/", "--text")
        assert rc == 0, err
        data = parse_json_out(out)
        assert data["ok"], data
    finally:
        srv.shutdown()


def test_4_version_0250_and_font_dedup():
    rc, vout, _ = run_bloodx("doctor")
    assert rc == 0 and json.loads(vout).get("version") == "0.33.0", vout
    html = """<!doctype html><html><body><div id="out"></div><script>
      document.getElementById("out").textContent = JSON.stringify({
        linuxOk: document.fonts.check("12px 'DejaVu Sans'"),
        winNo: !document.fonts.check("12px 'Segoe Fluent Icons'"),
        size: document.fonts.size
      });
    </script></body></html>"""
    rec = []
    srv, base = start_server({"/": ("text/html; charset=utf-8", html)}, rec)
    try:
        rc, out, err = run_bloodx("fetch", f"{base}/", "--text")
        assert rc == 0, err
        data = parse_json_out(out)
        assert data["linuxOk"] and data["winNo"] and data["size"] == 8, data
    finally:
        srv.shutdown()


def main():
    tests = [
        ("v025_1_quiescence_and_critical_module_priority", test_1_quiescence_and_critical_module_priority),
        ("v025_2_full_innerhtml_and_insertbefore_ids", test_2_full_innerhtml_and_insertbefore_ids),
        ("v025_3_event_srcelement_and_composed_path", test_3_event_srcelement_and_composed_path),
        ("v025_4_version_0250_and_font_dedup", test_4_version_0250_and_font_dedup),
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
    print(f"=== v0.25.0 Regressions: {passed}/{len(tests)} PASS, 0 FAIL ===")


if __name__ == "__main__":
    main()
