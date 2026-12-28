# BloodX v0.4.0 — Native Blood Engine + Optional CDP Fallback

**BloodX is a browser engine written in Blood** (based on moli identity
logic plus Camoucat/Cloak/aicontrol lessons), aiming faster and lighter
than a bundled-Chromium stack: no external browser process on the primary
path, compiler-enforced `caps: []` pure engine crate, sealed coherent
identity, JS-lite script-state extraction, and 56 MCP tools.

External CDP is an **optional fallback only** — clearly labeled
`cdp_fallback` in every result — for https transport until native TLS
lands, JS execution, media, challenge pages, and interactive tools.
It is not the engine, and there are no Lightpanda/Chromium "tiers".

> Renamed from molipanda-blood (v0.3.0) to **BloodX** (v0.4.0): binary
> `bloodx`, MCP server `bloodx`, env `BLOODX_*` (legacy `MOLIPANDA_*`
> still accepted as fallback), snapshot refs `data-bx-id` (legacy
> `data-mp-id` refs still resolve). Upstream MoliPanda/moli references
> below are provenance, not this product's name.

> **Status: experimental.** Linux x86-64. Native https/TLS/DNS and full JS
> rendering are not done yet; CDP fallback covers them. No captcha solver.

## MCP usage

```json
{"mcpServers":{"bloodx":{"command":"./bin/bloodx","args":["mcp"],
"env":{"BLOODX_CDP_FALLBACK":"127.0.0.1:9223"}}}}
```

56 tools: navigation/snapshot/click/type/evaluate/screenshot/network/cookies/
tabs/health plus Context.dev-compatible `scrape*` (see Scrape below).

## Architecture

```text
bloodx/
├── workspace.blood          # Blood v0.0.25 workspace: engine, cdp, controller
├── package.lock             # Pinned pkg/html + pkg/jsonrpc (v0.0.25)
├── engine/                  # BloodX ENGINE — native Blood, caps: [] (ZERO I/O)
│   ├── package.blood
│   ├── native.blood         # URL/HTTP parse, coherent request build, chunked
│   │                        #   decode, JS-lite (__NEXT_DATA__/JSON-LD/noscript/
│   │                        #   meta), native page model + fallback decision
│   ├── identity.blood       # Sealed-before-script IdentityProfile, host-core
│   │                        #   coherence, voices/fonts gap surfacing,
│   │                        #   font/voice/plugin catalogs, UA leak audit
│   ├── dom.blood            # HTML parser -> node arena, selector matcher,
│   │                        #   [@N]/[eN] snapshot, SERP/table extract
│   ├── js.blood             # Bounded JS micro-VM subset (identity reads,
│   │                        #   innerHTML hydration, localStorage, arith)
│   ├── context.blood        # Isolated contexts, <=16 backpressure,
│   │                        #   bounded history/network/console rings
│   ├── snapshot.blood       # DOM extract (text/markdown/links/forms/tables),
│   │                        #   compact snapshot, @N/[eN] -> data-bx-id refs
│   ├── challenge.blood      # Challenge classifier (CF/Turnstile/DataDome/
│   │                        #   Akamai/PX/hCaptcha/reCAPTCHA/Google sorry)
│   ├── humanize.blood       # Bezier mouse, 125 Hz coalescing, wheel ticks,
│   │                        #   digit-stays-digit typing
│   └── router.blood         # Native-first routing, reactive escalation,
│                            #   single-path residency, teardown, tab pool
├── controller/              # BloodX Controller — CLI + 56-tool MCP stdio
│   ├── package.blood
│   ├── native.blood         # PRIMARY: native fetch transport + native tools
│   ├── mcp.blood            # Session, routing/pending-switch, fallback tools,
│   │                        #   identity apply, health surfacing
│   ├── tz.blood             # BLOODX_*/MOLIPANDA_* env, host cores, timezone
│   ├── suite.blood          # doctor, native bench, native-first 40-site suite
│   ├── scrape.blood         # Context.dev-compatible scrape/network tools
│   └── main.blood           # CLI: mcp | doctor | bench | suite [N] | goto | identity
├── cdp/                     # OPTIONAL CDP Fallback Adapter (pure-Blood
│   ├── package.blood        #   RFC 6455 WebSocket + CDP JSON-RPC client)
│   ├── ws.blood
│   └── client.blood         # Isolated BrowserContext lifecycle/teardown
├── scripts/
│   └── launch-cdp-fallback.sh  # Optional Chromium-class fallback launcher
├── tests/
│   ├── run_1000_tests.py    # >=1,000-execution harness (needs engines)
│   ├── compare_context_dev.py # BloodX vs Context.dev same-payload harness
│   └── test_bloodx_static.py# Static rename/routing invariants (no toolchain)
├── docs/
│   ├── BLOOD-RESEARCH.md    # Historical Blood language research
│   └── archive/             # Archived agent context packs
└── .gitignore               # bin/, evidence/, logs, __pycache__ (build output)
```

## Native vs fallback — honest limits

| Capability | Native BloodX engine (primary) | CDP fallback (optional) |
|---|---|---|
| DOM/text/markdown/links/forms/tables/snapshot | ✅ pure Blood | ✅ live DOM |
| JS-lite: `__NEXT_DATA__`, JSON-LD, noscript, meta | ✅ static extraction | n/a |
| JS execution / SPA hydration | ⚠️ bounded micro-VM module (`engine/js.blood` + `dom.blood`/`context.blood`, wired into native navigate (context_load_html hydration) + native `evaluate`; routing still escalates https/challenge/interactive) | ✅ real engine |
| `http://` IP/localhost, `data:`, `about:` | ✅ native socket fetch | ✅ |
| `https://`, hostname DNS | ❌ pending verified Blood TLS/DNS (`pkg/http` spike) | ✅ |
| Google/CF/challenge/thin/JS-shell pages | classify + escalate once | ✅ auto in-browser only, no solver |
| Click/type/screenshot/cookies/network body | `FALLBACK_REQUIRED` | ✅ |
| Identity (UA/platform/TZ/locale/screen/cores) | sealed profile, host cores | applied via CDP + live gaps surfaced |
| Voices/fonts | profile surfaced, live = `null` (not faked) | measured live, gaps reported |

Routing (`smart_goto`, Auto mode): native first; pre-escalate only
Google Search/Sorry/accounts/maps, challenge-vendor hosts, and heavy
media; reactively escalate once on classified challenge, thin page
(<100 chars), thin JS shell (<300 chars, ≥3 scripts), HTTP 403/429/503,
or native transport limits (https/DNS/encoding). Geo-splash is
dismissed, not escalated. After a fallback page, the next ordinary
`smart_goto` auto-demotes: fallback context disposed, client closed,
native resumes (single-path residency). If no fallback is reachable,
the native result/error is returned honestly with `escalation_failed`.

Modes (`BLOODX_MODE` / `switch_engine`): `auto` (native-first),
`native` (BloodX engine only, never external CDP), `fallback`
(external CDP only).

## Environment

| Variable | Meaning | Legacy fallback |
|---|---|---|
| `BLOODX_CDP_FALLBACK` | Optional CDP fallback `host:port` (default probe `127.0.0.1:9223`) | `BLOODX_STEALTH_CDP`, `BLOODX_TIER3_CDP`, `MOLIPANDA_CDP_FALLBACK`, `MOLIPANDA_STEALTH_CDP`, `MOLIPANDA_TIER3_CDP`, deprecated `BLOODX_ENGINE_CDP`/`MOLIPANDA_ENGINE_CDP` |
| `BLOODX_MODE` | `auto` \| `native` \| `fallback` | `MOLIPANDA_MODE` |
| `BLOODX_TIMEZONE` | Identity timezone (else `TZ`, cache, `/etc/timezone`) | `MOLIPANDA_TIMEZONE` |
| `BLOODX_CORES` | Profile `hardwareConcurrency` override (remote fallback host) | `MOLIPANDA_CORES` |

Timezone cache: `~/.cache/bloodx/tz_cache.json` (legacy
`~/.cache/molipanda/tz_cache.json` read as fallback).

## Build & run

Prerequisites: Blood `v0.0.25` toolchain + `clang-19`/`lld-19`
(`BLOOD_CC=clang-19`). No external browser needed for native mode.

```bash
BLOOD_CC=clang-19 blood check --all-errors
BLOOD_CC=clang-19 blood test
BLOOD_CC=clang-19 blood build controller -o bin/bloodx

./bin/bloodx doctor
./bin/bloodx identity
./bin/bloodx bench
./bin/bloodx goto http://127.0.0.1:8000/     # native path
./bin/bloodx mcp                             # MCP server "bloodx"

# Optional CDP fallback (https/JS/challenge/interactive):
scripts/launch-cdp-fallback.sh &             # or any CDP endpoint
BLOODX_CDP_FALLBACK=127.0.0.1:9223 ./bin/bloodx goto https://example.com
BLOODX_CDP_FALLBACK=127.0.0.1:9223 ./bin/bloodx suite 40
BLOODX_MODE=native ./bin/bloodx mcp          # never touch external CDP
```

## Historical evidence (v0.3.0, pre-rename, CDP-only architecture)

The numbers below were measured on the v0.3.0
CDP-controller architecture and are **not** BloodX v0.4.0 native-engine
results. Re-measure same-IP/same-suite after rebuilding with the Blood
toolchain before claiming parity or speed/RAM wins.

- 1,100 executions, 0 failed (22 unit + 120 WS/CDP wire + 170 live-CDP
  failure-injection/SPA/shadow-DOM + 368 MCP-tool + 200 identity/humanize
  + 220 suite/bench/cold-start).
- Live 10-site smoke: 9/0/1, 447 ms median, 2.84 MB controller PSS.
- Controller binary 780 KB, idle PSS 1.12 MB, 12k-row extract 6.0 ms.
- Known blockers then: Moli backend `GLIBC_2.38` vs build VM 2.36;
  sandbox policy denied full live Google/CreepJS/Turnstile batches.

## Deleted dead / fake code (v0.2.0 -> v0.3.0, kept deleted)

- Curl-as-browser transport shim and HTML-regex text extractor.
- Stub MCP handlers (live CDP calls or honest errors instead).
- v0.4.0 adds: no JS fingerprint stubs for voices/fonts/cores — measured
  and surfaced, never forged; no captcha solver defeat.

## Scrape (Context.dev-compatible pattern)

MCP tools: `scrape`, `scrape_batch`, `scrape_markdown/html/screenshot/images/bytes/json/parse/network`.
Same shape as docs.context.dev/scrape: `formats{...}`, `networkParams.urls`
wildcard (`*` only, case-sensitive, full URL, 1-10 patterns), `sharedParams`
{waitFor ms|selector, actions perform/scroll/waitFor/wait max 5, mainContentOnly,
viewport, theme}, `parseParams.rules`, `jsonParams.schema`, `highlightsParams.query`.
Network limits 20 / 2MiB each / 8MiB total; fields url/status/contentType
(omitted if none)/body/encoding; extra `parse_json:true` adds parsed `json`.
Per-format `{requested,success,data,error_code,message}`, `isPartial`,
`metadata`, `actionsApplied`, `cache_metadata`. Unsupported hosted fields
(country/customProxy/profile) are listed in `unsupported_fields`, never faked.
Comparison harness: `tests/compare_context_dev.py` (key via secure connector
helper only, never in env/chat/logs).

## Testing

```bash
python3 tests/test_bloodx_static.py   # no toolchain needed
BLOOD_CC=clang-19 blood test          # Blood unit tests
python3 tests/compare_context_dev.py  # needs Context.dev connector + fallback
./bin/bloodx suite 40                 # 40-site suite (fallback for https)
```

## Limitations & roadmap

Native TLS/DNS, full JS execution/rendering/WebGL, voices/fonts live parity,
and a stealth-grade identity tier are the open gaps vs aicontrol (36/3/1,
CreepJS 13) — BloodX currently 33/1/6, Google 3/3, controller ~1-3.5 MB PSS.
Target: sites >=37/2/1, CreepJS <=13, RAM below MoliPanda, faster median nav.
