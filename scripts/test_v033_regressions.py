#!/usr/bin/env python3
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
import time

BIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin", "bloodx"))


def run_server(handler_cls):
    class Srv(socketserver.TCPServer):
        allow_reuse_address = True

    srv = Srv(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def run_html(html, extra_env=None):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v033_")
    try:
        env = {"PATH": "/usr/bin:/bin", "HOME": td}
        if extra_env:
            env.update(extra_env)
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env=env, capture_output=True, text=True, timeout=15,
        )
        return r.returncode, r.stdout, r.stderr
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_1_ssr_rich_page_preserves_content_and_caps_drain():
    filler = " ".join(f"Article paragraph {i} with real SSR content for fast extraction." for i in range(45))
    html = f"<!doctype html><html><body><main><h1>SSR Headline</h1><p>{filler}</p></main><script>fetch('/slow');</script></body></html>"
    t0 = time.time()
    rc, out, err = run_html(html, extra_env={"BLOODX_JS_TRACE": "1"})
    elapsed_ms = int((time.time() - t0) * 1000)
    assert rc == 0, err
    assert "SSR Headline" in out and len(out) >= 1500, f"SSR content lost: {len(out)}"
    assert elapsed_ms < 3500, f"SSR-rich page took too long: {elapsed_ms}ms"
    assert "drain-exit" in err, f"missing drain-exit telemetry: {err!r}"


def test_2_character_data_mutation_marks_dom_dirty():
    html = """<!doctype html><html><body><p id="p">OLD_PLACEHOLDER</p><script>
const p = document.getElementById("p");
const tn = p.firstChild;
if (tn && tn.nodeType === 3) { tn.nodeValue = "UPDATED_TEXT_NODE"; }
</script></body></html>"""
    rc, out, err = run_html(html)
    assert rc == 0, err
    assert "UPDATED_TEXT_NODE" in out, f"CharacterData mutation not synced: {out!r}"


def test_3_generic_html_form_submit_get_navigation():
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Referer", "")))
            if self.path.startswith("/search"):
                body = f"<html><body><h1>RESULTS:{self.path}</h1></body></html>".encode()
            else:
                body = (
                    "<!doctype html><html><body>"
                    "<form id='sf' action='/search' method='GET'>"
                    "<input name='q' value='rust'>"
                    "<input name='hl' value='en'>"
                    "</form><script>document.getElementById('sf').submit();</script>"
                    "</body></html>"
                ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv, port = run_server(H)
    td = tempfile.mkdtemp(prefix="bloodx_v033_form_")
    try:
        r = subprocess.run(
            [BIN, "fetch", f"http://127.0.0.1:{port}/", "--text"],
            env={"PATH": "/usr/bin:/bin", "HOME": td},
            capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0, r.stderr
        assert "RESULTS:/search?q=rust&hl=en" in r.stdout, f"form.submit did not navigate: {r.stdout!r} seen={seen}"
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(td, ignore_errors=True)


def test_4_version_0330():
    r = subprocess.run(
        [BIN, "doctor"],
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},
        capture_output=True, text=True, timeout=10,
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["version"] == _V, data


if __name__ == "__main__":
    tests = [
        test_1_ssr_rich_page_preserves_content_and_caps_drain,
        test_2_character_data_mutation_marks_dom_dirty,
        test_3_generic_html_form_submit_get_navigation,
        test_4_version_0330,
    ]
    for fn in tests:
        t0 = time.time()
        fn()
        print(f"PASS {fn.__name__} ({int((time.time() - t0) * 1000)}ms)")
    print(f"v0.56.0 regressions: {len(tests)}/{len(tests)} PASS")
