# Configuration

## Environment variables

| Variable | Meaning | Default |
| --- | --- | --- |
| `BLOODX_SUBRESOURCES` | Bounded subresource fetching: CSS/preload + same-origin HTTPS icon/first-2 imgs reusing pooled H2 (`0`/`off` disables) | `1` (on, capped 4 / 250ms; `preload as=script` skipped to avoid double-downloading JS bundles) |
| `BLOODX_WARMUP` | Generic opt-in origin warmup (`GET /` before deep path on cold session, reusing pooled H2) | `0` (off) |
| `BLOODX_NET_TRACE` | Per-hop `[diag-hop]` HTTP status, Sec-Fetch-*, redacted Referer, cookie count, and timing trace to stderr (`1`/`on` enables) | `0` (off) |
| `BLOODX_TLS_BACKEND` | `chrome` (default) or `legacy` | `chrome` |
| `BLOODX_TIMEZONE` | Identity timezone | system timezone |
| `BLOODX_CORES` | Profile core-count override | host core count |
| `BLOODX_PROFILE_DIR` | Persistent profile & default cookie directory (`none`/`off` disables) | `$HOME/.cache/bloodx/profile` |
| `BLOODX_HEADED_PORT` | Live-view HTTP port metadata | unset (`8765` on `serve`) |
| `BLOODX_LLM_URL` | Optional OpenAI-compatible endpoint for `decide` | unset (offline heuristic) |
| `BLOODX_LLM_KEY` | Optional API key for `BLOODX_LLM_URL` | unset |
| `BLOODX_LLM_MODEL` | Model name for `decide` | `deepseek-chat` |

## Optional Maglev JS JIT (`--js-jit`) & Non-Memoized Benchmarks

BloodX defaults to `--jitless` (`js_jit: "off"`) to minimize JIT attack surface while preserving `caps: []` in `engine/package.blood`. You can opt into `v8-blood`'s already-linked strict-`W^X` (`PROT_NONE -> PROT_RW -> PROT_RX`, never `RWX`) Maglev tier:

- **Precedence**: `CLI (--js-jit=maglev|off | --no-js-jit) > env (BLOODX_JS_JIT=maglev|off, alias BLOODX_V8_JIT=1) > config ({"js_jit":"maglev"}) > default (off)`.
- **Crash Isolation & Fork-Probe Budget Credit (v0.62.0)**: When `--js-jit=maglev` is enabled, each page/eval probes Maglev in a CoW `fork()`/`waitpid()` child. If `v8-blood` Maglev hits an internal compiler trap (e.g., YouTube dynamic bundles), the parent process never crashes, automatically falls back to `--jitless` for that page/context, leaves other tabs unaffected, and surfaces `js_jit_fallbacks` + `last_jit_fallback` in `doctor`/`health`.
- **MCP**: `switch_engine` accepts optional `{"js_jit":"maglev"|"off"}` (87 tools); `doctor` and `health` report `js_jit`, `js_jit_wx: true`, `js_jit_fallbacks`, and `last_jit_fallback`.
- **Example**: `bloodx fetch https://example.com --js-jit=maglev` or `BLOODX_JS_JIT=maglev bloodx mcp`.

Non-memoized 9-category varying-input benchmark thresholds (`scripts/test_v059_regressions.py`, µs):

| Category | Jitless med / p95 budget | Maglev med / p95 budget |
|---|---:|---:|
| `loops` | 120,000 / 180,000 | 3,000 / 15,000 |
| `arrays` | 40,000 / 60,000 | 8,000 / 20,000 |
| `objects` | 35,000 / 55,000 | 4,000 / 15,000 |
| `strings` | 30,000 / 45,000 | 15,000 / 25,000 |
| `regex` | 20,000 / 35,000 | 12,000 / 20,000 |
| `json` | 10,000 / 20,000 | 8,000 / 18,000 |
| `pipelines` | 10,000 / 20,000 | 5,000 / 12,000 |
| `dom` | 35,000 / 75,000 | 20,000 / 45,000 |
| `react` | 40,000 / 70,000 | 18,000 / 65,000 |

## Installer & WSL2 Notes

- **Installer flags**: `sh install.sh --version` prints the installer version (`0.93.0`); `sh install.sh --uninstall` removes `$PREFIX/bloodx`. On x86-64 hosts, `install.sh` checks `/proc/cpuinfo` for AVX2 (`x86-64-v3`) and warns if building from source is recommended.
- **WSL2 MCP stdio**: On Windows via WSL2, point your Windows MCP host at `wsl.exe -e /home/<user>/.local/bin/bloodx mcp` (or run `bloodx mcp-http --port 3123` inside WSL2 and connect over `http://127.0.0.1:3123/mcp`).
