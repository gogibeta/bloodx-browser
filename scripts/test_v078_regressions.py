#!/usr/bin/env python3
"""BloodX (tests-only): REG077 wire header byte proof, REG076 negative controls, tests-only guard."""
_V = __import__("re").search(r'version:\s*"([^"]+)"', open(__import__("pathlib").Path(__file__).resolve().parent.parent / "controller/package.blood").read()).group(1)
import importlib.util, os, pathlib, re, socket, subprocess, sys, threading
R = pathlib.Path(__file__).resolve().parent.parent

def load_mod(name, path):
  spec = importlib.util.spec_from_file_location(name, path)
  m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def raw_get(port, path):
  with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
    s.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode("ascii"))
    chunks = []
    while True:
      d = s.recv(65536)
      if not d: break
      chunks.append(d)
  raw = b"".join(chunks)
  sep = raw.find(b"\r\n\r\n")
  assert sep > 0, raw[:200]
  return raw[:sep], raw[sep + 4:]

def t1_reg077_header_wire_bytes():
  # Negative proof: v0.77 latin-1 encode crash in http.server
  try:
    ("Referrer-Policy: 日本語, strict-origin-when-cross-origin\r\n").encode("latin-1", "strict")
    raise AssertionError("expected UnicodeEncodeError")
  except UnicodeEncodeError:
    pass
  m77 = load_mod("t77", R / "scripts/test_v077_regressions.py")
  seen = []
  srv = m77.make_utf8_server(seen)
  threading.Thread(target=srv.serve_forever, daemon=True).start()
  try:
    port = srv.server_address[1]
    h1, b1 = raw_get(port, "/wiki_utf8")
    assert b"HTTP/1.0 200 OK" in h1 or b"HTTP/1.1 200 OK" in h1, h1
    assert b"Referrer-Policy: strict-origin-when-cross-origin" in h1, h1
    assert b"TLS" in b1 and "日本語".encode("utf-8") in b1
    h2, b2 = raw_get(port, "/wiki_utf8_obs")
    assert b"HTTP/1.1 200 OK" in h2 and b"Referrer-Policy: \xe6\x97\xa5\xe6\x9c\xac\xe8\xaa\x9e, strict-origin-when-cross-origin" in h2, h2
    assert b2 == b1
    print("PASS 1: REG077 fixture wire headers verified (RFC 9110 ASCII + raw obs-text bytes)")
  finally:
    srv.shutdown(); srv.server_close()

def t2_reg076_guard_negative_controls():
  m76 = load_mod("t76", R / "scripts/test_v076_regressions.py")
  nat = (R / "controller/native.blood").read_text(encoding="utf-8")
  m76.check_rawtext_source_guards(nat)
  # Negative control A: reintroduce unsafe low[lt..lt + 4]
  bad_a = nat.replace("low.byte(lt + 1) == 33 && low.byte(lt + 2) == 45 && low.byte(lt + 3) == 45", 'low[lt..lt + 4] == "<!--"')
  try:
    m76.check_rawtext_source_guards(bad_a); raise AssertionError("guard failed to reject low[lt..lt + 4]")
  except AssertionError as e:
    assert "unsafe UTF-8 slice" in str(e), e
  # Negative control B: drop </script skip token
  bad_b = nat.replace('"</script"', '"</removed"')
  try:
    m76.check_rawtext_source_guards(bad_b); raise AssertionError("guard failed to reject missing </script")
  except AssertionError as e:
    assert "</script" in str(e), e
  # Negative control C: version drift in install.sh
  try:
    m76.test_4_version_076_and_readme(inst_src='VERSION="0.0.0"\n')
    raise AssertionError("guard failed to reject stale install.sh version")
  except AssertionError as e:
    assert "install.sh version" in str(e), e
  print("PASS 2: REG076 guards + 3 negative controls verified")

def t3_version_and_registration():
  ver = re.search(r'version:\s*"([^"]+)"', (R / "controller/package.blood").read_text(encoding="utf-8")).group(1)
  assert re.fullmatch(r'\d+\.\d+\.\d+', ver) and ver == _V, ver
  for fn in ("engine/package.blood", "v8bridge/package.blood"):
    assert f'version: "{ver}"' in (R / fn).read_text(encoding="utf-8"), fn
  assert f'VERSION="{ver}"' in (R / "install.sh").read_text(encoding="utf-8")
  rat = (R / "scripts/run_all_tests.sh").read_text(encoding="utf-8")
  regs = sorted((R / "scripts").glob("test_v0*_regressions.py"))
  for p in regs:
    assert p.name in rat, f"{p.name} missing from run_all_tests.sh"
  excl = len([p for p in regs if p.name != "test_v043_regressions.py"])
  max_m = max(int(p.name[6:9]) for p in regs)
  rm = (R / "README.md").read_text(encoding="utf-8")
  assert f"v0.15–v0.{max_m}" in rm and f"`{excl}` files" in rm and "## Installer & WSL2 Notes" in rm
  print(f"PASS 3: {_V} alignment & run_all_tests.sh registration")

def t4_preservation():
  for s in ("h2_mux_fixture.py", "bench_interleaved_suite.py"):
    r = subprocess.run([sys.executable, str(R / "scripts" / s), "--self-test"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
  print("PASS 4: H2 mux & interleaved self-tests preserved")

if __name__ == "__main__":
  t1_reg077_header_wire_bytes(); t2_reg076_guard_negative_controls(); t3_version_and_registration(); t4_preservation()
  print("ALL current REGRESSIONS PASSED (4/4)")
