#!/usr/bin/env python3
"""BloodX v0.85 regressions: native opt-in CDP/WebDriver/BiDi, 7 PDF fixes, skipped ideas, preservation."""
import base64, hashlib, json, os, re, socket, struct, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
passed = failed = skipped = 0

def check(name, cond, detail=""):
    global passed, failed
    if cond:
        print(f"  PASS  {name}")
        passed += 1
    else:
        print(f"  FAIL  {name}: {detail}")
        failed += 1

def read(rel):
    p = ROOT / rel
    return p.read_text(encoding="utf-8") if p.is_file() else ""

def audit_v085(dt, ws, pdf, mn, mcp, nat, wb, eng_pkg, doc):
    errs = []
    # Batch A: CDP core + HTTP discovery + WS + domains + emulation presets
    for tok in [
        "/json/version", "/json/list", "/json/new", "/json/activate/", "/json/close/",
        "Sec-WebSocket-Accept", "Browser.getVersion", "Target.getTargets", "Target.createTarget",
        "Page.navigate", "Page.reload", "Page.getNavigationHistory", "Page.captureScreenshot",
        "Page.printToPDF", "Page.getAppManifest", "Page.addScriptToEvaluateOnNewDocument",
        "Runtime.evaluate", "Runtime.callFunctionOn", "DOM.getDocument", "DOM.querySelector",
        "DOM.getOuterHTML", "Network.getCookies", "Network.setCookie", "Log.enable", "Console.enable",
        "Emulation.setDeviceMetricsOverride", "Emulation.setUserAgentOverride",
        "Emulation.setTouchEmulationEnabled", "Emulation.setGeolocationOverride",
        "Emulation.setTimezoneOverride", "Emulation.setLocaleOverride", "Emulation.setEmulatedMedia",
        "Input.dispatchMouseEvent", "Input.dispatchKeyEvent", "Input.dispatchTouchEvent",
        "BloodX.applyPreset", "cdp_origin_allowed", "cdp_token_ok",
    ]:
        if tok not in dt:
            errs.append(f"BatchA missing {tok}")
    # Batch B: Fetch, Debugger (honest error), Tracing, HeapProfiler, WebAuthn, Inspector UI, Extensions
    for tok in [
        "Fetch.enable", "Fetch.fulfillRequest", "Fetch.failRequest", "Fetch.continueRequest",
        "Debugger.enable", "Debugger.setBreakpointByUrl", "Debugger.evaluateOnCallFrame",
        "not exposed by jitless v8-blood",
        "Tracing.start", "Tracing.end", "Tracing.dataCollected", "cdp.trace_events.len() >= 256",
        "HeapProfiler.takeHeapSnapshot", "HeapProfiler.getHeapSize", "Performance.getMetrics",
        "WebAuthn.addVirtualAuthenticator", "WebAuthn.addCredential", "WebAuthn.getCredentials",
        "ServiceWorker.enable", "BloodX.listTools", "BloodX.callTool",
        "Extensions.", "no browser extension subsystem", "/devtools/inspector.html",
        "Method not found:",
    ]:
        if tok not in dt:
            errs.append(f"BatchB missing {tok}")
    # Batch C: WebDriver Classic + WebDriver BiDi
    for tok in [
        "webdriver_handle_http", 'req_path == "/status"', 'req_path == "/session"',
        'sub == "/url"', 'sub == "/element"', 'sub == "/execute/sync"',
        'sub == "/screenshot"', 'sub == "/print"', 'sub == "/cookie"', 'sub == "/window"',
        "bidi_dispatch_frame", "session.new", "browsingContext.navigate",
        "browsingContext.print", "script.evaluate", "network.addIntercept",
    ]:
        if tok not in dt:
            errs.append(f"BatchC missing {tok}")
    # Pure WS codec + emulation presets
    for tok in ["sha1_bytes", "ws_accept_key", "ws_decode_frame", "ws_encode_frame", "emulation_preset", "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="]:
        if tok not in ws:
            errs.append(f"ws missing {tok}")
    if "needs {" in ws:
        errs.append("ws not pure caps:[]")
    # 7 PDF fixes in engine/pdf.blood
    for tok in [
        "%PDF-1.4", "pdf_escape_text", "pdf_page_included", "pdf_wrap_lines",
        "print_background", "display_header_footer", "/Creator (BloodX Native PDF Engine)",
        "startxref", "%%EOF", "render_page_pdf_bytes", "render_page_pdf_base64",
    ]:
        if tok not in pdf:
            errs.append(f"pdf missing {tok}")
    if "needs {" in pdf:
        errs.append("pdf not pure caps:[]")
    # CLI flags + server-off zero-cost guard + MCP save_pdf (#84) + skipped ideas
    for tok in ["--remote-debugging-port", "--remote-debugging-address", "--remote-debugging-token", "--webdriver-port", 'cmd == "pdf"', "run_devtools_server("]:
        if tok not in mn:
            errs.append(f"main missing {tok}")
    m_cnt = re.search(r"fn count_mcp_tools\(\)\s*->\s*u64\s*\{\s*(\d+)\s*\}", mcp)
    if '"save_pdf"' not in mcp or not m_cnt or int(m_cnt.group(1)) < 84:
        errs.append("mcp missing save_pdf/>=84")
    if 'name == "save_pdf"' not in nat or 'cur_i64(args, "offset", 0)' not in nat:
        errs.append("native missing save_pdf or #424 tabs pagination")
    if "caps: []" not in eng_pkg:
        errs.append("engine caps not []")
    if "Chrome DevTools MCP" not in doc or "Security Model" not in doc:
        errs.append("DEVTOOLS_PARITY.md incomplete")
    # Google/sites v0.81-v0.83 preservation
    for tok in ["flush_pending_beacons", "fire_pagehide_and_flush", "< 2200", "ChallengeKind.None"]:
        if tok not in nat and tok not in read("controller/suite.blood"):
            errs.append(f"preservation missing {tok}")
    if "_isStyleImg" not in wb or "w.sessionStorage" not in wb:
        errs.append("web_bootstrap missing #993/#837")
    return errs

dt = read("controller/devtools.blood")
ws = read("engine/ws.blood")
pdf = read("engine/pdf.blood")
mn = read("controller/main.blood")
mcp = read("controller/mcp.blood")
nat = read("controller/native.blood")
wb = read("v8bridge/web_bootstrap.blood")
eng_pkg = read("engine/package.blood")
doc = read("DEVTOOLS_PARITY.md")

print("=== v085 Batch A/B/C + 7 PDF fixes + preservation source guards ===")
errs = audit_v085(dt, ws, pdf, mn, mcp, nat, wb, eng_pkg, doc)
check("v085_all_batch_abc_pdf_preservation_guards", not errs, "; ".join(errs[:6]))

print("=== v085 negative controls (must fail on v0.84-shaped tree) ===")
neg_cases = [
    ("no_devtools", audit_v085("", ws, pdf, mn, mcp, nat, wb, eng_pkg, doc)),
    ("no_ws", audit_v085(dt, "", pdf, mn, mcp, nat, wb, eng_pkg, doc)),
    ("no_pdf", audit_v085(dt, ws, "", mn, mcp, nat, wb, eng_pkg, doc)),
    ("no_save_pdf_mcp", audit_v085(dt, ws, pdf, mn, mcp.replace("save_pdf", "x"), nat, wb, eng_pkg, doc)),
    ("no_cli_flags", audit_v085(dt, ws, pdf, mn.replace("--remote-debugging-port", "--x"), mcp, nat, wb, eng_pkg, doc)),
    ("no_parity_doc", audit_v085(dt, ws, pdf, mn, mcp, nat, wb, eng_pkg, "")),
]
check("v085_negative_controls_fail_on_v084", all(len(e) > 0 for _, e in neg_cases), str([(k, len(e)) for k, e in neg_cases]))

print("=== v085 offline RFC 6455 handshake + Node #993/#837 functional checks ===")
rfc_accept = base64.b64encode(hashlib.sha1(b"dGhlIHNhbXBsZSBub25jZQ==258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest()).decode()
check("v085_rfc6455_vector_matches_engine", rfc_accept == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" and rfc_accept in ws)

m = re.search(r'"""\n([\s\S]*?)\n"""', wb)
assert m, "web_bootstrap JS block not found"
js_body = m.group(1).replace("$$", "$").replace('\\\\', '\x00').replace('\\"', '"').replace('\x00', '\\')
harness = r"""
const BOOT = %s;
const vm = require('vm');
const ctx = vm.createContext({ console, setTimeout, clearTimeout, setInterval, clearInterval, URL, URLSearchParams, TextEncoder, TextDecoder, Uint8Array, ArrayBuffer, Promise, Map, Set, RegExp, Date, Math, JSON, Object, Array, String, Number, Boolean, Error, TypeError, RangeError, SyntaxError, Symbol, Proxy, Reflect, queueMicrotask, __bx_now_ms: () => Date.now() });
ctx.globalThis = ctx;
vm.runInContext(BOOT + JSON.stringify({ url: 'http://127.0.0.1:8000/', ua: 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/154.0.0.0 Safari/537.36', elements: [] }) + ');', ctx);
const res = vm.runInContext(`(() => {
  sessionStorage.setItem('k837', 'opener');
  const pop = window.open('about:blank', '_blank');
  const inherited = pop.sessionStorage.getItem('k837');
  pop.sessionStorage.setItem('k837', 'popup');
  const isolated = sessionStorage.getItem('k837');
  return { inherited, isolated };
})()`, ctx);
console.log(JSON.stringify(res));
""" % json.dumps(js_body)
with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
    tf.write(harness); tf_path = tf.name
try:
    pr = subprocess.run(["node", tf_path], capture_output=True, text=True, timeout=15)
    assert pr.returncode == 0, pr.stderr[:300]
    o = json.loads(pr.stdout.strip().splitlines()[-1])
    check("v085_node_popup_sessionstorage_837", o["inherited"] == "opener" and o["isolated"] == "opener", str(o))
finally:
    os.unlink(tf_path)

print("=== v085 registration & version alignment ===")
run_sh = read("scripts/run_all_tests.sh")
pkg_ver = re.search(r'version:\s*"([^"]+)"', read("engine/package.blood")).group(1)
check("v085_registered_and_version", "test_v085_regressions.py" in run_sh and f'VERSION="{pkg_ver}"' in read("install.sh"))

# Optional live binary smoke when --bin is passed or bin/bloodx exists
bin_path = None
for i, a in enumerate(sys.argv[1:]):
    if a == "--bin" and i + 2 <= len(sys.argv[1:]):
        bin_path = Path(sys.argv[i + 2])
if bin_path is None and (ROOT / "bin/bloodx").is_file():
    bin_path = ROOT / "bin/bloodx"

if bin_path and bin_path.is_file():
    r = subprocess.run([str(bin_path), "doctor"], capture_output=True, text=True, timeout=15)
    d = json.loads(r.stdout.strip())
    check("v085_live_doctor_84_tools", d.get("ok") is True and d.get("mcp_tools", 0) >= 84 and d.get("version") == pkg_ver, str(d))
else:
    print("  SKIP  v085_live_binary_smoke (bin/bloodx absent in sandbox)")
    skipped += 1

print(f"\nRESULT: {passed} passed, {failed} failed, {skipped} skipped")
sys.exit(1 if failed else 0)
