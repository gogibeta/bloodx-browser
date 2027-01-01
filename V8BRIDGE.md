# BloodX `v8bridge` Architecture

`v8bridge` embeds `v8-blood` (`4ea6687dbed81d2da41e94b1e7ba8101ec476811`, BSD-3-Clause, vendored via `sh scripts/vendor_v8_blood.sh`, omitted from ZIP) in-process so `engine/` stays `caps: []`.

- **Boundary:** `v8bridge/` owns `v8.Rt`/`std.Unsafe`, GC rooting, pthread watchdog, CoW `fork()`/`waitpid()` Maglev trap isolation, and sealed `web_bootstrap.blood` (host hooks `__bx_sha256_hex`/`__bx_now_ms`/`__bx_boot_cfg` deleted from `globalThis`).
- **Modes:** `--jitless` (`js_jit: "off"`, default, zero RWX) or opt-in `--js-jit=maglev` (strict `W^X`, CoW fork-isolated with automatic `--jitless` fallback).
- **APIs & Tests:** `v8_create_isolate`/`v8_eval_script_budgeted`/`v8_drain_loop_budgeted`; sealed `navigator`/`screen`/`Intl`/`crypto.subtle`, `document.cookie` sync, HTML5 form submission, `fetch`/`XHR`/`sendBeacon`, `DedicatedWorkerGlobalScope`, Canvas/WebGL, Observers, Shadow DOM, `iframe`; 14 `v8bridge_tests.blood` unit tests.
