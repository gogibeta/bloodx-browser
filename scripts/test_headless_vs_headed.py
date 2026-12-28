#!/usr/bin/env python3
"""BloodX v0.20.0 Headless vs Headed Parity Verification.
Runs identical flows (CreepJS, real-site matrix subset, agentic form/click/type,
and PNG screenshot dimensions + non-blank SHA-256) in BOTH:
  - Headless mode: `./bin/bloodx mcp` (stdio)
  - Headed mode:   `./bin/bloodx serve --port 19479` (HTTP live-view + MCP)
Writes raw evidence to evidence_v0140/after/headless_vs_headed.log.
"""
import base64, hashlib, json, os, struct, subprocess, sys, time, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(REPO, "bin", "bloodx")
LOG_PATH = os.path.join(REPO, "evidence_v0140", "after", "headless_vs_headed.log")

class HeadlessMcp:
    def __init__(self):
        env = dict(os.environ); env["BLOODX_MODE"] = "native"
        self.p = subprocess.Popen([BIN, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True, bufsize=1)
        self.seq = 0
        self.rpc("initialize", {})
    def rpc(self, method, params=None):
        self.seq += 1
        self.p.stdin.write(json.dumps({"jsonrpc":"2.0","id":self.seq,"method":method,"params":params or {}}) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())
    def call(self, name, args=None):
        r = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        txt = r.get("result", {}).get("content", [{}])[0].get("text", "")
        try: return json.loads(txt)
        except Exception: return {"raw": txt}
    def close(self):
        try: self.p.terminate(); self.p.wait(timeout=3)
        except Exception: pass

class HeadedHttpMcp:
    def __init__(self, port=19479):
        self.port = port
        env = dict(os.environ); env["BLOODX_MODE"] = "native"; env["BLOODX_HEADED_PORT"] = str(port)
        self.p = subprocess.Popen([BIN, "serve", "--port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        self.seq = 0
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
                    self.live_view_html = r.read().decode("utf-8", errors="replace")
                    if len(self.live_view_html) > 100:
                        break
            except Exception:
                time.sleep(0.15)
        self.rpc("initialize", {})
    def rpc(self, method, params=None):
        self.seq += 1
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/mcp?session=headed1",
            data=json.dumps({"jsonrpc":"2.0","id":self.seq,"method":method,"params":params or {}}).encode(),
            headers={"Content-Type":"application/json"}
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    def call(self, name, args=None):
        r = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        txt = r.get("result", {}).get("content", [{}])[0].get("text", "")
        try: return json.loads(txt)
        except Exception: return {"raw": txt}
    def close(self):
        try: self.p.terminate(); self.p.wait(timeout=3)
        except Exception: pass

def check_png(b64_data):
    raw = base64.b64decode(b64_data)
    assert raw[:8] == b"\x89PNG\r\n\x1a\n", "invalid PNG magic"
    w, h = struct.unpack(">II", raw[16:24])
    sha = hashlib.sha256(raw).hexdigest()
    return {"bytes": len(raw), "width": w, "height": h, "sha256": sha, "non_blank": len(raw) > 500}

def run_suite(cli, label):
    out = {"mode": label}
    # 1. Identity & headed_info
    out["health"] = cli.call("health", {})
    out["headed_info"] = cli.call("headed_info", {})
    # 2. Example.com + PNG screenshot
    g_ex = cli.call("goto", {"url": "https://example.com/"})
    sc_ex = cli.call("screenshot", {})
    out["example"] = {"status": g_ex.get("status"), "title": g_ex.get("title"), "png": check_png(sc_ex["data"])}
    # 3. Agentic form fill + click on httpbin.org/forms/post
    cli.call("goto", {"url": "https://httpbin.org/forms/post"})
    snap = cli.call("snapshot", {"max_chars": 32000})
    refs = [(e["ref"], e["tag"], e.get("field_name", "")) for e in snap.get("elements", [])[:8]]
    name_ref = next(e["ref"] for e in snap["elements"] if e.get("field_name") == "custname")
    btn_ref = next(e["ref"] for e in snap["elements"] if e["tag"] == "button")
    f_res = cli.call("fill", {"selector": name_ref, "value": "Parity Check"})
    c_res = cli.call("click", {"selector": btn_ref})
    out["agentic_form"] = {"refs": refs, "fill_ok": f_res.get("ok"), "click_ok": c_res.get("ok"), "navigated": c_res.get("navigated")}
    # 4. CreepJS coherence check
    g_cr = cli.call("goto", {"url": "https://abrahamjuliot.github.io/creepjs/"})
    ev_coh = cli.call("evaluate", {"expression": "[navigator.userAgentData.brands.map(b=>b.version).join(','), navigator.hardwareConcurrency, new Date().getTimezoneOffset(), window.innerHeight, screen.height].join('|')"})
    out["creepjs"] = {"status": g_cr.get("status"), "text_len": g_cr.get("text_len"), "coherence": ev_coh.get("value")}
    return out

def main():
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    hl = HeadlessMcp()
    res_hl = run_suite(hl, "headless")
    hl.close()

    hd = HeadedHttpMcp(19479)
    res_hd = run_suite(hd, "headed")
    live_view_len = len(getattr(hd, "live_view_html", ""))
    hd.close()

    refs_match = res_hl["agentic_form"]["refs"] == res_hd["agentic_form"]["refs"]
    png_match = res_hl["example"]["png"]["sha256"] == res_hd["example"]["png"]["sha256"]
    coh_match = res_hl["creepjs"]["coherence"] == res_hd["creepjs"]["coherence"]
    ok = (
        refs_match and png_match and coh_match
        and res_hl["example"]["png"]["non_blank"]
        and res_hd["example"]["png"]["non_blank"]
        and res_hl["agentic_form"]["navigated"]
        and res_hd["agentic_form"]["navigated"]
        and live_view_len > 100
    )

    with open(LOG_PATH, "w") as f:
        f.write("=== BloodX v0.20.0 Headless vs Headed Parity Log ===\n")
        f.write(f"ok={ok} refs_match={refs_match} png_sha256_match={png_match} coherence_match={coh_match} headed_live_view_bytes={live_view_len}\n\n")
        f.write("--- HEADLESS ---\n" + json.dumps(res_hl, indent=2) + "\n\n")
        f.write("--- HEADED ---\n" + json.dumps(res_hd, indent=2) + "\n")

    print(f"HEADLESS vs HEADED: ok={ok} refs_match={refs_match} png_match={png_match} ({res_hl['example']['png']['width']}x{res_hl['example']['png']['height']} sha256={res_hl['example']['png']['sha256'][:16]}...) coh_match={coh_match} ({res_hl['creepjs']['coherence']}) live_view={live_view_len}B")
    sys.exit(0 if ok else 1)

if __name__ == "__main__":
    main()
