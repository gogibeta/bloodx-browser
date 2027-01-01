# BloodX MCP tools

## Tools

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

## Tab management & Auto-Freeze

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

- Formats: `markdown`, `html`, `screenshot`, `images`, `bytes`, `parse`,
  `highlights`, `json`, `product`, `network`, `changes`.
- `scrape_structured` returns title, headings, links, forms, table rows,
  images, text excerpt, and challenge report in one call.
- `scrape_batch` runs the same request over up to 100 URLs.
