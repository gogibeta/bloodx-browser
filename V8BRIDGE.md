# BloodX `v8bridge`
Embeds `v8-blood` (`4ea6687dbed81d2da41e94b1e7ba8101ec476811`, BSD-3-Clause, vendored via `sh scripts/vendor_v8_blood.sh`) so `engine/` stays `caps: []`.
Owns `v8.Rt`/`std.Unsafe`, watchdog, CoW `fork()` Maglev isolation (`--jitless` default), sealed `web_bootstrap.blood`, and 14 `v8bridge_tests.blood` unit tests.

## Native CDP & Debugger Scope (v0.85.0)
`v8-blood` runs `--jitless` by default and exposes `Runtime.evaluate` / `Runtime.callFunctionOn` / DOM query helpers to `controller/devtools.blood` when `--remote-debugging-port` is enabled. Live V8 Inspector pause/step/call-frame debugging is not exposed in `v8-blood`, so `Debugger.pause`/`step*`/`evaluateOnCallFrame` return honest CDP error `-32000` (see `DEVTOOLS_PARITY.md`).
