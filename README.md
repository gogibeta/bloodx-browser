# MoliPanda Blood Experimental

Experimental rewrite of the moli engine + MoliPanda controller in the
[Blood](https://blood-lang.org) language. **New repo only** — existing
molipanda / moli / aicontrol repos and installs are untouched.

## Components (separate, both in Blood)

- `engine/` — moli engine rewrite: HTTPS fetch (identity headers, redirects,
  cookies), HTML DOM/text/markdown/links/headings/forms extraction.
  Tier-1 has **no JS execution** (honest limit).
- `controller/` — MoliPanda controller rewrite: tabs with pool cap 5
  (oldest evicted, page dropped — RAM teardown), MCP stdio server
  (goto/text/markdown/links/title/headings/forms/click_link/find/tabs/
  new_tab/close_tab/health), tier routing: script-heavy thin pages escalate
  to an optional blood-browser sidecar (`MOLIPANDA_BLOOD_SIDECAR` env),
  suite mode (40 sites).

No captcha solver. Turnstile etc. are detected/reported, never solved.

## Build (Blood 0.0.25, Clang 16+)

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood check && blood test
blood run engine.main -- json https://example.com/
blood run controller.main -- goto https://example.com/
blood run controller.main -- mcp
blood run controller.main -- suite
blood build controller.main -o ./molipanda-blood
```

## Status

Experimental v0.1.0. See `docs/BLOOD-RESEARCH.md` for language research.
