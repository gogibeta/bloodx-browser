#!/usr/bin/env python3
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import http.server
import json
import os
import shutil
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
    td = tempfile.mkdtemp(prefix="bloodx_v031_")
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
        shutil.rmtree(td, ignore_errors=True)


def test_1_element_prototype_style_and_toggle_attribute():
    html = """<!doctype html><html><body><div id="out"></div><script>
const protoNames = new Set(Object.getOwnPropertyNames(Element.prototype));
const hasStyle = protoNames.has("style");
const hasHidden = protoNames.has("hidden");
const hasSlot = protoNames.has("slot");
const t1 = document.documentElement.toggleAttribute("data-dark");
const t2 = document.documentElement.toggleAttribute("data-dark");
const t3 = document.documentElement.toggleAttribute("data-dark", true);
document.getElementById("out").textContent = [hasStyle, hasHidden, hasSlot, t1, t2, t3].join("|");
</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0, err
    assert "true|true|true|true|false|true" in out, f"Element.prototype check failed: {out!r}"


def test_2_element_has_attributes_polymer_template():
    html = """<!doctype html><html><body><div id="out"></div><script>
const a = document.createElement("div");
const b = document.createElement("div");
b.setAttribute("id", "guide");
document.getElementById("out").textContent = String(a.hasAttributes()) + "|" + String(b.hasAttributes());
</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0, err
    assert "false|true" in out, f"hasAttributes failed: {out!r}"


def test_3_same_origin_referer_and_sfs_across_mcp_goto():
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Referer", ""), self.headers.get("Sec-Fetch-Site", "")))
            body = f"<html><body><h1>Path {self.path}</h1></body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v031_ref_")
    try:
        p = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env={"PATH": "/usr/bin:/bin", "HOME": td},
        )
        for msg in [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/"}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/search?q=rust"}}},
        ]:
            p.stdin.write(json.dumps(msg) + "\n")
            p.stdin.flush()
            p.stdout.readline()
        p.terminate()
        p.wait(timeout=3)
        assert len(seen) >= 2, seen
        assert seen[0][2] == "none", seen
        assert seen[1][0] == "/search?q=rust", seen
        assert seen[1][1] == f"http://127.0.0.1:{port}/", f"expected same-origin Referer, got {seen}"
        assert seen[1][2] == "same-origin", f"expected same-origin SFS, got {seen}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0310():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["version"] == _V, data


if __name__ == "__main__":
    tests = [
        test_1_element_prototype_style_and_toggle_attribute,
        test_2_element_has_attributes_polymer_template,
        test_3_same_origin_referer_and_sfs_across_mcp_goto,
        test_4_version_0310,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.56.0 regressions: {len(tests)}/{len(tests)} PASS")
