#!/usr/bin/env python3
"""BloodX v0.85 moli-1 live-test runner: CDP (raw WS + Playwright), WebDriver/BiDi (raw + Selenium), PDF & PSS."""
import base64, hashlib, json, os, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

BIN = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("bin/bloodx")
if not BIN.is_file():
    print(f"SKIP: {BIN} not found (compile on moli-1 first: BLOOD_CC=clang-19 blood build controller -o bin/bloodx)")
    sys.exit(0)

def pss_kb(pid):
    try:
        for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
            if line.startswith("Pss:"):
                return int(line.split()[1])
    except Exception:
        pass
    return -1

def ws_connect_and_rpc(host, port, path, messages):
    sock = socket.create_connection((host, port), timeout=10)
    key = base64.b64encode(os.urandom(16)).decode()
    req = f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
    sock.sendall(req.encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += sock.recv(4096)
    expect = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
    assert b"101 Switching Protocols" in resp and expect.encode() in resp, resp[:200]
    out = []
    for msg in messages:
        payload = json.dumps(msg).encode()
        mask = os.urandom(4)
        hdr = bytearray([0x81])
        if len(payload) < 126:
            hdr.append(0x80 | len(payload))
        else:
            hdr.append(0x80 | 126)
            hdr += struct.pack("!H", len(payload))
        hdr += mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        sock.sendall(bytes(hdr))
        # Read frames until reply with matching id
        while True:
            b2 = sock.recv(2)
            plen = b2[1] & 0x7F
            if plen == 126:
                plen = struct.unpack("!H", sock.recv(2))[0]
            elif plen == 127:
                plen = struct.unpack("!Q", sock.recv(8))[0]
            data = b""
            while len(data) < plen:
                data += sock.recv(plen - len(data))
            obj = json.loads(data.decode())
            if obj.get("id") == msg["id"]:
                out.append(obj)
                break
    sock.close()
    return out

# 1. Server-off PSS baseline via doctor
doc = json.loads(subprocess.check_output([str(BIN), "doctor"], text=True, timeout=15))
print(f"[PSS server-off] doctor pss_kb={doc.get('pss_kb')} rss_kb={doc.get('rss_kb')} mcp_tools={doc.get('mcp_tools')}")

# 2. Native CDP server live test
port = 19222
proc = subprocess.Popen([str(BIN), "--remote-debugging-port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
try:
    time.sleep(0.6)
    print(f"[PSS server-on ] cdp pid={proc.pid} pss_kb={pss_kb(proc.pid)}")
    ver = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=5).read())
    lst = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5).read())
    insp = urllib.request.urlopen(f"http://127.0.0.1:{port}/devtools/inspector.html", timeout=5).read().decode()
    assert "BloodX/" in ver["Browser"] and len(lst) >= 1 and "BloodX Native DevTools" in insp
    print("PASS HTTP discovery (/json/version, /json/list, /devtools/inspector.html)")

    reps = ws_connect_and_rpc("127.0.0.1", port, "/devtools/page/target-0", [
        {"id": 1, "method": "Browser.getVersion", "params": {}},
        {"id": 2, "method": "Page.navigate", "params": {"url": "data:text/html,<title>CDP85</title><h1>Hello</h1>"}},
        {"id": 3, "method": "Runtime.evaluate", "params": {"expression": "document.title"}},
        {"id": 4, "method": "BloodX.applyPreset", "params": {"preset": "mobile"}},
        {"id": 5, "method": "Page.printToPDF", "params": {"landscape": True, "printBackground": True, "displayHeaderFooter": True}},
        {"id": 6, "method": "Debugger.pause", "params": {}},
        {"id": 7, "method": "Extensions.installFromStore", "params": {}},
        {"id": 8, "method": "NoSuch.method", "params": {}},
    ])
    pdf_raw = base64.b64decode(reps[4]["result"]["data"])
    assert pdf_raw.startswith(b"%PDF-1.4") and b"xref" in pdf_raw and b"%%EOF" in pdf_raw
    assert reps[5]["error"]["code"] == -32000
    assert reps[6]["error"]["code"] == -32601
    assert reps[7]["error"]["code"] == -32601
    print(f"PASS CDP WS (navigate, eval={reps[2]['result']['result']['value']!r}, preset=mobile, PDF={len(pdf_raw)}B, honest errors)")

    # WebDriver Classic + BiDi on shared server
    st = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=5).read())
    assert st["value"]["ready"] is True
    req_s = urllib.request.Request(f"http://127.0.0.1:{port}/session", data=b'{"capabilities":{}}', headers={"Content-Type": "application/json"}, method="POST")
    sess = json.loads(urllib.request.urlopen(req_s, timeout=5).read())
    sid = sess["value"]["sessionId"]
    bidi_reps = ws_connect_and_rpc("127.0.0.1", port, "/session", [
        {"id": 1, "method": "session.status", "params": {}},
        {"id": 2, "method": "browsingContext.getTree", "params": {}},
        {"id": 3, "method": "browsingContext.print", "params": {}},
    ])
    assert bidi_reps[0]["result"]["ready"] is True and base64.b64decode(bidi_reps[2]["result"]["data"]).startswith(b"%PDF-1.4")
    print(f"PASS WebDriver Classic (session={sid}) + WebDriver BiDi WS")

    # Optional Playwright connect_over_cdp smoke if installed
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
            print(f"PASS Playwright connect_over_cdp (contexts={len(br.contexts)})")
            br.close()
    except ImportError:
        print("INFO Playwright not installed — raw RFC 6455 CDP check above already passed")
finally:
    proc.terminate()
    proc.wait(timeout=5)

# 3. CLI bloodx pdf smoke
with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
    pdf_out = tf.name
try:
    res = json.loads(subprocess.check_output([str(BIN), "pdf", "data:text/html,<title>CLI</title><p>Native PDF</p>", "-o", pdf_out], text=True, timeout=15))
    raw = Path(pdf_out).read_bytes()
    assert res["ok"] is True and res["written"] is True and raw.startswith(b"%PDF-1.4") and b"%%EOF" in raw
    print(f"PASS CLI bloodx pdf ({len(raw)} B, pages={res['pages']})")
finally:
    if os.path.exists(pdf_out):
        os.unlink(pdf_out)
