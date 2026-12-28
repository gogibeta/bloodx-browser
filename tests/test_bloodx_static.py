#!/usr/bin/env python3
"""BloodX static invariants — runnable without the Blood toolchain.

Verifies the rename (binary/MCP/env/data-bx-id), native-first routing
(BloodX engine primary, CDP only optional fallback), identity surfacing,
and basic source sanity. Live behavior still requires `blood check`,
`blood test`, and a rebuild on a host with the Blood v0.0.25 toolchain.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FAILURES = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def read(rel):
    return (ROOT / rel).read_text()


blood_files = sorted(ROOT.glob("engine/*.blood")) + sorted(ROOT.glob("controller/*.blood")) + sorted(ROOT.glob("cdp/*.blood"))
all_blood = "\n".join(p.read_text() for p in blood_files)

# Rename: binary, MCP server, usage, bench, doctor/health
check("bin/ not tracked stale binary (build output ignored)", "bin/" in (ROOT / ".gitignore").read_text())
check("bin/molipanda-blood gone", not (ROOT / "bin/molipanda-blood").exists())
check("mcp serverInfo bloodx 0.11.0", '"name\\":\\"bloodx\\",\\"version\\":\\"0.11.0\\"' in read("controller/mcp.blood"))
check("no molipanda-blood in blood sources except UA guard",
      all_blood.count("molipanda-blood") == 1 and 'contains("molipanda-blood")' in all_blood)
check("usage bloodx", "bloodx 0.11.0" in read("controller/main.blood"))
check("bench bloodx", "bloodx-0.11.0" in read("controller/suite.blood"))

# Env: BLOODX_* primary, MOLIPANDA_* fallback
for primary, legacy in [
    ("BLOODX_CDP_FALLBACK", "MOLIPANDA_CDP_FALLBACK"),
    ("BLOODX_STEALTH_CDP", "MOLIPANDA_STEALTH_CDP"),
    ("BLOODX_MODE", "MOLIPANDA_MODE"),
    ("BLOODX_TIMEZONE", "MOLIPANDA_TIMEZONE"),
    ("BLOODX_CORES", "MOLIPANDA_CORES"),
]:
    check(f"env {primary} + legacy {legacy}", primary in all_blood and legacy in all_blood)
check("env_bloodx helper", "pub fn env_bloodx(" in read("controller/tz.blood"))
check("tz cache bloodx + legacy", ".cache/bloodx/tz_cache.json" in all_blood and ".cache/molipanda/tz_cache.json" in all_blood)

# Snapshot refs
check("data-bx-id producer", "setAttribute('data-bx-id'" in all_blood)
check("data-bx-id resolver + legacy fallback",
      '[data-bx-id=\\"$inner\\"],[data-mp-id=\\"$inner\\"]' in read("engine/snapshot.blood"))

# Native-first architecture
check("engine native module", (ROOT / "engine/native.blood").is_file())
check("controller native dispatch", (ROOT / "controller/native.blood").is_file())
check("engine caps []", "caps: []" in read("engine/package.blood"))
for sym in ["native_extract", "extract_js_lite", "build_http_request", "parse_http_response", "decode_chunked"]:
    check(f"engine native {sym}", f"pub fn {sym}(" in read("engine/native.blood"))
for sym in ["native_fetch", "native_navigate", "dispatch_native_tool", "native_health_json"]:
    check(f"controller native {sym}", f"pub fn {sym}(" in read("controller/native.blood"))
check("router Native/CdpFallback, no tiers",
      "ActiveTier.Native" in all_blood and "ActiveTier.CdpFallback" in all_blood
      and "Tier1Native" not in all_blood and "Tier3Fallback" not in all_blood)
check("route_tool native-first", "pub fn route_tool(" in read("engine/router.blood"))
check("should_escalate reactive", "pub fn should_escalate(" in read("engine/router.blood"))
check("classify_fallback_url google/challenge", "pub fn classify_fallback_url(" in read("engine/router.blood"))
check("teardown plan + client teardown",
      "pub fn plan_teardown(" in read("engine/router.blood")
      and "pub fn teardown_fallback_client(" in read("controller/mcp.blood"))
check("fallback labeled cdp_fallback", '"cdp_fallback"' in all_blood)
check("honest native https limit", "NATIVE_TLS_UNAVAILABLE" in all_blood)
check("honest fallback-required", "FALLBACK_REQUIRED" in all_blood)
check("no Lightpanda tier in blood sources",
      "Lightpanda" not in all_blood.replace('contains("Lightpanda")', "").replace("not Lightpanda/Chromium tiers", ""))

# Identity coherence surfacing
for sym in ["coherent_cores", "with_host_cores", "coherence_gaps"]:
    check(f"identity {sym}", f"pub fn {sym}(" in read("engine/identity.blood"))
check("host core count", "pub fn host_core_count(" in read("controller/tz.blood"))
for field in ["host_cores", "profile_cores", "live_cores", "cores_match",
              "live_voices", "live_fonts_detected", "identity_gaps"]:
    check(f"health surfaces {field}", field in all_blood)

# Versions aligned
for pkg in ["engine/package.blood", "cdp/package.blood", "controller/package.blood"]:
    check(f"{pkg} 0.11.0", 'version: "0.11.0"' in read(pkg))

# Docs/scripts/harness rename
readme = read("README.md")
check("readme BloodX native primary", "# BloodX Browser" in readme[:200] and "optional" in readme.lower())
check("readme env table", "BLOODX_CDP_FALLBACK" in readme and "BLOODX_MODE" in readme)
check("readme clean", "experimental" not in readme.lower() and "provenance" not in readme.lower())
check("readme 78 tools", "78 tools" in readme)
check("fallback script", (ROOT / "scripts/launch-cdp-fallback.sh").is_file()
      and not (ROOT / "scripts/launch-engines.sh").exists())
check("harness bin bloodx", '"bin" / "bloodx"' in read("tests/run_1000_tests.py"))

# Gemini v0.4 cherry-picks folded onto local structure (dom/js/context,
# identity catalogs+audit, package.lock); runtime/ NOT imported.
for mod in ["engine/dom.blood", "engine/js.blood", "engine/context.blood"]:
    check(f"{mod} exists", (ROOT / mod).is_file())
    src = read(mod)
    check(f"{mod} pure (no Net cap)", "std.sys.Net" not in src and "needs {" not in src)
for sym in ["parse_html_dom", "query_selector_id", "dom_compact_snapshot",
            "extract_google_serp", "document_text"]:
    check(f"dom {sym}", f"pub fn {sym}(" in read("engine/dom.blood"))
check("dom no duplicate wildcard_match", "fn wildcard_match(" not in read("engine/dom.blood")
      and "pub fn wildcard_match(" in read("engine/router.blood"))
check("snapshot keeps compact_snapshot", "pub fn compact_snapshot(" in read("engine/snapshot.blood"))
for sym in ["js_eval", "js_run_document_scripts", "js_realm_new"]:
    check(f"js {sym}", f"pub fn {sym}(" in read("engine/js.blood"))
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
check("identity host-core coherence kept",
      "pub fn coherent_cores(" in read("engine/identity.blood")
      and "pub fn coherence_gaps(" in read("engine/identity.blood"))
lock = read("package.lock") if (ROOT / "package.lock").is_file() else ""
check("package.lock html+http+tls+jsonrpc pinned v0.0.25",
      'name: "html"' in lock and 'name: "http"' in lock and 'name: "tls"' in lock and 'name: "jsonrpc"' in lock
      and lock.count('ref: "refs/tags/v0.0.25"') >= 3)

# Brace balance per .blood file: scanner aware of // comments, string
# escapes, and ${...} interpolation nesting inside strings.
def brace_delta(src):
    depth = 0
    i = 0
    n = len(src)
    # stack entries: "code" or ("str", interp_depth_at_entry)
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
        else:  # interp: code until matching } at entry depth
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


for p in blood_files:
    delta, stack_len = brace_delta(p.read_text())
    check(f"braces {p.relative_to(ROOT)}", delta == 0 and stack_len == 1,
          f"delta={delta} stack={stack_len}")

# Blood unit test count (static; execution needs toolchain)
n_tests = all_blood.count('\ntest "')
check("blood unit tests >= 37", n_tests >= 37, f"found {n_tests}")
print(f"blood unit test blocks: {n_tests}")

# Health-surface JS syntax via node when available
m = re.search(r'cdp_evaluate_str\(mut client, "(new Promise\(res=>.*?)"\)\?', read("controller/mcp.blood"), re.S)
check("health JS found", m is not None)
if m:
    js = m.group(1).replace('\\"', '"').replace("\\\\", "\\")
    try:
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(js)
            tmp = f.name
        r = subprocess.run(["node", "--check", tmp], text=True,
                           capture_output=True, timeout=10)
        check("health JS syntax (node --check)", r.returncode == 0, r.stderr[:200])
    except FileNotFoundError:
        print("SKIP health JS syntax (no node)")

print(f"\n{len(FAILURES)} failures" if FAILURES else "\nall static checks passed")
sys.exit(1 if FAILURES else 0)
