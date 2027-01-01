#!/usr/bin/env python3
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

BIN = os.path.abspath("./bin/bloodx")


def clean_env():
    return {k: v for k, v in os.environ.items() if not k.startswith("BLOODX_")}


class McpClient:
    def __init__(self):
        self.p = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=clean_env(),
        )
        self.id = 0
        self.call("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "v057", "version": "1"}})

    def call(self, method, params):
        self.id += 1
        req = {"jsonrpc": "2.0", "id": self.id, "method": method, "params": params}
        self.p.stdin.write(json.dumps(req) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        assert line, f"EOF on {method}"
        return json.loads(line)

    def tool(self, name, args=None):
        resp = self.call("tools/call", {"name": name, "arguments": args or {}})
        txt = resp["result"]["content"][0]["text"]
        try:
            return json.loads(txt)
        except Exception:
            return txt

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=3)
        except Exception:
            self.p.kill()


def test_web_crypto_and_webidl_and_intl():
    html = """<!doctype html><html><head><title>v057</title></head><body><pre id="out"></pre>
<script>
const early = {
  rs: document.readyState,
  tLoadEnd: performance.timing.loadEventEnd,
  tRespEnd: performance.timing.responseEnd,
  tNowEpoch: Date.now(),
  nLoadEnd: performance.getEntriesByType('navigation')[0].loadEventEnd,
  nRespEnd: performance.getEntriesByType('navigation')[0].responseEnd,
  pNow: performance.now(),
  csi1: chrome.csi()
};
window.addEventListener('load', () => {
  const u1 = crypto.randomUUID(), u2 = crypto.randomUUID();
  const a1 = new Uint32Array(4), a2 = new Uint32Array(4);
  crypto.getRandomValues(a1); crypto.getRandomValues(a2);
  let floatErr = false;
  try { crypto.getRandomValues(new Float32Array(2)); } catch (e) { floatErr = e instanceof TypeError; }
  const dtf = new Intl.DateTimeFormat('en-US');
  const fmt2000 = dtf.format(new Date(Date.UTC(2000, 6, 15, 12, 0, 0)));
  const parts2000 = dtf.formatToParts(new Date(Date.UTC(2000, 6, 15, 12, 0, 0))).map(p => p.value).join('');
  const gUa = Object.getOwnPropertyDescriptor(Navigator.prototype, 'userAgent').get;
  let illInv = false;
  try { gUa.call({}); } catch (e) { illInv = e instanceof TypeError; }
  const nav = performance.getEntriesByType('navigation')[0];
  const pt = performance.timing;
  const lt = chrome.loadTimes();
  const csi2 = chrome.csi();
  document.getElementById('out').textContent = JSON.stringify({
    early,
    u1, u2,
    a1: Array.from(a1), a2: Array.from(a2),
    floatErr, fmt2000, parts2000,
    navOwn: Object.getOwnPropertyNames(navigator).length,
    scrOwn: Object.getOwnPropertyNames(screen).length,
    navInst: navigator instanceof Navigator,
    scrInst: screen instanceof Screen,
    perfInst: performance instanceof Performance,
    locInst: location instanceof Location,
    histInst: history instanceof History,
    cryInst: crypto instanceof Crypto,
    subInst: crypto.subtle instanceof SubtleCrypto,
    plInst: navigator.plugins instanceof PluginArray,
    mtInst: navigator.mimeTypes instanceof MimeTypeArray,
    tags: [
      Object.prototype.toString.call(navigator),
      Object.prototype.toString.call(screen),
      Object.prototype.toString.call(performance),
      Object.prototype.toString.call(location),
      Object.prototype.toString.call(history),
      Object.prototype.toString.call(crypto),
      Object.prototype.toString.call(navigator.plugins)
    ],
    gUaName: gUa.name,
    gUaHasProto: 'prototype' in gUa,
    gUaNative: gUa.toString().includes('[native code]'),
    illInv,
    post: {
      domInteractive: pt.domInteractive,
      dclStart: pt.domContentLoadedEventStart,
      dclEnd: pt.domContentLoadedEventEnd,
      domComplete: pt.domComplete,
      loadStart: pt.loadEventStart,
      loadEnd: pt.loadEventEnd,
      navLoadEnd: nav.loadEventEnd,
      csiStartSame: early.csi1.startE === csi2.startE,
      ltReq: lt.requestTime,
      ltCommit: lt.commitLoadTime,
      ltDocEnd: lt.finishDocumentLoadTime
    }
  });
});
</script></body></html>"""

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode())
        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    c = McpClient()
    try:
        c.tool("goto", {"url": f"http://127.0.0.1:{port}/"})
        ev = c.tool("evaluate", {"expression": "document.getElementById('out').textContent"})
        d = json.loads(ev["value"])
        uuid_re = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
        assert uuid_re.match(d["u1"]) and uuid_re.match(d["u2"]) and d["u1"] != d["u2"], d
        assert d["u1"] != "00000000-0000-4000-8000-000000000000", d
        assert d["a1"] != d["a2"] and any(x > 255 for x in d["a1"]), f"weak getRandomValues: {d['a1']}"
        assert d["floatErr"] is True
        assert d["fmt2000"] == "7/15/2000" and d["parts2000"] == "7/15/2000", d
        assert d["navOwn"] == 0 and d["scrOwn"] == 0, d
        assert all([d["navInst"], d["scrInst"], d["perfInst"], d["locInst"], d["histInst"], d["cryInst"], d["subInst"], d["plInst"], d["mtInst"]]), d
        assert d["tags"] == [
            "[object Navigator]", "[object Screen]", "[object Performance]",
            "[object Location]", "[object History]", "[object Crypto]", "[object PluginArray]"
        ], d["tags"]
        assert d["gUaName"] == "get userAgent" and d["gUaHasProto"] is False and d["gUaNative"] is True and d["illInv"] is True, d
        e = d["early"]
        assert e["rs"] == "loading" and e["tLoadEnd"] == 0 and e["nLoadEnd"] == 0, e
        assert e["tRespEnd"] <= e["tNowEpoch"] and e["nRespEnd"] <= e["pNow"], e
        p = d["post"]
        assert 0 < p["domInteractive"] <= p["dclStart"] <= p["dclEnd"] <= p["domComplete"] <= p["loadStart"], p
        assert p["csiStartSame"] is True and p["ltReq"] < p["ltCommit"] <= p["ltDocEnd"], p
    finally:
        c.close()
        srv.shutdown()
    print("PASS test_web_crypto_and_webidl_and_intl")


def test_doctor_v057():
    r = subprocess.run([BIN, "doctor"], capture_output=True, text=True, env=clean_env(), timeout=10)
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)
    assert d["ok"] is True and d["version"] == _V and d["mcp_tools"] == 83, d
    assert d["auto_freeze"] is True and d["auto_freeze_after_tabs"] == 6 and d["auto_freeze_after_minutes"] == 20, d
    print("PASS test_doctor_v057")


if __name__ == "__main__":
    test_web_crypto_and_webidl_and_intl()
    test_doctor_v057()
    print("v0.57.0 regressions: 2/2 PASS")
