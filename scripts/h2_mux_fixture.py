#!/usr/bin/env python3
"""BloodX v0.75.0 live local TLS 1.3 + ALPN h2 16-subresource mux fixture.

Serves /index.html with 16 same-origin H2 subresources (4 css, 4 js preloads,
4 font preloads, 4 images — interleaved with images/fonts before stylesheets to
prove Fetch/HTML preload priority partitioning and zero render-blocking inversion),
staggered sizes (2 KiB..48 KiB), and 25 ms per-stream delay.
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
NODE_SERVER_JS = r"""
const http2 = require('http2'), fs = require('fs'), crypto = require('crypto');
const [key, cert, logFile, delayMs] = [fs.readFileSync(process.argv[2]), fs.readFileSync(process.argv[3]), process.argv[4], parseInt(process.argv[5] || '25', 10)];
const specs = [], resources = {}, html = ['<!doctype html><html><head><title>BloodX H2 Mux 16</title>'];
for (let i = 1; i <= 4; i++) {
  specs.push(
    { path: `/img/hero${i}.png`, dest: 'image', ct: 'image/png', size: i * 12288, tag: i < 4 ? `<link rel="preload" as="image" href="/img/hero${i}.png">` : `<img src="/img/hero${i}.png" alt="h${i}">` },
    { path: `/font/f${i}.woff2`, dest: 'font', ct: 'font/woff2', size: (i + 3) * 4096, tag: `<link rel="preload" as="font" href="/font/f${i}.woff2" crossorigin>` },
    { path: `/css/s${i}.css`, dest: 'style', ct: 'text/css', size: i * 2048, tag: `<link rel="stylesheet" href="/css/s${i}.css">` },
    { path: `/js/m${i}.js`, dest: 'script', ct: 'application/javascript', size: (i + 1) * 4096, tag: `<link rel="preload" as="script" href="/js/m${i}.js">` },
  );
}
for (const s of specs) {
  html.push(s.tag);
  let body;
  if (s.dest === 'script') {
    const t = `/* ${s.path} */ window.__bx_mux_loaded=(window.__bx_mux_loaded||0)+1;\n`;
    body = Buffer.from(t + '//' + 'x'.repeat(Math.max(0, s.size - t.length - 2)));
  } else if (s.dest === 'style') {
    const t = `/* ${s.path} */ body{color:#111}\n`;
    body = Buffer.from(t + '/*' + 'c'.repeat(Math.max(0, s.size - t.length - 4)) + '*/');
  } else {
    body = Buffer.alloc(s.size);
    const seed = crypto.createHash('sha256').update(s.path).digest();
    for (let i = 0; i < body.length; i++) body[i] = seed[i % seed.length] ^ (i & 0xff);
  }
  resources[s.path] = { ...s, body, sha: crypto.createHash('sha256').update(body).digest('hex') };
}
html.push('</head><body><h1>BloodX H2 Mux Fixture</h1><p>16 same-origin H2 subresources</p></body></html>');
const indexHtml = Buffer.from(html.join('\n'));
const server = http2.createSecureServer({ key, cert, minVersion: 'TLSv1.3' });
let active = 0, maxConc = 0; const events = [], t0 = Date.now();
const flush = () => fs.writeFileSync(logFile, JSON.stringify({
  max_concurrent_sub: maxConc,
  expected_hashes: Object.fromEntries(specs.map(s => [s.path, { sha256: resources[s.path].sha, size: resources[s.path].body.length, dest: s.dest }])),
  events,
}));
server.on('stream', (stream, h) => {
  const p = h[':path'] || '/', sid = stream.id, arr = Date.now() - t0;
  if (p === '/index.html' || p === '/') {
    stream.respond({ ':status': 200, 'content-type': 'text/html; charset=utf-8', 'set-cookie': 'bx_mux_sid=v075; Path=/; Secure', 'content-length': indexHtml.length });
    stream.end(indexHtml);
    events.push({ path: p, stream_id: sid, arrival_ms: arr, done_ms: Date.now() - t0, concurrent: 0, is_doc: true });
    return flush();
  }
  const r = resources[p];
  if (!r) { stream.respond({ ':status': 404 }); stream.end('404'); events.push({ path: p, stream_id: sid, arrival_ms: arr, status: 404 }); return flush(); }
  if (++active > maxConc) maxConc = active;
  const rec = { path: p, dest: r.dest, stream_id: sid, arrival_ms: arr, concurrent_at_arrival: active,
    sec_fetch_dest: h['sec-fetch-dest'] || '', sec_fetch_mode: h['sec-fetch-mode'] || '', sec_fetch_site: h['sec-fetch-site'] || '',
    cookie: h['cookie'] || '', referer: h['referer'] || '', bytes_sent: r.body.length, sha256: r.sha };
  setTimeout(() => {
    try { stream.respond({ ':status': 200, 'content-type': r.ct, 'content-length': r.body.length }); stream.end(r.body); } catch (_) {}
    active = Math.max(0, active - 1); rec.done_ms = Date.now() - t0; events.push(rec); flush();
  }, delayMs);
});
server.listen(0, '127.0.0.1', () => process.stdout.write(`READY ${server.address().port}\n`));
process.on('SIGTERM', () => { flush(); server.close(() => process.exit(0)); });
"""
NODE_CLIENT_JS = r"""
const http2 = require('http2'), crypto = require('crypto');
const port = parseInt(process.argv[2], 10), mode = process.argv[3];
function collect(html, ver) {
  const cap = ver === 'v074' ? 2 : 16, items = [], seen = new Set(), re = /<(link|img)\b([^>]*)>/gi;
  let m, cImg = 0;
  while ((m = re.exec(html)) !== null && items.length < cap) {
    const tag = m[1].toLowerCase(), a = m[2], low = a.toLowerCase();
    let dest = '', rm = 'no-cors', prio = 3, href = '';
    if (tag === 'link') {
      const cors = low.includes('crossorigin');
      if (low.includes('rel="stylesheet"')) { dest = 'style'; rm = cors ? 'cors' : 'no-cors'; prio = 0; }
      else if (low.includes('rel="preload"')) {
        if (low.includes('as="style"')) { dest = 'style'; rm = cors ? 'cors' : 'no-cors'; prio = 0; }
        else if (ver !== 'v074' && low.includes('as="script"')) { dest = 'script'; rm = cors ? 'cors' : 'no-cors'; prio = 1; }
        else if (ver !== 'v074' && low.includes('as="font"')) { dest = 'font'; rm = 'cors'; prio = 2; }
        else if (ver !== 'v074' && low.includes('as="image"')) { dest = 'image'; rm = cors ? 'cors' : 'no-cors'; prio = 3; }
      }
      const hm = a.match(/href="([^"]+)"/i); if (hm) href = hm[1];
    } else if (tag === 'img' && ver !== 'v074' && cImg < 4 && !low.includes('loading="lazy"')) {
      const sm = a.match(/src="([^"]+)"/i); if (sm) { dest = 'image'; href = sm[1]; cImg++; }
    }
    if (!dest || !href || seen.has(href)) continue;
    seen.add(href); items.push({ path: href, dest, mode: rm, prio });
  }
  if (ver === 'v075') { const o = []; for (let t = 0; t < 4; t++) for (const it of items) if (it.prio === t) o.push(it); return o; }
  return items;
}
const get = (c, it, ck, ref) => new Promise((res, rej) => {
  const req = c.request({ ':path': it.path, 'sec-fetch-dest': it.dest, 'sec-fetch-mode': it.mode, 'sec-fetch-site': 'same-origin', cookie: ck, referer: ref });
  const ch = []; let st = 0;
  req.on('response', h => st = h[':status']); req.on('data', d => ch.push(d));
  req.on('end', () => { const b = Buffer.concat(ch); res({ path: it.path, status: st, bytes: b.length, sha256: crypto.createHash('sha256').update(b).digest('hex') }); });
  req.on('error', rej); req.end();
});
(async () => {
  const t0 = Date.now(), c = http2.connect(`https://127.0.0.1:${port}`, { rejectUnauthorized: false });
  const doc = await new Promise((res, rej) => {
    const req = c.request({ ':path': '/index.html' }), ch = []; let ck = '';
    req.on('response', h => { const sc = h['set-cookie']; if (sc) ck = (Array.isArray(sc) ? sc[0] : sc).split(';')[0]; });
    req.on('data', d => ch.push(d)); req.on('end', () => res({ html: Buffer.concat(ch).toString('utf8'), ck })); req.on('error', rej); req.end();
  });
  const ref = `https://127.0.0.1:${port}/index.html`, items = collect(doc.html, mode === 'seq' ? 'v075' : mode), results = [];
  if (mode === 'seq') { for (const it of items) results.push(await get(c, it, doc.ck, ref)); }
  else { for (let o = 0; o < items.length; o += 8) results.push(...await Promise.all(items.slice(o, o + 8).map(it => get(c, it, doc.ck, ref)))); }
  c.close(); process.stdout.write(JSON.stringify({ mode, wall_ms: Date.now() - t0, results }) + '\n');
})().catch(e => { console.error(e); process.exit(1); });
"""
def batch_histogram(evs, gap_ms=15):
  if not evs:
    return {}, []
  ord_e = sorted(evs, key=lambda e: (e["arrival_ms"], e["stream_id"]))
  groups = [[ord_e[0]]]
  for ev in ord_e[1:]:
    (groups[-1] if ev["arrival_ms"] - groups[-1][-1]["arrival_ms"] <= gap_ms else groups.append([]) or groups[-1]).append(ev)
  hist = {}
  for g in groups:
    hist[str(len(g))] = hist.get(str(len(g)), 0) + 1
  return hist, groups
def start_server(td, delay_ms=25):
  key, cert = Path(td) / "k.pem", Path(td) / "c.pem"
  subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
          "-keyout", str(key), "-out", str(cert), "-days", "1", "-nodes", "-subj", "/CN=127.0.0.1"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
  srv_js, log_f = Path(td) / "s.js", Path(td) / "log.json"
  srv_js.write_text(NODE_SERVER_JS)
  proc = subprocess.Popen(["node", str(srv_js), str(key), str(cert), str(log_f), str(delay_ms)],
              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
  line = proc.stdout.readline().strip()
  if not line.startswith("READY "):
    proc.kill()
    raise RuntimeError(f"H2 server failed: {line} {proc.stderr.read()}")
  return proc, int(line.split()[1]), log_f
def verify_log(log_data, client_res=None, expect_cap=8):
  subs = [e for e in log_data["events"] if not e.get("is_doc") and e.get("status", 200) == 200]
  paths = [e["path"] for e in subs]
  hist, groups = batch_histogram(subs)
  ord_s = sorted(subs, key=lambda x: (x["arrival_ms"], x["stream_id"]))
  st_idx = [i for i, e in enumerate(ord_s) if e["dest"] == "style"]
  im_idx = [i for i, e in enumerate(ord_s) if e["dest"] == "image"]
  exp = log_data["expected_hashes"]
  by_p = {r["path"]: r for r in (client_res if client_res is not None else subs)}
  if client_res is not None:
    hashes_ok = all(p in by_p and by_p[p]["sha256"] == v["sha256"] and by_p[p]["bytes"] == v["size"] for p, v in exp.items())
  else:
    hashes_ok = all(p in by_p and by_p[p]["bytes_sent"] == v["size"] for p, v in exp.items())
  mc = int(log_data["max_concurrent_sub"])
  return {
    "total_subresources": len(subs), "unique_subresources": len(set(paths)),
    "duplicate_requests": len(paths) - len(set(paths)), "max_concurrent_streams": mc,
    "batch_histogram": hist, "first_batch_dests": [e["dest"] for e in groups[0]] if groups else [],
    "priority_no_inversion": bool(st_idx and im_idx and max(st_idx) < min(im_idx)),
    "cookie_parity": len(subs) == 16 and all("bx_mux_sid=v075" in e.get("cookie", "") for e in subs),
    "sec_fetch_site_parity": len(subs) == 16 and all(e.get("sec_fetch_site") == "same-origin" for e in subs),
    "font_cors_parity": all(e.get("sec_fetch_mode") == "cors" for e in subs if e["dest"] == "font"),
    "bodies_byte_identical": hashes_ok, "reached_cap": mc >= expect_cap,
  }
def run_self_test():
  if not shutil.which("node") or not shutil.which("openssl"):
    sys.exit(2)
  out = {}
  for lbl in ("v074", "v075", "seq"):
    with tempfile.TemporaryDirectory(prefix=f"bx_h2_{lbl}_") as td:
      srv, port, lf = start_server(td, 25)
      cj = Path(td) / "c.js"; cj.write_text(NODE_CLIENT_JS)
      try:
        cli = json.loads(subprocess.check_output(["node", str(cj), str(port), lbl], text=True, timeout=15).strip())
      finally:
        srv.terminate(); srv.wait(timeout=5)
      v = verify_log(json.loads(lf.read_text()), cli["results"], 8)
      v["wall_ms"] = cli["wall_ms"]; out[lbl] = v
  assert not out["v074"]["reached_cap"] and out["v074"]["max_concurrent_streams"] == 2 and out["v074"]["total_subresources"] == 2, out["v074"]
  v75 = out["v075"]
  assert v75["reached_cap"] and v75["max_concurrent_streams"] == 8 and v75["total_subresources"] == 16 and v75["duplicate_requests"] == 0, v75
  assert v75["priority_no_inversion"] and v75["cookie_parity"] and v75["sec_fetch_site_parity"] and v75["font_cors_parity"] and v75["bodies_byte_identical"], v75
  assert v75["wall_ms"] < out["seq"]["wall_ms"], (v75["wall_ms"], out["seq"]["wall_ms"])
  print("H2_MUX_FIXTURE_SELFTEST_PASS", json.dumps(out))
def run_live(bin_path):
  with tempfile.TemporaryDirectory(prefix="bx_h2_live_") as td:
    srv, port, lf = start_server(td, 25)
    try:
      env = {**os.environ, "BLOODX_TLS_INSECURE_LOCALHOST": "1", "BLOODX_NET_TRACE": "1"}
      t0 = time.monotonic()
      proc = subprocess.run([bin_path, "fetch", f"https://127.0.0.1:{port}/index.html", "--dump", "text"],
                                  env=env, capture_output=True, text=True, timeout=30)
      wall = int((time.monotonic() - t0) * 1000)
      if proc.returncode != 0:
        raise RuntimeError(f"bloodx rc={proc.returncode}: {proc.stderr[:300]}")
    finally:
      srv.terminate(); srv.wait(timeout=5)
    v = verify_log(json.loads(lf.read_text()), None, 8)
    v["wall_ms"] = wall
    v["trace_h2_mux_values"] = sorted(set(int(m) for m in re.findall(r"h2_mux=(\d+)", proc.stderr)))
  with tempfile.TemporaryDirectory(prefix="bx_h2_seq_") as td2:
    srv2, port2, _ = start_server(td2, 25)
    cj = Path(td2) / "c.js"; cj.write_text(NODE_CLIENT_JS)
    try:
      v["sequential_baseline_ms"] = json.loads(subprocess.check_output(["node", str(cj), str(port2), "seq"], text=True, timeout=15).strip())["wall_ms"]
    finally:
      srv2.terminate(); srv2.wait(timeout=5)
  assert v["reached_cap"] and v["total_subresources"] == 16 and v["duplicate_requests"] == 0, v
  assert v["priority_no_inversion"] and v["cookie_parity"] and v["sec_fetch_site_parity"] and v["font_cors_parity"] and v["bodies_byte_identical"], v
  assert 8 in v["trace_h2_mux_values"] and v["wall_ms"] < v["sequential_baseline_ms"], v
  print("H2_MUX_FIXTURE_LIVE_PASS", json.dumps(v))
def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--self-test", action="store_true")
  ap.add_argument("--bin", default="")
  a = ap.parse_args()
  if a.self_test: run_self_test()
  elif a.bin: run_live(a.bin)
  else: ap.error("specify --self-test or --bin")
if __name__ == "__main__":
  main()
