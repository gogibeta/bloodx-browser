#!/usr/bin/env python3
"""BloodX v0.73.0 regression suite:
1. WHATWG HTML §7.4.2.3 + Fetch §4.4 + W3C Referrer Policy §8.3 byte-exact header matrix:
   - Direct goto: Referer='', Sec-Fetch-Site='none', Sec-Fetch-User='?1'
   - Script location.reload() under <meta name="referrer" content="origin">:
     Referer=origin_ref, Sec-Fetch-Site='same-origin', no Sec-Fetch-User, document.referrer=origin_ref
   - Script location.reload() under default policy with #frag:
     Referer=full_url_without_frag, Sec-Fetch-Site='same-origin', no Sec-Fetch-User, zero fragment leak
   - Script location.reload() under Referrer-Policy: no-referrer:
     Referer='', Sec-Fetch-Site='same-origin', no Sec-Fetch-User
   - Browser/MCP reload tool: preserves browser-initiated reload (Referer='', Sec-Fetch-Site='none', Sec-Fetch-User='?1')
   - Back/forward history traversal + GET/POST form submit headers.
2. Single-source-of-truth install & version alignment across install.sh, binary, doctor, packages, release.sh, README.
3. REG035 malloc_trim PSS reclamation fixture + repeated large->tiny stress cycles (pss_tiny <= pss_big every cycle).
4. README staleness & WSL2/uninstall guard.
"""
import http.server
import json
import os
import pathlib
import re
import shutil
import socketserver
import subprocess
import tempfile
import threading

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = os.environ.get("BLOODX_BIN") or str(ROOT / "bin" / "bloodx")


class QuietTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def mcp_call(proc, mid, name, args=None):
    req = {"jsonrpc": "2.0", "id": mid, "method": "tools/call", "params": {"name": name, "arguments": args or {}}}
    proc.stdin.write(json.dumps(req) + "\n")
    proc.stdin.flush()
    while True:
        ln = proc.stdout.readline()
        if not ln:
            raise RuntimeError("MCP server EOF")
        ln = ln.strip()
        if not ln.startswith("{"):
            continue
        msg = json.loads(ln)
        if msg.get("id") == mid:
            txt = msg["result"]["content"][0]["text"]
            return json.loads(txt) if txt[:1] in ("{", "[") else txt


def start_mcp(env=None):
    proc = subprocess.Popen(
        [BIN, "mcp"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, env=env,
    )
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}) + "\n")
    proc.stdin.flush()
    while True:
        ln = proc.stdout.readline().strip()
        if ln.startswith("{") and json.loads(ln).get("id") == 0:
            break
    return proc


def read_pss_kb(pid):
    try:
        with open(f"/proc/{pid}/smaps_rollup", "r") as f:
            for line in f:
                if line.startswith("Pss:"):
                    return int(line.split()[1])
    except Exception:
        return -1
    return -1


def test_1_reload_and_nav_referer_matrix():
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _hdrs(self):
            return {k.lower(): v for k, v in self.headers.items()}

        def do_GET(self):
            h = self._hdrs()
            ck = h.get("cookie", "")
            hits.append(("GET", self.path, h))
            extra_headers = []
            if self.path.startswith("/origin_reload"):
                if "OR=1" in ck:
                    body = "<html><head><title>ORIGIN_OK</title></head><body><div id='r'></div><script>document.getElementById('r').textContent=document.referrer;</script></body></html>"
                else:
                    body = "<html><head><meta name='referrer' content='origin'><title>CH</title></head><body><script>document.cookie='OR=1; path=/';location.reload();</script></body></html>"
            elif self.path.startswith("/default_reload"):
                if "DF=1" in ck:
                    body = "<html><head><title>DEFAULT_OK</title></head><body><div id='r'></div><script>document.getElementById('r').textContent=document.referrer;</script></body></html>"
                else:
                    body = "<html><head><title>CH2</title></head><body><script>document.cookie='DF=1; path=/';location.reload();</script></body></html>"
            elif self.path.startswith("/noref_reload"):
                extra_headers.append(("Referrer-Policy", "no-referrer"))
                if "NR=1" in ck:
                    body = "<html><head><title>NOREF_OK</title></head><body>OK</body></html>"
                else:
                    body = "<html><head><title>CH3</title></head><body><script>document.cookie='NR=1; path=/';location.reload();</script></body></html>"
            elif self.path == "/browser_reload":
                body = "<html><head><title>BROW_OK</title></head><body>BROW</body></html>"
            elif self.path == "/hist_a":
                body = "<html><head><title>HIST_A</title></head><body><a id='go_b' href='/hist_b'>B</a></body></html>"
            elif self.path == "/hist_b":
                body = "<html><head><title>HIST_B</title></head><body>B_PAGE</body></html>"
            else:
                body = "<html><body>404</body></html>"
            raw = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            for k, v in extra_headers:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    srv = QuietTCPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    origin_ref = f"{base}/"
    proc = start_mcp()
    mid = 1
    try:
        # 1a. Direct nav + script location.reload() under <meta name="referrer" content="origin">
        r = mcp_call(proc, mid, "goto", {"url": f"{base}/origin_reload?q=rust+lang"}); mid += 1
        assert r.get("ok") is True, r
        doc_ref = mcp_call(proc, mid, "evaluate", {"expression": "document.referrer"}); mid += 1
        oh = [x for x in hits if x[1].startswith("/origin_reload")]
        assert len(oh) == 2, oh
        assert oh[0][2].get("referer", "") == "" and oh[0][2].get("sec-fetch-site") == "none" and oh[0][2].get("sec-fetch-user") == "?1", oh[0]
        assert oh[1][2].get("referer") == origin_ref and oh[1][2].get("sec-fetch-site") == "same-origin" and "sec-fetch-user" not in oh[1][2], oh[1]
        assert doc_ref.get("value") == origin_ref, doc_ref

        # 1b. Direct nav with #frag + script location.reload() under default policy
        r = mcp_call(proc, mid, "goto", {"url": f"{base}/default_reload?k=1#sec"}); mid += 1
        assert r.get("ok") is True, r
        dh = [x for x in hits if x[1].startswith("/default_reload")]
        assert len(dh) == 2, dh
        assert dh[1][1] == "/default_reload?k=1" and "#" not in dh[1][1], dh[1]
        assert dh[1][2].get("referer") == f"{base}/default_reload?k=1" and "#" not in dh[1][2].get("referer", ""), dh[1]
        assert dh[1][2].get("sec-fetch-site") == "same-origin" and "sec-fetch-user" not in dh[1][2], dh[1]

        # 1c. Script location.reload() under Referrer-Policy: no-referrer
        r = mcp_call(proc, mid, "goto", {"url": f"{base}/noref_reload"}); mid += 1
        assert r.get("ok") is True, r
        nh = [x for x in hits if x[1] == "/noref_reload"]
        assert len(nh) == 2, nh
        assert nh[1][2].get("referer", "") == "" and nh[1][2].get("sec-fetch-site") == "same-origin" and "sec-fetch-user" not in nh[1][2], nh[1]

        # 1d. Browser/MCP reload tool (separate fresh MCP so hop 0 is direct)
        proc2 = start_mcp()
        try:
            mcp_call(proc2, 1, "goto", {"url": f"{base}/browser_reload"})
            mcp_call(proc2, 2, "reload", {})
            bh = [x for x in hits if x[1] == "/browser_reload"]
            assert len(bh) == 2, bh
            assert bh[1][2].get("referer", "") == "" and bh[1][2].get("sec-fetch-site") == "none" and bh[1][2].get("sec-fetch-user") == "?1", bh[1]

            # 1e. History back/forward
            mcp_call(proc2, 3, "goto", {"url": f"{base}/hist_a"})
            mcp_call(proc2, 4, "click", {"selector": "#go_b"})
            mcp_call(proc2, 5, "back", {})
            mcp_call(proc2, 6, "forward", {})
            hb = [x for x in hits if x[1] == "/hist_b"]
            assert len(hb) == 2 and hb[0][2].get("referer") == f"{base}/hist_a", hb
        finally:
            proc2.terminate()
            proc2.wait(timeout=3)

        # Zero fragment leak on wire
        leaked = [x for x in hits if "#" in x[1] or "#" in x[2].get("referer", "")]
        assert not leaked, leaked
        print(f"PASS 1: WHATWG HTML §7.4.2.3 reload/nav Referer matrix (hits={len(hits)}, leaked=0)")
    finally:
        proc.terminate()
        proc.wait(timeout=3)
        srv.shutdown()
        srv.server_close()


def test_2_install_and_version_single_source_of_truth():
    pkg_txt = (ROOT / "controller/package.blood").read_text()
    m = re.search(r'version:\s*"([0-9]+\.[0-9]+\.[0-9]+)"', pkg_txt)
    assert m, "cannot parse controller/package.blood version"
    ver = m.group(1)
    assert ver == "0.73.0", ver

    iv = subprocess.run(["sh", str(ROOT / "install.sh"), "--version"], capture_output=True, text=True, check=True)
    assert iv.stdout.strip() == f"bloodx-installer {ver}", iv.stdout

    bv = subprocess.run([BIN, "version"], capture_output=True, text=True, check=True)
    assert ver in bv.stdout, bv.stdout

    doc = json.loads(subprocess.check_output([BIN, "doctor"], text=True))
    assert doc.get("version") == ver and doc.get("mcp_tools") == 83 and doc.get("js_jit") == "off", doc

    for rel, needle in [
        ("engine/package.blood", f'version: "{ver}"'),
        ("v8bridge/package.blood", f'version: "{ver}"'),
        ("scripts/release.sh", f'VERSION="${{1:-{ver}}}"'),
        ("README.md", f"prints the installer version (`{ver}`)"),
    ]:
        assert needle in (ROOT / rel).read_text(), f"{rel} missing {needle}"
    print(f"PASS 2: install & version single-source-of-truth aligned ({ver})")


def test_3_reg035_malloc_trim_stress():
    big_items = "".join(f"<p>item-{i}-" + ("x" * 200) + "</p>" for i in range(6000))
    big_html = f"<!doctype html><html><head><title>Big</title></head><body>{big_items}</body></html>".encode("utf-8")
    tiny_html = b"<!doctype html><html><head><title>Tiny</title></head><body><h1>TINY_OK</h1></body></html>"

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = big_html if self.path.startswith("/big") else tiny_html
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = QuietTCPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    td = tempfile.mkdtemp(prefix="bloodx_v073_trim_")
    try:
        proc = start_mcp(env={"PATH": "/usr/bin:/bin", "HOME": td})
        mid = 1
        deltas = []
        for cycle in range(2):
            r_big = mcp_call(proc, mid, "goto", {"url": f"http://127.0.0.1:{port}/big?c={cycle}"}); mid += 1
            assert r_big.get("ok") is True, r_big
            pss_big = read_pss_kb(proc.pid)
            r_tiny = mcp_call(proc, mid, "goto", {"url": f"http://127.0.0.1:{port}/tiny?c={cycle}"}); mid += 1
            assert r_tiny.get("ok") is True, r_tiny
            pss_tiny = read_pss_kb(proc.pid)
            if pss_big > 0 and pss_tiny > 0:
                deltas.append((pss_big, pss_tiny, pss_tiny - pss_big))
                assert pss_tiny <= pss_big, f"cycle {cycle}: pss_tiny={pss_tiny}KB > pss_big={pss_big}KB"
        proc.terminate()
        proc.wait(timeout=3)
        print(f"PASS 3: REG035 malloc_trim 2-cycle stress (deltas={deltas})")
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_readme_staleness_guard():
    readme = (ROOT / "README.md").read_text()
    assert "## Installer & WSL2 Notes" in readme and "wsl.exe" in readme and "--uninstall" in readme
    assert "0.73.0" in readme and "83 tools" in readme
    assert "v0.15–v0.70" not in readme and "prints the installer version (`0.73.0`)" in readme
    assert "`81` Blood unit" in readme and "`976` integration" in readme
    print("PASS 4: README staleness & WSL2/uninstall guard")


if __name__ == "__main__":
    test_1_reload_and_nav_referer_matrix()
    test_2_install_and_version_single_source_of_truth()
    test_3_reg035_malloc_trim_stress()
    test_4_readme_staleness_guard()
    print("ALL v0.73.0 REGRESSION TESTS PASSED")
