# BloodX Browser

**A fast, low-memory headless browser written in [Blood](https://blood-lang.org), built for AI agents.**

BloodX Browser, BloodX Engine, and BloodX MCP are one project: a native
Blood engine for fetching and extracting pages, a controller that routes
each job to the cheapest path that can do it, and an MCP server with
64 tools for agents.

- **Tiny:** ~1.2 MB binary, ~1.3 MB idle memory for the controller.
- **Fast on light pages:** static pages return immediately, with no
  hydration wait. Example page as Markdown + HTML: ~330–500 ms end to end.
- **Low-token output:** compact snapshots with stable `@N` / `[eN]`
  element refs instead of full DOM dumps.
- **One-visit scraping:** Markdown, HTML, screenshot, images, bytes,
  structured JSON, custom parsing, and background network responses from
  a single page load.
- **Honest identity:** one sealed browser profile (user agent, platform,
  timezone, locale, screen, cores) applied before page scripts run, with
  live gaps reported instead of faked.

## Quickstart

Build from source (Linux x86-64):

```bash
git clone https://github.com/gogibeta/bloodx-browser.git
cd bloodx-browser
BLOOD_CC=clang-19 blood build controller -o bin/bloodx
./bin/bloodx doctor
```

Open a page:

```bash
./bin/bloodx goto https://example.com
```

Start the MCP server:

```bash
./bin/bloodx mcp
```

## Installation

Requirements:

| Requirement | Notes |
| --- | --- |
| Blood toolchain | v0.0.25 |
| C compiler | `clang-19` and `lld-19`, selected with `BLOOD_CC=clang-19` |
| Operating system | Linux x86-64 |
| CDP endpoint | Optional. Only needed for HTTPS transport, full JavaScript execution, screenshots, and interactive tools (see [How it works](#how-it-works)) |

```bash
BLOOD_CC=clang-19 blood check --all-errors
BLOOD_CC=clang-19 blood test
BLOOD_CC=clang-19 blood build controller -o bin/bloodx
./bin/bloodx doctor
```

`doctor` verifies the engine, identity profile, timezone, host cores,
fallback configuration, and memory use, and prints the result as JSON.

To enable the optional CDP fallback, point BloodX at any
Chromium-class DevTools endpoint:

```bash
scripts/launch-cdp-fallback.sh &
BLOODX_CDP_FALLBACK=127.0.0.1:9223 ./bin/bloodx goto https://example.com
```

## Commands

| Goal | Command |
| --- | --- |
| Check the install | `./bin/bloodx doctor` |
| Open a page and print the result | `./bin/bloodx goto <url>` |
| Print the sealed identity profile | `./bin/bloodx identity` |
| Run the built-in benchmark | `./bin/bloodx bench` |
| Run the 40-site suite | `./bin/bloodx suite 40` |
| Start the MCP server | `./bin/bloodx mcp` |

## MCP

BloodX MCP speaks the Model Context Protocol over stdio. Add it to any
MCP client:

```json
{
  "mcpServers": {
    "bloodx": {
      "command": "/path/to/bloodx-browser/bin/bloodx",
      "args": ["mcp"],
      "env": {
        "BLOODX_CDP_FALLBACK": "127.0.0.1:9223"
      }
    }
  }
}
```

Claude Code and Codex can register it directly:

```bash
claude mcp add bloodx -- /path/to/bloodx-browser/bin/bloodx mcp
codex mcp add bloodx -- /path/to/bloodx-browser/bin/bloodx mcp
```

### Tools

64 tools, grouped by job:

**Navigation** — `goto`, `smart_goto`, `back`, `forward`, `reload`,
`tabs`, `new_tab`, `close_tab`, `switch_tab`, `switch_engine`, `wait`,
`viewport`

**Reading a page** — `text`, `markdown`, `html`, `snapshot`, `links`,
`images`, `headings`, `forms`, `find`, `table_rows`, `extract`,
`screenshot`

**Interacting** — `click`, `type`, `fill`, `press_key`, `scroll`,
`mouse_wheel`, `drag`, `select`, `check`, `upload`, `evaluate`,
`init_script`

**State** — `cookies`, `import_cookies`, `export_storage_state`,
`import_local_storage`

**Network** — `network_log`, `network_body`, `network_responses`

**Scraping** — `scrape`, `scrape_batch`, `scrape_markdown`,
`scrape_html`, `scrape_screenshot`, `scrape_images`, `scrape_bytes`,
`scrape_json`, `scrape_parse`, `scrape_network`

**Status** — `health`, `setup_verify`, `captcha_status`

**Aliases** — `tree` (= `snapshot`), `eval` (= `evaluate`),
`list_tabs` (= `tabs`), `get_cookies` (= `cookies`),
`set_cookie` (= `import_cookies`), `detect_challenge`
(= `captcha_status`), `engine_status` (= `health`),
`fast_page_data` (= `extract`)

Element tools accept a CSS selector or a snapshot ref such as `@3` or
`[e3]`. Mouse and typing input is humanized: curved pointer paths at
125 Hz, native wheel ticks, and realistic key timing.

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

- Formats: `markdown`, `html`, `screenshot`, `images`, `bytes`,
  `parse`, `highlights`, `json`, `product`, `network`, `changes`.
- `networkParams.urls` captures background responses (API calls, search
  results, prices) whose full URL matches a wildcard pattern. `*` is
  the only wildcard, matching is case-sensitive, and 1–10 patterns are
  allowed. Each capture returns `url`, `status`, `contentType`, `body`,
  and `encoding`, capped at 20 responses, 2 MiB each, 8 MiB total.
  Set `parse_json: true` to also get the parsed JSON body.
- `sharedParams` supports `waitFor` (milliseconds or a CSS selector),
  up to 5 `actions` (`perform`, `scroll`, `waitFor`, `wait`),
  `mainContentOnly`, `viewport`, and `theme`.
- `parseParams.rules` extracts fields with CSS selectors,
  `jsonParams.schema` extracts structured data, and
  `highlightsParams.query` returns matching passages.
- Every format reports its own `{requested, success, data, error_code,
  message}`, so one failed format never hides the rest. `isPartial`
  marks mixed results. Fields BloodX cannot honor are listed in
  `unsupported_fields` rather than silently ignored.
- `scrape_batch` runs the same request over up to 100 URLs.

## How it works

BloodX has two paths and picks between them per request:

1. **BloodX Engine (native).** Pure Blood, no external browser process.
   It parses HTML into a node arena, extracts text, Markdown, links,
   forms, tables, and compact snapshots, reads embedded page state
   (`__NEXT_DATA__`, JSON-LD, meta tags), and runs a bounded JavaScript
   subset for identity reads and simple hydration. The engine crate has
   zero I/O capability (`caps: []`); the controller owns all networking.
2. **CDP fallback (optional).** A pure-Blood WebSocket and DevTools
   Protocol client that drives an external Chromium-class browser for
   the jobs the native engine does not do yet: HTTPS transport, full
   JavaScript execution, screenshots, cookies, and live interaction.
   Results from this path are labeled `cdp_fallback`.

Routing is native-first. `smart_goto` starts on the native engine and
escalates once when a page needs more: a challenge page, a thin or
script-only shell, an HTTP 403/429/503, or an HTTPS URL while native
TLS is unavailable. After a fallback page, the next ordinary navigation
demotes back to native and disposes the fallback context, so heavy
browser processes never accumulate. Tabs are capped at five, with
isolated contexts recycled on close.

Three modes control routing, via `BLOODX_MODE` or the `switch_engine`
tool: `auto` (native-first, default), `native` (engine only, never
touches CDP), and `fallback` (CDP only).

Identity is sealed before any page script runs: user agent, client
hints, platform, timezone, locale, screen geometry, and core count all
come from one profile, and the core count is matched to the host.
`health` measures the live page (user agent, timezone, cores, voices,
fonts, `webdriver`) and reports any gap it finds.

Challenge pages are classified and reported through `captcha_status`.
BloodX does not solve CAPTCHAs.

## Configuration

| Variable | Meaning | Default |
| --- | --- | --- |
| `BLOODX_CDP_FALLBACK` | CDP fallback endpoint, `host:port` | probes `127.0.0.1:9223` |
| `BLOODX_MODE` | `auto`, `native`, or `fallback` | `auto` |
| `BLOODX_TIMEZONE` | Identity timezone | system timezone |
| `BLOODX_CORES` | Profile core-count override | host core count |

## Project structure

```text
bloodx-browser/
├── workspace.blood     # Blood workspace: engine, cdp, controller
├── package.lock        # Pinned package versions
├── engine/             # BloodX Engine — pure Blood, zero I/O
│   ├── native.blood    # HTTP parsing, page model, embedded-state extraction
│   ├── dom.blood       # HTML parser, selectors, snapshot, table extraction
│   ├── js.blood        # Bounded JavaScript subset
│   ├── identity.blood  # Sealed identity profile and coherence checks
│   ├── snapshot.blood  # Text/Markdown/links/forms extraction, @N refs
│   ├── challenge.blood # Challenge-page classification
│   ├── humanize.blood  # Pointer paths, wheel ticks, typing timing
│   ├── context.blood   # Isolated contexts, bounded history and buffers
│   └── router.blood    # Native-first routing, tab pool, teardown
├── controller/         # BloodX Controller — CLI and MCP server
│   ├── main.blood      # Command entry point
│   ├── mcp.blood       # MCP stdio server and tool dispatch
│   ├── native.blood    # Native fetch transport and native tools
│   ├── scrape.blood    # Scrape formats and network capture
│   ├── suite.blood     # doctor, bench, and the 40-site suite
│   └── tz.blood        # Environment, timezone, and host detection
├── cdp/                # CDP fallback adapter
│   ├── ws.blood        # WebSocket client
│   └── client.blood    # DevTools Protocol client, isolated contexts
├── scripts/
│   └── launch-cdp-fallback.sh
└── tests/
    ├── test_bloodx_static.py
    ├── run_1000_tests.py
    └── compare_context_dev.py
```

## Testing

```bash
python3 tests/test_bloodx_static.py    # static checks, no toolchain needed
BLOOD_CC=clang-19 blood test           # Blood unit tests
./bin/bloodx suite 40                  # 40-site suite
python3 tests/run_1000_tests.py        # 1,000+ execution harness
```

## Current limits

- Native HTTPS/TLS and DNS are not finished; HTTPS pages use the CDP
  fallback.
- Full JavaScript execution, rendering, and WebGL run on the fallback,
  not the native engine.
- No headed live-view UI, no HTTP MCP transport, and no autonomous
  agent loop yet; BloodX is driven by an external agent over MCP.
- Linux x86-64 only.
