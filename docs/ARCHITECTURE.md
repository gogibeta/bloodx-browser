# Architecture

<p align="center">
  <img src="assets/architecture.jpg" alt="BloodX architecture" width="100%">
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
