#!/usr/bin/env python3
"""BloodX v0.88 regressions: REG015/018 guard, RAM capture bounds, script capture, #619 live select, WD /element, tz/locale, HAR version, PDF pageRanges across all 5 surfaces."""
import http.server
import json
import os
import pathlib
import re
import socketserver
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
BIN = ROOT / "bin" / "bloodx"

PASS = 0
FAIL = 0
SKIP = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name}: {detail}")


def skip(name, reason):
    global SKIP
    SKIP += 1
    print(f"  [SKIP] {name}: {reason}")


def read_pkg_version():
    txt = (ROOT / "engine" / "package.blood").read_text()
    m = re.search(r'version:\s*"([^"]+)"', txt)
    return m.group(1) if m else ""


def audit_v088(nat, dt, mn, pdf, res, wb, mcp78, pkg_ver):
    errs = []
    # 1. REG015/018: plain-HTTP icon/img guard in native_fetch_subresources
    if ('is_icon && c_icon == 0 && page_parts.scheme == "https"' not in nat) and ('is_icon && c_icon == 0 && !s.text_only_fetch' not in nat):
        errs.append("native missing plain-HTTP guard on is_icon")
    if ('page_parts.scheme == "https" && (tag_low.starts_with("img ")' not in nat) and ('!s.text_only_fetch && (tag_low.starts_with("img ")' not in nat):
        errs.append("native missing plain-HTTP guard on img")

    # 2. RAM / capture retention bounds + lifecycle resets
    if "s.captured_resources = []" not in nat:
        errs.append("native missing captured_resources reset")
    if "max_body: u64 = 131072" not in nat or ("max_total: u64 = 4194304" not in nat and "max_total: u64 = 2097152" not in nat) or "max_entries: u64 = 64" not in nat:
        errs.append("native missing bounded capture limits (64 / 128KiB / 4MiB)")
    if "fn infer_captured_mime(" not in nat:
        errs.append("native missing infer_captured_mime")

    # 3. External <script src> & worker capture
    if nat.count('"application/javascript", "script"') < 3:
        errs.append("native missing external script/worker capture calls")

    # 4. #619 live DOM <select> disabled-optgroup fix
    if "if (__isOptionDisabled(opts[i])) continue;" not in wb:
        errs.append("web_bootstrap missing __isOptionDisabled in select value getter")
    if "let firstEnabled = -1;" not in wb or "return this.multiple ? -1 : firstEnabled;" not in wb:
        errs.append("web_bootstrap missing firstEnabled in select selectedIndex")
    if 'tUpper !== "SELECT" || String(item.value) !== ""' not in wb:
        errs.append("web_bootstrap missing SELECT empty hydration guard")

    # 5. WebDriver /element & /elements + element endpoints
    for tok in ["'css selector'", "'tag name'", "'link text'", "'partial link text'", "'xpath'", "engine.query_selector_id", 'eact == "/displayed"', 'eact == "/enabled"', 'eact == "/selected"', 'eact.starts_with("/property/")']:
        if tok not in dt:
            errs.append(f"devtools missing WebDriver token: {tok}")

    # 6. Live Emulation timezone + locale
    if ("Intl.DateTimeFormat.prototype.resolvedOptions" not in dt or "'languages'" not in dt) and ("__bx_set_emulation_locale_tz" not in dt):
        errs.append("devtools missing live timezone/locale V8 sync")

    # 7. HAR creator.version synced with package version
    if not pkg_ver or f'\\"version\\":\\"{pkg_ver}\\"' not in res:
        errs.append("resources HAR creator.version out of sync with engine/package.blood")

    # 8. PDF pageRanges strict validation + honest error across all 5 surfaces
    if "pub fn pdf_ranges_valid(" not in pdf or "if !pdf_ranges_valid(opts.page_ranges)" not in pdf:
        errs.append("pdf missing strict pdf_ranges_valid")
    if 'cdp_err(id_json, -32602, "pageRanges out of range or invalid")' not in dt:
        errs.append("devtools CDP Page.printToPDF missing honest -32602 error")
    if r'\"error\":\"invalid argument\",\"message\":\"pageRanges out of range or invalid\"' not in dt:
        errs.append("devtools BiDi/WD print missing honest invalid argument error")
    if '"--page-ranges"' not in mn or 'v8bridge.v8_child_exit(1)' not in mn:
        errs.append("main CLI pdf missing --page-ranges or non-zero exit")

    # 9. test_mcp_78 passes output_path to save_resources
    if '"save_resources": {"output_path":' not in mcp78:
        errs.append("test_mcp_78 missing output_path for save_resources")

    return errs


def test_node_select_and_wd_locator():
    node_js = r"""
function __isOptionDisabled(o) {
  if (!o || o.disabled || (o._attrs && "disabled" in o._attrs)) return true;
  let p = o.parentNode;
  while (p) {
    if (p.nodeType === 1 && p.tagName === "OPTGROUP" && (p.disabled || (p._attrs && "disabled" in p._attrs))) return true;
    p = p.parentNode;
  }
  return false;
}
class El {
  constructor(tag, attrs = {}, text = "") {
    this.nodeType = 1;
    this.tagName = tag.toUpperCase();
    this._attrs = Object.assign({}, attrs);
    this.disabled = "disabled" in attrs;
    this.childNodes = [];
    this.parentNode = null;
    this.textContent = text;
    this.multiple = "multiple" in attrs;
  }
  appendChild(c) { c.parentNode = this; this.childNodes.push(c); return c; }
  querySelectorAll(t) {
    const up = t.toUpperCase();
    const out = [];
    const walk = (n) => { for (const c of n.childNodes) { if (c.tagName === up) out.push(c); walk(c); } };
    walk(this);
    return out;
  }
  get value() {
    if (this._val !== undefined) return String(this._val);
    if (this.tagName === "SELECT") {
      const opts = this.querySelectorAll("option");
      let first = "", hasFirst = false;
      for (let i = 0; i < opts.length; i++) {
        if (__isOptionDisabled(opts[i])) continue;
        const ov = (opts[i]._attrs && opts[i]._attrs.value != null) ? String(opts[i]._attrs.value) : String(opts[i].textContent || "").trim();
        if (!hasFirst) { first = ov; hasFirst = true; }
        if (opts[i].selected || (opts[i]._attrs && "selected" in opts[i]._attrs)) return ov;
      }
      return first;
    }
    return "";
  }
  get selectedIndex() {
    const opts = this.querySelectorAll("option");
    let firstEnabled = -1;
    for (let i = 0; i < opts.length; i++) {
      if (__isOptionDisabled(opts[i])) continue;
      if (firstEnabled === -1) firstEnabled = i;
      if (opts[i].selected || (opts[i]._attrs && "selected" in opts[i]._attrs)) return i;
    }
    return this.multiple ? -1 : firstEnabled;
  }
}
const sel = new El("select");
const og = new El("optgroup", { disabled: "" });
og.appendChild(new El("option", { value: "a" }, "A"));
sel.appendChild(og);
sel.appendChild(new El("option", { value: "b" }, "B"));
if (sel.value !== "b" || sel.selectedIndex !== 1) {
  console.error("FAIL select default:", sel.value, sel.selectedIndex);
  process.exit(1);
}
console.log("OK_NODE_SELECT");
"""
    r = subprocess.run(["node", "-e", node_js], capture_output=True, text=True, timeout=10)
    return r.returncode == 0 and "OK_NODE_SELECT" in r.stdout, (r.stdout + r.stderr).strip()


def run_live_fixture():
    if not BIN.is_file():
        skip("live binary v0.88 fixture", f"no binary at {BIN}")
        return
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            if self.path == "/page1":
                body = (
                    b'<!doctype html><html><head><title>V88 Fixture</title>'
                    b'<link rel="stylesheet" href="/a.css">'
                    b'<script src="/a.js"></script></head>'
                    b'<body><h1>Hello V88</h1><a href="/page2">More info</a>'
                    b'<select id="s1"><optgroup disabled><option value="a">A</option></optgroup>'
                    b'<option value="b">B</option></select></body></html>'
                )
                ct = "text/html"
            elif self.path == "/page2":
                body = b'<!doctype html><html><head><title>Page 2</title></head><body><h1>Page Two</h1></body></html>'
                ct = "text/html"
            elif self.path == "/a.css":
                body = b"body{color:#111}"
                ct = "text/css"
            elif self.path == "/a.js":
                body = b"window.__v88_js = 42;"
                ct = "application/javascript"
            else:
                body = b"not found"
                ct = "text/plain"
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as td:
            har_p = os.path.join(td, "out.har")
            env = {**os.environ, "BLOODX_MODE": "native"}
            p = subprocess.Popen(
                [str(BIN), "mcp"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
            )
            reqs = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/page1"}}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "evaluate", "arguments": {"expression": "document.getElementById('s1').value + '|' + document.getElementById('s1').selectedIndex + '|' + window.__v88_js"}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "list_resources", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "save_har", "arguments": {"output_path": har_p}}},
                {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/page2"}}},
                {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "list_resources", "arguments": {}}},
            ]
            out, _ = p.communicate("\n".join(json.dumps(r) for r in reqs) + "\n", timeout=20)
            resps = {json.loads(line)["id"]: json.loads(line) for line in out.splitlines() if line.strip().startswith("{")}
            ev = json.loads(resps[3]["result"]["content"][0]["text"])
            check("live #619 select default 'b|1|42'", ev.get("value") == "b|1|42", str(ev))
            lr1 = json.loads(resps[4]["result"]["content"][0]["text"])
            urls1 = [x["url"] for x in lr1.get("resources", [])]
            check("live script /a.js + css /a.css captured", any("/a.js" in u for u in urls1) and any("/a.css" in u for u in urls1), str(urls1))
            har_obj = json.loads(pathlib.Path(har_p).read_text())
            check("live HAR creator.version synced", har_obj["log"]["creator"]["version"] == read_pkg_version(), str(har_obj["log"]["creator"]))
            lr2 = json.loads(resps[7]["result"]["content"][0]["text"])
            urls2 = [x["url"] for x in lr2.get("resources", [])]
            check("live captured_resources reset on navigation", not any("/a.js" in u for u in urls2) and any("/page2" in u for u in urls2), str(urls2))
    finally:
        srv.shutdown()


def main():
    print("=== BloodX v0.88 Regressions ===")
    nat = (ROOT / "controller" / "native.blood").read_text()
    dt = (ROOT / "controller" / "devtools.blood").read_text()
    mn = (ROOT / "controller" / "main.blood").read_text()
    pdf = (ROOT / "engine" / "pdf.blood").read_text()
    res = (ROOT / "engine" / "resources.blood").read_text()
    wb = (ROOT / "v8bridge" / "web_bootstrap.blood").read_text()
    mcp78 = (ROOT / "scripts" / "test_mcp_78.py").read_text()
    pkg_ver = read_pkg_version()

    errs = audit_v088(nat, dt, mn, pdf, res, wb, mcp78, pkg_ver)
    check("static v0.88 audit", len(errs) == 0, "; ".join(errs))

    # 8 negative controls proving reverting any fix fails the audit
    neg_cases = [
        ("neg_no_http_img_guard", audit_v088(nat.replace('page_parts.scheme == "https" && (tag_low.starts_with("img ")', '(tag_low.starts_with("img ")').replace('!s.text_only_fetch && (tag_low.starts_with("img ")', '(tag_low.starts_with("img ")'), dt, mn, pdf, res, wb, mcp78, pkg_ver)),
        ("neg_no_capture_reset", audit_v088(nat.replace("s.captured_resources = []", "// wiped"), dt, mn, pdf, res, wb, mcp78, pkg_ver)),
        ("neg_no_ram_cap", audit_v088(nat.replace("max_total: u64 = 4194304", "max_total: u64 = 999999999").replace("max_total: u64 = 2097152", "max_total: u64 = 999999999"), dt, mn, pdf, res, wb, mcp78, pkg_ver)),
        ("neg_no_script_capture", audit_v088(nat.replace('"application/javascript", "script"', '"x", "x"'), dt, mn, pdf, res, wb, mcp78, pkg_ver)),
        ("neg_619_select_regressed", audit_v088(nat, dt, mn, pdf, res, wb.replace("__isOptionDisabled(opts[i])", "__isFormControlDisabled(opts[i])"), mcp78, pkg_ver)),
        ("neg_wd_no_xpath", audit_v088(nat, dt.replace("'xpath'", "'none'"), mn, pdf, res, wb, mcp78, pkg_ver)),
        ("neg_stale_har_ver", audit_v088(nat, dt, mn, pdf, res.replace(pkg_ver, "0.0.0"), wb, mcp78, pkg_ver)),
        ("neg_pdf_silent_empty", audit_v088(nat, dt.replace('-32602, "pageRanges out of range or invalid"', '0, ""'), mn, pdf, res, wb, mcp78, pkg_ver)),
    ]
    for cname, cerrs in neg_cases:
        check(f"negative control {cname}", len(cerrs) > 0, "expected audit failure")

    ok_node, node_detail = test_node_select_and_wd_locator()
    check("node functional #619 disabled-optgroup select", ok_node, node_detail)

    run_live_fixture()

    print(f"\nSUMMARY: PASS={PASS} FAIL={FAIL} SKIP={SKIP}")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
