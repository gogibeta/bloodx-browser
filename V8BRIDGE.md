# BloodX `v8bridge` Architecture (v0.71.0)

`v8bridge` embeds [`v8-blood`](https://github.com/yvescomputer/v8-blood) (pinned at `4ea6687dbed81d2da41e94b1e7ba8101ec476811`, BSD-3-Clause) in-process inside BloodX as a pure-Blood library package, keeping `engine/` at `caps: []` (zero FFI/Unsafe).

## Capability & Safety Boundary
- `engine/` (`caps: []`): pure-Blood HTML5 DOM, CSS4 selectors, TLS 1.3 + HTTP/2 + HPACK, RFC 6265 cookies, sealed identity, and PNG rasterizer.
- `deps/v8-blood/`: vendored via `sh scripts/vendor_v8_blood.sh` (not bundled in the release ZIP).
- `v8bridge/`: owns `v8.Rt` / `std.Unsafe`, GC rooting, host callbacks, pthread wall-clock watchdog, CoW `fork()`/`waitpid()` Maglev trap isolation, and sealed DOM/Web API bootstrap (`web_bootstrap.blood`).
- Untrusted page JS never sees raw host hooks (`__bx_sha256_hex`, `__bx_now_ms`, and `__bx_boot_cfg` are captured inside an IIFE closure and deleted from `globalThis`).

## Execution Modes
- **Default (`--jitless`, `js_jit: "off"`):** Ignition bytecode interpreter + inline caches + generational GC + RegExp, zero RWX pages.
- **Opt-in Maglev (`--js-jit=maglev` or `BLOODX_JS_JIT=maglev`):** strict-`W^X` (`PROT_NONE -> PROT_RW -> PROT_RX`), CoW `fork()`/`waitpid()` trap isolation per page/large script with automatic fallback to `--jitless`.

## Embed & DOM Layer (`embed.blood`, `dom.blood`, `web_bootstrap.blood`)
- **Isolate & Watchdog:** `v8_create_isolate`, `v8_new_context`, `v8_eval_script_budgeted` (pthread interrupt watchdog), `v8_eval_module`, `v8_drain_loop_budgeted`, `v8_fork`/`v8_wait_child`.
- **DOM & Web APIs:** O(N) `Bytes` `build_cfg_json` + `JSON.parse` bootstrap, sealed `navigator`/`screen`/`Intl`/`crypto.subtle` (FIPS 180-4 SHA-256), `document.cookie` sync, HTML5 §4.10.21.2/3 form submission & entry-list serialization (`__buildFormSubmission`), `fetch`/`XHR`/`sendBeacon` over BloodX Chrome TLS/H2, isolated `DedicatedWorkerGlobalScope`, Canvas 2D/WebGL, Observers, Shadow DOM, and `iframe`.
- **Tests (`v8bridge_tests.blood`):** 14 unit tests covering isolate lifecycle, host callbacks, microtasks, Latin-1/ArrayBuffer interop, watchdog termination, DOM/cookie/crypto/Intl sync, FormData multipart, dynamic imports, Shadow DOM, CreepJS template/iframe isolation, and agentic form/dialog/coherence checks.
