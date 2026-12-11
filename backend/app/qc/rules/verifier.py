"""Verifier-quality and reward-hacking heuristics. Everything here is static analysis (AST / regex); nothing runs."""
import ast
import re

from app.qc.engine import QCContext, Rule, rule
from app.qc.rules._util import count_assertions, dotted, solution_path, task_py, test_functions

NET_MODULES = {"socket", "requests", "urllib", "urllib.request", "http.client", "httpx", "aiohttp", "ftplib", "smtplib"}


def _declared_tests(ctx, t):
    return task_py(ctx, t, roles=("test",))


@rule("EF-VER-001", title="Test file contains no assertions or no test functions", category="verifier", severity="high", confidence="heuristic",
      description="A declared test file with no assertion-like constructs (assert, assert* calls, pytest.raises, pytest.fail) or no `test*` functions "
                  "cannot fail meaningfully; the verifier would pass vacuously or collect nothing.",
      remediation="Add assertions that check the task's observable behaviour.")
def no_assertions(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        for f in _declared_tests(ctx, t):
            tree = ctx.py_ast(f)
            if tree is None:
                continue
            if not (ctx.pkg.text(f) or "").strip():
                continue  # empty file is reported by EF-PKG-004
            fns, asserts = len(test_functions(tree)), count_assertions(tree)
            if fns == 0 or asserts == 0:
                yield r.finding(f"{f}: {fns} test function(s), {asserts} assertion(s)", file=f, task=t.id,
                                evidence={"test_functions": fns, "assertions": asserts}, key=f)


def _same(a: ast.AST, b: ast.AST) -> bool:
    return ast.dump(a) == ast.dump(b)


def _tautologies(tree: ast.AST):
    for n in ast.walk(tree):
        if isinstance(n, ast.Assert):
            e = n.test
            if isinstance(e, ast.Constant) and bool(e.value):
                yield n.lineno, f"assert {ast.unparse(e)}"
            elif isinstance(e, ast.Compare) and len(e.ops) == 1 and isinstance(e.ops[0], (ast.Eq, ast.Is, ast.LtE, ast.GtE)) \
                    and _same(e.left, e.comparators[0]) and not any(isinstance(x, ast.Call) for x in ast.walk(e)):
                yield n.lineno, f"assert {ast.unparse(e)}"
        elif isinstance(n, ast.Call):
            d = dotted(n.func).rsplit(".", 1)[-1]
            a = n.args
            if d == "assertTrue" and len(a) >= 1 and isinstance(a[0], ast.Constant) and a[0].value:
                yield n.lineno, ast.unparse(n)
            if d in ("assertEqual", "assertIs") and len(a) >= 2 and _same(a[0], a[1]) and not any(isinstance(x, ast.Call) for x in ast.walk(a[0])):
                yield n.lineno, ast.unparse(n)


@rule("EF-VER-002", title="Tautological assertion", category="verifier", severity="high", confidence="confirmed",
      description="An assertion that is always true (e.g. `assert True`, `assert x == x`) can never fail.",
      remediation="Replace it with an assertion on the solution's actual output.")
def tautology(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        for f in _declared_tests(ctx, t):
            tree = ctx.py_ast(f)
            for line, code in (_tautologies(tree) if tree else []):
                yield r.finding(f"{f}:{line}: `{code}` is always true", file=f, task=t.id, evidence={"line": line, "code": code}, key=f"{f}:{line}")


def _disabled(tree: ast.AST):
    for n in ast.walk(tree):
        names = []
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [(d.lineno, dotted(d.func if isinstance(d, ast.Call) else d), d) for d in n.decorator_list]
        elif isinstance(n, ast.Call):
            names = [(n.lineno, dotted(n.func), n)]
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in n.targets):
            names = [(n.lineno, dotted(n.value.func if isinstance(n.value, ast.Call) else n.value), n.value)]
        for line, d, node in names:
            if d in ("pytest.mark.skip", "pytest.mark.xfail", "pytest.skip", "unittest.skip", "pytest.xfail", "self.skipTest") or d.endswith(".skipTest"):
                yield line, d
            elif d in ("pytest.mark.skipif", "unittest.skipIf") and isinstance(node, ast.Call) and node.args \
                    and isinstance(node.args[0], ast.Constant) and node.args[0].value is True:
                yield line, d + "(True)"


@rule("EF-VER-003", title="Tests are skipped or expected to fail", category="verifier", severity="medium", confidence="confirmed",
      description="skip/xfail markers and skip calls disable tests so they cannot fail.",
      remediation="Remove the marker or delete the test.")
def disabled(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        for f in _declared_tests(ctx, t):
            tree = ctx.py_ast(f)
            for line, d in (_disabled(tree) if tree else []):
                yield r.finding(f"{f}:{line}: {d}", file=f, task=t.id, evidence={"line": line, "construct": d}, key=f"{f}:{line}")


@rule("EF-VER-004", title="Exceptions swallowed inside tests", category="verifier", severity="medium", confidence="heuristic",
      description="A broad `except` whose body does nothing inside a test turns failures into passes.",
      remediation="Let the exception propagate or assert on it with pytest.raises.")
def swallowed(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        for f in _declared_tests(ctx, t):
            tree = ctx.py_ast(f)
            for fn in (test_functions(tree) if tree else []):
                for n in ast.walk(fn):
                    if isinstance(n, ast.ExceptHandler) and (n.type is None or dotted(n.type) in ("Exception", "BaseException")) \
                            and all(isinstance(b, (ast.Pass, ast.Continue)) or (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant)) for b in n.body):
                        yield r.finding(f"{f}:{n.lineno}: broad except with empty body in {fn.name}", file=f, task=t.id,
                                        evidence={"line": n.lineno, "function": fn.name}, key=f"{f}:{n.lineno}")


def _expected_collections(tree: ast.AST):
    for n in ast.walk(tree):
        if isinstance(n, ast.Assert) and isinstance(n.test, ast.Compare) and isinstance(n.test.ops[0], ast.Eq):
            for side in (n.test.left, n.test.comparators[0]):
                if isinstance(side, (ast.List, ast.Tuple, ast.Dict, ast.Set)):
                    try:
                        v = ast.literal_eval(side)
                    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
                        continue
                    if len(v) >= 3:
                        yield side.lineno, v


@rule("EF-VER-005", title="Reference solution may hardcode expected outputs", category="verifier", severity="high", confidence="heuristic",
      description="The reference solution embeds a literal collection that equals an expected value asserted by the tests, "
                  "or contains a function that ignores its arguments and returns a literal. Such solutions pass without implementing the task, "
                  "which signals the verifier can be reward-hacked the same way.",
      remediation="Make the tests exercise varied/held-out inputs so that a lookup table cannot pass.")
def hardcoded_outputs(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        sp = solution_path(ctx, t)
        stree = ctx.py_ast(sp) if sp and sp.endswith(".py") else None
        if stree is None:
            continue
        # (a) literal in solution equals expected literal in tests
        sol_literals = []
        for n in ast.walk(stree):
            if isinstance(n, (ast.List, ast.Tuple, ast.Dict, ast.Set)):
                try:
                    sol_literals.append(ast.literal_eval(n))
                except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
                    pass
        for f in _declared_tests(ctx, t):
            tree = ctx.py_ast(f)
            for line, v in (_expected_collections(tree) if tree else []):
                if any(v == s and type(v) is type(s) for s in sol_literals):
                    yield r.finding(f"{f}:{line}: expected value also appears as a literal in {sp}", file=sp, task=t.id,
                                    evidence={"test_file": f, "test_line": line, "solution": sp}, key=f"lit:{f}:{line}")
        # (b) argument-ignoring constant-return functions
        for fn in [n for n in ast.walk(stree) if isinstance(n, ast.FunctionDef) and n.args.args]:
            body = [b for b in fn.body if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant))]
            if len(body) == 1 and isinstance(body[0], ast.Return) and body[0].value is not None:
                v = body[0].value
                trivial = isinstance(v, ast.Constant) and (not isinstance(v.value, str) or len(v.value) >= 6)
                try:
                    lit = ast.literal_eval(v)
                    trivial = trivial or (isinstance(lit, (list, tuple, dict, set)) and len(lit) >= 3)
                except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
                    lit = None
                if trivial and not any(isinstance(x, ast.Name) and x.id in {a.arg for a in fn.args.args} for x in ast.walk(v)):
                    yield r.finding(f"{sp}:{fn.lineno}: function '{fn.name}' returns a constant regardless of its arguments", file=sp, task=t.id,
                                    evidence={"function": fn.name, "line": fn.lineno}, key=f"const:{sp}:{fn.name}")


UNCONDITIONAL = [re.compile(p, re.I | re.M) for p in (r"\|\|\s*true\b", r";\s*true\s*$", r"^\s*exit\s+0\s*$", r"^\s*true\s*$", r"^\s*set\s+\+e\b")]


@rule("EF-VER-006", title="Verifier can succeed unconditionally", category="verifier", severity="high", confidence="heuristic",
      description="The verifier command/script contains constructs that force a zero exit status (`|| true`, `exit 0`, `set +e`, bare `true`), "
                  "or a Python verifier calls sys.exit(0) with no assertions.",
      remediation="Propagate the real test exit status.")
def unconditional(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        v = t.spec.verifier
        if not v:
            continue
        sources = []
        if v.command:
            sources.append(("manifest.json", v.command))
        n = ctx.ref(v.entrypoint)
        if n and ctx.pkg.has(n) and not n.endswith(".py"):
            sources.append((n, ctx.pkg.text(n) or ""))
        for f, text in sources:
            for rx in UNCONDITIONAL:
                if (m := rx.search(text)):
                    yield r.finding(f"{f}: `{m.group(0).strip()}` forces success", file=f, task=t.id, evidence={"match": m.group(0).strip()}, key=f"{f}:{m.group(0)}")
                    break
        if n and n.endswith(".py") and ctx.pkg.has(n):
            tree = ctx.py_ast(n)
            if tree and count_assertions(tree) == 0 and re.search(r"\b(sys\.)?exit\(\s*0?\s*\)", ctx.pkg.text(n) or ""):
                yield r.finding(f"{n}: exits 0 and contains no assertions", file=n, task=t.id, key=f"{n}:exit0")


@rule("EF-VER-007", title="Verifier accesses network or environment", category="verifier", severity="medium", confidence="heuristic",
      description="Tests that import network libraries or read environment variables are non-hermetic and can be influenced by (or leak to) the solution under test.",
      remediation="Make tests hermetic: no network, no host environment dependence.")
def non_hermetic(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        for f in task_py(ctx, t, roles=("test", "verifier")):
            tree = ctx.py_ast(f)
            if not tree:
                continue
            for n in ast.walk(tree):
                hit = None
                if isinstance(n, ast.Import):
                    hit = next((a.name for a in n.names if a.name in NET_MODULES or a.name.split(".")[0] in NET_MODULES), None)
                elif isinstance(n, ast.ImportFrom) and n.module and (n.module in NET_MODULES or n.module.split(".")[0] in NET_MODULES):
                    hit = n.module
                elif isinstance(n, ast.Attribute) and dotted(n) in ("os.environ", "os.getenv"):
                    hit = dotted(n)
                if hit:
                    yield r.finding(f"{f}:{n.lineno}: uses {hit}", file=f, task=t.id, evidence={"construct": hit, "line": n.lineno}, key=f"{f}:{hit}")


def _norm_lines(text: str) -> set[str]:
    out = set()
    for ln in text.splitlines():
        s = " ".join(ln.strip().split())
        if len(s) >= 30 and not s.startswith(("#", "//", '"""', "'''", "- ", "* ")):
            out.add(s)
    return out


@rule("EF-VER-008", title="Reference solution leaks into instructions", category="verifier", severity="high", confidence="heuristic",
      description="Three or more substantial lines of the reference solution appear verbatim in the instructions, handing the answer to the model.",
      remediation="Describe behaviour, not implementation; remove solution code from the instructions.")
def leakage(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        sp, ip = solution_path(ctx, t), ctx.ref(t.spec.instructions)
        s_text, i_text = (ctx.pkg.text(sp) if sp else None), (ctx.pkg.text(ip) if ip else None)
        if s_text and i_text:
            shared = _norm_lines(s_text) & _norm_lines(i_text)
            if len(shared) >= 3:
                yield r.finding(f"{len(shared)} solution lines appear verbatim in {ip}", file=ip, task=t.id,
                                evidence={"shared_lines": sorted(shared)[:5], "count": len(shared)})


@rule("EF-VER-009", title="Thin test suite", category="verifier", severity="low", confidence="heuristic",
      description="Fewer than 2 test functions or fewer than 3 assertions in total gives little protection against partial or lucky solutions.",
      remediation="Add tests for edge cases and varied inputs.")
def thin(ctx: QCContext, r: Rule):
    for t in ctx.valid_tasks:
        files = _declared_tests(ctx, t)
        if not files:
            continue
        fns = asserts = 0
        for f in files:
            tree = ctx.py_ast(f)
            if tree:
                fns += len(test_functions(tree))
                asserts += count_assertions(tree)
        if 0 < fns + asserts and (fns < 2 or asserts < 3):
            yield r.finding(f"{fns} test function(s), {asserts} assertion(s) across {len(files)} file(s)", file="manifest.json", task=t.id,
                            evidence={"test_functions": fns, "assertions": asserts})
