<div align="center">

# BloodX Browser

[![Platform](https://img.shields.io/badge/platform-Linux%20x86--64%20%7C%20aarch64-blue)](#installation)
[![Blood](https://img.shields.io/badge/Blood-v0.0.25-red)](https://blood-lang.org)
[![MCP tools](https://img.shields.io/badge/MCP-83%20tools-green)](#mcp)
[![Binary](https://img.shields.io/badge/binary-9.1%20MB-orange)](#numbers)
[![Idle RAM](https://img.shields.io/badge/idle%20RAM-~3.8%20MB-brightgreen)](#numbers)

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
100% pure-Blood native controller (zero external browser), and an MCP
server with 83 tools over stdio or multi-session HTTP.

- **Standalone 100% pure-Blood engine:** 9.1 MB Linux x86-64 binary, ~3.8 MB idle memory (`PSS`), zero external browser required for HTTPS/HTTP2/gzip fetching, V8-in-Blood JS execution, extraction, native WebGL/PNG screenshots, cookies, or interaction.
- **Fast native execution:** 338–346 ms median (jitless) and 314 ms median / 1,267 ms p95 (opt-in Maglev) across the 40-site suite on `moli-1` (35 PASS / 1 PARTIAL / 4 FAIL, zero environment variables); 100 tabs in 0.23 s (`56.5 KB`/tab); local extraction of 12,000 rows in ~4 ms.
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

Fetch a page over native HTTPS:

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

Build, verify, or install to `~/.local/bin/bloodx`:

```bash
BLOOD_CC=clang-19 blood check --all-errors
BLOOD_CC=clang-19 blood test
BLOOD_CC=clang-19 blood build controller -o bin/bloodx
./install.sh
./bin/bloodx doctor
```

`doctor` verifies the native engine, identity profile, timezone, host cores,
JS JIT status, auto-freeze policy, and memory use (`PSS`/`RSS`), and prints JSON.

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

BloodX is a **100% pure-Blood native browser engine** with zero external browser process:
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
With zero environment variables BloodX runs 100% natively in `--jitless` mode, persists cookies under `$HOME/.cache/bloodx/profile`, enforces automatic LRU/idle tab freezing (`resident_cap: 6`, `auto_freeze_after_minutes: 20`), and fetches bounded critical subresources.

Challenge pages (Cloudflare, DataDome, Akamai, PerimeterX, AWS WAF, Google
`/sorry`, HTTP 429, GeoSplash) are classified and reported through
`captcha_status` and `wait_for_challenge_clear` (passive wait only). BloodX
does not include or use a CAPTCHA solver.

## Numbers

Measured on Linux x86-64 (100% pure-Blood native engine):

| Metric | Value |
| --- | --- |
| Binary | 9,750,936 B (9.8 MB, verified live moli-1; CDP/external fallback removed) |
| Idle RAM (PSS) | 4,496–4,729 KB zero-env `doctor`; 100-tab PSS 10.03 MB (v0.59.0); 40-site suite-end ~21.9–22.1 MB; wiki20 49.42 MB, 20/20 listed, 6 resident/14 frozen |
| MCP tools | 83 |
| Native 40-site suite (zero env vars, `moli-1` v0.61.0) | Jitless: 35 PASS / 1 PARTIAL / 4 FAIL both runs, median 326/361 ms, p95 4,595/4,439 ms; Opt-in Maglev: 35/1/4, median 290 ms |
| Google Search | SearchGuard completes with 5 cookies incl. `SG_SS` over the pooled Chrome-cohort H2 connection, then intermittent SERP vs `/sorry` 429 (latest live run v0.61.0: direct 1/3 SERP jitless and 1/3 Maglev, form 0/3, repeat 0/4; stable fresh 3/3 not yet met) |
| CreepJS | 36,601 chars jitless live zero-env extracted text (0% like headless / 0% headless / 0% stealth; FP ID still computing at extraction) |
| Live TLS / HTTP/2 | Chrome TLS 1.3 + native HTTP/2 & HPACK (`h2,http/1.1` ALPN, JA4 `t13d1516h2_8daaf6152771_a66db7f775f8`, Akamai H2 `1:65536;2:0;4:6291456;6:262144\|15663105\|0\|m,a,s,p`) |
| v0.58.0 DOM/React fast paths (sandbox, jitless) | `dom` 4,100→1,400 µs (2.93×), `react` SSR hydrate+mount+reconcile 21,100→6,800 µs (3.10×), page elapsed 511→260 ms (1.97×), PSS 34,324→21,560 KB (-37.2%), binary +4.5 KB (`caps: []`, no W^X/JIT) |
| Tests | 78 Blood unit + 976 integration + 83/83 MCP stdio+HTTP + 10/10 agentic + regression files v0.15–v0.61 46/46 + 108 static, verified live moli-1 |

## Current limits

- **JavaScript scope:** page JS runs on the in-process
  [`v8-blood`](https://github.com/yvescomputer/v8-blood) backend (`--jitless`;
  see `V8BRIDGE.md`) behind the BloodX DOM/Web API layer. Heavy bundled
  apps with unsupported Maglev compiler traps automatically fall back per-page to `--jitless` via isolated `fork()`/`waitpid()` without crashing the browser process.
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
| `BLOODX_SUBRESOURCES` | Bounded subresource fetching: CSS/preload + same-origin HTTPS icon/first-2 imgs reusing pooled H2 (`0`/`off` disables) | `1` (on, capped 4 / 250ms; `preload as=script` skipped to avoid double-downloading JS bundles) |
| `BLOODX_WARMUP` | Generic opt-in origin warmup (`GET /` before deep path on cold session, reusing pooled H2) | `0` (off) |
| `BLOODX_TLS_BACKEND` | `chrome` (default) or `legacy` | `chrome` |
| `BLOODX_TIMEZONE` | Identity timezone | system timezone |
| `BLOODX_CORES` | Profile core-count override | host core count |
| `BLOODX_PROFILE_DIR` | Persistent profile & default cookie directory (`none`/`off` disables) | `$HOME/.cache/bloodx/profile` |
| `BLOODX_HEADED_PORT` | Live-view HTTP port metadata | unset (`8765` on `serve`) |
| `BLOODX_LLM_URL` | Optional OpenAI-compatible endpoint for `decide` | unset (offline heuristic) |
| `BLOODX_LLM_KEY` | Optional API key for `BLOODX_LLM_URL` | unset |
| `BLOODX_LLM_MODEL` | Model name for `decide` | `deepseek-chat` |

## Project structure

```text
bloodx-browser/
├── workspace.blood     # Blood workspace: engine, deps/v8-blood, v8bridge, controller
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
│   ├── mcp.blood       # Shared 83-tool JSON-RPC 2.0 native MCP stdio server
│   ├── server.blood    # Pure-Blood HTTP multi-session MCP + headed live-view
│   ├── native.blood    # Native HTTPS/TLS transport & native tool dispatch
│   ├── suite.blood     # doctor, bench, and 40-site suite
│   └── tz.blood        # Environment, timezone, profile/proxy, and host detection
├── scripts/
│   └── release.sh              # Build, verify, and package release tarballs
└── tests/
    ├── test_bloodx_static.py   # Static architectural & hygiene checks
    └── run_simulations.py      # 1,250-run native simulation & integration suite
```

## Optional Maglev JS JIT (`--js-jit`) & Non-Memoized Benchmarks

BloodX defaults to `--jitless` (`js_jit: "off"`) to minimize JIT attack surface while preserving `caps: []` in `engine/package.blood`. You can opt into `v8-blood`'s already-linked strict-`W^X` (`PROT_NONE -> PROT_RW -> PROT_RX`, never `RWX`) Maglev tier:

- **Precedence**: `CLI (--js-jit=maglev|off | --no-js-jit) > env (BLOODX_JS_JIT=maglev|off, alias BLOODX_V8_JIT=1) > config ({"js_jit":"maglev"}) > default (off)`.
- **Crash Isolation (v0.61.0)**: When `--js-jit=maglev` is enabled, each page/eval probes Maglev in a CoW `fork()`/`waitpid()` child. If `v8-blood` Maglev hits an internal compiler trap (e.g., YouTube dynamic bundles), the parent process never crashes, automatically falls back to `--jitless` for that page/context, leaves other tabs unaffected, and surfaces `js_jit_fallbacks` + `last_jit_fallback` in `doctor`/`health`.
- **MCP**: `switch_engine` accepts optional `{"js_jit":"maglev"|"off"}` (83 tools unchanged); `doctor` and `health` report `js_jit`, `js_jit_wx: true`, `js_jit_fallbacks`, and `last_jit_fallback`.
- **Example**: `bloodx fetch https://example.com --js-jit=maglev` or `BLOODX_JS_JIT=maglev bloodx mcp`.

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

## Installer & WSL2 Notes

- **Installer flags**: `sh install.sh --version` prints the installer version (`0.61.0`); `sh install.sh --uninstall` removes `$PREFIX/bloodx`. On x86-64 hosts, `install.sh` checks `/proc/cpuinfo` for AVX2 (`x86-64-v3`) and warns if building from source is recommended.
- **WSL2 MCP stdio**: On Windows via WSL2, point your Windows MCP host at `wsl.exe -e /home/<user>/.local/bin/bloodx mcp` (or run `bloodx mcp-http --port 3123` inside WSL2 and connect over `http://127.0.0.1:3123/mcp`).

## Testing

```bash
BLOOD_CC=clang-19 blood check
BLOOD_CC=clang-19 blood test          # 78 pure-Blood tests
./scripts/run_all_tests.sh            # + 976 integration, 83 MCP, v0.15-v0.60 regression suites
```

## License

MIT

## v0.61.0 — Lane B (50 Closed Issues) + Pure-Blood CSS PNG Rasterizer + Servo/Moli Parity

- **100% Pure-Blood Native-Only**: Zero CDP / external Chromium fallback (grep-verified clean), `83` native MCP tools, `caps: []` in `engine/package.blood`, default `--jitless` with CoW fork-isolated opt-in `--js-jit=maglev`.
- **Lane B Closed Issues (50/50 accounted)**:
  - **Pure-Blood CSS PNG Screenshots (`#307`, `#414`, `#733`, `#746`, `#824`)**: `engine/render.blood::render_paint_boxes_png_base64` renders real CSS RGB backgrounds/elements, `position: fixed`, `scrollY`, `full_page` (up to 16,384 px), custom viewport dimensions, and `selector` crop natively with zero external dependencies, while rejecting non-PNG formats with `UNSUPPORTED_FORMAT`.
  - **Security / CSP / Origin / Privacy (`#261`, `#262`, `#263`, `#669`, `#678`, `#690`, `#700`)**: Active mixed-content blocking (`https -> http`), `Content-Security-Policy` enforcement (inline/external scripts, redirect CSP preservation, `Worker`, `WebAssembly`), `document.domain` PSL/IP/non-suffix `SecurityError`, sandboxed iframe `document.cookie` `SecurityError` with `allow-scripts` `parent.postMessage`, and `Referrer-Policy` (`<meta name="referrer">` + `rel="noreferrer"`).
  - **Network / DNS / Proxy / Navigation / Storage (`#22`, `#205`, `#251`, `#276`, `#290`, `#308`, `#412`, `#503`)**: Bounded DNS retry + honest `NATIVE_DNS_FAILED`, `BLOODX_PROXY` HTTP/HTTPS CONNECT with `direct://` and `=`-in-password auth, reload scroll preservation, origin-persistent `IndexedDB` (including `Blob`) and cross-tab `localStorage` sync.
  - **MCP / Actions / DOM / Emulation (`#133`, `#150`, `#428`, `#432`, `#502`, `#619`, `#664`, `#736`, `#737`, `#739`, `#743`, `#744`, `#958`)**: Non-zero `PerformanceNavigationTiming`, `wait` polling + `WAIT_TIMEOUT`, `run_script` nested/flat args + failure propagation, `click`/`fill`/`type` `timeout_ms` polling, `<optgroup disabled>` `OPTION_DISABLED`, `extract` `text` field, `network_body`/`network_responses`, transform-aware `getBoundingClientRect`, live `viewport` (`innerWidth`/`innerHeight`/`dpr`/`maxTouchPoints`/`media`/`color_scheme` + clearing), isolated `iframe` `contentDocument.title` + `srcdoc` + hash-only `goto`, and multi-code-point/emoji `press_key`.
- **Servo/Moli Google Parity**: Added `window.navigation` (Navigation API) and `DocumentCookieFacade` generation counter (`__cookieGen`) syncing `document.cookie` ↔ `cookieStore` ↔ native cookie jar.
