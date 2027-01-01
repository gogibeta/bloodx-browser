#!/usr/bin/env python3
"""BloodX v0.80+ regression suite: REG075 stray-f AST proof, py_compile+AST undefined-name/stray-token meta-guard & negative controls."""
import ast, builtins, importlib.util, pathlib, py_compile, re, subprocess, sys, tempfile
R = pathlib.Path(__file__).resolve().parent.parent
_V = re.search(r'version:\s*"([^"]+)"', (R / "controller/package.blood").read_text(encoding="utf-8")).group(1)
_BI = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__", "__spec__", "__builtins__"}
def load_mod(name, path):
  spec = importlib.util.spec_from_file_location(name, path)
  m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
def _scope_defs(stmts):
  ns = set()
  for n in stmts:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): ns.add(n.name)
    elif isinstance(n, ast.Import): ns |= {a.asname or a.name.split(".")[0] for a in n.names}
    elif isinstance(n, ast.ImportFrom): ns |= {"*" if a.name == "*" else (a.asname or a.name) for a in n.names}
    else:
      for c in ast.walk(n):
        if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): ns.add(c.name)
        elif isinstance(c, ast.Name) and isinstance(c.ctx, ast.Store): ns.add(c.id)
        elif isinstance(c, ast.ExceptHandler) and c.name: ns.add(c.name)
        elif isinstance(c, ast.Import): ns |= {a.asname or a.name.split(".")[0] for a in c.names}
        elif isinstance(c, ast.ImportFrom): ns |= {"*" if a.name == "*" else (a.asname or a.name) for a in c.names}
  return ns
def lint_py_source(label, src, path=None):
  errs = []
  if path is not None:
    try: py_compile.compile(str(path), doraise=True)
    except Exception as e: return [f"{label}:{getattr(e, 'lineno', 0)}:syntax:{e}"]
  try: tree = ast.parse(src, filename=label)
  except SyntaxError as e: return [f"{label}:{e.lineno or 0}:syntax:{e.msg}"]
  mod = _BI | _scope_defs(tree.body)
  def _visit(nd, sc):
    if isinstance(nd, (ast.FunctionDef, ast.AsyncFunctionDef)):
      for d in nd.decorator_list + nd.args.defaults + [x for x in nd.args.kw_defaults if x]: _visit(d, sc)
      ag = nd.args
      loc = {a.arg for a in ag.posonlyargs + ag.args + ag.kwonlyargs} | ({ag.vararg.arg} if ag.vararg else set()) | ({ag.kwarg.arg} if ag.kwarg else set())
      isc = sc | loc | _scope_defs(nd.body)
      for s in nd.body: _visit(s, isc)
      return
    if isinstance(nd, ast.Lambda):
      ag = nd.args
      loc = {a.arg for a in ag.posonlyargs + ag.args + ag.kwonlyargs} | ({ag.vararg.arg} if ag.vararg else set()) | ({ag.kwarg.arg} if ag.kwarg else set())
      _visit(nd.body, sc | loc); return
    if isinstance(nd, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
      cs = set(sc)
      for g in nd.generators:
        _visit(g.iter, cs)
        cs |= {c.id for c in ast.walk(g.target) if isinstance(c, ast.Name) and isinstance(c.ctx, ast.Store)}
        for ic in g.ifs: _visit(ic, cs)
      (_visit(nd.key, cs), _visit(nd.value, cs)) if isinstance(nd, ast.DictComp) else _visit(nd.elt, cs); return
    if isinstance(nd, ast.ClassDef):
      for b in nd.bases + nd.decorator_list: _visit(b, sc)
      csc = sc | _scope_defs(nd.body)
      for s in nd.body: _visit(s, csc)
      return
    if isinstance(nd, ast.Name) and isinstance(nd.ctx, ast.Load) and nd.id not in sc:
      errs.append(f"{label}:{nd.lineno}:undef:{nd.id}"); return
    for c in ast.iter_child_nodes(nd): _visit(c, sc)
  if "*" not in mod:
    for s in tree.body: _visit(s, mod)
  for nd in ast.walk(tree):
    if isinstance(nd, ast.JoinedStr):
      for v in nd.values:
        if isinstance(v, ast.Constant) and isinstance(v.value, str) and re.search(r'=f["\']', v.value):
          errs.append(f"{label}:{getattr(nd, 'lineno', 0)}:stray_f:{v.value!r}")
    elif isinstance(nd, ast.Constant) and isinstance(nd.value, str) and (chr(123) + "_V}") in nd.value:
      errs.append(f"{label}:{getattr(nd, 'lineno', 0)}:uninterp_V")
  return errs
def t1_reg075_typo_ast_proof():
  p75 = R / "scripts/test_v075_regressions.py"
  src = p75.read_text(encoding="utf-8")
  assert ("VERSION=" + 'f"') not in src, "REG075 stray f still present"
  tree = ast.parse(src, filename=str(p75))
  fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "test_4_version_and_readme_alignment")
  js = [n for n in ast.walk(fn) if isinstance(n, ast.JoinedStr) and any(isinstance(v, ast.Constant) and v.value == 'VERSION="' for v in n.values)]
  assert len(js) == 1, f"expected exact VERSION=\" f-string in REG075 t4, got {len(js)}"
  m75 = load_mod("t75", p75)
  m75.test_4_version_and_readme_alignment()
  print("PASS 1: REG075 stray-f removed, AST verified, t4 passes")
def t2_ast_meta_guard_and_negative_controls():
  files = sorted((R / "scripts").glob("test_v0*_regressions.py")) + sorted((R / "tests").glob("*.py"))
  assert len(files) >= 65, f"unexpected test file count: {len(files)}"
  all_errs = []
  for p in files:
    all_errs.extend(lint_py_source(str(p.relative_to(R)), p.read_text(encoding="utf-8"), path=p))
  assert not all_errs, f"meta-guard failed on real tree: {all_errs[:5]}"
  neg_cases = [
    ("stray_f", "stray_f", '_V = "1.0.0"\nassert f\'VERSION=' + 'f"' + chr(123) + '_V}\' in "x"\n'),
    ("undef_name", "undef:undef_var_xyz", "def f():\n  return undef_var_xyz + 1\n"),
    ("syntax_err", "syntax:", "def f():\n  assert (1 == 1\n"),
    ("uninterp_V", "uninterp_V", 's = "version ' + chr(123) + '_V}"\n'),
  ]
  with tempfile.TemporaryDirectory() as td:
    for label, needle, body in neg_cases:
      fp = pathlib.Path(td) / f"neg_{label}.py"
      fp.write_text(body, encoding="utf-8")
      got = lint_py_source(fp.name, body, path=fp)
      assert got and any(needle in e for e in got), f"negative control {label} not caught: {got}"
  print(f"PASS 2: py_compile+AST meta-guard clean on {len(files)} files + 4 negative controls caught")
def t3_version_registration_and_tests_only():
  assert re.fullmatch(r"\d+\.\d+\.\d+", _V), _V
  for fn in ("engine/package.blood", "v8bridge/package.blood"):
    assert f'version: "{_V}"' in (R / fn).read_text(encoding="utf-8"), fn
  assert f'VERSION="{_V}"' in (R / "install.sh").read_text(encoding="utf-8")
  assert f'VERSION="${{1:-{_V}}}"' in (R / "scripts/release.sh").read_text(encoding="utf-8")
  disk = sorted(p.name for p in (R / "scripts").glob("test_v0*_regressions.py"))
  sh = sorted(set(re.findall(r"test_v0\d+_regressions\.py", (R / "scripts/run_all_tests.sh").read_text(encoding="utf-8"))))
  assert disk == sh, f"run_all_tests.sh drift: {set(disk)^set(sh)}"
  print(f"PASS 3: version alignment ({_V}) & 1:1 registration ({len(disk)} files)")
def t4_preservation():
  for s in ("h2_mux_fixture.py", "bench_interleaved_suite.py"):
    r = subprocess.run([sys.executable, str(R / "scripts" / s), "--self-test"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
  load_mod("t73", R / "scripts/test_v073_regressions.py").test_4_readme_staleness_guard()
  load_mod("t76", R / "scripts/test_v076_regressions.py").check_rawtext_source_guards()
  load_mod("t79", R / "scripts/test_v079_regressions.py").check_meta_guard()
  print("PASS 4: preservation (H2 mux, interleaved, REG073/076/079 guards)")
if __name__ == "__main__":
  t1_reg075_typo_ast_proof()
  t2_ast_meta_guard_and_negative_controls()
  t3_version_registration_and_tests_only()
  t4_preservation()
  print(f"ALL v{_V} REGRESSIONS PASSED (4/4)")
