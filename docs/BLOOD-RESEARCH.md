# Blood Research — patterns for building a browser in Blood

> BloodX note (v0.4.0): this repo is **BloodX**, a native Blood engine
> (`engine/`, primary) with an optional external CDP fallback adapter
> (`cdp/`, `BLOODX_CDP_FALLBACK`). MoliPanda mentions below are reference
> comparisons, not this product's architecture or name.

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

### BloodQL (@heyuros / @bloodql_app)
Database GUI (Postgres/MySQL/SQLite/ClickHouse, later Cloudflare D1), macOS+
Linux, MIT: opens in milliseconds, scrolls a million rows without dropping
a frame, 640-table ERD in 62 ms, MCP, agent-built dashboards. Browser
mapping: virtualised rendering (only visible rows) is the same technique
for DOM tree / network log / console viewers; ERD-in-62 ms suggests layout
of large graphs is viable in `pkg/ui` if data is columnar.

### Vessel (@handotdev) — server pattern
React framework, native Blood server: 18× faster than Next.js App Router in
their catalog benchmark, forms work with zero JS, SSR by default, 883 KB
SDK, MIT. Independent test: built <0.5 s, Blood vs Node server same speed on
a small test. Lesson: SSR/zero-JS-first rendering is both a product pattern
(snapshot/markdown for agents) and a benchmark trap (catalog bench ≠ real
app). Name collision: `vessel` (cabrinha) is a Kubernetes client on Blood
http+yaml.

### UI ecosystem
- blood-ui (@theCTO): "13.9× faster than gpui", author says don't use it —
  benchmark without methodology, treat as noise until reproduced.
- BloodHeroUI (@serg_vecher): 69 components, 245 Lucide icons, GPU
  animations, macOS/Windows/Linux/Web; launch video made in Bloodshot.
- @withden_ blood-ui component "handy for AI agents"; @BitByBen asking
  whether to port or reuse a native UI framework — ecosystem is days old,
  no settled framework. For a browser shell, `pkg/ui` + own components is
  safer than betting on a community kit.
- Blood Bot (@elie2222): Electron→Blood desktop client 666 MB→18 MB,
  idle RAM 321→73 MB, active 708→186 MB, CPU/100 chat switches 6.65→0.82 s.
  Realistic shell numbers: ~18 MB / 73 MB idle is the honest Blood desktop
  footprint, not 350 KB (that's FFI-shell territory).
- Bloodcast 4 MB launcher, skybleed 8.2 MB Wayland visual-desktop agent
  (zero DOM/CDP, 60 fps capture), BloodTrace agent flight-recorder
  (Codex/Claude/Gemini/OpenCode replay) — all reinforce: small native
  agent-adjacent tools are Blood's proven niche.

### Other signals
- Bloodshot (Anomaly film studio, ~5 MB, zero runtime deps, frame-parallel
  rendering), Blender-Blood (27,247 lines, 12 parallel agents, 4.2 MB,
  57.82 MRays/s Metal, 0 unsafe), blood.cpp (491 KB, Metal, shared KV cache,
  2.7× 16-agent decode vs llama.cpp), Muse Glimmer port (62× cold boot),
  uq 2 MB, bloodtop ~1 MB (57% less CPU, 20% less peak RAM vs btop),
  Leech disk analyser, blood-pdf, Firecrawl Local rebuilt, Android app with
  zero Kotlin via JNI/Compose metadata. Pattern: agent-written ports of
  known tools, size/RAM wins, correctness asserted by tests vs original.

## 4. Benchmarks — read sceptically

| Claim | Source | Caveat |
|---|---|---|
| Blood Browser 95.1 > Obscura 87.9 > Lightpanda 79.7 > Chromium 73.0 (11 tools) | @athrix_codes | Scoring weights/methodology in linked repo, not post; composite score, not raw timings |
| Blood Browser 99.98, Camoucat 88.05, Obscura 86.19, Moli 77.45, Lightpanda 75.55 (51 tools), 340.3 jobs/sec; Ladybird fastest GPU test | @athrix_codes | Same author/method as above — one harness, however open; near-100 score suggests ceiling/normalisation effects |
| bareweb (Rust, zero crates.io deps) 2.48 MB vs Blood Browser 27.46 MB, 1.77× faster article→markdown (2.92 vs 5.18 ms), 1.73× faster 100-page crawl | @Chetan_m_ | Direct counter-example: disciplined Rust beats Blood Browser on size+speed for fetch/extract; language ≠ architecture |
| "Blood gets bodied by a scripting language" | @natebirdman | No data in post; reminder that naive Blood loses to tuned anything |
| ripgrep-style search 2.37× (36.3 vs 86.2 ms, 50 MB log), words 2.09×, folder count 1.49× | blood-lang.org | Vendor bench, SIMD path; full results linked to GitHub benchmarks repo |
| Vessel 18× Next.js; blood-ui 13.9× gpui; native-kit 11.4× warm screenshots | authors | Single-workload, author-run |
| Blood vs Rust (land, 67k LOC port): Blood 99 ms vs Rust 473 ms splitting source; 32 s cold server build; but DB calls 14% slower, job queue 11% fewer req/s | @rs545837 | Most credible post in set: same team, same Mac, both directions reported |

Rules for our own bench: same machine/IP, same suite as MoliPanda/Cloak
rounds, report size+idle/peak RAM+token counts, separate solver-injected
from in-browser results, and include a Rust control (bareweb proves the
control can win).

## 5. Rust → Blood (and back)

- @rs545837: ported ~67,000 lines of Rust (land) to Blood, learned missing
  Rust settings, went back: rebuild after 1-line change 28 s→<5 s, hashing
  3.1→0.9 s, queueing 3.89→0.10 ms, million-event read ~15% faster — from
  two lines of Rust config + noticing slow code. Blood still won source
  splitting and cold build; lost DB/queue throughput.
- paint2blood (search): ports Python/Go/TS/Rust to Blood and checks result
  against original. blood-anything: record original, replay same inputs on
  port, diff. Napkin Canvas: 164k lines Rust→Blood by agents in ~36.7 h
  (author claim). robrowser port: 320,483 filenames match Rust exactly;
  diffs were HTTP/1.1-only, regex lookahead slowness (`.*\.imf$` 3 s vs
  0.01 s), 501 unknown methods, download limits.
- Takeaway: porting is agent-cheap; **differential testing against the
  original is the quality gate**. For MoliPanda, port a leaf module
  (snapshot/markdown, MCP server) with replay-diff, not the engine.
  Also steal the meta-lesson: benchmark the Rust original properly first —
  config may close the gap without a rewrite.

## 6. Architecture patterns to copy

1. **Thin shell + FFI core** (clot/native-kit): Blood owns CLI/MCP/state,
   platform code (ObjC/WebKit/Metal/Wayland) owns capture/render. Declare
   `ffi` only in that package; everything else zero-unsafe.
2. **Engine-agnostic CDP driver** (Bloodwright): Direct CDP mode first,
   native driver second; parity evals as CI gate.
3. **Capability-restricted, no-JIT engine option** (Hemoglobin): process
   per tab, kernel isolation, effects manifest per package (`caps: []`
   for parser/renderer), JIT as opt-in layer, not default.
4. **Service/layer control plane** (mcpx derive): one `service` definition
   → MCP tools + HTTP API (`http.Api`) + direct calls + test fakes via
   `provide`. Schemas derived, never hand-synced.
5. **Elm-style UI state** (`pkg/ui` drum machine): `State` + `Msg` +
   `Cmds` (timers/effects as commands), OS branch at view edge only.
   Browser chrome/inspector fits this exactly; page rendering does not.
6. **Virtualised everything** (BloodQL): million-row scroll = DOM/network/
   console viewers render visible window only; columnar (SoA derive) data.
7. **SSR/zero-JS snapshot path** (Vessel): server-rendered markdown/HTML
   snapshot as first-class output for agents; JS execution is an upgrade,
   not a prerequisite.
8. **Deterministic replay** (BloodTrace + property-test seeds + provide
   fakes): record tool events, clock, random, network; replay failures
   exactly. This is the debugging story agent browsers lack today.
9. **Model-checked state machines** (`pkg/verify`): navigation, permission,
   download, and tab-lifecycle invariants with shortest counterexample.
10. **Single-binary distribution**: 350 KB–26 MB, no Electron/Chromium,
    `curl | sh` install, `blood update`, pinned toolchain per project,
    no telemetry/background update checks (per README summaries).

## 7. Risks / blockers

- Pre-alpha churn: 0.0.19→0.0.23 in days, `blood rewrite --pass` for syntax
  migrations, no compat before 1.0. Pin version; budget rewrite passes.
- Unaudited crypto/TLS + ownership-checker gaps: terminate TLS externally
  or use platform TLS via FFI for anything real; do not daily-drive
  (Hemoglobin author agrees).
- `pkg/http` gaps: h2, large/long downloads, regex/pathological patterns,
  caps monolith for HTML helpers.
- `pkg/ui` Linux host deps (Vulkan/wgpu/Wayland stack) vs headless-server
  deployment; Windows support immature (clot-win is a community port).
- No imports, second-class closures, no dyn/associated types: large
  codebases need enum/service discipline; check ergonomics at 20k+ LOC
  (Vixen/Hemoglobin scale) before committing.
- Ecosystem days old: name collisions (clot, vessel, blood-ui ×2),
  benchmark marketing, 1,300+ repos of unknown quality. Vet each dep;
  prefer first-party packages.
- JS engine is the hard part and nobody in these posts proves web compat:
  custom JS (Blood Browser), no JIT (Hemoglobin), WebKit reuse (native-kit)
  are three different bets; none equals Chromium/Firefox compat or
  fingerprint parity. Stealth/bot-check behaviour is unaddressed in all 39
  posts — assume worse than MoliPanda/Cloak until measured same-IP.

## 8. What to measure before building

1. Install pinned Blood (0.0.23+), run `blood guide`, skill file, examples;
   check Linux x86-64/arm64 + macOS arm64 archives exist for target hosts.
2. Spike `pkg/http` client: https fetch, redirects, gzip/br, cookies,
   h2 absence impact, large download, timeout/cancel via `race_ok`.
3. Spike `pkg/html` + `pkg/svg`: parse real pages, compare DOM/snapshot vs
   current MoliPanda output on the standard suite; property-test parser.
4. Spike `pkg/mcp` (stdio, one client) vs mcpx (HTTP, multi-client):
   tool schema derive, token cost per snapshot, latency.
5. Spike `pkg/ui` headless/inspector on Linux: host deps, idle/peak RAM,
   screenshot path (GPU vs FFI capture à la clot/native-kit).
6. Re-run athrix-style scoring + our suite on Blood Browser, Hemoglobin,
   bareweb, Obscura, Lightpanda, MoliPanda — same IP, same pages.

## 9. Recommended experimental build order

1. **blood-control**: MCP+CDP control plane in Blood over existing engine
   (clot/Bloodwright pattern). Success = parity evals + token/RAM numbers.
2. **blood-snapshot**: http fetch → html parse → markdown/snapshot,
   `caps: []` renderer, property tests, differential vs current output.
3. **blood-shell**: `pkg/ui` inspector (virtualised DOM/network/console,
   BloodQL pattern) + BloodTrace-style replay log.
4. Only then evaluate engine-in-Blood (Hemoglobin/Vixen study) with
   model-checked tab/navigation state and capability manifests.
Keep Rust original as control at every step; a step that loses to Rust
(bareweb lesson) does not merge.

## 10. Source index (39 posts)

| ID | Author | Topic |
|---|---|---|
| 2136919372174372968 | @raihankhan_rk | Bloodwright Playwright alternative |
| 2137007493880373517 | @theCTO | blood-ui 13.9× gpui claim |
| 2136885724175888851 | @natebirdman | Blood beaten by scripting language |
| 2136795428419154401 | @klownDEV | BloodTrace agent recorder |
| 2136737172749513110 | @vertopolkaLF | clot-win 166 KB |
| 2136478747041681778 | @benbykovski | clot 350 KB, MCP install |
| 2136624665754001645 | @yam1c6a | blood.cpp Metal inference |
| 2136812199146647675 | @athrix_codes | 11-browser benchmark |
| 2137190515451867314 | @elie2222 | Blood Bot Electron→Blood |
| 2136961311531495599 | @bloodql_app | BloodQL Cloudflare D1 |
| 2137153239997141039 | @Chetan_m_ | bareweb Rust vs Blood Browser |
| 2137151765397049355 | @athrix_codes | 51-browser benchmark |
| 2136926046955917800 | @goldmixer2 | Rust→assembly vs Blood debate |
| 2136720632226390491 | @YoFishyFish | Android app, zero Kotlin |
| 2136878452850769931 | @serg_vecher | BloodHeroUI 69 components |
| 2136617840799261088 | @real_klea | Blood Browser viral/$15K |
| 2136667821572546905 | @ricfulop | Muse Glimmer port |
| 2136853601142341794 | @handotdev | Vessel React framework |
| 2136687239270736023 | @Layton_Gott | Bloodshot film studio |
| 2136608165168910470 | @chloevalesquez | Bloodcast 4 MB launcher |
| 2136803867409207534 | @withden_ | blood-ui component for agents |
| 2136835047194067375 | @ribelo_ | skybleed Wayland agent |
| 2136478423123996907 | @benbykovski | clot launch, 55 MB RAM, MCP |
| 2136504620117578214 | @promptsson | Hemoglobin browser architecture |
| 2136600291478798415 | @mynameisyahia | Blood Browser launch |
| 2136191737500766407 | @rammcodes | Leech disk analyser |
| 2136131020760170743 | @Av1dlive | Blender-Blood |
| 2136218581457310039 | @heyuros | BloodQL launch |
| 2136235914175340678 | @waynesutton | zerolang vs Blood vs Rust bench |
| 2136170406449131697 | @BitByBen | native UI framework question |
| 2135921774814441825 | @kaumnen | uq CLI 2 MB |
| 2135975657230442997 | @juminoz | C++/CPython speedup claim |
| 2136104749241929778 | @ikurotime | blood-pdf |
| 2136102143191113997 | @prasad_pilla | buildwithblood.com index |
| 2136069327107592654 | @sauryagur | bloodtop btop rewrite |
| 2135472601015427407 | @kitlangton | blood-lang.org launch |
| 2135881534389510453 | @max_kelly | Firecrawl Local in Blood |
| 2136059940510777375 | @dwhitedesign | native-kit 452 KB |
| 2135626832636743782 | @rs545837 | Rust→Blood→Rust 67k LOC lessons |

Docs: https://blood-lang.org/ , https://blood-lang.org/llms.txt
(examples checked on Blood 0.0.19; HTTP derive needs `http`, airlock needs
`verify`). Package/guide detail via web search 2026-12-27 (anomalyco/blood
0.0.23 release notes, awesome-blood, blood-mcp/mcpx READMEs, secondary
deep-dives) — verify against `blood guide` in the pinned toolchain before
coding against any API named here.
