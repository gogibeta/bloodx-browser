<div align="center">

# BloodX Browser

[![Platform](https://img.shields.io/badge/platform-Linux%20x86--64%20%7C%20aarch64-blue)](#installation)
[![Blood](https://img.shields.io/badge/Blood-v0.0.25-red)](https://blood-lang.org)
[![MCP tools](https://img.shields.io/badge/MCP-83%20tools-green)](#mcp)
[![Binary](https://img.shields.io/badge/binary-9.8%20MB-orange)](#numbers)
[![Idle RAM](https://img.shields.io/badge/idle%20RAM-~4.5%20MB-brightgreen)](#numbers)

[Quickstart](#quickstart) · [Installation](#installation) · [Commands](#commands) · [MCP](#mcp) · [Scraping](#scraping) · [How it works](#how-it-works) · [Numbers](#numbers) · [Limits](#current-limits)

</div>

```bash
curl -fsSL https://raw.githubusercontent.com/gogibeta/bloodx-browser/main/install.sh | sh
```

**A fast, low-memory headless browser written in [Blood](https://blood-lang.org), built for AI agents.**

BloodX Browser, BloodX Engine, and BloodX MCP are one project: a standalone
native Blood browser engine (HTTPS/TLS with certificate validation, RFC 1952
gzip/DEFLATE, HTML5 DOM, JS engine (closures, Promise, async/await, ES modules, Workers, timers, fetch/XHR, external scripts) with native WebGL 1/2 software
rasterization, composited PNG screenshots, RFC 6265 cookie jar, and live DOM
interaction), a
native-first controller with an optional external CDP fallback, and an MCP
server with 83 tools over stdio or multi-session HTTP.

- **Standalone native engine:** 9.8 MB Linux x86-64 binary, ~4.5 MB idle memory (`PSS`), zero Chromium required for HTTPS/gzip
  fetching, extraction, native WebGL/PNG screenshots, cookies, or interaction.
- **Fast on light and static pages:** native HTTPS fetch + extraction with a
  346 ms median across the 40-site suite (35 PASS / 1 PARTIAL / 4 FAIL, zero environment variables; rerun 35/1/4, median 338 ms); local extraction of 12,000 rows in ~4 ms.
- **Low-token output:** compact snapshots with stable `@N` / `[eN]` element
  refs and `diff` deltas instead of full DOM dumps.
- **One-visit scraping & replay:** Markdown, HTML, PNG screenshot, images,
  structured JSON, network capture, multi-step `run_script` replay, and
  bounded `agent_task` loops.
- **Honest identity & challenge reporting:** one sealed browser profile (user
  agent, client hints, platform, timezone, locale, screen, host cores) applied
  before scripts run, with live gaps reported instead of faked. BloodX
  classifies challenges and does not solve CAPTCHAs.

## Quickstart

Build from source (Linux x86-64):

```bash
git clone https://github.com/gogibeta/bloodx-browser.git
cd bloodx-browser
sh scripts/vendor_v8_blood.sh   # fetch pinned v8-blood into deps/v8-blood
BLOOD_CC=clang-19 blood build controller -o bin/bloodx
./bin/bloodx doctor
```

Fetch a page over native HTTPS (no Chromium required):

```bash
./bin/bloodx goto https://example.com
./bin/bloodx fetch https://example.com --dump markdown
```

Start the MCP server (stdio or multi-session HTTP with interactive Headed Live-View at `/live` and `/api/screenshot.png`):

```bash
./bin/bloodx mcp
./bin/bloodx serve --port 8765
```

## Installation

Requirements:

| Requirement | Notes |
| --- | --- |
| Blood toolchain | v0.0.25 |
| C compiler | `clang-19` and `lld-19`, selected with `BLOOD_CC=clang-19` |
| Operating system | Linux x86-64 (native) and Linux aarch64 (cross-compiled, verified via `qemu-aarch64`); macOS/Windows require native SDK linking |
| CDP endpoint | Optional. Only needed for full V8/Blink execution on heavy JS apps or complex CSS rendering (see [How it works](#how-it-works)) |

Build, verify, or install to `~/.local/bin/bloodx`:

```bash
BLOOD_CC=clang-19 blood check --all-errors
BLOOD_CC=clang-19 blood test
BLOOD_CC=clang-19 blood build controller -o bin/bloodx
./install.sh
./bin/bloodx doctor
```

`doctor` verifies the native engine, identity profile, timezone, host cores,
fallback configuration, and memory use (`PSS`/`RSS`), and prints JSON.

To enable the optional external CDP fallback, point BloodX at any
Chromium-class DevTools endpoint:

```bash
scripts/launch-cdp-fallback.sh &
BLOODX_CDP_FALLBACK=127.0.0.1:9223 ./bin/bloodx goto https://example.com
```

## Commands

| Goal | Command |
| --- | --- |
| Check the install | `./bin/bloodx doctor` |
| Open a page and print JSON | `./bin/bloodx goto <url>` |
| Fetch and dump a format | `./bin/bloodx fetch <url> [--dump markdown\|html\|text\|tree\|json]` |
| Run a bounded agent task | `./bin/bloodx agent "<task>" [--url <url>] [--max-steps N]` |
| Generate MCP client config | `./bin/bloodx integrate <opencode\|rakazo\|claude\|cursor\|all>` |
| Print the sealed identity profile | `./bin/bloodx identity` |
| Run the built-in benchmark | `./bin/bloodx bench` |
| Run the 40-site suite | `./bin/bloodx suite 40` |
| Start MCP stdio server | `./bin/bloodx mcp` |
| Start HTTP multi-session MCP + live-view | `./bin/bloodx serve --port 8765` (or `mcp --port 8765`) |
| Print version | `./bin/bloodx version` |

## MCP

BloodX MCP supports both **stdio** (`bloodx mcp`) and **Streamable HTTP
multi-session** (`bloodx serve --port 8765`, with `POST /mcp`, `DELETE /mcp`,
`Mcp-Session-Id`, `GET /health`, and a live-view dashboard at `GET /`).

Generate client configuration directly:

```bash
./bin/bloodx integrate claude
./bin/bloodx integrate opencode
./bin/bloodx integrate cursor
./bin/bloodx integrate rakazo
```

Or add stdio MCP manually:

```json
{
  "mcpServers": {
    "bloodx": {
      "command": "/path/to/bloodx-browser/bin/bloodx",
      "args": ["mcp"]
    }
  }
}
```

### Tools

83 tools, grouped by job:

**Navigation** — `goto`, `smart_goto`, `back`, `forward`, `reload`,
`tabs`, `new_tab`, `close_tab`, `switch_tab`, `set_tab_freeze_policy`, `freeze_tab`, `unfreeze_tab`, `pin_tab`, `unpin_tab`, `switch_engine`, `wait`,
`viewport`

**Reading a page** — `text`, `markdown`, `html`, `snapshot`, `diff`, `links`,
`images`, `headings`, `forms`, `find`, `table_rows`, `extract`, `screenshot`

**Interacting** — `click`, `type`, `fill`, `press_key`, `scroll`,
`mouse_wheel`, `drag`, `select`, `check`, `upload`, `evaluate`, `init_script`

**State & Cookies** — `cookies`, `import_cookies`, `clear_cookies`,
`save_cookies`, `load_cookies`, `export_storage_state`, `import_local_storage`

**Network & DevTools** — `network_log`, `network_body`, `network_responses`,
`console_logs`, `clear_devtools`, `performance_metrics`

**Scraping** — `scrape`, `scrape_batch`, `scrape_markdown`, `scrape_html`,
`scrape_screenshot`, `scrape_images`, `scrape_bytes`, `scrape_json`,
`scrape_parse`, `scrape_network`, `scrape_structured`

**Automation & Sessions** — `run_script`, `agent_task`, `decide`,
`wait_for_challenge_clear`, `headed_info`, `session_list`

**Status** — `health`, `setup_verify`, `captcha_status`

**Aliases** — `tree` (= `snapshot`), `eval` (= `evaluate`),
`list_tabs` (= `tabs`), `get_cookies` (= `cookies`),
`set_cookie` (= `import_cookies`), `detect_challenge` (= `captcha_status`),
`engine_status` (= `health`), `fast_page_data` (= `extract`)

Element tools accept a CSS selector or a snapshot ref such as `@3` or `[e3]`,
piercing open Shadow DOM and same-origin iframes. Mouse and typing input uses
125 Hz cubic-Bezier paths, native wheel ticks, and realistic key timing.

### Tab Management & Auto-Freeze

BloodX supports **unlimited logical tabs** (metadata-only records; no hard cap or oldest-tab eviction). Background tabs are automatically frozen to keep RAM bounded while preserving tab metadata and session state, and automatically unfrozen/reloaded on `switch_tab`.

**Settings & defaults:**

| Setting | Default | Config JSON key | Env var | CLI flag |
| --- | --- | --- | --- | --- |
| Auto-freeze enabled | `true` | `auto_freeze` | `BLOODX_AUTO_FREEZE` | `--auto-freeze` / `--no-auto-freeze` |
| Resident-count threshold | `6` (`>= 1`) | `auto_freeze_after_tabs` | `BLOODX_AUTO_FREEZE_AFTER_TABS` | `--auto-freeze-after-tabs N` |
| Idle-time threshold (min) | `20` (`0` = disabled) | `auto_freeze_after_minutes` | `BLOODX_AUTO_FREEZE_AFTER_MINUTES` | `--auto-freeze-after-minutes M` |
| Sub-minute idle override (sec) | *(unset)* | `auto_freeze_after_seconds` | `BLOODX_AUTO_FREEZE_AFTER_SECONDS` | `--auto-freeze-after-seconds S` |
| Config file path | `~/.config/bloodx/config.json` | — | `BLOODX_CONFIG` | `--config PATH` |

*(Backward-compatible aliases: `resident_cap`, `BLOODX_RESIDENT_CAP`, `--resident-cap N`.)*

**Precedence** (lowest to highest): built-in defaults (`auto_freeze=true`, `auto_freeze_after_tabs=6`, `auto_freeze_after_minutes=20`) < config file (`$BLOODX_CONFIG` / `$XDG_CONFIG_HOME/bloodx/config.json` / `~/.config/bloodx/config.json` / `--config`) < env vars < CLI flags < runtime MCP `set_tab_freeze_policy`.

**MCP tools:** `set_tab_freeze_policy`, `freeze_tab`, `unfreeze_tab`, `pin_tab`, `unpin_tab`, plus `tabs`/`list_tabs` (returns `id`, `url`, `title`, `active`, `resident`, `frozen`, `pinned`, `discarded`, `last_used`, `last_active_ms`, `context_id` for every logical tab). Pinned tabs are exempt from both count-based and idle-time auto-freeze until unpinned or manually frozen.

**Retained vs. discarded on freeze:** Freezing disposes the tab's DOM arena, isolated context, and active V8 session and trims the heap (`malloc_trim(0)`). Metadata (`url`, `title`, `history`, `scroll_y`, basic input/textarea/select `form_state_json`) and the session cookie jar are retained; in-memory JS closures, timers, WebSockets, and unserialized DOM mutations are discarded and re-fetched on `switch_tab` / `unfreeze_tab`.

**Examples:**

```bash
# CLI: keep 8 tabs resident, freeze idle tabs after 10 minutes
./bin/bloodx mcp --auto-freeze-after-tabs 8 --auto-freeze-after-minutes 10

# CLI: disable auto-freeze (unlimited resident tabs)
./bin/bloodx mcp --no-auto-freeze

# Env: count-only auto-freeze (disable idle-time rule with 0)
BLOODX_AUTO_FREEZE_AFTER_TABS=4 BLOODX_AUTO_FREEZE_AFTER_MINUTES=0 ./bin/bloodx mcp
```

```json
// ~/.config/bloodx/config.json
{"auto_freeze": true, "auto_freeze_after_tabs": 6, "auto_freeze_after_minutes": 20}
```

### Scraping

`scrape` loads a page once and returns every requested format from that
single visit:

```json
{
  "url": "https://example.com",
  "formats": { "markdown": true, "html": true, "network": true },
  "networkParams": { "urls": ["*/api/*"] },
  "sharedParams": { "waitFor": 3000 }
}
```

- Formats: `markdown`, `html`, `screenshot`, `images`, `bytes`, `parse`,
  `highlights`, `json`, `product`, `network`, `changes`.
- `scrape_structured` returns title, headings, links, forms, table rows,
  images, text excerpt, and challenge report in one call.
- `scrape_batch` runs the same request over up to 100 URLs.

## How it works

BloodX is a native-first browser engine with an optional external CDP fallback:

1. **BloodX Engine (native, primary).** Written in pure Blood with zero
   external browser process.
   - **Transport (`controller/native.blood` + Blood `pkg/http` + `pkg/tls`):**
     native HTTPS/TLS and DNS resolution with 5-hop redirect following,
     chunked decoding, `data:` (percent & base64) support, sealed identity
     headers, and automatic `Set-Cookie` / `Cookie` jar integration.
   - **DOM & Extraction (`engine/dom.blood`, `engine/native.blood`,
     `engine/snapshot.blood`):** arena-allocated HTML5 parser, compact `@N` /
     `[eN]` snapshots, `snapshot_diff`, embedded SSR state (`__NEXT_DATA__`,
     `__NUXT_DATA__`, JSON-LD, OpenGraph), and table/form/link extraction.
   - **JavaScript (`v8bridge/`):** in-process v8-blood (`--jitless`) behind
     the BloodX DOM/Web API layer: closures, Promise, async/await, ES
     modules, Workers, timers, fetch/XHR, external scripts, structured
     snapshots with stable element refs for screenshot-free agent control.
   - **Native PNG Screenshots (`engine/render.blood`):** pure-Blood RGB
     software rasterizer and spec-compliant PNG encoder (`IHDR`, zlib-stored
     `IDAT` with Adler-32, IEEE CRC-32, `IEND`) producing base64 PNGs with no
     external renderer.
   - **Cookie Jar & Isolated Contexts (`engine/cookies.blood`,
     `engine/context.blood`):** RFC 6265 domain/path cookie store with JSON
     file persistence, bounded ring buffers, and background context compaction.
   - The `engine/` crate itself has zero I/O capabilities (`caps: []`); all
     network and filesystem effects live in `controller/`.
2. **CDP Fallback (optional).** A pure-Blood WebSocket and DevTools Protocol
   client (`cdp/`) that drives an external Chromium-class browser when full
   V8/Blink execution, complex CSS layout screenshots, or heavy SPA hydration
   is required. Every fallback response is explicitly labeled `cdp_fallback`
   and uses isolated `BrowserContext` teardown to release RAM.

Three modes control routing via `BLOODX_MODE` or `switch_engine`: `native`
(native engine only, never touches CDP; the default when no CDP fallback is
configured), `auto` (native-first with CDP escalation; the default when
`BLOODX_CDP_FALLBACK` is set), and `fallback` (external CDP only). With zero
environment variables BloodX runs natively, persists cookies under
`$HOME/.cache/bloodx/profile`, and fetches bounded critical subresources.

Challenge pages (Cloudflare, DataDome, Akamai, PerimeterX, AWS WAF, Google
`/sorry`, HTTP 429, GeoSplash) are classified and reported through
`captcha_status` and `wait_for_challenge_clear` (passive wait only). BloodX
does not include or use a CAPTCHA solver.

## Numbers

Measured on Linux x86-64, native engine only, zero Chromium:

| Metric | Value |
| --- | --- |
| Binary | 9,849,240 B (9.8 MB) |
| Idle RAM (PSS) | 4,392–4,588 KB (~4.5 MB) zero-env `doctor`; 12k-row `bench` 4/4 ms; 40-site suite PSS 21,925–22,294 KB (conditional `malloc_trim`) |
| MCP tools | 83 |
| Native 40-site suite (zero env vars, jitless default) | 35 PASS / 1 PARTIAL / 4 FAIL, median 346 ms, p95 4,570 ms, 40/40 native, 0 CDP fallback (rerun: 35/1/4, median 338 ms, p95 4,562 ms) |
| Optional Maglev JS JIT (opt-in, experimental) | Suite 35/1/4, median 314 ms, p95 1,267 ms; 9-category fixture vs jitless: loops 214×, objects 34×, arrays 11×, React-style 5.7×, pipelines 3×, strings 2.6×, regex 2.3×, DOM 1.2×, JSON 1.0×. **Warning: standalone YouTube fetch crashes (rc=101 trap, 3/3) under Maglev — keep it opt-in/experimental, never default, until crash isolation exists** |
| DOM/React-style JS fixture (jitless) | DOM 2.41×, React-style 1.96×, selector 2.91×, layout 1.92× vs v0.56 (local fixture medians, flat in v0.59) |
| 20 Wikipedia tabs | 20/20 listed and switchable (first tab reloads from freeze, last resident), 6 resident / 14 frozen, 48.55 MB PSS after opening all 20, 42.40 MB final, 3.93 s total; 100 local tabs listed 100/100, 6 resident / 94 frozen, 10.03 MB PSS |
| Google Search | SearchGuard completes with 5 cookies incl. `SG_SS` over the pooled Chrome-cohort H2 connection, then intermittent SERP vs `/sorry` 429 (latest live run: fresh-profile direct 0/3, homepage form via MCP 0/3, Enter-key `/sorry`, same-profile repeat 0/4 `/sorry` in both jitless and Maglev modes; TLS 1.3 PSK session resumption verified live) |
| CreepJS | 36,219 chars live zero-env extracted text (0% like headless / 0% headless / 0% stealth; FP ID still computing at extraction) |
| Live TLS / HTTP/2 | Chrome TLS 1.3 + native HTTP/2 & HPACK (`h2,http/1.1` ALPN, JA4 `t13d1516h2_8daaf6152771_a66db7f775f8`, Akamai H2 `1:65536;2:0;4:6291456;6:262144\|15663105\|0\|m,a,s,p`) |
| Tests | 87 Blood unit + 976 integration + 83/83 MCP stdio + 83/83 MCP HTTP + 10/10 agentic + 45 regression files v0.15–v0.59 + 115 static, 0 failed |

## Current limits

- **JavaScript scope:** page JS runs on the in-process
  [`v8-blood`](https://github.com/yvescomputer/v8-blood) backend (`--jitless` by default; opt-in Maglev is experimental — see the crash warning above;
  see `V8BRIDGE.md`) behind the BloodX DOM/Web API layer. Heavy bundled
  apps may still need the optional CDP fallback.
- **TLS & HTTP/2:** live native HTTPS uses a pure-Blood Chrome-cohort TLS 1.3
  transport with native RFC 9113 HTTP/2 framing + RFC 7541 HPACK (`engine/http2.blood`,
  GREASE, 15 cipher suites, X.509 validation, honest `h2,http/1.1` ALPN;
  JA4 `t13d1516h2_8daaf6152771_a66db7f775f8`, Akamai H2
  `1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p`) with clean automatic
  `http/1.1` fallback when a server selects `http/1.1`. A legacy backend
  remains available with `BLOODX_TLS_BACKEND=legacy`.
- **Screenshots:** native PNG screenshots are a structural
  software-rasterized viewport, not full CSS/Flexbox pixel layout.
- **Platforms:** Linux x86-64 and aarch64. macOS/Windows require native
  SDK linking.
- **No CAPTCHA solver:** Turnstile, hCaptcha, reCAPTCHA, and DataDome
  challenges are detected and reported, never bypassed.

## Configuration

| Variable | Meaning | Default |
| --- | --- | --- |
| `BLOODX_MODE` | `auto`, `native`, or `fallback` | `native` (or `auto` when `BLOODX_CDP_FALLBACK` is set) |
| `BLOODX_SUBRESOURCES` | Bounded subresource fetching: CSS/preload + same-origin HTTPS icon/first-2 imgs reusing pooled H2 (`0`/`off` disables) | `1` (on, capped 4 / 250ms; `preload as=script` skipped to avoid double-downloading JS bundles) |
| `BLOODX_WARMUP` | Generic opt-in origin warmup (`GET /` before deep path on cold session, reusing pooled H2) | `0` (off) |
| `BLOODX_TLS_BACKEND` | `chrome` (default) or `legacy` | `chrome` |
| `BLOODX_CDP_FALLBACK` | Optional CDP fallback endpoint, `host:port` | probes `127.0.0.1:9223` |
| `BLOODX_TIMEZONE` | Identity timezone | system timezone |
| `BLOODX_CORES` | Profile core-count override | host core count |
| `BLOODX_PROFILE_DIR` | Persistent profile & default cookie directory (`none`/`off` disables) | `$HOME/.cache/bloodx/profile` |
| `BLOODX_PROXY` | Optional HTTP/SOCKS proxy for CDP fallback | unset |
| `BLOODX_HEADED_PORT` | Live-view HTTP port metadata | unset (`8765` on `serve`) |
| `BLOODX_LLM_URL` | Optional OpenAI-compatible endpoint for `decide` | unset (offline heuristic) |
| `BLOODX_LLM_KEY` | Optional API key for `BLOODX_LLM_URL` | unset |
| `BLOODX_LLM_MODEL` | Model name for `decide` | `deepseek-chat` |

## Project structure

```text
bloodx-browser/
├── workspace.blood     # Blood workspace: engine, cdp, deps/v8-blood, v8bridge, controller
├── package.lock        # Pinned Blood v0.0.25 packages (html, jsonrpc, http, tls)
├── install.sh          # POSIX source/binary installer
├── engine/             # BloodX Engine — pure Blood, zero I/O (caps: [])
│   ├── native.blood    # HTTP parsing, page model, base64, embedded-state extraction
│   ├── dom.blood       # HTML5 parser, selectors, snapshot, table extraction
│   ├── http2.blood     # Pure-Blood RFC 9113 HTTP/2 framing + RFC 7541 HPACK
│   ├── render.blood    # Pure-Blood RGB software rasterizer & PNG encoder
│   ├── cookies.blood   # Pure-Blood RFC 6265 cookie jar & JSON persistence
│   ├── identity.blood  # Sealed identity profile and coherence checks
│   ├── snapshot.blood  # Compact @N refs and snapshot_diff
│   ├── challenge.blood # Challenge & HTTP 429 classification
│   ├── humanize.blood  # 125 Hz Bezier pointer paths, wheel ticks, key timing
│   ├── context.blood   # Isolated contexts, bounded ring buffers, DOM interaction
│   └── router.blood    # Native-first routing, tab pool, teardown
├── controller/         # BloodX Controller — CLI, native transport, MCP servers
│   ├── main.blood      # CLI entrypoint (mcp, serve, fetch, agent, integrate, ...)
│   ├── mcp.blood       # Shared 83-tool JSON-RPC 2.0 MCP stdio server & CDP bridge
│   ├── server.blood    # Pure-Blood HTTP multi-session MCP + headed live-view
│   ├── native.blood    # Native HTTPS/TLS transport & native tool dispatch
│   ├── scrape.blood    # Multi-format scrape & network capture
│   ├── suite.blood     # doctor, bench, and 40-site suite
│   └── tz.blood        # Environment, timezone, profile/proxy, and host detection
├── cdp/                # Optional CDP Fallback Adapter — pure Blood WS + CDP
│   ├── ws.blood        # RFC 6455 WebSocket client
│   └── client.blood    # CDP session, dynamic Client Hints, dialog auto-dismiss
├── scripts/
│   ├── launch-cdp-fallback.sh  # Optional Chromium CDP fallback launcher
│   └── release.sh              # Build, verify, and package release tarballs
└── tests/
    ├── test_bloodx_static.py   # Static architectural & hygiene checks
    └── run_simulations.py      # 1,250-run native simulation & integration suite
```

## Optional Maglev JS JIT (`--js-jit`) & v0.59.0 Benchmarks

BloodX defaults to `--jitless` (`js_jit: "off"`) to minimize JIT attack surface while preserving `caps: []` in `engine/package.blood`. You can opt into `v8-blood`'s already-linked Maglev tier (designed strict-`W^X`: `PROT_NONE -> PROT_RW -> PROT_RX`, never `RWX`; `doctor` reports `js_jit_wx: true`):

- **Precedence**: `CLI (--js-jit=maglev|off | --no-js-jit) > env (BLOODX_JS_JIT=maglev|off, alias BLOODX_V8_JIT=1) > config ({"js_jit":"maglev"}) > default (off)`.
- **MCP**: `switch_engine` accepts optional `{"js_jit":"maglev"|"off"}` (83 tools unchanged); `doctor` reports `js_jit` and `js_jit_wx: true`.
- **Example**: `bloodx fetch https://example.com --js-jit=maglev` or `BLOODX_JS_JIT=maglev bloodx mcp`.
- **⚠️ Experimental warning:** Maglev is opt-in only and must stay that way for now — standalone YouTube fetch crashes reproducibly under Maglev (rc=101 trap, 3/3, fresh profiles), even though the full 40-site suite, CreepJS, and benchmarks complete. Crash isolation / fallback-to-jitless on trap does not exist yet. The jitless default is unaffected.

Non-memoized 9-category varying-input benchmark thresholds (`scripts/test_v059_regressions.py`, µs):

| Category | Jitless med / p95 budget | Maglev med / p95 budget |
|---|---:|---:|
| `loops` | 120,000 / 180,000 | 3,000 / 15,000 |
| `arrays` | 40,000 / 60,000 | 8,000 / 20,000 |
| `objects` | 35,000 / 55,000 | 4,000 / 15,000 |
| `strings` | 30,000 / 45,000 | 15,000 / 25,000 |
| `regex` | 20,000 / 35,000 | 12,000 / 20,000 |
| `json` | 10,000 / 20,000 | 8,000 / 18,000 |
| `pipelines` | 10,000 / 20,000 | 5,000 / 12,000 |
| `dom` | 35,000 / 75,000 | 20,000 / 45,000 |
| `react` | 40,000 / 70,000 | 18,000 / 65,000 |

## Testing

```bash
BLOOD_CC=clang-19 blood check
BLOOD_CC=clang-19 blood test          # 87 pure-Blood tests
./scripts/run_all_tests.sh            # + 976 integration, 83 MCP, regression files v0.15–v0.59
```

## License

MIT
