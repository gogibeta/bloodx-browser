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


## v0.13.0 Proven-Cause Fixes, Caps Audit & Maglev Evaluation

Base commit: `b1a6594` (`v0.12.0`). All changes in `v0.13.0` address only proven causes observed in `bloodx-v012-failure-log-pack-20261228.md` and sandbox raw traces:

1. **eBay / BestBuy `File` / `Blob` / `FileReader` / `FormData` + RFC 7578 Multipart (`v8bridge` + `engine` parity)**:
   - Implemented byte-backed `Blob` (`slice`, `arrayBuffer`, `bytes`, `text`, `stream`), `File extends Blob`, `FileReader extends EventTarget`, `FormData`, `URL.createObjectURL`/`revokeObjectURL`, and RFC 7578 `multipart/form-data` serialization wired into `fetch()` and `XMLHttpRequest.send()` -> `V8HttpReq.content_type` -> `native_http_request`.
   - Verified on live eBay: the 518,373-byte Akamai Bot Manager v3 sensor (`defer[0]`) moved from `ok=0 err=ReferenceError: File is not defined, cookies=0` to `ok=1 err=, cookies=2` (and full homepage render on unchallenged edges). Confirmed the identical 518,373B script length on eBay/BestBuy is the same Akamai sensor build, not a BloodX cross-site cache collision.
2. **crates.io SPA Entry `document.currentScript.parentElement` & Dynamic `import()`**:
   - Exported full parent-child tree (`domId`, `parentId`, `scriptIdx`, including custom elements) in `build_cfg_json`, identity-stable node wrappers, `Node.prototype.{parentElement, ownerDocument, isConnected}`, `DocumentFragment` insertion, `v8_session_set_current_script`, and `v8.set_import_hook` (`__MODULE__` fetch path).
   - Verified on live crates.io: `inline[1]` moved from `ok=0 err=TypeError: Cannot read properties of null (reading 'parentElement')` to `ok=1` and fetched `https://crates.io/_app/immutable/entry/start.BNfYgUfG.js -> 200 len=626`. Remaining gap is full recursive ES module graph linking for SvelteKit SPA chunks.
3. **YouTube / X DOM & Event/Observer Primitives**:
   - Added `NodeFilter`, `createTreeWalker`/`createNodeIterator`, `MessageChannel`/`MessagePort`, `document.implementation.createHTMLDocument`, `UIEvent`/`MouseEvent`/`PointerEvent`/`KeyboardEvent`, `MutationObserver` (`childList`/`attributes`/`characterData`/`subtree`), `customElements`, and `attachShadow`/`ShadowRoot`.
   - Verified on live YouTube: `ext[25]` (`desktop_polymer.js`, 1,077,353B) moved from `ok=0 err=ReferenceError: MessageChannel is not defined` to `ok=1` and issued `POST /youtubei/v1/log_event`. `ext[6]` (`webcomponents-sd.js`) progressed past `NodeFilter`, `createHTMLDocument`, and `MouseEvent` to an unpatched Polymer polyfill prototype gap (`SPA-gap`).
4. **CreepJS Final DOM Serialization (`FP ID` + `Fuzzy` + Trust Readout)**:
   - Isolated `iframe.contentDocument`/`contentWindow` (preventing CreepJS `cssMedia` iframe `body.innerHTML` writes from wiping main `document.body.childNodes`), preserved attributes in `cloneNode`, ensured `v8_session_drain_event_loop` re-checks queued timers after microtasks, and updated `serializeDom()` to walk patched child cards without IDs.
   - Verified on live CreepJS (`--dump text`): grew from `501` bytes (emoji div only) to `25,480` bytes containing full 64-char `FP ID`, 64-char `Fuzzy` hash, `Headless`/`Stealth` scores, `Timezone`, `Intl`, `WebGL`, `Canvas`, `Navigator`, and `Audio` cards in ~502ms.
5. **Caps & Maglev Stripping Audit**:
   - Zero cap widening: `engine/package.blood` remains strictly `caps: []` (zero FFI/Unsafe); `cdp` has no FFI; `v8bridge` has `ffi: Ffi {}` (`v8` `allow_ffi: true`); `controller` unchanged.
   - Binary size: `9,734,112` bytes (`9.3 MiB` / `9.7 MB`), idle `pss_kb=2816` / `rss_kb=2820` (`2.8 MB`), post-suite-40 `ctrl_pss_kb=43817` (`42.8 MiB`) vs `157968` (`154.3 MiB`) for `bytecode`.
   - **Maglev**: `deps/v8-blood/src/maglev/` is 29 files / 13,593 lines with 72 direct references from non-maglev files (`codegen/`, `flags/`, `base/memory.blood`, `execution/`). Stripping Maglev would require forking ~15+ upstream `v8-blood` files for ~0.7–1.0 MB binary savings and zero runtime RAM savings under `--jitless`; decision is to keep upstream vendoring clean.


## v0.14.0 Updates
- Sole JS engine in BloodX (legacy `engine/js*.blood` AST/bytecode VM deleted; `-10,727` LOC).
- Fresh per-call eval lexical scope `(0, eval)(...)` matching DevTools `Runtime.evaluate`.
- Full ESM static `import`/`export`/re-export + dynamic `import()` transpiler and `blob:` Web Worker execution.
- Single-source-of-truth Chrome version (`__cfg.chromeMajor`/`__cfg.chromeFullVersion`), `window.chrome`, 5 PDF plugins/mimeTypes, `NetworkInformation.downlinkMax`, non-Proxy `iframe.contentWindow`, and Muse-style `__state.agentSnapshot`/`__state.agentAction` engine.


## v0.16.0 Updates
- Conditional `serializeDom()` sync: only runs when `__bx_internal_state.mutated === true` (resets `mutated = false` after initial DOM hydration so unmodified static pages never truncate).
- Full Web Components prototype chains (`CustomElementRegistry`, `HTMLTemplateElement`, `CDATASection`, `ProcessingInstruction`, `Window instanceof EventTarget`, `HTMLDocument instanceof Node`).
- Base-URL-aware ESM graph loader with RFC 3986 `../` normalization, `import.meta.url`, compact no-space `import`/`export` syntax, and module namespace caching.

## v0.17.0 Updates
- Unified zero-env default path across CLI `fetch`/`goto`, `suite 40`, MCP stdio/HTTP, and headed `serve`: `EngineMode.NativeOnly` when `BLOODX_CDP_FALLBACK` is unset, critical subresources ON by default (bounded 3 / 350ms, opt-out `BLOODX_SUBRESOURCES=0`), and persistent cookie jar at `$HOME/.cache/bloodx/profile/cookies.json` (opt-out `BLOODX_PROFILE_DIR=none`).
- Deleted duplicate V8 network drain loop in `controller/native.blood` (`native_run_v8blood_page`), routing all page fetches through `native_v8_drain_network` so `document.cookie` writes sync into `s.cookie_jar` before every `fetch()`/`XHR`/module round.
- Added standard `ChildNode` methods (`before`, `after`, `remove`, `replaceWith`) on `Node.prototype` plus `Element.prototype.focus()`/`blur()` in `v8bridge/web_bootstrap.blood`, unblocking Svelte 5 `#text` mount anchors (`crates.io` hydrated from `73` chars -> `6,736` chars in clean env).
- Enabled safe `http.Client` fallback on non-certificate TLS 1.2 framing/empty-response errors in `controller/tls_chrome.blood` while keeping TLS 1.3 JA4 `t13d1516h2_8daaf6152771_a66db7f775f8` byte-for-byte unchanged.
