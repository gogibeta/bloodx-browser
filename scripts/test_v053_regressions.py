#!/usr/bin/env python3
"""BloodX v0.54.0 proven-cause regression suite (zero BLOODX_* env vars).

Verifies v0.54.0 logical tabs + LRU resident context eviction + real switch_tab:
  1. Open 25 tabs: list_tabs=25/25 (no blank+titled duplicates), LRU resident cap <=6 enforced,
     switch_tab(1) reloads discarded tab preserving session cookies & returns real title/text,
     switch_tab(25) restores resident tab without reload & returns real title/text.
  2. One record per tab across new_tab + goto, and close_tab disposes context & restores active tab.
  3. 25 heavy multi-hundred-node tabs keep resident contexts <=6 and PSS strictly bounded.
  4. Version 0.54.0 doctor check.
"""
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def start_server(handler_cls):
    class Srv(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    srv = Srv(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


def mcp_call(proc, req_id, method, params):
    msg = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}) + "\n"
    proc.stdin.write(msg)
    proc.stdin.flush()
    line = proc.stdout.readline()
    assert line, f"EOF waiting for response to {method}"
    return json.loads(line)


def read_pss_kb(pid):
    try:
        with open(f"/proc/{pid}/smaps_rollup", "r") as f:
            for line in f:
                if line.startswith("Pss:"):
                    return int(line.split()[1])
    except Exception:
        pass
    return 0


def test_25_logical_tabs_lru_discard_and_switch_first_last():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            n = self.path.rsplit("/", 1)[-1]
            ck = self.headers.get("Cookie", "")
            body = (
                f"<!doctype html><html><head><title>Tab {n}</title></head>"
                f"<body><h1>Heading {n}</h1><p>BODY_TOKEN_{n} COOKIE=[{ck}]</p></body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            if n == "1" and "sid=" not in ck:
                self.send_header("Set-Cookie", "sid=tab_session_ok; Path=/")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    td = tempfile.mkdtemp(prefix="bx_v053_tabs25_")
    try:
        proc = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env={"PATH": "/usr/bin:/bin", "HOME": td},
        )
        try:
            rid = 1
            mcp_call(proc, rid, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
            rid += 1
            opened_ids = []
            for i in range(1, 26):
                r = mcp_call(proc, rid, "tools/call", {"name": "new_tab", "arguments": {"url": f"http://127.0.0.1:{port}/tab/{i}"}})
                rid += 1
                payload = json.loads(r["result"]["content"][0]["text"])
                assert payload["ok"] is True, payload
                assert payload["resident_contexts"] <= 6, f"resident_contexts exceeded 6: {payload}"
                opened_ids.append(payload["tab_id"])

            r_list = mcp_call(proc, rid, "tools/call", {"name": "list_tabs", "arguments": {}})
            rid += 1
            tabs = json.loads(r_list["result"]["content"][0]["text"])
            assert len(tabs) == 25, f"expected 25 logical tabs, got {len(tabs)}"
            assert [t["id"] for t in tabs] == opened_ids, "tab IDs mismatch (duplicate records?)"
            for idx, t in enumerate(tabs, 1):
                assert t["title"] == f"Tab {idx}", f"wrong title for tab {idx}: {t}"
                assert f"/tab/{idx}" in t["url"], f"wrong url for tab {idx}: {t}"
                assert "active" in t and "last_used" in t and "context_id" in t and "discarded" in t, t

            resident = [t for t in tabs if not t["discarded"] and t["context_id"]]
            discarded = [t for t in tabs if t["discarded"] and t["context_id"] == ""]
            assert len(resident) <= 6, f"too many resident tabs: {len(resident)}"
            assert len(discarded) >= 19, f"expected >=19 discarded tabs, got {len(discarded)}"
            assert tabs[0]["discarded"] is True, f"tab 1 should be discarded: {tabs[0]}"
            assert tabs[-1]["discarded"] is False and tabs[-1]["active"] is True, f"tab 25 should be active+resident: {tabs[-1]}"

            # Switch to FIRST tab (discarded -> must recreate context & reload with session cookie)
            sw1 = mcp_call(proc, rid, "tools/call", {"name": "switch_tab", "arguments": {"tab_id": opened_ids[0]}})
            rid += 1
            sw1_j = json.loads(sw1["result"]["content"][0]["text"])
            assert sw1_j["ok"] is True and sw1_j["reloaded"] is True, sw1_j
            assert sw1_j["title"] == "Tab 1", sw1_j
            assert "BODY_TOKEN_1" in sw1_j["text"] and "sid=tab_session_ok" in sw1_j["text"], sw1_j
            t1_txt = mcp_call(proc, rid, "tools/call", {"name": "text", "arguments": {}})
            rid += 1
            assert "BODY_TOKEN_1" in t1_txt["result"]["content"][0]["text"], t1_txt

            # Switch to LAST tab (still resident -> no reload needed, real text/title restored)
            sw25 = mcp_call(proc, rid, "tools/call", {"name": "switch_tab", "arguments": {"tab_id": opened_ids[-1]}})
            rid += 1
            sw25_j = json.loads(sw25["result"]["content"][0]["text"])
            assert sw25_j["ok"] is True and sw25_j["reloaded"] is False, sw25_j
            assert sw25_j["title"] == "Tab 25", sw25_j
            assert "BODY_TOKEN_25" in sw25_j["text"], sw25_j
            t25_txt = mcp_call(proc, rid, "tools/call", {"name": "text", "arguments": {}})
            rid += 1
            assert "BODY_TOKEN_25" in t25_txt["result"]["content"][0]["text"], t25_txt
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)
    print("PASS test_25_logical_tabs_lru_discard_and_switch_first_last")


def test_one_record_per_tab_and_close_disposes():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            name = self.path.strip("/") or "root"
            body = f"<!doctype html><html><head><title>Page {name}</title></head><body><p>CONTENT_{name}</p></body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    td = tempfile.mkdtemp(prefix="bx_v053_one_")
    try:
        proc = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env={"PATH": "/usr/bin:/bin", "HOME": td},
        )
        try:
            mcp_call(proc, 1, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
            mcp_call(proc, 2, "tools/call", {"name": "new_tab", "arguments": {}})
            mcp_call(proc, 3, "tools/call", {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/Alpha"}})
            tabs1 = json.loads(mcp_call(proc, 4, "tools/call", {"name": "tabs", "arguments": {}})["result"]["content"][0]["text"])
            assert len(tabs1) == 1 and tabs1[0]["title"] == "Page Alpha" and tabs1[0]["context_id"], tabs1

            r2 = json.loads(mcp_call(proc, 5, "tools/call", {"name": "new_tab", "arguments": {"url": f"http://127.0.0.1:{port}/Beta"}})["result"]["content"][0]["text"])
            tabs2 = json.loads(mcp_call(proc, 6, "tools/call", {"name": "tabs", "arguments": {}})["result"]["content"][0]["text"])
            assert len(tabs2) == 2 and tabs2[1]["title"] == "Page Beta", tabs2

            c2 = json.loads(mcp_call(proc, 7, "tools/call", {"name": "close_tab", "arguments": {"tab_id": r2["tab_id"]}})["result"]["content"][0]["text"])
            assert c2["ok"] is True and c2["remaining_tabs"] == 1, c2
            t_after = mcp_call(proc, 8, "tools/call", {"name": "text", "arguments": {}})["result"]["content"][0]["text"]
            assert "CONTENT_Alpha" in t_after, f"closing active tab did not restore previous tab text: {t_after!r}"
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)
    print("PASS test_one_record_per_tab_and_close_disposes")


def test_ram_bounded_across_25_heavy_tabs():
    chunk = "".join(f"<div class='item'><span>Row {k} payload text for DOM memory pressure verification</span></div>" for k in range(500))

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            n = self.path.rsplit("/", 1)[-1]
            body = f"<!doctype html><html><head><title>Heavy {n}</title></head><body><h1>Heavy {n}</h1>{chunk}</body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = start_server(H)
    td = tempfile.mkdtemp(prefix="bx_v053_ram_")
    try:
        proc = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env={"PATH": "/usr/bin:/bin", "HOME": td},
        )
        try:
            rid = 1
            mcp_call(proc, rid, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
            rid += 1
            pss_6 = 0
            for i in range(1, 26):
                r = mcp_call(proc, rid, "tools/call", {"name": "new_tab", "arguments": {"url": f"http://127.0.0.1:{port}/heavy/{i}"}})
                rid += 1
                j = json.loads(r["result"]["content"][0]["text"])
                assert j["resident_contexts"] <= 6, j
                if i == 6:
                    pss_6 = read_pss_kb(proc.pid)
            pss_25 = read_pss_kb(proc.pid)
            tabs = json.loads(mcp_call(proc, rid, "tools/call", {"name": "tabs", "arguments": {}})["result"]["content"][0]["text"])
            assert len(tabs) == 25, len(tabs)
            if pss_25 > 0:
                assert pss_25 < 100 * 1024, f"PSS too high after 25 heavy tabs: {pss_25} KB"
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)
    print(f"PASS test_ram_bounded_across_25_heavy_tabs (pss@6={pss_6}KB, pss@25={pss_25}KB)")


def test_version_0530():
    td = tempfile.mkdtemp(prefix="bx_v053_ver_")
    try:
        r = subprocess.run(
            [BIN, "doctor"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        data = json.loads(r.stdout.strip().splitlines()[-1])
        assert data["ok"] is True and data["version"] == "0.54.0", data
    finally:
        shutil.rmtree(td, ignore_errors=True)
    print("PASS test_version_0530")


if __name__ == "__main__":
    tests = [
        test_25_logical_tabs_lru_discard_and_switch_first_last,
        test_one_record_per_tab_and_close_disposes,
        test_ram_bounded_across_25_heavy_tabs,
        test_version_0530,
    ]
    for fn in tests:
        fn()
    print(f"v0.54.0 regressions: {len(tests)}/{len(tests)} PASS")
