# BloodX Native DevTools, CDP, WebDriver/BiDi & PDF Parity

BloodX implements CDP, WebDriver Classic, WebDriver BiDi, a minimal native DevTools inspector UI, and PDF 1.4 export **natively in pure Blood** — zero external Chromium, zero new dependencies, and **OFF by default** (zero hot-path and zero RAM cost unless explicitly enabled via CLI flags).

## Security Model
- **Disabled by default**: Neither CDP nor WebDriver listeners are bound unless `--remote-debugging-port <N>`, `--webdriver-port <N>`, `bloodx devtools`, or `bloodx webdriver` is invoked.
- **Localhost bind default**: Binds `127.0.0.1` (`--remote-debugging-address` overrides).
- **Origin & token guard**: CDP grants full browser control. WebSocket upgrades reject non-localhost `Origin:` headers (`403 Forbidden`) unless a matching `--remote-debugging-token` / `BLOODX_CDP_TOKEN` (`Authorization: Bearer <tok>`, `X-BloodX-Token`, or `?token=<tok>`) is supplied (`401 Unauthorized` when token is configured and missing/wrong).
- **Honest protocol errors**: Unsupported CDP methods return JSON-RPC `-32601` (`Method not found`); unsupported V8 live pause/step calls return `-32000`; unsupported BiDi commands return `unknown command`. Nothing is silently faked.

## Todo Batches Status

### Batch A — CDP Core + Emulation (`controller/devtools.blood`, `engine/ws.blood`)
- **Done**: `--remote-debugging-port`, `--remote-debugging-address`, `--remote-debugging-token`, `/json/version`, `/json`, `/json/list`, `/json/new`, `/json/activate/{id}`, `/json/close/{id}`, RFC 6455 SHA-1 handshake + frame codec (`ws_accept_key`, `ws_decode_frame`, `ws_encode_frame`).
- **Done**: `Browser` (`getVersion`, `close`), `Target` (`getTargets`, `createTarget`, `closeTarget`, `activateTarget`, `attachToTarget`, `setDiscoverTargets`, `setAutoAttach`), `Page` (`enable`/`disable`, `navigate`, `reload`, `getNavigationHistory`, `navigateToHistoryEntry`, `getFrameTree`, `captureScreenshot` PNG/clip/fullPage, `printToPDF`, `getAppManifest`, `addScriptToEvaluateOnNewDocument`, `removeScriptToEvaluateOnNewDocument`), `Runtime` (`enable`/`disable`, `evaluate`, `callFunctionOn`, `getProperties`, `releaseObject`, `runIfWaitingForDebugger`), `DOM` (`enable`/`disable`, `getDocument`, `querySelector`, `querySelectorAll`, `getOuterHTML`, `setOuterHTML`, `getAttributes`, `describeNode`, `getBoxModel`), `Network` (`enable`/`disable`, `getCookies`, `setCookie`, `deleteCookies`, `clearBrowserCookies`, `setExtraHTTPHeaders`, `setUserAgentOverride`, `emulateNetworkConditions`, `getResponseBody`), `Log`/`Console` (`enable`/`disable`/`clear`), `Emulation` (`setDeviceMetricsOverride`, `setUserAgentOverride`, `setTouchEmulationEnabled`, `setGeolocationOverride`, `setTimezoneOverride`, `setLocaleOverride`, `setEmulatedMedia`, `setDefaultBackgroundColorOverride`, `BloodX.applyPreset` mobile/tablet/desktop), `Input` (`dispatchMouseEvent`, `dispatchKeyEvent`, `dispatchTouchEvent`, `insertText`).
- **Partial**: `Page.captureScreenshot` returns native PNG only (returns honest `-32602` for JPEG/WebP); `Network` live per-subresource wire events (`requestWillBeSent`/`responseReceived`) are TODO for full streaming telemetry.

### Batch B — Debugging, Performance, Memory & Platform (`controller/devtools.blood`)
- **Done**: `Fetch` (`enable`/`disable`, `fulfillRequest`/`failRequest`/`continueRequest`/`continueResponse` rule registry), `Tracing` (`start`/`end` bounded 256-event ring buffer, `dataCollected` + `tracingComplete`), `HeapProfiler` & `Performance` (`enable`/`disable`, `collectGarbage`, `getHeapUsage`/`getHeapSize`, `takeHeapSnapshot`, `Performance.getMetrics` from `/proc/self/statm`), `WebAuthn` (`enable`/`disable`, `addVirtualAuthenticator`, `removeVirtualAuthenticator`, `addCredential`, `getCredentials`, `clearCredentials`), `ServiceWorker` (`enable`/`disable`), `Page.getAppManifest`, `Storage` (`getCookies`, `getUsageAndQuota`, `clearDataForOrigin`), `BloodX.listTools` / `BloodX.callTool` (WebMCP parity), minimal native DevTools inspector UI at `/devtools/inspector.html` (zero external assets).
- **Partial / Honest Error**: `Debugger` tracks `enable`/`disable`/`setBreakpointByUrl`/`removeBreakpoint`, and returns honest `-32000` on `pause`/`resume`/`stepOver`/`stepInto`/`stepOut`/`evaluateOnCallFrame` (jitless `v8-blood` does not expose V8 Inspector pause hooks). `Extensions.*` returns honest `-32601` (BloodX has no browser extension subsystem).
- **TODO**: Full live `Fetch.requestPaused` wire interception inside `native_fetch`, full V8 Inspector C++ session for live step-debugging, full ServiceWorker background worker execution.

### Batch C — WebDriver Classic, WebDriver BiDi & Native PDF (`controller/devtools.blood`, `engine/pdf.blood`)
- **Done**: WebDriver Classic (`--webdriver-port`, `/status`, `/session`, `/url`, `/title`, `/source`, `/back`, `/forward`, `/refresh`, `/element`, `/elements`, `/element/{id}/click|value|text|attribute`, `/execute/sync`, `/screenshot`, `/print`, `/cookie`, `/window`, `/window/handles`, `/window/rect`).
- **Done**: WebDriver BiDi over shared RFC 6455 WS (`/session`, `/bidi`: `session.status`, `session.new`, `session.end`, `browsingContext.getTree|navigate|reload|create|close|captureScreenshot|print`, `script.evaluate|callFunction`, `network.addIntercept|removeIntercept|continueRequest|provideResponse|failRequest`).
- **Done**: Native PDF 1.4 (`engine/pdf.blood`, `save_pdf` MCP tool #84; v0.86 adds `list_resources` #85, `save_resources` #86, `save_har` #87, CLI `bloodx pdf <url> -o out.pdf`, CDP `Page.printToPDF`, WebDriver `/print`) with 7 PDF correctness fixes (exact xref/startxref, string/UTF-8 escaping, multi-page geometry/ranges, word-wrap, background/header/footer, Info/Catalog metadata, atomic write + base64).

## Chrome DevTools MCP -> BloodX Parity Table

| Chrome DevTools MCP Tool | BloodX MCP / CDP Equivalent | Status |
| --- | --- | --- |
| `navigate_page` / `new_page` / `close_page` / `select_page` / `list_pages` | `goto`, `new_tab`, `close_tab`, `switch_tab`, `tabs` + `Page.navigate` / `Target.*` | **done** |
| `evaluate_script` | `eval` + `Runtime.evaluate` / `Runtime.callFunctionOn` | **done** |
| `take_snapshot` / `take_screenshot` | `snapshot`, `screenshot` + `DOM.getDocument`, `Page.captureScreenshot` (PNG) | **done** (PNG) |
| `click` / `fill` / `fill_form` / `press_key` / `hover` | `click`, `fill`, `type`, `press_key`, `hover` + `Input.dispatch*` | **done** |
| `emulate` (viewport/UA/color-scheme/geo/tz/locale/touch) | `Emulation.*` + `BloodX.applyPreset` (`mobile`/`tablet`/`desktop`) | **done** |
| `list_console_messages` / `list_network_requests` | `console`, `network` + `Console.*`/`Log.*`/`Network.*` | **partial** |
| `handle_dialog` / `wait_for` | `dialog`, `wait` | **done** |
| `performance_start_trace` / `performance_stop_trace` | `Tracing.start` / `Tracing.end` + `Performance.getMetrics` | **done** (lean) |
| `take_memory_snapshot` | `HeapProfiler.takeHeapSnapshot` / `getHeapSize` | **partial** (summary) |
| `print_to_pdf` / `save_pdf` | `save_pdf` (MCP #84; `output_path`/`path`, verified `written:true`+SHA-256), `bloodx pdf`, `Page.printToPDF`, WD `/print` | **done** |
| `debugger_pause` / `step` | `Debugger.*` (honest `-32000` on live pause/step) | **error** (honest) |
| `extensions_list` | `Extensions.*` (honest `-32601`, no extension subsystem) | **error** (honest) |

## Unsupported / Honest Gaps
- `IO.read`/`IO.close`, BiDi `emulation.*`/`input.performActions`/`session.subscribe`, CDP `Network.securityDetails.sanList` streaming events, and `Runtime` remote `objectId` handles are not implemented and return honest protocol errors (`-32601` / `unknown command`).

## v0.89.0 Parity & Honesty Updates
- **Live Emulation (`setTimezoneOverride` / `setLocaleOverride`)**: Applies immediately in V8 without reload via `globalThis.__bx_set_emulation_locale_tz` (updates `navigator.language`/`languages`, `Intl.*`, `Date.prototype.getTimezoneOffset`, and `Accept-Language` on subsequent HTTP requests), persists across navigations on `BrowserSession.profile`, restores defaults on `""`, and returns honest `-32602` (CDP) / `invalid argument` (BiDi) on invalid strings.
- **WebDriver Classic `/element` & `/elements`**: Fixed `<style>` CSS `<` scanning (`@media (width < 600px)`) so `<h1>` and non-interactive elements parse reliably on `example.com`/modern pages; added spec-shaped `400 invalid argument`, `400 invalid selector`, `404 no such element`, and `404 stale element reference` responses.
- **CDP Network & IO**: `Page.navigate` emits `Network.requestWillBeSent`, `Network.responseReceived`, and `Network.loadingFinished` when `Network.enable` is active; `IO.read` and `IO.close` implemented with honest `-32602` on unknown/empty handles.
- **WebDriver BiDi**: Added `emulation.setTimezoneOverride`, `emulation.setLocaleOverride`, `session.subscribe`, `session.unsubscribe`, `input.performActions`, and `input.releaseActions`.
- **PDF `pageRanges` / `page_ranges`**: `parse_pdf_opts_from_json` accepts both camelCase `pageRanges` and snake_case `page_ranges`, rejecting out-of-range/invalid values with honest errors across MCP, CDP, BiDi, WebDriver, and CLI.
- **Explicit Remaining Gaps (Honest Unsupported / Future)**: CDP `Runtime` `returnByValue:false` remote `objectId` handles, CDP `Network` `securityDetails` TLS struct, BiDi async `network.*` event push streaming, variable viewport PNG screenshot dimensions (currently fixed 480×300 native rasterizer), and WASM runtime support (remains disabled in pure-Blood native engine).

## v0.88.0 Parity & Honesty Updates
- **PDF `pageRanges` across all 5 surfaces**: strict `pdf_ranges_valid` validation + honest error on out-of-range or malformed ranges (`"99-"`, `"abc"`, `"3-1"`, `"0"`) across MCP `save_pdf`, CDP `Page.printToPDF` (`-32602`), BiDi `browsingContext.print` (`invalid argument`), WebDriver `POST /session/{id}/print` (`400 invalid argument`), and CLI `bloodx pdf --page-ranges` (exit 1).
- **WebDriver `/element` & `/elements`**: W3C locator support (`css selector`, `tag name`, `id`, `class name`, `name`, `link text`, `partial link text`, `xpath`) with guaranteed `_domId` registration, native DOM fallback, and `/click`, `/clear`, `/value`, `/text`, `/name`, `/attribute/{n}`, `/property/{n}`, `/displayed`, `/enabled`, `/selected`.
- **Live Emulation**: `Emulation.setTimezoneOverride` (`Intl.DateTimeFormat().resolvedOptions().timeZone`) and `Emulation.setLocaleOverride` (`navigator.language`/`languages`) apply live in V8.
- **Capture RAM Bounds**: `captured_resources` resets on navigation/`new_tab`/`freeze_tab` and enforces 64 entries / 128 KiB per-body / 4 MiB total cap while capturing external `<script src>` + worker scripts + accurate MIME types.
- **Still explicit TODO (honest protocol errors, never faked)**: CDP `Network.*` streaming events + `securityDetails.sanList`, `Runtime` `objectId` remote handles, `IO.*`, BiDi `emulation.*` / `session.subscribe`, and WebAssembly (`WebAssembly.compile` blocked in sandboxed V8).

## v0.90.0 Parity & Honesty Updates
- **WebDriver `/element` & `/elements` Invalid Input Validation**: Missing or non-string `"value"` now returns `400 invalid argument` (distinct from empty/malformed string selectors returning `400 invalid selector`). Malformed CSS/XPath selectors with unbalanced `[`/`]`/`(`/`)` (e.g. `h1[`), unclosed quotes, empty `[]`, or leading/trailing/double combinators now deterministically return `400 invalid selector` instead of `200` or falling through.
- **Hydrated DOM `innerHTML`/`outerHTML` & `<style>` Fragment Rawtext**: `__parseHtmlFragment` now scans `<style>` and `<script>` as rawtext so JS-injected `<style>` blocks containing `<` or `>` do not corrupt subsequent DOM nodes; `innerHTML`/`outerHTML` serialize real HTML markup on hydrated nodes.
- **Global Namespace Cleanliness (`REG048`)**: `__bx_set_emulation_locale_tz` is defined non-enumerable via `Object.defineProperty`, eliminating the `ENUM=1` global-key leak.

## v0.91.0 Parity & Honesty Updates
- **Bootstrap Escape & Rawtext Safety**: Fixed the v0.90.0 `v8bridge/web_bootstrap.blood` Blood triple-quoted string escape bug (`\t`/`\n`/`\r` -> `\\t`/`\\n`/`\\r`) and eliminated all literal `</script`, `</style`, `<!--`, and `<script` sequences in the web bootstrap (`"<" + "/script"`, `"<" + "/style"`, `"<" + "!--"`, `\x3cscript`, `\x3cstyle`), verified via faithful Blood string unescaping + `node --check` + runtime equality assertions.
- **Live-Test Auto-Discovery**: Regression live-binary checks now auto-discover `bin/bloodx` by default (honoring `--bin` and `BLOODX_BIN`), skipping honestly only when no binary exists.
