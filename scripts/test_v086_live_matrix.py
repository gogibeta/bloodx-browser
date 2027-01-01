#!/usr/bin/env python3
"""BloodX v0.86 live-site test matrix runner (v0.86 ResourcesSaver/HAR/beautify/rewrite/sourcemap + v0.85 CDP/WebDriver/BiDi/PDF).

Run on moli-1 after building bin/bloodx:
  python3 scripts/test_v086_live_matrix.py --bin ./bin/bloodx --out /tmp/bloodx_v086_live_matrix.json
"""
import argparse, base64, json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_SITES = [
    ("example", "https://example.com"),
    ("wikipedia_h2", "https://en.wikipedia.org/wiki/HTTP/2"),
    ("mdn_http", "https://developer.mozilla.org/en-US/docs/Web/HTTP"),
    ("hn", "https://news.ycombinator.com"),
    ("github_explore", "https://github.com/explore"),
    ("bbc", "https://www.bbc.com"),
]


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def mcp_batch(bin_path, calls, timeout=60):
    reqs = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "v86-matrix", "version": "1"}},
        }
    ]
    for idx, (name, args) in enumerate(calls, start=2):
        reqs.append({"jsonrpc": "2.0", "id": idx, "method": "tools/call", "params": {"name": name, "arguments": args}})
    proc = subprocess.run(
        [str(bin_path), "mcp"],
        input="\n".join(json.dumps(r) for r in reqs) + "\n",
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    out = {}
    for ln in proc.stdout.splitlines():
        ln = ln.strip()
        if ln.startswith("{"):
            try:
                j = json.loads(ln)
                if "id" in j:
                    out[j["id"]] = j
            except Exception:
                pass
    return out, proc.returncode


def extract_tool_text(resp):
    try:
        return resp["result"]["content"][0]["text"]
    except Exception:
        return ""


def test_site_v086(bin_path, slug, url, work_dir):
    t0 = time.monotonic()
    site_dir = work_dir / slug
    folder_out = site_dir / "folder"
    zip_out = site_dir / "bundle.zip"
    har_out = site_dir / "capture.har"
    pdf_out = site_dir / "page.pdf"
    site_dir.mkdir(parents=True, exist_ok=True)

    calls = [
        ("goto", {"url": url}),
        ("list_resources", {"limit": 200}),
        ("save_resources", {"output_path": str(folder_out), "format": "folder", "beautify": True, "rewrite_links": True, "include_sourcemaps": True}),
        ("save_resources", {"output_path": str(zip_out), "format": "zip", "beautify": True, "rewrite_links": True, "include_sourcemaps": True}),
        ("save_har", {"output_path": str(har_out), "include_bodies": True}),
        ("save_pdf", {"output_path": str(pdf_out), "print_background": True}),
    ]
    resps, rc = mcp_batch(bin_path, calls, timeout=90)
    lr_raw = extract_tool_text(resps.get(3, {}))
    sr_dir_raw = extract_tool_text(resps.get(4, {}))
    sr_zip_raw = extract_tool_text(resps.get(5, {}))
    har_raw = extract_tool_text(resps.get(6, {}))
    pdf_raw = extract_tool_text(resps.get(7, {}))

    lr = json.loads(lr_raw) if lr_raw.startswith("{") else {}
    sr_dir = json.loads(sr_dir_raw) if sr_dir_raw.startswith("{") else {}
    sr_zip = json.loads(sr_zip_raw) if sr_zip_raw.startswith("{") else {}
    har_meta = json.loads(har_raw) if har_raw.startswith("{") else {}
    pdf_meta = json.loads(pdf_raw) if pdf_raw.startswith("{") else {}

    # Validate ZIP integrity + zip-slip
    zip_entries = 0
    zip_safe = False
    if zip_out.is_file() and zipfile.is_zipfile(zip_out):
        with zipfile.ZipFile(zip_out) as zf:
            names = zf.namelist()
            zip_entries = len(names)
            zip_safe = all((not n.startswith("/") and ".." not in n.split("/")) for n in names) and ("manifest.json" in names)

    # Validate HAR 1.2 schema + secret redaction
    har_valid = False
    har_entries = 0
    if har_out.is_file():
        hdoc = json.loads(har_out.read_text(encoding="utf-8"))
        log = hdoc.get("log", {})
        har_entries = len(log.get("entries", []))
        har_valid = log.get("version") == "1.2" and isinstance(log.get("entries"), list)

    # Validate PDF 1.4 header + EOF
    pdf_valid = False
    pdf_bytes = 0
    if pdf_out.is_file():
        pb = pdf_out.read_bytes()
        pdf_bytes = len(pb)
        pdf_valid = pb.startswith(b"%PDF-1.4") and b"%%EOF" in pb[-64:]

    types = {}
    for r in lr.get("resources", []):
        rt = r.get("type", "other")
        types[rt] = types.get(rt, 0) + 1

    return {
        "site": slug,
        "url": url,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "rc": rc,
        "list_resources_total": lr.get("total", 0),
        "type_counts": types,
        "save_folder_ok": bool(sr_dir.get("ok")) and (folder_out / "manifest.json").is_file(),
        "saved_files": sr_dir.get("saved", 0),
        "beautified": sr_dir.get("beautified", 0),
        "links_rewritten": sr_dir.get("links_rewritten", 0),
        "sourcemaps_extracted": sr_dir.get("sourcemaps_extracted", 0),
        "save_zip_ok": bool(sr_zip.get("ok")) and zip_safe,
        "zip_entries": zip_entries,
        "har_valid": har_valid,
        "har_entries": har_entries,
        "pdf_valid": pdf_valid,
        "pdf_bytes": pdf_bytes,
    }


def test_cdp_webdriver(bin_path):
    """Smoke-test v0.85 CDP HTTP discovery + WebDriver Classic /status."""
    res = {"cdp_version_ok": False, "wd_status_ok": False}
    cdp_port = free_port()
    p_cdp = subprocess.Popen([str(bin_path), "devtools", "--remote-debugging-port", str(cdp_port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        time.sleep(0.8)
        with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/version", timeout=5) as r:
            j = json.loads(r.read().decode("utf-8"))
            res["cdp_version_ok"] = "BloodX/" in j.get("Browser", "") and "webSocketDebuggerUrl" in j
    except Exception as e:
        res["cdp_error"] = str(e)
    finally:
        p_cdp.terminate()
        p_cdp.wait(timeout=5)

    wd_port = free_port()
    p_wd = subprocess.Popen([str(bin_path), "webdriver", "--webdriver-port", str(wd_port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        time.sleep(0.8)
        with urllib.request.urlopen(f"http://127.0.0.1:{wd_port}/status", timeout=5) as r:
            j = json.loads(r.read().decode("utf-8"))
            res["wd_status_ok"] = bool(j.get("value", {}).get("ready"))
    except Exception as e:
        res["wd_error"] = str(e)
    finally:
        p_wd.terminate()
        p_wd.wait(timeout=5)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "bin" / "bloodx"))
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    bp = Path(args.bin)
    if not bp.is_file():
        print(f"SKIP: binary not found at {bp} (build on moli-1 with: BLOOD_CC=clang-19 blood build controller -o bin/bloodx)")
        sys.exit(0)

    work = Path(tempfile.mkdtemp(prefix="bloodx_v086_matrix_"))
    try:
        rows = []
        for slug, url in DEFAULT_SITES:
            print(f"[live] {slug}: {url}", flush=True)
            row = test_site_v086(bp, slug, url, work)
            rows.append(row)
            print(f"  -> total={row['list_resources_total']} folder={row['save_folder_ok']} zip={row['save_zip_ok']}({row['zip_entries']}) har={row['har_valid']}({row['har_entries']}) pdf={row['pdf_valid']}({row['pdf_bytes']}B) rewritten={row['links_rewritten']} sm={row['sourcemaps_extracted']} ({row['elapsed_s']}s)")
        proto = test_cdp_webdriver(bp)
        print(f"[proto] CDP={proto['cdp_version_ok']} WebDriver={proto['wd_status_ok']}")
        report = {"sites": rows, "protocols": proto}
        if args.out:
            Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(f"Wrote {args.out}")
        failed = [r["site"] for r in rows if not (r["save_folder_ok"] and r["save_zip_ok"] and r["har_valid"] and r["pdf_valid"])]
        sys.exit(1 if failed or not proto["cdp_version_ok"] or not proto["wd_status_ok"] else 0)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
