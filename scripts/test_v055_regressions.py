#!/usr/bin/env python3
"""BloodX v0.56.0 regression suite: HTML5 form/Enter parity, eBay Akamai honest fast-fail, O(1) hot-path."""
import http.server, json, os, socketserver, subprocess, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin", "bloodx")


class V055Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/form":
            body = (
                "<!doctype html><html><head><title>Search Form</title></head><body>"
                "<form id='sf' action='/search' method='GET'>"
                "<input type='hidden' name='source' value='hp'/>"
                "<textarea id='q' name='q'></textarea>"
                "<input id='btnK' type='submit' name='btnK' value='Google Search'/>"
                "</form>"
                "<script>"
                "document.getElementById('sf').addEventListener('submit', function(e) {"
                "  var h = document.createElement('input');"
                "  h.setAttribute('type', 'hidden');"
                "  h.setAttribute('name', 'sei');"
                "  h.setAttribute('value', 'tok_dynamic_99');"
                "  this.appendChild(h);"
                "  var hs = document.createElement('input');"
                "  hs.setAttribute('type', 'hidden');"
                "  hs.setAttribute('name', 'sub_id');"
                "  hs.setAttribute('value', e.submitter ? e.submitter.id : 'none');"
                "  this.appendChild(hs);"
                "});"
                "</script></body></html>"
            ).encode()
        elif self.path.startswith("/search"):
            body = (
                f"<!doctype html><html><head><title>SERP</title></head>"
                f"<body><h1>Results</h1><p>PATH={self.path}</p>"
                f"<p>REF={self.headers.get('Referer', '')}</p>"
                f"<p>SFU={self.headers.get('Sec-Fetch-User', '')}</p>"
                f"<p>SFS={self.headers.get('Sec-Fetch-Site', '')}</p></body></html>"
            ).encode()
        elif self.path.startswith("/splashui/challenge"):
            body = (
                "<!doctype html><html><head><title>Security Measure</title></head>"
                "<body><p>Checking your browser before you access eBay. Reference #18.deadbeef</p>"
                "<script>while(true){}</script></body></html>"
            ).encode()
        else:
            body = b"<html><body>ok</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class McpClient:
    def __init__(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("BLOODX_") and not k.startswith("MOLIPANDA_")}
        self.proc = subprocess.Popen([BIN, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        self.rid = 0
        self.req("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "v055", "version": "1"}})

    def req(self, method, params=None):
        self.rid += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.rid, "method": method, "params": params or {}}) + "\n")
        self.proc.stdin.flush()
        return json.loads(self.proc.stdout.readline())

    def call(self, name, args=None):
        r = self.req("tools/call", {"name": name, "arguments": args or {}})
        txt = r["result"]["content"][0]["text"]
        try:
            return json.loads(txt)
        except Exception:
            return txt

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=3)
        except Exception:
            self.proc.kill()


def main():
    srv = socketserver.TCPServer(("127.0.0.1", 0), V055Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    # 1. Version 0.56.0 + doctor defaults
    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("BLOODX_") and not k.startswith("MOLIPANDA_")}
    doc = json.loads(subprocess.check_output([BIN, "doctor"], env=clean_env, text=True))
    assert doc["version"] == "0.66.0" and doc["mcp_tools"] == 83, doc
    assert doc["auto_freeze"] is True and doc["auto_freeze_after_tabs"] == 6 and doc["auto_freeze_after_minutes"] == 20, doc
    print("PASS 1: doctor defaults (0.56.0, 83 tools, freeze policy preserved)")

    # 2. Form click submit: setAttribute('value') hidden input + '+' space encoding + SubmitEvent.submitter + Sec-Fetch-User
    cli = McpClient()
    try:
        cli.call("goto", {"url": f"{base}/form"})
        cli.call("fill", {"selector": "#q", "value": "rust programming"})
        res = cli.call("click", {"selector": "#btnK"})
        assert res["ok"] and res["navigated"] is True, res
        txt = cli.call("text")
        assert "q=rust+programming" in txt, txt
        assert "sei=tok_dynamic_99" in txt, txt
        assert "sub_id=btnK" in txt, txt
        assert "btnK=Google+Search" in txt, txt
        assert "SFU=?1" in txt and "SFS=same-origin" in txt and f"REF={base}/form" in txt, txt
        print("PASS 2: form click HTML5 parity (+ encoding, setAttribute hidden value, submitter, headers)")

        # 3. Form press_key('Enter') parity: default submitter + setAttribute hidden input + '+' encoding
        cli.call("goto", {"url": f"{base}/form"})
        cli.call("fill", {"selector": "#q", "value": "blood lang"})
        res2 = cli.call("press_key", {"key": "Enter", "selector": "#q"})
        assert res2["ok"] and res2["navigated"] is True, res2
        txt2 = cli.call("text")
        assert "q=blood+lang" in txt2 and "sei=tok_dynamic_99" in txt2 and "sub_id=btnK" in txt2, txt2
        print("PASS 3: press_key('Enter') HTML5 implicit submit parity")

        # 4. eBay /splashui/challenge honest Akamai fast-fail (skips V8 infinite-loop script in NativeOnly)
        t0 = time.monotonic()
        eb = cli.call("goto", {"url": f"{base}/splashui/challenge?ru=1"})
        dt_ms = (time.monotonic() - t0) * 1000
        assert eb["ok"] is True and eb["challenge"]["kind"] == "Akamai", eb
        assert dt_ms < 500, f"expected fast-fail <500ms, took {dt_ms:.1f}ms"
        print(f"PASS 4: /splashui/challenge honest Akamai fast-fail ({dt_ms:.1f}ms, skipped V8 wall)")
    finally:
        cli.close()

    srv.shutdown()
    print("=== v0.56.0 Regressions: 4/4 PASS, 0 FAIL ===")


if __name__ == "__main__":
    main()
