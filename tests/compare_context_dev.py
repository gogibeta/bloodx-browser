#!/usr/bin/env python3
"""Compare BloodX scrape vs Context.dev hosted scrape, same payloads.
Context.dev key: only via secure connector helper (custom.context-dev),
never env/chat/logs. BloodX: MCP stdio subprocess (BLOODX_CDP_FALLBACK env).
Usage: compare_context_dev.py [bloodx_binary]
"""
import json, os, subprocess, sys, time

HELPER = os.path.expanduser("~/workspace/custom-connectors/custom.context-dev/bin/context_dev.py")
CASES = [
    {"url": "https://example.com", "formats": {"markdown": True, "html": True}, "maxAgeMs": 0},
    {"url": "https://quotes.toscrape.com/scroll", "formats": {"markdown": True, "network": True},
     "networkParams": {"urls": ["https://quotes.toscrape.com/api/quotes*"]},
     "sharedParams": {"actions": [{"type": "scroll", "direction": "down", "amount": "max", "maxScrolls": 2},
                                  {"type": "wait", "milliseconds": 1000}]}, "maxAgeMs": 0},
    {"url": "https://books.toscrape.com", "formats": {"parse": True},
     "parseParams": {"rules": {"heading": "h1", "titles": {"selector": ".product_pod h3 a", "type": "list", "output": "@title"}}},
     "maxAgeMs": 0},
    {"url": "https://example.com", "formats": {"json": True},
     "jsonParams": {"schema": {"type": "object", "properties": {"title": {"type": "string"}}}},
     "maxAgeMs": 0},
    {"url": "https://example.com", "formats": {"screenshot": True, "images": True, "bytes": True}, "maxAgeMs": 0},
]

def context_scrape(payload):
    t0 = time.time()
    r = subprocess.run([sys.executable, HELPER, "scrape", json.dumps(payload)],
                       capture_output=True, text=True, timeout=240,
                       env={**os.environ, "NO_PROXY": "localhost,127.0.0.1"})
    try:
        return json.loads(r.stdout), round((time.time() - t0) * 1000), r.returncode
    except Exception:
        return {"error": (r.stdout + r.stderr)[:500]}, round((time.time() - t0) * 1000), r.returncode

class BloodX:
    def __init__(self, binary):
        self.p = subprocess.Popen([binary, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.i = 0
        self.call("initialize", {})
    def call(self, method, params):
        self.i += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.i, "method": method, "params": params}) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())
    def scrape(self, payload):
        t0 = time.time()
        r = self.call("tools/call", {"name": "scrape", "arguments": payload})
        text = r["result"]["content"][0]["text"]
        return json.loads(text), round((time.time() - t0) * 1000)

def summarize(d):
    if not isinstance(d, dict): return str(d)[:200]
    out = {}
    for k in ["markdown", "html", "screenshot", "images", "bytes", "parsed", "highlights", "json", "product", "network", "changes"]:
        if k in d and isinstance(d[k], dict):
            data = d[k].get("data")
            out[k] = {"success": d[k].get("success"),
                      "len": len(data) if isinstance(data, (str, list)) else (len(json.dumps(data)) if data else 0)}
    out["url"] = d.get("url"); out["isPartial"] = d.get("isPartial")
    if "error_code" in d: out["error_code"] = d["error_code"]
    return out

if __name__ == "__main__":
    bx = BloodX(sys.argv[1] if len(sys.argv) > 1 else "./bin/bloodx")
    for payload in CASES:
        b, bms = bx.scrape(payload)
        c, cms, rc = context_scrape(payload)
        print(json.dumps({"url": payload["url"], "bloodx_ms": bms, "bloodx": summarize(b),
                          "context_ms": cms, "context_rc": rc, "context": summarize(c)}))
