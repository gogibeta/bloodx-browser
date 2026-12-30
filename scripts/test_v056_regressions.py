#!/usr/bin/env python3
"""BloodX v0.56.0 proven-cause regression suite (zero BLOODX_* env vars).

Verifies v0.56.0 generic fixes end-to-end against ./bin/bloodx:
  1. HTML5 §4.10.5.3 setAttribute("value", ...) updates hydrated hidden inputs (sei/ei/sca_esv)
     and non-dirty inputs while preserving user-dirty fill/type values.
  2. RFC 6265 §5.2.2 document.cookie deletion via negative Max-Age (-1) & past Expires (<2026),
     plus cookie ingestion from fill/type input listeners into native cookie jar.
  3. Honest Akamai /splashui/challenge fast-fail in default Auto mode without CDP fallback.
  4. Bounded SSR-rich (>=1500 chars) script/drain tail + version 0.56.0 doctor check.
"""
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin", "bloodx")


class V056Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/form_hidden":
            html = (
                "<!doctype html><html><head><title>FormHidden</title></head><body>"
                "<form id='f' action='/submit' method='GET'>"
                "<input id='q' name='q' type='text' value='init'>"
                "<input id='sei' name='sei' type='hidden' value='stale_sei'>"
                "<input id='ei' name='ei' type='hidden' value=''>"
                "<button id='go' type='submit' name='btnK' value='Go'>Go</button>"
                "</form>"
                "<script>"
                "document.getElementById('q').addEventListener('input', function(){"
                "  document.cookie = 'typed_sig=ok123; path=/';"
                "  document.getElementById('sei').setAttribute('value', 'fresh_sei_99');"
                "  document.getElementById('ei').setAttribute('value', 'fresh_ei_77');"
                "});"
                "</script></body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif parsed.path == "/submit":
            ck = self.headers.get("Cookie", "")
            body = f"<!doctype html><html><head><title>Submitted</title></head><body><p>QS={parsed.query}</p><p>CK={ck}</p></body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/cookie_del":
            html = (
                "<!doctype html><html><head><title>CookieDel</title></head><body>"
                "<div id='out'></div>"
                "<script>"
                "document.cookie = 'a=1; path=/';"
                "document.cookie = 'b=2; path=/';"
                "document.cookie = 'c=3; path=/';"
                "document.cookie = 'a=; max-age=-1; path=/';"
                "document.cookie = 'b=; expires=Wed, 01 Jan 2020 00:00:00 GMT; path=/';"
                "document.getElementById('out').textContent = 'COOKIES=' + document.cookie;"
                "</script></body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif parsed.path == "/splashui/challenge":
            html = (
                "<!doctype html><html><head><title>Pardon Our Interruption</title></head><body>"
                "<p>Checking your browser before you access this site.</p>"
                "<script>while(true){}</script>"
                "</body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif parsed.path == "/ssr_slow":
            filler = ("Rich server-side content paragraph for testing SSR fast bounds. " * 40)
            html = (
                f"<!doctype html><html><head><title>SSRSlow</title></head><body><main>{filler}</main>"
                "<script>fetch('/slow_bg');</script></body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif parsed.path == "/slow_bg":
            time.sleep(0.35)
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


class McpClient:
    def __init__(self, home_dir):
        env = {"PATH": "/usr/bin:/bin", "HOME": home_dir}
        self.p = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        self.seq = 0
        self._rpc("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "v056", "version": "1"}})

    def _rpc(self, method, params):
        self.seq += 1
        req = json.dumps({"jsonrpc": "2.0", "id": self.seq, "method": method, "params": params}) + "\n"
        self.p.stdin.write(req)
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        return json.loads(line)

    def call(self, name, arguments=None):
        r = self._rpc("tools/call", {"name": name, "arguments": arguments or {}})
        txt = r["result"]["content"][0]["text"]
        try:
            return json.loads(txt)
        except Exception:
            return txt

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=5)
        except Exception:
            self.p.kill()


def main():
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), V056Handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    home = tempfile.mkdtemp(prefix="bx_v056_")
    cli = McpClient(home)
    try:
        # 1. Hidden input setAttribute('value') reflection + fill cookie ingestion
        g = cli.call("goto", {"url": f"{base}/form_hidden"})
        assert g.get("ok") is True, g
        fl = cli.call("fill", {"selector": "#q", "value": "rust lang"})
        assert fl.get("ok") is True, fl
        pk = cli.call("press_key", {"key": "Enter", "selector": "#q"})
        assert pk.get("ok") is True and pk.get("navigated") is True, pk
        txt = cli.call("text")
        assert "sei=fresh_sei_99" in txt and "ei=fresh_ei_77" in txt, f"stale hidden inputs: {txt}"
        assert "q=rust+lang" in txt, f"user dirty value lost: {txt}"
        assert "typed_sig=ok123" in txt, f"fill cookie not ingested: {txt}"
        print("PASS 1: HTML5 hidden setAttribute('value') reflection + fill cookie ingestion")

        # 2. RFC 6265 document.cookie deletion via max-age=-1 and past expires
        g2 = cli.call("goto", {"url": f"{base}/cookie_del"})
        assert g2.get("ok") is True, g2
        t2 = cli.call("text")
        assert "c=3" in t2 and "a=1" not in t2 and "b=2" not in t2, f"cookie deletion failed: {t2}"
        print("PASS 2: RFC 6265 document.cookie negative max-age & past expires deletion")

        # 3. Honest Akamai fast-fail in default Auto mode when no CDP fallback configured
        t0 = time.monotonic()
        eb = cli.call("goto", {"url": f"{base}/splashui/challenge?ru=1"})
        dt_ms = (time.monotonic() - t0) * 1000
        assert eb.get("ok") is True and eb.get("challenge", {}).get("kind") == "Akamai", eb
        assert dt_ms < 1500, f"Akamai wall did not fast-fail in Auto mode without fallback: {dt_ms:.1f}ms"
        print(f"PASS 3: Akamai /splashui/challenge honest fast-fail in Auto mode without fallback ({dt_ms:.1f}ms)")

        # 4. Bounded SSR-rich tail + version 0.56.0 doctor
        t0 = time.monotonic()
        sr = cli.call("goto", {"url": f"{base}/ssr_slow"})
        sr_ms = (time.monotonic() - t0) * 1000
        assert sr.get("ok") is True and sr.get("text_len", 0) >= 1500 and sr_ms < 2200, (sr, sr_ms)
        doc = subprocess.run([BIN, "doctor"], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "HOME": home}, timeout=10)
        d = json.loads(doc.stdout)
        assert d.get("ok") is True and d.get("version") == "0.56.0", d
        print(f"PASS 4: Bounded SSR-rich tail ({sr_ms:.1f}ms) + doctor version 0.56.0")

        print("=== v0.56.0 Regressions: 4/4 PASS, 0 FAIL ===")
    finally:
        cli.close()
        httpd.shutdown()
        httpd.server_close()
        shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    main()
