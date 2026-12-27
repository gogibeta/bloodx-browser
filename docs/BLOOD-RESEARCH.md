# Blood Research — patterns for building a browser in Blood

Date: 2026-12-27. Sources: 39 X posts read via FxEmbed `/api/2/status/{id}`
(descriptive UA, never x.com browser; all 39 returned 200), blood-lang.org +
its `llms.txt`, and web search for package/guide detail. Post claims are
**author-reported, not independently verified here** — treat every number as a
hypothesis to re-measure same-IP / same-suite before believing it.

## TL;DR verdict

Blood (Anomaly/OpenCode, announced 2026-12-22, ~0.0.19–0.0.23 in these posts)
is a pre-alpha, MIT, memory-safe systems language: native + WebAssembly, no GC,
no lifetime annotations, typed effects (`needs`/`fails`/`provide`), built-in
property tests + model checking, `@derive` comptime codegen, and a batteries
repo (native GPU `pkg/ui`, `pkg/http`, `pkg/html`, `pkg/mcp`, SQL, …).
blood-lang.org itself warns: *early pre-alpha, no backward compatibility
before 1.0, cryptography and TLS unaudited — do not use in production.*

For a MoliPanda-style browser the actionable lesson is **not** "rewrite the
engine in Blood first". The ecosystem's wins cluster in three places:

1. **Control plane** — tiny native binaries exposing MCP/CDP/CLI over an
   existing engine (clot, native-kit, Bloodwright). 350–452 KB, ~55 MB RAM.
2. **Headless fetch→parse→snapshot pipeline** — Blood Browser / Hemoglobin /
   bareweb(Rust counter-example) show the scored surface is scraping accuracy,
   JS, interaction, screenshot, latency/throughput, memory — not full
   web-platform compat.
3. **Capability/effect architecture** — `needs`/`provide` services, linear
   handles, per-process isolation, no-JIT/capability-restricted engine
   (Hemoglobin) map cleanly onto tab/process sandboxing and deterministic
   agent control.

Recommended experimental slice (see §9): Blood control plane + http/html/
snapshot/MCP packages first, engine behind FFI/CDP, native UI only for a
shell/inspector. Do not bet TLS, crypto, or JS-engine correctness on Blood yet.

---

## 1. Language core relevant to a browser

### Ownership without lifetimes
- One writer or many readers; single owner frees; no GC, no hidden refcounting
  (explicit `.clone()`). Call site states access: `f(x)` read borrow,
  `f(mut x)` exclusive, `f(move x)` transfer. Borrowed `view str`/`view`
  origins are compiler-tracked; a live view blocks mutation of its container
  and cannot escape its owner. No `'a` in signatures:
  `fn longer(x: str, y: str) -> view str`.
- Browser mapping: DOM/text buffers as owners, selector/snapshot code taking
  read views, mutation only through `mut` DOM handles. This is exactly the
  aliasing discipline a DOM/layout tree needs, without Rust lifetime plumbing
  through every node type — but the checker *has known gaps* (SECURITY.md via
  search results) and there is no `dyn`/associated types/generic trait
  methods; use enums, `<T: Trait>` bounds, or `service`+`layer`.
- Layout facts from secondary write-ups: `buf<T>`/`str` 24 B (str ≤23 B
  inline), `Box<T>` 8 B. Small-string inline helps attribute/tag storage.
- **Linear types**: `std.os.Fd`, `DirFd`, `Task<T,E>`, `Shared<T>`, DB handles
  must be consumed exactly once (`linear_not_consumed`). Map sockets, tab
  handles, screenshot buffers, and spawned fetch tasks to linear types so
  leaks/double-close are compile errors.
- Zero `unsafe` in normal packages; `std.Unsafe` restricted to std/compiler/
  local packages declaring `ffi`. External deps cannot smuggle unsafe — good
  supply-chain story for a browser, if the checker gaps close.
- Traps: closures are second-class and cannot declare failures; no `import`
  statements yet (full paths, e.g. `std.sys.Fs`); only `//`/`///` comments;
  `let i: u64 = 0` not `let mut`; Map/Set unseeded — use `std.SecureMap` for
  untrusted keys (critical: header/cookie/JS-object maps are attacker-keyed).

### Effects: needs / fails / provide
```blood
fn save_note(path: str, body: [u8]) -> u64
    needs { std.sys.Fs, std.sys.Clock }
    fails { std.sys.IoError } { ... }
```
- `needs` = services used, `fails` = error types, `provide` at `main`/`test`
  boundary chooses implementations; resolution is compile-time, no DI
  container. Tests swap `MemFs`, fixed clock, fake network.
- Browser mapping (the strongest idea in the language for us):
  - Services: `Net`, `Fs` (profile/cache), `Clock`, `Random`, `Scheduler`,
    `Process` — exactly the capability set `pkg/http` declares. A pure
    snapshot/markdown renderer should declare **none** of them.
  - Deterministic agent runs: provide fixed clock + seeded random + recorded
    network in tests; live layers in prod. Same code path, no mocks.
  - Capability gating per tab/origin: only the network layer gets `Net`;
    renderer/parser packages get `caps: []`. Note the open issue that
    `http.HtmlBuf`/`SafeHtml` currently drag in all http caps, blocking pure
    view packages — split/verify before depending on it.
  - blood.cpp claim "zero network access (enforced by the Blood compiler)"
    is this mechanism marketed; verify what the package manifest actually
    enforces before trusting it as a sandbox boundary.
- Errors: `fail`, `?` propagate, `??` default, `try/catch`; `defer` runs on
  structured exits but **traps skip defers**; `errdefer` cannot fail.

### Verification built in
- Refinement types: `type Month = u8 where self >= 1 && self <= 12`;
  literal violations rejected at compile time, `.check()` validates runtime
  input. Map to viewport sizes, port, status code, zoom, timeout budgets.
  Caveat: `requires`/`ensures` contracts are **runtime checks, not proofs**.
- Property tests with shrinking + deterministic replay (`std.Tape`,
  `random.draw<T>()`). Map to HTML/CSS parsers, URL parser, cookie parser:
  generate, shrink, replay seed in CI.
- Model checking (`pkg/verify`, `verify.spec<Model,State,Action>` explores
  reachable states, shortest counterexample path). Map to navigation/tab
  state machine: never both "loading" and "closed", never screenshot a
  detached frame, airlock-style invariants for permission prompts.
- Incremental compilation: body-only change reuses caller type-checks,
  reruns only affected tests; claim ~0.2 s single-line check on Blood's own
  3.6 M-line repo. This is the agent-loop feature: `blood check`/`blood test`
  after every edit, plus shipped `skills/blood/SKILL.md`, `blood guide`,
  `blood map --sig`, `blood show --docs` (greppable, offline).

### Concurrency & performance primitives
- Structured concurrency: `scope` waits for all tasks incl. cancellation
  cleanup; `all`, `race`, `race_ok` (first success cancels rest — site's
  example races 4 regional fetches, cancel 28 ms / return 34 ms),
  `with_timeout`, `par_map`, inline `Mutex<T>`, linear `Channel<T>`.
  Map: subresource fetching, speculative navigation, screenshot vs timeout.
- SIMD without unsafe: `std.simd.u8x32` load/compare, bounds check hoisted
  when loop condition proves it. Map: text search in page, HTML tokeniser
  byte scanning — the ripgrep-style benchmark (below) is this path.
- `@derive` comptime: a Blood function generates code at compile time —
  `std.Json`, `cli.Command`, `http.Api` (router **and** client from one
  definition), `sql.Row`, SoA columns (`derive-soa`). Map: CDP/MCP tool
  schemas, snapshot JSON, DOM struct-of-arrays columns for cache-friendly
  layout/style passes.
- Wasm: `wasm32-wasip1` + `wasm32-unknown`; secondary claim ~70 KB gzipped
  module vs Rust ~96 KB on Anomaly's 6-workload bench. Same UI code can run
  macOS/Linux/browser — useful for an inspector UI, not for the engine.

## 2. Packages: http / html / mcp / ui

| Package | What it gives a browser | Caveat |
|---|---|---|
| `pkg/http` | Client+server; `@derive(http.Api)` router+client, testable **without opening a socket**; Linux `io_uring` Exchange servers (0.0.23); `HtmlBuf`/`SafeHtml` escaping | TLS unaudited; HTTP/1.1-only in one Rust→Blood port (no cleartext h2, large downloads ~30% slower, >10 min downloads may cut off); caps monolith issue above |
| `pkg/html` | HTML parsing; 0.0.23 fixes CSS URLs / `noscript` | Maturity unknown; test against html5lib-style cases before trusting as parser core |
| `pkg/svg` | Nested viewports/gradients/strokes (0.0.23) | Screenshot fidelity depends on this + fonts |
| `pkg/ui` | Native GPU windows, controls, layout, text, animation; Elm-like `State`/`Msg`/`ui.Cmds<Msg>` update loop (site drum-machine: `on(mut s, move msg, mut cmds)`, `cmds.after(...)` timers, OS match `.Web/.Mac/.Linux`); `ui.web` separate for browser | Linux needs Clang 19+, Vulkan, wgpu-native v29, Wayland/XCB/xkbcommon/FreeType/HarfBuzz/Fontconfig; macOS Xcode CLT 16.3+ — heavy host deps vs "tiny binary" story |
| `pkg/mcp` | Core MCP server for **one client** (stdio); types `mcp.Tool/Resource/Prompt` | Multi-client/streamable-HTTP/auth/tasks/apps need community `mcpx` (jamesward/blood-mcp) or ericfode/blood-mcp (`pkg/mcp` protocol caps-free + `pkg/mcp_http`); both pre-alpha, protocol revisions churn (2025-11-25 / 2026-07-28) |
| `sql`/`bsqlite`/`pg`/`redis`/`kv` | `@derive(sql.Row)`, SQLite written in Blood | Browser storage (history/cookies) could use bsqlite, but audit/format stability unknown |
| `tui`/`terminal`/`vt`/`motion` | Terminal UI | Agent-facing log/trace viewer (cf. BloodTrace) |
| `verify`, `grammar`, `proto`, `yaml`, `jsonrpc` | Model checking, parsers, RPC | CDP is JSON-RPC-ish over WebSocket — `jsonrpc` + derive schemas is the natural CDP layer |

Derive-driven MCP pattern (community): `@derive(mcpx.ToolService)` on a
`service` generates the `mcpx.Tools` layer; `@derive(std.JsonSchema)` keeps
tool schema and decoder from drifting; service stays callable directly and
swappable in tests via `provide`. That is the cleanest agent-control API
shape seen: **one service definition → MCP tools + direct calls + fakes**.

## 3. Browser-shaped projects in the 39 posts

### Blood Browser (@mynameisyahia, quoted repeatedly)
26 MB single file, zero Chromium, custom JS engine, screenshots,
Playwright/Puppeteer/Selenium support, MIT. Claims vs lightweight headless
Chromium: ~4× faster, 97% less memory, 94% less CPU. Independent-ish checks:
~375 ms vs Chromium ~410 ms on one task (theunwindai); athrix benchmarks
below. Lesson: compatibility surface is the automation protocols
(CDP/Playwright), not the full web platform. Screenshot + markdown + PDF
outputs for agents.

### Hemoglobin (@promptsson) — the architecture post
From-scratch browser in Blood, ~15 MB single binary, Linux: HTML/CSS/JS/Wasm/
layout/rendering/fonts/media/networking/windowing all in Blood;
**kernel-enforced process isolation, capability-restricted engine, no JIT**,
native CLI + MCP automation, native plugin system; YouTube playable; author
warns do not daily-drive until crypto/TLS audited. This is the template to
study: capability restriction + no JIT trades peak JS speed for a sandbox
story an agent browser actually wants. Multi-process + capability gates
(cf. Vixen in search results: "100% pure zero-unsafe Blood capability-gated
multi-process browser", ~20k LOC) is the recurring shape.

### Bloodwright (@raihankhan_rk)
Drop-in Playwright alternative, 1-line import swap (JS/TS & Python), works
with Blood Browser/Chrome/Chromium/Edge/Brave/any CDP endpoint,
zero-driver Direct CDP mode + native Blood 0.0.23 driver foundation,
19/19 Playwright parity & computer-use evals on Chromium & Blood Browser.
Lesson: **engine-agnostic CDP driver** de-risks the engine choice; parity
evals (19/19) are the metric, not stars.

### native-kit (@dwhitedesign)
452 KB, "killed Chromium": background browser tabs + hardware media for Mac
apps/agents, embedded WebKit, 11.4× faster warm screenshots, 478× smaller,
cursor never moves. Lesson: reuse platform WebKit via FFI for rendering,
Blood for the control/media shell — smallest binary in the set, macOS-only.

### clot (@benbykovski; Windows port @vertopolkaLF 166 KB)
350 KB binary (385 KB measured later), Blood + Objective-C, native macOS
screen studio, click-zoom, 60 fps hardware H.264, 55 MB RAM (77 MB measured),
MCP server so agents record their own demos; `clot record`,
`codex mcp add clot -- clot mcp`; only ~500 lines are Blood, recording is
Objective-C. **Pattern: thin Blood shell + platform FFI for the hard part +
MCP as the agent interface.** Note name collision: `clot` (michidk) is a
different config/CLI library in awesome-blood.
