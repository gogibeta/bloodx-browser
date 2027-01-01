<p align="center">
  <img src="docs/assets/banner.jpg" alt="BloodX Browser" width="100%">
</p>

<p align="center">
  <b>A whole agent browser in about 10 MB.</b><br>
  Built for AI agents, scraping and automation. Written from scratch in <a href="https://blood-lang.org">Blood</a>. No Chromium inside.
</p>

<p align="center">
  <a href="LICENSE"><img alt="Personal / Non-commercial License" src="https://img.shields.io/badge/license-Personal%20%2F%20Non--commercial-red"></a>
  <a href="#quickstart"><img alt="Linux x86-64 and aarch64" src="https://img.shields.io/badge/platform-Linux%20x86--64%20%7C%20aarch64-blue"></a>
  <a href="https://blood-lang.org"><img alt="Written in Blood" src="https://img.shields.io/badge/written%20in-Blood-red"></a>
  <a href="#use-it-with-your-tools"><img alt="87 MCP tools" src="https://img.shields.io/badge/MCP-87%20tools-green"></a>
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#what-its-for">What it's for</a> ·
  <a href="#numbers">Numbers</a> ·
  <a href="#commands">Commands</a> ·
  <a href="#use-it-with-your-tools">Playwright &amp; friends</a> ·
  <a href="#docs">Docs</a>
</p>

## Quickstart

**Linux x86-64 / aarch64**

```sh
curl -fsSL https://raw.githubusercontent.com/gogibeta/bloodx-browser/main/install.sh | sh
```

Open a new terminal. Check the install, then grab a page after its
JavaScript has run:

```sh
bloodx doctor
bloodx fetch https://example.com --dump markdown
```

That's it. No Chrome to download, no drivers, no external browser process.
The engine, the controller and the MCP server are all native Blood.

On Windows, run it inside WSL2 and point your MCP host at
`wsl.exe -e /home/<user>/.local/bin/bloodx mcp`. Installer flags and WSL2
notes live in [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

Btw, since you're here already, mind dropping a star? [![Star on GitHub](https://img.shields.io/github/stars/gogibeta/bloodx-browser?style=social)](https://github.com/gogibeta/bloodx-browser)

## What it's for

- **AI agents.** 87 MCP tools over stdio or multi-session HTTP, with compact
  `@N` snapshots and diffs instead of full DOM dumps, so agents spend tokens
  on the task, not the page.
- **Scraping.** One visit returns Markdown, HTML, JSON, screenshot, images
  and captured network responses. Batch mode runs up to 100 URLs.
- **Saving everything.** `list_resources` / `save_resources` download every
  file a page loaded — scripts, styles, images, fonts, media, fetch/XHR —
  as a folder or ZIP, plus a HAR 1.2 export with credentials redacted.
- **Browser automation.** Native CDP, WebDriver Classic and BiDi servers,
  implemented in Blood, so Playwright-, Puppeteer- and Selenium-style
  clients connect without a Chromium download.
- **Many tabs, little RAM.** Unlimited logical tabs with auto-freeze:
  background tabs keep their metadata and session, drop their DOM and JS,
  and reload on switch. 100 tabs fit in about 10.5 MB.
- **Documents.** Native PDF export and PNG screenshots, no print pipeline
  borrowed from another browser.

## Numbers

Measured live on Linux x86-64, v0.91.0, zero environment variables:

| | BloodX |
| --- | ---: |
| Binary size | ~10.4 MB |
| Idle memory (PSS) | ~4.6 MB |
| 100 tabs (6 resident / 94 frozen) | 10.53 MB |
| 40-site suite | 35 PASS / 1 PARTIAL / 4 FAIL, median 382–453 ms |
| 20 Wikipedia tabs | 20/20 loaded, ~61 MB |
| CreepJS fingerprint | 0 / 0 / 0 |
| MCP tools | 87 |
| Regression suites | 76/76 green |

<sub>Suite and fingerprint numbers are from the v0.91.0 live run on our test
machine; heavy sites and bot walls vary by network. Google Search works in
repeat sessions (4/4 in that run); fresh-search stability is still being
improved. Full table and method: [docs/BENCHMARKS.md](docs/BENCHMARKS.md).</sub>

## Commands

| Goal | Example |
| --- | --- |
| Check the install | `bloodx doctor` |
| Open a page, print JSON | `bloodx goto https://example.com` |
| Get clean Markdown | `bloodx fetch https://example.com --dump markdown` |
| Get HTML / text / tree / JSON | `bloodx fetch https://example.com --dump html` |
| Save a PDF | `bloodx pdf https://example.com -o page.pdf` |
| Run a bounded agent task | `bloodx agent "find the pricing page" --url https://example.com` |
| Generate MCP client config | `bloodx integrate claude` |
| Start the MCP server | `bloodx mcp` |
| Start HTTP MCP + live view | `bloodx serve --port 8765` |
| Run the built-in benchmark | `bloodx bench` |

`bloodx version` prints the version. Every command also works from a source
build as `./bin/bloodx …`.

JavaScript runs jitless by default to keep the attack surface small. Hot
code can opt into the Maglev JIT tier with `--js-jit=maglev`; pages that hit
a compiler trap fall back to jitless automatically, per page, without
crashing the browser. Details: [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Use it with your tools

| Works with | Run |
| --- | --- |
| **MCP** (Claude Code, Codex, Cursor, OpenCode) | `bloodx mcp` |
| **Playwright / Puppeteer** (CDP) | `bloodx devtools --remote-debugging-port 9222` |
| **Selenium** (WebDriver + BiDi) | `bloodx webdriver --webdriver-port 4444` |
| **HTTP**, from any language | `bloodx serve --port 8765` |
| **Command line** | `bloodx fetch https://example.com --dump markdown` |

Start it, then change one line in the script you already have.

**Playwright**

```js
const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
```

**Puppeteer**

```js
const browser = await puppeteer.connect({ browserURL: 'http://127.0.0.1:9222' });
```

**Selenium**

```python
browser = webdriver.Remote('http://127.0.0.1:4444', options=webdriver.ChromeOptions())
```

**MCP**, for Claude Code and friends (they start it themselves)

```sh
bloodx integrate claude     # or: opencode, cursor, rakazo, all
```

Or add it manually:

```json
{
  "mcpServers": {
    "bloodx": { "command": "bloodx", "args": ["mcp"] }
  }
}
```

The 87 tools cover navigation, reading, interacting, cookies and storage,
network and console logs, scraping, resources/HAR/PDF, tab freeze control
and status. Full list: [docs/MCP.md](docs/MCP.md).

Servers bind localhost by default and cost nothing when not started.

## Good to know

It's early, and it's moving fast. Not there yet:

- **No CAPTCHA solver.** Turnstile, hCaptcha, reCAPTCHA and DataDome
  challenges are detected and reported, never bypassed.
- **Sites that block bots** may block this one too. BloodX keeps one sealed
  identity profile and reports gaps instead of faking them.
- **Screenshots** are a structural software-rasterized viewport, not full
  CSS/Flexbox pixel layout.
- **Linux only** for now (x86-64 native, aarch64 cross-compiled). macOS and
  Windows need native SDK linking; WSL2 works today.
- **It hasn't had a security audit.** Don't open pages you don't trust on a
  machine with secrets.

## Docs

[MCP tools](docs/MCP.md) · [Configuration](docs/CONFIGURATION.md) ·
[Architecture](docs/ARCHITECTURE.md) · [Benchmarks](docs/BENCHMARKS.md) ·
[DevTools parity](DEVTOOLS_PARITY.md) · [JS engine](V8BRIDGE.md)

## Build from source

<details>
<summary>Four lines and a coffee.</summary>

```sh
git clone https://github.com/gogibeta/bloodx-browser.git && cd bloodx-browser
sh scripts/vendor_v8_blood.sh   # fetch pinned v8-blood into deps/v8-blood
BLOOD_CC=clang-19 blood build controller -o bin/bloodx
./bin/bloodx doctor
```

Needs the Blood toolchain (v0.0.25) and `clang-19` / `lld-19`.
[How the code is laid out](docs/ARCHITECTURE.md).

Run the tests:

```sh
BLOOD_CC=clang-19 blood check
BLOOD_CC=clang-19 blood test
./scripts/run_all_tests.sh
```

</details>

## License

BloodX is source-available for **personal, non-commercial use only** under
the [BloodX Personal / Non-Commercial License](LICENSE). Companies and other
organizations may not use BloodX in a product, service, or business, or copy
or redistribute it, without prior written permission from the copyright
holder. Third-party components remain under their own licenses; see
[NOTICE](NOTICE).

**Why it exists:** we wanted an agent browser that starts instantly, sips
memory, and speaks MCP, CDP and WebDriver natively — without shipping a
whole Chromium to do it. So we built the engine in Blood.
