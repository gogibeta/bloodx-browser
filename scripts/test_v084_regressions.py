#!/usr/bin/env python3
"""BloodX v0.84 regressions: upstream Batch 1 P0 security/correctness + Google/sites preservation."""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAT = (ROOT / "controller/native.blood").read_text()
WB = (ROOT / "v8bridge/web_bootstrap.blood").read_text()
DOM = (ROOT / "v8bridge/dom.blood").read_text()
CK = (ROOT / "engine/cookies.blood").read_text()
ENAT = (ROOT / "engine/native.blood").read_text()
RTR = (ROOT / "engine/router.blood").read_text()
SUITE = (ROOT / "controller/suite.blood").read_text()

passed = failed = skipped = 0
def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1; print(f"  PASS  {name}")
    else:
        failed += 1; print(f"  FAIL  {name}: {detail}")

def has_p0_guards(nat, wb, dom, ck, enat, rtr, suite):
    return {
        "sandbox_265": "allowForms" in wb and "allowModals" in wb and "_sandboxNoForms" in wb and "allowPopups" in wb and "allowTopNav" in wb,
        "csp_form_266": "csp_allows_url" in nat and "CSP_FORM_ACTION_BLOCKED" in nat and '"form-action"' in nat,
        "csp_redir_691": '"connect-src"' in nat and "v8_session_resolve_http_url" in nat and "is_redir" in nat and "CSP_BLOCKED" in nat,
        "cookie_data_679": '__locParsed.protocol === "data:"' in wb and '"SecurityError"' in wb,
        "wasm_csp_670": "__checkWasmCsp" in wb and "WasmCompileError" in wb,
        "referrer_701": "referrer_policy" in nat and "referrerpolicy" in wb,
        "importmap_630": "__parseImportMaps" in wb and "resolveImport(" in wb and "map.scopes" in wb,
        "import_reject_629": "r.reject(err instanceof Error" in dom and "res.status >= 200 && res.status < 400, target_u, res.html" in nat,
        "validity_562_482": "get validity()" in wb and "checkValidity()" in wb and "this._badInput" in wb and 'pn === "valid"' in wb and 'pn === "invalid"' in wb and 'pn === "placeholder-shown"' in wb and 'pn === "indeterminate"' in wb,
        "select_1058": '"NOT_A_SELECT"' in wb and '"OPTION_NOT_FOUND"' in wb and "set_tab_form_state" in nat and "set_tab_form_state" in rtr,
        "forms_1111": "validationMessage" in nat and "get validationMessage()" in wb,
        "failed_nav_1169": '"about:neterror"' in nat and "set_tab_url_title" in nat and "set_tab_url_title" in rtr,
        "stop_567_1135": "__state.stopped = true" in wb,
        "meta_ref_1116": 'ru_low.starts_with("javascript:")' in enat,
        "idb_1161": 'idb_res.value != "{}"' in nat,
        "bc_1017": "class BroadcastChannel" in wb,
        "cookie_val_1044": "is_valid_cookie_name" in ck and "is_valid_cookie_value" in ck,
        "bom_1072": "pub fn strip_utf8_bom" in enat and "engine.strip_utf8_bom" in nat,
        "geom_1077": "get offsetTop()" in wb and "get scrollHeight()" in wb and "_bxFlowRect" in wb,
        "fonts_1094": "__queueFontFaces" in wb and '"__FONT__"' in nat,
        "poster_1035": "get poster()" in wb and "_posterRgb" in wb and 'dest == "image" && rp.scheme != "https"' not in nat,
        "google_v083_preserved": "beacon_reqs < 16" in nat and "flush_pending_beacons" in nat and "fire_pagehide_and_flush" in nat and "pre_el < 2200" in nat and 'r.method !== "__BEACON_POST__"' in wb,
        "suite40_preserved": "tlen >= 1000 ||" in suite and "ChallengeKind.None" in suite,
    }

print("=== v084 Batch 1 P0 source guards ===")
res = has_p0_guards(NAT, WB, DOM, CK, ENAT, RTR, SUITE)
missing = [k for k, v in res.items() if not v]
check("v084_all_batch1_p0_guards_present", not missing, f"missing={missing}")

print("=== v084 negative controls (must fail on v0.83-shaped code) ===")
neg_cases = [
    ("v083_module_resolves_on_throw", has_p0_guards(NAT, WB, DOM.replace("r.reject(err instanceof Error", "r.resolve(ns)"), CK, ENAT, RTR, SUITE)["import_reject_629"]),
    ("v083_select_false_success", has_p0_guards(NAT, WB.replace('"OPTION_NOT_FOUND"', '"OK"'), DOM, CK, ENAT, RTR, SUITE)["select_1058"]),
    ("v083_img_https_only_gate", has_p0_guards(NAT + '\nif dest == "image" && rp.scheme != "https" { continue }', WB, DOM, CK, ENAT, RTR, SUITE)["poster_1035"]),
    ("v083_cookie_no_opaque_guard", has_p0_guards(NAT, WB.replace('__locParsed.protocol === "data:"', 'false'), DOM, CK, ENAT, RTR, SUITE)["cookie_data_679"]),
    ("v083_failed_nav_stale_doc", has_p0_guards(NAT.replace('"about:neterror"', '"stale"'), WB, DOM, CK, ENAT, RTR, SUITE)["failed_nav_1169"]),
    ("v083_weak_suite_pass", has_p0_guards(NAT, WB, DOM, CK, ENAT, RTR, SUITE.replace("tlen >= 1000 ||", "tlen >= 100 ||"))["suite40_preserved"]),
]
neg_bad = [n for n, ok in neg_cases if ok]
check("v084_negative_controls_fail_on_v083", not neg_bad, f"did_not_fail={neg_bad}")

print("=== v084 functional Node execution of web_bootstrap.blood ===")
m = re.search(r'let s = """\n(.*?)\n"""', WB, re.S)
assert m, "web_bootstrap JS block missing"
js_body = m.group(1).replace("$$", "$").replace('\\\\', '\x00').replace('\\"', '"').replace('\x00', '\\')
harness = r"""
const BOOT = %s;
function runPage(cfg) {
  const vm = require('vm');
  const ctx = vm.createContext({ console, setTimeout, clearTimeout, setInterval, clearInterval, URL, URLSearchParams, TextEncoder, TextDecoder, Uint8Array, ArrayBuffer, Promise, Map, Set, RegExp, Date, Math, JSON, Object, Array, String, Number, Boolean, Error, TypeError, RangeError, SyntaxError, Symbol, Proxy, Reflect, queueMicrotask, __bx_now_ms: () => Date.now() });
  ctx.globalThis = ctx;
  const fullCfg = Object.assign({ ua: 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/154.0.0.0 Safari/537.36' }, cfg);
  vm.runInContext(BOOT + JSON.stringify(fullCfg) + ');', ctx);
  return ctx;
}
const out = {};
// 1. #679 data: URL document.cookie throws SecurityError
{
  const c = runPage({ url: 'data:text/html,<h1>hi</h1>', title: 'd', elements: [] });
  let err = '';
  try { c.document.cookie = 'D679=1'; } catch (e) { err = e.name; }
  out.data_cookie_err = err;
}
// 2. #630 import-map scopes + unmapped #dep rejection
{
  const c = runPage({ url: 'http://127.0.0.1:8000/', title: 'im', elements: [
    { domId: 2, tag: 'script', type: 'importmap', text: JSON.stringify({ imports: { '#dep': '/dep630a.js' }, scopes: { '/sub630/': { '#dep': '/dep630b.js' } } }) }
  ]});
  const st = c.__bx_internal_state;
  out.im_root = st.resolveImport('#dep', 'http://127.0.0.1:8000/');
  out.im_scope = st.resolveImport('#dep', 'http://127.0.0.1:8000/sub630/mod.js');
  out.im_unmapped = st.resolveImport('#missing', 'http://127.0.0.1:8000/');
}
// 3. #562 validity + :valid/:invalid + #482 number badInput + #1058 select
{
  const c = runPage({ url: 'http://127.0.0.1:8000/', title: 'f', elements: [
    { domId: 2, tag: 'input', id: 'em', type: 'email', required: true },
    { domId: 3, tag: 'input', id: 'num', type: 'number' },
    { domId: 4, tag: 'select', id: 'sel' },
    { domId: 5, parentId: 4, tag: 'option', value: 'a', text: 'A' },
    { domId: 6, parentId: 4, tag: 'option', value: 'b', text: 'B' },
  ]});
  const em = c.document.getElementById('em');
  out.em_init_val = em.value;
  out.em_empty_invalid = !em.validity.valid && em.validity.valueMissing && em.matches(':invalid') && !em.matches(':valid');
  em.value = 'ok@example.com';
  out.em_ok_valid = em.validity.valid && em.matches(':valid') && !em.matches(':invalid');
  const num = c.document.getElementById('num');
  num.value = '1e';
  out.num_bad_val = num.value;
  out.num_bad_input = num.validity.badInput && !num.validity.valid;
  num.value = '1e5';
  out.num_ok_val = num.value;
  out.num_ok_valid = !num.validity.badInput && num.validity.valid;
  const rBad = c.__bx_internal_state.agentAction({ action: 'select', selector: '#sel', value: 'zzz-nope' });
  const rNon = c.__bx_internal_state.agentAction({ action: 'select', selector: '#em', value: 'a' });
  const rOk = c.__bx_internal_state.agentAction({ action: 'select', selector: '#sel', value: 'b' });
  out.sel_bad_ok = rBad.ok; out.sel_bad_err = rBad.error;
  out.sel_non_ok = rNon.ok; out.sel_non_err = rNon.error;
  out.sel_good_ok = rOk.ok && rOk.value === 'b';
}
// 4. #1077 geometry + #1035 video poster + #1094 font-face format filter + #670 WASM CSP + #567 stop
{
  const c = runPage({ url: 'http://127.0.0.1:8000/', title: 'g', elements: [
    { domId: 2, tag: 'div', id: 'sp', style: 'height:3000px' },
    { domId: 3, tag: 'button', id: 'btn', style: 'height:40px;width:100px', text: 'Go' },
    { domId: 4, tag: 'video', id: 'vid', style: 'width:200px;height:100px', attrs: { poster: '/red.png' } },
    { domId: 5, tag: 'style', text: "@font-face{font-family:'GoodF';src:url('/g.ttf') format('truetype')} @font-face{font-family:'SkipF';src:url('/s.xyz') format('unknownfmt')}" }
  ]});
  const btn = c.document.getElementById('btn');
  out.btn_top0 = btn.getBoundingClientRect().top;
  out.btn_offTop = btn.offsetTop;
  out.doc_sh = c.document.documentElement.scrollHeight;
  c.__bx_internal_state.scrollY = 2900;
  out.btn_top_scrolled = btn.getBoundingClientRect().top;
  const hit = c.document.elementFromPoint(10, 110);
  out.hit_id = hit && hit.id;
  out.vid_poster = c.document.getElementById('vid').poster;
  const reqs = c.__bx_internal_state.httpReqs;
  out.has_poster_req = reqs.some(r => r.method === '__IMG__' && r.url.endsWith('/red.png'));
  out.has_good_font = reqs.some(r => r.method === '__FONT__' && r.url.endsWith('/g.ttf'));
  out.skip_unknown_font = !reqs.some(r => r.method === '__FONT__' && r.url.endsWith('/s.xyz'));
  c.__bx_internal_state.csp = "script-src 'self'";
  out.wasm_csp_err = require('vm').runInContext("try { new WebAssembly.Module(new Uint8Array()); '' } catch (e) { e.name }", c);
  c.window.stop();
  out.stopped = c.__bx_internal_state.stopped === true && c.__bx_internal_state.httpReqs.length === 0;
}
console.log(JSON.stringify(out));
""" % json.dumps(js_body)

with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
    tf.write(harness); tf_path = tf.name
try:
    pr = subprocess.run(["node", tf_path], capture_output=True, text=True, timeout=15)
    assert pr.returncode == 0, pr.stderr[:500]
    o = json.loads(pr.stdout.strip().splitlines()[-1])
    check("v084_node_functional_p0_suite", (
        o["data_cookie_err"] == "SecurityError"
        and o["im_root"].endswith("/dep630a.js")
        and o["im_scope"].endswith("/dep630b.js")
        and o["im_unmapped"] is None
        and o["em_init_val"] == ""
        and o["em_empty_invalid"] is True
        and o["em_ok_valid"] is True
        and o["num_bad_val"] == ""
        and o["num_bad_input"] is True
        and o["num_ok_val"] == "1e5"
        and o["num_ok_valid"] is True
        and o["sel_bad_ok"] is False and o["sel_bad_err"] == "OPTION_NOT_FOUND"
        and o["sel_non_ok"] is False and o["sel_non_err"] == "NOT_A_SELECT"
        and o["sel_good_ok"] is True
        and o["btn_top0"] == 3000 and o["btn_offTop"] == 3000 and o["doc_sh"] >= 3000
        and o["btn_top_scrolled"] == 100 and o["hit_id"] == "btn"
        and o["vid_poster"].endswith("/red.png") and o["has_poster_req"] is True
        and o["has_good_font"] is True and o["skip_unknown_font"] is True
        and o["wasm_csp_err"] == "CompileError" and o["stopped"] is True
    ), f"got={o}")
finally:
    os.unlink(tf_path)

print("=== v084 registration & version alignment ===")
pkg_v = re.search(r'version:\s*"([^"]+)"', (ROOT / "controller/package.blood").read_text()).group(1)
sh_txt = (ROOT / "scripts/run_all_tests.sh").read_text()
disk_regs = sorted(p.name for p in (ROOT / "scripts").glob("test_v*_regressions.py"))
sh_regs = sorted(set(re.findall(r"test_v[0-9a-zA-Z_]+_regressions\.py", sh_txt)))
check("v084_registered_and_version",
      "test_v084_regressions.py" in sh_txt and disk_regs == sh_regs and f'version: "{pkg_v}"' in (ROOT / "engine/package.blood").read_text(),
      f"pkg_v={pkg_v} disk={len(disk_regs)} sh={len(sh_regs)}")

bin_path = None
for i, a in enumerate(sys.argv[1:]):
    if a == "--bin" and i + 2 < len(sys.argv):
        bin_path = Path(sys.argv[i + 2])
if bin_path is None:
    cand = ROOT / "bin/bloodx"
    if cand.exists() and os.access(cand, os.X_OK):
        bin_path = cand
if bin_path is None or not bin_path.exists():
    skipped += 1
    print("  SKIP  v084_live_binary_p0_smoke (bin/bloodx absent in sandbox)")
else:
    r = subprocess.run([str(bin_path), "version"], capture_output=True, text=True, timeout=10)
    check("v084_live_binary_p0_smoke", r.returncode == 0 and pkg_v in r.stdout, r.stdout + r.stderr)

print(f"\nRESULT: {passed} passed, {failed} failed, {skipped} skipped")
sys.exit(1 if failed else 0)
