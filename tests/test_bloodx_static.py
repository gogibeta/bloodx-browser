#!/usr/bin/env python3
"""BloodX static invariants — runnable without the Blood toolchain.

Verifies the 100% pure-Blood native-only architecture (zero CDP / zero external
browser), identity surfacing, Maglev fork-isolation, and source sanity.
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

# Single-source-of-truth version alignment across binary, packages, installer, release script, server, and README
_ver_m = re.search(r'version:\s*"([0-9]+\.[0-9]+\.[0-9]+)"', read("controller/package.blood"))
CANON_VER = _ver_m.group(1) if _ver_m else ""
check("canonical version parsed from controller/package.blood (0.73.0)", CANON_VER == "0.73.0", f"got={CANON_VER!r}")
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

# Zero CDP / zero external browser invariants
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

# Env: BLOODX_* primary, MOLIPANDA_* legacy compat for timezone/cores
for primary, legacy in [
    ("BLOODX_TIMEZONE", "MOLIPANDA_TIMEZONE"),
    ("BLOODX_CORES", "MOLIPANDA_CORES"),
]:
    check(f"env {primary} + legacy {legacy}", primary in all_blood and legacy in all_blood)
check("env_bloodx helper", "pub fn env_bloodx(" in read("controller/tz.blood"))
check("tz cache bloodx + legacy", ".cache/bloodx/tz_cache.json" in all_blood and ".cache/molipanda/tz_cache.json" in all_blood)

# Snapshot refs
check("data-bx-id resolver + legacy compat",
      '[data-bx-id=\\"$inner\\"],[data-mp-id=\\"$inner\\"]' in read("engine/snapshot.blood"))

# Native-only architecture & Maglev isolation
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

# Identity coherence surfacing
for sym in ["coherent_cores", "with_host_cores", "coherence_gaps"]:
    check(f"identity {sym}", f"pub fn {sym}(" in read("engine/identity.blood"))
check("host core count", "pub fn host_core_count(" in read("controller/tz.blood"))
for field in ["host_cores", "profile_cores", "cores_match", "js_jit", "js_jit_wx", "js_jit_fallbacks"]:
    check(f"health/doctor surfaces {field}", field in all_blood)

# Package versions
check("engine/package.blood present", (ROOT / "engine/package.blood").is_file())
check(f"controller/package.blood {CANON_VER}", f'version: "{CANON_VER}"' in read("controller/package.blood"))

# Docs hygiene
readme = read("README.md")
check("readme BloodX native", "# BloodX Browser" in readme[:200])
check("readme no CDP fallback", "BLOODX_CDP_FALLBACK" not in readme and "launch-cdp-fallback" not in readme)
check("readme clean", "provenance" not in readme.lower())
check("readme 83 tools", "83 tools" in readme)
check("readme WSL2 section", "## Installer & WSL2 Notes" in readme and "wsl.exe" in readme)
bad_nav = [p.name for p in sorted((ROOT / "scripts").glob("test_v0*_regressions.py")) if ', "navigate"' in p.read_text(encoding="utf-8")]
check("regression scripts use goto not navigate", not bad_nav, f"found navigate in {bad_nav}")
bad_jit = [p.name for p in sorted((ROOT / "scripts").glob("test_v0*_regressions.py")) if '"js_jit_default"' in p.read_text(encoding="utf-8")]
check("regression scripts use js_jit not js_jit_default", not bad_jit, f"found js_jit_default in {bad_jit}")

# Pure engine modules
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

# Brace balance per .blood file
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

n_tests = all_blood.count('\ntest "')
check("blood unit tests >= 50", n_tests >= 50, f"found {n_tests}")
print(f"blood unit test blocks: {n_tests}")

print(f"\n{len(FAILURES)} failures" if FAILURES else "\nall static checks passed")
sys.exit(1 if FAILURES else 0)
