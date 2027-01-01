<p align="center">
  <img src="docs/assets/banner.jpg" alt="BloodX Browser — a whole agent browser in about 10 MB. No Chromium inside." width="100%">
</p>

<p align="center">
  <b>A fast, low-memory browser written from scratch in <a href="https://blood-lang.org">Blood</a>, built for AI agents.</b><br>
  Native engine · 87 MCP tools · CDP · WebDriver · BiDi · PDF · Resources · HAR
</p>

<p align="center">
  <a href="#installation"><img alt="Linux x86-64 and aarch64" src="https://img.shields.io/badge/platform-Linux%20x86--64%20%7C%20aarch64-blue"></a>
  <a href="https://blood-lang.org"><img alt="Written in Blood" src="https://img.shields.io/badge/written%20in-Blood-red"></a>
  <a href="#mcp"><img alt="87 MCP tools" src="https://img.shields.io/badge/MCP-87%20tools-green"></a>
  <a href="#numbers"><img alt="Binary about 10.4 MB" src="https://img.shields.io/badge/binary-~10.4%20MB-orange"></a>
  <a href="#numbers"><img alt="Idle RAM about 4.6 MB" src="https://img.shields.io/badge/idle%20RAM-~4.6%20MB-brightgreen"></a>
  <a href="#license"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-yellow"></a>
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#why-bloodx">Why BloodX</a> ·
  <a href="#commands">Commands</a> ·
  <a href="#mcp">MCP</a> ·
  <a href="#protocols">Protocols</a> ·
  <a href="#numbers">Numbers</a> ·
  <a href="#current-limits">Limits</a>
</p>

```bash
curl -fsSL https://raw.githubusercontent.com/gogibeta/bloodx-browser/main/install.sh | sh
```

BloodX Browser, BloodX Engine, and BloodX MCP are one project: a standalone
native Blood browser engine (HTTPS/TLS with certificate validation, RFC 1952
gzip/DEFLATE, HTML5 DOM, JS engine (closures, Promise, async/await, ES modules, Workers, timers, fetch/XHR, external scripts) with native WebGL 1/2 software
rasterization, composited PNG screenshots, RFC 6265 cookie jar, and live DOM
interaction), a
100% pure-Blood native controller (zero external browser), and an MCP
server with 87 tools over stdio or multi-session HTTP.

- **Standalone 100% pure-Blood engine:** ~10.4 MB Linux x86-64 binary, ~4.6 MB idle memory (`PSS`), zero external browser required for HTTPS/HTTP2/gzip fetching, V8-in-Blood JS execution, extraction, native WebGL/PNG screenshots, cookies, or interaction.
- **Measured live (v0.91.0):** 40-site suite `35 PASS / 1 PARTIAL / 4 FAIL` ×3, jitless median 453/382 ms, Maglev median 356 ms; CreepJS `0/0/0`; regressions `76/76`; 100 tabs in 10.53 MB PSS (6 resident / 94 frozen).
- **Low-token output:** compact snapshots with stable `@N` / `[eN]` element
  refs and `diff` deltas instead of full DOM dumps.
- **One-visit scraping & replay:** Markdown, HTML, PNG screenshot, images,
  structured JSON, network capture, multi-step `run_script` replay, and
  bounded `agent_task` loops.
- **Honest identity & challenge reporting:** one sealed browser profile (user
  agent, client hints, platform, timezone, locale, screen, host cores) applied
  before scripts run, with live gaps reported instead of faked. BloodX
  classifies challenges and does not solve CAPTCHAs.

## Why BloodX

| Surface | What you get |
| --- | --- |
| **Agent control** | 87 MCP tools over stdio or multi-session HTTP, compact `@N` snapshots and diffs instead of full DOM dumps |
| **Real engine** | Native HTTPS/TLS + HTTP/2, HTML5 DOM, v8-blood JS (jitless default, opt-in Maglev), cookies, workers, WebGL, screenshots |
| **Protocols** | Native CDP, WebDriver Classic and BiDi servers in Blood — Playwright/Puppeteer/Selenium-style clients without external Chromium |
| **Scraping** | One-visit Markdown/HTML/JSON/screenshot/network, batch scrape, `list_resources` / `save_resources` / `save_har` for all page files |
| **Documents** | Native `save_pdf`, PNG screenshots, HAR 1.2 export with credential redaction |
| **Tabs** | Unlimited logical tabs, auto-freeze after 6 resident / 20 min idle (user-set), pin/freeze/unfreeze via MCP |
| **Emulation** | Mobile / tablet / desktop presets, touch, DPR, UA, geolocation, timezone, locale, color scheme |

> Honest by design: challenge pages are classified and reported, never
> CAPTCHA-solved. Google Search repeat sessions work; fresh-search
> stability is still being improved — see [Numbers](#numbers).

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

87 tools, grouped by job:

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

**Resources & documents** — `list_resources`, `save_resources`, `save_har`, `save_pdf`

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

## Protocols

BloodX speaks the protocols your existing tools already use — implemented
natively in Blood, with no external Chromium process:

```bash
./bin/bloodx devtools --remote-debugging-port 9222   # CDP
./bin/bloodx webdriver --webdriver-port 4444        # WebDriver + BiDi
./bin/bloodx serve --port 8765                      # MCP HTTP + live-view
```

- **CDP** — `/json/version`, `/json/list`, WebSocket sessions; Target, Page,
  Runtime, DOM, Network, Input, Emulation, Fetch and Log domains.
- **WebDriver Classic + BiDi** — sessions, navigation, element location
  (CSS, XPath, link text, tag, id, class, name), input, emulation, print.
- **MCP** — 87 tools for AI agents, stdio or Streamable HTTP.

Servers bind localhost by default and cost nothing when not started.

## How it works

<p align="center">
  <img src="docs/assets/architecture.jpg" alt="One native engine. Every agent surface: MCP, CDP, WebDriver, BiDi, scraping, resources, HAR, PDF and screenshots." width="100%">
</p>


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
| Binary | 10,398,104 B (~10.4 MB, v0.91.0 `moli-1` release) |
| Idle RAM (PSS) | 4,437–4,666 KB jitless / 4,606–4,785 KB Maglev (~4.6 MB, `moli-1` v0.91.0) zero-env `doctor`; Wiki20 20/20, ~61 MB final PSS (`moli-1` v0.91.0); 40-site suite ~22.6–23.1 MB; 100 tabs 10.53 MB PSS, 6 resident / 94 frozen (lightpanda-1 v0.91.0) |
| MCP tools | 87 (100% pure-Blood native; native CDP/WebDriver/BiDi, no external Chromium) |
| Native 40-site suite (`moli-1` v0.91.0 live, zero env vars) | `35/1/4` native=40 ×3; jitless median `453/382 ms`, Maglev median `356 ms`, p95 ~5.1 s |
| Google Search (`moli-1` v0.91.0 live) | Fresh direct/form/warm `0` both modes; Maglev same-profile repeat `4/4` SERP, jitless repeat `0/4`; stock Moli `6/6` SERP interleaved same IP — stable fresh 3/3 not met |
| CreepJS (`moli-1` v0.91.0 live) | **36,937–36,939 chars** both modes (`0/0/0`) |
| Live TLS / HTTP/2 | Chrome TLS 1.3 + native HTTP/2 & HPACK (`h2,http/1.1` ALPN, JA4 `t13d1516h2_8daaf6152771_a66db7f775f8`, Akamai H2 `1:65536;2:0;4:6291456;6:262144\|15663105\|0\|m,a,s,p`) + 1-RTT 2–8-stream pooled H2 multiplexing |
| DOM & Selector Performance (`moli-1` v0.82.0 live) | `bench9 dom` `1,700/1,700 µs` jitless/Maglev; `bench33` `31/33` jitless / `32/33` Maglev sink-equal (`S3/R3` timeouts) |
| Tests (v0.91.0 live) | `86/86` Blood unit + `976/976` integration + 87/87 MCP + 10/10 agentic + headless/headed + static 133 + regressions `76/76` (moli-1), vendor `77/77` (obscura-1/cloakbrowser-1) |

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
| `BLOODX_NET_TRACE` | Per-hop `[diag-hop]` HTTP status, Sec-Fetch-*, redacted Referer, cookie count, and timing trace to stderr (`1`/`on` enables) | `0` (off) |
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
│   ├── mcp.blood       # Shared 87-tool JSON-RPC 2.0 native MCP stdio server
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
- **Crash Isolation & Fork-Probe Budget Credit (v0.62.0)**: When `--js-jit=maglev` is enabled, each page/eval probes Maglev in a CoW `fork()`/`waitpid()` child. If `v8-blood` Maglev hits an internal compiler trap (e.g., YouTube dynamic bundles), the parent process never crashes, automatically falls back to `--jitless` for that page/context, leaves other tabs unaffected, and surfaces `js_jit_fallbacks` + `last_jit_fallback` in `doctor`/`health`.
- **MCP**: `switch_engine` accepts optional `{"js_jit":"maglev"|"off"}` (87 tools); `doctor` and `health` report `js_jit`, `js_jit_wx: true`, `js_jit_fallbacks`, and `last_jit_fallback`.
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

- **Installer flags**: `sh install.sh --version` prints the installer version (`0.91.0`); `sh install.sh --uninstall` removes `$PREFIX/bloodx`. On x86-64 hosts, `install.sh` checks `/proc/cpuinfo` for AVX2 (`x86-64-v3`) and warns if building from source is recommended.
- **WSL2 MCP stdio**: On Windows via WSL2, point your Windows MCP host at `wsl.exe -e /home/<user>/.local/bin/bloodx mcp` (or run `bloodx mcp-http --port 3123` inside WSL2 and connect over `http://127.0.0.1:3123/mcp`).

## Testing

```bash
BLOOD_CC=clang-19 blood check
BLOOD_CC=clang-19 blood test          # 78 pure-Blood tests
./scripts/run_all_tests.sh            # + 976 integration, 87 MCP, v0.15-v0.91 regression suites
```

## License

MIT

## Recent Releases (v0.61–v0.91)

- **v0.91.0**: Native CDP/WebDriver/BiDi/PDF/resources/HAR/emulation (87 MCP tools), bootstrap rawtext fix, 2-CDN-host capture; suite `35/1/4`, CreepJS `0/0/0`, lanes A 33/0/0, B 35/13/2, C 21/7/10 zero functional FAILs.
- **v0.82.0**: Unified `fire_pagehide_and_flush` (visibilitychange+pagehide dispatch, event-loop drain, beacon flush) on navigation/js_hop/form/click paths, unconditional `flush_pending_beacons`, opt-in `BLOODX_WARMUP=1` full-navigation warmup (default off); all 67 shipped regression suites green, closed-issue lanes A 33/0/0, B 32/10/8, C 21/7/10 (zero functional FAILs), jitless Google form 2/3+Enter SERP and same-profile repeat 3/4 SERP.
- **v0.81.0**: Cookie `Expires`/`Max-Age` epoch pruning (RFC 6265 §5.3, 2027 rollover), beacon drain bound raised to 8 requests/2200 ms with `flush_pending_beacons` on navigation; all 66 shipped regression suites green, closed-issue lanes A 33/0/0, B 32/10/8, C 21/7/10 (zero functional FAILs), jitless Google same-profile repeat 2/4 SERP.
- **v0.80.0**: Tests/guards-only respin chain (v0.77–v0.80) on the v0.76 product: boundary-safe UTF-8 slice audit (Wikipedia TLS-article crash fixed), version-agnostic derived-count regression guards, and a py_compile+AST meta-guard rejecting stray f-string/conversion artifacts; all 65 shipped regression suites green, closed-issue lanes A 33/0/0, B 32/10/8, C 21/7/10 (zero functional FAILs).
- **v0.74.0–v0.76.0**: Cold-load `sendBeacon` round bound raised, Maglev fork-probe cookie parity, H2 mux collection cap fixed to 16 candidates / 8 streams (live fixture 16/16), rawtext/comment subresource-scan skip, interleaved A/B suite harness.
- **v0.73.0**: WHATWG `location.reload()` Referer matrix aligned (script reload applies referrer policy; MCP reload omits Referer), installer/version single-source aligned to 0.73.0, and `malloc_trim` reclaim after large-to-small document replacement (~19–20 MB PSS per cycle); all 58 shipped regression suites green, Lane A closed issues 33/0/0.

- **v0.71.0**: WHATWG form serializer (`+` not `%20`), multi-select/external `[form=id]` tree order, image x/y, cross-port `Sec-Fetch-Site`, URL space `%20` encoding, and fragment stripping on the wire (23 requests, 0 leaked) while preserving `location.hash`; Lane A closed issues 33/0/0.
- **v0.66.0**: Fixed script-initiated `location.reload()` Referer/Sec-Fetch-Site parity, added Chrome Client Hints + Fetch Metadata + `Origin` to JS `fetch()`/`XHR`, generalized pooled HTTP/2 multiplexing to 2–8 streams in one flight, and added HTML5 `<link rel="modulepreload">` prefetch with a per-page module cache plus a `>=16 KB` dynamic-module Maglev fork-probe gate (`scripts/test_v066_regressions.py` 3/3 PASS).
- **v0.65.0**: O(N) `std.bytes.Bytes` `build_cfg_json` + `JSON.parse` bootstrap (`-56%` to `-80%` big-DOM speedup), smart Maglev fork-probe (skips duplicate V8 run on small inline-only scripts while preserving full CoW fork isolation on external/large bundles and traps), 1-RTT 2-stream pooled HTTP/2 subresource multiplexing (`chrome_https_batch2_pooled`), HTML5 §7.4.2 `location.reload()` Referer/Sec-Fetch-Site preservation, W3C Referrer Policy on all subresource/script/dynamic fetches, and Fetch §4.4 same-site redirect `Sec-Fetch-Site` parity (`scripts/test_v065_regressions.py` 3/3 PASS).
- **v0.64.0**: Fixed v0.63 CreepJS Worker realm isolation (`DedicatedWorkerGlobalScope`/`WorkerGlobalScope`, shadowed `window`/`document`, non-blocking `__WORKER__`/`__IMG__` timers — `moli-1` 35,767/35,763 chars), Fetch §4.4 redirect `Referrer-Policy` preservation, and HTML5 §4.10.18.5/§4.10.21.3 form entry-list parity.
- **v0.61.0–v0.63.0**: 100% pure-Blood native-only (no external Chromium), 83 native MCP tools then, zero-regex CSS4 selector engine + O(1) `__styleElements` & `#982` 8k-sibling caches, pure-Blood CSS PNG software rasterizer, CSP/Worker/iframe/StorageEvent/SVG/WebGL Lane A/B/C fixes, and opt-in CoW fork-isolated `--js-jit=maglev`.
