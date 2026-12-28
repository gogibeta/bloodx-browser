# BloodX v8bridge Architecture (v0.12.0)

`v8bridge` embeds [`v8-blood`](https://github.com/yvescomputer/v8-blood) (pinned at commit `4ea6687dbed81d2da41e94b1e7ba8101ec476811`, BSD-3-Clause) in-process inside BloodX as a pure-Blood library package, preserving `engine/` at `caps: []` (zero `ffi`/`Unsafe`).

## Capability & Safety Boundary
- `engine/` (`caps: []`): pure-Blood HTML5 DOM parser, TLS 1.3 + HTTP/2 + HPACK, cookie jar, identity profile, and native bytecode/AST JS VM.
- `deps/v8-blood/` (`ffi: Ffi {}`): 537 pure-Blood library files (`d8`, `test262`, tests, and CLI generators stripped). Built with Blood `0.0.25` + `clang-19` (`--plain`, no LLVM 23 / PGO).
- `v8bridge/` (`ffi: Ffi {}`): owns all `v8.Rt` / `std.Unsafe` calls, GC rooting, host callbacks, pthread wall-clock watchdog, and sealed browser DOM/Web API bootstrap.
- Untrusted page JS never sees raw host hooks (`__bx_sha256_hex` and `__bx_now_ms` are captured inside an IIFE closure and deleted from `globalThis`).

## Execution Modes
- `BLOODX_JS_ENGINE=bytecode` (default): BloodX native bytecode VM (`engine/`).
- `BLOODX_JS_ENGINE=v8blood`: `v8-blood` in **`--jitless` production mode** (Ignition bytecode interpreter + inline caches + generational mark-sweep GC + RegExp).
- `BLOODX_V8_JIT=1`: opt-in experimental Maglev JIT (NOT default; known `rc=101` trap during CreepJS hashing documented in `V8_BLOOD_EVAL.md`).
- `BLOODX_JS_ENGINE=ast`: legacy AST interpreter.

## Embed API (`v8bridge/embed.blood`)
- **Isolate & Context**: `v8_create_isolate(enable_jit)`, `v8_dispose_isolate(iso)`, `v8_new_context(iso)` (GC-rooted in `RootList`), `v8_context_global(ctx)`.
- **Host Interop**: `v8_make_host_fn`, `v8_install_host_fn`, `v8_install_accessor` (native getters/setters via `v8.Sys.entry`).
- **String & Byte Interop**: `v8_str_from_utf8`, `v8_str_from_latin1`, `v8_val_to_str`, `v8_str_to_latin1`, `v8_bytes_to_array_buffer`, `v8_bytes_to_uint8array`, `v8_buffer_to_bytes`.
- **Execution & Watchdog**: `v8_eval_script`, `v8_eval_script_budgeted` (spawns a pthread watchdog via `v8.start_thread`/`v8.Sys.nanosleep` that calls `v8.request_interrupt(iso, INTERRUPT_TERMINATE_EXECUTION)` on budget expiry), `v8_eval_module`, `v8_run_microtasks`, `v8_request_terminate`, `v8_clear_terminate`.
- **GC Handles**: `v8_root_push`, `v8_root_get`, `v8_root_set`.

## DOM & Web API Layer (`v8bridge/dom.blood` + `v8bridge/web_bootstrap.blood`)
- Sealed `window`/`self`/`globalThis`, `document` (`cookie` synced to `cookie_jar`, `querySelector(All)`, `getElementById`, `createElement*`, `<template>.content`, `DocumentFragment`, `Range.createContextualFragment`, `replaceChild`/`replaceWith`, `body`/`head`/`documentElement`/`title`/`location`/`history`).
- `navigator` sealed to `engine.IdentityProfile` (including dynamic `userAgentData` major version sync), `screen`/`matchMedia`, `console`, timers/rAF/`queueMicrotask`, `fetch`/`XMLHttpRequest` routed over BloodX's live Chrome TLS 1.3 + HTTP/2 stack with zero-escape UTF-8 body delivery, `Worker`/`SharedWorker`, Canvas 2D + WebGL + `OfflineAudioContext`/`AudioContext`, Observers, `iframe`, `localStorage`/`sessionStorage`, `crypto.subtle.digest` (native Blood FIPS 180-4 SHA-256) + `getRandomValues`, `performance`, and coherent `Intl` shim.
- Per-navigation isolate lifecycle: `v8_session_new` -> scripts -> event loop & HTTP drain -> `v8_session_sync_to_doc` + cookie/nav sync -> `v8_session_dispose` (zero isolate leak across 40-site suite: 41.5 MB PSS vs 81.6 MB on `bytecode`).

## Unit Tests (`v8bridge/v8bridge_tests.blood` — 6/6 PASS)
- `v8bridge01`: `--jitless` default + multi-context isolation + clean disposal.
- `v8bridge02`: native Blood host callback + native getter accessor.
- `v8bridge03`: Promise microtasks + `Symbol` + `Proxy` + `Reflect`.
- `v8bridge04`: Latin-1 (`0x00..0xFF`) + `Uint8Array`/`ArrayBuffer` byte interop.
- `v8bridge05`: wall-clock watchdog cleanly terminates `while(true){}` in 80ms and isolate remains usable.
- `v8bridge06`: full DOM session (`document.cookie`, `location.replace`, `Intl` timezone, `crypto.subtle.digest("SHA-256")`, DOM `innerHTML` sync, hidden host hooks).
