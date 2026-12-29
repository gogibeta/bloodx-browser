#!/usr/bin/env python3
"""Live 20-Wikipedia-tab retention, switch_tab, and RAM benchmark for BloodX."""
import json
import os
import shutil
import subprocess
import tempfile
import time

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))

ARTICLES = [
    "Rust_(programming_language)",
    "Linux",
    "HTTP/2",
    "SQLite",
    "Python_(programming_language)",
    "C_(programming_language)",
    "TCP/IP",
    "Transport_Layer_Security",
    "WebAssembly",
    "HTML5",
    "JavaScript",
    "Compiler",
    "Operating_system",
    "Domain_Name_System",
    "Unicode",
    "UTF-8",
    "Brotli",
    "Gzip",
    "JSON",
    "Regular_expression",
]


def pss_rss_mb(pid):
    pss = rss = 0.0
    try:
        with open(f"/proc/{pid}/smaps_rollup", "r") as f:
            for ln in f:
                if ln.startswith("Pss:"):
                    pss = int(ln.split()[1]) / 1024.0
                elif ln.startswith("Rss:"):
                    rss = int(ln.split()[1]) / 1024.0
    except Exception:
        pass
    return round(pss, 2), round(rss, 2)


def main():
    td = tempfile.mkdtemp(prefix="bx_wiki20_")
    try:
        proc = subprocess.Popen(
            [BIN, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={"PATH": "/usr/bin:/bin", "HOME": td},
        )

        def call(rid, method, params):
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            assert line, f"EOF on {method}"
            return json.loads(line)

        rid = 1
        call(rid, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "wiki20", "version": "1"}})
        rid += 1

        t0 = time.monotonic()
        ids = []
        samples = []
        for idx, art in enumerate(ARTICLES, 1):
            url = f"https://en.wikipedia.org/wiki/{art}"
            res = call(rid, "tools/call", {"name": "new_tab", "arguments": {"url": url}})
            rid += 1
            j = json.loads(res["result"]["content"][0]["text"])
            assert j.get("ok") is True, j
            assert j["resident_contexts"] <= 6, j
            ids.append(j["tab_id"])
            if idx in (1, 6, 12, 20):
                pss, rss = pss_rss_mb(proc.pid)
                samples.append({"tab": idx, "resident_ctx": j["resident_contexts"], "pss_mb": pss, "rss_mb": rss})

        tabs = json.loads(call(rid, "tools/call", {"name": "list_tabs", "arguments": {}})["result"]["content"][0]["text"])
        rid += 1
        res_cnt = sum(1 for t in tabs if not t["discarded"] and t["context_id"])
        disc_cnt = sum(1 for t in tabs if t["discarded"])

        sw1 = json.loads(call(rid, "tools/call", {"name": "switch_tab", "arguments": {"tab_id": ids[0]}})["result"]["content"][0]["text"])
        rid += 1
        sw20 = json.loads(call(rid, "tools/call", {"name": "switch_tab", "arguments": {"tab_id": ids[-1]}})["result"]["content"][0]["text"])
        rid += 1
        end_pss, end_rss = pss_rss_mb(proc.pid)

        proc.stdin.close()
        proc.wait(timeout=10)

        out = {
            "elapsed_s": round(time.monotonic() - t0, 2),
            "tabs_listed": len(tabs),
            "resident_tabs": res_cnt,
            "discarded_tabs": disc_cnt,
            "samples": samples,
            "switch_tab_1": {
                "ok": sw1["ok"],
                "reloaded": sw1["reloaded"],
                "title": sw1["title"],
                "text_len": len(sw1["text"]),
                "has_rust": "Rust" in sw1["text"],
            },
            "switch_tab_20": {
                "ok": sw20["ok"],
                "reloaded": sw20["reloaded"],
                "title": sw20["title"],
                "text_len": len(sw20["text"]),
                "has_regex": "regular" in sw20["text"].lower(),
            },
            "final_pss_mb": end_pss,
            "final_rss_mb": end_rss,
        }
        print(json.dumps(out, indent=2))
        assert len(tabs) == 20, out
        assert res_cnt <= 6 and disc_cnt >= 14, out
        assert sw1["ok"] and sw1["reloaded"] and "Rust" in sw1["title"] and "Rust" in sw1["text"], out
        assert sw20["ok"] and not sw20["reloaded"] and "Regular" in sw20["title"] and "regular" in sw20["text"].lower(), out
    finally:
        shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    main()
