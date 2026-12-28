<div align="center">

# BloodX Browser

**A whole agent browser in a 1.2 MB file.**

Written in [Blood](https://blood-lang.org). Native engine, 64-tool MCP server,
and one-visit scraping — built for AI agents that need pages fast and cheap.

[![Platform](https://img.shields.io/badge/platform-Linux%20x86--64-blue?style=flat-square)](#installation)
[![Written in Blood](https://img.shields.io/badge/written%20in-Blood-red?style=flat-square)](https://blood-lang.org)
[![MCP tools](https://img.shields.io/badge/MCP-64%20tools-purple?style=flat-square)](#mcp)
[![Binary size](https://img.shields.io/badge/binary-1.2%20MB-green?style=flat-square)](#numbers)
[![Idle memory](https://img.shields.io/badge/idle%20memory-~1.3%20MB-green?style=flat-square)](#numbers)

[Quickstart](#quickstart) · [What it's for](#what-its-for) · [Numbers](#numbers) ·
[Commands](#commands) · [MCP](#mcp) · [Scraping](#scraping) · [How it works](#how-it-works)

</div>

---

## Quickstart

**Linux x86-64** — one line:

```bash
curl -fsSL https://raw.githubusercontent.com/gogibeta/bloodx-browser/main/install.sh | sh
```

Open a new terminal, then grab a page:

```bash
bloodx goto https://example.com
```

Check the install:

```bash
bloodx doctor
```

Start the MCP server for your agent:

```bash
bloodx mcp
```

That's it. No Chromium to download for the native engine, no drivers,
nothing else to install. The installer clones the source, builds it with
the Blood toolchain, and puts `bloodx` on your `PATH`. Run it again to update.

> Prefer to read before you run? Download
> [`install.sh`](https://raw.githubusercontent.com/gogibeta/bloodx-browser/main/install.sh)
> first, or [build from source](#build-from-source) in four lines.

## What it's for

- **AI agents.** A 64-tool MCP server is built in, so Claude Code, Codex,
  Cursor, and OpenCode can browse with it directly.
- **Scraping in one visit.** Markdown, HTML, screenshot, images, bytes,
  structured JSON, custom parsing, and background network responses —
  all from a single page load, each format reporting its own success.
- **Low-token reading.** Compact snapshots with stable `@N` / `[eN]`
  element refs instead of full DOM dumps. Your agent reads less,
  clicks precisely.
- **Fast light pages.** Static pages return immediately, with no
  hydration wait. Heavy pages escalate once to a CDP fallback, then
  demote back so browser processes never pile up.
- **Honest identity.** One sealed profile — user agent, platform,
  timezone, locale, screen, cores — applied before page scripts run,
  with live gaps measured and reported instead of faked.

## Numbers

Measured on a 4 vCPU / 8 GB Linux box, 40-site suite, same list and order
for every run:

|  | BloodX |
| --- | ---: |
| Binary size | **1.2 MB** |
| Idle memory (controller) | **~1.3 MB** |
| Peak memory (controller, 40 sites) | **~3.3 MB** |
| Cold start | **~1 ms** |
| Example page, Markdown + HTML | **328–495 ms** |
| Median navigation, 40 sites | **304–391 ms** |
| 12k-row extraction | **4–6 ms** |
| Google searches | **3/3** |
| Sites passing, 40-site suite | **32 pass / 1 partial / 7 fail** |
| MCP tools | **64** |

The native engine does the light work. Pages that need full JavaScript,
rendering, or HTTPS transport escalate to an optional CDP fallback —
see [How it works](#how-it-works) and [Current limits](#current-limits).

## Commands

| Goal | Command |
| --- | --- |
| Open a page and print the result | `bloodx goto https://example.com` |
| Check the install | `bloodx doctor` |
| Print the sealed identity profile | `bloodx identity` |
| Run the built-in benchmark | `bloodx bench` |
| Run the 40-site suite | `bloodx suite 40` |
| Start the MCP server | `bloodx mcp` |

## MCP

BloodX MCP speaks the Model Context Protocol over stdio. Register it once
and your agent starts it itself:

```bash
claude mcp add bloodx -- "$(command -v bloodx)" mcp
codex mcp add bloodx -- "$(command -v bloodx)" mcp
```

Any other MCP client takes the standard config:

```json
{
  "mcpServers": {
    "bloodx": {
      "command": "bloodx",
      "args": ["mcp"]
    }
  }
}
```

To enable the optional CDP fallback, add the endpoint to `env`:

```json
{
  "mcpServers": {
    "bloodx": {
      "command": "bloodx",
      "args": ["mcp"],
      "env": { "BLOODX_CDP_FALLBACK": "127.0.0.1:9223" }
    }
  }
}
```

### Tools

64 tools, grouped by job:

| Group | Tools |
| --- | --- |
| **Navigation** | `goto` `smart_goto` `back` `forward` `reload` `tabs` `new_tab` `close_tab` `switch_tab` `switch_engine` `wait` `viewport` |
| **Reading** | `text` `markdown` `html` `snapshot` `links` `images` `headings` `forms` `find` `table_rows` `extract` `screenshot` |
| **Interacting** | `click` `type` `fill` `press_key` `scroll` `mouse_wheel` `drag` `select` `check` `upload` `evaluate` `init_script` |
| **State** | `cookies` `import_cookies` `export_storage_state` `import_local_storage` |
| **Network** | `network_log` `network_body` `network_responses` |
| **Scraping** | `scrape` `scrape_batch` `scrape_markdown` `scrape_html` `scrape_screenshot` `scrape_images` `scrape_bytes` `scrape_json` `scrape_parse` `scrape_network` |
| **Status** | `health` `setup_verify` `captcha_status` |
| **Aliases** | `tree` `eval` `list_tabs` `get_cookies` `set_cookie` `detect_challenge` `engine_status` `fast_page_data` |

Element tools accept a CSS selector or a snapshot ref such as `@3` or
`[e3]`. Mouse and typing input is humanized: curved pointer paths at
125 Hz, native wheel ticks, and realistic key timing.

## Scraping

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

| Format | What you get |
| --- | --- |
| `markdown` | Clean Markdown of the main content |
| `html` | Rendered HTML |
| `screenshot` | PNG of the viewport |
| `images` | Every image on the page, inline SVG included |
| `bytes` | Raw response bytes |
| `parse` | Fields extracted with your CSS-selector rules |
| `json` | Structured data matching your schema |
| `highlights` | Passages matching your query |
| `product` | Product data, when the page has it |
| `network` | Background API responses matching your URL patterns |
| `changes` | What changed since the last visit |

Network capture is the one to know: `networkParams.urls` takes 1–10
wildcard patterns (`*` is the only wildcard, matching is case-sensitive,
against the full URL) and returns each matching background response —
prices, stock, search results — as `url`, `status`, `contentType`,
`body`, and `encoding`, capped at 20 responses, 2 MiB each, 8 MiB total.
Set `parse_json: true` to also get the parsed JSON body.

`sharedParams` supports `waitFor` (milliseconds or a CSS selector), up
to 5 `actions` (`perform`, `scroll`, `waitFor`, `wait`),
`mainContentOnly`, `viewport`, and `theme`. Every format reports its
own `{requested, success, data, error_code, message}`, so one failed
format never hides the rest; `isPartial` marks mixed results, and
fields BloodX cannot honor are listed in `unsupported_fields` rather
than silently ignored. `scrape_batch` runs the same request over up to
100 URLs.

## How it works

BloodX has two paths and picks between them per request:

```text
            ┌─────────────────────────────────────────────┐
 request ──▶│  BloodX Controller (CLI + MCP, ~1.3 MB)     │
            │                                             │
            │  1. BloodX Engine — native, pure Blood      │
            │     parse · extract · snapshot · identity   │
            │                                             │
            │  2. CDP fallback — optional, external       │
            │     full JS · rendering · HTTPS · cookies   │
            └─────────────────────────────────────────────┘
```

1. **BloodX Engine (native).** Pure Blood, no external browser process.
   It parses HTML into a node arena, extracts text, Markdown, links,
   forms, tables, and compact snapshots, reads embedded page state
   (`__NEXT_DATA__`, JSON-LD, meta tags), and runs a bounded JavaScript
   subset for identity reads and simple hydration. The engine has zero
   I/O capability (`caps: []`); the controller owns all networking.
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

## Installation

| Requirement | Notes |
| --- | --- |
| Operating system | Linux x86-64 |
| Blood toolchain | v0.0.25, for building |
| C compiler | `clang-19` and `lld-19`, selected with `BLOOD_CC=clang-19` |
| CDP endpoint | Optional. Only for HTTPS transport, full JavaScript, screenshots, and interactive tools |

The one-line installer checks these, clones or updates the source in
`~/.local/share/bloodx-browser`, builds `bin/bloodx`, links it into
`~/.local/bin`, and runs `bloodx doctor` to verify.

To enable the optional CDP fallback:

```bash
scripts/launch-cdp-fallback.sh &
BLOODX_CDP_FALLBACK=127.0.0.1:9223 bloodx goto https://example.com
```

## Build from source

**Four lines.**

```bash
git clone https://github.com/gogibeta/bloodx-browser.git
cd bloodx-browser
BLOOD_CC=clang-19 blood build controller -o bin/bloodx
./bin/bloodx doctor
```

`doctor` verifies the engine, identity profile, timezone, host cores,
fallback configuration, and memory use, and prints the result as JSON.

## Project structure

```text
bloodx-browser/
├── install.sh          # One-line installer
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
