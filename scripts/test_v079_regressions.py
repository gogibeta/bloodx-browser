#!/usr/bin/env python3
"""BloodX v0.79+ regression suite: version-agnostic REG073 derived-count guard, meta-guard, negative controls."""
import importlib.util, pathlib, re, subprocess, sys
R = pathlib.Path(__file__).resolve().parent.parent
_V = re.search(r'version:\s*"([^"]+)"', (R / "controller/package.blood").read_text(encoding="utf-8")).group(1)

def load_mod(name, path):
  spec = importlib.util.spec_from_file_location(name, path)
  m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def check_meta_guard(test_texts=None, disk_names=None, sh_text=None):
  if test_texts is None:
    files = sorted((R / "scripts").glob("test_v0*.py")) + [R / "tests/test_bloodx_static.py"]
    test_texts = {str(p.relative_to(R)): p.read_text(encoding="utf-8") for p in files}
  bad_v = [k for k, v in test_texts.items() if _V in v]
  assert not bad_v, f"hardcoded current version {_V} in tests: {bad_v}"
  stale_cnt = [k for k, v in test_texts.items() if re.search(r'`(?:81|82)` Blood unit|v0\.15–v0\.7[4-9]', v)]
  assert not stale_cnt, f"hardcoded stale README count/range literal in tests: {stale_cnt}"
  if disk_names is None:
    disk_names = sorted(p.name for p in (R / "scripts").glob("test_v0*_regressions.py"))
  if sh_text is None:
    sh_text = (R / "scripts/run_all_tests.sh").read_text(encoding="utf-8")
  sh_names = sorted(set(re.findall(r"test_v0\d+_regressions\.py", sh_text)))
  assert disk_names == sh_names, f"run_all_tests.sh drift: disk={len(disk_names)} sh={len(sh_names)}"

def t1_reg073_derived_count_and_negative_controls():
  m73 = load_mod("t73", R / "scripts/test_v073_regressions.py")
  rm = (R / "README.md").read_text(encoding="utf-8")
  m73.test_4_readme_staleness_guard(rm)
  # Negative controls: stale unit count, stale integration count, wrong reg count, missing WSL2
  for label, bad_rm, needle in (
    ("stale unit count", re.sub(r'`\d+(?:/\d+)?` Blood unit', '`10` Blood unit', rm), "Blood unit"),
    ("stale integration count", re.sub(r'`\d+(?:/\d+)?` integration', '`100` integration', rm), "integration"),
    ("wrong reg file count", re.sub(r'`\d+` files', '`999` files', rm), "README reg"),
    ("missing WSL2", rm.replace("## Installer & WSL2 Notes", "## Removed"), ""),
  ):
    try:
      m73.test_4_readme_staleness_guard(bad_rm)
      raise AssertionError(f"REG073 guard failed to reject {label}")
    except AssertionError as e:
      if needle: assert needle in str(e), (label, e)
  print("PASS 1: REG073 derived-count guard + 4 negative controls")

def t2_meta_guard_and_negative_controls():
  check_meta_guard()
  # Negative control A: hardcoded current version literal in test file
  try:
    check_meta_guard(test_texts={"scripts/fake_test.py": f'assert v == "{_V}"\n'})
    raise AssertionError("meta-guard failed to reject hardcoded CANON_VER")
  except AssertionError as e:
    assert "hardcoded current version" in str(e), e
  # Negative control B: unregistered test file on disk
  disk = sorted(p.name for p in (R / "scripts").glob("test_v0*_regressions.py"))
  try:
    check_meta_guard(disk_names=disk + ["test_v099_regressions.py"])
    raise AssertionError("meta-guard failed to reject unregistered regression file")
  except AssertionError as e:
    assert "run_all_tests.sh drift" in str(e), e
  # Negative control C: hardcoded stale README count literal
  try:
    check_meta_guard(test_texts={"scripts/fake_test.py": 'assert "`' + '81` Blood unit" in readme\n'})
    raise AssertionError("meta-guard failed to reject stale count literal")
  except AssertionError as e:
    assert "stale README count" in str(e), e
  print("PASS 2: meta-guard + 3 negative controls")

def t3_version_surface_consistency():
  assert re.fullmatch(r"\d+\.\d+\.\d+", _V), _V
  for fn in ("engine/package.blood", "v8bridge/package.blood"):
    assert f'version: "{_V}"' in (R / fn).read_text(encoding="utf-8"), fn
  assert f'VERSION="{_V}"' in (R / "install.sh").read_text(encoding="utf-8")
  assert f'VERSION="${{1:-{_V}}}"' in (R / "scripts/release.sh").read_text(encoding="utf-8")
  print(f"PASS 3: single-source-of-truth version alignment ({_V})")

def t4_preservation():
  for s in ("h2_mux_fixture.py", "bench_interleaved_suite.py"):
    r = subprocess.run([sys.executable, str(R / "scripts" / s), "--self-test"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
  m76 = load_mod("t76", R / "scripts/test_v076_regressions.py")
  m76.check_rawtext_source_guards()
  print("PASS 4: preservation (H2 mux, interleaved, REG076 guards)")

if __name__ == "__main__":
  t1_reg073_derived_count_and_negative_controls()
  t2_meta_guard_and_negative_controls()
  t3_version_surface_consistency()
  t4_preservation()
  print(f"ALL v{_V} REGRESSIONS PASSED (4/4)")
