#!/usr/bin/env python3
"""BloodX v0.32.0 Muse-Style Agentic Control Verification (ZERO Screenshots, MCP Only).
Drives BloodX across 10 real public sites purely via structured accessibility/DOM snapshots
and ref-based actions (e1, e2...), recording per-site raw logs in evidence_v0140/after/mcp_agentic_<site>.log.
"""
import json, os, statistics, subprocess, sys, time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(REPO, "bin", "bloodx")
OUT_DIR = os.path.join(REPO, "evidence_v0140", "after")

class AgentMcp:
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
            raise RuntimeError("MCP EOF")
        return json.loads(line)

    def call(self, name, args=None):
        assert name != "screenshot", "Screenshot calls are forbidden in agentic mode!"
        t0 = time.perf_counter()
        resp = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        ms = (time.perf_counter() - t0) * 1000.0
        txt = resp.get("result", {}).get("content", [{}])[0].get("text", "")
        try:
            parsed = json.loads(txt)
        except Exception:
            parsed = {"raw": txt}
        return parsed, len(txt.encode("utf-8")), ms

    def close(self):
        try: self.p.terminate(); self.p.wait(timeout=3)
        except Exception: pass

def find_ref(snap, **conds):
    for el in snap.get("elements", []):
        ok = True
        for k, v in conds.items():
            if k == "name_contains":
                if v.lower() not in (el.get("name", "") + " " + el.get("placeholder", "") + " " + el.get("field_name", "")).lower():
                    ok = False; break
            elif el.get(k) != v:
                ok = False; break
        if ok:
            return el["ref"]
    return None

def run_site(site_name, fn):
    cli = AgentMcp()
    log = []
    action_latencies = []
    snap_bytes_list = []
    snap_ms_list = []
    def step(tool, args):
        res, nbytes, ms = cli.call(tool, args)
        if tool in ("snapshot", "tree"):
            snap_bytes_list.append(nbytes)
            snap_ms_list.append(ms)
        elif tool not in ("goto",):
            action_latencies.append(ms)
        safe_args = dict(args)
        # Never log raw passwords
        if "value" in safe_args and "Pass" in str(safe_args["value"]):
            safe_args["value"] = "[redacted-in-test-log]"
        if "text" in safe_args and "Pass" in str(safe_args["text"]):
            safe_args["text"] = "[redacted-in-test-log]"
        log.append({
            "tool": tool, "args": safe_args, "ms": round(ms, 2), "bytes": nbytes,
            "ok": res.get("ok", True) if isinstance(res, dict) else True,
            "url": res.get("url", "") if isinstance(res, dict) else "",
            "error": res.get("error", "") if isinstance(res, dict) else "",
        })
        return res
    ok = False
    err = ""
    try:
        ok, detail = fn(step)
        err = detail if not ok else ""
    except Exception as e:
        ok = False
        err = str(e)
    cli.close()
    log_path = os.path.join(OUT_DIR, f"mcp_agentic_{site_name}.log")
    with open(log_path, "w") as f:
        f.write(f"=== MCP Agentic Verification: {site_name} (ZERO screenshots) ===\n")
        f.write(f"status={'PASS' if ok else 'FAIL'} detail={err or 'ok'}\n")
        f.write(f"snap_bytes={snap_bytes_list} snap_ms={[round(x,2) for x in snap_ms_list]} action_ms={[round(x,2) for x in action_latencies]}\n\n")
        for s in log:
            f.write(json.dumps(s) + "\n")
    return {
        "site": site_name, "ok": ok, "detail": err or "ok",
        "steps": len(log),
        "snap_bytes": max(snap_bytes_list) if snap_bytes_list else 0,
        "snap_ms": round(statistics.median(snap_ms_list), 2) if snap_ms_list else 0.0,
        "action_ms": action_latencies,
    }

def site_wikipedia_search(step):
    step("goto", {"url": "https://en.wikipedia.org/wiki/Main_Page"})
    snap = step("snapshot", {"max_chars": 32000})
    qref = find_ref(snap, tag="input", name_contains="search")
    if not qref: return False, "search input ref not found"
    step("fill", {"selector": qref, "value": "Rust (programming language)"})
    res = step("press_key", {"key": "Enter", "selector": qref})
    return bool(res.get("navigated") or "wikipedia" in res.get("url", "")), f"url={res.get('url')}"

def site_duckduckgo_search(step):
    step("goto", {"url": "https://html.duckduckgo.com/html/"})
    snap = step("snapshot", {"max_chars": 32000})
    qref = find_ref(snap, tag="input", field_name="q") or find_ref(snap, tag="input", role="textbox")
    bref = find_ref(snap, role="button")
    if not qref: return False, "ddg input ref not found"
    step("fill", {"selector": qref, "value": "bloodx browser"})
    res = step("click", {"selector": bref}) if bref else step("press_key", {"key": "Enter", "selector": qref})
    return res.get("ok", False), f"url={res.get('url')}"

def site_httpbin_checkout_form(step):
    step("goto", {"url": "https://httpbin.org/forms/post"})
    snap = step("snapshot", {"max_chars": 32000})
    name_r = find_ref(snap, field_name="custname")
    tel_r = find_ref(snap, field_name="custtel")
    em_r = find_ref(snap, field_name="custemail")
    size_r = find_ref(snap, field_name="size")
    top_r = find_ref(snap, field_name="topping")
    btn_r = find_ref(snap, tag="button")
    if not (name_r and em_r and btn_r): return False, f"missing refs: {name_r},{em_r},{btn_r}"
    step("fill", {"selector": name_r, "value": "Ada Lovelace"})
    if tel_r: step("type", {"selector": tel_r, "text": "555-0199"})
    step("fill", {"selector": em_r, "value": "ada@example.com"})
    if size_r: step("check", {"selector": size_r})
    if top_r: step("check", {"selector": top_r})
    res = step("click", {"selector": btn_r})
    return res.get("ok", False) and res.get("navigated", False), f"url={res.get('url')}"

def site_herokuapp_login(step):
    step("goto", {"url": "https://the-internet.herokuapp.com/login"})
    snap = step("snapshot", {"max_chars": 32000})
    u_r = find_ref(snap, field_name="username")
    p_r = find_ref(snap, field_name="password")
    b_r = find_ref(snap, tag="button")
    if not (u_r and p_r and b_r): return False, "login refs missing"
    step("fill", {"selector": u_r, "value": "tomsmith"})
    pf = step("fill", {"selector": p_r, "value": "SuperSecretPassword!"})
    if pf.get("outcome", {}).get("value") != "[masked]":
        return False, f"SECURITY_FAIL: fill outcome.value not masked: {pf.get('outcome')}"
    snap2 = step("snapshot", {"max_chars": 32000})
    pw_el = next((el for el in snap2.get("elements", []) if el.get("ref") == p_r), None)
    if not pw_el or pw_el.get("value") != "[masked]":
        return False, f"SECURITY_FAIL: password element not masked in snapshot: {pw_el}"
    res = step("click", {"selector": b_r})
    return res.get("ok", False) and res.get("navigated", False), f"url={res.get('url')}"

def site_github_signup_readonly(step):
    # Real site login/signup form fill up to submission — DO NOT submit fake account!
    step("goto", {"url": "https://github.com/login"})
    snap = step("snapshot", {"max_chars": 32000})
    u_r = find_ref(snap, field_name="login")
    p_r = find_ref(snap, field_name="password")
    if not (u_r and p_r): return False, "github login refs missing"
    step("fill", {"selector": u_r, "value": "test-readonly-user"})
    pf = step("fill", {"selector": p_r, "value": "ReadOnlyPass123!"})
    if "ReadOnlyPass123!" in json.dumps(pf):
        return False, "SECURITY_FAIL: password leaked"
    snap2 = step("snapshot", {"max_chars": 32000})
    masked_ok = any(el.get("ref") == p_r and el.get("value") == "[masked]" for el in snap2.get("elements", []))
    return masked_ok, "filled form + verified password masked + stopped before submit"

def site_herokuapp_dropdown(step):
    step("goto", {"url": "https://the-internet.herokuapp.com/dropdown"})
    snap = step("snapshot", {"max_chars": 32000})
    s_r = find_ref(snap, tag="select")
    if not s_r: return False, "select ref missing"
    res = step("select", {"selector": s_r, "value": "2"})
    return res.get("ok", False) and res.get("outcome", {}).get("value") == "2", f"val={res.get('outcome',{}).get('value')}"

def site_herokuapp_checkboxes(step):
    step("goto", {"url": "https://the-internet.herokuapp.com/checkboxes"})
    snap = step("snapshot", {"max_chars": 32000})
    c_r = find_ref(snap, role="checkbox")
    if not c_r: return False, "checkbox ref missing"
    r1 = step("check", {"selector": c_r})
    r2 = step("check", {"selector": c_r})
    return r1.get("ok", False) and r2.get("ok", False) and (r1.get("checked") != r2.get("checked")), f"c1={r1.get('checked')} c2={r2.get('checked')}"

def site_herokuapp_alerts(step):
    step("goto", {"url": "https://the-internet.herokuapp.com/javascript_alerts"})
    snap = step("snapshot", {"max_chars": 32000})
    b1 = find_ref(snap, tag="button", name_contains="alert")
    b2 = find_ref(snap, tag="button", name_contains="confirm")
    if not b1: return False, "alert button ref missing"
    r1 = step("click", {"selector": b1})
    if b2: step("click", {"selector": b2})
    return r1.get("ok", False), f"clicked {b1}"

def site_hackernews_scroll_wait(step):
    step("goto", {"url": "https://news.ycombinator.com/"})
    snap = step("snapshot", {"max_chars": 32000})
    step("scroll", {"delta_y": 600})
    w = step("wait", {"selector": "a", "ms": 50})
    more_r = find_ref(snap, tag="a", name_contains="more") or find_ref(snap, tag="a")
    if not more_r: return False, "no link ref"
    res = step("click", {"selector": more_r})
    return w.get("ok", False) and res.get("ok", False), f"url={res.get('url')}"

def site_tabs_spa_staleref(step):
    step("goto", {"url": "https://example.com/"})
    snap1 = step("snapshot", {"max_chars": 32000})
    nt = step("new_tab", {"url": "https://www.iana.org/domains/reserved"})
    tabs = step("tabs", {})
    # SPA pushState route change + stale ref recovery check
    ev = step("evaluate", {"expression": "history.pushState({}, '', '/spa-step-2'); location.pathname"})
    stale = step("click", {"selector": "e999"})
    stale_ok = (stale.get("ok") is False and stale.get("error") == "STALE_REF")
    snap2 = step("snapshot", {"max_chars": 32000})
    if nt.get("tab_id"): step("close_tab", {"tab_id": nt["tab_id"]})
    return stale_ok and ev.get("value") == "/spa-step-2" and snap2.get("ok", False), f"spa={ev.get('value')} stale_ok={stale_ok}"

def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    sites = [
        ("wikipedia_search", site_wikipedia_search),
        ("duckduckgo_search", site_duckduckgo_search),
        ("httpbin_checkout_form", site_httpbin_checkout_form),
        ("herokuapp_login", site_herokuapp_login),
        ("github_signup_readonly", site_github_signup_readonly),
        ("herokuapp_dropdown", site_herokuapp_dropdown),
        ("herokuapp_checkboxes", site_herokuapp_checkboxes),
        ("herokuapp_alerts", site_herokuapp_alerts),
        ("hackernews_scroll_wait", site_hackernews_scroll_wait),
        ("tabs_spa_staleref", site_tabs_spa_staleref),
    ]
    rows = []
    all_action_ms = []
    for name, fn in sites:
        r = run_site(name, fn)
        rows.append(r)
        all_action_ms.extend(r["action_ms"])
        status = "PASS" if r["ok"] else "FAIL"
        med_act = round(statistics.median(r["action_ms"]), 2) if r["action_ms"] else 0.0
        print(f"[{status}] {name:24s} steps={r['steps']:2d} snap={r['snap_bytes']:6d}B ({r['snap_ms']:5.1f}ms) med_action={med_act:6.1f}ms | {r['detail']}")

    passed = sum(1 for r in rows if r["ok"])
    med_all = round(statistics.median(all_action_ms), 2) if all_action_ms else 0.0
    summary_path = os.path.join(OUT_DIR, "mcp_agentic_summary.log")
    with open(summary_path, "w") as f:
        f.write(f"=== BloodX v0.32.0 MCP Agentic Matrix Summary (ZERO screenshots) ===\n")
        f.write(f"passed={passed}/{len(rows)} median_action_roundtrip_ms={med_all}\n\n")
        for r in rows:
            med_a = round(statistics.median(r["action_ms"]), 2) if r["action_ms"] else 0.0
            f.write(f"{'PASS' if r['ok'] else 'FAIL'} | {r['site']:24s} | steps={r['steps']} | snap_bytes={r['snap_bytes']} | snap_ms={r['snap_ms']} | med_action_ms={med_a} | {r['detail']}\n")
    print(f"\nAGENTIC TOTAL: {passed}/{len(rows)} PASS | median_action_roundtrip_ms={med_all}ms")
    sys.exit(0 if passed == len(rows) else 1)

if __name__ == "__main__":
    main()
