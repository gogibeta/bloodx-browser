# Benchmarks

## Measured numbers (v0.91.0)

Measured on Linux x86-64 (100% pure-Blood native engine):

| Metric | Value |
| --- | --- |
| Binary | 10,398,104 B (~10.4 MB, v0.91.0 `moli-1` release) |
| Idle RAM (PSS) | 4,437–4,666 KB jitless / 4,606–4,785 KB Maglev (~4.6 MB, `moli-1` v0.91.0) zero-env `doctor`; Wiki20 20/20, ~61 MB final PSS (`moli-1` v0.91.0); 40-site suite ~22.6–23.1 MB; 100 tabs 10.53 MB PSS, 6 resident / 94 frozen (lightpanda-1 v0.91.0) |
| MCP tools | 87 (100% pure-Blood native; native CDP/WebDriver/BiDi, no external Chromium) |
| Native 40-site suite (`moli-1` v0.91.0 live, zero env vars) | `35/1/4` native=40 ×3; jitless median `453/382 ms`, Maglev median `356 ms`, p95 ~5.1 s |
| Google Search (`moli-1` v0.91.0 live) | Fresh direct/form/warm `0` both modes; Maglev same-profile repeat `4/4` SERP, jitless repeat `0/4`; stock Moli `6/6` SERP interleaved same IP — stable fresh 3/3 not met |
| CreepJS (`moli-1` v0.91.0 live) | **36,937–36,939 chars** both modes (`0/0/0`) |
| Live TLS / HTTP/2 | Chrome TLS 1.3 + native HTTP/2 & HPACK (`h2,http/1.1` ALPN, JA4 `t13d1516h2_8daaf6152771_a66db7f775f8`, Akamai H2 `1:65536;2:0;4:6291456;6:262144\|15663105\|0\|m,a,s,p`) + 1-RTT 2–8-stream pooled H2 multiplexing |
| DOM & Selector Performance (`moli-1` v0.82.0 live) | `bench9 dom` `1,700/1,700 µs` jitless/Maglev; `bench33` `31/33` jitless / `32/33` Maglev sink-equal (`S3/R3` timeouts) |
| Tests (v0.91.0 live) | `86/86` Blood unit + `976/976` integration + 87/87 MCP + 10/10 agentic + headless/headed + static 133 + regressions `76/76` (moli-1), vendor `77/77` (obscura-1/cloakbrowser-1) |

## Current limits

- **JavaScript scope:** page JS runs on the in-process
  [`v8-blood`](https://github.com/yvescomputer/v8-blood) backend (`--jitless`;
  see `V8BRIDGE.md`) behind the BloodX DOM/Web API layer. Heavy bundled
  apps with unsupported Maglev compiler traps automatically fall back per-page to `--jitless` via isolated `fork()`/`waitpid()` without crashing the browser process.
- **TLS & HTTP/2:** live native HTTPS uses a pure-Blood Chrome-cohort TLS 1.3
  transport with native RFC 9113 HTTP/2 framing + RFC 7541 HPACK (`engine/http2.blood`,
  GREASE, 15 cipher suites, X.509 validation, honest `h2,http/1.1` ALPN;
  JA4 `t13d1516h2_8daaf6152771_a66db7f775f8`, Akamai H2
  `1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p`) with clean automatic
  `http/1.1` fallback when a server selects `http/1.1`. A legacy backend
  remains available with `BLOODX_TLS_BACKEND=legacy`.
- **Screenshots:** native PNG screenshots are a structural
  software-rasterized viewport, not full CSS/Flexbox pixel layout.
- **Platforms:** Linux x86-64 and aarch64. macOS/Windows require native
  SDK linking.
- **No CAPTCHA solver:** Turnstile, hCaptcha, reCAPTCHA, and DataDome
  challenges are detected and reported, never bypassed.
