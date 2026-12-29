#!/usr/bin/env python3
"""BloodX v0.55.0 regression suite: unlimited logical tabs + configurable auto-freeze (count & idle-time)."""
import http.server, json, os, socketserver, subprocess, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin", "bloodx")


class MultiPageHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.lstrip("/") or "p0"
        body = (
            f"<!doctype html><html><head><title>Page {path}</title></head>"
            f"<body><h1>Heading {path}</h1><p>UniqueMarker-{path}-OK</p>"
            f"<input id='note' name='note' value='init-{path}'/></body></html>"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class McpClient:
    def __init__(self, extra_args=None, extra_env=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("BLOODX_") and not k.startswith("MOLIPANDA_")}
        if extra_env:
            env.update(extra_env)
        cmd = [BIN, "mcp"] + (extra_args or [])
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        self.rid = 0
        self.req("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "v054", "version": "1"}})

    def req(self, method, params=None):
        self.rid += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.rid, "method": method, "params": params or {}}) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        return json.loads(line)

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
    srv = socketserver.TCPServer(("127.0.0.1", 0), MultiPageHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"

    # 1. Version + default policy via doctor (zero env)
    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("BLOODX_") and not k.startswith("MOLIPANDA_")}
    doc = json.loads(subprocess.check_output([BIN, "doctor"], env=clean_env, text=True))
    assert doc["version"] == "0.55.0", doc
    assert doc["mcp_tools"] == 83, doc
    assert doc["auto_freeze"] is True and doc["auto_freeze_after_tabs"] == 6 and doc["auto_freeze_after_minutes"] == 20, doc
    print("PASS 1: doctor defaults (0.55.0, 83 tools, auto_freeze=true, after_tabs=6, after_minutes=20)")

    # 2. Precedence: config < env < CLI flags
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        json.dump({"auto_freeze": False, "auto_freeze_after_tabs": 9, "auto_freeze_after_minutes": 15}, tf)
        cfg_path = tf.name
    try:
        d_cfg = json.loads(subprocess.check_output([BIN, "doctor", "--config", cfg_path], env=clean_env, text=True))
        assert d_cfg["auto_freeze"] is False and d_cfg["auto_freeze_after_tabs"] == 9 and d_cfg["auto_freeze_after_minutes"] == 15, d_cfg
        env_ov = dict(clean_env, BLOODX_AUTO_FREEZE="true", BLOODX_AUTO_FREEZE_AFTER_TABS="4", BLOODX_AUTO_FREEZE_AFTER_MINUTES="10")
        d_env = json.loads(subprocess.check_output([BIN, "doctor", "--config", cfg_path], env=env_ov, text=True))
        assert d_env["auto_freeze"] is True and d_env["auto_freeze_after_tabs"] == 4 and d_env["auto_freeze_after_minutes"] == 10, d_env
        d_cli = json.loads(subprocess.check_output(
            [BIN, "doctor", "--config", cfg_path, "--no-auto-freeze", "--auto-freeze-after-tabs", "3", "--auto-freeze-after-minutes", "0"],
            env=env_ov, text=True))
        assert d_cli["auto_freeze"] is False and d_cli["auto_freeze_after_tabs"] == 3 and d_cli["auto_freeze_after_minutes"] == 0 and d_cli["auto_freeze_after_ms"] == 0, d_cli
    finally:
        os.unlink(cfg_path)
    print("PASS 2: config < env < CLI precedence verified (including 0 = idle disabled)")

    # 3. 100 unlimited logical tabs (no eviction) + count threshold + switch first/middle/last
    cli = McpClient()
    try:
        for i in range(1, 101):
            r = cli.call("new_tab", {"url": f"{base}/t{i}"})
            assert r.get("ok") is True and r["tab_id"] == i, r
        tabs = cli.call("tabs")
        assert len(tabs) == 100, f"expected 100 tabs got {len(tabs)}"
        res_cnt = sum(1 for x in tabs if x["resident"] and not x["frozen"])
        frz_cnt = sum(1 for x in tabs if x["frozen"])
        assert res_cnt <= 6 and frz_cnt >= 94, (res_cnt, frz_cnt)
        for tid in (1, 50, 100):
            sw = cli.call("switch_tab", {"tab_id": tid})
            assert sw["ok"] is True and f"UniqueMarker-t{tid}-OK" in sw["text"], (tid, sw)
            assert sw["title"] == f"Page t{tid}", sw
    finally:
        cli.close()
    print("PASS 3: 100/100 unlimited logical tabs retained, resident bounded <=6, switch 1/50/100 exact")

    # 4. Count threshold=3 + pin_tab exemption + unpin_tab + manual freeze/unfreeze + auto_freeze=false
    cli = McpClient()
    try:
        pol = cli.call("set_tab_freeze_policy", {"auto_freeze": True, "auto_freeze_after_tabs": 3, "auto_freeze_after_minutes": 0})
        assert pol["ok"] and pol["auto_freeze_after_tabs"] == 3 and pol["auto_freeze_after_ms"] == 0, pol
        for i in range(1, 4):
            cli.call("new_tab", {"url": f"{base}/c{i}"})
        p1 = cli.call("pin_tab", {"tab_id": 1})
        assert p1["ok"] and p1["pinned"] is True, p1
        # Open tab 4 & 5: tab 1 is pinned -> must stay resident; tab 2 & 3 must freeze
        cli.call("new_tab", {"url": f"{base}/c4"})
        cli.call("new_tab", {"url": f"{base}/c5"})
        tabs = {x["id"]: x for x in cli.call("tabs")}
        assert tabs[1]["pinned"] is True and tabs[1]["resident"] is True and tabs[1]["frozen"] is False, tabs[1]
        assert tabs[2]["frozen"] is True and tabs[2]["resident"] is False, tabs[2]
        assert tabs[3]["frozen"] is True and tabs[3]["resident"] is False, tabs[3]
        # Manual freeze on pinned tab 1 works, then switch_tab unfreezes/reloads
        mf = cli.call("freeze_tab", {"tab_id": 1})
        assert mf["ok"] and mf["frozen"] is True and mf["resident"] is False, mf
        sw1 = cli.call("switch_tab", {"tab_id": 1})
        assert sw1["ok"] and sw1["reloaded"] is True and "UniqueMarker-c1-OK" in sw1["text"], sw1
        # Unpin tab 1 and open more tabs -> tab 1 now eligible to freeze
        up1 = cli.call("unpin_tab", {"tab_id": 1})
        assert up1["ok"] and up1["pinned"] is False, up1
        for i in range(6, 9):
            cli.call("new_tab", {"url": f"{base}/c{i}"})
        tabs2 = {x["id"]: x for x in cli.call("tabs")}
        assert tabs2[1]["frozen"] is True, tabs2[1]
        # Disable auto_freeze -> resident grows beyond cap, none newly auto-frozen
        cli.call("set_tab_freeze_policy", {"auto_freeze": False, "auto_freeze_after_tabs": 3, "auto_freeze_after_minutes": 0})
        for i in range(9, 14):
            cli.call("new_tab", {"url": f"{base}/c{i}"})
        tabs3 = cli.call("tabs")
        res3 = sum(1 for x in tabs3 if x["resident"] and not x["frozen"])
        assert res3 >= 7, f"expected resident > 3 when auto_freeze=false, got {res3}"
    finally:
        cli.close()
    print("PASS 4: count threshold=3, pin exemption, manual freeze/unfreeze, unpin, auto_freeze=false")

    # 5. Idle-time threshold (short test override = 1s) + pin/active exemption + switch unfreezes
    cli = McpClient()
    try:
        # High count threshold so ONLY idle-time rule can trigger
        pol = cli.call("set_tab_freeze_policy", {"auto_freeze": True, "auto_freeze_after_tabs": 20, "auto_freeze_after_seconds": 1})
        assert pol["ok"] and pol["auto_freeze_after_ms"] == 1000, pol
        cli.call("new_tab", {"url": f"{base}/idle1"})
        cli.call("new_tab", {"url": f"{base}/idle2"})
        cli.call("new_tab", {"url": f"{base}/idle3"})
        # Pin tab 1; tab 2 is unpinned non-active; tab 3 is active
        cli.call("pin_tab", {"tab_id": 1})
        time.sleep(1.25)
        tabs_idle = {x["id"]: x for x in cli.call("tabs")}
        assert tabs_idle[1]["pinned"] is True and tabs_idle[1]["frozen"] is False and tabs_idle[1]["resident"] is True, tabs_idle[1]
        assert tabs_idle[2]["frozen"] is True and tabs_idle[2]["resident"] is False, tabs_idle[2]
        assert tabs_idle[3]["active"] is True and tabs_idle[3]["frozen"] is False and tabs_idle[3]["resident"] is True, tabs_idle[3]
        # Switch to idle-frozen tab 2 -> unfreezes & reloads correct text
        sw2 = cli.call("switch_tab", {"tab_id": 2})
        assert sw2["ok"] and sw2["reloaded"] is True and "UniqueMarker-idle2-OK" in sw2["text"], sw2
    finally:
        cli.close()
    print("PASS 5: idle-time auto-freeze (1s override), pinned/active exempt, switch unfreezes exact text")

    srv.shutdown()
    print("=== v0.55.0 Regressions: 5/5 PASS, 0 FAIL ===")


if __name__ == "__main__":
    main()
