#!/usr/bin/env python3
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import json
import os
import subprocess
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
        self.call("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "v058", "version": "1"}})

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


def test_dom_fast_paths_and_semantics():
    html = """<!doctype html><html><head><title>v058</title></head><body>
<div id="app"><ul id="list"><li class="row a" data-k="1">One</li><li class="row b" data-k="2">Two</li></ul></div>
<pre id="out"></pre>
<script>
const app = document.getElementById('app');
const list = document.getElementById('list');
const obsRecs = [];
const mo = new MutationObserver(recs => { for (const r of recs) obsRecs.push(r.type + ':' + (r.attributeName || 'child')); });
mo.observe(list, { childList: true, attributes: true, subtree: true });

const li3 = document.createElement('li');
li3.setAttribute('class', 'row c');
li3.setAttribute('data-k', '3');
li3.textContent = 'Three';
list.appendChild(li3);
li3.setAttribute('data-k', '3b');
for (const r of mo.takeRecords()) obsRecs.push(r.type + ':' + (r.attributeName || 'child'));
mo.disconnect();

const box = document.createElement('div');
box.setAttribute('style', 'width:240px;height:80px;display:block');
const r1 = box.getBoundingClientRect();
const cs0 = getComputedStyle(li3);
li3.style.color = 'rgb(10, 20, 30)';
const cs1 = getComputedStyle(li3);

const frag = document.createDocumentFragment();
for (let i = 0; i < 40; i++) {
  const el = document.createElement('span');
  el.setAttribute('class', i % 2 === 0 ? 'even' : 'odd');
  el.setAttribute('data-i', String(i));
  frag.appendChild(el);
}
const fFirst = frag.querySelector('.odd');
const fAll = frag.querySelectorAll('span.even');

// Quick DOM + React-style timing sanity
const t0 = performance.now();
const host = document.createElement('ul');
for (let i = 0; i < 60; i++) {
  const x = document.createElement('li');
  x.setAttribute('class', 'bench-row');
  x.setAttribute('data-id', String(i));
  x.textContent = 'R' + i;
  host.appendChild(x);
}
const rows = host.querySelectorAll('.bench-row');
const domMs = Number((performance.now() - t0).toFixed(2));

document.getElementById('out').textContent = JSON.stringify({
  obsRecs,
  qId: !!document.querySelector('#list'),
  qCls: list.querySelectorAll('.row').length,
  qTagCls: list.querySelectorAll('li.b').length,
  qAttr: list.querySelector('[data-k="3b"]') === li3,
  qComplex: document.querySelectorAll('li.row, #app').length,
  fFirstOk: !!(fFirst && fFirst.getAttribute('data-i') === '1'),
  fAllLen: fAll.length,
  sheetOk: Array.isArray(li3.sheet.cssRules) && typeof li3.sheet.insertRule === 'function',
  rectW: r1.width, rectH: r1.height,
  cs0Disp: cs0.display, cs1Col: cs1.color,
  rowsLen: rows.length, domMs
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
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    c = McpClient()
    try:
        c.tool("goto", {"url": f"http://127.0.0.1:{port}/"})
        ev = c.tool("evaluate", {"expression": "document.getElementById('out').textContent"})
        d = json.loads(ev["value"])
        assert "childList:child" in d["obsRecs"] and "attributes:data-k" in d["obsRecs"], d
        assert d["qId"] is True and d["qCls"] == 3 and d["qTagCls"] == 1 and d["qAttr"] is True, d
        assert d["qComplex"] >= 3 and d["fFirstOk"] is True and d["fAllLen"] == 20, d
        assert d["sheetOk"] is True and d["rectW"] == 240 and d["rectH"] == 80, d
        assert d["cs0Disp"] == "block" and d["cs1Col"] == "rgb(10, 20, 30)", d
        assert d["rowsLen"] == 60 and d["domMs"] < 50, d
    finally:
        c.close()
        srv.shutdown()
    print(f"PASS test_dom_fast_paths_and_semantics (domMs={d['domMs']}ms)")


def test_doctor_v058():
    r = subprocess.run([BIN, "doctor"], capture_output=True, text=True, env=clean_env(), timeout=10)
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)
    assert d["ok"] is True and d["version"] == _V and d["mcp_tools"] == 83, d
    assert d["auto_freeze"] is True and d["auto_freeze_after_tabs"] == 6 and d["auto_freeze_after_minutes"] == 20, d
    print("PASS test_doctor_v058")


if __name__ == "__main__":
    test_dom_fast_paths_and_semantics()
    test_doctor_v058()
    print("current regressions: 2/2 PASS")
