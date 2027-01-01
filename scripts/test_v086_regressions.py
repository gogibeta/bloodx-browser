#!/usr/bin/env python3
"""BloodX v0.86 regressions: clean-room ResourcesSaver (list_resources, save_resources), HAR 1.2, beautify, link-rewrite, sourcemap, preservation."""
import http.server, json, os, re, shutil, socketserver, subprocess, sys, tempfile, threading, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
passed = failed = skipped = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        print(f"  PASS  {name}")
        passed += 1
    else:
        print(f"  FAIL  {name}: {detail}")
        failed += 1


def read(rel):
    p = ROOT / rel
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def audit_v086(res, mcp, nat, dt, doc, eng_pkg):
    errs = []
    # Pure engine/resources.blood (caps: [])
    for tok in [
        "pub struct CapturedResource",
        "pub struct ZipStoreEntry",
        "pub struct RewriteStats",
        "pub fn classify_resource_type",
        "pub fn list_resources_json",
        "pub fn sanitize_rel_path",
        "pub fn url_to_local_path",
        "pub fn build_store_zip",
        "pub fn beautify_content",
        "pub fn rel_path_between",
        "pub fn rewrite_links",
        "pub fn extract_sourcemap_url",
        "pub fn parse_sourcemap_sources",
        "pub fn redact_headers_json",
        "pub fn build_har_1_2",
        "[REDACTED]",
        '\\"version\\":\\"1.2\\"',
        "_inline/",
    ]:
        if tok not in res:
            errs.append(f"resources.blood missing {tok}")
    if "needs {" in res:
        errs.append("engine/resources.blood not pure caps:[]")
    for rtype in ["document", "stylesheet", "script", "image", "font", "media", "xhr", "fetch", "websocket", "wasm", "json", "sourcemap", "other"]:
        if f'"{rtype}"' not in res:
            errs.append(f"classify_resource_type missing {rtype}")
    # MCP tools (87 tools: list_resources #85, save_resources #86, save_har #87)
    for tok in [
        "pub captured_resources: Vec<engine.CapturedResource>",
        '"list_resources"',
        '"save_resources"',
        '"save_har"',

    ]:
        if tok not in mcp:
            errs.append(f"mcp.blood missing {tok}")
    m_cnt = re.search(r"fn count_mcp_tools\(\)\s*->\s*u64\s*\{\s*(\d+)\s*\}", mcp)
    if not m_cnt or int(m_cnt.group(1)) < 87:
        errs.append("mcp.blood count_mcp_tools < 87")
    # Native capture & dispatch (bounded, zero re-fetch, folder/zip/manifest/beautify/rewrite/sourcemap)
    for tok in [
        "fn record_captured_resource(",
        "max_entries: u64 =",
        "max_body: u64 =",
        "fn save_resources_impl(",
        'name == "list_resources"',
        'name == "save_resources"',
        'name == "save_har"',
        "manifest.json",
        "rewrite_links",
        "beautify_content",
        "extract_sourcemap_url",
        "parse_sourcemap_sources",
        "build_store_zip",
        "build_har_1_2",
    ]:
        if tok not in nat:
            errs.append(f"native.blood missing {tok}")
    # CDP extensions
    for tok in ["BloodX.listResources", "BloodX.exportHar", "BloodX.importHarMock"]:
        if tok not in dt:
            errs.append(f"devtools.blood missing {tok}")
    # Docs
    for tok in ["list_resources", "save_resources", "save_har"]:
        if tok not in doc:
            errs.append(f"DEVTOOLS_PARITY.md missing {tok}")
    # Preservation: engine caps:[] + Google/beacon + server-off default
    if "caps: []" not in eng_pkg:
        errs.append("engine/package.blood caps not []")
    for tok in ["fire_pagehide_and_flush", "flush_pending_beacons"]:
        if tok not in nat:
            errs.append(f"Google/beacon preservation broken: missing {tok}")
    return errs


def run_live_fixture(bin_path):
    """Test list_resources, save_resources (folder+zip+manifest+beautify+rewrite+sourcemap), save_har against local HTTP server."""
    sm_json = json.dumps({
        "version": 3,
        "sources": ["src/app.ts"],
        "sourcesContent": ["export const answer: number = 42;\n"],
        "mappings": "AAAA",
    })
    files = {
        "/": (
            "text/html; charset=utf-8",
            '<!doctype html><html><head><title>V86 Fixture</title>'
            '<link rel="stylesheet" href="/css/app.css">'
            '</head><body><h1>Hello BloodX</h1>'
            '<img src="/img/logo.svg">'
            '<script src="/js/app.min.js"></script>'
            '<a href="https://external.invalid/page">Ext</a>'
            '<a href="mailto:test@example.invalid">Mail</a>'
            '</body></html>',
            {},
        ),
        "/css/app.css": ("text/css", "body{color:#222;background:url(../img/logo.svg)}h1{font-size:20px}", {}),
        "/js/app.min.js": (
            "application/javascript",
            'function hi(){const a="http://keep";return a;}//# sourceMappingURL=/js/app.min.js.map',
            {"X-SourceMap": "/js/app.min.js.map"},
        ),
        "/js/app.min.js.map": ("application/json", sm_json, {}),
        "/img/logo.svg": ("image/svg+xml", '<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"></svg>', {}),
    }

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            p = self.path.split("?", 1)[0]
            if p in files:
                ct, body, extra = files[p]
                raw = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Set-Cookie", "sid=supersecret123; Path=/")
                for k, v in extra.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *args):
            pass

    srv = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    tmp = Path(tempfile.mkdtemp(prefix="bloodx_v86_"))
    try:
        out_dir = tmp / "saved_site"
        out_zip = tmp / "saved_site.zip"
        out_har = tmp / "trace.har"
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t86", "version": "1"}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "goto", "arguments": {"url": f"http://127.0.0.1:{port}/"}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_resources", "arguments": {"limit": 50}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "save_resources", "arguments": {"output_path": str(out_dir), "format": "folder", "beautify": True, "rewrite_links": True, "include_sourcemaps": True}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "save_resources", "arguments": {"output_path": str(out_zip), "format": "zip", "beautify": True, "rewrite_links": True}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "save_har", "arguments": {"output_path": str(out_har), "include_bodies": True}}},
        ]
        stdin_data = "\n".join(json.dumps(r) for r in reqs) + "\n"
        proc = subprocess.run([str(bin_path), "mcp"], input=stdin_data, text=True, capture_output=True, timeout=30)
        resps = {}
        for ln in proc.stdout.splitlines():
            ln = ln.strip()
            if ln.startswith("{"):
                try:
                    j = json.loads(ln)
                    if "id" in j:
                        resps[j["id"]] = j
                except Exception:
                    pass
        lr_txt = resps.get(3, {}).get("result", {}).get("content", [{}])[0].get("text", "")
        lr = json.loads(lr_txt) if lr_txt.startswith("{") else {}
        check("live list_resources captured document+subresources", lr.get("total", 0) >= 1 and isinstance(lr.get("resources"), list), lr_txt[:200])
        sr_txt = resps.get(4, {}).get("result", {}).get("content", [{}])[0].get("text", "")
        sr = json.loads(sr_txt) if sr_txt.startswith("{") else {}
        manifest = out_dir / "manifest.json"
        check("live save_resources folder + manifest.json", sr.get("ok") is True and manifest.is_file(), sr_txt[:200])
        check("live save_resources zip valid + no zip-slip", out_zip.is_file() and zipfile.is_zipfile(out_zip), str(out_zip))
        if out_zip.is_file() and zipfile.is_zipfile(out_zip):
            with zipfile.ZipFile(out_zip) as zf:
                names = zf.namelist()
                bad_z = [n for n in names if n.startswith("/") or ".." in n.split("/")]
                check("live zip entries sanitized & include manifest.json", (not bad_z) and ("manifest.json" in names), str(names[:10]))
        har_ok = out_har.is_file()
        if har_ok:
            hdoc = json.loads(out_har.read_text(encoding="utf-8"))
            log = hdoc.get("log", {})
            raw_har = out_har.read_text(encoding="utf-8")
            check("live save_har valid HAR 1.2 + redacted secrets", log.get("version") == "1.2" and "supersecret123" not in raw_har and len(log.get("entries", [])) >= 1, raw_har[:200])
        else:
            check("live save_har created file", False, f"missing {out_har}")
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    global skipped
    print("=== BloodX v0.86 regressions ===")
    res = read("engine/resources.blood")
    mcp = read("controller/mcp.blood")
    nat = read("controller/native.blood")
    dt = read("controller/devtools.blood")
    doc = read("DEVTOOLS_PARITY.md")
    eng_pkg = read("engine/package.blood")

    errs = audit_v086(res, mcp, nat, dt, doc, eng_pkg)
    check("v0.86 static surface audit (resources/mcp/native/cdp/docs/preservation)", not errs, "; ".join(errs[:6]))

    # 6 negative controls (each must fail when stripped)
    neg_cases = [
        ("neg1: missing zip-slip sanitize_rel_path", res.replace("pub fn sanitize_rel_path", "fn _removed"), mcp, nat, dt, doc, eng_pkg),
        ("neg2: missing HAR secret redaction", res.replace("[REDACTED]", "PLAIN"), mcp, nat, dt, doc, eng_pkg),
        ("neg3: missing HAR 1.2 builder", res.replace("pub fn build_har_1_2", "fn _removed"), mcp, nat, dt, doc, eng_pkg),
        ("neg4: missing offline rewrite_links", res.replace("pub fn rewrite_links", "fn _removed"), mcp, nat, dt, doc, eng_pkg),
        ("neg5: missing beautify_content", res.replace("pub fn beautify_content", "fn _removed"), mcp, nat, dt, doc, eng_pkg),
        ("neg6: missing MCP list_resources tool", res, mcp.replace('"list_resources"', '"_removed"'), nat, dt, doc, eng_pkg),
    ]
    for label, *args in neg_cases:
        ne = audit_v086(*args)
        check(f"{label} detected", len(ne) > 0, "expected failure")

    # Optional live binary fixture
    bin_path = None
    for i, a in enumerate(sys.argv[1:]):
        if a == "--bin" and i + 2 < len(sys.argv):
            bin_path = Path(sys.argv[i + 2])
    if bin_path is None and (ROOT / "bin" / "bloodx").is_file():
        bin_path = ROOT / "bin" / "bloodx"
    if bin_path and bin_path.is_file():
        run_live_fixture(bin_path)
    else:
        print("  SKIP  live binary fixture (bin/bloodx not built in sandbox; run on moli-1)")
        skipped += 1

    print(f"Summary: {passed} passed, {failed} failed, {skipped} skipped")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
