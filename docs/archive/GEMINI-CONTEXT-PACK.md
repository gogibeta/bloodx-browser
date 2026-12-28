# Gemini Context Pack — Best Agent Browser in Blood (100% parity target)

> **BloodX rename (v0.4.0, supersedes naming below):** this project is
> **BloodX** — native Blood engine in `engine/` (fetch/DOM/JS-lite/identity)
> as the PRIMARY path, binary/MCP server `bloodx`, env `BLOODX_*` with
> `MOLIPANDA_*` legacy fallback, snapshot refs `data-bx-id`. External CDP
> is an OPTIONAL fallback (`BLOODX_CDP_FALLBACK`, labeled `cdp_fallback`),
> not a Lightpanda/Chromium tier. MoliPanda/moli mentions below are the
> reference architecture/provenance and historical measurements.

> Generic technical brief. No personal names, accounts, IPs, secrets, or credentials.
> Task for Gemini: deeply research, then design + build a complete agent browser
> in the Blood language that matches or beats the reference architecture below
> ("moli engine" + "MoliPanda controller") on the exact test suite in §7,
> faster and lighter. Do not claim parity you have not measured. Report
> claim-by-claim true/false/partial with numbers.

## 0. Public repos to study first

- Experimental Blood repo (current state, §8): https://github.com/gogibeta/molipanda-blood-experimental
- Blood language + docs: https://blood-lang.org/ and https://blood-lang.org/llms.txt
- Blood Browser: https://github.com/context-dot-dev/blood-browser
- Hemoglobin: https://github.com/G-man3207/Hemoglobin
- Dormer (Rust WebKit SDK, reference only): https://github.com/danielwh2/dormer
- Browser benchmark kit: https://github.com/Atharvsinh-codez/browser-benchmark
- Camoufox/Camoucat (Firefox-based, human-like identity): https://github.com/daijro/camoufox (now camoucat)
- Lightpanda: https://github.com/lightpanda-io/browser
- Obscura (Rust from-scratch engine, lessons): https://github.com/h4ckf0r0day/obscura

## 1. What we are building

Two separate components, both in Blood, one repo, working together:

1. **Engine** (moli logic): a real browser engine — network, HTML/CSS parsing,
   DOM, JavaScript execution, layout/rendering, identity/fingerprint coherence,
   media, workers, storage. This is the hard part; a fetch+regex extractor is
   NOT an engine and scored badly (§8).
2. **Controller** (MoliPanda logic): agent control plane — tier routing,
   tab/session management, MCP tools (44), teardown/RAM discipline,
   network observation, challenge detection/reporting.

Target: sites ≥37/2/1 of 40, Google 3/3, CreepJS ≤25/0/0, idle RAM ≤74 MB,
peak ≤873 MB, footprint ≤140 MB, cold start ~0.1 s, MCP 44/44 — i.e. beat
the Dec 16 reference (§7), not just match the weak Blood browsers.

## 2. Reference engine architecture (moli logic, upgraded)

- Native engine, not bundled Chromium. Reference binary ~113 MB engine +
  ~4.4 MB controller. Identity is **in the engine** (native getters), never
  JS stubs/proxies injected into the page — JS wrappers leak via
  `Function.prototype.toString`, descriptor inspection, worker realms.
- **Identity coherence is one object**: UA, platform, client hints, screen
  geometry, timezone, locale, fonts, voices, WebGL, audio, hardware
  concurrency, device memory, touch, plugins/PDF, battery, connection,
  storage quota, codecs — all drawn from one coherent device profile and
  validated fail-closed (impossible combinations rejected). Randomizing
  traits independently makes detection *worse*.
- Geometry example that passed: screen 1920×1080 > availHeight/outerHeight
  1048 > innerHeight 963, VisualViewport synced, native descriptors.
- Timezone: auto from egress IP (12 h cache), propagated to main realm AND
  workers/service workers; default-UTC while claiming another geo is a leak.
- Fonts: real host font packages + FontFace `local()` behaviour; measured
  1/51 → 8/51 after installing font packages. Honest Linux ceiling ~8–12/51.
  Fake `fonts.check()=true` / identical measureText = detectable, never do it.
- Voices: native speechSynthesis voices (4 measured), OS-matched.
- WebGL: real rendering (ANGLE/SwiftShader class), native `getParameter`
  (brand-check throws), unmasked vendor/renderer from identity,
  MAX_TEXTURE_SIZE 16384. Blank/null WebGL is a tell.
- Workers/service workers: same platform/OS/TZ as main realm (blob and
  non-blob). Worker desync (Win32 vs Linux) was a real measured leak.
- Network: TLS/JA4 + HTTP/2 fingerprint must match claimed browser/OS;
  header/cookie order coherent; Accept-Language = navigator languages;
  sec-ch-ua GREASE derived from identity. Real sendBeacon, `<a ping>`,
  favicon/preload, navigation timing.
- No fake canvas noise, no forged stubs, no toString Proxy — class-E fixes
  that backfire on CreepJS-class checks. Deletion + identity-in-engine +
  router/supervisor architecture beat adding stubs.
- `navigator.webdriver=false` natively; zero automation globals on window;
  evaluate/init-scripts in isolated world where possible.
- Challenge handling: detect + classify (Cloudflare/hCaptcha/reCAPTCHA/
  DataDome/Akamai/PX), report status, fast-fail unsupported captcha types
  (0.003–0.006 s) instead of burning 30 s. **No captcha solver defeat**
  (see §9).

## 3. Reference controller architecture (MoliPanda logic)

- **3-tier hybrid routing**:
  - Tier 1: native engine (light, default).
  - Tier 2: direct media stream.
  - Tier 3: Chromium fallback for script/media-heavy pages.
  - Auto-escalate on thin/script-heavy content, **auto-demote back**;
    single-browser-resident policy (engine process exits on escalation,
    respawns on demote, cookies migrate). Failure mode measured: Tier 3
    triggered on a Google SERP and never switched back → 3,830 MB RAM.
- **Teardown that actually frees RAM**: first Tier-3 tab in a disposable
  isolated BrowserContext (default context cannot be disposed);
  `Target.closeTarget`; verify heavy renderer process is gone and PSS
  drops. This failed 3 versions in a row before the isolated-context fix —
  test it explicitly, twice, cross-site (heavy video page → next site).
- **MCP 44 tools** (target list; implement all, tool-by-tool tested):
  goto/smart_goto, back, forward, reload, text, markdown, html, snapshot
  (accessibility tree + refs), screenshot, links, images, headings, forms,
  find, click, type/fill, press_key, scroll, mouse_wheel, drag, select,
  check, upload, evaluate, init_script, wait, viewport, tabs, new_tab,
  close_tab, switch_tab, switch_engine, cookies, import_cookies,
  export_storage_state, import_local_storage, network_log, network_body,
  network_responses (wildcard URL patterns + parse_json), table_rows,
  extract, captcha_status, health/doctor, setup_verify.
  Rules: no duplicate response ids, network body not partial, fetch/XHR
  tap opt-in only (native toString by default, no `__net` globals),
  low-token snapshot output, chunked decoding, nested-args passthrough.
- Sessions: persistent profile (cookies/localStorage/IndexedDB), isolated
  copies, storage-state export/import.
- Doctor/setup command: verifies engine, identity, timezone, tools;
  missing verification line = reported change, not assumed pass.
- RAM discipline: idle ~70 MB, 5-tab ~233 MB, session peak <900 MB PSS
  (shared-page-aware PSS, not RSS-sum double-counting).

## 4. Camoufox/Camoucat human-like architecture (study + apply logic)

- Real Firefox engine with C++-level fingerprint spoofing: identity sealed
  in MaskConfig before any page script; per-context identity+proxy+geo.
- Identity drawn from real-traffic distribution / recorded real-device
  presets; coherence validator rejects impossible combinations.
- Humanize: recorded-human mouse paths (overshoot, correction), typing
  mistakes/pauses, seeded "person" model, mouse coalescing ~125 Hz,
  native wheel notches, click-count/key-repeat per OS. Trusted events;
  fill = real paste. Juggler isolated world: evaluate/selectors invisible.
- GeoIP: timezone/locale/geolocation/WebRTC-IP all from proxy exit;
  locale by region languages. Headless "virtual" = headed under virtual
  display; virtual-gpu for GPU claims.
- Stock parity: canvas/audio readback stock (no noise) except cross-OS
  privacy mode; CPU-vendor arithmetic parity; fonts bundled OS set with
  real metrics; voices OS-matched and actually speak; codec answers from
  host capability honestly (missing H.264 was a measured leak).
- Measured: CreepJS 6/0/0 (best fingerprint, Firefox-engine score),
  sites 32/7/1, but idle 1,145 MB / footprint ~2,910 MB — fingerprint
  quality does not require that RAM; that is the gap to beat.
- Lesson: engine completeness (real JS/DOM/media) fixes site failures;
  copying more fingerprint traits does not. IP/session reputation +
  challenge-widget execution dominate Google/ChatGPT-class walls.

## 5. aicontrol lessons (wrapper around Camoucat, measured)

- Wrapper = Node REST + captcha plugin + Rust solver/core/MCP (31/31 Rust
  MCP parity + health, 361 KB binary). Engine stayed Firefox C++.
- Sites 34/5/1 → 37/2/1 after Camoucat FF159 beta.48 rebase + schema fix
  (removed fingerprint keys throw — schema-diff on every engine bump) +
  Cloudflare-interstitial wait + geo-splash dismissal
  (bestbuy/producthunt/npm thin-shell → PASS).
- Turnstile PASS 645–666 **auto in-browser** (real engine passes on its
  own; token length in characters, not a score; token ≠ signup acceptance).
- RAM regression idle 242 → 671 MB on engine bump: measure PSS before/after
  every rebase; identity gaps remained CreepJS 13 vs Camoucat 6, fonts 0/51,
  voices 0, host core-count leak.
- Node replacement limit: MCP layer 100% Rust possible; browser driver
  (Playwright/Juggler) stayed Node — full removal = write a Juggler client.
  In Blood: own the CDP/Juggler-equivalent driver or accept a sidecar tier.

## 6. Blood language research summary (39 posts + blood-lang.org)

- Blood: pre-alpha (0.0.19–0.0.25 in Dec 2026), MIT, memory-safe systems
  language, native + Wasm, no GC, no lifetime annotations (one-writer/
  many-readers, explicit clone, linear types for FDs/tasks/handles),
  typed effects (`needs`/`fails`/`provide` capability services),
  refinement types, built-in property tests + model checking,
  `@derive` comptime codegen (JSON, CLI, http.Api router+client, MCP tools,
  SoA columns), structured concurrency (`scope/all/race/race_ok/
  with_timeout/par_map`), SIMD without unsafe.
- Packages: `pkg/http` (client+server, io_uring; TLS unaudited, h2 gaps),
  `pkg/html`, `pkg/svg`, `pkg/ui` (native GPU, heavy Linux host deps),
  `pkg/mcp` (stdio, one client; community mcpx for HTTP/multi-client),
  sql/bsqlite, verify, jsonrpc (natural CDP layer).
- Ecosystem patterns that work: thin Blood shell + platform FFI for the
  hard part (clot 350 KB, native-kit 452 KB WebKit reuse); engine-agnostic
  CDP driver with parity evals (Bloodwright 19/19); capability-restricted
  no-JIT multi-process engine (Hemoglobin); one service definition →
  MCP + HTTP + test fakes via `provide`; virtualised viewers (BloodQL);
  SSR/zero-JS snapshot path (Vessel); deterministic replay (BloodTrace);
  model-checked navigation/tab state machines; single-binary distribution.
- Benchmark scepticism: author-run composite scores (Blood Browser 95–99.98
  in 11/51-browser harnesses) ≠ real-site suite; disciplined Rust fetch
  (bareweb 2.48 MB) beat Blood Browser on size+speed for extraction.
  Re-measure everything same-IP/same-suite; keep a Rust control.
- Risks: pre-alpha churn/no compat before 1.0 (pin toolchain), unaudited
  TLS/crypto, ownership-checker gaps, no dyn/associated types, second-class
  closures, no imports yet, `std.SecureMap` required for attacker-keyed maps.
- Full detail: `docs/BLOOD-RESEARCH.md` in the experimental repo.

## 7. Test parameters + results (the suite to beat)

Suite (same definitions every round): 40 sites = core 21 + extra 19,
PASS text ≥1000 chars (homepage thin-by-design excepted), PARTIAL 300–999,
FAIL <300/block/timeout; Google home + 3 searches; Turnstile/hCaptcha/
reCAPTCHA token length + method label (auto in-browser / solver-injected /
FAIL 0 no token), no submits, no email; CreepJS like-headless/headless/
stealth + fonts /51 + voices + WebGL + geometry + timezone; RAM PSS
idle/5-tab/peak; footprint; cold start; MCP tool-by-tool; local benchmark
tasks (catalog, 12k-row extract, async 24-fetch, click sort/filter,
screenshot validity, frames, throughput, PSS-after-task). Different
machines/IPs/geos confound results — label them, repeat flaky headlines,
same-IP control before naming a cause (IP vs engine).

Dec 16, 2026 (reference):
| Browser | Sites 40 | Google | Turnstile | CreepJS | Idle/Peak RAM | Size | Tools |
|---|---|---|---|---|---|---|---|
| MoliPanda v0.7.1 | 37/2/1 | 3/3 | PASS 794 solver | 25/0/0 | 68–74/873 MB | 140 MB | MCP 44/44 |
| aicontrol | 34/5/1 | 3/3 | PASS 666 auto | 13/0/0 | 242/1,769 MB | ~1,960 MB | HTTP19/MCP7 |
| CloakBrowser | 32/6/2 | 3/3 | FAIL 0 | 25/0/0 | 560/3,915 MB | 828 MB | Playwright |
| Camoufox | 32/7/1 | 3/3 | FAIL 0 | 6/0/0 | 1,145/2,385 MB | ~2,910 MB | Playwright |
| Stock Moli | 25/11/4 | 3/3 | FAIL 0 | 38/0/0 | 65/512 MB | 110 MiB | CDP |
| Lightpanda | 25/12/3 | 3/3 | FAIL 0 | honest UA | 10/540 MB | 75 MiB | MCP 40 |

Dec 23, 2026: aicontrol beta.48 36–37 sites, Turnstile PASS 666 auto,
Rust MCP 31/31+health, idle 559–671 MB. MoliPanda v0.7.2 36/3/1, fonts
8/51, Turnstile FAIL 0 (external solver archived after Cloudflare script
change — solver-injected path is dead, do not rebuild it). Cloak 29/8/3.

Dec 27, 2026 (final, stock Moli/Lightpanda excluded):
| Browser | Sites 40 | Google | Turnstile | CreepJS | Idle/Peak RAM | Size |
|---|---|---|---|---|---|---|
| aicontrol beta.48 | 36/3/1 | 3/3 | PASS 666 auto | 13/0/0 | 625/2,826 MB | ~2,075 MB |
| MoliPanda v0.7.2 | 34/4/2 | 2/3 | FAIL 0 | 25/0/0 fonts 8/51 | 74/826 MB | 140 MB |
| Camoucat beta.48 | 31/8/1 | 3/3 | FAIL 0 | 19/0/0 fonts 9/51 | 974/2,430 MB | 2,929 MB |
| Cloak 0.8.1 | 29/8/3 | 3/3 | FAIL 0 | 25/0/0 | 563/3,183 MB | 798 MB |
| Hemoglobin v0.4.4 | 28/5/7 | 0/3 /sorry | FAIL 0 | 63/33/20 | 28/73 MB | 30 MB |
| Blood v0.1.10 | 24/6/10 | 0/3 /sorry | FAIL 0 | 25/33/0 | 16/1,419 MB pool | 28 MB |

Blood/Hemoglobin failure anatomy: Google /sorry 0/3, captcha token 0,
reddit blocked, YouTube/eBay/BestBuy thin shells, self-identifying UA,
`webdriver=true`, fonts 1/51, voices 0. Blood fastest raw extraction
(12k rows 18 ms, 450 pages/s) but RAM pool grows unbounded (16 MB idle →
1,419 MB peak, no teardown); Hemoglobin stronger real sites, MCP only 4.
Tiny + fast extraction, weak real-site stealth/identity. Reddit FAIL and
hCaptcha/reCAPTCHA token 0 hit every browser — IP/solver territory, not
engine bugs; do not chase them. CreepJS 25/0/0 is the honest desktop
floor for the reference stack; do not chase below it with fakes.

## 8. Current experimental repo state (what failed, fix it)

Repo: https://github.com/gogibeta/molipanda-blood-experimental
Blood 0.0.25. `engine/` HTTPS fetch + DOM/text/markdown/links/forms
extraction, no JS. `controller/` tabs pool-cap 5 + teardown eviction,
MCP stdio 13 tools, tier escalation to blood-browser sidecar, suite mode.
Binary 2.1 MB, suite RSS ~8.3 MB, tests 2/2, MCP live.

Result: **26/3/11 sites, Google 0/3 /sorry** — beats Blood Browser
(24/6/10), below Hemoglobin (28/5/7) and MoliPanda (34/4/2).
Fails: google ×3, youtube, reddit 403, linkedin 403, ebay, bestbuy,
producthunt 403, npm 403, stackoverflow 403. Partial: instagram,
facebook, x. Honest parity ~35%: fetch/DOM/MCP/tabs/tier yes; JS
execution, rendering/screenshot, real click/fill, identity/CreepJS,
media, 44 tools no. Root cause: no JS engine + no fingerprint identity
= Google/Cloudflare walls. A fetch extractor cannot reach parity.

## 9. Constraints + honest JS/rendering plan

- **No captcha solver defeat**: do not build/adapt a solver to defeat
  Cloudflare Turnstile/hCaptcha/reCAPTCHA. Detect, classify, report,
  fast-fail. A real engine passing auto in-browser is the only path.
- No fake fingerprint stubs/noise/forgery; identity coherent or honest.
- Existing reference repos/installs untouched; experimental repo only.
- JS/rendering is the hard core — plan it honestly, in order:
  1. Control plane + snapshot pipeline in Blood (MCP 44, tiers, teardown,
     network log, deterministic replay, model-checked tab state).
  2. Real JS execution: embed/port a JS engine via FFI or build a
     capability-restricted no-JIT interpreter (Hemoglobin path) with
     DOM bindings native in Blood; workers/service workers same identity.
  3. Layout/render/screenshot: `pkg/ui`/svg + font stack, or platform
     WebKit FFI tier; screenshot must not mutate DOM.
  4. Identity-in-engine surfaces (§2) + TLS/H2 coherence; if Blood TLS
     is unaudited, terminate TLS via platform/FFI and say so.
  5. Humanize input (§4), isolated-world evaluate, trusted events.
  6. Differential-test every module against reference output; same suite,
     same definitions, claim-by-claim verdicts, size+RAM delta per fix.
- Speed: Blood wins are control-plane/snapshot/extract (SIMD tokeniser,
  SoA DOM columns, race_ok speculative fetch, virtualised output).
  Prove speed on the suite + local benchmarks, not composite scores.

## 11. Latest directive — fastest, smoothest, real browser (supersedes §1/§10 where stricter)

Goal restated plainly: **fastest best engine + best architecture**, not a
fetch extractor. A real browser, smoother and faster than the reference,
with every advantage below combined. Delete useless code as you go — dead
modules, duplicate paths, unused deps, and the weak tier-1 extractor code
that cannot reach parity must be removed, not carried. Small binary, low
RAM, low-token agent API are hard requirements, measured per change.

Combine ALL of these, deeply understood from source (not summaries):
- **Camoufox/Camoucat fingerprint + human architecture** (§4): identity
  sealed before page script, real-device distribution, coherence validator,
  humanize mouse/typing/wheel, GeoIP TZ/locale/WebRTC, stock-parity
  canvas/audio/fonts/voices/codecs. Target CreepJS class 6–13/0/0 honestly.
- **aicontrol advantages** (§5): CF-interstitial wait, geo-splash dismissal,
  schema-diff on engine bump, Rust-class MCP parity discipline, auto
  in-browser challenge pass from a real engine, PSS regression checks.
- **MoliPanda all modes/advantages** (§3): Tier1 native / Tier2 media /
  Tier3 fallback, auto-escalate + auto-demote, single-browser-resident,
  isolated-context teardown, MCP 44, network_responses parse_json,
  smart_goto, captcha fast-fail, doctor/setup verify, auto-TZ.
- **Moli engine logic** (§2): identity-in-engine native getters, one
  coherent profile, worker/service-worker sync, TLS/H2 coherence,
  geometry/fonts/voices/WebGL, zero automation globals.
- **Latest browser stack**: study current Chromium/Firefox/WebKit
  architecture (multi-process site isolation, GPU/raster, V8/JSC/SpiderMonkey
  tiers, HTTP/3, cache/storage partitioning, permissions, media codecs,
  WebGPU/WebGL2, service workers, bfcache, prerender/speculation rules)
  and Blood/Hemoglobin/Blood-Browser/Dormer/Lightpanda/Obscura repos.
  Every repo in §0 must be read at source level: engine, driver protocol,
  identity, input, storage, test harness. Note what to adopt/reject + why.

Blood sources — read fully before coding (verified live 2026-12-27):
- https://blood-lang.org/llms.txt (200, canonical agent entry; says: read
  `skills/blood/SKILL.md` in repo before writing Blood, `blood guide`,
  `blood guide std`, run `blood check` + `blood test` after edits;
  pre-alpha, no compat before 1.0, TLS/crypto unaudited)
- https://blood-lang.org/ (site), https://blood-lang.org/changelog
- https://github.com/anomalyco/blood (language repo, pkg/*, skills/blood)
- https://github.com/anomalyco/blood-benchmarks
- https://buildwithblood.com/llms.txt (200, community directory, builder
  claims unverified — re-measure, never copy numbers)
- Checked examples from llms.txt: orbit, derive-soa/json/cli/http,
  examples, concurrency, incremental, refinements, shrinking, airlock
  (`.blood.txt` under blood-lang.org)
- Not present (404 verified): blood-lang.org/llm.txt, /ai/llms.txt

Build-test loop, mandatory until done:
1. Build in experimental repo only; existing browsers untouched.
2. Deploy to the InstaBox machine where Blood Browser runs; run the exact
   §7 suite (40 sites, Google, captcha status, CreepJS, RAM PSS idle/
   5-tab/peak, footprint, cold, MCP tool-by-tool, local benchmarks).
3. Find bugs/issues from measured failures, rank them, fix root cause
   (not stubs), delete useless code exposed by the fix, retest affected
   rows + headline rows. Repeat loop until targets met or a hard blocker
   is proven with evidence (exact error, same-IP control, what would unblock).
4. Every round: claim-by-claim true/false/partial table vs §7, size+RAM
   delta, geo/IP/method confounds labelled, flaky headlines repeated.
5. Speed proof: median nav, extract throughput, cold start, PSS-after-task
   on same machine/IP vs reference — composite scores alone never count.

## 10. Deliverable expected from Gemini

Deep research first (Blood docs, Blood Browser, Hemoglobin, Camoucat
architecture), then a build plan with phases, then code in the
experimental repo: engine + controller, both Blood, MCP 44/44,
40-site suite + Google + CreepJS + RAM measured, table vs §7,
bugs fixed/unfixed ranked, plain better/worse verdict. 100% parity
means measured parity — every unmeasured claim labelled unverified.

## 12. BloodX current state + target: outperform aicontrol (2026-12-27 update)

Current measured (40 sites): BloodX 33/1/6 Google 3/3, controller PSS ~1-3.5MB,
binary 1.14-1.2MB, MCP 56 (incl. Context.dev-compatible scrape/network).
aicontrol 36/3/1 Google 3/3 Turnstile PASS 666 auto CreepJS 13/0/0 RAM 625/2826MB MCP32.
MoliPanda 34/4/2 Google 2/3 CreepJS 25/0/0 RAM 74/826MB MCP44.
Camoucat 31/8/1, Cloak 29/8/3.

Target: BloodX #1 overall — sites >=37/2/1, Google 3/3, CreepJS <=13,
Turnstile auto in-browser (no solver defeat), idle RAM <74MB peak <826MB,
faster median nav than aicontrol/MoliPanda same-condition, MCP 56+ real.

Top architecture gaps to close, in order:
1. Stealth engine tier: native TLS/DNS + JS execution/rendering, or Camoucat-class
   fingerprint/human identity in BloodX engine (seal-before-script, stock-parity,
   fonts/voices/cores/WebGL coherence) — fallback Chromium CreepJS 63 is the limit.
2. Hydration/routing: static/stable fast exit (done), smart escalation only on
   challenge/thin/JS-shell, teardown/demote RAM discipline under heavy use.
3. aicontrol advantages to absorb: compact_snapshot, Cloudflare auto-wait,
   geo-splash dismissal, SERP verifier, honest challenge classification.
4. MoliPanda advantages: 3-tier routing logic, @N/[eN] resolver, network_responses
   Context.dev pattern, single-resident teardown.
5. Proof: same-IP/same-suite 40 sites + Google + CreepJS + Turnstile token/method
   + RAM PSS + median nav vs aicontrol/Camoufox/Cloak, 1000+ simulation, honest ledger.
