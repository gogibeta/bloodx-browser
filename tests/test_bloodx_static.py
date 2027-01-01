#!/usr/bin/env python3
"""BloodX static invariants — runnable without the Blood toolchain.

Verifies the 100% pure-Blood native architecture (native opt-in CDP/WebDriver/BiDi/PDF,
zero external Chromium/deps), identity surfacing, Maglev fork-isolation, and source sanity.
"""
import pathlib
import re
import sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
FAILURES = []
def check(name, cond, detail=""):
 print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
 if not cond:
  FAILURES.append(name)
def read(rel):
 return (ROOT / rel).read_text()
blood_files = sorted(ROOT.glob("engine/*.blood")) + sorted(ROOT.glob("controller/*.blood")) + sorted(ROOT.glob("v8bridge/*.blood"))
all_blood = "\n".join(p.read_text() for p in blood_files)
_ver_m = re.search(r'version:\s*"([0-9]+\.[0-9]+\.[0-9]+)"', read("controller/package.blood"))
CANON_VER = _ver_m.group(1) if _ver_m else ""
check("canonical version parsed from controller/package.blood (semver)", bool(re.fullmatch(r"\d+\.\d+\.\d+", CANON_VER)), f"got={CANON_VER!r}")
check("bin/ not tracked stale binary (build output ignored)", "bin/" in (ROOT / ".gitignore").read_text())
check("bin/molipanda-blood gone", not (ROOT / "bin/molipanda-blood").exists())
check(f"mcp serverInfo bloodx {CANON_VER}", f'"name\\":\\"bloodx\\",\\"version\\":\\"{CANON_VER}\\"' in read("controller/mcp.blood"))
check("no molipanda-blood in blood sources except UA guard",
   all_blood.count("molipanda-blood") == 1 and 'contains("molipanda-blood")' in all_blood)
check(f"usage bloodx {CANON_VER}", f"bloodx {CANON_VER}" in read("controller/main.blood"))
check(f"bench bloodx {CANON_VER}", f"bloodx-{CANON_VER}" in read("controller/suite.blood"))
check(f"health version {CANON_VER}", f'"version\\":\\"{CANON_VER}\\"' in read("controller/native.blood"))
check(f"server version {CANON_VER}", f'"version\\":\\"{CANON_VER}\\"' in read("controller/server.blood") and f"v{CANON_VER}" in read("controller/server.blood"))
check(f"install.sh VERSION={CANON_VER}", f'VERSION="{CANON_VER}"' in read("install.sh"))
check(f"scripts/release.sh VERSION={CANON_VER}", f'VERSION="${{1:-{CANON_VER}}}"' in read("scripts/release.sh"))
check(f"engine/package.blood {CANON_VER}", f'version: "{CANON_VER}"' in read("engine/package.blood"))
check(f"v8bridge/package.blood {CANON_VER}", f'version: "{CANON_VER}"' in read("v8bridge/package.blood"))
check(f"README installer version {CANON_VER}", f"prints the installer version (`{CANON_VER}`)" in read("README.md"))
check("cdp/ directory removed", not (ROOT / "cdp").exists())
check("controller/scrape.blood removed", not (ROOT / "controller/scrape.blood").exists())
check("scripts/launch-cdp-fallback.sh removed", not (ROOT / "scripts/launch-cdp-fallback.sh").exists())
check("workspace.blood has no cdp member", '"cdp"' not in read("workspace.blood"))
check("no BLOODX_CDP_FALLBACK in blood sources", "BLOODX_CDP_FALLBACK" not in all_blood)
check("no BLOODX_STEALTH_CDP in blood sources", "BLOODX_STEALTH_CDP" not in all_blood)
check("no ActiveTier.CdpFallback in blood sources", "ActiveTier.CdpFallback" not in all_blood)
check("no cdp_fallback in blood sources", '"cdp_fallback"' not in all_blood)
check("no FALLBACK_REQUIRED in blood sources", "FALLBACK_REQUIRED" not in all_blood)
check("no Lightpanda tier in blood sources",
   "Lightpanda" not in all_blood.replace('contains("Lightpanda")', ""))
for primary, legacy in [
 ("BLOODX_TIMEZONE", "MOLIPANDA_TIMEZONE"),
 ("BLOODX_CORES", "MOLIPANDA_CORES"),
]:
 check(f"env {primary} + legacy {legacy}", primary in all_blood and legacy in all_blood)
check("env_bloodx helper", "pub fn env_bloodx(" in read("controller/tz.blood"))
check("tz cache bloodx + legacy", ".cache/bloodx/tz_cache.json" in all_blood and ".cache/molipanda/tz_cache.json" in all_blood)
check("data-bx-id resolver + legacy compat",
   '[data-bx-id=\\"$inner\\"],[data-mp-id=\\"$inner\\"]' in read("engine/snapshot.blood"))
check("engine native module", (ROOT / "engine/native.blood").is_file())
check("controller native dispatch", (ROOT / "controller/native.blood").is_file())
check("engine caps []", "caps: []" in read("engine/package.blood"))
for sym in ["native_extract", "extract_js_lite", "build_http_request", "parse_http_response", "decode_chunked"]:
 check(f"engine native {sym}", f"pub fn {sym}(" in read("engine/native.blood"))
for sym in ["native_fetch", "native_navigate", "dispatch_native_tool", "native_health_json"]:
 check(f"controller native {sym}", f"pub fn {sym}(" in read("controller/native.blood"))
check("router Native-only",
   "ActiveTier.Native" in all_blood and "Tier1Native" not in all_blood and "Tier3Fallback" not in all_blood)
check("maglev fork isolation present",
   "pub fn v8_fork(" in read("v8bridge/embed.blood") and "pub fn v8_wait_child(" in read("v8bridge/embed.blood"))
for sym in ["coherent_cores", "with_host_cores", "coherence_gaps"]:
 check(f"identity {sym}", f"pub fn {sym}(" in read("engine/identity.blood"))
check("host core count", "pub fn host_core_count(" in read("controller/tz.blood"))
for field in ["host_cores", "profile_cores", "cores_match", "js_jit", "js_jit_wx", "js_jit_fallbacks"]:
 check(f"health/doctor surfaces {field}", field in all_blood)
check("engine/package.blood present", (ROOT / "engine/package.blood").is_file())
check(f"controller/package.blood {CANON_VER}", f'version: "{CANON_VER}"' in read("controller/package.blood"))
readme = read("README.md")
check("readme BloodX native", "# BloodX Browser" in readme[:200])
check("readme no CDP fallback", "BLOODX_CDP_FALLBACK" not in readme and "launch-cdp-fallback" not in readme)
check("readme clean", "provenance" not in readme.lower())
_mtools = int(re.search(r"pub fn count_mcp_tools\(\) -> u64 \{\s*(\d+)", read("controller/mcp.blood")).group(1))
check(f"readme {_mtools} tools", f"{_mtools} tools" in readme)
check("native-CDP guard: controller/devtools.blood + pure engine/ws.blood & engine/pdf.blood + DEVTOOLS_PARITY.md",
   (ROOT / "controller/devtools.blood").is_file() and (ROOT / "engine/ws.blood").is_file() and (ROOT / "engine/pdf.blood").is_file() and (ROOT / "DEVTOOLS_PARITY.md").is_file() and "needs {" not in read("engine/ws.blood") and "needs {" not in read("engine/pdf.blood"))
check("readme WSL2 section", "## Installer & WSL2 Notes" in readme and "wsl.exe" in readme)
bad_nav = [p.name for p in sorted((ROOT / "scripts").glob("test_v0*_regressions.py")) if ', "navigate"' in p.read_text(encoding="utf-8")]
check("regression scripts use goto not navigate", not bad_nav, f"found navigate in {bad_nav}")
bad_jit = [p.name for p in sorted((ROOT / "scripts").glob("test_v0*_regressions.py")) if '"js_jit_default"' in p.read_text(encoding="utf-8")]
check("regression scripts use js_jit not js_jit_default", not bad_jit, f"found js_jit_default in {bad_jit}")
for mod in ["engine/dom.blood", "engine/context.blood"]:
 check(f"{mod} exists", (ROOT / mod).is_file())
 src = read(mod)
 check(f"{mod} pure (no Net cap)", "std.sys.Net" not in src and "needs {" not in src)
for sym in ["parse_html_dom", "query_selector_id", "dom_compact_snapshot",
   "extract_google_serp", "document_text"]:
 check(f"dom {sym}", f"pub fn {sym}(" in read("engine/dom.blood"))
check("dom no duplicate wildcard_match", "fn wildcard_match(" not in read("engine/dom.blood")
   and "pub fn wildcard_match(" in read("engine/router.blood"))
check("snapshot keeps compact_snapshot", "pub fn compact_snapshot(" in read("engine/snapshot.blood"))
check("js no fake canvas/audio hashes", "canvas_hash" not in all_blood and "audio_hash" not in all_blood)
for sym in ["engine_new", "create_isolated_context", "dispose_context",
   "context_load_html", "context_set_cookie", "compact_background_contexts"]:
 check(f"context {sym}", f"pub fn {sym}(" in read("engine/context.blood"))
check("context uses router ActiveTier, no EngineTier",
   "ActiveTier.Native" in read("engine/context.blood") and "EngineTier" not in all_blood)
check("no runtime/ import", not (ROOT / "runtime").exists())
for sym in ["linux_desktop_fonts", "linux_desktop_voices", "chrome_standard_plugins",
   "ua_contains_leak", "audit_identity_leaks"]:
 check(f"identity {sym}", f"pub fn {sym}(" in read("engine/identity.blood"))
lock = read("package.lock") if (ROOT / "package.lock").is_file() else ""
check("package.lock html+http+tls+jsonrpc pinned v0.0.25",
   'name: "html"' in lock and 'name: "http"' in lock and 'name: "tls"' in lock and 'name: "jsonrpc"' in lock
   and lock.count('ref: "refs/tags/v0.0.25"') >= 3)
def brace_delta(src):
 depth = 0
 i = 0
 n = len(src)
 stack = ["code"]
 while i < n:
  c = src[i]
  top = stack[-1]
  if top == "code":
   if src.startswith("//", i):
    j = src.find("\n", i)
    i = n if j < 0 else j
    continue
   if c == '"':
    stack.append("str")
   elif c == "{":
    depth += 1
   elif c == "}":
    depth -= 1
   i += 1
  elif top == "str":
   if c == "\\":
    i += 2
    continue
   if src.startswith("${", i):
    stack.append(("interp", depth))
    depth += 1
    i += 2
    continue
   if c == '"':
    stack.pop()
   i += 1
  else:
   if src.startswith("//", i):
    j = src.find("\n", i)
    i = n if j < 0 else j
    continue
   if c == '"':
    stack.append("str")
    i += 1
    continue
   if c == "{":
    depth += 1
   elif c == "}":
    depth -= 1
    if depth == top[1]:
     stack.pop()
     i += 1
     continue
   i += 1
 return depth, len(stack)
for p in [f for f in blood_files if f.name != "web_bootstrap.blood"]:
 delta, stack_len = brace_delta(p.read_text())
 check(f"braces {p.relative_to(ROOT)}", delta == 0 and stack_len == 1,
     f"delta={delta} stack={stack_len}")
bad_tabs_shape = [
 p.name for p in sorted((ROOT / "scripts").glob("test_v0*.py"))
 if any(('.get("tabs"' in ln or '["tabs"]' in ln) and 'isinstance' not in ln for ln in p.read_text(encoding="utf-8").splitlines())
]
check("regression scripts parse tabs as JSON list (no .get('tabs'))", not bad_tabs_shape, f"bad={bad_tabs_shape}")
cn_src = (ROOT / "controller" / "native.blood").read_text(encoding="utf-8")
ed_src = (ROOT / "engine" / "dom.blood").read_text(encoding="utf-8")
check("v0.77 native:1209 byte-wise <!-- check (no low[lt..lt + 4])",
   "low[lt..lt + 4]" not in cn_src and "low.byte(lt + 1) == 33 && low.byte(lt + 2) == 45 && low.byte(lt + 3) == 45" in cn_src)
check("v0.77 native:85/497/2938 + dom:528 UTF-8 boundary-safe",
   "rest[0..1]" not in cn_src and "p[i..i + 1]" not in cn_src and "md[0..max_c]" not in cn_src and "lbl[0..80]" not in ed_src
   and "md.floor_char_boundary(max_c)" in cn_src and "lbl.floor_char_boundary(80)" in ed_src)
bad_utf8_slices = [
 f"{p.relative_to(ROOT)}:{ln_no}"
 for p in blood_files if p.name != "web_bootstrap.blood"
 for ln_no, ln in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
 if re.search(r'\b(low|html|raw_html|md|lbl|rest|p|s|text)\s*\[\s*0\s*\.\.\s*[0-9]+\s*\]', ln)
 or re.search(r'\b(low|html|raw_html|md|lbl|rest|p)\s*\[\s*([a-z_]+)\s*\.\.\s*\2\s*\+\s*[0-9]+\s*\]', ln)
]
check("v0.77 zero unchecked fixed-offset UTF-8 string slices", not bad_utf8_slices, f"bad={bad_utf8_slices}")

test_py_files = sorted((ROOT / "scripts").glob("test_v0*.py")) + [ROOT / "tests" / "test_bloodx_static.py"]
bad_ver_lits = [str(p.relative_to(ROOT)) for p in test_py_files if CANON_VER in p.read_text(encoding="utf-8")]
check("v0.79 meta-guard: zero hardcoded CANON_VER literals in tests", not bad_ver_lits, f"hardcoded={bad_ver_lits}")
rat_txt = read("scripts/run_all_tests.sh")
disk_regs = sorted(p.name for p in (ROOT / "scripts").glob("test_v0*_regressions.py"))
reg_in_sh = sorted(set(re.findall(r"test_v0\d+_regressions\.py", rat_txt)))
check("v0.79 meta-guard: run_all_tests.sh == disk regression files (1:1)", disk_regs == reg_in_sh,
   f"missing={sorted(set(disk_regs)-set(reg_in_sh))} extra={sorted(set(reg_in_sh)-set(disk_regs))}")
excl_cnt = len([n for n in disk_regs if n != "test_v043_regressions.py"])
max_min = max(int(n[6:9]) for n in disk_regs)
check("v0.79 meta-guard: README regression range & count match disk",
   f"v0.15–v0.{max_min}" in readme and f"`{excl_cnt}` files" in readme,
   f"expect v0.15–v0.{max_min} / `{excl_cnt}` files")

import importlib.util as _ilu
_sp80 = _ilu.spec_from_file_location("_t80", ROOT / "scripts" / "test_v080_regressions.py")
_m80 = _ilu.module_from_spec(_sp80); _sp80.loader.exec_module(_m80)
all_test_py = sorted((ROOT / "scripts").glob("test_v0*_regressions.py")) + sorted((ROOT / "tests").glob("*.py"))
_ast_errs = [e for _tp in all_test_py for e in _m80.lint_py_source(str(_tp.relative_to(ROOT)), _tp.read_text(encoding="utf-8"), path=_tp)]
_syn_undef = [e for e in _ast_errs if ":syntax:" in e or ":undef:" in e]
_stray_e = [e for e in _ast_errs if ":stray_f:" in e or ":uninterp_V" in e]
check("v0.80 meta-guard: py_compile + AST undefined-name lint all tests", not _syn_undef, f"errs={_syn_undef[:5]}")
check("v0.80 meta-guard: zero stray f-string/conversion artifacts in tests", not _stray_e, f"stray={_stray_e[:5]}")

res_src = read("engine/resources.blood")
check("v0.86 engine/resources.blood pure (zero std.sys/std.net/std.io)",
   "std.sys." not in res_src and "std.net." not in res_src and "std.io." not in res_src)
n_tests = all_blood.count('\ntest "')
check("blood unit tests >= 50", n_tests >= 50, f"found {n_tests}")
print(f"blood unit test blocks: {n_tests}")
print(f"\n{len(FAILURES)} failures" if FAILURES else "\nall static checks passed")
sys.exit(1 if FAILURES else 0)
