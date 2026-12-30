#!/usr/bin/env python3
"""BloodX v0.56.0 MCP 83/83 Full Tool Verification Suite (stdio + HTTP multi-session).
Enumerates tools/list over BOTH stdio and HTTP, invokes every one of the 78 tools
against a live local page/session, and writes raw request/response excerpts to
evidence_v0140/after/mcp_78.log (or BLOODX_MCP_LOG).
"""
import http.server, json, os, socket, subprocess, sys, tempfile, threading, time, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(REPO, "bin", "bloodx")
LOG_PATH = os.environ.get("BLOODX_MCP_LOG", os.path.join(REPO, "evidence_v0140", "after", "mcp_78.log"))

TEST_HTML = """<!doctype html>
<html><head><title>BloodX MCP78 Test Page</title></head>
<body>
<h1>MCP 78 Verification</h1>
<h2>Interactive Controls</h2>
<p id="intro">Hello from BloodX native v8-blood engine.</p>
<a id="lnk" href="/page2">Go to Page 2</a>
<img src="/logo.png" alt="BloodX Logo">
<form id="f1" action="/submit" method="GET">
  <label for="user">Username</label>
  <input id="user" name="user" type="text" placeholder="Enter user" required>
  <label for="pw">Password</label>
  <input id="pw" name="pw" type="password" required>
  <label for="plan">Plan</label>
  <select id="plan" name="plan"><option value="free">Free</option><option value="pro">Pro</option></select>
  <input id="agree" name="agree" type="checkbox">
  <input id="up" name="up" type="file">
  <button id="sub" type="submit">Submit Form</button>
</form>
<table><tr><th>ColA</th><th>ColB</th></tr><tr><td>Val1</td><td>Val2</td></tr></table>
<script>console.log("mcp78-ready"); document.title = "BloodX MCP78 Test Page";</script>
</body></html>"""

PAGE2_HTML = "<!doctype html><html><head><title>Page 2</title></head><body><h1>Page 2</h1><p>Navigated ok</p></body></html>"

class LocalHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def do_GET(self):
        if self.path.startswith("/page2") or self.path.startswith("/submit"):
            body = PAGE2_HTML.encode()
            ctype = "text/html; charset=utf-8"
        elif self.path == "/logo.png":
            body = b"\x89PNG\r\n\x1a\n"
            ctype = "image/png"
        else:
            body = TEST_HTML.encode()
            ctype = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Set-Cookie", "bx_test=1; Path=/")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

def start_local_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}"

class StdioMcp:
    def __init__(self):
        env = dict(os.environ)
        env["BLOODX_MODE"] = "native"
        self.p = subprocess.Popen([BIN, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True, bufsize=1)
        self.seq = 0
        self.rpc("initialize", {})

    def rpc(self, method, params=None):
        self.seq += 1
        req = {"jsonrpc": "2.0", "id": self.seq, "method": method, "params": params or {}}
        self.p.stdin.write(json.dumps(req) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("MCP stdio EOF")
        return json.loads(line)

    def call(self, name, args=None):
        t0 = time.perf_counter()
        resp = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        ms = (time.perf_counter() - t0) * 1000.0
        txt = ""
        if "result" in resp and "content" in resp["result"] and resp["result"]["content"]:
            txt = resp["result"]["content"][0].get("text", "")
        return resp, txt, ms

    def close(self):
        try: self.p.terminate(); self.p.wait(timeout=3)
        except Exception: pass

def main():
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    srv, base = start_local_server()
    tmp_cookie = tempfile.NamedTemporaryFile(suffix=".json", delete=False).name
    tmp_upload = tempfile.NamedTemporaryFile(suffix=".txt", delete=False)
    tmp_upload.write(b"hello upload"); tmp_upload.close()

    # 1. Enumerate tools/list over stdio
    cli = StdioMcp()
    stdio_list_resp = cli.rpc("tools/list", {})
    stdio_tools = [t["name"] for t in stdio_list_resp["result"]["tools"]]

    # 2. Enumerate tools/list over HTTP multi-session (./bin/bloodx serve)
    http_port = 19478
    env = dict(os.environ); env["BLOODX_MODE"] = "native"
    http_proc = subprocess.Popen([BIN, "serve", "--port", str(http_port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    http_tools = []
    http_session_ok = False
    for _ in range(30):
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{http_port}/mcp",
                data=json.dumps({"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}).encode(),
                headers={"Content-Type":"application/json"}
            )
            with urllib.request.urlopen(req, timeout=2) as r:
                body = json.loads(r.read().decode())
                http_tools = [t["name"] for t in body["result"]["tools"]]
                http_session_ok = len(http_tools) == len(stdio_tools)
                break
        except Exception:
            time.sleep(0.15)
    # Also test a second HTTP session via /mcp?session=s2
    http_multi_ok = False
    try:
        req2 = urllib.request.Request(
            f"http://127.0.0.1:{http_port}/mcp?session=s2",
            data=json.dumps({"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"session_list","arguments":{}}}).encode(),
            headers={"Content-Type":"application/json"}
        )
        with urllib.request.urlopen(req2, timeout=3) as r:
            body2 = json.loads(r.read().decode())
            http_multi_ok = "result" in body2
    except Exception:
        pass
    try: http_proc.terminate(); http_proc.wait(timeout=3)
    except Exception: pass

    # 3. Invoke ALL 78 tools against live local page/session
    page_url = f"{base}/"
    page2_url = f"{base}/page2"
    tool_args = {
        "goto": {"url": page_url},
        "smart_goto": {"url": page2_url},
        "back": {},
        "forward": {},
        "reload": {},
        "text": {},
        "markdown": {},
        "html": {},
        "snapshot": {"max_chars": 8000},
        "tree": {"max_chars": 8000},
        "diff": {"max_chars": 8000},
        "screenshot": {},
        "links": {"limit": 10},
        "images": {},
        "headings": {},
        "forms": {},
        "table_rows": {},
        "find": {"query": "BloodX"},
        "extract": {},
        "fast_page_data": {},
        "captcha_status": {},
        "detect_challenge": {},
        "health": {},
        "engine_status": {},
        "setup_verify": {},
        "evaluate": {"expression": "1 + 2 + 3"},
        "eval": {"script": "document.title"},
        "init_script": {"script": "window.__bx_init_ran = true;"},
        "fill": {"selector": "e2", "value": "alice"},
        "type": {"selector": "e3", "text": "SecretPass!"},
        "select": {"selector": "e4", "value": "pro"},
        "check": {"selector": "e5"},
        "upload": {"selector": "#up", "path": tmp_upload.name},
        "press_key": {"key": "Tab"},
        "scroll": {"delta_y": 240},
        "mouse_wheel": {"delta_y": 120},
        "drag": {"x0": 10, "y0": 10, "x1": 100, "y1": 100},
        "click": {"selector": "e1"},
        "wait": {"selector": "body", "ms": 50},
        "viewport": {"width": 1280, "height": 720},
        "tabs": {},
        "list_tabs": {},
        "new_tab": {"url": page_url},
        "switch_tab": {"tab_id": 1},
        "close_tab": {"tab_id": 2},
        "set_tab_freeze_policy": {"auto_freeze": True, "auto_freeze_after_tabs": 6, "auto_freeze_after_minutes": 20},
        "freeze_tab": {"tab_id": 1},
        "unfreeze_tab": {"tab_id": 1},
        "pin_tab": {"tab_id": 1},
        "unpin_tab": {"tab_id": 1},
        "switch_engine": {"mode": "native"},
        "cookies": {},
        "get_cookies": {},
        "import_cookies": {"name": "manual_ck", "value": "v1", "domain": "127.0.0.1"},
        "set_cookie": {"name": "manual_ck2", "value": "v2", "domain": "127.0.0.1"},
        "save_cookies": {"path": tmp_cookie},
        "load_cookies": {"path": tmp_cookie},
        "export_storage_state": {},
        "import_local_storage": {"key": "k1", "value": "v1"},
        "clear_cookies": {},
        "network_log": {"limit": 10},
        "network_responses": {"pattern": "*127.0.0.1*"},
        "network_body": {"request_id": "nat-1"},
        "console_logs": {},
        "clear_devtools": {},
        "performance_metrics": {},
        "scrape": {"url": page_url, "formats": {"markdown": True, "html": True}},
        "scrape_batch": {"urls": [page_url], "formats": {"markdown": True}},
        "scrape_markdown": {"url": page_url},
        "scrape_html": {"url": page_url},
        "scrape_screenshot": {"url": page_url},
        "scrape_images": {"url": page_url},
        "scrape_bytes": {"url": page_url},
        "scrape_json": {"url": page_url, "jsonParams": {"schema": {"title": "string"}}},
        "scrape_parse": {"url": page_url, "parseParams": {"rules": {"h1": "h1"}}},
        "scrape_network": {"url": page_url, "networkParams": {"urls": ["*"]}},
        "scrape_structured": {"url": page_url},
        "run_script": {"steps": [{"tool": "goto", "args": {"url": page_url}}, {"tool": "snapshot", "args": {}}]},
        "wait_for_challenge_clear": {"timeout_ms": 100},
        "agent_task": {"task": "read page title", "url": page_url, "max_steps": 1},
        "decide": {"goal": "click submit button"},
        "headed_info": {},
        "session_list": {},
    }

    # Ensure we navigate to page_url first before interactive tools
    ordered = ["goto", "smart_goto", "back", "forward", "reload"]
    # Reset back to page_url so e1..e6 exist for interactive tests
    rest = [t for t in stdio_tools if t not in ordered]

    results = []
    passed = 0
    failed = 0

    created_tab_id = 1
    def run_one(name):
        nonlocal passed, failed, created_tab_id
        if name in ("click", "type", "fill", "select", "check", "upload"):
            cli.call("goto", {"url": page_url})
            cli.call("snapshot", {"max_chars": 8000})
        args = dict(tool_args.get(name, {}))
        if name == "switch_tab":
            _, nt_txt, _ = cli.call("new_tab", {"url": page_url})
            try: args["tab_id"] = json.loads(nt_txt).get("tab_id", created_tab_id)
            except Exception: args["tab_id"] = created_tab_id
        elif name == "close_tab":
            args["tab_id"] = created_tab_id
        elif name in ("freeze_tab", "unfreeze_tab", "pin_tab", "unpin_tab"):
            args["tab_id"] = 1
        resp, txt, ms = cli.call(name, args)
        is_err = False
        err_reason = ""
        if "error" in resp:
            is_err = True
            err_reason = str(resp["error"])
        else:
            try:
                j = json.loads(txt)
                if isinstance(j, dict) and j.get("ok") is False:
                    is_err = True
                    err_reason = f"{j.get('error')}: {j.get('detail', '')}"
            except Exception:
                if not txt:
                    is_err = True
                    err_reason = "empty response"
        if is_err:
            failed += 1
        else:
            passed += 1
        if name == "new_tab" and not is_err:
            try:
                created_tab_id = json.loads(txt).get("tab_id", created_tab_id)
            except Exception:
                pass
        results.append({
            "tool": name,
            "ok": not is_err,
            "ms": round(ms, 2),
            "args": args,
            "excerpt": txt[:220].replace("\n", " "),
            "error": err_reason,
        })

    for name in ordered + rest:
        if name in stdio_tools:
            run_one(name)

    cli.close()
    srv.shutdown()
    try: os.unlink(tmp_cookie)
    except Exception: pass
    try: os.unlink(tmp_upload.name)
    except Exception: pass

    with open(LOG_PATH, "w") as f:
        f.write(f"=== BloodX v0.56.0 MCP 83/83 Verification Log ===\n")
        f.write(f"stdio_tools_count={len(stdio_tools)} http_tools_count={len(http_tools)} http_match={http_session_ok} http_multisession={http_multi_ok}\n")
        f.write(f"invoked={len(results)} passed={passed} failed={failed}\n\n")
        for r in results:
            status = "PASS" if r["ok"] else "FAIL"
            f.write(f"[{status}] {r['tool']:26s} {r['ms']:7.2f}ms args={json.dumps(r['args'])} -> {r['excerpt']}")
            if r["error"]:
                f.write(f"  ERR={r['error']}")
            f.write("\n")

    print(f"MCP 83/83: stdio={len(stdio_tools)} http={len(http_tools)} multi_http={http_multi_ok} | PASS={passed}/{len(results)} FAIL={failed}")
    if failed > 0:
        for r in results:
            if not r["ok"]:
                print(f"  FAIL {r['tool']}: {r['error']} | {r['excerpt']}")
    sys.exit(0 if (failed == 0 and len(stdio_tools) == 83 and http_session_ok) else 1)

if __name__ == "__main__":
    main()
